#!/usr/bin/env python3
"""Reconstruit la donnée structurée FAQPage À PARTIR de la FAQ visible de web/index.html.

POURQUOI CE SCRIPT EXISTE
La page portait DEUX copies de la FAQ : les <details> que le visiteur lit, et un bloc
JSON-LD que Google lit. Elles avaient divergé — 13 questions visibles, 9 dans le JSON-LD.
Quatre questions n'étaient donc jamais indexées comme FAQ, dont celles sur l'orientation
et sur ce qui est conservé d'un mineur.

C'est la famille « une chose écrite deux fois » (CLAUDE.md § 3). On ne recolle pas à la
main : la FAQ visible devient la SEULE source, le JSON-LD en est dérivé, et un test vérifie
que les deux sont d'accord. Même schéma que le test d'orientation (`gen-orientation-web.py`).

Usage : python3 scripts/gen-faq-jsonld.py [--verifie]
  --verifie : ne réécrit rien, sort en erreur si le JSON-LD est périmé (pour la CI).
"""
import html
import json
import pathlib
import re
import sys

PAGE = pathlib.Path(__file__).resolve().parent.parent / "web" / "index.html"
_DETAILS = re.compile(r"<details[^>]*>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", re.S)


def _texte(brut: str) -> str:
    """Enlève le balisage et rend les entités : le JSON-LD veut du texte, pas du HTML."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", brut))).strip()


def faq_visible(src: str) -> list:
    return [{"@type": "Question", "name": _texte(q),
             "acceptedAnswer": {"@type": "Answer", "text": _texte(r)}}
            for q, r in _DETAILS.findall(src)]


def bloc_jsonld(src: str):
    """Rend (début, fin, données) du bloc FAQPage, ou None."""
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', src, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "FAQPage":
            return m.start(1), m.end(1), d
    return None


def main() -> int:
    src = PAGE.read_text(encoding="utf-8")
    questions = faq_visible(src)
    if not questions:
        print("Aucune question trouvée dans la FAQ visible.", file=sys.stderr)
        return 2
    trouve = bloc_jsonld(src)
    if not trouve:
        print("Aucun bloc FAQPage dans la page.", file=sys.stderr)
        return 2
    deb, fin, actuel = trouve
    attendu = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": questions}
    if actuel == attendu:
        print(f"FAQ à jour · {len(questions)} questions")
        return 0
    if "--verifie" in sys.argv:
        print(f"FAQPage PÉRIMÉ : {len(actuel.get('mainEntity', []))} questions dans le JSON-LD, "
              f"{len(questions)} visibles. Lance : python3 scripts/gen-faq-jsonld.py", file=sys.stderr)
        return 1
    PAGE.write_text(src[:deb] + json.dumps(attendu, ensure_ascii=False) + src[fin:], encoding="utf-8")
    print(f"FAQPage régénéré · {len(questions)} questions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
