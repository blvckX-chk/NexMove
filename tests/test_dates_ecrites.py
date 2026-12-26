"""Une date limite se lit comme les gens l'écrivent.

Jusqu'au 26/12/2026, « 1er mars 2027 » était lu 31 mars 2027 : un mois après la vraie clôture. Le lecteur ne
trouvait pas de jour, se repliait sur le mois, et rendait son dernier jour. Dix offres fermées étaient encore
servies. Toutes les formes ci-dessous viennent de vraies annonces, ou de la façon dont on écrit une date ici.
"""
import pathlib
import sqlite3
import sys
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "api"))
import dates
import db


@pytest.mark.parametrize("texte, attendu", [
    ("1er mars 2027", "2027-03-01"), ("le 1 er mars 2027", "2027-03-01"), ("5 janvier 2027", "2027-01-05"),
    ("17 nov. 2026", "2026-11-17"), ("05 janv. 2027", "2027-01-05"), ("28 févr. 2027", "2027-02-28"),
    ("mardi 5 janvier 2027 à 17h", "2027-01-05"), ("5 du mois de janvier 2027", "2027-01-05"),
    ("December 31st, 2026", "2026-12-31"), ("December 31 2026", "2026-12-31"), ("December4, 2026", "2026-12-04"),
    ("25th December 2026", "2026-12-25"), ("5th of January 2027", "2027-01-05"), ("20 January, 2027", "2027-01-20"),
    ("31 Mar 2027", "2027-03-31"), ("30-Nov-2025", "2025-11-30"), ("31/December/2026", "2026-12-31"),
    ("31/12/2026", "2026-12-31"), ("31-12-2026", "2026-12-31"), ("31 / 12 / 2026", "2026-12-31"),
    ("12/31/2026", "2026-12-31"), ("2026/12/31", "2026-12-31"), ("2026-12-31T23:59", "2026-12-31"),
    ("janvier 2027", "2027-01-31"), ("February 2027", "2027-02-28"),
])
def test_chaque_ecriture_donne_le_bon_jour(texte, attendu):
    assert [str(d) for d in dates._lit_dates_limite(texte)] == [attendu]


@pytest.mark.parametrize("texte, attendu", [
    ("Date limite : 1er mars", "2027-03-01"), ("Deadline: 25th December", "2026-12-25"),
    ("Apply by December 18 to join", "2026-12-18"), ("Date limite : 31/12/26", "2026-12-31"),
    ("Clôture : 17 nov. 2027", "2027-11-17"), ("Deadline: Tuesday, December 29th at 9pm PT", "2026-12-29"),
])
def test_sans_annee_ou_en_abrege_apres_un_mot_decheance(texte, attendu):
    lues = dates._dates_annoncees(texte, date(2026, 12, 26))
    assert [str(d) for d in lues] == [attendu]


@pytest.mark.parametrize("texte", [
    "Bourse 2027", "3 à 5 ans d'expérience", "demain 2026 places", "version 3.11.2", "Mars 2 recrute", "2026/2027",
    "ref 12/2026/45", "du lundi au vendredi", "Unspecified. Applications are open for the 2027 programme",
])
def test_ce_qui_nest_pas_une_date_nen_devient_pas_une(texte):
    assert dates._lit_dates_limite(texte) == []


def test_une_date_mal_lue_a_lentree_se_corrige_au_passage_suivant(tmp_path):
    """Les offres déjà en base portent l'ancienne lecture. Elles la gardaient jusqu'à la purge."""
    pool = db.OppStore(str(tmp_path / "o.db"))
    offre = {"titre": "Bourse d'essai", "url": "https://a.test/1", "resume": "Date limite : 1er mars 2027"}
    pool.set_echeance_fn(lambda titre, resume: "2027-03-31")
    assert pool.add_source(offre)
    pool.set_echeance_fn(dates._echeance_de_loffre)
    assert not pool.add_source(offre)
    con = sqlite3.connect(pool._path)
    assert con.execute("SELECT deadline_iso FROM sources_offres").fetchall() == [("2027-03-01",)]
