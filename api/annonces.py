"""Juger une annonce : à qui elle est ouverte, si elle est close, si c'en est une, si elle ressemble à une arnaque.

Une annonce entre, un jugement sort. Aucun canal, aucun modèle d'IA, aucune session.
"""
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timezone
from urllib.parse import urlparse

import pertinence
import routage as rt
import sources_officielles as so
from dates import _date_fr_courte, _deadline_days_left, _deadline_is_past, _echeance_du_corps

logger = logging.getLogger("forge-nex")


def _domain(url):
    d = re.sub(r"^https?://(www\.)?", "", str(url or "")).split("/")[0]
    return d[:40]


# ══════════════════════════════════════════════════════════════════════════════════════════
# RECOUPEMENT ENTRE SOURCES · posé le 13/12/2026
#
# Le problème : la même offre publiée sur trois sites donnait trois lignes. Le
# dédoublonnage se faisait par URL — trois URL différentes pour une même opportunité
# passaient toutes les trois.
#
# Le principe, et c'est un choix de fond : une offre vue sur PLUSIEURS sources est à la fois
# UNE seule ligne ET un signal de crédibilité. On ne jette pas l'information, on la
# transforme en « vu sur 4 sources ».
#
# Aucun modèle de langage : la décision est déterministe, testable et gratuite.
#
# MESURÉ sur 285 offres réelles collectées depuis les 23 sources actives, le 13/12/2026 :
#   seuil 0,60 → 10 groupes, dont plusieurs FAUX (« International Youth Math Challenge »
#                rapproché de « Third Youth Human Rights Challenge »)
#   seuil 0,75 →  4 groupes, TOUS vrais — dont un programme vu sur 4 sites
#   seuil 0,80 →  4 groupes (identique : rien entre les deux)
# D'où 0,75. Au-dessus on ne gagne rien, en dessous on fusionne du bruit.
# ══════════════════════════════════════════════════════════════════════════════════════════
# Le bruit des annonces : il dit comment l'annonce est écrite, pas de quel poste il s'agit.
# « AVIS DE RECRUTEMENT : 02 Comptables (H/F) — URGENT » et « Comptable » sont le même poste.
_BRUIT = re.compile(
    r"\b(urgent+e?s?|h\s*/\s*f|f\s*/\s*h|m\s*/\s*f|w\s*/\s*m|cdi|cdd|freelance"
    r"|temps\s+(plein|partiel)|offres?\s+d'?emplois?|avis\s+de\s+recrutement"
    r"|appel\s+a\s+candidatures?|recrutements?|recrute(?:nt|ment)?|embauche"
    r"|poste[s]?\s+(?:de|a\s+pourvoir)|nous\s+recrutons|job|emploi|vacancy|vacancies"
    r"|\d{1,3}\s*\(?\d*\)?\s*(?:postes?|places?)|\bnew\b|\bexclusif\b|\bniveau\b"
    # Ajouté le 13/12/2026, après la question : « le recoupement est-il adapté à tous les
    # domaines ? ». Mesuré : la liste avait été écrite pour les offres d'EMPLOI. Sur une
    # bourse, « Fully Funded DAAD Scholarship 2027 | Apply Now | Deadline soon » gardait
    # fully, funded, apply, now, deadline, soon, scholarship — sept mots de présentation
    # pour un seul mot utile (daad). Sur une formation, « FORMATION CERTIFIANTE » gardait
    # ses deux mots de catégorie. Le bruit n'est pas le même selon le domaine ; il fallait
    # donc le dire pour chacun.
    r"|fully\s+funded|partially\s+funded|fully|funded|apply\s+now|apply|deadline|soon"
    r"|scholarships?|bourses?|fellowships?|grants?|awards?|programs?|programmes?"
    r"|opportunit(?:y|ies|e|es)|candidatures?|inscriptions?|ouvertes?|open\s+call"
    r"|formations?\s+(?:certifiante|qualifiante|professionnelle)s?|formations?|certifiantes?"
    r"|cours|stages?|seminaires?|webinaires?|ateliers?|training|course|intake"
    r"|\bgratuit\w*\b|\bfree\b|\bonline\b|\ben\s+ligne\b)\b")
_PONCT = re.compile(r"[^a-z0-9àâäéèêëïîôöùûüç ]+")
_VIDES = {"de", "du", "des", "le", "la", "les", "un", "une", "et", "en", "au", "aux", "a",
          "pour", "chez", "dans", "sur", "par", "avec", "son", "sa", "ses", "the", "of",
          "and", "for", "to", "in", "at", "on", "bj", "ci", "sn"}


def _jetons_titre(titre: str) -> set:
    """Réduit un titre à ce qui le DISTINGUE : ni le bruit, ni les mots vides."""
    t = rt._plie(titre)
    t = _BRUIT.sub(" ", t)
    t = _PONCT.sub(" ", t)
    # Un « s » ou un « x » final ne change pas le métier : « chargés de suivi » et « chargé
    # de suivi » désignent le même poste. On ne replie qu'à partir de 5 lettres, pour ne pas
    # confondre « cours » et « cour », ni « taux » et « tau ».
    def _sing(m):
        return m[:-1] if len(m) >= 5 and m[-1] in "sx" else m
    return {_sing(m) for m in t.split() if len(m) >= 3 and m not in _VIDES}


def _domaine(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", str(url or ""))
    return m.group(1).lower() if m else ""


def _poids_rarete(opps: list) -> dict:
    """Le poids d'un mot est sa RARETÉ dans le lot qu'on compare (une IDF).

    C'est ce qui sépare un vrai doublon d'une ressemblance de surface. Mesuré le 13/12/2026
    sur 285 offres réelles : « Challenge 2026 » rapproche « International Youth Math
    Challenge » de « Third Youth Human Rights Challenge », qui n'ont rien à voir — parce que
    « challenge », « 2026 » et « youth » reviennent partout. « TechLeaders » ou « OHCHR »
    n'apparaissent que dans leur propre annonce : les voir des deux côtés ne doit pas peser
    pareil.

    Le lot sert de corpus à lui-même : aucune donnée externe, aucun entraînement, rien à
    tenir à jour.
    """
    import math
    n = max(1, len(opps))
    df = {}
    for o in opps:
        for j in _jetons_titre(o.get("titre", "")):
            df[j] = df.get(j, 0) + 1
    return {j: math.log(1 + n / c) for j, c in df.items()}


def _proximite_offres(a: dict, b: dict, w: dict | None = None) -> float:
    """0 à 1. Combine deux mesures, parce qu'elles ratent des cas différents.

    · Jaccard : part de jetons communs sur l'ensemble. Sévère quand un titre est beaucoup
      plus long que l'autre.
    · Inclusion : part du PLUS COURT des deux qui se retrouve dans l'autre. Attrape
      « Comptable » vs « Comptable junior chez Finance Plus », que Jaccard note 0,33.

    L'inclusion est permissive, donc elle exige au moins 3 jetons porteurs : sans ça,
    « Chauffeur » et « Chauffeur de direction à Abidjan » fusionneraient avec un seul mot
    commun — et deux annonces courtes sans rapport aussi.
    """
    ja, jb = _jetons_titre(a.get("titre", "")), _jetons_titre(b.get("titre", ""))
    if not ja or not jb:
        return 0.0
    if w is None:                       # sans poids : chaque mot compte pour un
        w = {}
    def p(ens):
        return sum(w.get(j, 1.0) for j in ens) or 1e-9
    inter = ja & jb
    # Il faut AU MOINS DEUX mots distinctifs en commun. Un seul ne suffit jamais, même si
    # les titres sont identiques : « Comptable » publié par deux sites, ce sont presque
    # toujours deux employeurs, donc deux postes. Les fusionner afficherait « vu sur 2
    # sources » — une corroboration qu'on ne peut pas prouver, et le signal de crédibilité
    # perdrait tout son sens. On fusionne sur ce qui DISTINGUE, pas sur ce qui est commun.
    if len(inter) < 2:
        return 0.0
    jaccard = p(inter) / p(ja | jb)
    inclusion = (p(inter) / min(p(ja), p(jb))) if min(len(ja), len(jb)) >= 3 else 0.0
    return max(jaccard, inclusion)


# Le seuil est mesuré, pas choisi : voir la campagne de mesure plus bas.
SEUIL_RECOUPEMENT = 0.75


def _peut_etre_la_meme(a: dict, b: dict) -> bool:
    """Le même titre ne fait pas la même annonce : « Responsable des ressources humaines » à Cotonou et à Bamako, ce sont deux postes.

    Réunis, on n'en gardait qu'un, celui du Mali, et une personne de Cotonou lisait « rien au Bénin » (31/12/2026)."""
    if a.get("pays") and b.get("pays") and a["pays"] != b["pays"]:
        return False
    fins = [str(o.get("deadline_iso") or "")[:10] for o in (a, b)]
    if all(fins) and abs((date.fromisoformat(fins[0]) - date.fromisoformat(fins[1])).days) > 2:      # deux jours : les relais arrondissent
        return False
    # Un titre qui ne dit qu'un métier (« Chauffeur livreur ») ne distingue rien : il faut alors la même date limite, ou le même employeur.
    reste = [_jetons_titre(pertinence.sans_les_metiers(str(o.get("titre") or ""))) for o in (a, b)]
    return bool(reste[0] & reste[1]) or all(fins) or _meme_employeur(a, b)


def _meme_employeur(a: dict, b: dict) -> bool:
    x, y = (rt._plie(str(o.get("organisation") or o.get("organisme") or "")).strip() for o in (a, b))
    return bool(x) and x == y


def _rang(o: dict) -> tuple:
    """Lequel des doublons garder. L'ordre répond à l'exigence du Propriétaire : le PROFIL
    décide d'abord. On garde l'offre la mieux notée pour CETTE personne, puis la source la
    plus officielle, puis la fiche la plus complète."""
    # Une seule définition d'« officiel », celle du registre. Celle d'ici comptait tout « .org »
    # pour officiel : n'importe qui en achète un.
    officiel = 1 if so.est_officiel(o.get("url", "")) else 0
    # Lisait « score » et « resume », que l'offre choisie ne porte pas : le profil ne décidait de rien (26/12/2026).
    return (int(o.get("score_composite") or 0), officiel, len(str(o.get("content") or o.get("resume") or "")),
            1 if o.get("deadline") else 0)


def fusionner_doublons(opps: list, seuil: float = SEUIL_RECOUPEMENT,
                       journal: Callable | None = None) -> list:
    """Regroupe les offres identiques venues de sources différentes.

    Rend la liste réduite, chaque entrée gagnant `vu_sur` (nombre de sources distinctes) et
    `sources` (leurs domaines). `journal` reçoit chaque regroupement, pour qu'on puisse le relire. Deux offres du MÊME domaine ne sont jamais fusionnées : un
    site qui publie deux annonces proches publie généralement deux postes différents.
    """
    n = len(opps)
    w = _poids_rarete(opps)
    parent = list(range(n))
    _proches: dict = {}

    def trouve(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    from itertools import combinations
    for i, j in combinations(range(n), 2):
        if _domaine(opps[i].get("url", "")) == _domaine(opps[j].get("url", "")):
            continue
        # Un emploi et une formation ne sont JAMAIS la même chose, même si les titres se
        # ressemblent. Mesuré le 13/12/2026 : « Directeur des Ressources Humaines H/F »
        # (offre, Libreville) fusionnait avec « GESTION DES RESSOURCES HUMAINES »
        # (formation, Abidjan). Un garde-fou gratuit, qui protège aussi aux seuils bas.
        ti = str(opps[i].get("type", "") or "").lower()
        tj = str(opps[j].get("type", "") or "").lower()
        if ti and tj and ti != tj:
            continue
        _p = _proximite_offres(opps[i], opps[j], w)
        if _p >= seuil and _peut_etre_la_meme(opps[i], opps[j]):
            ri, rj = trouve(i), trouve(j)
            if ri != rj:
                parent[rj] = ri
            # On garde la proximité la plus BASSE du groupe : c'est le maillon faible, celui
            # qui dira si le seuil est au bon endroit. Une fusion à 0,98 ne prouve rien ;
            # une fusion à 0,76 est le cas qu'il faut relire.
            _proches[trouve(i)] = min(_proches.get(trouve(i), 1.0), _p)

    groupes = {}
    for i in range(n):
        groupes.setdefault(trouve(i), []).append(i)

    sortie = []
    for membres in groupes.values():
        garde = max((opps[i] for i in membres), key=_rang)
        doms = sorted({_domaine(opps[i].get("url", "")) for i in membres} - {""})
        o = dict(garde)
        if len(doms) > 1:
            o["vu_sur"] = len(doms)
            o["sources"] = doms
            # JOURNAL : on enregistre la décision pour pouvoir la relire. Pas d'ajustement
            # automatique du seuil — un système qui se re-règle seul en production dérive en
            # silence. C'est le Propriétaire qui tranche, sur `/recoupements`, avec sous les
            # yeux la proximité la plus basse du groupe. Aucune donnée personnelle : des
            # titres d'offres publiques et des noms de domaines, jamais qui a cherché.
            if journal:
                try:
                    racine = next(iter(membres))
                    journal({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "garde": str(garde.get("titre", ""))[:140],
                        "fusionnes": " | ".join(str(opps[i].get("titre", ""))[:90]
                                                for i in membres if opps[i] is not garde),
                        "domaines": ", ".join(doms),
                        "proximite": _proches.get(racine, 0.0) or _proches.get(trouve(racine), 0.0),
                        "seuil": seuil, "n": len(doms)})
                except Exception as e:
                    logger.warning(f"[recoupement] journal : {e}")
        sortie.append((min(membres), o))
    return [o for _, o in sorted(sortie)]


# ══════════════════════════════════════════════════════════════════════════════════════════
# SIGNAUX D'ARNAQUE DANS UNE ANNONCE · posé le 14/12/2026
#
# Le détecteur existant (orientation.detecte_arnaque) est écrit pour un RÉCIT à la première
# personne : « on me demande 25 000 F », « je dois verser avant le visa ». C'est la bonne
# forme quand quelqu'un raconte ce qui lui arrive — et c'est la protection la plus utile du
# produit. Mais il ne regardait QUE les messages reçus, jamais les offres qu'on renvoie.
#
# Une annonce ne parle pas à la première personne. Elle écrit « frais de dossier :
# 15 000 F », « aucune expérience exigée, 300 000 F/mois », « contactez-nous sur WhatsApp ».
# D'où ces signaux-ci, qui lisent ce qu'on s'apprête à MONTRER.
#
# PRINCIPE : on avertit, on ne cache pas. Un concours public a de vrais frais d'inscription ;
# une annonce avec frais n'est pas forcément une arnaque. Masquer l'offre priverait quelqu'un
# d'une vraie opportunité ; l'afficher sans rien dire le laisse sans défense. On montre, et
# on dit quoi vérifier.
#
# MESURÉ le 14/12/2026 : 4 arnaques écrites sur 4 détectées, 0 faux positif sur 4 annonces
# légitimes (dont un concours des douanes avec frais au Trésor public), et ZÉRO alerte sur
# les 285 offres réelles du catalogue — nos sources sont curées, c'est le résultat attendu.
# Un détecteur qui s'allumerait sur une offre sur deux apprendrait à ignorer l'alerte.
# Sa vraie valeur est sur les liens que les gens COLLENT, là où les arnaques arrivent.
# ══════════════════════════════════════════════════════════════════════════════════════════
_MONTANT = r"(?:\d[\d\s.,]{2,18}\s?(?:f\s*cfa|fcfa|francs?|xof|f\b)|\d+\s*(?:mille|millions?))"

# Chaque signal porte son libellé : ce qu'on dira à la personne, pas un code interne.
_SIGNAUX = [
    ("frais pour candidater",
     re.compile(rf"\b(?:frais|cout|montant|somme)\s+(?:de\s+)?(?:dossier|traitement|"
                rf"candidature|participation|inscription\s+obligatoire|enregistrement)\b"
                rf"|\b(?:payer|verser|regler|envoyer)\s+[^.?!]{{0,40}}{_MONTANT}"
                rf"|{_MONTANT}[^.?!]{{0,30}}\b(?:avant|pour)\s+(?:le\s+)?(?:depot|traitement|entretien)\b")),
    ("promesse de gain sans condition",
     re.compile(rf"\b(?:aucune?|sans)\s+(?:experience|diplome|qualification|condition)\b"
                rf"[^.?!]{{0,60}}{_MONTANT}"
                rf"|{_MONTANT}\s*(?:/|par\s+)(?:jour|semaine)\b"
                rf"|\bgagnez\s+[^.?!]{{0,30}}{_MONTANT}")),
    ("emploi garanti",
     re.compile(r"\b(?:emploi|travail|poste|visa|contrat)\s+(?:garanti|assure|100\s*%)\b"
                r"|\brecrutement\s+(?:immediat|garanti)\s+sans\s+(?:entretien|test|selection)\b")),
    ("contact personnel seulement",
     re.compile(r"\b(?:contactez|ecrivez|appelez)[^.?!]{0,30}\b(?:whatsapp|telegram)\b"
                r"[^.?!]{0,40}\b(?:\+?\d[\d\s.-]{7,})"
                r"|\bwhatsapp\s*:?\s*\+?\d[\d\s.-]{7,}")),
]

# Les frais OFFICIELS existent vraiment : concours de la fonction publique, Campus France,
# centres de visa. Les confondre avec une arnaque ferait rater de vraies opportunités, et
# décrédibiliserait l'alerte le jour où elle compte.
_LEGITIME = re.compile(
    r"\b(?:campus\s*france|fonction\s+publique|concours\s+(?:direct|national|de\s+recrutement)"
    r"|frais\s+de\s+(?:scolarite|concours|visa)|tls\s*contact|vfs|capago|timbre\s+fiscal"
    r"|tresor\s+public|quittance|recu\s+officiel|gouv\.bj|\.gouv\.|\.gov\.)\b")


# « La bourse couvre les frais de participation », « nous ne demandons aucuns frais de dossier » : l'annonce dit le contraire de ce que le mot fait croire.
# La première, relevée sur la page de la Direction des Bourses du Bénin, était marquée « frais pour candidater » et sortait des résultats (01/01/2027).
_NON = re.compile(r"\b(?:aucune?s?\s+(?:\w+\s+){0,3}|sans\s+(?:les\s+|de\s+)?|(?:jamais|ni|not?|never|without|any|pas)\s+(?:\w+\s+){0,2}(?:\w+')?)$")
_COUVERT = re.compile(r"\b(?:couvr\w+|couvert\w*|prend\w*\s+en\s+charge|covers?|covering|includ\w+|waiv\w+|exoner\w+|rembourse(?:r|nt)?)\b")
_PRIS = re.compile(r"^[^.!?\n]{0,60}\b(?:pris\w*\s+en\s+charge|offerts?|couverts?|gratuits?|waived|covered)\b")


def _juste_avant(txt: str, m) -> str:
    return re.split(r"[.!?;:\n]", txt[max(0, m.start() - 90):m.start()])[-1]


def est_nie(txt: str, m) -> bool:
    """« Aucuns frais », « n'est pas garanti ». `txt` : sans accents ni majuscules."""
    return bool(_NON.search(_juste_avant(txt, m)))


def dit_le_contraire(txt: str, m) -> bool:
    """Des frais niés, ou payés par l'organisateur (« la bourse couvre les frais », « frais de visa pris en charge »)."""
    return est_nie(txt, m) or bool(_COUVERT.search(_juste_avant(txt, m)) or _PRIS.search(txt[m.end():m.end() + 80]))


def signaux_arnaque_offre(opp: dict) -> list:
    """Rend la liste des signaux relevés dans une annonce, vide si rien.

    On lit aussi le texte de l'annonce, qu'on ne montre pas : c'est là que s'écrivent « frais de dossier :
    15 000 FCFA ». Il manquait, et une annonce qui les réclamait passait sans un mot (26/12/2026).
    """
    txt = rt._plie(" ".join(str(opp.get(k, "") or "") for k in
                         ("titre", "resume", "content", "raison", "description")))
    if not txt or _LEGITIME.search(txt):
        return []
    return [nom for nom, motif in _SIGNAUX if any(not dit_le_contraire(txt, m) for m in motif.finditer(txt))]


# --- Préférences géographiques : distinguer les pays VISÉS des pays EXCLUS -----
# Avant, « oublie la France » était pris à l'envers (le mot « france » était capté
# comme cible par simple sous-chaîne). On reconnaît désormais la NÉGATION.
# alias (ce que la personne tape) -> forme canonique
_GEO_ALIASES = {
    "france": "france", "benin": "benin", "bénin": "benin",
    "canada": "canada", "allemagne": "allemagne", "germany": "allemagne",
    "belgique": "belgique", "suisse": "suisse", "luxembourg": "luxembourg",
    "maroc": "maroc", "tunisie": "tunisie", "algerie": "algerie", "algérie": "algerie",
    "senegal": "senegal", "sénégal": "senegal", "togo": "togo", "ghana": "ghana",
    "cote d'ivoire": "cote d'ivoire", "côte d'ivoire": "cote d'ivoire",
    "ivoire": "cote d'ivoire", "nigeria": "nigeria", "nigéria": "nigeria",
    "usa": "usa", "etats-unis": "usa", "états-unis": "usa", "amerique": "amerique",
    "amérique": "amerique", "europe": "europe", "afrique": "afrique", "asie": "asie",
    "royaume-uni": "royaume-uni", "angleterre": "royaume-uni", "uk": "royaume-uni",
    "espagne": "espagne", "italie": "italie", "portugal": "portugal",
    "pays-bas": "pays-bas", "hollande": "pays-bas", "bresil": "bresil", "brésil": "bresil",
    "turquie": "turquie", "georgie": "georgie", "géorgie": "georgie",
    "cedeao": "cedeao", "cédéao": "cedeao",
}
# Tous les autres pays, tirés du registre (23/12/2026). Avant, « oublie le Japon » n'excluait
# rien : la table n'en connaissait que vingt. Les formes canoniques ci-dessus ne bougent pas,
# elles sont déjà enregistrées dans des profils.
for _iso in so.PAYS:
    _noms = {a for x in so.alias_du_pays(_iso) for a in (x, so.plie(x))}
    _canon = next((_GEO_ALIASES[a] for a in sorted(_noms) if a in _GEO_ALIASES), so.plie(so.nom_pays(_iso)))
    for _a in _noms:
        _GEO_ALIASES.setdefault(_a, _canon)
# canonique -> alias à détecter dans un texte (pour filtrer les résultats)
_GEO_CANON_ALIASES: dict = {}
for _a, _c in _GEO_ALIASES.items():
    _GEO_CANON_ALIASES.setdefault(_c, set()).add(_a)
_WORD_EDGE = "a-zàâäéèêëïîôöùûüç0-9"
# Le plus long d'abord, et chaque lettre lue une seule fois : « Guinée-Bissau » n'est pas la
# Guinée, « RD Congo » n'est pas le Congo.
_GEO_RE = re.compile(rf"(?<![{_WORD_EDGE}])(" + "|".join(
    re.escape(a) for a in sorted(_GEO_ALIASES, key=len, reverse=True)) + rf")(?![{_WORD_EDGE}])")

def _geo_terms_in(text: str) -> set:
    """Formes canoniques des lieux reconnus présents dans `text` (frontières de mot)."""
    return {_GEO_ALIASES[m.group(1)] for m in _GEO_RE.finditer((text or "").lower())}

def _parse_pays_prefs(text: str):
    """Sépare les lieux VISÉS des lieux ÉCARTÉS dans une phrase libre, en formes canoniques.

    « en Afrique ou Europe, oublie la France et le Bénin » -> {afrique, europe}, {france, benin}.
    La règle est celle de `so.lieux_lus`. Il y en avait une autre ici, qui écartait TOUT ce qui suivait la
    première négation : « oublie la France, je veux le Canada » et « sans expérience au Canada » écartaient le
    Canada, et le profil le retenait (26/12/2026)."""
    lus = [(_GEO_ALIASES[m.group(1)], sens) for m, sens in so.lieux_lus(_GEO_RE, so.plie(text))]
    exclus = {x for x, sens in lus if sens == "ecarte"}
    return {x for x, sens in lus if sens == "vise"} - exclus, exclus

def _result_pays_exclu(src: dict, exclus: set) -> bool:
    """Vrai si un résultat web porte clairement sur un pays EXCLU (titre/url/extrait)."""
    if not exclus:
        return False
    hay = f" {(src.get('title','') or '').lower()} {(src.get('url','') or '').lower()} " \
          f"{(src.get('content','') or '')[:160].lower()} "
    for canon in exclus:
        for alias in _GEO_CANON_ALIASES.get(canon, {canon}):
            if re.search(rf"(?<![{_WORD_EDGE}]){re.escape(alias)}(?![{_WORD_EDGE}])", hay):
                return True
    return False

# ── ÉLIGIBILITÉ PAR NATIONALITÉ, posée le 20/12/2026 ──────────────────────────────────────
# LE DÉFAUT. `nationalite` était demandée à l'utilisateur pendant l'onboarding et n'agissait
# NULLE PART : treize occurrences dans le code, toutes dans la collecte, un schéma JSON, un
# récapitulatif ou une chaîne de prompt. Aucune dans un tri ni dans un score. Pendant ce temps
# `pays_exclus` — ce que l'utilisateur ne VEUT pas — était, lui, filtré de façon déterministe
# par `_result_pays_exclu`. Autrement dit : on respectait rigoureusement « pas la France » et
# pas du tout « je suis béninois, cette bourse est réservée aux Indiens ».
#
# CE QUE ÇA COÛTAIT, MESURÉ. 30 sources actives échantillonnées, 242 titres lus le 19/12 :
# 14 titres (5,8 %) excluent explicitement un candidat béninois — « Commonwealth Youth Awards »
# (le Bénin n'est pas membre du Commonwealth), « ELEVATE UNNATI Startup Grant (India) »,
# « Essay Competition For Nigerians », « Bursary for South African Students ». Et c'est un
# PLANCHER : on ne lit ici que le titre, l'URL et le début de l'extrait, alors qu'une
# restriction de nationalité vit le plus souvent dans le corps de l'annonce.
# `scripts/sonde-eligibilite.py` reproduit ce chiffre.
#
# POURQUOI ON EXCLUT ICI, ALORS QU'AILLEURS ON PRÉFÈRE AVERTIR. Une offre réservée à une autre
# nationalité n'est pas « moins pertinente », elle est IMPOSSIBLE. La proposer, c'est faire
# postuler dans le vide — le même tort que la source gelée de la v4.54. On exclut donc, mais
# seulement sur des marques EXPLICITES, et jamais sans avoir cherché une marque d'inclusion.
#
# TROIS GARDE-FOUS, parce qu'une exclusion à tort cache une vraie opportunité :
#   1. UNE MARQUE D'INCLUSION BAT UNE MARQUE DE RESTRICTION. « Scholarships for African
#      Students, including Benin » contient « African » : on garde, quoi qu'il y ait d'autre.
#   2. ON S'ABSTIENT QUAND ON NE SAIT PAS. Nationalité illisible, pays du candidat inconnu de
#      nos tables : on ne filtre rien. On ne condamne pas une offre sur une mesure qu'on n'a
#      pas pu faire — même règle que `flux_gele`.
#   3. ON NE VIDE JAMAIS LE POOL. L'appelant garde la liste d'origine si le filtre a tout pris.

# Pays membres du Commonwealth : « Commonwealth » n'est PAS une exclusion en soi — un Ghanéen
# ou un Nigérian y est éligible, un Béninois non. Les 56 membres, depuis le 23/12/2026 : la
# liste n'en portait que 19, et « Nigeria » y était écrit autrement que dans la table des
# nationalités (« Nigéria »). Un Nigérian se voyait donc retirer les offres « for Nigerians ».
# La comparaison se fait désormais sur le CODE du pays, jamais sur son orthographe.
_COMMONWEALTH = frozenset(so.iso_du_nom(p) for p in (
    "Afrique du Sud", "Botswana", "Cameroun", "Eswatini", "Gabon", "Gambie", "Ghana", "Kenya",
    "Lesotho", "Malawi", "Maurice", "Mozambique", "Namibie", "Nigeria", "Ouganda", "Rwanda",
    "Seychelles", "Sierra Leone", "Tanzanie", "Togo", "Zambie", "Bangladesh", "Brunei", "Inde",
    "Malaisie", "Maldives", "Pakistan", "Singapour", "Sri Lanka", "Antigua-et-Barbuda", "Bahamas",
    "Barbade", "Belize", "Canada", "Dominique", "Grenade", "Guyana", "Jamaïque", "Sainte-Lucie",
    "Saint-Christophe-et-Niévès", "Saint-Vincent-et-les-Grenadines", "Trinité-et-Tobago", "Chypre",
    "Malte", "Royaume-Uni", "Australie", "Fidji", "Kiribati", "Nauru", "Nouvelle-Zélande",
    "Papouasie-Nouvelle-Guinée", "Samoa", "Îles Salomon", "Tonga", "Tuvalu", "Vanuatu",
))

# Ce que `so.pays_reserves` ne peut pas lire : un pays entre parenthèses, un groupe de pays.
# Les nationalités, elles, viennent du registre. Jusqu'à la v4.74, cinq d'entre elles étaient aussi
# écrites ici, chacune avec son motif : la même règle à deux endroits.
# Les motifs sont volontairement étroits : on préfère laisser passer une offre restreinte
# (l'utilisateur le verra sur la page) que bloquer une offre ouverte (il ne la verra jamais).
_RESTRICTIONS_NATIONALITE: list[tuple[str, frozenset]] = [
    (r"\(\s*india\s*\)", frozenset({"in"})), (r"\(\s*nigeria\s*\)", frozenset({"ng"})),
    (r"\(\s*ghana\s*\)", frozenset({"gh"})), (r"\(\s*kenya\s*\)", frozenset({"ke"})),
    (r"\bfor\s+(us|u\.s\.|american)\s+(students?|citizens?)\b|\bus\s+citizens\b", frozenset({"us"})),
    (r"\beu\s+(nationals?|citizens?|students?)\b|\beuropean\s+union\s+nationals?\b", so.UNION_EUROPEENNE),
    (r"\bcommonwealth\b", _COMMONWEALTH),
]
_UNE_RESTRICTION = re.compile("|".join(m for m, _ in _RESTRICTIONS_NATIONALITE))

# Une marque d'INCLUSION : si elle est là, on ne filtre pas, quelle que soit la restriction
# trouvée à côté. Le Bénin est africain, francophone, et pays en développement ; ces mots
# ouvrent donc l'offre à un candidat béninois même si le titre nomme un autre pays ailleurs.
# FUITE CORRIGÉE le 20/12/2026, trouvée en mesurant ce garde-fou contre lui-même : `\bafrican?\b`
# matche « South African ». Trois offres sud-africaines étaient donc ÉPARGNÉES par la règle
# d'inclusion alors qu'elles sont fermées à un Béninois (« Bursary for South African Students »).
# Un garde-fou qui protège l'offre qu'il devait écarter est pire qu'une absence de garde-fou :
# il donne la mesure pour faite. Les deux regards arrière sont de largeur fixe, seule forme que
# le module `re` accepte.
# RÉSERVE ÉCRITE : « East African », « Southern African » et « North African » excluent eux aussi
# un Béninois (le Bénin est en Afrique de l'Ouest) et ne sont PAS traités. Les écrire
# demanderait d'énumérer les pays de chaque région, et une liste fausse exclurait à tort —
# on s'abstient plutôt que de deviner. À reprendre avec la liste sous la main.
_INCLUSION_LARGE = (
    r"\bworldwide\b|"
    r"\bdeveloping\s+countr|\bsub-?saharan\b|\bfrancophon|\bwest\s+africa|\bafrique\b(?!\s+du\s+sud)|"
    r"\bouverte?s?\s+a\s+tous\b|(?<!south )(?<!south-)\bafrican?\b|"
    + so.OUVERT_A_TOUS
)
_UN_TITRE_ET_SON_SITE = re.compile(r"\s+[|–—-]\s+([^|–—]{3,60})$")


def _sans_nom_du_site(titre: str, url: str) -> str:
    """« Scholarships for Kenyans | Opportunities For Africans » : le nom du SITE n'ouvre rien à personne."""
    m = _UN_TITRE_ET_SON_SITE.search(titre)
    lettres = re.sub(r"[^a-z0-9]", "", so.plie(m.group(1))) if m else ""
    return titre[:m.start()] if lettres and lettres in re.sub(r"[^a-z0-9]", "", _domain(url)) else titre


def _restriction_de_nationalite(src: dict, pays_candidat: str) -> str:
    """Nom de la restriction qui ferme cette offre au candidat, ou "" si elle lui reste ouverte.

    Retourne "" (= on garde) dans TOUS les cas douteux : pays du candidat inconnu, marque
    d'inclusion présente, aucune restriction explicite trouvée. Voir le bloc au-dessus.
    """
    # .strip() : « "   " » passait pour un pays connu et le filtre se mettait à exclure sur un
    # champ vide. Trouvé par un test le 20/12/2026.
    if not (pays_candidat or "").strip():
        return ""                       # règle 2 : on ne sait pas, on ne filtre pas
    iso = so.iso_du_nom(pays_candidat)
    if not iso:
        return ""                       # règle 2 encore : un pays illisible n'est pas une preuve
    url, extrait = str(src.get("url") or ""), str(src.get("content") or src.get("resume") or "")
    titre = _sans_nom_du_site(str(src.get("title") or src.get("titre") or ""), url)
    hay = so.plie(f"{titre} | {url} | {extrait[:200]}")
    # Les restrictions d'abord : elles sont rares, et la règle 1 n'a rien à dire sans elles. Dans
    # l'autre ordre, trier six mille annonces coûtait deux fois plus cher.
    ferme = ""
    if _UNE_RESTRICTION.search(hay):
        for motif, admis in _RESTRICTIONS_NATIONALITE:
            if iso not in admis and (m := re.search(motif, hay)) and not so.RE_PAS_UNE_CONDITION.search(
                    hay[max(0, m.start() - 70):m.end() + 60]):
                ferme = _dit_ferme(admis, m.group(0))
                break
    if not ferme:
        nommes, vu = so.pays_reserves(hay)
        if not nommes and len(extrait) > 200:
            hay = so.plie(extrait)      # la condition est souvent écrite plus bas
            nommes, vu = so.pays_exiges(hay, corps=True)
        if nommes and iso not in nommes:
            ferme = _dit_ferme(nommes, vu)
    return "" if ferme and re.search(_INCLUSION_LARGE, hay) else ferme      # règle 1


def _dit_ferme(isos, vu: str) -> str:
    # Le FRAGMENT qui a mordu fait partie du retour : sans lui, ni le journal de production ni la
    # sonde ne peuvent dire POURQUOI une offre a été écartée, et on se retrouve à deviner si le
    # filtre a vu « for South Africans » (une nationalité) ou « in South Africa » (un lieu, qui
    # n'exclut personne). Posé le 20/12/2026 après avoir perdu du temps sur exactement cette question.
    quoi = so.nom_pays(next(iter(isos))) if len(isos) == 1 else "un autre groupe de pays"
    return f"{quoi} · sur « {vu.strip()} »"


def _ouvertes_a(resultats: list, iso: str) -> list:
    """Retire ce que la nationalité ferme. Une seule règle pour toutes les listes.

    Elle ne vivait que dans la recherche d'offres : `/formations` et les conseils sur les écoles
    servaient encore des programmes réservés à d'autres (24/12/2026). Si TOUT est fermé, on montre
    quand même, en le disant : la personne peut vérifier, une liste vide clôt la conversation."""
    nation = so.nom_pays(iso)
    juges = [(r, _restriction_de_nationalite(r, nation)) for r in resultats or []]
    gardes = [r for r, motif in juges if not motif]
    if not gardes:
        return [{**r, "_a_verifier": "Réservé à d'autres nationalités, d'après l'annonce : vérifie avant de postuler."}
                for r, _ in juges]
    for r, motif in [j for j in juges if j[1]][:5]:
        logger.info(f"[eligibilite] écartée ({motif} ≠ {nation}) : {str(r.get('title') or r.get('titre') or '')[:70]}")
    return gardes


_DATE_DE_PAGE = re.compile(
    r"""(?:article:(?:published|modified)_time["']\s+content=|"date(?:Published|Modified)"\s*:)\s*["'](20\d\d-\d\d-\d\d)""")


def _date_de_la_page(html: str) -> str:
    """Dernière date que la page déclare pour elle-même (publication ou mise à jour), "" sinon."""
    return max(_DATE_DE_PAGE.findall(html or ""), default="")


# ══ UN APPEL CLOS N'EST PAS UNE OPPORTUNITÉ (v4.71) ═════════════════════════════════════════
# Le 24/12/2026, `/formations cybersécurité` a proposé deux appels d'avril 2025, dont un présenté
# comme « ouvert ». La recherche web ne donne qu'un extrait, sans date : il faut ouvrir la page.
_APPEL = re.compile(
    r"appels?\s+(?:à|a|aux?)\s+(?:candidature|projet|participa)|candidatures?\b|recrut(?:e|ement)\b|"
    r"call\s+for\s+(?:applic|partic|propos)|\bapply\b|\bappli?cations?\s+open|inscriptions?\s+ouvertes?", re.I)
_PAGE_ANCIENNE = 180          # jours : au-delà, un appel est clos et le reste demande vérification
_DELAI_LECTURE_PAGE = 6.0     # secondes, pour toutes les pages à la fois : la personne attend


def _etat_de_lannonce(titre: str, extrait: str, page: dict, jour: date) -> str:
    """"clos", "" (rien à signaler), ou la phrase à montrer quand on ne peut pas trancher.

    « Clos » demande une preuve : une date limite passée, ou un appel à candidatures vieux de six
    mois. Une école garde la même page pendant des années : son âge seul n'efface rien.
    """
    appel = bool(_APPEL.search(titre or ""))
    try:
        ecrit_le = date.fromisoformat(page.get("date") or "")
    except ValueError:
        ecrit_le = None
    lu = f"{extrait or ''}\n{page.get('corps') or ''}"
    fin = _echeance_du_corps(titre, lu, ecrit_le)
    if (fin and fin < jour.isoformat()) or (appel and _deadline_is_past(titre, jour)):
        return "clos"
    if fin:
        return ""
    if ecrit_le and (jour - ecrit_le).days > _PAGE_ANCIENNE:
        return "clos" if appel else (
            f"Page datée du {_date_fr_courte(ecrit_le.isoformat())} : vérifie que c'est encore ouvert.")
    if appel and not page.get("ok"):
        return "Je n'ai pas pu ouvrir la page : vérifie que l'appel est encore ouvert."
    if appel and not ecrit_le:
        return "Date limite non trouvée : vérifie que l'appel est encore ouvert."
    return ""


# ══════════════════════════════════════════════════════════════════════════════════════════
# UNE PAGE DE LISTE N'EST PAS UNE OFFRE · posé le 16/12/2026
#
# Le même échange a montré ceci, noté 73/100 et présenté comme une opportunité :
#   « Bourses d'études et opportunités au Bénin | Page 2 sur 117 | Greatyop »
# et ceci, noté 81/100 : « Offres d'emploi au Bénin - JOBS BÉNIN » — l'accueil d'un job board.
#
# C'est le piège que j'avais relevé en sondant les 28 sites : les liens extraits étaient des
# CATÉGORIES, pas des offres. Il revenait ici par un autre chemin — la recherche web.
#
# Ce qu'une page de liste fait vivre à la personne : elle lit « 81/100 · correspond à ton
# profil », elle clique, et elle tombe sur un moteur de recherche. On lui a fait croire qu'on
# avait trouvé quelque chose pour elle. C'est pire que de ne rien trouver.
#
# On NE SUPPRIME PAS : on arrête de mentir sur ce que c'est. La page reste utile à explorer,
# elle est juste annoncée pour ce qu'elle est, et elle ne porte plus de note de correspondance
# — on ne peut pas noter l'adéquation d'un sommaire à un profil.
# ══════════════════════════════════════════════════════════════════════════════════════════
_PAGINATION_RE = re.compile(r"\bpage\s*\d+\s*(?:sur|/|of|de)\s*\d+\b|\bpage\s*\d+\s*$", re.I)
# « /vacancies/?gh_jid=8267044 », « /search?search=BC1657 » : la fiche est nommée dans la requête. 85 vraies offres
# sur 6 079, dont trente bourses de Campus France, passaient pour des pages à explorer (26/12/2026).
_FICHE_DANS_LA_REQUETE = re.compile(r"[?&](?!(?:page|paged|annee|year|start|offset|limit|date)=)[\w-]+=[A-Za-z-]{0,6}\d{3,}\b", re.I)
# Un seul segment, générique : c'est une rubrique, pas une annonce.
_RUBRIQUES = frozenset("""
offre offres emploi emplois job jobs recrutement recrutements annonce annonces
bourse bourses scholarship scholarships opportunite opportunites opportunity opportunities
formation formations stage stages concours categorie categories category tag tags
search recherche rechercher resultats results accueil home index actualites news blog
""".split())


def _mentionne_le_sujet(sujet: str, mots_cles, titre: str, contenu: str = "") -> bool:
    """Ce résultat parle-t-il de ce qu'on a demandé ?

    Posé le 16/12/2026, sur le constat du Propriétaire : « le score note la qualité de la
    source, pas l'adéquation à la demande — donc il rassure à tort ». Un poste de
    dessinateur-projeteur BIM affiché 76/100 pour une demande devops, c'est un chiffre qui
    ment, et il ment dans le sens le plus coûteux : il rassure.

    On ne jette rien. On retire seulement le droit de porter une note de correspondance à ce
    qui ne mentionne pas le sujet. Un résultat sans note reste visible ; un résultat noté 76
    dit « j'ai vérifié que ça te va », et ce n'était pas vrai.

    Volontairement LEXICAL, et c'est un choix assumé : on peut le mesurer ici, sans clé ni
    modèle. Un intitulé hors lexique (« Ingénieur Cloud & CI/CD » pour du devops) perd sa note :
    mieux vaut une note en moins sur un bon résultat qu'une fausse promesse sur un mauvais.

    Depuis la v4.74 il lit les deux langues, avec le lexique qui trie déjà le pool : « Logistics
    Assistant » portait la mention « ne parle pas de logistique ».
    """
    mots = pertinence.termes([sujet, *(mots_cles or [])])
    if any(m.force(so.plie(titre), so.plie(contenu)) >= 0.45 for m in mots):
        return True
    def _nu(x):
        return re.sub(r"[^a-z0-9]+", "", rt._plie(str(x or "")))
    # `_nu` retire déjà tout ce qui n'est pas alphanumérique : pas de séparateur à ajouter.
    foin = _nu(titre) + _nu(contenu)
    for mot in [sujet] + list(mots_cles or []):
        m = _nu(mot)
        if len(m) >= 4 and m in foin:
            return True
    return False


def _est_page_de_liste(titre: str, url: str) -> bool:
    """Vrai si ce lien est un SOMMAIRE (accueil, rubrique, pagination) et non une annonce.

    Trois signes, chacun constaté sur un cas réel du 16/12/2026 :
      · le titre annonce une pagination (« Page 2 sur 117 ») ;
      · l'URL porte /page/2 ;
      · le chemin est vide (accueil) ou tient en un seul segment générique sans identifiant.

    Conservateur : au moindre identifiant (un nombre, une suite de mots) on considère que
    c'est une offre. Se tromper dans ce sens ne coûte qu'une mention en moins ; se tromper
    dans l'autre fait cliquer quelqu'un sur un moteur de recherche en lui promettant un poste.
    """
    t = str(titre or "")
    if _PAGINATION_RE.search(t):
        return True
    try:
        chemin = urlparse(str(url or "")).path
    except Exception:
        chemin = str(url or "")
    if _FICHE_DANS_LA_REQUETE.search(str(url or "")):
        return False
    segs = [x for x in chemin.split("/") if x]
    if any(re.fullmatch(r"page", x, re.I) for x in segs):
        return True
    if not segs:                       # racine du site : un accueil n'est jamais une offre
        return True
    if len(segs) == 1:
        seul = rt._plie(re.sub(r"\.(html?|php|aspx?)$", "", segs[0]))
        # « /offres » est une rubrique ; « /offre-de-stage-logistique-2026 » est une annonce.
        if seul in _RUBRIQUES or (seul.isalpha() and len(seul) <= 12 and "-" not in segs[0]):
            return True
    return False


def _url_specificity(url: str) -> int:
    """Heuristique : plus une URL a de segments de chemin et de chiffres (id d'offre),
    plus elle est 'spécifique' (une offre précise) plutôt qu'une page de recherche."""
    try:
        path = urlparse(url).path
    except Exception:
        path = str(url or "")
    segs = [s for s in path.split("/") if s]
    score = len(segs) * 2 + sum(1 for s in segs if any(c.isdigit() for c in s)) * 3
    if any(k in url.lower() for k in ("/search", "?q=", "/recherche", "/jobs?", "/emploi-", "/offres?")):
        score -= 4   # ressemble à une page de recherche générique
    return score


# ── Ne jamais envoyer quelqu'un vers une porte fermée ────────────────────────────────────
# Constat du 12/12/2026, capture du Propriétaire : le « Conseil » du modèle disait « Explore
# les sites JobBénin, Emploibenin.com et ReliefWeb ». Or jobbenin.com et emploibenin.com
# sont EXACTEMENT les deux sites mesurés la veille comme inutilisables (403 pour l'un, liste
# rendue en JavaScript pour l'autre). Les liens sont vérifiés depuis longtemps ; les noms de
# sites cités EN CLAIR, eux, ne l'étaient pas — ils passaient donc tels quels.
#
# Cette liste est le reflet des refus mesurés au-dessus de SOURCE_CATALOG. Quand un site
# redevient exploitable, on le retire des DEUX endroits.
_SITES_MORTS = (
    # Raison CORRIGÉE le 18/12/2026 : ce n'était pas le JavaScript. Ouvert dans un navigateur
    # sans tête, le site se rend entièrement — 66 liens — et ne contient AUCUNE offre, dans
    # aucune catégorie. Il répond en plus 403 à toute lecture automatique depuis ce jour-là.
    "jobbenin",          # site vivant qui ne publie aucune offre · http 403
    "emploibenin.com",   # http 403
    # « jobivoire » RETIRÉ le 18/12/2026, des deux endroits comme le dit la note ci-dessus :
    # il est désormais déclaré au catalogue, par son plan du site. C'était un refus exact sur
    # sa page de liste, levé par une mesure — pas par un oubli.
    "anpe.bj",           # http 503
    "emploibougebenin",  # pas d'offre individuelle
    "optioncarriere",    # pas d'offre individuelle
    "beninformations",   # pas d'offre individuelle
)
# Attention en relisant : « emploisbenin.bj » et « jobsbenin.org » sont VIVANTS et déclarés
# dans le catalogue. Le pli ci-dessous ne les attrape pas (« emploisbenin » ne contient pas
# « emploibenin », « jobsbenin » ne contient pas « jobbenin ») — c'est volontaire et vérifié
# par un test.


def _sans_sites_morts(texte: str) -> str:
    """Retire les PHRASES qui recommandent un site mesuré comme inutilisable.

    On coupe la phrase entière, pas seulement le nom : « Explore les sites X, Y et Z »
    amputé de X donnerait une phrase bancale. Si tout tombe, on rend '' et l'appelant
    n'affiche aucun conseil — mieux vaut rien qu'une mauvaise adresse.
    """
    t = str(texte or "").strip()
    if not t:
        return ""
    phrases = re.split(r"(?<=[.!?])\s+", t)
    gardees = [ph for ph in phrases
               if not any(m in rt._plie(ph).replace(" ", "") for m in _SITES_MORTS)]
    return " ".join(gardees).strip()


# Marqueurs de « trou » laissés par le LLM dans un document (placeholders non remplis).
_PLACEHOLDER_RE = re.compile(
    r"\[(?:[^\]]{0,40})\]|\{\{[^}]*\}\}|<[^>]{0,40}>|\bXXX+\b|\b(?:votre entreprise|nom du poste|insérer|à compléter|lorem ipsum)\b",
    re.IGNORECASE)


def _opp_quality_ok(opp: dict) -> bool:
    """QC de sortie d'une offre : titre réel, URL http valide, pas de placeholder."""
    titre = str(opp.get("titre", "") or "").strip()
    url = str(opp.get("url", "") or opp.get("portail_officiel", "") or "").strip()
    if len(titre) < 4:
        return False
    if not url.startswith(("http://", "https://")):
        return False
    if _PLACEHOLDER_RE.search(titre):
        return False
    return True


_EMPLOI_KW = ("emploi", "job", "travail", "poste", "stage", "alternance", "recrut", "cdd", "cdi",
              "temps partiel", "temps plein", "freelance", "mission", "boulot", "embauche")
_BOURSE_KW = ("bourse", "scholarship", "étude", "etude", "master", "licence", "doctorat", "phd",
              "fellowship", "campus", "universit", "formation", "financement d'étude")

def _requested_type(cible: str, objectif: str) -> str:
    """Déduit le TYPE demandé (emploi / bourse) à partir de la demande et de l'objectif, pour
    filtrer la sortie. Retourne 'emploi', 'bourse' ou '' (indifférent).

    La DEMANDE DU MOMENT prime sur l'objectif mémorisé (retour terrain du 08/12/2026 : quelqu'un
    qui avait répondu « étudier » à l'inscription et qui écrivait « je cherche du travail en Grèce
    dans l'informatique » recevait Campus France, DAAD et Erasmus). Une préférence posée une fois
    ne doit pas contredire une phrase écrite à l'instant. L'objectif ne tranche que si la demande
    ne dit rien, ou si elle dit les deux."""
    dem = (cible or "").lower()
    obj = (objectif or "").lower()
    e_dem = any(k in dem for k in _EMPLOI_KW)
    b_dem = any(k in dem for k in _BOURSE_KW)
    if e_dem != b_dem:
        return "emploi" if e_dem else "bourse"
    # La demande est muette ou ambiguë : l'objectif enregistré tranche.
    e_obj = obj in ("travailler",) or any(k in obj for k in _EMPLOI_KW)
    b_obj = obj in ("étudier", "etudier", "bourse", "fellowship") or any(k in obj for k in _BOURSE_KW)
    if e_obj != b_obj:
        return "emploi" if e_obj else "bourse"
    return ""


def _type_label(typ):
    tp = str(typ or "").lower()
    if "bourse" in tp or "scholarship" in tp:
        return "🎓 BOURSE"
    if "fellowship" in tp:
        return "🔬 FELLOWSHIP"
    if any(k in tp for k in ("formation", "étude", "etude", "master", "licence", "programme", "doctorat", "phd", "universit")):
        return "📚 FORMATION"
    if "alternance" in tp:
        return "🧰 ALTERNANCE / APPRENTISSAGE"
    if "stage" in tp:                    # « EMPLOI » sur l'annonce d'un stage faisait douter la personne qui en cherchait un (31/12/2026)
        return "🎒 STAGE"
    if any(k in tp for k in ("emploi", "job", "poste", "cdi", "cdd")):
        return "💼 EMPLOI"
    if "benevol" in tp:
        return "🤝 BÉNÉVOLAT"
    if tp == "echange":
        return "✈️ ÉCHANGE"
    if "concours" in tp:
        return "🏆 CONCOURS"
    if "financement" in tp:
        return "💰 FINANCEMENT DE PROJET"
    return "🌍 OPPORTUNITÉ"


def _alertes_match(opp: dict, alertes) -> str:
    """Renvoie le 1er mot-clé d'alerte présent dans l'offre, sinon ''."""
    if not alertes:
        return ""
    txt = (str(opp.get("titre", "")) + " " + str(opp.get("raison", "")) + " "
           + str(opp.get("organisation", "")) + " " + str(opp.get("type", ""))).lower()
    for a in alertes:
        if a and str(a).lower() in txt:
            return a
    return ""


def _rank_urgent(opps: list) -> list:
    """Reclasse pour l'URGENCE : les opportunités à deadline PROCHE (datable, 0-30 j) d'abord,
    puis par score ; le reste garde l'ordre par score. Les non-datables ne sont pas pénalisées entre elles."""
    today = datetime.now(timezone.utc).date()
    def _key(o):
        dl = _deadline_days_left(f"{o.get('deadline_iso') or o.get('deadline','')} {o.get('titre','')}", today)
        proche = 0 if (dl is not None and dl <= 30) else 1
        return (proche, -(o.get("score_composite", 0) or 0), dl if dl is not None else 9999)
    return sorted(opps or [], key=_key)
