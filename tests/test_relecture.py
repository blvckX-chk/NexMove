"""v5.5 : la réponse du conseiller est relue par le code avant de partir.

Les réponses sont inventées, écrites comme un modèle en écrit. Aucune IA n'est appelée : on vérifie ce que la relecture voit, ce qu'elle laisse
passer, et ce que la personne reçoit quand le modèle recommence.
"""
import asyncio
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main
import relecture as rl
from db import cache

JEU = [d for d in map(json.loads, (Path(__file__).parent / "jeu_relecture.jsonl").read_text(encoding="utf-8").splitlines()) if "q" in d]
# Première lecture, avant correction : lot 2 à 22 sur 23 (une fausse alerte), lot 3 à 17 sur 18 (un oubli).
AUJ = date(2026, 12, 31)
VILLES = frozenset({"benin", "cotonou", "calavi", "parakou"})


def _vus(reponse, question="", lu="", avant=(), connu=None):
    return rl.defauts(reponse, question, lu, avant, connu, VILLES, AUJ)


@pytest.mark.parametrize("d", JEU, ids=lambda d: f"lot{d['lot']}-{d['q'][:30]}")
def test_la_relecture_voit_juste(d):
    vus = _vus(d["r"], d["q"], d["lu"], (d["avant"],) if d.get("avant") else (), d.get("connu"))
    assert {v.code for v in vus} == set(d["voit"])


def test_les_textes_ecrits_a_la_main_passent():
    """Ce que l'équipe écrit elle-même est la meilleure mesure des fausses alertes : ni promesse, ni statistique, ni date sans source."""
    import rubriques
    textes = [t for t in _chaines(vars(rubriques)) if len(t) > 80]
    assert len(textes) > 20
    fautes = [(v.code, t[:80]) for t in textes for v in rl.graves(_vus(t)) if v.code in ("promesse", "pourcentage", "vide", "combien")]
    assert not fautes


def _chaines(x, vu=None):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if not str(k).startswith("__"):
                yield from _chaines(v)
    elif isinstance(x, (list, tuple, set, frozenset)):
        for v in x:
            yield from _chaines(v)


def test_les_positions_designent_la_bonne_phrase():
    """Accents, emoji et ligatures : la version sans accents a la même longueur, sinon on retirerait la phrase d'à côté."""
    for t in ("Éléonore, déjà œuvre « ça » ’ … 🙏 ﬁn", "🇧🇯 *Été* à 3\u202f000 F"):
        assert len(rl._plie(t)) == len(t)
    r = "🙏 Désolé pour l'attente. 85 % des élèves réussissent. Révise un peu chaque soir."
    assert rl.reparer(r, _vus(r)) == "🙏 Désolé pour l'attente. Révise un peu chaque soir."


def test_un_calcul_nest_pas_une_invention():
    lu = "Utilisateur: 60 000 F par mois, loyer 25 000 F"
    assert not _vus("Il te reste 35 000 F.", "", lu)
    assert not _vus("Sur un an, ça fait 720 000 F.", "", lu)
    assert [v.code for v in _vus("Compte 47 300 F de charges.", "", lu)] == ["montant"]


def test_reparer_garde_une_question_et_signale_un_montant():
    r = "La couture se lance chez soi. Compte 150 000 F de matériel.\n\nTu as déjà une machine ? Tu es dans quelle ville ?"
    fait = rl.reparer(r, _vus(r))
    assert fait.count("?") == 1 and "déjà une machine" in fait and fait.endswith(rl.MONTANT_DE_MEMOIRE.strip())


def test_reparer_ne_rend_pas_un_reste_illisible():
    r = "85 % des candidats réussissent."
    assert rl.reparer(r, _vus(r)) == ""


# ── Dans la conversation ─────────────────────────────────────────────────────────────────────
@pytest.fixture
def ia(monkeypatch):
    vu = {"appels": [], "json": {}, "texte": ""}

    async def _ia(system, user, **k):
        vu["appels"].append((system, user, k))
        return vu["json"] if k.get("json_mode", True) else vu["texte"]
    monkeypatch.setattr(main, "call_groq", _ia)
    return vu


def _session(*echanges, canal="whatsapp"):
    s = {"user_id": "22900000002", "chat_id": "2", "channel": canal, "etape": "ACTIVE", "historique": [], "cv_parsed": False, "onboarding_complete": True,
         "profil": {"identite": {"nom": "Paul Essai"}, "preferences": {"objectif": "travailler", "pays_cibles": "Bénin", "niveau": "bac"}}}
    for qui, quoi in echanges:
        main._push(s, "user" if qui == "elle" else "assistant", quoi)
    return s


def _dit(s, t):
    return asyncio.run(main.process_text_message(s, t))[0]


def _relectures(ia):
    return [a for a in ia["appels"] if "DÉFAUTS" in a[1]]


def test_une_bonne_reponse_part_telle_quelle_sans_second_appel(ia):
    ia["json"] = {"lu": {"demande": "savoir si une bourse se rembourse"}, "message": "Non, une bourse ne se rembourse pas. C'est ce qui la distingue d'un prêt."}
    assert _dit(_session(), "une bourse ça se rembourse ?") == ia["json"]["message"]
    assert not _relectures(ia)


@pytest.mark.parametrize("canal", ["whatsapp", "telegram", "messenger"])
def test_un_defaut_est_rendu_une_fois_au_modele(ia, canal):
    ia["json"] = {"message": "Oui, 85 % des diplômés trouvent un emploi en six mois."}
    ia["texte"] = "Oui, le secteur embauche, surtout ceux qui ont déjà un projet à montrer."
    assert _dit(_session(canal=canal), "l'informatique ça recrute vraiment ?") == ia["texte"]
    (_, demande, _), = _relectures(ia)
    assert "statistique inventée" in demande and "85 %" in demande


def test_si_le_modele_recommence_la_phrase_sort(ia):
    ia["json"] = {"message": "Le secteur embauche des débutants. 85 % trouvent un emploi en six mois. Montre un premier projet."}
    ia["texte"] = "Le secteur embauche des débutants. 90 % trouvent un emploi vite. Montre un premier projet."
    assert _dit(_session(), "l'informatique ça recrute vraiment ?") == "Le secteur embauche des débutants. Montre un premier projet."
    assert len(_relectures(ia)) == 1


def test_sans_seconde_reponse_on_le_dit(ia):
    ia["json"], ia["texte"] = {"message": "Je vais contacter l'entreprise et je reviens vers toi."}, ""
    assert _dit(_session(), "tu peux leur demander si c'est encore ouvert ?") == main._SECOURS_QUESTION


def test_ce_quil_reflechit_ne_sort_jamais(ia):
    ia["json"] = {"lu": {"demande": "SECRET1", "sait": "SECRET2", "ressent": "SECRET3", "manque": "SECRET4"}, "message": "Oui, avec le bac tu peux postuler."}
    s = _session()
    rep = _dit(s, "est-ce que je peux postuler avec le bac ?")
    assert "SECRET" not in rep and "SECRET" not in json.dumps(s, ensure_ascii=False)


def test_les_jours_restants_sont_ceux_de_loffre(ia):
    s = _session(("elle", "je cherche du travail"), ("bot", "Voici une offre."))
    fin = (datetime.now(timezone.utc).date() + timedelta(days=8)).isoformat()
    main._attach_feedback(s, [{"titre": "Agent de transit", "organisation": "Transit Baobab", "url": "https://a.test/2", "deadline_iso": fin}])
    ia["json"], ia["texte"] = {"message": "Elle ferme dans 3 jours."}, "Elle ferme dans 8 jours. Prépare ton CV ce soir."
    assert _dit(s, "il me reste combien de temps pour la 1 ?") == ia["texte"]


def test_lorientation_est_relue_aussi(ia):
    ia["json"], ia["texte"] = {"reponse": "Inscris-toi à l'Institut Karité de Gestion, très réputé.", "memo": {}}, "Vise un BTS en gestion : deux ans, avec un stage."
    assert "Karité" not in _dit(_session(), "/orientation je veux faire de la gestion")


def test_le_bilan_compte_sans_rien_montrer(ia):
    for cle in cache.cles("_relecture:"):
        cache.set(cle, 0, 60)
    ia["json"], ia["texte"] = {"message": "Oui, 85 % des diplômés trouvent un emploi."}, "Oui, le secteur embauche des débutants."
    _dit(_session(), "l'informatique ça recrute vraiment ?")
    ligne = main._bilan_relecture()
    assert "*1*, réécrites : *1*" in ligne and "statistique inventée 1" in ligne and "informatique" not in ligne


def test_la_reflexion_vient_avant_la_reponse():
    """Un modèle écrit dans l'ordre. « lu » après « message » ne servirait à rien."""
    source = Path(main.__file__).read_text(encoding="utf-8")
    assert re.search(r'JSON: \{\{\{relecture\.FORME_LU\},\{confidences\.FORME_RETENIR\},"action"', source)
    assert re.search(r"relecture\.FORME_LU \+ \",\" \+ confidences\.FORME_RETENIR \+ ',\"reponse\"", source)
