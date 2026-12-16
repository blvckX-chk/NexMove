"""Deux défauts VUS EN PRODUCTION le 16/12/2026, après le déploiement de la v4.46.

La capture du Propriétaire montrait enfin trois vraies offres DevOps à Cotonou — la correction
de fond tenait. Mais deux choses clochaient encore dans la mise en forme, et elles se voient :

  1. le conseil se terminait sur « …surtout avant le 31 / 12 / 2026 pour l » ;
  2. il disait « Mets à jour TON CV en soulignant TES compétences » à quelqu'un qui cherchait
     POUR UN TIERS — alors que la « raison » de l'offre, elle, disait bien « ses compétences ».
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402

SRC = (RACINE / "api" / "main.py").read_text(encoding="utf-8")


# ══════════════════════════════════════════════════════════════════════════════════════════
# 1. ON COUPE D'ABORD, ON REMET EN PHRASE ENSUITE
#
# `_trim_to_sentence` ramène un texte coupé à sa dernière phrase complète. Il était appelé
# AVANT un `[:260]` brut : la coupe défaisait le travail. L'ordre des deux opérations est
# tout le défaut — chacune prise seule était correcte.
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_le_conseil_ne_se_termine_jamais_sur_un_mot_coupe():
    """Le cas exact de la capture : la phrase finissait sur « pour l »."""
    long = ("Cible d'abord les offres locales à Cotonou pour faciliter ton installation, puis "
            "explore les missions internationales si tu souhaites voyager. Mets à jour ton CV "
            "en soulignant tes compétences DevOps et postule rapidement, surtout avant le "
            "31/12/2026 pour les offres qui ferment bientôt.")
    rendu = main._coupe_lisible(long, 260)
    assert rendu.endswith((".", "!", "?", "…")), rendu
    assert not rendu.endswith(("pour l", "pour le", "pour les o")), rendu
    assert len(rendu) < len(long)
    # Et jamais au milieu d'un mot : le dernier morceau doit être un mot entier du texte.
    dernier = rendu.rstrip(".…!?").split()[-1]
    assert dernier in long.replace(".", " ").split(), (dernier, rendu)


def test_la_coupe_vient_avant_la_mise_en_phrase_dans_le_code():
    """Le garde-fou : c'est l'ORDRE qui était faux, et seul l'ordre peut le trahir."""
    assert "_md_clean(_coupe_lisible(_cons, 260))" in SRC
    # L'ancienne forme — mise en phrase PUIS coupe brute — ne doit plus exister.
    assert "_md_clean(_cons)[:260]" not in SRC


def test_la_raison_de_chaque_offre_suit_la_meme_regle():
    """Même défaut, même famille : la raison était coupée à 160 après la mise en phrase."""
    assert '_coupe_lisible(_sanitize_doc_text(str(opp.get("raison", "") or "")), 160)' in SRC


def test_un_texte_deja_court_nest_pas_abime():
    """L'erreur chère serait de tronquer un conseil qui tenait très bien."""
    court = "Postule avant le 31 décembre et prépare ton CV."
    assert main._coupe_lisible(court, 260) == court
    # Et un texte sans ponctuation finale, mais qui tient, reste intact.
    assert main._coupe_lisible("Prépare ton dossier", 260) == "Prépare ton dossier"


# ══════════════════════════════════════════════════════════════════════════════════════════
# 2. TUTOYER LE DEMANDEUR, PARLER DU CANDIDAT À LA 3e PERSONNE
#
# « TUTOIE (jamais vous) » et « c'est pour quelqu'un d'autre » se contredisaient dans la même
# invite. Le modèle a tranché dans le mauvais sens pour le conseil, et dans le bon pour la
# raison. On ne laisse pas une contradiction arbitrer à notre place.
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_la_regle_de_personne_depend_de_qui_on_cherche_pour():
    assert "regle_personne = (" in SRC
    assert "{regle_personne}" in SRC
    # La formulation figée « qui TUTOIENT (jamais « vous ») » ne doit plus être en dur
    # dans le corps de l'invite : elle est devenue l'une des DEUX branches.
    assert "actionnables, qui TUTOIENT (jamais « vous »)," not in SRC


def test_pour_un_tiers_on_interdit_explicitement_ton_cv():
    deb = SRC.index("regle_personne = (")
    bloc = SRC[deb:deb + 600]
    assert "3e personne" in bloc
    assert "ne lui dis jamais « ton CV »" in bloc
    assert "il/elle" in bloc


def test_la_phrase_reelle_du_proprietaire_est_bien_lue_comme_un_tiers():
    """Si cette détection repasse à « moi », les deux corrections ci-dessus ne servent plus."""
    assert main._pour_un_tiers(
        "J'ai quelqu'un qui a des notions en devops qui quitte Lomé pour s'installer à Cotonou")
