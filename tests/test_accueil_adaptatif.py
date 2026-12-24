"""L'accueil est différent pour chacun (v4.72, demande du Propriétaire du 24/12/2026).

Ces tests rejouent des arrivées réelles de bout en bout, sans IA ni réseau, et vérifient trois
promesses : ce qui est dit est retenu, la question suivante dépend de la personne, et on ne
redemande jamais ce qu'on sait. Aucun nom de personne réelle.
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
os.environ.setdefault("NEXMOVE_DB_PATH", os.path.join(tempfile.mkdtemp(), "accueil.sqlite"))
import accueil
import main
import orientation as ori
import pertinence
import routage as rt


@pytest.fixture(autouse=True)
def _sans_ia_ni_recherche(monkeypatch):
    """La recherche rend sa cible, le modèle est compté : on voit ce qui a été demandé et payé."""
    appels = {"ia": 0, "recherches": []}

    async def _ia(system, user, **k):
        appels["ia"] += 1
        return {} if k.get("json_mode") else "[réponse du conseiller]"

    async def _osint(profil, cible="", *a, **k):
        appels["recherches"].append(cible)
        return {"message": f"[résultats : {cible}]", "opportunites": []}

    monkeypatch.setattr(main, "call_groq", _ia)
    monkeypatch.setattr(main, "run_osint", _osint)
    monkeypatch.setattr(main, "_veille_gate", lambda s: (True, ""))
    return appels


def _neuf(uid="1", canal="telegram"):
    return {"user_id": uid, "chat_id": uid, "channel": canal, "etape": "WELCOME", "profil": {},
            "historique": [], "cv_parsed": False, "onboarding_complete": False}


def _parle(session, *messages):
    """Envoie les messages l'un après l'autre, rend les réponses."""
    out = []
    for m in messages:
        rep, session = asyncio.run(main.process_text_message(session, m))
        out.append(rep)
    return out, session


# ── 1. Le premier message dépend de ce qu'on sait déjà ───────────────────────────────────────
def test_laccueil_change_selon_le_bouton_clique():
    textes = {src: _parle(_neuf(), f"/start {src}")[0][0] for src in (
        "src_dec_fb_0312", "src_recr_webrecruteurs", "src_tous_webtesteurs",
        "src_tous_webretour", "src_tous_weborientation")}
    assert len(set(textes.values())) == 5
    assert all(t.startswith("👋 *Bienvenue sur NexMove.*") for t in textes.values())
    assert "/publier" in textes["src_recr_webrecruteurs"]
    assert "/testorientation" in textes["src_tous_weborientation"]


def test_les_codes_reconnus_existent_sur_la_vitrine():
    """Un code renommé sur le site rendrait l'accueil général, sans que rien ne casse."""
    html = "".join(p.read_text(encoding="utf-8")
                   for p in (Path(__file__).resolve().parents[1] / "web").glob("*.html"))
    for lieu in accueil._VENU_POUR:
        assert f"_{lieu}" in html, lieu


def test_lindicatif_dit_ou_commencer_et_telegram_ne_suppose_rien():
    assert "Togo" in _parle(_neuf("22890000000", "whatsapp"), "bonjour")[0][0]
    texte = _parle(_neuf(), "/start")[0][0]
    assert "Ton numéro" not in texte and "Bénin" not in texte


def test_aucun_accueil_nexige_de_cv_ni_ne_montre_une_procedure():
    for lieu in ("", "src_dec_fb_1", *("src_tous_" + x for x in accueil._VENU_POUR)):
        for pays in ("", "Togo"):
            t = accueil.bienvenue(lieu, pays, parraine=True)
            assert "Campus France" not in t and "envoie ton CV pour" not in t.lower()
            assert "—" not in t


def test_le_nom_du_compte_nentre_pas_dans_la_conversation():
    """La page de confidentialité promet que le nom du compte n'est pas envoyé au modèle."""
    s = {**_neuf(), "username": "NomDeCompteTest"}
    _, s = _parle(s, "/start", "je suis comptable")
    assert "NomDeCompteTest" not in str(s["historique"])


# ── 2. Des personnes différentes suivent des chemins différents ──────────────────────────────
ARRIVEES = {
    "lyceen": "je suis en terminale D",
    "etudiante": "je suis étudiante en licence de droit",
    "artisane": "je suis couturière à Parakou",
    "sans_emploi": "je suis au chômage depuis 6 mois",
    "cadre": "j'ai 10 ans d'expérience en logistique et je travaille à Cotonou",
    "diplome": "j'ai fini mes études en gestion de projet",
    "projet": "je veux me lancer dans l'élevage",
    "depart": "je veux partir au Canada",
    "proche": "c'est pour ma soeur, elle cherche un emploi",
}


def test_neuf_situations_neuf_reponses():
    reponses = {k: _parle(_neuf(), "/start", m)[0][1] for k, m in ARRIVEES.items()}
    assert len(set(reponses.values())) == len(ARRIVEES), reponses
    for k, rep in reponses.items():
        if k != "lyceen":                      # l'élève part chez le conseiller d'orientation
            assert rep.count("?") == 1, (k, rep)
        assert "CV (PDF" not in rep, (k, rep)  # on ne réclame de document à personne ici


def test_un_eleve_va_en_orientation_pas_en_recherche_doffres(_sans_ia_ni_recherche):
    _, s = _parle(_neuf(), "/start", "je suis en terminale D", "j'aime la biologie et aider les gens")
    assert main._orient_memo(s)["serie"] == "D"
    assert main._orient_active(s) and not _sans_ia_ni_recherche["recherches"]


def test_parcours_complet_sans_cv_et_sans_ia(_sans_ia_ni_recherche):
    reps, s = _parle(_neuf("22890000000", "whatsapp"), "bonjour",
                     "je suis étudiante en licence de droit", "un stage", "oui")
    assert _sans_ia_ni_recherche == {"ia": 0, "recherches": ["stage droit Togo"]}
    assert "stage · droit · Togo" in reps[2] and "préviens" not in reps[1]
    assert s["onboarding_complete"] and s["etape"] == "ACTIF" and not s["cv_parsed"]
    prefs = s["profil"]["preferences"]
    assert (prefs["objectif"], prefs["mots_cles"], prefs["niveau"]) == ("stage", "droit", "étudiant")


def test_du_travail_sans_metier_on_demande_avant_de_chercher(_sans_ia_ni_recherche):
    reps, _ = _parle(_neuf(), "/start", "je cherche du travail")
    assert "domaine" in reps[1] and not _sans_ia_ni_recherche["recherches"]
    # « peu importe » : on demande une fois ce que la personne sait déjà faire (v4.74), puis on cherche.
    reps, _ = _parle(_neuf(), "/start", "je cherche du travail", "peu importe", "peu importe", "peu importe")
    assert "déjà fait" in reps[2]
    assert len(_sans_ia_ni_recherche["recherches"]) == 1, "sans avis, on cherche quand même"


def test_travailler_ailleurs_demande_ou_au_lieu_de_chercher_ici(_sans_ia_ni_recherche):
    reps, _ = _parle(_neuf(), "/start", ARRIVEES["cadre"], "travailler dans un autre pays")
    assert "pays en tête" in reps[2] and not _sans_ia_ni_recherche["recherches"]
    _parle(_neuf(), "/start", ARRIVEES["cadre"], "travailler dans un autre pays", "Canada")
    assert _sans_ia_ni_recherche["recherches"] == ["emploi logistique Canada"]


def test_on_ne_reclame_pas_de_cv_a_un_artisan():
    reps, _ = _parle(_neuf("22997000000", "whatsapp"), "bonjour", "je suis couturière", "un emploi", "non")
    assert not any("envoie ton CV" in r for r in reps[1:])


# ── 3. On ne redemande jamais, et on n'interroge pas sans fin ────────────────────────────────
@pytest.mark.parametrize("premier", ARRIVEES.values())
@pytest.mark.parametrize("suite", ["je sais pas", "peu importe", "Bénin", "comptabilité", "un emploi", "étudier"])
def test_jamais_deux_fois_la_meme_question_et_trois_au_plus(premier, suite):
    _, s = _parle(_neuf(), "/start", premier, suite, suite, suite, suite)
    poses = [x for x in s["accueil"]["poses"] if x != "situation"]
    assert len(poses) == len(set(poses)) <= 3, poses       # 3 en dur : la promesse, pas le réglage


def test_apres_trois_questions_on_nen_pose_plus():
    assert accueil.prochaine_question({"objectif": "emploi"}, ["objectif", "gouts"])[0] == "domaine"
    assert accueil.prochaine_question({"objectif": "emploi"}, ["objectif", "gouts", "vise"]) == ("", "")


def test_ce_qui_est_dit_nest_pas_redemande():
    f = accueil.lire("je suis comptable au Togo et je cherche un emploi à distance")
    assert accueil.prochaine_question(f) == ("", "")
    f = accueil.lire("je cherche un stage en comptabilité")
    assert accueil.prochaine_question(f)[0] == "pays"
    assert accueil.prochaine_question(f, pays_connu=True) == ("", "")


def test_la_proposition_dalertes_nenferme_personne(_sans_ia_ni_recherche):
    """Ni oui ni non : la conversation suit son cours, sans « réponds oui pour lancer »."""
    reps, s = _parle(_neuf("22997000000", "whatsapp"), "bonjour", "je cherche un stage en droit",
                     "ça coûte combien ?", "je cherche un stage en banque")
    assert "🔔" in reps[1] and "gratuit" in reps[2].lower()
    assert "banque" in _sans_ia_ni_recherche["recherches"][-1]
    assert sum("🔔" in r for r in reps) == 1, "proposé une fois, pas à chaque message"
    assert not s["onboarding_complete"]


def test_non_aux_alertes_est_respecte():
    reps, s = _parle(_neuf("22997000000", "whatsapp"), "bonjour", "je cherche un stage en droit",
                     "non merci", "je cherche un emploi en droit")
    assert "je ne t'écrirai pas" in reps[2] and not s["onboarding_complete"]
    assert "🔔" not in reps[3]


def test_oui_reactive_les_alertes_coupees_avant():
    s = {**_neuf("22997000000", "whatsapp"), "relances_off": True, "notif": {"enabled": False}}
    _, s = _parle(s, "bonjour", "je cherche un stage en droit", "oui")
    assert s["notif"]["enabled"] and not s["relances_off"]


# ── 4. Quelqu'un qui demande pour un proche ──────────────────────────────────────────────────
def test_ce_quon_dit_dun_proche_ne_va_pas_dans_mon_profil():
    reps, s = _parle(_neuf("22997000000", "whatsapp"), "bonjour",
                     "c'est pour ma soeur, elle cherche un emploi", "elle est comptable", "Togo")
    assert s["accueil"]["dits"]["domaine"] == "comptable"
    assert not (s.get("profil") or {}).get("preferences")
    assert not any("🔔" in r for r in reps), "on n'inscrit pas quelqu'un à la place d'un autre"
    assert "Dans quel pays est cette personne" in reps[2], "mon indicatif ne dit pas où vit ma sœur"


# ── 5. Le CV arrive après : ce qui a été dit compte encore ───────────────────────────────────
def test_lobjectif_dit_avant_le_cv_nest_pas_redemande():
    _, s = _parle(_neuf("22997000000", "whatsapp"), "bonjour", "je cherche un stage en droit")
    # Ce que process_cv écrit : l'analyse du document, sous ce que la personne a dit.
    s["profil"] = {"identite": {"nom": "Test"}, "competences": {"techniques": ["Excel"]},
                   "preferences": {**main._accueil_prefs(s["accueil"]["dits"])}}
    s["cv_parsed"] = True; s["etape"] = "CV_RECU"
    reps, s = _parle(s, "oui")
    assert "Quel est ton objectif" not in reps[0]
    assert s["profil"]["preferences"]["mots_cles"] == "droit"


def test_revenir_par_un_lien_rappelle_ou_on_en_etait(_sans_ia_ni_recherche):
    reps, _ = _parle(_neuf("22997000000", "whatsapp"), "bonjour", "je cherche un stage en droit",
                     "/start src_dec_fb_0312", "oui")
    assert "Content de te revoir" in reps[2] and "stage · droit" in reps[2]
    assert _sans_ia_ni_recherche["recherches"][-1].startswith("stage droit")


def test_start_seul_repart_vraiment_de_zero():
    _, s = _parle(_neuf(), "/start", "je suis couturière", "/start")
    assert s["accueil"]["dits"] == {} and s["profil"] == {}


# ── 6. La fin d'inscription et le CV parlent à la bonne personne ─────────────────────────────
def test_la_suite_depend_du_profil():
    emploi = accueil.suite({"objectif": "emploi", "domaine": "comptabilité"}, cv=True)
    france = accueil.suite({"objectif": "étudier", "pays": ["fr"]})
    assert "/postuler" in emploi and "/campusfrance" not in emploi
    assert "/campusfrance" in france and "/simulation" not in france
    assert "/creercv" in accueil.suite({"objectif": "emploi"}, cv=False)


def test_les_questions_du_cv_parlent_datelier_a_un_artisan():
    s = {**_neuf(), "accueil": {"dits": {"situation": "metier"}, "poses": [], "attend": ""}}
    assert "atelier" in main._cvbuild_question(s, 1)
    assert main._cvbuild_question(_neuf(), 1) == main.CVBUILD_STEPS[1][1]
    champs = {c for c, _ in main.CVBUILD_STEPS}
    assert all(set(q) <= champs for q in accueil.QUESTIONS_CV.values())


def test_rien_ne_renvoie_plus_un_nouveau_vers_start_qui_efface_tout():
    """Famille : neuf messages disaient « Fais d'abord /start » à quelqu'un qui venait de parler."""
    import inspect
    src = inspect.getsource(main)
    assert "d'abord /start" not in src and "profil avec /start" not in src


@pytest.mark.parametrize("cmd", ["/visa", "/recours", "/parcoursup", "/monmaster", "/procedure Belgique"])
def test_les_procedures_repondent_sans_cv(cmd, monkeypatch):
    async def _conseil(*a, **k):
        return "[procédure]"
    monkeypatch.setattr(main, "conseil_grounded", _conseil)
    assert _parle(_neuf(), cmd)[0][0] == "[procédure]"


def test_aucune_commande_nen_masque_une_plus_longue():
    """Famille : « /parcours » avalait « /parcoursup », « /compresser » « /compresserimage »,
    « /contact » « /contacts_log », « /candidature » « /candidatures ». On lit l'ORDRE réel des
    tests dans process_text_message : une commande plus longue, traitée plus bas, doit être
    exclue par la plus courte qui la précède."""
    import ast
    import inspect
    import textwrap
    arbre = ast.parse(textwrap.dedent(inspect.getsource(main.process_text_message))).body[0]

    def commandes(noeud, nie=False):
        """(commande, exclue ?) pour chaque low.startswith("/…") d'une condition."""
        if isinstance(noeud, ast.UnaryOp) and isinstance(noeud.op, ast.Not):
            nie = not nie
        if isinstance(noeud, ast.Call) and getattr(noeud.func, "attr", "") == "startswith":
            for c in ast.walk(noeud.args[0]):
                if isinstance(c, ast.Constant) and str(c.value).startswith("/") and len(c.value) > 2:
                    yield c.value, nie
        for f in ast.iter_child_nodes(noeud):
            yield from commandes(f, nie)

    vues, masquees = [], []
    for bloc in arbre.body:
        if isinstance(bloc, ast.Assign) and getattr(bloc.targets[0], "id", "") == "_FR_PROCS":
            # Ces commandes-là sont lues dans une table, pas dans un « if » : sans cette ligne, le
            # test laissait repasser « /parcoursup », le défaut même qui l'a fait écrire.
            rend, ici = True, [("/" + k.value, False) for k in bloc.value.keys]
            assert ("/parcoursup", False) in ici
        elif isinstance(bloc, ast.If):
            # Un bloc qui ne rend rien laisse passer la suite : il ne masque personne.
            rend = any(isinstance(n, ast.Return) for n in ast.walk(bloc))
            ici = list(commandes(bloc.test))
        else:
            continue
        for cmd, nie in ici:
            if not nie:
                masquees += [(cmd, court) for court, exclues in vues
                             if cmd != court and cmd.startswith(court) and not cmd.startswith(tuple(exclues) or ("\0",))]
        if rend:
            exclues = [c for c, nie in ici if nie]
            vues += [(c, exclues) for c, nie in ici if not nie]
    assert not masquees, masquees


def test_les_commandes_demasquees_repondent():
    assert "image" in _parle(_neuf(), "/compresserimage")[0][0].lower()
    assert "candidatures" in _parle(_neuf(), "/candidatures")[0][0]
    assert "tatut" in _parle(_neuf(), "/candidature entretien")[0][0]


# ── 7. Lire juste ───────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("phrase,attendu", [
    ("je ne veux pas étudier, je veux un travail", {"objectif": "emploi"}),
    ("j'ai fait un stage en banque", {"domaine": "banque"}),
    ("je vis à Lomé et je veux travailler au Canada", {"vit": "tg", "pays": ["ca"], "objectif": "emploi"}),
    ("je suis infirmière à Parakou", {"vit": "bj", "domaine": "infirmière", "situation": "pro"}),
    ("j'ai un bac D", {"serie": "D", "situation": "bachelier"}),
    ("mes données sont protégées ?", {}),
    ("j'ai besoin d'aide", {}),
])
def test_lire(phrase, attendu):
    assert accueil.lire(phrase) == attendu


@pytest.mark.parametrize("rep,attend,cle,valeur", [
    ("la gestion de paie", "domaine", "domaine", "gestion de paie"),
    ("licence en droit", "domaine", "domaine", "droit"),
    ("un emploi", "objectif", "objectif", "emploi"),
    ("au pays", "objectif", "objectif", "étudier"),
    ("peu importe", "domaine", "sans_avis", "domaine"),
    ("ici", "pays", "sans_avis", "pays"),
])
def test_une_reponse_courte_se_lit_selon_la_question(rep, attend, cle, valeur):
    assert accueil.lire(rep, attend)[cle] == valeur


def _jeu():
    import json
    chemin = Path(__file__).with_name("jeu_accueil.jsonl")
    return [json.loads(x) for x in chemin.read_text(encoding="utf-8").splitlines() if x.strip()]


@pytest.mark.parametrize("ligne", _jeu(), ids=lambda x: x["t"][:50])
def test_jeu_de_phrases(ligne):
    """Phrases écrites comme on écrit au téléphone. `null` : rien ne doit être lu, car un métier
    inventé fausse la recherche plus sûrement qu'un métier manqué, que le bot redemande.

    Ces phrases ont servi à corriger : elles empêchent de reculer, elles ne mesurent plus rien.
    Seules des lignes `"source": "terrain"` mesureront. Sans donnée personnelle, dépôt public."""
    lu = accueil.lire(ligne["t"])
    if main._pour_un_tiers(ligne["t"]):
        lu["tiers"] = True
    for cle, attendu in ligne["lu"].items():
        if cle == "domaine" and attendu:
            assert accueil.plie(attendu) in accueil.plie(lu.get("domaine", "")), lu
        else:
            assert (lu.get(cle) or None) == attendu, (cle, lu)


def test_le_metier_du_mari_ne_va_pas_dans_mon_profil():
    reps, s = _parle(_neuf("22997000000", "whatsapp"), "bonjour", "mon mari est maçon il cherche du travail")
    assert s["accueil"]["dits"]["tiers"] and not (s.get("profil") or {}).get("preferences")
    assert "Dans quel pays est cette personne" in reps[1], "« elle » ne convient pas à un mari"


def test_letoile_au_milieu_dun_metier_est_comprise():
    assert pertinence.sujet("je suis assistante sociale") == "assistante sociale"
    assert pertinence.Terme("secrétaire").voisin.search("assistante de direction")


def test_salut_et_merci():
    assert all(map(accueil.est_un_salut, ("bonjour", "Bonsoir NexMove 👋", "cc", "Salut !")))
    assert not any(map(accueil.est_un_salut, ("bonjour je cherche un stage", "salaire", "coucher")))
    assert accueil.est_un_merci("Merci beaucoup 🙏") and not accueil.est_un_merci("non merci")


def test_j_ai_nest_pas_lintelligence_artificielle():
    """« j'ai » contient « ai » : toute phrase à la première personne ramenait des offres d'IA."""
    t = pertinence.Terme("j'ai 10 ans d'expérience en logistique")
    assert not (t.voisin and t.voisin.search("machine learning engineer"))
    assert pertinence.Terme("l'IA").voisin.search("machine learning engineer")


def test_dire_ce_quon_aime_nest_pas_un_compliment():
    for t in ("j'aime la biologie et aider les gens", "j'adore cuisiner", "j'aime bien les maths"):
        assert rt.retour_dit(t) == "", t
    for t in ("j'aime bien ce bot", "j'adore !", "j'aime beaucoup", "j'aime ça"):
        assert rt.retour_dit(t) == "positif", t


def test_une_bourse_au_canada_est_une_recherche():
    route = main._free_text_to_command
    assert route("des bourses au canada", "des bourses au canada").startswith("/mobilite")
    assert route("comment aller au canada", "comment aller au canada") == "/canada"


def test_le_niveau_na_pas_despace_perdue():
    assert ori.detect_situation("je suis en licence de droit")["niveau"] == "étudiant (LICENCE)"
