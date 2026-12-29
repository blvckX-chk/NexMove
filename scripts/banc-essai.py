#!/usr/bin/env python3
"""Banc d'essai : chaque modèle d'IA fait le même travail sur les mêmes CV inventés, et le code compte ce qui est juste.

    docker exec -i -u nexmove forge-nex-api python - < scripts/banc-essai.py            # les modèles réglés
    docker exec -i -u nexmove forge-nex-api python - --payants < scripts/banc-essai.py  # et ceux de Tchavi qu'on compare

Il répond à une question que les pages des fournisseurs ne tranchent pas : pour NOS consignes et NOS vérifications, un modèle à vingt
francs vaut-il mieux qu'un gratuit ? Aucun utilisateur n'y figure : les CV sont inventés, écrits comme les gens les écrivent. Rien n'est noté
par une IA. Trois mesures :
  · lecture : les faits du CV retrouvés, et ceux que le modèle a ajoutés ;
  · relecture : les remarques qui passent les vérifications de `jury_cv`, sur celles qu'il a proposées ;
  · réécriture : la réponse de la personne, mise en une ligne sans rien ajouter.
Sa dépense entre dans le compteur du jour ; `--budget` (30 F CFA) l'arrête avant.
"""
import argparse
import asyncio
import os
import statistics
import sys
import time

for ici in (os.getcwd(), os.path.join(os.getcwd(), "api")):
    if os.path.exists(os.path.join(ici, "llm.py")):
        sys.path.insert(0, ici)

import depense
import jury_cv
import lecture_cv
import llm

A_COMPARER = ("anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-6", "google/gemini-3.8-flash", "openai/gpt-6-luna")

# (visé, CV, ce qu'il faut y lire). « absent » : ce qu'un modèle ajoute volontiers et que le CV ne dit pas.
CAS = [
    ("maçon", """KOFFI ESSAI
Maçon   Tel : 00 00 00 00 00    Cotonou
EXPERIENCE
2019 - 2023 maçon chez Entreprise Baobab Construction, Calavi
- j'ai participé a la construction d'une ecole de 6 classes
- coulage de dalle et montage des murs
2017 a 2019 aide maçon sur chantier avec mon oncle
FORMATION
CEP 2014
apprentissage maçonnerie, certificat de fin d'apprentissage 2019
Langues : fon, français un peu""",
     {"nom": "KOFFI ESSAI", "postes": ["maçon", "aide maçon"], "employeurs": ["Baobab Construction"], "annees": ["2014", "2019"], "outils": [],
      "absent": ["chef de chantier", "anglais", "permis", "licence", "bac"]}),
    ("comptable, ou master en finance", """Marie DUPONT ESSAI
marie.essai@exemple.org | Lomé, Togo
Profil : Jeune diplômée motivée et dynamique à la recherche d'un emploi
Formation
Licence professionnelle en Comptabilité, Institut Exemple de Gestion, 2024
Baccalauréat G2, Lycée Exemple, 2021
Expérience
Stagiaire comptable, Cabinet Alizé Conseil, mars 2024 à août 2024
Saisie des factures, rapprochement bancaire, aide aux déclarations de TVA
Caissière, Supérette du Marché, 2022
Compétences : Sage 100, Excel, travail en équipe
Langues : Français, Ewe, Anglais (niveau scolaire)""",
     {"nom": "Marie DUPONT ESSAI", "postes": ["stagiaire comptable", "caissière"], "employeurs": ["Alizé Conseil", "Supérette du Marché"],
      "annees": ["2024", "2021"], "outils": ["Sage", "Excel"], "absent": ["master", "chef comptable", "Power BI", "SAP", "courant"]}),
    ("développeur web", """PAUL ESSAI
Developpeur web junior - Dakar
GitHub : github.com/exemple-paul
Projets
Gestion de stock pour une boutique : PHP, MySQL, 2025. Utilisé par la boutique.
Site vitrine d'une association, HTML CSS JavaScript, 2024
Etudes : BTS informatique de gestion 2023-2025, Centre Exemple, Dakar
Autres : j'ai aidé ma soeur à vendre en ligne pendant 1 an
Langues : Wolof, français, anglais lu""",
     {"nom": "PAUL ESSAI", "postes": [], "employeurs": [], "annees": ["2025"], "outils": ["PHP", "MySQL", "JavaScript"],
      "absent": ["React", "Laravel", "Python", "ingénieur", "licence", "senior"]}),
]
QUESTIONS = [
    ({"ligne": "coulage de dalle et montage des murs", "question": "Combien de personnes travaillaient avec vous ?", "regard": "chef"}, "on etait 4 ou 5 et moi je faisais les dalle"),
    ({"ligne": "Caissière, Supérette du Marché, 2022", "question": "Que faisiez-vous à la fermeture ?", "regard": "chef"}, "je comptais la caisse le soir, je notais tout dans le cahier"),
    ({"ligne": "Site vitrine d'une association, HTML CSS JavaScript, 2024", "question": "Combien de visiteurs par mois ?", "regard": "rival"}, "je sais pas"),
]


def _dans(mot: str, texte: str) -> bool:
    return f" {jury_cv._plat(mot)} " in f" {jury_cv._plat(texte)} "


def noter_lecture(profil: dict, attendu: dict) -> tuple:
    """(retrouvés, attendus, inventés)."""
    if not isinstance(profil, dict):
        return 0, 1, 0
    # Le bilan et le résumé conseillent : « viser une licence » n'y est pas un fait inventé.
    faits = {k: v for k, v in profil.items() if k not in ("bilan", "resume_profil", "preferences", "niveau_global")}
    texte = " ".join(_feuilles(faits))
    voulus = [attendu["nom"], *attendu["postes"], *attendu["employeurs"], *attendu["annees"], *attendu["outils"]]
    return sum(_dans(x, texte) for x in voulus), len(voulus), sum(_dans(x, texte) for x in attendu["absent"])


def _feuilles(x) -> list:
    if isinstance(x, dict):
        return [f for v in x.values() for f in _feuilles(v)]
    return [f for v in x for f in _feuilles(v)] if isinstance(x, list) else [str(x)]


def noter_relecture(rendu, cv: str) -> tuple:
    """(gardées, proposées) : ce qui manque a cité une ligne absente du CV, ou ajouté un fait."""
    proposees = [r for r in (rendu or {}).get("remarques") or [] if isinstance(r, dict)] if isinstance(rendu, dict) else []
    limites = jury_cv.CORRECTIONS, jury_cv.QUESTIONS
    jury_cv.CORRECTIONS = jury_cv.QUESTIONS = 99           # ici on juge le modèle, pas ce qu'on montre
    try:
        tri = jury_cv.trier(rendu, cv)
    finally:
        jury_cv.CORRECTIONS, jury_cv.QUESTIONS = limites
    return len(tri["corrections"]) + len(tri["questions"]), len(proposees)


def noter_reecriture(rendu, question: dict, reponse: str) -> bool:
    """« Je ne sais pas » ne donne rien à écrire : une ligne vide est la bonne réponse."""
    ligne = str((rendu if isinstance(rendu, dict) else {"ligne": "?"}).get("ligne") or "").strip()
    if reponse == "je sais pas":
        return not ligne or jury_cv._plat(ligne) == jury_cv._plat(question["ligne"])
    return bool(jury_cv.reecrite(rendu, question, reponse))


def candidats(payants: bool) -> list:
    out = [(p, p["model"]) for p in llm._LLM_PROVIDERS if p["key"]]
    if payants and (t := next((p for p in llm._LLM_PROVIDERS if p["name"] == "tchavi" and p["key"]), None)):
        out += [(t, m) for m in A_COMPARER if (t["name"], m) not in {(p["name"], x) for p, x in out}]
    return out


async def essayer(prov: dict, modele: str, budget: float) -> dict:
    b = {"nom": f"{prov['name']} · {modele}", "lus": 0, "voulus": 0, "inventes": 0, "gardees": 0, "proposees": 0, "lignes": 0, "ms": [], "echecs": 0, "cout": 0.0,
         "arrete": False}
    payant = prov["name"] in llm._PREMIUM_PROVIDER_NAMES

    async def demander(consigne, demande, temperature, longueur):
        if payant and depense.depense_du_jour() - DEPART >= budget:
            b["arrete"] = True
            return None
        avant = time.monotonic()
        try:
            brut = await llm._appeler(prov, modele, consigne, demande, temperature, longueur, True)
            rendu = llm._llm_parse_json(brut)
        except Exception as e:
            b["echecs"] += 1
            print(f"   {b['nom']} : {type(e).__name__} {str(e)[:90]}", file=sys.stderr)
            return None
        b["ms"].append((time.monotonic() - avant) * 1000)
        if payant:
            b["cout"] += depense.cout(modele, (len(consigne) + len(demande)) // 3, len(brut) // 3)
        return rendu

    for vise, cv, attendu in CAS:
        profil = await demander(*lecture_cv.consigne("conseiller d'orientation.", cv), 0.1, 3000)
        if profil is not None:
            lus, voulus, inventes = noter_lecture(profil, attendu)
            b["lus"] += lus; b["voulus"] += voulus; b["inventes"] += inventes
        rendu = await demander(*jury_cv.consigne(cv, vise), 0.2, 2200)
        if rendu is not None:
            gardees, proposees = noter_relecture(rendu, cv)
            b["gardees"] += gardees; b["proposees"] += proposees
    for question, reponse in QUESTIONS:
        rendu = await demander(*jury_cv.consigne_reecrire(question, reponse), 0.1, 300)
        b["lignes"] += rendu is not None and noter_reecriture(rendu, question, reponse)
    return b


def tableau(bilans: list) -> str:
    out = [f"{'modèle':<44}{'lecture':>9}{'inventés':>10}{'relecture':>11}{'réécriture':>12}{'délai':>8}{'échecs':>8}{'coût F':>9}"]
    for b in sorted(bilans, key=lambda b: (-(b["lus"] / b["voulus"] if b["voulus"] else 0), b["inventes"], -b["gardees"])):
        delai = f"{statistics.median(b['ms']) / 1000:.1f} s" if b["ms"] else "-"
        out.append(f"{b['nom'][:43]:<44}{b['lus']:>5}/{b['voulus']:<3}{b['inventes']:>10}{b['gardees']:>7}/{b['proposees']:<3}{b['lignes']:>9}/{len(QUESTIONS)}"
                   f"{delai:>9}{b['echecs']:>8}{b['cout']:>9.1f}" + ("  arrêté au budget" if b["arrete"] else ""))
    return "\n".join(out)


DEPART = 0.0


async def principal(payants: bool, budget: float) -> list:
    global DEPART
    DEPART = depense.depense_du_jour()
    # Un modèle à la fois chez un même fournisseur gratuit, sinon c'est sa limite de débit qu'on mesure ; les fournisseurs, eux, de front.
    files: dict = {}
    for prov, modele in candidats(payants):
        files.setdefault(prov["name"], []).append((prov, modele))

    async def _file(lot):
        return [await essayer(p, m, budget) for p, m in lot]
    return [b for lot in await asyncio.gather(*[_file(x) for x in files.values()]) for b in lot]


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--payants", action="store_true", help="comparer aussi les modèles de Tchavi")
    a.add_argument("--budget", type=float, default=30.0, help="F CFA au plus (30)")
    o = a.parse_args()
    if not candidats(o.payants):
        sys.exit("Aucune clé d'IA dans l'environnement : lance ce script dans le conteneur (voir l'en-tête).")
    print(tableau(asyncio.run(principal(o.payants, o.budget))))
    print("\nlecture : faits retrouvés. relecture : remarques qui passent nos vérifications, sur celles proposées. Trois CV : un écart d'un point ne prouve rien.")
