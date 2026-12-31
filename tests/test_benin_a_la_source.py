"""Les offres du Bénin prises chez l'employeur, et les sites qui gardent leurs archives en liste (v5.0).

La demande du Propriétaire, le 31/12/2026 : « On commence par les offres au Bénin à enrichir. » Ce jour-là, 44 des 56 offres béninoises en
ligne venaient de deux sites qui refusent la reprise. Aucun test ne touche au réseau : les pages ci-dessous imitent la forme des vraies.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test")

import accueil
import catalogue
import collecte
import db
import employeurs as emp
import offres_publiques as op
import pertinence
import sources_officielles as so


def _servir(monkeypatch, pages: dict):
    lues = []

    async def page(url, delai=30.0, **_):
        lues.append(url)
        t = pages.get(url)
        return SimpleNamespace(status_code=404 if t is None else 200, text=t or "", content=(t or "").encode())

    async def sans_attente(_):
        return None
    monkeypatch.setattr(collecte, "_page", page)
    monkeypatch.setattr(collecte.asyncio, "sleep", sans_attente)
    return lues


def _source(bout: str) -> dict:
    return next(s for s in catalogue.SOURCE_CATALOG if bout in s["url"])


# ── Chez l'employeur ────────────────────────────────────────────────────────────────────────
def _pinpoint(i, lieu, ville="", **k):
    return {"title": f"Poste {i}", "url": f"https://sunking.pinpointhq.com/postings/{i}", "location": {"name": lieu, "city": ville},
            "deadline_at": None, "workplace_type": "onsite", "description": "<p>Vente</p>", **k}


def test_pinpoint_rend_le_format_commun_et_garde_le_texte_pour_la_fiche():
    data = {"data": [_pinpoint(1, "Benin Republic", description="<div>Bac +2 exigé.</div>", key_responsibilities="<ul><li>Vendre</li></ul>",
                               deadline_at="2027-01-20T00:00:00Z")]}
    (o,) = emp.lire({"logiciel": "pinpoint", "id": "x", "nom": "Exemple", "type": "emploi"}, data)
    assert (o["titre"], o["pays"], o["deadline_iso"]) == ("Poste 1 · Exemple", "bj", "2027-01-20")
    assert o["corps"] == "Bac +2 exigé. Vendre"
    assert "corps" not in collecte._avec_fiche(o) and "conditions" in o          # la base ne garde pas le texte entier


def test_benin_city_nest_pas_au_benin():
    data = {"data": [_pinpoint(1, "Nigeria", "Benin City")]}
    assert emp.lire({"logiciel": "pinpoint", "id": "x", "nom": "X", "type": "emploi"}, data)[0]["pays"] == "ng"


def test_toutes_les_offres_du_benin_passent_avant_la_coupe():
    """Sun King : 195 postes dans quatorze pays, dont dix-huit au Bénin. Le partage entre pays n'en gardait que trois."""
    pays = ["Nigeria", "Kenya", "Zambia", "Togo", "Malawi", "Uganda", "Mozambique", "Tanzania", "Cameroon", "South Africa"]
    jobs = [_pinpoint(i, pays[i % 10]) for i in range(150)] + [_pinpoint(200 + i, "Benin Republic") for i in range(18)]
    out = emp.lire({"logiciel": "pinpoint", "id": "x", "nom": "X", "type": "emploi"}, {"data": jobs})
    assert len(out) == emp.PAR_EMPLOYEUR
    assert [o["pays"] for o in out[:18]] == ["bj"] * 18
    assert len({o["pays"] for o in out}) == 11                       # et personne d'autre ne disparaît


_AGL = """<?xml version="1.0"?><rss version="2.0"><channel><item>
<link>https://acareerbyagl.talent-soft.com/job/job-conducteur_10812.aspx</link>
<title>2026-10812 - CONDUCTEUR POLYVALENT D'ENGINS H/F</title>
<description>&lt;p&gt;%s&lt;/p&gt;&lt;p&gt;Date limite de dépôt : 15 janvier 2027&lt;/p&gt;</description>
<pubDate>Wed, 30 Dec 2026 15:55:01 Z</pubDate></item></channel></rss>""" % ("Vous conduisez les engins du terminal. " * 25)


def test_agl_au_benin_la_reference_quitte_le_titre_et_la_date_limite_est_lue(monkeypatch):
    s = _source("acareerbyagl.talent-soft.com")
    assert s["pays"] == "bj" and "jour" not in s                     # le Bénin chaque matin
    _servir(monkeypatch, {s["url"]: _AGL})
    (o,) = [collecte._enrichit(o, s) for o in asyncio.run(collecte.lire_source(s))]
    assert (o["titre"], o["pays"], o["deadline_iso"]) == ("CONDUCTEUR POLYVALENT D'ENGINS H/F", "bj", "2027-01-15")
    assert op.titre_propre(o["titre"]) == "Conducteur polyvalent d'engins h/f" and op.reprise_permise(o)


@pytest.mark.parametrize("hote", ["acareerbyagl", "cfaocareers", "lesopportunites"])
def test_les_autres_pays_se_lisent_une_fois_par_semaine(hote):
    autres = [s for s in catalogue.SOURCE_CATALOG if hote in s["url"] and "jour" in s]
    assert len(autres) >= 8 and {s["jour"] for s in autres} == set(range(7))


@pytest.mark.parametrize("brut, propre", [
    ("Responsable d'Agence - Parakou2, Bénin", "Responsable d'Agence - Parakou, Bénin"),
    ("Responsable d'Agence - Conakry, Guinée(1)", "Responsable d'Agence - Conakry, Guinée"),
])
def test_lapaire_numerote_ses_villes(brut, propre):
    assert collecte._enrichit({"titre": brut, "url": "https://lapaireglasses.applytojob.com/apply/AbCdEfGh12/x"}, _source("applytojob"))["titre"] == propre


def test_mtn_nest_pas_un_poste_international(monkeypatch):
    """Le lecteur du FNUAP marque tout « officiel » et ouvert à toute nationalité. Un poste de MTN au Cameroun est un poste local."""
    s = _source("ehle.fa.em2")

    async def corps(url, delai=30.0):
        return '{"items":[{"requisitionList":[{"Id":"9","Title":"Comptable senior","PrimaryLocation":"Cotonou, Benin","PostedDate":"2026-12-20","PostingEndDate":"2027-01-09"}]}]}'
    monkeypatch.setattr(collecte, "_corps", corps)
    (o,) = asyncio.run(collecte.lire_source(s))
    assert (o["officiel"], o["scope"], o["pays"], o["deadline_iso"]) == (0, "both", "bj", "2027-01-09")


# ── Les cabinets de Cotonou ─────────────────────────────────────────────────────────────────
def _carte(titre, lieu, fin, n):
    return (f'<h3 class="t">{titre}</h3><i class="mdi mdi-map-marker"></i> {lieu}<span class="badge badge-danger">{fin}</span>'
            f'<a href="https://www.talentsplusafrique.com/offres/{n}">Détails</a>')


def test_talents_plus_la_carte_donne_titre_ville_et_date(monkeypatch):
    s = _source("talentsplusafrique")
    _servir(monkeypatch, {s["url"]: "<h2>Offres</h2>" + _carte("Deux (02) cuisiniers (H/F)", "Zinvié, Benin", "05/01/2027", 1)
                          + _carte("Un (01) comptable (Réf : 12)", "Cotonou, Benin", "01/12/2026", 2) + _carte("Chauffeur", "Lomé, Togo", "10/01/2027", 3)})
    out = [collecte._enrichit(o, s) for o in asyncio.run(collecte.lire_source(s))]
    assert [(o["titre"], o["pays"], o["deadline_iso"]) for o in out] == [("Deux (02) cuisiniers (H/F)", "bj", "2027-01-05"), ("Chauffeur", "tg", "2027-01-10")]
    une = op._une({**out[0], "id": "1", "created_at": "2026-12-27"})
    assert une["villes"] == ["zinvie"] and une["direct"], "ses conditions interdisent la reproduction : le lien, rien d'autre"


def test_un_site_odoo_ne_rend_que_les_postes_encore_ouverts(monkeypatch):
    s, base = _source("odoo.com"), "https://falcon-consulting-international.odoo.com/jobs/"

    def page(titre, fin):
        return f'<h1>{titre}</h1><span itemprop="addressLocality">Cotonou</span><span itemprop="addressCountry">Bénin</span><div data-end-time="{fin}"></div>'
    lues = _servir(monkeypatch, {
        s["url"]: "".join(f"<url><loc>{base}{x}</loc></url>" for x in ("comptable-gdiz-390", "vieux-poste-12", "chauffeur-389", "detail/x-391")),
        base + "comptable-gdiz-390": page("Comptable_GDIZ", 1799967600), base + "chauffeur-389": page("Chauffeur", 1790000000),
        base + "vieux-poste-12": "<h1>Vieux poste</h1>"})
    (o,) = asyncio.run(collecte.lire_source(s))
    assert (o["titre"], o["pays"], o["deadline_iso"]) == ("Comptable GDIZ", "bj", "2027-01-14")
    assert lues[1].endswith("-390"), "les plus récents d'abord"


# ── Un site relais garde ses archives en liste ──────────────────────────────────────────────
_LO = "https://www.lesopportunites.com/opportunite/"


def _article(paru, texte):
    return (f'<script>{{"datePublished":"{paru}T09:00:00+00:00"}}</script><div class="col post-content x">{texte}</div>'
            '<div class="related-posts">Autre annonce, date limite : 3 mars 2027</div>')


def _lire_le_relais(monkeypatch, annonces: dict) -> list:
    s = _source(_LO + "benin/")
    liste = "".join(f'<a href="{_LO}{chemin}">{titre}</a>' for chemin, (titre, _, _) in annonces.items())
    _servir(monkeypatch, {s["url"]: liste, **{_LO + c: _article(paru, texte) for c, (_, paru, texte) in annonces.items()}})
    return [collecte._enrichit(o, s) for o in asyncio.run(collecte.lire_source(s))]


def test_le_relais_ne_garde_que_ce_qui_est_encore_ouvert(monkeypatch):
    out = _lire_le_relais(monkeypatch, {
        "benin/avis-de-recrutement/a/ong-recrute-un-comptable/": ("Une ONG recrute un comptable au Bénin", "2026-10-02", "Date limite : 12 janvier 2027."),
        "benin/avis-de-recrutement/a/ong-recrute-un-logisticien/": ("Une ONG recrute un logisticien au Bénin", "2026-12-20", "Télécharger l'avis."),
        "benin/stages/a/une-agence-recrute-six-personnes/": ("Une agence recrute six stagiaires au Bénin", "2026-09-26", "Télécharger l'avis."),
        "benin/avis-de-recrutement/a/banque-recrute-des-caissiers/": ("Une banque recrute des caissiers au Bénin", "2026-12-18", "Date limite : 24 décembre 2026."),
    })
    assert [(o["titre"][:28], o["deadline_iso"], o["pays"]) for o in out] == [("Une ONG recrute un comptable", "2027-01-12", "bj"), ("Une ONG recrute un logistici", "", "bj")]
    assert out[1]["vu_le"] == "2026-12-20" and "vu_le" not in out[0]


def test_le_pays_vient_de_ladresse_pas_de_lemployeur(monkeypatch):
    out = _lire_le_relais(monkeypatch, {
        "gabon/avis-de-recrutement/a/expertise-france-recrute/": ("Expertise France recrute un conseiller au Gabon", "2026-12-26", ""),
        "cote-divoire/stages/a/le-centre-suisse-recrute/": ("Le Centre Suisse recrute un stagiaire en Côte d’Ivoire", "2026-12-26", ""),
        "togo/volontaires/a/le-pnud-recherche-un-volontaire/": ("Le PNUD recherche un volontaire en ligne", "2026-12-26", ""),
    })
    assert [(o["pays"], o["type"]) for o in out] == [("ga", "emploi"), ("ci", "stage"), ("tg", "benevolat")]


def test_sans_date_limite_un_relais_ne_prolonge_pas_lannonce(tmp_path):
    """Le site la montre encore six mois après : « vue ce matin » faisait repartir les 45 jours à chaque collecte."""
    b = db.OppStore(str(tmp_path / "s.db"))
    o = {"titre": "Une ONG recrute un logisticien", "url": _LO + "benin/x/", "type": "emploi", "pays": "bj"}
    assert b.add_source({**o, "vu_le": "2026-12-01"}) and not b.add_source({**o, "vu_le": "2026-12-01"})
    import sqlite3
    con = sqlite3.connect(str(tmp_path / "s.db"))
    assert con.execute("SELECT vu_le FROM sources_offres").fetchone() == ("2026-12-01",)


# ── Un stage n'est pas un emploi ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("titre, dite", [
    ("UNFPA recrute Six (6) Stagiaires au Bénin", "stage"), ("Stage au PNUD Togo 2027", "stage"), ("Offre de Stage COSUMAF", "stage"),
    ("Marketing Intern", "stage"), ("Appel à candidatures – Programme de Bourses", "bourse"),
    ("Responsable des stages", ""), ("Encadreur de stagiaires", ""), ("Assistant chargé des stages et de l'insertion", ""),
    ("International Consultant", ""), ("Backstage Manager", ""), ("Internal Auditor", ""), ("Comptable", ""),
])
def test_la_nature_dite_par_le_titre(titre, dite):
    assert collecte.nature(titre, "https://e.test/1") == dite


def test_la_nature_ne_change_que_les_annonces_rangees_en_emploi():
    assert collecte._enrichit({"titre": "Stage rémunéré à l'OIF", "url": "https://e.test/1"}, {"type": "emploi"})["type"] == "stage"
    assert collecte._enrichit({"titre": "Bourse de stage", "url": "https://e.test/1"}, {"type": "formation"})["type"] == "formation"


# ── Ces postes se retrouvent, et on ne demande pas de partir à qui cherche chez lui ───────────
@pytest.mark.parametrize("titre", ["Area Business Manager, Kilibo", "Sun King Store Executive, Kouande", "Regional Store Coordinator, Atlantique"])
def test_un_poste_de_vente_dit_en_anglais_est_un_poste_commercial(titre):
    assert "commercial*" in pertinence.metiers_du_titre(titre)


def test_un_metier_et_une_ville_ne_disent_pas_partir():
    """Rejoué le 31/12/2026 : « responsable des ressources humaines à Cotonou » recevait « Tu veux partir pour étudier ou pour travailler ? »"""
    for phrase in ("responsable des ressources humaines à Cotonou", "comptable au Bénin", "infirmier à Lomé"):
        cle, question = accueil.prochaine_question(accueil.lire(phrase), pays_connu=True)
        assert cle == "objectif" and "partir" not in question and "emploi, un stage" in question
    assert "partir" in accueil.prochaine_question(accueil.lire("partir au Canada"))[1]


# ── Les règles de reprise ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("url, reprise", [
    ("https://sunking.pinpointhq.com/postings/1", True), ("https://apply.workable.com/j/A", True), ("https://cfaocareers.talent-soft.com/x", True),
    ("https://lapaireglasses.applytojob.com/apply/x", True), ("https://falcon-consulting-international.odoo.com/jobs/x-1", True),
    ("https://autre-site.odoo.com/jobs/x-1", False), ("https://www.talentsplusafrique.com/offres/1", False),
    ("https://www.lesopportunites.com/opportunite/benin/x", False),
])
def test_on_reprend_lemployeur_pas_le_site_qui_refuse(url, reprise):
    assert op.reprise_permise({"url": url}) is reprise


def test_les_sites_qui_interdisent_les_robots_ne_sont_pas_lus():
    actifs = " ".join(s["url"] for s in catalogue.SOURCE_CATALOG)
    assert not [h for h in ("afriqueemplois.com", "cdiscussion.com", "l-frii.com", "unjoblink.org", "ultipro.com", "orabank.net") if h in actifs]


def test_ladresse_sans_apostrophe_est_un_pays():
    assert {so.iso_dans_une_adresse(x) for x in ("cote divoire", "cote d ivoire")} == {"ci"}
