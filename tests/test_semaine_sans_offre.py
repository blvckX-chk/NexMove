"""Une semaine sans offre : le bot le dit, et propose d'élargir (v4.92.1, décision du Propriétaire du 27/12/2026).

Depuis la v4.91.1, on n'envoie plus que ce qui correspond. Le revers : un infirmier au Bénin peut ne rien recevoir, et
croire que le bot l'a oublié. Les noms de personnes sont inventés.
"""
import asyncio
import copy
from datetime import datetime, timedelta, timezone

import pytest
from test_accueil_adaptatif import _sans_ia_ni_recherche  # noqa: F401  (fixture autouse)
from test_fil import _inscrit, _sans_quota  # noqa: F401  (fixture autouse)
from test_offres_du_matin import _cv, _offre, _parle, matin  # noqa: F401  (fixture)

import main
import sources_officielles as so

UID = "22901970400"
RIEN = "Rien de nouveau pour toi cette semaine"


def _il_y_a(jours):
    return (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat()


def _session(**plus):
    s = main.session_manager.get(UID)
    s.update(plus); main.session_manager.set(UID, s)
    return s


def _une_semaine_passe():
    s = main.session_manager.get(UID)
    _session(sans_offre={**s["sans_offre"], "depuis": _il_y_a(7)})


@pytest.fixture
def infirmier(matin, monkeypatch):  # noqa: F811
    matin.pool += [_offre("Comptable"), _offre("Infirmier de bloc", "tg"), _offre("Infirmier chef", "tg"), _offre("Infirmier de nuit", "bf"), _offre("Infirmier d'État", "ke")]
    matin.compte(UID, _cv(mots_cles="infirmier"), channel="telegram")
    # Comme en production : la liste est une copie, seul ce qui est enregistré reste.
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [copy.deepcopy(main.session_manager.get(UID))])
    assert matin.tournee() == {}                        # premier matin : dire « cette semaine » serait faux
    _session(sans_offre={**main.session_manager.get(UID)["sans_offre"], "depuis": _il_y_a(5)})
    assert matin.tournee() == {}
    _une_semaine_passe()
    return matin


def test_au_bout_dune_semaine_il_le_dit_et_propose(infirmier):
    texte = infirmier.tournee()[UID]
    assert RIEN in texte and "emploi · infirmier · Bénin" in texte and "/stop" in texte
    assert "J'élargis au Togo" in texte and "Infirmier de bloc" in texte and "Burkina" not in texte    # le pays qui en a le plus
    assert main.session_manager.get(UID)["profil"]["preferences"]["pays_cibles"] == "Bénin"
    assert infirmier.tournee() == {}                    # une fois par semaine, pas chaque matin


def test_un_oui_elargit_et_montre_tout_de_suite(infirmier):
    infirmier.tournee()
    msg, s = _parle(main.session_manager.get(UID), "oui")
    assert s["profil"]["preferences"]["pays_cibles"] == "Bénin, Togo"
    assert "C'est noté" in msg and "Infirmier de bloc" in msg and "Kenya" not in msg
    main.session_manager.set(UID, s)
    assert infirmier.tournee() == {}                    # déjà montrées : elles ne reviennent pas demain


def test_une_panne_apres_le_oui_ne_le_perd_pas(infirmier, monkeypatch):
    infirmier.tournee()

    async def _panne(*a):
        raise RuntimeError("base")
    monkeypatch.setattr(main, "_choisir_ses_offres", _panne)
    msg, s = _parle(main.session_manager.get(UID), "oui")
    assert "C'est noté" in msg and s["profil"]["preferences"]["pays_cibles"] == "Bénin, Togo"


def test_un_non_ne_change_rien_et_ne_se_redemande_pas(infirmier):
    infirmier.tournee()
    msg, s = _parle(main.session_manager.get(UID), "non")
    assert "je ne change rien" in msg and s["profil"]["preferences"]["pays_cibles"] == "Bénin"
    main.session_manager.set(UID, s); _une_semaine_passe()
    assert "J'élargis au Burkina Faso" in infirmier.tournee()[UID]
    _une_semaine_passe()
    assert "J'élargis au Kenya" in infirmier.tournee()[UID]
    _une_semaine_passe()
    texte = infirmier.tournee()[UID]                    # plus rien à proposer : il le dit sans question
    assert RIEN in texte and "J'élargis" not in texte and "profil_propose" not in main.session_manager.get(UID)


@pytest.mark.parametrize("etat", [
    {"relances_off": True}, {"notif": {"enabled": False}}, {"onboarding_complete": False}, {"relance_sent": _il_y_a(1)}, {"offres_le": _il_y_a(3)},
    {"awaiting_domain": True}, {"profil": _cv(mots_cles="couture")}, {"profil": _cv()},
], ids=lambda e: next(iter(e)))
def test_il_se_tait(infirmier, etat):
    _session(**etat)
    assert infirmier.tournee() == {}


def test_une_collecte_en_panne_ne_permet_pas_de_dire_jai_cherche(infirmier, monkeypatch):
    monkeypatch.setattr(main.surveillance, "etat", lambda nom: {"reussie": _il_y_a(4)})
    assert infirmier.tournee() == {}


def test_trois_fois_sans_reponse_puis_le_silence(infirmier):
    _session(derniere_activite=_il_y_a(30))
    recus = 0
    for _ in range(5):
        recus += len(infirmier.tournee()); _une_semaine_passe()
    assert recus == 3
    _session(derniere_activite=datetime.now(timezone.utc).isoformat())
    assert len(infirmier.tournee()) == 1                # elle est revenue : on reparle


def test_une_offre_qui_correspond_passe_devant(infirmier):
    infirmier.pool.append(_offre("Infirmier à Cotonou"))
    texte = infirmier.tournee()[UID]
    assert "Infirmier à Cotonou" in texte and RIEN not in texte
    assert infirmier.tournee() == {}


@pytest.mark.parametrize("derniere_reponse, recu", [("Voici la réponse.", True), ("Tu préfères Cotonou ou Parakou ?", False)])
def test_sur_whatsapp_il_attend_son_retour(infirmier, derniere_reponse, recu):
    _session(channel="whatsapp", dernier_recu=_il_y_a(5), derniere_activite=_il_y_a(5))
    assert infirmier.tournee() == {} and main.session_manager.get(UID)["retour_du"]
    _session(historique=[{"role": "assistant", "content": derniere_reponse}])
    asyncio.run(asyncio.wait_for(main._au_retour(UID, datetime.now(timezone.utc).isoformat()), 5))
    assert bool(infirmier.envois) is recu
    if recu:
        assert "J'élargis au Togo" in infirmier.envois[0][1]
        _, s = _parle(main.session_manager.get(UID), "oui")
        assert s["profil"]["preferences"]["pays_cibles"] == "Bénin, Togo"


def test_une_bourse_selargit_a_tous_les_pays(matin):  # noqa: F811
    matin.pool += [_offre("Bourse en agronomie", "jp", type="bourse")]
    matin.compte(UID, _cv(mots_cles="agronomie", objectif="bourse", pays_cibles="Maroc"), channel="telegram")
    matin.tournee(); _une_semaine_passe()
    assert "J'élargis à tous les pays" in matin.tournee()[UID]
    msg, _ = _parle(main.session_manager.get(UID), "oui")
    assert "Bourse en agronomie" in msg


def test_du_plus_proche_au_plus_loin():
    togo, *_, afrique = so.autour({"bj"})
    assert "tg" in togo and "ng" not in togo and "bj" not in afrique and "ke" in afrique
    assert "ga" in so.autour({"cm"})[0] and so.autour({"ca"})[0] <= so.zone_visee("Amérique") and so.autour(set()) == []
