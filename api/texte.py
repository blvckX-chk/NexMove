"""Nettoyer et couper un texte avant de l'afficher.

Rien ici ne connaît une personne ni un canal : une chaîne entre, une chaîne sort.
"""
import re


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
