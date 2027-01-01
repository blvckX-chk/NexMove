"""La recherche ciblée : viser des sites précis, garder ce qu'on y trouve, préparer d'avance ce qu'on demande souvent (v5.1).

Module PUR (aucun réseau, aucune base) : `main.py` interroge le moteur, lit les pages et range.

POURQUOI PAS GOOGLE. Le Propriétaire a proposé le 31/12/2026 du « Google dorking », c'est-à-dire des opérateurs (`site:`) pour ne chercher que là
où les annonces paraissent. L'idée est bonne, la porte est fermée : robots.txt de Google interdit `/search` aux robots, et son API de recherche
n'accepte plus de nouveaux clients et s'arrête le 1er janvier 2027 (page « Custom Search JSON API », lue ce jour-là). Le moteur que le bot emploie
déjà, Tavily, sait faire la même chose, à condition de lui parler sa langue.

CE QUI NE MARCHAIT PAS. Nos requêtes portaient `site:linkedin.com/jobs OR site:…` depuis des mois, dans le TEXTE. Sa documentation ne connaît pas
cet opérateur : elle attend la liste des sites dans `include_domains`. On continue d'écrire `site:`, que tout le monde sait lire, et
`pour_le_moteur` traduit au dernier moment, à un seul endroit.
"""
from __future__ import annotations

import re
from datetime import date

import annonces
import collecte
import employeurs as emp
import fiches
import pertinence
import sources_officielles as so
from dates import _echeance_de_loffre, _echeance_du_corps

# ── 1. Viser ─────────────────────────────────────────────────────────────────────────────────

# Ces sites refusent les lecteurs automatiques : robots.txt, conditions, ou un mur (401, 403, 429). La raison de chacun est dans `catalogue.py`,
# sauf Glassdoor : ses conditions n'ont pas été lues, on s'abstient.
# Le moteur peut nous donner leur LIEN, et on le montre ; ouvrir la page à la place de la personne, non. Sans page lue, rien n'entre en base.
SANS_OUVRIR = (
    "linkedin.com", "lnkd.in", "facebook.com", "instagram.com", "indeed.com", "jooble.org", "glassdoor.com", "glassdoor.fr", "goafricaonline.com",
    "devex.com", "unjobs.org", "jobs.undp.org", "impactpool.org", "emploibenin.com", "jobbenin.com", "setondji.org", "emploi.bsmgroupe.com",
    "afriqueemplois.com", "emploisbenin.bj", "jobsbenin.org", "cdiscussion.com", "yop.l-frii.com", "unjoblink.org", "orabank.net", "unv.org",
    "smartrecruiters.com", "myworkdayjobs.com", "rekrute.com", "jobzella.com", "akhtaboot.com", "landing.jobs", "jobspresso.co", "emprego.co.mz",
    "jobsrwanda.com", "bayt.com", "gulftalent.com", "seek.com.au", "jobstreet.com", "fuzu.com", "careers24.com", "emploi.ci", "emploi.cm",
    "africawork.com", "dreamjob.ma", "jobillico.com", "charityjob.co.uk", "hellowork.com", "apec.fr", "fundsforngos.org", "coursera.org",
)


def lecture_permise(url: str) -> bool:
    hote = annonces._domain(url)
    return not emp.est_social(url) and not any(hote == s or hote.endswith("." + s) for s in SANS_OUVRIR)


# Pays que le moteur ne connaît pas, ou sous un autre nom que le nôtre (liste relevée dans sa documentation le 31/12/2026). Lui en envoyer un ferait
# refuser toute la requête ; la phrase, elle, nomme déjà le pays.
_SANS_NOM = frozenset("cd ci sz gw st sc sl xk cz sm va ag dm gd gy kn lc vc sr hk la ps tl ki mh fm nr pw sb ws to tv vu".split())
_SITE = re.compile(r"\s*(?:\bOR\s+)?\bsite:(\S+)")


def pour_le_moteur(requete: str, pays: str = "", depuis: str = "") -> dict:
    """« comptable Bénin site:.bj OR site:linkedin.com/jobs » → la phrase d'un côté, les sites de l'autre. `depuis` : day, week, month, year."""
    sites = [("*" + s if s.startswith(".") else s).lower() for s in _SITE.findall(requete)]
    out = {"query": re.sub(r"\s+", " ", _SITE.sub(" ", requete)).strip()}
    if sites:
        out["include_domains"] = list(dict.fromkeys(sites))
    if pays in so.PAYS and pays not in _SANS_NOM:
        out["country"] = so.PAYS[pays]["en"].lower()
    if depuis:
        out["time_range"] = depuis
    return out


# ── 2. Garder ────────────────────────────────────────────────────────────────────────────────

_RECRUTE = re.compile(r"\brecrut\w*|\bavis de (?:vacance|recrutement)|\boffres? d'emploi|\bappel a candidatures?|\bh/f\b|\bf/h\b|\bm/f\b|\bis hiring\b|\bvacanc(?:y|ies)\b")
_ARTICLE = re.compile(r"^(?:comment|pourquoi|quels?|quelles?|combien|how|why|what|guide|conseils?|salaires?|fiche metier|definition|modele)\b|\bmodele de (?:cv|lettre)|\bquestions? d'entretien")
# « Sciences Mentorship for Early-Career Women », avec sa date limite, passait pour un poste (vraies pages lues le 31/12/2026).
_PAS_UN_POSTE = re.compile(r"\b(?:mentor\w*|program(?:me)?s?|academy|academie|school|ecole|camp|awards?|prix|prizes?|competition|concours|challenge|conferences?|forum|"
                           r"workshops?|ateliers?|webinaires?|courses?|cours|winners?|laureats?|labs?|startups?|founders?|accelerat\w*|incubat\w*)\b")
_NUMERO = re.compile(r"\S+@\S+\.\w|(?:\+|\b00)?\d(?:[ .-]?\d){7,}")
_PARUE_DEPUIS = 30          # jours : au delà, sans date limite écrite, une page dit ce qui était vrai le mois dernier
_COUPURE = re.compile(r"\s+[|–—·-]\s+")


def titre_net(titre: str, url: str) -> str:
    """« Stagiaire comptable | Emploi Togo » → « Stagiaire comptable » : le nom du site n'est pas dans l'annonce."""
    t = re.sub(r"\s+", " ", str(titre or "")).strip()
    site = re.sub(r"[^a-z0-9]", "", annonces._domain(url).rsplit(".", 1)[0])
    while (bouts := _COUPURE.split(t)) and len(bouts) > 1:
        dernier = re.sub(r"[^a-z0-9]", "", so.plie(bouts[-1]))
        if not dernier or not (dernier in site or site in dernier):
            break
        t = t[:t.rindex(bouts[-1])].rstrip(" |–—·-")
    return t


def _genre(titre: str, url: str, fin: str) -> str:
    """Ce que le titre annonce, "" quand il ne le dit pas : ranger un article en « emploi » tromperait tous ceux qui le recevront."""
    t = so.plie(titre).replace("’", "'")
    if _ARTICLE.search(t):
        return ""
    if dit := collecte.nature(titre, url) or next((g for g, motif in emp._TYPES if re.search(motif, titre, re.I)), ""):
        return dit
    # « Développeur web » peut être un poste comme une fiche métier : la date limite tranche.
    return "emploi" if _RECRUTE.search(t) or (fin and pertinence.nomme_un_metier(t) and not _PAS_UN_POSTE.search(t)) else ""


def a_garder(titre: str, url: str, extrait: str, page: dict, jour: date) -> dict | None:
    """Une annonce trouvée sur le web, prête pour la base ; None au moindre doute.

    La personne qui cherchait l'a eue sous les yeux, avec ses réserves. Ici on décide de la servir à d'autres, qui ne l'ont pas demandée : la page
    a été lue, elle est datée, elle annonce bien un poste ou un programme, et rien n'y ressemble à une arnaque."""
    corps = str(page.get("corps") or "")
    titre = titre_net(titre, url)
    un_poste = bool(_RECRUTE.search(so.plie(titre)) or pertinence.nomme_un_metier(so.plie(titre)))
    if not page.get("ok") or not lecture_permise(url) or not annonces._opp_quality_ok({"titre": titre, "url": url}) \
            or annonces._est_page_de_liste(titre, url) or pertinence.pas_une_offre(titre, url) or fiches.est_une_liste(titre, un_poste) \
            or _NUMERO.search(titre) or annonces.signaux_arnaque_offre({"titre": titre, "resume": extrait, "description": corps}):
        return None
    try:
        parue = date.fromisoformat(page.get("date") or "")
    except ValueError:
        parue = None
    fin = _echeance_du_corps(titre, f"{extrait or ''}\n{corps}", parue) or _echeance_de_loffre(titre, str(extrait or ""))
    if fin < jour.isoformat() if fin else (not parue or (jour - parue).days > _PARUE_DEPUIS):
        return None
    genre = _genre(titre, url, fin)
    if not genre:
        return None
    # Le corps d'une page cite les pays de son menu : le titre, puis l'extrait s'il n'en nomme qu'un, puis l'adresse du site.
    cites = so.pays_dans(extrait or "")
    dans = so.pays_dans(titre, phrase=False) or (cites if len(cites) == 1 else [])
    return {"titre": titre[:180], "url": url, "resume": re.sub(r"\s+", " ", str(extrait or "")).strip()[:300], "type": genre, "scope": "both", "date": "",
            "deadline_iso": fin, "pays": dans[0] if dans else so.pays_du_site(url), "vu_le": min(parue or jour, jour).isoformat(),
            "officiel": int(so.est_officiel(url)), "origine": "web"}


# ── 3. Préparer ce qu'on demande souvent ─────────────────────────────────────────────────────
#
# On compte des DEMANDES, pas des personnes : « comptable, stage, Togo » et un nombre. Jamais la phrase, jamais qui l'a écrite. Le métier vient du
# lexique, le genre et le pays de listes fermées : un nom, un numéro ou une histoire tapés dans une recherche ne peuvent pas s'y retrouver.

_EN_ENTIER = {
    "pharmac": "pharmacien", "psycholog": "psychologue", "comptab": "comptable", "administrat": "administration", "agricult": "agriculture",
    "agronom": "agronomie", "maraich": "maraichage", "logisti": "logistique", "journalis": "journaliste",
    "graphis": "graphiste", "photograph": "photographe", "cuisin": "cuisinier", "hotel": "hotellerie", "developpeu": "developpeur",
    "economi": "economie", "traduct": "traducteur", "mathemati": "mathematiques", "architect": "architecte", "topograph": "topographe",
}
GENRES = {
    "emploi": ("offre d'emploi", "recrutement candidature", ("emploi", "ong", "both")),
    "stage": ("offre de stage", "stagiaire candidature", ("stage",)),
    "bourse": ("bourse d'études", "scholarship appel à candidatures", ("bourse", "fellowship")),
    "formation": ("formation gratuite", "inscription ouverte", ("formation",)),
    "financement": ("appel à projets subvention", "entrepreneurs candidature", ("financement", "concours")),
}


def metier_du_lexique(domaine: str) -> str:
    """Le nom commun du métier, le même pour « infirmière » et « nurse ». "" quand le lexique ne le connaît pas."""
    noms = pertinence.metiers_du_titre(domaine)
    racine = noms[0].rstrip("*") if noms else ""
    return _EN_ENTIER.get(racine, racine)


def cle(dem) -> tuple | None:
    """(métier, genre, pays) d'une `recherche.Demande`, None quand il n'en reste pas de quoi écrire une requête."""
    genre = "stage" if dem.stage else dem.type_voulu or (dem.type_mot if dem.type_mot in GENRES else "")
    metier = "" if dem.sans_sujet else metier_du_lexique(dem.domaine)
    if dem.tiers or dem.genre or dem.a_distance or genre not in GENRES or (not dem.sans_sujet and not metier):
        return None
    pays = dem.vises[0] if dem.vises else "" if genre == "bourse" else dem.candidat.get("residence") or ""
    return (metier, genre, pays) if metier or pays else None


def requete(demande: tuple, annee: int) -> str:
    metier, genre, pays = demande
    debut, fin, _ = GENRES[genre]
    return re.sub(r"\s+", " ", f"{debut} {metier} {so.nom_pays(pays) if pays else ''} {annee} {fin}").strip()


def dire(demande: tuple) -> str:
    metier, genre, pays = demande
    return " · ".join(x for x in (genre, metier, so.nom_pays(pays) if pays else "") if x)
