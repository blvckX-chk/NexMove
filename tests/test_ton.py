"""Découragement, colère, argent déjà perdu (v4.97) : répondre d'abord à la personne."""
import asyncio
import json
import pathlib
import re

import pytest
from test_fil import _inscrit
from test_offres_du_matin import _parle

import accueil
import forme
import main
import orientation as ori
import routage as rt

ICI = pathlib.Path(__file__).resolve().parent
JEU = [json.loads(x) for x in (ICI / "jeu_ton.jsonl").read_text(encoding="utf-8").splitlines()]
DEBUTS = {"decourage": "💛", "arnaque": "🛑", "colere": "🙏"}


def _dit(session, texte):
    return _parle(session, texte)[0]


@pytest.fixture(autouse=True)
def _sans_ia(monkeypatch):
    async def _panne(*a, **k):
        raise RuntimeError("pas d'IA dans les tests")
    monkeypatch.setattr(main, "call_groq", _panne)


def _qui(uid):
    return _inscrit(uid, pays_cibles="Bénin", mots_cles="comptabilité")


@pytest.mark.parametrize("j", [j for j in JEU if j["ton"] and not j.get("pas_encore")], ids=lambda j: f"{j['lot']}-{j['dit'][:40]}")
def test_la_personne_recoit_une_reponse_a_ce_quelle_dit(j):
    assert _dit(_qui("ton1"), j["dit"]).startswith(DEBUTS[j["ton"]])


@pytest.mark.parametrize("j", [j for j in JEU if not j["ton"]], ids=lambda j: f"{j['lot']}-{j['dit'][:40]}")
def test_une_demande_reste_une_demande(j):
    assert not ori.arnaque_subie(j["dit"]) and not (rt.decourage(j["dit"]) and not accueil.lire(j["dit"]).get("domaine"))


def test_aucun_autre_jeu_nest_pris_pour_une_arnaque_subie():
    pris = []
    for f in ICI.glob("jeu_*.jsonl"):
        if f.name != "jeu_ton.jsonl":
            pris += [x for x in re.findall(r'"((?:[^"\\]|\\.)*)"', f.read_text(encoding="utf-8")) if ori.arnaque_subie(x)]
    assert pris == []


def test_largent_perdu_recoit_des_gestes_pas_une_lecon():
    msg = _dit(_qui("ton2"), "on m'a escroqué 200000 pour un contrat au Canada")
    for geste in ("Ne paie plus rien", "opérateur Mobile Money", "Garde tout", "cnin.bj/plainte", "Je ne peux pas te promettre"):
        assert geste in msg, geste
    assert "JAMAIS" not in msg                       # la règle qu'il fallait suivre avant n'aide plus


def test_le_decouragement_avec_un_metier():
    assert "repasser" in _dit(_qui("ton8"), "j'ai échoué au concours d'infirmier")       # le métier nommé n'est pas une recherche
    assert "💛" not in _dit(_qui("ton9"), "je suis découragé, je cherche en logistique")   # là, si


def test_une_demande_dargent_garde_lavertissement():
    assert _dit(_qui("ton3"), "on me demande 50000 francs pour avoir un contrat").startswith("⚠️")


def test_la_detresse_passe_avant_tout():
    assert _dit(_qui("ton4"), "on m'a arnaqué, j'ai envie de mourir") == ori.MESSAGE_DETRESSE


@pytest.mark.parametrize("dit, attendu", [
    ("j'ai raté mon bac", "examen"), ("je vais abandonner mes études", "etudes"), ("ma candidature a été refusée", "refus"),
    ("personne ne me répond", "silence"), ("j'ai abandonné mon projet", "depart"), ("je me sens nulle", "doute"), ("je suis découragée", "fatigue")])
def test_chaque_cause_a_sa_reponse(dit, attendu):
    assert rt.decourage(dit) == attendu
    toutes = {g: accueil.reponse_au_decouragement("", g) for g, _ in rt._DECOURAGEMENTS}
    assert len(set(toutes.values())) == 7


@pytest.mark.parametrize("dit", ["j'ai raté mon bac, quelles formations restent ?", "je veux arrêter mes études pour travailler", "je suis nul en maths",
                                 "tu m'as découragé", "vous m'avez découragé"])
def test_une_question_ou_un_reproche_passe_devant(dit):
    assert rt.decourage(dit) == ""


def test_un_refus_de_visa_vecu_est_reconnu_une_question_non():
    assert _dit(_qui("ton5"), "mon visa a été refusé pour la 2e fois").startswith("💛")
    assert "💛" not in _dit(_qui("ton6"), "quels sont les motifs de refus de visa")


def _conseiller(monkeypatch, dit):
    vu = []

    async def _ia(system, user, **k):
        vu.append(system)
        return {"action": "", "message": ""}
    monkeypatch.setattr(main, "call_groq", _ia)
    msg, _ = asyncio.run(main._ap_conseiller(_qui("ton7"), dit, dit.lower(), "2026-12-27", None))
    return vu[0], msg


def test_le_conseiller_est_prevenu_et_la_reponse_de_secours_aussi(monkeypatch):
    invite, msg = _conseiller(monkeypatch, "j'ai honte devant ma famille")
    assert "réponds d'abord à ça" in invite and msg.startswith("💛 *Je t'ai lu")
    invite, msg = _conseiller(monkeypatch, "parle-moi du métier de soudeur")
    assert "réponds d'abord à ça" not in invite and msg.startswith("Je suis là")
    assert not rt.pese("je suis jamais allé à l'étranger, par où commencer ?") and not rt.pese("pourquoi mon ami est refusé ?")


def test_ces_reponses_suivent_aussi_le_vous():
    for m in (ori.MESSAGE_ARNAQUE_SUBIE, main._SECOURS_QUI_PESE, *(accueil.reponse_au_decouragement("comptable", g) for g, _ in rt._DECOURAGEMENTS)):
        assert forme.vouvoyer(m) != m and not re.search(r"\b(?:tu|ton|tes|toi|t')\b", forme.vouvoyer(m)), m
