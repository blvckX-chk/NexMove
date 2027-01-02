"""La fiche d'une annonce : ce qu'elle exige, lu une fois à la collecte, confronté à chaque profil à la recherche (v4.99).

Module PUR. `collecte` fait la fiche avec l'article entier, `db` la garde (un texte JSON), `pertinence` et `recherche` la relisent.

POURQUOI. « Trouve-moi des opportunités » rendait des emplois, ou des portails : une bourse ouverte à tous les domaines ne nomme aucun
métier, donc aucune recherche ne la trouvait. Et l'âge, le niveau ou la date limite étaient dans l'article que la collecte lisait en
entier pour n'en garder que 300 caractères. Sur treize profils, cinq recevaient des portails ou du hors-sujet (27/12/2026)."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date
from functools import lru_cache

import conditions
import pertinence
from dates import _date_fr_courte
from sources_officielles import plie
from texte import enumere

# Ce qu'on publie sans être un poste : le métier n'y est pas toujours nommé.
PROGRAMMES = ("bourse", "fellowship", "formation", "financement", "benevolat")
_GARDE = ("mini", "maxis", "sans_age", "test", "test_apres", "fr_suffit", "master", "recent", "allocations", "gratuit", "temps_plein")

# « All fields of study », « across various academic disciplines ». Pas « people from different backgrounds ».
_TOUS = re.compile(r"\b(?:all|any|every|various|most|a\s+(?:wide|broad)\s+range\s+of)\s+(?:the\s+)?(?:(?:academic|study|eligible|available|lse|taught)\s+)*(?:fields?|disciplines?|subjects?|majors?|"
                   r"areas?\s+of\s+study|degree\s+programm?e?s?)\b(?!\s+(?:research|of\s+(?:medicine|health|engineering)))|\b(?:toutes?\s+(?:les\s+)?(?:disciplines|filieres|specialites)|tous\s+(?:les\s+)?domaines)\b|"
                   r"\bregardless\s+of\s+(?:their\s+)?(?:field|discipline|major)\b|\bno\s+(?:academic\s+)?(?:field|discipline)\b[^.]{0,40}\brestriction")
_DOMAINES = re.compile(r"(?:fields?\s+of\s+study|eligible\s+(?:fields?|disciplines?|subjects?|courses?|programm?e?s?)|areas?\s+of\s+(?:study|research|focus)|subject\s+areas?|fields?\s+covered|"
                       r"disciplines?\s+(?:include|are|such\s+as)|domaines?\s+(?:d'etudes?|concernes?|eligibles?)|filieres?)\b[:\s]*([^.]{8,260})")
_NIVEAUX = (("postdoctorat", r"post-?\s?doc\w*"), ("doctorat", r"(?<!post)(?<!post-)(?<!post )\b(?:ph\.?\s?d\b|doctora\w*|these\b)"),
            ("master", r"\bmasters?(?:'s|s)?\b|\bmsc\b|\bmba\b|\bllm\b|\b(?:post)?graduate\b(?!\s+(?:institute|school))"),
            ("licence", r"\bundergraduate\b|\bbachelor(?:'s|s)?\b|\blicence\b"), ("doctorat", r"\bpostgraduate\b|\bgraduate\s+(?:research|fellowship|scholarship)"))
_LISTE = re.compile(r"^(?:top\s+)?\d+\+?\s|\btop\s+\d+|\bupdated\s+list\b|\blist\s+of\b|:\s*open\s+(?:bursaries|scholarships)|^new\s+scholarships\s+in\b|\bupcoming\b.*\bdeadlines\b")


# La deuxième lecture distingue ce qui est payé de ce qui ne l'est pas. Ce que la première disait de l'argent ne se montre plus : elle a lu « visa : pris en
# charge » dans « visa fees are not covered » (02/01/2027). L'âge et les dates, eux, restent bons. `a_lire` rouvre ces pages peu à peu.
LECTURE = 2


def est_une_liste(titre: str, poste: bool = False) -> bool:
    """Un palmarès ou un sommaire (« 25 scholarships for Africans »), et non une annonce. Pour un poste, le nombre seul ne suffit pas :
    seul un pluriel énumère, « 10 programmes » oui, « 3 programme officers » non."""
    t = plie(titre)
    m = _LISTE.search(t)
    return bool(m) and not (poste and m.start() == 0 and t[0].isdigit() and not enumere(t))


# Une bourse de commune ou de fondation sud-africaine, un programme réservé aux femmes, une spécialité que nos métiers ne connaissent pas : on ne les
# propose pas à qui ne les a pas demandés. Ils restent trouvables par leur sujet.
_PAS_POUR_TOUS = re.compile(r"\bbursar\w+|\b(?:wom[ae]n|girls?|females?|femmes?|filles?)\b|\bughe\b|\b(?:hospital|health|biodivers\w+|bio-?acoustic\w*|technolog\w+|engineer\w*|sciences?|journalis\w+|investigative|media|climate|"
                            r"ocean|wildlife|animal|veterinar\w*|nuclear|film|photograph\w*|writers?|writing|essay|poetry|law|legal|cricket|sports?|music|energy|space|quantum|stem|mba|digital|cyber\w*|museum|refugees?|displacement|indigenous)\b")
_RENCONTRE = re.compile(r"\b(?:youth|young|jeunes?|leadership|summit|camp)\b")
# Un programme dont le titre dit à qui il parle (jeunes, étudiants, Africains, dirigeants) et non de quoi.
_POUR_TOUS = re.compile(r"\b(?:scholarships?|bourses?|studentships?|exchange|leadership|leaders?|youth|young|undergraduate|excellence|ambassadors?|summit|forum|volunteers?|"
                        r"entrepreneurs?|entrepreneurship|startups?|innovation|challenge|grants?|funds?)\b")
_UN_SUJET = re.compile(r"\b(?:ph\.?d|postdoc\w*|doctoral|researcher|professor|lecturer|chercheur\w*|these|candidate|studentships?|masters?|llm|msc|degree|courses?|programm?e?s?|fellowships?|scholarships?|bourses?|"
                       r"grants?|prize|award|training|school|workshop|conference|cours|formation)\s+(?:in|on|of|for|en|sur|des|aux)\s+(?:the\s+)?(?!(?:the|a|an|international|african?s?|students?|young|women|youth|all|"
                       r"developing|excellence|[12]\d{3}|etudiants?|jeunes)\b)([a-z][\w-]+(?:\s+[a-z&][\w-]*)?)")


_APRES = re.compile(r"\b(?:related (?:posts?|articles?|opportunities)|articles? (?:similaires|lies)|you may also like|leave a (?:comment|reply)|laisser un commentaire|"
                    r"share this|trending (?:online|now|posts?)|previous (?:post|article)|recent posts)\b", re.I)


def article(titre: str, page: str) -> str:
    """L'article seul, sans le menu ni les annonces voisines : un camp de jeunes « exigeait le TOEFL », c'était un cours proposé dans le
    bandeau du site (27/12/2026). Il commence où le titre est redit, et finit à « articles similaires »."""
    debut, tete = 0, titre.strip()[:25].lower()
    bas = page.lower()
    if len(bas) == len(page) and tete:
        i = bas.find(tete, 1)                    # la première redite : la date limite est souvent juste dessous
        debut = i if 0 <= i < len(page) * 0.4 else 0
    fin = _APRES.search(page, debut + 600)
    return page[debut:fin.start() if fin else len(page)]


def niveaux(titre: str) -> list:
    """Les niveaux d'études que le TITRE nomme. Le corps d'un article en cite toujours plusieurs : il ne prouve rien."""
    t = plie(titre).replace("’", "'")
    return sorted({n for n, motif in _NIVEAUX if re.search(motif, t)})


def faire(titre: str, corps: str, jour: date) -> str:
    """La fiche en JSON. La liste des pays n'y est pas : sur un site relais, elle vient souvent du menu ; `eligibles` s'en charge.
    "" quand l'article est trop court ou parle de plusieurs programmes à la fois."""
    if len(corps or "") < 600 or _LISTE.search(plie(titre)):
        return ""
    c, p = conditions.lire(corps, jour), plie(corps.replace("• ", " "))
    f = {"v": LECTURE, **{k: c[k] for k in _GARDE if c.get(k)}}
    if c.get("age_au"):
        f["age_au"] = c["age_au"].isoformat()
    if c["argent"]:
        f["argent"] = c["argent"]
    if c["dates"]:
        f["fin"] = c["dates"][0].isoformat()
    if _TOUS.search(p):
        f["ouvert"] = 1
    if dits := " · ".join(dict.fromkeys(m[1].strip() for m in _DOMAINES.finditer(p))):
        f["domaines"] = dits[:400]
    return json.dumps(f, ensure_ascii=False, separators=(",", ":"))


def lire(brut) -> dict:
    """La fiche telle que `conditions.juger` l'attend. {} quand il n'y en a pas."""
    try:
        f = json.loads(brut or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(f, dict) or not (f.keys() - {"v"}):
        return {}
    if f.pop("v", 1) != LECTURE:
        f.pop("argent", None)
    f["age_au"] = date.fromisoformat(f["age_au"]) if f.get("age_au") else None
    f["test"] = tuple(f["test"]) if f.get("test") else None
    f["argent"] = {k: tuple(v) for k, v in (f.get("argent") or {}).items()}
    return {"maxis": [], "allocations": [], "dates": [], **f}


_POSTES_DE_FRAIS = {"billet": "voyage", "logement": "logement", "repas": "repas", "visa": "visa"}


def a_savoir(f: dict) -> list:
    """Ce que la fiche dit en clair, pour la page de l'offre et pour la chaîne : [{nom, texte}]. Un poste dont la page ne parle pas n'y est pas.
    « Selon l'annonce » : un site relais écrit parfois « entièrement financé » d'un programme qui verse seulement une indemnité."""
    par = defaultdict(list)
    for poste, (etat, _) in (f.get("argent") or {}).items():
        if poste in _POSTES_DE_FRAIS:
            par[etat].append(_POSTES_DE_FRAIS[poste])
    mini, maxis = f.get("mini") or 0, f.get("maxis") or []
    au = f" au {_date_fr_courte(f['age_au'].isoformat())}" if f.get("age_au") else ""
    age = f"{mini} à {max(maxis)} ans{au}" if mini and maxis else f"{max(maxis)} ans au plus{au}" if maxis else ""
    return [{"nom": nom, "texte": texte} for nom, texte in (("Âge", age if len(set(maxis)) < 2 else ""), *((nom, ", ".join(par[etat])) for nom, etat in (
        ("Pris en charge selon l'annonce", "paye"), ("Remboursé après coup selon l'annonce", "rembourse"), ("À ta charge", "charge")))) if texte]


def completer(offre: dict) -> None:
    """Ce que la fiche ajoute à une annonce relue de la base : à qui elle s'ouvre, ses niveaux, ses domaines."""
    if offre.get("type") not in PROGRAMMES:
        return
    f = lire(offre.get("conditions"))
    offre["domaines"] = f.get("domaines") or ""
    offre["niveaux"] = offre.get("niveaux") or ",".join(niveaux(offre.get("titre") or ""))
    if not offre.get("tous_domaines"):
        offre["tous_domaines"] = int(_pour_tous(offre.get("titre") or "", offre["type"], bool(f.get("ouvert")), offre["domaines"]))


def pour_tous(titre: str, genre: str, fiche: dict) -> bool:
    return _pour_tous(titre, genre, bool(fiche.get("ouvert")), fiche.get("domaines") or "")


@lru_cache(maxsize=4000)
def _pour_tous(titre: str, genre: str, ouvert: bool, domaines: str) -> bool:
    """Le programme ne choisit pas de métier : il le dit dans son texte, ou son titre ne nomme aucun sujet."""
    if genre not in PROGRAMMES:
        return False
    t = plie(titre)
    if pertinence.nomme_un_metier(t) or _PAS_POUR_TOUS.search(t) or _LISTE.search(t) or (genre == "formation" and not _RENCONTRE.search(t)):
        return False
    if ouvert or _TOUS.search(t):
        return True
    m = _UN_SUJET.search(t)
    return bool(_POUR_TOUS.search(t)) and not pertinence.nomme_un_metier(domaines) and not (m and not conditions.so.pays_dans(m[1], phrase=False))
