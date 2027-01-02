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
import rubriques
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
    assert all(reseaux.programme(pool, j)["sujet"].startswith(s) for j, s in zip(JOURS, reseaux.SUJETS.values(), strict=True))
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
    for j in (LUNDI, JOURS[2], JOURS[4]):
        p = reseaux.programme([], j)
        assert p["sujet"].startswith("un conseil") and p["image"]["titre"] != reseaux.programme([], JOURS[1])["image"]["titre"]    # mardi garde le sien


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
    du_kit = [{"source": "src_jan_fb_1201", "total": 9, "onboarded": 2}, {"source": "src_tous_webherowa", "total": 50, "onboarded": 1}]
    assert reseaux.bilan(du_kit) == [("Facebook, 12 janvier", 9, 2)], "le kit publie aussi, et un bouton du site n'est pas une publication"
    assert reseaux.bilan(stats) == [("Statut WhatsApp, mardi", 7, 1), ("Facebook, lundi", 4, 1)]


# ── L'image ──────────────────────────────────────────────────────────────────────────────────

TEXTES = [t for liste in rubriques.PAR_JOUR.values() for t in liste]
_TOUS = [reseaux._rubrique("mardi", t, [])["image"] for t in TEXTES]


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
    assert "COPY polices" in (RACINE / "api/Dockerfile").read_text()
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


def test_a_son_heure_un_canal_ne_recoit_que_son_texte(recu):
    """Demande du 30/12/2026 : « il m'envoie ça à chaque moment de post ? »."""
    for heure, canaux in reseaux.MOMENTS.items():
        recu.clear()
        assert asyncio.run(main._envoyer_le_programme(LUNDI, canaux=canaux))
        assert "maintenant sur " + " et ".join(reseaux.CANAUX[c] for c in canaux) in recu[0] and recu[1][1] == b"\x89PNG"
        assert len([x for x in recu if isinstance(x, str) and x.startswith("```")]) == len(canaux), heure


def _commande(texte, admin=True):
    s = {"user_id": "123456" if admin else "9", "chat_id": "123456" if admin else "9", "platform": "telegram", "history": []}
    return asyncio.run(main._cmd_social(s, texte, texte.lower(), "2027-01-04T06:30:00+00:00"))[0]


def test_la_commande(recu, monkeypatch):
    monkeypatch.setattr(main, "_is_admin", lambda s: s["user_id"] == "123456")
    assert "Pour lundi : " in _commande("/social lundi") and len(recu) > 3                      # le sujet dépend du jour réel, l'envoi non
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


# ── Les rubriques (v4.99.15) : la voix d'un conseiller, et jamais deux fois la même chose ────

_PROSE = [" ".join(x if isinstance(x, str) else " ".join(x) for x in t) for t in TEXTES] + [o for liste in rubriques.OUVERTURES.values() for o in liste]


@pytest.mark.parametrize("texte", _PROSE, ids=lambda t: t[:30])
def test_aucun_tic_de_robot_aucune_promesse_aucun_temoin_invente(texte):
    """« Toujours humaniser les textes avant de me les envoyer » (le Propriétaire, 30/12/2026)."""
    tics = r"[—–;]|n'hésite pas|que tu sois|dans un monde|voici \d|découvre|booste|n'attends plus|saisis|opportunité en or|clé du succès|il est (?:important|essentiel)|en effet|de plus,|en conclusion|et si |plonge|sublime"
    invente = r"\d+ ?%|\b(?:une|un) (?:élève|étudiante?|cliente?|jeune) m'a|j'ai (?:vu|accompagné|rencontré)|garanti|à coup sûr|sera embauché|\d{2,} (?:personnes|candidats|jeunes)"
    vous = r"\b(?:vos|votre)\b"
    for motif in (tics, invente, vous):
        assert not (m := re.search(motif, texte, re.I)), f"{m[0]!r} dans : {texte}"
    assert texte.count("!") == 0 and not re.search(r" - |\*", texte)


def test_deux_semaines_de_suite_ne_se_ressemblent_pas():
    for nom, liste in rubriques.PAR_JOUR.items():
        assert len({t[1] for t in liste}) == len(liste) >= 14, nom
        assert all(a[0] != b[0] for a, b in zip(liste, liste[1:] + liste[:1], strict=True)), nom
        assert len({t[0] for t in liste}) >= 4, nom
    dits = [reseaux.programme([], LUNDI + timedelta(days=7 * s + d))["image"]["titre"] for s in range(14) for d in (1, 3, 5)]
    assert len(set(dits)) == 42                                                # quatorze semaines sans rien répéter


def test_chaque_phrase_a_dire_au_bot_lui_parle():
    """Un post qui dit « écris “relis mon CV” » envoie des inconnus essayer : la phrase doit marcher telle quelle."""
    import intentions
    dites = {p for t in TEXTES if len(t) == 5 for p in re.findall(r"[ÉéEe]cris(?:-lui)? « ([^»]+) »", t[4])}
    assert dites >= {"entretien blanc", "mes candidatures", "relis mon CV"}
    for p in dites:
        rejouee = f'bot.dis("{p.lower()}")' in (RACINE / "tests/test_jury_cv.py").read_text()      # la relecture du CV a son propre chemin, déjà rejoué
        assert intentions._free_text_to_command(p.lower(), p).startswith("/") or rejouee, p


def test_autre_propose_vraiment_autre_chose(pool):
    for j in JOURS[1], JOURS[3], JOURS[5]:
        vus = [reseaux.programme(pool, j, n)["image"]["titre"] for n in range(8)]
        assert len(set(vus)) == 8 and reseaux.programme(pool, j + timedelta(days=7))["image"]["titre"] not in vus[:7]
    beaucoup = op.choisir([_o(n, t, url=f"https://site{n}.org/offre/{n}") for n, t in enumerate(
        ("Comptable principal", "Infirmier de santé publique", "Chauffeur poids lourd", "Technicien réseau", "Ingénieur agronome", "Assistante de direction",
         "Magasinier logistique", "Journaliste reporter", "Électricien bâtiment", "Professeur de mathématiques", "Développeur web", "Juriste en droit social"))], LUNDI)
    a, b = ({x[0] for x in reseaux.programme(beaucoup, JOURS[4], n)["image"]["lignes"]} for n in (0, 1))
    assert a and b and not a & b


def test_le_kit_et_le_programme_ne_publient_pas_au_meme_endroit_le_meme_jour(pool):
    for j, pris in reseaux.PRIS_PAR_LE_KIT.items():
        p = reseaux.programme(pool, j)
        assert p and not {c for c, _ in p["textes"]} & set(pris) and "le kit s'occupe" in reseaux.semaine(j).split("\n")[0]


def test_les_offres_ont_un_mot_du_conseiller_qui_change(pool):
    mots = {dict(reseaux.programme(pool, LUNDI + timedelta(days=2 + 7 * s))["textes"])["fb"].split("\n\n")[1] for s in range(4)}
    assert mots == set(rubriques.OUVERTURES["mercredi"])


def test_un_sondage_se_repond_sur_facebook_aussi():
    p = next(p for s in range(14) if (p := reseaux.programme([], JOURS[3] + timedelta(days=7 * s)))["sondage"])
    t = dict(p["textes"])
    assert "en commentaire" in t["fb"] and t["chaine"].count("\n") >= 4 and "/chaine" in t["story"] and p["image"]["choix"]


def test_social_autre(recu, monkeypatch):
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    vus = set()
    for cmd in ("/social mardi", "/social autre mardi", "/social autre mardi"):
        recu.clear()
        assert "Pour mardi" in _commande(cmd)
        vus.add(recu[0])
    assert len(vus) == 3


# ── Un titre de carte rangé avant qu'on sache le lire ────────────────────────────────────────

def test_une_annonce_close_dont_la_date_etait_restee_dans_le_titre_nest_plus_servie(tmp_path):
    import sqlite3

    import collecte
    import db
    s = db.OppStore(str(tmp_path / "x.db"))
    for n, titre in ((1, "ONG / Humanitaire Le PAM recrute un Chargé de programme 24 déc. 2020 0 Voir plus"), (2, "DOCTORAT Éducation / Formation Une université recrute des doctorants 25 janv. 2099 0 Voir plus"),
                     (3, "PSIE recrute 28 postes Non spécifié 0 Voir plus")):
        s.add_source({"titre": titre, "url": f"https://emploisbenin.bj/offre/{n}", "type": "emploi"})
    assert s.relire_cartes(collecte.lire_la_carte) == 3 and s.relire_cartes(collecte.lire_la_carte) == 0
    lus = dict(sqlite3.connect(tmp_path / "x.db").execute("SELECT titre,deadline_iso FROM sources_offres").fetchall())
    assert lus == {"Le PAM recrute un Chargé de programme": "2020-12-24", "Une université recrute des doctorants": "2099-01-25", "PSIE recrute 28 postes": ""}


def test_une_fin_rangee_avec_un_an_de_trop_revient_a_la_bonne_annee(tmp_path):
    """Onze offres du Sénégal closes fin décembre 2026 s'affichaient ouvertes jusqu'en décembre 2027 (02/01/2027)."""
    import sqlite3

    import db
    s, chemin = db.OppStore(str(tmp_path / "x.db")), tmp_path / "x.db"
    rangees = {"https://senjob.com/sn/jobseekers/essai_1.html": ("2027-12-30", "2026-12-30"), "https://www.senjob.com/sn/essai_2.html": ("2027-01-14", "2027-01-14"),
               "https://senjob.com/sn/essai_3.html": ("", ""), "https://reliefweb.int/job/1/essai": ("2027-12-31", "2027-12-31")}
    for n, url in enumerate(rangees):
        s.add_source({"titre": f"Comptable {n}", "url": url, "type": "emploi"})
    con = sqlite3.connect(chemin)
    for url, (fin, _) in rangees.items():
        con.execute("UPDATE sources_offres SET deadline_iso=?, created_at='2026-12-20T05:10:00+00:00' WHERE url=?", (fin, url))
    con.commit()
    assert s.rattraper_les_fins() == 1 and s.rattraper_les_fins() == 0
    assert dict(con.execute("SELECT url,deadline_iso FROM sources_offres").fetchall()) == {url: vraie for url, (_, vraie) in rangees.items()}
