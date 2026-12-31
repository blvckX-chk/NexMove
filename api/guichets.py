"""Le site où l'on postule est-il ouvert ? Lu chaque matin, et dit à côté de l'offre.

Le 31/12/2026, le stage de la FAO pour l'Afrique devait se terminer le soir même. Son site de candidature était fermé depuis dix heures du matin,
jusqu'au 4 janvier : huit offres de la FAO menaient chez nous à cette porte close, et rien ne le disait.

Ces organismes utilisent le même logiciel de recrutement, qui annonce ses fermetures dans la page d'une fiche, avec le début et la fin. Une lecture
suffit donc pour savoir à toute heure si l'on peut postuler. Un site qu'on n'a pas pu lire est supposé ouvert : se taire vaut mieux qu'inventer.
"""
from __future__ import annotations
import html
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

import db
from dates import _MOIS_FR, _lit_dates_limite

logger = logging.getLogger("forge-nex")

COTONOU = timezone(timedelta(hours=1))
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_FUSEAUX = {"CET": 1, "CEST": 2, "GMT": 0, "UTC": 0, "BST": 1, "EST": -5, "EDT": -4}
_POSTES = ("emploi", "stage", "alternance", "ong", "benevolat")


@dataclass(frozen=True)
class Guichet:
    nom: str               # « le site de la FAO »
    fiche: str             # la page d'une fiche, même inconnue : fermé, le logiciel y met son avis
    qui: re.Pattern        # l'employeur, dans l'organisme ou le titre. Les capitales comptent : « WHO », pas « who »


# Lus un par un le 31/12/2026 : la FAO fermée, les trois autres ouverts. Aucun robots.txt n'interdit ces pages.
GUICHETS = (
    Guichet("de la FAO", "https://jobs.fao.org/careersection/fao_external/jobdetail.ftl?lang=en&job=1", re.compile(r"\bFAO\b|Food and Agriculture Organi[sz]ation")),
    Guichet("de l'OMS", "https://careers.who.int/careersection/ex/jobdetail.ftl?lang=en&job=1", re.compile(r"\bWHO\b|\bOMS\b|World Health Organi[sz]ation")),
    Guichet("de l'OMPI", "https://wipo.taleo.net/careersection/wp_2/jobdetail.ftl?lang=en&job=1", re.compile(r"\bWIPO\b|\bOMPI\b")),
    Guichet("de l'AIEA", "https://iaea.taleo.net/careersection/ex/jobdetail.ftl?lang=en&job=1", re.compile(r"\bIAEA\b|\bAIEA\b")),
)
_DE_TELLE_DATE_A_TELLE_AUTRE = re.compile(r"\bunavailable to all users from (.{8,80}?) to (.{8,80}?)(?:\.|\(|$)")


def _instant(ecrit: str) -> datetime | None:
    """« Monday 4 January 2027 at 08:30AM CET » en heure universelle. None sans date, sans heure ou sans fuseau connu."""
    jours, heure = _lit_dates_limite(ecrit), re.search(r"\b(\d{1,2})[:.](\d\d)\s*([AP]M)?", ecrit, re.I)
    fuseau = next((h for nom, h in _FUSEAUX.items() if re.search(rf"\b{nom}\b", ecrit)), None)
    if len(jours) != 1 or not heure or fuseau is None:
        return None
    h = int(heure[1]) % 12 + (12 if heure[3].upper() == "PM" else 0) if heure[3] else int(heure[1])
    if h > 23 or int(heure[2]) > 59:
        return None
    return datetime(*jours[0].timetuple()[:3], h, int(heure[2]), tzinfo=timezone(timedelta(hours=fuseau))).astimezone(timezone.utc)


def lire_avis(page: str) -> tuple | None:
    """(début, fin) de la fermeture annoncée, None quand la page n'en annonce pas, ou pas clairement."""
    texte = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(page or "")))
    m = _DE_TELLE_DATE_A_TELLE_AUTRE.search(texte)
    du, au = (_instant(m[1]), _instant(m[2])) if m else (None, None)
    return (du, au) if du and au and du < au < du + timedelta(days=60) else None


async def verifier(lire) -> int:
    """Lit chaque guichet une fois. `lire(url)` rend la réponse HTTP. Rend le nombre de fermetures annoncées."""
    fermes = 0
    for g in GUICHETS:
        try:
            r = await lire(g.fiche)
        except Exception as e:                 # un site en panne ce matin garde l'avis lu hier
            logger.warning(f"[guichets] {g.nom} : {type(e).__name__}")
            continue
        if r.status_code != 200:
            continue
        avis = lire_avis(r.text)
        db.cache.set(f"guichet:{g.fiche}", [x.isoformat() for x in avis] if avis else [], 60 * 86400)
        fermes += bool(avis)
    return fermes


def _celui_de(o: dict) -> Guichet | None:
    hote = urlparse(str(o.get("url") or "")).netloc
    # Un prix ou une bourse de la FAO se demande souvent par courriel : hors d'un poste, seul le lien prouve qu'on passe par ce guichet.
    texte = f"{o.get('organisme') or o.get('organisation') or ''} {o.get('titre') or ''}" if o.get("type") in _POSTES else ""
    return next((g for g in GUICHETS if hote == urlparse(g.fiche).netloc or g.qui.search(texte)), None)


def ferme_jusqua(o: dict, maintenant: datetime | None = None) -> tuple:
    """(le guichet, sa réouverture) quand on ne peut pas postuler à cette offre en ce moment, (None, None) sinon."""
    g = _celui_de(o)
    avis = db.cache.get(f"guichet:{g.fiche}") if g else None
    if not avis:
        return None, None
    du, au = (datetime.fromisoformat(x) for x in avis)
    return (g, au) if du <= (maintenant or datetime.now(timezone.utc)) < au else (None, None)


def _quand(au: datetime) -> str:
    ici = au.astimezone(COTONOU)
    return f"{_JOURS[ici.weekday()]} {ici.day}{'er' if ici.day == 1 else ''} {_MOIS_FR[ici.month - 1]}, {ici.hour} h" + (f" {ici.minute:02d}" if ici.minute else "")


def dire(g: Guichet, au: datetime) -> str:
    return f"Le site de candidature {g.nom} est fermé jusqu'au {_quand(au)} (heure de Cotonou). Prépare ton dossier, tu l'enverras à la réouverture."


def marquer(offres: list, maintenant: datetime | None = None) -> list:
    """Dit la fermeture sur les offres concernées, et retire celles dont la date limite tombe avant la réouverture : on ne peut plus y postuler."""
    out = []
    for o in offres:
        g, au = ferme_jusqua(o, maintenant)
        if g is None:
            out.append(o)
            continue
        fin = str(o.get("deadline_iso") or "")[:10]
        if fin and date.fromisoformat(fin) < au.astimezone(COTONOU).date():
            continue
        out.append({**o, "_a_verifier": dire(g, au), "_guichet": f"Site de candidature fermé jusqu'au {_quand(au)}"})
    return out
