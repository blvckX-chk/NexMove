"""Nettoyer et couper un texte avant de l'afficher.

Rien ici ne connaît une personne ni un canal : une chaîne entre, une chaîne sort.
"""
import html
import re

# « Engineer â\x80\x93 Telecoms » : un tiret écrit en UTF-8 et relu en latin-1 par le site qui publie.
# Seulement les formes qu'aucune langue n'écrit : « QUALITÉ » » en majuscules, É suivi d'une espace insécable, ressemble à un octet de tête et sa suite.
_MAL_RELU = re.compile("\u00e2[\u0080-\u0082][\u0080-\u00bf]|\u00c3[\u0080-\u009f\u00a1-\u00bf]|\u00c2[\u00a0-\u00bf]|\u00f0\u009f[\u0080-\u00bf]{2}")


def _bien_relu(m) -> str:
    try:
        return m.group(0).encode("latin-1").decode("utf-8")
    except UnicodeDecodeError:
        return m.group(0)


def reparer(s) -> str:
    """Le texte tel que son auteur l'a écrit : accents relus de travers, « &amp; » resté en clair."""
    return html.unescape(_MAL_RELU.sub(_bien_relu, str(s or "")))


# « 02 Stagiaires », « 15 agents commerciaux » : un nombre de postes, pas un palmarès. Jusqu'au 01/01/2027, la page publique ne montrait jamais ces
# annonces, et leur date limite n'était jamais lue. Seul un pluriel énumère : « 10 programmes » oui, « 3 programme officers » non.
_CE_QUON_ENUMERE = re.compile(r"^\s*(?:top\s+\d|\d+\+?\s(?:\S+\s+){0,4}?(?:jobs|offres|opportunit(?:ies|[eé]s)|recrutements|vacancies|job openings|careers|companies|entreprises|employers|"
                              r"(?:web)?sites|internships|program(?:me)?s|scholarships|bourses|fellowships|ways|tips|conseils|astuces|reasons|raisons|things|places|countries|pays)\b)", re.I)


def enumere(titre) -> bool:
    """« Top 10 employers », « 25 scholarships for Africans » : le titre compte des annonces, il n'en est pas une."""
    return bool(_CE_QUON_ENUMERE.search(str(titre or "")))


def _md_clean(s):
    s = str(s or "")
    for c in ("*", "_", "`", "[", "]"):
        s = s.replace(c, "")
    return s.strip()


# ── Fiabilité des réponses IA : détection de texte tronqué + relance + coupe propre ──
_TRAIL_STOP = {"ou", "et", "de", "des", "du", "en", "à", "a", "au", "aux", "la", "le", "les",
               "un", "une", "pour", "avec", "sur", "dans", "par", "que", "qui", "d'", "l'",
               "ex", "ex.", "notamment", "comme", "vers", "chez", "entre"}


def _tidy_frag(s: str) -> str:
    """Nettoie un fragment possiblement COUPÉ (ex. « …en Europe ou ») : enlève le mot de liaison
    pendant en fin et pose « … ». Évite d'afficher une phrase tronquée en plein milieu."""
    s = _md_clean(s).rstrip(" ,;:-")
    if not s:
        return s
    if s[-1] in ".!?)»":
        return s
    mots = s.split()
    coupe = False
    # on retire jusqu'à 2 mots de liaison pendants en fin de fragment (signe d'une coupure)
    for _ in range(2):
        if mots and mots[-1].lower().strip(",;:.") in _TRAIL_STOP:
            mots.pop(); coupe = True
        else:
            break
    s = " ".join(mots).rstrip(" ,;:-")
    # « … » SEULEMENT si on a détecté une coupure (mot de liaison pendant) : sinon c'est un
    # fragment normal (titre, compétence) qui se termine proprement sans point.
    return (s + "…") if (coupe and s) else s


def _looks_truncated(s: str) -> bool:
    """Heuristique : la réponse semble coupée (ponctuation suspendue, parenthèse ouverte)."""
    s = (s or "").rstrip()
    if not s:
        return True
    if s[-1] in ",(:;-":
        return True
    low = s.lower()
    if low.endswith(("ex.", "(ex.", "par ex.", "exemple", "etc", "notamment", "comme")):
        return True
    if s.count("(") > s.count(")"):
        return True
    return False


def _coupe_lisible(texte: str, n: int) -> str:
    """Ramène un texte à `n` caractères SANS jamais le laisser finir au milieu d'un mot.

    Posé le 16/12/2026, sur une capture de production : le conseil se terminait par
    « …surtout avant le 31 / 12 / 2026 pour l ». La coupe à 260 caractères tombait en plein
    mot, et `_trim_to_sentence` ne rattrapait rien — parce que `_looks_truncated` ne
    reconnaît comme « coupé » qu'une ponctuation suspendue ou une parenthèse ouverte, pas
    un texte qui s'arrête simplement.

    On ne durcit pas `_looks_truncated` : il sert aussi à décider des RELANCES de modèle, et
    le rendre plus sévère ferait relancer des réponses parfaitement correctes qui ne
    finissent pas par un point. Le défaut est à l'AFFICHAGE, la correction y reste.

    Par ordre de préférence : la dernière phrase complète, sinon le dernier mot entier
    suivi d'une ellipse — jamais une syllabe orpheline.
    """
    t = (texte or "").strip()
    if n <= 0 or len(t) <= n:
        return t
    tete = t[:n]
    fins = [m.end() for m in re.finditer(r"[.!?…]", tete)]
    # Une phrase complète, à condition qu'il en reste assez pour dire quelque chose.
    if fins and fins[-1] >= n // 3:
        return tete[:fins[-1]].strip()
    espace = tete.rfind(" ")
    if espace > 0:
        return tete[:espace].rstrip(" ,;:-") + "…"
    return tete.rstrip(" ,;:-") + "…"


def _trim_to_sentence(s: str) -> str:
    """Si le texte est coupé, on le ramène à la dernière phrase complète (jamais de phrase coupée affichée).
    On essaie les fins de phrase de la plus tardive à la plus précoce, jusqu'à obtenir un texte NON tronqué
    (gère les abréviations type « ex. » qui ne sont pas de vraies fins de phrase)."""
    s = (s or "").strip()
    if not s or not _looks_truncated(s):
        return s
    ends = [m.end() for m in re.finditer(r"[.!?…]", s)]
    for cut in reversed(ends):
        cand = s[:cut].strip()
        if len(cand) >= 20 and not _looks_truncated(cand):
            return cand
    return s

# Glyphes « carreau »/cases/symboles parasites que le LLM glisse parfois dans un document
# (case à cocher, puce géométrique, caractère de remplacement) et qui s'affichent comme un petit
# carré dans Word/PDF. On les retire du texte des documents générés (CV, lettre).
_BOX_GLYPHS = "�☐☑☒■□▪▫◻◼◽◾◆◇●○•‣⁃⁌⁍∙◦❖⬛⬜"

# Caractères exotiques (tirets/espaces/guillemets) que la police PDF ne sait pas rendre -> « carreau ».
# On les NORMALISE vers un équivalent ASCII sûr (ex. le « e‑commerce » avec tiret insécable devenait « e■commerce »).
_CHAR_NORMALISE = {
    "‐": "-", "‑": "-", "‒": "-", "―": "-", "−": "-",  # tirets/moins exotiques
    "–": "-", "—": "-",                                              # en/em dash -> tiret simple
    " ": " ", " ": " ", " ": " ", " ": " ", " ": " ", # espaces insécables/fines
    "‘": "'", "’": "'", "‚": "'", "′": "'",                 # apostrophes typographiques
    "“": '"', "”": '"', "„": '"', "″": '"',                 # guillemets anglais
    "…": "...", "\u200b": "", "‌": "", "‍": "", "﻿": "",    # points de suspension / largeur nulle
}

def _sanitize_doc_text(s: str) -> str:
    """Nettoie le texte d'un document généré : normalise les tirets/espaces/guillemets exotiques (cause
    des « carreaux » dans le PDF), retire les glyphes parasites, le caractère de remplacement et les
    caractères de contrôle, sans toucher la ponctuation normale."""
    if not s:
        return s
    out = []
    for ch in str(s):
        if ch in _CHAR_NORMALISE:
            out.append(_CHAR_NORMALISE[ch]); continue
        if ch in _BOX_GLYPHS:
            continue
        # caractères de contrôle (hors \n \t) et zone privée (glyphes « tofu »)
        o = ord(ch)
        if (o < 32 and ch not in "\n\t") or (0xE000 <= o <= 0xF8FF):
            continue
        out.append(ch)
    cleaned = "".join(out)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" +([,.;:!?])", r"\1", cleaned)
    return cleaned.strip()


def apostrophes_droites(texte) -> str:
    """« n’ai » → « n'ai » : les règles de lecture ne connaissent que l'apostrophe du clavier d'ordinateur."""
    return re.sub("[\u2018\u2019\u02bc\u00b4]", "'", str(texte or ""))
