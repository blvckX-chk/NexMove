"""Les offres prises chez l'EMPLOYEUR, et les annonces qu'une personne nous transmet.

Module PUR : aucun réseau, aucun LLM, aucune base. main.py télécharge, ce fichier lit.

POURQUOI (23/12/2026). Le Propriétaire trouve « plein d'opportunités sur LinkedIn » et demande
comment les avoir ici. LinkedIn ne s'aspire pas : son robots.txt commence par « strictly
prohibited » et ferme tout (`Disallow: /`), et il ne propose aucune API publique pour chercher
des offres. Mais une grande partie de ces annonces n'y est qu'une COPIE. L'original vit dans le
logiciel de recrutement de l'employeur, qui le publie sur une API ouverte, faite pour être lue.
On lit donc l'original : plus complet, plus frais, et le lien mène droit au formulaire.

Sept logiciels sont lus ici (Talentsoft, dont le flux est du RSS, est dans le catalogue). Deux sont écartés, et pas par oubli :
  · SmartRecruiters (Accor, SGS, Bosch…) : robots.txt « User-agent: * / Disallow: / » sur son
    API, ouverte au seul robot de LinkedIn. Un refus est un refus.
  · Workday (HCR, PAM, Interpol) : 429 à la première requête. Ces organismes passent par le
    flux d'unvacancies.org et par l'API de ReliefWeb.

Pour ce qui n'existe QUE sur LinkedIn (un post, une photo d'affiche), un humain copie le texte :
`lire_annonce_collee` en fait une offre du pool, via la commande admin /offre.
"""
from __future__ import annotations

import html
import re
from collections import OrderedDict
from datetime import UTC, datetime
from urllib.parse import urlparse

import sources_officielles as so
from texte import nom_cite

# ══ 1. LES EMPLOYEURS ══════════════════════════════════════════════════════════════════════
API = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
    "recruitee": "https://{}.recruitee.com/api/offers/",
    "breezy": "https://{}.breezy.hr/json",
    "pinpoint": "https://{}.pinpointhq.com/postings.json",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{}",
}

# logiciel|identifiant|nom affiché|type. Chacun a été LU le 23/12/2026 : offres présentes, et
# lieux conformes à l'employeur attendu. Ce second point compte : « drc » est un cabinet de
# New York et non le Danish Refugee Council, « psi » un laboratoire de Boston et non l'ONG de
# santé, « maya » et « copia » des homonymes américains. Un identifiant qui répond ne prouve rien.
_TABLE = """
greenhouse|moniepoint|Moniepoint|emploi
ashby|m-kopa|M-KOPA|emploi
greenhouse|flyzipline|Zipline|emploi
greenhouse|oneacrefund|One Acre Fund|ong
greenhouse|givedirectly|GiveDirectly|ong
greenhouse|jumia|Jumia|emploi
lever|apolloagriculture|Apollo Agriculture|emploi
breezy|gozem|Gozem|emploi
pinpoint|sunking|Sun King|emploi
workable|afreximbank|Afreximbank|emploi
breezy|reengineventures|Reengine Ventures|emploi
lever|Yassir|Yassir|emploi
breezy|djamo|Djamo|emploi
breezy|cowrywise|Cowrywise|emploi
breezy|lulalend|Lula|emploi
ashby|ozow|Ozow|emploi
greenhouse|luno|Luno|emploi
greenhouse|offerzen|OfferZen|emploi
ashby|thndr|Thndr|emploi
greenhouse|educate|Educate!|ong
ashby|idinsight|IDinsight|ong
recruitee|msf|Médecins Sans Frontières|ong
greenhouse|goal|GOAL|ong
greenhouse|acumen|Acumen|ong
greenhouse|teachforall|Teach For All|ong
greenhouse|onecampaign|ONE Campaign|ong
greenhouse|wikimedia|Wikimedia Foundation|ong
greenhouse|careem|Careem|emploi
greenhouse|tamara|Tamara|emploi
recruitee|unifonic|Unifonic|emploi
greenhouse|xendit|Xendit|emploi
lever|ninjavan|Ninja Van|emploi
lever|lalamove|Lalamove|emploi
greenhouse|thunes|Thunes|emploi
lever|nium|Nium|emploi
lever|tala|Tala|emploi
lever|meesho|Meesho|emploi
lever|cred|CRED|emploi
greenhouse|groww|Groww|emploi
ashby|nubank|Nubank|emploi
lever|kavak|Kavak|emploi
greenhouse|ebanx|EBANX|emploi
greenhouse|quintoandar|QuintoAndar|emploi
greenhouse|stone|Stone|emploi
greenhouse|vtex|VTEX|emploi
lever|fintual|Fintual|emploi
lever|xepelin|Xepelin|emploi
ashby|addi|Addi|emploi
greenhouse|clara|Clara|emploi
greenhouse|cabify|Cabify|emploi
greenhouse|wizeline|Wizeline|emploi
ashby|doctolib|Doctolib|emploi
ashby|getyourguide|GetYourGuide|emploi
greenhouse|hellofresh|HelloFresh|emploi
greenhouse|wolt|Wolt|emploi
greenhouse|deliveroo|Deliveroo|emploi
greenhouse|sumup|SumUp|emploi
greenhouse|n26|N26|emploi
greenhouse|adyen|Adyen|emploi
ashby|qonto|Qonto|emploi
ashby|alan|Alan|emploi
ashby|backmarket|Back Market|emploi
ashby|satispay|Satispay|emploi
lever|swile|Swile|emploi
lever|veepee|Veepee|emploi
lever|vestiairecollective|Vestiaire Collective|emploi
ashby|wealthsimple|Wealthsimple|emploi
greenhouse|hootsuite|Hootsuite|emploi
ashby|halter|Halter|emploi
ashby|xero|Xero|emploi
ashby|airtasker|Airtasker|emploi
ashby|tracksuit|Tracksuit|emploi
greenhouse|canonical|Canonical|emploi
greenhouse|gitlab|GitLab|emploi
"""
EMPLOYEURS = [dict(zip(("logiciel", "id", "nom", "type"), ligne.split("|"), strict=True))
              for ligne in _TABLE.strip().splitlines()]

# Un employeur de 400 postes ne doit pas chasser les autres du pool. Le Bénin passe devant et n'est pas coupé : Sun King y recrute à
# Kétou, Tanguiéta ou Savalou, et le partage entre ses quatorze pays n'en gardait que trois sur dix-huit (31/12/2026).
PAR_EMPLOYEUR = 40
D_ABORD = "bj"

# Ni un poste, ni une date, ni un lieu : ces « offres » servent à constituer un vivier.
_RE_VIVIER = re.compile(
    r"talent (?:community|pool|network)|open application|general application|spontan[eé]|"
    r"future opportunit|business opportunities|\btest\b|api job|expression of interest", re.I)

# Beaucoup d'employeurs n'écrivent que la ville. Table à part de celle des organismes : ici le
# texte lu est un champ « lieu », donc « Cali » ou « Lima » n'y sont jamais autre chose.
_VILLES = {so.plie(v): iso for iso, villes in {
    "ng": "lagos,abuja,ikeja,yaba,ibadan,kano,ondo state,port harcourt,enugu",
    "ke": "nairobi,mombasa,kisumu,ruiru", "gh": "accra,kumasi", "za": "cape town,johannesburg,durban,pretoria",
    "eg": "cairo,alexandria,giza", "ma": "casablanca,rabat", "ci": "abidjan", "sn": "dakar", "tg": "lomé",
    "cm": "douala,yaoundé", "ga": "libreville", "rw": "kigali", "ug": "kampala", "tz": "dar es salaam,mwanza",
    "ae": "dubai,abu dhabi", "sa": "riyadh,jeddah", "qa": "doha", "jo": "amman", "tr": "istanbul",
    "in": "bangalore,bengaluru,mumbai,pune,delhi,new delhi,hyderabad,chennai,gurgaon,gurugram,noida,jaipur",
    "id": "jakarta", "ph": "manila", "vn": "hanoi,ho chi minh city", "th": "bangkok", "my": "kuala lumpur",
    "cn": "shanghai,beijing,shenzhen", "jp": "tokyo", "kr": "seoul", "au": "sydney,melbourne,brisbane,perth",
    "nz": "auckland,wellington", "br": "brasil,são paulo,sao paulo,rio de janeiro,curitiba,florianopolis",
    "co": "bogota,bogotá,cali,medellin", "mx": "mexico city,ciudad de méxico,guadalajara,monterrey",
    "pe": "lima", "cl": "santiago,santiago de chile", "ar": "buenos aires", "ca": "toronto,vancouver,montreal",
    "fr": "paris,bordeaux,lyon,nantes,lille", "de": "berlin,munich,köln,hamburg,düsseldorf",
    "gb": "london,manchester,birmingham,cardiff", "es": "barcelona,madrid", "it": "milan,milano,rome,naples",
    "nl": "amsterdam", "be": "brussels", "pt": "lisbon,porto", "ch": "zurich,geneva", "ie": "dublin",
    "us": "san francisco,new york,chicago,miami,austin,boston,seattle,los angeles,denver,atlanta,dallas",
}.items() for v in villes.split(",")}
_RE_VILLE = re.compile(r"(?<![a-z])(" + "|".join(sorted(map(re.escape, _VILLES), key=len, reverse=True)) + r")(?![a-z])")
# « Atlanta, Georgia » et « Austin, TX » : l'État américain se teste avant le pays homonyme.
_RE_USA = re.compile(r"\b(?:United States|USA|New Mexico)\b|,\s*(?:Georgia|CA|NY|TX|WA|MA|IL|CO|GA|FL|DC|OH|PA|NC|VA|AZ|OR|MI|MN|NJ|TN|UT)\b")


def pays_du_lieu(lieu: str, code: str = "") -> str:
    """Code ISO d'un champ « lieu » d'employeur. Le code pays, quand l'API le donne, prime."""
    code = str(code or "").strip().lower()
    if code in so.PAYS:
        return code
    lieu = str(lieu or "")
    if _RE_USA.search(lieu):
        return "us"
    trouves = so.pays_dans(lieu, phrase=False)
    if trouves:
        return trouves[0]
    m = _RE_VILLE.search(so.plie(lieu))
    return _VILLES[m.group(1)] if m else ""


def _jour(v) -> str:
    """Date ISO, qu'elle arrive en texte (« 2026-12-02T… ») ou en millisecondes (Lever)."""
    if isinstance(v, int | float) and v > 0:
        return datetime.fromtimestamp(v / 1000, UTC).date().isoformat()
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(v or ""))
    return m.group(0) if m else ""


def _champs(logiciel: str, o: dict) -> tuple:
    """(titre, lien, lieu, code pays, date, à distance, service) selon le logiciel."""
    if logiciel == "greenhouse":
        return (o.get("title"), o.get("absolute_url"), (o.get("location") or {}).get("name"), "",
                o.get("first_published") or o.get("updated_at"), False, "")
    if logiciel == "lever":
        c = o.get("categories") or {}
        return (o.get("text"), o.get("hostedUrl"), c.get("location"), o.get("country"), o.get("createdAt"),
                o.get("workplaceType") == "remote", c.get("team"))
    if logiciel == "ashby":
        a = ((o.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        lieu = str(o.get("location") or "")
        if o.get("isListed") is False:
            return (None,) * 7
        return (o.get("title"), o.get("jobUrl"), f"{lieu}, {a}" if a and a not in lieu else lieu, "",
                o.get("publishedAt"), bool(o.get("isRemote")), o.get("department"))
    if logiciel == "recruitee":
        return (o.get("title"), o.get("careers_url"), o.get("location"), o.get("country_code"),
                o.get("published_at"), bool(o.get("remote")), o.get("department"))
    if logiciel == "pinpoint":
        lieu = o.get("location") or {}
        return (o.get("title"), o.get("url"), ", ".join(x for x in (lieu.get("city"), lieu.get("name")) if x), "", "",
                o.get("workplace_type") == "remote", ((o.get("job") or {}).get("department") or {}).get("name"))
    if logiciel == "workable":
        return (o.get("title"), o.get("url"), ", ".join(x for x in (o.get("city"), o.get("country")) if x), "",
                o.get("published_on"), bool(o.get("telecommuting")), o.get("department"))
    lieu = o.get("location") or {}
    pays = lieu.get("country") or {}
    return (o.get("name"), o.get("url"), f"{lieu.get('city') or ''}, {pays.get('name') or ''}".strip(", "),
            pays.get("id"), o.get("published_date"), bool(lieu.get("is_remote")), o.get("department"))


_CORPS = ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits")


def corps_de(logiciel: str, o: dict) -> str:
    """Le texte entier de l'annonce, quand le flux le donne : c'est là que sont le niveau, l'expérience et la date limite."""
    if logiciel != "pinpoint":
        return ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", " ".join(str(o.get(k) or "") for k in _CORPS)))).strip()[:20000]


def lire(employeur: dict, data) -> list:
    """Les offres d'UN employeur, au format commun, réparties entre ses pays.

    La répartition compte : les 40 premières offres de Zipline sont toutes en Californie, et
    ses huit postes d'Abidjan arrivaient après la coupe.
    """
    if isinstance(data, dict):
        data = data.get("jobs") or data.get("offers") or data.get("data") or []
    par_pays: OrderedDict = OrderedDict()
    vus = set()
    for o in data if isinstance(data, list) else []:
        if not isinstance(o, dict):
            continue
        titre, lien, lieu, code, jour, distance, service = _champs(employeur["logiciel"], o)
        titre = re.sub(r"\s+", " ", str(titre or "")).strip()
        lien = str(lien or "").strip()
        if len(titre) < 4 or not lien.startswith("https://") or lien in vus or _RE_VIVIER.search(titre):
            continue
        vus.add(lien)
        lieu = re.sub(r"\s+", " ", str(lieu or "")).strip()
        distance = distance or bool(re.search(r"\bremot[eo]\b|home[ -]based|anywhere|worldwide", lieu, re.I))
        pays = pays_du_lieu(lieu, code)
        faits = [lieu, "Télétravail / remote" if distance else "", str(service or "").strip()]
        par_pays.setdefault(pays, []).append({
            "titre": f"{titre} · {employeur['nom']}"[:180], "url": lien,
            "resume": " · ".join(x for x in faits if x)[:300], "type": employeur["type"],
            "scope": "both", "date": _jour(jour), "pays": pays, "organisme": employeur["nom"],
            **({"deadline_iso": fin} if (fin := _jour(o.get("deadline_at"))) else {}),
            **({"corps": corps} if (corps := corps_de(employeur["logiciel"], o)) else {})})
    out = par_pays.pop(D_ABORD, [])
    files = list(par_pays.values())
    while files and len(out) < PAR_EMPLOYEUR:
        for f in list(files):
            out.append(f.pop(0))
            if not f:
                files.remove(f)
            if len(out) >= PAR_EMPLOYEUR:
                break
    return out


# ══ 2. L'ANNONCE QU'ON NOUS TRANSMET ══════════════════════════════════════════════════════
_SOCIAUX = ("linkedin.com", "lnkd.in", "facebook.com", "fb.com", "fb.me", "instagram.com", "x.com",
            "twitter.com", "t.co", "tiktok.com", "whatsapp.com", "wa.me", "t.me", "youtube.com")
_RE_URL = re.compile(r"https?://[^\s<>\"'()\[\]]+")


def _hote(url: str) -> str:
    return urlparse(str(url or "")).netloc.lower().split(":")[0].removeprefix("www.")


def est_social(url: str) -> bool:
    h = _hote(url)
    return any(h == d or h.endswith("." + d) for d in _SOCIAUX)


def est_linkedin(url: str) -> bool:
    h = _hote(url)
    return h == "lnkd.in" or h == "linkedin.com" or h.endswith(".linkedin.com")


def nettoie_lien(url: str) -> str:
    """Retire le pistage, pour qu'une même annonce partagée deux fois reste UNE offre."""
    url = str(url or "").rstrip(".,;:!?…»")
    if est_linkedin(url):
        m = re.search(r"/jobs/view/(?:[^/?#]*?-)?(\d{6,})", url) or re.search(r"[?&]currentJobId=(\d{6,})", url)
        if m:
            return f"https://www.linkedin.com/jobs/view/{m.group(1)}"
        return url.split("?")[0].split("#")[0]
    url = re.sub(r"([?&])(?:utm_[a-z]+|fbclid|gclid|trk|trackingId|refId)=[^&#]*", r"\1", url, flags=re.I)
    return re.sub(r"[?&]+(?=$|#)", "", re.sub(r"\?&+", "?", re.sub(r"&{2,}", "&", url)))


_TYPES = [      # le plus précis d'abord : « stage rémunéré dans une ONG » est un stage
    ("bourse", r"\bbourses?\b|scholarship"),
    # « 50 places pour participer au sommet de Kigali » se rangeait en emploi. « Organiser des conférences » reste un poste.
    ("fellowship", r"fellowship|youth delegates?\b|\bparticip\w+ (?:au|[àa] la|[àa] l['’]|aux|to|in) (?:the )?[^.,;]{0,60}\b(?:summit|sommet|forum|conf[ée]rence|camp)\b"),
    ("alternance", r"\balternan(?:ce|te?s?)\b|\bcontrat d['’]apprentissage\b"),
    ("stage", r"\bstag(?:e|es|iaires?)\b|internship|\bintern\b"),
    ("benevolat", r"b[ée]n[ée]vol|volunteer|volontari"),
    ("financement", r"appel [àa] projets?|subvention|\bgrants?\b|call for proposals"),
    ("formation", r"\bformation (?:gratuite|certifiante|en ligne)|bootcamp|\btraining program"),
]


def lignes_utiles(texte: str) -> list:
    """Les lignes qui disent quelque chose, sans liens, mots-dièse ni décorations."""
    lignes = []
    for brute in _RE_URL.sub(" ", str(texte or "")).splitlines():
        ligne = re.sub(r"(?:^|\s)#\w+", " ", brute)
        ligne = re.sub(r"[*_`~]|[^\w\s.,;:!?'’\"«»()/&+@%€$°-]", " ", ligne)
        ligne = re.sub(r"\s+", " ", ligne).strip(" -.,;:!")
        if len(re.sub(r"\W", "", ligne)) >= 6:
            lignes.append(ligne)
    return lignes


# La première ligne d'un post est souvent un cri (« On recrute ! ») : on prend la suivante.
_CRI = re.compile(r"^(?:nous recrutons|on recrute|we are hiring|we'?re hiring|now hiring|hiring|urgent|"
                  r"offre d.emploi|opportunit[ée]s?|recrutement|avis de recrutement|job alert)\W*$", re.I)


# « Vous agissez dans votre quartier ? Kigali peut vous inviter » attire l'œil et ne dit pas de quoi il s'agit : le nom est plus bas.
_ACCROCHE = re.compile(r"\?|^(?:vous|tu|et si|imagine[sz]?|envie|besoin|pr[êe]te?s?|r[êe]ve[sz]?|are you|do you|want|ready|dream\w*|looking for)\b", re.I)
def titre_de_page(titre: str) -> str:
    """« Africa's 50 Changemakers 2027 | Global NGO Summit » : le nom du site suit une barre ou un tiret, et n'est pas le titre."""
    parts = re.split(r"\s+[|·»]\s+|\s+[–—-]\s+(?=[^–—|-]{3,45}$)", str(titre or "").strip())
    return (parts[0] if len(parts[0]) >= 12 else " ".join(parts))[:160].strip()


def titre_dun_post(lignes: list) -> str:
    dites = [x for x in lignes if not _CRI.match(x)] or lignes
    if _ACCROCHE.search(dites[0]) and len(dites) > 1:
        if nom := nom_cite("\n".join(dites[:6])):
            return nom[:160]
        dites = [x for x in dites if not _ACCROCHE.search(x)] or dites
    return dites[0][:160]


def lire_annonce_collee(texte: str) -> dict:
    """Le texte d'un post copié (LinkedIn, WhatsApp, Facebook) -> une offre, ou {"manque": …}.

    Déterministe : aucun champ n'est inventé. Le lien direct de l'employeur passe avant celui du
    réseau social, qui demande un compte et finit par disparaître.
    """
    texte = str(texte or "").strip()
    liens = [nettoie_lien(u) for u in _RE_URL.findall(texte)]
    lien = next((u for u in liens if not est_social(u)), liens[0] if liens else "")
    lignes = lignes_utiles(texte)
    if not lignes:
        return {"manque": "texte", "url": lien}
    if not lien:
        return {"manque": "lien", "titre": lignes[0][:160]}
    titre = titre_dun_post(lignes)
    plein = " ".join(lignes)
    typ = next((t for t, motif in _TYPES if re.search(motif, titre, re.I)), "") or \
        next((t for t, motif in _TYPES if re.search(motif, plein[:400], re.I)), "emploi")
    pays = (so.pays_dans(titre, phrase=False) or so.pays_dans(plein) or [""])[0]
    reste = " ".join(x[len(titre):] if x.startswith(titre) else x for x in lignes).strip(" -.,;:")
    return {"titre": titre, "url": lien, "resume": reste[:300], "type": typ, "scope": "both", "date": "", "pays": pays}
