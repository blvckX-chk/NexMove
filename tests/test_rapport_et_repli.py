"""Le rapport compte sa vraie période, et l'orientation ne redemande pas ce qui vient d'être dit (v4.99.2).

Rapport du 27/12/2026 : « 7 jours », 10 messages sans route annoncés, 4 montrés. Le taux était le total depuis le premier jour.
La même semaine rejouée sans modèle : une étudiante en santé publique s'entendait redemander trois fois où elle en était.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from test_opportunites import _profil

import main
import recherche as rc
import sources_officielles as so

JOUR = datetime.now(timezone.utc).date()


@pytest.fixture(autouse=True)
def _compteurs_vides():
    vider = lambda: main.opp_store.reset_counters([n for n in main.opp_store.get_counters() if n.startswith("routage_")])
    vider(); main._ROUTAGE_VU.update(vu=0, sans_route=0, acquit=0)
    yield
    vider(); main._ROUTAGE_VU.update(vu=0, sans_route=0, acquit=0)


def _compte(jours, vu, rates):
    d = JOUR - timedelta(days=jours)
    for nom, n in (("vu", vu), ("sans_route", rates)):
        main.opp_store.bump_counter(f"routage_{nom}", n)
        main.opp_store.bump_counter(f"routage_{nom}:{d}", n)
    main.opp_store.poser_compteur("routage_jours_depuis", d.toordinal())


def test_le_taux_du_rapport_porte_sur_sa_periode():
    _compte(40, 54, 6); _compte(3, 10, 4)
    un = main._rapport_testeurs(7).split("## 2.")[0]
    assert "**6/10**" in un and "4 sans route" in un and "Depuis le premier jour : 54/64 (84%)" in un and "pas complète" not in un
    assert "**54/64**" in main._rapport_testeurs(60)


def test_une_periode_a_moitie_comptee_le_dit():
    _compte(2, 5, 1)
    assert f"depuis le {JOUR - timedelta(days=2):%d/%m/%Y} seulement" in main._rapport_testeurs(7)
    assert "seulement" not in main._rapport_testeurs(1).split("## 2.")[0]


def test_un_message_compte_dans_le_total_et_dans_sa_journee():
    main._note_routage("vu"); main._note_routage("sans_route")
    assert main._routage_totaux() == {"vu": 1, "sans_route": 1, "acquit": 0} == main._routage_depuis(JOUR)[0]
    assert main._routage_depuis(JOUR - timedelta(days=7))[1] == JOUR
    assert main._routage_depuis(JOUR + timedelta(days=1))[0]["vu"] == 0


def test_la_remise_a_zero_vide_aussi_les_journees(monkeypatch):
    _compte(1, 5, 1); monkeypatch.setattr(main, "_ADMIN_IDS", {"99"})
    s = {"user_id": "99", "channel": "telegram", "chat_id": "99", "etape": "ACTIF", "profil": {}, "historique": [], "onboarding_complete": True}
    asyncio.run(main.process_text_message(s, "/misses reset"))
    assert not [n for n in main.opp_store.get_counters() if n.startswith("routage_")]


def test_une_semaine_sans_rien_n_envoie_pas_de_rapport(monkeypatch):
    envois = []

    async def _fichier(*a, **k):
        envois.append(a)
    monkeypatch.setattr(main, "deliver_file", _fichier); monkeypatch.setattr(main, "ADMIN_CHAT_ID", "99"); monkeypatch.setattr(main, "TELEGRAM_TOKEN", "x")
    monkeypatch.setattr(main, "_misses_recent", lambda n=20: [{"ts": (JOUR - timedelta(days=30)).isoformat(), "text": "vieux"}])
    vieux = (1, "u", "u", "[AVIS] vieux", "", (JOUR - timedelta(days=30)).isoformat())
    monkeypatch.setattr(main.opp_store, "list_contacts", lambda n=0: [vieux])
    _compte(30, 5, 1)
    assert asyncio.run(main.rapport_terrain(7, True))["envoye"] is False and not envois
    monkeypatch.setattr(main.opp_store, "list_contacts", lambda n=0: [(*vieux[:5], JOUR.isoformat())])
    assert asyncio.run(main.rapport_terrain(7, True))["envoye"] is True and len(envois) == 1


def test_plus_de_soixante_messages_dans_la_semaine_restent_comptes(monkeypatch):
    tous = [{"ts": f"{JOUR}T08:00:00", "text": f"phrase numéro {i}", "kind": "sans_route", "etape": "ACTIF"} for i in range(90)]
    monkeypatch.setattr(main, "_misses_recent", lambda n=20: tous[:n])
    assert "message(s) sur 90" in main._rapport_testeurs(7)


# ── L'orientation quand aucun modèle ne répond ──────────────────────────────────────────────

@pytest.fixture
def sans_modele(monkeypatch):
    async def _panne(*a, **k):
        raise RuntimeError("aucun modèle")

    async def _vide(*a, **k):
        return ""
    monkeypatch.setattr(main, "call_groq", _panne); monkeypatch.setattr(main, "_gen_text", _vide)


@pytest.mark.parametrize("canal", ("whatsapp", "messenger", "telegram"))
def test_elle_ne_redit_pas_trois_fois_ou_elle_en_est(sans_modele, canal):
    s = {"user_id": f"or-{canal}", "chat_id": f"or-{canal}", "channel": canal, "etape": "WELCOME", "profil": {}, "historique": [], "onboarding_complete": False}
    dits = []
    for t in ("Je suis étudiante en deuxième année de santé publique",
              "J'aimerais comprendre toutes les filières disponibles après une licence en santé publique polyvalente",
              "Et le master nutrition"):
        msg, s = asyncio.run(main.process_text_message(s, t)); dits.append(msg)
    assert all("Dis-moi où tu en es" not in m for m in dits)
    assert "santé publique" in dits[1] and "en études" in dits[1] and "« bourse santé publique" in dits[1] and "ne rien inventer" in dits[1]
    assert "nutrition" in dits[2] and dits[2] != dits[1] and "toujours pas" in dits[2]


def test_qui_na_rien_dit_est_interroge(sans_modele):
    msg = asyncio.run(main._orientation_reply({"profil": {}, "historique": []}, "aide-moi à choisir ma voie"))
    assert "Dis-moi où tu en es" in msg


def test_un_salarie_ne_recoit_pas_de_bourse(sans_modele):
    msg = asyncio.run(main._orientation_reply({"profil": {}, "historique": []}, "je suis comptable depuis 8 ans, je veux changer"))
    assert "en poste · comptable" in msg and "bourse" not in msg and "/testorientation" in msg


def test_le_test_deja_passe_n_est_pas_repropose(sans_modele):
    s = {"profil": {"profil_plus": {"orientation": {"riasec": "SIA"}}}, "historique": []}
    assert "/testorientation" not in asyncio.run(main._orientation_reply(s, "que faire après une licence en droit"))


def test_le_modele_lit_ce_qui_a_ete_dit_a_l_accueil():
    s = {"profil": {}, "accueil": {"dits": {"situation": "etudiant", "domaine": "santé publique"}}}
    assert "santé publique" in main._orient_memo_text(s) and "en études" in main._orient_memo_text(s)
    assert "santé" not in main._orient_memo_text({**s, "onboarding_complete": True})
    s["accueil"]["dits"]["tiers"] = True             # les faits d'un proche ne sont pas les siens
    assert "santé" not in main._orient_memo_text(s)


# ── Où déposer un projet ────────────────────────────────────────────────────────────────────

_LIEN = lambda u, tel_quel=False: u


@pytest.mark.parametrize(("demande", "oui", "non"), [
    ("un financement pour mon commerce", "vc4a.com", "unpartnerportal"),
    ("une subvention pour mon association", "unpartnerportal", "vc4a.com"),
    ("un financement pour mon ONG", "ec.europa.eu", "hub.africa"),
])
def test_un_projet_recoit_les_sites_ou_deposer(demande, oui, non):
    dem = rc.comprendre(_profil(), demande)
    offre = {"titre": "Prix des jeunes entreprises 2027", "url": "https://exemple.org/prix", "type": "financement", "_sans_note": True}
    avec = rc.rediger(dem, [offre], _LIEN)[0]
    seuls = rc.rediger(dem, rc.portails_de_secours(dem), _LIEN, etat="portails")[0]
    for msg in (avec, seuls):
        assert oui in msg and non not in msg and msg.count(oui) == 1
    assert "je ne lis pas ces sites" in avec and "officiel" not in seuls


def test_qui_cherche_un_emploi_ne_les_voit_pas():
    dem = rc.comprendre(_profil(), "emploi comptable au Bénin")
    for msg in (rc.rediger(dem, [], _LIEN)[0], rc.rediger(dem, rc.portails_de_secours(dem), _LIEN, etat="portails")[0]):
        assert "vc4a" not in msg and "unpartnerportal" not in msg


def test_ces_sites_ne_passent_pas_pour_officiels_et_ne_sont_pas_lus():
    import catalogue
    lus = str(catalogue.SOURCE_CATALOG)
    assert "vc4a.com" not in so.domaines_officiels() and "hub.africa" not in so.domaines_officiels()
    assert "vc4a.com" not in lus and "hub.africa" not in lus
