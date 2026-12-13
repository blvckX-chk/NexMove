"""« Ailleurs » ne veut pas dire « la France ».

Trouvé le 13/12/2026 en relisant, commande par commande, ce qu'on DIT au modèle — ce
qu'aucun outil d'analyse de code ne regarde. Trois commandes supposaient en dur que la
personne est ÉTUDIANTE et qu'elle part en FRANCE :

  · `/logement` : ville par défaut « France », et une requête contenant CROUS, résidence
    universitaire et garant Visale — trois dispositifs français réservés aux étudiants ;
  · `/budget` : ville par défaut « France », budget demandé EN EUROS, et rappel des
    « ressources à justifier pour le visa/Campus France » ;
  · `/dossier` : invite « conseiller en candidatures internationales (Campus France) ».

Quelqu'un qui déménage à Cotonou pour un poste de magasinier recevait des conseils sur le
CROUS et un budget en euros. C'est la même faute que l'invite de `/formations` qui nommait
Coursera : le modèle suivait la consigne, la consigne était fausse.

Aucun test ici ne touche au réseau ni au modèle.
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402

SRC = (RACINE / "api" / "main.py").read_text(encoding="utf-8")


def _c(objectif="", pays="", ville=""):
    return main._cadre_destination({"preferences": {"objectif": objectif, "pays_cibles": pays}},
                                   ville)


# ── La monnaie suit la destination, pas l'habitude du développeur ───────────────────────
def test_la_monnaie_suit_la_destination():
    assert _c("travailler", "Bénin")["monnaie"] == "FCFA"
    assert "FCFA" == _c("travailler", ville="Cotonou")["monnaie"]
    assert "euros" in _c("étudier", "France")["monnaie"]
    assert "euros" in _c("étudier", ville="Lyon")["monnaie"]
    assert "canadiens" in _c("étudier", "Canada")["monnaie"]


def test_une_destination_hors_zone_connue_reste_prudente():
    """On ne devine pas une monnaie qu'on ne connaît pas : on demande l'ordre de grandeur
    en FCFA, qui est la référence de la personne."""
    m = _c("travailler", "Afrique du Sud")["monnaie"]
    assert "locale" in m and "FCFA" in m


def test_sans_destination_aucune_monnaie_nest_inventee():
    assert _c()["monnaie"] == "la monnaie locale"


# ── L'angle « étudiant » n'est pris que si l'objectif le dit ────────────────────────────
def test_letiquette_etudiant_vient_de_lobjectif():
    assert _c("étudier", "France")["etudiant"] is True
    assert _c("formation", "Bénin")["etudiant"] is True
    assert _c("travailler", "Bénin")["etudiant"] is False


def test_un_profil_vide_nest_pas_presume_etudiant():
    """Première version du correctif : `not _is_travail(...)`, donc un profil VIDE était
    présumé étudiant. C'était remplacer une supposition par une autre. Sans objectif connu,
    on ne parle ni de CROUS, ni de visa étudiant, ni de preuve de ressources."""
    assert _c()["etudiant"] is False
    assert _c(ville="Abidjan")["etudiant"] is False


def test_aucune_ville_par_defaut_nest_imposee():
    """« France » était la valeur par défaut de /logement et de /budget. L'ignorance se dit,
    elle ne se comble pas par un pays."""
    assert _c()["ou"] == "la ville visée"
    assert "france" not in _c()["ou"].lower()


# ── Les trois chemins ne portent plus leur présupposé ───────────────────────────────────
def test_logement_ne_force_plus_les_dispositifs_francais():
    """CROUS, résidence universitaire et garant Visale n'existent qu'en France, et seulement
    pour les étudiants. Ils ne doivent être nommés que si les DEUX conditions tiennent."""
    debut = SRC.index('if low.startswith("/logement")')
    bloc = SRC[debut:SRC.index('if low.startswith("/entretien")', debut)]
    assert "_fr_etudiant" in bloc, bloc[:300]
    assert 'or "France"' not in bloc           # plus de ville par défaut
    # Chaque mention des dispositifs français est sur une ligne CONDITIONNELLE : soit elle
    # porte le test `if _fr_etudiant`, soit elle est dans la branche qui les INTERDIT.
    for ligne in bloc.splitlines():
        if "Visale" not in ligne or ligne.lstrip().startswith("#"):
            continue
        assert ("_fr_etudiant" in ligne or "Mentionne le CROUS" in ligne
                or "hors de France" in ligne), ligne


def test_budget_ne_demande_plus_des_euros_par_defaut():
    debut = SRC.index('if low.startswith("/budget")')
    bloc = SRC[debut:debut + 1800]
    assert "_cadre_destination" in bloc
    assert "en euros · et l'ordre de grandeur en FCFA" not in bloc
    assert 'or "France"' not in bloc
    assert "cherche du travail, pas une inscription" in bloc


def test_dossier_ne_presume_plus_letranger():
    assert "Tu es conseiller en candidatures internationales (Campus France, bourses)" not in SRC
    debut = SRC.index("Tu es conseiller en candidatures.")
    assert "Ne présume ni l'étranger, ni le cadre académique" in SRC[debut:debut + 500]
