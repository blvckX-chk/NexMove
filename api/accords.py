"""Demander à quelqu'un s'il accepte les actualités de NexMove, et comprendre ce qu'il dit de ses données (v4.98).

Module PUR (aucun réseau, aucun modèle d'IA, aucune base) : `main.py` pose la question et `db.Accords` garde la réponse.

POURQUOI. Le Code du numérique béninois (loi 2017-20) interdit la prospection par message sans accord préalable : « libre, spécifique et
informée », et « l'absence de réponse ne peut pas être considérée comme un consentement » (art. 332). WhatsApp exige aussi un accord.
Jusqu'à la v4.97, `/diffuser` écrivait à tous ceux qui n'avaient pas dit /stop : c'est l'inverse.

LES RÈGLES, et elles se tiennent toutes ici :
- la question tient en un message, avec le lien vers la page qui dit tout. Accepter et refuser demandent le même geste ;
- seul un « oui » clair vaut accord. « Ok », « merci » ou un silence n'en sont pas un ;
- jamais aux élèves ni à qui dit avoir moins de 18 ans : la page du site le leur promet (§9) ;
- refuser ne retire rien au service ;
- qui n'a pas répondu est redemandé, avec d'autres mots et de moins en moins souvent. Qui a dit non ne l'est pas avant six mois : un accord
  obtenu à l'usure n'est pas « libre », et six mois est la durée que la CNIL conseille pour garder un refus de cookies (relu le 27/12/2026).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

# Change quand le SENS de la question change (ce qu'on envoie, à qui) : la preuve dit à quel texte la personne a répondu.
TEXTE = "2026-12-27"
PAGE = "https://nexmove.blvckunlimited.space/confidentialite"
DETAILS = PAGE + "#actualites"
BOUTONS = [("✅ J'accepte", "info:oui"), ("❌ Je refuse", "info:non")]

QUESTION = (
    "📬 *Acceptes-tu de recevoir les actualités de NexMove ?*\n\n"
    "Ce sont nos nouveautés, nos ateliers, nos promotions et des offres de recruteurs.\n\n"
    "Si tu refuses, rien ne change : tu gardes le même service et tes recherches. Tu peux changer d'avis quand tu veux avec /confidentialite.\n\n"
    "C'est réservé aux 18 ans et plus. Tous les détails sont ici :\n" + DETAILS)
_SANS_PERTE = "Si tu refuses, rien ne change pour tes recherches. C'est réservé aux 18 ans et plus, et tu peux changer d'avis avec /confidentialite.\n\nTous les détails :\n" + DETAILS
# Le même accord, demandé avec d'autres mots. Chaque forme dit seule ce qu'on enverra, que refuser ne coûte rien, et où lire le reste :
# la personne n'a peut-être pas lu les précédentes, et la preuve porte sur celle qu'elle a eue sous les yeux.
FORMES = (
    QUESTION,
    "🎓 *Quand NexMove prépare un atelier ou une promotion, veux-tu que je te prévienne ?*\n\n"
    "Je t'enverrais aussi nos nouveautés et des offres de recruteurs, ici même.\n\n" + _SANS_PERTE,
    "🙋 *Une question est restée sans réponse : veux-tu nos actualités ?*\n\n"
    "Nouveautés, ateliers, promotions, offres de recruteurs. Sans ton accord, je ne t'envoie rien de tout ça.\n\n" + _SANS_PERTE,
    "📣 *Quand un recruteur nous confie une offre, veux-tu la recevoir, avec les nouvelles de NexMove ?*\n\n"
    "Les nouvelles, ce sont nos nouveautés, nos ateliers et nos promotions.\n\n" + _SANS_PERTE,
    "👋 *Oui ou non aux actualités de NexMove ?*\n\n"
    "Nouveautés, ateliers, promotions et offres de recruteurs. Les deux réponses me vont, et un non arrête cette question pour six mois.\n\n" + _SANS_PERTE,
)
APRES_REFUS = (
    "🔁 *Il y a plus de six mois, tu as refusé nos actualités. Est-ce toujours non ?*\n\n"
    "Ce sont nos nouveautés, nos ateliers, nos promotions et des offres de recruteurs.\n\n" + _SANS_PERTE)
# Ce que le conseiller relit dans le fil, à la place du message entier.
FIL = "📬 (J'ai demandé à la personne si elle accepte de recevoir nos actualités.)"

OUI = ("✅ *C'est noté, merci.* Tu recevras les actualités de NexMove. Tu peux arrêter à tout moment avec /confidentialite.")
NON = ("👍 *C'est noté, pas d'actualités.* Rien d'autre ne change pour toi, et je ne te le redemanderai pas avant six mois.")
MINEUR = ("Les actualités de NexMove sont réservées aux 18 ans et plus, je ne t'en enverrai donc pas. Pour tout le reste, je suis là.")


def _plie(t: str) -> str:
    t = unicodedata.normalize("NFD", (t or "").lower().replace("’", "'"))
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


# ── Quand la poser ───────────────────────────────────────────────────────────────────────────

_ATTENTES = (1, 2, 4, 7)          # jours : le lendemain de l'accueil, puis J+3, J+7 et J+14
_ENSUITE = 30
_REFUS = 183


def prochaine(debut: datetime, demandee: datetime | None, fois: int, dernier: dict | None) -> datetime | None:
    """À partir de quand poser la question, ou None si elle a dit oui. `debut` : la fin de son accueil. `dernier` : voir `db.Accords.dernier`."""
    if dernier and dernier["choix"] == "oui":
        return None
    if dernier:
        return max(datetime.fromisoformat(dernier["le"]), demandee or debut) + timedelta(days=_REFUS)
    return (demandee if fois and demandee else debut) + timedelta(days=_ATTENTES[fois] if fois < len(_ATTENTES) else _ENSUITE)


def forme(fois: int, dernier: dict | None) -> str:
    return APRES_REFUS if dernier else FORMES[fois % len(FORMES)]


def seule_a_seule(fois: int, demandee: str, active: str) -> bool:
    """Peut-on encore écrire les premiers ? Après quatre questions sans un mot de sa part, on attend qu'elle revienne."""
    return fois < len(_ATTENTES) or str(active or "") > str(demandee or "")


def avant_fermeture(recu: datetime, now: datetime, ouverte: timedelta) -> bool:
    """WhatsApp et Messenger ferment vingt-quatre heures après son dernier message (`ouverte` : ce qu'on s'en accorde). Est-ce le dernier
    passage qui peut encore lui écrire ?

    La tâche passe toutes les trois heures le jour, et pas la nuit (`scripts/nex-cron.sh`). Dix-sept heures UTC : le dernier passage du
    soir, que l'horloge du serveur soit à l'heure de Cotonou ou d'Allemagne."""
    return now - recu < ouverte <= now - recu + timedelta(hours=12 if now.hour >= 17 else 3, minutes=15)


# ── Répondre à la question ───────────────────────────────────────────────────────────────

# On lit les mots un à un : la phrase ne contient que des mots connus d'ici, dont un qui dit oui ou non. « Oui si c'est gratuit » en contient
# deux de trop, et n'est donc pas un accord. Une liste de phrases entières en manquait 15 sur 22 (essai du 27/12/2026).
_DIT_NON = set("non nn nan no nope refuse refuser refusee decline jamais aucun aucune pas ni sans rien not never dont plus".split())
_DIT_OUI = set("oui ouais yes yeah yep accepte accepter acceptee agree accept daccord volontiers partant partante".split())
_AUTOUR = set("je j moi me m tu te t vous nous on y en ne n c ca ce cela est suis etait il que qu de d du des la le les l a au ok okay bien bon tout toute fait vraiment plait plaisir "
              "avec grand grande merci beaucoup svp stp sil si sur surtout pour veux veut voudrais souhaite souhaiterais aimerais interesse interessee interessent interested besoin "
              "maintenant instant ira va peux peut pouvez pourquoi allez vas desole desolee facon please thanks thank you i im recevoir vos tes actualites actus nouveautes "
              "nexmove tres absolument bonjour bonsoir madame monsieur mr mme frere chef dis interet vie envie s mais prefere preferes ai".split())
_SANS_NEGATION = re.compile(r"\bpas\s+(?:de\s+)?(?:probleme|souci|soucis)s?\b|\bpourquoi\s+pas\b|\bje\s+veux\s+bien\b|\bsans\s+(?:probleme|souci|hesiter|hesitation)s?\b")


def reponse(texte: str) -> str:
    """« oui », « non » ou "" quand la phrase ne dit rien d'autre. « Ok » seul est un acquiescement de politesse, pas un accord."""
    p = _plie(texte)
    if len(p) > 80 or re.search(r"\?|\bsi\b(?!\s+(?:oui|bien|vous\s+voulez|tu\s+veux))", p.replace("bien sur", "")):
        return ""
    p, oui = re.sub(r"\bou+i+\b", "oui", p.replace("d'accord", "daccord")), False
    if _SANS_NEGATION.search(p):
        p, oui = _SANS_NEGATION.sub(" ", p), bool(re.search(r"je veux bien|sans (?:probleme|souci|hesit)", p))
    mots = re.findall(r"[a-z]+", p.replace("bien sur", "oui" if not re.search(r"\bnon\b", p) else ""))
    if any(m not in _DIT_NON | _DIT_OUI | _AUTOUR for m in mots):
        return ""
    if any(m in _DIT_NON for m in mots):
        # « Je n'accepte pas » refuse. « Oui, pas maintenant » ne tranche rien.
        return "" if "oui" in mots or "ouais" in mots else "non"
    return "oui" if oui or any(m in _DIT_OUI for m in mots) or re.search(r"\bavec\s+(?:grand\s+)?plaisir\b|\bca\s+m'interesse\b", p) else ""


def tranche(texte: str) -> bool:
    """« J'accepte », « je refuse » : des mots qui ne répondent à aucune autre de nos questions."""
    return bool(re.search(r"\bj'accepte\b|\bje\s+refuse\b", _plie(texte)))


# ── Ce qu'elle dit de ses données, sans qu'on ait rien demandé ─────────────────────────────

_MIENNES = r"(?:mes|nos|toutes\s+(?:mes|les)|les|vos)\s+(?:donnees|infos?|informations?)(?:\s+(?:perso\w*|privees?))?"
_A_MOI = r"(?:(?:mes|nos)\s+(?:donnees|infos?|informations?|messages?|documents?|fichiers?|coordonnees|conversations?|echanges)|(?:mon|notre)\s+(?:cv|numero|dossier|identite|profil|nom|contact|passeport)|vie\s+privee)"
_ACTUS = r"(?:pubs?|publicites?|promos?|promotions|spams?|actualites|actus|newsletters?|nouveautes|messages?\s+(?:publicitaires?|promotionnels?|marketing))"
# « Ma promotion », « une pub » : un métier, une carrière, une offre. Il faut que ce soient les nôtres.
_NOTRES = rf"(?:(?:vos|votre|tes|ta|ton|les|ces|cette|de|d'|des|plus\s+de)\s+)*{_ACTUS}(?:\s+(?:de\s+)?nexmove)?"
_PAS_NOUS = re.compile(r"\b(?:cv|lettre|emplois?|stages?|bourses?|offres?|postes?|metiers?|formations?|agence|secteur|domaine|entreprises?|ecole|marketing\s+digital|linkedin|"
                       r"facebook|orange|mtn|moov|patron|travail|visas?)\b")
_COPIE = re.compile(r"\b(?:copie|export\w*|telecharg\w*|recuper\w*|download\w*|extraire|archive|sauvegard\w*)\b[^.?!]{0,30}\b" + _MIENNES + r"\b|"
                    r"\b(?:telecharg\w*|export\w*|copie\s+de)\s+(?:tout\s+)?(?:mon\s+(?:dossier|compte|historique))\b|"
                    r"\b(?:envo[iy]\w*|donn\w*|transme\w*|fourni\w*|recevoir|avoir)\b[^.?!]{0,20}\b(?:toutes\s+)?mes\s+donnees\b|"
                    r"\b(?:envo[iy]\w*|donn\w*|transme\w*)\b[^.?!]{0,12}\btoutes?\s+les\s+(?:donnees|infos?|informations?)\b[^.?!]{0,30}\b(?:sur|de)\s+moi\b|"
                    r"\b(?:copy\s+of|download|export)\s+(?:all\s+)?my\s+data\b")
_SORT = (r"(?:vend\w*|revend\w*|partag\w*|transme\w*|transmis\w*|proteg\w*|securi\w*|conserv\w*|gard\w*|stock\w*|utilis\w*|confian\w*|confiden\w*|priv[eé]\w*|"
         r"acces|accede\w*|c'est\s+sur|divulg\w*|fuit\w*|vont|part(?:ent|ages?)?|devien\w+|fai(?:tes|s)|vol\w*|pirat\w*|voir|voient|li(?:re|sent|t)|lue?s?|donne[sz]|envoye[sz]\s+a)")
# Ce que nous faisons de ce qui est à elle, demandé en question ou à nous. « Partage mon CV », « protège mes documents » n'en sont pas.
_QUESTION = re.compile(r"\?|\b(?:vous|est[ -]ce|qui|que|quoi|comment|combien|ou|tu|sont|est)\b")
_PAGE = re.compile(r"\b(?:politique|regles?|charte|page)\s+(?:de|sur\s+la|des?)\s+(?:la\s+)?(?:confidentialite|vie\s+privee|donnees)\b|\bprivacy\b|\brgpd\b|\bapdp\b|\bconfidentialite\b|\bvie\s+privee\b")
_SORT_DE = re.compile(rf"\b{_SORT}\b[^.?!]{{0,30}}\b{_A_MOI}\b|\b{_A_MOI}\b[^.?!]{{0,30}}\b{_SORT}\b")
_ACTUS_NON = re.compile(rf"\b(?:arrete[sz]?|cesse[sz]?|stop\w*|supprime[sz]?|aucune?|pas\s+de|retire[sz]?|enleve[sz]?|desabonne\w*|desinscri\w*|(?:ne\s+)?(?:veux|souhaite|envoie[sz]?|envoye[sz]?|recevoir|voudrais)\s+(?:plus|pas)|refuse|"
                        rf"marre|plus)\b[^.?!]{{0,40}}\b{_NOTRES}\b")
_ACTUS_OUI = re.compile(rf"\bj'accepte\b[^.?!]{{0,30}}\b{_NOTRES}\b")
_ACTUS_VOIR = re.compile(rf"\b(?:recevoir|abonne\w*|inscri\w*|tenir\s+au\s+courant|active\w*)\b[^.?!]{{0,25}}\b(?:vos|votre|tes|ta|ton|les)\s+{_ACTUS}\b|"
                         rf"\bquelles?\s+(?:sont\s+)?(?:vos|tes)\s+(?:actualites|actus)\b")


def demande(texte: str) -> str:
    """« copie », « page », « actus_non », « actus_oui », « actus » (elle en parle sans trancher) ou ""."""
    p = _plie(texte)
    if not p or len(p) > 160:
        return ""
    if _COPIE.search(p):
        return "copie"
    if not _PAS_NOUS.search(p):
        for motif, dit in ((_ACTUS_NON, "actus_non"), (_ACTUS_OUI, "actus_oui"), (_ACTUS_VOIR, "actus")):
            if motif.search(p):
                return dit
    if re.search(r"\b(?:accord|clause|contrat|metier|poste|emploi|formation|stage|employeur|entreprise|patron|dpo|recruteur|ambassade|campus)\b|\bje\s+(?:ne\s+)?veux\s+(?:plus|pas)\b|\bje\s+(?:peux|veux|voudrais)\s+voir\b|^(?:tu\s+peux|vous\s+pouvez|peux[ -]tu|pouvez[ -]vous)\s+\w+(?:er|ir|re)\s+mon\b|\bcomment\s+\w+(?:er|ir|re)\b(?!\s+vous)", p):
        return ""
    # « J'ai menti sur mon CV, je fais quoi ? » : c'est elle qui fait, pas nous.
    dehors = re.sub(r"\bje\s+(?:le\s+|la\s+|les\s+)?(?:fais|garde|partage|donne|lis|vois)\b", " ", p)
    return "page" if _PAGE.search(p) or (_SORT_DE.search(dehors) and _QUESTION.search(p)) else ""


# ── Les élèves, et qui dit être mineur ─────────────────────────────────────────────────────

_ELEVE = re.compile(r"\b(?:college|collegien\w*|bepc|brevet|lycee|lyceen\w*|terminale|tle|seconde|2nde|eleve|3e|3eme|4e|4eme|5e|5eme|6e|6eme)\b(?!\s+annee)")
_AGE = re.compile(r"\b(?:j'ai|jai|j\s+ai|age\s+de|i\s+am|i'm)\s+(\d{1,2})\s+(?:ans?|years?\s+old)\b(?!\s+(?:d'|de\s+)?(?:experience|exp|metier|pratique|carriere))")


def mineur(session: dict) -> bool:
    """Elle est élève, ou a dit avoir moins de 18 ans. On ne le demande pas : on s'en tient à ce qu'elle a dit. Un élève majeur perd les
    actualités, et c'est le bon sens où se tromper."""
    profil = session.get("profil") or {}
    plus, prefs = profil.get("profil_plus") or {}, profil.get("preferences") or {}
    orientation = plus.get("orientation") if isinstance(plus.get("orientation"), dict) else {}
    dits = (session.get("accueil") or {}).get("dits") or {}
    niveaux = [prefs.get("niveau"), orientation.get("niveau"), dits.get("niveau")]
    if any(_ELEVE.search(_plie(str(n)).replace("bepc obtenu", "")) for n in niveaux if n):      # le BEPC obtenu, on peut l'avoir à 40 ans
        return True
    dit = " · ".join(_plie(str(h.get("content") or "")) for h in session.get("historique") or [] if h.get("role") == "user")
    return any(int(m[1]) < 18 for m in _AGE.finditer(dit)) or bool(re.search(r"\bje\s+suis\s+mineure?\b", dit))


# ── La page « tes données », dans la conversation ───────────────────────────────────────────

def etat(dernier: dict | None, est_mineur: bool = False) -> str:
    if est_mineur:
        return "Les actualités de NexMove sont réservées aux 18 ans et plus : tu n'en reçois pas."
    if not dernier:
        return "Tu n'as pas encore répondu pour les actualités de NexMove : tu n'en reçois pas."
    le = date.fromisoformat(dernier["le"][:10]).strftime("%d/%m/%Y")
    return (f"Tu as accepté les actualités de NexMove le {le}." if dernier["choix"] == "oui" else
            f"Tu as refusé les actualités de NexMove le {le} : tu n'en reçois pas.")


def tableau(dernier: dict | None, est_mineur: bool = False) -> str:
    return ("🔒 *Tes données*\n\n"
            "Nous ne les vendons pas, et tu peux tout voir, tout récupérer et tout effacer :\n"
            "• ce que je retiens de toi : /profil\n"
            "• une copie complète, dans un fichier : /mesdonnees\n"
            "• tout effacer : /supprimer\n"
            "• arrêter tous mes messages automatiques : /stop\n\n"
            f"📬 {etat(dernier, est_mineur)}\n\n"
            f"Toutes les règles, en détail :\n{PAGE}")
