"""Combien de réponses WhatsApp ce mois-ci (v4.80, demande du Propriétaire du 25/12/2026).

Meta en offre 1 000 par mois. Au-delà il facture, ou ne remet plus rien s'il n'y a pas de carte : le
compte doit être juste, et l'alerte arriver avant. Numéros et objectifs inventés.
"""
import asyncio
import json
import pathlib
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))

import channels
import db
import main

COTONOU = channels.COTONOU
MOIS = f"{datetime.now(COTONOU):%Y-%m}"
SERVICE = {"billable": False, "type": "free_customer_service", "category": "service", "subtype": "free_tier"}
ADMIN = "900"


@pytest.fixture
def dits(monkeypatch):
    """Un compteur vierge, et ce que l'administrateur reçoit."""
    con = sqlite3.connect(db.cache._path)
    con.execute("DELETE FROM cache WHERE k LIKE '\\_wa\\_%' ESCAPE '\\'")
    con.commit(); con.close()
    db.opp_store.reset_counters([n for n in db.opp_store.get_counters() if n.startswith("wa")])
    recus = []
    monkeypatch.setattr(main.pannes, "dire", recus.append)
    return recus


def _accuse(ident, statut="delivered", quand=None, **plus):
    return {"id": f"wamid.{ident}", "status": statut, "timestamp": str(int((quand or datetime.now(timezone.utc)).timestamp())), **plus}


def _remis():
    return channels.wa_usage()["remis"]


def test_un_message_compte_une_fois(dits):
    """Envoyé, remis, lu, et le même accusé renvoyé par Meta : une seule réponse remise."""
    for st in (_accuse("a", "sent", pricing=SERVICE), _accuse("a"), _accuse("a"), _accuse("a", "read", pricing=SERVICE)):
        channels.wa_statut(st)
    assert _remis() == 1
    channels.wa_statut(_accuse("b", "read"))        # conversation ouverte : Meta n'envoie pas « remis »
    assert _remis() == 2 and not dits


@pytest.mark.parametrize("statuts", [
    [_accuse("x", "sent")],
    [_accuse("x", "failed", errors=[{"code": 131047}])],
    [_accuse("x", pricing={**SERVICE, "category": "marketing", "type": "regular"})],
    # Venu d'une publicité : le prix n'est donné qu'à l'envoi, et le « remis » qui suit n'en dit rien.
    [_accuse("x", "sent", pricing={**SERVICE, "type": "free_entry_point"}), _accuse("x")],
    [{"status": "delivered"}], [_accuse("x") | {"timestamp": "pas une date"}]])
def test_ce_qui_ne_compte_pas(dits, statuts):
    for st in statuts:
        channels.wa_statut(st)
    assert _remis() == 0


def test_le_mois_est_celui_de_cotonou(dits):
    channels.wa_statut(_accuse("a", quand=datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)))
    c = db.opp_store.get_counters()
    assert c.get("wa:2027-01") == 1 and "wa:2026-12" not in c


def test_le_debut_du_compte_ne_bouge_plus(dits):
    debut = datetime.now(COTONOU).replace(microsecond=0)
    channels.wa_statut(_accuse("a", quand=debut)); channels.wa_statut(_accuse("b", quand=debut + timedelta(minutes=30)))
    assert channels.wa_usage()["depuis"] == debut.isoformat()


def test_on_ne_garde_pas_le_numero(dits):
    """L'identifiant d'un message WhatsApp contient, codé, le numéro de la personne."""
    channels.wa_statut(_accuse("HBgLMjI5MDAwMDAwMDE"))
    con = sqlite3.connect(db.cache._path)
    lignes = str(con.execute("SELECT * FROM cache").fetchall()) + str(con.execute("SELECT * FROM compteurs").fetchall())
    con.close()
    assert "_wa_vu:" in lignes and "HBgL" not in lignes


def test_lalerte_arrive_avant_la_fin_puis_a_la_fin(dits):
    db.opp_store.bump_counter("wa:" + MOIS, 798)
    for i in range(4):
        channels.wa_statut(_accuse(f"m{i}"))
    assert len(dits) == 1 and "800 réponses" in dits[0] and "Comptes de messagerie" in dits[0]
    db.opp_store.bump_counter("wa:" + MOIS, 197)
    for i in range(4, 8):
        channels.wa_statut(_accuse(f"m{i}"))
    assert len(dits) == 2 and "épuisé" in dits[1] and channels.wa_usage()["epuise"]


def test_si_meta_facture_le_quota_est_fini_quoi_que_dise_notre_compte(dits):
    """Le compte a commencé en cours de mois : Meta sait mieux que nous."""
    paye = {"billable": True, "type": "regular", "category": "service"}
    for ident in "ab":
        channels.wa_statut(_accuse(ident, pricing=paye))
    assert len(dits) == 1 and "épuisé" in dits[0] and _remis() == 2


def test_une_base_en_panne_ne_perd_pas_le_message(dits, monkeypatch):
    """Les accusés arrivent par la même porte que les messages."""
    recus = []

    async def _recevoir(canal, ident, *_):
        recus.append(ident)

    def _panne(*_a, **_k):
        raise sqlite3.OperationalError("disque plein")

    class _Requete:
        headers: dict = {}

        async def body(self):
            un = {"changes": [{"value": {"statuses": [_accuse("a")]}}]}
            deux = {"changes": [{"value": {"messages": [{"from": "22900000001", "id": "m1"}]}}]}
            return json.dumps({"entry": [un, deux]}).encode()
    monkeypatch.setattr(main, "_meta_signature_ok", lambda *_: True)
    monkeypatch.setattr(main, "_recevoir", _recevoir)
    monkeypatch.setattr(db.cache, "prendre", _panne)
    asyncio.run(main.wa_webhook(_Requete()))
    assert recus == ["m1"]


# ── /stats ───────────────────────────────────────────────────────────────────────────────────
def _stats(monkeypatch, *sessions):
    monkeypatch.setattr(main, "_ADMIN_IDS", {ADMIN})
    monkeypatch.setattr(main.session_manager, "list_all", lambda: list(sessions))
    monkeypatch.setattr(main.session_manager, "sources_stats", lambda: [])
    s = {"user_id": ADMIN, "chat_id": ADMIN, "historique": [], "onboarding_complete": True}
    return asyncio.run(main.process_text_message(s, "/stats"))[0]


def test_stats_dit_le_compte_et_depuis_quand(dits, monkeypatch):
    assert "commence au prochain accusé" in _stats(monkeypatch)
    channels.wa_statut(_accuse("a"))
    maintenant = datetime.now(COTONOU)
    msg = _stats(monkeypatch)
    assert "*1* sur 1000 gratuites" in msg and f"comptées depuis le {maintenant:%d/%m}" in msg and "épuisé" not in msg
    db.opp_store.reset_counters(["wa_depuis"])
    db.opp_store.poser_compteur("wa_depuis", int((maintenant - timedelta(days=40)).timestamp()))
    db.cache.set("_wa_epuise:" + MOIS, 1, ttl=60)
    msg = _stats(monkeypatch)
    assert "comptées depuis" not in msg and "quota épuisé" in msg


def _cherche(objectif, uid="1", domaine="", **plus):
    return {"user_id": uid, "chat_id": uid, "profil": {"preferences": {"objectif": objectif, "mots_cles": domaine}},
            "derniere_activite": datetime.now(timezone.utc).isoformat(), **plus}


def test_un_objectif_na_quun_nom(dits, monkeypatch):
    """Vu en production : « emploi », « Travailler » et « travailler » sur trois lignes."""
    msg = _stats(monkeypatch, _cherche("emploi"), _cherche("Travailler"), _cherche("travailler"), _cherche("Étudier"),
                 _cherche("etudier"), _cherche("Tous", domaine="entretien de très grandes installations industrielles"))
    assert "emploi 3 · étudier 2 · tous 1" in msg
    assert "telegram:6" in msg and "?" not in msg.split("Canal")[1].split("\n")[0]
    assert "entretien de très grandes… 1" in msg, "coupé entre deux mots"


@pytest.mark.parametrize("filtre,attendus", [("emploi", "12"), ("travail", "12"), ("étudier", "3"), ("bourse", "4"), ("inconnu", "")])
def test_une_diffusion_par_objectif_noublie_personne(monkeypatch, filtre, attendus):
    monkeypatch.setattr(main.session_manager, "list_all", lambda: [
        _cherche("emploi", "1"), _cherche("Travailler", "2"), _cherche("etudier", "3"), _cherche("bourse", "4"), _cherche("", "5")])
    monkeypatch.setattr(main.accord_store, "reponses", lambda: dict.fromkeys("12345", "oui"))
    assert "".join(g["user_id"] for g in main._broadcast_targets({"objectif": filtre})) == attendus


def test_les_entrees_expirees_sen_vont(dits):
    db.cache.set("_wa_essai:mort", 1, ttl=-1); db.cache.set("_wa_essai:vif", 1, ttl=60)
    db.cache.purger()
    con = sqlite3.connect(db.cache._path)
    restent = [k for (k,) in con.execute("SELECT k FROM cache WHERE k LIKE '\\_wa\\_essai%' ESCAPE '\\'")]
    con.close()
    assert restent == ["_wa_essai:vif"]
