"""L'e-mail et le téléphone d'un CV ne partent plus aux modèles d'IA, et le site dit ce qui part (v4.86)."""
import asyncio
import importlib
import json
import os
import pathlib
import re
import sys
import time

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import llm
from coordonnees import Masque

main = importlib.import_module("main")

MAIL, TEL = "marie.dupont@exemple.org", "+229 01 97 00 00 00"
CV = (f"Marie Dupont\nInfirmière\n{MAIL} | {TEL}\nCotonou, Bénin\n\nExpérience\n"
      "2019-2024 : infirmière, hôpital de zone. Triage, soins d'urgence.\n"
      "Formation\n2018 : Licence en soins infirmiers\n\nRéférences\nchef.service@hopital.example, +229 95 11 22 33\n")


@pytest.mark.parametrize("ecrit", [
    "+229 01 97 00 00 00", "+22997000000", "00229 97 00 00 00", "Tél : 97000000", "97 00 00 00", "97000000",
    "01 97 00 00 00", "0197000000", "Phone (229) 97 00 00 00", "Tel:(+229)97000000", "+33 6 12 34 56 78",
    "06.12.34.56.78", "WhatsApp 0197000000", "+229\u00a097\u00a000\u00a000\u00a000", "+221 77 000 00 00"])
def test_les_ecritures_courantes_dun_numero(ecrit):
    m = Masque()
    cache = m.cacher(f"Cotonou {ecrit}\nInfirmière")
    assert not re.search(r"[1-9]\d?\D{0,2}\d\d\D{0,2}\d\d", cache.replace("+00000000001", "")), cache
    assert m.rendre(cache) == f"Cotonou {ecrit}\nInfirmière"


@pytest.mark.parametrize("ecrit", [
    "2018-2019 2019-2020", "01/02/2019 - 03/04/2020", "de 2019 à 2021", "budget de 12 000 000 FCFA",
    "25 000 personnes", "03/2019 06/2021", "Licence 3, promotion 2024", "ISO 27001:2022"])
def test_une_date_ou_un_montant_reste_lisible(ecrit):
    """Cacher une date à celui qui doit lire un parcours, c'est lui rendre le CV illisible."""
    assert Masque().cacher(ecrit) == ecrit


def test_le_modele_peut_recrire_le_repere():
    m = Masque()
    m.cacher(f"{MAIL} {TEL}")
    for forme in ("+00000000001", "+00 00 00 00 001", "00000000001", "+000 000 000 01"):
        assert m.rendre(forme) == TEL, forme
    assert m.rendre({"a": ["CONTACT1@exemple.invalid", {"b": 3}]}) == {"a": [MAIL, {"b": 3}]}
    assert m.rendre("contact7@exemple.invalid +00000000042") == " ", "un repère inventé ne s'affiche pas"
    for vrai in ("+229 95 11 22 33", "0151 2345678"):       # onze chiffres commençant par zéro : un numéro allemand
        assert m.rendre(f"appelle le {vrai}") == f"appelle le {vrai}"


def test_un_champ_laisse_vide_est_rempli_mais_pas_avec_celui_dun_autre():
    m = Masque()
    m.cacher(CV)
    assert m.completer({"identite": {"nom": "Marie Dupont", "email": ""}})["identite"] == {
        "nom": "Marie Dupont", "email": MAIL, "telephone": TEL}
    m = Masque()
    m.cacher("Marie Dupont\nInfirmière\nRéférences : chef.service@hopital.example, +229 95 11 22 33")
    assert m.completer({"identite": {"email": "", "telephone": ""}})["identite"] == {"email": "", "telephone": ""}
    m = Masque()
    m.cacher(CV)
    assert m.completer({"est_cv": False, "identite": {}}) == {"est_cv": False, "identite": {}}, "une facture n'est pas un CV"


def test_un_texte_hostile_ne_bloque_pas():
    debut = time.monotonic()
    for texte in ("0 " * 50000, "+" + "1 " * 50000, "a." * 50000, "tél " * 30000, "contact " * 20000, "a" * 99999 + "@"):
        m = Masque()
        m.rendre(m.cacher(texte))
    assert time.monotonic() - debut < 5


@pytest.fixture
def partis(monkeypatch):
    """Tout ce qui part chez un fournisseur, pris au dernier endroit avant le réseau."""
    vus = []
    reponse = {"texte": ""}

    async def _appeler(prov, model, system, user, *a):
        vus.append(system + "\n" + user)
        return reponse["texte"]
    provs = [{"name": n, "key": "k", "model": "m", "model_fast": "m", "api": "openai", "url": "", "max_ctx": 99999}
             for n in ("groq", "cerebras")]
    monkeypatch.setattr(llm, "_appeler", _appeler)
    monkeypatch.setattr(llm, "_LLM_PROVIDERS", provs)
    vus_livres = []

    async def _livrer(session, texte, *a, **k):
        vus_livres.append(texte)
        return True
    monkeypatch.setattr(main, "deliver_text", _livrer)
    return vus, reponse, vus_livres


def _rien_de_prive(vus):
    assert vus, "aucun appel : le test ne prouve rien"
    for v in vus:
        assert MAIL not in v and "97 00 00 00" not in v and "95 11 22 33" not in v, v[-600:]


def test_un_cv_envoye_part_sans_adresse_ni_numero(partis, monkeypatch):
    vus, reponse, _ = partis
    reponse["texte"] = json.dumps({
        "est_cv": True, "identite": {"nom": "Marie Dupont", "email": "contact1@exemple.invalid", "telephone": "+00000000001"},
        "formation": [{"diplome": "Licence", "domaine": "Soins infirmiers", "annee": "2018"}],
        "experience": [{"poste": "Infirmière", "organisation": "Hôpital de zone", "missions": ["Triage"]}],
        "competences": {"techniques": ["Triage"]}, "resume_profil": "Infirmière."})
    monkeypatch.setattr(main, "extract_text_pdf", lambda b: CV)
    s = {"user_id": "coord1", "chat_id": "1", "channel": "telegram", "historique": [], "profil": {}}
    asyncio.run(main.process_cv(s, b"%PDF-coord", filename="cv.pdf"))
    _rien_de_prive(vus)
    assert "Marie Dupont" in vus[0], "le nom part, et le site le dit"
    assert s["profil"]["identite"]["email"] == MAIL and s["profil"]["identite"]["telephone"] == TEL
    assert s["last_doc"]["text"].startswith("Marie Dupont") and MAIL in s["last_doc"]["text"], "chez nous, rien ne change"
    # Une question sur ce CV, plus tard : le texte repart, toujours sans les coordonnées, et la réponse les retrouve.
    vus.clear()
    reponse["texte"] = "Mets contact1@exemple.invalid sous ton nom, puis ton numéro +00000000001, sur une seule ligne."
    rep = asyncio.run(main._answer_doc_followup(s, "comment présenter mes contacts ?"))
    _rien_de_prive(vus)
    assert MAIL in rep and TEL in rep


def test_comment_postuler_signe_avec_les_vraies_coordonnees(partis, monkeypatch):
    vus, reponse, _ = partis
    reponse["texte"] = json.dumps({"mode": "email", "destinataire": "", "objet": "Candidature",
                                   "message": "Bonjour,\nMarie Dupont\ncontact1@exemple.invalid\n+00000000001"})
    monkeypatch.setattr(main, "_quota_or_credit", lambda *a, **k: (True, False, 1))
    s = {"user_id": "coord2", "chat_id": "2", "channel": "telegram", "historique": [], "onboarding_complete": True,
         "cv_parsed": True, "profil": {"identite": {"nom": "Marie Dupont", "email": MAIL, "telephone": TEL},
                                       "formation": [{"diplome": "Licence"}]}}
    msg, _ = asyncio.run(main.process_text_message(s, "/commentpostuler Infirmière à l'hôpital"))
    _rien_de_prive(vus)
    assert MAIL in msg and TEL in msg


def test_ladresse_dun_recruteur_reste_visible(partis):
    """Dans une annonce, une adresse en gmail est ce qui trahit une arnaque : la cacher aveuglerait l'analyse."""
    vus, reponse, _ = partis
    reponse["texte"] = "Prudence : cette adresse est gratuite, une vraie entreprise écrit depuis son domaine."
    s = {"user_id": "coord3", "historique": []}
    main._remember_doc(s, "offre", "Recrutement urgent, écrire à recrutement.exemple@gmail.com", owner="self")
    asyncio.run(main._answer_doc_followup(s, "c'est sérieux ?"))
    assert "recrutement.exemple@gmail.com" in vus[0]


def test_le_site_dit_ce_qui_part_vraiment():
    """Le site promettait « jamais ton identité » alors qu'un CV partait avec nom, e-mail et téléphone."""
    pages = {n: (RACINE / "web" / n).read_text(encoding="utf-8").replace("&nbsp;", " ")
             for n in ("confidentialite.html", "comment-ca-marche.html")}
    for nom, page in pages.items():
        assert not re.search(r"jamais ton identité|pas une personne|sans ton nom|Ni ton nom", page), nom
        assert "avec ton nom" in page and "photo" in page, nom
    assert "messages vocaux" in pages["confidentialite.html"]
