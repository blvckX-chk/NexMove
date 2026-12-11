"""Deux workers, une seule session : qui écrit en dernier écrase l'autre.

Pourquoi ce fichier existe. `main._user_locks` est un dictionnaire d'`asyncio.Lock` en mémoire
du processus, et il y a **deux workers uvicorn** (contrainte du VPS, voir `CLAUDE.md` §6). Deux
messages du même utilisateur qui tombent sur des workers différents n'étaient donc pas
sérialisés. La session est enregistrée en un seul bloc JSON (`SessionManager.set`), donc le
second write écrasait tout ce que le premier avait fait : crédit, quota, étape de conversation.

Mesure du 11/12/2026, deux processus et dix messages chacun : **10 incréments conservés sur
20**. C'est le même mécanisme que l'incident v4.12, cette fois sur la session elle-même.

Les deux erreurs ne coûtent pas pareil, et c'est ce qui fixe le comportement en cas de panne :
deux traitements concurrents peuvent perdre un compteur, ne pas répondre perd la personne. Le
verrou est donc **fail-open** : non obtenu dans le délai, on traite quand même et on journalise.

Lancer seul :
    python3 -m pytest tests/test_verrou_partage.py -q -s
"""
import inspect
import multiprocessing as mp
import os
import pathlib
import sqlite3
import sys
import tempfile
import time

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db  # noqa: E402
import main  # noqa: E402

MESSAGES_PAR_WORKER = 10


@pytest.fixture()
def base():
    return os.path.join(tempfile.mkdtemp(prefix="nexmove-verrou-"), "s.db")


def _worker(base, n, avec_verrou):
    """Un worker : lit la session, « traite » le message, incrémente, réécrit."""
    sm = db.SessionManager(base)
    vp = db.VerrouPartage(base) if avec_verrou else None
    for _ in range(n):
        jeton = vp.prendre("u1", ttl=30, attente=20) if vp else ""
        s = sm.get("u1") or {"compteur": 0}
        time.sleep(0.01)                       # le temps de traitement d'un message
        s["compteur"] = int(s.get("compteur", 0)) + 1
        sm.set("u1", s)
        if jeton:
            vp.rendre("u1", jeton)


def _deux_workers(base, avec_verrou):
    db.SessionManager(base).set("u1", {"compteur": 0})
    ctx = mp.get_context("fork")
    ps = [ctx.Process(target=_worker, args=(base, MESSAGES_PAR_WORKER, avec_verrou))
          for _ in range(2)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(timeout=60)
    for p in ps:
        assert p.exitcode == 0, "un worker a échoué"
    return int(db.SessionManager(base).get("u1")["compteur"])


def test_sans_verrou_partage_des_ecritures_sont_perdues(base, capsys):
    """Le défaut lui-même. Si ce test cesse d'échouer à prouver la perte, c'est que le
    stockage de session a changé, et le verrou peut être réexaminé."""
    garde = _deux_workers(base, avec_verrou=False)
    attendu = 2 * MESSAGES_PAR_WORKER
    with capsys.disabled():
        print(f"\n  sans verrou partagé : {garde}/{attendu} incréments conservés")
    assert garde < attendu


def test_avec_le_verrou_partage_aucune_ecriture_nest_perdue(base, capsys):
    garde = _deux_workers(base, avec_verrou=True)
    attendu = 2 * MESSAGES_PAR_WORKER
    with capsys.disabled():
        print(f"  avec verrou partagé : {garde}/{attendu} incréments conservés")
    assert garde == attendu


def test_un_seul_porteur_a_la_fois(base):
    v = db.VerrouPartage(base)
    jeton = v.essayer("u1")
    assert jeton
    assert v.essayer("u1") == "", "un deuxième porteur ne doit jamais l'obtenir"
    assert v.essayer("u2"), "un autre utilisateur n'est pas bloqué"


def test_seul_le_porteur_peut_rendre(base):
    v = db.VerrouPartage(base)
    jeton = v.essayer("u1")
    assert v.rendre("u1", "jeton-qui-nest-pas-le-bon") is False
    assert v.rendre("u1", jeton) is True
    assert v.essayer("u1"), "après restitution, le suivant passe"


def test_un_worker_mort_ne_bloque_personne(base):
    """Si un worker meurt en plein traitement, le verrou doit se libérer tout seul : sans ça,
    l'utilisateur serait bloqué jusqu'au redémarrage."""
    v = db.VerrouPartage(base)
    v.essayer("u1", ttl=0.2)
    assert v.essayer("u1") == ""
    time.sleep(0.3)
    assert v.essayer("u1"), "le verrou expiré doit être reprenable"


def test_lattente_rend_la_main_sans_boucler_sans_fin(base):
    v = db.VerrouPartage(base)
    v.essayer("u1", ttl=30)
    t0 = time.time()
    assert v.prendre("u1", ttl=30, attente=0.3) == ""
    assert 0.25 <= time.time() - t0 < 5


def test_la_table_ne_contient_aucun_identifiant(base):
    """Rien à effacer au titre du droit à l'effacement : la clé est hachée, donc la table ne
    porte aucun identifiant de personne (CLAUDE.md §1)."""
    v = db.VerrouPartage(base)
    v.essayer("un-identifiant-de-personne")
    con = sqlite3.connect(base)
    lignes = con.execute("SELECT cle, proprietaire FROM verrous").fetchall()
    con.close()
    assert lignes
    for cle, proprietaire in lignes:
        assert "un-identifiant-de-personne" not in (cle + proprietaire)


def test_le_chemin_des_messages_passe_par_le_verrou_partage():
    """Le verrou ne sert à rien s'il n'est pas sur le chemin : `route_incoming` est le point
    d'entrée unique des trois canaux."""
    assert "_verrou_utilisateur" in inspect.getsource(main.route_incoming)
    src = inspect.getsource(main._verrou_utilisateur)
    assert "_user_lock" in src, "le verrou local reste, il est gratuit pour un même worker"
    assert "verrous.essayer" in src and "verrous.rendre" in src


def test_le_ttl_depasse_lattente():
    """Attendre plus longtemps que la durée de vie du verrou n'aurait aucun sens : on
    attendrait un verrou déjà périmé."""
    assert main._VERROU_TTL > main._VERROU_ATTENTE


def test_une_base_indisponible_ne_bloque_pas_le_message(monkeypatch):
    """Fail-open, et c'est l'asymétrie des coûts qui le décide : deux traitements concurrents
    peuvent perdre un compteur, ne pas répondre perd la personne."""
    import asyncio

    def _boom(*a, **k):
        raise sqlite3.OperationalError("base verrouillée")

    monkeypatch.setattr(main.verrous, "essayer", _boom)
    passe = []

    async def _scenario():
        async with main._verrou_utilisateur("u1"):
            passe.append(True)

    asyncio.run(_scenario())
    assert passe == [True]


# ── Les écritures de session faites HORS du chemin des messages ──────────────────────────────
# Cinq endroits modifiaient la session de quelqu'un d'autre à partir d'une copie lue bien plus
# tôt, puis la réécrivaient en entier : relances, rappels testeurs, nudge, récompense de
# parrainage, débit des crédits d'un recruteur. Entre la lecture et l'écriture, la personne
# avait pu envoyer un message. Les deux plus coûteux étaient la récompense de parrainage et le
# débit de crédits : ils disparaissaient sans laisser de trace.

def test_maj_session_relit_avant_decrire(monkeypatch, tmp_path):
    """Le cas exact : une tâche de fond tient une session périmée, la personne écrit entre
    temps, et la tâche ne doit pas remettre l'ancienne valeur."""
    import asyncio

    sm = db.SessionManager(str(tmp_path / "s.db"))
    monkeypatch.setattr(main, "session_manager", sm)
    sm.set("u1", {"user_id": "u1", "etape": "ACTIF", "credits": 10})

    perimee = sm.get("u1")                      # ce que la tâche de fond a en main
    sm.set("u1", {**perimee, "etape": "CV_RECU"})   # la personne a écrit entre temps

    ecrite = asyncio.run(main._maj_session("u1", lambda x: x.update({"relance_sent": "hier"})))
    assert ecrite["relance_sent"] == "hier"
    assert ecrite["etape"] == "CV_RECU", "l'écriture de fond a écrasé ce que la personne a fait"

    # Et l'ancienne façon de faire, pour montrer ce qui se perdait.
    perimee["relance_sent"] = "hier"
    sm.set("u1", perimee)
    assert sm.get("u1")["etape"] == "ACTIF"


def test_maj_session_ne_recree_pas_un_compte_supprime(monkeypatch, tmp_path):
    """Une relance programmée ne doit pas faire revivre une session effacée (RGPD)."""
    import asyncio

    sm = db.SessionManager(str(tmp_path / "s.db"))
    monkeypatch.setattr(main, "session_manager", sm)
    assert asyncio.run(main._maj_session("inconnu", lambda x: x.update({"a": 1}))) is None
    assert sm.get("inconnu") is None


def test_un_debit_de_credits_est_recalcule_sur_la_session_fraiche(monkeypatch, tmp_path):
    import asyncio

    sm = db.SessionManager(str(tmp_path / "s.db"))
    monkeypatch.setattr(main, "session_manager", sm)
    sm.set("r1", {"user_id": "r1", "credits": 5})

    def _debite(x, _c=2):
        x["credits"] = max(0, main._credit_balance(x) - _c)

    sm.set("r1", {"user_id": "r1", "credits": 3})       # il a dépensé entre temps
    assert asyncio.run(main._maj_session("r1", _debite))["credits"] == 1


@pytest.mark.parametrize("nom", ["relances", "rappel_testeurs", "nudge"])
def test_les_taches_de_fond_passent_par_maj_session(nom):
    src = inspect.getsource(getattr(main, nom))
    assert "_maj_session" in src, f"{nom} doit écrire sous verrou"
    assert "session_manager.set(" not in src, f"{nom} écrit encore la session en direct"


def test_le_chemin_historique_api_chat_est_sous_verrou():
    """`/api/chat` (n8n) traite un message complet sans passer par route_incoming : il n'avait
    aucun verrou, pas même local."""
    assert "_verrou_utilisateur" in inspect.getsource(main.chat)
    assert "_verrou_utilisateur" in inspect.getsource(main.set_session)
