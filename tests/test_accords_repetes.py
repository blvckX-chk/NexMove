"""v4.99.1 : l'accord aux actualités, demandé le lendemain de l'accueil et reposé, sur tous les canaux. Et la parité des canaux.

Personnes et numéros inventés.
"""
import ast
import asyncio
import pathlib
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from test_fil import _inscrit

import accords
import db
import main

RACINE = pathlib.Path(__file__).resolve().parent.parent
CANAUX = ("whatsapp", "telegram", "messenger")
UID = "22900000043"
MIDI = datetime.now(timezone.utc).replace(hour=13, minute=25, second=0, microsecond=0)


def _il_y_a(now=MIDI, **k):
    return (now - timedelta(**k)).isoformat()


@pytest.fixture
def envois(monkeypatch):
    """Tout ce qui part avec des boutons, quel que soit le canal."""
    partis = []

    def _envoi(canal):
        async def _f(to, texte, boutons=None, *a, **k):
            partis.append((canal, texte, boutons))
            return True
        return _f
    for nom, canal in (("wa_menu", "whatsapp"), ("fb_menu", "messenger"), ("send_message", "telegram")):
        monkeypatch.setattr(main, nom, _envoi(canal))
    db.delete_user_data(UID)
    yield partis
    db.delete_user_data(UID)


def _session(canal="whatsapp", **plus):
    s = {**_inscrit(UID), "channel": canal, "chat_id": UID, "servie_le": _il_y_a(hours=23), "dernier_recu": _il_y_a(hours=22), "derniere_activite": _il_y_a(hours=22), **plus}
    main.session_manager.set(UID, s)
    return s


def _peut(canal="whatsapp", now=MIDI, **plus):
    return main._peut_ecrire_pour_les_actualites(_session(canal, **plus), now)


# ── 1. Le calendrier ─────────────────────────────────────────────────────────────────────────
def test_le_lendemain_puis_de_moins_en_moins_souvent():
    debut = datetime(2027, 1, 1, tzinfo=timezone.utc)
    jours, demandee = [], None
    for fois in range(6):
        demandee = accords.prochaine(debut, demandee, fois, None)
        jours.append((demandee - debut).days)
    assert jours == [1, 3, 7, 14, 44, 74]


def test_un_oui_clot_et_un_non_attend_six_mois():
    debut = datetime(2027, 1, 1, tzinfo=timezone.utc)
    non = {"choix": "non", "le": "2027-02-01T00:00:00+00:00"}
    assert accords.prochaine(debut, debut, 1, {**non, "choix": "oui"}) is None
    assert accords.prochaine(debut, debut, 1, non) == datetime(2027, 8, 3, tzinfo=timezone.utc)
    redemandee = datetime(2027, 8, 10, tzinfo=timezone.utc)              # restée sans réponse : encore six mois, pas deux jours
    assert (accords.prochaine(debut, redemandee, 2, non) - redemandee).days == 183


def test_chaque_forme_est_differente_et_dit_tout():
    textes = [accords.forme(n, None) for n in range(5)]
    assert len(set(textes)) == 5 and accords.forme(5, None) == textes[0]
    for t in (*textes, accords.APRES_REFUS):
        bas = t.lower()
        assert all(m in bas for m in ("nouveautés", "atelier", "promotion", "offre", "recruteur"))
        assert "18 ans" in t and accords.DETAILS in t and "rien ne change" in bas and "/confidentialite" in t
        assert len(t) <= 1024 and "?" in t                               # le corps d'un message WhatsApp à boutons
    assert accords.forme(3, {"choix": "non"}) == accords.APRES_REFUS


# ── 2. Écrire les premiers ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("canal", CANAUX)
def test_la_question_part_sur_chaque_canal_et_se_note(envois, monkeypatch, canal):
    maintenant = datetime.now(timezone.utc)
    _session(canal, servie_le=_il_y_a(maintenant, hours=30), dernier_recu=_il_y_a(maintenant, hours=22), derniere_activite=_il_y_a(maintenant, hours=22))
    monkeypatch.setattr(main.session_manager, "list_all", lambda: [main.session_manager.get(UID)])
    assert asyncio.run(main.demander_les_accords(_auth=True))["questions_posees"] == 1
    assert [e[0] for e in envois] == [canal] and envois[0][1].startswith("📬")
    s = main.session_manager.get(UID)
    assert s["actus_fois"] == 1 and s["actualites_demande"] and main._derniere_reponse(s) == accords.FIL
    assert asyncio.run(main.demander_les_accords(_auth=True))["questions_posees"] == 0       # pas deux fois
    assert main._accord_actualites(s, "oui") == "oui"
    main._repondre_actualites(s, "oui", "écrit")
    assert main.accord_store.dernier(UID)["choix"] == "oui" and main._actualites_dues(s) is None


@pytest.mark.parametrize("canal", ("whatsapp", "messenger"))
@pytest.mark.parametrize("recu, heure, part", [(22, 13, True), (20, 13, True), (19, 13, False), (10, 13, False), (11, 19, True), (10, 19, False), (11, 17, True), (12, 16, False), (23, 13, False), (25, 13, False)])
def test_sur_meta_juste_avant_la_fermeture(monkeypatch, canal, recu, heure, part):
    """Dernier passage avant vingt-quatre heures : ni trop tôt, ni après, quand Meta ne remet plus rien."""
    now = MIDI.replace(hour=heure)
    monkeypatch.setattr(main, "_fenetre_ouverte", lambda s: True)
    vu = _il_y_a(now, hours=recu)
    assert _peut(canal, now, dernier_recu=vu, servie_le=_il_y_a(now, hours=max(recu, 11))) is part


def test_la_vraie_fenetre_ferme(envois):
    maintenant = datetime.now(timezone.utc)
    assert not main._peut_ecrire_pour_les_actualites(_session(dernier_recu=_il_y_a(maintenant, hours=25), servie_le=_il_y_a(maintenant, days=3)), maintenant)


def test_sur_telegram_vingt_quatre_heures_apres(envois):
    assert _peut("telegram", servie_le=_il_y_a(hours=25))
    assert not _peut("telegram", servie_le=_il_y_a(hours=23))
    assert not _peut("telegram", servie_le=_il_y_a(hours=25), dernier_recu=_il_y_a(minutes=5))      # en pleine conversation


@pytest.mark.parametrize("pourquoi, plus", [
    ("elle a dit /stop", {"relances_off": True}), ("elle est élève", {"accueil": {"dits": {"niveau": "lycée"}}}),
    ("elle n'a rien reçu d'utile", {"onboarding_complete": False}), ("elle répond à un questionnaire", {"orient_test": {"qi": 1}}),
    ("elle allait mal", {"historique": [{"role": "user", "content": "je suis découragée, rien ne marche"}, {"role": "assistant", "content": "Je suis là."}]}),
    ("des messages l'attendent", {"a_remettre": [{"texte": "x", "fin": "", "offre": False}]}),
    ("l'envoi vient d'échouer", {"_actus_essai": _il_y_a(hours=3)}), ("quatre questions sans un mot", {"actus_fois": 4, "actualites_demande": _il_y_a(hours=1)}),
    ("compte effacé", {"_efface": True}), ("dates illisibles", {"servie_le": "hier", "created_at": ""})])
@pytest.mark.parametrize("canal", CANAUX)
def test_on_necrit_pas(envois, monkeypatch, canal, pourquoi, plus):
    monkeypatch.setattr(main, "_fenetre_ouverte", lambda s: True)
    assert _peut(canal, servie_le=_il_y_a(days=2)), "le même cas, sans l'empêchement"
    assert not _peut(canal, **{"servie_le": _il_y_a(days=2), **plus}), pourquoi


def test_quatre_silences_puis_on_attend_son_retour(envois):
    vieux = {"servie_le": _il_y_a(days=90), "actus_fois": 4, "actualites_demande": _il_y_a(days=40)}
    assert not _peut("telegram", **vieux, dernier_recu=_il_y_a(days=60))
    assert _peut("telegram", **vieux, dernier_recu=_il_y_a(days=2))


def test_un_silence_ou_deux_narretent_rien(envois):
    assert _peut("telegram", servie_le=_il_y_a(days=9), actus_fois=2, actualites_demande=_il_y_a(days=5), dernier_recu=_il_y_a(days=8))


@pytest.mark.parametrize("canal", ("whatsapp", "messenger"))
def test_sur_meta_non_plus_on_ne_devance_pas_de_plusieurs_jours(envois, monkeypatch, canal):
    monkeypatch.setattr(main, "_fenetre_ouverte", lambda s: True)
    assert not _peut(canal, servie_le=_il_y_a(days=9), actus_fois=3, actualites_demande=_il_y_a(days=1))
    assert _peut(canal, servie_le=_il_y_a(days=9), actus_fois=3, actualites_demande=_il_y_a(days=7))
    monkeypatch.setattr(main, "_fenetre_ouverte", lambda s: False)              # ouverte à l'heure, mais l'envoi est coupé chez Meta
    assert not _peut(canal, servie_le=_il_y_a(days=9), actus_fois=3, actualites_demande=_il_y_a(days=7))


def test_un_envoi_rate_ne_compte_pas(envois, monkeypatch):
    async def _rate(*a, **k):
        return False
    monkeypatch.setattr(main, "deliver_menu", _rate)
    assert asyncio.run(main._demander_actualites(_session())) is False
    s = main.session_manager.get(UID)
    assert s["_actus_essai"] and not s.get("actus_fois") and not s.get("actualites_demande")


# ── 3. Répondre ──────────────────────────────────────────────────────────────────────────────
def test_la_preuve_dit_quelle_forme_elle_a_lue(envois):
    _session(actus_fois=2)
    asyncio.run(main._demander_actualites(main.session_manager.get(UID)))
    assert "🙋" in envois[-1][1]
    main._repondre_actualites(main.session_manager.get(UID), "non", "bouton")
    assert any("forme 3" in str(ligne) for ligne in sqlite3.connect(db.DB_PATH).execute("SELECT texte FROM accords WHERE user_id=?", (UID,)))
    assert "six mois" in accords.NON


def test_un_vieux_refus_ne_bloque_pas_la_nouvelle_reponse(envois):
    s = _session(actualites_demande=_il_y_a(days=1))
    main.accord_store.noter(UID, "non", accords.TEXTE, "whatsapp", "écrit")
    con = sqlite3.connect(db.DB_PATH)
    con.execute("UPDATE accords SET le=? WHERE user_id=?", (_il_y_a(days=200), UID))
    con.commit(); con.close()
    main._push(s, "assistant", accords.FIL)
    main._push(s, "assistant", "Voilà tes offres.")
    assert main._accord_actualites(s, "j'accepte") == "oui"
    asyncio.run(main._demander_actualites(s))
    assert envois[-1][1].startswith("🔁")


# ── 4. Parité des canaux ─────────────────────────────────────────────────────────────────────
# Demande du Propriétaire (27/12/2026) : WhatsApp d'abord, et tous les canaux au même niveau. Une fonction qui nomme un canal doit dire pourquoi.
_NOMMENT_UN_CANAL = {
    # Les portes : elles donnent à chaque canal la forme que son API demande. Tout le reste passe par elles.
    "deliver_text": "porte", "deliver_menu": "porte", "deliver_file": "porte", "_send_typing": "porte", "deliver_feedback": "porte",
    "_extract_incoming": "porte d'entrée", "_route_incoming": "porte d'entrée", "_download_doc": "porte d'entrée",
    # Ce qui vient de Meta, pas de nous.
    "_fenetre_ouverte": "vingt-quatre heures pour écrire", "_toujours_joignable": "Telegram n'a pas cette limite", "_pourquoi_hors_fenetre": "explique cette fenêtre", "_peut_ecrire_pour_les_actualites": "passe avant qu'elle ferme",
    "_relancer": "le message approuvé que Meta exige après vingt-quatre heures : les autres canaux n'en ont pas",
    "relances": "part après trois jours de silence : Meta refuse sans modèle payant", "rappel_testeurs": "part après quatre jours de silence : même raison",
    "_is_admin": "sans la clé de Meta, un message WhatsApp n'est pas signé : pas d'administrateur", "_refus_admin": "explique ce refus",
    # Ce qu'un canal sait et pas un autre.
    "_a_copier": "Telegram copie un bloc d'un appui, WhatsApp transfère le message",
    "_offer_link": "WhatsApp ne sait pas mettre un lien sous un mot", "_fiche_personne": "dit quel compte est gardé",
    "_son_prenom": "ailleurs que sur Telegram, le compte est un numéro que Telegram ne doit pas recevoir", "_ai_accord_oubli": "sur WhatsApp, le numéro est le compte", "_outil_document": "WhatsApp et Messenger montrent mieux des photos que plusieurs fichiers",
}


def test_une_fonction_qui_nomme_un_canal_dit_pourquoi():
    """Un canal nommé au milieu du code, c'est une fonction qui manque aux autres, ou à celui qu'on ajoutera demain."""
    arbre = ast.parse((RACINE / "api" / "main.py").read_text(encoding="utf-8"))
    trouvees = {f.name for f in ast.walk(arbre) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                for c in ast.walk(f) if isinstance(c, ast.Compare)
                for x in c.comparators for y in ast.walk(x) if isinstance(y, ast.Constant) and y.value in CANAUX}
    assert trouvees == set(_NOMMENT_UN_CANAL), trouvees ^ set(_NOMMENT_UN_CANAL)


@pytest.mark.parametrize("canal", CANAUX)
@pytest.mark.parametrize("porte", ("deliver_text", "deliver_menu"))
def test_chaque_porte_ouvre_sur_chaque_canal(envois, monkeypatch, canal, porte):
    assert asyncio.run(getattr(main, porte)(_session(canal), "Bonjour ?", options=accords.BOUTONS) if porte == "deliver_text"
                       else main.deliver_menu(_session(canal), "Bonjour ?", accords.BOUTONS))
    assert [e[0] for e in envois] == [canal]
