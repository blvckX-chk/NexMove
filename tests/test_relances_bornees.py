"""Une relance qui ne s'arrête jamais n'est pas une relance.

21/12/2026 — demande du Propriétaire : « améliore le côté relances des comptes, pour les
inciter à utiliser ». En regardant, le défaut n'était pas que les relances étaient trop molles :
c'est qu'elles étaient **sans fin**.

Les trois relances du bot — inactifs, testeurs silencieux, recruteurs à offre en attente —
avaient chacune une fenêtre anti-doublon (72 h, 4 jours, 48 h) et **aucun plafond**. Une fenêtre
espace les rappels, elle ne les arrête pas. Un compte gratuit silencieux depuis six mois recevait
une soixantaine de messages jamais ouverts. Ce n'est pas de l'incitation, c'est ce qui fait
couper le bot.

Ces tests portent sur la FAMILLE, pas sur un exemplaire :
  1. le plafond s'applique, et il s'applique aux trois ;
  2. revenir remet le compteur à zéro — quelqu'un qui répond mérite qu'on lui reparle ;
  3. aucune relance ne promet une chose que le bot n'a pas vérifiée.

Le point 3 est la raison du changement de texte. L'ancien disait « de nouvelles opportunités
correspondent PEUT-ÊTRE à ton profil » sans avoir rien cherché. Une relance qui ment une fois
tue toutes les suivantes.
"""
from __future__ import annotations

import ast
import os
import pathlib
import re
import sys
from datetime import datetime, timedelta, timezone

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main

MAIN_PY = pathlib.Path(main.__file__)


def _session(derniere_activite=None, rappel=None, **extra) -> dict:
    s = {"user_id": "u1", "chat_id": "1", "channel": "telegram"}
    if derniere_activite:
        s["derniere_activite"] = derniere_activite.isoformat()
    s.update(extra)
    return s


# ── 1 · Le plafond existe, et il borne vraiment ──────────────────────────────────────────────

def test_le_plafond_arrete_les_relances_sans_reponse():
    now = datetime.now(timezone.utc)
    s = _session(derniere_activite=now - timedelta(days=200),
                 relance_sent=(now - timedelta(days=3)).isoformat())
    envoyees = 0
    for _ in range(50):                       # six mois de cron quotidien, en accéléré
        ok, sans = main._relance_cap(s, "relance_sent", "relances_sans_reponse")
        if not ok:
            break
        s["relances_sans_reponse"] = sans + 1
        envoyees += 1
    assert envoyees == main.RELANCES_MAX_SANS_REPONSE, (
        f"après {main.RELANCES_MAX_SANS_REPONSE} rappels sans réponse on doit se taire, "
        f"or on en a envoyé {envoyees}")


def test_sans_plafond_le_test_echouerait():
    """Garde-fou sur le garde-fou : si quelqu'un remet le plafond à zéro ou l'enlève,
    le test ci-dessus doit le voir. On vérifie que la constante est un vrai entier > 0."""
    assert isinstance(main.RELANCES_MAX_SANS_REPONSE, int)
    assert main.RELANCES_MAX_SANS_REPONSE > 0


# ── 2 · Revenir rouvre la porte ───────────────────────────────────────────────────────────────

def test_revenir_remet_le_compteur_a_zero_et_compte_le_retour():
    now = datetime.now(timezone.utc)
    s = _session(derniere_activite=now - timedelta(hours=1),        # active APRÈS le rappel
                 relance_sent=(now - timedelta(days=2)).isoformat(),
                 relances_sans_reponse=main.RELANCES_MAX_SANS_REPONSE)
    ok, sans = main._relance_cap(s, "relance_sent", "relances_sans_reponse")
    assert ok, "quelqu'un qui est revenu après un rappel doit pouvoir être relancé plus tard"
    assert sans == 0
    assert s["relances_revenus"] == 1, "le retour doit être compté — sinon rien n'est mesuré"


def test_ne_pas_revenir_ne_compte_aucun_retour():
    now = datetime.now(timezone.utc)
    s = _session(derniere_activite=now - timedelta(days=30),        # inactif depuis le rappel
                 relance_sent=(now - timedelta(days=2)).isoformat(),
                 relances_sans_reponse=1)
    ok, sans = main._relance_cap(s, "relance_sent", "relances_sans_reponse")
    assert ok and sans == 1
    assert "relances_revenus" not in s


@pytest.mark.parametrize("session", [
    {"relance_sent": "pas-une-date", "derniere_activite": "hier"},
    {"relance_sent": None, "derniere_activite": None},
    {"relance_sent": "2026-12-01T00:00:00+00:00"},          # activité absente
    {"derniere_activite": "2026-12-01T00:00:00+00:00"},     # jamais relancé
])
def test_une_date_illisible_ne_fait_pas_tomber_la_relance(session):
    """Les sessions viennent de JSON écrit par des versions antérieures : une date absente ou
    cassée doit laisser passer, pas lever. Le cron tourne sur TOUTES les sessions — une seule
    qui jette arrête la boucle et prive tout le monde de relance."""
    ok, sans = main._relance_cap({"user_id": "u1", **session},
                                 "relance_sent", "relances_sans_reponse")
    assert ok and sans == 0


# ── 3 · La famille : les trois relances sont bornées ─────────────────────────────────────────

RELANCES_DU_BOT = {
    "relances": ("relance_sent", "relances_sans_reponse"),
    "rappel_testeurs": ("testeur_rappel_le", "testeur_sans_reponse"),
    "nudge": ("nudge_sent", "nudge_sans_reponse"),
}


def _corps(nom: str) -> str:
    arbre = ast.parse(MAIN_PY.read_text(encoding="utf-8"))
    for n in ast.walk(arbre):
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name == nom:
            return ast.get_source_segment(MAIN_PY.read_text(encoding="utf-8"), n) or ""
    raise AssertionError(f"fonction {nom} introuvable dans main.py")


@pytest.mark.parametrize("fonction,cles", sorted(RELANCES_DU_BOT.items()))
def test_chaque_relance_du_bot_passe_par_le_plafond(fonction, cles):
    """C'est le test de famille. Une nouvelle relance ajoutée sans plafond le fera échouer —
    et c'est exactement ce qu'on veut, parce que le défaut d'origine était présent dans les
    trois d'un coup, chacune réécrite séparément sans que personne voie le motif."""
    src = _corps(fonction)
    cle_date, cle_compteur = cles
    assert "_relance_cap(" in src, (
        f"{fonction} envoie des rappels sans passer par _relance_cap : rien ne les arrête")
    assert cle_date in src and cle_compteur in src, (
        f"{fonction} doit borner sur ({cle_date}, {cle_compteur})")
    enregistre = re.search(rf'_noter_relance\(\s*x,\s*"{cle_date}",\s*"{cle_compteur}"', src)
    assert enregistre, (
        f"{fonction} ne réenregistre pas {cle_compteur} : le compteur resterait à 0 pour toujours")


def test_noter_une_relance_fait_avancer_le_compteur_jusquau_plafond():
    """Les trois relances écrivent par `_noter_relance` : c'est elle qui doit compter."""
    s = {"derniere_activite": (datetime.now(timezone.utc) - timedelta(hours=100)).isoformat()}
    for attendu in range(1, main.RELANCES_MAX_SANS_REPONSE + 1):
        assert main._relance_cap(s, "relance_sent", "relances_sans_reponse")[0]
        main._noter_relance(s, "relance_sent", "relances_sans_reponse", datetime.now(timezone.utc))
        assert s["relances_sans_reponse"] == attendu
    assert not main._relance_cap(s, "relance_sent", "relances_sans_reponse")[0]


# ── 4 · Aucune relance ne promet ce qu'on n'a pas vérifié ────────────────────────────────────

# Formulations qui affirment un RÉSULTAT que le bot n'a pas cherché avant d'envoyer le message.
# « peut-être » n'est pas une excuse : on ne couvre pas une affirmation invérifiable, on la retire.
PROMESSES_NON_VERIFIEES = [
    re.compile(r"opportunit[ée]s? correspondent", re.I),
    re.compile(r"offres? (?:qui )?(?:te )?correspond", re.I),
    re.compile(r"nouvelles? offres? pour toi", re.I),
    re.compile(r"j'?ai trouv[ée] (?:quelque chose|des offres)", re.I),
]


def _textes_des_relances() -> list[tuple[str, str]]:
    """Les chaînes ENVOYÉES par les fonctions de relance — docstrings exclues.

    L'exclusion n'est pas un détail de confort : les docstrings de ces fonctions CITENT les
    tournures interdites pour expliquer pourquoi elles le sont. Un scanner qui les lit signale
    le commentaire qui corrige le défaut. C'est la leçon du scanner de promesses de la v4.59,
    qui avait buté sur CONSEILLER_PERSONA pour exactement la même raison.
    """
    source = MAIN_PY.read_text(encoding="utf-8")
    arbre = ast.parse(source)
    cibles = set(RELANCES_DU_BOT) | {"_relance_utile"}
    out = []
    for n in ast.walk(arbre):
        if not (isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name in cibles):
            continue
        # Une chaîne seule sur sa ligne est une docstring ou un commentaire : ce n'est jamais
        # un message envoyé. On note leurs positions pour les écarter.
        docs = {id(st.value) for st in ast.walk(n)
                if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant)
                and isinstance(st.value.value, str)}
        for sous in ast.walk(n):
            if isinstance(sous, ast.Constant) and isinstance(sous.value, str) and id(sous) not in docs:
                out.append((n.name, sous.value))
    return out


def test_le_scanner_voit_bien_les_textes_de_relance():
    """Un scanner qui ne trouve rien passe au vert pour une mauvaise raison."""
    textes = _textes_des_relances()
    assert len(textes) >= 10, f"seulement {len(textes)} chaînes vues — le scanner ne regarde pas au bon endroit"
    assert any("stop" in t.lower() for _, t in textes), "l'opt-out /stop devrait apparaître"


def test_aucune_relance_ne_promet_une_opportunite_non_cherchee():
    fautes = [(f, t) for f, t in _textes_des_relances()
              if any(p.search(t) for p in PROMESSES_NON_VERIFIEES)]
    assert not fautes, (
        "une relance affirme avoir des opportunités pour quelqu'un sans avoir cherché :\n" +
        "\n".join(f"  {f} : {t[:120]}" for f, t in fautes))


@pytest.mark.parametrize("session,attendu", [
    ({}, "CV"),
    ({"cv_parsed": True}, "cherches"),
    ({"cv_parsed": True, "missions_faites": ["recherche"]}, "testorientation"),
    ({"cv_parsed": True, "missions_faites": ["recherche", "orientation"]}, "cherché"),
])
def test_la_relance_parle_de_ce_que_la_personne_na_pas_fait(session, attendu):
    """Un « alors, ça donne quoi ? » reçoit « ça va ». Une relance qui nomme l'étape non
    franchie donne une raison de revenir. Même principe que /api/rappel-testeurs."""
    msg = main._relance_utile(session)
    assert attendu in msg, f"attendu « {attendu} » dans :\n{msg}"
    assert "/stop" in msg, "l'opt-out doit rester sur chaque relance"
