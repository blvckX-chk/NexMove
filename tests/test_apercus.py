"""Ce qu'un lien NexMove montre avant qu'on l'ouvre (v4.99.19). « Il faut qu'il y ait des aperçus sur tous les liens » (le Propriétaire, 30/12/2026)."""
import asyncio
import io
import pathlib
import re
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from PIL import Image

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
import channels
import main
import offres_publiques as op
import story

PAGES = [p for p in sorted((RACINE / "web").glob("*.html")) if p.stem not in ("admin", "404") and not p.stem.startswith("google")]
OFFRE = {"id": "a1b2c3d4e5f6", "titre": "Comptable", "organisme": "Structure Essai", "type": "emploi", "genre": "Emploi", "pays": "bj", "lieu": "Bénin", "fin": "2027-01-15",
         "source": "essai.org", "url": "https://essai.org/1", "direct": False, "pour": [], "familles": ["finance"], "vue": "2026-12-27T00:00:00", "paru": "", "bref": "",
         "villes": [], "poste": "Comptable", "employeur": "Structure Essai", "endroit": "", "maison": "structure essai", "ligne": "a1b2c3d4e5f6"}


def test_le_code_du_site():
    r = subprocess.run(["node", "--test", "tests/liens.test.mjs"], capture_output=True, text=True, cwd=RACINE)
    assert r.returncode == 0, r.stdout[-3000:]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_chaque_page_a_son_apercu(page):
    t = page.read_text(encoding="utf-8")
    lu = dict(re.findall(r'<meta (?:property|name)="((?:og|twitter):[a-z:]+)" content="([^"]+)"', t))
    assert {"og:title", "og:description", "og:url", "og:image", "og:image:width", "og:image:height", "twitter:card"} <= set(lu), page.name
    fichier = RACINE / "web" / lu["og:image"].removeprefix(f"{op.SITE}/")
    assert lu.get("twitter:image", lu["og:image"]) == lu["og:image"]
    assert Image.open(fichier).size == (int(lu["og:image:width"]), int(lu["og:image:height"])) == story.APERCU
    assert page.stem == "index" or fichier.stem == page.stem, "chaque page a la sienne"


def test_les_images_disent_ce_que_disent_les_pages():
    r = subprocess.run([sys.executable, str(RACINE / "scripts/gen-apercus.py"), "--verifier"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("titre,sous,puce", [
    ("Comptable", "", ""), ("A" * 130, "B" * 300, "Bourse"),
    ("Recrutement urgent de 25 personnes pour plusieurs postes à Cotonou, Abomey-Calavi, Ouidah et Grand-Popo, dès le mois de janvier prochain", "À lire sur essai.org · Bénin", "Emploi"),
    ("🎓 Bourse *complète*", "Jusqu'au 1er mars 2027 ✨", "Bourse 🎓")])
def test_limage_tient_dans_whatsapp(titre, sous, puce):
    image = story.apercu(titre, sous, puce)
    im = Image.open(io.BytesIO(image))
    assert (im.format, im.size) == ("JPEG", (1200, 630)) and len(image) < 300_000
    marge = im.crop((1150, 130, 1200, 560)).convert("L")
    assert max(marge.getdata()) < 70, "le texte sort de l'image"


def test_la_vignette_ne_nomme_pas_lemployeur_dune_annonce_publiee_ailleurs():
    assert op.vignette([OFFRE], "o/a1b2c3d4e5f6") == {"titre": "Comptable", "sous": "Structure Essai · Bénin · Jusqu'au 15 janvier 2027", "puce": "Emploi"}
    assert op.vignette([{**OFFRE, "direct": True}], "o/a1b2c3d4e5f6")["sous"] == "À lire sur essai.org · Bénin · Jusqu'au 15 janvier 2027"
    assert op.vignette([{**OFFRE, "titre": "Structure Essai recrute un comptable", "direct": True}], "o/a1b2c3d4e5f6") == {
        "titre": "Comptable", "sous": "Structure Essai · À lire sur essai.org · Bénin · Jusqu'au 15 janvier 2027", "puce": "Emploi"}, "son titre le nomme : nous aussi"
    assert op.vignette([OFFRE], "offres/benin/finance")["titre"] == "Offres en comptabilité et finance au Bénin"
    assert op.vignette([], "offres")["titre"].startswith("Offres d'emploi")
    for faux in ("", "o", "o/", "o/zz", "offres/atlantide", "x/benin", "../env"):
        assert op.vignette([OFFRE], faux) is None, faux


def test_limage_dune_offre_se_demande_a_lapi(monkeypatch):
    async def _offres(*a):
        return [OFFRE]
    monkeypatch.setattr(main, "_offres_publiques", _offres)
    c = TestClient(main.app)
    for quoi in ("o/a1b2c3d4e5f6.jpg", "offres.jpg", "offres/benin.jpg"):
        r = c.get(f"/api/apercu/{quoi}")
        assert (r.status_code, r.headers["content-type"]) == (200, "image/jpeg") and "max-age=86400" in r.headers["cache-control"], quoi
    assert c.get("/api/apercu/o/zz.jpg").status_code == 404


@pytest.mark.parametrize("texte,attendu", [
    ("Rien à ouvrir", {"is_disabled": False}), ("La page : https://essai.org/1", {"is_disabled": False}),
    ("[Voir](https://essai.org/1) et https://essai.org/1", {"is_disabled": False}),
    ("1. [Voir](https://essai.org/1)\n2. [Voir](https://essai.org/2)", {"prefer_small_media": True})])
def test_telegram_montre_un_apercu(monkeypatch, texte, attendu):
    """Il était coupé sur Telegram, et pas sur WhatsApp."""
    envois = []

    async def _tg(methode, charge):
        envois.append(charge)
        return True
    monkeypatch.setattr(channels, "_tg", _tg)
    asyncio.run(channels.send_message("1", texte))
    asyncio.run(channels.edit_message("1", 5, texte))
    assert [x["link_preview_options"] for x in envois] == [attendu, attendu] and not any("disable_web_page_preview" in x for x in envois)


def test_preparer_un_apercu_nest_pas_un_clic():
    code = main.link_store.shorten("https://essai.org/annonce-a-compter")
    c = TestClient(main.app)

    def clics():
        with sqlite3.connect(main.link_store._path) as con:
            return con.execute("SELECT clicks FROM links WHERE code=?", (code,)).fetchone()[0]
    avant = clics()
    for ua in ("WhatsApp/2.23.20.0 A", "facebookexternalhit/1.1", "TelegramBot (like TwitterBot)"):
        assert c.get(f"/l/{code}", headers={"user-agent": ua}, follow_redirects=False).status_code == 302
    assert clics() == avant
    c.get(f"/l/{code}", headers={"user-agent": "Mozilla/5.0 (Linux; Android 14)"}, follow_redirects=False)
    assert clics() == avant + 1
