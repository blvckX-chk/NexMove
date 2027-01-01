"""v5.4 : le conseiller voit la conversation, et une question reçoit une réponse plutôt qu'un outil.

Aucun nom de personne réelle, aucune IA : on vérifie ce que le modèle REÇOIT et ce qui part vers un outil, pas la qualité de ses textes.
"""
import asyncio
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import accords
import fil
import intentions
import main
import memoire
import routage as rt
from coordonnees import Masque

JEU = Path(__file__).parent / "jeu_questions.jsonl"
# Première lecture, avant toute correction : lot 2 à 42 sur 46, lot 3 à 26 sur 30. Sans le tri : 24 sur 46 et 16 sur 30.
PLANCHERS = {1: 1.0, 2: 1.0, 3: 0.96, 4: 1.0}

TROIS_VOIES = ("Avec un bac D et l'envie de travailler vite, trois voies tiennent la route.\n\n*1. Comptabilité et gestion*. Un BTS ou une licence pro, deux à trois ans. "
               "Les petites entreprises de Cotonou recrutent toute l'année, mais les débutants commencent souvent par un stage.\n\n*2. Logistique et transit*. Le port donne du "
               "travail. Une formation de dix-huit mois suffit pour un poste d'agent de transit.\n\n*3. Maintenance informatique*. Six à neuf mois en centre, puis de la pratique. "
               "Compte environ 150 000 F de matériel au départ.\n\nLaquelle te parle le plus ?")


@pytest.fixture
def ia(monkeypatch):
    """Garde ce qui est envoyé au modèle, et rend ce qu'on lui dit de rendre."""
    vu = {"appels": [], "rend": {"message": "Dix-huit mois."}, "recherches": []}

    async def _ia(system, user, **k):
        vu["appels"].append((system, user, k))
        return vu["rend"] if k.get("json_mode", True) else "Je reprends plus simplement."

    async def _osint(profil, cible="", *a, **k):
        vu["recherches"].append(cible)
        return {"message": f"[résultats : {cible}]", "opportunites": []}

    async def _rien(*a, **k):
        return []
    monkeypatch.setattr(main, "call_groq", _ia)
    monkeypatch.setattr(main, "run_osint", _osint)
    monkeypatch.setattr(main, "tavily_search", _rien)
    monkeypatch.setattr(main, "_veille_gate", lambda s: (True, ""))
    return vu


def _inscrite(*echanges, canal="whatsapp"):
    s = {"user_id": "22900000001", "chat_id": "1", "channel": canal, "etape": "ACTIVE", "historique": [], "cv_parsed": False, "onboarding_complete": True,
         "profil": {"identite": {"nom": "Marie Dupont"}, "preferences": {"objectif": "travailler", "pays_cibles": "Bénin", "niveau": "bac"}}}
    for qui, quoi in echanges:
        main._push(s, "user" if qui == "elle" else "assistant", quoi)
    return s


def _dit(s, t):
    return asyncio.run(main.process_text_message(s, t))


# ── 1. Le fil ────────────────────────────────────────────────────────────────────────────────
def test_la_derniere_reponse_arrive_presque_entiere(ia):
    s = _inscrite(("elle", "j'ai le bac D je veux travailler vite"), ("bot", TROIS_VOIES))
    rep, _ = _dit(s, "la deuxième, ça dure combien de temps ?")
    assert "dix-huit mois" in ia["appels"][0][0] and "150 000 F" in ia["appels"][0][0]
    assert rep == "Dix-huit mois."


def test_ce_quelle_a_dit_plus_tot_est_encore_la(ia):
    bavardage = [x for i in range(5) for x in (("elle", f"et la question {i} ?"), ("bot", "Réponse courte."))]
    s = _inscrite(("elle", "j'ai deux enfants et je ne peux pas quitter Cotonou"), ("bot", "C'est noté."), *bavardage)
    _dit(s, "du coup tu me conseilles quoi ?")
    assert "deux enfants" in ia["appels"][0][0]


def test_le_fil_tient_dans_son_budget_et_garde_ses_messages_a_elle():
    h = [{"role": "user" if i % 2 else "assistant", "content": (f"moi{i} " if i % 2 else f"bot{i} ") + "mot " * 900} for i in range(30)]
    r = fil.dialogue(h)
    assert len(r) <= fil.BUDGET + 200
    assert "moi29" in r and "bot28" in r
    dites = [int(x) for x in re.findall(r"moi(\d+)", r)]
    assert dites == list(range(dites[0], 30, 2)), "un de ses messages manque au milieu"


def test_le_temps_passe_est_dit():
    h = [{"role": "user", "content": "j'ai un entretien demain", "ts": "2026-12-20T10:00:00+00:00"},
         {"role": "assistant", "content": "Bon courage !", "ts": "2026-12-20T10:00:05+00:00"}]
    assert fil.dialogue(h, maintenant="2026-12-23T08:00:00+00:00").endswith("Bon courage !\n(3 jours plus tard)")
    assert "plus tard" not in fil.dialogue(h, maintenant="2026-12-20T18:00:00+00:00")


def test_ni_nom_ni_coordonnees_mais_la_reponse_les_retrouve(ia):
    s = _inscrite(("elle", "où j'envoie ma candidature ?"), ("bot", "Marie Dupont, écris à rh@exemple.org ou au +229 01 97 00 00 00 avant le 12/01/2027. Compte 150 000 F."))
    ia["rend"] = {"message": "Écris à contact1@exemple.invalid, avec ton CV."}
    rep, _ = _dit(s, "redis-moi l'adresse stp ?")
    recu = ia["appels"][0][0]
    for secret in ("Dupont", "rh@exemple.org", "97 00 00 00"):
        assert secret not in recu
    assert "12/01/2027" in recu and "150 000 F" in recu
    assert "rh@exemple.org" in rep


def test_un_nom_qui_est_aussi_un_mot_reste_un_mot():
    h = [{"role": "assistant", "content": "Bon courage Pierre Bon, c'est un bon début, pose la première pierre."}]
    assert "un bon début, pose la première pierre" in fil.dialogue(h, "Pierre Bon")


def test_les_commandes_partent_avec_leur_reponse():
    h = [{"role": "user", "content": "/banniere Canada"}, {"role": "assistant", "content": "C'est fait."}, {"role": "user", "content": "je cherche un stage"}]
    assert fil.dialogue(h, sans_commandes=True) == "Utilisateur: je cherche un stage"


def test_le_masque_ne_prend_pas_une_somme_pour_un_numero():
    m = Masque()
    dit = "entre 80 000 et 120 000 F par mois, 1 250 000 FCFA la première année"
    assert m.cacher(dit) == dit


# ── 2. Les offres montrées ───────────────────────────────────────────────────────────────────
def test_les_offres_montrees_portent_leur_numero_et_leurs_jours(ia):
    s = _inscrite(("elle", "je cherche du travail"), ("bot", "Voici trois offres."))
    dans = lambda j: (datetime.now(timezone.utc).date() + timedelta(days=j)).isoformat()
    main._attach_feedback(s, [{"titre": "Assistant comptable", "organisation": "Cabinet Alizé", "url": "https://a.test/1", "deadline_iso": dans(20)},
                              {"titre": "Agent de transit", "organisation": "Transit Baobab", "url": "https://a.test/2", "deadline_iso": dans(8)}])
    _dit(s, "laquelle ferme en premier ?")
    recu = ia["appels"][0][0]
    assert re.search(r"2\. Agent de transit · Transit Baobab · ferme le .+ \(dans 8 jours\)", recu)
    s["offres_le"] = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()
    _dit(s, "laquelle ferme en premier ?")
    assert "OFFRES DÉJÀ MONTRÉES (" not in ia["appels"][-1][0]


def test_une_offre_fermee_est_dite_fermee():
    lignes = fil.offres_montrees([{"nom": "A", "fin": "2026-12-30"}, {"nom": "B", "fin": ""}, {"nom": "C", "fin": "2026-12-31"}, {"nom": "D", "fin": "2027-01-01"}], date(2026, 12, 31))
    assert lignes == ["1. A · FERMÉE depuis le 30 décembre 2026", "2. B · date limite inconnue",
                      "3. C · ferme le 31 décembre 2026 (aujourd’hui)", "4. D · ferme le 1er janvier 2027 (demain)"]


# ── 3. Une question, ou une commande ? ───────────────────────────────────────────────────────
def _part_vers_un_outil(t: str) -> bool:
    cmd = intentions._free_text_to_command(t.lower(), t)
    return bool(cmd) and not cmd.startswith("/orientation")      # l'orientation EST une réponse : c'est le même conseiller


def test_score_question_ou_commande():
    lots: dict = {}
    for d in map(json.loads, JEU.read_text(encoding="utf-8").splitlines()):
        if "dit" in d:
            lots.setdefault(d["lot"], []).append((_part_vers_un_outil(d["dit"]) == (d["veut"] == "outil"), d))
    assert set(lots) == set(PLANCHERS)
    for lot, vus in lots.items():
        rates = [d["dit"] for ok, d in vus if not ok]
        assert 1 - len(rates) / len(vus) >= PLANCHERS[lot], (lot, rates)


@pytest.mark.parametrize("t", ["une bourse ça se rembourse ?", "mon mari ne veut pas que je parte en stage loin",
                               "est-ce que je peux postuler même si je n'ai pas toute l'expérience demandée ?"])
@pytest.mark.parametrize("canal", ["whatsapp", "telegram", "messenger"])
def test_une_question_recoit_une_reponse_sur_tous_les_canaux(ia, t, canal):
    ia["rend"] = {"message": "Non, une bourse ne se rembourse pas."}
    rep, s = _dit(_inscrite(canal=canal), t)
    assert rep.startswith("Non, une bourse") and not ia["recherches"]
    assert "POSE UNE QUESTION OU RACONTE" in ia["appels"][0][0]
    assert "Je change ton profil" not in rep


def test_le_modele_peut_toujours_ouvrir_un_outil(ia):
    ia["rend"] = {"action": "mobilite", "argument": "stage banque Cotonou"}
    _dit(_inscrite(), "est-ce que les banques prennent des stagiaires en stage ici ?")
    assert ia["recherches"] == ["stage banque Cotonou"]


def test_une_vraie_demande_ne_passe_pas_par_le_modele(ia):
    _dit(_inscrite(), "trouve moi un stage en banque à Cotonou")
    assert ia["recherches"]


def test_sans_ia_une_question_ne_recoit_pas_une_liste(ia):
    ia["rend"] = {}
    rep, _ = _dit(_inscrite(), "une bourse ça se rembourse ?")
    assert rep == main._SECOURS_QUESTION and not ia["recherches"]


# ── 4. Sa vie n'est pas une panne du bot ─────────────────────────────────────────────────────
def test_je_comprends_pas_recoit_une_autre_explication(ia):
    s = _inscrite(("elle", "comment travailler vite ?"), ("bot", TROIS_VOIES))
    rep, _ = _dit(s, "je comprends pas")
    assert rep == "Je reprends plus simplement." and "dix-huit mois" in ia["appels"][0][1]
    assert _dit(_inscrite(("bot", "D'accord.")), "je comprends pas")[0].startswith("🙏 *Je me suis mal exprimé.*")


def test_une_partie_nommee_part_au_conseiller(ia):
    s = _inscrite(("elle", "comment travailler vite ?"), ("bot", TROIS_VOIES))
    assert _dit(s, "je comprends pas le point 3")[0] == "Dix-huit mois."
    assert rt.retour_dit("je ne comprends pas ta réponse") == "négatif"


def test_mon_cv_nest_ni_mes_donnees_ni_ma_memoire():
    assert not accords.demande("j'ai menti sur mon CV, je fais quoi maintenant ?")
    assert accords.demande("vous faites quoi de mon CV ?") == "page"
    assert memoire.demande("je peux enlever mon adresse de mon cv ?") is None
    assert memoire.demande("oublie mon adresse").genre == "oublier"


# ── 5. Une formation, dans quel domaine ? ────────────────────────────────────────────────────
def test_sans_domaine_on_demande_au_lieu_de_supposer_linformatique(ia):
    rep, s = _dit(_inscrite(), "/formations")
    assert "dans quel domaine" in rep and "nformatique" not in rep
    ia["rend"] = {"formations": []}
    rep, s = _dit(s, "couture")
    assert "couture" in rep.lower() and not s.get("awaiting_domain") and not ia["recherches"]
