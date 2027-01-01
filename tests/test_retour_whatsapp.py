"""Rien ne se perd quand Meta interdit d'écrire (v4.81, audit du 25/12/2026).

Hors de la fenêtre de 24 h, WhatsApp accepte l'envoi puis ne le remet pas. Le bot notait pourtant l'offre
comme envoyée, l'annonce d'un recruteur comme diffusée, la réponse de l'équipe comme partie. Ici : ce qui ne
peut pas partir attend, et la personne le reçoit dès qu'elle réécrit. Noms, numéros et offres inventés.
"""
import ast
import asyncio
import json
import pathlib
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))

import channels
import db
import recherche
import main

ADMIN, RECRUTEUR = "990000", "2290000009"
MAIN = pathlib.Path(main.__file__).read_text(encoding="utf-8")


def _il_y_a(**d):
    return (datetime.now(timezone.utc) - timedelta(**d)).isoformat()


@pytest.fixture
def m(monkeypatch):
    """De vrais comptes en base, et tout ce que chaque canal reçoit."""
    class Monde:
        comptes, recus, refuse = [], [], set()
    x = Monde(); x.comptes, x.recus, x.refuse = [], [], set()

    async def _canal(to, texte, *_a, **_k):
        x.recus.append((str(to), texte))
        return str(to) not in x.refuse

    async def _menu(to, texte, options, **_k):
        return await _canal(to, texte)

    async def _reponse(session, texte):
        return "Ma réponse.", session
    for nom in ("wa_text", "fb_text", "send_message"):
        monkeypatch.setattr(main, nom, _canal)
    monkeypatch.setattr(main, "wa_menu", _menu)
    monkeypatch.setattr(main, "process_text_message", _reponse)
    monkeypatch.setattr(main, "_ADMIN_IDS", {ADMIN})
    vrai_dormir = asyncio.sleep
    monkeypatch.setattr(main.asyncio, "sleep", lambda s: vrai_dormir(0))
    monkeypatch.setattr(main.session_manager, "list_active",
                        lambda: [s for u in x.comptes if (s := main.session_manager.get(u)) and s["onboarding_complete"]])
    monkeypatch.setattr(main.session_manager, "list_all",
                        lambda: [s for u in x.comptes if (s := main.session_manager.get(u))])

    def compte(uid, silence_h=72, canal="whatsapp", offres=0, **plus):
        s = {"user_id": uid, "chat_id": uid, "channel": canal, "username": "x", "historique": [], "onboarding_complete": True,
             "etape": "ACTIF", "profil": {"preferences": {"objectif": "emploi"}}, "created_at": _il_y_a(days=20),
             "derniere_activite": _il_y_a(hours=silence_h), "dernier_recu": _il_y_a(hours=silence_h), **plus}
        main.session_manager.set(uid, s)
        x.comptes.append(uid)
        for i in range(offres):
            assert main.opp_store.add(uid, {"id": f"r{uid}-{i}", "titre": f"Poste {i}", "organisation": "Atelier Exemple",
                                            "type": "emploi", "url": f"https://exemple.org/{uid}/{i}", "score_composite": 80})
        return s
    x.compte = compte
    x.lu = main.session_manager.get
    x.attente = lambda uid: len(main.opp_store.pending(uid, 60))
    x.a = lambda uid: [t for (to, t) in x.recus if to == uid]
    main.cache.rendre(main.pannes._PREFIXE + main.WA_PAIEMENT)
    yield x
    main.cache.rendre(main.pannes._PREFIXE + main.WA_PAIEMENT)
    for u in x.comptes:
        db.delete_user_data(u)


def _ecrit(uid, texte="bonjour", canal="whatsapp", brut=None):
    brut = brut or ({"type": "text", "text": {"body": texte}} if canal == "whatsapp" else {"message": {"text": texte}})
    asyncio.run(main.route_incoming(canal, uid, uid, "x", brut))


def _notify():
    return asyncio.run(main.notify(True))


# ── Les offres du jour ───────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("canal", ["whatsapp", "messenger"])
def test_les_offres_attendent_puis_arrivent_au_retour(m, canal):
    m.compte("2290000001", canal=canal, offres=2)
    bilan = _notify()
    assert not m.recus and m.attente("2290000001") == 2
    assert bilan["users_notifies"] == 0 and bilan["attendent_leur_retour"] == 1
    _ecrit("2290000001", canal=canal)
    reponse, offres = m.a("2290000001")
    assert reponse == "Ma réponse." and "Pendant ton absence" in offres
    assert "Poste 0" in offres and "Poste 1" in offres and m.attente("2290000001") == 0
    _ecrit("2290000001", canal=canal)
    assert len(m.recus) == 3, "une seule fois"


@pytest.mark.parametrize("canal,silence", [("whatsapp", 2), ("telegram", 24 * 20)])
def test_qui_est_joignable_recoit_ses_offres_comme_avant(m, canal, silence):
    m.compte("2290000001", silence_h=silence, canal=canal, offres=1)
    assert _notify()["users_notifies"] == 1 and len(m.recus) == 1 and "absence" not in m.recus[0][1]
    assert m.attente("2290000001") == 0 and not m.lu("2290000001").get("retour_du")


def test_personne_nest_oublie_apres_les_cinquante_premiers(m):
    for i in range(59):
        m.compte(f"22911{i:03}", silence_h=1, offres=1)
    assert _notify()["users_notifies"] == 59


def test_un_profil_abime_ne_prive_pas_les_suivants(m, monkeypatch):
    m.compte("2290000001", silence_h=1, offres=1); m.compte("2290000002", silence_h=1, offres=1)
    vrai = main._digest
    monkeypatch.setattr(main, "_digest", lambda s, j: 1 / 0 if s["user_id"] == "2290000001" else vrai(s, j))
    assert _notify()["users_notifies"] == 1 and m.a("2290000002")


def test_un_retour_sans_rien_en_attente_ne_dit_rien_de_plus(m):
    m.compte("2290000001"); _notify(); _ecrit("2290000001")
    assert m.a("2290000001") == ["Ma réponse."]


def test_le_retour_ninterrompt_pas_un_questionnaire(m, monkeypatch):
    m.compte("2290000001", offres=1); _notify()

    async def _question(session, texte):
        session["etape"] = "CVBUILD" if texte == "/creercv" else "ACTIF"
        return "Question ?", session
    monkeypatch.setattr(main, "process_text_message", _question)
    _ecrit("2290000001", "/creercv")
    assert len(m.recus) == 1 and m.attente("2290000001") == 1
    _ecrit("2290000001", "fini")
    assert len(m.recus) == 3 and m.attente("2290000001") == 0


@pytest.mark.parametrize("plus", [{"relances_off": True}, {"notif": {"enabled": False}}])
def test_qui_a_demande_le_silence_ne_recoit_pas_doffres_au_retour(m, plus):
    m.compte("2290000001", offres=1); _notify()
    s = m.lu("2290000001"); s.update(plus); main.session_manager.set("2290000001", s)
    _ecrit("2290000001")
    assert m.a("2290000001") == ["Ma réponse."] and not m.lu("2290000001").get("retour_du")


def test_un_refus_du_canal_au_retour_ne_perd_rien(m, monkeypatch):
    m.compte("2290000001", offres=1); _notify()
    m.refuse.add("2290000001"); _ecrit("2290000001")
    assert m.attente("2290000001") == 1 and m.lu("2290000001")["retour_du"]
    m.refuse.clear(); _ecrit("2290000001")
    assert m.attente("2290000001") == 0


def test_un_compte_supprime_ne_revit_pas(m, monkeypatch):
    m.compte("2290000001", offres=1); _notify()

    async def _efface(channel, user_id, *_a):
        db.delete_user_data(user_id)
    monkeypatch.setattr(main, "_route_incoming", _efface)
    _ecrit("2290000001")
    assert m.lu("2290000001") is None and not m.recus


def test_une_panne_au_retour_nannonce_pas_un_incident(m, monkeypatch):
    m.compte("2290000001", offres=1); _notify()
    monkeypatch.setattr(main, "_digest", lambda s, j: 1 / 0)
    _ecrit("2290000001")
    assert m.a("2290000001") == ["Ma réponse."] and m.attente("2290000001") == 1


def test_un_autocollant_rouvre_la_fenetre(m):
    m.compte("2290000001", offres=1)
    _ecrit("2290000001", brut={"type": "sticker", "sticker": {"id": "1"}})
    assert _notify()["users_notifies"] == 1


def test_une_offre_sans_date_ne_ressort_pas_un_mois_plus_tard(m):
    m.compte("2290000001", offres=2)
    con = sqlite3.connect(main.opp_store._path)
    con.execute("UPDATE offres SET created_at=? WHERE id='r2290000001-0' OR titre='Poste 0' AND user_id='2290000001'",
                (_il_y_a(days=31),))
    con.commit(); con.close()
    assert [r[1] for r in main.opp_store.pending("2290000001", 60)] == ["Poste 1"]


def test_une_vieille_offre_dont_la_date_court_encore_reste(m):
    m.compte("2290000001")
    fin = (date.today() + timedelta(days=10)).isoformat()
    main.opp_store.add("2290000001", {"titre": "Bourse", "url": "https://exemple.org/b", "score_composite": 80, "deadline_iso": fin})
    con = sqlite3.connect(main.opp_store._path)
    con.execute("UPDATE offres SET created_at=? WHERE user_id='2290000001'", (_il_y_a(days=60),)); con.commit(); con.close()
    assert m.attente("2290000001") == 1


# ── Les rappels de date limite ───────────────────────────────────────────────────────────────
def test_un_rappel_de_date_limite_attend_lui_aussi(m):
    m.compte("2290000001")
    fin = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
    main.opp_store.add_candidature("2290000001", "Master Exemple", "", fin)
    assert _notify()["rappels_deadline"] == 0 and not m.recus
    _ecrit("2290000001")
    assert "Plus que 3 jours" in m.a("2290000001")[1] and "Master Exemple" in m.a("2290000001")[1]
    assert _notify()["rappels_deadline"] == 0, "il est compté comme remis"


# ── WhatsApp en attente de paiement ──────────────────────────────────────────────────────────
def test_sans_paiement_chez_meta_rien_nest_note_comme_remis(m):
    m.compte("2290000001", silence_h=1, offres=1); m.compte("77", silence_h=1, canal="telegram", offres=1)
    main.cache.set(main.pannes._PREFIXE + main.WA_PAIEMENT, {"code": 131042}, ttl=60)
    assert _notify()["users_notifies"] == 1 and not m.a("2290000001") and m.attente("2290000001") == 1
    assert "paiement" in main._hors_fenetre(3)


@pytest.mark.parametrize("silence,relances", [(2, 1), (72, 0)])
def test_la_relance_dun_recruteur_ne_se_compte_que_si_elle_part(m, monkeypatch, tmp_path, silence, relances):
    m.compte(RECRUTEUR, silence_h=silence)
    _offre(monkeypatch, tmp_path)
    assert asyncio.run(main.nudge(True))["nudges_cibles"] == relances == len(m.recus)
    assert bool(m.lu(RECRUTEUR).get("nudge_sent")) == bool(relances)


# ── /repondre, /refuser, parrainage ──────────────────────────────────────────────────────────
def _admin(texte, commande):
    s = main.session_manager.get(ADMIN) or {"user_id": ADMIN, "chat_id": ADMIN, "channel": "telegram", "historique": [], "profil": {}}
    return asyncio.run(commande(s, texte, texte.lower(), datetime.now(timezone.utc).isoformat()))[0]


def test_repondre_dit_la_verite_et_la_reponse_arrive(m):
    m.compte("2290000001")
    dit = _admin("/repondre 2290000001 Votre souci est réglé", main._cmd_repondre)
    assert "gardée" in dit and "✅" not in dit and not m.recus
    _ecrit("2290000001")
    assert "Votre souci est réglé" in m.a("2290000001")[1]
    assert "✅ Réponse envoyée" in _admin("/repondre 2290000001 Encore", main._cmd_repondre)
    m.refuse.add("2290000001")
    assert "⚠️ Échec" in _admin("/repondre 2290000001 Encore", main._cmd_repondre)


def test_une_reponse_attendue_passe_meme_apres_stop(m):
    m.compte("2290000001", relances_off=True)
    _admin("/repondre 2290000001 Voici", main._cmd_repondre); _ecrit("2290000001")
    assert len(m.a("2290000001")) == 2


def test_trop_de_messages_gardes_ne_ment_pas(m):
    m.compte("2290000001")
    dits = [_admin(f"/repondre 2290000001 n{i}", main._cmd_repondre) for i in range(main._GARDES_MAX + 1)]
    assert all("gardée" in d for d in dits[:-1]) and "⚠️ Échec" in dits[-1]


def _offre(monkeypatch, tmp_path, **plus):
    magasin = db.RecruiterOfferStore(str(tmp_path / "r.db"))
    monkeypatch.setattr(main, "recruiter_offer_store", magasin)
    # Il a déjà publié : sa première annonce, gratuite (v4.99.3), est derrière lui.
    magasin.set_status(magasin.add({"user_id": RECRUTEUR}, {"titre": "Magasinier"}), "validee")
    return magasin, magasin.add({"user_id": RECRUTEUR, "channel": "whatsapp", "chat_id": RECRUTEUR, "name": "RH"},
                                {"titre": "Comptable", "entreprise": "Atelier Exemple", "postuler": "rh@exemple.org", **plus})


def test_refuser_dit_si_le_deposant_est_prevenu(m, monkeypatch, tmp_path):
    m.compte(RECRUTEUR)
    magasin, oid = _offre(monkeypatch, tmp_path)
    assert "dès qu'il réécrira" in _admin(f"/refuser {oid} demande 5 000 F aux candidats", main._cmd_refuser) and not m.recus
    _ecrit(RECRUTEUR)
    assert magasin.get(oid)["status"] == "refusee" and "La raison : demande 5 000 F aux candidats" in m.a(RECRUTEUR)[1]


def test_le_parrain_whatsapp_apprend_sa_recompense_au_retour(m, monkeypatch):
    m.compte("2290000001")
    monkeypatch.setattr(main.referral_store, "mark_completed", lambda uid: "2290000001")
    monkeypatch.setattr(main.referral_store, "count_completed", lambda uid: main.REFERRAL_GOAL)
    asyncio.run(main._activer_profil({"user_id": "78", "chat_id": "78", "profil": {}, "historique": []}))
    assert not m.a("2290000001") and m.lu("2290000001").get("premium_tier") == "premium"
    _ecrit("2290000001")
    assert "Parrainage réussi" in m.a("2290000001")[1]


# ── /valider : le recruteur paie ce qui part ─────────────────────────────────────────────────
def _public(m, joignables=2, absents=3):
    m.compte(RECRUTEUR, silence_h=1, credits=50, profil={})
    comptable = {"profil": {"preferences": {"objectif": "emploi", "mots_cles": "comptabilité", "pays_cibles": "Bénin"}}}
    for i in range(joignables):
        m.compte(f"22921{i}", silence_h=1, **comptable)
    for i in range(absents):
        m.compte(f"22922{i}", silence_h=80, **comptable)
    # Jusqu'à la v5.12, ceux-là recevaient aussi le poste de comptable.
    m.compte("229230", silence_h=1, profil={"preferences": {"objectif": "emploi", "mots_cles": "plomberie", "pays_cibles": "Bénin"}})


def test_valider_facture_les_joignables_et_garde_pour_les_autres(m, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "DIFFUSION_PER_RECIP", 1); monkeypatch.setattr(main, "DIFFUSION_BASE_COST", 1)
    _public(m)
    magasin, oid = _offre(monkeypatch, tmp_path)
    apercu = _admin(f"/valider {oid}", main._cmd_valider)
    assert "ce métier : *2*, et 3 autres" in apercu and "Coût : *3*" in apercu and "solde du recruteur : *50*" in apercu and not m.recus
    dit = _admin(f"/valider {oid} envoyer", main._cmd_valider)
    assert "Envoyés : *2*" in dit and "Gardée pour 3" in dit and "*3* (solde : 47)" in dit and not m.a("229230")
    assert m.lu(RECRUTEUR)["credits"] == 47 and magasin.get(oid)["status"] == "validee"
    (au_recruteur,) = m.a(RECRUTEUR)
    assert "à 2 candidat(s)" in au_recruteur and "3 autre(s)" in au_recruteur and "solde : 47" in au_recruteur and "poste pourvu" in au_recruteur
    _ecrit("229220")
    assert "Comptable" in m.a("229220")[1] and "rh@exemple.org" in m.a("229220")[1]


def test_valider_ne_facture_pas_un_envoi_refuse(m, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "DIFFUSION_PER_RECIP", 1); monkeypatch.setattr(main, "DIFFUSION_BASE_COST", 1)
    _public(m, joignables=2, absents=0); m.refuse.add("229210")
    _, oid = _offre(monkeypatch, tmp_path)
    assert "*2* (solde : 48)" in _admin(f"/valider {oid} envoyer", main._cmd_valider)


def test_valider_sans_personne_ne_valide_ni_ne_debite(m, monkeypatch, tmp_path):
    _public(m, joignables=1, absents=0); m.refuse.add("229210")
    magasin, oid = _offre(monkeypatch, tmp_path)
    dit = _admin(f"/valider {oid} envoyer", main._cmd_valider)
    assert "chez personne" in dit and m.lu(RECRUTEUR)["credits"] == 50 and magasin.get(oid)["status"] == "en_attente"


@pytest.mark.parametrize("cas", ["close", "stop", "vieille"])
def test_une_annonce_gardee_ne_sort_plus_hors_de_propos(m, monkeypatch, tmp_path, cas):
    _public(m, joignables=1, absents=1)
    demain = datetime.now(timezone.utc) + timedelta(days=1)
    _, oid = _offre(monkeypatch, tmp_path, **({"deadline": f"{demain:%d/%m/%Y}"} if cas == "close" else {}))
    _admin(f"/valider {oid} envoyer", main._cmd_valider)
    s = m.lu("229220")
    fin = date.fromisoformat(s["a_remettre"][0]["fin"])
    assert fin == (demain.date() if cas == "close" else (datetime.now(timezone.utc) + timedelta(days=30)).date())
    if cas == "stop":
        s["relances_off"] = True
    else:
        s["a_remettre"][0]["fin"] = (date.today() - timedelta(days=1)).isoformat()
    main.session_manager.set("229220", s)
    _ecrit("229220")
    assert m.a("229220") == ["Ma réponse."] and not m.lu("229220").get("a_remettre")


def _ont_accepte(*uids):
    for u in uids:
        main.accord_store.noter(u, "oui", "essai", "whatsapp", "bouton")


# ── /diffuser et le panel ────────────────────────────────────────────────────────────────────
def test_diffuser_compte_et_ecrit_aux_seuls_joignables(m):
    m.compte("229210", silence_h=1); m.compte("229220"); m.compte("77", canal="telegram"); m.compte("881", canal="messenger")
    _ont_accepte("229210", "229220", "77", "881")
    m.compte("229230", silence_h=1)                            # joignable, mais n'a rien accepté
    apercu = _admin("/diffuser Salon samedi", main._cmd_diffuser)
    assert "Destinataires : *2*" in apercu and "WhatsApp et Messenger : 2" in apercu
    dit = _admin("/diffuser envoyer Salon samedi", main._cmd_diffuser)
    assert "Envoyés : *2* · Échecs : 0" in dit and sorted(to for to, _ in m.recus) == ["229210", "77"]


def test_le_panel_dit_combien_ne_sont_pas_joignables(m):
    m.compte("229210", silence_h=1); m.compte("229220")
    _ont_accepte("229210", "229220")
    vu = asyncio.run(main.admin_broadcast({"message": "Salon"}, True))
    assert (vu["cibles"], vu["hors_fenetre"], vu["par_canal"]) == (1, 1, {"whatsapp": 1}) and not m.recus
    fait = asyncio.run(main.admin_broadcast({"message": "Salon", "send": True}, True))
    assert (fait["envoyes"], fait["echecs"], fait["hors_fenetre"]) == (1, 0, 1)
    page = (pathlib.Path(main.__file__).parent.parent / "web/admin.html").read_text(encoding="utf-8")
    assert "d.hors_fenetre" in page and "d.accords" in page and vu["accords"] == {"oui": 2, "non": 0, "sans_reponse": 0}


# ── La famille ───────────────────────────────────────────────────────────────────────────────
# Les seuls endroits qui écrivent à quelqu'un d'autre que l'auteur du message. Les quatre premiers sont LA
# porte. Les autres répondent à la personne qui vient d'écrire, ou vérifient l'âge du message eux-mêmes.
_PORTE = {"_pousser", "_faire_savoir", "_envoyer_a_tous", "_au_retour"}
_REPONSES = {"route_incoming", "_envoyer_voeux", "_demander_de_renvoyer"}


def test_aucun_envoi_spontane_ne_contourne_la_porte():
    fautifs = set()
    for f in ast.walk(ast.parse(MAIN)):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for n in ast.walk(f):
            if (isinstance(n, ast.Call) and getattr(n.func, "id", "") == "deliver_text"
                    and getattr(n.args[0], "id", "") != "session"):
                fautifs.add(f.name)
    assert fautifs == _PORTE | _REPONSES, fautifs ^ (_PORTE | _REPONSES)
    assert not [n for n in ("users[:50]", "users[:100]") if n in MAIN]


# ── Un numéro WhatsApp caché ─────────────────────────────────────────────────────────────────
IDENT = "BJ.13491208655302741918"


def _webhook(monkeypatch, *messages, contacts=()):
    vus = []

    async def _recevoir(*a):
        vus.append(a)
    monkeypatch.setattr(main, "_recevoir", _recevoir)
    monkeypatch.setattr(main, "_meta_signature_ok", lambda *_a: True)

    class _Requete:
        headers = {}

        async def body(self):
            return json.dumps({"entry": [{"changes": [{"value": {"messages": messages, "contacts": list(contacts)}}]}]}).encode()
    asyncio.run(main.wa_webhook(_Requete()))
    return [(compte, adresse, nom) for (_c, _id, compte, adresse, nom, _m) in vus]


def test_un_numero_cache_garde_son_compte(m, monkeypatch):
    m.comptes.append("2290000001")
    msg = {"id": "w1", "type": "text", "text": {"body": "salut"}}
    fiche = {"profile": {"name": "Nom Affiché"}, "user_id": IDENT}
    assert _webhook(monkeypatch, {**msg, "from": "2290000001", "from_user_id": IDENT},
                    contacts=[{**fiche, "wa_id": "2290000001"}]) == [("2290000001", "2290000001", "Nom Affiché")]
    # Trente jours plus tard, Meta ne donne plus que l'identifiant.
    assert _webhook(monkeypatch, {**msg, "from_user_id": IDENT}, contacts=[fiche]) == [("2290000001", "2290000001", "Nom Affiché")]
    db.delete_user_data("2290000001")
    assert _webhook(monkeypatch, {**msg, "from_user_id": IDENT}, contacts=[fiche])[0][0] == IDENT, "supprimé : lien effacé"
    db.delete_user_data(IDENT)


def test_un_webhook_dhier_marche_toujours(m, monkeypatch):
    msg = {"id": "w1", "from": "2290000003", "type": "text", "text": {"body": "salut"}}
    assert _webhook(monkeypatch, msg, contacts=[{"wa_id": "2290000003", "profile": {"name": "N"}}]) == [("2290000003", "2290000003", "N")]
    assert _webhook(monkeypatch, msg) == [("2290000003", "2290000003", "utilisateur")]
    assert _webhook(monkeypatch, {"id": "w2", "type": "text"}) == []


def test_deux_personnes_dans_un_webhook_ne_se_melangent_pas(m, monkeypatch):
    vus = _webhook(monkeypatch, {"id": "a", "from_user_id": "BJ.AAA1"}, {"id": "b", "from": "2290000004", "from_user_id": "BJ.BBB2"},
                   contacts=[{"user_id": "BJ.AAA1", "profile": {"name": "A"}}, {"user_id": "BJ.BBB2", "wa_id": "2290000004", "profile": {"name": "B"}}])
    assert vus == [("BJ.AAA1", "BJ.AAA1", "A"), ("2290000004", "2290000004", "B")]
    for u in ("BJ.AAA1", "2290000004"):
        db.delete_user_data(u)


@pytest.mark.parametrize("adresse,champ", [(IDENT, "recipient"), ("2290000001", "to")])
def test_on_repond_a_la_bonne_adresse(monkeypatch, adresse, champ):
    partis = []

    async def _envoi(payload):
        partis.append(payload)
        return True
    monkeypatch.setattr(channels, "wa_send", _envoi)
    asyncio.run(channels.wa_text(adresse, "bonjour")); asyncio.run(channels.wa_menu(adresse, "?", [("Oui", "oui")]))
    assert len(partis) == 2 and all(p[champ] == adresse and len({"to", "recipient"} & p.keys()) == 1 for p in partis)


def test_le_pays_se_lit_aussi_dans_lidentifiant():
    assert recherche._pays_from_phone(IDENT) == "Bénin" and recherche._pays_from_phone("22962000000") == "Bénin"
    assert main._residence({}, "SN.1349120865", "whatsapp") == "sn"


# ── Meta : service d'IA, version de l'API ────────────────────────────────────────────────────
def test_une_seule_alerte_si_meta_nous_classe_parmi_les_ia(monkeypatch):
    dits = []
    main.cache.rendre("_wa_service_ia")
    monkeypatch.setattr(main.pannes, "dire", dits.append)
    for i in range(3):
        channels.wa_statut({"id": f"wamid.ia{i}", "status": "sent", "pricing": {"category": "general_purpose_ai"}})
    main.cache.rendre("_wa_service_ia")
    assert len(dits) == 1 and "article 4.7" in dits[0]


def test_la_version_de_meta_secrit_une_seule_fois():
    api = pathlib.Path(main.__file__).parent
    assert sum(p.read_text(encoding="utf-8").count("graph.facebook.com") for p in api.glob("*.py")) == 1


@pytest.mark.parametrize("fin,alertes", [(date.today() + timedelta(days=40), 1), (date.today() + timedelta(days=200), 0)])
def test_la_fin_de_la_version_de_meta_sannonce(m, monkeypatch, fin, alertes):
    dits = []

    async def _dit(texte):
        dits.append(texte)
    main.cache.rendre("_graph_fin")
    monkeypatch.setattr(main, "_alert_admin", _dit); monkeypatch.setattr(main, "GRAPH_FIN", fin)
    _notify(); _notify()
    main.cache.rendre("_graph_fin")
    # Le passage du matin envoie aussi les nouvelles offres : une annonce laissée par un autre test faisait échouer celui-ci, selon l'ordre.
    assert sum("API de Meta" in d for d in dits) == alertes
