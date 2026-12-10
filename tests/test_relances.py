"""Le bot redemande-t-il une information au lieu d'avancer, et le voit-on ?

Pourquoi ce fichier existe. Le garde-fou `_relance_en_boucle` arrête la deuxième demande de
précision d'affilée : c'est lui qui évite le « parler à un mur » qui fait abandonner. Mais il
ne comptait que ce que `_est_relance` reconnaissait, et `_est_relance` était une regex de neuf
tournures. Mesure du 10/12/2026 sur `tests/jeu_relances.jsonl` : **0 relance vue sur 20** dès
qu'on écrit les phrases sans réutiliser ces tournures. Le garde-fou ne gardait presque rien.

Ce que mesurent les lots. Le lot 1 reprend les tournures connues : il ne mesure rien, il
vérifie seulement qu'on n'a rien cassé. Le lot 2 a été écrit avant la correction, sans
reprendre ces tournures : c'est lui qui dit ce que le détecteur rate. Le lot 3 contient des
messages qui FONT avancer, dont beaucoup finissent par une question, parce que l'invite du
conseiller impose une clôture contextuelle : il compte les faux positifs.

Limite à dire. Les trois lots sont écrits par moi (`"source": "écrit"`), aucun ne vient du
terrain. Le lot 2 a été écrit avant le correctif, donc il n'est pas surappris, mais j'ai
corrigé jusqu'à ce qu'il passe : son score n'est pas une prédiction sur des phrases inconnues.
Les vraies relances sont produites par le modèle en production et ne sont pas journalisées
aujourd'hui.

Lancer seul, avec les scores :
    python3 -m pytest tests/test_relances.py -q -s
"""
import inspect
import json
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402

JEU = RACINE / "tests" / "jeu_relances.jsonl"

# Planchers par lot. Le lot 2 est à 0.90 et non à 1.0 : j'ai corrigé jusqu'à ce qu'il passe,
# donc exiger 100 % figerait mon réglage plutôt qu'une capacité. Le lot 3 n'a pas de plancher
# de score mais un plafond de faux positifs : zéro.
PLANCHERS = {1: 1.0, 2: 0.90}
FAUX_POSITIFS_MAX = 0


def _cas():
    with open(JEU, encoding="utf-8") as f:
        for ligne in f:
            ligne = ligne.strip()
            if not ligne:
                continue
            c = json.loads(ligne)
            if "_entete" not in c:
                yield c


CAS = list(_cas())


def test_le_jeu_est_lisible_et_etiquete():
    assert len(CAS) >= 50
    for c in CAS:
        assert c["attendu"] in ("relance", "avance")
        assert c["source"] in ("écrit", "terrain")
        assert c["lot"] in (1, 2, 3)


@pytest.mark.parametrize("lot", sorted(PLANCHERS))
def test_score_par_lot(lot, capsys):
    sous = [c for c in CAS if c["lot"] == lot]
    bons = [c for c in sous
            if main._est_relance(c["message"]) == (c["attendu"] == "relance")]
    score = len(bons) / len(sous)
    with capsys.disabled():
        print(f"\n  lot {lot} : {len(bons)}/{len(sous)} = {score:.0%} "
              f"(plancher {PLANCHERS[lot]:.0%})")
        for c in sous:
            if c not in bons:
                print("     raté :", c["message"][:72])
    assert score >= PLANCHERS[lot]


def test_aucun_faux_positif():
    """Prendre une étape utile pour une relance coûte plus cher qu'une relance manquée au
    premier tour : le message de repli remplacerait la suite concrète que la personne attend."""
    faux = [c["message"] for c in CAS
            if c["attendu"] == "avance" and main._est_relance(c["message"])]
    assert len(faux) <= FAUX_POSITIFS_MAX, faux


def test_une_commande_nommee_fait_toujours_avancer():
    for m in ("Tape /veille et je lance la recherche.",
              "Tu veux voir les tarifs ? /offres",
              "Fais /creercv, 5 questions courtes et c'est prêt."):
        assert main._est_relance(m) is False, m


def test_une_reponse_informative_nest_pas_une_relance():
    """Sans question, il n'y a pas de redemande : deux conseils d'affilée ne doivent jamais
    déclencher le repli, même si aucune action n'a été lancée."""
    s = {}
    for m in ("Campus France demande un dossier complet avant la date limite.",
              "Un visa étudiant exige une attestation d'inscription et une preuve de ressources."):
        assert main._est_relance(m) is False, m
        assert main._relance_en_boucle(m, s) is False
    assert s["relance_suite"] == 0


def test_la_derniere_question_decide():
    """Un « je » plus haut dans le message ne rachète pas une redemande finale."""
    assert main._est_relance("Je n'ai pas bien saisi ta demande. Tu veux quoi au final ?") is True
    assert main._derniere_question("Je vois. Tu cherches quoi ?") == "Tu cherches quoi ?"
    assert main._derniere_question("Pas de question ici.") == ""


def test_la_deuxieme_relance_declenche_le_repli_et_le_journal():
    """Deux redemandes de suite : la réponse visible est remplacée, et le cas part au journal
    sous `clarif_repetee` pour devenir une route plus tard. Faute de pouvoir rejouer tout le
    conseiller ici, on vérifie que les deux gestes sont bien dans la branche qui s'exécute."""
    s = {}
    assert main._relance_en_boucle("Tu parles de quel pays ?", s) is False
    assert main._relance_en_boucle("Et ton niveau d'études ?", s) is True

    src = inspect.getsource(main._ap_conseiller)
    i = src.find("_relance_en_boucle")
    assert i > 0
    branche = src[i:i + 600]
    assert "Je n'arrive pas à cerner ta demande" in branche
    assert "clarif_repetee" in branche
