"""La nationalité ferme une offre dans TOUTES les listes, et la règle lit le français (v4.75).

Constaté le 24/12/2026 : le filtre ne vivait que dans la recherche d'offres, et ne lisait que
l'anglais. Sur seize annonces réservées, écrites en majorité comme on les écrit ici, treize passaient.
Les phrases « fermées » et « ouvertes » ci-dessous vont ensemble : écarter à tort cache une vraie chance.
"""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import collecte
import main
import sources_officielles as so


@pytest.mark.parametrize("titre", [
    "Formation gratuite réservée aux jeunes Ivoiriens", "Bourses pour les étudiants sénégalais 2027",
    "Programme de formation : être de nationalité camerounaise", "Appel à candidatures : ressortissants togolais uniquement",
    "Formation en couture pour les jeunes Burkinabè", "Concours ouvert aux citoyens maliens", "Bourse d'excellence destinée aux Marocains",
    "Formation ouverte aux Guinéens de 18 à 35 ans", "Réservé aux ressortissants de la CEMAC", "Bourses pour étudiants sud-africains en Afrique du Sud",
    "Être de nationalité française ou ressortissant de l'UE", "Bourse : femmes entrepreneures camerounaises et gabonaises",
    "Open to citizens of Ghana only", "Applicants must be South African", "Nationals of the European Union", "Training for Kenyan youth",
    "Citizens of ASEAN countries other than Singapore"])
def test_ferme_a_un_beninois(titre):
    assert main._restriction_de_nationalite({"title": titre}, "Bénin")


@pytest.mark.parametrize("titre", [
    "Cours de cuisine ivoirienne", "Bourses du gouvernement marocain pour étudiants africains", "École sénégalaise de coiffure",
    "Bourse pour étudiants béninois et togolais", "Bourses ouvertes aux étudiants français et étrangers", "Centre de formation franco-ivoirien",
    "Ouvert à toutes les nationalités, y compris ivoirienne", "Entreprise ivoirienne recherche stagiaires", "Ressortissants des pays de l'UEMOA",
    "Citizens of ECOWAS member states", "Citizens of any country can apply", "De nationalité béninoise ou résidant au Bénin",
    # Le public du poste n'est pas le candidat ; « aux Philippines » est un lieu.
    "Professeur de français pour étudiants chinois", "English teacher for Chinese students", "Stage aux Philippines",
    # On parle d'eux, on ne leur réserve rien.
    "Les ressortissants de l'UE n'ont pas besoin de visa", "EU citizens : no tuition fees"])
def test_ouvert_a_un_beninois(titre):
    assert not main._restriction_de_nationalite({"title": titre}, "Bénin"), titre


def test_les_deux_congo_se_partagent_le_mot_congolais():
    for pays in ("Congo", "RD Congo"):
        assert not main._restriction_de_nationalite({"title": "Bourse pour les étudiants congolais"}, so.nom_pays(so.iso_du_nom(pays))), pays


def test_le_nom_du_site_nouvre_rien():
    offre = {"title": "Bursary for South African Students - After School Africa", "url": "https://www.afterschoolafrica.com/x"}
    assert main._restriction_de_nationalite(offre, "Bénin")
    assert not main._restriction_de_nationalite({**offre, "title": "Bursary for South African Students - all over Africa"}, "Bénin")


@pytest.mark.parametrize("article,attendu", [
    ("To be eligible, applicants must be South African citizens with a valid ID.", {"za"}),
    ("Conditions : être de nationalité ivoirienne, avoir moins de 30 ans.", {"ci"}),
    ("Be a citizen of the Federal Republic of Nigeria and reside in Nigeria. Eligibility criteria apply.", {"ng"}),
    # Une page raconte aussi mille choses qui ne sont pas des conditions.
    ("Les ressortissants français sont nombreux dans la ville. Le campus compte trois bibliothèques.", set()),
    ("Applicants must be South African or international students enrolled here.", set()),
    ("Eligible: citizens of countries in Asia and the Pacific, including Russia.", set()),
    ("Applicants must be Ghanaian. The award covers visa and tuition fees.", {"gh"}),
    ("EU citizens must not pay tuition fees.", set())])
def test_condition_lue_dans_un_article(article, attendu):
    assert so.pays_exiges(article, corps=True)[0] == attendu


FLUX = """<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>Bourse des Mines 2027</title><link>https://f.test/mines</link><description>Bourse complète.</description>
<content:encoded><![CDATA[<p>Conditions : être de nationalité ivoirienne et avoir le bac.</p>]]></content:encoded></item>
<item><title>Bourse du Lac 2027</title><link>https://f.test/lac</link><description>Bourse complète.</description>
<content:encoded><![CDATA[<p>Ouverte à toutes les nationalités.</p>]]></content:encoded></item></channel></rss>"""


def test_la_collecte_lit_la_condition_dans_larticle(monkeypatch, tmp_path):
    """Le titre et le résumé ne disent rien : seul l'article, livré avec le flux, le dit."""
    class _Rep:
        status_code, content, text = 200, FLUX.encode(), FLUX

    async def _page(url, delai):
        return _Rep()
    monkeypatch.setattr(collecte, "_page", _page)
    magasin = db.OppStore(str(tmp_path / "s.db"))
    for o in asyncio.run(collecte.fetch_rss("https://f.test/feed")):
        magasin.add_source({**o, "type": "bourse", "scope": "both"})
    servies = {iso: {o["url"] for o in magasin.search_sources(["bourse"], types=("bourse",), candidat={"iso": iso})} for iso in ("bj", "ci", "")}
    assert servies["bj"] == {"https://f.test/lac"}
    assert servies["ci"] == servies[""] == {"https://f.test/lac", "https://f.test/mines"}


def _formations(monkeypatch, tmp_path, web, pool=(), pages=None, nationalite="béninoise"):
    vu = {}
    magasin = db.OppStore(str(tmp_path / "s.db"))
    for titre, url in pool:
        magasin.add_source({"titre": titre, "url": url, "resume": "", "type": "formation", "scope": "both"})

    async def _web(q, n=6):
        return [{"title": t, "url": u, "content": ""} for t, u in web]

    async def _lit(url):
        return {"ok": True, "corps": (pages or {}).get(url, "Durée : 9 mois.")}

    async def _modele(system, prompt, **k):
        vu["prompt"] = prompt
        return {"formations": [{"titre": t, "organisme": "Centre", "url": u, "cout": "gratuit"} for t, u in web if u in prompt], "conseil": ""}
    for nom, f in (("opp_store", magasin), ("tavily_search", _web), ("fetch_url_text", _lit), ("call_groq", _modele)):
        monkeypatch.setattr(main, nom, f)
    s = {"user_id": "u9", "chat_id": "9", "channel": "telegram", "etape": "ACTIF", "onboarding_complete": True, "historique": [],
         "profil": {"preferences": {"nationalite": nationalite}}}
    msg, _ = asyncio.run(main.process_text_message(s, "/formations couture"))
    return msg, vu["prompt"]


def test_formations_ecarte_ce_qui_est_reserve_a_dautres(monkeypatch, tmp_path):
    web = [("Formation en couture pour les jeunes Ivoiriens", "https://a.test/ci-1"), ("Atelier de couture à Porto-Novo", "https://a.test/bj-1")]
    pool = [("Couture réservée aux ressortissants maliens", "https://p.test/ml-1"), ("Couture et broderie", "https://p.test/ok-1")]
    msg, prompt = _formations(monkeypatch, tmp_path, web, pool)
    assert "ci-1" not in prompt and "ml-1" not in prompt, "le modèle ne doit même pas les voir"
    assert "bj-1" in prompt and "ok-1" in prompt and "Porto-Novo" in msg


def test_les_places_du_pool_ne_vont_pas_a_des_formations_fermees(monkeypatch, tmp_path):
    """Huit places. Écartées APRÈS la coupe, huit formations fermées auraient caché la seule ouverte."""
    pool = [(f"Couture {i} réservée aux ressortissants maliens", f"https://p{i}.test/ml") for i in range(8)]
    _, prompt = _formations(monkeypatch, tmp_path, [], [("Couture pour débutants", "https://p.test/ouverte"), *pool])
    assert "p.test/ouverte" in prompt and "/ml" not in prompt


def test_formations_garde_pour_qui_y_a_droit(monkeypatch, tmp_path):
    web = [("Formation en couture pour les jeunes Ivoiriens", "https://a.test/ci-2")]
    assert "ci-2" in _formations(monkeypatch, tmp_path, web, nationalite="ivoirienne")[1]


def test_formations_previent_quand_seule_la_page_le_dit(monkeypatch, tmp_path):
    web = [("Certificat de couture industrielle", "https://a.test/page-3")]
    msg, _ = _formations(monkeypatch, tmp_path, web, pages={"https://a.test/page-3": "Conditions : être de nationalité ivoirienne."})
    assert "⚠️ La page pose une condition de nationalité (Côte d'Ivoire)" in msg


def test_les_conseils_passent_par_la_meme_regle(monkeypatch):
    vu = {}

    async def _web(q, n=6):
        return [{"title": "Bourses pour les étudiants marocains", "url": "https://a.test/ma", "content": ""},
                {"title": "Écoles de commerce à Cotonou", "url": "https://a.test/bj", "content": ""}]

    async def _modele(system, prompt, **k):
        vu["prompt"] = prompt
        return {"intro": "ok", "points": []}
    monkeypatch.setattr(main, "tavily_search", _web)
    monkeypatch.setattr(main, "call_groq", _modele)
    asyncio.run(main.conseil_grounded({"preferences": {"nationalite": "béninoise"}}, "T", "q", "c"))
    assert "a.test/bj" in vu["prompt"] and "a.test/ma" not in vu["prompt"]
