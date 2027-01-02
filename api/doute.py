"""« Cette annonce, c'est vrai ? » : ce qui cloche, ce qui rassure, et comment vérifier.

Module PUR (aucun réseau, aucun modèle, aucune session). `main.py` lit la photo, ouvre le lien, demande l'âge du site, et donne le texte ici.

Une seule lecture pour les trois chemins par lesquels une fausse annonce arrive : un texte collé, un lien, une photo. Avant le 01/01/2027, chacun avait
la sienne, et la photo n'en avait aucune. Sur une affiche qui réclame des frais, le bot disait « tu sembles éligible ».

Trois règles :
1. On dit ce qu'on a LU, avec les mots de l'annonce. On n'accuse personne : une petite structure honnête écrit aussi depuis Gmail.
2. Ne rien trouver n'est pas une preuve, et la réponse le dit.
3. Un signe grave ne se déclenche que sur ce qu'un employeur sérieux ne fait pas. Réglé sur 1 660 vraies annonces (tests/test_doute.py en garde les pièges).
"""
import re
import unicodedata
from datetime import date
from urllib.parse import quote, urlparse

import annonces
import dates
import employeurs
from texte import sans_ses_mots


def _plat(texte: str) -> str:
    """Minuscules sans accents, lettre pour lettre : la place d'un mot reste la même, on peut donc citer l'annonce. Le 𝗴𝗿𝗮𝘀 de WhatsApp redevient du texte."""
    return "".join((unicodedata.normalize("NFKD", c)[:1] or c).lower()[:1] or c for c in str(texte or "").replace("’", "'"))


# ── 1. Est-ce une annonce ? ──────────────────────────────────────────────────────────────────────
_EMPLOI = re.compile(r"\b(?:recrut\w+|embauch\w+|postes?|emplois?|cdd|cdi|salaires?|remuneration|hiring|vacanc\w+|jobs?|interim|contrat)\b")
_ETUDES = re.compile(r"\b(?:bourses?|scholarships?|bursar(?:y|ies)|fully\s*funded|entierement\s+financ\w*|universit\w+|admissions?|masters?|concours|formations?|certification|fellowships?|programmes?)\b")
_DEPOT = re.compile(r"\b(?:candidatures?|postul\w+|appl(?:y|ications?)|deadline|date\s+limite|cv|dossiers?|envoye[rz]|contact\w*|whats\s?app|inscri\w+|frais\s+de|profil\s+recherche|stages?|internships?)\b")
_PARLE_DE_SOI = re.compile(r"\b(?:je\s|j'|me\s+(?:demande|dit|propose)|m'(?:a|ont|envoie)\b|mon\s+(?:cv|ami|frere|employeur|patron)|ma\s+(?:soeur|patronne)|i\s+am\b|i'm\b)")


def est_une_annonce(texte: str) -> bool:
    """Une annonce transmise, et non une phrase de conversation : assez longue, avec un poste ou une bourse, et de quoi y répondre."""
    p = _plat(sans_ses_mots(texte, lambda x: _PARLE_DE_SOI.search(_plat(x))))
    if len(p) < 90 or _PARLE_DE_SOI.search(p):
        return False
    sortes = {m.group(0) for r in (_EMPLOI, _ETUDES, _DEPOT) for m in r.finditer(p)}
    return bool(_DEPOT.search(p) and (_EMPLOI.search(p) or _ETUDES.search(p))) and len(sortes) >= 3


# ── 2. La personne doute ─────────────────────────────────────────────────────────────────────────
_QUOI = r"(?:annonces?|offres?|recrutements?|affiches?|messages?|liens?|sites?|postes?|bourses?|concours|emplois?|stages?|jobs?|opportunites?)"
_CETTE = rf"(?:cet(?:te)?|ce|l'|le|la|une?|mon|ma)\s*(?:\w+\s+(?:d'|de\s+))?{_QUOI}"
_VRAI = r"(?:vraie?s?|vraiment\s+vrai\w*|serieu\w+|fiables?|legit\w*|credibles?|sures?|authentiques?|reel(?:le)?s?|arnaques?|escroquerie|fake|faux|fausses?|bidon|louches?|douteu\w+|suspecte?s?)"
_DOUTE_DIT = re.compile(rf"\b{_CETTE}\b[^.!\n]{{0,45}}\b{_VRAI}\b|\b{_VRAI}\b[^.!\n]{{0,25}}\b{_CETTE}\b"
                        rf"|\b(?:verifi\w+|checke?r?|controle\w*)\b[^.!\n]{{0,25}}\b{_CETTE}\b"
                        rf"|\b(?:est[- ]ce|c'est)\s+(?:une?\s+|de\s+|des\s+)?{_VRAI}\s+{_QUOI}\b"
                        rf"|\b(?:doute\w*|mefie\w*|pas\s+confiance|peur)\b[^.!\n]{{0,40}}\b{_CETTE}\b")
_DOUTE_NU = re.compile(rf"^\W*(?:et\s+|mais\s+|dis\s*,?\s*)?(?:est[- ]ce\s+(?:que\s+)?(?:c'est\s+)?|c'?\s?est\s+|ce\s+n'est\s+pas\s+|c'est\s+pas\s+|ca\s+(?:a\s+l'air|semble|parait)\s+)"
                       rf"(?:vraiment\s+|bien\s+|pas\s+)?(?:une?\s+|du\s+|de\s+l')?{_VRAI}\b[^.!\n]{{0,25}}$|^\W*(?:arnaque|fake|vrai\s+ou\s+faux|serieux\s+ou\s+pas)\W*$")
_ELLE_CHERCHE = re.compile(r"\b(?:je\s+(?:re)?cherche|je\s+veux|voudrais|besoin\s+d|trouve[- ]moi|propose[- ]moi|donne[- ]moi|aurais)\b")
_DE_NOUS = re.compile(r"\b(?:vos|tes|votre|ton|nexmove|ce\s+bot|le\s+bot|ce\s+service|votre\s+service)\b")


def demande(texte: str) -> str:
    """« cette » : elle parle d'une annonce. « ça » : elle ne dit pas de quoi (à ne prendre que si on vient d'en voir une). « » : elle ne doute de rien."""
    p = _plat(texte)
    if p.lstrip().startswith("/"):
        return ""
    question = p if len(p) < 220 else p[:160] + " . " + p[-160:]           # une annonce collée avec sa question, avant ou après
    if len(p) < 220 and (_DE_NOUS.search(p) or _ELLE_CHERCHE.search(p)):   # « vos offres sont fiables ? », « je cherche une offre sérieuse »
        return ""
    return "cette" if _DOUTE_DIT.search(question) else "ça" if any(_DOUTE_NU.search(x.strip()) for x in re.split(r"[\n.!]+|(?<=\?)", question)) else ""


# ── 3. Les adresses ──────────────────────────────────────────────────────────────────────────────
_LIEN = re.compile(r"https?://[^\s<>\"'()\[\]*]+|(?<![@\w.-])(?:www\.)?(?:[a-z0-9-]+\.)+(?:com|org|net|info|site|online|space|website|xyz|shop|app|io|co|link|live|bj|tg|ci|sn|ne|bf|ml|gn|ga|cm|fr|ca|be|ch)\b(?:/[^\s<>\"'()\[\]*]*)?", re.I)
_MAIL = re.compile(r"[a-z0-9._%+-]+@((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)
_MESSAGERIES = frozenset("gmail.com googlemail.com yahoo.com yahoo.fr ymail.com hotmail.com hotmail.fr outlook.com outlook.fr live.com live.fr icloud.com aol.com "
                         "protonmail.com proton.me gmx.com gmx.fr mail.com mail.ru".split())
_RACCOURCIS = frozenset("bit.ly tinyurl.com cutt.ly rb.gy is.gd t.ly shorturl.at rebrand.ly ow.ly goo.gl tiny.cc urlz.fr".split())
_GRATUITS = ("blogspot.com", "wordpress.com", "wixsite.com", "weebly.com", "sites.google.com", "netlify.app", "vercel.app", "web.app", "github.io", "webnode.com", "my.canva.site", "carrd.co")
_FORMULAIRES = ("forms.gle", "docs.google.com", "forms.office.com", "tally.so", "typeform.com", "jotform.com")
_SECONDS = frozenset("co com org net gouv gov ac edu go or ne info".split())
_OFFICIEL = re.compile(r"(?:^|\.)(?:gov|edu|mil|int|(?:gouv|gov|ac|edu)\.[a-z]{2})$")

# nom affiché | comment on l'écrit | mots qu'un faux site colle à son nom | ses vrais domaines. Tous ouverts le 01/01/2027.
_ORGANISMES = [(n, re.compile(rf"\b(?:{ecrit})\b"), tuple(j.split()), tuple(d.split())) for n, ecrit, j, d in (
    ("l'UNICEF", "unicef", "unicef", "unicef.org unicef.fr unicef.ca unicef.ch un.org"),
    ("le PNUD", "pnud|undp", "pnud undp", "undp.org un.org"),
    ("le PAM", r"pam|programme alimentaire mondial|wfp|world food programme", "pam wfp", "wfp.org un.org"),
    ("l'OMS", "oms|organisation mondiale de la sante|world health organi[sz]ation", "oms", "who.int un.org"),
    ("l'OIM", "oim|iom|organisation internationale pour les migrations", "oim iom", "iom.int un.org"),
    ("le HCR", "hcr|unhcr", "hcr unhcr", "unhcr.org un.org"),
    ("la FAO", "fao", "fao", "fao.org un.org"),
    ("l'UNESCO", "unesco", "unesco", "unesco.org un.org"),
    ("l'ONU", "onu|nations unies|united nations", "onu nationsunies unitednations", "un.org"),
    ("la Banque mondiale", "banque mondiale|world bank", "banquemondiale worldbank", "worldbank.org banquemondiale.org"),
    ("la BAD", "banque africaine de developpement|african development bank", "afdb", "afdb.org"),
    ("la GIZ", "giz", "giz", "giz.de"),
    ("Campus France", r"campus\s?france", "campusfrance", "campusfrance.org"),
    ("Plan International", "plan international", "planinternational", "plan-international.org"),
)]
_RECRUTE = r"(?:recrute\w*|recherche\b|embauche\w*|hiring|lance\s+un\s+(?:recrutement|appel)|offres?\s+d'emploi|vacanc\w+)"
_APPUI = re.compile(r"\b(?:financ\w+|funded|appui|soutien|partenar\w*|partner\w*|collabor\w*|bailleur\w*|projet|fonds|experience)\b")


def _hote(url: str) -> str:
    url = url if "://" in url else "https://" + url
    try:
        h = (urlparse(url.rstrip(".,;:!?…»")).hostname or "").lower()
    except ValueError:
        return ""
    return h.removeprefix("www.")


def _est_de(hote: str, domaines) -> bool:
    return any(hote == d or hote.endswith("." + d) for d in domaines)


def _domaine(hote: str) -> str:
    """Le nom déposé : « jobs.exemple.co.ke » → « exemple.co.ke »."""
    b = hote.split(".")
    return ".".join(b[-3:] if len(b) > 2 and len(b[-1]) == 2 and b[-2] in _SECONDS else b[-2:])


def _se_dit(p: str) -> tuple | None:
    """L'organisme qui recrute, d'après l'annonce. « Projet financé par l'UNICEF » ne fait pas de l'UNICEF l'employeur."""
    for nom, motif, colles, domaines in _ORGANISMES:
        for m in motif.finditer(p):
            avant, apres = re.split(r"[.!?\n;]", p[max(0, m.start() - 60):m.start()])[-1], re.split(r"[.!?\n;]", p[m.end():m.end() + 45])[0]
            if not _APPUI.search(avant) and (re.search(_RECRUTE, apres) or re.search(_RECRUTE, avant)):
                return nom, colles, domaines
    return None


def _imite(hote: str) -> tuple | None:
    """« unicef-recrutement.com », « undp.org.emploi.site » : le nom de l'organisme, dans un site qui n'est pas le sien."""
    nu = _domaine(hote)
    for nom, _, colles, domaines in _ORGANISMES:
        if _est_de(hote, domaines):
            return None
        vrai_devant = any(f"{d}." in hote for d in domaines)
        colle = any(re.search(rf"(?:^|[-.]){c}(?:[-]|(?=recru|job|career|emploi|hiring|vacanc|visa|bourse|scholar))", nu) for c in colles)
        if vrai_devant or colle:
            return nom, domaines[0]
    return None


# ── 4. Ce qui cloche ─────────────────────────────────────────────────────────────────────────────
_SOMME = r"(?:\d[\d\s.,]{0,18}\s?(?:f\s*cfa|cfa|fcfa|francs?|xof|f\b|euros?|€|\$|usd|dollars?|mille\b|millions?\b))"
_FRAIS = re.compile(rf"\b(?:frais|droits?|fees?)\s*:?\s*(?:de\s+|d')?(?:la\s+|l')?(?:dossiers?|traitement|candidature|participation|inscription|enregistrement|formation|badge|uniforme|tenue|visite|contrat|visa|assurance|test|adhesion|stage)\b"
                    rf"|\b(?:application|processing|registration|admin(?:istration)?|training|medical)\s+fees?\b"
                    rf"|\b(?:frais|fees?|caution)\b[^.!?\n]{{0,25}}{_SOMME}|\bcaution\s+(?:remboursable|de\s+garantie)\b|\bdes\s+frais\s+(?:sont|seront)\s+(?:exiges?|demandes?)|\bfrais\s+sont\s+exiges?\b"
                    rf"|\b(?:payer|verser|regler|envoyer|deposer|transferer|apporter)\b(?:(?!salaire|remuner|prime)[^.!?\n]){{0,40}}{_SOMME}"
                    rf"|\b(?:paiement|depot|versement|transfert)\s+(?:de|d'un\s+montant\s+de|prealable)\b(?:(?!salaire|remuner|prime)[^.!?\n]){{0,25}}{_SOMME}"
                    rf"|\b(?:achat|acheter|achete[rz]?)\b[^.!?\n]{{0,15}}\b(?:kit|pack|uniforme|badge)\b")
_PAIE_POUR_TOI = re.compile(r"\b(?:couvr\w+|prend\w*\s+en\s+charge|prise\s+en\s+charge|covers?|assistance|funding|benefits?|avantages?)\b")
_GUICHET = re.compile(r"\b(?:concours|tresor\s+public|quittance|campus\s?france|tls\s*contact|vfs|capago|timbre\s+fiscal|recu\s+officiel|scolarite)\b")
_FINANCE = re.compile(r"\b(?:fully\s*funded|entierement\s+(?:financ\w*|pris\w*\s+en\s+charge)|100\s*%\s*financ\w*|tous\s+frais\s+payes)\b")
_TRANSFERT = re.compile(r"\b(?:mobile\s*money|momo(?:\s?pay)?|western\s*union|money\s?gram|orange\s*money|moov\s*money|mtn\s*money|flooz|t-?money|compte\s+personnel)\b")
_PAYER = re.compile(r"\b(?:pa(?:yer|iements?|yable\w*|ye[rz]?)|vers(?:er|ez|ements?)|envoye[rz]|regl(?:er|ement|ez)|depos(?:er|ez)|frais|transfert)\b")
_SECRETS = re.compile(r"\b(?:envoy\w+|fourni\w+|communiqu\w+|transmett\w+|donne[rz]?|joindre|joigne[zr]|send|provide|indique[rz]?)\b[^.!?\n]{0,60}"
                      r"\b(?:mots?\s+de\s+passe|code\s+(?:pin|otp|secret|recu|momo)|numero\s+de\s+(?:ta\s+|votre\s+|la\s+)?carte\s+(?:bancaire|visa|bleue)|cvv|coordonnees\s+bancaires|releve\s+bancaire|rib|bank\s+(?:details|account)|credit\s+card)\b")
_GARANTI = re.compile(r"\b(?:emplois?|travail|visas?|contrats?|embauche|recrutement)\s+(?:est\s+|sont\s+)?(?:garanti\w*|assure\w*|100\s*%)"
                      r"|\b(?:visa|job)\s+guaranteed\b|\bguaranteed\s+(?:visa|job)\b")
_PROMIS = re.compile(r"\b(?:admission\s+directe|places?\s+garantie?s?|admission\s+(?:garantie|assuree)|acceptation\s+(?:garantie|assuree)|sans\s+(?:entretien|selection|aucune\s+selection)|100\s*%\s*(?:accepte\w*|admission|garanti\w*))\b")
_TACHES = re.compile(r"\b(?:like[rz]?|aime[rz]|suivre|suivez|abonne[rz]?|note[rz]|regarde[rz])\b[^.!?\n]{0,40}\b(?:videos?|youtube|tiktok|instagram|hotels?|pages?)\b[^.!?\n]{0,80}\b(?:gagne\w*|paye\w*|remuner\w*|"
                     + _SOMME + r")|\btaches?\s+(?:simples?\s+|faciles?\s+)?(?:remuneree?s?|payee?s?)\b|\bgagne[rz]?\b[^.!?\n]{0,60}\b(?:en\s+(?:aimant|likant|regardant|notant))\b")
_MISE = re.compile(r"\b(?:parrain\w*|filleuls?)\b[^.!?\n]{0,60}\b(?:gagne\w*|commission|bonus)\b|\binvesti\w*\b[^.!?\n]{0,50}\b(?:gagne\w*|recevoir|rendement|benefice|par\s+(?:jour|semaine))\b|\b(?:gain|revenu)s?\s+passifs?\b")
_GAIN = re.compile(rf"\bgagne[rz]?\b[^.!?\n]{{0,40}}{_SOMME}|\b(?:aucune?|sans)\s+(?:experience|diplome|qualification|condition)\b[^.!?\n]{{0,70}}\b(?:[2-9]\d{{2}}|[1-9]\d{{3,}})[\s.]?(?:000|mille)")
_PRESSE = re.compile(r"\b(?:places?\s+(?:tres\s+)?limitees?|derniers?\s+jours?|depeche[rz]|hurry|limited\s+(?:seats|slots)|inscription\s+urgente|premiers?\s+arrives?|dans\s+les\s+(?:24|48)\s*h\w*|avant\s+la\s+fin\s+de\s+la\s+semaine)\b")
_ANONYME = re.compile(r"\b(?:une?|notre)\s+(?:tres\s+)?(?:grande\s+|importante\s+|jeune\s+)?(?:entreprise|societe|structure|multinationale|ong|cabinet|firme)\s+(?:de\s+la\s+place|internationale|etrangere|evoluant|specialisee|en\s+pleine|recrute|recherche)\b"
                      r"|^\W*(?:urgent\W+)?(?:une?\s+)?(?:grande\s+)?(?:entreprise|societe|structure)\s+(?:de\s+la\s+place\s+)?(?:recrute|recherche)\b", re.M)
_WHATSAPP = re.compile(r"\bwhats\s?app\b|wa\.me/")
_NUMERO = re.compile(r"(?<![\d/])\+?\d[\d\s.-]{6,}\d")


def _cite(texte: str, m) -> str:
    """Les mots de l'annonce : la phrase où on l'a lu, coupée entre deux mots si elle est longue."""
    a = max([texte.rfind("\n", 0, m.start()) + 1, *(x.end() for x in re.finditer(r"[.!?]\s", texte[:m.start() + 1]))])
    b = min([len(texte), *(m.end() + x.start() for x in [re.search(r"\n|[.!?](?:\s|$)", texte[m.end():])] if x)])
    if b - a > 90:
        if m.start() - a > 20:
            a = texte.find(" ", m.start() - 20, m.start()) + 1 or m.start()
        if b > a + 85:
            b = max(texte.rfind(" ", a, a + 85), next((i for i in range(m.end(), b) if texte[i].isspace()), b))
    return "« " + re.sub(r"[*_`\[\]]+|\s+", " ", texte[a:b]).strip(" .,;:-–—•\n") + " »"


def _de(nom: str) -> str:
    return "du " + nom[3:] if nom.startswith("le ") else "de " + nom


def _ou_elle_le_dit(motif, p: str):
    """Le premier endroit où l'annonce le dit pour de vrai. « L'embauche n'est pas garantie » ne garantit rien."""
    return next((m for m in motif.finditer(p) if not annonces.est_nie(p, m)), None)


def lire(texte: str, jour: date, lien: str = "") -> dict:
    """{graves, a_voir, bons, organisme, etudes, site} : des phrases prêtes à dire, et ce qu'il reste à vérifier dehors.

    `lien` : l'adresse de la page, quand le texte en vient. Elle compte comme un lien de l'annonce."""
    texte = str(texte or "")[:8000]
    p = _plat(texte)
    hotes = list(dict.fromkeys(h for u in ([lien] if lien else []) + _LIEN.findall(texte) if "." in (h := _hote(u))))
    boites = list(dict.fromkeys(m.group(1).lower() for m in _MAIL.finditer(texte)))
    hotes = [h for h in hotes if h not in boites]
    graves, a_voir, bons = [], [], []
    emploi = bool(re.search(r"\b(?:recrut\w+|embauch\w+|emplois?|cdd|cdi|salaires?|hiring|vacanc\w+|jobs?|interim|postes?)\b", p)) and not re.search(r"\b(?:bourses?|scholarships?|bursar(?:y|ies)|concours)\b", p)

    # « La bourse couvre : » puis une liste, dont « frais d'inscription » : trois lignes plus haut, c'est l'organisateur qui paie.
    frais = next((m for m in _FRAIS.finditer(p) if not annonces.dit_le_contraire(p, m) and (emploi or not _PAIE_POUR_TOI.search(p[max(0, m.start() - 250):m.start()]))), None)
    t = next((m for m in _TRANSFERT.finditer(p) if _PAYER.search(p[max(0, m.start() - 90):m.end() + 40]) and not annonces.est_nie(p, m)), None)
    ensemble = bool(frais and t and _cite(texte, frais) == _cite(texte, t))
    par = " par Mobile Money, transfert ou compte personnel" if ensemble else ""
    if frais and emploi:
        graves.append(f"Elle demande de l'argent{par} : {_cite(texte, frais)}. Un employeur ne fait pas payer ses candidats.")
    elif frais and _FINANCE.search(p):
        graves.append(f"Elle se dit *entièrement financée*, et elle demande des frais{par} : {_cite(texte, frais)}. L'un contredit l'autre.")
    elif frais and not ensemble:
        a_voir.append(f"Elle demande des frais : {_cite(texte, frais)}. " + ("Pour un concours ou une inscription, ça existe : ils se paient au guichet officiel, contre un reçu à ton nom."
                      if _GUICHET.search(p) else "Demande à quoi ils correspondent, à qui tu paies, et contre quel reçu."))
    if t and (not ensemble or not graves) and (frais or not emploi and _ETUDES.search(p)):
        graves.append(f"Elle veut être payée par Mobile Money, transfert ou compte personnel : {_cite(texte, t)}. Un organisme officiel te fait payer sur sa plateforme ou à son guichet.")
    if s := _ou_elle_le_dit(_SECRETS, p):
        graves.append(f"Elle demande un code ou tes coordonnées bancaires : {_cite(texte, s)}. Personne n'en a besoin pour lire une candidature.")
    if g := _ou_elle_le_dit(_GARANTI, p):
        graves.append(f"Elle garantit le résultat : {_cite(texte, g)}. Personne ne peut garantir un emploi ni un visa.")
    elif g := _ou_elle_le_dit(_PROMIS, p):
        a_voir.append(f"Elle promet un résultat : {_cite(texte, g)}. Personne ne peut garantir une admission.")
    if t := _ou_elle_le_dit(_TACHES, p):
        graves.append(f"Elle paie des petites tâches en ligne : {_cite(texte, t)}. Au Bénin, le CNIN a déjà alerté sur de faux emplois de ce genre.")
    if m := _ou_elle_le_dit(_MISE, p):
        graves.append(f"Elle te fait investir ou recruter d'autres personnes : {_cite(texte, m)}. Ce n'est pas un emploi.")
    elif not graves and (m := _ou_elle_le_dit(_GAIN, p)):
        a_voir.append(f"Elle promet beaucoup sans rien demander : {_cite(texte, m)}.")

    organisme, libres = _se_dit(p), [b for b in boites if b in _MESSAGERIES]
    chez_lui = [h for h in hotes + boites if organisme and _est_de(h, organisme[2])]
    if faux := next(((h, i) for h in hotes + boites if (i := _imite(h))), None):
        graves.append(f"L'adresse *{faux[0]}* porte le nom {_de(faux[1][0])}, mais la vraie finit par *{faux[1][1]}*.")
    elif organisme and libres and not chez_lui:
        graves.append(f"Elle se dit {_de(organisme[0])}, mais la réponse va sur une adresse *{libres[0]}*. Les vraies finissent par *{organisme[2][0]}*.")
    elif organisme and not chez_lui:
        a_voir.append(f"Elle se dit {_de(organisme[0])}, sans adresse ni lien en *{organisme[2][0]}*.")
    elif libres and not [b for b in boites if b not in _MESSAGERIES]:
        a_voir.append(f"Le contact est une adresse *{libres[0]}*. Beaucoup de petites structures honnêtes en ont une, les faux recruteurs aussi.")
    if chez_lui:
        bons.append(f"L'adresse est bien celle {_de(organisme[0])} : *{chez_lui[0]}*.")
    elif vu := next((h for h in hotes + boites if _OFFICIEL.search(h)), None):
        bons.append(f"*{vu}* est l'adresse d'un organisme public ou d'une université.")

    if h := next((h for h in hotes if h in _RACCOURCIS), None):
        a_voir.append(f"Le lien *{h}* cache la vraie adresse.")
    if h := next((h for h in hotes if _est_de(h, _GRATUITS)), None):
        a_voir.append(f"Le lien mène à une page gratuite (*{h}*), que n'importe qui peut ouvrir.")
    if h := next((h for h in hotes if _est_de(h, _FORMULAIRES)), None):
        a_voir.append("La candidature passe par un formulaire en ligne, que n'importe qui peut créer. N'y mets ni pièce d'identité ni numéro de compte.")
    if _WHATSAPP.search(p) and _NUMERO.search(p) and not boites and not [h for h in hotes if not _est_de(h, ("wa.me", "whatsapp.com"))]:
        a_voir.append("Le seul contact est un numéro WhatsApp.")
    if emploi and not organisme and (m := _ANONYME.search(p)):
        a_voir.append(f"Elle ne dit pas qui recrute : {_cite(texte, m)}.")
    if m := _PRESSE.search(p):
        a_voir.append(f"Elle te presse : {_cite(texte, m)}. Prends le temps de vérifier.")
    if (fin := dates._echeance_du_corps("", texte)) and fin < jour.isoformat():
        a_voir.append(f"Sa date limite est passée : le {dates._date_fr_courte(fin)}.")

    a_soi = [h for h in hotes if not (h in _RACCOURCIS or _est_de(h, _GRATUITS + _FORMULAIRES) or employeurs.est_social("https://" + h) or _OFFICIEL.search(h))]
    return {"graves": graves, "a_voir": a_voir, "bons": bons, "organisme": organisme, "etudes": not emploi and bool(_ETUDES.search(p)),
            "site": _domaine(a_soi[0]) if a_soi and not chez_lui else ""}


def transmis(texte: str) -> bool:
    """Un texte qu'on nous montre, et non une phrase qu'on nous dit : assez long, sans « je » et sans question."""
    p = _plat(texte)
    return len(p) >= 60 and not _PARLE_DE_SOI.search(p) and not p.rstrip().endswith("?")


def previent(texte: str, lu: dict) -> bool:
    """Faut-il le dire sans qu'on l'ait demandé ? Seulement pour un signe grave, dans un texte transmis et non raconté."""
    return bool(lu["graves"]) and len(texte) >= 80 and transmis(texte)


# ── 5. L'âge du site ─────────────────────────────────────────────────────────────────────────────
JEUNE = 180                # jours
ANCIEN = 3 * 365


def registre(site: str) -> str:
    """L'adresse publique qui dit quand un nom de domaine a été déposé (RDAP). Seul le nom du site y part."""
    return "https://rdap.org/domain/" + quote(site, safe=".-") if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", site or "") else ""


def depose_le(reponse) -> str:
    """La date de dépôt dans la réponse du registre, "" si elle n'y est pas."""
    faits = reponse.get("events") if isinstance(reponse, dict) else None
    dits = [str(f.get("eventDate") or "")[:10] for f in faits or [] if isinstance(f, dict) and f.get("eventAction") == "registration"]
    return min((d for d in dits if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)), default="")


# ── 6. La réponse ────────────────────────────────────────────────────────────────────────────────
DEMANDER = ("🔎 *Envoie-moi l'annonce*, je te dis ce qui cloche et comment vérifier.\n\n"
            "Son texte collé ici, son lien, ou une photo bien cadrée : les trois marchent.")
_REGLE = "🔒 Un employeur ne te demande jamais d'argent pour t'embaucher."
_REGLE_ETUDES = "🔒 Les seuls frais réels se paient au guichet officiel, avec un reçu à ton nom."


def _liste(titre: str, phrases: list) -> str:
    return f"*{titre}*\n" + "\n".join(f"• {x}" for x in phrases)


def encart(lu: dict) -> str:
    """À poser sous l'analyse d'une annonce quand personne n'a demandé si elle était vraie. Un seul détail ne mérite pas d'alerte : trop d'alertes, et plus
    personne ne les lit."""
    if lu["graves"]:
        return "\n\n🛑 *N'envoie rien et ne paie rien pour l'instant.*\n" + "\n".join(f"• {x}" for x in lu["graves"][:3])
    return "\n\n" + _liste("🔎 À regarder de près", lu["a_voir"][:3]) if len(lu["a_voir"]) > 1 else ""


def reponse(lu: dict, jour: date, depose: str = "", chez_nous: dict | None = None, lisible: bool = True) -> str:
    """Ce qu'on dit à la personne. `depose` : date de dépôt du site. `chez_nous` : une offre au même titre, déjà sur notre page ({site, url}).
    `lisible` : faux quand la page du lien n'a pas voulu s'ouvrir. On ne dit alors rien de ce qu'on n'a pas lu."""
    graves, a_voir, bons = list(lu["graves"]), list(lu["a_voir"]), list(lu["bons"])
    if depose and lu["site"]:
        age = (jour - date.fromisoformat(depose)).days
        if age < JEUNE:
            a_voir.append(f"Le site *{lu['site']}* est récent : son nom a été déposé le {dates._date_fr_courte(depose)}.")
        elif age > ANCIEN:
            bons.append(f"Le nom *{lu['site']}* est déposé depuis {depose[:4]}.")
    if graves:
        blocs = ["🛑 *N'envoie rien et ne paie rien pour l'instant.*"]
    elif not lisible:
        blocs = ["😕 *Je n'arrive pas à lire cette page.* Colle-moi le texte de l'annonce, ou envoie une capture : je te dirai ce qui cloche."]
    elif a_voir:
        blocs = ["🔎 *Avant de répondre, vérifie.* Ce que j'ai vu ne veut pas dire que l'annonce est fausse."]
    else:
        blocs = ["👀 *Je ne vois rien d'anormal dans cette annonce.* Ce n'est pas une preuve : une fausse annonce peut être bien écrite."]
    if graves or a_voir:
        blocs.append(_liste("Ce qui cloche" if graves else "À regarder de près", (graves + a_voir)[:5]))
    if bons and not graves:
        blocs.append(_liste("Ce qui rassure", bons[:3]))
    comment = [f"Je trouve une offre au même titre sur *{chez_nous['site']}* : {chez_nous['url']} Compare les contacts." if chez_nous else
               f"Cherche l'annonce sur *{lu['organisme'][2][0]}*, sans passer par le lien reçu." if lu["organisme"] else
               f"Le lien mène à *{lu['site']}* : est-ce bien le site de la structure qui recrute ?" if lu["site"] else
               "Cherche la structure sur Internet : son site, son adresse, d'autres gens qui y travaillent.",
               "Appelle la structure à un numéro trouvé *ailleurs* que dans l'annonce.",
               "N'envoie ta pièce d'identité qu'après avoir parlé à quelqu'un."]
    blocs.append("*Pour en avoir le cœur net*\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(comment, 1)))
    blocs.append((_REGLE_ETUDES if lu["etudes"] else _REGLE) + ("\n\nTu as déjà payé ou donné un code ? Dis-le-moi, je te dis quoi faire tout de suite." if graves else ""))
    return "\n\n".join(blocs)
