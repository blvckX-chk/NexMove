"""Ce qu'une personne a confié d'utile, gardé en quelques mots quand la conversation, elle, est déjà loin.

Module PUR (aucun réseau, aucun modèle d'IA, aucune base).

POURQUOI (v5.7, 31/12/2026). Le conseiller relit les derniers messages (`fil`). Ce qui est dit avant disparaissait : « j'ai deux enfants »,
« mes parents peuvent mettre 300 000 par an », « j'ai raté deux fois le concours ». Trente-deux messages plus loin, il restait une
confidence sur vingt-six, et le bot conseillait un déménagement à qui ne peut pas partir.

LA RÈGLE. On garde SES mots, jamais une déduction : une phrase courte, à la première personne, datée, au plus douze. Elle les voit dans
« que sais-tu de moi ? » et les oublie un par un.

CE QU'ON NE GARDE PAS, pour personne : santé, grossesse, religion, politique, origine, vie intime, justice, deuil, papiers (`_SENSIBLE`). Le
conseiller peut y répondre sur le moment ; il n'a pas à s'en souvenir dans six mois. Et pour un élève ou un mineur, rien sur la famille ni
l'argent : la page de confidentialité le promet (§9).
"""
import re
import unicodedata
from datetime import date, timedelta

import langage
from coordonnees import Masque
from dates import _date_ecrite
from fil import _sans_nom

PLUSIEURS, LONGUEUR = 12, 120
DE_PASSAGE = 5                               # au plus, parmi les douze, de phrases qu'aucune famille ne reconnaît
OUBLI_RENDEZ_VOUS = 45                       # jours après : un entretien passé depuis longtemps n'est plus une nouvelle
DES_NOUVELLES = 21                           # jours pendant lesquels on lui demande, une fois, comment ça s'est passé
_MOIS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()
_JOURS = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()

_SENSIBLE = re.compile(
    r"\b(?:sida|vih|hiv|seropositi\w*|cancer\w*|diabet\w*|drepanocyt\w*|hepatit\w*|palu\w*|fievre|douleurs?|souffr\w*|diagnosti\w*|(?:probleme|souci)s?\s+(?:au|aux|de|a\s+la|a\s+l')\s*(?:sante|vue|dos|coeur|peau|reins?|foie|yeux|oeil|jambes?|pieds?|mains?|tete|ventre|poumons?)|epilep\w*|asthm\w*|tubercul\w*|malad\w*|hospitalis\w*|handicap\w*|operee?|enceinte|grossesse|accouch\w*|avort\w*|fausse\s+couche|"
    r"depress\w*|deprim\w*|suicid\w*|psychiatr\w*|psycholog(?:ue|iquement)|medicaments?|"
    r"musulman\w*|islam\w*|chretien\w*|catholique\w*|evangeli\w*|protestant\w*|eglise|mosquee|imam|pasteur|pretre|vodoun\w*|vaudou|relig\w*|pri(?:e|er|eres?)|dieu|allah|jesus|seigneur|ramadan|careme|bapt\w*|"
    r"politi\w*|militante?|vot(?:e|er|ais)|syndi\w*|ethnie|homosexuel\w*|gay|lesbienne|sexuel\w*|viol(?:ee?|eur)?|agress\w*|battue?|frapp\w*|violen\w*|prison|condamn\w*|garde\s+a\s+vue|proces|casier|"
    r"perdu\s+(?:mon|ma|mes|le|la|un|une)\s+(?:petite?\s+|grande?[- ]?)?(?:pere|mere|papa|maman|parents?|mari|femme|fils|fille|enfant|bebe|frere|s(?:oe|œ)ur|oncle|tante|grand\w*|ami\w*)|"
    r"(?:suis|famille|ethnie|originaire|moitie)\s+(?:une?\s+|d'une\s+famille\s+)?(?:fon|yoruba|goun|mina|adja|bariba|dendi|peulh?|haoussa|ewe|somba)|"
    r"mort\w*|dece\w*|deuil|enterr\w*|obseques|veuve?|orphelin\w*|divorc\w*|separee?|ex[- ](?:mari|femme)|sans[- ]papiers|(?:mes|de|les|en)\s+papiers|clandestin\w*|irreguli\w*|expuls\w*|refugie\w*|asile|alcool\w*|drogue\w*|"
    r"tromp\w*|malentendant\w*|sourde?|aveugle|mal\s?voyant\w*|fauteuil\s+roulant|traitement\s+(?:pour|contre)|(?:la\s+)?police\s+m'a|arretee?\s+par|"
    # Ce qu'elle dit d'elle un jour de découragement ne la définit pas : on ne le lui ressort jamais.
    r"suis\s+(?:une?\s+)?(?:echec|ratee?|honte|incapable|bon(?:ne)?\s+a\s+rien|moins\s+que\s+rien|inutile))\b")
# « à l'hôpital » : une maladie, sauf pour qui y travaille. « La santé » seule est un domaine d'études ; « ma santé » est la sienne.
_HOPITAL = re.compile(r"\b(?:hopita\w+|clinique|(?:ma|sa|notre|etat\s+de|raisons?\s+de|soucis?\s+de|problemes?\s+de)\s+sante|me\s+(?:soigne\w*|faire\s+soigner))\b")
_AU_TRAVAIL = re.compile(r"\b(?:licence|master|etud\w*|diplome\w*|formation|metier|travaill\w*|boss\w*|stage\w*|poste|infirmi\w*|aide[- ]soignant\w*|sage[- ]femme|medecin|caissi\w*|agent\w*|embauch\w*|entretien)\b")
_FORMULE_PIEUSE = re.compile(r"\b(?:(?:par\s+la\s+)?gr[âa]ce\s+(?:à|a|de)|merci\s+(?:à|a)|si|avec\s+l'aide\s+de)\s+(?:dieu|allah|j[ée]sus|(?:le|au)\s+seigneur)(?:\s+(?:le\s+)?veut)?\s*,?\s*", re.I)
# Une remarque sur le service n'apprend rien de la personne.
_A_NOUS = re.compile(r"\b(?:liens?|pdf|fichiers?|messages?|reponses?|menus?|boutons?|options?|offres?|annonces?|sites?|pages?|notifications?|bot|nexmove|application|ta|ton|tes|votre|vos|vouvo\w*|tutoi\w*|"
                     r"tu|(?<!rendez[- ])vous)\b(?!\s+(?:sais|vois|savez|voyez)\b)|^\s*(?:oublie\w*|note\w*|dis|rappel\w*|ok|merci)\b|\bon\s+(?:m'?\s*a\s+dit|me\s+(?:demande|dit))\b")
_CANDIDATURE = re.compile(r"\b(?:postul\w*|candidat\w*|deposee?s?)\b")      # « postulé à quarante offres sans réponse » parle d'elle

_PROCHE = r"(?:mon|ma|mes|chez\s+une?)\s+(?:petite?s?\s+|grande?s?[- ]?)?(?:pere|mere|papa|maman|parents?|mari|femme|epou\w+|oncle|tante|freres?|s(?:oe|œ)urs?|famille|tut(?:eur|rice)|copain|copine|cousine?s?|fils|filles?|enfants?|neveu|niece)"
_NOMBRE = r"(?:\d{2,3}[ .]?\d{3}\b|\d+\s*(?:f|fcfa|cfa|francs?|mille|millions?|euros?)\b|\b(?:cent|cinquante|vingt)\s+mille\b)"
_DIPLOME = r"(?:bac\w*|bepc|cap|bts|dut|licence|master|doctorat|permis|concours|diplome\w*|certificat\w*|attestation|toefl|ielts|tcf|delf|dalf|bourse|cqp|cqm|semestre|annee|examen)"
_PASSE = r"\bj'?\s*ai\s+(?:\w+\s+){0,3}?"
_QUAND = (r"\b(?:demain|apres[- ]demain|ce\s+(?:soir|matin)|cet\s+apres[- ]midi|(?:" + "|".join(_JOURS) + r")|la\s+semaine\s+prochaine|le\s+mois\s+prochain|dans\s+(?:\d+|une?|deux|trois|quatre|cinq)\s+(?:jours?|semaines?|mois)|"
          r"(?:le\s+)?\d{1,2}(?:er)?\s+(?:" + "|".join(_MOIS) + r")|le\s+\d{1,2}\b)")

# (famille, motif sur la phrase sans accents ni majuscules). La première qui convient l'emporte.
_FAMILLES = tuple((nom, re.compile(motif)) for nom, motif in (
    ("rendez-vous", r"(?:\bj'?\s*ai\s+(?:\w+\s+){0,3}?(?:entretien|interview|rdv|rendez[- ]vous|examen|concours|oral|test|composition|soutenance)|\bje\s+(?:passe|commence|soutiens|compose|pars|demarre)\b)(?=.*" + _QUAND + ")"),
    ("pour qui", r"\b(?:je\s+(?:cherche|demande|t'ecris|ecris|me\s+renseigne)|c'est)\s+(?:\w+\s+){0,3}?pour\s+(?:mon|ma|mes|une?)\s+(?:petite?\s+|grande?[- ]?)?(?:frere|s(?:oe|œ)ur|fils|fille|enfants?|neveu|niece|cousine?|mari|femme|amie?|copain|copine)\b"),
    ("échec", _PASSE + r"(?:rate|echoue|loupe|foire|redouble)\b|" + _PASSE + r"perdu\s+(?:mon|ma|une?|le|la)\s+(?:emploi|travail|poste|job|boulot|bourse|place|annee|contrat|stage)\b|"
              r"\b(?:on\s+m'a|ils\s+m'ont|elle\s+m'a|il\s+m'a|j'?\s*ai\s+ete)\s+(?:\w+\s+){0,2}?(?:refus\w+|rejet\w+|recal\w+|ecart\w+|elimin\w+)\b|\b(?:n'?\s*ai|j'?\s*ai)\s+pas\s+(?:ete\s+(?:retenue?|prise?|admise?|acceptee?)|eu\s+(?:le|la|mon|ma)\s+" + _DIPLOME + r")|"
              r"\bm'?\s*ont\s+(?:refuse|pas\s+(?:pris|retenu))"),
    ("arrêt", _PASSE + r"(?:arrete|abandonne|quitte|interrompu|demissionne|laisse\s+tomber)\b|\b(?:j'?\s*ai\s+ete|on\s+m'a|je\s+suis)\s+(?:virer?|viree?|renvoyee?|licenciee?(?!\s+(?:en|es)\s+(?!" + "|".join(_MOIS) + r"))|au\s+chomage|sans\s+emploi|en\s+fin\s+de\s+contrat)\b|\bmon\s+contrat\s+(?:finit|se\s+termine|est\s+fini)"),
    ("réussite", _PASSE + r"(?:eu|obtenu|valide|reussi|decroche|fini|termine)\s+(?:\w+\s+){0,2}?" + _DIPLOME + r"\b|\bje\s+(?:suis|viens\s+d'etre)\s+(?:admise?|recue?|diplomee?|major\w*)\b"),
    ("expérience", r"\bj'?\s*ai\s+(?:\w+\s+){0,2}?(?:travaille|bosse|exerce|enseigne|encadre|gere|tenu|vendu)\b|" + _PASSE + r"fait\s+(?:\w+\s+){0,2}?(?:stages?|jobs?|service|volontariat|benevolat|apprentissage|formation|petits\s+boulots)\b|"
                   r"\bj'?\s*ai\s+(?:\w+\s+){0,3}?(?:ans?|mois)\s+d'experience\b|\bj'?\s*ai\s+ete\s+\w+\s+(?:pendant|chez|dans|durant|\d)|\bje\s+(?:travaille|bosse)\s+(?:deja\s+|actuellement\s+)?(?:comme|chez|dans|en\s+tant|a\s+mon\s+compte|au|a\s+la|pour)\b|"
                   r"\bje\s+(?:vends|tiens|gere|enseigne|donne|repare|couds|tresse|coiffe|conduis)\b"),
    ("horaires", r"\bje\s+(?:travaille|bosse|suis\s+(?:prise?|libre|disponible|occupee?)|peux\s+(?:etudier|travailler|suivre))\b.{0,40}\b(?:matins?|soirs?|nuit|journee|week[- ]?ends?|\d+\s*h\w*|temps\s+(?:plein|partiel)|mi[- ]temps)\b|\bje\s+me\s+leve\b"),
    ("argent", r"(?=.*(?:\bj'|\bje\b|\bmon\b|\bma\b|\bmes\b|\bnous\b|\bon\b|\bm'))(?=.*\b(?:ai|peu(?:x|t|vent)|budget|mettre|gagne\w*|paie\w*|paye\w*|economis\w*|cote|rembours\w*|donne\w*|envoie\w*|touche|propos\w*)\b).*" + _NOMBRE +
               r"|\bje\s+(?:dois\s+rembourser|rembourse|paie|paye)\b.{0,25}\b(?:pret|dettes?|credit|loyer|ecolage|scolarite)|\bj'?\s*ai\s+(?:une?|des|beaucoup\s+de)\s+(?:dettes?|pret|credit)\b"),
    ("moyens", r"\bj(?:e\s+n)?\s*'?\s*ai\s+(?:pas|plus|juste|seulement|que|deja|enfin)?\s*(?:encore\s+|toujours\s+)?(?:de\s+|d'|du\s+|des\s+|une?\s+|qu'une?\s+|mon\s+|ma\s+|la\s+|l'|achete\s+une?\s+|trouve\s+une?\s+|recu\s+une?\s+)?"
               r"(?:ordi\w*|pc|laptop|telephone|smartphone|android|moto|voiture|velo|connexion|internet|wifi|electricite|courant|passeport|compte\s+bancaire|machine\s+a\s+coudre|machine|imprimante|carte\s+d'identite|acte\s+de\s+naissance|cip)\b"),
    ("famille", r"\bj'?\s*ai\s+(?:\w+\s+){0,2}?(?:enfants?|enfan|gosses?|garcons?|fils|filles?|jumeaux|jumelles)\b|\bje\s+suis\s+(?:\w+\s+)?(?:mariee?|celibataire|fiancee?|en\s+couple|pere|mere|papa|maman|l'ainee?)\b|"
                r"\bje\s+(?:garde|m'occupe\s+d[eu]|nourris|soutiens|aide)\s+(?:mon|ma|mes|toute\s+ma)\b|\b" + _PROCHE + r"\s+(?:[\w']+\s+){0,3}?(?:pas\s+d'accord|veu\w+|refus\w+|oblig\w+|pousse\w*|souhait\w+|exig\w+|interdi\w+|accept\w+|compte\w*|peu(?:t|vent)|pai\w+|pay\w+|"
                r"souti\w+|aid\w+|herberg\w+|heberg\w+|finan\w+|d'accord|travaill\w+|habit\w+|vit|vivent|est|sont|m'\w+)\b"),
    ("rêve", r"\bje\s+reve\b|\bmon\s+(?:\w+\s+)?(?:reve|ambition)\b|\bje\s+(?:veux|voudrais|souhaite\w*|compte|aimerais)\s+(?:\w+\s+){0,2}?(?:ouvrir|creer|monter|lancer|devenir|construire)\b|\bj'aimerais\s+(?:\w+\s+){0,2}?(?:ouvrir|creer|monter|lancer|devenir)\b|"
             r"\ba\s+long\s+terme\b|\bplus\s+tard\s*,?\s+je\s+(?:veux|voudrais|serai|vais)"),
    ("freins", r"\bj'?\s*ai\s+(?:\w+\s+)?(?:peur|honte|du\s+mal|des\s+difficultes)\s+(?:de|a|d'|en|avec|pour)|\bje\s+suis\s+(?:\w+\s+)?(?:timide|reservee?|introvertie?)\b|\bje\s+(?:stresse|begaie|panique)\b|\bconfiance\s+en\s+moi\b"),
    ("langues", r"\bje\s+(?:ne\s+)?(?:parle|comprends|maitrise|me\s+debrouille)\b.{0,40}\b(?:anglais|francais|fon|yoruba|mina|goun|dendi|bariba|adja|espagnol|allemand|arabe|chinois|portugais|haoussa|ewe|langues?)\b"),
    ("refus", r"\bje\s+(?:deteste|hais)\b|\bje\s+(?:n'?e?\s*)?(?:aime|supporte)\s+(?:pas|plus|vraiment\s+pas)\b|\bj'aime\s+pas\b|\bje\s+(?:ne\s+)?(?:veux|peux|pourrai|voudrais)\s+(?:plus|pas|jamais)\b|\b(?:hors\s+de|pas)\s+question\s+(?:de|que)\b|\b(?:ne\s+)?me\s+(?:dit|tente|plait|convient)\s+(?:rien|pas)\b"),
    ("goûts", r"\bj'\s*(?:aime|adore)\b|\bj'?\s*ai\s+toujours\s+(?:ete\s+(?:bon(?:ne)?|forte?|douee?|nul(?:le)?|a\s+l'aise)|aime|voulu)\b|\bje\s+(?:prefere|suis\s+(?:\w+\s+)?(?:passionnee?|douee?|forte?|bon(?:ne)?|a\s+l'aise|nul(?:le)?))\s+(?:par|en|avec|pour|dans|de|les?|la|a|travailler|d')\b|\bma\s+passion\b"),
))
# Les tournures ci-dessus en ont lu dix-huit sur trente-quatre au premier essai : personne ne prévoit toutes les phrases. Une phrase affirmée, à
# la première personne, qui parle d'études, de travail, d'argent, de temps ou de moyens et ne demande rien, est gardée elle aussi.
_ELLE = re.compile(r"\b(?:je|j|jsuis|chui|jai|g)\b|\bj'|\b(?:m'|me\s+)(?:a|ont|avait|refuse\w*|laisse\w*)\b|"
                   r"\b(?:mon|ma|mes|notre|nos)\s+(?:\w+\s+){1,4}?(?:est|sont|a|ont|va|vont|ne|n'\w+|fai\w*|vend\w*|peu\w*|doi\w*|cherch\w*|travaill\w*|gagn\w*|compt\w*|dur\w*|finit|commence\w*|s'\w+|refus\w*)\b|\b(?:chez|pour)\s+moi\b|\b(?:il\s+me\s+(?:reste|faut|manque)|me\s+fai\w+)\b|\bmoi\s*,?\s+c'est\b|\bc'est\s+moi\b|\bon\s+est\s+\w+\s+a\s+la\s+maison\b")
_SUJET = re.compile(
    r"\b(?:bac\w*|bepc|cap|bts|dut|licence|master\w*|doctorat|these|fac|universit\w*|ecoles?|college|lycee|terminale|classe|semestre|semestres|serie|scolarite|ecolage|diplom\w*|etud\w*|cours|formation\w*|formee?|apprenti\w*|concours|examens?|"
    r"maths?|mathematiques|physique|chimie|svt|economie|comptabilite|droit|informatique|langues?|anglais|francais|redaction|calcul|niveau|notes|moyenne|"
    r"travail\w*|boulot|job|boss\w*|emplo[iy]\w*|postes?|chomage|stage\w*|contrat|patron\w*|metier|salaire|paye?e?|experience|vir(?:er|ee?)|licenci\w*|exclue?|renvoy\w*|postul\w*|candidatur\w*|recruteurs?|entretiens?|rappelee?|"
    r"boutique|champs?|ferme|atelier|marche|commerce|vend\w*|vente|taxi|zem\w*|chantier|bureau|hotel|restaurant|banque|entreprise|menage|garde\w*|"
    r"argent|economies|epargne|moyens|dettes?|credit|pret|loyer|budget|frais|francs?|fcfa|bourse|ordi\w*|pc|portable|telephone|connexion|internet|forfait|courant|electricite|moto|voiture|permis|transport|passeport|visa|"
    r"matins?|soirs?|nuits?|week[- ]?ends?|dimanches?|samedis?|vacances|rentree|disponible|libre|heures?|mois|ans?|retraite|" + "|".join(_MOIS) + r"|enfan\w*|parents?|famille|mari|femme|"
    r"nul(?:le)?|doue\w*|forte?|kiffe|passion\w*|supporte|genre\s+de\s+travail|manuelle?|musique|dessin\w*|mecanique|cuisin\w*|coutur\w*|sport|quitter|partir|voyager|demenager|rester|conduire|nourrir|maison|deplacer|memoire|attestation|employeur|village|campagne|nature|animaux|plantes|terre|elevage|agricult\w*|en\s+charge)\b|\bje\s+sais\s+\w+(?:er|ir|re)\b")
_ELLE_DEMANDE = re.compile(
    r"\b(?:je\s+(?:cherche|recherche|veux(?!\s+bien)|voudrais|souhait\w+|demande|peux\s+(?:avoir|faire|savoir|trouver)|dois\s+faire|fais\s+(?:quoi|comment))|j(?:'|e\s+)?(?:aimerais|v(?:eu|e|x)\b)|jveu\w*|aide[rsz]?|donnez?[- ]moi|montre|trouve[rsz]?|envoie|explique|"
    r"comment|quel(?:le)?s?|combien|pourquoi|ou\s+(?:trouver|postuler)|quoi|est[- ]ce|existe|besoin\s+(?:d'|de\s+(?:toi|ton|savoir|conseils?|renseignements?))|te|t'\w+|cv|lettres?|donnees|erreurs?|anomalie|bug|impossible\s+de|(?:il|on)\s+me\s+(?:re)?(?:demande|dit)|au\s+courant|stp|svp|bonjour|bonsoir|merci|d'accord|compris?|pas\s+compris)\b|"
    r"^\s*(?:et\s+|mais\s+|alors\s+)?(?:arrete\w*|cherche\w*|efface\w*|garde\w*|supprime\w*|enleve\w*|retire\w*|ajoute\w*|change\w*|corrige\w*|(?:mon|ma|mes)\s+(?:ami\w*|cousin\w*|voisin\w*|copains?|copines?|collegues?)|toutes?\s+mes|tous\s+mes|mets|mettez|parle\w*|prepare\w*|regarde\w*|veuillez|laisse\w*|fais|faites)\b")
DUN_ELEVE = frozenset(("goûts", "refus", "rêve"))        # §9 de la page : « ta classe ou ta série, ce qui t'intéresse, tes résultats »
_FAMILLE_DITE = re.compile(rf"\b{_PROCHE}\b|\b(?:parents?|enfants?|famille)\b|{_NOMBRE}")
_VIDES = frozenset("avec dans pour plus sans mais cette cela etre avoir fait faire suis veux peux peut dois encore vraiment bien idee chose choses truc tout tous toute mon mes ton tes que qui une des les aux est pas trop tres deja".split())


def _plie(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texte or "").lower().replace("’", "'")) if unicodedata.category(c) != "Mn")


def _phrases(texte: str) -> list:
    """Les phrases affirmées, assez courtes pour être gardées. D'une question, seulement ce qui la précède."""
    out = []
    for p in re.findall(r"[^.!?;\n]+(?:\.(?=\d)[^.!?;\n]+)*[.!?;\n]*", texte):
        corps, question = p.strip(" .!?;\n\t"), "?" in p
        bouts = [corps]
        if question or len(corps) > LONGUEUR:
            bouts = [b.strip(" ,") for b in re.split(r",\s+|\s+(?:donc|alors|du\s+coup|et\s+(?=(?:je|j'|mon|ma|mes|on|tu|c'est|est-ce)\b))", corps) if b and b.strip(" ,")]
            bouts = bouts[:-1] if question else bouts
        out += [b for b in bouts if 8 <= len(b) <= LONGUEUR]
    return out


def _lectures(phrase: str) -> dict:
    return dict.fromkeys((_plie(phrase), _plie(langage.au_propre(phrase))))


def sensible(texte: str, mineur: bool = False) -> bool:
    """À ne garder nulle part : le garde-fou de tout ce qui s'écrit dans le profil à partir d'une conversation."""
    return any(_SENSIBLE.search(p) or (_HOPITAL.search(p) and not _AU_TRAVAIL.search(p)) or (mineur and _FAMILLE_DITE.search(p)) for p in _lectures(texte))


def _interdite(phrase: str, mineur: bool) -> bool:
    """Ce qu'on ne garde pas, quoi qu'en dise un motif ou le modèle d'IA."""
    return (sensible(phrase, mineur)
            or any((_A_NOUS.search(p) and not _CANDIDATURE.search(p)) or re.search(r"\bsi\s+(?:j'|je\b|on\b|mon\b|ma\b|mes\b)", p) for p in _lectures(phrase))
            or not _mots(phrase)                        # « je ne veux pas » : quoi donc ?
            or Masque().cacher(phrase) != phrase)       # un numéro ou une adresse a déjà sa place dans le profil


def _famille(phrase: str) -> str:
    lus = _lectures(phrase)
    return next((nom for p in lus for nom, motif in _FAMILLES if motif.search(p)), "") or (
        "situation" if any(_ELLE.search(p) and _SUJET.search(p) for p in lus) and not any(_ELLE_DEMANDE.search(p) for p in lus) else "")


def _jour_dit(phrase: str, aujourdhui: date) -> date | None:
    """« mardi », « demain », « le 12 janvier » : le jour, tant qu'on sait encore de quelle semaine on parle."""
    p = _plie(phrase)
    if re.search(r"\bapres[- ]demain\b", p):
        return aujourdhui + timedelta(days=2)
    if re.search(r"\bdemain\b", p):
        return aujourdhui + timedelta(days=1)
    if re.search(r"\bce\s+(?:soir|matin)|cet\s+apres[- ]midi\b", p):
        return aujourdhui
    if m := re.search(rf"\b(\d{{1,2}})(?:er)?\s+({'|'.join(_MOIS)})\b", p):
        for an in (aujourdhui.year, aujourdhui.year + 1):
            try:
                d = date(an, _MOIS.index(m[2]) + 1, int(m[1]))
            except ValueError:
                return None
            if d >= aujourdhui:
                return d
    if m := re.search(rf"\b({'|'.join(_JOURS)})\b", p):
        return aujourdhui + timedelta(days=(_JOURS.index(m[1]) - aujourdhui.weekday() - 1) % 7 + 1)
    if m := re.search(r"\bdans\s+(\d{1,2}|une?|deux|trois|quatre|cinq)\s+(jour|semaine)", p):
        n = int(m[1]) if m[1].isdigit() else {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5}[m[1]]
        return aujourdhui + timedelta(days=n * (7 if m[2] == "semaine" else 1))
    return None


def _phrases_a_elle(texte: str) -> list:
    if not texte or len(texte) > 900 or texte.lstrip().startswith("/") or "http" in texte or texte.count("\n") > 8:
        return []                                       # une annonce ou une lettre collée parle à la première personne, elle aussi
    return _phrases(_FORMULE_PIEUSE.sub("", texte))


def _note(phrase: str, f: str, aujourdhui: date) -> dict:
    note = {"f": f, "dit": re.sub(r"\s+", " ", phrase), "le": aujourdhui.isoformat()}
    if f == "rendez-vous" and (j := _jour_dit(phrase, aujourdhui)):
        note["pour"] = j.isoformat()
    return note


def lues(texte: str, aujourdhui: date, mineur: bool = False) -> list:
    """Ce que ce message confie : [{"f": famille, "dit": ses mots, "le": jour, "pour": jour du rendez-vous}]."""
    vues = [(p, _famille(p)) for p in _phrases_a_elle(texte) if not _interdite(p, mineur)]
    return [_note(p, f, aujourdhui) for p, f in vues if f and (not mineur or f in DUN_ELEVE)]


# Le modèle qui répond désigne ce que les motifs n'ont pas vu, dans le même appel. Il ne fait que montrer du doigt : la phrase gardée est
# celle qu'elle a écrite, jamais la sienne, et les interdits du code passent après lui.
A_RETENIR = (' "retenir" = une chose qu\'elle vient de dire d\'elle et qui servira encore dans un mois (famille à charge, argent, horaires, moyens, échec, projet), recopiée avec '
             "SES mots ; vide le plus souvent, et toujours vide pour sa santé, sa religion, ses papiers ou un deuil.")
FORME_RETENIR = '"retenir":""'


def proposee(montree: str, texte: str, aujourdhui: date, mineur: bool = False) -> list:
    """La phrase de SON message que le modèle a montrée. Rien s'il l'a inventée ou arrangée."""
    voulus = _mots(montree)
    if not voulus:
        return []
    part, phrase = max(((len(voulus & _mots(p)) / len(voulus), p) for p in _phrases_a_elle(texte)), default=(0, ""), key=lambda x: x[0])
    if part < 0.8 or _interdite(phrase, mineur) or any(_ELLE_DEMANDE.search(p) for p in _lectures(phrase)):
        return []
    f = _famille(phrase) or "situation"
    return [_note(phrase, f, aujourdhui)] if not mineur or f in DUN_ELEVE else []


def _mots(texte: str) -> set:
    return {m[:6] for m in re.findall(r"[a-z0-9]+", _plie(texte)) if (len(m) > 3 or m.isdigit()) and m not in _VIDES}


def _remplace(neuve: dict, ancienne: dict) -> bool:
    """La même chose redite, ou corrigée : « je n'ai pas d'ordinateur », puis « j'ai acheté un ordinateur ». La dernière dite l'emporte."""
    a, b = _mots(neuve["dit"]), _mots(ancienne["dit"])
    return a == b or (neuve["f"] == ancienne["f"] and bool(a & b) and len(a & b) * 2 >= min(len(a), len(b)))


def garder(notes: list, neuves: list, aujourdhui: date, mineur: bool = False) -> list:
    """Les notes après ce message. Douze au plus : la plus ancienne part."""
    garde = [n for n in notes or [] if isinstance(n, dict) and n.get("dit") and not any(_remplace(x, n) for x in neuves)] + list(neuves)
    if mineur:                                          # elle vient de dire qu'elle est en terminale : ce qu'on n'aurait pas noté s'en va
        garde = [n for n in garde if n["f"] in DUN_ELEVE and not _FAMILLE_DITE.search(_plie(n["dit"]))]
    limite = (aujourdhui - timedelta(days=OUBLI_RENDEZ_VOUS)).isoformat()
    garde = [n for n in garde if str(n.get("pour") or limite) >= limite]
    trop = [n for n in garde if n["f"] == "situation"][:-DE_PASSAGE]
    return [n for n in garde if n not in trop][-PLUSIEURS:]


def _le(iso: str) -> str:
    try:
        return _date_ecrite(date.fromisoformat(iso))
    except (TypeError, ValueError):
        return ""


def redit(valeur: str, notes: list) -> bool:
    """Une autre ligne du profil n'est qu'un bout d'une de ses phrases (« je ne peux pas quitter ») : la phrase suffit."""
    v = _plie(valeur)
    return len(v) > 5 and any(v in _plie(n["dit"]) for n in notes or [])


def en_clair(note: dict) -> str:
    """Pour elle, dans « que sais-tu de moi ? »."""
    return f"« {note['dit']} »" + (f" ({d})" if (d := _le(note.get("le"))) else "")


def des_nouvelles(notes: list, aujourdhui: date) -> dict | None:
    """Le rendez-vous passé dont on n'a pas encore demandé de nouvelles."""
    return next((n for n in reversed(notes or []) if n.get("pour") and not n.get("demande")
                 and 0 < (aujourdhui - date.fromisoformat(n["pour"])).days <= DES_NOUVELLES), None)


def pour_le_conseiller(notes: list, historique: list, aujourdhui: date, nom: str = "") -> list:
    """Ses confidences, sauf celles qu'on relit déjà dans les derniers messages. Un jour passé est dit passé : un modèle compte mal."""
    recents = _plie(" ".join(str(h.get("content") or "") for h in (historique or [])[-10:] if h.get("role") != "assistant"))
    out = []
    for n in notes or []:
        if _plie(n["dit"]) in re.sub(r"\s+", " ", recents):
            continue
        quand = f"dit le {_le(n.get('le'))}" if n.get("le") else ""
        if n.get("pour"):
            ecart = (date.fromisoformat(n["pour"]) - aujourdhui).days
            quand += f" ; c'{'était' if ecart < 0 else 'est'} le {_le(n['pour'])}" + (", c'est passé" if ecart < 0 else ", aujourd'hui" if not ecart else f", dans {ecart} jour{'s' * (ecart > 1)}")
        out.append(f"« {_sans_nom(n['dit'], nom)} »" + (f" ({quand})" if quand else ""))
    return out
