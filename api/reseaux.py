"""Ce qu'il y a à publier aujourd'hui sur les réseaux, écrit d'avance à partir des vraies offres (v4.99.14).

Module PUR (aucun réseau, aucune base) : `main.py` lit le pool, envoie le résultat à l'administrateur, et `story.py` dessine l'image.
C'est une personne qui publie : Meta n'ouvre aux programmes ni les chaînes WhatsApp ni les statuts.

UN JOUR, UN SUJET, pour que l'abonné sache à quoi s'attendre et que l'administrateur n'ait rien à inventer. Les offres neuves partent sur la
chaîne tous les matins (`offres_publiques.pour_la_chaine`) ; ici, ce qui s'y ajoute. Dimanche, on se repose.

TROIS RÈGLES :
- aucun texte ne promet, ne compte ni ne presse sans fait : « ferme cette semaine » se dit d'une annonce dont la date est dans les sept jours ;
- chaque lien porte le jour et le canal (`src_lundi_fb`), donc `/social bilan` dit ce qui amène du monde ;
- les conseils sont écrits une fois, ici. Un modèle d'IA qui en rédigerait un par semaine finirait par inventer une règle de visa.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import offres_publiques as op
import sources_officielles as so
from dates import _date_ecrite

NOMS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
SUJETS = {
    "lundi": "les offres qui ferment cette semaine", "mardi": "un conseil", "mercredi": "des bourses et des formations",
    "jeudi": "un sondage", "vendredi": "des emplois et des stages, le Bénin d'abord", "samedi": "une chose que NexMove sait faire",
}
CANAUX = {"story": "Statut WhatsApp", "chaine": "Chaîne WhatsApp", "fb": "Facebook", "li": "LinkedIn"}
MOTS_CLES = "#NexMove #Bénin"
# Le kit de campagne a déjà son texte ces jours-là : bilan de fin d'année, puis vœux. Les autres dates du kit tombent un mardi, un jeudi ou un
# samedi, où l'on ne propose rien pour Facebook ni LinkedIn.
JOURS_DU_KIT = {date(2026, 12, 30): "le bilan de fin d'année", date(2027, 1, 1): "les vœux"}

# (titre court de l'image, texte). Rien qui dépende d'une année, d'un pays ou d'un chiffre.
CONSEILS = (
    ("On te demande de payer pour postuler ?", "Arrête-toi là. Aucun employeur sérieux ne demande d'argent pour un recrutement. En cas de doute, envoie l'annonce à NexMove."),
    ("Reprends les mots de l'annonce", "Beaucoup de CV passent d'abord par un logiciel de tri. Quand une compétence demandée est vraie pour toi, écris-la avec les mêmes mots que l'annonce."),
    ("Relis trois choses avant d'envoyer", "La date limite, la liste des pièces demandées, et l'adresse d'envoi. Un bon dossier incomplet reste un dossier incomplet."),
    ("Prépare un exemple par compétence", "En entretien, « je suis organisé » ne prouve rien. Raconte une fois où tu l'as été : la situation, ce que tu as fait, ce que ça a donné."),
    ("Exigé, ou seulement un plus ?", "Dans une annonce, sépare ce qui est obligatoire de ce qui est souhaité. Il te manque un « plus » ? Postule quand même."),
    ("Une lettre, une raison", "Dis pourquoi ce poste, dans cette structure. Une raison précise vaut mieux qu'une page de politesses."),
    ("Un fichier qui porte ton nom", "« CV final 3.pdf » se perd dans une pile. Mets ton nom et le poste dans le nom du fichier : on te retrouve."),
    ("Pas d'expérience ? Regarde mieux", "Un stage, un commerce familial, une association, un projet d'école : si tu y as appris un geste ou tenu un rôle, ça s'écrit dans un CV."),
)
SONDAGES = (
    ("Tu cherches quoi en ce moment ?", ("Un emploi", "Un stage", "Une bourse", "Une formation")),
    ("Qu'est-ce qui te bloque le plus ?", ("Trouver les offres", "Le CV", "La lettre", "L'entretien")),
    ("Où veux-tu travailler ?", ("Au Bénin", "Ailleurs en Afrique", "Hors d'Afrique", "À distance")),
    ("Tu veux voir quoi plus souvent ici ?", ("Des emplois", "Des bourses", "Des métiers manuels", "Des conseils")),
)
SAVOIR_FAIRE = (
    ("Parle, il t'écoute", "Tu n'aimes pas écrire ? Envoie un message vocal à NexMove. Dis ton métier et où tu vis, il te répond."),
    ("Pas de CV ? Il l'écrit avec toi", "NexMove te pose des questions simples et en fait un CV. Rien n'est inventé : ce sont tes réponses."),
    ("Fais relire ton CV", "Envoie-le à NexMove et écris « relis mon CV ». Il te dit ce qui manque, propose une correction, et ne change rien sans ton accord."),
    ("Perdu dans ton orientation ?", "Six questions sur ce que tu aimes faire, et NexMove te propose des pistes de métiers et d'études."),
    ("Entraîne-toi avant le vrai", "Écris « entretien blanc » à NexMove. Il te pose les questions, tu réponds, il te dit quoi améliorer."),
    ("Ton fichier est trop lourd ?", "Envoie ton PDF à NexMove et dis-lui la taille demandée. Il le compresse pour que le site l'accepte."),
)


def code(jour: str, canal: str) -> str:
    return f"src_{jour}_{canal}"


def _lien(jour: str, canal: str) -> str:
    return f"{op.SITE}/wa/{code(jour, canal)}"


def _tour(liste, jour: date):
    """Un par semaine, dans l'ordre, puis on recommence."""
    return liste[jour.toordinal() // 7 % len(liste)]


def _pareilles(x: dict, y: dict) -> bool:
    """La même annonce publiée par trois sites, avec un titre un peu différent chaque fois. La même date limite suffit à lever un doute."""
    a, b = ({m for m in re.findall(r"[a-z0-9]{3,}", so.plie(o["titre"])) if m not in ("recrute", "pour", "des", "les", "une", "the", "for", "and")} for o in (x, y))
    part = .45 if x["fin"] and x["fin"] == y["fin"] and x["pays"] == y["pays"] else .75
    return bool(a and b) and len(a & b) >= max(2, part * min(len(a), len(b)))


def _place(o: dict, sujet: str) -> int:
    """Un poste au Togo intéresse un voisin. Une bourse donnée par un pays est le plus souvent pour les siens : celles du Bénin et celles
    ouvertes partout passent devant."""
    if sujet == "mercredi":
        return 0 if o["pays"] == op.CHEZ else 1 if not o["pays"] else 2
    return op._rang(o)


def _sans_double(offres: list, combien: int, par_site: int = 5, deja: list = ()) -> list:
    """Les premières, sans deux fois la même annonce (`deja` : celles qu'on montre à côté) ni trop d'annonces du même site."""
    out = []
    for o in offres:
        if len(out) == combien:
            break
        if sum(g["source"] == o["source"] for g in out) < par_site and not any(_pareilles(o, g) for g in (*deja, *out)):
            out.append(o)
    return out


def _offres_du_sujet(offres: list, jour: date, sujet: str) -> list:
    """Cinq offres du sujet au plus, les plus proches du Bénin d'abord. Celles qu'on réserve à d'autres pays ne sont jamais mises en avant."""
    ici = [o for o in offres if op._rang(o) < 5 and (not o["fin"] or o["fin"] > jour.isoformat())]
    if sujet == "lundi":
        bout = (jour + timedelta(days=7)).isoformat()
        choix = sorted((o for o in ici if o["fin"] and o["fin"] <= bout and op._rang(o) < 4), key=lambda o: (_place(o, sujet), o["fin"]))
        return _sans_double(op._chacun_son_tour(choix), 5)
    voulus = [o for o in ici if (o["type"] not in op._POSTES) == (sujet == "mercredi")]
    semaine = (jour - timedelta(days=7)).isoformat()
    neuves, autres = [o for o in voulus if o["vue"] > semaine], [o for o in voulus if o["vue"] <= semaine]
    k = jour.toordinal() // 7 * 5 % len(autres) if autres else 0          # une semaine sans rien de neuf ne remontre pas les mêmes
    choix = op._chacun_son_tour(sorted(neuves + autres[k:] + autres[:k], key=lambda o: _place(o, sujet)))
    if sujet != "mercredi":
        return _sans_double(choix, 5)
    # Une date connue d'abord, et trois bourses au plus : cinq cours en ligne du même site prenaient toute la place.
    choix.sort(key=lambda o: (_place(o, sujet), not o["fin"]))
    bourses = _sans_double([o for o in choix if o["genre"] == "Bourse"], 5, 2)
    return (bourses[:3] + _sans_double([o for o in choix if o["genre"] != "Bourse"], 2, 1, bourses) + bourses[3:])[:5]


def _details(o: dict, sans_annee: bool = False) -> str:
    fin = f"jusqu'au {_date_ecrite(date.fromisoformat(o['fin']))}" if o["fin"] else ""
    fin = fin[:-5] if sans_annee else fin
    return " · ".join(x for x in (o["lieu"] or ("" if o["type"] in op._POSTES else o["genre"]), fin, f"sur {o['source']}" if o["direct"] else "") if x)


_TITRES = {"lundi": ("*Elles ferment* cette semaine", "📅 Ces offres ferment cette semaine"),
           "mercredi": ("*Bourses* et *formations* ouvertes", "🎓 Des bourses et des formations encore ouvertes"),
           "vendredi": ("*Emplois* et *stages* ouverts", "💼 Des emplois et des stages encore ouverts")}


def programme(offres: list, jour: date) -> dict | None:
    """Ce qu'il y a à publier ce jour-là, en plus des offres du matin. None : rien (dimanche, ou jour déjà pris par le kit).

    {jour, sujet, image: {titre, lignes | texte, choix}, textes: [(canal, texte)]}. Les astérisques d'un titre d'image marquent la couleur."""
    nom = NOMS[jour.weekday()]
    if nom == "dimanche" or jour in JOURS_DU_KIT:
        return None
    if nom in _TITRES:
        choix = _offres_du_sujet(offres, jour, nom)
        if len(choix) < 2 and nom == "lundi":              # rien ne ferme bientôt : on ne l'invente pas, on montre ce qui est ouvert
            nom, choix = "vendredi", _offres_du_sujet(offres, jour, "vendredi")
        if len(choix) >= 2:
            return _des_offres(nom, choix)
        nom = "mardi"
    if nom == "jeudi":
        question, reponses = _tour(SONDAGES, jour)
        return {"jour": nom, "sujet": SUJETS[nom], "image": {"titre": question, "choix": reponses},
                "textes": [("story", f"{question} Réponds sur la chaîne : {op.SITE}/chaine"),
                           ("chaine", f"📊 {question}\n\n" + "\n".join(reponses))]}
    titre, texte = _tour(CONSEILS if nom == "mardi" else SAVOIR_FAIRE, jour)
    signe = "💡" if nom == "mardi" else "🤖"
    return {"jour": nom, "sujet": SUJETS[nom], "image": {"titre": titre, "texte": texte},
            "textes": [("story", f"{titre}\n{_lien(nom, 'story')}"), ("chaine", f"{signe} *{titre}*\n\n{texte}\n\nÉcris à NexMove : {_lien(nom, 'chaine')}")]}


def _des_offres(nom: str, choix: list) -> dict:
    image, tete = _TITRES[nom]
    lignes = "\n\n".join(f"▪️ {op._court(o['titre'], 90)}" + (f"\n{d}" if (d := _details(o)) else "") + f"\n{op.SITE}/o/{o['id']}" for o in choix)

    def post(canal):
        return (f"{tete}\n\n{lignes}\n\nToutes les offres ouvertes : {op.SITE}/offres\n\n"
                f"Pour un CV, une lettre ou une offre qui te ressemble, écris à NexMove : {_lien(nom, canal)}" + (f"\n\n{MOTS_CLES}" if canal in ("fb", "li") else ""))
    # Les offres du mercredi et du vendredi sont déjà passées sur la chaîne le matin de leur arrivée. Une date qui approche mérite un rappel.
    chaine = [("chaine", post("chaine"))] if nom == "lundi" else []
    return {"jour": nom, "sujet": SUJETS[nom], "image": {"titre": image, "lignes": [(op._court(o["titre"], 74), _details(o, True), o["genre"]) for o in choix[:4]]},
            "textes": [("story", f"{tete}. Le détail et les autres : {op.SITE}/offres"), *chaine, ("fb", post("fb")), ("li", post("li"))]}


def semaine(jour: date) -> str:
    """Le programme des sept jours qui viennent, pour l'administrateur."""
    lignes = []
    for d in (jour + timedelta(days=i) for i in range(7)):
        nom = NOMS[d.weekday()]
        quoi = "repos" if nom == "dimanche" else JOURS_DU_KIT[d] + ", déjà dans le kit" if d in JOURS_DU_KIT else SUJETS[nom]
        ou = "" if nom == "dimanche" or d in JOURS_DU_KIT else " → statut, " + ("chaîne, " * (nom == "lundi") + "Facebook, LinkedIn" if nom in _TITRES else "chaîne")
        lignes.append(f"• *{nom.capitalize()} {d.day}* : {quoi}{ou}")
    return "\n".join(lignes)


def bilan(stats: list) -> list:
    """[(nom lisible, arrivées, profils complets)] pour nos seuls liens, les plus utiles d'abord. `stats` vient de `sources_stats`."""
    noms = {code(j, c): f"{CANAUX[c]}, {j}" for j in SUJETS for c in CANAUX} | {"src_chaine_wa": "Chaîne WhatsApp, offres du matin"}
    return sorted(((noms[s["source"]], s["total"], s["onboarded"]) for s in stats if s["source"] in noms), key=lambda x: (-x[1], x[0]))
