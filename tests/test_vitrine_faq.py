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
import re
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


# ── LES CHIFFRES ANNONCÉS AU PUBLIC, posés le 20/12/2026 ──────────────────────────────────
# La page disait « 20 pays ». L'union des pays réellement couverts — guides visa plus sources
# d'emploi locales — en comptait 19 : « Nigéria » et « nigeria » y figuraient comme DEUX pays.
# Exactement le défaut de doublon trouvé la veille sur un flux déclaré avec et sans « www. »,
# sous une autre forme. Un chiffre faux sur une page publique est pire qu'un chiffre absent :
# il engage, et personne ne le relit.
#
# FORME CHOISIE : la page annonce un PLANCHER (« plus de 170 », « plus de 130 »), et le test
# vérifie que la réalité est au-dessus. Un chiffre exact serait faux au prochain ajout de
# source ; un plancher reste vrai pendant que le catalogue grandit, et le test n'attrape que
# le cas où il devient faux — celui qui compte.

def _main():
    import os
    import sys
    sys.path.insert(0, str(RACINE / "api"))
    os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
    import main
    return main


def test_le_nombre_de_sources_annonce_au_public_est_vrai():
    """« Plus de 170 sources » doit rester en dessous du compte réel. Si le catalogue tombe
    sous ce plancher, la vitrine ment et la CI doit le dire avant un visiteur."""
    import re
    src = PAGE.read_text(encoding="utf-8")
    annonces = [int(n) for n in re.findall(r"[Pp]lus de (\d+)\s*(?:</strong>)?\s*sources", src)]
    assert annonces, "la vitrine n'annonce plus de nombre de sources — ou sa formulation a changé"
    _main()
    import catalogue
    reel = min(len(catalogue.du_jour(j)) for j in range(7))      # la page dit « lues chaque jour »
    for n in annonces:
        assert reel > n, (
            f"la vitrine annonce « plus de {n} sources » et le catalogue n'en a que {reel} : "
            "corrige la page, pas ce test")


def test_le_nombre_de_pays_annonce_au_public_est_vrai():
    """La page disait « près de 20 pays ». Depuis la v4.66, 136 pays ont un portail d'État dans
    le code : l'ancienne phrase était devenue un euphémisme, et ce test demandait de la réécrire.
    Compté par code ISO, donc un pays ne peut plus compter deux fois sous deux orthographes."""
    import re
    _main()
    import sources_officielles
    annonces = [int(n) for n in re.findall(r"plus de (\d+) pays", PAGE.read_text(encoding="utf-8"))]
    assert annonces, "la vitrine n'annonce plus de nombre de pays, ou sa formulation a changé"
    reel = len([iso for iso, liste in sources_officielles.PORTAILS.items() if liste])
    for n in annonces:
        assert reel > n, f"la vitrine annonce « plus de {n} pays », le code n'en a que {reel}"


def test_la_vitrine_annonce_ce_que_le_produit_sait_vraiment_faire():
    """Famille déjà connue (« cinq versions de retard »). Deux capacités réelles et récentes
    n'étaient dites nulle part : écarter une source qui ne sert que des offres CLOSES (v4.54)
    et écarter une offre réservée à une autre NATIONALITÉ (v4.57). Un produit qui sait faire
    quelque chose et ne le dit nulle part ne le fait pas, du point de vue de quelqu'un qui
    cherche — et ici, ce sont deux raisons concrètes de lui faire confiance."""
    src = PAGE.read_text(encoding="utf-8").lower()
    for mot in ("déjà closes", "réservées à une autre nationalité", "ce nombre augmente"):
        assert mot in src, mot


def test_on_ne_dit_pas_que_les_donnees_restent_en_europe():
    """Elles y sont STOCKÉES. Le texte des demandes part chez des fournisseurs d'IA américains : la page
    confidentialité le dit, donc la vitrine et les affiches ne peuvent pas dire l'inverse (25/12/2026)."""
    sources = [*RACINE.glob("web/*.html"), RACINE / "brand/tools/textes.json", RACINE / "README.md"]
    fautifs = [p.name for p in sources
               if re.search(r"données\s+(?:restent|ne quittent)", p.read_text(encoding="utf-8"), re.I)]
    assert len(sources) > 5 and not fautifs, fautifs
