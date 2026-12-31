"""Les vœux que le bot envoie, et ceux qu'il reçoit.

Module PUR : il dit quelle fête tombe aujourd'hui, ce qu'on écrit, et reconnaît un vœu reçu.
main.py demande l'accord de l'administrateur, puis envoie.

Chacun reçoit SON message : son prénom, et ce qu'il cherche. Jamais sa religion supposée. La
deviner, y compris d'après un prénom, c'est traiter une donnée sensible, ce que l'article 394 du
Code du numérique béninois interdit sans accord explicite ; et une erreur blesse. Une fête
religieuse se souhaite donc « si vous la fêtez », à tout le monde.

Ajouter une fête : une entrée dans `FETES`. Celles qui dépendent de la lune n'y sont pas : leur date
change chaque année et doit être confirmée.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import sources_officielles as so

COTONOU = timezone(timedelta(hours=1))      # UTC+1 toute l'année, sans heure d'été
# Le bot propose l'envoi de lui-même entre ces heures-là. Un vœu ne réveille personne.
HEURES_DE_PROPOSITION = range(7, 21)

_FIN = "\n\n_Pour ne plus recevoir ce genre de message\u00a0: /stop_"


# ── Ce qu'on sait de la personne, en français correct ──
# Rien de ce qu'elle a tapé n'est recopié tel quel : un domaine ou un métier hors de ces listes est
# passé sous silence. Mieux vaut une phrase plus courte qu'un « votre recherche d'emploi Python SQL ».
_DOMAINES = {so.plie(cle): devant + cle for groupe, devant in (
    ("informatique comptabilité finance gestion marketing communication droit logistique agronomie médecine "
     "pharmacie biologie chimie physique mathématiques économie statistique cybersécurité design graphisme "
     "journalisme cuisine couture coiffure menuiserie plomberie maçonnerie soudure psychologie sociologie "
     "traduction architecture urbanisme électricité électronique mécanique", "en "),
    ("santé banque restauration vente", "dans la "), ("tourisme commerce transport", "dans le "),
    ("agriculture élevage environnement énergie hôtellerie assurance enseignement éducation humanitaire", "dans l'"),
) for cle in groupe.split()}
_DOMAINES |= {"ressources humaines": "en ressources humaines", "genie civil": "en génie civil", "btp": "dans le BTP",
              "relations internationales": "en relations internationales", "soins infirmiers": "en soins infirmiers",
              "sciences politiques": "en sciences politiques", "sante publique": "en santé publique",
              "energies renouvelables": "dans les énergies renouvelables", "data science": "en science des données",
              "intelligence artificielle": "en intelligence artificielle", "reseaux": "en réseaux informatiques"}
_METIERS = {so.plie(m): m for m in (
    "comptable infirmier infirmière chauffeur livreur vendeur vendeuse caissier caissière cuisinier cuisinière "
    "serveur serveuse gardien magasinier électricien plombier maçon menuisier soudeur mécanicien couturier "
    "couturière coiffeur coiffeuse enseignant enseignante professeur secrétaire développeur développeuse "
    "technicien technicienne ingénieur médecin pharmacien pharmacienne sage-femme aide-soignant aide-soignante "
    "agronome juriste avocat avocate journaliste graphiste logisticien logisticienne architecte statisticien "
    "traducteur traductrice réceptionniste boulanger pâtissier topographe manutentionnaire").split()}


def _de(mot: str) -> str:
    return ("d'" if so.plie(mot)[0] in "aeiouh" else "de ") + mot


def _precisions(f: dict) -> tuple[str, str, str]:
    """(métier, domaine, pays), chacun vide si on ne sait pas le dire correctement."""
    mot = so.plie(re.split(r"[,;/]", str(f.get("domaine") or ""))[0]).strip()
    ou = [p for p in map(so.dans_pays, (f.get("pays") or [])[:3]) if p]
    pays = "" if len(ou) > 2 else " ou ".join(ou)      # à trois pays, la liste sonne comme un formulaire
    return _METIERS.get(mot, ""), _DOMAINES.get(mot, ""), pays


def _phrase(*bouts: str) -> str:
    return " ".join(b for b in bouts if b)


def recherche(f: dict) -> str:
    """« votre recherche d'un poste de comptable au Togo » : ce que la personne nous a demandé."""
    metier, domaine, pays = _precisions(f)
    but = f.get("objectif")
    if but == "emploi":
        return _phrase("votre recherche", "d'un poste " + _de(metier) if metier else "d'emploi", domaine, pays)
    if but == "télétravail":
        return _phrase("votre recherche de travail à distance", domaine)
    if but == "stage":
        return _phrase("votre recherche de stage", domaine, pays)
    if but == "alternance":
        return _phrase("votre recherche d'alternance", domaine, pays)
    if but == "bourse":
        return _phrase("votre recherche de bourse", domaine, pays)
    if but == "étudier":
        return _phrase("votre projet d'études", domaine, pays)
    return ""


def _souhait(f: dict) -> str:
    metier, domaine, pays = _precisions(f)
    return {"emploi": _phrase("le poste", _de(metier) if metier else "", "que vous cherchez", domaine, pays),
            "télétravail": _phrase("le travail à distance que vous cherchez", domaine),
            "stage": _phrase("le stage que vous cherchez", domaine, pays),
            "alternance": _phrase("l'alternance que vous cherchez", domaine, pays),
            "bourse": _phrase("la bourse que vous visez", domaine, pays),
            "étudier": _phrase("l'admission que vous visez", domaine, pays)}.get(f.get("objectif"), "des portes qui s'ouvrent")


def _aide(f: dict) -> str:
    """UN geste pour la suite, celui qui sert à cette personne."""
    but = f.get("objectif")
    if but in ("emploi", "stage", "alternance", "télétravail"):
        return "préparer vos candidatures" if f.get("cv") else "préparer votre CV"
    if but in ("bourse", "étudier"):
        return "préparer votre dossier tôt plutôt qu'à la dernière minute"
    return "faire le point sur vos projets"


def _noel(prenom: str, f: dict, annee: int) -> str:
    quoi = recherche(f)
    return (f"🎄 *{prenom + ', joyeux' if prenom else 'Joyeux'} Noël* si vous le fêtez\u00a0!\n\n"
            f"Aujourd'hui, {quoi + ' peut' if quoi else 'vos projets peuvent'} attendre. "
            "Je vous souhaite une belle journée avec les vôtres, de bons plats et un vrai moment de repos.")


def _nouvel_an(prenom: str, f: dict, annee: int) -> str:
    return (f"✨ *{prenom + ', bonne' if prenom else 'Bonne'} et heureuse année {annee}\u00a0!*\n\n"
            f"Je vous souhaite la santé d'abord, puis {_souhait(f)}.\n\n"
            f"En janvier, écrivez-moi quand vous voulez\u00a0: je vous aide à {_aide(f)}.\n\n"
            "Bonne année à vous et à votre famille.")


FETES = (("noel", "Noël", 12, 25, _noel), ("nouvel-an", "Nouvel An", 1, 1, _nouvel_an))


@dataclass(frozen=True)
class Voeu:
    id: str            # « noel-2026 » : ce qui empêche d'écrire deux fois à la même personne
    nom: str
    jour: date
    ecrire: Callable[[str, dict, int], str]

    def texte(self, prenom: str = "", faits: Optional[dict] = None) -> str:
        return self.ecrire(prenom, faits or {}, self.jour.year) + _FIN


def _pour(fete: tuple, annee: int) -> Voeu:
    cle, nom, mois, jour, ecrire = fete
    return Voeu(f"{cle}-{annee}", nom, date(annee, mois, jour), ecrire)


# ── Le prénom ──
# Le premier champ d'un compte Telegram est libre : « Aïcha », mais aussi « 👑 King », « DOSSOU Awa »
# ou « Boutique Chez Awa ». Au moindre doute, pas de prénom : se tromper est pire que ne pas nommer.
_PAS_UN_PRENOM = frozenset(so.plie(m) for m in """
le la les un une des du de the mr mme mlle monsieur madame dr docteur prof pr ing pasteur me maitre king queen
prince princess princesse roi reine boss big lil dj mc officiel official pro shop store service services business
boutique digital tech group groupe team client user utilisateur candidat anonyme inconnu moi god dieu jesus christ
allah chez mama papa maman bebe baby love star vip admin bot test ets sarl entreprise agence cabinet
""".split())


def prenom(compte: str, nom_du_cv: str = "") -> str:
    """Le prénom à écrire, ou "" si on n'est pas sûr."""
    return _prenom_lu(compte, seul=True) or _prenom_lu(nom_du_cv, seul=False)


def _prenom_lu(texte: str, seul: bool) -> str:
    t = unicodedata.normalize("NFKC", str(texte or ""))       # « 𝓐𝔀𝓪 » → « Awa »
    if re.search(r"[\d@_/.]", t):
        return ""
    mots = re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", t)
    if not 1 <= len(mots) <= 4 or any(so.plie(m) in _PAS_UN_PRENOM for m in mots):
        return ""
    # « TCHIBOZO Awa » : le nom de famille s'écrit en capitales, l'autre mot est le prénom.
    petits = [m for m in mots if not m.isupper()]
    if len(mots) > 1 and (not petits or (not seul and len(petits) == len(mots))):
        return ""                                             # rien ne dit lequel est le prénom
    choisi = (petits or mots)[0]
    if not 2 < len(choisi) < 16 or not re.search(r"[aeiouy]", so.plie(choisi)) or not re.fullmatch(r"[a-z'’-]+", so.plie(choisi)):
        return ""
    return re.sub(r"(^[^\W\d_]['’]|^|-)([^\W\d_])", lambda m: m[1].upper() + m[2].upper(), choisi.lower())


def prochain(maintenant: datetime) -> Voeu:
    """La fête d'aujourd'hui, sinon la suivante. À l'heure de Cotonou : à minuit et demi, il est
    encore la veille en UTC."""
    ici = maintenant.astimezone(COTONOU).date()
    return min((v for f in FETES for v in (_pour(f, ici.year), _pour(f, ici.year + 1)) if v.jour >= ici),
               key=lambda v: v.jour)


def du_jour(maintenant: datetime) -> Optional[Voeu]:
    v = prochain(maintenant)
    return v if v.jour == maintenant.astimezone(COTONOU).date() else None


def bonne_heure(maintenant: datetime) -> bool:
    return maintenant.astimezone(COTONOU).hour in HEURES_DE_PROPOSITION


# ── Les vœux qu'on nous adresse ──
# Sans ceci, « Joyeux Noël à toi aussi » recevait « Bonne question ! », et « Bonne année, tu as des
# bourses au Canada ? » lançait une recherche sur le mot « année » (relevé le 25/12/2026).
_QUELLE = (r"(?:f[eê]tes?|no[eë]l|ann[eé]e|r[eé]veillon|p[aâ]ques|ramadan|tabaski|korit[eé]|a[iï]d)\b"
           r"(?:\s+(?:de|du|d[’'])\s*(?:la\s+)?(?:fin\s+d[’']ann[eé]e|no[eë]l|nouvel\s+an|p[aâ]ques|tabaski|korit[eé]|ramadan))?"
           r"(?:\s+20\d\d)?")
_VOEU = (r"(?:tr[eè]s\s+)?(?:jo\w{0,2}yeu\w{0,2}|heureu(?:x|se)s?|bon(?:ne)?s?)"
         r"(?:\s+(?:et|,)\s+(?:tr[eè]s\s+)?(?:heureu(?:x|se)s?|joyeu(?:x|se)s?|sainte?))?\s+" + _QUELLE +
         r"|bonne\s+fin\s+d[’']ann[eé]e|meilleurs?\s+v(?:œ|oe)ux|happy\s+(?:new\s+year|holidays)"
         r"|merry\s+(?:christmas|x-?mas)|(?:a[iï]d|eid)\s+mou?barak\w*")
# Ce qui rend un vœu ou en remercie.
_RETOUR = (r"merci|thanks?|thank\s+you|you\s+too|amen|amin\w?|pareillement|[eé]galement|aussi|de\s+m[eê]me|"
           r"pour\s+(?:le|la|les|tes|vos|ton|votre|ces?)\s+(?:v(?:œ|oe)ux|messages?|mots?|souhaits?|attention)|"
           r"(?:que\s+)?dieu\s+(?:te|vous|nous)\s+\w+")
# Ce qui l'accompagne sans rien demander.
_AUTOUR = (r"[aà]\s+(?:toi|vous|tous|toutes|toute\s+(?:la\s+famille|l[’'][eé]quipe|votre\s+famille|ta\s+famille))|"
           r"(?:[aà]|pour)\s+(?:ta|votre|la)\s+famille|aux\s+(?:tiens|v[oô]tres)|et|ok|oh|oui|beaucoup|bien|"
           r"infiniment|vraiment|tr[eè]s|bonjour|bonsoir|salut|coucou|hello|cc|nexmove|20\d\d|"
           r"(?:beaucoup\s+de\s+|plein\s+de\s+|bonne\s+|longue\s+)?(?:sant[eé]|paix|prosp[eé]rit[eé]|bonheur|succ[eè]s|"
           r"r[eé]ussite|joie|vie|long[eé]vit[eé])|(?:to|and)\s+you(?:r\s+family)?(?:\s+too)?")
_MORCEAU = re.compile(rf"(?P<voeu>{_VOEU})\b|(?P<retour>{_RETOUR})\b|(?:{_AUTOUR})\b|(?P<coupe>[^\w\s'’])|[\s'’]+", re.I)
_DEMANDE = re.compile(r"(?:je|j[’']|tu|vous|on|est|peux|pouvez|as|avez|comment|quels?|quelles?|y\s+a|il|s[’']il|svp|aide)\b", re.I)


def _lire(texte: str) -> tuple[int, int, bool, bool]:
    """Avance tant que ce n'est que politesse. Rend : où elle s'arrête, où finit le dernier vœu,
    si quelqu'un nous répond, et si une ponctuation (ou un émoji) sépare la suite."""
    ou, fin_voeu, retour, coupe = 0, 0, False, False
    while ou < len(texte) and (m := _MORCEAU.match(texte, ou)):
        if m["voeu"]:
            fin_voeu = m.end()
        retour = retour or bool(m["retour"])
        coupe = bool(m["coupe"]) or (coupe and m[0].isspace())
        ou = m.end()
    return ou, fin_voeu, retour, coupe


def est_un_voeu(texte: str) -> bool:
    """« Joyeux Noël à vous aussi 🎄 » : un vœu, et rien d'autre."""
    ou, fin_voeu, _, _ = _lire(texte)
    return bool(fin_voeu) and ou == len(texte)


def est_un_retour(texte: str) -> bool:
    """« Merci, à vous aussi », « Amen » : n'a ce sens que juste après un vœu qu'on a envoyé."""
    ou, _, retour, _ = _lire(texte)
    return retour and ou == len(texte)


def sans_voeu(texte: str) -> str:
    """« Bonne année, tu as des bourses au Canada ? » → la question seule. Dans le doute, rien
    n'est retiré : « bonne année pour partir ? » n'est pas un vœu."""
    ou, fin_voeu, _, coupe = _lire(texte)
    if not fin_voeu or ou == len(texte):
        return texte
    if coupe:
        return texte[ou:]
    reste = texte[fin_voeu:]
    propre = re.sub(r"^[\W_]+", "", reste)
    return propre if propre and (reste.lstrip() != propre or _DEMANDE.match(propre)) else texte


def reponse(texte: str) -> str:
    quoi = "année" if re.search(r"ann[eé]e|new\s+year|nouvel\s+an", texte, re.I) else "fête"
    return f"Merci beaucoup 🙏 Très belle {quoi}\u00a0! Je reste là pour la suite."
