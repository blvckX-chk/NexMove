#!/usr/bin/env python3
"""sonde-officiels.py — chaque portail d'État du registre répond-il VRAIMENT aujourd'hui ?

Le registre (api/sources_officielles.py) n'admet qu'une page LUE. Cette règle ne vaut que si on
peut la rejouer : un ministère change d'adresse sans prévenir, et envoyer quelqu'un sur une page
morte coûte plus que de ne rien proposer.

USAGE
    python scripts/sonde-officiels.py              # les portails proposés
    python scripts/sonde-officiels.py --non-lus    # ceux qu'on n'avait pas pu lire
    python scripts/sonde-officiels.py --json

À lancer aussi depuis le serveur : certains États coupent la connexion aux centres de données
américains et répondent normalement à un hébergeur européen.
Code de sortie 1 si au moins un portail PROPOSÉ ne répond plus.
"""
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
import sources_officielles as so

AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

# Un « 000 » seul ne dit pas quoi faire. Le 23/12/2026, 18 portails sur 23 le rendaient depuis le
# serveur, pour quatre raisons différentes : seule la première veut dire que l'adresse est morte.
CAUSES = {"6": "adresse inexistante", "28": "délai dépassé", "35": "connexion coupée par le site",
          "52": "réponse vide", "56": "connexion coupée par le site", "60": "certificat invalide"}


def lit(url: str, delai: int = 20) -> dict:
    """Une lecture, certificat vérifié. curl : il suit les redirections comme un navigateur."""
    try:
        # Pas d'interpréteur de commandes, et les adresses viennent du registre, jamais d'un
        # utilisateur : rien d'extérieur n'entre dans cette ligne.
        r = subprocess.run(  # noqa: S603
            ["curl", "-sL", "--compressed", "-m", str(delai), "--max-filesize", "8000000", "-A", AGENT,  # noqa: S607
             "-w", "\n@@%{http_code} %{exitcode} %{url_effective}", url],
            capture_output=True, timeout=delai + 5)
    except (subprocess.TimeoutExpired, OSError):
        return {"url": url, "code": "000", "titre": "", "finale": "", "cause": "délai dépassé"}
    corps, _, fin = r.stdout.decode("utf-8", "replace").rpartition("\n@@")
    code, sortie, finale = (fin.split(" ", 2) + ["", ""])[:3]
    m = re.search(r"<title[^>]*>(.*?)</title>", corps, re.S | re.I)
    return {"url": url, "code": code, "finale": finale.strip(), "octets": len(corps), "cause": CAUSES.get(sortie, ""),
            "titre": so._texte(m.group(1))[:80] if m else ""}


def sonde(url: str) -> dict:
    r = lit(url)
    # Deuxième essai, plus lent : sans lui, un site chargé passe pour un site mort.
    if r["code"] != "200":
        r = lit(url, 30)
    mur = re.search(r"just a moment|attention required|access denied|maintenance|radware|"
                    r"something went wrong|unavailable|^\s*(403|404|500|error)\b", r["titre"], re.I)
    r["ok"] = r["code"] == "200" and r.get("octets", 0) > 300 and not mur
    return r


def main() -> int:
    if "--non-lus" in sys.argv:
        cibles = [(i, u) for i, u in so.PORTAILS_NON_LUS.items()]
    else:
        cibles = [(i, p["url"]) for i, ps in so.PORTAILS.items() for p in ps]
        cibles += [("org", o["url"]) for o in so.ORGANISMES + so.FINANCEMENTS]
    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda c: dict(sonde(c[1]), pays=c[0]), cibles))
    if "--json" in sys.argv:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for r in res:
            print(f"{'OK ' if r['ok'] else 'NON'} {r['pays']:3} {r['code']} {r['url']} | {r['titre'] or r['cause']}"
                  + (f" -> {r['finale']}" if r["finale"].rstrip('/') != r["url"].rstrip('/') else ""))
        print(f"\n{sum(r['ok'] for r in res)}/{len(res)} répondent")
    return 0 if "--non-lus" in sys.argv or all(r["ok"] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())
