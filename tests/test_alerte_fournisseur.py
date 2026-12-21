"""Un fournisseur IA qui s'éteint pour cause de crédits ne doit pas s'éteindre en silence.

21/12/2026 — question du Propriétaire : « est-ce que j'ai une alerte qui doit venir au compte
admin lorsque les crédits Tchavi arrivent à une limite critique ? » Réponse : non, et le trou
était net.

Un 402 (crédits épuisés) ou un 401 (clé révoquée) n'était pas dans `_LLM_FALLBACK_STATUS`. Il
levait donc un `RuntimeError` générique, que le `except Exception` de `call_groq` attrapait pour
passer au fournisseur suivant. La cascade faisait son travail — le bot continuait de répondre —
mais **le premium s'éteignait sans un mot**. Les comptes payants et l'admin recevaient des
modèles gratuits, et la seule trace était une ligne de log que personne ne lit en temps réel.

C'est la pire forme de panne : le service ne tombe pas, il se dégrade. Rien ne la signale parce
que tout « marche ».

Ces tests tiennent sur trois exigences :
  1. un refus de facturation ou d'authentification est distingué d'une panne passagère ;
  2. il déclenche une alerte admin, et **une seule par épisode** ;
  3. le rétablissement est signalé aussi — sinon l'admin recharge et ne sait pas si ça a repris.
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import llm


@pytest.fixture(autouse=True)
def _etat_propre():
    """L'état des blocages est un module global : sans remise à zéro, l'ordre des tests décide
    du résultat. On a déjà perdu du temps là-dessus sur les compteurs de quota (voir conftest)."""
    llm._FOURNISSEURS_BLOQUES.clear()
    llm.set_alerte_fournisseur(None)
    yield
    llm._FOURNISSEURS_BLOQUES.clear()
    llm.set_alerte_fournisseur(None)


# ── 1 · Transitoire ou définitif : ce n'est pas la même panne ────────────────────────────────

def test_une_panne_passagere_nest_pas_un_blocage():
    """429, 503, 500 : ça repart tout seul. Alerter là-dessus noierait les vraies alertes."""
    for code in (408, 429, 500, 502, 503, 504, 529):
        assert code in llm._LLM_FALLBACK_STATUS
        assert code not in llm._STATUT_NON_TRANSITOIRE, (
            f"{code} est passager : il ne doit pas déclencher d'alerte de facturation")


@pytest.mark.parametrize("code,motif", [(401, "cle_refusee"), (402, "credits_epuises"),
                                        (403, "acces_refuse")])
def test_un_refus_de_facturation_est_reconnu_comme_tel(code, motif):
    """402 = crédits épuisés, 401 = clé révoquée, 403 = accès retiré. Aucun ne se répare sans
    qu'un humain paie ou remplace la clé : ce sont les seuls qui méritent une alerte."""
    assert llm._STATUT_NON_TRANSITOIRE[code] == motif
    assert code not in llm._LLM_FALLBACK_STATUS, (
        f"{code} ne doit pas être traité comme une panne passagère : on le reverrait à chaque appel")


# ── 2 · L'alerte part, et une seule fois ─────────────────────────────────────────────────────

def test_lalerte_part_une_seule_fois_par_episode():
    """Un fournisseur à crédits épuisés refuse CHAQUE appel. Alerter à chaque fois, c'est
    transformer l'alerte en bruit — et une alerte qu'on apprend à ignorer ne sert plus à rien.
    Même principe que /api/selfcheck, qui n'alerte que sur changement d'état."""
    recues = []

    async def _scenario():
        async def cb(nom, code, motif, detail):
            recues.append((nom, code, motif))
        llm.set_alerte_fournisseur(cb)
        for _ in range(25):                       # 25 appels pendant la panne
            llm._signaler("tchavi", 402, "insufficient credits")
        await asyncio.sleep(0)                    # laisse partir les tâches

    asyncio.run(_scenario())
    assert recues == [("tchavi", 402, "credits_epuises")], (
        f"une alerte attendue, {len(recues)} envoyées — l'admin serait noyé")


def test_un_motif_different_realerte():
    """Les crédits sont rechargés mais la clé est révoquée : c'est un AUTRE problème, et
    l'admin doit l'apprendre. On ne se tait que sur le même motif."""
    recues = []

    async def _scenario():
        async def cb(nom, code, motif, detail):
            recues.append(code)
        llm.set_alerte_fournisseur(cb)
        llm._signaler("tchavi", 402, "credits")
        llm._signaler("tchavi", 402, "credits")
        llm._signaler("tchavi", 401, "revoked")
        await asyncio.sleep(0)

    asyncio.run(_scenario())
    assert recues == [402, 401]


def test_letat_est_lisible_pour_la_surveillance():
    """/api/selfcheck et le panel admin lisent cet état. Sans `depuis`, impossible de dire
    depuis quand le premium est éteint."""
    llm._signaler("tchavi", 402, "insufficient credits")
    etat = llm.fournisseurs_bloques()
    assert "tchavi" in etat
    assert etat["tchavi"]["code"] == 402
    assert etat["tchavi"]["motif"] == "credits_epuises"
    assert etat["tchavi"]["depuis"]
    etat["tchavi"]["code"] = 999                      # une copie, pas l'état réel
    assert llm.fournisseurs_bloques()["tchavi"]["code"] == 402


def test_la_date_de_debut_ne_bouge_pas_pendant_lepisode():
    """« Bloqué depuis 09:12 » doit rester 09:12 au bout de trois heures, pas se réécrire à
    chaque appel refusé — sinon l'admin ne sait jamais depuis combien de temps ça dure."""
    llm._signaler("tchavi", 402, "credits")
    depuis = llm.fournisseurs_bloques()["tchavi"]["depuis"]
    for _ in range(5):
        llm._signaler("tchavi", 402, "credits")
    assert llm.fournisseurs_bloques()["tchavi"]["depuis"] == depuis


# ── 3 · Le rétablissement se dit aussi ───────────────────────────────────────────────────────

def test_le_retablissement_est_signale_et_lepisode_se_ferme():
    recues = []

    async def _scenario():
        async def cb(nom, code, motif, detail):
            recues.append(motif)
        llm.set_alerte_fournisseur(cb)
        llm._signaler("tchavi", 402, "credits")
        await asyncio.sleep(0)
        llm._debloquer("tchavi")
        await asyncio.sleep(0)
        llm._signaler("tchavi", 402, "credits")       # nouvelle panne = nouvelle alerte
        await asyncio.sleep(0)

    asyncio.run(_scenario())
    assert recues == ["credits_epuises", "retabli", "credits_epuises"]


def test_debloquer_un_fournisseur_sain_ne_dit_rien():
    """On appelle _debloquer sur chaque succès : il ne doit parler que s'il y avait une panne."""
    recues = []

    async def _scenario():
        async def cb(nom, code, motif, detail):
            recues.append(motif)
        llm.set_alerte_fournisseur(cb)
        llm._debloquer("groq")
        await asyncio.sleep(0)

    asyncio.run(_scenario())
    assert recues == []


# ── 4 · Rien de tout ça ne doit casser la cascade ────────────────────────────────────────────

def test_sans_callback_le_signalement_ne_leve_pas():
    """Au démarrage, ou dans un test, le callback peut ne pas être branché. Un fournisseur
    bloqué ne doit pas faire tomber l'appel IA en plus."""
    llm.set_alerte_fournisseur(None)
    llm._signaler("tchavi", 402, "credits")
    assert "tchavi" in llm.fournisseurs_bloques()


def test_hors_boucle_asyncio_le_signalement_ne_leve_pas():
    """`_signaler` est appelé depuis du code async, mais une tâche de fond ou un test peut
    l'atteindre sans boucle. Il journalise alors, il ne jette pas."""
    async def cb(nom, code, motif, detail):      # pragma: no cover — jamais atteint ici
        raise AssertionError("ne devrait pas être appelé sans boucle")
    llm.set_alerte_fournisseur(cb)
    llm._signaler("tchavi", 402, "credits")      # pas de boucle en cours : doit passer
    assert llm.fournisseurs_bloques()["tchavi"]["code"] == 402


def test_lexception_porte_le_code():
    """Le trou d'origine venait de là : un RuntimeError générique ne permettait pas de savoir
    QUE signaler. L'exception dédiée porte le code et le détail."""
    b = llm._LLMBloque("tchavi", 402, "insufficient credits for this request")
    assert b.code == 402 and b.nom == "tchavi"
    assert "insufficient credits" in b.detail
    assert "402" in str(b)
