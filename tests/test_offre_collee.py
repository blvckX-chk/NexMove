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
from datetime import date

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import doute
import main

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


async def _rien(*a, **k):
    return ""


def _sess(uid="u-offre"):
    return {"user_id": uid, "channel": "telegram", "chat_id": uid,
            "etape": "ACTIF", "profil": {}, "historique": []}


# ── 1. Reconnaître une annonce ──

def test_une_annonce_entiere_est_reconnue():
    assert doute.est_une_annonce(ANNONCE)


@pytest.mark.parametrize("phrase", [
    "je cherche une bourse pour le Canada",
    "salut, tu peux m'aider à trouver un stage ?",
    "mon CV est en pièce jointe, dis-moi ce qui ne va pas",
    "je voudrais postuler à une bourse de master en France, mon dossier est prêt, mais l'université demande une lettre et la date limite approche",
])
def test_une_phrase_de_conversation_n_est_pas_une_annonce(phrase):
    """Sinon chaque question sur les bourses déclencherait une mise en garde : au bout de trois fois, plus personne ne la lit."""
    assert not doute.est_une_annonce(phrase)


# ── 2. Ce qu'on relève ──

def _releve(texte):
    lu = doute.lire(texte, date(2026, 12, 27))
    return lu["graves"], lu["a_voir"]


def test_frais_de_candidature_sur_un_programme_dit_entierement_finance():
    graves, _ = _releve(ANNONCE)
    assert "entièrement financée" in graves[0] and "Des frais de candidature sont exigés" in graves[0], "on cite l'annonce"


def test_promesse_de_resultat_relevee():
    assert any("garantir" in x for x in _releve(ANNONCE)[1])


def test_le_site_du_lien_est_a_verifier():
    """Avant, tout site inconnu « relayait des annonces », celui de l'employeur compris. On ne le sait pas : on demande de regarder."""
    lu = doute.lire(ANNONCE, date(2026, 12, 27))
    assert "*scholarshipscorner.website* : est-ce bien le site" in doute.reponse(lu, date(2026, 12, 27))


def test_une_source_officielle_n_est_pas_signalee():
    texte = ANNONCE.replace("https://scholarshipscorner.website/youth-leadership-certification-usa-2027/", "https://www.campusfrance.org/fr/programme")
    lu = doute.lire(texte, date(2026, 12, 27))
    assert not lu["site"] or "campusfrance" in lu["site"]
    assert not any("campusfrance" in x for x in lu["graves"] + lu["a_voir"])


def test_mobile_money_est_releve():
    assert any("Mobile Money" in x for x in _releve(ANNONCE + "\nLe paiement se fait par Mobile Money au numéro du responsable.")[0])


# ── 3. Le bot répond la vérification, pas un encouragement ──

def test_le_bot_verifie_avant_de_commenter(monkeypatch):
    monkeypatch.setattr(main, "_site_depose_le", _rien)
    msg, s = _run(main.process_text_message(_sess(), ANNONCE))
    assert "ne paie rien pour l'instant" in msg and "Ce qui cloche" in msg
    assert "guichet officiel" in msg
    assert "est une arnaque" not in msg, "on dit ce qu'on a lu, on ne condamne personne"


def test_la_mise_en_garde_ne_promet_pas_une_recherche_qu_on_ne_fait_pas(monkeypatch):
    """Défaut jumeau du même jour : « Je vais faire une recherche sur ces pays » — jamais faite."""
    monkeypatch.setattr(main, "_site_depose_le", _rien)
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
