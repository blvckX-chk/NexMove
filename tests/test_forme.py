"""Tu ou vous, comme la personne (v4.97). Les textes sont écrits au « tu » et convertis à la sortie."""
import ast
import asyncio
import json
import pathlib
import re

import pytest
from test_fil import _inscrit
from test_offres_du_matin import _parle

import channels
import forme
import llm
import main

ICI = pathlib.Path(__file__).resolve().parent
API = ICI.parent / "api"
JEU = [json.loads(x) for x in (ICI / "jeu_forme.jsonl").read_text(encoding="utf-8").splitlines()]
RESTE = re.compile(r"\b(?:tu|toi|ton|tes)\b|\bt'(?=\w)", re.I)


def _garde(session):
    main.session_manager.set(session["user_id"], session)


def _dit(session, texte):
    return _parle(session, texte)[0]


@pytest.fixture(autouse=True)
def _sans_ia(monkeypatch):
    async def _panne(*a, **k):
        raise RuntimeError("pas d'IA dans les tests")
    monkeypatch.setattr(main, "call_groq", _panne)


# ── 1. Lire ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("j", [j for j in JEU if not j.get("pas_encore")], ids=lambda j: f"{j['lot']}-{j['dit'][:40]}")
def test_chaque_phrase_du_jeu(j):
    attendu = j["forme"]
    if attendu.endswith("!"):
        assert forme.demandee(j["dit"]) == attendu[:-1]
    else:
        assert forme.demandee(j["dit"]) == "" and forme.lue(j["dit"]).rstrip("?") == attendu


def test_la_forme_suit_la_derniere_phrase_mais_une_demande_tient():
    s = {}
    forme.suivre(s, "pouvez-vous m'aider ?")
    assert forme.vouvoie(s)
    forme.suivre(s, "je cherche un emploi")
    forme.suivre(s, "dis moi")                       # l'impératif seul ne suffit pas à revenir au « tu »
    assert forme.vouvoie(s)
    forme.suivre(s, "tu connais une école ?")
    assert not forme.vouvoie(s)
    assert forme.suivre(s, "vouvoyez-moi") == "vous"
    forme.suivre(s, "tu connais une école ?")
    assert forme.vouvoie(s)


# ── 2. Convertir ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tu, vous", [
    ("Dis-moi ce que tu cherches.", "Dites-moi ce que vous cherchez."),
    ("Envoie-moi ton CV, je te réponds.", "Envoyez-moi votre CV, je vous réponds."),
    ("Que veux-tu faire ?", "Que voulez-vous faire ?"),
    ("Tu n'as rien à payer.", "Vous n'avez rien à payer."),
    ("Je t'explique tes droits.", "Je vous explique vos droits."),
    ("_Tape /menu_", "_Tapez /menu_"),
])
def test_une_phrase_devient_du_vrai_francais(tu, vous):
    assert forme.vouvoyer(tu) == vous


@pytest.mark.parametrize("garde", ["`pays: Canada`", "https://a.test/ton-cv?tu=1", "/tonprofil", "« tu n'y arriveras pas »"])
def test_les_liens_les_commandes_et_les_citations_ne_bougent_pas(garde):
    assert garde in forme.vouvoyer(f"Dis-moi : {garde}")


def test_un_verbe_inconnu_laisse_le_texte_entier_au_tu():
    texte = "Dis-moi si tu clonis demain."
    assert forme.vouvoyer(texte) == texte            # ni « vous clonis », ni une moitié de chaque


def _textes_des_reponses():
    for f in ("accueil.py", "orientation.py", "atelier.py"):
        for n in ast.walk(ast.parse((API / f).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search(r"\btu\b", n.value) and " " in n.value and "\\b" not in n.value:
                yield n.value


def test_les_reponses_ecrites_se_convertissent_toutes():
    echecs = [t[:80] for t in _textes_des_reponses() if "TUTO" not in t.upper() and forme.vouvoyer(t) == t and not re.search(r"«[^»]*\btu\b", t)]
    docs = {ast.get_docstring(n) for f in ("accueil.py", "orientation.py", "atelier.py") for n in ast.walk(ast.parse((API / f).read_text(encoding="utf-8")))
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    assert [e for e in echecs if not any(d and d.startswith(e[:30].strip()) for d in docs)] == []


# ── 3. Une conversation entière, telle qu'elle sort ──────────────────────────────────────────

def _joue(monkeypatch, canal, dits, uid):
    sortis = []

    async def _tg(cid, texte, clavier=None):
        sortis.append(texte); return True

    async def _wa(to, texte, *a, **k):
        sortis.append(str(texte) + " " + " ".join(lbl for lbl, _ in (a[0] if a and a[0] else []))); return True
    monkeypatch.setattr(main, "send_message", _tg)
    monkeypatch.setattr(main, "wa_text", _wa)
    monkeypatch.setattr(main, "wa_menu", _wa)
    _garde({**_inscrit(uid, pays_cibles="Bénin", mots_cles="comptabilité"), "channel": canal, "chat_id": uid})

    async def _tout():
        tours = []
        for d in dits:
            sortis.clear()
            await main._route_incoming(canal, uid, uid, "", {"message": {"text": d}} if canal == "telegram" else {"type": "text", "text": {"body": d}})
            tours.append("\n".join(sortis))
        return tours
    return asyncio.run(_tout())


HORS_CITATION = re.compile(r"«[^»]*»|`[^`]*`|https?://\S+|/\w+")


@pytest.mark.parametrize("canal", ["whatsapp", "telegram"])
def test_qui_vouvoie_est_vouvoye_du_debut_a_la_fin(monkeypatch, canal):
    tours = _joue(monkeypatch, canal, ["Bonjour, pouvez-vous m'aider ?", "/menu", "que savez-vous de moi ?", "/aide", "je suis découragé", "oubliez mon domaine",
                                       "ça marche pas"], f"f-{canal}")
    for t in tours:
        assert t and not RESTE.search(HORS_CITATION.sub(" ", t)), RESTE.search(HORS_CITATION.sub(" ", t))
    assert "« vous »" in tours[2]


def test_qui_ne_dit_rien_ou_tutoie_est_tutoye(monkeypatch):
    un, deux, trois = _joue(monkeypatch, "whatsapp", ["que sais-tu de moi ?", "je suis découragé", "vouvoyez-moi"], "f-tu")
    assert "tu cherches" in un and "ta valeur" in deux
    assert trois.startswith("C'est noté, je vous vouvoie")


def test_une_demande_seule_est_confirmee_une_demande_avec_question_est_servie():
    assert "vouvoie" in _dit(_inscrit("f1"), "arrête de me tutoyer")
    assert "se tutoie" in _dit(_inscrit("f2"), "tu peux me tutoyer")
    assert forme.seulement("vouvoyez-moi et trouvez-moi un stage en comptabilité") == ""


def test_une_reponse_dentretien_ne_change_pas_la_forme():
    for etat in ({"sim_mode": True}, {"etape": "CVBUILD"}, {"etape": "RECRUIT"}):
        s = {**_inscrit("f3"), **etat}
        assert not main._suivre_la_forme(s, "je vous remercie de me recevoir") and "forme" not in s


def test_un_bouton_ne_depasse_pas_la_place_de_whatsapp():
    _, options = main._a_la_personne({"forme": {"est": "vous"}}, "Dis-moi", [("Tu veux continuer là", "a"), ("Ton CV", "b")])
    assert options == [("Tu veux continuer là", "a"), ("Votre CV", "b")]


def test_les_envois_du_matin_connaissent_la_forme(monkeypatch):
    s = {**_inscrit("f4"), "channel": "telegram", "chat_id": "44", "forme": {"est": "vous"}}
    _garde(s)
    monkeypatch.setattr(main.accord_store, "reponses", lambda: {str(s["user_id"]): "oui"})
    cible = [c for c in main._broadcast_targets({}, 0) if str(c["chat_id"]) == "44"]
    assert cible and forme.vouvoie(cible[0])


def test_le_tutoiement_seul_ne_laisse_rien_dans_la_session():
    s = {}
    forme.suivre(s, "tu connais une école ?")
    assert s == {}                                   # le bot tutoie déjà : rien à retenir d'elle


def test_menus_et_fichiers_suivent_aussi(monkeypatch):
    sortis = []

    async def _menu(to, titre, options):
        sortis.append(titre); return True

    async def _doc(to, nom, donnees, legende):
        sortis.append(legende); return True
    monkeypatch.setattr(main, "wa_menu", _menu)
    monkeypatch.setattr(main, "wa_document", _doc)
    s = {"channel": "whatsapp", "chat_id": "1", "forme": {"est": "vous"}}
    asyncio.run(main.deliver_menu(s, "Que veux-tu faire ?", [("CV", "a")]))
    asyncio.run(main.deliver_file(s, "cv.pdf", b"x", "Voici ton CV."))
    assert sortis == ["Que voulez-vous faire ?", "Voici votre CV."]


def test_les_envois_sans_session_complete_gardent_la_forme(monkeypatch):
    vus = []

    async def _envoi(session, texte, **k):
        vus.append(forme.vouvoie(session)); return True
    monkeypatch.setattr(main, "deliver_text", _envoi)
    _garde({**_inscrit("f6"), "forme": {"est": "vous"}})
    asyncio.run(main._envoyer_a_tous([{"channel": "whatsapp", "chat_id": "1", "forme": {"est": "vous"}}], "Bonjour"))
    asyncio.run(main._demander_de_renvoyer({"canal": "whatsapp", "chat_id": "1", "user_id": "f6", "recu_a": main.time.time(), "cle": "x"}))
    assert vus == [True, True]


def test_les_invites_dia_savent_a_qui_elles_parlent_et_loublient_ensuite(monkeypatch):
    vus = []

    async def _repondre(session, texte):
        vus.append(forme.VOUS.get()); return "", session

    async def _action(session, action, cb):
        vus.append(forme.VOUS.get()); return session

    async def _rien(*a, **k):
        vus.append(forme.VOUS.get())
    monkeypatch.setattr(main, "_repondre", _repondre)
    monkeypatch.setattr(main, "handle_action", _action)
    monkeypatch.setattr(main, "_download_doc", _rien)
    _garde({**_inscrit("f7"), "channel": "telegram", "forme": {"est": "vous"}})
    _garde({**_inscrit("f8"), "channel": "telegram"})

    async def _tout():
        s = {**_inscrit("f9"), "forme": {"est": "vous"}}
        await main.process_text_message(s, "bonjour")
        vus.append(forme.VOUS.get())                 # rien ne reste pour la personne suivante
        await main._route_incoming("telegram", "f7", "f7", "", {"callback_query": {"id": "1", "data": "act:cv"}})
        await main._route_incoming("telegram", "f8", "f8", "", {"callback_query": {"id": "1", "data": "act:cv"}})
        await main._route_incoming("telegram", "f8", "f8", "", {"message": {"document": {"file_id": "1", "file_name": "cv.pdf"}, "caption": "pouvez-vous lire mon CV ?"}})
    asyncio.run(_tout())
    assert vus == [True, False, True, False, True]


# ── 4. L'IA ──────────────────────────────────────────────────────────────────────────────────

def _au_vous(f, *a):
    jeton = forme.VOUS.set(True)
    try:
        return f(*a)
    finally:
        forme.VOUS.reset(jeton)


def test_aucune_invite_ne_donne_les_deux_ordres():
    vues = 0
    for f in API.glob("*.py"):
        if f.name == "forme.py":
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search(r"TUTO(?:IE|YANT|IENT)", n.value):
                vues += 1
                sortie = _au_vous(forme.accorder, n.value)
                assert not re.search(r"tuto(?:ie|yant|ient)|jamais « vous »", sortie, re.I) and "« vous »" in sortie, sortie[:200]
                assert forme.accorder(n.value) == n.value
    assert vues >= 8


def test_une_invite_qui_nen_dit_rien_ne_change_pas():
    assert _au_vous(forme.accorder, "Lis ce CV et rends du JSON.") == "Lis ce CV et rends du JSON."


def test_tout_appel_dia_passe_par_laccord():
    source = (API / "llm.py").read_text(encoding="utf-8")
    assert source.count("garde.CONSIGNE") == source.count("forme.accorder(")
    assert llm.forme is forme


def test_le_correcteur_de_tutoiement_se_tait_au_vous():
    assert forme.tutoyer("Vous devez envoyer votre CV.") != "Vous devez envoyer votre CV."
    assert _au_vous(forme.tutoyer, "Vous devez envoyer votre CV.") == "Vous devez envoyer votre CV."


# ── 5. Les vocaux de Messenger ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("octets, mime", [
    (b"\x00\x00\x00\x1cftypM4A ", "audio/mp4"), (b"OggS\x00\x02", "audio/ogg"), (b"RIFF\x24\x00\x00\x00WAVEfmt ", "audio/wav"),
    (b"ID3\x04", "audio/mp3"), (b"\xff\xfb\x90", "audio/mp3"), (b"\xff\xf1\x50", "audio/aac"), (b"????", "audio/ogg")])
def test_le_format_se_lit_dans_le_fichier(octets, mime):
    assert channels.type_audio(octets) == mime


def test_un_vocal_messenger_est_transcrit(monkeypatch):
    recu, sortis = [], []

    async def _tele(canal, doc):
        return b"\x00\x00\x00\x1cftypM4A " + b"0" * 50

    async def _transcrit(audio, mime):
        recu.append(mime); return "que savez-vous de moi ?"

    async def _envoi(session, texte, **k):
        sortis.append(texte); return True
    monkeypatch.setattr(main, "_download_doc", _tele)
    monkeypatch.setattr(main, "transcribe_audio", _transcrit)
    monkeypatch.setattr(main, "deliver_text", _envoi)
    _garde({**_inscrit("f5"), "channel": "messenger", "chat_id": "f5"})
    asyncio.run(main._route_incoming("messenger", "f5", "f5", "", {"message": {"attachments": [{"type": "audio", "payload": {"url": "https://a.test/v"}}]}}))
    assert recu == ["audio/mp4"] and any("retiens" in t for t in sortis)
