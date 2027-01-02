"""Ce que les modules sortis de `main.py` ont le droit de connaître (v4.85 à v4.87).

Un module sorti n'aide que s'il se lit et s'essaie seul. Le jour où l'un d'eux importe la base ou un canal, il
redevient un morceau de `main.py` rangé ailleurs.
"""
import ast
import os
import pathlib
import subprocess
import sys

import pytest

API = pathlib.Path(__file__).resolve().parent.parent / "api"
SORTIS = {                                     # module : les autres modules du bot qu'il peut importer
    "affiches": {"coordonnees", "dates", "employeurs", "sources_officielles"},
    "documents": {"dates", "texte"},
    "doute": {"annonces", "dates", "employeurs", "texte"},
    "extraits": {"sources_officielles"},
    "chercher": {"conditions", "fiches", "genres", "offres_publiques", "pertinence", "recherche", "sources_officielles"},
    "chaine": {"dates", "offres_publiques", "pertinence", "reseaux", "sources_officielles"},
    "intitules": {"sources_officielles"},
    "offres_publiques": {"annonces", "dates", "fiches", "genres", "intitules", "pertinence", "sources_officielles", "suivi"},
    "temoignages": set(),
    "suivi": {"dates", "sources_officielles"},
    "reseaux": {"arrivees", "dates", "offres_publiques", "rubriques", "sources_officielles"},
    "rubriques": set(),
    "arrivees": set(),
    "story": set(),
    "atelier": {"documents"},
    "demarrer": set(),
    "depense": {"db"},
    "coordonnees": set(),
    "dates": {"texte"},
    "texte": set(),
    "garde": {"sources_officielles"},
    "forme": set(),
    "accords": set(),
    "relance": set(),
    "conditions": {"dates", "pertinence", "sources_officielles", "texte"},
    "fiches": {"conditions", "dates", "pertinence", "sources_officielles", "texte"},
    "copie": {"confidences"},
    "portes": set(),
    "confidences": {"coordonnees", "dates", "fil", "langage"},
    "memoire": {"confidences", "langage", "orientation", "sources_officielles", "texte"},
    "lecture_cv": {"garde", "texte"},
    "jury_cv": {"garde", "sources_officielles"},
    "annonces": {"dates", "pertinence", "routage", "sources_officielles"},
    "france": {"http_client", "pannes", "pertinence", "sources_officielles"},
    "genres": {"pertinence", "sources_officielles"},
    "recherche": {"accueil", "annonces", "catalogue", "conditions", "dates", "fiches", "france", "garde", "genres", "pertinence", "routage", "sources_officielles", "texte"},
    "catalogue": {"sources_officielles"},
    "langage": {"sources_officielles"},
    "intentions": {"genres", "langage", "orientation", "pertinence", "recherche", "routage", "sources_officielles"},
    "ciblee": {"annonces", "collecte", "dates", "employeurs", "fiches", "pertinence", "sources_officielles"},
    "collecte": {"dates", "employeurs", "fiches", "france", "genres", "http_client", "pannes", "pertinence", "routage", "sources_officielles", "texte"},
}


def _arbre(nom):
    return ast.parse((API / f"{nom}.py").read_text(encoding="utf-8"))


def _definis(nom):
    arbre = _arbre(nom)
    return {n.name for n in arbre.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))} | {
        x.id for n in arbre.body if isinstance(n, ast.Assign) for x in n.targets if isinstance(x, ast.Name)}


@pytest.mark.parametrize("nom", SORTIS)
def test_un_module_sorti_ne_connait_que_ce_quil_annonce(nom):
    a_nous = {p.stem for p in API.glob("*.py")}
    lus = {a.name.split(".")[0] for n in ast.walk(_arbre(nom)) if isinstance(n, ast.Import) for a in n.names}
    lus |= {(n.module or "").split(".")[0] for n in ast.walk(_arbre(nom)) if isinstance(n, ast.ImportFrom)}
    assert lus & a_nous == SORTIS[nom]


@pytest.mark.parametrize("nom", SORTIS)
def test_rien_nest_ecrit_deux_fois(nom):
    """Une copie restée dans `main.py` gagnerait sur l'import, et une correction faite ici ne servirait à rien."""
    assert _definis(nom) & _definis("main") <= {"logger"}


def test_la_collecte_se_charge_sans_le_bot():
    """Sonder une source ne doit demander ni canal, ni modèle d'IA, ni les 16 000 lignes de `main.py`. `db` se
    charge par `pannes`, qui retient les alertes déjà parties ; elle n'ouvre rien tant qu'on ne s'en sert pas."""
    code = ("import sys, collecte, catalogue; "
            "assert not {'main', 'channels', 'llm', 'fastapi'} & set(sys.modules); "
            "print(len(catalogue.SOURCE_FEEDS))")
    env = {k: v for k, v in os.environ.items() if k != "FORGE_NEX_API_KEY"}
    r = subprocess.run([sys.executable, "-c", code], cwd=API, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    assert int(r.stdout) > 100


def test_la_collecte_lit_et_ne_range_pas():
    """Aucune écriture en base ni lecture d'un profil : ce qui est rangé, et pour qui, se décide dans `main.py`."""
    noms = {n.id for n in ast.walk(_arbre("collecte")) if isinstance(n, ast.Name)}
    noms |= {n.attr for n in ast.walk(_arbre("collecte")) if isinstance(n, ast.Attribute)}
    assert not noms & {"opp_store", "session_manager", "add_source", "deliver_text", "profil", "session"}
