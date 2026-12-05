"""La confirmation de profil ne doit pas tourner en rond.

Constat du 5 décembre 2026, trois jours avant le lancement. Le Propriétaire envoie DEUX liens
différents au bot et reçoit DEUX FOIS, mot pour mot, le même « Récapitulatif de ton profil de
recherche » avec les boutons Oui / Recommencer. Un lien collé n'est pas une réponse à « Oui ou
Non », et répéter le même pavé donne l'impression d'un bot cassé.

Deux sorties sont posées ici :
1. un lien quitte la confirmation — le message est traité pour ce qu'il est ;
2. au troisième passage sans réponse claire, on arrête de redemander et on avance.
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

    async def _pas_d_edition(session, t):
        return ""
    monkeypatch.setattr(main, "_nl_profile_edit", _pas_d_edition)


def _sess(uid="u-confirm"):
    return {"user_id": uid, "channel": "telegram", "chat_id": uid, "etape": "CONFIRMATION",
            "profil": {"preferences": {"objectif": "études", "pays_cibles": "Canada"}},
            "historique": []}


def test_un_lien_colle_ne_relance_pas_le_recapitulatif():
    s = _sess()
    msg, s = _run(main.process_text_message(s, "https://app.icopedia.org/tenders?utm_source=tiktok"))
    assert "Récapitulatif de ton profil" not in msg
    assert s["etape"] != "CONFIRMATION"


def test_deux_liens_differents_ne_donnent_pas_deux_fois_la_meme_reponse():
    s = _sess()
    m1, s = _run(main.process_text_message(s, "https://app.icopedia.org/tenders"))
    m2, s = _run(main.process_text_message(s, "https://app.icopedia.org/"))
    assert not (m1 == m2 and "Récapitulatif de ton profil" in m1)


def test_au_troisieme_passage_on_avance_au_lieu_de_redemander():
    s = _sess()
    vus = []
    for phrase in ("au Bénin", "hmm", "bon"):
        m, s = _run(main.process_text_message(s, phrase))
        vus.append(m)
    assert "Récapitulatif de ton profil" in vus[0]
    assert "Récapitulatif de ton profil" not in vus[2]
    assert "on avance" in vus[2]
    assert s["etape"] == "ACTIF"


def test_oui_fonctionne_toujours(monkeypatch):
    """La sortie de secours ne doit pas casser le chemin normal."""
    async def _rien(*a, **k):
        return {"opportunites": []}
    monkeypatch.setattr(main, "run_osint", _rien)
    s = _sess()
    _, s = _run(main.process_text_message(s, "oui"))
    assert s["etape"] == "ACTIF" and s.get("onboarding_complete")


# ── Un réseau social n'est pas une source de bannière ──
# Le cron a proposé une « bourse d'études en Algérie » dont le lien était un post Facebook.

@pytest.mark.parametrize("url", [
    "https://www.facebook.com/61552493176618/posts/-bourses-algerie/122300422782083105",
    "https://m.facebook.com/page/posts/1",
    "https://t.me/un_canal/42",
    "https://www.linkedin.com/posts/quelquun_bourse-activity-123",
    "https://www.tiktok.com/@compte/video/1",
])
def test_une_source_sociale_est_refusee(url):
    assert main._banniere_hote_refuse(url)


@pytest.mark.parametrize("url", [
    "https://www.campusfrance.org/fr/bourses",
    "https://etudiant.gouv.fr/fr",
    "https://www.turkiyeburslari.gov.tr/",
])
def test_une_source_officielle_passe(url):
    assert not main._banniere_hote_refuse(url)
