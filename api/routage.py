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

ETAPES_GUIDEES = ("CVBUILD", "RECRUIT")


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
    suppression: bool              # on attend OUI / NON pour supprimer les données
    correction_docs: bool
    reconversion: bool
    objectif_clarif: bool
    clarif: bool
    domaine: bool                  # on attend un domaine pour lancer /mobilite
    cible_lien: bool               # un lien analysé a laissé une cible en session
    codes_admin: bool              # l'admin a une liste de codes vérifiée en session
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
            cvbuild=bool(s.get("cvbuild_step")),
            recruit=bool(s.get("recruit_step")),
            orient_test=bool(s.get("orient_test")),
            bug_mode=bool(s.get("bug_mode")),
            precision_retour=bool(s.get("attente_precision_retour")),
            suppression=bool(s.get("awaiting_delete_confirm")),
            correction_docs=bool(s.get("doc_correct_pending")),
            reconversion=bool(s.get("reconv_pending")),
            objectif_clarif=bool(s.get("objectif_clarify_pending")),
            clarif=bool(s.get("clarify_pending")),
            domaine=bool(s.get("awaiting_domain")),
            cible_lien=bool(s.get("last_link_cible")),
            codes_admin=bool(s.get("last_codes")),
            longueur=len(t),
            longueur_utile=len(t.strip()),
        )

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
    # L'arnaque à l'avance de frais : le seul moment où se taire coûte cher. Prioritaire sur tous
    # les flux guidés, simulation comprise.
    Etape("arnaque", _libre, "arnaque"),
    # v4.25 (02/12/2026) : une annonce « entièrement financée » avec frais de candidature a reçu
    # « ça a l'air d'une belle opportunité ». Elle passe au crible avant d'être commentée,
    # et AVANT le lien : une annonce collée contient souvent l'URL d'un agrégateur.
    Etape("offre_collee", _libre, "offre"),
    # v4.28 (07-08/12/2026) : un lien collé après « quel pays ? » a été avalé comme réponse et
    # jamais ouvert. Un lien n'est la réponse à aucune question, il passe donc avant TOUS les
    # états en attente. Seuls les trois parcours guidés gardent la main.
    Etape("lien", lambda e: _libre(e) and not e.guide_exclusif, "lien"),
    Etape("simulation", lambda e: e.sim and _libre(e)),
    # Peut décliner : une réponse longue ou un changement de sujet fait sortir du test.
    Etape("test_orientation", lambda e: e.orient_test and _libre(e)),
    # Après un 👎, la phrase suivante EST le retour, quelle qu'elle soit.
    Etape("precision_retour", lambda e: e.precision_retour and _libre(e) and e.longueur > 3),
    # « ça marche pas » est une information sur le produit, pas une demande à router. Hors
    # parcours guidés et hors test, pour ne pas intercepter une réponse attendue.
    Etape("retour_spontane",
          lambda e: (_libre(e) and not e.admin and not e.guide_exclusif
                     and not e.orient_test and not e.bug_mode),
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
    # v3.62 : jamais d'activation à l'aveugle quand plusieurs codes sont collés ou qu'on pose
    # une question à leur sujet. La liste passe donc avant l'activation directe.
    Etape("codes_premium_liste", lambda e: _libre(e) and not e.sim, "codes_premium_liste"),
    Etape("code_premium", lambda e: _libre(e) and not e.sim, "code_premium"),
    # La sonde rend 'regex' (sûr), 'llm' (le gestionnaire demandera au routeur d'intention, et
    # déclinera si ce n'est pas un recruteur) ou ''. Placée bas pour ne payer cet appel au
    # modèle qu'en dernier recours.
    Etape("recruteur", lambda e: _libre(e) and not e.guide_exclusif, "recruteur"),
    Etape("suite_lien", lambda e: _libre(e) and not e.sim and not e.recruit and e.cible_lien,
          "suite_lien"),
)

NOMS = tuple(e.nom for e in CHAINE)


def aiguiller(etat: Etat, sonde: Callable[[str], Any], depuis: int = 0) -> Optional[Aiguillage]:
    """Première étape, à partir de `depuis`, dont la garde passe et dont la sonde répond."""
    for i in range(max(0, depuis), len(CHAINE)):
        et = CHAINE[i]
        if not et.garde(etat):
            continue
        if et.sonde is None:
            return Aiguillage(et.nom, i)
        v = sonde(et.sonde)
        if v:
            return Aiguillage(et.nom, i, v)
    return None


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
