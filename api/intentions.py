"""Lire l'INTENTION d'une phrase libre : quelle commande la personne aurait-elle tapée ?

Module PUR (aucun réseau, aucun LLM, aucune session). Sorti de `main.py` le 27/12/2026 (v4.93), tel quel : l'ordre des
règles compte autant que les règles. Rend "" quand rien n'est sûr : le conseiller répond alors.
"""
import re

import genres
import langage
import orientation as ori
import pertinence
import routage as rt
import sources_officielles as so
from recherche import _METIERS_ET_DOMAINES


_URL_RE = re.compile(r"https?://[^\s<>()\[\]{}\"']+", re.I)

# Un prix qui n'est pas le nôtre : « le compte bloqué, c'est combien » recevait nos tarifs.
_AUTRE_PRIX_RE = re.compile(
    r"\b(?:compte\s+bloqu|visa|billet|passeport|loyer|logement|chambre|scolarit|tcf|delf|ielts|toefl|salaire|concours|"
    r"inscription|universit|[ée]cole|master|licence|bourse|formation|certificat|caution|assurance|dossier|campus|"
    r"proc[ée]dure|traducti|l[ée]galisa|contrat|poste)")

_PREP = r"(?:aux|au|pour|chez|sur|dans|des|du|[àa]|en|de|l[ea']?s?)"   # multi-car d'abord (sinon « au » -> « u »)

_ENTR = r"l['’\s]\s*entretien|entretien"   # « l'entretien », « l entretien » ou « entretien »

_NL_INTENTS = [
    # Simulation d'entretien (AVANT /entretien : « entretien blanc » = simulation)
    ("simulation",
     re.compile(r"\b(simulation|entretien\s+blanc|simule\w*\s+(un\s+)?entretien|simuler\s+(un\s+)?entretien|"
                r"entra[îi]ne?[ -]?moi\s+(" + _PREP + r"\s+)?(" + _ENTR + r"))", re.I),
     "/simulation", False, None, None),
    # Préparation d'entretien (conseils) — distinct de la simulation
    ("entretien",
     re.compile(r"(pr[ée]pare\w*[ -]?(moi\s+)?(" + _PREP + r"\s+)?(" + _ENTR + r")|conseils?\s+(" + _PREP + r"\s+)?(" + _ENTR + r")|"
                r"pr[ée]paration\s+(" + _PREP + r"\s+)?(" + _ENTR + r")|r[ée]ussir\s+(mon\s+)?entretien|coach\w*\s+entretien)", re.I),
     "/entretien", True, re.compile(r".*?entretien\s*", re.I), None),
    # La chaîne WhatsApp. « chaîne » seule ne suffit pas : on travaille aussi à la chaîne, dans la chaîne du froid ou une chaîne de télé.
    ("chaine",
     re.compile(r"\bcha[iî]nes?\s+(?:(?:sur|de|du)\s+)?(?:whats?\s?app?|wh?ats?app?|wa|nex\s?move)\b|"
                r"\b(?:votre|vos|ta|tes)\s+cha[iî]nes?\b|\b(?:vous\s+avez|tu\s+as|y\s*a[ -]?t[ -]?il|il\s+y\s+a)\s+une\s+cha[iî]ne\s*\??\s*$|"
                r"\b(?:lien|suivre|rejoindre|m['’]abonner\s+[àa])\s+(?:de\s+)?la\s+cha[iî]ne\s*(?:\?|svp|stp|s['’]il.*)?\s*$", re.I),
     "/chaine lien", False, None, re.compile(r"\b(?:production|montage|logistique|froid|approvisionnement|t[ée]l[ée]|h[ôo]tel|magasin)", re.I)),
    # Mes candidatures / suivi
    ("mescandidatures",
     re.compile(r"\b(mes\s+candidatures?|mon\s+suivi|mes\s+suivis|o[ùu]\s+en\s+(sont|est)\s+(mes\s+candidatures?|ma\s+candidature)|"
                r"ce\s+que\s+j['’]ai\s+postul\w*|mon\s+pipeline|mes\s+postulations|suivre\s+mes\s+candidatures?)\b", re.I),
     "/mescandidatures", False, None, None),
    # Mes chances / admissibilité
    ("chances",
     re.compile(r"\b(mes\s+chances?|quelles?\s+(sont\s+)?(mes\s+)?chances?|ai[ -]?je\s+(une|mes|des)?\s*chances?|"
                r"suis[ -]?je\s+admissible|admissibilit[ée]|mes\s+chances?\s+d['’]admission|"
                r"est[ -]?ce\s+que\s+je\s+(peux\s+l['’]avoir|serai\w*\s+pris\w*|ai\s+une\s+chance))\b", re.I),
     "/chances", True, re.compile(r".*?(chances?|admissible|admissibilit[ée])\s*(d['’]admission)?\s*" + _PREP + r"?\s*", re.I), None),
    # Compatibilité poste/compétences
    ("compatibilite",
     re.compile(r"\b(compatibilit[ée]|mon\s+score\s+(pour|sur|avec)|est[ -]?ce\s+que\s+je\s+corresponds?\s+" + _PREP + r"?\s*(poste|l['’]offre)|"
                r"suis[ -]?je\s+fait\w*\s+pour|je\s+match\w*\s+(avec\s+)?(le\s+)?poste)\b", re.I),
     "/compatibilite", True, re.compile(r".*?(compatibilit[ée]|score|corresponds?|match\w*)\s*" + _PREP + r"?\s*", re.I), None),
    # Dossier (projet d'études / candidature)
    ("dossier",
     re.compile(r"\b(mon\s+dossier|dossier\s+(complet|de\s+candidature|d['’][ée]tudes?)|pr[ée]pare\w*\s+(mon\s+)?dossier|"
                r"monte\w*\s+(un\s+)?dossier|constitue\w*\s+(un\s+)?dossier|monter\s+mon\s+dossier)\b", re.I),
     "/dossier", True, re.compile(r".*?dossier\s*(complet|de\s+candidature|d['’][ée]tudes?)?\s*" + _PREP + r"?\s*", re.I), None),
    # Tarifs / abonnement / paiement
    ("offres",
     re.compile(r"\b(tarifs?|les\s+prix|combien\s+[çc]a\s+co[ûu]te|c['’]est\s+combien|abonnements?|les\s+formules?|"
                r"premium\s+combien|passer\s+(en\s+|au\s+)?premium|je\s+veux\s+payer|souscrire|m['’]abonner)\b", re.I),
     "/offres", False, None, _AUTRE_PRIX_RE),
    # Postuler (générer CV + lettre pour une cible) — LARGE, donc EN DERNIER.
    # Exclu : « comment postuler » (déjà géré) et les recherches (« cherche/trouve des offres »).
    ("postuler",
     re.compile(r"\b(je\s+veux\s+postuler|postule[rz]?|postuler|candidate[rz]?|candidater|"
                r"pr[ée]pare\w*\s+ma\s+candidature|g[ée]n[èe]re\w*\s+(mon|ma|un|une)\s+(cv\s+et\s+(la\s+)?lettre|lettre|candidature)|"
                r"fais[ -]?moi\s+(un\s+)?cv\s+et\s+(une\s+)?lettre)\b", re.I),
     "/postuler", True,
     re.compile(r".*?(je\s+veux\s+postuler|postule[rz]?|postuler|candidate[rz]?|candidater|ma\s+candidature)\s*" + _PREP + r"?\s*", re.I),
     # Exclusions. « postuler » dans une subordonnée ne demande PAS de candidater :
     # « est-ce qu'il reste des programmes au Canada auxquels je peux postuler ? » demande
     # ce qui EXISTE. Vu en vrai : la phrase partait en /postuler avec une cible vide.
     re.compile(r"\bcomment\b|\bcherch\w+\b|\btrouve\w*\b|\bdes\s+offres?\b|\bune\s+offre\b"
                r"|\b(est[- ]ce\s+qu|y\s+a[- ]t[- ]il|il\s+reste|reste[- ]t[- ]il|quels?\s+sont|"
                r"quelles?\s+sont|existe[- ]t[- ]il|il\s+y\s+a[- ]t[- ]il)\b"
                r"|\b(auquel|auxquels?|[àa]\s+laquelle|auxquelles)\b"
                r"|\b(encore|toujours)\s+(ouvert\w*|possible|dispo\w*)\b", re.I)),
]


def _nl_intent_route(low: str, t: str) -> str:
    """Route une intention critique en commande (+ argument), via la table _NL_INTENTS."""
    for _name, trig, cmd, takes_target, lead, exclude in _NL_INTENTS:
        if exclude and exclude.search(low):
            continue
        if not trig.search(low):
            continue
        if not takes_target:
            return cmd
        cible = re.sub(lead, "", t, count=1).strip(" ?.:!,") if lead else ""
        # Nettoie « je veux / pour moi / stp » résiduels en tête de la cible.
        cible = re.sub(r"^(je\s+veux|j['’]aimerais|j['’]voudrais|je\s+souhaite|pour\s+moi|moi|stp|svp)\s+", "", cible, flags=re.I).strip()
        return (cmd + " " + cible).strip()
    return ""

# ── La même famille, deux membres de plus (grep du 18/12/2026) ──────────────────────────
# Le routeur jetait aussi le CHIFFRE et les PAGES. « Il faut le mettre à 500 ko » partait en
# /compresser sans taille : on compressait vers 2 Mo par défaut, le site refusait de nouveau
# le fichier, et la personne concluait que l'outil ne marche pas. « Découpe les pages 2-5 »
# s'entendait répondre « Indique les pages à garder ».
_POIDS_CIBLE_RE = re.compile(
    r"\b(?:[àa]|sous|max(?:imum)?|moins\s+de|en\s+dessous\s+de|pas\s+plus\s+de)\s*"
    r"(\d{1,5})\s*(ko|kb|mo|mb|m|k)\b", re.I)

_PAGES_RE = re.compile(
    r"\bpages?\s*(?:n[o°]\s*)?((?:\d{1,4}\s*(?:-|\u2013|[àa]|to)\s*\d{1,4}|\d{1,4})"
    r"(?:\s*(?:,|et|\+)\s*(?:\d{1,4}\s*(?:-|\u2013|[àa]|to)\s*\d{1,4}|\d{1,4}))*)", re.I)


def _poids_cible_ko(t: str) -> str:
    """La taille VISÉE, en Ko, telle que la personne l'a dite — « » si elle n'a dit qu'un
    poids ACTUEL (« mon pdf fait 8 Mo »), qui n'est pas une cible : compresser vers 8 Mo ne
    ferait rien du tout."""
    m = _POIDS_CIBLE_RE.search(str(t or ""))
    if not m:
        return ""
    n, unite = int(m.group(1)), m.group(2).lower()
    ko = n * 1000 if unite in ("mo", "mb", "m") else n
    return str(max(100, min(20000, ko)))


def _pages_demandees(t: str) -> str:
    """« les pages 1 à 3 et 7 » -> « 1-3,7 », la forme que /decouper attend."""
    m = _PAGES_RE.search(str(t or ""))
    if not m:
        return ""
    spec = re.sub(r"\s*(?:-|\u2013|[àa]|to)\s*", "-", m.group(1), flags=re.I)
    spec = re.sub(r"\s*(?:,|et|\+)\s*", ",", spec, flags=re.I)
    return re.sub(r"\s+", "", spec)


def _outil_depuis_probleme(low: str, t: str = "") -> str:
    """Quel outil résout le problème décrit ?

    Les gens ne demandent pas « /compresser » : ils disent « mon pdf est trop lourd » ou
    « le site refuse mon fichier ». Aucune de ces phrases n'avait de route, elles partaient
    toutes au modèle. C'est pourtant le cas le plus simple à trancher dans le code : le
    vocabulaire est fermé (fichier, pdf, image, page, texte) et les verbes sont peu nombreux.
    """
    fichier = r"(pdf|fichier|document|doc|scan|image|photo|capture)"
    regles = (
        # Alléger : le besoin est dit par le poids, pas par le verbe.
        (rf"\b{fichier}\b[^.?!]{{0,30}}\b(trop\s+(lourd\w*|gros\w*|volumineu\w*)|d[ée]passe|refus[ée]|"
         rf"accepte\s+pas|passe\s+pas|r[ée]dui\w*|all[ée]g\w*|compress\w*)\b"
         rf"|\b(trop\s+(lourd\w*|gros\w*|volumineu\w*)|r[ée]dui\w*\s+(la\s+taille|le\s+poids)|all[ée]g\w*|compress\w*)\b[^.?!]{{0,30}}\b{fichier}\b"
         # Le verbe AVANT le fichier (« réduis mon pdf à 2 Mo », « allège ce document ») :
         # cet ordre-là n'avait aucune règle, et c'est le plus naturel à l'oral.
         rf"|\b(r[ée]dui\w*|all[ée]g\w*|compress\w*|refus\w*|accepte\s+pas|veut\s+pas|passe\s+pas|bloqu\w*)\b[^.?!]{{0,25}}\b{fichier}\b"
         # Un POIDS VISÉ dit explicitement, sur une pièce de dossier (« mon cv pèse 8 Mo,
         # le site veut moins de 2 Mo »). L'unité lève toute ambiguïté avec « raccourcir ».
         rf"|\b(cv|curriculum|lettre|relev[ée]|attestation|dipl[oô]me|{fichier})\b[^.?!]{{0,60}}"
         rf"\b([àa]|sous|max(imum)?|moins\s+de|pas\s+plus\s+de)\s*\d{{1,5}}\s*(ko|kb|mo|mb)\b", None),
        # Assembler : « mettre mes diplômes scannés dans un seul document » ne contient
        # ni « fusionner » ni « pdf ». C'est « un seul » qui porte le sens.
        (r"\b(fusionn\w*|regroup\w*|assembl\w*|r[ée]uni\w*|joindre|mettre\s+ensemble|combin\w*)\b"
         r"[^.?!]{0,30}\b(pdf|fichiers?|documents?|pages?)\b"
         r"|\b(deux|2|plusieurs|mes|tous\s+mes)\b[^.?!]{0,40}\b(dans|en)\s+un\s+seul\s+(pdf|fichier|document)\b"
         r"|\b(deux|2|plusieurs|mes)\s+pdf\b[^.?!]{0,20}\b(en\s+un|ensemble)\b", "/fusionner"),
        # Images -> PDF
        (r"\b(photos?|images?|captures?)\b[^.?!]{0,30}\b(en\s+pdf|vers\s+pdf|en\s+un\s+pdf|format\s+pdf)\b"
         r"|\b(transform\w*|convert\w*|mettre|passer)\b[^.?!]{0,25}\b(photos?|images?)\b[^.?!]{0,20}\bpdf\b", "/enpdf"),
        # PDF -> images
        (r"\bpdf\b[^.?!]{0,25}\b(en\s+images?|en\s+photos?|en\s+png|en\s+jpg)\b", "/enimages"),
        # Extraire le texte (OCR). « lire ce qui est écrit sur la photo » ne dit pas « texte ».
        (r"\b(r[ée]cup[ée]r\w*|extrai\w*|sortir|copier|lire|avoir)\b[^.?!]{0,25}\ble\s+texte\b"
         r"|\btexte\s+d'?une?\s+(photo|image|capture|scan|pdf)\b|\bocr\b"
         r"|\b(lire|d[ée]chiffrer|savoir)\b[^.?!]{0,30}\b(ce\s+qui\s+est\s+[ée]crit|ce\s+qu'?il\s+y\s+a\s+[ée]crit)\b"
         r"|\bce\s+qui\s+est\s+[ée]crit\b[^.?!]{0,20}\b(photo|image|capture|scan|document|pdf)\b", "/extraire"),
        # Découper
        (r"\b(d[ée]coup\w*|extrai\w*|s[ée]par\w*|gard\w*)\b[^.?!]{0,25}\b(pages?)\b", "/decouper"),
        # Traduire. « mets ça en anglais » ne contient pas le mot « traduire ».
        (r"\b(tradui\w*|traduction)\b"
         r"|\b(mets?|mettre|passe[rz]?|convertis?)\b[^.?!]{0,20}\ben\s+(anglais|fran[çc]ais|espagnol|allemand|portugais)\b"
         r"|\b(version|dis[- ]le)\b[^.?!]{0,15}\ben\s+(anglais|fran[çc]ais|espagnol)\b", "/traduire"),
    )
    for motif, cmd in regles:
        if re.search(motif, low):
            if cmd == "/decouper":
                return ("/decouper " + _pages_demandees(t or low)).strip()
            if cmd == "/compresser":
                return ("/compresser " + _poids_cible_ko(t or low)).strip()
            if cmd == "/traduire":
                # Le message voyage AVEC la commande, tel quel : le routeur ne lit pas la
                # demande, il la transmet. Sans ça, le texte ET la langue sont perdus, et
                # on réclame à quelqu'un ce qu'il vient de donner.
                return ("/traduire " + (t or low)).strip()
            if cmd:
                return cmd
            # Alléger : image ou document ?
            if re.search(r"\b(image|photo|capture)s?\b", low):
                return "/compresserimage"
            return ("/compresser " + _poids_cible_ko(t or low)).strip()
    return ""

# Tournures par lesquelles quelqu'un INTERROGE une limite du bot au lieu de lui demander d'agir.
# Uniquement des formes négatives ou interrogatives sur l'obligation : une demande directe
# (« tu peux me créer un CV ? ») ne doit surtout pas tomber dedans.
_QUESTION_LIMITE_RE = re.compile(
    r"\btu\s+(?:ne\s+|n'?)?peux\s+pas\b"
    r"|\btu\s+n'?es\s+pas\s+capable\b"
    r"|\btu\s+(?:ne\s+)?sais\s+pas\b"
    r"|\b(?:ce\s+n'?est|c'?est)\s+pas\s+(?:possible|faisable)\b"
    r"|\b(?:c'?est|il\s+est)\s+oblig\w+\b"
    r"|\bobligatoire\b"
    r"|\bpourquoi\s+tu\b"
    r"|\bon\s+(?:ne\s+)?peut\s+pas\b",
    re.IGNORECASE)

# ── « Tu sais quoi de la bourse ICP Connect ? » n'est pas « trouve-moi des bourses » ──────
# Constat du 12/12/2026, capture du Propriétaire. Le mot « bourse » suffisait à router la
# phrase en `/mobilite <toute la phrase>` : le bot n'a jamais essayé de répondre à la
# question posée, il a lancé une recherche générique et servi « Bourses d'études 2026 au
# Bénin · 71/100 » — une offre qui n'a RIEN à voir avec ICP Connect, présentée avec un score
# de pertinence comme si c'était la réponse. C'est la même faute que le bandeau AUF du
# 06/12 : fabriquer une correspondance et la donner pour un résultat.
#
# Ce qui suit sépare les deux cas. L'erreur CHÈRE ici est le faux positif : détourner une
# vraie recherche casserait l'usage principal du produit. La détection est donc étroite, et
# mesurée sur deux lots écrits à la main (12 questions nommées, 16 vraies recherches) :
# 12/12 et 16/16, zéro faux positif.
_CATEG_PROG = (r"(?:bourse|bourses|programme|concours|école|ecole|université|universite|"
               r"fondation|appel|appels|prix|subvention|formation|master|licence|stage)")

_CADRE_PROG_RE = re.compile(
    r"^\W*(?:tu\s+sais\s+quoi\s+(?:de|sur)|que\s+sais[-\s]?tu\s+(?:de|sur)"
    r"|qu'?est[-\s]?ce\s+que\s+tu\s+sais\s+(?:de|sur)"
    r"|(?:est[-\s]?ce\s+que\s+)?tu\s+connais|connais[-\s]?tu"
    r"|parle[-\s]?moi\s+(?:de|du|des|sur)|dis[-\s]?moi\s+(?:ce\s+que\s+tu\s+sais\s+)?(?:de|du|sur)"
    r"|(?:tu\s+as\s+|as[-\s]?tu\s+)?(?:des?\s+)?(?:info|infos|information|informations|renseignements)\s+sur"
    r"|c'?est\s+quoi|qu'?est[-\s]?ce\s+que|c'?est\s+fiable|ça\s+existe|ca\s+existe)\s*"
    r"(?:(?:le|la|les|l'|du|de\s+la|de\s+l'|des|de|un|une|ce|cette)\s+)*"
    r"(?:" + _CATEG_PROG + r"\s+)?"
    r"(?:(?:le|la|les|l'|du|de\s+la|des|de|un|une)\s+)*"
    r"(?P<nom>.+?)\s*[\?\.!]*$", re.IGNORECASE)

# Le nom SEUL devant la question, sans mot de catégorie : « ICP Connect, c'est fiable ? ».
# Plus permissif, donc réservé aux noms qui portent un signal fort (sigle ou capitale) —
# la vérification est faite plus bas, dans _nom_programme.
_CADRE_PROG_NU_RE = re.compile(
    r"^\W*(?P<nom>[^?.!,]{2,60}?)\s*,?\s*(?:c'?est\s+quoi|c'?est\s+fiable|ça\s+vaut\s+quoi"
    r"|ça\s+existe|tu\s+connais)\s*[\?\.!]*$", re.IGNORECASE)

# « Salut, », « slt », « bonjour. », « merci. », « et » : des politesses et des liaisons qui
# n'apportent rien au sens mais décalaient le début de la phrase, donc cassaient l'ancrage.
_POLITESSE_RE = re.compile(
    r"^(?:\s*(?:salut|slt|bjr|bonjour|bonsoir|coucou|cc|hello|hey|yo|merci|ok|d'?accord"
    r"|s'?il\s+te\s+pla[iî]t|svp|et|donc|alors|du\s+coup)\b[\s,!.:;]*)+", re.IGNORECASE)

# La question réduite à sa plus simple expression : « la bourse Eiffel ? ». Aucun verbe, juste
# un point d'interrogation. Très permissif, donc le signal fort (sigle ou capitale) y est
# obligatoire, comme pour le cadre nu.
_CADRE_PROG_COURT_RE = re.compile(
    r"^\W*(?:(?:le|la|les|l'|ce|cette)\s+)?(?:" + _CATEG_PROG + r")\s+"
    r"(?P<nom>[^?.!]{2,60}?)\s*\?+\s*$", re.IGNORECASE)

# L'autre tournure : le nom vient AVANT la question (« la bourse Eiffel, c'est quoi ? »).
_CADRE_PROG_FIN_RE = re.compile(
    r"^\W*(?:(?:le|la|les|l'|ce|cette)\s+)?(?:" + _CATEG_PROG + r")\s+"
    r"(?P<nom>.+?)\s*,?\s*(?:c'?est\s+quoi|ça\s+(?:marche|vaut\s+quoi)|c'?est\s+fiable"
    r"|tu\s+connais|ça\s+existe)\s*[\?\.!]*$", re.IGNORECASE)

# Un message qui DEMANDE de chercher reste une recherche, même tourné en question.
_DEMANDE_RECHERCHE_RE = re.compile(
    r"\b(?:trouve|cherche|recherche|propose|montre|donne|liste|envoie|sors)[-\s]?(?:moi|nous)?\b"
    r"|\b(?:je\s+(?:veux|cherche|voudrais|souhaite)|j'?aimerais)\b"
    r"|\b(?:des|quelques|plusieurs|d'?autres)\s+" + _CATEG_PROG + r"\b", re.IGNORECASE)

# Un programme n'appartient à personne : « tu connais mon CV ? » parle de l'utilisateur.
_POSSESSIF_PROG_RE = re.compile(
    r"\b(?:mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|leur|leurs)\b", re.IGNORECASE)

# Les mots de liaison ne comptent pas pour juger si le reste est générique : sans cela,
# « c'est quoi les études en France » passait, parce que « en » n'est dans aucune liste.
_LIAISON_PROG = {"en", "de", "du", "des", "au", "aux", "a", "à", "pour", "le", "la", "les",
                 "l", "dans", "sur", "et", "ou"}

# Ce qui n'est JAMAIS un nom de programme : pays, régions, catégories, domaines, le bot.
_PAS_UN_NOM_PROG = {
    "france", "canada", "belgique", "suisse", "allemagne", "maroc", "tunisie", "sénégal",
    "senegal", "bénin", "benin", "togo", "côte d'ivoire", "cote d'ivoire", "mali", "niger",
    "burkina", "ghana", "gabon", "cameroun", "europe", "afrique", "amérique", "amerique",
    "asie", "étranger", "etranger", "ailleurs",
    "bourse", "bourses", "emploi", "emplois", "travail", "boulot", "job", "jobs", "stage",
    "stages", "étude", "études", "etude", "etudes", "master", "licence", "doctorat",
    "formation", "formations", "école", "ecole", "écoles", "ecoles", "université",
    "universite", "visa", "cv", "lettre", "opportunité", "opportunités", "opportunite",
    "opportunites", "offre", "offres", "concours", "programme", "programmes",
    "informatique", "santé", "sante", "droit", "commerce", "gestion", "marketing",
    "comptabilité", "comptabilite", "ça", "ca", "toi", "vous", "tout", "nexmove",
}


def _nom_programme(t: str) -> str:
    """Rend le NOM du programme si le message est une question À SON SUJET, sinon ''.

    Deux signaux, l'un ou l'autre suffit — parce que les gens écrivent sans majuscules :
      (a) le reste contient un SIGLE (2+ majuscules collées) ou un mot capitalisé qui
          n'ouvre pas la phrase : « ICP connect », « Eiffel », « Mastercard Foundation » ;
      (b) le cadre employait un article DÉFINI avant la catégorie (« LA bourse X »), ce qui
          désigne une chose précise, et le reste fait 1 à 4 mots hors liste générique.
    """
    t = (t or "").strip()
    if not t or len(t) > 220:
        return ""
    if _DEMANDE_RECHERCHE_RE.search(t):
        return ""                       # « trouve-moi des bourses » : c'est une recherche
    # Les gens disent bonjour. Le premier jet ancrait les motifs sur le DÉBUT du message :
    # « Salut, tu sais quoi de la bourse ICP Connect ? » ne correspondait donc à rien et
    # repartait en /mobilite — le bug même qu'on corrigeait. Relevé en relecture QC le
    # 12/12/2026. On découpe donc en phrases et on examine chacune, en gardant les motifs
    # ancrés sur la phrase : c'est l'ancrage qui empêche les faux positifs, pas la position
    # dans le message. Le garde-fou « demande de recherche » ci-dessus, lui, reste mesuré sur
    # le message ENTIER, pour qu'une recherche ne se faufile pas dans une phrase isolée.
    for seg in re.split(r"(?<=[\?\.!;])\s+|\s+(?:et|mais|puis|donc)\s+(?=[^\s])", t):
        seg = _POLITESSE_RE.sub("", (seg or "").strip(" ,;:")).strip(" ,;:")
        if len(seg) < 4:
            continue
        m = (_CADRE_PROG_RE.match(seg) or _CADRE_PROG_FIN_RE.match(seg)
             or _CADRE_PROG_NU_RE.match(seg) or _CADRE_PROG_COURT_RE.match(seg))
        if m:
            nom = _valide_nom_programme(
                m.group("nom"), seg,
                nu=m.re in (_CADRE_PROG_NU_RE, _CADRE_PROG_COURT_RE))
            if nom:
                return nom
    return ""


def _valide_nom_programme(brut: str, phrase: str, nu: bool = False) -> str:
    """Vérifie qu'un candidat est bien un NOM de programme, et le rend, sinon ''."""
    nom = (brut or "").strip(" ,.;:!?\"'«»")
    mots = nom.split()
    if not (2 <= len(nom) <= 80) or len(mots) > 5:
        return ""                       # au-delà, c'est une phrase, pas un nom
    if _POSSESSIF_PROG_RE.search(nom):
        return ""
    gen = {rt._plie(x) for x in _PAS_UN_NOM_PROG}
    if rt._plie(nom.lower()) in gen:
        return ""
    # « c'est quoi les offres d'emploi au Togo » : le pays prenait la place d'un nom, avec sa majuscule.
    porteurs = [w for w in so.retire_lieux(nom).split() if rt._plie(re.sub(r"^[dl]['’]", "", w.lower()).strip(".,'")) not in _LIAISON_PROG]
    if not porteurs or all(rt._plie(re.sub(r"^[dl]['’]", "", w.lower()).strip(".,'")) in gen for w in porteurs):
        return ""
    premier = (phrase.split() or [""])[0].lower()
    for w in mots:                      # (a) sigle, ou capitale hors début de phrase
        if re.match(r"^[A-Z]{2,}$", w.strip(".,")):
            return nom
        if w[:1].isupper() and w.lower() != premier:
            return nom
    if nu:
        return ""                       # cadre sans catégorie : le signal (a) est OBLIGATOIRE
    if re.search(r"\b(?:la|le|les|l')\s+" + _CATEG_PROG + r"\b", phrase, re.IGNORECASE) \
            and len(mots) <= 4:
        return nom                      # (b) article défini + catégorie, nom court
    return ""


def _free_text_to_command(low: str, t: str) -> str:
    """La commande que cette phrase demande, lue au propre d'abord, telle quelle sinon. "" quand rien n'est sûr.
    Le message part avec la commande comme la personne l'a écrit : seul le sens a été remis au propre."""
    cmd = commande_probable(low, t)
    return "" if cmd and attend_une_reponse(t, cmd) else cmd


def commande_probable(low: str, t: str) -> str:
    """La commande dont la phrase porte les mots, sans se demander si elle est demandée. Sert seul quand l'IA ne répond pas."""
    propre = langage.au_propre(t)
    if (bas := langage.au_propre(low)) != low and (cmd := _reconnaitre(bas.lower(), propre)):
        return cmd.removesuffix(propre) + t if propre and cmd.endswith(" " + propre) else cmd
    return _reconnaitre(low, t)


# ── Une question, ou une commande ? (v5.4) ──────────────────────────────────────────────────────
# Mesuré le 31/12/2026 sur trente questions humaines : dix-neuf ouvraient un outil parce qu'un MOT y figurait. « Une bourse ça se
# rembourse ? » lançait une recherche, « je peux postuler même si je n'ai pas toute l'expérience ? » fabriquait un dossier. Ces
# commandes-là se déclenchent sur un sujet, pas sur une demande : elles seules passent par ce tri. « Supprime mon compte » ou « mon
# PDF est trop lourd » disent ce qu'il faut faire, et n'y passent pas.
_SUR_UN_SUJET = frozenset(("/formations", "/logement", "/budget", "/ecoles", "/mobilite", "/canada", "/visa", "/campusfrance",
                           "/postuler", "/dossier", "/programme", "/recours", "/monmaster"))
_CHOSES = (r"(?:bourses?|ecoles?|formations?|stages?|logements?|chambres?|universites?|facs?|masters?|licences?|offres?|emplois?|programmes?|jobs?|"
           r"boulots?|postes?|cours|concours|financements?|alternances?|budget|doctorats?|metiers?|opportunites?|visas?)")
# Il demande qu'on fasse. Le passé composé est retiré avant (« on m'a proposé un CDD » ne demande pas qu'on en propose).
_PASSE = re.compile(r"\b(?:ai|as|a|avons|avez|ont|avoir|avait|avais)\s+(?:(?:pas|deja|enfin|jamais|rien|toujours|encore|bien|plus)\s+){0,2}"
                    r"(?:trouve|cherche|recherche|propose|envoye|montre|recrute|donne)e?s?\b")
_DEMANDE = re.compile(
    r"\b(?:cherche[rsz]?|cherchons|cherchais|recherche[rsz]?|trouve[rsz]?(?!\s+(?:que|ca|cela)\b)|montre[rsz]?|envoie[sz]?|envoyer|envoyez|propose[rsz]?|liste[rsz]?|"
    r"prepare[rsz]?|cree[rsz]?|genere[rsz]?|redige[rsz]?|recrute(?:nt|s|r)?|embauche(?:nt|s|r)?|find|show|looking|need|want|send)\b"
    r"|\bdonne[rsz]?(?:[ -](?:moi|nous|lui))?\s+(?!un\s+exemple|des\s+exemples|ton\s+avis|raison|envie)"
    r"|\bje\s+(?:veux|voudrais|souhaite\w*|vise)\b(?!\s+(?:juste\s+|bien\s+)?(?:savoir|comprendre|dire|ton\s+avis|te\s+parler|demander|pas))"
    r"|\bj'?\s?(?:aimerais?|voudrais)\b(?!\s+(?:juste\s+|bien\s+)?(?:savoir|comprendre|ton\s+avis|te\s+parler|demander))"
    r"|\bbesoin\s+(?:d'|de|du)\b|\bdisponible\s+pour\b")
# Il demande ce qui existe, ou combien il faut : une liste ou un chiffrage répond.
_CE_QUI_EXISTE = re.compile(
    r"\b(?:y\s*a(?:[ -]?t[ -]?il)?|existe\w*|reste\w*|(?:vous\s+)?(?:avez|auriez)(?:[ -]vous)?|(?:tu\s+)?(?:as|aurais)(?:[ -]tu)?|t'as)\s+(?:pas\s+)?(?:encore\s+|aussi\s+|deja\s+|la\s+)?"
    r"(?:des|une?|d'|de|du|quelques?|les|quoi\s+comme)\s*(?!ans?\b|mois\b|semaines?\b)"
    r"|\bou\s+(?:est[ -]ce\s+que\s+)?(?:je|on|puis[ -]je|peut[ -]on)?\s*(?:peux|peut|pourrais|vais|se)?\s*(?:trouver|chercher|avoir|obtenir|loger|dormir|habiter|apprendre|etudier|me\s+former)\b"
    r"|\bcomment\s+(?:je\s+(?:peux\s+)?|faire\s+pour\s+|on\s+(?:peut\s+)?)?(?:trouver|avoir|obtenir|decrocher|trouve|obtiens?)\b"
    rf"|\bquel(?:le)?s?\s+(?:sont\s+|est\s+)?(?:les?\s+|la\s+)?(?:\w+\s+)?{_CHOSES}\b|\bc'?\s?est\s+quoi\s+les\s+(?:\w+\s+)?{_CHOSES}\b"
    r"|\bcomment\s+(?:je\s+fais|on\s+fait|faire|ca\s+(?:marche|se\s+passe|fonctionne)|fonctionne|marche)\b"
    r"|\bqui\s+(?:finance|propose|offre|forme|accueille)\w*\b|\bcombien\b.{0,30}\b(?:vivre|par\s+mois|prevoir|budget)\b|\bcout\s+de\s+la\s+vie\b")
# Il demande un avis, une raison, une permission : aucune liste n'y répond.
_AVIS = re.compile(
    r"\btu\s+(?:en\s+|me\s+|m'en\s+)?(?:penses|crois|trouves\s+(?:que|ca)|ferais|choisirais|prendrais|conseilles|conseillerais|m'avais\s+dit|as\s+dit)\b|\b(?:a|selon)\s+ton\s+avis\b|\bqu'en\s+penses\b"
    r"|\bc'?\s?est\s+(?:(?:pas|encore|vraiment|toujours|bien|deja)\s+){0,2}(?:grave|normal|trop|mieux|sur|vrai|jouable|faisable|foutu|correct|risque|serieux|dangereux|legal|possible|obligatoire|cher|dur|utile)\b.*\?"
    r"|\best[ -]ce\s+(?:que\s+c'est\s+)?(?:grave|normal|trop|mieux|vrai|possible|utile|risque|obligatoire)\b|\bvau(?:t|drait)\s+(?:le\s+coup|mieux|la\s+peine|un|une)\b"
    r"|\b(?:il|elle|ils|elles)\s+(?:a|ont)\s+raison\b|\btrop\s+(?:tard|vieux|vieille|jeune|age)\b|\bj'?\s?hesite\b|\bpourquoi\b"
    r"|\b(?:ca\s+)?sert\s+a\s+(?:quoi|rien)\b|\ba\s+quoi\s+(?:ca\s+)?ser\w+|\bcompten?t?\s+(?:pour|encore|comme)\b|\bmeme\s+si\b"
    r"|\bje\s+(?:fais\s+quoi|fais\s+comment|prends|choisis|dois|devrais|accepte|refuse|le\s+(?:dis|laisse|garde)|la\s+(?:dis|laisse|garde)|lui\s+dis)\b.*\?|\bmoi\s+non\b|\b(?:un|des|d'autres)\s+exemples?\b"
    # « L'informatique ça recrute vraiment ? » interroge un secteur. « Qui recrute ? », « ça recrute où ? » demandent des offres.
    r"|^(?!.*\b(?:qui|quel(?:le)?s?|ou\s+(?:en\s+ce|exactement|ca|est)|ou\s*\?)).*\b(?:recrute|embauche)(?:nt)?\s+(?:vraiment|encore|toujours|bien|beaucoup|autant|facilement|peu|moins|plus)\b.*\?"
    r"|\bca\s+(?:recrute|embauche)\s*\?")
_EN_PHRASE = re.compile(
    r"\b(?:je|j|tu|il|elle|on|nous|vous|ils|elles|ca|cela|est|sont|sera|serait|peut|peuvent|faut|fait|vaut|suffit|sert|dure|coute|paie|paye|compte|couvre|marche|permet|aide|prend|demande|"
    r"rembourse|donne|existe|commence|finit|accepte|refuse|mettre|dire|annoncer|parler|expliquer)\b|\bqu'|\best-ce\b|\bc'|\bj'|\bfaut-il\b|\bpeut-on\b")
_INTERROGE = re.compile(r"^(?:\W|et|mais|alors|donc|sinon|bonjour|bonsoir|salut)*(?:est[ -]ce|pourquoi|comment|quand|combien|faut[ -]il|peut[ -]on|puis[ -]je|dois[ -]je|si\s+(?:je|on|j'|jamais)|a\s+quel|qu'est[ -]ce)\b")
# Il raconte ce qui lui arrive. Un entourage qui refuse, une peur, une perte : on répond à la personne avant de sortir une liste.
_RECIT = re.compile(
    r"^(?:\W|et|mais|alors|donc|bon|ah|bonjour|bonsoir|salut|bjr|slt)*(?:(?:mon|ma|mes|notre|nos|le|la|les)\s+\w+(?:\s+(?:de|du|des|d')\s*\w+(?:\s+(?!m'|me\b)\w+)?)?|l'\w+|ils?|elles?|on)\s+(?:qui\s+)?"
    r"(?:ne\s|n'|me\s|m'|a\s|ont\s|est\s|sont\s|veu(?:t|lent)|di(?:t|sent)|deman\w+|refus\w+|travaill\w+|etai\w+|va\s|vont\s|pren\w+|fini\w*|dure\w*|commence\w*|detest\w+)"
    r"|\bj'\s?ai\s+(?:tres\s+|trop\s+|un\s+peu\s+)?(?:peur|honte|menti|rate|quitte|arrete|perdu|trouve|oublie|signe|accepte|refuse)\b|\bje\s+(?:n'ose|ne\s+(?:dors|supporte)|crains)\b"
    r"|\bque\s+je\s+n'ai\s+pas\b|\bdepuis\s+que\b|\bje\s+n'ai\s+pas\s+(?:de\s+quoi|les\s+moyens|l'argent)\b|\bmais\s+(?:le|la|mon|ma|mes|il|elle|on|moi|ils)\b")


def attend_une_reponse(t: str, cmd: str) -> bool:
    """La phrase attend-elle qu'on lui réponde, plutôt que l'outil `cmd` que ses mots appellent ? Le conseiller peut encore ouvrir
    l'outil s'il le juge utile : se tromper ici coûte un appel, se tromper dans l'autre sens fait lire une liste à qui demandait un avis."""
    base = (cmd or "").split(" ")[0]
    if base not in _SUR_UN_SUJET:
        return False
    p = re.sub(r"\s+", " ", rt._plie(langage.au_propre(t))).strip()
    if _AVIS.search(p):
        return True
    if base == "/programme":            # une question sur un programme nommé a déjà sa réponse, lue sur le site du programme
        return False
    p = _PASSE.sub(" ", p)
    if base == "/recours":              # « on m'a refusé le visa » est la demande elle-même
        return "?" in p and bool(_EN_PHRASE.search(p)) and not re.search(r"\bm'?\s?a\b|\bj'\s?ai\b|\bcomment\b|\brecours\b|\bcontest", p)
    if base == "/budget" and not (re.search(r"\b(?:vivre|cout\s+de\s+la\s+vie|mois|mensuel\w*)\b", p) or not _EN_PHRASE.search(p) or so.pays_dans(t)):
        return True
    if _DEMANDE.search(p) or (_CE_QUI_EXISTE.search(p) and base != "/budget"):
        return False
    if _RECIT.search(p):
        return True
    return base != "/budget" and bool(_EN_PHRASE.search(p)) and ("?" in p or bool(_INTERROGE.search(p)))


def difficile(t: str) -> bool:
    """Une question où un meilleur modèle change la réponse : un choix à peser, un récit, un long message. « C'est quoi un BTS ? » n'en est pas une."""
    p = re.sub(r"\s+", " ", rt._plie(langage.au_propre(t))).strip()
    return rt.pese(t) or bool(_AVIS.search(p) or _RECIT.search(p)) or len(p.split()) >= 30


# Quelqu'un qui exerce, pas un domaine : « comptable », « infirmière », « maçon », et non « santé » ou « banque ».
_QUELQU_UN = re.compile(r"(?!sante|restaurant)(?:\w*(?:ier|iere|eur|euse|trice|iste|ien|ienne|table|ant|ante|taire|logue)|medecin|macon|agronome|architecte|"
                        r"avocate?|sage[- ]femme|graphe|chef de \w+)s?(?:\s+(?:de\s+|d'|en\s+)?\w+)?")


def _metier_et_lieu(t: str) -> bool:
    """« comptable au Bénin », « chauffeur Cotonou » : une recherche tapée comme dans un moteur. Un métier, un lieu, RIEN
    d'autre : « je suis comptable au Bénin » raconte, « la banque au Bénin » parle d'une banque."""
    if not so.pays_dans(t):
        return False
    dit = re.sub(r"^(?:bonjour|bonsoir|salut)\W+", "", rt._plie(so.retire_lieux(t)))
    dit = re.sub(r"\s+(?:a|au|aux|en)$", "", dit.strip(" .!?,"))
    return bool(pertinence.sujet(dit)) and _QUELQU_UN.fullmatch(dit) is not None


def _reconnaitre(low: str, t: str) -> str:
    """Route un message libre (utilisateur actif) vers la bonne commande selon l'intention."""
    # Un LIEN n'est jamais une requête de recherche. Constat du 06/12/2026 :
    # « https://formations.auf.org/catalogue/2 » contient le mot « formation », partait donc en
    # `/formations <URL>`, et le bot affichait cinq MOOC (Harvard, Google, Cisco, IBM, AWS) sous
    # un titre portant cette URL — des formations qui ne sont PAS sur cette page. Inventer un
    # contenu et l'attribuer à une source est la faute la plus grave que puisse commettre l'outil.
    # Un lien part à l'analyse de lien, qui lit vraiment la page.
    if _URL_RE.search(t or "") or re.fullmatch(r"\s*[\w.+-]+@[\w-]+(?:\.[\w-]+)+\s*", t or ""):
        return ""
    # Une question qui met en cause une LIMITE n'est pas un ordre. Constat du 07/12/2026 sur
    # WhatsApp : « tu ne peux pas chercher sans CV ? » contient « sans cv », partait donc en
    # /creercv, et le bot lançait la création d'un CV au lieu de répondre à la question posée.
    # On la laisse au conseiller, qui explique. Volontairement limité aux tournures NÉGATIVES :
    # « tu peux me créer un CV ? » reste une vraie demande d'action.
    if _QUESTION_LIMITE_RE.search(low or "") or rt.demande_un_sens(t):
        return ""
    # Une question SUR un programme nommé veut une RÉPONSE, pas une liste. Voir _nom_programme.
    _np = _nom_programme(t)
    if _np:
        return "/programme " + _np
    if any(k in low for k in ("comment postuler", "comment candidater", "comment je postule",
                              "comment envoyer ma candidature", "comment faire la candidature", "comment déposer ma candidature")):
        cible = re.sub(r".*?(comment\s+(postuler|candidater|je\s+postule|envoyer\s+ma\s+candidature|faire\s+la\s+candidature|déposer\s+ma\s+candidature))\s*(à|a|au|aux|pour|chez|sur|en)?\s*",
                       "", t, flags=re.I).strip(" ?.")
        return "/commentpostuler " + cible
    # « dossier » veut dire deux choses : un dossier de candidature, et un fichier informatique.
    # « mon dossier fait 8 Mo » partait en /dossier. On tranche sur le contexte AVANT la table,
    # parce qu'un poids ou un format ne laisse aucun doute.
    if re.search(r"\bdossiers?\b", low) and re.search(
            r"\b(\d+\s*(mo|ko|mb|kb|go)|trop\s+(lourd|gros|volumineux)|taille|poids|octets?)\b", low):
        return _outil_depuis_probleme(low, t) or "/compresser"
    # « je suis où dans mon dossier » demande un état d'avancement, pas d'ouvrir un dossier.
    if re.search(r"\b(ou|où)\s+j'?en\s+suis\b|\bj'?en\s+suis\s+(ou|où)\b"
                 r"|\bje\s+suis\s+(ou|où)\s+(dans|avec|sur)\b|\bmon\s+avancement\b", low):
        return "/status"
    # Intentions critiques (table unique, source de vérité) — AVANT le reste.
    _ir = _nl_intent_route(low, t)
    if _ir:
        return _ir
    # Créer / refaire son CV — routage DÉTERMINISTE (ne pas dépendre du LLM, qui ratait « Créercv »).
    # « améliorer / conseils sur le CV » n'est PLUS ici (v3.91) : c'est une demande de CONSEILS sur un
    # document existant, traitée en amont par _is_doc_followup (retour terrain : questionnaire lancé à tort).
    _nolow = low.translate(str.maketrans("àâäéèêëïîôöùûüç", "aaaeeeeiioouuuc")).replace(" ", "")
    # Pas de routage direct si la phrase ENCHAÎNE deux intentions (« mon statut PUIS crée un cv ») :
    # on laisse l'orchestrateur LLM gérer la séquence.
    _sequence = bool(re.search(r"\b(puis|ensuite|apr[èe]s|d'abord|aussi)\b", low))
    if not _sequence and (re.search(r"\b(cr[ée]er?|cr[ée]e|faire|fais|faites|write|make|create|r[ée]dige\w*|monte\w*|g[ée]n[èe]re\w*|refaire|refais|"
                 r"refai\w*)\b[^.?!]{0,25}\b(cv|curriculum|resume)\b", low)
            or _nolow in ("creercv", "creationcv", "nouveaucv", "creemoncv", "creeruncv", "fairemoncv")
            # « je n'ai pas de CV » : toujours le même besoin, quel que soit le contexte.
            or re.search(r"\b(j'?ai\s+pas|je\s+n'?ai\s+pas|pas\s+encore|j'?en\s+ai\s+pas)\b[^.?!]{0,20}\bde\s+cv\b"
                         r"|\bsans\s+cv\b|\bje\s+n'?ai\s+aucun\s+cv\b", low)):
        return "/creercv"
    # Suppression de compte/profil/données (RGPD) — routage DÉTERMINISTE (sinon le LLM demandait « quoi ? »
    # ou on retombait sur /profil qui AFFICHE le profil au lieu de le supprimer).
    if re.search(r"\b(supprim\w*|efface\w*|effacer|purge\w*|dé?sinscri\w*|desinscri\w*)\b[^.?!]{0,30}"
                 r"\b(profil|compte|donn[ée]es|donnees|tout|mes\s+infos|mon\s+cv|historique)\b", low) \
            or low.strip() in ("supprimer", "supprime", "efface", "effacer", "supprimer mon profil",
                               "supprime mon profil", "supprimer mon compte", "supprime tout", "efface tout",
                               "supprimer mes données", "supprimer mes donnees", "me désinscrire", "me desinscrire"):
        return "/supprimer"
    # « École d'été » n'est pas une école à choisir, « résidence d'artiste » pas une chambre : avant l'orientation, les écoles et le logement.
    if genres.demande(t):
        return "/mobilite " + t
    # ORIENTATION (v3.96) : choisir un métier / une filière, reconversion, débouchés, test d'intérêts.
    # AVANT les mots-clés « formation / école / métier », qui envoyaient ces questions vers une recherche
    # de formations en ligne ou d'offres d'emploi (« quelle formation après le bac pour devenir pilote »).
    if ori.is_test_request(t):
        return "/testorientation"
    if ori.is_orientation_query(t):
        return "/orientation " + t
    # Simulation du 12/12/2026 : « apprendre la mécanique auto » et « des cours de pâtisserie
    # professionnelle » n'avaient AUCUNE route. Le vocabulaire se limitait à « formation »,
    # « certif », « cours en ligne » — des mots d'école, pas des mots de métier. Dans les
    # filières manuelles on dit « apprendre », « des cours de », « apprentissage de ».
    # « apprendre » est tenu par l'orientation juste au-dessus quand la phrase cherche un
    # MÉTIER (« je veux apprendre un métier mais je sais pas lequel ») : ici on ne voit donc
    # que les cas où le sujet est déjà nommé.
    if any(k in low for k in ("formation", "certif", "cours en ligne", "me former", "se former")) \
            or re.search(r"\b(?:apprendre|apprentissage\s+(?:de|du|d'))\s+(?:la|le|les|l'|un|une|du|de\s+la)?\s*"
                         r"[a-zà-ÿ]{3,}", low) \
            or re.search(r"\bcours\s+(?:de|d'|en)\s+[a-zà-ÿ]{3,}", low):
        return "/formations " + t
    if (any(k in low for k in ("logement", "loger", "appartement", " appart ", "crous", "résidence", "residence"))
            # Une résidence d'artiste est un programme, pas une chambre.
            and not re.search(r"\br[ée]sidences?\b[^.?!]{0,25}\b(?:artist|cr[ée]ation|[ée]criture|musi|financement|programme)", low)) \
            or re.search(r"\b(chambre|studio|colocation|coloc|se\s+loger|où\s+(dormir|habiter)|ou\s+(dormir|habiter))\b", low):
        return "/logement " + t
    if "budget" in low or "coût de la vie" in low or "cout de la vie" in low \
            or re.search(r"\bcombien\b[^.?!]{0,30}\b(pour\s+vivre|par\s+mois|faut\s+il\s+pour|il\s+faut\s+pour|"
                         r"co[uû]te\s+la\s+vie|pr[ée]voir)\b", low):
        return "/budget " + t
    # « elle peut continuer l'école en même temps ? » pose une question, elle ne veut pas une liste.
    if any(k in low for k in ("école", "ecole", "universit", "quelle formation", "quel master", "quels master", "les masters", "les licences", "programme d'étude")) \
            and not re.search(r"\b(?:continu|reprend|repris|quitt|arr[eê]t|abandonn|retourn|fini|pendant|apr[èe]s)\w*\b"
                              r"[^.?!]{0,20}\b[ée]cole\b", low):
        return "/ecoles " + t
    if "parcoursup" in low or "parcours-sup" in low or "parcours sup" in low:
        return "/parcoursup"
    # « j'ai fini mon master » parle d'un diplôme ; la plateforme s'écrit pareil.
    if "monmaster" in low or "mon-master" in low or re.search(
            r"(?<!fini )(?<!eu )(?<!de )(?<!pour )(?<!avec )(?<!dans )(?<!fait )(?<!valider )(?<!finir )\bmon master\b", low) \
            and not re.search(r"\b(?:termin|obten|valid|apr[èe]s|soutenu|pendant|financer|continuer|j'?ai)\w*\s+(?:\w+\s+)?mon\s+master\b", low):
        return "/monmaster"
    if "ecandidat" in low or "e-candidat" in low or "candidature directe universit" in low:
        return "/ecandidat"
    if "dap" in low.split() or "demande d'admission" in low:
        return "/dap"
    # Mots ENTIERS (v3.96) : « visage » n'est pas un visa ; « je m'appelle », « rappelle-moi »,
    # « je refuse » ne sont pas des recours.
    # LE RECOURS PASSE AVANT LE VISA. « on m'a refusé le visa » renvoyait l'information
    # générale sur les visas à quelqu'un qui venait d'essuyer un refus — le pire moment pour
    # lui réexpliquer comment déposer. Le refus est plus spécifique : il gagne.
    if re.search(r"\brecours\b|\brefus\b|\bcontest\w*|\bfaire\s+appel\b|\b(visa|admission|demande|dossier)\b[^.?!]{0,20}\brefus\w*"
                 r"|\brefus\w*\b[^.?!]{0,25}\b(visa|admission|demande|dossier|inscription)\b|\b(on\s+m'?a|j'?ai\s+(été|ete))\s+refus\w*", low):
        return "/recours"
    if re.search(r"\b(visas?|capago|vfs|consulat|consulaire)\b", low):
        _ou = next(iter(so.destinations(t)), "")          # « le visa pour l'Allemagne » : le pays était jeté
        return "/visa " + so.nom_pays(_ou) if _ou and _ou != "fr" else "/visa"
    if low in ("version", "quelle version", "c'est quelle version", "numero de version") or "version du bot" in low:
        return "/version"
    # BOÎTE À OUTILS : les gens décrivent le PROBLÈME, pas l'outil (« mon pdf est trop lourd »,
    # « le site refuse mon fichier »). Ces messages partaient tous à l'IA faute de mot-clé.
    _outil = _outil_depuis_probleme(low, t)
    if _outil:
        return _outil
    # « joindre » appartenait à /contact, donc « joindre deux pdf en un seul » demandait un rendez-vous.
    # On exclut le sens « assembler des fichiers », traité juste au-dessus.
    if any(k in low for k in ("contact", "contacter", "rencontrer", "rendez-vous", "rendez vous", "rdv",
                              "parler à quelqu'un", "parler a quelqu'un", "un humain", "un conseiller")) \
            or ("joindre" in low and not re.search(r"\b(pdf|fichier|document|page|image|photo)s?\b", low)):
        return "/contact" + ((" " + t) if len(t) > 15 else "")
    # PRIX : question très fréquente, aucune route. Avant /offres, qui captait « combien ça coûte ».
    # « le compte bloqué, c'est combien » et « le visa est payant » parlent d'un autre prix que le nôtre.
    if not _AUTRE_PRIX_RE.search(low) and re.search(r"\b(combien\s+(ça|ca|cela)\s+(coute|coûte|fait)|c(?:'?est)?\s+(gratuit|payant|combien)|"
                 r"quel\s+est\s+le\s+(prix|tarif)|vos\s+(prix|tarifs)|[çc]a\s+co[uû]te\s+combien|"
                 r"je\s+dois\s+payer|faut\s+payer|y\s+a\s+t[- ]il\s+un\s+abonnement|"
                 r"(vous|tu)\s+(prene?z|prends)\s+combien|combien\s+(vous|tu)\s+(prene?z|prends)|"
                 r"how\s+much\s+(?:is\s+it|does\s+(?:it|this)\s+cost)|is\s+it\s+(?:free|paid))\b", low):
        return "/offres"
    # Accepter d'être testeur du programme de lancement.
    #
    # Deux pièges évités, tous deux constatés en écrivant les tests :
    # 1. « j'accepte » / « d'accord » tout seul répond à trop d'autres choses — une étape
    #    de questionnaire, les CGU, une proposition de rendez-vous. Le mot « testeur »
    #    (ou « tester ») est donc exigé.
    # 2. « testeur » est AUSSI un métier. « je veux être testeur de logiciels » est une
    #    question d'orientation, et la première version de cette règle la détournait vers
    #    l'inscription au programme — elle changeait le statut de quelqu'un qui parlait de
    #    sa carrière. D'où l'exigence : rien derrière « testeur », ou alors une mention
    #    explicite du produit. « comment devenir testeur ? » reste volontairement à
    #    /orientation : sans précision, le métier est la lecture la plus courante.
    if re.search(r"(je\s+(veux|voudrais|peux)|j'?aimerais|ok\s+pour|d'?accord\s+pour|"
                 r"j'?accepte\s+(d'?être|d'?etre|detre|de)|je\s+suis\s+d'?accord\s+pour)"
                 r"\s+(être\s+|etre\s+|devenir\s+)?test(eur|er)"
                 r"(\s*[!?.…]*$|\s+(du\s+bot|le\s+bot|ce\s+bot|de\s+nexmove|nexmove|"
                 r"chez\s+(toi|vous)|pour\s+(toi|vous|nexmove)|l'?appli|en\s+b[eê]ta|b[eê]ta))", low):
        return "/testeur"
    if re.search(r"\b(quelle?\s+version|version\s+du\s+bot|tu\s+tournes?\s+en\s+quelle|"
                 r"tu\s+es\s+en\s+quelle\s+version)\b", low):
        return "/version"
    # « où j'en suis », « j'en suis où » : état d'avancement, pas une recherche.
    if re.search(r"\b(ou\s+j'?en\s+suis|où\s+j'?en\s+suis|j'?en\s+suis\s+ou|j'?en\s+suis\s+où|"
                 r"mon\s+avancement|où\s+on\s+en\s+est|ou\s+on\s+en\s+est|"
                 r"je\s+suis\s+(ou|où)\s+(dans|avec)\b)", low):
        return "/status"
    # « est-ce que j'ai le niveau », « je suis éligible ? » : évaluation, pas une recherche.
    if re.search(r"\b(j'?ai\s+(le\s+niveau|mes\s+chances|une\s+chance)|ai[- ]je\s+(le\s+niveau|mes\s+chances)|"
                 r"suis[- ]je\s+(eligible|éligible|admissible)|je\s+suis\s+(eligible|éligible|admissible)|"
                 r"mes\s+chances\s+(pour|de|d'))\b", low):
        return "/chances " + t
    # « tout ce qui peut me faire voyager », « je veux partir d'ici » : une intention de mobilité
    # internationale, sans aucun mot-clé d'emploi. N'avait aucune route.
    if re.search(r"\b(me\s+faire\s+voyager|partir\s+(d'?ici|du\s+pays|[àa]\s+l'?[ée]tranger)|"
                 r"quitter\s+(le\s+pays|le\s+b[ée]nin|ici)|aller\s+[àa]\s+l'?[ée]tranger|"
                 r"m'?expatrier|expatriation|vivre\s+[àa]\s+l'?[ée]tranger|"
                 r"(voyager|bouger)\s+(pour|et)\s+(travailler|[ée]tudier))\b", low):
        return "/mobilite " + t
    # « je veux faire mes études de DROIT en France » ne contenait pas la chaîne exacte
    # « études en france » et n'avait donc aucune route (simulation du 12/12/2026). La
    # matière peut s'intercaler, et c'est le cas le plus naturel à l'oral.
    # Garde-fou : si la phrase demande une BOURSE ou des OFFRES, c'est une recherche, pas la
    # procédure — « des bourses pour étudier le droit en France » ne doit pas partir ici.
    if ("campus france" in low or "études en france" in low or "etudes en france" in low
            or (re.search(r"\b[ée]tud(?:es|ier)\b[^.?!]{0,40}\ben\s+france\b", low)
                and not re.search(r"\bbourses?\b|\boffres?\b|\bfinancement\b", low))):
        return "/campusfrance"
    # Même garde que la France : « des bourses au Canada » cherche des bourses, pas la procédure
    # d'immigration (24/12/2026).
    if ("canada" in low or "québec" in low or "quebec" in low) and "ca" not in so.ecartes(t) and not re.search(
            r"\bbourses?\b|\boffres?\b|\bstages?\b", low):
        return "/canada"
    # Recherche d'opportunités — vocabulaire LARGE (familier/local Afrique de l'Ouest) MAIS contextuel :
    # - mots FORTS = sans ambiguïté -> on route direct ;
    # - mots AMBIGUS (travail/poste/job/métier/carrière…) -> seulement avec une intention de recherche
    #   (sinon faux positifs : « mon travail de maths », « poste de télé », « carrière de ce chanteur »).
    if "emploi du temps" not in low:   # garde : « emploi du temps » n'est pas une recherche d'emploi
        _JOB_STRONG = ("offre d'emploi", "offres d'emploi", "recrut", "nous recrutons", "embauche",
                       "chômage", "chomage", "chômeur", "chomeur", "sans emploi", "fellowship", "bourse",
                       "opportunit", "taf", "taff", "boulot", "cdi", "cdd", "alternance", "apprentissage",
                       "gagner ma vie", "gagner sa vie", "activité génératrice", "stage", "emploi")
        # Récit d'une expérience PASSÉE (« j'ai fait un stage en banque ») sans demande de recherche :
        # ce n'est pas une recherche d'offres -> on laisse la conversation (ou l'orientation) répondre.
        _past = bool(re.search(r"\bj'?ai\s+(fait|eu|effectu[ée]\w*|termin[ée]\w*|fini|quitt[ée]\w*)\b", low))
        _search = bool(re.search(r"\b(cherche|recherche|trouve|trouver|veux|voudrais|besoin|aimerais|postuler)\b", low))
        if any(k in low for k in _JOB_STRONG) and not (_past and not _search):
            return "/mobilite " + t
        # Simulation du 12/12/2026, et c'est le défaut le plus grave qu'elle a montré :
        # « des offres de comptable au Bénin » et « offres pour juriste d'entreprise »
        # n'avaient AUCUNE route. Le mot « offre » n'existait dans _JOB_STRONG que collé à
        # « d'emploi ». Ces phrases tombaient donc sur le conseiller — qui a INTERDICTION de
        # nommer des opportunités. L'usage principal du produit échouait sur la formulation,
        # en silence, sans que rien ne le signale.
        # Exclusions : « vos/tes offres », « offres premium », « offres d'abonnement »
        # parlent des TARIFS, pas d'emploi.
        if re.search(r"\boffres?\s+(?:d'|de\s+|pour\s+|en\s+|dans\s+)", low) and not re.search(
                r"\b(?:vos|tes|nos)\s+offres?\b|\boffres?\s+(?:premium|d'?abonnement|payantes?)", low):
            return "/mobilite " + t
        if _metier_et_lieu(t):
            return "/mobilite " + t
        if re.search(r"\bdisponible\s+pour\b[^.?!]{0,30}\b(?:travail|travailler|job|poste)\b", low):
            return "/mobilite " + t
        _JOB_AMBIG = ("travail", "travailler", "bosser", "poste", "métier", "metier", "carrière",
                      "carriere", "job", "débouché", "debouche")
        _JOB_INTENT = ("cherche", "recherche", "trouve", "trouver", "veux", "voudrais", "besoin",
                       "vise", "postule", "aimerais", "aimerai")
        _has_intent = any(v in low for v in _JOB_INTENT)
        # Un possessif change le sens : « MON travail de maths » parle d'un devoir, « travail
        # de sécurité » parle d'un métier. C'est le discriminant qui manquait pour accepter
        # la forme « <mot ambigu> de <domaine> » sans réintroduire le faux positif que la
        # règle d'origine redoutait — et qui est écrit juste au-dessus.
        _possessif = re.compile(r"\b(?:mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos)\s+"
                                r"(?:\w+\s+){0,1}?(?:travail|poste|m[ée]tier|carri[èe]re|job)\b")
        for w in _JOB_AMBIG:
            if w not in low:
                continue
            # Ce qui SUIT le mot ambigu tranche mieux que ce qui le précède. « un poste de
            # télévision » portait bien un article, et partait donc en recherche d'emploi :
            # faux positif PRÉEXISTANT, mis au jour par la matrice de simulation du 12/12.
            # Règle : si le mot ambigu est suivi d'un complément qui n'est PAS un métier ni
            # un domaine connu, on ne route pas — sauf si la phrase dit explicitement qu'on
            # cherche (« je cherche du travail de nuit » : « nuit » n'est pas un métier, mais
            # « cherche » ne laisse aucun doute sur l'intention).
            _suite = re.search(r"\b" + re.escape(w) + r"\s+(?:de|d'|en|dans)\s+"
                               r"(?:la\s+|le\s+|l')?([a-zà-ÿ-]{3,})", low)
            if _suite and not _has_intent \
                    and rt._plie(_suite.group(1)) not in _METIERS_ET_DOMAINES:
                continue
            if _has_intent or re.search(r"\b(?:un|une|du|des|d'un|d'une)\s+" + re.escape(w), low):
                return "/mobilite " + t
            _m = re.search(r"\b" + re.escape(w) + r"\s+(?:de|d'|en|dans)\s+(?:la\s+|le\s+|l')?"
                           r"([a-zà-ÿ-]{3,})", low)
            if _m and not _possessif.search(low) and rt._plie(_m.group(1)) in _METIERS_ET_DOMAINES:
                return "/mobilite " + t
    return ""
