"""v5.3 : « On a cette offre ? » (le Propriétaire, 31/12/2026), à propos d'un stage rémunéré de la FAO pour l'Afrique.

Non. L'annonce était sortie des flux en septembre, et le site où l'on postule était déjà fermé, pour quatre jours, douze heures avant la date limite."""
import asyncio
import html
import json
import os
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import catalogue
import chaine
import collecte
import dates
import db
import guichets
import main
import offres_publiques as op
import pertinence

JOUR = date(2026, 12, 27)                 # l'horloge des tests


# ── Remonter les vieux appels ─────────────────────────────────────────────────────────

def _article(titre="Stage FAO 2027", paru="2026-12-20", corps="Application Deadline: January 31, 2027. Open to young people.", rubriques=("internships",), n=1, en_dict=False):
    classes = ["post", *(f"category-{r}" for r in rubriques)]
    return {"date": f"{paru}T08:00:00", "link": f"https://exemple.org/{n}/", "title": {"rendered": titre}, "content": {"rendered": f"<p>{corps}</p>"},
            "class_list": dict(enumerate(classes)) if en_dict else classes}


def _lus(*articles):
    return collecte.lire_articles(list(articles), JOUR)


def test_un_appel_de_septembre_encore_ouvert_est_garde():
    (o,) = _lus(_article(paru="2026-09-21"))
    assert (o["titre"], o["deadline_iso"], o["type"], o["date"]) == ("Stage FAO 2027", "2027-01-31", "emploi", "2026-09-21")
    assert "vu_le" not in o, "sa date limite suffit à dire qu'il est ouvert"


def test_un_appel_clos_ou_trop_vieux_pour_quon_sache_est_laisse():
    assert _lus(_article(corps="Application Deadline: December 1, 2026.")) == []
    assert _lus(_article(paru="2026-10-01", corps="Apply on the official website.")) == []
    (o,) = _lus(_article(paru="2026-12-20", corps="Apply on the official website."))
    assert o["vu_le"] == "2026-12-20", "sans date limite, sa fraîcheur part de sa parution, pas d'aujourd'hui"


@pytest.mark.parametrize("rubriques, genre", [
    (("internships", "opportunities"), "emploi"), (("jobs-and-internships", "volunteering"), "benevolat"), (("grants",), "financement"), (("fellowships",), "fellowship"),
    (("masters", "scholarships"), "bourse"), (("training",), "formation"), (("africa",), None)])
def test_la_rubrique_du_site_range_larticle(rubriques, genre):
    assert [o.get("type") for o in _lus(_article(rubriques=rubriques), _article(rubriques=rubriques, en_dict=True))] == [genre, genre]


def test_les_conseils_et_les_listes_ne_sont_pas_des_offres():
    assert _lus(_article(rubriques=("blog",)), _article(rubriques=("how-to-series",)), _article(titre="Top 10 Scholarships in Canada")) == []
    for t in ("Applying to Canadian Universities? 5 Essential Tips to Improve Your Chances", "How to Write a Winning Cover Letter"):
        assert pertinence.pas_une_offre(t), t
    for t in ("How to Code Free Online Course 2027", "How to Design and Evaluate Sustainability Projects", "MQA Bursary 2027: Eligibility and How to Apply"):
        assert not pertinence.pas_une_offre(t), t


class _Page:
    def __init__(self, articles, code=200):
        self.status_code, self.content = code, json.dumps(articles).encode()

    def json(self):
        return json.loads(self.content)


def _site(monkeypatch, pages):
    demandes = []

    async def _page(url, delai=30.0):
        demandes.append(url)
        return pages[min(len(demandes), len(pages)) - 1]
    monkeypatch.setattr(collecte, "_page", _page)
    return demandes


async def _tout(gen):
    return [o async for page in gen for o in page]


def test_on_tourne_les_pages_jusqua_la_derniere(monkeypatch):
    pleine = [_article(n=n) for n in range(collecte.PAR_PAGE)]
    demandes = _site(monkeypatch, [_Page(pleine), _Page(pleine[:3])])
    assert len(asyncio.run(_tout(collecte.lire_archives("https://exemple.org/wp-json/wp/v2/posts?per_page=100", date(2026, 7, 30))))) == 103
    assert [u.split("&", 1)[1] for u in demandes] == ["after=2026-07-30T00:00:00&page=1", "after=2026-07-30T00:00:00&page=2"]


def test_une_derniere_page_pleine_nest_pas_une_panne_un_refus_si(monkeypatch):
    pleine = [_article(n=n) for n in range(collecte.PAR_PAGE)]
    _site(monkeypatch, [_Page(pleine), _Page({"code": "rest_post_invalid_page_number"}, 400)])
    assert len(asyncio.run(_tout(collecte.lire_archives("https://e.org/x?a=1", JOUR)))) == 100
    _site(monkeypatch, [_Page([], 403)])
    with pytest.raises(OSError):
        asyncio.run(_tout(collecte.lire_archives("https://e.org/x?a=1", JOUR)))


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "opp_store", db.OppStore(str(tmp_path / "o.db")))
    monkeypatch.setattr(main, "_short", lambda u: u)
    db.cache.clear() if hasattr(db.cache, "clear") else [db.cache.set(c, 1, 0) for p in ("archives:", "guichet:") for c in db.cache.cles(p)]
    yield main.opp_store
    [db.cache.set(c, 1, 0) for p in ("archives:", "guichet:") for c in db.cache.cles(p)]


def test_une_remontee_par_mois_et_par_site_et_une_remontee_coupee_se_refait(base, monkeypatch):
    seule = [{"url": "https://exemple.org/wp-json/wp/v2/posts?per_page=100", "kind": "archives", "type": "bourse", "scope": "both"}]
    monkeypatch.setattr(catalogue, "SOURCE_CATALOG", seule)
    _site(monkeypatch, [_Page([], 503)])
    assert asyncio.run(main.rattraper_les_vieux_appels(pause=0)) == 0
    demandes = _site(monkeypatch, [_Page([_article(paru="2026-09-21")])])
    assert asyncio.run(main.rattraper_les_vieux_appels(pause=0)) == 1, "le site refusait hier : on y retourne"
    assert asyncio.run(main.rattraper_les_vieux_appels(pause=0)) == 0 and len(demandes) == 1, "faite : on n'y retourne pas avant un mois"
    (o,) = base.offres_ouvertes()
    assert (o["type"], o["deadline_iso"]) == ("stage", "2027-01-31")


def test_un_vieil_appel_va_sur_le_site_et_passe_apres_les_nouvelles_sur_la_chaine(base):
    """Trois cent cinquante appels arrivent le premier matin. Parus en septembre, ce ne sont pas des nouvelles."""
    for n, paru in ((101, "2026-09-21"), (102, "2026-12-26")):
        base.add_source({**_lus(_article(titre=f"Bourse d'agronomie au Ghana, promotion {n}", paru=paru, rubriques=("masters",), n=f"bourse-agronomie-ghana-{n}"))[0], "scope": "both"})
    offres = main._trier_les_offres_publiques(JOUR)
    assert len(offres) == 2 and [o["titre"][-3:] for o in chaine.choisir(offres, "etudes", JOUR)][:1] == ["102"]


def test_les_six_sites_sont_au_catalogue_et_pas_celui_qui_refuse():
    sites = [s["url"] for s in catalogue.SOURCE_CATALOG if s.get("kind") == "archives"]
    assert len(sites) == 6 and not any("scholars4dev" in u for u in sites)


# ── Lire une date limite ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texte, fin", [
    ("Deadline: 1 Dec 2026 (annual) Study in: UK Course starts September 2027", "2026-12-01"),
    ("Deadline: 4 Feb/8 Apr/11 Jun 2027 (annual)", "2027-06-11"),
    ("Deadline: Stage one: January 26, 2027; Stage Two - February 17, 2027", "2027-02-17"),
    ("Application deadline: January 10, 2027 Expected announcement of Fellows: March 31, 2027", "2027-01-10"),
    ("Application deadline: January 30, 2027 Introductory session: March 8, 2027", "2027-01-30"),
    ("Deadline: 31ST January 2027", "2027-01-31")])
def test_la_date_qui_suit_le_mot_et_pas_celle_de_la_rentree(texte, fin):
    """31/12/2026 : 97 bourses d'un même site portaient la date de la rentrée. Closes, elles passaient pour ouvertes jusqu'en septembre."""
    assert dates._echeance_du_corps("Bourse d'essai", texte, JOUR) == fin


# ── Une embauche n'est pas une bourse ─────────────────────────────────────────────────

@pytest.mark.parametrize("titre, genre", [
    ("The Sundry Foods Restaurant Management Trainee Program 2026 for young Nigerian graduates.", "emploi"),
    ("The Coronation Fund Managers Graduate Programmes 2027 for South African graduates.", "emploi"),
    ("Allan Gray Graduate Analyst Programme 2028", "emploi"),
    ("The Aradel Undergraduate and Graduate Internship Program 2027 for young Nigerians.", "stage"),
    ("University of Nottingham Developing Solutions Masters Scholarship 2027-2028", "bourse"),
    ("Eisenhower Fellowships 2027: Innovative Entrepreneurs Program in the USA", "bourse"),
    ("Mastercard Foundation Graduate Scholarship, fully funded", "bourse")])
def test_un_programme_dembauche_est_un_emploi(titre, genre):
    assert collecte.type_dit("bourse", titre, "https://exemple.org/a") == genre


def test_ce_qui_etait_mal_range_se_range_au_passage_suivant(base):
    base.add_source({"titre": "Sundry Foods Management Trainee Program 2027", "url": "https://exemple.org/a", "type": "bourse", "deadline_iso": "2027-01-31"})
    base.add_source({"titre": "Bourse de master en agronomie", "url": "https://exemple.org/b", "type": "bourse", "deadline_iso": "2027-01-31"})
    base.relire_les_types(collecte.type_dit)
    assert {o["titre"][:6]: o["type"] for o in base.offres_ouvertes()} == {"Sundry": "emploi", "Bourse": "bourse"}


# ── Le site où l'on postule est fermé ─────────────────────────────────────────────────

AVIS = ("Taleo will be unavailable to all users from Thursday 31 December 2026 at 10:00AM CET (Rome Time) to Monday 4 January 2027 at 08:30AM CET (Rome Time).")
PENDANT = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
FAO = guichets.GUICHETS[0]


def _offre(titre="Assistant des opérations", organisme="FAO", type="emploi", url="https://unvacancies.org/x", fin="2027-01-14"):
    return {"titre": titre, "organisme": organisme, "type": type, "url": url, "deadline_iso": fin}


def test_la_fermeture_se_lit_a_la_minute_pres():
    debut, fin = guichets.lire_avis(f"<html><title>x</title><span class='title'>{AVIS} </span></html>")
    assert (debut, fin) == (datetime(2026, 12, 31, 9, tzinfo=timezone.utc), datetime(2027, 1, 4, 7, 30, tzinfo=timezone.utc))
    assert guichets.lire_avis(html.escape(f"<b>{AVIS}</b>")) == (debut, fin)


@pytest.mark.parametrize("page", ["", "<h1>Job Search</h1>", "Taleo will be unavailable to all users from tonight to tomorrow.",
                                  AVIS.replace(" CET", ""), AVIS.replace("2027", "2028"), AVIS.replace("31 December 2026", "9 January 2027")])
def test_un_avis_flou_ne_ferme_rien(page):
    assert guichets.lire_avis(page) is None


@pytest.fixture
def ferme(base):
    db.cache.set(f"guichet:{FAO.fiche}", [(datetime.now(timezone.utc) - timedelta(hours=5)).isoformat(), "2027-01-04T07:30:00+00:00"], 3600)
    return base


def test_la_fermeture_se_dit_et_loffre_quon_ne_peut_plus_atteindre_sort(ferme):
    (o,) = guichets.marquer([_offre()], PENDANT)
    assert "FAO est fermé jusqu'au lundi 4 janvier, 8 h 30" in o["_a_verifier"] and o["_guichet"] == "Site de candidature fermé jusqu'au lundi 4 janvier, 8 h 30"
    assert guichets.marquer([_offre(fin="2026-12-31"), _offre(fin="2027-01-03")], PENDANT) == [], "la date limite tombe pendant la fermeture"
    assert "_guichet" in guichets.marquer([_offre(fin="")], PENDANT)[0] and "_guichet" in guichets.marquer([_offre(fin="2027-01-04")], PENDANT)[0]


def test_seules_les_offres_de_ce_guichet_sont_concernees(ferme):
    autres = [_offre(organisme="OMS"), _offre(titre="Prix FAO Champion", type="bourse"), _offre(organisme="Ferme Faoune"), _offre(organisme="", titre="who we are")]
    assert guichets.marquer(autres, PENDANT) == autres
    assert "_guichet" in guichets.marquer([{"title": "Résultat du web", "url": "https://jobs.fao.org/careersection/x"}], PENDANT)[0]


def test_a_la_reouverture_lavis_sefface_tout_seul(ferme):
    lundi = datetime(2027, 1, 4, 7, 30, tzinfo=timezone.utc)
    assert "_guichet" in guichets.marquer([_offre()], lundi - timedelta(minutes=1))[0] and guichets.marquer([_offre()], lundi) == [_offre()]


def test_la_lecture_du_matin_garde_lavis_dhier_si_le_site_ne_repond_pas(base):
    class R:
        def __init__(self, texte, code=200):
            self.text, self.status_code = texte, code

    async def ferme_a_rome(url):
        return R(AVIS if "fao" in url else "Job Search")

    async def en_panne(url):
        raise OSError("coupé")

    async def rouvert(url):
        return R("Job Search")
    assert asyncio.run(guichets.verifier(ferme_a_rome)) == 1 and guichets.ferme_jusqua(_offre(), PENDANT)[0] is FAO
    asyncio.run(guichets.verifier(en_panne))
    assert guichets.ferme_jusqua(_offre(), PENDANT)[0] is FAO
    asyncio.run(guichets.verifier(rouvert))
    assert guichets.ferme_jusqua(_offre(), PENDANT) == (None, None)


def test_la_fermeture_se_dit_sur_le_site_dans_la_conversation_et_sur_la_chaine(ferme):
    ferme.add_source({**_offre("Comptable principal du bureau de Cotonou", url="https://unvacancies.org/jobs/comptable-principal-cotonou-48213"), "scope": "both", "pays": "bj"})
    offres = main._trier_les_offres_publiques(JOUR)
    (o,) = op.page(offres, "", 1, JOUR)["offres"]
    assert o["guichet"].startswith("Site de candidature fermé jusqu'au lundi 4 janvier")
    assert op.pour_le_bot(offres, {}, JOUR, "bj")["offres"][0]["guichet"] == o["guichet"] == op.fiche(offres, o["id"], JOUR)["guichet"]
    assert chaine.choisir(offres, "pres", JOUR) == [], "on n'envoie pas des centaines d'abonnés vers un guichet fermé"
    (trouvee,) = main._feed_candidates(["comptable"], "emploi", None)
    assert "Prépare ton dossier" in trouvee["_a_verifier"]


@pytest.mark.parametrize("canal", ["whatsapp", "telegram", "messenger"])
def test_les_offres_du_matin_et_les_rappels_le_disent_sur_chaque_canal(ferme, canal):
    s = {"user_id": "u1", "channel": canal, "profil": {"preferences": {"mots_cles": "comptable"}}}
    pour = main.rc.empreinte(s["profil"])
    ferme.add("u1", {"titre": "Comptable", "organisation": "FAO", "type": "emploi", "url": "https://unvacancies.org/1", "deadline_iso": "2027-01-14", "deadline": "14 janvier 2027", "score_composite": 80}, pour=pour)
    texte, _, offres = main._digest(s, JOUR)
    assert len(offres) == 1 and "⚠️ Site de candidature fermé jusqu'au lundi 4 janvier, 8 h 30" in texte
    ferme.add_candidature("u1", "Comptable à la FAO", "28 décembre 2026", "2026-12-28", "https://unvacancies.org/1")
    ((_, _, _, rappel),) = main._rappels_dus(JOUR)
    assert "fermé jusqu'au lundi 4 janvier" in rappel and rappel.index("⚠️") < rappel.index("Ton CV")
