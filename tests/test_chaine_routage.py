"""L'ordre de la chaîne d'aiguillage, mesuré et verrouillé.

Pourquoi ce fichier existe. Les v4.25 à v4.28 ont chacune déplacé un bloc de la chaîne
(annonce collée insérée, lien remonté avant les questions en attente, sortie de la
confirmation de profil). L'ordre décidait de tout et aucun test ne le regardait : il fallait
qu'un défaut parte en production pour qu'on le voie. La chaîne est désormais une liste dans
api/routage.py ; ce fichier en vérifie trois choses.

  1. Les invariants d'ordre payés par un incident, sur des sondes factices : ils ne dépendent
     pas des détecteurs, seulement de l'ordre.
  2. Le jeu `tests/jeu_chaine.jsonl`, rejoué avec les vrais détecteurs de main.py. Seules les
     lignes "terrain" mesurent quelque chose (CLAUDE.md, §2) ; le score est imprimé à part.
  3. Que la chaîne ne vole pas les messages du jeu de routage : un message qui attend une
     commande doit traverser la chaîne sans être pris.

Lancer seul, avec le détail :
    python3 -m pytest tests/test_chaine_routage.py -q -s
"""
import inspect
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

JEU_CHAINE = RACINE / "tests" / "jeu_chaine.jsonl"
JEU_ROUTAGE = RACINE / "tests" / "jeu_routage.jsonl"

# Plafond du nombre de messages du jeu de routage qui déclenchent un appel au routeur
# d'intention (LLM) à l'étape recruteur, AVANT d'atteindre les mots-clés gratuits.
# Mesuré à l'extraction (10/12/2026) : 6 sur 68, dont « je n'ai pas de cv » et
# « mes candidatures ». Chacun paie un appel au modèle, et un faux « recruteur » à
# confiance haute enverrait un candidat dans le dépôt d'offre.
# Ramené à 0 le 10/12/2026 : l'étape recruteur a maintenant ses propres indices, côté
# employeur seulement (_HINTS_RECRUTEUR), au lieu des indices génériques du routeur.
# Ce nombre ne doit que baisser. Si une ligne RECRUTEUR est un jour ajoutée au jeu, elle
# peut légitimement le faire remonter de 1 : vérifie alors que c'en est bien une.
PLAFOND_APPELS_RECRUTEUR = 0


def _lignes(chemin):
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne:
            d = json.loads(ligne)
            if "msg" in d:
                yield d


def _session(etat):
    s = {"user_id": "u", "channel": "telegram", "chat_id": "u", "etape": "ACTIF",
         "onboarding_complete": True, "profil": {}, "historique": []}
    s.update(etat or {})
    return s


def _aiguille(session, t, appels_llm=None):
    """Rejoue la chaîne avec les vrais détecteurs. L'étape recruteur suppose que le modèle
    répond « pas un recruteur » : on mesure le déterministe, sans appel réseau."""
    sonde = main._sonde_routage(session, t, t.lower())

    def _s(nom):
        v = sonde(nom)
        if nom == "recruteur" and v == "llm":
            if appels_llm is not None:
                appels_llm.append(t)
            return ""
        return v
    ai = rt.aiguiller(rt.Etat.depuis_session(session, t, admin=False), _s)
    return ai.nom if ai else None


# ── 1. Invariants d'ordre ────────────────────────────────────────────────────────────────────

def _pos(nom):
    return rt.NOMS.index(nom)


def test_chaque_etape_a_son_gestionnaire():
    assert set(rt.NOMS) == set(main._AIGUILLAGES), "étape sans gestionnaire, ou l'inverse"
    assert len(rt.NOMS) == len(set(rt.NOMS))


def test_detresse_et_arnaque_passent_avant_tout():
    assert rt.NOMS[:3] == ("detresse", "doute", "arnaque")


def test_l_annonce_collee_passe_avant_le_lien():
    """v4.25 : une annonce collée contient souvent l'URL d'un agrégateur."""
    assert _pos("doute") < _pos("lien")


@pytest.mark.parametrize("attente", [
    "precision_retour", "confirmation_suppression", "correction_docs", "reconversion",
    "objectif_clarif", "clarif", "domaine_attendu", "suite_lien", "test_orientation",
])
def test_le_lien_passe_avant_toute_question_en_attente(attente):
    """v4.28 : un lien n'est la réponse à aucune question."""
    assert _pos("lien") < _pos(attente)


def test_la_liste_de_codes_passe_avant_l_activation():
    """v3.62 : jamais d'activation à l'aveugle quand plusieurs codes sont collés."""
    assert _pos("codes_premium_liste") < _pos("code_premium")


def _etat(**k):
    base = rt.Etat.depuis_session({"etape": "ACTIF"}, "texte libre", admin=False)
    return base.__class__(**{**base.__dict__, **k})


def test_une_sonde_n_est_jamais_appelee_si_une_etape_plus_haute_prend_le_message():
    """Le recruteur peut coûter un appel au modèle : il ne doit être sondé qu'en dernier."""
    vues = []

    def sonde(nom):
        vues.append(nom)
        return nom == "detresse"
    ai = rt.aiguiller(_etat(), sonde)
    assert ai.nom == "detresse" and vues == ["detresse"]


def test_une_garde_fermee_ne_sonde_pas():
    vues = []
    rt.aiguiller(_etat(sim=True, commande=True), lambda n: vues.append(n))
    assert "lien" not in vues and "retour_spontane" not in vues


def test_un_gestionnaire_qui_decline_laisse_passer_a_la_suite():
    e = _etat(orient_test=True)
    ai = rt.aiguiller(e, lambda n: n == "retour_spontane")
    assert ai.nom == "test_orientation"
    suite = rt.aiguiller(_etat(), lambda n: n == "retour_spontane", depuis=ai.index + 1)
    assert suite.nom == "retour_spontane"


@pytest.mark.parametrize("parcours", [{"sim": True}, {"cvbuild": True}, {"recruit": True}])
def test_trois_parcours_gardent_la_main_sur_un_lien(parcours):
    ai = rt.aiguiller(_etat(**parcours), lambda n: n == "lien")
    assert ai is None or ai.nom != "lien"


def test_une_commande_ne_traverse_que_la_version_et_le_createur():
    """Les commandes vont au dispatch ; seule la question de version est réécrite."""
    vues = []
    rt.aiguiller(_etat(commande=True), lambda n: vues.append(n))
    assert set(vues) <= {"version", "createur"}


# ── 2. Le jeu de la chaîne ─────────────────────────────────────────────────────────────────

def test_le_jeu_de_la_chaine_est_lisible():
    lignes = list(_lignes(JEU_CHAINE))
    assert len(lignes) >= 20
    for d in lignes:
        assert d["source"] in ("terrain", "écrit"), d
        assert d["attendu"] is None or d["attendu"] in rt.NOMS, d
        if d["source"] == "terrain":
            assert d.get("constat"), f"une ligne terrain dit d'où elle vient : {d['msg'][:40]}"


def test_score_de_la_chaine(capsys):
    lignes = list(_lignes(JEU_CHAINE))
    rates = []
    for d in lignes:
        got = _aiguille(_session(d["etat"]), d["msg"])
        if got != d["attendu"]:
            rates.append((d, got))
    terrain = [d for d in lignes if d["source"] == "terrain"]
    rates_terrain = [r for r in rates if r[0]["source"] == "terrain"]
    with capsys.disabled():
        print(f"\n┌─ Chaîne d'aiguillage : {len(lignes) - len(rates)}/{len(lignes)} "
              f"· terrain {len(terrain) - len(rates_terrain)}/{len(terrain)}")
        for d, got in rates:
            print(f"│  ✗ [{d['source']}] « {d['msg'][:46]} » → {got}, attendu {d['attendu']}")
        print("└─ seules les lignes terrain mesurent quelque chose\n")
    assert not rates, " · ".join(f"« {d['msg'][:40]} » → {g}, attendu {d['attendu']}" for d, g in rates)


# ── 3. La chaîne ne vole pas les messages du jeu de routage ─────────────────────────────────

def test_la_chaine_laisse_passer_les_messages_du_jeu_de_routage(capsys):
    voles, appels_llm = [], []
    for d in _lignes(JEU_ROUTAGE):
        got = _aiguille(_session({}), d["msg"], appels_llm)
        # « efface mes données » : l'étape de la mémoire mène au même /supprimer, avec sa confirmation (v4.96).
        if got is None or (got == "version" and "/version" in d["attendu"]) or (got == "memoire" and "/supprimer" in d["attendu"]) \
                or (got == "offres_locales" and "/mobilite" in d["attendu"]):          # la même demande, avec la ville en plus (v4.99.20)
            continue
        voles.append((d["msg"], got))
    with capsys.disabled():
        print(f"\n┌─ Jeu de routage traversant la chaîne : {len(voles)} message(s) pris en route")
        print(f"│  {len(appels_llm)} appel(s) au routeur d'intention à l'étape recruteur "
              f"(plafond {PLAFOND_APPELS_RECRUTEUR})")
        for m in appels_llm:
            print(f"│  · LLM  « {m[:50]} »")
        print("└─\n")
    assert not voles, voles
    assert len(appels_llm) <= PLAFOND_APPELS_RECRUTEUR, (
        f"{len(appels_llm)} messages paient un appel au modèle avant les mots-clés : {appels_llm}. "
        "Resserre _recruteur_indice, ne relève pas le plafond.")


# ── 4. La seconde moitié : après les commandes ───────────────────────────────────────────────
# Extraite le 10/12/2026, pour la même raison que la première : son ordre décidait de tout et
# rien ne le regardait. 646 scénarios (37 messages × 17 états) ont été rejoués avant et après
# l'extraction, sorties, appels récursifs, profil et état de session identiques.

def _pos_ap(nom):
    return rt.NOMS_APRES.index(nom)


def test_chaque_etape_de_la_seconde_moitie_a_son_gestionnaire():
    assert set(rt.NOMS_APRES) == set(main._APRES_COMMANDES)
    assert len(rt.NOMS_APRES) == len(set(rt.NOMS_APRES))


def test_le_conseiller_est_la_derniere_etape():
    """Il n'y a rien après lui : c'est ce qui garantit qu'un message reçoit toujours une réponse."""
    assert rt.NOMS_APRES[-1] == "conseiller"


def test_la_reparation_passe_avant_les_questionnaires():
    """v3.91 : « non je voulais des conseils, pas créer un CV » doit sortir du questionnaire
    avant que le questionnaire ne consomme la phrase."""
    assert _pos_ap("reparation") < _pos_ap("questionnaires")


def test_le_suivi_de_document_passe_avant_les_mots_cles():
    """v3.91 : « des conseils pour améliorer le CV » lançait la création d'un CV."""
    assert _pos_ap("suivi_document") < _pos_ap("mots_cles")
    assert _pos_ap("suivi_document") < _pos_ap("questionnaires")


def test_les_captures_de_profil_viennent_apres_le_pre_onboarding():
    """On ne profile pas quelqu'un dont on n'a pas encore le profil."""
    assert _pos_ap("pre_onboarding") < _pos_ap("captures_profil")


def test_l_edition_de_profil_passe_avant_tout_routage():
    """« pays: canada » est une correction de profil ; les mots-clés y verraient /canada."""
    assert _pos_ap("edition_profil") < _pos_ap("mots_cles")
    assert _pos_ap("edition_profil") < _pos_ap("changement_cible")


def test_le_changement_de_cible_passe_avant_les_mots_cles():
    """Sinon la recherche repart sur l'ancienne cible."""
    assert _pos_ap("changement_cible") < _pos_ap("mots_cles")


def test_l_avis_par_offre_passe_avant_l_avis_global():
    """« 1 oui, 2 non » contient un « non » que l'avis global prendrait pour un rejet de tout."""
    assert _pos_ap("avis_par_offre") < _pos_ap("avis_offres")


def test_la_commande_inconnue_passe_avant_le_conseiller():
    """Fait produit : une commande qui n'existe pas se dit dans le code, jamais par le modèle."""
    assert _pos_ap("commande_inconnue") < _pos_ap("conseiller")


@pytest.mark.parametrize("nom", ["questionnaires", "captures_profil", "edition_profil",
                                 "suivi_document", "suite_docpack", "mots_cles"])
def test_les_etapes_qui_peuvent_decliner_rendent_none(nom):
    """Une étape qui ne reconnaît pas le message doit rendre None, sinon la chaîne s'arrête
    là et tout ce qui suit devient inatteignable."""
    src = inspect.getsource(main._APRES_COMMANDES[nom])
    assert "return None" in src, nom


def test_une_commande_ne_traverse_que_les_etapes_qui_la_concernent():
    vues = []

    def garde_seule(nom):
        vues.append(nom)
        return ""
    e = rt.Etat.depuis_session({"etape": "ACTIF", "onboarding_complete": True}, "/truc", admin=False)
    ai = rt.aiguiller(e, garde_seule, chaine=rt.CHAINE_APRES)
    assert ai is not None and ai.nom == "questionnaires"
    assert "reparation" not in vues, "une commande n'est pas une réparation de conversation"


# ── 5. L'étape recruteur ne doit pas payer pour les candidats ────────────────────────────────
# Mesuré le 10/12/2026 : 6 des 68 messages du jeu de routage déclenchaient un appel au modèle
# à cette étape, tous des messages de candidats (« je n'ai pas de cv », « bourse pour étudier
# en france »). La cause : l'étape réutilisait _ROUTE_HINTS, qui contient « cv », « bourse »,
# « emploi », « profil » — des mots que candidat et recruteur emploient autant l'un que l'autre.

RECRUTEURS = ("on a un poste à pourvoir en comptabilité",
              "comment diffuser mon annonce ici",
              "je voudrais publier une offre de stage",
              "notre société embauche 3 commerciaux",
              "vous avez des candidats en informatique ?",
              "nous recrutons un développeur",
              "j'ai une offre à pourvoir")

CANDIDATS = ("je n'ai pas de cv", "mes candidatures", "tu peux corriger mon cv",
             "bourse pour étudier en france", "des offres d'emploi à cotonou",
             "y'a quoi comme bourse pour le maroc", "aide-moi à trouver un stage",
             "mon profil est à jour", "je postule où ?")


@pytest.mark.parametrize("msg", RECRUTEURS)
def test_un_recruteur_atteint_toujours_letape(msg):
    """Resserrer ne doit pas fermer la porte aux recruteurs : chacun doit encore être pris,
    soit par la regex (gratuit), soit par le routeur d'intention."""
    assert main._recruteur_indice(msg) in ("regex", "llm"), msg


@pytest.mark.parametrize("msg", CANDIDATS)
def test_un_candidat_ne_paie_aucun_appel(msg):
    """L'erreur chère est ici : un faux « recruteur » à confiance haute enverrait un candidat
    dans le flux de dépôt d'offre. Ne pas appeler le modèle du tout la rend impossible."""
    assert main._recruteur_indice(msg) == "", msg
