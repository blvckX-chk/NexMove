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

plie = so.plie

# On écrit au téléphone comme on parle. Sans cette remise à plat, « jveux un stage » et « g mon
# bac » ne disaient rien (mesuré le 24/12/2026 : 37 faits lus sur 57).
_ORAL = [(re.compile(m, re.I), r) for m, r in (
    (r"\b(?:chui|chuis|jsui|jsuis|je\s+sui)\b", "je suis"),
    (r"\bj(?=(?:veu[xt]?|cherche?|fai[st]|voudrais?|habite|vis|travaille|aimerai\w*)\b)", "je "),
    (r"\bje\s+(?:veu|vx)\b", "je veux"), (r"\bje\s+cherch\b", "je cherche"),
    (r"\bjai\b", "j'ai"), (r"\bg(?=\s+(?:mon|un|une|le|la|pas|fini|eu|besoin|fait|perdu|deja|déjà)\b)", "j'ai"),
    (r"\bc\s+(?=(?:quoi|koi|pour|pr|ma|mon)\b)", "c'est "), (r"\bkoi\b", "quoi"), (r"\bpr\b", "pour"), (r"\bds\b", "dans"),
    (r"\btrava(?:ille?|il)\b(?=\s*$)", "travail"), (r"\btaf\b", "travail"))]


def au_propre(texte: str) -> str:
    """« jveux un taf » → « je veux un travail ». Le sens seul : les mots du métier restent."""
    t = re.sub(r"\s+", " ", str(texte or "").replace("’", "'")).strip()
    for motif, r in _ORAL:
        t = motif.sub(r, t)
    return t

QUESTIONS_MAX = 3

# ── 1. Lire ─────────────────────────────────────────────────────────────────────────────────
# Une négation retire ce qu'elle nie (« je ne veux pas étudier » n'est pas un projet d'études).
_NIE = re.compile(r"\b(?:je\s+)?(?:ne\s+|n')?(?:veux|cherche|souhaite|compte|voudrais)\s+(?:plus|pas)\b[^.,;!?]*")

_VEUT = (r"(?:cherche\w*|recherche|veux|voudrais|veut|souhait\w*|aimerai\w*|besoin|trouver?|need|want|looking\s+for|postuler|vise|"
         r"envie|espere|interesse\w*)")
_MOTS_OBJECTIF = (
    ("bourse", r"bourses?|scholarships?|fellowships?"),
    ("stage", r"stages?|stagiaire|internships?|alternance|apprentissage"),
    ("financement", r"(?:financement|financer|subvention|investisseur|pret)s?"),
    ("formation", r"formations?|former|apprendre|cours|certifications?|mooc"),
    ("étudier", r"etudes|etudier|universite|inscription|master|licence|doctorat|bts|ecole"),
    ("emploi", r"emplois?|travail|travailler|boulot|jobs?|taff?|postes?|embauche|cdi|cdd|bosser|"
               r"opportunites?\s+(?:professionnelles?|d'emplois?|de\s+travail)"),
)
# Dits sans verbe, ces mots suffisent : personne ne les emploie pour parler d'autre chose.
_SEUL = {"emploi": r"chomage|chomeu\w+|sans emploi|du travail|un emploi|offres? d'emploi|un boulot|un job|taff?|"
                  r"postes? d(?:e\b|')",
         "stage": r"un stage|des stages|une alternance", "bourse": r"bourses?|fellowships?",
         "formation": r"une formation|me former",
         "financement": r"(?:argent|fonds|capital|credit)\s+pour\s+(?:lancer|ouvrir|demarrer|creer|agrandir|monter|"
                        r"(?:mon|ma|notre|un|une)\s+(?:commerce|projet|entreprise|business|boutique|atelier|activite))"}
_RE_OBJECTIF = [(cle, re.compile(rf"\b{_VEUT}\b[^.?!]{{0,45}}\b(?:{mots})\b"), re.compile(rf"\b(?:{mots})\b"),
                 re.compile(rf"\b(?:{_SEUL[cle]})\b") if cle in _SEUL else None)
                for cle, mots in _MOTS_OBJECTIF]
# « j'ai fait un stage en banque » raconte, « je cherche un stage » demande.
_RECIT = re.compile(r"\bj'?ai\s+(?:deja\s+)?(?:fait|eu|effectue\w*|termine\w*|fini|quitte\w*|perdu)\b")
# « Stage génie électrique » : une demande tapée comme dans un moteur de recherche.
_EN_TETE = re.compile(r"^(?:offres?\s+d[e']\s*)?(stage|emploi|job|poste|bourse|alternance)s?\b(?!\s+(?:du|a)\b)")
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
                          r"\bme\s+(?:lancer\s+dans|(?:lancer|mettre)\s+a\s+mon\s+compte)\b")),
    ("sans_emploi", re.compile(r"\bchomage\b|\bchomeu\w+|\bsans\s+(?:emploi|travail|boulot)\b|"
                               r"\bperd(?:u|re)\s+mon\s+(?:travail|emploi|poste|boulot|job)\b|\bete\s+(?:licenciee?|viree?)\b|"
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
_COUPE = re.compile(r"\s*\b(?:a|au|aux|en|pour|avec|depuis|qui|que|mais|ou|dans|car|svp|stp|si|sans|sur|par|je|j'\w*|il|elle|on|"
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
quelqu'un equipe groupe suite preference general generale entreprise societe boite structure""".split())


def _sujet_libre(p: str) -> str:
    """Le métier dit hors lexique, dans la forme sans accents. "" au moindre doute."""
    for motif in (_SUITE_DE, _APPRENDRE, _JE_SUIS, _EN_TETE_SUJET):
        for m in motif.finditer(p):
            dit = re.sub(r"^(?:[dl]')+", "", _COUPE.sub("", m.group(1))).strip(" '-")
            mots = dit.split()
            while mots and (so.pays_dans(mots[-1], phrase=False) or mots[-1] in ("de", "d", "du", "des", "la", "le", "et", "les")):
                mots.pop()
            utiles = [w for w in mots if w not in pertinence._VIDES]
            if not utiles or len(" ".join(mots)) < 3 or utiles[0] in _PAS_UN_METIER or utiles[0] in pertinence._GENERIQUES \
                    or so.pays_dans(" ".join(mots), phrase=False):
                continue
            return " ".join(mots[:5])
    return ""


def _domaine(texte: str, p: str) -> str:
    """Le lexique d'abord ; la phrase le complète (« banque finance ») ou le remplace."""
    if "banque mondiale" in p:               # l'institution, pas le métier
        return ""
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


_JE_SUIS_A = re.compile(r"\bje\s+(?:suis|vis|habite|reside|travaille|bosse|etudie)\b")
_LIEU = re.compile(r"\b(?:a|au|aux|en)\s+([\w'-]+(?:\s+[\w'-]+)?)")
_MOUVEMENT = re.compile(r"\b(?:partir|aller|veux|voudrais|cherche|etudier|travailler|rejoindre|visa|vers|"
                        r"immigrer|aimerais|postuler|bourse)\b")
# Réponses courtes à « qu'est-ce qui t'aiderait ? », avec les mots que nos questions proposent.
_REPONSE_OBJECTIF = (
    ("orientation", re.compile(r"\b(?:y\s+voir\s+clair|la\s+suite|changer|orienter|orientation)\b")),
    ("étudier", re.compile(r"\b(?:continuer|poursuivre|au\s+pays)\b")),
    ("formation", re.compile(r"\b(?:apprendre|metier\s+plus\s+vite|monter\s+en\s+niveau)\b")),
    ("emploi", re.compile(r"\b(?:poste|autre\s+pays|ailleurs)\b")),
)
_ICI = re.compile(r"\b(?:ici|sur\s+place|chez\s+moi|au\s+pays|mon\s+pays|la\s+ou\s+je\s+suis|local\w*)\b")
_NIVEAU_VISE = re.compile(r"\b(licence|master|doctorat|bts)\b")
# « licence en droit » répond « droit » à la question du domaine ; « la gestion de paie » se garde entier.
_DEVANT = re.compile(r"^(?:(?:dans|en|le|la|les|du|de|des|un|une|au|aux|plutôt|plutot|licence|master|bts|doctorat|"
                     r"[123]|domaine|secteur)\s+|[ld]['’])+", re.I)
_SANS_AVIS = re.compile(r"\b(?:peu\s+importe|n'importe|nimporte|partout|tous?|toutes?|aucune?\s+idee|"
                        r"(?:je\s+)?(?:ne\s+)?sais\s+pas|jsp|pas\s+encore)\b")
_SALUT = re.compile(r"^(?:bonjour|bonsoir|salut|hello|hi|hey|coucou|cc|yo|slt|bjr|bsr|akwaba|bonne\s+annee)"
                    r"(?:\s+(?:nexmove|a\s+(?:toi|tous|vous)|monsieur|madame|mr|mme|cher\w*))*\W*$")


_MERCI = re.compile(r"^(?:ok\s+|oh\s+)?(?:merci|thanks?)(?:\s+(?:beaucoup|bien|infiniment|a\s+(?:toi|vous)|bcp|nexmove))*\W*$")


def est_un_merci(texte: str) -> bool:
    return bool(_MERCI.match(re.sub(r"[^\w\s']", " ", plie(texte)).strip()))


def est_un_salut(texte: str) -> bool:
    """« Bonjour », « cc NexMove 👋 » : la personne ouvre la porte, elle ne demande encore rien."""
    return bool(_SALUT.match(re.sub(r"[^\w\s']", " ", plie(texte)).strip()))


def _objectif(p: str, reponse: bool) -> str:
    if (m := _EN_TETE.match(p)) and not reponse:
        return {"job": "emploi", "poste": "emploi", "alternance": "stage"}.get(m.group(1), m.group(1))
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
    if not domaine:
        domaine = next((m for m in re.findall(r"[\w-]{4,}", str(texte).lower())
                        if plie(m) in lexique and not any(nu.search(plie(m)) for _, _, nu, _ in _RE_OBJECTIF)), "")
    if domaine:
        out["domaine"] = domaine
        if not situation and re.search(r"\b(?:je\s+suis|moi\s+c'?est|je\s+fais)\b", p):
            situation = "metier" if _ATELIER.search(p) else "pro"
    if situation in ("", "en_poste") and _ATELIER.search(p) and not re.search(r"\b(?:apprendre|devenir)\b", p):
        situation = "metier"
    if situation:
        out["situation"] = situation

    vises, nommes = so.destinations(texte), so.pays_dans(texte) or so.pays_dans(texte, phrase=False)
    vit = [x for x in nommes if x not in vises]
    if vises and (ou := _JE_SUIS_A.search(p)):
        # « Infirmière à Parakou » dit où l'on est, pas où l'on va. On ne lit que les mots placés
        # AVANT le lieu : « plombier à Porto-Novo, je veux gagner plus » ne veut partir nulle part.
        for m in _LIEU.finditer(p, ou.end()):
            la = [x for x in so.pays_dans(m.group(1), phrase=False) if x in vises]
            if la and not _MOUVEMENT.search(p[ou.end():m.start()]):
                vit, vises = vit + la, [x for x in vises if x not in la]
    if vit:
        out["vit"] = vit[0]
    if vises:
        out["pays"] = vises[:4]

    # À « où en es-tu ? », « un emploi » répond ; « étudiante en licence » dit où l'on en est.
    objectif = _objectif(p, reponse=court and (attend == "objectif" or (
        attend == "situation" and not situation and len(p.split()) <= 3)))
    if "campus france" in p:                 # la plateforme dit à elle seule le but et le pays
        objectif, vises = objectif or "étudier", vises or ["fr"]
        out["pays"] = vises[:4]
    if not objectif and situation == "sans_emploi":
        objectif = "emploi"
    if objectif:
        out["objectif"] = objectif
    if (m := _NIVEAU_VISE.search(p)) and objectif in ("bourse", "étudier"):
        out["vise"] = m.group(1)
    if _PARTIR.search(p):
        out["partir"] = True
    if _DISTANCE.search(p):
        out["distance"] = True

    # Une réponse courte à une question précise vaut réponse, même hors lexique.
    if attend and court and "?" not in texte and not est_un_salut(texte):
        if _SANS_AVIS.search(p) or (attend == "pays" and _ICI.search(p) and not vises and not vit):
            out["sans_avis"] = attend
        elif attend == "domaine" and not tiers and not re.search(rf"\bje\b|\bj'|\b{_VEUT}\b", p) and not (vises or vit):
            dit = _DEVANT.sub("", re.sub(r"\s+", " ", texte).strip(" .!"))[:60]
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
    "projet": "De quoi ton projet a-t-il besoin d'abord\u00a0: un financement, ou une formation\u00a0?",
    "partir": "Tu veux partir pour étudier ou pour travailler\u00a0? Ce ne sont ni les mêmes pays, ni les mêmes papiers.",
}
_Q_DOMAINE = {
    "emploi": "Dans quel métier ou quel domaine\u00a0?",
    "stage": "Un stage dans quel domaine\u00a0?",
    "bourse": "Une bourse pour étudier quoi, et à quel niveau (licence, master, doctorat)\u00a0?",
    "étudier": "Tu veux étudier quoi, et tu pars de quel niveau\u00a0?",
    "formation": "Tu veux apprendre quoi, exactement\u00a0?",
    "financement": "Ton projet est dans quel domaine\u00a0?",
}
_Q_PAYS = {
    "emploi": "Tu es dans quel pays\u00a0? Et tu cherches là où tu es, ailleurs, ou à distance\u00a0?",
    "stage": "Tu es dans quel pays, et tu cherches un stage là-bas ou ailleurs\u00a0?",
    "étudier": _Q_OU,
    "financement": "Ton projet est dans quel pays\u00a0?",
}
# La même question, posée au sujet de quelqu'un d'autre.
_Q_TIERS_SUITE = {"objectif": "Qu'est-ce que cette personne cherche d'abord\u00a0: un emploi, un stage, une bourse, une formation\u00a0?",
                  "domaine": "Dans quel domaine, et avec quel diplôme ou quelle expérience\u00a0?",
                  "pays": "Dans quel pays est cette personne, et cherche-t-elle là ou ailleurs\u00a0?"}


def prochaine_question(faits: dict, poses=(), pays_connu: bool = False) -> tuple:
    """(clé, question) la plus utile pour CETTE personne, ou ("", "") s'il n'y a rien à demander.

    `poses` : clés déjà demandées. `pays_connu` : l'indicatif du numéro dit déjà où elle vit.
    """
    f = faits or {}
    if len([x for x in poses if x != "situation"]) >= QUESTIONS_MAX:     # l'accueil n'en est pas une
        return "", ""
    regle = set(poses) | set(f.get("sans_avis", []))
    objectif, situation, tiers = f.get("objectif"), f.get("situation"), f.get("tiers")

    def ou_tiers(cle, texte):
        return cle, (_Q_TIERS_SUITE.get(cle, texte) if tiers else texte)

    if not objectif and "objectif" not in regle:
        if situation in _Q_OBJECTIF:
            return ou_tiers("objectif", _Q_OBJECTIF[situation])
        if f.get("partir") or f.get("pays"):
            return ou_tiers("objectif", _Q_OBJECTIF["partir"])
        if f.get("domaine"):
            return ou_tiers("objectif", _Q_OBJECTIF["pro"])
        if tiers:
            return "objectif", _Q_TIERS
        # On vient de demander « où en es-tu ? » et la personne ne sait pas : répéter ne sert à rien.
        return ("situation", _Q_SITUATION) if "situation" not in regle else ("gouts", _Q_GOUTS) if "gouts" not in regle else ("", "")
    if objectif in _Q_DOMAINE and not f.get("domaine") and "domaine" not in regle:
        return ou_tiers("domaine", _Q_DOMAINE[objectif])
    if objectif in _Q_PAYS and "pays" not in regle and not (f.get("pays") or f.get("distance")):
        if f.get("partir"):                  # « dans un autre pays » : savoir d'où l'on part ne suffit pas
            return ou_tiers("pays", _Q_OU)
        if objectif == "étudier" or not (f.get("vit") or (pays_connu and not tiers)):
            return ou_tiers("pays", _Q_PAYS[objectif])
    return "", ""


# ── 3. Agir avec ce qu'on a ─────────────────────────────────────────────────────────────────
def _noms(isos) -> str:
    return ", ".join(so.nom_pays(i) for i in (isos or []) if so.nom_pays(i))


def _ou(f: dict, ici: str = "") -> str:
    """Où chercher : le pays visé, sinon l'étranger si elle veut partir, sinon là où elle vit.
    `ici` : le pays de son numéro, jamais appliqué à un proche dont on ne sait rien."""
    return _noms(f.get("pays")) or ("à l'étranger" if f.get("partir") else "") \
        or _noms([f["vit"]] if f.get("vit") else []) or ("" if f.get("tiers") else ici)


def commande(faits: dict, ici: str = "") -> str:
    """La commande qui sert CETTE personne avec ce qu'elle a dit, "" si c'est encore trop vague."""
    f = faits or {}
    objectif, domaine = f.get("objectif"), f.get("domaine", "")
    pays = _ou(f, ici)
    # « peu importe » est une réponse : on cherche large, on n'attend plus une précision.
    large = "domaine" in f.get("sans_avis", [])
    if objectif in ("emploi", "stage"):
        bouts = [objectif, domaine, "à distance" if f.get("distance") else pays]
        return "/mobilite " + " ".join(b for b in bouts if b) if domaine or f.get("pays") or f.get("distance") or large else ""
    if objectif == "bourse":
        return "/mobilite " + " ".join(b for b in ("bourse", f.get("vise"), domaine, _noms(f.get("pays"))) if b)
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


def a_retenir(faits: dict) -> bool:
    """De quoi envoyer des alertes utiles : un but que la veille sait servir, et un domaine.
    Jamais pour quelqu'un d'autre, ni pour un collégien ou un lycéen (voir confidentialité § 9)."""
    f = faits or {}
    return bool(f.get("objectif") in ("emploi", "stage", "bourse", "étudier") and f.get("domaine")
                and not f.get("tiers") and f.get("situation") not in ("college", "lycee"))


def en_bref(faits: dict, ici: str = "") -> str:
    """« stage · comptabilité · Togo » : de quoi vérifier d'un coup d'œil ce qui a été compris."""
    f = faits or {}
    libelles = {"étudier": "études"}
    bouts = [libelles.get(f.get("objectif"), f.get("objectif") or ""), f.get("domaine", ""),
             "à distance" if f.get("distance") else _ou(f, ici if f.get("objectif") in ("emploi", "stage") else "")]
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
             _noms(n.get("pays")) or _noms([n["vit"]] if n.get("vit") else [])]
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
    if f.get("objectif") in ("emploi", "stage"):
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


def bienvenue(source: str = "", pays: str = "", parraine: bool = False) -> str:
    """Le premier message, selon ce que l'on sait SANS rien demander : le bouton cliqué,
    l'indicatif du numéro, l'invitation d'un proche.

    Pas de boutons, et c'est un choix du Propriétaire (12/12/2026) : ils conditionnent la réponse
    et ne laissent pas de place à qui veut juste discuter. Ni CV exigé, ni procédure en vitrine.
    Le nom du compte n'y figure pas : cet accueil entre dans la conversation envoyée au modèle, et
    la page de confidentialité promet que ce nom n'y part pas.
    """
    tete = "👋 *Bienvenue sur NexMove.*\n\n"
    if parraine:
        tete += "Un proche t'a invité ici. "
    lieu = str(source or "").lower().rsplit("_", 1)[-1]
    if lieu in _VENU_POUR:
        return tete + _VENU_POUR[lieu]
    msg = tete + ("Je suis ton conseiller\u00a0: emploi, études, bourses, CV, ici ou ailleurs.\n\n"
                  "*Dis-moi simplement où tu en es*, avec tes mots, ou pose-moi ta question. "
                  "La suite dépend de ta réponse.\n" + _RIEN_A_ENVOYER)
    if pays:
        msg += (f"\n\n📍 _Ton numéro indique\u00a0: {pays}. Je commencerai par là. "
                "Tu vis ailleurs, ou tu vises un autre pays\u00a0? Dis-le-moi._")
    return msg + "\n\n" + _CV_SI_TU_VEUX


def suite(faits: dict, cv: bool = False) -> str:
    """Les gestes utiles APRÈS l'inscription, pour ce profil. Ils étaient les mêmes pour tous :
    un comptable de Lomé se voyait proposer Campus France et les écoles."""
    f = faits or {}
    objectif, vise = f.get("objectif"), (f.get("pays") or [""])[0]
    gestes = ["/veille (de nouvelles offres)"]
    if objectif in ("emploi", "stage", "télétravail"):
        gestes.append("/postuler <poste> (CV et lettre)" if cv else "/creercv (ton CV en cinq questions)")
        gestes.append("/simulation (s'entraîner à l'entretien)")
    elif objectif in ("étudier", "bourse"):
        gestes.append({"fr": "/campusfrance (la procédure pas à pas)", "ca": "/canada (la procédure pas à pas)"}.get(
            vise, f"/procedure {so.nom_pays(vise)}" if vise else "/ecoles <domaine>"))
        gestes.append("/chances <programme> (où tu te situes)")
    else:
        gestes.append("/orientation (faire le point)")
    return "▶️ *Pour toi, maintenant\u00a0:*\n" + "\n".join("• " + g for g in gestes) + "\n_Tout le reste est dans /menu._"
