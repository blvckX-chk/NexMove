"""Ce que le bot ne comprend pas doit arriver dans /misses, sans coordonnées, lisible par sujet.

Constat du 10/12/2026. Deux jours après le lancement, `/misses jeu` répond « Aucun raté à
exporter ». Ce n'était pas une bonne nouvelle : seul le conseiller des personnes inscrites
journalisait ses ratés. Tout ce qu'écrivait quelqu'un sans profil (presque tout le monde
pendant le lancement) partait au modèle, comptait comme « compris », et ne laissait aucune
trace. Le journal était vide et le taux de compréhension gonflé.

Ce fichier vérifie trois choses : chaque réponse improvisée par le modèle laisse une trace ;
le journal ne garde ni e-mail ni numéro (il finit collé dans un dépôt public) ; les ratés se
regroupent par sujet, pour voir d'un coup d'œil ce que le routeur rate le plus.
"""
import asyncio
import json
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402
import routage as rt  # noqa: E402


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture(autouse=True)
def _modele_muet(monkeypatch):
    async def _texte(*a, **k):
        return "Dis-m'en un peu plus sur ce que tu cherches."
    monkeypatch.setattr(main, "_gen_text", _texte)
    main._ROUTE_MISSES.clear()


def _sans_profil(uid):
    return {"user_id": uid, "channel": "telegram", "chat_id": uid, "etape": "ATTENTE_CV",
            "onboarding_complete": False, "profil": {}, "historique": []}


def _journalises(fragment):
    return [r for r in main._ROUTE_MISSES if fragment in (r.get("text") or "")]


# ── 1. Une personne sans profil laisse une trace ─────────────────────────────────────────────

def test_un_message_sans_route_avant_inscription_est_journalise():
    avant = main._routage_totaux()["sans_route"]
    _run(main.process_text_message(_sans_profil("j1"), "wesh le truc là ça donne quoi deh"))
    rows = _journalises("ça donne quoi deh")
    assert len(rows) == 1, main._ROUTE_MISSES
    assert rows[0]["etape"] == "ATTENTE_CV"
    assert main._routage_totaux()["sans_route"] == avant + 1, "le taux de compréhension mentait"


def test_une_intention_reconnue_avant_inscription_n_est_pas_un_rate():
    _run(main.process_text_message(_sans_profil("j2"), "comment je fais pour campus france"))
    assert not _journalises("campus france")


@pytest.mark.parametrize("msg", ["bonjour", "merci", "ok"])
def test_un_bonjour_n_est_pas_un_rate(msg):
    _run(main.process_text_message(_sans_profil("j3"), msg))
    assert not main._ROUTE_MISSES


def test_une_phrase_repetee_n_est_journalisee_qu_une_fois():
    s = _sans_profil("j4")
    for _ in range(3):
        _, s = _run(main.process_text_message(s, "abeg on fait comment ici deh"))
    assert len(_journalises("on fait comment ici")) == 1


# ── 2. Aucune coordonnée dans le journal ─────────────────────────────────────────────────────

@pytest.mark.parametrize("brut,attendu", [
    ("appelle-moi au 01 97 12 34 56", "appelle-moi au [numéro]"),
    ("mon numéro +22997123456 stp", "mon numéro [numéro] stp"),
    ("écris à marie.dupont@exemple.org", "écris à [e-mail]"),
    ("on me demande 500 000 FCFA", "on me demande 500 000 FCFA"),   # un montant reste lisible
    ("je suis en L2", "je suis en L2"),
])
def test_masque(brut, attendu):
    assert rt.masque(brut) == attendu


def test_le_journal_ne_garde_pas_les_coordonnees():
    main._log_miss({"user_id": "j5", "channel": "whatsapp", "etape": "ACTIF"},
                   "rappelle-moi au 97 12 34 56 78 ou marie.dupont@exemple.org", "sans_route")
    txt = main._ROUTE_MISSES[-1]["text"]
    assert "97 12" not in txt and "@" not in txt, txt


# ── 3. Les ratés se lisent par sujet ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("msg,fam", [
    ("je veux un boulot qui paye", "emploi"),
    ("faut que je trouve un taf", "emploi"),
    ("comment m'inscrire à la fac", "études"),
    ("y a des financements pour le master ?", "bourse"),
    ("c'est quoi le délai pour le visa", "départ"),
    ("mon fichier est trop lourd", "documents"),
    ("ça coûte combien", "prix"),
    ("quelle filière choisir", "orientation"),
    ("wesh ça donne quoi", "autre"),
])
def test_famille(msg, fam):
    assert rt.famille(msg) == fam


def test_autre_est_toujours_en_dernier():
    comptes = rt.par_famille(["wesh", "hein", "yo", "un taf", "un boulot"])
    assert comptes[-1][0] == "autre" and comptes[0] == ("emploi", 2)


def test_misses_jeu_dit_le_contexte_et_rappelle_de_relire(monkeypatch):
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    main._log_miss({"user_id": "j6", "channel": "telegram", "etape": "ATTENTE_CV"},
                   "je veux un taf à lomé", "sans_route")
    adm = {"user_id": "adm", "channel": "telegram", "chat_id": "adm", "etape": "ACTIF",
           "onboarding_complete": True, "profil": {}, "historique": []}
    msg, _ = _run(main.process_text_message(adm, "/misses jeu"))
    assert "pas les noms" in msg
    lignes = [json.loads(l) for l in msg.split("\n") if l.startswith("{")]
    ligne = next(d for d in lignes if "taf à lomé" in d["msg"])
    assert "sans profil" in ligne["note"] and "emploi" in ligne["note"]
    assert ligne["source"] == "terrain" and ligne["attendu"] == []
