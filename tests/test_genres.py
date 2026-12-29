"""Bénévolat, échange, conférence, école d'été, concours, résidence : ce que la recherche ne savait pas servir (29/12/2026)."""
import asyncio
import os
import pathlib
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import genres
import main
import recherche as rc

FIN = (date.today() + timedelta(days=40)).isoformat()
STOCK = [("European Union Volunteering Program 2027 | Fully Funded", "formation"), ("FAO Volunteer Program 2027 in Italy", "formation"),
         ("Bourse de master en agronomie 2027", "bourse"), ("Mentor, programme interne de l'entreprise", "emploi"),
         ("Global Undergraduate Exchange Program (Global UGRAD)", "bourse"), ("Travoom: Principal Cryptocurrency Exchange Architect", "emploi"),
         ("Vienna BioCenter Summer School 2027 in Austria", "emploi"), ("Global Peace Summit 2027 in UK | Fully Funded", "bourse"),
         ("Caine Prize for African Writing 2027", "bourse"), ("NLNG Undergraduate Scholarship Award 2026/2027", "bourse"),
         ("Humboldt Residency Program 2027 in Germany", "fellowship"), ("Student Ambassador 2027, Universities for Nature", "benevolat"),
         ("Comptable principal à Cotonou", "emploi"), ("Stagiaire en agronomie, Rome", "stage")]


@pytest.fixture
def pool(tmp_path, monkeypatch):
    st = db.OppStore(str(tmp_path / "o.db"))
    for i, (titre, genre) in enumerate(STOCK):
        st.add_source({"titre": titre, "url": f"https://exemple.org/{i}", "type": genre, "resume": titre, "deadline_iso": FIN,
                       "pays": "bj" if "Cotonou" in titre else "", "scope": "local" if "Cotonou" in titre else "intl"})
    monkeypatch.setattr(main, "opp_store", st)


def _cherche(phrase, profil=None):
    dem = rc.comprendre(profil or {}, phrase, "1", "whatsapp")
    trouves = rc.ecarter(dem, asyncio.run(main._sources_du_pool(dem, set())), date.today())
    return dem, rc.choisir_sans_ia(trouves, dem)


@pytest.mark.parametrize("phrase,attendus,etiquette", [
    ("je cherche du bénévolat", {"European Union Volunteering", "FAO Volunteer"}, "benevolat"),
    ("trouve-moi un programme d’échange", {"Global Undergraduate Exchange"}, "echange"),
    ("école d'été en Europe", {"Vienna BioCenter"}, "formation"),
    ("conférence à l'étranger entièrement financée", {"Global Peace Summit"}, "echange"),
    ("un concours d'écriture", {"Caine Prize"}, "concours"),
    ("résidence artistique", {"Humboldt Residency"}, "echange"),
    ("ambassadeur jeunesse", {"Student Ambassador"}, "benevolat")])
def test_chaque_besoin_recoit_ses_annonces(pool, phrase, attendus, etiquette):
    """Le titre décide, pas le rayon où la source l'a rangée : le programme de l'UE est classé « formation », Vienne « emploi »."""
    _, offres = _cherche(phrase)
    siennes = [o for o in offres if not o["_hors_sujet"]]
    assert {a for a in attendus for o in siennes if o["titre"].startswith(a)} == attendus and len(siennes) == len(attendus)
    assert all(o["type"] == etiquette for o in siennes)
    assert not any("agronomie" in o["titre"] or "Crypto" in o["titre"] or "Comptable" in o["titre"] for o in offres)


def test_ce_qui_sen_approche_vient_apres_et_se_dit(pool):
    """Aucun hackathon ouvert : un concours peut intéresser, mais on ne le fait pas passer pour un hackathon."""
    dem, offres = _cherche("hackathon")
    assert [o["titre"][:11] for o in offres] == ["Caine Prize"] and offres[0]["_hors_sujet"] and offres[0]["type"] == "bourse"
    msg, rien = rc.rediger(dem, offres, lambda u, tel_quel: u)
    assert rien and "aucun de ces résultats ne porte vraiment sur « hackathon »" in msg and "zindi" in msg


def test_rien_douvert_donne_de_vrais_sites(pool):
    dem, offres = _cherche("jeune fille au pair en France")
    assert not offres
    sites = rc.portails_de_secours(dem)
    assert [s["url"] for s in sites] == ["https://www.service-public.gouv.fr/particuliers/vosdroits/F13348"]
    assert "Je n'ai pas trouvé d'annonce ouverte pour « au pair »" in rc.rediger(dem, sites, lambda u, t: u, etat="portails")[0]
    allemand = rc.comprendre({}, "jeune fille au pair en Allemagne", "1", "whatsapp")
    assert not genres.portails(allemand.genre, allemand.vises)                  # les règles françaises n'aident pas pour l'Allemagne


def test_le_metier_du_profil_ne_ferme_pas_la_porte(pool):
    profil = {"preferences": {"objectif": "travailler", "mots_cles": "comptabilité"}, "competences": {"techniques": ["Sage"]}}
    dem, offres = _cherche("je veux faire du volontariat", profil)
    assert dem.sans_sujet and dem.mots == [] and "comptabilité" in dem.atouts and len(offres) == 2
    assert rc.comprendre(profil, "un programme d'échange", "1", "whatsapp").familles == ()       # « programme » mêlait emplois, bourses et formations


def test_le_genre_demande_passe_devant_ce_qui_sen_approche():
    dem = rc.comprendre({}, "hackathon", "1", "whatsapp")
    pool = {"title": "Caine Prize for African Writing", "url": "https://a.org/1", "type": "bourse", "_feed": True}
    web = {"title": "Hackathon climat de Cotonou", "url": "https://b.org/2"}
    assert [o["titre"][:9] for o in rc.choisir_sans_ia([pool, web], dem)] == ["Hackathon", "Caine Pri"]


def test_un_poste_ne_devient_pas_un_programme():
    """« Mentor, Claude Corps » est un emploi salarié. Un poste de volontaire de l'ONU, lui, est bien du volontariat."""
    assert not genres.est(genres.GENRES["mentorat"], "Mentor, programme interne", "emploi")
    assert genres.est(genres.GENRES["bénévolat"], "WASH Specialist, UNV", "emploi")


def test_le_sujet_reste_apres_le_genre():
    for phrase, reste in (("volontariat dans la santé", "sante"), ("conférence sur le climat", "climat"), ("je cherche un programme de bénévolat international", "")):
        dem = rc.comprendre({}, phrase, "1", "whatsapp")
        assert (("" if dem.sans_sujet else dem.domaine), dem.dite) == (reste, True), phrase


def test_un_stage_a_letranger_sans_ia(pool):
    """Treize candidats et aucune réponse : sans métier nommé, le choix sans modèle refusait tout."""
    dem, offres = _cherche("stage à l'étranger")
    assert dem.portee == "intl" and not dem.veut_local and offres and offres[0]["titre"].startswith("Stagiaire")


@pytest.mark.parametrize("phrase", ["emploi comptable", "bourse de master", "concours de la fonction publique", "concours de la gendarmerie",
                                    "ambassade de France au Bénin", "je suis motivé et volontaire", "visa pour le Canada", "formation en couture"])
def test_les_autres_demandes_ne_changent_pas(phrase):
    assert genres.lire(phrase) is None


@pytest.mark.parametrize("phrase,oui", [("je veux être bénévole", True), ("des hackathons au Bénin ?", True), ("j'ai fait du bénévolat à la Croix-Rouge", False),
                                        ("c'est quoi le service civique", False), ("aide-moi à préparer ma conférence de demain", False),
                                        ("la lettre pour un programme d'échange", False)])
def test_demander_nest_pas_raconter(phrase, oui):
    assert genres.demande(phrase) is oui


def test_les_requetes_parlent_la_langue_de_ces_annonces():
    q = rc.requetes(rc.comprendre({}, "école d'été en informatique", "1", "whatsapp"), 2)
    assert "summer school" in q[1] and "informatique" in q[0] and not any("emploi" in x for x in q)


@pytest.mark.parametrize("genre", genres.GENRES.values(), ids=list(genres.GENRES))
def test_la_table_se_tient(genre):
    assert set(genre.voisins) <= set(genres.GENRES) and all(u.startswith("https://") for _, u, _ in genre.portails)
    assert main._type_label(genre.etiquette) != main._type_label("inconnu")
