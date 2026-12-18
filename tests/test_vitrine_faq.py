"""La FAQ visible et la donnée structurée disent la MÊME chose.

Constaté le 18/12/2026 : la page portait 13 questions visibles et seulement 9 dans son
JSON-LD. Quatre n'étaient donc jamais indexées comme FAQ — dont celle sur l'orientation et
celle sur ce qui est conservé d'un mineur. Les deux copies avaient simplement divergé.

C'est la famille « une chose écrite deux fois » (CLAUDE.md § 3). La FAQ visible est la seule
source ; `scripts/gen-faq-jsonld.py` en dérive le JSON-LD ; ce test vérifie l'accord. Même
schéma que le test d'orientation, qui a la même garantie pour la même raison.
"""
import json
import pathlib
import subprocess
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = RACINE / "scripts" / "gen-faq-jsonld.py"
PAGE = RACINE / "web" / "index.html"
sys.path.insert(0, str(RACINE / "scripts"))


def _gen():
    import importlib.util
    spec = importlib.util.spec_from_file_location("genfaq", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_le_jsonld_est_a_jour():
    """Le garde-fou : si quelqu'un ajoute une question visible sans régénérer, ça tombe."""
    r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--verifie"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr or r.stdout


def test_toutes_les_questions_visibles_sont_dans_la_donnee_structuree():
    g = _gen()
    src = PAGE.read_text(encoding="utf-8")
    visibles = [q["name"] for q in g.faq_visible(src)]
    _, _, bloc = g.bloc_jsonld(src)
    indexees = [q["name"] for q in bloc["mainEntity"]]
    assert visibles == indexees, set(visibles) ^ set(indexees)
    assert len(visibles) >= 13


def test_les_trois_capacites_reelles_sont_sur_le_site():
    """La vitrine avait cinq versions de retard : elle ne disait rien des métiers manuels
    (v4.37), des recrutements de l'État (v4.34) ni des formations (v4.39). Un produit qui
    sait faire quelque chose et ne le dit nulle part ne le fait pas, du point de vue de
    quelqu'un qui cherche."""
    src = PAGE.read_text(encoding="utf-8").lower()
    for mot in ("maçon", "couturière", "aide-soignante", "gouv.bj", "formations professionnelles"):
        assert mot in src, mot


def test_le_jsonld_reste_un_json_valide():
    src = PAGE.read_text(encoding="utf-8")
    g = _gen()
    _, _, bloc = g.bloc_jsonld(src)
    json.dumps(bloc)           # lève si une entité HTML a fui dans la donnée
    for q in bloc["mainEntity"]:
        assert "<" not in q["name"] and "&nbsp;" not in q["name"], q["name"]
        assert "<" not in q["acceptedAnswer"]["text"], q["name"]
