"""La chaîne WhatsApp (v5.11) : une offre par message, ce qui est requis, rien d'inventé. Les titres et les exigences sont ceux d'annonces du 1er janvier 2027."""
import asyncio
import os
import pathlib
import re
import sys
import types
from datetime import date, datetime, timedelta

import pytest

os.environ.setdefault("FORGE_NEX_API_KEY", "x")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))

import catalogue
import chaine
import collecte
import dates
import db
import main
import offres_publiques as op
import pertinence
import reseaux

JOUR = date(2026, 12, 28)                          # un lundi


def _o(n, titre, url="https://unvacancies.org/x", **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"{url}/{n}", "resume": "", "date": "", "type": "emploi", "scope": "both", "deadline_iso": "2027-01-20",
            "created_at": f"2026-12-28T05:{n % 60:02d}:00+00:00", "officiel": 0, "national": 0, "pays": "bj", "organisme": "", "eligibles": "", **k}


def _une(titre, **k):
    o, = op.choisir([_o(1, titre, **k)], JOUR)
    return o


def _profil(*lignes, nom="Profil demandé"):
    return [{"nom": nom, "lignes": list(lignes)}]


# ── La cadence ───────────────────────────────────────────────────────────────────────────

def test_sept_messages_par_jour_rubriques_comprises():
    for nom in reseaux.NOMS:
        assert len(chaine.PROGRAMME[nom]) + ("chaine" in reseaux.OU.get(nom, ())) == 7, nom
    assert set(t for jour in chaine.PROGRAMME.values() for t in jour.values()) == set(chaine.NOMS)
    semaine = chaine.semaine()
    assert all(f"*{nom.capitalize()}* : 7 h" in semaine for nom in reseaux.NOMS) and semaine.count(" h, ") == 49


def test_les_heures_se_suivent_sans_se_marcher_dessus():
    for nom, jour in chaine.PROGRAMME.items():
        heures = sorted([*jour, *([reseaux.MOMENT_CHAINE] if "chaine" in reseaux.OU.get(nom, ()) else [])])
        assert len(set(heures)) == 7 and all(b - a >= 2 for a, b in zip(heures, heures[1:], strict=False)) and heures[0] >= 7 and heures[-1] <= 20, nom


@pytest.mark.parametrize("quand, attendu", [
    (datetime(2027, 1, 4, 9, 0), (9, "pres")), (datetime(2027, 1, 4, 10, 59), (9, "pres")), (datetime(2027, 1, 4, 11, 0), (11, "debuter")), (datetime(2027, 1, 4, 15, 0), None),
    (datetime(2027, 1, 4, 7, 5), None), (datetime(2027, 1, 6, 7, 5), (7, "pres")), (datetime(2027, 1, 4, 16, 1), (16, "ailleurs")), (datetime(2027, 1, 4, 18, 5), (18, "etudes")),
    (datetime(2027, 1, 10, 7, 5), (7, "etudes")), (datetime(2027, 1, 4, 22, 0), None), (datetime(2027, 1, 4, 5, 0), None)])
def test_l_heure_de_la_chaine(quand, attendu):
    """Lundi 7 h : la rubrique du matin tient déjà la place. Mercredi et dimanche, il n'y en a pas."""
    assert chaine.creneau(quand) == attendu


@pytest.mark.parametrize("texte, theme", [("", "pres"), ("bourses", "etudes"), ("Formations", "etudes"), ("ailleurs", "ailleurs"), ("débuter", "debuter"), ("sans diplôme", "debuter"), ("3", "pres")])
def test_demander_un_theme(texte, theme):
    assert chaine.theme_demande(texte) == theme


# ── Le poste d'abord ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre, quoi, qui", [
    ("SOBEBRA recrute un (01) Conducteur de véhicule de direction", "Conducteur de véhicule de direction", "SOBEBRA"),
    ("La Croix-Rouge Béninoise recrute un(e) Coordonnateur(rice) Logistique basé(e) à Porto-Novo", "Coordonnateur(rice) Logistique", "Croix-Rouge Béninoise"),
    ("Une boutique de Bubble Tea recrute des serveurs et des barmans à Abomey-Calavi", "Serveurs et barmans", "Une boutique de Bubble Tea"),
    ("Une pharmacie recrute quatre (04) Auxiliaires de pharmacie à Abomey-Calavi", "4 Auxiliaires de pharmacie", "Une pharmacie"),
    ("Groupe Orabank recrute 02 postes (Contrôleur de Gestion et Chef Service Acquisitions & Emissions) Groupe Orabank Le Groupe…",
     "Contrôleur de Gestion et Chef Service Acquisitions & Emissions", "Groupe Orabank"),
    ("Le groupe hôtelier Accor recrute : Contrôleur-euse des coûts – Cotonou, Bénin", "Contrôleur-euse des coûts", "Groupe hôtelier Accor"),
    ("Recrutement urgent de quatre (04) aides ménagères à Cotonou et Abomey-Calavi", "4 aides ménagères", ""),
    ("Congo : la société Ekoundou recrute une caissière à Brazzaville", "Caissière", "Société Ekoundou"),
    ("Responsable d'Agence - Parakou, Bénin", "Responsable d'Agence", ""), ("Stagiaire en développement local", "Stagiaire en développement local", ""),
    ("Agent(e) de maintenance et réparation", "Agent(e) de maintenance et réparation", ""), ("Juriste principal - 26359-FT OMPI", "Juriste principal OMPI", ""),
    ("Assistant de recherche en agronomie", "Assistant de recherche en agronomie", ""),       # « recherche » n'est pas un verbe ici
    ("Operations Expert 🇨🇮", "Operations Expert", ""), ("Accountant at the Exemple Oil Services Limited", "Accountant", "Exemple Oil Services Limited"),
    ("Partnerships officer 10 months cotonou benin", "Partnerships officer 10 months", ""), ("Attaché de presse à l'ambassade du Bénin", "Attaché de presse à l'ambassade du Bénin", "")])
def test_lintitule_du_poste_et_lemployeur(titre, quoi, qui):
    assert chaine.poste(_une(titre)) == (quoi, qui)


@pytest.mark.parametrize("titre", ["Orabank Bénin recrute", "Hôtel Le Trône recrute 09 responsables", "PSIE recrute 28 postes dans plusieurs domaines au Bénin", "ADOLÉ SARL recrute pour 4 postes à Abomey-Calavi",
                                   "Recrutement urgent : 13 personnes recherchées pour 7 types de postes", "La société Essai recrute (plusieurs postes)",
                                   "Recrutement pour le complexe avicole intégré d’Avétonou. 12 postes ouverts", "Une société spécialisée dans le BTP recrute en Guinée-Conakry"])
def test_un_titre_sans_metier_ne_part_pas_sur_la_chaine(titre):
    """On ne saurait pas s'il faut cliquer. L'annonce reste sur le site."""
    o = {"id": "1", "titre": titre, "type": "emploi", "organisme": "", "villes": []}
    assert chaine.poste(o)[0] == ""


@pytest.mark.parametrize("titre, marche", [
    ("SOBEBRA recrute 02 agences pour la gestion des équipements du centre culturel sportif", True), ("Humanité & Inclusion lance un appel d’offres au Togo", True),
    ("L’ABREDEP recrute un prestataire pour l’hébergement de sa plateforme numérique", True),
    ("Une agence recrute un comptable", False), ("Le cabinet Essai recrute une assistante", False), ("Une entreprise recrute deux chauffeurs", False), ("Responsable des appels d'offres", False),
    ("Cabinet recrute un agent pour la réception", False)])
def test_un_marche_pour_les_entreprises_nest_pas_une_offre(titre, marche):
    assert pertinence.pas_une_offre(titre) is marche


# ── Ce qu'il faut savoir avant de cliquer ────────────────────────────────────────────────

@pytest.mark.parametrize("lignes, attendu", [
    (["(02) ans minimum d'expérience à un poste similaire ;", "Maîtrise des logiciels comptables (Perfecto, .....)"],
     ["2 ans minimum d'expérience à un poste similaire", "Maîtrise des logiciels comptables (Perfecto…)"]),
    (["Vous avez au moins 3 ans d’expérience en comptabilité", "Vous êtes autonome, organisé(e) et respectueux(se) des délais."], ["Au moins 3 ans d’expérience en comptabilité"]),
    (["Aucun diplôme spécifique n'est exigé pour ce poste"], ["Aucun diplôme spécifique n'est exigé pour ce poste"]),
    (["Bachelor's degree in accounting", "Current registration and valid practising licence"], ["Diplôme : Licence (bac+3)"]),
    (["Current registration and valid practising licence with the council"], []),              # le permis d'exercer n'est pas un diplôme
    (["Diploma or Bachelor's degree in Information Technology", "1 to 3 years of hands-on experience in technical assist"], ["Diplôme : Licence (bac+3) ou équivalent", "Expérience : 1 an"]),
    (["Have a Degree or its equivalent in a business-related course", "Have maximum of 2 years experience in a similar role"], ["Un diplôme universitaire ou équivalent", "Expérience : 2 ans au plus"]),
    (["6+ years with a master's"], ["Diplôme : Master (bac+5)", "Expérience : 6 ans"]),
    (["2 years with a bachelor's or 3 years with secondary school"], ["Diplôme : Bac", "Expérience : 3 ans"]),
    (["7 years with a bachelor'sOr 17 years with secondary school"], ["Diplôme : Licence (bac+3)", "Expérience : 7 ans"]),     # dix-sept ans à la place de la licence n'aide personne
    (["7+ years of experience in equity trading", "At least 3 years of buy-side experience"], ["Expérience : 7 ans"]), (["7 or more years of work experience"], ["Expérience : 7 ans"]),
    (["Meet the student criteria, including at least two years of relevant undergraduate study and experience"], []),          # deux ans d'études, pas de métier
    (["You master spreadsheets for data gathering", "You are fluent in English and French (spoken / written)"], ["Langues : français et anglais"]),
    (["Valid driving licence", "Excellent command of Excel and PowerPoint"], ["Permis de conduire", "Logiciels : Excel et PowerPoint"]),
    (["Une expérience de 5 ans serait un plus"], []), (["Un master est un atout"], []), (["Master the tools of the team", "Master data management"], []),
    (["Our company has 40 years of experience in the region"], [])])
def test_ce_qui_est_requis_se_lit_dans_lannonce(lignes, attendu):
    assert chaine.exigences(_une("Gestionnaire de portefeuille"), _profil(*lignes)) == attendu


def test_sans_lannonce_rien_nest_devine():
    """« Métier souvent ouvert sans diplôme » était déduit du métier, pas lu : le Propriétaire a demandé ce qui est requis, et rien d'autre."""
    assert chaine.exigences(_une("Comptable principal")) == chaine.exigences(_une("Chauffeur poids lourd")) == []
    assert chaine.exigences(_une("Chauffeur, sans diplôme")) == ["Aucun diplôme demandé"]
    assert chaine.exigences(_une("NONVI Voyage recrute des conducteurs expérimentés d’autocars")) == ["Expérience demandée"]
    assert "souvent" not in chaine.message(_une("Chauffeur poids lourd"), JOUR) and "Les conditions sont dans l'annonce." in chaine.message(_une("Chauffeur poids lourd"), JOUR)
    assert "Ce qui est requis" not in chaine.message(_une("Chauffeur poids lourd"), JOUR)


def test_quatre_points_au_plus_et_jamais_deux_fois_la_meme_chose():
    lus = _profil("Licence en gestion ou équivalent", "Trois ans d’expérience dans la vente", "Maîtrise du français et de l’anglais", "Maîtrise d’Excel", "Permis de conduire B")
    points = chaine.exigences(_une("Chef d'agence"), lus)
    assert points[:3] == ["Licence en gestion ou équivalent", "Trois ans d’expérience dans la vente", "Maîtrise du français et de l’anglais"] and len(points) <= 4
    assert not [x for x in points if x.startswith(("Diplôme :", "Expérience :", "Langues :"))]


def test_le_niveau_colle_au_titre_devient_une_exigence():
    """Emplois Bénin écrit « Niveau BAC+5 UNOPS recrute… » : l'étiquette quitte le titre, pas le fait."""
    o = _une("EXCLUSIF Niveau BAC+5 Une agence recrute un juriste d'entreprise", url="https://www.emploisbenin.bj/x")
    assert chaine.poste(o)[0] == "Juriste d'entreprise" and chaine.exigences(o) == ["Diplôme : Bac+5"]


def test_une_ligne_trop_longue_sarrete_a_une_virgule():
    lus = _profil("BTS ou Licence en Gestion Commerciale, Marketing, Finance, Management avec au moins 3 années d’expérience en Management d’équipe, une expérience dans le secteur de la santé étant")
    assert chaine.exigences(_une("Responsable d'Agence"), lus) == ["BTS ou Licence en Gestion Commerciale, Marketing, Finance, Management avec au moins 3 années d’expérience en Management d’équipe"]


ANGLAIS = ("Diploma or Bachelor's degree in Information Technology", "1 to 3 years of hands-on experience in technical support", "Fluent English; proficiency in local national languages")


def test_une_annonce_en_anglais_se_dit_en_francais():
    o, lus = _une("Technology Operations Associate"), _profil(*ANGLAIS)
    a_dire = chaine.a_traduire(o, lus)
    assert a_dire == list(ANGLAIS)
    francais = chaine.traduites(a_dire, "1. Diplôme ou licence en informatique\n2. De 1 à 3 ans d'expérience pratique en support technique\n3. Anglais courant et maîtrise des langues locales")
    lus = chaine.en_francais(lus, francais)
    assert chaine.exigences(o, lus)[:3] == ["Diplôme ou licence en informatique", "De 1 à 3 ans d'expérience pratique en support technique", "Anglais courant et maîtrise des langues locales"]
    assert "Annonce en anglais" in chaine.message(o, JOUR, lus), "notre traduction ne change pas la langue de l'annonce"


@pytest.mark.parametrize("reponse", [
    "", "Diplôme ou licence en informatique\nDe 2 à 5 ans d'expérience pratique\nAnglais courant",                              # un chiffre changé
    "Diplôme ou licence en informatique\nDe 1 à 3 ans d'expérience pratique", "Voici la traduction :\nDiplôme ou licence\nDe 1 à 3 ans d'expérience\nAnglais courant",
    "\n".join(ANGLAIS)])
def test_une_traduction_douteuse_ne_sort_pas(reponse):
    assert chaine.traduites(list(ANGLAIS), reponse) == [] and chaine.en_francais(_profil("x"), []) == _profil("x")


def test_une_annonce_en_francais_ne_se_traduit_pas():
    assert chaine.a_traduire(_une("Programme Associate"), _profil("Licence en gestion et trois ans d’expérience dans la conduite de programmes")) == []


def test_la_langue_est_celle_de_lannonce_pas_celle_du_titre():
    o = _une("Programme Associate", organisme="WFP")
    assert "Annonce en anglais" in chaine.message(o, JOUR) and chaine.poste(o)[1] == "PAM"
    assert "anglais" not in chaine.message(o, JOUR, _profil("Connaissance approfondie des questions de genre et de la sécurité alimentaire", "Solides compétences dans la conception de programmes"))


def test_une_bourse_dit_pour_qui_elle_est():
    o = _une("Exemple University Scholarship for African Students 2027 | Fully Funded", type="bourse", pays="be")
    texte = chaine.message(o, JOUR)
    assert texte.startswith("🎓 *Exemple University Scholarship for African Students 2027*\n") and "📄 Financement complet annoncé · annonce en anglais" in texte
    assert "*Pour qui*\n• Annoncé pour les Africains, vérifie que ton pays est dans la liste" in texte and "Ce qui est requis" not in texte
    femmes = _une("Exemple Fellowship for African Women 2027", type="bourse", pays="")
    assert chaine.exigences(femmes) == ["Réservé aux femmes africaines, vérifie que ton pays est dans la liste"]


def test_pour_les_africains_ne_veut_pas_dire_pour_le_benin():
    """Une bourse « for African Women » n'acceptait que le Kenya, le Malawi, le Rwanda, la Tanzanie et l'Ouganda."""
    o, = op.choisir([_o(1, "Exemple Fellowship 2027 for African Women", type="bourse", pays="")], JOUR)
    assert chaine.retenir([o], {o["id"]: _profil("Citizens of and residing in Kenya, Malawi, Rwanda, Tanzania or Uganda")}, "etudes") is None
    assert chaine.retenir([o], {o["id"]: _profil("Citizens of Benin, Togo or Ghana")}, "etudes") and chaine.retenir([o], {o["id"]: _profil("Citizens of any African country")}, "etudes")


def test_un_prix_nest_pas_une_bourse():
    signes = [chaine.message(_une(t, type="bourse", pays=""), JOUR)[0] for t in ("Africa AiPreneur Prize 2027", "Bourse de master en agronomie", "Concours de nouvelles de la jeunesse")]
    assert signes == ["🏆", "🎓", "🏆"]


def test_le_message_entier():
    o = _une("Comptable GDIZ", organisme="Falcon Consulting International", resume="Poste basé à Cotonou", deadline_iso="2027-01-14")
    assert chaine.message(o, JOUR, _profil("(02) ans minimum d'expérience à un poste similaire", "Bonne maîtrise de Microsoft Excel")).splitlines() == [
        "💼 *Comptable GDIZ*", "📍 Cotonou, Bénin", "🏢 Falcon Consulting International", "", "*Ce qui est requis*", "• 2 ans minimum d'expérience à un poste similaire", "• Bonne maîtrise de Microsoft Excel", "",
        "⏳ Jusqu'au 14 janvier", f"👉 Voir l'offre et postuler : {op.SITE}/o/{o['id']}", "",
        f"Il y en a d'autres, au Bénin et ailleurs : {op.SITE}/offres", f"Un coup de main pour ton CV ou ta lettre : {op.SITE}/wa/src_chaine_wa"]
    assert "⏳" not in chaine.message(_une("Comptable", deadline_iso="", date="2026-12-27"), JOUR), "une date inconnue ne s'invente pas"


def test_une_date_lointaine_garde_son_annee():
    assert "29 décembre 2027" in chaine.message(_une("Comptable principal", deadline_iso="2027-12-29"), JOUR)


@pytest.mark.parametrize("ligne, dit", [("Open to nationals and legal residents of Benin only", "Ressortissants et résidents du pays seulement (Bénin)"),
                                        ("Open to nationals of the duty station country", "Ressortissants du pays seulement (Bénin)"), ("Open to all nationalities", ""),
                                        ("You must have the right to work in the UK for the full duration", "Il faut déjà avoir le droit de travailler dans le pays")])
def test_a_qui_cest_reserve(ligne, dit):
    assert chaine.reserve(_une("Programme Associate"), _profil(ligne)) == dit


# ── Le choix ─────────────────────────────────────────────────────────────────────────────

def _pool(*titres, **k):
    return op.choisir([_o(n, t, organisme=f"Structure {n}", **k) for n, t in enumerate(titres, 1)], JOUR)


METIERS = ("Comptable principal", "Infirmier de santé publique", "Chauffeur poids lourd", "Développeur web", "Juriste d'entreprise", "Agronome de terrain", "Électricien bâtiment", "Cuisinier de restaurant")


def test_des_metiers_differents_dans_un_meme_message():
    pool = _pool("Comptable principal", "Comptable clientèle", "Aide-comptable", "Chef comptable", *METIERS[1:4])
    assert len({o["familles"][0] for o in chaine.choisir(pool, "pres", JOUR)}) == 4


def test_le_benin_dabord_puis_ses_voisins():
    pool = op.choisir([_o(n, t, pays=p, organisme=f"Structure {n}", url=f"https://site{n}.unvacancies.org/x") for n, (t, p) in enumerate(zip(METIERS, ("ke", "tg", "bj", "ci", "bj", "fr", "bj", "sn"), strict=True))], JOUR)
    assert [o["pays"] for o in chaine.choisir(pool, "pres", JOUR)][:3] == ["bj", "bj", "bj"]
    assert "bj" not in {o["pays"] for o in chaine.choisir(pool, "ailleurs", JOUR)} and "fr" not in {o["pays"] for t in chaine.NOMS for o in chaine.choisir(pool, t, JOUR)}


def test_une_offre_deja_passee_ne_revient_pas_meme_copiee_ailleurs():
    un, = op.choisir([_o(1, "Comptable principal au port de Cotonou", organisme="Structure Essai")], JOUR)
    deja = chaine.noter(None, un)
    copies = op.choisir([_o(1, "Comptable principal au port de Cotonou", organisme="Structure Essai"), _o(2, "Structure Essai recrute un Comptable principal au port", url="https://www.emploisbenin.bj/x"),
                         _o(3, "Infirmier de santé publique")], JOUR)
    assert [chaine.poste(o)[0] for o in chaine.choisir(copies, "pres", JOUR, deja)] == ["Infirmier de santé publique"]


def test_le_meme_employeur_ne_redit_pas_le_meme_poste():
    pool = op.choisir([_o(1, "LuxDev recrute 02 Programme Officers (ROF Cotonou)", deadline_iso="2027-01-17"), _o(2, "LuxDev recrute 02 Chargés de Programme (Programme Officers)", deadline_iso="")], JOUR)
    assert len(chaine.choisir(pool, "pres", JOUR)) == 1


def test_ce_qui_ferme_demain_ou_dort_depuis_un_mois_attend_sur_le_site():
    pool = op.choisir([_o(1, "Comptable principal", deadline_iso="2026-12-29"), _o(2, "Juriste d'entreprise", deadline_iso="", date="2026-11-20"), _o(3, "Développeur web", deadline_iso="", date="2026-12-20")], JOUR)
    assert [o["titre"] for o in chaine.choisir(pool, "pres", JOUR)] == ["Développeur web"]


def _retenu(pool, lus, theme="pres", deja=None):
    choix = chaine.retenir(chaine.choisir(pool, theme, JOUR, deja), {o["id"]: lus.get(o["titre"], []) for o in pool}, theme, deja)
    return choix and choix[1]["titre"]


def test_apres_lecture_on_garde_ce_qui_dit_de_quoi_decider():
    pool = op.choisir([_o(n, t, pays=p, deadline_iso="", date="2026-12-27", organisme=f"Structure {n}") for n, (t, p) in enumerate(zip(METIERS[:6], ("bj", "bj", "bj", "bj", "bj", "ml"), strict=True))], JOUR)
    assert _retenu(pool, {"Juriste d'entreprise": _profil("Master en droit des affaires", "Cinq ans d'expérience")}) == "Juriste d'entreprise"
    assert _retenu(pool, {}) is None, "aucune ne dit ce qui est requis : mieux vaut se taire que remplir"
    assert _retenu(pool, {"Agronome de terrain": _profil("Licence en agronomie", "Open to nationals only")}, "ailleurs") is None, "un poste malien réservé aux Maliens ne sert personne ici"


def test_une_fiche_sans_exigence_par_jour_au_plus():
    """Sur la moitié des offres du Bénin, nous n'avons pas le droit de lire l'annonce. L'employeur et la date suffisent une fois, pas sept."""
    pool = _pool("Comptable principal", "Infirmier de santé publique")
    premier = chaine.retenir(chaine.choisir(pool, "pres", JOUR), {}, "pres")[1]
    deja = chaine.noter(None, premier, complete=False)
    assert chaine.retenir(chaine.choisir(pool, "pres", JOUR, deja), {}, "pres", deja) is None


def test_un_employeur_ne_prend_pas_toute_la_journee():
    pool = op.choisir([_o(n, t, organisme=qui, url=f"https://site{n}.unvacancies.org/x") for n, (t, qui) in enumerate((("Comptable principal", "Maison Essai"), ("Développeur web", "Maison Essai"), ("Agronome de terrain", "Atelier Essai")), 1)], JOUR)
    lus = {"Comptable principal": _profil("Licence en comptabilité", "Trois ans d’expérience", "Maîtrise d’Excel"), "Développeur web": _profil("Licence en informatique", "Deux ans d’expérience", "Maîtrise de Python"), "Agronome de terrain": _profil("Licence en agronomie")}
    deja = chaine.noter(None, next(o for o in pool if o["titre"] == "Comptable principal"))
    assert _retenu(pool, lus, deja=deja) == "Agronome de terrain"


def test_on_ne_propose_pas_un_emploi_en_anglais_a_lagos():
    pool = op.choisir([_o(1, "Legal Officer", pays="ng", url="https://www.myjobmag.com/x", organisme="Exemple Group"), _o(2, "Juriste d'entreprise", pays="ci", url="https://www.emploi.ci/x", organisme="Maison Essai")], JOUR)
    assert [o["pays"] for o in chaine.choisir(pool, "ailleurs", JOUR)] == ["ci"]


def test_la_date_de_la_copie_sert_a_loriginal():
    pool = op.choisir([_o(1, "LuxDev recrute 02 Programme Officers (ROF Cotonou)", deadline_iso="2027-01-17", url="https://www.emploisbenin.bj/x"),
                       _o(2, "Programme Officers (ROF Cotonou)", organisme="LuxDev", deadline_iso="", date="2026-12-27", url="https://www.luxdev.lu/x")], JOUR)
    choix = chaine.choisir(pool, "pres", JOUR)
    assert len(choix) == 1 and choix[0]["fin"] == "2027-01-17"


def test_la_date_de_lagos_ne_vaut_pas_pour_cotonou():
    """Sun King ouvre le même poste dans deux pays. La date du Nigeria s'affichait sur l'offre du Bénin."""
    pool = op.choisir([_o(1, "Technology Operations Associate", organisme="Sun King", deadline_iso="", date="2026-12-27", url="https://sunking.pinpointhq.com/1"),
                       _o(2, "Technology Operations Associate", organisme="Sun King", pays="tg", deadline_iso="2027-01-10", url="https://sunking.pinpointhq.com/2")], JOUR)
    assert {o["pays"]: o["fin"] for o in chaine.choisir(pool, "pres", JOUR)}["bj"] == ""


def test_une_bourse_sans_date_reste_sur_le_site():
    """La bourse WAAW 2026-27 avait fermé le 18 décembre ; un site la montrait encore en janvier, sans date."""
    sans, avec = (op.choisir([_o(1, "Exemple Scholarship for African Undergraduates 2026/27", type="bourse", pays="", deadline_iso=fin, date="2026-12-27")], JOUR) for fin in ("", "2027-01-20"))
    assert chaine.retenir(chaine.choisir(sans, "etudes", JOUR), {}, "etudes") is None and chaine.retenir(chaine.choisir(avec, "etudes", JOUR), {}, "etudes")


@pytest.mark.parametrize("theme", chaine.NOMS)
def test_le_message_tient_dans_un_ecran_et_se_suffit(theme):
    pool = op.choisir([_o(n, f"{t} numéro {n} ouvert aux Africains", pays=p, type=ty, sans_diplome=1, organisme=f"Une organisation au nom particulièrement long {n}")
                       for n, (t, p, ty) in enumerate([(t, p, ty) for t in METIERS for p, ty in (("bj", "emploi"), ("ci", "emploi"), ("bj", "stage"), ("", "bourse"))], 1)], JOUR)
    candidates = chaine.choisir(pool, theme, JOUR)
    lus = {o["id"]: _profil(*("Une licence et trois années d’expérience dans un poste de même nature, " + "avec beaucoup de détails " * 12 for _ in range(6))) for o in candidates}
    _, o = chaine.retenir(candidates, lus, theme)
    texte = chaine.message(o, JOUR, lus[o["id"]])
    assert texte.count("/o/") == 1 and len(texte) < 1000 and len(texte.splitlines()) <= 20
    assert "/wa/src_chaine_wa" in texte and f"{op.SITE}/offres\n" in texte and "📍" in texte or theme == "etudes"


# ── L'envoi à l'heure ────────────────────────────────────────────────────────────────────

@pytest.fixture
def m(monkeypatch, tmp_path):
    p = str(tmp_path / "c.sqlite")
    for nom, magasin in (("opp_store", db.OppStore(p)), ("recruiter_offer_store", db.RecruiterOfferStore(p)), ("cache", db.Cache(p))):
        monkeypatch.setattr(main, nom, magasin)
    main._OFFRES_PUBLIQUES.clear()
    monkeypatch.setattr(main, "partis", [], raising=False)
    monkeypatch.setattr(main, "telegram_dit_oui", True, raising=False)

    async def _alerte(t):
        main.partis.append(t)
        return main.telegram_dit_oui

    async def _sans_reseau(o):
        return _profil("Une licence et trois ans d’expérience dans le métier")
    monkeypatch.setattr(main, "_alert_admin", _alerte)
    monkeypatch.setattr(main, "_extrait", _sans_reseau)
    monkeypatch.setattr(reseaux, "KIT_DE_LA_CHAINE", (date(2026, 1, 1),) * 2)
    for n, t in enumerate(METIERS, 1):
        main.opp_store.add_source(_o(n, t, organisme=f"Structure {n}", url=f"https://site{n}.unvacancies.org/x", deadline_iso=(date.today() + timedelta(days=20)).isoformat()))
    yield main
    main._OFFRES_PUBLIQUES.clear()


def _a(heure, minute=0, jour=date(2027, 1, 5)):
    return asyncio.run(main._chaine_a_lheure(datetime(jour.year, jour.month, jour.day, heure, minute)))


def test_le_message_part_a_son_heure_une_seule_fois(m):
    assert not _a(7) and not m.partis, "mardi 7 h, c'est la rubrique"
    assert _a(9, 3) and len(m.partis) == 2 and "À publier maintenant sur la chaîne" in m.partis[0] and m.partis[1].startswith("```")
    assert not _a(9, 8) and len(m.partis) == 2, "l'autre worker et le passage suivant se taisent"


def test_toute_la_journee_des_offres_differentes(m):
    for heure in (9, 11, 13, 16, 18, 20):
        _a(heure)
    liens = re.findall(r"/o/(\w+)", "".join(m.partis))
    assert len(liens) == 6 == len(set(liens)) and all("*Ce qui est requis*" in t for t in m.partis if t.startswith("```"))


def test_telegram_refuse_on_reessaie(m, monkeypatch):
    monkeypatch.setattr(main, "telegram_dit_oui", False)
    assert not _a(9) and m.cache.get("_chaine_deja") is None
    monkeypatch.setattr(main, "telegram_dit_oui", True)
    assert _a(9, 5) and m.partis[-1].count("/o/") == 1


def test_le_dimanche_aussi_et_jamais_les_jours_du_kit(m):
    assert _a(9, jour=date(2027, 1, 3))
    avant = len(m.partis)
    assert not _a(9, jour=next(iter(reseaux.JOURS_DU_KIT))) and len(m.partis) == avant


def test_la_semaine_du_kit_le_bot_se_tait_puis_prend_la_suite(m, monkeypatch):
    """Le kit a écrit les messages du 2 au 8 janvier. Déployer pendant cette semaine-là donnait deux textes différents à chaque heure."""
    monkeypatch.setattr(reseaux, "KIT_DE_LA_CHAINE", (date(2027, 1, 2), date(2027, 1, 8)))
    assert not any(_a(h, jour=j) for h in (9, 11, 20) for j in (date(2027, 1, 2), date(2027, 1, 5), date(2027, 1, 8))) and not m.partis
    assert _a(9, jour=date(2027, 1, 9)) and m.partis[-1].count("/o/") == 1


def test_une_offre_du_kit_ne_repart_pas():
    deja_lue = next(iter(reseaux.OFFRES_DU_KIT))
    offres = op.choisir([{**_o(1, "Comptable principal", organisme="Maison Essai"), "id": deja_lue}, _o(2, "Juriste d'entreprise", organisme="Maison Exemple")], JOUR)
    assert [o["titre"] for o in chaine.choisir(offres, "pres", JOUR)] == ["Juriste d'entreprise"]
    assert len(reseaux.OFFRES_DU_KIT) == 51 and all(len(i) == 12 for i in reseaux.OFFRES_DU_KIT)


def test_rien_au_benin_on_regarde_chez_les_voisins(m, monkeypatch):
    offres = op.choisir([_o(1, "Comptable principal", pays="tg", organisme="Maison Essai", deadline_iso="2027-01-25")], date(2027, 1, 5))

    async def _seules():
        return offres
    monkeypatch.setattr(main, "_offres_publiques", _seules)
    assert _a(9) and "📍 Togo" in m.partis[-1]


def test_la_traduction_passe_par_lia_et_par_le_code(m, monkeypatch):
    async def _ia(system, user, **k):
        return "Diplôme ou licence en informatique\nDe 1 à 3 ans d'expérience pratique"
    monkeypatch.setattr(main, "call_groq", _ia)
    o, lus = _une("Technology Operations Associate"), _profil(*ANGLAIS[:2])
    assert chaine.exigences(o, asyncio.run(main._exigences_en_francais(o, lus)))[:1] == ["Diplôme ou licence en informatique"]

    async def _panne(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(main, "call_groq", _panne)
    assert chaine.exigences(o, asyncio.run(main._exigences_en_francais(o, lus))) == ["Diplôme : Licence (bac+3) ou équivalent", "Expérience : 1 an"]


def test_un_message_ne_repete_pas_la_rubrique_du_matin(m):
    lundi = date(2027, 1, 4)
    for n, t in enumerate(METIERS[:3], 1):
        main.opp_store.add_source(_o(n + 20, f"{t} au marché Dantokpa", organisme=f"Maison {n}", deadline_iso="2027-01-08"))
    main._OFFRES_PUBLIQUES.clear()
    matin = {o["id"] for o in reseaux.montrees_sur_la_chaine(asyncio.run(main._offres_publiques()), lundi)}
    _a(9, jour=lundi)
    assert matin and not matin & set(re.findall(r"/o/(\w+)", m.partis[-1]))


# ── Une date limite un an trop loin ──────────────────────────────────────────────────────

@pytest.mark.parametrize("texte, lues", [
    ("Publié: 2026-12-30 30 Déc. 2027-01-14 Expire: 14 Jan.", ["2026-12-30", "2027-01-14"]), ("December 30 2027-01-14", ["2027-01-14"]),
    ("30 Déc. 2027", ["2027-12-30"]), ("30 Déc. 2027 - 14 h", ["2027-12-30"]), ("December 30, 2027", ["2027-12-30"])])
def test_deux_dates_cote_a_cote_ne_se_melangent_pas(texte, lues):
    """Senjob écrit « 30 Déc. 2027-01-14 » : douze annonces restaient ouvertes jusqu'en décembre 2027."""
    assert [d.isoformat() for d in dates._lit_dates_limite(texte)] == lues


def test_un_lien_accentue_est_une_offre_et_ne_prete_pas_sa_date(monkeypatch):
    page = "".join(f'<a href="https://senjob.com/sn/jobseekers/{lien}_e_{n}.html">{titre}</a> Dakar Publié: 2026-12-30 30 Déc. {fin} Expire: {dit} ' for n, (lien, titre, fin, dit) in enumerate([
        ("huit-cartographes", "Huit (08) Cartographes", "2027-01-04", "04 Jan."), ("contrôleur-qualité-industriel", "Contrôleur qualité industriel", "2027-01-17", "17 Jan."),
        ("chargé-e--de-l’administration-d’une-équipe", "Chargé(e) de l’administration des ventes", "2027-01-29", "29 Jan.")], 165651))

    async def _page(url, delai):
        return types.SimpleNamespace(status_code=200, text=page)
    monkeypatch.setattr(collecte, "_page", _page)
    source = next(x for x in catalogue.SOURCE_CATALOG if "senjob.com" in x["url"])
    lues = asyncio.run(collecte.fetch_html_listing(source["url"], source["motif"]))
    assert [(o["titre"], o["deadline_iso"]) for o in lues] == [("Huit (08) Cartographes", "2027-01-04"), ("Contrôleur qualité industriel", "2027-01-17"),
                                                               ("Chargé(e) de l’administration des ventes", "2027-01-29")]
    assert all(o["url"].isascii() for o in lues)


def test_une_bourse_ouverte_aux_africains_passe_devant_un_prix_mondial():
    """Le premier lot de « bourses » montrait un prix de recherche suisse et un programme d'IA ; les bourses pour étudiants africains attendaient derrière."""
    etudes = [_o(1, "Exemple Research Prize 2027", type="bourse", pays=""), _o(2, "Exemple Leadership Programme 2027 for African Youth", type="bourse", pays=""),
              _o(3, "Exemple University Scholarship for African Students in Belgium 2027", type="bourse", pays="be"), _o(4, "Exemple Scholarship 2027 for South African Students", type="bourse", pays="")]
    choix = chaine.choisir(op.choisir(etudes, JOUR), "etudes", JOUR)
    assert [o["titre"].split(" ")[1] for o in choix[:2]] == ["University", "Leadership"]
    chercheurs = [_o(1, "PhD Position in Exemple Physics 2027", type="bourse", pays=""), _o(2, "Postdoctoral Fellowship 2027 for African Researchers", type="bourse", pays="")]
    assert not chaine.choisir(op.choisir(chercheurs, JOUR), "etudes", JOUR), "un poste de chercheur ne parle pas aux abonnés de la chaîne"


def test_le_1er_du_mois_la_cloche_remplace_une_offre(m, monkeypatch):
    """WhatsApp coupe les notifications d'une chaîne dès qu'on la suit. Sans ce rappel, sept offres par jour arrivent chez des gens que rien ne prévient."""
    partis = []

    async def _alerte(texte, options=None):
        partis.append(texte)
        return True

    async def _offre(theme, ici):
        partis.append("offre")
        return 1
    monkeypatch.setattr(main, "_alert_admin", _alerte)
    monkeypatch.setattr(main, "_envoyer_a_la_chaine", _offre)
    for heure, attendu in ((9, ["offre"]), (11, None), (13, ["offre"])):
        partis.clear()
        assert _a(heure, jour=date(2027, 2, 1))
        assert partis == attendu if attendu else "active la cloche" in partis[1] and len(partis) == 2
    partis.clear()
    assert _a(11, jour=date(2027, 2, 2)) and partis == ["offre"]
    assert "—" not in chaine.CLOCHE and "gratuit" not in chaine.CLOCHE
