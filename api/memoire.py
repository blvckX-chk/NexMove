"""Ce que le bot retient d'une personne : le lui montrer en entier, et oublier ce qu'elle demande.

Module PUR (aucun réseau, aucun modèle d'IA, aucune base) : `main.py` pose la question, attend le « oui » et enregistre.

POURQUOI (v4.96, 27/12/2026). « Que sais-tu de moi ? » recevait une phrase toute faite quand l'IA ne répondait pas, et une réponse au
hasard sinon. « Oublie mon nom » appelait la personne « Oublie ». Rien ne permettait d'effacer UNE chose sans tout effacer.

LA RÈGLE. Un fait gardé sur quelqu'un a sa ligne dans `LIGNES`. `tests/test_memoire.py` relit le code et refuse un fait écrit
dans le profil qui n'y serait pas : ce qu'on ne montre pas ne peut être ni corrigé, ni oublié.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass

import confidences
import langage
import orientation as ori
import sources_officielles as so
from texte import _md_clean


@dataclass(frozen=True)
class Ligne:
    cle: str            # « groupe:champ »
    nom: str            # ce que la personne lit
    chemin: tuple       # où le fait est rangé dans la session
    mots: str = ""      # comment elle peut l'appeler (sans accent), en plus de `nom`


_P, _I, _C, _X = ("profil", "preferences"), ("profil", "identite"), ("profil", "competences"), ("profil", "profil_plus")
_V = ("profil", "contraintes")
LIGNES = (
    Ligne("pref:objectif", "Objectif", (*_P, "objectif"), "but"),
    Ligne("pref:mots_cles", "Domaine", (*_P, "mots_cles"), "metier|mots[ -]cles?|secteur"),
    Ligne("pref:pays_cibles", "Pays visés", (*_P, "pays_cibles"), "pays|destinations?"),
    Ligne("pref:pays_exclus", "Pays écartés", (*_P, "pays_exclus"), "pays\\s+exclus?"),
    Ligne("pref:niveau", "Niveau", (*_P, "niveau"), "niveau\\s+d'etudes?"),
    Ligne("pref:type_emploi", "Type de poste", (*_P, "type_emploi"), "type\\s+(?:de\\s+contrat|d'emploi)"),
    Ligne("pref:langues_opportunite", "Langue des offres", (*_P, "langues_opportunite"), "langue"),
    Ligne("pref:nationalite", "Nationalité", (*_P, "nationalite")),
    Ligne("pref:financement", "Financement", (*_P, "financement")),
    Ligne("pref:certifs_langue", "Certificats de langue", (*_P, "certifs_langue"), "tests?\\s+de\\s+langue"),
    Ligne("pref:types_opportunite", "Types d'offres", (*_P, "types_opportunite")),
    Ligne("pref:geographie", "Lieux cités", (*_P, "geographie"), "lieux"),
    Ligne("plus:motivation", "Motivation", (*_X, "motivation"), "motivations"),
    Ligne("plus:aspiration", "Ce que tu vises plus tard", (*_X, "aspiration"), "aspirations?|reves?"),
    Ligne("plus:contraintes", "Contraintes", (*_X, "contraintes"), "contrainte"),
    Ligne("plus:contrainte_dure", "Non négociable", (*_X, "contrainte_dure"), "contraintes?"),
    Ligne("vie:budget", "Budget", (*_V, "budget"), "contraintes?|argent|moyens"),
    Ligne("vie:visa", "Papiers", (*_V, "visa"), "contraintes?|visa|situation\\s+administrative"),
    Ligne("vie:mobilité", "Mobilité", (*_V, "mobilité"), "contraintes?"),
    Ligne("vie:disponibilité", "Disponibilité", (*_V, "disponibilité"), "contraintes?|disponibilites"),
    Ligne("plus:interets", "Centres d'intérêt", (*_X, "interets"), "interets?|loisirs?|passions?"),
    Ligne("plus:savoir_etre", "Savoir-être", (*_X, "savoir_etre"), "qualites?"),
    Ligne("plus:reconversion", "Tes bases dans le nouveau domaine", (*_X, "reconversion"), "reconversion"),
    Ligne("plus:precision", "Précision donnée", (*_X, "precision"), "precision"),
    Ligne("plus:orientation", "Orientation", (*_X, "orientation"), "test(?:\\s+d'orientation)?"),
    Ligne("plus:style_cv", "Style de CV préféré", (*_X, "style_cv"), "style"),
    Ligne("plus:langue_doc", "Langue de tes documents", (*_X, "langue_doc")),
    Ligne("plus:ton", "Façon de te répondre", (*_X, "ton"), "ton"),
    Ligne("plus:no_menu", "Menus", (*_X, "no_menu"), "menu"),
    Ligne("dit:", "Une chose que tu m'as confiée", (*_X, "dits"), "ce\\s+que\\s+je\\s+t'ai\\s+(?:dit|raconte|confie)|confidences?"),
    Ligne("cv:nom", "Nom", (*_I, "nom"), "prenoms?|noms?|identite"),
    Ligne("cv:telephone", "Téléphone", (*_I, "telephone"), "numeros?|numero\\s+de\\s+telephone|tel|contact|portable"),
    Ligne("cv:email", "E-mail", (*_I, "email"), "mails?|emails?|gmail|adresse\\s+(?:e-?)?mail|adresse\\s+electronique"),
    Ligne("cv:localisation", "Adresse", (*_I, "localisation"), "ville|localisation|quartier|lieu\\s+de\\s+residence"),
    Ligne("cv:linkedin", "LinkedIn", (*_I, "linkedin")),
    Ligne("cv:github", "GitHub", (*_I, "github")),
    Ligne("cv:langues", "Langues parlées", (*_I, "langues"), "langues"),
    Ligne("cv:formation", "Formation", ("profil", "formation"), "formations|etudes|diplomes?|parcours"),
    Ligne("cv:experience", "Expérience", ("profil", "experience"), "experiences|parcours"),
    Ligne("cv:projets", "Projets", ("profil", "projets"), "projet"),
    Ligne("cv:certifications", "Certifications", ("profil", "certifications"), "certification"),
    Ligne("cv:competences", "Compétences", _C, "competence|savoir[ -]faire"),
    Ligne("cv:resume", "Résumé", ("profil", "resume_profil")),
    Ligne("cv:bilan", "Ce que j'en ai conclu", ("profil", "bilan"), "bilan|points?\\s+forts?|forces|faiblesses"),
    Ligne("cv:niveau_global", "Expérience estimée", ("profil", "niveau_global"), "seniorite"),
    Ligne("ici:humeur", "Humeur du moment", ("humeur",), "etat|moral"),
    Ligne("ici:urgence", "Urgence", ("urgence",), "delai|echeance"),
)
_PAR_CLE = {x.cle: x for x in LIGNES}
_DITES_AUSSI = {x.cle for x in LIGNES if x.cle.startswith("vie:")} | {"plus:contrainte_dure"}      # des bouts de phrases, relevés par un motif
_GROUPES = (("pref", "🎯 *Ce que tu cherches*"), ("plus vie", "💬 *Ce que tu m'as dit*"), ("dit", "🗣️ *Ce que tu m'as confié* (tes mots)"),
            ("cv", "📄 *Lu dans ton CV ou donné par toi*"),
            ("ici", "🕐 *Du moment* (je n'en tiens plus compte après quelques heures)"))
# Dans le profil, mais pas des faits sur la personne : des réglages de lecture et des traces techniques, vidés avec ce qui les a produits.
TECHNIQUE = {"reconversion_active", "memoire", "_meta", "est_cv", "raison_rejet", "delai_min_jours"}
_VIDES = ("", "—", "-", "n/a", "candidat", "[]", "{}", "none")


def _lire(session: dict, chemin: tuple):
    d = session
    for k in chemin:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _en_clair(cle: str, v) -> str:
    """La valeur telle qu'on la dirait, ou "" s'il n'y a rien."""
    if cle == "plus:no_menu":
        return "tu n'en veux pas" if v else ""
    if cle == "plus:ton":
        return {"concis": "réponses courtes"}.get(v, str(v or ""))
    if cle == "plus:style_cv":
        return {"ats": "sobre, lisible par les robots de tri", "graphic": "graphique"}.get(v, str(v or ""))
    if cle == "ici:humeur":
        return str((v or {}).get("state") or "")
    if cle == "ici:urgence":
        return str((v or {}).get("detail") or "")
    if cle == "plus:orientation" and isinstance(v, dict):
        v = [f"{v.get('niveau') or ''} {('bac ' + str(v['serie'])) if v.get('serie') else ''}".strip(),
             " – ".join(ori.RIASEC[x][0] for x in v.get("riasec") or [] if x in ori.RIASEC), *(v.get("interets") or []), *(v.get("pistes") or [])]
    if cle == "cv:formation":
        v = [" · ".join(str(f.get(k)) for k in ("diplome", "etablissement", "annee") if f.get(k)) if isinstance(f, dict) else f for f in v or []]
    if cle == "cv:experience":
        v = [" · ".join(str(f.get(k)) for k in ("poste", "organisation") if f.get(k)) if isinstance(f, dict) else f for f in v or []]
    if cle == "cv:projets":
        v = [f.get("nom") if isinstance(f, dict) else f for f in v or []]
    if isinstance(v, dict):
        v = [y for x in v.values() for y in (x if isinstance(x, list) else [x])]
    if isinstance(v, (list, tuple)):
        v = ", ".join(dict.fromkeys(str(x).strip() for x in v if str(x or "").strip()))
    v = _md_clean(re.sub(r"\s+", " ", str(v or "")))
    return "" if v.lower() in _VIDES else v


def retenu(session: dict) -> list:
    """[(ligne, valeur)] : tout ce qui est gardé, dans l'ordre où on le montre. Le numéro affiché est la place dans cette liste."""
    lus = [(x, _en_clair(x.cle, _lire(session, x.chemin))) for x in LIGNES if x.cle != "dit:"]
    dits = _lire(session, (*_X, "dits")) or []
    lus = [(x, v) for x, v in lus if not (x.cle in _DITES_AUSSI and confidences.redit(v, dits))]
    x = _PAR_CLE["dit:"]                      # une ligne par confidence : on en oublie une sans toucher aux autres
    lus += [(Ligne(_cle_dite(n), x.nom, x.chemin, x.mots), confidences.en_clair(n)) for n in dits]
    return [(x, v) for g, _ in _GROUPES for x, v in lus if v and x.cle.split(":")[0] in g.split()]


def _cle_dite(note: dict) -> str:
    return f"dit:{_marque(note['dit'])}"


def _court(v: str, n: int = 160) -> str:
    return v if len(v) <= n else v[:n].rsplit(" ", 1)[0].rstrip(" ,;·") + "…"


def fiche(session: dict, en_plus: tuple = ()) -> str:
    """Tout ce qui est retenu, numéroté. `en_plus` : ce qui se compte au lieu de se lire (candidatures, messages)."""
    tout = retenu(session)
    if not tout:
        return ""
    blocs = []
    for g, titre in _GROUPES:
        lignes = [f"{i}. " + ("" if x.cle.startswith("dit:") else f"{x.nom}\u00a0: ") + _court(v) for i, (x, v) in enumerate(tout, 1) if x.cle.split(":")[0] in g.split()]
        if lignes:
            blocs.append(titre + "\n" + "\n".join(lignes))
    if en_plus:
        blocs.append("🗂️ *Et aussi*\n" + "\n".join(f"• {x}" for x in en_plus))
    exemple = next((i for i, (x, _) in enumerate(tout, 1) if x.cle.split(":")[0] in ("plus", "vie", "dit", "cv")), 1)
    return ("👤 *Voici tout ce que je retiens de toi*\n\n" + "\n\n".join(blocs) +
            "\n\n✏️ *Corriger*\u00a0: `pays: Canada`, `niveau: master`, `nom: …`"
            f"\n🧹 *Oublier un point*\u00a0: « oublie le {exemple} » ou « oublie mon CV »"
            "\n🗑️ *Tout effacer*\u00a0: /supprimer")


# ── Comprendre la demande ───────────────────────────────────────────────────────────────────

# Une phrase parle de mémoire si tous ses mots en parlent : un seul mot d'ailleurs (« offres », « visa », « linkedin ») et elle n'est pas pour
# nous. Suivre des tournures toutes faites reconnaissait 18 phrases nouvelles sur 42 ; un vocabulaire fermé, lui, supporte les
# façons de dire qu'on n'a pas prévues, sans rien voler aux recherches.
_OUTILS = frozenset("""je j tu t te toi vous me m moi il on nous ce c ca cela s est sont es suis un une le la les l de d du des a au en et que qu quoi koi ke kes k
quel quels quelle quelles y si avec par pour sur ta ton chez fais deja encore exactement jusque jusqu la present ici maintenant alors donc vraiment stp svp plait please merci ok bon
bonjour bonsoir bjr slt salut cc coucou nexmove peux peut pouvez pourrais pourriez veux voudrais souhaite aimerais faut comme i you the do did does can could what which is are to of that and hi hello""".split())
_SAVOIR = re.compile(r"sai[st]?|se|savez|savoir|su|retien(?:s|t|nent)|reten(?:ir|ez|u|ue|us|ues)|connai(?:s|t|ssez|tre|ssance)|garde[sz]?|gardiez|not(?:e|es|ez|er|ee|ees)|enregistr\w+|memoris\w+|"
                     r"stock\w+|conserv\w+|collect\w+|possed\w+|det(?:ien|en)\w+|appris|compri\w{0,2}|souvien\w{0,2}|souvenez|souvenir|rappel\w*|as|avez|avoir|ont|infos?|informations?|donnees?|renseignements?|"
                     r"details?|personnel\w*|profil|fiche|memoire|sujet|propos|personne|concernant|know|remember|have|has|store\w?|save\w?|keep|kept|got|about|on|info|information|data|details|profile")
_VOIR = re.compile(r"dis|dit|dites|dire|montr\w+|affich\w+|voir|voi[st]|vois|donn\w+|envoi\w+|envoy\w+|resum\w+|recap\w*|lire|lis|consult\w+|explique\w*|liste\w{0,2}|acces|acceder|tout|toute|toutes|tous|"
                   r"complet|complete|actuel|actuelle|show|give|send|see|tell|all|everything")
_SOI = re.compile(r"\b(?:de|sur|d'?|about|of|on)\s*(?:moi|me|ma\s+personne)\b|\bme\s+concernant\b|\b(?:mon\s+(?:sujet|propos|profil)|(?:mes|my)\s+(?:infos?|informations?|donnees?|renseignements?|details?|profile|data)|ma\s+fiche)\b|"
                  r"\b(?:tu|vous)\s+me\s+(?:connai|remet)\w+|\b(?:remember|know)\s+me\b")

_EN_TETE = re.compile(r"(?:(?:stp|svp|s'il\s+(?:te|vous)\s+plait|please|ok|bon|bah|non|oui|alors|et|en\s+fait|finalement|merci(?:\s+de)?|bonjour|bonsoir|nexmove|"
                      r"(?:est[ -]ce\s+que\s+)?(?:tu\s+peux|vous\s+pouvez|on\s+peut|je\s+peux)|(?:tu\s+)?peux[ -]tu|pouvez[ -]vous|can\s+you|il\s+faut|j'aimerais|je\s+(?:veux(?!\s+(?:plus|pas)\b)|voudrais|souhaite|prefere)|"
                      r"qu(?:e\s+|')(?:tu|vous))[\s,.!]*)*")
_GARDER = r"(?:retien\w{0,3}|reten(?:ir|ez)|gard\w{1,3}|not(?:e|es|ez|er)|enregistr\w{1,3}|memoris\w{1,3}|conserv\w{1,3}|stock\w{1,3})"
# Oublier au sens propre : rien d'autre à comprendre. Effacer, enlever, arrêter : il faut que la suite parle d'un fait retenu.
_OUBLIE = re.compile(rf"(?:oubli(?:e|es|er|ez|iez|s|t|ent)?|forget|(?:n(?:e|'|\s)?\s*)?(?:pas\s+)?{_GARDER}\s+(?:pas|plus)|(?:je\s+)?(?:ne\s+)?veux\s+(?:plus|pas)\s+qu(?:e\s+|')(?:tu|vous)\s+{_GARDER}|laisse[rsz]?\s+tomber|"
                     r"ignore[rsz]?)\b")
_EFFACE = re.compile(r"(?:effac\w{1,3}|supprim\w{1,3}|enlev\w{1,3}|retir\w{1,3}|delete|remove|erase|arrete[rsz]?\s+avec|(?:arrete[rsz]?\s+de\s+)?(?:ne\s+)?(?:me\s+)?(?:re)?parle[rsz]?\s+(?:moi\s+)?(?:plus\s+)?(?=de\b|d')|"
                     r"(?:je\s+)?(?:n')?(?:j')?ai\s+plus\s+(?=(?:cette|de|ma|mes|ces)\s+contrainte)|(?:je\s+)?(?:ne\s+)?veux\s+plus\s+(?=(?:du|de|des|d'|aller)\b))\b")
_DU_FIL = frozenset("""ca cela that it this dernier derniere precedent precedente message messages question phrase viens venais dit dire ecrit ecrire envoye envoyer demande tape
pas plus grave important rien c'est bon just last said my mon ma ces ce cette avant ai""".split())
_DE_TOUT = frozenset("""tout toute toutes tous compte base systeme serveur serveurs memoire definitivement completement votre vos ton ta tes mon ma mes ce cette
account all everything my your from database""".split())
_REMPLISSAGE = re.compile(r"\b(?:de|dans|sur)\s+(?:ta|votre|ma|la)\s+(?:memoire|liste|fiche|base)\b|\b(?:de|dans)\s+(?:mon\s+profil|(?:tes|vos)\s+(?:donnees|fichiers|notes))\b|"
                          r"\bqu(?:e\s+|')(?:je\s+)?(?:t'|vous\s+)?(?:ai|avais)\s+(?:deja\s+)?(?:envoye|donne|dit|partage)e?s?\b|\b(?:ancien(?:ne)?|vieux|vieille|precedente?)\b|"
                          r"[\s,.!?]+(?:stp|svp|s'il\s+(?:te|vous)\s+plait|please|merci|maintenant|alors|c'est\s+(?:bon|fini|plus\s+vrai|pas\s+(?:grave|important)))?(?=[\s,.!?]*$)")
_ANGLAIS = {"name": "nom", "phone number": "telephone", "phone": "telephone", "number": "telephone", "resume": "cv", "address": "adresse",
            "country": "pays", "skills": "competences"}
_CREUX = frozenset("""avec dans pour plus sans mais cette cela etre avoir fait faire suis veux peux peut dois doit jamais toujours encore vraiment tout tous toute mon mes
ton tes que qui quoi une des les aux est pas histoire sujet parler reparler trop tres chose choses truc avais etais voulais dit propos idee piste recherche aller""".split())


@dataclass(frozen=True)
class Demande:
    genre: str              # « montrer », « dernier », « tout », « oublier »
    quoi: str = ""          # ce qu'il faut oublier, tel que dit


def _que_de(mots: list, *permis) -> bool:
    """Vrai si chaque mot est dans l'un des vocabulaires."""
    return bool(mots) and all(any(m in v if isinstance(v, frozenset) else v.fullmatch(m) for v in permis) for m in mots)


def demande(texte: str):
    """Ce que la phrase demande à la mémoire, ou None. Une phrase qui dit AUSSI autre chose (« oublie la France, je veux le Canada ») est une
    demande de recherche : elle n'est pas prise ici."""
    if not texte or len(texte) > 160 or "\n" in texte.strip() or re.search(r"\boublié", texte, re.I):
        return None
    p = so.plie(texte).replace("e-mail", "email")
    for q in dict.fromkeys((p, so.plie(langage.au_propre(texte)).replace("e-mail", "email"))):
        if d := _lue(q):
            return d
    return None


def _lue(q: str):
    corps = q[_EN_TETE.match(q).end():]
    propre, net = _OUBLIE.match(corps), _EFFACE.match(corps)
    if not (propre or net):
        mots = re.findall(r"\w+", q)
        # Il faut un mot de mémoire en plus de « moi » : « parle-moi de moi » n'en a pas, « mon profil » en est un.
        return Demande("montrer") if len(mots) <= 16 and _SOI.search(q) and _que_de(mots, _OUTILS, _SAVOIR, _VOIR, frozenset(("mon", "ma", "mes", "my", "dit"))) else None
    quoi = corps[(propre or net).end():]
    if re.match(r"\s*pas\b", quoi):          # « oublie pas mon CV » demande le contraire
        return None
    mots = re.findall(r"\w+", quoi)
    du_fil = {"message", "messages", "question", "phrase", "dit", "dire", "ecrit", "ecrire", "that", "said"}
    if (propre and (not mots or _que_de(mots, _OUTILS, _DU_FIL))) and not set(mots) & {"moi", "me"} or (
            net and _que_de(mots, _OUTILS, _DU_FIL) and set(mots) & du_fil):
        return Demande("dernier")
    if _que_de(mots, _OUTILS, _SAVOIR, _DE_TOUT) and (
            set(mots) & {"tout", "moi", "me", "compte", "account", "everything", "all"} or _SOI.search(quoi)):
        return Demande("tout")
    while (court := _REMPLISSAGE.sub(" ", quoi).strip()) != quoi:
        quoi = re.sub(r"\s+", " ", court)
    if re.search(r"\b(?:de|du|sur|dans)\s+(?:mon|ma|le|la|un)?\s*(?:cv|curriculum|lettre|annonce|dossier)\b", quoi):   # « enlever mon adresse de mon CV » : le document, pas la mémoire
        return None
    if not quoi or re.search(r"[,;.?!]\s*\w|\b(?:mais|plutot|je\s+(?:veux|cherche|prefere)\s+(?!aider)\w+\s+(?:un|une|du|des))\b", quoi):
        return None
    return Demande("oublier", quoi)


def _nomme(quoi: str) -> str:
    """« mon numéro de téléphone » → « numero de telephone » ; "" si la personne ne parle pas d'une ligne à elle."""
    m = re.fullmatch(r"(?:que\s+)?(?:(?:l'histoire|le\s+sujet)\s+d[eu]\s*)?(?:d[eu]s?\s+|d')?(?:(?:mon|ma|mes|my|le|la|les|l'|cette|ces|ce)\s*)?(.+)", quoi)
    reste = m[1] if m else quoi
    return _ANGLAIS.get(reste, reste)


def _mots(texte: str) -> set:
    """Les mots qui portent le sens, réduits à leur début : « comptable » retrouve « comptabilité »."""
    return {m[:6] for m in re.findall(r"[a-z0-9+#]+", so.plie(texte)) if m not in _CREUX and (len(m) > 3 or m.isdigit() or m in ("sql", "php"))}


def viser(session: dict, quoi: str, numeros: bool = False) -> list:
    """Les lignes dont parle `quoi`. [("cv", "")] pour le CV entier. `numeros` : la fiche vient d'être montrée, « le 3 » a un sens."""
    tout = retenu(session)
    if numeros and (n := re.fullmatch(r"(?:(?:le|la|les|point|points|numero|n°|ligne)\s*)*((?:\d{1,2}(?:\s*(?:,|et|-)\s*)?)+)", quoi)):
        rangs = [int(x) for x in re.findall(r"\d+", n[1])]
        return [tout[i - 1] for i in rangs if 0 < i <= len(tout)]
    parts = re.split(r"\s+et\s+", quoi)
    if len(parts) > 1 and all(lues := [viser(session, x) for x in parts]):              # « mon nom et mon numéro »
        return [(x, v) for x, v in tout if any(x is y for lue in lues for y, _ in lue)]
    nom = _nomme(quoi)
    if re.fullmatch(r"(?:c\.?v\.?|curriculum(?:\s+vitae)?)", nom):
        return [(x, v) for x, v in tout if x.cle.startswith("cv:")]
    nommees = [(x, v) for x, v in tout if re.fullmatch(rf"{re.escape(so.plie(x.nom))}s?|{x.mots or '(?!)'}", nom)]
    if nommees:                               # « oublie mon visa » : la ligne « Papiers », et ce qu'elle en a raconté
        dits = _mots(nom)
        return nommees + [(x, v) for x, v in tout if x.cle.startswith("dit:") and dits and dits <= _mots(v) and not any(x.cle == y.cle for y, _ in nommees)]
    dits = _mots(quoi)
    if not dits:
        return []
    # Le CV ne se fouille pas : « oublie la comptabilité » parle de la recherche, pas du diplôme.
    return [(x, v) for x, v in tout if (x.cle in ("cv:competences", "cv:nom") or not x.cle.startswith("cv:"))
            and len(dits & _mots(v)) * 3 >= 2 * len(dits)]


def connue(quoi: str) -> bool:
    """La personne parle bien d'une chose qu'on pourrait retenir d'elle : on peut lui répondre « je n'ai rien là-dessus »."""
    nom = _nomme(quoi)
    return bool(re.match(r"que\s+(?:je|j'|mon|ma|mes)\b", quoi) or re.fullmatch(r"c\.?v\.?", nom)
                or (re.match(r"(?:mon|ma|mes|my)\b", quoi) and any(re.fullmatch(rf"{re.escape(so.plie(x.nom))}s?|{x.mots or '(?!)'}", nom) for x in LIGNES)))


def _partie(x: Ligne, v: str, quoi: str) -> str:
    """« Canada (je garde Togo) » quand on ne retire qu'un élément de la liste, sinon ""."""
    elements = [e.strip() for e in v.split(",")]
    reste = reste_apres(x.cle, elements, quoi)
    return f"{', '.join(e for e in elements if e not in reste)} _(je garde {_court(', '.join(reste), 60)})_" if reste else ""


def question(lignes: list, quoi: str = "") -> tuple:
    """(ce qu'on demande, les noms seuls). Le fil ne garde que les noms : redire la chose à oublier la ferait relire au conseiller."""
    if len(lignes) > 1 and all(x.cle.startswith("cv:") for x, _ in lignes) and re.search(r"\b(?:cv|curriculum|resume)\b", quoi):
        return ("🧹 *J'oublie tout ce que j'ai lu dans ton CV\u00a0?*\n" + ", ".join(x.nom for x, _ in lignes) +
                ".\n\nTu pourras me le renvoyer quand tu veux. Réponds *oui* ou *non*.", "CV")
    dites = [f"{x.nom}\u00a0: {_partie(x, v, quoi) or _court(v)}" for x, v in lignes]
    noms = ", ".join(dict.fromkeys(x.nom for x, _ in lignes))
    if len(lignes) == 1:
        return f"🧹 *J'oublie ça\u00a0?*\n• {dites[0]}\n\nRéponds *oui* ou *non*.", noms
    return ("🧹 *J'oublie tout ça\u00a0?*\n" + "\n".join(f"{i}. {d}" for i, d in enumerate(dites, 1)) +
            "\n\nRéponds *oui*, *non*, ou le numéro à oublier.", noms)


def accord(texte: str, cles: list) -> list:
    """« 2 », « seulement la 1 et la 3 » : les lignes choisies. [] si la réponse n'est pas un choix."""
    p = so.plie(texte)
    if len(cles) < 2 or not re.fullmatch(r"(?:oui|juste|seulement|que|le|la|les|l'|numeros?|point|et|,|\.|\s|\d{1,2})+", p):
        return []
    rangs = [int(x) for x in re.findall(r"\d+", p)]
    return [cles[i - 1] for i in rangs] if rangs and all(0 < i <= len(cles) for i in rangs) else []


def oublies(session: dict, cles: list, quoi: str) -> str:
    """Ce qui va partir, pour le confirmer ensuite. Les noms seuls : redire un fait oublié le remettrait dans le fil."""
    return ", ".join(dict.fromkeys(x.nom.lower() + (f" · {p}" if (p := _partie(x, v, quoi)) else "") for x, v in retenu(session) if x.cle in cles))


# ── Oublier ─────────────────────────────────────────────────────────────────────────────────

def reste_apres(cle: str, valeur, quoi: str):
    """Ce qu'il reste d'une liste quand on n'en retire qu'un élément (« oublie le Canada » : « Canada, Togo » → « Togo »), ou None."""
    dits = _mots(quoi) if quoi else set()
    if cle not in ("pref:pays_cibles", "pref:mots_cles", "pref:pays_exclus", "pref:langues_opportunite", "cv:competences") or not dits:
        return None
    def _garde(elements):
        return [e for e in elements if not (_mots(str(e)) & dits)]
    if isinstance(valeur, dict):
        neuf = {k: _garde(v) if isinstance(v, list) else v for k, v in valeur.items()}
        return neuf if neuf != valeur and any(neuf.values()) else None
    elements = valeur if isinstance(valeur, list) else [e.strip() for e in re.split(r"[,;/]", str(valeur or "")) if e.strip()]
    neuf = _garde(elements)
    if not neuf or len(neuf) == len(elements):
        return None
    return neuf if isinstance(valeur, list) else ", ".join(neuf)


def oublier(session: dict, cles: list, quoi: str = "") -> None:
    """Efface ces lignes de la session, et ce qui en était tiré. `quoi` : l'élément d'une liste, quand un seul est visé."""
    valeurs = []
    for cle in cles:
        if cle.startswith("dit:"):
            plus = _lire(session, _X) or {}
            partent = [n for n in plus.get("dits") or [] if _cle_dite(n) == cle]
            plus["dits"] = [n for n in plus.get("dits") or [] if _cle_dite(n) != cle]
            valeurs += [n["dit"] for n in partent]
            for x in map(_PAR_CLE.get, _DITES_AUSSI):               # le bout de phrase relevé à côté part avec elle
                parent = _lire(session, x.chemin[:-1]) or {}
                if confidences.redit(str(parent.get(x.chemin[-1]) or ""), partent):
                    del parent[x.chemin[-1]]
            continue
        x = _PAR_CLE[cle]
        parent, champ = _lire(session, x.chemin[:-1]) if len(x.chemin) > 1 else session, x.chemin[-1]
        if not isinstance(parent, dict) or champ not in parent:
            continue
        neuf = reste_apres(cle, parent[champ], quoi)
        if neuf is not None:
            parent[champ] = neuf
            continue
        # Un pays ou un métier se redit sans cesse dans une recherche : seul un fait personnel s'efface aussi du fil.
        if not cle.startswith("pref:"):
            valeurs.append(_en_clair(cle, parent[champ]))
        del parent[champ]
    profil = session.get("profil") or {}
    if "pref:mots_cles" in cles or "plus:reconversion" in cles:
        (profil.get("profil_plus") or {}).pop("reconversion_active", None)
    dits = (session.get("accueil") or {}).get("dits") or {}
    for cle, champs in (("pref:pays_cibles", ("pays", "zone")), ("pref:mots_cles", ("domaine",)), ("pref:objectif", ("objectif",)), ("pref:niveau", ("situation",))):
        if cle in cles:
            for c in champs:
                dits.pop(c, None)
    if any(c.startswith("cv:") for c in cles):
        for k in ("_docpack", "last_doc", "cvbuild_data", "cv_cree", "cv_jury", "cv_avant"):       # ils portent le nom, le numéro et le parcours
            session.pop(k, None)
        profil.pop("_meta", None)                                            # sinon le même CV renvoyé ne serait pas relu
    if not any(x.cle.startswith("cv:") for x, _ in retenu(session)):
        session["cv_parsed"], session["cv_file_id"] = False, None
    session.pop("_retenu", None)                                             # il porte la marque de ce qui vient de partir
    session["historique"] = sans_traces(session.get("historique") or [], valeurs)


def sans_traces(historique: list, valeurs: list) -> list:
    """Le fil sans les messages qui disaient ces choses, ni la réponse qui suivait. Sinon le conseiller les relisait, et les notait à nouveau."""
    cherches = [m for m in map(_mots, valeurs) if m]
    garde, saute = [], False
    for h in historique:
        moi, dits = h.get("role") == "assistant", _mots(str(h.get("content") or ""))
        touche = any(len(m & dits) * 2 >= len(m) for m in cherches)
        if touche or (moi and saute):
            saute = not moi
            continue
        saute = False
        garde.append(h)
    return garde


def sans_dernier(historique: list) -> list:
    """Le fil sans le dernier message de la personne ni ce qu'on y a répondu."""
    i = next((k for k in range(len(historique) - 1, -1, -1) if historique[k].get("role") != "assistant"), None)
    return historique if i is None else historique[:i]


def _marque(v: str) -> int:
    return zlib.crc32(v.encode())            # `hash()` change d'un worker à l'autre, et la session passe de l'un à l'autre


def empreinte(session: dict) -> dict:
    """Ce qui est retenu, en court, pour savoir ensuite ce qu'un message a appris."""
    return {x.cle: _marque(v) for x, v in retenu(session)}


def appris(avant: dict, session: dict) -> list:
    return [(x, v) for x, v in retenu(session) if avant.get(x.cle) != _marque(v)]
