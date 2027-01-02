"""Un poste, un employeur, une ville, et une seule ligne par offre (v5.16).

Le 2 janvier 2027, la page du Bénin montrait 86 annonces : un même poste de contrôleur de gestion y figurait trois fois, un poste ouvert dans cinq villes y
prenait cinq lignes, et le métier se lisait après « La société X recrute un (01) ». Les employeurs de ces essais sont inventés."""
import os
import pathlib
import sys
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import chercher
import collecte
import intitules
import offres_publiques as op

JOUR = date(2026, 12, 28)
CHEZ_LUI, RELAIS, LIEN_SEUL = "https://essai.applytojob.com/apply", "https://unvacancies.org/x", "https://jobsbenin.org/x"


def _o(n, titre, url=CHEZ_LUI, **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"{url}/{n}", "resume": "", "date": "", "type": "emploi", "scope": "both", "deadline_iso": "",
            "created_at": f"2026-12-28T05:{n % 60:02d}:00+00:00", "officiel": 0, "national": 0, "pays": "bj", "organisme": "", "eligibles": "", **k}


def _page(pool, chemin="benin"):
    return op.page(op.choisir(pool, JOUR), chemin, 1, JOUR)


# ── Lire un titre ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre, orga, attendu", [
    ("Recrutement ESSAI-CUBE : Chef de Projet Digital Senior (Dakar)", "", ("Chef de Projet Digital Senior", "ESSAI-CUBE", "Dakar")),
    ("Recrutement urgent : Vendeuse", "", ("Vendeuse", "", "")),
    ("EXEMPLE recruits 01 Finance Manager", "", ("1 Finance Manager", "EXEMPLE", "")),
    ("UN Women: Finance Associate, Beirut, Lebanon", "UN Women", ("Finance Associate", "UN Women", "Beirut")),               # « UN » n'est pas un article
    ("Key Account Manager-3999 - Key Account Manager H/F", "Maison Essai", ("Key Account Manager H/F", "Maison Essai", "")),
    ("Essai Solaire Store Executive, Tanguieta", "Essai Solaire", ("Store Executive", "Essai Solaire", "Tanguieta")),
    ("Security Adviser – Essai Afghanistan", "Essai", ("Security Adviser", "Essai", "")),
    ("Chargé de programme Essai Secours · Bandiagara, Mali", "", ("Chargé de programme Essai Secours", "", "Bandiagara")),       # une ville que nous ne connaissons pas
    ("Information officer NO-2 port sudan sudan", "Essai", ("Information officer NO-2 port sudan", "Essai", "")),               # et non « NO-2 port »
    ("La Croix-Essai ouvre un recrutement pour les postes suivants : (1) Responsable Suivi-Évaluation, (1) Assistant logistique", "",
     ("Responsable Suivi-Évaluation, Assistant logistique", "Croix-Essai", "")),
    ("Essai recrute : Consultant chargé de la retraite du bureau de Essai Sénégal", "", ("Consultant chargé de la retraite du bureau de Essai", "Essai", "")),
    ("Agent d'entreprise communautaire (H/F) / Bénin", "", ("Agent d'entreprise communautaire (H/F)", "", ""))])
def test_le_poste_lemployeur_et_la_ville(titre, orga, attendu):
    assert tuple(intitules.lire(titre, orga, True, ["tanguieta"])) == attendu


@pytest.mark.parametrize("titre", ["Jobs at Essai Limited", "Fresh Jobs at Essai", "Latest Recruitment at Essai Group", "Open Positions at Essai", "Career Opportunities at Essai, Kenya", "Essai recrute (04 postes)"])
def test_une_annonce_qui_ne_dit_pas_le_metier(titre):
    lu = intitules.lire(titre)
    assert lu.poste == "" and lu.employeur.startswith("Essai")


def test_le_titre_dune_bourse_reste_entier():
    titre = "Bourses de master au Canada"
    assert op._a_montrer(op._une(_o(1, titre, type="bourse", pays="ca")), JOUR)["titre"] == titre


def test_un_titre_en_cyrillique_nomme_un_poste():
    """Nos motifs ne lisent que l'alphabet latin : deux annonces différentes, réduites à rien, passaient pour la même."""
    a, b = (intitules.lire(t, "Essai") for t in ("Консультант по цифровизации", "Интеграция гендерного подхода"))
    assert a.poste and b.poste and intitules.mots(a.poste) != intitules.mots(b.poste)


@pytest.mark.parametrize("un, autre, pays, meme", [
    ("Groupe Exemple", "Exemple Bénin", "bj", True), ("Exemple SARL", "La société Exemple", "bj", True), ("LuxEssai (Luxembourg)", "LuxEssai", "bj", True),
    ("Exemple Bénin", "Exemple Togo", "bj", False),                          # le pays d'à côté distingue deux filiales
    ("Ambassade du Bénin", "Ambassade du Japon", "bj", False), ("Air Bénin", "Air Essai", "bj", False), ("Université du Bénin", "Université de Lomé", "bj", False)])
def test_la_meme_maison(un, autre, pays, meme):
    assert (intitules.maison(un, pays) == intitules.maison(autre, pays)) is meme


# ── Deux annonces, une offre ? ──────────────────────────────────────────────────────

def _trait(quoi, fin="", villes=(), source="a.org", langue="fr"):
    return {"mots": intitules.mots(quoi), "fin": fin, "villes": list(villes), "source": source, "langue": langue}


@pytest.mark.parametrize("a, b", [
    (_trait("Conducteur de véhicule de direction", "2027-01-06"), _trait("Conducteurs de véhicules de direction", source="b.org")),
    (_trait("Coordonnateur(rice) logistique"), _trait("Coordonnateur logistique")),
    (_trait("2 Programme Officers (ROF)"), _trait("Programme Officers (ROF)")),
    (_trait("Programme Officer, Social Safeguarding", "2027-01-02", langue="en"), _trait("Programme officer social safeguarding NO-2", "2027-01-02", source="b.org", langue="en")),
    (_trait("Programme Associate (Gender / CFM)", "2027-01-13", langue="en"), _trait("Chargé(e) de programme (Genre / CFM)", "2027-01-13", source="b.org")),
    (_trait("", "2027-01-08"), _trait("Contrôleur de gestion", "2027-01-08")), (_trait(""), _trait("", source="b.org"))])
def test_une_seule_offre(a, b):
    assert intitules.meme_annonce(a, b) and intitules.meme_annonce(b, a)


@pytest.mark.parametrize("a, b, pourquoi", [
    (_trait("Programme Associate (Nutrition)", "2027-01-13"), _trait("Programme Associate (Gender)", "2027-01-13", source="b.org"), "chacun a son sujet"),
    (_trait("Child Protection Officer P-3"), _trait("Child Protection Officer P-4", source="b.org"), "chacun a son grade"),
    (_trait("Contrôleur de gestion", "2027-01-08"), _trait("Contrôleur de gestion", "2027-02-20", source="b.org"), "deux dates limites"),
    (_trait("Chef d'agence commerciale", villes=["parakou"]), _trait("Chef d'agence commerciale", villes=["cotonou"]), "deux villes"),
    (_trait("Comptable"), _trait("Comptable", source="b.org"), "un métier seul, sans date, ne prouve rien"),
    (_trait("Chargé de projet"), _trait("Chargé de projet résilience et inclusion", source="b.org"), "trop court pour trancher"),
    (_trait("Assistant comptable et financier"), _trait("Assistant comptable et financier principal"), "un site qui publie deux titres publie deux postes"),
    (_trait("", "2027-01-08"), _trait("", source="b.org"), "« X recrute » et « Le groupe X recrute » : la date de l'un n'est pas celle de l'autre"),
    (_trait(""), _trait("Contrôleur de gestion", source="b.org"), "rien ne dit que « X recrute » parle de ce poste-là")])
def test_deux_offres(a, b, pourquoi):
    """Une ligne de trop encombre ; une offre cachée est une offre perdue."""
    assert not intitules.meme_annonce(a, b) and not intitules.meme_annonce(b, a), pourquoi


def test_une_offre_relayee_ne_prend_quune_ligne_et_recoit_la_date_de_sa_copie():
    pool = [_o(1, "Contrôleur de gestion - Cotonou", organisme="Groupe Exemple"), _o(2, "Exemple Bénin recrute un Contrôleur de gestion à Cotonou", LIEN_SEUL, deadline_iso="2027-01-08"),
            _o(3, "Exemple Bénin recrute", "https://emploitogo.info/x", deadline_iso="2027-01-08")]
    for _ in range(2):                                         # le deuxième tri relit ce que le premier a gardé : la date reçue n'y est pas écrite
        o, = _page(pool)["offres"]
        assert (o["titre"], o["chez"], o["lieu"], o["fin"], o["direct"]) == ("Contrôleur de gestion", "Groupe Exemple", "Cotonou, Bénin", "2027-01-08", False)
    o, = _page(pool[:1])["offres"]
    assert o["fin"] == "", "sans la copie, personne ne connaît la date"


def test_le_titre_tire_dune_adresse_laisse_la_place_a_celui_du_relais():
    fin = {"deadline_iso": "2027-01-12", "organisme": "Essai"}
    o, = _page([_o(1, "Nutrition specialist nutrition governance systems NO-3 cotonou benin", **fin), _o(2, "Nutrition Specialist (Nutrition Governance Systems)", RELAIS, **fin)])["offres"]
    assert o["titre"] == "Nutrition Specialist (Nutrition Governance Systems)" and o["source"] == "essai.applytojob.com", "le lien reste celui de l'employeur"


# ── Un poste dans plusieurs villes ──────────────────────────────────────────────────

RESEAU = [_o(n, f"Area Business Manager, {v}", organisme="Essai Solaire") for n, v in enumerate(("Kétou", "Kilibo", "Kouandé", "Tanguiéta", "Savalou"), 1)]


def test_le_meme_poste_dans_cinq_villes_tient_sur_une_ligne():
    p = _page([*RESEAU, _o(9, "Comptable", organisme="Maison Exemple")])
    assert p["total"] == 2 and [r["n"] for r in p["filtres"]["rubriques"]] == [2], "le compte du filtre et la liste disent le même nombre"
    o = next(x for x in p["offres"] if x["chez"] == "Essai Solaire")
    assert o["titre"] == "Area Business Manager" and o["lieu"].endswith(" et 2 autres villes, Bénin") and o["lieu"].count(",") == 3
    assert chercher.trouver(op.choisir(RESEAU, JOUR), "area business manager", 1, JOUR)["total"] == 1


def test_la_page_dune_ville_montre_lannonce_de_cette_ville():
    o, = _page(RESEAU, "benin/kilibo")["offres"]
    assert o["lieu"] == "Kilibo, Bénin" and o["id"] == RESEAU[1]["id"][:12]
    f = op.fiche(op.choisir(RESEAU, JOUR), o["id"], JOUR)
    assert sorted(x["nom"] for x in f["ailleurs"]) == ["Kouandé", "Kétou", "Savalou", "Tanguiéta"] and o["id"] not in {x["id"] for x in f["ailleurs"]}


def test_une_annonce_quon_ne_reprend_pas_garde_sa_ligne():
    """Elle n'a pas de page chez nous : les autres villes ne seraient plus joignables."""
    assert _page([{**o, "url": f"{LIEN_SEUL}/{n}"} for n, o in enumerate(RESEAU)])["total"] == 5


def test_sans_pays_le_lieu_reste_dans_le_titre():
    o = op._a_montrer(op._une(_o(1, "Comptable principal, Nairobi", organisme="Essai", pays="")), JOUR)
    assert o["titre"] == "Comptable principal, Nairobi" and o["lieu"] == ""


# ── Qui recrute ────────────────────────────────────────────────────────────────

def test_dune_annonce_publiee_ailleurs_on_ne_dit_que_ce_que_dit_son_titre():
    nomme, muet = (_page([_o(1, t, LIEN_SEUL, organisme=q)])["offres"][0] for t, q in (("Maison Exemple recrute un couturier", ""), ("Deux (02) caissiers (H/F)", "Cabinet Essai")))
    assert (nomme["titre"], nomme["chez"]) == ("Couturier", "Maison Exemple") and (muet["titre"], muet["chez"]) == ("2 caissiers (H/F)", "")


def test_une_annonce_sans_metier_garde_son_titre_et_passe_apres():
    p = _page([_o(1, "Maison Exemple recrute 28 postes", LIEN_SEUL), _o(0, "Comptable", organisme="Essai")])["offres"]
    assert [(o["titre"], o["chez"]) for o in p] == [("Comptable", "Essai"), ("Maison Exemple recrute 28 postes", "")]


def test_le_secteur_colle_devant_lemployeur_sen_va():
    url = "https://emploisbenin.bj/offre/1"
    assert collecte.lire_la_carte("Logistique / Transport EXEMPLE recrute un (01) Conducteur", url)[::2] == ("EXEMPLE recrute un (01) Conducteur", "Logistique / Transport")
    assert collecte.lire_la_carte("Autres Arts / Culture / Média ESSAI recrute un monteur", url)[0] == "ESSAI recrute un monteur"
    assert collecte.lire_la_carte("African Essai recrute un Pilote / Instructeur", url)[0] == "African Essai recrute un Pilote / Instructeur"


# ── Une bourse, six sites ─────────────────────────────────────────────────────

AILLEURS = ("https://opportunitydesk.org", "https://oyaop.com", "https://opportunitiescircle.com", "https://scholarshipregion.com")


def _bourses(*lot):
    """Chaque titre vient d'un site différent, sauf quand l'essai en impose un."""
    return [o["titre"] for o in op.choisir([_o(n, t[0], t[2] if len(t) > 2 else AILLEURS[n % 4], type="bourse", pays="", deadline_iso=t[1]) for n, t in enumerate(lot)], JOUR)]


@pytest.mark.parametrize("lot", [
    (("KTH Scholarship 2027 in Sweden | Study in Europe", ""), ("KTH Scholarship 2027 in Sweden (Fully Funded)", "")),
    (("Queen Elizabeth Commonwealth Scholarships 2027 (Fully-funded)", "2027-01-13"), ("Queen Elizabeth Commonwealth Scholarship 2027 (QECS) | Fully Funded", ""),
     ("The Queen Elizabeth Commonwealth Scholarships 2027/2028 for study in a low or middle-income country", "2027-01-13")),
    (("Call for Applications: Claude Ake Visiting Chair 2027 (up to 30,000 SEK)", "2027-02-01"), ("Claude Ake Visiting Chair 2027 in Sweden: Fully Funded Three-Month Research Fellowship", "")),
    (("Commonwealth Youth Awards for Excellence in Development Work 2027", "2027-01-31"), ("Commonwealth Youth Awards 2027 | Win up to £5,000", ""))])
def test_une_bourse_racontee_par_plusieurs_sites_ne_prend_quune_ligne(lot):
    assert len(_bourses(*lot)) == 1


@pytest.mark.parametrize("un, autre, pourquoi", [
    (("Summer School 2027 in Italy", ""), ("Summer School 2027 in Japan", ""), "aucun nom propre"),
    (("KTH Scholarship 2027", "2027-01-13"), ("KTH Scholarship 2027 in Sweden", "2027-03-13"), "deux dates limites"),
    (("KTH Master's Scholarship 2027", ""), ("KTH PhD Scholarship 2027", ""), "deux niveaux"),
    (("KTH Scholarship 2026", ""), ("KTH Scholarship 2027", ""), "deux années"),
    (("Mastercard Foundation Scholars Program at Cambridge 2027", ""), ("Mastercard Foundation Scholars Program at Edinburgh 2027", ""), "une même fondation, deux universités"),
    (("Google for Startups Accelerator: Sovereign AI 2027", ""), ("Google PhD Fellowship 2027", ""), "un nom seul ne désigne rien"),
    (("Bourse d'Excellence IMT Atlantique pour le MSc Supply Chain", "2027-04-30", AILLEURS[0]), ("Bourse d'Excellence IMT Atlantique pour le MSc Nuclear", "2027-04-30", AILLEURS[0]), "un même site")])
def test_deux_appels_gardent_chacun_leur_ligne(un, autre, pourquoi):
    assert len(_bourses(un, autre)) == 2, pourquoi


def test_la_date_connue_dun_seul_site_profite_a_la_ligne_gardee():
    o, = op.choisir([_o(1, "KTH Scholarship 2027 in Sweden", AILLEURS[0], type="bourse", pays=""), _o(2, "KTH Scholarship 2027", AILLEURS[1], type="bourse", pays="", deadline_iso="2027-01-15")], JOUR)
    assert o["fin"] == "2027-01-15"
