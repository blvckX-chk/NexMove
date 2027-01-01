"""Chaîne d'aiguillage du texte libre, avant les commandes.

Module PUR (aucun réseau, aucun LLM, aucune écriture de session) : il décide QUI prend un
message, main.py exécute. Même découpage que orientation.py.

Pourquoi ce module existe. Dans process_text_message, une vingtaine de blocs « si … alors
return » se suivaient, et c'est leur ORDRE qui décidait. Chaque correctif de comportement
des v4.25 à v4.28 a déplacé un bloc (annonce collée insérée, lien remonté tout en haut,
sortie de la confirmation de profil). Rien ne testait l'ordre lui-même : un bloc ajouté au
mauvais endroit ne cassait aucun test et partait en production. Ici l'ordre est une liste,
lisible d'un coup d'œil, et tests/test_chaine_routage.py en vérifie les invariants.

Le module porte aussi le journal des ratés (en bas) : masquage des coordonnées et
regroupement par famille de mots, pour /misses et /rapport.

Ce que ce module NE couvre PAS encore : la seconde moitié de la chaîne, après les commandes
(réparation, questionnaires par étape, pré-onboarding, suites de liste, _free_text_to_command,
puis le conseiller). Elle reste dans main.py.

Contrat :
  - `Etat` : instantané des drapeaux de session dont dépend l'ordre. Lu, jamais écrit.
  - `sonde(nom)` : fournie par main.py, rend la valeur d'un détecteur (détresse, lien…).
    Elle n'est appelée QUE si la garde d'état de l'étape passe, dans l'ordre de la liste :
    un détecteur coûteux n'est donc jamais évalué pour un message déjà pris plus haut.
  - `aiguiller` rend la première étape qui prend le message, ou None (→ commandes, puis
    reste de la chaîne). Un gestionnaire peut décliner : main.py reprend alors à l'étape
    suivante (`depuis=index + 1`), avec un Etat relu, puisque le gestionnaire a pu le changer.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import langage

ETAPES_GUIDEES = ("CVBUILD", "RECRUIT")
# Étapes d'onboarding qui ont leur propre gestion du « non » : la réparation de conversation
# (« non je voulais… ») n'y intervient pas, elle casserait leur questionnaire.
ETAPES_VALIDATION = ("CV_RECU", "CONFIRMATION", "PREFERENCES", "PREF_TYPE_EMPLOI")
# Le bot vient de montrer ce qu'il a lu du CV et demande si c'est juste. « C'est faux » y
# corrige la lecture : ce n'est pas une plainte sur le produit, et le handler de cette étape
# sait traiter un refus comme une correction de champ. Les autres étapes gardent le
# comportement d'avant la v4.31 : un « ça marche pas » pendant la confirmation de profil reste
# un retour, parce que répéter le récapitulatif était justement l'incident de la v4.26.
ETAPES_LECTURE_CV = ("CV_RECU",)


@dataclass(frozen=True)
class Etat:
    commande: bool                 # le message commence par « / »
    admin: bool
    etape: str
    sim: bool                      # simulation d'entretien en cours
    cvbuild: bool                  # création de CV guidée en cours
    recruit: bool                  # dépôt d'offre guidé en cours
    orient_test: bool
    bug_mode: bool
    precision_retour: bool         # on attend la phrase qui suit un 👎
    affiche: bool                  # une affiche lue attend d'être publiée
    suppression: bool              # on attend OUI / NON pour supprimer les données
    correction_docs: bool
    reconversion: bool
    objectif_clarif: bool
    clarif: bool
    accord_profil: bool            # on vient de demander « je le note dans ton profil ? »
    cv_jury: bool                  # une relecture de CV attend une réponse
    accord_oubli: bool             # on vient de demander « j'oublie ça ? »
    domaine: bool                  # on attend un domaine pour lancer /mobilite
    offre_en_vue: bool             # une offre vient d'être ouverte : « rappelle-moi » parle d'elle
    cible_lien: bool               # un lien analysé a laissé une cible en session
    codes_admin: bool              # l'admin a une liste de codes vérifiée en session
    onboarding_complete: bool
    docpack: bool                  # un pack de documents récent attend une suite
    offres: bool                   # des offres viennent d'être listées
    longueur: int                  # len(t), brut
    longueur_utile: int            # len(t.strip())

    @classmethod
    def depuis_session(cls, session: Mapping[str, Any], t: str, admin: bool) -> "Etat":
        s = session
        t = t or ""
        return cls(
            commande=t.strip().lower().startswith("/"),
            admin=bool(admin),
            etape=str(s.get("etape") or "WELCOME"),
            sim=bool(s.get("sim_mode")),
            # L'étape, pas le numéro de question : à la première (0) le questionnaire passait pour
            # fermé, et après un abandon à la troisième il passait pour ouvert, pour toujours.
            cvbuild=s.get("etape") == "CVBUILD",
            recruit=s.get("etape") == "RECRUIT",
            orient_test=bool(s.get("orient_test")),
            bug_mode=bool(s.get("bug_mode")),
            precision_retour=bool(s.get("attente_precision_retour")),
            affiche=bool(s.get("affiche_en_main")),
            suppression=bool(s.get("awaiting_delete_confirm")),
            correction_docs=bool(s.get("doc_correct_pending")),
            reconversion=bool(s.get("reconv_pending")),
            objectif_clarif=bool(s.get("objectif_clarify_pending")),
            clarif=bool(s.get("clarify_pending")),
            accord_profil=bool(s.get("profil_propose")),
            cv_jury=bool(s.get("cv_jury")),
            accord_oubli=bool(s.get("oubli_propose")),
            domaine=bool(s.get("awaiting_domain")),
            offre_en_vue=bool(s.get("offre_en_vue")),
            cible_lien=bool(s.get("last_link_cible")),
            codes_admin=bool(s.get("last_codes")),
            onboarding_complete=bool(s.get("onboarding_complete")),
            docpack=bool(s.get("_docpack")),
            offres=bool(s.get("last_offers")),
            longueur=len(t),
            longueur_utile=len(t.strip()),
        )

    @property
    def attend_validation(self) -> bool:
        """Étape d'onboarding qui gère elle-même le « non »."""
        return self.etape in ETAPES_VALIDATION

    @property
    def relit_le_cv(self) -> bool:
        """Le bot vient de montrer sa lecture du CV et attend un oui / non / une correction."""
        return self.etape in ETAPES_LECTURE_CV

    @property
    def guide_exclusif(self) -> bool:
        """Les trois parcours où l'on attend autre chose qu'une phrase libre."""
        return self.sim or self.cvbuild or self.recruit


@dataclass(frozen=True)
class Etape:
    nom: str
    garde: Callable[[Etat], bool]
    sonde: Optional[str] = None    # détecteur consulté si la garde passe ; None = garde seule


@dataclass(frozen=True)
class Aiguillage:
    nom: str
    index: int
    valeur: Any = True             # ce qu'a rendu la sonde (URL, liste de codes, …)


def _libre(e: Etat) -> bool:
    return not e.commande


# ── L'ORDRE ─────────────────────────────────────────────────────────────────────────────────────
# Une ligne par étape. Le commentaire dit pourquoi elle est à cette place, pas ce qu'elle fait.
CHAINE: tuple[Etape, ...] = (
    # v4.05 : une personne qui va mal ne doit pas recevoir « réponds 1, 2, 3 ou 4 ». Avant tout
    # questionnaire, et jamais confié au modèle.
    Etape("detresse", _libre, "detresse"),
    # v5.14 : « cette annonce, c'est vrai ? », et l'annonce transmise qui réclame de l'argent. Avant « arnaque » : elle parle d'un récit (« on me
    # demande 25 000 F »), et donnait sa réponse générale à qui collait l'annonce. Pas pendant le dépôt d'une offre : c'est l'administrateur qui relit.
    Etape("doute", lambda e: _libre(e) and not e.recruit, "doute"),
    # L'arnaque à l'avance de frais : le seul moment où se taire coûte cher. Prioritaire sur tous
    # les flux guidés, simulation comprise.
    Etape("arnaque", _libre, "arnaque"),
    # v4.99.18 : « contact : 01 97 … » ou « lien : https://… » corrige l'affiche qu'on vient de lire. Avant l'annonce et le lien, qui la prendraient.
    Etape("affiche", lambda e: e.affiche and e.admin and _libre(e) and not e.guide_exclusif, "affiche"),
    # v4.28 (07-08/12/2026) : un lien collé après « quel pays ? » a été avalé comme réponse et
    # jamais ouvert. Un lien n'est la réponse à aucune question, il passe donc avant TOUS les
    # états en attente. Seuls les trois parcours guidés gardent la main.
    Etape("lien", lambda e: _libre(e) and not e.guide_exclusif, "lien"),
    Etape("simulation", lambda e: e.sim and _libre(e)),
    # Peut décliner : une réponse longue ou un changement de sujet fait sortir du test.
    Etape("test_orientation", lambda e: e.orient_test and _libre(e)),
    # v4.97 : « vouvoyez-moi », « tu peux me tutoyer ». Avant les plaintes et les refus : « arrête de me tutoyer » n'est ni l'un
    # ni l'autre.
    Etape("forme", lambda e: _libre(e) and not e.guide_exclusif and not e.suppression, "forme"),
    # v4.98 : « oui » ou « non » à « acceptes-tu nos actualités ? », seulement si c'est la dernière chose qu'on a écrite. Puis « une copie
    # de mes données », « que faites-vous de mes données ? », « plus de pubs ». Avant la mémoire et /stop, qui les prendraient.
    # « rappelle-moi », juste après une offre. Avant la mémoire et avant l'inscription, qui y liraient autre chose.
    Etape("rappel_offre", lambda e: e.offre_en_vue and _libre(e) and not e.guide_exclusif and not e.suppression, "rappel_offre"),
    # « un travail sans diplôme à Cotonou » : ni la ville ni le diplôme ne passaient, la réponse portait sur tout le pays (30/12/2026).
    Etape("offres_locales", lambda e: _libre(e) and not e.guide_exclusif and not e.orient_test and not e.bug_mode and not e.suppression, "offres_locales"),
    Etape("accord_actualites", lambda e: _libre(e) and not e.guide_exclusif and not e.suppression, "accord_actualites"),
    Etape("vie_privee", lambda e: _libre(e) and not e.guide_exclusif and not e.orient_test and not e.bug_mode and not e.suppression, "vie_privee"),
    # v4.96 : « oui » à « j'oublie ça ? », puis « que sais-tu de moi ? » et « oublie mon nom ». Avant tout ce qui lit un nom, un
    # pays ou une plainte dans la phrase : « oublie mon nom » enregistrait « Oublie » comme nom. Pas pendant la question de
    # /supprimer, où l'on n'attend que oui ou non.
    Etape("accord_oubli", lambda e: e.accord_oubli and _libre(e) and not e.guide_exclusif, "accord_oubli"),
    Etape("memoire", lambda e: _libre(e) and not e.guide_exclusif and not e.orient_test and not e.bug_mode and not e.suppression, "memoire"),
    # v4.98.1 : « ce stage à l'OMPI, c'est vrai ? je suis éligible ? ». Un programme nommé et une question : on lit la page de l'organisme.
    # Avant tout le reste : ces questions partaient au modèle sans source, ou à la recherche de formations.
    Etape("verification", lambda e: _libre(e) and not e.guide_exclusif and not e.orient_test and not e.bug_mode and not e.suppression
          and not e.correction_docs, "verification"),
    # v4.91 : « t'as pas mis mon nom au complet », puis le nom, partaient au conseiller, qui n'écrit rien dans le
    # profil. Avant les retours : c'est une plainte, mais une plainte qu'on sait réparer tout de suite.
    Etape("nom_a_corriger", lambda e: _libre(e) and not e.guide_exclusif and not e.orient_test and not e.bug_mode, "nom_a_corriger"),
    # Après un 👎, la phrase suivante EST le retour, quelle qu'elle soit.
    Etape("precision_retour", lambda e: e.precision_retour and _libre(e) and e.longueur > 3),
    # v4.91.1 : « les offres ne correspondent pas » se répare. Traitée comme une panne, la phrase recevait « envoie une
    # capture », et la recherche restait la même.
    Etape("offres_refusees", lambda e: (_libre(e) and not e.guide_exclusif and not e.orient_test and not e.bug_mode
                                        and e.etape not in ETAPES_GUIDEES and not e.relit_le_cv), "offres_refusees"),
    # « ça marche pas » est une information sur le produit, pas une demande à router. Hors
    # parcours guidés et hors test, pour ne pas intercepter une réponse attendue.
    Etape("retour_spontane",
          lambda e: (_libre(e) and not e.admin and not e.guide_exclusif
                     and not e.orient_test and not e.bug_mode and not e.relit_le_cv),
          "retour_spontane"),
    # Suivi d'une liste de codes déjà vérifiée : filtrée en base, jamais par le modèle.
    Etape("admin_codes",
          lambda e: e.admin and _libre(e) and not e.guide_exclusif and e.codes_admin,
          "admin_codes_suivi"),
    Etape("admin_nl", lambda e: e.admin and _libre(e) and not e.guide_exclusif, "admin_commande"),
    # Faits produit : réponse déterministe, dans n'importe quel état sauf la simulation.
    # La version vaut aussi pour une commande (« /aide quelle version » → /version).
    Etape("version", lambda e: not e.sim, "version"),
    Etape("createur", lambda e: not e.sim and e.etape not in ETAPES_GUIDEES, "createur"),
    # Questions en attente. Elles viennent APRÈS le lien et le retour spontané : voir plus haut.
    Etape("confirmation_suppression", lambda e: e.suppression and _libre(e)),
    Etape("correction_docs", lambda e: e.correction_docs and _libre(e) and e.longueur_utile >= 2),
    Etape("reconversion", lambda e: e.reconversion and _libre(e) and e.longueur_utile >= 2),
    Etape("objectif_clarif", lambda e: e.objectif_clarif and _libre(e) and e.longueur_utile >= 2),
    Etape("clarif", lambda e: e.clarif and _libre(e) and e.longueur_utile >= 2),
    Etape("domaine_attendu",
          lambda e: e.domaine and _libre(e) and e.longueur_utile >= 2 and not e.sim),
    # v4.91.2 : « oui » ou « non » à « je passe tes offres du matin à… ? ». La sonde ne répond que si c'est la dernière
    # chose qu'on a écrite : un « oui » dit plus tard parle d'autre chose.
    # v4.99.7 : la réponse à une question sur le CV, ou « oui » à « je mets ces corrections ? ». Même règle : seulement si c'est la
    # dernière chose qu'on a écrite, et si le message n'est ni une question ni une autre demande.
    Etape("reponse_cv", lambda e: e.cv_jury and _libre(e) and not e.guide_exclusif, "reponse_cv"),
    Etape("accord_profil", lambda e: e.accord_profil and _libre(e) and not e.guide_exclusif, "accord_profil"),
    # v3.62 : jamais d'activation à l'aveugle quand plusieurs codes sont collés ou qu'on pose
    # une question à leur sujet. La liste passe donc avant l'activation directe.
    Etape("codes_premium_liste", lambda e: _libre(e) and not e.sim, "codes_premium_liste"),
    Etape("code_premium", lambda e: _libre(e) and not e.sim, "code_premium"),
    # La sonde rend 'regex' (sûr), 'llm' (le gestionnaire demandera au routeur d'intention, et
    # déclinera si ce n'est pas un recruteur) ou ''. Placée bas pour ne payer cet appel au
    # modèle qu'en dernier recours.
    # « Le poste est pourvu » : avant le recruteur, qui y lirait une annonce de plus. Décline pour qui n'a rien déposé.
    Etape("pourvu", lambda e: _libre(e) and not e.guide_exclusif, "pourvu"),
    Etape("recruteur", lambda e: _libre(e) and not e.guide_exclusif, "recruteur"),
    Etape("suite_lien", lambda e: _libre(e) and not e.sim and not e.recruit and e.cible_lien,
          "suite_lien"),
)

# ── L'ORDRE, APRÈS LES COMMANDES ────────────────────────────────────────────────────────────────
# Le message n'est ni une commande connue ni rien de ce que la première chaîne attrape. Restent
# les questionnaires en cours, le pré-onboarding, les suites de ce qui vient d'être montré, les
# mots-clés, puis le conseiller. Même règle : le commentaire dit pourquoi l'étape est ICI.
CHAINE_APRES: tuple[Etape, ...] = (
    # v3.91 : « non je voulais des conseils, pas créer un CV » doit sortir du questionnaire avant
    # que le questionnaire ne consomme la phrase. Les étapes de validation ont leur propre
    # gestion du « non » (« c'est faux » y corrige la lecture du CV).
    Etape("reparation",
          lambda e: _libre(e) and not e.sim and not e.attend_validation, "reparation"),
    # v3.91 : « des conseils pour améliorer le CV » parlait d'un document déjà analysé, et partait
    # en création de CV. Avant les questionnaires, donc, et avant les mots-clés.
    Etape("suivi_document", lambda e: _libre(e) and not e.sim),
    # Questionnaires par étape (CVBUILD, RECRUIT, CV_RECU, PREFERENCES, CONFIRMATION). Ils
    # déclinent quand l'étape courante ne reconnaît pas le message, et la chaîne continue.
    Etape("questionnaires", lambda e: True),
    # v4.74 : « montre », « d'autres offres », « la 2e m'intéresse », « préviens-moi » continuent ce
    # qu'on vient de faire. Sans verbe ni métier, ces mots partaient tous au conseiller, qui n'a pas
    # le droit de nommer une offre. Avant le pré-onboarding : la suite vaut avec ou sans profil.
    Etape("suite_recherche", lambda e: _libre(e) and not e.sim, "suite_recherche"),
    # v4.91 : « plutôt à Dakar », « non, un stage » changent UN point de la recherche qu'on vient de faire. Avant le
    # pré-onboarding et les mots-clés : « et au Canada ? » y ouvrait une fiche sur l'immigration.
    Etape("reprise_recherche", lambda e: _libre(e) and not e.sim, "reprise_recherche"),
    Etape("pre_onboarding", lambda e: not e.onboarding_complete),
    # Effets de bord seuls (préférences de forme, urgence, humeur, contraintes). Après le
    # pré-onboarding : on ne profile pas quelqu'un dont on n'a pas encore le profil.
    Etape("captures_profil", lambda e: True),
    # « pays: canada » est une correction de profil, pas l'intention /canada : avant tout routage.
    Etape("edition_profil", lambda e: True),
    # « je veux aller en finance » recentre la recherche : avant les mots-clés, qui lanceraient
    # une recherche sur l'ancienne cible.
    Etape("changement_cible", lambda e: _libre(e)),
    # v3.58, mécanisme général « ils ne cliquent pas les boutons » : après /postuler, « la version
    # word » est tapé au lieu d'être cliqué. Vaut tant qu'un pack de documents est en session.
    Etape("suite_docpack", lambda e: e.docpack),
    Etape("suite_lien_action", lambda e: True, "link_followup"),
    # Avis par offre (« 1 oui, 2 non ») avant l'avis global : plus précis, et « 2 non » contient
    # un « non » que l'avis global prendrait pour un rejet de toute la liste.
    Etape("avis_par_offre", lambda e: e.offres, "avis_multi"),
    Etape("avis_offres", lambda e: e.offres, "avis_offres"),
    # v3.96 : « et pour le dessin ? » après une conversation d'orientation reste de l'orientation.
    Etape("suite_orientation", lambda e: True, "orient_followup"),
    Etape("mots_cles", lambda e: True),
    # Arrivé ici, aucun gestionnaire n'a reconnu le message : s'il commence par « / », la commande
    # n'existe pas. C'est vrai par construction, sans liste à tenir à jour.
    Etape("commande_inconnue", lambda e: e.commande),
    # Le conseiller prend tout le reste. Dernière étape, toujours.
    Etape("conseiller", lambda e: True),
)

NOMS = tuple(e.nom for e in CHAINE)
NOMS_APRES = tuple(e.nom for e in CHAINE_APRES)


def aiguiller(etat: Etat, sonde: Callable[[str], Any], depuis: int = 0,
              chaine: tuple = CHAINE) -> Optional[Aiguillage]:
    """Première étape, à partir de `depuis`, dont la garde passe et dont la sonde répond."""
    for i in range(max(0, depuis), len(chaine)):
        et = chaine[i]
        if not et.garde(etat):
            continue
        if et.sonde is None:
            return Aiguillage(et.nom, i)
        v = sonde(et.sonde)
        if v:
            return Aiguillage(et.nom, i, v)
    return None


_RE_OUI = re.compile(r"\W*(?:(?:ou+i+|wi+|ouais|ye[ps]|yeah|sure|please|dakor|ok|okay|yes|d'accord|dac|vas[ -]y|bien\s+sur|volontiers|parfait|exactement|c'est\s+(?:bon|ca)|je\s+veux\s+bien|"
                     r"(?:tu\s+peux\s+)?(?:change[rsz]?|passe[rsz]?|note[rsz]?|fais)(?:[ -](?:le|les|la|ca))?|stp|svp|s'il\s+te\s+plait|merci)\W*)+", re.I)
_RE_NON = re.compile(r"\W*(?:(?:non+|nn|nan|nope|not\s+now|no|thanks|thank\s+you|pas\s+(?:maintenant|encore|besoin|la\s+peine)|laisse(?:\s+(?:tomber|comme\s+ca))?|"
                     r"ne\s+change\s+(?:rien|pas)|change\s+(?:rien|pas)|garde(?:\s+(?:comme\s+ca|l'ancien))?|surtout\s+pas|merci|ca\s+va)\W*)+", re.I)


def oui_ou_non(texte: str) -> str:
    """« oui », « non » ou "" : seulement quand la phrase ne dit RIEN d'autre. « Oui mais au Togo » est une correction."""
    p = _plie(texte or "").replace("’", "'").strip()
    if (texte or "").strip()[:1] in ("👍", "✅") and not re.search(r"\w", texte):
        return "oui"
    if _RE_NON.fullmatch(p) and not re.fullmatch(r"\W*(?:merci|thanks|thank\s+you|ca\s+va)\W*", p):
        return "non"
    return "oui" if _RE_OUI.fullmatch(p) and not re.fullmatch(r"\W*(?:merci|stp|svp|please)\W*", p) else ""


# ── La suite d'une recherche (v4.74) ────────────────────────────────────────────────────────────
_AMORCE = r"^(?:(?:ok|oui|bon|bien|d'accord|alors|et|stp|svp|vas[ -]y|allez|c(?:'est)?\s+bon|non)\s+)*"
_NOM_OFFRE = r"(?:offres?|annonces?|postes?|resultats?|opportunites?|propositions?|liste|suite)"
_FIN_VOIR = r"(?:\s+(?:stp|svp|alors|maintenant|d'abord|la[ -]bas|ici|pour\s+moi|en\s+ce\s+moment|disponibles?|recentes?))*$"
_RE_VOIR = re.compile("|".join((
    _AMORCE + r"(?:montrer?s?|affiche[rsz]?|envoie[sz]?|donne[sz]?|propose[sz]?|fais\s+voir|(?:je\s+veux\s+)?voir|cherche|lance|show|give|send)"
    r"(?:[ -](?:moi|nous|me|les|en|ca|la\s+recherche|ce\s+que\s+tu\s+(?:as|proposes|trouves?)))*(?:\s+(?:toutes?\s+)?(?:les|des|la|mes|d'|quelques|encore\s+des|plus\s+d')?\s*"
    r"(?:nouvelles\s+|autres\s+|bonnes\s+)?" + _NOM_OFFRE + ")?" + _FIN_VOIR,
    _AMORCE + r"(?:les|mes|encore\s+des|plus\s+d'|d'|encore\s+d'|encore\s+)\s*(?:nouvelles\s+|autres\s+)?" + _NOM_OFFRE + _FIN_VOIR,
    _AMORCE + r"(?:(?:do\s+you\s+have\s+)?(?:any|some|show\s+me|the)?\s*(?:other|more|new)\s+(?:jobs?|offers?|ones?|scholarships?|opportunities))$",
    _AMORCE + r"(?:d'autres?|autre\s+chose|rien\s+d'autre|encore|vas[ -]y|la\s+suite|plus\s+recente?s?|show\s+me|more|next)" + _FIN_VOIR,
    _AMORCE + r"(?:il\s+)?(?:y\s+a|tu\s+as|t'as|vous\s+avez)\s+(?:rien\s+d'autre|autre\s+chose|"
    r"(?:des|d'autres|quoi\s+comme|quelles?|les)\s+(?:nouvelles\s+)?" + _NOM_OFFRE + ")" + _FIN_VOIR)))
_RANGS = {"premier": 1, "premiere": 1, "1er": 1, "1ere": 1, "1re": 1, "deuxieme": 2, "second": 2, "seconde": 2, "2e": 2,
          "2eme": 2, "2nde": 2, "troisieme": 3, "3e": 3, "3eme": 3, "quatrieme": 4, "4e": 4, "4eme": 4, "dernier": -1, "derniere": -1,
          "first": 1, "third": 3, "last": -1}
_RANG = r"(premiere?|1ere?|1re|1er|deuxieme|seconde?|2e(?:me)?|2nde|troisieme|3e(?:me)?|quatrieme|4e(?:me)?|derniere?|first|third|last|[1-5])"
_RE_CHOIX = re.compile(
    _AMORCE + r"(?:(?:je|on)\s+(?:prends?|veux|choisis|prefere|vise|opte\s+pour)\s+|"
    r"(?:(?:je\s+)?(?:veux|voudrais|peux)\s+)?(?:postuler?|candidater?)\s+(?:a|pour|au)\s+|(?:parle|dis)[ -]moi\s+(?:plus\s+)?(?:de|sur)\s+)?"
    r"(?:(?:la|le|l'|the|au|number|numero|no|n)\s*)?(?:(?:offre|annonce|poste|bourse|numero)\s+(?:la\s+|le\s+|numero\s+)?)?" + _RANG +
    r"(?:\s+(?:one|job|offre|annonce|poste|bourse|stp|svp|(?:m'|me\s+)(?:interesse|plait|convient|va|tente)|est\s+\w+(?:\s+pour\s+moi)?|c'est\s+bien))*$")
_RE_PIECE = re.compile(r"\b(?:lettre|cv|candidature|dossier)\b.{0,25}\bpour\s+(?:ca|cela|elle|celle|celui|cette|ce|l'offre|l'annonce|"
                       r"(?:la|le)\s+" + _RANG + r")\b|\b(?:je\s+(?:veux|voudrais|peux)\s+)?(?:y\s+postuler|postuler\s+(?:a\s+(?:ca|cette)|la[ -]dessus))\b")
_RE_ALERTES = re.compile(
    r"\b(?:previen[st]?|preven(?:ez|ir)|alertez?|avertis\w*|notifiez?)[ -](?:moi|nous)\b(?!\s+sur\b)|"
    r"\b(?:tiens|tenez)[ -]moi\s+(?:au\s+courant|informee?)\b|\b(?:ecris|informe|contacte)[ -]moi\s+(?:quand|si|des\s+que)\b|"
    r"\b(?:envoie[sz]?|envoyer?|recevoir|donne[sz]?)\b.{0,45}\b(?:chaque|tous\s+les|toutes\s+les)\s+(?:jours?|matins?|soirs?|semaines?)\b")
_RE_REPRENDS = re.compile(_AMORCE + r"(?:tu\s+peux\s+)?(?:reprends?|reprendre|reactive[rsz]?|continue[rsz]?)"
                          r"(?:\s+(?:les|mes|a\s+m'envoyer\s+(?:les|des))\s+(?:rappels|alertes|offres|notifications|messages))?" + _FIN_VOIR)
# « arrête » ne s'entendait que tapé « arrêter » : celui qui voulait la paix recevait « merci de me
# le dire, qu'est-ce que tu attendais ? », et les messages continuaient.
_NOS_ENVOIS = r"(?:messages?|alertes?|rappels?|notifications?|sms)"
_FIN_ARRET = r"(?:\s+(?:stp|svp|s'il\s+(?:te|vous)\s+plait|please|merci|maintenant))*$"
_RE_ARRET = re.compile(_AMORCE + r"(?:(?:tu\s+peux|vous\s+pouvez|peux[ -]tu|il\s+faut)\s+)?(?:arrete[rsz]?|stoppe[rsz]?|stop)(?:\s+(?:ca|tout|maintenant|stp|svp|(?:de\s+)?(?:m'|me\s+)(?:ecrire|envoyer|contacter|deranger)\b.*|"
                       r"(?:les|tes|ces|vos)\s+(?:messages|alertes|rappels|notifications|offres)))*$|" + _AMORCE + r"(?:ne\s+)?(?:m'|me\s+)(?:ecri[st]|ecrivez|envoie[sz]?|envoyez|contacte[sz]?|derange[sz]?)\s+plus\b|"
                       # Sans « ne », « je veux plus d'offres » en demande DAVANTAGE. Il faut « ne », « recevoir » ou « tes ».
                       r"\bje\s+(?:ne\s+veux\s+plus\s+(?:de\s+|d')?|veux\s+plus\s+(?=recevoir|(?:de\s+)?(?:tes|vos)\b)(?:de\s+)?)"
                       r"(?:(?:rien\s+)?recevoir\s+)?(?:(?:de|des|vos|tes|les|ces|d')\s*)?(?:messages|rappels|notifications|alertes|offres|sms)\b|"
                       r"\bje\s+(?:ne\s+)?veux\s+plus\s+(?:en\s+|rien\s+)?recevoir$|"
                       # « désabonnez-moi » et « je veux arrêter les messages » tombaient chez le conseiller, et les
                       # messages continuaient (26/12/2026). Le mot dit NOS envois, ou la phrase s'arrête là : « je veux
                       # me désinscrire de l'université » et « je veux arrêter mes études » parlent d'autre chose.
                       + _AMORCE + r"(?:please\s+)?(?:(?:je\s+(?:veux|voudrais|souhaite|prefere)|comment(?:\s+(?:faire|je\s+fais))?(?:\s+pour)?|"
                       r"(?:tu\s+peux|vous\s+pouvez|peux[ -]tu|pouvez[ -]vous))\s+)?(?:"
                       r"(?:(?:que\s+)?(?:tu|vous)\s+)?(?:arret\w+|stopp\w+|coup(?:er?|ez)|desactive[rz]?)\s+(?:(?:avec|de\s+recevoir)\s+)?(?:les|tes|ces|vos)\s+" + _NOS_ENVOIS + r"|"
                       r"(?:que\s+)?(?:tu|vous)\s+arret\w+\s+de\s+m'(?:ecrire|envoyer)\b.*|"
                       r"(?:me\s+)?(?:desabonn|desinscri)\w+(?:[ -]moi)?(?:\s+(?:de\s+(?:nexmove|tes|vos|ces|la\s+liste)|des)(?:\s+" + _NOS_ENVOIS + r")?)?|"
                       r"ne\s+plus\s+(?:rien\s+)?recevoir(?:\s+(?:de|des|vos|tes|ces|les)\s+" + _NOS_ENVOIS + r")?|"
                       r"plus\s+(?:de|aucune?)\s+" + _NOS_ENVOIS + r"|laisse[sz]?[ -]moi\s+(?:tranquille|en\s+paix)|"
                       r"(?:retire|enleve|supprime|sor)[rstz]*[ -](?:moi|mon\s+numero)\s+de\s+(?:la|ta|votre|vos|cette)\s+(?:liste|listes|diffusion)|"
                       r"(?:stop|quit)\s+(?:messaging|texting|writing|contacting|sending)\b.*|(?:do\s+not|don'?t)\s+(?:message|text|write|contact)\s+me\b.*|"
                       r"opt[ -]?out|unsubscribe(?:\s+me)?|remove\s+me(?:\s+from\s+.*)?)" + _FIN_ARRET)
_RE_ZERO = re.compile(_AMORCE + r"(?:on\s+|je\s+veux\s+)?(?:recommence[rsz]?(?:\s+(?:tout|a\s+zero|depuis\s+le\s+debut))?|"
                      r"(?:reprend\w*|repart\w*|remet\w*\s+tout)\s+(?:a|de)\s+zero|annule[rsz]?\s+tout|oublie[rsz]?\s+tout|tout\s+recommencer|"
                      r"nouvelle\s+recherche|start\s+over)" + _FIN_VOIR)


def suite_recherche(texte: str):
    """Lue telle quelle, puis au propre : « arrete de menvoyé des msg » doit arrêter les messages."""
    return _suite_dite(texte) or _suite_dite(langage.au_propre(texte))


def _suite_dite(texte: str):
    """Un message court qui ne vaut que par ce qui précède : ("voir" | "choix" | "piece" |
    "alertes" | "reprends" | "zero", rang), ou None. Le gestionnaire décline si rien ne précède."""
    p = re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", _plie(str(texte or "").replace("’", "'")))).strip()
    if not p or len(p.split()) > 14:
        return None
    if m := _RE_CHOIX.match(p):
        return "choix", _RANGS.get(m.group(1)) or int(m.group(1))
    if m := _RE_PIECE.search(p):
        dit = next((g for g in m.groups() if g), "")
        return "piece", (_RANGS.get(dit) or int(dit)) if dit else 0
    for genre, motif in (("stop", _RE_ARRET), ("zero", _RE_ZERO), ("reprends", _RE_REPRENDS), ("voir", _RE_VOIR)):
        if motif.match(p):
            return genre, 0
    return ("alertes", 0) if _RE_ALERTES.search(p) else None


# ── « C'est quoi un CDD ? » (v4.91) ─────────────────────────────────────────────────────────────
_TERME = (r"(?:(?:un|une|le|la|les|l'|d'|de|du|a|an|the)\s*)*(?:contrats?\s+(?:de\s+|en\s+|a\s+|d')?)?"
          r"(?:cdd|cdi|stages?|alternances?|apprentissage|bourses?|interim|freelance|fellowships?|internships?|scholarships?|volontariat|embauche|recrutement|emploi)"
          r"(?:\s+(?:academique|professionnel|remunere|d'etudes?|d'excellence|d'essai))?")
_TERMES = _TERME + r"(?:\s+(?:et|ou|and|or)\s+" + _TERME + r")?"
_RE_DEFINITION = re.compile(
    r"(?:et\s+)?(?:(?:(?:c'?\s?est|ca\s+(?:veut\s+dire|signifie)|sa\s+veut\s+dire)\s+quoi|c\s+quoi|qu'est[- ]ce\s+qu(?:e\s+|')(?:c'est\s+qu(?:e\s+|'))?|"
    r"que\s+(?:veut\s+dire|signifie)|(?:la\s+)?definition|(?:(?:quelle|c'est\s+quoi)\s+(?:est\s+)?(?:la\s+)?)?difference\s+entre|what(?:'s|\s+is|\s+does)|explique[sz]?(?:[ -]moi)?)\s*" + _TERMES +
    r"(?:\s+mean)?|" + _TERMES + r"\s+(?:c'?\s?est|ca\s+veut\s+dire)\s+quoi)")


def demande_un_sens(texte: str) -> bool:
    """« C'est quoi un CDD ? » veut une explication. Le mot « CDD » lançait une recherche d'offres."""
    p = re.sub(r"\s+", " ", re.sub(r"[?!.,«»\"]", " ", _plie(str(texte or "").replace("’", "'")))).strip()
    return bool(_RE_DEFINITION.fullmatch(p))


# ── Un nom faux ou incomplet (v4.91) ────────────────────────────────────────────────────────────
_RE_NOM_FAUX = re.compile(
    r"\b(?:mon|le|mes)\s+(?:nom|prenom)s?\b.{0,40}\b(?:complet|complete|incomplet|entier|mal|faux|manque|coupe|erreur|autrement|corrige\w*|change\w*|pas\s+(?:le\s+)?bon|pas\s+(?:juste|correct|bien))\b|"
    r"\b(?:pas\s+(?:bien\s+)?(?:mis|ecrit|note|repris)|manque|oublie|trompe|corrige[rsz]?|change[rsz]?|modifie[rsz]?|complete[rsz]?|ajoute[rsz]?|erreur)\b.{0,20}"
    r"\b(?:mon|mes|tout\s+mon)\s+(?:(?:deuxieme|second|autre|vrai|2e)s?\s+)?(?:nom|prenom)s?\b")
_NOM_AUTRE_SUJET = re.compile(r"\b(?:apparai\w*|montre\w*|publi\w*|cache\w*|anonym\w*|pourquoi|domaine|entreprise|quelqu'un|frere|soeur|fils|fille|ami)\b")
_MOT_DE_NOM = re.compile(r"[^\W\d_]+(?:['.-][^\W\d_]+)*[.]?")
_PAS_UN_NOM = frozenset("""bonjour bonsoir salut merci oui non ok daccord cv emploi stage bourse travail aide stop menu nom prenom je tu il elle on nous
vous c'est est suis veux cherche pas plus pour avec dans mon ma mes le la les un une des et ou mais quoi comment pourquoi rien tout
hello corrige corriger mets ajoute laisse annule annuler plutot attends voila super nul faux bien voici""".split())


def nom_faux(texte: str) -> bool:
    """« T'as pas mis mon nom au complet », « il manque mon prénom » : le nom est à refaire, sans être redonné."""
    p = _plie(str(texte or "").replace("’", "'"))
    return len(p.split()) <= 16 and bool(_RE_NOM_FAUX.search(p)) and not _NOM_AUTRE_SUJET.search(p)


def nom_seul(texte: str, connu: str = "", attendu: bool = False) -> str:
    """Un nom d'au moins deux mots, envoyé tel quel, ou "". Sans qu'on l'ait demandé, il doit compléter le nom connu."""
    brut = re.sub(r"\s+", " ", str(texte or "").replace("’", "'")).strip(" .,!")
    mots = brut.split(" ")
    if not brut or len(brut) > 90 or not 2 <= len(mots) <= 8 \
            or not all(_MOT_DE_NOM.fullmatch(m) for m in mots) or {_plie(m) for m in mots} & _PAS_UN_NOM:
        return ""
    if not attendu:
        avant = {_plie(m) for m in str(connu or "").split()}
        if not avant & {_plie(m) for m in mots} or len(mots) <= len(avant):
            return ""
    # La casse de la personne se garde (« N'Dah », « Jean-Paul ») ; seul un mot tout en minuscules prend sa majuscule.
    return " ".join(m if m != m.lower() else "-".join(b[:1].upper() + b[1:] for b in m.split("-")) for m in mots)


# ── Détecteurs purs qui vivaient au milieu de la chaîne ─────────────────────────────────────────

_MOTS_QUESTION_CODES = ("quel", "lequel", "lesquel", "valide", "reste", "encore bon", "vérifi",
                        "verifi", "check", "statut", "liste", "regarde", "teste", "test ")


def question_sur_codes(t: str) -> bool:
    """« PRM-… il est valide ? » est une question, pas une demande d'activation."""
    low = (t or "").lower()
    return "?" in low or any(w in low for w in _MOTS_QUESTION_CODES)


def codes_premium(codes: list, t: str) -> tuple[list, str]:
    """Partage les codes trouvés : ('liste', codes) à vérifier, ('un', [code]) à activer, ou rien."""
    if len(codes) >= 2 or (codes and question_sur_codes(t)):
        return codes, "liste"
    if len(codes) == 1:
        return codes, "un"
    return [], ""


_SUITE_POSTULER = ("candidater", "postuler", "je veux candidat", "déposer ma candidature",
                   "comment faire pour postuler")
_SUITE_CHANCES = ("mes chances", "mon score", "éligib", "admissib", "suis-je éligible",
                  "ai-je mes chances")


def suite_de_lien(low: str, contient_url: bool) -> str:
    """Après l'analyse d'un lien : « je veux candidater » / « mes chances » portent sur sa cible.
    Rend 'commentpostuler', 'chances' ou ''. Un nouveau lien n'est pas une suite."""
    if contient_url:
        return ""
    low = low or ""
    if any(k in low for k in _SUITE_POSTULER):
        return "commentpostuler"
    if any(k in low for k in _SUITE_CHANCES):
        return "chances"
    return ""


# ── Journal des ratés ─────────────────────────────────────────────────────────────────────────
# Ce que le bot n'a pas su router alimente /misses, /rapport et le jeu d'évaluation. Deux
# besoins, tous deux déterministes : ne jamais garder de coordonnées dans ce journal (il finit
# collé dans un dépôt public), et pouvoir lire 40 ratés d'un coup d'œil, regroupés par sujet.

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Huit chiffres ou plus, séparés au plus par des espaces ou des points : un numéro béninois
# (01 97 12 34 56), international (+229…), ou une pièce d'identité. Un montant comme
# « 500 000 » n'en a que six. Une date à points y passe aussi : la perdre ne coûte rien.
_NUMERO_RE = re.compile(r"\+?\d(?:[ .]?\d){7,}")


def masque(texte: str) -> str:
    """Retire e-mails et numéros avant que le message n'entre dans le journal."""
    t = _EMAIL_RE.sub("[e-mail]", texte or "")
    return _NUMERO_RE.sub("[numéro]", t)


def _plie(s: str) -> str:
    s = (s or "").lower().replace("’", "'")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# Familles de mots, par racine (début de mot, sans accent). Elles ne routent rien : elles
# regroupent les ratés pour qu'on voie d'un coup d'œil quel sujet le routeur rate le plus.
# Liste écrite à la main, donc incomplète par nature : un raté classé « autre » qui revient
# souvent est le signe qu'une racine manque ici, ou qu'une route manque dans le bot.
FAMILLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("emploi", ("travail", "boulot", "job", "taf", "emploi", "poste", "stage", "embauch",
                "recrut", "salaire", "cdi", "cdd", "alternan", "bosser", "metier")),
    # Avant « études » : à égalité (« une bourse pour étudier »), la bourse est le sujet précis.
    ("bourse", ("bourse", "financ", "scholarship")),
    ("études", ("etud", "ecole", "universit", "fac", "master", "licence", "bts", "campus",
                "concours", "formation", "diplom", "bac", "cours")),
    ("départ", ("visa", "voyag", "partir", "etranger", "immigr", "ambassade", "passeport",
                "sortir du pays")),
    ("documents", ("cv", "lettre", "pdf", "document", "dossier", "scan", "photo", "fichier")),
    ("prix", ("prix", "payer", "paie", "gratuit", "combien", "abonne", "premium", "credit",
              "tarif", "argent", "fcfa")),
    ("orientation", ("filiere", "orient", "choisir", "avenir", "reconver", "hesit")),
)


def famille(texte: str) -> str:
    """La famille qui compte le plus de mots du message, ou « autre »."""
    mots = re.findall(r"[a-z0-9']+", _plie(texte))
    plie = " ".join(mots)
    meilleur, score = "autre", 0
    for nom, racines in FAMILLES:
        n = sum(1 for r in racines
                if (" " in r and r in plie) or any(m == r or (len(r) > 2 and m.startswith(r))
                                                     for m in mots))
        if n > score:
            meilleur, score = nom, n
    return meilleur


def par_famille(textes: list) -> list[tuple[str, int]]:
    """Comptes par famille, du plus fréquent au moins fréquent (« autre » toujours en dernier)."""
    compte: dict = {}
    for t in textes:
        f = famille(t)
        compte[f] = compte.get(f, 0) + 1
    return sorted(compte.items(), key=lambda kv: (kv[0] == "autre", -kv[1], kv[0]))


# ── Retour dit en français : anomalie, panne, bug ─────────────────────────────────────────────
# Personne ne tape /bug ni /avis. Tout le monde écrit « ça marche pas », ou, ici, « ça gâte »,
# « le truc là ne passe pas », « ça ne sort rien ». La détection d'avant la v4.31 était une liste
# de tournures exactes : mesurée sur 50 plaintes plausibles, elle en voyait 9.
#
# D'où les familles. Un signalement, c'est presque toujours deux choses ensemble : une CIBLE du
# produit (le lien, le test, le bouton, ton truc, toi) et une PANNE (ne passe pas, bloqué, vide,
# erreur). Les deux listes sont courtes et lisibles ; c'est leur croisement qui couvre les
# formulations qu'on n'a pas prévues. Un verbe de SIGNALEMENT (« je signale », « il faut
# corriger ») suffit à lui seul.
#
# LES DEUX ERREURS NE COÛTENT PAS PAREIL. Prendre une vraie demande pour une plainte répond
# « merci de me le dire » : la demande est perdue et la personne doit la retaper. Rater une
# plainte laisse seulement l'orchestrateur répondre, et le retour n'est pas enregistré. On
# penche donc vers le silence : un mot de demande (« cherche », « trouve », « comment ça
# marche ») annule tout, et une panne seule ne suffit que dans une phrase courte.

_CIBLES = (
    r"[cç]a|cela|ça|ce\s+truc|le\s+truc|ton\s+truc|ce\s+machin|le\s+machin|le\s+bot|nexmove|"
    r"tu|t'|toi|le\s+lien|ton\s+lien|le\s+site|la\s+page|le\s+bouton|le\s+menu|la\s+commande|"
    r"le\s+test|la\s+recherche|le\s+r[ée]sultat|les\s+r[ée]sultats|les\s+offres|le\s+fichier|"
    r"mon\s+fichier|le\s+pdf|mon\s+pdf|mon\s+cv|la\s+photo|le\s+vocal|l'?audio|le\s+message|"
    r"l'?application|l'?appli|le\s+robot|il|le\s+document|mon\s+document|le\s+quota|"
    r"ce\s+que\s+j'?ai\s+test[ée]|ton\s+explication|ta\s+r[ée]ponse|tes\s+r[ée]ponses|"
    r"le\s+conseil|tes\s+conseils|ton\s+lien|tes\s+liens|ce\s+test|ton\s+test"
)

# Panne : l'état cassé. Les variantes avec « pas » sont écrites telles quelles, parce que la
# négation française s'insère au milieu du verbe (« ne passe pas », « ne s'ouvre pas »).
_PANNES = (
    r"(ne\s+|n'\s*)?((s'?)?(ouvre|affiche|lance)|marche|fonctionne|passe|r[ée]ponds?|d[ée]marre|"
    r"charge|sort|donne|vient|arrive|va|lit|lis|voit|prend|accepte|re[çc]oit|trouve|"
    r"r[ée]agit|bouge|sert|servent|re[çc]ois)\s+(rien|pas|plus\s+rien)|"
    r"n'?(est|a)\s+pas\s+(pass[ée]|march[ée]|fonctionn[ée]|ouvert|arriv[ée]|envoy[ée]|re[çc]u|lu|"
    r"charg[ée]|affich[ée]|enregistr[ée])|"
    r"(marche|fonctionne|passe|r[ée]pond|s'?ouvre|s'?affiche|d[ée]marre|avance)\s+plus|"
    r"rame|lague|g[âa]te|gat[ée]|bloqu[ée]\w*|coinc[ée]\w*|fig[ée]\w*|coup[ée]\w*|arr[êe]t[ée]\w*|"
    r"(est|c'?est)\s+mort|inaccessible|indisponible|vide|"
    r"illisible|flou|trop\s+lent|très\s+lent|lent\b|page\s+blanche|"
    r"(n'?ai\s+pas|j'?ai\s+pas|j'?)\s*compris|comprends\s+pas"
)

# Panne qui se passe de cible : ces mots ne servent à rien d'autre qu'à dire que ça casse, ou
# qu'on attend une réponse qui ne vient pas. « Toujours rien » est un signalement complet.
_PANNE_FORTE = (
    r"bug\w*|beug\w*|plant[ée]?\b|plante|erreur|[ée]chec|introuvable|"
    r"tourne\s+en\s+rond|en\s+boucle|charge\s+(et\s+)?(puis\s+)?rien|"
    r"rien\s+ne\s+(vient|s'?affiche|se\s+passe|arrive|sort|change)|"
    r"rien\s+(n'?est|ne\s+s'?est)\s+(pass[ée]|affich[ée])|et\s+(toujours\s+)?rien\b|"
    r"toujours\s+rien|rien\s+du\s+tout|(aucun|aucune|pas\s+de)\s+(r[ée]ponse|r[ée]action|"
    r"r[ée]sultat|retour|suite)|impossible\s+d[e']|(n'?arrive|arrive)\s+pas\s+[àa]\s+\w+"
)

# Mauvaise réponse : rien n'est en panne, la réponse est à côté. C'est l'anomalie la plus
# fréquente d'un conseiller IA, et la plus utile à enregistrer.
_A_COTE = (
    r"hors\s+sujet|rien\s+[àa]\s+voir|(ne\s+)?correspond\w*\s+(pas|plus)|"
    r"pourquoi\s+(tu|est[- ]ce\s+que\s+tu)\s+(me\s+|m'\s*)?(dis|donnes|r[ée]ponds|envoies|proposes)\s+[cç]a|"
    r"alors\s+que\s+(non|si|c'?est\s+(pas|faux)|j'?ai)|"
    r"pas\s+ce\s+que\s+j\S*\s+(ai\s+)?(demand\w+|dit|voulu|cherch\w+)|c'?est\s+pas\s+[cç]a|"
    r"(tu\s+)?t'?es\s+tromp[ée]|tu\s+te\s+trompes|(tu\s+as|t'?as)\s+invent[ée]|"
    r"n'?existe\s+pas|existe\s+pas|faux|fausse|"
    r"(la\s+)?m[êe]me\s+(chose|question|r[ée]ponse)\s+(deux\s+fois|[àa]\s+chaque\s+fois|encore)|"
    r"tu\s+(me\s+|m'?)?(r[ée]p[èe]tes|redemandes|reposes|redis)|"
    r"(tu|vous)\s+(ne\s+|n')?(comprend\w*|capte\w*|m'?[ée]coute\w*)\s+(pas|rien|jamais)|rien\s+compris|"
    r"(tu|vous|il|bot)\s+(me\s+)?r[ée]pond\w*\s+([àa]\s+c[ôo]t[ée]|mal\b)|"
    r"je\s+(ne\s+)?comprends\s+pas\s+(ta|ton|ce\s+que\s+tu|pourquoi\s+tu|la\s+r[ée]ponse)|"
    r"(?:je\s+)?(?:ne\s+)?comprends?\s+rien\s+[àa]\s+(?:ton|ta|tes|votre|vos|ce|cette)\b|"
    r"pas\s+clair|bizarre|incoh[ée]rent|n'?importe\s+quoi|[àa]\s+c[ôo]t[ée]\s+de\s+la\s+plaque|"
    r"il\s+manque|tu\s+as\s+oubli[ée]|t'?as\s+oubli[ée]|tu\s+oublies|"
    r"(deux|trois|quatre|plusieurs|\d+)\s+fois\s+que\s+(je|j')|je\s+t'?ai\s+"
    r"(d[ée]j[àa]\s+)?(dit|pos[ée]|demand[ée]|[ée]crit)\s+\w*\s*(deux|trois|plusieurs|\d+)\s+fois|"
    r"est\s+(termin[ée]|fini|clos|expir[ée]|p[ée]rim[ée])|date\s+(est\s+)?pass[ée]e|"
    # Ce que le bot a PRODUIT est incomplet. Trouvé par le rapport terrain du 20/12/2026 :
    # quelqu'un a écrit « t'as pas mis mon nom au complet » après avoir reçu son CV, et le
    # rapport a affiché « Ce qui n'a pas marché : aucun ». La famille connaissait « oublier »
    # et « il manque », pas « pas mis », « pas complet », « tronqué », « à moitié ».
    # Le sujet doit être le bot : « je n'ai pas mis mon CV » est une phrase sur soi.
    r"(tu\s+n'?as|t'?as|tu\s+as|vous\s+n'?avez)\s+pas\s+(mis|[ée]crit|not[ée]|repris|gard[ée]|"
    r"affich[ée]|indiqu[ée]|retenu|conserv[ée])|"
    r"(nom|pr[ée]nom|titre|texte|phrase|liste|r[ée]ponse|message|lettre|cv|adresse|num[ée]ro)\w*\s+"
    # Accords et féminins : « la liste n'est pas complète » doit tomber comme « le texte n'est
    # pas complet ». Un motif qui ne connaît qu'un seul genre ne couvre qu'une moitié de famille.
    r"(n'?est\s+pas\s+(complet|compl[èe]te|entier|enti[èe]re)|"
    r"pas\s+(complet|compl[èe]te|entier|enti[èe]re)|incomplet\w*|tronqu[ée]\w*|coup[ée]\w*)|"
    r"(pas|non)\s+(au\s+complet|en\s+entier|compl[èe]?tement)|au\s+complet|"
    r"incomplet\w*|tronqu[ée]\w*|[àa]\s+moiti[ée]|la\s+moiti[ée]\s+(de|du|des)|"
    r"(il\s+)?(en\s+)?manque\s+(une|un|des|la|le|les|mon|ma|mes)"
)

# Reproche : ni une panne, ni une réponse fausse, une déception. Dix-sept messages de ce genre sur vingt-cinq ne
# laissaient aucune trace et recevaient, sans IA, « Je suis là pour t'aider » (26/12/2026).
_REPROCHE = (
    r"(bot|robot|nexmove|service|appli\w*|syst[èe]me)\s+(n'?est|est|c'?est)\s+(pas\s+(bon|top|terrible|utile)|(vraiment\s+|trop\s+)?(nul(?:le)?|inutile|mauvais\w*|naze|b[êe]te|d[ée]cevant\w*))|"
    r"(tu|vous)\s+(es|[êe]tes)\s+(vraiment\s+|trop\s+)?(nuls?|inutiles?|naze|b[êe]te|des?\s+\w*arnaqu\w+)|t'?es\s+(?:vraiment\s+|trop\s+)?(nul|inutile|naze|b[êe]te)|"
    r"(tu|[çc]a|vous)\s+(ne\s+)?(m'?aides?|m'?aidez|sers|sert|servez)\s+([àa]\s+rien|pas|en\s+rien)|"
    r"c'?est\s+nul\s+(?:ton|ta|tes|votre|vos|ce|cette)\b|\b(?:sers?|sert)\s+[àa]\s+rien\b(?=\s*[.!…]*$)|"
    r"(?:me\s+|m')?fai(?:s|t|tes)\s+perdre\s+mon\s+temps|(?:tu\s+te|vous\s+vous)\s+(?:fou\w*|moqu\w*|fich\w*)\s+(?:de\s+(?:moi|ma\s+gueule|nous)|des\s+gens|du\s+monde)|"
    r"(?:tu|vous)\s+(?:m'?\s*|me\s+)(?:[ée]nerv\w*|saoul\w*|fatigu\w*|agac\w*)|(?:tu|vous)\s+(?:es|[êe]tes)\s+(?:un\w?\s+|des?\s+)?(?:voleu\w+|menteu\w+|escroc\w*|idiot\w*|imb[ée]cile\w*|con(?:ne|s)?)\b|(?:tu|vous)\s+(?:m'?\s*(?:as|avez)\s+|me\s+)(?:menti|mens|mentez|tromp\w*|racont\w*\s+n'?importe)\w*|"
    r"(?:ton|votre)\s+(?:service|bot|appli\w*|truc|machin)\s+(?:c'?\s*)?est\s+(?:du\s+vent|bidon|nase|naze|de\s+la\s+merde|nul(?:le)?|une\s+blague)|"
    r"(?:idiot|imb[ée]cile|con|connard|abruti)\s+(?:de\s+)?(?:robot|bot|machine)|arr[êe]te\w*\s+(?:avec\s+)?(?:tes|vos|de\s+(?:me\s+)?(?:dire|raconter)\s+(?:des|tes|vos))\s+(?:b[êe]tises|conneries|salades|mensonges)|"
    r"(?:vos|tes)\s+(?:r[ée]ponses|conseils|offres)\s+sont\s+(?:nul\w*|ridicules?|b[êe]tes|bidons?)|c'?est\s+(?:honteux|une\s+honte|ridicule|lamentable)\b.{0,20}\b(?:ton|ta|tes|votre|vos|ce\s+bot|nexmove)\b|"
    r"bande\s+d(?:e\s+|')\w+|va\s+te\s+faire|allez\s+vous\s+faire|[çc]a\s+m'\s*[ée]nerve\s+(?:ton|ta|tes|votre|vos|ce)\b|"
    r"(?:laisse|laissez|fiche|foutez?)[- ]moi\s+(?:tranquille|la\s+paix)|"
    r"(je\s+)?perds?\s+mon\s+temps|c'?est\s+(une\s+)?perte\s+de\s+temps|merci\s+pour\s+rien"
)
# Ceux-là disent aussi bien un examen raté qu'un bot raté : on ne les prend que seuls.
_REPROCHE_SEUL = re.compile(
    r"\s*(?:(?:je\s+suis|chui)\s+(?:tr[èe]s\s+|vraiment\s+|trop\s+|un\s+peu\s+)?d[ée][çc]ue?|j'?en\s+ai\s+marre(?:\s+de\s+(?:toi|[çc]a|ce\s+bot))?|"
    r"(?:esp[èe]ce\s+d'\s*)?(?:idiot|imb[ée]cile|connard|abruti|con|cr[ée]tin)e?|"
    r"c'?est\s+(?:vraiment\s+|trop\s+)?(?:nul|inutile|d[ée]cevant))\s*[.!…]*\s*", re.I)

# Le découragement n'est pas un reproche, et il n'a pas qu'une cause : « j'ai raté mon bac » recevait la même phrase que deux ans
# de recherche sans réponse. La détresse, elle, est lue avant (orientation.py). L'ordre compte : la cause précise d'abord.
_CORPS = r"(?:personne|aucune?\s+(?:entreprise|recruteur|employeur|\w+)|on|ils|les\s+(?:entreprises|recruteurs|employeurs))"
_DECOURAGEMENTS = tuple((genre, re.compile(motif, re.I)) for genre, motif in (
    ("examen", r"\brecal[ée]e?\s+(?:au|[àa]|en|du)\b|\bj'?\s*ai\s+(?:encore\s+)?(?:rat[ée]|[ée]chou[ée]|loup[ée]|pas\s+(?:eu|r[ée]ussi|obtenu|valid[ée]))\s+(?:[àa]\s+|au\s+)?(?:(?:mon|mes|le|l'|la|ma|au)\s*)?(?:bac|bepc|cap|bts|licence|master|concours|examens?|ann[ée]e|semestre|test)\b(?!\s+(?:de|pour)\s+(?:commencer|d[ée]but))"),
    ("etudes", r"\b(?:laisser\s+tomber|abandonner|arr[êe]ter|l[âa]cher)\s+(?:mes\s+[ée]tudes|l'\s*[ée]cole|la\s+fac|mes\s+cours|ma\s+formation|le\s+lyc[ée]e|l'\s*universit[ée])\b"),
    ("refus", r"\b(?:pris|choisi|retenu|pr[ée]f[ée]r[ée])\s+quelqu'?\s*un\s+d'\s*autre\b|\b(?:j'?\s*ai|je\s+(?:n'\s*)?ai)\s+(?:(?:encore|toujours|pas)\s+)*[ée]t[ée]\s+(?:refus|recal|rejet|[ée]cart)\w*|\b(?:n'?\s*ai|j'?\s*ai)\s+pas\s+[ée]t[ée]\s+(?:retenu|pris|s[ée]lectionn|accept|choisi)\w*|"
              r"\bpas\s+[ée]t[ée]\s+(?:retenu|s[ée]lectionn)\w*|\brefus[ée]e?s?\s+(?:\w+\s+){0,2}(?:bourse|stage|poste|emploi|boulot|job|candidature)\b|"
              r"\b(?:bourse|stage|candidatures?|poste|demande)\s+(?:a|est|ont|sont)\s+(?:encore\s+|toujours\s+)?(?:[ée]t[ée]\s+)?(?:encore\s+)?(?:refus|rejet)\w*|\bm'\s*a\s+[ée]t[ée]\s+refus\w*|\bencore\s+un\s+(?:non|refus)\b|\bpersonne\s+(?:ne\s+)?veut\s+de\s+moi\b"),
    ("silence", rf"\b(?:z[ée]ro|0|aucun)\s+(?:retour|r[ée]ponse|entretien|appel)s?\b|\b{_CORPS}\s+(?:ne\s+)?(?:me|m'|nous)\s*(?:r[ée]pond\w*|rappel\w*|recontact\w*|prend\w*|recrut\w*|embauch\w*)\b|"
                r"\b(?:postul|candidat|envoy)\w*.{0,30}\b(?:partout|\d+|plein|beaucoup|plusieurs|tant)\b.{0,40}\b(?:rien|aucune?\s+r[ée]ponse|pas\s+de\s+r[ée]ponse|sans\s+r[ée]ponse)\b"),
    ("silence", r"\b(?:\w+\s+)?(?:entretiens?|candidatures?|cv|dossiers?|tests)\b.{0,30}\btoujours\s+rien\b|\bdemandent?\s+(?:tous\s+)?(?:de\s+l'\s*)?exp[ée]rience\b.{0,60}\b(?:fatigu|d[ée]courag|injuste|marre)\w*|"
                r"\bexp[ée]rience\b.{0,30}\b(?:fatig|d[ée]courag|injuste|marre)\w*"),
    ("depart", r"\b(?:j'?\s*ai\s+)?abandonn[ée]\s+(?:l'\s*id[ée]e|le\s+projet|mon\s+projet|mon\s+r[êe]ve)\b"),
    ("doute", r"\bje\s+suis\s+un(?:e)?\s+(?:[ée]chec|rat[ée]e?|moins\s+que\s+rien|bon\w*\s+[àa]\s+rien)\b|\bj'?\s*ai\s+(?:trop\s+)?honte\b|\b(?:dors|mange)\s+plus\b|\bje\s+(?:me\s+sens|suis)\s+(?:trop\s+|vraiment\s+|si\s+)?(?:nul(?:le)?|inutile|incapable|bonn?e?\s+[àa]\s+rien)\b(?!\s+en)|\b(?:n'\s*)?y\s+arriv\w+\s+(?:jamais|pas)\b|"
              r"\b(?:tous|toutes)\s+(?:mes|les)\s+(?:\w+\s+){1,2}.{0,40}\bsauf\s+moi\b|\b(?:pas|jamais)\s+(?:[ée]t[ée]\s+)?(?:fait|assez\s+(?:bon\w*|intelligente?|fort\w*)|capable)\s+(?:pour|de)\s+(?:r[ée]ussir|[çc]a|y\s+arriver|trouver|les\s+[ée]tudes)\b"),
    ("fatigue", r"\bd[ée]courag[ée]e?\b|\bd[ée]moralis[ée]e?\b|\bperds?\s+(?:l'\s*|la\s+|toute\s+|tout\s+)?(?:espoir|courage|motivation|confiance)\b|\bplus\s+(?:la\s+force|(?:de\s+)?(?:courage|motivation|(?:la\s+)?motivation))\b|\b(?:plus|pas)\s+d'\s*espoir\b|"
                r"\b(?:marre|assez|fatigu[ée]e?|las|lasse|[ée]puis[ée]e?)\s+de\s+(?:chercher|postuler|candidater|attendre|envoyer)\b|"
                r"\b(?:[àa]\s+quoi\s+bon|sert?\s+[àa]\s+rien\s+de)\s+(?:de\s+)?(?:chercher|postuler|candidater|essayer|envoyer|continuer)\b|"
                r"\bfait\s+(?:des|\d+|une?|deux|trois|quatre|cinq|six|plusieurs|longtemps)\s*(?:mois|ans?|ann[ée]es?|semaines?)?\s*(?:que\s+)?je\s+(?:cherche|suis\s+(?:au|en)\s+ch[ôo]mage)\b|"
                r"\btout\s+essay[ée]\b.{0,30}\brien\b"),
))
# « J'ai raté mon bac, quelles formations restent ? » : la question est la réponse à donner.
_QUESTION = re.compile(r"\?|\b(?:comment|quels?|quelles?|que\s+(?:faire|puis)|aide[- ]?(?:moi|r)|aidez|trouve[- ]?moi|je\s+(?:veux|voudrais|souhaite))\b", re.I)


def decourage(texte: str) -> str:
    """La cause du découragement, ou « ». Une question posée avec lui passe devant, et ce qui vise le bot est un reproche."""
    t = texte or ""
    if len(t) > 300 or _RE_CIBLE_BOT.search(t) or re.search(r"\bvous\b", t, re.I):
        return ""
    genre = next((g for x in dict.fromkeys((t, langage.au_propre(t))) for g, motif in _DECOURAGEMENTS if motif.search(x)), "")
    # « Je veux arrêter la fac » n'est pas une demande de service, sauf si la phrase dit pour quoi faire.
    if genre == "etudes" and "?" not in t:
        return "" if re.search(r"\b(?:pour|cherch\w+|trouv\w+|comment|quoi)\b", t, re.I) else genre
    return "" if _QUESTION.search(t) else genre


# Les familles ci-dessus ne connaissent que leurs mots : sur vingt phrases neuves, elles en ont lu deux au premier passage. Ce filet,
# plus large, ne décide de rien : il dit au conseiller de répondre d'abord à la personne, et adoucit la réponse de secours.
_LOURD = re.compile(
    r"\b(?:marre|d[ée]go[ûu]t\w*|fatigu\w*|[ée]puis\w*|seule?|honte|pleur\w*|triste|perdue?|peur|injust\w*|col[èe]re|[ée]nerv\w*|haine|galèr\w*|gal[èe]r\w*|souffr\w*|"
    r"[ée]chec|[ée]chou\w*|rat[ée]e?|refus[ée]\w*|rejet[ée]\w*|abandonn\w*|impossible|menti\w*|menteu\w*|vol[ée]\w*|voleu\w*|arnaqu\w*|escro\w*|"
    r"d[ée]sesp\w*|d[ée]courag\w*|d[ée]prim\w*|motivation|(?:rien|plus)\s+(?:ne\s+)?(?:marche|envie)|sert\s+[àa]\s+rien|(?:toujours|encore)\s+(?:rien|pas)|"
    # Lues le 31/12/2026 sans être reconnues : « ma mère est décédée » recevait « dis-moi ce que tu cherches (offres, école…) » quand l'IA se taisait.
    r"craqu(?:e|er|[ée]e?)(?!\s+pour)|peux\s+plus|(?:suis|[àa]\s+[êe]tre)\s+[àa]\s+bout|(?:au\s+)?bout\s+du\s+rouleau|plus\s+(?:la\s+|de\s+)?(?:force|go[ûu]t)|tout\s+(?:l[âa]cher|plaquer)|"
    r"me\s+sens\s+(?:\w+\s+)?(?:nul(?:le)?|mal|vide|inutile|bloqu[ée]e?|d[ée]pass[ée]e?)|dors\s+(?:plus|pas|mal)|d[ée]c[ée]d\w*|deuil|enterr\w*|obs[èe]ques|(?:est|sont)\s+mort(?:e?s?)(?!\s+de\s+rire)|"
    r"ronge|[ée]touffe|s'[ée]croul\w*|s'effondr\w*|stress\w*|angoiss\w*|anxi\w*|baiss\w*\s+les\s+bras|vir[ée]e?|renvoy[ée]e?|licenci[ée]e?(?!\s+(?:en|[èe]s)\b)|"
    r"(?:p[èe]re|m[èe]re|mari|femme|fils|fille|enfant|fr[èe]re|s(?:œ|oe)ur|maman|papa|b[ée]b[ée])\s.{0,20}(?:malade|h[ôo]pital|hospitalis\w+))\b", re.I)


def pese(texte: str) -> bool:
    """La phrase porte peut-être une peine, une colère ou une perte. Large exprès."""
    if re.search(r"\?|\bquel(?:le)?s?\b|\bcomment\b", texte or ""):
        return False                          # une question attend sa réponse
    return any(_LOURD.search(x) for x in (texte or "", langage.au_propre(texte or "")))


# Signalement explicite : suffit seul, sans cible.
_SIGNALEMENT = (
    r"(je\s+)?(signale|signaler|remonte|remonter)\s+(un|le|ce|des)?\s*(bug|probl[èe]me|souci|"
    r"anomalie|erreur|d[ée]faut|dysfonctionnement)|"
    r"(il\s+)?(y\s+)?a\s+un\s+(bug|probl[èe]me|souci|erreur)|"
    r"y'?a\s+un\s+(bug|probl[èe]me|souci|erreur)|"
    r"probl[èe]me\s+(avec|sur|quand|de)|souci\s+(avec|sur|quand|de)|"
    r"(il\s+)?faut\s+corriger|[àa]\s+corriger|devrait\s+(pas|plus)\s+"
)

# La panne porte sur la vie de la personne, pas sur l'outil : « le marché du travail est bloqué »,
# « la recherche d'emploi ne donne rien », « mon visa a été refusé ». Se taire est la seule bonne
# réponse : ces phrases demandent un conseil, et les enregistrer comme bugs noierait le journal.
_HORS_PRODUIT = (
    r"\b(march[ée]\s+du\s+travail|le\s+march[ée]|l'?[ée]conomie|le\s+pays|au\s+pays|"
    r"recherche\s+d'?emploi|mon\s+visa|le\s+visa|mon\s+dossier|ma\s+candidature|"
    r"le\s+concours|l'?ambassade|le\s+consulat|la\s+fac|l'?administration|les\s+d[ée]marches|"
    r"mes\s+parents|ma\s+famille|le\s+bac|ma\s+licence|mon\s+master|"
    # « j'ai arrêté l'école » : bien orthographié, c'était pris pour une panne, et la personne
    # s'entendait demander une capture d'écran.
    r"j'\s*(?:ai|avais)\s+(?:d[ée]j[àa]\s+|d[ûu]\s+|tout\s+)?arr[êe]t\w*|arr[êe]t\w*\s+(?:l'[ée]cole|(?:les|mes|ses)\s+(?:[ée]tudes|cours)|la\s+fac|le\s+(?:lyc[ée]e|coll[èe]ge))|"
    # « pas de réponse des entreprises » : le silence est celui des recruteurs, pas le nôtre.
    r"(?:r[ée]ponses?|retours?|rappel\w*)\s+(?:de\s+la\s+part\s+)?(?:des?|du|d'|de\s+l')\s*(?:les?\s+|la\s+|l')?"
    r"(?:entreprise|recruteur|employeur|soci[ée]t|patron|rh|[ée]cole|universit|ambassade|consulat|jury|candidature)\w*|"
    r"(?:entreprises?|recruteurs?|employeurs?|soci[ée]t[ée]s?|patrons?|[ée]coles?|universit[ée]s?)\s+(?:qui\s+)?(?:ne\s+|n'\s*)?"
    r"(?:me\s+|m'\s*)?(?:r[ée]pond|rappel)\w*)\b"
)

# Compliment qui se passe de sujet nommé.
_BIEN = (
    r"c'?est\s+trop\s+(?:bien|bon|cool)\b|(?:vous\s+[êe]tes|tu\s+es|t'es)\s+(?:trop\s+|vraiment\s+|au\s+)?(?:top|fort\w*|g[ée]nia\w+|super)\b(?!\s+en)|"
    r"c'?est\s+(super|g[ée]nial|top|parfait|excellent|rapide|fluide|clair|utile|pratique|"
    r"bien\s+fait|impressionnant|propre|tr[èe]s\s+\w+)|"
    r"(tr[èe]s|vraiment|franchement|hyper)\s+(bien|utile|pratique|int[ée]ressant|rapide|clair)|"
    # « j'aime la biologie » parle de soi, « j'aime bien ce bot » parle du produit. En pleine
    # orientation, dire ce qu'on aime recevait « merci, ça fait plaisir » (24/12/2026).
    r"j'?(adore|aime)(\s+(bien|beaucoup|trop|vraiment))?(\s+([cç]a|ce|cette|ton|ta|tes|votre|vos|l'?(id[ée]e|appli\w*)|"
    r"le\s+(bot|principe|concept|service)|nexmove|la\s+fa[çc]on|comment\s+tu)\b|\s*[^\w\s]*\s*$)|bravo|f[ée]licitations?|chapeau|"
    r"m'?a\s+(beaucoup\s+)?(aid[ée]|servi|sauv[ée])|"
    r"[cç]a\s+(facilite|aide|sert|change)\s+(vraiment\s+)?(tout|beaucoup|la\s+vie|[ée]norm[ée]ment)|"
    r"content\s+(de|du)|satisfait|exactement\s+ce\s+qu\S*\s+(il\s+)?me\s+(fallait|faut)|"
    r"gagner\s+du\s+temps|respect\s+pour|bonne\s+id[ée]e"
)

# Compliment qui a besoin d'un sujet : « ça marche bien » est un retour, « une formation qui
# marche bien » est une demande.
_BIEN_FAIBLE = (
    r"(marche|fonctionne|tourne|va)\s+(bien|nickel|parfaitement|super|impec\w*)|"
    r"[cç]a\s+marche\b(?!\s+pas)|[ée]tait\s+(clair|claire|utile|parfait\w*)"
)

# Mots d'une DEMANDE. Ils annulent la détection : « trouve une formation qui marche bien » n'est
# pas un compliment, « comment ça marche » n'est pas une plainte.
_DEMANDE = (
    r"\b((je|tu|on|peux[- ]tu)\s+(re)?cherch\w+|(re)?cherche[- ]moi|trouve[- ]?(moi|nous|un|une|des)|"
    r"trouver\s+(un|une|des|du)|donne[- ]moi|envoie[- ]moi|propose[- ]moi|postul\w*|"
    r"comment\s+(je|faire|on|[cç]a\s+marche|tu\s+marches|choisir|avoir|obtenir|postuler|"
    r"s'?inscrire|aller|partir|trouver|devenir|pr[ée]parer)|c'?est\s+quoi|qu'?est[- ]ce\s+que|"
    r"est[- ]ce\s+que\s+[cç]a\s+(marche|fonctionne|vaut)|"
    r"peux[- ]tu\s+me|il\s+me\s+demande|on\s+me\s+demande|est[- ]ce\s+que\s+(je|j')|"
    r"je\s+(veux|voudrais|souhaite|aimerais)\s+(un|une|des|partir|[ée]tudier|travailler)|"
    r"quels?|quelles?|combien|lesquels?|laquelle)\b"
)

_RE_CIBLE = re.compile(rf"\b({_CIBLES})\b", re.I)
_RE_PANNE = re.compile(rf"\b({_PANNES})", re.I)
_RE_PANNE_FORTE = re.compile(rf"\b({_PANNE_FORTE})", re.I)
_RE_A_COTE = re.compile(rf"\b({_A_COTE})", re.I)
_RE_REPROCHE = re.compile(rf"\b({_REPROCHE})", re.I)
_RE_CIBLE_BOT = re.compile(r"\b(?:tu|toi|bot|nexmove)\b", re.I)
_RE_SIGNALEMENT = re.compile(rf"\b({_SIGNALEMENT})", re.I)
_RE_BIEN = re.compile(rf"\b({_BIEN})", re.I)
_RE_BIEN_FAIBLE = re.compile(rf"\b({_BIEN_FAIBLE})", re.I)
_RE_HORS_PRODUIT = re.compile(_HORS_PRODUIT, re.I)
_RE_DEMANDE = re.compile(_DEMANDE, re.I)
# Sa vie, quand rien dans la phrase ne nomme le bot (v5.4). « J'ai eu un échec au bac », « mon passeport est périmé », « mon âge va me
# bloquer ? » s'entendaient répondre « Désolé, ça n'aurait pas dû arriver, envoie une capture » : douze phrases sur trente-trois,
# essayées le 31/12/2026. Lister les sujets d'une vie n'a pas de fin. On liste donc ce qui est à NOUS, et « mon », « ma », « mes » devant
# autre chose parlent d'elle.
_A_NOUS = (r"cv|pdf|word|fichiers?|documents?|photos?|images?|messages?|vocal|vocaux|audios?|liens?|lettres?|profil|noms?|pr[ée]noms?|offres?|r[ée]sultats?|recherches?|"
           r"t[ée]l[ée]phone|num[ée]ro|[ée]cran|codes?|abonnement|paiement|quota|alertes?|temps|patience|rappels?|questions?|demandes?|r[ée]ponses?|tests?|captures?|compte\s+(?!en\s+banque|bancaire|bloqu)")
_RE_NOTRE = re.compile(rf"\b(?:il\s+manque|tu|toi|vous|bot|nexmove|robot|appli\w*|site|page|bouton|menu|commande|lien|(?:be?u|bu)g\w*|plante\w*|rame|lague|charge\w*|(?:mon|ma|mes)\s+(?:{_A_NOUS}))\b", re.I)
_RE_SA_VIE = re.compile(
    rf"\b(?:mon|ma|mes|notre|nos)\s+(?!(?:{_A_NOUS})\b)\w+|\b[ée]chec\s+(?:scolaire|au|aux|[àa]|en|dans)\b|\b(?:la|une|cette)\s+(?:formation|vie)\b|"
    r"\barriv\w+\s+(?:pas|plus)\s+[àa]\s+(?!(?:l'|le\s+|la\s+|te\s+|t'|vous\s+)?(?:ouvr|envoy|t[ée]l[ée]charg|voir|lire|cliqu|[ée]cout|utilis|m'inscri|me\s+connect|acc[ée]d|copi|tap|re[cç]ev|"
    r"enregistr|modifi|chang|supprim|parl\w+\s+avec\s+toi)\w*)\w+", re.I)
# Elle nomme ce qu'elle n'a pas compris : « le point 4 », « le mot caution ». Lui demander « quelle partie ? », c'est ne pas l'avoir lue.
_RE_PARTIE_NOMMEE = re.compile(
    r"\b(?:compr[ei]\w+\s+(?:pas|rien)|pas\s+(?:bien\s+|tr[èe]s\s+bien\s+)?compris|rien\s+compris)\s+(?:du\s+tout\s+)?(?:[àa]\s+|sur\s+|pour\s+)?(?:le|la|les|l'|au|aux|du|ce\s+que\s+(?:veut|c'est|[çc]a)|ce\s+qu|comment|pourquoi)\s*"
    r"(?!(?:r[ée]ponses?|messages?|offres?|r[ée]sultats?|bot|questions?|truc|syst[èe]me|fonctionnement)\b|tu\b)\w+", re.I)
# Une plainte sans cible nommée reste crédible si la phrase est courte : « page introuvable »,
# « toujours rien ». Au-delà, le mot de panne est probablement dans un récit (« le concours est
# bloqué pour les étrangers »), et on se tait.
PANNE_SEULE_MOTS = 6


def genre_de_reproche(texte: str) -> str:
    """« reproche », « a_cote », « flou » ou « panne » : à qui dit « tu ne comprends rien », demander une capture d'écran agace."""
    t = texte or ""
    if not _retour_lu(t):
        t = langage.au_propre(t)
    if _RE_REPROCHE.search(t) or _REPROCHE_SEUL.fullmatch(t.strip()):
        return "reproche"
    if re.search(r"\bj\w*[\s']+(?:n'?)?(?:ai\s+(?:pas|rien)\s+compris|(?:ne\s+)?comprends?\s+(?:pas|rien))|\bpas\s+clair", t, re.I):
        return "flou"
    return "a_cote" if _RE_A_COTE.search(t) else "panne"


def retour_dit(texte: str) -> str:
    """« négatif », « positif » ou "", lu tel quel puis au propre (« sa sert a rien », « vs etes top »)."""
    return _retour_lu(texte) or _retour_lu(langage.au_propre(texte))


def _retour_lu(texte: str) -> str:
    """« négatif », « positif » ou « » : un retour dit en français, sans commande.

    Déterministe et pur. Le tri négatif / positif ne sert qu'à choisir la réponse ; ce qui
    compte est qu'un retour ne reste pas dans la conversation sans être enregistré.
    """
    t = (texte or "").strip()
    if not t or len(t) > 300 or t.startswith("/"):
        return ""
    if _RE_DEMANDE.search(t) or (suite_recherche(t) or ("",))[0] == "stop":
        return ""
    cible = bool(_RE_CIBLE.search(t))
    hors = bool(_RE_HORS_PRODUIT.search(t)) or bool(_RE_SA_VIE.search(t) and not _RE_NOTRE.search(t))
    if _RE_PARTIE_NOMMEE.search(t):
        return ""
    if not hors:
        if (_RE_SIGNALEMENT.search(t) or _RE_A_COTE.search(t) or _RE_PANNE_FORTE.search(t)
                or _RE_REPROCHE.search(t) or _REPROCHE_SEUL.fullmatch(t)):
            return "négatif"
        if _RE_PANNE.search(t) and (cible or len(re.findall(r"[\w']+", t)) <= PANNE_SEULE_MOTS):
            return "négatif"
    if _RE_BIEN.search(t):
        return "positif"
    # Un compliment est rarement une question : « est-ce que ça marche pour les Béninois ? »
    # demande une information, et la prendre pour un avis fait perdre la question.
    if _RE_BIEN_FAIBLE.search(t) and cible and "?" not in t:
        return "positif"
    return ""
