"""Accueillir quelqu'un selon CE QU'IL EST : retenir ce qu'il dit, choisir la question suivante.

Module PUR (aucun réseau, aucun LLM, aucune écriture de session) : il décide, main.py exécute.
Même découpage que routage.py et orientation.py.

POURQUOI (24/12/2026, demande du Propriétaire : « que l'onboarding soit différent pour chacun »).
Le même message accueillait une lycéenne, un soudeur et un comptable de dix ans d'expérience,
et rien de ce qu'ils disaient avant d'envoyer un CV n'était retenu : « je suis infirmière à
Parakou » repartait sans trace, et la réponse suivante réclamait un document. Trois règles ici :
  · on ne redemande jamais ce qui a été dit, et jamais deux fois la même question ;
  · la question suivante dépend de la situation, pas d'une liste ;
  · trois questions au plus, puis on travaille avec ce qu'on a.

Tout est déterministe : ce qu'on retient est ce que la personne a écrit, jamais une déduction
du modèle, et une réponse courte ne coûte aucun appel.
"""
from __future__ import annotations

import re

import orientation as ori
import pertinence
import sources_officielles as so
from langage import au_propre

plie = so.plie

QUESTIONS_MAX = 3

# ── 1. Lire ─────────────────────────────────────────────────────────────────────────────────
# Une négation retire ce qu'elle nie (« je ne veux pas étudier » n'est pas un projet d'études).
_NIE = re.compile(r"\b(?:je\s+)?(?:ne\s+|n')?(?:veux|cherche|souhaite|compte|voudrais)\s+(?:plus|pas)\b[^.,;!?]*")

_VEUT = (r"(?:cherche\w*|recherche|veux|voudrais|veut|souhait\w*|aimerai\w*|besoin|trouver?|need|want|looking\s+for|postuler|vise|"
         r"envie|espere|interesse\w*|disponible)")
_UNE_ALTERNANCE = r"alternan(?:ce|te?)s?|contrats?\s+(?:d'apprentissage|pro|de\s+professionnalisation)"
_MOTS_OBJECTIF = (
    ("bourse", r"bourses?|scholarships?|fellowships?"),
    ("alternance", _UNE_ALTERNANCE),
    ("stage", r"stages?|stagiaire|internships?|apprentissage"),
    ("financement", r"(?:financement|financer|subvention|investisseur|pret)s?"),
    ("formation", r"formations?|former|apprendre|cours|certifications?|mooc"),
    ("étudier", r"etudes|etudier|universite|inscription|master|licence|doctorat|bts|ecole"),
    ("emploi", r"emplois?|travail|travailler|boulot|jobs?|taff?|postes?|embauche|cdi|cdd|bosser|"
               r"contrats?|opportunites?\s+(?:professionnelles?|d'emplois?|de\s+travail)"),
)
# Dits sans verbe, ces mots suffisent : personne ne les emploie pour parler d'autre chose.
_SEUL = {"emploi": r"chomage|chomeu\w+|sans emploi|du travail|un emploi|offres? d'emploi|un boulot|un job|taff?|"
                  r"postes? d(?:e\b|')",
         "stage": r"un stage|des stages", "alternance": rf"(?:une?|en|des) (?:{_UNE_ALTERNANCE})", "bourse": r"bourses?|fellowships?",
         "formation": r"une formation|me former",
         "financement": r"(?:argent|fonds|capital|credit)\s+pour\s+(?:lancer|ouvrir|demarrer|creer|agrandir|monter|"
                        r"(?:mon|ma|notre|un|une)\s+(?:commerce|projet|entreprise|business|boutique|atelier|activite))"}
DES_POSTES = ("emploi", "stage", "alternance")          # ce qu'on obtient d'un employeur : un métier, un lieu, un CV
_RE_OBJECTIF = [(cle, re.compile(rf"\b{_VEUT}\b[^.?!]{{0,45}}\b(?:{mots})\b"), re.compile(rf"\b(?:{mots})\b"),
                 re.compile(rf"\b(?:{_SEUL[cle]})\b") if cle in _SEUL else None)
                for cle, mots in _MOTS_OBJECTIF]
# « j'ai fait un stage en banque » raconte, « je cherche un stage » demande.
_RECIT = re.compile(r"\bj'?ai\s+(?:deja\s+)?(?:fait|eu|effectue\w*|termine\w*|fini|quitte\w*|perdu)\b")
# « Stage génie électrique » : une demande tapée comme dans un moteur de recherche.
_EN_TETE = re.compile(r"^(?:(?:bonjour|bonsoir|salut)\W+)?(?:c'est\s+pour\s+(?:une?\s+)?|(?:offres?|demande)\s+d[e']\s*|"
                      r"(?:y\s+a-t-il|il\s+y\s+a|(?:tu\s+as|vous\s+avez|avez-vous|as-tu))\s+(?:des?|une?)\s+)?"
                      r"(stage|emploi|job|poste|bourse|alternance|formation(?=s?\s+(?:gratuites?\s+)?(?:en|de|d')\b))s?\b(?!\s+(?:du|a(?!\s+distance))\b)")
# « J'ai un poste de caissière » dit ce qu'on a, pas ce qu'on cherche.
_A_DEJA = re.compile(r"\bj'?ai\s+(?:deja\s+)?(?:un|mon)\s+(?:poste|emploi|travail|boulot|job)\b")
_PARTIR = re.compile(r"\b(?:partir|quitter\s+(?:le\s+pays|ici)|voyager|immigrer|m'?expatrier|"
                     r"(?:a|vers)\s+l'?etranger|autre\s+pays|ailleurs)\b")
_DISTANCE = re.compile(r"\b(?:teletravail|a\s+distance|en\s+ligne|remote|freelance)\b")

_SITUATIONS = (   # la première qui répond l'emporte : du plus précis au plus général
    ("reconversion", re.compile(r"\breconver\w+|\bchanger\s+de\s+(?:metier|domaine|voie|carriere|boulot|travail)|\b(?:veux|voudrais|aimerais)\s+(?:tout\s+)?changer\b|"
                                r"\bme\s+reorient\w+")),
    ("projet", re.compile(r"\b(?:mon|un|notre|ma|une)\s+(?:(?:petite?|propre|micro)\s+)?(?:entreprise|business|startup|boutique|commerce|"
                          r"atelier|cooperative)\b|\b(?:mon|un|notre)\s+projet\b|\bentrepren(?:dre|eur|euse)\b|"
                          r"\bme\s+(?:lancer\s+dans|(?:lancer|mettre)\s+a\s+mon\s+compte)\b|"
                          # « ouvrir une ferme », « monter mon salon » : le projet se nomme rarement « projet ».
                          r"\b(?:ouvrir|monter|creer|demarrer|agrandir)\s+(?:un|une|mon|ma|notre)\s+(?:petite?\s+)?"
                          r"(?:ferme|salon|restaurant|maquis|garage|magasin|ecole|creche|cabinet|studio|agence|boulangerie|"
                          r"pharmacie|poulailler|elevage|plantation|usine|atelier|kiosque|bar|hotel|societe)\b")),
    ("sans_emploi", re.compile(r"\bchomage\b|\bchomeu\w+|\bsans\s+(?:emploi|travail|boulot)\b|"
                               r"\bperd(?:u|re)\s+(?:mon|ma)\s+(?:travail|emploi|poste|boulot|job|place)\b|"
                               r"\b(?:ai|a)\s+(?:pas|plus|aucun)\s+(?:de\s+|d')?(?:travail|emploi|boulot|job)\b|\bete\s+(?:licenciee?|viree?)\b|"
                               r"\btrouve\s+pas\s+d(?:e\s+|')(?:travail|emploi|boulot|job)\b")),
    # Sans accents, « terminé » et « termine » s'écrivent pareil : le verbe au présent passe avant.
    ("etudiant", re.compile(r"\bje\s+(?:termine|finis|prepare)\s+(?:mes|mon|ma|la|le|un|une)\s+(?:etudes|master|licence|bts|dut|these|doctorat)\b")),
    ("diplome", re.compile(r"\b(?:fini|termine|acheve)\s+(?:mes|mon|ma|la|le|les)\s+(?:etudes|master|licence|bts|"
                           r"formation|cursus|soutenance)\b|\bjeune\s+diplome\w*|\bfraichement\s+diplome\w*|"
                           r"\bje\s+suis\s+(?:diplome\w*|titulaire)\b|"
                           r"\bj'?ai\s+(?:eu\s+|obtenu\s+|fait\s+)?(?:un|une|mon|ma|la|le)\s+(?:licence|master|bts|dut|doctorat|diplome)\b")),
    ("bachelier", re.compile(r"\b(?:j'?ai|je\s+viens\s+d'?avoir)\s+(?:eu\s+|obtenu\s+)?(?:mon|le)\s+bac\b|"
                             r"\bj'?ai\s+un\s+bac\b|\b(?:a\s+eu|a\s+obtenu|vient\s+d'?avoir)\s+(?:son|le)\s+bac\b|"
                             r"\bapres\s+(?:le|mon)\s+bac\b|\bbacheli\w+")),
    ("etudiant", re.compile(r"\betudiante?\b|\b(?:en|je\s+fais\s+(?:un|une)?)\s*(?:l[123]|m[12]|licence|master|bts|dut|doctorat|these)\b|"
                            r"^(?:l[123]|m[12]|(?:licence|master|bts)\s*[123])\b|\ba\s+(?:la\s+fac|l'uac|l'universite)\b")),
    ("arret", re.compile(r"\b(?:arrete|abandonne|quitte)\s+(?:l'ecole|les\s+etudes|les\s+cours|la\s+fac|le\s+lycee|le\s+college)\b")),
    ("en_poste", re.compile(r"\bj'?ai\s+(?:deja\s+)?(?:un|mon)\s+(?:poste|emploi|travail|boulot|job)\b|\bje\s+(?:travaille|bosse|suis\s+(?:employe\w*|salarie\w*|fonctionnaire|en\s+poste))\b|"
                            r"\bans\s+d'?experience\b|\bmon\s+(?:poste|employeur|patron)\b")),
)
# Métiers appris en atelier ou sur le terrain : on ne leur demande ni diplôme ni CV d'abord.
_ATELIER = re.compile(r"\b(?:macon|soudeu|menuisi|mecanicien|electricien|plombi|frigoriste|coutur|coiff|estheti|"
                      r"agricult|eleveu|maraich|pecheu|chauffeur|conducteur|cuisin|patissi|boulang|artisan|"
                      r"carrel|ferraill|peintre|vulcanis|tapissi|tisserand|bijouti|photograph|menag|gardien|zem|taxi|tresse|maquill)\w*")

# Un métier que le lexique ne connaît pas se reconnaît à sa place dans la phrase : « stage en X »,
# « poste de X », « troisième année de X ». Le lexique seul ratait la géographie et la caisse.
_MOT = r"[a-z][a-z'-]*[a-z]"
_SUITE_DE = re.compile(
    r"\b(?:stages?|emplois?|postes?|jobs?|boulots?|travail|travailler|travaille|formations?|former|reconvertir|reorienter|licence|master|bts|dut|"
    r"doctorat|these|diplome|etudes?|etudier|annee|cours|bac\s+pro|cap|specialite)\s+"
    r"(?:(?:academique|professionnel|pratique|gratuit|remunere)\w*\s+)?(?:en|de|d'|dans|comme|du|in)\s*"
    r"(?:(?:la|le|les|une?|domaine|secteur|metiers?|du|de|des)\s+|l'|d')*"
    rf"({_MOT}(?:\s+{_MOT}){{0,5}})")
_APPRENDRE = re.compile(rf"\b(?:(?:apprendre|devenir)\s+|bourses?\s+en\s+|je\s+fais\s+(?=de\s+la|du|de\s+l'))"
                        rf"(?:(?:la|le|les|une?|du|de)\s+|l')*({_MOT}(?:\s+{_MOT}){{0,4}})")
_JE_SUIS = re.compile(rf"\bje\s+suis\s+(?:une?\s+)?((?:{_MOT}\s+)?\w+(?:eur|euse|rice|ier|iere|iste|logue|cien|cienne)(?:\s+{_MOT}){{0,4}})")
_EN_TETE_SUJET = re.compile(rf"^(?:je\s+)?(?:re)?(?:cherche\s+)?(?:un\s+|une\s+)?(?:stage|emploi|job|poste|bourse)s?\s+"
                            rf"(?:(?:academique|professionnel)\w*\s+)?({_MOT}(?:\s+{_MOT}){{0,4}})")
_COUPE = re.compile(r"\s*\b(?:a|au|aux|en|pour|avec|depuis|qui|que|mais|ou|dans|car|svp|stp|si|sans|sauf|hors|hormis|sur|par|je|j'\w*|il|elle|on|"
                    r"gratuit\w*|urgent|ici|freelance|merci|afin|comme|cette|ce|chez|parce|puis|est|c'est|for|at|"
                    r"et\s+(?:je|j'\w*|il|elle|on|c'est)|and\s+i)\b.*$")
_PAS_UN_METIER = frozenset("""stable temps nuit jour ligne qualite bien mieux bon bonne etudiant etudiante vie reve choix paye
remunere salaire cote tout tous toute quoi quelque chose mon ma mes ton ta autre autres nouveau nouvelle decent direct rapide
fin debut ans mois petit petite petits petites grand grande grands grandes gros grosse vrai vraie meilleur meilleure premier premiere dernier derniere seul seule serieux plus moins etre avoir faire
superieur superieure superieures scolaire universitaire professionnel master licence doctorat bts dut cap bac cours
comment recherches riche celebre heureux utile independant autonome responsabilite responsabilites excellence bureau base
complete complet completes ete metier metiers vacances fonction confiance reference terrain urgence maison domicile place
pays etranger ville village gens monde personnes travailler aider gagner vivre savoir pouvoir parler aller partir
classe ecole college lycee fac inscription particulier regulier mineur majeur entier long longue haut haute langue
quelqu'un equipe groupe suite preference general generale entreprise societe boite structure
vite rapide rapidement urgent urgemment asap manuel manuelle honnete simple facile normal public publique prive privee""".split())


def _sujet_libre(p: str) -> str:
    """Le métier dit hors lexique, dans la forme sans accents. "" au moindre doute."""
    for motif in (_SUITE_DE, _APPRENDRE, _JE_SUIS, _EN_TETE_SUJET):
        for m in motif.finditer(p):
            dit = re.sub(r"^(?:[dl]')+", "", _COUPE.sub("", m.group(1))).strip(" '-")
            mots = dit.split()
            while mots and (so.pays_dans(mots[-1], phrase=False) or mots[-1] in ("de", "d", "du", "des", "la", "le", "et", "les")):
                mots.pop()
            utiles = [w for w in mots if w not in pertinence._VIDES]
            if not utiles or len(" ".join(mots)) < 3 or utiles[0] in _PAS_UN_METIER or (utiles[0] in pertinence._GENERIQUES and utiles[0] != "gestion") \
                    or so.pays_dans(" ".join(mots), phrase=False):
                continue
            return " ".join(mots[:5])
    return ""


_FIN_CLAUSE = r"(?:(?!\s+(?:mais|je|j'|plutot)\b)[^,.;!?\n])*"
_REFUS_METIER = re.compile(r"\b(?:(?:veux|voudrais|souhaite|aime|aimerais|suis)\s+(?:pas|plus|jamais)|(?:pas|plus|jamais)\s+(?:envie|question|interesse\w*)|"
                           r"ai\s+(?:pas|jamais)\s+(?:fait|appris|etudie|travaille))\b(?!\s+qu')" + _FIN_CLAUSE)
_VOULU_PAR_D_AUTRES = re.compile(r"\b(?:mes\s+parents|mon\s+(?:pere|oncle|mari|frere|tuteur)|ma\s+(?:mere|famille|tante|soeur|femme)|ils?|elles?|on)\s+"
                                 r"(?:(?:veu(?:t|lent)|voudrai(?:t|ent)|prefere\w*)\s+que\s+(?:je\b|j')|(?:me|m')\s*(?:pousse|demand|oblige|force|impose)\w*\s+(?:a|de|d')\b)" + _FIN_CLAUSE)
# « je suis comptable, je veux passer à la data » : la cible vient APRÈS le mot du changement.
_CHANGEMENT = re.compile(r"\b(?:changer|reconver\w+|reorient\w+|quitter|passer\s+(?:a|dans)|devenir|me\s+lancer|"
                         r"mais\s+(?:maintenant\s+)?(?:je\s+(?:veux|voudrais|prefere|cherche)|j'aimerais))\b")


def _sans_refus(texte: str, p: str) -> tuple:
    """(texte, p) moins ce que la personne refuse ou que d'autres veulent pour elle."""
    texte = re.sub(r"\s+", " ", texte).strip()
    for motif in (_REFUS_METIER, _VOULU_PAR_D_AUTRES):
        for m in list(motif.finditer(p)):
            if len(texte) != len(p):
                return "", ""
            texte, p = (x[:m.start()] + "|" * (m.end() - m.start()) + x[m.end():] for x in (texte, p))
    return texte, p


def _domaine(texte: str, p: str) -> str:
    """Le lexique d'abord ; la phrase le complète (« banque finance ») ou le remplace."""
    if "banque mondiale" in p:               # l'institution, pas le métier
        return ""
    # Un métier refusé, ou voulu par d'autres, n'est pas une cible : « non je ne veux pas être
    # médecin » lançait la recherche sur « médecin ».
    texte, p = _sans_refus(texte, p)
    masque = so.sans_lieux(p, "|")
    p = masque if len(masque) == len(p) else p
    # « livreur ou gardien », « jardinage, ménage, cuisine » : on garde tout, pas seulement le dernier.
    if re.search(r"\bou\b", p) or ("," in p and len(p.split()) <= 6):
        dits = [d for d in (pertinence.sujet(b) for b in re.split(r"\s+(?:ou bien|ou)\s+|\s*[,/]\s*", texte)) if d]
        if len(set(dits)) >= 2:
            return ", ".join(dict.fromkeys(dits[:3]))
    connu, libre = pertinence.sujet(texte), _sujet_libre(p)
    connu = re.sub(r"\s+et$", "", connu)      # « mode et » est un terme du lexique, pas une réponse
    if connu and plie(connu) not in libre:
        return connu
    if not libre:
        return connu
    # Rendre ses accents à la personne : même longueur, même position.
    brut = re.sub(r"\s+", " ", texte).strip()
    i = p.find(libre)
    return (brut[i:i + len(libre)] if len(brut) == len(p) and i >= 0 else libre).lower()


# Réponses courtes à « qu'est-ce qui t'aiderait ? », avec les mots que nos questions proposent.
_REPONSE_OBJECTIF = (
    ("orientation", re.compile(r"\b(?:y\s+voir\s+clair|la\s+suite|changer|orienter|orientation)\b")),
    ("étudier", re.compile(r"\b(?:continuer|poursuivre|au\s+pays)\b")),
    ("formation", re.compile(r"\b(?:apprendre|metier\s+plus\s+vite|monter\s+en\s+niveau)\b")),
    ("emploi", re.compile(r"\b(?:poste|autre\s+pays|ailleurs)\b")),
)
_ICI = re.compile(r"\b(?:ici|sur\s+place|chez\s+moi|au\s+pays|mon\s+pays|la\s+ou\s+je\s+suis|local\w*)\b")
_NIVEAU_VISE = re.compile(r"\b(licence|master|doctorat|bts)\b")
_NIVEAU_ACQUIS = re.compile(r"\b(?:titulaire|j'ai|je\s+suis\s+en|diplome\w*|fini|finis|termine|obtenu|valide|apres|avec)\b(?:\s+(?:un|une|mon|ma|le|la|d'un|d'une|en|de|du|eu|deja))*\s*$")
_NIVEAU_SEUL = re.compile(r"^(?:(?:un|en|le|plutot|non|c'est)\s+)*(licence|master|doctorat|bts)(?:\s*,?\s*(?:pas|non)\s+(?:une?\s+|la\s+)?\w+)?\W*$")
_ZONE = so.RE_ZONE
_CHOSE_A = re.compile(r"\b(?:logement|loger|chambre|appartement|studio|colocation|universites?|ecoles?|facs?|visa|billet|vol|budget|cout\s+de\s+la\s+vie)\b")
# « licence en droit » répond « droit » à la question du domaine ; « la gestion de paie » se garde entier.
_DEVANT = re.compile(r"^(?:(?:i\s+am|i'm|as|an?|the|dans|en|le|la|les|du|de|des|un|une|au|aux|plutôt|plutot|licence|master|bts|doctorat|"
                     r"[123]|domaine|secteur)\s+|[ld]['’])+", re.I)
_SANS_AVIS = re.compile(r"\b(?:peu\s+importe|n'importe|nimporte|partout|tous?|toutes?|aucune?\s+idee|"
                        r"(?:je\s+)?(?:ne\s+)?sais\s+pas|jsp|pas\s+encore)\b")
# Ici on salue avec un titre : « bjr le vieux », « bonsoir mon frère ». Ce n'est pas un proche dont on parle.
_APPEL = (r"(?:(?:mon|ma|le|la|les|mes|cher\w*)\s+)?(?:nexmove|monsieur|madame|mr|mme|chef\w*|boss|patronn?e?|frere\w*|frangin|freres|"
          r"soeur|fils|fille|vieux|vieille|grand|tonton|tantie|tanti|doyen|ami|amie|amis|famille|champion|gars|docteur|prof|cher\w*)")
_SALUT = re.compile(r"^(?:bonj\w{0,4}|bjour|bnj\w*|bonso\w{0,3}|salut\w?|salam\w*|hello|helo|hi|hey|coucou|cc|yo|slt|slm|bjr|bsr|akwaba|"
                    rf"bonne\s+annee)(?:\s+(?:a\s+(?:toi|tous|vous)|{_APPEL}|(?:comment\s+)?(?:ca|tu|vous)\s+(?:va|vas|allez)(?:\s+bien)?))*\W*$")


_MERCI = re.compile(r"^(?:ok\s+|oh\s+|d'accord\s+)?(?:merci|thanks?|thank\s+you)\b(.*)$")
# Ce qui peut suivre un merci sans rien demander. Tout le reste est une demande précédée d'une politesse.
_MERCI_SUITE = re.compile(rf"^(?:\s+(?:beaucoup|bien|infiniment|a\s+(?:toi|vous)|bcp|vraiment|encore|pour\s+(?:tout|ca|cela|(?:ton|votre|l')\s*\w+|"
                          rf"les\s+\w+)|{_APPEL}|(?:que\s+)?dieu\s+(?:te|vous)\s+\w+|so\s+much|very\s+much|you))*\W*$")


def est_un_merci(texte: str) -> bool:
    m = _MERCI.match(re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", plie(texte))).strip())
    return bool(m and _MERCI_SUITE.match(m.group(1)))


def est_un_salut(texte: str) -> bool:
    """« Bonjour », « cc NexMove 👋 » : la personne ouvre la porte, elle ne demande encore rien."""
    return bool(_SALUT.match(re.sub(r"[^\w\s']", " ", plie(texte)).strip()))


def _objectif(p: str, reponse: bool) -> str:
    if (m := _EN_TETE.match(p)) and not reponse:
        return {"job": "emploi", "poste": "emploi"}.get(m.group(1), m.group(1))
    p = _A_DEJA.sub(" ", _NIE.sub(" ", p))
    for cle, voulu, nu, seul in _RE_OBJECTIF:
        if voulu.search(p) or (seul and seul.search(p) and not _RECIT.search(p)) or (reponse and nu.search(p)):
            return cle
    if ori.is_orientation_query(p) or re.search(r"\bconseils?\s+(?:pour|sur)\s+(?:mon\s+avenir|ma\s+carriere|mes\s+etudes)\b", p):
        return "orientation"
    if reponse:
        return next((cle for cle, r in _REPONSE_OBJECTIF if r.search(p)), "")
    return "emploi" if re.search(r"\b(?:teletravail|freelance)\b", p) else ""


def lire(texte: str, attend: str = "", lexique=frozenset()) -> dict:
    """Ce que la personne vient de dire d'elle. Clés absentes = rien dit.

    `attend` : la question qu'on venait de poser. Elle change la lecture d'une réponse courte,
    « comptabilité » ou « un emploi » n'ayant de verbe pour personne.
    `lexique` : métiers et domaines d'un seul mot connus de main.py, en repli.
    """
    texte = au_propre(texte)
    p = plie(texte)
    out: dict = {}
    if not p or p.startswith("/"):
        return out
    court = len(p.split()) <= 8

    tiers = re.match(r"(?:il|elle|c'est|ce\s+serait)\b", p) is not None
    s = ori.detect_situation(texte)
    if s.get("serie"):
        out["serie"] = s["serie"]
    niveau = s.get("niveau") or ""
    situation = {"collège / BEPC": "college", "lycée": "lycee", "bachelier": "bachelier",
                 "études interrompues": "arret"}.get(niveau, "")
    if situation == "college" and not re.search(r"\b(?:en|suis|classe)\b", p):
        situation = ""                       # « brevet », « 3e » isolés ne disent pas où l'on en est
    if not situation:
        situation = next((cle for cle, r in _SITUATIONS if r.search(p)), "")
    if not situation and niveau.startswith("étudiant"):
        situation = "etudiant"
    if niveau and situation in ("college", "lycee", "bachelier", "etudiant"):
        out["niveau"] = niveau

    domaine = _domaine(texte, p)
    # « je suis banquier et je veux passer à la data » : deux métiers, de part et d'autre du mot du
    # changement. Le second est la cible. Un étudiant qui veut devenir avocat ne se reconvertit pas.
    if situation in ("", "en_poste", "sans_emploi", "diplome") and (m := _CHANGEMENT.search(p)) and re.search(r"\bje\s+(?:suis|travaille|bosse)\b", p[:m.start()]):
        avant, apres = pertinence.sujet(p[:m.start()]), _domaine(p[m.start():], p[m.start():])
        if avant and apres and plie(avant) != plie(apres):
            situation, domaine = "reconversion", apres
    if situation == "reconversion" and domaine and (m := _CHANGEMENT.search(p)) and plie(domaine) in p[:m.start()]:
        apres = _domaine(p[m.start():], p[m.start():])
        domaine = apres if apres and apres != plie(domaine) else "-"      # « - » : dit, mais pas une cible
    if not domaine:
        domaine = next((m for m in re.findall(r"[\w-]{4,}", _sans_refus(texte, p)[0].lower())
                        if plie(m) in lexique and not any(nu.search(plie(m)) for _, _, nu, _ in _RE_OBJECTIF)), "")
    if domaine == "-":
        domaine = ""
    if domaine:
        out["domaine"] = domaine
        if not situation and re.search(r"\b(?:je\s+suis(?!\s+a\b)|moi\s+c'?est|je\s+fais)\b", p):
            situation = "metier" if _ATELIER.search(p) else "pro"
    if situation in ("", "en_poste") and _ATELIER.search(p) and not re.search(r"\b(?:apprendre|devenir)\b", p):
        situation = "metier"
    if situation:
        out["situation"] = situation

    vises, nommes = so.destinations(texte), so.pays_dans(texte) or so.pays_dans(texte, phrase=False)
    if ecartes := [x for x in so.ecartes(texte) if x not in vises]:
        out["sans_pays"] = ecartes           # « non, oublie le Maroc »
        nommes = [x for x in nommes if x not in ecartes]
    vit = [x for x in nommes if x not in vises]
    if la := [x for x in so.chez_soi(texte) if x in vises]:          # « infirmière à Parakou » dit où l'on est, pas où l'on va
        vit, vises = vit + la, [x for x in vises if x not in la]
    # « logement à Lyon », « université à Dakar » : on cherche quelque chose là-bas, on n'y vit pas.
    if vit and not (_CHOSE_A.search(p) and not so.JE_SUIS_A.search(p)):
        out["vit"] = vit[0]
    if villes := so.villes_dans(texte, vises or [out.get("vit")]):
        out["villes"] = villes[:2]           # « plutôt à Lyon » cherchait dans toute la France
    if vises:
        out["pays"] = vises[:4]
    elif not vit and (attend == "pays" or court) and (m := _ZONE.search(p)) and "banque africaine" not in p:
        # « Europe » répond à « un pays en tête ? »
        out["zone"] = m.group(0).upper() if m.group(0) in ("cedeao", "uemoa") else re.sub(
            r"\b(?=[aeno](?:frique|urope|sie|merique|uest|ord|st\b))\w", lambda x: x.group(0).upper(), m.group(0)).replace("Ame", "Amé")

    # À « où en es-tu ? », « un emploi » répond ; « étudiante en licence » dit où l'on en est.
    objectif = _objectif(p, reponse=court and (attend == "objectif" or (
        attend == "situation" and not situation and len(p.split()) <= 3)))
    if "campus france" in p:                 # la plateforme dit à elle seule le but et le pays
        objectif, vises = objectif or "étudier", vises or ["fr"]
        out["pays"] = vises[:4]
    if not objectif and (situation == "sans_emploi" or (attend == "objectif" and court and _DISTANCE.search(p))):
        objectif = "emploi"                  # « à distance », en réponse à « tu cherches quoi ? »
    if objectif:
        out["objectif"] = objectif
    # « titulaire d'un master, je cherche une bourse de doctorat » vise le doctorat.
    vise = next((m.group(1) for m in _NIVEAU_VISE.finditer(p) if not _NIVEAU_ACQUIS.search(p[:m.start()])), "")
    if vise and objectif in ("bourse", "étudier"):
        out["vise"] = vise
    elif m := _NIVEAU_SEUL.match(p):         # « master, non licence »
        out["vise"] = m.group(1)
    if _PARTIR.search(p):
        out["partir"] = True
    if _DISTANCE.search(p):
        out["distance"] = True

    if re.search(r"\bn'?importe\s+(?:quel\s+pays|ou)\b|\bpeu\s+importe\s+(?:le\s+)?pays\b|\btous\s+les\s+pays\b|\bany\s+country\b", p):
        out["sans_avis"] = "pays"            # vaut réponse, même si la question date d'un peu plus haut
    # Une réponse courte à une question précise vaut réponse, même hors lexique.
    if attend and court and "?" not in texte and not est_un_salut(texte):
        if _SANS_AVIS.search(p) or (attend == "pays" and _ICI.search(p) and not vises and not vit):
            out["sans_avis"] = attend
        elif attend in ("domaine", "acquis") and not tiers and not re.search(rf"\bje\b|\bj'|\b{_VEUT}\b", p) and not (vises or vit):
            dit = _DEVANT.sub("", re.sub(r"\s+", " ", so.retire_lieux(texte)).strip(" .!"))[:60]
            dit = domaine if ", " in domaine else dit      # « magasinier ou gardien » : les deux, déjà lus
            if len(dit) >= 3 and plie(dit) not in ("merci", "oui", "non", "ok", "d'accord") and not any(nu.fullmatch(plie(dit)) for _, _, nu, _ in _RE_OBJECTIF):
                out["domaine"] = dit
            if m := _NIVEAU_VISE.search(p):
                out["vise"] = m.group(1)
    return out


def fusionner(faits: dict, nouveaux: dict) -> dict:
    """Le dernier mot l'emporte : quelqu'un qui précise ou change d'avis a raison."""
    out = dict(faits or {})
    for k, v in (nouveaux or {}).items():
        if k == "sans_avis":
            out["sans_avis"] = sorted({*out.get("sans_avis", []), v})
            if v == "pays":                  # « n'importe quel pays » lève le pays d'avant
                out.pop("pays", None); out.pop("zone", None)
        elif k in ("pays", "zone"):          # le dernier lieu dit remplace l'autre
            out.pop("zone" if k == "pays" else "pays", None)
            if not nouveaux.get("villes"):
                out.pop("villes", None)
            out[k] = v
        elif k == "sans_pays":
            out["pays"] = [x for x in out.get("pays", []) if x not in v]
            if not out["pays"]:
                del out["pays"]
        elif k == "partir" and out.get("pays") == [out.get("vit")] and not nouveaux.get("pays"):
            out.pop("pays"); out[k] = v      # « ailleurs » annule « ici »
        elif k == "situation" and v in ("pro", "metier") and out.get(k):
            continue                         # « je suis comptable » précise un chômeur, ne l'embauche pas
        else:
            out[k] = v
    return out


# ── 2. Choisir la question ──────────────────────────────────────────────────────────────────
_Q_SITUATION = "Où en es-tu en ce moment\u00a0: études, travail, ou entre les deux\u00a0? Et qu'est-ce que tu aimerais obtenir\u00a0?"
_Q_TIERS = "Parle-moi de cette personne\u00a0: où en est-elle (classe, diplôme ou métier), et qu'est-ce qu'elle cherche\u00a0?"
_Q_GOUTS = ("On peut partir de toi\u00a0: qu'est-ce que tu fais bien, ou qu'est-ce qui te plaît, même sans rapport avec un métier\u00a0?\n"
            "_Si tu préfères des questions toutes prêtes\u00a0: /testorientation, six questions, deux minutes._")
_Q_ACQUIS = ("Qu'est-ce que tu as déjà fait, même sans diplôme et même un peu\u00a0: vente, livraison, ménage, garde, "
             "cuisine, chantier, saisie\u00a0? Je chercherai de ce côté-là.")
_Q_OU = "Tu as un pays en tête, ou je regarde large\u00a0?"
_Q_OBJECTIF = {
    "etudiant": "Qu'est-ce qui t'aiderait le plus maintenant\u00a0: un stage, une bourse pour continuer, ou y voir clair sur la suite\u00a0?",
    "bachelier": "Tu veux continuer au pays, partir étudier ailleurs, ou apprendre un métier plus vite\u00a0?",
    "arret": "Tu aimerais reprendre l'école, apprendre un métier, ou travailler tout de suite\u00a0?",
    "diplome": "Tu cherches un premier emploi, un stage, ou tu penses à continuer tes études\u00a0?",
    "metier": "Qu'est-ce qui te ferait avancer\u00a0: un emploi, une formation pour monter en niveau, ou un financement\u00a0?",
    "pro": "Tu cherches un poste en ce moment, tu veux te former, ou tu regardes vers un autre pays\u00a0?",
    "en_poste": "Tu veux un meilleur poste dans ton domaine, changer de métier, ou travailler dans un autre pays\u00a0?",
    "reconversion": "De quel métier viens-tu, et vers quoi aimerais-tu aller\u00a0?",
    "vers": "Tu veux d'abord te former, ou chercher tout de suite un premier poste là-dedans\u00a0?",
    "projet": "De quoi ton projet a-t-il besoin d'abord\u00a0: un financement, ou une formation\u00a0?",
    "sur_place": "Tu y cherches un emploi, un stage ou une formation\u00a0?",
    "partir": "Tu veux partir pour étudier ou pour travailler\u00a0? Ce ne sont ni les mêmes pays, ni les mêmes papiers.",
}
_Q_DOMAINE = {
    "emploi": "Dans quel métier ou quel domaine\u00a0?",
    "stage": "Un stage dans quel domaine\u00a0?",
    "alternance": "Une alternance dans quel métier\u00a0?",
    "bourse": "Une bourse pour étudier quoi, et à quel niveau (licence, master, doctorat)\u00a0?",
    "étudier": "Tu veux étudier quoi, et tu pars de quel niveau\u00a0?",
    "formation": "Tu veux apprendre quoi, exactement\u00a0?",
    "financement": "Ton projet est dans quel domaine\u00a0?",
}
_Q_PAYS = {
    "emploi": "Tu es dans quel pays\u00a0? Et tu cherches là où tu es, ailleurs, ou à distance\u00a0?",
    "stage": "Tu es dans quel pays, et tu cherches un stage là-bas ou ailleurs\u00a0?",
    "alternance": "Tu cherches dans quel pays, et dans quelle ville si tu en as une en tête\u00a0?",
    "étudier": _Q_OU,
    "financement": "Ton projet est dans quel pays\u00a0?",
}
# La même question, posée au sujet de quelqu'un d'autre.
_Q_TIERS_SUITE = {"objectif": "Qu'est-ce que cette personne cherche d'abord\u00a0: un emploi, un stage, une bourse, une formation\u00a0?",
                  "domaine": "Dans quel domaine, et avec quel diplôme ou quelle expérience\u00a0?",
                  "pays": "Dans quel pays est cette personne, et cherche-t-elle là ou ailleurs\u00a0?"}


def prochaine_question(faits: dict, poses=(), pays_connu: bool = False, indice: str = "") -> tuple:
    """(clé, question) la plus utile pour CETTE personne, ou ("", "") s'il n'y a rien à demander.

    `poses` : clés déjà demandées. `pays_connu` : l'indicatif du numéro dit déjà où elle vit.
    `indice` : le pays d'où elle a cliqué sur le site. Un voyage ou un réseau d'entreprise le fausse : on demande, on ne le retient pas tout seul.
    """
    f = faits or {}
    if len([x for x in poses if x != "situation"]) >= QUESTIONS_MAX:     # l'accueil n'en est pas une
        return "", ""
    regle = set(poses) | set(f.get("sans_avis", []))
    objectif, situation, tiers = f.get("objectif"), f.get("situation"), f.get("tiers")

    def ou_tiers(cle, texte):
        return cle, (_Q_TIERS_SUITE.get(cle, texte) if tiers else texte)

    if not objectif and "objectif" not in regle:
        if situation == "reconversion" and f.get("domaine"):
            return ou_tiers("objectif", _Q_OBJECTIF["vers"])      # le métier visé est déjà dit
        if situation in _Q_OBJECTIF:
            return ou_tiers("objectif", _Q_OBJECTIF[situation])
        # « Responsable des ressources humaines à Cotonou » ne parle pas de partir : un métier et un lieu, il ne manque que ce qu'on y cherche.
        if f.get("partir") or (f.get("pays") and not f.get("domaine")):
            return ou_tiers("objectif", _Q_OBJECTIF["partir"])
        if f.get("pays"):
            return ou_tiers("objectif", _Q_OBJECTIF["sur_place"])
        if f.get("domaine"):
            return ou_tiers("objectif", _Q_OBJECTIF["pro"])
        if tiers:
            return "objectif", _Q_TIERS
        # On vient de demander « où en es-tu ? » et la personne ne sait pas : répéter ne sert à rien.
        return ("situation", _Q_SITUATION) if "situation" not in regle else ("gouts", _Q_GOUTS) if "gouts" not in regle else ("", "")
    if objectif in _Q_DOMAINE and not f.get("domaine") and "domaine" not in regle:
        return ou_tiers("domaine", _Q_DOMAINE[objectif])
    # « n'importe quoi » dit l'urgence, pas l'envie : chercher large rendait des postes de développeur
    # à quelqu'un qui a quitté l'école en 3e. On part de ce que la personne sait déjà faire.
    if objectif == "emploi" and not f.get("domaine") and "domaine" in f.get("sans_avis", []) and "acquis" not in regle and not tiers:
        return "acquis", _Q_ACQUIS
    if objectif in _Q_PAYS and "pays" not in regle and not (f.get("pays") or f.get("zone") or f.get("distance")):
        if f.get("partir"):                  # « dans un autre pays » : savoir d'où l'on part ne suffit pas
            return ou_tiers("pays", _Q_OU)
        if objectif == "étudier" or not (f.get("vit") or (pays_connu and not tiers)):
            if indice and not tiers and objectif in ("emploi", "stage"):
                return "pays", f"Tu vis bien {so.dans_pays(indice)}\u00a0? Et tu cherches là, ailleurs, ou à distance\u00a0?"
            return ou_tiers("pays", _Q_PAYS[objectif])
    return "", ""


# ── 3. Agir avec ce qu'on a ─────────────────────────────────────────────────────────────────
def _noms(isos) -> str:
    return ", ".join(so.nom_pays(i) for i in (isos or []) if so.nom_pays(i))


def _nommes(codes) -> list:
    return [so.nom_pays(x) for x in codes or []]


def _ou(f: dict, ici: str = "") -> str:
    """Où chercher : le pays visé, sinon l'étranger si elle veut partir, sinon là où elle vit.
    `ici` : le pays de son numéro, jamais appliqué à un proche dont on ne sait rien."""
    def lieu(codes):
        return " ".join(x for x in (*(so.nom_ville(v) for v in f.get("villes") or []), _noms(codes)) if x)
    if f.get("pays"):
        return lieu(f["pays"])
    return f.get("zone", "") or ("à l'étranger" if f.get("partir") else "") or (lieu([f["vit"]]) if f.get("vit") else "") \
        or ("" if f.get("tiers") or ici in _nommes(f.get("sans_pays")) else ici)


# « N'importe quoi », dit par quelqu'un qui a quitté l'école en 3e : chercher sans métier rendait
# des postes de développeur. Ceux-ci s'ouvrent sans diplôme, et le titre de la liste les nomme.
SANS_DIPLOME = "livreur, vendeur, gardien"


def commande(faits: dict, ici: str = "") -> str:
    """La commande qui sert CETTE personne avec ce qu'elle a dit, "" si c'est encore trop vague."""
    f = faits or {}
    objectif, domaine = f.get("objectif"), f.get("domaine", "")
    pays = _ou(f, ici)
    # « peu importe » est une réponse : on cherche large, on n'attend plus une précision.
    large = "domaine" in f.get("sans_avis", [])
    if objectif == "emploi" and large and not domaine and f.get("situation") in ("arret", "college"):
        domaine = SANS_DIPLOME
    if objectif in DES_POSTES:
        bouts = [objectif, domaine, "à distance" if f.get("distance") else pays]
        return "/mobilite " + " ".join(b for b in bouts if b) if domaine or f.get("pays") or f.get("distance") or large else ""
    if objectif == "bourse":
        return "/mobilite " + " ".join(b for b in ("bourse", f.get("vise"), domaine, _noms(f.get("pays")) or f.get("zone")) if b)
    if objectif == "financement":
        return "/mobilite " + " ".join(b for b in ("financement projet", domaine, pays) if b)
    if objectif == "formation":
        return f"/formations {domaine}" if domaine else \
            "/orientation je veux me former mais je ne sais pas encore à quoi" if large else ""
    if objectif == "étudier":
        vise = (f.get("pays") or [""])[0]
        if vise == "fr":
            return "/campusfrance"
        if vise == "ca":
            return "/canada " + " ".join(b for b in ("études", f.get("vise"), domaine) if b)
        if vise and vise != f.get("vit"):
            return "/procedure " + so.nom_pays(vise)
        return f"/ecoles {domaine}" if domaine else \
            "/orientation je veux étudier mais je ne sais pas encore quoi" if large else ""
    return ""


# ── 4. Reprendre une recherche en changeant un point ────────────────────────────────────────
DEBUTANT = re.compile(r"\bsans\s+(?:aucune\s+)?experience\b|\bdebutante?s?\b|\bpremier\s+emploi\b|\bentry\s+level\b")
_POUR_QUI = re.compile(r"\b(?:c'est\s+)?pour\s+((?:mon|ma|mes|un|une)\s+(?:(?:petite?|grande?|meilleure?)\s+)?[\w-]+)")
_PLAINTE = re.compile(r"\b(?:t'|(?:tu|vous)\s+(?:n'|ne\s+m'|m'|ne\s+)?)(?:as|avez|a)\s+(?:pas|mal|rien)\s+(?:bien\s+)?(?:compris?|lu)\b|"
                      r"\b(?:c'est\s+)?pas\s+(?:ce\s+que\s+j'ai\s+(?:dit|demande)|ca)\b|\bj'ai\s+(?:dit|demande|parle\s+d[eu'])\s*")
_AILLEURS = re.compile(r"\b(?:a\s+l'etranger|ailleurs|(?:un\s+|d')?autres?\s+pays|abroad|another\s+country)\b")
_PAS_INTERESSE = re.compile(r"\b(?:je\s+)?(?:ne\s+)?(?:suis\s+)?(?:pas|plus)\s+(?:trop\s+)?interesse\w*(?:\s+par)?\b|\bne\s+m'interesse\s+pas\b")
_MEME_CHOSE = re.compile(r"\b(?:la\s+)?meme\s+(?:chose|recherche|demande)\b")
# Ce qui peut entourer le point qui change sans rien demander d'autre. « comment », « combien », « je suis » n'y sont
# pas, exprès : « le Canada c'est comment ? » pose une question, elle ne corrige pas une recherche.
_AUTOUR = frozenset("""et ou alors non oui ok bon mais sinon donc maintenant plutot finalement fait pareil idem avec pour dans a au aux en
le la les l' un une des du de d' ce cette ces c'est c' possible possibles aussi stp svp merci je j' veux voulais voudrais prefere parle parlais dire
oublie oubliez change changez remplace cherche cherchez trouve essaie regarde regardez montre donne fais ca pas plus sauf sans hors
offre offres quelque chose cote domaine secteur niveau pays recherche concerne juste seulement moi tu as chez vers sur meme si est etait comme partout tout
and in for or the a what about how why not instead rather no yes""".split())
_RACONTE = {"suis", "ai", "etais", "habite", "vis", "travaille", "fais", "fait", "etudie"}
_ET_EN = re.compile(r"^(?:(?:et|non|plutot|ok|mais|alors)\s+)+(?:plutot\s+)?(?:en|dans|comme)\s+(.+?)\W*$")


def reprise(avant: dict, texte: str, tiers: bool = False) -> dict:
    """« plutôt à Dakar », « non, un stage », « et pour les infirmiers ? » : la recherche d'avant, un point changé.

    Rend les faits à jour, {} si la phrase dit autre chose. La règle est dans ce qui RESTE une fois retirés le lieu, le
    métier et le but : s'il reste un mot qui compte, la personne parle d'autre chose, et la chaîne continue.
    Les cinq phrases de ce genre partaient à l'IA, « et au Canada ? » ouvrait une fiche sur l'immigration, et « non, un
    stage » perdait le métier (26/12/2026)."""
    texte = au_propre(texte).replace("œ", "oe").replace("Œ", "Oe")      # « sœur » plié a une lettre de plus
    p = plie(texte)
    if not p or p.startswith("/") or len(p.split()) > 12 or len(p) != len(texte):
        return {}
    avant = avant or {}
    qui = _POUR_QUI.search(p) if tiers else None
    dit = texte[:qui.start()] + " " + texte[qui.end():] if qui else texte
    neuf = {k: v for k, v in lire(dit).items() if k in ("objectif", "domaine", "pays", "villes", "zone", "vit", "sans_pays", "distance", "vise")}
    if "vit" in neuf:                        # « et Cotonou ? » : sans verbe, un lieu nommé est un lieu demandé
        neuf.setdefault("pays", [neuf.pop("vit")])
    neuf.pop("vit", None)
    reste = _PLAINTE.sub(" ", _MEME_CHOSE.sub(" ", plie(dit)))
    if neuf.get("sans_pays"):                # « je suis pas intéressé par le Bénin »
        reste = _PAS_INTERESSE.sub(" ", reste)
    ailleurs = _AILLEURS.search(reste) and not neuf.get("pays")
    if ailleurs:
        neuf["partir"], reste = True, _AILLEURS.sub(" ", reste)
    if avant.get("objectif") in ("bourse", "étudier") and (m := _NIVEAU_VISE.search(reste)):
        neuf["vise"] = m.group(1)            # « et pour un doctorat ? »
    if DEBUTANT.search(reste):
        neuf["debutant"], reste = True, DEBUTANT.sub(" ", reste)
    reste = so.sans_lieux(reste)
    reste = _NIVEAU_VISE.sub(" ", _DISTANCE.sub(" ", reste))
    for cle, _, nu, _ in _RE_OBJECTIF:
        if nu.search(reste):
            if cle not in (neuf.get("objectif"), avant.get("objectif", "emploi")):
                return {}                    # « université à Dakar » : un autre sujet, que rien ne dit vouloir
            reste = nu.sub(" ", reste)
    mots = [m for m in re.findall(r"[\w-]+(?:'(?=\s|$))?", reste.replace("'", "' ")) if m not in _AUTOUR and m.strip("'") not in _AUTOUR and len(m) > 1]
    metier = plie(neuf.get("domaine", ""))
    if mots and not metier and (m := _ET_EN.match(p)):       # « et en géographie ? » : hors lexique
        metier = _sujet_libre("emploi en " + m.group(1))
        i = p.find(metier)
        neuf["domaine"] = texte[i:i + len(metier)].lower() if i >= 0 else metier
    if mots and (not metier or len(mots) > 4 or set(mots) & _RACONTE or not set(re.findall(r"[\w-]+", metier)) & set(mots)):
        return {}
    if mots and " ".join(mots) not in re.sub(r"\s+", " ", reste):
        return {}                            # « mets-moi en contact avec le recruteur » : un métier dans une autre demande
    if len(mots) > len(metier.split()) and (i := p.find(" ".join(mots))) >= 0:
        neuf["domaine"] = texte[i:i + len(" ".join(mots))].lower()   # « chauffeur poids lourd » : le lexique s'arrêtait à « chauffeur »
    if qui:
        neuf["tiers"] = texte[qui.start(1):qui.end(1)].lower()
    if not neuf or (neuf.get("objectif") and neuf.get("domaine") and not _PLAINTE.search(p)):
        return {}                            # rien de changé, ou une demande entière : elle se suffit
    faits = fusionner({k: v for k, v in avant.items() if k != "sans_pays"}, neuf)
    if neuf.get("pays") or neuf.get("zone") or ailleurs:
        faits.pop("distance", None)          # « plutôt à Dakar » après « en télétravail »
    if ailleurs:                             # « un autre pays » : ni celui qu'on vient de voir, ni un pays inventé
        faits["sans_pays"] = sorted({*neuf.get("sans_pays", []), *avant.get("pays", [])})
        faits = {k: v for k, v in faits.items() if k not in ("pays", "zone")}
        return faits
    if ecartes := [x for x in {*avant.get("sans_pays", []), *neuf.get("sans_pays", [])} if x not in faits.get("pays", [])]:
        faits["sans_pays"] = sorted(ecartes)
    return faits if faits != avant else {}


# ── 5. « Les offres ne correspondent pas » ──────────────────────────────────────────────────
# Reçu d'une vraie personne le 26/12/2026. Le bot remerciait, demandait une capture, et ne relançait rien ; et « aucune
# offre ne m'intéresse » recevait « 👍 Noté, merci ! ».
_L_OFFRE = r"(?:offres?|annonces?|postes?|resultats?|bourses?|stages?|emplois?|propositions?|opportunites?|formations?)"
_CONVIENT = r"(?:correspond\w*|colle\w*|convien\w*|m'(?:interess|attir)\w*|me\s+(?:va|vont|plai\w*|parle\w*|convien\w*|correspond\w*|concern\w*))"
_REFUS = tuple((raison, nommee, re.compile(motif)) for raison, nommee, motif in (
    # (raison, faut-il que la phrase nomme les offres quand on ne vient pas d'en montrer ?, motif)
    ("lien", False, r"\b(?:liens?|pages?)\b.{0,30}\b(?:marche|ouvre|fonctionne|mene|charge|passe|existe|affiche)\w*\s+(?:pas|plus|rien)\b|"
                    r"\bliens?\s+(?:sont\s+|est\s+)?(?:morts?|casses?|mauvais|faux)\b|\bpages?\s+(?:introuvables?|blanches?|vides?)\b"),
    ("perime", False, rf"\b(?:{_L_OFFRE}|elles?|ils?|la\s+\d\w*|toutes?|c')\b.{{0,25}}\b(?:(?:expire|perime|cloture|depasse|passe|ferme)e?s?|finies?|closes?)\b|"
                      rf"\b{_L_OFFRE}\b.{{0,25}}\bplus\s+(?:disponibles?|valables?|ouvertes?|en\s+ligne|d'actualite)\b"),
    ("niveau", True, r"\bpas\s+(?:assez\s+(?:de\s+|d')|le\s+(?:bon\s+)?|les\s+(?:bons\s+)?|ce\s+)(?:niveau|diplomes?|experience|qualifications?)\b|"
                     r"\btrop\s+(?:d'(?:experience|annees)|de\s+(?:diplomes?|conditions)|haute?s?|elevee?s?|qualifiee?s?|exigean\w+|difficiles?)\b|"
                     r"\bpas\s+(?:assez\s+)?(?:qualifiee?|diplomee?|experimentee?)\b|\bdemandent?\s+trop\b"),
    ("pays", True, r"\btrop\s+loin\b|\bpas\s+(?:dans|de|a|pres\s+de)\s+(?:mon\s+pays|ma\s+ville|ma\s+zone|ma\s+region|chez\s+moi)\b|"
                   r"\b(?:rien|aucune?|pas\s+d')\b.{0,30}\b(?:dans\s+mon\s+pays|ici|sur\s+place|chez\s+(?:moi|nous)|dans\s+ma\s+ville)\b"),
    ("metier", True, r"\b(?:pas|hors)\s+(?:du\s+tout\s+)?(?:dans\s+|de\s+|a\s+|pour\s+|avec\s+|adaptee?s?\s+a\s+)?(?:mon|ma|mes)\s+(?:domaine|metier|secteur|branche|filiere|etudes|formation)\b|"
                     r"\brien\s+a\s+voir\s+avec\s+(?:mon|ma|mes|ce\s+que\s+je)\b"),
    ("rien_recu", False, rf"\brecoi[st]\s+(?:toujours\s+)?(?:pas|plus|aucune?)\s+(?:d'|de\s+|les\s+|mes\s+|tes\s+|vos\s+)?(?:nouvelles?\s+)?{_L_OFFRE}\b"),
    ("tout", False, rf"\b(?:toujours|encore)\s+(?:les\s+|ces\s+)?memes\s+{_L_OFFRE}\b|"
                    rf"\bpourquoi\s+(?:tu\s+m'envoies|vous\s+m'envoyez|je\s+recois)\s+(?:ces|ce\s+genre\s+d'|des)\s*{_L_OFFRE}\b"),
    ("tout", True, r"\bpourquoi\s+(?:tu\s+m'envoies|vous\s+m'envoyez|je\s+recois)\s+(?:ca|cela)\b"),
    ("tout", False, rf"\b{_L_OFFRE}\b.{{0,40}}(?:\bn[e']\s*)?\b{_CONVIENT}\s+(?:(?:toujours|encore|vraiment|vrmt)\s+)?(?:pas|plus|en\s+rien)\b|"
                    rf"\b(?:aucune?|pas\s+une?\s+seule?)\s+(?:de\s+(?:ces|tes|vos)\s+)?{_L_OFFRE}\b.{{0,20}}\b(?:{_CONVIENT}|pour\s+moi|interessante?s?|bonne?s?)\b|\baucune?\s+ne\s+{_CONVIENT}\b|"
                    rf"\b{_L_OFFRE}\b.{{0,20}}\b(?:pas|peu)\s+(?:du\s+tout\s+|tres\s+)?(?:pour\s+moi|adaptee?s?|pertinente?s?|interessante?s?|utiles?|bonne?s?|terribles?|top)\b"),
    ("tout", True, rf"\b(?:ca|cela|elles?|ils?)\s+(?:ne\s+|n')?{_CONVIENT}\s+(?:(?:toujours|encore|vraiment|vrmt)\s+)?(?:pas|plus)\b|\bpas\s+(?:ce\s+que\s+(?:je|j')|pour\s+moi|adaptee?s?|pertinente?s?|interess\w+)|"
                   r"\brien\s+(?:ne\s+m'interesse|d'interessant|pour\s+moi|qui\s+(?:me|m'))|\bhors\s+sujet\b|\ba\s+cote\s+de\s+la\s+plaque\b|\b(?:c'est|sont)\s+nulle?s?\b"),
))
_PAS_UN = re.compile(r"\bje\s+(?:ne\s+)?suis\s+pas\s+(?:une?\s+)?([\w\s'-]{3,40})")
_TOUTES_LA = re.compile(rf"\b(?:tou(?:te)?s|que\s+des|encore\s+des)\b.{{0,20}}\b(?:au|aux|en|a)\b|\b(?:rien|aucune?|pas\s+d'?\s*{_L_OFFRE})\b.{{0,25}}\b(?:au|aux|en|a)\b")


def offres_refusees(texte: str, sous_les_yeux: bool = False) -> tuple:
    """(raison, le reste de la phrase) quand la personne dit que les offres ne lui vont pas ; ("", "") sinon.

    Raisons : « metier », « pays », « niveau », « perime », « lien », « tout » (elle n'a pas dit pourquoi).
    `sous_les_yeux` : des offres viennent de s'afficher. Sans cela, « trop loin » ou « pas mon domaine » parlent
    peut-être d'autre chose, et seule une phrase qui nomme les offres compte."""
    if sous_les_yeux and str(texte or "").strip().startswith("👎"):
        return "tout", ""
    texte = au_propre(texte).replace("œ", "oe").replace("Œ", "Oe")
    p = plie(texte)
    if not p or p.startswith("/") or len(p.split()) > 30 or len(p) != len(texte):
        return "", ""
    nommees = bool(re.search(rf"\b{_L_OFFRE}\b", p))
    for raison, si_nommee, motif in _REFUS:
        if (nommees or sous_les_yeux or not si_nommee) and (m := motif.search(p)):
            if raison in ("lien", "perime") and not (nommees or sous_les_yeux):
                continue                     # « mon lien ne marche pas » : une panne, pas une offre
            return raison, _sans_la_plainte(texte, m)
    if (nommees or sous_les_yeux) and so.pays_dans(p) and _TOUTES_LA.search(p):
        return "pays", ""                    # « elles sont toutes au Canada », « il n'y a rien au Bénin »
    if sous_les_yeux and (m := _PAS_UN.search(p)) and pertinence.sujet(m.group(1)):
        return "metier", _sans_la_plainte(texte, m)
    return "", ""


def _sans_la_plainte(texte: str, m) -> str:
    """« les offres ne correspondent pas, plutôt comptable » → « plutôt comptable » : la correction est souvent dite aussitôt."""
    suite = re.split(r"[,;.!:\n]+|\b(?:mais|donc|parce\s+que|car|moi)\b|(?=\b(?:je\s+(?:cherche|veux|voudrais|suis|fais)|plut[oô]t)\b)",
                     texte[m.end():], maxsplit=1)
    return suite[1].strip(" ,;.!") if len(suite) > 1 else ""


def correction(avant: dict, texte: str, tiers: bool = False) -> dict:
    """La réponse à « qu'est-ce qui ne va pas ? ». Plus large que `reprise` : on vient de poser la question, « je suis
    comptable » ou « je veux un stage en comptabilité à Lomé » y répondent."""
    if faits := reprise(avant, texte, tiers):
        return faits
    p = plie(texte)
    if not p or p.startswith("/") or "?" in p or len(p.split()) > 20:
        return {}
    neuf = {k: v for k, v in lire(texte).items() if k in ("objectif", "domaine", "pays", "zone", "distance", "vise", "sans_pays")}
    if m := _PAS_UN.search(p):               # « je ne suis pas informaticien » ne demande pas de l'informatique
        if neuf.get("domaine") and plie(neuf["domaine"]) in m.group(1):
            neuf.pop("domaine")
    faits = fusionner({k: v for k, v in (avant or {}).items() if k != "sans_pays"}, neuf) if neuf else {}
    return faits if faits != (avant or {}) else {}


_COMPRIS = {
    "metier": "🙏 *Compris\u00a0: ce n'est pas ton métier.*",
    "pays": "🙏 *Compris\u00a0: ce n'est pas le bon endroit pour toi.*",
    "niveau": "🙏 *Compris\u00a0: elles demandent plus que ce que tu as aujourd'hui.*",
    "rien_recu": "🙏 *Merci de me le dire.* Quand je ne trouve rien d'assez proche, je n'envoie rien. J'aurais dû te prévenir.",
}


def que_changer(raison: str, bref: str, encore: bool = False) -> str:
    """Ce qu'on répond à cette plainte : ce qu'on a compris, sur quoi on avait cherché, et la seule question utile.
    Chaque exemple est une phrase que `correction` sait suivre. `encore` : la personne l'avait déjà dit ces jours-ci."""
    metier, lieu = "logistique" if "compta" in plie(bref) else "comptable", "au Bénin" if "togo" in plie(bref) else "au Togo"
    sur = (f"Je cherche pour toi\u00a0: *{bref}*.\n\n" if raison == "rien_recu" else f"J'avais cherché\u00a0: *{bref}*.\n\n") if bref else ""
    questions = {
        "metier": "*Quel métier ou domaine veux-tu\u00a0?* Écris-le simplement, je relance tout de suite.",
        "pays": "*Dans quel pays veux-tu chercher\u00a0?* Tu peux aussi répondre «\u00a0à distance\u00a0».",
        "niveau": "Réponds «\u00a0sans expérience\u00a0» et je relance avec des offres ouvertes aux débutants. Ou donne-moi un autre métier.",
        "rien_recu": f"*On élargit\u00a0?* Réponds «\u00a0{lieu}\u00a0», «\u00a0à distance\u00a0», ou donne-moi un métier proche du tien.",
    }
    debut = _COMPRIS.get(raison, "🙏 *Merci de me le dire, et désolé\u00a0: ces offres n'étaient pas pour toi.*")
    if encore and raison not in ("rien_recu",):
        debut = "🙏 *Tu me l'as déjà dit, et je n'ai pas encore visé juste. Désolé.*"
    if encore and raison not in questions:
        return (f"{debut}\n{sur}*Décris-moi le poste que tu veux, en une phrase*\u00a0: le métier, la ville ou le pays, stage ou emploi. "
                f"Par exemple\u00a0: «\u00a0un stage de {metier} {lieu}\u00a0». Je cherche exactement ça.")
    return f"{debut}\n{sur}" + questions.get(
        raison, "*Qu'est-ce qui ne va pas\u00a0?* Réponds avec tes mots, je relance tout de suite\u00a0:\n"
                f"• le *métier*\u00a0: «\u00a0plutôt {metier}\u00a0»\n"
                f"• le *pays*\u00a0: «\u00a0{lieu}\u00a0», «\u00a0à distance\u00a0»\n"
                "• le *type*\u00a0: «\u00a0un stage\u00a0», «\u00a0une bourse\u00a0»\n"
                "• le *niveau*\u00a0: «\u00a0sans expérience\u00a0»")


def reponse_a_un_reproche(genre: str, bref: str) -> str:
    """« Tu ne comprends rien », « ça ne marche pas » : on ne se défend pas, on montre ce qu'on a retenu, on demande une chose."""
    su = f"\n\nCe que j'ai retenu de toi\u00a0: *{bref}*. Si c'est faux, corrige-moi ici, je relance avec la bonne information." if bref else ""
    if genre == "panne":
        return ("🙏 *Désolé, ça n'aurait pas dû arriver.* C'est transmis à l'équipe.\n\n"
                "*Qu'est-ce qui s'est passé\u00a0?* Une phrase suffit. Et si tu as une capture, envoie-la.")
    if genre == "flou":
        return "🙏 *Je me suis mal exprimé.* Quelle partie n'est pas claire\u00a0? Dis-le-moi, je l'explique autrement."
    if genre == "a_cote":
        return ("🙏 *Désolé, j'ai répondu à côté.* C'est transmis à l'équipe.\n\n"
                "*Qu'est-ce que tu attendais à la place\u00a0?* Dis-le avec tes mots, je reprends de là." + su)
    return ("🙏 *Je comprends, et je suis désolé.* C'est transmis à l'équipe.\n\n"
            "*Qu'est-ce qui t'a le plus gêné\u00a0?* Une phrase suffit, je reprends de là." + su)


# Une phrase qui dit qu'on a compris la cause, puis une seule question ou un seul pas. Ni leçon, ni promesse.
_COURAGE = {
    "examen": "💛 *Rater un examen, ça fait mal. Et ça ne ferme pas la suite.*\n\nTu veux *le repasser*, ou voir *ce que tu peux faire dès maintenant* sans lui ?",
    "etudes": "💛 *Avant de décider, dis-moi ce qui pèse le plus* : l'argent, les résultats, ou l'envie ?\n\nLa réponse n'est pas la même dans les trois cas, et il existe souvent autre chose qu'arrêter.",
    "depart": "💛 *Renoncer à un projet, ça coûte.* Qu'est-ce qui t'a arrêté : l'argent, un refus, ou les papiers ?\n\nDis-le-moi, et on regarde s'il reste un chemin, ou un autre projet qui te va mieux.",
}
_COURAGE_DEBUT = {
    "refus": "💛 *Un refus, ça fait mal, surtout quand on ne sait pas pourquoi.*",
    "doute": "💛 *Ce que tu ressens là, ce n'est pas ce que tu vaux.* On ne règle pas tout ce soir, on fait un pas.",
    "silence": "💛 *Envoyer et n'avoir aucune réponse, c'est usant. Et ça ne dit rien de ta valeur.*",
}


def reponse_au_decouragement(bref: str, genre: str = "") -> str:
    if genre in _COURAGE:
        return _COURAGE[genre]
    return (_COURAGE_DEBUT.get(genre, "💛 *Chercher longtemps sans réponse, c'est dur. Et ça ne dit rien de ta valeur.*") + "\n\n"
            "On reprend par une seule chose, à toi de choisir :\n"
            "• *ton CV* : envoie-le, et on le relit ensemble\n"
            + (f"• *tes offres* : je cherche « {bref} ». Dis-moi ce qu'il faut changer" if bref else
               "• *tes offres* : dis-moi un métier et un pays, et je cherche"))


def phrase_de_recherche(faits: dict, ici: str = "") -> str:
    """La commande d'une recherche reprise, avec ce que `commande` ne sait pas dire. "" si elle est trop vague."""
    cmd = commande({"objectif": "emploi", **faits}, ici)
    if not cmd.startswith("/mobilite"):
        return cmd
    return " ".join([cmd, *(["sans expérience"] if faits.get("debutant") else []),
                     *(f"sauf {x}" for x in _nommes(faits.get("sans_pays"))),
                     *([f"pour {faits['tiers']}"] if isinstance(faits.get("tiers"), str) else [])])


def a_retenir(faits: dict) -> bool:
    """De quoi envoyer des alertes utiles : un but que la veille sait servir, et un domaine.
    Jamais pour quelqu'un d'autre, ni pour un collégien ou un lycéen (voir confidentialité § 9)."""
    f = faits or {}
    return bool(f.get("objectif") in (*DES_POSTES, "bourse", "étudier") and f.get("domaine")
                and not f.get("tiers") and f.get("situation") not in ("college", "lycee"))


def en_bref(faits: dict, ici: str = "") -> str:
    """« stage · comptabilité · Togo » : de quoi vérifier d'un coup d'œil ce qui a été compris."""
    f = faits or {}
    libelles = {"étudier": "études"}
    bouts = [libelles.get(f.get("objectif"), f.get("objectif") or ""), f.get("domaine", ""),
             "à distance" if f.get("distance") else _ou(f, ici if f.get("objectif") in DES_POSTES else "")]
    return " · ".join(b for b in bouts if b)


_SITUATION_DITE = {"college": "au collège", "lycee": "au lycée", "bachelier": "bac en poche", "arret": "a arrêté l'école", "etudiant": "en études",
                   "diplome": "diplômé(e), cherche la suite", "sans_emploi": "sans emploi", "metier": "métier manuel ou de terrain",
                   "pro": "a un métier", "en_poste": "en poste", "reconversion": "veut changer de métier",
                   "projet": "porte un projet"}


def resume(faits: dict) -> str:
    """Pour le conseiller : ce que la personne a dit d'elle, en une ligne."""
    f = faits or {}
    bouts = ["demande pour quelqu'un d'autre" if f.get("tiers") else "", _SITUATION_DITE.get(f.get("situation"), ""),
             f"série {f['serie']}" if f.get("serie") else "", en_bref(f),
             f"vit : {so.nom_pays(f['vit'])}" if f.get("vit") else ""]
    return " ; ".join(b for b in bouts if b)


# La création de CV pose cinq questions. Pour ceux dont le parcours n'est ni scolaire ni de
# bureau, les mêmes questions avec d'autres mots : sinon la réponse honnête est « aucune ».
_CV_ELEVE = {
    "formation": "🎓 Ta *classe* et ta *série*, ton établissement et la ville\u00a0?\n_ex\u00a0: Terminale D, nom de ton lycée, Cotonou_",
    "experience": ("💼 Qu'as-tu déjà fait en dehors des cours\u00a0? *Petits boulots, aide en famille, associations, sport, "
                   "projets d'école*\u00a0: tout compte.\n_(tape «\u00a0aucune\u00a0» si tu préfères passer)_"),
}
QUESTIONS_CV = {
    "lycee": _CV_ELEVE, "college": _CV_ELEVE,
    "etudiant": {"experience": ("💼 *Stages, projets d'études, jobs, associations*\u00a0: qu'as-tu déjà fait\u00a0? Même court.\n"
                                "_(tape «\u00a0aucune\u00a0» si tu débutes)_")},
    "metier": {
        "formation": ("🎓 Où as-tu appris ton métier\u00a0: *atelier, centre, école*\u00a0? Et en quelle année\u00a0? "
                      "Un apprentissage chez un patron compte comme une formation.\n"
                      "_ex\u00a0: apprentissage couture, atelier à Porto-Novo, 2019_"),
        "experience": ("💼 Où as-tu travaillé, et *qu'as-tu réalisé*\u00a0? Chantiers, commandes, clients, années de pratique.\n"
                       "_(tape «\u00a0aucune\u00a0» si tu débutes)_"),
        "competences": "🛠️ Qu'est-ce que tu sais bien faire\u00a0? *Gestes, machines, outils*, séparés par des virgules.",
    },
}


def accuse(neuf: dict) -> str:
    """« C'est noté : couturière · Bénin. » On montre ce qu'on a compris, pour qu'une erreur se
    voie tout de suite au lieu de fausser les recherches."""
    n = neuf or {}
    bouts = [f"série {n['serie']}" if n.get("serie") else "", n.get("domaine", ""), n.get("vise", ""),
             _noms(n.get("pays")) or n.get("zone") or _noms([n["vit"]] if n.get("vit") else [])]
    if any(bouts):
        return "C'est noté\u00a0: *" + " · ".join(b for b in bouts if b) + "*."
    if "sans_avis" in n:
        return "Pas de souci."
    return "D'accord." if n else ""


def ce_que_je_fais(faits: dict) -> str:
    """Ce que NexMove fait pour ce but-là, à la place d'un catalogue. Dit une seule fois, et
    seulement quand la question qui suit ne le dit pas déjà."""
    f = faits or {}
    if f.get("tiers"):
        return ""
    if f.get("objectif") in DES_POSTES:
        return "Je cherche les offres, je prépare ton CV et ta lettre, et je t'entraîne à l'entretien."
    if f.get("situation") == "reconversion":
        return "On part de ce que tu sais déjà faire\u00a0: une bonne partie peut servir dans le nouveau métier."
    return ""


# ── 4. Les mots de l'accueil ────────────────────────────────────────────────────────────────
_RIEN_A_ENVOYER = ("Tu n'as rien à m'envoyer pour commencer\u00a0: je peux chercher, vérifier et t'expliquer "
                   "tout de suite. C'est toi qui décides ce que tu partages, et quand.")
_CV_SI_TU_VEUX = ("_Tu préfères que je parte de ton CV\u00a0? Envoie-le quand tu veux, en PDF, Word ou photo. "
                  "Pas de CV\u00a0? Tape /creercv, je t'en fais un._")
# Le bouton cliqué dit déjà pourquoi la personne vient. Seuls les codes qui le disent sont ici :
# un code de campagne (src_dec_fb_0312) ne dit que le canal, il reçoit l'accueil ouvert.
_VENU_POUR = {
    "webrecruteurs": ("Tu viens de la page recruteurs. *Décris-moi le poste en une phrase*, ou tape /publier\u00a0: "
                      "je te pose quelques questions, puis l'offre est validée avant d'être diffusée.\n\n"
                      "_Tu cherches plutôt un emploi pour toi\u00a0? Dis-le-moi, on part là-dessus._"),
    "webtesteurs": ("Merci de venir essayer. Tape */testeur* pour rejoindre le programme, puis /mission\u00a0: "
                    "cinq choses à tester, à ton rythme.\n\n"
                    "_Ou commence par ton vrai besoin\u00a0: où en es-tu, et qu'est-ce que tu cherches\u00a0?_"),
    "webretour": ("Quelque chose a coincé\u00a0? *Écris-le comme tu le dirais*, ou tape /bug. C'est lu, et ça sert à corriger.\n\n"
                  "_Tu viens plutôt pour toi\u00a0? Dis-moi où tu en es._"),
    "weborientation": ("On va chercher ta voie ensemble. *Dis-moi où tu en es* (ta classe et ta série, ton diplôme "
                       "ou ton métier) et ce qui t'attire, même vaguement.\n\n"
                       "_Tu préfères commencer par un test\u00a0? Tape /testorientation\u00a0: six questions, deux minutes._"),
}


def vient_pour(source: str) -> str:
    """La clé de `_VENU_POUR` quand le bouton dit déjà pourquoi la personne vient, "" sinon."""
    lieu = str(source or "").lower().rsplit("_", 1)[-1].removesuffix("fin")      # « webrecruteursfin » : la même page, le bouton du bas
    return lieu if lieu in _VENU_POUR else ""


def bienvenue(source: str = "", pays: str = "", parraine: bool = False, offres: str = "", par_le_site: bool = False) -> str:
    """Le premier message, selon ce que l'on sait SANS rien demander : le bouton cliqué,
    l'indicatif du numéro ou le pays que le site a vu, l'invitation d'un proche.

    `offres` : deux ou trois offres ouvertes dans ce pays, déjà écrites. « Ça détecte sa localisation et lui propose déjà en fonction de ça, et après,
    s'il veut des propositions particulières, il peut le dire dans le chat » (le Propriétaire, 01/01/2027). On dit toujours d'où vient le pays.

    Pas de boutons, et c'est un choix du Propriétaire (12/12/2026) : ils conditionnent la réponse
    et ne laissent pas de place à qui veut juste discuter. Ni CV exigé, ni procédure en vitrine.
    Le nom du compte n'y figure pas : cet accueil entre dans la conversation envoyée au modèle, et
    la page de confidentialité promet que ce nom n'y part pas.
    """
    tete = "👋 *Bienvenue sur NexMove.*\n\n"
    if parraine:
        tete += "Un proche t'a invité ici. "
    if lieu := vient_pour(source):
        return tete + _VENU_POUR[lieu]
    msg = tete + "Je suis ton conseiller\u00a0: emploi, études, bourses, CV, ici ou ailleurs.\n\n"
    vu = f"📍 D'après ta connexion, tu es *{so.dans_pays(so.iso_du_nom(pays)) or pays}*." if par_le_site else f"📍 Ton numéro indique\u00a0: *{pays}*."
    if pays and offres:
        return (msg + f"{vu} Pour commencer, {offres}\n\n"
                "*Aucune ne te va\u00a0? Dis-moi où tu en es et ce que tu cherches*, avec tes mots\u00a0: le métier, la ville, un autre pays, une bourse. "
                "Je cherche plus juste.\n\n" + _CV_SI_TU_VEUX)
    msg += ("*Dis-moi simplement où tu en es*, avec tes mots, ou pose-moi ta question. "
            + ("La suite dépend de ta réponse.\n" if pays else "Et dis-moi *dans quel pays tu vis*\u00a0: je commencerai par là.\n") + _RIEN_A_ENVOYER)
    if pays:
        msg += f"\n\n{vu} _Je commencerai par là. Tu vis ailleurs, ou tu vises un autre pays\u00a0? Dis-le-moi._"
    return msg + "\n\n" + _CV_SI_TU_VEUX


def suite(faits: dict, cv: bool = False) -> str:
    """Les gestes utiles APRÈS l'inscription, pour ce profil. Ils étaient les mêmes pour tous :
    un comptable de Lomé se voyait proposer Campus France et les écoles."""
    f = faits or {}
    objectif, vise = f.get("objectif"), (f.get("pays") or [""])[0]
    gestes = ["/veille (de nouvelles offres)"]
    if objectif in (*DES_POSTES, "télétravail"):
        gestes.append("/postuler <poste> (CV et lettre)" if cv else "/creercv (ton CV en cinq questions)")
        gestes.append("/simulation (s'entraîner à l'entretien)")
    elif objectif in ("étudier", "bourse"):
        gestes.append({"fr": "/campusfrance (la procédure pas à pas)", "ca": "/canada (la procédure pas à pas)"}.get(
            vise, f"/procedure {so.nom_pays(vise)}" if vise else "/ecoles <domaine>"))
        gestes.append("/chances <programme> (où tu te situes)")
    else:
        gestes.append("/orientation (faire le point)")
    return "▶️ *Pour toi, maintenant\u00a0:*\n" + "\n".join("• " + g for g in gestes) + "\n_Tout le reste est dans /menu._"
