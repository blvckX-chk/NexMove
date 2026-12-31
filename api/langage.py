"""Remettre au propre ce qu'on écrit au téléphone : SMS, fautes, anglais. Pour COMPRENDRE, jamais pour réécrire.

Module PUR. Ce qui est enregistré, montré ou envoyé au modèle reste le message d'origine.

POURQUOI (v4.93, mesuré le 27/12/2026). Sur 45 phrases neuves en SMS, avec des fautes ou en anglais, le code en
comprenait 8. « je cherche une bource pour le canda » ne donnait rien, et sans IA la personne était perdue.

La règle qui compte : un vrai mot ne se corrige pas. « course » n'est pas « bourse » mal écrit. Un mot n'est corrigé que
vers la liste fermée `_MOTS`, et `_VRAIS_MOTS` protège les mots du dictionnaire qui leur ressemblent.
"""
from __future__ import annotations

import re
from functools import lru_cache

import sources_officielles as so

plie = so.plie

# ── 1. Le SMS ───────────────────────────────────────────────────────────────────────────────
_ABREGE = dict(x.split(":") for x in """
slt:salut|bjr:bonjour|bsr:bonsoir|cmt:comment|cment:comment|commen:comment|comen:comment|coment:comment|mecano:mécanicien|mécano:mécanicien|profs:professeurs|viza:visa|pr:pour|pck:parce que|pcq:parce que|pk:pourquoi|pq:pourquoi
pkoi:pourquoi|pourkoi:pourquoi|prkoi:pourquoi|ds:dans|vs:vous|ns:nous|tt:tout|ts:tous|mm:même|bcp:beaucoup|bocou:beaucoup|tjr:toujours
tjrs:toujours|jms:jamais|qd:quand|kan:quand|kand:quand|qlq:quelque|qq:quelque|qqn:quelqu'un|qqch:quelque chose|ke:que|ki:qui|kel:quel
kelle:quelle|kels:quels|koi:quoi|dmd:demande|px:peux|pe:peux|cb:combien|cbien:combien|dsl:désolé|nn:non|wi:oui|auj:aujourd'hui
rech:recherche|bac+2:bac +2|taf:travail|taff:travail|djossi:travail|djosi:travail|boulo:boulot|bulo:boulot|stag:stage
nimporte:n'importe|ossi:aussi|avk:avec|ac:avec|msg:message|bsoin:besoin|bezoin:besoin|compri:compris|pa:pas|secu:sécurité
compta:comptabilité|just:juste|dispo:disponible|tro:trop|mrc:merci|ofre:offre|ofres:offres|dotre:d'autre|dotres:d'autres|otre:autre|otres:autres|dakor:d'accord|dacc:d'accord|fair:faire|fèr:faire
""".replace("\n", "|").strip("|").split("|") if x)
_SERIE = r"(?<!\bbac )(?<!\bserie )(?<!\bsérie )(?<!\bterminale )(?<!\btle )(?<!\bpermis )(?<!\blangage )"
_ORAL = [(re.compile(m, re.I), r) for m, r in (
    (r"\b(?:chui|chuis|jsui|jsuis|je\s+sui|je\s+ss)\b", "je suis"),
    # Aucun mot ne commence par « j » suivi d'une consonne : c'est toujours « je ».
    (r"\bj(?!pe?g\b|son\b|ob)(?=[bcdfgklmnpqrstvwxz]\w)", "je "), (r"\bj\s+(?=[a-zé]{3,})", "je "),
    (r"\bj(?=(?:ai|aim\w+|étud\w+|etud\w+|habit\w+|arriv\w+|avai\w+|attend\w*|écri\w*|ecri\w*|espèr\w*|esper\w*)\b)", "j'"),
    (r"\bjador(?:e|er|é)?\b", "j'adore"), (r"\bjen\b", "j'en"),
    (r"\bd(?=(?:autres?|avoir|[êe]tre|aller|envoyer)\b)", "d'"), (r"\bm(?=(?:int[ée]ress|envoy|appel|[ée]cri|inscri)[a-zé]*\b)", "m'"),
    (r"\b(pas|que|comme|avec|pour)\s+sa\b(?=\s*(?:$|[?!.,]|que\b|qu'|ke\b))", r"\1 ça"), (r"\bcorespon(?:d|de|dent|dé|dant)?\b|\bcorrespon(?:de|dé|dant)?\b(?=\s+pas\b)", "correspondent"), (r"\b(je|j'y)\s+compren(?:d|ds|t)?\b", r"\1 comprends"),
    (r"\bsuis\s+diplom(?:er|é|ée|e)\b", "suis diplômé"),
    (r"\b(vous|vs)\s+etes\b", "vous êtes"), (r"\bde\s+(m'|me\s+)([a-z]+)é\b", r"de \1\2er"),
    (r"\bmes\s+donn[ée]e?s?\b", "mes données"), (r"\b(quel(?:le)?s?)\s+et\s+(?=(?:le|la|les|votre|ton|ta)\b)", r"\1 est "),
    (r"\b(mes|les|des)\s+([ée])tude\b", r"\1 \2tudes"),
    (r"\bjé\b", "j'ai"), (r"\bg(?=\s+(?:mon|un|une|1|le|la|pas|pa|fini|eu|besoin|bsoin|fait|perdu|deja|déjà|trouv\w+|r[ée]ussi|obtenu|arr[êe]t\w+|bac)\b)", "j'ai"),
    (r"\bje\s+(?:veu|veut|vx|ve|v)\b", "je veux"), (r"\bje\s+(?:peu|peut|pe|px)\b", "je peux"), (r"\btu\s+(?:peu|peut|pe)\b", "tu peux"),
    (r"\bje\s+(?:r?e?ch[ea]?r?ch?e?r?s?)\b", "je cherche"),
    # Le verbe, pas le métier : « la recherche clinique » reste. « je recherche un emploi » cherchait un poste
    # de « recherche » (26/12/2026).
    (r"\bje\s+recherche\b", "je cherche"), (r"\b(?:a|à)\s+la\s+recherche\s+(?=d[e'u])", "cherche "),
    (r"(?<!\bla )(?<!\bma )(?<!\bune )(?<!\bde )(?<!\bta )(?<!\ben )(?<!\bvotre )\brecherche\s+(?=(?:un|une|des|du|d')\b)", "cherche "),
    # « demploi », « dun » : l'apostrophe est la première chose qu'on ne tape plus.
    (r"\bd(?=(?:une?|emplois?|offres?|[ée]tudes?|embauche|entretien|abord|apprentissage|alternance|orientation)\b)", "d'"),
    (r"\bl(?=(?:emploi|offre|universit[ée]|[ée]cole|entretien|informatique|[ée]tranger)\b)", "l'"),
    (_SERIE + r"\bd\s+(?=[aeiouéèh]\w{2,})", "d'"),
    (r"\bkes?\s*k(?:e|i)?\b|\bkeske\b|\bkesk\b", "qu'est-ce que"),
    (r"\b(?:y\s*a|ya|ia)\s*-?\s*t?[ -]*il\b", "y a-t-il"), (r"\b(?:ya|ia|y'a)\b", "il y a"),
    (_SERIE + r"\bc\s+(?=[a-zéà])", "c'est "),
    (r"(?<!bac )(?<!niveau )(?<!terminale )(?<!licence )(?<!master )(?<!page )(?<!option )(?<![\d.,/+-])\b1\s+(?=[a-zéè]{2,})", "un "), (r"\b1er\b", "premier"), (r"\b1(?:e|è)re\b(?=\s+(?:emploi|exp))", "première"),
    (r"\bsa\s+(?=(?:co[uû]te|marche|va|fait|veut|sert|existe|bug\w*|dure|donne|m')\b)", "ça "),
    (r"\b(comment|pour|peux|veux|quoi|dois|cmt|pr|m[ée]tier)\s+fr\b(?!\s*$)", r"\1 faire"),
    (r"^fait(?:e|es)?\s+(?=(?:moi|mon|ma|un|une)\b)", "fais "), (r"\btrouv\s+moi\b", "trouve-moi"), (r"^trouv(?:er|é)\s+(?=moi\b)", "trouve-"),
    (r"\b(du|un|de|le|mon|ce)\s+(?:travailles?|travaill?|travaile?s?|trav[ae]il+e?s?)\b", r"\1 travail"),
    (r"\b(cherche|trouver?|veux)\s+(?:travailles?|travaile?s?)\b", r"\1 travail"), (r"\btrava(?:ille?|il)\b(?=\s*$)", "travail"),
    (r"\b(cherche|trouver?|un|d'|offres?\s+(?:de|d'))\s*(?:emploie[srz]?|emploit|enploi\w*)\b", r"\1 emploi"),
    (r"\bma\s+(?=(?:refus[eé]|dit|donné|demandé|rejet[eé])\b)", "m'a "), (r"\bpas\s+compri\b", "pas compris"),
    # « je veux allé », « pour travaillé » : même son, et l'infinitif est ce que toutes nos règles attendent.
    (r"\b((?:veux|voudrais?|peux|dois|vais|aimerais?|pour|faut|sans|comment|me)\s+(?:me\s+|m'|te\s+)?[a-zà-ÿ]{2,})(?:é|ée|és|ez)\b", r"\1er"),
    (r"^([a-zà-ÿ]{3,})é\s+(?=(?:mon|ma|mes|un|une)\b)", r"\1er "),
    (r"\bimport\s+quel\b", "importe quel"),
    # « nice » est aussi un mot anglais : avec son pays, la ville se lit partout.
    (r"\bà\s+nice\b(?!,? (?:en )?france)", "à Nice, France"))]
_O_PAYS = re.compile(r"\b(?:o|au?x?)\s+(?=([a-zà-ÿ-]+))", re.I)

# ── 2. Les fautes ───────────────────────────────────────────────────────────────────────────
# Les mots dont dépend la réponse, et eux seuls. Tout le reste de la phrase peut être faux sans conséquence.
_MOTS = """emploi emplois travail travailler boulot stage stages stagiaire bourse bourses formation formations offre offres poste postes métier métiers
recrutement logement chambre diplôme diplômé licence master doctorat étudier études orientation concours entretien candidature postuler candidater
inscription université certificat financement apprendre apprentissage alternance chercher cherche recherche corriger supprimer améliorer traduire
comptable comptabilité secrétaire électricien électricité infirmier infirmière mécanicien mécanique chauffeur menuisier menuiserie maçon maçonnerie
plombier plomberie soudeur soudure couture couturier couturière coiffure coiffeur coiffeuse cuisinier cuisinière cuisine serveur serveuse caissier caissière
vendeur vendeuse commercial commerce marketing informatique informaticien développeur réseaux gestion gestionnaire logistique transport magasinier gardien
sécurité enseignant enseignement professeur instituteur médecin médecine pharmacie pharmacien aide-soignant laborantin agriculture agronomie agronome élevage
éleveur journaliste journalisme communication graphiste photographe traducteur interprète juriste droit avocat banque banquier assurance finance économie
architecte architecture ingénieur technicien topographe carreleur peintre peinture réceptionniste hôtellerie restauration tourisme esthétique boulanger pâtissier
pâtisserie livreur ménage nettoyage manutentionnaire statistique cybersécurité psychologue sociologue biologie géographie environnement énergie
""".split()
_PAYS = [n for i, p in so.PAYS.items() for n in (p["nom"],) if p["continent"] == "AF" or i in ("fr", "ca", "be", "ch", "de", "us", "cn", "tr", "in", "jp", "it", "es", "gb", "ru")]
_CORRECTS = {plie(m): m for m in [*_MOTS, *(n for n in _PAYS if re.fullmatch(r"[\w-]{5,}", n))]}
_CORRECTS_COTE = re.compile(r"\bcote\s+d?\s?[' ]?\s?iv+oi?r\w?\b|\bcotedivoire\b", re.I)

# Écrit par `scripts/mots_proches.py`, qui passe un dictionnaire entier : les vrais mots qu'une correction abîmerait.
_VRAIS_MOTS = frozenset("""
affres agronomy algerien ameliorai ameliorais ameliorait ameliore amelioree ameliorees ameliorera ameliores ameliorez angora appendre apprendra
apprendrez architect architects architectura architecturee architecturer architecturez avocates avouat banc bancs bank banks bannimes banqua banquee
banquet banquez banquiez barque basque begin benie benign benimes benir benis benit biology boucot boulange boulangea boulangeai boulangeais
boulangeait boulangee boulangees boulangera boulanges boulangez boulat bouleau bouleaux boulet boulon boulotte boulottes bourbe bourbes bourde bourdes
bourre bourres bouse bouses brulot cambre canarda candidate candidates carreler cassier certifiat certificates cessiez chain chaine chaines chains
chamber chambra chambree chambrer chambrez chauffer cheche chene chercha cherchai cherchais cherchait cherchee cherchees cherchera chercheur cherchez
chide chiee chien chile chime chimes chin china chinde chindes chinee chiner chinez chink chino chins chipe chive coiffer coiffured colores commence
commerca commercee commercer commercez commerciales commere commeree communiquassions comptabilise concoure concoures concourt concouru concourus
concurs condo conga conge contours corrige corrigea corrigeai corrigeais corrigeait corrigee corrigees corrigera corriges corrigez coulure coupure
coutume coutumier coutumiere coutura couturee couturez couturiez cuisimes cuisina cuisinee cuisinez cuisiniez developper diploma diplomai diplomais
diplomait diplomee diplomees diplomer diplomez doctoral doctorates droid droids droites econome economic economise economize economy elavage
electrician electricians electricienne electriciennes electricity elevate elever eludes empli emplis emploies employ employs empois enceignant
enceignent energize energy enlevage enseignait enseignames enseignantes enseignat enseignent enseignerent entretienne entretiennes entretient
environnerent esthetic esthetics ethiopien etude etudiai etudiais etudiait etudie etudiee etudiees etudiera etudies etudiez etudiiez etuves exudes
financa financed financee financer financerent financez formassions formatons franc franche franco francs frange frank franks franque franques fronce
gabie gabion gainee galon gambe gambier gambit gambits gamble gamma gammas garden gardian gardians gardienne gardiennes gardiez gazon gemma gemmas
gemmat gemmates gena genas genat genates geographe geographic geography glana gordien graphisme graphite guidee guignee guinde guindee guinea guineen
guipee hostellerie infirmer infirmiez informaticienne informaticiennes ingenier ingenieux interpret interpreta interpreted interpretee interpreter
interpretez interprets italic italien jalon japan japonne japonnes jappons journalise journalises journalism journalist journalists jupon jurist
jurists laborantines libera liberai libre libyen licenced licencie license livrer logerent logistic logistics maconne maconneriez maconnes macron
magasiner magasiniez malter manage manages maser masher mason masons masser massions massons mastery mater mations matons matrice matter mauritanien
meatier mecanicienne mecaniciennes medicine mefier melanique menace menade menagea menagee menager menagez menuiser menuiseriez menuisiez meter meters
metrer mettiez minage mister muster nager neiger nicer nigerian nigger niggers nigher niter offer offers offrez offris orientassions paste pastes
patisser patisseriez patissiez pause pauses peausse peausses peindre peinte peintura peinturee peinturer peinturez penture peste pestes pharmacienne
pharmaciennes pharmacy phonographe photograph photographed photographer photographie photographs photography piste pistes plombemie plomber plomberiez
plombiez poete poetes pointure ponte pontes porte portes posates pose posee posees poses posh posies poss posse posses post posta postas posted postee
postees poster posters postez posts postulai postulais postulait postule postulee postulees postulera postules postulez potes processeur professer
psychologie rassie receptionist receptionists rechercha recherchee rechercher recherchez recruterent reseau restaurassions restoration restorations
reussie roseaux roussie russe sages secretoire securise security sereuse serieuse server sociologie soldeur somalien sondeur souda soudai soudain
soudames soudant soudante soudantes soudas soudat soudent souder soupeur stade stades stag staged stagne stagnes stags stake stakes stale stales stare
stares stase state states statistic statistics stave staves suage suages suasse subisse supprimai supprimais supprimait supprime supprimee supprimees
supprimera supprimes supprimez surisse susse tchao technician technicians technicienne techniciennes topographer topographie topography tourism
touriste traduira traduirez traduise traduite tramail transporta transportes travailed travaillai travaillais travaillait travaille travaillee
travaillees travaillera travailles travailleur travaillez travel traveled traveler travelers travelled traveller travellers travels tunisien turque
turquin typographe university vender veneur vengeur venteuse verdeur zambien zombie
""".split())


def _son(mot: str) -> str:
    """Ce qu'on entend, à peu près : « bource » et « bourse », « amploi » et « emploi » ont la même clé."""
    m = mot.lower().replace("ç", "s").replace("œ", "e")
    m = re.sub(r"(?:é|ée|ées|és|er|ez|ers)$", "E", m)
    m = plie(m[:-1]) + "E" if m.endswith("E") else plie(m)
    m = re.sub(r"[^a-zE]", "", m)
    m = re.sub(r"h", "", m.replace("ph", "f").replace("ch", "C"))
    m = re.sub(r"(?:es|e|s|x)$", "", m) if len(m) > 3 else m
    m = re.sub(r"([mnrlgcptdfs])\1", r"\1" + "\1", m).replace("s\1", "S").replace("\1", "")
    m = re.sub(r"(?:t|S|s|c)i?on(?=$|n)", "Zjo", m)
    m = re.sub(r"[td]$", "", m)
    for a, b in (("eau", "o"), ("au", "o"), ("ou", "U"), ("oi", "W"), ("ain", "in"), ("ein", "in"), ("ai", "e"), ("ei", "e"), ("ay", "e"), ("ill", "y"),
                 ("em", "am"), ("en", "an"), ("om", "on"), ("im", "in"), ("am", "an"), ("qu", "k"), ("q", "k"), ("E", "e")):
        m = m.replace(a, b)
    m = re.sub(r"g(?=[eiy])", "j", m); m = re.sub(r"c(?=[eiy])", "S", m); m = m.replace("c", "k").replace("y", "i")
    m = re.sub(r"(?<=[aeiouUW])s(?=[aeiouUW])", "z", m)
    return re.sub(r"(.)\1", r"\1", m.replace("S", "s"))


_PAR_SON: dict = {}
for _p, _m in _CORRECTS.items():
    _PAR_SON.setdefault(_son(_m), _m)


def _a_une_lettre(a: str, b: str) -> bool:
    """Une lettre oubliée, en trop, changée, ou deux lettres inversées."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    ra, rb = a[i:], b[i:]
    return ra[1:] == rb[1:] or ra[1:] == rb or ra == rb[1:] or (ra[:2] == rb[:2][::-1] and ra[2:] == rb[2:])


def _proche(mot: str) -> str:
    """Le mot de la liste que celui-ci voulait être, sans regarder si c'est un vrai mot. "" s'il n'y en a pas."""
    p = plie(mot)
    if len(p) < 4 or p in _CORRECTS or p.rstrip("sx") in _CORRECTS or p.rstrip("e") in _CORRECTS:
        return ""
    if m := _PAR_SON.get(_son(mot)):
        return _CORRECTS.get(plie(m) + "s", m) if p.endswith("s") else m
    if len(p) >= 5:
        proches = {m for q, m in _CORRECTS.items() if (q[0] == p[0] or {q[0], p[0]} <= set("aeio")) and _a_une_lettre(p, q)}
        proches = {m for m in proches if not (m.endswith("s") and m[:-1] in proches)}
        if len(proches) == 1:
            return proches.pop()
    return ""


@lru_cache(maxsize=4096)
def _corrige(mot: str) -> str:
    p = plie(mot)
    if p in _VRAIS_MOTS or p.rstrip("sx") in _VRAIS_MOTS or so.pays_dans(mot, phrase=False):
        return mot
    return _proche(mot) or mot


# ── 3. L'anglais ────────────────────────────────────────────────────────────────────────────
_EN = frozenset("""i i'm im i've ive i'd you your is are the for my need want looking searching seeking how do does can could would should with and to in any where what
which who from have has don't dont am this that it there of at if find get apply work job jobs free online study learn training scholarship scholarships internship
abroad help make write delete erase remove profile lost they was were not no or hiring courses housing student students about please hello hi thank thanks great useless bad love more""".split())
_FR = frozenset("je j'ai tu il elle nous vous de des du un une le la les en pour et est dans sur mon ma mes au aux que qui avec suis cherche veux pas ou à".split())
_ANGLAIS = [(re.compile(m, re.I), r) for m, r in (
    (r"\bhow\s+(?:do|can|could|should|to)\s+(?:i\s+)?apply(?:\s+(?:to|for|at|with))?(?:\s+the)?\b", "comment postuler à"),
    (r"\b(?:it|this|that|nothing)?\s*(?:does\s*n[o']?t|doesnt|is\s*n[o']?t|isnt|not)\s+work(?:ing|s)?\b", " ça ne marche pas"),
    (r"\b(?:offers?|jobs?)\s+(?:do\s*n[o']?t|dont|does\s*n[o']?t)\s+match\b.*", "les offres ne correspondent pas"),
    (r"\b(?:is|are)\s+(?:so\s+|really\s+|totally\s+)?(?:useless|bad|terrible|rubbish)\b", "sert à rien"),
    (r"\b(?:great|awesome|amazing|excellent|nice|love\s+(?:this|your))\s+(?:bot|app|service|tool)\b", "j'adore ce bot"),
    (r"\bhow\s+much\b.*|\b(?:is|are)\s+(?:it|this|that|you|nexmove|the\s+service)\s+(?:free|paid)\b.*|\bdo\s+i\s+(?:have\s+to\s+)?pay\b.*|\bwhat\s+(?:is|are)\s+(?:the|your)\s+(?:prices?|fees?)\b.*", "combien ça coûte"),
    (r"\b(?:do\s*n[o']?t|dont)\s+have\s+(?:a\s+|any\s+)?(?:cv|resume)\b|\bhave\s+no\s+(?:cv|resume)\b", "n'ai pas de cv"),
    (r"\b(?:write|make|create|build|do|prepare|need)\s+(?:me\s+)?(?:a|my)\s+(?:new\s+)?(?:cv|resume)\b", "créer mon cv"),
    (r"\b(?:delete|erase|remove)\s+(?:all\s+)?my\s+(?:account|profile|data|informations?|cv)\b", "supprimer mon compte"),
    (r".*\bvisa\b.*\b(?:refused|rejected|denied)\b.*|.*\b(?:refused|rejected|denied)\b.*\bvisa\b.*", "on m'a refusé le visa"),
    (r"\b(?:talk|speak|chat)\s+(?:to|with)\s+(?:a\s+|an\s+)?(?:real\s+)?(?:human|person|someone|somebody|advisor|adviser|agent)\b", "parler à quelqu'un"),
    (r"\bprepare\b[^.?!]{0,20}\binterview\b|\binterview\s+preparation\b", "prépare-moi à l'entretien"),
    (r"\b(?:which|what)\s+(?:career|job|field|course|studies)\s+(?:should|can|could)\s+i\s+\w+\b|\bdo\s*n[o']?t\s+know\s+what\s+(?:to\s+(?:do|study)|job)\b.*", "quel métier choisir"),
    (r"\blost\s+my\s+job\b.*", "cherche un emploi"), (r"\bfree\s+(?=(?:online\s+)?(?:training|course|class|certif))", ""),
    (r"\b(?:free\s+)?online\s+(?:courses?|trainings?|classes)\b", "formation en ligne"),
    (r"\b(?:student\s+)?(?:housing|accommodations?|apartments?|flats?|rooms?|hostels?)\b", "logement"),
    (r"\b(?:remote|work\s+from\s+home)\s+(?:jobs?|work|positions?)\b", "emploi à distance"),
    (r"\b(?:want|like|hope|plan)\s+to\s+work\b", "veux travailler"), (r"\b(?:want|like|hope|plan)\s+to\s+(?:study|continue\s+my\s+studies)\b", "veux étudier"),
    (r"\b(?:want|like)\s+to\s+(?:learn|train\s+(?:in|as))\b", "veux apprendre"), (r"\bto\s+study\b", "pour étudier"),
    (r"\b(?:internships?|traineeships?|trainee)\b", "stage"), (r"\b(?:scholarships?|grants?|fellowships?)\b", "bourse"),
    (r"\b(?:trainings?|courses?|classes|certifications?)\b", "formation"),
    (r"\bmedicine\b", "médecine"), (r"\baccount(?:ing|ancy)\b", "comptabilité"),
    (r"\b(?:jobs?|works?|positions?|vacanc(?:y|ies)|employment|openings?)\b", "emploi"),
    (r"\b(?:i\s+am|i'm|im|i\s+have\s+been)\s+(?:currently\s+)?(?:looking|searching|seeking)(?:\s+for)?\b|\b(?:looking|searching)\s+for\b|\bi\s+(?:need|want|would\s+like|'d\s+like|seek)\b(?:\s+to\s+(?:find|get|have))?", "je cherche"),
    (r"\bdo\s+you\s+have\b|\bare\s+there\b|\bany\b", "je cherche"), (r"\b(?:can|could)\s+(?:i|you)\s+(?:find|get|help\s+me\s+(?:find|get))\b", "je cherche"),
    (r"\b(?:i\s+am|i'm|im)\s+(?:an?\s+)?", "je suis "), (r"\bi\s+have\b", "j'ai"), (r"\bi\b", "je"), (r"\bmy\b", "mon"),
    (r"\b(?:to\s+)?abroad\b|\boverseas\b", "à l'étranger"), (r"\b(?:in|at|from)\b", "en"), (r"\bfor\b", "pour"), (r"\band\b", "et"), (r"\bor\b", "ou"),
    (r"\bnot?\b", "pas de"), (r"\b(?:the|an?)\s+(?=\w)", ""))]


def en_anglais(texte: str) -> bool:
    mots = re.findall(r"[a-zà-ÿ']+", texte.lower())
    fr = sum(m in _FR for m in mots)
    return sum(m in _EN for m in mots) >= max(2, 2 * fr + 1)


# ── Tout ensemble ───────────────────────────────────────────────────────────────────────────
_MOT = re.compile(r"[A-Za-zÀ-ÿœŒ]+(?:-[A-Za-zÀ-ÿ]+)*")


@lru_cache(maxsize=2048)
def au_propre(texte: str) -> str:
    """« jveux 1 taf de comptabe o canada » → « je veux un travail de comptable au canada ». Le sens seul."""
    t = re.sub(r"\s+", " ", str(texte or "").replace("’", "'")).strip()
    if not t or len(t) > 600 or t.startswith("/") or "://" in t:
        return t
    if en_anglais(t):
        for motif, r in _ANGLAIS:
            t = motif.sub(r, t)
        return re.sub(r"\s+", " ", t).strip()
    for motif, r in _ORAL:
        t = motif.sub(r, t)
    t = re.sub(r"[A-Za-zÀ-ÿ+0-9]+", lambda m: _ABREGE.get(m[0].lower(), m[0]) if m[0].islower() or m.start() == 0 else m[0], t)
    t = _CORRECTS_COTE.sub("Côte d'Ivoire", t)
    # Un mot à majuscule au milieu d'une phrase est un nom : on n'y touche pas.
    t = _MOT.sub(lambda m: m[0] if m.start() and m[0][0].isupper() else _corrige(m[0]), t)
    return _O_PAYS.sub(lambda m: "au " if m[0].lower().startswith("o") and so.pays_dans(m[1], phrase=False) else m[0], t)
