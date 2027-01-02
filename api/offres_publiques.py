"""Les offres qu'on montre à tout le monde : la page `/offres` du site, et le message du matin pour la chaîne WhatsApp (v4.99.3).

Module PUR (aucun réseau, aucune base) : `main.py` lit le pool et sert le résultat, `vigie/offres.mjs` le met en page.

CE QUI Y PARAÎT, et trois règles le décident :
- **la source décide de ce qu'on en montre.** `SITES` nomme ceux dont les conditions, lues, permettent la reprise : leurs annonces ont une page
  chez nous (`/o/<id>`), l'essentiel de leur contenu, et un bouton vers le bot. Tous les autres, qui refusent (`REFUSES`) ou dont personne n'a lu
  les conditions, n'ont qu'un titre et un lien qui mène chez eux (décision du Propriétaire, 28/12/2026) ;
- **elle peut servir à un lecteur du site.** Un poste réservé aux Américains n'intéresse personne à Cotonou : on garde l'Afrique, les postes
  internationaux des organisations publiques, et les programmes (bourses, formations, financements) ;
- **elle est encore ouverte**, au sens de `db.offres_ouvertes`, et rien n'y ressemble à une arnaque.

L'essentiel d'une annonce reprise vient de `extraits.py` : quelques lignes par rubrique, avec le lien vers l'original. Jamais son texte entier.
On n'écrit pas « offre vérifiée » : personne n'a appelé l'employeur.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import annonces
import fiches
import genres
import intitules
import pertinence
import sources_officielles as so
import suivi
from dates import _date_ecrite, _echeance_de_loffre

SITE = "https://nexmove.blvckunlimited.space"
PAR_PAGE = 30
MAIGRE = 3                 # en dessous, la page existe mais on demande aux moteurs de ne pas la retenir

# Relevé le 28/12/2026. Les employeurs et les institutions publient eux-mêmes leurs postes pour qu'ils circulent. Les autres ont écrit
# qu'on pouvait reprendre leurs annonces, ou diffusent un flux public sans rien interdire. Un doute se règle en ne donnant que le lien.
LOGICIELS_DES_EMPLOYEURS = ("greenhouse.io", "ashbyhq.com", "lever.co", "breezy.hr", "recruitee.com", "pinpointhq.com", "workable.com",
                            "talent-soft.com", "applytojob.com", "oraclecloud.com")
SITES = {
    "unvacancies.org": "assemble les postes officiels des organisations, conditions sans interdiction",
    "myjobmag.com": "« You have the right to redistribute the service (alerts) »",
    "ngojobsinafrica.com": "« You have the right to redistribute the service (alerts) »",
    "jobivoire.ci": "conditions lues, aucune interdiction de reprise",
    "jobicy.com": "« You can store, cache, process, and redistribute job data », avec le nom et le lien",
    "remoteok.com": "demande le lien et le nom de Remote OK",
    "opportunitydesk.org": "flux public, page « disclaimer » lue, aucune interdiction",
    "opportunitiescircle.com": "flux public, le site n'a pas de page de conditions",
    "youthopportunitieshub.com": "flux public, page « disclaimer » lue, aucune interdiction",
    "vueradar.org": "conditions lues le 29/12/2026, aucune interdiction de reprise",
    "oyaop.com": "flux public, le site n'a pas de page de conditions",
    "falcon-consulting-international.odoo.com": "site du cabinet lui-même, sans page de conditions (lu le 31/12/2026)",
}
# Lus le même jour, et refusés. Les nommer évite de les relire pour les ajouter par erreur.
REFUSES = {
    "jobsbenin.org": "« Toute reproduction ou utilisation non autorisée […] est interdite »",
    "emploisbenin.bj": "interdit la reproduction et les systèmes automatisés",
    "minajobs.net": "« Toute reproduction sans autorisation est interdite »",
    "novojob.com": "consultation personnelle seulement",
    "talentsplusafrique.com": "« Toute utilisation, reproduction, diffusion […] sans autorisation de l'Éditeur est prohibée » (lu le 31/12/2026)",
    "lesopportunites.com": "« Toute reproduction partielle ou totale des pages de ce site web est strictement interdite » (lu le 31/12/2026)",
    "yaemploi-ici.com": "interdit d'aspirer le service de façon automatisée",
    "asako.mg": "interdit robots et reproduction",
    "mediacongo.net": "reproduction soumise à autorisation",
    "emploitic.com": "interdit l'extraction automatisée sans autorisation",
    "brightermonday.co.ke": "usage personnel, robots interdits",
    "jobberman.com": "reproduction et robots interdits",
    "himalayas.app": "reproduction et robots interdits",
    "remotive.com": "reproduction et robots interdits",
    "devnetjobs.org": "reproduction soumise à autorisation",
    "jobs.ac.uk": "usage personnel seulement",
    "scholars4dev.com": "reproduction interdite",
    "terravivagrants.org": "pas de reprise à but commercial",
    "emploi.bsmgroupe.com": "« Extraire massivement le contenu du site (aspiration automatisée) sans autorisation » (lu le 29/12/2026)",
    "reliefweb.int": "usage personnel et non commercial",
    "arbeitnow.com": "usage personnel et non commercial",
}

_POSTES = {"emploi": "Emploi", "stage": "Stage", "alternance": "Alternance", "ong": "Emploi", "benevolat": "Bénévolat"}
_PROGRAMMES = ("bourse", "fellowship", "formation", "financement")       # les autres types du pool. Le titre dit lequel de ces rayons (`genres.rayon`) :
_GENRES = {**_POSTES, "bourse": "Bourse", "programme": "Programme", "formation": "Formation", "subvention": "Subvention", "concours": "Concours", "recherche": "Recherche"}
# chemin : (rayons, nom), dans l'ordre où la page les montre. Rangés par nombre d'annonces, les postes de chercheur passaient avant les bourses.
RUBRIQUES = {
    "emplois": (("emploi", "ong"), "Emplois"),
    "sans-diplome": ((), "Métiers accessibles sans diplôme"),        # se juge annonce par annonce, voir `sans_diplome`
    "stages": (("stage", "benevolat"), "Stages et bénévolat"),
    "bourses": (("bourse",), "Bourses"),
    "formations": (("formation",), "Formations"),
    "programmes": (("programme",), "Programmes et échanges"),
    "subventions": (("subvention",), "Subventions"),
    "concours": (("concours",), "Prix et concours"),
    "alternances": (("alternance",), "Alternances"),
    "recherche": (("recherche",), "Thèses et recherche"),
}
_ANCIENS = {"financements": "subventions"}                            # des moteurs et des messages portent encore ce chemin : la page y renvoie
_NOM_COURT = {"sans-diplome": "Sans diplôme", "stages": "Stages", "programmes": "Programmes", "concours": "Concours", "recherche": "Recherche"}
# chemin : (nom, complément de phrase, premiers noms des lignes du lexique de `pertinence`). Un test vérifie que chaque ligne y est, une fois.
FAMILLES = {
    "sante": ("Santé", "dans la santé", "infirmier*;sage-femme*;medecin*;aide-soignant*;pharmac*;laborantin*;nutrition*;sante;psycholog*;kinesitherapeute*;dentiste*"),
    "humanitaire-social": ("Humanitaire et social", "dans l'humanitaire et le social", "travailleur social;humanitaire*;droits de l'homme;genre"),
    "finance": ("Comptabilité et finance", "en comptabilité et finance", "comptab*;finance*;audit*;banque*;banquier*;economi*"),
    "droit": ("Droit et relations internationales", "en droit et relations internationales", "droit;relations internationales"),
    "administration": ("Administration et RH", "en administration et ressources humaines", "ressources humaines;secretaire*;administrat*;gestion"),
    "btp": ("BTP et architecture", "dans le BTP et l'architecture", "macon*;btp;architect*;topograph*;carreleur*"),
    "technique": ("Technique et maintenance", "en technique et maintenance", "electricien*;plombier*;soudeur*;menuisier*;mecanicien*;frigoriste*;electronicien*"),
    "artisanat": ("Artisanat", "dans l'artisanat", "couture;coiffure;artisan*"),
    "agriculture": ("Agriculture et élevage", "dans l'agriculture et l'élevage", "agricult*;agronom*;elevage;veterinaire*;peche*;agroalimentaire*;maraich*"),
    "logistique": ("Transport et logistique", "en transport et logistique",
                   "chauffeur*;livreur*;taxi moto*;manutentionnaire*;transitaire*;logisti*;achat*;magasinier*;transport*;maritime*;aeronautique*;import export"),
    "commerce": ("Commerce et marketing", "en commerce et marketing", "commercial*;commerce;marketing;caissier*;teleconseiller*;entrepreneur*"),
    "communication": ("Communication, art et langues", "en communication, art et langues",
                      "communication*;journalis*;graphis*;photograph*;cinema;musique;art;traduct*;langues;bibliothecaire*"),
    "hotellerie": ("Hôtellerie et services", "en hôtellerie, restauration et services", "cuisin*;hotel*;serveuse*;menage;nounou*"),
    "securite": ("Sécurité et qualité", "en sécurité et qualité", "securite;hse;qualite"),
    "enseignement": ("Enseignement et sport", "dans l'enseignement et le sport", "enseignant*;education*;formateur*;sport*"),
    "informatique": ("Informatique et données", "en informatique et données",
                     "informatique*;developpeu*;devops;cybersecurite;reseau*;data;intelligence artificielle;numerique"),
    "projets": ("Gestion de projet", "en gestion de projet", "projet*;suivi-evaluation;enqueteur*;sociologue*"),
    "environnement-energie": ("Environnement et énergie", "dans l'environnement et l'énergie", "environnement*;eau;energie*;petrole*"),
    "sciences": ("Sciences et recherche", "en sciences et recherche", "biologie;chimie;physique;mathemati*;recherche"),
}
_FAMILLE_DE = {ligne: f for f, (_, _, lignes) in FAMILLES.items() for ligne in lignes.split(";")}
_AFRIQUE = frozenset(i for i, p in so.PAYS.items() if p["continent"] == "AF")
_SERVIS = _AFRIQUE | {"fr"}           # les pays qui ont leur page. La France depuis la v5.3 : ses services publics publient des centaines de stages et de postes
AILLEURS = "international"


def _chemin(nom: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", so.plie(nom)).strip("-")


PAYS = {_chemin(so.nom_pays(i)): i for i in _SERVIS}
_CHEMIN_DU_PAYS = {i: c for c, i in PAYS.items()}

VILLES = {_chemin(v): (i, v) for i, noms in so.VILLES_ECRITES.items() for v in noms.split(";")}
_VILLE_ECRITE = {i: re.compile(rf"(?<![\w-])(?:{'|'.join(sorted((re.escape(so.plie(v)) for v in noms.split(';')), key=len, reverse=True))})(?![\w-])")
                 for i, noms in so.VILLES_ECRITES.items()}
_AU_PLUS_DE_VILLES = 4         # une annonce qui en cite davantage recrute dans tout le pays


def _villes(pays: str, titre: str, reste: str = "") -> list:
    """Les villes que nomme l'annonce. Son titre d'abord ; ses premières lignes seulement s'il n'en dit rien."""
    if pays not in _VILLE_ECRITE:
        return []
    for texte in (titre, reste):
        if lues := list(dict.fromkeys(_chemin(v) for v in _VILLE_ECRITE[pays].findall(so.plie(texte)))):
            return lues if len(lues) <= _AU_PLUS_DE_VILLES else []
    return []


# « Sans diplôme » ne se promet pas : soit l'annonce le dit, soit le métier s'apprend sur place et rien n'indique qu'elle en demande un.
_SANS_DIPLOME = re.compile(r"\bsans (?:aucun )?diplome|\baucun diplome|diplome non (?:exige|requis)|\bno (?:degree|diploma)\b")
_SUR_PLACE = re.compile(
    r"\b(?:livreu(?:r|se)s?|coursiers?|chauffeurs?|drivers?|conducteurs? (?:\w+ )?(?:d.|de )(?:autocars?|engins?|bus|taxis?|camions?)|menageres?|(?:de|du) menage|cleaners?|nounous?|"
    r"agents? d.entretien|serveu(?:r|se)s?|barm[ae]ns?|barmaids?|plongeu(?:r|se)s?|commis de (?:cuisine|salle)|gardiens?|gardiennage|vigiles?|agents? de securite|security guards?|"
    r"vendeu(?:r|se)s?|commercia(?:l|ux|les?) (?:de terrain|sur le terrain|en boutique)|manutention(?:naires?)?|manoeuvres?|ouvriers?|casual labou?rers?|couturi(?:er|ere)s?|"
    r"coiffeu(?:r|se)s?|jardiniers?|pompistes?|macons?|carreleurs?|laveu(?:r|se)s?)\b")
_DIPLOME_DEMANDE = re.compile(
    r"\bbac\b|\bbts\b|\bdut\b|\bcap\b|\blicence\b|\bmaster\b|\bbachelor|\bdegree\b|\bdiplom|\bing[ea]nieu|\bchefs?\b|\bresponsables?\b|\bsuperviseu|\bmanag|\bcoordinat|\bcoordonn|"
    r"\bdirect(?:eur|rice)|\bformat(?:eur|rice)|\bconsultant|\bexpert|\bassistant|\bcontroleu|\btravaux\b|\bsenior\b|\blead\b|\bmarche\b")


def chemin_du_pays(iso: str) -> str:
    return _CHEMIN_DU_PAYS.get(iso, "")


# « un travail sans diplôme », « des offres à Parakou », dit au bot : la même page, sur WhatsApp.
_JE_NAI_PAS_DE_DIPLOME = re.compile(r"\b(?:sans|pas de|pas (?:un |le )?|aucun|ni) ?diplomes?\b|\bpas fait (?:de |d.)(?:grandes? )?etudes\b")
_UN_TRAVAIL = re.compile(r"\b(?:travail|emplois?|jobs?|boulots?|offres?|postes?|recrutements?)\b")
_LE_CHERCHE = re.compile(
    r"\b(?:je|on|nous|j) ?.{0,12}\b(?:cherch\w*|recherch\w*|veu[xt]|voudrais|aimerais|souhaite)|\bbesoin d|\bil (?:me )?faut|\b(?:montre|donne|trouve|propose|envoie)\w*[ -]moi|\by a[ -]t[ -]il|\best[ -]ce qu.il y a|"
    r"\b(?:quels?|quelles?|n.importe quel)\b|^(?:(?:bonjour|bonsoir|salut)[ ,!]+)?(?:des |un |une |les |le |du )?(?:travail|emplois?|jobs?|boulots?|offres?|postes?|recrutements?)\b")
_AUTRE_CHOSE = re.compile(r"\b(?:bourses?|formations?|concours|visas?|etudier|stages?|mon (?:travail|job|boulot|emploi|poste|offre)|j.ai (?:deja )?(?:trouve|un|eu|recu|perdu|quitte)|(?:l|cet|cette).?(?:offre|annonce))\b")


def demande_locale(texte: str) -> dict | None:
    """Ce qu'une phrase demande de ces pages : {rubrique: sans-diplome} et/ou {pays, ville}. None si elle parle d'autre chose."""
    t = so.plie(texte).replace("’", "'").strip()
    if len(t) > 160 or "://" in t or _AUTRE_CHOSE.search(t):
        return None
    lu = {}
    for iso, motif in _VILLE_ECRITE.items():             # « à Parakou », jamais « Parakou » seul : c'est peut-être là qu'elle vit
        if iso not in _AFRIQUE:                          # un travail à Lyon : la recherche du bot en trouve plus que cette page
            continue
        if v := re.search(rf"\b(?:a|sur|vers) (?P<v>{motif.pattern})", t):
            lu = {"pays": _CHEMIN_DU_PAYS[iso], "ville": _chemin(v["v"])}
            break
    if _JE_NAI_PAS_DE_DIPLOME.search(t):
        lu["rubrique"] = "sans-diplome"
    return lu if lu and _UN_TRAVAIL.search(t) and _LE_CHERCHE.search(t) else None


def sans_diplome(o: dict) -> bool:
    titre, tout = so.plie(o.get("titre")), so.plie(f"{o.get('titre')} {o.get('resume')}")
    if o.get("type") not in _POSTES:
        return False
    if _SANS_DIPLOME.search(tout):
        return True
    # Une organisation internationale demande au moins le secondaire, même à ses chauffeurs.
    return not o.get("officiel") and bool(_SUR_PLACE.search(titre)) and not _DIPLOME_DEMANDE.search(tout)


def _site(url: str) -> str:
    return re.sub(r"^www\.", "", (urlparse(str(url or "")).hostname or "").lower())


def _du_site(hote: str, noms) -> bool:
    return any(hote == n or hote.endswith("." + n) for n in noms)


# Ces sites laissent leurs avis en ligne après la clôture : sans date limite lue, une annonce y est plus probablement close qu'ouverte.
ARCHIVES = ("gouv.bj",)


# Une annonce venue d'un réseau social a été collée par quelqu'un pour le bot : elle ne sort pas du bot.
_RESEAUX = ("linkedin.com", "lnkd.in", "facebook.com", "fb.com", "fb.me", "instagram.com", "x.com", "twitter.com", "tiktok.com", "t.me", "whatsapp.com")


def reprise_permise(o: dict) -> bool:
    """Peut-on reprendre l'annonce chez nous ? Sinon, un lien seulement. `organisme` ne vaut rien ici : un site relais peut le remplir."""
    hote = _site(o.get("url"))
    return not _du_site(hote, REFUSES) and (bool(o.get("officiel")) or _du_site(hote, (*LOGICIELS_DES_EMPLOYEURS, *SITES)))


def affichable(o: dict) -> bool:
    if o.get("origine") == "web":          # trouvée par la recherche : bonne pour le bot, qui dit ses réserves. En public, seulement chez qui l'on connaît
        return reprise_permise(o)
    hote = _site(o.get("url"))
    return bool(hote) and not _du_site(hote, _RESEAUX) and hote != _site(SITE)      # les nôtres viennent de `des_recruteurs`, une fois suffit


# « Principal Biostatistician - Anywhere in Europe » n'est pas ouvert à tous : le mot doit être seul.
_PARTOUT = re.compile(r"\b(?:worldwide|anywhere in the world|work from anywhere|partout dans le monde)\b")
_LIEU_LIBRE = re.compile(r"\bremote\b|\bdistance\b|^\W*(?:worldwide|anywhere)\W*$", re.I)
_CONTACT = re.compile(r"\S+@\S+\.\w|(?:\+|\b00)?\d(?:[ .-]?\d){7,}")


def utile(o: dict) -> bool:
    if o.get("type") not in _POSTES:
        return True
    if o.get("pays") in _SERVIS:
        return True
    if o.get("officiel"):                         # un poste international s'ouvre à toute nationalité ; un poste national, non
        return not o.get("national") and o.get("scope") == "intl"
    if o.get("pays"):
        return False
    texte, employeur = f"{o.get('titre')} {o.get('resume')}", str(o.get("titre") or "").rpartition(" · ")[2]
    if employeur != o.get("titre") and not _LIEU_LIBRE.search(employeur):
        texte = texte.replace(employeur, " ")             # « Director, US/UK · Worldwide Clinical Trials » : le nom de l'employeur ne dit pas où est le poste
    return bool(_PARTOUT.search(so.plie(texte)))


def montrable(o: dict) -> bool:
    """Le tri qui ne coûte rien, fait en lisant la base : neuf postes sur dix, à l'étranger, n'ont pas leur place ici."""
    return affichable(o) and utile(o)


_SUFFIXE = re.compile(r"\s*(?:\||–|—|-|:)?\s*(?:apply (?:now|by)\b.*|how to apply\b.*|date limite\b.*|deadline\b.*)$", re.I)


def _court(t: str, n: int) -> str:
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–—|·(") + "…"


# Emplois Bénin colle ses étiquettes au titre : « EXCLUSIF Niveau BAC+5 UNOPS recrute… ».
_ETIQUETTES = re.compile(r"^(?:(?:EXCLUSIF|International|Multiple|Non Précisé|Niveau (?:BAC(?:\s?\+\s?\d)?|BEPC|CEP|CAP))\s+)+(?=\S.*\brecrute)")
_NIVEAU_COLLE = re.compile(r"Niveau (BAC|BEPC|CEP|CAP)(?:\s?(\+)\s?(\d))?")


def titre_propre(titre: str, organisme: str = "") -> str:
    t = re.sub(r"\s+", " ", str(titre or "")).strip().removesuffix("(nouvel onglet)").strip()
    t = _ETIQUETTES.sub("", t)
    if organisme and " · " in t and so.plie(t.rsplit(" · ", 1)[1]) == so.plie(organisme):
        t = t.rsplit(" · ", 1)[0]
    t = _SUFFIXE.sub("", t).strip(" -–—|·:") or t
    lettres = [c for c in t if c.isalpha()]
    if " " in t and len(t) > 12 and sum(c.isupper() for c in lettres) > 0.8 * len(lettres):
        t = t.capitalize().replace("(h/f)", "(H/F)")          # un titre tout en capitales se lit mal, et crie
    return _court(t, 130)


def _niveau_colle(titre: str) -> str:
    """« EXCLUSIF Niveau BAC+5 UNOPS recrute… » : l'étiquette sort du titre, pas ce qu'elle apprend."""
    m = _NIVEAU_COLLE.search(e[0]) if (e := _ETIQUETTES.match(re.sub(r"\s+", " ", str(titre or "")).strip())) else None
    return "" if not m else ("Bac" if m[1] == "BAC" else m[1]) + (f"+{m[3]}" if m[2] else "")


def _paru(brut) -> str:
    """Le jour de parution en ISO, "" si la source ne le dit pas. Deux écritures se croisent : celle des flux et celle des API."""
    brut = str(brut or "").strip()
    if re.match(r"20\d\d-\d\d-\d\d", brut):
        return brut[:10]
    try:
        return parsedate_to_datetime(brut).date().isoformat()
    except (TypeError, ValueError):
        return ""


def _bref(o: dict, titre: str) -> str:
    """Les premières lignes que la source donne dans son flux. "" quand elles ne disent rien de plus que le titre."""
    t = re.sub(r"\s+", " ", str(o.get("resume") or "")).strip()
    if len(t) < 60 or _CONTACT.search(t) or so.plie(t) in so.plie(titre):
        return ""
    return t if t[-1] in ".!?…" else t.rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"          # la collecte coupe à 300 signes, souvent au milieu d'un mot


def _une(o: dict) -> dict:
    """Ce que le site a le droit de savoir d'une annonce, et rien d'autre."""
    orga = re.sub(r"\s*\(via [^)]*\)$", "", str(o.get("organisme") or "")).strip()
    titre, pays = titre_propre(o["titre"], orga), o.get("pays") or ""
    villes = _villes(pays, titre, str(o.get("lieu") or o.get("resume") or ""))
    lu = intitules.lire(titre, orga, o["type"] in _POSTES, [so.plie(VILLES[v][1]) for v in villes])
    pour = [i for i in str(o.get("eligibles") or "").split(",") if i]
    direct, rayon = bool(o["url"]) and not reprise_permise(o), genres.rayon(titre, o["type"], _site(o["url"]))
    return {
        "a_savoir": [] if direct else fiches.a_savoir(fiches.lire(o.get("conditions"))), "direct": direct, "bref": "" if direct else _bref(o, titre), "niveau": _niveau_colle(o["titre"]),
        "id": str(o["id"])[:12], "titre": titre, "organisme": orga, "type": o["type"], "rayon": rayon, "genre": _GENRES[rayon],
        "pays": pays, "lieu": so.nom_pays(pays), "fin": o.get("deadline_iso") or "", "vue": str(o.get("created_at") or "")[:19], "paru": _paru(o.get("date")),
        "pour": pour, "nationaux": bool(o.get("_nationaux")), "source": _site(o["url"]), "url": o["url"], "villes": villes, "sans_diplome": sans_diplome(o), "guichet": o.get("_guichet") or "",
        "familles": sorted({_FAMILLE_DE[m] for m in pertinence.metiers_du_titre(titre)}) if rayon != "subvention" else [],
        "poste": lu.poste, "employeur": lu.employeur, "endroit": lu.ville, "maison": intitules.maison(lu.employeur, pays), "ligne": str(o["id"])[:12],
    }


_DETAILS = (("contrat", "Contrat"), ("description", "Missions"), ("profil_recherche", "Profil recherché"), ("remuneration", "Rémunération"))


# Une affiche annonce aussi une bourse ou une formation. Le début de la case compte, pas un mot au milieu : « formateur en bureautique » est un emploi.
_NATURES = (("alternance", r"\balternan|\bcontrat d.apprentissage"), ("stage", r"\bstage|\bstagiaire|\bapprenti"), ("formation", r"^formation\b"), ("bourse", r"^bourse"), ("benevolat", r"^benevol"))


def des_recruteurs(deposees: list) -> list:
    """Les annonces déposées chez nous et validées. Le contact ne sort pas : le bot le donne à qui le demande."""
    out = []
    for o in deposees:
        t = re.sub(r"\s+", " ", str(o.get("titre") or "")).strip()
        pays = (so.pays_dans(str(o.get("lieu") or ""), phrase=False) or [""])[0]
        nature = so.plie(f"{o.get('contrat')} {t}")
        typ = next((x for x, motif in _NATURES if re.search(motif, nature)), "emploi")
        if t and not _CONTACT.search(f"{t} {o.get('entreprise')}"):
            out.append({**_une({"id": f"r{o['id']}", "titre": t, "organisme": o.get("entreprise"), "type": typ, "pays": pays, "url": "",
                                "lieu": o.get("lieu"), "resume": f"{o.get('description')} {o.get('profil_recherche')}",
                                "deadline_iso": o["fin"], "created_at": o.get("decided_at")}), "source": "NexMove", "affiche": o.get("recruiter_channel") == "affiche",
                        "details": [{"nom": nom, "texte": texte} for cle, nom in _DETAILS
                                    if (texte := str(o.get(cle) or "").strip()) and not _CONTACT.search(texte) and so.plie(texte) not in ("non precise", "-", "passer")]})
    return out


_JUGEES: dict = {}          # empreinte de l'annonce telle qu'elle est en base, ce jour-là -> ce que la page en montre, ou None


def _juger(o: dict, jour: date) -> dict | None:
    """Ce que la page montre de cette annonce, None si elle n'y a pas sa place."""
    titre, url = str(o.get("titre") or ""), str(o.get("url") or "")
    if (o.get("type") not in (*_POSTES, *_PROGRAMMES) or not montrable(o) or not annonces._opp_quality_ok(o)
            or pertinence.pas_une_offre(titre, url) or annonces._est_page_de_liste(titre, url) or fiches.est_une_liste(titre, o["type"] in _POSTES)
            or _CONTACT.search(titre) or annonces.signaux_arnaque_offre(o)):
        return None
    ferme = so.restreint(o) if o["type"] in _POSTES else ""
    if ferme == "interne":        # « Open to affected staff only » : personne, parmi nos lecteurs, ne peut y postuler
        return None
    # Relue ici : le lecteur de dates progresse, et une annonce rangée avant lui garde une case vide.
    fin = o.get("deadline_iso") or _echeance_de_loffre(titre, str(o.get("resume") or ""))
    if fin < jour.isoformat() if fin else _du_site(_site(url), ARCHIVES):
        return None
    return _une({**o, "deadline_iso": fin, "_nationaux": ferme == "nationaux"})


def choisir(pool: list, jour: date) -> list:
    """Les offres du pool que tout le monde peut voir, sans doublon, le plus récent d'abord.

    Une annonce n'est jugée qu'une fois par jour, et de nouveau si sa ligne change : le 30/12/2026, avec 8 119 offres au lieu de 1 800, tout rejuger
    prenait plus de temps que le site n'en accorde à l'API, et `/offres` répondait « reviennent bientôt »."""
    global _JUGEES
    out, vus, jugees = [], set(), {}
    # Les annonces reprises d'abord : quand deux sites publient la même, on garde celle qu'on peut montrer.
    for o in sorted(sorted(pool, key=lambda x: str(x.get("created_at") or ""), reverse=True), key=lambda x: not reprise_permise(x)):
        ligne = hash((jour, *map(str, o.items())))      # l'empreinte, pas le texte : le serveur a 2 Go
        jugees[ligne] = une = _JUGEES[ligne] if ligne in _JUGEES else _juger(o, jour)
        if une and (cle := (so.plie(une["titre"]), une["pays"], une["genre"])) not in vus:
            vus.add(cle)
            out.append(une)
    _JUGEES = jugees                                    # celles qui ont quitté la base ne restent pas en mémoire
    return sorted(_sans_copies(out), key=lambda x: x["vue"], reverse=True)


def _meme_programme(a: dict, b: dict) -> bool:
    """Deux annonces qui portent le même nom de programme : la même ? Un niveau, un pays, une année ou une date limite qui diffère, et ce sont deux appels.
    Un site qui publie deux titres publie deux appels : « Bourse d'excellence IMT Atlantique » en a un par master."""
    if a["source"] == b["source"] or a["niveaux"] != b["niveaux"] or any(a[k] and b[k] and not a[k] & b[k] for k in ("pays", "annees")) or (a["fin"] and b["fin"] and a["fin"] != b["fin"]):
        return False
    petit = min(a["reste"], b["reste"], key=len)
    return len(a["nom"]) > 1 or not petit or 2 * len(a["reste"] & b["reste"]) >= len(petit)       # « Google » seul ne désigne rien : la suite du titre tranche


def _sans_copies(offres: list) -> list:
    """Le même poste relevé chez l'employeur et sur trois sites qui le relaient : une offre, et la date limite que l'un des trois donne.

    Le 2 janvier 2027, Orabank prenait cinq lignes de la page du Bénin pour deux postes."""
    gardees, chez = [], {}

    def rang(o):
        """Celle qui nomme le poste, celle qu'on a le droit de reprendre, puis celle que l'employeur publie sur son propre site."""
        return not o["poste"], o["direct"], o["maison"].replace(" ", "")[:8] not in o["source"].replace("-", "")
    for o in sorted(offres, key=rang):
        emploi = o["type"] in _POSTES
        nom, reste = ("", "") if emploi else intitules.nom_du_programme(o["titre"])
        trait = {"mots": intitules.mots(o["poste"]), "fin": o["fin"], "villes": o["villes"], "source": o["source"], "langue": pertinence.langue_du_titre(o["poste"] or o["titre"])} if emploi else {
            "nom": nom, "reste": reste, "fin": o["fin"], "source": o["source"], "niveaux": set(fiches.niveaux(o["titre"])), "pays": set(so.pays_dans(o["titre"], phrase=False)), "annees": set(re.findall(r"\b20\d\d\b", o["titre"]))}
        cle = (o["maison"], o["pays"], o["genre"]) if emploi else nom
        if not cle or emploi and not o["maison"]:
            gardees.append(o)
            continue
        memes = chez.setdefault(cle, [])
        if deja := next((x for x in memes if (intitules.meme_annonce if emploi else _meme_programme)(x[0], trait)), None):
            lu, garde = deja
            if o["fin"] and not garde["fin"]:
                lu["fin"] = garde["fin"] = o["fin"]
            if o["poste"] and emploi and lu["langue"] == trait["langue"] and intitules.aplati(garde["titre"]) and not intitules.aplati(o["titre"]):
                garde.update({k: o[k] for k in ("titre", "poste", "familles")})
            continue
        memes.append((trait, une := dict(o)))           # une copie : la date reçue d'une jumelle ne s'écrit pas dans ce qui est gardé d'un jour à l'autre
        gardees.append(une)
    for o in gardees:
        if o["type"] in _POSTES and o["maison"] and o["poste"] and o["pays"] and not o["direct"]:       # une annonce qu'on ne reprend pas n'a pas de page où dire le reste
            o["ligne"] = "|".join((o["maison"], o["pays"], o["genre"], o["fin"], *sorted(intitules.mots(o["poste"]))))
    return gardees


# ── Une page ─────────────────────────────────────────────────────────────────────────────────

def lire_chemin(chemin: str) -> dict | None:
    """« benin/informatique » → {pays, ville, famille, rubrique}, chacun une fois au plus. None pour une adresse qui n'existe pas."""
    lu = {}
    for m in [_ANCIENS.get(x, x) for x in str(chemin or "").lower().split("/") if x]:
        quoi = ("rubrique" if m in RUBRIQUES else "famille" if m in FAMILLES else "pays" if m in PAYS or m == AILLEURS else "ville" if m in VILLES else "")
        if not quoi or quoi in lu:
            return None
        lu[quoi] = m
    if v := lu.get("ville"):                      # « parakou » suffit : la ville dit le pays
        if lu.setdefault("pays", _CHEMIN_DU_PAYS[VILLES[v][0]]) != _CHEMIN_DU_PAYS[VILLES[v][0]]:
            return None
    return lu if _filtres_poses(lu) <= 2 else None


def _filtres_poses(lu: dict) -> int:
    """Une ville et son pays ne font qu'un filtre."""
    return len(lu) - ("ville" in lu)


def ecrire_chemin(lu: dict) -> str:
    """Une page, une adresse : le pays, la ville, puis la rubrique, puis le métier."""
    return "/".join(lu[k] for k in ("pays", "ville", "rubrique", "famille") if lu.get(k))


def _rubriques(o: dict) -> list:
    return [r for r, (rayons, _) in RUBRIQUES.items() if o["rayon"] in rayons] + (["sans-diplome"] if o["sans_diplome"] else [])


def _repond(o: dict, lu: dict) -> bool:
    if p := lu.get("pays"):
        if o["pays"] in _SERVIS if p == AILLEURS else o["pays"] != PAYS[p]:
            return False
    if (lu.get("ville") and lu["ville"] not in o["villes"]) or (lu.get("rubrique") and lu["rubrique"] not in _rubriques(o)):
        return False
    return not lu.get("famille") or lu["famille"] in o["familles"]


CHEZ = "bj"                # là où vivent la plupart de nos lecteurs, et ce qu'on suppose quand on ne sait rien


def chez(code) -> str:
    """Le pays du visiteur s'il a sa page, sinon le Bénin."""
    code = str(code or "").strip().lower()
    return code if code in _SERVIS else CHEZ


def _rang(o: dict, ici: str = CHEZ) -> int:
    """Le pays du lecteur, ses voisins, l'Afrique, les programmes ouverts partout, puis le reste du monde. Ce qui est réservé à d'autres
    ferme la marche."""
    p, autour = o["pays"], so.proches({ici})
    if (o["pour"] and not {ici, *autour} & set(o["pour"])) or (o["nationaux"] and p != ici):
        return 5
    return 0 if p == ici else 1 if p in autour else 2 if p in _AFRIQUE else 3 if o["type"] not in _POSTES else 4


def _titre(lu: dict) -> str:
    quoi = RUBRIQUES[lu["rubrique"]][1] if lu.get("rubrique") else "Offres"
    if lu.get("famille"):
        quoi += " " + FAMILLES[lu["famille"]][1]
    if v := lu.get("ville"):
        quoi += f" {so.a_la_ville(VILLES[v][1])}"
    elif p := lu.get("pays"):
        quoi += " à l'international" if p == AILLEURS else " " + so.dans_pays(PAYS[p])
    return quoi if lu else "Offres d'emploi, stages, bourses et formations"


def _nom(cle: str, v: str) -> str:
    return (_NOM_COURT.get(v) or RUBRIQUES[v][1] if cle == "rubrique" else FAMILLES[v][0] if cle == "famille" else VILLES[v][1] if cle == "ville"
            else "International" if v == AILLEURS else so.nom_pays(PAYS[v]))


def _proximite(chemin: str, ici: str = CHEZ) -> int:
    """Le pays du lecteur et ses voisins d'abord. L'international juste après, il porte le plus d'offres."""
    p = PAYS.get(chemin, "")
    return 0 if p == ici else 2 if chemin == AILLEURS else 1 if p in so.proches({ici}) else 3


def _filtres(offres: list, lu: dict, ici: str = CHEZ) -> dict:
    """Où aller d'ici : jamais un lien vers une page vide."""
    def compte(cle, valeurs):
        reste = {k: v for k, v in lu.items() if k != cle and (cle, k) != ("pays", "ville")}
        if _filtres_poses({**reste, cle: ""}) > 2:                        # trois filtres à la fois : la page serait vide ou presque, et il y en aurait des milliers
            return []
        n = Counter(v for v, _ in dict.fromkeys((v, o["ligne"]) for o in offres if _repond(o, reste) for v in valeurs(o)))
        place = {"pays": lambda v: _proximite(v, ici), "rubrique": list(RUBRIQUES).index}.get(cle, lambda v: 0)
        return [{"chemin": ecrire_chemin({**reste, cle: v}), "nom": _nom(cle, v), "n": k, "ici": lu.get(cle) == v}
                for v, k in sorted(n.items(), key=lambda x: (place(x[0]), -x[1]))]

    return {"rubriques": compte("rubrique", _rubriques),
            "villes": compte("ville", lambda o: o["villes"]) if lu.get("pays") else [],
            "pays": compte("pays", lambda o: [_CHEMIN_DU_PAYS.get(o["pays"], AILLEURS)]),
            "metiers": compte("famille", lambda o: o["familles"])}


def _a_retirer(lu: dict) -> list:
    """Chaque filtre posé, et la page qui reste sans lui. La ville part avec son pays."""
    return [{"nom": _nom(k, v), "chemin": ecrire_chemin({x: y for x, y in lu.items() if x != k and (k, x) != ("pays", "ville")})} for k, v in lu.items() if v]


_NOTE_SANS_DIPLOME = ("L'annonce dit qu'elle n'en demande pas, ou le métier s'apprend souvent sur place. Elle peut quand même demander une expérience ou un permis : "
                      "lis-la avant de postuler.")
_NOTES = {
    "sans-diplome": _NOTE_SANS_DIPLOME,
    "programmes": "Échanges, écoles d'été, conférences, mentorats et séjours professionnels. Regarde ce que chacun prend en charge : le voyage et le logement ne sont pas toujours payés.",
    "subventions": "De l'argent pour un projet, une entreprise ou une association. Pour payer tes études, regarde les bourses.",
    "concours": "Des prix à gagner avec un texte, une photo ou un projet. Un concours de recrutement de l'État se trouve dans les emplois.",
    "recherche": "Des thèses payées et des postes de chercheur, surtout en Europe. Une thèse demande en général un master, un postdoctorat demande un doctorat.",
}
_MONTRE = ("id", "titre", "organisme", "genre", "lieu", "fin", "source", "direct")


def _reserve(o: dict) -> str:
    """« réservé à ces nationalités », ou "" quand c'est ouvert à tous ou à une longue liste que la page d'origine dira mieux."""
    if o["nationaux"] and not o["pour"]:
        return "Poste national : en principe réservé aux ressortissants" + (f" ({o['lieu']})" if o["lieu"] else " du pays")
    noms = [so.nom_pays(i) for i in o["pour"][:4]]
    return "" if not noms or len(noms) > 3 or not all(noms) else "Nationalité demandée : " + ", ".join(noms)


def _titre_montre(o: dict) -> str:
    """Le métier d'abord : l'employeur et le lieu ont leur ligne. Sans pays connu, le lieu reste dans le titre : il n'est écrit nulle part ailleurs."""
    return o["poste"] if o["type"] in _POSTES and o["poste"] and o["pays"] else o["titre"]


def _chez(o: dict) -> str:
    """L'employeur, sous le titre. D'une annonce qu'on ne reprend pas, on ne dit que ce que son titre dit. Un titre resté entier le nomme déjà."""
    qui = o["employeur"]
    dans_le_titre = bool(qui) and so.plie(qui) in so.plie(o["titre"])
    return "" if o["direct"] and not dans_le_titre or dans_le_titre and _titre_montre(o) == o["titre"] else qui


def _lieu(o: dict) -> str:
    """« Kétou, Bénin » ; « Kétou, Kilibo, Kouandé et 2 autres villes, Bénin » quand le même poste est ouvert à plusieurs endroits."""
    villes = list(dict.fromkeys(VILLES[v][1] for x in (o, *o.get("aussi", ())) for v in x["villes"]))
    if not villes and o["endroit"] and o["lieu"]:
        villes = [o["endroit"] if o["endroit"] != o["endroit"].lower() else o["endroit"].title()]
    if len(villes) != 1 and not o.get("aussi"):              # une seule annonce qui nomme deux villes ou plus : elle les dit elle-même
        return o["lieu"]
    dites = villes if len(villes) < 5 else [*villes[:3], f"{len(villes) - 3} autres villes"]
    return ", ".join(x for x in (" et ".join(x for x in (", ".join(dites[:-1]), dites[-1]) if x) if dites else "", o["lieu"]) if x)


def _a_montrer(o: dict, jour: date) -> dict:
    fin = date.fromisoformat(o["fin"]) if o["fin"] else None
    return {**{k: o[k] for k in _MONTRE}, "titre": _titre_montre(o), "chez": _chez(o), "lieu": _lieu(o), "fin_dite": _date_ecrite(fin) if fin else "",
            "bientot": bool(fin and (fin - jour).days <= 7), "reserve": _reserve(o), "guichet": o["guichet"], **({"url": o["url"]} if o["direct"] else {})}


def _chacun_son_tour(offres: list) -> list:
    """La première annonce de chaque employeur, puis la deuxième de chacun, et ainsi de suite. L'ordre reçu départage.

    Un groupe hôtelier prenait cinq des six offres du Bénin sur l'accueil (29/12/2026). Employeur inconnu : l'annonce garde sa place.
    « X recrute », sans dire pour quel poste, attend le deuxième tour : on ne sait pas s'il faut cliquer."""
    vues, rangs = {}, {}
    for o in offres:
        qui = o["maison"]
        vues[qui] = vues.get(qui, -1) + 1 if qui else 0
        rangs[o["id"]] = vues[qui] + (o["type"] in _POSTES and not o["poste"])
    return sorted(offres, key=lambda o: rangs[o["id"]])


def une_ligne(offres: list) -> list:
    """Le même poste ouvert dans plusieurs villes : une ligne, à la place de la première. Les autres la suivent dans `aussi`.

    Après les filtres, jamais avant : la page de Kilibo montre l'annonce de Kilibo."""
    lignes = {}
    for o in offres:
        lignes.setdefault(o["ligne"], []).append(o)
    return [x[0] if len(x) == 1 else {**x[0], "aussi": x[1:]} for x in lignes.values()]


def _retenues(offres: list, lu: dict, ici: str) -> list:
    trouvees = _chacun_son_tour(une_ligne([o for o in offres if _repond(o, lu)]))
    return trouvees if lu.get("pays") else sorted(trouvees, key=lambda o: _rang(o, ici))      # tri stable : le plus récent reste devant, à rang égal


def note(rubrique: str) -> str:
    """Ce qu'il faut savoir avant d'ouvrir ces annonces, "" quand le nom de la rubrique suffit."""
    return _NOTES.get(rubrique, "")


def pour_la_conversation(offres: list, jour: date) -> list:
    """Ces offres, avec le lien qu'une conversation donne : notre page, ou le site d'origine quand on ne reprend pas l'annonce."""
    return [{**_a_montrer(o, jour), "type": o["type"], "url": o["url"] if o["direct"] else f"{SITE}/o/{o['id']}"} for o in offres]


def pour_le_bot(offres: list, lu: dict, jour: date, ici: str, metier: str = "", n: int = 5) -> dict:
    """Le début de la même page, pour une conversation : d'abord les offres du métier de la personne."""
    siennes = {_FAMILLE_DE[m] for m in pertinence.metiers_du_titre(str(metier or ""))}
    trouvees = sorted(_retenues(offres, lu, ici), key=lambda o: not siennes & set(o["familles"]))
    return {"titre": _titre(lu), "total": len(trouvees), "adresse": f"{SITE}/offres/{ecrire_chemin(lu)}".rstrip("/"), "note": note(lu.get("rubrique", "")),
            "offres": pour_la_conversation(trouvees[:n], jour)}


def page(offres: list, chemin: str, numero: int, jour: date, ici: str = CHEZ) -> dict:
    lu = lire_chemin(chemin)
    if lu is None:
        return {"inconnu": True}
    trouvees = _retenues(offres, lu, ici)
    pages = max(1, -(-len(trouvees) // PAR_PAGE))
    numero = min(max(1, numero), pages)
    titre = _titre(lu)
    return {"chemin": ecrire_chemin(lu), "titre": titre, "total": len(trouvees), "page": numero, "pages": pages, "maigre": len(trouvees) < MAIGRE,
            "description": f"{titre} : {len(trouvees)} annonce{'s' if len(trouvees) > 1 else ''} encore ouverte{'s' if len(trouvees) > 1 else ''}, avec le lien vers la source"
                           " et la date limite quand elle est connue.",
            "offres": [_a_montrer(o, jour) for o in trouvees[(numero - 1) * PAR_PAGE:numero * PAR_PAGE]], "filtres": _filtres(offres, lu, ici), "retirer": _a_retirer(lu),
            "note": note(lu.get("rubrique", "")),
            # Dit au lecteur ce qui est passé devant, seulement si ce pays a au moins une offre ici.
            "dabord": so.dans_pays(ici) if not lu.get("pays") and any(o["pays"] == ici for o in trouvees) else ""}


def fiche(offres: list, ident: str, jour: date, rubriques: list | None = None) -> dict:
    """Une offre, avec son lien d'origine et deux chemins pour continuer. `rubriques` : ce qu'`extraits.tirer` a lu sur sa page."""
    o = next((x for x in offres if x["id"] == ident), None)
    if o is None:
        return {"inconnu": True}
    lu = {"pays": _CHEMIN_DU_PAYS.get(o["pays"], AILLEURS)} if o["type"] in _POSTES else {
        "rubrique": _rubriques(o)[0]}
    voisins = [lu] + ([{**lu, "ville": v} for v in o["villes"][:2]] if o["type"] in _POSTES else []) + [{**lu, "famille": f} for f in o["familles"][:2]]
    freres = [x for x in offres if x["ligne"] == o["ligne"] and x is not o and x["villes"]]
    return {**_a_montrer(o, jour), "url": o["url"], "ailleurs": [{"id": x["id"], "nom": VILLES[x["villes"][0]][1]} for x in freres[:12]], "agenda": suivi.agenda(o["titre"], o["fin"], f"{SITE}/o/{o['id']}", jour), "affiche": bool(o.get("affiche")), "details": [*(o.get("details") or rubriques or ([{"nom": "En bref", "texte": o["bref"]}] if o["bref"] else [])), *({**x, "texte": x["texte"][:1].upper() + x["texte"][1:]} for x in o["a_savoir"])],
            "voisins": [{"chemin": ecrire_chemin(v), "nom": _titre(v)} for v in voisins]}


def vignette(offres: list, quoi: str) -> dict | None:
    """Ce que l'aperçu d'un lien écrit sur son image, pour « o/<offre> » ou « offres/<chemin> ». None pour une adresse qui n'existe pas."""
    sorte, _, reste = str(quoi or "").partition("/")
    if sorte == "offres" and (lu := lire_chemin(reste)) is not None:
        return {"titre": _titre(lu), "sous": "La date limite quand elle est connue, le lien vers la source, et NexMove pour préparer ton dossier.", "puce": "Offres ouvertes"}
    o = next((x for x in offres if x["id"] == reste), None) if sorte == "o" else None
    if not o:
        return None
    fin = f"Jusqu'au {_date_ecrite(date.fromisoformat(o['fin']))}" if o["fin"] else ""
    chez = (_court(_chez(o), 60), f"À lire sur {o['source']}" if o["direct"] else "")
    return {"titre": _titre_montre(o), "sous": " · ".join(x for x in (*chez, _lieu(o), fin) if x), "puce": o["genre"]}


def plan(offres: list) -> list:
    """Les pages à donner aux moteurs : celles qui ont de quoi être lues, seules ou croisées."""
    def adresses(o):
        p, fam = _CHEMIN_DU_PAYS.get(o["pays"], AILLEURS), o["familles"]
        r = _rubriques(o)[0]
        yield from (x for v in o["villes"] for x in (f"{p}/{v}", f"{p}/{v}/{r}"))
        if o["sans_diplome"]:
            yield from ("sans-diplome", f"{p}/sans-diplome")
        yield from ("", p, r, f"{p}/{r}", *fam, *(f"{p}/{f}" for f in fam), *(f"{r}/{f}" for f in fam))
    n = Counter(a for a, _ in dict.fromkeys((a, o["ligne"]) for o in offres for a in adresses(o)))
    return sorted(a for a, k in n.items() if k >= MAIGRE)


# ── Du site au bot ───────────────────────────────────────────────────────────────────────────

_REFERENCE = re.compile(r"src_offre_([a-z0-9]{2,16})", re.I)


def reference(arg: str) -> str:
    """« src_offre_a3ce967c7d52 », porté par le bouton d'une offre du site : l'identifiant de cette offre, "" sinon."""
    m = _REFERENCE.fullmatch(str(arg or "").strip())
    return m[1].lower() if m else ""
