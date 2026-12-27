"""Le service se surveille (v4.82) : une tâche, une sauvegarde ou une base en défaut se savent.

L'audit du 25/12/2026 : l'autocontrôle existait et personne ne l'appelait, `/health` répondait « ok »
sans rien regarder, la sauvegarde pouvait échouer chaque nuit dans un journal que personne ne lit.
"""
import asyncio
import http.server
import importlib.util
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import db
import main
import surveillance as sv


@pytest.fixture(autouse=True)
def base(tmp_path, monkeypatch):
    """Une mémoire neuve à chaque test, partagée par `main` et `surveillance` comme en production."""
    neuve = db.Cache(str(tmp_path / "s.db"))
    monkeypatch.setattr(db, "cache", neuve)
    monkeypatch.setattr(main, "cache", neuve)
    monkeypatch.setattr(sv, "_base_en_panne", False)
    monkeypatch.setattr(sv, "disque", lambda: "")
    return neuve


def _il_y_a(heures):
    return (datetime.now(timezone.utc) - timedelta(hours=heures)).isoformat()


# ── 1. Les tâches ────────────────────────────────────────────────────────────────────────────

def _crontab():
    """{tâche: plus long silence normal, en heures}, lu dans l'en-tête de nex-cron.sh."""
    out = {}
    for ligne in (RACINE / "scripts" / "nex-cron.sh").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"#\s+\d+ (\d+)(?:-(\d+)/\d+)? \* \* (\S+)\s+\S*nex-cron\.sh ([\w-]+)", ligne):
            if m[2]:                             # plusieurs fois par jour : le plus long silence est la nuit
                out[m[4]] = 24 - int(m[2]) + int(m[1])
                continue
            jours = sorted(int(j) for j in m[3].split(",")) if m[3] != "*" else list(range(7))
            out[m[4]] = 24 * max(((b - a) % 7) or 7 for a, b in zip(jours, jours[1:] + jours[:1], strict=True))
    return out


def test_le_crontab_conseille_et_les_delais_disent_la_meme_chose():
    """Deux listes des mêmes tâches : sans ce test, l'une vieillirait et la veille crierait pour rien."""
    rythme = _crontab()
    assert set(rythme) == set(sv.TACHES)
    for nom, t in sv.TACHES.items():
        assert rythme[nom] < t.heures <= rythme[nom] + 30, (nom, rythme[nom], t.heures)


def test_chaque_tache_du_crontab_est_acceptee_par_le_script():
    sh = (RACINE / "scripts" / "nex-cron.sh").read_text(encoding="utf-8")
    acceptees = set(re.findall(r"[\w-]+", " ".join(re.findall(r"^  ([\w|-]+)\)", sh, flags=re.M))))
    assert set(sv.TACHES) <= acceptees


def test_chaque_route_planifiee_laisse_une_trace(monkeypatch):
    """Toutes, pas seulement celles auxquelles on a pensé en écrivant le suivi."""
    async def _rien(*a, **k):
        return 0

    async def _bannieres(*a, **k):
        return {"ok": True}
    for f in ("ingest_feeds", "ingest_structured"):
        monkeypatch.setattr(main, f, _rien)
    monkeypatch.setattr(main, "_banniere_rafraichir", _bannieres)
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [])
    monkeypatch.setattr(main.session_manager, "list_all", lambda: [])
    monkeypatch.setattr(main, "ADMIN_CHAT_ID", "")
    routes = {"collect": main.collect, "notify": main.notify, "relances": main.relances, "accords": main.demander_les_accords, "nudge": main.nudge,
              "rappel-testeurs": main.rappel_testeurs, "banniere": main.api_banniere_refresh,
              "rapport": main.rapport_terrain, "sauvegarde": main.sauvegarde_faite}
    assert set(routes) == set(sv.TACHES)
    for nom, f in routes.items():
        asyncio.run(f(_auth=True))
        assert sv.etat(nom), nom
    assert "Telegram non configuré" in sv.etat("rapport")["detail"], "un « ok: False » est un échec"
    assert not sv.etat("rapport").get("reussie") and sv.etat("collect")["reussie"]


def test_une_tache_qui_leve_est_un_echec_et_lerreur_remonte():
    @sv.suivie("collect")
    async def _casse():
        raise ValueError("secret-du-message")
    with pytest.raises(ValueError):
        asyncio.run(_casse())
    assert sv.etat("collect")["detail"] == "ValueError"
    assert "dernier essai a échoué (ValueError)" in sv.soucis_des_taches()["collect"]


def test_un_succes_efface_lechec():
    sv.noter("collect", False, "x"); sv.noter("collect")
    assert "collect" not in sv.soucis_des_taches()


def test_une_tache_absente_se_voit_apres_son_delai(base):
    sv.noter("notify"); sv.noter("rapport"); sv.noter("sauvegarde", copie="ok"); sv.noter("collect")
    assert sv.soucis_des_taches() == {}
    base.set("_tache:notify", {"reussie": _il_y_a(31)}, ttl=9999)
    base.set("_tache:rapport", {"reussie": _il_y_a(7 * 24 + 3)}, ttl=9999)      # hebdomadaire : normal
    assert list(sv.soucis_des_taches()) == ["notify"]
    assert "plus rien depuis" in sv.soucis_des_taches()["notify"]


def test_une_tache_jamais_vue_ne_compte_que_si_elle_est_essentielle(base):
    assert sv.soucis_des_taches() == {}, "le jour de l'installation, rien ne manque encore"
    base.set("_taches_depuis", _il_y_a(40), ttl=9999)
    assert set(sv.soucis_des_taches()) == {"collect", "notify", "sauvegarde"}
    assert "jamais vue" in sv.soucis_des_taches()["sauvegarde"]


def test_le_suivi_ne_casse_jamais_ce_quil_suit(monkeypatch):
    def _ko(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(db.cache, "set", _ko)

    @sv.suivie("collect")
    async def _bien():
        return {"ok": True, "n": 3}
    assert asyncio.run(_bien()) == {"ok": True, "n": 3}


# ── 2. La veille ─────────────────────────────────────────────────────────────────────────────

class _Veille:
    def __init__(self):
        self.soucis, self.dits, self.recoit = {}, [], True

    def passer(self, fois=1):
        async def _v():
            return dict(self.soucis)

        async def _p(texte):
            if self.recoit:
                self.dits.append(texte)
            return self.recoit
        for _ in range(fois):
            db.cache.rendre("_veille_service")
            asyncio.run(sv.passe(_v, _p))


def test_un_souci_se_confirme_puis_ne_se_dit_quune_fois():
    v = _Veille(); v.soucis = {"disque": "Disque presque plein."}
    v.passer()
    assert v.dits == [] and sv.etat_public() == "ok", "un redémarrage n'est pas une panne"
    v.passer(5)
    assert len(v.dits) == 1 and "Disque presque plein" in v.dits[0]
    assert sv.etat_public() == "degrade" and sv.en_cours() == ["Disque presque plein."]
    v.soucis = {}
    v.passer(3)
    assert len(v.dits) == 2 and "Réglé" in v.dits[1] and sv.etat_public() == "ok"


def test_un_deuxieme_souci_se_dit_meme_si_le_premier_dure():
    """L'ancien autocontrôle n'alertait qu'au passage de « bien » à « mal » : le deuxième se taisait."""
    v = _Veille(); v.soucis = {"disque": "A."}
    v.passer(2)
    v.soucis["webhook"] = "B."
    v.passer(2)
    assert len(v.dits) == 2 and "B." in v.dits[1] and "A." not in v.dits[1]


def test_un_souci_non_recu_est_redit():
    v = _Veille(); v.soucis = {"disque": "A."}; v.recoit = False
    v.passer(3)
    v.recoit = True
    v.passer()
    assert len(v.dits) == 1


def test_un_souci_qui_dure_se_redit_chaque_semaine(base):
    v = _Veille(); v.soucis = {"disque": "A."}
    v.passer(2)
    m = base.get("_soucis"); m["liste"]["disque"]["dit"] = _il_y_a(8 * 24); base.set("_soucis", m, ttl=9999)
    v.passer(3)
    assert len(v.dits) == 2


def test_un_blip_non_annonce_na_pas_de_retour():
    v = _Veille(); v.soucis = {"webhook": "A."}
    v.passer()
    v.soucis = {}
    v.passer(2)
    assert v.dits == []


def test_un_seul_worker_fait_le_passage():
    appels = []

    async def _v():
        appels.append(1)
        return {}

    async def _p(_t):
        return True
    asyncio.run(sv.passe(_v, _p)); asyncio.run(sv.passe(_v, _p))
    assert len(appels) == 1


def test_une_base_qui_ne_secrit_plus_se_dit_une_fois_et_health_le_montre(monkeypatch):
    vrai = db.cache.prendre

    def _ko(*a, **k):
        raise sqlite3.OperationalError("attempt to write a readonly database")
    v = _Veille()
    monkeypatch.setattr(db.cache, "prendre", _ko)
    v.passer(3)
    assert len(v.dits) == 1 and "ne s'écrit plus" in v.dits[0]
    r = main.Response()
    assert asyncio.run(main.health(r))["status"] == "panne" and r.status_code == 503
    monkeypatch.setattr(db.cache, "prendre", vrai)
    v.passer()
    assert "s'écrit de nouveau" in v.dits[1]
    r = main.Response()
    assert asyncio.run(main.health(r))["status"] == "ok" and r.status_code == 200


def test_health_voit_une_base_illisible(monkeypatch):
    def _ko(*a, **k):
        raise sqlite3.DatabaseError("file is not a database")
    monkeypatch.setattr(db.cache, "get", _ko)
    r = main.Response()
    assert asyncio.run(main.health(r))["status"] == "panne" and r.status_code == 503


def test_health_ne_dit_pas_ce_qui_ne_va_pas():
    v = _Veille(); v.soucis = {"sauvegarde": "Sauvegarde : jamais vue."}
    v.passer(2)
    d = asyncio.run(main.health(main.Response()))
    assert d["status"] == "degrade" and "auvegarde" not in str(d), "/health est public"


def test_une_veille_muette_est_un_souci(base):
    base.set("_soucis", {"le": _il_y_a(2), "liste": {}}, ttl=9999)
    assert sv.etat_public() == "degrade"


def test_la_veille_part_avec_le_worker(monkeypatch):
    noms = []

    def _lancer(coro, nom="", veille=False):
        coro.close(); noms.append((nom, veille))
    monkeypatch.setattr(main.fond, "lancer", _lancer)
    monkeypatch.setattr(main, "TELEGRAM_TOKEN", "")
    asyncio.run(main._startup_alert())
    assert ("service", True) in noms


# ── 3. Le webhook Telegram ───────────────────────────────────────────────────────────────────

def _telegram(monkeypatch, info=None, erreur=None):
    class _R:
        status_code = 200

        def json(self):
            return {"result": info}

    class _H:
        async def get(self, url, **k):
            if erreur:
                raise erreur(f"Client error for url '{url}'")
            return _R()
    monkeypatch.setattr(main, "http", lambda: _H())
    monkeypatch.setattr(main, "TELEGRAM_TOKEN", "123:JETON")
    return asyncio.run(main._soucis_du_service()).get("webhook", "")


def test_une_vieille_erreur_de_telegram_nest_pas_une_panne(monkeypatch):
    """Telegram garde sa dernière erreur : après chaque déploiement, l'ancien contrôle aurait crié."""
    vieux = {"url": "https://x", "last_error_message": "Bad Gateway", "pending_update_count": 0}
    assert _telegram(monkeypatch, {**vieux, "last_error_date": time.time() - 60}) == ""
    assert _telegram(monkeypatch, {**vieux, "last_error_date": time.time() - 9000, "pending_update_count": 2}) == ""


def test_des_messages_qui_narrivent_pas_se_voient(monkeypatch):
    assert "2 message(s) : Bad Gateway" in _telegram(monkeypatch, {
        "url": "https://x", "last_error_message": "Bad Gateway", "pending_update_count": 2,
        "last_error_date": time.time() - 60})
    assert "21 message(s)" in _telegram(monkeypatch, {"url": "https://x", "pending_update_count": 21})
    assert "/setwebhook" in _telegram(monkeypatch, {"url": ""})


def test_le_jeton_ne_sort_jamais_dans_lalerte(monkeypatch):
    texte = _telegram(monkeypatch, erreur=RuntimeError)
    assert "RuntimeError" in texte and "JETON" not in texte


# ── 4. La sauvegarde ─────────────────────────────────────────────────────────────────────────

@pytest.fixture
def serveur():
    """Une fausse production, et une fausse API qui note ce que backup.sh lui dit."""
    recus = []

    class _H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            recus.append((self.path, self.headers.get("X-Forge-Nex-Key")))
            self.send_response(200); self.end_headers()

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield recus, s.server_port
    s.shutdown()


def _sauver(tmp_path, port, **plus):
    prod = tmp_path / "prod"
    (prod / "data").mkdir(parents=True, exist_ok=True)
    (prod / ".env").write_text("FORGE_NEX_API_KEY=cle-de-test\n")
    con = sqlite3.connect(prod / "data" / "sessions.db")
    con.execute("CREATE TABLE IF NOT EXISTS sessions(user_id TEXT, data TEXT)"); con.commit(); con.close()
    env = {**os.environ, "NEXMOVE_DEPLOY_DIR": str(prod), "BACKUP_DIR": str(tmp_path / "coffre"), "API_PORT": str(port),
           "NEXMOVE_BACKUP_PASSPHRASE": "phrase", "NEXMOVE_BACKUP_PASS_FILE": str(tmp_path / "rien"),
           "NEXMOVE_BACKUP_REMOTE_FILE": str(tmp_path / "ailleurs"), **plus}
    env.pop("BACKUP_REMOTE", None) if "BACKUP_REMOTE" not in plus else None
    return subprocess.run(["bash", str(RACINE / "scripts" / "nex-cron.sh"), "sauvegarde"],
                          capture_output=True, text=True, env=env, timeout=120)


sans_gpg = pytest.mark.skipif(not shutil.which("gpg"), reason="gpg absent")


@sans_gpg
def test_une_sauvegarde_reussie_le_dit_au_bot(tmp_path, serveur):
    recus, port = serveur
    r = _sauver(tmp_path, port)
    assert r.returncode == 0, r.stderr
    (chemin, cle), = recus
    taille = next((tmp_path / "coffre").glob("*.gpg")).stat().st_size
    assert chemin == f"/api/sauvegarde?ok=1&octets={taille}&copie=absente&etape=verification" and cle == "cle-de-test"
    assert "ne protège PAS d'une perte du serveur" in r.stdout


def test_une_sauvegarde_refusee_le_dit_aussi(tmp_path, serveur):
    recus, port = serveur
    r = _sauver(tmp_path, port, NEXMOVE_BACKUP_PASSPHRASE="")
    assert r.returncode == 1 and recus[0][0].startswith("/api/sauvegarde?ok=0&") and "etape=phrase" in recus[0][0]


@sans_gpg
def test_une_base_illisible_est_un_echec_annonce(tmp_path, serveur):
    recus, port = serveur
    _sauver(tmp_path, port); recus.clear()
    (tmp_path / "prod" / "data" / "sessions.db").write_bytes(b"x" * 5000)
    env = {"NEXMOVE_DEPLOY_DIR": str(tmp_path / "prod"), "BACKUP_DIR": str(tmp_path / "coffre2"), "API_PORT": str(port),
           "NEXMOVE_BACKUP_PASSPHRASE": "phrase", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(RACINE / "scripts" / "backup.sh")], capture_output=True, text=True,
                       env={**os.environ, **env}, timeout=120)
    assert r.returncode != 0 and "ok=0" in recus[0][0] and "etape=base" in recus[0][0]


@sans_gpg
def test_une_api_arretee_nempeche_pas_la_sauvegarde(tmp_path):
    r = _sauver(tmp_path, 9)
    assert r.returncode == 0 and "n'a pas pu être prévenu" in r.stdout


@sans_gpg
def test_les_archives_de_plus_de_trente_jours_partent(tmp_path, serveur):
    """La page de confidentialité promet qu'une donnée supprimée ne reste pas plus de 30 jours."""
    coffre = tmp_path / "coffre"; coffre.mkdir()
    for nom, jours in (("vieille", 31), ("recente", 20)):
        f = coffre / f"nexmove-{nom}.tar.gz.gpg"; f.write_bytes(b"x")
        os.utime(f, (time.time() - jours * 86400,) * 2)
    r = _sauver(tmp_path, serveur[1])
    assert r.returncode == 0, r.stderr
    restent = {f.name for f in coffre.glob("*.gpg")}
    assert "nexmove-vieille.tar.gz.gpg" not in restent and "nexmove-recente.tar.gz.gpg" in restent and len(restent) == 2


def _faux_rclone(tmp_path, corps):
    b = tmp_path / "bin"; b.mkdir(exist_ok=True)
    (b / "rclone").write_text("#!/usr/bin/env bash\n" + corps); (b / "rclone").chmod(0o755)
    return f"{b}:{os.environ['PATH']}"


@sans_gpg
@pytest.mark.parametrize("vrai", [False, True])
def test_la_copie_hors_du_serveur_est_faite_et_verifiee(tmp_path, serveur, vrai):
    if vrai and not shutil.which("rclone"):
        pytest.skip("rclone absent")
    recus, port = serveur
    loin = tmp_path / "loin"; loin.mkdir()
    (tmp_path / "ailleurs").write_text(f"{loin}\n")
    chemin = os.environ["PATH"] if vrai else _faux_rclone(
        tmp_path, 'case "$1" in copyto) cp "$2" "$3";; lsf) stat -c%s "$4";; esac\n')
    r = _sauver(tmp_path, port, PATH=chemin)
    assert r.returncode == 0, r.stderr
    ici, = (tmp_path / "coffre").glob("*.gpg"); la_bas, = loin.glob("*.gpg")
    assert ici.read_bytes() == la_bas.read_bytes() and "copie=ok" in recus[0][0]


@sans_gpg
@pytest.mark.parametrize("corps", ["exit 1\n", 'case "$1" in copyto) ;; lsf) echo 12;; esac\n'])
def test_une_copie_ratee_ou_tronquee_se_dit(tmp_path, serveur, corps):
    """La sauvegarde locale est bonne : on le dit, et on dit que la copie manque."""
    recus, port = serveur
    r = _sauver(tmp_path, port, BACKUP_REMOTE="r2:essai", PATH=_faux_rclone(tmp_path, corps))
    assert r.returncode == 1 and "ok=1" in recus[0][0] and "copie=echec" in recus[0][0]
    asyncio.run(main.sauvegarde_faite(ok=1, octets=9, copie="echec", etape="copie", _auth=True))
    assert "copie hors du serveur a échoué" in sv.soucis_des_taches()["copie"]


def test_le_script_nefface_jamais_rien_hors_du_serveur():
    """Un serveur compromis ne doit pas pouvoir détruire ses propres sauvegardes."""
    sh = (RACINE / "scripts" / "backup.sh").read_text(encoding="utf-8")
    assert set(re.findall(r"\brclone (\w+)", sh.split("# ── Copie hors du serveur")[1])) <= {"copyto", "lsf", "absent"}


def test_stats_dit_ou_en_est_la_sauvegarde():
    assert "aucune vue" in sv.ligne_sauvegarde()
    sv.noter("sauvegarde", octets=3_200_000, copie="absente")
    assert "3.2 Mo" in sv.ligne_sauvegarde() and "reste sur le serveur" in sv.ligne_sauvegarde()
    sv.noter("sauvegarde", octets=3_200_000, copie="ok")
    assert "copiée hors du serveur" in sv.ligne_sauvegarde()


# ── 5. La vigie ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def vigie(monkeypatch):
    spec = importlib.util.spec_from_file_location("vigie", RACINE / "scripts" / "vigie.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    m.tickets, m.envois = [], []

    def _github(methode, chemin, corps=None):
        m.envois.append((methode, chemin, corps))
        if methode == "GET":
            return [t for t in m.tickets if t["state"] == "open"]
        if chemin == "issues":
            m.tickets.append({"number": len(m.tickets) + 1, "state": "open", "title": corps["title"],
                              "user": {"login": m.ROBOT}})
        if methode == "PATCH":
            m.tickets[int(chemin.split("/")[1]) - 1]["state"] = corps["state"]
        return {}
    monkeypatch.setattr(m, "_github", _github)
    return m


def test_la_vigie_lit_letat_et_pas_seulement_le_code(vigie, monkeypatch):
    rep = {vigie.API: (200, '{"status": "degrade"}'), vigie.SITE: (200, "<title>NexMove</title>")}
    monkeypatch.setattr(vigie, "_lire", rep.__getitem__)
    assert vigie.regarder() == {"API du bot": "état « degrade »"}
    rep[vigie.API] = (530, "")
    assert vigie.regarder() == {"API du bot": "HTTP 530"}
    rep[vigie.API] = (200, '{"status": "ok"}')
    assert vigie.regarder() == {}


def test_une_coupure_breve_nouvre_pas_de_ticket(vigie, monkeypatch):
    n = []

    def _lire(url):
        n.append(url)
        if url == vigie.API and n.count(url) < 3:
            raise TimeoutError
        return 200, '{"status": "ok"} NexMove' if url == vigie.SITE else '{"status": "ok"}'
    monkeypatch.setattr(vigie, "_lire", _lire)
    assert vigie.regarder() == {} and n.count(vigie.SITE) == 1


def test_un_ticket_par_panne_ferme_au_retour(vigie):
    assert vigie.signaler({"Site": "HTTP 500"}) == "ticket ouvert"
    assert vigie.signaler({"Site": "HTTP 500"}) == "déjà signalé"
    assert vigie.signaler({}) == "ticket fermé" and vigie.signaler({}) == "rien à signaler"
    assert [t["state"] for t in vigie.tickets] == ["closed"]


def test_un_faux_ticket_ne_fait_pas_taire_la_vigie(vigie):
    """Le dépôt est public : quelqu'un peut ouvrir un ticket au même titre."""
    vigie.tickets.append({"number": 1, "state": "open", "title": vigie.TITRE, "user": {"login": "passant"}})
    assert vigie.signaler({"Site": "HTTP 500"}) == "ticket ouvert"
    vigie.signaler({})
    assert vigie.tickets[0]["state"] == "open", "le ticket d'un autre n'est pas le nôtre"
