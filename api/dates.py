"""Les dates : lire une date limite dans un texte, savoir si une annonce est close.

Sorti de `main.py` le 25/12/2026 avec la collecte, qui en a besoin. Rien ici ne connaît une source, une offre
enregistrée ni une personne : du texte et un jour entrent, une date sort. Dans le doute, aucune.
"""
import calendar
import re
from datetime import date, datetime, timezone

from texte import enumere

_FR_MONTHS = {
    "janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5,
    "juin": 6, "juillet": 7, "aout": 8, "août": 8, "septembre": 9, "octobre": 10,
    "novembre": 11, "decembre": 12, "décembre": 12,
    "jan": 1, "janv": 1, "feb": 2, "fev": 2, "fév": 2, "févr": 2, "fevr": 2, "mar": 3, "apr": 4, "avr": 4, "jun": 6, "jul": 7,
    "jui": 6, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12, "déc": 12,
    # Onze de nos vingt-quatre sources publient en anglais. Les mois complets manquaient :
    # « November 17, 2026 » passait pour une offre encore ouverte. Mesuré le 14/12/2026.
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}

_MOIS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
            "novembre", "décembre")

# ── Dates : ne jamais servir une information périmée ──────────────────────────
# Défaut constaté le 26/11/2026 : quinze recherches web portaient « 2026 » écrit
# en dur. Le 2 janvier 2027, /parcours, /visa, /canada, /logement et /ecoles
# seraient allés chercher le calendrier de l'année précédente — sans lever
# aucune erreur, sans qu'une ligne de log le dise. Une année écrite en dur dans
# une requête n'est pas une faute de frappe : c'est une information périmée à
# retardement, qui se déclenche toute seule au 1er janvier.

# Un jour, un mois en lettres, une année : les morceaux dont toutes les écritures sont faites.
_LETTRE = "a-zéèêûôàç"
_MOIS = rf"(?<![{_LETTRE}])(" + "|".join(sorted(_FR_MONTHS, key=len, reverse=True)) + rf")(?![{_LETTRE}])"
_JOUR = r"(?<!\d)(\d{1,2})"
_ENTRE = r"(?:\s+|[-/.])?(?:of\s+|du\s+mois\s+de\s+|de\s+)?"          # « 5 janvier », « 30-nov », « 5 of january »
_ORDINAL = re.compile(r"(?<=\d)\s?(?:st|nd|rd|th|ers?|ère|e|è?me|eme)\b", re.I)
_ISO = re.compile(r"(?<!\d)(20\d{2})[-/](\d{1,2})[-/](\d{1,2})(?!\d)")
_CHIFFRES = re.compile(_JOUR + r"\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(20\d{2})(?!\d)")
_CHIFFRES_COURT = re.compile(_JOUR + r"([/.])(\d{1,2})\2(\d{2})(?![\d/.]\d|\d)")
# Une liste écrit ses deux dates côte à côte : « 30 Déc. 2027-01-14 » est un 30 décembre, puis le 14 janvier 2027. Lu d'un trait, il donnait une
# clôture au 30 décembre 2027, et douze annonces sénégalaises restaient affichées un an de trop (01/01/2027).
_ANNEE = r"(20\d{2})(?!\d|[-/]\d{1,2}[-/]\d)"
_JOUR_MOIS_AN = re.compile(rf"(?:{_JOUR}{_ENTRE})?{_MOIS}[\s.,/-]*{_ANNEE}")
_MOIS_JOUR_AN = re.compile(rf"{_MOIS}\.?\s*(\d{{1,2}})(?:\s*,\s*|\s+){_ANNEE}")
_JOUR_MOIS = re.compile(rf"{_JOUR}{_ENTRE}{_MOIS}(?![\s.,/-]*20\d{{2}})")
_MOIS_JOUR = re.compile(rf"{_MOIS}\.?\s*(\d{{1,2}})(?![\d:h]|\s*,?\s*20\d{{2}})")


def _annee_courante(today=None):
    """L'année en cours. Pour tout ce qui se renouvelle par année civile :
    frais de visa, coût de la vie, rondes d'Entrée express, barèmes."""
    d = today or datetime.now(timezone.utc).date()
    return str(d.year)


def _annee_scolaire(today=None):
    """L'année universitaire telle que les calendriers officiels l'écrivent :
    « 2026 2027 ». Une campagne Campus France ouvre à l'automne et se ferme
    l'été suivant : de septembre à décembre on vise l'année suivante, de
    janvier à août celle qui est déjà en cours."""
    d = today or datetime.now(timezone.utc).date()
    return f"{d.year} {d.year + 1}" if d.month >= 9 else f"{d.year - 1} {d.year}"


# Un SEUL lecteur de date, appelé par les deux fonctions qui suivent.
#
# Pourquoi ce regroupement : l'analyse était écrite DEUX FOIS, une par fonction. Le 14/12/2026
# j'ai corrigé deux trous (« 17 nov. 2026 » et « November 17, 2026 »)… dans une copie
# seulement. Résultat : le bot savait qu'une offre était périmée mais ne savait plus compter
# les jours restants d'une offre encore ouverte. C'est exactement comme ça que le premier trou
# avait survécu des mois. Deux copies d'une règle, c'est une règle et un piège.

# Ces mentions disent qu'il N'Y A PAS de date limite. Elles ont le dernier mot : si une page
# annonce « rolling admissions », aucune date trouvée ailleurs dans le texte n'est une échéance.
_SANS_ECHEANCE = ("rolling", "permanent", "en continu", "toute l'année", "toute l annee",
                  "sans date limite", "no deadline", "until filled", "au fil de l'eau")

# Celles-ci sont AMBIGUËS. « poste ouvert », « ouvert à tous », « prochaine session » se lisent
# dans des annonces qui ont bel et bien une échéance. Elles ne valent donc que si AUCUNE date
# n'a été lue — sinon un simple « poste ouvert à tous » suffisait à faire passer une offre
# périmée pour une offre vivante, ce qui est précisément ce qu'on cherche à empêcher.
_PEUT_ETRE_SANS_ECHEANCE = ("ouvert", "ouverte", "à venir", "a venir", "prochaine")


def _lit_dates_limite(text, sans_annee: bool = False, aujourdhui=None) -> list:
    """Lit TOUTES les dates d'échéance d'un texte, triées. Liste vide si rien de datable.

    Pourquoi toutes, et pas la première : mesuré le 14/12/2026 sur 285 offres réelles, une
    annonce des Sony World Photography Awards écrit « Deadlines depends on the categories,
    27 November 2026, 5 January 2027, 12 January 2027 ». En ne lisant que la première date,
    on la déclarait périmée et on la faisait disparaître — alors que deux de ses trois
    échéances étaient encore ouvertes. C'est l'erreur chère : l'offre valable qu'on écarte
    sans que personne ne le sache jamais.

    Formats couverts, tous relevés dans de vraies offres : ISO (2026-12-01), JJ/MM/AAAA avec
    barre, point ou tiret, le français (« 1er mars 2027 », « 17 nov. 2026 »), l'anglais
    (« November 17, 2026 », « December 31st, 2026 », « 31 Mar 2027 », « 30-Nov-2025 ») et le mois
    seul (« janvier 2026 »), pris à la fin du mois : sans date précise, on laisse sa chance à
    l'offre jusqu'au dernier jour. Ce repli a une exigence : un jour écrit doit être LU. Jusqu'au
    26/12/2026, « 1er mars 2027 » devenait le 31 mars, un mois après la vraie clôture.

    `sans_annee` : lit aussi « 27 décembre », sans année. Ajouté le 18/12/2026 avec l'ANIP,
    où 8 des 11 offres relevées écrivent « Date limite pour postuler : dimanche 27 décembre
    à 23h59 mn (heure de Cotonou) » — sans année. Sans ce mode, aucune échéance n'était lue
    et l'offre restait affichée indéfiniment après sa clôture.
    L'année retenue est celle de l'occurrence la PLUS PROCHE du jour de lecture : le 18
    décembre, « 27 décembre » est dans neuf jours et non dans un an ; le 2 janvier, c'est
    six jours plus tôt et l'offre est bien close.
    DÉFAUT À FAUX, ET C'EST VOLONTAIRE : sans année, « publié le 3 novembre » deviendrait
    une date limite et ferait disparaître une offre ouverte. Ce mode ne s'emploie donc que
    là où un mot d'échéance précède la date — c'est-à-dire dans `_echeance_de_loffre`, qui
    ne lit que la fenêtre qui suit « date limite », « deadline », « avant le »…
    """
    return sorted({d for _, _, d in _dates_situees(text, sans_annee, aujourdhui)})


def _dates_situees(text, sans_annee: bool = False, aujourdhui=None) -> list:
    """[(début, fin, date)] dans l'ordre du texte, ordinaux retirés. La place sert à savoir quelle date suit le mot d'échéance."""
    t = _ORDINAL.sub("", str(text or "").strip()).lower()      # « 1er », « 31st », « 5th »
    if not t or any(k in t for k in _SANS_ECHEANCE):
        return []
    vues = []

    def _ajoute(m, an, mois, jour):
        """Un jour hors du mois est ramené au DERNIER jour réel de ce mois-là.

        Pas à 28 : « 31 décembre 2026 » lu 28 décembre serait déclaré clos trois jours trop
        tôt, et ferait disparaître une offre encore ouverte. 28 était une prudence contre le
        30 février ; le calendrier donne la bonne réponse sans deviner.
        """
        if not (1 <= mois <= 12 and 2000 <= an <= 2099):
            return
        # Pas de « except Exception » ici : il avalait les vraies erreurs en silence. Les deux
        # seules entrées douteuses sont le mois et l'année, vérifiés juste au-dessus ; le jour
        # est borné au calendrier réel, donc la date construite est toujours valide.
        fin_de_mois = calendar.monthrange(an, mois)[1]
        vues.append((m.start(), m.end(), date(an, mois, min(max(jour, 1), fin_de_mois))))

    for m in _ISO.finditer(t):
        _ajoute(m, int(m[1]), int(m[2]), int(m[3]))
    for m in _CHIFFRES.finditer(t):
        jour, mois = int(m[1]), int(m[2])
        # « 12/31/2026 » : il n'y a pas de trente et unième mois, c'est l'ordre américain. Quand les
        # deux lectures sont possibles, on garde la nôtre.
        _ajoute(m, int(m[3]), *((jour, mois) if mois > 12 else (mois, jour)))
    for m in _JOUR_MOIS_AN.finditer(t):
        _ajoute(m, int(m[3]), _FR_MONTHS[m[2]], int(m[1]) if m[1] else 31)
    for m in _MOIS_JOUR_AN.finditer(t):
        _ajoute(m, int(m[3]), _FR_MONTHS[m[1]], int(m[2]))
    if sans_annee:                                # uniquement sur demande (voir `_lit_dates_limite`)
        ref = aujourdhui or datetime.now(timezone.utc).date()
        for m in _CHIFFRES_COURT.finditer(t):     # « 31/12/26 »
            _ajoute(m, 2000 + int(m[4]), int(m[3]), int(m[1]))
        for m, jour, mois in ([(m, m[1], m[2]) for m in _JOUR_MOIS.finditer(t)]
                              + [(m, m[2], m[1]) for m in _MOIS_JOUR.finditer(t)]):
            proches = []
            for an in (ref.year - 1, ref.year, ref.year + 1):
                fin = calendar.monthrange(an, _FR_MONTHS[mois])[1]
                d = date(an, _FR_MONTHS[mois], min(max(int(jour), 1), fin))
                proches.append((abs((d - ref).days), d))
            vues.append((m.start(), m.end(), min(proches)[1]))
    return sorted(vues)


# ══════════════════════════════════════════════════════════════════════════════════════════
# L'ÉCHÉANCE D'UNE OFFRE, FIGÉE À L'ENTRÉE · posé le 17/12/2026
#
# Le pool de veille garde les offres et les ressert plus tard. Rien ne les retirait : une
# annonce close en juin était encore proposée en décembre. Même chose sur les offres déjà
# appariées à quelqu'un — et celles-là sont POUSSÉES en notification, donc sans qu'on les ait
# demandées. Deux tables, un seul défaut : on stocke une échéance et on la lit jamais.
#
# On calcule l'échéance UNE FOIS, à l'écriture, avec le lecteur unique de la v4.44, et la
# base n'a plus qu'à comparer deux chaînes ISO. Le reste du code n'a rien à savoir.
#
# LA GARDE QUI COMPTE : on ne retient une date que si un mot d'échéance la précède. Sans ça,
# « publié le 3 novembre 2026 » deviendrait une date limite, et on ferait disparaître une
# offre parfaitement ouverte. C'est l'erreur chère — celle que personne ne voit.
_MOTS_ECHEANCE = re.compile(
    r"(date\s+limite|dernier\s+d[ée]lai|cl[ôo]ture|expire|avant\s+le|jusqu['’]au|au\s+plus\s+tard"
    r"|deadline|closing\s+date|closes?\s+on|applications?\s+close|apply\s+(?:before|by)|application\s+deadline"
    r"|last\s+date|due\s+(?:by|date))", re.I)
_FENETRE_ECHEANCE = 120      # caractères lus APRÈS le mot d'échéance


def _echeance_de_loffre(titre: str, resume: str = "") -> str:
    """Rend la date limite d'une offre en ISO (AAAA-MM-JJ), ou "" si rien de sûr.

    Quand plusieurs échéances sont annoncées, c'est la DERNIÈRE qui ferme l'offre — même
    règle que `_deadline_is_past`, pour la même raison (les Sony Awards et leurs trois dates).
    """
    trouvees = _dates_annoncees(f"{titre or ''} {resume or ''}")
    return max(trouvees).isoformat() if trouvees else ""


# Une phrase finie, ou une autre case du tableau : ce qui suit ne parle plus de la date limite.
_FIN_DE_PHRASE = re.compile(r"(?:^|(?<=[a-zà-ÿ]{4}))\s*[.!?]\s+(?=[A-ZÀ-Ý])")
_AUTRE_CASE = re.compile(r"\s+[A-ZÀ-Ý]|\s*[.;!?]\s")
_AUTRE_TOUR = re.compile(r"\W*(?:(?:second|third|final|deuxi[èe]me|troisi[èe]me|dernier|derni[èe]re) )?(?:stage|round|phase|tour|session|cycle|intake|vague)\b", re.I)     # « Stage One: June 26; Stage Two - August 17 »
_AUTRE_MOMENT = re.compile(r"\b(?:start|begin|commenc|d[ée]but|rentr[ée]e|ouvert|open|interview|entretien|result|r[ée]sultat|notif|announc|annonc|publi)", re.I)


def _dates_annoncees(txt: str, ecrit_le: date | None = None) -> list:
    """La clôture que donne chaque mot d'échéance : la date qui le suit, ou la dernière de celles qu'il énumère.

    On prenait toutes les dates des 120 caractères suivants. « Deadline: 1 Dec 2026 (annual) Course starts September 2027 » donnait le
    30 septembre 2027 : une bourse close depuis un mois passait pour ouverte (31/12/2026). « 4 Feb/8 Apr/11 Jun 2027 » reste une liste de
    tours, et c'est le dernier qui ferme.
    `ecrit_le` : jour de publication. « jusqu'au 30 avril », écrit en avril 2025, parle d'avril
    2025 ; lu en décembre 2026 sans ce repère, il devenait avril 2027."""
    trouvees = []
    for m in _MOTS_ECHEANCE.finditer(txt or ""):
        fenetre = _ORDINAL.sub("", _FIN_DE_PHRASE.split(txt[m.end():m.end() + _FENETRE_ECHEANCE], maxsplit=1)[0].strip())
        # `sans_annee` est sûr ICI, et seulement ici : la fenêtre suit déjà un mot d'échéance.
        fin = tour = None
        for debut, bout, jour in _dates_situees(fenetre, sans_annee=True, aujourdhui=ecrit_le):
            if fin is not None:
                entre = fenetre[fin:debut]
                if debut >= fin and (_AUTRE_CASE.match(entre) and not _AUTRE_TOUR.match(entre) or _AUTRE_MOMENT.search(entre)):
                    break
            fin, tour = max(bout, fin or 0), max(jour, tour or jour)
        if tour:
            trouvees.append(tour)
    return trouvees


# « chaque master fixe sa propre date limite » : l'article en donne une, elle n'est pas LA sienne.
_ECHEANCES_MULTIPLES = re.compile(r"propre (?:date|échéance)|dates? varie|deadlines? var(?:y|ies)|"
                                  r"different deadlines|own (?:\w+ )?deadline|échelonne|s['’]étale|(?:deadline|date)s? (?:may |will )?depends? on", re.I)


def _echeance_du_corps(titre: str, corps: str, ecrit_le: date | None = None) -> str:
    """Clôture lue dans l'ARTICLE ENTIER, "" au moindre doute.

    POURQUOI (23/12/2026). On ne gardait que 300 caractères de résumé, or la date est presque
    toujours plus bas. La Direction des Bourses du Bénin écrit la sienne dans chaque article :
    dix annonces, aucune date lue, dont trois déjà closes.
    POURQUOI UNE SEULE DATE. Un article long en cite plusieurs, et un palmarès (« Top 10
    Scholarships ») en cite dix. Une clôture fausse affichée est pire qu'aucune clôture.
    """
    if not corps or enumere(titre) or _ECHEANCES_MULTIPLES.search(corps):
        return ""
    dates = set(_dates_annoncees(corps, ecrit_le))
    return dates.pop().isoformat() if len(dates) == 1 else ""

def _deadline_is_past(text, today):
    """Renvoie True seulement si le texte contient une date clairement PASSÉE.

    Quand plusieurs échéances sont citées, c'est la DERNIÈRE qui décide : une annonce n'est
    close que lorsque TOUTES ses dates sont révolues.

    Conservateur par construction : en cas de doute → False, on garde l'offre. L'erreur chère
    n'est pas de montrer une offre douteuse, c'est d'en faire disparaître une valable sans
    que personne ne le sache jamais.
    """
    t = str(text or "").lower().strip()
    if not t:
        return False
    dates = _lit_dates_limite(t)
    if dates:
        return dates[-1] < today
    if any(k in t for k in _SANS_ECHEANCE) or any(k in t for k in _PEUT_ETRE_SANS_ECHEANCE):
        return False
    # Année seule : on n'écarte que si TOUTES les années citées sont révolues.
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", t)]
    return bool(years) and max(years) < today.year


def _deadline_days_left(text, today):
    """Jours restants avant la PROCHAINE échéance encore attrapable (>= 0), ou None.

    Symétrique de la règle ci-dessus : pour savoir s'il reste du temps, c'est la première
    date encore à venir qui compte, pas la dernière.
    """
    t = str(text or "").lower().strip()
    if not t or any(k in t for k in _PEUT_ETRE_SANS_ECHEANCE):
        return None
    for d in _lit_dates_limite(t):
        if d >= today:
            return (d - today).days
    return None


def _date_ecrite(d: date) -> str:
    """« 11 mars 2027 », « 1er mars 2027 » : c'est ainsi que ça s'écrit."""
    return f"{'1er' if d.day == 1 else d.day} {_MOIS_FR[d.month - 1]} {d.year}"

def _date_fr_courte(iso: str) -> str:
    """« 2027-03-11 » → « 11 mars 2027 ». Chaîne vide si la date est illisible."""
    try:
        return _date_ecrite(date.fromisoformat(str(iso)[:10]))
    except Exception:
        return ""
