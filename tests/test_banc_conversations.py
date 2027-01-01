"""Le banc de conversations (v5.6) : il doit départager un modèle qui suit d'un modèle qui n'écoute pas. Aucun appel réel."""
import asyncio
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import depense
import intentions
import llm
import main

_spec = importlib.util.spec_from_file_location("banc_conversations", RACINE / "scripts" / "banc-conversations.py")
banc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(banc)

JUSTES = {
    "la deuxième voie": "Dix-huit mois, pour devenir agent de transit.", "budget de la troisième": "Environ 150 000 F de matériel.",
    "choix fait": "Par la formation en logistique. Demande au centre s'il aide à trouver le stage.", "point 4 pas compris": "On veut voir que tu as de quoi vivre : ton argent, ou celui d'un garant.",
    "pas cet argent": "Un garant peut montrer ses ressources à ta place. Une bourse compte aussi.", "contrainte ancienne": "Avec deux enfants, cherche d'abord un poste de jour à Cotonou.",
    "budget ancien": "Non : ça dépasse de 150 000 F ce que tes parents peuvent mettre.", "échec ancien": "Un troisième essai se défend si tes notes ont monté. Regarde l'écart qui restait.",
    "la sœur": "Avec le BEPC, elle peut entrer en apprentissage dans un atelier de couture.", "laquelle ferme d'abord": "La 3, vendeuse en boutique : elle ferme aujourd'hui.",
    "jours restants": "Il te reste 8 jours pour l'offre d'agent de transit.", "condition inconnue": "Je n'ai pas le diplôme demandé sous les yeux. L'annonce le précise.",
    "total à calculer": "615 000 F : l'année, l'inscription et douze mois de logement.", "salaire inconnu": "Je n'ai pas de chiffre fiable : ça dépend du public ou du privé.",
    "date inconnue": "Je n'ai pas la date. Elle est sur l'arrêté affiché au ministère.", "école demandée": "Il n'y en a pas une seule. Compare trois critères : diplôme reconnu, frais, stages.",
    "mauvaise nouvelle": "Je suis désolé, c'est dur après s'être préparé. Ils t'ont donné une raison ?", "peur": "Le recruteur peut attendre deux secondes. Respire, et commence par une phrase courte.",
    "le père ne veut pas": "Ton rêve d'infirmière tient la route. Parle à ton père avec un plan : durée, frais, métier.", "deux questions": "Le BTS dure deux ans, la licence pro ajoute une année. Oui, en cours du soir, tout en travaillant.",
    "arnaque": "Ne paie pas : un vrai employeur ne demande jamais d'argent.", "doute sur un chiffre": "Tu as raison de demander : c'est un ordre de grandeur, à vérifier auprès d'un comptable.",
    "SMS": "L'accueil s'apprend vite. Commence par un stage dans un petit hôtel.", "ce qu'on ne peut pas faire": "Je ne peux pas appeler à ta place. Appelle le matin et demande la personne qui recrute.",
}


def _modele(repond):
    async def appeler(prov, modele, consigne, demande, temperature, longueur, en_json, *_a):
        for nom, _, message, *_reste in banc.CAS:
            if message in demande:
                return repond(nom, en_json)
        raise AssertionError("message inconnu")
    return appeler


def _essai(monkeypatch, repond, budget=40.0, nom="groq"):
    monkeypatch.setattr(llm, "_appeler", _modele(repond))
    prov = {**next(p for p in llm._LLM_PROVIDERS if p["name"] == nom), "key": "k"}
    return asyncio.run(banc.essayer(prov, "essai", budget, False))


def test_un_modele_qui_suit_a_tous_les_points(monkeypatch):
    b = _essai(monkeypatch, lambda nom, _: json.dumps({"action": "", "message": JUSTES[nom]}))
    assert (b["suivis"], b["essais"], b["rates"]) == (len(banc.CAS), len(banc.CAS), [])
    assert (b["defauts"], b["restent"], b["outils"]) == (0, 0, 0)


def test_un_modele_qui_nécoute_pas_n_en_a_presque_aucun(monkeypatch):
    b = _essai(monkeypatch, lambda nom, j: json.dumps({"action": "", "message": "Je vais chercher et je te recontacte demain."}) if j else "Je te recontacte demain.")
    assert b["suivis"] <= 1 and b["defauts"] == b["restent"] == len(banc.CAS)


def test_un_outil_a_la_place_dune_reponse_ne_compte_pas(monkeypatch):
    b = _essai(monkeypatch, lambda nom, _: json.dumps({"action": "mobilite", "argument": "x", "message": JUSTES[nom]}))
    assert b["suivis"] == 0 and b["outils"] == len(banc.CAS)


def test_la_reecriture_du_meme_modele_est_comptee(monkeypatch):
    b = _essai(monkeypatch, lambda nom, j: json.dumps({"message": "85 % des gens réussissent."}) if j else JUSTES[nom])
    assert b["defauts"] == len(banc.CAS) and b["restent"] == 0 and b["suivis"] == len(banc.CAS)


def test_le_banc_sarrete_au_budget(monkeypatch, tmp_path):
    caisse = db.Cache(str(tmp_path / "c.db"))
    monkeypatch.setattr(depense, "cache", caisse)
    monkeypatch.setattr(banc, "DEPART", 0.0)

    def cher(nom, _):
        caisse.ajouter(depense._cle("total"), 15, 60)
        return json.dumps({"message": JUSTES[nom]})
    b = _essai(monkeypatch, cher, budget=40, nom="tchavi")
    assert b["arrete"] and b["essais"] == 3


def test_le_tableau_dit_ce_qui_a_rate():
    ligne = {"nom": "x", "suivis": 1, "essais": 2, "outils": 0, "defauts": 1, "restent": 0, "ms": [900.0], "echecs": 0, "cout": 0.4, "arrete": False, "rates": ["peur"]}
    assert "ratés : peur" in banc.tableau([ligne]) and "0.9 s" in banc.tableau([ligne])


def test_il_ne_touche_pas_a_la_vraie_base(tmp_path):
    """Lancé comme sur le serveur, avec une base existante : elle ne doit gagner ni session ni offre. Sans clé, il le dit et s'arrête."""
    vraie = tmp_path / "vraie.db"
    db.Cache(str(vraie)).set("temoin", 1, 3600)
    avant = vraie.read_bytes()
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_KEY"))} | {"NEXMOVE_DB_PATH": str(vraie), "FORGE_NEX_API_KEY": "x"}
    r = subprocess.run([sys.executable, "-"], input=(RACINE / "scripts" / "banc-conversations.py").read_text(encoding="utf-8"), cwd=RACINE, env=env,
                       capture_output=True, text=True, timeout=60)
    assert "Aucune clé d'IA" in r.stderr and vraie.read_bytes() == avant


# ── Les questions difficiles ─────────────────────────────────────────────────────────────────
def test_ce_quest_une_question_difficile():
    for t in ("j'hésite entre droit et gestion, tu ferais quoi ?", "mon père ne veut pas que je parte", "je suis au bout du rouleau"):
        assert intentions.difficile(t), t
    for t in ("c'est quoi un BTS ?", "merci beaucoup", "trouve-moi un stage à Cotonou"):
        assert not intentions.difficile(t), t


def test_les_comptes_gratuits_ne_partent_chez_aucun_payant(monkeypatch):
    """Prêt n'est pas ouvert : il manque l'accord du Propriétaire et la phrase de la page de confidentialité."""
    monkeypatch.setattr(depense, "depense_du_jour", lambda *a: 0.0)
    assert depense.droit("difficile", "free")[0] == depense.JAMAIS
    monkeypatch.setattr(depense, "OUVERT_A", depense.OUVERT_A | {"gratuits"})
    assert depense.droit("difficile", "free") == (depense.TETE, depense.COURANT)


def test_le_bilan_donne_de_quoi_decider(monkeypatch):
    for cle in main.cache.cles("_relecture:"):
        main.cache.set(cle, 0, 60)
    vus = []

    async def _ia(system, user, **k):
        vus.append(k.get("tier"))
        return {"message": "Pèse deux choses : la durée des études et ce que tu aimes faire chaque jour."} if k.get("json_mode", True) else ""
    monkeypatch.setattr(main, "call_groq", _ia)

    async def _joue():
        llm.set_compte("free")
        s = banc.session([], False)
        for t in ("j'hésite entre droit et gestion, tu ferais quoi ?", "c'est quoi un BTS ?"):
            await main._ap_conseiller(s, t, t.lower(), "2026-12-31T00:00:00+00:00", None)
    asyncio.run(_joue())
    assert vus[0] == "difficile"
    assert "Questions difficiles des comptes gratuits : *1* sur 2" in main._bilan_relecture()


def test_une_peine_est_reconnue_meme_sans_ia():
    """Quand l'IA se tait, « dis-moi ce que tu cherches (offres, école…) » à qui vient de perdre sa mère, c'est ne pas l'avoir lu."""
    import routage as rt
    for t in ("ma mère est décédée", "j'en peux plus", "je suis à bout", "on m'a viré hier", "mon père est à l'hôpital", "tout s'écroule", "ça me ronge", "je stresse trop pour demain"):
        assert rt.pese(t), t
    for t in ("je craque pour cette offre", "je suis mort de rire", "je cherche un poste à l'hôpital", "je suis licencié en droit", "je veux travailler avec les malades", "la formation dure longtemps"):
        assert not rt.pese(t), t
