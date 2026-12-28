"""Les vœux, et le silence promis par /stop (v4.78).

Demande du Propriétaire du 25/12/2026 : que le bot envoie les vœux. En vérifiant, la diffusion
écrivait aussi aux gens qui avaient tapé /stop. Ces tests gardent les deux : le vœu part une fois,
avec un accord, et AUCUN envoi automatique ne passe outre un refus. Aucun nom de personne réelle.
"""
import ast
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_accueil_adaptatif import _neuf, _sans_ia_ni_recherche  # noqa: F401  (fixture autouse)

import fond
import main
import voeux

MAIN = Path(main.__file__).read_text(encoding="utf-8")
NOEL = datetime(2026, 12, 25, 14, 0, tzinfo=timezone.utc)
ADMIN = "900"


def _membre(uid, **plus):
    il_y_a = datetime.now(timezone.utc) - timedelta(days=plus.pop("inactif", 1))
    return {"user_id": uid, "chat_id": uid, "channel": "telegram", "profil": {}, "historique": [],
            "onboarding_complete": True, "derniere_activite": il_y_a.isoformat(), **plus}


@pytest.fixture
def monde(monkeypatch):
    """Des sessions en mémoire, un jour choisi, et tout ce qui part sur Telegram."""
    class Monde:
        sessions, envois, refuse, jour = {}, [], set(), NOEL
    m = Monde(); m.sessions, m.envois, m.refuse, m.comptes = {}, [], set(), {}

    class _Horloge(datetime):
        @classmethod
        def now(cls, tz=None):
            return m.jour.astimezone(tz) if tz else m.jour

    async def _envoi(chat_id, texte, clavier=None):
        m.envois.append((str(chat_id), texte, clavier))
        return str(chat_id) not in m.refuse

    async def _prenom(chat_id):
        return m.comptes.get(str(chat_id), "")
    vrai_dormir = asyncio.sleep
    monkeypatch.setattr(main.asyncio, "sleep", lambda s: vrai_dormir(0))
    monkeypatch.setattr(main, "datetime", _Horloge)
    monkeypatch.setattr(main, "send_message", _envoi)
    monkeypatch.setattr(main, "wa_text", _envoi)
    monkeypatch.setattr(main, "tg_prenom", _prenom)
    monkeypatch.setattr(main, "TELEGRAM_TOKEN", "x")
    monkeypatch.setattr(main, "_ADMIN_IDS", {ADMIN})
    monkeypatch.setattr(main.session_manager, "list_all", lambda: [dict(s) for s in m.sessions.values()])
    monkeypatch.setattr(main.session_manager, "get", lambda uid: m.sessions.get(str(uid)))
    monkeypatch.setattr(main.session_manager, "set", lambda uid, s: m.sessions.__setitem__(str(uid), s))
    for cle in main.cache.cles("_voeux_"):
        main.cache.rendre(cle)

    def ajoute(*membres):
        for s in membres:
            s["derniere_activite"] = (m.jour - timedelta(days=s.pop("_age", 1))).isoformat()
            m.sessions[s["user_id"]] = s
    m.ajoute = ajoute
    return m


@pytest.fixture
def ia_sans_avis(monkeypatch):
    """Le conseiller attend du JSON : la fausse IA commune rend du texte."""
    async def _ia(*_a, **_k):
        return {}
    monkeypatch.setattr(main, "call_groq", _ia)


def _commande(texte, uid=ADMIN):
    async def _tout():
        s = {"user_id": uid, "chat_id": uid, "channel": "telegram", "profil": {}, "historique": []}
        msg, s = await main.process_text_message(s, texte)
        await fond.terminer(20)
        return msg, s
    return asyncio.run(_tout())


def _recu(m, uid):
    return [t for c, t, _ in m.envois if c == uid]


# ── Le vœu part une fois, avec un accord ─────────────────────────────────────────────────────
def test_rien_ne_part_sans_accord(monde):
    monde.ajoute(_membre("1"), _membre("2"))
    msg, s = _commande("/voeux")
    assert "*2*" in msg and "Joyeux Noël" in msg and "Rien n'est encore parti" in msg and not monde.envois
    assert s["_kb_options"][0][1] == "onb:/voeux envoyer noel-2026"
    assert len(s["_kb_options"][0][1].encode()) <= 64, "limite d'un bouton Telegram"


def test_chacun_le_recoit_une_seule_fois_et_le_bilan_arrive(monde):
    monde.ajoute(_membre("1"), _membre("2"))
    msg, _ = _commande("/voeux envoyer noel-2026")
    assert "*2*" in msg
    _commande("/voeux envoyer noel-2026")
    assert len(_recu(monde, "1")) == len(_recu(monde, "2")) == 1
    assert "Reçus : *2*, dont 0 avec le prénom · Non remis : 0" in _recu(monde, ADMIN)[0]
    assert monde.sessions["1"]["historique"][-1]["content"] == _recu(monde, "1")[0]


def test_qui_ne_recoit_rien(monde):
    monde.ajoute(_membre("oui"), _membre("stop", relances_off=True), _membre("wa", channel="whatsapp"),
                 _membre("fb", channel="messenger"), _membre("dort", _age=45),
                 _membre("non", onboarding_complete=False, accueil={"refus": True}))
    _commande("/voeux envoyer")
    assert {c for c, _, _ in monde.envois} == {"oui", ADMIN}


def test_stop_tape_pendant_lenvoi_est_respecte(monde):
    monde.ajoute(_membre("1"))
    monde.sessions["1"]["relances_off"] = True       # après la liste, avant son tour
    v = voeux.du_jour(NOEL)
    assert asyncio.run(main._souhaiter(_membre("1"), v)) is None and not monde.envois


def test_un_envoi_refuse_peut_etre_reessaye(monde):
    monde.ajoute(_membre("1"))
    monde.refuse = {"1"}
    _commande("/voeux envoyer")
    s = monde.sessions["1"]
    assert "Non remis : 1" in _recu(monde, ADMIN)[0]
    assert "dernier_voeu" not in s and "voeu_recu" not in s and not s["historique"]
    monde.refuse = set()
    _commande("/voeux envoyer")
    assert s["dernier_voeu"] == "noel-2026"


def test_un_redemarrage_en_plein_envoi_ne_double_rien(monde, monkeypatch):
    """Le serveur s'arrête après la première personne : le reste est reproposé, elle ne reçoit rien de plus."""
    monde.ajoute(_membre("1"), _membre("2"), _membre("3"))
    asyncio.run(main._proposer_voeux())
    vrai = main._souhaiter

    async def _coupe(cible, v):
        if cible["user_id"] == "2":
            raise asyncio.CancelledError
        return await vrai(cible, v)
    monkeypatch.setattr(main, "_souhaiter", _coupe)
    v = voeux.du_jour(NOEL)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._envoyer_voeux(v, main._destinataires_voeux(v)[0], {"user_id": ADMIN, "chat_id": ADMIN}))
    monkeypatch.setattr(main, "_souhaiter", vrai)
    asyncio.run(main._proposer_voeux())
    assert "Destinataires : *2*" in _recu(monde, ADMIN)[-1]
    _commande("/voeux envoyer noel-2026")
    assert [len(_recu(monde, u)) for u in "123"] == [1, 1, 1]


def test_un_vieux_bouton_nenvoie_pas_les_voeux_du_jour(monde):
    monde.jour = datetime(2027, 1, 1, 9, tzinfo=timezone.utc)
    monde.ajoute(_membre("1", dernier_voeu="noel-2026"))
    msg, _ = _commande("/voeux envoyer noel-2026")
    assert "2027" in msg and "Rien n'est encore parti" in msg and not monde.envois
    _commande("/voeux envoyer nouvel-an-2027")
    assert "année 2027" in _recu(monde, "1")[0], "avoir reçu Noël n'empêche pas de recevoir le Nouvel An"


def test_un_autre_jour_montre_les_prochains(monde):
    monde.jour = datetime(2026, 12, 28, 9, tzinfo=timezone.utc)
    monde.ajoute(_membre("1"))
    msg, s = _commande("/voeux envoyer")
    assert "01/01/2027" in msg and not monde.envois and not s.get("_kb_options")


def test_reserve_a_ladministrateur(monde):
    monde.ajoute(_membre("1"))
    msg, _ = _commande("/voeux envoyer", uid="1")
    assert not monde.envois and "Joyeux" not in msg


# ── Le bot propose de lui-même ───────────────────────────────────────────────────────────────
def test_le_bot_propose_une_seule_fois(monde):
    monde.ajoute(_membre("1"))
    for _ in range(3):
        asyncio.run(main._proposer_voeux())
    assert [c for c, _, _ in monde.envois] == [ADMIN]
    assert "voeux envoyer noel-2026" in str(monde.envois[0][2])


def test_une_proposition_non_remise_est_refaite(monde):
    monde.ajoute(_membre("1")); monde.refuse = {ADMIN}
    asyncio.run(main._proposer_voeux())
    monde.refuse = set()
    asyncio.run(main._proposer_voeux())
    assert len(monde.envois) == 2


@pytest.mark.parametrize("heure,propose", [(4, 0), (6, 1), (19, 1), (21, 0)])
def test_jamais_la_nuit_a_cotonou(monde, heure, propose):
    monde.jour = NOEL.replace(hour=heure)
    monde.ajoute(_membre("1"))
    asyncio.run(main._proposer_voeux())
    assert len(monde.envois) == propose


def test_les_dates_sont_celles_de_cotonou():
    minuit_et_demi = datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)
    assert voeux.du_jour(minuit_et_demi).id == "nouvel-an-2027"
    assert voeux.du_jour(datetime(2026, 12, 25, 23, 30, tzinfo=timezone.utc)) is None


# ── À chacun le sien (demande du Propriétaire, 25/12/2026) ────────────────────────────────────
def _profil(objectif="", domaine="", pays="", nom=""):
    return {"identite": {"nom": nom}, "preferences": {"objectif": objectif, "mots_cles": domaine, "pays_cibles": pays}}


def test_chacun_recoit_le_sien(monde):
    monde.ajoute(_membre("1", profil=_profil("emploi", "comptable", "Togo")),
                 _membre("2", profil=_profil("bourse", "agronomie", "Canada")), _membre("3"))
    monde.comptes = {"1": "Prénomun", "2": "👑 King"}
    _commande("/voeux envoyer")
    un, deux, trois = (_recu(monde, u)[0] for u in "123")
    assert un.startswith("🎄 *Prénomun, joyeux Noël*") and "votre recherche d'un poste de comptable au Togo" in un
    assert deux.startswith("🎄 *Joyeux Noël*") and "votre recherche de bourse en agronomie au Canada" in deux
    assert "vos projets peuvent attendre" in trois
    assert "Reçus : *3*, dont 1 avec le prénom" in _recu(monde, ADMIN)[0]


def test_lapercu_montre_ce_qui_change_sans_nommer_personne(monde):
    monde.ajoute(_membre(ADMIN, profil=_profil("emploi")), _membre("1", profil=_profil("stage", "droit", "Bénin")),
                 _membre("2", profil=_profil("stage")))
    monde.comptes = {ADMIN: "Moimême", "1": "Prénomun"}
    asyncio.run(main._proposer_voeux())
    (apercu,) = _recu(monde, ADMIN)
    assert "*Moimême, joyeux Noël*" in apercu and "• stage (2) : « votre recherche de stage en droit au Bénin »" in apercu
    assert "Prénomun" not in apercu and "Destinataires : *3*" in apercu


def test_avant_linscription_on_lit_laccueil_et_jamais_pour_un_proche():
    dits = {"objectif": "étudier", "domaine": "droit", "pays": ["fr"]}
    s = _membre("1", accueil={"dits": dits})
    assert voeux.recherche(main._faits_pour_ecrire(s)) == "votre projet d'études en droit en France"
    dits["tiers"] = True
    assert voeux.recherche(main._faits_pour_ecrire(s)) == ""


def test_le_nouvel_an_propose_un_seul_geste_le_bon():
    an = voeux._pour(voeux.FETES[1], 2027)
    assert "préparer votre CV." in an.texte("", {"objectif": "emploi"})
    assert "préparer vos candidatures." in an.texte("", {"objectif": "emploi", "cv": True})
    assert "préparer votre dossier" in an.texte("", {"objectif": "bourse"})
    assert "le poste d'infirmière que vous cherchez" in an.texte("", {"objectif": "emploi", "domaine": "infirmière"})


@pytest.mark.parametrize("compte,cv,attendu", [
    ("Awa", "", "Awa"), ("AWA", "", "Awa"), ("Aïcha 🌸", "", "Aïcha"), ("𝓐𝔀𝓪", "", "Awa"), ("jean-paul", "", "Jean-Paul"),
    ("N'dah", "", "N'Dah"), ("TCHIBOZO Awa", "", "Awa"), ("", "Awa TCHIBOZO", "Awa"),
    # Au moindre doute, pas de prénom.
    ("KOFFI JEAN", "", ""), ("", "Awa Tchibozo", ""), ("👑 King", "", ""), ("Boutique Chez Awa", "", ""), ("Mr", "", ""),
    ("user123", "", ""), ("M", "", ""), (".", "", ""), ("", "Candidat", ""), ("محمد", "", ""), ("@awa", "", ""), ("Bcdfg", "", "")])
def test_un_prenom_seulement_sil_est_sur(compte, cv, attendu):
    assert voeux.prenom(compte, cv) == attendu


@pytest.mark.parametrize("domaine", ["Python, SQL", "['Excel', 'Word']", "je sais pas", "*_[x](http://y)", "musulman", ""])
def test_ce_quelle_a_tape_nest_jamais_recopie(domaine):
    for f in voeux.FETES:
        for but in ("emploi", "stage", "bourse", "étudier", "télétravail"):
            assert voeux._pour(f, 2027).texte("", {"objectif": but, "domaine": domaine}) == \
                voeux._pour(f, 2027).texte("", {"objectif": but})


def test_le_prenom_ne_change_que_la_salutation():
    """Aucune religion déduite d'un prénom : même phrase pour toutes et tous."""
    for f in voeux.FETES:
        v = voeux._pour(f, 2027)
        corps = {v.texte(p, {"objectif": "emploi"}).split("\n\n", 1)[1] for p in ("", "Awa", "Pierre", "Aïcha", "Moussa")}
        assert len(corps) == 1
    assert "si vous le fêtez" in voeux._pour(voeux.FETES[0], 2026).texte("Awa")


def test_chaque_domaine_se_dit_avec_son_propre_mot():
    """Relu avant l'envoi : « agronomie » sortait « en informatique »."""
    assert len(set(voeux._DOMAINES.values())) == len(voeux._DOMAINES)
    assert voeux._DOMAINES["agronomie"] == "en agronomie" and voeux._DOMAINES["elevage"] == "dans l'élevage"
    assert voeux._de("électricien") == "d'électricien" and voeux._de("comptable") == "de comptable"


@pytest.mark.parametrize("iso,attendu", [
    ("bj", "au Bénin"), ("fr", "en France"), ("ci", "en Côte d'Ivoire"), ("us", "aux États-Unis"), ("mg", "à Madagascar"),
    ("gb", "au Royaume-Uni"), ("ht", "en Haïti"), ("cd", "en RD Congo"), ("nl", "aux Pays-Bas"), ("mx", "au Mexique"),
    ("ml", "au Mali"), ("ne", "au Niger"), ("ae", "aux Émirats arabes unis"), ("za", "en Afrique du Sud"), ("zz", "")])
def test_au_en_aux(iso, attendu):
    assert voeux.so.dans_pays(iso) == attendu


# ── Le texte ─────────────────────────────────────────────────────────────────────────────────
_PROFILS = [{}, *({"objectif": b, "domaine": d, "pays": p, "cv": c} for b in ("emploi", "stage", "bourse", "étudier", "télétravail")
                  for d in ("", "comptable", "santé") for p in ([], ["bj"], ["ca", "fr"], ["ca", "fr", "be"]) for c in (False, True))]


@pytest.mark.parametrize("fete", voeux.FETES, ids=lambda f: f[0])
def test_chaque_texte_respecte_les_regles(fete):
    """Vouvoiement, sortie facile, une idée, un seul geste, ni rareté, ni promesse, ni vente."""
    for prenom in ("", "Awa"):
        for f in _PROFILS:
            texte = voeux._pour(fete, 2027).texte(prenom, f)
            mots = {m.strip(".,;:!*_\u00a0").lower() for m in texte.replace("'", " ").split()}
            assert not mots & {"tu", "te", "toi", "ton", "ta", "tes", "t", "tiens"}
            assert texte.count("/stop") == 1 and texte.count("écrivez-moi") <= 1
            assert not mots & {"premium", "offre", "garanti", "vite", "gratuit", "%", "http"} and "—" not in texte
            assert "  " not in texte and " ." not in texte and "{" not in texte and "None" not in texte
            assert main._scrub_outbound(texte) == texte and texte.count("*") == 2 and len(texte) < 520


def test_tout_message_automatique_dit_comment_arreter(monde, monkeypatch):
    """Digest et date limite sont lus tels qu'ils partent ; les autres, dans la phrase qui les compose."""
    monde.jour = datetime.now(timezone.utc)
    monde.ajoute(_membre("1"))
    fin = (monde.jour + timedelta(days=3)).strftime("%Y-%m-%d")
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [monde.sessions["1"]])
    monkeypatch.setattr(main.opp_store, "pending", lambda *a: [(1, "Poste", "Orga", "emploi", "", "", "", 80, "", "", "")])
    monkeypatch.setattr(main.opp_store, "all_candidatures", lambda: [(1, "1", "Bourse", fin, "")])
    for nom in ("mark_reminder", "mark_notified"):
        monkeypatch.setattr(main.opp_store, nom, lambda *a: None)
    asyncio.run(main.notify(True))
    digest, limite = _recu(monde, "1")
    assert "/stop" in digest and "%" not in digest and "/stop" in limite
    for debut, fin in (("               f\"🧪 *Petit point testeur*", "await _maj_session"), ("    annonce = (\"📢", "    sent = 0"),
                       ("        msg = (f\"💼 Ton offre", "        try:")):
        bloc = MAIN[MAIN.index(debut):]
        assert "/stop" in bloc[:bloc.index(fin)], debut


# ── Les vœux qu'on nous rend ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ecrit", [
    "Joyeux Noël", "Merci, joyeux noel à toi aussi 🎄", "Bonne et heureuse année 2027 !!", "Meilleurs vœux",
    "Bonne année, santé et prospérité", "happy new year", "Bonne fête à vous et à votre famille"])
def test_on_repond_a_un_voeu(ecrit, _sans_ia_ni_recherche):  # noqa: F811
    msg, s = asyncio.run(main.process_text_message(_membre("1"), ecrit))
    assert msg.startswith("Merci beaucoup") and not _sans_ia_ni_recherche["ia"]
    msg, _ = asyncio.run(main.process_text_message(s, "Amen, à vous aussi"))
    assert msg.startswith("Merci beaucoup") and not _sans_ia_ni_recherche["ia"]


@pytest.mark.parametrize("ecrit", ["merci", "Amen 🙏", "à vous aussi", "Pareillement"])
def test_merci_ne_repond_a_un_voeu_que_sil_vient_de_partir(ecrit, ia_sans_avis):
    def _il_y_a(jours):
        return _membre("1", voeu_recu=(datetime.now(timezone.utc) - timedelta(days=jours)).isoformat())
    msg, s = asyncio.run(main.process_text_message(_il_y_a(0), ecrit))
    assert msg.startswith("Merci beaucoup")
    msg, _ = asyncio.run(main.process_text_message(_il_y_a(5), ecrit))
    assert not msg.startswith("Merci beaucoup")
    msg, _ = asyncio.run(main.process_text_message(s, ecrit))
    assert not msg.startswith("Merci beaucoup")


@pytest.mark.parametrize("ecrit,reste", [
    ("Bonne année, tu as des bourses au Canada ?", "tu as des bourses au Canada ?"),
    ("Joyeux noel je cherche un job", "je cherche un job"),
    ("Bonne année, santé, bonheur. Je cherche un stage", "Je cherche un stage"),
    ("Bonne année scolaire 2027 en France, quelles dates ?", None), ("Meilleurs vœux de réussite", None),
    ("Bonne année santé publique master ?", None), ("Bonjour, je cherche un emploi", None),
    ("bonne formation à Cotonou", None), ("J'ai eu une bonne année", None)])
def test_le_voeu_ne_devient_pas_un_mot_cherche(ecrit, reste):
    assert voeux.sans_voeu(ecrit) == (reste or ecrit)


def test_la_recherche_ne_porte_plus_sur_annee(_sans_ia_ni_recherche):  # noqa: F811
    asyncio.run(main.process_text_message(_membre("1"), "Bonne année, tu as des bourses au Canada ?"))
    assert not any("ann" in str(c).lower() for c in _sans_ia_ni_recherche["recherches"])


def test_un_inconnu_qui_souhaite_noel_est_accueilli():
    msg, _ = asyncio.run(main.process_text_message(_neuf("77"), "Joyeux Noël"))
    assert "NexMove" in msg and not msg.startswith("Merci beaucoup")


# ── WhatsApp d'abord (demande du Propriétaire, 25/12/2026) ────────────────────────────────────
def _wa(uid, heures, **plus):
    """Quelqu'un sur WhatsApp, dont le dernier message reçu date de `heures`."""
    return _membre(uid, channel="whatsapp", dernier_recu=(NOEL - timedelta(hours=heures)).isoformat(), **plus)


def test_whatsapp_recoit_dans_les_24_heures_et_en_premier(monde):
    monde.ajoute(_membre("1"), _wa("22900000001", 2), _wa("22900000002", 22.9), _wa("22900000003", 23.1), _wa("22900000004", 200))
    msg, _ = _commande("/voeux")
    assert "Destinataires : *3* (WhatsApp 2 · Telegram 1)" in msg and "Non joignables sur WhatsApp : 2." in msg
    _commande("/voeux envoyer")
    assert [c for c, _, _ in monde.envois] == ["22900000001", "22900000002", "1", ADMIN]
    assert "Reçus : *3*, dont 0 avec le prénom · Non remis : 0\nWhatsApp 2 · Telegram 1" in _recu(monde, ADMIN)[0]
    _commande("/voeux envoyer")
    assert len(_recu(monde, "22900000001")) == 1


def test_qui_ecrit_plus_tard_dans_la_journee_est_repris(monde):
    monde.ajoute(_wa("22900000001", 60))
    msg, s = _commande("/voeux envoyer")
    assert "plus personne" in msg and "Non joignables sur WhatsApp : 1." in msg and not s.get("_kb_options")
    monde.sessions["22900000001"]["dernier_recu"] = NOEL.isoformat()
    _commande("/voeux envoyer")
    assert len(_recu(monde, "22900000001")) == 1


def test_une_fenetre_fermee_pendant_lenvoi_est_respectee(monde):
    monde.ajoute(_wa("22900000001", 60))
    assert asyncio.run(main._souhaiter(_wa("22900000001", 2), voeux.du_jour(NOEL))) is None and not monde.envois


@pytest.mark.parametrize("champs,ouverte", [
    ({"derniere_activite": 5}, True), ({"derniere_activite": 30}, False), ({"created_at": 5}, True), ({}, False),
    # L'heure du message reçu passe avant l'activité : c'est elle que Meta compte.
    ({"dernier_recu": 30, "derniere_activite": 1}, False), ({"dernier_recu": 1, "derniere_activite": 30}, True)])
def test_la_fenetre_se_lit_aussi_sur_un_compte_davant(monde, champs, ouverte):
    s = {"channel": "whatsapp", **{c: (NOEL - timedelta(hours=h)).isoformat() for c, h in champs.items()}}
    assert main._fenetre_ouverte(s) is ouverte
    assert main._fenetre_ouverte({**s, "channel": "telegram"})


def test_un_numero_whatsapp_ne_part_jamais_chez_telegram(monde):
    """Telegram pourrait répondre par le prénom d'un inconnu. Le nom affiché vient de WhatsApp."""
    monde.comptes = {"22900000001": "Inconnu", "22900000002": "Inconnu", "22900000003": "Inconnu"}
    monde.ajoute(_wa("22900000001", 1, username="Awa"), _wa("22900000002", 1, username="Awa Tchibozo"),
                 _wa("22900000003", 1, username="utilisateur", profil=_profil(nom="Awa TCHIBOZO")))
    _commande("/voeux envoyer")
    un, deux, trois = (_recu(monde, f"2290000000{n}")[0] for n in "123")
    assert un.startswith("🎄 *Awa, joyeux Noël*") and trois.startswith("🎄 *Awa, joyeux Noël*")
    assert deux.startswith("🎄 *Joyeux Noël*"), "rien ne dit lequel des deux est le prénom"


@pytest.mark.parametrize("brut", [{"type": "text", "text": {"body": "/version"}},
                                  {"type": "interactive", "interactive": {"button_reply": {"id": "act:aide"}}}])
def test_un_message_ou_un_bouton_ouvre_la_fenetre(monde, brut):
    monde.ajoute(_wa("22900000001", 60))
    asyncio.run(main.route_incoming("whatsapp", "22900000001", "22900000001", "Awa", brut))
    assert main._fenetre_ouverte(monde.sessions["22900000001"])


def test_un_refus_annonce_apres_coup_par_meta_alerte_une_fois(monkeypatch):
    """Meta répond 200, puis « failed » par le webhook. Sans moyen de paiement, WhatsApp se tait."""
    import json
    dits = []

    class _Requete:
        headers: dict = {}

        def __init__(self, *statuts):
            self.corps = json.dumps({"entry": [{"changes": [{"value": {"statuses": list(statuts)}}]}]}).encode()

        async def body(self):
            return self.corps
    monkeypatch.setattr(main, "_meta_signature_ok", lambda *_: True)
    monkeypatch.setattr(main.pannes, "dire", dits.append)
    main.cache.rendre(main.pannes._PREFIXE + "WhatsApp (paiement)")
    main.pannes._DERNIERE_VERIF.pop("WhatsApp (paiement)", None)
    refus = {"status": "failed", "errors": [{"code": 131042, "title": "x"}]}
    trop_tard = {"status": "failed", "errors": [{"code": 131047, "title": "x"}]}
    for statuts in ([trop_tard], [{"status": "failed"}], [{"status": "sent"}]):
        assert asyncio.run(main.wa_webhook(_Requete(*statuts))) == {"ok": True}
    assert not dits, "un refus propre à une personne n'est pas une panne"
    asyncio.run(main.wa_webhook(_Requete(refus, refus)))
    assert len(dits) == 1 and "Billing Hub" in dits[0] and "Code 131042" in dits[0]
    asyncio.run(main.wa_webhook(_Requete({"status": "delivered"})))
    assert len(dits) == 2 and "répond de nouveau" in dits[1]


def test_un_parrain_sur_whatsapp_apprend_sa_recompense(monde, monkeypatch):
    monde.ajoute(_wa("22900000001", 1))
    par_ici = []

    async def _wa_envoi(to, texte):
        par_ici.append(to)
        return True
    monkeypatch.setattr(main, "wa_text", _wa_envoi)
    monkeypatch.setattr(main.referral_store, "mark_completed", lambda uid: "22900000001")
    monkeypatch.setattr(main.referral_store, "count_completed", lambda uid: main.REFERRAL_GOAL)
    asyncio.run(main._activer_profil({"user_id": "5", "chat_id": "5", "profil": {}, "historique": []}))
    assert par_ici == ["22900000001"] and not monde.envois


# ── /stop : la famille ───────────────────────────────────────────────────────────────────────
# Ils lisent toutes les sessions sans écrire à personne.
_LISENT_SEULEMENT = {"_rapport_testeurs", "_destinataires_voeux"}


def test_aucun_envoi_automatique_noublie_stop():
    """Toute fonction qui parcourt les comptes doit demander `_accepte_messages` (ou `_accepte_offres`,
    ou le réglage de la personne). C'est l'oubli de trois d'entre elles qui a fait ce défaut."""
    parcourt, fautives = set(), []
    for f in ast.walk(ast.parse(MAIN)):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        noms = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(f)
                if isinstance(n, (ast.Attribute, ast.Name))}
        if not noms & {"list_all", "list_active", "all_candidatures"} or "deliver_file" in noms:
            continue
        parcourt.add(f.name)
        ecrit = noms & {"deliver_text", "send_message"} or f.name.endswith("_targets")
        if ecrit and not noms & {"_accepte_messages", "_accepte_offres"}:
            fautives.append(f.name)
    assert {"_broadcast_targets", "_recruit_targets", "notify", "relances", "rappel_testeurs"} <= parcourt
    assert not fautives, fautives
    assert MAIN.count('get("relances_off"') == 2, "le drapeau se lit par _accepte_messages (et par « reprends »)"


def test_diffusion_et_offres_respectent_le_silence(monde, monkeypatch):
    """/stop écrit « non » (voir test_donnees) : un « oui » plus ancien ne survit pas."""
    monkeypatch.setattr(main.accord_store, "reponses", lambda: {"ok": "oui", "stop": "non", "off": "oui"})
    monde.ajoute(_membre("ok"), _membre("stop", relances_off=True), _membre("off", notif={"enabled": False}))
    assert [g["user_id"] for g in main._broadcast_targets({}, actif_jours=0)] == ["ok", "off"]
    assert [g["user_id"] for g in main._recruit_targets(tous=True, actif_jours=0)] == ["ok"]


@pytest.mark.parametrize("plus,attendus", [({}, 1), ({"relances_off": True}, 0), ({"notif": {"enabled": False}}, 1)])
def test_rappels_de_date_limite(monde, monkeypatch, plus, attendus):
    """/stop les arrête, il l'a promis. « /rappels off » les garde, il le dit aussi."""
    monde.ajoute(_membre("1", **plus))
    fin = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
    monde.jour = datetime.now(timezone.utc)
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [])
    monkeypatch.setattr(main.opp_store, "all_candidatures", lambda: [(1, "1", "Bourse", fin, "")])
    monkeypatch.setattr(main.opp_store, "mark_reminder", lambda *a: None)
    assert asyncio.run(main.notify(True))["rappels_deadline"] == attendus


def test_rappels_on_rouvre_la_porte():
    s = _membre("1", accueil={"refus": True})
    assert not main._accepte_messages(s)
    asyncio.run(main.process_text_message(s, "/stop"))
    assert not main._accepte_messages(s)
    asyncio.run(main.process_text_message(s, "/digest"))
    assert not main._get_notif(s)["enabled"], "demander l'aide du digest ne réactive rien"
    asyncio.run(main.process_text_message(s, "/rappels on"))
    assert main._accepte_offres(s)


def test_un_non_a_laccueil_vaut_aussi_pour_le_digest(ia_sans_avis):
    """« Je ne t'écrirai pas de moi-même » tenait jusqu'à l'inscription, puis le digest partait."""
    s = _neuf("88")
    s["accueil"] = {"dits": {}, "poses": [], "attend": "", "en_attente": True}
    msg, s = asyncio.run(main.process_text_message(s, "non"))
    assert "je ne t'écrirai pas" in msg
    s["onboarding_complete"] = True
    assert not main._get_notif(s)["enabled"] and not main._accepte_messages(s)
    asyncio.run(main.process_text_message(s, "continue"))
    assert not main._get_notif(s)["enabled"], "« continue » parle au conseiller, pas des notifications"
    asyncio.run(main.process_text_message(s, "/digest quotidien"))
    assert main._get_notif(s)["enabled"]


def test_la_diffusion_garde_les_paragraphes():
    filtres, msg, envoi, _ = main._parse_broadcast_args("canal:telegram envoyer Bonjour à tous,\n\nDeux  lignes.\nFin")
    assert filtres == {"canal": "telegram"} and envoi and msg == "Bonjour à tous,\n\nDeux  lignes.\nFin"
