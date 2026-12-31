"""Une recherche, étape par étape : comprendre, écarter, choisir, rédiger. Puis la recherche entière.

Le web, la base et l'IA sont simulés ; les règles sont les vraies.
"""
import asyncio
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import annonces
import main
import recherche as rc
import sources_officielles as so

JOUR = date(2026, 12, 26)


# ── Un pays nommé pour être écarté ──────────────────────────────────────────────────────

@pytest.mark.parametrize("phrase, vises, ecartes", [
    ("oublie la France, je veux le Canada", {"canada"}, {"france"}),
    ("oublie la France, le Canada m'intéresse", {"canada"}, {"france"}),
    ("oublie la France et le Bénin", set(), {"france", "benin"}),
    ("tout sauf la France, le Maroc et la Tunisie", set(), {"france", "maroc", "tunisie"}),
    ("ni la France ni l'Allemagne", set(), {"france", "allemagne"}),
    ("en Afrique ou en Europe, oublie la France et le Bénin", {"afrique", "europe"}, {"france", "benin"}),
    ("un emploi en Asie sauf la Chine et le Japon", {"asie"}, {"chine", "japon"}),
    ("Mali, oublie le Nigeria", {"mali"}, {"nigeria"}),
    ("en France pas en Belgique", {"france"}, {"belgique"}),
    ("je ne veux pas aller en Belgique", set(), {"belgique"}),
    ("la France ne m'intéresse plus, plutôt le Maroc", {"maroc"}, {"france"}),
    ("je ne suis pas intéressé par la Chine", set(), {"chine"}),
    ("évite l'Italie", set(), {"italie"}),
    ("autre que la France", set(), {"france"}),
    ("I don't want to go to France", set(), {"france"}),
    # La négation porte sur autre chose que le pays.
    ("emploi sans expérience au Canada", {"canada"}, set()),
    ("je n'ai pas de visa pour la France", {"france"}, set()),
    ("master sans GMAT au Royaume-Uni", {"royaume-uni"}, set()),
    ("étudier au Canada sans payer", {"canada"}, set()),
    ("bac plus 5 en France", {"france"}, set()),
    ("pas seulement en France", {"france"}, set()),
    ("n'oublie pas le Canada", {"canada"}, set()),
    # Dire où l'on vit, ou où l'on ne vit pas, n'est ni viser ni écarter.
    ("je ne suis pas en France", set(), set()),
    ("je suis au Bénin et je veux aller en France", {"france"}, set()),
])
def test_un_pays_est_vise_ecarte_ou_simplement_nomme(phrase, vises, ecartes):
    """Jusqu'au 26/12/2026, tout ce qui suivait la première négation était écarté, et le profil le retenait :
    « oublie la France, je veux le Canada » fermait le Canada pour de bon."""
    assert annonces._parse_pays_prefs(phrase) == (vises, ecartes)
    assert set(so.ecartes(phrase)) == {so.iso_du_nom(x) for x in ecartes} - {""}, "les deux lecteurs suivent la même règle"


def test_une_region_ecartee_nest_pas_visee():
    assert so.zone_visee("oublie l'Afrique") == set()
    assert "sn" in so.zone_visee("en Afrique")
    dem = rc.comprendre({}, "emploi comptable, oublie l'Asie")
    assert "jp" in dem.exclus_iso and not dem.vises_large


def test_un_pays_ecarte_quitte_les_pays_vises():
    """Laissée des deux côtés, la France effaçait l'exclusion à la recherche suivante."""
    prefs = {"pays_cibles": "France, Canada et Belgique"}
    rc.ecarter_pays(prefs, {"france"})
    assert prefs == {"pays_cibles": "Canada, Belgique", "pays_exclus": ["france"]}
    assert rc.comprendre({"preferences": prefs}, "").exclus == {"france"}
    rc.ecarter_pays(prefs, set(), rouverts={"france"})
    assert prefs["pays_exclus"] == []
    vide = {}
    rc.ecarter_pays(vide, set())
    assert vide == {}, "rien de dit, rien d'écrit"


# ── Comprendre ──────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("phrase", ["oublie la France, je veux le Canada", "emploi sans expérience au Canada", "surtout pas la France",
                                    "je n'ai pas de visa pour la France", "offres d'emploi au Bénin", "bourses pour béninois",
                                    "je veux partir à l'étranger", "sans diplôme ni expérience", "un travail de nuit",
                                    "je suis au chômage depuis deux ans", "n'importe quel boulot",
                                    "je recherche un emploi", "jrecherche un travail", "je suis à la recherche d'un travail",
                                    "bjr jcherche un boulot à cotonou", "slt jveux une bourse", "jai besoin dun travail",
                                    "bonjour monsieur je cherche un emploi svp", "avez vous des offres pour moi ?",
                                    "je cherche un premier emploi", "un emploi à temps partiel", "travail en ligne payé"])
def test_le_cadre_dune_phrase_nest_pas_le_metier(phrase):
    """« NexMove · oublie » : le bot cherchait des annonces d'« oublie » et d'« expérience »."""
    dem = rc.comprendre({}, phrase)
    assert dem.domaine == "opportunités" and not dem.dite
    assert not any("opportunités" in q or "oublie" in q for q in rc.requetes(dem, 8))


@pytest.mark.parametrize("phrase, metier", [
    ("gardien de nuit", "gardien"), ("professeur d'anglais", "professeur"), ("aide soignante", "aide soignante"),
    ("aide comptable", "comptable"), ("bourse pour béninois en agronomie", "agronomie"), ("traducteur allemand", "traducteur"),
    ("emploi dans la recherche", "recherche"), ("jrecherche emploi comptable", "comptable"),
    ("recrutement gendarmerie", "gendarmerie"),
    ("chargé de recrutement", "recrutement")])
def test_retirer_le_cadre_garde_le_metier(phrase, metier):
    assert rc._sujet_de_la_demande(phrase)[0] == metier


def test_la_phrase_lemporte_sur_le_profil():
    profil = {"preferences": {"mots_cles": "comptabilité", "pays_cibles": "Bénin", "objectif": "emploi"}}
    dem = rc.comprendre(profil, "soudeur au Gabon", "22997000000", "whatsapp")
    assert (dem.domaine, dem.vises, dem.veut_local) == ("soudeur", ["ga"], False)
    assert rc.comprendre(profil, "", "22997000000", "whatsapp").domaine == "comptabilité"


def test_sans_experience_ferme_les_postes_qui_en_demandent():
    assert rc.comprendre({}, "emploi sans expérience au Canada").candidat["annees_max"] == 2
    assert rc.comprendre({}, "emploi au Canada").candidat.get("annees_max") != 2


# ── Écarter avant de choisir ────────────────────────────────────────────────────────────

def _s(titre, n, contenu="", **k):
    return {"title": titre, "url": f"https://site{n}.test/offres/annonce-{8800 + n}", "content": contenu, **k}


def test_ce_qui_ferme_une_annonce_est_vu_avant_le_choix():
    dem = rc.comprendre({}, "emploi comptable, pas la France")
    gardes = rc.ecarter(dem, [
        _s("Comptable, clôture passée", 1, deadline_iso="2026-12-25"),
        _s("Comptable, clôture aujourd'hui", 2, deadline_iso="2026-12-26"),
        _s("Comptable à Dakar", 3, "Date limite : 30 novembre 2026."),
        _s("Comptable à Lomé", 4, "Date limite : 15 janvier 2027."),
        _s("Comptable en France", 5), _s("", 6)], JOUR)
    assert [g["title"] for g in gardes] == ["Comptable, clôture aujourd'hui", "Comptable à Lomé"]
    assert gardes[1]["deadline_iso"] == "2027-01-15", "la date vient de l'annonce, pas du modèle"


def test_une_adresse_de_fiche_nest_pas_un_sommaire():
    """Trente bourses de Campus France et quarante postes de One Acre Fund étaient dits « Page à explorer »."""
    for url in ("https://campus.test/search?search=BC1657&lang=fr", "https://ong.test/vacancies/?gh_jid=8267044"):
        assert not annonces._est_page_de_liste("Bourse d'excellence", url), url
    for url in ("https://campus.test/search?page=117", "https://ong.test/vacancies/", "https://campus.test/search?year=2027"):
        assert annonces._est_page_de_liste("Toutes les bourses", url), url


# ── Choisir ─────────────────────────────────────────────────────────────────────────────

SOURCES = [_s("Comptable à Cotonou", 0, "Cabinet."), _s("Dessinateur BIM", 1), _s("Aide comptable", 2)]


@pytest.mark.parametrize("reponse, attendus", [
    ({"opportunites": [{"index": 0}, {"index": "2"}]}, [0, 2]),
    ({"opportunites": [{"index": 99}, {"index": -1}, {"index": "x"}, {}, None, "1", {"index": 1}, {"index": 1}]}, [1]),
    ({"opportunites": None}, []), ({}, []), ("pas du JSON", []), (None, []), ([], []),
])
def test_le_modele_ne_choisit_que_dans_la_liste(reponse, attendus):
    offres = rc.lire_le_choix(reponse, SOURCES, rc.comprendre({}, "comptable"))
    assert [o["url"] for o in offres] == [SOURCES[i]["url"] for i in attendus]


@pytest.mark.parametrize("brut, note", [(80, 80), ("80", 80), ("80/100", 80), (None, 0), ("", 0), (250, 100), ("fort", 0)])
def test_une_note_reste_entre_zero_et_cent(brut, note):
    o, = rc.lire_le_choix({"opportunites": [{"index": 0, "score_composite": brut}]}, SOURCES, rc.comprendre({}, "comptable"))
    assert o["score_composite"] == note


def test_la_premiere_source_est_jugee_comme_les_autres():
    """L'index 0 était lu -1 : la première annonce passait pour hors sujet dès que son titre ne disait pas le métier."""
    source = [_s("Offre technique", 0, "Atelier cherche un ouvrier en soudure.")]
    o, = rc.lire_le_choix({"opportunites": [{"index": 0}]}, source, rc.comprendre({}, "je cherche en soudure"))
    assert o["_hors_sujet"] is False


def test_une_offre_par_site_deux_par_organisme():
    dem = rc.comprendre({}, "comptable")
    web = [rc._offre({"title": f"Comptable {i}", "url": f"https://agregateur.test/offres/comptable-{i}"}, dem, score_composite=90 - i)
           for i in range(3)]
    pool = [rc._offre({"title": f"Comptable {org} {i}", "url": f"https://logiciel.test/{org}/{8800 + i}", "organisme": org, "_feed": True},
                      dem, score_composite=60 - i) for org in ("Alpha", "Beta") for i in range(3)]
    gardes = rc.departager(web + pool)
    assert sum("agregateur" in o["url"] for o in gardes) == 1
    assert sum("Alpha" in o["url"] for o in gardes) == sum("Beta" in o["url"] for o in gardes) == 2
    assert [o["score_composite"] for o in gardes] == sorted((o["score_composite"] for o in gardes), reverse=True)


# ── Rédiger ─────────────────────────────────────────────────────────────────────────────

def _message(phrase, sources, etat="", conseil="", alertes=(), **choix):
    dem = rc.comprendre({}, phrase)
    offres = rc.signaler_les_alertes([rc._offre(s, dem, **{"score_composite": 80, "type": "emploi", **choix}) for s in sources],
                                     list(alertes))
    return rc.rediger(dem, offres, lambda url, tel_quel: ("SITE " if tel_quel else "") + url, conseil, etat)[0]


def test_des_frais_ecrits_dans_lannonce_sont_signales():
    """Le texte de l'annonce n'était pas lu : « 15 000 FCFA à payer avant l'entretien » passait sans un mot."""
    msg = _message("comptable", [_s("Aide comptable", 1, "Frais de dossier : 15 000 FCFA à payer avant l'entretien.")])
    assert "⚠️ à vérifier" in msg and "avant de payer quoi que ce soit" in msg
    assert "à vérifier" not in _message("comptable", [_s("Aide comptable", 1, "Contrat d'un an.")])


@pytest.mark.parametrize("conseil, attendu", [
    ("Regarde l'index 1 et 2.", ""), ("Prépare ton CV. Regarde les indices 0 et 1.", "Prépare ton CV."),
    ("Prépare ton CV indexé par compétence.", "Prépare ton CV indexé par compétence.")])
def test_un_conseil_ne_cite_jamais_un_index(conseil, attendu):
    """Retirer le seul mot laissait « Regarde l'. »"""
    msg = _message("comptable", SOURCES[:1], conseil=conseil)
    assert re.findall(r"Conseil :\* (.*)", msg) == ([attendu] if attendu else [])


def test_on_ne_compte_que_les_alertes_quon_montre():
    msg = _message("comptable", SOURCES, alertes=["aide"])
    assert "*1 offre correspond à tes alertes !*" in msg
    assert msg.index("Aide comptable") < msg.index("Comptable à Cotonou"), "elle passe devant"


def test_le_premier_du_mois_secrit_1er():
    assert "📅 1er mars 2027" in _message("comptable", [_s("Comptable", 1, deadline_iso="2027-03-01")])


# ── La recherche entière ────────────────────────────────────────────────────────────────

class Bot:
    """`run_osint` avec un web, un pool, un modèle et des pages simulés."""
    def __init__(self, monkeypatch, web=(), pool=(), ia=None, pages=None):
        self.invites, self.ecrit, self.relu = [], 0, 0
        self.pages = pages or {}

        async def _web(_q, _n=8, **_k):
            return [dict(s) for s in web]

        async def _ia(systeme, invite, **k):
            if "RELECTEUR" in systeme:
                self.relu += 1
                return {"ecarter": [], "conseil": ""}
            self.invites.append(invite)
            if ia is None:
                n = len(re.findall(r"^\[\d+\]", invite, re.M))
                return {"opportunites": [{"index": i, "type": "emploi", "score_composite": 90 - i} for i in range(n)]}
            return ia()

        async def _page(url):
            return self.pages.get(url, {"ok": False})

        async def _tape(_session):
            self.ecrit += 1

        def _pool(_mots, _type, _portee, garde, **_k):
            return [dict(s, _feed=True) for s in pool if garde({"titre": s["title"], "url": s["url"], "resume": s["content"]})][:10]

        async def _sens(*_a):
            return None
        for nom, faux in (("tavily_search", _web), ("call_groq", _ia), ("fetch_url_text", _page), ("_send_typing", _tape),
                          ("_feed_candidates", _pool), ("semantic_scores", _sens), ("TAVILY_API_KEY", "essai")):
            monkeypatch.setattr(main, nom, faux)
        main.cache.clear() if hasattr(main.cache, "clear") else None

    def cherche(self, phrase="", profil=None, **k):
        return asyncio.run(main.run_osint(profil if profil is not None else {}, phrase, "u-essai", **k))


def _panne():
    raise main.HTTPException(503, "Aucun modèle")


VILLES = "Cotonou Parakou Dakar Abidjan Bamako Niamey Conakry Libreville Douala Kigali Tunis Rabat Accra Nairobi".split()
MAISONS = "Alizé Baobab Cauris Dune Ébène Fromager Girafe Harmattan Iroko Jasmin Karité Lagune Mangrove Néré".split()
# Des titres vraiment différents : deux annonces presque identiques sont, à raison, réunies en une.
POOL = [_s(f"Comptable {m} {v}", 20 + i, "Cabinet comptable.") for i, (m, v) in enumerate(zip(MAISONS, VILLES, strict=True))]


def _montres(r):
    return [o["url"] for o in r["opportunites"]]


def test_ce_quon_rend_est_ce_quon_montre(monkeypatch):
    """La liste rendue sert aux boutons 👍 1 à 👍 5 et à « la 2e m'intéresse » : une cinquième offre, jamais affichée,
    avait son bouton."""
    r = Bot(monkeypatch, pool=POOL).cherche("comptable")
    assert len(r["opportunites"]) == 4 == len(re.findall(r"^\d\. ", r["message"], re.M))
    assert r["_rien_sur_le_sujet"] is False


def test_les_boutons_se_retirent_quand_rien_ne_repond(monkeypatch):
    """`run_osint` calculait « rien sur le sujet » et ne le rendait pas : les 👍/👎 sortaient quand même."""
    r = Bot(monkeypatch, web=[_s("Dessinateur BIM", 1), _s("Chauffeur", 2)]).cherche("comptable")
    assert r["_rien_sur_le_sujet"] is True and "Je te le dis tout de suite" in r["message"]


def test_demander_deux_fois_montre_la_suite_puis_le_dit(monkeypatch):
    """La même demande répondait « aucune opportunité » alors qu'il en restait dix."""
    bot, session = Bot(monkeypatch, web=SOURCES[:1], pool=POOL[:7]), {"channel": "whatsapp", "user_id": "u-essai"}
    un, deux, trois = (bot.cherche("comptable", session=session) for _ in range(3))
    assert len(_montres(un)) == len(_montres(deux)) == 4 and not set(_montres(un)) & set(_montres(deux))
    assert "Rien de nouveau" not in un["message"] + deux["message"]
    assert "Rien de nouveau depuis ta dernière recherche" in trois["message"] and _montres(trois)


def test_un_lot_entier_de_pages_closes_ne_vide_pas_la_reponse(monkeypatch):
    web = [{**s, "url": s["url"] + "-web"} for s in POOL[:13]]
    clos = {s["url"]: {"ok": True, "corps": "Date limite de candidature : 30 novembre 2026."} for s in web[:12]}
    bot = Bot(monkeypatch, web=web, pages=clos)
    r = bot.cherche("comptable")
    assert _montres(r) == [web[12]["url"]]
    assert len(bot.invites) == 1 and web[0]["title"] not in bot.invites[0], "le modèle ne choisit que dans l'ouvert"


@pytest.mark.parametrize("web", [SOURCES, ()])
def test_sans_modele_les_annonces_ouvertes_sortent_quand_meme(monkeypatch, web):
    """Le 26/12/2026, un modèle en panne donnait « l'analyse a échoué » alors que la base avait des annonces."""
    bot = Bot(monkeypatch, web=web, pool=POOL[:3], ia=_panne)
    r = bot.cherche("comptable")
    assert "Mon modèle d'analyse ne répond pas" in r["message"]
    assert _montres(r)[:3] == [s["url"] for s in POOL[:3]], "le pool d'abord : il est vérifié et daté"
    assert "/100" not in r["message"] and "Dessinateur" not in r["message"], "ni note, ni hors sujet : personne n'a jugé"
    assert bot.relu == 0, "on ne demande pas une relecture au modèle qui vient de tomber"


def test_sans_modele_le_type_demande_est_respecte(monkeypatch):
    """Quatre bourses en tête ne doivent pas prendre les quatre places de qui cherche un emploi."""
    pool = [_s(f"Bourse en comptabilité {m}", 60 + i, type="bourse") for i, m in enumerate(MAISONS[:4])]
    pool.append(_s("Comptable principal", 70, "Comptabilité.", type="emploi"))
    assert _montres(Bot(monkeypatch, pool=pool, ia=_panne).cherche("emploi en comptabilité")) == [pool[-1]["url"]]


def test_sans_modele_ni_annonce_du_sujet_on_donne_les_vrais_portails(monkeypatch):
    r = Bot(monkeypatch, web=[_s("Dessinateur BIM", 1)], ia=_panne).cherche("comptable au Bénin")
    assert r["grounded"] is False and "je ne t'en invente pas" in r["message"]
    assert all(o["_portail"] for o in r["opportunites"]) and r["opportunites"]


def test_un_modele_qui_ne_retient_rien_est_ecoute(monkeypatch):
    """Rien de pertinent est une réponse, pas une panne."""
    r = Bot(monkeypatch, web=SOURCES, ia=lambda: {"opportunites": [], "conseil_principal": "Postule partout."}).cherche("comptable")
    assert r["opportunites"] == [] and "Je n'ai rien trouvé de pertinent pour « comptable »" in r["message"]
    assert "aucun de ces résultats" not in r["message"], "il n'y a pas de résultats dont parler"
    assert "Postule partout" not in r["message"], "un conseil sur des offres absentes n'a pas de sens"


def test_ce_quun_proche_refuse_ne_va_pas_dans_le_profil(monkeypatch):
    bot = Bot(monkeypatch, web=SOURCES)
    profil = {"preferences": {"pays_cibles": "France"}}
    bot.cherche("mon ami cherche un emploi de comptable, pas en France", profil, session={"channel": "telegram"})
    assert profil == {"preferences": {"pays_cibles": "France"}}
    bot.cherche("je cherche un emploi de comptable, pas en France", profil, session={"channel": "telegram"})
    assert profil == {"preferences": {"pays_cibles": "", "pays_exclus": ["france"]}}
    bot.cherche("finalement comptable en France", profil, session={"channel": "telegram"})
    assert profil["preferences"]["pays_exclus"] == []


def test_la_collecte_ne_fait_ni_ecrire_ni_oublier(monkeypatch):
    """La recherche de nuit affichait « en train d'écrire » chez les gens, et marquait comme montrées des offres
    qu'ils n'avaient pas reçues."""
    vus = []

    async def _osint(_profil, _cible="", _uid="", **k):
        vus.append(k)
        return {"opportunites": []}

    async def _rien():
        return 0
    for nom, faux in (("run_osint", _osint), ("ingest_feeds", _rien), ("ingest_structured", _rien), ("COLLECT_OSINT_PER_USER", True)):
        monkeypatch.setattr(main, nom, faux)
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [{"user_id": "u-essai", "channel": "whatsapp", "profil": {}}])
    monkeypatch.setattr(main.opp_store, "search_sources", lambda *a, **k: [])
    asyncio.run(main.collect(True))
    assert vus[0].get("session") is None and vus[0]["channel"] == "whatsapp"


def test_une_urgence_fait_remonter_ce_qui_ferme_bientot(monkeypatch):
    bientot = (main.datetime.now(main.timezone.utc).date() + timedelta(days=5)).isoformat()
    pool = [POOL[0], POOL[1], {**POOL[2], "deadline_iso": bientot}]
    session = {"channel": "telegram"}
    monkeypatch.setattr(main, "_urgence_active", lambda _s: True)
    assert _montres(Bot(monkeypatch, pool=pool).cherche("comptable", session=session))[0] == POOL[2]["url"]


# ── Son pays d'abord, jusqu'à la réponse (v4.99.8) ──
def _classees(*pays):
    dem = rc.comprendre({"preferences": {"nationalite": "béninoise"}}, "comptable")
    return dem, [{**_s(f"Comptable {iso or 'web'}", n), "pays": iso, **({"_palier": rc.pertinence.CHEZ_SOI if iso == "bj" else rc.pertinence.LOIN} if iso else {})}
                 for n, iso in enumerate(pays)]


def test_le_choix_du_modele_ne_fait_pas_reculer_son_pays():
    dem, sources = _classees("ca", "bj", "fr")
    choix = [rc._offre(s, dem, score_composite=90 - n, type="emploi") for n, s in enumerate(sources)]
    assert [o["pays"] for o in rc.chez_soi_dabord(choix, sources, dem)] == ["Bénin", "Canada", "France"]
    repeche = rc.chez_soi_dabord([choix[0], choix[2]], sources, dem)
    assert [o["pays"] for o in repeche] == ["Bénin", "Canada", "France"] and not repeche[0].get("score_composite")
    assert rc.chez_soi_dabord([], sources, dem) == [], "le modèle n'a rien retenu : ce n'est pas à cette étape de répondre"


def test_on_dit_quand_rien_nest_dans_son_pays():
    def msg(*pays):
        dem, sources = _classees(*pays)
        return rc.rediger(dem, [rc._offre(s, dem, score_composite=80, type="emploi") for s in sources], lambda url, tel_quel: url)[0]
    vide = msg("ca", "fr")
    assert "rien d'ouvert au Bénin" in vide and "Portail officiel" in vide
    for pays in (("ca", "bj"), ("ca", ""), ("bj",)):             # une offre lue sur le web peut être d'ici : on ne l'affirme pas
        assert "rien d'ouvert" not in msg(*pays), pays


def test_la_consigne_dit_ou_elle_vit_seulement_si_cela_compte():
    dem, sources = _classees("ca", "bj")
    assert "la personne vit ici" in str(rc.consigne(dem, sources, JOUR))
    assert "la personne vit ici" not in str(rc.consigne(dem, sources[:1], JOUR))


def test_son_pays_reste_devant_dun_bout_a_lautre(monkeypatch):
    """Trois étapes remettaient l'ordre à zéro après le classement : la proximité du sens, le choix du modèle, puis les notes."""
    dem, (loin, ici) = _classees("ca", "bj")

    async def _sens(ancre, sources, texte):
        return [0.9 if s is loin else 0.2 for s in sources]

    async def _tel_quel(lot, iso):
        return lot
    monkeypatch.setattr(main, "semantic_scores", _sens)
    monkeypatch.setattr(main, "_sans_les_clos", _tel_quel)
    lot = asyncio.run(main._ouvertes_et_proches(dem, [loin, ici], 8))
    assert [s["pays"] for s in lot] == ["bj", "ca"]

    async def _modele(*a, **k):
        return {"opportunites": [{"index": 1, "type": "emploi", "score_composite": 95}, {"index": 0, "type": "emploi", "score_composite": 60}]}
    monkeypatch.setattr(main, "call_groq", _modele)
    assert [o["pays"] for o in asyncio.run(main._choisir(dem, lot, "", JOUR))[0]] == ["Bénin", "Canada"]
