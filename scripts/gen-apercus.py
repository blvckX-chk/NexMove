#!/usr/bin/env python3
"""Dessine l'image que WhatsApp, Facebook et LinkedIn montrent sous un lien du site : une par page, une par lien court.

Les textes ne sont pas ici : ceux d'une page viennent de ses balises og:title et og:description, ceux d'un lien court de `vigie/liens.mjs`.
L'accueil garde web/og.png. Les offres ont la leur, dessinée par l'API à la demande.

Usage : python3 scripts/gen-apercus.py [--verifier]        (--verifier : ne dessine rien, sort en erreur si une image manque ou ne dit plus la même chose)
"""
import hashlib
import html
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys

from PIL import Image

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
import story

SORTIE = RACINE / "web" / "apercus"


def a_dessiner() -> dict:
    """nom de l'image -> (titre, sous-titre)."""
    lu = subprocess.run([shutil.which("node"), "--input-type=module", "-e", "import { CARTES } from './vigie/liens.mjs'; console.log(JSON.stringify(CARTES));"],  # noqa: S603 (commande écrite ici, sans rien de l'extérieur)
                        capture_output=True, text=True, cwd=RACINE, check=True)
    images = {nom: tuple(textes) for nom, textes in json.loads(lu.stdout).items()}
    for page in sorted((RACINE / "web").glob("*.html")):
        t = page.read_text(encoding="utf-8")
        if f"/apercus/{page.stem}.jpg" in t:
            titre, sous = (html.unescape(re.search(rf'<meta property="og:{b}" content="([^"]*)"', t)[1]) for b in ("title", "description"))
            images[page.stem] = (titre.removesuffix(" · NexMove"), sous)
    return images


def main() -> int:
    perimees = []
    for nom, textes in a_dessiner().items():
        marque = hashlib.sha256("|".join(textes).encode()).hexdigest()[:16].encode()
        cible = SORTIE / f"{nom}.jpg"
        if cible.exists() and Image.open(cible).info.get("comment") == marque:
            continue
        perimees.append(cible.name)
        if "--verifier" not in sys.argv:
            SORTIE.mkdir(exist_ok=True)
            Image.open(io.BytesIO(story.apercu(*textes))).save(cible, "JPEG", quality=86, optimize=True, progressive=True, comment=marque)
    if perimees and "--verifier" in sys.argv:
        print(f"❌ À redessiner : {', '.join(perimees)}. Lance : python3 scripts/gen-apercus.py", file=sys.stderr)
        return 1
    print(f"✅ {len(perimees)} image(s) dessinée(s)" if perimees else "✅ Chaque lien a son image")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
