"""Les modèles payants (api/depense.py) : pour quel travail, quel compte, et jusqu'à combien. Posé le 29/12/2026 (v4.99.9)."""
import asyncio
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import depense
import llm
import main

PAYANTS = {"tchavi", "tchavi-gen", "openrouter", "openrouter-gen"}


@pytest.fixture
def caisse(tmp_path, monkeypatch):
    c = db.Cache(str(tmp_path / "c.db"))
    monkeypatch.setattr(depense, "cache", c)
    monkeypatch.setattr(depense, "PLAFOND", 100.0)
    monkeypatch.setattr(depense, "OUVERT_A", frozenset(depense._NOMS))
    return c


def test_la_page_de_confidentialite_et_le_code_disent_la_meme_chose(monkeypatch):
    """« Une passerelle complémentaire peut être activée pour les comptes payants » : tant que la page dit cela, le texte d'un testeur ne part
    pas chez Tchavi. L'ouvrir se fait dans le code ET sur la page, avec l'accord du Propriétaire. Un compte gratuit n'y a jamais droit."""
    page = (pathlib.Path(__file__).resolve().parent.parent / "web" / "confidentialite.html").read_text(encoding="utf-8")
    nommee = "<td>Tchavi</td>" in page and "comptes payants et les testeurs" in page
    assert depense.OUVERT_A == ({depense._ABONNES, depense._TESTEURS} if nommee else {depense._ABONNES})
    monkeypatch.setattr(depense, "depense_du_jour", lambda *a: 0.0)
    for usage in depense._DROITS:
        assert [bool(depense.droit(usage, c)[0]) for c in ("free", "testeur", "interne", "inconnu", "premium", "admin")] == [False, nommee, False, False, True, True], usage


@pytest.fixture
def appels(caisse, monkeypatch):
    """Tous les fournisseurs ont une clé et refusent : la liste dit l'ordre complet dans lequel on les a essayés."""
    vus = []

    async def _refuse(prov, model, *a):
        vus.append((prov["name"], model))
        raise RuntimeError("refus")
    monkeypatch.setattr(llm, "_appeler", _refuse)
    monkeypatch.setattr(llm, "_LLM_PROVIDERS", [{**p, "key": "k"} for p in llm._LLM_PROVIDERS])
    monkeypatch.setattr(llm, "_FOURNISSEURS_BLOQUES", {})
    monkeypatch.setattr(llm, "TCHAVI_GENERATE_MODEL", "fort")

    def essayer(compte, tier):
        async def _un():
            llm.set_compte(compte)
            with pytest.raises(main.HTTPException):
                await llm.call_groq("s", "u", tier=tier)
        vus.clear()
        asyncio.run(_un())
        return [n for n, _ in vus]
    essayer.vus = vus
    return essayer


@pytest.mark.parametrize("compte, tier, premier", [
    ("free", "quality", "tchavi"), ("testeur", "quality", "tchavi-gen"), ("premium", "quality", "tchavi-gen"), ("admin", "quality", "tchavi-gen"),
    ("free", "smart", "gemini"), ("testeur", "smart", "tchavi"), ("premium", "smart", "tchavi"), ("pro", "smart", "tchavi"),
    ("premium", "fast", "cerebras"), ("free", "fast", "cerebras"), ("interne", "quality", "gemini"), ("compte-inconnu", "smart", "gemini")])
def test_chacun_a_le_modele_qui_lui_revient(appels, compte, tier, premier):
    ordre = appels(compte, tier)
    assert ordre[0] == premier
    assert {"cerebras", "groq", "gemini", "tchavi"} <= set(ordre), "tout le monde garde un secours, payant ou gratuit"
    assert len(ordre) == len(set(ordre)), "aucun fournisseur essayé deux fois"


def test_le_modele_fort_sert_les_abonnes_et_les_testeurs(appels):
    for compte, attendu in (("free", False), ("testeur", True), ("interne", False), ("premium", True), ("vip", True)):
        appels(compte, "quality")
        assert ("tchavi-gen", "fort") in appels.vus if attendu else "fort" not in [m for _, m in appels.vus], compte


@pytest.mark.parametrize("testeurs, gratuits, abonnes, permis", [
    (0, 0, 0, {"free", "testeur", "premium"}), (49, 0, 0, {"free", "testeur", "premium"}), (50, 0, 0, {"premium"}), (30, 20, 0, {"premium"}),
    (0, 0, 60, {"free", "testeur", "premium"}),          # ce que prennent les abonnés n'entame pas la moitié des testeurs
    (0, 0, 100, set()), (50, 0, 50, set())])
def test_les_testeurs_ont_la_moitie_du_budget(appels, caisse, testeurs, gratuits, abonnes, permis):
    for nom, f in (("testeurs", testeurs), ("gratuits", gratuits), (depense._ABONNES, abonnes), ("total", testeurs + gratuits + abonnes)):
        caisse.set(depense._cle(nom), f)
    assert {c for c in ("free", "testeur", "premium") if PAYANTS & set(appels(c, "quality"))} == permis


def test_plafond_a_zero_ou_compteur_en_panne_aucune_depense(appels, monkeypatch):
    monkeypatch.setattr(depense, "PLAFOND", 0.0)
    assert not PAYANTS & set(appels("admin", "quality"))
    monkeypatch.setattr(depense, "PLAFOND", 100.0)

    def _panne(*a):
        raise OSError("base verrouillée")
    monkeypatch.setattr(depense, "depense_du_jour", _panne)
    assert not PAYANTS & set(appels("admin", "quality"))


def test_une_reponse_payante_se_compte_meme_illisible_et_une_gratuite_jamais(caisse, monkeypatch):
    class _R:
        status_code, text = 200, ""

        def json(self):
            return {"choices": [{"message": {"content": "pas du json"}}], "usage": {"prompt_tokens": 3000, "completion_tokens": 1000}}

    class _C:
        async def post(self, *a, **k):
            return _R()
    monkeypatch.setattr(llm, "http", lambda: _C())

    async def _un(nom):
        llm.set_compte("testeur")
        await llm._llm_openai({"name": nom, "url": "https://x.test", "key": "k"}, "anthropic/claude-haiku-5-5", "s", "u", 0.1, 100, True)
    asyncio.run(_un("groq"))
    assert depense.depense_du_jour() == 0
    asyncio.run(_un("tchavi"))
    assert round(depense.depense_du_jour(), 3) == round((3 * 0.22 + 1.1) / 3, 3) == round(depense.depense_du_jour("testeurs"), 3)
    assert "testeurs 0,6" in depense.resume() and "sur 100" in depense.resume()


def test_deux_workers_ne_seffacent_pas_et_un_compteur_perime_repart(caisse):
    un, deux = db.Cache(caisse._path), db.Cache(caisse._path)
    assert [un.ajouter("k", 1.5, 60), deux.ajouter("k", 2, 60), un.ajouter("k", 1, 60)] == [1.5, 3.5, 4.5] and un.get("k") == 4.5
    un.ajouter("vieux", 9, -1)
    assert un.ajouter("vieux", 1, 60) == 1


def test_le_prix_inconnu_est_compte_cher_et_sans_jetons_on_estime():
    assert depense.cout("anthropic/claude-sonnet-5-6", 1000, 1000) == pytest.approx(26.4 / 3)
    assert depense.cout("modele/jamais-vu", 1000, 1000) > depense.cout("anthropic/claude-sonnet-5-6", 1000, 1000)


def test_ladministrateur_est_prevenu_une_fois_au_plafond(caisse, monkeypatch):
    franchis = [depense.compter("claude-sonnet-5-6", "free", {}, 30000, 3000) for _ in range(8)]
    assert franchis.count(True) == 1 and depense.depense_du_jour() > 100
    dits = []

    async def _note(texte):
        dits.append(texte)
    monkeypatch.setattr(main, "_alert_admin", _note)
    monkeypatch.setattr(main, "cache", caisse)
    for _ in range(2):                                 # un par worker
        asyncio.run(main._alerte_fournisseur_bloque("tchavi", 0, "budget_atteint", "100 F CFA"))
    assert len(dits) == 1 and "100 F CFA" in dits[0] and "/ia" in dits[0]


@pytest.mark.parametrize("compte, ordre", [("free", ["gemini", "tchavi"]), ("testeur", ["tchavi", "gemini"]), ("premium", ["tchavi", "gemini"])])
def test_une_photo_suit_la_meme_table(caisse, monkeypatch, compte, ordre):
    vus = []

    def _voie(nom):
        async def _lire(*a):
            vus.append(nom)
            return ""
        return _lire
    monkeypatch.setattr(llm, "_vision_tchavi", _voie("tchavi"))
    monkeypatch.setattr(llm, "_vision_gemini", _voie("gemini"))

    async def _un():
        llm.set_compte(compte)
        return await llm.analyze_image_question(b"x")
    assert asyncio.run(_un()) == "" and vus == ordre


def test_une_photo_ne_se_paie_plus_au_plafond(caisse, monkeypatch):
    monkeypatch.setattr(llm, "TCHAVI_API_KEY", "k")
    monkeypatch.setattr(llm, "http", lambda: pytest.fail("aucun appel attendu"))
    caisse.set(depense._cle("total"), 100)
    assert asyncio.run(llm._vision_tchavi(b"x", "image/png", "?")) == ""


@pytest.mark.parametrize("ecrit, utilise", [("gpt-4o", "defaut"), ("openai/gpt-4o-mini", "defaut"), ("", "defaut"), ("openai/gpt-6-luna", "openai/gpt-6-luna")])
def test_un_modele_retire_le_14_janvier_est_remplace(monkeypatch, ecrit, utilise):
    monkeypatch.setattr(llm, "REMPLACES", {})
    monkeypatch.setenv("TCHAVI_ESSAI", ecrit)
    assert llm._tchavi("TCHAVI_ESSAI", "defaut") == utilise
    assert bool(llm.REMPLACES) is ("gpt-4o" in ecrit), "/ia dit quelle ligne du .env corriger"


def test_le_panel_dun_abonne_compte_le_modele_paye(caisse, monkeypatch):
    monkeypatch.setattr(llm, "_LLM_PROVIDERS", [{**p, "key": "k"} for p in llm._LLM_PROVIDERS])
    monkeypatch.setattr(llm, "_FOURNISSEURS_BLOQUES", {})
    vus = []

    async def _extrait(nom, *a):
        vus.append(nom)

    async def _seul(*a, **k):
        return {}
    monkeypatch.setattr(llm, "_extract_on", _extrait)
    monkeypatch.setattr(llm, "call_groq", _seul)

    async def _un(compte):
        vus.clear()
        llm.set_compte(compte)
        await llm.build_profile_consensus("s", "u")
        return list(vus)
    assert asyncio.run(_un("premium"))[0] == "tchavi" and not PAYANTS & set(asyncio.run(_un("free")))
