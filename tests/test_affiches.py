"""Une affiche transférée devient une annonce (v4.99.18).

Demande du Propriétaire (30/12/2026) : « commence le chantier des affiches ». Beaucoup d'offres du Bénin ne circulent qu'en photo, dans les groupes.
Ce qui coûte cher ici : un numéro mal lu, une date inventée, une annonce publiée sans que personne ait regardé.
"""
import asyncio
import os
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import affiches
import main
import offres_publiques
import reseaux

PLUS_TARD = datetime.now(timezone.utc).date() + timedelta(days=40)
FIN = affiches._date_ecrite(PLUS_TARD)
AFFICHE = f"""AVIS DE RECRUTEMENT
La société EXEMPLE BTP SARL recrute pour son siège de Parakou (Bénin)
- 02 Comptables (BAC+3 en comptabilité, 2 ans d'expérience)
- 01 Commerciale terrain (BAC, permis A)
Contrat : CDD de 6 mois renouvelable
Salaire : 120 000 FCFA par mois
Pièces à fournir : CV, lettre de motivation, copie de la CIP
Envoyez votre dossier à rh_parakou@exemple-btp.com ou WhatsApp 01 97 00 00 00 / 01 95 00 00 11
Date limite : {FIN}. RCCM RB/COT/20 B 12345 IFU 3202012345678"""
COMPTABLE = {"titre": "Comptables", "entreprise": "EXEMPLE BTP SARL", "lieu": "Parakou (Bénin)", "contrat": "CDD de 6 mois renouvelable", "description": "",
             "profil_recherche": "BAC+3 en comptabilité, 2 ans d'expérience", "remuneration": "120000 FCFA par mois", "date_limite": FIN,
             "pieces": "CV, lettre de motivation, copie de la CIP"}
COMMERCIALE = {**COMPTABLE, "titre": "Commerciale terrain", "profil_recherche": "BAC, permis A"}


# ── 1. Lire sans inventer ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("texte", "lus"), [
    ("Tél : 97 00 00 00 / 95 00 00 11", ["97 00 00 00", "95 00 00 11"]),               # deux numéros, pas un de seize chiffres
    ("+229 01 97 00 00 00", ["+229 01 97 00 00 00"]), ("Contact:0197000000", ["0197000000"]), ("01.97.00.00.00", ["01.97.00.00.00"]),
    ("+228 90 00 00 00 ou +33 6 12 34 56 78", ["+228 90 00 00 00", "+33 6 12 34 56 78"]), ("+234 803 123 4567", ["+234 803 123 4567"]),
    ("97 00 00 00, ou +229 01 97 00 00 00", ["97 00 00 00"]),                              # le même, écrit deux fois
    ("du 31-12-2026 au 25.01.2027, saison 2026 2027", []), ("salaire 25 000 000 FCFA, 200 000 à 300 000", []), ("IFU 3202012345678", []),
    ("rh@exemple.com. www.exemple.com/postuler", ["rh@exemple.com", "www.exemple.com/postuler"]),
])
def test_le_contact_se_lit_au_caractere_pres(texte, lus):
    assert affiches.contacts(texte) == lus


def test_ce_que_le_modele_invente_ne_passe_pas():
    faux = {**COMPTABLE, "lieu": "Cotonou", "remuneration": "150 000 FCFA", "date_limite": "3 mars 2031", "contrat": "CDI",
            "profil_recherche": "BAC+3 en comptabilité, 5 ans d'expérience", "description": "Manager une équipe de douze personnes. Écrire au 01 66 66 66 66."}
    [a] = affiches.ranger({"annonces": [faux, {"titre": "Directeur financier"}, "bruit"]}, AFFICHE)
    assert a["titre"] == "Comptables" and not (a["lieu"] or a["remuneration"] or a["contrat"] or a["description"])
    assert a["profil_recherche"].startswith("BAC+3 en comptabilité\n")                     # le morceau vrai reste
    assert a["deadline"] == FIN                                                            # la date écrite, pas la sienne
    assert "66 66" not in str(a) and a["postuler"].startswith("01 97 00 00 00 · 01 95 00 00 11 · rh_parakou@")


def test_une_affiche_juste_reste_juste():
    un, deux = affiches.ranger({"annonces": [COMPTABLE, COMMERCIALE]}, AFFICHE)
    assert not affiches.manque(un) and un["remuneration"] == "120000 FCFA par mois" and un["lieu"] == "Parakou (Bénin)"
    assert un["profil_recherche"].endswith("À fournir : CV, lettre de motivation, copie de la CIP") and deux["titre"] == "Commerciale terrain"
    une = affiches.en_une([un, deux])
    assert une["titre"] == "Comptables, Commerciale terrain" and "Commerciale terrain : BAC, permis A" in une["description"]


@pytest.mark.parametrize("bruit", [None, [], "texte", {}, {"annonces": None}, {"annonces": [None, 3, {"titre": None}, {"titre": ["a"]}]}])
def test_une_reponse_abimee_ne_casse_rien(bruit):
    assert affiches.ranger(bruit, AFFICHE) == []


def test_sans_modele_le_titre_le_contact_et_la_date_se_lisent():
    [a] = affiches.sans_modele(AFFICHE)
    assert "EXEMPLE BTP" in a["titre"] and a["deadline"] == FIN and "01 97 00 00 00" in a["postuler"]
    assert "01 97" not in a["description"]                                                  # le site ne donne pas le contact
    assert affiches.sans_modele("") == []


def test_un_chiffre_que_les_deux_lecteurs_ne_lisent_pas_pareil_se_dit():
    lus = affiches.contacts("WhatsApp 01 97 00 00 00, rh@exemple.com")
    assert affiches.douteux(lus, "whatsapp 0197000008 rh@exemple.com") == ["01 97 00 00 00"]
    assert affiches.douteux(lus, "+229 97 00 00 00 RH@exemple.com") == [] and affiches.douteux(lus, None) == [] and affiches.douteux(lus, "") == lus


def test_corriger_se_dit_en_une_ligne_et_une_phrase_nest_pas_une_correction():
    assert affiches.corrections("lieu : Parakou\nLa date limite : 20 janvier 2027\nl'entreprise: Exemple SA") == {
        "lieu": "Parakou", "deadline": "20 janvier 2027", "entreprise": "Exemple SA"}
    assert affiches.corrections("contact : https://exemple.com/x") == {"postuler": "https://exemple.com/x"}
    assert affiches.corrections("salaire : aucun") == {"remuneration": ""}
    for phrase in ("le lieu est faux", "Bonjour : je cherche un stage", "lieu : Parakou\nmerci", "", "date"):
        assert affiches.corrections(phrase) == {}


def test_la_meme_affiche_passe_dans_dix_groupes():
    deja = [{"id": 7, "titre": "02 comptables confirmés", "postuler": "+229 01 97 00 00 00"}]
    assert affiches.pareille({"titre": "Comptables", "postuler": "97 00 00 00"}, deja) == deja[0]
    assert affiches.pareille({"titre": "Chauffeur", "postuler": "97 00 00 00"}, deja) is None          # le même recruteur, un autre poste
    assert affiches.pareille({"titre": "Comptables", "postuler": "96 00 00 00"}, deja) is None


# ── 2. L'administrateur transfère, vérifie, publie ───────────────────────────────────────────

@pytest.fixture
def bot(monkeypatch):
    """[(texte, boutons)] envoyés. Le modèle rend deux postes, l'image est lue deux fois pareil."""
    partis, rendu = [], {"annonces": [COMPTABLE]}

    async def dire(session, texte, with_menu=False, options=None):
        partis.append((texte, options or []))
        return True

    async def modele(systeme, demande, **k):
        assert "rh_parakou" not in demande and "97 00 00 00" not in demande                   # le contact ne part pas chez le modèle
        if isinstance(rendu["annonces"], Exception):
            raise rendu["annonces"]
        return rendu

    async def vision(octets, mime="image/jpeg"):
        return AFFICHE

    async def rien(*a, **k):
        return True
    monkeypatch.setattr(main, "deliver_text", dire)
    monkeypatch.setattr(main, "call_groq", modele)
    monkeypatch.setattr(main, "extract_text_vision", vision)
    monkeypatch.setattr(main, "extract_text_image", lambda octets: AFFICHE)
    monkeypatch.setattr(main, "_send_typing", rien)
    monkeypatch.setattr(main, "_alert_admin", rien)
    monkeypatch.setattr(main, "_is_admin", lambda s: s["user_id"] == "u-admin")
    main._OFFRES_PUBLIQUES.clear()
    partis_et = type("Bot", (), {"partis": partis, "rendu": rendu})
    yield partis_et
    for o in main.recruiter_offer_store.list_by_status(None, 500):
        if o["entreprise"] == "EXEMPLE BTP SARL" or "EXEMPLE BTP" in o["titre"]:
            main.recruiter_offer_store.set_status(o["id"], "refusee")
            main.opp_store.retirer_source(main._page_de_lannonce(o["id"]))
    main._OFFRES_PUBLIQUES.clear()


def _admin(**plus):
    return {"user_id": "u-admin", "chat_id": "u-admin", "channel": "whatsapp", "etape": "ACTIF", "onboarding_complete": True, "profil": {}, "historique": [], **plus}


def _transfere(session, legende=""):
    return asyncio.run(main._pas_un_cv(session, {"est_cv": False}, b"\xff\xd8\xff", "cv.jpg", "image", "", legende))


def _dit(session, texte):
    return asyncio.run(main.process_text_message(session, texte))[0]


def _appuie(session, bouton):
    return asyncio.run(main.handle_action(session, bouton))


def test_du_transfert_a_la_publication(bot):
    s = _admin()
    assert _transfere(s) is True
    [(carte, boutons)] = bot.partis
    assert "`rh_parakou@exemple-btp.com`" in carte and "Regarde l'affiche" not in carte and "Pas trouvé" not in carte
    assert [b for b, _ in boutons] == ["✅ Publier", "✏️ Corriger", "🗑️ Jeter"] and all(len(b) <= 20 for b, _ in boutons)
    oid = int(boutons[0][1].split(":")[2])
    assert not asyncio.run(main._offres_publiques()) or f"r{oid}" not in {o["id"] for o in asyncio.run(main._offres_publiques())}     # rien ne part tout seul
    bot.partis.clear()
    _appuie(s, boutons[0][1])
    page = f"{offres_publiques.SITE}/o/r{oid}"
    assert page in bot.partis[-1][0] and any(m.startswith("📌 *Comptables*") and page in m and "97 00" not in m for m, _ in bot.partis)
    offres = asyncio.run(main._offres_publiques())
    assert [o["id"] for o in offres if o["organisme"] == "EXEMPLE BTP SARL"] == [f"r{oid}"]           # une seule fois, alors qu'elle est aussi dans le pool
    fiche = offres_publiques.fiche(offres, f"r{oid}", date.today())
    assert fiche["affiche"] and fiche["lieu"] == "Parakou, Bénin" and "97 00" not in str(fiche) and "rh_" not in str(fiche)
    pool = [o for o in main.opp_store.offres_ouvertes() if o["url"] == page]
    assert len(pool) == 1 and pool[0]["pays"] == "bj" and pool[0]["deadline_iso"] == PLUS_TARD.isoformat() and "97 00" not in pool[0]["resume"]
    _appuie(s, boutons[0][1])                                                              # un second appui ne publie pas deux fois
    assert "déjà en ligne" in bot.partis[-1][0]
    assert "n'est plus sur le site" in _dit(s, f"/refuser {oid}")
    assert not [o for o in main.opp_store.offres_ouvertes() if o["url"] == page] and f"r{oid}" not in {o["id"] for o in asyncio.run(main._offres_publiques())}


def test_le_candidat_recoit_ladresse_entiere(bot):
    """`rh_parakou@…` partait en `rhparakou@…` : le tiret bas était effacé, l'adresse n'existait pas (30/12/2026)."""
    assert "`rh_parakou@exemple-btp.com`" in main._format_recruiter_offer({"titre": "Comptables", "postuler": "rh_parakou@exemple-btp.com ou 01 97 00 00 00"})


def test_corriger_puis_publier(bot):
    s = _admin()
    _transfere(s)
    oid = s["affiche_en_main"]
    carte = _dit(s, "lieu : Cotonou\ncontact : https://exemple.com/postuler")
    assert "📍 Cotonou" in carte and "https://exemple.com/postuler" in carte and s["_kb_options"][0] == ("✅ Publier", f"aff:pub:{oid}")
    assert main.recruiter_offer_store.get(oid)["lieu"] == "Cotonou"
    _appuie(s, f"aff:pub:{oid}")
    assert main.recruiter_offer_store.corriger(oid, {"lieu": "Lomé"}) is False              # publiée, elle ne change plus sous les yeux des gens


def test_sans_contact_ou_close_elle_ne_se_publie_pas(bot):
    s = _admin()
    _transfere(s)
    oid = s["affiche_en_main"]
    carte = _dit(s, "contact : aucun")
    assert "contact" in carte and "✅ Publier" not in [b for b, _ in s["_kb_options"]]
    _appuie(s, f"aff:pub:{oid}")
    assert "⛔" in bot.partis[-1][0] and main.recruiter_offer_store.get(oid)["status"] == "en_attente"
    assert "passée" in _dit(s, "contact : 01 97 00 00 00\ndate : 3 mars 2024")
    s.pop("_kb_options")
    assert "passée" in asyncio.run(main._publier_annonce(s, oid))[0]


def test_plusieurs_postes_plusieurs_cartes_et_corriger_dit_laquelle(bot):
    bot.rendu["annonces"] = [COMPTABLE, COMMERCIALE]
    s = _admin()
    _transfere(s)
    assert len(bot.partis) == 2 and "(1 sur 2)" in bot.partis[0][0] and s["affiche_en_main"] is None
    un, deux = (int(b[0][1].split(":")[2]) for _, b in bot.partis)
    _appuie(s, f"aff:mod:{un}")
    _dit(s, "lieu : Bohicon")
    assert main.recruiter_offer_store.get(un)["lieu"] == "Bohicon" and main.recruiter_offer_store.get(deux)["lieu"] != "Bohicon"
    _appuie(s, f"aff:non:{deux}")
    assert main.recruiter_offer_store.get(deux)["status"] == "refusee"


def test_deux_fois_la_meme_affiche_se_voit(bot):
    s = _admin()
    _transfere(s)
    _transfere(s)
    assert "ressemble à l'annonce #" in bot.partis[-1][0]


def test_deux_lectures_differentes_demandent_un_regard(bot, monkeypatch):
    monkeypatch.setattr(main, "extract_text_image", lambda octets: AFFICHE.replace("01 97 00 00 00", "01 97 00 00 08"))
    _transfere(_admin())
    assert "Regarde l'affiche" in bot.partis[0][0] and "`01 97 00 00 00`" in bot.partis[0][0]


def test_sans_aucun_modele_laffiche_nest_pas_perdue(bot):
    bot.rendu["annonces"] = RuntimeError("plus de modèle")
    _transfere(_admin())
    assert "01 97 00 00 00" in bot.partis[0][0] and "Pas trouvé : l'entreprise et le lieu" in bot.partis[0][0]


def test_une_annonce_en_texte_sans_lien(bot):
    s = _admin()
    assert "Affiche lue" in _dit(s, "/offre " + AFFICHE) and s["_kb_options"]
    assert "manque" in _dit(s, "/offre Une société cherche un comptable à Parakou, urgent, merci de partager")


def test_une_question_et_un_autre_que_ladministrateur_gardent_leur_reponse(bot, monkeypatch):
    async def analyse(session, lu, source=""):
        return "analyse"
    monkeypatch.setattr(main, "_analyze_opportunity_text", analyse)
    _transfere(_admin(), "Je peux postuler ?")
    _transfere(_admin(user_id="u-autre", chat_id="u-autre"))
    assert [m.split("\n")[0] for m, _ in bot.partis] == ["analyse", "analyse"]
    s = _admin(user_id="u-autre", chat_id="u-autre")
    avant = len(bot.partis)
    _appuie(s, "aff:pub:1")
    assert len(bot.partis) == avant                                                         # un bouton forgé ne publie rien


def test_un_diplome_de_ladministrateur_nest_pas_une_annonce(bot, monkeypatch):
    texte = "République du Bénin. Diplôme de licence en gestion, délivré à Marie Dupont. Contact du secrétariat : 01 97 00 00 00"

    async def vision(octets, mime="image/jpeg"):
        return texte
    monkeypatch.setattr(main, "extract_text_vision", vision)
    monkeypatch.setattr(main, "extract_text_image", lambda o: texte)
    bot.rendu["annonces"] = RuntimeError("plus de modèle")
    assert asyncio.run(main._proposer_affiche(_admin(), texte, "")) == []


# ── 3. Le recruteur envoie la sienne ─────────────────────────────────────────────────────────

def _recruteur():
    s = _admin(user_id="u-recruteur", chat_id="u-recruteur")
    asyncio.run(main._recruit_start(s))
    return s


def test_un_recruteur_envoie_son_affiche_au_lieu_de_repondre(bot):
    s = _recruteur()
    assert "Envoie la photo" in s["history" if "history" in s else "historique"][-1]["content"]
    asyncio.run(main.process_cv(s, b"\xff\xd8\xff" + b"0" * 64, "affiche.jpg"))
    recap = bot.partis[-1][0]
    assert "Voici ton annonce" in recap and "Missions principales" in recap                  # la seule case que l'affiche ne remplit pas
    recap = _dit(s, "lieu : Bohicon")
    assert "📍 Bohicon" in recap and s["etape"] == "RECRUIT"
    fin = _dit(s, "Tenir la comptabilité du siège")
    assert "Offre bien reçue" in fin and s["etape"] == "ACTIF" and "recruit_affiche" not in s
    o = main.recruiter_offer_store.list_by_status("en_attente", 1)[0]
    assert o["recruiter_id"] == "u-recruteur" and o["lieu"] == "Bohicon" and "rh_parakou@" in o["postuler"]


def test_tout_est_lu_il_confirme(bot):
    bot.rendu["annonces"] = [{**COMPTABLE, "description": "La société recrute pour son siège"}]
    s = _recruteur()
    asyncio.run(main.process_cv(s, b"\xff\xd8\xff" + b"0" * 64, "affiche.jpg"))
    assert bot.partis[-1][1] == [("✅ Envoyer", "onb:oui")]
    assert "Voici ton annonce" in _dit(s, "non, le lieu est faux") and s["etape"] == "RECRUIT"        # rien ne part sur un « non »
    _appuie(s, "onb:oui")
    assert "Offre bien reçue" in bot.partis[-1][0]


def test_une_photo_illisible_ne_fait_pas_perdre_les_reponses(bot, monkeypatch):
    async def vide(*a, **k):
        return ""
    monkeypatch.setattr(main, "extract_text_vision", vide)
    monkeypatch.setattr(main, "extract_text_image", lambda o: "")
    s = _recruteur()
    _dit(s, "Comptable")
    asyncio.run(main.process_cv(s, b"\xff\xd8\xff" + b"0" * 64, "affiche.jpg"))
    assert "plus nette" in bot.partis[-1][0] and "Nom de l'entreprise" in bot.partis[-1][0] and s["recruit_data"]["titre"] == "Comptable"


# ── 3 bis. L'affiche suffit, et un appui publie partout (v5.13) ───────────────────────────────

PHOTO = b"\xff\xd8\xff" + b"0" * 64


@pytest.fixture
def depot(bot, monkeypatch):
    """Le recruteur, l'administrateur, et trois personnes : une comptable et un plombier au Bénin, une comptable au Sénégal."""
    alertes = []

    async def alerte(texte, options=None):
        alertes.append((texte, options or []))
        return True
    monkeypatch.setattr(main, "_alert_admin", alerte)
    monkeypatch.setattr(main, "_fenetre_ouverte", lambda s: True)
    maintenant = datetime.now(timezone.utc).isoformat()
    gens = {"u-comptable": ("comptabilité", "Bénin"), "u-plombier": ("plomberie", "Bénin"), "u-dakar": ("comptabilité", "Sénégal")}
    for uid, (metier, pays) in gens.items():
        main.session_manager.set(uid, _admin(user_id=uid, chat_id=uid, channel="telegram", derniere_activite=maintenant, dernier_recu=maintenant,
                                             profil={"preferences": {"objectif": "emploi", "mots_cles": metier, "pays_cibles": pays}}))
    bot.alertes = alertes
    bot.rendu["annonces"] = [{**COMPTABLE, "description": "La société recrute pour son siège"}]
    yield bot
    for uid in (*gens, "u-recruteur"):
        main.delete_user_data(uid)


def _depose(bot, **plus):
    """Il envoie son affiche avec « je recrute », sans commande, et confirme."""
    s = _admin(user_id="u-recruteur", chat_id="u-recruteur", **plus)
    main.session_manager.set("u-recruteur", s)
    asyncio.run(main.process_cv(s, PHOTO, "affiche.jpg", "Bonjour, je recrute, voici mon affiche"))
    return s


def test_laffiche_sans_commande_remplit_lannonce(depot):
    s = _depose(depot)
    recap, boutons = depot.partis[-1]
    assert "J'ai rempli ton annonce" in recap and "première annonce est gratuite" in recap and "ne s'affiche pas sur le site" in recap
    assert boutons == [("✅ Envoyer", "onb:oui")] and s["etape"] == "RECRUIT" and "rh_parakou@" in s["recruit_data"]["postuler"]


def test_un_appui_publie_partout_et_seulement_a_qui_ca_va(depot):
    s = _depose(depot)
    _appuie(s, "onb:oui")
    [(carte, boutons)] = depot.alertes
    assert "ce métier : *1*" in carte and "Gratuite : première annonce" in carte and "Déposé par" in carte
    assert [b for b, _ in boutons] == ["✅ Publier", "✏️ Corriger", "❌ Refuser"]
    oid = int(boutons[0][1].split(":")[2])
    depot.partis.clear()
    vus = []

    async def dire(session, texte, with_menu=False, options=None):
        vus.append((session.get("chat_id"), texte))
        return True
    main.deliver_text, avant = dire, main.deliver_text
    try:
        _appuie(_admin(), boutons[0][1])
    finally:
        main.deliver_text = avant
    page = f"{offres_publiques.SITE}/o/r{oid}"
    recu = {c: [t for x, t in vus if x == c] for c in {x for x, _ in vus}}
    assert "rh_parakou@" in recu["u-comptable"][0] and "u-plombier" not in recu and "u-dakar" not in recu
    assert page in recu["u-recruteur"][0] and "poste pourvu" in recu["u-recruteur"][0] and "1 candidat" in recu["u-recruteur"][0]
    assert any(page in x and "97 00" not in x for x in recu["u-admin"])                         # le texte prêt à coller, sans le contact
    assert f"r{oid}" in {o["id"] for o in asyncio.run(main._offres_publiques())} and [o for o in main.opp_store.offres_ouvertes() if o["url"] == page]
    assert page in main._mem_seen(main.session_manager.get("u-comptable"))                       # demain matin, elle ne la reçoit pas une seconde fois
    # Il a trouvé : il l'écrit, et l'annonce disparaît partout.
    assert "est retirée" in _dit(s, "Bonjour, le poste est pourvu")
    assert f"r{oid}" not in {o["id"] for o in asyncio.run(main._offres_publiques())} and not [o for o in main.opp_store.offres_ouvertes() if o["url"] == page]


def test_cest_mon_annonce_dit_apres_laffiche(depot, monkeypatch):
    async def analyse(session, lu, source=""):
        return "analyse"
    monkeypatch.setattr(main, "_analyze_opportunity_text", analyse)
    s = _admin(user_id="u-recruteur", chat_id="u-recruteur")
    asyncio.run(main._pas_un_cv(s, {"est_cv": False}, PHOTO, "cv.jpg", "image", "", ""))
    assert depot.partis[-1][0] == "analyse"                                                   # rien ne disait que l'annonce est à lui
    assert "J'ai rempli ton annonce" in _dit(s, "je veux publier cette annonce") or "J'ai rempli ton annonce" in _dit(s, "/publier")
    s["affiche_lue"] = {"texte": AFFICHE, "le": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()}
    assert "Intitulé du poste" in _dit(s, "/publier")                                         # deux heures après, on repart de zéro


def test_lannonce_collee_dun_bloc_ne_devient_pas_le_nom_du_poste(depot):
    s = _recruteur()
    assert "Voici ton annonce" in _dit(s, AFFICHE) and s["recruit_data"]["titre"] == "Comptables"
    assert not affiches.est_entiere("Écrire à rh@exemple.com") and not affiches.est_entiere("Tenir la caisse, accueillir les clients, ranger le magasin et fermer le soir, sept jours sur sept")


def test_sans_credits_elle_attend_ou_elle_soffre(depot):
    for _ in range(2):
        main.recruiter_offer_store.set_status(main.recruiter_offer_store.add({"user_id": "u-recruteur"}, {"titre": "Magasinier EXEMPLE BTP"}), "validee")
    _appuie(_depose(depot), "onb:oui")
    carte, boutons = depot.alertes[-1]
    assert "solde du recruteur : *0*" in carte and boutons[0][0] == "🎁 L'offrir"
    oid = int(boutons[0][1].split(":")[2])
    _appuie(_admin(), f"aff:pub:{oid}")
    assert "crédits insuffisants" in depot.partis[-1][0] and main.recruiter_offer_store.get(oid)["status"] == "en_attente"
    _appuie(_admin(), boutons[0][1])
    assert main.recruiter_offer_store.get(oid)["status"] == "validee"


def test_seul_le_recruteur_retire_la_sienne_et_un_candidat_est_ecoute(depot):
    s = _depose(depot)
    _appuie(s, "onb:oui")
    oid = int(depot.alertes[-1][1][0][1].split(":")[2])
    autre = _admin(user_id="u-plombier", chat_id="u-plombier")
    _appuie(autre, f"aff:fin:{oid}")
    assert main.recruiter_offer_store.get(oid)["status"] == "en_attente"
    assert asyncio.run(main._ai_pourvu(autre, "le poste est pourvu", "", "", True)) is None


@pytest.mark.parametrize(("dit", "oui"), [
    ("Le poste est pourvu", True), ("poste pourvu", True), ("retire mon annonce", True), ("J'ai trouvé quelqu'un, merci", True), ("on a déjà recruté la personne", True),
    ("supprimez l'annonce svp", True), ("je cherche un poste", False), ("le dossier doit être pourvu d'un timbre", False), ("arrête les offres", False), ("j'ai trouvé un emploi", False)])
def test_dire_que_le_poste_est_pourvu(dit, oui):
    assert bool(affiches.POURVU.search(main.so.plie(dit))) is oui


def test_la_chaine_dit_ce_quune_annonce_deposee_demande(depot):
    [une] = offres_publiques.des_recruteurs([{**affiches.ranger({"annonces": [COMPTABLE]}, AFFICHE)[0], "id": 7, "fin": PLUS_TARD.isoformat(), "decided_at": ""}])
    lu = asyncio.run(main._lire_lannonce(une))
    assert any("BAC+3" in x for x in main.chaine.exigences(une, lu))


# ── 4. Chaque texte à l'heure où il se publie ────────────────────────────────────────────────

LUNDI = date(2027, 1, 4)


@pytest.fixture
def envois(monkeypatch):
    partis, refuse = [], []

    async def programme(jour, autre=0, canaux=()):
        partis.append((jour, canaux))
        return "" if refuse else "sujet"

    async def alerte(texte):
        partis.append(texte)
        return True
    monkeypatch.setattr(main, "_envoyer_le_programme", programme)
    monkeypatch.setattr(main, "_alert_admin", alerte)
    cles = [f"_reseaux:{date(2027, 1, 1) + timedelta(days=i)}:{h}" for i in range(12) for h in reseaux.MOMENTS]
    for c in cles:
        main.cache.set(c, 0, ttl=0)
    return type("E", (), {"partis": partis, "refuse": refuse})


def _a(jour, heure, minute=0):
    return asyncio.run(main._publier_a_lheure(datetime(jour.year, jour.month, jour.day, heure, minute)))


def test_un_canal_une_heure_une_fois(envois):
    assert not _a(LUNDI, 6, 59) and _a(LUNDI, 7) and not _a(LUNDI, 7, 5) and _a(LUNDI, 9, 40) and not _a(LUNDI, 13) and _a(LUNDI, 18, 1) and not _a(LUNDI, 21)
    assert envois.partis == [(LUNDI, ("story", "chaine")), (LUNDI, ("li",)), (LUNDI, ("fb",))]


def test_un_refus_de_telegram_se_rattrape(envois):
    envois.refuse.append(1)
    assert not _a(LUNDI, 18)
    envois.refuse.clear()
    assert _a(LUNDI, 18, 5)


def test_le_kit_le_dimanche_et_un_canal_sans_rien(envois):
    assert _a(date(2027, 1, 1), 7) and "les vœux" in envois.partis[0] and not _a(date(2027, 1, 1), 18)          # un seul rappel ce jour-là
    envois.partis.clear()
    assert not _a(date(2027, 1, 3), 7) and not _a(date(2027, 1, 7), 9) and not envois.partis                    # dimanche ; LinkedIn n'a rien le jeudi
    assert _a(date(2027, 1, 5), 18) and "Facebook" in envois.partis[0]                                          # le kit a le texte Facebook de ce mardi
    assert set(reseaux.CANAUX) == {c for ou in reseaux.MOMENTS.values() for c in ou}
