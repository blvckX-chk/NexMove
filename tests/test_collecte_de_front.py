"""La collecte lit plusieurs sources à la fois, sans brusquer un site, et dit lesquelles se taisent.

171 sources lues l'une après l'autre attendaient 231 secondes de réponses (26/12/2026). Quatorze ne donnaient
plus rien, et rien ne le disait : les offres d'un pays disparaissent sans bruit.
"""
import asyncio
import pathlib
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import httpx
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "api"))
import collecte
import db
import main
import surveillance as sv


@pytest.fixture(autouse=True)
def base(tmp_path, monkeypatch):
    """Une mémoire neuve à chaque test, partagée par `main` et `surveillance` comme en production."""
    neuve = db.Cache(str(tmp_path / "s.db"))
    monkeypatch.setattr(db, "cache", neuve)
    monkeypatch.setattr(main, "cache", neuve)
    monkeypatch.setattr(sv, "_base_en_panne", False)
    monkeypatch.setattr(sv, "disque", lambda: "")
    return neuve


def _lit_tout(sources):
    async def _tout():
        return [x async for x in collecte.lire_de_front(sources)]
    return asyncio.run(_tout())


def test_plusieurs_sites_a_la_fois_mais_une_seule_demande_par_site(monkeypatch):
    en_cours, pic, pic_site = Counter(), 0, 0

    async def _lire(s):
        nonlocal pic, pic_site
        site = s["url"].split("/")[2]
        en_cours[site] += 1
        pic, pic_site = max(pic, sum(en_cours.values())), max(pic_site, en_cours[site])
        await asyncio.sleep(0.01)
        en_cours[site] -= 1
        return [{"titre": s["url"]}]
    monkeypatch.setattr(collecte, "lire_source", _lire)
    sources = [{"url": f"https://site{k % 20}.test/{k}"} for k in range(100)]
    lues = _lit_tout(sources)
    assert sorted(s["url"] for s, _ in lues) == sorted(s["url"] for s in sources) and all(o for _, o in lues)
    assert pic == collecte.DE_FRONT and pic_site == 1


def test_une_source_en_defaut_ou_sans_fin_ne_bloque_pas_les_autres(monkeypatch):
    async def _lire(s):
        if "casse" in s["url"]:
            raise ValueError("forme inconnue")
        if "lente" in s["url"]:
            await asyncio.sleep(60)
        return [{"titre": "ok"}]
    monkeypatch.setattr(collecte, "lire_source", _lire)
    monkeypatch.setattr(collecte, "DELAI_SOURCE_S", 0.05)
    debut = time.monotonic()
    lues = {s["url"]: len(o) for s, o in _lit_tout([{"url": f"https://{x}.test/"} for x in ("casse", "lente", "a", "b")])}
    assert lues == {"https://casse.test/": 0, "https://lente.test/": 0, "https://a.test/": 1, "https://b.test/": 1}
    assert time.monotonic() - debut < 5


@pytest.mark.parametrize("lire", [
    lambda u: collecte.fetch_json_listing(u, "data", {"titre": "t", "url": "u"}, titre_min=3),
    lambda u: collecte.lire_source({"url": u, "kind": "onu"}),
    lambda u: collecte.fetch_rss(u),
    lambda u: collecte.fetch_html_listing(u, "offre"),
])
def test_chaque_lecteur_retente_une_fois_apres_une_coupure(monkeypatch, lire):
    """Deux lecteurs sur quatre abandonnaient à la première coupure : l'offre sautait un jour."""
    essais = []

    class _Client:
        async def get(self, url, **k):
            essais.append(url)
            if len(essais) == 1:
                raise httpx.ConnectTimeout("coupure")
            return httpx.Response(200, text="{}", request=httpx.Request("GET", url))
    monkeypatch.setattr(collecte, "http", lambda: _Client())
    asyncio.run(lire("https://a.test/x"))
    assert len(essais) == 2


def _il_y_a(jours):
    return (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat()


def test_une_source_muette_se_signale_apres_quatre_jours(base):
    sv.noter_sources("catalogue", {"a": 3, "b": 0})
    assert sv.sources_muettes() == [] and "*1* sur 2" in sv.ligne_sources() and "muettes" not in sv.ligne_sources()
    vues = base.get("_sources")
    vues["catalogue"]["b"]["muette"] = _il_y_a(6)
    base.set("_sources", vues, ttl=9999)
    sv.noter_sources("catalogue", {"a": 3, "b": 0})                # toujours muette : la date de départ reste
    sv.noter_sources("api", {"remotive": 12})                      # un lot n'efface pas l'autre
    assert sv.sources_muettes() == [("b", 6)] and "1 muettes" in sv.ligne_sources() and "*2* sur 3" in sv.ligne_sources()
    assert "- 6 jours · b" in main._rapport_testeurs()
    sv.noter_sources("catalogue", {"a": 3, "b": 1})
    assert sv.sources_muettes() == [] and "_Aucune. " in main._rapport_testeurs().split("## 9.")[1]


def test_aucune_collecte_ne_se_lit_plus_comme_aucun_souci(base):
    """« Aucune source muette » s'écrivait aussi sur un serveur où la collecte n'avait jamais tourné."""
    assert "Aucune collecte vue" in main._rapport_testeurs().split("## 9.")[1]


def test_quelques_silences_ne_sont_pas_une_panne_mais_la_moitie_si(base):
    sv.noter_sources("catalogue", {str(k): int(k > 3) for k in range(20)})
    assert sv.soucis_des_sources() == {}
    sv.noter_sources("catalogue", {str(k): int(k > 15) for k in range(20)})
    assert "seulement 4 sources sur 20" in sv.soucis_des_sources()["sources"]


def test_la_collecte_range_et_note_chaque_source(base, monkeypatch):
    async def _lire(s):
        return [] if s["url"].startswith("https://b") else [{"titre": "Bourse Eiffel", "url": s["url"] + "1"},
                                                            {"titre": "Publicité", "url": s["url"] + "2"}]
    rangees = []

    async def _range(offres):
        rangees.extend(offres)
        return len(offres)
    monkeypatch.setattr(collecte, "lire_source", _lire)
    monkeypatch.setattr(main, "_range_au_pool", _range)
    monkeypatch.setattr(main.catalogue, "SOURCE_FEEDS", ["https://a.test/", "https://b.test/"])
    monkeypatch.setattr(main.catalogue, "_SOURCE_META", {"https://a.test/": {"url": "https://a.test/", "sauf": "^Publi"}})
    assert asyncio.run(main.ingest_feeds()) == 1 and [o["titre"] for o in rangees] == ["Bourse Eiffel"]
    assert {u: v["n"] for u, v in base.get("_sources")["catalogue"].items()} == {"https://a.test/": 2, "https://b.test/": 0}


def test_une_source_hebdomadaire_garde_son_etat_et_ne_passe_pas_pour_muette(base):
    sv.noter_sources("catalogue", {"a": 3, "hebdo": 0})
    vues = base.get("_sources")
    vues["catalogue"]["hebdo"] |= {"muette": _il_y_a(5), "lue": _il_y_a(5)}
    base.set("_sources", vues, ttl=9999)
    sv.noter_sources("catalogue", {"a": 3}, ["a", "hebdo"])
    assert "hebdo" in base.get("_sources")["catalogue"] and sv.sources_muettes() == []
    sv.noter_sources("catalogue", {"a": 3, "hebdo": 0}, ["a", "hebdo"])
    assert sv.sources_muettes() == [("hebdo", 5)], "relue, et toujours vide"
    sv.noter_sources("catalogue", {"a": 3}, ["a"])
    assert "hebdo" not in base.get("_sources")["catalogue"], "retirée du catalogue, elle sort du suivi"


@pytest.mark.parametrize("carte, titre, fin", [
    ("EXCLUSIF Multiple Niveau BAC+5 Structure Essai recrute 14 agents 05 janv. 2027 0 Voir plus", "Structure Essai recrute 14 agents", "2027-01-05"),
    ("Structure Essai recrute : Comptable, Cotonou (avant le 7 janvier 2027)", "Structure Essai recrute : Comptable, Cotonou", "2027-01-07"),
    ("Structure Essai recrute 20 caissiers (H/F), avant le 1er février 2027", "Structure Essai recrute 20 caissiers (H/F)", "2027-02-01"),
    ("Structure Essai recrute un agent Non spécifié 0 Voir plus", "Structure Essai recrute un agent", ""),
    ("International Trade Officer", "International Trade Officer", ""), ("Bilan 2026", "Bilan 2026", "")])
def test_le_titre_dune_carte_perd_ses_etiquettes_et_rend_sa_date(carte, titre, fin):
    assert collecte.titre_de_carte(carte) == (titre, fin)


def test_les_sources_se_partagent_la_semaine():
    par_jour = [{s["url"] for s in main.catalogue.du_jour(j)} for j in range(7)]
    assert set().union(*par_jour) == set(main.catalogue.SOURCE_FEEDS), "aucune source n'est oubliée"
    assert all(any("/pays/bj/" in u for u in jour) for jour in par_jour), "le Bénin, chaque matin"


def test_un_flux_ne_garde_que_ses_annonces(monkeypatch):
    async def _flux(u):
        return [{"titre": t, "url": f"https://vueradar.org/{t}/x/"} for t in ("offres", "entreprise", "opportunite")]
    monkeypatch.setattr(collecte, "fetch_rss", _flux)
    lues = asyncio.run(collecte.lire_source({"url": "https://vueradar.org/pays/bj/feed/", "motif": r"/offres/"}))
    assert [o["titre"] for o in lues] == ["offres"] and len(asyncio.run(collecte.lire_source({"url": "https://a.test/feed/"}))) == 3


def test_un_titre_mieux_nettoye_corrige_lancien_jamais_linverse(tmp_path):
    """Les cartes déjà en base gardaient « EXCLUSIF … 0 Voir plus » pour toujours : une annonce connue ne voyait plus son titre changer."""
    st = db.OppStore(str(tmp_path / "t.db"))
    propre, sale = "Structure Essai recrute 14 agents", "EXCLUSIF Structure Essai recrute 14 agents 0 Voir plus"
    for titre in (sale, propre, sale):
        st.add_source({"titre": titre, "url": "https://x.test/1", "type": "emploi"})
    with sqlite3.connect(tmp_path / "t.db") as con:
        assert con.execute("SELECT titre FROM sources_offres").fetchall() == [(propre,)]
