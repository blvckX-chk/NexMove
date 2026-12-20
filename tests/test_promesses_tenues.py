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

Ce fichier porte donc sur la FAMILLE : tout texte livré à un utilisateur par `deliver_text`,
d'où qu'il vienne dans le code.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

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


def _textes_livres_a_lutilisateur() -> list[tuple[str, int, str]]:
    """Tous les littéraux de chaîne passés à `deliver_text`, avec leur fichier et leur ligne.

    On passe par l'AST et non par une recherche de motif : une recherche de motif attraperait
    aussi `CONSEILLER_PERSONA`, qui CITE ces tournures pour les interdire. C'est précisément la
    différence entre le texte qui énonce la règle et le texte qui la viole.
    """
    trouves: list[tuple[str, int, str]] = []
    for fichier in sorted(API.glob("*.py")):
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.Call):
                continue
            fn = noeud.func
            nom = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if nom != "deliver_text":
                continue
            for arg in list(noeud.args) + [kw.value for kw in noeud.keywords]:
                morceaux: list[str] = []
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    morceaux.append(arg.value)
                elif isinstance(arg, ast.JoinedStr):   # f-string : on ne lit que les parties fixes
                    morceaux += [v.value for v in arg.values
                                 if isinstance(v, ast.Constant) and isinstance(v.value, str)]
                for m in morceaux:
                    trouves.append((fichier.name, noeud.lineno, m))
    return trouves


def test_le_scanner_voit_bien_les_messages_utilisateur():
    """Garde-fou du garde-fou : un test qui ne trouve rien passe toujours."""
    textes = _textes_livres_a_lutilisateur()
    assert len(textes) > 50, (
        f"seulement {len(textes)} messages trouvés — le scanner ne voit plus `deliver_text`, "
        "donc le test ci-dessous serait vert sans rien vérifier")


def test_aucun_message_ne_promet_une_action_quon_ne_fait_pas():
    fautifs = []
    for nom_fichier, ligne, texte in _textes_livres_a_lutilisateur():
        for motif in PROMESSES_INTERDITES:
            if re.search(motif, texte, re.IGNORECASE):
                fautifs.append(f"{nom_fichier}:{ligne} — « {texte[:110]} » (motif : {motif})")
    assert not fautifs, (
        "Des messages promettent une action future que le code n'exécute pas :\n  "
        + "\n  ".join(fautifs)
        + "\n\nSoit le code tient la promesse (file d'attente, relance, rappel), soit le message "
          "dit seulement ce que la personne peut faire elle-même. Une promesse non tenue coûte "
          "plus qu'un refus clair.")


def test_lanalyse_de_cv_reessaie_avant_dabandonner():
    """Une surcharge de fournisseur dure quelques secondes : abandonner au premier échec, c'est
    renvoyer la personne faire le travail à notre place."""
    src = (API / "main.py").read_text(encoding="utf-8")
    debut = src.index("async def process_cv(")
    fin = src.index("\nasync def ", debut + 10)
    corps = src[debut:fin]
    assert corps.count("build_profile_consensus(") >= 2, (
        "`process_cv` n'appelle `build_profile_consensus` qu'une fois : il n'y a pas de second "
        "essai, et le premier échec de la chaîne LLM renvoie la personne faire le travail.")
    assert "CV_ANALYSE_RETRY_PAUSE_S" in corps, (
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
