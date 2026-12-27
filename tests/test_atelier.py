"""Les fichiers reçus s'ouvrent hors du bot, et un fichier piégé n'atteint ni la base, ni les jetons, ni le réseau (v4.92).

Chaque évasion est essayée pour de vrai : une copie du code où la fonction de lecture exécute ce que ferait un fichier
piégé. Un test qui vérifierait seulement que les verrous sont demandés ne dirait pas qu'ils tiennent.
"""
import asyncio
import io
import os
import pathlib
import shutil
import sys
import time

import pymupdf
import pytest
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import atelier
import documents
import main

API = pathlib.Path(atelier.__file__).parent
pytestmark = pytest.mark.atelier
verrouille = pytest.mark.skipif(not atelier.verrou_du_noyau(), reason="ce noyau n'a pas Landlock")


def _pdf(texte="Marie Dupont, comptable"):
    with pymupdf.open() as d:
        d.new_page().insert_text((72, 72), texte)
        return d.tobytes()


def _lire(f, *a, **k):
    return asyncio.run(atelier.a_part(f, *a, **k))


def test_ce_quil_rend_est_ce_que_rend_la_fonction(tmp_path, monkeypatch):
    b = io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(b, "PNG")
    pdf, photo = _pdf(), b.getvalue()
    assert _lire(documents.lire_pdf, pdf) == ("Marie Dupont, comptable", 0)
    leger = _lire(documents.compress_pdf, pdf, 200)
    assert isinstance(leger, documents.Allege) and leger.octets.startswith(b"%PDF") and leger.texte is True
    pages, total = _lire(documents.pdf_en_images, pdf, 3, jpeg=True)
    assert total == 1 and pages[0].startswith(b"\xff\xd8")
    assert _lire(documents.verifier_fichier, photo, "a.png") is None
    monkeypatch.chdir(tmp_path)                       # le bot range ses fichiers sous un chemin relatif
    pathlib.Path("00.pdf").write_bytes(pdf)
    pathlib.Path("01.img").write_bytes(b"rien")
    fusion, manquants = _lire(documents.assembler_pdf, ["00.pdf", "01.img", "00.pdf"])
    assert fusion.startswith(b"%PDF") and [r for r, _ in manquants] == [2]


def test_un_fichier_illisible_garde_sa_phrase():
    with pytest.raises(documents.Illisible, match="Ce PDF est abîmé"):
        _lire(documents.lire_pdf, b"%PDF-rien")


def test_les_outils_du_bot_passent_par_la(monkeypatch):
    """/fusionner de bout en bout, avec les fichiers là où le bot les range."""
    recu, uid = [], "22901970400"

    async def _remettre(session, nom, data, legende=""):
        recu.append((nom, data))

    async def _dit(session, texte, **k):
        recu.append(texte)
    monkeypatch.setattr(main, "_remettre", _remettre)
    monkeypatch.setattr(main, "deliver_text", _dit)
    s = {"user_id": uid, "tool_mode": "merge", "historique": []}
    main._tool_clear(uid)
    for _ in range(2):
        assert asyncio.run(main._fichier_attendu(s, _pdf(), "a.pdf", ""))
    msg, _ = asyncio.run(main._cmd_terminer(s, "/terminer", "/terminer", ""))
    assert "C'est prêt" in msg and recu[-1][0] == "NexMove_document.pdf"
    with pymupdf.open(stream=recu[-1][1]) as d:
        assert d.page_count == 2


def test_aucun_fichier_recu_ne_souvre_dans_le_bot():
    """Le jour où l'on ajoute un outil, il passe par l'atelier, ou ce test le dit."""
    source = (API / "main.py").read_text(encoding="utf-8")
    for nom in ("lire_pdf", "extract_text_pdf", "extract_text_docx", "extract_text_image", "compress_pdf", "compress_image",
                "assembler_pdf", "split_pdf", "pdf_en_images", "verifier_fichier"):
        assert f"to_thread({nom}" not in source and f" {nom}(" not in source, nom


# ── Le fichier piégé ────────────────────────────────────────────────────────────────────────
@pytest.fixture
def piege(tmp_path, monkeypatch):
    """Rend une fonction qui exécute du code là où un lecteur de fichiers aurait été détourné."""
    faux = tmp_path / "code"
    faux.mkdir()
    for p in API.glob("*.py"):
        shutil.copy(p, faux)
    with open(faux / "documents.py", "a", encoding="utf-8") as f:
        f.write("\n\ndef nature(code):\n    try:\n        return repr(eval(code))\n"
                "    except BaseException as e:\n        return type(e).__name__\n")
    monkeypatch.setattr(atelier, "_ICI", str(faux / "atelier.py"))
    return lambda code: _lire(documents.nature, code)


def test_il_ne_recoit_aucun_secret(piege, monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "jeton-de-test")
    monkeypatch.setenv("FORGE_NEX_API_KEY", "cle-de-test")
    connus = piege("sorted(__import__('os').environ)")
    assert "TELEGRAM" not in connus and "FORGE" not in connus and "PATH" in connus


@verrouille
@pytest.mark.parametrize("code", [
    "open('{base}').read()", "__import__('os').listdir('{dossier}')", "open('/proc/{bot}/environ').read()",
    "open('/proc/{bot}/mem', 'rb').read(1)", "open('{dossier}/neuf', 'w')", "__import__('os').remove('{base}')",
])
def test_il_ne_voit_ni_la_base_ni_le_bot(piege, tmp_path, code):
    base = tmp_path / "sessions.db"
    base.write_text("la base")
    assert piege(code.format(base=base, dossier=tmp_path, bot=os.getpid())) == "PermissionError" and base.exists()


@verrouille
def test_un_programme_quil_lance_reste_enferme(piege, tmp_path):
    base = tmp_path / "sessions.db"
    base.write_text("la base")
    assert "la base" not in piege(f"__import__('subprocess').run(['cat', '{base}'], capture_output=True).stdout")


@pytest.mark.skipif(atelier.verrou_du_noyau() < 4, reason="verrou du réseau : noyau 6.7")
def test_il_na_pas_le_reseau(piege):
    assert piege("__import__('socket').create_connection(('127.0.0.1', 9), 2)") == "PermissionError"


def test_un_fichier_trop_lourd_narrete_que_lui(piege):
    assert piege("len(bytearray(2_000_000_000))") == "MemoryError"
    with pytest.raises(documents.Illisible, match="trop lourd"):
        piege("__import__('os')._exit(9)")


def test_un_fichier_sans_fin_est_arrete(piege, monkeypatch):
    monkeypatch.setattr(atelier, "DELAI_S", 1.5)
    debut = time.monotonic()
    with pytest.raises(documents.Illisible, match="trop lourd"):
        piege("__import__('time').sleep(60)")
    assert time.monotonic() - debut < 10


def test_une_reponse_forgee_ne_sexecute_pas():
    """L'enfant est peut-être compromis : sa réponse est lue comme du texte, jamais comme du code."""
    source = (API / "atelier.py").read_text(encoding="utf-8")
    assert source.count("pickle.load") == 1 and "pickle.load(sys.stdin.buffer)" in source
    for forge in (b"", b"\x00\x00\x00\x05[1,2]", b"\xff\xff\xff\xff{}", b'\x00\x00\x00\x02["'):
        with io.BytesIO(forge) as sortie:
            try:
                etat = atelier._lire_reponse(sortie)[0]
            except (ValueError, TypeError):
                etat = "refusée"
        assert etat != "ok"
