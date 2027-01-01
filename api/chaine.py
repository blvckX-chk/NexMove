"""La chaîne WhatsApp : quelle offre, à quelle heure, et comment la présenter (v5.11).

Module PUR (aucun réseau, aucune base) : `main.py` lit les offres, prévient l'administrateur et note ce qui est parti.

POURQUOI (demandes du Propriétaire, 01/01/2027). Chaque matin, toutes les nouvelles offres partaient d'un coup, en titres bruts. Puis il a
demandé « 7 messages par jour, partager à différentes heures », « dis ce qui est requis pour le poste » et « tri les meilleures offres, on peut
pas tout y mettre ». Ici :
  · une offre par message, sept messages par jour sur la chaîne, rubriques comprises (`PROGRAMME`) ;
  · une fiche dit le poste, le lieu, ce qui est requis, la date limite et le lien ;
  · une offre dont on ne sait pas ce qu'elle demande ne passe pas devant une offre qui le dit (`retenir`) ;
  · une offre déjà passée ne revient pas, même reprise par un autre site ;
  · ce que l'annonce ne dit pas, la fiche ne le dit pas : rien n'est deviné.
Le reste est sur la page `/offres`, qui les a toutes, et chaque message y renvoie.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import offres_publiques as op
import pertinence
import reseaux
import sources_officielles as so
from dates import _date_ecrite

CANDIDATES = 24            # annonces lues pour en garder une
_MUETTES = 5               # dont celles que nous n'avons pas le droit de lire et dont le titre ne dit rien d'autre que le poste
_AGE_MAX = 21              # jours : sans date limite, une annonce plus ancienne est plus probablement pourvue qu'ouverte
_DELAI = 2                 # jours : fermer demain, c'est trop court pour préparer un dossier
_RETARD = 2                # heures : après un redémarrage, on envoie encore

# Les thèmes, par jour de semaine et par heure du Bénin. Quand une rubrique part sur la chaîne à 7 h (`reseaux.OU`), elle compte pour un des sept.
_JOURNEE = {7: "pres", 9: "pres", 11: "debuter", 13: "pres", 16: "ailleurs", 18: "etudes", 20: "pres"}
_CE_JOUR_LA = {"mercredi": {13: "etudes"}, "samedi": {9: "debuter"}, "dimanche": {7: "etudes", 13: "etudes"}}
PROGRAMME = {nom: {h: t for h, t in {**_JOURNEE, **_CE_JOUR_LA.get(nom, {})}.items() if h != reseaux.MOMENT_CHAINE or "chaine" not in reseaux.OU.get(nom, ())}
             for nom in reseaux.NOMS}
SECOURS = {"pres": ("ailleurs",), "debuter": ("pres", "ailleurs"), "ailleurs": ("pres",), "etudes": ("pres",)}       # rien de bon à cette heure : le thème suivant
NOMS = {"pres": "un emploi au Bénin", "etudes": "une bourse ou une formation", "ailleurs": "un emploi ailleurs en Afrique", "debuter": "un stage ou un premier emploi"}
_DEMANDES = (("etudes", r"bourse|formation|etude|financement"), ("ailleurs", r"ailleurs|afrique|togo|ivoire|international|etranger"), ("debuter", r"stage|diplome|debut"))


def creneau(ici: datetime) -> tuple | None:
    """(heure, thème) du message à publier maintenant, None entre deux. `ici` : heure du Bénin."""
    jour = PROGRAMME.get(reseaux.NOMS[ici.weekday()], {})
    return next(((h, t) for h, t in jour.items() if h <= ici.hour < h + _RETARD), None)


# WhatsApp coupe les notifications d'une chaîne dès qu'on la suit (faq.whatsapp.com/549900560675125, lu le 01/01/2027). Une chaîne ne sait pas encore épingler un message :
# celui-ci revient donc le 1er de chaque mois, à la place d'une offre, pour ceux qui viennent d'arriver.
CLOCHE = ("🔔 *Une seule chose à faire ici : active la cloche*\n\n"
          "Quand tu suis une chaîne, WhatsApp coupe ses notifications. Les offres arrivent, et ton téléphone ne te dit rien.\n\n"
          "Ouvre la chaîne et touche la cloche barrée, en haut. Quand elle n'est plus barrée, c'est bon.\n\n"
          "Sept offres par jour, c'est trop pour toi ? Laisse-la barrée et passe le soir. Elles t'attendent ici.")
_HEURE_DE_LA_CLOCHE = 11


def cest_la_cloche(ici: datetime, heure: int) -> bool:
    return ici.day == 1 and heure == _HEURE_DE_LA_CLOCHE


def semaine() -> str:
    """Le calendrier de la chaîne, pour l'administrateur : rubriques et offres, dans l'ordre où elles sortent."""
    lignes = []
    for nom in reseaux.NOMS:
        prevus = [(h, NOMS[t]) for h, t in PROGRAMME.get(nom, {}).items()]
        if "chaine" in reseaux.OU.get(nom, ()):
            prevus.insert(0, (reseaux.MOMENT_CHAINE, reseaux.SUJETS[nom]))
        lignes.append(f"• *{nom.capitalize()}* : " + (" · ".join(f"{h} h, {quoi}" for h, quoi in prevus)))
    return "📢 *La chaîne WhatsApp, sept messages par jour*\n\n" + "\n".join(lignes) + "\n\nChaque texte t'arrive sur Telegram à l'heure de le poster. Le 1er du mois, celui de 11 h rappelle la cloche (`/chaine cloche`)."


def theme_demande(texte: str) -> str:
    """« /chaine bourses » : le thème voulu. Rien de dit : les emplois près d'ici."""
    t = so.plie(texte)
    return next((nom for nom, motif in _DEMANDES if re.search(motif, t)), "pres")


# ── 1. Le titre d'une annonce, en poste et en employeur ─────────────────────────────────────

# « recherche » n'annonce un recrutement que devant un article ou un nombre : « Assistant de recherche » est un métier.
_RECRUTE = re.compile(r"^(?P<qui>.{2,90}?)\s+(?:recrute(?:nt)?|recherche(?:nt)?(?=\s+(?:une?|des|\d|\())|(?:is|are) hiring|ouvre un recrutement)\b\s*:?\s*(?P<quoi>.*)$", re.I)
_ENTETE = re.compile(r"^(?:offres? (?:de recrutement|d['’]emploi|de stage)|avis de (?:recrutement|vacance de poste)|recrutement(?: urgent)?|urgent)\s*(?::|[-–—]\s)\s*|^recrutement(?: urgent)? (?:de |d['’])", re.I)
_ARTICLE = re.compile(r"^(?:pour\s+)?(?:(?:une?\s?\(e\)|une?[.·]e|une?|des|les?|la)\s+|l['’])?(?:\(0?1\)\s*)?", re.I)
_NOMBRE_ECRIT = re.compile(r"^(?:deux|trois|quatre|cinq|six|sept|huit|neuf|dix|[a-z-]{4,12})\s+\((\d{1,2})\)\s*", re.I)
# Ce qui compte des postes sans en nommer un seul : on ne saurait pas s'il faut cliquer. Ces mots ôtés, il ne reste rien.
_SANS_METIER = re.compile(r"\([^)]*\)?|\b(?:\d+|plusieurs|divers\w*|nombreux|postes?|personnes?|profils?|types?|agents?|collaborateurs?|responsables?|candidats?|talents?|positions?|vacan\w+|stagiaires?|recherchee?s?|"
                          r"ouverts?|pourvoir|professionnels?|domaines?|recrutements?|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|de|du|des|d|la|le|les|l|a|au|aux|en|dans|pour|et|ses|son|sa|espace|umoa|uemoa|guinee|jobs?|vacanc\w+|jeunes|filles|femmes|suivants?|conakry|"
                          r"togo|benin|base[es]*)\b|[^a-z]")
_POSTES_ENTRE_PARENTHESES = re.compile(r"^\d+\s+postes?\s*\((?P<postes>[^)]{8,})(?:\)|$)", re.I)
_LE = re.compile(r"^(?:(?:le|la|les)\s+|l['’])", re.I)           # « Une pharmacie » garde son article : l'employeur ne se nomme pas, et cela se voit
_DESSINS = re.compile("[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+")            # « Operations Expert 🇨🇮 »
_REFERENCE = re.compile(r"\s*[-–]\s*\d{4,}\s?-\s?\w+\b")
_RESTE_DE_LIEU = re.compile(r"\b(?:republi(?:c|que)|base[e]?|du|de|la|le|en|au|a|et|region|ville|centre|nord|sud)\b|[^a-z]")
_FIN_DE_LIEU = re.compile(r"(?:\s*[–—|,]\s*|\s+-\s*|\s*-\s+|\s*\()(?P<lieu>[^–—|,()]{2,40})\)?\s*$")
_A_LIEU = re.compile(r"\s+(?:bas[ée]e?s?(?:\(e\))?\s+)?(?:à|au|en|in)\s+(?P<lieu>[A-ZÉ][\w'’ -]{2,40})$")
_LIEU_NU = re.compile(r"(?<!\b(?:du|de|au|en|la|le|of|in|to))(?<!\b(?:des|aux|for|the))\s+(?P<lieu>[\w'’-]{3,})$", re.I)       # « officer 10 months cotonou benin »
_EN_FRANCAIS = {"WFP": "PAM", "UNDP": "PNUD", "UNHCR": "HCR", "WHO": "OMS", "IOM": "OIM", "ILO": "OIT", "FNUAP (ONU)": "FNUAP"}


def _que_le_lieu(t: str, villes: list) -> bool:
    plie = so.plie(t)
    return plie in villes or bool(so.pays_dans(t, phrase=False)) and not _RESTE_DE_LIEU.sub("", so._RE_LIEUX.sub(" ", plie))


def _sans_lieu(t: str, villes: list) -> str:
    """« Area Business Manager, Ketou » → « Area Business Manager » : le lieu a sa ligne. `villes` : celles de l'offre, sans accents."""
    for _ in range(4):
        m = next((m for motif in (_FIN_DE_LIEU, _A_LIEU, _LIEU_NU) if (m := motif.search(t)) and m.start() >= 4 and _que_le_lieu(m["lieu"], villes)), None)
        if not m:
            return t
        t = t[:m.start()].rstrip(" ,;:-–—(")
    return t


def _vague(quoi: str) -> bool:
    plie = so.plie(quoi)
    return plie.startswith("recrutement") or not _SANS_METIER.sub("", so._RE_LIEUX.sub(" ", plie))


def poste(o: dict) -> tuple:
    """(intitulé du poste, employeur). L'intitulé est vide quand le titre n'en nomme aucun : « Orabank Bénin recrute »."""
    quoi, qui = _DESSINS.sub("", str(o["titre"])).strip(), str(o.get("organisme") or "").strip()
    emploi = o["type"] in op._POSTES
    if emploi:
        if (m := re.match(r"([^:]{3,30}) : (?=\S)", quoi)) and _que_le_lieu(m[1], []):
            quoi = quoi[m.end():]                              # « Congo : la société X recrute une caissière »
        if so.plie(qui) in ("", "myjobmag") and (m := re.match(r"(.{4,}?)\s+at\s+(?:the\s+)?([A-Z].+)$", quoi)) and not _RECRUTE.match(quoi):
            quoi, qui = m[1], m[2]                             # « Accountant at Hydropet Oil Services Limited »
        if m := _RECRUTE.match(quoi):
            quoi, qui = m["quoi"].strip(), qui or _LE.sub("", m["qui"].strip())
            debut = " ".join(re.sub(r"^Groupe\s+|\s*\(.*", "", qui).split()[:2])
            if ailleurs := debut and re.search(r"[\s,–-]+(?:Groupe\s+)?" + re.escape(debut) + r"(?!\w)", quoi[6:], re.I):
                quoi = quoi[:6 + ailleurs.start()]           # « recrute 320 jeunes filles RIFONGA-Bénin… » : la suite recommence l'annonce
        quoi = _ENTETE.sub("", re.sub(r"\s+(?:Location|Lieu)\s*:.*$", "", quoi))
        quoi = _ARTICLE.sub("", _NOMBRE_ECRIT.sub(r"\1 ", quoi), count=1).strip()
        if m := _POSTES_ENTRE_PARENTHESES.match(quoi):
            quoi = m["postes"]
        quoi = re.sub(r"(?<=\w) \((e|ne|rice|trice|se)\)", r"(\1)", _REFERENCE.sub("", quoi))
        quoi = re.sub(r"^(?:pour )?(?:les )?postes suivants\s*:\s*", "", quoi, flags=re.I)
        quoi = re.sub(r"(,| et| ou) (?:des|une?) (?=\w)", r"\1 ", quoi)          # « des serveurs et des barmans » → « Serveurs et barmans »
    villes, entier = [so.plie(op.VILLES[v][1]) for v in o["villes"]], quoi.rstrip("…")
    court = _sans_lieu(entier, villes)
    quoi = re.sub(r"^0(\d)\b", r"\1", court if court != entier else quoi).strip(" .:;,-–—")
    if emploi and _vague(quoi):
        return "", qui
    return quoi[:1].upper() + quoi[1:], _EN_FRANCAIS.get(qui, qui[:1].upper() + qui[1:])


# ── 2. Ce qu'il faut savoir avant de cliquer ────────────────────────────────────────────────

_CHIFFRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
             "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_ANS = re.compile(rf"\b(\d{{1,2}}|{'|'.join(_CHIFFRES)})\b\)?\s*\+?\s*(?:\(\d+\)\s*)?(?:or more\s+|ou plus\s+)?(?:ans|annees?|years?|yrs)\b")
# « 1 to 3 years » : un an suffit. « (studies completed within two years) » : des études, pas un métier.
_FOURCHETTE = re.compile(r"\b(\d{1,2})\s*(?:-|–|to|a|ou|or)\s*\d{1,2}(?=\s*\+?\s*(?:ans|annees?|years?|yrs)\b)")
_ANNEES_DETUDES = re.compile(r"\bundergraduate|\brecent[- ]graduate|\byears? of (?:\w+ )?stud|\bstudies completed|\bans d.etudes?\b")
_AU_PLUS = re.compile(r"\bmaxim\w+ (?:of |de )?\w+ (?:years?|ans)|\bans (?:au )?maxim|\bat most \w+ years?|\bau plus \w+ ans")
_EXPERIENCE = re.compile(r"\bexperien|\byears? with\b")
_DEBUTANT = re.compile(r"\bdebutante?s?(?:\(e\)s?)? (?:accept|bienvenu)|\b(?:sans|aucune) experience (?:n.est )?(?:requise|exigee|demandee|necessaire)?|\bno (?:prior )?experience (?:is )?(?:required|needed|necessary)")
_UN_PLUS = re.compile(r"\b(?:un plus|un atout|atouts?|souhaite|souhaitable|apprecie|serait|preferred|preferably|advantage|an asset(?! manag)|desirable)\b")
# Du moins élevé au plus élevé. L'annonce qui dit « Licence ou Master » s'ouvre à qui a la Licence.
_NIVEAUX = (("CEP", r"\bcep\b"), ("BEPC", r"\bbepc\b|\bbrevet d.etudes du premier cycle"), ("CAP", r"\bcap\b(?= |,|$|/)(?! de| sur)|\bbep\b"),
            ("Bac", r"\bbac(?:calaureat)?\b(?! ?\+)|\bhigh school\b|\bsecondary (?:education|school)"), ("Bac+2", r"\bbac ?\+ ?2|\bbts\b|\bdut\b|\bdeug\b"),
            ("Licence", r"\bbac ?\+ ?3|(?<!driving )(?<!driver.s )(?<!drivers )(?<!valid )(?<!current )(?<!practising )(?<!practicing )\blicences?\b(?! (?:logicie|to |plate|agreement))|\bbachelor|\bfirst (?:level )?(?:university )?degree"), ("Bac+4", r"\bbac ?\+ ?4|\bmaitrise (?:en|de) (?:droit|gestion|sciences)"),
            ("Master", r"\bbac ?\+ ?5|(?<!you )(?<!to )\bmaster(?:s|.s)?\b(?! (?:trainers?|data|the|key|plan|class|of ceremon))|\badvanced (?:university )?degree|\bdiplome d.ingenieur|\bdess\b|\bdea\b"), ("Doctorat", r"\bdoctorat|\bph\.?d\b"),
            (_UNIVERSITAIRE := "universitaire", r"\bdegree\b(?! of)|\bhigher diploma|\b(?:formation|diplome) (?:universitaire|superieure?)"))
# « Bachelor's degree or Higher Diploma », « licence ou diplôme équivalent » : la licence n'est pas le seul chemin.
_OU_EQUIVALENT = re.compile(r"\bdiploma\b.{0,12}\bor\b.{0,25}(?:bachelor|degree)|(?:bachelor|degree|licence)\S*.{0,25}\b(?:or|ou)\b.{0,20}(?:diploma|equivalent)")
# « 2 years with a bachelor's or 3 years with secondary school » : l'expérience va avec le diplôme, on garde la paire du diplôme le plus bas.
# Dix-sept ans d'expérience à la place de la licence : ce chemin-là n'aide personne, on dit l'autre.
_PAIRE = re.compile(r"(\d{1,2})\+? years? with (?:an? )?(secondary|high school|bachelor|master)")
_ORDRE_PAIRE = {"secondary": (0, "Bac"), "high school": (0, "Bac"), "bachelor": (1, "Licence"), "master": (2, "Master")}
_CONTRATS = (("CDI", r"\bcdi\b|\bcontrat a duree indeterminee"), ("CDD", r"\bcdd\b|\bcontrat a duree determinee|\bfixed[- ]term"), ("Consultance", r"\bconsultan(?:cy|ce)\b"),
             ("Temps partiel", r"\btemps partiel|\bpart[- ]time"))
_CONCOURS = re.compile(r"\b(?:prix|prizes?|awards?|concours|competition|challenge|hackathon|contest)\b")
_TOUT_PAYE = re.compile(r"\b(?:fully[- ]funded|entierement finance\w*|financement (?:complet|integral))\b")
_DU_PAYS = re.compile(r"\b(?:open to|ouvert aux?|reserve aux?|for)\s+(?:nationals|ressortissants)(?P<res>\s+(?:and|et)\s+(?:legal )?(?:permanent )?residents?)?\b(?! of all)")


def _lignes(rubriques: list, noms: tuple = ()) -> list:
    return [so.plie(x) for r in rubriques or [] if not noms or r.get("nom") in noms for x in (r.get("lignes") or [r.get("texte")]) if x]


def genre(o: dict) -> str:
    """Bourse, formation, concours… Un prix se gagne, une bourse se demande : les deux se rangeaient sous « Bourse »."""
    return "Concours" if o["type"] not in op._POSTES and _CONCOURS.search(so.plie(o["titre"])) else o["genre"]


def _langue(o: dict, rubriques: list | None) -> str:
    """Le texte de l'annonce l'emporte sur son titre : « Programme Associate » est souvent rédigé en français. Notre traduction ne compte pas."""
    return pertinence.langue_du_titre(" ".join(_lignes([r for r in rubriques or [] if not r.get("traduit")]))) or pertinence.langue_du_titre(o["titre"])


_OU_LE_PROFIL = ("Profil demandé", "Profil recherché", "En bref")          # le second nom vient des annonces déposées chez nous
_PERMIS = re.compile(r"\bpermis (?:de conduire|[a-e]\b|moto|poids)|\bdriv(?:ing|er.?s?) licen[cs]e")
_AGE = re.compile(r"\b(?:aged?|ages?|between|entre)\s*:?\s*(1[5-9]|[2-5]\d)\s*(?:-|–|and|to|et|a)\s*([2-6]\d)\b(?!\s*%)")
_LANGUES = (("français", r"\bfrench\b|\bfrancais"), ("anglais", r"\benglish\b|\banglais"), ("portugais", r"\bportuguese\b|\bportugais"), ("espagnol", r"\bspanish\b|\bespagnol"), ("arabe", r"\barabic\b|\barabe\b"),
            ("une langue locale", r"\blocal (?:national )?languages?\b|\blangues? locales?\b"))
_OUTILS = (("Excel", r"\bexcel\b"), ("Word", r"\bms word\b|\bword\b"), ("PowerPoint", r"\bpower ?point\b"), ("Power BI", r"\bpower ?bi\b"), ("SAP", r"\bsap\b"), ("Sage", r"\bsage (?:saari|100|compta)|\blogiciel sage\b"),
           ("Python", r"\bpython\b"), ("SQL", r"\bsql\b"), ("AutoCAD", r"\bautocad\b"), ("Photoshop", r"\bphotoshop\b"), ("QuickBooks", r"\bquickbooks\b"))
_EN_FRANCAIS_ICI = re.compile(r"[éèêàâçùôî]|\b(?:ans|avoir|etre|bonnes?|dans|pour|avec|une?|des|du|et)\b", re.I)
_QUALITE = re.compile(r"\b(?:esprit|rigueur|rigoureu\w+|dynami\w+|motiv\w+|passion\w*|sens (?:de|du|des)|autonom\w+|ponctu\w+|integr\w+|capacite a|aisance|leader\w*|organise\w*|disponib\w+|flexib\w+|team player)\b")


def _exige(o: dict, rubriques: list | None) -> tuple:
    """(ce que le profil demande, ce que l'annonce dit). Un « atout » n'est pas une exigence."""
    profil = _lignes(rubriques, _OU_LE_PROFIL)
    return [x for x in profil if not _UN_PLUS.search(x)], profil


def faits(o: dict, rubriques: list | None = None) -> dict:
    """Ce que l'annonce demande, en données : niveau, ans, debutant, sans_diplome, contrat, langues, permis, outils, age. Rien de déduit du métier."""
    titre, emploi = so.plie(o["titre"]), o["type"] in op._POSTES
    exige, profil = _exige(o, rubriques)
    tout = (titre, *_lignes(rubriques))
    paires = sorted((int(m[1]) > 10, *_ORDRE_PAIRE[m[2]], int(m[1])) for x in exige for m in _PAIRE.finditer(x)) if emploi else []
    niveau = paires[0][2] if paires else next((nom for nom, motif in _NIVEAUX if any(re.search(motif, x) for x in (*(exige if emploi else ()), titre))), "") or o.get("niveau", "")
    out = {"niveau": niveau, "equivalent": any(_OU_EQUIVALENT.search(x) for x in exige), "sans_diplome": bool(emploi and not niveau and o["sans_diplome"] and any(op._SANS_DIPLOME.search(x) for x in tout))}
    if age := next((m for x in (*exige, titre) for m in [_AGE.search(x)] if m), None):
        out["age"] = (int(age[1]), int(age[2]))
    if not emploi:
        return {**out, "finance": bool(_TOUT_PAYE.search(titre))}
    # Le plus long des délais demandés : « 7 ans, dont 3 à un poste identique » ne se résume pas à trois. « Deux ans au maximum » est une autre demande.
    annees = [(bool(_AU_PLUS.search(x)), _CHIFFRES.get(m[1]) or int(m[1])) for x in (_FOURCHETTE.sub(r"\1", x) for x in exige) if _EXPERIENCE.search(x) and not _ANNEES_DETUDES.search(x) for m in [_ANS.search(x)] if m]
    ans = paires[0][3] if paires else max((a for plafond, a in annees if a <= 15 and not plafond), default=0)
    au_plus = 0 if ans else max((a for plafond, a in annees if plafond), default=0)
    contrat = {"stage": "Stage", "alternance": "Alternance", "benevolat": "Bénévolat"}.get(o["type"]) or next((nom for nom, motif in _CONTRATS if any(re.search(motif, x) for x in tout)), "")
    sues = [x for x in exige if re.search(r"fluen|langue|language|bilingu|parle|speak|maitris|proficien|command|written|francais|french", x)]
    return {**out, "ans": ans, "au_plus": au_plus, "contrat": contrat, "debutant": not ans and any(_DEBUTANT.search(x) for x in (*profil, titre)), "experience": not ans and bool(re.search(r"\bexperimente|\bexperienced\b", titre)),
            "langues": [nom for nom, motif in _LANGUES if any(re.search(motif, x) for x in sues)], "permis": any(_PERMIS.search(x) for x in (*exige, titre)),
            "outils": [nom for nom, motif in _OUTILS if any(re.search(motif, x) for x in exige)]}


_SUJETS_DUNE_LIGNE = (("niveau", "|".join(motif for _, motif in _NIVEAUX) + r"|\bdiplome|\bdegree"), ("ans", _ANS.pattern + r"|\bexperience"), ("langues", "|".join(motif for _, motif in _LANGUES)), ("permis", _PERMIS.pattern),
                      ("outils", "|".join(motif for _, motif in _OUTILS) + r"|\blogiciel|\binformatique"))


def _au_propre(t: str) -> str:
    """« (02) ans minimum d'expérience ; » → « 2 ans minimum d'expérience ». Une ligne trop longue s'arrête à une virgule, pas au milieu d'une idée."""
    t = re.sub(r"[,\s]*\.{3,}(?=\))", "…", re.sub(r"\s+", " ", t)).strip(" \t;,.-–—•·")
    t = re.sub(r"^\(0?(\d{1,2})\)\s*(?=an)", r"\1 ", t)
    t = re.sub(r"^Vous (?:avez|justifiez d['’e])\s*", "", t)
    court = op._court(t[:1].upper() + t[1:], 140)
    if court.endswith("…") and (coupe := max(court.rfind(x) for x in (", ", "; ", ". ", " ("))) >= 50:
        return court[:coupe]
    return court


TRADUIRE = ("Traduis en français ces exigences d'une annonce, une par ligne, dans le même ordre. Traduis seulement : n'ajoute rien, n'explique rien, garde les chiffres, les noms propres et les noms "
            "de logiciels. « Bachelor's degree » se dit « licence », « Master's degree » « master ». Une ligne courte par exigence, sans tiret ni numéro.")


def a_traduire(o: dict, rubriques: list | None) -> list:
    """Les lignes du profil qu'une annonce en anglais donne, les plus utiles d'abord : trois au plus. [] quand elle est en français."""
    if _langue(o, rubriques) != "en" or _mots_de_lannonce(rubriques):
        return []
    lues = [x for r in rubriques or [] if r.get("nom") in _OU_LE_PROFIL[:2] for x in r.get("lignes") or []]
    utiles = [x for x in lues if len(x) >= 12 and not _UN_PLUS.search(so.plie(x)) and any(re.search(motif, so.plie(x)) for _, motif in _SUJETS_DUNE_LIGNE)]
    return [x.rstrip("…").strip() for x in utiles[:3]]


def traduites(anglaises: list, reponse: str) -> list:
    """La traduction, si elle dit la même chose : autant de lignes, les mêmes chiffres, en français. [] sinon, et la fiche garde ses faits."""
    lignes = [re.sub(r"^\s*(?:[-•*]|\d+[.)])\s+", "", x).strip() for x in str(reponse or "").strip().splitlines() if x.strip()]
    def chiffres(t): return sorted(re.findall(r"\d+", t))
    bonnes = len(lignes) == len(anglaises) and all(8 <= len(f) <= 2 * len(a) + 20 and chiffres(a) == chiffres(f) and _EN_FRANCAIS_ICI.search(f) and pertinence.langue_du_titre(f) != "en"
                                                   for a, f in zip(anglaises, lignes, strict=True))
    return lignes if bonnes else []


def en_francais(rubriques: list, lignes: list) -> list:
    """Les mêmes rubriques, avec le profil traduit à la place du sien. Les lignes anglaises restent derrière : les faits s'y lisent."""
    return [{"nom": _OU_LE_PROFIL[0], "lignes": lignes, "traduit": True}, *rubriques] if lignes else rubriques


def _mots_de_lannonce(rubriques: list | None) -> list:
    """Jusqu'à trois lignes du profil, telles que l'annonce les écrit : [(sujets, ligne)]. En français seulement : le reste passe par `faits`."""
    lues = [x for r in rubriques or [] if r.get("nom") in _OU_LE_PROFIL[:2] for x in (r.get("lignes") or re.split(r"\s*[;\n]\s*", r.get("texte") or ""))]
    lues = [(x, so.plie(x)) for x in lues if len(x) >= 12]
    lues = [({nom for nom, motif in _SUJETS_DUNE_LIGNE if re.search(motif, p)}, x) for x, p in lues
            if not _UN_PLUS.search(p) and not _QUALITE.search(p) and (pertinence.langue_du_titre(x) or ("fr" if _EN_FRANCAIS_ICI.search(x) else "")) == "fr"]
    lues.sort(key=lambda a: 0 if {"niveau", "ans"} & a[0] else 1 if a[0] else 2)
    return [(sujets, _au_propre(x)) for sujets, x in lues[:3]]


_DEGRES = (("Licence", r"\bundergraduates?\b"), ("après la licence", r"\b(?:post)?graduates?\b(?! programme)"), ("chercheurs", r"\bresearchers?\b|\bvisiting chair\b"), ("journalistes", r"\bjournalists?\b"))
_BAC_PLUS = {"Licence": "Licence (bac+3)", "Master": "Master (bac+5)"}


def _diplome(f: dict) -> str:
    quoi = "Un diplôme universitaire" if f["niveau"] == _UNIVERSITAIRE else f"Diplôme : {_BAC_PLUS.get(f['niveau'], f['niveau'])}"
    return quoi + (" ou équivalent" if f["equivalent"] else "")


def _a_la_suite(noms: list) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


_VERIFIE = ", vérifie que ton pays est dans la liste"


def _pour_qui(o: dict) -> str:
    """« For young Africans » ne dit pas lesquels : deux appels sur sept, lus le 01/01/2027, n'acceptaient que cinq ou six pays, sans le Bénin."""
    nous, afrique = op.CHEZ in o["pour"], _pour_nous(o, op.CHEZ)
    if re.search(r"\b(?:women|girls|femmes|filles)\b", so.plie(o["titre"])):
        return "Réservé aux femmes" + ("" if nous or not afrique else " africaines" + _VERIFIE)
    return "Ouvert aux Béninoises et aux Béninois" if nous else "Annoncé pour les Africains" + _VERIFIE if afrique else ""


def exigences(o: dict, rubriques: list | None = None) -> list:
    """Ce qui est requis, en quatre points au plus. [] quand l'annonce ne le dit pas ou que nous n'avons pas le droit de la lire.

    D'abord les mots de l'annonce quand elle est en français, puis les faits qu'ils ne couvrent pas."""
    f = faits(o, rubriques)
    if o["type"] not in op._POSTES:
        titre = so.plie(o["titre"])
        niveau = f["niveau"] or next((nom for nom, motif in _DEGRES if re.search(motif, titre)), "")
        sus = (_pour_qui(o), f"Niveau : {_BAC_PLUS.get(niveau, niveau)}" if niveau else "", f"Âge : {f['age'][0]} à {f['age'][1]} ans" if f.get("age") else "")
        return [x for x in (*sus, *(x for _, x in _mots_de_lannonce(rubriques))) if x][:4]
    dits = _mots_de_lannonce(rubriques)
    couverts = set().union(*(sujets for sujets, _ in dits))
    reste = (("niveau", _diplome(f) if f["niveau"] else "Aucun diplôme demandé" if f["sans_diplome"] else ""),
             ("ans", f"Expérience : {f['ans']} an{'s' if f['ans'] > 1 else ''}" if f["ans"] else f"Expérience : {f['au_plus']} ans au plus" if f["au_plus"] else "Débutants acceptés" if f["debutant"] else "Expérience demandée" if f["experience"] else ""),
             ("langues", f"Langue{'s' if len(f['langues']) > 1 else ''} : {_a_la_suite(f['langues'])}" if f["langues"] else ""), ("permis", "Permis de conduire" if f["permis"] else ""),
             ("outils", f"Logiciels : {_a_la_suite(f['outils'][:4])}" if f["outils"] else ""), ("age", f"Âge : {f['age'][0]} à {f['age'][1]} ans" if f.get("age") else ""))
    return [*(x for _, x in dits), *(x for nom, x in reste if x and nom not in couverts)][:4]


_DROIT = re.compile(r"\bright to work in\b|\bopen to people who can (?:already )?work in\b|\b(?:eligible|authori[sz]ed) to work in\b|\bautorisation de travail(?:ler)? (?:valide|en cours|exigee|obligatoire)")


_NATIONAUX = re.compile(r"\b(?:citizens?|nationals?|residents?|residing|ressortissants?|residant|nationalite)\b")


def _sans_nous(rubriques: list | None) -> bool:
    """L'annonce donne la liste des pays acceptés, et le Bénin n'y est pas."""
    pays = {p for x in _lignes(rubriques, _OU_LE_PROFIL) if _NATIONAUX.search(x) for p in so.pays_dans(x, phrase=False)}
    return bool(pays) and op.CHEZ not in pays


def _reserve_au_pays(rubriques: list | None):
    lignes = _lignes(rubriques)
    return next((m for motif in (_DU_PAYS, _DROIT) for x in lignes for m in [motif.search(x)] if m), None)


def reserve(o: dict, rubriques: list | None = None) -> str:
    """À qui c'est réservé, "" quand rien ne le dit."""
    m = _reserve_au_pays(rubriques)
    if m and m.re is _DROIT:
        return "Il faut déjà avoir le droit de travailler dans le pays"
    if m:
        return "Ressortissants" + (" et résidents" if m["res"] else "") + f" du pays seulement{' (' + o['lieu'] + ')' if o['lieu'] else ''}"
    return op._reserve(o)


# ── 3. Choisir ──────────────────────────────────────────────────────────────────────────────

# Les pays d'Afrique où l'on recrute en français. Un juriste à Lagos ou un gardien à Nairobi se recrutent sur place et en anglais ; une
# organisation internationale, elle, recrute partout.
_RECRUTE_EN_FRANCAIS = frozenset("bj tg ci sn bf ne ml gn cm ga cg cd td cf km dj mg bi rw ma tn dz mr mu".split())


def _du_theme(o: dict, theme: str) -> bool:
    postes = o["type"] in op._POSTES
    if theme == "etudes":
        return not postes
    if not postes or o["pays"] == "fr":                    # les postes de France ont leur page ; la chaîne est lue d'abord au Bénin
        return False
    if o["pays"] not in _RECRUTE_EN_FRANCAIS and not op._du_site(o["source"], _INSTITUTIONS):
        return False
    if theme == "ailleurs":
        return o["pays"] != op.CHEZ
    return theme == "pres" or o["type"] == "stage" or o["sans_diplome"]


def _ouverte(o: dict, jour: date, ici: str = op.CHEZ) -> bool:
    if o["guichet"] or op._rang(o, ici) == 5:                   # site de candidature fermé, ou réservé à d'autres pays
        return False
    if o["fin"]:
        return o["fin"] >= (jour + timedelta(days=_DELAI)).isoformat()
    return (o["paru"] or o["vue"][:10]) >= (jour - timedelta(days=_AGE_MAX)).isoformat()


def _points(o: dict, jour: date) -> int:
    """À lieu égal : une annonce déposée chez nous, qu'aucun autre site n'a ; une annonce qu'on a le droit de lire (elle dira ce qui est requis) ; une
    date limite connue ; une annonce fraîche."""
    return 6 * (o["id"][0] == "r") + 3 * bool(o["fin"] and (o["type"] not in op._POSTES or o["fin"] <= (jour + timedelta(days=120)).isoformat())) + 4 * (not o["direct"]) + 2 * ((o["paru"] or o["vue"][:10]) >= (jour - timedelta(days=7)).isoformat()) + bool(o["familles"])


def _meme_annonce(o: dict, x: dict) -> bool:
    """La même annonce vue ailleurs, ou le même employeur qui redit le même poste avec d'autres mots. `x` peut venir de la mémoire."""
    if reseaux._pareilles(o, x):
        return True
    (a, qui), (b, chez) = poste(o), x["poste"] if "poste" in x else poste(x)
    if not qui or so.plie(qui) != so.plie(chez) or o["pays"] != x["pays"]:
        return False
    a, b = ({m for m in re.findall(r"[a-z]{3,}", so.plie(t)) if m not in ("pour", "des", "les", "the", "for", "and")} for t in (a, b))
    return len(a & b) >= 2 and len(a & b) > .5 * min(len(a), len(b))


def _varier(offres: list, combien: int, passees: list = ()) -> list:
    """Les premières, avec des métiers et des sites différents d'abord, et jamais deux fois la même annonce."""
    choix, sortes, par_site = [], [], max(2, combien // 6)
    for fois, du_site in ((1, par_site), (2, par_site), (combien, combien)):      # un métier chacun ; faute de mieux, deux ; et enfin ce qu'il y a
        for o in offres:
            sorte = o["familles"][0] if o["familles"] else "" if o["type"] in op._POSTES else genre(o)
            if len(choix) < combien and o not in choix and not (sorte and sortes.count(sorte) >= fois) and sum(c["source"] == o["source"] for c in choix) < du_site \
                    and not any(_meme_annonce(o, x) for x in (*passees, *choix)):
                choix.append(o)
                sortes.append(sorte)
    return choix


# « For South African students », « for East African professionals » : d'autres Africains que nous.
_DAILLEURS = r"(?<!south )(?<!southern )(?<!north )(?<!northern )(?<!east )(?<!eastern )(?<!central )(?<!sud.)(?<!nord.)"
_POUR_LES_AFRICAINS = re.compile(rf"\b(?:for|pour|aux?)\b.{{0,40}}{_DAILLEURS}\b(?:africans?|africain(?:e?s?))\b(?! (?:countries|studies|union|development|history|de l.est|du sud|centrale?))"
                                 rf"|{_DAILLEURS}\bafrican (?:students?|youths?|graduates?|applicants?|women)\b")
_ETUDIER = re.compile(r"\b(?:scholarships?|bourses?)\b(?!.*\b(?:chairs?|researchers?|professionals?|professors?)\b)(?<!chair scholarship)")


def _pour_nous(o: dict, ici: str) -> bool:
    """« Scholarships for study in South Africa » dit où l'on étudie, pas qui y a droit : la bourse doit nommer les Africains, ou ce pays."""
    return ici in o["pour"] or ici in op._AFRIQUE and bool(_POUR_LES_AFRICAINS.search(so.plie(o["titre"])))


def _rang_detudes(o: dict) -> int:
    """Une bourse d'études « for African students », puis le reste de ce qui nous est ouvert, puis le monde : un prix de recherche mondial se gagne rarement d'ici."""
    if _pour_nous(o, op.CHEZ):                             # une chaire de chercheur s'appelle aussi « scholarship »
        return 0 if _ETUDIER.search(so.plie(o["titre"])) else 1
    return 2 + reseaux._place(o, "mercredi")


def choisir(offres: list, theme: str, jour: date, deja: dict | None = None, combien: int = CANDIDATES, aussi: list = ()) -> list:
    """Les annonces qu'il vaut la peine de lire. `deja` : ce qui est parti (voir `noter`), pour ne remontrer ni une offre ni sa copie ailleurs.
    `aussi` : ce que la rubrique du matin montre déjà aujourd'hui."""
    deja = deja or {}
    passees = [*({"titre": t, "fin": f, "pays": p, "poste": (quoi, qui)} for t, f, p, quoi, qui, *_ in deja.values()), *aussi]
    libres = [o for o in offres if o["id"] not in deja and o not in aussi and _du_theme(o, theme) and _ouverte(o, jour) and poste(o)[0]]
    libres.sort(key=lambda o: o["vue"], reverse=True)
    libres.sort(key=lambda o: -_points(o, jour))
    libres = op._chacun_son_tour(libres)                   # un tour par employeur ne fait pas passer Nairobi devant Cotonou : le lieu se range après
    libres.sort(key=_rang_detudes if theme == "etudes" else lambda o: reseaux._place(o, ""))
    if theme != "etudes":                                  # lire ne dira rien de plus de ces annonces-là : on ne leur laisse pas toutes les places
        muettes = [o["id"] for o in libres if o["direct"] and not exigences(o)][_MUETTES:]
        libres = [o for o in libres if o["id"] not in muettes]
    return [_avec_sa_date(o, libres) for o in _varier(libres, combien, passees)]


def _avec_sa_date(o: dict, offres: list) -> dict:
    """La même annonce circule sur deux sites : celle qu'on peut lire ne donne pas toujours la date, sa copie oui. Dans le même pays : le même
    employeur ouvre le même poste à Cotonou et à Lagos, avec deux dates."""
    return o if o["fin"] else {**o, "fin": next((x["fin"] for x in offres if x["fin"] and x is not o and x["pays"] == o["pays"] and _meme_annonce(o, x)), "")}


# Les organismes internationaux demandent presque toujours des années d'expérience. Sans rien savoir de la personne, on ne commence pas par là.
_INSTITUTIONS = ("unvacancies.org", "careers.un.org", "careers.unesco.org", "oraclecloud.com", "reliefweb.int")


def pour_accueillir(offres: list, jour: date, ici: str) -> list:
    """Ce qu'on montre à quelqu'un dont on ne sait que le pays : un poste qualifié et un poste accessible (stage, métier sans diplôme) de chez lui,
    puis une bourse ouverte à tous les domaines. Trois portes, pour qu'il dise laquelle est la sienne.

    [] quand son pays n'a aucun poste ouvert : trois annonces d'ailleurs diraient qu'on n'a pas regardé où il est."""
    def premier(garder, *dabord) -> list:
        libres = [o for o in offres if garder(o) and _ouverte(o, jour, ici) and poste(o)[0]]
        libres.sort(key=lambda o: o["vue"], reverse=True)
        return sorted(libres, key=lambda o: tuple(not d(o) for d in dabord))[:1]

    def francais(o):
        return pertinence.langue_du_titre(o["titre"]) != "en"

    def accessible(o):
        return o["type"] == "stage" or o["sans_diplome"]

    def ordinaire(o):
        return not op._du_site(o["source"], _INSTITUTIONS)
    ici_meme = [o for o in offres if o["type"] in op._POSTES and o["pays"] == ici]
    un = premier(lambda o: o in ici_meme and not accessible(o), ordinaire, francais, lambda o: bool(o["fin"]))
    deux = premier(lambda o: o in ici_meme and accessible(o), ordinaire, francais, lambda o: bool(o["fin"]))
    un = [o for o in un if ordinaire(o)]
    if ici not in op._SERVIS or not un and not deux:       # ailleurs, nous n'avons que des postes internationaux : « Directeur, D-2 » n'accueille personne
        return []
    bourse = premier(lambda o: genre(o) == "Bourse" and bool(o["fin"]) and not o["familles"] and _pour_nous(o, ici),
                     lambda o: ici in o["pour"], lambda o: bool(pertinence._FINANCE.search(so.plie(o["titre"]))))
    return [*un, *deux, *bourse]


def _valeur(o: dict, rubriques: list | None) -> int:
    """Ce qui fait une bonne offre pour la chaîne : on sait ce qu'elle demande, qui recrute, jusqu'à quand, et beaucoup peuvent y répondre."""
    ans = faits(o, rubriques).get("ans", 0)
    return (2 * min(len(exigences(o, rubriques)), 3) + 3 * bool(o["fin"]) + 2 * bool(poste(o)[1]) + bool(o["villes"]) + 2 * (_langue(o, rubriques) != "en")
            + 2 * (o["type"] in ("stage", "alternance") or 0 < ans <= 3) - 4 * (ans >= 8))


LOIN = 3
_VOISINES = 7              # le même employeur ne revient pas dans les sept messages qui suivent, tant qu'un autre recrute


def retenir(candidates: list, rubriques: dict, theme: str, deja: dict | None = None) -> tuple | None:
    """(à quel point elle est loin d'ici, la meilleure), une fois les annonces lues. None quand aucune ne mérite la chaîne. Au-delà de `LOIN`,
    mieux vaut regarder un autre thème avant de s'en contenter.

    Il faut savoir ce qui est requis. Seule exception, une fois par jour environ : un poste au Bénin dont l'employeur et la date sont connus, quand
    plus aucun autre au Bénin ne le dit ; la fiche renvoie alors à l'annonce. Un poste que l'annonce réserve aux habitants d'un autre pays ne part pas."""
    recentes = list((deja or {}).values())[-_VOISINES:]
    muette_permise = theme != "etudes" and all(x[6] for x in recentes if len(x) > 6)

    def rang(o) -> float:
        lus, qui = rubriques.get(o["id"]), poste(o)[1]
        if theme == "etudes":                              # sans date, une bourse est souvent close : WAAW 2026-27, fermée le 18 décembre, circulait encore en janvier
            return _rang_detudes(o) if o["fin"] and exigences(o, lus) and not _sans_nous(lus) else 99
        lieu = reseaux._place(o, "")
        if not exigences(o, lus):
            return .5 if muette_permise and not lieu and o["fin"] and qui else 99
        if not qui and not o["fin"]:                       # on ne sait ni qui recrute ni jusqu'à quand : sa place est sur le site
            return 99
        return 99 if lieu and _langue(o, lus) == "en" and not op._du_site(o["source"], _INSTITUTIONS) else lieu
    chez, metiers = {so.plie(x[4]) for x in recentes if x[4]}, {x[5] for x in recentes[-3:] if x[5:] and x[5]}
    libres = [o for o in candidates if rang(o) < 99 and (o["pays"] == op.CHEZ or not _reserve_au_pays(rubriques.get(o["id"])))]
    choix = min(libres, default=None, key=lambda o: (so.plie(poste(o)[1]) in chez, rang(o), bool(metiers & set(o["familles"])), -_valeur(o, rubriques.get(o["id"]))))
    return choix and (rang(choix) + 2 * (theme != "etudes" and so.plie(poste(choix)[1]) in chez), choix)


def noter(deja: dict | None, o: dict, complete: bool = True, garder: int = 400) -> dict:
    """La mémoire de ce qui est parti, avec cette offre en plus. `complete` : sa fiche disait ce qui est requis. Les plus anciennes sortent."""
    tout = {**(deja or {}), o["id"]: [o["titre"], o["fin"], o["pays"], *poste(o), (o["familles"] or [""])[0], complete]}
    return dict(list(tout.items())[-garder:])


# ── 4. Écrire ───────────────────────────────────────────────────────────────────────────────

def _fin_ecrite(fin: date, jour: date) -> str:
    """« 14 janvier ». L'année s'écrit quand elle ne va pas de soi : lu en janvier, « 29 décembre » semble déjà passé."""
    return _date_ecrite(fin) if (fin - jour).days > 120 else _date_ecrite(fin).rsplit(" ", 1)[0]


_SIGNES = {"Concours": "🏆", "Formation": "📚", "Bourse": "🎓", "Stage": "🌱"}
_DEJA_DIT = re.compile(r"\s*[|(–—-]+\s*(?:fully[- ]funded|entièrement financé).*$|\s*\([^)]*…$", re.I)


def message(o: dict, jour: date, rubriques: list | None = None) -> str:
    """Le message à coller dans la chaîne : une offre, ce qu'elle demande, et où sont les autres. `*gras*` de WhatsApp."""
    (quoi, qui), f, demande = poste(o), faits(o, rubriques), exigences(o, rubriques)
    lieu = f"{op.VILLES[o['villes'][0]][1]}, {o['lieu']}" if len(o["villes"]) == 1 else o["lieu"]
    fin = date.fromisoformat(o["fin"]) if o["fin"] else None
    cadre = " · ".join(x for x in (f.get("contrat", ""), "financement complet annoncé" if f.get("finance") else "", "annonce en anglais" if _langue(o, rubriques) == "en" else "") if x)
    tete = (f"{_SIGNES.get(genre(o), '💼')} *{op._court(_DEJA_DIT.sub('', quoi), 110)}*", f"📍 {lieu}" if lieu else "", f"🏢 {op._court(qui, 60)}" if qui else "", f"📄 {cadre[:1].upper()}{cadre[1:]}" if cadre else "")
    requis = ("*Ce qui est requis*" if o["type"] in op._POSTES else "*Pour qui*", *(f"• {x}" for x in demande)) if demande else ("Les conditions sont dans l'annonce.",)
    suite = (f"🔒 {r}" if (r := reserve(o, rubriques)) else "", f"⏳ Jusqu'au {_fin_ecrite(fin, jour)}" if fin else "", f"👉 Voir l'offre{' sur ' + o['source'] if o['direct'] else ' et postuler'} : {op.SITE}/o/{o['id']}")
    pied = (f"Il y en a d'autres, au Bénin et ailleurs : {op.SITE}/offres", f"Un coup de main pour ton CV ou ta lettre : {op.SITE}/wa/src_chaine_wa")
    return "\n\n".join("\n".join(x for x in bloc if x) for bloc in (tete, requis, suite, pied))
