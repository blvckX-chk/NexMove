"""Un retour dit en français est entendu, même dans une tournure qu'on n'avait pas prévue.

Pourquoi ce fichier existe. La détection d'un retour tenait dans trois listes de tournures
exactes. Mesurée le 10/12/2026 sur 50 plaintes plausibles du registre d'ici (« ça gâte », « le
truc là ne passe pas », « ça ne sort rien »), elle en voyait **9**. Tout le reste partait au
conseiller, qui répondait aimablement, et le retour n'était jamais enregistré : ni dans
`/retours`, ni dans le rapport de la semaine.

`routage.retour_dit` raisonne par familles : une CIBLE du produit (le lien, le test, ton truc,
toi) croisée avec une PANNE (ne passe pas, bloqué, vide, erreur), plus les familles « réponse à
côté », « signalement » et « hors produit ».

CE QUE CES CHIFFRES VALENT. Le lot 1 a été écrit puis corrigé contre le détecteur : 100 %, et
ça ne mesure que ma mémoire. Le lot 2, écrit ensuite, a donné 87 %, puis a servi à corriger à
son tour. Le lot 3, écrit après, donne **59 %** — et sur ses plaintes seules, **40 %**. C'est
l'ordre de grandeur honnête pour une tournure jamais vue, et c'est pour ça que le conseiller
sert de second filet (champ `retour` de son JSON, sans appel supplémentaire), pour le journal
uniquement. Aucune ligne de terrain ici : le journal était vide, faute de l'avoir alimenté.

Lancer seul, avec le détail :
    python3 -m pytest tests/test_retours_familles.py -q -s
"""
import asyncio
import json
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main
import routage as rt

JEU = RACINE / "tests" / "jeu_retours.jsonl"

# Planchers par lot, mesurés le 10/12/2026. Ils ne montent, jamais l'inverse : baisser un
# plancher pour faire passer la CI, c'est se mentir (CLAUDE.md §2).
PLANCHERS = {1: 1.0, 2: 0.86, 3: 0.58, 4: 1.0, 5: 1.0}

# Lot 4 = TERRAIN : des messages réellement reçus, repris du rapport du bot. Comme le lot 1,
# il est surappris par construction — le détecteur a été corrigé dessus — donc il ne mesure
# rien : il empêche de reperdre ce qu'on a déjà vu casser en vrai. C'est le seul lot dont les
# lignes ne sont pas inventées, et c'est à ce titre qu'il vaut le plus cher.
# AUCUNE donnée personnelle n'y entre : le dépôt est public, et le rapport terrain contient
# des noms, des numéros et des adresses que les gens écrivent au bot.

# Le faux positif est l'erreur chère : répondre « merci de me le dire » à « je cherche une
# bourse qui ne demande pas de frais » perd la demande, et la personne doit la retaper.
# Rater une plainte laisse seulement le conseiller répondre. Zéro toléré, tous lots confondus.
FAUX_POSITIFS_MAX = 0


def _lignes():
    for ligne in JEU.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne:
            d = json.loads(ligne)
            if "msg" in d:
                yield d


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ── Le jeu ───────────────────────────────────────────────────────────────────────────────────

def test_le_jeu_est_lisible():
    lignes = list(_lignes())
    assert len(lignes) >= 100
    for d in lignes:
        assert d["attendu"] in ("négatif", "positif", ""), d
        assert d["lot"] in PLANCHERS, d
        assert d["source"] in ("terrain", "écrit"), d


def test_score_par_lot(capsys):
    lignes = list(_lignes())
    rates = {lot: [] for lot in PLANCHERS}
    totaux = {lot: 0 for lot in PLANCHERS}
    faux_positifs = []
    for d in lignes:
        got = rt.retour_dit(d["msg"])
        totaux[d["lot"]] += 1
        if got != d["attendu"]:
            rates[d["lot"]].append((d, got or "rien"))
            if d["attendu"] == "" and got:
                faux_positifs.append((d["msg"], got))
    with capsys.disabled():
        print("\n┌─ Retours dits en français")
        for lot in sorted(PLANCHERS):
            n, r = totaux[lot], len(rates[lot])
            print(f"│  lot {lot} : {n - r}/{n} = {(n - r) / n:.0%} (plancher {PLANCHERS[lot]:.0%})"
                  + ("  ← surappris, ne mesure rien" if lot == 1 else ""))
        for lot in sorted(PLANCHERS):
            for d, got in rates[lot]:
                print(f"│  ✗ [lot {lot}] « {d['msg'][:44]} » → {got}, attendu {d['attendu'] or 'rien'}")
        print(f"└─ {len(faux_positifs)} faux positif(s) · le lot 3 est le seul chiffre honnête\n")
    assert len(faux_positifs) <= FAUX_POSITIFS_MAX, (
        "une vraie demande prise pour un retour : " + " · ".join(f"« {m} » → {g}" for m, g in faux_positifs))
    for lot in sorted(PLANCHERS):
        n, r = totaux[lot], len(rates[lot])
        assert (n - r) / n >= PLANCHERS[lot], (
            f"lot {lot} à {(n - r) / n:.0%}, sous le plancher de {PLANCHERS[lot]:.0%}. "
            "Corrige les familles, ne baisse pas le plancher.")


# ── Les familles, cas par cas ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("msg", [
    "ça gâte", "le truc là ne passe pas", "y a un problème", "ça tourne en rond",
    "le bouton ne répond pas", "page introuvable", "toujours rien",
])
def test_une_panne_dite_autrement_est_entendue(msg):
    assert rt.retour_dit(msg) == "négatif", msg


@pytest.mark.parametrize("msg", [
    "les offres sont hors sujet", "cette bourse n'existe pas", "tu te trompes de pays",
    "tu me redemandes ce que j'ai déjà dit", "il manque la moitié de la réponse",
])
def test_une_reponse_a_cote_est_un_retour(msg):
    """L'anomalie la plus fréquente d'un conseiller IA n'est pas une panne : c'est une
    réponse à côté, ou une information fausse."""
    assert rt.retour_dit(msg) == "négatif", msg


@pytest.mark.parametrize("msg", [
    "la recherche d'emploi ne donne rien ici au pays",
    "le marché du travail est bloqué pour les jeunes",
    "mon visa a été rejeté deux fois",
    "mon école est fermée depuis la grève",
    "mes parents ne comprennent pas mon choix",
])
def test_une_difficulte_de_la_vie_nest_pas_un_bug(msg):
    """Ces phrases demandent un conseil. Les enregistrer comme bugs noierait le journal,
    et répondre « merci de me le dire » serait la pire réponse possible."""
    assert rt.retour_dit(msg) == "", msg


@pytest.mark.parametrize("msg", [
    "je cherche une bourse qui ne demande pas de frais",
    "quelles écoles marchent bien pour l'informatique",
    "comment ça marche ton abonnement",
    "est-ce que ça marche pour les Béninois",
    "il manque quels documents pour le dossier",
])
def test_une_demande_qui_emploie_les_memes_mots_passe(msg):
    assert rt.retour_dit(msg) == "", msg


def test_une_commande_nest_jamais_un_retour():
    assert rt.retour_dit("/bug ça marche pas") == ""


def test_un_texte_trop_long_est_laisse_au_conseiller():
    """Un récit de 300 caractères n'est pas un signalement : c'est une situation à traiter."""
    assert rt.retour_dit("je cherche " + "x" * 320) == ""


# ── Les états où le bot attend une validation gardent la main ────────────────────────────────

@pytest.mark.parametrize("etape", list(rt.ETAPES_LECTURE_CV))
def test_une_correction_de_la_lecture_du_cv_nest_pas_un_retour(etape):
    """Le bot vient de montrer la lecture du CV et demande si c'est juste. « c'est faux »
    répond à SA question : l'intercepter comme plainte casserait la correction. Les autres
    étapes gardent le comportement d'avant : pendant la confirmation de profil, « ça marche
    pas » reste un retour (répéter le récapitulatif était l'incident de la v4.26)."""
    e = rt.Etat.depuis_session({"etape": etape}, "c'est faux", admin=False)
    ai = rt.aiguiller(e, lambda n: "négatif" if n == "retour_spontane" else "")
    assert ai is None or ai.nom != "retour_spontane"


# ── Le conseiller sert de second filet, pour le journal seulement ────────────────────────────

def test_le_conseiller_peut_signaler_un_retour_que_les_familles_ont_rate(monkeypatch):
    """Sans appel supplémentaire : le champ voyage dans le JSON que le conseiller rend déjà.
    La réponse visible reste la sienne, donc un faux positif du modèle coûte une ligne de
    journal, jamais une demande perdue."""
    enregistres = []
    monkeypatch.setattr(main.opp_store, "add_contact",
                        lambda uid, un, txt, fwd: enregistres.append(txt))

    async def _conseiller(system, user, **k):
        assert "RETOUR SUR LE PRODUIT" in system, "la consigne doit être dans l'invite"
        return {"action": "", "argument": "",
                "message": "Je vois, dis-moi ce que tu attendais.", "retour": "négatif"}
    monkeypatch.setattr(main, "call_groq", _conseiller)
    s = {"user_id": "f1", "channel": "telegram", "chat_id": "f1", "etape": "ACTIF",
         "onboarding_complete": True, "profil": {}, "historique": []}
    msg, _ = _run(main.process_text_message(s, "quand je clique ça me ramène au début"))
    assert "dis-moi ce que tu attendais" in msg, "la réponse visible reste celle du conseiller"
    assert any("[RETOUR-NÉGATIF" in e and "vu par le conseiller" in e for e in enregistres), enregistres


def test_un_acquittement_signale_par_le_conseiller_est_ignore(monkeypatch):
    """« merci » ne doit pas remplir le journal des retours, même si le modèle le propose."""
    enregistres = []
    monkeypatch.setattr(main.opp_store, "add_contact",
                        lambda uid, un, txt, fwd: enregistres.append(txt))

    async def _conseiller(system, user, **k):
        return {"action": "", "argument": "", "message": "Avec plaisir.", "retour": "positif"}
    monkeypatch.setattr(main, "call_groq", _conseiller)
    s = {"user_id": "f2", "channel": "telegram", "chat_id": "f2", "etape": "ACTIF",
         "onboarding_complete": True, "profil": {}, "historique": []}
    _run(main.process_text_message(s, "merci beaucoup"))
    assert not [e for e in enregistres if "RETOUR-" in e], enregistres


# ── Famille « ce que le bot a produit est incomplet » (v4.63) ────────────────────────────────
# Ajoutée après le rapport terrain du 20/12/2026. Quelqu'un a reçu son CV rédigé par le bot et
# a répondu « t'as pas mis mon nom au complet ». Le rapport de la semaine a affiché, en toutes
# lettres : « 🔴 Ce qui n'a pas marché (dit spontanément) (0) · Aucun. »
#
# La famille connaissait « tu as oublié » et « il manque », pas « pas mis », « pas complet »,
# « tronqué », « à moitié ». Elle connaissait le reproche, pas la façon la plus courante de le
# dire quand c'est un DOCUMENT qu'on vient de recevoir.
#
# Ces lignes sont écrites contre le détecteur : elles ne mesurent pas, elles empêchent de
# reperdre la famille. La seule ligne qui mesure est dans le jeu, lot 4, et elle vient du terrain.

@pytest.mark.parametrize("msg", [
    "T'as pas mis mon nom au complet",
    "tu n'as pas mis mon prénom",
    "t'as pas écrit mon numéro",
    "tu n'as pas repris mes diplômes",
    "mon nom est incomplet",
    "le texte est tronqué",
    "tu as coupé la lettre",
    "il manque mon adresse",
    "le CV est à moitié vide",
    "la liste n'est pas complète",
])
def test_une_production_incomplete_est_un_retour_negatif(msg):
    assert rt.retour_dit(msg) == "négatif", f"« {msg} » resterait invisible dans le rapport"


@pytest.mark.parametrize("msg", [
    "je n ai pas mis mon CV",                  # le sujet, c'est la personne, pas le bot
    "mon dossier n est pas complet",           # sa vie, pas le produit
    "donne moi la liste complete",             # une demande
    "je cherche un travail à temps complet",   # « complet » dans un autre sens
    "comment avoir un CV complet ?",           # une question
    "est ce que le dossier doit etre complet ?",
    "je veux une formation complete",
])
def test_la_famille_ne_mord_pas_sur_une_demande(msg):
    """Le faux positif est l'erreur chère : il perd la demande et la personne doit la retaper."""
    assert rt.retour_dit(msg) != "négatif", f"« {msg} » serait pris pour une plainte"
