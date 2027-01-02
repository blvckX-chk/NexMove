"""La page /offres du site, le message du matin pour la chaîne, l'offre faite aux recruteurs et les avis publiés."""
import asyncio
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import tomllib
from datetime import date, datetime, timedelta, timezone

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
from fastapi.testclient import TestClient

import chaine
import collecte
import db
import extraits
import main
import offres_publiques as op
import pertinence
import temoignages

JOUR = date(2026, 12, 28)


def _o(n, titre, url="https://unvacancies.org/x", **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"{url}/{n}", "resume": "", "date": "", "type": "emploi", "scope": "both", "deadline_iso": "2027-01-20",
            "created_at": f"2026-12-28T05:{n % 60:02d}:00+00:00", "officiel": 0, "national": 0, "pays": "bj", "organisme": "Structure Essai", "eligibles": "", **k}


@pytest.fixture
def pool():
    return op.choisir([
        _o(1, "Comptable principal"), _o(2, "Chauffeur poids lourd", pays="tg"), _o(3, "Bourse de master en agronomie", type="bourse", pays=""),
        _o(4, "Assistant administratif et financier", pays="ci"), _o(5, "Infirmier de santé publique", deadline_iso="2027-01-02"),
        _o(6, "Bourse réservée aux étudiants sud-africains", type="bourse", pays="", eligibles="za")], JOUR)


# ── Ce qu'on a le droit de montrer, et ce qui est vraiment ouvert ────────────────────────────

@pytest.mark.parametrize("url,officiel", [("https://www.emploisbenin.bj/post", 0), ("https://jobsbenin.org/x", 0), ("https://un-site-jamais-lu.example/x", 0),
                                          ("https://fauxunvacancies.org/x", 0), ("https://reliefweb.int/job", 1)])
def test_un_site_qui_na_pas_dit_oui_na_quun_lien(url, officiel):
    """Décision du Propriétaire (28/12/2026) : pour ceux qui refusent la reprise, un titre et le lien chez eux. Un refus l'emporte sur « officiel »."""
    o, = op.choisir([_o(1, "Comptable principal", url=url, officiel=officiel, resume="Le détail de l'annonce, qui appartient à son auteur et ne doit pas sortir d'ici.")], JOUR)
    carte = op.page([o], "", 1, JOUR)["offres"][0]
    assert o["direct"] and o["bref"] == "" and carte["direct"] and carte["url"] == o["url"]
    assert "appartient" not in str(op.fiche([o], o["id"], JOUR))
    assert f"Voir l'offre sur {o['source']} : " in chaine.message(o, JOUR)


def test_un_site_qui_permet_la_reprise_a_sa_page(pool):
    assert not any(o["direct"] for o in pool) and "url" not in op.page(pool, "", 1, JOUR)["offres"][0]
    o, = op.choisir([_o(1, "Comptable principal", resume="Tenir la comptabilité générale de la structure et préparer les états financiers de fin d'ann")], JOUR)
    assert op.fiche([o], o["id"], JOUR)["details"] == [{"nom": "En bref", "texte": "Tenir la comptabilité générale de la structure et préparer les états financiers de fin…"}]
    lues = [{"nom": "Missions", "lignes": ["Tenir la caisse"]}]
    assert op.fiche([o], o["id"], JOUR, lues)["details"] == lues
    assert op._bref({"resume": "Écrire à recrutement@essai.bj avec un dossier complet avant la fin du mois de janvier."}, "x") == ""


@pytest.mark.parametrize("url", ["", "https://www.linkedin.com/jobs/view", "https://facebook.com/groups"])
def test_ce_quune_personne_a_collé_dans_le_bot_y_reste(url):
    assert op.choisir([_o(1, "Comptable principal", url=url)], JOUR) == []


def test_entre_deux_sites_on_garde_lannonce_quon_peut_montrer():
    lus = op.choisir([_o(2, "Comptable principal", url="https://jobsbenin.org/x"), _o(1, "Comptable principal")], JOUR)
    assert [o["direct"] for o in lus] == [False]


@pytest.mark.parametrize("brut,propre", [("EXCLUSIF Niveau BAC+5 UNOPS recrute un spécialiste", "UNOPS recrute un spécialiste"), ("International LuxDev recrute 02 chargés", "LuxDev recrute 02 chargés"),
                                         ("International Sales Manager", "International Sales Manager")])
def test_les_étiquettes_collées_au_titre_tombent(brut, propre):
    assert op.titre_propre(brut) == propre


def test_une_offre_close_ne_paraît_pas():
    assert op.choisir([_o(1, "Comptable principal", deadline_iso="2026-12-27")], JOUR) == []
    assert op.choisir([_o(1, "Comptable principal", deadline_iso="", resume="Applications Close 18 December 2026")], JOUR) == []
    assert len(op.choisir([_o(1, "Comptable principal", deadline_iso="2026-12-28")], JOUR)) == 1


def test_un_site_qui_garde_ses_archives_doit_donner_une_date():
    vieux = _o(1, "Recrutement d'un comptable", url="https://www.gouv.bj/opportunite", officiel=1, national=1, deadline_iso="")
    assert op.choisir([vieux], JOUR) == []
    assert len(op.choisir([{**vieux, "deadline_iso": "2027-01-10"}], JOUR)) == 1


def test_une_liste_un_contact_ou_un_doublon_ne_sont_pas_des_offres():
    lus = op.choisir([_o(1, "15 Best Qualifications to Study in South Africa", type="bourse"), _o(2, "Comptable, écrire à recrutement@essai.bj"),
                      _o(3, "Comptable principal"), _o(4, "Comptable Principal")], JOUR)
    assert [o["titre"] for o in lus] == ["Comptable Principal"]


def test_un_titre_perd_ce_que_le_site_y_a_ajouté():
    assert op.titre_propre("Chargé de projet (H/F) (nouvel onglet)") == "Chargé de projet (H/F)"


def test_la_nationalité_ne_se_dit_que_si_lannonce_la_demande():
    national, reserve = op.choisir([_o(1, "Comptable principal", national=1, officiel=1), _o(2, "Chauffeur", eligibles="bj,tg")], JOUR)[::-1]
    assert op._reserve(national) == "" and op._reserve(reserve) == "Nationalité demandée : Bénin, Togo"


# ── Les adresses ─────────────────────────────────────────────────────────────────────────────

def test_chaque_métier_connu_a_une_rubrique_et_une_seule():
    lignes = [m for _, _, noms in op.FAMILLES.values() for m in noms.split(";")]
    assert sorted(lignes) == sorted(e[0] for e, _ in pertinence._GROUPES)


@pytest.mark.parametrize("chemin,juste", [("", ""), ("benin", "benin"), ("finance/benin", "benin/finance"), ("BENIN", "benin"), ("benin/togo", None),
                                         ("benin/emplois/finance", None), ("zzz", None), ("benin//", "benin"), ("../admin", None),
                                         ("parakou", "benin/parakou"), ("finance/cotonou", "benin/cotonou/finance"), ("togo/cotonou", None), ("benin/cotonou/emplois/finance", None),
                                         ("sans-diplome/benin", "benin/sans-diplome")])
def test_une_adresse_mène_à_une_page_ou_à_aucune(chemin, juste):
    lu = op.lire_chemin(chemin)
    assert (op.ecrire_chemin(lu) if lu is not None else None) == juste


def test_une_page_compte_trie_et_ne_propose_aucun_lien_vide(pool):
    p = op.page(pool, "", 1, JOUR)
    assert p["total"] == 6 and [o["lieu"] for o in p["offres"][:2]] == ["Bénin", "Bénin"]
    assert p["offres"][-1]["titre"].endswith("sud-africains")                       # réservée à d'autres : la dernière
    for groupe in p["filtres"].values():
        for lien in groupe:
            assert op.page(pool, lien["chemin"], 1, JOUR)["total"] == lien["n"] > 0
    assert [x["nom"] for x in p["filtres"]["pays"]][:1] == ["Bénin"]
    assert op.page(pool, "", 1, JOUR)["retirer"] == [] and op.page(pool, "benin/finance", 1, JOUR)["retirer"][0] == {"nom": "Bénin", "chemin": "finance"}
    assert [r["chemin"] for r in op.page(pool, "cotonou/emplois", 1, JOUR)["retirer"]][:3].count("emplois") == 1, "la ville part avec son pays"
    deux = op.page(pool, "benin/finance", 1, JOUR)                              # deux filtres : on en change un, on n'en ajoute pas un troisième
    assert deux["filtres"]["rubriques"] == [] and deux["filtres"]["pays"] and deux["maigre"] and not p["maigre"]


def test_la_pagination_reste_dans_les_bornes():
    pool = op.choisir([_o(n, f"Comptable du site {'abcdefghijklmnopqrstuvwxyz'[n % 26]}{n}") for n in range(65)], JOUR)
    assert [op.page(pool, "", n, JOUR)["page"] for n in (-3, 1, 3, 99)] == [1, 1, 3, 3]
    assert len(op.page(pool, "", 3, JOUR)["offres"]) == 5


def test_une_fiche_mène_à_la_source_et_dit_lurgence(pool):
    o = next(x for x in pool if x["fin"] == "2027-01-02")
    f = op.fiche(pool, o["id"], JOUR)
    assert f["bientot"] and f["fin_dite"] == "2 janvier 2027" and f["url"].startswith("https://unvacancies.org/")
    assert op.fiche(pool, "zzz", JOUR) == {"inconnu": True}
    for v in f["voisins"]:
        assert op.page(pool, v["chemin"], 1, JOUR)["total"] > 0


def test_le_plan_ne_cite_que_des_pages_pleines(pool):
    for c in op.plan(pool):
        assert not op.page(pool, c, 1, JOUR)["maigre"], c


@pytest.fixture
def m(monkeypatch, tmp_path):
    p = str(tmp_path / "n.sqlite")
    for nom, magasin in (("opp_store", db.OppStore(p)), ("recruiter_offer_store", db.RecruiterOfferStore(p)), ("cache", db.Cache(p)), ("temoin_store", db.Temoignages(p))):
        monkeypatch.setattr(main, nom, magasin)
    main._OFFRES_PUBLIQUES.clear()
    alertes = []

    async def _alerte(t):
        alertes.append(t)
        return main._essai_telegram
    monkeypatch.setattr(main, "_essai_telegram", True, raising=False)
    monkeypatch.setattr(main, "_alert_admin", _alerte)
    main.alertes_essai = alertes
    yield main
    main._OFFRES_PUBLIQUES.clear()


_PAGE = """<html><nav><h2>Missions</h2><li>Présentation de nos agences</li></nav><h1>Comptable</h1><h2>Missions</h2><ul><li>Tenir la comptabilité générale</li>
<li>Écrire à rh@essai.bj pour en savoir plus</li></ul><p><strong>Profil recherché :</strong></p><p>Licence en comptabilité et deux ans d'expérience</p>
<h3>Comment postuler</h3><p>Déposer un CV et une lettre de motivation</p><p>Previous Article</p><h3>Missions</h3><p>Une autre annonce du même site</p></html>"""


def test_lessentiel_dune_annonce_se_range_par_rubrique():
    assert extraits.tirer(_PAGE) == [{"nom": "Missions", "lignes": ["Tenir la comptabilité générale"]}, {"nom": "Profil demandé", "lignes": ["Licence en comptabilité et deux ans d'expérience"]},
                                     {"nom": "Pour candidater", "lignes": ["Déposer un CV et une lettre de motivation"]}]
    assert extraits.tirer("<html><h1>Comptable</h1><p>Cette page ne nomme aucune rubrique connue.</p></html>") == []


def test_la_description_donnée_aux_moteurs_évite_le_menu():
    corps = "<h3>Responsibilities</h3><ul>" + "".join(f"<li>Prepare the monthly report number {n}</li>" for n in range(12)) + "</ul><h3>Who is eligible to apply</h3><p>Holders of a degree in finance</p>"
    page = '<script type="application/ld+json">' + json.dumps({"@graph": [{"@type": "JobPosting", "description": corps, "validThrough": "2030-01-01"}]}) + "</script><h2>Missions</h2><p>Un texte du site, pas de l'annonce</p>"
    lu = extraits.tirer(page)
    assert [r["nom"] for r in lu] == ["Missions", "Profil demandé"] and len(lu[0]["lignes"]) == extraits.LIGNES and "2030" not in str(lu)


def _li(*lignes):
    return "<ul>" + "".join(f"<li>{x}</li>" for x in lignes) + "</ul>"


@pytest.mark.parametrize("titre", ["<h3>Vous possédez :</h3>", "<p><b>You might be a strong candidate if you have</b></p>", "<h2>Vous êtes peut-être la bonne personne si…</h2>", "<h3>Exigences</h3>", "<p>Profil du candidat</p>",
                                   "<h3>Profil recherché</h3>", "<h3>Must have</h3>"])
def test_le_profil_se_reconnait_sous_ses_noms(titre):
    lu = extraits.tirer("<h1>Comptable</h1><h3>Missions</h3>" + _li("Tenir la comptabilité générale") + titre + _li("Licence en comptabilité et gestion", "Trois ans d'expérience au moins"))
    assert [(r["nom"], len(r["lignes"])) for r in lu] == [("Missions", 1), ("Profil demandé", 2)]


@pytest.mark.parametrize("titre", ["Expérience client", "Mon profil candidat : se connecter", "Des profils qui structurent : définition du modèle de reporting et des normes", "A truly multicultural experience: you will have the chance to work with people"])
def test_ce_qui_ressemble_a_un_profil_nen_est_pas_un(titre):
    assert "Profil demandé" not in [r["nom"] for r in extraits.tirer(f"<h1>Comptable</h1><h3>Missions</h3><p>Tenir la comptabilité générale</p><h3>{titre}</h3><p>Nous soignons chaque visite de nos boutiques</p>")]


def test_le_diplome_passe_avant_lesprit_dequipe():
    qualites = [f"Avoir le sens de l'organisation et du service, qualité {n}" for n in range(6)]
    lignes = extraits.tirer("<h1>Comptable</h1><h3>Profil recherché</h3>" + _li(*qualites, "Licence en comptabilité", "Permis de conduire valide"))[0]["lignes"]
    assert lignes[:2] == ["Licence en comptabilité", "Permis de conduire valide"] and len(lignes) == extraits.LIGNES


def test_un_intertitre_entre_deux_listes_nest_pas_une_exigence():
    lu = extraits.tirer("<h1>Comptable</h1><h3>Profil recherché</h3>" + _li("Licence en comptabilité") + "<p>Qualités personnelles</p>" + _li("Rigueur et discrétion professionnelle"))
    assert lu[0]["lignes"] == ["Licence en comptabilité", "Rigueur et discrétion professionnelle"]


def test_une_lecture_dancienne_version_se_refait(m):
    _range(m)
    ident = main.opp_store.offres_ouvertes()[0]["id"][:12]
    main.opp_store.ranger_extrait(ident, [{"nom": "Missions", "lignes": ["x"]}], extraits.LECTURE)
    assert main.opp_store.extrait(ident, extraits.LECTURE) and main.opp_store.extrait(ident, extraits.LECTURE + 1) is None


@pytest.fixture
def ouvreur(m, monkeypatch):
    ouvertes = []

    async def _lire(url, avec_html=False):
        ouvertes.append(url)
        return main.page_essai
    monkeypatch.setattr(main, "page_essai", {"ok": True, "html": _PAGE}, raising=False)
    monkeypatch.setattr(main, "fetch_url_text", _lire)
    main._EXTRAITS_RATES.clear()
    return ouvertes


def _regarder(n=1):
    return TestClient(main.app).get(f"/api/offres/{main.opp_store.offres_ouvertes()[n - 1]['id'][:12]}").json()


def test_une_annonce_souvre_une_seule_fois(m, ouvreur):
    _range(m)
    assert [d["nom"] for d in _regarder()["details"]] == ["Missions", "Profil demandé", "Pour candidater"]
    assert _regarder()["details"][0]["lignes"] and len(ouvreur) == 1


@pytest.mark.parametrize("page,essais", [({"ok": False, "reason": "http 403"}, 1), ({"ok": False, "reason": "injoignable"}, 2)])
def test_un_refus_ne_se_retente_pas_une_panne_oui(m, ouvreur, monkeypatch, page, essais):
    _range(m, resume="Tenir la comptabilité générale de la structure, établir les états financiers et suivre la caisse.")
    monkeypatch.setattr(main, "page_essai", page)
    assert _regarder()["details"][0]["nom"] == "En bref"
    _regarder()
    assert len(ouvreur) == 1                                                    # une panne attend une heure
    main._EXTRAITS_RATES.update({k: -99999 for k in main._EXTRAITS_RATES})
    _regarder()
    assert len(ouvreur) == essais


def test_la_page_dun_site_qui_refuse_ne_souvre_pas(m, ouvreur):
    _range(m, url="https://jobsbenin.org/annonce")
    f = _regarder()
    assert f["direct"] and f["details"] == [] and ouvreur == []


def test_une_page_trop_lente_naffiche_rien_mais_sert_au_suivant(m, ouvreur, monkeypatch):
    _range(m)

    async def _lente(url, avec_html=False):
        await asyncio.sleep(.05)
        return {"ok": True, "html": _PAGE}
    monkeypatch.setattr(main, "fetch_url_text", _lente)
    monkeypatch.setattr(main, "_EXTRAIT_S", .01)

    async def _deux():
        o = (await main._offres_publiques())[0]
        premier = await main._extrait(o)
        await asyncio.sleep(.2)
        return premier, await main._extrait(o)
    premier, second = asyncio.run(_deux())
    assert premier == [] and len(second) == 3


def test_le_bot_reprend_lannonce_et_sen_sert_pour_le_dossier(m, ouvreur):
    _range(m)
    s = {"user_id": "u9", "channel": "whatsapp", "historique": [], "profil": {}}
    ident = main.opp_store.offres_ouvertes()[0]["id"][:12]
    msg, s = asyncio.run(main._depuis_une_offre(s, "/start", ident, False, "x"))
    assert "Profil demandé" in msg and "Licence en comptabilité" in msg and "Déposer un CV" in msg
    assert "Licence en comptabilité" in main._offer_ctx_txt(s["offer_ctx"])


def _range(m, n=1, **k):
    o = _o(n, k.pop("titre", "Comptable principal"), deadline_iso=(date.today() + timedelta(days=20)).isoformat(), **k)
    m.opp_store.add_source(o)
    return o


def test_la_commande_chaine_est_réservée(m, monkeypatch):
    _range(m)
    monkeypatch.setattr(main, "_is_admin", lambda s: False)
    s = {"user_id": "u1", "historique": []}
    msg, _ = asyncio.run(main._cmd_chaine(s, "/chaine", "/chaine", "x"))
    assert main.alertes_essai == [] and f"{op.SITE}/chaine" in msg, "tout le monde peut avoir l'adresse, pas les messages à publier"
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    msg, _ = asyncio.run(main._cmd_chaine(s, "/chaine", "/chaine", "x"))
    assert "un emploi au Bénin : le message est sur" in msg and len(main.alertes_essai) == 2 and "*Comptable principal*" in main.alertes_essai[1]
    msg, _ = asyncio.run(main._cmd_chaine(s, "/chaine", "/chaine", "x"))
    assert "Plus rien de neuf" in msg and len(main.alertes_essai) == 2, "ce qui est parti ne se reposte pas"
    msg, _ = asyncio.run(main._cmd_chaine(s, "/chaine programme", "/chaine programme", "x"))
    assert "sept messages par jour" in msg and "*Dimanche* : 7 h" in msg and len(main.alertes_essai) == 2
    msg, _ = asyncio.run(main._cmd_chaine(s, "le lien de la chaîne", "/chaine lien", "x"))
    assert f"{op.SITE}/chaine" in msg and len(main.alertes_essai) == 2


@pytest.mark.parametrize("phrase, oui", [
    ("c'est quoi le lien de la chaîne ?", True), ("vous avez une chaine whatsapp ?", True), ("je veux suivre la chaine", True), ("votre chaîne svp", True),
    ("chaine nexmove", True), ("il y a une chaîne ?", True),
    ("je travaille à la chaîne dans une usine", False), ("je cherche un poste en chaîne logistique", False), ("opérateur sur une chaîne de production", False),
    ("quelle est votre chaîne logistique", False), ("bourse pour la chaîne du froid", False), ("j'ai une chaîne youtube de cuisine", False)])
def test_demander_la_chaine_en_mots_de_tous_les_jours(m, phrase, oui):
    from intentions import _nl_intent_route
    assert (_nl_intent_route(phrase, phrase) == "/chaine lien") is oui
    if oui:
        s = {"user_id": "u-chaine", "channel": "whatsapp", "chat_id": "u-chaine", "etape": "CONVERSATION", "profil": {}, "historique": []}
        msg, _ = asyncio.run(main.process_text_message(s, phrase))
        assert f"{op.SITE}/chaine" in msg, msg[:200]


def test_ladresse_de_la_chaine_nest_ecrite_quune_fois():
    racine = pathlib.Path(__file__).resolve().parent.parent
    ou = [f.name for f in [*(racine / "web").glob("*.html"), *(racine / "vigie").glob("*.mjs"), *(racine / "api").glob("*.py")]
          for _ in range(f.read_text(encoding="utf-8").count("whatsapp.com/channel"))]
    assert ou == ["liens.mjs"]


# ── Les points d'accès, et l'arrivée depuis le site ──────────────────────────────────────────

def test_les_adresses_publiques_ne_disent_que_le_nécessaire(m):
    _range(m)
    c = TestClient(main.app)
    j = c.get("/api/offres?chemin=benin").json()
    assert j["total"] == 1 and "url" not in j["offres"][0] and "resume" not in j["offres"][0]
    assert c.get("/api/offres/" + j["offres"][0]["id"]).json()["url"].startswith("https://unvacancies.org")
    assert c.get("/api/offres?chemin=nimporte").json() == {"inconnu": True}
    assert "chemins" in c.get("/api/offres/plan").json()
    assert "max-age" in c.get("/api/offres").headers["cache-control"]


def _depose(m, qui="patron1", **k):
    n = main.recruiter_offer_store.add({"user_id": qui, "channel": "whatsapp", "chat_id": "1", "username": "x"}, {
        "titre": "Aide comptable", "entreprise": "Cabinet Essai", "lieu": "Cotonou, Bénin", "contrat": "CDD", "description": "Tenue des comptes",
        "profil_recherche": "Appeler le 97 00 00 00 00", "remuneration": "à négocier", "postuler": "+229 97 00 00 00 00", "deadline": "aucune", "en_ligne": True, **k})
    return n


def test_une_annonce_de_recruteur_paraît_sans_son_contact(m):
    n, ancienne, attend = _depose(m), _depose(m, titre="Caissier", en_ligne=False), _depose(m, titre="Vigile")
    for i in (n, ancienne):
        main.recruiter_offer_store.set_status(i, "validee")
    c = TestClient(main.app)
    j = c.get("/api/offres").json()
    assert [o["id"] for o in j["offres"]] == [f"r{n}"], (ancienne, attend)
    brut = c.get(f"/api/offres/r{n}").text
    assert "97 00" not in brut and "+229" not in brut and "Tenue des comptes" in brut and "patron1" not in brut


def test_une_annonce_de_recruteur_disparaît_après_un_mois_ou_un_retrait(m, monkeypatch):
    n = _depose(m)
    main.recruiter_offer_store.set_status(n, "validee")
    jour = datetime.now(timezone.utc).date()
    assert len(main._trier_les_offres_publiques(jour)) == 1
    assert main._trier_les_offres_publiques(jour + timedelta(days=31)) == []
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    msg, _ = asyncio.run(main._cmd_refuser({"user_id": "a", "historique": []}, f"/refuser {n}", f"/refuser {n}", "x"))
    assert "n'est plus sur le site" in msg and main._trier_les_offres_publiques(jour) == []


@pytest.mark.parametrize("canal", ["whatsapp", "telegram", "messenger"])
def test_le_bouton_dune_offre_parle_de_cette_offre(m, canal):
    _range(m)
    ident = TestClient(main.app).get("/api/offres").json()["offres"][0]["id"]
    s = {"user_id": f"arrive_{canal}", "channel": canal, "historique": [], "profil": {}}
    msg, s = asyncio.run(main.process_text_message(s, f"Bonjour NexMove 👋 (réf. src_offre_{ident})"))
    assert "Comptable principal" in msg and "unvacancies.org" in msg and "où tu en es" in msg
    assert s["offer_ctx"]["titre"] == "Comptable principal" and s.get("source") == "src_offre"


def test_le_bot_donne_le_contact_que_le_site_tait(m):
    n = _depose(m)
    main.recruiter_offer_store.set_status(n, "validee")
    s = {"user_id": "arrive_r", "channel": "whatsapp", "historique": [], "profil": {}}
    msg, _ = asyncio.run(main.process_text_message(s, f"/start src_offre_r{n}"))
    assert "+229 97 00 00 00 00" in msg


def test_une_offre_disparue_se_dit_et_un_revenant_garde_son_profil(m):
    s = {"user_id": "revient", "channel": "whatsapp", "historique": [{"role": "user", "content": "salut", "ts": "x"}], "onboarding_complete": True,
         "profil": {"resume": "Comptable à Cotonou", "competences": {}}}
    msg, s = asyncio.run(main.process_text_message(s, "/start src_offre_abcdef"))
    assert "n'est plus en ligne" in msg and s["onboarding_complete"] and s["profil"]["resume"] == "Comptable à Cotonou"


# ── Les recruteurs ───────────────────────────────────────────────────────────────────────────

def test_la_première_annonce_est_gratuite_et_un_refus_ne_la_consomme_pas(m):
    assert main._annonce_gratuite({"titre": "Aide comptable"}) == ""            # sans déposant connu, on ne promet rien
    n = _depose(m)
    o = main.recruiter_offer_store.get(n)
    assert main._annonce_gratuite(o) == "première annonce" and main._diffusion_cost(500, True, o) == 0
    main.recruiter_offer_store.set_status(n, "refusee")
    assert main._annonce_gratuite(main.recruiter_offer_store.get(_depose(m)))
    main.recruiter_offer_store.set_status(_depose(m), "validee")
    suivante = main.recruiter_offer_store.get(_depose(m))
    assert main._annonce_gratuite(suivante) == "" and main._diffusion_cost(10, False, suivante) > 0
    assert main._annonce_gratuite(main.recruiter_offer_store.get(_depose(m, qui="patron2")))


def test_on_ne_réclame_pas_de_crédits_pour_une_annonce_gratuite(m, monkeypatch):
    _depose(m)
    monkeypatch.setattr(main.session_manager, "get", lambda uid: {"user_id": uid, "channel": "telegram", "chat_id": "1", "credits": 0,
                                                                  "dernier_recu": datetime.now(timezone.utc).isoformat()})
    pousses = []

    async def _pousse(s, texte, *a, **k):
        pousses.append(texte)
        return True
    monkeypatch.setattr(main, "_pousser", _pousse)
    assert asyncio.run(main.nudge(True))["nudges_cibles"] == 0 and pousses == []


def test_le_prix_ne_sinvente_pas_et_ne_varie_pas_une_fois_affiché(m, monkeypatch):
    monkeypatch.setattr(main, "RECRUIT_PRIX_FCFA", 0)
    assert "FCFA" not in main._recruit_price_line() and "avant que tu ne paies" in main._recruit_price_line()
    monkeypatch.setattr(main, "RECRUIT_PRIX_FCFA", 12345)                       # un nombre d'essai, pas un tarif
    assert "12\u202f345 FCFA" in main._recruit_price_line()
    assert main._diffusion_cost(5) == main._diffusion_cost(5000, True) == main.DIFFUSION_BASE_COST
    assert TestClient(main.app).get("/api/prix").json() == {"annonce_fcfa": 12345}


def test_qui_a_déjà_publié_ne_se_voit_plus_promettre_la_gratuité(m):
    assert "première annonce est gratuite" in main._recruit_price_line("patron1")
    main.recruiter_offer_store.set_status(_depose(m), "validee")
    assert "première annonce" not in main._recruit_price_line("patron1")


# ── Les avis publiés ─────────────────────────────────────────────────────────────────────────

AVIS = "Il m'a trouvé trois offres de comptable en deux minutes"


def _dit(s, t):
    msg, s = asyncio.run(main.process_text_message(s, t))
    return msg, s


def _personne(uid, nom="Marie", **k):
    return {"user_id": uid, "username": nom, "channel": "whatsapp", "historique": [], "onboarding_complete": True, "profil": {"resume": "Comptable"}, **k}


def test_un_avis_ne_paraît_quaprès_deux_accords(m, monkeypatch):
    c, s = TestClient(main.app), _personne("av1")
    msg, s = _dit(s, f"/avis {AVIS}")
    assert AVIS in msg and [b[1] for b in s["_kb_options"]] == ["tem:nom", "tem:anonyme", "tem:non"]
    assert main.temoin_store.liste("accorde") == []                             # la question n'est pas un accord
    msg, s = _dit(s, "oui")
    assert msg == temoignages.LEQUEL and main.temoin_store.liste("accorde") == []
    msg, s = _dit(s, "sans mon nom")
    avis = main.temoin_store.liste("accorde")
    assert avis[0]["texte"] == AVIS and avis[0]["nom"] == "" and avis[0]["version"] and avis[0]["accorde_le"]
    assert c.get("/api/temoignages").json() == {"avis": []}                     # pas encore relu
    monkeypatch.setattr(main, "_is_admin", lambda x: True)
    _dit(_personne("admin"), f"/temoignages publier {avis[0]['id']}")
    lu = c.get("/api/temoignages").json()["avis"]
    assert lu[0]["texte"] == AVIS and set(lu[0]) == {"texte", "nom", "quand"}
    assert "C'est fait" in _dit(s, "/avis retirer")[0] and c.get("/api/temoignages").json() == {"avis": []}


@pytest.mark.parametrize("bouton,nom,gardes", [("tem:nom", "Marie", 1), ("tem:anonyme", "", 1), ("tem:non", None, 0)])
def test_les_trois_boutons(m, monkeypatch, bouton, nom, gardes):
    s = _personne(f"av_{bouton}")
    _, s = _dit(s, f"/avis {AVIS}")
    envoyes = []

    async def _livre(session, texte, *a, **k):
        envoyes.append(texte)
        return True
    monkeypatch.setattr(main, "deliver_text", _livre)
    asyncio.run(main.handle_action(s, bouton))
    lus = main.temoin_store.liste("accorde")
    assert len(lus) == gardes and (not lus or lus[0]["nom"] == nom) and envoyes
    asyncio.run(main.handle_action(s, "tem:nom"))                               # un second appui ne change plus rien
    assert [x["nom"] for x in main.temoin_store.liste("accorde")] == [x["nom"] for x in lus]


@pytest.mark.parametrize("avis", ["super", "Très bon service, appelez moi au 97 00 00 00 00", "Écrivez à marie@essai.bj, elle confirme que ça aide",
                                  "ça ne marche pas du tout, vos offres sont nulles et fausses", "x" * 401])
def test_ce_quon_ne_propose_pas_de_publier(m, avis):
    msg, s = _dit(_personne("av9"), f"/avis {avis}")
    assert "publier" not in msg and not s.get("temoin_demande")


def test_ni_élève_ni_mineur(m):
    msg, _ = _dit(_personne("av8", historique=[{"role": "user", "content": "je suis en terminale et j'ai 17 ans", "ts": "x"}]), f"/avis {AVIS}")
    assert "publier" not in msg and "entre nous" in msg


def test_les_boutons_tiennent_sur_whatsapp():
    assert all(len(t) <= 20 for t, _ in temoignages.boutons("Marie")) and len(temoignages.boutons("Marie")) <= 3
    assert len(temoignages.question("x" * 400, "Marie")) < 1000


@pytest.mark.parametrize("t,lu", [("non", "non"), ("Non merci", "non"), ("avec mon prénom", "nom"), ("sans nom svp", "anonyme"), ("ok", "lequel"), ("Oui bien sûr !", "lequel"),
                                  ("oui mais je cherche un stage", ""), ("cherche-moi un emploi", ""), ("non je veux dire que je cherche un poste de comptable à Cotonou depuis longtemps", "")])
def test_une_réponse_tapée(t, lu):
    assert temoignages.choix_ecrit(t) == lu


# ── Les dates écrites à côté du lien ─────────────────────────────────────────────────────────

def test_la_liste_dit_quand_ça_ferme(monkeypatch):
    page = """<div><a href="/opportunite/2/recrutement-agent">Recrutement d'un agent de liaison</a><p>Texte</p>
      <a href="/opportunite/2/recrutement-agent">En savoir plus</a><span>Clôture : </span><span>18 Nov 2026 à 12:00</span></div><div><a href="/opportunite/1/recrutement-chef">Recrutement d'un chef de cellule</a>
      <span>Clôture : </span><span>26 Jan 2031 à 10:00</span></div><div><a href="/opportunite/3/recrutement-vigile">Recrutement de deux vigiles</a> Expire dans 8 jours</div>
      <div><a href="/opportunite/4/recrutement-x">Recrutement d'un magasinier</a> Genève, Suisse, Autre pays</div>"""

    async def _page(url, delai):
        return type("R", (), {"status_code": 200, "text": page})()
    monkeypatch.setattr(collecte, "_page", _page)
    lus = asyncio.run(collecte.fetch_html_listing("https://essai.bj/o", r"/opportunite/\d+/", ailleurs=r"([^,()]{3,40}), Autre pays"))
    dans8 = (datetime.now(timezone.utc).date() + timedelta(days=8)).isoformat()
    assert [o.get("deadline_iso") for o in lus] == ["2026-11-18", "2031-01-26", dans8, None]
    assert lus[3]["pays"] == "ch" and lus[0].get("pays") is None
    assert collecte._enrichit(dict(lus[3]), {"national": 1, "pays": "tg", "type": "emploi"})["national"] == 0


# ── Le site ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.skipif(not shutil.which("node"), reason="node absent (présent dans la CI)")
def test_les_pages_du_site():
    r = subprocess.run(["node", "--test", str(RACINE / "tests" / "offres.test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout[-3000:]


def test_un_navigateur_atteint_les_pages_doffres():
    """À partir du 01/04/2025, Cloudflare rend la page 404 à un navigateur sans appeler le Worker."""
    reglages = tomllib.loads((RACINE / "wrangler.toml").read_text(encoding="utf-8"))
    assert str(reglages["compatibility_date"]) < "2025-04-01" and reglages["main"] == "vigie/vigie.mjs"


def test_le_site_mène_aux_offres():
    accueil = (RACINE / "web" / "index.html").read_text(encoding="utf-8")
    assert accueil.count('href="/offres"') >= 2 and "/offres/sitemap.xml" in (RACINE / "web" / "robots.txt").read_text()


@pytest.mark.parametrize("code, attendu", [("tg", "tg"), (" SN ", "sn"), ("fr", "fr"), ("be", "bj"), ("", "bj"), (None, "bj"), ("zz", "bj"), ("' OR 1", "bj")])
def test_le_pays_du_visiteur_compte_sil_est_en_afrique(code, attendu):
    assert op.chez(code) == attendu


def test_chaque_pays_trouve_ses_offres_en_tete():
    """Une page commune mettait le Bénin devant pour un Sénégalais, et la page neuve ne savait pas d'où il vient (29/12/2026)."""
    pool = op.choisir([_o(n, f"Comptable {nom}", pays=iso) for n, (nom, iso) in
                       enumerate((("Dakar", "sn"), ("Lomé", "tg"), ("Cotonou", "bj"), ("Bamako", "ml"), ("Nairobi", "ke")))], JOUR)
    for iso, premier, ici in (("bj", "Bénin", "au Bénin"), ("sn", "Sénégal", "au Sénégal"), ("tg", "Togo", "au Togo")):
        p = op.page(pool, "", 1, JOUR, iso)
        assert p["offres"][0]["lieu"].endswith(premier) and p["dabord"] == ici and p["offres"][-1]["lieu"] == "Nairobi, Kenya"
        assert p["filtres"]["pays"][0]["nom"] == premier
    assert op.page(pool, "", 1, JOUR, "ga")["dabord"] == "", "rien au Gabon : on ne l'annonce pas"
    assert op.page(pool, "benin", 1, JOUR, "sn")["dabord"] == "", "la page d'un pays ne parle pas d'un autre"


def test_la_route_range_selon_le_pays_du_visiteur(monkeypatch):
    pool = op.choisir([_o(1, "Comptable Cotonou"), _o(2, "Chauffeur Dakar", pays="sn")], JOUR)

    async def _pool():
        return pool
    monkeypatch.setattr(main, "_offres_publiques", _pool)
    vues = [asyncio.run(main.api_offres(main.Response(), chez=c))["offres"][0]["lieu"] for c in ("sn", "bj", "", "<x>")]
    assert vues == ["Dakar, Sénégal", "Cotonou, Bénin", "Cotonou, Bénin", "Cotonou, Bénin"]


def test_un_employeur_ne_prend_pas_toute_la_page():
    """Cinq des six offres du Bénin sur l'accueil venaient du même groupe hôtelier (29/12/2026)."""
    metiers = ("Comptable", "Cuisinier", "Réceptionniste", "Jardinier", "Chauffeur")
    masse = [_o(n, f"Le groupe Essai recrute : {m} – Cotonou", organisme="", created_at=f"2026-12-28T09:0{n}:00+00:00") for n, m in enumerate(metiers)]
    autres = [_o(10, "Maison Alizé recrute : Vendeur – Cotonou", organisme=""), _o(11, "Infirmier de santé publique", organisme="Clinique Baobab"),
              _o(12, "Togo : Atelier Cauris recrute un soudeur", organisme="", pays="tg")]
    for chemin in ("", "benin"):
        chez = [o["chez"] for o in op.page(op.choisir(masse + autres, JOUR), chemin, 1, JOUR)["offres"]]
        assert chez[:3].count("Groupe Essai") == 1 and len(chez) == (8 if not chemin else 7), chez
    assert "Soudeur" in op.page(op.choisir(masse + autres, JOUR), "", 1, JOUR)["offres"][-1]["titre"], "le pays passe avant le tour de rôle"


def test_deux_annonces_sans_employeur_connu_gardent_leur_place():
    """Ne pas savoir qui recrute ne fait pas de ces annonces un même employeur."""
    lot = [_o(1, "Soudeur à Cotonou", organisme=""), _o(2, "Menuisier à Cotonou", organisme=""), _o(3, "Maison Alizé recrute : Vendeur", organisme="")]
    lot = [op._une(o) for o in lot]
    assert [o["id"] for o in op._chacun_son_tour(lot)] == [o["id"] for o in lot]


def test_un_visiteur_nattend_jamais_le_tri(m, monkeypatch):
    """Le 30/12/2026 : 503 sur /offres, l'API allait bien, mais elle retriait 8 119 offres pendant que le visiteur attendait."""
    m._OFFRES_PUBLIQUES.update(offres=[{"id": "a", "fin": ""}], jour=date.today())
    monkeypatch.setattr(m, "_trier_les_offres_publiques", lambda jour: time.sleep(1.5) or [{"id": "b", "fin": ""}])

    async def visite():
        veille = asyncio.create_task(m._veiller_offres())
        await asyncio.sleep(.1)
        debut = time.monotonic()
        pendant = await m._offres_publiques()
        attente = time.monotonic() - debut
        await asyncio.sleep(1.8)
        apres = await m._offres_publiques()
        veille.cancel()
        return pendant, attente, apres
    pendant, attente, apres = asyncio.run(visite())
    assert [o["id"] for o in pendant] == ["a"] and attente < .5
    assert [o["id"] for o in apres] == ["b"], "la veille n'a pas retrié la page"


def test_apres_minuit_une_offre_close_hier_ne_se_montre_plus(m):
    hier = datetime.now(timezone.utc).date() - timedelta(days=1)
    m._OFFRES_PUBLIQUES.update(offres=[{"id": "close", "fin": hier.isoformat()}, {"id": "sans-date", "fin": ""}], jour=hier)
    assert [o["id"] for o in asyncio.run(m._offres_publiques())] == ["sans-date"]


def test_une_annonce_nest_jugee_quune_fois_par_jour_sauf_si_elle_change(monkeypatch):
    lues, vrai = [], op._juger
    monkeypatch.setattr(op, "_juger", lambda o, jour: lues.append(o["id"]) or vrai(o, jour))
    monkeypatch.setattr(op, "_JUGEES", {})
    jour = date(2026, 12, 30)
    pool = [{"id": f"x{n}", "type": "emploi", "titre": f"Comptable principal {n}", "organisme": "Essai SARL", "url": f"https://exemple.test/offre/{n}",
             "resume": "", "pays": "bj", "deadline_iso": "2027-01-15", "created_at": "2026-12-29T08:00:00"} for n in range(3)]
    premier = op.choisir(pool, jour)
    assert op.choisir(pool, jour) == premier and lues == ["x0", "x1", "x2"]
    pool[1] = {**pool[1], "deadline_iso": "2026-12-29"}
    assert "x1" not in [o["id"] for o in op.choisir(pool, jour)] and lues[3:] == ["x1"]
    op.choisir(pool[:1], jour + timedelta(days=1))
    assert lues[4:] == ["x0"] and len(op._JUGEES) == 1, "un autre jour se rejuge, et ce qui a quitté la base quitte la mémoire"


# ── Les villes, et les métiers sans diplôme (v4.99.20) ───────────────────────────────────────

def test_aucune_ville_ne_porte_le_nom_dune_autre_page():
    assert not set(op.VILLES) & {*op.PAYS, *op.FAMILLES, *op.RUBRIQUES, op.AILLEURS}
    assert len(op.VILLES) == sum(len(v.split(";")) for v in op.so.VILLES_ECRITES.values()), "une ville écrite dans deux pays"


@pytest.mark.parametrize("pays,titre,villes", [
    ("bj", "Recrutement de serveurs à Abomey-Calavi", ["abomey-calavi"]),            # Abomey est une autre ville
    ("bj", "Un comptable à ABOMEY", ["abomey"]), ("bj", "Aides ménagères à Cotonou et Porto-Novo", ["cotonou", "porto-novo"]),
    ("bj", "Agents à Cotonou, Parakou, Bohicon, Kandi et Djougou", []),              # cinq villes : tout le pays
    ("bj", "Saveur du Bénin recrute", []), ("us", "Driver in Saint-Louis", []), ("sn", "Enseignant à Thiès", ["thies"]), ("ci", "Manutentionnaire", [])])
def test_la_ville_se_lit_dans_le_pays_de_lannonce(pays, titre, villes):
    assert op._villes(pays, titre) == villes


def test_le_titre_dit_la_ville_avant_le_resume():
    assert op._villes("bj", "Un caissier à Parakou", "Le siège est à Cotonou") == ["parakou"] and op._villes("bj", "Un caissier", "Poste basé à Cotonou") == ["cotonou"]


@pytest.mark.parametrize("titre,k,dit", [
    ("Une boutique recrute des serveurs et des barmans à Abomey-Calavi", {}, True), ("Recrutement de quatre aides ménagères", {}, True),
    ("Livreurs à moto", {}, True), ("Conducteurs expérimentés d’autocars", {}, True), ("Agents polyvalents, sans diplôme", {}, True),
    ("Vendeuse", {"resume": "Titulaire d'un BTS commerce exigé"}, False), ("Chauffeur", {"officiel": 1}, False),            # l'ONU demande le secondaire à ses chauffeurs
    ("Conducteur des travaux", {}, False), ("Chef cuisinier", {}, False), ("Responsable vendeurs", {}, False), ("Assistant de direction", {}, False),
    ("Une entreprise recrute un comptable", {}, False), ("Attribution de marché : chauffeurs", {}, False), ("Livreur", {"type": "formation"}, False)])
def test_sans_diplome_ne_se_dit_que_si_rien_nen_demande_un(titre, k, dit):
    assert op.sans_diplome({"titre": titre, "type": "emploi", **k}) is dit


def test_les_pages_de_ville_et_sans_diplome_se_suivent():
    pool = op.choisir([_o(n, t) for n, t in enumerate(("Comptable à Cotonou", "Serveuse à Cotonou", "Serveur à Parakou", "Comptable principal"))], JOUR)
    p = op.page(pool, "benin", 1, JOUR)
    assert [(v["nom"], v["n"], v["chemin"]) for v in p["filtres"]["villes"]] == [("Cotonou", 2, "benin/cotonou"), ("Parakou", 1, "benin/parakou")]
    assert ("Sans diplôme", 2) in [(r["nom"], r["n"]) for r in p["filtres"]["rubriques"]] and not op.page(pool, "", 1, JOUR)["filtres"]["villes"]
    ville = op.page(pool, "cotonou", 1, JOUR)
    assert ville["titre"] == "Offres à Cotonou" and ville["chemin"] == "benin/cotonou" and ville["total"] == 2
    for groupe in ville["filtres"].values():
        for lien in groupe:
            assert op.page(pool, lien["chemin"], 1, JOUR)["total"] == lien["n"] > 0
    sans = op.page(pool, "benin/sans-diplome", 1, JOUR)
    assert sans["total"] == 2 and sans["titre"] == "Métiers accessibles sans diplôme au Bénin" and "expérience ou un permis" in sans["note"] and not p["note"]
    assert op.fiche(pool, pool[0]["id"], JOUR)["lieu"].endswith("Bénin")


def test_la_fiche_propose_lagenda_quand_la_date_est_connue():
    pool = op.choisir([_o(1, "Comptable", deadline_iso="2027-01-20"), _o(2, "Caissier", deadline_iso="")], JOUR)
    vues = {o["titre"]: op.fiche(pool, o["id"], JOUR)["agenda"] for o in pool}
    assert "20270117T080000" in vues["Comptable"] and vues["Caissier"] == ""


@pytest.mark.parametrize("dit,attendu", [
    ("je cherche un travail sans diplôme à Cotonou", {"pays": "benin", "ville": "cotonou", "rubrique": "sans-diplome"}),
    ("boulot sans diplome", {"rubrique": "sans-diplome"}), ("Bonjour, je veux un travail à Parakou svp", {"pays": "benin", "ville": "parakou"}),
    ("j'ai pas le diplôme mais je cherche un boulot", {"rubrique": "sans-diplome"}), ("y a-t-il des offres à Lomé ?", {"pays": "togo", "ville": "lome"}),
    ("j'ai trouvé un travail à Cotonou", None), ("je travaille à Cotonou", None), ("mon travail à Cotonou me fatigue", None), ("j'ai perdu mon travail à Cotonou", None),
    ("je peux postuler sans diplôme à cette bourse ?", None), ("sans diplôme je peux faire quoi ?", None), ("je veux travailler come serveur", None),
    ("l'offre à Cotonou est fermée", None), ("formation sans diplôme à Cotonou", None), ("j'ai un poste de comptable à Cotonou", None)])
def test_ce_quon_demande_au_bot_ouvre_la_meme_page(dit, attendu):
    assert op.demande_locale(dit) == attendu


def _dire(monkeypatch, s, *phrases):
    pool = op.choisir([_o(1, "Serveuse à Cotonou"), _o(2, "Vendeur en boutique"), _o(3, "Comptable à Cotonou", deadline_iso="2099-01-20")], JOUR)

    async def _pool():
        return pool
    monkeypatch.setattr(main, "_offres_publiques", _pool)
    for p in phrases:
        msg, s = asyncio.run(main.process_text_message(s, p))
    return msg, s


@pytest.mark.parametrize("canal", ["whatsapp", "telegram", "messenger"])
def test_un_travail_sans_diplome_repond_des_le_premier_message(monkeypatch, canal):
    neuf = {"user_id": f"neuf-{canal}", "channel": canal, "historique": [], "profil": {}, "etape": "WELCOME"}
    msg, s = _dire(monkeypatch, neuf, "je cherche un travail sans diplôme à Cotonou")
    assert "Serveuse" in msg and "Comptable" not in msg and "expérience ou un permis" in msg and s["accueil"]["attend"] == "domaine"
    msg, s = _dire(monkeypatch, {**neuf, "accueil": None, "historique": []}, "boulot sans diplôme à Parakou")
    assert "Rien d'ouvert à Parakou" in msg and "Serveuse" in msg and "Vendeur" in msg


def test_les_offres_dune_ville_commencent_par_son_metier_et_ne_changent_pas_son_profil(monkeypatch):
    profil = {"preferences": {"mots_cles": "comptable", "pays_cibles": "France"}, "identite": {"nom": "Paul Essai"}}
    s = {"user_id": "inscrit", "channel": "whatsapp", "historique": [], "profil": profil, "etape": "ACTIF", "onboarding_complete": True}
    msg, s = _dire(monkeypatch, s, "des offres à Cotonou ?")
    assert msg.index("Comptable") < msg.index("Serveuse") and s["profil"]["preferences"]["pays_cibles"] == "France"
    assert asyncio.run(main._ai_offres_locales(dict(s), "des offres à Parakou", "", "x", op.demande_locale("des offres à Parakou"))) is None, "la recherche ordinaire prend la suite"
    msg, s = _dire(monkeypatch, s, "la 1")
    assert "Jusqu'au 20 janvier 2099" in msg and "rappelle-moi" in msg


def test_un_metier_nomme_garde_la_vraie_recherche_et_un_recruteur_son_formulaire():
    s = {"user_id": "x", "etape": "ACTIF"}
    for t in ("je cherche un travail de comptable à Cotonou", "je recrute des vendeurs sans diplôme à Cotonou, je veux publier une offre"):
        assert not main._sonde_routage(s, t, t.lower())("offres_locales"), t
