"""La couleur dans les titres d'affiches : une règle, pas une impression.

Relevé par le Propriétaire le 14/12/2026, en regardant les treize affiches côte à côte.
L'affiche 09 disait « Dis-le *dans* le bot. » — la couleur était posée sur **dans**, une
préposition, c'est-à-dire le mot le plus vide de la phrase. L'œil va à la couleur ; il allait
donc sur un mot qui ne dit rien.

LA RÈGLE, telle que le Propriétaire l'a formulée puis illustrée sur huit affiches :

    La couleur tombe sur CE QUI PORTE LE MESSAGE — le nom dont on parle, et le verbe qui dit
    ce qui se passe. Jamais sur un mot-outil (article, préposition, conjonction, auxiliaire
    de négation isolé), jamais sur un fragment de mot.

Ses exemples, qui sont la référence :
    05  « Un *visa* ne *s'achète pas*. »        nom + verbe
    06  « *Teste-le* en *3 étapes*. »           verbe + chiffre qui porte la promesse
    07  « Ton *scan* fait *12 Mo* … à *2*. »    le contraste EST le message
    08  « Ce qu'il ne *fera pas*. »             le verbe nié en entier, « ne » reste noir
    09  « *Dis-le* dans le *bot*. »             verbe + nom ; « dans » redevient noir
    10  « Pas de *CV* ? *Il en fait un.* »      nom + la réponse entière
    12  « Les *recrutements* de *l'État*. »     nom + nom ; « de » reste noir
    13  « Un *métier*, ça *s'apprend*. »        nom + verbe

Ce test ne juge pas le goût. Il interdit UNE chose, celle qui s'était produite : qu'un groupe
coloré ne contienne QUE des mots-outils.
"""
import json
import pathlib
import re

RACINE = pathlib.Path(__file__).resolve().parent.parent
TEXTES = RACINE / "brand" / "tools" / "textes.json"
RENDER = RACINE / "brand" / "tools" / "render.sh"

# Mots qui ne portent jamais le message à eux seuls : ils relient, ils ne disent pas.
_MOTS_OUTILS = {
    "le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "au", "aux",
    "ce", "cet", "cette", "ces", "son", "sa", "ses", "ton", "ta", "tes", "mon", "ma", "mes",
    "dans", "sur", "sous", "en", "à", "a", "par", "pour", "avec", "sans", "chez", "vers",
    "et", "ou", "mais", "donc", "or", "ni", "car", "que", "qui", "quoi", "dont", "où",
    "ne", "n", "y", "se", "s", "je", "tu", "il", "elle", "on", "nous", "vous", "ils",
    "est", "sont", "été", "plus", "très", "tout", "toute",
}


def _groupes_colores(titre: str) -> list:
    """Les morceaux entre astérisques, dans l'ordre."""
    return re.findall(r"\*([^*]+)\*", titre)


def _mots(groupe: str) -> list:
    return [m for m in re.split(r"[^0-9A-Za-zÀ-ÿ']+", groupe.lower().replace("'", " ")) if m]


def test_aucun_groupe_colore_nest_fait_que_de_mots_outils():
    """Le défaut constaté : « Dis-le *dans* le bot. » L'œil allait sur une préposition."""
    textes = json.loads(TEXTES.read_text(encoding="utf-8"))
    fautifs = []
    for num, aff in sorted(textes.items()):
        for groupe in _groupes_colores(aff["t"]):
            mots = _mots(groupe)
            if mots and all(m in _MOTS_OUTILS for m in mots):
                fautifs.append((num, groupe))
    assert not fautifs, fautifs


def test_chaque_affiche_a_au_moins_un_mot_en_couleur():
    """Un titre entièrement noir n'a pas de point d'entrée : l'œil ne sait pas où se poser."""
    textes = json.loads(TEXTES.read_text(encoding="utf-8"))
    sans = [n for n, a in textes.items() if not _groupes_colores(a["t"])]
    assert not sans, sans


def test_la_couleur_ne_coupe_pas_un_mot_en_deux():
    """« s'achète *pas.* » colorait le point et pas le verbe ; « fera *pas* » coupait la
    négation. Une marque doit commencer et finir sur une frontière de mot."""
    textes = json.loads(TEXTES.read_text(encoding="utf-8"))
    mauvais = []
    for num, aff in sorted(textes.items()):
        for m in re.finditer(r"\*([^*]+)\*", aff["t"]):
            avant = aff["t"][:m.start()][-1:]
            apres = aff["t"][m.end():][:1]
            if avant.isalnum() or apres.isalnum():
                mauvais.append((num, m.group(1)))
    assert not mauvais, mauvais


def test_le_rendu_et_le_verificateur_lisent_le_meme_fichier():
    """Le garde-fou qui compte. Les textes étaient écrits DEUX FOIS : en dur dans render.sh,
    et dans textes.json que lit verifie.js. Le jour où ils divergent, le vérificateur passe
    au vert sur une affiche que personne ne publie. C'est le même défaut que la lecture des
    dates, corrigé le même jour pour la même raison."""
    s = RENDER.read_text(encoding="utf-8")
    assert "tools/textes.json" in s, "render.sh doit lire les textes dans textes.json"
    assert not re.search(r'^\s*T\d{1,2}="', s, re.M), "plus aucun titre écrit en dur ici"
    assert not re.search(r'^\s*B\d{1,2}="', s, re.M), "plus aucun corps écrit en dur ici"
