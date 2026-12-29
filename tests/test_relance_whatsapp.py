"""Relancer sur WhatsApp après 24 h de silence, avec le modèle approuvé par Meta (v4.99.10). Noms et numéros inventés."""
import asyncio
import json
import pathlib
import re
from datetime import datetime, timedelta, timezone

import pytest

from test_retour_whatsapp import _ecrit, _notify, m  # noqa: F401
import accords
import channels
import main
import relance

NOW = datetime(2026, 12, 29, 7, tzinfo=timezone.utc)
OUI, NON = {"choix": "oui"}, {"choix": "non"}
QUI = "2290000071"


def _avant(**d):
    return (NOW - timedelta(**d)).isoformat()


@pytest.mark.parametrize("recu, deja, accord, attendu", [
    (_avant(days=4), None, OUI, True),
    (_avant(days=4), None, NON, False),
    (_avant(days=4), None, None, False),                                       # un silence n'est pas un accord
    (_avant(days=2), None, OUI, False),
    (_avant(days=61), None, OUI, False),
    ("", None, OUI, False),
    ("illisible", None, OUI, False),
    (_avant(days=9), {"le": _avant(days=6), "fois": 1}, OUI, False),
    (_avant(days=12), {"le": _avant(days=8), "fois": 1}, OUI, True),
    (_avant(days=40), {"le": _avant(days=8), "fois": 3}, OUI, False),          # trois rappels ignorés
    (_avant(days=4), {"le": _avant(days=5), "fois": 3}, OUI, True),            # elle a réécrit depuis
])
def test_qui_relancer(recu, deja, accord, attendu):
    assert relance.due(recu, deja, accord, NOW) is attendu


def test_le_compte_repart_quand_la_personne_reecrit():
    un = relance.suite(_avant(days=9), None, NOW - timedelta(days=5))
    deux = relance.suite(_avant(days=9), un, NOW)
    assert (un["fois"], deux["fois"]) == (1, 2)
    assert relance.suite(_avant(days=4), un, NOW)["fois"] == 1


@pytest.fixture
def modele(m, monkeypatch):  # noqa: F811
    partis, etat = [], {"ok": True, "alertes": []}

    async def _wa_modele(to, corps):
        partis.append((to, corps))
        return etat["ok"]

    async def _alerte(texte, **_k):
        etat["alertes"].append(texte)
    monkeypatch.setattr(main, "wa_modele", _wa_modele)
    monkeypatch.setattr(main, "_alert_admin", _alerte)
    monkeypatch.setattr(relance, "MODELE", "offres_en_attente")
    monkeypatch.setattr(relance, "PAR_MOIS", 10 ** 6)
    main.cache.rendre("_modele_refuse")
    m.partis, m.etat = partis, etat
    m.ok = lambda uid, choix="oui": main.accord_store.noter(uid, choix, accords.TEXTE, "whatsapp", "bouton")
    return m


def test_la_relance_part_une_fois_puis_le_bouton_remet_les_offres(modele):
    modele.compte(QUI, silence_h=96, offres=3)
    modele.ok(QUI)
    assert _notify()["relances_whatsapp"] == 1 and _notify()["relances_whatsapp"] == 0
    (to, corps), = modele.partis
    assert to == QUI and corps["name"] == "offres_en_attente" and not modele.recus
    assert corps["components"][0]["parameters"][0]["text"] == "3 nouvelles offres" and modele.attente(QUI) == 3
    boutons = [c["parameters"][0]["payload"] for c in corps["components"][1:]]
    _ecrit(QUI, brut={"type": "button", "button": {"payload": boutons[0], "text": "Voir les offres"}})
    recu, = modele.a(QUI)
    assert "Poste 0" in recu and "Poste 2" in recu and modele.attente(QUI) == 0
    _ecrit(QUI, brut={"type": "button", "button": {"payload": boutons[0]}})
    assert "ne sont plus ouvertes" in modele.a(QUI)[-1], "un second clic ne reste pas sans réponse"


def test_ne_plus_recevoir_arrete_pour_de_bon(modele):
    modele.compte(QUI, silence_h=96, offres=1)
    modele.ok(QUI)
    _notify()
    _ecrit(QUI, brut={"type": "button", "button": {"payload": modele.partis[0][1]["components"][2]["parameters"][0]["payload"]}})
    assert main.accord_store.dernier(QUI)["choix"] == "non" and accords.NON in modele.a(QUI)


@pytest.mark.parametrize("cas", ["sans modèle", "sans accord", "sans offre", "messenger", "plafond", "mineur", "silence demandé", "paiement"])
def test_rien_ne_part_et_rien_ne_se_paie(modele, monkeypatch, cas):
    plus = {"silence demandé": {"relances_off": True}, "mineur": {"profil": {"niveau": "Terminale", "preferences": {"objectif": "emploi"}}, "accueil": {"public": "eleve"}}}.get(cas, {})
    modele.compte(QUI, silence_h=96, offres=0 if cas == "sans offre" else 2, canal="messenger" if cas == "messenger" else "whatsapp", **plus)
    if cas != "sans accord":
        modele.ok(QUI)
    if cas == "sans modèle":
        monkeypatch.setattr(relance, "MODELE", "")
    if cas == "plafond":
        monkeypatch.setattr(relance, "PAR_MOIS", 0)
    if cas == "mineur":
        monkeypatch.setattr(accords, "mineur", lambda s: True)
    if cas == "paiement":
        main.cache.set(main.pannes._PREFIXE + main.WA_PAIEMENT, True, 60)
    assert _notify()["relances_whatsapp"] == 0 and not modele.partis


def test_un_refus_de_meta_previent_une_fois_et_ne_compte_pas(modele):
    modele.compte(QUI, silence_h=96, offres=1)
    modele.ok(QUI)
    modele.etat["ok"] = False
    assert _notify()["relances_whatsapp"] == 0 and _notify()["relances_whatsapp"] == 0
    refus = [a for a in modele.etat["alertes"] if "Meta a refusé" in a]          # `notify` prépare aussi la chaîne : une offre laissée par un autre test y suffit
    assert len(refus) == 1 and not modele.lu(QUI).get("relance_wa")


def test_ce_que_meta_recoit(monkeypatch):
    vus = []

    async def _envoi(corps):
        vus.append(corps)
        return True
    monkeypatch.setattr(channels, "wa_send", _envoi)
    assert asyncio.run(channels.wa_modele(QUI, relance.message(1)))
    assert vus[0]["type"] == "template" and vus[0]["to"] == QUI and "une nouvelle offre" in json.dumps(vus[0], ensure_ascii=False)


def test_le_guide_donne_un_modele_que_le_code_sait_remplir():
    guide = (pathlib.Path(main.__file__).resolve().parent.parent / "docs" / "GUIDE-WHATSAPP.md").read_text(encoding="utf-8")
    corps = re.search(r"\| Corps \| `([^`]+)`", guide)[1]
    msg = relance.message(3)["components"]
    assert corps.count("{{") == len(msg[0]["parameters"]) == 1 and not corps.startswith("{{") and not corps.endswith("}}")
    assert len(re.findall(r"\| Bouton \d, réponse rapide", guide)) == len(msg) - 1
