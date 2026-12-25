"""Deux workers, une seule session : le dernier qui écrit effaçait l'autre.

`_user_lock` est un `asyncio.Lock`, donc propre à un processus, et uvicorn en lance deux. Deux
messages rapprochés de la même personne pouvaient être traités en même temps ; la session étant
écrite en un seul bloc, l'étape, le compteur ou le crédit du premier disparaissait.

La mesure passe par le vrai `route_incoming`, dans deux vrais processus.
"""
import asyncio
import inspect
import io
import multiprocessing as mp
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import main

MESSAGES = 10


@pytest.fixture()
def base(monkeypatch, tmp_path):
    """Sessions et verrous dans une base neuve, partagée par les processus du test."""
    chemin = str(tmp_path / "s.db")
    monkeypatch.setattr(main, "session_manager", db.SessionManager(chemin))
    monkeypatch.setattr(main, "verrous", db.VerrouPartage(chemin))
    monkeypatch.setattr(main, "cache", db.Cache(chemin))
    monkeypatch.setattr(main, "boite", db.BoiteReception(chemin))
    monkeypatch.setattr(main, "_user_locks", {})
    return chemin


# ── Deux processus, le vrai chemin des messages ──────────────────────────────────────────

def _worker(depart, avec_verrou_partage):
    async def _traite(channel, user_id, chat_id, username, raw):
        s = main.session_manager.get(user_id)
        await asyncio.sleep(0.01)              # le temps d'un appel IA, en petit
        s["compteur"] += 1
        main.session_manager.set(user_id, s)

    main._route_incoming = _traite
    if not avec_verrou_partage:                # l'état d'avant : verrou local seulement
        async def _sans(uid, fin):
            return ""
        main._prendre_verrou_partage = _sans

    async def _tout():
        await asyncio.gather(*[main.route_incoming("telegram", "u1", "u1", "x", {})
                               for _ in range(MESSAGES)])
    depart.wait(timeout=20)
    asyncio.run(_tout())


def _deux_workers(avec_verrou_partage):
    main.session_manager.set("u1", {"compteur": 0})
    ctx = mp.get_context("fork")
    depart = ctx.Barrier(2)
    ps = [ctx.Process(target=_worker, args=(depart, avec_verrou_partage)) for _ in range(2)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(timeout=60)
    assert [p.exitcode for p in ps] == [0, 0]
    return main.session_manager.get("u1")["compteur"]


def test_le_verrou_local_seul_perd_des_ecritures(base):
    """Prouve que la mesure voit bien le défaut : sans elle, le test suivant ne dirait rien."""
    assert _deux_workers(avec_verrou_partage=False) < 2 * MESSAGES


def test_deux_workers_ne_perdent_plus_rien(base):
    assert _deux_workers(avec_verrou_partage=True) == 2 * MESSAGES


def _reserve(depart, file):
    depart.wait(timeout=20)
    file.put(sum(main.boite.deposer(f"telegram:{i}", "telegram", "u1", "u1", "x", {}, "w", 60) for i in range(200)))


def test_un_message_livre_deux_fois_nest_traite_quune_fois(base):
    """Telegram et Meta relivrent parfois un message, et les deux copies peuvent tomber chacune
    sur un worker."""
    ctx = mp.get_context("fork")
    depart, file = ctx.Barrier(2), ctx.Queue()
    ps = [ctx.Process(target=_reserve, args=(depart, file)) for _ in range(2)]
    for p in ps:
        p.start()
    total = file.get(timeout=60) + file.get(timeout=60)
    for p in ps:
        p.join(timeout=60)
    assert total == 200


# ── Le verrou lui-même ───────────────────────────────────────────────────────────────────

def test_un_seul_porteur_et_lui_seul_peut_rendre(base):
    v = main.verrous
    jeton = v.essayer("u1", ttl=30)
    assert jeton and v.essayer("u1", ttl=30) == ""
    assert v.essayer("u2", ttl=30), "une autre personne n'est pas bloquée"
    assert v.rendre("u1", "un-autre-jeton") is False
    assert v.rendre("u1", jeton) is True
    assert v.essayer("u1", ttl=30)


def test_un_worker_mort_libere_la_personne(base):
    ancien = main.verrous.essayer("u1", ttl=0.1)
    time.sleep(0.15)
    assert main.verrous.essayer("u1", ttl=30)
    assert main.verrous.prolonger("u1", ancien, ttl=30) is False, "l'ancien porteur le reprendrait"


def test_un_traitement_long_garde_son_verrou(base, monkeypatch):
    """Sans prolongation, un traitement plus long que la durée de vie laisserait entrer le
    message suivant.

    Horloge simulée, avec les vraies durées. En temps réel, il fallait raccourcir la vie du verrou à
    0,3 s : une pause de la machine de CI suffisait à l'expirer, et `main` a rougi le 25/12/2026
    sans que rien ne soit cassé."""
    import db
    heure, dormir = [1_000_000.0], asyncio.sleep

    class _Horloge:
        time = staticmethod(lambda: heure[0])

        def __getattr__(self, nom):
            return getattr(time, nom)

    async def _dort(duree, *_):
        fin = heure[0] + duree
        while heure[0] < fin:
            await dormir(0)

    async def _scenario():
        async with main._verrou_utilisateur("u1"):
            for _ in range(40):                       # 200 s de traitement, plus de quatre vies
                heure[0] += 5
                for _ in range(3):
                    await dormir(0)
                assert main.verrous.essayer("u1", ttl=1) == "", f"entré après {heure[0] - 1_000_000:.0f} s"
        assert main.verrous.essayer("u1", ttl=1), "rendu à la fin"
    monkeypatch.setattr(db, "time", _Horloge())
    monkeypatch.setattr(main.asyncio, "sleep", _dort)
    asyncio.run(asyncio.wait_for(_scenario(), 30))


def test_le_verrou_est_rendu_meme_apres_une_erreur(base):
    async def _scenario():
        async with main._verrou_utilisateur("u1"):
            raise ValueError("traitement raté")
    with pytest.raises(ValueError):
        asyncio.run(_scenario())
    assert not main._user_lock("u1").locked()
    assert main.verrous.essayer("u1", ttl=1)


def test_une_base_indisponible_ne_fait_pas_taire_le_bot(base, monkeypatch):
    def _panne(*a, **k):
        raise OSError("disque plein")
    monkeypatch.setattr(main.verrous, "essayer", _panne)

    async def _scenario():
        async with main._verrou_utilisateur("u1"):
            return "traité"
    assert asyncio.run(_scenario()) == "traité"


def test_deux_personnes_qui_sattendent_finissent_par_passer(base, monkeypatch):
    """A termine son profil et récompense B pendant que B récompense A."""
    monkeypatch.setattr(main, "_VERROU_ATTENTE", 0.3)
    main.session_manager.set("a", {"user_id": "a"})
    main.session_manager.set("b", {"user_id": "b"})

    async def _un(moi, autre):
        async with main._verrou_utilisateur(moi):
            await asyncio.sleep(0.05)
            await main._maj_session(autre, lambda x: x.update(premium=True))

    async def _scenario():
        await asyncio.wait_for(asyncio.gather(_un("a", "b"), _un("b", "a")), timeout=10)
    asyncio.run(_scenario())
    assert main.session_manager.get("a")["premium"] and main.session_manager.get("b")["premium"]


# ── Écrire la session d'une autre personne ───────────────────────────────────────────────

def test_maj_session_garde_ce_que_la_personne_a_fait_entre_temps(base):
    main.session_manager.set("u1", {"user_id": "u1", "etape": "CV_RECU"})
    asyncio.run(main._maj_session("u1", lambda x: x.update(relance_sent="hier")))
    assert main.session_manager.get("u1") == {"user_id": "u1", "etape": "CV_RECU",
                                              "relance_sent": "hier"}


def test_maj_session_ne_fait_pas_revivre_un_compte_supprime(base):
    assert asyncio.run(main._maj_session("parti", lambda x: x.update(a=1))) is None
    assert main.session_manager.get("parti") is None


def test_un_admin_qui_valide_sa_propre_offre_ne_se_bloque_pas(base):
    """Il tient déjà son verrou : l'attendre le bloquerait. Et le débit doit aller dans la session
    en cours, sinon l'enregistrement de fin de message l'effacerait."""
    session = {"user_id": "admin", "credits": 5}

    async def _scenario():
        async with main._verrou_utilisateur("admin"):
            return await asyncio.wait_for(
                main._maj_session("admin", lambda x: x.update(credits=3), courante=session), 5)
    assert asyncio.run(_scenario()) is session
    assert session["credits"] == 3


def test_une_relance_najoute_rien_a_un_compteur_perime(base):
    """La personne est revenue pendant que la boucle passait sur les autres : son compteur de
    rappels sans réponse repart à zéro au lieu de reprendre l'ancienne valeur."""
    from datetime import datetime, timedelta, timezone
    t = datetime.now(timezone.utc)
    s = {"relance_sent": (t - timedelta(days=4)).isoformat(), "relances_sans_reponse": 2,
         "derniere_activite": (t - timedelta(minutes=1)).isoformat()}
    main._noter_relance(s, "relance_sent", "relances_sans_reponse", t)
    assert s["relances_sans_reponse"] == 1 and s["relances_revenus"] == 1


# ── Aucun chemin oublié ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("nom", ["route_incoming", "chat", "chat_cv", "set_session"])
def test_chaque_entree_prend_le_verrou(nom):
    assert "async with _verrou_utilisateur(" in inspect.getsource(getattr(main, nom))


@pytest.mark.parametrize("nom", ["relances", "rappel_testeurs", "nudge"])
def test_les_taches_de_fond_necrivent_pas_en_direct(nom):
    src = inspect.getsource(getattr(main, nom))
    assert "_maj_session(" in src and "session_manager.set(" not in src


def test_api_chat_cv_attend_son_tour(base, monkeypatch):
    """Le chemin n8n des CV avait été oublié par la première version du correctif."""
    en_cours, pic = 0, 0

    async def _cv(session, data, nom, **k):
        nonlocal en_cours, pic
        en_cours += 1
        pic = max(pic, en_cours)
        await asyncio.sleep(0.05)
        en_cours -= 1
    monkeypatch.setattr(main, "process_cv", _cv)

    async def _un():
        f = main.UploadFile(io.BytesIO(b"%PDF"), filename="cv.pdf")
        return await main.chat_cv(file=f, user_id="4242", chat_id="4242", username="x", _auth=True)

    async def _scenario():
        return await asyncio.gather(_un(), _un())
    assert asyncio.run(_scenario()) == [{"ok": True}, {"ok": True}]
    assert pic == 1
