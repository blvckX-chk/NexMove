"""Les images de NexMove : celle du statut WhatsApp, 1080 × 1920 (v4.99.14), et l'aperçu qu'un lien montre avant qu'on l'ouvre, 1200 × 630 (v4.99.19).

Module PUR : `reseaux.programme` et `offres_publiques.vignette` disent quoi écrire, ici on dessine. Pillow et trois polices libres (`polices/`, licence OFL) suffisent : un
navigateur sans écran prendrait à lui seul la moitié des 2 Go du serveur.

Le haut et le bas restent vides : WhatsApp y pose le nom du compte et la zone de réponse.
"""
from __future__ import annotations

import io
import pathlib
import re

from PIL import Image, ImageDraw, ImageFont

L, H, BORD, HAUT, BAS = 1080, 1920, 84, 250, 1640
NUIT, CREME, GRIS, OR, BLEU, CLAIR, TERRE = "#0B1326", "#F4F1EA", "#A9B4CE", "#E0A020", "#1B52B0", "#5B86E5", "#C2410C"
_POLICES = pathlib.Path(__file__).resolve().parent / "polices"
_COULEURS = {"Bourse": OR, "Formation": TERRE, "Subvention": TERRE, "Concours": OR, "Stage": CLAIR}


def _police(nom: str, taille: int):
    return ImageFont.truetype(str(_POLICES / f"{nom}.ttf"), taille)


def _losange(d, x, y, r, **k):
    d.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], **k)


def _sans_signe(t: str) -> str:
    """Nos polices n'ont pas les émojis : ils sortiraient en carrés vides."""
    return re.sub(r"\s+", " ", "".join(c for c in t if ord(c) < 0x2190 or c == "→")).strip()


def _lignes(d, mots: list, police, large: int) -> list:
    """[[(mot, couleur)]] : coupe entre les mots. Un mot plus large que la ligne est coupé dedans, jamais hors de l'image."""
    out, ligne = [], []
    for mot, c in mots:
        while d.textlength(mot, police) > large:
            n = next(i for i in range(len(mot) - 1, 0, -1) if d.textlength(mot[:i], police) <= large)
            out += ([ligne] if ligne else []) + [[(mot[:n], c)]]
            mot, ligne = mot[n:], []
        if ligne and d.textlength(" ".join(m for m, _ in [*ligne, (mot, c)]), police) > large:
            out.append(ligne)
            ligne = []
        ligne.append((mot, c))
    return out + ([ligne] if ligne else [])


def _mots(texte: str, base: str, fort: str = OR) -> list:
    """« *Bourses* et formations » : ce qui est entre astérisques prend la couleur."""
    return [(m, fort if i % 2 else base) for i, part in enumerate(_sans_signe(texte).split("*")) for m in part.split()]


def _ecrire(d, x: int, y: int, lignes: list, police, pas: int) -> int:
    for ligne in lignes:
        cx = x
        for mot, c in ligne:
            d.text((cx, y), mot, font=police, fill=c)
            cx += d.textlength(mot + " ", police)
        y += pas
    return y


def _decor(d, large: int, haut: int, y: int) -> None:
    """Les losanges du fond, et à la hauteur `y` la bande tissée du site."""
    for yy in range(-60, haut + 60, 108):
        for x in range(0, large + 108, 108):
            _losange(d, x, yy, 48, outline="#141F3A", width=2)
            _losange(d, x, yy, 24, outline="#1A2442", width=2)
    d.rectangle((0, y, large, y + 56), fill=NUIT)
    for yy in (y, y + 52):
        d.rectangle((0, yy, large, yy + 4), fill=BLEU)
    for x in range(0, large + 90, 90):
        for a, b in ((y + 10, y + 28), (y + 46, y + 28)):
            d.polygon([(x - 22, a), (x + 22, a), (x, b)], fill=OR)
        _losange(d, x + 45, y + 28, 17, fill=CLAIR)
        _losange(d, x + 45, y + 28, 8, fill=NUIT)


_SIGLE = (("#FFFFFF", (446, 65, 33, 474, 32, 1325, 248, 1325, 248, 570, 451, 371, 943, 864, 946, 1170, 938, 1173, 455, 697, 453, 997, 786, 1330, 1155, 1329, 1159, 765)),
          (OR, (953, 36, 955, 196, 1163, 205, 951, 427, 955, 445, 1051, 539, 1068, 536, 1270, 343, 1282, 485, 1437, 484, 1433, 32)))
APERCU = (1200, 630)


def _sigle(im, x: int, y: int, haut: int) -> None:
    """Le logo, dessiné trois fois trop grand puis réduit : Pillow ne lisse pas les bords d'un polygone."""
    k = 3 * haut / 1362
    grand = Image.new("RGBA", (round(1471 * k), 3 * haut))
    for couleur, p in _SIGLE:
        ImageDraw.Draw(grand).polygon([v * k for v in p], fill=couleur)
    petit = grand.resize((grand.width // 3, haut), Image.LANCZOS)
    im.paste(petit, (x, y), petit)


def apercu(titre: str, sous: str = "", puce: str = "") -> bytes:
    """L'image qu'un lien montre sur WhatsApp, Facebook, LinkedIn ou Telegram. Un JPEG : au-delà de 300 Ko environ, WhatsApp renonce à la montrer."""
    large, haut = APERCU
    im = Image.new("RGB", APERCU, NUIT)
    d = ImageDraw.Draw(im)
    _decor(d, large, haut, haut - 56)
    x, place = 72, large - 144
    _sigle(im, x, 48, 62)
    marque = _police("texte-gras", 42)
    d.text((x + 82, 80), "Nex", font=marque, fill=CREME, anchor="lm")
    d.text((x + 82 + d.textlength("Nex", marque), 80), "Move", font=marque, fill=CLAIR, anchor="lm")
    if puce:
        p = _police("texte-gras", 32)
        puce = _sans_signe(puce)
        d.rounded_rectangle((large - x - 48 - d.textlength(puce, p), 50, large - x, 110), 30, fill=OR)
        d.text((large - x - 24, 80), puce, font=p, fill=NUIT, anchor="rm")
    fin = _police("texte", 34)
    bas = _lignes(d, _mots(sous, GRIS), fin, place)[:3]
    for taille in range(116, 55, -6):                      # le plus grand titre qui laisse sa place au reste
        gros = _police("titre", taille)
        lignes, pas = _lignes(d, _mots(titre, CREME), gros, place), round(taille * 1.04)
        if len(lignes) <= 3 and 150 + len(lignes) * pas + 24 + len(bas) * 46 <= haut - 80:
            break
    libre = haut - 80 - 150 - len(lignes[:3]) * pas - 24 - len(bas) * 46
    y = _ecrire(d, x, 150 + max(0, libre // 2), lignes[:3], gros, pas)
    _ecrire(d, x, y + 24, bas, fin, 46)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return out.getvalue()


def dessiner(image: dict) -> bytes:
    """`image` : {titre, lignes: [(titre, détails, genre)]} ou {titre, texte} ou {titre, choix}, avec une rubrique ou non. Rend un PNG."""
    im = Image.new("RGB", (L, H), NUIT)
    d = ImageDraw.Draw(im)
    _decor(d, L, H, BAS + 90)
    d.text((BORD, HAUT - 74), "Nex", font=_police("texte-gras", 46), fill=CREME)
    d.text((BORD + d.textlength("Nex", _police("texte-gras", 46)), HAUT - 74), "Move", font=_police("texte-gras", 46), fill=CLAIR)
    large = L - 2 * BORD
    taille = 124 if image.get("lignes") else 156           # les offres ont besoin de la place
    while True:                                            # le titre tient en trois lignes au plus
        p = _police("titre", taille)
        titre = _lignes(d, _mots(image["titre"], CREME), p, large)
        if len(titre) <= 3 or taille <= 80:
            break
        taille -= 8
    pas, y = round(taille * 1.04), HAUT + 30
    if image.get("rubrique"):                              # l'abonné reconnaît le rendez-vous avant même de lire
        r = _police("texte-gras", 40)
        d.rounded_rectangle((BORD, y + 10, BORD + 56 + d.textlength(image["rubrique"], r), y + 82), 36, fill=OR)
        d.text((BORD + 28, y + 46), image["rubrique"], font=r, fill=NUIT, anchor="lm")
        y += 118
    if image.get("texte"):
        for t in range(66, 39, -3):
            q = _police("texte", t)
            corps = _lignes(d, _mots(image["texte"], CREME), q, large)
            haut = len(titre[:3]) * pas + 116 + len(corps) * round(t * 1.42)
            if y + haut <= BAS - 40:
                break
        y += max(0, (BAS - y - haut) // 3)                 # un texte court ne reste pas collé en haut d'une image vide
    y = _ecrire(d, BORD, y, titre[:3], p, pas) + 48
    if image.get("texte"):
        d.rectangle((BORD, y, BORD + 120, y + 8), fill=OR)
        _ecrire(d, BORD, y + 56, corps, q, round(t * 1.42))
    elif image.get("choix"):
        p = _police("texte-gras", 54)
        for c in image["choix"]:
            d.rounded_rectangle((BORD, y, L - BORD, y + 148), 28, fill="#16213F", outline=BLEU, width=3)
            _losange(d, BORD + 64, y + 74, 20, outline=OR, width=5)
            d.text((BORD + 116, y + 74), _sans_signe(c), font=p, fill=CREME, anchor="lm")
            y += 176
    else:
        fort, fin = _police("texte-gras", 43), _police("texte", 34)
        blocs = [(_lignes(d, _mots(t, CREME), fort, large - 130)[:3], _lignes(d, _mots(q, GRIS), fin, large - 130)[:2], g) for t, q, g in image["lignes"]]
        for t, q, g in blocs:
            haut = 52 + 53 * len(t) + 44 * len(q)
            if y + haut > BAS + 60:                        # une offre entière ou rien : pas de carte coupée
                break
            d.rounded_rectangle((BORD, y, L - BORD, y + haut), 26, fill="#16213F")
            _losange(d, BORD + 50, y + 56, 19, fill=_COULEURS.get(g, BLEU), outline=OR, width=3)
            _ecrire(d, BORD + 94, _ecrire(d, BORD + 94, y + 22, t, fort, 53) + 4, q, fin, 44)
            y += haut + 20
    d.text((BORD, BAS + 186), "nexmove.blvckunlimited.space", font=_police("texte-gras", 40), fill=OR)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()
