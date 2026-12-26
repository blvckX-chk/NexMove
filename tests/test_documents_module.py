"""Chaque modèle de CV produit un PDF lisible (v4.85). La frontière du module : `test_modules.py`."""
import io
import os
import pathlib
import sys

API = pathlib.Path(__file__).resolve().parent.parent / "api"
sys.path.insert(0, str(API))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import documents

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
