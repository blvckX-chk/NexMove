"""Viser des sites précis, garder ce qu'on y trouve, préparer ce qu'on demande souvent (v5.1).

Le 31/12/2026, une affiche circulait sur WhatsApp : un stage du PNUD à Lomé, à rendre le 13 janvier. Le Propriétaire a demandé si quelqu'un qui
correspond l'aurait trouvé chez nous. L'offre était en base, rangée en « Emploi » : la rubrique Stages du Togo était vide."""
import asyncio
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test")

import ciblee
import collecte
import db
import main
import offres_publiques as op
import pertinence
import recherche as rc
import sources_officielles as so

JOUR = date(2026, 12, 31)
CORPS = ("Le programme accueille une personne pour appuyer les communes. Missions : suivi des activités, rédaction de rapports, animation de réunions. "
         "Profil : être titulaire d'une licence et inscrit en master. Lieu : Lomé. Pour postuler, déposer un CV et une lettre. ") * 3


def _page(corps=CORPS + "Date limite : 13 janvier 2027.", le="2026-12-29", ok=True):
    return {"ok": ok, "corps": corps, "date": le}


def _garder(titre="Stagiaire en développement local à Lomé", url="https://exemple-emplois.tg/annonce/stagiaire-developpement-local-38843", page=None, extrait="Stage à Lomé, Togo."):
    return ciblee.a_garder(titre, url, extrait, page or _page(), JOUR)


# ── Viser ─────────────────────────────────────────────────────────────────────────────────

def test_les_operateurs_deviennent_des_reglages_du_moteur():
    """Écrits dans la phrase, ils ne filtraient rien : la documentation du moteur attend une liste à part."""
    d = ciblee.pour_le_moteur("comptable Bénin emploi recrutement site:linkedin.com/jobs OR site:fr.indeed.com OR site:.bj", "bj", "month")
    assert d == {"query": "comptable Bénin emploi recrutement", "include_domains": ["linkedin.com/jobs", "fr.indeed.com", "*.bj"], "country": "benin", "time_range": "month"}
    assert ciblee.pour_le_moteur("bourse OR emploi OR formation Togo") == {"query": "bourse OR emploi OR formation Togo"}


def test_un_pays_que_le_moteur_ignore_ne_lui_est_pas_envoye():
    assert "country" not in ciblee.pour_le_moteur("emploi", "ci") and "country" not in ciblee.pour_le_moteur("emploi", "zz")
    assert ciblee.pour_le_moteur("emploi", "sn")["country"] == "senegal" and ciblee._SANS_NOM <= set(so.PAYS)


@pytest.mark.parametrize("phrase, residence", [("emploi comptable au Togo", "togo"), ("stage en comptabilité à Cotonou", ""), ("bourse de master", ""), ("emploi en ligne", "")])
def test_aucun_operateur_ne_reste_dans_la_phrase(phrase, residence):
    for q in rc.requetes(rc.comprendre({}, phrase, "22997000001", "whatsapp"), 8):
        d = ciblee.pour_le_moteur(q)
        assert "site:" not in d["query"] and d["query"] and not d["query"].endswith(" OR"), q
        assert all(" " not in s and "." in s for s in d.get("include_domains", ()))


def test_la_deuxieme_requete_vise_tout_le_pays_demande():
    """Les comptes gratuits n'ont que deux requêtes : la deuxième doit atteindre les sites du pays, même ceux qu'on ne connaît pas."""
    assert "site:.tg" in rc.requetes(rc.comprendre({}, "emploi comptable au Togo", "22997000001", "whatsapp"), 2)[1]
    assert "site:.bj" in rc.requetes(rc.comprendre({}, "emploi comptable", "22997000001", "whatsapp"), 2)[1]
    assert "stage" in rc.requetes(rc.comprendre({}, "stage en comptabilité", "22997000001", "whatsapp"), 1)[0]


def test_un_reglage_refuse_neteint_pas_la_recherche(monkeypatch):
    envois = []

    class _R:
        def __init__(self, code):
            self.status_code, self.text = code, "Invalid include_domains"

        def json(self):
            return {"results": [{"title": "Comptable à Lomé", "url": "https://a.tg/1", "content": "x"}]}

    class _H:
        async def post(self, url, json, **_k):
            envois.append(json)
            return _R(400 if "include_domains" in json else 200)
    monkeypatch.setattr(main, "TAVILY_API_KEY", "x")
    monkeypatch.setattr(main, "http", lambda: _H())
    r = asyncio.run(main.tavily_search("comptable essai v51 site:.tg", pays="tg"))
    assert len(r) == 1 and len(envois) == 2 and "country" not in envois[1] and envois[1]["query"] == "comptable essai v51"


# ── Garder ────────────────────────────────────────────────────────────────────────────────

def test_une_annonce_datee_est_gardee_avec_ce_quelle_dit():
    a = _garder("Stagiaire en développement local à Lomé | Exemple Emplois")
    assert a["titre"] == "Stagiaire en développement local à Lomé"
    assert (a["type"], a["pays"], a["deadline_iso"], a["vu_le"], a["origine"]) == ("stage", "tg", "2027-01-13", "2026-12-29", "web")


@pytest.mark.parametrize("quoi, k", [
    ("page non lue", {"page": _page(ok=False)}),
    ("close", {"page": _page(CORPS + "Date limite : 13 décembre 2026.")}),
    ("ni date limite ni parution récente", {"page": _page(CORPS, "2026-10-02")}),
    ("aucune date du tout", {"page": _page(CORPS, "")}),
    ("LinkedIn", {"url": "https://www.linkedin.com/jobs/view/123456"}),
    ("site qui refuse les robots", {"url": "https://fr.indeed.com/viewjob?jk=1a2b3c4d5e"}),
    ("rubrique", {"url": "https://exemple-emplois.tg/offres", "titre": "Offres d'emploi au Togo"}),
    ("article", {"titre": "Comment rédiger une lettre de stage en 2027"}),
    ("fiche métier sans date limite", {"titre": "Développeur web : missions et formation", "page": _page(CORPS)}),
    ("palmarès", {"titre": "Top 10 des stages au Togo"}),
    ("programme de mentorat pris pour un poste", {"titre": "National Academy of Sciences Mentorship for Early-Career Women"}),
    ("programme pour jeunes entreprises", {"titre": "iDICE Startup Bridge Founders Lab 2027"}),
    ("numéro dans le titre", {"titre": "Recrutement chauffeur, appelez le 90 00 00 00 00"}),
    ("frais réclamés", {"page": _page(CORPS + "Frais de dossier : 15 000 FCFA à payer par Mobile Money avant l'entretien. Date limite : 13 janvier 2027.")}),
])
def test_au_moindre_doute_rien_nentre(quoi, k):
    assert _garder(**k) is None, quoi


def test_un_poste_se_reconnait_a_sa_date_limite():
    assert _garder("Comptable principal", page=_page())["type"] == "emploi"
    assert _garder("La société Exemple recrute un comptable", page=_page(CORPS))["deadline_iso"] == ""


# ── De bout en bout ───────────────────────────────────────────────────────────────────────

URL = "https://exemple-emplois.tg/annonce/stagiaire-developpement-local-38843"


@pytest.fixture
def bot(monkeypatch, tmp_path):
    base = db.OppStore(str(tmp_path / "b.db"))
    web, lues = [{"title": "Stagiaire en développement local à Lomé", "url": URL, "content": "Stage à Lomé, Togo, développement local."}], []
    fin = (datetime.now(timezone.utc).date() + timedelta(days=13))
    mois = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()

    async def _web(q, n=8, **k):
        return [dict(x) for x in web]

    async def _lit(url, **k):
        lues.append(url)
        return _page(CORPS + f"Date limite : {fin.day} {mois[fin.month - 1]} {fin.year}.", datetime.now(timezone.utc).date().isoformat())

    async def _rien(*a, **k):
        return None

    async def _panne(*a, **k):
        raise main.HTTPException(503, "Aucun modèle")
    for nom, v in (("opp_store", base), ("cache", db.Cache(str(tmp_path / "c.db"))), ("tavily_search", _web), ("fetch_url_text", _lit), ("semantic_scores", _rien), ("call_groq", _panne),
                   ("_send_typing", _rien), ("TAVILY_API_KEY", "x")):
        monkeypatch.setattr(main, nom, v)
    return type("B", (), {"base": base, "web": web, "lues": lues, "fin": fin})


def _cherche(phrase, uid, profil=None, **k):
    s = {"user_id": uid, "chat_id": uid, "channel": "whatsapp", "historique": [], "profil": profil or {}}
    return asyncio.run(main.run_osint(s["profil"], phrase, uid, channel="whatsapp", session=s, **k))


def test_ce_quune_personne_trouve_sert_a_la_suivante(bot):
    assert URL in [o["url"] for o in _cherche("stage en développement local à Lomé", "22890000001")["opportunites"]]
    assert bot.base.trouvees_sur_le_web() == 1
    bot.web.clear()                                        # le moteur ne rend plus rien, ou n'a plus de crédits
    r = _cherche("stage en développement local à Lomé", "22890000002")
    assert [o["url"] for o in r["opportunites"]] == [URL] and "🎒 STAGE" in r["message"]


def test_une_trouvaille_reste_dans_le_bot_tant_quon_ne_connait_pas_le_site(bot):
    _cherche("stage en développement local à Lomé", "22890000003")
    [o] = bot.base.offres_ouvertes()
    assert o["origine"] == "web" and not op.montrable(o)
    assert op.montrable({**o, "url": "https://exemple.recruitee.com/o/stagiaire"})
    # Une de nos sources la publie à son tour : elle redevient une annonce comme les autres.
    bot.base.add_source({"titre": o["titre"], "url": URL, "type": "stage", "pays": "tg", "deadline_iso": "2027-02-20"})
    assert op.montrable(bot.base.offres_ouvertes()[0])


def test_un_site_qui_refuse_nest_pas_ouvert(bot):
    bot.web[0]["url"] = "https://fr.indeed.com/viewjob?jk=38843aa"
    _cherche("stage en développement local à Lomé", "22890000004")
    assert not bot.lues and bot.base.trouvees_sur_le_web() == 0


def test_un_stage_du_pays_plutot_que_des_portails(bot):
    """Sociologie : aucune annonce n'en parle. Le stage de Lomé prend toute licence, encore faut-il le montrer."""
    bot.web.clear()
    bot.base.add_source({"titre": "Stagiaire en développement local", "url": URL, "type": "stage", "pays": "tg", "deadline_iso": bot.fin.isoformat(), "organisme": "Exemple"})
    bot.base.add_source({"titre": "Stage 2027 : stagiaire en développement local", "url": "https://autre-exemple.tg/2026/12/stage-developpement-local/", "type": "stage", "pays": "tg",
                         "deadline_iso": bot.fin.isoformat()})
    r = _cherche("trouve-moi un stage au Togo", "22890000005", {"preferences": {"objectif": "travailler", "mots_cles": "sociologie"}})
    assert len(r["opportunites"]) == 1 and "développement local" in r["opportunites"][0]["titre"], "deux sites, une seule annonce"
    assert "pas trouvé de stage ouvert en « sociologie » au Togo" in r["message"] and "les autres stages ouverts au Togo" in r["message"]
    # Un poste, lui, demande un métier : on ne remplit pas la réponse avec n'importe quel emploi du pays.
    r = _cherche("trouve-moi un emploi au Togo", "22890000006", {"preferences": {"objectif": "travailler", "mots_cles": "soudeur"}})
    assert URL not in [o["url"] for o in r["opportunites"]]


def test_qui_demande_un_stage_voit_les_stages_dabord(bot):
    bot.web.clear()
    for i, t in enumerate(("Comptable principal", "Aide comptable", "Chef comptable", "Comptable fournisseurs")):
        bot.base.add_source({"titre": t, "url": f"https://a{i}.tg/annonce/{i}0001", "type": "emploi", "pays": "tg", "deadline_iso": bot.fin.isoformat()})
    bot.base.add_source({"titre": "Stagiaire comptable", "url": "https://z.tg/annonce/90001", "type": "stage", "pays": "tg", "deadline_iso": bot.fin.isoformat()})
    r = _cherche("je cherche un stage en comptabilité à Lomé", "22890000007")
    assert r["opportunites"][0]["titre"] == "Stagiaire comptable"


def test_les_stages_ranges_en_emploi_sont_remis_a_leur_place(bot):
    for t, i in (("Stagiaire en développement local", 1), ("Policy Intern", 2), ("Responsable des stagiaires", 3), ("Internal Auditor", 4)):
        bot.base.add_source({"titre": t, "url": f"https://a.tg/annonce/{i}0001", "type": "emploi", "pays": "tg", "deadline_iso": "2027-02-01"})
    assert bot.base.relire_les_types(collecte.type_dit) == 2 and bot.base.relire_les_types(collecte.type_dit) == 0
    assert {o["titre"] for o in bot.base.offres_ouvertes() if o["type"] == "stage"} == {"Stagiaire en développement local", "Policy Intern"}


# ── Préparer ──────────────────────────────────────────────────────────────────────────────

def _cle(phrase, uid="22890000001", profil=None):
    return ciblee.cle(rc.comprendre(profil or {}, phrase, uid, "whatsapp"))


@pytest.mark.parametrize("phrase, attendu", [
    ("je cherche un stage en comptabilité à Cotonou", ("comptable", "stage", "bj")),
    ("un emploi d'infirmière", ("infirmier", "emploi", "tg")),
    ("des stages à Lomé", ("", "stage", "tg")),
    ("bourse de master en agronomie", ("agronomie", "bourse", "")),
    ("bourse de master en Turquie", ("", "bourse", "tr")),
    ("je cherche un poste de dresseur de licornes", None),                # hors du lexique : on ne retient pas des mots qu'on ne connaît pas
    ("du travail pour mon fils Paul Essai au 90 00 00 00", None),
    ("un emploi à distance de comptable", None),
])
def test_une_demande_se_reduit_a_trois_mots_de_listes_fermees(phrase, attendu):
    assert _cle(phrase) == attendu


def test_chaque_metier_du_lexique_donne_un_mot_quon_peut_chercher():
    for noms, _ in pertinence._GROUPES:
        mot = ciblee._EN_ENTIER.get(noms[0].rstrip("*"), noms[0].rstrip("*"))
        assert pertinence.est_un_metier(mot), mot
        assert not mot.endswith(("eu", "ut")) and ciblee.requete((mot, "stage", "tg"), 2027) == f"offre de stage {mot} Togo 2027 stagiaire candidature"


def test_compter_ne_dit_jamais_qui_ni_quoi(bot):
    bot.web.clear()
    phrase = "je suis Marie Dupont, je cherche un stage en comptabilité à Lomé"
    for uid in ("22890000011", "22890000011", "22890000012"):
        _cherche(phrase, uid)
    assert bot.base.demandes_frequentes() == [(("comptable", "stage", "tg"), 2)], "une personne compte une fois par jour"
    contenu = str(sqlite3.connect(bot.base._path).execute("SELECT * FROM demandes").fetchall())
    assert not any(x in contenu for x in ("22890000011", "Marie", "Dupont", "cherche"))
    vus = [k for (k,) in sqlite3.connect(main.cache._path).execute("SELECT k FROM cache WHERE k LIKE 'demande:%'")]
    assert len(vus) == 2 and not [k for k in vus if "2289" in k or "comptable" in k]


def test_le_matin_on_cherche_dabord_ce_quon_demande_le_plus(bot, monkeypatch):
    vues = []

    async def _web(q, n=8, **k):
        vues.append((q, k))
        return [dict(x) for x in bot.web]
    monkeypatch.setattr(main, "tavily_search", _web)
    monkeypatch.setattr(main, "RECHERCHES_DU_MATIN", 2)
    for d, n in ((("soudeur", "emploi", "ne"), 1), (("mecanicien", "stage", "ne"), 5), (("couture", "formation", "ne"), 3), (("chauffeur", "emploi", "ml"), 9)):
        for _ in range(n):
            bot.base.noter_demande(d)
    for i in range(5):                                      # celle-là, la base la sert déjà bien
        bot.base.add_source({"titre": f"Chauffeur livreur zone {'ABCDE'[i]}", "url": f"https://a{i}.ml/annonce/{i}0001", "type": "emploi", "pays": "ml", "deadline_iso": bot.fin.isoformat()})
    assert asyncio.run(main.preparer_les_demandes([])) == 1
    assert [q.split(" 20")[0] for q, _ in vues] == ["offre de stage mecanicien Niger", "formation gratuite couture Niger"]
    assert all(k["profondeur"] == "basic" and k["depuis"] == "month" and k["pays"] == "ne" for _, k in vues)
    vues.clear()
    assert asyncio.run(main.preparer_les_demandes([])) == 0, "la même demande attend trois jours, et la page n'est pas rouverte"
    assert [q.split(" 20")[0] for q, _ in vues] == ["offre d'emploi soudeur Niger"] and len(bot.lues) == 1


def test_les_profils_comptent_aussi_et_zero_arrete_tout(bot, monkeypatch):
    users = [{"user_id": "22790000001", "channel": "whatsapp", "profil": {"preferences": {"objectif": "travailler", "mots_cles": "frigoriste"}}}, {"user_id": "x", "profil": None}]
    assert main._demandes_a_preparer(users, 5) == [("frigoriste", "emploi", "ne")]
    monkeypatch.setattr(main, "RECHERCHES_DU_MATIN", 0)
    assert asyncio.run(main.preparer_les_demandes(users)) == 0
