"""`documents.py` fabrique des documents et ne connaît rien d'autre (v4.85)."""
import ast
import io
import os
import pathlib
import sys

API = pathlib.Path(__file__).resolve().parent.parent / "api"
sys.path.insert(0, str(API))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import documents
import main

_ARBRE = ast.parse((API / "documents.py").read_text(encoding="utf-8"))


def test_le_module_ne_depend_daucun_autre_module_du_bot():
    """S'il importait la base, les canaux ou `main`, on ne pourrait plus le lire ni l'essayer seul."""
    a_nous = {p.stem for p in API.glob("*.py")}
    lus = {a.name.split(".")[0] for n in ast.walk(_ARBRE) if isinstance(n, ast.Import) for a in n.names}
    lus |= {(n.module or "").split(".")[0] for n in ast.walk(_ARBRE) if isinstance(n, ast.ImportFrom)}
    assert lus & a_nous == set()


def test_rien_nest_ecrit_deux_fois():
    """Une copie restée dans `main.py` gagnerait sur l'import, et une correction faite ici ne servirait à rien."""
    def _definis(arbre):
        return {n.name for n in arbre.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))} | {
            x.id for n in arbre.body if isinstance(n, ast.Assign) for x in n.targets if isinstance(x, ast.Name)}
    communs = _definis(_ARBRE) & _definis(ast.parse((API / "main.py").read_text(encoding="utf-8")))
    assert communs == {"logger"}
    assert main.build_cv_pdf is documents.build_cv_pdf


def test_chaque_modele_de_cv_sort_un_pdf_lisible():
    """Un modèle cassé ne se voyait qu'au moment où quelqu'un le choisissait."""
    import pymupdf
    profil = {"identite": {"nom": "Marie Dupont", "email": "marie@exemple.org"}, "resume_profil": "Infirmière",
              "experience": [{"poste": "Infirmière", "organisation": "Hôpital", "missions": ["Triage"]}]}
    for nom in documents._CV_TEMPLATES:
        pdf = documents.build_cv_pdf(profil, "Infirmière", "Résumé", ["Triage"], "graphic", template=nom)
        assert isinstance(pdf, io.BytesIO)
        with pymupdf.open(stream=pdf.getvalue(), filetype="pdf") as d:
            assert "Marie Dupont" in d[0].get_text().replace("\n", " "), nom
