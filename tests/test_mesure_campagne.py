"""Mesure de la campagne : chaque lien vers le bot dit d'où vient la personne.

Constat du 27/11/2026, en préparant la campagne de décembre : `/start src_…` et `/srcstats`
existaient depuis longtemps, mais **aucun lien de la vitrine ne portait de code de source**.
Après la campagne, on n'aurait pas pu dire combien de personnes étaient venues par le site,
ni par quel bouton — et donc pas décider de ce qu'il faut refaire en janvier.

Ce que ces tests verrouillent :

1. Aucun lien vers le bot, sur aucune page, sans code de source.
2. Chaque emplacement a son propre code : deux boutons identiques (le hero et la fin de page)
   doivent pouvoir être comparés.
3. Les codes respectent ce que Telegram accepte dans un lien profond, sinon le paramètre est
   ignoré en silence.
4. Le bot enregistre bien la source reçue — sinon tout le reste est décoratif.
"""
import asyncio
import os
import pathlib
import re
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main

WEB = RACINE / "web"
LIEN_BOT = re.compile(r'href="https://t\.me/nex_move_bot(\?[^"]*)?"')
# Telegram : paramètre start de 1 à 64 caractères parmi A-Z a-z 0-9 _ -
CODE_OK = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _pages():
    return sorted(WEB.glob("*.html"))


def test_aucun_lien_vers_le_bot_sans_code_de_source():
    sans = []
    for page in _pages():
        for m in LIEN_BOT.finditer(page.read_text(encoding="utf-8")):
            if not (m.group(1) or "").startswith("?start="):
                sans.append(page.name)
    assert not sans, f"liens vers le bot sans ?start= : {sans}"


def test_les_codes_sont_acceptes_par_telegram_et_suivent_la_convention():
    for page in _pages():
        for m in LIEN_BOT.finditer(page.read_text(encoding="utf-8")):
            code = (m.group(1) or "")[len("?start="):]
            assert CODE_OK.match(code), f"{page.name} : code illisible par Telegram « {code} »"
            assert code.startswith(("src_", "ori_")), f"{page.name} : « {code} » hors convention"


def test_chaque_emplacement_de_l_accueil_a_son_propre_code():
    """Le hero et la fin de page portent le même bouton : sans codes distincts, on ne saurait
    pas lequel des deux fait venir les gens."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    # On lit chaque balise <a> entière : l'ordre des attributs n'a pas à compter.
    balises = re.findall(r'<a\b[^>]*\bjs-start\b[^>]*>', html)
    assert balises, "aucun bouton .js-start trouvé"
    codes = []
    for b in balises:
        m = re.search(r'data-src="([^"]+)"', b)
        assert m, f"bouton .js-start sans data-src : {b[:90]}"
        codes.append(m.group(1))
    assert len(codes) == len(set(codes)), f"codes en double : {codes}"


def test_le_script_reecrit_les_liens_avec_leur_code():
    """Le href est réécrit au chargement (pour suivre data-bot) : la réécriture doit garder
    le code, sinon on retombe sur des liens anonymes."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert "url + '?start=' + encodeURIComponent(src)" in html


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture(autouse=True)
def _mute(monkeypatch):
    async def _noop(*a, **k):
        return True
    monkeypatch.setattr(main, "send_message", _noop)
    monkeypatch.setattr(main, "_alert_admin", _noop)


@pytest.mark.parametrize("code", ["src_tous_webhero", "src_dec_fb_0312", "src_dec_wa_1212"])
def test_le_bot_enregistre_la_source(code):
    s = {"user_id": f"u-{code}", "channel": "telegram", "chat_id": f"u-{code}",
         "etape": "ACCUEIL", "profil": {}, "historique": []}
    _, s = _run(main.process_text_message(s, f"/start {code}"))
    assert s.get("source") == code


def test_la_premiere_source_n_est_pas_ecrasee():
    """Quelqu'un venu par un post puis revenu par la vitrine reste attribué au post : c'est
    lui qui l'a fait venir la première fois."""
    s = {"user_id": "u-x", "channel": "telegram", "chat_id": "u-x",
         "etape": "ACCUEIL", "profil": {}, "historique": []}
    _, s = _run(main.process_text_message(s, "/start src_dec_fb_0312"))
    _, s = _run(main.process_text_message(s, "/start src_tous_webhero"))
    assert s.get("source") == "src_dec_fb_0312"


# ── Arrivée par un lien /wa/ (22/12/2026) ─────────────────────────────────────────────────
# Le message pré-rempli était « /start src_… » : une commande visible qui faisait hésiter.
# C'est maintenant une phrase. Et un lien de campagne ne remet plus personne à zéro.

def _neuf(uid):
    return {"user_id": uid, "channel": "whatsapp", "chat_id": uid,
            "etape": "ACCUEIL", "profil": {}, "historique": []}


def _texte_prerempli(code):
    """Le texte exact que WhatsApp pré-remplit, lu dans web/_redirects (pas recopié)."""
    import urllib.parse
    ligne = next(lg for lg in (WEB / "_redirects").read_text(encoding="utf-8").splitlines()
                 if lg.startswith("/wa/*"))
    cible = ligne.split()[1]
    texte = urllib.parse.unquote(cible.split("?text=", 1)[1])
    return texte.replace(":splat", code)


def test_le_message_prerempli_n_est_pas_une_commande():
    for ligne in (WEB / "_redirects").read_text(encoding="utf-8").splitlines():
        if ligne.startswith("/wa"):
            assert "%2Fstart" not in ligne and "text=/start" not in ligne, ligne
    assert _texte_prerempli("src_dec_wa_2212").startswith("Bonjour NexMove")


def test_la_phrase_prerempli_vaut_start_et_garde_la_source():
    s = _neuf("u-phrase")
    msg, s = _run(main.process_text_message(s, _texte_prerempli("src_dec_wa_2212")))
    assert s.get("source") == "src_dec_wa_2212"
    assert "Bienvenue sur NexMove" in msg


def test_une_question_ajoutee_garde_la_source_et_perd_la_ref(monkeypatch):
    """Si la personne écrit sa question à la suite, on y répond : la référence est notée puis
    retirée du texte, le reste suit le chemin normal."""
    vu = []
    monkeypatch.setattr(main, "_push", lambda sess, role, txt: vu.append((role, txt)))
    s = _neuf("u-question")
    texte = _texte_prerempli("src_dec_fb_2212") + " je cherche une bourse au Canada"
    _, s = _run(main.process_text_message(s, texte))
    assert s.get("source") == "src_dec_fb_2212"
    assert "Bienvenue sur NexMove" not in " ".join(t for _, t in vu)
    assert all("réf." not in t and "src_" not in t for r, t in vu if r == "user")


def test_aucun_lien_whatsapp_vers_le_bot_sans_reference():
    """Famille : tout ce qui ouvre le BOT sur WhatsApp passe par /wa/<code> (phrase + source),
    ou construit lui-même une phrase « (réf. …) ». Avant le 22/12/2026, les quatre boutons
    WhatsApp de l'accueil n'avaient ni l'un ni l'autre : conversation vide, source perdue."""
    fautifs = []
    for page in _pages():
        html = page.read_text(encoding="utf-8")
        for m in re.finditer(r"wa\.me/22962118761[^\"'\s]*", html):
            fautifs.append(f"{page.name} : {m.group(0)}")
    # orientation.html garde le numéro dans une variable : la phrase doit porter la référence.
    ori = (WEB / "orientation.html").read_text(encoding="utf-8")
    fautifs = [f for f in fautifs if not f.startswith("orientation.html")]
    assert "(réf. ori_\" + code + \")" in ori
    assert not fautifs, fautifs
    for code in re.findall(r'href="/wa/([^"]+)"', (WEB / "index.html").read_text(encoding="utf-8")):
        assert CODE_OK.match(code) and code.startswith("src_"), code


def test_le_resultat_du_test_arrive_aussi_par_whatsapp():
    texte = "Bonjour NexMove 👋 J'ai fait le test d'orientation, peux-tu m'aider à choisir ? (réf. ori_RIA)"
    s = _neuf("u-ori")
    msg, s = _run(main.process_text_message(s, texte))
    assert main._orient_memo(s).get("riasec") == "RIA"
    assert "test d'orientation" in msg


def test_le_resultat_du_test_n_efface_pas_une_conversation():
    s = _neuf("u-ori-ancien")
    s.update({"profil": {"diplome": "BAC"}, "historique": [{"role": "user", "content": "salut"}]})
    msg, s = _run(main.process_text_message(s, "/start ori_SE"))
    assert s["profil"]["diplome"] == "BAC"            # le résultat s'ajoute au profil existant
    assert main._orient_memo(s).get("riasec") == "SE"
    assert "sans rien effacer" in msg


@pytest.mark.parametrize("arrivee", ["/start src_dec_tg_2212", None])
def test_un_lien_de_campagne_n_efface_pas_une_conversation(arrivee):
    s = _neuf("u-ancien")
    s.update({"profil": {"diplome": "Licence"}, "cv_parsed": True, "onboarding_complete": True,
              "historique": [{"role": "user", "content": "salut"}], "source": "src_dec_fb_0312"})
    texte = arrivee or _texte_prerempli("src_dec_wa_2212")
    msg, s = _run(main.process_text_message(s, texte))
    assert s["profil"] == {"diplome": "Licence"} and s["cv_parsed"] is True
    assert s["source"] == "src_dec_fb_0312"          # la première source reste
    assert "Content de te revoir" in msg


def test_start_seul_remet_toujours_a_zero():
    """/start tapé à la main reste la façon de repartir de zéro : seul un lien de campagne
    (src_…) est épargné."""
    s = _neuf("u-zero")
    s.update({"profil": {"diplome": "Licence"}, "historique": [{"role": "user", "content": "x"}]})
    _, s = _run(main.process_text_message(s, "/start"))
    assert s["profil"] == {}
