"""La chaîne WhatsApp (v5.9) : peu de messages, des fiches lisibles, rien d'inventé. Les titres sont ceux du 1er janvier 2027."""
import asyncio
import os
import pathlib
import re
import sys
import types
from datetime import date, datetime, timedelta

import pytest

os.environ.setdefault("FORGE_NEX_API_KEY", "x")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))

import catalogue
import chaine
import collecte
import dates
import db
import main
import offres_publiques as op
import pertinence
import reseaux

JOUR = date(2026, 12, 28)                          # un lundi


def _o(n, titre, url="https://unvacancies.org/x", **k):
    return {"id": f"{n:012x}" + "0" * 28, "titre": titre, "url": f"{url}/{n}", "resume": "", "date": "", "type": "emploi", "scope": "both", "deadline_iso": "2027-01-20",
            "created_at": f"2026-12-28T05:{n % 60:02d}:00+00:00", "officiel": 0, "national": 0, "pays": "bj", "organisme": "", "eligibles": "", **k}


def _une(titre, **k):
    o, = op.choisir([_o(1, titre, **k)], JOUR)
    return o


def _profil(*lignes, nom="Profil demandé"):
    return [{"nom": nom, "lignes": list(lignes)}]


# ── La cadence ───────────────────────────────────────────────────────────────────────────

def test_jamais_plus_de_deux_messages_par_jour_rubriques_comprises():
    for nom in reseaux.NOMS:
        messages = len(chaine.PROGRAMME.get(nom, {})) + ("chaine" in reseaux.OU.get(nom, ()))
        assert messages <= 2, nom
    assert "dimanche" not in chaine.PROGRAMME and "*Dimanche* : repos" in chaine.semaine()
    assert set(t for jour in chaine.PROGRAMME.values() for t in jour.values()) == set(chaine.NOMS)


def test_les_heures_ne_se_marchent_pas_dessus():
    for nom, jour in chaine.PROGRAMME.items():
        heures = sorted([*jour, *([reseaux.MOMENT_CHAINE] if "chaine" in reseaux.OU.get(nom, ()) else [])])
        assert all(b - a >= 5 for a, b in zip(heures, heures[1:], strict=False)), nom


@pytest.mark.parametrize("quand, attendu", [
    (datetime(2027, 1, 4, 12, 0), (12, "pres")), (datetime(2027, 1, 4, 13, 59), (12, "pres")), (datetime(2027, 1, 4, 14, 0), None), (datetime(2027, 1, 4, 19, 5), None),
    (datetime(2027, 1, 6, 19, 5), (19, "etudes")), (datetime(2027, 1, 9, 12, 5), (12, "debuter")), (datetime(2027, 1, 10, 12, 5), None)])
def test_l_heure_de_la_chaine(quand, attendu):
    assert chaine.creneau(quand) == attendu


@pytest.mark.parametrize("texte, theme", [("", "pres"), ("bourses", "etudes"), ("Formations", "etudes"), ("ailleurs", "ailleurs"), ("débuter", "debuter"), ("sans diplôme", "debuter"), ("3", "pres")])
def test_demander_un_theme(texte, theme):
    assert chaine.theme_demande(texte) == theme


# ── Le poste d'abord ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre, quoi, qui", [
    ("SOBEBRA recrute un (01) Conducteur de véhicule de direction", "Conducteur de véhicule de direction", "SOBEBRA"),
    ("La Croix-Rouge Béninoise recrute un(e) Coordonnateur(rice) Logistique basé(e) à Porto-Novo", "Coordonnateur(rice) Logistique", "Croix-Rouge Béninoise"),
    ("Une boutique de Bubble Tea recrute des serveurs et des barmans à Abomey-Calavi", "Serveurs et barmans", "Une boutique de Bubble Tea"),
    ("Une pharmacie recrute quatre (04) Auxiliaires de pharmacie à Abomey-Calavi", "4 Auxiliaires de pharmacie", "Une pharmacie"),
    ("Groupe Orabank recrute 02 postes (Contrôleur de Gestion et Chef Service Acquisitions & Emissions) Groupe Orabank Le Groupe…",
     "Contrôleur de Gestion et Chef Service Acquisitions & Emissions", "Groupe Orabank"),
    ("Le groupe hôtelier Accor recrute : Contrôleur-euse des coûts – Cotonou, Bénin", "Contrôleur-euse des coûts", "Groupe hôtelier Accor"),
    ("Recrutement urgent de quatre (04) aides ménagères à Cotonou et Abomey-Calavi", "4 aides ménagères", ""),
    ("Congo : la société Ekoundou recrute une caissière à Brazzaville", "Caissière", "Société Ekoundou"),
    ("Responsable d'Agence - Parakou, Bénin", "Responsable d'Agence", ""), ("Stagiaire en développement local", "Stagiaire en développement local", ""),
    ("Agent(e) de maintenance et réparation", "Agent(e) de maintenance et réparation", ""), ("Juriste principal - 26359-FT OMPI", "Juriste principal OMPI", ""),
    ("Assistant de recherche en agronomie", "Assistant de recherche en agronomie", ""),       # « recherche » n'est pas un verbe ici
    ("Partnerships officer 10 months cotonou benin", "Partnerships officer 10 months", ""), ("Attaché de presse à l'ambassade du Bénin", "Attaché de presse à l'ambassade du Bénin", "")])
def test_lintitule_du_poste_et_lemployeur(titre, quoi, qui):
    assert chaine.poste(_une(titre)) == (quoi, qui)


@pytest.mark.parametrize("titre", ["Orabank Bénin recrute", "Hôtel Le Trône recrute 09 responsables", "PSIE recrute 28 postes dans plusieurs domaines au Bénin", "ADOLÉ SARL recrute pour 4 postes à Abomey-Calavi",
                                   "Recrutement urgent : 13 personnes recherchées pour 7 types de postes", "La société Essai recrute (plusieurs postes)",
                                   "Recrutement pour le complexe avicole intégré d’Avétonou. 12 postes ouverts", "Une société spécialisée dans le BTP recrute en Guinée-Conakry"])
def test_un_titre_sans_metier_ne_part_pas_sur_la_chaine(titre):
    """On ne saurait pas s'il faut cliquer. L'annonce reste sur le site."""
    o = {"id": "1", "titre": titre, "type": "emploi", "organisme": "", "villes": []}
    assert chaine.poste(o)[0] == ""


@pytest.mark.parametrize("titre, marche", [
    ("SOBEBRA recrute 02 agences pour la gestion des équipements du centre culturel sportif", True), ("Humanité & Inclusion lance un appel d’offres au Togo", True),
    ("L’ABREDEP recrute un prestataire pour l’hébergement de sa plateforme numérique", True),
    ("Une agence recrute un comptable", False), ("Le cabinet Essai recrute une assistante", False), ("Une entreprise recrute deux chauffeurs", False), ("Responsable des appels d'offres", False),
    ("Cabinet recrute un agent pour la réception", False)])
def test_un_marche_pour_les_entreprises_nest_pas_une_offre(titre, marche):
    assert pertinence.pas_une_offre(titre) is marche


# ── Ce qu'il faut savoir avant de cliquer ────────────────────────────────────────────────

@pytest.mark.parametrize("lignes, attendu", [
    (["(02) ans minimum d'expérience à un poste similaire ;"], ["2 ans d'expérience"]),
    (["Bachelor's degree in accounting", "Current registration and valid practising licence"], ["Licence"]),
    (["Current registration and valid practising licence with the council"], []),              # le permis d'exercer n'est pas un diplôme
    (["Être titulaire d’une Licence et inscrit en Master (année 1 ou 2)."], ["Licence"]),
    (["6+ years with a master's"], ["Master", "6 ans d'expérience"]),
    (["2 years with a bachelor's or 3 years with secondary school"], ["Bac", "3 ans d'expérience"]),
    (["7+ years of experience in equity trading within an asset management company", "At least 3 years of buy-side experience"], ["7 ans d'expérience"]),
    (["Une expérience de 5 ans serait un plus"], []), (["Un master est un atout"], []),
    (["Diplôme : BAC + 5 en marketing", "Débutants acceptés"], ["Master", "débutants acceptés"]),
    (["Master the tools of the team", "Master data management"], []),
    (["Le groupe existe depuis 40 ans et son expérience est reconnue"], [])])
def test_les_exigences_se_lisent_dans_lannonce(lignes, attendu):
    assert [x for x in chaine.besoins(_une("Gestionnaire de portefeuille"), _profil(*lignes)) if x != "annonce en anglais"] == attendu


def test_sans_lannonce_rien_nest_devine():
    assert chaine.besoins(_une("Comptable principal")) == []
    assert chaine.besoins(_une("Chauffeur poids lourd")) == ["métier souvent ouvert sans diplôme"]
    assert chaine.besoins(_une("Chauffeur, sans diplôme")) == ["sans diplôme"]
    assert chaine.besoins(_une("Chauffeur poids lourd"), _profil("Être titulaire du BEPC et du permis C")) == ["BEPC"]
    assert chaine.besoins(_une("NONVI Voyage recrute des conducteurs expérimentés d’autocars")) == ["métier souvent ouvert sans diplôme", "expérience demandée"]
    assert chaine.besoins(_une("Stagiaire comptable", type="stage")) == ["stage"]


def test_la_langue_est_celle_de_lannonce_pas_celle_du_titre():
    o = _une("Programme Associate", organisme="WFP")
    assert chaine.besoins(o) == ["annonce en anglais"] and chaine.poste(o)[1] == "PAM"
    assert chaine.besoins(o, _profil("Connaissance approfondie des questions de genre et de la sécurité alimentaire", "Solides compétences dans la conception de programmes")) == []


def test_un_prix_nest_pas_une_bourse():
    dit = {t: chaine.besoins(_une(t, type="bourse", pays=""))[0] for t in ("Africa AiPreneur Prize 2027", "Bourse de master en agronomie", "Concours de nouvelles de la jeunesse")}
    assert list(dit.values()) == ["Concours", "Bourse", "Concours"]
    assert "financement complet annoncé" in chaine.besoins(_une("MATS Summer Fellowship – Fully Funded", type="bourse", pays=""))


def test_la_fiche_est_courte_et_complete():
    o = _une("Comptable GDIZ", organisme="Falcon Consulting International", resume="Poste basé à Cotonou", deadline_iso="2027-01-14")
    texte = chaine.fiche(o, JOUR, _profil("(02) ans minimum d'expérience à un poste similaire"))
    assert texte.splitlines() == ["*Comptable GDIZ*", "📍 Cotonou, Bénin · Falcon Consulting International", "🎓 2 ans d'expérience", "⏳ Jusqu'au 14 janvier",
                                  f"👉 Détails : {op.SITE}/o/{o['id']}"]
    assert "⏳" not in chaine.fiche(_une("Comptable", deadline_iso="", date="2026-12-27"), JOUR), "une date inconnue ne s'invente pas"


def test_une_date_lointaine_garde_son_annee():
    assert "29 décembre 2027" in chaine.fiche(_une("Comptable principal", deadline_iso="2027-12-29"), JOUR)


@pytest.mark.parametrize("ligne, dit", [("Open to nationals and legal residents of Benin only", "Ressortissants et résidents du pays seulement (Bénin)"),
                                        ("Open to nationals of the duty station country", "Ressortissants du pays seulement (Bénin)"), ("Open to all nationalities", "")])
def test_a_qui_cest_reserve(ligne, dit):
    assert chaine.reserve(_une("Programme Associate"), _profil(ligne)) == dit


# ── Le choix ─────────────────────────────────────────────────────────────────────────────

def _pool(*titres, **k):
    return op.choisir([_o(n, t, organisme=f"Structure {n}", **k) for n, t in enumerate(titres, 1)], JOUR)


METIERS = ("Comptable principal", "Infirmier de santé publique", "Chauffeur poids lourd", "Développeur web", "Juriste d'entreprise", "Agronome de terrain", "Électricien bâtiment", "Cuisinier de restaurant")


def test_des_metiers_differents_dans_un_meme_message():
    pool = _pool("Comptable principal", "Comptable clientèle", "Aide-comptable", "Chef comptable", *METIERS[1:4])
    assert len({o["familles"][0] for o in chaine.choisir(pool, "pres", JOUR)}) == 4


def test_le_benin_dabord_puis_ses_voisins():
    pool = op.choisir([_o(n, t, pays=p, organisme=f"Structure {n}", url=f"https://site{n}.unvacancies.org/x") for n, (t, p) in enumerate(zip(METIERS, ("ke", "tg", "bj", "ci", "bj", "fr", "bj", "sn"), strict=True))], JOUR)
    assert [o["pays"] for o in chaine.choisir(pool, "pres", JOUR)] == ["bj", "bj", "bj", "sn"]
    assert "bj" not in {o["pays"] for o in chaine.choisir(pool, "ailleurs", JOUR)} and "fr" not in {o["pays"] for t in chaine.NOMS for o in chaine.choisir(pool, t, JOUR)}


def test_une_offre_deja_passee_ne_revient_pas_meme_copiee_ailleurs():
    un = op.choisir([_o(1, "Comptable principal au port de Cotonou", organisme="Structure Essai")], JOUR)
    deja = chaine.noter(None, chaine.choisir(un, "pres", JOUR))
    copies = op.choisir([_o(1, "Comptable principal au port de Cotonou", organisme="Structure Essai"), _o(2, "Structure Essai recrute un Comptable principal au port", url="https://www.emploisbenin.bj/x"),
                         _o(3, "Infirmier de santé publique")], JOUR)
    assert [chaine.poste(o)[0] for o in chaine.choisir(copies, "pres", JOUR, deja)] == ["Infirmier de santé publique"]


def test_le_meme_employeur_ne_redit_pas_le_meme_poste():
    pool = op.choisir([_o(1, "LuxDev recrute 02 Programme Officers (ROF Cotonou)", deadline_iso="2027-01-17"), _o(2, "LuxDev recrute 02 Chargés de Programme (Programme Officers)", deadline_iso="")], JOUR)
    assert len(chaine.choisir(pool, "pres", JOUR)) == 1


def test_ce_qui_ferme_demain_ou_dort_depuis_un_mois_attend_sur_le_site():
    pool = op.choisir([_o(1, "Comptable principal", deadline_iso="2026-12-29"), _o(2, "Juriste d'entreprise", deadline_iso="", date="2026-11-20"), _o(3, "Développeur web", deadline_iso="", date="2026-12-20")], JOUR)
    assert [o["titre"] for o in chaine.choisir(pool, "pres", JOUR)] == ["Développeur web"]


def test_apres_lecture_on_garde_ce_qui_dit_de_quoi_decider():
    pool = op.choisir([_o(n, t, pays=p, deadline_iso="", date="2026-12-27", organisme=f"Structure {n}") for n, (t, p) in enumerate(zip(METIERS[:6], ("bj", "bj", "bj", "bj", "bj", "ml"), strict=True))], JOUR)
    par_titre = {o["titre"]: o["id"] for o in pool}
    lus = {par_titre["Juriste d'entreprise"]: _profil("Master en droit des affaires", "Cinq ans d'expérience"), par_titre["Agronome de terrain"]: _profil("Open to nationals only")}
    choix = [o["titre"] for o in chaine.retenir(chaine.choisir(pool, "pres", JOUR, combien=12), lus)]
    assert choix[0] == "Juriste d'entreprise" and len(choix) == chaine.PAR_MESSAGE
    assert "Agronome de terrain" not in [o["titre"] for o in chaine.retenir(pool, lus, 12)], "un poste malien réservé aux Maliens ne sert personne ici"


@pytest.mark.parametrize("theme", chaine.NOMS)
def test_le_message_tient_dans_un_ecran_et_se_suffit(theme):
    pool = op.choisir([_o(n, f"{t} numéro {n}", pays=p, type=ty, sans_diplome=1, organisme=f"Une organisation au nom particulièrement long {n}")
                       for n, (t, p, ty) in enumerate([(t, p, ty) for t in METIERS for p, ty in (("bj", "emploi"), ("ci", "emploi"), ("bj", "stage"), ("", "bourse"))], 1)], JOUR)
    texte = chaine.message(choix := chaine.choisir(pool, theme, JOUR), theme, JOUR)
    assert len(choix) == chaine.PAR_MESSAGE == texte.count("/o/") and len(texte) < 1400
    assert texte.startswith("📢 *") and "Lundi 28 décembre" in texte and "/wa/src_chaine_wa" in texte and f"{op.SITE}/offres\n" in texte
    assert chaine.message([], theme, JOUR) == ""


# ── L'envoi à l'heure ────────────────────────────────────────────────────────────────────

@pytest.fixture
def m(monkeypatch, tmp_path):
    p = str(tmp_path / "c.sqlite")
    for nom, magasin in (("opp_store", db.OppStore(p)), ("recruiter_offer_store", db.RecruiterOfferStore(p)), ("cache", db.Cache(p))):
        monkeypatch.setattr(main, nom, magasin)
    main._OFFRES_PUBLIQUES.clear()
    monkeypatch.setattr(main, "partis", [], raising=False)
    monkeypatch.setattr(main, "telegram_dit_oui", True, raising=False)

    async def _alerte(t):
        main.partis.append(t)
        return main.telegram_dit_oui

    async def _sans_reseau(o):
        return []
    monkeypatch.setattr(main, "_alert_admin", _alerte)
    monkeypatch.setattr(main, "_extrait", _sans_reseau)
    for n, t in enumerate(METIERS, 1):
        main.opp_store.add_source(_o(n, t, organisme=f"Structure {n}", url=f"https://site{n}.unvacancies.org/x", deadline_iso=(date.today() + timedelta(days=20)).isoformat()))
    yield main
    main._OFFRES_PUBLIQUES.clear()


def _a(heure, minute=0, jour=date(2027, 1, 5)):
    return asyncio.run(main._chaine_a_lheure(datetime(jour.year, jour.month, jour.day, heure, minute)))


def test_le_message_part_a_son_heure_une_seule_fois(m):
    assert not _a(7) and not m.partis
    assert _a(12, 3) and len(m.partis) == 2 and "À publier maintenant sur la chaîne" in m.partis[0] and m.partis[1].startswith("```")
    assert not _a(12, 8) and len(m.partis) == 2, "l'autre worker et le passage suivant se taisent"


def test_le_lendemain_montre_dautres_offres(m):
    _a(12), _a(12, jour=date(2027, 1, 7))
    liens = re.findall(r"/o/(\w+)", "".join(m.partis))
    assert len(liens) == 8 == len(set(liens))


def test_telegram_refuse_on_reessaie(m, monkeypatch):
    monkeypatch.setattr(main, "telegram_dit_oui", False)
    assert not _a(12) and m.cache.get("_chaine_deja") is None
    monkeypatch.setattr(main, "telegram_dit_oui", True)
    assert _a(12, 5) and m.partis[-1].count("/o/") == 4


def test_le_dimanche_et_les_jours_du_kit_on_se_tait(m):
    assert not _a(12, jour=date(2027, 1, 3)) and not _a(12, jour=date(2027, 1, 1)) and m.partis == []


def test_midi_ne_repete_pas_la_rubrique_du_matin(m):
    lundi = date(2027, 1, 4)
    for n, t in enumerate(METIERS[:3], 1):
        main.opp_store.add_source(_o(n + 20, f"{t} au marché Dantokpa", organisme=f"Maison {n}", deadline_iso="2027-01-08"))
    main._OFFRES_PUBLIQUES.clear()
    matin = {o["id"] for o in reseaux.montrees_sur_la_chaine(asyncio.run(main._offres_publiques()), lundi)}
    _a(12, jour=lundi)
    assert matin and not matin & set(re.findall(r"/o/(\w+)", m.partis[-1]))


# ── Une date limite un an trop loin ──────────────────────────────────────────────────────

@pytest.mark.parametrize("texte, lues", [
    ("Publié: 2026-12-30 30 Déc. 2027-01-14 Expire: 14 Jan.", ["2026-12-30", "2027-01-14"]), ("December 30 2027-01-14", ["2027-01-14"]),
    ("30 Déc. 2027", ["2027-12-30"]), ("30 Déc. 2027 - 14 h", ["2027-12-30"]), ("December 30, 2027", ["2027-12-30"])])
def test_deux_dates_cote_a_cote_ne_se_melangent_pas(texte, lues):
    """Senjob écrit « 30 Déc. 2027-01-14 » : douze annonces restaient ouvertes jusqu'en décembre 2027."""
    assert [d.isoformat() for d in dates._lit_dates_limite(texte)] == lues


def test_un_lien_accentue_est_une_offre_et_ne_prete_pas_sa_date(monkeypatch):
    page = "".join(f'<a href="https://senjob.com/sn/jobseekers/{lien}_e_{n}.html">{titre}</a> Dakar Publié: 2026-12-30 30 Déc. {fin} Expire: {dit} ' for n, (lien, titre, fin, dit) in enumerate([
        ("huit-cartographes", "Huit (08) Cartographes", "2027-01-04", "04 Jan."), ("contrôleur-qualité-industriel", "Contrôleur qualité industriel", "2027-01-17", "17 Jan."),
        ("chargé-e--de-l’administration-d’une-équipe", "Chargé(e) de l’administration des ventes", "2027-01-29", "29 Jan.")], 165651))

    async def _page(url, delai):
        return types.SimpleNamespace(status_code=200, text=page)
    monkeypatch.setattr(collecte, "_page", _page)
    source = next(x for x in catalogue.SOURCE_CATALOG if "senjob.com" in x["url"])
    lues = asyncio.run(collecte.fetch_html_listing(source["url"], source["motif"]))
    assert [(o["titre"], o["deadline_iso"]) for o in lues] == [("Huit (08) Cartographes", "2027-01-04"), ("Contrôleur qualité industriel", "2027-01-17"),
                                                               ("Chargé(e) de l’administration des ventes", "2027-01-29")]
    assert all(o["url"].isascii() for o in lues)


def test_une_bourse_ouverte_aux_africains_passe_devant_un_prix_mondial():
    """Le premier lot de « bourses » montrait un prix de recherche suisse et un programme d'IA ; les bourses pour étudiants africains attendaient derrière."""
    etudes = [_o(1, "Exemple Research Prize 2027", type="bourse", pays=""), _o(2, "Exemple Research Fund 2027 for African Researchers", type="bourse", pays=""),
              _o(3, "Exemple University Scholarship for African Students in Belgium 2027", type="bourse", pays="be"), _o(4, "Exemple Scholarship 2027 for South African Students", type="bourse", pays="")]
    choix = chaine.choisir(op.choisir(etudes, JOUR), "etudes", JOUR)
    assert [o["titre"].split(" ")[1] for o in choix[:2]] == ["University", "Research"] and "Researchers" in choix[1]["titre"]
