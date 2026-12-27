"""La traduction : ce qui est demandé est ce qui est traduit.

Mesuré le 18/12/2026, à la demande du Propriétaire (« vérifier la traduction »). Les sept
tournures naturelles essayées partaient TOUTES en « /traduire » sans argument : le routeur
ne rendait qu'un nom de commande, le message était jeté. En production, quelqu'un colle sa
lettre d'admission et le bot répond « Colle le texte à traduire ».

Quatre défauts de la même famille, verrouillés ici :
  1. le texte perdu par le routage ;
  2. la langue demandée ignorée — et ANNONCÉE faussement (« → anglais » pour une demande
     d'espagnol) ;
  3. « mets ça en anglais » : « ça » est le message d'avant, pas le mot « ça » ;
  4. « traduis mon diplôme » désigne une pièce qu'on n'a pas : on la demande, on ne traduit
     ni le mot « diplôme » ni la réponse précédente à sa place.
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import intentions
import main


def _route(phrase):
    return main._free_text_to_command(phrase.lower(), phrase)


def _lit(phrase):
    """Ce que le gestionnaire lira : la commande routée, puis son argument."""
    cmd = _route(phrase) or phrase
    arg = cmd.split(maxsplit=1)[1] if " " in cmd else ""
    return main._lecture_demande_traduction(arg)


# ── 1. Le texte survit au routage ─────────────────────────────────────────────────────
PORTEUSES = {
    "traduis ce texte : Dear Sir, your application has been shortlisted.":
        "Dear Sir, your application has been shortlisted.",
    "traduire : Hello": "Hello",
    "traduction de ce paragraphe : The deadline is November 17, 2026.":
        "The deadline is November 17, 2026.",
    "traduis Bonjour tout le monde en anglais": "Bonjour tout le monde",
    "traduis en allemand : Guten Tag": "Guten Tag",
    "traduis ceci en portugais : Bom dia": "Bom dia",
    "Hello, I am writing to apply. traduis": "Hello, I am writing to apply",
    "The programme is open to candidates with a degree. mets ça en français":
        "The programme is open to candidates with a degree",
}


def test_le_texte_colle_nest_jamais_perdu():
    rates = {p: _lit(p)[0] for p, attendu in PORTEUSES.items() if _lit(p)[0] != attendu}
    assert not rates, rates


def test_on_ne_reclame_pas_ce_quon_vient_de_recevoir():
    """Le défaut tel qu'il se voyait : la commande partait sans argument."""
    for phrase in PORTEUSES:
        cmd = _route(phrase)
        assert cmd.startswith("/traduire "), (phrase, cmd)


# ── 2. La langue demandée est celle qu'on annonce ─────────────────────────────────────
def test_la_langue_demandee_est_lue():
    assert _lit("traduis ceci en portugais : Bom dia")[1] == "portugais"
    assert _lit("peux-tu me traduire cette lettre en espagnol ?")[1] == "espagnol"
    assert _lit("traduis en allemand : Guten Tag")[1] == "allemand"
    assert _lit("mets ça en anglais")[1] == "anglais"


def test_sans_precision_on_nen_invente_pas():
    assert _lit("traduire : Hello")[1] == ""


def test_la_langue_du_corps_nest_pas_une_demande():
    """« cours dispensés en anglais » dans une annonce ne demande pas l'anglais : la langue
    se cherche dans la TOURNURE, jamais dans le corps du texte."""
    t, cible, _ = _lit("traduis ce texte : Les cours sont dispensés en anglais à Berlin.")
    assert cible == "", cible
    assert "Berlin" in t


# ── 3. « ça » = le message d'avant ────────────────────────────────────────────────────
DEICTIQUES = ("mets ça en anglais", "traduis moi ça en anglais", "tu peux me traduire ça ?",
              "traduis ce message en anglais", "mets ta réponse en anglais")


def test_ca_designe_la_conversation():
    for phrase in DEICTIQUES:
        texte, _cible, designe = _lit(phrase)
        assert (texte, designe) == ("", "conversation"), (phrase, texte, designe)


def test_le_message_precedent_est_retrouve():
    session = {"historique": [
        {"role": "user", "content": "une offre en anglais ?"},
        {"role": "assistant", "content": "Voici l'offre : Project Officer, Cotonou, CDD de 12 mois."},
    ]}
    assert "Project Officer" in main._dernier_a_traduire(session)


def test_un_message_trop_court_ne_compte_pas():
    """« ok » n'est pas un texte à traduire : on remonte au message utile d'avant."""
    session = {"historique": [
        {"role": "user", "content": "Here is the full announcement I received yesterday."},
        {"role": "assistant", "content": "ok"},
    ]}
    assert "announcement" in main._dernier_a_traduire(session)


def test_sans_historique_on_nin_invente_rien():
    assert main._dernier_a_traduire({}) == ""
    assert main._dernier_a_traduire({"historique": []}) == ""


# ── 4. Une pièce désignée se demande, elle ne se devine pas ───────────────────────────
PIECES = ("traduis mon CV en anglais", "traduis-moi cette annonce",
          "peux-tu me traduire cette lettre de motivation en espagnol ?",
          "j'ai besoin d'une traduction de mon diplôme", "comment traduire mon diplôme ?",
          "traduis mon relevé de notes")


def test_une_piece_nest_ni_traduite_au_mot_ni_remplacee():
    for phrase in PIECES:
        texte, _c, designe = _lit(phrase)
        assert (texte, designe) == ("", "piece"), (phrase, texte, designe)


# ── Ce qui ne doit PAS partir en traduction ───────────────────────────────────────────
def test_une_phrase_qui_commence_par_mets_nest_pas_une_demande():
    """Sans verbe de traduction ni langue cible, on ne rabote rien : le texte à traduire
    peut parfaitement commencer par « Mets… »."""
    assert main._lecture_demande_traduction("Mets du sel dans la soupe")[0] == "Mets du sel dans la soupe"


def test_un_pdf_trop_lourd_va_a_la_compression():
    assert _route("mon pdf est trop lourd").startswith("/compress")


def test_la_commande_doublee_ne_se_traduit_pas_elle_meme():
    assert main._lecture_demande_traduction("/traduire Hello world")[0] == "Hello world"


# ── La coupe des textes longs est ANNONCÉE ────────────────────────────────────────────
def test_la_coupe_dun_texte_long_ne_tombe_pas_au_milieu_dun_mot():
    long = ("The successful candidate will be responsible for monitoring and evaluation. " * 60)
    coupe = main._coupe_lisible(long, main.TRAD_MAX_CARACTERES)
    assert len(coupe) <= main.TRAD_MAX_CARACTERES
    assert long.startswith(coupe[:40])
    assert not coupe.endswith("respons"), "coupe en plein mot"


# ══════════════════════════════════════════════════════════════════════════════════════
# LA MÊME FAMILLE, trouvée par grep le 18/12/2026 : le routeur jetait aussi le CHIFFRE.
# « Il faut le mettre à 500 ko » compressait vers 2 Mo (le défaut) — le site refusait de
# nouveau le fichier, et la personne en concluait que l'outil ne marche pas.
# ══════════════════════════════════════════════════════════════════════════════════════

def test_la_taille_visee_voyage_avec_la_commande():
    attendu = {
        "mon pdf est trop lourd, il faut le mettre à 500 ko": "/compresser 500",
        "réduis mon pdf à 2 Mo": "/compresser 2000",
        "allège ce document sous 1 Mo": "/compresser 1000",
        "mon cv pèse 8 Mo, le site veut moins de 2 Mo": "/compresser 2000",
    }
    rates = {p: _route(p) for p, a in attendu.items() if _route(p) != a}
    assert not rates, rates


def test_un_poids_actuel_nest_pas_une_cible():
    """« mon pdf fait 8 Mo » dit où on EST. Compresser vers 8 Mo ne ferait rien."""
    assert intentions._poids_cible_ko("mon pdf fait 8 Mo") == ""
    assert intentions._poids_cible_ko("il pèse 3 Mo") == ""


def test_les_pages_demandees_voyagent_aussi():
    assert _route("découpe les pages 2-5") == "/decouper 2-5"
    assert _route("je veux garder les pages 1 à 3 de ce pdf") == "/decouper 1-3"
    assert _route("garde les pages 1-3,7 du document") == "/decouper 1-3,7"


def test_les_conjugaisons_courantes_sont_reconnues():
    """« trop lourde » au féminin, « garde » sans -r, « réduis » sans -re : trois formes
    que les motifs ne couvraient pas, pour trois outils qui existaient déjà."""
    assert _route("mon image est trop lourde") == "/compresserimage"
    assert _route("le site refuse mon fichier").startswith("/compress")
    assert _route("le site n'accepte pas mon pdf").startswith("/compress")


def test_on_ne_compresse_pas_ce_qui_est_trop_LONG():
    """Un CV « trop long » est un problème de CONTENU, pas de poids. Le confondre, c'est
    renvoyer un outil PDF à quelqu'un qui demandait quoi couper."""
    for phrase in ("mon cv est trop long", "raccourcis mon cv", "je dois réduire mon cv à une page"):
        assert not _route(phrase).startswith("/compress"), phrase


def test_une_candidature_refusee_nest_pas_un_fichier_refuse():
    assert not _route("le site refuse ma candidature").startswith("/compress")
