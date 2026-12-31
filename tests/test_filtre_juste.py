"""Ne pas présenter autre chose, ne pas dire « rien » quand l'offre est là (v5.2).

Demandé par le Propriétaire le 31/12/2026. Cinquante demandes de tous les jours rejouées sur une vraie collecte de 4 695 annonces : 9 offres existantes
oubliées, 47 % de réponses hors de propos. Chaque test garde une famille d'erreurs trouvée ce jour-là, sous des titres réécrits."""
import asyncio
import itertools
import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test")

import annonces
import db
import main
import pertinence as p
import recherche as rc

FIN = (date(2026, 12, 27) + timedelta(days=30)).isoformat()


_N = itertools.count(1)


def _o(titre, pays="bj", typ="emploi", **k):
    n = next(_N)
    return {"titre": titre, "url": f"https://site{n}.test/offre/{n}-poste", "resume": "", "type": typ, "scope": "both", "officiel": 0, "pays": pays, "deadline_iso": FIN, **k}


BRUIT = [_o(f"{m} {i}", x) for i in range(8) for m, x in (("Plombier", "bj"), ("Pilote de ligne", "ke"), ("Coiffeur", "ci"), ("Traducteur", ""))]


def _titres(offres, mots, **k):
    return [o["titre"] for o in p.classe([*offres, *BRUIT], mots, **k)]


@pytest.fixture
def demande(tmp_path, monkeypatch):
    """La vraie recherche, sans web ni IA : ce qu'une personne lit quand tout le reste est en panne."""
    base = db.OppStore(str(tmp_path / "pool.db"))
    base._ensure_feedback()

    async def _panne(*a, **k):
        raise RuntimeError("pas de modèle")

    async def _rien(*a, **k):
        return None

    async def _vide(*a, **k):
        return []
    for nom, v in (("opp_store", base), ("call_groq", _panne), ("semantic_scores", _rien), ("tavily_search", _vide), ("_send_typing", _rien)):
        monkeypatch.setattr(main, nom, v)

    def _demander(phrase, offres, uid="22997000001", nationalite="béninoise"):
        for o in [*offres, *BRUIT]:
            base.add_source(o)
        r = asyncio.run(main.run_osint({"preferences": {"nationalite": nationalite}}, phrase, uid, "whatsapp"))
        return [o["titre"] for o in r["opportunites"]], r["message"]
    return _demander


# ── A. Deux postes, un même intitulé ─────────────────────────────────────────────────────

def test_le_meme_intitule_dans_deux_pays_fait_deux_offres():
    """« Responsable des ressources humaines » à Cotonou et à Bamako : on n'en gardait qu'une, celle du Mali, « vue sur 2 sources »."""
    ici, la = ({"titre": "Responsable des ressources humaines", "url": f"https://a{n}.test/x-{n}", "pays": x} for n, x in enumerate(("Bénin", "Mali")))
    assert len(annonces.fusionner_doublons([ici, la])) == 2
    nu = [{"titre": "Chauffeur livreur", "url": f"https://b{n}.test/y-{n}", "pays": "Bénin"} for n in (0, 1)]
    assert len(annonces.fusionner_doublons(nu)) == 2, "un métier nu ne prouve rien"
    assert len(annonces.fusionner_doublons([{**x, "organisation": "Essai SARL"} for x in nu])) == 1
    memes = [{**ici, "deadline_iso": f"2027-01-1{j}", "url": f"https://c{j}.test/z-{j}"} for j in (0, 1)]
    assert len(annonces.fusionner_doublons(memes)) == 1, "à un jour près, les relais arrondissent"
    assert len(annonces.fusionner_doublons([memes[0], {**memes[1], "deadline_iso": "2027-02-20"}])) == 2


def test_un_titre_qui_dit_l_employeur_se_reunit_toujours():
    a = {"titre": "La Fondation Essai recrute un comptable à Cotonou", "url": "https://a.test/1-x", "pays": "Bénin"}
    assert len(annonces.fusionner_doublons([a, {**a, "url": "https://b.test/2-y"}])) == 1


# ── B à F. Un domaine, un métier, un titre ───────────────────────────────────────────────

def test_un_domaine_demande_trouve_les_metiers_qui_en_sont():
    assert _titres([_o("Développeur mobile senior"), _o("Développeur mobile senior", "br")], ["informatique"], candidat={"iso": "bj"})[0] == "Développeur mobile senior"
    assert _titres([_o("Développeur mobile senior")], ["informatique"], candidat={"iso": "bj"}, voisins=False), "le matin aussi : c'est son domaine"


def test_un_metier_precis_ne_ramene_pas_tout_son_domaine_en_tete():
    r = _titres([_o("Médecin généraliste"), _o("Infirmier diplômé d'État")], ["infirmier"], candidat={"iso": "bj"})
    assert r[0] == "Infirmier diplômé d'État"


@pytest.mark.parametrize("titre, mot", [("Clinique Essai : des agents médicaux", "médical"), ("Des commerciaux en boutique", "commercial")])
def test_les_pluriels_en_aux(titre, mot):
    assert _titres([_o(titre)], [mot])[:1] == [titre]


@pytest.mark.parametrize("titre", ["Formateur en génie civil", "Professor in Civil Engineering", "3 PhD Positions in Civil Engineering"])
def test_enseigner_un_metier_nest_pas_l_exercer(titre):
    assert p.classe([_o(titre), *BRUIT], ["génie civil"], voisins=False) == []
    assert _titres([_o("Formateur en génie civil")], ["formateur"])[:1] == ["Formateur en génie civil"]


def test_une_langue_precise_le_metier_sans_le_remplacer():
    r = _titres([_o("Assistant événementiel bilingue français-anglais"), _o("Enseignant de français")], ["enseignant de français"])
    assert r == ["Enseignant de français"]


def test_un_business_developer_est_un_commercial():
    assert _titres([_o("Business Developer")], ["commercial"])[:1] == ["Business Developer"]


# ── G. Un pays nommé ─────────────────────────────────────────────────────────────────────

def test_un_pays_nomme_ecarte_l_autre_bout_du_monde_et_l_inconnu():
    offres = [_o("Technicien solaire", "co"), _o("Technicien solaire", "", url="https://inconnu.test/1-a"), _o("Technicien solaire à Parakou"), _o("Technicien solaire à Lomé", "tg")]
    assert _titres(offres, ["technicien solaire"], vises={"bj"}, candidat={"iso": "bj"}) == ["Technicien solaire à Parakou", "Technicien solaire à Lomé"]


def test_un_poste_a_distance_complete_et_le_dit(demande):
    titres, msg = demande("un emploi de comptable au Bénin", [_o("Comptable, remote", ""), _o("Comptable à Cotonou")])
    assert titres == ["Comptable à Cotonou", "Comptable, remote"] and "à distance, pays à vérifier" in msg


def test_on_dit_franchement_que_rien_nest_dans_le_pays_nomme(demande):
    titres, msg = demande("un emploi de couturier au Bénin", [_o("Couturier", "tg")])
    assert titres == ["Couturier"] and "rien d'ouvert au Bénin" in msg and "📍 Togo" in msg
    assert msg.index("rien d'ouvert") < msg.index("Couturier"), "avant la liste, pas après"


def test_hors_du_continent_seulement_si_rien_nest_plus_pres():
    offres = [_o("Caissier", "gb"), _o("Caissière", "cg")]
    assert _titres(offres, ["caissier"], candidat={"iso": "bj"}) == ["Caissière"]
    assert _titres(offres[:1], ["caissier"], candidat={"iso": "bj"}) == ["Caissier"]


def test_un_titre_du_web_qui_nomme_un_autre_pays_est_ecarte():
    dem = rc.comprendre({}, "emploi comptable au Bénin", "22997000001", "whatsapp")
    web = [{"title": f"Comptable, {x}", "url": f"https://w.test/{n}-poste", "content": ""} for n, x in enumerate(("Casablanca, Maroc", "Parakou, Bénin", "poste à pourvoir"))]
    assert [s["title"] for s in rc.ecarter(dem, web, date(2026, 12, 27))] == ["Comptable, Parakou, Bénin", "Comptable, poste à pourvoir"]


# ── H. Plusieurs postes dans une annonce ─────────────────────────────────────────────────

def test_une_annonce_a_plusieurs_postes_se_montre_et_se_presente(demande):
    titres, msg = demande("je cherche un emploi d'infirmier", [_o("L'hôpital Essai recrute 14 agents médicaux et techniques", resume="infirmier, laborantin, électricien")])
    assert titres and "Plusieurs postes dans cette annonce" in msg


# ── I et J. Un stage est un stage, une formation est une formation ───────────────────────

def test_un_stage_demande_ne_rend_jamais_un_emploi(demande):
    titres, msg = demande("un stage en communication à Cotonou", [_o("Chargé de communication"), _o("Assistant communication")])
    assert not {"Chargé de communication", "Assistant communication"} & set(titres), msg


def test_une_formation_demandee_ne_rend_pas_une_bourse(demande):
    titres, _ = demande("formation gratuite en cybersécurité", [_o("Bourse de master en cybersécurité", "fr", "bourse"), _o("Les essentiels de la cybersécurité", "", "formation"),
                                                               _o("Leadership Camp in Africa", "", "formation", tous_domaines=1)])
    assert titres == ["Les essentiels de la cybersécurité"]
    assert rc.comprendre({}, "bourse pour une formation en cybersécurité", "22997000001", "whatsapp").type_mot != "formation"


def test_un_metier_et_un_pays_nommes_ne_rendent_pas_un_cours():
    offres = [_o("Agent de sécurité", "tg"), _o("Devenir agent de sécurité incendie", "", "formation")]
    assert _titres(offres, ["agent de sécurité"], vises={"tg"}, metier_dabord=True) == ["Agent de sécurité"]


# ── K à M ────────────────────────────────────────────────────────────────────────────────

def test_un_sujet_dexamen_corrige_nest_pas_une_offre():
    for t in ("Concours BTS transit : épreuves de maths et de français avec réponses", "Anciens sujets et corrigés du concours"):
        assert p.pas_une_offre(rc.so.plie(t), "https://x.test/1"), t
    assert not p.pas_une_offre(rc.so.plie("Concours d'entrée à l'école Essai : épreuves le 12 mars"), "https://x.test/2")


def test_dans_une_ong_cest_l_employeur_qui_repond(demande):
    titres, _ = demande("je veux travailler dans une ONG au Bénin", [_o("Gestionnaire de base de données", typ="ong"), _o("Gestionnaire de paie")])
    assert titres == ["Gestionnaire de base de données"]


def test_a_defaut_du_metier_le_domaine_dans_le_pays(demande):
    """« Sage-femme au Niger » ne rendait que des portails, une ONG y cherchait une responsable des soins."""
    titres, msg = demande("poste de sage-femme au Niger", [_o("Médecin chef de clinique", "ne")])
    assert titres == ["Médecin chef de clinique"] and "dans le même domaine" in msg and "/100" not in msg


# ── N. Les bourses ───────────────────────────────────────────────────────────────────────

def test_la_bourse_du_domaine_avant_celle_qui_souvre_a_tous(demande):
    toutes = [_o(f"Fully Funded Scholarship for Africans {i}", "", "bourse", tous_domaines=1) for i in range(5)]
    titres, _ = demande("une bourse pour étudier l'informatique", [*toutes, _o("Artificial Intelligence Fellowship 2027", "", "bourse"),
                                                                 _o("AI Startup Accelerator Grant", "", "bourse")])
    assert titres[0] == "Artificial Intelligence Fellowship 2027" and "AI Startup Accelerator Grant" not in titres
