"""La barre de recherche du site : quelques mots, des offres ouvertes (v5.10).

Module PUR (aucun réseau, aucune base, aucune IA). « Après, s'il veut des propositions particulières, il peut le dire dans le chat ou dans la
barre de recherche » (le Propriétaire, 01/01/2027). Le site range déjà les offres selon le pays du visiteur ; ici, c'est lui qui dit ce qu'il veut.

UNE SEULE FAÇON DE COMPRENDRE : le sujet, le lieu et le genre d'annonce se lisent avec les fonctions du bot (`recherche`, `genres`, `pertinence`,
`sources_officielles`). Une deuxième lecture finirait par répondre autre chose que le bot à la même phrase.

RIEN EN SILENCE : ce qui ne répond pas exactement à la demande vient après, sous un titre qui le dit. Et quand il n'y a rien, la page l'écrit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from difflib import get_close_matches

import conditions
import fiches
import genres
import offres_publiques as op
import pertinence
import recherche
import sources_officielles as so

LONGUEUR = 120
_ASSEZ = 6                 # en dessous, on montre aussi ce qui est à côté
_A_COTE = 10
_RESSEMBLE = 0.45          # la note à partir de laquelle une annonce est du métier demandé (`pertinence.Terme.force`)

# mots : (rayons du site, nom de ce qu'on cherche). Le premier qui correspond décide, du plus précis au plus large.
_SORTES = tuple((re.compile(rf"\b(?:{motif})\b"), types, nom) for motif, types, nom in (
    (r"stages?|stagiaires?|internships?|interns?", ("stage",), "Stages"),
    (r"doctorats?|doctorale?s?|phd|theses?|post-?doc\w*|chercheu\w+|recherche scientifique", ("recherche", "bourse"), "Doctorats et recherche"),
    (r"bourses?|scholarships?|etudier|etudes|universites?|masters?|licences?|bachelors?", ("bourse",), "Bourses"),
    (r"fellowships?|programmes? internationa\w+", ("programme", "recherche"), "Programmes et échanges"),
    (r"formations?|cours|mooc|certifications?|se former|me former|apprendre", ("formation",), "Formations"),
    (r"financements?|financer|subventions?|fonds|appels? a projets?|incubateurs?|grants?", ("subvention",), "Subventions"),
    (r"prix", ("concours",), "Prix et concours"),
    (r"emplois?|travail|jobs?|boulots?|postes?|cdi|cdd|recrutements?|recrute\w*|embauche\w*|interim", ("emploi", "ong"), "Emplois")))
_SANS_DIPLOME = re.compile(r"\b(?:sans|pas de|aucun|ni)\s+(?:diplomes?|qualifications?)\b")
# Ces mots cadrent la demande et ne se lisent dans aucun titre d'annonce.
_CADRE = re.compile(r"\b(?:20\d\d|disponibles?|actuels?|recents?|recentes?|ville|zone|region|environs|embauche\w*|etudier|etudes|universites?|se former|cours|appels? a projets?|prix|fellowships?|subventions?|grants?|"
                    r"financer(?: (?:mon|ma|mes|un|une)(?: (?:projets?|entreprise|activite|commerce|business|association))?)?|teletravail|remote|a distance|en ligne|online)\b")
# Ceux-là comptent pour la personne, et l'annonce les dit trop rarement pour trier dessus. On ne fait pas semblant : la page le lui écrit.
_NE_TRIE_PAS = re.compile(r"\b(?:cdi|cdd|interim|temps (?:partiel|plein)|mi-temps|gratuit\w*|urgents?|etudiante?s?|debutante?s?|sans experience|bac ?\+ ?\d|bac|bts|dut|bien paye\w*|salaire \w+|(?:sans |avec )?(?:ielts|toefl))(?!\w)")
_CONCOURS = re.compile(r"\bconcours\b")


@dataclass
class Demande:
    sujet: str = ""
    mots: list = field(default_factory=list)          # des `pertinence.Terme`
    bruts: list = field(default_factory=list)         # les mêmes mots, sans accents : un employeur ou un sigle n'est dans aucun lexique
    types: tuple = ()
    nom: str = "Offres"
    genre: genres.Genre | None = None
    pays: frozenset = frozenset()
    ville: str = ""
    sans_diplome: bool = False
    a_distance: bool = False
    niveaux: tuple = ()
    sans_tri: tuple = ()                               # ce qu'on a compris, et qui ne trie pas les annonces

    def vide(self) -> bool:
        return not (self.bruts or self.types or self.genre or self.pays or self.ville or self.sans_diplome or self.a_distance or self.sans_tri)

    def du_lieu(self, o: dict) -> bool:
        if self.ville:
            return self.ville in o["villes"]
        if self.a_distance and not pertinence.TELETRAVAIL.search(so.plie(f"{o['titre']} {o['bref']}")):
            return False
        return not self.pays or o["pays"] in self.pays or (not o["pays"] and bool(self.pays & set(so.pays_dans(o["titre"]))))

    def de_la_sorte(self, o: dict) -> bool:
        if self.sans_diplome and not o["sans_diplome"]:
            return False
        if self.niveaux and (lus := fiches.niveaux(o["titre"])) and not set(lus) & set(self.niveaux):
            return False                               # « bourse de doctorat » n'attend pas un master ; un titre qui ne dit rien reste, derrière
        if self.genre:
            return genres.est(self.genre, o["titre"], o["type"])
        return not self.types or o["rayon"] in self.types

    def note(self, o: dict) -> tuple:
        """(à quel point l'annonce parle du sujet, de 0 à 1 ; son rang : 0 quand elle répond à tous les mots). Le nom de l'employeur vaut un métier :
        « SOBEBRA », « Unicef »."""
        muet = bool(self.niveaux) and not fiches.niveaux(o["titre"])           # le titre ne dit pas le niveau demandé : elle passe après
        if not self.bruts or ("ong" in self.bruts and o["type"] == "ong"):
            return 1.0, int(muet)
        vu = pertinence._plis(o["titre"], o["bref"])
        notes = [t.force(*vu) for t in self.mots]
        # Un mot court se lit entier : « ong » trouvait « Ongoing Recruitment ».
        ecrit = f" {re.sub(r'[^a-z0-9]+', ' ', so.plie(o['titre'] + ' ' + o['organisme']))} "
        if all(f" {m} " in ecrit or (len(m) > 4 and f" {m}" in ecrit) for m in self.bruts):
            return 1.0, int(muet)
        # Le premier mot est le sujet, les suivants le précisent : ils départagent, ils ne font pas entrer une annonce à eux seuls.
        n = notes[0] if notes else 0.0
        return n, int(muet) + (0 if min(notes, default=0.0) >= _RESSEMBLE else 1 if n >= 0.85 else 2)


def lire(texte: str, ici: str = op.CHEZ) -> Demande:
    """Ce que ces quelques mots demandent."""
    texte = re.sub(r"\s+", " ", str(texte or ""))[:LONGUEUR].strip()
    p = so.plie(texte).replace("'", " ")
    d = Demande(sans_diplome=bool(_SANS_DIPLOME.search(p)), a_distance=bool(pertinence.TELETRAVAIL.search(p)), genre=genres.lire(texte, ici))
    vises = so.destinations(texte) or so.pays_dans(texte)
    for iso, motif in op._VILLE_ECRITE.items():
        if (not vises or iso in vises) and (v := motif.search(p)):
            d.ville, vises = op._chemin(v[0]), [iso]
            break
    d.pays = frozenset(vises or so.zone_visee(texte))
    if not d.genre:
        d.types, d.nom = next(((t, n) for motif, t, n in _SORTES if motif.search(p)), ((), "Offres"))
    else:
        d.nom = d.genre.nom[:1].upper() + d.genre.nom[1:]
    plie = so.plie(texte)
    d.niveaux = tuple(fiches.niveaux(texte)) if {"bourse", "formation"} & set(d.types) else ()
    d.sans_tri = tuple(dict.fromkeys(m[0] for m in _NE_TRIE_PAS.finditer(_SANS_DIPLOME.sub(" ", plie)))) if not conditions.sans_test(texte) else ("sans test d'anglais",)
    reste = so.plie(genres.sujet(texte, d.genre)) if d.genre else plie
    for motif in (_SANS_DIPLOME, _NE_TRIE_PAS, _CADRE):
        reste = motif.sub(" ", reste)
    d.sujet, mots = recherche._sujet_de_la_demande(reste)
    if not d.genre and _CONCOURS.search(p):
        if mots or d.types:                              # « concours police » : le mot trie, l'annonce l'écrit dans son titre
            d.sujet, mots = d.sujet or "concours", [*mots, "concours"]
        else:                                            # « concours », seul : les prix à gagner, et la page dit où sont ceux de l'État
            d.types, d.nom = ("concours",), "Prix et concours"
    d.mots = pertinence.termes(mots)
    d.bruts = [b for m in mots for b in re.findall(r"[a-z0-9]{2,}", so.plie(m))]
    return d


def _rapprocher(mot: str, offres: list) -> str:
    """« comptabe » → « comptable » : le mot le plus proche parmi ceux que les titres emploient vraiment. "" si rien ne ressemble."""
    if len(mot) < 5 or not mot.isalpha():
        return ""
    vus = {}
    for o in offres:
        for m in re.findall(r"[a-z]{5,}", so.plie(o["titre"])):
            vus[m] = vus.get(m, 0) + 1
    # Même première lettre, et un mot que plusieurs annonces emploient : « orange » devenait « range ».
    proches = get_close_matches(mot, [m for m, n in vus.items() if n > 2 and m[0] == mot[0] and abs(len(m) - len(mot)) <= 2], 3, 0.84)
    return max(proches, key=vus.get, default="")


def _ou(d: Demande) -> str:
    if d.ville:
        return so.a_la_ville(op.VILLES[d.ville][1])
    return so.dans_pays(next(iter(d.pays))) if len(d.pays) == 1 else ""


def _trier(notees: list, ici: str) -> list:
    """Le plus proche du sujet, puis le plus près du visiteur, puis ce qu'il lira sans traduire ; à égalité chaque employeur son tour,
    du plus récent au plus ancien."""
    rang = {o["id"]: (ordre, op._rang(o, ici), -n, pertinence.langue_du_titre(o["titre"]) == "en") for (n, ordre), o in notees}
    return op.une_ligne(sorted(op._chacun_son_tour([o for _, o in notees]), key=lambda o: rang[o["id"]]))


def _chercher(offres: list, d: Demande, ici: str) -> tuple:
    """(ce qui répond, ailleurs, même domaine)."""
    la, ailleurs, domaine = [], [], []
    for o in offres:
        if not d.de_la_sorte(o):
            continue
        du_lieu = d.du_lieu(o)
        note = d.note(o)
        if note[0] >= _RESSEMBLE:
            (la if du_lieu else ailleurs).append((note, o))
        elif note[0] > 0.3 and du_lieu:
            domaine.append((note, o))
    return tuple(_trier(x, ici) for x in (la, ailleurs, domaine))


def _tel_quel(sujet: str, texte: str) -> str:
    """Le sujet avec les accents de la personne : « ménagère », pas « menagere »."""
    for i in range(len(texte)):
        if so.plie(texte[i:i + len(sujet)]) == sujet:
            return texte[i:i + len(sujet)].lower()
    return sujet


def trouver(offres: list, texte: str, numero: int, jour: date, ici: str = op.CHEZ) -> dict:
    """Une page de résultats, sous la même forme que `offres_publiques.page`."""
    d = lire(texte, ici)
    dit = {"recherche": True, "vide": False, "note": next((op.note(r) for r, (rayons, _) in op.RUBRIQUES.items() if d.types and rayons == d.types), ""), "corrige": "", "sans_tri": list(d.sans_tri), "sujet": "", "groupes": [], "demande": "", "dabord": ""}
    if d.vide():
        return {**dit, "vide": True, "offres": [], "total": 0, "page": 1, "pages": 1, "titre": "Cherche une offre"}
    la, ailleurs, domaine = _chercher(offres, d, ici)
    if not (la or ailleurs or domaine) and (mieux := _rapprocher(so.plie(d.sujet), offres)):
        propose = so.plie(texte).replace(so.plie(d.sujet), mieux)[:LONGUEUR]
        essai = lire(propose, ici)
        la, ailleurs, domaine = _chercher(offres, essai, ici)
        if la or ailleurs or domaine:
            d, dit["corrige"] = essai, propose
    ou = _ou(d)
    if len(la) < _ASSEZ:
        autour = [o for o in ailleurs if o["pays"] in d.pays] if d.ville else []
        # « emploi à Dubaï » sans métier : un poste à Cotonou n'est pas une réponse. « Stage au Bénin », les jours où il n'y en a pas : un stage à Lomé en est une.
        loin = [o for o in ailleurs if o not in autour] if d.bruts or (d.types and "emploi" not in d.types) else []
        for nom, offres_ in ((f"{so.dans_pays(next(iter(d.pays)))[:1].upper()}{so.dans_pays(next(iter(d.pays)))[1:]}, ville non précisée ou différente" if autour else "", autour),
                             (f"Dans le même domaine{', ' + ou if ou else ''}", domaine), ("La même recherche, pas à distance" if d.a_distance else "La même recherche, ailleurs", loin)):
            if offres_:
                dit["groupes"].append({"nom": nom, "offres": [op._a_montrer(o, jour) for o in offres_[:_A_COTE]]})
    pages = max(1, -(-len(la) // op.PAR_PAGE))
    numero = min(max(1, numero), pages)
    titre = d.nom + (" sans diplôme" if d.sans_diplome else "") + (" à distance" if d.a_distance else "") + (f" {ou}" if ou else "")
    # Ce que la personne dira au bot si elle continue avec lui. « Comptable Parakou » laisse deviner un emploi, et il le lui redemandait.
    demande = so.plie(dit["corrige"] or texte)[:LONGUEUR]
    dit["demande"] = f"emploi {demande}" if d.mots and not (d.types or d.genre) and pertinence.est_un_metier(d.sujet) else demande
    dit["dabord"] = so.dans_pays(ici) if not (d.pays or d.a_distance) and any(o["pays"] == ici for o in la) else ""
    # Le mot tapé n'est redit que s'il figure dans nos offres : un lien piégé ne doit pas faire écrire n'importe quoi à notre page.
    return {**dit, "titre": titre, "sujet": _tel_quel(d.sujet, texte) if la or dit["groupes"] else "", "total": len(la), "page": numero, "pages": pages,
            "offres": [op._a_montrer(o, jour) for o in la[(numero - 1) * op.PAR_PAGE:numero * op.PAR_PAGE]]}
