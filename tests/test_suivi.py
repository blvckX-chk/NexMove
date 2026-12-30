"""Garder une offre, et prévenir avant sa date limite (v4.99.20).

Constaté le 30/12/2026 : « Suivre » rangeait l'offre sans sa date. Aucun rappel n'est jamais parti pour elle.
Ce qui coûte cher ici : promettre un rappel que Meta interdit d'envoyer, ou presser quelqu'un qui a déjà postulé.
"""
import asyncio
import os
import pathlib
import sys
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main
import suivi

JOUR = date(2026, 12, 30)


def _dans(n):
    return (JOUR + timedelta(days=n)).isoformat()


@pytest.fixture
def base(tmp_path, monkeypatch):
    import db
    monkeypatch.setattr(main, "opp_store", db.OppStore(str(tmp_path / "o.db")))
    monkeypatch.setattr(main, "_short", lambda u: u)
    return main.opp_store


def _s(canal="telegram", **k):
    return {"user_id": "u1", "chat_id": "1", "channel": canal, "historique": [], "profil": {}, "etape": "WELCOME", **k}


# ── Le comprendre ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("dit,vrai", [
    ("rappelle-moi", True), ("Rappelle moi", True), ("rappelle-le-moi", True), ("ok, rappelle-moi avant la date limite stp", True), ("Me rappeler avant", True),
    ("mets-moi un rappel", True), ("RAPPEL", True), ("tu peux me le rappeler ?", True), ("rappelle-moi cette offre", True),
    ("rappelle-moi ce que tu sais de moi", False), ("rappelle-moi mon mot de passe", False), ("je te rappelle demain", False), ("rappels off", False), ("oui", False), ("", False)])
def test_seule_la_demande_de_rappel_est_prise(dit, vrai):
    assert suivi.demande(dit) is vrai


@pytest.mark.parametrize("texte,fin", [("13 janvier 2027", "2027-01-13"), ("31/01/2027", "2027-01-31"), ("12 mars 2020", ""), ("en continu", ""), ("", "")])
def test_la_date_ecrite_dans_lannonce_devient_une_date(texte, fin):
    assert suivi.fin_lue(texte, JOUR) == fin


# ── Ne promettre que ce qu'on peut faire ─────────────────────────────────────────────────────

def test_telegram_promet_whatsapp_dit_sa_limite_et_donne_lagenda():
    oui = suivi.gardee("Comptable", _dans(20), JOUR, joignable=True, coupe=False, lien="https://x/l/a")
    non = suivi.gardee("Comptable", _dans(20), JOUR, joignable=False, coupe=False, lien="https://x/l/a")
    coupe = suivi.gardee("Comptable", _dans(20), JOUR, joignable=True, coupe=True, lien="https://x/l/a")
    assert "Je te le rappelle 14 jours avant, puis 7, 3, et la veille." in oui
    assert "24 heures" in non and "Je te le rappelle" not in non and "https://x/l/a" in non
    assert "/rappels on" in coupe and "Je te le rappelle" not in coupe
    assert "14 jours" not in suivi.gardee("Comptable", _dans(9), JOUR, joignable=True, coupe=False)


@pytest.mark.parametrize("n,dit", [(0, "aujourd’hui"), (1, "demain"), (-2, "passée")])
def test_trop_tard_pour_un_rappel(n, dit):
    msg = suivi.gardee("Comptable", _dans(n), JOUR, joignable=True, coupe=False)
    assert dit in msg and "Je te le rappelle" not in msg


def test_sans_date_on_ne_promet_rien():
    assert "je ne peux pas te la rappeler" in suivi.gardee("Comptable", "", JOUR, joignable=True, coupe=False)


@pytest.mark.parametrize("n,quand", [(20, 17), (4, 1), (2, 1)])
def test_lagenda_sonne_avant_la_fin_et_jamais_dans_le_passe(n, quand):
    lu = parse_qs(urlparse(suivi.agenda("Comptable & caissier", _dans(n), "https://exemple.org/a?b=c", JOUR)).query)
    assert lu["dates"][0].startswith((JOUR + timedelta(days=quand)).strftime("%Y%m%dT080000/"))
    assert "Comptable & caissier" in lu["text"][0] and lu["details"] == ["https://exemple.org/a?b=c"]


@pytest.mark.parametrize("fin", ["", None, "bientôt", _dans(0), _dans(-3)])
def test_pas_dagenda_sans_date_a_venir(fin):
    assert suivi.agenda("Comptable", fin, "", JOUR) == ""


# ── Ranger, puis rappeler ────────────────────────────────────────────────────────────────────

def test_reprendre_un_dossier_ne_perd_ni_sa_date_ni_son_lien(base):
    base.add_candidature("u1", "Comptable", "13 janvier 2027", "2027-01-13", "https://x/o/1")
    base.mark_reminder(base.a_rappeler()[0][0], 14)
    base.add_candidature("u1", "Comptable")
    assert base.a_rappeler()[0][3:] == ("2027-01-13", "14", "https://x/o/1")
    base.add_candidature("u1", "Comptable", "20 janvier 2027", "2027-01-20")
    assert base.a_rappeler()[0][3:] == ("2027-01-20", "", "https://x/o/1"), "la date a été repoussée : ses rappels repartent"


def test_un_dossier_envoye_nest_plus_rappele(base):
    base.add_candidature("u1", "Comptable", "", _dans(2), "https://x/o/1")
    (_, _, palier, texte), = main._rappels_dus(JOUR)
    assert palier == 3 and "Plus que 2 jours" in texte and "https://x/o/1" in texte and "1er janvier 2027" in texte
    base.update_statut("u1", "Comptable", "envoyee")
    assert main._rappels_dus(JOUR) == []


@pytest.mark.parametrize("n,palier", [(15, None), (14, 14), (8, 14), (7, 7), (3, 3), (1, 1), (0, 1), (-1, None)])
def test_les_paliers(n, palier):
    assert suivi.palier(_dans(n), JOUR) == palier


def test_rappelle_moi_apres_une_offre_vaut_avant_linscription_et_sur_chaque_canal(base):
    fin = (date.today() + timedelta(days=30)).isoformat()
    for canal in ("telegram", "whatsapp", "messenger"):
        s = _s(canal, user_id=canal, offre_en_vue={"titre": "Comptable", "fin": fin, "url": "https://x/o/1"})
        msg, s = asyncio.run(main.process_text_message(s, "rappelle-moi"))
        assert "est dans ton suivi" in msg and "calendar.google.com" in msg and ("24 heures" in msg) is (canal != "telegram")
    assert {(r[1], r[3]) for r in base.a_rappeler()} == {(c, fin) for c in ("telegram", "whatsapp", "messenger")}


def test_le_bouton_suivre_range_la_date(base, monkeypatch):
    recus = []

    async def _texte(s, m, **k):
        recus.append(m)
        return True
    monkeypatch.setattr(main, "deliver_text", _texte)
    monkeypatch.setattr(main.session_manager, "set", lambda *a, **k: None)
    fin = (date.today() + timedelta(days=30)).isoformat()
    s = _s(offre_en_vue={"titre": "Comptable", "fin": fin, "url": "https://x/o/1"}, last_link_cible="Une vieille offre")
    asyncio.run(main.handle_action(s, "act:lien_suivre"))
    assert "Comptable" in recus[0] and base.a_rappeler()[0][2:4] == ("Comptable", fin)


def test_la_deuxieme_offre_montree_se_garde_avec_sa_date(base):
    fin = (date.today() + timedelta(days=30)).isoformat()
    s = _s(onboarding_complete=True, etape="ACTIF")
    main._attach_feedback(s, [{"titre": "Caissier", "url": "https://x/1"}, {"titre": "Comptable", "url": "https://x/2", "deadline_iso": fin}])
    msg, s = asyncio.run(main.process_text_message(s, "la 2e m'intéresse"))
    assert "Jusqu'au" in msg and "rappelle-moi" in msg and s["_kb_options"] == [main._BOUTON_RAPPEL]
    msg, s = asyncio.run(main.process_text_message(s, "rappelle-moi"))
    assert base.a_rappeler()[0][2:4] == ("Comptable", fin)
    main._attach_feedback(s, [{"titre": "Caissier", "url": "https://x/1"}])
    msg, s = asyncio.run(main.process_text_message(s, "la 1"))
    assert "date limite" in msg and "rappelle-moi" not in msg, "sans date, on ne propose pas de la rappeler"
