"""Orientation professionnelle : détection d'intention, situation scolaire/pro, mini-test d'intérêts.

Module PUR (aucun réseau, aucun LLM) : tout est déterministe et testable.
Le câblage session / LLM est dans main.py (/orientation, /testorientation).
"""
from __future__ import annotations

import re
import unicodedata


def _fold(s: str) -> str:
    """minuscules sans accents, apostrophes normalisées."""
    s = (s or "").lower().replace("’", "'")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# ── 1. Détection d'une demande d'ORIENTATION (≠ recherche d'offres) ──────────────────────────────
# Une question d'orientation porte sur le CHOIX (quoi faire, quelle voie, est-ce que ça vaut le coup),
# pas sur la RECHERCHE d'une opportunité précise (« trouve-moi un stage »).
_DOM = r"(metiers?|filieres?|series?|etudes|formations?|voies?|orientation|domaines?|parcours|masters?|licences?|bts|specialites?|carrieres?|secteurs?|branches?)"
_ORIENT_PATTERNS = [
    # « quel métier choisir / me correspond / est fait pour moi »
    rf"\bquel(le)?s?\s+{_DOM}\b[^.?!]{{0,45}}\b(choisir|faire|prendre|suivre|me\s+correspond\w*|me\s+convien\w*|pour\s+moi|fait\s+pour\s+moi|me\s+va|m'?irai\w*|adapte\w*)",
    rf"\b(choisir|trouver)\s+(mon|ma|mes|un|une|le|la)\s+{_DOM}\b",
    r"\b(hesite\w*|choisir|trancher)\s+entre\b",
    # « je ne sais pas quoi faire / vers quoi aller »
    r"\b(je\s+(ne\s+)?sais\s+(pas|plus)|j'?sais\s+pas|aucune\s+idee|je\s+vois\s+pas)\b[^.?!]{0,35}\b(quoi\s+faire|quoi\s+etudier|vers\s+quoi|dans\s+quoi|quel\s+metier|quelle\s+filiere|ce\s+que\s+je\s+veux|ou\s+aller|quoi\s+choisir|faire\s+quoi|ma\s+voie)",
    r"\b(perdu|perdue|bloque|bloquee|desoriente\w*|paume\w*)\b[^.?!]{0,30}\b(carriere|etudes|orientation|avenir|vie\s+pro\w*|parcours|metier)",
    # « j'ai fini le lycée et je suis perdu » : le repère scolaire AVANT le mot « perdu ».
    r"\b(fini|termine|quitte|sorti\s+du?|j'?ai\s+eu)\b[^.?!]{0,20}\b(lycee|college|bac|bepc|licence|master|bts|fac|universite|ecole)\b[^.?!]{0,40}\b(perdu|perdue|bloque\w*|sais\s+pas|aucune\s+idee|et\s+maintenant|quoi\s+faire|la\s+suite)",
    # « quel métier avec un bac D », « quelle filière avec mon BTS »
    rf"\bquel(le)?s?\s+{_DOM}\b[^.?!]{{0,25}}\b(avec|apres)\s+(un|mon|ma|le|la)\s+(bac|bepc|licence|master|bts|dut|cap|diplome|niveau)",
    # « entre droit et compta je choisis quoi » : l'arbitrage AVANT le verbe.
    r"\bentre\b[^.?!]{3,40}\bet\b[^.?!]{3,40}\b(je\s+choisis\s+quoi|qu'?est[- ]ce\s+que\s+je\s+choisis|je\s+prends\s+quoi|lequel|laquelle|quoi\s+choisir|je\s+fais\s+quoi)",
    r"\b(trouver|chercher)\s+ma\s+voie\b",
    # « j'aimerais comprendre toutes les filières disponibles après une licence », « une explication sur les filières de
    # master » (deux vrais messages du 26/12/2026) : la personne recevait « c'est noté », et pas de réponse.
    # Sans « bourses » ni « offres » : celles-là se cherchent.
    rf"^(?!.*\b(?:bourses?|offres?|stages?|emplois?)\b).*\b(comprendre|connaitre|expliqu\w*|explication\w*|renseigne\w*|informations?|infos?|en\s+savoir\s+plus|parle[rz]?\s+moi|parle[- ]moi)\b[^.?!]{{0,40}}\b{_DOM}\b",
    r"\b(quel(le)?s?|toutes?\s+les|tous\s+les|les)\s+(filieres?|specialites?|branches?|masters?|options?|parcours|debouches)\b[^.?!]{0,30}\b(apres|avec|disponibles?\s+apres|possibles?|existent|existe|il\s+y\s+a)\b",
    # « comment devenir X », « quelles études pour devenir X »
    r"\b(comment|quoi\s+faire\s+pour|que\s+faire\s+pour)\s+devenir\b",
    rf"\bquel(le)?s?\s+{_DOM}\b[^.?!]{{0,25}}\bpour\s+(devenir|etre|faire|travailler)\b",
    r"\b(etudes|parcours|diplome)\s+(pour|necessaires?\s+pour)\s+(devenir|etre)\b",
    # débouchés, avenir d'un métier, ce qui recrute
    r"\bdebouche\w*\b",
    r"\b(a|ont)\s+(de\s+l'?|un\s+)avenir\b",
    r"\bquel(le)?s?\s+(metiers?|secteurs?|domaines?|filieres?)\s+(recrute\w*|embauche\w*|marche\w*|pai\w*|rapporte\w*|ont\s+de\s+l'?avenir)",
    # bilan / test / conseil d'orientation, réorientation, reconversion
    r"\b(bilan\s+de\s+competences?|conseill?\w*\s+d'?orientation|orientation\s+pro\w*|m'?orienter|me\s+reorienter|reorientation|projet\s+professionnel|projet\s+pro)\b",
    r"\b(me\s+)?reconvert\w*\b|\breconversion\b|\bchanger\s+de\s+(metier|carriere|voie|domaine|filiere)\b",
    # arbitrages typiques
    r"\b(faut[- ]il|vaut[- ]il\s+mieux|vaut\s+mieux|mieux\s+vaut|est[- ]ce\s+mieux|c'?est\s+mieux)\b[^.?!]{0,50}\b(master|licence|bts|doctorat|etudes|travailler|formation|universite|fac|ecole|concours|apprentissage)\b",
    r"\b(master|licence|bts|etudes|universite|fac)\b[^.?!]{0,30}\bou\b[^.?!]{0,30}\b(travailler|bosser|master|licence|bts|formation|apprentissage|entreprendre)\b[^.?!]*\?",
    # après un diplôme / examen
    r"\bapres\s+(le|mon|un|son|l')\s*(bac|bepc|cep|bts|dut|licence|master|cap|brevet)\b[^.?!]{0,40}\b(quoi|faire|choisir|filiere|etudes|orientation|ensuite)\b",
    # forces / goûts exprimés pour se situer
    r"\bje\s+suis\s+(bon|bonne|fort|forte|nul|nulle|doue\w*)\s+en\b[^.?!]{0,60}\b(j'?aime|j'?adore|metier|faire\s+quoi|quoi\s+faire|me\s+conseilles?|filiere)",
    r"\bj'?(aime|adore)\s+(bien\s+)?(le|la|les|l')\s*\w+[^.?!]{0,40}\b(metier|filiere|faire\s+quoi|quoi\s+faire|travailler\s+dans|en\s+faire\s+mon)",
    # pression familiale
    r"\b(mes\s+parents|mon\s+pere|mon\s+papa|ma\s+mere|ma\s+maman|ma\s+famille|mon\s+oncle|ma\s+tante|mon\s+tuteur|mon\s+grand\s+frere|ma\s+grande\s+sœur|ma\s+grande\s+soeur)\s+(veu\w+|voudrai\w*|souhaite\w*|me\s+pousse\w*|m'?oblige\w*|insiste\w*|tient\s+a\s+ce)\b[^.?!]{0,30}\b(que\s+je\s+(fasse|devienne|etudie|choisisse|sois|prenne|aille\s+en)|etudier|devenir|faire\s+des\s+etudes)",
    # échec / décrochage
    r"\bj'?ai\s+(rate|echoue|loupe|abandonne|arrete)\b[^.?!]{0,30}\b(concours|bac|bepc|examen|annee|l1|l2|l3|fac|universite|etudes|ecole|licence|master)",
    # rapport négatif à l'école / voie pro
    r"\b(l'?ecole|les\s+etudes|la\s+fac|l'?universite)\s+(c'?est\s+pas|ce\s+n'?est\s+pas|n'?est\s+pas)\s+(pour\s+moi|mon\s+truc)",
    r"\bmetier\s+manuel\b|\bvoie\s+pro(fessionnelle)?\b|\bapprendre\s+un\s+metier\b",
    # attentes sur un métier : rémunération, stabilité
    r"\bmetier\s+qui\s+(pai\w*|rapporte\w*|recrute\w*|embauche\w*|a\s+de\s+l'?avenir)",
    r"\b(salaire|revenu|combien\s+(gagne|touche|paie|paye))\s+(d'?un|d'?une|un|une|les|des)\s+\w+",
    # expérience vécue qui fait douter
    r"\b(stage|job|travail|filiere|formation|metier|boulot)\b[^.?!]{0,40}\b(m'?a\s+pas\s+plu|ne\s+m'?a\s+pas\s+plu|me\s+plait\s+(pas|plus)|m'?ennuie|j'?aime\s+pas|je\s+n'?aime\s+pas)",
    # entrepreneuriat comme voie
    r"\b(je\s+veux|j'?aimerais|je\s+voudrais|envie\s+d')\s*(entreprendre|creer\s+(mon|ma|une)\s+(entreprise|boite|business|startup)|me\s+lancer\s+a\s+mon\s+compte|lancer\s+mon\s+(business|activite))",
    # contrainte financière sur les études
    r"\bpas\s+(les\s+)?moyens\b[^.?!]{0,40}\b(etudes|universite|fac|ecole|formation|etudier)",
    r"\b(pas|n'?ont\s+pas|j'?ai\s+pas)\s+(les\s+)?moyens\b|\bpas\s+assez\s+d'?argent\s+pour\s+(les\s+)?(etudes|ecole|fac)",
    # le diplôme qui ne mène nulle part : c'est une question de réorientation, pas de recherche
    r"\b(licence|master|bts|dut|diplome|doctorat|cap)\b[^.?!]{0,50}\b(depuis\s+\d+\s+ans?|"
    r"ne\s+sert\s+(a\s+)?rien|sert\s+a\s+rien|trouve\s+(rien|pas)|ne\s+trouve\s+rien|sans\s+emploi|"
    r"au\s+chomage|rien\s+trouve)",
    r"\bmon\s+diplome\b[^.?!]{0,30}\b(inutile|sert\s+a\s+rien|vaut\s+rien)",
]
_ORIENT_RE = re.compile("|".join(f"(?:{p})" for p in _ORIENT_PATTERNS))

# Recherche CONCRÈTE d'opportunités : ce n'est pas de l'orientation, c'est /mobilite.
_SEARCH_RE = re.compile(r"\b(cherche[sz]?[- ]moi|trouve[sz]?[- ]moi|envoie[sz]?[- ]moi\s+des|des\s+offres|offres?\s+d'?emploi|"
                        r"je\s+(cherche|recherche)\s+(un|une|des)\s+(stage|emploi|job|boulot|bourse|alternance|poste|travail)|"
                        # « j'ai fini mon master et je n'ai pas de travail » demande du travail, pas une voie.
                        r"(?:ai|a)\s+(?:pas|plus|aucun)\s+(?:de\s+|d')?(?:travail|emploi|boulot|job))\b")

_TEST_RE = re.compile(r"\b(test|quiz|questionnaire)\s+(d'?orientation|de\s+personnalite|d'?interets?|riasec|holland|metier)"
                      r"|\b(riasec|holland)\b"
                      r"|\b(test|quiz)\b[^.?!]{0,40}\b(savoir|trouver|decouvrir)\b[^.?!]{0,30}\b(ce\s+qui\s+me\s+(va|correspond|convient)|quel\s+metier|ma\s+voie|pour\s+moi)"
                      # « je veux faire le test », « on peut faire le test ? » : dans ce bot, « le test »
                      # ne désigne rien d'autre. Un test scolaire se dit « mon examen », « mon devoir ».
                      r"|\b(faire|passer|commencer|lancer|essayer|tenter)\s+(le|ce|un|votre|ton)\s+(test|quiz|questionnaire)\b"
                      r"|^\s*(le\s+)?(test|quiz)\s*[!?.]*\s*$")


def is_orientation_query(text: str) -> bool:
    low = _fold(text)
    if not low or _SEARCH_RE.search(low):
        return False
    return bool(_ORIENT_RE.search(low))


def is_test_request(text: str) -> bool:
    return bool(_TEST_RE.search(_fold(text)))


# ── 2. Situation de la personne (déterministe, prudente) ──────────────────────────────────────────
_SERIES_BJ = {"a1", "a2", "b", "c", "d", "e", "f1", "f2", "f3", "f4", "g1", "g2", "g3", "s", "l", "es"}

def detect_situation(text: str) -> dict:
    """Extrait ce que la personne dit d'elle-même : niveau scolaire/pro, série du bac, années d'expérience.
    Ne renvoie que ce qui est dit explicitement (jamais de déduction hasardeuse)."""
    low = _fold(text)
    out: dict = {}
    m = (re.search(r"\bbac(?:calaureat)?\s*(?:serie\s*)?([a-g]\d?|s|l|es)\b(?!')", low)       # « mon bac c'est quoi la suite » n'est pas une série C
         or re.search(r"\b(?:terminale|tle|premiere|1ere|seconde|2nde)\s+(?:serie\s+)?([a-g]\d?)\b(?!')", low))
    if m and m.group(1) in _SERIES_BJ:
        out["serie"] = m.group(1).upper()
    # « troisième année de médecine » n'est pas la classe de troisième, ni « première année » la
    # classe de première : un étudiant était pris pour un collégien (24/12/2026).
    # Nommer une classe ou une école ne dit pas qu'on y est élève. Conversations rejouées le
    # 24/12/2026 : un professeur « de maths au collège » et une coiffeuse qui a « le BEPC » se
    # voyaient conseiller d'en parler à leurs parents, et « la 1ère m'intéresse », dit d'une
    # offre, inscrivait un logisticien au lycée.
    _seul = len(low.split()) <= 3 and not re.search(r"\b(?:la|le|les|un|une)\s+(?:premiere|1ere|seconde|2nde|3e|3eme|troisieme)\b", low)
    _y_est = r"(?:en|classe\s+de|eleve\s+de|(?:ma|sa|fais\s+(?:la|ma)|fait\s+(?:la|sa)|redouble\s+(?:la|ma))\s+(?:classe\s+de\s+)?)"
    _y_travaille = re.search(r"\b(?:prof|profs|professeure?|enseign\w*|instit\w*|surveillante?|repetit\w*|censeur|"
                             r"directeur|directrice|proviseure?|vacataire|contractuel\w*|travaille|gardien|intendante?)\b", low)
    if re.search(rf"\b{_y_est}\s*(?:3e|3eme|troisieme|4e|4eme|quatrieme|5e|5eme|cinquieme|6e|6eme|sixieme)\b(?!\s+annee)|"
                 r"\bcollegien\w*|\b(?:prepar\w+|passer?|repasser?)\s+(?:le|mon|son)\s+(?:bepc|brevet)\b", low) \
            or (_seul and re.search(r"\b(?:3e|3eme|troisieme|bepc|brevet|college)\b(?!\s+annee)", low)
                and not re.search(r"\b(?:ai|eu)\b", low)) \
            or (not _y_travaille and re.search(r"\bcollege\b", low)):
        out["niveau"] = "collège / BEPC"
    elif re.search(r"\b(?:ai|a)\s+(?:deja\s+)?(?:eu\s+|obtenu\s+|seulement\s+|juste\s+)?(?:le|mon|son|un)\s+(?:bepc|brevet)\b", low):
        out["niveau"] = "BEPC obtenu"
    if re.search(rf"\b{_y_est}\s*(?:seconde|2nde|premiere|1ere)\b(?!\s+annee)|\b(?:terminale|tle)\b|"
                 r"\b(?:premiere|1ere|seconde|2nde)\s+(?:serie\s+)?[a-g]\d?\b(?!')|\blyceen\w*", low) \
            or (_seul and re.search(r"\b(?:seconde|2nde|premiere|1ere)\b(?!\s+annee)", low)) \
            or (not _y_travaille and re.search(r"\blycee\b", low)):
        out["niveau"] = "lycée"
    if re.search(r"\bj'?ai\s+(eu|obtenu|decroche|valide)\s+(mon|le)\s+bac\b|\bnouveau\s+bachelier|\bnouvelle\s+bacheliere|\bbachelier\w*", low):
        out["niveau"] = "bachelier"
    m = re.search(r"\b(en|je\s+suis\s+en)\s+(l[123]|m[12]|licence\s*[123]?|master\s*[12]?|bts\s*[12]?|dut|doctorat|1ere\s+annee|2e\s+annee|3e\s+annee)\b", low)
    m = m or re.search(r"\b()((?:\d\s*(?:re|ere|e|eme|nde)|premiere|deuxieme|troisieme|quatrieme|cinquieme|derniere)\s+annee)\b", low)
    if m or re.search(r"\b(etudiant|etudiante)\b", low):
        out["niveau"] = "étudiant" + (f" ({m.group(2).strip().upper()})" if m else "")
    if re.search(r"\bj'?ai\s+(abandonne|arrete|quitte)\s+(en\s+\w+|l'?ecole|les\s+etudes|la\s+fac|l'?universite)", low):
        out["niveau"] = "études interrompues"
    if re.search(r"\b(diplome|diplomee)\b[^.?!]{0,30}\b(sans\s+emploi|au\s+chomage|je\s+cherche)|\bfraichement\s+diplome", low):
        out["niveau"] = "diplômé(e) en recherche"
    m = re.search(r"\bje\s+suis\s+([a-z\- ]{3,30}?)\s+depuis\s+(\d{1,2})\s+ans\b", low)
    if m:
        out["niveau"] = "en poste"
        out["poste"] = m.group(1).strip()
        out["experience_ans"] = int(m.group(2))
    # Le motif était écrit DEUX fois, et la seconde cherchait à nouveau avant de lire le
    # groupe : si quelqu'un modifiait l'un sans l'autre, `.group()` partait sur None. Signalé
    # par mypy le 12/12/2026. On garde le résultat du test au lieu de le refaire.
    elif (_mexp := re.search(r"\b(\d{1,2})\s+ans\s+d'?experience\b", low)):
        out["niveau"] = "en poste"
        out["experience_ans"] = int(_mexp.group(1))
    return out


# ── 3. Mini-test d'intérêts (modèle RIASEC de Holland, 6 questions équilibrées) ──────────────────
# Chaque lettre apparaît exactement 4 fois sur 24 options (aucun biais de construction).
RIASEC = {
    "R": ("Concret", "tu aimes faire de tes mains, voir un résultat tangible, le terrain"),
    "I": ("Investigateur", "tu aimes comprendre, analyser, résoudre des problèmes"),
    "A": ("Artistique", "tu aimes créer, imaginer, t'exprimer"),
    "S": ("Social", "tu aimes aider, expliquer, prendre soin des autres"),
    "E": ("Entreprenant", "tu aimes convaincre, décider, lancer des projets"),
    "C": ("Organisé", "tu aimes l'ordre, la précision, les chiffres et les procédures"),
}

# Familles de métiers par dominante : générales et vérifiables, adaptées au marché ouest-africain
# (pas d'école, de salaire ni d'employeur cités).
METIERS = {
    "R": ["technicien(ne) BTP / génie civil", "électricien(ne), froid & climatisation", "mécanique auto / engins",
          "agronomie, élevage, transformation agroalimentaire", "géomètre-topographe", "maintenance industrielle"],
    "I": ["santé (médecine, pharmacie, biologie médicale)", "ingénierie (informatique, réseaux, énergie)",
          "data / statistiques", "recherche et laboratoire", "cybersécurité", "environnement & eau"],
    "A": ["design graphique, UI/UX", "architecture, décoration d'intérieur", "journalisme, rédaction, communication",
          "audiovisuel, photo, montage", "mode & stylisme", "métiers d'art et artisanat"],
    "S": ["enseignement, formation", "soins infirmiers, sage-femme", "travail social, ONG, humanitaire",
          "ressources humaines", "psychologie, orientation", "santé communautaire"],
    "E": ["commerce, vente, négociation", "création d'entreprise", "marketing, communication commerciale",
          "droit des affaires, juriste", "gestion de projet", "transit, import-export"],
    "C": ["comptabilité, audit, contrôle de gestion", "banque, microfinance, assurance", "logistique, gestion des stocks",
          "assistanat de direction, administration", "secrétariat juridique, fiscalité", "gestion des ressources (paie, achats)"],
}

TEST_QUESTIONS = [
    ("Un samedi libre, tu préfères…",
     [("R", "réparer ou bricoler quelque chose"), ("A", "dessiner, écrire ou faire de la musique"),
      ("S", "aider quelqu'un de ta famille ou du quartier"), ("E", "organiser une sortie ou vendre un truc")]),
    ("À l'école, ce que tu préférais…",
     [("I", "les sciences : comprendre comment ça marche"), ("C", "les exercices bien rangés, les tableaux"),
      ("A", "le dessin, la rédaction, les langues"), ("R", "les travaux pratiques, l'atelier, le terrain")]),
    ("Dans un travail de groupe, tu es plutôt celui ou celle qui…",
     [("E", "prend la tête et convainc les autres"), ("S", "fait que tout le monde s'entende"),
      ("C", "tient le planning et les comptes"), ("I", "cherche les infos et analyse")]),
    ("Ton lieu de travail idéal…",
     [("R", "dehors : chantier, champ, atelier"), ("C", "un bureau bien organisé"),
      ("S", "au contact des gens"), ("A", "un studio ou un lieu créatif")]),
    ("Ce qui te rendrait le plus fier ou fière…",
     [("I", "résoudre un problème que personne n'arrivait à régler"), ("E", "créer ta propre entreprise"),
      ("A", "créer une œuvre ou un design reconnu"), ("S", "avoir aidé quelqu'un à s'en sortir")]),
    ("Tu préfères travailler avec…",
     [("R", "des outils et des machines"), ("I", "des données et des expériences"),
      ("C", "des dossiers et des chiffres"), ("E", "des clients et des négociations")]),
]
assert all(sum(1 for _q, opts in TEST_QUESTIONS for l, _ in opts if l == L) == 4 for L in RIASEC)

# Six questions SUPPLÉMENTAIRES, proposées seulement à qui veut affiner (v4.07).
# Même équilibre : chaque dimension revient 4 fois de plus. Sur 12 questions, le code
# devient fiable à 3 lettres (le « code Holland » classique).
TEST_QUESTIONS_SUITE = [
    ("Dans ton quartier, on te demande un coup de main. Tu proposes plutôt…",
     [("R", "réparer ou installer quelque chose"), ("S", "donner des cours à un plus jeune"),
      ("E", "organiser une collecte ou une vente"), ("C", "tenir les comptes de l'opération")]),
    ("Un sujet te passionne. Tu as surtout envie de…",
     [("I", "comprendre en profondeur comment ça marche"), ("A", "en faire une vidéo, un dessin, un texte"),
      ("E", "en parler autour de toi et convaincre"), ("C", "en faire une fiche claire et bien rangée")]),
    ("Tu dois présenter un travail devant la classe. Tu soignes surtout…",
     [("A", "la forme : visuel, mise en scène"), ("I", "l'exactitude : chiffres et sources"),
      ("S", "l'utilité pour ceux qui écoutent"), ("R", "la démonstration : un objet, une maquette")]),
    ("Tu te verrais bien travailler…",
     [("R", "sur un chantier, une exploitation, un atelier"), ("C", "dans un bureau où tout est carré"),
      ("E", "en rendez-vous, à négocier"), ("I", "devant des données ou en laboratoire")]),
    ("Pendant de longues vacances, tu choisirais…",
     [("S", "aider dans une association ou un centre de santé"), ("A", "un atelier créatif"),
      ("R", "apprendre un métier manuel auprès de quelqu'un"), ("I", "un cours en ligne technique")]),
    ("Dans dix ans, ce qui te rendrait le plus fier ou fière…",
     [("E", "diriger ta propre structure"), ("S", "qu'on dise que tu as aidé beaucoup de gens"),
      ("C", "un poste solide, tenu avec sérieux"), ("A", "avoir créé quelque chose qui te ressemble")]),
]
assert all(sum(1 for _q, opts in TEST_QUESTIONS_SUITE for l, _ in opts if l == L) == 4 for L in RIASEC)

# Liste complète : les 6 de base, puis les 6 d'approfondissement.
TEST_COMPLET = TEST_QUESTIONS + TEST_QUESTIONS_SUITE
TEST_COURT = len(TEST_QUESTIONS)

_LETTER_IDX = {"a": 0, "b": 1, "c": 2, "d": 3, "1": 0, "2": 1, "3": 2, "4": 3}


def parse_test_answer(text: str, qi: int):
    """Réponse à la question qi : '1'..'4', 'a'..'d', ou un mot du libellé. Renvoie la lettre RIASEC ou None."""
    low = _fold(text).strip(" .!)")
    if not low or not (0 <= qi < len(TEST_COMPLET)):
        return None
    opts = TEST_COMPLET[qi][1]
    m = re.fullmatch(r"(?:reponse\s+|choix\s+|option\s+)?([1-4a-d])", low)
    if m:
        return opts[_LETTER_IDX[m.group(1)]][0]
    words = [w for w in re.findall(r"[a-z]{4,}", low) if w not in ("plutot", "prefere", "choisis", "celle", "celui")]
    if not words or len(low) > 80:
        return None
    best, score = None, 0
    for letter, label in opts:
        lab = _fold(label)
        s = sum(1 for w in words if w in lab)
        if s > score:
            best, score = letter, s
        elif s == score and s > 0:
            best = None if best != letter else best   # égalité entre deux options -> ambigu
    return best if score > 0 else None


def score_test(answers: list) -> str:
    """Code des dominantes. Égalité départagée par l'ordre des réponses (la 1re citée gagne).

    6 réponses -> 2 lettres (le test court ne permet pas d'en dire plus honnêtement).
    10 et plus -> 3 lettres : c'est le « code Holland » classique, fiable à cette longueur.
    """
    counts: dict = {}
    first: dict = {}
    for i, l in enumerate(answers):
        if l in RIASEC:
            counts[l] = counts.get(l, 0) + 1
            first.setdefault(l, i)
    ranked = sorted(counts, key=lambda l: (-counts[l], first[l]))
    return "".join(ranked[:3 if len([a for a in answers if a in RIASEC]) >= 10 else 2])


def format_question(qi: int, total: int | None = None) -> tuple:
    """(texte, options[(libellé bouton, callback)]) · `total` = 6 (court) ou 12 (approfondi)."""
    q, opts = TEST_COMPLET[qi]
    total = total or TEST_COURT
    lignes = [f"*{qi + 1}/{total} · {q}*", ""]
    for n, (_l, label) in enumerate(opts, 1):
        lignes.append(f"{n}. {label}")
    lignes.append("")
    lignes.append("_Réponds 1, 2, 3 ou 4 · ce qui te ressemble le plus, pas ce qui « fait bien »._")
    kb = [(f"{n}. {label}"[:40], f"ori:{qi}:{n}") for n, (_l, label) in enumerate(opts, 1)]
    return "\n".join(lignes), kb


def format_result(code: str) -> str:
    if not code:
        return ""
    noms = " – ".join(RIASEC[l][0] for l in code if l in RIASEC)
    lignes = [f"🧭 *Ton profil d'intérêts : {noms}*", ""]
    for l in code:
        lignes.append(f"• *{RIASEC[l][0]}* : {RIASEC[l][1]}.")
    lignes.append("")
    lignes.append("*Familles de métiers qui vont souvent avec :*")
    vus = []
    par_lettre = 3 if len(code) <= 2 else 2      # 3 lettres -> on garde la liste lisible
    for l in code:
        for m in METIERS.get(l, [])[:par_lettre]:
            if m not in vus:
                vus.append(m)
    lignes += [f"• {m}" for m in vus]
    lignes.append("")
    lignes.append("_Un test donne des pistes, il ne décide pas à ta place : tes résultats scolaires, ton budget "
                  "et ce que tu as envie de vivre comptent autant._")
    return "\n".join(lignes)


# ── Détresse : reconnaître, accueillir, orienter vers un humain (v4.05) ─────────────────────
# L'orientation touche des gens qui vont parfois très mal (échec, pression familiale, avenir
# bouché). Le bot n'est pas thérapeute. Motifs à HAUTE précision seulement : mieux vaut en
# rater un que traiter « ce formulaire me tue » comme une alerte.
_DETRESSE_RE = re.compile(
    r"\b(je\s+(veux|vais)\s+(mourir|en\s+finir|me\s+tuer|disparaitre)"
    r"|j'?ai\s+envie\s+d[e']\s*(mourir|en\s+finir|disparaitre)"
    r"|me\s+suicider|suicide|suicidaire"
    r"|je\s+(ne\s+)?(vaux|sers)\s+(plus\s+)?(a\s+)?rien"
    r"|j'?ai\s+envie\s+de\s+tout\s+(arreter|abandonner|laisser\s+tomber)\s*[.!]*\s*$"
    r"|ma\s+vie\s+(n'?a|ne\s+sert)\s+(aucun\s+sens|a\s+rien|plus\s+de\s+sens)"
    r"|je\s+(suis|me\s+sens)\s+(completement\s+)?(desespere\w*|au\s+bout\s+du\s+rouleau)"
    r"|plus\s+aucune?\s+(raison|espoir)\b"
    r"|personne\s+ne\s+(tient|pense)\s+a\s+moi)\b")

# Ajouté le 12/12/2026 après simulation : « j'en peux plus, je suis au bout » n'était pas vu.
# « au bout du rouleau » l'était, « au bout » tout court non, et « j'en peux plus » pas du tout.
# Ces deux tournures sont parmi les plus courantes de l'épuisement en français.
# On ne les prend que NUES — c'est-à-dire quand la phrase s'arrête là, ou qu'elle enchaîne sur
# un autre signe de détresse. « j'en peux plus de chercher du travail » reste une lassitude
# ordinaire : y répondre par un message de crise serait déplacé, et ferait fuir.
_DETRESSE_NU_RE = re.compile(
    r"^\W*(?:j'?en\s+peux\s+plus|je\s+(?:suis|me\s+sens)\s+au\s+bout|je\s+tiens\s+plus)"
    r"\s*(?:[,.!…]\s*(?:j'?en\s+peux\s+plus|je\s+(?:suis|me\s+sens)\s+au\s+bout|"
    r"je\s+tiens\s+plus|je\s+craque|c'?est\s+trop))?\s*[.!…]*\s*$")

# Contre-exemples fréquents : on ne déclenche pas dessus.
_DETRESSE_FAUX = re.compile(r"\b(ce\s+\w+\s+me\s+tue|tu\s+me\s+tues|mort\s+de\s+rire|trop\s+mortel"
                            r"|je\s+meurs\s+de\s+(faim|soif|chaud|froid|rire))\b")


def detecte_detresse(text: str) -> bool:
    """Signal de souffrance profonde dans le message. Haute précision, faible rappel assumé."""
    low = _fold(text)
    if _DETRESSE_FAUX.search(low):
        return False
    return bool(_DETRESSE_RE.search(low) or _DETRESSE_NU_RE.search(low))


# ── Arnaque : la protection la plus utile de tout le produit ───────────────────────────────
# Dans ce marché, l'escroquerie à l'avance de frais est partout : « paie 50 000 F et je te
# garantis le visa », « frais de dossier pour une offre au Canada », « mon contact à
# l'ambassade ». Un conseiller qui parle de départ à l'étranger et qui se tait quand on lui
# décrit une arnaque échoue au moment où il sert le plus. Déterministe, jamais confié à l'IA.

_ARG = r"(?:\d[\d\s.,]{2,}\s*(?:f\s*cfa|fcfa|francs?|f\b|euros?|€|\$)|\d+\s*(?:mille|million\w*)|de\s+l'?argent|une\s+somme|des\s+frais)"
_PROMESSE = r"(?:visa|emploi|travail|job|contrat|billet|bourse|place|admission|passeport|dossier|papiers?)"

_ARNAQUE_RE = re.compile(
    # On me demande de payer pour obtenir quelque chose
    # « me demande » suffit, quel que soit le sujet : « on », « il », « un gars », « le monsieur ».
    rf"\b(?:me\s+(?:demande\w*|reclame\w*|exige\w*)|ils?\s+demandent|"
    rf"je\s+dois\s+(?:payer|verser|envoyer)|faut\s+(?:payer|verser)|il\s+faut\s+donner)\b"
    rf"[^.?!]{{0,60}}{_ARG}"
    # « on m'a dit de payer 35000f pour avoir un contrat » : le verbe et l'article s'intercalent.
    rf"|{_ARG}[^.?!]{{0,60}}\b(?:pour\s+(?:(?:avoir|obtenir|gagner|recevoir|debloquer|valider|signer|confirmer)\s+)?"
    rf"(?:(?:le|la|les|un|une|mon|ma|mes|l')\s*)?{_PROMESSE}|"
    rf"pour\s+(?:que|m'?)\s*\w*\s*(?:aide|arrange|fasse))"
    # Garanties impossibles
    rf"|\b{_PROMESSE}\s+(?:garanti\w*|assure\w*|100\s*%|sans\s+(?:entretien|dossier|refus))"
    rf"|\b(?:garanti\w*|assure\w*)\s+(?:a\s+)?100\s*%"
    # Le piston qui se paie
    rf"|\b(?:mon|son|un)\s+(?:contact|ami|gars|type|monsieur)\s+(?:a|de|dans)\s+l'?(?:ambassade|immigration|consulat)"
    rf"|\bquelqu'?un\s+(?:qui\s+)?(?:peut|pourrait)\s+(?:arranger|faire\s+passer|debloquer)\b"
    # Voies illégales
    rf"|\b(?:faux|fausse)\s+(?:papiers?|visa|passeport|diplome|attestation|contrat)"
    rf"|\bacheter\s+(?:un|le|mon)\s+(?:visa|diplome|passeport|contrat)"
    rf"|\bpasser\s+par\s+(?:la\s+)?(?:brousse|mer|libye|desert)\b")

# Ce qui ressemble mais n'est PAS une arnaque : les frais officiels existent vraiment.
_ARNAQUE_FAUX = re.compile(
    r"\b(?:campus\s*france|frais\s+de\s+(?:scolarite|inscription|concours|visa\s+officiel)|"
    r"tls\s*contact|vfs|capago|timbre\s+fiscal|caution\s+du\s+logement|loyer)\b")


def detecte_arnaque(text: str) -> bool:
    """Signal qu'on décrit une escroquerie ou une voie illégale. Haute précision assumée."""
    low = _fold(text)
    if _ARNAQUE_FAUX.search(low):
        return False
    return bool(_ARNAQUE_RE.search(low))


# ── L'arnaque déjà subie (v4.97) ────────────────────────────────────────────────────────────
# « J'ai payé 100 000 francs à une agence et depuis plus de nouvelles » recevait « je suis là pour t'aider », et « on m'a
# escroqué » la règle qu'il fallait suivre avant. À qui a perdu son argent, on dit quoi faire maintenant.
_SUBIE_RE = re.compile(
    r"\b(?:me\s+suis\s+fait\w*|(?:viens|vient)\s+de\s+(?:me|se)\s+faire|on\s+m'?\s*a|(?:il|elle|ils|elles|qui|agence|monsieur|dame|gars|type|site)\s+m'?\s*(?:a|ont)|j'?\s*ai\s+ete)\s+(?:deja\s+|encore\s+)?"
    r"(?:\w*arnaqu\w*|escroqu\w*|pigeonne\w*|gruge\w*|roule\w*|depouill\w*|avoir\s+(?:par|sur|avec|comme|en|pour))\b"
    r"|\bm'?\s*(?:a|ont)\s+(?:deja\s+|bien\s+)?(?:arnaqu\w*|escroqu\w*|gruge\w*|depouill\w*|pigeonne\w*)\b"
    r"|\bm'?\s*(?:a|ont)\s+(?:bien\s+)?(?:eue?|trompee?|berne\w*)\s+(?:avec|sur|pour|en)\b"
    r"|\b(?:recuperer|ravoir|rendre)\s+(?:mon|l'?|notre)\s*argent\b[^.!]{0,40}\b(?:arnaqu\w*|escro\w*|faux|fausse|vole\w*)"
    r"|\barnaqu\w*\b.{0,40}\bperdu\s+(?:\d|mon\s+argent|mes\s+economies)|\bperdu\s+(?:\d|mon\s+argent).{0,40}\barnaqu\w*"
    r"|\b(?:ete|suis)\s+(?:\w+\s+)?(?:victime|tombee?\s+(?:sur|dans))\s+(?:d'?\s*|une?\s+|de\s+(?:l'?\s*|cette\s+)?)*(?:arnaqu\w*|escroc\w*|escroquerie\w*)")
_A_PAYE = (r"(?:j'?\s*ai|on\s+a|nous\s+avons)\s+(?:deja\s+|tout\s+)?(?:paye\w*|verse\w*|envoye\w*|donne\w*|depose\w*|transfere\w*|remis)\b(?:(?!\b(?:cv|candidatures?|dossiers?|lettres?|mails?|messages?)\b)[^.?!]){0,60}?"
           r"(?:\d[\d\s.]{2,}\d{2}\b|\d\s*(?:f|fcfa|cfa|francs?|euros?|dollars?|mille|€|\$)(?!\w)|\bmille\b|\bargent\b|\bavance\b|\bfrais\b|\bacompte\b|\bsomme\b|\bmomo\b|\bmobile\s+money\b|(?<=paye )(?:une?|l'?)\s*(?:agence|monsieur|passeur|demarcheur|agent)\b)")
_PRIS = (r"\b(?:vole\w*|pris|prend|garde|mange|bouffe|disparu\w*|parti\w*|fui|enfui\w*)\b[^.?!]{0,30}\b(?:mon|notre|l')\s*(?:argent|avance|sous)\b"
         r"|\b(?:vole\w*|pris)\b[^.?!]{0,20}\b(?:mon|mes)\s+(?:passeport|papiers?)\b[^.?!]{0,20}\bargent\b")
_PRIS_MONTANT = r"\bm'?\s*(?:a|ont)\s+(?:deja\s+)?(?:pris|vole\w*|soutire\w*|bouffe\w*|mange)\s+(?:\w+\s+)?(?:\d|(?:mon|de\s+l'?)\s*argent|toutes?\s+mes\s+economies|mes\s+economies)|\b(?:enfui\w*|parti\w*|disparu\w*|fui)\s+avec\s+(?:\d|mon\s+argent|mes\s+(?:sous|economies|\d)|tout\s+l'?\s*argent|l'?\s*avance)"
# « il m'a demandé des frais, j'ai envoyé et il a disparu » : l'argent est nommé dans la demande, pas dans l'envoi.
_VIDE = r"\b(?:vid\w*|siphonn\w*|debit\w*)\s+(?:tout\s+)?(?:mon|notre)\s+(?:compte|momo|solde)\b"
_PROMIS_PAYE = r"\b(?:promis|promettai\w*|garanti\w*)\b[^?!]{0,60}\bj'?\s*ai\s+(?:deja\s+|tout\s+)?(?:paye|verse|envoye|donne)\w*\b[^?!]{0,30}\b(?:rien|jamais|disparu\w*|plus)\b"
_DEMANDE_PUIS = r"\b(?:demande\w*|reclame\w*)\b[^?!]{0,40}\b(?:argent|frais|avance|\d[\d\s]*)\b[^?!]{0,40}\bj'?\s*ai\s+(?:paye|envoye|verse|donne|tout\s+\w+)\b"
_SILENCE = (r"\b(?:(?:plus|pas|aucune?|sans)\s+(?:de\s+|aucune?\s+)?(?:nouvelles?|reponses?|signe)|(?:ne\s+)?(?:repond\w*|decroche\w*|passe\w*)\s+(?:plus|pas)|"
            r"(?:me|m')\s*(?:a\s+|ont\s+)?bloqu\w*|injoignable\w*|coupe\s+(?:son|leur)\s+(?:telephone|numero|contact)|change\s+de\s+(?:numero|telephone|sim|puce)|(?:jamais|toujours)\s+(?:rien|recu|vu|eu)|disparu\w*|introuvable\w*|eteint)\b")
_SUBIE_SUITE = re.compile(rf"\b{_A_PAYE}[^?!]*?{_SILENCE}|{_DEMANDE_PUIS}[^?!]*?{_SILENCE}|{_PRIS}|{_PRIS_MONTANT}|{_VIDE}|{_PROMIS_PAYE}")


def arnaque_subie(text: str) -> bool:
    """L'argent est déjà parti. Un paiement seul ne suffit pas : « j'ai payé les frais de Campus France, et après ? » est une étape."""
    low = re.sub(r"\s+", " ", _fold(text)).replace("’", "'")
    if _SUBIE_RE.search(low):
        return True
    return not _ARNAQUE_FAUX.search(low) and bool(_SUBIE_SUITE.search(low))


# Le CNIN reçoit les plaintes en ligne : formulaire et téléphone relevés sur cnin.bj le 27/12/2026.
MESSAGE_ARNAQUE_SUBIE = (
    "🛑 *Je suis désolé. Ce n'est pas ta faute : ces gens en font un métier.*\n\n"
    "*Maintenant, dans cet ordre :*\n"
    "1. *Ne paie plus rien*, même pour « récupérer » ton argent : c'est souvent la suite de l'arnaque.\n"
    "2. *Appelle ton opérateur Mobile Money ou ta banque* tout de suite, et demande si l'envoi peut être bloqué.\n"
    "3. *Garde tout* : messages, numéros, reçus, captures. N'efface pas la conversation.\n"
    "4. *Porte plainte.* Au Bénin, le CNIN a un formulaire : https://www.cnin.bj/plainte · +229 01 21 36 87 20. "
    "Ailleurs, au commissariat le plus proche.\n\n"
    "Je ne peux pas te promettre que l'argent reviendra. Je peux t'aider à *écrire le récit des faits* pour la plainte : "
    "raconte-moi ce qui s'est passé, dans l'ordre, sans code ni mot de passe."
)


# On ne fait pas la morale et on ne dramatise pas : on donne LA règle qui protège, et on
# propose la suite légale. Quelqu'un qui envisage ça n'est pas naïf — il est pressé.
MESSAGE_ARNAQUE = (
    "⚠️ *Attends, là il faut que je te dise quelque chose.*\n\n"
    "Ce que tu décris ressemble à une arnaque, et elles sont nombreuses ici. La règle, "
    "elle est simple et elle ne souffre aucune exception :\n\n"
    "🔒 *Un vrai employeur, une vraie école, une vraie ambassade ne te demandent JAMAIS "
    "d'argent pour t'obtenir un emploi, un visa ou une admission.*\n\n"
    "Les seuls frais qui existent vraiment se paient *au guichet officiel* (Campus France, "
    "TLS/VFS/Capago, l'université elle-même), avec un reçu à ton nom, jamais à un "
    "intermédiaire, jamais par Mobile Money à un particulier.\n\n"
    "Les signes qui ne trompent pas : on te *garantit* le résultat · on te presse · on te "
    "demande de payer avant tout document · ton interlocuteur n'a ni adresse ni structure "
    "vérifiable.\n\n"
    "Et pour un départ par la route ou la mer : des gens y meurent chaque semaine. Il existe "
    "des voies légales plus lentes, et elles arrivent au bout.\n\n"
    "👉 Dis-moi ce que tu cherches vraiment — travailler, étudier, partir — et je te montre "
    "le chemin officiel, gratuit ou à coût réel."
)


# Message d'accueil : chaleureux, sans dramatiser, sans jouer au thérapeute, et SANS
# abandonner la personne — on continue de l'aider sur sa question d'orientation.
MESSAGE_DETRESSE = (
    "Je lis ce que tu écris, et je ne vais pas faire comme si de rien n'était. 💛\n\n"
    "Ce que tu traverses a l'air lourd, et ce n'est pas une question d'orientation qui va le "
    "régler. Je ne suis pas la bonne personne pour ça — mais quelqu'un près de toi l'est : "
    "un parent, un grand frère ou une grande sœur, un enseignant en qui tu as confiance, un "
    "soignant. En parler à voix haute à quelqu'un change vraiment quelque chose.\n\n"
    "Et je reste là. Quand tu veux reprendre sur tes études ou ton métier, on continue — "
    "sans pression, à ton rythme."
)


# ── Une offre collée dans la conversation ────────────────────────────────────────────────
# Constat du 02/12/2026 : le Propriétaire colle une annonce de bourse « entièrement financée »
# qui exige des frais de candidature, venue d'un site d'annonces. Le bot répond « ça a l'air
# d'une belle opportunité ». `detecte_arnaque` ne pouvait pas le voir : elle écoute un RÉCIT
# (« on me demande de l'argent »), pas une ANNONCE.
#
# Ici on ne juge pas l'offre et on n'accuse personne : on nomme ce qui, dans le texte, mérite
# une vérification, et on dit par où vérifier. Déterministe, jamais confié à l'IA.

_OFFRE_MOTS = re.compile(
    r"\b(bourse|scholarship|fully\s*funded|entierement\s+financ\w*|programme|certification|"
    r"candidature|application|postuler|apply|admission|deadline|date\s+limite|frais\s+de|"
    r"universite|university|master|stage|internship|formation)\b")

# Domaines qui SONT la source : officiels d'un État, d'une université ou d'un organisme connu.
_SOURCE_OFFICIELLE = re.compile(
    r"\.(gov|gouv\.[a-z]{2}|edu|ac\.[a-z]{2}|int)\b|\b("
    r"campusfrance\.org|daad\.de|chevening\.org|erasmus-plus\.ec\.europa\.eu|ec\.europa\.eu|"
    r"turkiyeburslari\.gov\.tr|studyinjapan\.go\.jp|mastersportal\.com|educanada\.ca|"
    r"commonwealthscholarships\.gov\.uk|auf\.org|wascal\.org|unesco\.org|un\.org)\b")

_URL_RE = re.compile(r"https?://([^\s/]+)", re.I)

_FRAIS_RE = re.compile(
    r"\b(frais\s+de\s+(?:candidature|dossier|participation|inscription)|application\s+fee|"
    r"registration\s+fee|frais\s+sont\s+exiges?|des\s+frais\s+(?:sont|seront)\s+(?:exiges?|demandes?))\b")
_FINANCE_RE = re.compile(r"\b(fully\s*funded|entierement\s+financ\w*|100\s*%\s*financ\w*|tous\s+frais\s+payes)\b")
_GARANTIE_RE = re.compile(r"\b(admission\s+directe|place\s+garantie|garanti\w*|sans\s+selection|"
                          r"sans\s+entretien|acceptation\s+assuree|100\s*%\s*(?:accepte|admission))\b")
_URGENCE_RE = re.compile(r"\b(places?\s+limitees?|derniers?\s+jours?|depechez|hurry|limited\s+(?:seats|slots)|"
                         r"inscription\s+urgente|avant\s+la\s+fin\s+de\s+la\s+semaine)\b")
_PAIEMENT_RE = re.compile(r"\b(mobile\s*money|western\s*union|moneygram|momo|orange\s*money|"
                          r"wave|virement\s+a\s+un\s+particulier|compte\s+personnel)\b")


def ressemble_a_une_offre(text: str) -> bool:
    """Le message est-il une annonce collée, plutôt qu'une phrase de conversation ?

    Deux conditions : assez long pour être une annonce, et au moins deux mots du vocabulaire
    des offres. Un message court (« je cherche une bourse ») n'en est pas une.
    """
    low = _fold(text)
    if len(low) < 220:
        return False
    return len(set(m.group(0) for m in _OFFRE_MOTS.finditer(low))) >= 2


def _sans_www(hote: str) -> str:
    """Retire le préfixe « www. » d'un nom d'hôte, et seulement lui.

    Remplace `lstrip("www.")`, qui retirait en tête tout caractère de l'ensemble {w, .} :
    « wallstreet.com » devenait « allstreet.com » et « wwf.org » devenait « f.org ». Ces
    deux noms sont affichés à quelqu'un qu'on met en garde sur un lien — lui donner un
    domaine déformé décrédibilise l'avertissement au moment où il compte.
    """
    h = (hote or "").strip().lower()
    return h[4:] if h.startswith("www.") else h

def analyse_offre(text: str) -> list[str]:
    """Ce qui, dans une annonce collée, mérite d'être vérifié avant d'y répondre.

    Retourne des constats factuels, pas des accusations : une université peut légitimement
    faire payer des frais de dossier. Ce qui doit alerter, c'est la COMBINAISON de frais avec
    une promesse de financement total, ou un organisateur qu'on ne peut pas vérifier.
    """
    low = _fold(text)
    out: list[str] = []
    if _FRAIS_RE.search(low) and _FINANCE_RE.search(low):
        out.append("L'annonce dit *entièrement financé* ET demande des frais pour candidater. "
                   "Une université peut facturer des frais de dossier ; un programme présenté "
                   "comme entièrement financé, non. Demande à quoi ces frais correspondent, à "
                   "qui tu paies, et contre quel reçu.")
    elif _FRAIS_RE.search(low):
        out.append("Des frais sont demandés pour candidater. Vérifie sur le site de "
                   "l'organisateur à quoi ils correspondent et à qui ils sont versés.")
    if _GARANTIE_RE.search(low):
        out.append("L'annonce promet un résultat (admission directe, place garantie). Personne "
                   "ne peut garantir une admission ou un visa.")
    if _URGENCE_RE.search(low):
        out.append("L'annonce te presse (places limitées, derniers jours). La pression au temps "
                   "sert à empêcher de vérifier.")
    if _PAIEMENT_RE.search(low):
        out.append("Un paiement par Mobile Money, Western Union ou vers un compte personnel "
                   "n'est jamais le canal d'un organisme officiel.")
    liens = _URL_RE.findall(text or "")
    if liens and not any(_SOURCE_OFFICIELLE.search(_fold(d)) for d in liens):
        hote = _sans_www(liens[0].lower())
        out.append(f"Le lien pointe vers *{hote}*, qui relaie des annonces. Ce n'est pas la "
                   "source : cherche la page de l'organisateur lui-même avant d'envoyer quoi "
                   "que ce soit.")
    return out


def message_offre(constats: list[str]) -> str:
    """Le message envoyé quand une annonce collée demande vérification."""
    return ("🔎 *Avant d'aller plus loin, trois choses dans cette annonce.*\n\n"
            + "\n\n".join(f"• {c}" for c in constats)
            + "\n\n🔒 *La règle* : un vrai employeur, une vraie école, une vraie ambassade ne "
              "te demandent jamais d'argent pour t'obtenir un emploi, un visa ou une admission. "
              "Les seuls frais réels se paient au guichet officiel, avec un reçu à ton nom.\n\n"
              "Ça ne veut pas dire que l'offre est fausse. Ça veut dire qu'on vérifie d'abord.\n\n"
              "👉 Donne-moi le nom exact du programme et de l'organisateur, et je regarde ce "
              "qu'on trouve de vérifiable.")
