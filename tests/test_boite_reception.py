"""Un message reçu reçoit une réponse, même si le serveur s'arrête au milieu.

Mesuré le 24/12/2026 sur deux vrais workers uvicorn, vingt messages en cours : avant, un redémarrage
ou un plantage les perdait tous les vingt. Chaque déploiement étant un redémarrage, quelqu'un pouvait
écrire et n'avoir jamais de réponse.
"""
import ast
import asyncio
import multiprocessing as mp
import os
import pathlib
import sqlite3
import sys
import time

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import channels
import db
import fond
import collecte
import main
import pannes

API = pathlib.Path(main.__file__).parent


@pytest.fixture()
def base(monkeypatch, tmp_path):
    chemin = str(tmp_path / "b.db")
    monkeypatch.setattr(main, "session_manager", db.SessionManager(chemin))
    monkeypatch.setattr(main, "verrous", db.VerrouPartage(chemin))
    monkeypatch.setattr(main, "boite", db.BoiteReception(chemin))
    monkeypatch.setattr(db, "cache", db.Cache(chemin))
    monkeypatch.setattr(main, "_user_locks", {})
    monkeypatch.setattr(main, "_alert_admin", _muet)
    return chemin


async def _muet(*a, **k):
    return True


def _depose(cle="telegram:1", uid="u1", brut=None, ttl=60, porteur="mort"):
    return main.boite.deposer(cle, "telegram", uid, uid, "x", brut or {"t": cle}, porteur, ttl)


def _lignes(chemin):
    con = sqlite3.connect(chemin)
    try:
        return con.execute("SELECT * FROM recus").fetchall()
    finally:
        con.close()


# ── La boîte ─────────────────────────────────────────────────────────────────────────────

def test_une_seconde_livraison_est_reconnue(base):
    assert _depose() is True
    assert _depose() is False
    main.boite.finir("telegram:1")
    assert _depose() is False, "Telegram peut aussi relivrer après le traitement"


def test_un_message_traite_ne_laisse_ni_contenu_ni_auteur(base):
    _depose(uid="personne-42", brut={"text": "mon secret"})
    main.boite.finir("telegram:1")
    reste = str(_lignes(base))
    assert "personne-42" not in reste and "secret" not in reste and "telegram:1" in reste


def test_les_vieux_numeros_sont_purges_mais_jamais_un_message_en_attente(base, monkeypatch):
    _depose("telegram:1"); _depose("telegram:2")
    main.boite.finir("telegram:1")
    plus_tard = time.time() + 3 * 86400
    monkeypatch.setattr(db.time, "time", lambda: plus_tard)
    main.boite.purger()
    assert [ligne[0] for ligne in _lignes(base)] == ["telegram:2"]


def test_on_ne_reprend_que_ce_que_personne_ne_tient(base):
    _depose("telegram:1", ttl=60); _depose("telegram:2", ttl=-1); _depose("telegram:3", ttl=-1)
    main.boite.finir("telegram:3")
    assert [m["cle"] for m in main.boite.reprendre("vivant", 60)] == ["telegram:2"]
    assert main.boite.reprendre("un-autre", 60) == [], "déjà repris"


def _reprend(depart, file, chemin):
    b = db.BoiteReception(chemin)
    depart.wait(timeout=20)
    file.put([m["cle"] for m in b.reprendre(f"w{os.getpid()}", 60)])


def test_deux_workers_qui_demarrent_ensemble_ne_se_partagent_pas_le_lot(base):
    """Partagé, « oui » pourrait être traité avant la question à laquelle il répond."""
    attendu = [f"telegram:{i}" for i in range(30)]
    for c in attendu:
        _depose(c, ttl=-1)
    ctx = mp.get_context("fork")
    depart, file = ctx.Barrier(2), ctx.Queue()
    ps = [ctx.Process(target=_reprend, args=(depart, file, base)) for _ in range(2)]
    for p in ps:
        p.start()
    lots = sorted([file.get(timeout=60), file.get(timeout=60)], key=len)
    for p in ps:
        p.join(timeout=60)
    assert lots == [[], attendu]


# ── De la réception à la reprise ─────────────────────────────────────────────────────────

def test_un_arret_en_plein_traitement_rend_le_message_au_suivant(base, monkeypatch):
    """Le scénario du déploiement, bout à bout : reçu, coupé, repris une seule fois."""
    traites = []

    async def _lent(canal, uid, chat, nom, brut):
        await asyncio.sleep(30)
    monkeypatch.setattr(main, "_route_incoming", _lent)
    monkeypatch.setattr(main, "_ARRET_ATTENTE_S", 0.05)

    async def _premier():
        await main._recevoir("telegram", 7, "u1", "u1", "x", {"texte": "bonjour"})
        await asyncio.sleep(0.05)
        await main._arret_propre()
    asyncio.run(_premier())
    assert main.boite.en_attente() == 1
    assert main.verrous.essayer("u1", ttl=5), "le verrou de la personne est rendu à l'arrêt"
    monkeypatch.setattr(main, "verrous", db.VerrouPartage(base + "2"))

    async def _vite(canal, uid, chat, nom, brut):
        traites.append((canal, uid, brut))
    monkeypatch.setattr(main, "_route_incoming", _vite)
    monkeypatch.setattr(main, "_PORTEUR", "suivant")

    async def _suivant():
        n = await main._reprendre_messages()
        await fond.terminer(5)
        return n
    assert asyncio.run(_suivant()) == 1
    assert traites == [("telegram", "u1", {"texte": "bonjour"})]
    assert main.boite.en_attente() == 0 and asyncio.run(_suivant()) == 0


def test_une_erreur_de_traitement_nest_pas_rejouee(base, monkeypatch):
    """`route_incoming` a déjà dit à la personne que ça n'allait pas : rejouer le redirait."""
    async def _casse(*a):
        raise RuntimeError("boum")
    monkeypatch.setattr(main, "route_incoming", _casse)

    async def _scenario():
        await main._recevoir("telegram", 7, "u1", "u1", "x", {})
        await fond.terminer(5)
    asyncio.run(_scenario())
    assert main.boite.en_attente() == 0


@pytest.mark.parametrize("cas", ["fait tomber le serveur", "trop vieux"])
def test_on_demande_de_renvoyer_plutot_que_dinsister(base, monkeypatch, cas):
    dits, traites = [], []

    async def _dit(session, texte, *a, **k):
        dits.append((session["channel"], session["chat_id"], texte))

    async def _traite(*a):
        traites.append(a)
    monkeypatch.setattr(main, "deliver_text", _dit)
    monkeypatch.setattr(main, "route_incoming", _traite)
    _depose(ttl=-1)
    if cas == "trop vieux":
        con = sqlite3.connect(base)
        con.execute("UPDATE recus SET recu_a=recu_a-?", (main._REPRISE_AGE_S + 60,)); con.commit(); con.close()
    else:
        for _ in range(2):                          # deux reprises, deux plantages : on s'arrête là
            main.boite.reprendre("mort", ttl=-1)

    async def _scenario():
        await main._reprendre_messages()
        await fond.terminer(5)
    asyncio.run(_scenario())
    assert not traites and len(dits) == 1 and "renvoyer" in dits[0][2]
    assert main.boite.en_attente() == 0


def test_la_base_en_panne_nempeche_pas_de_repondre(base, monkeypatch):
    traites = []

    async def _traite(*a):
        traites.append(a)

    def _casse(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(main, "route_incoming", _traite)
    monkeypatch.setattr(main.boite, "deposer", _casse)

    async def _scenario():
        await main._recevoir("whatsapp", "wamid.1", "u1", "u1", "x", {})
        await fond.terminer(5)
    asyncio.run(_scenario())
    assert len(traites) == 1


def test_les_trois_webhooks_mettent_a_labri_avant_de_repondre(base, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(main, "META_APP_SECRET", ""); monkeypatch.setattr(main, "TELEGRAM_WEBHOOK_SECRET", "")
    async def _jamais(*a):
        await asyncio.sleep(30)
    monkeypatch.setattr(main, "route_incoming", _jamais)
    c = TestClient(main.app)            # sans `with` : ni démarrage ni arrêt, on regarde la seule réception
    envois = [
        ("telegram", {"update_id": 5, "message": {"from": {"id": 11}, "chat": {"id": 11}, "text": "a"}}),
        ("whatsapp", {"entry": [{"changes": [{"value": {"messages": [{"id": "w1", "from": "22900000000"}]}}]}]}),
        ("messenger", {"entry": [{"messaging": [{"sender": {"id": "33"}, "message": {"mid": "m1"}}]}]}),
    ]
    for canal, corps in envois:
        assert c.post(f"/webhook/{canal}", json=corps).json() == {"ok": True}
    assert sorted(ligne[0] for ligne in _lignes(base)) == ["messenger:m1", "telegram:5", "whatsapp:w1"]


# ── Tâches de fond ───────────────────────────────────────────────────────────────────────

def test_aucune_tache_de_fond_sans_reference():
    """La règle vaut pour tout le code : une tâche non retenue peut disparaître en plein travail."""
    fautes = []
    for f in API.glob("*.py"):
        if f.name == "fond.py":
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Attribute) and n.attr in ("create_task", "ensure_future"):
                fautes.append(f"{f.name}:{n.lineno}")
    assert not fautes, f"passer par fond.lancer : {fautes}"


def test_larret_attend_puis_interrompt_et_ne_compte_pas_les_veilles():
    finis = []

    async def _scenario():
        async def _court():
            await asyncio.sleep(0.05); finis.append("court")

        async def _long():
            try:
                await asyncio.sleep(30)
            finally:
                finis.append("long rendu")
        fond.lancer(_court()); fond.lancer(_long()); fond.lancer(asyncio.sleep(30), veille=True)
        await asyncio.sleep(0)
        debut = time.monotonic()
        n = await fond.terminer(0.3)
        return n, time.monotonic() - debut
    n, duree = asyncio.run(_scenario())
    assert n == 1 and finis == ["court", "long rendu"] and duree < 2


# ── L'envoi ──────────────────────────────────────────────────────────────────────────────

class _Canal:
    """Un canal qui rend les réponses prévues, l'une après l'autre."""
    def __init__(self, *reponses):
        self.reponses, self.envois = list(reponses), []

    async def post(self, url, **kw):
        self.envois.append(kw)
        r = self.reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        code, corps = r if isinstance(r, tuple) else (r, {})
        return httpx.Response(code, json=corps)
    get = post


@pytest.fixture()
def canal(monkeypatch, base):
    pauses = []

    async def _pause(s):
        pauses.append(s)

    def _pose(*reponses):
        c = _Canal(*reponses)
        c.pauses = pauses
        monkeypatch.setattr(channels, "http", lambda: c)
        monkeypatch.setattr(channels.asyncio, "sleep", _pause)
        return c
    for nom in ("TELEGRAM_TOKEN", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "MESSENGER_TOKEN"):
        monkeypatch.setattr(channels, nom, "jeton")
    monkeypatch.setattr(pannes, "_DERNIERE_VERIF", {})
    return _pose


@pytest.mark.parametrize("envoi", [channels.send_message, channels.wa_text, channels.fb_text])
def test_un_echec_passager_est_renvoye(canal, envoi):
    c = canal(httpx.ConnectError("coupure"), 503, 200)
    assert asyncio.run(envoi("1", "bonjour")) is True and len(c.envois) == 3


def test_un_delai_depasse_nest_pas_renvoye(canal):
    """Le message est peut-être arrivé : la personne le recevrait deux fois."""
    c = canal(httpx.ReadTimeout("lent"))
    assert asyncio.run(channels.wa_text("1", "bonjour")) is False and len(c.envois) == 1


def test_on_attend_le_temps_que_le_canal_demande(canal):
    c = canal((429, {"parameters": {"retry_after": 7}}), 200)
    assert asyncio.run(channels.send_message("1", "bonjour")) is True and c.pauses == [7.0]


def test_un_refus_definitif_nest_pas_repete(canal):
    c = canal(403)
    assert asyncio.run(channels.wa_text("1", "bonjour")) is False and len(c.envois) == 1


def test_un_fichier_renvoye_nest_pas_vide(canal):
    import io
    c = canal(502, 200)
    assert asyncio.run(channels._send_telegram_document("1", "cv.pdf", io.BytesIO(b"%PDF"))) is True
    assert [e["files"]["document"][1] for e in c.envois] == [b"%PDF", b"%PDF"]


def test_whatsapp_ne_dit_plus_envoye_quand_rien_nest_parti(canal):
    """`deliver_text` rendait toujours vrai : diffusions et relances comptaient des envois refusés."""
    canal(400)
    assert asyncio.run(main.deliver_text({"channel": "whatsapp", "chat_id": "1"}, "bonjour")) is False


# ── Un service refuse l'accès ────────────────────────────────────────────────────────────

@pytest.fixture()
def alertes(monkeypatch, base):
    recues = []

    async def _prevenir(texte):
        recues.append(texte)
    monkeypatch.setattr(pannes, "_PREVENIR", _prevenir)
    monkeypatch.setattr(pannes, "_DERNIERE_VERIF", {})
    monkeypatch.setattr(pannes, "_VERIF_OK_S", 0.0)
    return recues


def _suite(service, *codes):
    async def _tout():
        for c in codes:
            pannes.noter(service, c)
            await asyncio.sleep(0)
        await fond.terminer(5)
    asyncio.run(_tout())


def test_une_alerte_a_la_panne_une_au_retour(alertes):
    _suite("ReliefWeb", 403, 403, 403)
    assert len(alertes) == 1 and "ReliefWeb" in alertes[0] and pannes.en_cours() == ["ReliefWeb"]
    _suite("ReliefWeb", 200, 200)
    assert len(alertes) == 2 and "répond de nouveau" in alertes[1] and pannes.en_cours() == []
    _suite("ReliefWeb", 403)
    assert len(alertes) == 3, "une nouvelle panne se redit"


def test_une_panne_passagere_ne_reveille_personne(alertes):
    _suite("Tavily", 500, 503, 429, 404)
    assert alertes == []


@pytest.mark.parametrize("appel, service, code", [
    (lambda: main.tavily_search("bourse test alerte"), "Tavily", 432),
    (lambda: collecte.fetch_adzuna("comptable"), "Adzuna", 401),
    (lambda: collecte._reliefweb("jobs", {}), "ReliefWeb", 403),
])
def test_chaque_service_a_cle_est_surveille(alertes, monkeypatch, appel, service, code):
    c = _Canal(code)
    for module, noms in ((main, ("TAVILY_API_KEY",)),
                         (collecte, ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "RELIEFWEB_APPNAME"))):
        monkeypatch.setattr(module, "http", lambda: c)
        for nom in noms:
            monkeypatch.setattr(module, nom, "cle")

    async def _tout():
        await appel()
        await fond.terminer(5)
    asyncio.run(_tout())
    assert len(alertes) == 1 and service in alertes[0]


def test_un_jeton_meta_expire_se_voit_mais_pas_une_personne_qui_bloque(alertes, canal):
    async def _tout(*reponses):
        canal(*reponses)
        for _ in reponses:
            await channels.fb_send({})
        await fond.terminer(5)
    asyncio.run(_tout(403, (400, {"error": {"code": 100}})))
    assert alertes == []
    asyncio.run(_tout((400, {"error": {"code": 190}})))
    assert len(alertes) == 1 and "Messenger" in alertes[0]


def test_la_surveillance_annonce_les_acces_refuses(alertes, monkeypatch):
    _suite("ReliefWeb", 403)
    monkeypatch.setattr(main, "TELEGRAM_TOKEN", "")
    assert any("ReliefWeb" in p for p in asyncio.run(main._check_health())["problems"])


def test_la_sonde_couvre_les_sources_a_cle_sans_toucher_a_la_base(alertes, monkeypatch):
    """Du 20 au 24/12/2026, ReliefWeb refusait l'accès et la sonde ne le montrait pas : elle ne lisait
    que les flux du catalogue. Et si elle notait elle-même la panne, le bot ne préviendrait plus."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("sonde", API.parent / "scripts" / "sonde-sources.py")
    sonde = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sonde)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", "cle")
    monkeypatch.setattr(collecte, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(collecte, "http", lambda: _Canal(403, 403))
    monkeypatch.setattr(pannes, "noter", pannes.noter)      # remis en place après la sonde
    lignes = asyncio.run(sonde._sonde_cles())
    assert [(x["url"], x["etat"]) for x in lignes] == [("ReliefWeb (clé)", "erreur")]
    assert "403" in lignes[0]["detail"] and pannes.en_cours() == []
