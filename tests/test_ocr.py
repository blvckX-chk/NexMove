"""Deux CV photographiés envoyés en même temps sont lus tous les deux (v4.76).

Constaté le 24/12/2026 : tesseract ouvre un fil par cœur, et deux lectures simultanées se bloquaient
l'une l'autre, sans limite de temps. NexMove tourne avec deux workers.
"""
import io
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import documents
import main


def _page(texte="Technicienne en maintenance"):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1489, 2105), "white")
    for y in range(80, 1900, 60):
        ImageDraw.Draw(img).text((90, y), f"{texte} {y}", fill="black", font_size=34)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def test_chaque_lecture_a_un_seul_fil_et_une_limite_de_temps(monkeypatch):
    vu = []
    monkeypatch.setattr(documents, "_ocr_available", lambda: True)
    monkeypatch.setattr(documents.pytesseract, "image_to_string", lambda img, **k: vu.append(k) or " texte ")
    import pymupdf
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_image(page.rect, stream=_page())
    assert main.extract_text_image(_page()) == main.extract_text_pdf(pdf.tobytes()) == "texte"
    assert len(vu) == 2 and all(0 < k["timeout"] <= 30 for k in vu), "les deux chemins, photo et PDF scanné"
    code = "import os, main; print('fil', os.environ['OMP_THREAD_LIMIT'])"
    env = {k: v for k, v in os.environ.items() if k != "OMP_THREAD_LIMIT"}
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=os.path.dirname(main.__file__), env=env, capture_output=True, text=True, timeout=60)
    assert "fil 1" in r.stdout


def test_une_lecture_bloquee_rend_la_main(monkeypatch):
    def _bloque(img, **k):
        raise RuntimeError("Tesseract process timeout")
    monkeypatch.setattr(documents, "_ocr_available", lambda: True)
    monkeypatch.setattr(documents.pytesseract, "image_to_string", _bloque)
    assert main.extract_text_image(_page()) == ""


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract absent de cette machine")
def test_deux_photos_ensemble(monkeypatch):
    monkeypatch.setattr(documents, "OCR_LANG", "eng")
    image, debut = _page(), time.monotonic()
    with ThreadPoolExecutor(2) as ex:
        lus = list(ex.map(lambda _: main.extract_text_image(image), range(2)))
    assert all("maintenance" in t for t in lus)
    assert time.monotonic() - debut < 20
