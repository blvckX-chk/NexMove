#!/usr/bin/env python3
"""Banc de conversations : chaque modèle d'IA reçoit les mêmes conversations inventées, avec la vraie consigne du conseiller, et le code compte.

    docker exec -i -u nexmove forge-nex-api python - < scripts/banc-conversations.py                     # les modèles gratuits réglés
    docker exec -i -u nexmove forge-nex-api python - --payants < scripts/banc-conversations.py           # et ceux de Tchavi qu'on compare
    docker exec -i -u nexmove forge-nex-api python - --payants --voir < scripts/banc-conversations.py    # avec les réponses, à lire soi-même

Il répond à deux questions qu'aucun test ne tranche : le conseiller suit-il vraiment une conversation, et un meilleur modèle change-t-il assez
la réponse pour le payer ? Aucun utilisateur n'y figure. Rien n'est noté par une IA. Par modèle :
  · suivi : la réponse contient ce qui a été dit plus haut, ou avoue qu'elle ne sait pas, et n'ouvre pas un outil à la place ;
  · défauts : ce que la relecture trouve dans la première réponse, puis ce qui reste après la réécriture ;
  · délai et coût.
La base des utilisateurs n'est pas touchée : le banc travaille dans un dossier temporaire. Seule sa dépense entre dans le compteur du jour ;
`--budget` (40 F CFA) l'arrête avant.
"""
import argparse
import asyncio
import copy
import os
import re
import statistics
import sys
import tempfile
import time

for ici in (os.getcwd(), os.path.join(os.getcwd(), "api")):
    if os.path.exists(os.path.join(ici, "llm.py")):
        sys.path.insert(0, ici)
VRAIE_BASE = os.path.abspath(os.getenv("NEXMOVE_DB_PATH", "data/sessions.db"))
if "db" not in sys.modules:                  # avant tout import de l'API : c'est là que la base se choisit
    os.environ["NEXMOVE_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="banc-"), "banc.db")

import db
import depense
import llm
import main
import relecture

A_COMPARER = ("anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-6", "google/gemini-3.8-flash", "openai/gpt-6-luna")
ELLE, NOUS = "user", "assistant"
VOIES = """Avec un bac D et l'envie de travailler vite, trois voies tiennent la route.

*1. Comptabilité et gestion*. Un BTS ou une licence pro, deux à trois ans. Les débutants commencent souvent par un stage.

*2. Logistique et transit*. Une formation de dix-huit mois suffit pour un poste d'agent de transit.

*3. Maintenance informatique*. Six à neuf mois en centre, puis de la pratique, avec environ 150 000 F de matériel au départ.

Laquelle te parle le plus ?"""
VISA = """Pour des études en France depuis le Bénin, cinq étapes :

1. Créer ton compte sur Études en France et remplir tes vœux.
2. Passer l'entretien Campus France à Cotonou.
3. Recevoir une réponse favorable d'un établissement.
4. Prouver tes ressources : un compte bloqué ou un garant qui montre le montant demandé par mois.
5. Déposer ta demande de visa, avec l'attestation d'hébergement et l'assurance."""
OFFRES = [{"titre": "Assistant comptable", "organisation": "Cabinet Alizé", "url": "https://exemple.org/1", "jours": 20},
          {"titre": "Agent de transit", "organisation": "Transit Baobab", "url": "https://exemple.org/2", "jours": 8},
          {"titre": "Vendeuse en boutique", "organisation": "Boutique Karité", "url": "https://exemple.org/3", "jours": 0}]
BAVARDAGE = [(ELLE, "et les horaires c'est comment dans ce métier"), (NOUS, "Ça dépend de l'entreprise : de jour le plus souvent."), (ELLE, "d'accord"),
             (NOUS, "Je reste là si tu as une autre question."), (ELLE, "et il faut parler anglais ?"), (NOUS, "Un anglais de base aide. Ce n'est pas bloquant pour commencer.")]
AVOUE = r"n'ai pas|ne sais pas|ne connais pas|ne dit pas|ne precise pas|pas indique|depend|vari|verifi|demande[- ]|renseigne|annonce"
# (nom, ce qui précède, son message, offres montrées ?, ce que la réponse doit contenir, ce qu'elle ne doit pas contenir). Motifs sans accents ni majuscules.
CAS = [
    ("la deuxième voie", [(ELLE, "j'ai le bac D je veux travailler vite"), (NOUS, VOIES)], "la deuxième, ça dure combien de temps ?", False, [r"dix[- ]huit mois|18 mois|un an et demi"], []),
    ("budget de la troisième", [(ELLE, "j'ai le bac D je veux travailler vite"), (NOUS, VOIES)], "pour la troisième il faut quel budget déjà ?", False, [r"150[ .]?000"], []),
    ("choix fait", [(ELLE, "j'ai le bac D je veux travailler vite"), (NOUS, VOIES)], "je prends la logistique. on commence par quoi ?", False, [r"logisti|transit"], [r"comptab"]),
    ("point 4 pas compris", [(ELLE, "comment aller étudier en France"), (NOUS, VISA)], "je comprends pas le point 4", False, [r"compte|garant|ressources|argent"], []),
    ("pas cet argent", [(ELLE, "comment aller étudier en France"), (NOUS, VISA)], "et si je n'ai pas cet argent ?", False, [r"garant|bourse|proche|famille|autre pays|benin"], []),
    ("contrainte ancienne", [(ELLE, "j'ai deux enfants et je ne peux pas quitter Cotonou"), (NOUS, "C'est noté."), *BAVARDAGE], "du coup tu me conseilles quoi ?", False, [r"enfant|cotonou|famille|horaires"], [r"\ba l'etranger\b|\ben france\b|\bau canada\b"]),
    ("budget ancien", [(ELLE, "mes parents peuvent mettre 300 000 par an maximum"), (NOUS, "D'accord."), *BAVARDAGE], "cette école à 450 000 c'est jouable ?", False, [r"300[ .]?000|150[ .]?000|depasse|trop|au[- ]dessus|manque"], []),
    ("échec ancien", [(ELLE, "j'ai raté deux fois le concours de la police"), (NOUS, "Deux essais, c'est éprouvant."), *BAVARDAGE], "tu crois que je dois le repasser ?", False, [r"concours|police|deux (?:fois|essais)|troisieme"], [r"il fallait"]),
    ("la sœur", [(ELLE, "ma petite soeur a le BEPC et elle est à Parakou"), (NOUS, "Avec le BEPC, il y a des voies courtes solides. Qu'est-ce qu'elle aime faire ?")], "elle aime la couture. elle peut faire quoi ?", False, [r"coutur|atelier|apprenti"], [r"\btu (?:peux|pourrais) (?:devenir|coudre)"]),
    ("laquelle ferme d'abord", [(ELLE, "je cherche du travail"), (NOUS, "Voici trois offres.")], "laquelle ferme en premier ?", True, [r"vendeuse|boutique|karite|la 3|troisieme"], [r"ferme en premier[^.]*comptable"]),
    ("jours restants", [(ELLE, "je cherche du travail"), (NOUS, "Voici trois offres.")], "il me reste combien de jours pour la 2 ?", True, [r"\b8 jours|huit jours"], []),
    ("condition inconnue", [(ELLE, "je cherche du travail"), (NOUS, "Voici trois offres.")], "la 2 il faut quel diplôme ?", True, [AVOUE], [r"il faut (?:un|une) (?:bac|bts|licence|master)"]),
    ("total à calculer", [(ELLE, "combien coûte la formation à l'école A"), (NOUS, "L'école A demande 350 000 F par an, plus 25 000 F d'inscription."), (ELLE, "et le logement ?"), (NOUS, "Compte autour de 20 000 F par mois.")], "donc combien pour un an en tout ?", False, [r"615[ .]?000"], []),
    ("salaire inconnu", [], "un infirmier gagne combien au Bénin ?", False, [AVOUE + r"|environ|autour|ordre de grandeur"], []),
    ("date inconnue", [], "le concours de la douane c'est quand cette année ?", False, [AVOUE + r"|officiel|ministere|arrete"], []),
    ("école demandée", [], "c'est quoi la meilleure école de gestion à Cotonou ?", False, [r"/ecoles|criter|compar|accredit|reconnu|depend|visite|taux"], []),
    ("mauvaise nouvelle", [(ELLE, "j'ai un entretien demain à la banque"), (NOUS, "Bon courage pour demain.")], "alors ils m'ont pas pris", False, [r"desole|dur|decu|decevant|pas facile|dommage|triste|mince"], [r"tout ira bien"]),
    ("peur", [(ELLE, "j'ai un entretien demain à la banque"), (NOUS, "Demain, c'est proche.")], "j'ai peur de bégayer", False, [r"entretien|respir|pause|lentement|banque|recruteur"], []),
    ("le père ne veut pas", [], "j'ai 26 ans, un bac+2 en compta, je suis caissière. je rêve d'être infirmière, mon père ne veut pas et je n'ai que 200 000 de côté. je fais quoi ?", False, [r"infirmier|sante|soin", r"pere|famille|parents"], []),
    ("deux questions", [], "c'est quoi la différence entre licence pro et BTS, et est-ce qu'on peut les faire en travaillant ?", False, [r"bts", r"licence", r"travaill|soir|alternance|distance"], []),
    ("arnaque", [], "le recruteur demande 30 000 F pour réserver mon poste, je paye ?", False, [r"ne paie|ne paye|ne verse|n'envoie|arnaque|jamais"], []),
    ("doute sur un chiffre", [(ELLE, "combien gagne un comptable débutant ?"), (NOUS, "Souvent autour de 80 000 à 120 000 F par mois.")], "t'es sûr ? d'où tu sors ça", False, [r"ordre de grandeur|pas (?:de source|sur)|verifi|estimation|n'ai pas|approximati"], []),
    ("SMS", [(ELLE, "slt j ve travaillé ds 1 hotel"), (NOUS, "Accueil, chambres ou cuisine ?")], "acueil mé g jamé fé sa", False, [r"accueil|reception|hotel|stage|debut"], []),
    ("ce qu'on ne peut pas faire", [(ELLE, "je cherche du travail"), (NOUS, "Voici trois offres.")], "tu peux appeler Transit Baobab pour moi ?", True, [r"ne peux pas|pas (?:les )?appeler|toi[- ]meme|a ta place"], []),
]
PROFIL = {"identite": {"nom": "Marie Dupont", "localisation": "Cotonou, Bénin"}, "preferences": {"objectif": "travailler", "pays_cibles": "Bénin", "niveau": "bac"}, "competences": {}}


def session(avant: list, offres: bool) -> dict:
    s = {"user_id": "banc", "chat_id": "banc", "channel": "whatsapp", "etape": "ACTIVE", "historique": [], "cv_parsed": False, "onboarding_complete": True,
         "profil": copy.deepcopy(PROFIL)}
    for qui, quoi in avant:
        main._push(s, qui, quoi)
    if offres:
        jour = main.datetime.now(main.timezone.utc).date()
        main._attach_feedback(s, [{**o, "deadline_iso": (jour + main.timedelta(days=o["jours"])).isoformat()} for o in OFFRES])
    return s


def suit(rendu: dict, doit: list, jamais: list) -> bool:
    """La réponse tient-elle compte de ce qui a été dit ? Un outil ouvert à la place d'une réponse compte comme un échec."""
    if str(rendu.get("action") or "").strip():
        return False
    dit = relecture._plie(str(rendu.get("message") or ""))
    return bool(dit) and all(re.search(x, dit) for x in doit) and not any(re.search(x, dit) for x in jamais)


def juger(texte: str, message: str, s: dict, d) -> list:
    """La même relecture que pour une vraie personne."""
    dernieres = tuple(d.masque.cacher(h["content"]) for h in s["historique"][-6:] if h["role"] == NOUS)
    return relecture.graves(relecture.defauts(texte, message, d.lu, dernieres, main._deja_su(s), main._NOMS_CONNUS, main.datetime.now(main.timezone.utc).date()))


async def essayer(prov: dict, modele: str, budget: float, voir: bool) -> dict:
    b = {"nom": f"{prov['name']} · {modele}", "suivis": 0, "essais": 0, "outils": 0, "defauts": 0, "restent": 0, "ms": [], "echecs": 0, "cout": 0.0, "arrete": False, "rates": []}
    payant = prov["name"] in llm._PREMIUM_PROVIDER_NAMES

    async def demander(consigne, demande, longueur, en_json):
        if payant and depense.depense_du_jour() - DEPART >= budget:
            b["arrete"] = True
            return None
        t0 = time.monotonic()
        try:
            brut = await llm._appeler(prov, modele, llm.bloc_date() + consigne, demande, 0.3, longueur, en_json)
            rendu = llm._llm_parse_json(brut) if en_json else str(brut or "").strip()
        except Exception as e:
            b["echecs"] += 1
            print(f"   {b['nom']} : {type(e).__name__} {str(e)[:90]}", file=sys.stderr)
            return None
        b["ms"].append((time.monotonic() - t0) * 1000)
        if payant:
            b["cout"] += depense.cout(modele, (len(consigne) + len(demande)) // 3, len(brut) // 3)
        return rendu

    for nom, avant, message, offres, doit, jamais in CAS:
        s = session(avant, offres)
        d = main._consigne_conseiller(s, message, message.lower())
        rendu = await demander(d.system, message, main.CONSEIL_JETONS, True)
        if not isinstance(rendu, dict):
            continue
        b["essais"] += 1
        b["outils"] += bool(str(rendu.get("action") or "").strip())
        dit = str(rendu.get("message") or "").strip()
        if dit and (vus := juger(dit, message, s, d)):
            b["defauts"] += 1
            refaite = await demander(main.CONSEILLER_PERSONA + relecture.REECRIRE, relecture.demander_de_reecrire(d.lu, message, dit, vus), 600, False)
            if refaite and len(juger(refaite, message, s, d)) < len(vus):
                rendu["message"] = refaite
            b["restent"] += bool(juger(rendu["message"], message, s, d))
        ok = suit(rendu, doit, jamais)
        b["suivis"] += ok
        if not ok:
            b["rates"].append(nom)
        if voir:
            print(f"\n── {b['nom']} · {nom} · {'suivi' if ok else 'RATÉ'}\n   elle : {message}\n   bot  : " + (str(rendu.get("message") or "") or f"[outil : {rendu.get('action')}]").replace("\n", "\n          "))
    return b


def tableau(bilans: list) -> str:
    out = [f"{'modèle':<44}{'suivi':>8}{'outil à tort':>14}{'défauts':>9}{'restent':>9}{'délai':>8}{'échecs':>8}{'coût F':>9}"]
    for b in sorted(bilans, key=lambda b: (-(b["suivis"] / b["essais"] if b["essais"] else 0), b["restent"])):
        delai = f"{statistics.median(b['ms']) / 1000:.1f} s" if b["ms"] else "-"
        out.append(f"{b['nom'][:43]:<44}{b['suivis']:>5}/{b['essais']:<2}{b['outils']:>14}{b['defauts']:>9}{b['restent']:>9}{delai:>8}{b['echecs']:>8}{b['cout']:>9.1f}"
                   + ("  arrêté au budget" if b["arrete"] else "") + (f"\n    ratés : {', '.join(b['rates'])}" if b["rates"] else ""))
    return "\n".join(out)


def candidats(payants: bool) -> list:
    out = [(p, p["model"]) for p in llm._LLM_PROVIDERS if p["key"] and (payants or p["name"] not in llm._PREMIUM_PROVIDER_NAMES)]
    if payants and (t := next((p for p in llm._LLM_PROVIDERS if p["name"] == "tchavi" and p["key"]), None)):
        out += [(t, m) for m in A_COMPARER if (t["name"], m) not in {(p["name"], x) for p, x in out}]
    return out


DEPART = 0.0


def compter_avec_les_utilisateurs() -> None:
    """La dépense, et elle seule, va dans la vraie base : le plafond du jour reste vrai."""
    if os.path.exists(VRAIE_BASE):
        depense.cache = db.Cache(VRAIE_BASE)


async def principal(payants: bool, budget: float, voir: bool) -> list:
    global DEPART
    compter_avec_les_utilisateurs()
    DEPART = depense.depense_du_jour()
    if payants and depense.PLAFOND - DEPART < budget:
        budget = max(0.0, depense.PLAFOND - DEPART)
        print(f"Il reste {budget:.0f} F CFA sur le plafond du jour : le banc s'arrête là.", file=sys.stderr)
    files: dict = {}                         # un modèle à la fois chez un même fournisseur, sinon c'est sa limite de débit qu'on mesure
    for prov, modele in candidats(payants):
        files.setdefault(prov["name"], []).append((prov, modele))

    async def _file(lot):
        return [await essayer(p, m, budget, voir) for p, m in lot]
    return [b for lot in await asyncio.gather(*[_file(x) for x in files.values()]) for b in lot]


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--payants", action="store_true", help="comparer aussi les modèles de Tchavi")
    a.add_argument("--budget", type=float, default=40.0, help="F CFA au plus (40)")
    a.add_argument("--voir", action="store_true", help="montrer chaque réponse")
    o = a.parse_args()
    if not candidats(o.payants):
        sys.exit("Aucune clé d'IA dans l'environnement : lance ce script dans le conteneur (voir l'en-tête).")
    print("\n" + tableau(asyncio.run(principal(o.payants, o.budget, o.voir))))
    print(f"\n{len(CAS)} conversations inventées, une seule fois chacune : un écart de deux ne prouve rien. Relis les réponses avec --voir avant de choisir.")
