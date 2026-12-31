"""v4.29 — garder le fil : la demande du moment prime sur la préférence enregistrée, et une
question sur une limite reçoit une réponse, pas une action.

Deux défauts relevés en usage réel les 7 et 8 décembre 2026 :
  1. quelqu'un ayant répondu « étudier » à l'inscription demande du travail en Grèce dans
     l'informatique et reçoit Campus France, DAAD et Erasmus ;
  2. « tu ne peux pas chercher sans CV ? » déclenche la création d'un CV au lieu d'une réponse.
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import annonces
import main

_free_text_to_command = main._free_text_to_command
_requested_type = annonces._requested_type


# ───────────────────────── 1. La demande du moment prime ─────────────────────────

def test_demande_emploi_bat_objectif_etudier():
    """Le cas exact du retour terrain : profil « étudier », demande « du travail en Grèce »."""
    assert _requested_type("du travail en Grèce dans l'informatique", "étudier") == "emploi"


def test_demande_emploi_bat_objectif_bourse():
    assert _requested_type("offres d'emploi développeur Cotonou", "bourse") == "emploi"


def test_demande_bourse_bat_objectif_travailler():
    """L'inverse doit tenir aussi : qui demande une bourse ne reçoit pas des jobs."""
    assert _requested_type("bourse de master en santé publique", "travailler") == "bourse"


def test_objectif_tranche_quand_la_demande_ne_dit_rien():
    assert _requested_type("Allemagne", "travailler") == "emploi"
    assert _requested_type("Allemagne", "étudier") == "bourse"
    assert _requested_type("", "fellowship") == "bourse"


def test_objectif_tranche_quand_la_demande_dit_les_deux():
    """« emploi ou bourse » ne tranche rien : on retombe sur l'objectif enregistré."""
    assert _requested_type("emploi ou bourse au Canada", "travailler") == "emploi"
    assert _requested_type("emploi ou bourse au Canada", "étudier") == "bourse"


def test_aucun_signal_nulle_part():
    assert _requested_type("Canada", "") == ""
    assert _requested_type("", "tous") == ""


def test_stage_et_alternance_sont_de_l_emploi():
    assert _requested_type("stage en marketing à Dakar", "étudier") == "emploi"
    assert _requested_type("alternance informatique", "bourse") == "emploi"


# ─────────────────── 2. Une question sur une limite reste une question ───────────────────

def test_question_sur_une_limite_ne_lance_pas_la_creation_de_cv():
    """Le cas exact du retour terrain : « sans cv » routait vers /creercv."""
    t = "tu ne peux pas chercher sans CV ?"
    assert _free_text_to_command(t.lower(), t) == ""


def test_question_sans_ne_explicite():
    t = "tu peux pas chercher sans cv"
    assert _free_text_to_command(t.lower(), t) == ""


def test_question_sur_une_obligation():
    t = "le CV c'est obligatoire ?"
    assert _free_text_to_command(t.lower(), t) == ""


def test_question_pourquoi():
    t = "pourquoi tu me redemandes mon CV ?"
    assert _free_text_to_command(t.lower(), t) == ""


def test_question_on_ne_peut_pas():
    t = "on ne peut pas faire sans cv ?"
    assert _free_text_to_command(t.lower(), t) == ""


def test_une_vraie_demande_de_cv_passe_toujours():
    """La garde est volontairement étroite : une demande directe doit continuer de router."""
    t = "tu peux me créer un CV ?"
    assert _free_text_to_command(t.lower(), t) == "/creercv"


def test_je_nai_pas_de_cv_route_toujours():
    t = "je n'ai pas de CV"
    assert _free_text_to_command(t.lower(), t) == "/creercv"


def test_creercv_sans_accent_route_toujours():
    t = "creercv"
    assert _free_text_to_command(t.lower(), t) == "/creercv"
