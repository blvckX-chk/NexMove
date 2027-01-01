"""Ce que le titre d'une offre dit déjà (v5.8) : sa clôture, à qui elle est réservée, et ce que le site y a collé.

Les titres sont ceux des 8 992 offres ouvertes du 1er janvier 2027, tels que les sites les publient."""
import os
import pathlib
import sqlite3
import sys
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import chaine
import ciblee
import collecte
import db
import fiches
import main  # noqa: F401  (l'API entière, comme en production)
import offres_publiques as op
import pertinence
import recherche as rc
import sources_officielles as so
import texte

JOUR = date(2026, 12, 28)


def _o(n, titre, **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"https://unvacancies.org/x/{n}", "resume": "", "date": "", "type": "emploi", "scope": "intl", "deadline_iso": "2027-01-20",
            "created_at": f"2026-12-28T05:{n % 60:02d}:00+00:00", "officiel": 1, "national": 0, "pays": "bj", "organisme": "Structure Essai", "eligibles": "", **k}


# ── Le titre, à la porte ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("brut,titre,fin", [
    ("Orabank Bénin recrute-08/01/2027", "Orabank Bénin recrute", "2027-01-08"),
    ("UMO INTERIM TOGO recrute-05/01/2027 (plusieurs postes)", "UMO INTERIM TOGO recrute (plusieurs postes)", "2027-01-05"),
    ("Un(e) Chargé(e) de Reporting et de Communication (RCO)-20/01/2027", "Un(e) Chargé(e) de Reporting et de Communication (RCO)", "2027-01-20"),
    ("DKOM GROUP recrute-30/12/2026", "DKOM GROUP recrute", "2026-12-30"),
    ("SIRA AI · 1 clic Technicien Géologue MOSA MINERAL RESOURCES · KEDOUGOU, Sénégal MOSA MINERAL RESOURCES recrute un Tech…",
     "Technicien Géologue MOSA MINERAL RESOURCES · KEDOUGOU, Sénégal", ""),
    ("CDI La BCEAO recrute plusieurs postes BCEAO · Dakar - Abidjan - Niamey - Cotonou, Sénégal, Cote d'ivoire, Niger, Benin La Banque…",
     "La BCEAO recrute plusieurs postes BCEAO · Dakar - Abidjan - Niamey - Cotonou, Sénégal, Cote d'ivoire, Niger, Benin", ""),
    ("U– À la une Temps complet Reporting Associate (GS-6) – UNHCR, Yaoundé UNHCR – Haut-Commissariat des Nations Unies pour les…",
     "Reporting Associate (GS-6) – UNHCR, Yaoundé", ""),
    ("À la une Stage 02 Stagiaires Analyste d’affaires – The Best Group (TBG), Douala TBG - THE BEST GROUP Douala", "02 Stagiaires Analyste d’affaires – The Best Group (TBG), Douala", ""),
    ("Recrutement ADN Corp : Consultant Odoo Technique (Dakar – Session 2026/2027)", "Recrutement ADN Corp : Consultant Odoo Technique (Dakar)", ""),
    ("Submit CVs – New Recruitment at Moniepoint Inc.", "New Recruitment at Moniepoint Inc.", ""),
    ("Commercial Analyst \u00e2\u0080\u0093 Unit Economics & Pricing at M-KOPA", "Commercial Analyst – Unit Economics & Pricing at M-KOPA", ""),
    ("Chargé(e) Administration, Achats &amp; Moyens Généraux", "Chargé(e) Administration, Achats & Moyens Généraux", "")])
def test_un_titre_perd_ce_que_le_site_y_a_colle(brut, titre, fin):
    assert collecte.lire_la_carte(brut, "https://exemple.test/1")[:2] == (titre, fin)
    assert collecte.lire_la_carte(titre, "https://exemple.test/1")[:2] == (titre, ""), "relu chaque matin, un titre propre ne bouge plus"


@pytest.mark.parametrize("titre", [
    "Concours d'entrée, session du 08/01/2027", "Rapport 08/01/2027", "CDI Comptable", "Stage en comptabilité", "Chef de la une, presse écrite", "Comptable OEM45427",
    "Product Manager · Remote", "Master en droit 2026/2027", "Température entre 10° et 20°", "Regional Partner Manager · LastPass", "Agent · Cotonou, Bénin"])
def test_un_titre_ordinaire_ne_bouge_pas(titre):
    assert collecte.lire_la_carte(titre, "https://exemple.test/1")[:2] == (titre, "")


def test_la_reference_qui_distingue_deux_postes_reste():
    vus = op.choisir([_o(1, "Comptable OEM45427", pays="cd"), _o(2, "Comptable OEM45506", pays="cd")], JOUR)
    assert len(vus) == 2


def test_la_description_restee_dans_le_titre_passe_a_cote():
    o, = collecte.a_ranger([{"titre": "CDD SIRA AI · 1 clic Coordinateur de Projet Structure Essai · Ouélessébougou, Mali Structure Essai Worldwide est une ONG…",
                             "url": "https://exemple.test/1"}], {"type": "emploi", "scope": "both"})
    assert o["titre"] == "Coordinateur de Projet Structure Essai · Ouélessébougou, Mali" and o["pays"] == "ml"
    assert o["resume"] == "CDD. Structure Essai Worldwide est une ONG…"


def test_le_stock_est_relu_et_lannonce_close_nest_plus_servie(tmp_path):
    s = db.OppStore(str(tmp_path / "x.db"))
    for n, titre in enumerate(("DKOM GROUP recrute-24/12/2020", "Un Responsable Technique-06/01/2099", "Comptable principal")):
        s.add_source({"titre": titre, "url": f"https://exemple.test/{n}", "type": "emploi", "pays": "tg"})
    assert s.relire_cartes(collecte.lire_la_carte) == 2 and s.relire_cartes(collecte.lire_la_carte) == 0
    lus = dict(sqlite3.connect(tmp_path / "x.db").execute("SELECT titre,deadline_iso FROM sources_offres").fetchall())
    assert lus == {"DKOM GROUP recrute": "2020-12-24", "Un Responsable Technique": "2099-01-06", "Comptable principal": ""}
    assert "DKOM GROUP recrute" not in {o["titre"] for o in s.offres_ouvertes()}


def test_reparer_ne_casse_pas_un_texte_sain():
    for t in ("Été à Cotonou · 30 % – « oui »", "RESPONSABLE QUALITÉ\u00a0»", "RESPONSABLE QUALITÉ»", "DIPLÔMÉ° NÃO", "", None):
        assert texte.reparer(t) == (t or "")
    assert texte.reparer("Vacancies at Diritto Caf\u00c3\u00a9 \u00e2\u0080\u0099 n\u00c2\u00b0 2") == "Vacancies at Diritto Café ’ n° 2"


# ── Ce à quoi on ne peut pas postuler ────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre", [
    "Attribution de Marché Chauffeur Prestataire OEM45444", "ERRATA - Doctorate Researcher (Ref. CDL-CTTRI-215-SGRH/2025) (do not apply)",
    "Recrutement au Sénégal : Le Grand Récapitulatif du 29 Décembre 2026 (27 Opportunités Majeures Ouvertes)"])
def test_un_marche_attribue_ou_un_recapitulatif_nest_pas_une_offre(titre):
    assert pertinence.pas_une_offre(titre)


@pytest.mark.parametrize("titre", ["Chargé de l'attribution des marchés", "Spécialiste passation de marché", "Data Entry Clerk, apply now"])
def test_un_vrai_poste_du_meme_vocabulaire_reste(titre):
    assert not pertinence.pas_une_offre(titre)


@pytest.mark.parametrize("titre,poste,liste", [
    ("02 Stagiaires Analyste d'affaires", True, False), ("15 agents commerciaux", True, False), ("3 Programme Officers", True, False), ("4 Site Engineers", True, False),
    ("10 high paying remote jobs in 2027", True, True), ("300 offres d'emploi au Bénin", True, True), ("20 entreprises qui recrutent", True, True), ("Top 10 employers in Ghana", True, True),
    ("25 Scholarships for African Students", False, True), ("02 Stagiaires", False, True)])
def test_un_nombre_de_postes_nest_pas_un_palmares(titre, poste, liste):
    assert fiches.est_une_liste(titre, poste) is liste


def test_une_annonce_de_plusieurs_postes_trouvee_sur_le_web_est_gardee():
    corps = "La société recrute des chauffeurs pour ses lignes. Missions : conduite, entretien du véhicule. Profil : permis valide. Pour postuler, déposer un CV au siège. " * 5
    page = {"ok": True, "corps": corps + "Date limite : 13 janvier 2027.", "date": "2026-12-26"}
    gardee = ciblee.a_garder("03 comptables confirmés à Parakou", "https://exemple-emplois.test/annonce/comptables-confirmes-38843", "", page, JOUR)
    assert gardee and gardee["type"] == "emploi"
    assert ciblee.a_garder("300 offres d'emploi au Bénin", "https://exemple-emplois.test/annonce/offres-38844", "", page, JOUR) is None


# ── À qui le poste est réservé ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre,officiel,verdict", [
    ("National Project Coordinator", True, "nationaux"), ("National Position: Programme Associate (G6, FTA)", False, "nationaux"), ("Consultant national", False, "nationaux"),
    ("L’OIM recrute : Chargé(e) national(e) de projet – Dakar, Sénégal", False, "nationaux"), ("National Consultants for IPC/WASH preparedness", False, "nationaux"),
    ("MEAL Manager (Local Nationals only)", False, "nationaux"), ("Finance Assistant [Open to affected staff and personnel only]", True, "interne"),
    ("People Senior Officer (Internal candidates only)", True, "interne"),
    ("National Marketing Manager", False, ""), ("National Maintenance Manager at bp", False, ""), ("First National Bank: Teller", False, ""), ("National Service Personnel", False, ""),
    ("Consultant national ou international", False, ""), ("International or National Consultant", False, ""), ("Expert national détaché", False, ""), ("Consultant en sécurité nationale", False, ""),
    ("Internal Auditor", True, ""), ("Internal Communications Officer", True, "")])
def test_lire_a_qui_le_poste_est_reserve(titre, officiel, verdict):
    assert so.restreint({"titre": titre, "officiel": officiel}) == verdict


def test_le_site_et_la_chaine_disent_le_poste_national():
    offres = op.choisir([_o(1, "National Project Coordinator", pays="sn"), _o(2, "National Project Officer"), _o(3, "Programme Officer", pays="sn"),
                         _o(4, "Programme Associate [Open to affected staff and personnel only]")], JOUR)
    dit = {o["titre"]: op._reserve(o) for o in offres}
    assert dit == {"National Project Coordinator": "Poste national : en principe réservé aux ressortissants (Sénégal)",
                   "National Project Officer": "Poste national : en principe réservé aux ressortissants (Bénin)", "Programme Officer": ""}
    assert all("🔒 Poste national" in chaine.message(o, JOUR) for o in offres if o["nationaux"])
    assert "National Project Coordinator" not in [o["titre"] for o in chaine.choisir(offres, "ailleurs", JOUR)], "la chaîne ne propose pas à Cotonou ce qui se réserve à Dakar"
    cartes = {c["titre"]: c.get("reserve") for c in op.page(offres, "", 1, JOUR)["offres"]}
    assert cartes["National Project Coordinator"] == dit["National Project Coordinator"]
    ordre = [c["titre"] for c in op.page(offres, "", 1, JOUR)["offres"]]
    assert ordre.index("National Project Officer") < ordre.index("National Project Coordinator") and ordre[-1] == "National Project Coordinator", "chez soi d'abord, fermé à la fin"


@pytest.mark.parametrize("profil,dit", [({"pays": "Bénin"}, True), ({"pays": "Bénin", "nationalite": "béninoise"}, False)])
def test_le_bot_previent_qui_vit_sur_place_sans_avoir_dit_sa_nationalite(profil, dit):
    dem = rc.comprendre({"preferences": profil}, "chargé de projet au Bénin")
    o = rc._offre({"title": "National Project Officer", "url": "https://unvacancies.org/x/1", "content": "", "pays": "bj", "officiel": 1}, dem)
    assert ("réservé aux ressortissants (Bénin)" in str(o.get("_a_verifier"))) is dit


# ── « Partout dans le monde » ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre,montre", [
    ("Contract Specialist – Remote (Worldwide) · Structure Essai", True), ("Performance Marketer · Remote, Worldwide", True),
    ("Associate Director, Digital Marketing US/UK · Worldwide Clinical Trials", False), ("Director of Development · Imagine Worldwide", False)])
def test_le_nom_de_lemployeur_ne_dit_pas_ou_est_le_poste(titre, montre):
    assert op.utile(_o(1, titre, pays="", officiel=0)) is montre
