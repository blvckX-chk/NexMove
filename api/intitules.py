"""Le titre d'une annonce : quel poste, chez qui, dans quelle ville.

« SOBEBRA recrute un (01) Conducteur de véhicule de direction à Cotonou » dit trois choses, dans l'ordre qui arrange l'employeur. Un lecteur cherche
d'abord le métier. Écrit pour la chaîne WhatsApp (v5.11), lu aussi par le site depuis la v5.16 : une seule lecture, pour tout le monde.

Module pur : des textes entrent, des textes sortent."""
import re
from typing import NamedTuple

import sources_officielles as so


class Intitule(NamedTuple):
    poste: str          # "" quand le titre n'en nomme aucun : « Orabank Bénin recrute »
    employeur: str
    ville: str          # telle que le titre l'écrit, sans le pays ; "" s'il n'en dit rien


# « recherche » n'annonce un recrutement que devant un article ou un nombre : « Assistant de recherche » est un métier.
_RECRUTE = re.compile(r"^(?P<qui>.{2,90}?)\s+(?:recrute(?:nt)?|recherche(?:nt)?(?=\s+(?:une?|des|\d|\())|(?:is|are) hiring|recruits|ouvre un recrutement)\b\s*:?\s*(?P<quoi>.*)$", re.I)
_RECRUTEMENT_CHEZ = re.compile(r"^Recrutement (?P<qui>(?!Urgent\b)[A-ZÉ][^:]{1,70}?) : (?P<quoi>\S.{3,})$")
_ENTETE = re.compile(r"^(?:offres? (?:de recrutement|d['’]emploi|de stage)|avis de (?:recrutement|vacance de poste)|recrutement(?: urgent)?|urgent)\s*(?::|[-–—]\s)\s*|^recrutement(?: urgent)? (?:de |d['’])", re.I)
_ARTICLE = re.compile(r"^(?:pour\s+)?(?:(?:(?-i:[Uu]n)e?\s?\(e\)|une?[.·]e|(?-i:[Uu]n)e?|des|les?|la)\s+|l['’])?(?:\(0?1\)\s*)?", re.I)   # « UN Women » n'est pas un article
_NOMBRE_ECRIT = re.compile(r"^(?:deux|trois|quatre|cinq|six|sept|huit|neuf|dix|[a-z-]{4,12})\s+\((\d{1,2})\)\s*", re.I)
# Ce qui compte des postes sans en nommer un seul : on ne saurait pas s'il faut cliquer. Ces mots ôtés, il ne reste rien.
_SANS_METIER = re.compile(r"\([^)]*\)?|\b(?:\d+|plusieurs|divers\w*|nombreux|postes?|personnes?|profils?|types?|agents?|collaborateurs?|responsables?|candidats?|talents?|positions?|vacan\w+|stagiaires?|recherchee?s?|"
                          r"ouverts?|pourvoir|open|openings?|latest|fresh|new|roles?|vacant|careers?|recruitment|opportunit\w+|professionnels?|domaines?|recrutements?|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|de|du|des|d|la|le|les|l|a|au|aux|en|dans|pour|et|ses|son|sa|espace|umoa|uemoa|guinee|jobs?|vacanc\w+|jeunes|filles|femmes|suivants?|conakry|"
                          r"togo|benin|base[es]*)\b|[\W\d_]")
_POSTES_ENTRE_PARENTHESES = re.compile(r"^\d+\s+postes?\s*\((?P<postes>[^)]{8,})(?:\)|$)", re.I)
_LE = re.compile(r"^(?:(?:le|la|les)\s+|l['’])", re.I)           # « Une pharmacie » garde son article : l'employeur ne se nomme pas, et cela se voit
_DESSINS = re.compile("[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+")            # « Operations Expert 🇨🇮 »
_REFERENCE = re.compile(r"\s*[-–]\s*\d{4,}-\w+\b")                                                # « Juriste principal - 26359-FT OMPI »
_REDIT = re.compile(r"^(?P<un>.{4,}?)\s?-\s?\d{3,}\s+-\s+(?P<deux>.{4,})$")                          # « Key Account Manager-3999 - Key Account Manager H/F »
_RESTE_DE_LIEU = re.compile(r"\b(?:republi(?:c|que)|base[e]?|du|de|la|le|en|au|a|et|region|ville|centre|nord|sud)\b|[^a-z]")
_NOMS_DE_PAYS = {re.sub(r"[^a-z]+", " ", so.plie(a)).strip() for iso, p in so.PAYS.items() for a in so.alias_du_pays(iso) | {p["en"]}}
_FIN_DE_LIEU = re.compile(r"(?:\s*[–—|,·]\s*|\s+-\s*|\s*-\s+|\s*\()(?P<lieu>[^–—|,()·]{2,40})\)?\s*$")
_VILLE_PUIS_PAYS = re.compile(r"\s+·\s+(?P<ville>[^·,]{2,40}),\s*(?P<pays>[^·,]{3,40})$")           # « Chargé de programme HCR · Bandiagara, Mali »
_A_LIEU = re.compile(r"\s+(?:bas[ée]e?s?(?:\(e\))?\s+)?(?:à|au|en|in)\s+(?P<lieu>[A-ZÉ][\w'’ -]{2,40})$")
_LIEU_NU = re.compile(r"(?<!\b(?:du|de|au|en|la|le|of|in|to))(?<!\b(?:des|aux|for|the))\s+(?P<lieu>[\w'’-]{3,})$", re.I)       # « officer 10 months cotonou benin »
_EN_FRANCAIS = {"WFP": "PAM", "UNDP": "PNUD", "UNHCR": "HCR", "WHO": "OMS", "IOM": "OIM", "ILO": "OIT", "FNUAP (ONU)": "FNUAP"}


def _que_le_lieu(t: str, villes) -> bool:
    plie = so.plie(t)
    return plie in villes or bool(so.pays_dans(t, phrase=False)) and not _RESTE_DE_LIEU.sub("", so._RE_LIEUX.sub(" ", plie))


def _nom_de_pays(t: str) -> bool:
    plie = re.sub(r"[^a-z]+", " ", so.plie(t)).strip()
    return plie in _NOMS_DE_PAYS or re.sub(r"^republi(?:c|que) (?:of |du |de )?(?:la )?| republic$", "", plie) in _NOMS_DE_PAYS


def _sans_lieu(t: str, villes) -> tuple:
    """« Area Business Manager, Ketou » → (« Area Business Manager », « Ketou ») : le lieu a sa ligne. `villes` : celles de l'offre, sans accents."""
    if (m := _VILLE_PUIS_PAYS.search(t)) and m.start() >= 4 and _nom_de_pays(m["pays"]):
        return t[:m.start()], m["ville"]
    lieux, pays = [], False
    for _ in range(4):
        m = next((m for motif in (_FIN_DE_LIEU, _A_LIEU, _LIEU_NU) if (m := motif.search(t)) and m.start() >= 4 and _que_le_lieu(m["lieu"], villes)), None)
        if not m or pays and _nom_de_pays(m["lieu"]):          # « officer NO-2 port sudan sudan » : le pays ne se retire qu'une fois
            break
        t = t[:m.start()].rstrip(" ,;:-–—(·")
        if _nom_de_pays(m["lieu"]):
            pays = True
        else:
            lieux.append(m["lieu"].strip())
    return t, lieux[0] if len(lieux) == 1 else ""


def _vague(quoi: str) -> bool:
    plie = so.plie(quoi)
    return plie.startswith("recrutement") or not _SANS_METIER.sub("", so._RE_LIEUX.sub(" ", plie))


def lire(titre: str, organisme: str = "", emploi: bool = True, villes=()) -> Intitule:
    """`villes` : celles que l'annonce nomme, sans accents. `emploi` : faux pour une bourse, dont le titre se garde."""
    quoi, qui = _DESSINS.sub("", str(titre)).strip(), str(organisme or "").strip()
    if emploi:
        if (m := re.match(r"([^:]{3,30}) : (?=\S)", quoi)) and _que_le_lieu(m[1], []):
            quoi = quoi[m.end():]                              # « Congo : la société X recrute une caissière »
        if so.plie(qui) in ("", "myjobmag") and (m := re.match(r"(.{4,}?)\s+at\s+(?:the\s+)?([A-Z].+)$", quoi)) and not _RECRUTE.match(quoi):
            quoi, qui = m[1], m[2]                             # « Accountant at Hydropet Oil Services Limited »
        if m := _RECRUTEMENT_CHEZ.match(quoi):
            quoi, qui = m["quoi"], qui or m["qui"]             # « Recrutement S-CUBE : Chef de Projet Digital Senior »
        elif m := _RECRUTE.match(quoi):
            quoi, qui = m["quoi"].strip(), qui or _LE.sub("", m["qui"].strip())
            debut = " ".join(re.sub(r"^Groupe\s+|\s*\(.*", "", qui).split()[:2])
            if ailleurs := debut and re.search(r"(?<!\bde)(?<!\bdu)(?<!\bchez)(?<!\bà)[\s,–-]+(?:Groupe\s+)?" + re.escape(debut) + r"(?!\w)", quoi[6:], re.I):
                quoi = quoi[:6 + ailleurs.start()]           # « recrute 320 jeunes filles RIFONGA-Bénin… » : la suite recommence l'annonce
        if (m := _REDIT.match(quoi)) and mots(m["un"]) <= mots(m["deux"]):
            quoi = m["deux"]
        quoi = _ENTETE.sub("", re.sub(r"\s+(?:Location|Lieu)\s*:.*$", "", quoi))
        quoi = re.sub(r"^(?:pour )?(?:les )?postes suivants\s*:\s*", "", quoi, flags=re.I)
        quoi = re.sub(r"(?:(?<=^)|(?<=, ))\(0?1\)\s+(?=[A-ZÉ])", "", quoi)      # « (1) Responsable Suivi-Évaluation, (1) Assistant(e) »
        quoi = _ARTICLE.sub("", _NOMBRE_ECRIT.sub(r"\1 ", quoi), count=1).strip()
        if m := _POSTES_ENTRE_PARENTHESES.match(quoi):
            quoi = m["postes"]
        quoi = re.sub(r"(?<=\w) \((e|ne|rice|trice|se)\)", r"(\1)", _REFERENCE.sub("", quoi))
        quoi = re.sub(r"(,| et| ou) (?:des|une?) (?=\w)", r"\1 ", quoi)          # « des serveurs et des barmans » → « Serveurs et barmans »
    entier = quoi.rstrip("…")
    court, ville = _sans_lieu(entier, villes)
    quoi = re.sub(r"^0(\d)\b", r"\1", court if court != entier else quoi).strip(" .:;,/-–—·")
    if emploi and qui:
        nom = re.escape(re.sub(r"\s*\(.*", "", qui))               # « Security Adviser – UNICEF », « Sun King Store Executive » : il a déjà sa ligne
        quoi = re.sub(rf"^{nom}(?:\s*[:–-]\s*|\s+)(?=\S+\s+\S)|\s+[–—-]\s+{nom}$", "", quoi, flags=re.I)
    qui = _EN_FRANCAIS.get(qui, qui[:1].upper() + qui[1:])
    return Intitule("" if emploi and _vague(quoi) else quoi[:1].upper() + quoi[1:], qui, ville)


# ── Deux annonces, un seul poste ──────────────────────────────────────────────────────

_ACCORDS = re.compile(r"(?<=\w)\((?:e|s|es|ne|se|le|rice|trice|ere|ve|euse)\)|(?<=\w)[·.-](?:e|euse|rice|trice|ne)s?\b")          # « Coordonnateur(rice) », « Contrôleur-euse »
_VIDES = frozenset("de du des la le les un une et en au aux pour par sur chez dans avec the of and for in at on to hf fh mf fm homme femme basee".split())
_FORME = re.compile(r"\b(?:groupe?|societe|entreprise|compagnie|the|la|le|les|sa|sarl|sas|ltd|limited|inc|plc|llc|pty|company)\b|[^a-z0-9]+")


def mots(quoi: str) -> frozenset:
    """Ce qui distingue un poste d'un autre : ni les accords, ni les petits mots, ni le nombre de places. Le grade reste : « P-3 » n'est pas « P-4 »."""
    t = re.sub(r"^\d+ ", "", _ACCORDS.sub("", so.plie(quoi)).replace("h/f", " ").replace("f/h", " "))
    return frozenset(m[:-1] if len(m) > 4 and m[-1] in "sx" else m for m in re.findall(r"[^\W\d_]{2,}|\d+", t) if m not in _VIDES)


def maison(qui: str, pays: str = "") -> str:
    """« Groupe Orabank », « Orabank Bénin » et « Orabank » : le même employeur, au Bénin. Le nom du pays ne part que si c'est celui de l'annonce
    et qu'il ne complète rien : « Ambassade du Bénin » reste entière."""
    nom = " ".join(_FORME.sub(" ", re.sub(r"\([^)]*\)?", " ", so.plie(qui))).split())
    for p in (re.sub(r"[^a-z]+", " ", so.plie(a)) for a in so.alias_du_pays(pays) | {so.PAYS[pays]["en"]}) if pays in so.PAYS else ():
        reste = nom.removesuffix(" " + p)
        if reste != nom and len(reste) > 3 and not re.search(r"\b(?:de|du|des|d|of|en|au|in)$", reste):
            return reste
    return nom or so.plie(qui).strip()


def aplati(titre: str) -> bool:
    """« Nutrition specialist nutrition governance NO-3 kathmandu nepal » : tiré d'une adresse web, sans majuscules ni ponctuation. Un relais l'écrit mieux."""
    return len(titre.split()) > 3 and not re.search(r"[(),:/–]|\s[A-ZÀ-Ý][a-zà-ÿ]", titre)


def meme_annonce(a: dict, b: dict) -> bool:
    """Deux annonces du même employeur, dans le même pays : une seule offre ? `mots`, `fin`, `villes`, `source`, `langue`.

    Au moindre doute, non : deux lignes pour un poste encombrent, une ligne pour deux postes en cache un."""
    x, y, memes_dates = a["mots"], b["mots"], bool(a["fin"]) and a["fin"] == b["fin"]
    if a["fin"] and b["fin"] and not memes_dates or a["villes"] and b["villes"] and not set(a["villes"]) & set(b["villes"]):
        return False
    if not x or not y:                                         # « Orabank Bénin recrute » : ne dit rien de plus que celle qui nomme le poste
        return memes_dates or x == y and a["fin"] == b["fin"]  # deux « X recrute », dont un seul daté : peut-être deux avis, et la date passerait à tort de l'un à l'autre
    if x == y:
        return len(x) > 1 or memes_dates
    if a["source"] == b["source"]:                             # un site qui publie deux titres proches publie deux postes
        return False
    if a["langue"] != b["langue"]:                             # « Programme Associate (Gender / CFM) » et « Chargé de programme (Genre / CFM) »
        return memes_dates and len(x & y) > 1
    return (x < y or y < x) and (memes_dates or min(len(x), len(y)) > 2)


# Le nom d'un programme s'arrête là où le site commence à le raconter : « KTH Scholarship 2027 in Sweden | Study in Europe ».
_APPEL = re.compile(r"^(?:call for (?:applications?|proposals?|nominations?)|appel a (?:candidatures?|projets?)|applications? open|apply now)\b(?:\s+(?:for|pour))?\W*")
_RACONTE = re.compile(r"\s*\([^)]*\)?|\s+\d+(?:st|nd|rd|th)\b")
_FIN_DU_NOM = re.compile(r"\s*[:|,]\s|\s+[–—-]\s+|\s+(?:in|for|to|at|offers?|au|aux|en|pour|a)\s")
_DECOR = re.compile(r"\b(?:20\d\d(?:\W+(?:20)?\d\d)?|(?:fully|partially|funded|free|scholarships?|bourses?|fellowships?|programm?e?s?|grants?|awards?|prizes?|international|global|the|of|and|de|du|des|la|le|les|et|opportunit\w+|edition|annual|new)\b)")
# Ce que mille programmes ont dans leur nom : seuls, ces mots n'en désignent aucun.
_COMMUNS = frozenset("university universite college institute school summer winter spring course online training workshop conference forum summit internship exchange youth young leader leadership student "
                     "research master phd doctoral doctorate postdoctoral postdoc undergraduate graduate government study abroad africa african world writing essay photo photography competition contest "
                     "concour formation stage ecole ete prix jeune programme volunteer mentorship journalism journalist women innovation entrepreneurship startup science development "
                     "apply application call announcement expression interest submission assignment recruitment opening position vacancy job how diploma certificate degree admission excellence merit "
                     "researcher scientist scholar fellow residency seminar webinar mooc bootcamp hackathon challenge fund funding candidature appel projet offre annonce "
                     # la même fondation finance une bourse par université : son nom ne dit pas laquelle
                     "mastercard foundation".split())


def _mots_du_nom(t: str) -> frozenset:
    return frozenset(m[:-1] if len(m) > 4 and m[-1] in "sx" else m for m in re.findall(r"[^\W_]{2,}", _DECOR.sub(" ", t)))


def nom_du_programme(titre: str) -> tuple:
    """(les mots qui nomment la bourse ou le programme, ceux que le reste du titre ajoute). Pas de nom quand rien n'y est propre : « Summer School 2027 in Italy »."""
    t = _APPEL.sub("", so.plie(titre))
    nom = _mots_du_nom(_FIN_DU_NOM.split(_RACONTE.sub("", t), maxsplit=1)[0])
    return (nom if nom - _COMMUNS else frozenset()), _mots_du_nom(t) - nom
