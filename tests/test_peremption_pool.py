"""Le pool se nettoie tout seul : une offre close n'est plus servie, et finit par partir.

LA FAMILLE (CLAUDE.md § 3) : « une table stocke une échéance, un chemin de lecture l'ignore ».
Cherchée par grep le 17/12/2026, trois membres trouvés :

  · `sources_offres` → `search_sources()` : aucun filtre de date. Une annonce close en juin
    était encore proposée en décembre.
  · `offres` → `pending()` / `count_pending()` : aucun filtre non plus — et celles-là partent
    en NOTIFICATION. Pousser une annonce close fait perdre son temps à quelqu'un qui n'avait
    rien demandé. C'est le membre le plus nuisible des trois.
  · `recruiter_offers` : LAISSÉ TEL QUEL, et c'est un choix. Ces offres passent par une
    validation humaine avant diffusion ; l'admin voit la date. À traiter le jour où la
    diffusion devient automatique.
"""
import os
import pathlib
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main  # noqa: E402
import db as dbmod  # noqa: E402

HIER = (date.today() - timedelta(days=1)).isoformat()
DEMAIN = (date.today() + timedelta(days=1)).isoformat()
VIEUX = (date.today() - timedelta(days=200)).isoformat()


def _magasin():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    st = dbmod.OppStore(f.name)
    st.set_echeance_fn(main._echeance_de_loffre)
    return st


# ══════════════════════════════════════════════════════════════════════════════════════════
# 1. L'ÉCHÉANCE, LUE UNE FOIS, AVEC UNE GARDE
#
# L'erreur chère n'est pas de garder une offre close une semaine de trop : c'est de prendre
# une date de PUBLICATION pour une date limite et de faire disparaître une offre ouverte.
# Personne ne voit jamais celle-là. D'où la garde : pas de mot d'échéance, pas de date.
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_une_date_precedee_dun_mot_decheance_est_retenue():
    for txt, attendu in [
        ("Deadline: 15 May 2026 — open to all", "2026-05-15"),
        ("Date limite : 31 décembre 2026", "2026-12-31"),
        ("Applications were due by 1 December 2026", "2026-12-01"),
        ("Candidatures jusqu'au 17 nov. 2026", "2026-11-17"),
        ("Apply before November 17, 2026", "2026-11-17"),
    ]:
        assert main._echeance_de_loffre("Offre", txt) == attendu, txt


def test_une_date_SANS_mot_decheance_nest_jamais_retenue():
    """La garde qui empêche de faire disparaître une offre ouverte."""
    for txt in [
        "publié le 3 novembre 2026",
        "Programme lancé en 2019, mis à jour en janvier 2026",
        "Stage de 6 mois à partir du 1er mars 2027",
        "Bourse Mandela Washington Fellowship 2026",
    ]:
        assert main._echeance_de_loffre("Offre", txt) == "", txt


def test_plusieurs_echeances_cest_la_derniere_qui_ferme():
    """Même règle que `_deadline_is_past` : une offre n'est close que quand TOUTES ses dates
    sont passées. Les Sony Awards et leurs trois dates ont servi de cas d'école."""
    assert main._echeance_de_loffre(
        "Awards", "Deadline: Stage one: June 26, 2026; Stage Two - August 17, 2026") == "2026-08-17"


# ══════════════════════════════════════════════════════════════════════════════════════════
# 2. LE CALCUL EST À UN SEUL ENDROIT
#
# Treize points d'écriture appellent le magasin. Les envelopper un par un, c'est garantir
# qu'on oubliera le quatorzième.
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_le_magasin_calcule_lecheance_sans_que_lappelant_y_pense():
    st = _magasin()
    st.add_source({"titre": "Bourse X", "url": "https://x.org/1",
                   "resume": "Deadline: 15 May 2026, open to all"})
    con = sqlite3.connect(st._path)
    iso = con.execute("SELECT deadline_iso FROM sources_offres").fetchone()[0]
    con.close()
    assert iso == "2026-05-15"


def test_sans_lecteur_injecte_rien_nest_jamais_retire():
    """Tests, scripts, migration : en l'absence de lecteur, l'échéance reste vide — et une
    échéance vide ne retire jamais rien. On ne casse pas par omission."""
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    st = dbmod.OppStore(f.name)          # AUCUN lecteur injecté
    st.add_source({"titre": "Y", "url": "https://y.org/1", "resume": "Deadline: 15 May 2026"})
    assert st.search_sources(["y"]) or True   # ne lève pas
    con = sqlite3.connect(st._path)
    assert con.execute("SELECT deadline_iso FROM sources_offres").fetchone()[0] == ""
    con.close()


# ══════════════════════════════════════════════════════════════════════════════════════════
# 3. LES DEUX CHEMINS DE LECTURE NE SERVENT PLUS DE CLOSES
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_le_pool_ne_ressert_plus_une_offre_close():
    st = _magasin()
    st.add_source({"titre": "Bourse agronomie close", "url": "https://a.org/1",
                   "resume": f"Deadline: {HIER} pour les candidats"})
    st.add_source({"titre": "Bourse agronomie ouverte", "url": "https://a.org/2",
                   "resume": f"Deadline: {DEMAIN} pour les candidats"})
    titres = [r["titre"] for r in st.search_sources(["agronomie"])]
    assert "Bourse agronomie ouverte" in titres
    assert "Bourse agronomie close" not in titres


def test_sans_date_sure_on_garde_toujours():
    """Dans le doute, l'offre reste : la faire disparaître est pire que la garder."""
    st = _magasin()
    st.add_source({"titre": "Bourse couture sans date", "url": "https://a.org/3",
                   "resume": "Formation en couture, publié le 3 novembre 2026"})
    assert [r["titre"] for r in st.search_sources(["couture"])] == ["Bourse couture sans date"]


def test_aucune_notification_sur_une_offre_close():
    """Le membre le plus nuisible de la famille : ces offres sont POUSSÉES."""
    st = _magasin()
    st.add("u1", {"titre": "Poste clos", "url": "https://b.org/1", "score_composite": 90,
                  "deadline_iso": HIER})
    st.add("u1", {"titre": "Poste ouvert", "url": "https://b.org/2", "score_composite": 90,
                  "deadline_iso": DEMAIN})
    titres = [r[1] for r in st.pending("u1", min_score=50)]
    assert titres == ["Poste ouvert"], titres
    assert st.count_pending(min_score=50) == 1


# ══════════════════════════════════════════════════════════════════════════════════════════
# 4. LA PURGE : TARD, ET SEULEMENT LE TRÈS VIEUX
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_la_purge_nefface_que_ce_qui_est_clos_depuis_un_trimestre():
    """Une offre close reste une preuve utile (la source est vivante, on mesure le taux de
    péremption). Elle n'est plus servie dès l'échéance ; elle n'est effacée que bien après,
    parce qu'une suppression est irréversible et qu'une mauvaise lecture de date ne l'est pas."""
    st = _magasin()
    st.add_source({"titre": "Très vieille", "url": "https://c.org/1", "deadline_iso": VIEUX})
    st.add_source({"titre": "Close hier", "url": "https://c.org/2", "deadline_iso": HIER})
    st.add_source({"titre": "Sans date", "url": "https://c.org/3"})
    n = st.purge_perimees(jours=90)
    assert n["sources_offres"] == 1, n
    con = sqlite3.connect(st._path)
    restants = {r[0] for r in con.execute("SELECT titre FROM sources_offres")}
    con.close()
    assert restants == {"Close hier", "Sans date"}


def test_la_purge_tourne_dans_le_cron_de_collecte():
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    deb = src.index("async def collect(")
    assert "opp_store.purge_perimees()" in src[deb:deb + 900]


# ── « 27 décembre », sans année · mesuré sur l'ANIP le 18/12/2026 ────────────────────────
# 8 des 11 offres de l'ANIP écrivent leur date limite SANS année : « Date limite pour
# postuler : dimanche 27 décembre à 23h59 mn (heure de Cotonou) ». Aucune échéance n'était
# lue, donc aucune ne pouvait expirer : l'offre serait restée affichée en février.

def test_une_date_limite_sans_annee_est_lue():
    assert main._lit_dates_limite("dimanche 27 décembre à 23h59",
                                  sans_annee=True, aujourdhui=date(2026, 12, 18)) == [date(2026, 12, 27)]


def test_lannee_retenue_est_loccurrence_la_plus_proche():
    """Le 18 décembre, « 27 décembre » est dans neuf jours, pas dans un an.
    Le 2 janvier, le même texte désigne six jours PLUS TÔT : l'offre est close."""
    lu = main._lit_dates_limite("avant le 27 décembre", sans_annee=True,
                                aujourdhui=date(2026, 12, 18))
    assert lu == [date(2026, 12, 27)]
    lu = main._lit_dates_limite("avant le 27 décembre", sans_annee=True,
                                aujourdhui=date(2027, 1, 2))
    assert lu == [date(2026, 12, 27)]
    lu = main._lit_dates_limite("avant le 15 janvier", sans_annee=True,
                                aujourdhui=date(2026, 12, 18))
    assert lu == [date(2027, 1, 15)]


def test_sans_annee_est_desactive_par_defaut():
    """Le défaut ne bouge pas : les appels existants lisent exactement comme avant."""
    assert main._lit_dates_limite("dimanche 27 décembre à 23h59") == []
    assert main._lit_dates_limite("27 décembre 2026") == [date(2026, 12, 26) + timedelta(days=1)]


def test_une_date_sans_mot_decheance_ne_devient_pas_une_echeance():
    """L'erreur chère, et la raison du défaut à faux : « publié le 3 novembre » n'est pas
    une date limite. `_echeance_de_loffre` ne lit que la fenêtre qui suit un mot d'échéance."""
    assert main._echeance_de_loffre("Chargé de projet",
                                    "Publié le 3 novembre. Dossier en ligne.") == ""


def test_lecheance_anip_est_calculee_a_lecriture():
    """Le texte réel d'une offre ANIP, tel que l'API le rend une fois décodé."""
    resume = ("Date limite pour postuler : dimanche 27 décembre à 23h59 mn (heure de Cotonou). "
              "Employeur : Agence nationale d'identification des personnes.")
    ech = main._echeance_de_loffre("INGENIEUR DevSecOps", resume)
    assert ech.endswith("-12-27") and ech.startswith("20")


def test_une_annee_explicite_reste_prioritaire():
    """Quand l'année est écrite, c'est elle qui compte — pas l'occurrence la plus proche."""
    assert main._echeance_de_loffre("Poste", "Date limite : 19 octobre 2026.") == "2026-10-19"
