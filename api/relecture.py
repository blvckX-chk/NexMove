"""Relire la réponse du conseiller avant de l'envoyer : a-t-il répondu, et n'a-t-il rien inventé ?

Module PUR (aucun réseau, aucun modèle d'IA, aucune base).

POURQUOI (v5.5, 31/12/2026). Nos consignes disent déjà « n'invente aucun chiffre », « une seule question », « ne promets pas ». Une consigne
n'est pas un garde-fou : un modèle gratuit l'oublie, et rien ne le voyait. Le code compare maintenant la réponse à ce que le modèle avait
sous les yeux. Un défaut qui touche au fond lui est rendu une fois, nommé, pour qu'il réécrive. S'il recommence, la phrase fautive sort.

LA RÈGLE. Ne signaler que ce qui se vérifie : un montant, un pourcentage, une date, un nom d'établissement absents de ce qu'il a lu, une
action qu'aucun code ne fera, une question sans réponse. Le reste (le ton, la justesse d'un conseil) ne se juge pas ici.
"""
import itertools
import re
import unicodedata
from datetime import date
from typing import NamedTuple

from dates import _MOIS_FR


class Defaut(NamedTuple):
    code: str
    ou: tuple          # (début, fin) de la phrase dans la réponse ; vide quand c'est toute la réponse
    dire: str          # ce qu'on demande au modèle de corriger


# Ceux qu'on rend au modèle. « questions » se corrige sans lui.
GRAVES = frozenset({"montant", "pourcentage", "date", "nom", "promesse", "vide", "combien", "repete", "connu"})
# Ceux dont la phrase sort si le modèle recommence.
_SORTENT = frozenset({"pourcentage", "date", "nom", "promesse", "repete", "connu"})


def _plie(texte: str) -> str:
    """Sans accents, en minuscules, et de la MÊME longueur : les positions servent à retirer une phrase."""
    return "".join((unicodedata.normalize("NFD", c)[0] if unicodedata.combining(unicodedata.normalize("NFD", c)[-1]) else c).lower()[:1] or c
                   for c in (texte or "").replace("’", "'").replace("\u202f", " ").replace("\xa0", " "))


_ENTRE_GUILLEMETS = re.compile(r"«[^»\n]*»|“[^”\n]*”|\"[^\"\n]*\"")
_PHRASE = re.compile(r"[^\n.!?…]+(?:[.!?…](?!\s|$)[^\n.!?…]+)*[.!?…]*[*_)\s]*?(?=\s|$)")


def _phrases(texte: str) -> list:
    """(début, fin, phrase). Une question citée entre guillemets n'est pas posée à la personne."""
    muet = _ENTRE_GUILLEMETS.sub(lambda m: re.sub(r"[.!?…]", "·", m[0]), texte)
    return [(m.start(), m.end(), muet[m.start():m.end()]) for m in _PHRASE.finditer(muet) if m[0].strip(" •*_-·")]


# ── Les chiffres et les dates ──
_NOMBRE = r"\d{1,3}(?:[ .]\d{3})+(?!\d)|\d+"
_MONNAIE = r"(?:f\s?cfa|fcfa|cfa|xof|xaf|francs?|f\b|euros?|eur\b|€|dollars?|usd|\$|nairas?|cedis?|dirhams?)"
_MONTANT = re.compile(rf"(?<![\d.,])({_NOMBRE})\s*(mille|millions?)?\s*{_MONNAIE}")
_POURCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|pour\s?cent\b)|\b(?:\d+|deux|trois|quatre|cinq|six|sept|huit|neuf)\s+(?:\w+\s+){0,2}sur\s+(?:dix|cent|10|100)\b")
_PRUDENT = re.compile(r"\b(?:environ|autour\s+d\w*|a\s+peu\s+pres|ordre\s+de\s+grandeur|a\s+verifier|verifie\w*|en\s+general|souvent|parfois|par\s+exemple|disons|si\s+tu|approximati\w*|"
                      r"plus\s+ou\s+moins|en\s+moyenne|a\s+confirmer|imagin\w+|suppos\w+)\b|[≈~]")
_MOIS = {_plie(m): i for i, m in enumerate(_MOIS_FR, 1)}
_DATE = re.compile(rf"\b(?:(\d{{1,2}}|1er)\s+)?({'|'.join(_MOIS)})(?:\s+(20\d\d))?\b|\b(\d{{1,2}})/(\d{{1,2}})(?:/(20\d\d))?\b|\b(20\d\d)-(\d\d)-(\d\d)\b")
_JOURS_AVANT = re.compile(r"\b(?:ferm\w*|clot\w*|limite|expire\w*|reste)\b[^.!?\n]{0,30}?\b(\d+)\s+jours?\b")


def _nombre(brut: str, echelle: str = "") -> int:
    return int(re.sub(r"\D", "", brut)) * (1000 if echelle == "mille" else 10 ** 6 if (echelle or "").startswith("million") else 1)


def _dates(plie: str) -> list:
    """[(jour, mois, année, position)], 0 pour ce qui n'est pas dit."""
    lues = []
    for m in _DATE.finditer(plie):
        if m[2]:
            lues.append((int((m[1] or "0").replace("er", "")), _MOIS[m[2]], int(m[3] or 0), m.start()))
        elif m[4]:
            lues.append((int(m[4]), int(m[5]), int(m[6] or 0), m.start()))
        else:
            lues.append((int(m[9]), int(m[8]), int(m[7]), m.start()))
    return lues


def _se_calcule(n: int, lus: set) -> bool:
    """Une somme, une différence, une année de salaire : le modèle a le droit de compter avec ce qu'on lui a dit."""
    grands = sorted((x for x in lus if x >= 1000), reverse=True)[:5]
    # « 350 000 par an, plus 25 000 d'inscription, plus 20 000 par mois : 615 000 F. » Chaque somme compte une fois, ou douze.
    if n in {sum(a * k for a, k in zip(grands, ks, strict=True)) for ks in itertools.product((0, 1, 12), repeat=len(grands))} - {0}:
        return True
    grands = [x for x in lus if x >= 100]
    petits = {x for x in lus if 1 < x < 100} | set(range(2, 13)) | {24, 36}
    return (any(n == a * p or (n * p == a) for a in grands for p in petits)
            or any(n in (a + b, abs(a - b)) for a in grands for b in grands))


# ── Les noms ──
_ETABLISSEMENT = re.compile(
    r"\b(?:[Uu]niversité|[Éé]cole|[Ii]nstitut|[Ff]ondation|[Bb]ourses?|[Pp]rogramme|[Cc]oncours|[Bb]anque|[Cc]abinet|[Ee]ntreprise|[Ss]ociété|[Cc]entre|[Aa]gence|ONG|[Cc]ollège|[Ll]ycée)\s+"
    r"((?:(?:de\s+la|de\s+l['’]|des|du|de|d['’]|l['’]|la|le)\s*)?(?:[a-zéèêàâîôç]{4,}\s+(?:(?:de|du|des)\s+)?)?[A-ZÉÈÊÀ][\w'’-]+(?:\s+(?:(?:de|du|des|et)\s+)?[A-ZÉÈÊÀ][\w'’-]+)*)")
_COURANTS = frozenset("superieur superieure national nationale internationale international professionnel professionnelle etat enseignement technique publique public bac bts "
                      "licence master doctorat afrique europe ouest nord sud est france campus nexmove cv ia onu".split())

# ── Ce qu'aucun code ne fera ──
_PROMESSE = re.compile(
    r"\bje\s+(?:te\s+|vous\s+|t'|m'en\s+|l'|le\s+|la\s+)*(?:recontact\w+|rappell?er?ai\w*|rappelle\s+(?:demain|bientot|plus\s+tard|des)|occupe\b|charge\s+(?:de|du)\b|tiens\s+(?:au\s+courant|informe\w*)|"
    r"tiendrai\w*|reviens\s+(?:vers|avec|te)|reviendrai\w*|previendrai\w*|previens\s+(?:des|quand|si|le|avant|demain))\b"
    r"|\bje\s+vais\s+(?:te\s+|t'|vous\s+|l'|le\s+|la\s+|les\s+|en\s+|me\s+|lui\s+|leur\s+)*(?:chercher|verifier|contacter|appeler|envoyer|transmettre|preparer|regarder|lancer|trouver|surveiller|suivre|"
    r"relancer|renseigner|ecrire|demander)\b"
    r"|\bje\s+(?:te\s+|t'|vous\s+)?(?:l'|le\s+|la\s+|les\s+)?envoie\s+(?:\w+\s+){0,3}(?:dans\s+(?:une|un|la|quelques|\d+)|demain|ce\s+soir|bientot)\b"
    r"|\blaisse[- ]moi\s+(?:une?|quelques|le\s+temps|chercher|verifier|regarder)\b")
# « Dis-moi le poste et je m'en occupe » : c'est son prochain message qui lancera l'action, et elle se fera.
_APRES_SA_REPONSE = re.compile(r"\b(?:dis|ecris|envoie|donne|colle|reponds|tape|choisis|precise|si\s+tu|quand\s+tu)\b.*?\bje\s")
_CERTITUDE = re.compile(r"\bgaranti\w*\b|\ba\s+coup\s+sur\b|\b(?:tu\s+seras|tu\s+vas\s+etre|vous\s+serez)\s+(?:\w+ment\s+)?(?:pris|accepte|admis|selectionne|retenu|embauche|recrute)e?s?\b(?!\s+(?:au\s+serieux|en\s+charge|en\s+compte))")
_NIE = re.compile(r"\b(?:rien|pas|jamais|aucun\w*|personne|sans|ni|mefie\w*|arnaque\w*|promet\w*|si\s+on)\b")

# ── Répondre à la question ──
_INVITATION = re.compile(r"^\W*(?:dis[- ]m'?en|dis[- ]moi|precise(?:[- ]moi)?\b|(?:envoie|ecris|colle|montre|donne)[- ]moi|envoie\s+(?:ton|ta|le|la)\s+(?:cv|lien|photo|annonce|document)|raconte|explique[- ]moi|reponds|bonne\s+question|d'accord|ok|super|tres\s+bien|merci|salut|bonjour|pas\s+de\s+souci|"
                         r"avec\s+plaisir|je\s+(?:suis\s+la|peux\s+t'aider|vais\s+t'aider|comprends|t'ecoute))\b")
_INTERROGE = re.compile(r"\?|^(?:est[- ]ce|comment|combien|quand|pourquoi|quel(?:le)?s?|c'est\s+quoi|ou\s+est)\b")
_COMBIEN = re.compile(r"\bcombien\b(?!\s+de\s+fois)|\bquel\s+(?:est\s+le\s+)?(?:prix|salaire|cout|montant)\b")
_QUAND = re.compile(r"\bquand\s*\?|\b(?:c'est|est[- ]ce|(?:ferm|commenc|fini|ouvr|part|sort)\w*)\s+quand\b|\bjusqu'a\s+quand\b|\bquelle\s+(?:est\s+la\s+)?date\b|\bquand\s+(?:est|ferme|commence|finit|a\s+lieu)\b|\bdate\s+limite\s*\?")
_CHIFFRE_DIT = re.compile(r"\d|\b(?:deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|quinze|vingt|trente|quarante|cinquante|cent|mille|million|demi|moitie|tiers|quelques|gratuit\w*|rien\s+a\s+payer)\b")
_AVOUE = re.compile(r"\b(?:ca|cela|tout)\s+(?:depend|varie)|\bvari(?:e|ent|able)|\bdepend\w*\s+d|\bselon\b|\bje\s+n'(?:ai|en\s+ai)\s+pas\b|\bje\s+ne\s+(?:sais|connais|peux)\s+pas\b|\bje\s+(?:l')?ignore\b|"
                    r"\bne\s+(?:le\s+)?(?:dit|donne|precise)\s+pas\b|\b(?:pas|aucune?)\s+(?:de\s+)?(?:date|chiffre|montant)\b|\bpas\s+encore\b|\binconnue?\b")
_QUAND_DIT = re.compile(rf"\b(?:{'|'.join(_MOIS)}|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|demain|aujourd'hui|hier|semaines?|mois|jours?|annees?|rentree)\b")
_REDIRE = re.compile(r"\b(?:redi[st]\w*|repet\w*|rappell?e\w*|encore\s+une\s+fois|c'etait\s+quoi|reexpli\w*|resum\w*|recapitul\w*|reprend\w*|renvoie\w*)\b")
_CHANGE = re.compile(r"\b(?:finalement|plutot|en\s+fait|change\w*|autre|maintenant\s+je)\b")
_DEJA_SU = {
    "niveau": re.compile(r"\b(?:quel(?:le)?\s+(?:est\s+)?(?:ton|votre|ta)\s+(?:dernier\s+)?(?:niveau|diplome|classe)|tu\s+as\s+quel\s+(?:niveau|diplome)|en\s+quelle\s+classe)\b"),
    "pays": re.compile(r"\b(?:tu\s+(?:es|vis|habites|te\s+trouves)\s+(?:dans\s+quel\s+pays|ou)|dans\s+quel\s+pays\s+(?:es|vis|habites|tu\s+(?:es|vis|habites))|ou\s+(?:habites|vis|es)[- ]tu)\b"),
    "cible": re.compile(r"\bquel\s+pays\s+(?:vises|cibles|t'interesse|tu\s+vises|veux)|\btu\s+vises\s+quel\s+pays\b"),
    "metier": re.compile(r"\b(?:dans\s+)?quel\s+(?:domaine|metier|secteur)\b"),
    "age": re.compile(r"\bquel\s+age\b"),
}
_VIDES = frozenset("le la les un une des de du d l et ou a au aux en dans sur pour par avec que qui ce cette ces ton ta tes mon ma mes son sa ses tu je il elle on nous vous te me se est es sont".split())


def _mots(plie: str) -> frozenset:
    return frozenset(m for m in re.findall(r"[a-z0-9]+", plie) if m not in _VIDES)


def defauts(reponse: str, question: str, lu: str, avant: tuple = (), connu: dict | None = None, noms: frozenset = frozenset(),
            aujourdhui: date | None = None) -> list:
    """Ce qui ne va pas dans `reponse`. `lu` : tout ce que le modèle avait sous les yeux ; `avant` : nos dernières réponses."""
    r, q, sources = _plie(reponse), _plie(question).strip(), _plie(f"{lu}\n{question}")
    phrases, vus = _phrases(reponse), []
    lus = {_nombre(x) for x in re.findall(_NOMBRE, sources)} | {_nombre(m[1], m[2]) for m in _MONTANT.finditer(sources)}
    dates_lues = _dates(sources)
    if aujourdhui:
        dates_lues.append((aujourdhui.day, aujourdhui.month, aujourdhui.year, 0))
    mots_lus = _mots(sources) | _COURANTS | noms
    anciennes = [] if _REDIRE.search(q) else [_mots(_plie(p)) for a in avant for _, _, p in _phrases(a)]
    questions = []
    for i, (debut, fin, ph) in enumerate(phrases):
        p, ou = _plie(ph), (debut, fin)
        prudent = bool(_PRUDENT.search(p))
        for m in _MONTANT.finditer(p):
            n = _nombre(m[1], m[2])
            if n not in lus and not _se_calcule(n, lus) and not prudent:
                vus.append(Defaut("montant", ou, f"« {m[0].strip()} » ne vient d'aucune source. Retire ce montant, ou dis clairement que c'est un ordre de grandeur à vérifier et auprès de qui"))
        for m in _POURCENT.finditer(p):
            if m[0] not in sources and (m[1] or "") != "100" and not (m[1] and int(float(m[1].replace(",", "."))) in lus):
                vus.append(Defaut("pourcentage", ou, f"« {m[0].strip()} » est une statistique inventée. Dis la même idée sans chiffre"))
        for j, mois, an, _ in _dates(p):
            if (j or an) and not prudent and not any(mois == m2 and (not j or j == j2 or not j2) and (not an or not a2 or an == a2) for j2, m2, a2, _ in dates_lues):
                vus.append(Defaut("date", ou, "Cette date n'est écrite nulle part dans ce que tu as lu. Retire-la et dis où la personne peut la vérifier"))
        for m in _JOURS_AVANT.finditer(p):
            restants = {(date(a, mo, j) - aujourdhui).days for j, mo, a, _ in dates_lues if aujourdhui and j and a and _existe(a, mo, j)}
            if int(m[1]) not in restants and f"{m[1]} jours" not in sources:
                vus.append(Defaut("date", ou, "Le nombre de jours est faux. Reprends exactement celui des offres montrées"))
        for m in _ETABLISSEMENT.finditer(reponse[debut:fin]):
            propres = [_plie(x) for x in re.findall(r"[A-ZÉÈÊÀ][\w-]+", m[1])]
            if any(x not in mots_lus and not (x.endswith("s") and x[:-1] in mots_lus) for x in propres):
                vus.append(Defaut("nom", ou, f"« {m[0].strip()} » n'est pas dans ce que tu as lu. Ne nomme aucun établissement, programme ou bourse : dis quel type chercher"))
        if _PROMESSE.search(p) and not _APRES_SA_REPONSE.search(p):
            vus.append(Defaut("promesse", ou, "Tu annonces une action que personne ne fera après ce message. Fais-le ici, ou dis à la personne quoi écrire ou quoi faire"))
        elif (m := _CERTITUDE.search(p)) and not _NIE.search(p):
            vus.append(Defaut("promesse", ou, "Tu garantis un résultat qui ne dépend pas de toi. Dis ce qui joue en sa faveur, sans promettre"))
        if len(mots := _mots(p)) >= 6 and any(len(mots & a) >= 0.8 * len(mots | a) for a in anciennes):
            vus.append(Defaut("repete", ou, "Tu as déjà écrit cette phrase au message d'avant. Avance : dis ce qui vient après, ou explique autrement"))
        if "?" in ph and not reponse[debut:fin].lstrip().startswith(("•", "-", "–", "*•")) and not re.match(r"\s*\d+[.)]", ph):
            # « Pas de CV ? Écris /creercv. » : la suite, sur la même ligne, répond à sa place. Ce n'est pas une question qu'on lui pose.
            suite = phrases[i + 1] if i + 1 < len(phrases) and "\n" not in reponse[fin:phrases[i + 1][0] + 1] else None
            if not suite or "?" in suite[2]:
                questions.append(ou)
            for quoi, motif in _DEJA_SU.items():
                if (connu or {}).get(quoi) and motif.search(p) and not _CHANGE.search(q):
                    vus.append(Defaut("connu", ou, f"Tu lui redemandes ce qu'elle t'a déjà dit ({quoi} : {connu[quoi]}). Sers-t'en au lieu de le demander"))
    if len(questions) > 1:
        vus.extend(Defaut("questions", ou, "Une seule question à la fois") for ou in questions[1:])
    if _INTERROGE.search(q):
        affirmees = [p for _, _, p in phrases if "?" not in p and not _INVITATION.match(_plie(p))]
        if not affirmees:
            vus.append(Defaut("vide", (), "Tu n'as pas répondu à sa question. Donne d'abord ta réponse avec ce que tu sais, même partielle ; ta question vient après"))
        elif _COMBIEN.search(q) and not (_CHIFFRE_DIT.search(r) or _AVOUE.search(r)):
            vus.append(Defaut("combien", (), "Elle demande combien, et ta réponse ne le dit pas. Donne l'ordre de grandeur, ou dis que tu ne le sais pas et qui le sait"))
        elif _QUAND.search(q) and not (re.search(r"\d", r) or _QUAND_DIT.search(r) or _AVOUE.search(r)):
            vus.append(Defaut("combien", (), "Elle demande quand, et ta réponse ne le dit pas. Donne la date lue, ou dis que tu ne l'as pas et où la trouver"))
    return vus


def _existe(annee: int, mois: int, jour: int) -> bool:
    try:
        return bool(date(annee, mois, jour))
    except ValueError:
        return False


def graves(vus: list) -> list:
    return [d for d in vus if d.code in GRAVES]


def consigne(vus: list) -> str:
    """Les défauts, dits au modèle. Chacun une fois."""
    return "\n".join(f"- {d}." for d in dict.fromkeys(d.dire for d in graves(vus)))


MONTANT_DE_MEMOIRE = "\n\n_Le montant est un ordre de grandeur, à vérifier avant de t'engager._"


# Ce que le modèle remplit AVANT d'écrire, dans le même appel. Un modèle écrit dans l'ordre : ce qu'il vient de poser guide la suite. Personne d'autre
# ne lit ces lignes : elles ne sont ni envoyées, ni gardées, ni journalisées.
REFLECHIR = (
    "AVANT D'ÉCRIRE, remplis \"lu\" en quelques mots chacun (personne ne le verra) : \"demande\" = ce qu'elle veut vraiment savoir ou obtenir maintenant ; "
    "\"sait\" = les faits de SA situation, dits plus haut, qui changent ta réponse ; \"ressent\" = l'émotion, seulement si ses mots la montrent ; \"manque\" = la seule "
    "information qui changerait ta réponse, ou vide. Ensuite réponds à \"demande\" dès la première phrase, avec \"sait\". Si \"manque\" n'est pas vide, donne quand "
    "même ce que tu peux dire, puis finis par CETTE question et aucune autre.")
FORME_LU = '"lu":{"demande":"","sait":"","ressent":"","manque":""}'

REECRIRE = (
    " Voici le message que tu allais envoyer, et ce qu'une relecture y a trouvé. Réécris-le en entier : corrige chaque défaut, garde ce qui était juste, "
    "ne rallonge pas, n'ajoute ni chiffre, ni date, ni nom que tu n'as pas sous les yeux. Rends seulement le message, sans commenter la correction.")


def demander_de_reecrire(lu: str, question: str, reponse: str, vus: list) -> str:
    return (f"CE QUE TU AVAIS SOUS LES YEUX :\n{lu[-9000:]}\n\nSON MESSAGE : {question}\n\nTON MESSAGE :\n{reponse}\n\nDÉFAUTS :\n{consigne(vus)}")


def reparer(reponse: str, vus: list) -> str:
    """Le modèle a recommencé, ou n'a pas répondu : la phrase fautive sort. Chaîne vide quand il ne reste rien à lire."""
    a_oter = sorted({d.ou for d in vus if d.ou and d.code in _SORTENT | {"questions"}}, reverse=True)
    for debut, fin in a_oter:
        reponse = reponse[:debut] + reponse[fin:]
    reponse = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]{2,}", " ", reponse))).strip()
    if len(_mots(_plie(reponse))) < 4 and a_oter:
        return ""
    return reponse + (MONTANT_DE_MEMOIRE if any(d.code == "montant" for d in vus) else "")
