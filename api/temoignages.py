"""Publier le retour de quelqu'un, avec son accord et pas autrement (v4.99.3).

Module PUR : `main.py` pose la question et range la réponse, `db.Temoignages` la garde, le site l'affiche.

LES RÈGLES :
- la personne voit, avant de répondre, le texte exact et le nom qui paraîtront. L'accord vaut pour ce texte-là, donc personne ne le retouche ;
- « oui » tout court ne suffit pas : avec son prénom et sans son nom sont deux accords différents ;
- on ne le demande ni aux élèves ni aux mineurs, et pas deux fois en six mois quand l'avis n'était pas destiné à nous ;
- elle retire son avis quand elle veut, d'un mot, sans demander à personne. `/supprimer` le retire aussi ;
- rien ne paraît sans la relecture du Propriétaire. Il peut ne pas publier, jamais corriger ;
- un numéro, un e-mail ou un lien dans l'avis, et on ne propose pas de le publier.
"""
from __future__ import annotations

import re
import unicodedata

TEXTE = "2026-12-28"                 # change quand le SENS de la question change : la preuve dit à quel texte elle a répondu
PAGE = "https://nexmove.blvckunlimited.space/#temoignages"
FIL = "🌟 (J'ai demandé à la personne si je peux publier son avis sur notre site.)"
SIX_MOIS = 183
_MIN, _MAX = 20, 400

_PRIVE = re.compile(r"\S+@\S+\.\w|https?://|www\.|(?:\+|\b00)?\d(?:[ .-]?\d){7,}")


def publiable(texte: str) -> bool:
    t = re.sub(r"\s+", " ", str(texte or "")).strip()
    return _MIN <= len(t) <= _MAX and not _PRIVE.search(t)


def question(texte: str, prenom: str) -> str:
    noms = f"signé *{prenom}*, ou sans ton nom" if prenom else "sans ton nom"
    return (f"🌟 *Est-ce que je peux publier ton avis sur notre site ?* Il aiderait d'autres personnes à se décider.\n\n«\u00a0{texte}\u00a0»\n\n"
            f"Il paraîtrait mot pour mot, {noms}. Rien d'autre sur toi, et rien ne change si tu refuses.\n"
            "C'est réservé aux 18 ans et plus. Pour le retirer un jour : */avis retirer*.")


def boutons(prenom: str) -> list:
    return ([("✅ Avec mon prénom", "tem:nom")] if prenom else []) + [("✅ Sans mon nom", "tem:anonyme"), ("❌ Non merci", "tem:non")]


_MIEUX = "Et s'il y a une chose à rendre meilleure, laquelle ?"
OUI = "🙏 *Merci beaucoup.* Nous le relisons, puis il paraît ici :\n" + PAGE + "\n\nPour le retirer, à tout moment : */avis retirer*.\n\n" + _MIEUX
NON = "👍 *C'est noté, il reste entre nous.* Merci pour ton avis, il nous sert quand même.\n\n" + _MIEUX
LEQUEL = "Avec ton prénom, ou sans ton nom ?"
PERDU = "Je n'ai plus cet avis sous la main. Tu peux le réécrire : */avis ton message*."
RETIRE = "✅ *C'est fait.* Ton avis n'est plus sur notre site. La page peut mettre un quart d'heure à se mettre à jour."
AUCUN = "Tu n'as aucun avis publié sur notre site."


def _plie(t: str) -> str:
    t = unicodedata.normalize("NFD", str(t or "").lower().replace("’", "'"))
    return re.sub(r"[^a-z' ]+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


def choix_ecrit(t: str) -> str:
    """La réponse tapée au lieu d'être touchée : « nom », « anonyme », « non », « lequel » (un oui qui ne dit pas comment), ou ""."""
    p = re.sub(r"\s+", " ", _plie(t))
    if len(p) > 60:
        return ""
    if re.search(r"\bsans (?:mon |le )?(?:nom|prenom)\b|\banonym\w*\b", p):
        return "anonyme"
    if re.search(r"\bavec (?:mon |le )?(?:nom|prenom)\b|\bmon prenom\b", p):
        return "nom"
    if re.fullmatch(r"(?:non|nn|non merci|pas d'accord|je refuse|je ne veux pas|je prefere pas|jamais)(?: merci)?", p):
        return "non"
    return "lequel" if re.fullmatch(r"(?:oui|ok|okay|d'accord|dac|vas y|bien sur|oui bien sur|oui d'accord|pas de probleme|je suis d'accord|oui oui)(?: merci)?", p) else ""
