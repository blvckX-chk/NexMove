"""ReliefWeb API v2 — la source ONG filtrable par pays (v4.62).

Ce que ces tests tiennent, et pourquoi :

1. **Sans appname, aucun appel.** ReliefWeb délivre un « appname » sur demande ; frapper leur API
   sans être identifié, c'est se servir d'un accès qu'on n'a pas demandé. Le test vérifie qu'aucune
   requête HTTP ne part quand la variable est vide — pas seulement que le résultat est vide.

2. **Un appel pour toute la région, pas un par pays.** Douze pays = douze requêtes si on code à la
   va-vite. Le test compte les appels.

3. **Un appel d'offres n'est pas une offre d'emploi.** Le même endpoint sert des « Tender/RFPs/EOIs ».
   Le filtre `type.name == "Job"` doit être dans la requête.

4. **Le périmètre est mesuré, pas supposé.** Une offre au Bénin est `local` ; une offre au Niger est
   `both`. On ne range pas la région entière en « local » par commodité.

5. **Un refus de l'API ne casse pas la collecte.** 403, 503, JSON illisible, champs manquants :
   la fonction rend une liste vide, elle ne lève pas.

L'appname réel n'apparaît nulle part ici : il vit dans le .env du serveur. Ces tests utilisent une
valeur factice et un transport simulé — aucun appel réseau n'est émis.
"""
import asyncio
import json
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import catalogue
import collecte
import main

APPNAME_FACTICE = "test-appname-ne-sert-a-rien"


def _recolte():
    """Ce projet n'utilise pas pytest-asyncio : on fait tourner la coroutine ici."""
    return asyncio.run(collecte.fetch_reliefweb())


class _Reponse:
    def __init__(self, status=200, payload=None, brut=None):
        self.status_code = status
        self._payload = payload if payload is not None else {"data": []}
        self._brut = brut

    def json(self):
        if self._brut is not None:
            return json.loads(self._brut)      # lève si le brut est illisible — c'est le but
        return self._payload


class _ClientEspion:
    """Remplace http() : enregistre chaque appel au lieu d'en émettre un."""

    def __init__(self, reponse=None, exception=None):
        self.appels = []
        self._reponse = reponse or _Reponse()
        self._exception = exception

    async def post(self, url, **kw):
        self.appels.append({"url": url, **kw})
        if self._exception:
            raise self._exception
        return self._reponse

    async def get(self, url, **kw):          # aucun appel GET n'est attendu ici
        self.appels.append({"url": url, "methode": "GET", **kw})
        return self._reponse


def _offre(titre="Chargé de projet", pays="Benin", type_nom="Job", **extra):
    champs = {
        "title": titre,
        "url_alias": f"https://reliefweb.int/job/1/{titre.lower().replace(' ', '-')}",
        "country": [{"name": pays}],
        "source": [{"name": "Une ONG"}],
        "type": [{"name": type_nom}],
        "career_categories": [{"name": "Program/Project Management"}],
        "experience": [{"name": "3-4 years"}],
        "date": {"created": "2026-12-21T12:00:00+00:00", "closing": "2027-01-15T00:00:00+00:00"},
    }
    champs.update(extra)
    return {"fields": champs}


@pytest.fixture
def espion(monkeypatch):
    """Installe le client espion et un appname factice. Rend l'espion."""
    client = _ClientEspion()
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    return client


# ── 1. Sans appname, on ne frappe pas leur API ──────────────────────────────────────────────

@pytest.mark.parametrize("valeur", ["", "   ", None])
def test_sans_appname_aucun_appel_reseau(monkeypatch, valeur):
    client = _ClientEspion()
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", valeur if valeur is not None else "")
    assert _recolte() == []
    assert client.appels == [], "aucune requête ne doit partir sans appname approuvé"


def test_sans_pays_aucun_appel_reseau(monkeypatch, espion):
    monkeypatch.setattr(collecte, "RELIEFWEB_PAYS", [])
    assert _recolte() == []
    assert espion.appels == []


def test_l_appname_est_envoye(espion):
    _recolte()
    assert espion.appels, "un appel était attendu"
    assert espion.appels[0]["params"]["appname"] == APPNAME_FACTICE


def test_l_appname_reel_n_est_pas_dans_le_depot():
    """Garde-fou : l'appname vient de l'environnement, il n'est écrit nulle part en dur."""
    source = (RACINE / "api" / "collecte.py").read_text(encoding="utf-8")
    assert 'os.getenv("RELIEFWEB_APPNAME"' in source
    # Aucune valeur par défaut : os.getenv(..., "") et rien d'autre.
    debut = source.index('os.getenv("RELIEFWEB_APPNAME"')
    assert source[debut:debut + 60].startswith('os.getenv("RELIEFWEB_APPNAME", "")')


# ── 2. Un seul appel pour toute la région ───────────────────────────────────────────────────

def test_un_seul_appel_pour_tous_les_pays(monkeypatch, espion):
    monkeypatch.setattr(collecte, "RELIEFWEB_PAYS", ["Benin", "Togo", "Niger", "Nigeria", "Ghana"])
    _recolte()
    assert len(espion.appels) == 1, "un appel par pays martèlerait leur API"
    conditions = espion.appels[0]["json"]["filter"]["conditions"]
    pays = next(c for c in conditions if c["field"] == "country")
    assert pays["value"] == ["Benin", "Togo", "Niger", "Nigeria", "Ghana"]
    assert pays["operator"] == "OR"


# ── 3. Un appel d'offres n'est pas une offre d'emploi ───────────────────────────────────────

def test_la_requete_filtre_sur_le_type_job(espion):
    _recolte()
    conditions = espion.appels[0]["json"]["filter"]["conditions"]
    types = [c for c in conditions if c["field"] == "type.name"]
    assert types and types[0]["value"] == "Job", (
        "sans ce filtre, les « Tender/RFPs/EOIs » passeraient pour des offres d'emploi"
    )


# ── 4. Le périmètre est mesuré, pas supposé ─────────────────────────────────────────────────

@pytest.mark.parametrize(("pays", "scope_attendu"), [
    ("Benin", "local"),
    ("Niger", "both"),
    ("Nigeria", "both"),
    ("Togo", "both"),
    ("Côte d'Ivoire", "both"),
])
def test_le_scope_distingue_le_benin_de_la_region(monkeypatch, pays, scope_attendu):
    client = _ClientEspion(_Reponse(payload={"data": [_offre(pays=pays)]}))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    (offre,) = _recolte()
    assert offre["scope"] == scope_attendu


def test_le_type_est_ong_et_le_resume_porte_les_faits_utiles(monkeypatch):
    client = _ClientEspion(_Reponse(payload={"data": [_offre(city=[{"name": "Cotonou"}])]}))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    (offre,) = _recolte()
    assert offre["type"] == "ong"
    assert offre["titre"] == "Chargé de projet · Une ONG"
    assert offre["url"].startswith("https://reliefweb.int/job/")
    assert "Cotonou" in offre["resume"]
    assert "2027-01-15" in offre["resume"], "la date de clôture est ce qui périme une offre"
    assert offre["date"] == "2026-12-21"


# ── 5. Un refus ou une réponse abîmée ne casse pas la collecte ──────────────────────────────

@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
def test_un_statut_d_erreur_rend_une_liste_vide(monkeypatch, status):
    client = _ClientEspion(_Reponse(status=status))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    assert _recolte() == []


def test_un_json_illisible_ne_leve_pas(monkeypatch):
    client = _ClientEspion(_Reponse(brut="<html>pas du json</html>"))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    assert _recolte() == []


def test_une_panne_reseau_ne_leve_pas(monkeypatch):
    client = _ClientEspion(exception=RuntimeError("connexion coupée"))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    assert _recolte() == []


@pytest.mark.parametrize("champs", [
    {},                                             # aucun champ
    {"title": "Sans lien"},                         # titre sans url
    {"url_alias": "https://reliefweb.int/job/1"},   # url sans titre
    {"title": "", "url_alias": ""},                 # les deux vides
])
def test_une_entree_incomplete_est_ignoree_sans_lever(monkeypatch, champs):
    client = _ClientEspion(_Reponse(payload={"data": [{"fields": champs}]}))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    assert _recolte() == []


def test_des_champs_annexes_manquants_ne_font_pas_tomber_l_offre(monkeypatch):
    """Une offre sans pays, sans employeur, sans date reste exploitable si titre et lien sont là."""
    maigre = {"title": "Poste minimal", "url_alias": "https://reliefweb.int/job/9/poste-minimal"}
    client = _ClientEspion(_Reponse(payload={"data": [{"fields": maigre}]}))
    monkeypatch.setattr(collecte, "http", lambda: client)
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", APPNAME_FACTICE)
    (offre,) = _recolte()
    assert offre["titre"] == "Poste minimal"
    assert offre["scope"] == "both"     # pays inconnu : on ne le déclare pas local
    assert offre["date"] == ""


# ── Le câblage : la source doit être réellement branchée à la collecte ──────────────────────

def test_reliefweb_est_branche_a_l_ingestion():
    """Une source non appelée est une source qui n'existe pas. Lu dans le source, pas supposé."""
    import inspect
    corps = inspect.getsource(main.ingest_structured)
    assert "fetch_reliefweb" in corps


def test_le_flux_rss_mondial_reste_desactive_par_defaut(monkeypatch):
    """Le flux RSS sert 20 entrées mondiales et zéro Bénin : il ne s'active pas tout seul."""
    monkeypatch.delenv("ENABLE_RELIEFWEB", raising=False)
    rss = [s for s in catalogue.SOURCE_CATALOG if "reliefweb.int/jobs/rss" in s["url"]]
    assert rss, "le flux RSS doit rester déclaré au catalogue"
    assert rss[0].get("active_env") == "ENABLE_RELIEFWEB"
    assert catalogue._source_active(rss[0]) is False


# ── 6. Les formations, par la même API (v4.69) ──────────────────────────────────────────────
# Leur flux RSS refuse le serveur de production : HTTP 202 et une page de contrôle, le 24/12/2026.

def _formation(titre="WASH en urgence", **extra):
    return {"fields": {"title": titre, "url_alias": f"https://reliefweb.int/training/{id(extra)}",
                       "source": [{"name": "Une ONG"}], "format": [{"name": "Online"}], "cost": "free",
                       "date": {"created": "2026-12-20T00:00:00+00:00",
                                "registration": "2027-01-31T00:00:00+00:00"}, **extra}}


def test_les_formations_passent_par_lapi_avec_lappname(espion):
    espion._reponse = _Reponse(payload={"data": [_formation()]})
    [f] = asyncio.run(collecte.fetch_reliefweb_formations())
    assert espion.appels[0]["url"] == "https://api.reliefweb.int/v2/training"
    assert espion.appels[0]["params"]["appname"] == APPNAME_FACTICE
    assert f["type"] == "formation" and f["deadline_iso"] == "2027-01-31"
    assert f["resume"].startswith("gratuit ") and "31" in f["resume"]


def test_un_cours_a_plusieurs_dates_nest_garde_quune_fois(espion):
    espion._reponse = _Reponse(payload={"data": [_formation("Refresher Course") for _ in range(6)]})
    assert len(asyncio.run(collecte.fetch_reliefweb_formations())) == 1


def test_les_formations_ne_levent_jamais_et_nappellent_pas_sans_appname(espion, monkeypatch):
    espion._reponse = _Reponse(status=403)
    assert asyncio.run(collecte.fetch_reliefweb_formations()) == []
    espion._reponse = _Reponse(payload={"data": [{"fields": {"title": "Sans adresse"}}, {}]})
    assert asyncio.run(collecte.fetch_reliefweb_formations()) == []
    espion.appels.clear()
    monkeypatch.setattr(collecte, "RELIEFWEB_APPNAME", " ")
    assert asyncio.run(collecte.fetch_reliefweb_formations()) == [] and espion.appels == []


def test_les_formations_sont_branchees_a_lingestion():
    import inspect
    assert "fetch_reliefweb_formations" in inspect.getsource(main.ingest_structured)
