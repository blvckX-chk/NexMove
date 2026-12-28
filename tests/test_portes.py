"""Les portes d'entrée et de sortie (v4.95) : qui est cru, combien il envoie, où le bot va chercher une page."""
import asyncio
import hashlib
import hmac
import json
import os
import pathlib
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
from fastapi.testclient import TestClient

import channels
import db
import fond
import main
import portes

_VRAI_TRANSPORT = httpx.AsyncHTTPTransport.handle_async_request        # avant que conftest ne coupe le réseau


# ── 1. Qui est cru ───────────────────────────────────────────────────────────────────────────

@pytest.fixture
def guichet(monkeypatch):
    """L'API en production, avec ses trois canaux, et ce qu'elle a accepté."""
    recus, alertes = [], []

    async def _recoit(canal, ident, *a):
        recus.append((canal, ident))

    async def _alerte(texte):
        alertes.append(texte)
        return True
    for nom, v in (("TELEGRAM_TOKEN", "123:abc"), ("WHATSAPP_TOKEN", "w"), ("MESSENGER_TOKEN", "m"), ("META_APP_SECRET", "cle-meta"),
                   ("TELEGRAM_WEBHOOK_SECRET", ""), ("_recevoir", _recoit), ("_alert_admin", _alerte), ("_vu_signe", {})):
        monkeypatch.setattr(main, nom, v)
    for c in ("WhatsApp", "Messenger", "Telegram"):
        main.cache.rendre(f"_webhook_refuse:{c}")
    c = TestClient(main.app)
    c.recus, c.alertes = recus, alertes
    return c


_WA = {"entry": [{"changes": [{"value": {"messages": [{"id": "w1", "from": "22900000000"}]}}]}]}
_FB = {"entry": [{"messaging": [{"sender": {"id": "33"}, "message": {"mid": "m1"}}]}]}
_TG = {"update_id": 5, "message": {"from": {"id": 11}, "chat": {"id": 11}, "text": "a"}}


def _signe(corps, cle="cle-meta"):
    return {"X-Hub-Signature-256": "sha256=" + hmac.new(cle.encode(), corps, hashlib.sha256).hexdigest()}


@pytest.mark.parametrize("canal, corps, refus", [("whatsapp", _WA, 403), ("messenger", _FB, 200)])
@pytest.mark.parametrize("entete", [{}, {"X-Hub-Signature-256": "sha256=00"}, {"X-Hub-Signature-256": "sha256=é".encode("latin-1")},
                                    _signe(b"autre chose"), "mauvaise-cle"])
def test_un_faux_meta_nobtient_rien(guichet, canal, corps, refus, entete):
    """WhatsApp garde un message refusé sept jours et le renvoie. Messenger, lui, débranche le bot après une heure de refus."""
    brut = json.dumps(corps).encode()
    r = guichet.post(f"/webhook/{canal}", content=brut, headers=_signe(brut, "autre") if entete == "mauvaise-cle" else entete)
    assert r.status_code == refus and guichet.recus == []


@pytest.mark.parametrize("canal, corps", [("whatsapp", _WA), ("messenger", _FB)])
def test_le_vrai_meta_entre_et_la_porte_se_ferme_sans_cle(guichet, monkeypatch, canal, corps):
    brut = json.dumps(corps).encode()
    assert guichet.post(f"/webhook/{canal}", content=brut, headers=_signe(brut)).status_code == 200
    assert len(guichet.recus) == 1
    monkeypatch.setattr(main, "META_APP_SECRET", "")
    guichet.post(f"/webhook/{canal}", content=brut, headers=_signe(brut, ""))
    assert len(guichet.recus) == 1, "sans clé secrète, tout message se disant de Meta était cru"


def test_un_faux_telegram_ne_devient_pas_administrateur(guichet, monkeypatch):
    """Sans secret dans le `.env`, un inconnu qui envoyait l'identifiant de l'administrateur en avait les droits, diffusion comprise."""
    for entete in ({}, {"X-Telegram-Bot-Api-Secret-Token": "x"}, {"X-Telegram-Bot-Api-Secret-Token": "é".encode("latin-1")}):
        assert guichet.post("/webhook/telegram", json=_TG, headers=entete).status_code == 403
    assert guichet.recus == []
    bon = {"X-Telegram-Bot-Api-Secret-Token": main._secret_telegram()}
    assert guichet.post("/webhook/telegram", json=_TG, headers=bon).json() == {"ok": True}
    monkeypatch.setattr(main, "TELEGRAM_WEBHOOK_SECRET", "choisi")
    assert guichet.post("/webhook/telegram", json=_TG, headers=bon).status_code == 403
    assert guichet.post("/webhook/telegram", json=_TG, headers={"X-Telegram-Bot-Api-Secret-Token": "choisi"}).status_code == 200
    assert guichet.recus == [("telegram", 5)] * 2


@pytest.mark.parametrize("corps", [b"[]", b"pas du json", b"", b"null"])
def test_un_corps_bizarre_ne_fait_pas_derreur(guichet, corps):
    r = guichet.post("/webhook/telegram", content=corps, headers={"X-Telegram-Bot-Api-Secret-Token": main._secret_telegram()})
    assert r.status_code == 200 and guichet.recus == []


def test_une_seule_alerte_et_seulement_si_le_canal_est_muet(guichet):
    async def _attendre():
        await fond.terminer(2)
    brut = json.dumps(_WA).encode()
    for _ in range(3):
        guichet.post("/webhook/whatsapp", content=brut)
    asyncio.run(_attendre())
    assert len(guichet.alertes) == 1 and "S'il ne répond pas" in guichet.alertes[0]
    main.cache.rendre("_webhook_refuse:WhatsApp")
    guichet.post("/webhook/whatsapp", content=brut, headers=_signe(brut))
    guichet.post("/webhook/whatsapp", content=brut)
    asyncio.run(_attendre())
    assert len(guichet.alertes) == 1, "le canal reçoit : un inconnu qui tâtonne ne mérite pas une alerte"


def test_le_secret_se_calcule_pareil_dans_le_script_du_tunnel():
    ligne = next(x for x in (RACINE / "scripts/nexmove-tunnel.sh").read_text(encoding="utf-8").splitlines() if "openssl dgst" in x)
    lu = subprocess.run(["bash", "-c", f'TOKEN="123:abc"; {ligne.strip()}; printf %s "$SECRET"'], capture_output=True, text=True, check=True).stdout
    assert lu == portes.secret_telegram("", "123:abc") and len(lu) == 64
    assert portes.secret_telegram("choisi", "123:abc") == "choisi" and portes.secret_telegram("", "") == ""


class _Telegram:
    def __init__(self, url, **info):
        self.info, self.poses = {"url": url, **info}, []

    async def get(self, *a, **k):
        return httpx.Response(200, json={"result": self.info})

    async def post(self, adresse, json=None, **k):
        self.poses.append(json)
        return httpx.Response(200, json={"ok": True})


def test_telegram_recoit_le_secret_tout_seul(guichet, monkeypatch):
    def _faire(tg, info=None):
        monkeypatch.setattr(main, "http", lambda: tg)
        asyncio.run(main._donner_le_secret_a_telegram(info))
        return tg.poses
    monkeypatch.setattr(main, "TELEGRAM_TOKEN", f"123:{os.urandom(4).hex()}")
    assert _faire(_Telegram("https://n8n.test/webhook/abc")) == [], "l'adresse n'est pas la nôtre : on n'y touche pas"
    assert _faire(_Telegram("https://a.test/webhook/telegram")) == [
        {"url": "https://a.test/webhook/telegram", "secret_token": main._secret_telegram()}], "ni l'adresse ni les messages en attente ne changent"
    assert _faire(_Telegram("https://a.test/webhook/telegram")) == [], "déjà fait"
    refus = {"url": "https://a.test/webhook/telegram", "last_error_message": "Wrong response from the webhook: 403 Forbidden",
             "last_error_date": time.time()}
    assert len(_faire(_Telegram("x"), refus)) == 1, "refusé quand même : on le redonne"
    monkeypatch.setattr(main, "TELEGRAM_WEBHOOK_SECRET", "choisi")
    assert _faire(_Telegram("x"), refus) == [], "l'exploitant a choisi le sien"


def test_ce_nest_pas_oublie_au_demarrage_ni_ensuite(guichet, monkeypatch):
    lances, appels = [], []

    async def _note(info=None):
        appels.append(info)
    monkeypatch.setattr(main, "_donner_le_secret_a_telegram", _note)
    monkeypatch.setattr(main.fond, "lancer", lambda coro, nom, **k: (lances.append(nom), coro.close()))
    asyncio.run(main._startup_alert())
    assert "secret-telegram" in lances
    tg = _Telegram("https://a.test/webhook/telegram")
    monkeypatch.setattr(main, "http", lambda: tg)
    asyncio.run(main._soucis_du_service())
    assert appels == [tg.info], "relu toutes les dix minutes : un autre outil peut avoir reposé l'adresse sans secret"


def test_ladministrateur_sait_que_les_canaux_sont_fermes(guichet, monkeypatch):
    monkeypatch.setattr(main, "http", lambda: _Telegram("https://a.test/webhook/telegram"))
    assert "signature" not in asyncio.run(main._soucis_du_service())
    monkeypatch.setattr(main, "META_APP_SECRET", "")
    assert "META_APP_SECRET" in asyncio.run(main._soucis_du_service())["signature"]


# ── 2. Combien il envoie ─────────────────────────────────────────────────────────────────────

def test_un_inconnu_ne_remplit_pas_la_memoire(monkeypatch):
    monkeypatch.setattr(main, "FORGE_NEX_API_KEY", "une-cle-assez-longue-pour-de-vrai")
    c, gros = TestClient(main.app), b"x" * 70_000
    assert c.post("/api/chat", content=gros).status_code == 413
    assert c.post("/api/chat-cv", files={"file": ("a.pdf", gros)}).status_code == 413
    assert c.post("/api/chat", content=gros, headers={"X-Forge-Nex-Key": "é".encode("latin-1")}).status_code == 413
    assert c.post("/api/chat", content=b"{}", headers={"X-Forge-Nex-Key": "é".encode("latin-1")}).status_code == 401
    assert c.post("/api/chat", content=gros, headers={"X-Forge-Nex-Key": main.FORGE_NEX_API_KEY}).status_code == 422, "la clé ouvre"
    assert c.post("/webhook/whatsapp", content=b"x" * 4_100_000).status_code == 413


def test_une_taille_non_annoncee_sarrete_en_route(monkeypatch):
    monkeypatch.setattr(main, "FORGE_NEX_API_KEY", "une-cle-assez-longue-pour-de-vrai")
    r = TestClient(main.app).post("/api/chat", content=(b"x" * 10_000 for _ in range(200)))
    assert r.status_code in (400, 413), "FastAPI habille parfois ce refus en « corps illisible »"


def test_la_limite_vaut_pour_tous_les_workers(tmp_path):
    """Chaque worker comptait dans sa mémoire : la limite de 20 en laissait passer 40."""
    a, b = db.Limites(str(tmp_path / "l.db")), db.Limites(str(tmp_path / "l.db"))
    with ThreadPoolExecutor(8) as ex:
        passes = list(ex.map(lambda i: (a if i % 2 else b).passer("message:u1", 20, 60), range(60)))
    assert sum(passes) == 20
    assert a.passer("message:u2", 20, 60) and a.passer("message:u1", 20, 0) is False


def test_la_limite_se_rouvre_et_ne_garde_personne(tmp_path):
    lim = db.Limites(str(tmp_path / "l.db"))
    assert lim.passer("message:22900000000", 1, 0.2) and not lim.passer("message:22900000000", 1, 0.2)
    assert b"22900000000" not in (tmp_path / "l.db").read_bytes()
    time.sleep(0.25)
    assert lim.passer("message:22900000000", 1, 0.2)
    time.sleep(0.25)
    lim.purger()
    assert db.sqlite3.connect(tmp_path / "l.db").execute("SELECT COUNT(*) FROM limites").fetchone() == (0,)


def test_une_rafale_de_vocaux_sarrete_avant_le_telechargement(monkeypatch):
    dits, lus = [], []

    async def _dit(s, t, **k):
        dits.append(t)

    async def _telecharge(*a):
        lus.append(1)
        return b""
    monkeypatch.setattr(main, "deliver_text", _dit)
    monkeypatch.setattr(main, "_download_doc", _telecharge)
    monkeypatch.setattr(main, "_quota_check", lambda *a: (True, 9))
    qui = f"rafale-{os.urandom(4).hex()}"
    for i in range(26):
        asyncio.run(main._route_incoming("whatsapp", qui, qui, "", {"type": "audio", "audio": {"id": f"a{i}"}}))
    assert len(lus) == 20
    assert sum("trop vite" in d for d in dits) == 1, "répondre à chaque message d'une rafale la doublerait"


def test_lancien_chemin_est_limite_aussi(monkeypatch):
    dits, traites = [], []

    async def _dit(s, t, **k):
        dits.append(t)

    async def _traite(s, t):
        traites.append(t)
        return "ok", s
    monkeypatch.setattr(main, "deliver_text", _dit)
    monkeypatch.setattr(main, "process_text_message", _traite)
    qui = f"n8n-{os.urandom(4).hex()}"
    for _ in range(23):
        asyncio.run(main.chat(main.ChatRequest(user_id=qui, chat_id="1", username="x", text="salut"), True))
    assert len(traites) == 20


def test_un_album_de_photos_passe():
    assert main._PAR_MINUTE["fichier"] >= 30


def test_une_base_occupee_ne_fait_taire_personne(monkeypatch):
    def _casse(*a):
        raise db.sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(main.limites, "passer", _casse)
    assert asyncio.run(main._trop_vite({"user_id": "u"}, "message")) is False


def test_un_fichier_geant_nest_pas_garde_en_memoire(monkeypatch):
    lus = []

    class _Client:
        def stream(self, *a, **k):
            async def _flux():
                for _ in range(100):
                    lus.append(1)
                    yield b"x" * 1_000_000

            class _Ctx:
                async def __aenter__(self):
                    return httpx.Response(200, content=_flux())

                async def __aexit__(self, *a):
                    return None
            return _Ctx()
    monkeypatch.setattr(channels, "http", _Client)
    assert asyncio.run(channels._telecharger("https://a.test/f")) is None
    assert len(lus) < 25


# ── 3. Où il va chercher ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1", "172.17.0.1", "0.0.0.0", "100.64.0.1", "224.0.0.1", "::1",
                                "fe80::1%eth0", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "pas-une-ip", ""])
def test_les_adresses_interdites(ip):
    assert portes.adresse_interdite(ip)


@pytest.mark.parametrize("ip", ["8.8.8.8", "93.184.216.34", "2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808"])
def test_les_adresses_publiques(ip):
    assert not portes.adresse_interdite(ip)


class _Reseau:
    """Répond aux noms et aux pages, et garde tout ce qui est demandé."""
    def __init__(self, mp, noms, pages):
        self.noms, self.pages, self.questions, self.demandes = noms, pages, [], []

        def _nom(h, p):
            self.questions.append(h)
            ips = self.noms[h]
            ip = ips.pop(0) if isinstance(ips, list) and len(ips) > 1 else ips[0]
            return [(2, 1, 6, "", (x, 0)) for x in (ip if isinstance(ip, tuple) else (ip,))]

        async def _page(_, demande):
            self.demandes.append(demande)
            return self.pages[demande.headers["host"]](demande)
        mp.setattr(portes.socket, "getaddrinfo", _nom)
        mp.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _page)


def _html(texte="<title>Offre</title><p>Bonjour</p>", **h):
    return lambda d: httpx.Response(200, headers={"content-type": "text/html", **h}, content=texte.encode())


def _va(vers):
    return lambda d: httpx.Response(302, headers={"location": vers})


def test_on_se_connecte_a_ladresse_verifiee(monkeypatch):
    """Le nom répond une adresse publique, puis le serveur lui-même. Avant, il était demandé deux fois et la seconde réponse servait."""
    r = _Reseau(monkeypatch, {"piege.test": ["93.184.216.34", "127.0.0.1"]}, {"piege.test": _html()})
    lu = asyncio.run(main.fetch_url_text("https://piege.test/offre?a=1"))
    assert lu["ok"] and lu["url"] == "https://piege.test/offre?a=1" and "Bonjour" in lu["text"]
    assert r.questions == ["piege.test"], "une seule question"
    d = r.demandes[0]
    assert d.url.host == "93.184.216.34" and d.headers["host"] == "piege.test" and d.extensions["sni_hostname"] == "piege.test"


@pytest.mark.parametrize("suite", ["http://interne.test/", "http://127.0.0.1/", "http://169.254.169.254/latest", "file:///etc/passwd", "http://[::1]/",
                                   "https://public.test:22/", "https://moi:mdp@public.test/"])
def test_une_redirection_ne_mene_pas_a_linterieur(monkeypatch, suite):
    noms = {"public.test": ["93.184.216.34"], "interne.test": ["10.0.0.1"], "127.0.0.1": ["127.0.0.1"], "169.254.169.254": ["169.254.169.254"], "::1": ["::1"]}
    r = _Reseau(monkeypatch, noms, {"public.test": _va(suite)})
    lu = asyncio.run(main.fetch_url_text("https://public.test/"))
    assert not lu["ok"] and "autoris" in lu["reason"] and len(r.demandes) == 1


def test_une_seule_adresse_interne_suffit_a_refuser(monkeypatch):
    r = _Reseau(monkeypatch, {"mixte.test": [("93.184.216.34", "10.0.0.1")]}, {})
    assert not asyncio.run(main.fetch_url_text("https://mixte.test/"))["ok"] and r.demandes == []


def test_ce_que_dit_chaque_echec(monkeypatch):
    pages = {"a.test": _va("/encore"), "b.test": lambda d: httpx.Response(404), "c.test": lambda d: httpx.Response(200, headers={"content-type": "image/png"}, content=b"x"),
             "d.test": _html("x" * 5_000_000)}
    _Reseau(monkeypatch, {h: ["93.184.216.34"] for h in pages}, pages)
    dit = {h: asyncio.run(main.fetch_url_text(f"https://{h}/")) for h in pages}
    assert [dit[h].get("reason") for h in ("a.test", "b.test", "c.test")] == ["trop de redirections", "http 404", "format non lisible"]
    assert dit["d.test"]["ok"], "une page trop longue se lit jusqu'au plafond"


def test_ipv4_dabord_puis_lautre_adresse(monkeypatch):
    r = _Reseau(monkeypatch, {"a.test": [("2606:4700::1111", "93.184.216.34")]}, {})
    vus = []

    def _une_sur_deux(d):
        vus.append(d.url.host)
        if len(vus) == 1:
            raise httpx.ConnectError("fermé")
        return _html()(d)
    r.pages["a.test"] = _une_sur_deux
    assert asyncio.run(main.fetch_url_text("https://a.test/"))["ok"] and vus == ["93.184.216.34", "2606:4700::1111"]


def test_une_piece_jointe_messenger_passe_par_la_meme_porte(monkeypatch):
    r = _Reseau(monkeypatch, {"interne.test": ["10.0.0.1"], "cdn.test": ["93.184.216.34"]}, {"cdn.test": _html("photo")})
    assert asyncio.run(main._download_doc("messenger", {"url": "http://interne.test/x"})) is None and r.demandes == []
    assert asyncio.run(main._download_doc("messenger", {"url": "https://cdn.test/x"})) == b"photo"
    monkeypatch.setattr(main, "FICHIER_MAX", 3)
    assert asyncio.run(main._download_doc("messenger", {"url": "https://cdn.test/x"})) is None, "un fichier coupé n'est pas un fichier"


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl absent")
def test_le_certificat_est_controle_pour_le_nom(monkeypatch, tmp_path):
    """Se connecter à une adresse plutôt qu'à un nom ne doit pas relâcher le contrôle du certificat. Vrai serveur, vrai certificat."""
    cle, cert = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", cle, "-out", cert, "-subj", "/CN=site.test",
                    "-addext", "subjectAltName=DNS:site.test"], check=True, capture_output=True)
    ecoute, vus = socket.create_server(("127.0.0.1", 0)), []
    serveur = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    serveur.load_cert_chain(cert, cle)
    serveur.sni_callback = lambda s, nom, c: vus.append(nom)

    def _servir():
        for _ in range(2):
            c, _a = ecoute.accept()
            try:
                with serveur.wrap_socket(c, server_side=True) as t:
                    t.recv(4096)
                    t.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 7\r\n\r\n<p>oui!")
            except OSError:
                c.close()
    threading.Thread(target=_servir, daemon=True).start()
    port = ecoute.getsockname()[1]
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _VRAI_TRANSPORT)
    monkeypatch.setattr(portes, "_TLS", ssl.create_default_context(cafile=str(cert)))
    monkeypatch.setattr(portes, "_PORTS", {port})
    monkeypatch.setattr(portes, "adresse_interdite", lambda ip: False)
    monkeypatch.setattr(portes.socket, "getaddrinfo", lambda *a, _v=socket.getaddrinfo, **k: [(2, 1, 6, "", ("127.0.0.1", 0))] if a[0].endswith(".test") else _v(*a, **k))
    for v in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(v, raising=False)
    assert asyncio.run(main.fetch_url_text(f"https://site.test:{port}/"))["text"] == "oui!"
    assert asyncio.run(main.fetch_url_text(f"https://autre.test:{port}/"))["reason"] == "injoignable"
    assert vus == ["site.test", "autre.test"]


# ── 4. Le déploiement s'en aperçoit avant ────────────────────────────────────────────────────

@pytest.mark.parametrize("env, passe", [
    ("WHATSAPP_TOKEN=abc\nMETA_APP_SECRET=\n", False), ("MESSENGER_TOKEN=abc\n", False), ('WHATSAPP_TOKEN="abc"\nMETA_APP_SECRET=""\n', False),
    ("WHATSAPP_TOKEN=abc\nMETA_APP_SECRET=def\n", True), ('WHATSAPP_TOKEN=abc\nMETA_APP_SECRET="def"\n', True), ("TELEGRAM_TOKEN=abc\nWHATSAPP_TOKEN=\n", True),
    ("WHATSAPP_TOKEN=abc\nMETA_APP_SECRET= # à remplir\n", False)])
def test_deploy_refuse_avant_de_toucher_a_quoi_que_ce_soit(tmp_path, env, passe):
    (tmp_path / ".env").write_text(env)
    (tmp_path / "docker-compose.yml").write_text("services: {}\n")
    r = subprocess.run(["bash", str(RACINE / "scripts/deploy.sh")], capture_output=True, text=True,
                       env={**os.environ, "NEXMOVE_SKIP_GIT": "1", "NEXMOVE_SKIP_BUILD": "1", "NEXMOVE_DEPLOY_DIR": str(tmp_path)})
    assert (r.returncode == 0) is passe, r.stdout + r.stderr
    assert (tmp_path / "main.py").exists() is passe
    assert passe or "META_APP_SECRET" in r.stdout
