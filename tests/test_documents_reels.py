"""Les documents tels que les gens les envoient : scannés, couchés, protégés, démesurés (v4.88).

Chaque cas a d'abord été essayé sur le code d'avant, le 26/12/2026, et donnait un mauvais résultat sans le dire.
"""
import asyncio
import io
import os
import pathlib
import shutil
import sys
import time
import zipfile

import pytest

API = pathlib.Path(__file__).resolve().parent.parent / "api"
sys.path.insert(0, str(API))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import pymupdf
from PIL import Image

import channels
import documents
import main

ocr = pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract absent de cette machine")


def _photo(l=1400, h=900, exif=1, fmt="JPEG", mode="RGB", couleur="white", bruit=False, **k):
    from PIL import ImageDraw
    img = Image.effect_noise((l, h), 60).convert("RGB") if bruit else Image.new(mode, (l, h), couleur)
    if not bruit:
        for n in range(6):
            ImageDraw.Draw(img).text((60, 60 + n * 110), f"INFIRMIERE DIPLOMEE COTONOU {n}", fill="black", font_size=60)
    if exif == 6:                                        # téléphone tenu couché : pixels tournés, note dans le fichier
        img, note = img.rotate(90, expand=True), Image.Exif()
        note[0x0112] = 6
        k["exif"] = note
    b = io.BytesIO()
    img.save(b, fmt, **k)
    return b.getvalue()


def _pdf(*pages, **enregistrer):
    d = pymupdf.open()
    for p in pages:
        page = d.new_page()
        if isinstance(p, bytes):
            page.insert_image(page.rect, stream=p)
        elif p:
            page.insert_textbox(page.rect + (40, 40, -40, -40), p)
    return d.tobytes(**enregistrer)


PROTEGE = _pdf("Relevé de notes", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="5678")
TEXTE = "Marie Dupont, infirmière diplômée d'État. Expérience : triage aux urgences, vaccination, soins à domicile."


# ── Rien ne prend toute la mémoire du serveur ───────────────────────────

def test_une_page_demesuree_reste_petite_en_memoire():
    """520 octets de PDF demandaient 1,7 Go. Le serveur en a 2."""
    d = pymupdf.open()
    page = d.new_page(width=14000, height=14000)
    for dpi in (72, 150, 216):
        pix = documents._rendu(page, dpi)
        assert pix.width * pix.height <= documents.PIXELS_MAX * 1.01
    a4 = d.new_page()
    assert documents._rendu(a4, 216).width == 1785       # une page normale ne perd rien
    pages, total = documents.pdf_en_images(d.tobytes())
    assert len(pages) == total == 2


def test_une_image_demesuree_est_refusee_avant_detre_decodee():
    """481 Ko de PNG demandaient 1,8 Go."""
    b = io.BytesIO()
    Image.new("1", (9000, 9000)).save(b, "PNG")
    with pytest.raises(documents.Illisible, match="trop grande"):
        documents.compress_image(b.getvalue())
    geante = io.BytesIO()
    Image.new("1", (20000, 20000)).save(geante, "PNG")
    with pytest.raises(documents.Illisible, match="trop grande"):
        documents.verifier_fichier(geante.getvalue())


def test_une_grande_photo_jpeg_passe_en_plus_petit():
    img = documents._ouvre_image(_photo(6000, 4500))
    assert img.width * img.height <= documents.PIXELS_MAX and abs(img.width / img.height - 4 / 3) < 0.01


def test_un_word_piege_ne_se_decompresse_pas():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:document>" + " " * (documents.WORD_MAX_OCTETS + 1) + "</w:document>")
    with pytest.raises(documents.Illisible, match="trop long"):
        documents.extract_text_docx(b.getvalue())


# ── Lire en entier ──────────────────────────────────────────────────────

@ocr
def test_un_pdf_mi_texte_mi_scan_se_lit_en_entier(monkeypatch):
    monkeypatch.setattr(documents, "OCR_LANG", "eng")
    lu = documents.extract_text_pdf(_pdf(TEXTE, _photo()))
    assert "Marie Dupont" in lu and "INFIRMIERE" in lu


def test_les_pages_scannees_laissees_de_cote_sont_comptees(monkeypatch):
    monkeypatch.setattr(documents, "_ocr_available", lambda: True)
    monkeypatch.setattr(documents, "_lire_image", lambda img: "page lue")
    monkeypatch.setattr(documents, "OCR_MAX_PAGES", 2)
    texte, reste = documents.lire_pdf(_pdf(TEXTE, *[_photo(200, 200)] * 5))
    assert texte.count("page lue") == 2 and reste == 3


@ocr
def test_une_photo_couchee_se_lit(monkeypatch):
    monkeypatch.setattr(documents, "OCR_LANG", "eng")
    assert "INFIRMIERE" in documents.extract_text_image(_photo(exif=6))


def _word(remplir) -> bytes:
    from docx import Document
    d = Document()
    remplir(d)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def test_un_cv_word_se_lit_dans_lordre_avec_son_en_tete_et_ses_zones_de_texte():
    from docx.oxml import parse_xml
    ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml" '
          'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:x="urn:x"')
    zone = "<w:txbxContent><w:p><w:r><w:t>Langues : fon</w:t></w:r></w:p></w:txbxContent>"

    def remplir(d):
        d.sections[0].header.paragraphs[0].text = "Marie Dupont · marie@exemple.org"
        d.add_paragraph("Expérience")
        t = d.add_table(1, 3)
        t.rows[0].cells[0].merge(t.rows[0].cells[2]).text = "Hôpital, 2020"
        d.add_paragraph("Formation")
        # Word écrit chaque zone de texte deux fois : la forme récente, et une copie pour les anciens.
        d.paragraphs[0]._p.append(parse_xml(f'<w:r {ns}><mc:AlternateContent><mc:Choice Requires="x"><x:s>{zone}</x:s></mc:Choice>'
                                            f'<mc:Fallback><w:pict><v:textbox>{zone}</v:textbox></w:pict></mc:Fallback></mc:AlternateContent></w:r>'))
        # Un champ à remplir, comme dans les modèles de CV de Word.
        d.element.body.insert(0, parse_xml(f'<w:sdt {ns}><w:sdtContent><w:p><w:pPr><w:tabs><w:tab w:val="left" w:pos="9"/></w:tabs></w:pPr>'
                                           '<w:r><w:t>Infirmière</w:t></w:r></w:p></w:sdtContent></w:sdt>'))
    lignes = documents.extract_text_docx(_word(remplir)).split("\n")
    assert lignes == ["Marie Dupont · marie@exemple.org", "Infirmière", "Langues : fon", "Expérience", "Hôpital, 2020", "Formation"]


@pytest.mark.parametrize("octets, attendu", [(b"\xd0\xcf\x11\xe0" + b"x" * 600, "ancien fichier Word"), (b"PK\x03\x04casse", "ouvrir ce document Word")])
def test_un_word_quon_ne_sait_pas_lire_dit_quoi_faire(octets, attendu):
    with pytest.raises(documents.Illisible, match=attendu):
        documents.extract_text_docx(octets)


@pytest.mark.parametrize("octets, nom, quoi, mime", [
    (b"%PDF-1.7", "photo.jpg", "pdf", ""),                     # le nom ment
    (_photo(50, 50), "document", "image", "image/jpeg"),       # WhatsApp n'a pas donné d'extension
    (_photo(50, 50, fmt="PNG"), "cv.pdf", "image", "image/png"),
    (b"\0\0\0\x18ftypheic\0\0", "IMG_1.JPG", "image", "image/heic"),
    (_word(lambda d: d.add_paragraph("x")), "sans-nom", "word", ""),
    (b"?", "cv.docx", "word", ""), (b"?", "cv.pdf", "pdf", ""), (b"?", "a.webp", "image", "image/webp"),
    (b"?", "tableau.xlsx", "", ""), (b"", "", "", "")])
def test_le_contenu_decide_du_type_avant_le_nom(octets, nom, quoi, mime):
    assert (documents.nature(octets, nom), documents.mime_image(octets, nom)) == (quoi, mime)


# ── Alléger sans abîmer ─────────────────────────────────────────────────

def test_un_cv_allege_garde_son_texte():
    lourd = _pdf(TEXTE, _photo(1654, 2339, bruit=True, quality=95))
    r = documents.compress_pdf(lourd, 400)
    assert r.ko <= 400 < len(lourd) // 1024 and r.texte
    with pymupdf.open(stream=r.octets) as d:
        assert "Marie Dupont" in d[0].get_text() and d.page_count == 2


def test_la_finesse_suit_la_taille_demandee():
    """Viser 2 Mo et rendre 500 Ko, c'est abîmer un scan pour rien."""
    lourd = _pdf(*[_photo(1654, 2339, bruit=True, quality=90)] * 2)
    grand, petit = (documents.compress_pdf(lourd, len(lourd) // 1024 // n).ko for n in (3, 12))
    assert grand > 2 * petit


def test_en_images_seulement_si_la_personne_le_demande(monkeypatch):
    monkeypatch.setattr(documents, "_PALIERS", documents._PALIERS[-1:])
    d = pymupdf.open(stream=_pdf(TEXTE))                       # du texte, et des milliers de traits très clairs
    page = d[0].get_contents()[0]
    traits = b"".join(b"%d %d m %d %d l S\n" % (k * 37 % 590, k * k % 839, k * 83 % 587, k * k * 7 % 841) for k in range(9000))
    d.update_stream(page, d.xref_stream(page) + b"\n1 1 1 RG\n" + traits)
    plan = d.tobytes(deflate=True)
    d.close()
    garde, converti = documents.compress_pdf(plan, 50), documents.compress_pdf(plan, 50, en_images=True)
    assert garde.texte and not converti.texte and converti.ko < garde.ko
    scan = documents.compress_pdf(_pdf(_photo(1654, 2339, bruit=True, quality=95)), 50)
    assert not scan.texte and scan.ko < 200                   # un scan n'a pas de texte à perdre


def test_une_photo_allegee_reste_a_lendroit_et_sur_fond_blanc():
    data, _ = documents.compress_image(_photo(exif=6, quality=100), 40)
    with Image.open(io.BytesIO(data)) as img:
        assert img.width > img.height
    couchee = _photo(exif=6, quality=3)                       # si légère que l'original gagnerait au poids
    with Image.open(io.BytesIO(documents.compress_image(couchee, 5000)[0])) as img:
        assert img.width > img.height
    signature = io.BytesIO()
    Image.effect_noise((900, 500), 60).convert("RGBA").save(signature, "PNG")
    transparente = Image.open(signature)
    transparente.putalpha(0)
    b = io.BytesIO()
    transparente.save(b, "PNG")
    with Image.open(io.BytesIO(documents.compress_image(b.getvalue(), 30)[0])) as img:
        assert min(img.convert("RGB").getpixel((5, 5))) > 250


# ── Assembler et découper ───────────────────────────────────────────────

def test_lassemblage_nomme_ce_qui_manque_et_garde_le_reste(tmp_path):
    fichiers = {"0.pdf": _pdf("un", "deux"), "1.pdf": PROTEGE, "2.pdf": b"pas un pdf", "3.img": _photo(3000, 4000, quality=60)}
    for nom, o in fichiers.items():
        (tmp_path / nom).write_bytes(o)
    data, manquants = documents.assembler_pdf([str(tmp_path / n) for n in fichiers])
    assert [m[0] for m in manquants] == [2, 3] and "mot de passe" in manquants[0][1]
    with pymupdf.open(stream=data) as d:
        assert d.page_count == 3
        assert [round(x) for x in d[2].rect[2:]] == [595, 842]     # une photo tient sur un A4, pas sur 1 m
    with pytest.raises(documents.Illisible, match="mot de passe"):
        documents.assembler_pdf([str(tmp_path / "1.pdf")])


@pytest.mark.parametrize("dit, pages", [("1-3,5", [1, 2, 3, 5]), ("1 à 3 et 5", [1, 2, 3, 5]), ("1 3 5", [1, 3, 5]), ("5-", [5, 6]),
                                        ("les pages 2 et 4", [2, 4]), ("3-1", [1, 2, 3]), ("6,1,6", [6, 1]), ("7-9", []), ("", [])])
def test_les_pages_se_disent_comme_on_parle(dit, pages):
    assert [p + 1 for p in documents._parse_pages(dit, 6)] == pages


def test_une_plage_immense_ne_se_compte_pas():
    debut = time.monotonic()
    assert len(documents._parse_pages("1-99999999999", 6)) == 6
    assert time.monotonic() - debut < 0.1


def test_les_fichiers_abandonnes_sont_effaces(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "_TOOL_DIR", str(tmp_path / "tampon"))
    assert documents.purger_tampon() == 0                       # dossier jamais créé
    for uid in ("ancienne", "recente"):
        assert documents._tool_add_file(uid, b"x", "pdf") == 1
    hier = time.time() - 25 * 3600
    os.utime(documents._tool_dir("ancienne"), (hier, hier))
    assert documents.purger_tampon() == 1
    assert not documents._tool_files("ancienne") and documents._tool_files("recente")
    monkeypatch.setattr(documents, "TAMPON_OCTETS", 10)
    assert documents._tool_add_file("recente", b"y" * 10, "pdf") == -1


# ── La conversation ─────────────────────────────────────────────────────

@pytest.fixture
def bot(tmp_path, monkeypatch):
    """Un canal qui note ce qui part. `recu.refuse` : le canal refuse les fichiers."""
    class Recu(list):
        refuse = False
    recu = Recu()

    async def texte(s, msg, with_menu=False, options=None):
        recu.append(("texte", msg, options))
        return True

    async def fichier(s, nom, data, legende=""):
        if recu.refuse:
            return False
        recu.append(("fichier", nom, data))
        return True
    monkeypatch.setattr(documents, "_TOOL_DIR", str(tmp_path))
    monkeypatch.setattr(main, "deliver_text", texte)
    monkeypatch.setattr(main, "deliver_file", fichier)
    monkeypatch.setattr(main.session_manager, "set", lambda *a: None)
    s = main.session_manager.create_default("doc-1", "1", "test")
    s.update(channel="whatsapp", onboarding_complete=True, etape="TERMINE")

    def envoyer(quoi, nom=None):
        recu.clear()
        if nom is None:
            msg, _ = asyncio.run(main.process_text_message(s, quoi))
            recu.append(("texte", msg, s.pop("_kb_options", None)))
        else:
            asyncio.run(main.process_cv(s, quoi, nom))
        return recu
    envoyer.recu, envoyer.session = recu, s
    return envoyer


def _textes(recu):
    return " ".join(r[1] for r in recu if r[0] == "texte")


def test_un_pdf_protege_se_dit_a_la_reception(bot):
    bot("/fusionner")
    assert "n°1 ajouté" in _textes(bot(_pdf("un"), "a.pdf"))
    refus = _textes(bot(PROTEGE, "b.pdf"))
    assert "mot de passe" in refus and "J'ai toujours 1 fichier." in refus
    assert "n°2 ajoutée" in _textes(bot(_photo(300, 200), "c.jpg"))       # une photo dans une fusion
    recu = bot("/terminer")
    assert recu[0][1] == "NexMove_document.pdf" and "C'est prêt" in _textes(recu)
    with pymupdf.open(stream=recu[0][2]) as d:
        assert d.page_count == 2
    assert not bot.session["tool_mode"] and not documents._tool_files("doc-1")


def test_un_envoi_refuse_ne_dit_pas_cest_pret_et_garde_les_fichiers(bot):
    bot("/fusionner")
    bot(_pdf("un"), "a.pdf")
    bot.recu.refuse = True
    dit = _textes(bot("/terminer"))
    assert "C'est prêt" not in dit and "Tes fichiers sont toujours là" in dit
    bot.recu.refuse = False
    assert "C'est prêt" in _textes(bot("/terminer"))


def test_la_version_en_images_se_propose_puis_se_choisit(bot):
    bot("/compresser 100")
    lourd = _pdf(_photo(1500, 1000, bruit=True, quality=95))
    monde = documents.compress_pdf
    main.compress_pdf = lambda o, c, images=False: documents.Allege(o[:len(o) // 2], 90 if images else 900, not images)
    try:
        recu = bot(lourd, "cv.pdf")
        dit = _textes(recu)
        assert "logiciel de recrutement" in dit and recu[-1][2] == [("🖼️ Version en images", "act:compress_images")]
        assert main._ACT_CMD["compress_images"] == "/compresser images"
        recu = bot("/compresser images")
        assert recu[0][0] == "fichier" and "pages sont devenues des images" in _textes(recu)
    finally:
        main.compress_pdf = monde
    assert not documents._tool_files("doc-1")
    bot.session["compress_attente"] = {"cible": 100, "nom": "cv.pdf"}
    bot("/fusionner")
    bot(_pdf("un"), "a.pdf")                                   # le PDF en attente a laissé la place à une fusion
    assert "Alléger une image" in _textes(bot("/compresser images"))
    assert "Alléger une image" in _textes(bot("/compresser image"))        # sans PDF en attente, c'est une photo


def test_le_fichier_decide_de_loutil(bot):
    """« /compresser » puis une photo répondait par une erreur."""
    bot("/compresser 100")
    assert bot(_photo(1500, 1000, bruit=True, quality=95), "p.jpg")[0][1] == "p_allegee.jpg"
    bot("/compresserimage 60")
    assert "déjà léger" in _textes(bot(_pdf("un"), "a.pdf"))
    bot("/decouper 1-2")
    assert "me faut un *PDF*" in _textes(bot(_photo(100, 100), "p.jpg"))
    bot("/decouper 8")
    assert "a 1 page" in _textes(bot(_pdf("un"), "a.pdf"))
    bot("/extraire")
    assert "Bonjour" in _textes(bot(_word(lambda d: d.add_paragraph("Bonjour")), "a.docx"))


def test_les_pages_partent_une_par_une_sur_whatsapp_et_en_zip_sur_telegram(bot):
    doc = _pdf(*["page"] * 12)
    bot("/enimages")
    recu = bot(doc, "a.pdf")
    noms = [r[1] for r in recu if r[0] == "fichier"]
    assert noms == [f"page_{i:02d}.jpg" for i in range(1, 11)] and "/decouper 11-12" in _textes(recu)
    bot.session["channel"] = "telegram"
    bot("/enimages")
    recu = bot(doc, "a.pdf")
    assert [r[1] for r in recu] == ["pages_png.zip"]
    assert len(zipfile.ZipFile(io.BytesIO(recu[0][2])).namelist()) == 12


def test_un_cv_protege_dit_pourquoi_sans_jargon(bot):
    dit = _textes(bot(PROTEGE, "cv.pdf"))
    assert "protégé par un mot de passe" in dit and "encrypted" not in dit


# ── WhatsApp n'accepte que les types de sa liste ────────────────────────

@pytest.mark.parametrize("nom, mime, genre", [("a.pdf", "application/pdf", "document"), ("texte.txt", "text/plain", "document"),
                                              ("photo.jpg", "image/jpeg", "image"), ("route.png", "image/png", "image")])
def test_whatsapp_recoit_le_bon_type(monkeypatch, nom, mime, genre):
    vus = []

    class Rep:
        status_code, text = 200, "{}"

        @staticmethod
        def json():
            return {"id": "m1"}

    async def poster(url, **k):
        vus.append(k)
        return Rep()
    monkeypatch.setattr(channels, "_poster", poster)
    monkeypatch.setattr(channels, "WHATSAPP_TOKEN", "x")
    monkeypatch.setattr(channels, "WHATSAPP_PHONE_ID", "1")
    assert asyncio.run(channels.wa_document("22900000000", nom, b"x", "légende"))
    assert vus[0]["data"]["type"] == vus[0]["files"]["file"][2] == mime
    message = vus[1]["json"]
    assert message["type"] == genre and message[genre]["id"] == "m1"
    assert ("filename" in message[genre]) == (genre == "document")
