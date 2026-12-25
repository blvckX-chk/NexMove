"""Les vœux que le bot envoie, et ceux qu'il reçoit.

Module PUR : il dit quelle fête tombe aujourd'hui, ce qu'on écrit, et reconnaît un vœu reçu.
main.py demande l'accord de l'administrateur, puis envoie.

Le même message pour tout le monde, jamais selon la religion. La deviner, c'est traiter une donnée
sensible, ce que l'article 394 du Code du numérique béninois interdit sans accord explicite ; et
une erreur blesse. Le texte d'une fête religieuse s'adresse donc à « celles et ceux qui la fêtent ».

Ajouter une fête : une entrée dans `FETES`. Celles qui dépendent de la lune n'y sont pas : leur date
change chaque année et doit être confirmée.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

COTONOU = timezone(timedelta(hours=1))      # UTC+1 toute l'année, sans heure d'été
# Le bot propose l'envoi de lui-même entre ces heures-là. Un vœu ne réveille personne.
HEURES_DE_PROPOSITION = range(7, 21)

_FIN = "\n\n_Pour ne plus recevoir ce genre de message\u00a0: /stop_"


@dataclass(frozen=True)
class Voeu:
    id: str            # « noel-2026 » : ce qui empêche d'écrire deux fois à la même personne
    nom: str
    jour: date
    texte: str


FETES = (
    ("noel", "Noël", 12, 25,
     "🎄 *Joyeux Noël* à celles et ceux qui le fêtent\u00a0!\n\n"
     "Si vous cherchez un emploi, si vous préparez un dossier ou si vous attendez une réponse, "
     "posez tout ça aujourd'hui.\n\n"
     "Je vous souhaite une belle journée avec les vôtres, de bons plats et un vrai moment de repos."),
    ("nouvel-an", "Nouvel An", 1, 1,
     "✨ *Bonne et heureuse année {annee}\u00a0!*\n\n"
     "Je vous souhaite la santé d'abord, puis des portes qui s'ouvrent\u00a0: le poste que vous visez, "
     "la formation que vous attendez, la réponse que vous espérez.\n\n"
     "En janvier, écrivez-moi quand vous voulez\u00a0: je vous aide à vous préparer tôt plutôt qu'à la "
     "dernière minute.\n\n"
     "Bonne année à vous et à votre famille."),
)


def _pour(fete: tuple, annee: int) -> Voeu:
    cle, nom, mois, jour, texte = fete
    return Voeu(f"{cle}-{annee}", nom, date(annee, mois, jour), texte.format(annee=annee) + _FIN)


def prochain(maintenant: datetime) -> Voeu:
    """La fête d'aujourd'hui, sinon la suivante. À l'heure de Cotonou : à minuit et demi, il est
    encore la veille en UTC."""
    ici = maintenant.astimezone(COTONOU).date()
    return min((v for f in FETES for v in (_pour(f, ici.year), _pour(f, ici.year + 1)) if v.jour >= ici),
               key=lambda v: v.jour)


def du_jour(maintenant: datetime) -> Optional[Voeu]:
    v = prochain(maintenant)
    return v if v.jour == maintenant.astimezone(COTONOU).date() else None


def bonne_heure(maintenant: datetime) -> bool:
    return maintenant.astimezone(COTONOU).hour in HEURES_DE_PROPOSITION


# ── Les vœux qu'on nous adresse ──
# Sans ceci, « Joyeux Noël à toi aussi » recevait « Bonne question ! », et « Bonne année, tu as des
# bourses au Canada ? » lançait une recherche sur le mot « année » (relevé le 25/12/2026).
_QUELLE = (r"(?:f[eê]tes?|no[eë]l|ann[eé]e|r[eé]veillon|p[aâ]ques|ramadan|tabaski|korit[eé]|a[iï]d)\b"
           r"(?:\s+(?:de|du|d[’'])\s*(?:la\s+)?(?:fin\s+d[’']ann[eé]e|no[eë]l|nouvel\s+an|p[aâ]ques|tabaski|korit[eé]|ramadan))?"
           r"(?:\s+20\d\d)?")
_VOEU = (r"(?:tr[eè]s\s+)?(?:jo\w{0,2}yeu\w{0,2}|heureu(?:x|se)s?|bon(?:ne)?s?)"
         r"(?:\s+(?:et|,)\s+(?:tr[eè]s\s+)?(?:heureu(?:x|se)s?|joyeu(?:x|se)s?|sainte?))?\s+" + _QUELLE +
         r"|bonne\s+fin\s+d[’']ann[eé]e|meilleurs?\s+v(?:œ|oe)ux|happy\s+(?:new\s+year|holidays)"
         r"|merry\s+(?:christmas|x-?mas)|(?:a[iï]d|eid)\s+mou?barak\w*")
# Ce qui rend un vœu ou en remercie.
_RETOUR = (r"merci|thanks?|thank\s+you|you\s+too|amen|amin\w?|pareillement|[eé]galement|aussi|de\s+m[eê]me|"
           r"pour\s+(?:le|la|les|tes|vos|ton|votre|ces?)\s+(?:v(?:œ|oe)ux|messages?|mots?|souhaits?|attention)|"
           r"(?:que\s+)?dieu\s+(?:te|vous|nous)\s+\w+")
# Ce qui l'accompagne sans rien demander.
_AUTOUR = (r"[aà]\s+(?:toi|vous|tous|toutes|toute\s+(?:la\s+famille|l[’'][eé]quipe|votre\s+famille|ta\s+famille))|"
           r"(?:[aà]|pour)\s+(?:ta|votre|la)\s+famille|aux\s+(?:tiens|v[oô]tres)|et|ok|oh|oui|beaucoup|bien|"
           r"infiniment|vraiment|tr[eè]s|bonjour|bonsoir|salut|coucou|hello|cc|nexmove|20\d\d|"
           r"(?:beaucoup\s+de\s+|plein\s+de\s+|bonne\s+|longue\s+)?(?:sant[eé]|paix|prosp[eé]rit[eé]|bonheur|succ[eè]s|"
           r"r[eé]ussite|joie|vie|long[eé]vit[eé])|(?:to|and)\s+you(?:r\s+family)?(?:\s+too)?")
_MORCEAU = re.compile(rf"(?P<voeu>{_VOEU})\b|(?P<retour>{_RETOUR})\b|(?:{_AUTOUR})\b|(?P<coupe>[^\w\s'’])|[\s'’]+", re.I)
_DEMANDE = re.compile(r"(?:je|j[’']|tu|vous|on|est|peux|pouvez|as|avez|comment|quels?|quelles?|y\s+a|il|s[’']il|svp|aide)\b", re.I)


def _lire(texte: str) -> tuple[int, int, bool, bool]:
    """Avance tant que ce n'est que politesse. Rend : où elle s'arrête, où finit le dernier vœu,
    si quelqu'un nous répond, et si une ponctuation (ou un émoji) sépare la suite."""
    ou, fin_voeu, retour, coupe = 0, 0, False, False
    while ou < len(texte) and (m := _MORCEAU.match(texte, ou)):
        if m["voeu"]:
            fin_voeu = m.end()
        retour = retour or bool(m["retour"])
        coupe = bool(m["coupe"]) or (coupe and m[0].isspace())
        ou = m.end()
    return ou, fin_voeu, retour, coupe


def est_un_voeu(texte: str) -> bool:
    """« Joyeux Noël à vous aussi 🎄 » : un vœu, et rien d'autre."""
    ou, fin_voeu, _, _ = _lire(texte)
    return bool(fin_voeu) and ou == len(texte)


def est_un_retour(texte: str) -> bool:
    """« Merci, à vous aussi », « Amen » : n'a ce sens que juste après un vœu qu'on a envoyé."""
    ou, _, retour, _ = _lire(texte)
    return retour and ou == len(texte)


def sans_voeu(texte: str) -> str:
    """« Bonne année, tu as des bourses au Canada ? » → la question seule. Dans le doute, rien
    n'est retiré : « bonne année pour partir ? » n'est pas un vœu."""
    ou, fin_voeu, _, coupe = _lire(texte)
    if not fin_voeu or ou == len(texte):
        return texte
    if coupe:
        return texte[ou:]
    reste = texte[fin_voeu:]
    propre = re.sub(r"^[\W_]+", "", reste)
    return propre if propre and (reste.lstrip() != propre or _DEMANDE.match(propre)) else texte


def reponse(texte: str) -> str:
    quoi = "année" if re.search(r"ann[eé]e|new\s+year|nouvel\s+an", texte, re.I) else "fête"
    return f"Merci beaucoup 🙏 Très belle {quoi}\u00a0! Je reste là pour la suite."
