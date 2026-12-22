"""Le logo existe en deux encres, et c'est le MÊME dessin.

Validé par le Propriétaire le 18/12/2026, après une planche de contrôle sur les trois fonds
de la marque : le symbole n'existait qu'en blanc, et sur le fond crème il disparaissait.

Le générateur d'affiches (`brand/templates/post.html`) savait déjà échanger l'encre à la
volée — c'est pourquoi les affiches n'avaient rien montré. Le manque était partout AILLEURS :
le site, l'impression, un document, une maquette, le jour où quelqu'un pose le fichier sur un
fond clair. Un logo invisible la moitié du temps n'est pas un logo.

LA FAMILLE (CLAUDE.md § 3) : deux fichiers qui dessinent la même chose. Ils divergeront si
rien ne les tient ensemble — c'est arrivé aux dates, aux textes d'affiche et à la FAQ du site
en moins d'une semaine. Ce test exige que les DEUX portent exactement les mêmes tracés : seule
la couleur a le droit de changer.
"""
import pathlib
import re

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "brand" / "assets"
CLAIR = ASSETS / "mark.svg"
SOMBRE = ASSETS / "mark-sombre.svg"

# L'encre claire des fonds sombres, et son équivalent pour les fonds clairs.
_ENCRE_CLAIRE, _ENCRE_SOMBRE = "#FFFFFF", "#0B1326"
_ACCENT_CLAIR, _ACCENT_SOMBRE = "#E0A020", "#B57A00"


def _tracés(svg: str) -> list:
    return re.findall(r'\sd="([^"]+)"', svg)


def test_les_deux_variantes_existent():
    assert CLAIR.exists(), "mark.svg : le symbole pour les fonds sombres"
    assert SOMBRE.exists(), "mark-sombre.svg : le symbole pour les fonds clairs"
    assert (ASSETS / "mark.png").exists()
    assert (ASSETS / "mark-sombre.png").exists()


def test_cest_exactement_le_meme_dessin():
    """Le garde-fou qui compte. Si quelqu'un retouche le tracé d'un côté seulement, la marque
    se met à exister en deux formes selon le fond — et personne ne le verra avant impression."""
    a, b = _tracés(CLAIR.read_text(encoding="utf-8")), _tracés(SOMBRE.read_text(encoding="utf-8"))
    assert a and b, "aucun tracé lu"
    assert a == b, "les deux variantes ne dessinent plus la même chose"


def test_seule_lencre_change():
    c = CLAIR.read_text(encoding="utf-8")
    s = SOMBRE.read_text(encoding="utf-8")
    assert _ENCRE_CLAIRE in c and _ENCRE_CLAIRE not in s
    assert _ENCRE_SOMBRE in s and _ENCRE_SOMBRE not in c
    # L'ambre aussi est assombri : sur un fond clair, l'ambre d'origine perd son contraste.
    assert _ACCENT_CLAIR in c and _ACCENT_SOMBRE in s


def test_le_generateur_daffiches_fait_le_meme_choix_dencre():
    """La règle est écrite à deux endroits — ici et dans post.html, qui échange l'encre à la
    volée. Les deux doivent retenir la MÊME paire de couleurs, sinon une affiche crème et une
    carte de visite crème ne portent pas le même logo."""
    gabarit = (ASSETS.parent / "templates" / "post.html").read_text(encoding="utf-8")
    assert _ENCRE_SOMBRE in gabarit, "post.html doit passer à l'encre sombre sur crème"
    assert _ACCENT_SOMBRE in gabarit, "post.html doit assombrir l'accent sur crème"


def test_les_deux_png_ont_le_meme_cadrage():
    """mark-sombre.png avait été exporté à 367 px dans un canevas de 1471 : le symbole n'en
    occupait que le quart haut-gauche, et tout gabarit qui le posait à la hauteur du logo blanc
    affichait un logo quatre fois trop petit (vu le 22/12/2026 sur le visuel des vœux 2027)."""
    from PIL import Image
    cadres = []
    for nom in ("mark.png", "mark-sombre.png"):
        im = Image.open(ASSETS / nom)
        x0, y0, x1, y1 = im.split()[-1].getbbox()
        cadres.append((im.size, (x1 - x0) / im.size[0], (y1 - y0) / im.size[1]))
    (t1, w1, h1), (t2, w2, h2) = cadres
    assert t1 == t2, f"tailles différentes : {t1} et {t2}"
    assert abs(w1 - w2) < .02 and abs(h1 - h2) < .02, f"cadrages différents : {cadres}"
