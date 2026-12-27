"""La vigie de Cloudflare, et la façon dont le bot la surveille en retour (v4.92)."""
import asyncio
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import datetime, timedelta, timezone

import httpx
import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
from fastapi import Response

import db
import main
import surveillance


@pytest.mark.skipif(not shutil.which("node"), reason="node absent (présent dans la CI)")
def test_les_pannes_rejouees():
    r = subprocess.run(["node", "--test", str(RACINE / "tests" / "vigie.test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout[-3000:]


def test_le_site_reste_servi_sans_passer_par_du_code():
    """`run_worker_first` ferait dépendre chaque page de la vigie, et compter chaque visite dans le quota."""
    c = tomllib.loads((RACINE / "wrangler.toml").read_text(encoding="utf-8"))
    assert c["assets"] == {"directory": "./web", "binding": "ASSETS", "not_found_handling": "404-page"}
    assert (RACINE / c["main"]).is_file() and c["triggers"]["crons"] == ["*/5 * * * *"]
    code = (RACINE / c["main"]).read_text(encoding="utf-8")
    classe = c["durable_objects"]["bindings"][0]["class_name"]
    assert f"export class {classe} " in code and c["migrations"][0]["new_sqlite_classes"] == [classe]
    assert "vars" not in c and not re.search(r"bot\d{6,}:", code)          # les secrets se posent chez Cloudflare


@pytest.fixture
def sans_vigie():
    db.cache.set("_tache:vigie", {}, ttl=1)
    yield
    db.cache.set("_tache:vigie", {}, ttl=1)


def _passe(signe):
    return asyncio.run(main.health(Response(), signe))


def test_le_bot_voit_passer_la_vigie(sans_vigie, monkeypatch):
    assert surveillance.souci_de_la_vigie() == {} and "aucune vue" in surveillance.ligne_vigie()
    _passe("n'importe quoi")
    assert "aucune vue" in surveillance.ligne_vigie()
    _passe("muette")
    assert "ne peut prévenir personne" in surveillance.ligne_vigie() and surveillance.souci_de_la_vigie() == {}
    _passe("telegram")
    assert "prévient sur Telegram" in surveillance.ligne_vigie()
    plus_tard = datetime.now(timezone.utc) + timedelta(minutes=50)
    monkeypatch.setattr(surveillance, "_maintenant", lambda: plus_tard)
    assert surveillance.souci_de_la_vigie() == {}
    monkeypatch.setattr(surveillance, "_maintenant", lambda: plus_tard + timedelta(minutes=30))
    assert "ne passe plus" in surveillance.souci_de_la_vigie()["vigie"]


@pytest.mark.parametrize("code, page, souci", [(200, "<title>NexMove</title>", ""), (200, "autre chose", "HTTP 200"), (522, "", "HTTP 522")])
def test_le_bot_regarde_le_site(monkeypatch, code, page, souci):
    class _Http:
        async def get(self, url, **k):
            assert url == "https://nexmove.blvckunlimited.space/"
            return httpx.Response(code, text=page)
    monkeypatch.setattr(main, "http", _Http)
    dit = asyncio.run(main._souci_du_site())
    assert (souci in dit) if souci else dit == ""


def test_un_site_injoignable_se_dit():
    assert "ne répond pas" in asyncio.run(main._souci_du_site())
