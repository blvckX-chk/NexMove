"""Deux protections ajoutées le 14/12/2026 : ne pas faire postuler dans le vide, et ne pas
laisser quelqu'un sans défense devant une annonce douteuse.

Elles viennent du même constat : jusqu'ici le bot ne regardait pas ce qu'il RENVOYAIT.
"""
import os
import pathlib
import sys
from datetime import date

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import dates
import annonces

AUJ = date(2026, 12, 14)


# ══════════════════════════════════════════════════════════════════════════════════════════
# FRAÎCHEUR · le bot peut faire PERDRE du temps, c'est le seul endroit de la liste où il
# nuit au lieu de simplement moins bien servir.
#
# La leçon matchworks : 50 offres impeccablement structurées, toutes expirées depuis trois
# semaines. Je l'avais repéré À LA MAIN en lisant les dates — le code, lui, ne savait pas
# le voir. Mesuré le 14/12/2026 : deux formats très courants passaient à travers.
# ══════════════════════════════════════════════════════════════════════════════════════════

PASSEES = [
    "Date limite : 17 nov. 2026",            # le format EXACT de matchworks : le point tuait
    "Deadline: November 17, 2026",           # 11 de nos 24 sources publient en anglais
    "Application deadline: 17 Nov 2026",
    "Date limite : 17 novembre 2026",
    "Clôture le 30/11/2026",
    "Expire le 2026-12-01",
    "Postulez avant le 5 déc 2026",
    "Closing date: October 1, 2026",
]

OUVERTES = [
    "Date limite : 30 déc. 2026",
    "Date limite : 15 janvier 2027",
    "Candidatures jusqu'au 1er mars 2027",
    "Deadline: January 15, 2027",
    "Closes December 31, 2026",
    "Rolling admissions",
    "Candidatures ouvertes toute l'année",
    "",                                       # pas de date : on ne jette jamais par défaut
]


def test_les_offres_expirees_sont_reconnues():
    rates = [c for c in PASSEES if not dates._deadline_is_past(c, AUJ)]
    assert not rates, rates


def test_aucune_offre_encore_ouverte_nest_ecartee():
    """L'erreur chère est ici : écarter une offre valable la fait disparaître sans bruit,
    et personne ne le saura jamais."""
    jetees = [c for c in OUVERTES if dates._deadline_is_past(c, AUJ)]
    assert not jetees, jetees


def test_le_point_des_abreviations_ne_casse_plus_la_lecture():
    """« 17 nov. 2026 » et « 17 nov 2026 » doivent se lire pareil : seul un point les
    sépare, et c'est lui qui laissait passer les offres périmées de matchworks."""
    assert dates._deadline_is_past("17 nov. 2026", AUJ)
    assert dates._deadline_is_past("17 nov 2026", AUJ)


def test_la_forme_anglaise_met_le_jour_apres_le_mois():
    """« November 17, 2026 » n'était pas lue du tout — la forme française attend le jour
    AVANT le mois."""
    assert dates._deadline_is_past("November 17, 2026", AUJ)
    assert not dates._deadline_is_past("November 17, 2027", AUJ)


# ══════════════════════════════════════════════════════════════════════════════════════════
# ARNAQUE DANS UNE ANNONCE · le détecteur existant lisait les MESSAGES reçus, jamais les
# offres renvoyées. Une annonce ne parle pas à la première personne.
#
# PRINCIPE : on avertit, on ne cache pas. Un concours public a de vrais frais d'inscription.
# ══════════════════════════════════════════════════════════════════════════════════════════

ARNAQUES = [
    ({"titre": "URGENT recrutement agent de saisie",
      "resume": "Aucune expérience exigée. 250 000 FCFA par mois. Frais de dossier 15 000 F."},
     "frais pour candidater"),
    ({"titre": "Emploi garanti au Canada",
      "resume": "Visa garanti 100%, contactez-nous sur WhatsApp +229 00 00 00 00"},
     "emploi garanti"),
    ({"titre": "Opportunité en ligne", "resume": "Gagnez 50 000 FCFA par jour sans diplôme."},
     "promesse de gain sans condition"),
    ({"titre": "Recrutement immédiat sans entretien",
      "resume": "Verser 20 000 F avant le traitement du dossier."},
     "frais pour candidater"),
]

LEGITIMES = [
    {"titre": "Avis de recrutement de deux pharmaciens",
     "resume": "Autorité de régulation du secteur santé. Dossier à déposer.",
     "url": "https://www.gouv.bj/opportunite/1/x"},
    {"titre": "Concours direct de recrutement de 120 élèves préposés des douanes",
     "resume": "Frais de concours payables au Trésor public, quittance exigée."},
    {"titre": "Comptable junior",
     "resume": "Finance Plus Bénin recherche un comptable junior, BAC+3, 3 ans d'expérience."},
    {"titre": "Fully Funded DAAD Scholarship 2027",
     "resume": "Covers tuition and a monthly stipend. Apply online before the deadline."},
    {"titre": "Formation certifiante en sécurité incendie",
     "resume": "Centre agréé, inscription en ligne, 12 semaines."},
]


def test_les_signaux_darnaque_sont_releves():
    for offre, attendu in ARNAQUES:
        sig = annonces.signaux_arnaque_offre(offre)
        assert attendu in sig, (offre["titre"], sig)


def test_les_annonces_legitimes_ne_declenchent_rien():
    """L'erreur chère ici est le faux positif : marquer « à vérifier » une offre d'État
    décrédibilise l'alerte le jour où elle compte vraiment. Le concours des douanes, avec
    ses frais payés au Trésor public et sa quittance, est le cas limite à tenir."""
    fp = [(o["titre"], annonces.signaux_arnaque_offre(o)) for o in LEGITIMES
          if annonces.signaux_arnaque_offre(o)]
    assert not fp, fp


def test_une_source_officielle_nest_jamais_marquee():
    """Un domaine gouvernemental fait taire le détecteur : s'il se met à signaler l'État,
    c'est l'alerte qui perd, pas l'État."""
    assert not annonces.signaux_arnaque_offre(
        {"titre": "Recrutement", "resume": "Frais de dossier à verser",
         "description": "publié sur gouv.bj"})


def test_le_detecteur_ne_sallume_pas_sur_une_offre_ordinaire():
    """Un détecteur qui s'allume sur une offre sur deux apprend à être ignoré. Mesuré sur
    les 285 offres réelles du catalogue : zéro alerte."""
    ordinaires = [
        {"titre": "Chargé de suivi évaluation", "resume": "ONG internationale, Cotonou, BAC+3."},
        {"titre": "Mécanicien automobile H/F", "resume": "Garage à Abidjan, 2 ans d'expérience."},
        {"titre": "Bourse d'études en agronomie", "resume": "Master, frais de scolarité couverts."},
    ]
    for o in ordinaires:
        assert not annonces.signaux_arnaque_offre(o), o["titre"]


def test_une_bourse_qui_paie_les_frais_nest_pas_une_arnaque():
    """Relevé sur une vraie page de la Direction des Bourses du Bénin : « la bourse couvre les frais de participation » sortait des résultats."""
    for dit in ("La bourse couvre les frais de participation au programme.", "Nous ne demandons aucuns frais de dossier.", "Frais de dossier pris en charge par l'organisateur."):
        assert not annonces.signaux_arnaque_offre({"titre": "Programme de bourses", "resume": dit}), dit
    assert annonces.signaux_arnaque_offre({"titre": "Recrutement", "resume": "Aucune expérience exigée. Frais de dossier 15 000 F."})


def test_plusieurs_echeances_une_offre_nest_close_que_si_toutes_sont_passees():
    """Trouvé par la mesure, et c'était MON défaut : les Sony World Photography Awards
    écrivent « Deadlines depends on the categories, 27 November 2026, 5 January 2027,
    12 January 2027 ». En ne lisant que la première date, on jetait une offre dont deux
    échéances sur trois étaient encore ouvertes."""
    t = ("Deadlines depends on the categories, 27 November 2026, 5 January 2027, "
         "12 January 2027.")
    assert dates._lit_dates_limite(t) == [date(2026, 11, 27), date(2027, 1, 5), date(2027, 1, 12)]
    assert not dates._deadline_is_past(t, AUJ)
    # Et pour le compte à rebours, c'est la PROCHAINE encore attrapable qui compte.
    assert dates._deadline_days_left(t, AUJ) == (date(2027, 1, 5) - AUJ).days


def test_toutes_les_echeances_passees_ferme_bien_loffre():
    t = "Deadline: Stage one: June 26, 2026; Stage Two - August 17, 2026"
    assert dates._deadline_is_past(t, AUJ)
    assert dates._deadline_days_left(t, AUJ) is None


def test_la_fin_de_mois_est_celle_du_calendrier_pas_le_28():
    """« 31 décembre » ramené au 28 déclarerait l'offre close trois jours trop tôt."""
    assert dates._lit_dates_limite("Date limite : 31 décembre 2026") == [date(2026, 12, 31)]
    assert dates._lit_dates_limite("Deadline: 30 April 2027") == [date(2027, 4, 30)]
    # Un 30 février n'existe pas : on prend le dernier jour réel, on ne lève pas.
    assert dates._lit_dates_limite("Date limite : 30 février 2027") == [date(2027, 2, 28)]
    # Sans jour, le mois court jusqu'à son dernier jour : on laisse sa chance à l'offre.
    assert dates._lit_dates_limite("Clôture en janvier 2027") == [date(2027, 1, 31)]


def test_un_poste_ouvert_a_tous_nempeche_plus_de_voir_la_date():
    """« ouvert » servait de veto absolu : une offre périmée qui disait « poste ouvert à
    tous » passait pour vivante. Le mot ne compte plus que si AUCUNE date n'a été lue."""
    assert dates._deadline_is_past("Poste ouvert à tous. Date limite : 15 mai 2026", AUJ)
    # Sans date, le doute profite toujours à l'offre.
    assert not dates._deadline_is_past("Poste ouvert à tous.", AUJ)


def test_rolling_a_le_dernier_mot_meme_avec_une_date_dans_le_texte():
    """« rolling admissions » veut dire qu'il n'y a pas d'échéance : aucune date citée
    ailleurs dans la page n'en devient une."""
    t = "Rolling admissions. Programme launched in March 2024."
    assert dates._lit_dates_limite(t) == []
    assert not dates._deadline_is_past(t, AUJ)


def test_les_deux_fonctions_lisent_la_meme_chose():
    """Le garde-fou qui compte : l'analyse des dates était écrite DEUX FOIS, et j'ai corrigé
    deux trous dans une copie seulement. Le bot savait alors qu'une offre était périmée mais
    ne savait plus compter les jours d'une offre ouverte. Un seul lecteur, désormais."""
    src = (RACINE / "api" / "dates.py").read_text(encoding="utf-8")
    corps = src[src.index("def _deadline_is_past("):]
    assert "def _deadline_days_left(" in corps
    assert corps.count("_lit_dates_limite(") == 2, "les deux fonctions passent par le lecteur unique"
    assert "_FR_MONTHS.get(" not in corps, "aucune des deux ne réanalyse les dates elle-même"
