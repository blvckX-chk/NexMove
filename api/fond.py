"""Tâches de fond : gardées, journalisées, attendues à l'arrêt.

`asyncio.create_task` ne garde qu'une référence FAIBLE : une tâche que personne ne retient peut
être ramassée en plein travail, sans erreur ni trace. Et à l'arrêt du serveur, tout ce qui tourne
est coupé net. Les trois webhooks lançaient ainsi le traitement de chaque message.

Tout ce qui part en arrière-plan passe par `lancer`.
"""
from __future__ import annotations
import asyncio
import logging
import time

logger = logging.getLogger("forge-nex")

_TACHES: set = set()
_VEILLES: set = set()       # celles qui ne finissent jamais d'elles-mêmes


def lancer(coro, nom: str = "", veille: bool = False) -> asyncio.Task:
    """Lance `coro` en arrière-plan et la retient jusqu'à sa fin. Une exception est journalisée.

    `veille` : boucle sans fin. À l'arrêt on la coupe d'abord, au lieu de l'attendre pour rien."""
    tache = asyncio.get_running_loop().create_task(coro, name=nom or None)
    (_VEILLES if veille else _TACHES).add(tache)
    tache.add_done_callback(_finie)
    return tache


def _finie(tache: asyncio.Task) -> None:
    _TACHES.discard(tache)
    _VEILLES.discard(tache)
    if not tache.cancelled() and tache.exception():
        logger.error(f"[fond] {tache.get_name()}: {tache.exception()!r}")


async def terminer(delai: float) -> int:
    """À l'arrêt : laisse `delai` secondes aux tâches en cours, puis annule ce qui reste.

    L'annulation est attendue, pour que chaque tâche rende ce qu'elle tient (le verrou de la
    personne, sinon le serveur suivant l'attendrait). Rend le nombre de tâches interrompues.
    """
    boucle = asyncio.get_running_loop()
    for t in [v for v in _VEILLES if v.get_loop() is boucle]:
        t.cancel()
    ici = [t for t in _TACHES if t.get_loop() is boucle and t is not asyncio.current_task()]
    if not ici:
        return 0
    debut = time.monotonic()
    _, restent = await asyncio.wait(ici, timeout=delai)
    for t in restent:
        t.cancel()
    if restent:
        await asyncio.gather(*restent, return_exceptions=True)
        logger.warning(f"[fond] {len(restent)} tâche(s) interrompue(s) après {time.monotonic() - debut:.0f} s")
    return len(restent)
