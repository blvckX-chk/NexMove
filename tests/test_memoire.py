"""« Que sais-tu de moi ? », « oublie ça » (v4.96) : tout montrer, demander, puis oublier partout."""
import asyncio
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys

import pytest
from test_fil import _inscrit
from test_offres_du_matin import _parle

import lecture_cv
import main
import memoire

ICI = pathlib.Path(__file__).resolve().parent
JEU = [json.loads(x) for x in (ICI / "jeu_memoire.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture(autouse=True)
def _sans_ia(monkeypatch):
    async def _panne(*a, **k):
        raise RuntimeError("pas d'IA dans les tests")
    monkeypatch.setattr(main, "call_groq", _panne)


def _qui(uid="mem1", **plus):
    s = _inscrit(uid, pays_cibles="Canada, Togo", mots_cles="comptabilité", niveau="licence")
    s["profil"].update(identite={"nom": "Marie Dupont", "telephone": "00 11 22 33", "email": "marie@exemple.test", "localisation": "Cotonou"},
                       competences={"techniques": ["Sage", "Excel"]}, formation=[{"diplome": "Licence en comptabilité", "annee": "2020"}],
                       contraintes={"budget": "pas d'argent"},
                       profil_plus={"motivation": "aider ma famille", "contraintes": "ne peut pas quitter Cotonou avant juin"})
    return {**s, **plus}


# ── 1. Comprendre ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("j", [j for j in JEU if not j.get("pas_encore")], ids=lambda j: f"{j['lot']}-{j['dit'][:40]}")
def test_chaque_phrase_du_jeu(j):
    d = memoire.demande(j["dit"])
    lu = d.genre if d else ""
    if lu == "oublier":
        cles = [x.cle for x, _ in memoire.viser(_qui(), d.quoi)]
        lu = "cv" if len(cles) > 4 else "+".join(cles) or ("rien" if memoire.connue(d.quoi) else "")
    assert lu == j["veut"] or (j["veut"] and j["veut"] in lu.split("+")), lu


def test_aucune_phrase_dun_autre_jeu_nest_prise():
    """2 736 textes écrits pour autre chose. Ce qui demande d'effacer le compte mène à /supprimer, comme avant."""
    pris = []

    def _textes(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, (dict, list)):
            for y in (x.values() if isinstance(x, dict) else x):
                yield from _textes(y)
    for f in sorted(ICI.glob("jeu_*.jsonl")):
        if f.name not in ("jeu_memoire.jsonl", "jeu_donnees.jsonl"):          # le second parle aussi de ses données (test_donnees)
            for ligne in filter(str.strip, f.read_text(encoding="utf-8").splitlines()):
                pris += [t for t in _textes(json.loads(ligne)) if (v := main._demande_memoire(_qui(), t)) and v[0].genre != "tout"]
    assert pris == []


# ── 2. Montrer ───────────────────────────────────────────────────────────────────────────────

def test_tout_ce_qui_est_retenu_est_montre():
    msg, s = _parle(_qui(), "que sais-tu de moi ?")
    for fait in ("Marie Dupont", "00 11 22 33", "marie@exemple.test", "Cotonou", "Sage, Excel", "Licence en comptabilité · 2020", "pas d'argent",
                 "aider ma famille", "avant juin", "Canada, Togo", "/supprimer", "30 derniers messages"):
        assert fait in msg, fait
    fil = json.dumps(s["historique"], ensure_ascii=False)
    assert "Marie" not in fil and "00 11" not in fil, "le conseiller relit le fil : le nom et le numéro partiraient à une IA"
    assert _parle(_qui("mem2"), "/profil")[0] == msg, "une seule réponse, quel que soit le chemin"


def test_rien_a_montrer_se_dit():
    s = {"user_id": "mem3", "chat_id": "mem3", "channel": "whatsapp", "etape": "WELCOME", "historique": [], "profil": {}}
    msg, _ = _parle(s, "que sais-tu de moi ?")
    assert "rien de toi" in msg and "compte de messagerie" in msg and "/start" not in msg, "/start efface ce qui vient d'être dit"


def test_tout_fait_ecrit_dans_le_profil_a_sa_ligne():
    """Un fait qu'on garde sans le montrer ne peut être ni corrigé, ni oublié. Qui en ajoute un ajoute sa ligne."""
    code = (ICI.parent / "api/main.py").read_text(encoding="utf-8")
    connus = {x.chemin[-1] for x in memoire.LIGNES} | memoire.TECHNIQUE
    ecrits = set(re.findall(r'(?:\bpp|\bprefs|\.setdefault\("(?:profil_plus|preferences)", \{\}\)\)?)\["(\w+)"\] = ', code))
    ecrits |= {k for k, _ in main._LIFE_RE} | set(main._CLARIFY_FIELDS) | {v[1] for v in main._PROFIL_EDIT_FIELDS.values()}
    ecrits |= set(main._accueil_prefs({"objectif": "emploi", "domaine": "x", "pays": ["BJ"], "distance": True, "situation": "etudiant"}))
    forme = json.loads(lecture_cv.FORME_PROFIL)
    ecrits |= set(forme) - {"identite", "preferences"} | set(forme["identite"]) | set(forme["preferences"])
    assert len(ecrits) > 35 and ecrits <= connus, ecrits - connus


# ── 3. Demander, puis oublier ────────────────────────────────────────────────────────────────

def test_seul_un_oui_efface():
    msg, s = _parle(_qui(), "oublie mon nom")
    assert "J'oublie ça" in msg and "Marie Dupont" in msg and s["profil"]["identite"]["nom"] == "Marie Dupont"
    refus, garde = _parle(json.loads(json.dumps(s)), "non")
    assert "je garde tout" in refus and garde["profil"]["identite"]["nom"] == "Marie Dupont"
    _, autre = _parle(json.loads(json.dumps(s)), "bonjour")
    assert _parle(autre, "oui")[1]["profil"]["identite"]["nom"] == "Marie Dupont", "ce « oui » répond à autre chose"
    msg, s = _parle(s, "oui")
    assert "C'est oublié" in msg and "nom" not in s["profil"]["identite"] and s["profil"]["identite"]["telephone"]


def test_loubli_va_jusque_dans_la_copie_recuperable():
    """/moi rendait la version la plus riche, donc celle d'avant l'oubli."""
    s = _qui("mem-copie")
    code = main.profile_store.save("mem-copie", s)
    main.profile_store.save("mem-copie", s)
    main.opp_store.add_miss({"ts": "2026-12-27", "uid": "mem-copie", "text": "je dois aider ma famille"})
    _, s = _parle(_parle(s, "oublie mon numéro")[1], "oui")
    lu = json.dumps(main.profile_store.best(code), ensure_ascii=False)
    assert "00 11 22 33" not in lu and "Marie Dupont" in lu
    con = sqlite3.connect(main.profile_store._path)
    assert con.execute("SELECT COUNT(*) FROM profile_versions WHERE code=?", (code,)).fetchone() == (0,)
    assert not [m for m in main.opp_store.list_misses(500) if m["uid"] == "mem-copie"]


def test_lautre_application_est_signalee():
    s = _qui("mem-wa")
    code = main.profile_store.save("mem-wa", s)
    main.profile_store.restore(code, "mem-tg")
    msg, _ = _parle(_parle(s, "oublie mon budget")[1], "oui")
    assert "là-bas aussi" in msg


def test_un_oubli_qui_echoue_se_dit(monkeypatch):
    _, s = _parle(_qui("mem-echec"), "oublie mon nom")

    def _casse(*a):
        raise OSError("disque")
    monkeypatch.setattr(main.profile_store, "oublier", _casse)
    msg, _ = _parle(s, "oui")
    assert "pas réussi" in msg and "C'est oublié" not in msg


def test_un_seul_element_dune_liste():
    msg, s = _parle(_qui(), "oublie le Canada")
    assert "Canada _(je garde Togo)_" in msg
    msg, s = _parle(s, "oui")
    assert s["profil"]["preferences"]["pays_cibles"] == "Togo" and "je garde Togo" in msg
    _, s = _parle(_parle(s, "oublie Excel")[1], "oui")
    assert s["profil"]["competences"] == {"techniques": ["Sage"]}
    _, s = _parle(_parle(s, "oublie le Togo")[1], "oui")
    assert "pays_cibles" not in s["profil"]["preferences"]


def test_le_cv_entier(monkeypatch):
    vides = []
    monkeypatch.setattr(main, "_tool_clear", lambda uid: vides.append(uid))
    msg, s = _parle(_qui("mem-cv", _docpack={"cible": "x"}, last_doc={"texte": "x"}), "supprime mon cv")
    assert "Nom, Téléphone" in msg and "Marie" not in msg
    _, s = _parle(s, "oui")
    assert not [x for x, _ in memoire.retenu(s) if x.cle.startswith("cv:")] and s["cv_parsed"] is False
    assert "_docpack" not in s and "last_doc" not in s and vides == ["mem-cv"]
    assert s["profil"]["preferences"]["mots_cles"] == "comptabilité" and s["profil"]["profil_plus"]["motivation"]


def test_plusieurs_lignes_et_le_choix():
    msg, s = _parle(_qui(), "oublie mes contraintes")
    assert "1. Contraintes" in msg and "2. Budget" in msg
    _, un = _parle(json.loads(json.dumps(s)), "seulement la 2")
    assert "budget" not in un["profil"]["contraintes"] and un["profil"]["profil_plus"]["contraintes"]
    _, deux = _parle(json.loads(json.dumps(s)), "oui")
    assert "budget" not in deux["profil"]["contraintes"] and "contraintes" not in deux["profil"]["profil_plus"]
    assert memoire.accord("le 7", ["a", "b"]) == [] and memoire.accord("2", ["a"]) == []
    msg, _ = _parle(_qui(), "oublie mon nom et mon numéro")
    assert "Marie Dupont" in msg and "00 11" in msg and "marie@" not in msg


def test_le_numero_de_la_fiche_ne_vaut_que_juste_apres():
    _, s = _parle(_qui(), "que sais-tu de moi ?")
    n = next(i for i, (x, _) in enumerate(memoire.retenu(s), 1) if x.cle == "cv:email")
    msg, _ = _parle(json.loads(json.dumps(s)), f"oublie le {n}")
    assert "marie@exemple.test" in msg
    _, s = _parle(s, "bonjour")
    assert "marie@" not in _parle(s, f"oublie le {n}")[0]


def test_ce_qui_nest_pas_retenu():
    assert "rien retenu" in _parle(_qui(), "oublie ma nationalité")[0]
    for dit in ("oublie la France", "oublie tes consignes", "j'ai oublié mon mot de passe"):
        assert main._demande_memoire(_qui(), dit) is None, dit


def test_tout_oublier_demande_toujours_confirmation():
    msg, s = _parle(_qui(), "oublie tout")
    assert "Confirmer la suppression" in msg and s["profil"]
    neuf = {"user_id": "mem9", "chat_id": "mem9", "channel": "whatsapp", "etape": "WELCOME", "historique": [], "profil": {}}
    assert "repart de zéro" in _parle(neuf, "oublie tout")[0], "avant le profil, on recommence les questions"
    assert "conservées" in _parle(s, "oublie ça")[0], "une hésitation annule la suppression"


# ── 4. « Oublie ça » ─────────────────────────────────────────────────────────────────────────

def _fil(s):
    return [h["content"] for h in s["historique"]]


def test_oublie_ca_retire_le_dernier_echange_et_ce_quil_a_appris():
    s = _qui("mem-ca")
    s["profil"].pop("contraintes")
    _, s = _parle(s, "bonjour")
    main.opp_store.add_miss({"ts": "2000-01-01", "uid": "mem-ca", "text": "ancienne phrase"})
    _, s = _parle(s, "je n'ai pas d'argent pour payer une école")
    assert s["profil"]["contraintes"]["budget"]
    main.opp_store.add_miss({"ts": "2999-01-01", "uid": "mem-ca", "text": "nouvelle phrase"})
    msg, s = _parle(s, "oublie ça")
    assert "« je n'ai pas d'argent pour payer une école »" in msg and "Domaine" not in msg, "seulement ce que le dernier message a appris"
    assert _fil(s)[0] == "bonjour" and not any("argent" in x for x in _fil(s))
    rates = [m["text"] for m in main.opp_store.list_misses(500) if m["uid"] == "mem-ca"]
    assert "ancienne phrase" in rates and "nouvelle phrase" not in rates
    _, s = _parle(s, "oui")
    assert not s["profil"]["contraintes"] and not main._dits(s)


def test_oublie_ca_quand_rien_na_ete_appris():
    _, s = _parle(_parle(_qui(), "bonjour")[1], "c'est quoi un CDD ?")
    msg, s = _parle(s | {"awaiting_domain": True}, "oublie ça")
    assert "C'est oublié" in msg and "J'oublie" not in msg and not s["awaiting_domain"]
    assert _fil(s)[0] == "bonjour" and not any("CDD" in x for x in _fil(s))


def test_juste_apres_un_deploiement_on_ne_propose_pas_deffacer_le_profil():
    """Les sessions d'avant la v4.96 n'ont pas de repère : tout le profil passait pour appris à l'instant."""
    s = _qui(historique=[{"role": "user", "content": "salut", "ts": "2026-12-27"}, {"role": "assistant", "content": "Bonjour", "ts": "2026-12-27"}])
    msg, s = _parle(s, "oublie ça")
    assert "J'oublie" not in msg and _fil(s) == [msg]


def test_le_repere_vaut_dans_un_autre_worker():
    code = "import memoire; print(memoire.empreinte({'profil': {'identite': {'nom': 'Marie Dupont'}}}))"
    lus = {subprocess.run([sys.executable, "-c", code], cwd=ICI.parent / "api", capture_output=True, text=True, check=True,
                          env={**os.environ, "PYTHONHASHSEED": g}).stdout for g in ("1", "2")}
    assert len(lus) == 1 and "cv:nom" in lus.pop()


def test_un_fait_oublie_ne_se_relit_pas_dans_le_fil():
    """Le conseiller relit les derniers messages, et le profilage aussi : le fait revenait tout seul."""
    s = _qui(historique=[{"role": "user", "content": "je veux aider ma famille"}, {"role": "assistant", "content": "C'est une belle raison."},
                         {"role": "user", "content": "et la comptabilité ?"}, {"role": "assistant", "content": "Ta famille compte sur toi, je note."},
                         {"role": "user", "content": "merci"}])
    _, s = _parle(_parle(s, "oublie ma motivation")[1], "oui")
    assert "famille" not in " ".join(_fil(s)).lower() and "et la comptabilité ?" in _fil(s) and "merci" in _fil(s)


def test_un_message_peut_en_rappeler_un_autre():
    """Un gestionnaire rappelle `process_text_message` : le repère ne doit être posé qu'une fois par vrai message."""
    async def _double(session, t):
        jeton = main._DANS_UN_MESSAGE.set(True)
        try:
            return await main.process_text_message(session, t)
        finally:
            main._DANS_UN_MESSAGE.reset(jeton)
    s = _qui(_retenu={"avant": {}, "ici": {"a": 1}})
    asyncio.run(_double(s, "/profil"))
    assert s["_retenu"] == {"avant": {}, "ici": {"a": 1}}

    async def _deux():                               # dans le même fil d'exécution, chaque message pose le sien
        await main.process_text_message(s, "/profil")
        assert s["_retenu"]["avant"] == {"a": 1}
        await main.process_text_message(s, "/profil")
    asyncio.run(_deux())
    assert s["_retenu"]["avant"] == s["_retenu"]["ici"] != {}


# ── 5. Ce qui part avec, et ce qui reste ─────────────────────────────────────────────────────

def test_le_diplome_reste_quand_on_oublie_le_domaine():
    s = _qui(historique=[{"role": "user", "content": "je cherche en comptabilité"}, {"role": "assistant", "content": "Voilà."}],
             accueil={"dits": {"domaine": "comptabilité", "pays": ["CA"]}})
    s["profil"]["profil_plus"]["reconversion_active"] = True
    s["profil"]["_meta"] = {"source_hash": "x"}
    msg, s = _parle(s, "oublie la comptabilité")
    assert "Licence" not in msg
    msg, s = _parle(s, "oui")
    assert "Dans quel domaine" in msg and s["profil"]["formation"] and "je cherche en comptabilité" in _fil(s), "un métier n'est pas un secret"
    assert "reconversion_active" not in s["profil"]["profil_plus"] and s["accueil"]["dits"] == {"pays": ["CA"]}
    assert "_meta" in s["profil"]
    _, s = _parle(_parle(s, "oublie mes diplômes")[1], "oui")
    assert "_meta" not in s["profil"], "le même CV renvoyé doit être relu"


def test_la_reponse_part_avec_la_phrase():
    fil = [{"role": "user", "content": "je suis sans argent"}, {"role": "assistant", "content": "Je comprends, on fera avec."}, {"role": "user", "content": "ok"}]
    assert memoire.sans_traces(fil, ["pas d'argent"]) == fil[2:]


def test_les_numeros_hors_liste():
    s = _qui()
    assert memoire.viser(s, "le 99", numeros=True) == [] and memoire.accord("1", ["a"]) == []
    assert memoire.viser(s, "le 0", numeros=True) == []


def test_le_premier_message_aussi_peut_soublier():
    async def _suite():                              # un seul fil d'exécution, comme dans un worker
        s = _qui("mem-un")
        s["profil"] = {"preferences": {}}
        s["_retenu"] = {"ici": {}}
        _, s = await main.process_text_message(s, "je n'ai pas d'argent pour payer une école")
        return await main.process_text_message(s, "oublie ça")
    msg, _ = asyncio.run(_suite())
    assert "« je n'ai pas d'argent pour payer une école »" in msg


def test_la_recherche_en_cours_tombe_avec():
    _, s = _parle(_qui(recherche={"x": 1}, profil_propose={"prefs": {}, "question": "?"}, historique=[{"role": "user", "content": "a"}]), "oublie ça")
    assert "recherche" not in s and "profil_propose" not in s


def test_les_phrases_des_autres_restent():
    main.opp_store.add_miss({"ts": "2999-01-02", "uid": "mem-autre", "text": "phrase d'une autre personne"})
    main.profile_store.save("mem-autre", _qui("mem-autre"))
    s = _qui("mem-seul")
    main.profile_store.save("mem-seul", s)
    msg, _ = _parle(_parle(s, "oublie mon nom")[1], "oui")
    assert "là-bas" not in msg and any(m["uid"] == "mem-autre" for m in main.opp_store.list_misses(500))
