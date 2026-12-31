"""Le profil ne change jamais sans un « oui » (v4.91.2), et le bot suit ce que l'équipe vient d'écrire.

Décision du 26/12/2026 : on cherche aussi pour un proche, pour comparer, par curiosité. Chercher « comptable » une fois ne
veut pas dire en vouloir chaque matin. Les noms de personnes sont inventés.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from test_accueil_adaptatif import _sans_ia_ni_recherche  # noqa: F401  (fixture autouse)
from test_fil import _inscrit, _sans_quota  # noqa: F401  (fixture autouse)
from test_offres_du_matin import _cv, _parle

import main
import recherche as rc
import routage

QUESTION = "Réponds *oui* ou *non*"


def _qui(uid="22901970300", **plus):
    return {**_inscrit(uid), "profil": _cv(mots_cles="gestion"), **plus}


def _prefs(s):
    p = s["profil"]["preferences"]
    return p["objectif"], p["mots_cles"], p["pays_cibles"]


DEPART = ("travailler", "gestion", "Bénin")


@pytest.mark.parametrize("dit, apres", [
    ("je cherche un emploi de comptable au Bénin", ("travailler", "comptable", "Bénin")),
    ("je veux travailler dans la couture au Togo", ("travailler", "couture", "Togo")),
    ("je veux un stage en banque à Cotonou", ("stage", "banque", "Bénin")),
    ("finalement je préfère le marketing", ("travailler", "marketing", "Bénin")),
])
def test_on_cherche_on_demande_et_seul_un_oui_change(_sans_ia_ni_recherche, dit, apres):  # noqa: F811
    msg, s = _parle(_qui(), dit)
    assert len(_sans_ia_ni_recherche["recherches"]) == 1 and msg.index("résultats") < msg.index(QUESTION)
    assert _prefs(s) == DEPART
    refus, garde = _parle(s | {"historique": list(s["historique"])}, "non merci")
    assert "je ne change rien" in refus and _prefs(garde) == DEPART
    msg, s = _parle(_parle(_qui(), dit)[1], "Oui !")
    assert _prefs(s) == apres and "C'est noté" in msg and apres[1] in msg
    assert len(_sans_ia_ni_recherche["recherches"]) == 2              # le « oui » ne relance pas la recherche


@pytest.mark.parametrize("dit", [
    "je cherche un emploi", "je cherche un emploi en gestion", "je cherche un emploi de gestionnaire au Bénin",
    "je cherche un emploi de comptable pour ma soeur", "je cherche un stage en droit pour mon frère", "bonjour", "c'est quoi un CDD ?",
])
def test_rien_a_demander(dit):
    msg, s = _parle(_qui(), dit)
    assert QUESTION not in msg and _prefs(s) == DEPART


def test_un_pays_essaye_nest_pas_une_cible():
    _, s = _parle(_qui(), "je cherche un emploi en gestion au Bénin")
    msg, s = _parle(s, "et au Canada ?")
    assert "Canada" in msg and QUESTION not in msg and _prefs(s) == DEPART


def test_on_ne_propose_que_ce_qui_vient_detre_dit():
    """Le stage et le Canada viennent de la recherche d'avant, que la personne n'a pas voulu garder."""
    _, s = _parle(_qui(), "je cherche un stage de comptable au Canada")
    _, s = _parle(s, "non")
    msg, s = _parle(s, "plutôt logistique")
    assert "Je passe à\u00a0: *emploi · logistique · Bénin*" in msg


def test_un_oui_dit_plus_tard_parle_dautre_chose():
    _, s = _parle(_qui(), "je cherche un emploi de comptable au Bénin")
    main._push(s, "assistant", "Tu veux que je t'explique le visa ?")
    _, s = _parle(s, "oui")
    assert _prefs(s) == DEPART


def test_une_correction_nest_pas_un_oui(_sans_ia_ni_recherche):  # noqa: F811
    _, s = _parle(_qui(), "je cherche un emploi de comptable au Bénin")
    msg, s = _parle(s, "non, plutôt logistique")
    assert _sans_ia_ni_recherche["recherches"][-1] == "emploi logistique Bénin" and _prefs(s) == DEPART and "logistique" in msg.split("Je passe à")[1]


def test_on_ne_redemande_pas_la_meme_chose_sauf_apres_une_plainte():
    dit = "je cherche un emploi de comptable au Bénin"
    _, s = _parle(_qui(), dit)
    _, s = _parle(s, "non")
    msg, s = _parle(s, dit)
    assert QUESTION not in msg
    s["profil_demandes"] = {k: (datetime.now(timezone.utc) - timedelta(days=8)).isoformat() for k in s["profil_demandes"]}
    msg, s = _parle(s, dit)
    assert QUESTION in msg
    _, s = _parle(s, "non")
    _, s = _parle(s, "les offres ne correspondent pas")
    msg, s = _parle(s, "comptable")
    assert QUESTION in msg


def test_a_distance_est_retenu_pour_de_bon():
    """« C'est noté, à distance » s'affichait, et rien n'était écrit."""
    _, s = _parle(_qui(), "les offres ne correspondent pas")
    msg, s = _parle(s, "à distance")
    assert "à distance" in msg.split("Je passe à")[1] and not rc._is_remote_profil(s["profil"]["preferences"])
    _, s = _parle(s, "oui")
    assert rc._is_remote_profil(s["profil"]["preferences"])


def test_qui_a_coupe_les_offres_du_matin():
    msg, _ = _parle(_qui(relances_off=True, notif={"enabled": False, "freq": "quotidien"}), "je cherche un emploi de comptable au Bénin")
    assert "Ton profil cherche" in msg and "offres du matin" not in msg


@pytest.mark.parametrize("dit, sens", [
    ("oui", "oui"), ("Oui !", "oui"), ("ok merci", "oui"), ("oui vas-y", "oui"), ("d'accord", "oui"), ("👍", "oui"), ("oui change", "oui"),
    ("non", "non"), ("non merci", "non"), ("pas maintenant", "non"), ("laisse comme ça", "non"), ("ne change rien", "non"),
    ("merci", ""), ("oui mais au Togo", ""), ("non, plutôt logistique", ""), ("oui et la 2e m'intéresse", ""), ("comptable", ""), ("", ""),
])
def test_oui_ou_non(dit, sens):
    assert routage.oui_ou_non(dit) == sens


@pytest.mark.parametrize("ecrit, metier", [
    ("banque à cotonou", ["banque"]), ("banque, vente à Porto-Novo", ["banque", "vente"]), ("vente à distance", ["vente"]),
    ("aide à la personne", ["aide à la personne"]), ("commerce en Côte d'Ivoire", ["commerce"]), ("comptable", ["comptable"]),
])
def test_la_ville_nest_pas_le_metier(ecrit, metier):
    """Un profil « banque à cotonou », écrit par l'ancienne règle, ne reconnaissait plus aucun métier."""
    assert rc.metier_et_atouts({"preferences": {"mots_cles": ecrit}})[0] == metier


def test_aller_dans_un_pays_nest_pas_un_metier():
    assert main._detect_target_switch(_qui(), "je veux travailler en France") is None
    assert main._detect_target_switch(_qui(), "je cherche un emploi pour ma soeur") is None      # « ma soeur » non plus
    assert main._detect_target_switch(_qui(), "je veux bosser dans la data à Porto-Novo au Bénin")["domaine"] == "data"


# ── Ce que l'équipe écrit ────────────────────────────────────────────────────────────────────
def _lequipe_ecrit(monkeypatch, uid, texte, **plus):
    envois = []

    async def _livre(s, dit, **k):
        envois.append(dit); return True
    monkeypatch.setattr(main, "deliver_text", _livre)
    monkeypatch.setattr(main, "_is_admin", lambda s: s.get("user_id") == "9")
    ici = datetime.now(timezone.utc).isoformat()
    main.session_manager.set(uid, _qui(uid, **{"chat_id": uid, "channel": "whatsapp", "dernier_recu": ici, "historique": [], **plus}))
    dit, _ = asyncio.run(main.process_text_message({"user_id": "9", "chat_id": "9", "historique": []}, f"/repondre {uid} {texte}"))
    return dit, envois


@pytest.mark.parametrize("dit, cherche", [("comptable au Bénin", "emploi comptable Bénin"), ("Infirmier\nCotonou", "emploi infirmier Cotonou Bénin"),
                                         ("1. chauffeur 2. Togo", "emploi chauffeur Togo"), ("Merci", None)])
def test_repondre_a_lequipe(monkeypatch, _sans_ia_ni_recherche, dit, cherche):  # noqa: F811
    uid = "22901970310"
    _lequipe_ecrit(monkeypatch, uid, "Bonjour. Quel métier cherches-tu, et dans quel pays ?")
    msg, s = _parle(main.session_manager.get(uid), dit)
    assert _sans_ia_ni_recherche["recherches"] == ([cherche] if cherche else [])
    assert (QUESTION in msg) == bool(cherche) and _prefs(s) == DEPART


def test_un_message_de_lequipe_sans_question_reste_dans_le_fil(monkeypatch, _sans_ia_ni_recherche):  # noqa: F811
    uid = "22901970311"
    _lequipe_ecrit(monkeypatch, uid, "Bonjour, ton souci est réglé. Merci de l'avoir signalé.")
    s = main.session_manager.get(uid)
    assert "ton souci est réglé" in s["historique"][-1]["content"] and not s.get("recherche")


def test_le_message_garde_pose_sa_question_au_retour(monkeypatch, _sans_ia_ni_recherche):  # noqa: F811
    uid, vieux = "22901970312", (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    dit, envois = _lequipe_ecrit(monkeypatch, uid, "Quel métier cherches-tu ?", dernier_recu=vieux)
    assert "gardée" in dit and envois == [] and main.session_manager.get(uid)["historique"] == []
    asyncio.run(main._au_retour(uid, datetime.now(timezone.utc).isoformat()))
    assert "Quel métier cherches-tu" in envois[0]
    _, s = _parle(main.session_manager.get(uid), "comptable")
    assert _sans_ia_ni_recherche["recherches"] == ["emploi comptable Bénin"]
