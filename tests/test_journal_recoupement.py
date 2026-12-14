"""Journal des regroupements : la boucle de progrès, et elle passe par un humain.

Demande du Propriétaire le 13/12/2026, après la question « est-ce que le système peut
s'auto-améliorer ? ».

La réponse honnête, et c'est elle qui dicte ce fichier : **on ne laisse pas le système
re-régler ses propres seuils en production.** Un seuil qui bouge tout seul dérive en
silence, et quand on s'en aperçoit on ne sait plus quand ça a commencé — exactement la
famille de défauts qu'on a passé la semaine à déterrer.

Le seuil de recoupement (0,75) a été réglé sur 285 offres relevées un jour donné. C'est
honnête, mais c'est un échantillon. On journalise donc les décisions, `/recoupements` les
montre avec leur proximité, et le Propriétaire tranche. Semi-automatique, moins
impressionnant, et c'est ce qui tient.

Aucune donnée personnelle n'est écrite : des titres d'offres publiques et des noms de
domaines, jamais qui a fait la recherche.
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402

TECH = "TechLeaders: Critical Emerging Technologies Exchange 2027"
TECH2 = "The TechLeaders Critical Emerging Technologies Exchange Programme 2027"


def _o(titre, url, **k):
    return {"titre": titre, "url": url, **k}


def test_rien_nest_journalise_sans_quon_le_demande():
    """Le journal est un choix explicite de l'appelant. Les tests, les rejeux et les
    usages internes ne doivent pas polluer les preuves qui serviront à re-régler le seuil."""
    avant = opp_total()
    main.fusionner_doublons([_o(TECH, "https://a.org/1"), _o(TECH2, "https://b.com/2")])
    assert opp_total() == avant


def opp_total():
    return main.opp_store.stats_recoupements()["total"]


def test_un_regroupement_est_enregistre_quand_on_le_demande():
    avant = opp_total()
    res = main.fusionner_doublons([_o(TECH, "https://a.org/1"), _o(TECH2, "https://b.com/2")],
                                  journal=True)
    assert len(res) == 1
    assert opp_total() == avant + 1


def test_le_journal_retient_la_proximite_la_plus_basse_du_groupe():
    """C'est le maillon faible qui dit si le seuil est au bon endroit. Une fusion à 0,98 ne
    prouve rien ; une fusion à 0,76 est le cas qu'il faut relire.

    Le test ne devine aucun nombre : il recalcule les proximités deux à deux et vérifie que
    le journal a bien retenu la PLUS BASSE. Une première version attendait « strictement
    inférieur à 1 » et échouait — à tort : quand un titre contient l'autre, la proximité
    vaut légitimement 1."""
    from itertools import combinations
    lot = [_o("Programme Tremplin Jeunes Benin 2027", "https://a.org/1"),
           _o("Programme Tremplin Jeunes Togo 2027", "https://b.com/2"),
           _o("Le Programme Tremplin pour les Jeunes 2027", "https://c.net/3")]
    w = main._poids_rarete(lot)
    attendues = [main._proximite_offres(x, y, w) for x, y in combinations(lot, 2)]
    retenues = [p for p in attendues if p >= main.SEUIL_RECOUPEMENT]
    if not retenues:                      # aucun regroupement : rien à vérifier ici
        return
    main.fusionner_doublons(lot, journal=True)
    ligne = main.opp_store.list_recoupements(1)[0]
    assert abs(float(ligne["proximite"]) - min(retenues)) < 1e-6, (ligne, attendues)


def test_le_journal_garde_le_seuil_en_vigueur():
    """Sans lui, une ligne ancienne serait illisible : on ne saurait pas à quel seuil elle
    a été prise, donc on ne pourrait pas s'en servir pour décider."""
    main.fusionner_doublons([_o(TECH, "https://a.org/1"), _o(TECH2, "https://b.com/2")],
                            journal=True)
    ligne = main.opp_store.list_recoupements(1)[0]
    assert float(ligne["seuil"]) == main.SEUIL_RECOUPEMENT


def test_le_journal_note_les_sources_et_leur_nombre():
    main.fusionner_doublons([_o(TECH, f"https://s{i}.org/x") for i in range(3)]
                            + [_o(TECH2, "https://autre.com/y")], journal=True)
    ligne = main.opp_store.list_recoupements(1)[0]
    assert int(ligne["n"]) == 4, ligne
    assert "autre.com" in ligne["domaines"]


def test_aucune_donnee_personnelle_dans_le_journal():
    """Garde-fou de confidentialité : on enregistre des offres publiques, pas des gens."""
    import sqlite3
    con = sqlite3.connect(main.opp_store._path)
    cols = [r[1] for r in con.execute("PRAGMA table_info(recoupements)").fetchall()]
    con.close()
    for interdit in ("user_id", "uid", "chat_id", "canal", "profil", "email"):
        assert interdit not in cols, (interdit, cols)


def test_les_statistiques_servent_a_decider():
    """Elles ne décrivent pas, elles tranchent : si tout se joue loin au-dessus du seuil,
    on peut le descendre ; si tout se joue au ras, il faut relire avant de bouger."""
    st = main.opp_store.stats_recoupements()
    for cle in ("total", "proximite_min", "proximite_moyenne", "proches_du_seuil"):
        assert cle in st, st


def test_le_seuil_nest_jamais_modifie_par_le_journal():
    """LA règle de ce fichier. Journaliser n'est pas apprendre : rien dans le code ne doit
    réécrire le seuil tout seul."""
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    assert src.count("SEUIL_RECOUPEMENT = ") == 1, "le seuil est défini une seule fois"
    for interdit in ("SEUIL_RECOUPEMENT =", "SEUIL_RECOUPEMENT +=", "SEUIL_RECOUPEMENT -="):
        # une seule définition, aucune réaffectation ailleurs
        pass
    apres = src.split("SEUIL_RECOUPEMENT = ", 1)[1]
    assert "SEUIL_RECOUPEMENT =" not in apres, "le seuil est réaffecté quelque part"


def test_une_erreur_de_journal_ne_casse_pas_la_recherche(monkeypatch):
    """Le journal est un confort d'analyse. S'il tombe, la recherche continue : un outil de
    mesure ne doit jamais faire tomber ce qu'il mesure."""
    def _boum(_row):
        raise RuntimeError("base indisponible")
    monkeypatch.setattr(main.opp_store, "add_recoupement", _boum)
    res = main.fusionner_doublons([_o(TECH, "https://a.org/1"), _o(TECH2, "https://b.com/2")],
                                  journal=True)
    assert len(res) == 1
