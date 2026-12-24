"""Un lien est toujours lu, et une formation proposée existe vraiment.

Deux constats des 7 et 8 décembre 2026, le bot tournant en v4.27 en production.

1. LE LIEN AVALÉ PAR UNE QUESTION EN ATTENTE. Le bot venait de demander « quel pays ? ».
   Le Propriétaire répond en collant `https://fr.millionmakers.com/jobs/jobs-in-greece/`.
   Le lien n'est jamais ouvert : il est consommé comme réponse à la question, et le conseiller
   écrit « Je ne peux pas consulter directement le lien ». C'est faux, NexMove lit les pages.
   Un lien n'est la réponse à aucune question : c'est une page à lire.

2. DES FORMATIONS INVENTÉES AU NOM D'UN VRAI ORGANISME. À « des formations gratuites à l'AUF
   et de l'ONU », le bot a listé un « MOOC Les fondamentaux du management public — AUF,
   plateforme FUN-MOOC » et un « MOOC Digital Skills for Public Administrators — AUF,
   partenariat Coursera ». Le contrôle des liens ne pouvait rien voir : auf.org et fun-mooc.fr
   sont des domaines officiels, donc le lien ramené à la racine passait, et le titre inventé
   passait avec lui. On vérifie désormais le TITRE contre les sources, pas seulement le lien.
"""
import asyncio
import os
import pathlib
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main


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

    async def _audit(session, url):
        return "AUDIT " + url, session
    monkeypatch.setattr(main, "audit_opportunity_link", _audit)


def _sess(**extra):
    s = {"user_id": "u", "channel": "whatsapp", "chat_id": "u", "etape": "ACTIF",
         "onboarding_complete": True, "profil": {}, "historique": []}
    s.update(extra)
    return s


LIEN = "https://fr.millionmakers.com/jobs/jobs-in-greece/"


# ── 1. Aucun état en attente n'avale un lien ──

@pytest.mark.parametrize("etat", [
    {},
    {"awaiting_domain": True},
    {"clarify_pending": {"champ": "pays_cibles"}},
    {"etape": "CONFIRMATION"},
    {"etape": "ATTENTE_CV", "onboarding_complete": False},
    {"reconv_pending": True},
    {"last_link_cible": "Une autre offre"},
])
def test_le_lien_est_toujours_lu(etat):
    msg, _ = _run(main.process_text_message(_sess(**etat), LIEN))
    assert msg.startswith("AUDIT "), f"état {list(etat) or 'aucun'} : {msg[:80]}"


@pytest.mark.parametrize("etat", [
    {"etape": "CVBUILD", "cvbuild_step": 0}, {"etape": "CVBUILD", "cvbuild_step": 1}, {"sim_mode": True},
    {"etape": "RECRUIT", "recruit_step": 0}, {"etape": "RECRUIT", "recruit_step": 1}])
def test_trois_flux_gardent_la_main(etat):
    """Création de CV, simulation d'entretien, dépôt d'offre : on y attend autre chose."""
    msg, _ = _run(main.process_text_message(_sess(**etat), LIEN))
    assert not msg.startswith("AUDIT ")


@pytest.mark.parametrize("reste", [{"cvbuild_step": 3}, {"recruit_step": 2}])
def test_un_questionnaire_abandonne_ne_bloque_plus_rien(reste):
    """Le numéro de question survit à l'abandon. Il suffisait à faire croire le questionnaire
    ouvert : plus aucun lien n'était lu, et plus aucune suite comprise (v4.74)."""
    msg, _ = _run(main.process_text_message(_sess(etape="ACTIF", **reste), LIEN))
    assert msg.startswith("AUDIT ")


def test_le_lien_est_memorise_pour_les_questions_de_suite():
    s = _sess()
    _run(main.process_text_message(s, LIEN))
    assert s.get("last_link_url") == LIEN


# ── 2. Une formation proposée doit être dans les sources ──

SOURCES = main._fold_txt(
    "UNITAR Climate Change From Science to Action https://unitar.org/cc | "
    "UN e-Learning Sustainable Development Goals Introduction | cours gratuits en ligne")
URLS = {"https://unitar.org/cc"}


@pytest.mark.parametrize("titre,url", [
    ("UNITAR – Climate Change: From Science to Action", "https://unitar.org/cc"),
    ("UN e-Learning: Sustainable Development Goals – Introduction", ""),
])
def test_une_formation_vue_dans_les_sources_est_gardee(titre, url):
    assert main._formation_ancree({"titre": titre, "url": url}, SOURCES, URLS)


@pytest.mark.parametrize("titre,url", [
    ("MOOC Les fondamentaux du management public", "https://fun-mooc.fr"),
    ("Digital Skills for Public Administrators", "https://coursera.org"),
    ("Certification Avancée en Leadership Humanitaire", "https://auf.org"),
])
def test_une_formation_absente_des_sources_est_ecartee(titre, url):
    """Un organisme réel et un domaine officiel ne rendent pas un cours réel."""
    assert not main._formation_ancree({"titre": titre, "url": url}, SOURCES, URLS)


def test_un_titre_sans_mot_distinctif_est_ecarte():
    """« Formation en ligne gratuite » ne prouve rien : tous ses mots sont trop communs."""
    assert not main._formation_ancree({"titre": "Formation en ligne gratuite", "url": ""}, SOURCES, URLS)
