"""Sources d'opportunités LOCALES (Bénin) et lecture des listes sans flux RSS.

L'angle mort du produit : les 16 sources historiques sont **toutes internationales**.
Quelqu'un qui cherchait du travail à Cotonou recevait des bourses pour l'Europe — c'est
exactement ce qu'un testeur a constaté le 25/11 (trois postes Python à Cotonou proposés
à quelqu'un qui avait écrit « tout ce qui peut me faire voyager »).

La plupart des sites d'emploi ouest-africains n'ont pas de flux RSS. Ceux dont la liste est
rendue par le serveur restent lisibles ; ceux qui la construisent en JavaScript ne le sont
pas, et on ne les déclare pas en prétendant le contraire.

Aucun test ici ne touche au réseau : la CI doit rester déterministe.
"""
import asyncio
import datetime as _dt
import json
import os
import pathlib
import re
import sys
from collections import Counter
from urllib.parse import urlparse

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import httpx

import catalogue
import collecte
import main


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# Extrait réel de la page de liste, réduit : deux offres, une catégorie, une pagination.
_PAGE = """
<html><body>
<nav><a href="/offres/">Toutes les offres</a><a href="/diffuser-une-offre/">Diffuser</a></nav>
<a href="/offres/categorie/informatique">Informatique</a>
<a href="/offres/?page=2">2</a>
<article><a href="/offres/isao-propose-50-bourses-partielles-de-scolarite-pour-la-rentree-2026-2027/">
  ISAO propose 50 bourses partielles de scolarité pour la rentrée universitaire 2026-2027</a></article>
<article><a href="/offres/goodwork-telecom-recrute-des-commerciaux-terrain-fibre-optique/">
  Goodwork Telecom recrute des commerciaux terrain pour la fibre optique dans 05 villes</a></article>
<article><a href="/offres/isao-propose-50-bourses-partielles-de-scolarite-pour-la-rentree-2026-2027/">
  ISAO propose 50 bourses partielles de scolarité pour la rentrée universitaire 2026-2027</a></article>
</body></html>
"""

_MOTIF = r"/offres/[a-z0-9][a-z0-9-]{12,}/?$"


class _Rep:
    def __init__(self, text, code=200):
        self.status_code = code
        self.text = text


@pytest.fixture
def _page(monkeypatch):
    class _Client:
        async def get(self, url, **k):
            return _Rep(_PAGE)
    monkeypatch.setattr(collecte, "http", lambda: _Client())


def test_les_offres_sont_extraites_de_la_liste(_page):
    items = _run(collecte.fetch_html_listing("https://jobsbenin.org/offres/", _MOTIF))
    assert len(items) == 2, [i["titre"] for i in items]
    assert any("50 bourses" in i["titre"] for i in items)
    assert any("Goodwork" in i["titre"] for i in items)


def test_les_url_sont_absolues(_page):
    for it in _run(collecte.fetch_html_listing("https://jobsbenin.org/offres/", _MOTIF)):
        assert it["url"].startswith("https://jobsbenin.org/offres/"), it["url"]


def test_categories_et_pagination_sont_ecartees(_page):
    """Un lien de catégorie n'est pas une offre : il n'a pas de titre d'offre."""
    urls = [i["url"] for i in _run(collecte.fetch_html_listing("https://jobsbenin.org/offres/", _MOTIF))]
    assert not any("categorie" in u for u in urls)
    assert not any("page=" in u for u in urls)
    assert not any(u.rstrip("/").endswith("/offres") for u in urls)


def test_un_doublon_nest_compte_quune_fois(_page):
    items = _run(collecte.fetch_html_listing("https://jobsbenin.org/offres/", _MOTIF))
    assert len({i["url"] for i in items}) == len(items)


def test_une_page_en_erreur_ne_casse_rien(monkeypatch):
    class _Client:
        async def get(self, url, **k):
            return _Rep("", 503)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    assert _run(collecte.fetch_html_listing("https://exemple.org/offres/", _MOTIF)) == []


def test_un_reseau_qui_tombe_ne_casse_rien(monkeypatch):
    class _Client:
        async def get(self, url, **k):
            raise OSError("réseau indisponible")
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    assert _run(collecte.fetch_html_listing("https://exemple.org/offres/", _MOTIF)) == []


def test_l_item_a_la_forme_attendue_par_le_stockage(_page):
    """Même forme que fetch_rss, sinon `opp_store.add_source` casse."""
    for it in _run(collecte.fetch_html_listing("https://jobsbenin.org/offres/", _MOTIF)):
        assert set(it) == {"titre", "url", "resume", "date"}


# ── Le catalogue lui-même ──

def test_le_catalogue_contient_des_sources_locales():
    """Sans source locale, un jeune de Cotonou ne reçoit que des bourses pour l'Europe."""
    locales = [s for s in catalogue.SOURCE_CATALOG if s.get("scope") == "local"]
    assert locales, "aucune source locale : c'est l'angle mort corrigé en v4.16"
    assert any("jobsbenin" in s["url"] for s in locales)
    assert any("novojob.com/benin" in s["url"] for s in locales)


def test_toute_source_html_declare_son_motif():
    """Sans motif, `ingest_feeds` lèverait une KeyError en production."""
    for s in catalogue.SOURCE_CATALOG:
        if s.get("kind") == "html":
            assert s.get("motif"), f"{s['url']} : source html sans motif"


def test_le_catalogue_est_bien_forme():
    for s in catalogue.SOURCE_CATALOG:
        assert s["url"].startswith("https://"), s
        assert s["type"] in catalogue.TYPES_DE_SOURCE, s
        assert s["scope"] in ("local", "intl", "both"), s


def test_une_source_locale_nest_jamais_ecartee_pour_un_objectif_local():
    """La règle existante écarte les sources 100 % internationales ; pas les locales."""
    urls = main._sources_for_profile({"objectif": "travailler"})
    assert any("jobsbenin" in u for u in urls)


def test_les_sources_locales_restent_la_pour_un_objectif_international():
    """Volontairement : jobsbenin.org publie AUSSI du service civique en France et des
    stages à l'étranger. L'écarter ferait perdre de vraies opportunités de mobilité."""
    urls = main._sources_for_profile({"objectif": "étudier", "pays_cibles": "France"})
    assert any("jobsbenin" in u for u in urls)


def test_les_sites_en_javascript_ne_sont_pas_declares():
    """Écrit en v4.16 pour DEUX domaines, corrigé en v4.34 pour n'en garder qu'un.

    À l'époque j'avais relevé que emploisbenin.bj ET jobbenin.com rendaient leur liste en
    JavaScript. Remesuré le 11/12/2026 : emploisbenin.bj sert bien ses offres côté serveur
    (15 liens /post/<id>, tous titrés). Le constat de novembre était faux, ou n'est plus
    vrai ; dans les deux cas la source est maintenant déclarée, et ce test ne doit plus
    l'interdire — voir test_emploisbenin_renverse_le_refus_de_novembre.

    jobbenin.com, lui, a été revérifié le même jour et le refus TIENT : son accueil ne sert
    que des href="/void(0);" et sa page /offres ne contient aucun lien d'offre."""
    urls = " ".join(s["url"] for s in catalogue.SOURCE_CATALOG)
    assert "jobbenin.com" not in urls, (
        "jobbenin.com rend ses offres en JavaScript : aucun lecteur côté serveur ne les voit")


# ── Yaemploi-ici · source régionale CEDEAO (v4.30) ───────────────────────────────────────
# Proposée par le Propriétaire le 11/12/2026. Comme pour les sources béninoises, le test ne
# touche pas au réseau : l'extrait ci-dessous est copié du HTML réellement servi ce jour-là.

_MOTIF_YA = r"/offre/\d+/[a-z0-9][a-z0-9-]+$"

_PAGE_YA = """
<html><body>
<nav><a href="/offre">Toutes les offres</a><a href="/tarifs">Tarifs</a></nav>
<a href="/offre/800/agent-de-reseau">CDI Agent de Reseau Moov Africa Malitel - Mopti, Mali</a>
<a href="/offre/785/responsable-trading">Responsable Trading Orabank Togo - Lome, Togo</a>
<a href="/offre/782/assistant-public-information">Volontariat Assistant Public Information UNHCR - Bamako, Mali</a>
<a href="/offre/800/agent-de-reseau">CDI Agent de Reseau Moov Africa Malitel - Mopti, Mali</a>
<a href="/offre/12/x">Court</a>
<a href="/generateur-de-cv">Creer mon CV gratuitement en ligne</a>
</body></html>
"""


@pytest.fixture
def _page_ya(monkeypatch):
    class _Client:
        async def get(self, url, **k):
            return _Rep(_PAGE_YA)
    monkeypatch.setattr(collecte, "http", lambda: _Client())


def test_yaemploi_extrait_les_offres(_page_ya):
    """Le lecteur du code doit vraiment en tirer des offres : c'est la condition d'ajout."""
    items = _run(collecte.fetch_html_listing("https://www.yaemploi-ici.com/offre", _MOTIF_YA))
    assert len(items) == 3, items


def test_yaemploi_ecarte_navigation_doublons_et_titres_courts(_page_ya):
    urls = [i["url"] for i in _run(collecte.fetch_html_listing("https://www.yaemploi-ici.com/offre", _MOTIF_YA))]
    assert len(urls) == len(set(urls))                       # pas de doublon
    assert all("/offre/" in u for u in urls)                 # ni /tarifs ni /generateur-de-cv
    assert not any(u.endswith("/offre/12/x") for u in urls)  # titre trop court


def test_yaemploi_urls_absolues(_page_ya):
    for it in _run(collecte.fetch_html_listing("https://www.yaemploi-ici.com/offre", _MOTIF_YA)):
        assert it["url"].startswith("https://www.yaemploi-ici.com/offre/"), it["url"]


def test_yaemploi_declaree_regionale_et_pas_locale():
    """scope 'both' et non 'local' : à Cotonou, une offre à Bamako n'est pas locale, et la
    faire remonter comme telle fausserait le bonus de périmètre de search_sources."""
    ya = [s for s in catalogue.SOURCE_CATALOG if "yaemploi" in s["url"]]
    assert len(ya) == 1, ya
    assert ya[0]["scope"] == "both"
    assert ya[0]["type"] == "emploi"
    assert ya[0]["kind"] == "html"


def test_les_sources_locales_beninoises_restent_locales():
    """Garde-fou : l'ajout régional ne doit pas diluer le périmètre local du Bénin."""
    locales = [s for s in catalogue.SOURCE_CATALOG if s.get("scope") == "local"]
    assert any("jobsbenin" in s["url"] for s in locales)
    assert any("novojob" in s["url"] for s in locales)


# ══════════════════════════════════════════════════════════════════════════════════════════
# Les quatre sources proposées par le Propriétaire le 11/12/2026, après sondage.
# Les extraits ci-dessous reproduisent la STRUCTURE relevée sur chaque site ; les intitulés
# sont inventés, pour que la CI ne dépende ni du réseau ni du contenu du jour.
# ══════════════════════════════════════════════════════════════════════════════════════════

def _motif(fragment):
    """Le motif réellement déclaré dans le catalogue, pas une copie qui pourrait diverger."""
    src = [s for s in catalogue.SOURCE_CATALOG if fragment in s["url"]]
    assert len(src) == 1, f"{fragment}: {src}"
    return src[0], src[0]["motif"]


def _lire(url, motif, page, monkeypatch):
    class _Client:
        async def get(self, u, **k):
            return _Rep(page)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    return _run(collecte.fetch_html_listing(url, motif))


# ── 1. gouv.bj : recrutements publics MÉLANGÉS à des avis de marché ─────────────────────
_PAGE_GOUV = """
<html><body>
<a href="https://www.gouv.bj/opportunite/193/recrutement-multipostes-unite-gestion-programme-dogo/">
  Recrutement multipostes pour l'unité de gestion du Programme Dogo</a>
<a href="https://www.gouv.bj/opportunite/191/avis-recrutement-deux-pharmaciens-autorite-regulation/">
  Avis de recrutement de deux pharmaciens au profit de l'autorité de régulation</a>
<a href="https://www.gouv.bj/opportunite/188/demande-renseignements-prix-acquisition-mobiliers-bureau/">
  Demande de renseignements et de prix pour l'acquisition de mobiliers de bureau</a>
<a href="https://www.gouv.bj/opportunite/187/avis-demande-renseignements-prix-adrp-/">
  Avis de demande de renseignements et de prix (ADRP)</a>
<a href="https://www.gouv.bj/opportunite/185/appel-candidatures-grand-prix-litteraire-edition-2025/">
  Appel à candidatures pour le grand prix littéraire, édition 2025</a>
<a href="https://www.gouv.bj/opportunite/184/location-divers-espaces-pole-agroalimentaire-marche-gros/">
  Location de divers espaces au pôle agroalimentaire du marché de gros</a>
<a href="/opportunites">Toutes les opportunités</a>
</body></html>
"""


def test_gouv_bj_ne_garde_que_les_recrutements(monkeypatch):
    """La réserve mesurée : la page mêle recrutements et marchés publics. Envoyer une
    commande de mobilier de bureau à quelqu'un qui cherche un emploi est un faux positif
    qui coûte la confiance, donc le motif exige « recrut » dans le slug."""
    _, motif = _motif("gouv.bj/opportunites")
    items = _lire("https://www.gouv.bj/opportunites", motif, _PAGE_GOUV, monkeypatch)
    assert len(items) == 2, items
    assert all("recrut" in i["url"] for i in items)


def test_gouv_bj_ecarte_nommement_les_avis_de_marche(monkeypatch):
    _, motif = _motif("gouv.bj/opportunites")
    urls = " ".join(i["url"] for i in _lire(
        "https://www.gouv.bj/opportunites", motif, _PAGE_GOUV, monkeypatch))
    for ecarte in ("demande-renseignements-prix", "adrp", "prix-litteraire", "location-divers"):
        assert ecarte not in urls, ecarte


def test_gouv_bj_declaree_locale_officielle():
    src, _ = _motif("gouv.bj/opportunites")
    assert src["scope"] == "local" and src["type"] == "emploi" and src["kind"] == "html"


# ── 2. emploisbenin.bj : le refus de novembre est renversé ──────────────────────────────
_PAGE_EMPLOISBENIN = """
<html><body>
<a href="/post/44397">Niveau BEPC — superviseurs pour entreprise de sécurité, dépôt le 20/12</a>
<a href="/post/44382">Niveau BAC+3 — une organisation humanitaire recrute 02 chargés de suivi</a>
<a href="/post/44370">Niveau BAC+2 — assistant administratif et comptable, Cotonou</a>
<a href="/post/44370">Niveau BAC+2 — assistant administratif et comptable, Cotonou</a>
<a href="/post/12">Voir</a>
<a href="/categorie/emploi">Emploi</a>
<a href="/post/44351/commentaires">Commentaires de l'offre, à ne pas prendre pour une offre</a>
</body></html>
"""


def test_emploisbenin_renverse_le_refus_de_novembre(monkeypatch):
    """En v4.16 j'avais écrit que ce site rendait sa liste en JavaScript. Remesuré le
    11/12/2026 : 15 liens au motif /post/<id>, tous titrés côté serveur. Le refus était
    faux, ou ne l'est plus — dans les deux cas, on corrige au lieu de le recopier."""
    _, motif = _motif("emploisbenin.bj")
    items = _lire("https://emploisbenin.bj/", motif, _PAGE_EMPLOISBENIN, monkeypatch)
    assert len(items) == 3, items
    assert all(i["titre"] for i in items)


def test_emploisbenin_ecarte_doublons_titres_courts_et_sous_pages(monkeypatch):
    _, motif = _motif("emploisbenin.bj")
    urls = [i["url"] for i in _lire(
        "https://emploisbenin.bj/", motif, _PAGE_EMPLOISBENIN, monkeypatch)]
    assert len(urls) == len(set(urls))                      # doublon écarté
    assert not any(u.endswith("/post/12") for u in urls)    # « Voir » : titre trop court
    assert not any("/commentaires" in u for u in urls)      # sous-page, pas une offre
    assert not any("/categorie/" in u for u in urls)        # rubrique


def test_emploisbenin_declaree_locale():
    src, _ = _motif("emploisbenin.bj")
    assert src["scope"] == "local"


# ── 3. jobartis.ga : les offres sont à la racine, les rubriques sous /emplois/ ───────────
_PAGE_JOBARTIS = """
<html><body>
<a href="/emplois/informatique-telecoms">L'informatique Et Les Télécoms</a>
<a href="/emplois/enseignement-formation-langues">L'Enseignement, La Formation Et Les Langues</a>
<a href="/emploi-un-etablissement-scolaire-international-coordinateur-pedagogique-libreville">
  Un établissement scolaire international recherche un coordinateur pédagogique, Libreville</a>
<a href="/emploi-un-groupe-energetique-economiste-junior-programme-international">
  Un groupe énergétique recrute un économiste junior pour son programme international</a>
<a href="/emploi-court">Court</a>
<a href="/emplois">Toutes les offres</a>
</body></html>
"""


def test_jobartis_prend_les_offres_et_pas_les_rubriques(monkeypatch):
    """Le piège du deuxième sondage : /emplois/<slug> renvoie les RUBRIQUES. Un motif trop
    large aurait transformé la source en annuaire de catégories."""
    _, motif = _motif("jobartis.ga")
    items = _lire("https://www.jobartis.ga/emplois", motif, _PAGE_JOBARTIS, monkeypatch)
    assert len(items) == 2, items
    assert all("/emploi-" in i["url"] for i in items)
    assert not any("/emplois/" in i["url"] for i in items)


def test_jobartis_gabon_nest_pas_declaree_locale():
    """Le Gabon n'est ni le Bénin ni la CEDEAO : une offre à Libreville n'est pas locale
    pour Cotonou. scope 'both' ne prend ni bonus ni malus dans search_sources."""
    src, _ = _motif("jobartis.ga")
    assert src["scope"] == "both", src


# ── 4. matchworks.app : structure bonne, offres périmées → déclarée mais inactive ────────
_PAGE_MATCHWORKS = """
<html><body>
<a href="/offres/categorie/emplois">Emplois</a>
<a href="/offres/categorie/stages">Stages</a>
<a href="/offres/vendeuse-une-boutique-de-pret-a-porter-bedacdfc">
  Une boutique de prêt-à-porter — vendeuse — date limite : 17 nov. 2026</a>
<a href="/offres/comptable-junior-un-cabinet-de-gestion-1a2b3c4d">
  Un cabinet de gestion — comptable junior — date limite : 17 nov. 2026</a>
<a href="/offres/x-aabbccdd">Court</a>
</body></html>
"""


def test_matchworks_structure_lisible_mais_source_inactive(monkeypatch):
    """Le motif marche — ce n'est pas lui qui bloque. Ce qui bloque, c'est que les 50 offres
    relevées affichaient toutes une date limite au 17 novembre 2026, soit trois semaines
    avant la mesure. Une source qui ne sert que du périmé fait postuler dans le vide."""
    src, motif = _motif("matchworks.app")
    items = _lire(src["url"], motif, _PAGE_MATCHWORKS, monkeypatch)
    assert len(items) == 2, items
    assert not any("/categorie/" in i["url"] for i in items)
    assert src["active_env"] == "ENABLE_MATCHWORKS"


def test_matchworks_absente_du_catalogue_actif_sans_sa_variable(monkeypatch):
    monkeypatch.delenv("ENABLE_MATCHWORKS", raising=False)
    actives = [s["url"] for s in catalogue.SOURCE_CATALOG
               if not s.get("active_env") or os.getenv(s["active_env"])]
    assert not any("matchworks" in u for u in actives)


def test_matchworks_presente_quand_la_variable_est_posee(monkeypatch):
    monkeypatch.setenv("ENABLE_MATCHWORKS", "1")
    actives = [s["url"] for s in catalogue.SOURCE_CATALOG
               if not s.get("active_env") or os.getenv(s["active_env"])]
    assert any("matchworks" in u for u in actives)


# ── 5. Novojob Côte d'Ivoire : le flux par pays, là où celui du Bénin reste vide ─────────
def test_novojob_deux_flux_pays_distincts():
    nj = {s["url"]: s for s in catalogue.SOURCE_CATALOG if "novojob" in s["url"]}
    assert len(nj) == 2, nj
    benin = next(s for u, s in nj.items() if "/benin/" in u)
    civ = next(s for u, s in nj.items() if "cote-d-ivoire" in u)
    assert benin["scope"] == "local"          # Cotonou, c'est local
    assert civ["scope"] == "both"             # Abidjan, non
    assert "kind" not in civ                  # vrai flux RSS, pas de lecture HTML


# ── 6. Garde-fous sur l'ensemble ─────────────────────────────────────────────────────────
def test_les_sites_refuses_restent_hors_du_catalogue():
    """Un refus mesuré ne doit pas réapparaître par distraction. indeed l'interdit dans ses
    conditions, setondji.org dans son robots.txt, les autres renvoient 403/503.

    `jobivoire.ci` a QUITTÉ cette liste le 18/12/2026, et c'est la bonne façon d'en sortir :
    par une mesure, pas par un oubli. Son refus portait sur sa page de liste, et il était
    exact ; c'est son PLAN DU SITE qui l'a ouvert. `jobbenin.com` reste ici — re-sondé le
    même jour en navigateur sans tête, la page se rend entièrement et ne contient aucune
    offre, dans aucune catégorie. `setondji.org` reste ici aussi, mais la raison a changé :
    ses offres existent (186 dans son sitemap), et son robots.txt interdit ce chemin."""
    urls = " ".join(s["url"] for s in catalogue.SOURCE_CATALOG)
    for refuse in ("jobbenin.com", "anpe.bj", "emploibenin.com",
                   "indeed.com", "jooble.org", "devex.com", "setondji.org",
                   "careers.au.int", "ecowas.int", "gdiz-benin.com", "optioncarriere.bj",
                   # Interdits par robots.txt, mesurés le 18/12/2026. L'API de Coursera
                   # répond parfaitement : c'est bien pour cela que ce garde-fou existe.
                   "api.coursera.org", "unjobs.org", "jobs.undp.org",
                   # Flux vivants, contenu hors sujet (spam de casino, actualité people).
                   "jobwebethiopia.com", "youthvillage.co.za"):
        assert refuse not in urls, refuse


def test_tout_motif_html_exige_une_marque_doffre_individuelle():
    """La leçon du deuxième sondage, transformée en garde-fou : tout motif de lecture HTML
    doit ancrer sa fin (\\$) pour ne pas happer les sous-pages, et exiger autre chose qu'un
    mot — un identifiant, une empreinte, un préfixe — sinon il ramène des rubriques."""
    htmls = [s for s in catalogue.SOURCE_CATALOG if s.get("kind") == "html"]
    assert len(htmls) >= 6, len(htmls)
    for s in htmls:
        m = s["motif"]
        assert m.endswith("$"), (s["url"], m)
        # « formation- » et « .html » ajoutés le 13/12 : la marque d'une fiche individuelle
        # n'est pas toujours un identifiant numérique. Ce qui compte est qu'elle distingue
        # une FICHE d'une rubrique — ici le préfixe du chemin et l'extension le font.
        #
        # Corrigé le 18/12/2026, et c'est la FAMILLE qui était mal décrite : la liste
        # cherchait la chaîne littérale « {1 », qui ne vaut que pour « {12,} » et « {14,} ».
        # Le motif de jobivoire exige un identifiant de neuf signes — « {9} » — ce qui est
        # exactement la même garantie, en plus strict, et le test le refusait. On cherche
        # désormais N'IMPORTE QUEL quantificateur de longueur, pas deux caractères choisis.
        assert re.search(r"\{\d", m) or any(
            marque in m for marque in (r"\d", "0-9a-f", "emploi-", "recrut",
                                       "formation-", r"\.html")) or s.get("garde_requete"), (s["url"], m)
        # `garde_requete` : l'identifiant vit après le « ? », hors du motif, et on le garde.


def test_chaque_source_declare_un_type_et_un_scope_connus():
    """Le scope est contraint : search_sources ne sait traiter que ces trois valeurs, et une
    quatrième passerait silencieusement sans bonus ni malus. Les types, eux, sont lus dans
    le catalogue plutôt que recopiés ici : le garde-fou sert à empêcher une FAUTE DE FRAPPE
    sur une source ajoutée, pas à figer la nomenclature."""
    # « formation » ajouté le 13/12/2026 : le catalogue n'avait AUCUNE source de ce type,
    # et tout ce que /formations renvoyait venait de la recherche web.
    types = set(catalogue.TYPES_DE_SOURCE)
    for s in catalogue.SOURCE_CATALOG:
        assert s["type"] in types, s
        assert s["scope"] in {"local", "intl", "both"}, s


# Les types de la nomenclature qu'AUCUNE source du catalogue ne porte, et la raison.
# Un type listé ici est un choix ; un type absent du catalogue ET d'ici est un oubli.
# Vide depuis la v4.66 : « stage » en est sorti le jour où les stages de l'ONU ont eu leur flux.
TYPES_SANS_SOURCE_ASSUMES: dict = {}


def test_chaque_type_est_porte_par_une_source_ou_assume_vide():
    """Constat du 20/12/2026, en comptant les sources par domaine pour le Propriétaire.

    Le compte affichait « stage : 0 » à côté de « emploi : 62 », ce qui se lit comme un trou de
    couverture. C'en est un en apparence seulement — mais j'ai moi-même dû relire quatre endroits
    du code pour m'en assurer, avec le code sous les yeux. Un chiffre qui demande une enquête pour
    être compris est un chiffre qui trompe.

    Même famille que la v4.57 (« un champ demandé doit servir ») : une valeur de nomenclature que
    rien ne porte doit porter sa raison, ou disparaître. Ce test oblige à écrire l'un ou l'autre.
    """
    portes = {s["type"] for s in catalogue.SOURCE_CATALOG if catalogue._source_active(s)}
    orphelins = [t for t in catalogue.TYPES_DE_SOURCE
                 if t not in portes and t not in TYPES_SANS_SOURCE_ASSUMES]
    assert not orphelins, (
        f"Ces types sont dans TYPES_DE_SOURCE sans qu'aucune source active les porte : "
        f"{orphelins}. Soit on ajoute une source de ce type, soit on l'inscrit dans "
        "TYPES_SANS_SOURCE_ASSUMES avec la raison — un domaine affiché à zéro se lit comme un "
        "manque, et fait chercher un trou qui n'existe pas.")
    # L'inverse aussi : un type « assumé vide » qui se remplit doit sortir de la liste, sinon
    # l'explication écrite devient fausse et personne ne le remarque.
    faux_vides = [t for t in TYPES_SANS_SOURCE_ASSUMES if t in portes]
    assert not faux_vides, (
        f"{faux_vides} a maintenant au moins une source active : retire-le de "
        "TYPES_SANS_SOURCE_ASSUMES, son explication ne décrit plus la réalité.")


# ══════════════════════════════════════════════════════════════════════════════════════════
# FORMATIONS · le trou le plus large du catalogue, comblé le 13/12/2026.
#
# L'audit du 12/12 a montré que SOURCE_CATALOG ne contenait AUCUNE source de type
# « formation ». Tout ce que `/formations` renvoyait venait de la recherche web — et
# l'invite du modèle nommait explicitement Coursera, edX, OpenClassrooms, AWS et Cisco.
# Une couturière qui demandait une formation recevait donc des MOOC de code.
# ══════════════════════════════════════════════════════════════════════════════════════════

def _formations():
    return [s for s in catalogue.SOURCE_CATALOG if s.get("type") == "formation"]


def test_le_catalogue_declare_des_sources_de_formation():
    """Le constat de départ : il n'y en avait aucune."""
    assert len(_formations()) >= 3, _formations()


def test_les_trois_lecteurs_sont_representes():
    """RSS, HTML et JSON. Le lecteur JSON est né de FUN-MOOC, dont la page est en
    JavaScript mais qui publie une API ouverte : sans lui, un catalogue entier de
    formations francophones gratuites restait invisible."""
    kinds = {s.get("kind") or "rss" for s in _formations()}
    assert {"rss", "html", "json"} <= kinds, kinds


_PAGE_EDUC = """
<html><body>
<a href="https://formation.educarriere.ci/formation-20980-devenir-technicien-de-securite-incendie-.html">
  DEVENIR TECHNICIEN DE SECURITE INCENDIE</a>
<a href="https://formation.educarriere.ci/formation-20975-assistant-comptable-et-gestion.html">
  ASSISTANT(E) COMPTABLE ET GESTION</a>
<a href="https://formation.educarriere.ci/formation-20975-assistant-comptable-et-gestion.html">
  ASSISTANT(E) COMPTABLE ET GESTION</a>
<a href="https://www.educarriere.ci/formations">Toutes les formations</a>
<a href="https://formation.educarriere.ci/formation-1-x.html">Voir</a>
</body></html>
"""


def test_educarriere_lit_de_vraies_fiches(monkeypatch):
    """Ce qui compte ici n'est pas le nombre, c'est le REGISTRE : sécurité incendie,
    comptabilité, logistique, paie. Du professionnel francophone ouest-africain."""
    src = next(s for s in _formations() if "educarriere" in s["url"])

    class _Client:
        async def get(self, u, **k):
            return _Rep(_PAGE_EDUC)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    items = _run(collecte.fetch_html_listing(src["url"], src["motif"]))
    assert len(items) == 2, items                       # doublon écarté
    assert all(i["titre"] for i in items)
    assert not any(u["url"].endswith("/formations") for u in items)   # pas la rubrique


def test_educarriere_ecarte_les_fiches_au_titre_trop_court(monkeypatch):
    src = next(s for s in _formations() if "educarriere" in s["url"])

    class _Client:
        async def get(self, u, **k):
            return _Rep(_PAGE_EDUC)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    urls = [i["url"] for i in _run(collecte.fetch_html_listing(src["url"], src["motif"]))]
    assert not any("formation-1-x" in u for u in urls)   # « Voir » : 4 caractères


class _RepJson:
    def __init__(self, data, code=200):
        self.status_code = code
        self._d = data
        self.content = json.dumps(data).encode("utf-8")

    def json(self):
        return self._d


def test_le_lecteur_json_ramene_les_cours_au_format_commun(monkeypatch):
    src = next(s for s in _formations() if s.get("kind") == "json")
    data = {"objects": [
        {"title": "Les fondamentaux de la prévention des risques au travail",
         "absolute_url": "/fr/cours/prevention-risques/", "introduction": "<p>Cours gratuit.</p>"},
        {"title": "Court", "absolute_url": "/fr/cours/x/", "introduction": ""},     # titre trop court
        {"title": "Hygiène et sécurité alimentaire en restauration",
         "absolute_url": "https://www.fun-mooc.fr/fr/cours/hygiene/", "introduction": ""},
    ]}

    class _Client:
        async def get(self, u, **k):
            return _RepJson(data)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    items = _run(collecte.fetch_json_listing(src["url"], src["chemin"], src["champs"]))
    assert len(items) == 2, items
    assert all(i["url"].startswith("https://") for i in items)   # URL relative complétée
    assert "<p>" not in items[0]["resume"]                       # HTML retiré du résumé


def test_le_lecteur_json_est_borne_en_taille(monkeypatch):
    """Même garde-fou que les flux XML : une réponse déraisonnable est ignorée, pas parsée."""
    src = next(s for s in _formations() if s.get("kind") == "json")

    class _Gros:
        status_code = 200
        content = b"x" * (collecte._FLUX_MAX_OCTETS + 1)

        def json(self):
            raise AssertionError("le corps n'aurait pas dû être lu")

    class _Client:
        async def get(self, u, **k):
            return _Gros()
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    assert _run(collecte.fetch_json_listing(src["url"], src["chemin"], src["champs"])) == []


def test_linvite_des_formations_ne_pousse_plus_vers_les_mooc_de_code():
    """L'invite nommait Coursera, edX, OpenClassrooms, Google, AWS, Cisco, (ISC)². Le modèle
    suivait la consigne : c'est l'invite qui était fausse. On ne nomme plus aucune plateforme,
    les sources décident."""
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    debut = src.index("Tu es conseiller en formation professionnelle")
    invite = src[debut:debut + 900]
    for plateforme in ("Coursera", "edX", "OpenClassrooms", "AWS", "Cisco", "(ISC)"):
        assert plateforme not in invite, plateforme
    assert "métier manuel" in invite or "manuel" in invite


def test_la_recherche_web_ne_dit_plus_en_ligne_par_defaut():
    """« en ligne » était écrit en dur dans la requête : chercher un centre de soudure à
    Cotonou partait donc chercher des MOOC."""
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    assert "meilleures formations certifications en ligne" not in src


# ── ANIP · une page en JavaScript lue par son API (18/12/2026) ───────────────────────────
# Le Propriétaire a demandé https://anip.bj/nous-rejoindre. La page servie ne contient AUCUN
# lien d'offre : 19 href, dont dix fragments JavaScript. Mesuré, puis contourné par la voie
# normale — l'API que cette page interroge. Les données ci-dessous sont la forme RÉELLE
# relevée ce jour-là, réduite à quatre articles.

def _anip():
    return next(s for s in catalogue.SOURCE_CATALOG if "anip" in s["url"])


_ANIP_DATA = {
    "data": [
        {"uid": "a37bc4a9", "name": "ADMINISTRATEUR DE BASE DE DONNEES",
         "slug": "administrateur_de_base_de_donnees",
         "type": {"name": "Recrutement", "slug": "recrutement"},
         "media": ["https://apiportail.anip.bj/media/120/1797519757_a.pdf"],
         "content": "<p><strong>Date&nbsp;limite&nbsp;pour&nbsp;postuler</strong>&nbsp;:"
                    "&nbsp;dimanche&nbsp;27&nbsp;décembre&nbsp;2026.</p>"},
        {"uid": "b1", "name": "INGENIEUR DevSecOps", "slug": "ingenieur-devsecops",
         "type": {"name": "Recrutement", "slug": "recrutement"},
         "media": ["https://apiportail.anip.bj/media/121/b.pdf"],
         "content": "<p>Date limite : 27 décembre 2026.</p>"},
        {"uid": "c1", "name": "COMPTABLE", "slug": "comptable",          # titre court, vrai poste
         "type": {"name": "Recrutement", "slug": "recrutement"},
         "media": ["https://apiportail.anip.bj/media/122/c.pdf"], "content": ""},
        {"uid": "d1", "name": "POSTE SANS AVIS PUBLIE", "slug": "sans-avis",
         "type": {"name": "Recrutement", "slug": "recrutement"},
         "media": [], "content": ""},                                    # pas de lien -> écarté
    ]
}


def _lire_anip(monkeypatch, data=None):
    src = _anip()

    class _Client:
        async def get(self, u, **k):
            return _RepJson(data if data is not None else _ANIP_DATA)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    return _run(collecte.fetch_json_listing(src["url"], src["chemin"], src["champs"],
                                        base_liens=src.get("base_liens", ""),
                                        titre_min=int(src.get("titre_min", 15))))


def test_anip_est_declaree_et_ne_demande_que_les_recrutements():
    """gouv.bj mélange recrutements et avis de marché, et il faut filtrer l'URL. L'ANIP
    sépare les deux à la source : on demande le type « Recrutement » et rien d'autre."""
    src = _anip()
    assert src["kind"] == "json" and src["type"] == "emploi" and src["scope"] == "local"
    assert "type=a2f369b7-1806-4831-9889-762198fe7b0f" in src["url"]
    assert src["chemin"] == "data"


def test_anip_chaque_offre_porte_son_propre_avis(monkeypatch):
    """Aucune offre n'a de page publique : le bouton ouvre le PDF. Si on pointait toutes les
    offres sur /nous-rejoindre, le dédoublon par URL n'en garderait qu'une sur dix."""
    items = _lire_anip(monkeypatch)
    liens = [i["url"] for i in items]
    assert len(liens) == len(set(liens)) == 3, items      # le poste sans avis est écarté
    assert all(u.endswith(".pdf") for u in liens)


def test_anip_un_titre_court_reste_une_offre(monkeypatch):
    """« COMPTABLE » fait 9 caractères. Le seuil de 15 vient du catalogue de formations,
    où les titres courts sont du bruit ; sur une source d'emplois officielle, c'est un poste."""
    titres = [i["titre"] for i in _lire_anip(monkeypatch)]
    assert "COMPTABLE" in titres


def test_anip_le_texte_arrive_lisible_et_la_date_limite_reste_trouvable(monkeypatch):
    """Le contenu est du HTML à entités. Sans décodage, l'utilisateur lisait
    « Date&nbsp;limite&nbsp;pour&nbsp;postuler » — et la lecture des dates limites, qui
    décide d'afficher ou non une offre périmée, ne retrouvait plus la date."""
    premier = _lire_anip(monkeypatch)[0]
    assert "&nbsp;" not in premier["resume"] and "<" not in premier["resume"]
    assert "Date limite pour postuler : dimanche 27 décembre 2026." in premier["resume"]


def test_anip_sans_api_aucune_invention(monkeypatch):
    """Si l'API ne répond pas, on ne retombe pas sur la page publique : on ne sert rien."""
    class _Client:
        async def get(self, u, **k):
            return _RepJson({}, code=503)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    src = _anip()
    assert _run(collecte.fetch_json_listing(src["url"], src["chemin"], src["champs"])) == []


# ── La famille : le texte venu d'une source extérieure ───────────────────────────────────

def test_le_texte_de_flux_decode_les_entites_et_normalise():
    f = collecte._texte_de_flux
    assert f("<p>Date&nbsp;limite&nbsp;: 27&nbsp;d\u00e9cembre</p>") == "Date limite : 27 décembre"
    assert f("Bac&nbsp;+&nbsp;3 &amp; plus") == "Bac + 3 & plus"
    assert f("A &lt;b&gt;gras&lt;/b&gt;") == "A <b>gras</b>"       # entités rendues, pas interprétées
    assert f(None) == "" and f("") == ""


@pytest.mark.parametrize("lecteur", ["rss", "html", "json"])
def test_aucun_lecteur_ne_laisse_passer_une_entite(monkeypatch, lecteur):
    """La correction du 18/12 porte sur la FAMILLE : les trois lecteurs de sources passent
    par le même nettoyage. Un seul d'entre eux l'oubliait, et c'était le lecteur JSON."""
    if lecteur == "rss":
        flux = ("<rss><channel><item><title>Chef&nbsp;de&nbsp;projet</title>"
                "<link>https://x.test/1</link>"
                "<description>Bac&nbsp;+&nbsp;5</description></item></channel></rss>")
        items = collecte._rss_regex(flux)
    elif lecteur == "html":
        page = ('<a href="/offres/chef-de-projet-numerique-senior-a-cotonou">'
                'Chef&nbsp;de&nbsp;projet&nbsp;num\u00e9rique senior</a>')

        class _Client:
            async def get(self, u, **k):
                return _Rep(page)
        monkeypatch.setattr(collecte, "http", lambda: _Client())
        items = _run(collecte.fetch_html_listing("https://x.test/offres",
                                             r"/offres/[a-z0-9][a-z0-9-]{12,}$"))
    else:
        items = _lire_anip(monkeypatch)
    assert items, lecteur
    for champ in ("titre", "resume"):
        assert not any("&nbsp;" in (i.get(champ) or "") for i in items), (lecteur, items)


def test_un_chemin_pointe_descend_dans_lobjet():
    """`media.0`, `type.name`, et une clé simple comme avant."""
    o = {"name": "X", "media": ["a.pdf", "b.pdf"], "type": {"name": "Recrutement"}}
    assert collecte._json_champ(o, "name") == "X"
    assert collecte._json_champ(o, "media.0") == "a.pdf"
    assert collecte._json_champ(o, "type.name") == "Recrutement"
    assert collecte._json_champ(o, "media.9") is None          # index hors liste
    assert collecte._json_champ(o, "absent.x") is None         # chemin inexistant
    assert collecte._json_champ(None, "name") is None


# ── LA FAMILLE ATOM, corrigée le 18/12/2026 ──────────────────────────────────────────────
# `fetch_rss` parcourait `root.iter("item")`. RSS 2.0 nomme ses entrées `<item>`, Atom les
# nomme `<entry>`, dans son propre espace de noms. Tout flux Atom se lisait donc « source
# calme, rien aujourd'hui » : 200, flux valide, zéro élément, aucun message. Ce n'était pas
# un défaut d'une source, c'était un défaut du lecteur — donc de TOUTES les sources Atom.
# Découvert sur opportunitiesforafricans.com/feed/atom/ : 25 Ko servis, 0 élément extrait.

_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Opportunités</title>
  <entry>
    <title>Bourse de master &#224; Dakar</title>
    <link rel="alternate" type="text/html" href="https://x.test/bourse-master-dakar"/>
    <link rel="replies" href="https://x.test/bourse-master-dakar#commentaires"/>
    <summary>Date&#160;limite&#160;: 27 d&#233;cembre</summary>
    <updated>2026-12-17T08:00:00Z</updated>
  </entry>
  <entry>
    <title>Stage ing&#233;nieur r&#233;seaux</title>
    <link href="https://x.test/stage-reseaux"/>
    <content>Bac&#160;+&#160;3</content>
    <published>2026-12-16T08:00:00Z</published>
  </entry>
</feed>"""

_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item><title>Bourse de master &#224; Dakar</title>
    <link>https://x.test/bourse-master-dakar</link>
    <description>Date&#160;limite&#160;: 27 d&#233;cembre</description>
    <pubDate>Wed, 17 Dec 2026 08:00:00 GMT</pubDate></item>
  <item><title>Stage ing&#233;nieur r&#233;seaux</title>
    <link>https://x.test/stage-reseaux</link>
    <description>Bac&#160;+&#160;3</description></item>
</channel></rss>"""


class _RepXml:
    def __init__(self, text, code=200):
        self.status_code = code
        self.text = text
        self.content = text.encode("utf-8")


def _lire_flux(monkeypatch, corps):
    class _Client:
        async def get(self, u, **k):
            return _RepXml(corps)
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    return _run(collecte.fetch_rss("https://x.test/feed"))


@pytest.mark.parametrize("format_", ["atom", "rss"])
def test_les_deux_formats_de_flux_donnent_le_meme_resultat(monkeypatch, format_):
    """Le test porte sur la famille : le MÊME contenu, servi dans les deux formats, doit
    ressortir identique. C'est ce qui empêche qu'un des deux redevienne muet."""
    items = _lire_flux(monkeypatch, _ATOM if format_ == "atom" else _RSS)
    assert len(items) == 2, (format_, items)
    assert items[0]["titre"] == "Bourse de master à Dakar"
    assert items[0]["url"] == "https://x.test/bourse-master-dakar"
    assert items[1]["titre"] == "Stage ingénieur réseaux"
    assert items[1]["url"] == "https://x.test/stage-reseaux"
    # Le résumé et la date aussi : Atom les nomme summary/content et updated/published.
    assert "27 décembre" in items[0]["resume"]
    assert items[0]["date"]
    assert not any("&nbsp;" in i["resume"] or "\u00a0" in i["resume"] for i in items)


def test_un_flux_atom_nest_plus_lu_comme_une_source_calme(monkeypatch):
    """Le symptôme exact du défaut : avant le 18/12, cette assertion rendait 0."""
    assert len(_lire_flux(monkeypatch, _ATOM)) > 0


def test_le_lien_atom_prefere_alternate_aux_commentaires():
    """Atom autorise plusieurs `<link>` par entrée. Servir le lien `replies` enverrait le
    candidat sur le fil de commentaires de l'annonce au lieu de l'annonce."""
    import xml.etree.ElementTree as ET
    racine = ET.fromstring(_ATOM)
    entrees = collecte._entrees_de_flux(racine)
    assert len(entrees) == 2
    assert collecte._lien_de_flux(entrees[0]) == "https://x.test/bourse-master-dakar"
    assert collecte._lien_de_flux(entrees[1]) == "https://x.test/stage-reseaux"


def test_le_parseur_tolerant_lit_aussi_atom():
    """Le secours regex sert quand le XML est mal formé. Il était, lui aussi, aveugle à Atom."""
    items = collecte._rss_regex(_ATOM)
    assert len(items) == 2, items
    assert items[0]["url"] == "https://x.test/bourse-master-dakar"
    assert collecte._rss_regex(_RSS)[0]["url"] == "https://x.test/bourse-master-dakar"


def test_un_xml_valide_sans_entree_retombe_sur_le_parseur_tolerant(monkeypatch):
    """Le cas qui a caché Atom pendant des semaines : pas d'exception, pas de corps illisible,
    juste une liste vide rendue sans un mot. Un XML dont on ne tire rien mérite un second
    essai, pas un silence."""
    bizarre = ('<?xml version="1.0"?><rss><channel>'
               '<item><title>Poste de comptable</title>'
               '<link>https://x.test/c</link></item></channel></rss>')
    assert len(_lire_flux(monkeypatch, bizarre)) == 1


def test_la_garde_de_taille_laisse_passer_le_plus_gros_flux_mesure():
    """Elle était posée sur une estimation (« ~900 Ko ») et refusait EN SILENCE le flux
    « Sales and Marketing » de We Work Remotely, 5,17 Mo, trente offres réelles. Mesuré le
    18/12/2026. La garde protège l'analyse XML, pas le téléchargement : httpx a déjà chargé
    le corps quand elle s'exécute."""
    assert collecte._FLUX_MAX_OCTETS >= 6 * 1024 * 1024
    assert collecte._FLUX_MAX_OCTETS <= 16 * 1024 * 1024       # une garde qui ne garde rien ne sert pas


# ── L'ÉLARGISSEMENT DU 18/12/2026 : ce que le catalogue doit respecter ────────────────────

def test_aucune_source_nest_declaree_deux_fois():
    """102 entrées écrites à la main et par compréhension : le doublon est l'erreur naturelle.
    Une source déclarée deux fois, c'est une requête payée deux fois à chaque cycle."""
    urls = [s["url"] for s in catalogue.SOURCE_CATALOG]
    doublons = {u for u in urls if urls.count(u) > 1}
    assert not doublons, f"sources déclarées deux fois : {sorted(doublons)}"
    # RENFORCÉ le 19/12/2026. Comparer les URL au caractère près laissait passer un doublon
    # réel : opportunitiesforyouth.org était déclarée DEUX fois, en « www. » et sans, et les
    # deux étaient interrogées à chaque cycle. Une redondance posée le 18/12 quand www
    # répondait 403 — et jamais retirée quand il s'est remis à répondre.
    vus = {}
    for u in urls:
        p = urlparse(u)
        cle = (p.netloc.lower().removeprefix("www."), p.path.rstrip("/"), p.query)
        vus.setdefault(cle, []).append(u)
    jumeaux = {k: v for k, v in vus.items() if len(v) > 1}
    assert not jumeaux, f"même flux déclaré sous deux adresses : {list(jumeaux.values())}"


def test_chaque_source_desactivee_dit_pourquoi_dans_le_code():
    """Une source derrière une variable d'environnement sans explication redevient un
    mystère au bout de deux semaines. Cinq sources ont été écartées le 18/12 ; chacune porte
    sa mesure en commentaire, et le nom de sa variable doit rappeler le site."""
    for s in catalogue.SOURCE_CATALOG:
        env = s.get("active_env")
        if not env:
            continue
        assert env.startswith("ENABLE_"), env
        assert env.isupper(), env


def test_toute_source_json_declare_de_quoi_etre_lue():
    """`kind: "json"` sans `chemin` ni `champs` se lit zéro élément, en silence."""
    for s in catalogue.SOURCE_CATALOG:
        if s.get("kind") != "json":
            continue
        assert "champs" in s and s["champs"].get("titre"), s["url"]
        assert "chemin" in s, s["url"]


def test_le_catalogue_couvre_ses_domaines_et_lemploi_passe_cinquante():
    """La demande du Propriétaire : « au moins 50 sources fonctionnelles dans chaque domaine ».
    L'emploi y est. Les autres non, et la page de référence le dit sans l'arrondir.
    Ce test verrouille ce qui est ACQUIS : chaque domaine déclaré reste servi, et l'emploi ne
    retombe pas sous 50 sans que la CI le dise.

    PLANCHERS REVUS le 19/12/2026, à la séparation du type « ong ». Le plancher d'« ong » était
    de 4 ; il est désormais de 2, parce que les 7 sources qui portaient ce mot se répartissent
    en 2 « ong » + 3 « financement » + 2 « benevolat ». **Abaisser un plancher n'est pas une
    régression ici** : aucune source n'a disparu, elles sont nommées pour ce qu'elles servent.
    On l'écrit parce qu'un plancher qui baisse sans explication est exactement ce qu'un
    garde-fou doit empêcher.

    Et on n'ajoute pas de plancher à 0 pour un domaine vide : un domaine du vocabulaire
    (« stage ») n'a pas à être peuplé pour que le vocabulaire soit juste."""
    actives = [s for s in catalogue.SOURCE_CATALOG if catalogue._source_active(s)]
    par_type = {}
    for s in actives:
        par_type[s["type"]] = par_type.get(s["type"], 0) + 1
    assert set(par_type) <= set(catalogue.TYPES_DE_SOURCE), par_type
    assert par_type["emploi"] >= 50, par_type
    for domaine in ("bourse", "formation"):
        assert par_type[domaine] >= 10, par_type
    for domaine in ("fellowship", "ong", "financement", "benevolat"):
        assert par_type.get(domaine, 0) >= 2, par_type


# ── LA FAMILLE « SOURCE GELÉE », mesurée le 19/12/2026 ────────────────────────────────────
# Une source peut passer TOUS les contrôles existants et rester nuisible : répondre 200,
# rendre douze éléments, et ne servir que des offres closes. C'est le cas mesuré sur les six
# rubriques de mladiinfo.eu (2019-2025 alors que son flux général est à jour). Les tests qui
# suivent portent sur la MESURE, pas sur mladiinfo : c'est elle qui doit tenir.

def test_une_date_de_flux_se_lit_en_rfc822_et_en_iso():
    """RSS date en RFC 822, Atom en ISO 8601. Un seul des deux formats lu, c'est la moitié du
    catalogue déclarée « sans date » — donc jamais jugée sur sa fraîcheur."""
    rfc = collecte.date_de_flux("Tue, 16 Dec 2026 08:30:00 +0000")
    iso = collecte.date_de_flux("2026-12-16T08:30:00Z")
    assert rfc is not None and iso is not None
    assert rfc.year == iso.year == 2026 and rfc.month == iso.month == 12
    assert rfc.tzinfo is not None and iso.tzinfo is not None   # jamais de datetime naïf
    assert collecte.date_de_flux("") is None
    assert collecte.date_de_flux("la semaine prochaine") is None


def test_un_flux_dont_les_offres_sont_closes_est_declare_gele():
    """Le cas mladiinfo, réduit à sa mesure : de vrais titres, de vraies dates, toutes vieilles."""
    vieux = [{"titre": "Emerging Voices Journalism Fellowship 2024",
              "date": "Mon, 15 Apr 2024 09:00:00 +0000"}] * 10
    assert collecte.flux_gele(vieux)
    datables, recents, annees = collecte.fraicheur_de_flux(vieux)
    assert (datables, recents, annees) == (10, 0, [2024])


def test_un_flux_a_jour_nest_pas_declare_gele():
    frais = [{"titre": "Bourse 2027", "date": _dt.datetime.now(
        _dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")}] * 10
    assert not collecte.flux_gele(frais)


def test_la_fenetre_de_fraicheur_est_glissante_et_non_calendaire():
    """Au 2 janvier, un flux sain ne contient que du mois précédent. Une règle « année en
    cours » le déclarerait gelé à tort et désactiverait des sources vivantes chaque 1er janvier.
    La fenêtre doit donc dépasser l'année : 400 jours couvrent le pire cas."""
    assert collecte.FLUX_FRAICHEUR_JOURS > 366
    hier = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=20)
    veille = [{"titre": "Appel de décembre",
               "date": hier.strftime("%a, %d %b %Y %H:%M:%S +0000")}] * 10
    assert not collecte.flux_gele(veille)


def test_un_flux_sans_aucune_date_nest_pas_condamne():
    """On ne déclare pas morte une source sur une mesure qu'on n'a pas pu faire. Plusieurs
    lecteurs HTML ne rendent aucune date : ils doivent rester jugés sur les autres critères."""
    sans_date = [{"titre": "Offre sans date", "date": ""}] * 10
    assert not collecte.flux_gele(sans_date)
    assert collecte.fraicheur_de_flux(sans_date) == (0, 0, [])
    assert not collecte.flux_gele([])


def test_les_deux_sondes_partagent_la_mesure_de_fraicheur():
    """Si chaque sonde avait sa copie du seuil, les deux divergeraient le jour où il bouge.
    Elles doivent lire celle de main, et la sonde du catalogue doit savoir dire « gelée »."""
    cand = (RACINE / "scripts" / "sonde-candidats.py").read_text(encoding="utf-8")
    srcs = (RACINE / "scripts" / "sonde-sources.py").read_text(encoding="utf-8")
    assert "collecte.FLUX_FRAICHEUR_JOURS" in cand and "collecte.fraicheur_de_flux" in cand
    assert "collecte.flux_gele" in srcs
    for texte in (cand, srcs):
        assert "gelee" in texte


def test_les_rubriques_gelees_mesurees_restent_hors_du_catalogue():
    """Elles passent robots.txt, le statut et la lecture des titres. Seule la date les écarte.
    Leur présence au catalogue ferait postuler dans le vide ; la mesure du 19/12 est écrite
    dans le code, et ce test interdit qu'on les rajoute par inadvertance."""
    feeds = " ".join(catalogue.SOURCE_FEEDS)
    for gelee in ("mladiinfo.eu/category/",
                  "scholars4dev.com/germany-scholarships",
                  "scholars4dev.com/training-scholarships",
                  "oyaop.com/opportunities/entrepreneurship-events",
                  "fellowships-and-scholarships/study-abroad"):
        assert gelee not in feeds, f"{gelee} est GELÉE : mesurée 2019-2025 le 19/12/2026"
    # Le flux GÉNÉRAL de mladiinfo, lui, est à jour : on ne jette pas le site avec sa rubrique.
    assert "https://mladiinfo.eu/feed/" in feeds


def test_aucune_source_ne_sert_les_offres_expirees_dun_site():
    """Famille de la source gelée, vue de l'autre bout : certains sites RANGENT eux-mêmes leurs
    offres closes dans une rubrique dédiée. `opportunitiescircle.com/expire-opportunities` est
    la première rencontrée (relevée le 19/12/2026 dans son category-sitemap.xml). Elle passerait
    toutes les sondes : elle répond, elle sert de vraies offres, et une page de rubrique n'a pas
    de date lisible — donc `flux_gele()` ne la condamnerait même pas. Rien d'autre que ce test
    ne l'arrête. On refuse le mot, pas seulement l'adresse : un autre site le nommera autrement,
    mais celui qui le nomme ainsi sera arrêté."""
    for url in catalogue.SOURCE_FEEDS:
        bas = url.lower()
        assert "expire" not in bas, f"{url} pointe une rubrique d'offres EXPIRÉES"


def test_les_places_libres_refusees_le_19_12_restent_libres():
    """Trois places sous le plafond ont été laissées vides par DÉCISION, pas par oubli, et une
    place vide est muette : rien ne rappelle pourquoi, et la passe suivante la remplira.
    Chacune est refusée pour une raison qui ne se mesure pas automatiquement — un type faux,
    un site qui recrute pour lui-même, une rubrique à trois éléments dont une offre de 2023.
    Ce test porte la décision, le code en porte le motif détaillé."""
    feeds = " ".join(catalogue.SOURCE_FEEDS)
    for refus, pourquoi in (
        ("scholars4dev.com/non-degree-scholarships", "sert des BOURSES, pas des formations"),
        ("scholars4dev.com/fellowship/", "3 éléments, dont une offre de 2023 et un article de liste"),
        ("opportunitiescircle.com/jobs", "ne sert que les recrutements du site lui-même"),
        ("opportunitiescircle.com/awards", "écartée au profit de summer-course : domaine plus pauvre"),
        ("opportunitydesk.org/category/awards-and-grants", "étiquette à moitié fausse"),
    ):
        assert refus not in feeds, f"{refus} avait été refusée le 19/12/2026 : {pourquoi}"


def test_un_financement_nest_pas_servi_a_qui_demande_un_emploi():
    """Famille de la séparation du 19/12/2026. Le type « ong » ne nommait pas un domaine mais un
    SECTEUR, et il était rangé AVEC « emploi » dans le filtre de `_feed_candidates`. Donc une
    subvention pour ONG et un appel à bénévoles remontaient à qui demandait un emploi.

    Ce test ne porte pas sur les sources mais sur le FILTRE, parce que c'est lui le défaut :
    remettre demain « financement » dans la branche emploi referait exactement le même tort,
    quelles que soient les sources déclarées."""
    admis = main._TYPES_PAR_BESOIN["emploi"]
    assert "ong" in admis, "un poste DANS une ONG est un emploi : il doit rester admis"
    for exclu in ("financement", "benevolat"):
        assert exclu not in admis, (
            f"« {exclu} » ne doit pas remonter à qui demande un emploi : une subvention de projet "
            "et un engagement non rémunéré ne sont pas des postes salariés")
    assert "financement" not in main._TYPES_PAR_BESOIN["bourse"], (
        "une subvention de PROJET n'est pas une bourse d'ÉTUDES")
    # Et la table est bien celle qui sert : même si la base rendait tout, rien ne passe.
    tout = [{"titre": t, "url": f"https://exemple.test/{t}", "type": t}
            for t in ("emploi", "ong", "stage", "bourse", "financement", "benevolat", "formation")]
    ancien = main.opp_store.search_sources
    main.opp_store.search_sources = lambda kws, **_: tout
    try:
        assert {o["type"] for o in main._feed_candidates(["x"], "emploi", None)} == {"emploi", "ong", "stage"}
        assert {o["type"] for o in main._feed_candidates(["x"], "bourse", None)} == {"bourse"}
    finally:
        main.opp_store.search_sources = ancien


def test_la_nomenclature_des_types_vit_en_un_seul_endroit():
    """La liste des types était recopiée à la main dans trois tests et deux branches de code.
    Une faute de frappe sur une source passait donc dans un fichier et pas dans l'autre, et
    ajouter un type obligeait à retrouver chaque copie. Posé le 19/12/2026 en séparant « ong ».
    On vérifie qu'aucun fichier ne réintroduit sa propre copie de la liste."""
    assert "financement" in catalogue.TYPES_DE_SOURCE and "benevolat" in catalogue.TYPES_DE_SOURCE
    racine = pathlib.Path(__file__).resolve().parent.parent
    # La chaîne cherchée est ASSEMBLÉE ici, et non écrite en clair : sa première version était
    # écrite en clair et ce test échouait sur lui-même — son propre code contenait la copie
    # qu'il interdit. Un garde-fou qui se déclenche sur sa propre définition ne garde rien.
    # Les mots sont écrits SANS guillemets ni virgules, donc la séquence cherchée n'apparaît
    # nulle part dans ce fichier : c'est la seule façon qu'un tel test ne se dénonce pas.
    copies = tuple(", ".join(f'"{t}"' for t in forme.split())
                   for forme in ("bourse emploi fellowship formation ong",
                                 "emploi bourse ong fellowship formation"))
    for rel in ("tests/test_sources_locales.py", "tests/test_units.py"):
        texte = (racine / rel).read_text(encoding="utf-8")
        for copie in copies:
            assert copie not in texte, (
                f"{rel} recopie la nomenclature : lis `catalogue.TYPES_DE_SOURCE` à la place")


def test_une_rubrique_sans_flux_est_lue_en_html_avec_son_motif():
    """`opportunitiescircle.com` a COUPÉ ses flux par rubrique : `/<rubrique>/feed/` y répond 200
    en servant du HTML, alors que son flux général est bien du RSS. Ces rubriques sont donc
    déclarées en `kind: "html"`, et leur motif exige un slug d'au moins 20 caractères — sans
    quoi les liens de rubrique, qui sont eux aussi des slugs à la racine, entreraient comme des
    offres (« Exchange Programs » fait 17 caractères et passerait le seuil de titre du lecteur).
    Le seuil est le garde-fou : ce test interdit qu'on l'abaisse sans le voir."""
    vues = 0
    for s in catalogue.SOURCE_CATALOG:
        if "opportunitiescircle.com" not in s["url"] or s.get("kind") == "archives":
            continue
        if s["url"].endswith("/feed/"):
            assert s.get("kind") in (None, "rss"), "le flux général de ce site est du vrai RSS"
            continue
        vues += 1
        assert s.get("kind") == "html", f"{s['url']} : ce site n'a plus de flux par rubrique"
        assert "{20,}" in s.get("motif", ""), (
            f"{s['url']} : le motif doit exiger un slug long, sinon les rubriques entrent "
            "comme des offres")
    assert vues == 4, f"4 rubriques attendues en HTML sur cet hôte, {vues} trouvées"
    # La cinquième, les stages, arrive par l'interface du site depuis la v5.3 : cent articles datés au lieu d'une liste de titres.
    assert any(s.get("kind") == "archives" and "opportunitiescircle.com" in s["url"] for s in catalogue.SOURCE_CATALOG)


def test_aucun_hote_ne_depasse_six_requetes_par_cycle():
    """Plafond posé le 19/12. La cadence du cron vit dans la crontab du VPS, pas dans le dépôt :
    on ignore combien de fois par jour chaque hôte serait frappé. Dix-sept requêtes par cycle
    sur un petit WordPress, c'est se comporter comme ce qu'on prétend ne pas être.
    Le 19/12, le calcul avait d'abord OUBLIÉ les flux déjà déclarés et trois hôtes passaient à
    sept : ce test compte le catalogue entier, flux déjà déclarés compris.

    RENFORCÉ le même jour : la première version de ce test ne normalisait pas l'hôte, donc
    « www.opportunitiesforyouth.org » et « opportunitiesforyouth.org » comptaient pour deux
    hôtes. Le test passait au vert pendant que la charge réelle sur ce site était de SEPT.
    Un garde-fou qui se laisse contourner par un « www. » ne garde rien."""
    # Par cycle, donc jour par jour : certaines sources ne se lisent qu'un jour sur sept (29/12/2026).
    trop = {}
    for jour in range(7):
        par_hote = Counter(urlparse(s["url"]).netloc.lower().removeprefix("www.") for s in catalogue.du_jour(jour))
        trop |= {h: n for h, n in par_hote.items() if n > 6}
    # Jobicy et We Work Remotely sont au-dessus par décision ÉCRITE du 18/12 : ce sont de gros
    # sites d'emploi dont les libellés de métier ne se recouvrent pas (0 à 36 % mesuré).
    trop = {h: n for h, n in trop.items() if not any(
        g in h for g in ("jobicy.com", "weworkremotely.com", "fun-mooc.fr"))}
    assert not trop, f"hôtes au-dessus du plafond de 6 requêtes par cycle : {trop}"


# ── Mesurées depuis le SERVEUR de production, le 24/12/2026 (v4.69) ──────────────────────────

class _Lent:
    """Un site qui dépasse le délai `pannes` fois, puis répond."""

    def __init__(self, pannes, statut=200):
        self.pannes, self.statut, self.appels = pannes, statut, 0

    async def get(self, url, **kw):
        self.appels += 1
        if self.appels <= self.pannes:
            raise httpx.ReadTimeout("")
        corps = "<rss><channel><item><title>Mécanicien tourneur</title><link>https://x.test/1</link></item></channel></rss>"
        return httpx.Response(self.statut, text=corps, request=httpx.Request("GET", url))


@pytest.mark.parametrize("pannes,statut,offres,appels", [
    (0, 200, 1, 1),
    (1, 200, 1, 2),      # Novojob Côte d'Ivoire : lent, puis répond
    (9, 200, 0, 2),      # un seul second essai, pas davantage
    (0, 403, 0, 1),      # un refus est une réponse : on n'insiste pas
])
def test_un_delai_depasse_a_droit_a_un_second_essai(monkeypatch, pannes, statut, offres, appels):
    site = _Lent(pannes, statut)
    monkeypatch.setattr(collecte, "http", lambda: site)
    assert len(_run(collecte.fetch_rss("https://x.test/feed"))) == offres
    assert site.appels == appels


def test_les_sources_qui_refusent_le_serveur_ne_reviennent_pas():
    """Elles répondent depuis une machine de développement : on les rajouterait de bonne foi."""
    for s in catalogue.SOURCE_CATALOG:
        assert "fundsforngos.org" not in s["url"] and "reliefweb.int/training" not in s["url"], s["url"]
