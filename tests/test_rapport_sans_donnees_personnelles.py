"""Le rapport terrain ne doit pas publier l'identité de quelqu'un (v4.63).

LE DÉFAUT, vu sur un vrai rapport. Le 20/12/2026, le bot a produit son rapport hebdomadaire.
Dans la section 2, sous l'en-tête **« À coller dans `tests/jeu_routage.jsonl` »**, figurait une
ligne dont le `msg` était le **nom complet d'un utilisateur** — cinq prénoms et patronymes,
écrits par lui au bot juste après avoir reçu son CV.

`tests/jeu_routage.jsonl` vit dans un dépôt **public**. Suivre l'instruction du rapport à la
lettre — ce que le format encourage, puisqu'il est fait pour être collé sans relecture —
publiait l'identité d'une personne sur GitHub. Clonée, indexée, irrattrapable.

POURQUOI LA CORRECTION EST DANS LE RAPPORT ET PAS DANS LA CONSIGNE. On aurait pu écrire
« relis avant de coller ». Une consigne qui demande de relire un bloc conçu pour ne pas être
relu ne tient pas : elle marchera les trois premières semaines. Le rapport refuse donc
lui-même de servir ces lignes, les compte, dit pourquoi, et renvoie vers `/misses` sur le
serveur pour qui veut les lire.

CE QUE CES TESTS NE PROUVENT PAS. `_donnee_personnelle` est une heuristique, pas une garantie.
Elle attrape un e-mail, un numéro, et un message qui n'est qu'une suite de mots capitalisés.
Elle ne verra pas un nom glissé dans une phrase (« je m'appelle Jean Dupont »), ni une adresse
postale. Le test `test_un_nom_dans_une_phrase_nest_pas_attrape` l'écrit explicitement, pour
que personne ne prenne ce garde-fou pour une anonymisation.
"""
from datetime import datetime, timedelta, timezone
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main


# ── Ce qui doit être retenu ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("msg", "motif"), [
    # La forme exacte vue le 20/12/2026 : des majuscules, plusieurs éléments, rien d'autre.
    # Le nom réel n'est PAS recopié ici — ce fichier aussi est public.
    ("ABLO KOSSI MAWULI SEDJRO BENOIT", "nom de personne"),
    ("Dupont Jean Marie", "nom de personne"),
    ("Koffi Ablavi", "nom de personne"),
    ("mon numero est +229 62 11 87 61", "numéro de téléphone"),
    ("0197123456", "numéro de téléphone"),
    ("appelle moi au 01 97 12 34 56", "numéro de téléphone"),
    ("ecris moi a quelquun@exemple.com", "adresse e-mail"),
    ("quelquun@exemple.com", "adresse e-mail"),
])
def test_ce_qui_ne_doit_pas_partir_dans_un_fichier_public(msg, motif):
    assert main._donnee_personnelle(msg) == motif


# ── Ce qui doit passer : les vrais ratés de routage, qui sont la raison d'être du bloc ──────

@pytest.mark.parametrize("msg", [
    "T'as pas mis mon nom au complet",            # parle d'un nom sans en contenir un
    "Ce que tu m'as envoyé est-il pour les devops ?",
    "je cherche un emploi a Cotonou",
    "il reste des bourses pour le canada ?",
    "Bonjour 👋",
    "comment je fais pour le visa",
    "une formation gratuite en hacking",
])
def test_un_vrai_rate_de_routage_reste_collable(msg):
    assert main._donnee_personnelle(msg) == "", f"« {msg} » serait retiré du jeu d'évaluation"


# ── Les limites, écrites pour qu'on ne se raconte pas d'histoires ───────────────────────────

def test_un_nom_dans_une_phrase_nest_pas_attrape():
    """Limite connue et assumée : ce garde-fou n'est PAS une anonymisation.

    Il protège le cas mesuré — le message qui n'est QUE l'identité — parce que c'est celui
    que le rapport produit. Un nom glissé dans une phrase passe. Écrit ici pour que ce test
    serve d'avertissement plutôt que de fausse assurance.
    """
    assert main._donnee_personnelle("je m'appelle Jean Dupont et je cherche un stage") == ""


def test_le_biais_est_de_retenir_en_cas_de_doute():
    """« Erasmus Mundus » sera pris pour un nom. C'est le bon sens de l'erreur.

    Perdre une ligne du jeu d'évaluation se répare — le rapport dit qu'il l'a retirée et la
    ligne reste lisible sur le serveur. Publier l'identité de quelqu'un ne se répare pas.
    """
    assert main._donnee_personnelle("Erasmus Mundus") == "nom de personne"


# ── Le rapport lui-même : le bloc à coller doit être propre ─────────────────────────────────

# Le rapport lit les sept derniers jours : une date écrite ici expirait en une semaine (27/12/2026).
_HIER = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


def _bloc_jsonl(rapport: str) -> list:
    """Extrait les lignes du bloc ```jsonl``` — celui que le rapport dit de coller."""
    lignes, dedans = [], False
    for ligne in rapport.splitlines():
        if ligne.startswith("```jsonl"):
            dedans = True
            continue
        if dedans and ligne.startswith("```"):
            break
        if dedans:
            lignes.append(ligne)
    return lignes


def test_le_bloc_a_coller_ne_contient_aucune_donnee_personnelle(monkeypatch):
    """Le test de bout en bout : on injecte de vrais ratés, dont un nom, et on lit le rapport."""
    faux = [
        {"text": "ABLO KOSSI MAWULI SEDJRO BENOIT", "ts": _HIER, "kind": "sans_route"},
        {"text": "mon numero est 0197123456", "ts": _HIER, "kind": "sans_route"},
        {"text": "Ce que tu m'as envoyé est-il pour les devops ?", "ts": _HIER,
         "kind": "sans_route"},
    ]
    monkeypatch.setattr(main, "_misses_recent", lambda n=60: faux)
    rapport = main._rapport_testeurs(7)
    bloc = "\n".join(_bloc_jsonl(rapport))

    assert "devops" in bloc, "le vrai raté de routage doit rester dans le bloc"
    assert "ABLO" not in bloc and "KOSSI" not in bloc, "un nom est parti dans le bloc à coller"
    assert "0197123456" not in bloc, "un numéro est parti dans le bloc à coller"
    # Et le rapport doit DIRE ce qu'il a retiré, sinon le retrait est un mensonge par omission.
    assert "retiré" in rapport and "nom de personne" in rapport and "numéro de téléphone" in rapport


def test_le_rapport_ne_recopie_pas_ce_qu_il_a_retire(monkeypatch):
    """Retirer du bloc et recopier juste en dessous ne protégerait rien."""
    faux = [{"text": "ABLO KOSSI MAWULI SEDJRO BENOIT", "ts": _HIER,
             "kind": "sans_route"}]
    monkeypatch.setattr(main, "_misses_recent", lambda n=60: faux)
    rapport = main._rapport_testeurs(7)
    assert "ABLO" not in rapport and "MAWULI" not in rapport


def test_le_taux_de_comprehension_ne_ment_pas(monkeypatch):
    """Un message retiré du bloc reste un message non compris : il ne disparaît pas du compte.

    Sinon le garde-fou de vie privée gonflerait le taux de réussite — on se féliciterait
    d'avoir compris ce qu'on a seulement choisi de ne pas afficher.
    """
    faux = [{"text": "ABLO KOSSI MAWULI SEDJRO BENOIT", "ts": _HIER,
             "kind": "sans_route"}]
    monkeypatch.setattr(main, "_misses_recent", lambda n=60: faux)
    rapport = main._rapport_testeurs(7)
    # Le bloc est vide, mais le rapport annonce bien qu'il y avait 1 message à traiter.
    assert "0 message(s) sur 1" in rapport
