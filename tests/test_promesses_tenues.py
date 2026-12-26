"""Un message écrit en dur ne promet pas ce que le code ne fait pas.

D'OÙ VIENT CE FICHIER. Le 20/12/2026, un testeur a envoyé son CV sur WhatsApp, l'analyse est
tombée, et le bot lui a répondu :

    « Le service d'analyse est momentanément indisponible. Renvoie ton CV dans une minute ·
      je m'en occupe dès que possible. »

Le `return` était sur la ligne suivante. Rien n'était mis en file, le CV n'était pas conservé,
personne ne revenait vers lui. Il a publié la capture en commentaire d'un post LinkedIn.

Le plus gênant n'est pas la panne : c'est que `CONSEILLER_PERSONA` interdit EXPLICITEMENT au
modèle d'annoncer une action au futur qu'il ne fait pas, avec cette phrase — « une promesse non
tenue coûte plus qu'un refus clair ». La règle était imposée au modèle et enfreinte par un texte
écrit à la main, que la règle ne pouvait pas atteindre.

Ce fichier porte donc sur la FAMILLE : tout texte livré à un utilisateur, d'où qu'il vienne
dans le code.

COMPLÉTÉ LE 20/12/2026, QUELQUES HEURES APRÈS SA PREMIÈRE VERSION, en vérifiant au lieu de
supposer. La première version ne lisait que `deliver_text`. Or trois envois atteignent
l'utilisateur sans passer par lui, en appelant directement `send_message` : la récompense de
parrainage, la relance des testeurs silencieux, et les alertes à l'administrateur. Les deux
premiers sont des messages d'utilisateur que le scanner ne voyait pas — et la relance d'un
testeur silencieux est précisément l'endroit où « je reviens vers toi » est le plus tentant.
Aucun des deux ne contenait de promesse ce jour-là ; le défaut n'était pas dans le texte, il
était dans la porte laissée sans surveillance. Un test de famille qui ne couvre qu'une porte
sur deux est un test qui rassure.
"""
from __future__ import annotations

import ast
import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
import main

API = Path(__file__).resolve().parents[1] / "api"

# Promesses d'une action FUTURE et AUTONOME, c'est-à-dire qui n'attend rien de la personne.
# « Renvoie-moi le lien et je m'en occupe » n'en est pas une : l'action dépend d'un geste de
# l'utilisateur, et elle est bien exécutée quand il le fait. Ce qu'on interdit, c'est de laisser
# croire que quelque chose va se passer tout seul.
PROMESSES_INTERDITES = [
    r"d[èe]s que possible",
    r"je reviens vers (toi|vous)",
    r"je (te|vous) recontacte",
    r"je (te|vous) pr[ée]viens d[èe]s",
    r"je m'en occupe d[èe]s",
    r"je (te|vous) tiens au courant",
    r"on revient vers (toi|vous)",
]


# Toutes les portes par lesquelles un texte écrit en dur atteint une personne.
# `send_message` est la fonction de transport brute : elle sert aussi à prévenir l'administrateur,
# et ces alertes-là n'ont pas à être polies. On les écarte explicitement plus bas, jamais en
# silence — et un test vérifie que cette exclusion ne finit pas par tout avaler.
# `Illisible` et `EnvoiRate` portent un texte écrit pour la personne (v4.88) ; `_err` le compose.
PORTES_UTILISATEUR = ("deliver_text", "deliver_menu", "deliver_feedback", "send_message", "Illisible", "EnvoiRate", "_err")


def _vise_ladministrateur(appel: ast.Call, fonction_englobante: str) -> bool:
    """Un envoi destiné à l'administrateur, et non à un utilisateur."""
    if "admin" in fonction_englobante.lower():
        return True
    if appel.args:
        return any(isinstance(n, ast.Name) and "ADMIN" in n.id
                   for n in ast.walk(appel.args[0]))
    return False


def _morceaux_fixes(arg: ast.expr) -> list[str]:
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return [arg.value]
    if isinstance(arg, ast.JoinedStr):     # f-string : on ne lit que les parties fixes
        return [v.value for v in arg.values
                if isinstance(v, ast.Constant) and isinstance(v.value, str)]
    return []


def _textes_livres_a_lutilisateur() -> list[tuple[str, int, str, str]]:
    """Tous les littéraux de chaîne livrés à une personne, avec fichier, ligne et porte employée.

    On passe par l'AST et non par une recherche de motif : une recherche de motif attraperait
    aussi `CONSEILLER_PERSONA`, qui CITE ces tournures pour les interdire. C'est précisément la
    différence entre le texte qui énonce la règle et le texte qui la viole.
    """
    trouves: list[tuple[str, int, str, str]] = []

    def descendre(noeud: ast.AST, englobante: str) -> None:
        for enfant in ast.iter_child_nodes(noeud):
            if isinstance(enfant, ast.AsyncFunctionDef | ast.FunctionDef):
                descendre(enfant, enfant.name)
                continue
            if isinstance(enfant, ast.Call):
                fn = enfant.func
                porte = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                if porte in PORTES_UTILISATEUR and not _vise_ladministrateur(enfant, englobante):
                    for arg in list(enfant.args) + [kw.value for kw in enfant.keywords]:
                        for m in _morceaux_fixes(arg):
                            trouves.append((fichier.name, enfant.lineno, m, porte))
            descendre(enfant, englobante)

    for fichier in sorted(API.glob("*.py")):
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
        descendre(arbre, "<module>")
    return trouves


def test_le_scanner_voit_bien_les_messages_utilisateur():
    """Garde-fou du garde-fou : un test qui ne trouve rien passe toujours."""
    textes = _textes_livres_a_lutilisateur()
    assert len(textes) > 50, (
        f"seulement {len(textes)} messages trouvés — le scanner ne voit plus les envois, "
        "donc le test ci-dessous serait vert sans rien vérifier")


def test_le_scanner_couvre_aussi_les_envois_directs():
    """L'exclusion des alertes d'administration ne doit pas devenir une porte dérobée.

    Deux envois atteignent l'utilisateur sans passer par `deliver_text` : la récompense de
    parrainage et la relance d'un testeur silencieux. Si ce compte tombe à zéro, c'est soit
    qu'ils ont disparu, soit que `_vise_ladministrateur` s'est mis à tout écarter — et dans ce
    cas le test précédent reste vert sans plus rien couvrir."""
    directs = [t for t in _textes_livres_a_lutilisateur() if t[3] == "send_message"]
    assert len(directs) >= 2, (
        f"seulement {len(directs)} envois directs retenus. Les messages qui partent par "
        "`send_message` vers un utilisateur ne sont plus contrôlés — or la relance d'un testeur "
        "silencieux est l'endroit le plus tentant pour une promesse qu'on ne tient pas.")


def test_aucun_message_ne_promet_une_action_quon_ne_fait_pas():
    fautifs = []
    for nom_fichier, ligne, texte, porte in _textes_livres_a_lutilisateur():
        for motif in PROMESSES_INTERDITES:
            if re.search(motif, texte, re.IGNORECASE):
                fautifs.append(
                    f"{nom_fichier}:{ligne} ({porte}) — « {texte[:110]} » (motif : {motif})")
    assert not fautifs, (
        "Des messages promettent une action future que le code n'exécute pas :\n  "
        + "\n  ".join(fautifs)
        + "\n\nSoit le code tient la promesse (file d'attente, relance, rappel), soit le message "
          "dit seulement ce que la personne peut faire elle-même. Une promesse non tenue coûte "
          "plus qu'un refus clair.")


def test_lanalyse_de_cv_reessaie_avant_dabandonner(monkeypatch):
    """Une surcharge de fournisseur dure quelques secondes : abandonner au premier échec, c'est
    renvoyer la personne faire le travail à notre place."""
    essais, pauses = [], []

    async def _consensus(*a, **k):
        essais.append(1)
        if len(essais) == 1:
            raise RuntimeError("503")
        return {"identite": {"nom": "Marie Dupont"}}

    async def _dort(duree):
        pauses.append(duree)
    monkeypatch.setattr(main, "build_profile_consensus", _consensus)
    monkeypatch.setattr(main.asyncio, "sleep", _dort)
    profil = asyncio.run(main._profil_du_document({}, b"", "cv.pdf", "Marie Dupont, comptable à Cotonou", None))
    assert profil["identite"]["nom"] == "Marie Dupont" and len(essais) == 2
    assert pauses == [main.CV_ANALYSE_RETRY_PAUSE_S] and pauses[0] > 0, (
        "le second essai doit laisser retomber la surcharge avant de relancer")


def test_le_consensus_de_profil_dit_quil_peut_lever():
    """La docstring annonçait « jamais de panne » alors que son repli de dernier recours est
    lui-même un `call_groq`, qui lève une 503 quand toute la chaîne est indisponible."""
    arbre = ast.parse((API / "llm.py").read_text(encoding="utf-8"))
    fn = next((n for n in ast.walk(arbre)
               if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)
               and n.name == "build_profile_consensus"), None)
    assert fn is not None, "`build_profile_consensus` est introuvable dans api/llm.py"
    doc = ast.get_docstring(fn) or ""
    assert "HTTPException" in doc and "appelant" in doc, (
        "la docstring de `build_profile_consensus` doit dire que l'exception remonte à "
        "l'appelant quand TOUS les fournisseurs sont indisponibles — sinon le prochain appelant "
        "croira, comme le précédent, qu'il n'a rien à traiter.")
