"""Nos bibliothèques annoncent longtemps à l'avance ce qu'elles vont retirer. On les écoute.

Le 24/12/2026, notre code appelait encore `fitz`, `@validator` et `@app.on_event`, tous annoncés comme
bientôt supprimés. Une mise à jour de routine aurait un jour empêché le serveur de démarrer.
"""
import os
import re
import subprocess
import sys

API = os.path.join(os.path.dirname(__file__), "..", "api")


def test_notre_code_nappelle_rien_qui_va_disparaitre():
    r = subprocess.run([sys.executable, "-W", "always", "-c", "import main, sys; assert 'fitz' not in sys.modules"], cwd=API, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "FORGE_NEX_API_KEY": "test-key", "PYTHONDONTWRITEBYTECODE": "1"})
    assert r.returncode == 0, r.stderr[-800:]
    # `fitz`, ancien nom de pymupdf, avertit depuis son propre dossier : on le cherche à part.
    # `site-packages` : une bibliothèque qui en avertit une autre ne dépend pas de nous.
    chez_nous = [x for x in r.stderr.splitlines() if re.search(r"(Deprecat\w*|Future)Warning", x) and "site-packages" not in x]
    assert not chez_nous, "\n".join(chez_nous)


def test_le_worker_souvre_et_se_ferme_par_le_meme_chemin(monkeypatch):
    """L'ouverture lance la reprise des messages, la fermeture les rend. Débranchées, rien ne le dirait."""
    from fastapi.testclient import TestClient
    sys.path.insert(0, API)
    os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
    import main
    vu = []

    def _note(nom):
        async def f():
            vu.append(nom)
        return f
    monkeypatch.setattr(main, "_startup_alert", _note("ouvert"))
    monkeypatch.setattr(main, "_arret_propre", _note("fermé"))
    with TestClient(main.app) as c:
        assert c.get("/").json()["status"] == "ok" and vu == ["ouvert"]
    assert vu == ["ouvert", "fermé"]
