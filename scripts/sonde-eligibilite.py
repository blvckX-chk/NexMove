#!/usr/bin/env python3
"""Combien d'offres servies AUJOURD'HUI sont fermées à un candidat, par sa NATIONALITÉ ?

POURQUOI CETTE SONDE EXISTE. Le 19/12/2026, l'audit du profilage a trouvé que `nationalite`
était demandée à l'utilisateur pendant l'onboarding et n'agissait nulle part : elle n'atteignait
qu'une chaîne de prompt, jamais un tri ni un score. Pendant ce temps `pays_exclus` — ce que
l'utilisateur ne VEUT pas — était filtré de façon déterministe. On respectait donc « pas la
France » et pas du tout « je suis béninois, cette bourse est réservée aux Indiens ».

Le filtre `_restriction_de_nationalite` a été posé le 20/12 en réponse. CETTE SONDE EST SA
MESURE : elle dit, sur de vraies données du jour, combien d'offres il écarte et lesquelles.
Sans elle, « 5,8 % » serait une affirmation. Avec elle, c'est un chiffre qu'on peut refaire.

CE QU'ELLE NE DIT PAS. Une restriction de nationalité vit le plus souvent dans le CORPS de
l'annonce. Depuis la v4.75 on le lit quand le flux le livre ; sinon, on ne voit que le titre, l'URL
et l'extrait. Tout chiffre sorti d'ici est donc un PLANCHER, jamais un total.

Usage :
    python3 scripts/sonde-eligibilite.py                  # candidat béninois, tout le catalogue
    python3 scripts/sonde-eligibilite.py --pays Nigeria   # un autre candidat, pour comparer
    python3 scripts/sonde-eligibilite.py --limite 30      # n'échantillonne que 30 sources
"""
import argparse
import asyncio
import os
import random
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("TELEGRAM_TOKEN", "sonde")
os.environ.setdefault("OPENROUTER_API_KEY", "sonde")

import catalogue
import collecte
import main   # le chemin sys.path doit être posé avant cet import (E402 n'est pas activé)


async def _lire(s: dict) -> list:
    """Lit une source avec SON lecteur. Une erreur n'arrête pas la sonde : on compte ce qu'on a."""
    try:
        return await collecte.lire_source(s)
    except Exception as e:
        print(f"   (illisible : {s['url']} — {e})", file=sys.stderr)
        return []


async def run(pays: str, limite: int, graine: int, types: str = "") -> int:
    srcs = [s for s in catalogue.SOURCE_CATALOG if catalogue._source_active(s)]
    if types:
        voulus = {t.strip() for t in types.split(",") if t.strip()}
        inconnus = voulus - set(catalogue.TYPES_DE_SOURCE)
        if inconnus:
            print(f"type(s) inconnu(s) : {sorted(inconnus)} — connus : {catalogue.TYPES_DE_SOURCE}")
            return 2
        srcs = [s for s in srcs if s.get("type") in voulus]
    if limite and limite < len(srcs):
        random.seed(graine)
        srcs = random.sample(srcs, limite)

    lus, fermes = 0, []
    for s in srcs:
        for item in await _lire(s):
            lus += 1
            # La sonde interroge la MÊME fonction que la production : si le filtre change,
            # ce chiffre change avec lui. Une sonde qui réimplémente la règle ne mesure rien.
            motif = main._restriction_de_nationalite(item, pays)
            admis = [x for x in str(item.get("eligibles") or "").split(",") if x]
            if not motif and admis and main.so.iso_du_nom(pays) not in admis:
                motif = f"d'après l'article : {', '.join(main.so.nom_pays(i) for i in admis[:3])}"
            if motif:
                fermes.append((motif, item.get("titre", ""), s["url"]))

    print(f"\n{len(srcs)} sources · {lus} titres lus · candidat : {pays}")
    if not lus:
        print("Aucun titre lu — réseau coupé ou sources injoignables. Rien à conclure.")
        return 1
    part = 100 * len(fermes) / lus
    print(f"→ {len(fermes)} offres FERMÉES à ce candidat par sa nationalité ({part:.1f} %)\n")
    for motif, titre, _u in fermes[:25]:
        print(f"   [{motif}] {titre[:88]}")
    if len(fermes) > 25:
        print(f"   … et {len(fermes) - 25} autres")
    print("\nCe chiffre est un PLANCHER : une source sans article dans son flux n'est jugée que sur "
          "le titre,\nl'URL et l'extrait.")
    await main.http().aclose()
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pays", default="Bénin",
                    help="pays du candidat, tel que `_NAT_PAYS` le nomme (défaut : Bénin)")
    ap.add_argument("--limite", type=int, default=0,
                    help="n'échantillonner que N sources (0 = toutes)")
    ap.add_argument("--graine", type=int, default=7,
                    help="graine de l'échantillon, pour que deux mesures soient comparables")
    ap.add_argument("--types", default="",
                    help="ne garder que ces types, séparés par des virgules (ex. bourse,fellowship). "
                         "Indispensable pour COMPARER deux mesures : un pourcentage calculé sur "
                         "un autre périmètre ne se compare pas au précédent.")
    a = ap.parse_args()
    sys.exit(asyncio.run(run(a.pays, a.limite, a.graine, a.types)))
