"""Éligibilité d'un candidat à une offre : la famille « champ demandé, champ jamais utilisé ».

LE DÉFAUT D'ORIGINE, relevé le 19/12/2026 en auditant le profilage. `nationalite` était
demandée à l'utilisateur pendant l'onboarding, affichée dans son récapitulatif, et n'agissait
NULLE PART : treize occurrences dans le code, toutes dans la collecte, un schéma JSON ou une
chaîne de prompt. Aucune dans un tri ni dans un score. Pendant ce temps `pays_exclus` — ce que
l'utilisateur ne VEUT pas — était filtré de façon déterministe. NexMove respectait donc
rigoureusement « pas la France », et pas du tout « je suis béninois, cette bourse est réservée
aux Indiens ». Mesure du 20/12 sur de vraies données : **16 offres sur 442 (3,6 %)** des
domaines bourse / fellowship / financement / formation sont fermées à un Béninois.

CE QUE CES TESTS GARDENT, et c'est le point : un filtre d'éligibilité qui se trompe ne rend pas
un mauvais résultat, il rend un résultat INVISIBLE. Une exclusion à tort cache une vraie
opportunité à quelqu'un qui y avait droit. Les tests portent donc autant sur ce que le filtre
ÉCARTE que sur ce qu'il doit LAISSER PASSER, et sur son abstention quand il ne peut pas savoir.

Aucun test ici ne touche au réseau. `scripts/sonde-eligibilite.py` fait la mesure sur données
réelles ; ces tests-ci figent les règles.
"""
import inspect
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main   # le chemin sys.path doit être posé avant cet import (E402 n'est pas activé)


def _offre(titre, extrait=""):
    return {"title": titre, "url": "https://exemple.test/offre", "content": extrait}


# ── CE QUE LE FILTRE DOIT ÉCARTER ─────────────────────────────────────────────────────────

def test_une_offre_reservee_a_une_autre_nationalite_est_ecartee():
    """Les quatre formes observées sur de vraies données le 19 et 20/12/2026."""
    for titre in (
        "Apply for ELEVATE UNNATI Startup Grant Program (India)",
        "Chief Of Army Staff Literary Competition For Nigerians (10m Prizes)",
        "Vergenoeg Mining Company Bursary 2027: Applications Open for South African Students",
        "CFAs: FinGlobe Open Challenge Programme 3.0 for Indian Startups",
    ):
        assert main._restriction_de_nationalite(_offre(titre), "Bénin"), titre


def test_la_restriction_dit_sur_quoi_elle_a_mordu():
    """Sans le fragment, ni le journal de production ni la sonde ne peuvent distinguer
    « for South Africans » (une nationalité, qui exclut) de « in South Africa » (un lieu, qui
    n'exclut personne). On a perdu du temps sur exactement cette question le 20/12."""
    motif = main._restriction_de_nationalite(
        _offre("Bursary 2027: Applications Open for South African Students"), "Bénin")
    assert "sur «" in motif and "south african" in motif.lower(), motif


def test_une_restriction_dans_lextrait_compte_autant_que_dans_le_titre():
    """Mesuré : « Funza Lushaka Bursary 2027 in South Africa » est OUVERTE d'après son titre —
    le lieu n'exclut personne — et fermée d'après son extrait, qui dit « for South African ».
    Si on ne lisait que le titre, cette offre serait proposée à un Béninois."""
    titre = "Funza Lushaka Bursary 2027 in South Africa: Applications and Closing Date"
    assert not main._restriction_de_nationalite(_offre(titre), "Bénin"), \
        "un LIEU ne doit pas exclure : une bourse EN Afrique du Sud peut être ouverte aux Africains"
    assert main._restriction_de_nationalite(
        _offre(titre, "The bursary is open for South African citizens only."), "Bénin")


# ── CE QUE LE FILTRE DOIT LAISSER PASSER ──────────────────────────────────────────────────

def test_une_marque_dinclusion_bat_une_marque_de_restriction():
    """Règle 1. « in South Africa for African Students » nomme un pays ET ouvre aux Africains :
    un Béninois est africain, donc on garde. Sans cette règle, le filtre écarterait les bourses
    panafricaines dès qu'elles citent un pays d'accueil."""
    for titre in (
        "Mastercard Foundation Scholars Program 2027 in South Africa for African Students",
        "Scholarships 2027 open to all nationalities, including India and Nigeria",
        "Bourse 2027 ouverte à tous les étudiants francophones",
    ):
        assert not main._restriction_de_nationalite(_offre(titre), "Bénin"), titre


def test_south_african_nest_pas_une_marque_dinclusion_africaine():
    """LA FUITE MESURÉE LE 20/12/2026, et la raison d'être de ce fichier. `\\bafrican?\\b`
    matchait « South African » : trois bourses sud-africaines étaient ÉPARGNÉES par la règle
    d'inclusion alors qu'elles sont fermées à un Béninois. Un garde-fou qui protège l'offre
    qu'il devait écarter est pire qu'une absence de garde-fou — il donne la mesure pour faite.
    Après correction, la mesure est passée de 11 à 16 offres écartées sur le même échantillon."""
    for titre in ("Sasria Bursary Programme 2027 for South African Students",
                  "Programme for South-African youth 2027"):
        assert main._restriction_de_nationalite(_offre(titre), "Bénin"), (
            f"« {titre} » : « South African » nomme un PAYS, pas le continent")
    # Et le continent, lui, ouvre bien : la correction ne doit pas avoir fermé l'inclusion.
    assert not main._restriction_de_nationalite(
        _offre("Fellowship 2027 for African researchers"), "Bénin")


def test_le_commonwealth_est_une_appartenance_et_non_une_exclusion():
    """« Commonwealth » n'exclut pas en soi : un Ghanéen ou un Nigérian y est éligible, un
    Béninois non (le Bénin n'en est pas membre). Un filtre qui traiterait le mot comme une
    exclusion globale priverait les candidats de ces pays d'un programme auquel ils ont droit."""
    offre = _offre("Commonwealth Youth Awards 2027 for Excellence in Development Work")
    assert main._restriction_de_nationalite(offre, "Bénin")
    for membre in ("Ghana", "Nigeria", "Kenya", "Inde"):
        assert not main._restriction_de_nationalite(offre, membre), membre
        assert membre in main._COMMONWEALTH


def test_le_filtre_sabstient_quand_il_ne_peut_pas_savoir():
    """Règle 2, la même que `flux_gele` : on ne condamne pas sur une mesure qu'on n'a pas pu
    faire. Pays du candidat inconnu ou illisible -> on ne filtre RIEN, plutôt que de supposer."""
    offre = _offre("Scholarship 2027 For Nigerians Only")
    for inconnu in ("", "   ", None):
        assert not main._restriction_de_nationalite(offre, inconnu or ""), repr(inconnu)


def test_le_filtre_ne_vide_jamais_le_pool():
    """Règle 3. Si TOUTES les offres trouvées sont fermées au candidat, mieux vaut les lui
    montrer avec leur restriction que lui répondre « rien trouvé » : il peut vérifier lui-même,
    et un pool vide ferme la conversation. Le garde-fou vit chez l'appelant, pas dans le filtre
    — ce test vérifie qu'il y est toujours."""
    src = inspect.getsource(main)
    # Le DERNIER appel, pas le premier : le premier est la définition de la fonction elle-même.
    # La version naïve de ce test lisait sa propre définition et passait sans rien vérifier.
    i = src.rfind("_restriction_de_nationalite(s, local_pays)")
    assert i > 0, "l'appel du filtre dans la recherche a changé de forme"
    bloc = src[i:i + 500]
    assert "_kept and _motifs" in bloc, (
        "l'appelant doit garder la liste d'origine quand le filtre a tout pris")


# ── LA FAMILLE PLUS LARGE : un champ demandé doit SERVIR ──────────────────────────────────

def test_les_criteres_durs_sont_en_tete_du_profil_envoye_au_relecteur():
    """LA CORRECTION LA PLUS DISCRÈTE DU 20/12/2026. `profil_txt` était construit dans l'ordre
    résumé, formations, expériences, compétences, PUIS objectif, financement, nationalité — et
    `_qc_review_offers` n'en recevait que les 400 premiers caractères. Un résumé de 200 plus
    deux formations suffisent à dépasser 400 : les critères qui DÉCIDENT de l'éligibilité
    étaient donc coupés avant d'arriver au relecteur, qui jugeait sur le récit du candidat et
    jamais sur ses contraintes. Le test porte sur l'ORDRE, parce que c'était ça le défaut :
    élargir la fenêtre sans réordonner n'aurait fait que repousser le problème."""
    src = inspect.getsource(main)
    # Il y a QUATRE chaînes de profil dans le code, et la première version de ce test n'en
    # regardait qu'une — celle qu'elle trouvait en premier, qui n'était pas celle corrigée.
    # C'est ce qui a fait découvrir les deux autres. On les passe donc TOUTES en revue.
    blocs, i = [], src.find("profil_txt = (")
    while i > 0:
        blocs.append(src[i:i + 800])
        i = src.find("profil_txt = (", i + 1)
    assert len(blocs) >= 3, f"{len(blocs)} chaînes de profil trouvées — le code a changé de forme"
    avec_nationalite = 0
    for bloc in blocs:
        fin = bloc.find("\n\n")           # on s'arrête à la fin de l'expression
        bloc = bloc[:fin] if fin > 0 else bloc
        if "nationalité" not in bloc:
            continue                      # la chaîne de la VEILLE s'en passe exprès : voir le code
        avec_nationalite += 1
        for mou in ("résumé", "compétences"):
            if mou in bloc:
                assert bloc.find("nationalité") < bloc.find(mou), (
                    f"« nationalité » doit précéder « {mou} » : une troncature ne doit jamais "
                    "pouvoir retirer ce qui décide de l'éligibilité")
    assert avec_nationalite >= 3, (
        f"seules {avec_nationalite} chaînes de profil portent la nationalité ; il en faut au "
        "moins 3 (les deux juges d'éligibilité et la recherche)")


def test_les_champs_demandes_a_lutilisateur_atteignent_un_prompt():
    """`certifs_langue` et `niveau` étaient demandés pendant l'onboarding, affichés dans le
    récapitulatif du profil, et n'atteignaient AUCUN prompt : on faisait répondre l'utilisateur
    pour rien. Demander une information qu'on n'utilise pas n'est pas neutre — ça allonge
    l'onboarding et ça laisse croire que la réponse a servi."""
    src = inspect.getsource(main)
    for champ in ("certifications de langue", "niveau:", "nationalité:"):
        assert champ in src, f"« {champ} » n'atteint toujours aucun prompt"
    # Et ils doivent atteindre la RECHERCHE, pas seulement un récapitulatif affiché.
    i = src.find('profil_txt = (f"nationalité: {nationalite}')
    assert i > 0, "la chaîne de profil de la recherche a changé de forme"
    bloc = src[i:i + 600]
    for champ in ("certifications de langue", "niveau", "financement"):
        assert champ in bloc, f"« {champ} » n'atteint pas le prompt de RECHERCHE"


def test_la_sonde_deligibilite_appelle_la_fonction_de_production():
    """Une sonde qui réimplémente la règle ne mesure pas la règle : elle mesure sa copie, et
    les deux divergent au premier changement. Même exigence que pour les deux sondes de sources,
    qui partagent `fraicheur_de_flux`."""
    texte = (RACINE / "scripts" / "sonde-eligibilite.py").read_text(encoding="utf-8")
    assert "main._restriction_de_nationalite" in texte
    assert "_RESTRICTIONS_NATIONALITE" not in texte, (
        "la sonde ne doit pas recopier la table des restrictions : elle doit appeler le filtre")
