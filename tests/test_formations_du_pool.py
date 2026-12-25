"""`/formations` puise dans les annonces déjà collectées (v4.70).

Avant, la commande relisait en direct les 21 sources de formation, l'une après l'autre, pendant que
la personne attendait (13 s le 24/12/2026), puis n'en gardait que la première. En cherchant pourquoi,
on a trouvé pire : les liens de FUN-MOOC étaient morts et plus de la moitié de ses cours fermés.
"""
import asyncio
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import catalogue
import collecte
import main


def _cours(titre, url, type_="formation", resume="gratuit"):
    return {"titre": titre, "url": url, "resume": resume, "type": type_, "scope": "both"}


@pytest.fixture()
def pool(monkeypatch, tmp_path):
    magasin = db.OppStore(str(tmp_path / "s.db"))
    monkeypatch.setattr(main, "opp_store", magasin)
    return magasin


def _demande(monkeypatch, texte):
    """Joue la commande sans réseau. Rend le message et ce que le modèle a reçu."""
    vu = {}

    async def _web(q, n=6):
        return [{"title": f"Page {i}", "url": f"https://web.test/{i}", "content": ""} for i in range(9)]

    async def _modele(system, prompt, **k):
        vu["prompt"] = prompt
        return {"formations": [{"titre": "Soudure à l'arc pour débutants", "organisme": "Centre",
                                "url": "https://a.test/soudure", "cout": "gratuit"}], "conseil": ""}

    async def _interdit(source):
        raise AssertionError(f"lecture en direct de {source['url']} pendant que la personne attend")
    monkeypatch.setattr(main, "tavily_search", _web)
    monkeypatch.setattr(main, "call_groq", _modele)
    monkeypatch.setattr(collecte, "lire_source", _interdit)
    s = {"user_id": "u1", "chat_id": "1", "channel": "telegram", "etape": "ACTIF",
         "onboarding_complete": True, "historique": [], "profil": {"preferences": {}}}
    msg, _ = asyncio.run(main.process_text_message(s, texte))
    return msg, vu["prompt"]


def test_formations_ne_lit_aucune_source_en_direct_et_sert_le_pool(monkeypatch, pool):
    pool.add_source(_cours("Soudure à l'arc pour débutants", "https://a.test/soudure"))
    pool.add_source(_cours("Pâtisserie fine", "https://a.test/patisserie"))
    pool.add_source(_cours("Soudeur qualifié", "https://a.test/poste", type_="emploi"))
    msg, prompt = _demande(monkeypatch, "/formations soudure à Cotonou")
    assert "https://a.test/soudure" in prompt
    assert "patisserie" not in prompt, "hors sujet"
    assert "a.test/poste" not in prompt, "un emploi n'est pas une formation"
    assert "Soudure à l'arc" in msg


def test_le_pool_garde_ses_places_face_au_web(monkeypatch, pool):
    for i in range(8):
        pool.add_source(_cours(f"Soudure niveau {i}", f"https://s{i}.test/c"))
    _, prompt = _demande(monkeypatch, "/formations soudure")
    assert prompt.count("https://web.test/") == 6 and prompt.count(".test/c |") == 8


@pytest.mark.parametrize("demande,sujets", [
    ("soudure à Cotonou", ["soudure"]),
    ("gratuite en hacking", ["hacking"]),
    ("marketing digital en ligne", ["marketing digital"]),
    ("aide à la personne", ["aide à la personne"]),
    ("data, excel", ["data", "excel"]),
    ("gratuite", []),          # aucun métier : mieux vaut le web seul que des cours au hasard
])
def test_le_metier_est_isole_de_la_forme_et_du_lieu(demande, sujets):
    assert main._sujets_formation(demande) == sujets


# ── FUN-MOOC : des liens qui s'ouvrent, des cours où l'on peut s'inscrire ────────────────

def _lire_fun(monkeypatch, objets):
    class _Rep:
        status_code = 200
        content = b"{}"

        def json(self):
            return {"objects": objets}

    class _Client:
        async def get(self, u, **k):
            return _Rep()
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    src = next(s for s in catalogue.SOURCE_CATALOG if "fun-mooc.fr" in s["url"])
    return asyncio.run(collecte.lire_source(src))


def _fun(n, etat=0, **plus):
    return {"title": f"Les fondamentaux du métier, partie {n}", "absolute_url": f"/fr/cours/c{n}/",
            "state": {"priority": etat}, "offer": "free", "duration": "3 semaines", **plus}


def test_un_lien_relatif_garde_sa_barre(monkeypatch):
    [c] = _lire_fun(monkeypatch, [_fun(1)])
    assert c["url"] == "https://www.fun-mooc.fr/fr/cours/c1/"
    assert c["resume"] == "gratuit · 3 semaines"


def test_un_cours_ferme_nest_pas_propose(monkeypatch):
    lus = _lire_fun(monkeypatch, [_fun(n, etat=n) for n in range(8)])
    assert [c["url"][-3:-1] for c in lus] == ["c0", "c1", "c2", "c3"]


def test_la_page_entiere_est_lue(monkeypatch):
    """50 cours par page demandés, 40 lus : un cours sur cinq était perdu."""
    assert len(_lire_fun(monkeypatch, [_fun(n) for n in range(50)])) == 50


def test_les_liens_morts_deja_enregistres_sont_repares(tmp_path):
    chemin = str(tmp_path / "s.db")
    mort, bon = "https://www.fun-mooc.frfr/cours/c1/", "https://www.fun-mooc.fr/fr/cours/c1/"
    pool, liens = db.OppStore(chemin), db.LinkStore(chemin)
    pool.add_source(_cours("Cours au lien mort", mort))
    pool.add_source(_cours("Cours sain", "https://a.test/1"))
    pool.add("u1", {"titre": "Cours gardé", "url": mort, "type": "formation"})
    code = liens.shorten(mort)
    db.OppStore(chemin), db.LinkStore(chemin)          # le redémarrage
    con = sqlite3.connect(chemin)
    assert con.execute("SELECT url FROM sources_offres").fetchall() == [("https://a.test/1",)]
    assert con.execute("SELECT url FROM offres").fetchall() == [(bon,)]
    assert con.execute("SELECT url FROM links WHERE code=?", (code.rsplit("/", 1)[-1],)).fetchall() == [(bon,)]
    con.close()


def test_la_sonde_voit_un_lien_vers_un_site_inexistant(monkeypatch):
    """Elle comptait FUN-MOOC « OK » : elle regardait le nombre d'annonces, pas où elles mènent."""
    import importlib.util
    chemin = os.path.join(os.path.dirname(__file__), "..", "scripts", "sonde-sources.py")
    spec = importlib.util.spec_from_file_location("sonde_sources", chemin)
    sonde = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sonde)

    async def _essai():
        async def _dns(hote, port):
            if hote.endswith("frfr"):
                raise sonde.socket.gaierror(sonde.socket.EAI_NONAME, "inconnu")
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", _dns)
        return await sonde._hotes_inconnus([{"url": "https://www.fun-mooc.frfr/x"}, {"url": "https://a.test/"}])
    assert asyncio.run(_essai()) == ["www.fun-mooc.frfr"]
