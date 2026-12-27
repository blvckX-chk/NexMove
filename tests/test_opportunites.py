"""« Trouve-moi des opportunités », pour chaque profil et chaque domaine (v4.99).

Mesuré le 27/12/2026 sur treize profils : trois recevaient des portails, l'enseignante qui voulait un programme « entièrement financé »
recevait des postes de la finance, et un bachelier des masters. Les bourses ouvertes à tous ne nomment aucun métier, donc aucune
recherche ne les trouvait. Les personnes et les annonces de ce fichier sont inventées.
"""
import asyncio
import dataclasses
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from test_fil import _inscrit

import collecte
import conditions
import db
import fiches
import main
import pertinence
import recherche as rc

JOUR = datetime.now(timezone.utc).date()
BIENTOT = (JOUR + timedelta(days=40)).isoformat()


def _profil(nat="béninoise", objectif="", mots="", diplome="", annee="", poste="", **prefs):
    return {"preferences": {"objectif": objectif, "mots_cles": mots, "nationalite": nat, **prefs},
            "formation": [{"diplome": diplome, "annee": annee}] if diplome else [], "experience": [{"poste": poste}] if poste else []}


def _o(titre, genre, resume="", **plus):
    return {"titre": titre, "url": f"https://{pertinence.plie(titre)[:12].replace(' ', '')}.example/{len(titre)}", "type": genre, "resume": resume, **plus}


POOL = [
    _o("Infirmier de bloc", "emploi", pays="bj"), _o("Staff Nurse", "emploi", deadline_iso=BIENTOT), _o("Financial Review Officer", "emploi"),
    _o("Développeur web junior", "emploi"), _o("Comptable principal", "emploi", pays="bj"), _o("Chief, Accounts Branch, P-5", "emploi", officiel=1),
    _o("Chargé du développement des compétences", "emploi"), _o("Agricultural Trials Lead", "emploi"),
    _o("Communications Intern", "stage", deadline_iso=BIENTOT), _o("Programme Management Intern", "stage"),
    _o("Global Leaders Scholarship 2027 (Fully Funded)", "bourse", deadline_iso=BIENTOT), _o("Africa Excellence Scholarships", "bourse"),
    _o("Journalism Fellowship 2027", "fellowship"), _o("LLM Scholarships in Human Rights", "bourse"),
    _o("PhD Studentships in any subject", "bourse"), _o("Undergraduate Exchange Program", "bourse"),
    _o("Scholarship for Women in Engineering", "bourse"), _o("Newcastle Municipality Mayoral Bursary", "bourse"),
    _o("Youth Leadership Summit 2027 (Fully Funded)", "formation"), _o("Empowering Youths Across ASEAN Programme", "benevolat"),
    _o("La musique, quelle histoire", "formation"), _o("Comprendre le métier d'entrepreneur", "formation"),
    _o("Startup Accelerator Grants 2027", "bourse"), _o("Seed Funding for African Entrepreneurs", "financement"),
]


@pytest.fixture
def pool(tmp_path, monkeypatch):
    base = db.OppStore(str(tmp_path / "pool.db"))
    base._ensure_feedback()
    for o in POOL:
        base.add_source(o)

    async def _panne(*a, **k):
        raise RuntimeError("pas de modèle")

    async def _rien(*a, **k):
        return None

    async def _vide(*a, **k):
        return []
    for nom, valeur in (("opp_store", base), ("call_groq", _panne), ("semantic_scores", _rien), ("tavily_search", _vide), ("_send_typing", _rien)):
        monkeypatch.setattr(main, nom, valeur)
    return base


def _cherche(profil, demande, session=None):
    r = asyncio.run(main.run_osint(profil, demande, "u", channel="whatsapp", session=session))
    return [o["titre"] for o in r["opportunites"]], r


# ── 1. Une demande large mêle les genres, pour tout métier ───────────────────────────────────────
@pytest.mark.parametrize("mots, attendu", [
    ("infirmier", "Infirmier de bloc"), ("comptabilité", "Comptable principal"), ("développement web", "Développeur web junior"),
    ("agronomie", "Agricultural Trials Lead"), ("journalisme", "Journalism Fellowship 2027"), ("musique", "La musique, quelle histoire")])
def test_chaque_metier_recoit_le_sien_et_un_programme_ouvert(pool, mots, attendu):
    titres, r = _cherche(_profil(mots=mots), "trouve-moi des opportunités")
    assert attendu in titres and r["grounded"]
    assert {"bourse", "fellowship"} & {o["type"] for o in r["opportunites"]} and len(titres) >= 3, titres


def test_developpement_web_nest_pas_le_developpement_des_competences(pool):
    assert "Chargé du développement des compétences" not in _cherche(_profil(mots="développement web"), "trouve-moi des opportunités")[0]


def test_qui_veut_travailler_ne_recoit_que_des_postes(pool):
    _, r = _cherche(_profil(objectif="travailler", mots="infirmier"), "trouve-moi des opportunités")
    assert r["opportunites"] and {o["type"] for o in r["opportunites"]} <= {"emploi", "stage"}


def test_un_metier_nomme_reste_une_recherche_de_ce_metier(pool):
    dem = rc.comprendre(_profil(mots="droit"), "développeur web au Sénégal")
    assert dem.familles == ()


@pytest.mark.parametrize("demande, familles", [
    ("trouve-moi des opportunités", rc.FAMILLES), ("des opportunités : emplois, stages, fellowships", rc.FAMILLES), ("", rc.FAMILLES),
    ("je cherche des bourses et des programmes", rc.FAMILLES[1:]), ("opportunités entièrement financées", rc.FAMILLES[1:]),
    ("fully funded opportunities", rc.FAMILLES[1:]), ("bourse de master", ()), ("un emploi", ()), ("emploi entièrement financé", ()),
    ("je cherche une formation gratuite", ()), ("un stage", (("stage",), rc.FAMILLES[0]))])
def test_les_familles_dune_demande(demande, familles):
    assert rc.comprendre(_profil(mots="droit"), demande).familles == familles


def test_varier_alterne_sans_changer_lordre():
    s = [{"type": "emploi", "n": i} for i in range(3)] + [{"type": "bourse", "n": i} for i in range(2)] + [{"n": 9}]
    assert [(x.get("type"), x["n"]) for x in rc.varier(s, rc.FAMILLES)] == [
        ("emploi", 0), ("bourse", 0), (None, 9), ("emploi", 1), ("bourse", 1), ("emploi", 2)]
    assert rc.varier(s, ()) is s


def test_un_metier_nomme_passe_devant_les_programmes_ouverts(pool):
    """« soudeur » rendait neuf bourses générales et un soudeur, « devops » perdait ses postes (mesuré le 27/12/2026)."""
    for i in range(12):
        pool.add_source({**_o(f"Global Scholarship {i} (Fully Funded)", "bourse", deadline_iso=BIENTOT), "url": f"https://b{i}.example/x"})
    for i in range(4):
        pool.add_source({**_o(f"Senior Welder {i}", "emploi"), "url": f"https://w{i}.example/x"})
    dem = rc.comprendre(_profil(), "soudeur")
    assert {s["type"] for s in asyncio.run(main._sources_du_pool(dem, set()))} == {"emploi"}
    maigre = asyncio.run(main._sources_du_pool(rc.comprendre(_profil(), "infirmier de bloc"), set()))
    assert maigre[0]["titre"] in ("Infirmier de bloc", "Staff Nurse") and len(maigre) == 3
    assert {s["type"] for s in asyncio.run(main._sources_du_pool(rc.comprendre(_profil(), "bourse"), set()))} == {"bourse"}


# ── 2. « Entièrement financé » n'est pas la finance ──────────────────────────────────────────────
def test_entierement_finance_ne_rend_pas_la_finance(pool):
    titres, _ = _cherche(_profil("camerounaise", mots="éducation"), "opportunités à l'étranger entièrement financées")
    assert titres and all("Fully Funded" in t for t in titres), titres


def test_sans_rien_de_finance_on_rend_les_autres(pool, monkeypatch):
    monkeypatch.setattr(rc, "_PAYE", rc.re.compile("jamais ecrit"))
    titres, r = _cherche(_profil(mots="éducation"), "opportunités entièrement financées")
    assert r["grounded"] and set(titres) <= {o["titre"] for o in POOL}


@pytest.mark.parametrize("dit, domaine", [
    ("un poste en finance", "finance"), ("opportunités entièrement financées en agronomie", "agronomie"), ("stage à l'international", ""),
    ("bourse de doctorat", ""), ("fellowships", ""), ("commerce international", "commerce"), ("chargé de recrutement", "recrutement")])
def test_le_sujet_dune_demande(dit, domaine):
    assert rc._sujet_de_la_demande(dit)[0].split()[:1] == domaine.split()[:1]


# ── 3. À qui un programme s'ouvre ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("titre, genre, ouvert", [
    ("Global Leaders Scholarship 2027", "bourse", True), ("University of Leeds International Excellence Scholarships", "bourse", True),
    ("Youth Leadership Camp in Turkiye", "formation", True), ("Mastercard Foundation Scholarship For Africans", "bourse", True),
    ("Scholarship for Women in Engineering", "bourse", False), ("Global Scholarship for Women 2027", "bourse", False),
    ("Global Nursing Scholarship 2027", "bourse", False), ("Global Biodiversity Scholarship 2027", "bourse", False), ("Newcastle Municipality Mayoral Bursary", "bourse", False),
    ("PhD Scholarship in Quantum Optics", "bourse", False), ("Journalism Fellowship", "fellowship", False), ("Fabriquer l'innovation", "formation", False),
    ("New Scholarships in Korea and Sweden", "bourse", False), ("Top 10 Scholarships in Canada", "bourse", False), ("Youth Leadership Officer", "emploi", False)])
def test_un_programme_est_il_ouvert_a_tous(titre, genre, ouvert):
    assert fiches.pour_tous(titre, genre, {}) is ouvert


def test_le_texte_ouvre_ou_ferme_un_programme():
    assert fiches.pour_tous("Beit Programme 2027", "bourse", {"ouvert": 1}) and not fiches.pour_tous("Beit Programme 2027", "bourse", {})
    assert not fiches.pour_tous("Global Scholarship 2027", "bourse", {"domaines": "medicine and nursing"})


def test_un_poste_na_pas_de_fiche():
    poste = {"titre": "PhD Programme Officer", "type": "emploi", "conditions": json.dumps({"ouvert": 1})}
    fiches.completer(poste)
    assert "niveaux" not in poste and "tous_domaines" not in poste


@pytest.mark.parametrize("titre, attendu", [
    ("PhD Studentships", ["doctorat"]), ("Undergraduate, Masters & PhD Programme", ["doctorat", "licence", "master"]), ("CYD Postdoctoral Fellowships", ["postdoctorat"]),
    ("Bourse de licence", ["licence"]), ("LLM Scholarships", ["master"]), ("Geneva Graduate Institute News", []), ("Global Leaders Scholarship", [])])
def test_les_niveaux_quun_titre_nomme(titre, attendu):
    assert fiches.niveaux(titre) == attendu


def test_un_bachelier_ne_recoit_ni_master_ni_doctorat(pool):
    titres, _ = _cherche(_profil(objectif="étudier", diplome="Baccalauréat D", annee=str(JOUR.year), niveau="bac"), "des bourses et des programmes")
    assert "Undergraduate Exchange Program" in titres and not [t for t in titres if "LLM" in t or "PhD" in t]


def test_une_bourse_de_doctorat_met_le_doctorat_devant(pool):
    titres, r = _cherche(_profil("burkinabè", objectif="étudier", mots="biologie", diplome="Master en biologie", annee="2024"), "bourse de doctorat")
    assert r["grounded"] and titres[0] == "PhD Studentships in any subject"


def test_jai_un_master_ne_dit_pas_quon_en_veut_un_autre():
    p = _profil(objectif="étudier", mots="droit", diplome="Master en droit", annee="2024")
    assert "doctorat" in rc.comprendre(p, "j'ai un master, trouve-moi des opportunités").candidat["niveaux"]
    assert rc.comprendre(p, "j'ai une licence et je cherche une bourse de master").candidat["niveaux"] == {"master"}
    assert rc.comprendre(p, "bourse de master").candidat["niveaux"] == {"master"}


def test_une_region_nommee_ferme_le_programme(pool):
    titres = [o["titre"] for o in pool.search_sources(["opportunités"], limit=30, types=("benevolat",), garde=rc.garde(rc.comprendre(_profil("togolaise"), "des opportunités")))]
    assert titres == []
    assert rc.so.pays_reserves("Head of Programme, ASEAN Secretariat")[0] == set() and rc.so.pays_reserves("Grants for South African founders")[0] == {"za"}


def test_dix_ans_dexperience_ne_vont_pas_a_une_diplomee_recente(pool):
    p = _profil(objectif="travailler", mots="comptabilité", diplome="Licence", annee=str(JOUR.year - 4))
    assert "Chief, Accounts Branch, P-5" not in _cherche(p, "trouve-moi des opportunités")[0]
    assert rc._annees_possibles(p) == 7 and rc._annees_possibles(_profil(diplome="Baccalauréat", annee="2015")) is None


# ── 4. La fiche lue à la collecte ────────────────────────────────────────────────────────────────
ARTICLE = ("The Global Leaders Scholarship brings together people from many countries. " * 6
           + "Applicants must be between 18 and 25 years old. All fields of study are eligible. The scholarship covers flights and accommodation. "
           + "An IELTS score of 6.5 is required. Application deadline: 14 March 2027. " + "Selected candidates will follow workshops and visits. " * 5)


def test_la_fiche_garde_age_date_et_ouverture():
    f = fiches.lire(fiches.faire("Global Leaders Scholarship", ARTICLE, date(2026, 12, 27)))
    assert (f["mini"], f["maxis"], f["ouvert"], f["fin"], f["test"][0]) == (18, [25], 1, "2027-03-14", "exige")
    f = fiches.lire(fiches.faire("Global", ARTICLE + "Eligible fields: agriculture and livestock. ", JOUR))
    assert "agriculture and livestock" in f["domaines"]
    assert fiches.faire("Global", "trop court", JOUR) == "" and fiches.faire("Top 10 Scholarships", ARTICLE, JOUR) == ""
    assert fiches.lire("") == fiches.lire("pas du json") == fiches.lire("[1]") == {}


def test_larticle_sans_le_menu_ni_les_voisins():
    page = "Leaders Camp in Turkey\nMenu Free TOEFL test preparation\nLeaders Camp in Turkey\n" + "Texte. " * 200 + "\nYou may also like\nAnother camp aged 40 to 50 years"
    lu = fiches.article("Leaders Camp in Turkey", page)
    assert "TOEFL" not in lu and "Another camp" not in lu and "Texte." in lu
    assert "test" not in conditions.lire("Free TOEFL test preparation by Educational Testing Service.", JOUR)


def test_la_limite_dage_ecarte_et_se_dit(pool):
    pool.add_source(_o("World Leaders Scholarship (Fully Funded)", "bourse", conditions=fiches.faire("World Leaders Scholarship", ARTICLE, JOUR)))
    vieux = _profil(objectif="étudier", mots="droit", diplome="Baccalauréat", annee=str(JOUR.year - 20))
    jeune = _profil(objectif="étudier", mots="droit", diplome="Licence", annee=str(JOUR.year))
    assert "World Leaders Scholarship (Fully Funded)" not in _cherche(vieux, "des bourses et des programmes entièrement financés")[0]
    titres, r = _cherche(jeune, "des bourses et des programmes entièrement financés")
    assert "World Leaders Scholarship (Fully Funded)" in titres and "Âge exigé : entre 18 et 25 ans" in r["message"]


def test_le_domaine_ecrit_dans_la_page_se_cherche(pool):
    fiche = json.dumps({"domaines": "agriculture, forestry and livestock"})
    pool.add_source(_o("Wageningen Programme 2027", "bourse", conditions=fiche))
    assert "Wageningen Programme 2027" in [o["titre"] for o in pool.search_sources(["agronomie"], types=("bourse",))]
    assert "Wageningen Programme 2027" not in [o["titre"] for o in pool.search_sources(["droit"], types=("bourse",))]


def test_une_bourse_de_son_domaine_passe_devant_les_bourses_ouvertes(pool):
    fiche = json.dumps({"domaines": "agriculture, forestry and livestock", "ouvert": 1})
    pool.add_source({**_o("Global Wageningen Scholarship", "bourse", conditions=fiche)})
    bourses = [o["titre"] for o in pool.search_sources(["agronomie"], types=("bourse",))]
    assert bourses[0] == "Global Wageningen Scholarship", bourses
    # Le métier nommé seul : elle reste une offre du métier, pas un complément qu'on coupe à trois.
    for i in range(4):
        pool.add_source({**_o(f"Agronomist {i}", "emploi"), "url": f"https://a{i}.example/x"})
    seul = asyncio.run(main._sources_du_pool(rc.comprendre(_profil(), "agronomie"), set()))
    assert "Global Wageningen Scholarship" in [o["titre"] for o in seul]


def test_une_bourse_demandee_nest_pas_coupee_a_trois(pool):
    for i in range(6):
        pool.add_source({**_o(f"Global Scholarship {i}", "bourse"), "url": f"https://b{i}.example/x"})
    assert len(asyncio.run(main._sources_du_pool(rc.comprendre(_profil(), "bourse en agronomie"), set()))) > 3


def test_vouloir_rester_chez_soi_ne_recule_pas_les_bourses(pool):
    pool.add_source({**_o("World Peace Scholarship", "bourse", deadline_iso=BIENTOT, scope="intl"), "url": "https://paix.example/x"})
    dem = dataclasses.replace(rc.comprendre(_profil(mots="infirmier"), "trouve-moi des opportunités"), portee="local")
    assert "World Peace Scholarship" in [o["titre"] for o in asyncio.run(main._sources_du_pool(dem, set()))][:6]


def test_la_date_ecrite_dans_larticle_devient_lecheance(pool):
    pool.add_source(_o("Beit Scholarships 2027", "bourse", conditions=json.dumps({"fin": BIENTOT})))
    assert next(x for x in pool.search_sources(["bourse"], limit=40, types=("bourse",)) if x["titre"] == "Beit Scholarships 2027")["deadline_iso"] == BIENTOT


def test_le_flux_qui_porte_larticle_donne_la_fiche(monkeypatch):
    flux = ('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>Global Leaders Scholarship</title><link>https://e.example/a</link>'
            f"<description>Court</description><content:encoded>{ARTICLE}</content:encoded></item></channel></rss>")

    class _Rep:
        status_code, content, text, headers = 200, flux.encode(), flux, {}

        def raise_for_status(self):
            return None

    class _Client:
        async def get(self, *a, **k):
            return _Rep()
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    offre = asyncio.run(collecte.fetch_rss("https://e.example/feed"))[0]
    assert fiches.lire(offre["conditions"])["maxis"] == [25]


def test_les_pages_se_lisent_une_fois(pool, monkeypatch):
    for i in range(12):                              # un petit site qui publie beaucoup
        pool.add_source({**_o(f"Bourse {i}", "bourse"), "url": f"https://petit.example/{i}"})
    lues = []

    async def _page(url):
        lues.append(url)
        if "global" in url:
            return {"ok": True, "corps": ARTICLE}
        return {"ok": False, "reason": "injoignable" if "africa" in url else "http 403"}
    monkeypatch.setattr(main, "fetch_url_text", _page)
    assert asyncio.run(main.lire_les_programmes()) == 1 and sum("petit" in u for u in lues) == 8
    premieres = set(lues)
    lues.clear()
    asyncio.run(main.lire_les_programmes())
    assert not {u for u in lues if u in premieres and "africa" not in u}         # un refus ne se retente pas, une panne si
    assert sum("petit" in u for u in lues) == 4
    trouvee = next(o for o in pool.search_sources(["opportunités"], limit=40, types=("bourse",)) if o["titre"].startswith("Global Leaders"))
    assert fiches.lire(trouvee["conditions"])["maxis"] == [25] and trouvee["deadline_iso"] == BIENTOT


def test_une_panne_se_retente_et_le_budget_arrete(pool, monkeypatch):
    lues = []

    async def _page(url):
        lues.append(url)
        return {"ok": False, "reason": "injoignable"}
    monkeypatch.setattr(main, "fetch_url_text", _page)
    asyncio.run(main.lire_les_programmes())
    n = len(lues)
    asyncio.run(main.lire_les_programmes())
    assert n and len(lues) == 2 * n
    asyncio.run(main.lire_les_programmes(budget=-1))
    assert len(lues) == 2 * n


def test_le_flux_neffece_pas_la_fiche_de_la_nuit(pool):
    o = _o("Beit Scholarships 2027", "bourse")
    pool.add_source(o)
    oid = next(i for i, t, _ in pool.a_lire(60, 60) if t == o["titre"])
    pool.ranger_fiche(oid, json.dumps({"maxis": [30], "fin": BIENTOT}))
    pool.add_source({**o, "pays": "gb"})
    lu = next(x for x in pool.search_sources(["opportunités"], limit=40, types=("bourse",)) if x["titre"] == o["titre"])
    assert (lu["pays"], fiches.lire(lu["conditions"])["maxis"], lu["deadline_iso"]) == ("gb", [30], BIENTOT)


# ── 5. Le métier précis, le projet ───────────────────────────────────────────────────────────────
def test_le_poste_precise_le_domaine():
    assert rc.metier_et_atouts(_profil(objectif="travailler", mots="santé", poste="Aide-soignante"))[0] == ["Aide-soignante"]
    assert rc.metier_et_atouts(_profil(objectif="travailler", mots="santé, logistique", poste="Aide-soignante"))[0] == ["Aide-soignante", "logistique"]
    assert rc.metier_et_atouts(_profil(objectif="travailler", mots="logistique", poste="Caissière"))[0] == ["logistique"]
    assert pertinence.precise("Aide-soignante", "santé") and not pertinence.precise("Aide-soignante", "")


@pytest.mark.parametrize("demande", ["un financement pour mon commerce", "je cherche une subvention", "des fonds pour ma boutique"])
def test_financer_un_projet_ne_rend_ni_etudes_ni_postes(pool, demande):
    titres, _ = _cherche(_profil(mots="commerce", objectif="entreprendre"), demande)
    assert set(titres) == {"Startup Accelerator Grants 2027", "Seed Funding for African Entrepreneurs"}


# ── 6. Les offres du matin ───────────────────────────────────────────────────────────────────────
def test_sans_objectif_le_matin_mele_les_genres(pool):
    s = {**_inscrit("matin"), "user_id": "matin", "profil": _profil(mots="infirmier")}
    genres = [o["type"] for o in asyncio.run(main._choisir_ses_offres(s, s["profil"]))]
    assert {"emploi", "bourse", "formation"} <= set(genres[:3]), genres
    s["profil"]["preferences"]["objectif"] = "travailler"
    assert {o["type"] for o in asyncio.run(main._choisir_ses_offres(s, s["profil"]))} == {"emploi"}


def test_le_matin_un_programme_ouvert_nest_pas_juge_sur_son_sens(pool, monkeypatch):
    async def _loin(profil, offres, texte):
        return [0.1] * len(offres)
    monkeypatch.setattr(main, "semantic_scores", _loin)
    s = {**_inscrit("matin"), "user_id": "matin", "profil": _profil(mots="infirmier")}
    offres = asyncio.run(main._choisir_ses_offres(s, s["profil"]))
    assert offres and all(o["type"] != "emploi" for o in offres)


def test_le_matin_respecte_la_limite_dage(pool):
    pool.add_source(_o("World Leaders Scholarship", "bourse", conditions=fiches.faire("World Leaders Scholarship", ARTICLE, JOUR)))
    s = {**_inscrit("matin"), "user_id": "matin", "profil": _profil(objectif="étudier", mots="droit")}
    assert "World Leaders Scholarship" in [o["titre"] for o in asyncio.run(main._choisir_ses_offres(s, s["profil"]))]
    s["historique"] = [{"role": "user", "content": "j'ai 41 ans"}]
    assert "World Leaders Scholarship" not in [o["titre"] for o in asyncio.run(main._choisir_ses_offres(s, s["profil"]))]


# ── 7. Une date que l'organisme ne montre pas ────────────────────────────────────────────────────
def _date(jour):
    return (JOUR + timedelta(days=jour)).isoformat()


def test_la_date_vient_de_nos_sources(pool, monkeypatch):
    pool.add_source({**_o("Protection Information Intern", "stage", "Support UNHCR in Dakar", deadline_iso=_date(5)), "url": "https://relais.example/x"})
    vues = asyncio.run(main._date_vue_ailleurs("Stage HCR Protection Information", JOUR))
    assert vues == [(date.fromisoformat(_date(5)), ["relais.example"])]
    pool.add_source({**_o("Communications Intern", "stage", "UNHCR Protection Information unit", deadline_iso=_date(9)), "url": "https://autre.example/x"})
    assert asyncio.run(main._date_vue_ailleurs("Stage HCR Protection Information", JOUR)) == vues      # le titre doit la nommer

    async def _web(q, n=6):
        return [{"title": "KAUST UNHCR Protection Information Intern", "url": "https://k.example", "content": "Application deadline: 14 March 2027"}]
    monkeypatch.setattr(main, "tavily_search", _web)
    assert asyncio.run(main._date_vue_ailleurs("Stage HCR Protection Information", JOUR)) == vues      # trouvée chez nous : pas de recherche web
    for i in range(2):                           # une session passée, encore sur deux sites, ne passe pas devant celle qui vient
        pool.add_source({**_o("Protection Information Intern", "stage", f"UNHCR {i}", deadline_iso=_date(-20)), "url": f"https://vieux{i}.example/x"})
    assert asyncio.run(main._date_vue_ailleurs("Stage HCR Protection Information", JOUR))[0] == vues[0]
    assert asyncio.run(main._date_vue_ailleurs("KAUST", JOUR)) == []             # un seul mot nomme trop d'annonces


def test_la_date_vient_du_web_la_plus_citee_dabord(pool, monkeypatch):
    seul = ["2 March 2027"]

    async def _web(q, n=6):
        return [{"title": "Hansen Leadership Institute", "url": f"https://{s}.example/a", "content": f"Application deadline: {j}"}
                for s, j in (("un", seul[0]), ("deux", "14 March 2027"), ("trois", "14 March 2027"))] + [{"title": "Autre", "url": "https://x.example", "content": "Deadline: 1 March 2027"}]

    async def _muette(url):
        return ""
    monkeypatch.setattr(main, "tavily_search", _web)
    monkeypatch.setattr(main, "_texte_de_la_page", _muette)
    assert asyncio.run(main._date_vue_ailleurs("Hansen Leadership Institute", date(2026, 12, 27))) == [
        (date(2027, 3, 14), ["deux.example", "trois.example"]), (date(2027, 3, 2), ["un.example"])]
    # Fermée partout sauf sur un site : la date à venir passe devant, même moins citée.
    seul[0] = "30 March 2027"
    assert asyncio.run(main._date_vue_ailleurs("Hansen Leadership Institute", date(2027, 3, 20)))[0][0] == date(2027, 3, 30)


def test_la_date_rapportee_dit_qui_la_rapporte():
    j, a, b = date(2026, 12, 27), date(2026, 12, 29), date(2027, 1, 5)
    un = conditions.ailleurs([(a, ["relais.org"])], [date(2026, 12, 22), a], j)
    assert "D'après relais.org" in un and "celle-là, des deux" in un and "Vérifie-la chez l'organisme" in un
    assert "autre.org dit le" in conditions.ailleurs([(a, ["relais.org"]), (b, ["autre.org"])], [], j)
    assert "C'est fermé" in conditions.ailleurs([(date(2026, 12, 1), ["relais.org"])], [], j)
    assert "Ce n'est pas la date que tu as" in conditions.ailleurs([(a, ["relais.org"])], [b], j)
    v = {"nom": "Stage HCR", "lu": None, "officiel": True, "site": "", "ailleurs": [(a, ["relais.org"])]}
    assert "Je n'ai pas pu lire" in conditions.fiche(v, "c'est ouvert ?", "", j) and "relais.org" in conditions.fiche(v, "c'est ouvert ?", "", j)
    assert "relais.org" in conditions.liste([v, {**v, "nom": "Autre"}], "", "", j)
    assert "relais.org" in conditions.fiche({**v, "lu": conditions.lire("Applicants must be aged between 18 and 30 years.", j)}, "eligible ?", "", j)


def test_une_page_officielle_datee_ne_cherche_pas_ailleurs(monkeypatch):
    async def _page(url):
        return "Application deadline: 14 March 2027. " * 20

    async def _interdit(*a):
        raise AssertionError("inutile")
    monkeypatch.setattr(main, "_texte_de_la_page", _page)
    monkeypatch.setattr(main, "_date_vue_ailleurs", _interdit)
    v = asyncio.run(main._lire_les_conditions("Hansen Leadership Institute", ["https://exemple.org/a"], date(2026, 12, 27)))
    assert v["lu"]["dates"] and "ailleurs" not in v
