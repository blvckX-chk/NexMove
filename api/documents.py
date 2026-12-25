"""Les documents : lire un CV ou une image, écrire un CV ou une lettre, assembler et alléger des PDF.

Sorti de `main.py` le 25/12/2026, sans changer une ligne de comportement : les 112 documents produits avant et
après sont identiques. Rien ici ne connaît une conversation, un abonnement ni un canal. On reçoit un profil et
des octets, on rend des octets ; l'envoi et les droits restent dans `main.py`.
"""
from __future__ import annotations
import base64
import colorsys
import hashlib
import io
import logging
import os
import re
import shutil
from datetime import datetime, timezone

import pymupdf
from fastapi import HTTPException
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# OCR optionnel (CV scannés / images). Nécessite le binaire tesseract-ocr + pytesseract.
# Import tolérant : si tesseract n'est pas installé, l'app démarre quand même (OCR désactivé).
# Pillow (utile pour l'OCR ET la compression PDF) importé indépendamment de tesseract.
try:
    from PIL import Image
except Exception:
    Image = None
try:
    import pytesseract
except Exception:
    pytesseract = None
_OCR_IMPORTED = bool(pytesseract and Image)

# Export Word (.docx) optionnel · python-docx est pur Python (aucune dépendance système).
try:
    from docx import Document as _DocxDocument
    from docx.shared import Pt as _DocxPt, RGBColor as _DocxRGB
    _DOCX_OK = True
except Exception:
    _DocxDocument = None
    _DOCX_OK = False

logger = logging.getLogger("forge-nex")

OCR_LANG        = os.getenv("OCR_LANG", "fra+eng")   # packs tesseract requis: tesseract-ocr-fra tesseract-ocr-eng
OCR_MAX_PAGES   = int(os.getenv("OCR_MAX_PAGES", "8"))
OCR_ZOOM        = float(os.getenv("OCR_ZOOM", "2.5")) # facteur de rendu (≈216 dpi) pour une meilleure reconnaissance
OCR_DELAI_S     = float(os.getenv("OCR_DELAI_S", "25"))
# Tesseract ouvre un fil par cœur, et deux lectures simultanées se bloquent l'une l'autre. Mesuré le
# 24/12/2026 : deux CV photographiés envoyés ensemble, encore bloqués après trois minutes. À un fil
# chacun, une demi-seconde pour les deux, et une page seule n'est pas plus lente.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

def _ocr_available() -> bool:
    """Vrai si pytesseract est importé ET le binaire tesseract est présent."""
    if not _OCR_IMPORTED:
        return False
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False

# Glyphes « carreau »/cases/symboles parasites que le LLM glisse parfois dans un document
# (case à cocher, puce géométrique, caractère de remplacement) et qui s'affichent comme un petit
# carré dans Word/PDF. On les retire du texte des documents générés (CV, lettre).
_BOX_GLYPHS = "�☐☑☒■□▪▫◻◼◽◾◆◇●○•‣⁃⁌⁍∙◦❖⬛⬜"

# Caractères exotiques (tirets/espaces/guillemets) que la police PDF ne sait pas rendre -> « carreau ».
# On les NORMALISE vers un équivalent ASCII sûr (ex. le « e‑commerce » avec tiret insécable devenait « e■commerce »).
_CHAR_NORMALISE = {
    "‐": "-", "‑": "-", "‒": "-", "―": "-", "−": "-",  # tirets/moins exotiques
    "–": "-", "—": "-",                                              # en/em dash -> tiret simple
    " ": " ", " ": " ", " ": " ", " ": " ", " ": " ", # espaces insécables/fines
    "‘": "'", "’": "'", "‚": "'", "′": "'",                 # apostrophes typographiques
    "“": '"', "”": '"', "„": '"', "″": '"',                 # guillemets anglais
    "…": "...", "\u200b": "", "‌": "", "‍": "", "﻿": "",    # points de suspension / largeur nulle
}

def _sanitize_doc_text(s: str) -> str:
    """Nettoie le texte d'un document généré : normalise les tirets/espaces/guillemets exotiques (cause
    des « carreaux » dans le PDF), retire les glyphes parasites, le caractère de remplacement et les
    caractères de contrôle, sans toucher la ponctuation normale."""
    if not s:
        return s
    out = []
    for ch in str(s):
        if ch in _CHAR_NORMALISE:
            out.append(_CHAR_NORMALISE[ch]); continue
        if ch in _BOX_GLYPHS:
            continue
        # caractères de contrôle (hors \n \t) et zone privée (glyphes « tofu »)
        o = ord(ch)
        if (o < 32 and ch not in "\n\t") or (0xE000 <= o <= 0xF8FF):
            continue
        out.append(ch)
    cleaned = "".join(out)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" +([,.;:!?])", r"\1", cleaned)
    return cleaned.strip()

def _lire_image(img) -> str:
    """Le texte d'une image. Le délai tue une lecture bloquée : sans lui, la personne n'avait jamais
    de réponse, et le serveur gardait un cœur occupé pour rien."""
    return (pytesseract.image_to_string(img, lang=OCR_LANG, timeout=OCR_DELAI_S) or "").strip()


def _ocr_pdf(pdf_bytes: bytes) -> str:
    """OCR de secours pour PDF scannés/images : rend chaque page en image puis tesseract."""
    if not _ocr_available():
        return ""
    parts = []
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        mat = pymupdf.Matrix(OCR_ZOOM, OCR_ZOOM)
        for i, page in enumerate(doc):
            if i >= OCR_MAX_PAGES:
                break
            try:
                pix = page.get_pixmap(matrix=mat, alpha=False)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                if txt := _lire_image(img):
                    parts.append(txt)
            except Exception as pe:
                logger.warning(f"[ocr] page {i} échouée: {pe}")
        doc.close()
    except Exception as e:
        logger.warning(f"[ocr] échec global: {e}")
        return ""
    out = "\n".join(parts).strip()
    if out:
        logger.info(f"[ocr] {len(out)} caractères extraits (lang={OCR_LANG})")
    return out

def extract_text_pdf(pdf_bytes: bytes) -> str:
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        text = "\n".join(p.get_text("text") for p in doc if p.get_text("text").strip())
        doc.close()
        text = text.strip()
    except Exception as e:
        # `from e` : la cause d'origine reste dans la trace du serveur. Sans elle, le
        # journal ne montre que le 422 et on ne sait plus POURQUOI le PDF a résisté.
        raise HTTPException(422, f"Lecture PDF impossible: {e}") from e
    # PDF scanné / image : le texte embarqué est vide ou trop court -> bascule OCR
    if len(text) < 50:
        ocr_text = _ocr_pdf(pdf_bytes)
        if len(ocr_text) > len(text):
            return ocr_text
    return text

def extract_text_docx(data: bytes) -> str:
    """Extraction texte d'un .docx (python-docx)."""
    if not _DocxDocument:
        raise HTTPException(422, "Lecture DOCX indisponible sur ce serveur.")
    try:
        d = _DocxDocument(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs if p.text and p.text.strip()]
        for tbl in d.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    if cell.text and cell.text.strip():
                        parts.append(cell.text)
        return "\n".join(parts).strip()
    except Exception as e:
        raise HTTPException(422, f"Lecture DOCX impossible: {e}") from e

def extract_text_image(img_bytes: bytes) -> str:
    """OCR d'une image (JPG/PNG/HEIC…) via tesseract."""
    if not _ocr_available():
        return ""
    try:
        img = Image.open(io.BytesIO(img_bytes))
        if img.mode != "RGB":
            img = img.convert("RGB")
        return _lire_image(img)
    except Exception as e:
        logger.warning(f"[img-ocr] {e}")
        return ""

# (analyze_cv_image_vision : voir llm.py · PR-B)

def pdf_to_b64(buf: io.BytesIO) -> str:
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()

def _parse_pages(spec: str, n: int) -> list:
    """« 1-3,5,8 » (1-indexé) -> indices 0-indexés valides et ordonnés."""
    out = []
    for part in str(spec or "").replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            try:
                a, b = part.split("-", 1)
                a = int(a); b = int(b)
            except (TypeError, ValueError):
                continue
            for p in range(min(a, b), max(a, b) + 1):
                if 1 <= p <= n:
                    out.append(p - 1)
        else:
            try:
                p = int(part)
                if 1 <= p <= n:
                    out.append(p - 1)
            except (TypeError, ValueError):
                continue
    seen = set(); res = []
    for i in out:
        if i not in seen:
            seen.add(i); res.append(i)
    return res

def merge_pdfs(paths: list) -> bytes:
    out = pymupdf.open()
    for p in paths:
        try:
            src = pymupdf.open(p); out.insert_pdf(src); src.close()
        except Exception as e:
            logger.warning(f"[merge] {p}: {e}")
    data = out.tobytes(garbage=4, deflate=True); out.close()
    return data

def images_to_pdf(paths: list) -> bytes:
    out = pymupdf.open()
    for p in paths:
        try:
            im = pymupdf.open(p)
            pdfbytes = im.convert_to_pdf(); im.close()
            src = pymupdf.open("pdf", pdfbytes); out.insert_pdf(src); src.close()
        except Exception as e:
            logger.warning(f"[img2pdf] {p}: {e}")
    data = out.tobytes(garbage=4, deflate=True); out.close()
    return data

def split_pdf(pdf_bytes: bytes, spec: str) -> bytes:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    idx = _parse_pages(spec, doc.page_count)
    out = pymupdf.open()
    for i in idx:
        out.insert_pdf(doc, from_page=i, to_page=i)
    data = out.tobytes(garbage=4, deflate=True); out.close(); doc.close()
    return data

# --- Tampon de fichiers sur disque (fusion PDF / images->PDF), volume ./data persistant ---
_TOOL_DIR = "data/tmp"

def _tool_dir(uid) -> str:
    return os.path.join(_TOOL_DIR, hashlib.sha1(str(uid).encode(), usedforsecurity=False).hexdigest()[:16])

def _tool_add_file(uid, data: bytes, ext: str) -> int:
    d = _tool_dir(uid); os.makedirs(d, exist_ok=True)
    n = len(os.listdir(d))
    if n >= 15:
        return -1
    with open(os.path.join(d, f"{n:02d}.{ext}"), "wb") as f:
        f.write(data)
    return n + 1

def _tool_files(uid) -> list:
    d = _tool_dir(uid)
    return [os.path.join(d, f) for f in sorted(os.listdir(d))] if os.path.isdir(d) else []

def _tool_clear(uid):
    shutil.rmtree(_tool_dir(uid), ignore_errors=True)

def compress_pdf(pdf_bytes: bytes, target_kb: int = 2000) -> tuple:
    """Compresse un PDF sous ~target_kb. 1) reconstruction lossless (nettoyage/deflate).
    2) si toujours trop lourd et Pillow dispo, rendu des pages en JPEG à DPI décroissant.
    Renvoie (bytes, taille_ko_finale)."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        best = doc.tobytes(garbage=4, deflate=True, clean=True, deflate_images=True, deflate_fonts=True)
    except Exception:
        best = pdf_bytes
    target = max(50, target_kb) * 1024
    if len(best) <= target or Image is None:
        doc.close()
        return best, len(best) // 1024
    for dpi, q in ((150, 75), (120, 70), (96, 65), (72, 55)):
        try:
            nd = pymupdf.open()
            for page in doc:
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                b = io.BytesIO(); img.save(b, format="JPEG", quality=q, optimize=True)
                npage = nd.new_page(width=page.rect.width, height=page.rect.height)
                npage.insert_image(page.rect, stream=b.getvalue())
            cand = nd.tobytes(garbage=4, deflate=True)
            nd.close()
            if len(cand) < len(best):
                best = cand
            if len(best) <= target:
                break
        except Exception as e:
            logger.warning(f"[compress] dpi={dpi}: {e}")
            break
    doc.close()
    return best, len(best) // 1024

def compress_image(data: bytes, target_kb: int = 300) -> tuple:
    """Allège une image (qualité JPEG + redimensionnement) pour viser ~target_kb. Renvoie (bytes, kb)."""
    if Image is None:
        return data, len(data) // 1024
    img = Image.open(io.BytesIO(data))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    target = max(30, target_kb) * 1024
    w, h = img.size
    best = data
    for scale, q in ((1.0, 80), (1.0, 65), (0.8, 65), (0.65, 60), (0.5, 55), (0.4, 50)):
        im2 = img if scale == 1.0 else img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
        b = io.BytesIO(); im2.save(b, format="JPEG", quality=q, optimize=True)
        cand = b.getvalue()
        if len(cand) < len(best):
            best = cand
        if len(best) <= target:
            break
    return best, len(best) // 1024

def pdf_to_images_zip(pdf_bytes: bytes, dpi: int = 150, max_pages: int = 30) -> bytes:
    """Rend chaque page d'un PDF en PNG et renvoie un ZIP (1 PNG par page)."""
    import zipfile
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    buf = io.BytesIO()
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for i, page in enumerate(doc):
                if i >= max_pages:
                    break
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                z.writestr(f"page_{i+1:02d}.png", pix.tobytes("png"))
    finally:
        doc.close()
    return buf.getvalue()

def _anonymize_profil(profil: dict) -> dict:
    """Copie du profil avec nom + coordonnées masqués (candidature à l'aveugle / CVthèque)."""
    import copy
    p = copy.deepcopy(profil or {})
    idt = p.get("identite") or {}
    idt.update({"nom": "Candidat", "email": "", "telephone": "", "localisation": ""})
    p["identite"] = idt
    return p

def _condense_profil(profil: dict) -> dict:
    """Copie allégée du profil pour un CV synthétique (≈1 page)."""
    import copy
    p = copy.deepcopy(profil or {})
    p["formation"] = (p.get("formation") or [])[:2]
    exps = (p.get("experience") or [])[:3]
    for e in exps:
        if isinstance(e, dict) and isinstance(e.get("missions"), list):
            e["missions"] = e["missions"][:2]
    p["experience"] = exps
    comp = p.get("competences") or {}
    for k in ("techniques", "outils", "soft_skills"):
        if isinstance(comp.get(k), list):
            comp[k] = comp[k][:8]
    p["competences"] = comp
    if p.get("resume_profil"):
        p["resume_profil"] = str(p["resume_profil"])[:300]
    return p

BLEU = HexColor("#1a237e")
GRIS = HexColor("#546e7a")
NOIR = HexColor("#111418")
_WM_GREY = HexColor("#c9ced6")

def _draw_wm_footer(canvas, doc):
    """Mention NexMove discrète en PIED de page, uniquement. Utilisé pour le CV ATS et les
    lettres : une grille diagonale de texte polluerait l'extraction par les robots de tri (ATS),
    ce qui DÉGRADERAIT justement le CV « lisible par les machines ». Ici, une seule ligne en bas,
    après le contenu, ne gêne pas le parsing."""
    canvas.saveState()
    try:
        w, _h = A4
        canvas.setFont("Helvetica-Oblique", 8)
        canvas.setFillColor(GRIS)
        canvas.setFillAlpha(0.95)
        canvas.drawCentredString(w / 2, 0.75 * cm,
                                 "— Généré gratuitement avec NexMove · passe en Premium pour retirer ce filigrane —")
    except Exception as e:
        logger.warning(f"[filigrane] pied de page : {e}")
    finally:
        canvas.restoreState()

def _draw_watermark(canvas, doc):
    """Filigrane NexMove VISUEL (grille diagonale) + pied de page. Réservé aux documents
    destinés à l'ŒIL HUMAIN (CV graphique) — JAMAIS au CV ATS (cf. _draw_wm_footer)."""
    canvas.saveState()
    try:
        w, h = A4
        canvas.setFont("Helvetica-Bold", 30)
        canvas.setFillColor(_WM_GREY)
        canvas.setFillAlpha(0.22)
        # Grille diagonale de « NexMove »
        canvas.translate(w / 2, h / 2)
        canvas.rotate(35)
        step = 150
        for yy in range(-int(h), int(h), step):
            for xx in range(-int(w), int(w), 230):
                canvas.drawCentredString(xx, yy, "NexMove")
    except Exception as e:
        logger.warning(f"[filigrane] fond : {e}")
    finally:
        canvas.restoreState()
    _draw_wm_footer(canvas, doc)

def _pdf_build(doc, els, watermark: bool, footer_only: bool = False):
    """Construit le PDF. watermark=True -> filigrane sur toutes les pages.
    footer_only=True -> seulement la mention en pied (pour l'ATS/les lettres, sans polluer le texte)."""
    if not watermark:
        doc.build(els)
        return
    fn = _draw_wm_footer if footer_only else _draw_watermark
    doc.build(els, onFirstPage=fn, onLaterPages=fn)

# ══════════════════════════════════════════════════════════════════════════════════════════
# MODÈLES DE CV GRAPHIQUES · refondu le 18/12/2026
#
# Il y en avait dix, écrits un par un. En passant à cinquante, les écrire un par un aurait
# donné cinquante lignes qui divergent — on a vu ce que ça donne quatre fois cette semaine.
# Ils sont donc ENGENDRÉS : une palette, des mises en page, et la combinaison des deux.
#
# CE QUE LA MESURE A TROUVÉ DANS L'EXISTANT
# Le modèle « Teal » (#0D9488) avait un contraste de 3,74 sur blanc, sous le seuil lisible
# de 4,5 (WCAG AA). Sur la mise en page « bandeau », c'est le NOM DU CANDIDAT qui s'écrit
# dans cette couleur. Il partait comme ça depuis le début, et personne ne pouvait le voir à
# l'œil : 3,74 et 4,5 se ressemblent sur un écran neuf, pas sur un CV imprimé.
#
# LA CONTRAINTE, ET POURQUOI UNE SEULE SUFFIT
# L'accent sert de DEUX façons : texte blanc POSÉ dessus (bannière, sidebar), et texte de
# cette couleur SUR blanc (bandeau, centré, minimal). Le rapport de contraste étant
# symétrique, la même exigence — ≥ 4,5 contre le blanc — couvre les deux usages.
#
# L'AUTRE ÉVENTUALITÉ : L'ENCRE
# Beaucoup de CV s'impriment ici dans un cybercafé, sur une imprimante fatiguée. Une bannière
# pleine teinte en quasi-noir sort baveuse et coûte cher. Les accents les plus sombres sont
# donc exclus des mises en page À FOND PLEIN, et proposés uniquement là où la couleur ne sert
# qu'au trait et au titre. Ce n'est pas un détail esthétique : c'est un CV refusé à l'impression.
# ══════════════════════════════════════════════════════════════════════════════════════════

def _contraste_sur_blanc(hexa: str) -> float:
    """Rapport de contraste WCAG entre cette couleur et le blanc. 4,5 = seuil de lisibilité."""
    h = str(hexa or "").lstrip("#")
    try:
        canaux = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    except Exception:
        return 0.0
    lin = [(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in canaux]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return round(1.05 / (lum + 0.05), 2)


CV_CONTRASTE_MIN = 4.5       # WCAG AA pour du texte — en dessous, on ne propose pas
CV_ENCRE_LOURDE = 14.0       # au-delà, pas de fond plein : l'impression bave et coûte

# Treize accents, choisis pour être DISTINGUABLES les uns des autres (teintes réparties),
# tous mesurés. « petrole » remplace l'ancien « teal », trop clair.
_CV_ACCENTS = {
    "nuit":      ("#0B1326", "Nuit"),        # l'encre de la marque
    "marine":    ("#1A237E", "Marine"),
    "indigo":    ("#3730A3", "Indigo"),
    "petrole":   ("#155E75", "Pétrole"),
    "emeraude":  ("#0F766E", "Émeraude"),
    "foret":     ("#166534", "Forêt"),
    "sauge":     ("#3F6212", "Sauge"),
    "terre":     ("#92400E", "Terre"),
    "brique":    ("#9A3412", "Brique"),
    "bordeaux":  ("#7F1D1D", "Bordeaux"),
    "prune":     ("#6B21A8", "Prune"),
    "ardoise":   ("#334155", "Ardoise"),
    "encre":     ("#111418", "Encre"),
}

# `fond_plein` : la couleur couvre une large surface imprimée (bannière, colonne latérale).
_CV_LAYOUTS = {
    "banniere": ("Bannière", "Helvetica",    True),
    "sidebar":  ("Colonne",  "Helvetica",    True),
    "bandeau":  ("Bandeau",  "Helvetica",    False),
    "minimal":  ("Minimal",  "Helvetica",    False),
    "centre":   ("Centré",   "Times-Roman",  False),
}


def _engendre_cv_templates() -> dict:
    """Croise les mises en page et la palette, en écartant ce qui ne doit pas être proposé."""
    out = {}
    for lay, (lab_l, police, fond_plein) in _CV_LAYOUTS.items():
        for acc, (hexa, lab_a) in _CV_ACCENTS.items():
            if _contraste_sur_blanc(hexa) < CV_CONTRASTE_MIN:
                continue                       # illisible : on ne le propose pas du tout
            if fond_plein and _contraste_sur_blanc(hexa) > CV_ENCRE_LOURDE:
                continue                       # fond plein quasi noir : refusé à l'impression
            out[f"{lay}-{acc}"] = {"label": f"{lab_l} {lab_a}", "accent": hexa,
                                   "layout": lay, "font": police}
    return out


_CV_TEMPLATES = _engendre_cv_templates()
_CV_TEMPLATE_DEFAULT = "banniere-marine"

# Les dix noms d'origine restent valides : quelqu'un les a mémorisés, ou les a notés quelque
# part. On ne casse jamais ce qu'un utilisateur a appris — on le fait pointer au bon endroit.
# « teal » menait à un accent sous le seuil : il mène maintenant au pétrole, le plus proche
# qui soit lisible.
_CV_ALIAS = {
    "moderne-bleu": "banniere-marine",   "emeraude": "banniere-emeraude",
    "bordeaux": "banniere-bordeaux",     "corporate-ardoise": "bandeau-ardoise",
    "teal": "bandeau-petrole",           "indigo-minimal": "minimal-indigo",
    "noir-minimal": "minimal-encre",     "elegant": "centre-terre",
    "sidebar-marine": "sidebar-marine",  "sidebar-anthracite": "sidebar-ardoise",
}

def _resolve_cv_template(name) -> dict:
    # Un modèle fabriqué à la demande arrive déjà sous forme de dictionnaire : on le rend tel
    # quel, sinon la couleur demandée serait silencieusement remplacée par celle du défaut.
    if isinstance(name, dict) and name.get("accent"):
        return name
    key = (name or "").strip().lower().replace(" ", "-").replace("é", "e").replace("è", "e")
    key = _CV_ALIAS.get(key, key)
    if key in _CV_TEMPLATES:
        return _CV_TEMPLATES[key]
    # Nom partiel : « marine » seul, ou « bannière » seule. On rend le premier qui colle,
    # plutôt que de retomber muettement sur le défaut — quelqu'un qui tape « prune » veut
    # du prune, pas du marine.
    for k in _CV_TEMPLATES:
        if key and (k.startswith(key) or k.endswith(key)):
            return _CV_TEMPLATES[k]
    return _CV_TEMPLATES[_CV_TEMPLATE_DEFAULT]

# ══════════════════════════════════════════════════════════════════════════════════════
# MODÈLES DE CV À LA DEMANDE · « un CV sobre en bleu marine, avec une colonne à gauche »
# ══════════════════════════════════════════════════════════════════════════════════════
# Demandé par le Propriétaire : fabriquer le modèle d'après la DESCRIPTION, pas seulement
# le choisir dans une liste. Les 61 modèles couvrent les demandes courantes ; ce qui manquait,
# c'est la couleur que la palette n'a pas (« turquoise », « doré », « rose ») et le fait de
# comprendre une phrase plutôt qu'un nom de modèle.
#
# LA RÈGLE QUI TIENT TOUT : on honore la demande, ou on dit exactement en quoi on s'en est
# écarté. Rendre du marine à quelqu'un qui a demandé du turquoise, sans rien dire, c'est lui
# faire croire qu'il a choisi. Et une couleur trop claire pour être lue reste refusée — mais
# on la FONCE au lieu de la remplacer, parce que l'intention de couleur est respectable.
_CV_MOTS_FORME = {
    "colonne": "sidebar", "colonnes": "sidebar", "laterale": "sidebar", "latéral": "sidebar",
    "laterale-gauche": "sidebar", "barre": "sidebar", "sidebar": "sidebar", "deux": "sidebar",
    "banniere": "banniere", "bannière": "banniere", "bandeau-plein": "banniere",
    "entete": "banniere", "en-tete": "banniere", "entête": "banniere", "header": "banniere",
    "bandeau": "bandeau", "filet": "bandeau", "trait": "bandeau", "ligne": "bandeau",
    "minimal": "minimal", "minimaliste": "minimal", "epure": "minimal", "épuré": "minimal",
    "simple": "minimal", "depouille": "minimal", "dépouillé": "minimal", "clean": "minimal",
    "centre": "centre", "centré": "centre", "symetrique": "centre", "symétrique": "centre",
    "classique": "centre", "academique": "centre", "académique": "centre", "serif": "centre",
}
# Les mots d'AMBIANCE n'imposent rien : ils ne servent que si la forme n'est pas dite.
_CV_MOTS_AMBIANCE = {
    "sobre": ("minimal", "ardoise"), "discret": ("minimal", "ardoise"),
    "professionnel": ("bandeau", "marine"), "corporate": ("bandeau", "ardoise"),
    "moderne": ("banniere", "indigo"), "dynamique": ("banniere", "petrole"),
    "elegant": ("centre", "terre"), "élégant": ("centre", "terre"),
    "chaleureux": ("bandeau", "terre"), "creatif": ("banniere", "prune"),
    "créatif": ("banniere", "prune"), "serieux": ("minimal", "encre"),
    "sérieux": ("minimal", "encre"), "neutre": ("minimal", "ardoise"),
}
# Les couleurs qu'on sait nommer. Celles de la palette pointent vers elle ; les autres sont
# fabriquées, puis corrigées pour l'impression si besoin.
_CV_MOTS_COULEUR = {
    "marine": "#1A237E", "bleu": "#1A237E", "bleu-marine": "#1A237E", "nuit": "#0B1326",
    "bleu-nuit": "#0B1326", "indigo": "#3730A3", "petrole": "#155E75", "pétrole": "#155E75",
    "canard": "#155E75", "turquoise": "#0D9488", "cyan": "#0E7490", "azur": "#1D4ED8",
    "emeraude": "#0F766E", "émeraude": "#0F766E", "vert": "#166534", "foret": "#166534",
    "forêt": "#166534", "sauge": "#3F6212", "olive": "#3F6212", "kaki": "#3F6212",
    "terre": "#92400E", "ocre": "#92400E", "marron": "#78350F", "brun": "#78350F",
    "brique": "#9A3412", "orange": "#9A3412", "rouge": "#991B1B", "bordeaux": "#7F1D1D",
    "grenat": "#7F1D1D", "prune": "#6B21A8", "violet": "#6B21A8", "mauve": "#6B21A8",
    "rose": "#9D174D", "fuchsia": "#9D174D", "magenta": "#9D174D",
    "ardoise": "#334155", "gris": "#334155", "anthracite": "#1F2937", "acier": "#334155",
    "encre": "#111418", "noir": "#111418", "dore": "#854D0E", "doré": "#854D0E",
    "or": "#854D0E", "moutarde": "#854D0E", "jaune": "#854D0E",
}

# Mots de liaison d'une description : ni une forme, ni une couleur, et surtout pas une erreur.
_CV_VIDES = frozenset("""avec sans dans pour quelque chose style modele modèle genre plutot
plutôt graphique design cv curriculum vitae fait fais veux voudrais aimerais peux tape merci
gauche droite haut bas cote côté couleur couleurs joli jolie beau belle truc version svp
grand grande grands grandes petit petite large larges fine fines epais épais epaisse épaisse
leger léger legere légère fonce foncé foncee foncée clair claire tres très assez """.split())

def _hex_vers_hls(hexa: str) -> tuple:
    h = str(hexa or "").lstrip("#")
    r, v, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, v, b)

def _hls_vers_hex(t: float, lum: float, sat: float) -> str:
    r, v, b = colorsys.hls_to_rgb(t, max(0.0, min(1.0, lum)), sat)
    return "#%02X%02X%02X" % (round(r * 255), round(v * 255), round(b * 255))

def _ajuste_pour_impression(hexa: str, fond_plein: bool) -> tuple:
    """Rend (couleur, note). La TEINTE est conservée ; seule la clarté bouge.

    Deux contraintes, toutes deux mesurées, jamais jugées à l'œil :
      • contraste ≥ 4,5 sur blanc, sinon le texte de cette couleur est illisible une fois
        imprimé puis photocopié — et sur certaines mises en page, c'est le NOM du candidat ;
      • sur un fond plein (bannière, colonne), pas plus de 14 : une grande surface en
        quasi-noir sort baveuse, vide une cartouche, et se fait parfois refuser au tirage.
    """
    teinte, lum, sat = _hex_vers_hls(hexa)
    couleur, note = hexa, ""
    # Trop claire pour être lue : on fonce, par pas de 2 %, jusqu'au seuil.
    for _ in range(50):
        if _contraste_sur_blanc(couleur) >= CV_CONTRASTE_MIN:
            break
        lum -= 0.02
        couleur = _hls_vers_hex(teinte, lum, sat)
        note = "foncée"
    if fond_plein:
        for _ in range(50):
            if _contraste_sur_blanc(couleur) <= CV_ENCRE_LOURDE:
                break
            lum += 0.02
            couleur = _hls_vers_hex(teinte, lum, sat)
            note = "éclaircie"
    return couleur, note

def _cv_depuis_description(desc: str) -> tuple:
    """Fabrique un modèle à partir d'une phrase. Rend (modèle, notes, mots_non_compris).

    `modèle` vaut None quand RIEN n'a été reconnu : on ne rend pas le modèle par défaut en
    silence, on dit quels mots fonctionnent. Une personne qui croit avoir choisi est plus mal
    servie qu'une personne à qui on dit qu'on n'a pas compris.
    """
    brut = str(desc or "").strip().lower()
    mots = [m for m in re.split(r"[^0-9a-zà-ÿ-]+", brut) if m]
    forme = couleur = nom_couleur = ""
    ambiance = ()
    inconnus = []
    for m in mots:
        nu = m.replace("é", "e").replace("è", "e").replace("ê", "e")
        if not forme and (m in _CV_MOTS_FORME or nu in _CV_MOTS_FORME):
            forme = _CV_MOTS_FORME.get(m) or _CV_MOTS_FORME[nu]
        elif m in _CV_MOTS_COULEUR or nu in _CV_MOTS_COULEUR:
            # « bleu marine » : deux mots, une seule couleur. Le second n'est pas une erreur —
            # le plus précis gagne, et on ne le compte jamais comme incompris.
            if not couleur or m in _CV_ACCENTS or nu in _CV_ACCENTS:
                couleur = _CV_MOTS_COULEUR.get(m) or _CV_MOTS_COULEUR[nu]
                nom_couleur = m
        elif m in _CV_MOTS_FORME or nu in _CV_MOTS_FORME:
            pass                      # forme déjà choisie : un synonyme n'est pas une erreur
        elif not ambiance and (m in _CV_MOTS_AMBIANCE or nu in _CV_MOTS_AMBIANCE):
            ambiance = _CV_MOTS_AMBIANCE.get(m) or _CV_MOTS_AMBIANCE[nu]
        elif len(m) >= 4 and m not in _CV_VIDES:
            inconnus.append(m)
    if not (forme or couleur or ambiance):
        return None, [], inconnus
    if ambiance:
        forme = forme or ambiance[0]
        if not couleur:
            couleur, nom_couleur = _CV_ACCENTS[ambiance[1]][0], _CV_ACCENTS[ambiance[1]][1].lower()
    forme = forme or _CV_TEMPLATES[_CV_TEMPLATE_DEFAULT]["layout"]
    par_defaut = not couleur
    if not couleur:
        couleur, nom_couleur = _CV_ACCENTS["marine"]
        nom_couleur = nom_couleur.lower()
    lab_forme, police, fond_plein = _CV_LAYOUTS[forme]
    ajustee, note = _ajuste_pour_impression(couleur, fond_plein)
    notes = []
    if note == "foncée":
        notes.append(f"j'ai **foncé** le {nom_couleur} : tel quel, il passait sous le seuil de "
                     "lisibilité une fois imprimé — et sur cette mise en page, c'est ton *nom* "
                     "qui s'écrit dans cette couleur")
    elif note == "éclaircie":
        notes.append(f"j'ai **éclairci** le {nom_couleur} : une grande surface en quasi-noir "
                     "sort baveuse à l'impression et vide une cartouche")
    if par_defaut:
        notes.append("tu n'as pas dit de couleur : j'ai pris le **marine**, et `/cv modeles` "
                     "donne les douze autres")
    cle = next((k for k, v in _CV_TEMPLATES.items()
                if v["layout"] == forme and v["accent"].upper() == ajustee.upper()), "")
    if cle:
        tpl = dict(_CV_TEMPLATES[cle])
    else:
        suffixe = " ajusté" if note else ""
        tpl = {"label": f"{lab_forme} {nom_couleur.capitalize()}{suffixe}", "accent": ajustee,
               "layout": forme, "font": police, "_sur_mesure": True}
    return tpl, notes, inconnus

def _cv_experience_blocks(experience, s_body, s_bullet):
    out = []
    for exp in (experience or [])[:4]:
        _poste = _sanitize_doc_text(exp.get('poste', '')); _org = _sanitize_doc_text(exp.get('organisation', ''))
        out.append(Paragraph(f"<b>{_xml(_poste)}</b> · {_xml(_org)}", s_body))
        for m in exp.get("missions", [])[:4]:
            m = _sanitize_doc_text(m)
            if m:
                out.append(Paragraph("• " + _xml(m), s_bullet))
        out.append(Spacer(1, 4))
    return out

def build_cv_pdf(profil: dict, titre: str, resume: str, competences: list, style: str = "ats",
                 watermark: bool = False, template: str | dict | None = None) -> io.BytesIO:
    """style='ats' : sobre, noir, une colonne -> lisible par les robots de tri (ATS).
    style='graphic' : modèle graphique — une clé de _CV_TEMPLATES, ou un modèle fabriqué à la
    demande (dictionnaire), passé dans `template`."""
    titre = _sanitize_doc_text(titre); resume = _sanitize_doc_text(resume)
    competences = [_sanitize_doc_text(c) for c in (competences or []) if _sanitize_doc_text(c)]
    graphic = (style == "graphic")
    tpl = _resolve_cv_template(template) if graphic else None
    accent = HexColor(tpl["accent"]) if graphic else NOIR
    base_font = (tpl["font"] if graphic else "Helvetica")
    bold_font = "Times-Bold" if base_font == "Times-Roman" else "Helvetica-Bold"
    layout = tpl["layout"] if graphic else "ats"
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.6*cm, rightMargin=1.6*cm,
                            topMargin=(0.9 if graphic else 1.5)*cm, bottomMargin=1.4*cm)
    s_sec = ParagraphStyle("se", fontSize=11, textColor=accent, fontName=bold_font, spaceBefore=11, spaceAfter=4)
    s_body = ParagraphStyle("b", fontSize=9.6, textColor=NOIR, fontName=base_font, spaceAfter=3, leading=13)
    s_bullet = ParagraphStyle("bu", fontSize=9.6, textColor=NOIR, fontName=base_font, spaceAfter=2, leftIndent=12)
    identite = profil.get("identite", {})
    formation = profil.get("formation", [])
    experience = profil.get("experience", [])
    contacts = [x for x in [identite.get("email"), identite.get("telephone"), identite.get("localisation")] if x]
    nom = identite.get("nom", "Candidat")

    def _section(title):
        return Paragraph(title, s_sec)
    def _sec_profil():
        return [_section("PROFIL"), Paragraph(_xml(resume), s_body)] if resume else []
    def _sec_comp():
        return [_section("COMPÉTENCES"), Paragraph(_xml(" · ".join(competences[:16])), s_body)] if competences else []
    def _sec_exp():
        return ([_section("EXPÉRIENCE")] + _cv_experience_blocks(experience, s_body, s_bullet)) if experience else []
    def _sec_form():
        if not formation:
            return []
        out = [_section("FORMATION")]
        for f in formation[:3]:
            _dip = _sanitize_doc_text(f.get('diplome', '')); _etab = _sanitize_doc_text(f.get('etablissement', ''))
            out.append(Paragraph(f"<b>{_xml(_dip)}</b> · {_xml(_etab)}", s_body))
        return out

    els = []
    WHITE = HexColor("#ffffff")
    if layout == "sidebar":
        # Colonne gauche colorée (identité + compétences), colonne droite (profil/exp/formation).
        s_nw = ParagraphStyle("nw", fontSize=17, leading=21, textColor=WHITE, fontName=bold_font, spaceAfter=4)
        s_sw = ParagraphStyle("sw", fontSize=9.5, leading=13, textColor=HexColor("#e5e7eb"), fontName=base_font, spaceAfter=2)
        s_secw = ParagraphStyle("scw", fontSize=10, textColor=WHITE, fontName=bold_font, spaceBefore=10, spaceAfter=3)
        left = [Paragraph(_xml(nom), s_nw)]
        if titre:
            left.append(Paragraph(_xml(titre), s_sw))
        if contacts:
            left.append(Spacer(1, 6))
            for c in contacts:
                left.append(Paragraph(_xml(c), s_sw))
        if competences:
            left.append(Paragraph("COMPÉTENCES", s_secw))
            for c in competences[:12]:
                left.append(Paragraph("• " + _xml(c), s_sw))
        right = _sec_profil() + _sec_exp() + _sec_form()
        lw = doc.width * 0.34
        t = Table([[left, right]], colWidths=[lw, doc.width - lw])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), accent),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (0, 0), 12), ("RIGHTPADDING", (0, 0), (0, 0), 12),
                               ("TOPPADDING", (0, 0), (0, 0), 16), ("BOTTOMPADDING", (0, 0), (0, 0), 16),
                               ("LEFTPADDING", (1, 0), (1, 0), 16), ("RIGHTPADDING", (1, 0), (1, 0), 4),
                               ("TOPPADDING", (1, 0), (1, 0), 14)]))
        els.append(t)
    else:
        if layout == "banniere":
            s_nw = ParagraphStyle("nw", fontSize=21, leading=25, textColor=WHITE, fontName=bold_font)
            s_sw = ParagraphStyle("sw", fontSize=10.5, leading=14, textColor=HexColor("#eef1ff"), fontName=base_font)
            inner = [Paragraph(_xml(nom), s_nw)]
            if titre: inner.append(Paragraph(_xml(titre), s_sw))
            if contacts: inner.append(Paragraph(_xml(" · ".join(contacts)), s_sw))
            band = Table([[inner]], colWidths=[doc.width])
            band.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), accent),
                                      ("LEFTPADDING", (0, 0), (-1, -1), 16), ("RIGHTPADDING", (0, 0), (-1, -1), 16),
                                      ("TOPPADDING", (0, 0), (-1, -1), 15), ("BOTTOMPADDING", (0, 0), (-1, -1), 15)]))
            els += [band, Spacer(1, 12)]
        elif layout == "bandeau":
            bar = Table([[""]], colWidths=[doc.width], rowHeights=[6])
            bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), accent)]))
            s_nom = ParagraphStyle("n", fontSize=20, leading=24, textColor=accent, fontName=bold_font, spaceBefore=8, spaceAfter=2)
            els += [bar, Paragraph(_xml(nom), s_nom)]
            if titre: els.append(Paragraph(_xml(titre), ParagraphStyle("s", fontSize=11, textColor=NOIR, fontName=base_font, spaceAfter=2)))
            if contacts: els.append(Paragraph(_xml(" · ".join(contacts)), s_body))
            els.append(Spacer(1, 6))
        elif layout == "centre":
            s_nom = ParagraphStyle("n", fontSize=22, leading=26, textColor=accent, fontName=bold_font, alignment=1, spaceAfter=3)
            els.append(Paragraph(_xml(nom), s_nom))
            if titre: els.append(Paragraph(_xml(titre), ParagraphStyle("s", fontSize=11.5, textColor=NOIR, fontName=base_font, alignment=1, spaceAfter=3)))
            if contacts: els.append(Paragraph(_xml(" · ".join(contacts)), ParagraphStyle("c", fontSize=9.5, textColor=GRIS, fontName=base_font, alignment=1, spaceAfter=4)))
            rule = Table([[""]], colWidths=[doc.width*0.4], rowHeights=[2]); rule.hAlign = "CENTER"
            rule.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), accent)]))
            els += [rule, Spacer(1, 8)]
        else:  # minimal
            s_nom = ParagraphStyle("n", fontSize=20, leading=24, textColor=accent, fontName=bold_font, spaceAfter=2)
            els.append(Paragraph(_xml(nom), s_nom))
            if titre: els.append(Paragraph(_xml(titre), ParagraphStyle("s", fontSize=11, textColor=NOIR, fontName=base_font, spaceAfter=2)))
            if contacts: els.append(Paragraph(_xml(" · ".join(contacts)), s_body))
            rule = Table([[""]], colWidths=[doc.width], rowHeights=[1.5])
            rule.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), accent)]))
            els += [Spacer(1, 4), rule, Spacer(1, 6)]
        els += _sec_profil() + _sec_comp() + _sec_exp() + _sec_form()
    # ATS : filigrane en pied SEULEMENT ; graphique : filigrane visuel.
    _pdf_build(doc, els, watermark, footer_only=(not graphic))
    return buf

def _xml(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def _slug(s):
    s = "".join(c for c in str(s or "candidat") if c.isalnum() or c in " -_")
    return (s.strip().replace(" ", "_")[:40]) or "candidat"

_MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre"]

def _date_fr_lieu(ville: str = "") -> str:
    """Date d'en-tête à la française : « Cotonou, le 27 octobre 2026 » (ou sans ville si inconnue)."""
    d = datetime.now(timezone.utc)
    jour = f"le {d.day} {_MOIS_FR[d.month - 1]} {d.year}"
    ville = (ville or "").split(",")[0].strip()
    return f"{ville}, {jour}" if ville else jour.capitalize()

def build_letter_pdf(profil: dict, objet: str, corps: str, watermark: bool = False) -> io.BytesIO:
    objet = _sanitize_doc_text(objet); corps = _sanitize_doc_text(corps)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2*cm, bottomMargin=2*cm)
    ident = profil.get("identite", {})
    s_head = ParagraphStyle("lh", fontSize=11, fontName="Helvetica-Bold", spaceAfter=2)
    s_small = ParagraphStyle("lsm", fontSize=9.5, textColor=GRIS, spaceAfter=1)
    s_date = ParagraphStyle("ld", fontSize=10, textColor=NOIR, spaceBefore=12, spaceAfter=14, alignment=TA_RIGHT)
    s_objet = ParagraphStyle("lo", fontSize=10.5, fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=10)
    s_body = ParagraphStyle("lb", fontSize=10.5, fontName="Helvetica", spaceAfter=8, leading=15, alignment=TA_JUSTIFY)
    els = []
    els.append(Paragraph(_xml(_sanitize_doc_text(ident.get("nom", "Candidat"))), s_head))
    for c in [ident.get("email"), ident.get("telephone"), ident.get("localisation")]:
        if c:
            els.append(Paragraph(_xml(_sanitize_doc_text(c)), s_small))
    # Date à la française, alignée à droite (convention lettre de motivation).
    els.append(Paragraph(_xml(_date_fr_lieu(ident.get("localisation", ""))), s_date))
    els.append(Paragraph(f"<b>Objet :</b> {_xml(objet)}", s_objet))
    for para in (corps or "").split("\n\n"):
        para = para.strip()
        if para:
            els.append(Paragraph(_xml(para.replace("\n", " ")), s_body))
    els.append(Spacer(1, 12))
    els.append(Paragraph("Cordialement,", s_body))
    els.append(Paragraph(_xml(ident.get("nom", "")), s_head))
    _pdf_build(doc, els, watermark, footer_only=True)   # lettre lue par un humain/ATS : pied de page seulement
    return buf

# ---------- Export Word (.docx) : versions modifiables du CV et de la lettre ----------
_BLEU_RGB = (0x1a, 0x23, 0x7e)
_GRIS_RGB = (0x54, 0x6e, 0x7a)

def _docx_watermark_footer(d):
    """Mention NexMove en pied de document (.docx) pour les comptes gratuits."""
    try:
        p = d.add_paragraph(); r = p.add_run(
            "— Généré gratuitement avec NexMove · passe en Premium pour un document sans filigrane —")
        r.italic = True; r.font.size = _DocxPt(8); r.font.color.rgb = _DocxRGB(*_GRIS_RGB)
    except Exception as e:
        logger.warning(f"[filigrane] docx : {e}")

def build_cv_docx(profil: dict, titre: str, resume: str, competences: list,
                  watermark: bool = False) -> io.BytesIO:
    titre = _sanitize_doc_text(titre); resume = _sanitize_doc_text(resume)
    competences = [_sanitize_doc_text(c) for c in (competences or []) if _sanitize_doc_text(c)]
    d = _DocxDocument()
    ident = profil.get("identite", {})
    p = d.add_paragraph(); r = p.add_run(ident.get("nom", "Candidat") or "Candidat")
    r.bold = True; r.font.size = _DocxPt(19); r.font.color.rgb = _DocxRGB(*_BLEU_RGB)
    if titre:
        p = d.add_paragraph(); r = p.add_run(titre); r.italic = True
        r.font.size = _DocxPt(11); r.font.color.rgb = _DocxRGB(*_GRIS_RGB)
    contacts = [x for x in [ident.get("email"), ident.get("telephone"), ident.get("localisation")] if x]
    if contacts:
        d.add_paragraph(" · ".join(contacts))
    def section(t):
        p = d.add_paragraph(); r = p.add_run(t.upper())
        r.bold = True; r.font.size = _DocxPt(11); r.font.color.rgb = _DocxRGB(*_BLEU_RGB)
    if resume:
        section("Profil"); d.add_paragraph(resume)
    if competences:
        section("Compétences"); d.add_paragraph(" · ".join(competences[:16]))
    exp = profil.get("experience", [])
    if exp:
        section("Expérience")
        for e in exp[:5]:
            p = d.add_paragraph(); r = p.add_run(f"{_sanitize_doc_text(e.get('poste',''))} · {_sanitize_doc_text(e.get('organisation',''))}"); r.bold = True
            for m in (e.get("missions", []) or [])[:4]:
                m = _sanitize_doc_text(m)
                if m:
                    d.add_paragraph(m, style="List Bullet")
    form = profil.get("formation", [])
    if form:
        section("Formation")
        for f in form[:4]:
            p = d.add_paragraph(); r = p.add_run(f"{_sanitize_doc_text(f.get('diplome',''))} · {_sanitize_doc_text(f.get('etablissement',''))}"); r.bold = True
    if watermark:
        _docx_watermark_footer(d)
    buf = io.BytesIO(); d.save(buf); return buf

def build_letter_docx(profil: dict, objet: str, corps: str, watermark: bool = False) -> io.BytesIO:
    objet = _sanitize_doc_text(objet); corps = _sanitize_doc_text(corps)
    d = _DocxDocument()
    ident = profil.get("identite", {})
    p = d.add_paragraph(); r = p.add_run(ident.get("nom", "Candidat") or "Candidat"); r.bold = True
    for c in [ident.get("email"), ident.get("telephone"), ident.get("localisation")]:
        if c:
            d.add_paragraph(str(c))
    _pd = d.add_paragraph(); _pd.alignment = 2  # WD_ALIGN_PARAGRAPH.RIGHT
    _pd.add_run(_date_fr_lieu(ident.get("localisation", "")))
    p = d.add_paragraph(); r = p.add_run(f"Objet : {objet}"); r.bold = True
    for para in (corps or "").split("\n\n"):
        para = para.strip()
        if para:
            d.add_paragraph(para.replace("\n", " "))
    d.add_paragraph("")
    d.add_paragraph("Cordialement,")
    p = d.add_paragraph(); r = p.add_run(ident.get("nom", "") or ""); r.bold = True
    if watermark:
        _docx_watermark_footer(d)
    buf = io.BytesIO(); d.save(buf); return buf
