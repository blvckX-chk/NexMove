"""Prévenir sur WhatsApp la personne qui n'a plus écrit depuis trois jours que des offres l'attendent.

Passé 24 h sans message d'elle, Meta n'accepte qu'un modèle approuvé d'avance, et le facture (0,0225 $ au Bénin, 25/12/2026). Le texte est
donc écrit chez Meta, pas ici : docs/GUIDE-WHATSAPP.md le donne mot pour mot. Il ne contient pas les offres, seulement leur nombre : le
bouton rouvre la conversation, et `_au_retour` les remet. Telegram n'a pas cette limite et les reçoit chaque matin.

Sans `WHATSAPP_MODELE`, rien ne part et rien ne se paie.
"""
import os
from datetime import datetime, timedelta, timezone

MODELE = os.getenv("WHATSAPP_MODELE", "").strip()
LANGUE = os.getenv("WHATSAPP_MODELE_LANGUE", "fr").strip() or "fr"
try:
    PAR_MOIS = max(0, int(os.getenv("WHATSAPP_MODELE_PAR_MOIS", "100")))
except ValueError:
    PAR_MOIS = 0            # un plafond illisible n'autorise aucune dépense

VOIR, ARRETER = "relance:voir", "relance:non"
_SILENCE = timedelta(days=3)
_ENTRE_DEUX = timedelta(days=7)
_TROP_VIEUX = timedelta(days=60)
_SANS_REPONSE = 3           # trois rappels ignorés : la personne a répondu, à sa façon


def _lu(quand) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(quand or ""))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def due(recu, relance: dict | None, accord: dict | None, now: datetime) -> bool:
    """`recu` : son dernier message. `relance` : {le, fois}, ce qu'on lui a déjà envoyé. `accord` : sa dernière réponse sur nos actualités.

    Meta demande un accord explicite pour ces messages : seul un « oui » en tient lieu, jamais un silence."""
    vu = _lu(recu)
    if not vu or (accord or {}).get("choix") != "oui" or not _SILENCE <= now - vu <= _TROP_VIEUX:
        return False
    le = _lu((relance or {}).get("le"))
    if not le or le < vu:                       # elle a réécrit depuis : on repart de zéro
        return True
    return now - le >= _ENTRE_DEUX and int((relance or {}).get("fois") or 0) < _SANS_REPONSE


def suite(recu, relance: dict | None, now: datetime) -> dict:
    """Ce qu'on retient après un envoi."""
    le, vu = _lu((relance or {}).get("le")), _lu(recu)
    fois = int((relance or {}).get("fois") or 0) if le and vu and le >= vu else 0
    return {"le": now.isoformat(), "fois": fois + 1}


def combien(n: int) -> str:
    """Le seul mot variable du modèle. Au-delà de vingt, le nombre exact n'aide plus personne."""
    return "une nouvelle offre" if n == 1 else "plus de vingt nouvelles offres" if n > 20 else f"{n} nouvelles offres"


def message(n: int) -> dict:
    boutons = [{"type": "button", "sub_type": "quick_reply", "index": str(i), "parameters": [{"type": "payload", "payload": p}]}
               for i, p in enumerate((VOIR, ARRETER))]
    return {"name": MODELE, "language": {"code": LANGUE},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": combien(n)}]}, *boutons]}
