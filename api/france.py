"""Travailler, faire un stage ou une alternance en France (v5.3).

Le 31/12/2026, le Propriétaire a demandé : « Quelqu'un en France qui cherche une alternance, un travail un stage, NexMove lui présente quoi ? »
Mesuré ce jour-là : trois stages, treize emplois, aucune alternance. Trois sources de l'État répondent :

1. PASS, stages et apprentissage dans les services publics : flux ouvert, sans clé.
2. Choisir le service public, postes ouverts aux contractuels : flux ouvert, sans clé.
3. La bonne alternance, toutes les offres d'alternance du pays, France Travail comprise : une API gratuite, mais il faut une clé (`LBA_API_KEY`).

Le reste du module dit ce qu'un étranger doit savoir AVANT de postuler, avec le lien de la règle : une alternance ne s'ouvre pas à qui arrive.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html import unescape
from pathlib import Path

import pannes
import pertinence
import sources_officielles as so
from http_client import http

logger = logging.getLogger(__name__)

# ── 1 et 2. Les flux des services publics ────────────────────────────────────────────────────
_COURRIEL = re.compile(r"\S+@\S+")
_JOURS_EN_LIGNE = 45          # ces portails laissent des annonces de l'an dernier. Le même délai que la base (`db._JOURS_SANS_DATE`) pour ce qui ne dit pas sa clôture


def _items(xml: str):
    """Chaque annonce d'un flux, sous forme de fonction : `lire("title")` rend le texte de la balise, `lire.toutes("category")` la liste."""
    for bloc in re.findall(r"<item>(.*?)</item>", xml or "", re.S):
        def toutes(balise, bloc=bloc):
            return [so._texte(unescape(x)) for x in re.findall(rf"<{balise}(?: [^>]*)?>(.*?)</{balise}>", bloc, re.S)]

        def lire(balise, toutes=toutes):
            return next(iter(toutes(balise)), "")
        lire.toutes = toutes
        yield lire


def _jour_ecrit(brut: str) -> date | None:
    """« mer 30/12/2026 - 16:27 », « 2026-12-21T16:31:23+0100 » ou « Thu, 31 Dec 2026 … » : le même portail écrit ses dates de trois façons."""
    if m := re.search(r"(\d{2})/(\d{2})/(20\d\d)", brut or ""):
        return date(int(m[3]), int(m[2]), int(m[1]))
    if m := re.match(r"(20\d\d)-(\d\d)-(\d\d)", brut or ""):
        return date(int(m[1]), int(m[2]), int(m[3]))
    try:
        return parsedate_to_datetime(brut).date()
    except (TypeError, ValueError):
        return None


def _ville_dite(brut: str) -> str:
    """« PARIS 12e arrondissement » → « Paris 12e », « 63170 Aubière » → « Aubière », une adresse entière → sa ville. "" si rien n'y ressemble."""
    t = re.sub(r"\s+", " ", brut or "").strip(" ,.")
    if m := re.search(r"\b\d{5}\s+([^\d,(]{2,40})", t):
        t = m[1].strip()
    elif re.search(r"\d.*,", t):
        t = t.rsplit(",", 1)[1].strip()
    if len(t) > 40 or re.search(r"\d{2}.*\d{2}.*\d{2}|@|https?:", t):          # un numéro de téléphone, une adresse web
        return ""
    t = re.sub(r"\s*\bcedex\b.*", "", t.replace("arrondissement", ""), flags=re.I).strip()
    return re.sub(r"[^\W\d_]{2,}", lambda m: m[0].capitalize() if m[0][0].isupper() else m[0], t) if re.match(r"[^\W\d_a-z]{2,}", t) else t


def _resume(*bouts) -> str:
    """« Lieu : Paris 12e. Ministère de la Culture. … » Sans l'adresse e-mail d'un agent, coupé comme les autres flux."""
    return _COURRIEL.sub("", ". ".join(b for b in bouts if b))[:300]


def lire_pass(xml: str, aujourdhui: date | None = None) -> list:
    """Stages et contrats d'apprentissage de l'État (PASS) → format commun.

    Le flux dit la ville, le ministère et, pour l'apprentissage, le diplôme préparé et le jour du début. Il ne dit pas la date limite : elle est dans la
    page, qu'on ouvre avant de servir. Les services français à l'étranger y publient aussi : un stage à Lomé n'est pas en France.
    """
    jour, out = aujourdhui or datetime.now(timezone.utc).date(), []
    for lire in _items(xml):
        # Le titre d'une offre d'apprentissage est lui-même un lien.
        titre, lien = re.sub(r"\s*-\s*cloned$", "", so._texte(lire("title")), flags=re.I), lire("link")
        paru, apprenti = _jour_ecrit(lire("pubDate")), lire("dc:identifier").startswith("A-")
        debut = _jour_ecrit(lire("dc:date")) if apprenti else None
        if len(titre) < 4 or not lien.startswith("https://") or not paru or (debut and debut <= jour) or (not debut and (jour - paru).days > _JOURS_EN_LIGNE):
            continue
        if apprenti and not re.search(r"alternan|apprenti", so.plie(titre)):        # « Analyste thématique » ne dit pas qu'il faut être en formation
            titre += " (apprentissage)"
        ville = _ville_dite(lire("dc:coverage"))
        # Les villes de France sont écrites en capitales, celles de l'étranger non : une ville étrangère inconnue de nous n'est pas prise pour la France.
        pays = next(iter(so.pays_dans(ville, phrase=False)), "fr" if not ville or lire("dc:coverage")[:3].isupper() else "")
        faits = ", ".join(x for x in (lire("dc:type").replace("– ", ""), lire("dc:format"), f"début le {debut:%d/%m/%Y}" if debut else "") if x)
        out.append({
            "titre": titre[:180], "url": lien, "type": "alternance" if apprenti else "stage", "date": paru.isoformat(), "pays": pays,
            "organisme": lire("dc:contributor")[:80], "deadline_iso": "", **({} if debut else {"vu_le": paru.isoformat()}),
            "resume": _resume(ville and f"Lieu : {ville}", lire("dc:contributor"), faits, so._texte(lire("description")))})
    return out


_DE_FRANCE = re.compile(r"\b(?:ambassade|consulat(?: general)?|institut|republique) (?:de france|francaise?)\b")
_OUTRE_MER = re.compile(r"\b(?:academie|ile|departement) de (?:la reunion|mayotte)\b")


def lire_service_public(xml: str, aujourdhui: date | None = None) -> list:
    """« Choisir le service public », les postes publics français → format commun.

    Un étranger non européen ne peut pas être titulaire, mais il peut être recruté par contrat (fiche F12219, voir `REGLES`).
    Un poste réservé aux fonctionnaires est donc laissé ici : il ferait perdre son temps à presque tous nos lecteurs.
    """
    jour, out = aujourdhui or datetime.now(timezone.utc).date(), []
    for lire in _items(xml):
        rayons = lire.toutes("category")
        nature = next((r for r in rayons if r.startswith("Emploi ")), "")
        # « 2026-2383755 - Attaché de coopération » : la référence n'est pas le titre.
        titre, paru = re.sub(r"^\S*\d\S*\s+-\s+", "", lire("title")).strip(), _jour_ecrit(lire("pubDate"))
        if "contractuels" not in nature or len(titre) < 4 or not paru or (jour - paru).days > _JOURS_EN_LIGNE:
            continue
        metier = rayons[0].replace("/", ", ", 1).replace("*", "") if rayons[0] != nature else ""
        adresse = rayons[-1] if len(rayons) > 2 else ""
        # L'adresse d'abord : « Chargé de mission Chine » travaille à Paris. Sans adresse, le titre : « Ambassade de France en Mauritanie », c'est la Mauritanie.
        # Et le portail range La Réunion et Mayotte en « Afrique ».
        pays = next(iter(so.pays_dans(_DE_FRANCE.sub(" ", so.plie(adresse or titre)), phrase=False)), "fr" if _OUTRE_MER.search(so.plie(lire("description"))) else "")
        ville = _ville_dite(adresse)
        out.append({
            "titre": titre[:180], "url": lire("link").split("?")[0], "type": "emploi", "date": paru.isoformat(), "vu_le": paru.isoformat(), "pays": pays, "deadline_iso": "",
            "resume": _resume(ville and f"Lieu : {ville}", "Poste public ouvert aux contractuels", metier,
                              re.sub(r"^.*?Description du poste :\s*", "", lire("description")))})
    return out


# ── 3. La bonne alternance ───────────────────────────────────────────────────────────────────
# Écrit d'après le schéma publié de l'API (https://api.apprentissage.beta.gouv.fr/fr/documentation-technique), lu le 31/12/2026. Pas encore essayé avec une vraie
# clé : d'où la prudence de `lire_lba`, qui laisse une offre incomplète au lieu de lever.
LBA_API_KEY = os.getenv("LBA_API_KEY", "").strip()
_LBA = "https://api.apprentissage.beta.gouv.fr/api/job/v1/search"
_AU_PLUS_DE_CODES = 40

# Les villes que `sources_officielles` sait lire dans une phrase, et leur département. Paris prend la petite couronne : on y va en métro.
_DEPARTEMENTS = {v: d.split(",") for v, d in (x.split(":") for x in """
paris:75,92,93,94|lyon:69|villeurbanne:69|lille:59|marseille:13|aix-en-provence:13|toulouse:31|bordeaux:33|nantes:44|rennes:35|strasbourg:67|montpellier:34
grenoble:38|toulon:83|dijon:21|clermont-ferrand:63|saint-etienne:42|le havre:76|nanterre:92|creteil:94|versailles:78|ile-de-france:75,77,78,91,92,93,94,95
nice:06|perpignan:66|besancon:25|poitiers:86|mulhouse:68|limoges:87|amiens:80
""".strip().replace("\n", "|").split("|"))}


@lru_cache(maxsize=1)
def _rome() -> tuple:
    """((code, intitulé plié), …) : le répertoire officiel des métiers. Lu au premier besoin, il ne sert qu'à cette API."""
    lignes = (Path(__file__).parent / "rome.txt").read_text(encoding="utf-8").splitlines()
    return tuple((ligne[:5], so.plie(ligne[6:])) for ligne in lignes if ligne and ligne[0] != "#")


@lru_cache(maxsize=256)
def codes_rome(mots: tuple) -> tuple:
    """Les codes officiels de ces métiers, les plus proches d'abord. L'API ne connaît que ces codes ; notre lexique sait déjà que « boulangerie » est
    aussi le pâtissier. () : aucun métier reconnu."""
    ts = pertinence.termes(mots)
    notes = [(max((t.force(nom, "") for t in ts), default=0), code) for code, nom in _rome()] if ts else []
    return tuple(code for note, code in sorted(notes, key=lambda x: (-x[0], x[1])) if note >= 0.7)[:_AU_PLUS_DE_CODES]


def lire_lba(reponse, jour: date) -> list:
    """Les offres ouvertes d'une réponse de l'API, au format des annonces de la base."""
    out = []
    for o in (reponse.get("jobs") if isinstance(reponse, dict) else None) or []:
        try:
            offre, lieu, contrat = o["offer"], o.get("workplace") or {}, o.get("contract") or {}
            titre, url, fin = so._texte(offre["title"]), str(o["apply"]["url"]), str((offre.get("publication") or {}).get("expiration") or "")[:10]
            if offre.get("status", "Active") != "Active" or not url.startswith("https://") or len(titre) < 4 or (fin and fin < jour.isoformat()):
                continue
            ville, employeur = _ville_dite(str((lieu.get("location") or {}).get("address") or "")), so._texte(lieu.get("brand") or lieu.get("name") or lieu.get("legal_name"))
            diplome, debut = so._texte((offre.get("target_diploma") or {}).get("label")), _jour_ecrit(str(contrat.get("start") or ""))
            faits = ", ".join(x for x in (diplome, f"{contrat['duration']} mois" if contrat.get("duration") else "", f"début le {debut:%d/%m/%Y}" if debut else "") if x)
            out.append({"titre": titre[:180], "url": url, "type": "alternance", "pays": "fr", "scope": "both", "officiel": 1, "national": 1,
                        "organisme": employeur[:80] or "La bonne alternance", "deadline_iso": fin,
                        "resume": _resume(ville and f"Lieu : {ville}", employeur, faits, so._texte(offre.get("description")))})
        except (KeyError, TypeError, AttributeError, ValueError):       # une offre mal remplie ne prive pas des autres
            continue
    return out


async def alternances(mots, villes=()) -> list:
    """Les alternances ouvertes en France pour ce métier, autour de ces villes. [] sans clé, sans métier reconnu ou si l'API ne répond pas."""
    codes = codes_rome(tuple(mots or ())) if LBA_API_KEY else ()
    if not codes:
        return []
    ou = list(dict.fromkeys(d for v in villes for d in _DEPARTEMENTS.get(v, ())))
    try:
        r = await http().get(_LBA, params=[("romes", ",".join(codes)), *(("departements", d) for d in ou)],
                             headers={"Authorization": f"Bearer {LBA_API_KEY}"}, timeout=12.0)
        pannes.noter("La bonne alternance", r.status_code, "Les alternances en France ne viennent plus que des services publics.")
        return lire_lba(r.json(), datetime.now(timezone.utc).date()) if r.status_code == 200 else []
    except Exception as e:                      # la recherche continue sans elle
        logger.warning(f"[france] La bonne alternance : {type(e).__name__}")
        return []


# ── Ce qu'il faut savoir avant de postuler ───────────────────────────────────────────────────
# Trois fiches officielles, lues le 31/12/2026. On dit la règle et on donne le lien ; on ne décide pas à la place de la personne.
REGLES = {
    "alternance": ("Si tu n'as pas la nationalité d'un pays européen, il faut en général être déjà en France pour tes études depuis plus d'un an pour signer un contrat "
                   "d'alternance. Un cursus qui mène à un master fait exception.", "https://www.service-public.gouv.fr/particuliers/vosdroits/F2713"),
    "stage": ("Un stage en France se fait avec une convention entre toi, ton école et l'entreprise. Si tu viens de l'étranger, l'entreprise la fait valider au moins "
              "deux mois avant, et le stage dure six mois au plus.", "https://www.justice.fr/fiche/stagiaire-etranger-france-visa-long-sejour-carte-sejour"),
    "emploi": ("Un poste public « ouvert aux contractuels » s'obtient par contrat, même sans nationalité européenne. Il faut le droit de travailler en France.",
               "https://www.service-public.gouv.fr/particuliers/vosdroits/F12219"),
}
# Union européenne, Espace économique européen et Suisse : ils travaillent en France sans titre de séjour.
_LIBRES = so.UNION_EUROPEENNE | {"is", "li", "no", "ch"}


def regle(types, nationalite: str = "") -> tuple:
    """(phrase, lien) de la règle qui compte pour ces annonces de France, ("", "") si elle ne concerne pas cette personne."""
    if nationalite in _LIBRES:
        return "", ""
    return next((REGLES[t] for t in ("alternance", "stage", "emploi") if t in types), ("", ""))
