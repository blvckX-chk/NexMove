"""Les affiches publiées ne portent pas de numéro de série.

Relevé par le Propriétaire le 12/12/2026, en partageant une affiche sur WhatsApp et
Facebook : « pourquoi sur les affiches il y a des numéros en haut à droite ? »

Le folio (« 07 / 10 ») venait d'un réflexe de mise en page IMPRIMÉE — dans un magazine, les
pages se suivent, donc les numéroter aide à se repérer. Sur un réseau social, les
publications ne se suivent pas, et une affiche isolée est le cas NORMAL, pas l'exception.
Pour quelqu'un qui tombe dessus seul, « 07 / 10 » dit trois choses, toutes mauvaises :
  · « tu as raté les six premières » — un retardataire se sent en retard, donc il passe ;
  · « il n'y en aura que dix » — ça plafonne la campagne et rend la onzième illisible ;
  · ça expose un plan de production interne à des gens à qui il n'apporte rien.

Ce test garde les trois séries ET le vérificateur alignés : si le folio revient quelque
part, il doit revenir partout ou nulle part, sinon on contrôle autre chose que ce qu'on
publie — c'était le cas de `verifie.js`, qui portait encore le folio en dur.
"""
import json
import pathlib
import re

RACINE = pathlib.Path(__file__).resolve().parent.parent
RENDER = RACINE / "brand" / "tools" / "render.sh"
VERIFIE = RACINE / "brand" / "tools" / "verifie.js"
GABARIT = RACINE / "brand" / "templates" / "post.html"
TEXTES = RACINE / "brand" / "tools" / "textes.json"

_FOLIO_RE = re.compile(r'"\d\d\s*/\s*10"')


def test_aucune_serie_ne_porte_de_folio():
    """Les trois : affiches 4:5, stories 9:16 et PDF d'impression. La première passe n'en
    avait retiré que vingt sur trente — la série PDF avait été oubliée."""
    s = RENDER.read_text(encoding="utf-8")
    restants = _FOLIO_RE.findall(s)
    assert not restants, restants


def test_les_trois_series_existent_toujours():
    """Garde-fou du garde-fou : le test du folio passerait aussi si quelqu'un supprimait les
    appels. On vérifie donc que les trois séries sont bien là.

    Écrit d'abord avec le nombre 10 en dur — et cassé le 13/12/2026 par l'ajout de trois
    affiches validées. Un test qui fige un nombre destiné à grandir se casse à chaque
    progrès, et on finit par le corriger sans réfléchir. Ce qui compte n'est pas « dix »,
    c'est que les trois séries soient COMPLÈTES et d'accord entre elles, et qu'elles
    couvrent exactement les affiches déclarées au vérificateur."""
    s = RENDER.read_text(encoding="utf-8")
    comptes = {p: s.count(p) for p in ("post POST_", "story POST_", "postpdf POST_")}
    assert len(set(comptes.values())) == 1, comptes      # les trois séries d'accord
    n = next(iter(comptes.values()))
    assert n >= 10, comptes                              # on n'en perd jamais
    declarees = len(json.loads(TEXTES.read_text(encoding="utf-8")))
    assert n == declarees, (comptes, declarees)          # rien rendu qui ne soit déclaré


def test_le_verificateur_contrôle_ce_qui_est_publie():
    """verifie.js construisait ses propres URL avec un folio en dur : il validait donc une
    affiche différente de celle que render.sh produit."""
    assert "' / 10'" not in VERIFIE.read_text(encoding="utf-8")


def test_le_gabarit_sait_toujours_poser_un_folio():
    """On n'a pas arraché la fonctionnalité : une planche de contrôle INTERNE pourra encore
    numéroter ses pages. C'est l'usage public qui est écarté, pas le mécanisme."""
    assert 'id="n"' in GABARIT.read_text(encoding="utf-8")


def test_le_dossier_publie_contient_toutes_les_affiches_declarees():
    """Le dépôt est PUBLIC, et `brand/exports/` est ce qu'on y publie.

    Défaut constaté le 14/12/2026 : la normalisation du folio avait été faite dans
    `brand/out/` (le rendu, ignoré par Git) mais JAMAIS reportée dans `brand/exports/`.
    Résultat : les affiches numérotées étaient toujours en ligne dans le dépôt public, et
    les trois affiches validées le 13/12 n'y étaient pas du tout. Un rendu qu'on ne publie
    pas ne corrige rien ; c'est le dossier publié qui fait foi pour qui télécharge.

    Ce test ne peut pas juger du CONTENU d'un PNG, mais il attrape le défaut qui se répète :
    une affiche ajoutée au rendu et oubliée à la publication.
    """
    # La source de vérité des noms de fichiers est render.sh : « post POST_11_metiers ».
    declarees = set(re.findall(r"post (POST_\d\d_[a-z]+)", RENDER.read_text(encoding="utf-8")))
    assert len(declarees) == len(json.loads(TEXTES.read_text(encoding="utf-8")))
    exports = RACINE / "brand" / "exports"
    for sous_dossier, suffixe in (("", ".png"), ("story", ".png"), ("canva", ".pdf")):
        presentes = {f.stem for f in (exports / sous_dossier).glob("POST_*" + suffixe)}
        manquantes = declarees - presentes
        assert not manquantes, (sous_dossier or "exports/", sorted(manquantes))
