"""Recoupement entre sources : la même opportunité vue sur plusieurs sites.

Demande du Propriétaire le 13/12/2026, après l'aveu que notre collecte ne **recoupait**
rien : elle collectait. La même offre publiée sur trois sites donnait trois lignes, parce
que le dédoublonnage se faisait par URL.

Le principe retenu, et c'est un choix de fond : une offre vue sur PLUSIEURS sources est à la
fois **une seule ligne** ET un **signal de crédibilité**. On ne jette pas l'information
quand on dédoublonne, on la transforme en « vu sur 4 sources ».

Aucun modèle de langage : la décision est déterministe, testable et gratuite.

MESURÉ sur 285 offres réelles collectées depuis les 23 sources actives :
  seuil 0,60 → 10 groupes, dont plusieurs FAUX
  seuil 0,75 →  4 groupes, TOUS vrais — dont un programme vu sur 4 sites
  seuil 0,80 →  4 groupes (identique : rien entre les deux)
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import annonces
import main


def _o(titre, url, **k):
    return {"titre": titre, "url": url, **k}


# ── Les vrais doublons relevés sur le terrain ───────────────────────────────────────────
# Tous ces titres viennent de la collecte réelle du 13/12/2026 : ce sont les quatre groupes
# que l'algorithme a formés, et qui ont été vérifiés un par un.
VRAIS_DOUBLONS = [
    ("TechLeaders: Critical Emerging Technologies Exchange 2027 (Fully Funded)",
     "The TechLeaders: Critical Emerging Technologies Exchange Program 2027"),
    ("CREATE Regional Journalist Resilience Training 2027",
     "The CREATE Regional Journalist Resilience Training Program 2027"),
    ("United Nations OHCHR Third Youth Human Rights Challenge 2026",
     "Third Youth Human Rights Challenge 2026 by UN OHCHR (Worldwide)"),
    # Même poste, deux formulations : tout ce qui diffère décrit la FORME de l'annonce.
    ("AVIS DE RECRUTEMENT : 02 Chargés de suivi évaluation (H/F) — URGENT",
     "Chargé de suivi évaluation"),
]


def test_les_vrais_doublons_sont_regroupes():
    for a, b in VRAIS_DOUBLONS:
        lot = [_o(a, "https://site-un.org/1"), _o(b, "https://site-deux.com/2")]
        assert len(main.fusionner_doublons(lot)) == 1, (a, b)


def test_le_nombre_de_sources_est_conserve():
    """On ne jette pas l'information : quatre sites qui publient la même chose, c'est une
    ligne ET un argument de crédibilité."""
    lot = [_o("TechLeaders: Critical Emerging Technologies Exchange 2027", f"https://s{i}.org/x")
           for i in range(4)]
    res = main.fusionner_doublons(lot)
    assert len(res) == 1
    assert res[0]["vu_sur"] == 4
    assert len(res[0]["sources"]) == 4


# ── Ce qui ne doit JAMAIS fusionner ─────────────────────────────────────────────────────
# Chacun de ces couples a été fusionné à tort par une version intermédiaire, sur données
# réelles. Ils sont ici pour que ça ne revienne pas.
def test_un_titre_generique_court_ne_fusionne_pas():
    """Écrit d'abord comme un VRAI doublon — à tort. « Comptable » publié par deux sites
    différents, ce sont presque toujours DEUX employeurs, donc deux postes. L'algorithme a
    raison de refuser : c'est le test qui se trompait. Un titre court et générique ne porte
    pas assez d'information pour affirmer qu'il s'agit de la même offre.

    C'est la même famille que « office assistant » vs « Remote Office Assistant », rejeté
    plus bas. La règle : on fusionne sur ce qui DISTINGUE, pas sur ce qui est commun."""
    lot = [_o("Comptable", "https://site-un.org/1"), _o("Comptable", "https://site-deux.com/2")]
    assert len(main.fusionner_doublons(lot)) == 2


FAUX_AMIS = [
    # Rapprochés par « Challenge », « Youth » et « 2026 », trois mots qui reviennent partout.
    ("International Youth Math Challenge 2026",
     "Third Youth Human Rights Challenge 2026 by UN OHCHR"),
    ("Erasmus Mundus IMSOGLO Scholarship 2027 | Fully Funded",
     "TaiwanICDF Scholarship 2027 in Taiwan (Fully Funded)"),
    ("COASTHazar Erasmus Mundus Master's Scholarship 2027-2029",
     "Climate Change Adaptation in WASH Sector"),
    # Deux employeurs différents : deux postes différents.
    ("Town & Country Dist., Inc.: office assistant", "Remote Office Assistant"),
]


def test_les_faux_amis_ne_fusionnent_pas():
    for a, b in FAUX_AMIS:
        lot = [_o(a, "https://site-un.org/1"), _o(b, "https://site-deux.com/2")]
        assert len(main.fusionner_doublons(lot)) == 2, (a, b)


def test_un_emploi_et_une_formation_ne_fusionnent_jamais():
    """Relevé sur données réelles : « Directeur des Ressources Humaines H/F » (offre,
    Libreville) fusionnait avec « GESTION DES RESSOURCES HUMAINES » (formation, Abidjan).
    Un garde-fou gratuit, qui protège aussi aux seuils bas."""
    lot = [_o("Directeur des Ressources Humaines H/F", "https://emploi.org/1", type="emploi"),
           _o("GESTION DES RESSOURCES HUMAINES", "https://ecole.ci/2", type="formation")]
    assert len(main.fusionner_doublons(lot)) == 2


def test_deux_annonces_du_meme_site_ne_fusionnent_pas():
    """Un site qui publie deux annonces proches publie généralement deux postes."""
    lot = [_o("Comptable junior", "https://meme-site.com/1"),
           _o("Comptable junior", "https://meme-site.com/2")]
    assert len(main.fusionner_doublons(lot)) == 2


# ── Le PROFIL décide laquelle on garde ──────────────────────────────────────────────────
def test_on_garde_loffre_la_mieux_notee_pour_cette_personne():
    """Exigence du Propriétaire : le recoupement doit suivre le profil établi. Entre deux
    doublons, on garde celui que le scoring a jugé le plus pertinent pour la personne."""
    # Titre volontairement DISTINCTIF : depuis la règle des deux mots communs minimum,
    # « Comptable » tout seul ne fusionne plus — et c'est voulu.
    lot = [_o("Comptable junior audit interne", "https://a.com/1", score_composite=42, resume="court"),
           _o("Comptable junior audit interne", "https://b.org/2", score_composite=88, resume="x")]
    res = main.fusionner_doublons(lot)
    assert len(res) == 1
    assert res[0]["score_composite"] == 88


def test_a_score_egal_la_source_officielle_passe_devant():
    lot = [_o("Recrutement de deux pharmaciens", "https://agregateur.com/1", score_composite=70),
           _o("Recrutement de deux pharmaciens", "https://www.gouv.bj/opportunite/1/x", score_composite=70)]
    res = main.fusionner_doublons(lot)
    assert "gouv.bj" in res[0]["url"]


# ── La pondération par rareté, qui fait la différence ───────────────────────────────────
def test_les_mots_rares_pesent_plus_que_les_mots_courants():
    """C'est ce qui sépare un vrai doublon d'une ressemblance de surface : « challenge » et
    « 2026 » reviennent partout, « OHCHR » n'apparaît que dans sa propre annonce."""
    lot = [_o(f"Youth Challenge 2026 numero {i}", f"https://s{i}.org/x") for i in range(10)]
    lot.append(_o("OHCHR Youth Challenge 2026", "https://ohchr.org/x"))
    w = annonces._poids_rarete(lot)
    assert w["ohchr"] > w["challenge"], (w.get("ohchr"), w.get("challenge"))
    assert w["ohchr"] > w["2026"]


def test_le_bruit_des_annonces_est_retire_du_titre():
    """« AVIS DE RECRUTEMENT : 02 Comptables (H/F) — URGENT » et « Comptable » sont le même
    poste : tout ce qui diffère décrit la FORME de l'annonce, pas le poste."""
    j = annonces._jetons_titre("AVIS DE RECRUTEMENT : 02 Comptables (H/F) — URGENT")
    for bruit in ("avis", "recrutement", "urgent", "02"):
        assert bruit not in j, (bruit, j)


def test_le_seuil_retenu_est_celui_qui_a_ete_mesure():
    assert main.SEUIL_RECOUPEMENT == 0.75


# ── Robustesse ──────────────────────────────────────────────────────────────────────────
def test_une_liste_vide_ou_sans_titre_ne_casse_rien():
    assert main.fusionner_doublons([]) == []
    lot = [_o("", "https://a.com/1"), _o("Comptable", "https://b.com/2")]
    assert len(main.fusionner_doublons(lot)) == 2


def test_lordre_initial_est_preserve():
    """Le classement par pertinence est fait en amont : le recoupement ne doit pas le
    défaire."""
    lot = [_o("Premier poste unique", "https://a.com/1"),
           _o("Deuxieme poste distinct", "https://b.com/2"),
           _o("Troisieme poste autre", "https://c.com/3")]
    res = main.fusionner_doublons(lot)
    assert [o["titre"] for o in res] == [o["titre"] for o in lot]


# ══════════════════════════════════════════════════════════════════════════════════════════
# TOUS LES DOMAINES, SANS LIMITATION ?
#
# Question du Propriétaire le 13/12/2026. Réponse mesurée : le CŒUR est générique — la
# pondération par rareté se recalibre toute seule sur le lot présenté, quel que soit le
# sujet. Mais la liste de bruit, elle, avait été écrite pour les offres d'EMPLOI.
#
# Mesuré : « Fully Funded DAAD Scholarship 2027 | Apply Now | Deadline soon » gardait sept
# mots de présentation (fully, funded, apply, now, deadline, soon, scholarship) pour un seul
# mot utile (daad). Le bruit n'est pas le même selon le domaine ; il fallait le dire pour
# chacun.
# ══════════════════════════════════════════════════════════════════════════════════════════

CAS_PAR_DOMAINE = [
    ("emploi", "AVIS DE RECRUTEMENT : 02 Soudeurs (H/F) — URGENT", {"soudeur"}),
    ("formation", "FORMATION CERTIFIANTE : Technicien de sécurité incendie 2027",
     {"technicien", "securite", "incendie", "2027"}),
    ("bourse", "Fully Funded DAAD Scholarship 2027 | Apply Now | Deadline soon",
     {"daad", "2027"}),
    ("agricole", "Appel à candidatures : 05 techniciens en aviculture (H/F)",
     {"technicien", "aviculture"}),
    ("artisanat", "Formation gratuite en ligne : couture et modélisme — inscriptions ouvertes",
     {"couture", "modelisme"}),
]


def test_le_bruit_est_retire_dans_tous_les_domaines():
    """Chaque famille a ses mots de présentation. Ce qui reste doit être ce qui DISTINGUE
    l'annonce, et rien d'autre."""
    for domaine, titre, attendu in CAS_PAR_DOMAINE:
        assert annonces._jetons_titre(titre) == attendu, (domaine, annonces._jetons_titre(titre))


def test_deux_bourses_differentes_ne_fusionnent_pas_pour_leur_emballage():
    """Avant l'extension, « Fully Funded … Apply Now » rapprochait deux bourses sans rapport
    par leur seul emballage marketing."""
    lot = [_o("Fully Funded DAAD Scholarship 2027 | Apply Now", "https://a.org/1", type="bourse"),
           _o("Fully Funded Chevening Scholarship 2027 | Apply Now", "https://b.org/2", type="bourse")]
    assert len(main.fusionner_doublons(lot)) == 2


def test_deux_formations_differentes_ne_fusionnent_pas_pour_le_mot_formation():
    lot = [_o("Formation certifiante en couture et modélisme", "https://a.ci/1", type="formation"),
           _o("Formation certifiante en soudure industrielle", "https://b.org/2", type="formation")]
    assert len(main.fusionner_doublons(lot)) == 2


def test_la_ponderation_se_recalibre_sur_le_lot_presente():
    """C'est ce qui rend le cœur de l'algorithme indépendant du domaine : dans un lot de
    bourses, « scholarship » est banal ; dans un lot mixte, il distingue. Aucune liste à
    tenir à jour pour ça."""
    bourses = [_o(f"Machin Scholarship {i} Taiwan Korea", f"https://s{i}.org/x") for i in range(12)]
    w_bourses = annonces._poids_rarete(bourses)
    mixte = bourses[:1] + [_o(f"Soudeur chantier numero {i}", f"https://e{i}.com/x") for i in range(11)]
    w_mixte = annonces._poids_rarete(mixte)
    assert w_mixte.get("taiwan", 0) > w_bourses.get("taiwan", 0)
