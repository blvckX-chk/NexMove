"""Le service se surveille lui-même : tâches planifiées, sauvegarde, base, disque.

Une tâche qui ne tourne plus ne fait pas de bruit. Plus de collecte, plus d'offres du jour, plus de
sauvegarde : le bot répond toujours, et rien ne le montre. L'audit du 25/12/2026 a aussi trouvé un
autocontrôle complet (`/api/selfcheck`) que personne n'appelait. La veille tourne donc avec le worker,
sans ligne à ajouter dans le crontab.

Elle ne peut pas dire que le serveur est mort. C'est le travail de la vigie, chez Cloudflare (`vigie/vigie.mjs`), qui
lit `/health` toutes les cinq minutes, et de `scripts/vigie.py`, chez GitHub, quelques fois par jour. Chacune surveille
l'autre : la vigie signe ses passages, et la veille prévient s'ils cessent.
"""
from __future__ import annotations
import functools
import logging
import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

import db

logger = logging.getLogger("forge-nex")


class Tache(NamedTuple):
    nom: str
    heures: int                # au-delà, elle manque à l'appel : son rythme dans `nex-cron.sh`, plus une marge
    essentielle: bool = False  # signalée même si elle n'a jamais tourné


TACHES = {
    "collect": Tache("Collecte des offres", 30, True),
    "notify": Tache("Envoi des offres du jour", 30, True),
    "sauvegarde": Tache("Sauvegarde", 30, True),
    "relances": Tache("Relances", 30),
    "accords": Tache("Demande d'accord aux actualités", 15),
    "nudge": Tache("Rappel aux recruteurs", 30),
    "rappel-testeurs": Tache("Rappel aux testeurs", 5 * 24),
    "banniere": Tache("Recherche de bannières", 5 * 24),
    "rapport": Tache("Rapport de la semaine", 8 * 24),
}

PAUSE_S = 600
_CONFIRME = 2                  # vu à deux passages de suite : un redémarrage n'est pas une panne
_REDIRE_JOURS = 7
_DISQUE_MIN = 2_000_000_000
_TTL = 400 * 86400
_base_en_panne = False


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


# ── Les tâches ──────────────────────────────────────────────────────────────────────────────

def noter(nom: str, ok: bool = True, detail: str = "", **plus) -> None:
    """Une tâche vient de finir. Ne lève jamais : le suivi ne casse pas ce qu'il suit."""
    try:
        avant = db.cache.get(f"_tache:{nom}") or {}
        le = _maintenant().isoformat()
        db.cache.set(f"_tache:{nom}", {**plus, "reussie": le} if ok else
                     {**avant, "echec": le, "detail": detail[:120]}, ttl=_TTL)
    except Exception as e:
        logger.warning(f"[surveillance] suivi de {nom} : {e}")


def suivie(nom: str):
    """Pose le suivi sur une route planifiée. Une réponse `{"ok": False}` compte comme un échec."""
    def _poser(f):
        @functools.wraps(f)
        async def _suivre(*a, **k):
            try:
                res = await f(*a, **k)
            except Exception as e:
                noter(nom, False, type(e).__name__)
                raise
            r = res if isinstance(res, dict) else {}
            noter(nom, bool(r.get("ok", True)), str(r.get("raison") or ""))
            return res
        return _suivre
    return _poser


def etat(nom: str) -> dict:
    return db.cache.get(f"_tache:{nom}") or {}


def soucis_des_taches() -> dict:
    """{clé: phrase} pour chaque tâche en échec ou absente."""
    depuis = db.cache.get("_taches_depuis")
    if not depuis:
        depuis = _maintenant().isoformat()
        db.cache.set("_taches_depuis", depuis, ttl=10 * _TTL)
    out = {}
    for nom, t in TACHES.items():
        e = etat(nom)
        if e.get("echec"):
            out[nom] = f"{t.nom} : le dernier essai a échoué" + (f" ({e['detail']})." if e.get("detail") else ".")
            continue
        ref = e.get("reussie") or (depuis if t.essentielle else "")
        if ref and _maintenant() - datetime.fromisoformat(ref) > timedelta(hours=t.heures):
            jour = datetime.fromisoformat(ref).strftime("%d/%m à %Hh%M")
            out[nom] = f"{t.nom} : " + (f"plus rien depuis le {jour}." if e.get("reussie")
                                        else f"jamais vue depuis le {jour}. Vérifier `crontab -l` sur le serveur.")
        elif e.get("copie") == "echec":
            out["copie"] = "Sauvegarde faite, mais sa copie hors du serveur a échoué."
    return out


def ligne_sauvegarde() -> str:
    e = etat("sauvegarde")
    if not e.get("reussie"):
        return "🗄️ Sauvegarde : aucune vue pour l'instant."
    heures = int((_maintenant() - datetime.fromisoformat(e["reussie"])).total_seconds() // 3600)
    copie = {"ok": "copiée hors du serveur ✅", "echec": "copie hors du serveur en échec ⚠️"}.get(
        e.get("copie"), "⚠️ reste sur le serveur (docs/SAUVEGARDE.md)")
    quand = "il y a moins d'une heure" if heures < 1 else f"il y a {heures} h" if heures < 48 else f"il y a {heures // 24} jours"
    return f"🗄️ Sauvegarde : {quand} · {e.get('octets', 0) / 1e6:.1f} Mo · {copie}"


# ── La vigie ────────────────────────────────────────────────────────────────────────────────

_VIGIE_MIN = 60                # douze passages manqués : ce n'est plus un incident chez Cloudflare


def noter_vigie(signe: str) -> None:
    """La vigie vient de lire `/health`. `signe` vaut « telegram », ou « muette » si elle n'a personne à prévenir."""
    if signe in ("telegram", "muette"):
        noter("vigie", canal=signe)


def _age_vigie() -> float | None:
    vue = etat("vigie").get("reussie")
    return (_maintenant() - datetime.fromisoformat(vue)).total_seconds() / 60 if vue else None


def souci_de_la_vigie() -> dict:
    """Rien tant qu'elle n'est jamais passée : elle commence avec la publication du site."""
    age = _age_vigie()
    return {"vigie": "La vigie de Cloudflare ne passe plus : si le bot tombe, personne ne prévient "
                     "(docs/RUNBOOK.md, « La vigie »)."} if age is not None and age > _VIGIE_MIN else {}


def ligne_vigie() -> str:
    age = _age_vigie()
    if age is None:
        return "🛰️ Vigie extérieure : aucune vue pour l'instant."
    quand = f"il y a {int(age)} min" if age < 120 else f"il y a {int(age // 60)} h"
    return f"🛰️ Vigie extérieure : {quand} · " + (
        "prévient sur Telegram ✅" if etat("vigie").get("canal") == "telegram"
        else "⚠️ ne peut prévenir personne (docs/RUNBOOK.md, « La vigie »)")


# ── Les sources d'offres ────────────────────────────────────────────────────────────────────

_MUETTE_JOURS = 4              # sous ce délai, c'est un site en panne ; au-delà, il a changé ou il nous refuse


def _sources() -> dict:
    return {u: v for lot in (db.cache.get("_sources") or {}).values() for u, v in lot.items()}


def noter_sources(lot: str, lues: dict, un_autre_jour=()) -> None:
    """La lecture d'un lot (le catalogue, les API) vient de finir. `lues` = {source: nombre d'offres rendues}.

    `un_autre_jour` : les sources qu'on ne lit pas aujourd'hui. Leur dernier état reste, sinon une source hebdomadaire ne serait jamais
    dite muette."""
    try:
        tout, le = db.cache.get("_sources") or {}, _maintenant().isoformat()
        avant = tout.get(lot) or {}
        vues = {u: {"n": n, "lue": le, "vue": le if n else avant.get(u, {}).get("vue", ""),
                    "muette": "" if n else avant.get(u, {}).get("muette") or le} for u, n in lues.items()}
        vues |= {u: avant[u] for u in un_autre_jour if u in avant and u not in vues}
        db.cache.set("_sources", {**tout, lot: vues}, ttl=_TTL)
    except Exception as e:
        logger.warning(f"[surveillance] suivi des sources : {e}")


def sources_muettes() -> list:
    """[(source, jours de silence)], la plus ancienne d'abord. Le silence court jusqu'à la dernière lecture : une source hebdomadaire lue
    une seule fois à vide n'est pas muette depuis quatre jours, on ne l'a simplement pas relue."""
    out = [(u, ((datetime.fromisoformat(v["lue"]) if v.get("lue") else _maintenant()) - datetime.fromisoformat(v["muette"])).days)
           for u, v in _sources().items() if v.get("muette")]
    return sorted((x for x in out if x[1] >= _MUETTE_JOURS), key=lambda x: (-x[1], x[0]))


def derniere_collecte() -> str:
    """Quand aucune source n'est muette. « Aucune » se lisait aussi quand rien n'avait jamais été collecté."""
    e, vues = etat("collect"), _sources()
    if not vues:
        return "⚠️ _Aucune collecte vue : la ligne `collect` manque peut-être dans `crontab -l`._"
    quand = datetime.fromisoformat(e["reussie"]).strftime("%d/%m à %Hh%M UTC") if e.get("reussie") else "jamais"
    return f"_Aucune. {sum(1 for v in vues.values() if v['n'])} sources sur {len(vues)} ont donné des offres. Dernière collecte réussie : {quand}._"


def ligne_sources() -> str:
    vues = _sources()
    if not vues:
        return "📡 Sources : aucune collecte vue pour l'instant."
    muettes = sources_muettes()
    return (f"📡 Sources : *{sum(1 for v in vues.values() if v['n'])}* sur {len(vues)} ont donné des offres"
            + (f" · {len(muettes)} muettes depuis {_MUETTE_JOURS} jours ou plus (liste dans le rapport du dimanche)"
               if muettes else ""))


def soucis_des_sources() -> dict:
    """Une source muette est banale. La moitié d'un coup, c'est nous : réseau, pare-feu ou adresse bloquée."""
    vues = _sources()
    ok = sum(1 for v in vues.values() if v["n"])
    return {"sources": f"Collecte des offres : seulement {ok} sources sur {len(vues)} ont répondu. "
                       "Le serveur a-t-il encore accès à Internet ?"} if len(vues) >= 10 and ok < len(vues) / 2 else {}


def disque() -> str:
    libre = shutil.disk_usage(os.path.dirname(os.path.abspath(db.DB_PATH))).free
    return "" if libre >= _DISQUE_MIN else f"Disque presque plein : {libre / 1e9:.1f} Go libres (docs/INSTALLATION.md, §9)."


# ── La veille ───────────────────────────────────────────────────────────────────────────────

def _memoire() -> dict:
    return db.cache.get("_soucis") or {}


def en_cours() -> list:
    """Les soucis confirmés, en clair, pour l'administrateur."""
    return [v["texte"] for v in (_memoire().get("liste") or {}).values() if v["fois"] >= _CONFIRME]


def etat_public() -> str:
    """Pour `/health`, que tout le monde peut lire : « ok », « degrade » ou « panne », sans détail."""
    try:
        m = _memoire()
        if _base_en_panne:
            return "panne"
        # Une veille muette depuis une heure est elle-même un souci : plus personne ne regarde.
        muette = m and _maintenant() - datetime.fromisoformat(m["le"]) > timedelta(hours=1)
        return "degrade" if muette or en_cours() else "ok"
    except sqlite3.Error:
        return "panne"


async def passe(verifier, prevenir) -> None:
    """Un passage. `verifier()` rend {clé: phrase} ; `prevenir(texte)` dit si l'administrateur l'a reçu.

    Chaque souci s'annonce une fois, puis une fois par semaine s'il dure. Son retour est annoncé aussi.
    Un seul worker fait le passage ; les deux s'aperçoivent d'une base qui ne s'écrit plus."""
    global _base_en_panne
    try:
        a_moi = db.cache.prendre("_veille_service", ttl=PAUSE_S - 60)
    except sqlite3.Error as e:
        if not _base_en_panne:
            _base_en_panne = True
            await prevenir(f"🚨 *La base ne s'écrit plus* : {e}\nLe bot ne retient plus rien. "
                           "Disque plein, ou fichier abîmé : docs/RUNBOOK.md, §4.")
        return
    if _base_en_panne:
        _base_en_panne = False
        await prevenir("✅ *La base s'écrit de nouveau.*")
    if not a_moi:
        return
    avant, maintenant = _memoire().get("liste") or {}, _maintenant()
    liste = {cle: {"dit": "", **avant.get(cle, {}), "texte": texte, "fois": avant.get(cle, {}).get("fois", 0) + 1}
             for cle, texte in (await verifier()).items()}
    a_dire = [v for v in liste.values() if v["fois"] >= _CONFIRME and (
        not v["dit"] or maintenant - datetime.fromisoformat(v["dit"]) > timedelta(days=_REDIRE_JOURS))]
    if a_dire and await prevenir("🚨 *NexMove · à regarder*\n" + "\n".join(f"• {v['texte']}" for v in a_dire)
                                 + "\n\n_Le retour à la normale sera signalé._"):
        for v in a_dire:
            v["dit"] = maintenant.isoformat()
    regles = [v["texte"] for cle, v in avant.items() if v["dit"] and cle not in liste]
    if regles:
        await prevenir("✅ *Réglé*\n" + "\n".join(f"• {t}" for t in regles))
    db.cache.set("_soucis", {"le": maintenant.isoformat(), "liste": liste}, ttl=30 * 86400)
