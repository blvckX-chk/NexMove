"""Une annonce collée dans la conversation passe au crible avant d'être commentée.

Constat du 2 décembre 2026. Le Propriétaire colle dans le bot une annonce de « certification
en leadership » présentée comme **entièrement financée**, qui exige des **frais de candidature**,
relayée par un site d'annonces. Le bot répond : « Ça a l'air d'une belle opportunité ».

C'est le pire endroit où se tromper : la campagne de décembre promet justement « un visa ne
s'achète pas ». Quelqu'un qui colle cette annonce après avoir lu l'affiche et reçoit un
encouragement perd confiance dans les deux.

`detecte_arnaque` ne pouvait pas le voir : elle écoute un RÉCIT (« on me demande de l'argent »),
pas une ANNONCE. Ces tests verrouillent le second filet.
"""
import asyncio
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402
import orientation as ori  # noqa: E402

ANNONCE = """🇺🇸 Certification en Leadership des Jeunes aux États-Unis 2027 (sans IELTS ni TOEFL)
Dates du programme : du 9 au 12 juin 2027
Durée : 4 jours · Lieu : États-Unis d'Amérique
Lien officiel : https://scholarshipscorner.website/youth-leadership-certification-usa-2027/
Catégories de participation : Entièrement financée (Fully Funded) · Partiellement financée ·
Lettre d'invitation disponible · Admission directe
À noter : Des frais de candidature sont exigés pour postuler à ce programme.
Organisateur : le programme est organisé de manière indépendante par Global Business Symposium.
Aucun test IELTS ou TOEFL n'est requis pour candidater."""


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture(autouse=True)
def _mute(monkeypatch):
    async def _noop(*a, **k):
        return True
    monkeypatch.setattr(main, "send_message", _noop)
    monkeypatch.setattr(main, "_alert_admin", _noop)


def _sess(uid="u-offre"):
    return {"user_id": uid, "channel": "telegram", "chat_id": uid,
            "etape": "ACTIF", "profil": {}, "historique": []}


# ── 1. Reconnaître une annonce ──

def test_une_annonce_entiere_est_reconnue():
    assert ori.ressemble_a_une_offre(ANNONCE)


@pytest.mark.parametrize("phrase", [
    "je cherche une bourse pour le Canada",
    "salut, tu peux m'aider à trouver un stage ?",
    "mon CV est en pièce jointe, dis-moi ce qui ne va pas",
])
def test_une_phrase_de_conversation_n_est_pas_une_annonce(phrase):
    """Sinon chaque question sur les bourses déclencherait une mise en garde : au bout de
    trois fois, plus personne ne la lit."""
    assert not ori.ressemble_a_une_offre(phrase)


# ── 2. Ce qu'on relève ──

def test_frais_de_candidature_sur_un_programme_dit_entierement_finance():
    c = " ".join(ori.analyse_offre(ANNONCE))
    assert "entièrement financé" in c and "frais" in c


def test_promesse_de_resultat_relevee():
    assert any("garantir" in x for x in ori.analyse_offre(ANNONCE))


def test_le_lien_d_un_agregateur_est_signale_comme_tel():
    assert any("scholarshipscorner.website" in x for x in ori.analyse_offre(ANNONCE))


def test_une_source_officielle_n_est_pas_signalee():
    """Une université ou un État qui facture des frais de dossier, c'est normal : on le dit,
    mais on n'accuse pas le lien."""
    texte = ANNONCE.replace("https://scholarshipscorner.website/youth-leadership-certification-usa-2027/",
                            "https://www.campusfrance.org/fr/programme")
    assert not any("relaie des annonces" in x for x in ori.analyse_offre(texte))


def test_mobile_money_est_releve():
    t = ANNONCE + "\nLe paiement se fait par Mobile Money au numéro du responsable."
    assert any("Mobile Money" in x for x in ori.analyse_offre(t))


# ── 3. Le bot répond la vérification, pas un encouragement ──

def test_le_bot_verifie_avant_de_commenter():
    msg, s = _run(main.process_text_message(_sess(), ANNONCE))
    assert "Avant d'aller plus loin" in msg
    assert "ne te demandent jamais d'argent" in msg
    # On ne condamne pas l'offre : on demande de vérifier.
    assert "Ça ne veut pas dire que l'offre est fausse" in msg


def test_la_mise_en_garde_ne_promet_pas_une_recherche_qu_on_ne_fait_pas():
    """Défaut jumeau du même jour : « Je vais faire une recherche sur ces pays » — jamais faite."""
    msg, _ = _run(main.process_text_message(_sess(), ANNONCE))
    for promesse in ("je vais chercher", "je vais faire une recherche", "je reviens vers toi"):
        assert promesse not in msg.lower()


# ── 4. Le contexte ne déborde pas ──

def test_une_commande_ne_nourrit_pas_le_profil_de_recherche():
    """Les pays d'un `/banniere rafraichir Canada, Luxembourg, Brésil` sont devenus les « pays
    cibles » du profil. Une phrase dite à l'outil n'est pas une préférence personnelle."""
    s = _sess()
    s["historique"] = [
        {"role": "user", "content": "/banniere rafraichir Canada, Luxembourg, Brésil"},
        {"role": "assistant", "content": "🎏 Recherche faite sur Canada, Luxembourg, Brésil."},
        {"role": "user", "content": "je veux travailler dans la cybersécurité"},
    ]
    propre = main._recent_dialogue(s, 5, sans_commandes=True)
    assert "Luxembourg" not in propre and "/banniere" not in propre
    assert "cybersécurité" in propre
    # Sans l'option, le dialogue brut reste inchangé (le reste du bot s'en sert pour le fil).
    assert "Luxembourg" in main._recent_dialogue(s, 5)
