"""Des conversations entières, du premier message au résultat (v4.74).

44 conversations inventées ont été rejouées le 24/12/2026 : un maçon, une sage-femme, un père qui
écrit pour son fils, un recruteur, quelqu'un qui écrit en anglais. Chaque test garde une FAMILLE
d'erreurs trouvée là, jamais la phrase seule. Aucun nom de personne réelle. Sans IA ni réseau : on
vérifie l'aiguillage, les questions et ce qui est cherché, pas la qualité des textes du modèle.
"""
import ast
import asyncio
import time
from pathlib import Path

import pytest
from test_accueil_adaptatif import _neuf, _parle, _sans_ia_ni_recherche  # noqa: F401  (fixture autouse)

import accueil
import main
import recherche
import routage as rt
import sources_officielles as so

API = Path(__file__).resolve().parents[1] / "api"


# ── 1. /canada échouait à chaque appel avec un texte ─────────────────────────────────────────
def _lues_sans_valeur(source: str) -> list:
    """Variables locales lues dans une branche alors que seule une AUTRE branche, terminée par un
    `return`, les définit. C'est ce qui cassait /canada : ni ruff ni la compilation ne le voient."""
    def noms(noeud):
        lus, ecrits = [], set()
        for x in ast.walk(noeud):
            if isinstance(x, ast.Name):
                if isinstance(x.ctx, ast.Load):
                    lus.append((x.id, x.lineno))
                else:
                    ecrits.add(x.id)
            elif isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                ecrits.add(x.name)
            elif isinstance(x, ast.ExceptHandler) and x.name:
                ecrits.add(x.name)
            elif isinstance(x, ast.arg):
                ecrits.add(x.arg)
            elif isinstance(x, (ast.Import, ast.ImportFrom)):
                ecrits |= {(a.asname or a.name).split(".")[0] for a in x.names}
        return lus, ecrits

    trouves = []
    for f in ast.walk(ast.parse(source)):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        locales = noms(ast.Module(body=f.body, type_ignores=[]))[1]
        ailleurs = {n for x in ast.walk(f) if isinstance(x, (ast.Global, ast.Nonlocal)) for n in x.names}
        vues = {a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)}
        for instr in f.body:
            lus, ecrits = noms(instr)
            trouves += [(f.name, n, ligne) for n, ligne in lus if n in locales and n not in vues | ecrits | ailleurs]
            if not (isinstance(instr, ast.If) and isinstance(instr.body[-1], (ast.Return, ast.Raise)) and not instr.orelse):
                vues |= ecrits
    return trouves


def test_le_detecteur_voit_bien_le_defaut():
    assert _lues_sans_valeur("def f(a):\n if a:\n  p = 1\n  return p\n if not a:\n  return p\n")
    assert not _lues_sans_valeur("def f(a):\n p = 0\n if a:\n  return p\n return p\n")


@pytest.mark.parametrize("module", sorted(p.name for p in API.glob("*.py")))
def test_aucune_variable_lue_avant_detre_definie(module):
    assert _lues_sans_valeur((API / module).read_text(encoding="utf-8")) == []


def test_canada_repond(monkeypatch):
    async def _fiche(profil, titre, *a, **k):
        return f"{titre}\n[fiche]"

    async def _rondes(n):
        return []
    monkeypatch.setattr(main, "conseil_grounded", _fiche)
    monkeypatch.setattr(main, "fetch_ircc_rounds", _rondes)
    for inscrit in (False, True):
        s = _neuf()
        s["onboarding_complete"] = inscrit
        if inscrit:
            s["etape"] = "ACTIF"
        rep = asyncio.run(main.process_text_message(s, "/canada études agronomie"))[0]
        assert "[fiche]" in rep, rep[:80]


# ── 2. Un identifiant Messenger n'est pas un numéro de téléphone ─────────────────────────────
@pytest.mark.parametrize("uid", ["9103", "24012345678901234", "22961000000"])
def test_messenger_ne_dit_pas_ou_lon_vit(uid):
    assert main._residence({}, uid, "messenger") == ""
    assert "numéro indique" not in _parle(_neuf(uid, "messenger"), "bonjour")[0][0]


def test_whatsapp_le_dit_toujours():
    assert main._residence({}, "22961000000", "whatsapp") == "bj"


# ── 3. La suite d'une recherche ──────────────────────────────────────────────────────────────
SUITES = {
    "voir": ["montre", "ok montre les offres", "montre-moi les offres stp", "d'autres offres ?", "y a rien d'autre ?", "plus récent",
             "plus d'offres stp", "vas-y", "montre moi ce que tu as", "any other jobs?", "more"],
    "choix": ["la 1ere m'interesse", "c bon je prends le 2", "la première", "l'offre 1", "la deuxième me plaît", "numéro 3", "the second one", "the first"],
    "piece": ["fais moi une lettre pour ça", "une lettre pour la 2", "je veux postuler à cette offre"],
    "alertes": ["préviens-moi", "envoie moi les nouvelles offres chaque jour", "préviens moi quand il y a une offre"],
    "stop": ["arrête", "arrete de m'écrire", "ne m'écris plus", "je ne veux plus recevoir de messages", "stop les messages",
             "tu peux arrêter les messages", "je veux plus recevoir vos messages", "je ne veux plus rien recevoir",
             "je veux arrêter les messages", "désabonnez-moi", "désabonne moi stp", "je veux me désabonner", "plus de messages svp",
             "laissez-moi tranquille", "ne m'envoyez plus rien", "arrête avec tes messages", "je souhaite ne plus recevoir de messages",
             "comment arrêter les notifications ?", "retirez-moi de votre liste", "je voudrais que vous arrêtiez de m'écrire",
             "stop messaging me", "please don't text me", "unsubscribe me"],
    "reprends": ["reprends", "réactive les alertes"], "zero": ["recommence", "annule tout", "on repart de zéro"]}


@pytest.mark.parametrize("genre,phrase", [(g, p) for g, l in SUITES.items() for p in l])
def test_suite_dune_recherche(genre, phrase):
    assert (rt.suite_recherche(phrase) or ("",))[0] == genre


@pytest.mark.parametrize("phrase", [
    "je cherche un stage en marketing", "la première fois que je postule", "je suis en première", "en 3eme", "donne moi des conseils",
    "1 oui, 2 non", "2 ans", "la suite de mes études", "je veux reprendre mes études", "autre chose que la médecine", "3e année",
    "j'ai arrêté l'école", "j'ai arrêté en 3e", "je veux arrêter mes études", "je ne veux plus recevoir d'aide de mes parents",
    "je veux me désinscrire de l'université", "comment me désinscrire de la fac", "je veux arrêter les cours",
    "laisse moi réfléchir", "laisse-moi t'expliquer", "arrête de me proposer des bourses", "supprime mon numéro du CV",
    "je veux plus d'offres", "je veux plus de messages comme ça", "je ne veux plus de ce travail",
    "on m'a dit d'arrêter", "mon patron ne m'envoie plus en mission", "oui", "non", "ok merci"])
def test_ce_qui_nest_pas_une_suite(phrase):
    assert rt.suite_recherche(phrase) is None


def test_arrete_arrete_vraiment():
    s = _neuf()
    _parle(s, "bonjour", "je suis infirmier", "au Gabon", "préviens moi quand il y a une offre")
    assert s["onboarding_complete"] and not s["relances_off"]
    reps, s = _parle(s, "arrête")
    assert s["relances_off"] is True and "plus de rappels" in reps[0]
    assert rt.retour_dit("arrête") == "", "ce n'est pas un avis sur le produit"


def test_les_alertes_ne_redemandent_pas_ce_qui_est_dit():
    reps, s = _parle(_neuf(), "je suis infirmier", "ici au Gabon", "préviens moi quand il y a une offre")
    assert "infirmier" in reps[2] and "Gabon" in reps[2] and s["profil"]["preferences"]["objectif"] == "travailler"


# ── 4. Lire ce que la personne veut, pas ce qu'elle refuse ou quitte ─────────────────────────
@pytest.mark.parametrize("phrase,domaine", [
    ("non je veux pas etre medecin", ""), ("non je ne veux pas être médecin", ""), ("je n'aime pas la comptabilité", ""), ("je ne veux pas être médecin, je veux être infirmière", "infirmière"),
    ("mes parents veulent que je fasse medecine", ""), ("mon oncle me demande de faire médecine", ""),
    ("mon père veut que je fasse droit mais moi j'aime l'informatique", "informatique"), ("mon fils veut faire informatique", "informatique"),
    ("il veut faire informatique", "informatique"), ("je suis comptable je veux passer à la data", "data"),
    ("je suis banquier et je veux passer à la data", "data"), ("je suis coiffeuse mais je veux changer de metier", ""),
    ("je veux me reconvertir dans la soudure", "soudure"), ("je veux devenir pilote", "pilote"), ("magasinier ou gardien", "magasinier, gardien"),
    ("je travaille dans une banque mais j'aimerais faire de la cuisine", "cuisine"), ("je n'ai jamais fait de comptabilité", ""), ("je suis enseignant mais je cherche dans l'humanitaire", "humanitaire"),
    ("je suis comptable mais je veux travailler au Canada", "comptable"), ("musique Afrique", "musique"), ("gestion des projets", "gestion des projets")])
def test_metier_vise(phrase, domaine):
    attend = "domaine" if len(phrase.split()) < 5 else ""
    # Avec le lexique de main.py, comme en production : il relisait la phrase entière, refus compris.
    assert so.plie(accueil.lire(phrase, attend, main._METIERS_ET_DOMAINES).get("domaine", "")) == so.plie(domaine)


@pytest.mark.parametrize("phrase,vise", [
    ("titulaire d'un master en agronomie, je cherche une bourse de doctorat", "doctorat"), ("je cherche une bourse de master en droit", "master"),
    ("j'ai une licence, je veux une bourse pour un master", "master"), ("j'ai un master en droit et je cherche une bourse", "")])
def test_diplome_vise_et_non_diplome_acquis(phrase, vise):
    assert accueil.lire(phrase).get("vise", "") == vise


@pytest.mark.parametrize("phrase", ["j'ai fini mon master en sociologie et je n'ai pas de travail", "j'ai perdu ma place de magasinier", "je n'ai plus d'emploi"])
def test_sans_travail_veut_du_travail(phrase, _sans_ia_ni_recherche):  # noqa: F811
    s = _neuf("22961000000", "whatsapp")
    _parle(s, "bonjour", phrase)
    assert s["accueil"]["dits"]["objectif"] == "emploi" and not s.get("orient_until")


def test_un_salut_a_un_fils_nest_pas_une_demande_pour_un_fils():
    assert accueil.est_un_salut("Bonjour mon fils") and not accueil.est_un_salut("Bonjour, mon fils cherche un stage")


# ── 5. Travailler avec ce qu'on a ────────────────────────────────────────────────────────────
def test_un_metier_dit_deux_fois_lance_la_recherche(_sans_ia_ni_recherche):  # noqa: F811
    _parle(_neuf("22961000000", "whatsapp"), "bonjour", "je suis infirmier", "ici au Gabon")
    assert _sans_ia_ni_recherche["recherches"] == ["emploi infirmier Gabon"]


def test_nimporte_quoi_demande_ce_quon_sait_faire(_sans_ia_ni_recherche):  # noqa: F811
    reps, _ = _parle(_neuf("22961000000", "whatsapp"), "bonjour", "je cherche un job vite", "n'importe quoi", "j'ai arrêté en 3eme")
    assert "déjà fait" in reps[2]
    assert _sans_ia_ni_recherche["recherches"] == [f"emploi {accueil.SANS_DIPLOME} Bénin"], "jamais des postes de développeur"


def test_un_fait_de_parcours_ne_relance_pas_la_meme_recherche(_sans_ia_ni_recherche):  # noqa: F811
    _parle(_neuf("22961000000", "whatsapp"), "bonjour", "je cherche un emploi", "livreur", "je suis à Cotonou")
    assert _sans_ia_ni_recherche["recherches"] == ["emploi livreur Bénin"], "Cotonou est au Bénin : rien de neuf à chercher"


def test_une_ville_apres_la_liste_precise_la_recherche(_sans_ia_ni_recherche):  # noqa: F811
    s = _neuf("22961000000", "whatsapp")
    main._orient_touch(s)                    # une conversation d'orientation est restée ouverte
    _parle(s, "bonjour", "je cherche un stage en comptabilité", "à Lomé")
    assert _sans_ia_ni_recherche["recherches"][-1] == "stage comptabilité Lomé Togo"


def test_deux_pays_pour_une_bourse_ne_sont_pas_une_fiche_canada(_sans_ia_ni_recherche):  # noqa: F811
    _parle(_neuf(), "je cherche une bourse de doctorat en agronomie", "Belgique ou Canada")
    assert _sans_ia_ni_recherche["recherches"][-1] == "bourse doctorat agronomie Belgique, Canada"


def test_apprendre_quelque_chose_demande_quoi():
    reps, _ = _parle(_neuf(), "bonjour", "je veux apprendre quelque chose")
    assert "apprendre quoi" in reps[1]


def test_partir_nimporte_ou_garde_la_question_du_but():
    reps, s = _parle(_neuf(), "je veux partir", "n'importe où", "travailler")
    assert "étudier" in reps[1] and s["accueil"]["dits"]["objectif"] == "emploi"


# ── 6. Le visa dépend du pays, le prix dépend du sujet ───────────────────────────────────────
def test_le_visa_demande_le_pays_une_seule_fois():
    reps, _ = _parle(_neuf(), "bonjour", "et le visa", "rendez-vous visa complet")
    assert "quel pays" in reps[1] and "quel pays" not in reps[2]


def test_un_pays_ecarte_nest_pas_vise():
    assert accueil.lire("pas le Canada finalement").get("sans_pays") == ["ca"]
    assert main._free_text_to_command("pas le canada finalement", "pas le Canada finalement") != "/canada"


def test_le_prix_dun_centre_nest_pas_le_notre():
    reps, _ = _parle(_neuf("22961000000", "whatsapp"), "bonjour", "y a un centre de couture à Porto-Novo ?", "c'est combien")
    assert "gratuit jusqu" not in reps[2], "« tout est gratuit » laisserait croire la formation gratuite"
    for avant in ("je suis en master de droit", "je cherche une bourse"):       # rien là-dedans ne se paie
        assert not main._prix_du_sujet_en_cours({"historique": [{"role": "user", "content": avant}]}, "c'est payant ?"), avant
    reps, _ = _parle(_neuf("22961000000", "whatsapp"), "bonjour", "vous prenez combien")
    assert "gratuit" in reps[1].lower()


@pytest.mark.parametrize("phrase,commande", [
    ("j'ai fini mon master en sociologie", ""), ("mon master ouvre quand", "/monmaster"), ("elle peut continuer l'école en même temps ?", ""),
    ("des résidences d'artistes en Afrique", "/mobilite"), ("je cherche une résidence à Lille", "/logement"), ("recrutement@exemple.org", ""),
    ("fais le cv", "/creercv"), ("can you write my cv", "/creercv"), ("how much does it cost", "/offres")])
def test_mots_cles_sans_faux_amis(phrase, commande):
    assert main._free_text_to_command(phrase.lower(), phrase).split(" ")[0] == commande


def test_le_silence_des_entreprises_nest_pas_une_panne():
    for t in ("j'ai pas de réponse des entreprises", "les recruteurs ne me répondent pas", "aucun retour des employeurs",
              "j'ai arrêté l'école en 3e", "j'ai arrêté en 3eme", "ma sœur a arrêté ses études"):
        assert rt.retour_dit(t) == "", t
    for t in ("je n'ai aucune réponse du bot", "le bot s'est arrêté", "tu réponds pas"):
        assert rt.retour_dit(t) == "négatif", t


# ── 7. Les recruteurs ────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("phrase,oui", [
    ("nous recherchons un comptable pour notre ONG à Natitingou", True), ("je cherche un vendeur pour ma boutique", True),
    ("on cherche deux serveuses pour notre restaurant", True), ("je recrute un chauffeur", True),
    ("je cherche un stage pour ma formation", False), ("on cherche un travail", False), ("nous cherchons un appartement pour notre famille", False), ("nous cherchons une infirmière", True),
    ("je recherche une nounou pour ma crèche", True), ("notre école cherche un professeur d'anglais", True), ("notre association cherche un financement", False),
    ("je cherche quelqu'un pour garder ma boutique", True), ("on cherche un médecin pour ma mère", False), ("nous cherchons un avocat", False),
    ("nous cherchons un avocat pour notre cabinet", True), ("nous cherchons un financement pour notre ferme", False),
    ("je cherche un emploi de comptable dans une ONG", False), ("je cherche une bourse pour mon master", False)])
def test_recruteur_ou_candidat(phrase, oui):
    assert main._is_recruiter_intent(phrase) is oui


def test_une_reponse_va_dans_la_bonne_case():
    assert main._recruit_ranger({}, "entreprise", "60000 par mois") == "remuneration"
    assert main._recruit_ranger({}, "entreprise", "Cotonou Cadjehoun") == "lieu"
    assert main._recruit_ranger({}, "entreprise", "CDD") == "contrat"


# ── 8. Le rythme ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.souffle
def test_une_precision_rapide_attend_au_lieu_detre_refusee(monkeypatch):
    dormi = []

    async def _dors(s):
        dormi.append(s)

    async def _rien(*a, **k):
        return None
    monkeypatch.setattr(main.asyncio, "sleep", _dors)
    monkeypatch.setattr(main, "_send_typing", _rien)
    asyncio.run(main._laisse_souffler({"_veille_at": time.time() - 3}))
    asyncio.run(main._laisse_souffler({"_veille_at": time.time() - 60}))
    asyncio.run(main._laisse_souffler({}))
    assert len(dormi) == 1 and 0 < dormi[0] <= main.VEILLE_COOLDOWN_SEC


def test_un_portail_ne_porte_pas_de_note():
    dem = recherche.comprendre({}, "emploi soudeur au Bénin")
    msg, rien = recherche.rediger(dem, recherche.portails_de_secours(dem), lambda url, _tel_quel: url, etat="portails")
    assert "Page à explorer" in msg and "/100" not in msg and not rien
