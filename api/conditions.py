"""Vérifier une opportunité que quelqu'un a vue passer : lire ses conditions, et les confronter à la personne.

Quelqu'un demande « c'est vrai ? », « je suis éligible ? », « c'est le 22 ou le 29 ? ». Ces questions partaient au modèle d'IA sans
aucune source : il répondait de mémoire, ou pas du tout. Ici on lit la page de l'organisme, au moment de la question. Rien n'est
retenu d'avance : ni date, ni montant, ni condition. On garde seulement l'ADRESSE où les lire.

Module pur : du texte entre, un constat sort. Aucun réseau, aucun modèle d'IA, aucune session.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta

import pertinence
import sources_officielles as so
from dates import _date_fr_courte
from texte import nom_cite, sans_ses_mots


def _plie(t: str) -> str:
    t = re.sub("[\u2010-\u2015]", "-", str(t or ""))                     # « 18–35 ans » : le tiret se perdait, et se lisait « 1835 »
    t = unicodedata.normalize("NFD", t.replace("’", "'").replace("‘", "'")).encode("ascii", "ignore").decode()
    return re.sub(r"[ \t]+", " ", t).lower().strip()


# ── 1. Où lire ────────────────────────────────────────────────────────────────────────────────────
# (reconnaître, nom affiché, pages de l'organisme). Adresses ouvertes et lues le 27/12/2026, sauf « fermée » : le site refuse les robots,
# on donne le lien sans essayer. Un programme absent d'ici se cherche sur le web.
PAGES = [
    (r"\b(?:ompi|wipo)\b(?=.*\b(?:stages?|stagiaires?|intern\w*)\b)|\b(?:stages?|intern\w*)\b.{0,40}\b(?:ompi|wipo)\b", "Stage à l'OMPI (WIPO)",
     ["https://www.wipo.int/en/web/working-at-wipo/internship-program"]),
    (r"\bthe\s+bridge\b(?=.*\b(?:entrepreneurs?|founders?|startups?|san\s+francisco|ef)\b)|\bentrepreneurs?\s+first\b", "The Bridge (Entrepreneurs First)",
     ["https://join-thebridge.com/faq", "https://join-thebridge.com/apply"]),
    (r"\bhansen\s+(?:summer\s+)?(?:leadership\s+)?institute\b", "Hansen Leadership Institute",
     ["https://hansenleadershipinstitute.org/faq/", "https://hansenleadershipinstitute.org/apply-now/"]),
    (r"\bkaust\b", "KAUST", ["https://admissions.kaust.edu.sa/how-to-apply/entry-requirements",
                             "https://admissions.kaust.edu.sa/how-to-apply/admission-timelines"]),
    (r"\bgates[\s-]+cambridge\b", "Gates Cambridge", ["https://www.gatescambridge.org/apply/frequently-asked-questions/",
                                                      "https://www.gatescambridge.org/apply/timeline/"]),
    (r"\bclarendon\b", "Clarendon (Oxford)", ["fermée https://www.ox.ac.uk/clarendon"]),
    (r"\bstipendium\s+hungaricum\b", "Stipendium Hungaricum", ["https://stipendiumhungaricum.hu/partners/"]),
    (r"\bicp\s+connect\b|\bvlir[\s-]*uos\b", "ICP Connect (VLIR-UOS)", ["https://www.vliruos.be/get-funded/study-scholarships",
                                                                      "https://www.vliruos.be/country-list-icp-scholarships"]),
    (r"\bcyberus\b", "CYBERUS (Erasmus Mundus)", ["https://master-cyberus.eu/admission/intake-conditions",
                                                 "https://master-cyberus.eu/faq/is-an-english-language-certificate-mandatory-what-is-the-minimum-score-"]),
    (r"\berasmus\s+mundus\b", "Erasmus Mundus", ["https://www.eacea.ec.europa.eu/scholarships/erasmus-mundus-catalogue_en"]),
    # Le site de l'UNESCO demande de prouver qu'on n'est pas un robot : on n'essaie pas.
    (r"\bunesco\b(?=.*\b(?:stages?|stagiaires?|intern\w*)\b)|\b(?:stages?|intern\w*)\b.{0,40}\bunesco\b", "Stage à l'UNESCO",
     ["https://www.unesco.org/en/careers/other-opportunities"]),
    (r"\bone\s+million\s+prompters\b", "One Million Prompters", ["https://omp.dub.ai/"]),
]
# Des noms que l'on cite sans rien d'autre. Leur adresse n'a pas été relue : on les cherche sur le web au moment de la question.
PAGES += [(motif, nom, []) for motif, nom in (
    (r"\bchevening\b", "Chevening Scholarship"), (r"\bcommonwealth\b(?=.*\b(?:bourses?|scholarships?|faisables?|programmes?)\b)|\b(?:bourses?|scholarships?)\b.{0,20}\bcommonwealth\b", "Commonwealth Scholarship"),
    (r"\b(?:bourses?|programme|excellence)\b.{0,20}\beiffel\b|\beiffel\b(?=.*\b(?:bourses?|scholarships?)\b)", "Bourse France Excellence Eiffel"), (r"\byali\b|\byoung\s+african\s+leaders\b", "Young African Leaders Initiative"),
    (r"\btony\s+elumelu\b|\btef\b(?=.*\b(?:entrepreneurs?|startups?)\b)", "Tony Elumelu Foundation"), (r"\bfulbright\b", "Fulbright"),
    (r"\bmastercard\s+foundation\b", "Mastercard Foundation Scholars"), (r"\b(?:bourses?|programme|scholarships?)\b.{0,20}\bdaad\b|\bdaad\b(?=.*\b(?:bourses?|scholarships?)\b)", "DAAD Scholarship"),
    (r"\bturkiye\s+burslari\b", "Türkiye Bursları"), (r"\bmandela\s+washington\b", "Mandela Washington Fellowship"))]
# Ce n'est pas un programme, c'en est une famille : aucune page ne dit les conditions de tous.
FAMILLES = {"Erasmus Mundus": "Ce n'est pas une bourse mais plus de cent masters : chacun a ses dates et son test de langue. Donne-moi le nom d'un master et je lis sa page."}


# ── 2. La demande ─────────────────────────────────────────────────────────────────────────────────
_QUESTION = re.compile(
    r"\b(?:eligibles?|admissibles?|c'est\s+(?:vrai|serieux|fiable|bon|quoi\s+(?:les\s+)?(?:conditions?|dates?))|est-ce\s+(?:vrai|serieux|fiable)|vraiment|arnaque|vaut\s+(?:le\s+coup|la\s+peine)|"
    r"(?:je\s+peux|puis-je|peut-on|on\s+peut|puis\s+je)\s+(?:y\s+)?(?:postuler|candidater|participer|tenter)|date\s+limite|deadline|cloture|conditions?|criteres?|pris(?:es?)?\s+en\s+charge|"
    r"finance(?:e|es|s)?|faisables?|pour\s+moi|(?:tu\s+en|vous\s+en|en)\s+pense[sz]?|pense[sz]?[ -](?:tu|vous)|avis\s+sur|(?:tu|vous)\s+connais\w*|connais\w*[ -](?:tu|vous)|verifie[rsz]?)\b")
# Le mot qui dit qu'un nom propre est celui d'un programme. « Orange Bénin » n'en a pas, « Impact AI Fellowship » si.
_GENRE = (r"(?:Fellowships?|Scholarships?|Internships?|Intern|Institute|Leadership|Program(?:me)?s?|Summit|Academy|Academie|Awards?|Prize|Prix|Grants?|Challenge|"
          r"Bootcamp|Residency|Accelerator|Incubat\w+|Foundation|Fondation|Bourses?|Stage|Concours|Masters?|Residence|Forum|Prompters)")
_MOT = r"(?:[A-Z](?:[\w'’&-]|\.(?=\w))*|20\d\d)"
_LIEN = r"(?:[ \t]+(?:de|du|des|d'|of|for|the|and|et|en|in|à|la|le|les)[ \t]+|[ \t]+)"          # sur une seule ligne
_NOM = re.compile(rf"{_MOT}(?:{_LIEN}{_MOT}){{0,7}}")
_CITE = re.compile(r"[«\"“]\s*([^»\"”]{4,160}?)\s*[»\"”]")


def _nom_propre(texte: str) -> str:
    """« Impact AI Fellowship 2027 » dans une phrase. Il faut un mot de genre, et au moins un autre qui le distingue."""
    for m in _NOM.finditer(texte):
        nom = re.sub(r"^(?:J'ai|Je|Le|La|Les|Un|Une|Bonjour|Salut|Est-ce|Que|Quelle?|C'est)\s+", "", m.group(0)).strip(" .,'")
        # « Impact AI Fellowship 2027 du HIIG à Berlin » : le nom s'arrête avant l'organisme et la ville.
        nom = re.sub(r"^(.*?\b(?:Fellowships?|Scholarships?|Internships?|Intern|Institute|Summit|Awards?|Grants?|Program(?:me)?s?|Bootcamp)\b(?:\s+20\d\d)?)\s+(?:du|de|d'|à|in|at|en)\b.*$", r"\1", nom)
        # « Stage à Paris », « Master en Informatique » : un genre, un lieu, un métier. Personne ne porte ce nom.
        propres = [x for x in re.findall(r"[\w'’&-]+", so.retire_lieux(nom)) if not re.fullmatch(rf"{_GENRE}|Opportunit[ée]s?|20\d\d|\w{{1,3}}", x) and not pertinence.est_un_metier(x)]
        if not propres and re.search(r"\b(?:Stage|Bourses?|Masters?|Concours|Forum|Prix)\b", nom):
            continue
        mots = nom.split()
        if len(mots) >= 2 and re.search(rf"\b{_GENRE}\b", nom) and any(not re.fullmatch(rf"{_GENRE}|20\d\d|d[eu]s?|of|en|in|à|l[ea]s?", x) for x in mots):
            return nom[:80]
    return ""


def demande(texte: str) -> list:
    """Les programmes nommés dont la personne veut savoir ce qu'ils valent : [(nom, pages)], ou []. Six au plus.

    Il faut un nom ET une question. « Je cherche une bourse au Canada » n'a pas de nom ; « Erasmus Mundus » seul reste au conseiller."""
    brut = str(texte or "").strip()
    p = _plie(brut)
    if brut.startswith("/") or len(p) > 1500 or not _QUESTION.search(p):
        return []
    trouves = sorted(((m.start(), nom, pages) for motif, nom, pages in PAGES if (m := re.search(motif, p, re.S))), key=lambda x: x[0])
    if trouves:
        # « Erasmus Mundus CYBERSURE » nomme un master : c'est lui qu'on cherche, pas la famille.
        if (m := re.search(r"\bErasmus\s+Mundus\s+(?!20\d\d)([A-Z][\w+-]{2,})", brut)) and _plie(m[1]) not in ("cyberus", "joint"):
            trouves = [(i, f"Erasmus Mundus {m[1]}", []) if n == "Erasmus Mundus" else (i, n, pg) for i, n, pg in trouves]
        noms = [n for _, n, _ in trouves]
        # CYBERUS est un Erasmus Mundus : le nom précis suffit.
        return [(n, list(pg)) for _, n, pg in trouves if not (n == "Erasmus Mundus" and any("(Erasmus Mundus)" in x for x in noms))][:6]
    for cite in _CITE.findall(brut):
        titre = re.split(r"\s+[—–|]\s+|\s*[.:]\s", cite)[0].strip()
        if re.search(rf"\b(?:programmes?|bourses?|stages?|concours|formations?|fellowship)\s+[«\"“]\s*{re.escape(titre)}", brut, re.I) and re.match(rf"{_MOT}\s+{_MOT}", titre):
            return [(titre[:80], [])]
        if _nom_propre(titre) or re.search(rf"\b{_GENRE}\b", titre, re.I) and len(titre.split()) >= 3:
            return [(titre[:80], [])]
    if (m := re.search(r"\b[Bb]ourses?\b[^.?!]{0,80}?\b(Universit[ée](?:\s+(?:de|d'|du|des|la|le)?\s*[A-ZÉ][\wéèêëàâîïôûç-]+){1,4})", brut)):
        return [(f"Bourse {m[1]}", [])]
    # Une annonce entière cite aussi l'organisateur, la ville, le sommet : le nom qu'elle se donne passe devant.
    nom = (nom_cite(brut) if len(p) > 200 else "") or _nom_propre(brut)
    return [(nom, [])] if nom else []


_MOIS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()
_MONTHS = "january february march april may june july august september october november december".split()
_RANG = {**{m: i for i, m in enumerate(_MOIS, 1)}, **{m: i for i, m in enumerate(_MONTHS, 1)}, **{m[:3]: i for i, m in enumerate(_MONTHS, 1)},
         "sept": 9, "janv": 1, "fev": 2, "fevr": 2, "avr": 4, "juil": 7, "dec": 12}
_NOM_MOIS = "|".join(sorted(_RANG, key=len, reverse=True))
_DATE = re.compile(rf"\b(?P<j>\d{{1,2}})(?:er|st|nd|rd|th)?(?:\s+(?:of\s+)?|-)(?P<m>{_NOM_MOIS})\b\.?,?(?:\s+|-)?(?P<a>20\d\d)?|"
                   rf"\b(?P<m2>{_NOM_MOIS})\b\.?\s+(?P<j2>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<a2>20\d\d))?|"
                   r"\b(?P<a3>20\d\d)-(?P<m3>\d\d)-(?P<j3>\d\d)\b|\b(?P<j4>\d{1,2})[/.](?P<m4>\d{1,2})[/.](?P<a4>20\d\d)\b")


def _dates(plie: str, jour: date | None = None) -> list:
    """[(place, date)] dans un texte plié. Sans année, la prochaine à venir ou la dernière passée de peu, et seulement si `jour` est donné."""
    out = []
    for m in _DATE.finditer(plie):
        g = m.groupdict()
        j, mo, an = (g["j"] or g["j2"] or g["j3"] or g["j4"]), (g["m"] or g["m2"] or g["m3"] or g["m4"]), (g["a"] or g["a2"] or g["a3"] or g["a4"])
        mo = int(mo) if mo.isdigit() else _RANG[mo]
        if not an and not jour:
            continue
        try:
            le = date(int(an) if an else jour.year, mo, int(j))
            if not an and (jour - le).days > 60:
                le = le.replace(year=le.year + 1)
        except ValueError:
            continue
        out.append((m.start(), m.end(), le))
    return out


_PARLE_DE_SOI = re.compile(r"\bje\s+(?:cherche|suis(?!\s+(?:eligible|admissible))|recherche|veux|souhaite|voudrais|m'appelle)\b|\bj'ai\b|\bmon\s+(?:cv|profil|parcours)\b")


# « Le 22 ou le 29 décembre ? » : elle demande, elle ne colle pas une annonce. Lire sa question comme une source trancherait à sa place.
_HESITE = re.compile(rf"\b\d{{1,2}}(?:er)?(?:\s+(?:{_NOM_MOIS}))?\s+ou\s+(?:bien\s+)?(?:le\s+)?\d{{1,2}}\b")


def annonce_sans_nom(texte: str, seuil: int = 2) -> list:
    """Une annonce collée sans question ni nom de programme : on la lit quand même, si elle pose au moins deux conditions.
    Une seule suffit pour une photo : on sait déjà que c'en est une."""
    texte = sans_ses_mots(texte, lambda x: _PARLE_DE_SOI.search(_plie(x)))
    p = _plie(texte)
    if len(p) < 200 or len(p) > 6000 or p.startswith("/") or _PARLE_DE_SOI.search(p) or _HESITE.search(p):
        return []
    c = lire(texte, date.min)
    dit = [c.get("test"), c["maxis"] or c.get("mini"), c["dates"], c["argent"] or c["allocations"] or c.get("gratuit"), c.get("recent") or c.get("temps_plein")]
    return [(nom_cite(texte) or _nom_propre(str(texte)) or "Cette annonce", [])] if sum(map(bool, dit)) >= seuil else []


def connu(nom: str) -> tuple:
    """(nom affiché, pages) d'un programme dont on a l'adresse, sinon ("", [])."""
    p = _plie(nom)
    return next(((n, list(pages)) for motif, n, pages in PAGES if re.search(motif, p, re.S)), ("", []))


def dates_dites(texte: str, jour: date) -> list:
    """Les dates que la personne a lues quelque part. « le 22 ou le 29 décembre » en fait deux."""
    p = re.sub(rf"\b(\d{{1,2}})(?:er)?\s+(?:ou|et|/)\s+(?:bien\s+)?(?:le\s+|au\s+)?(\d{{1,2}})(?:er)?\s+({_NOM_MOIS})\b", r"\1 \3 ou \2 \3", _plie(texte))
    return sorted({d for *_, d in _dates(p, jour)})


# ── 3. Lire la page ───────────────────────────────────────────────────────────────────────────────
_TESTS = re.compile(r"\b(IELTS|TOEFL|TOEIC|Duolingo|PTE|TCF|TEF|DELF|DALF|Linguaskill|Cambridge\s+(?:C1|C2|English|General\s+English))\b", re.I)
_SANS_TEST = re.compile(r"\b(?:no|not|without|n'est\s+pas|pas\s+d[e'])\b[^.]{0,60}\b(?:ielts|toefl|test\s+score|english\s+(?:language\s+)?test)\b|"
                        r"\b(?:ielts|toefl|english\s+(?:language\s+)?test)\b[^.]{0,40}\b(?:not\s+(?:required|mandatory|needed)|n'est\s+pas\s+(?:exige|requis|obligatoire))\b")
_AILLEURS = re.compile(r"\bbut\s+(?:the\s+)?(?:universit\w+|programme?s?|cours\w*|institution\w*)\b[^.]{0,40}\b(?:do|does)\b")
_APRES = re.compile(r"\b(?:only\s+)?if\s+you\s+have\s+been\s+selected\b|\bonce\s+(?:you\s+(?:are|have\s+been)\s+)?(?:selected|admitted)\b")
_FR_SUFFIT = re.compile(r"\b(?:knowledge|proficien\w+|command|fluen\w+|written|spoken)\b[^.]{0,60}\benglish\s+(?:and\s*/\s*or|or)\s+french\b|\bfrench\s+(?:and\s*/\s*or|or)\s+english\b|\banglais\s+(?:et\s*/\s*ou|ou)\s+(?:le\s+|en\s+)?francais\b|\bfrancais\s+(?:et\s*/\s*ou|ou)\s+(?:l'|en\s+)?anglais\b")

_ENTRE = r"(\d{2})\s*(?:-|to|and|a|et|/)\s*(\d{2})"
_AGES = [
    (re.compile(rf"\b(?:between|aged?|entre|de|be|ages?)\s+(?:the\s+ages?\s+of\s+)?{_ENTRE}\s*(?:years?|yrs?|ans)?\b(?=[^.]{{0,25}}\b(?:years?|yrs?|ans|old|age)\b)|\b{_ENTRE}\s+(?:years?\s+(?:old|of\s+age)|ans)\b|"
                rf"\b(?:aged|ages|agee?s?\s+de)\s+(?:between\s+|from\s+|entre\s+)?{_ENTRE}\b"), "entre"),
    (re.compile(r"\b(?:under|below|(?:cannot|can\s*not|must\s+not)\s+be\s+older\s+than|younger\s+than|moins\s+de|not\s+(?:be\s+)?older\s+than|maximum\s+age(?:\s+is|\s*:)?|age\s+limit(?:\s+is|\s*:)?|no\s+older\s+than|limite\s+d'age(?:\s+de|\s*:)?)\s+(\d{2})\b(?=\s+(?:as\s+of|on|by|au)\b|[^.]{0,20}(?:years?|ans|old|age)|\s*[.,;)]|$)"), "max"),
    (re.compile(r"\b(?:at\s+least|over|minimum\s+age(?:\s+is|\s*:)?|au\s+moins|plus\s+de|minimum)\s+(\d{2})\s+(?:years?|ans)\b(?!\s+(?:of\s+)?(?:(?:professional|work|relevant)\s+)?experience|\s+d'experience)"), "min"),
]

# « 38 % des jeunes de 18 à 24 ans » est un chiffre ; « une catégorie pour les 18-30 ans » laisse l'autre ouverte à tous.
_PAS_UNE_LIMITE = re.compile(r"\bper\s?cent\b|\d\s?%|\bpour\s?cent\b|\bcategor(?:y|ies?)\b")

_ARGENT = [
    ("billet", re.compile(r"\b(?:airfare|air\s+tickets?|flights?|(?:air|return|round[\s-]trip|international|economy)\s+(?:travel|transport)|travel(?:ling)?(?!\s+(?:insurance|documents?|bans?|advice|restrictions?|history|agen\w+|opportunit\w+|experiences?|the\s+world|abroad))(?:\s+(?:expenses?|costs?|allowance|grant))?|transport(?:ation)?\s+to(?!\s+(?:and\s+from\s+)?(?:the\s+|your\s+)?(?:school|campus|class\w*|universit\w+|work)\b)|billets?(?:\s+d'avion)?|frais\s+de\s+voyage)\b")),
    ("logement", re.compile(r"\b(?:housing|accommodation|lodging|room\s+and\s+board|logement|hebergement)\b")),
    # « Food » est le plus souvent un métier : « food science », « fresh food for communities ».
    ("repas", re.compile(r"\b(?:meals?|free\s+food|food\s+(?:costs?|expenses?|allowance|stipend)|food,?\s+(?:(?:and|or|&)\s+)?(?:accommodation|lodging|housing|transport|drinks?)|(?:accommodation|lodging|housing|workspace|transport),?\s+(?:(?:and|or|&)\s+)?food(?=\s*(?:[,.;)]|and\b|$))|(?:full|half|and)[\s-]+board(?!\s+member)|repas|restauration)\b")),
    ("allocation", re.compile(r"\b(?:stipend|monthly\s+allowance|living\s+allowance|allocation|indemnite|salaire|remuneration|bourse\s+(?:fixe|mensuelle|annuelle|d'un\s+montant|de(?=\s+\d)))\b")),
    ("visa", re.compile(r"\bvisas?\b")),
]
_REMBOURSE = re.compile(r"\breimburs\w+|\brembours\w+")
_NON_PAYE = re.compile(r"\bunpaid\b|\bnot\s+remunerate\w*|\bno\s+(?:compensation|remuneration|salary|stipend)\b|\bnon\s+remunere\w*|\bnot\s+paid\b")
# Dit en toutes lettres que ce n'est pas payé. Passe avant tout le reste : jusqu'au 02/01/2027, « visa fees are not covered » se lisait « visa : pris en
# charge », et « l'hébergement n'est pas pris en charge » aussi.
_PAS_PAYE = re.compile(r"\b(?:not|never|nor|n't|cannot)\s+(?:\w+\s+){0,2}?(?:cover(?:ed|s)?|includ(?:ed?|es|ing)|provid(?:ed?|es)|fund(?:ed|s)?|reimburs(?:ed?|es)|paid\s+for)\b|\bneither\b[^.]{0,80}\b(?:cover|includ|provid|paid)\w*|"
                       r"\bexclud(?:ed|es|ing)\b|\b(?:except|sauf)\b|\ba\s+l'exception\b|\b(?:pas|non|jamais|ni)\s+(?:\w+\s+)?(?:pris(?:es?)?\s+en\s+charge|couvert(?:e?s?)|inclus(?:es?)?|compris(?:es?)?|finance(?:e?s?)|rembourse(?:e?s?)|fourni(?:e?s?)|prevu(?:e?s?))\b|"
                       r"\bne\s+(?:couvre|comprend|prend|rembourse|finance)(?:nt)?\s+(?:pas|ni)\b|\bhors\s+(?:billets?|transport|visa|hebergement|repas)\b")
_A_TA_CHARGE = re.compile(r"\b(?:arrang|pay|cover|fund|financ|bear|buy|book)\w*\s+(?:for\s+)?(?:all\s+(?:of\s+)?)?(?:their|your)\s+own\b|\b(?:ses|leurs?|vos|tes|votre|ton)\s+propres?\s+(?:frais|billets?|moyens)\b|\bresponsib\w+\s+(?:for|of)\b|\bat\s+(?:their|your)\s+own\b|\bown\s+expense\b|\barrange\s+and\s+(?:finance|pay)\b|\b(?:borne|covered|paid|met|funded|arranged)\s+by\s+(?:the\s+)?(?:interns?|participants?|candidates?|applicants?|students?|fellows?|delegates?|themselves|yourself)\b|"
                          r"\b(?:must|should|have\s+to|need\s+to)\s+(?:\w+\s+)?(?:plan|budget|pay)\s+for\b|"
                          r"\ba\s+(?:la|ta|votre|leur|vos)\s+(?:propres?\s+)?(?:charge|frais)\b(?!\s+(?:de\s+l'|du\s+|des\s+)?(?:organis|fondation|programme|universit))")
_PAYE_PAR_EUX = re.compile(r"\ba\s+la\s+charge\s+(?:de\s+l'|de\s+la\s+|du\s+|des\s+)?(?:organis|fondation|programme|universit)")
_PAYE = re.compile(r"\b(?:cover(?:s|ed|ing)?|includ(?:ed?|es)|provid\w+|fully\s+(?:funded|paid)|free|pris(?:es?)?\s+en\s+charge|prend\s+en\s+charge|couvre(?:nt)?|couvert(?:e?s?)|offert(?:e?s?)|compris(?:es?)?|inclus(?:es?)?|paid\s+(?:by|for)|receive)\b")
# « Passer douze mois aux États-Unis, including travel » ne paie rien ; « the bursary covers fees, including travel », si.
_FINANCE = re.compile(r"\b(?:cover|fund|provid|receiv|offer|award|benefit|package|paid|pays|couvr|finance)\w*")
_CONTRIBUE = re.compile(r"\b(?:contribut\w+|toward|partially|partiel\w*|soutien\s+financier|aide\s+financiere|financial\s+support)\b")
_SOMME = re.compile(r"(?:(?:US\s*\$|USD|\$|€|EUR|£|GBP|CHF)\s*\d[\d\s,.]*\d(?:\s*k\b)?|\d[\d\s,.]*\d\s*(?:US\s*\$|USD|€|euros?|EUR|£|GBP|CHF|Swiss\s+francs|francs\s+suisses|F?\s?CFA|XOF|dollars?))", re.I)
_PLAFOND = re.compile(r"\b(?:up\s+to|maximum(?:\s+of)?|jusqu'a|dans\s+la\s+limite\s+de)\b")
_AU_FIL = re.compile(r"\brolling\s+basis\b|\bau\s+fil\s+de\s+l'eau\b|\b(?:no\s+(?:fixed\s+)?deadline|sans\s+date\s+limite)\b|\bopen\s+(?:all\s+year|year[- ]round)\b")
_PARTS = re.compile(r"\b(\d{1,2}(?:[.,]\d)?)\s*%\s*(?:of\s+)?(?:equity|via|stake|du\s+capital|SAFE)|\bequity\b[^.\n]{0,80}?\b(\d{1,2}(?:[.,]\d)?)\s*%", re.I)


_BARRIERE = re.compile(r"\bhuman\s+visitor\b|\bcaptcha\b|\bnot\s+a\s+robot\b|\bverify\s+you\s+are\s+human\b|\baccess\s+denied\b|\bsupport\s+id\s+is\b|\benable\s+javascript\b", re.I)


def lisible(texte: str) -> bool:
    """Une page qui demande si l'on est un robot, ou presque vide, n'a pas été lue. La dire « muette » serait faux."""
    t = str(texte or "").strip()
    return len(t) >= 300 and not (len(t) < 2500 and _BARRIERE.search(t))


def _phrases(texte: str) -> list:
    return [x.strip() for x in re.split(r"\n+|(?<=[.!?;])\s+(?=[A-ZÀ-Ý«\"])", str(texte or "")) if x.strip()]


def _somme(phrase: str) -> str:
    m = _SOMME.search(phrase)
    s = re.sub(r"\s+", " ", m.group(0)).strip(" .,") if m else ""
    if not s:
        return ""
    # Une seule écriture, et la nôtre : « $125k » → « 125 000 $ », « 1,645 Swiss francs » → « 1 645 CHF ».
    nombre = re.sub(r"[\s,.](?=\d{3}\b)", "", re.sub(r"[^\d\s,.]", "", s).strip(" .,"))
    if re.search(r"\d\s*k\b", s, re.I):
        nombre += "000"
    devise = next((d for motif, d in (("chf|swiss|suisse", "CHF"), (r"\$|usd|dollar", "$"), ("€|eur", "€"), ("£|gbp", "£"), ("cfa|xof", "FCFA")) if re.search(motif, s, re.I)), "")
    return f"{int(nombre):,}".replace(",", " ") + f" {devise}" if nombre.isdigit() else s


# « 23:59 East Africa Time » : à Cotonou, il est 21 h 59. Qui lit « 30 mai » et attend le soir arrive trop tard.
_FUSEAUX = (("EAT|(?:East|Eastern) Africa[n]? Time|d['’]Afrique de l['’]Est|de (?:Nairobi|Kigali|Kampala|Dar es Salaam|Addis.Abeba)", 3, "heure d'Afrique de l'Est"),
            ("WAT|West Africa[n]? Time|d['’]Afrique de l['’]Ouest|(?:de|du) (?:Cotonou|Lagos|Niamey|Douala|Yaound[ée]|Libreville|Porto-Novo|B[ée]nin)", 1, "heure de Cotonou"),
            ("SAST|CAT|South Africa[n]? (?:Standard )?Time|Central Africa[n]? Time|de (?:Pretoria|Johannesburg|Harare|Lusaka)", 2, "heure d'Afrique australe"),
            ("GMT|UTC|Greenwich|(?:temps )?universel|de (?:Dakar|Abidjan|Lom[ée]|Bamako|Ouagadougou|Accra|Conakry)", 0, "heure GMT"),
            ("AoE|Anywhere on Earth", -12, "partout sur Terre"))
_HEURE = re.compile(r"(?<![\d:])([01]?\d|2[0-3])(?:\s?[:hH.]\s?([0-5]\d))?\s?([AaPp]\.?[Mm]\b\.?)?[\s,(]{0,3}(?:heure\s+)?(?:" + "|".join(f"(?P<f{i}>{motif})" for i, (motif, _, _) in enumerate(_FUSEAUX)) + r")(?![A-Za-zà-ÿ])")
# Pays qui ne changent pas d'heure. L'Europe, le Maroc et l'Égypte changent : on donne alors l'heure de la page, sans la convertir.
_DECALAGE = {**dict.fromkeys("sn ci tg ml bf gm gn gh mr sl lr gw".split(), 0), **dict.fromkeys("bj ne ng cm ga td cf cg gq tn dz ao".split(), 1),
             **dict.fromkeys("rw bi za zm zw mw mz bw na".split(), 2), **dict.fromkeys("ke tz ug et so dj mg km".split(), 3)}


def heure_de_cloture(texte: str, fin: date) -> tuple:
    """(heure, minutes, décalage, nom du fuseau), ou () quand la page n'en dit pas une, ou en dit plusieurs. L'heure doit toucher la date limite :
    un webinaire a la sienne."""
    vues, texte = set(), str(texte or "")
    for m in _HEURE.finditer(texte):
        avant, apres = _dates(_plie(texte[max(0, m.start() - 45):m.start()])), _dates(_plie(texte[m.end():m.end() + 30]))
        if not m[2] and not m[3] or fin not in (*(d for *_, d in avant[-1:]), *(d for i, _, d in apres[:1] if i <= 6)):
            continue
        h = int(m[1]) % 12 + (12 if m[3][0] in "pP" else 0) if m[3] else int(m[1])
        i = next(i for i in range(len(_FUSEAUX)) if m[f"f{i}"])
        vues.add((h, int(m[2] or 0), *_FUSEAUX[i][1:]))
    instants = {(h - d) * 60 + mn for h, mn, d, _ in vues}
    return min(vues) if len(instants) == 1 else ()


def _heure_dite(h: int, mn: int) -> str:
    return f"{h} h {mn:02d}" if mn else f"{h} h"


def _chez_elle(fin: date, heure: tuple, pays: str) -> str:
    h, mn, decalage, fuseau = heure
    dit = f"Ça ferme à {_heure_dite(h, mn)}, {fuseau}"
    if pays not in _DECALAGE or _DECALAGE[pays] == decalage:
        return dit + "."
    ici = datetime(fin.year, fin.month, fin.day, h, mn) + timedelta(hours=_DECALAGE[pays] - decalage)
    jour = "" if ici.date() == fin else f"le {_date_fr_courte(ici.date().isoformat())} à "
    return f"{dit} : {jour}{_heure_dite(ici.hour, ici.minute)} {so.dans_pays(pays)}."


_LIMITE = re.compile(r"\b(?:deadline|apply\s+by|apply\s+before|due\s+by|closing\s+date|closes?\s+on|applications?\s+close|date\s+limite|date\s+de\s+cloture|cloture|submission\s+date|(?:available|open|valid)\s+(?:until|till)|jusqu'au)\b(?!\s+(?:to\s+accept|pour\s+accepter))|\bsubmission\s+deadline\b")
_LISTE = re.compile(r"\b(?:country\s+list|list\s+of\s+(?:eligible\s+)?countries|eligible\s+countries|sending\s+partners?|pays\s+eligibles|liste\s+des\s+pays)\b")


# « L'annonce ne précise pas si le logement est fourni » : ni payé, ni à ta charge.
_TAIT = re.compile(r"\b(?:not|n't|without|pas)\b[^.]{0,30}\b(?:specif\w+|mention\w*|stat(?:e|ed|ing)|indicat\w+|confirm\w*|clear|information|details|figures|precis\w+|indiqu\w+)\b|\bwhether\b|\bask\w*\s+(?:about|if)\b|\bquestions?\s+(?:about|concerning|regarding)\b|^(?:unlike|contrairement)\b")
_SANS_PARRAIN = re.compile(r"\b(?:not|cannot|can't|without|no|unable\s+to|sans|aucune?)\b[^.]{0,40}\bsponsor\w*")

# Une page range ce qu'elle paie en listes : un titre, puis des lignes qui ne répètent pas « pris en charge ». Le titre vaut pour ses lignes.
_RUBRIQUE_A_CHARGE = re.compile(r"\bnot\s+(?:be\s+)?(?:covered?|included?|provided?|funded)\b|\bexclu(?:ded|sions?|s)\b|\b(?:non|pas)\s+(?:couvert|pris|compris|inclus)\w*|\ba\s+(?:ta|votre|vos|leur|la)\s+charge\b|"
                                r"\bown\s+expense\b|\byou\s+(?:must\s+|will\s+|need\s+to\s+)?pay\b|\breste\w*\s+a\s+charge\b|\bresponsib\w+\s+(?:for|of)\s*:?$")
_RUBRIQUE_PAYEE = re.compile(r"\bwhat\b[^.]{0,50}\b(?:cover(?:s|ed)?|includ\w+|you(?:\s+will|'ll)?\s+(?:get|receive)|offers?)\b|\b(?:costs?|expenses?)\s+covered\b|\bbenefits?\b|\bperks\b|\bfinancial\s+(?:support|package|coverage|assistance)\b|"
                             r"\b(?:scholarships?|fellowships?|bursar(?:y|ies)|grants?|awards?|program(?:me)?s?|funding|sponsorship|fully[\s-]funded|place|internship|residency|prize|package|it|we)\b[^.]{0,40}\b(?:cover(?:s|ed|age)?|includes?|provides?|offers?|value)\b|"
                             r"\bpris(?:es?)?\s+en\s+charge\b|\bavantages?\b|\bce\s+que\s+(?:couvre|comprend|offre|finance)\b|\b(?:bourse|programme|prix|stage|formation)\b[^.]{0,30}\b(?:couvre|comprend|prend\s+en\s+charge|offre|finance)\b")
_INTRODUIT = re.compile(r"^(?:these|this|they|that|which|includ\w+|ils?|elles?|cela|ceux-ci|celles-ci)\b")
_PUCE = re.compile(r"^\s*([^\w\s«\"“(\['’#*$€£]{1,3}|[*](?=\s)|o(?=\s))\s*(?=\S)")
_COUPE = re.compile(r"[;.]\s|,?\s(?:but|however|while|whereas|although|mais|cependant|tandis\s+que|en\s+revanche|par\s+contre)\s|[,(]?\s?(?=\b(?:not\s+includ\w+|excluding|except|hors|sauf|a\s+l'exception)\b)")


def _lignes(texte: str):
    """(phrase, ce que la rubrique dit d'elle) : « paye », « charge », « tait » (elle ne précise pas) ou "". Un texte sans lignes n'a pas de rubrique."""
    etat = marque = ""
    for ligne in str(texte or "").split("\n"):
        if not (p := _plie(ligne)):
            continue
        puce = (m[1] if (m := _PUCE.match(ligne)) else "")
        nu, parle = p.strip(" *_:"), any(motif.search(p) for _, motif in _ARGENT)
        du_titre = "tait" if _TAIT.search(nu) else "charge" if _RUBRIQUE_A_CHARGE.search(nu) else "paye" if _RUBRIQUE_PAYEE.search(nu) else ""
        if len(p) <= 90 and not parle and not p.endswith((".", ";", ",")) and (not puce or puce != marque):
            if not _INTRODUIT.match(nu):                # « These include: » ouvre la liste de la rubrique en cours
                etat, marque = du_titre, ""
            yield ligne.strip(), ""                     # « Ages 18-35 » est court comme un titre : il se lit quand même
            continue
        ici = etat if (puce and marque in ("", puce)) or (not puce and not marque and len(p) <= 160) else ""
        if puce and etat and not marque:
            marque = puce
        # « Benefits: flight, accommodation » : le titre et sa liste sur une seule ligne.
        if (m := re.match(r"([^:]{3,70}?)\s*:\s*\S", p)) and not any(motif.search(m[1]) for _, motif in _ARGENT):
            ici = "tait" if _TAIT.search(m[1]) else "charge" if _RUBRIQUE_A_CHARGE.search(m[1]) else "paye" if _RUBRIQUE_PAYEE.search(m[1]) else ici
        for ph in _phrases(ligne):
            yield ph, ici


def _ce_quon_en_dit(extrait: str) -> str:
    for etat, motif in (("charge", _PAS_PAYE), ("paye", _PAYE_PAR_EUX), ("rembourse", _REMBOURSE), ("charge", _A_TA_CHARGE), ("contribue", _CONTRIBUE), ("paye", _PAYE)):
        if motif.search(extrait):
            return etat
    return ""


def _etat_du_poste(poste: str, p: str, m, rubrique: str = "") -> tuple:
    """Ce que le voisinage du mot dit de lui. La phrase entière trompait : « neither completed the coursework » mettait le logement à charge.
    La proposition d'abord : « nous payons le vol, mais le visa est à votre charge » dit deux choses."""
    debut = max([x.end() for x in _COUPE.finditer(p, 0, m.start())] + [0, m.start() - 110])
    fin = min([x.start() for x in _COUPE.finditer(p, m.end())] + [len(p), m.end() + 110])
    ici, autour = p[debut:fin], p[max(0, m.start() - 110):m.end() + 110]
    if rubrique == "tait" or _TAIT.search(ici) or _TAIT.match(p):
        return "", ""
    if poste == "visa" and _SANS_PARRAIN.search(ici):
        return "sans", ""
    if rubrique == "charge":
        return ("charge", "") if _ce_quon_en_dit(ici) != "rembourse" else ("rembourse", "")
    if poste == "visa":        # « Do you need a visa ? » parle du visa sans le payer
        if _PAS_PAYE.search(ici) or _A_TA_CHARGE.search(ici):
            return "charge", ""
        if re.search(r"\bvisas?\s+(?:fees?|costs?|expenses?)\b[^.]{0,40}\b(?:cover|includ|paid)|\b(?:cover|includ)\w*\b[^.]{0,40}\bvisas?\s+(?:fees?|costs?)|\bfrais\s+de\s+visas?\b[^.]{0,40}\b(?:pris|couvert|inclus|compris)|"
                     r"\b(?:couvre|prend|comprend)\w*\b[^.]{0,60}\b(?:frais\s+de\s+)?visas?\b", ici):
            return "paye", ""
        if re.search(r"\b(?:assist\w*|help|support|sponsor\w*|documentation|invitation|letters?|aid(?:e|ons)|yes)\b", ici):
            return "aide", ""
        return ("paye", "") if rubrique and len(p) <= 90 else ("", "")
    etat = _ce_quon_en_dit(ici) or rubrique or ("paye" if "including" in ici and _FINANCE.search(p) else "") or _ce_quon_en_dit(autour)
    suite = p[max(0, m.start() - 60):m.end() + 160]
    return etat, _somme(suite) if etat == "rembourse" and _PLAFOND.search(suite) else ""


def lire(texte: str, jour: date) -> dict:
    """Ce qu'une page dit de ses conditions. Une clé absente veut dire « la page n'en parle pas », jamais « ce n'est pas exigé »."""
    out: dict = {"argent": {}, "dates": [], "maxis": [], "allocations": []}
    phrases = list(_lignes(texte))
    for i, (ph, rubrique) in enumerate(phrases):
        p = _plie(ph.replace("€", " EUR ").replace("£", " GBP "))          # `_plie` ne garde que l'ASCII : ces deux signes s'y perdaient
        for motif, genre in _AGES:
            for m in motif.finditer(p):
                n = [int(x) for x in m.groups() if x]
                if _PAS_UNE_LIMITE.search(p):
                    continue
                if any(not 12 <= x <= 70 for x in n) or (len(n) == 2 and n[0] >= n[1]):
                    continue
                if genre != "max":
                    out.setdefault("mini", n[0])
                if genre != "min":
                    out["maxis"].append(n[-1])
                if (le := [d for *_, d in _dates(p)]):
                    out.setdefault("age_au", le[0])
        if re.search(r"\b(?:ielts|toefl|toeic|duolingo)\s+(?:test\s+)?(?:prep\w*|course)", p):
            continue                             # « Free TOEFL test preparation » : un cours proposé à côté, pas une condition
        if _TESTS.search(ph) or re.search(r"\btest\s+score\s+requirement|\benglish\s+(?:language\s+)?test\b", p):
            noms = [x if len(x) > 8 else x.upper() for x in _TESTS.findall(ph)]
            deja = out.get("test", ("", []))
            if _AILLEURS.search(p):
                out["test"] = ("ailleurs", [])
            elif _SANS_TEST.search(p):
                out.setdefault("test", ("non", []))
            elif noms and deja[0] != "ailleurs":
                out["test"] = ("exige", list(dict.fromkeys([*deja[1], *noms]))[:3])
        out["test_apres"] = out.get("test_apres") or bool(_APRES.search(p))
        out["fr_suffit"] = out.get("fr_suffit") or bool(_FR_SUFFIT.search(p))
        out["au_fil"] = out.get("au_fil") or bool(_AU_FIL.search(p))
        out["master"] = out.get("master") or bool(re.search(r"\bstudents?\b[^.;]{0,90}\b(?:master|advanced|graduate)|\bgraduate\s+(?:students?|programmes?)\b|\betudiants?\b[^.;]{0,60}\bmaster", p))
        out["sans_age"] = out.get("sans_age") or bool(re.search(r"\bno\s+(?:specific\s+)?age\s+(?:limit|restriction)|\baucune\s+(?:limite|restriction)\s+d'age\b|\bsans\s+limite\s+d'age\b", p))
        out["temps_plein"] = out.get("temps_plein") or bool(re.search(r"\bfull[\s-]time\b|\btemps\s+plein\b", p))
        out["gratuit"] = out.get("gratuit") or bool(re.search(r"\b(?:formation|cours|inscription|course|training|participation)\s+(?:\w+\s+)?(?:gratuite?|free)\b|\bfree\s+(?:\w+\s+){0,4}(?:course|training)\b|\bfree\s+of\s+charge\b", p))
        if (m := re.search(r"\bobtained\s+within\s+the\s+last\s+(\w+)\s+years?\b|\bdepuis\s+moins\s+de\s+(\w+)\s+ans\b", p)):
            out.setdefault("recent", {"one": "1", "two": "2", "three": "3", "un": "1", "deux": "2", "trois": "3"}.get(m[1] or m[2], m[1] or m[2]))
        if _NON_PAYE.search(p):
            out["argent"]["allocation"] = ("non", "")
        if (m := _PARTS.search(ph)) and (somme := _somme((_SOMME.findall(ph[:m.end()]) or [""])[-1])):
            out["parts"] = (somme, next(x for x in m.groups() if x).replace(".", ","))
        # « La bourse couvre-t-elle le logement ? » n'est pas une réponse. Celle qui suit l'est, quand elle commence par oui ou par non.
        if p.endswith("?"):
            suite = _plie(phrases[i + 1][0]) if i + 1 < len(phrases) else ""
            rubrique = "charge" if re.match(r"(?:no|non)\b", suite) and _ce_quon_en_dit(p) == "paye" else rubrique
            if rubrique != "charge" and not re.match(r"(?:yes|oui)\b", suite):
                continue
        for poste, motif in _ARGENT:
            for m in motif.finditer(p):
                if poste == "allocation":
                    if (s := _somme(p[m.start():m.end() + 160])) and re.sub(r"\D", "", s) not in [re.sub(r"\D", "", x) for x in out["allocations"]]:
                        out["allocations"].append(s)
                elif out["argent"].get(poste, ("contribue",))[0] in ("contribue", "aide") and (etat := _etat_du_poste(poste, p, m, rubrique))[0]:
                    out["argent"][poste] = etat
    p = _plie(texte)
    toutes = _dates(p)
    for m in _LIMITE.finditer(p):
        # Un tableau aplati se lit « 31 march 2027 submission deadline 26 april 2027 notification » : la date est avant ou après le mot.
        # La plus proche l'emporte ; à égalité, la plus tôt : se tromper dans ce sens ne fait rater aucun dossier.
        voisines = [(debut - m.end(), d) for debut, _, d in toutes if 0 <= debut - m.end() <= 90][:1]
        voisines += [(m.start() - fin, d) for _, fin, d in toutes if 0 <= m.start() - fin <= 25][-1:]
        if voisines and (le := min(voisines)[1]) not in out["dates"]:
            out["dates"].append(le)
    # Une date passée n'est pas une date absente : jusqu'au 30/12/2026, une annonce close la veille « ne donnait pas de date limite ».
    if out["dates"] and not out.get("au_fil") and (derniere := max(out["dates"])) < jour:
        out["close"] = derniere
    out["dates"] = sorted(d for d in out["dates"] if d >= jour)
    if out["dates"] and (heure := heure_de_cloture(texte, out["dates"][0])):
        out["heure"] = heure
    if _LISTE.search(p) and len(cites := so.pays_cites(texte)) >= 10:
        out["pays"] = cites
    return out


# ── 4. La personne ────────────────────────────────────────────────────────────────────────────────
_REFUSE_TEST = re.compile(r"\b(?:sans|pas\s+d[e']|aucun|ni|pas\s+besoin\s+d[e']|n'ai\s+pas\s+(?:l[e']|de|d')?|n'exigent?\s+pas|(?:qui\s+)?exigent?|demandent?|requi\w+)\s*(?:l[e']\s*|de\s+|d')?(?:ielts|toefl|test\s+d'anglais)\b")
_NE_VEUT_PAS = re.compile(r"\bne\s+veux\s+pas\b[^.]{0,60}\b(?:ielts|toefl|test\s+d'anglais)\b|\b(?:sans|pas\s+d[e'])\s*(?:ielts|toefl|test\s+d'anglais)\b|\bn'exigent?\s+pas\s+(?:l[e']\s*|de\s+)?(?:ielts|toefl|test)\b")


def sans_test(dits: str) -> bool:
    """A-t-elle dit qu'elle n'a pas de test d'anglais, ou qu'elle n'en veut pas ?"""
    return bool(_NE_VEUT_PAS.search(_plie(dits)))


def exige_test(texte: str) -> bool:
    """L'annonce exige-t-elle un test d'anglais ? Le dire pour rien priverait d'une bonne offre : il faut le mot, et aucune dispense."""
    return (lire(texte, date.min).get("test") or ("",))[0] == "exige" if _TESTS.search(str(texte or "")) else False


def age_de(dits: str, au: date) -> tuple:
    """(âge le plus bas possible, le plus haut, d'après quoi) à une date. Le Bac s'obtient rarement avant 15 ans : il ne donne qu'un plancher."""
    p = _plie(dits)
    if m := re.search(r"\bj'ai\s+(\d{2})\s*ans\b(?!\s+d'(?:experience|ancien))", p):
        return int(m[1]), int(m[1]) + 1, "ton âge"
    if (m := re.search(r"\bnee?\s+(?:le\s+[\d/ a-z]{3,20}\s+|en\s+)?((?:19|20)\d\d)\b", p)):
        return au.year - int(m[1]) - 1, au.year - int(m[1]), "ton année de naissance"
    if (m := re.search(r"\b(?:bac|baccalaureat)\b[^.\d]{0,20}\b((?:19|20)\d\d)\b", p)):
        return au.year - int(m[1]) + 15, 0, f"ton Bac en {m[1]}"
    return 0, 0, ""


def _liste(noms: list) -> str:
    return " ou ".join([", ".join(noms[:-1]), noms[-1]] if len(noms) > 1 else noms)


def juger(c: dict, dits: str, jour: date, pays: str = "") -> tuple:
    """(verdict, raisons). ❌ une condition l'écarte · ⚠️ une condition à régler · ✅ la page a parlé, et rien ne l'écarte · ❔ elle n'a rien dit."""
    raisons, bloque, verdict, dit = [], [], "", _plie(dits)

    def au_moins(x):
        nonlocal verdict
        if verdict != "❌":
            verdict = x
    mini, maxis = c.get("mini") or 0, sorted(set(c.get("maxis") or []))
    if mini or maxis:
        bas, haut, preuve = age_de(dits, c.get("age_au") or jour)
        exige = (f"entre {mini} et {maxis[0]} ans" if mini and maxis else f"{maxis[0]} ans au plus" if maxis else f"au moins {mini} ans")
        exige += f", {maxis[-1]} pour certains programmes" if len(maxis) > 1 else ""
        exige += f" au {_date_fr_courte(c['age_au'].isoformat())}" if c.get("age_au") else ""
        if maxis and bas > maxis[-1]:
            verdict = "❌"
            bloque.append(f"Âge exigé : {exige}. D'après {preuve}, tu l'as dépassé.")
        elif haut and haut < mini:
            verdict = "❌"
            bloque.append(f"Âge exigé : {exige}. D'après {preuve}, tu ne l'as pas encore.")
        elif maxis and (not haut or bas > maxis[0]):          # un Bac ne donne qu'un âge minimum : il n'innocente pas
            au_moins("⚠️")
            raisons.append(f"Âge exigé : {exige}. Vérifie que tu y es.")
        else:
            au_moins(verdict or "✅")
            if maxis or not preuve:
                raisons.append(f"Âge exigé : {exige}.")
    elif c.get("sans_age"):
        au_moins("✅")
        raisons.append("Aucune limite d'âge.")
    if (liste := c.get("pays")) and pays:
        if pays in liste:
            au_moins(verdict or "✅")
            raisons.append(f"{so.nom_pays(pays)} : dans la liste des pays éligibles.")
        else:
            au_moins("⚠️")
            raisons.append(f"{so.nom_pays(pays)} : je ne le vois pas dans la liste des pays. Vérifie-le en premier.")
    if c.get("master") and re.search(r"\bmaster\b", dit):
        au_moins(verdict or "✅")
        raisons.append("Ouvert aux étudiants en master, et tu m'as parlé du tien.")
    if c.get("recent"):
        raisons.append(f"Si tu passes par ton dernier diplôme, il doit avoir moins de {c['recent']} ans.")
    etat, noms = c.get("test") or ("", [])
    if etat == "exige":
        if c.get("test_apres"):
            au_moins("⚠️")
            raisons.append(f"Un test d'anglais est exigé ({_liste(noms)}), mais seulement après la sélection.")
        elif sans_test(dits):
            verdict = "❌"
            bloque.append(f"Un test d'anglais est exigé ({_liste(noms)}). Tu m'as dit que tu n'en veux pas.")
        else:
            au_moins("⚠️")
            raisons.append(f"Un test d'anglais est exigé : {_liste(noms)}.")
    elif etat == "ailleurs" and sans_test(dits):
        verdict = "❌"
        bloque.append("La bourse ne demande pas de test d'anglais, mais l'université, si. Tu m'as dit que tu n'en veux pas.")
    elif etat == "ailleurs":
        au_moins("⚠️")
        raisons.append("La bourse ne demande pas de test d'anglais, mais l'université, si.")
    elif etat == "non":
        au_moins(verdict or "✅")
        raisons.append("Aucun test d'anglais n'est exigé.")
    elif c.get("fr_suffit"):
        au_moins(verdict or "✅")
        raisons.append("Langue : le français ou l'anglais, l'un des deux suffit.")
    if c.get("temps_plein"):
        raisons.append("C'est un temps plein : difficile à tenir avec un emploi à côté.")
    return verdict or "❔", bloque or raisons          # une condition qui l'écarte rend les autres inutiles


# ── 5. Ce qui est vraiment payé ───────────────────────────────────────────────────────────────────
_ETAT = {"paye": "pris en charge", "charge": "à ta charge", "contribue": "une participation, pas la totalité", "aide": "de l'aide pour les démarches",
         "sans": "l'organisme ne t'aide pas à l'obtenir. Il faut souvent avoir déjà le droit de travailler dans ce pays"}


def argent(c: dict, promis: str = "", colle: bool = False) -> list:
    """Poste par poste. `promis` : l'annonce que la personne a lue ; un poste promis dont la page ne parle pas se signale."""
    p, lignes = _plie(promis), []
    if c["argent"].get("allocation", ("",))[0] == "non":
        lignes.append("Allocation : aucune, ce n'est pas payé")
    elif c.get("allocations"):
        lignes.append("Allocation : " + " ou ".join(sorted(c["allocations"][:2], key=lambda x: int(re.sub(r"\D", "", x) or 0))) + (", selon ton cas" if len(c["allocations"]) > 1 else ""))
    for poste, motif in _ARGENT:
        if poste == "allocation":
            continue
        etat, plafond = c["argent"].get(poste, ("", ""))
        if etat == "rembourse":
            lignes.append(f"{poste.capitalize()} : remboursé après coup" + (f", jusqu'à {plafond}" if plafond else "") + ". Il faut donc pouvoir l'avancer")
        elif etat:
            lignes.append(f"{poste.capitalize()} : {_ETAT[etat]}")
        elif colle:                       # le texte serait comparé à lui-même
            continue
        elif motif.search(p) or (poste == "billet" and len(c["argent"]) > 1 and "allocation" not in c["argent"]):
            lignes.append(f"{poste.capitalize()} : la page n'en parle pas. Demande avant de compter dessus")
    if c.get("gratuit"):
        lignes.insert(0, "Inscription : gratuite")
    # « Banque et finance » n'est pas « financé » : l'accent tranche, ou le mot d'avant quand une photo l'a perdu.
    if not c["argent"] and not c["allocations"] and re.search(r"(?i)\bfinancée?s?\b|\bfunded\b|\b(?:stage|bourse|formation|programme|voyage)s?\s+(?:enti[eè]rement\s+)?financee?s?\b", promis):
        lignes += ["« Financé » : je n'ai trouvé aucun montant. Demande ce qui est versé avant de t'engager"]
    if c.get("parts"):
        somme, part = c["parts"]
        lignes.append((f"Investissement : {somme}" if somme else "Investissement") + f" contre {part} % de ta société. Ce n'est pas une bourse")
    return lignes


def echeance(c: dict, dites: list, jour: date, pays: str = "") -> list:
    """La date de la page, et ce que vaut celle que la personne a lue ailleurs."""
    vraies, out = c.get("dates") or [], []
    if vraies:
        out.append("Date limite sur la page : *" + "* ou *".join(_date_fr_courte(d.isoformat()) for d in vraies[:2]) + "*"
                   + (", selon ton cas." if len(vraies) > 1 else "."))
        if c.get("heure") and len(vraies) == 1:
            out.append(_chez_elle(vraies[0], c["heure"], pays))
        if (juste := set(dites) & set(vraies)) and len(dites) > 1:
            out.append(f"C'est donc bien le {_date_fr_courte(min(juste).isoformat())}, pas l'autre date.")
        elif dites and not juste:
            out.append(f"Le {_date_fr_courte(dites[0].isoformat())} que tu as lu n'y est pas.")
    elif c.get("close"):
        out.append(f"Date limite sur la page : *{_date_fr_courte(c['close'].isoformat())}*. Elle est passée. Regarde si l'organisme a prolongé, ou s'il annonce une nouvelle édition.")
    elif c.get("au_fil"):
        out.append("Pas de date limite fixe sur la page : les dossiers sont lus au fil de leur arrivée.")
        if dites:
            out.append(f"Le {_date_fr_courte(dites[0].isoformat())} que tu as lu vient d'ailleurs. Envoie quand même tôt.")
    elif len(dites) > 1:
        out.append(deux_dates(dites, jour))
    elif dites:
        out.append(f"Je n'ai pas trouvé le {_date_fr_courte(dites[0].isoformat())} sur la page officielle. Vérifie-le avant de t'organiser autour.")
    else:
        out.append("La page que j'ai lue ne donne pas de date limite.")
    return out


def deux_dates(dites: list, jour: date) -> str:
    """Deux dates circulent et la page ne tranche pas : on dit quoi faire, pas laquelle est la bonne."""
    noms = " et le ".join(_date_fr_courte(d.isoformat()) for d in dites[:2])
    passees = [d for d in dites if d < jour]
    if len(passees) == len(dites):
        return f"Le {noms} sont passés. Ouvre la page : si le bouton pour postuler n'y est plus, c'est fermé."
    if passees:
        return (f"Entre le {noms}, je n'ai pas pu vérifier. La première date est passée : ouvre la page officielle, "
                "et si le bouton pour postuler y est encore, envoie ton dossier aujourd'hui.")
    return f"Entre le {noms}, je n'ai pas pu vérifier. Fais comme si c'était la première."


def ailleurs(vues: list, dites: list, jour: date) -> str:
    """La date que l'organisme ne donne pas, ou que son site refuse de nous montrer, telle que d'autres sites l'annoncent (v4.99).

    `vues` : [(date, [sites])], la plus citée d'abord. On dit qui l'annonce : c'est une date rapportée, pas la date de l'organisme."""
    fin, sites = vues[0]
    quand, qui = _date_fr_courte(fin.isoformat()), " et ".join(sites[:2])
    dit = f"D'après {qui}, la date limite {'était' if fin < jour else 'est'} le {quand}."
    if len(vues) > 1:
        dit += f" {vues[1][1][0]} dit le {_date_fr_courte(vues[1][0].isoformat())}. Fais comme si c'était la première."
    elif len(dites) > 1 and fin in dites:
        dit += " C'est donc celle-là, des deux que tu as lues."
    elif dites and fin not in dites:
        dit += " Ce n'est pas la date que tu as : fais comme si c'était la plus proche des deux."
    return dit + (" C'est fermé, sauf si l'organisme a prolongé." if fin < jour else " Vérifie-la chez l'organisme avant d'envoyer.")


# ── 6. « Avant fin janvier » ──────────────────────────────────────────────────────────────────────
_HORIZON = re.compile(rf"\b(?:avant|d'ici|jusqu'(?:a|au|en))\s+(?:la\s+|le\s+)?(fin|debut|mi|\d{{1,2}})?[\s-]*(?:du\s+mois\s+)?(?:de\s+|d')?({'|'.join(_MOIS)})(?:\s+(20\d\d))?\b")


def horizon(texte: str, jour: date):
    """La date avant laquelle elle veut agir, ou None. « Avant fin janvier 2027 » → 31 janvier 2027."""
    m = _HORIZON.search(_plie(texte))
    if not m:
        return None
    mois = _MOIS.index(m[2]) + 1
    an = int(m[3]) if m[3] else jour.year + (mois < jour.month)
    if m[1] == "fin":
        return date(an + mois // 12, mois % 12 + 1, 1).fromordinal(date(an + mois // 12, mois % 12 + 1, 1).toordinal() - 1)
    n = 15 if m[1] == "mi" else 10 if m[1] == "debut" else int(m[1]) if m[1] else 1
    try:
        return date(an, mois, n)
    except ValueError:
        return None


# ── 7. Dire ce qu'on a lu ─────────────────────────────────────────────────────────────────────────
_VERDICTS = {"✅": "Rien de ce que j'y ai lu ne t'écarte.", "⚠️": "Un point à régler avant de postuler.",
             "❌": "D'après la page, ce n'est pas pour toi cette fois.", "❔": "La page ne dit rien de l'âge ni de la langue.", "⏳": "La date limite est passée."}
_TOUT_PAYE = re.compile(r"\b(?:entierement\s+financ\w*|fully\s+funded|100\s*%\s*financ\w*|tous\s+frais\s+payes|tout\s+est\s+paye)\b")
# Ce qui se dit d'une page, dit d'un texte collé.
_DU_TEXTE = (("La page que j'ai lue ne donne", "Ce texte ne donne"), ("Date limite sur la page", "Date limite annoncée"), ("D'après la page", "D'après ce texte"),
             ("La page ne dit", "Ce texte ne dit"), ("la page n'en parle pas", "ce texte n'en parle pas"))
_ILLISIBLE = "Je n'ai pas pu lire sa page officielle, et je préfère te le dire que te répondre de mémoire."


# Lu chez l'organisme, dont la page refuse ensuite le robot. Dit avec sa date, et seulement quand on n'a pas pu la relire.
A_SAVOIR = {"Stage à l'UNESCO": "Relevé chez l'UNESCO le 27 décembre 2026 : ses stages ne sont pas payés, et le voyage, le visa et l'assurance sont à ta charge."}


def _d_ou(v: dict) -> str:
    """D'où vient ce qu'on dit. Un site relais n'est pas l'organisme, et ça se dit."""
    if v.get("colle"):
        return "_Je n'ai pas pu lire la page de l'organisme. Voici ce que dit le texte que tu m'as envoyé : vérifie-le à la source._"
    if v["officiel"]:
        return "_Je viens de lire la page de l'organisme._"
    return f"_Je n'ai trouvé que des sites qui relaient l'annonce ({v['site']}). Vérifie tout chez l'organisme._"


def fiche(v: dict, question: str, dits: str, jour: date, pays: str = "", lien: str = "") -> str:
    """La réponse sur un programme. `v` : nom, conditions lues (ou None), officiel, site."""
    # Un texte collé ne se compare pas à lui-même. Une annonce entière cite aussi le début du stage : seule sa date limite compte.
    dites = [] if v.get("colle") else lire(question, jour)["dates"] if v.get("annonce") else dates_dites(question, jour)
    tete = f"🔎 *{v['nom']}*\n\n"
    if v["nom"] in FAMILLES:
        return tete + FAMILLES[v["nom"]] + (f"\n\n{lien}" if lien else "")
    if not v["lu"]:
        msg = tete + _ILLISIBLE + (f"\n\n💰 {A_SAVOIR[v['nom']]}" if v["nom"] in A_SAVOIR else "")
        if v.get("ailleurs"):
            msg += "\n\n📅 " + ailleurs(v["ailleurs"], dites, jour)
        elif len(dites) > 1:
            msg += "\n\n📅 " + deux_dates(dites, jour)
        elif dites:
            msg += f"\n\n📅 Le {_date_fr_courte(dites[0].isoformat())} : à vérifier sur la page avant de t'organiser autour."
        return msg + (f"\n\n{lien}" if lien else "") + "\n\nColle-moi le *texte* de l'annonce : je te dis ce qui est exigé, ce qui est payé, et si ça te va."
    verdict, raisons = juger(v["lu"], dits, jour, pays)
    if v["lu"].get("close") and verdict != "❌" and not v.get("ailleurs"):       # « rien ne t'écarte » d'une annonce fermée la ferait préparer un dossier pour rien
        verdict = "⏳"
    msg = tete + _d_ou(v) + (f"\n\n🌍 C'est {v['ecarte']}, que tu as écarté de tes recherches." if v.get("ecarte") else "") + f"\n\n{verdict} *{_VERDICTS[verdict]}*" + "".join(f"\n• {r}" for r in raisons)
    if v["nom"] in A_SAVOIR and not v["officiel"]:
        msg += f"\n\n💰 {A_SAVOIR[v['nom']]}"
    if (paie := argent(v["lu"], question, bool(v.get("colle")))):
        msg += "\n\n💰 *Ce qui est payé, et ce qui ne l'est pas*" + "".join(f"\n• {x}" for x in paie)
        etats = {e for e, _ in v["lu"]["argent"].values()}
        if _TOUT_PAYE.search(_plie(question)) and etats & {"rembourse", "contribue", "charge", "non"}:
            msg += "\n« Entièrement financé » est donc exagéré : prévois de l'argent avant de partir."
    msg += "\n\n📅 " + (ailleurs(v["ailleurs"], dites, jour) if v.get("ailleurs") and not v["lu"]["dates"] else " ".join(echeance(v["lu"], dites, jour, pays)))
    if v.get("colle"):
        for page, texte in _DU_TEXTE:
            msg = msg.replace(page, texte)
    return msg + (f"\n\n{lien}" if lien else "")


def liste(vus: list, question: str, dits: str, jour: date, pays: str = "", lien=lambda v: "") -> str:
    """Plusieurs programmes : une ligne chacun, ceux qui restent possibles d'abord."""
    rangs, blocs = {"✅": 0, "⚠️": 1, "❔": 2, "": 3, "⏳": 3, "❌": 4}, []
    for v in vus:
        if v["nom"] in FAMILLES:
            verdict, texte = "❔", FAMILLES[v["nom"]]
        elif not v["lu"]:
            verdict, texte = "", "Je n'ai pas pu lire sa page : à vérifier toi-même." + (f" 📅 {ailleurs(v['ailleurs'], [], jour)}" if v.get("ailleurs") else "")
        else:
            verdict, raisons = juger(v["lu"], dits, jour, pays)
            texte = " ".join(raisons[:3]) or "Sa page ne dit rien de l'âge ni de la langue."
            texte += "" if v["officiel"] else f" (Lu sur {v['site']}, pas chez l'organisme.)"
            if v["lu"].get("close") and verdict != "❌":
                verdict, texte = "⏳", texte + f" La date limite, le {_date_fr_courte(v['lu']['close'].isoformat())}, est passée."
            if v["lu"]["dates"]:
                texte += f" 📅 {_date_fr_courte(v['lu']['dates'][0].isoformat())}."
        blocs.append((rangs[verdict], f"{verdict or '❔'} *{v['nom']}*\n{texte}" + (f"\n{x}" if (x := lien(v)) else "")))
    non, blocs = sum(r == 4 for r, _ in blocs), sorted(blocs, key=lambda b: b[0])
    bilan = (f"J'en écarte *{non}* sur {len(vus)}, d'après leur page." if non else "Aucun n'est à écarter d'après ce que j'ai pu lire.")
    return f"🔎 *{len(vus)} programmes vérifiés*\n{bilan}\n\n" + "\n\n".join(t for _, t in blocs) + "\n\nDis-moi celui qui t'intéresse : je regarde ce qui est payé et ce qu'il faut envoyer."
