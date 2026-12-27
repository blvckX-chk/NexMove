"""Comprendre le SMS, les fautes et l'anglais, sans abîmer le français juste (v4.93)."""
import collections
import json
import os
import pathlib
import sys
import time

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import accueil
import intentions
import langage
import main
import routage as rt
import sources_officielles as so

JEU = [o for o in map(json.loads, (RACINE / "tests/jeu_langage.jsonl").read_text(encoding="utf-8").splitlines()) if "_" not in o]
# Phrases réussies au moins, sur 50 en SMS, 50 avec des fautes, 50 en anglais. Un plancher ne se baisse jamais.
PLANCHERS = {"sms": 49, "faute": 49, "en": 50, "juste": 20}


def _route(t):
    return intentions._free_text_to_command(t.lower(), t)


def _rate(o):
    t, f = o["msg"], accueil.lire(o["msg"])
    if o["cmd"] is not None and _route(t).split(" ")[0] not in o["cmd"].split("|"):
        return f"commande {_route(t)!r}"
    if o.get("objectif", f.get("objectif")) != f.get("objectif"):
        return f"objectif {f.get('objectif')!r}"
    if "pays" in o and o["pays"] not in [*(f.get("pays") or []), f.get("vit")]:
        return f"pays {f.get('pays')!r}"
    if "domaine" in o and not any(x in so.plie(f.get("domaine") or "") for x in o["domaine"].split("|")):
        return f"domaine {f.get('domaine')!r}"
    return ""


@pytest.mark.parametrize("genre", PLANCHERS)
def test_le_jeu_de_langage_tient_son_plancher(genre):
    lot = [o for o in JEU if o["genre"] == genre]
    rates = {o["msg"]: r for o in lot if (r := _rate(o))}
    assert len(lot) - len(rates) >= PLANCHERS[genre], rates


def test_un_vrai_mot_ne_se_corrige_pas():
    for m in ("course", "stade", "porte", "pause", "libre", "commence", "matin", "chaîne", "banc", "barque", "soudain", "contours", "menace", "coutume",
              "contrat", "mairie", "cours", "pose", "manager", "travel", "security", "diploma", "sage", "maison", "master"):
        assert langage.au_propre(m) == m


@pytest.mark.parametrize("t", (
    "Je cherche un stage en droit à Cotonou", "J'ai une licence en gestion et un bac D", "Ma demande de visa a été bloquée",
    "La recherche d'emploi ne donne rien ici", "S'agit-il d'une recherche d'emploi ou d'études ?", "Les résultats ne correspondent pas à ma demande",
    "Il me faut 1 200 euros", "Bac +2", "Sa mère habite à Lomé", "Ma sœur est infirmière au CNHU", "Monsieur Bource m'a écrit",
    "/profil jveux", "https://exemple.org/stag/bource"))
def test_le_francais_juste_ressort_intact(t):
    assert langage.au_propre(t).lower() == t.lower()


def test_presque_rien_ne_bouge_dans_les_autres_jeux():
    """314 phrases écrites pour d'autres jeux, presque toutes en français courant : seul l'oral y change."""
    phrases = set()
    for f in (RACINE / "tests").glob("jeu_*.jsonl"):
        if f.name != "jeu_langage.jsonl":
            phrases |= {o["msg"] for o in map(json.loads, filter(None, f.read_text(encoding="utf-8").split("\n"))) if isinstance(o.get("msg"), str)}
    assert len(phrases) >= 200
    changees = {t: p for t in phrases if (p := langage.au_propre(t)).lower() != " ".join(t.replace("’", "'").split()).lower()}
    assert len(changees) <= 6, changees


@pytest.mark.parametrize("t,voulu", (
    ("jveux 1 taf de comptabe o canada", "je veux un travail de comptable au canada"),
    ("je cherche une bource", "je cherche une bourse"), ("des bources", "des bourses"), ("des amplois", "des emplois"),
    ("je veux travaillé en cote divoir", "je veux travailler en Côte d'Ivoire"),
    ("i need a job in togo", "je cherche emploi en togo"), ("c koi", "c'est quoi")))
def test_au_propre(t, voulu):
    assert langage.au_propre(t) == voulu


def test_le_message_part_comme_la_personne_la_ecrit():
    """La recherche, l'historique et l'IA reçoivent ses mots à elle : seul le sens a été remis au propre."""
    assert _route("jcherch 1 amploi de comptabe") == "/mobilite jcherch 1 amploi de comptabe"


@pytest.mark.parametrize("t", ("arrete de menvoyé des msg", "jveux arreté les msg", "stop sending me messages", "arrête"))
def test_stop_sentend_aussi_en_sms(t):
    assert rt.suite_recherche(t) == ("stop", 0) and rt.retour_dit(t) == ""


@pytest.mark.parametrize("t,voulu", (
    ("c nul ton truc", "négatif"), ("sa sert a rien", "négatif"), ("les ofres corespond pas", "négatif"), ("jcomprend rien a ton bot", "négatif"),
    ("this bot is useless", "négatif"), ("the offers don't match", "négatif"), ("vs etes top", "positif"), ("c tro bien", "positif"), ("great bot thank you", "positif"),
    ("le concours est nul", ""), ("vous êtes top en maths ?", ""), ("un emploi qui ne sert à rien pour moi", "")))
def test_un_avis_en_sms_ou_en_anglais_est_garde(t, voulu):
    assert rt.retour_dit(t) == voulu


def test_la_fatigue_de_chercher_en_sms():
    assert rt.decourage("sa fait 2 ans jcherche") and rt.decourage("jai tt essayé rien marche")
    assert not rt.decourage("j'ai tout essayé pour le visa")


def test_oui_et_non_en_sms():
    assert {t: rt.oui_ou_non(t) for t in ("wi", "ouiii", "dakor", "yes please", "no thanks", "nn", "please", "thanks")} == {
        "wi": "oui", "ouiii": "oui", "dakor": "oui", "yes please": "oui", "no thanks": "non", "nn": "non", "please": "", "thanks": ""}


@pytest.mark.parametrize("t,cmd", (
    ("comptable au Bénin", "/mobilite"), ("chauffeur Cotonou", "/mobilite"), ("professeur de maths à Parakou", "/mobilite"),
    ("comptable au Bénin ?", "/mobilite"), ("infirmière", ""), ("c'est quoi les bourses d'études en Chine ?", "/mobilite"),
    ("je suis comptable au Bénin", ""), ("la banque au Bénin", ""), ("étudiant au Bénin", ""), ("restaurant à Lomé", ""), ("santé Togo", ""),
    ("c'est quoi les offres d'emploi au Togo ?", "/mobilite"), ("c'est quoi la bourse Eiffel ?", "/programme"), ("tu connais Expertise France ?", "/programme")))
def test_un_metier_et_un_lieu_sont_une_recherche(t, cmd):
    assert _route(t).split(" ")[0] == cmd


def test_celui_qui_cherche_un_candidat_recrute():
    assert main._recruteur_indice("je cherche un candidat") == "regex" and main._recruteur_indice("nous cherchons deux bons candidats") == "regex"
    assert main._recruteur_indice("je cherche un emploi") == ""


def test_la_remise_au_propre_est_rapide():
    langage.au_propre.cache_clear()
    langage._corrige.cache_clear()
    debut = time.perf_counter()
    for i in range(20):
        langage.au_propre((f"jcherch {i} " + "comptabx infirmyer ouvriez travayl " * 20)[:590])
    assert time.perf_counter() - debut < 2


def test_les_lots_sont_complets():
    assert collections.Counter(o["genre"] for o in JEU) == {"sms": 50, "faute": 50, "en": 50, "juste": 20}
