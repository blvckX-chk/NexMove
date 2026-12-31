"""v5.3 : « Quelqu'un en France qui cherche une alternance, un travail un stage, NexMove lui présente quoi ? » (le Propriétaire, 31/12/2026)."""
import asyncio
import os
import pathlib
import sys
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import accueil
import catalogue
import collecte
import france
import genres
import langage
import main
import offres_publiques as op
import pertinence
import recherche as rc
import sources_officielles as so

JOUR = date(2026, 12, 27)


# ── Les flux ─────────────────────────────────────────────────────────────────────────────────

def _pass(titre, lien="https://www.pass.fonction-publique.gouv.fr/offre/x", **k):
    b = {"ident": "S-1", "paru": "mer 23/12/2026 - 16:27", "ville": "PARIS 12e arrondissement", "date": "", **k}
    return (f"<item><title>{titre}</title><link>{lien}</link><description>Rejoins l'équipe. Contact : agent@exemple.gouv.fr</description><pubDate>{b['paru']}</pubDate>"
            f"<dc:identifier>{b['ident']}</dc:identifier><dc:coverage>{b['ville']}</dc:coverage><dc:contributor>Ministère de la Culture</dc:contributor>"
            f"<dc:type>Niveau 6 – Licence</dc:type><dc:date>{b['date']}</dc:date></item>")


def test_un_stage_de_letat_dit_sa_ville_et_tait_ladresse_de_lagent():
    (o,) = france.lire_pass(_pass("Stage en communication"), JOUR)
    assert (o["type"], o["pays"], o["titre"]) == ("stage", "fr", "Stage en communication")
    assert o["resume"].startswith("Lieu : Paris 12e. Ministère de la Culture") and "@" not in o["resume"]
    assert o["vu_le"] == "2026-12-23", "sa parution prouve sa fraîcheur : le portail laisse des annonces de l'an dernier"


@pytest.mark.parametrize("ville, pays", [("LYON", "fr"), ("63170 Aubière", "fr"), ("Lomé", "tg"), ("Rabat", "ma"), ("", "fr"), ("Ville Inconnue", "")])
def test_un_stage_dans_une_ambassade_nest_pas_en_france(ville, pays):
    lu = france.lire_pass(_pass("Stage au service économique", ville=ville), JOUR)
    assert [o["pays"] for o in lu] == [pays] or (ville.startswith("63170") and lu[0]["pays"] in ("fr", ""))


def test_une_annonce_ancienne_ou_une_alternance_commencee_ne_passe_pas():
    assert france.lire_pass(_pass("Stage oublié", paru="lun 03/11/2025 - 09:00"), JOUR) == []
    assert france.lire_pass(_pass("Apprenti juriste", ident="A-2", date="2026-09-01T00:00:00+0200"), JOUR) == []
    (o,) = france.lire_pass(_pass("Analyste thématique", ident="A-2", paru="lun 01/06/2026 - 09:00", date="2027-09-01T00:00:00+0200"), JOUR)
    assert o["type"] == "alternance" and o["titre"] == "Analyste thématique (apprentissage)" and "début le 01/09/2027" in o["resume"]


def _public(titre, nature="Emploi ouvert aux titulaires et aux contractuels", ou="Rennes", texte="Description du poste : Tenir les comptes."):
    return (f"<item><title>2026-1234 - {titre}</title><link>https://choisirleservicepublic.gouv.fr/offre-emploi/1/?x=1</link><category>Finances/Comptable</category>"
            f"<category>{nature}</category><category>{ou}</category><description>{texte}</description><pubDate>Wed, 23 Dec 2026 10:00:00 Z</pubDate></item>")


def test_un_poste_reserve_aux_fonctionnaires_nest_pas_propose():
    assert france.lire_service_public(_public("Comptable", "Emploi ouvert uniquement aux titulaires"), JOUR) == []
    (o,) = france.lire_service_public(_public("Comptable"), JOUR)
    assert o["titre"] == "Comptable" and o["resume"].startswith("Lieu : Rennes. Poste public ouvert aux contractuels") and "?" not in o["url"]


def test_une_annonce_nationale_qui_ne_dit_pas_son_pays_nentre_pas_en_base():
    def offres():
        return [{"titre": "Enseignant de philosophie", "url": "https://e.test/1"}, {"titre": "Attaché de coopération", "url": "https://e.test/2", "pays": "mr"}]
    assert [o["titre"] for o in collecte.a_ranger(offres(), {"type": "emploi", "national": 1, "officiel": 1})] == ["Attaché de coopération"]
    assert len(collecte.a_ranger(offres(), {"type": "emploi"})) == 2, "un organisme international, lui, recrute partout"


def test_un_site_de_letat_ne_recoit_pas_plus_de_six_demandes_par_matin():
    for jour in range(7):
        du_jour = [s["url"] for s in catalogue.du_jour(jour)]
        assert sum("place-ep-recrute" in u for u in du_jour) <= 6, jour
        assert sum("pass.fonction-publique" in u for u in du_jour) == 2


# ── La bonne alternance ──────────────────────────────────────────────────────────────────────

_OFFRE = {"offer": {"title": "Boulanger H/F", "status": "Active", "description": "Pétrir et cuire.", "target_diploma": {"label": "CAP"},
                    "publication": {"expiration": "2027-02-01T00:00:00Z"}},
          "apply": {"url": "https://labonnealternance.apprentissage.beta.gouv.fr/x"}, "contract": {"start": "2027-01-15T00:00:00Z", "duration": 12},
          "workplace": {"name": "Fournil Essai", "location": {"address": "12 rue de la Paix 69003 Lyon"}}}


def test_une_offre_de_la_bonne_alternance_devient_une_annonce():
    (o,) = france.lire_lba({"jobs": [_OFFRE, {"offer": {}}, None]}, JOUR)
    assert (o["type"], o["pays"], o["organisme"], o["deadline_iso"]) == ("alternance", "fr", "Fournil Essai", "2027-02-01")
    assert o["resume"].startswith("Lieu : Lyon. Fournil Essai. CAP, 12 mois, début le 15/01/2027")
    assert france.lire_lba({"jobs": [_OFFRE]}, date(2027, 2, 2)) == [] and france.lire_lba("panne", JOUR) == [] and france.lire_lba({"jobs": None}, JOUR) == []


def test_sans_cle_aucun_appel(monkeypatch):
    monkeypatch.setattr(france, "LBA_API_KEY", "")
    monkeypatch.setattr(france, "http", lambda: pytest.fail("un appel sans clé"))
    assert asyncio.run(france.alternances(["boulanger"], ("lyon",))) == []


@pytest.mark.parametrize("statut, combien", [(200, 1), (401, 0), (500, 0)])
def test_lappel_porte_le_metier_et_la_ville(monkeypatch, statut, combien):
    vus = {}

    class Client:
        async def get(self, url, params=None, headers=None, **_):
            vus.update(params=params, cle=headers["Authorization"])
            return type("R", (), {"status_code": statut, "json": lambda self: {"jobs": [{**_OFFRE, "offer": {**_OFFRE["offer"], "publication": {}}}]}})()
    monkeypatch.setattr(france, "LBA_API_KEY", "essai")
    monkeypatch.setattr(france, "http", Client)
    assert len(asyncio.run(france.alternances(["boulanger"], ("paris",)))) == combien
    assert vus["cle"] == "Bearer essai" and "D1102" in dict(vus["params"])["romes"] and ("departements", "92") in vus["params"]
    assert "essai" not in str(vus["params"]), "la clé ne voyage pas dans l'adresse"


@pytest.mark.parametrize("metier, code", [("boulanger", "D1102"), ("comptable", "M1203"), ("cuisinier", "G1602"), ("coiffeuse", "D1202"), ("électricien", "F1602")])
def test_un_metier_trouve_son_code_officiel(metier, code):
    assert code in france.codes_rome((metier,))


def test_un_mot_qui_nest_pas_un_metier_nappelle_personne():
    assert france.codes_rome(()) == () and france.codes_rome(("xyzzy",)) == ()


def test_chaque_ville_lue_a_son_departement():
    assert {op.so.plie(v) for v in so.VILLES_ECRITES["fr"].split(";")} == set(france._DEPARTEMENTS)


# ── Reconnaître une alternance ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titre, attendu", [
    ("Alternant(e) chargé(e) de communication", "alternance"), ("Apprenti·e chargé·e de mission", "alternance"), ("Assistant comptable en alternance", "alternance"),
    ("Apprentice Electrician", "alternance"), ("Stage de fin d'études", "stage"), ("Chargé de développement de l'alternance", ""), ("Responsable du centre d'apprentissage", ""),
    ("Ingénieur apprentissage automatique", ""), ("Coordinateur des apprentis", ""), ("Manager Suivi, Évaluation, Redevabilité, Apprentissage", ""),
    ("Learning and Development Officer", "")])
def test_celui_qui_suit_les_alternants_a_un_emploi(titre, attendu):
    assert collecte.nature(titre, "") == attendu


@pytest.mark.parametrize("phrase, ou, attendu", [
    ("je cherche une alternance en informatique", "", True), ("un contrat pro en marketing", "", True), ("apprentissage en cuisine en France", "", True),
    ("un apprentissage en couture", "fr", True), ("un apprentissage en couture", "bj", False), ("cours d'apprentissage automatique en France", "", False)])
def test_au_benin_un_apprentissage_est_un_atelier(phrase, ou, attendu):
    lu = genres.lire(phrase, ou)
    assert bool(lu and lu.nom == "alternance") is attendu


@pytest.mark.parametrize("phrase, commande", [
    ("je cherche une alternance en informatique à Nice", "/mobilite alternance informatique Nice France"),
    ("alternance au Havre", "/mobilite alternance Le Havre France"),
    ("je suis à Lyon, je cherche une alternance en comptabilité", "/mobilite alternance comptabilité Lyon France"),
    ("un contrat d'apprentissage en cuisine à Bordeaux", "/mobilite alternance cuisine Bordeaux France"),
    ("stage en communication à Paris", "/mobilite stage communication Paris France"),
    ("je cherche un emploi de comptable à Parakou", "/mobilite emploi comptable Parakou Bénin")])
def test_la_ville_dite_reste_dans_la_recherche(phrase, commande):
    assert accueil.commande(accueil.lire(phrase)) == commande


def test_partir_ailleurs_efface_la_ville_ou_lon_vit():
    f = accueil.fusionner(accueil.lire("je vis à Cotonou"), accueil.lire("je cherche un stage en droit au Canada"))
    assert "Cotonou" not in accueil.commande(f) and "Canada" in accueil.commande(f)


@pytest.mark.parametrize("phrase, vise, vit", [
    ("je suis étudiant en licence de comptabilité à Cotonou, je veux faire une alternance en France", ["fr"], "bj"),
    ("étudiante à Cotonou, bourse en France", ["fr"], "bj"), ("je suis en master à Dakar, je cherche un stage au Bénin", ["bj"], "sn"),
    ("je travaille à Abidjan, emploi au Bénin", ["bj"], "ci"), ("je suis au chômage, un poste à Lomé ou à Accra", ["tg", "gh"], None),
    ("je suis comptable à Porto-Novo", ["bj"], "bj"), ("un visa étudiant au Canada ou en Belgique", ["ca", "be"], None)])
def test_ou_lon_vit_nest_pas_ou_lon_va(phrase, vise, vit):
    assert so.destinations(phrase) == vise and accueil.lire(phrase).get("vit") == vit
    if vit and vise != [vit]:
        assert list(rc.comprendre({}, phrase, "22997000001", "whatsapp").vises_large) == vise


def test_dire_ou_lon_vit_lemporte_sur_lindicatif_sans_changer_de_passeport():
    """Un Béninois installé à Lyon garde souvent son numéro du Bénin."""
    dem = rc.comprendre({}, "je suis à Lyon, je cherche un travail de serveur", "22997000001", "whatsapp")
    assert (dem.candidat["residence"], dem.candidat["iso"], dem.villes) == ("fr", "bj", ("lyon",))
    proche = rc.comprendre({}, "je suis à Lyon, un travail de serveur pour mon frère", "22997000001", "whatsapp", pour_un_tiers=True)
    assert proche.candidat["residence"] != "fr", "où vit celui qui écrit ne dit rien de son frère"


def test_un_serveur_de_lyon_nattend_pas_une_salle_du_benin():
    pool = [{**_o("Serveur en salle", "emploi", "bj"), "national": 0}, {**_o("Serveur H/F", "emploi", "fr"), "national": 0}]
    assert [o["pays"] for o in pertinence.classe(pool, ["serveur"], candidat={"iso": "fr", "residence": "fr"})] == ["fr"]
    assert [o["pays"] for o in pertinence.classe(pool, ["serveur"], candidat={"iso": "bj", "residence": "bj"})] == ["bj"]


def test_nice_nest_pas_un_compliment():
    assert "France" in langage.au_propre("un stage à Nice") and "France" not in langage.au_propre("I want a nice job")


def test_une_alternance_en_master_reste_une_alternance():
    for but in ("alternance", "stage"):
        profil = {"preferences": {"objectif": but}, "resume_profil": "Diplôme de licence, veut un master à l'université"}
        assert main._objectif_coherence(profil)["state"] == "ok", but
    assert main._objectif_cle("alternance") == "alternance" and main._accueil_prefs({"objectif": "alternance"})["objectif"] == "alternance"


# ── Chercher ─────────────────────────────────────────────────────────────────────────────────

def _o(titre, typ="alternance", pays="fr", ville="", **k):
    return {"titre": titre, "url": f"https://www.pass.fonction-publique.gouv.fr/offre/{abs(hash((titre, ville)))}", "resume": f"Lieu : {ville}. Service public." if ville else "Service public.",
            "type": typ, "scope": "both", "pays": pays, "officiel": 1, "national": 1, "deadline_iso": "", **k}


def test_la_ville_demandee_passe_devant():
    pool = [_o(f"Assistant comptable {i}", "emploi", ville=v) for i, v in enumerate(("Paris 12e", "Lyon", "Rennes"))]
    assert "Lyon" in pertinence.classe(pool, ["comptable"], vises={"fr"}, villes=("lyon",))[0]["resume"]
    assert len(pertinence.classe(pool, ["comptable"], vises={"fr"}, villes=("lyon",))) == 3, "les autres restent, après"


def test_un_poste_public_dun_autre_pays_est_loin():
    pool = [_o("Responsable comptable", "emploi"), {**_o("Responsable comptable à l'ONU", "emploi", "ke"), "national": 0}]
    assert pertinence.classe(pool, ["comptable"], candidat={"iso": "bj", "residence": "bj"})[0]["pays"] == "ke"


@pytest.mark.parametrize("but, types", [("alternance", ("alternance", "stage")), ("stage", ("stage",)), ("travailler", rc._TYPES_PAR_BESOIN["emploi"]), ("", None)])
def test_un_stage_voulu_ne_ramene_pas_un_poste_de_directeur(but, types):
    assert rc.types_voulus({"objectif": but}) == types


def test_serveur_cherche_une_salle_pas_une_infrastructure():
    pool = [_o(t, "emploi") for t in ("Serveur H/F", "Administrateur serveurs Linux", "Infrastructure systèmes et réseaux avec serveur")]
    assert [o["titre"] for o in pertinence.classe(pool, ["serveur"])] == ["Serveur H/F"]
    assert "Administrateur serveurs Linux" in [o["titre"] for o in pertinence.classe(pool, ["administrateur serveur"])]
    assert pertinence.classe([_o("Technicien réseaux électriques", "emploi")], ["informatique"]) == []


def _dit(phrase, offres, profil=None, user="22997000001"):
    dem = rc.comprendre(profil or {}, phrase, user, "whatsapp")
    return rc.rediger(dem, [rc._offre({"title": o["titre"], "url": o["url"], "content": o["resume"], "type": o["type"], "pays": o["pays"], "officiel": 1, "_feed": True}, dem)
                            for o in offres], lambda u, _tel_quel: u)[0]


def test_la_regle_du_sejour_est_dite_avant_de_postuler():
    m = _dit("alternance comptabilité France", [_o("Alternant comptable", ville="Paris 12e")])
    assert france.REGLES["alternance"][1] in m and m.count("À savoir") == 1
    # Un numéro français ne dit pas une nationalité : l'étudiant béninois à Lyon doit la lire aussi.
    assert france.REGLES["alternance"][1] in _dit("alternance comptabilité France", [_o("Alternant comptable")], user="33612345678")
    assert "À savoir" not in _dit("alternance comptabilité France", [_o("Alternant comptable")], {"preferences": {"nationalite": "française"}})
    assert "À savoir" not in _dit("comptable au Bénin", [_o("Comptable", "emploi", "bj")])


def test_une_ville_sans_annonce_se_dit():
    m = _dit("alternance comptabilité Lyon France", [_o("Alternant comptable", ville="Paris 12e")])
    assert "Aucune de ces annonces ne dit être à Lyon" in m and "📍 Paris 12e" in m
    assert "Aucune de ces annonces" not in _dit("alternance comptabilité Lyon France", [_o("Alternant comptable", ville="Lyon")])


def test_un_stage_propose_a_la_place_dune_alternance_le_dit():
    assert "proche mais pas « alternance »" in _dit("alternance comptabilité France", [_o("Stage en comptabilité", "stage")])


# ── Le site et la chaîne ─────────────────────────────────────────────────────────────────────

def _site(n, **k):
    base = {"id": f"a{n}", "created_at": "2026-12-27T05:00:00", "date": "2026-12-26", "organisme": "Service public français", "eligibles": "", "origine": ""}
    return {**_o(f"Assistant comptable numéro {n}", **k), **base, "url": f"https://www.pass.fonction-publique.gouv.fr/offre/{n}"}


def test_la_france_a_sa_page_et_ne_passe_pas_devant_le_benin():
    offres = op.choisir([_site(i, ville="Lyon") for i in range(4)] + [_site(9, typ="emploi", pays="bj")], JOUR)
    page = op.page(offres, "france/lyon", 1, JOUR)
    assert page["titre"] == "Offres à Lyon" and page["total"] == 4 and page["offres"][0]["lieu"] == "Lyon, France"
    assert op.page(offres, "france/alternances", 1, JOUR)["total"] == 4
    assert op.page(offres, "", 1, JOUR)["offres"][0]["lieu"] == "Bénin" and op.page(offres, "", 1, JOUR, "fr")["offres"][0]["lieu"].endswith("France")


@pytest.mark.parametrize("ville, dit", [("lyon", "à Lyon"), ("le havre", "au Havre"), ("ile-de-france", "en Île-de-France"), ("lome", "à Lomé")])
def test_une_ville_secrit_avec_sa_preposition(ville, dit):
    assert so.a_la_ville(ville) == dit


def test_la_chaine_ne_se_noie_pas_dans_les_postes_de_france():
    offres = op.choisir([_site(i) for i in range(40)] + [_site(99, typ="emploi", pays="bj")], JOUR)
    (message,) = op.pour_la_chaine(offres, JOUR)
    assert "1 nouvelle offre" in message and "🇫🇷 Et 40 autres offres en France" in message and message.count("/o/") == 1
    assert op.pour_la_chaine([o for o in offres if o["pays"] == "fr"], JOUR) == [], "une chaîne pour l'Afrique ne sonne pas pour la seule France"
    assert "🇫🇷" not in op.pour_la_chaine([o for o in offres if o["pays"] == "bj"], JOUR)[0]


def test_les_offres_du_matin_dun_alternant_viennent_aussi_de_letat(monkeypatch):
    demandes = []

    async def _alternances(mots, villes=()):
        demandes.append((list(mots), tuple(villes)))
        return [_o("Alternant boulanger", ville="Lyon", organisme="Fournil Essai")]

    async def _rien(*_a, **_k):
        return None
    monkeypatch.setattr(main.france, "alternances", _alternances)
    monkeypatch.setattr(main, "semantic_scores", _rien)
    monkeypatch.setattr(main.opp_store, "feedback_delta", lambda *_: 0)

    def matin(uid, **prefs):
        profil = {"preferences": {"mots_cles": "boulanger", **prefs}}
        return asyncio.run(main._choisir_ses_offres({"user_id": uid, "channel": "whatsapp", "profil": profil, "historique": []}, profil))
    assert [o["titre"] for o in matin("33612345678", objectif="alternance")] == ["Alternant boulanger"]
    matin("33612345678", objectif="alternance", pays_cibles="Lyon, France")
    assert demandes[1][1] == ("lyon",)
    matin("22997000001", objectif="travailler")
    matin("22997000001", objectif="alternance", pays_cibles="Canada")
    assert len(demandes) == 2, "on ne demande que pour qui cherche une alternance en France"
