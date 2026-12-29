"""Ce qui n'est ni un emploi, ni une bourse, ni une formation : bénévolat, échange, conférence, école d'été, concours, résidence…

Écrit le 29/12/2026, après vingt-huit demandes rejouées sur le vrai stock. « Je cherche du bénévolat » rendait des bourses
de master, « jeune fille au pair en Allemagne » une étude sur l'aéronautique, et « hackathon » n'atteignait même pas la
recherche. La cause était unique : une recherche ne connaissait que trois rayons, et ces annonces y sont rangées au hasard
de la source. Ici, c'est donc le TITRE de l'annonce qui dit ce qu'elle est, et la source n'est crue que pour les emplois.
"""
from __future__ import annotations
import re
from dataclasses import dataclass

import sources_officielles as so

_EMPLOIS = ("emploi", "stage", "ong")


@dataclass(frozen=True)
class Genre:
    nom: str                       # tel qu'on le dit à la personne
    demande: re.Pattern            # dans sa phrase, sans accents
    titre: re.Pattern              # dans le titre d'une annonce, sans accents
    etiquette: str                 # le type écrit au-dessus de l'annonce
    web: tuple                     # les mots à chercher, en français puis en anglais
    voisins: tuple = ()            # ce qu'on propose après, en disant que c'est à côté
    sauf: re.Pattern | None = None   # titres trompeurs : « crypto exchange », « residential »
    poste: re.Pattern | None = None  # rangée en emploi par la source, l'annonce est quand même de ce genre si le titre dit cela
    portails: tuple = ()           # (titre, adresse, pays ou "") : lus un par un le 29/12/2026


def _r(motif: str) -> re.Pattern:
    return re.compile(rf"\b(?:{motif})")


_ONU = ("Volontaires des Nations Unies, missions et inscription", "https://app.unv.org/", "")
_FV = ("France Volontaires, missions de volontariat international", "https://france-volontaires.org/", "")
_CONF = r"conference|conferences|summit|sommet|congress|congres|symposium|forum\b|youth (?:camp|assembly|gathering)|delegate"
_ECHANGE = r"exchange (?:program|student|visit|opportunit|fellowship|20\d\d)|(?:youth|cultural|student|faculty|undergraduate) exchange|echange\b|study tour|youth ambassadors"
_ETE = r"(?:summer|winter|spring|autumn) (?:school|academy|camp|institute|course|universit|program|scholar|student)|(?:ecole|universite) d'(?:ete|hiver)|summer (?:\w+ ){0,2}(?:school|program|camp|institute)"
_FAUX_ECHANGE = _r(r"crypto\w*|stock exchange|foreign exchange|fx\b|exchange server|blockchain|recruitment|consultant|online courses?|tutor")

GENRES = {g.nom: g for g in (
    Genre("service civique", _r(r"service civique"), _r(r"service civique|civic service"), "benevolat",
          ("service civique mission", "civic service volunteering"), ("bénévolat",),
          portails=(("Service Civique en France, missions pour les 16 à 25 ans", "https://www.service-civique.gouv.fr/", ""), _FV)),
    Genre("programme d'ambassadeurs", _r(r"ambassad(?:eur|rice)s?\b(?! de france)"), _r(r"ambassadors?\b|ambassad(?:eur|rice)s?\b"), "benevolat",
          ("programme ambassadeur jeunes", "youth ambassador program"), ("bénévolat",), poste=_r(r"youth ambassadors? program")),
    Genre("mentorat", _r(r"mentor(?:at|ing|e|es|s)?\b"), _r(r"mentor(?:s|at|ing|ship)?\b"), "benevolat",
          ("programme de mentorat", "mentorship program volunteer mentor"), ("bénévolat",)),
    Genre("bénévolat", _r(r"benevol\w*|volontaria\w*|volunt(?:eer|ari)\w*|corps europeen de solidarite|engagement (?:citoyen|associatif)|"
                          r"(?:etre|devenir|comme|missions? d[e']|des?|les)\s+volontaires?\b|volontaires? (?:de l'onu|international\w*|des nations)"),
          _r(r"benevol\w*|volunteer\w*|volontaires?\b|volontariat|unv\b|solidarity corps|vsi\b"), "benevolat",
          ("volontariat international mission", "volunteer program"), ("programme d'ambassadeurs",),
          sauf=_r(r"depart volontaire|volunteer (?:coordinator|manager)|talent acquisition"), poste=_r(r"unv\b|volunteer\b|volontaire"), portails=(_ONU, _FV)),
    Genre("au pair", _r(r"(?:jeunes? (?:fille|homme|personne)s? )?au[ -]pair\b"), _r(r"au[ -]pair\b"), "echange", ("jeune au pair", "au pair"),
          poste=_r(r"au[ -]pair"),
          portails=(("Jeune au pair en France, les règles officielles", "https://www.service-public.gouv.fr/particuliers/vosdroits/F13348", "fr"),)),
    Genre("école d'été", _r(r"(?:ecoles?|universites?|cours|camps?|programmes?) d'(?:ete|hiver)\b|(?:summer|winter) (?:school|camp|program)\w*"), _r(_ETE), "formation",
          ("école d'été université", "summer school"), poste=_r(r"summer school|summer (?:student|research) program"), sauf=_r(r"intern\b"),
          portails=(("Summer Schools in Europe, catalogue des écoles d'été", "https://www.summerschoolsineurope.eu/", ""),)),
    Genre("travail saisonnier", _r(r"(?:jobs?|travail|travaux|emplois?|boulots?) d'ete\b|saisonni\w+|summer jobs?\b|seasonal\b"),
          _r(r"seasonal|saisonni\w+|summer job|job d'ete|vendang\w+|cueillette|fruit pick\w*|harvest worker"), "emploi",
          ("travail saisonnier offre", "seasonal worker job"), poste=_r(r""), sauf=_r(r"tax\b")),
    Genre("conférence", _r(r"conferences?\b|sommets?\b|summits?\b|congres\b|symposiums?\b|forums?\b"), _r(_CONF), "echange",
          ("conférence internationale jeunes prise en charge", "youth conference fully funded"), ("programme d'échange",), sauf=_FAUX_ECHANGE),
    Genre("programme d'échange", _r(r"(?:programmes?|sejours?) d'echanges?|echanges? (?:culturel|international|universitaire|scolaire|de jeunes)\w*|exchange programs?|"
                                    r"mobilite (?:des |de )?jeunes"), _r(_ECHANGE), "echange",
          ("programme d'échange jeunes", "exchange program fully funded"), ("conférence", "école d'été"), poste=_r(r"youth ambassadors? program"), sauf=_FAUX_ECHANGE,
          portails=(("Erasmus+, échanges de l'Union européenne", "https://erasmus-plus.ec.europa.eu/", ""),)),
    Genre("voyage pris en charge", _r(r"opportunites? (?:de |pour )?voyag\w+|voyag\w+ (?:avec|grace a) un programme|programmes? (?:de |pour )voyag\w+|"
                                      r"voyag\w+.{0,25}(?:tout paye|finance|pris en charge)"), _r(f"{_CONF}|{_ECHANGE}|{_ETE}"), "echange",
          ("programme international jeunes voyage pris en charge", "fully funded exchange conference summer school"), sauf=_FAUX_ECHANGE,
          portails=(("Erasmus+, échanges de l'Union européenne", "https://erasmus-plus.ec.europa.eu/", ""),)),
    Genre("hackathon", _r(r"hackathons?\b|hack days?\b"), _r(r"hackathons?\b"), "concours", ("hackathon", "hackathon"), ("concours",),
          portails=(("Zindi, défis de données ouverts aux Africains", "https://zindi.world/competitions", ""),)),
    # « Concours » seul veut dire fonction publique : ce sont les gendarmes et les enseignants qu'on cherche alors.
    Genre("concours", _r(r"concours (?=(?:(?:pour|de|des|d') ?)?(?:(?:les?|jeunes?) )*(?:entrepreneur|innovat|ecriture|nouvelles|litteraire|photo|essai|dessin|art|eloquence|start|plaidoyer|video|invention|poesie|robotique))|"
                         r"competitions?\b|olympiades?\b|challenges?\b"),
          _r(r"competition|contest|challenge|hackathon|prizes?\b|prix\b|awards?\b|olympiad\w*|concours (?!de recrutement)"), "concours",
          ("concours jeunes prix à gagner", "youth competition prize"),
          sauf=_r(r"scholarships?|fonction publique|recrutement|tutor|consultant|course|undergraduate|ambassador")),
    Genre("résidence d'artiste", _r(r"residences? (?:d')?(?:artist\w*|ecriture|creation|musical\w*)"), _r(r"residenc(?:y|ies|e|es)\b"), "echange",
          ("résidence d'artiste appel", "artist residency open call"), sauf=_r(r"residential|medical|presidence|liaison|luxury"),
          portails=(("Res Artis, réseau mondial des résidences", "https://resartis.org/", ""), ("TransArtists, résidences par pays", "https://www.transartists.org/en", ""))),
)}

# Ces mots accompagnent la demande sans rien dire du sujet : « devenir jeune ambassadeur », « un programme culturel ».
_VIDES = re.compile(r"\b(?:culturels?|internationa(?:l|le|ux|les)|jeunes?|jeunesse|programmes?|missions?|devenir|etre|onu|nations?|unies|participer|"
                    r"prochains?|bientot|existe|voyag\w+|organis\w+|tout|paye\w*|finance\w*|pris|charge|artist\w+|entierement|totalement|integralement|benevoles?|volontaires?|en ligne|aller|assister|cherche\w*)\b")
_RACONTE = re.compile(r"\bj'(?:ai|etais)\b|\bje (?:suis|fais) (?:deja |un |une |du )?(?:benevol|volontaire|mentor|ambassad)|\bmon (?:benevolat|volontariat|mentor)\b|"
                      r"\bc'est quoi\b|\bqu'est-ce\b|\bque veut dire\b|\bvisa\b|\blettre\b|\bcv\b|\bprepar\w+|\bpourquoi\b")
_CHERCHE = re.compile(r"\b(?:cherche|trouve|veu[xt]|voudrais|voulons|aimerais|besoin|propose|montre|donne|participer|postuler|devenir|existe|y a|avez|as-tu|interesse\w*)\b")


def lire(phrase: str) -> Genre | None:
    """Le genre que cette phrase nomme, None quand elle parle d'emploi, d'études ou d'autre chose."""
    p = so.plie(phrase).replace("’", "'")
    return next((g for g in GENRES.values() if g.demande.search(p)), None)


def demande(phrase: str) -> bool:
    """La personne en CHERCHE un. « J'ai fait du bénévolat » raconte, « c'est quoi le service civique » veut une explication."""
    p = so.plie(phrase).replace("’", "'")
    return bool(lire(phrase) and not _RACONTE.search(p) and (_CHERCHE.search(p) or len(p.split()) <= 7))


def sujet(phrase: str, genre: Genre) -> str:
    """Ce qui reste une fois le genre retiré : « volontariat dans la santé » laisse « santé »."""
    return re.sub(r"\s+", " ", _VIDES.sub(" ", genre.demande.sub(" ", so.plie(phrase).replace("’", "'")))).strip()


def est(genre: Genre, titre: str, type_source: str = "") -> bool:
    t = so.plie(titre)
    return bool(genre.titre.search(t) and not (genre.sauf and genre.sauf.search(t))
                and (type_source not in _EMPLOIS or (genre.poste and genre.poste.search(t))))


def voisin(genre: Genre, titre: str, type_source: str = "") -> bool:
    return any(est(GENRES[v], titre, type_source) for v in genre.voisins)


def portails(genre: Genre, vises=()) -> list:
    return [{"titre": t, "url": u} for t, u, iso in genre.portails if not iso or not vises or iso in vises]
