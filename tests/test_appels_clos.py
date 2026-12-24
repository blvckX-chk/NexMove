"""Un appel clos n'est pas proposé, et un appel invérifiable le dit (v4.71).

Capture du 24/12/2026 : `/formations cybersécurité` proposait deux appels d'avril 2025, dont un
présenté comme « ouvert ». La recherche web rend un extrait sans date, et rien n'ouvrait la page.
"""
import asyncio
import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main

JOUR = date(2026, 12, 24)
APPEL = "Appel à candidatures : formation en cybersécurité"


@pytest.mark.parametrize("titre,extrait,page,attendu", [
    # Une date limite passée suffit, même écrite sans année : elle se lit au jour de publication.
    ("Formation des jeunes filles", "", {"ok": True, "date": "2025-04-09",
     "corps": "Les inscriptions sont ouvertes jusqu’au 30 avril sur le portail."}, "clos"),
    (APPEL, "", {"ok": True, "date": "2025-04-09", "corps": "Postulez en ligne."}, "clos"),
    (APPEL + " 2025", "", {}, "clos"),
    # Encore ouvert, daté : rien à signaler.
    (APPEL, "", {"ok": True, "date": "2026-12-01", "corps": "Date limite : 15 janvier 2027."}, ""),
    (APPEL, "", {"ok": True, "date": "2026-12-01", "corps": "Postulez en ligne."}, ""),
    # Une école permanente ne disparaît pas parce que sa page est vieille.
    ("CAP soudure, centre de Cotonou", "", {"ok": True, "date": "2024-03-02", "corps": "Durée : 9 mois."},
     "Page datée du 2 mars 2024 : vérifie que c'est encore ouvert."),
    ("CAP soudure, centre de Cotonou", "", {"ok": True, "corps": "Durée : 9 mois."}, ""),
    # Page fermée aux robots : on ne devine pas, on prévient.
    (APPEL, "", {"ok": False}, "Je n'ai pas pu ouvrir la page : vérifie que l'appel est encore ouvert."),
    ("CAP soudure, centre de Cotonou", "", {"ok": False}, ""),
])
def test_ce_quon_sait_dune_annonce(titre, extrait, page, attendu):
    assert main._etat_de_lannonce(titre, extrait, page, JOUR) == attendu


def test_la_date_de_la_page_est_la_derniere_declaree():
    html = ('<meta property="article:published_time" content="2025-04-07T23:00:56+00:00">'
            '<script>{"datePublished":"2025-04-07T23:00","dateModified": "2025-05-02"}</script>')
    assert main._date_de_la_page(html) == "2025-05-02"
    assert main._date_de_la_page("<p>24 décembre 2026</p>") == "", "la date du jour en haut du site"


def _pages(monkeypatch, pages):
    lues = []

    async def _lit(url):
        lues.append(url)
        if pages[url] == "lente":
            await asyncio.sleep(5)
        return pages[url]
    monkeypatch.setattr(main, "fetch_url_text", _lit)
    monkeypatch.setattr(main, "_DELAI_LECTURE_PAGE", 0.05)
    main.cache.clear() if hasattr(main.cache, "clear") else None
    return lues


def test_on_ouvre_les_pages_du_web_jamais_celles_du_pool_ni_linkedin(monkeypatch):
    clos = {"ok": True, "date": "2025-04-09", "corps": ""}
    lues = _pages(monkeypatch, {"https://a.test/clos-1": clos, "https://a.test/lent-1": "lente"})
    gardes = asyncio.run(main._sans_les_clos([
        {"title": APPEL, "url": "https://a.test/clos-1"},
        {"title": APPEL, "url": "https://a.test/lent-1"},
        {"title": APPEL, "url": "https://b.test/pool", "_feed": True},
        {"title": APPEL, "url": "https://www.linkedin.com/jobs/view/1"},
    ]))
    assert sorted(lues) == ["https://a.test/clos-1", "https://a.test/lent-1"]
    assert [g["url"] for g in gardes] == ["https://a.test/lent-1", "https://b.test/pool",
                                         "https://www.linkedin.com/jobs/view/1"]
    assert "pas pu ouvrir" in gardes[0]["_a_verifier"] and "_a_verifier" not in gardes[1]


def test_formations_ecarte_le_clos_et_previent_sur_le_douteux(monkeypatch):
    _pages(monkeypatch, {"https://a.test/clos-2": {"ok": True, "date": "2025-04-09", "corps": ""},
                         "https://a.test/403-2": {"ok": False},
                         "https://a.test/ecole-2": {"ok": True, "corps": "Durée : 9 mois."}})
    vu = {}

    async def _web(q, n=6):
        return [{"title": APPEL, "url": "https://a.test/clos-2", "content": ""},
                {"title": APPEL + " pour les jeunes d'Afrique de l'Ouest", "url": "https://a.test/403-2", "content": ""},
                {"title": "Certificat en sécurité des réseaux", "url": "https://a.test/ecole-2", "content": ""}]

    async def _modele(system, prompt, **k):
        vu["prompt"] = prompt
        return {"formations": [
            {"titre": "Formation en cybersécurité pour les jeunes d'Afrique de l'Ouest et du Centre",
             "organisme": "ONU", "url": "https://a.test/403-2", "cout": "gratuit", "raison": "Appel ouvert aux jeunes."},
            {"titre": "Certificat en sécurité des réseaux", "organisme": "École", "url": "https://a.test/ecole-2",
             "cout": "payant", "raison": "Reconnu."}], "conseil": ""}
    monkeypatch.setattr(main, "tavily_search", _web)
    monkeypatch.setattr(main, "call_groq", _modele)
    s = {"user_id": "u2", "chat_id": "2", "channel": "telegram", "etape": "ACTIF",
         "onboarding_complete": True, "historique": [], "profil": {"preferences": {}}}
    msg, _ = asyncio.run(main.process_text_message(s, "/formations cybersécurité"))
    assert "clos-2" not in vu["prompt"], "un appel clos n'arrive même pas au modèle"
    assert msg.index("Certificat") < msg.index("Afrique de l'Ouest et du Centre"), "le vérifié d'abord"
    assert "⚠️ Je n'ai pas pu ouvrir la page" in msg
    assert "Appel ouvert" not in msg
    assert "Reconnu." in msg
