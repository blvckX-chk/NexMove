"""Quel mot appelle quelle commande.

Module PUR, comme routage.py : il dit QUI prend une commande, main.py exécute (`_COMMANDES`).

Pourquoi ce module existe. Dans process_text_message, 95 blocs « si le message commence par … »
se suivaient, et le premier qui reconnaissait le début gagnait. Une commande courte avalait donc
les plus longues : « /parcours » répondait à la place de « /parcoursup », « /compresser » à la
place de « /compresserimage ». Chaque fois, il fallait une exception écrite à la main. Ici, une
seule règle : LE MOT LE PLUS LONG GAGNE. L'ordre des lignes ne compte plus.

Ajouter une commande : une ligne ici, une fonction `_cmd_<nom>` dans main.py, une ligne dans
`_COMMANDES`. tests/test_commandes.py vérifie que les trois vont ensemble.

Une espace à la fin d'un mot veut dire « ce mot exactement » : « /id » ne doit pas prendre « /idée ».
"""
from __future__ import annotations

from typing import Optional

COMMANDES: dict[str, tuple[str, ...]] = {
    # ── Se repérer ──
    "start": ("/start",),
    "aide": ("/aide", "/help", "/menu"),
    "tuto": ("/tuto",),
    "guide": ("/guide",),
    "outils": ("/outils", "/boiteaoutils", "/tools"),
    "version": ("/version", "/about"),
    "status": ("/status",),
    # ── S'orienter et étudier ──
    "orientation": ("/orientation", "/orienter", "/orientepro"),
    "test_orientation": ("/testorientation", "/test-orientation", "/quiz"),
    "parcours": ("/parcours",),
    "etape": ("/etape",),
    "ecoles": ("/ecole", "/école"),
    "formations": ("/formation",),
    "programme": ("/programme", "/infoprog"),
    "campus_france": ("/campus",),
    "canada": ("/canada",),
    "procedure": ("/procedure", "/procédure", "/pays"),
    "parcoursup": ("/parcoursup", "/parcours-sup"),
    "monmaster": ("/monmaster", "/mon-master"),
    "ecandidat": ("/ecandidat",),
    "dap": ("/dap",),
    "visa": ("/visa",),
    "recours": ("/recours",),
    "eligibilite": ("/eligibilite", "/éligibilité", "/eligible"),
    "budget": ("/budget", "/cout", "/coût"),
    "logement": ("/logement",),
    # ── Chercher et postuler ──
    "veille": ("/veille",),
    "mobilite": ("/mobilite", "/mobilité"),
    "doute": ("/verifier", "/vérifier", "/arnaque"),
    "lien": ("/lien", "/analyser", "/analyselien", "/audit"),
    "chances": ("/chances", "/monscore"),
    "compatibilite": ("/compatibilite", "/compatibilité", "/match"),
    "postuler": ("/postuler",),
    "comment_postuler": ("/commentpostuler", "/comment-postuler", "/howto"),
    "dossier": ("/dossier",),
    "entretien": ("/entretien",),
    "simulation": ("/simulation", "/simuler", "/entrainement"),
    "candidatures": ("/mescandidatures", "/candidatures", "/suivi", "/pipeline"),
    "candidature": ("/candidature",),
    "note": ("/note",),
    "alerte": ("/alerte",),
    "calendrier": ("/timeline", "/planning", "/feuille"),
    # ── CV et documents ──
    "cv": ("/cv",),
    "creer_cv": ("/creercv", "/creer-cv", "/sanscv", "/nouveaucv"),
    "relire_cv": ("/relirecv", "/ameliorercv"),
    "cv_une_page": ("/cv1page", "/cvcondens"),
    "anonymiser": ("/anonymiser", "/cvanonyme", "/anonyme"),
    "traduire": ("/traduire", "/translate", "/traduction"),
    "compresser": ("/compress", "/alleger"),
    "compresser_image": ("/compresserimage", "/compressimage", "/allegerimage"),
    "fusionner": ("/fusion",),
    "decouper": ("/decouper", "/découper", "/split"),
    "extraire": ("/extraire", "/ocr"),
    "en_pdf": ("/enpdf", "/img2pdf", "/imagepdf"),
    "en_images": ("/enimages", "/pdfimages", "/pdf2img"),
    "terminer": ("/terminer", "/fini", "/generer", "/générer"),
    "annuler": ("/annuler", "/cancel"),
    # ── Mon compte ──
    "profil": ("/profil",),
    "mon_code": ("/moncode",),
    "moi": ("/moi",),
    "identifiant": ("/id ", "/monid", "/whoami"),
    "supprimer": ("/supprime", "/supprimé", "/effacer", "/reset", "/purger"),
    "rappels": ("/rappels", "/notifications"),
    "digest": ("/digest",),
    "stop": ("/stop",),
    "confidentialite": ("/confidentialit", "/vieprivee", "/privacy", "/rgpd"),
    "mes_donnees": ("/mesdonn", "/mes_donn", "/exporter"),
    "credits": ("/credit", "/mescredits"),
    "premium": ("/premium", "/activer", "/code"),
    "abonnement": ("/monabo", "/statut"),
    "tarifs": ("/offres", "/tarifs", "/abonnement"),
    "parrainage": ("/parrain", "/invite"),
    # ── Parler à l'équipe, publier une offre ──
    "avis": ("/avis", "/temoignage", "/témoignage", "/feedback"),
    "contact": ("/contact", "/support", "/rencontrer", "/rdv",
                "/bug", "/probleme", "/problème", "/signaler"),
    "publier": ("/publier", "/recruter", "/recruteur", "/posteroffre", "/diffuseroffre"),
    "testeur": ("/testeur", "/tester"),
    # ── Administration (chaque commande vérifie elle-même le droit) ──
    "admin": ("/admin", "/console"),
    "stats": ("/stats", "/stat ", "/statistiques", "/dashboard", "/panel"),
    "stats_sources": ("/srcstats", "/sources-stats"),
    "rapport": ("/rapport", "/bilan"),
    "rates": ("/misses", "/rates", "/incompris", "/loupes"),
    "qualite": ("/qualite", "/qualité", "/qc"),
    "recoupements": ("/recoupements", "/doublons"),
    "ia": ("/ia", "/llm"),
    "webhook": ("/setwebhook", "/webhook"),
    "mission": ("/mission",),
    "retours": ("/retours", "/retour "),
    "journal_contacts": ("/contacts_log", "/contacts-log", "/messages_log"),
    "repondre": ("/repondre", "/répondre", "/reply"),
    "annonces": ("/annonces", "/offres_recruteurs", "/validations"),
    "voir_annonce": ("/annonce_voir", "/voir_annonce"),
    "valider": ("/valider",),
    "refuser": ("/refuser",),
    "diffuser": ("/diffuser", "/broadcast", "/annonce"),
    "journal_diffusions": ("/diffuser_log", "/diffusions"),
    "voeux": ("/voeux", "/vœux", "/voeu"),
    "ajouter_offre": ("/offre", "/ajouteroffre", "/addoffre"),
    "banniere": ("/banniere", "/bandeau"),
    "chaine": ("/chaine", "/chaîne"),
    "social": ("/social", "/reseaux", "/réseaux", "/story"),
    "temoignages": ("/temoignages", "/témoignages"),
    "codes": ("/codes",),
    "gencodes": ("/gencodes",),
    "gencredits": ("/gencredits",),
}

# Arrêter les messages doit marcher sans connaître les commandes : le mot seul suffit.
SANS_BARRE = {"stop": "stop", "stop relances": "stop", "arreter": "stop", "arrêter": "stop", "unsubscribe": "stop"}

_PAR_LONGUEUR = sorted(((mot, nom) for nom, mots in COMMANDES.items() for mot in mots),
                       key=lambda c: -len(c[0]))


def trouver(low: str) -> Optional[str]:
    """Le nom de la commande demandée par ce message en minuscules, ou None."""
    if not low.startswith("/"):
        return SANS_BARRE.get(low)
    complet = low + " "
    return next((nom for mot, nom in _PAR_LONGUEUR if complet.startswith(mot)), None)
