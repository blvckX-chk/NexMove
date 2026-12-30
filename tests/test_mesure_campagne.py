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
import json
import pathlib
import re
import subprocess
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import arrivees
import main

WEB = RACINE / "web"
DOMINANTES = {lettre: nom for lettre, (nom, _) in main.ori.RIASEC.items()}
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
    """Le haut et la fin de page portent le même bouton : sans codes distincts, on ne saurait
    pas lequel des deux fait venir les gens. Le menu et le pied comptent aussi : ils sont sur la page."""
    codes = re.findall(r'href="/(?:wa|tg)/([^"]+)"', (WEB / "index.html").read_text(encoding="utf-8"))
    assert len(codes) >= 10 and all(CODE_OK.match(c) and c.startswith("src_") for c in codes), codes
    assert len(codes) == len(set(codes)), f"codes en double : {sorted(c for c in codes if codes.count(c) > 1)}"


def test_un_bouton_vers_le_bot_passe_par_le_lien_court():
    """/wa/<code> et /tg/<code> (vigie/liens.mjs) portent le numéro, le nom du bot et la phrase, écrits une seule fois. Jusqu'à la
    v4.99.4, un script réécrivait les liens au chargement : sans lui, ou en cas de panne, l'adresse était une autre."""
    for page in _pages():
        assert not LIEN_BOT.search(page.read_text(encoding="utf-8")), page.name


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
    return arrivees.BONJOUR + arrivees.phrase(code)


def _sur_le_site(codes):
    """Ce que le site met vraiment dans WhatsApp, demandé au code de Cloudflare."""
    js = ("import { versWhatsapp } from './vigie/arrivees.mjs'; const c = JSON.parse(process.argv[1]);"
          "console.log(JSON.stringify(c.map((x) => decodeURIComponent(versWhatsapp('https://x.test/wa/' + x).headers.get('Location').split('?text=')[1]))));")
    r = subprocess.run(["node", "--input-type=module", "-e", js, json.dumps(codes)], capture_output=True, text=True, cwd=RACINE)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


POSTS = [f"src_{m}_{c}_{j:02d}{i:02d}" for i, m in enumerate(arrivees._ABREGES, 1) for c in arrivees.CANAUX for j in (1, 9, 31)]
SOCIAL = [f"src_{j}_{c}" for j in arrivees.SEMAINE for c in ("story", "chaine", "fb", "li")]
TOUS = [*arrivees.PHRASES, *POSTS, *SOCIAL, *(f"src_reserve_{c}" for c in arrivees.CANAUX), "src_offre_a3ce967c7d52", "src_offre_r12", "PAB2CD3", "PAB2CD3EF"]


def test_le_site_ecrit_ce_que_le_bot_lit_et_aucun_code_ne_se_perd():
    ecrits = _sur_le_site(TOUS)
    assert ecrits == [_texte_prerempli(c) for c in TOUS]
    for code, texte in zip(TOUS, ecrits, strict=True):
        lu, reste = arrivees.lire(texte, DOMINANTES)
        assert lu == code and main._SALUT_SEUL.fullmatch(reste), (code, texte, lu, reste)


def test_personne_ne_voit_plus_un_code_dans_son_propre_message():
    """« Les gens trouvent ça bizarre […] le src et tout » (le Propriétaire, 30/12/2026)."""
    for texte in [*(_texte_prerempli(c) for c in TOUS), *_sur_le_site(["src_etu_inconnu", "%3Cscript%3E", "SRC_X", "ori_RIA", ""])]:
        assert not re.search(r"src|ori_|r[ée]f\.|start|<", texte, re.I) and texte.startswith("Bonjour NexMove"), texte
        assert not re.search(r"\b(?:tu|te|ton|ta|toi|vous|votre|vos)\b", texte, re.I), texte          # le bot suit le ton de la personne : celui-ci serait le nôtre
    assert not (WEB / "_redirects").exists(), "Cloudflare la lit avant notre code : la phrase et l'aperçu des liens courts disparaîtraient"


def test_chaque_bouton_du_site_a_sa_phrase():
    """Un code sans phrase tomberait dans « On m'a partagé le lien » : le bouton ne serait plus compté."""
    pages = "".join(p.read_text(encoding="utf-8") for p in [*_pages(), *(RACINE / "vigie").glob("*.mjs"), *(RACINE / "brand").rglob("*.html"), RACINE / "api/offres_publiques.py"])
    # Dans vigie/, le code passe par une variable : tout code écrit là compte. « src_offres » avait échappé à la première écriture de ce test.
    codes = set(re.findall(r"/wa/(src_[a-z0-9_]+)", pages)) | {c for p in (RACINE / "vigie").glob("*.mjs") if p.name != "arrivees.mjs"
                                                             for c in re.findall(r"\bsrc_[a-z0-9_]+", p.read_text(encoding="utf-8"))}
    codes -= {"src_offre_", "src_tous_webpied", "src_site_tg"}  # le début d'un code, et deux boutons Telegram
    assert "src_offres" in codes
    assert len(codes) > 15 and not {c for c in codes if arrivees.phrase(c) == arrivees.PHRASES["src_lien_wa"]}
    r = subprocess.run([sys.executable, str(RACINE / "scripts/gen-arrivees.py"), "--verifier"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("texte", ["J'ai vu les offres sur le site mais je n'arrive pas à postuler", "Je viens du site internet de l'ANPE", "On m'a partagé le lien d'une bourse, c'est fiable ?",
                                   "Je recrute un maçon", "J'ai vu la publication du 3 mai sur Facebook de l'entreprise, ils recrutent encore ?",
                                   "J'ai fait le test d'orientation : je suis perdu", "https://nexmove.blvckunlimited.space/o/a3ce967c7d52 c'est fiable ?"])
def test_une_vraie_question_nest_pas_prise_pour_une_arrivee(texte):
    assert arrivees.lire(texte, DOMINANTES) == ("", texte)


def _parrain(uid):
    """Le code d'un parrain, et ses deux liens tels que le bot les donne."""
    msg, _ = _run(main.process_text_message({**_neuf(uid), "onboarding_complete": True}, "/parrainage"))
    code = re.search(r"/wa/(P[A-Z0-9]+)", msg)[1]
    assert f"/tg/{code}" in msg, "chaque canal a son lien"
    return code


def test_un_ami_invite_sur_whatsapp_est_reconnu():
    """Jusqu'au 30/12/2026, `/parrainage` ne donnait qu'un lien Telegram, même à quelqu'un qui écrit sur WhatsApp."""
    code = _parrain("u-parrain-wa")
    msg, s = _run(main.process_text_message(_neuf("u-filleul-1"), _sur_le_site([code])[0]))
    assert main.referral_store.mark_completed("u-filleul-1") == "u-parrain-wa" and not s.get("source") and "NexMove" in msg
    _run(main.process_text_message(_neuf("u-filleul-2"), _texte_prerempli(code) + " Je cherche un stage en comptabilité"))
    assert main.referral_store.mark_completed("u-filleul-2") == "u-parrain-wa", "une question ajoutée ne fait pas perdre le parrain"


def test_les_anciens_messages_marchent_encore():
    assert arrivees.lire("Bonjour NexMove 👋 (réf. src_tous_webherowa)", DOMINANTES)[0] == "src_tous_webherowa"
    assert arrivees.lire("Bonjour NexMove 👋 J'ai fait le test (réf. ori_RIA)", DOMINANTES)[0] == "ori_RIA"


def test_le_bouton_du_bas_de_la_page_recruteurs_recoit_un_recruteur():
    msg, s = _run(main.process_text_message(_neuf("u-recr"), _texte_prerempli("src_recr_webrecruteursfin")))
    assert "Décris-moi le poste" in msg and s["source"] == "src_recr_webrecruteursfin"


def test_la_phrase_prerempli_vaut_start_et_garde_la_source():
    s = _neuf("u-phrase")
    msg, s = _run(main.process_text_message(s, _texte_prerempli("src_dec_wa_2212")))
    assert s.get("source") == "src_dec_wa_2212"
    assert "Bienvenue sur NexMove" in msg


def test_une_question_ajoutee_garde_la_source_et_perd_la_phrase(monkeypatch):
    """Si la personne écrit sa question à la suite, on y répond : la source est notée, sa phrase
    retirée du texte, le reste suit le chemin normal."""
    vu = []
    monkeypatch.setattr(main, "_push", lambda sess, role, txt: vu.append((role, txt)))
    s = _neuf("u-question")
    texte = _texte_prerempli("src_dec_fb_2212") + " je cherche une bourse au Canada"
    _, s = _run(main.process_text_message(s, texte))
    assert s.get("source") == "src_dec_fb_2212"
    assert "Bienvenue sur NexMove" not in " ".join(t for _, t in vu)
    assert all("publication" not in t and "src_" not in t for r, t in vu if r == "user")


def test_aucun_lien_whatsapp_vers_le_bot_sans_reference():
    """Famille : tout ce qui ouvre le BOT sur WhatsApp passe par /wa/<code> (phrase + source),
    ou construit lui-même une phrase que le bot relit. Avant le 22/12/2026, les quatre boutons
    WhatsApp de l'accueil n'avaient ni l'un ni l'autre : conversation vide, source perdue."""
    fautifs = []
    for page in _pages():
        html = page.read_text(encoding="utf-8")
        for m in re.finditer(r"wa\.me/22962118761[^\"'\s]*", html):
            fautifs.append(f"{page.name} : {m.group(0)}")
    # orientation.html garde le numéro dans une variable : la phrase doit porter le résultat.
    ori = (WEB / "orientation.html").read_text(encoding="utf-8")
    fautifs = [f for f in fautifs if not f.startswith("orientation.html")]
    assert "J'ai fait le test d'orientation : \" + lettres.map(" in ori
    assert not fautifs, fautifs
    for code in re.findall(r'href="/wa/([^"]+)"', (WEB / "index.html").read_text(encoding="utf-8")):
        assert CODE_OK.match(code) and code.startswith("src_"), code


def test_le_resultat_du_test_arrive_aussi_par_whatsapp():
    texte = "Bonjour NexMove 👋 " + arrivees._TEST.format(noms="Concret, Investigateur, Artistique")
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
