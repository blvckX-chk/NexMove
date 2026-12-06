"""Un lien collé n'est jamais transformé en requête de recherche.

Constat du 6 décembre 2026, deux jours avant le lancement. Le Propriétaire colle
`https://formations.auf.org/catalogue/2`. L'URL contient le mot « formations », elle part donc
en `/formations <URL>`, et le bot affiche cinq MOOC — Harvard, Google, Cisco, IBM, AWS — sous le
titre « Formations pour te distinguer · https://formations.auf.org/catalogue/2 ».

Aucune de ces formations n'est sur cette page. Le bot a inventé une liste et l'a attribuée à une
source. C'est la faute la plus grave que puisse commettre NexMove : la campagne de décembre
repose entièrement sur « vérifie la source officielle ».

Puis « Sure que ce sont des formations gratuites de l'auf ? » repart en nouvelle recherche, avec
la question comme titre. Le bot ne se corrige jamais.
"""
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402


# ── 1. Un lien ne part jamais en recherche ──

@pytest.mark.parametrize("url", [
    "https://formations.auf.org/catalogue/2",
    "https://l.auf.org/FQ-dec2026",
    "https://www.campusfrance.org/fr/formation-en-ligne",
    "regarde ça https://exemple.org/certification-gratuite",
    "https://ecoles.example.com/bourse",
])
def test_un_lien_ne_devient_pas_une_commande_de_recherche(url):
    assert main._free_text_to_command(url.lower(), url) == ""


@pytest.mark.parametrize("phrase,attendu", [
    ("je veux une formation en cybersécurité", "/formations"),
    ("je cherche un logement à Paris", "/logement"),
])
def test_une_vraie_demande_est_toujours_routee(phrase, attendu):
    """La garde ne doit pas assommer le routage normal."""
    assert main._free_text_to_command(phrase.lower(), phrase).startswith(attendu)


# ── 2. Un doute posé après une liste porte sur cette liste ──

def _sess_avec_liste():
    return {"user_id": "u", "channel": "telegram", "chat_id": "u", "etape": "ACTIF",
            "profil": {}, "historique": [],
            "last_liste": {"type": "formations", "sujet": "cybersécurité",
                           "titres": ["CS50", "Google Digital Garage", "Cisco"]}}


@pytest.mark.parametrize("q", [
    "Sure que ce sont des formations gratuites de l'auf ?",
    "tu es sûr ?",
    "c'est vrai ça ?",
    "d'où ça vient ?",
])
def test_un_doute_porte_sur_la_liste_precedente(q):
    assert main._suite_implicite(q.lower(), q, _sess_avec_liste())


def test_sans_liste_affichee_un_doute_ne_declenche_rien():
    s = _sess_avec_liste()
    s["last_liste"] = {}
    assert not main._suite_implicite("tu es sûr ?", "tu es sûr ?", s)


def test_une_vraie_nouvelle_demande_reste_une_nouvelle_demande():
    s = _sess_avec_liste()
    q = "trouve-moi plutôt des bourses au Canada"
    assert not main._suite_implicite(q.lower(), q, s)


# ── 3. Les règles de véracité sont dans la consigne du conseiller ──

def test_le_conseiller_ne_peut_plus_dire_qu_il_ne_lit_pas_les_liens():
    assert "ne dis JAMAIS que tu ne peux pas ouvrir" in main.CONSEILLER_PERSONA


def test_le_conseiller_ne_peut_plus_attribuer_un_contenu_a_une_source_non_lue():
    assert "n'attribue jamais à une page" in main.CONSEILLER_PERSONA
    assert "Mieux vaut une liste vide" in main.CONSEILLER_PERSONA
