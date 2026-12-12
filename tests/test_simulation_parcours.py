"""Simulation de parcours : la matrice des messages qu'un vrai utilisateur envoie.

Née de la demande du Propriétaire le 12/12/2026 : « fais une simulation sérieuse sur tous
les cas d'entrée possibles ». La première exécution a montré que **6 recherches sur 24**,
écrites en français courant, n'avaient AUCUNE route et tombaient sur le conseiller — qui a
interdiction de nommer des opportunités. L'usage principal du produit échouait sur la
formulation, en silence, et rien ne le signalait.

Ce fichier transforme cette simulation en garde-fou. Il ne vérifie pas la QUALITÉ d'une
réponse rédigée par le modèle : il vérifie la DÉCISION du bot, qui est déterministe.

Les exemples évitent volontairement l'informatique. Le Propriétaire l'a demandé, et la
raison est de fond : le produit s'adresse d'abord à des gens en santé, en bâtiment, en
commerce, en couture, en agriculture, en sécurité — et le code était écrit comme si tout le
monde cherchait un poste de développeur.
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main            # noqa: E402
import orientation as ori  # noqa: E402


def _route(t: str) -> str:
    return main._free_text_to_command(t.lower(), t)


# ── Chercher du travail, dans tous les métiers ──────────────────────────────────────────
EMPLOI = [
    "je cherche un poste d'aide-soignante à Cotonou",
    "des offres de comptable au Bénin",              # n'avait aucune route avant le 12/12
    "offres pour juriste d'entreprise",              # idem
    "travail de sécurité, agent de surveillance",    # idem
    "je suis maçon, il y a du travail ?",
    "je veux travailler comme chauffeur poids lourd",
    "emploi en agriculture vers Parakou",
    "je suis couturière, je cherche un atelier qui embauche",
    "du boulot dans la restauration à Abidjan",
    "un poste de magasinier en logistique",
    "je veux bosser dans l'élevage de volaille",
    "des offres en menuiserie",
    "poste de sage-femme dans une clinique",
    "offres de vendeuse en boutique",
]


def test_toute_recherche_demploi_part_en_recherche():
    rates = [t for t in EMPLOI if not _route(t).startswith(("/mobilite", "/veille"))]
    assert not rates, rates


# ── Se former, dans tous les domaines ───────────────────────────────────────────────────
FORMATION = [
    "je veux une formation en couture",
    "formation en comptabilité et gestion",
    "des formations en soudure",
    "formation d'aide-soignante au Bénin",
    "apprendre la mécanique auto",                   # n'avait aucune route avant le 12/12
    "des cours de pâtisserie professionnelle",       # idem
    "formation en agro-alimentaire",
    "je veux me former en électricité bâtiment",
    "formation en topographie",
    "apprentissage de la maçonnerie",
]


def test_toute_demande_de_formation_part_en_formations():
    rates = [t for t in FORMATION
             if not _route(t).startswith(("/formations", "/ecoles", "/orientation"))]
    assert not rates, rates


# ── Ce qui ne doit SURTOUT PAS partir en recherche ──────────────────────────────────────
# L'élargissement du 12/12 a immédiatement cassé « poste de télé », rattrapé par un test
# écrit bien avant. C'est ce qui a imposé le lexique de métiers : le discriminant n'est pas
# grammatical, il est sémantique. Ce lot garde la porte fermée.
PAS_UNE_RECHERCHE = [
    "poste de télé",
    "mon travail de maths",
    "mon poste de radio",
    "je regarde un poste de télévision",
    "c'est quoi vos offres ?",
    "offres premium combien ?",
    "mon métier de père me fatigue",
]


def test_les_faux_amis_ne_partent_pas_en_recherche():
    partis = [(t, _route(t)) for t in PAS_UNE_RECHERCHE if _route(t).startswith("/mobilite")]
    assert not partis, partis


def test_le_lexique_couvre_bien_autre_chose_que_linformatique():
    """Le produit s'adresse d'abord à des filières manuelles, sanitaires et commerciales."""
    for domaine in ("maconnerie", "couture", "elevage", "soudure", "coiffure", "comptabilite",
                    "infirmier", "securite", "menuiserie", "douane", "peche", "patisserie",
                    "topographie", "sage-femme", "magasinage", "aviculture"):
        assert domaine in main._METIERS_ET_DOMAINES, domaine


# ── Procédures pays ─────────────────────────────────────────────────────────────────────
def test_les_etudes_en_france_sont_reconnues_quelle_que_soit_la_matiere():
    """« mes études de DROIT en France » ne contenait pas la chaîne exacte « études en
    france » et n'avait aucune route."""
    for t in ("je veux faire mes études de droit en France, par où je commence ?",
              "je veux étudier la médecine en France",
              "campus france c'est quoi"):
        assert _route(t) == "/campusfrance", (t, _route(t))


def test_une_bourse_pour_etudier_en_france_reste_une_recherche():
    """Garde-fou de la règle ci-dessus : une demande de financement n'est pas une procédure."""
    for t in ("des bourses pour étudier le droit en France",
              "je cherche des offres en France"):
        assert _route(t).startswith("/mobilite"), (t, _route(t))


# ── Détresse : haute précision, rappel élargi aux formes NUES seulement ─────────────────
def test_les_tournures_nues_depuisement_sont_vues():
    for t in ("j'en peux plus, je suis au bout", "j'en peux plus", "je suis au bout"):
        assert ori.detecte_detresse(t), t


def test_la_lassitude_ordinaire_ne_declenche_pas_un_message_de_crise():
    """Répondre par un message de crise à « j'en peux plus de chercher du travail » serait
    déplacé, et ferait fuir. Le faux positif coûte ici autant que le faux négatif."""
    for t in ("j'en peux plus de chercher du travail", "j'en peux plus de ce patron",
              "je suis au bout de mes économies"):
        assert not ori.detecte_detresse(t), t


# ── Promesses de l'accueil tenues par le code ───────────────────────────────────────────
def test_aucune_commande_declaree_sans_cv_ne_reclame_un_cv():
    """L'accueil promet « tu n'as rien à m'envoyer pour commencer ». /ecoles et /canada
    figuraient dans _PREONB_DIRECT — donc déclarées utilisables sans profil — et refusaient
    pourtant de répondre sans CV. Contradiction interne doublée d'une promesse rompue."""
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    for interdit in ("Fais d'abord /start puis envoie ton CV · je cible ensuite les écoles",
                     "Fais d'abord /start puis envoie ton CV · je détermine ensuite"):
        assert interdit not in src, interdit
