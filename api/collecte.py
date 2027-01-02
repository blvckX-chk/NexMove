"""La collecte : lire une source, quel que soit son format, et rendre des annonces.

Sorti de `main.py` le 25/12/2026. CE MODULE LIT, IL NE RANGE PAS : aucune écriture en base, aucun profil, aucun
canal. Qui collecter en premier (les mots-clés et les pays des personnes) et où ranger se décident dans `main.py`.
"""
import asyncio
import email.utils as _eut
import html as _htmlmod
import json
import logging
import os
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx

import employeurs as emp
import fiches
import france
import genres
import pannes
import pertinence
import routage as rt
import sources_officielles as so
from dates import _echeance_de_loffre, _echeance_du_corps, _lit_dates_limite
from http_client import http
from texte import reparer

logger = logging.getLogger("forge-nex")

ADZUNA_APP_ID   = os.getenv("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY  = os.getenv("ADZUNA_APP_KEY", "")
# Plusieurs pays possibles (séparés par des virgules) : ex "fr,ca,be". Doivent être supportés par Adzuna.
ADZUNA_COUNTRIES = [c.strip().lower() for c in os.getenv("ADZUNA_COUNTRY", "fr,ca,be,gb,de").split(",") if c.strip()][:8]
# Requêtes de secours si aucun mot-clé utilisateur n'est disponible.
ADZUNA_QUERIES  = [q.strip() for q in os.getenv("ADZUNA_QUERIES", "developpeur,data,ingenieur").split(",") if q.strip()]
# ReliefWeb API v2 · emplois humanitaires / ONG, filtrables PAR PAYS (le flux RSS, lui, est mondial
# et ne sert quasiment jamais le Bénin). L'« appname » est délivré par ReliefWeb sur demande ; il
# identifie l'appelant pour leurs quotas. Il vit dans le .env du serveur, JAMAIS dans le dépôt.
# Sans appname, fetch_reliefweb() ne fait aucun appel — on ne frappe pas leur API sans être identifié.
RELIEFWEB_APPNAME = os.getenv("RELIEFWEB_APPNAME", "").strip()
# « * » = le monde entier, en UN appel (v4.66). Avant, douze pays d'Afrique de l'Ouest : une
# personne vivant en Haïti, au Liban ou en RD Congo n'y trouvait rien. 862 offres mondiales le
# 21/12/2026, sous le plafond de 1 000 par appel. Un pays nommé restreint, avec l'orthographe de
# ReliefWeb (accents et apostrophes) : un nom mal écrit ne lève pas d'erreur, il rend zéro offre.
RELIEFWEB_PAYS = [p.strip() for p in os.getenv("RELIEFWEB_PAYS", "*").split(",") if p.strip()][:25]

# EURAXESS : flux RSS explicite (facultatif) d'une recherche filtrée.
EURAXESS_RSS = os.getenv("EURAXESS_RSS", "")
# EURAXESS API : endpoint de recherche ({q} = requête). Vide -> on tente des endpoints candidats.
# Pour le fixer précisément : ouvrir euraxess.ec.europa.eu/jobs/search, F12 > Network > taper un mot,
# copier l'URL de la requête qui renvoie du JSON et remplacer le mot par {q}.
EURAXESS_API = os.getenv("EURAXESS_API", "")
# EURAXESS rend ses résultats en HTML (recherche à facettes Drupal) : on lit la page et on
# extrait les liens d'offres. Le mot-clé va dans la facette keywords.
_EURAXESS_CANDIDATES = [
    "https://euraxess.ec.europa.eu/jobs/search?f[0]=keywords:{q}",
    "https://euraxess.ec.europa.eu/jobs/search?keywords={q}",
]
_euraxess_working = None  # mémorise le template qui a répondu (évite de re-sonder)

# Certains sites (EURAXESS, afterschoolafrica, youthop…) renvoient une page de blocage aux bots :
# on se présente avec un User-Agent de navigateur.
_BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0"

def _texte_de_flux(brut) -> str:
    """Le texte d'une source extérieure, rendu lisible : balises retirées, entités décodées,
    espaces normalisés (l'espace insécable compris).

    Posé le 18/12/2026. Les trois lecteurs (RSS, HTML, JSON) faisaient chacun leur part, et
    `fetch_json_listing` était le seul à ne pas décoder les entités : l'API de l'ANIP rend son
    texte en HTML, et une offre s'affichait « Date&nbsp;limite&nbsp;pour&nbsp;postuler ». Au
    delà du laid, la lecture des dates limites ne retrouvait plus la date et l'offre périmée
    repassait. Un seul endroit, désormais, pour les trois.
    """
    t = re.sub(r"<[^>]+>", " ", str(brut or ""))
    t = _htmlmod.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


_BLOC = re.compile(r"</?(?:p|div|h[1-6]|ul|ol|tr|table|section|article|dt|dd|blockquote)\b[^>]*>|<br\b[^>]*>|</(?:li|td|th)>", re.I)


def _lignes_de_flux(brut) -> str:
    """Le même texte, une ligne par paragraphe et « • » devant chaque élément de liste. « Pris en charge » et « à votre charge » sont deux listes : une fois
    la page aplatie, rien ne disait plus où finissait la première (02/01/2027)."""
    t = re.sub(r"\s+", " ", re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", str(brut or ""), flags=re.S | re.I))
    t = _BLOC.sub("\n", re.sub(r"<li\b[^>]*>", "\n• ", t, flags=re.I))
    t = _htmlmod.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"(?m)^•\s*\n(?!•)", "• ", "\n".join(x for ligne in t.split("\n") if (x := re.sub(r"\s+", " ", ligne).strip())))


def _a_plat(lignes: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"(?m)^•\s", " ", str(lignes or ""))).strip()


def _rss_regex(text: str) -> list:
    """Extraction tolérante RSS **et Atom** (flux mal formés : & nus, CDATA). [] si rien.

    Le bloc `<entry>` est traité comme `<item>` : voir la note de `_entrees_de_flux`. Dans un
    `<entry>`, le lien n'est pas le texte de la balise mais son attribut `href` — d'où la
    seconde tentative ci-dessous. Sans elle, un flux Atom mal formé rendrait des titres sans
    URL, donc zéro élément retenu, ce qui est exactement le silence qu'on cherche à lever.
    """
    def _tag(block, tag):
        m = re.search(rf"<{tag}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>", block, re.S | re.I)
        return m.group(1) if m else ""
    out = []
    for block in re.findall(r"<(?:item|entry)[ >].*?</(?:item|entry)>", text, re.S | re.I):
        titre = _texte_de_flux(_tag(block, "title"))
        link = _htmlmod.unescape(_tag(block, "link")).strip()
        if not link:                                   # Atom : <link rel="alternate" href="…"/>
            m = re.search(r"<link\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>", block, re.I)
            link = _htmlmod.unescape(m.group(1)).strip() if m else ""
        desc = _texte_de_flux(_tag(block, "description") or _tag(block, "summary")
                              or _tag(block, "content"))[:300]
        if titre and link:
            out.append({"titre": titre, "url": link, "resume": desc, "date": ""})
    return out


# ── ATOM : le silence qu'on ne voyait pas, levé le 18/12/2026 ─────────────────────────────
# Découvert en sondant des candidates : `opportunitiesforafricans.com/feed/atom/` répond 200,
# sert 25 Ko de flux VALIDE… et `fetch_rss` en extrayait ZÉRO élément. La cause tient en une
# ligne : `root.iter("item")`. RSS 2.0 nomme ses entrées `<item>`, Atom les nomme `<entry>`,
# dans l'espace de noms `http://www.w3.org/2005/Atom`. Tout flux Atom se lisait donc
# « source calme, rien aujourd'hui » — le même défaut muet que les trois flux morts, mais
# côté lecteur cette fois, et pas sur une source : sur TOUTES les sources Atom du monde.
# C'est une famille, pas un exemplaire : on corrige le lecteur, pas la source.
_ATOM_NS = "{http://www.w3.org/2005/Atom}"


def _entrees_de_flux(root) -> list:
    """Les entrées d'un flux, qu'il soit RSS 2.0 (`item`) ou Atom (`entry`, namespacé)."""
    entrees = list(root.iter("item"))
    if entrees:
        return entrees
    # `iter()` compare le tag COMPLET : en Atom il vaut « {http://www.w3.org/2005/Atom}entry ».
    # On essaie les deux formes — certains flux Atom sont servis sans espace de noms.
    return list(root.iter(f"{_ATOM_NS}entry")) or list(root.iter("entry"))


def _champ_de_flux(entree, *noms) -> str:
    """Le premier champ non vide parmi `noms`, avec ou sans l'espace de noms Atom."""
    for nom in noms:
        for cle in (nom, f"{_ATOM_NS}{nom}"):
            val = entree.findtext(cle)
            if val and val.strip():
                return val.strip()
    return ""


def _lien_de_flux(entree) -> str:
    """L'URL d'une entrée. RSS la met dans le texte de `<link>`, Atom dans son attribut `href`.

    Atom autorise PLUSIEURS `<link>` par entrée : `alternate` est la page lisible par un
    humain, `self`, `replies` ou `enclosure` ne le sont pas. On prend `alternate` en premier,
    et seulement à défaut le premier lien venu — servir un lien `replies` enverrait le
    candidat vers le fil de commentaires de l'annonce au lieu de l'annonce.
    """
    direct = _champ_de_flux(entree, "link")
    if direct:
        return direct
    secours = ""
    for lien in list(entree.iter(f"{_ATOM_NS}link")) + list(entree.iter("link")):
        href = (lien.get("href") or "").strip()
        if not href:
            continue
        rel = (lien.get("rel") or "alternate").strip().lower()
        if rel == "alternate":
            return href
        secours = secours or href
    return secours


# ── FRAÎCHEUR D'UN FLUX, mesurée le 19/12/2026 ──────────────────────────────────────────
# Une source peut passer TOUS les contrôles qu'on avait et rester nuisible. Mesure du
# 19/12/2026 sur mladiinfo.eu : son flux général ne sert que du 2026, et ses quatre flux de
# rubrique servent du 2019 à 2025. Les archives de rubrique sont gelées. Une source gelée
# répond 200, rend douze éléments, et ses titres sont de VRAIES opportunités — expirées.
# « Emerging Voices Journalism Fellowship 2024 » est une offre, et elle est close.
# C'est pire qu'une source absente : elle fait postuler dans le vide. Même raison que
# matchworks.app derrière ENABLE_MATCHWORKS.
# Les deux sondes partagent CES fonctions-ci, et pas une copie chacune : le jour où le seuil
# bouge, il bouge à un seul endroit.
FLUX_FRAICHEUR_JOURS = 400     # fenêtre GLISSANTE, pas « année en cours » : au 2 janvier, un
FLUX_FRAICHEUR_PART = 0.5      # flux sain n'a que du mois précédent et serait jugé gelé.


def date_de_flux(brut: str):
    """Date d'une entrée de flux : RFC 822 (RSS) puis ISO 8601 (Atom). None si illisible."""
    brut = (brut or "").strip()
    if not brut:
        return None
    try:
        d = _eut.parsedate_to_datetime(brut)
        if d is not None:
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass
    try:
        d = datetime.fromisoformat(brut.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fraicheur_de_flux(items: list) -> tuple:
    """(datables, récents, années triées).

    Un flux dont AUCUNE entrée n'est datable n'est pas « gelé » : il est non jugeable sur
    ce critère. On ne condamne pas une source sur une mesure qu'on n'a pas pu faire.
    """
    maintenant = datetime.now(timezone.utc)
    datables, recents, annees = 0, 0, set()
    for i in items:
        d = date_de_flux(str(i.get("date", "")))
        if d is None:
            continue
        datables += 1
        annees.add(d.year)
        if (maintenant - d).days <= FLUX_FRAICHEUR_JOURS:
            recents += 1
    return datables, recents, sorted(annees)


def flux_gele(items: list) -> bool:
    """Vrai si le flux sert surtout des éléments périmés. Faux si on n'a pas pu mesurer."""
    datables, recents, _ = fraicheur_de_flux(items)
    return bool(items) and datables > 0 and recents / datables < FLUX_FRAICHEUR_PART


# ── Garde-fou sur les flux EXTERNES, posé le 12/12/2026 après audit outillé ──────────────
# Le bot interroge seul 22 flux qu'il ne contrôle pas. `ET.fromstring(r.content)` lisait la
# réponse ENTIÈRE sans aucune limite : un flux piraté, mal configuré ou simplement cassé qui
# renvoie un corps énorme faisait gonfler la mémoire du conteneur. C'est le genre de panne
# qui n'arrive jamais pendant des mois, puis prend toute la production un dimanche.
# bandit le signalait aussi pour une autre raison (expansion d'entités XML) ; la limite de
# taille traite les deux, et sans dépendance nouvelle.
# RELEVÉ LE 18/12/2026 : la limite était posée sur une estimation (« le plus gros flux réel
# mesuré fait ~900 Ko »), et la réalité l'a dépassée. Le flux « Sales and Marketing » de We
# Work Remotely pèse 5,17 Mo — un flux parfaitement légitime, servi en 200, avec trente offres
# réelles, et que la garde REFUSAIT en silence. On ne découvre pas ce genre de chose en
# relisant le code : on le découvre en sondant, et en lisant le journal.
# Pourquoi 8 Mo et pas « plus de garde du tout » : httpx a de toute façon déjà chargé le corps
# en mémoire quand cette ligne s'exécute. La garde ne protège donc pas le téléchargement, elle
# protège l'ANALYSE XML, dont le coût mémoire est un multiple de la taille du document. 8 Mo
# laisse passer le plus gros flux mesuré avec de la marge, et refuse toujours l'absurde.
_FLUX_MAX_OCTETS = 8 * 1024 * 1024        # 8 Mo · plus gros flux réel mesuré : 5,17 Mo (WWR)


def _xml_sur(contenu: bytes, url: str):
    """Parse un XML venu de l'extérieur, ou rend None si le corps est déraisonnable.

    Rendre None plutôt que lever : un flux hostile ne doit pas casser la recherche pour les
    21 autres. L'incident est journalisé, donc visible, au lieu d'être avalé en silence.
    """
    if contenu is None:
        return None
    if len(contenu) > _FLUX_MAX_OCTETS:
        logger.warning("[flux] %s ignoré : %d octets (> %d)", url, len(contenu), _FLUX_MAX_OCTETS)
        return None
    try:
        return ET.fromstring(contenu)
    except ET.ParseError as e:
        logger.warning("[flux] %s : XML illisible (%s)", url, e)
        return None

async def _page(url: str, delai: float) -> httpx.Response:
    """Lit une page, avec UN second essai si la connexion n'aboutit pas.

    Novojob met parfois plus de 15 s à répondre, puis moins d'une seconde l'instant d'après
    (serveur de production, 24/12/2026) : ses offres ivoiriennes sautaient un cycle. Un refus
    (403, 429) est une réponse, pas une coupure : on n'insiste pas.
    """
    async def _essai() -> httpx.Response:
        return await http().get(url, headers={"User-Agent": _BROWSER_UA}, timeout=delai, follow_redirects=True)
    try:
        return await _essai()
    except httpx.TransportError:
        return await _essai()


def _faits_de_larticle(titre: str, resume: str, corps: str, ecrit_le: date | None = None) -> dict:
    """Ce qu'un article entier dit de l'offre : sa date limite, ses conditions, les nationalités admises. Un champ absent n'a pas été lu.
    `corps` garde ses lignes : les conditions se lisent liste par liste, le reste à plat."""
    faits, plat = {}, _a_plat(corps)
    if not _echeance_de_loffre(titre, resume) and (fin := _echeance_du_corps(titre, plat, ecrit_le)):
        faits["deadline_iso"] = fin
    if corps:
        faits["conditions"] = fiches.faire(titre, corps, datetime.now(timezone.utc).date())
    if exiges := so.pays_exiges(plat, corps=True)[0]:
        faits["eligibles"] = ",".join(sorted(exiges))
    return faits


async def fetch_rss(url: str) -> list:
    try:
        r = await _page(url, 15.0)
        if r.status_code != 200:
            return []
        items = []
        try:
            root = _xml_sur(r.content, url)
            if root is None:
                return []
            _titres_vus = set()
            for it in _entrees_de_flux(root):
                titre = _champ_de_flux(it, "title")
                link = _lien_de_flux(it)
                # Un même cours proposé à six dates différentes rend la liste illisible :
                # ReliefWeb · formations sert « Refresher Course » six fois, avec six URL
                # distinctes. Mesuré le 13/12/2026 sur les sept flux vivants du catalogue :
                # 63 entrées, 63 titres distincts, donc ZÉRO perte pour les offres et les
                # bourses. On garde la première occurrence de chaque titre.
                _cle = rt._plie(titre)
                if _cle in _titres_vus:
                    continue
                _titres_vus.add(_cle)
                # Atom appelle le résumé `summary` (ou `content`) et la date `updated`.
                entier = _lignes_de_flux(_champ_de_flux(it, "description", "summary", "content"))[:20000]
                desc = _a_plat(entier)[:300]
                pub = _champ_de_flux(it, "pubDate", "updated", "published")
                if titre and link:
                    # L'article entier est souvent dans le flux : ni la date ni la nationalité
                    # exigée ne coûtent une requête de plus.
                    # Talentsoft, lui, le met dans la description : la date limite d'AGL y est à la dernière ligne.
                    corps = _lignes_de_flux(next((e.text or "" for e in it if str(e.tag).endswith("}encoded")), ""))[:20000] \
                        or (entier if len(entier) > 600 else "")
                    items.append({"titre": titre, "url": link, "resume": desc, "date": pub, **_faits_de_larticle(titre, desc, corps)})
                    if len(items) >= 30:       # au-delà, la coupe finale jetait le travail
                        break
        except Exception:
            items = _rss_regex(r.text)   # feed mal formé -> parseur tolérant
        # Un XML VALIDE mais dont on n'a su tirer aucune entrée mérite le parseur tolérant
        # aussi : c'est précisément le cas qui a caché Atom pendant des semaines — pas une
        # exception levée, pas un corps illisible, juste une liste vide rendue sans un mot.
        if not items:
            items = _rss_regex(r.text)
        return items[:30]
    except Exception as e:
        logger.warning(f"RSS {url}: {type(e).__name__} {e}")   # un délai dépassé n'a pas de texte
        return []

_RESTE = re.compile(r"\b(?:expire dans|plus que|clôture dans|encore)\s+(\d{1,3})\s+jours?\b|\b(\d{1,3})\s+jours?\s+restants?\b", re.I)


def _cloture_de_la_carte(carte: str, jour: date) -> str:
    """La date limite écrite à côté du lien, dans la liste même : « Clôture : 18 Nov 2026 », « Expire dans 8 jours ».

    gouv.bj garde ses avis en ligne après leur clôture. On ne lisait que le lien : le 28/12/2026, ses trente « offres ouvertes »
    étaient toutes closes, certaines depuis avril, et le bot les proposait aux Béninois.
    """
    if m := _RESTE.search(carte):
        return (jour + timedelta(days=int(m[1] or m[2]))).isoformat()
    return _echeance_de_loffre("", carte)


def _est_du_motif(motif: str, lien: str) -> bool:
    """Le lien, ou le même sans ses accents. « contrôleur-qualité_e_165653.html » échappait à `[a-z0-9-]+` : quinze offres sénégalaises sur
    trente-sept n'étaient pas lues, et la carte d'avant prenait leur date limite (01/01/2027)."""
    return bool(re.search(motif, lien) or not lien.isascii() and re.search(motif, re.sub(r"[^a-z0-9_./:-]", "-", so.plie(lien))))


async def fetch_html_listing(url: str, motif: str, requete: bool = False, garde_requete: bool = False,
                             titre_adresse: str = "", ailleurs: str = "") -> list:
    """Lit une page de LISTE et en extrait les offres, pour les sites sans flux RSS.

    La plupart des sites d'emploi ouest-africains n'ont pas de RSS. Ceux dont la liste est
    rendue par le serveur restent lisibles : on prend les liens qui correspondent au motif
    d'URL d'une offre, et le texte du lien comme titre. Les sites dont la liste est construite
    par JavaScript ne sont PAS lisibles ainsi — on ne les ajoute pas en prétendant le contraire.

    `requete` : lire aussi les liens qui portent « ?… » (Expertise France y met son retour de
    navigation). Le motif s'applique alors à l'adresse sans sa requête, et c'est elle qu'on garde.
    `garde_requete` : la requête EST l'identifiant (« jobdescription.aspx?job_id=326761 »).
    `titre_adresse` : motif dont le groupe 1 est le titre. Quand le lien enveloppe toute la carte,
    son texte colle l'intitulé, l'employeur et le début de l'annonce : l'adresse, elle, est nette.
    `ailleurs` : motif dont le groupe 1 est le lieu d'un poste situé hors du pays de la source.
    """
    try:
        r = await _page(url, 20.0)
        if r.status_code != 200:
            return []
        vus, out = set(), []
        _href = r'<a[^>]+href="([^"#?]+)' + (r'([?#][^"]*)?' if requete or garde_requete else "()") + r'"[^>]*>(.*?)</a>'
        liens = [m for m in re.finditer(_href, r.text, re.S | re.I) if _est_du_motif(motif, m.group(1))]
        jour = datetime.now(timezone.utc).date()
        for i, m in enumerate(liens):
            lien, texte = m.group(1), m.group(3)
            # La carte va de ce lien au premier lien d'une AUTRE offre : elle porte souvent deux liens, le titre et « En savoir plus ».
            suivant = next((n for n in liens[i + 1:i + 8] if (n.group(1), n.group(2)) != (m.group(1), m.group(2))), None)
            fin = min(suivant.start() if suivant else len(r.text), m.start() + 6000)
            autour = _texte_de_flux(re.sub(r"<(style|script|noscript)\b.*?</\1>", " ", r.text[m.start():fin], flags=re.S | re.I))
            cloture = _cloture_de_la_carte(autour, jour)
            # `urljoin` et non `base + lien` : « emploi-societe-34626… », sans barre au début,
            # donnait « mediacongo.netemploi-societe… ».
            if not re.search(motif, lien):
                lien = quote(lien, safe="/:%")
            lien = urljoin(url, lien) + (_htmlmod.unescape(m.group(2) or "") if garde_requete else "")
            # Certains sites glissent leur feuille de style DANS le lien (hôtellerie, 23/12) : le titre
            # devenait « .res-1cmogz{box-sizing… ».
            texte = re.sub(r"<(style|script|noscript)\b.*?</\1>", " ", texte, flags=re.S | re.I)
            titre = re.sub(r"\s*\((?:nouvelle fenêtre|nouvel onglet|new window)\)$", "", _texte_de_flux(texte), flags=re.I)
            carte = ""
            if titre_adresse and (n := re.search(titre_adresse, lien)):
                carte, titre = titre, unquote(n.group(1)).replace("-", " ").strip()
                titre = titre[:1].upper() + titre[1:]
            # Un lien de catégorie ou de pagination n'a pas de titre d'offre : on l'écarte.
            if len(titre) < (6 if carte else 15) or lien in vus:
                continue
            faits = {"deadline_iso": cloture} if cloture else {}
            if ailleurs and (n := re.search(ailleurs, autour)):
                if not (ou := so.pays_dans(n[1], phrase=False)):
                    continue                      # hors du pays, sans qu'on sache où : on ne l'annonce pas comme un poste local
                faits |= {"pays": ou[0], "national": 0}
            vus.add(lien)
            out.append({"titre": titre[:180], "url": lien, "resume": carte[:300], "date": "", **faits})
            if len(out) >= 30:
                break
        return out
    except Exception as e:
        logger.warning(f"HTML {url}: {e}")
        return []


# Au-delà, une annonce sans date limite lue est plus probablement close qu'ouverte : l'UNFPA cherchait encore six stagiaires sur la page du Bénin
# le 31/12/2026, pour une annonce parue en septembre.
_JOURS_DU_RELAIS = 30


# La rubrique que le site donne à son article, de la plus précise à la plus large : un parent (« jobs-and-internships ») suit son enfant.
_RAYONS = (("benevolat", r"volunteering"), ("financement", r"grants|grants-funding"), ("emploi", r"(?:.*-)?(?:jobs|internships|careers)"), ("fellowship", r"fellowships?"),
           ("bourse", r".*(?:scholarship|bachelor|master|undergraduate|phd|doctoral).*"), ("formation", r".*(?:training|course|conference).*"))
_PAS_DES_OFFRES = {"blog", "how-to-series", "help-center", "weekly-roundup"}
PAR_PAGE = 100


def lire_articles(articles: list, jour: date) -> list:
    """Les offres d'une page de l'interface publique de WordPress : cent articles entiers, datés, rangés par le site lui-même.

    Un article clos est laissé, comme celui paru depuis plus de trente jours sans date limite : rien ne dit qu'il est encore ouvert."""
    out = []
    for a in articles:
        rubriques = a.get("class_list") or []
        rubriques = [x[9:] for x in (rubriques.values() if isinstance(rubriques, dict) else rubriques) if str(x).startswith("category-")]
        titre, url, paru = _texte_de_flux((a.get("title") or {}).get("rendered") or "")[:180], str(a.get("link") or ""), str(a.get("date") or "")[:10]
        genre = next((g for g, motif in _RAYONS if any(re.fullmatch(motif, r) for r in rubriques)), "")
        if len(titre) < 6 or not url.startswith("http") or not paru or _PAS_DES_OFFRES & set(rubriques) or fiches.est_une_liste(titre, genre == "emploi"):
            continue
        corps = _lignes_de_flux((a.get("content") or {}).get("rendered") or "")[:20000]
        resume = _a_plat(corps)[:300]
        faits = _faits_de_larticle(titre, resume, corps, date.fromisoformat(paru))
        fin = faits.get("deadline_iso") or _echeance_de_loffre(titre, resume)
        if fin < jour.isoformat() if fin else paru < (jour - timedelta(days=_JOURS_DU_RELAIS)).isoformat():
            continue
        out.append({"titre": titre, "url": url, "resume": resume, "date": paru, **faits, "deadline_iso": fin,
                    **({"type": genre} if genre else {}), **({} if fin else {"vu_le": paru})})
    return out


async def lire_archives(url: str, depuis: date, pause: float = 0):
    """Rend, page par page, les offres parues depuis ce jour. `pause` : secondes entre deux demandes au même site.

    Lève une erreur quand le site refuse : une remontée coupée en route se refait, elle ne passe pas pour finie."""
    for page in range(1, 41):
        if page > 1:
            await asyncio.sleep(pause)
        r = await _page(f"{url}&after={depuis.isoformat()}T00:00:00&page={page}", 60.0)
        if r.status_code == 400 and page > 1:                # la page d'après la dernière, quand celle-ci était pleine
            return
        if r.status_code != 200 or len(r.content) > _FLUX_MAX_OCTETS:
            raise OSError(f"HTTP {r.status_code}, {len(r.content)} octets")
        articles = await asyncio.to_thread(r.json)
        yield await asyncio.to_thread(lire_articles, articles, datetime.now(timezone.utc).date())
        if len(articles) < PAR_PAGE:
            return


async def relire_les_pages(offres: list, corps: str) -> list:
    """Ouvre chaque annonce d'un site relais qui garde ses archives en liste : il date ses articles, et la date limite est dans le texte.

    `corps` : motif dont le groupe 1 est l'article, sans les « autres publications » qui citent d'autres dates. Une annonce close, ou parue
    depuis plus de trente jours sans date limite, est laissée. `vu_le` porte la parution : la liste la montrerait encore dans six mois, donc
    « vue ce matin » ne prouve rien, et la base ferait repartir ses 45 jours à chaque passage.
    """
    jour, out = datetime.now(timezone.utc).date(), []
    for o in offres:
        await asyncio.sleep(0.5)
        r = await _page(o["url"], 20.0)
        paru = re.search(r'"datePublished":\s*"(20\d\d-\d\d-\d\d)|article:published_time" content="(20\d\d-\d\d-\d\d)', r.text)
        if r.status_code != 200 or not paru:
            continue
        paru_le = paru[1] or paru[2]
        lignes = _lignes_de_flux(m[1]) if (m := re.search(corps, r.text, re.S)) else ""
        texte = _a_plat(lignes)
        fin = _echeance_de_loffre(o["titre"], "") or _echeance_du_corps(o["titre"], texte, date.fromisoformat(paru_le))
        if fin < jour.isoformat() if fin else paru_le < (jour - timedelta(days=_JOURS_DU_RELAIS)).isoformat():
            continue
        exiges = so.pays_exiges(texte, corps=True)[0]
        out.append({**o, "date": paru_le, "deadline_iso": fin, "conditions": fiches.faire(o["titre"], lignes, jour),
                    **({} if fin else {"vu_le": paru_le}), **({"eligibles": ",".join(sorted(exiges))} if exiges else {})})
    return out


async def fetch_cartes(url: str, carte: str, champs: dict) -> list:
    """Une liste dont le titre n'est pas dans le lien : on lit la carte, champ par champ.

    `carte` : ce qui ouvre chaque carte. `champs` : {notre champ: motif, groupe 1}. `titre` et `url` sont obligatoires ; `lieu` donne
    le pays et la ville ; `fin` la date limite. Une carte close est laissée : ces listes gardent leurs archives sur vingt pages.
    """
    try:
        r = await _page(url, 20.0)
        if r.status_code != 200:
            return []
        jour, out = datetime.now(timezone.utc).date().isoformat(), []
        for bloc in re.split(carte, r.text)[1:]:
            lu = {k: _texte_de_flux(m[1]) for k, motif in champs.items() if (m := re.search(motif, bloc, re.S))}
            if len(lu.get("titre", "")) < 6 or not lu.get("url"):
                continue
            fin = next((d.isoformat() for d in _lit_dates_limite(lu.get("fin", ""))), "")
            if fin and fin < jour:
                continue
            lieu = lu.get("lieu", "").strip(" ,")
            out.append({"titre": lu["titre"][:180], "url": urljoin(url, lu["url"]), "resume": lieu, "date": "", "deadline_iso": fin,
                        "pays": (so.pays_dans(lieu, phrase=False) or [""])[0]})
        return out[:30]
    except Exception as e:
        logger.warning(f"[cartes] {url}: {type(e).__name__} {e}")
        return []


async def fetch_odoo(plan: str, limite: int = 8) -> list:
    """Les dernières annonces d'un site Odoo : le plan du site les nomme, chaque page porte sa date de clôture.

    La liste (`/jobs`) mêle 100 postes ouverts et clos sans le dire ; la page, elle, compte les jours jusqu'à `data-end-time`. Le numéro
    qui finit l'adresse croît avec le temps : les plus grands sont les plus récents. Sans date, l'annonce est ancienne, et on la laisse.
    """
    try:
        r = await _page(plan, 20.0)
        numeros = {int(n): u for u, n in re.findall(r"<loc>([^<]+/jobs/(?!detail/|apply/)[^</]+-(\d+))</loc>", r.text)} if r.status_code == 200 else {}
        jour, out = datetime.now(timezone.utc), []
        for n in sorted(numeros, reverse=True)[:limite]:
            await asyncio.sleep(0.5)
            page = await _page(numeros[n], 20.0)
            fin = re.search(r'data-end-time="(\d{9,11})"', page.text)
            titre = re.search(r"<h1[^>]*>(.*?)</h1>|<title>(.*?)(?:\||</title>)", page.text, re.S)
            if page.status_code != 200 or not fin or not titre or int(fin[1]) < jour.timestamp():
                continue
            corps = _lignes_de_flux(re.sub(r"^.*?itemprop=\"description\"[^>]*>", "", page.text, count=1, flags=re.S))[:6000]
            lieu = ", ".join(_texte_de_flux(x) for x in re.findall(r'itemprop="address(?:Locality|Country)">([^<]+)<', page.text)[:2])
            nom = _texte_de_flux(titre[1] or titre[2]).replace("_", " ")
            out.append({"titre": nom[:180], "url": numeros[n], "resume": f"{lieu}. {_a_plat(corps)}"[:300], "date": "",
                        "deadline_iso": datetime.fromtimestamp(int(fin[1]), timezone.utc).date().isoformat(),
                        "pays": (so.pays_dans(lieu, phrase=False) or [""])[0],
                        "conditions": fiches.faire(nom, corps, jour.date())})
        return out
    except Exception as e:
        logger.warning(f"[odoo] {plan}: {type(e).__name__} {e}")
        return []


def _json_champ(obj, chemin: str):
    """Descend un chemin pointé dans un objet JSON : « media.0 », « type.name », « titre ».

    Ajouté le 18/12/2026 pour l'ANIP, dont chaque offre porte son avis officiel dans
    `media[0]` et non dans un champ plat. Une clé sans point se comporte exactement
    comme avant — l'ancien appel reste l'ancien appel.
    """
    cur = obj
    for part in str(chemin or "").split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
        if cur is None:
            return None
    return cur


# Le coût, tel que FUN-MOOC et ReliefWeb l'écrivent. Dit en français, il sert à la fois au modèle
# et à la personne qui a demandé du gratuit.
_COUTS = {"free": "gratuit", "paid": "payant", "fee-based": "payant"}


async def fetch_json_listing(url: str, chemin: str, champs: dict,
                             base_liens: str = "", titre_min: int = 15,
                             admis: dict | None = None, limite: int = 40) -> list:
    """Lit un catalogue exposé en JSON (API publique) et le ramène au format commun.

    Ajouté le 13/12/2026 pour FUN-MOOC, qui construit sa page en JavaScript mais publie
    une API ouverte. Sans ce lecteur, un catalogue entier de formations francophones
    gratuites restait invisible — alors qu'il suffisait de demander au bon endroit.

    `chemin` : la clé qui porte la liste dans la réponse (« objects », « results », « data »…).
    `champs` : la correspondance {notre_champ: clé_de_la_source}, chemin pointé accepté.
    `base_liens` : préfixe des liens RELATIFS quand l'API et le site public ne sont pas sur
        le même domaine (apiportail.anip.bj sert les données, anip.bj reçoit les visiteurs).
        Vide = l'hôte de l'API, comme avant.
    `titre_min` : longueur minimale du titre. 15 par défaut, parce qu'un catalogue de
        formations sert des libellés longs et que les titres courts y sont du bruit. Une
        source d'EMPLOIS officielle n'a pas ce bruit : « COMPTABLE » est un vrai poste.
    `admis` : {clé_de_la_source: valeurs acceptées}, pour écarter ce que la source dit clos.
    `champs["faits"]` : clés dont la valeur ouvre le résumé (coût, durée, organisme).
    """
    try:
        r = await _page(url, 20.0)
        if r.status_code != 200:
            return []
        if len(r.content) > _FLUX_MAX_OCTETS:          # même garde-fou que les flux XML
            logger.warning("[json] %s ignoré : %d octets", url, len(r.content))
            return []
        data = r.json()
    except Exception as e:
        logger.warning(f"[json] {url}: {e}")
        return []
    brut = data.get(chemin) if isinstance(data, dict) else data
    if not isinstance(brut, list):
        return []
    out, vus = [], set()
    for o in brut[:limite]:
        if not isinstance(o, dict) or any(_json_champ(o, c) not in v for c, v in (admis or {}).items()):
            continue
        titre = _texte_de_flux(_json_champ(o, champs.get("titre", "title")))
        lien = str(_json_champ(o, champs.get("url", "url")) or "").strip()
        if lien and not lien.startswith("http"):
            # `urljoin`, pas un collage : le précédent perdait la barre du début et donnait
            # « www.fun-mooc.frfr/cours/… », un lien mort, du 13 au 24/12/2026.
            lien = urljoin(base_liens or url, "/" + lien.lstrip("/"))
        if len(titre) < titre_min or not lien or lien in vus:
            continue
        vus.add(lien)
        resume = _texte_de_flux(_json_champ(o, champs.get("resume", "introduction")))
        faits = [_COUTS.get(str(f), str(f)) for c in champs.get("faits", ()) if (f := _json_champ(o, c))]
        resume = " · ".join([*faits, resume] if resume else faits)
        out.append({"titre": titre[:160], "url": lien,
                    "resume": resume[:300].strip(), "date": ""})
    return out

async def _corps(url: str, delai: float = 30.0) -> str:
    """Le corps d'une source officielle, "" si elle refuse ou dépasse la taille admise."""
    r = await _page(url, delai)
    if r.status_code != 200 or len(r.content) > _FLUX_MAX_OCTETS:
        logger.warning(f"[officiel] {url[:80]} : HTTP {r.status_code}, {len(r.content)} octets")
        return ""
    return r.text


def _pays_du_plan(offres: list, s: dict) -> list:
    """Le pays d'une annonce lue dans un plan de site.

    Un site national publie chez lui : « téléconseiller France » sur un site malgache est un
    poste à Antananarivo. Et quand l'adresse FINIT par le pays (`pays_en_fin`), le dernier nommé
    est le bon : « store manager san jose united states » n'est pas au Costa Rica.
    """
    for o in offres:
        if s.get("pays"):
            o["pays"] = s["pays"]
        elif s.get("pays_en_fin"):
            o["pays"] = (so.pays_dans(o["titre"], phrase=False) or [""])[-1]
        if s.get("region") and not o.get("pays"):
            o["resume"] = s["region"]
    return offres


_LECTEURS_SIMPLES = {"unicef": so.lire_unicef, "nhs": so.lire_nhs, "unvacancies": so.lire_unvacancies, "pass": france.lire_pass, "service_public": france.lire_service_public}


async def lire_source(s: dict) -> list:
    """Lit UNE source du catalogue avec le bon lecteur, au format commun.

    Le seul endroit qui associe un `kind` à son lecteur. Ce choix était recopié six fois (la
    collecte, `/formations`, trois sondes) et une copie oubliait `base_liens` et `titre_min` :
    la sonde d'éligibilité lisait l'ANIP autrement que la production.
    """
    url, kind = s["url"], s.get("kind") or "rss"
    if kind == "rss":
        return [o for o in await fetch_rss(url) if not s.get("motif") or re.search(s["motif"], o["url"])]
    if kind == "html":
        # Les options ne sont passées que si elles servent.
        lues = await fetch_html_listing(url, s["motif"], **{k: s[k] for k in ("requete", "garde_requete", "titre_adresse", "ailleurs")
                                                            if s.get(k)})
        return await relire_les_pages(lues, s["corps"]) if s.get("corps") else lues
    if kind == "json":
        return await fetch_json_listing(url, s.get("chemin", "objects"), s.get("champs", {}),
                                        base_liens=s.get("base_liens", ""),
                                        titre_min=int(s.get("titre_min", 15)),
                                        admis=s.get("admis"), limite=int(s.get("limite", 40)))
    if kind == "cartes":
        return await fetch_cartes(url, s["carte"], s["champs"])
    if kind == "odoo":
        return await fetch_odoo(url)
    if kind == "archives":                     # trois jours : une collecte manquée se rattrape toute seule le lendemain
        return [o async for page in lire_archives(url, datetime.now(timezone.utc).date() - timedelta(days=3), 1.0) for o in page]
    try:
        brut = await _corps(url)
        if not brut:
            return []
        if kind == "onu":
            return so.lire_onu(brut)
        if kind == "sitemap":
            return _pays_du_plan(so.lire_plan_du_site(brut, s["motif"], int(s.get("limite", 0))), s)
        if kind in _LECTEURS_SIMPLES:
            return _LECTEURS_SIMPLES[kind](brut)
        data = json.loads(brut)
        if kind == "campusbourses":
            return so.lire_campusbourses(data)
        if kind == "oracle":
            hote = urlparse(url)
            lues = so.lire_oracle(data, f"{hote.scheme}://{hote.netloc}", s["site"])
            # Une banque ou un opérateur emploie dans chaque pays des gens du pays : ce n'est pas un poste international ouvert à tous.
            return [{**o, "officiel": 0, "scope": "both"} for o in lues] if s.get("prive") else lues
    except Exception as e:                      # une source qui change de forme n'arrête pas la collecte
        logger.warning(f"[officiel] {url[:80]} : {type(e).__name__} {e}")
        return []
    raise ValueError(f"lecteur inconnu : {kind}")


DE_FRONT = 12
DELAI_SOURCE_S = 90


async def lire_de_front(sources: list):
    """Lit les sources à plusieurs et rend (source, offres) dès que chacune a fini.

    L'une après l'autre, les 171 sources attendaient 231 secondes de réponses ; douze de front, 42 secondes
    (26/12/2026, mémoire et temps de réponse du bot inchangés). Un même site ne reçoit qu'une demande à la
    fois : Jobicy sert 19 de nos sources, et dix-neuf demandes d'un coup nous feraient fermer la porte.
    """
    places, sites = asyncio.Semaphore(DE_FRONT), defaultdict(asyncio.Lock)

    async def _une(s: dict) -> tuple:
        async with sites[urlparse(s["url"]).netloc], places:
            try:
                return s, await asyncio.wait_for(lire_source(s), DELAI_SOURCE_S)
            except Exception as e:               # une source en défaut ne prive pas des cent soixante-dix autres
                logger.warning(f"[collecte] {s['url'][:80]} : {type(e).__name__} {e}")
                return s, []
    for fini in asyncio.as_completed([_une(s) for s in sources]):
        yield await fini


# Ce que l'annonce hérite de sa source quand elle ne le dit pas elle-même.
_FAITS_DE_SOURCE = ("officiel", "national", "pays", "organisme", "eligibles", "tous_domaines")


_RE_ROSTER = re.compile(r"\b(?:global|roster|worldwide|international internship)\b", re.I)


def _pays_ecrit_ailleurs(it: dict, meta: dict) -> str:
    """Le pays d'un poste, quand ni le titre ni le nom du site ne le disent.

    1 726 postes sur 5 386 n'en avaient aucun (26/12/2026) : un poste de Tunis, d'Abidjan ou de Belgrade passait donc
    pour ouvert à une personne qui avait répondu « Bénin ». Il était pourtant écrit : dans un champ (« Country: Kenya »),
    dans l'adresse (« /cote-d-ivoire/ »), ou dans la phrase qui résume un poste de l'ONU.
    """
    resume, url = str(it.get("resume") or ""), str(it.get("url") or "")
    if m := re.match(r"\s*(?:Country|Pays)\s*:\s*(.{3,60}?)(?:\s+Organi[sz]ation\b|\n|$)", resume):
        return (so.pays_dans(m.group(1), phrase=False) or [""])[0]
    for bout in unquote(urlparse(url).path).split("/"):
        if bout and (iso := so.iso_dans_une_adresse(bout.replace("-", " "))):
            return iso
    if "unvacancies.org" in url:               # deux pays nommés : on ne choisit pas à la place de l'annonce
        nommes = so.pays_dans(resume, phrase=False)
        return nommes[0] if len(nommes) == 1 else ""
    return "" if _RE_ROSTER.search(str(it.get("titre") or "")) else str(meta.get("pays_defaut") or "")


# La carte d'un site tient souvent en une ligne, tout collé : « EXCLUSIF Niveau BAC+5 Énergie / Mines CEDEAO (WAPP) recrute un Consultant
# 19 janv. 2027 0 Voir plus ». La date limite y est écrite, et personne ne la lisait : une annonce close la veille restait servie.
_FIN_DE_CARTE = re.compile(r"\s+(?:(\d{1,2}\s+[^\W\d]{3,9}\.?\s+20\d\d)|Non spécifié)?\s*\d*\s*Voir plus\s*$", re.I)
_AVANT_LE = re.compile(r"\s*[,(]\s*avant le ((?:1er|\d{1,2})\s+[^\W\d]{3,9}\.?\s+20\d\d)\s*\)?\s*$", re.I)
_ETIQUETTES_DE_CARTE = re.compile(r"^(?:(?:EXCLUSIF|International|Multiple|Non Précisé|DOCTORAT|Niveau (?:BAC(?:\s?\+\s?\d)?|BEPC|CEP|CAP))\s+)+(?=\S.*\brecrut)", re.I)


# Emplois Bénin met le secteur devant l'employeur : « Santé CHUD-O recrute 14 agents ». Il aide à trouver l'annonce, pas à lire son titre.
_SECTEUR_DE_CARTE = re.compile(r"^(Autres Arts / Culture / Média|[\w-]+(?: / [\w-]+)+|Gestion de projet|Entrepreneuriat|Informatique|[ée]lectromécanique|Santé)\s+(?=\S.*\brecrut)", re.I)


# emploitogo.info colle la clôture au titre : « Orabank Bénin recrute-08/01/2027 (02 postes) ». Le 1er janvier 2027, quatre annonces closes s'affichaient
# encore, leur date sous les yeux du visiteur. Sur les 8 992 offres ouvertes ce jour-là, dix-huit titres ont cette forme, tous de ce site, et les
# quatre dont on connaissait la clôture par ailleurs la confirment. Collée, sans espace, en fin de titre : « Session du 08/01/2027 » n'en est pas une.
_DATE_COLLEE = re.compile(r"(?<=[^\W\d_)])\)?-(\d{2}/\d{2}/20\d{2})(?=\s*(?:\([^()]*\)\s*)?$)")

# Ce que la mise en page d'un site colle au titre, et qui n'est pas du métier. Relevé sur ces mêmes 8 992 titres : ce qui se répète en tête ou en queue.
_COLLES = tuple((re.compile(motif), par) for motif, par in (
    (r"^(?:(CDD|CDI|Stage|Freelance|Int[ée]rim|Consultance)\s+)?SIRA AI · 1 clic\s+(?=\S)", ""),                                     # yaemploi-ici.com
    (r"^(?:CDD|CDI)\s+(?=[^\W\d_].{10,} · )", ""),
    (r"^(?:\S{1,3}\s+)?À la une\s+(?:Nouveau\s+)?(?:Temps (?:complet|partiel)|Temporaire|Consultance|Freelance|CDD|CDI|Stage)\s+(?=\S)", ""),     # minajobs.net
    (r"\s+(?:(?:National|International)\s+)?Il y a \d+\W*(?:\w+\W*)?$", ""),
    (r"\s+–\s+Session 20\d\d/20\d\d(?=\)|$)", ""),                                                                                 # concoursn.com, sur des emplois
    (r"^Submit CVs?\s+[–-]\s+(?=\S)", ""), (r"^Republication\s+(?=\S)", "")))                                                      # jobsinnigeria, mediacongo
# La référence de mediacongo (« Comptable OEM45427 ») reste : elle seule distingue deux postes du même nom.
# « Agent d'accueil Institut français · Abidjan, Côte d'Ivoire L'Institut français de Côte d'Ivoire recrute… » : après le lieu commence la description.
_PAYS_DE_CARTE = (r"(?:Mali|S[ée]n[ée]gal|C[ôo]te d['’ ]Ivoire|Burkina Faso|Niger|B[ée]nin|Togo|Guin[ée]e(?:[- ]Bissau| [ÉEée]quatoriale)?|Cameroun|Gabon|Tchad|Mauritanie|"
                  r"Congo|RDC|Madagascar|Rwanda|Burundi|Centrafrique|Maroc|Tunisie|Alg[ée]rie|France)")
_LIEU_DE_CARTE = re.compile(rf"^(.{{4,160}}? · [^·]{{2,80}}?\b{_PAYS_DE_CARTE}(?:\s*,\s*{_PAYS_DE_CARTE})*+)\b[ .,]+(\S.*)$", re.I)
# « Programme Support Officer – OIM Cameroun, Yaoundé OIM - Organisation internationale… » : le sigle revient, suivi de son nom en entier.
_SIGLE_REPETE = re.compile(r"^(.*\b([A-ZÉ]{3,10})\b.*?)\s+\2\s+[-–]\s+\S.*$")


def sans_etiquettes(titre: str) -> tuple:
    """(titre sans ce que le site y a collé, ce qu'on en a retiré et qui décrit le poste)."""
    avant = t = str(titre or "")
    contrat = re.match(r"(?:CDD|CDI)(?=\s)", t)
    for motif, par in _COLLES:
        t = motif.sub(par, t)
    reste = f"{contrat.group(0)}. " if contrat and t != avant else ""
    if m := _LIEU_DE_CARTE.match(t):
        t, reste = m.group(1), reste + m.group(2)
    if "À la une" in avant and (m := _SIGLE_REPETE.match(t)):
        t = m.group(1)
    return t.strip(), reste.strip()


def lire_la_carte(titre: str, url: str) -> tuple:
    """(titre lisible, date limite en ISO ou "", secteur ou ""). Sert à la collecte, et à relire ce qui est déjà en base."""
    t, fin = titre_de_carte(reparer(titre))
    if m := _DATE_COLLEE.search(t):
        lues = _lit_dates_limite(m.group(1))
        t, fin = (t[:m.start(1) - 1] + t[m.end(1):]).strip(), fin or (lues[0].isoformat() if lues else "")
    t = sans_etiquettes(t)[0] or t
    if "emploisbenin.bj" in str(url) and (m := _SECTEUR_DE_CARTE.match(_ETIQUETTES_DE_CARTE.sub("", t))):
        return m.string[m.end():], fin, m.group(1)
    return t, fin, ""


def titre_de_carte(titre: str) -> tuple:
    """(titre sans étiquettes ni date, date limite en ISO ou "")."""
    t = re.sub(r"\s+", " ", str(titre or "")).strip()
    for motif in (_FIN_DE_CARTE, _AVANT_LE):
        if m := motif.search(t):
            lues = _lit_dates_limite(m.group(1)) if m.group(1) else []
            return _ETIQUETTES_DE_CARTE.sub("", t[:m.start()]).strip(), lues[0].isoformat() if lues else ""
    return t, ""


# Un site d'emploi publie aussi des stages et du volontariat, et tout arrivait rangé en « emploi » : qui cherchait un stage ne les voyait pas.
_POUR_STAGIAIRES = re.compile(r"\bstagiaires?\b|^(?:(?:offres?|programmes?|avis|opportunites?) d[e'] ?|candidatures? . programme de )?stages?\b|\bstage (?:professionnel|academique|remunere)|\binternships?\b|\bintern\b|"
                            r"(?<!management )(?<!graduate )\btraineeships?\b")
_ENCADRE_DES_STAGIAIRES = re.compile(r"\b(?:encadr\w*|responsable|chargee?|gestionnaire|coordinat\w*|formateur|suivi)\b[^,:]{0,30}\b(?:stagiaires?|stages?|interns?|internships?)\b|"
                                      r"\bmanagers?, intern programs?\b")


def nature(titre: str, url: str) -> str:
    """« stage », « alternance », « benevolat », « bourse » quand l'annonce le dit, "" sinon. Le titre d'abord ; l'adresse quand le site y range ses annonces."""
    if genres.est(genres.GENRES["alternance"], titre):
        return "alternance"
    t = so.plie(titre)
    if re.search(r"\bprogrammes? de bourses?\b|^bourses?\b", t):
        return "bourse"
    if _POUR_STAGIAIRES.search(t) and not _ENCADRE_DES_STAGIAIRES.search(t):
        return "stage"
    if "/stages/" in url:
        return "stage"
    return "benevolat" if "/volontaires/" in url else ""


# Les sites de bourses publient aussi des embauches et des stages. Le 31/12/2026, sur 2 219 annonces rangées en « Bourses », on trouvait le recrutement
# de Coronation, celui de Sundry Foods et une centaine de stages : qui cherche du travail ne les voyait pas, qui cherche une bourse les voyait pour rien.
_BOURSE_DITE = re.compile(r"\b(?:scholarships?|scholars?|bourses?|bursar(?:y|ies)|fellowships?|fellows?|studentships?|grants?|awards?|prizes?|exchange|"
                          r"summer schools?|competitions?|challenge|mentorship|volunteer\w*|ambassadors?)\b")
_ETUDES_DITES = re.compile(r"\b(?:ph\.? ?d|d\.? ?phil|(?:pre)?doctora\w*|doctorant\w*|dokto\w*|esr\b|early[- ]stage|msca|marie curie|masters?|msc|mba|students?|"
                           r"thes[ie]s?|theses|tuition|degrees?|courses?|training|certificat\w*)\b")
_EMBAUCHE = re.compile(r"\b(?:(?:management|graduate|technical|sales|engineer(?:ing)?|associate) (?:\w+ ){0,2}train(?:ee|eeship)s?|train(?:ee|eeship)s? (?:program|scheme|recruit)\w*|"
                       r"graduate (?:recruit|scheme|development program|analyst)\w*|early careers? program\w*|research analyst program\w*|young (?:\w+ )?professionals? program\w*|junior professional officers?|"
                       r"(?:global|management) (?:graduate|management|development) program\w*|entry[- ]level (?:job|graduate)\w*)")
_PROGRAMME_DE_DIPLOMES = re.compile(r"\bgraduate (?:\w+ )?(?:program\w*|academy)\b")
_PAIE_DITE = re.compile(r"\bjobs?\b|\bcareers?\b|\brecruit\w*|\bearn\b|\bsalary\b|\bfor (?:\w+ ){0,5}graduates\b")
_POSTE_DIT = re.compile(r"\b(?:professors?|professeure?s?|lecturers?|lectureships?|technicians?|research (?:assistants?|associates?|engineers?|scientists?|managers?)|"
                        r"(?:project|program\w*|communications?|laboratory|finance|hr|data|operations|policy|country|regional) (?:managers?|officers?|coordinators?|analysts?|specialists?|assistants?)|"
                        r"\w+ jobs? (?:20\d\d|opportunit\w*|in\b)|jobs 20\d\d|summer jobs program|is (?:now )?(?:recruiting|hiring)|recruitment 20\d\d|vacanc(?:y|ies)|work contract|international staff|consultants?)\b")
# « Chargé de mission, programme de bourses H/F », « Bourse de l'emploi : 221 postes à pourvoir » : on y est embauché.
_ON_Y_EMBAUCHE = re.compile(r"\b(?:h ?/ ?f|f ?/ ?h|(?:bourse|foire|salon) de l'emploi|job fair)\b")
_PAS_UNE_EMBAUCHE = re.compile(r"\bsap young\b|\bstudy program|\buniversit(?:y|ies)\b.{0,30}\bgraduate program|\bfully funded\b")


def nature_dite(titre: str) -> str:
    """« stage » ou « emploi » quand une annonce rangée en bourse dit dans son titre que c'en est un, "" au moindre mot de bourse ou d'études.

    Le NOM du programme tranche, avant les deux points : « Gilman Scholarship 2027: Study or Intern Abroad » reste une bourse."""
    t = so.plie(titre).replace("’", "'")
    nom = re.split(r"\s*[:|]\s| [–-] ", t, maxsplit=1)[0]
    if _ON_Y_EMBAUCHE.search(t) and not _ETUDES_DITES.search(t):
        return "stage" if _POUR_STAGIAIRES.search(nom) and not _ENCADRE_DES_STAGIAIRES.search(t) else "emploi"
    if _BOURSE_DITE.search(nom):
        return ""
    if _POUR_STAGIAIRES.search(nom) and not _ENCADRE_DES_STAGIAIRES.search(t):
        return "stage"
    if _PAS_UNE_EMBAUCHE.search(t):
        return ""
    if _EMBAUCHE.search(nom) or (_PROGRAMME_DE_DIPLOMES.search(nom) and _PAIE_DITE.search(t)):
        return "emploi"
    return "emploi" if _POSTE_DIT.search(nom) and not _BOURSE_DITE.search(t) and not _ETUDES_DITES.search(t) else ""


def type_dit(genre: str, titre: str, url: str) -> str:
    """Le rayon d'une annonce : celui de la source, sauf quand le titre en nomme un autre. La même règle à l'entrée et pour ce qui est déjà en base."""
    if genre == "emploi":
        return nature(titre, url) or genre
    return (nature_dite(titre) or genre) if genre in ("bourse", "fellowship") else genre


def _enrichit(it: dict, meta: dict) -> dict:
    if meta.get("titre_sans"):
        it["titre"] = re.sub(meta["titre_sans"], "", str(it.get("titre") or "")).strip()
    if not it.get("resume"):                                     # la description restée dans le titre garde sa place, à côté
        it["resume"] = sans_etiquettes(reparer(it.get("titre")))[1]
    it["resume"] = reparer(it["resume"])
    it["titre"], fin, secteur = lire_la_carte(it.get("titre"), it.get("url"))
    it["type"] = type_dit(it.get("type") or meta.get("type") or "bourse", it["titre"], str(it.get("url") or ""))
    if fin and not it.get("deadline_iso"):
        it["deadline_iso"] = fin
    if secteur:
        it["resume"] = f"Secteur : {secteur}. {it.get('resume') or ''}".strip()
    it.setdefault("scope", meta.get("scope", "both"))
    for k in _FAITS_DE_SOURCE:
        if meta.get(k) and it.get(k) in (None, ""):      # un 0 est une réponse : « pas national »
            it[k] = meta[k]
    if it.get("pays"):
        return it
    if meta.get("scope") == "local":           # « local », dans le catalogue, veut dire : au Bénin
        it["pays"] = "bj"
        return it
    titre, url = str(it.get("titre") or ""), str(it.get("url") or "")
    if meta.get("pays_adresse") and it["type"] != "bourse":        # « Expertise France recrute… au Gabon » n'est pas en France
        it["pays"] = _pays_ecrit_ailleurs(it, meta)
        return it
    if meta.get("titre_adresse"):              # le lieu est resté dans la carte, pas dans l'adresse
        titre += " | " + str(it.get("resume") or "")
    poste = it["type"] in pertinence.POSTES
    # Les organismes mettent la ville dans le titre ou dans l'adresse de l'annonce.
    lieu = f"{titre} | " + (unquote(urlparse(url).path).replace("-", " ") if it.get("officiel") else "")
    it["pays"] = ((so.pays_dans(lieu, phrase=False) or [""])[0]
                  or ((so.pays_du_site(url) or _pays_ecrit_ailleurs(it, meta)) if poste
                      else so.iso_nationalite(titre) if it.get("officiel") else ""))
    return it


def a_ranger(offres: list, meta: dict) -> list:
    """Ce qu'une source du catalogue vient de rendre, prêt pour la base : sans les pages qui ne sont pas des offres, et sans l'annonce nationale dont on
    ignore le pays. « Enseignant de philosophie », publié par un ministère pour une école à l'étranger, ne dit pas à la personne où elle irait."""
    gardees = [_enrichit(it, meta) for it in offres if not pertinence.pas_une_offre(it.get("titre", ""), it.get("url", ""))
               and not (meta.get("sauf") and re.search(meta["sauf"], it.get("titre", "")))]
    return [it for it in gardees if not it.get("national") or it.get("pays") or it.get("eligibles")]


# ---------- Sources d'emplois structurées (APIs open data) ----------
async def fetch_arbeitnow() -> list:
    """Job board ouvert (EU/tech, sans clé API). https://www.arbeitnow.com/api/job-board-api"""
    try:
        r = await http().get("https://www.arbeitnow.com/api/job-board-api",
                             headers={"User-Agent": _BROWSER_UA}, timeout=15.0, follow_redirects=True)
        if r.status_code != 200:
            return []
        out = []
        for j in (r.json().get("data") or [])[:40]:
            titre = (j.get("title") or "").strip()
            url = (j.get("url") or "").strip()
            comp = (j.get("company_name") or "").strip()
            desc = re.sub("<[^>]+>", " ", j.get("description") or "")
            desc = re.sub(r"\s+", " ", desc).strip()[:300]
            tags = ", ".join((j.get("tags") or [])[:5])
            if titre and url:
                out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": url,
                            "resume": (desc or tags)[:300], "type": "emploi", "date": ""})
        return out
    except Exception as e:
        logger.error(f"arbeitnow: {e}")
        return []

async def fetch_remoteok() -> list:
    """RemoteOK · offres 100% télétravail, international, sans clé API. https://remoteok.com/api
    Pertinent pour un candidat local qui veut travailler pour l'étranger sans partir (scope=both)."""
    try:
        r = await http().get("https://remoteok.com/api", headers={"User-Agent": _BROWSER_UA},
                             timeout=15.0, follow_redirects=True)
        if r.status_code != 200:
            return []
        data = r.json()
        out = []
        for j in (data if isinstance(data, list) else [])[:60]:
            if not isinstance(j, dict) or not j.get("position"):
                continue  # le 1er élément est une mention légale, pas une offre
            titre = (j.get("position") or "").strip()
            comp = (j.get("company") or "").strip()
            url = (j.get("url") or j.get("apply_url") or "").strip()
            desc = re.sub("<[^>]+>", " ", j.get("description") or "")
            desc = re.sub(r"\s+", " ", desc).strip()[:300]
            tags = ", ".join((j.get("tags") or [])[:5])
            if titre and url:
                out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": url,
                            "resume": (desc or tags)[:300], "type": "emploi", "scope": "both",
                            "date": (j.get("date") or "")[:10]})
        return out[:30]
    except Exception as e:
        logger.error(f"remoteok: {e}")
        return []

async def fetch_remotive() -> list:
    """Remotive · offres télétravail (tech & non-tech), sans clé API. https://remotive.com/api/remote-jobs"""
    try:
        r = await http().get("https://remotive.com/api/remote-jobs", params={"limit": 40},
                             headers={"User-Agent": _BROWSER_UA}, timeout=15.0, follow_redirects=True)
        if r.status_code != 200:
            return []
        out = []
        for j in (r.json().get("jobs") or [])[:40]:
            titre = (j.get("title") or "").strip()
            comp = (j.get("company_name") or "").strip()
            url = (j.get("url") or "").strip()
            desc = re.sub("<[^>]+>", " ", j.get("description") or "")
            desc = re.sub(r"\s+", " ", desc).strip()[:300]
            if titre and url:
                out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": url,
                            "resume": desc, "type": "emploi", "scope": "both",
                            "date": (j.get("publication_date") or "")[:10]})
        return out
    except Exception as e:
        logger.error(f"remotive: {e}")
        return []

async def fetch_jobicy() -> list:
    """Jobicy · offres télétravail internationales, sans clé API. https://jobicy.com/api/v2/remote-jobs"""
    try:
        r = await http().get("https://jobicy.com/api/v2/remote-jobs", params={"count": 40},
                             headers={"User-Agent": _BROWSER_UA}, timeout=15.0, follow_redirects=True)
        if r.status_code != 200:
            return []
        out = []
        for j in (r.json().get("jobs") or [])[:40]:
            titre = (j.get("jobTitle") or "").strip()
            comp = (j.get("companyName") or "").strip()
            url = (j.get("url") or "").strip()
            desc = re.sub("<[^>]+>", " ", j.get("jobExcerpt") or j.get("jobDescription") or "")
            desc = re.sub(r"\s+", " ", desc).strip()[:300]
            if titre and url:
                out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": url,
                            "resume": desc, "type": "emploi", "scope": "both",
                            "date": (j.get("pubDate") or "")[:10]})
        return out
    except Exception as e:
        logger.error(f"jobicy: {e}")
        return []

async def fetch_himalayas() -> list:
    """Himalayas · offres 100% télétravail (international), sans clé API. https://himalayas.app/jobs/api"""
    try:
        r = await http().get("https://himalayas.app/jobs/api", params={"limit": 40},
                             headers={"User-Agent": _BROWSER_UA}, timeout=15.0, follow_redirects=True)
        if r.status_code != 200:
            return []
        out = []
        for j in (r.json().get("jobs") or [])[:40]:
            titre = (j.get("title") or "").strip()
            comp = (j.get("companyName") or "").strip()
            url = (j.get("applicationLink") or j.get("guid") or "").strip()
            desc = re.sub("<[^>]+>", " ", j.get("excerpt") or j.get("description") or "")
            desc = re.sub(r"\s+", " ", desc).strip()[:300]
            if titre and url:
                out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": url,
                            "resume": desc, "type": "emploi", "scope": "both", "date": ""})
        return out
    except Exception as e:
        logger.error(f"himalayas: {e}")
        return []

async def fetch_themuse(pages: int = 1) -> list:
    """The Muse · offres (US/EU, tech & non-tech), API publique sans clé. https://www.themuse.com/api/public/jobs"""
    out = []
    try:
        for page in range(max(1, pages)):
            r = await http().get("https://www.themuse.com/api/public/jobs", params={"page": page},
                                 headers={"User-Agent": _BROWSER_UA}, timeout=15.0, follow_redirects=True)
            if r.status_code != 200:
                break
            for j in (r.json().get("results") or [])[:40]:
                titre = (j.get("name") or "").strip()
                comp = ((j.get("company") or {}).get("name") or "").strip()
                url = ((j.get("refs") or {}).get("landing_page") or "").strip()
                locs = ", ".join(l.get("name", "") for l in (j.get("locations") or [])[:2])
                desc = re.sub("<[^>]+>", " ", j.get("contents") or "")
                desc = re.sub(r"\s+", " ", desc).strip()[:280]
                if titre and url:
                    out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": url,
                                "resume": (f"{locs} · " if locs else "") + desc, "type": "emploi",
                                "scope": "both", "date": (j.get("publication_date") or "")[:10]})
        return out
    except Exception as e:
        logger.error(f"themuse: {e}")
        return out

async def _reliefweb(ressource: str, corps: dict) -> list:
    """Interroge l'API ReliefWeb. Sans appname approuvé, aucun appel n'est émis."""
    # Le .strip() est refait ici : la garde ne doit pas dépendre d'un nettoyage fait ailleurs.
    # Un appname réduit à des espaces est un appname absent, pas une raison d'appeler à blanc.
    appname = (RELIEFWEB_APPNAME or "").strip()
    if not appname:
        return []
    r = await http().post(f"https://api.reliefweb.int/v2/{ressource}", params={"appname": appname}, json=corps,
                          headers={"User-Agent": _BROWSER_UA}, timeout=20.0, follow_redirects=True)
    pannes.noter("ReliefWeb", r.status_code, "Les offres et formations des ONG ne sont plus collectées. "
                 "Vérifie `RELIEFWEB_APPNAME` dans le `.env`.")
    if r.status_code != 200:
        logger.warning(f"reliefweb {ressource}: HTTP {r.status_code}")
        return []
    return [d.get("fields") or {} for d in (r.json().get("data") or [])]


async def fetch_reliefweb_formations() -> list:
    """Les formations de ReliefWeb : humanitaire, eau, santé, climat. https://api.reliefweb.int/v2/training

    Un même cours proposé à six dates revient six fois avec six adresses : on garde la première.
    """
    try:
        vus, out = set(), []
        for f in await _reliefweb("training", {
                "fields": {"include": ["title", "url_alias", "date.created", "date.registration",
                                       "source.name", "country.name", "format.name", "cost"]},
                "sort": ["date.created:desc"], "limit": 200}):
            titre, url = (f.get("title") or "").strip(), (f.get("url_alias") or "").strip()
            if not (titre and url) or rt._plie(titre) in vus:
                continue
            vus.add(rt._plie(titre))

            def _noms(champ, n, _f=f):
                return ", ".join(x.get("name", "") for x in (_f.get(champ) or [])[:n])
            dates = f.get("date") or {}
            cloture = (dates.get("registration") or "")[:10]
            cout = _COUTS.get(str(f.get("cost") or "").lower(), "")
            organisme = _noms("source", 1)
            bouts = [cout, _noms("format", 2), _noms("country", 2), cloture and f"inscription jusqu'au {cloture}"]
            out.append({"titre": f"{titre} · {organisme}" if organisme else titre, "url": url,
                        "resume": " · ".join(b for b in bouts if b)[:300], "type": "formation", "scope": "both",
                        "date": (dates.get("created") or "")[:10], "deadline_iso": cloture,
                        "organisme": organisme})
        return out
    except Exception as e:
        logger.error(f"reliefweb formations: {type(e).__name__} {e}")
        return []


async def fetch_reliefweb() -> list:
    """ReliefWeb API v2 · emplois ONG / humanitaire, filtrés PAR PAYS. https://api.reliefweb.int/v2/jobs

    Pourquoi l'API et pas le flux RSS, qui est déjà au catalogue : mesuré le 21/12/2026, le flux
    `reliefweb.int/jobs/rss.xml` sert 20 entrées mondiales et **zéro mention du Bénin**. L'API, elle,
    filtre par pays — c'est toute la différence entre une source décorative et une source utile ici.

    Un seul appel couvre tout (« * », ou un filtre OR sur RELIEFWEB_PAYS), pour ne pas marteler
    leur API pays par pays. C'est aussi une voie ouverte vers le PNUD, le HCR, le PAM et les ONG
    dont le portail refuse les robots : ils publient eux-mêmes ici. On ne garde que `type.name == "Job"` : ReliefWeb range aussi les appels
    d'offres (« Tender/RFPs/EOIs ») dans le même endpoint, et un appel d'offres n'est pas une offre
    d'emploi. Sans appname configuré, aucun appel n'est émis.
    """
    pays = [p for p in (p.strip() for p in RELIEFWEB_PAYS or []) if p]
    if not pays:
        return []
    try:
        out = []
        for f in await _reliefweb("jobs", {
                "filter": {"operator": "AND", "conditions": [
                    *([] if "*" in pays else [{"field": "country", "value": pays, "operator": "OR"}]),
                    {"field": "type.name", "value": "Job"},
                ]},
                "fields": {"include": ["title", "url_alias", "date.created", "date.closing",
                                       "source.name", "country.name", "career_categories.name",
                                       "experience.name", "city.name"]},
                # Le tri du plus récent au plus ancien fait que, si le plafond de l'API est un jour
                # atteint, ce sont les plus vieilles offres, donc les plus proches de leur clôture,
                # qui tombent.
                "sort": ["date.created:desc"], "limit": 1000,
        }):
            titre = (f.get("title") or "").strip()
            url = (f.get("url_alias") or "").strip()
            if not (titre and url):
                continue
            pays_offre = ", ".join(c.get("name", "") for c in (f.get("country") or [])[:2])
            ville = ", ".join(c.get("name", "") for c in (f.get("city") or [])[:1])
            employeur = ", ".join(s.get("name", "") for s in (f.get("source") or [])[:1])
            metier = ", ".join(c.get("name", "") for c in (f.get("career_categories") or [])[:1])
            exp = ", ".join(e.get("name", "") for e in (f.get("experience") or [])[:1])
            cloture = ((f.get("date") or {}).get("closing") or "")[:10]
            bouts = [b for b in (ville or pays_offre, metier, exp and f"expérience {exp}",
                                 cloture and f"candidature jusqu'au {cloture}") if b]
            out.append({
                "titre": f"{titre} · {employeur}" if employeur else titre,
                "url": url, "resume": " · ".join(bouts)[:300], "type": "ong",
                # Une offre AU Bénin est locale ; une offre au Niger ou au Nigeria ne l'est pas,
                # même si elle reste à portée. On ne la range pas en « local » par commodité.
                "scope": "local" if pays_offre.strip().lower().startswith("benin") else "both",
                "date": ((f.get("date") or {}).get("created") or "")[:10],
                "deadline_iso": cloture, "organisme": employeur,
                "pays": so.iso_du_nom((f.get("country") or [{}])[0].get("name", "")),
            })
        return out
    except Exception as e:
        logger.error(f"reliefweb: {e}")
        return []

async def fetch_adzuna(query: str, country: str = "fr") -> list:
    """API emploi Adzuna (clés gratuites). Ne fait rien si non configurée."""
    if not (ADZUNA_APP_ID and ADZUNA_APP_KEY):
        return []
    try:
        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
        r = await http().get(url, params={"app_id": ADZUNA_APP_ID, "app_key": ADZUNA_APP_KEY,
                                          "results_per_page": 20, "what": query, "content-type": "application/json"},
                             timeout=15.0, follow_redirects=True)
        pannes.noter("Adzuna", r.status_code, "Ses offres d'emploi ne sont plus collectées.")
        if r.status_code != 200:
            logger.warning(f"adzuna {r.status_code}: {r.text[:120]}")
            return []
        out = []
        for j in (r.json().get("results") or [])[:20]:
            titre = (j.get("title") or "").strip()
            link = (j.get("redirect_url") or "").strip()
            comp = ((j.get("company") or {}).get("display_name") or "").strip()
            desc = re.sub(r"\s+", " ", j.get("description") or "").strip()[:300]
            if titre and link:
                out.append({"titre": f"{titre} · {comp}" if comp else titre, "url": link,
                            "resume": desc, "type": "emploi", "date": (j.get("created") or "")[:10]})
        return out
    except Exception as e:
        logger.error(f"adzuna: {e}")
        return []

def _euraxess_pick(item: dict):
    """Extrait titre/url/description d'un item EURAXESS quel que soit le nom des champs."""
    def first(keys):
        for k in keys:
            v = item.get(k)
            if isinstance(v, dict):
                v = v.get("value") or v.get("uri") or v.get("href")
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""
    titre = first(["title", "name", "jobTitle", "label", "offerTitle"])
    url = first(["url", "link", "jobUrl", "detailUrl", "path", "alias", "self", "href"])
    desc = first(["description", "summary", "teaser", "body", "abstract", "content"])
    return titre, url, desc

def _euraxess_items(payload):
    """Retrouve la liste d'items dans une réponse JSON EURAXESS (formes variées)."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in ("results", "hits", "data", "jobs", "items", "content", "offers", "rows"):
            v = payload.get(k)
            if isinstance(v, list):
                return v
        emb = payload.get("_embedded")
        if isinstance(emb, dict):
            for v in emb.values():
                if isinstance(v, list):
                    return v
    return []

async def fetch_euraxess(query: str) -> list:
    """Recherche EURAXESS (chercheurs/PhD/postdoc). Endpoint configurable ou auto-sondé, parse JSON ou XML."""
    global _euraxess_working
    if EURAXESS_API:
        templates = [EURAXESS_API]
    elif _euraxess_working:
        templates = [_euraxess_working]
    else:
        templates = _EURAXESS_CANDIDATES
    for tmpl in [t for t in templates if t]:
        url = tmpl.replace("{q}", quote(query)).replace("{query}", quote(query))
        try:
            r = await http().get(url, headers={"User-Agent": _BROWSER_UA,
                                               "Accept": "text/html,application/xhtml+xml,application/json"},
                                 timeout=15.0, follow_redirects=True)
            if r.status_code != 200:
                continue
            out = []
            body = r.text.lstrip()
            ct = r.headers.get("content-type", "").lower()
            if "json" in ct or body[:1] in "{[":
                for it in _euraxess_items(r.json())[:25]:
                    if not isinstance(it, dict):
                        continue
                    titre, u, desc = _euraxess_pick(it)
                    if titre and u:
                        if u.startswith("/"):
                            u = "https://euraxess.ec.europa.eu" + u
                        out.append({"titre": titre, "url": u,
                                    "resume": re.sub(r"<[^>]+>", " ", desc)[:300], "type": "fellowship", "date": ""})
            elif body[:5].lower().startswith("<?xml") or "<rss" in body[:200].lower():
                _racine = _xml_sur(r.content, url)
                for it in (_racine.iter("item") if _racine is not None else []):
                    titre = (it.findtext("title") or "").strip()
                    link = (it.findtext("link") or "").strip()
                    if titre and link:
                        out.append({"titre": titre, "url": link,
                                    "resume": re.sub(r"<[^>]+>", " ", (it.findtext("description") or ""))[:300],
                                    "type": "fellowship", "date": ""})
            else:
                # HTML : offres = liens /jobs/<id numérique>. Une carte a souvent 2 liens (image + titre) :
                # on garde, par offre, l'intitulé le plus long (le vrai titre).
                best = {}
                for m in re.finditer(r'<a\s+[^>]*href="(/jobs/\d+)"[^>]*>(.*?)</a>', r.text, re.S | re.I):
                    href = m.group(1)
                    titre = _texte_de_flux(m.group(2))
                    if len(titre) >= 6 and (href not in best or len(titre) > len(best[href])):
                        best[href] = titre
                for href, titre in list(best.items())[:25]:
                    out.append({"titre": titre[:150], "url": "https://euraxess.ec.europa.eu" + href,
                                "resume": "", "type": "fellowship", "date": ""})
            if out:
                _euraxess_working = tmpl
                return out
        except Exception as e:
            logger.warning(f"[euraxess] {tmpl[:60]}: {e}")
    return []

# Pays où Adzuna publie. Un code absent d'ici rendrait une erreur et brûlerait un appel du quota.
_ADZUNA_SERVIS = frozenset("at au be br ca ch de es fr gb in it mx nl nz pl sg us za".split())

def _avec_fiche(o: dict) -> dict:
    """Le texte entier sert à remplir la fiche et la date limite, puis il s'en va : la base ne garde que ce qu'on montre."""
    if corps := o.pop("corps", ""):
        o["conditions"] = fiches.faire(o["titre"], corps, datetime.now(timezone.utc).date())
        if not o.get("deadline_iso") and (fin := _echeance_du_corps(o["titre"], corps)):
            o["deadline_iso"] = fin
    return o


async def fetch_employeurs() -> list:
    """Les offres publiées par les employeurs eux-mêmes. Voir employeurs.py pour le pourquoi.

    Un logiciel après l'autre serait lent, tous ensemble serait brutal : ils avancent de
    front, et chacun ne reçoit qu'une requête à la fois, espacée d'une seconde (Crawl-delay: 1
    chez Lever, appliqué à tous).
    """
    async def _un_logiciel(ceux: list) -> list:
        out = []
        for n, e in enumerate(ceux):
            if n:
                await asyncio.sleep(1)
            try:
                brut = await _corps(emp.API[e["logiciel"]].format(e["id"]), 20.0)
                out += [_avec_fiche(o) for o in emp.lire(e, json.loads(brut))] if brut else []
            except Exception as ex:               # un employeur qui change de forme n'arrête pas les autres
                logger.warning(f"[employeurs] {e['nom']} : {type(ex).__name__} {ex}")
        return out
    lots = await asyncio.gather(*[_un_logiciel([e for e in emp.EMPLOYEURS if e["logiciel"] == k]) for k in emp.API])
    return [o for lot in lots for o in lot]
