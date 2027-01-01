"""La copie de ses données, dans un fichier qui se lit sur un téléphone (v4.98).

Module PUR : `db.copie_de` lit la base avec la même liste de tables que l'effacement, ce module met en page.

RIEN N'EST TU. Ce qui a un nom connu est rangé et traduit. Le reste paraît quand même, à la fin, sous son nom technique : une copie qui
choisit ce qu'elle montre n'en est pas une. `tests/test_donnees.py` cherche chaque valeur de la base dans le fichier.

Titres sans « ton » ni « votre » : le fichier est le même pour qui tutoie et pour qui vouvoie.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

import confidences

_TITRES = {                          # dans l'ordre du fichier
    "offres": "OFFRES TROUVÉES",
    "candidatures": "CANDIDATURES SUIVIES",
    "accords": "RÉPONSES SUR LES ACTUALITÉS DE NEXMOVE",
    "temoignages": "AVIS ACCEPTÉS POUR LE SITE",
    "contacts": "MESSAGES ENVOYÉS À L'ÉQUIPE",
    "misses": "MESSAGES QUE LE BOT N'A PAS COMPRIS",
    "feedback": "AVIS DONNÉS SUR DES OFFRES (1 : bon, -1 : mauvais)",
    "recruiter_offers": "OFFRES D'EMPLOI DÉPOSÉES",
    "usage": "UTILISATION PAR JOUR",
    "referral_codes": "CODE DE PARRAINAGE",
    "referrals": "PARRAINAGE",
    "premium_codes": "CODES D'ABONNEMENT UTILISÉS",
    "credit_codes": "CODES DE CRÉDITS UTILISÉS",
    "comptes_wa": "IDENTIFIANT DONNÉ PAR WHATSAPP",
    "profile_user_map": "CODE DE RÉCUPÉRATION",
    "broadcasts": "DIFFUSIONS LANCÉES",
    "recus": "MESSAGES EN COURS DE TRAITEMENT",
}
_NOMS = {
    "user_id": "identifiant", "uid": "identifiant", "chat_id": "conversation", "channel": "application", "canal": "application", "username": "nom du compte",
    "created_at": "créé le", "updated_at": "modifié le", "ts": "date", "le": "date", "titre": "titre", "url": "lien", "deadline": "date limite", "deadline_iso": "date limite (AAAA-MM-JJ)",
    "message": "message", "text": "texte", "texte": "version de la question", "moyen": "répondu par", "choix": "réponse", "identite": "identité", "experience": "expérience",
    "competences": "compétences", "resume_profil": "résumé", "preferences": "recherche", "profil_plus": "autres informations données", "dits": "choses confiées", "mots_cles": "domaine", "pays_cibles": "pays visés",
    "pays_exclus": "pays écartés", "telephone": "téléphone", "email": "e-mail", "derniere_activite": "dernière activité", "dernier_recu": "dernier message reçu",
    "onboarding_complete": "profil terminé", "recovery_code": "code de récupération", "last_doc": "dernier document envoyé", "cv_jury": "relecture de CV en cours", "cv_avant": "CV avant les dernières corrections", "forme": "tu ou vous", "notif": "réglage des offres du matin",
    "premium_tier": "abonnement", "premium_until": "abonné jusqu'au", "relances_off": "messages automatiques arrêtés", "last_offers": "dernières offres montrées",
    "count": "nombre", "day": "jour", "feature": "fonction", "referrer_user": "parrain", "referred_user": "filleul"}


def _nom(cle) -> str:
    return _NOMS.get(str(cle), str(cle).strip("_").replace("_", " "))


def _vide(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _valeur(v) -> str:
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d\S*", v):
        return _date(v)
    return "oui" if v is True else "non" if v is False else str(v)


def _lignes(v, retrait: int = 0) -> list:
    """Un dictionnaire ou une liste, une ligne par valeur, les vides en moins."""
    bord, out = "  " * retrait, []
    for cle, x in (v.items() if isinstance(v, dict) else [("-", x) for x in v]):
        if _vide(x):
            continue
        if cle == "dits":                    # la même ligne que dans « que sais-tu de moi ? »
            x = [confidences.en_clair(n) for n in x]
        tete = "-" if cle == "-" else f"{_nom(cle)} :"
        if isinstance(x, (dict, list)):
            dedans = _lignes(x, retrait + 1)
            if dedans:
                out += [bord + tete, *dedans]
        else:
            out.append(f"{bord}{tete} " + _valeur(x).replace("\n", "\n" + bord + "  "))
    return out


def _date(iso) -> str:
    try:
        return datetime.fromisoformat(str(iso)).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(iso or "")


def _conversation(fil: list) -> list:
    return [f"{_date(h.get('ts'))} · {'Moi' if h.get('role') == 'user' else 'NexMove'} : {h.get('content') or ''}".strip(" ·") for h in fil if isinstance(h, dict)]


def _json(texte):
    try:
        return json.loads(texte or "{}")
    except (TypeError, ValueError):
        return {"contenu": texte}


def rediger(tables: dict, identifiant: str, fichiers: list, maintenant: datetime) -> str:
    """Le fichier entier. `tables` vient de `db.copie_de`. L'identifiant des autres (parrain, filleul) n'est pas à elle : il est masqué."""
    tables = {t: [dict(x) for x in lignes] for t, lignes in tables.items()}
    session = _json((tables.pop("sessions", None) or [{}])[0].get("data"))
    portables, versions = tables.pop("profiles", []), tables.pop("profile_versions", [])
    sections = []

    def _section(titre: str, lignes: list) -> None:
        if lignes:
            sections.append(f"{titre}\n{'=' * len(titre)}\n" + "\n".join(lignes))

    profil, fil = session.pop("profil", {}) or {}, session.pop("historique", []) or []
    _section("PROFIL", _lignes(profil))
    _section(f"CONVERSATION ({len(fil)} derniers messages, les plus anciens ne sont pas gardés)", _conversation(fil))
    for p in portables:
        garde = _json(p.pop("data", ""))
        p = {k: v for k, v in p.items() if k in ("code", "created_at", "updated_at")}
        if garde.get("profil") and garde["profil"] != profil:
            p["profil"] = garde["profil"]
        _section("COPIE DU PROFIL RENDUE PAR LE CODE DE RÉCUPÉRATION", _lignes(p))
    if versions:
        _section("VERSIONS PRÉCÉDENTES DU PROFIL (5 au plus, pour réparer une erreur)", [f"- enregistrée le {_date(v.get('created_at'))}" for v in versions])
    for t in [*[t for t in _TITRES if t in tables], *[t for t in tables if t not in _TITRES]]:
        lignes = []
        for x in tables[t]:
            for autre in ("referrer_user", "referred_user"):
                if x.get(autre) not in (None, "", str(identifiant)):
                    x[autre] = "une autre personne"
            x = {k: v for k, v in x.items() if k != "id" and not (k in ("user_id", "uid", "used_by") and str(v) == str(identifiant))}
            lignes += _lignes(x) + [""]
        _section(f"{_TITRES.get(t, t.upper())} ({len(tables[t])})", lignes[:-1])
    _section("FICHIERS EN ATTENTE (effacés sous deux jours)", [f"- {f}" for f in fichiers])
    _section("COMPTE, RÉGLAGES ET SUIVI TECHNIQUE", _lignes(session))
    return ("NEXMOVE : COPIE DES DONNÉES\n"
            f"Faite le {maintenant:%d/%m/%Y à %H:%M} (temps universel). Ce fichier contient tout ce que le service garde sur ce compte.\n"
            "Il contient des informations personnelles : à ne pas transférer sans réfléchir.\n"
            "Tout effacer : envoyer /supprimer au bot.\n\n\n" + "\n\n\n".join(sections) + "\n")
