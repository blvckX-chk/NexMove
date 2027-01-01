"""Ce qu'il y a à publier aujourd'hui sur les réseaux, écrit d'avance à partir des vraies offres (v4.99.14) et de `rubriques.py` (v4.99.15).

Module PUR (aucun réseau, aucune base) : `main.py` lit le pool, envoie le résultat à l'administrateur, et `story.py` dessine l'image.
C'est une personne qui publie : Meta n'ouvre aux programmes ni les chaînes WhatsApp ni les statuts.

UN JOUR, UN SUJET, pour que l'abonné sache à quoi s'attendre et que l'administrateur n'ait rien à inventer. Les offres neuves partent sur la
chaîne à midi, et certains soirs (`chaine.py`) ; ici, ce qui s'y ajoute. Dimanche, on se repose.

TROIS RÈGLES :
- aucun texte ne promet, ne compte ni ne presse sans fait : « ferme cette semaine » se dit d'une annonce dont la date est dans les sept jours ;
- chaque lien porte le jour et le canal (`src_lundi_fb`), donc `/social bilan` dit ce qui amène du monde ;
- les conseils, métiers et questions sont écrits et relus une fois, dans `rubriques.py`, jamais rédigés par un modèle d'IA le matin même.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import arrivees
import offres_publiques as op
import rubriques
import sources_officielles as so
from dates import _date_ecrite

NOMS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
SUJETS = {
    "lundi": "les offres qui ferment cette semaine", "mardi": "un conseil pour candidater", "mercredi": "des bourses et des formations",
    "jeudi": "la parole à tes abonnés", "vendredi": "des emplois et des stages, le Bénin d'abord", "samedi": "l'orientation et les métiers",
}
CANAUX = {"story": "Statut WhatsApp", "chaine": "Chaîne WhatsApp", "fb": "Facebook", "li": "LinkedIn"}
MOTS_CLES = "#NexMove #Bénin"
# Le kit de campagne a déjà son texte ces jours-là : bilan de fin d'année, puis vœux.
JOURS_DU_KIT = {date(2026, 12, 30): "le bilan de fin d'année", date(2027, 1, 1): "les vœux"}
# Et ces jours-là il occupe seulement un canal ou deux. Deux publications le même jour au même endroit se volent leurs lecteurs.
PRIS_PAR_LE_KIT = {date(2027, 1, 5): ("fb",), date(2027, 1, 9): ("fb", "story"), date(2027, 1, 12): ("fb",), date(2027, 1, 16): ("fb",),
                   date(2027, 1, 21): ("fb", "story"), date(2027, 1, 26): ("fb", "story")}
# Du 2 au 8 janvier, le kit a aussi les messages de la chaîne, écrits et vérifiés à la main. Le bot se tait à ces heures-là : deux textes à la même heure,
# et le Propriétaire ne sait plus lequel poster. Après, il ne reprend aucune de ces offres : les abonnés les ont déjà lues.
KIT_DE_LA_CHAINE = (date(2027, 1, 2), date(2027, 1, 8))
OFFRES_DU_KIT = frozenset(("07847a1fbb90 0853b7f5edf7 0954e9bf8dea 0c1c0fc2598e 11120cf4a94c 1d2614f4cbde 2264096d4f03 27d3da16feec 2aa402507902 2ad443439306 "
                          "2f6b5a2370fb 36cb88b2ba12 39ed7c74bf49 465690929679 49b79596d919 58348d6c680c 5db49e137f77 6199a733e208 63d235851d54 65b130cf845d "
                          "6b437dce7f1c 6dab77cef452 6e5a75b3655e 73208e234552 741d7bac1a64 7623073da532 84182f4be3d2 8a4435a47044 96dfe7708579 9a9e0ffcdae5 "
                          "a15c332bbad8 a4b49ca58250 a6b298902a8d a6c82a1e86b9 abd1dc2c8d3f b1fb7b1d886e b31a6e8b9079 b925f60a44f4 c231e83a8a48 c350cbf7f363 "
                          "cf8494e256ae d2088a209223 d934fd9b61df db2d63e437b7 e12042d767c7 e214dfeb9459 e427b4220452 e7b1620afe94 ec0b41b92d98 f963f94717dc "
                          "ff6ed8e1c75b").split())
# Où part chaque jour. LinkedIn ne reçoit que ce qui parle de travail : un sondage ou un coup de pouce y tombe à plat.
OU = {"lundi": ("story", "chaine", "fb", "li"), "mardi": ("story", "chaine", "fb", "li"), "mercredi": ("story", "fb", "li"),
      "jeudi": ("story", "chaine", "fb"), "vendredi": ("story", "fb", "li"), "samedi": ("story", "chaine", "fb")}
# À quelle heure chaque canal se publie, heure du Bénin : celles du kit de campagne, pour que les deux rappels tombent ensemble. Demande du
# Propriétaire (30/12/2026) : recevoir chaque texte au moment de le poster, pas tout à l'aube.
MOMENTS = {7: ("story", "chaine"), 9: ("li",), 18: ("fb",)}
MOMENT_CHAINE = next(h for h, canaux in MOMENTS.items() if "chaine" in canaux)
_RETARD = 2                # heures : après un redémarrage, on envoie encore. Au-delà, un texte arrivé trop tard dérange plus qu'il n'aide.
SIGNES = {"Conseil": "💡", "Astuce": "✏️", "Petit lexique": "📖", "Attention": "⚠️", "Idée reçue": "🤔", "Question": "💬", "Exercice": "📝",
          "Métier à découvrir": "🛠️", "Coup de pouce": "🤝", "Orientation": "🧭", "Avec NexMove": "📱"}


def code(jour: str, canal: str) -> str:
    return f"src_{jour}_{canal}"


def _lien(jour: str, canal: str) -> str:
    return f"{op.SITE}/wa/{code(jour, canal)}"


def _tour(liste, jour: date, autre: int = 0):
    """Un par semaine, dans l'ordre, puis on recommence. `autre` en prend un à l'opposé : celui de la semaine prochaine doit rester neuf."""
    return liste[(jour.toordinal() // 7 + (len(liste) // 2 + autre - 1 if autre else 0)) % len(liste)]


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
    voulus = [o for o in ici if (o["type"] not in op._POSTES) == (sujet == "mercredi") and o["rayon"] != "recherche"]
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


def montrees_sur_la_chaine(offres: list, jour: date) -> list:
    """Les offres que la rubrique du matin met sur la chaîne ce jour-là : le message de midi en choisit d'autres."""
    nom = NOMS[jour.weekday()]
    return _offres_du_sujet(offres, jour, nom) if nom in _TITRES and "chaine" in OU[nom] and not du_kit(jour, MOMENT_CHAINE) else []


def _details(o: dict, sans_annee: bool = False) -> str:
    fin = f"jusqu'au {_date_ecrite(date.fromisoformat(o['fin']))}" if o["fin"] else ""
    fin = fin[:-5] if sans_annee else fin
    return " · ".join(x for x in (o["lieu"] or ("" if o["type"] in op._POSTES else o["genre"]), fin, f"sur {o['source']}" if o["direct"] else "") if x)


_TITRES = {"lundi": ("*Elles ferment* cette semaine", "📅 Ces offres ferment cette semaine"),
           "mercredi": ("*Bourses* et *formations* ouvertes", "🎓 Des bourses et des formations encore ouvertes"),
           "vendredi": ("*Emplois* et *stages* ouverts", "💼 Des emplois et des stages encore ouverts")}


def programme(offres: list, jour: date, autre: int = 0) -> dict | None:
    """Ce qu'il y a à publier ce jour-là, en plus des offres du matin. None : rien (dimanche, ou jour déjà pris par le kit).

    {jour, sujet, image: {titre, lignes | texte | choix}, textes: [(canal, texte)]}. Les astérisques d'un titre d'image marquent la couleur.
    `autre` : 1, 2, 3… pour une autre proposition le même jour."""
    nom = NOMS[jour.weekday()]
    if nom == "dimanche" or jour in JOURS_DU_KIT:
        return None
    ou = [c for c in OU[nom] if c not in PRIS_PAR_LE_KIT.get(jour, ())]
    if nom not in _TITRES:
        return _rubrique(nom, _tour(rubriques.PAR_JOUR[nom], jour, autre), ou)
    for _ in range(autre):                                 # les suivantes, sans remontrer celles qu'il vient d'écarter
        vues = _offres_du_sujet(offres, jour, nom)
        offres = [o for o in offres if o not in vues]
    if len(choix := _offres_du_sujet(offres, jour, nom)) >= 2:
        return _des_offres(nom, choix, ou, _tour(rubriques.OUVERTURES[nom], jour, autre))
    if nom == "lundi" and len(choix := _offres_du_sujet(offres, jour, "vendredi")) >= 2:      # rien ne ferme bientôt : on ne l'invente pas
        return _des_offres("vendredi", choix, ou)
    return _rubrique("mardi", _tour(rubriques.MARDI, jour, autre + 1), ou)


def _entre(titre: str) -> str:
    return titre if titre.startswith("«") else f"« {titre} »"


def _rubrique(nom: str, r: tuple, ou: list) -> dict:
    rubrique, titre, *reste = r
    if rubrique == "Sondage":
        image, reponses = {"rubrique": rubrique, "titre": titre, "choix": reste[0]}, "\n".join(reste[0])
        textes = {"story": f"{titre} Réponds sur la chaîne : {op.SITE}/chaine", "chaine": f"📊 {titre}\n\n{reponses}",
                  "fb": f"📊 {titre}\n\n{reponses}\n\nDis-le en commentaire, et raconte-nous où tu en es.\n\n{MOTS_CLES}"}
    else:
        accroche, suite, appel = reste
        image, tete = {"rubrique": rubrique, "titre": titre, "texte": accroche}, f"{SIGNES[rubrique]} {rubrique}"
        fin = appel if appel[-1] in ".!?" else appel + " :"
        textes = {"story": f"{fin}\n{_lien(nom, 'story')}", "chaine": f"{tete}\n*{titre}*\n\n{accroche}\n\n{suite}\n\n{fin}\n{_lien(nom, 'chaine')}"}
        textes |= {c: f"{tete} : {titre}\n\n{accroche}\n\n{suite}\n\n{fin}\n{_lien(nom, c)}\n\n{MOTS_CLES}" for c in ("fb", "li")}
    return {"jour": nom, "sujet": f"{SUJETS[nom]} ({rubrique.lower()}, {_entre(titre)})", "image": image, "sondage": rubrique == "Sondage",
            "textes": [(c, textes[c]) for c in ou if c in textes]}


def _des_offres(nom: str, choix: list, ou: list, ouverture: str = "") -> dict:
    image, tete = _TITRES[nom]
    lignes = "\n\n".join(f"▪️ {op._court(o['titre'], 90)}" + (f"\n{d}" if (d := _details(o)) else "") + f"\n{op.SITE}/o/{o['id']}" for o in choix)

    def post(canal):
        if canal == "story":
            return f"{tete}. Le détail et les autres : {op.SITE}/offres"
        return ("\n\n".join(x for x in (tete, ouverture, lignes) if x) + f"\n\nToutes les offres ouvertes : {op.SITE}/offres\n\n"
                f"Tu veux de l'aide pour le CV ou la lettre ? Écris à NexMove : {_lien(nom, canal)}" + (f"\n\n{MOTS_CLES}" if canal in ("fb", "li") else ""))
    return {"jour": nom, "sujet": SUJETS[nom], "image": {"titre": image, "lignes": [(op._court(o["titre"], 74), _details(o, True), o["genre"]) for o in choix[:4]]},
            "sondage": False, "textes": [(c, post(c)) for c in ou]}


def moment(ici: datetime) -> int | None:
    """L'heure de publication en cours, None entre deux. `ici` : heure du Bénin."""
    return next((h for h in MOMENTS if h <= ici.hour < h + _RETARD), None)


def du_kit(jour: date, heure: int) -> str:
    """Ce que le kit publie à cette heure, "" si c'est à nous. Le kit est privé et ce dépôt public : on dit qu'il a le texte, sans le lien."""
    if jour in JOURS_DU_KIT:
        return JOURS_DU_KIT[jour]
    pris = [CANAUX[c] for c in MOMENTS[heure] if c in PRIS_PAR_LE_KIT.get(jour, ())]
    return " et ".join(pris)


def le_kit_a_la_chaine(jour: date) -> bool:
    debut, fin = KIT_DE_LA_CHAINE
    return jour in JOURS_DU_KIT or debut <= jour <= fin


def programme_attendu(jour: date, heure: int) -> bool:
    """Avons-nous un texte à donner à cette heure ? LinkedIn n'a rien le jeudi : ce silence-là n'est pas une panne."""
    if jour in JOURS_DU_KIT:
        return heure == min(MOMENTS)                       # un seul rappel : le kit a l'heure de chaque canal
    nom = NOMS[jour.weekday()]
    return nom != "dimanche" and any(c in OU[nom] for c in MOMENTS[heure])


def semaine(jour: date) -> str:
    """Le programme des sept jours qui viennent, pour l'administrateur."""
    lignes = []
    for d in (jour + timedelta(days=i) for i in range(7)):
        nom = NOMS[d.weekday()]
        if nom == "dimanche" or d in JOURS_DU_KIT:
            lignes.append(f"• *{nom.capitalize()} {d.day}* : " + ("repos" if nom == "dimanche" else JOURS_DU_KIT[d] + ", déjà dans le kit"))
            continue
        quoi = SUJETS[nom] if nom in _TITRES else (r := _tour(rubriques.PAR_JOUR[nom], d))[0].lower() + ", " + _entre(r[1])
        pris = PRIS_PAR_LE_KIT.get(d, ())
        lignes.append(f"• *{nom.capitalize()} {d.day}* : {quoi} → " + ", ".join(CANAUX[c] for c in OU[nom] if c not in pris)
                      + (" (le kit s'occupe de " + " et ".join(CANAUX[c] for c in pris) + ")" if pris else ""))
    return "\n".join(lignes)


def bilan(stats: list) -> list:
    """[(nom lisible, arrivées, profils complets)] pour nos seules publications, celles d'ici et celles du kit, les plus utiles d'abord.
    `stats` vient de `sources_stats`."""
    lues = [("Chaîne WhatsApp, offres du matin" if s["source"] == "src_chaine_wa" else arrivees.nom(s["source"]), s["total"], s["onboarded"]) for s in stats]
    return sorted((x for x in lues if x[0]), key=lambda x: (-x[1], x[0]))
