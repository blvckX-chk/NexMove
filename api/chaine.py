"""La chaîne WhatsApp : quelles offres, à quelle heure, et comment les présenter (v5.9).

Module PUR (aucun réseau, aucune base) : `main.py` lit les offres, prévient l'administrateur et note ce qui est parti.

POURQUOI (01/01/2027, demande du Propriétaire : « trouver une cadence pour ne pas spammer les gens et un format pour que les textes soient
lisibles »). Chaque matin, toutes les nouvelles offres partaient d'un coup : trois ou quatre messages de quatorze lignes de titres bruts, où
« SOBEBRA recrute un (01) Conducteur de véhicule de direction » ne disait ni le poste d'abord, ni ce qu'on demande. Ici :
  · quatre offres par message, et deux messages par jour au plus sur la chaîne, rubriques comprises (`PROGRAMME`) ;
  · une offre tient en une fiche : le poste, le lieu, ce qui est demandé, la date limite, le lien ;
  · une offre déjà passée ne revient pas, même reprise par un autre site ;
  · ce que l'annonce ne dit pas, la fiche ne le dit pas : rien n'est deviné.
Le reste est sur la page `/offres`, qui les a toutes.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import offres_publiques as op
import pertinence
import reseaux
import sources_officielles as so
from dates import _date_ecrite

PAR_MESSAGE = 4
CANDIDATES = 12            # annonces lues pour en garder quatre
_AGE_MAX = 21              # jours : sans date limite, une annonce plus ancienne est plus probablement pourvue qu'ouverte
_DELAI = 2                 # jours : fermer demain, c'est trop court pour préparer un dossier
_RETARD = 2                # heures : après un redémarrage, on envoie encore

# Les thèmes, par jour de semaine et par heure du Bénin. Les jours où une rubrique part sur la chaîne à 7 h (`reseaux.OU`), une seule liste
# d'offres ; les autres jours, deux. Dimanche, repos. Un test refuse un troisième message le même jour.
PROGRAMME = {
    "lundi": {12: "pres"}, "mardi": {12: "pres"}, "mercredi": {12: "pres", 19: "etudes"},
    "jeudi": {12: "pres"}, "vendredi": {12: "pres", 19: "ailleurs"}, "samedi": {12: "debuter"},
}
NOMS = {"pres": "les emplois au Bénin", "etudes": "les bourses et les formations", "ailleurs": "les emplois ailleurs en Afrique", "debuter": "stages et métiers sans diplôme"}
_DEMANDES = (("etudes", r"bourse|formation|etude|financement"), ("ailleurs", r"ailleurs|afrique|togo|ivoire|international|etranger"), ("debuter", r"stage|diplome|debut"))


def creneau(ici: datetime) -> tuple | None:
    """(heure, thème) du message à publier maintenant, None entre deux. `ici` : heure du Bénin."""
    jour = PROGRAMME.get(reseaux.NOMS[ici.weekday()], {})
    return next(((h, t) for h, t in jour.items() if h <= ici.hour < h + _RETARD), None)


def semaine() -> str:
    """Le calendrier de la chaîne, pour l'administrateur : rubriques et offres, dans l'ordre où elles sortent."""
    lignes = []
    for nom in reseaux.NOMS:
        prevus = [(h, NOMS[t]) for h, t in PROGRAMME.get(nom, {}).items()]
        if "chaine" in reseaux.OU.get(nom, ()):
            prevus.insert(0, (reseaux.MOMENT_CHAINE, reseaux.SUJETS[nom]))
        lignes.append(f"• *{nom.capitalize()}* : " + (" · ".join(f"{h} h, {quoi}" for h, quoi in prevus) or "repos"))
    return "📢 *La chaîne WhatsApp, semaine type*\n\n" + "\n".join(lignes) + "\n\nChaque texte t'arrive sur Telegram à l'heure de le poster."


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
    quoi, qui = str(o["titre"]).strip(), str(o.get("organisme") or "").strip()
    emploi = o["type"] in op._POSTES
    if emploi:
        if (m := re.match(r"([^:]{3,30}) : (?=\S)", quoi)) and _que_le_lieu(m[1], []):
            quoi = quoi[m.end():]                              # « Congo : la société X recrute une caissière »
        if so.plie(qui) in ("", "myjobmag") and (m := re.match(r"(.{4,}?)\s+at\s+([A-Z].+)$", quoi)) and not _RECRUTE.match(quoi):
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
_ANS = re.compile(rf"\b(\d{{1,2}}|{'|'.join(_CHIFFRES)})\b\)?\s*\+?\s*(?:\(\d+\)\s*)?(?:ans|annees?|years?|yrs)\b")
_EXPERIENCE = re.compile(r"\bexperien|\byears? with\b")
_DEBUTANT = re.compile(r"\bdebutante?s?(?:\(e\)s?)? (?:accept|bienvenu)|\b(?:sans|aucune) experience (?:n.est )?(?:requise|exigee|demandee|necessaire)?|\bno (?:prior )?experience (?:is )?(?:required|needed|necessary)")
_UN_PLUS = re.compile(r"\b(?:un plus|un atout|atouts?|souhaite|souhaitable|apprecie|serait|preferred|preferably|advantage|an asset(?! manag)|desirable)\b")
# Du moins élevé au plus élevé. L'annonce qui dit « Licence ou Master » s'ouvre à qui a la Licence.
_NIVEAUX = (("CEP", r"\bcep\b"), ("BEPC", r"\bbepc\b|\bbrevet d.etudes du premier cycle"), ("CAP", r"\bcap\b(?= |,|$|/)(?! de| sur)|\bbep\b"),
            ("Bac", r"\bbac(?:calaureat)?\b(?! ?\+)|\bhigh school\b|\bsecondary (?:education|school)"), ("Bac+2", r"\bbac ?\+ ?2|\bbts\b|\bdut\b|\bdeug\b"),
            ("Licence", r"\bbac ?\+ ?3|(?<!driving )(?<!driver.s )(?<!drivers )(?<!valid )(?<!current )(?<!practising )(?<!practicing )\blicences?\b(?! (?:logicie|to |plate|agreement))|\bbachelor|\bfirst (?:level )?(?:university )?degree"), ("Bac+4", r"\bbac ?\+ ?4|\bmaitrise (?:en|de) (?:droit|gestion|sciences)"),
            ("Master", r"\bbac ?\+ ?5|\bmaster(?:s|.s)?\b(?! (?:trainers?|data|the|key|plan|class|of ceremon))|\badvanced (?:university )?degree|\bdiplome d.ingenieur|\bdess\b|\bdea\b"), ("Doctorat", r"\bdoctorat|\bph\.?d\b"))
# « 2 years with a bachelor's or 3 years with secondary school » : l'expérience va avec le diplôme, on garde la paire du diplôme le plus bas.
_PAIRE = re.compile(r"(\d{1,2})\+? years? with (?:an? )?(secondary|high school|bachelor|master)")
_ORDRE_PAIRE = ("secondary", "high school", "bachelor", "master")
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
    """Le texte de l'annonce l'emporte sur son titre : « Programme Associate » est souvent rédigé en français."""
    return pertinence.langue_du_titre(" ".join(_lignes(rubriques))) or pertinence.langue_du_titre(o["titre"])


def besoins(o: dict, rubriques: list | None = None) -> list:
    """Ce que l'annonce demande, en deux à quatre mots chacun : diplôme, expérience, contrat, langue."""
    titre, emploi = so.plie(o["titre"]), o["type"] in op._POSTES
    profil = _lignes(rubriques, ("Profil demandé", "En bref")) if emploi else []
    exige = [x for x in profil if not _UN_PLUS.search(x)]
    niveau = next((nom for nom, motif in _NIVEAUX if any(re.search(motif, x) for x in (*exige, titre))), "")
    out = [] if emploi else [genre(o)]
    if niveau:
        out.append(niveau)
    if not emploi:
        out += ["financement complet annoncé"] if _TOUT_PAYE.search(titre) else []
    else:
        if not niveau and o["sans_diplome"]:
            # Écrit dans l'annonce, on le dit. Déduit du métier, on ne l'affirme pas : l'annonce peut demander un CAP.
            ecrit = any(op._SANS_DIPLOME.search(x) for x in (titre, *_lignes(rubriques)))
            out.append("sans diplôme" if ecrit else "métier souvent ouvert sans diplôme")
        # Le plus long des délais demandés : « 7 ans, dont 3 à un poste identique » ne se résume pas à trois.
        annees = [_CHIFFRES.get(m[1]) or int(m[1]) for x in exige if _EXPERIENCE.search(x) for m in [_ANS.search(x)] if m]
        paires = sorted((_ORDRE_PAIRE.index(m[2]), int(m[1])) for x in exige for m in _PAIRE.finditer(x))
        n = paires[0][1] if paires else max((a for a in annees if a <= 15), default=0)
        if n:
            out.append(f"{n} an{'s' if n > 1 else ''} d'expérience")
        elif any(_DEBUTANT.search(x) for x in (*profil, titre)):
            out.append("débutants acceptés")
        elif re.search(r"\bexperimente|\bexperienced\b", titre):
            out.append("expérience demandée")
        contrat = {"stage": "stage", "alternance": "alternance", "benevolat": "bénévolat"}.get(o["type"]) or next(
            (nom for nom, motif in _CONTRATS if any(re.search(motif, x) for x in (titre, *_lignes(rubriques)))), "")
        out += [contrat] if contrat else []
    return out + (["annonce en anglais"] if _langue(o, rubriques) == "en" else [])


def _reserve_au_pays(rubriques: list | None):
    return next((m for x in _lignes(rubriques) for m in [_DU_PAYS.search(x)] if m), None)


def reserve(o: dict, rubriques: list | None = None) -> str:
    """À qui c'est réservé, "" quand rien ne le dit."""
    if m := _reserve_au_pays(rubriques):
        return "Ressortissants" + (" et résidents" if m["res"] else "") + f" du pays seulement{' (' + o['lieu'] + ')' if o['lieu'] else ''}"
    return op._reserve(o)


# ── 3. Choisir ──────────────────────────────────────────────────────────────────────────────

def _du_theme(o: dict, theme: str) -> bool:
    postes = o["type"] in op._POSTES
    if theme == "etudes":
        return not postes
    if not postes or o["pays"] == "fr":                    # les postes de France ont leur page ; la chaîne est lue d'abord au Bénin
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
    """À lieu égal : une date limite connue, une annonce qu'on peut résumer, une annonce fraîche."""
    return 3 * bool(o["fin"] and (o["type"] not in op._POSTES or o["fin"] <= (jour + timedelta(days=120)).isoformat())) + 2 * (not o["direct"]) + 2 * ((o["paru"] or o["vue"][:10]) >= (jour - timedelta(days=7)).isoformat()) + bool(o["familles"])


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
    choix, sortes, par_site = [], [], max(2, combien // 3)
    for fois, du_site in ((1, par_site), (2, par_site), (combien, combien)):      # un métier chacun ; faute de mieux, deux ; et enfin ce qu'il y a
        for o in offres:
            sorte = o["familles"][0] if o["familles"] else "" if o["type"] in op._POSTES else genre(o)
            if len(choix) < combien and o not in choix and not (sorte and sortes.count(sorte) >= fois) and sum(c["source"] == o["source"] for c in choix) < du_site \
                    and not any(_meme_annonce(o, x) for x in (*passees, *choix)):
                choix.append(o)
                sortes.append(sorte)
    return choix


_POUR_LES_AFRICAINS = re.compile(r"\b(?:for|pour|aux?)\b.{0,40}(?<!south )(?<!north )(?<!sud.)(?<!nord.)\b(?:africans?|africain(?:e?s?))\b(?! (?:countries|studies|union|development|history))|(?<!south )(?<!north )(?<!sud.)(?<!nord.)\bafrican (?:students?|youths?|graduates?|applicants?|women)\b")
_ETUDIER = re.compile(r"\b(?:scholarships?|bourses?)\b")


def _pour_nous(o: dict, ici: str) -> bool:
    """« Scholarships for study in South Africa » dit où l'on étudie, pas qui y a droit : la bourse doit nommer les Africains, ou ce pays."""
    return ici in o["pour"] or ici in op._AFRIQUE and bool(_POUR_LES_AFRICAINS.search(so.plie(o["titre"])))


def _rang_detudes(o: dict) -> int:
    """Une bourse d'études « for African students », puis le reste de ce qui nous est ouvert, puis le monde : un prix de recherche mondial se gagne rarement d'ici."""
    if _pour_nous(o, op.CHEZ):
        return 0 if _ETUDIER.search(so.plie(o["titre"])) else 1
    return 2 + reseaux._place(o, "mercredi")


def choisir(offres: list, theme: str, jour: date, deja: dict | None = None, combien: int = PAR_MESSAGE, aussi: list = ()) -> list:
    """Les prochaines à publier. `deja` : ce qui est parti (voir `noter`), pour ne remontrer ni une offre ni sa copie ailleurs.
    `aussi` : ce que la rubrique du matin montre déjà aujourd'hui."""
    deja = deja or {}
    passees = [*({"titre": t, "fin": f, "pays": p, "poste": (quoi, qui)} for t, f, p, quoi, qui in deja.values()), *aussi]
    libres = [o for o in offres if o["id"] not in deja and o not in aussi and _du_theme(o, theme) and _ouverte(o, jour) and poste(o)[0]]
    libres.sort(key=lambda o: o["vue"], reverse=True)
    libres.sort(key=lambda o: -_points(o, jour))
    libres = op._chacun_son_tour(libres)                   # un tour par employeur ne fait pas passer Nairobi devant Cotonou : le lieu se range après
    libres.sort(key=_rang_detudes if theme == "etudes" else lambda o: reseaux._place(o, ""))
    return _varier(libres, combien, passees)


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


def retenir(candidates: list, rubriques: dict, combien: int = PAR_MESSAGE) -> list:
    """Parmi ces candidates dont on a lu l'annonce, celles qui disent le plus de quoi décider. Un poste que l'annonce réserve aux habitants
    d'un autre pays ne part pas sur la chaîne."""
    gardees = [o for o in candidates if o["pays"] == op.CHEZ or not _reserve_au_pays(rubriques.get(o["id"]))]
    faits = {o["id"]: 2 * bool(o["fin"]) + len([x for x in besoins(o, rubriques.get(o["id"])) if x != "annonce en anglais"]) for o in gardees}
    gardees.sort(key=lambda o: (min(op._rang(o), 2), -min(faits[o["id"]], 3)))        # tri stable : à faits égaux, l'ordre de `choisir`
    return _varier(gardees, combien)


def noter(deja: dict | None, choix: list, garder: int = 400) -> dict:
    """La mémoire de ce qui est parti, avec ces offres en plus. Les plus anciennes sortent."""
    tout = {**(deja or {}), **{o["id"]: [o["titre"], o["fin"], o["pays"], *poste(o)] for o in choix}}
    return dict(list(tout.items())[-garder:])


# ── 4. Écrire ───────────────────────────────────────────────────────────────────────────────

def _jour_ecrit(d: date) -> str:
    return f"{reseaux.NOMS[d.weekday()]} {_date_ecrite(d).rsplit(' ', 1)[0]}"


def _fin_ecrite(fin: date, jour: date) -> str:
    """« 14 janvier ». L'année s'écrit quand elle ne va pas de soi : lu en janvier, « 29 décembre » semble déjà passé."""
    return _date_ecrite(fin) if (fin - jour).days > 120 else _date_ecrite(fin).rsplit(" ", 1)[0]


def fiche(o: dict, jour: date, rubriques: list | None = None) -> str:
    """Une offre en quatre à six lignes courtes. `*gras*` de WhatsApp."""
    quoi, qui = poste(o)
    lieu = f"{op.VILLES[o['villes'][0]][1]}, {o['lieu']}" if len(o["villes"]) == 1 else o["lieu"]
    fin = date.fromisoformat(o["fin"]) if o["fin"] else None
    demande = besoins(o, rubriques)
    lignes = (f"*{op._court(quoi, 80)}*",
              "📍 " + " · ".join(x for x in (lieu, op._court(qui, 45)) if x) if lieu or qui else "",
              "🎓 " + (", ".join(demande)[:1].upper() + ", ".join(demande)[1:]) if demande else "",
              f"🔒 {r}" if (r := reserve(o, rubriques)) else "",
              f"⏳ Jusqu'au {_fin_ecrite(fin, jour)}" if fin else "",
              f"👉 Détails{' sur ' + o['source'] if o['direct'] else ''} : {op.SITE}/o/{o['id']}")
    return "\n".join(x for x in lignes if x)


_ENTETES = {"etudes": "Bourses, formations et concours ouverts", "ailleurs": "Des postes ailleurs en Afrique", "debuter": "Pour débuter ou changer de métier"}


def message(choix: list, theme: str, jour: date, rubriques: dict | None = None) -> str:
    """Le message à coller dans la chaîne, "" s'il n'y a rien. `rubriques` : {id: ce qu'`extraits` a lu de l'annonce}."""
    if not choix:
        return ""
    n, loin = len(choix), max(op._rang(o) for o in choix)
    ou = "au Bénin" if not loin else "au Bénin et chez ses voisins" if loin == 1 else "au Bénin et ailleurs en Afrique"
    tete = f"📢 *{_ENTETES.get(theme) or f'{n} offre' + 's' * (n > 1) + ' ' + ou}*\n{_jour_ecrit(jour).capitalize()}"
    pied = f"Toutes les offres ouvertes : {op.SITE}/offres\nUn coup de main pour ton CV ou ta lettre : {op.SITE}/wa/src_chaine_wa"
    return "\n\n".join((tete, *(fiche(o, jour, (rubriques or {}).get(o["id"])) for o in choix), pied))
