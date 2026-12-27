#!/usr/bin/env python3
"""Refait `_VRAIS_MOTS` dans api/langage.py : les mots du dictionnaire qu'une correction de faute abîmerait.

À relancer après tout ajout à `_MOTS` : « stade » ne doit pas devenir « stage ». Ne tourne jamais sur le serveur.

    sudo apt-get install wfrench wamerican
    python3 scripts/mots_proches.py
"""
import pathlib
import re
import sys
import textwrap
from multiprocessing import Pool

API = pathlib.Path(__file__).resolve().parent.parent / "api"
sys.path.insert(0, str(API))
import langage

DICTIONNAIRES = ("/usr/share/dict/french", "/usr/share/dict/american-english")


def main() -> int:
    tous = {m for c in DICTIONNAIRES for m in pathlib.Path(c).read_text(encoding="utf-8").split() if m.isalpha() and m[0].islower()}
    tous = sorted(tous)
    with Pool() as p:
        mots = {langage.plie(m) for m, proche in zip(tous, p.map(langage._proche, tous, chunksize=2000), strict=True) if proche}
    module = API / "langage.py"
    texte = module.read_text(encoding="utf-8")
    neuf = '_VRAIS_MOTS = frozenset("""\n' + textwrap.fill(" ".join(sorted(mots)), 150) + '\n""".split())'
    module.write_text(re.sub(r'_VRAIS_MOTS = frozenset\("""\n.*?"""\.split\(\)\)', lambda _: neuf, texte, count=1, flags=re.S), encoding="utf-8")
    print(f"{len(mots)} mots protégés")
    return 0


if __name__ == "__main__":
    sys.exit(main())
