"""« Cette annonce, c'est vrai ? » (v5.14). Les fausses annonces sont inventées d'après des alertes publiques (UNICEF, PAM au Bénin, CNIN) ; les honnêtes reprennent
la tournure de vraies annonces qui avaient trompé une première version."""
import asyncio
import os
import pathlib
import sys
import time
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import doute
import main

JOUR = date(2026, 12, 27)

FAUSSES = {
    "frais et fausse adresse": ("RECRUTEMENT UNICEF BÉNIN 2027\nL'UNICEF recrute 250 agents de terrain.\nEnvoyez votre CV à unicef.benin.exemple@gmail.com\nFrais de dossier : 15.000 FCFA par Mobile Money",
                                ("15.000 FCFA", "gmail.com", "unicef.org")),
    "caution": ("Une grande entreprise de la place recrute 20 hôtesses. Une caution de 10 000 FCFA est demandée pour la tenue. CV sur WhatsApp : 01 00 00 00 00", ("caution de 10 000", "qui recrute")),
    "caution remboursable": ("Recrutement de 50 agents de sécurité. Chaque candidat verse une caution remboursable de 25 000 F avant la formation.", ("caution remboursable",)),
    "visa garanti": ("Offre d'emploi au Canada : ouvriers agricoles, visa garanti, logement offert. Contactez l'agence sur WhatsApp +229 01 00 00 00 00.", ("visa garanti",)),
    "tâches payées": ("Travaillez depuis votre téléphone : gagnez 15 000 F par jour en aimant des vidéos YouTube. Contact WhatsApp +229 01 00 00 00 00", ("CNIN",)),
    "site imitateur": ("Le PAM recrute des agents vérificateurs de vivres pour les cantines scolaires. Postulez ici : https://pam-recrutement.com/benin avant dimanche.", ("pam-recrutement.com", "wfp.org")),
    "vrai nom devant un autre": ("UNICEF is hiring 30 field officers, apply now: https://unicef.org.emploi-afrique.site/form before Friday, send your CV.", ("unicef.org.emploi-afrique.site",)),
    "code secret": ("Recrutement d'agents commerciaux : envoyez votre CV et le code secret de votre compte momo pour valider votre inscription au poste.", ("code ou tes coordonnées",)),
    "bourse payante": ("Bourse d'études au Canada entièrement financée 2027. Admission directe. Frais de traitement : 50 euros par Western Union.", ("L'un contredit l'autre",)),
    "investir": ("Investissez 20 000 F et gagnez 5 000 F par jour. Parrainez vos amis, commission de 10 %. Offre valable aujourd'hui, contact WhatsApp", ("Ce n'est pas un emploi",)),
    "gras de WhatsApp": ("𝗥𝗲𝗰𝗿𝘂𝘁𝗲𝗺𝗲𝗻𝘁 de 40 caissières à Cotonou. 𝗙𝗿𝗮𝗶𝘀 𝗱𝗲 𝗱𝗼𝘀𝘀𝗶𝗲𝗿 : 5 000 FCFA à déposer avec le CV avant vendredi.", ("demande de l'argent",)),
}

HONNETES = (
    "Le cabinet Exemple Conseil recrute un comptable à Cotonou. CV, lettre et copie de la CNI à recrutement@exemple-conseil.com avant le 15 janvier 2027. NB : aucuns frais de dossier ne sont demandés.",
    "UNICEF is hiring a Programme Officer in Cotonou. Apply at https://jobs.unicef.org/job/123 before 20 January 2027. UNICEF does not charge a fee at any stage of its recruitment process.",
    "Bursary 2027. The bursary may cover:\n- tuition fees, registration fees, textbooks\n- accommodation\nSend your CV and application before 15 January 2027.",
    "Concours de recrutement de 120 préposés des douanes. Frais d'inscription de 5 000 FCFA à payer au Trésor public contre quittance. Dossier au ministère.",
    "L'ONG Exemple recrute un superviseur pour un projet financé par l'UNICEF à Parakou. Candidature par mail : ong.exemple@gmail.com avant le 20 janvier 2027.",
    "Chargé de clientèle recruté par un opérateur. Missions : vendre les services de mobile money et de transfert, ouvrir les comptes. CV à rh@operateur-exemple.com avant le 15 janvier 2027.",
    "Agent marketing : promouvoir nos produits sur WhatsApp et Instagram, suivre les pages, répondre aux clients. Poste à Cotonou, CV à rh@exemple-commerce.com, salaire 120 000 FCFA par mois.",
    "Programme officer. The organisation is an equal opportunity employer. Visa sponsorship is not guaranteed. Send your application and CV before 15 January 2027.",
    "Nous versons une indemnité de 50 000 FCFA par mois au stagiaire. Stage en communication à Cotonou, candidature avant le 15 janvier 2027.",
)


def _lance(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _sans_reseau(monkeypatch):
    dits = []

    async def _muet(session, msg, *a, **k):
        dits.append(msg)
        return True

    async def _aucun(*a, **k):
        return ""
    monkeypatch.setattr(main, "deliver_text", _muet)
    monkeypatch.setattr(main, "_site_depose_le", _aucun)
    return dits


def _session(uid="u-doute"):
    return {"user_id": uid, "channel": "whatsapp", "chat_id": uid, "etape": "ACTIF", "profil": {}, "historique": [], "onboarding_complete": True}


# ── Ce qui cloche ──

@pytest.mark.parametrize("nom", FAUSSES)
def test_une_fausse_annonce_est_arretee_avec_ses_propres_mots(nom):
    texte, attendus = FAUSSES[nom]
    lu = doute.lire(texte, JOUR)
    msg = doute.reponse(lu, JOUR)
    assert lu["graves"], nom
    assert msg.startswith("🛑 *N'envoie rien et ne paie rien"), msg
    assert all(a in msg for a in attendus), msg
    assert doute.previent(texte, lu), "on prévient même si elle n'a rien demandé"


@pytest.mark.parametrize("texte", HONNETES)
def test_une_annonce_honnete_nest_jamais_arretee(texte):
    """Mesuré le 01/01/2027 sur 1 384 vraies annonces : aucune arrêtée. L'alerte perd tout le jour où elle accuse une entreprise sérieuse."""
    assert not doute.lire(texte, JOUR)["graves"]


def test_gmail_ne_condamne_pas_une_petite_structure():
    lu = doute.lire("La boulangerie du quartier recrute un livreur avec permis A. Écrire à boulangerie.exemple@gmail.com", JOUR)
    assert not lu["graves"] and "honnêtes" in lu["a_voir"][0]
    assert "ne veut pas dire que l'annonce est fausse" in doute.reponse(lu, JOUR)


def test_ne_rien_trouver_nest_pas_une_preuve():
    assert "Ce n'est pas une preuve" in doute.reponse(doute.lire(HONNETES[0], JOUR), JOUR)


def test_une_date_passee_se_dit():
    lu = doute.lire("Recrutement d'un comptable à Cotonou. Date limite : 12 décembre 2026. CV à rh@exemple-conseil.com", JOUR)
    assert any("12 décembre 2026" in x for x in lu["a_voir"])


def test_le_vrai_site_rassure_et_le_detour_ne_trompe_pas():
    assert "jobs.unicef.org" in doute.lire(HONNETES[1], JOUR)["bons"][0]
    for faux in ("https://unicef.org@exemple-emploi.site/x", "https://unicef-recrutement.com", "https://www.undp-jobs.org/benin"):
        assert not any("bien celle" in x for x in doute.lire(f"UNICEF recrute. Postuler : {faux}", JOUR)["bons"]), faux
    assert not doute._imite("unicef.fr") and not doute._imite("unjobs.org") and not doute._imite("benin.campusfrance.org")


@pytest.mark.parametrize("site, attendu", [("jobs.exemple.co.ke", "exemple.co.ke"), ("www.exemple.com", "exemple.com"), ("a.b.gouv.bj", "b.gouv.bj"), ("exemple.bj", "exemple.bj")])
def test_le_nom_depose(site, attendu):
    assert doute._domaine(site.removeprefix("www.")) == attendu


def test_lage_du_site_se_dit_dans_les_deux_sens():
    lu = doute.lire("Recrutement d'un comptable. Postuler sur https://www.exemple-emplois.com/offre", JOUR)
    assert lu["site"] == "exemple-emplois.com"
    assert "récent" in doute.reponse(lu, JOUR, "2026-12-01") and "1er décembre 2026" in doute.reponse(lu, JOUR, "2026-12-01")
    assert "déposé depuis 2009" in doute.reponse(lu, JOUR, "2009-05-04")
    assert "déposé" not in doute.reponse(lu, JOUR, "2025-05-04"), "ni neuf ni ancien : rien à en dire"
    assert doute.depose_le({"events": [{"eventAction": "expiration", "eventDate": "2030-01-01"}, {"eventAction": "registration", "eventDate": "2009-05-04T00:00:00Z"}]}) == "2009-05-04"
    assert doute.depose_le({"events": None}) == doute.depose_le(None) == doute.depose_le({"events": [{"eventAction": "registration", "eventDate": "hier"}]}) == ""
    assert doute.registre("exemple.com/../x") == doute.registre("") == ""


def test_un_texte_fabrique_ne_fait_pas_attendre():
    """Huit mille chiffres, ou mille adresses : une expression mal bornée y passe des minutes."""
    debut = time.time()
    for mal in ("1 " * 4000, "frais " + "1." * 4000, "a." * 4000 + "com", "https://" + "a-" * 4000, "gagnez " * 1200, "x@" + "a." * 3900, "envoyer " * 1000):
        doute.lire(mal, JOUR), doute.demande(mal), doute.est_une_annonce(mal)
    assert time.time() - debut < 4


# ── La personne doute ──

@pytest.mark.parametrize("dit, attendu", [
    ("cette annonce est vraie ?", "cette"), ("Est-ce que cette offre est fiable", "cette"), ("on m'a envoyé une offre, c'est sérieux ?", "cette"), ("verifie cette annonce stp", "cette"),
    ("c'est une fausse offre ?", "cette"), ("j'ai un doute sur ce recrutement", "cette"), ("le lien me paraît louche", "cette"), ("c'est une arnaque ?", "ça"), ("C'est vrai ça ?", "ça"),
    ("vrai ou faux ?", "ça"), ("arnaque ?", "ça"),
    ("je cherche une offre sérieuse à Cotonou", ""), ("vos offres sont fiables ?", ""), ("NexMove c'est sérieux ?", ""), ("tu as un emploi pour moi ?", ""),
    ("c'est vrai que je n'ai pas encore mon diplôme", ""), ("je veux un vrai travail", ""), ("merci, c'est vrai", ""), ("/verifier", ""),
])
def test_entendre_le_doute(dit, attendu):
    assert doute.demande(dit) == attendu


def test_sans_annonce_le_bot_la_demande_puis_lit_le_message_suivant():
    s = _session()
    msg, s = _lance(main.process_text_message(s, "on m'a envoyé une offre, c'est sérieux ?"))
    assert msg == doute.DEMANDER and s["doute_attendu"]
    msg, s = _lance(main.process_text_message(s, FAUSSES["visa garanti"][0]))
    assert msg.startswith("🛑") and "doute_attendu" not in s


def test_le_doute_porte_sur_lannonce_collee_juste_avant():
    s = _session()
    s["historique"] = [{"role": "user", "content": HONNETES[0]}, {"role": "assistant", "content": "Je l'ai lue."}]
    msg, _ = _lance(main.process_text_message(s, "c'est vrai ?"))
    assert "Ce n'est pas une preuve" in msg


def test_cest_une_arnaque_sans_annonce_reste_une_question_sur_nous(monkeypatch):
    """« C'est une arnaque ? » au premier message parle de NexMove : on ne réclame pas une annonce."""
    assert main._annonce_a_verifier(_session(), "c'est une arnaque ?") is None
    assert main._annonce_a_verifier(_session(), "vos offres sont fiables ?") is None


def test_ce_qui_ne_regarde_pas_le_doute_passe_a_la_suite():
    s = _session()
    assert main._annonce_a_verifier(s, "j'ai payé 50 000 F pour cette offre et depuis plus de nouvelles") is None, "elle a déjà perdu son argent"
    assert main._annonce_a_verifier(s, "ce stage à l'OMPI « WIPO Internship Programme », c'est vrai ?") is None, "un programme nommé : sa page officielle répond"
    assert main._annonce_a_verifier(s, HONNETES[0]) is None, "une annonce sans rien de grave garde son analyse"
    s["doute_attendu"] = "2020-01-01T00:00:00+00:00"
    assert main._annonce_a_verifier(s, HONNETES[0]) is None, "la demande d'hier est oubliée"


def test_la_commande():
    msg, s = _lance(main.process_text_message(_session(), "/verifier"))
    assert msg == doute.DEMANDER
    msg, _ = _lance(main.process_text_message(s, "/verifier " + FAUSSES["caution"][0]))
    assert msg.startswith("🛑")


def test_un_recruteur_qui_depose_son_offre_nest_pas_interrompu():
    s = {**_session(), "etape": "RECRUIT", "recruit_data": {}}
    etat = main.rt.Etat.depuis_session(s, FAUSSES["caution"][0], admin=False)
    assert not next(e for e in main.rt.CHAINE if e.nom == "doute").garde(etat)


# ── Un lien, une photo ──

def test_une_page_qui_ne_souvre_pas_ne_rassure_personne(monkeypatch):
    async def _ferme(url, **k):
        return {"ok": False, "reason": "injoignable"}
    monkeypatch.setattr(main, "fetch_url_text", _ferme)
    msg, s = _lance(main.process_text_message(_session(), "https://exemple-emplois.com/offre/12 cette offre est vraie ?"))
    assert msg.startswith("😕") and "rien d'anormal" not in msg and s["doute_attendu"]


def test_facebook_ne_souvre_pas(monkeypatch, _sans_reseau):
    async def _jamais(url, **k):
        raise AssertionError("les pages Facebook ne se lisent pas")
    monkeypatch.setattr(main, "fetch_url_text", _jamais)
    msg, _ = _lance(main.process_text_message(_session(), "cette annonce est vraie ? https://www.facebook.com/groups/1/posts/2"))
    assert msg.startswith("😕") and not _sans_reseau


def test_la_page_du_lien_est_lue(monkeypatch):
    async def _page(url, **k):
        return {"ok": True, "url": url, "title": "Recrutement de 30 agents", "text": "Dossier à envoyer avant vendredi. Frais de dossier : 10 000 FCFA."}
    monkeypatch.setattr(main, "fetch_url_text", _page)
    msg, _ = _lance(main.process_text_message(_session(), "c'est sérieux ? https://exemple-emplois.com/offre/12"))
    assert msg.startswith("🛑") and "10 000 FCFA" in msg


@pytest.mark.parametrize("texte, legende, attendu", [
    (FAUSSES["caution"][0], "je peux postuler ?", "🛑"),               # elle ne doute pas : on la prévient quand même
    (HONNETES[0], "cette annonce est vraie ?", "👀"),
])
def test_une_photo_dannonce_dit_ce_qui_cloche_avant_les_chances(monkeypatch, _sans_reseau, texte, legende, attendu):
    """Avant, l'affiche qui réclame une caution recevait « tu sembles éligible »."""
    async def _jamais(*a, **k):
        raise AssertionError("l'analyse des chances ne doit pas passer devant")
    monkeypatch.setattr(main, "_analyze_opportunity_text", _jamais)

    async def _vision(*a, **k):
        return ""
    monkeypatch.setattr(main, "extract_text_vision", _vision)
    assert _lance(main._pas_un_cv(_session(), {}, b"x", "affiche.jpg", "image", texte, legende))
    assert _sans_reseau[-1].startswith(attendu)


def test_lanalyse_ordinaire_porte_ce_qui_cloche():
    assert "ne paie rien" in doute.encart(doute.lire(FAUSSES["caution"][0], JOUR))
    assert doute.encart(doute.lire(HONNETES[0], JOUR)) == ""
    assert doute.encart(doute.lire("La boulangerie recrute un livreur : boulangerie.exemple@gmail.com", JOUR)) == "", "un seul détail ne mérite pas d'alerte"


def test_la_meme_offre_chez_nous_se_retrouve(monkeypatch):
    async def _offres():
        return [{"id": "abcdef012345", "titre": "Comptable principal", "organisme": "Exemple Conseil", "source": "exemple-conseil.com"}]
    monkeypatch.setattr(main, "_offres_publiques", _offres)
    vu = _lance(main._au_meme_titre("Exemple Conseil recrute : COMPTABLE PRINCIPAL (H/F) à Cotonou"))
    assert vu["url"].endswith("/o/abcdef012345")
    assert "Compare les contacts" in doute.reponse(doute.lire(HONNETES[0], JOUR), JOUR, chez_nous=vu)
    assert _lance(main._au_meme_titre("Une autre maison recrute un comptable principal")) is None


def test_le_registre_ne_recoit_que_le_nom_du_site(monkeypatch):
    vus = []

    class _Reponse:
        status_code = 200

        def json(self):
            return {"events": [{"eventAction": "registration", "eventDate": "2026-10-12T00:00:00Z"}]}

    class _Client:
        async def get(self, url, **k):
            vus.append((url, k["headers"]["User-Agent"]))
            return _Reponse()
    monkeypatch.undo()
    monkeypatch.setattr(main, "http", lambda: _Client())
    for _ in range(2):
        assert _lance(main._site_depose_le("exemple-registre.com")) == "2026-10-12"
    assert vus == [("https://rdap.org/domain/exemple-registre.com", "Mozilla/5.0 (compatible; client)")], "demandé une fois, puis gardé"


def test_ladministrateur_voit_combien_dannonces_ont_ete_verifiees(monkeypatch):
    _lance(main._avis_sur_lannonce(_session(), FAUSSES["caution"][0]))
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    msg, _ = _lance(main._cmd_stats(_session("u-admin-doute"), "/stats", "/stats", "2026-12-27T00:00:00+00:00"))
    assert "Annonces vérifiées" in msg and "signe grave" in msg
