#!/usr/bin/env python3
"""sonde-sources.py — chaque source du catalogue répond-elle VRAIMENT aujourd'hui ?

POURQUOI CE SCRIPT EXISTE
Le 18/12/2026, à la question « toutes les sources sont-elles accessibles ? », personne ne
pouvait répondre. On a sondé à la main : sur 24 sources actives, 20 servaient des éléments,
une répondait vide, et TROIS étaient mortes depuis un temps inconnu — deux en 404 (le chemin
du flux a disparu) et une en 502. Elles étaient déclarées, interrogées à chaque cycle, et
rendaient zéro. Rien, nulle part, ne le signalait.

Un flux qui meurt ne fait pas de bruit : il rend simplement une liste vide, et le catalogue
continue d'annoncer 24 sources. C'est le même défaut que l'offre périmée — l'absence qu'on
ne voit pas.

USAGE
    python scripts/sonde-sources.py              # tableau lisible
    python scripts/sonde-sources.py --json       # pour un cron ou un tableau de bord
    python scripts/sonde-sources.py --tout       # inclut les sources derrière une variable

SUR LE SERVEUR, dans le conteneur : les dépendances Python y sont, pas forcément sur l'hôte.
    docker exec -i -e PYTHONPATH=/app forge-nex-api sh -c 'cat >/tmp/s.py; python /tmp/s.py' <scripts/sonde-sources.py

AJOUTÉ LE 19/12/2026 — L'ÉTAT « GELÉE »
Une source peut mourir sans jamais cesser de répondre. Mesure du 19/12 : mladiinfo.eu sert
du 2026 dans son flux général et du 2019-2025 dans toutes ses rubriques. Elle répond 200,
rend douze éléments, et ses titres sont de vraies opportunités — closes depuis deux ans.
Avant ce contrôle, elle comptait « OK » ici. Une source gelée est à désactiver, pas à
surveiller : faire postuler dans le vide est pire que ne rien proposer.

Le code de sortie vaut 1 si au moins une source est en ERREUR (réseau, HTTP non-200, parsing).
Une source qui répond correctement mais n'a rien à offrir ce jour-là n'est PAS une erreur :
le flux Bénin de Novojob était vide le 18/12 alors que celui de Côte d'Ivoire servait vingt
offres. C'est une information, pas une panne.

Aucune écriture : ce script ne touche ni la base, ni le pool d'opportunités.
"""
import argparse
import asyncio
import json
import os
import pathlib
import socket
import sys
import time
from urllib.parse import urlparse

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "sonde")

import catalogue
import collecte
import main   # le chemin sys.path doit être posé avant cet import (E402 n'est pas activé, voir ruff.toml)


async def _hotes_inconnus(items: list) -> list:
    """Les sites visés par les liens de cette source et qui n'existent pas dans l'annuaire du web.
    Une simple question de nom : aucune page n'est demandée à personne."""
    async def _absent(hote: str) -> bool:
        try:
            await asyncio.get_running_loop().getaddrinfo(hote, 443)
            return False
        except socket.gaierror as e:
            return e.errno == socket.EAI_NONAME      # une panne passagère du DNS n'est pas une absence
    hotes = sorted({urlparse(str(i.get("url") or "")).hostname or "(lien sans adresse)" for i in items})
    absents = await asyncio.gather(*[_absent(h) for h in hotes])
    return [h for h, a in zip(hotes, absents, strict=True) if a]


async def _sonde(source: dict) -> dict:
    url = source["url"]
    kind = source.get("kind")
    debut = time.time()
    try:
        items = await collecte.lire_source(source)
        n = len(items)
        detail = ""
        if items and collecte.flux_gele(items):
            # AJOUTÉ LE 19/12/2026. Une source déclarée peut GELER après son entrée : le site
            # vit, son flux de rubrique n'est plus alimenté, et il continue de servir ses
            # archives. Elle compte alors « ok » dans toutes les mesures précédentes tout en
            # faisant postuler dans le vide. Mesurée ici, elle ne peut plus se cacher.
            datables, recents, annees = collecte.fraicheur_de_flux(items)
            etat = "gelee"
            detail = (f"{recents}/{datables} de moins de {collecte.FLUX_FRAICHEUR_JOURS} jours "
                      f"· années {annees} — sert des offres EXPIRÉES")
        elif items and (morts := await _hotes_inconnus(items)):
            # Du 13 au 24/12/2026, FUN-MOOC comptait « OK » avec des liens en « fun-mooc.frfr ».
            etat, detail = "erreur", f"liens vers une adresse qui n'existe pas : {', '.join(morts)[:80]}"
        elif items:
            etat = "ok"
        else:
            # ZÉRO ÉLÉMENT NE DIT PAS POURQUOI, et c'est tout l'enjeu : les lecteurs avalent
            # un 404 comme un flux vide et rendent [] dans les deux cas. Sans cette seconde
            # requête, un flux dont le chemin a disparu se lit « rien de neuf aujourd'hui »
            # — ce qui est faux, et le reste pendant des mois. On redemande donc le statut.
            etat, detail = "vide", "répond 200, rien à offrir aujourd'hui (deux lectures)"
            try:
                r = await main.http().get(url, headers={"User-Agent": collecte._BROWSER_UA},
                                          timeout=20.0, follow_redirects=True)
                if r.status_code != 200:
                    etat, detail = "erreur", f"HTTP {r.status_code} — le flux ne répond plus"
                elif n := len(await collecte.lire_source(source)):
                    # arabjobs.com sert sa liste une fois sur deux, novojob.com dépasse parfois le
                    # délai : une seule lecture les disait vides.
                    etat, detail = "ok", "(au second essai)"
            except Exception as e:
                etat, detail = "erreur", f"{type(e).__name__}: {e}"[:110]
    except Exception as e:                     # une source qui tombe ne doit pas tout arrêter
        etat, n, detail = "erreur", 0, f"{type(e).__name__}: {e}"[:120]
    return {"url": url, "type": source.get("type", "?"), "scope": source.get("scope", "?"),
            "lecteur": kind or "rss", "etat": etat, "elements": n,
            "secondes": round(time.time() - debut, 1), "detail": detail}


async def _sonde_cles() -> list:
    """Les sources à clé, absentes du catalogue des flux : une clé refusée rend une liste vide.

    Ajouté le 24/12/2026 : ReliefWeb était fermé depuis quatre jours et cette sonde n'en disait rien.
    Le suivi des pannes est remplacé ici : il écrit dans la base, et le bot croirait l'alerte déjà
    donnée."""
    codes: dict = {}
    main.pannes.noter = lambda service, code, consequence="": codes.__setitem__(service, code)

    async def _reliefweb():
        return await collecte.fetch_reliefweb() + await collecte.fetch_reliefweb_formations()
    a_cle = [("ReliefWeb", collecte.RELIEFWEB_APPNAME, _reliefweb),
             ("Adzuna", collecte.ADZUNA_APP_ID and collecte.ADZUNA_APP_KEY, lambda: collecte.fetch_adzuna("comptable"))]
    lignes = []
    for nom, cle, lire in a_cle:
        if not cle:
            continue
        debut = time.time()
        n = len(await lire())
        code = codes.get(nom)
        etat = "ok" if n else "vide" if code == 200 else "erreur"
        detail = "" if code == 200 else f"HTTP {code} · {main.pannes.REFUS.get(code, 'pas de réponse valable')}"
        lignes.append({"url": f"{nom} (clé)", "type": "emploi", "scope": "both", "lecteur": "api",
                       "etat": etat, "elements": n, "secondes": round(time.time() - debut, 1), "detail": detail})
    return lignes


# Toutes les sources d'un coup, sur le petit serveur de production, fausserait la mesure : des
# délais dépassés par notre faute se liraient « source en panne », et le bot ralentirait.
PARALLELES = 12


async def _tout(inclure_inactives: bool) -> list:
    sources = [s for s in catalogue.SOURCE_CATALOG
               if inclure_inactives or catalogue._source_active(s)]
    places = asyncio.Semaphore(PARALLELES)

    async def _a_son_tour(source: dict) -> dict:
        async with places:
            return await _sonde(source)
    return list(await asyncio.gather(*[_a_son_tour(s) for s in sources])) + await _sonde_cles()


def main_cli() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", help="sortie JSON")
    ap.add_argument("--tout", action="store_true",
                    help="inclut les sources désactivées par variable d'environnement")
    args = ap.parse_args()

    resultats = asyncio.run(_tout(args.tout))
    if args.json:
        print(json.dumps(resultats, ensure_ascii=False, indent=1))
    else:
        marque = {"ok": "OK   ", "vide": "VIDE ", "gelee": "GELÉE", "erreur": "ERREUR"}
        for r in sorted(resultats, key=lambda x: (x["etat"] != "erreur", x["etat"] != "gelee",
                                                  x["etat"] != "vide", -x["elements"])):
            print(f"{marque[r['etat']]} {str(r['elements']).rjust(3)} éléments · "
                  f"{r['type'][:9].ljust(9)} · {str(r['secondes']).rjust(4)}s · "
                  f"{r['url'][:70]} {r['detail']}")
        n_ok = sum(1 for r in resultats if r["etat"] == "ok")
        n_vide = sum(1 for r in resultats if r["etat"] == "vide")
        n_gel = sum(1 for r in resultats if r["etat"] == "gelee")
        n_err = sum(1 for r in resultats if r["etat"] == "erreur")
        print(f"\n{n_ok} servent des éléments récents · {n_vide} répondent sans rien offrir · "
              f"{n_gel} gelées · {n_err} en erreur · {len(resultats)} sondées")
        if n_vide:
            print("Une source vide n'est pas forcément cassée : elle peut n'avoir rien publié "
                  "aujourd'hui. Deux jours de suite, en revanche, méritent un coup d'œil.")
        if n_gel:
            print("Une source GELÉE, elle, est à désactiver : elle sert de vraies offres déjà "
                  "closes. Faire postuler dans le vide est pire que ne rien proposer.")
    return 1 if any(r["etat"] == "erreur" for r in resultats) else 0


if __name__ == "__main__":
    sys.exit(main_cli())
