"""Un service extérieur nous refuse l'accès : l'administrateur l'apprend, une fois, puis au retour.

Un refus ne fait pas de bruit. La source rend une liste vide, le canal n'envoie plus rien, et le
bot continue de répondre comme si tout allait bien. ReliefWeb est resté fermé du 20 au 24/12/2026
à cause d'une mauvaise valeur dans le `.env` ; seule une sonde lancée à la main l'a montré.

Les fournisseurs d'IA ont leur propre suivi dans `llm.py`, lié à la mise en pause de la cascade.
"""
from __future__ import annotations
import logging
import time

import db
import fond

logger = logging.getLogger("forge-nex")

# 432 et 433 : Tavily, limite de l'offre ou plafond de dépense atteint.
REFUS = {401: "clé refusée (révoquée, expirée ou mal copiée)", 402: "crédits épuisés",
         403: "accès refusé", 432: "limite de l'offre atteinte", 433: "plafond de dépense atteint",
         131042: "problème de moyen de paiement chez Meta"}

_PREFIXE = "_acces_refuse:"
_EPISODE_S = 7 * 86400          # au bout d'une semaine, une panne toujours là se redit
_VERIF_OK_S = 60.0              # un service qui marche n'interroge pas la base à chaque appel
_DERNIERE_VERIF: dict = {}
_PREVENIR = None


def brancher(prevenir) -> None:
    """`prevenir(texte)` est posé par `main.py` : ce module ne connaît ni Telegram ni l'admin."""
    global _PREVENIR
    _PREVENIR = prevenir


def dire(texte: str) -> None:
    """Prévient l'administrateur, depuis un module qui ne connaît pas Telegram."""
    if not _PREVENIR:
        return
    try:
        fond.lancer(_PREVENIR(texte), "alerte-acces")
    except RuntimeError:
        logger.error(f"[acces] pas de boucle pour alerter : {texte}")


def noter(service: str, code: int, consequence: str = "") -> None:
    """À appeler après chaque réponse de `service`. Ne lève jamais : un suivi ne casse pas un envoi."""
    try:
        if code in REFUS:
            _DERNIERE_VERIF.pop(service, None)
            if db.cache.prendre(_PREFIXE + service, ttl=_EPISODE_S):
                logger.error(f"[acces] {service} refuse l'accès : HTTP {code}")
                dire(f"🔑 *{service} nous refuse l'accès*\n{'HTTP' if code < 600 else 'Code'} {code} : {REFUS[code]}."
                      + (f"\n\n{consequence}" if consequence else "")
                      + "\n\n_Une seule alerte par panne. Le retour sera signalé._")
        elif code == 200 and time.monotonic() - _DERNIERE_VERIF.get(service, -_VERIF_OK_S) >= _VERIF_OK_S:
            _DERNIERE_VERIF[service] = time.monotonic()
            if db.cache.rendre(_PREFIXE + service):
                dire(f"✅ *{service} répond de nouveau.*")
    except Exception as e:
        logger.warning(f"[acces] suivi de {service} : {e}")


def en_panne(service: str) -> bool:
    return bool(db.cache.get(_PREFIXE + service))


def en_cours() -> list:
    """Les services qui refusent en ce moment, pour la surveillance."""
    return [c[len(_PREFIXE):] for c in db.cache.cles(_PREFIXE)]
