"""Un fichier arrive : à qui est-il, qu'en fait-on, et que paie la personne (v4.89).

Cinq défauts relevés le 26/12/2026 en rejouant 45 réceptions : la photo du CV d'une fille remplaçait le profil de
son père ; un crédit partait même quand rien n'était rendu ; une photo illisible partait à l'IA avec un document
vide, qui pouvait revenir en faux profil ; la fin d'un CV de deux pages n'était pas lue ; une photo envoyée sur
Messenger partait dans le vide.
"""
import asyncio
import io
import pathlib
import sys
from datetime import datetime, timedelta, timezone

import pymupdf
import pytest
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "api"))
import lecture_cv
import main

CV = "Marie Dupont. Formation : Licence en gestion, 2023. Expérience : assistante comptable, 2 ans. " * 3


def _pdf(texte):
    d = pymupdf.open()
    d.new_page().insert_textbox((40, 40, 560, 800), texte, fontsize=10)
    return d.tobytes()


def _photo():
    tampon = io.BytesIO()
    Image.new("RGB", (400, 500), "white").save(tampon, "JPEG")
    return tampon.getvalue()


def _profil(**k):
    return {"est_cv": True, "identite": {"nom": "Marie Dupont"}, "formation": [{"diplome": "Licence"}],
            "competences": {"techniques": ["Excel"]}, "preferences": {"mots_cles": ["gestion"]}, **k}


class _Bot:
    def __init__(self, mp):
        self.mp, self.dits, self.demandes = mp, [], []
        self.session = {"user_id": f"recep-{id(self)}", "chat_id": "1", "channel": "whatsapp", "historique": [],
                        "cv_parsed": True, "onboarding_complete": True, "etape": "ACTIF",
                        "profil": {"identite": {"nom": "Paul Essai"}, "preferences": {"objectif": "emploi"}}}
        self.ia, self.vision, self.ocr, self.texte_vision = _profil(), {}, "", ""

        async def _dit(s, t, options=None, with_menu=False, **k):
            self.dits.append(t)
            return True

        async def _consensus(systeme, demande, **k):
            self.demandes.append(demande)
            if isinstance(self.ia, Exception):
                raise self.ia
            return self.ia

        async def _vision(*a, **k):
            return self.vision

        async def _vtexte(*a, **k):
            return self.texte_vision

        async def _groq(*a, **k):
            return "Le CV est clair, ajoute des chiffres."

        async def _rien(*a, **k):
            return None
        for nom, f in dict(deliver_text=_dit, build_profile_consensus=_consensus, analyze_cv_image_vision=_vision,
                           extract_text_vision=_vtexte, extract_text_image=lambda o: self.ocr, call_groq=_groq,
                           _send_typing=_rien, _ocr_available=lambda: True, CV_ANALYSE_RETRY_PAUSE_S=0).items():
            mp.setattr(main, nom, f)

    def __call__(self, octets, nom="cv.pdf", legende=""):
        self.dits.clear()
        asyncio.run(main.process_cv(self.session, octets, nom, caption=legende))
        return "\n".join(self.dits)

    @property
    def nom(self):
        return self.session["profil"]["identite"]["nom"]

    def dit_avant(self, texte, minutes=1):
        quand = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        self.session["historique"].append({"role": "user", "content": texte, "ts": quand.isoformat()})

    def sans_gratuit(self, credits):
        self.session["credits"] = credits
        self.mp.setattr(main, "_quota_check", lambda s, f, l: (False, 0))


@pytest.fixture
def bot(monkeypatch):
    return _Bot(monkeypatch)


# ── À qui est ce CV ? ───────────────────────────────────────────────────────────────────────

def test_la_photo_du_cv_dun_proche_ne_remplace_pas_le_profil(bot):
    bot.vision, bot.texte_vision = _profil(), CV
    rep = bot(_photo(), "cv.jpg", "voici le CV de ma fille, qu'en penses-tu ?")
    assert bot.nom == "Paul Essai" and "Le CV est clair" in rep and "ton profil n'a pas bougé" not in rep
    assert bot.session["last_doc"]["owner"] == "tiers" and "Marie" in bot.session["last_doc"]["text"]


@pytest.mark.parametrize("avant", ["Peux-tu regarder le CV de mon frère ?", "j'ai quelqu'un qui cherche un stage en compta"])
def test_le_message_davant_compte_quand_le_fichier_na_pas_de_legende(bot, avant):
    bot.dit_avant(avant)
    rep = bot(_pdf(CV))
    assert bot.nom == "Paul Essai" and "ton profil n'a pas bougé" in rep and "« mon cv »" in rep
    assert "✅ *CV analysé" in bot(_pdf(CV), "cv.pdf", "mon cv") and bot.nom == "Marie Dupont"


@pytest.mark.parametrize("avant, minutes", [("mon frère m'a parlé de toi, je cherche un emploi", 1),
                                            ("voici mon CV", 1), ("Peux-tu regarder le CV de mon frère ?", 60)])
def test_son_propre_cv_reste_le_sien(bot, avant, minutes):
    bot.dit_avant(avant, minutes)
    bot(_pdf(CV))
    assert bot.nom == "Marie Dupont" and bot.session["profil"]["preferences"]["objectif"] == "emploi"


# ── Ce que paie la personne ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("octets, nom, ia", [
    (b"%PDF-1.4 casse", "cv.pdf", None), (b"zzzz", "cv.zip", None), (_pdf(CV), "cv.pdf", RuntimeError("503")),
    (_pdf(CV), "cv.pdf", {}), (_pdf("Facture numéro douze, à régler. " * 9), "f.pdf", {"est_cv": False, "raison_rejet": "facture"})])
def test_un_echec_ne_coute_rien(bot, octets, nom, ia):
    bot.sans_gratuit(credits=3)
    bot.ia = ia if ia is not None else bot.ia
    assert bot(octets, nom) and bot.session["credits"] == 3 and bot.nom == "Paul Essai"


def test_une_analyse_rendue_coute_un_credit_et_un_seul(bot):
    bot.sans_gratuit(credits=3)
    assert "*1 crédit*, si elle aboutit" in bot(_pdf(CV)) and bot.session["credits"] == 2


def _ia_en_panne(monkeypatch):
    async def _panne(*a, **k):
        raise RuntimeError("503")
    monkeypatch.setattr(main, "call_groq", _panne)


@pytest.mark.parametrize("commande", ["/chances master en France", "/compatibilite comptable", "/commentpostuler comptable chez Essai"])
def test_les_autres_commandes_ne_font_pas_payer_une_panne(bot, monkeypatch, commande):
    bot.sans_gratuit(credits=3)
    _ia_en_panne(monkeypatch)
    asyncio.run(main.process_text_message(bot.session, commande))
    assert bot.session["credits"] == 3


def test_un_lien_injoignable_ne_coute_rien(bot, monkeypatch):
    async def _page(url):
        return {"ok": False, "reason": "injoignable"}
    bot.sans_gratuit(credits=3)
    monkeypatch.setattr(main, "fetch_url_text", _page)
    msg, _ = asyncio.run(main.audit_opportunity_link(bot.session, "https://a.test/offre"))
    assert "je n'arrive pas à ouvrir ce lien" in msg and bot.session["credits"] == 3


def test_le_solde_se_dit_juste(monkeypatch):
    dit = lambda s, credit, avant: main._solde(s, credit, avant, "analyse gratuite", "analyses gratuites").strip()
    assert dit({"credits": 4}, True, 0) == "🎟️ _1 crédit utilisé · il t'en reste 4._"
    assert "Il te reste 2 analyses gratuites aujourd'hui" in dit({}, False, 3)
    assert "Il te reste 1 analyse gratuite aujourd'hui" in dit({}, False, 2)
    assert "dernière analyse gratuite du jour" in dit({}, False, 1)
    monkeypatch.setattr(main, "_is_premium", lambda s: True)
    assert dit({}, False, 999) == "", "un abonné lisait « il te reste 999 analyses »"


# ── Lire tout, et rien d'autre ──────────────────────────────────────────────────────────────

def test_une_photo_illisible_ne_part_pas_a_lia(bot):
    rep = bot(_photo(), "cv.jpg")
    assert "plus nette" in rep and bot.demandes == [] and bot.nom == "Paul Essai"


def test_la_fin_dun_cv_de_deux_pages_est_lue(bot, monkeypatch):
    long = CV + "Expérience détaillée, mission après mission. " * 170 + "Certification finale : TOEFL 98"
    monkeypatch.setattr(main, "extract_text_pdf", lambda o: long)
    bot(_pdf(CV))
    assert 7000 < len(long) < lecture_cv.CARACTERES_LUS and "TOEFL 98" in bot.demandes[0]


def test_un_cv_complete_a_la_fin_nest_pas_pris_pour_le_meme(bot, monkeypatch):
    long = CV + "Expérience détaillée, mission après mission. " * 170
    bot.session["profil"]["_meta"] = {"source_hash": main.profile_source_hash(long)}
    monkeypatch.setattr(main, "extract_text_pdf", lambda o: long)
    bot(_pdf(CV))
    assert bot.demandes == [], "le même texte garde le profil déjà lu"
    monkeypatch.setattr(main, "extract_text_pdf", lambda o: long + "Certification finale : TOEFL 98")
    bot.session["profil"]["_meta"] = {"source_hash": main.profile_source_hash(long)}
    bot(_pdf(CV), "cv.pdf")
    assert len(bot.demandes) == 1


# ── Le nom ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("fichier, texte, attendu", [
    ("CV de Marie Dupont.pdf", "", "Marie Dupont"), ("CV_de_Souza_Paul.pdf", "Paul DE SOUZA, comptable", "De Souza Paul"),
    ("cv de souza.pdf", "Paul de Souza, comptable", "De Souza"), ("CV de la candidate.pdf", "", "Candidate"), ("cv.pdf", "", "")])
def test_le_nom_du_fichier_perd_son_de(fichier, texte, attendu):
    assert lecture_cv._name_from_filename(fichier, texte) == attendu


@pytest.mark.parametrize("lu, attendu", [("Français Simple Moderne", "Marie Dupont"), ("N/A", "Marie Dupont"), ("", "Marie Dupont"),
                                         ("Rue Des Essais", "Marie Dupont"), ("DUPONT Marie", "DUPONT Marie")])
def test_le_nom_retenu_est_celui_de_la_personne(lu, attendu):
    profil = _profil(identite={"nom": lu}, formation=[{"diplome": "Licence", "etablissement": "Marie Dupont"}, {"diplome": "Master"}])
    assert lecture_cv.ranger(profil, "CV de Marie Dupont.pdf", CV) == attendu == profil["identite"]["nom"]
    assert [f["diplome"] for f in profil["formation"]] == ["Master", "Licence"] and not profil["formation"][1]["etablissement"]


# ── Ce que chaque messagerie envoie ─────────────────────────────────────────────────────────

def test_la_legende_dun_document_whatsapp_est_lue():
    _, _, doc = main._extract_incoming("whatsapp", {"type": "document", "document": {"id": "1", "filename": "cv.pdf",
                                                                                    "caption": "le CV de ma fille"}})
    assert doc == {"id": "1", "filename": "cv.pdf", "caption": "le CV de ma fille"}


@pytest.mark.parametrize("genre, nom", [("image", "cv.jpg"), ("file", "cv.pdf")])
def test_messenger_lit_aussi_les_photos(genre, nom):
    piece = {"type": genre, "payload": {"url": "https://a.test/x"}}
    texte, _, doc = main._extract_incoming("messenger", {"message": {"attachments": [piece]}})
    assert texte is None and doc == {"url": "https://a.test/x", "filename": nom, "caption": ""}


def test_un_vocal_messenger_est_un_vocal():
    piece = {"type": "audio", "payload": {"url": "https://a.test/x"}}
    texte, _, doc = main._extract_incoming("messenger", {"message": {"attachments": [piece]}})
    assert texte is None and doc == {"url": "https://a.test/x", "voice": True}


def test_une_video_messenger_recoit_une_reponse():
    piece = {"type": "video", "payload": {"url": "https://a.test/x"}}
    assert main._extract_incoming("messenger", {"message": {"attachments": [piece]}})[0] == "__wa_unsupported__"
