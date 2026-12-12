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
import pathlib
import re

RACINE = pathlib.Path(__file__).resolve().parent.parent
RENDER = RACINE / "brand" / "tools" / "render.sh"
VERIFIE = RACINE / "brand" / "tools" / "verifie.js"
GABARIT = RACINE / "brand" / "templates" / "post.html"

_FOLIO_RE = re.compile(r'"\d\d\s*/\s*10"')


def test_aucune_serie_ne_porte_de_folio():
    """Les trois : affiches 4:5, stories 9:16 et PDF d'impression. La première passe n'en
    avait retiré que vingt sur trente — la série PDF avait été oubliée."""
    s = RENDER.read_text(encoding="utf-8")
    restants = _FOLIO_RE.findall(s)
    assert not restants, restants


def test_les_trois_series_existent_toujours():
    """Garde-fou du garde-fou : le test ci-dessus passerait aussi si quelqu'un supprimait
    les appels. On vérifie donc que les trente lignes sont bien là, sans folio."""
    s = RENDER.read_text(encoding="utf-8")
    for prefixe, attendu in (("post POST_", 10), ("story POST_", 10), ("postpdf POST_", 10)):
        assert s.count(prefixe) == attendu, (prefixe, s.count(prefixe))


def test_le_verificateur_contrôle_ce_qui_est_publie():
    """verifie.js construisait ses propres URL avec un folio en dur : il validait donc une
    affiche différente de celle que render.sh produit."""
    assert "' / 10'" not in VERIFIE.read_text(encoding="utf-8")


def test_le_gabarit_sait_toujours_poser_un_folio():
    """On n'a pas arraché la fonctionnalité : une planche de contrôle INTERNE pourra encore
    numéroter ses pages. C'est l'usage public qui est écarté, pas le mécanisme."""
    assert 'id="n"' in GABARIT.read_text(encoding="utf-8")
