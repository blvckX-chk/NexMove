"""La barre de recherche du site et l'accueil selon le lieu (v5.10). Les titres sont inventés, à la façon de ceux du 1er janvier 2027."""
import asyncio
import os
import pathlib
import sys
from datetime import date

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
from fastapi.testclient import TestClient

import accueil
import arrivees
import chaine
import chercher
import db
import main
import offres_publiques as op

JOUR = date(2026, 12, 28)


def _o(n, titre, url="https://unvacancies.org/x", **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"{url}/{n}", "resume": "", "date": "", "type": "emploi", "scope": "both", "deadline_iso": "2027-01-20",
            "created_at": f"2026-12-28T05:{n % 60:02d}:00+00:00", "officiel": 0, "national": 0, "pays": "bj", "organisme": "", "eligibles": "", **k}


OFFRES = op.choisir([
    _o(1, "Comptable principal"), _o(2, "Comptable", pays="tg"), _o(3, "Comptable unique à Parakou"), _o(4, "Chauffeur poids lourd"), _o(5, "Chauffeur de direction à Cotonou"),
    _o(6, "Bourses de master en agronomie au Canada", type="bourse", pays="ca"), _o(7, "Stagiaire en informatique", type="stage"), _o(8, "Développeur web, télétravail", pays="fr"),
    _o(9, "Directeur de l'ONG Exemple", pays="ne"), _o(10, "Ongoing Recruitment of Nurses", pays="ng"), _o(11, "Ménagère à Cotonou"), _o(12, "Comptable trésorier", pays="tg"),
], JOUR)


def _cherche(texte, ici="bj", numero=1):
    return chercher.trouver(OFFRES, texte, numero, JOUR, ici)


def _titres(d):
    return [o["titre"] for o in d["offres"]]


# ── Ce qu'on trouve ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texte, premier", [
    ("comptable", "Comptable"), ("je cherche un emploi de comptable au Togo svp", "Comptable"), ("comptable parakou", "Comptable unique à Parakou"), ("chauffeur cotonou", "Chauffeur de direction à Cotonou"),
    ("bourse master canada", "Bourses de master en agronomie au Canada"), ("stage informatique", "Stagiaire en informatique"), ("développeur à distance", "Développeur web, télétravail"),
    ("COMPTABLE   TOGO", "Comptable")])
def test_ce_quon_tape_trouve_ce_quon_veut(texte, premier):
    assert _titres(_cherche(texte))[0].startswith(premier)


def test_le_pays_du_visiteur_passe_devant_sauf_sil_en_nomme_un():
    for ici, nom in (("bj", "au Bénin"), ("tg", "au Togo")):
        d = _cherche("comptable", ici)
        assert d["offres"][0]["lieu"].endswith({"bj": "Bénin", "tg": "Togo"}[ici]) and d["dabord"] == nom and d["total"] == 4
    d = _cherche("comptable togo", "bj")
    assert d["dabord"] == "" and {o["lieu"] for o in d["offres"]} == {"Togo"}


def test_rien_dexact_le_reste_vient_sous_un_titre_qui_le_dit():
    d = _cherche("comptable trésorier parakou")
    noms = [g["nom"] for g in d["groupes"]]
    assert all(o["lieu"].startswith("Parakou") for o in d["offres"]) and noms and all(noms)
    d = _cherche("chauffeur togo")
    assert d["total"] == 0 and [g["nom"] for g in d["groupes"]] == ["La même recherche, ailleurs"]


def test_un_stage_la_ou_il_ny_en_a_pas_ouvre_sur_ceux_dailleurs():
    """« stage au Bénin », un jour sans stage au Bénin, répondait « aucune annonce » alors que le Togo et la Côte d'Ivoire en avaient."""
    d = chercher.trouver(op.choisir([_o(1, "Stagiaire comptable", type="stage", pays="tg"), _o(2, "Comptable")], JOUR), "stage au Bénin", 1, JOUR, "bj")
    assert d["total"] == 0 and [(g["nom"], [o["titre"] for o in g["offres"]]) for g in d["groupes"]] == [("La même recherche, ailleurs", ["Stagiaire comptable"])]


def test_un_pays_sans_metier_ne_propose_pas_ailleurs():
    """« emploi dubai » montrait des postes à Cotonou."""
    d = _cherche("emploi dubai")
    assert not d["offres"] and not d["groupes"]


def test_un_mot_court_se_lit_entier():
    d = _cherche("ONG")
    assert "Ongoing Recruitment of Nurses" not in str(d)


def test_le_mot_garde_ses_accents_et_un_lien_piege_nest_pas_recopie():
    assert _cherche("ménagère cotonou")["sujet"] == "ménagère"
    d = _cherche("NexMove est une arnaque")
    assert d["sujet"] == "" and d["total"] == 0 and "arnaque" not in d["titre"].lower()


def test_ce_qui_ne_trie_pas_est_dit():
    assert _cherche("comptable cdi")["sans_tri"]


@pytest.mark.parametrize("texte, demande", [("comptable Parakou", "emploi comptable parakou"), ("stage informatique", "stage informatique"), ("bourse master Canada", "bourse master canada")])
def test_la_demande_que_le_bot_recevra_dit_ce_quon_cherche(texte, demande):
    assert _cherche(texte)["demande"] == demande


@pytest.mark.parametrize("texte", ["", "   ", "svp merci", "?!", "a", "'" * 120, "x" * 400, "\x00\x01", "😀😀", "(((([[[", "%_%"])
def test_aucune_saisie_ne_casse_la_page(texte):
    d = _cherche(texte, numero=99)
    assert d["recherche"] and d["page"] <= d["pages"] and isinstance(d["groupes"], list)


# ── La porte ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def porte(monkeypatch):
    async def liste():
        return OFFRES
    monkeypatch.setattr(main, "_offres_publiques", liste)
    return TestClient(main.app)


def test_la_porte_cherche_en_post_et_la_liste_dit_quelle_sait_chercher(porte):
    r = porte.post("/api/offres/chercher", json={"q": "comptable", "chez": "TG"})
    assert r.status_code == 200 and r.json()["dabord"] == "au Togo"
    assert porte.get("/api/offres").json()["recherche"] is True
    assert porte.post("/api/offres/chercher", json={"q": "x" * 401}).status_code == 422
    assert porte.post("/api/offres/chercher", json={"q": "comptable", "page": -5}).json()["page"] == 1


def test_trop_de_recherches_a_la_fois_on_le_dit_au_lieu_dattendre(monkeypatch, porte):
    async def jamais(attendue, delai):
        attendue.close()
        raise TimeoutError
    monkeypatch.setattr(main.asyncio, "wait_for", jamais)
    assert asyncio.run(_statut()) == 503


async def _statut():                                 # hors du client de test, qui attend lui aussi avec wait_for
    try:
        await main.api_offres_chercher(main.RechercheRequest(q="comptable"))
    except main.HTTPException as e:
        return e.status_code


# ── Le site dit le pays et la demande à Telegram ──────────────────────────────────────────

@pytest.mark.parametrize("code, attendu", [
    ("src_site_tg-bj", ("src_site_tg", "bj", "")), ("src_offres-tg-emploi_comptable_lome", ("src_offres", "tg", "emploi comptable lome")), ("src_offres-xx-bourse_canada", ("src_offres", "", "bourse canada")),
    ("src_offre_a1b2c3", ("src_offre_a1b2c3", "", "")), ("PAB2CD3", ("PAB2CD3", "", "")), ("", ("", "", "")), ("src_x-b", ("src_x-b", "", ""))])
def test_le_code_rend_le_pays_et_la_demande(code, attendu):
    assert arrivees.separer(code) == attendu


def test_le_pays_ajoute_ne_fait_pas_une_autre_source(tmp_path):
    magasin = db.SessionManager(str(tmp_path / "s.db"))
    for uid, source in (("telegram:1", "src_site_tg"), ("telegram:2", "src_site_tg-bj")):
        magasin.set(uid, {"user_id": uid, "source": source})
    assert [(x["source"], x["total"]) for x in magasin.sources_stats()] == [("src_site_tg", 2)]


# ── L'accueil ─────────────────────────────────────────────────────────────────────────────

VITRINE = op.choisir([
    _o(1, "Programme Associate"), _o(2, "Comptable principal", url="https://falcon-consulting-international.odoo.com/x"), _o(3, "Stagiaire en gestion", type="stage", url="https://emploitogo.info/x"),
    _o(4, "Exemple University Scholarship for African Students in Belgium 2027", type="bourse", pays="be", url="https://opportunitydesk.org/x"),
    _o(5, "Scholarships 2027 for study in South Africa", type="bourse", pays="za", url="https://opportunitydesk.org/x"),
    _o(6, "Bourse Exemple pour jeunes Sud-Africains", type="bourse", pays="", url="https://opportunitydesk.org/x"), _o(7, "Programme Officer", pays="ca")], JOUR)


def test_laccueil_montre_un_poste_qualifie_un_accessible_et_une_bourse_a_laquelle_on_a_droit():
    assert [o["titre"] for o in chaine.pour_accueillir(VITRINE, JOUR, "bj")] == ["Comptable principal", "Stagiaire en gestion", "Exemple University Scholarship for African Students in Belgium 2027"]


@pytest.mark.parametrize("ici", ["ca", "tg", ""])
def test_un_pays_sans_poste_courant_na_pas_de_vitrine(ici):
    """Trois annonces d'ailleurs diraient qu'on n'a pas regardé où est la personne ; un seul poste de direction à l'ONU n'accueille personne."""
    assert chaine.pour_accueillir(VITRINE, JOUR, ici) == []


@pytest.fixture
def bot(monkeypatch):
    monkeypatch.setitem(main._OFFRES_PUBLIQUES, "offres", VITRINE)
    monkeypatch.setitem(main._OFFRES_PUBLIQUES, "vitrines", ("",))

    async def parler(canal, uid, *messages):
        s, r = {"user_id": uid, "channel": canal}, []
        for m in messages:
            texte, s = await main.process_text_message(s, m)
            r.append(str(texte).replace("\u00a0", " "))
        return r, s
    return lambda *a: asyncio.run(parler(*a))


@pytest.mark.parametrize("canal, uid, bonjour, dit", [
    ("whatsapp", "22990000001", "Bonjour", "Ton numéro indique : *Bénin*"), ("telegram", "901", "/start src_site_tg-bj", "D'après ta connexion, tu es *au Bénin*")])
def test_laccueil_propose_selon_le_lieu_et_le_numero_souvre(bot, canal, uid, bonjour, dit):
    (premier, deuxieme), s = bot(canal, uid, bonjour, "2")
    assert dit in premier and "1. *Comptable principal*" in premier and "Aucune ne te va" in premier and "d'où vient" not in premier
    assert "Stagiaire en gestion" in deuxieme and not s.get("_feedback_kb")
    assert not (s.get("profil") or {}).get("identite", {}).get("localisation"), "une connexion n'est pas une réponse"


@pytest.mark.parametrize("canal, uid", [("telegram", "902"), ("messenger", "903")])
def test_sans_lieu_connu_laccueil_le_demande(bot, canal, uid):
    (premier,), _ = bot(canal, uid, "/start")
    assert "dans quel pays tu vis" in premier and "1. *" not in premier


def test_un_lien_qui_annonce_sa_raison_garde_son_accueil(bot):
    (premier,), _ = bot("telegram", "904", "/start src_recr_webrecruteurs-bj")
    assert "page recruteurs" in premier and "1. *" not in premier


def test_le_pays_du_site_se_confirme_et_nentre_dans_le_profil_quapres_un_oui(bot):
    (_, _, question, apres), s = bot("telegram", "905", "/start src_site_tg-bj", "je cherche un emploi", "comptable", "oui")
    assert "Tu vis bien au Bénin ?" in question and "comptable · Bénin" in apres
    assert s["accueil"]["dits"]["vit"] == "bj" and s["source"] == "src_site_tg"
    (_, _, suite), s = bot("telegram", "906", "/start src_site_tg-bj", "je cherche un stage en informatique", "non je vis au Togo")
    assert s["accueil"]["dits"]["vit"] == "tg" and "Bénin" not in suite.split("J'ai retenu")[-1]


def test_la_recherche_du_site_continue_dans_la_conversation(bot):
    for canal, uid, arrivee in (("telegram", "907", "/start src_offres-tg-emploi_comptable_lome"),
                                ("whatsapp", "22990000002", f"{arrivees.BONJOUR}{arrivees.PHRASES['src_offres']}{arrivees.CHERCHE}emploi comptable lome")):
        (reponse,), s = bot(canal, uid, arrivee)
        assert "comptable" in reponse and s["accueil"]["dits"]["pays"] == ["tg"] and s["source"] == "src_offres", canal


def test_la_question_du_pays_ne_change_pas_sans_indice():
    faits = {"objectif": "emploi", "domaine": "comptable"}
    assert "Tu es dans quel pays" in accueil.prochaine_question(faits)[1] and "Tu vis bien au Togo" in accueil.prochaine_question(faits, indice="tg")[1]
