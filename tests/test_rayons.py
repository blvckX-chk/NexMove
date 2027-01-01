"""Bourses, concours, subventions : trois demandes, trois pages (v5.15). Les noms de programmes sont publics ; ils viennent du stock du 01/01/2027."""
import os
import pathlib
import sys
import time
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import chercher
import collecte
import genres
import offres_publiques as op
import pertinence
import sources_officielles as so

JOUR = date(2026, 12, 27)

TITRES = {
    "bourse": ("Türkiye Scholarships 2027 for International Students | Fully Funded", "Bourse de master en agronomie", "Funza Lushaka Bursary 2027", "PhD Scholarship in China 2027",
               "Petroleum Technology Development Fund (PTDF) 2027/2028 Overseas Postgraduate Scholarship Scheme", "University of Chinese Academy of Sciences (UCAS) Scholarships 2027 in China",
               "WAAW Foundation Scholarship 2027: Up to $500 Grant", "Exemple Business School: MBA, Master’s, PhD and Executive Education"),
    "subvention": ("Council of Europe Grants for Civil Society Organisations 2027", "Appel à projets jeunes entrepreneurs 2027", "Google for Startups Accelerator 2027",
                   "Annual Oil and Gas Research Grant Competition 2026", "The Exemple Rapid Response Fund (RRF) for women-led initiatives", "Alliance 2027 Call for Proposals"),
    "concours": ("Africa AiPreneur Prize 2027: Win US$300,000 for AI Startups", "Human Rights Essay Contest 2027", "Commonwealth Youth Awards 2027", "World Press Photo Contest 2027 (€10,000 prize)",
                 "Concours de nouvelles de la jeunesse 2027", "Erase Indifference Challenge 2026: Apply for €90,000 in Funding"),
    "programme": ("Global Undergraduate Exchange Program", "UNESCO Summer School on Ecosystem Restoration 2027", "Policy Fellowships 2027: Apply for £220,000 Funding", "Global Youth Summit 2027 | Fully Funded",
                  "Student Ambassador Programme 2026/27", "Wildfire Policy Entrepreneurship Fellowship 2027", "Young Scientists Summer Program 2027 for doctoral students"),
    "recherche": ("IMPRS PhD Position 2027 in Germany | Fully Funded", "Postdoctoral scholarship (2 years) within Molecular ecology", "Early Career Research Fellowships 2027 ($20,500 grant)",
                  "Bourse de recherche en biologie marine"),
    "formation": ("WHO Free Online Courses | OpenWHO", "Women in AI Bootcamp 2027 in Nairobi"),
}


@pytest.mark.parametrize("rayon, titre", [(r, t) for r, titres in TITRES.items() for t in titres])
def test_le_titre_range_le_programme(rayon, titre):
    assert genres.rayon(titre, "bourse") == rayon


def test_un_poste_garde_son_rayon_et_un_cours_reste_un_cours():
    assert genres.rayon("Grants Manager", "emploi") == "emploi" and genres.rayon("PhD Intern", "stage") == "stage"
    assert genres.rayon("Grant Writing, Proposal Development & Donor Compliance", "formation") == "formation"
    assert genres.rayon("Event & Mobility Officer", "bourse", "euraxess.ec.europa.eu") == "recherche", "ce site ne publie que des postes de laboratoire"
    assert genres.rayon("Bird Conservation 2027", "financement") == "subvention"


def test_un_titre_fabrique_ne_fait_pas_attendre():
    debut = time.time()
    for mal in ("fellowship " * 700, "(" * 8000, "free " * 1600, "a : " * 2000, "phd, " * 1500, "entrepreneur" * 600):
        genres.rayon(mal, "bourse")
    assert time.time() - debut < 1


# ── Les pages ──

def _o(n, titre, **k):
    return {"id": f"{n:012x}", "titre": titre, "organisme": "", "type": "bourse", "pays": "", "url": f"https://opportunitydesk.org/{n}", "created_at": "2026-12-26T05:10:00", "deadline_iso": "2027-02-15", **k}


STOCK = op.choisir([_o(1, "Exemple Scholarship 2027"), _o(2, "Exemple Prize 2027 for Writers"), _o(3, "Exemple Grants 2027 for Farmers"), _o(4, "Exemple PhD Position 2027"), _o(5, "Exemple Leadership Fellowship 2027"),
                    _o(6, "Gestion de projet, cours en ligne", type="formation"), _o(7, "Comptable", type="emploi", pays="bj"), _o(8, "Exemple Photo Contest 2027")], JOUR)


def _page(chemin):
    return op.page(STOCK, chemin, 1, JOUR)


def test_chaque_demande_a_sa_page():
    vus = {c: [o["titre"].split(" ", 1)[1].split(" 2027")[0] for o in _page(c)["offres"]] for c in ("bourses", "subventions", "recherche", "programmes")}
    assert vus == {"bourses": ["Scholarship"], "subventions": ["Grants"], "recherche": ["PhD Position"], "programmes": ["Leadership Fellowship"]}
    assert {o["genre"] for o in _page("concours")["offres"]} == {"Concours"} and _page("concours")["total"] == 2


def test_les_rubriques_sont_dans_lordre_de_la_page_et_couvrent_tout():
    rails = [r["chemin"] for r in _page("")["filtres"]["rubriques"]]
    assert rails == [r for r in op.RUBRIQUES if r in rails] and rails.index("bourses") < rails.index("recherche")
    ranges = {r for rayons, _ in op.RUBRIQUES.values() for r in rayons}
    assert ranges == set(op._GENRES), "un rayon sans page cacherait ses annonces"
    assert sum(r["n"] for r in _page("")["filtres"]["rubriques"] if r["chemin"] != "sans-diplome") == len(STOCK)


def test_lancienne_adresse_mene_a_la_nouvelle():
    """`/offres/financements` est dans Google et dans des messages déjà partis : le site compare ce chemin au sien et redirige."""
    assert _page("financements")["chemin"] == "subventions" and op.lire_chemin("benin/financements") == {"pays": "benin", "rubrique": "subventions"}


def test_concours_veut_dire_deux_choses_et_la_page_le_dit():
    """Au Bénin, « concours » fait d'abord penser à la police ou aux douanes."""
    assert "recrutement de l'État" in _page("concours")["note"] and _page("bourses")["note"] == ""
    seul = chercher.trouver(STOCK, "concours", 1, JOUR)
    assert seul["total"] == 2 and "recrutement de l'État" in seul["note"] and seul["titre"] == "Prix et concours"
    police = chercher.trouver(STOCK, "concours police", 1, JOUR)
    assert police["total"] == 0 and police["note"] == "", "on ne répond pas un concours photo à qui vise la police"


@pytest.mark.parametrize("dit, attendus", [
    ("bourse", {"Bourse"}), ("prix", {"Concours"}), ("subvention", {"Subvention"}), ("financer mon projet", {"Subvention"}), ("phd", {"Recherche", "Bourse"}),
    ("fellowship", {"Programme", "Recherche"}), ("formation en ligne", {"Formation"})])
def test_la_barre_de_recherche_suit_les_memes_rayons(dit, attendus):
    assert {o["genre"] for o in chercher.trouver(STOCK, dit, 1, JOUR)["offres"]} == attendus


def test_une_fiche_propose_ses_voisines_du_meme_rayon():
    assert op.fiche(STOCK, "000000000003", JOUR)["voisins"][0]["chemin"] == "subventions"


# ── Ce qui n'avait rien à faire là ──

def test_gerer_des_bourses_est_un_emploi():
    assert collecte.type_dit("bourse", "Chargé de mission programmes de bourse H/F · Exemple", "") == "emploi"
    assert collecte.type_dit("bourse", "Bourse de l'emploi 2026 : 57 offres et 221 postes à pourvoir", "") == "emploi"
    assert collecte.type_dit("bourse", "Thèse en physique H/F", "") == "bourse"


@pytest.mark.parametrize("titre, article", [
    ("Why Am I Getting Rejected Before a Human Even Reads My Application?", True), ("Will AI Take All Our Jobs by 2050?", True), ("Une lauréate is OD Young Person of the Month – December 2026", True),
    ("Une lauréate on Applying Twice to Fulbright Spain", True), ("Training on How to Design Projects", False), ("What Works Fellowship 2027", False), ("Willis Towers Watson recrute", False)])
def test_un_article_nest_pas_une_offre(titre, article):
    assert pertinence.pas_une_offre(titre) is article


@pytest.mark.parametrize("texte, pays", [("UNESCO-Equatorial Guinea Fellowship Programme 2027", ["gq"]), ("UNICEF-South Sudan officer", ["ss"]), ("Guinée-Bissau", ["gw"]), ("Poste en Guinée", ["gn"]),
                                         ("Programme UNESCO-Guinée équatoriale", ["gq"]), ("Papouasie-Nouvelle-Guinée", ["pg"])])
def test_un_tiret_devant_le_pays_ne_change_pas_de_pays(texte, pays):
    """La bourse de la Guinée équatoriale s'affichait « Guinée »."""
    assert so.pays_dans(texte) == pays
