"""Suivre le fil d'une conversation (v4.91).

De vrais messages, lus par le Propriétaire dans /misses le 26/12/2026, et 60 suites de recherche écrites pour
l'occasion. Sans IA : on vérifie ce qui est CHERCHÉ et ce qui est corrigé, pas la qualité des textes du modèle.
Les noms de personnes sont inventés.
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_accueil_adaptatif import _neuf, _parle, _sans_ia_ni_recherche  # noqa: F401  (fixture autouse)

import accueil
import main
import routage as rt
import sources_officielles as so
from texte import apostrophes_droites

BENIN = "22901970"


@pytest.fixture(autouse=True)
def _sans_quota(monkeypatch, _sans_ia_ni_recherche):  # noqa: F811
    async def _ia(system, user, *a, json_mode=True, **k):
        return {} if json_mode else "[réponse du conseiller]"

    monkeypatch.setattr(main, "call_groq", _ia)
    monkeypatch.setattr(main, "_quota_check", lambda *a, **k: (True, 99))


def _inscrit(uid, **prefs):
    return {**_neuf(uid, "whatsapp"), "etape": "ACTIF", "onboarding_complete": True, "cv_parsed": True, "clarify_done": True,
            "profil": {"identite": {"nom": "Marie Dupont"}, "preferences": {"objectif": "travailler", "mots_cles": "gestion", "pays_cibles": "Bénin", **prefs}}}


def _cherche(appels, session, *messages):
    """Ce que chaque message a fait chercher, "" s'il n'a rien lancé."""
    out = []
    for m in messages:
        appels["recherches"].clear()
        _, session = _parle(session, m)
        out.append(appels["recherches"][-1] if appels["recherches"] else "")
    return out


# ── 1. L'apostrophe des téléphones ───────────────────────────────────────────────────────────
def test_lapostrophe_courbe_ne_change_rien(monkeypatch):
    """« Je n’ai pas de cv » n'était pas compris. On rejoue tout le jeu avec « ’ », par la vraie porte d'entrée."""
    lignes = (Path(__file__).parent / "jeu_routage.jsonl").read_text(encoding="utf-8").splitlines()
    phrases = [m for m in (json.loads(x).get("msg", "") for x in lignes if x.startswith("{")) if "'" in m]
    vus = []

    def _note(session, t, low):
        vus.append(t)
        raise StopIteration

    monkeypatch.setattr(main, "_sonde_routage", _note)
    for m in phrases:
        for signe in "’‘ʼ´":
            with pytest.raises((StopIteration, RuntimeError)):
                asyncio.run(main.process_text_message(_neuf(), m.replace("'", signe)))
            assert vus.pop() == m.strip()
    assert len(phrases) >= 20


def test_apostrophes_droites_ne_touche_a_rien_dautre():
    assert apostrophes_droites("L’été « à Lomé » – 5 000 F") == "L'été « à Lomé » – 5 000 F"
    assert apostrophes_droites(None) == ""


# ── 2. « T'as pas mis mon nom au complet » ───────────────────────────────────────────────────
@pytest.mark.parametrize("dit", [
    "T’as pas mis mon nom au complet", "il manque mon prénom", "mon nom est mal écrit", "corrige mon nom",
    "tu as oublié mon deuxième prénom", "mon nom s'écrit autrement", "tu t'es trompé sur mon nom"])
@pytest.mark.parametrize("etape", ["CV_RECU", "ACTIF"])
def test_un_nom_incomplet_se_corrige_en_deux_messages(dit, etape):
    s = {**_inscrit("1"), "etape": etape, "onboarding_complete": etape == "ACTIF"}
    (demande, fait), s = _parle(s, dit, "MARIE HONORINE DUPONT ESSAI")
    assert "nom complet" in demande and "corrigé" in fait
    assert s["profil"]["identite"]["nom"] == "MARIE HONORINE DUPONT ESSAI" and not s.get("attend_nom")


def test_le_nom_complet_envoye_seul_remplace_lancien():
    _, s = _parle({**_inscrit("1"), "etape": "CV_RECU", "onboarding_complete": False}, "marie-claire DUPONT essai")
    assert s["profil"]["identite"]["nom"] == "Marie-Claire DUPONT Essai"


def test_une_plainte_nest_pas_un_nom():
    """« tu t'es trompé sur mon nom » renommait la personne « Tu T'es Trompé Sur »."""
    for dit in ("tu t'es trompé sur mon nom", "je m'appelle Paul et je cherche un stage", "voici mon nom", "mon nom s'écrit autrement"):
        assert main._extract_name_correction(dit) == ""
    for dit, nom in (("mon nom complet est Marie de Souza N'Dah", "Marie De Souza N'Dah"), ("je m'appelle DUPONT Marie Honorine Jeanne Essai", "DUPONT Marie Honorine Jeanne Essai"),
                     ("mon nom s'écrit Dupond", "Dupond")):
        assert main._extract_name_correction(dit) == nom


@pytest.mark.parametrize("dit", [
    "Marie", "Marie Dupont", "Paul Essai Placide", "Marie cherche un stage", "merci Marie Dupont", "emploi Marie Dupont Essai"])
def test_ce_qui_nest_pas_une_correction_ne_touche_pas_au_nom(dit):
    _, s = _parle(_inscrit("1"), dit)
    assert s["profil"]["identite"]["nom"] == "Marie Dupont"


@pytest.mark.parametrize("dit", ["comptable senior", "plutôt au Togo", "non laisse", "/aide", "je cherche un stage", "Bénin"])
def test_apres_la_question_parler_dautre_chose_annule(dit):
    _, s = _parle(_inscrit("1"), "il manque mon prénom", dit)
    assert s["profil"]["identite"]["nom"] == "Marie Dupont" and not s.get("attend_nom")


@pytest.mark.parametrize("dit", [
    "mon nom n'apparaît pas", "pourquoi tu demandes mon nom", "ne publie pas mon nom", "le nom de l'entreprise est faux",
    "change le nom de mon frère", "supprime mon nom", "il manque mon diplôme", "tu connais mon nom ?"])
def test_parler_de_son_nom_nest_pas_sen_plaindre(dit):
    assert not rt.nom_faux(dit)


def test_le_cv_cree_repart_avec_le_bon_nom(monkeypatch):
    """Elle avait répondu aux cinq questions : c'est le PDF déjà envoyé qui portait le nom incomplet."""
    envoyes = []

    async def _livre(session, nom, octets, legende=""):
        envoyes.append((nom, octets[:4]))
        return True

    monkeypatch.setattr(main, "deliver_file", _livre)
    s = {**_inscrit("1"), "etape": "CV_RECU", "onboarding_complete": False, "cv_cree": True}
    (_, fait), s = _parle(s, "t'as pas mis mon nom au complet", "Marie Honorine Dupont")
    assert "renvoyé ton CV" in fait and envoyes == [("CV_ats_" + main._slug("Marie Honorine Dupont") + ".pdf", b"%PDF")]


def test_un_cv_non_parti_nest_pas_annonce_comme_genere(monkeypatch):
    async def _echec(*a, **k):
        return False

    async def _profil(*a, **k):
        return {"identite": {"nom": "Marie Dupont"}, "formation": [], "experience": [], "competences": {}}

    monkeypatch.setattr(main, "deliver_file", _echec)
    monkeypatch.setattr(main, "build_profile_consensus", _profil)
    recap, s = asyncio.run(main._cvbuild_finish({**_neuf(), "cvbuild_data": {"nom": "Marie Dupont"}}))
    assert "généré ci-dessus" not in recap and "/cv" in recap and s["cv_cree"]


# ── 3. Les questions sur les filières ────────────────────────────────────────────────────────
@pytest.mark.parametrize("dit", [
    "J'aimerais comprendre toutes les filières disponibles après une licence en santé publique polyvalente",
    "Je veux une explication sur toutes les filières de Master après une naissance santé publique polyvalente",
    "quelles filières après un bac D ?", "les débouchés après une licence de droit", "renseigne-moi sur les spécialités en médecine"])
def test_une_question_sur_les_filieres_va_a_lorientation(dit):
    assert main._free_text_to_command(dit.lower(), dit).startswith("/orientation")


@pytest.mark.parametrize("dit", [
    "liste-moi des masters disponibles au Canada", "infos sur les bourses de master", "explique-moi les options premium",
    "je veux connaître les options de paiement", "les masters gratuits en Allemagne", "je veux comprendre les offres"])
def test_une_recherche_ou_un_tarif_ny_va_pas(dit):
    assert not main._free_text_to_command(dit.lower(), dit).startswith("/orientation")


def test_et_le_master_nutrition_reste_dans_lorientation(monkeypatch):
    """La personne demandait une explication : « Et le master nutrition » en demande une autre, pas une liste d'écoles."""
    vus = []

    async def _ia(system, user, *a, json_mode=True, **k):
        vus.append(system[:60])
        return {} if json_mode else "Voici les filières : épidémiologie, nutrition, gestion des services de santé."

    monkeypatch.setattr(main, "call_groq", _ia)
    s = _neuf(BENIN + "001", "whatsapp")
    for dit in ("J'aimerais comprendre toutes les filières disponibles après une licence en santé publique", "Et le master nutrition"):
        vus.clear()
        _, s = _parle(s, dit)
        assert any("conseiller d'orientation" in v for v in vus), dit


# ── 4. Une recherche, puis un seul point qui change ──────────────────────────────────────────
A = accueil.lire("emploi comptable au Bénin")
SUITES = [
    ("et au Canada ?", "emploi comptable Canada"), ("plutôt à Dakar", "emploi comptable Dakar Sénégal"),
    ("en télétravail", "emploi comptable à distance"), ("non, un stage", "stage comptable Bénin"),
    ("la même chose en Allemagne", "emploi comptable Allemagne"), ("pareil mais au Sénégal", "emploi comptable Sénégal"),
    ("oublie le Bénin, plutôt le Togo", "emploi comptable Togo sauf Bénin"), ("pas le Bénin", "emploi comptable sauf Bénin"),
    ("je suis pas intéressé par le Bénin", "emploi comptable sauf Bénin"), ("en informatique", "emploi informatique Bénin"),
    ("et pour les infirmiers ?", "emploi infirmiers Bénin"), ("et en géographie ?", "emploi géographie Bénin"),
    ("tu n'as pas compris, chauffeur poids lourd", "emploi chauffeur poids lourd Bénin"), ("sans expérience", "emploi comptable Bénin sans expérience"),
    ("en Afrique de l'Ouest", "emploi comptable Afrique de l'Ouest"), ("partout en Afrique", "emploi comptable Afrique"),
    ("non, à l'étranger", "emploi comptable à l'étranger sauf Bénin"), ("autre pays", "emploi comptable à l'étranger sauf Bénin"),
    ("en France ou en Belgique", "emploi comptable France, Belgique"), ("why not Canada", "emploi comptable Canada"),
    ("c'est pas ça, je veux un stage en droit", "stage droit Bénin"), ("et comme assistante ?", "emploi assistante Bénin"),
    ("non je parlais du Maroc", "emploi comptable Maroc"), ("et une bourse ?", "bourse comptable Bénin")]


@pytest.mark.parametrize("dit,cible", SUITES)
def test_un_point_change_le_reste_tient(dit, cible):
    assert accueil.phrase_de_recherche(accueil.reprise(A, dit)) == "/mobilite " + cible


@pytest.mark.parametrize("dit,cible", [
    ("pour mon frère en fait", "emploi comptable Bénin pour mon frère"), ("c'est pour ma petite sœur", "emploi comptable Bénin pour ma petite soeur"),
    ("et pour ma sœur, coiffeuse ?", "emploi coiffeuse Bénin pour ma soeur")])
def test_la_meme_recherche_pour_un_proche(dit, cible):
    assert accueil.phrase_de_recherche(accueil.reprise(A, dit, tiers=True)) == "/mobilite " + cible


def test_le_niveau_dune_bourse_change_aussi():
    bourse = accueil.lire("bourse en agronomie")
    assert accueil.phrase_de_recherche(accueil.reprise(bourse, "et pour un doctorat ?")) == "/mobilite bourse doctorat agronomie"


@pytest.mark.parametrize("dit", """je suis en licence|combien je peux gagner ?|le Canada c'est comment ?|comment je postule au Canada ?
mon frère est au Canada|j'habite à Dakar|je cherche un stage en droit au Togo|c'est quoi un cdd ?|merci|ok|oui|non|encore|c'est une arnaque ?
la bourse est payée ?|le salaire au Togo ?|mon cv est prêt|visa pour le Canada|logement à Dakar|je veux parler à quelqu'un|pas intéressé
aucune ne me plaît|tu as des formations ?|université à Dakar|quel diplôme pour le Canada ?|la 2|je n'ai pas de diplôme|c'est trop cher
je suis comptable|mets moi en contact avec le recruteur|et un CV pour ça ?|/mobilite au Togo|""".replace("\n", "|").split("|"))
def test_une_autre_demande_nest_pas_une_suite(dit):
    assert accueil.reprise(A, dit) == {}


def test_ce_qui_est_ecarte_le_reste():
    """« pas le Bénin », puis « en droit » : le Bénin ne revient pas. Redemandé, il revient."""
    sans = accueil.reprise(A, "pas le Bénin")
    droit = accueil.reprise(sans, "en droit plutôt")
    assert accueil.phrase_de_recherche(droit, "Bénin") == "/mobilite emploi droit sauf Bénin"
    assert accueil.phrase_de_recherche(accueil.reprise(droit, "finalement au Bénin"), "Bénin") == "/mobilite emploi droit Bénin"


@pytest.mark.parametrize("inscrit", [True, False])
def test_une_conversation_entiere_garde_le_fil(_sans_ia_ni_recherche, inscrit):  # noqa: F811
    s = _inscrit(BENIN + "002") if inscrit else _neuf(BENIN + "002", "whatsapp")
    assert _cherche(_sans_ia_ni_recherche, s, "emploi comptable au Bénin", "et au Canada ?", "non, un stage", "encore", "pour mon frère", "et en Côte d’Ivoire ?") == [
        "emploi comptable au Bénin", "emploi comptable Canada", "stage comptable Canada", "stage comptable Canada",
        "stage comptable Canada pour mon frère", "stage comptable Côte d'Ivoire pour mon frère"]


@pytest.mark.parametrize("inscrit", [True, False])
def test_un_merci_ne_coupe_pas_le_fil_mais_un_visa_si(_sans_ia_ni_recherche, inscrit):  # noqa: F811
    def s(n):
        return _inscrit(BENIN + n) if inscrit else _neuf(BENIN + n, "whatsapp")
    assert _cherche(_sans_ia_ni_recherche, s("003"), "emploi comptable au Bénin", "merci", "c'est quoi un cdd ?", "et au Canada ?") == [
        "emploi comptable au Bénin", "", "", "emploi comptable Canada"]
    assert _cherche(_sans_ia_ni_recherche, s("004"), "emploi comptable au Bénin", "le visa pour la France", "et au Canada ?")[1:] == ["", ""]


def test_une_autre_commande_ferme_la_recherche(_sans_ia_ni_recherche):  # noqa: F811
    s = _inscrit(BENIN + "009")
    _cherche(_sans_ia_ni_recherche, s, "emploi comptable au Bénin")
    assert main._reprise_recherche(s, "plutôt au Togo")
    _parle(s, "/aide")
    assert not main._reprise_recherche(s, "plutôt au Togo")


def test_un_autre_pays_dit_au_conseiller_ferme_la_recherche(_sans_ia_ni_recherche):  # noqa: F811
    """« la vie est chère en France ? » part au conseiller, sans commande. « et au Canada ? » parle alors de la vie là-bas."""
    s = _inscrit(BENIN + "010")
    _cherche(_sans_ia_ni_recherche, s, "emploi comptable au Bénin")
    main._push(s, "user", "la vie est chère en France ?"); main._push(s, "assistant", "[réponse du conseiller]")
    assert not main._reprise_recherche(s, "et au Canada ?")


def test_la_reponse_a_une_question_posee_nest_pas_une_reprise(_sans_ia_ni_recherche):  # noqa: F811
    s = _neuf(BENIN + "011", "whatsapp")
    _cherche(_sans_ia_ni_recherche, s, "emploi comptable au Bénin")
    main._accueil(s)["attend"] = "pays"
    assert not main._reprise_recherche(s, "Canada")
    main._accueil(s)["attend"] = ""
    assert main._reprise_recherche(s, "Canada")


def test_un_vrai_cv_nest_pas_remplace_par_celui_des_cinq_questions():
    s = {**_neuf(), "cv_cree": True}

    async def _livre(*a, **k):
        return True

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(main, "deliver_text", _livre)
        asyncio.run(main._adopter_le_cv(s, {"est_cv": True, "identite": {"nom": "Marie Dupont"}}, b"%PDF", "cv.pdf", "Marie Dupont, comptable", ""))
    assert "cv_cree" not in s


def test_un_lieu_remplace_la_distance():
    loin = accueil.reprise(A, "en télétravail")
    assert accueil.phrase_de_recherche(accueil.reprise(loin, "plutôt à Dakar")) == "/mobilite emploi comptable Dakar Sénégal"


def test_une_longue_phrase_est_une_demande_pas_une_suite():
    assert accueil.reprise(A, "au Togo ou au Sénégal ou au Mali ou au Niger ou en France ou au Gabon") == {}


def test_un_nom_plus_court_ne_remplace_pas_un_nom_plus_long():
    assert rt.nom_seul("Marie Dupont", "Marie Honorine Dupont") == ""


def test_une_recherche_dhier_ne_se_reprend_pas(_sans_ia_ni_recherche):  # noqa: F811
    s = _inscrit(BENIN + "005")
    _cherche(_sans_ia_ni_recherche, s, "emploi comptable au Bénin")
    assert main._reprise_recherche(s, "plutôt au Togo")
    s["recherche"]["le"] = (datetime.now(timezone.utc) - timedelta(minutes=main._REPRISE_MIN + 1)).isoformat()
    assert not main._reprise_recherche(s, "plutôt au Togo")


def test_le_but_du_profil_reste_quand_la_demande_ne_le_dit_pas(_sans_ia_ni_recherche):  # noqa: F811
    s = _inscrit(BENIN + "013", objectif="bourse", mots_cles="agronomie")
    assert _cherche(_sans_ia_ni_recherche, s, "/mobilite agronomie Canada", "plutôt en Allemagne")[1] == "bourse agronomie Allemagne"


def test_un_fait_dit_apres_la_liste_ne_rebrule_pas_une_recherche(_sans_ia_ni_recherche):  # noqa: F811
    assert _cherche(_sans_ia_ni_recherche, _neuf(BENIN + "006", "whatsapp"), "emploi comptable au Bénin", "je suis en licence") == ["emploi comptable au Bénin", ""]


def test_une_plainte_qui_contient_la_demande_est_servie(_sans_ia_ni_recherche):  # noqa: F811
    for k, (dit, cible) in enumerate((("t'as rien compris, je veux un stage", "stage comptable Bénin"), ("c'est pas ce que j'ai demandé, plutôt au Togo", "emploi comptable Togo"))):
        assert _cherche(_sans_ia_ni_recherche, _inscrit(f"{BENIN}07{k}"), "emploi comptable au Bénin", dit)[1] == cible


def test_changer_de_cible_garde_tout_ce_qui_est_dit(_sans_ia_ni_recherche):  # noqa: F811
    """« je cherche un stage en droit au Togo » ne cherchait que « droit »."""
    assert _cherche(_sans_ia_ni_recherche, _inscrit(BENIN + "008"), "je cherche un stage en droit au Togo") == ["stage droit Togo"]


def test_le_mot_qui_ecarte_nest_pas_un_metier():
    assert accueil.lire("emploi comptable sauf Bénin")["domaine"] == "comptable"
    assert so.destinations("why not Canada") == ["ca"] and not so.ecartes("why not Canada")


# ── « santé publique » n'est pas « publier une offre » ──────────────────────────────────────
@pytest.mark.parametrize("dit,indice", [
    ("Je suis étudiante en deuxième année de santé publique", ""), ("concours de la fonction publique", ""), ("je suis dans les travaux publics", ""),
    ("université de la République", ""), ("je suis dans la publicité", ""), ("on publie un poste", "llm"), ("publiez mon annonce svp", "llm"),
    ("j'aimerais que vous publiiez mon offre", "llm"), ("établissement public recrute un comptable", "llm")])
def test_public_ne_paie_pas_un_appel_au_modele(dit, indice):
    assert main._recruteur_indice(dit) == indice


# ── 5. « C'est quoi un CDD ? » ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dit", [
    "c'est quoi un cdd ?", "un stage c'est quoi ?", "qu'est-ce qu'un CDD ?", "ça veut dire quoi alternance ?",
    "quelle différence entre cdd et cdi ?", "c'est quoi une bourse ?", "what is an internship?"])
def test_demander_un_sens_ne_lance_pas_de_recherche(dit):
    assert rt.demande_un_sens(dit) and main._free_text_to_command(dit.lower(), dit) == ""
    assert not main._is_pitch_question(dit.lower())


@pytest.mark.parametrize("dit", ["c'est quoi le stage de Total ?", "emploi cdd", "un stage", "c'est quoi les bourses au Canada ?", "je veux un cdi"])
def test_une_vraie_recherche_en_reste_une(dit):
    assert not rt.demande_un_sens(dit)


def test_la_presentation_ne_repond_qua_une_question_sur_nexmove():
    assert all(main._is_pitch_question(x) for x in ("c'est quoi", "nexmove c'est quoi ?", "bonjour c'est quoi ce truc", "explique", "présente-toi"))
    assert not any(main._is_pitch_question(x) for x in ("explique-moi le visa", "une lettre de motivation c'est quoi ?", "je me présente, paul", "c'est quoi les frais ?"))
