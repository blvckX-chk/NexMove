"""Une commande, un nom, une fonction (v4.77).

Avant, 95 blocs « si le message commence par … » se suivaient dans une fonction de 3 000 lignes.
Ces tests gardent la table, les fonctions et ce que le bot promet d'accord entre eux.
"""
import ast
import asyncio
import inspect
import json
import os
import pathlib
import re
import sys
import textwrap

import pytest

API = pathlib.Path(__file__).resolve().parent.parent / "api"
sys.path.insert(0, str(API))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import commandes
import main


def test_chaque_commande_a_sa_fonction_et_chaque_fonction_sa_commande():
    assert set(commandes.COMMANDES) == set(main._COMMANDES)
    branchees = {getattr(f, "func", f).__name__ for f in main._COMMANDES.values()}
    # Appelée par _cmd_candidature, qui choisit entre elle et _cmd_postuler.
    branchees.add("_cmd_statut_candidature")
    ecrites = {n for n in vars(main) if n.startswith("_cmd_")}
    assert ecrites == branchees, "une fonction que rien n'appelle, ou l'inverse"


def test_un_mot_nappartient_qua_une_commande():
    mots = [m for v in commandes.COMMANDES.values() for m in v]
    assert len(mots) == len(set(mots)), sorted(m for m in set(mots) if mots.count(m) > 1)
    assert all(m.startswith("/") and m == m.lower() for m in mots)


@pytest.mark.parametrize("ecrit,attendu", [
    ("/parcours", "parcours"), ("/parcours-sup", "parcoursup"), ("/parcoursup 2027", "parcoursup"),
    ("/école droit", "ecoles"), ("/ecoles droit", "ecoles"),
    ("/compresserimage", "compresser_image"), ("/compresser 500", "compresser"),
    ("/cv", "cv"), ("/cv1page", "cv_une_page"), ("/cvanonyme", "anonymiser"),
    ("/annonce salut", "diffuser"), ("/annonces", "annonces"), ("/annonce_voir 3", "voir_annonce"),
    ("/offre", "ajouter_offre"), ("/offres", "tarifs"), ("/offres_recruteurs", "annonces"),
    ("/code abc", "premium"), ("/codes", "codes"), ("/statut", "abonnement"), ("/status", "status"),
    ("/stat", "stats"), ("/id", "identifiant"), ("/idée", None), ("/retour", "retours"), ("/retourner", None),
    ("stop", "stop"), ("arrêter", "stop"), ("arrêter mes études", None), ("bonjour", None), ("/nimportequoi", None),
])
def test_le_mot_le_plus_long_gagne(ecrit, attendu):
    assert commandes.trouver(ecrit) == attendu


def test_aucun_mot_en_service_ne_se_perd():
    """Les gens retiennent une commande, un post ou un tutoriel la cite. En écrivant la table,
    « /orientepro » s'est perdu sans qu'aucun test ne le dise. Ajouter un mot est libre ; en retirer
    un se fait ici aussi, donc exprès."""
    jeu = json.loads((API.parent / "tests" / "jeu_commandes.json").read_text(encoding="utf-8"))
    perdus = {m: commandes.trouver(m) for nom, mots in jeu.items() for m in mots if commandes.trouver(m) != nom}
    assert sum(map(len, jeu.values())) > 200 and not perdus, perdus


def test_les_commandes_ne_reviennent_pas_dans_la_grande_fonction():
    """Un nouveau « if low.startswith("/x"): … return » dans process_text_message échapperait à la
    table : il masquerait ou serait masqué selon sa place, le défaut que la v4.77 a retiré."""
    f = ast.parse(textwrap.dedent(inspect.getsource(main.process_text_message))).body[0]
    fautifs = [ast.unparse(n.test)[:80] for n in ast.walk(f) if isinstance(n, ast.If)
               and re.search(r"startswith\(\(?'/\w", ast.unparse(n.test))
               and any(isinstance(x, ast.Return) for x in ast.walk(n))]
    assert not fautifs, fautifs


def test_le_bot_ne_propose_que_des_commandes_qui_existent():
    """« Tape /truc » doit marcher. Lu dans tous les textes de api/, hors commentaires."""
    inconnues, lues = [], 0
    for f in sorted(API.glob("*.py")):
        arbre = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(arbre)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and n.body and isinstance(n.body[0], ast.Expr)}
        for n in ast.walk(arbre):
            if not (isinstance(n, ast.Constant) and isinstance(n.value, str)) or id(n) in docs or n.value.startswith("/"):
                continue
            for c in re.findall(r"(?:^|[\s`*(«·])(/[a-zà-ÿ][\w-]{1,24})(?![\w/\\-]|\.\w)", n.value):
                lues += 1
                if commandes.trouver(c.lower()) is None:
                    inconnues.append((f.name, n.lineno, c))
    assert lues > 300, "le motif ne trouve plus les commandes : ce test ne vérifierait plus rien"
    assert not inconnues, inconnues


def test_la_table_ia_reste_reservee():
    """Sans les droits, /ia décline : la personne reçoit « cette commande n'existe pas »."""
    s = {"user_id": "u1", "chat_id": "u1", "channel": "telegram", "profil": {}}
    assert asyncio.run(main._cmd_ia(s, "/ia", "/ia", "2026-12-24")) is None
