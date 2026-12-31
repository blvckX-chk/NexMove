"""Les modèles payants : pour quel travail, pour quel compte, et jusqu'à combien par jour.

Le Propriétaire, 29/12/2026 : « Met en priorité les IA payantes sur les options que ça va améliorer, en fonction des types de compte. »
Un modèle payant se justifie là où la personne garde le résultat : son CV, sa lettre, la lecture d'une photo. Reconnaître une commande ou
trier un message se fait aussi bien gratuitement. Partout ailleurs il sert de secours : avant, un compte gratuit lisait « surchargé »
quand les trois modèles gratuits refusaient ensemble.

La dépense est comptée à chaque réponse et s'arrête au plafond. Le bot continue alors avec les modèles gratuits.
"""
import logging
import os
from datetime import datetime, timezone

from db import cache

logger = logging.getLogger("forge-nex")

CREDITS_PAR_FRANC = 3        # Tchavi vend ses crédits en F CFA (page des prix lue le 29/12/2026)


def _nombre(variable: str, defaut: float) -> float:
    try:
        return max(0.0, float(os.getenv(variable, "").strip() or defaut))
    except ValueError:
        logger.error(f"[ia] {variable} n'est pas un nombre : {defaut} à la place")
        return defaut


PLAFOND = _nombre("IA_BUDGET_JOUR_FCFA", 500)          # F CFA par jour, tous comptes réunis. 0 : aucun modèle payant.

# ── Qui a droit à quoi ──
TETE, SECOURS, JAMAIS = "tete", "secours", ""          # essayé en premier, essayé si tous les gratuits refusent, jamais
FORT, COURANT = "fort", "courant"                      # TCHAVI_GENERATE_MODEL, TCHAVI_MODEL
#              gratuit             testeur             abonné            tâche de fond
_DROITS = {
    "redaction": ((TETE, COURANT), (TETE, FORT), (TETE, FORT), (SECOURS, COURANT)),       # CV, lettre, relecture du CV
    "image": ((SECOURS, COURANT), (TETE, COURANT), (TETE, COURANT), (SECOURS, COURANT)),     # capture, photo d'une annonce
    "conseil": ((SECOURS, COURANT), (TETE, COURANT), (TETE, COURANT), (SECOURS, COURANT)),  # conversation, choix des offres
    # Un choix à peser, un récit, ou une réponse que la relecture a refusée (v5.6). Prêt pour les comptes gratuits : rien ne part tant que `OUVERT_A` ne
    # les nomme pas, et la page de confidentialité avec lui.
    "difficile": ((TETE, COURANT), (TETE, COURANT), (TETE, COURANT), (SECOURS, COURANT)),
    "profil": ((JAMAIS, COURANT), (TETE, COURANT), (TETE, COURANT), (JAMAIS, COURANT)),    # lire un CV à plusieurs modèles
    "tri": ((SECOURS, COURANT),) * 4,                                                        # comprendre une phrase, classer
}
_RANG = {"free": 0, "testeur": 1, "premium": 2, "pro": 2, "vip": 2, "admin": 2, "interne": 3}
_ABONNES, _TESTEURS = "abonnés et admin", "testeurs"
_NOMS = ("gratuits", _TESTEURS, _ABONNES, "tâches de fond")
# Les testeurs ont les mêmes modèles que les abonnés, avec la moitié du budget (le Propriétaire, 29/12/2026). Tout ce qui n'est pas un abonné se
# partage cette moitié : une journée de lancement ne prive jamais un abonné de ce qu'il a payé.
_PART_DES_AUTRES = 0.5
# À qui la politique de confidentialité (point 4) dit que cette passerelle est ouverte. Le texte des autres n'y part pas. En ajouter
# un se fait avec la page, dans le même commit ; tests/test_depense.py tient les deux ensemble.
OUVERT_A = frozenset({_ABONNES, _TESTEURS})


def _cle(quoi: str) -> str:
    return f"_ia_depense:{datetime.now(timezone.utc):%Y-%m-%d}:{quoi}"


def depense_du_jour(quoi: str = "total") -> float:
    """En F CFA."""
    return float(cache.get(_cle(quoi)) or 0)


def _des_autres() -> float:
    return sum(depense_du_jour(n) for n in _NOMS if n != _ABONNES)


def droit(usage: str, compte: str) -> tuple:
    """(place, niveau) du modèle payant pour ce travail. Un compte inconnu est traité comme gratuit."""
    rang = _RANG.get(compte, 0)
    place, niveau = _DROITS[usage][rang]
    if _NOMS[rang] not in OUVERT_A:
        return JAMAIS, niveau
    if place:
        try:
            if depense_du_jour() >= PLAFOND or (_NOMS[rang] != _ABONNES and _des_autres() >= PLAFOND * _PART_DES_AUTRES):
                return JAMAIS, niveau
        except Exception as e:                         # sans compteur, on ne sait plus ce qu'on dépense : on ne dépense pas
            logger.error(f"[ia] compteur de dépense illisible, modèles payants arrêtés : {type(e).__name__}")
            return JAMAIS, niveau
    return place, niveau


# ── Ce que coûte une réponse ──
# Crédits pour 1 000 jetons lus, puis écrits : pages publiques des modèles, 29/12/2026, sans les remises qui finissent.
_PRIX = {"claude-haiku-5-5": (0.22, 1.1), "claude-sonnet-5-6": (4.4, 22.0), "claude-sonnet-5-5": (4.4, 22.0), "gpt-6-luna": (0.22, 1.1),
         "gemini-3.8-flash": (1.741, 8.44), "gpt-4o-mini": (0.33, 1.3), "gpt-4o": (5.5, 22.0)}
_PRIX_INCONNU = (5.5, 28.0)                            # compté cher exprès : un modèle dont on ignore le prix ne doit pas vider le compte


def prix(modele: str) -> tuple:
    return _PRIX.get(str(modele).rpartition("/")[2], _PRIX_INCONNU)


def cout(modele: str, lus: int, ecrits: int) -> float:
    """En F CFA."""
    entree, sortie = prix(modele)
    return (lus * entree + ecrits * sortie) / 1000 / CREDITS_PAR_FRANC


def compter(modele: str, compte: str, reponse: dict, envoye: int, recu: int) -> bool:
    """Ajoute une réponse payante à la journée. Vrai si c'est elle qui atteint le plafond.

    `envoye`, `recu` : longueurs des textes. Elles servent quand le fournisseur ne donne pas ses jetons, à trois caractères l'un : trop
    plutôt que pas assez."""
    u = (reponse or {}).get("usage") or {}
    lus, ecrits = (int(u.get(k) or 0) for k in ("prompt_tokens", "completion_tokens"))
    f = cout(modele, lus or envoye // 3, ecrits or recu // 3)
    try:
        cache.ajouter(_cle(_NOMS[_RANG.get(compte, 0)]), f, 3 * 86400)
        total = cache.ajouter(_cle("total"), f, 3 * 86400)
    except Exception as e:
        logger.error(f"[ia] dépense de {f:.2f} F non comptée : {type(e).__name__}")
        return False
    return bool(PLAFOND) and total >= PLAFOND > total - f


def resume() -> str:
    """La ligne de `/ia`, pour l'administrateur."""
    par = [(n, depense_du_jour(n)) for n in _NOMS]
    detail = " · ".join(f"{n} {_f(v)}" for n, v in par if v)
    return f"💳 Modèles payants aujourd'hui : *{_f(depense_du_jour())} F CFA* sur {_f(PLAFOND)}" + (f"\n_{detail}_" if detail else "")


def _f(x: float) -> str:
    return f"{x:.0f}" if x >= 10 or x == int(x) else f"{x:.1f}".replace(".", ",")
