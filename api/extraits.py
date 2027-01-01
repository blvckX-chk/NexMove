"""Ce qu'une annonce dit, repris en bref : missions, profil, avantages, pièces à fournir (v4.99.4).

Module PUR : du HTML entre, quelques lignes rangées en sortent. `main.py` va chercher la page et garde le résultat, `offres_publiques` dit pour
quels sites on a le droit de le faire.

On relève les rubriques que l'annonce nomme elle-même, on n'écrit rien à sa place : une rubrique introuvable est absente. Chaque rubrique s'arrête
à quelques lignes, car l'annonce entière reste à son auteur et la page d'origine fait foi.
"""
from __future__ import annotations

import json
import re
from html import unescape
from html.parser import HTMLParser

from sources_officielles import plie

LIGNES, SIGNES = 5, 180          # par rubrique, puis par ligne
LECTURE = 2                      # ce que la base garde d'une lecture plus ancienne se relit : à augmenter quand cette lecture s'améliore
_BLOCS = frozenset("p li dt dd td th div section article ul ol tr table br hr h1 h2 h3 h4 h5 h6 blockquote".split())
_MUETS = frozenset("script style nav header footer form aside noscript button select svg template".split())
_TITRES = frozenset("h1 h2 h3 h4 h5 h6 dt".split())
_GRAS = frozenset(("strong", "b"))

# (clé, ce que dit le titre de la rubrique). L'ordre compte : « Who is eligible to apply » parle des candidats, « How to apply » du dossier.
RUBRIQUES = (
    ("profil", r"eligib\w+|who can apply|peut postuler|(?:strong|ideal|great|good|right) (?:candidate|fit)|candidat\(?e?\)? ideal|^vous (?:possedez|etes fait)\b|^vous avez$|^you (?:have|possess|are)$|must[- ]have|pre-?requis|la bonne personne|fait pour (?:ce poste|vous)"),
    ("dossier", r"pieces? a fournir|(?:composition|constitution) du dossier|dossier(?:s)? (?:de candidature|a fournir)|documents? (?:a fournir|requis|required|needed)|required documents|"
                             r"application (?:documents|requirements|materials)|candidatures?$|comment (?:postuler|candidater)|modalites de (?:candidature|soumission)|how to apply|application (?:process|procedure)|^(?:to )?apply"),
    ("profil", r"profil\b|profils? recherche|qualifications?|requirements?|competences|skills|who (?:you are|we.re looking|we are looking)|what (?:you.ll need|you bring|we.re looking|we are looking)|criteres|exigences|conditions? (?:d.acces|requises|a remplir)|"
                                 r"education|formation (?:requise|et experience)|(?<!customer )(?<!user )(?<!multicultural )experience(?! clients?\b)|about you|a propos de vous"),
    ("missions", r"missions?|respons(?:ab|ib)\w+|expected to do|duties|taches|attributions|activites principales|what you.ll do|what you will do|the role|role (?:overview|summary)|job (?:description|summary|purpose)|description du poste|"
                             r"votre role|objectifs? du poste|key functions|purpose of|scope of work"),
    ("avantages", r"benefits?|avantages|we offer|what .{0,25}\boffers?$|nous offrons|remuneration|salaire|salary|compensation|funding|financement|couverture|what .{0,20}covers|awards?$|stipend"),
)
NOMS = {"missions": "Missions", "profil": "Profil demandé", "avantages": "Ce que ça offre", "dossier": "Pour candidater"}
_RUBRIQUES = [(cle, re.compile(rf"\b(?:{motif})" if not motif.startswith("^") else motif)) for cle, motif in RUBRIQUES]
_CONTACT = re.compile(r"\S+@\S+\.\w|(?:\+|\b00)?\d(?:[ .-]?\d){7,}|https?://|\bwww\.")
_DECOR = re.compile(r"\b(?:cookies?|newsletter|share (?:this|on)|partager|log ?in|sign (?:in|up)|se connecter|privacy|apply now|back to|read more|lisez l.annonce|synth[èe]se originale|lire la suite|click here|cliquez ici|nouvel onglet|new tab|donn[ée]es (?:[àa] caract[èe]re )?personnel\w*|javascript|follow us|whatsapp|telegram|for more information|for enquiries|required field|autofill\w*|refer a friend|i.m interested|aper[cç]u des informations)\b", re.I)
# Après l'article viennent ses voisins et la vie de son auteur.
_FIN = re.compile(r"^(?:previous|next) (?:article|post)\b|^(?:related|similar) (?:posts?|jobs?|articles?|opportunities)\b|^(?:articles?|offres?) similaires\b|^leave a (?:comment|reply)\b|^you may also like\b", re.I)
_ETIQUETTE = re.compile(r"[^:]{2,40}\s?:\s?.{1,70}")            # « Grade : NOA » : déjà dit en tête, ou sans intérêt ici
_CANDIDATER = re.compile(r"candidat|\bappl(?:y|ic)")


class _Blocs(HTMLParser):
    """La page en lignes : (est un titre, est un point de liste, texte)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lignes, self._t, self._gras, self._muet = [], [], 0, 0
        self._en_gras = self._en_tout = 0
        self._balise = ""

    def _vide(self):
        t = re.sub(r"\s+", " ", "".join(self._t)).strip(" \t•·▪◦*–—-")
        if t:
            gras = self._en_tout and self._en_gras >= 0.9 * self._en_tout
            self.lignes.append((self._balise in _TITRES or bool(gras), self._balise == "li", t))
        self._t, self._en_gras, self._en_tout = [], 0, 0

    def handle_starttag(self, tag, attrs):
        if tag in _MUETS:
            self._muet += 1
        elif tag in _BLOCS:
            self._vide()
            if tag != "br":
                self._balise = tag
        elif tag in _GRAS:
            self._gras += 1

    def handle_endtag(self, tag):
        if tag in _MUETS:
            self._muet = max(0, self._muet - 1)
        elif tag in _BLOCS:
            self._vide()
            self._balise = ""
        elif tag in _GRAS:
            self._gras = max(0, self._gras - 1)

    def handle_data(self, data):
        if self._muet:
            return
        self._t.append(data)
        n = len(data.strip())
        self._en_tout += n
        if self._gras:
            self._en_gras += n


def _lignes(html: str) -> list:
    p = _Blocs()
    p.feed(html)
    p.close()
    p._vide()
    return p.lignes


def _objets(brut):
    pile = [brut]
    while pile:
        x = pile.pop()
        if isinstance(x, dict):
            yield x
            pile.extend(v for v in x.values() if isinstance(v, (dict, list)))
        elif isinstance(x, list):
            pile.extend(x)


def annonce_decrite(html: str) -> dict:
    """L'annonce telle que le site la décrit aux moteurs de recherche (schema.org `JobPosting`) : sans menu. {} sinon."""
    for m in re.finditer(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html, re.S | re.I):
        try:
            lu = json.loads(m[1], strict=False)
        except (ValueError, RecursionError):
            continue
        for x in _objets(lu):
            if "JobPosting" in str(x.get("@type")):
                return x
    return {}


def _rubrique(titre: str) -> str:
    t = plie(titre).replace("’", "'").strip(" :.")
    return next((cle for cle, motif in _RUBRIQUES if motif.search(t)), "")


def _court(t: str) -> str:
    t = re.sub(r"^(?:Experience|Education|Skills|Languages?)(?=[A-Z][a-z])", "", t)          # « ExperienceMeet the criteria » : l'étiquette collée au texte
    return t if len(t) <= SIGNES else t[:SIGNES - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


# Ce qui écarte ou retient une candidature : le diplôme, les années, les langues, le permis. Ces lignes-là passent avant « avoir l'esprit d'équipe ».
_TITRE_NU = re.compile(r"(?:votre |le )?profil (?:du|de la|des|recherche|requis|demande|souhaite|ideal)\b|(?:qualifications?|requirements?|competences requises|exigences|criteres de selection)\s*:?$")
_DECISIF = re.compile(r"\b(?:degree|diplom\w*|licence|bachelor\w*|master\w*|bac|bts|dut|cap|bepc|cep|doctora\w*|ph\.?d|ingenieur|qualification|\d+ ?\+? ?(?:-|a|to)? ?\d* ?\)? (?:ans?|annees?|years?)|permis|driving licen[cs]e|"
                      r"langues?|languages?|fluen\w+|bilingu\w+|(?:parl|maitris)\w+ .{0,25}(?:francais|anglais)|nationalit\w+|nationals?|residents?)\b")


def _ranger(lignes: list) -> dict:
    out, ici = {}, ""
    for n, (titre, point, t) in enumerate(lignes):
        # « Profil du candidat », écrit sans gras ni deux-points, mais suivi d'une liste : c'est un titre.
        titre = titre or not point and bool(_TITRE_NU.match(plie(t))) and len(t) <= 60 and bool(lignes[n + 1:n + 2]) and lignes[n + 1][1]
        if _FIN.search(t):
            if out:                               # le même mot peut servir au menu, avant l'annonce
                break
            continue
        # « Missions : assurer la caisse » tient sur une ligne : le titre et la première phrase.
        tete, deux, suite = t.partition(":")
        if (titre and len(t) <= 90) or (deux and not suite.strip() and len(t) <= 90):
            ici = "" if _DECOR.search(t) else _rubrique(t)
            continue
        if deux and len(suite) > 20 and len(tete) <= 45 and (cle := _rubrique(tete)) and len(tete.split()) <= (3 if point and ici else 5):
            ici, t = cle, suite.strip()
        garde = out.setdefault(ici, []) if ici else None
        # « Qualités personnelles » entre deux listes, sans gras ni deux-points : un intertitre, pas une ligne du profil.
        if garde and not point and len(t) <= 60 and t[-1] not in ".;!" and lignes[n - 1][1] and lignes[n + 1:n + 2] and lignes[n + 1][1]:
            continue
        if garde is None or len(garde) >= (4 * LIGNES if ici == "profil" else LIGNES) or len(t) < 12 or _CONTACT.search(t) or _DECOR.search(t) or t in garde:
            continue
        if (ici in ("missions", "dossier") and _ETIQUETTE.fullmatch(t)) or (ici == "avantages" and _CANDIDATER.search(plie(t))):
            continue
        garde.append(_court(t))
    if len(profil := out.get("profil", [])) > LIGNES:
        decisives = [t for t in profil if _DECISIF.search(plie(t))][:LIGNES]
        out["profil"] = [*decisives, *(t for t in profil if t not in decisives)][:LIGNES]
    return {k: v for k, v in out.items() if v}


def tirer(html: str) -> list:
    """[{"nom", "lignes"}]. [] quand la page ne se lit pas (affichée par un script, barrière) ou ne nomme pas ses rubriques.

    La date de fin que le site donne aux moteurs n'est pas reprise : chez l'UNICEF, elle dépassait de onze semaines celle de l'annonce (28/12/2026)."""
    corps = str(annonce_decrite(html).get("description") or "")
    if corps and "<" not in corps:
        corps = unescape(corps)
    trouve = _ranger(_lignes(corps)) if len(corps) > 300 else {}
    if len(trouve) < 2:
        page = _ranger(_lignes(html))
        trouve = page if len(page) > len(trouve) else trouve
    return [{"nom": nom, "lignes": trouve[cle]} for cle, nom in NOMS.items() if trouve.get(cle)]
