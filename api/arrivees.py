"""D'où vient la personne, dit avec ses mots à elle (v4.99.16).

Un lien du site ou d'un post ouvre WhatsApp avec un message déjà écrit, que la personne envoie elle-même. Jusqu'au 30/12/2026 il finissait par
« (réf. src_tous_webherowa) » : le Propriétaire rapporte que « les gens trouvent ça bizarre », et ils ont raison. Un code dans SA bouche,
qu'elle ne comprend pas, ressemble à une arnaque.

C'est maintenant une phrase qu'elle aurait pu écrire : « J'ai vu la publication du 12 janvier sur Facebook. » Elle dit la même chose que le code
`src_jan_fb_1201`, dans les deux sens, et rien n'est caché. Le suivi (`/srcstats`, `/social bilan`) ne perd donc rien.

SOURCE UNIQUE : le site écrit la phrase, le bot la lit. `scripts/gen-arrivees.py` en tire `vigie/arrivees.mjs`, et un test compare les deux sur tous
les codes. Ni « tu » ni « vous » dans ces phrases : le bot répond sur le ton de la personne, et celui-ci serait le nôtre.
"""
from __future__ import annotations

import re

MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
_ABREGES = "jan fev mar avr mai jun jul aou sep oct nov dec".split()            # ceux du kit de campagne
SEMAINE = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
SITE = "https://nexmove.blvckunlimited.space"
BONJOUR = "Bonjour NexMove 👋 "

# Un bouton du site, une phrase. Deux boutons ne disent pas la même chose, sinon on ne saurait plus lequel fait venir du monde.
PHRASES = {
    "src_site_wa": "Je viens du site.",
    "src_tous_webherowa": "Je découvre NexMove sur le site.",
    "src_tous_webmenu": "Je viens du site NexMove.",          # bouton retiré de l'en-tête le 31/12/2026 ; des pages gardées en mémoire l'ont encore
    "src_tous_webpiedwa": "J'ai visité le site NexMove.",
    "src_tous_webfinwa": "J'ai lu la page d'accueil du site.",
    "src_tous_webbandeau": "J'ai vu l'annonce en haut du site.",
    "src_tous_webgratuit": "J'ai vu sur le site que je peux commencer gratuitement.",
    "src_tous_webavis": "J'ai lu les avis sur le site.",
    "src_tous_webccmwa": "J'ai lu « Comment ça marche » sur le site.",
    "src_tous_weboffres": "J'ai vu les offres sur le site.",
    "src_offres": "J'ai regardé la page des offres.",
    "src_tous_weborientation": "Je cherche ma voie, je viens de la page orientation.",
    "src_tous_webguides": "J'ai lu les guides sur le site.",
    "src_tous_webguidefrance": "J'ai lu le guide sur les études en France.",
    "src_tous_webguidecv": "J'ai lu le guide sur le CV.",
    "src_tous_webguidebourse": "J'ai lu le guide sur les bourses.",
    "src_tous_webtesteurs": "Je veux bien tester NexMove.",
    "src_tous_web404": "Je cherchais une page du site.",
    "src_recr_webrecruteurs": "Je recrute, je viens de la page recruteurs.",
    "src_recr_webrecruteursfin": "Je recrute, j'ai lu la page recruteurs.",
    "src_print_wa": "J'ai vu l'affiche NexMove.",
    "src_chaine_wa": "Je viens de la chaîne WhatsApp.",
    "src_lien_wa": "On m'a partagé le lien.",                                    # tout code qu'on ne connaît pas
}
# {quand} : « du 12 janvier » pour un post du kit (src_jan_fb_1201), « de lundi » pour `/social` (src_lundi_fb), rien sinon (src_reserve_fb).
CANAUX = {
    "fb": "J'ai vu la publication {quand} sur Facebook.",
    "li": "J'ai vu la publication {quand} sur LinkedIn.",
    "tk": "J'ai vu la vidéo {quand} sur TikTok.",
    "tg": "J'ai vu la publication {quand} sur Telegram.",
    "ig": "J'ai vu la publication {quand} sur Instagram.",
    "yt": "J'ai vu la vidéo {quand} sur YouTube.",
    "x": "J'ai vu la publication {quand} sur X.",
    "grp": "J'ai vu le message {quand} dans un groupe WhatsApp.",
    "chaine": "J'ai vu le message {quand} sur la chaîne WhatsApp.",
    "wa": "J'ai vu le statut WhatsApp {quand}.",
}
STATUT = {"story": "wa", "tt": "tk"}                                             # un même canal nommé autrement par `/social`, le kit ou d'anciens liens
NOMS = {"fb": "Facebook", "li": "LinkedIn", "tk": "TikTok", "tg": "Telegram", "ig": "Instagram", "yt": "YouTube", "x": "X", "grp": "Groupes WhatsApp",
        "chaine": "Chaîne WhatsApp", "wa": "Statut WhatsApp"}
OFFRE = f"Cette offre m'intéresse : {SITE}/o/"
AMI = "Un ami m'a parlé de NexMove. Code parrain : "                             # suivi du code : ici il se montre, la personne sait de qui il vient
_TEST = "J'ai fait le test d'orientation : {noms}. Et maintenant ?"               # écrite par web/orientation.html, qui connaît le résultat


def _place(gabarit: str, quand: str) -> str:
    return gabarit.replace(" {quand}", f" {quand}" if quand else "")


def phrase(code: str) -> str:
    """Le message que WhatsApp propose pour ce code. Le même calcul est fait par le site (vigie/arrivees.mjs)."""
    if m := re.fullmatch(r"P[A-Z0-9]{6,8}", str(code or "")):
        return AMI + m[0]
    code = str(code or "").lower()
    if code in PHRASES:
        return PHRASES[code]
    if m := re.fullmatch(r"src_offre_([a-z0-9]{2,16})", code):
        return OFFRE + m[1]
    if m := re.fullmatch(r"src_[a-z]+_([a-z]+)(?:_(\d\d)(\d\d))?", code):
        canal, jour = STATUT.get(m[1], m[1]), code.split("_")[1]
        if canal in CANAUX:
            j, mo = int(m[2] or 0), int(m[3] or 0)
            quand = f"du {j if j > 1 else '1er'} {MOIS[mo - 1]}" if 1 <= j <= 31 and 1 <= mo <= 12 else f"de {jour}" if jour in SEMAINE else ""
            return _place(CANAUX[canal], quand)
    return PHRASES["src_lien_wa"]


# Seulement en tête, après un bonjour, et jusqu'au point : « J'ai vu les offres sur le site mais je n'arrive pas à postuler » est une vraie question.
_TETE = r"^\W*(?:(?:bonjour|bonsoir|salut|hello|coucou)\b\W*)?(?:nexmove\b\W*)?(?P<dit>"


def _motif(texte: str) -> str:
    return _TETE + re.escape(texte.removesuffix(".")).replace("'", "['’]") + r")(?:\.(?!\w)|\s*$)"


_QUAND = rf"(?: du (?P<j>\d{{1,2}}|1er) (?P<m>{'|'.join(MOIS)})| de (?P<jour>{'|'.join(SEMAINE)}))?"
_EXACTES = [(re.compile(_motif(p), re.I), c) for c, p in sorted(PHRASES.items(), key=lambda x: -len(x[1]))]
_POSTS = [(re.compile(_motif(g.replace(" {quand}", "#")).replace(re.escape("#"), _QUAND), re.I), c) for c, g in CANAUX.items()]
_OFFRE = re.compile(r"(?:cette offre m['’]intéresse\s*:?\s*)?https?://" + re.escape(SITE.split("//")[1]) + r"/o/([a-z0-9]{2,16})/?(?!\w)", re.I)
_AMI = re.compile(r"(?:un ami m['’]a parlé de nexmove\.?\s*)?(?i:code parrain)\s*:?\s*(P[A-Z0-9]{6,8})\b\.?", re.I)
_RESULTAT = re.compile(r"j['’]ai fait le test d['’]orientation\s*:\s*([^.\n]{3,80})\.?(?:\s*et maintenant\s*\?)?", re.I)
# Les conversations ouvertes avant la v4.99.16 portent encore l'ancienne forme, et un vieux lien peut circuler longtemps.
_ANCIENNE = re.compile(r"\(\s*r[ée]f\.?\s*:?\s*((?:src|ori)_[A-Za-z0-9_-]{1,64})\s*\)", re.I)


CHERCHE = " Je cherche\u00a0: "           # ce qui suit la phrase d'arrivée quand la personne vient de la barre de recherche


def separer(code: str) -> tuple:
    """Un lien Telegram ne porte qu'un code : le site y ajoute le pays du visiteur et, depuis la barre de recherche, sa demande.
    « src_offres-bj-comptable_parakou » → ("src_offres", "bj", "comptable parakou"). Sur WhatsApp, le numéro et la phrase les disent déjà."""
    m = re.fullmatch(r"(src_[a-z0-9_]+)-([a-z]{2})(?:-([a-z0-9_]{2,60}))?", str(code or "").strip().lower())
    return (m[1], "" if m[2] == "xx" else m[2], (m[3] or "").replace("_", " ").strip()) if m else (str(code or ""), "", "")


def nom(code: str) -> str:
    """« Facebook, 12 janvier » : une publication, dite à celui qui l'a faite. "" si ce code n'est pas celui d'une publication."""
    m = re.fullmatch(r"src_([a-z]+)_([a-z]+)(?:_(\d\d)(\d\d))?", str(code or ""))
    canal = m and STATUT.get(m[2], m[2])
    if not m or canal not in NOMS or code in PHRASES or not (m[3] or m[1] in SEMAINE or m[1] == "reserve"):
        return ""
    return NOMS[canal] + (f", {int(m[3])} {MOIS[int(m[4]) - 1]}" if m[3] and 1 <= int(m[4]) <= 12 else f", {m[1]}" if m[1] in SEMAINE else "")


def lire(texte: str, dominantes: dict) -> tuple:
    """(code, ce que la personne a ajouté), ("", texte) si le message ne vient pas d'un de nos liens. `dominantes` : {"R": "Concret"…}, du test."""
    t = str(texte or "")

    def rendre(code, m):
        debut = m.start("dit") if "dit" in m.re.groupindex else m.start()
        return code, " ".join((t[:debut] + " " + t[m.end():]).split())
    if m := _ANCIENNE.search(t):
        return rendre(m[1], m)
    if m := _AMI.search(t):
        return rendre(m[1], m)
    if len(t) > 600 or t.startswith("/"):                  # une annonce collée peut citer Facebook ou le site : ce n'est pas une arrivée
        return "", t
    if (m := _OFFRE.search(t)) and (m[0].lower().startswith("cette") or m[0] == t.strip()):
        return rendre(f"src_offre_{m[1].lower()}", m)
    if m := _RESULTAT.search(t):
        lus = {n.lower(): lettre for lettre, n in dominantes.items()}
        lettres = [lus.get(x.strip().lower(), "") for x in re.split(r",| et ", m[1])]
        return rendre("ori_" + "".join(lettres), m) if len(lettres) > 1 and all(lettres) else ("", t)
    for motif, canal in _POSTS:
        if m := motif.search(t):
            if m["m"]:
                mo = MOIS.index(m["m"].lower())
                return rendre(f"src_{_ABREGES[mo]}_{canal}_{1 if m['j'].lower() == '1er' else int(m['j']):02d}{mo + 1:02d}", m)
            if m["jour"]:
                return rendre(f"src_{m['jour'].lower()}_{'story' if canal == 'wa' else canal}", m)
            return rendre(f"src_reserve_{canal}", m)
    for motif, code in _EXACTES:
        if m := motif.search(t):
            return rendre(code, m)
    return "", t
