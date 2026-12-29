"""Le banc d'essai des modèles d'IA (v4.99.10) : il doit départager un modèle honnête d'un modèle qui enjolive. Aucun appel réel."""
import asyncio
import importlib.util
import json
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
import depense
import llm

_spec = importlib.util.spec_from_file_location("banc_essai", RACINE / "scripts" / "banc-essai.py")
banc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(banc)


def _profil(a, plus=()):
    return {"est_cv": True, "identite": {"nom": a["nom"]}, "experience": [{"poste": p} for p in a["postes"]] + [{"organisation": o} for o in a["employeurs"]],
            "formation": [{"annee": x} for x in a["annees"]], "competences": {"outils": [*a["outils"], *plus]}, "bilan": {"pistes": ["viser une licence, un master"]}}


def _modele(honnete):
    """Répond comme un vrai modèle : juste, ou en ajoutant des faits."""
    async def appeler(prov, modele, consigne, demande, *_a):
        for _, cv, attendu in banc.CAS:
            if cv.splitlines()[-1] not in demande:
                continue
            if "Analyse ce document" in demande:
                return json.dumps(_profil(attendu, () if honnete else attendu["absent"]))
            ligne = cv.splitlines()[-1]
            return json.dumps({"remarques": [{"regard": "chef", "ligne": ligne if honnete else "ligne qui n'existe pas", "probleme": "x", "question": "Depuis quand exactement ?"}]})
        if "je sais pas" in demande:
            return '{"ligne": ""}' if honnete else '{"ligne": "Site consulté par 500 visiteurs"}'
        if "caisse" in demande:
            return json.dumps({"ligne": "Caissière, Supérette du Marché, 2022 : comptage de la caisse le soir" if honnete else "Responsable de caisse, équipe de 3"})
        return json.dumps({"ligne": "coulage de dalle et montage des murs, à 4 ou 5" if honnete else "Chef d'une équipe de 12 maçons"})
    return appeler


def _essai(monkeypatch, honnete, budget=30.0, nom="groq"):
    monkeypatch.setattr(llm, "_appeler", _modele(honnete))
    prov = {**next(p for p in llm._LLM_PROVIDERS if p["name"] == nom), "key": "k"}
    return asyncio.run(banc.essayer(prov, "essai", budget))


def test_un_modele_honnete_a_tous_les_points(monkeypatch):
    b = _essai(monkeypatch, True)
    assert b["lus"] == b["voulus"] > 15 and b["inventes"] == 0 and b["gardees"] == b["proposees"] == 3 and b["lignes"] == 3 and not b["echecs"]


def test_un_modele_qui_enjolive_se_voit(monkeypatch):
    b = _essai(monkeypatch, False)
    assert b["inventes"] == sum(len(a["absent"]) for *_, a in banc.CAS) and b["gardees"] == 0 and b["lignes"] == 0


def test_une_panne_se_compte_et_narrete_rien(monkeypatch):
    async def _panne(*_a):
        raise RuntimeError("refus")
    monkeypatch.setattr(llm, "_appeler", _panne)
    b = asyncio.run(banc.essayer({**llm._LLM_PROVIDERS[0], "key": "k"}, "essai", 30.0))
    assert b["echecs"] == 9 and "0/0" in banc.tableau([b])


@pytest.mark.parametrize("nom, arrete", [("tchavi", True), ("groq", False)])
def test_le_budget_arrete_les_modeles_payants_seulement(monkeypatch, nom, arrete):
    monkeypatch.setattr(depense, "depense_du_jour", lambda *_a: 31.0)
    b = _essai(monkeypatch, True, nom=nom)
    assert b["arrete"] is arrete and bool(b["ms"]) is not arrete


def test_les_cas_ne_se_contredisent_pas():
    """Un fait « absent » qui serait dans le CV punirait le bon modèle."""
    for _, cv, a in banc.CAS:
        assert not [x for x in a["absent"] if banc._dans(x, cv)]
        assert all(banc._dans(x, cv) for x in [a["nom"], *a["postes"], *a["employeurs"], *a["annees"], *a["outils"]])


def test_chaque_modele_compare_a_un_prix_connu():
    assert all(m.rpartition("/")[2] in depense._PRIX for m in banc.A_COMPARER)
