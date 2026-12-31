"""Isolation des tests : la base SQLite (quotas, sessions, offres…) doit être
JETABLE et repartir de zéro à chaque session de test. Sinon les compteurs de
quota (usage_store) persistent sur data/sessions.db et font échouer, selon
l'ordre d'exécution, les tests qui supposent une limite gratuite encore dispo.

On fixe NEXMOVE_DB_PATH AVANT l'import de api.db (les singletons capturent le
chemin à l'import), vers un fichier temporaire propre."""
import os
import tempfile
from datetime import date, datetime

import httpx
import pytest

_tmp = tempfile.mkdtemp(prefix="nexmove-tests-")
os.environ["NEXMOVE_DB_PATH"] = os.path.join(_tmp, "test_sessions.db")


def pytest_configure(config):
    config.addinivalue_line("markers", "atelier: ouvre les fichiers dans le vrai processus à part")
    config.addinivalue_line("markers", "souffle: vérifie l'attente entre deux recherches, coupée ailleurs")


@pytest.fixture(autouse=True)
def _aucun_test_ne_sort_sur_internet(monkeypatch):
    """Sept tests ouvraient de vraies pages (26/12/2026) : ils dépendaient de sites tiers, et la connexion restée
    ouverte faisait échouer au hasard le test de l'arrêt propre. Un site injoignable est le cas à simuler par défaut."""
    async def _coupe(self, request):
        raise httpx.ConnectError("réseau coupé pendant les tests", request=request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _coupe)


@pytest.fixture(autouse=True)
def _fichiers_ouverts_sur_place(monkeypatch, request):
    """Beaucoup de tests remplacent un lecteur de fichiers par un faux, qu'un autre processus ne verrait pas. Ceux qui
    portent la marque `atelier` passent par le vrai."""
    import asyncio
    import sys
    if "main" in sys.modules and "atelier" not in request.keywords:
        monkeypatch.setattr(sys.modules["main"], "a_part", asyncio.to_thread)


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


@pytest.fixture(autouse=True)
def _une_panne_simulee_ne_survit_pas_au_test():
    """Un test qui simule une clé refusée laissait la panne en base, et celui de la surveillance échouait trois mille tests plus loin : sur GitHub,
    où tout tourne à la suite, et pas ici, où les fichiers tournent en quatre parts (31/12/2026)."""
    import sys
    yield
    if pannes := sys.modules.get("pannes"):
        for service in pannes.en_cours():
            pannes.db.cache.rendre(pannes._PREFIXE + service)


# Ces fichiers parlent de dates réelles : la fin du lancement, des bourses qui ferment. Sans jour fixe, ils
# tombaient tous le lendemain du 1er mars, et la CI refusait toute correction ce jour-là (essayé le 27/12/2026, en
# avançant l'horloge).
_JOUR_FIXE = {"test_lancement.py", "test_bannieres.py", "test_voeux.py", "test_conditions.py", "test_rattrapage.py"}


@pytest.fixture(autouse=True)
def _un_jour_fixe(monkeypatch, request):
    import sys
    if request.node.path.name not in _JOUR_FIXE or "main" not in sys.modules:
        return

    class _Instant(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 27, 10, 0, tzinfo=tz)

    class _Jour(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 27)
    for m in (*(sys.modules[x] for x in ("main", "db", "collecte", "guichets")), request.module):       # le bot, sa base et le test au même jour
        for nom, faux in (("datetime", _Instant), ("date", _Jour)):
            if hasattr(m, nom):
                monkeypatch.setattr(m, nom, faux)
