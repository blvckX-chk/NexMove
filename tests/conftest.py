"""Isolation des tests : la base SQLite (quotas, sessions, offres…) doit être
JETABLE et repartir de zéro à chaque session de test. Sinon les compteurs de
quota (usage_store) persistent sur data/sessions.db et font échouer, selon
l'ordre d'exécution, les tests qui supposent une limite gratuite encore dispo.

On fixe NEXMOVE_DB_PATH AVANT l'import de api.db (les singletons capturent le
chemin à l'import), vers un fichier temporaire propre."""
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="nexmove-tests-")
os.environ["NEXMOVE_DB_PATH"] = os.path.join(_tmp, "test_sessions.db")


def pytest_configure(config):
    config.addinivalue_line("markers", "souffle: vérifie l'attente entre deux recherches, coupée ailleurs")


@pytest.fixture(autouse=True)
def _pages_du_web_muettes(monkeypatch):
    """Aucun test n'attend une vraie page : `_sans_les_clos` ouvre celles que la recherche rend, et
    six secondes par test finissent par faire sauter les tests. Qui veut une page la simule."""
    import sys
    if "main" in sys.modules:
        monkeypatch.setattr(sys.modules["main"], "_DELAI_LECTURE_PAGE", 0.05, raising=False)


@pytest.fixture(autouse=True)
def _pas_d_attente_entre_deux_recherches(monkeypatch, request):
    """Le bot attend quelques secondes entre deux recherches d'une même personne. Les tests en
    enchaînent des dizaines : on coupe l'attente, sauf pour celui qui la vérifie (`souffle`)."""
    import sys
    if "main" in sys.modules and "souffle" not in request.keywords:
        async def _aussitot(session):
            return None
        monkeypatch.setattr(sys.modules["main"], "_laisse_souffler", _aussitot, raising=False)
