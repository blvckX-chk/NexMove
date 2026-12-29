"""Les modèles d'IA disparaissent : le bot s'en aperçoit, et ne rend jamais une réponse vide (v4.84).

Le 25/12/2026, en lisant les pages des fournisseurs : `gemini-2.5-flash` et `gemini-2.5-pro` n'existaient plus
depuis le 1er décembre (Google répondait avec un autre modèle), et le petit modèle de Cerebras non plus. Rien
dans le bot ne l'avait dit.
"""
import asyncio
import base64
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import llm
import main


class _R:
    def __init__(self, code=200, corps=None, texte=""):
        self.status_code, self._c, self.text = code, corps or {}, texte

    def json(self):
        return self._c


def _gem(texte, **extra):
    return _R(corps={"candidates": [{"content": {"parts": [{"text": texte, **extra}]}}]})


def _oai(texte):
    return _R(corps={"choices": [{"message": {"content": texte}}]})


class _Http:
    """Répond ce que `regle(url, json)` décide, et garde tout ce qui a été demandé."""
    def __init__(self, regle):
        self.regle, self.vus = regle, []

    async def post(self, url, headers=None, json=None, **k):
        self.vus.append((url, headers or {}, json))
        return self.regle(url, json)


@pytest.fixture
def reseau(monkeypatch):
    def _poser(regle, *cles):
        h = _Http(regle)
        monkeypatch.setattr(llm, "http", lambda: h)
        monkeypatch.setattr(llm, "GEMINI_API_KEY", "cle-gemini")
        monkeypatch.setattr(llm, "SMART_LEAD_PROVIDER", "")
        monkeypatch.setattr(llm, "_LLM_PROVIDERS",
                            [{**p, "key": "k" if p["name"] in cles else ""} for p in llm._LLM_PROVIDERS])
        return h
    llm._FOURNISSEURS_BLOQUES.clear()
    yield _poser
    llm._FOURNISSEURS_BLOQUES.clear()
    llm.set_alerte_fournisseur(None)


def _demander(**k):
    return asyncio.run(llm.call_groq("s", "u", **{"json_mode": False, **k}))


# ── 1. Un modèle retiré n'est plus demandé, même s'il reste écrit dans le .env ────────────────

# Écrits en clair, pas lus dans la table : une ligne effacée par erreur doit faire tomber le test.
@pytest.mark.parametrize("ecrit", ["gemini-2.5-flash", "gemini-2.5-pro", "llama3.1-8b", "gemma-4-31b",
                                   "llama-3.1-8b-instant", "llama-3.3-70b-versatile"])
def test_un_modele_retire_du_env_est_remplace_et_dit(monkeypatch, ecrit):
    monkeypatch.setenv("GEMINI_MODEL", ecrit)
    monkeypatch.setattr(llm, "REMPLACES", {})
    utilise = llm._modele("GEMINI_MODEL", "x")
    assert utilise not in llm._RETIRES and llm.REMPLACES == {"GEMINI_MODEL": (ecrit, utilise)}


def test_un_choix_valable_est_respecte(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", " gemini-3.8-flash ")
    monkeypatch.setattr(llm, "REMPLACES", {})
    assert llm._modele("GEMINI_MODEL", "x") == "gemini-3.8-flash" and llm.REMPLACES == {}
    monkeypatch.setenv("GEMINI_MODEL", "")
    assert llm._modele("GEMINI_MODEL", "x") == "x"


def test_aucun_modele_utilise_par_defaut_nest_retire():
    utilises = {llm.GROQ_MODEL, llm.GROQ_MODEL_FAST, llm.CEREBRAS_MODEL, llm.CEREBRAS_MODEL_FAST,
                llm.GEMINI_MODEL, llm.GEMINI_MODEL_FAST, llm.GEMINI_VISION_MODEL}
    assert not utilises & set(llm._RETIRES)


def test_ia_dit_quelle_ligne_corriger(monkeypatch):
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    monkeypatch.setattr(llm, "REMPLACES", {"GEMINI_MODEL": ("gemini-2.5-flash", "gemini-3.5-flash-lite")})
    msg, _ = asyncio.run(main._cmd_ia(main.session_manager.create_default("9", "9", "A"), "/ia", "/ia", "2026-12-25"))
    assert "GEMINI_MODEL=gemini-2.5-flash" in msg and "gemini-3.5-flash-lite" in msg


# ── 2. Un modèle qui disparaîtra demain ──────────────────────────────────────────────────────

@pytest.mark.parametrize("refus", [_R(404, texte="model_not_found"), _R(400, texte="model_decommissioned")])
def test_un_modele_disparu_previent_et_laisse_la_place(reseau, refus):
    alertes = []

    async def _cb(nom, code, motif, detail):
        alertes.append((nom, motif))
    reseau(lambda u, j: refus if "groq" in u else _gem("bonjour"), "groq", "gemini")

    async def _deux():
        llm.set_alerte_fournisseur(_cb)
        for _ in range(2):
            assert await llm.call_groq("s", "u", json_mode=False) == "bonjour"
        await asyncio.sleep(0)
    asyncio.run(_deux())
    assert alertes == [(f"groq · {llm.GROQ_MODEL}", "modele_retire")]


def test_la_perte_dun_modele_ne_condamne_pas_les_autres_du_fournisseur(reseau):
    """Le petit modèle disparaît, le grand répond : pas d'annonce « rétabli » à chaque message."""
    alertes = []

    async def _cb(nom, code, motif, detail):
        alertes.append(motif)
    h = reseau(lambda u, j: _R(404) if "groq" in u and j["model"] == llm.GROQ_MODEL_FAST else _oai("ok") if "groq" in u
               else _gem("secours"), "groq", "gemini")

    async def _alterner():
        llm.set_alerte_fournisseur(_cb)
        for _ in range(3):
            assert await llm.call_groq("s", "u", json_mode=False, tier="fast") == "secours"
            assert await llm.call_groq("s", "u", json_mode=False) == "ok"
        await asyncio.sleep(0)
    asyncio.run(_alterner())
    assert alertes == ["modele_retire"]
    assert sum(j.get("model") == llm.GROQ_MODEL_FAST for _, _, j in h.vus) == 1      # en pause ensuite


def test_lalerte_sait_nommer_un_modele_disparu():
    assert set(llm._STATUT_NON_TRANSITOIRE.values()) <= set(main._MOTIF_FOURNISSEUR)


# ── 3. Une réponse vide n'est pas une réponse ────────────────────────────────────────────────

@pytest.mark.parametrize("vide", ["", None, " \n"])
def test_une_reponse_vide_passe_au_suivant(reseau, vide):
    reseau(lambda u, j: _oai(vide) if "groq" in u else _gem("bonjour"), "groq", "gemini")
    assert _demander() == "bonjour"


def test_la_reflexion_ne_mange_plus_la_reponse(reseau):
    """Une classification demandait 60 jetons à un modèle qui en dépense davantage à réfléchir."""
    h = reseau(lambda u, j: _oai("ok"), "groq")
    _demander(max_tokens=60, tier="fast"); _demander(max_tokens=900)
    court, long = h.vus[0][2], h.vus[1][2]
    assert court["max_tokens"] >= 1000 and court["reasoning_effort"] == "low"
    assert long["max_tokens"] >= 1900 and "reasoning_effort" not in long


def test_un_modele_sans_reflexion_garde_sa_longueur(reseau, monkeypatch):
    h = reseau(lambda u, j: _oai("ok"), "tchavi")
    monkeypatch.setattr(llm, "_LLM_PROVIDERS", [{**p, "model": "essai/sans-reflexion"} for p in llm._LLM_PROVIDERS])
    llm.set_compte("premium")
    _demander(max_tokens=60)
    assert h.vus[0][2]["max_tokens"] == 60 and "reasoning_effort" not in h.vus[0][2]


# ── 4. Ce qu'on demande à Gemini ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("model, longueur, niveau", [("gemini-3.5-flash-lite", 60, "MINIMAL"), ("gemini-3.5-flash-lite", 900, "LOW"),
                                                     ("gemini-3.8-flash", 60, "LOW")])
def test_les_reglages_des_modeles_recents(reseau, model, longueur, niveau):
    """`minimal` est refusé par gemini-3.8-flash, et la température est abandonnée depuis Gemini 3."""
    h = reseau(lambda u, j: _gem("ok"))
    assert asyncio.run(llm._gemini(model, [{"text": "x"}], longueur, 0.2)) == "ok"
    gen = h.vus[0][2]["generationConfig"]
    assert gen["thinkingConfig"] == {"thinkingLevel": niveau}
    assert "temperature" not in gen and gen["maxOutputTokens"] > longueur


def test_les_reglages_de_la_generation_precedente(reseau):
    """`thinkingLevel` y provoque une erreur."""
    h = reseau(lambda u, j: _gem("ok"))
    asyncio.run(llm._gemini("gemini-2.5-flash-lite", [{"text": "x"}], 60, 0.2))
    assert h.vus[0][2]["generationConfig"] == {"maxOutputTokens": 60, "temperature": 0.2}


def test_le_petit_modele_sert_vraiment_aux_petites_taches(reseau):
    """Gemini recevait toujours le grand, pendant que le journal écrivait le nom du petit."""
    h = reseau(lambda u, j: _gem("ok"), "gemini")
    _demander(tier="fast"); _demander()
    assert f"/{llm.GEMINI_MODEL_FAST}:" in h.vus[0][0] and f"/{llm.GEMINI_MODEL}:" in h.vus[1][0]


def test_la_cle_nest_jamais_dans_ladresse(reseau):
    h = reseau(lambda u, j: _gem("ok"))
    llm.cache.set("x", 1)
    asyncio.run(llm._gemini(llm.GEMINI_MODEL, [{"text": "x"}], 60, 0.2))
    asyncio.run(llm.embed_text("une offre jamais vue"))
    assert len(h.vus) == 2
    for url, entetes, _ in h.vus:
        assert "cle-gemini" not in url and entetes["x-goog-api-key"] == "cle-gemini"


def test_la_reflexion_du_modele_ne_part_jamais_a_la_personne(reseau):
    reseau(lambda u, j: _R(corps={"candidates": [{"content": {"parts": [
        {"text": "Je dois être prudent…", "thought": True}, {"text": "Bonjour"}]}}]}))
    assert asyncio.run(llm._gemini(llm.GEMINI_MODEL, [{"text": "x"}], 60, 0.2)) == "Bonjour"


# ── 5. Images et voix ────────────────────────────────────────────────────────────────────────

_LECTURES = {
    "voix": lambda: llm.transcribe_audio(b"son", "audio/ogg"),
    "affiche": lambda: llm.extract_text_vision(b"img", "image/png"),
    "question": lambda: llm._vision_gemini(b"img", "image/png", "c'est quoi ?"),
    "capture": lambda: llm.analyze_screenshot_vision(b"img", "image/png"),
}


@pytest.mark.parametrize("quoi", sorted(_LECTURES))
def test_une_lecture_a_toujours_un_deuxieme_modele(reseau, quoi):
    h = reseau(lambda u, j: _R(429) if len(h.vus) == 1 else _gem("lu"))
    assert asyncio.run(_LECTURES[quoi]()) == "lu"
    assert len({u for u, _, _ in h.vus}) == 2


def test_un_cv_en_photo_survit_a_un_json_casse(reseau):
    h = reseau(lambda u, j: _gem('{"est_cv": true, "identite"'))
    assert asyncio.run(llm.analyze_cv_image_vision(b"img")) == {}
    h.regle = lambda u, j: _gem('{"est_cv": true}')
    assert asyncio.run(llm.analyze_cv_image_vision(b"img")) == {"est_cv": True}
    piece = h.vus[-1][2]["contents"][0]["parts"][1]["inline_data"]
    assert base64.b64decode(piece["data"]) == b"img" and piece["mime_type"] == "image/jpeg"


def test_un_long_message_vocal_nest_pas_coupe(reseau):
    h = reseau(lambda u, j: _gem("lu"))
    asyncio.run(_LECTURES["voix"]())
    assert h.vus[0][2]["generationConfig"]["maxOutputTokens"] >= 2000


# ── 6. Les notes de ressemblance ─────────────────────────────────────────────────────────────

def _vecteur(url, corps):
    if "panne" in corps["content"]["parts"][0]["text"]:
        return _R(429)
    return _R(corps={"embedding": {"values": [0.123456789, 1.0]}})


def test_deux_modeles_de_vecteurs_ne_se_melangent_pas(reseau, monkeypatch):
    h = reseau(_vecteur)
    for model in ("gemini-embedding-001", "gemini-embedding-2"):
        monkeypatch.setattr(llm, "_embed_model_ok", model)
        for _ in range(2):
            assert asyncio.run(llm.embed_text("texte des deux modèles")) == [0.12346, 1.0]
    assert [u.rsplit("/", 1)[1].split(":")[0] for u, _, _ in h.vus] == ["gemini-embedding-001", "gemini-embedding-2"]


def test_une_note_inconnue_nest_pas_une_mauvaise_note(reseau, monkeypatch):
    reseau(_vecteur)
    monkeypatch.setattr(llm, "_embed_model_ok", "gemini-embedding-001")
    notes = asyncio.run(llm.semantic_scores("profil", ["offre", "offre en panne"], lambda x: x))
    assert notes[0] > 0.99 and notes[1] is None


def test_une_recherche_aboutit_meme_si_google_note_mal(monkeypatch):
    """Trier des notes dont une est absente plantait toute la recherche."""
    vues = []

    async def _web(*a, **k):
        return [{"title": f"Offre {i}", "url": f"https://site{i}.com/offre/{i}01", "content": "dev python"} for i in range(3)]

    async def _notes(ancre, items, texte):
        return [0.2, None, 0.9][:len(items)]

    async def _ia(system, prompt, **k):
        vues.append(prompt)
        return {"opportunites": [{"index": 0, "type": "emploi", "confiance": "haute", "score_composite": 80, "raison": "ok"}]}
    for nom, faux in (("tavily_search", _web), ("semantic_scores", _notes), ("call_groq", _ia), ("TAVILY_API_KEY", "x")):
        monkeypatch.setattr(main, nom, faux)
    monkeypatch.setattr(main.opp_store, "search_sources", lambda *a, **k: [])
    profil = {"preferences": {"objectif": "travailler", "mots_cles": "python", "pays_cibles": "Canada"}}
    assert asyncio.run(main.run_osint(profil, "", "u-notes", tier="free"))["opportunites"]
    ordre = [vues[0].index(f"Offre {i}") for i in (2, 1, 0)]
    assert ordre == sorted(ordre), "la note inconnue se range entre la bonne et la mauvaise"


def test_la_collecte_garde_une_offre_que_google_na_pas_notee(monkeypatch):
    """Quand Google sature, la note valait 0 : l'offre était écartée comme « trop éloignée du profil »."""
    async def _rien(*a, **k):
        return 0

    async def _notes(profil, items, texte):
        return [None, 0.2, 0.9]
    s = main.session_manager.create_default("77", "77", "A")
    s.update(onboarding_complete=True, profil={"resume_profil": "infirmier"}, preferences={"objectif": "emploi", "mots_cles": "infirmier"})
    gardees = []
    monkeypatch.setattr(main, "ingest_feeds", _rien)
    monkeypatch.setattr(main, "ingest_structured", _rien)
    monkeypatch.setattr(main, "semantic_scores", _notes)
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [s])
    monkeypatch.setattr(main.opp_store, "search_sources", lambda *a, types=None, **k: [] if "emploi" not in (types or ("emploi",)) else [
        {"titre": t, "url": f"https://exemple.org/{t}", "type": "emploi"} for t in ("sans-note", "loin", "proche")])
    monkeypatch.setattr(main.opp_store, "add", lambda uid, o, pour="": gardees.append((o["titre"], o["score_composite"])) or True)
    asyncio.run(main.collect(_auth=True))
    # Le rang d'abord, le sens ensuite : sans note, l'offre garde la place que le métier et le pays lui ont donnée.
    assert gardees == [("sans-note", 75), ("proche", 84)]
