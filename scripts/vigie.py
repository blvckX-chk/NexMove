#!/usr/bin/env python3
"""La vigie : regarde NexMove de l'extérieur, depuis GitHub (.github/workflows/vigie.yml).

Le bot annonce lui-même ses soucis sur Telegram, tant qu'il vit. Si le serveur, le tunnel ou Telegram
tombe, il n'annonce plus rien. Cette vigie ouvre alors un ticket sur le dépôt, ce qui envoie un e-mail au
propriétaire, et le ferme au retour. Elle ne connaît aucun secret : elle lit deux adresses publiques.

    python3 scripts/vigie.py               # regarde et affiche, rien d'autre
    python3 scripts/vigie.py --signaler    # ouvre, ou ferme, le ticket
"""
from __future__ import annotations
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api-nexmove.blvckunlimited.space/health"
SITE = "https://nexmove.blvckunlimited.space/"
ESSAIS, PAUSE_S = 3, 60        # un déploiement coupe l'API moins longtemps que ça
ROBOT = "github-actions[bot]"
TITRE = "🚨 NexMove ne répond pas normalement"


def _lire(url: str) -> tuple[int, str]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "vigie"})  # noqa: S310 — adresses fixes, en https
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 — idem
            return r.status, r.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def _un_regard(url: str) -> str:
    """"" si tout va bien, sinon ce qui ne va pas."""
    try:
        code, corps = _lire(url)
        if code != 200:
            return f"HTTP {code}"
        if url == API:
            etat = json.loads(corps).get("status")
            return "" if etat == "ok" else f"état « {etat} »"
        return "" if "NexMove" in corps else "la page ne contient pas NexMove"
    except Exception as e:
        return type(e).__name__


def regarder() -> dict:
    """{nom: raison} pour ce qui reste en défaut après tous les essais."""
    restent = {"API du bot": API, "Site": SITE}
    raisons: dict = {}
    for essai in range(ESSAIS):
        if essai:
            time.sleep(PAUSE_S)
        raisons = {nom: r for nom, url in restent.items() if (r := _un_regard(url))}
        restent = {nom: restent[nom] for nom in raisons}
        if not raisons:
            break
    return raisons


def _github(methode: str, chemin: str, corps: dict | None = None):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{chemin}", method=methode,
        data=json.dumps(corps).encode() if corps is not None else None,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 — api.github.com
        return json.loads(r.read())


def signaler(raisons: dict) -> str:
    """Un seul ticket ouvert à la fois : il s'ouvre à la panne et se ferme au retour."""
    # Le dépôt est public : n'importe qui peut ouvrir un ticket au même titre et faire croire que la
    # panne est déjà signalée. Seuls ceux du robot comptent.
    ouverts = [t["number"] for t in _github("GET", "issues?state=open&per_page=100")
               if t["title"] == TITRE and t["user"]["login"] == ROBOT]
    if raisons and not ouverts:
        qui = os.environ.get("GITHUB_REPOSITORY_OWNER", "")
        _github("POST", "issues", {"title": TITRE, "body": (
            "\n".join(f"- **{nom}** : {r}" for nom, r in raisons.items())
            + f"\n\nVu {ESSAIS} fois de suite. Que faire : `docs/RUNBOOK.md`, §2. "
              f"Ce ticket se fermera tout seul au retour.\n\n@{qui}")})
        return "ticket ouvert"
    if not raisons and ouverts:
        for n in ouverts:
            _github("POST", f"issues/{n}/comments", {"body": "✅ Tout répond de nouveau."})
            _github("PATCH", f"issues/{n}", {"state": "closed"})
        return "ticket fermé"
    return "déjà signalé" if raisons else "rien à signaler"


if __name__ == "__main__":
    vus = regarder()
    print("\n".join(f"❌ {nom} : {r}" for nom, r in vus.items()) or "✅ L'API et le site répondent.")
    if "--signaler" in sys.argv:
        print(signaler(vus))
