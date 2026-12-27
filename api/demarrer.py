"""Démarre l'API sans les droits d'administrateur. C'est ce que lance le Dockerfile.

Le conteneur tournait en administrateur (relevé le 25/12/2026). Une faille dans le bot donnait alors tout le conteneur,
et la base du serveur, avec les droits les plus larges. Le démarrage garde ces droits le temps d'une chose :
rendre `data/` au compte `nexmove`, car ce dossier du serveur a été créé par l'administrateur. Il les abandonne
ensuite, sans pouvoir les reprendre, et laisse sa place à uvicorn.

En Python et non en shell : `deploy.sh` copie tous les `.py`, un fichier d'un autre type se serait perdu en route.
"""
from __future__ import annotations
import ctypes
import os

COMPTE = 10001                 # le compte « nexmove » du Dockerfile
DONNEES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
API = ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]  # noqa: S104 : dans le conteneur ; seul 127.0.0.1 est publié


def rendre(dossier: str, compte: int) -> None:
    """Tout le contenu de `dossier` à `compte`, sans suivre un lien qui en sortirait."""
    os.makedirs(dossier, exist_ok=True)
    os.lchown(dossier, compte, compte)
    for ici, dossiers, fichiers in os.walk(dossier):
        for nom in dossiers + fichiers:
            os.lchown(os.path.join(ici, nom), compte, compte)


def quitter_les_droits(compte: int) -> None:
    os.setgroups([])
    os.setgid(compte)
    os.setuid(compte)
    ctypes.CDLL(None).prctl(38, 1, 0, 0, 0)      # PR_SET_NO_NEW_PRIVS : aucun programme lancé ensuite ne les rend


def main() -> None:
    if os.getuid() == 0:
        try:
            rendre(DONNEES, COMPTE)
        except OSError as e:                     # sans la base, le bot ne sert à rien : mieux vaut qu'il parte ainsi
            print(f"⚠️  data/ n'a pas pu être rendu au compte nexmove ({e}) : l'API garde les droits d'administrateur.", flush=True)
        else:
            quitter_les_droits(COMPTE)
            os.environ["HOME"] = "/tmp"  # noqa: S108 : `/root` ne lui est plus ouvert
    os.execvp(API[0], API)  # noqa: S606 : une liste écrite ici, sans shell


if __name__ == "__main__":
    main()
