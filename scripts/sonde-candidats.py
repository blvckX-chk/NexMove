#!/usr/bin/env python3
"""sonde-candidats.py — mesurer une source AVANT de la déclarer.

DIFFÉRENCE AVEC sonde-sources.py
    sonde-sources.py interroge le catalogue existant : « est-ce que ce qu'on annonce
    répond encore ? ».
    Celui-ci interroge des sources qu'on n'a PAS encore ajoutées : « est-ce que ça
    mérite d'entrer ? ». C'est l'outillage de la règle du projet — on mesure avant
    d'ajouter, et on écrit pourquoi on refuse.

CE QU'IL VÉRIFIE, DANS CET ORDRE
    1. robots.txt. Lu en premier, et un refus est un refus : une source interdite est
       écartée sans même être interrogée. On ne contourne pas.
    2. La réponse HTTP elle-même, avec son statut — pour qu'un 404 ne se lise jamais
       « rien de neuf aujourd'hui ».
    3. Ce que le lecteur en extrait VRAIMENT : le nombre d'éléments et, surtout, deux
       titres d'exemple. Le piège de décembre reste le même : un motif trop large rend
       des dizaines de « liens » qui sont des RUBRIQUES, pas des offres. Un compte seul
       ne le dit pas ; deux titres, si.
    4. La DATE de ce qu'elle sert. Ajouté le 19/12/2026, après une mesure : mladiinfo.eu
       sert du 2026 dans son flux général et du 2019-2025 dans TOUTES ses rubriques —
       ses archives de rubrique sont gelées. Une source gelée passe les trois contrôles
       ci-dessus sans broncher : elle répond 200, elle rend des éléments, et ses titres
       sont de vraies opportunités. Ce sont de vraies opportunités EXPIRÉES. C'est pire
       qu'une source absente : elle fait postuler dans le vide. Même raison que
       matchworks.app derrière son drapeau.
       Mesure glissante sur 400 jours, pas « année en cours » : au 2 janvier, un flux
       sain ne contient que du mois précédent et serait déclaré gelé à tort.

USAGE
    python scripts/sonde-candidats.py candidats.json
    python scripts/sonde-candidats.py candidats.json --json > mesures.json
    python scripts/sonde-candidats.py candidats.json --parallele 6

    candidats.json : une liste d'entrées au MÊME format que SOURCE_CATALOG, pour qu'une
    candidate retenue se recopie telle quelle dans le catalogue, sans retouche.

        [{"url": "https://exemple.org/feed/", "type": "bourse", "scope": "intl"},
         {"url": "https://exemple.org/jobs", "type": "emploi", "scope": "local",
          "kind": "html", "motif": "/job/\\\\d+"}]

Aucune écriture : ni base, ni pool, ni catalogue. Le verdict reste humain.
"""
import argparse
import asyncio
import json
import os
import pathlib
import sys
import time
import urllib.parse

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "sonde")

import main   # le chemin sys.path doit être posé avant cet import (E402 n'est pas activé)

# Un robots.txt se lit une fois par domaine, pas une fois par candidate : plusieurs
# candidates partagent souvent un hôte (/feed/, /jobs/feed, /category/x/feed).
_ROBOTS: dict = {}
_VERROU_ROBOTS: dict = {}


def _agents_du_robots(txt: str) -> list:
    """Découpe un robots.txt en blocs (agents visés, règles), dans l'ordre du fichier."""
    blocs, agents, regles = [], [], []
    for ligne in txt.splitlines():
        ligne = ligne.split("#", 1)[0].strip()
        if not ligne or ":" not in ligne:
            continue
        cle, _, val = ligne.partition(":")
        cle, val = cle.strip().lower(), val.strip()
        if cle == "user-agent":
            if regles:                      # un nouvel agent après des règles ouvre un bloc
                blocs.append((agents, regles))
                agents, regles = [], []
            agents.append(val.lower())
        elif cle in ("allow", "disallow"):
            regles.append((cle, val))
    if agents or regles:
        blocs.append((agents, regles))
    return blocs


def _robots_autorise(txt: str, chemin: str, agent: str = "*") -> tuple:
    """Renvoie (autorisé, règle appliquée). Plus longue règle gagnante, comme les moteurs.

    Pas de bibliothèque : urllib.robotparser ignore Allow dans certains cas et ne dit pas
    QUELLE règle a tranché. Ici on veut pouvoir écrire la règle dans le commentaire du
    catalogue — « robots.txt n'interdit que /login » est une mesure, « robots OK » n'en
    est pas une.
    """
    blocs = _agents_du_robots(txt)
    vises = [b for b in blocs if agent.lower() in b[0]] or [b for b in blocs if "*" in b[0]]
    meilleure = (0, True, "")
    for _, regles in vises:
        for sens, motif in regles:
            if not motif:                   # « Disallow: » vide = tout est permis
                continue
            cible = motif.rstrip("*")
            if chemin.startswith(cible) and len(cible) >= meilleure[0]:
                meilleure = (len(cible), sens == "allow", f"{sens}: {motif}")
    return meilleure[1], meilleure[2]


async def _robots(url: str, agent: str) -> tuple:
    """(autorisé, détail). Un robots.txt absent (404) n'interdit rien — c'est la norme."""
    p = urllib.parse.urlsplit(url)
    hote = f"{p.scheme}://{p.netloc}"
    if hote not in _ROBOTS:
        verrou = _VERROU_ROBOTS.setdefault(hote, asyncio.Lock())
        async with verrou:
            if hote not in _ROBOTS:         # revérifié sous verrou : deux candidates du même
                try:                        # hôte sondées en parallèle ne lisent qu'une fois
                    r = await main.http().get(f"{hote}/robots.txt", timeout=15.0,
                                              headers={"User-Agent": agent},
                                              follow_redirects=True)
                    _ROBOTS[hote] = r.text if r.status_code == 200 else ""
                except Exception:
                    _ROBOTS[hote] = ""
    txt = _ROBOTS[hote]
    if not txt:
        return True, "aucun robots.txt"
    chemin = p.path or "/"
    ok, regle = _robots_autorise(txt, chemin, agent)
    return ok, (regle or "rien n'interdit ce chemin")


async def _lit(source: dict) -> list:
    kind = source.get("kind")
    if kind == "html":
        return await main.fetch_html_listing(source["url"], source["motif"])
    if kind == "json":
        return await main.fetch_json_listing(
            source["url"], source.get("chemin", "objects"), source.get("champs", {}),
            base_liens=source.get("base_liens", ""),
            titre_min=int(source.get("titre_min", 15)))
    return await main.fetch_rss(source["url"])


# La mesure de fraîcheur vit dans api/main.py, aux côtés des lecteurs de flux : les DEUX
# sondes la partagent, pour que le seuil ne puisse pas diverger entre elles.
_FRAICHEUR_JOURS = main.FLUX_FRAICHEUR_JOURS
_FRAICHEUR_PART = main.FLUX_FRAICHEUR_PART
_fraicheur = main.fraicheur_de_flux


async def _sonde(source: dict, agent: str) -> dict:
    url = source["url"]
    debut = time.time()
    res = {"url": url, "type": source.get("type", "?"), "scope": source.get("scope", "?"),
           "lecteur": source.get("kind") or "rss", "elements": 0, "exemples": [],
           "http": "", "robots": "", "verdict": "", "detail": ""}
    try:
        autorise, regle = await _robots(url, agent)
        res["robots"] = regle
        if not autorise:
            res["verdict"], res["detail"] = "refus", "robots.txt interdit ce chemin"
            res["secondes"] = round(time.time() - debut, 1)
            return res
        # Le statut d'abord, les éléments ensuite : les lecteurs avalent un 404 comme un
        # flux vide. Sans cette requête, un chemin disparu se lit « source calme ».
        try:
            r = await main.http().get(url, headers={"User-Agent": agent}, timeout=20.0,
                                      follow_redirects=True)
            res["http"] = str(r.status_code)
            res["taille"] = len(r.content or b"")
        except Exception as e:
            res["http"] = f"{type(e).__name__}"
            res["verdict"], res["detail"] = "erreur", f"{type(e).__name__}: {e}"[:110]
            res["secondes"] = round(time.time() - debut, 1)
            return res
        items = await _lit(source)
        res["elements"] = len(items)
        res["exemples"] = [str(i.get("titre", ""))[:72] for i in items[:2]]
        datables, recents, annees = _fraicheur(items)
        res["datables"], res["recents"], res["annees"] = datables, recents, annees
        if items and datables and recents / datables < _FRAICHEUR_PART:
            # Elle répond, elle rend des offres, et ces offres sont expirées.
            res["verdict"] = "gelee"
            res["detail"] = (f"{recents}/{datables} éléments de moins de "
                             f"{_FRAICHEUR_JOURS} jours · années {annees}")
        elif items:
            res["verdict"] = "retenue"
            if not datables:
                res["detail"] = "aucune date lisible : fraîcheur NON mesurée"
        elif res["http"] != "200":
            res["verdict"], res["detail"] = "erreur", f"HTTP {res['http']}"
        else:
            res["verdict"], res["detail"] = "vide", "répond 200, aucun élément extrait"
    except Exception as e:
        res["verdict"], res["detail"] = "erreur", f"{type(e).__name__}: {e}"[:120]
    res["secondes"] = round(time.time() - debut, 1)
    return res


async def _campagne(candidats: list, agent: str, parallele: int) -> list:
    # On ne martèle pas : un plafond de requêtes simultanées, et un délai entre les vagues.
    # Sonder cinquante sites d'un coup, c'est se comporter comme ce qu'on prétend ne pas être.
    sema = asyncio.Semaphore(max(1, parallele))

    async def _une(c):
        async with sema:
            r = await _sonde(c, agent)
            await asyncio.sleep(0.4)
            return r
    return list(await asyncio.gather(*[_une(c) for c in candidats]))


def main_cli() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("fichier", help="JSON : liste d'entrées au format SOURCE_CATALOG")
    ap.add_argument("--json", action="store_true", help="sortie JSON")
    ap.add_argument("--parallele", type=int, default=6, help="requêtes simultanées (défaut 6)")
    ap.add_argument("--agent", default=main._BROWSER_UA, help="user-agent déclaré")
    ap.add_argument("--retenues", action="store_true",
                    help="n'imprime que les candidates retenues, au format du catalogue")
    args = ap.parse_args()

    candidats = json.loads(pathlib.Path(args.fichier).read_text(encoding="utf-8"))
    if isinstance(candidats, dict):
        candidats = [candidats]
    resultats = asyncio.run(_campagne(candidats, args.agent, args.parallele))

    if args.retenues:
        for r in resultats:
            if r["verdict"] == "retenue":
                src = next(c for c in candidats if c["url"] == r["url"])
                print(json.dumps(src, ensure_ascii=False) + ",")
        return 0
    if args.json:
        print(json.dumps(resultats, ensure_ascii=False, indent=1))
        return 0

    marque = {"retenue": "RETENUE", "gelee": "GELÉE  ", "vide": "VIDE   ",
              "erreur": "ERREUR ", "refus": "REFUS  "}
    ordre = {"retenue": 0, "gelee": 1, "vide": 2, "erreur": 3, "refus": 4}
    for r in sorted(resultats, key=lambda x: (ordre[x["verdict"]], -x["elements"])):
        print(f"{marque[r['verdict']]} {str(r['elements']).rjust(3)} · "
              f"{r['type'][:10].ljust(10)} · http {r['http'][:12].ljust(12)} · {r['url'][:62]}")
        if r["exemples"]:
            print(f"         ↳ « {' » / « '.join(r['exemples'])} »")
        if r["detail"]:
            print(f"         ↳ {r['detail']}")
    n = {v: sum(1 for r in resultats if r["verdict"] == v) for v in marque}
    print(f"\n{n['retenue']} retenues · {n['gelee']} gelées · {n['vide']} vides · "
          f"{n['erreur']} en erreur · {n['refus']} refusées par robots.txt · "
          f"{len(resultats)} sondées")
    print("« Retenue » veut dire : le lecteur en extrait des éléments RÉCENTS aujourd'hui. "
          "Avant d'ajouter, LIRE les titres d'exemple — un motif trop large rend des "
          "rubriques, pas des offres.")
    print("« Gelée » veut dire : elle répond, elle rend de vraies offres, et ces offres "
          "sont expirées. On ne l'ajoute pas : faire postuler dans le vide est pire que "
          "ne rien proposer.")
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
