"""Ce que le bot prépare pour les réseaux (v4.99.14) : un sujet par jour, de vraies offres, rien d'inventé, et une image lisible."""
import asyncio
import io
import os
import pathlib
import re
import sys
from datetime import date, timedelta

import pytest
from PIL import Image

os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
import main
import offres_publiques as op
import reseaux
import story

LUNDI = date(2027, 1, 4)
JOURS = [LUNDI + timedelta(days=i) for i in range(6)]
RACINE = pathlib.Path(__file__).resolve().parent.parent


def _o(n, titre, **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"https://unvacancies.org/x/{n}", "resume": "", "date": "", "type": "emploi", "scope": "both", "deadline_iso": "2027-02-20",
            "created_at": f"2027-01-03T05:{n % 60:02d}:00+00:00", "officiel": 0, "national": 0, "pays": "bj", "organisme": f"Structure {n}", "eligibles": "", **k}


@pytest.fixture
def pool():
    return op.choisir([
        _o(1, "Comptable principal", deadline_iso="2027-01-08"), _o(2, "Chauffeur poids lourd", pays="tg", deadline_iso="2027-01-06"),
        _o(3, "Infirmier de santé publique"), _o(4, "Technicien réseau", pays="ci"), _o(5, "Stage en communication", type="stage"),
        _o(6, "Bourse de master en agronomie", type="bourse", pays=""), _o(7, "Bourse de doctorat en droit", type="bourse", pays="gh"),
        _o(8, "Formation en gestion de projet", type="formation", pays=""), _o(9, "Bourse réservée aux étudiants sud-africains", type="bourse", pays="", eligibles="za"),
        _o(10, "Ingénieur agronome", pays="za", deadline_iso="2027-01-04")], date(2027, 1, 3))


# ── Un sujet par jour ────────────────────────────────────────────────────────────────────────

def test_chaque_jour_a_son_sujet_et_le_dimanche_se_repose(pool):
    assert [reseaux.programme(pool, j)["sujet"] for j in JOURS] == list(reseaux.SUJETS.values())
    assert reseaux.programme(pool, date(2027, 1, 10)) is None


def test_le_kit_garde_ses_jours(pool):
    for j in (date(2026, 12, 30), date(2027, 1, 1)):
        assert reseaux.programme(pool, j) is None and "déjà dans le kit" in reseaux.semaine(j)


def test_ferme_cette_semaine_se_dit_dune_date_dans_les_sept_jours(pool):
    lignes = reseaux.programme(pool, LUNDI)["image"]["lignes"]
    assert [x[0] for x in lignes] == ["Comptable principal", "Chauffeur poids lourd"]           # le Bénin d'abord, et pas celle qui ferme aujourd'hui
    rien = [o for o in pool if o["fin"] > "2027-02-01"]
    assert "ferment" not in str(reseaux.programme(rien, LUNDI)) and reseaux.programme(rien, LUNDI)["image"]["lignes"]


def test_sans_offre_on_donne_un_conseil_plutot_quune_affiche_vide():
    assert {reseaux.programme([], j)["sujet"] for j in (LUNDI, JOURS[2], JOURS[4])} == {"un conseil"}


def test_les_bourses_ouvertes_partout_avant_celles_dun_autre_pays(pool):
    titres = [x[0] for x in reseaux.programme(pool, JOURS[2])["image"]["lignes"]]
    assert titres == ["Bourse de master en agronomie", "Bourse de doctorat en droit", "Formation en gestion de projet"]


def test_une_annonce_vue_sur_trois_sites_ne_passe_quune_fois():
    x = op.choisir([_o(1, "Programme Officers (ROF Cotonou) LuxDev Luxembourg"), _o(2, "LuxDev recrute 02 Programme Officers (ROF Cotonou)"),
                    _o(3, "Chargé de programme santé"), _o(4, "Chargé de programme éducation")], LUNDI)
    assert len([t for t, *_ in reseaux.programme(x, JOURS[4])["image"]["lignes"] if "Officers" in t]) == 1
    prix = op.choisir([_o(1, "Africa AiPreneur Prize 2027: win for startups", type="bourse", pays=""), _o(2, "Cassava et AISCA, Africa AiPreneur Prize 2027", type="financement", pays=""),
                       _o(3, "Bourse de master en agronomie", type="bourse", pays="")], LUNDI)
    assert str(reseaux.programme(prix, JOURS[2])["image"]).count("AiPreneur") == 1


# ── Rien d'inventé, rien qui presse ──────────────────────────────────────────────────────────

def test_chaque_lien_porte_le_jour_et_le_canal_et_le_bot_le_reconnait(pool):
    for j in JOURS:
        p = reseaux.programme(pool, j)
        for canal, texte in p["textes"]:
            codes = re.findall(r"/wa/(\S+)", texte)
            assert codes in ([], [reseaux.code(p["jour"], canal)]) and all(re.fullmatch(r"src_[a-z_]{1,60}", c) for c in codes)
            assert codes or f"{op.SITE}/offres" in texte or p["jour"] == "jeudi"
            assert (reseaux.MOTS_CLES in texte) == (canal in ("fb", "li"))
            assert not re.search(r"garanti|vérifi|dernière chance|plus que|vite|%|\b\d+ (?:offres|personnes)", re.sub(r"https\S+", "", texte), re.I), texte


def test_un_site_qui_refuse_la_reprise_est_cite_et_rien_de_plus():
    x = op.choisir([_o(n, t, url=f"https://jobsbenin.org/x{n}", resume="Le détail, qui appartient à son auteur.") for n, t in ((1, "Comptable principal"), (2, "Infirmier de santé publique"))], LUNDI)
    texte = dict(reseaux.programme(x, JOURS[4])["textes"])["fb"]
    assert texte.count("sur jobsbenin.org") == 2 and "auteur" not in texte


def test_le_bilan_ne_compte_que_nos_publications():
    stats = [{"source": s, "total": n, "onboarded": 1, "paid": 0} for s, n in (("(direct)", 90), ("src_lundi_fb", 4), ("src_mardi_story", 7), ("src_autre", 50))]
    assert reseaux.bilan(stats) == [("Statut WhatsApp, mardi", 7, 1), ("Facebook, lundi", 4, 1)]


# ── L'image ──────────────────────────────────────────────────────────────────────────────────

_TOUS = [{"titre": t, "texte": x} for t, x in reseaux.CONSEILS + reseaux.SAVOIR_FAIRE] + [{"titre": q, "choix": r} for q, r in reseaux.SONDAGES]


@pytest.mark.parametrize("image", [*_TOUS, {"titre": "*Emplois* et *stages*", "lignes": [("Un titre qui n'en finit pas " * 4, "Bénin · " * 9, "Emploi")] * 4},
                                   {"titre": "Anticonstitutionnellementsansaucunespacedutout" * 2, "texte": "x" * 400}], ids=lambda i: i["titre"][:24])
def test_rien_ne_sort_de_limage(image):
    """Au bord, il ne doit rester que le fond et la bande : un texte trop long s'y verrait en clair."""
    im = Image.open(io.BytesIO(story.dessiner(image)))
    assert im.size == (1080, 1920)
    for x0, x1 in ((0, story.BORD - 14), (1080 - story.BORD + 14, 1080)):
        assert max(im.crop((x0, 0, x1, story.BAS + 80)).convert("L").getdata()) < 60


def test_les_emojis_ne_deviennent_pas_des_carres():
    assert story._sans_signe("📅 Bénin → Été 🇧🇯 « ouvert »") == "Bénin → Été « ouvert »"


def test_les_polices_partent_avec_le_code():
    """deploy.sh recopie les fichiers un par un : un dossier oublié casse la construction sur le serveur, pas ici."""
    assert "COPY polices" in (RACINE / "api/Dockerfile").read_text() and "polices/*" in (RACINE / "scripts/deploy.sh").read_text()
    assert {p.name for p in (RACINE / "api/polices").glob("*.ttf")} == {"titre.ttf", "texte.ttf", "texte-gras.ttf"}
    assert len(list((RACINE / "api/polices").glob("OFL-*.txt"))) == 2                               # la licence voyage avec elles


# ── L'envoi à l'administrateur ───────────────────────────────────────────────────────────────

@pytest.fixture
def recu(monkeypatch, pool):
    out = []

    async def dire(texte):
        out.append(texte)
        return True

    async def fichier(chat, nom, octets, legende=""):
        out.append((nom, octets[:4]))
        return True

    async def offres():
        return pool
    monkeypatch.setattr(main, "_alert_admin", dire)
    monkeypatch.setattr(main, "_send_telegram_document", fichier)
    monkeypatch.setattr(main, "_offres_publiques", offres)
    monkeypatch.setattr(main, "_ADMIN_IDS", {"123456"})
    return out


def test_ladministrateur_recoit_limage_et_chaque_texte_a_copier(recu):
    assert asyncio.run(main._envoyer_le_programme(LUNDI)) == reseaux.SUJETS["lundi"]
    assert recu[1] == ("nexmove-statut-2027-01-04.png", b"\x89PNG")
    blocs = [x for x in recu if isinstance(x, str) and x.startswith("```")]
    assert len(blocs) == 4 and all(len(b) < 4096 and b.count("`") == 6 for b in blocs)


def _commande(texte, admin=True):
    s = {"user_id": "123456" if admin else "9", "chat_id": "123456" if admin else "9", "platform": "telegram", "history": []}
    return asyncio.run(main._cmd_social(s, texte, texte.lower(), "2027-01-04T06:30:00+00:00"))[0]


def test_la_commande(recu, monkeypatch):
    monkeypatch.setattr(main, "_is_admin", lambda s: s["user_id"] == "123456")
    assert "Pour lundi : les offres qui ferment" in _commande("/social lundi") and len(recu) > 3
    recu.clear()
    assert "sept prochains jours" in _commande("/social semaine") and "ublications" in _commande("/social bilan")
    assert "on ne publie rien" in _commande("/social dimanche") and not recu
    assert "sujet" not in _commande("/social", admin=False) and not recu
    assert main._COMMANDES[main.commandes.trouver("/social semaine")] is main._cmd_social


def test_chaque_offre_citee_mene_a_sa_page(pool):
    ids = {o["id"] for o in pool}
    for j in (LUNDI, JOURS[2], JOURS[4]):
        textes = dict(reseaux.programme(pool, j)["textes"])
        liens = re.findall(r"/o/(\w+)", textes["fb"])
        assert liens and set(liens) <= ids and ("chaine" in textes) == (j == LUNDI)


def test_un_texte_tient_dans_un_message_telegram(pool):
    for j in JOURS:
        assert all(len(t) < 3500 for _, t in reseaux.programme(pool, j)["textes"])
