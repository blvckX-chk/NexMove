"""v4.98 : l'accord pour nos actualités, la copie de ses données, et un effacement qu'on vérifie."""
import asyncio
import json
import os
import pathlib
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from test_fil import _inscrit

import accords
import copie
import db
import forme
import main

ICI = pathlib.Path(__file__).resolve().parent
JEU = [json.loads(x) for x in (ICI / "jeu_donnees.jsonl").read_text(encoding="utf-8").splitlines()]
NUM = "22900000042"


@pytest.fixture
def wa(monkeypatch):
    """Un WhatsApp simulé : tout ce qui part, dans l'ordre. Pas d'IA."""
    envois = []

    async def _texte(to, t):
        envois.append(("texte", t, None))
        return True

    async def _menu(to, t, options):
        envois.append(("menu", t, options))
        return True

    async def _doc(to, nom, data, caption=""):
        envois.append(("fichier", nom, data))
        return True

    async def _panne(*a, **k):
        raise RuntimeError("pas d'IA dans les tests")

    async def _jamais(*a):
        return False                                                    # la limite de 20 messages par minute a ses propres tests
    for nom, f in (("_trop_vite", _jamais), ("wa_text", _texte), ("wa_menu", _menu), ("wa_document", _doc), ("call_groq", _panne)):
        monkeypatch.setattr(main, nom, f)
    db.delete_user_data(NUM)
    main.session_manager.set(NUM, {**_inscrit(NUM, pays_cibles="Bénin", mots_cles="comptabilité"), "channel": "whatsapp", "chat_id": NUM,
                                   "username": "Marie Dupont", "_interactions": 10, "_fb_asked": 2, "_fb_at": 9,
                                   "servie_le": (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),
                                   "derniere_activite": datetime.now(timezone.utc).isoformat()})
    yield envois
    db.delete_user_data(NUM)


def _dit(envois, texte, bouton=False):
    envois.clear()
    brut = ({"type": "interactive", "interactive": {"button_reply": {"id": texte}}} if bouton else {"type": "text", "text": {"body": texte}})
    asyncio.run(main.route_incoming("whatsapp", NUM, NUM, "Marie Dupont", brut))
    return list(envois)


def _change(**plus):
    main.session_manager.set(NUM, {**main.session_manager.get(NUM), **plus})


def _choix():
    return (main.accord_store.dernier(NUM) or {}).get("choix")


def _vise(uid=NUM, **k):
    return uid in [str(x["user_id"]) for x in main._broadcast_targets({}, **k)]


# ── 1. Comprendre ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("j", [j for j in JEU if not j.get("pas_encore")], ids=lambda j: f"{j['lot']}-{j['dit'][:40]}")
def test_chaque_phrase_du_jeu(j):
    assert (accords.reponse if j["lot"].startswith("reponse") else accords.demande)(j["dit"]) == j["veut"]


def test_aucune_phrase_dun_autre_jeu_nest_prise():
    """Ce qui est pris dans les autres jeux parle vraiment de ses données."""
    pris = []

    def _textes(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, (dict, list)):
            for y in (x.values() if isinstance(x, dict) else x):
                yield from _textes(y)
    for f in sorted(ICI.glob("jeu_*.json*")):
        if f.name == "jeu_donnees.jsonl":
            continue
        brut = f.read_text(encoding="utf-8")
        for x in ([json.loads(ligne) for ligne in brut.splitlines() if ligne.strip()] if f.suffix == ".jsonl" else [json.loads(brut)]):
            pris += [t for t in _textes(x) if accords.demande(t)]
    assert not [t for t in pris if not re.search(r"donn[ée]es|infos|informations|confidentialit", t, re.I)], pris


# ── 2. La question ───────────────────────────────────────────────────────────────────────

def test_la_question_tient_dans_un_message_whatsapp():
    assert len(accords.QUESTION) <= 1024 and accords.DETAILS in accords.QUESTION
    assert len(accords.BOUTONS) == 2 and all(len(b) <= 20 for b, _ in accords.BOUTONS)
    assert forme.vouvoyer(accords.QUESTION).startswith("📬 *Acceptez-vous de recevoir") and "tu " not in forme.vouvoyer(accords.QUESTION).lower()


def test_la_page_du_site_dit_ce_que_le_bot_promet():
    page = (ICI.parent / "web" / "confidentialite.html").read_text(encoding="utf-8")
    assert f'id="{accords.DETAILS.split("#")[1]}"' in page
    for attendu in ("/confidentialite", "/mesdonnees", "/stop", "/supprimer", "18 ans et plus", "article 332", f"{db.VERSIONS_GARDEES} dernières versions"):
        assert attendu in page, attendu
    assert (ICI.parent / "web" / "confidentialite.html").name == accords.PAGE.rsplit("/", 1)[1] + ".html"


def test_elle_est_posee_une_fois_avec_le_lien_et_les_deux_boutons(wa):
    menus = [e for e in _dit(wa, "qui t'a créé ?") if e[0] == "menu"]
    assert len(menus) == 1 and menus[0][1] == accords.QUESTION and menus[0][2] == accords.BOUTONS
    assert not [e for e in _dit(wa, "qui t'a créé ?") if e[1] == accords.QUESTION]
    assert _choix() is None and not _vise()                             # se taire n'est pas accepter


def test_pas_recue_elle_se_repose(wa, monkeypatch):
    async def _refuse(*a):
        return False
    with monkeypatch.context() as m:
        m.setattr(main, "wa_menu", _refuse)
        _dit(wa, "qui t'a créé ?")
    assert accords.QUESTION in [e[1] for e in _dit(wa, "qui t'a créé ?")]


@pytest.mark.parametrize("pourquoi, avant, dit", [
    ("elle vient d'arriver", {"servie_le": datetime.now(timezone.utc).isoformat()}, "qui t'a créé ?"),
    ("elle n'a encore rien reçu d'utile", {"onboarding_complete": False}, "qui t'a créé ?"),
    ("elle a dit /stop", {"relances_off": True}, "qui t'a créé ?"),
    ("elle répond à nos questions", {"orient_test": {"qi": 1}}, "qui t'a créé ?"),
    ("elle est élève", {"accueil": {"dits": {"niveau": "lycée"}}}, "qui t'a créé ?"),
    ("des messages l'attendent", {"a_remettre": [{"texte": "Ta réponse", "fin": "", "offre": False}]}, "qui t'a créé ?"),
    ("elle va mal", {}, "je suis découragée, rien ne marche"),
    ("le bot vient de répondre à côté", {}, "abeg quoi faire la"),
    ("elle a tapé une commande", {}, "/version"),
])
def test_elle_nest_pas_posee_a_ce_moment(wa, pourquoi, avant, dit):
    _change(**avant)
    assert accords.QUESTION not in [e[1] for e in _dit(wa, dit)], pourquoi


def test_pas_juste_apres_une_autre_question(wa):
    s = {**main.session_manager.get(NUM), "_interactions": 9}
    assert main._peut_demander_actualites(s, "merci pour les offres")
    main._push(s, "assistant", "Voilà. Tu veux que je cherche au Togo aussi ?")
    assert not main._peut_demander_actualites(s, "merci pour les offres")


def test_deux_demandes_ne_se_suivent_pas(wa):
    _change(_interactions=4, _fb_asked=0)
    _dit(wa, "qui t'a créé ?")
    s = main.session_manager.get(NUM)
    assert s["_actus_a"] == 5
    assert main._feedback_nudge({**s, "_interactions": 8, "_fb_asked": 0, "historique": []}) == ""
    assert main._feedback_nudge({**s, "_interactions": 15, "_fb_asked": 0, "historique": []})


# ── 3. La réponse ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("dit, choix", [("oui", "oui"), ("j'accepte", "oui"), ("non merci", "non"), ("je refuse", "non"), ("ok", None), ("merci", None)])
def test_repondre_en_lecrivant(wa, dit, choix):
    _dit(wa, "qui t'a créé ?")
    _dit(wa, dit)
    assert _choix() == choix and _vise() == (choix == "oui")


def test_repondre_un_peu_plus_tard(wa):
    _dit(wa, "qui t'a créé ?")
    _dit(wa, "qui t'a créé ?")
    _dit(wa, "oui")
    assert _choix() is None                                            # « oui » ne parle plus de cette question
    _dit(wa, "oui j'accepte")
    assert _choix() == "oui"


@pytest.mark.parametrize("bouton, choix", [("info:oui", "oui"), ("info:non", "non")])
def test_repondre_par_le_bouton(wa, bouton, choix):
    recu = _dit(wa, bouton, bouton=True)
    assert _choix() == choix and len(recu) == 1 and recu[0][1] == (accords.OUI if choix == "oui" else accords.NON)
    con = sqlite3.connect(main.accord_store._path)
    preuve = con.execute("SELECT choix, texte, canal, moyen FROM accords WHERE user_id=?", (NUM,)).fetchall()
    con.close()
    assert preuve == [(choix, accords.TEXTE, "whatsapp", "bouton")]


def test_un_eleve_qui_touche_accepter_nest_pas_inscrit(wa):
    _change(accueil={"dits": {"niveau": "lycée"}})
    assert _dit(wa, "info:oui", bouton=True)[0][1] == accords.MINEUR and _choix() is None


def test_devenu_eleve_apres_avoir_accepte(wa):
    _dit(wa, "info:oui", bouton=True)
    assert _vise()
    _change(historique=[{"role": "user", "content": "j'ai 16 ans et je suis en terminale"}])
    assert not _vise()


def test_changer_davis_puis_stop(wa):
    _dit(wa, "info:oui", bouton=True)
    _dit(wa, "je ne veux plus de vos pubs")
    assert _choix() == "non" and not _vise() and main._accepte_messages(main.session_manager.get(NUM))      # ses offres continuent
    _dit(wa, "info:oui", bouton=True)
    _dit(wa, "/stop")
    assert _choix() == "non"
    _dit(wa, "/rappels on")
    assert not _vise()                                                 # réactiver ses offres n'est pas accepter nos promotions


def test_stop_sans_accord_necrit_rien(wa):
    _dit(wa, "/stop")
    assert _choix() is None


def test_accepter_apres_stop_ne_rallume_pas_le_reste(wa):
    _dit(wa, "/stop")
    recu = _dit(wa, "info:oui", bouton=True)
    s = main.session_manager.get(NUM)
    assert _vise() and not main._accepte_messages(s) and "/rappels on" in recu[0][1]


def test_demander_nos_nouveautes_montre_la_question_entiere(wa):
    recu = _dit(wa, "je veux recevoir vos nouveautés")
    assert [e[1] for e in recu] == [forme.vouvoyer(accords.QUESTION)] and _choix() is None
    _dit(wa, "oui")
    assert _choix() == "oui"


def test_confidentialite_dit_ou_on_en_est(wa):
    _dit(wa, "info:non", bouton=True)
    recu = _dit(wa, "/confidentialite")
    assert recu[0][0] == "menu" and recu[0][2] == accords.BOUTONS and accords.PAGE in recu[0][1] and "Tu as refusé" in recu[0][1]
    assert len(recu[0][1]) <= 1024


# ── 4. Qui reçoit ────────────────────────────────────────────────────────────────────────

def test_une_diffusion_ne_part_quavec_un_accord(wa):
    assert not _vise() and _vise(actualites=False)                     # les vœux, eux, suivent /stop
    _dit(wa, "info:oui", bouton=True)
    assert _vise()
    etat = main._etat_des_accords()
    assert etat["oui"] >= 1 and str(etat["oui"]) in main._dire_les_accords()


def test_une_offre_de_recruteur_a_tous_demande_un_accord(wa):
    s = main.session_manager.get(NUM)
    s["profil"]["preferences"]["objectif"] = "étudier"
    main.session_manager.set(NUM, s)

    def _recoit(tous):
        return NUM in [str(x["user_id"]) for x in main._recruit_targets(tous=tous)]
    assert not _recoit(True)
    main.accord_store.noter(NUM, "oui", accords.TEXTE, "whatsapp", "bouton")
    assert _recoit(True) and not _recoit(False)
    s["profil"]["preferences"]["objectif"] = "travailler"
    main.session_manager.set(NUM, s)
    main.accord_store.noter(NUM, "non", accords.TEXTE, "whatsapp", "bouton")
    assert _recoit(False)                                              # elle cherche un emploi : c'est ce qu'elle a demandé


@pytest.mark.parametrize("session, attendu", [
    ({"profil": {"preferences": {"niveau": "lycée"}}}, True),
    ({"profil": {"profil_plus": {"orientation": {"niveau": "collège / BEPC"}}}}, True),
    ({"historique": [{"role": "user", "content": "J’ai 17 ans"}]}, True),
    ({"historique": [{"role": "user", "content": "je suis mineur"}]}, True),
    ({"historique": [{"role": "user", "content": "j'ai 10 ans d'expérience"}]}, False),
    ({"historique": [{"role": "user", "content": "j'ai 27 ans"}]}, False),
    ({"historique": [{"role": "assistant", "content": "Si tu as 16 ans"}]}, False),
    ({"accueil": {"dits": {"niveau": "BEPC obtenu"}}}, False),
    ({"accueil": {"dits": {"niveau": "étudiant (3E ANNEE)"}}}, False),
    ({}, False),
])
def test_reconnaitre_un_eleve(session, attendu):
    assert accords.mineur(session) is attendu


# ── 5. La copie ──────────────────────────────────────────────────────────────────────────

def _remplir():
    """Une ligne dans chaque table qui parle de quelqu'un, avec un mot unique à retrouver."""
    db.opp_store._ensure_feedback(); db.opp_store._ensure_contacts(); db.opp_store._ensure_broadcasts(); db.opp_store._ensure_misses()
    con = sqlite3.connect(db.DB_PATH)
    marques = {}
    for table, col in [*db._DELETE_BY_USER, *db._ANONYMIZE_BY_USER]:
        if table in ("sessions", "profiles", "profile_versions", "profile_user_map"):
            continue
        cols = [(c[1], (c[2] or "").upper()) for c in con.execute(f"PRAGMA table_info({table})")]
        ligne = {n: (7 if "INT" in ty or "REAL" in ty else f"mot-{table}-{n}") for n, ty in cols if n != "id"}
        if any(n == "id" and ty == "TEXT" for n, ty in cols):
            ligne["id"] = f"id-{table}"
        if table != "referrals" or col == "referred_user":
            ligne.update({n: NUM for n in ("user_id", "uid", "used_by", "recruiter_id") if n in ligne})
        ligne[col] = NUM
        con.execute(f"INSERT OR REPLACE INTO {table}({','.join(ligne)}) VALUES({','.join('?' * len(ligne))})", tuple(ligne.values()))
        marques[table] = [v for n, v in ligne.items() if isinstance(v, str) and v.startswith("mot-") and n not in ("referrer_user", "referred_user")]
    con.commit(); con.close()
    return marques


def _vider(marques):
    con = sqlite3.connect(db.DB_PATH)
    for table in marques:
        for (_, col, *_r) in con.execute(f"PRAGMA table_info({table})").fetchall():
            con.execute(f"DELETE FROM {table} WHERE CAST({col} AS TEXT) LIKE 'mot-%'")
    con.commit(); con.close()


def test_chaque_table_est_rangee():
    """Une table nouvelle doit dire si elle parle de quelqu'un. Sinon elle survivrait à /supprimer et manquerait à la copie."""
    db.opp_store._ensure_feedback(); db.opp_store._ensure_contacts(); db.opp_store._ensure_broadcasts(); db.opp_store._ensure_misses()
    code = (ICI.parent / "api" / "db.py").read_text(encoding="utf-8")
    ecrites = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", code))
    connues = {t for t, _ in [*db._DELETE_BY_USER, *db._ANONYMIZE_BY_USER]}
    assert ecrites == connues | set(db.SANS_PERSONNE) and not connues & set(db.SANS_PERSONNE)


def test_la_copie_contient_tout(wa):
    marques = _remplir()
    try:
        _change(cle_inconnue_demain="mot-session", last_doc="mot-dernier-document")
        _dit(wa, "/version")
        recu = _dit(wa, "envoie-moi une copie de mes données")
        nom, octets = next((e[1], e[2]) for e in recu if e[0] == "fichier")
        texte = octets.decode("utf-8-sig")
        assert nom.endswith(".txt") and octets.startswith(b"\xef\xbb\xbf")          # sans cette marque, des téléphones affichent « Ã© »
        manque = [m for liste in marques.values() for m in liste if m not in texte]
        assert not manque, manque
        for attendu in ("Marie Dupont", "comptabilité", "mot-session", "mot-dernier-document", "PROFIL", "CONVERSATION"):
            assert attendu in texte
        assert "mot-referrals-" not in texte.replace("mot-referrals-status", "").replace("mot-referrals-created_at", "")     # l'identifiant d'un autre
        assert "une autre personne" in texte
    finally:
        db.delete_user_data(NUM)
        _vider(marques)


def test_la_copie_rendue_par_le_code_parait_si_elle_differe():
    garde = json.dumps({"profil": {"identite": {"nom": "Paul Essai"}}})
    tables = {"sessions": [{"data": json.dumps({"profil": {"identite": {"nom": "Marie Dupont"}}})}], "profiles": [{"code": "NEX-ESSAI", "user_id": "1", "data": garde}],
              "profile_versions": [{"created_at": "2026-12-27T10:00:00+00:00", "data": garde}]}
    texte = copie.rediger(tables, "1", ["00.pdf"], datetime(2026, 12, 27, tzinfo=timezone.utc))
    assert "Paul Essai" in texte and "Marie Dupont" in texte and "27/12/2026 10:00" in texte and "00.pdf" in texte
    tables["sessions"] = [{"data": garde}]
    assert copie.rediger(tables, "1", [], datetime(2026, 12, 27, tzinfo=timezone.utc)).count("Paul Essai") == 1


def test_la_copie_nest_pas_arrivee(wa, monkeypatch):
    async def _rate(*a, **k):
        return False
    monkeypatch.setattr(main, "wa_document", _rate)
    recu = _dit(wa, "/mesdonnees")
    assert len(recu) == 1 and "pas réussi" in recu[0][1] and main.CREATOR_EMAIL in recu[0][1]


# ── 6. L'effacement ──────────────────────────────────────────────────────────────────────

def test_apres_supprimer_il_ne_reste_rien_et_la_personne_le_sait(wa):
    """Jusqu'à la v4.97 : sur WhatsApp, la confirmation partait sur Telegram, et la session était réécrite avec le nom du compte."""
    marques = _remplir()
    try:
        db.profile_store.save(NUM, main.session_manager.get(NUM))
        assert db.traces(NUM)
        _dit(wa, "/supprimer")
        recu = _dit(wa, "OUI")
        assert len(recu) == 1 and "C'est fait, et vérifié" in recu[0][1]
        assert db.traces(NUM) == [] and main.session_manager.get(NUM) is None
    finally:
        _vider(marques)


@pytest.mark.parametrize("dire, veut", [("bouton", "vérifié"), ("vous", "Votre profil")])
def test_supprimer_garde_le_canal_et_la_forme(wa, dire, veut):
    if dire == "vous":
        _change(forme={"est": "vous"})
    _dit(wa, "act:supprimer", bouton=True)
    recu = _dit(wa, "oui")
    assert len(recu) == 1 and veut in recu[0][1] and main.session_manager.get(NUM) is None


def test_une_table_oubliee_se_voit(wa, monkeypatch):
    alertes = []

    async def _alerte(m, *a, **k):
        alertes.append(m)
    monkeypatch.setattr(main, "_alert_admin", _alerte)
    con = sqlite3.connect(db.DB_PATH)
    con.execute("CREATE TABLE IF NOT EXISTS oubliee (qui TEXT, quoi TEXT)")
    con.execute("INSERT INTO oubliee VALUES('x', ?)", (json.dumps({"chat_id": NUM}),))
    con.commit()
    try:
        assert db.traces(NUM) and "oubliee.quoi" in db.traces(NUM)
        recu = _dit(wa, "/supprimer confirmer")
        assert "vérifié" not in recu[0][1] and "une trace qui reste" in recu[0][1]
        assert len(alertes) == 1 and "oubliee.quoi" in alertes[0] and NUM not in alertes[0]
    finally:
        con.execute("DROP TABLE oubliee"); con.commit(); con.close()


def test_un_compte_relie_ailleurs_est_signale(wa):
    code = db.profile_store.save(NUM, main.session_manager.get(NUM))
    db.profile_store.restore(code, "tg-essai")
    try:
        assert db.profile_store.relies(NUM) == 1
        assert "autre application" in _dit(wa, "/supprimer confirmer")[0][1]
    finally:
        db.delete_user_data("tg-essai")


def test_les_versions_du_profil_sont_bornees(tmp_path):
    chemin = str(tmp_path / "v.db")
    store = db.ProfileStore(chemin)
    for i in range(12):
        code = store.save("u1", {"profil": {"identite": {"nom": f"n{i}"}}})
    store.save("u2", {"profil": {}})
    con = sqlite3.connect(chemin)

    def _combien():
        return dict(con.execute("SELECT user_id, COUNT(*) FROM profile_versions GROUP BY user_id"))
    assert _combien() == {"u1": db.VERSIONS_GARDEES, "u2": 1}
    con.executemany("INSERT INTO profile_versions(code,user_id,data,quality,created_at) VALUES(?,?,?,?,?)", [(code, "u1", "{}", 0, "")] * 9)
    con.commit()
    db.ProfileStore(chemin)                                            # une base d'avant la v4.98 se range au démarrage
    assert _combien() == {"u1": db.VERSIONS_GARDEES, "u2": 1}
    con.close()


def test_le_journal_en_memoire_ne_nomme_personne():
    main._log_miss({"user_id": NUM, "channel": "whatsapp"}, "phrase", "sans_route")
    assert NUM not in json.dumps(list(main._ROUTE_MISSES))
    db.opp_store.oublier_misses(NUM)


@pytest.mark.parametrize("vide", ["", None])
def test_un_identifiant_vide_est_refuse(vide):
    for f in (db.traces, db.copie_de, db.delete_user_data):
        with pytest.raises(ValueError):
            f(vide)
    with pytest.raises(ValueError):
        main.accord_store.noter(vide, "oui", "", "", "")
    with pytest.raises(ValueError):
        main.accord_store.noter("1", "peut-être", "", "", "")
    assert os.path.exists(db.DB_PATH)


# ── 7. Ce que les premiers tests ne voyaient pas (18 défauts remis sur 70, 27/12/2026) ─────────────

def test_un_eleve_qui_demande_ne_voit_ni_question_ni_boutons(wa):
    _change(accueil={"dits": {"niveau": "lycée"}})
    for dit in ("/confidentialite", "je veux recevoir vos nouveautés"):
        recu = _dit(wa, dit)
        assert len(recu) == 1 and recu[0][0] == "texte" and "réservées aux 18 ans" in recu[0][1], dit


def test_la_copie_montre_letat_present(wa):
    """Le message qui demande la copie en fait partie : la base, elle, ne connaît que l'état d'avant."""
    s = main.session_manager.get(NUM)
    s["profil"]["identite"]["nom"] = "Paul Essai"                      # pas encore enregistré
    asyncio.run(main._cmd_mes_donnees(s, "/mesdonnees", "/mesdonnees", "2026-12-27"))
    texte = next(e[2] for e in wa if e[0] == "fichier").decode("utf-8-sig")
    assert "Paul Essai" in texte and "Marie Dupont" not in texte.split("CONVERSATION")[0].split("COMPTE")[0]


def test_jaccepte_ne_rouvre_pas_une_reponse_donnee(wa):
    _dit(wa, "qui t'a créé ?")
    _dit(wa, "non merci")
    s = main.session_manager.get(NUM)
    assert main._accord_actualites(s, "j'accepte") == "" and _choix() == "non"


def test_le_moment_de_la_question(wa):
    s = main.session_manager.get(NUM)
    assert main._peut_demander_actualites(s, "merci")
    assert not main._peut_demander_actualites({**s, "orient_test": {"qi": 1}}, "merci")
    main.accord_store.noter(NUM, "non", accords.TEXTE, "whatsapp", "écrit")
    assert not main._peut_demander_actualites(s, "merci")               # la réponse survit à une session remise à zéro


@pytest.mark.parametrize("avec", ["_kb_options", "_show_menu"])
def test_pas_apres_un_message_qui_a_ses_boutons(wa, monkeypatch, avec):
    async def _repond(session, texte):
        session[avec] = [("Suite", "act:aide")] if avec == "_kb_options" else True
        main._push(session, "assistant", "Voilà.")
        return "Voilà.", session
    monkeypatch.setattr(main, "process_text_message", _repond)
    assert accords.QUESTION not in [e[1] for e in _dit(wa, "merci")]


def test_ce_que_le_bot_dit_de_la_reponse(wa):
    assert "Tes offres et tes rappels continuent" in _dit(wa, "stop pub")[0][1]
    assert "ta réponse sur nos actualités : « non »" in _dit(wa, "/profil")[0][1]


def test_lapercu_de_diffusion_compte_les_accords(wa, monkeypatch):
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    msg = asyncio.run(main._cmd_diffuser(_inscrit("adm"), "/diffuser Salon", "/diffuser salon", "2026-12-27"))[0]
    assert "Accords pour nos actualités" in msg and "sans réponse" in msg


def test_ce_sont_les_dernieres_versions_qui_restent(tmp_path):
    chemin = str(tmp_path / "v.db")
    store = db.ProfileStore(chemin)
    for i in range(9):
        code = store.save("u1", {"n": i})
    con = sqlite3.connect(chemin)

    def _gardees():
        return [json.loads(d)["n"] for d, in con.execute("SELECT data FROM profile_versions ORDER BY id")]
    assert _gardees() == [4, 5, 6, 7, 8]
    con.execute("INSERT INTO profile_versions(code,user_id,data,quality,created_at) VALUES(?,'u1','{\"n\": 9}',0,'')", (code,))
    con.commit()
    db.ProfileStore(chemin)
    assert _gardees() == [5, 6, 7, 8, 9]
    con.close()


def test_une_ligne_ne_parait_quune_fois(wa):
    con = sqlite3.connect(db.DB_PATH)
    con.execute("INSERT INTO recruiter_offers(recruiter_id, decided_by, titre) VALUES(?,?,'mot-double')", (NUM, NUM))
    con.commit(); con.close()
    assert len(db.copie_de(NUM)["recruiter_offers"]) == 1


def test_une_table_sans_titre_parait_quand_meme():
    texte = copie.rediger({"nouvelle": [{"user_id": "1", "note": "mot-nouveau"}]}, "1", [], datetime(2026, 12, 27, tzinfo=timezone.utc))
    assert "NOUVELLE" in texte and "mot-nouveau" in texte


def test_lire_sans_se_tromper():
    assert accords.reponse("oui " * 40) == ""                          # un copier-coller n'est pas une réponse
    assert not accords.mineur({"historique": [{"role": "assistant", "content": "Exemple : « j'ai 16 ans »"}]})
    assert accords.demande("arrête les promos orange") == "" and accords.demande("je veux plus de pubs pour mon entreprise") == ""
