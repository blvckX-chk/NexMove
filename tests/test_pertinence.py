"""Classement du pool pour une personne (api/pertinence.py). Posé le 23/12/2026 (v4.65)."""
import os
import pathlib
import sys
import time
from datetime import datetime, timedelta, timezone

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import db
import pertinence as p


def _o(titre, n=0, **k):
    return {"titre": titre, "url": f"https://site{n}.test/{abs(hash(titre))}", "resume": "", "type": "emploi",
            "scope": "both", "officiel": 0, "pays": "", **k}


def _titres(offres, mots, **k):
    return [o["titre"] for o in p.classe(offres, mots, **k)]


def test_un_metier_francais_trouve_son_annonce_anglaise():
    """Le public n'est pas informaticien : la table couvre ses métiers, et dans les deux langues."""
    for mot, annonce in (("infirmière", "Migration Health Nurse"), ("sage-femme", "Midwife at a clinic"),
                         ("maçon", "Bricklayer needed"), ("couture", "Tailor wanted"), ("chauffeur", "Light Vehicle Driver"),
                         ("comptable", "Senior Accountant"), ("agronomie", "Field Agronomist"),
                         ("électricien", "Electrician, night shift"), ("logistique", "Supply Chain Officer"),
                         ("cuisine", "Cook for a canteen"), ("enseignant", "Primary School Teacher"),
                         ("Nurse", "Recrutement d'une infirmière")):
        offres = [_o("Senior Tax Lawyer", 1), _o(annonce, 2), _o("Museum Curator", 3)]
        assert _titres(offres, [mot])[:1] == [annonce], mot


def test_les_mots_du_genre_et_des_pays_ne_classent_rien():
    for mot in ("emploi", "bourse", "travail", "Bénin", "en France", "stage international"):
        assert p.termes([mot]) == [], mot


def test_un_mot_contenu_dans_un_autre_ne_compte_pas():
    assert _titres([_o("Relationship Manager at Mogo Finance", resume="hybrid mode")], ["couture"]) == []
    assert _titres([_o("Account Manager, MedTech")], ["comptabilité"]) == []


def test_lemployeur_nest_pas_le_metier():
    comptable = _o("Recrutement d'un comptable pour la Société de la Logistique des Événements", 1)
    logisticien = _o("UN (01) LOGISTICIEN (H/F)", 2, resume="")
    assert _titres([comptable, logisticien], ["logistique"])[0] == logisticien["titre"]
    assert _titres([comptable, logisticien], ["comptabilité"]) == [comptable["titre"]]


def test_le_domaine_complete_mais_ne_remplit_pas():
    offres = [_o(f"Health Data Clerk {i}", i) for i in range(12)]
    assert len(_titres(offres, ["sage-femme"])) <= 3


def test_un_organisme_qui_publie_en_masse_ne_prend_pas_tout():
    masse = [{**_o(f"Accountant {i}"), "url": f"https://careers.un.org/{i}"} for i in range(500)]
    r = p.classe(masse + [_o("Comptable à Cotonou", 9, pays="bj")], ["comptable"], candidat={"iso": "bj"})
    assert sum("careers.un.org" in o["url"] for o in r) <= 3
    assert r[0]["titre"] == "Comptable à Cotonou"


def test_le_pays_demande_passe_devant():
    offres = [_o("Comptable", 1, pays="bj"), _o("Comptable senior", 2, pays="ga")]
    assert _titres(offres, ["comptable"], vises={"ga"}, candidat={"iso": "bj"})[0] == "Comptable senior"
    assert _titres(offres, ["comptable"], candidat={"iso": "bj"})[0] == "Comptable"


def test_une_offre_fermee_ne_prend_pas_la_place_dune_offre_ouverte():
    """Le filtre passait après la coupe à dix : dix offres fermées, et la personne ne recevait rien."""
    fermees = [_o(f"Bourse de droit {i}", i, type="bourse", eligibles="vn") for i in range(20)]
    ouverte = _o("Bourse de droit public", 99, type="bourse", eligibles="bj,tg")
    refuses = []
    r = p.classe(fermees + [ouverte], ["droit"], candidat={"iso": "bj"}, limite=10, refuses=refuses)
    assert [o["url"] for o in r] == [ouverte["url"]] and len(refuses) == 20


def test_une_bourse_tous_domaines_sert_tout_le_monde():
    b = _o("Bourse chinoise 2027-2028", type="bourse", tous_domaines=1)
    assert _titres([b], ["droit"]) == [b["titre"]]


def test_langue_demandee():
    es = _o("Consultor para el desarrollo de datos")
    assert _titres([es], ["données", "data"], langues={"fr", "en"}) == []
    assert p.langue_du_titre("Chargée de mission pour la santé") == "fr"
    # Relevés dans la base le 26/12/2026 : servis à des gens qui ne lisent ni l'allemand ni l'espagnol.
    assert p.langue_du_titre("Customer Care Agent Deutschland (m/w/d)") == "de"
    assert p.langue_du_titre("Desarrollador Full-Stack (React, Python, Django)") == "es"
    assert p.langue_du_titre("Pessoa Engenheira de Software Sênior") == "pt"
    assert p.langue_du_titre("Project Manager - Sourcing Excellence W/M/X - Permanent") == "en", "mention d'une entreprise française"
    assert "de" in p.langues_lues("Français", "allemand B2") and "de" not in p.langues_lues("")
    assert p.langues_lues("Français uniquement") == {"fr"}
    assert p.langues_lues("") == {"fr", "en"}


def test_teletravail_hors_de_propos_pour_un_metier_dici():
    r = [{**_o("Electrician Estimator"), "url": "https://jobicy.com/1"}, _o("Electrician", 2, pays="bj")]
    assert _titres(r, ["électricien"], prefer_scope="local", candidat={"iso": "bj"})[0] == "Electrician"


def test_trier_le_pool_reste_rapide():
    """Serveur modeste, deux processus. Mesuré à 120 ms au pire sur 2 200 vraies annonces ; le
    plafond est large pour ne pas dépendre de la machine d'intégration."""
    offres = [_o(f"Programme Officer {i} for regional coordination", i, resume="x " * 120) for i in range(3000)]
    p.classe(offres, ["développeur", "data"])
    t = time.perf_counter()
    p.classe(offres, ["développeur", "data"])
    assert time.perf_counter() - t < 2


# ── Dans la base ──────────────────────────────────────────────────────────────────────────

def _base(tmp_path):
    return db.OppStore(str(tmp_path / "t.db"))


def test_tout_le_pool_est_lu_et_pas_les_80_dernieres(tmp_path):
    st = _base(tmp_path)
    st.add_source(_o("Couturière à Cotonou", 1))
    for i in range(120):
        st.add_source(_o(f"Political Affairs Officer {i}", 2))
    assert [o["titre"] for o in st.search_sources(["couture"])] == ["Couturière à Cotonou"]


def test_le_type_est_filtre_avant_la_coupe(tmp_path):
    st = _base(tmp_path)
    for i in range(30):
        st.add_source(_o(f"Formation couture {i}", i, type="formation"))
    st.add_source(_o("Couturière", 99))
    assert [o["titre"] for o in st.search_sources(["couture"], types=("emploi",))] == ["Couturière"]


def test_les_faits_officiels_survivent_a_la_base(tmp_path):
    st = _base(tmp_path)
    st.add_source(_o("Nurse", officiel=1, organisme="OIM (ONU)", eligibles="bj,tg", niveaux="master", pays="sn"))
    [o] = st.search_sources(["infirmier"])
    assert (o["officiel"], o["organisme"], o["eligibles"], o["niveaux"], o["pays"]) == (1, "OIM (ONU)", "bj,tg", "master", "sn")


def test_une_annonce_sans_date_disparait_quand_la_source_ne_la_publie_plus(tmp_path):
    import sqlite3
    st = _base(tmp_path)
    it = _o("Couturière")
    assert st.add_source(it) is True
    vieux = (datetime.now(timezone.utc) - timedelta(days=60)).date().isoformat()
    con = sqlite3.connect(tmp_path / "t.db")
    con.execute("UPDATE sources_offres SET vu_le=?, created_at=?", (vieux, vieux)); con.commit(); con.close()
    assert st.search_sources(["couture"]) == []
    # La source la publie de nouveau : elle redevient servie, sans être comptée comme neuve.
    assert st.add_source(it) is False
    assert len(st.search_sources(["couture"])) == 1


def test_une_cloture_repoussee_est_prise_en_compte(tmp_path):
    st = _base(tmp_path)
    it = _o("Couturière", deadline_iso="2999-01-01")
    st.add_source(it)
    st.add_source({**it, "deadline_iso": "2999-02-01"})
    assert st.search_sources(["couture"])[0]["deadline_iso"] == "2999-02-01"


# ── Le pays de la personne d'abord (v4.99.8) ──
# Le poids d'un mot dépend du nombre d'annonces qui le portent : à quatre annonces, « commerce » est partout et ne distingue plus rien.
_AUTRES = [_o(f"Museum Curator {i}", 100 + i, pays="za") for i in range(60)]


def test_un_poste_de_son_pays_passe_avant_un_poste_au_loin_mieux_tourne():
    """« Du travail dans le commerce », de Cotonou, rendait d'abord « International Trade », au Mexique (29/12/2026)."""
    offres = [_o("Commerce international, commerce et marketing", 1, pays="mx"), _o("Agent Commercial", 2, pays="cm"),
              _o("Employé de commerce", 3, pays="ci"), _o("La maison Essai recrute des commerciaux en boutique", 4, pays="bj")]
    for iso, attendu in (("bj", ["bj", "ci"]), ("ci", ["ci", "bj"]), ("ga", ["cm"]), ("mx", ["mx"])):
        r = [o["pays"] for o in p.classe(offres + _AUTRES, ["commerce"], candidat={"iso": iso})]
        # Le Mexique n'arrive plus derrière : au loin et hors du continent, on ne complète que si rien n'est ouvert plus près (31/12/2026).
        # Et dans l'autre sens : à qui vit au Mexique, une boutique de Cotonou n'est pas un complément (31/12/2026).
        assert r[:len(attendu)] == attendu and (r == ["mx"] if iso == "mx" else set(r) <= {"bj", "ci", "cm"} and len(r) == 3), iso


def test_le_domaine_chez_soi_passe_avant_le_metier_exact_au_loin():
    offres = [_o("Chauffeur", 1, pays="td"), _o("Responsable logistique", 2, pays="bj"), _o("Chauffeur poids lourd", 3, pays="bj")]
    assert [o["url"] for o in p.classe(offres + _AUTRES, ["chauffeur"], candidat={"iso": "bj"})] == [offres[i]["url"] for i in (2, 1, 0)]
    beaucoup = [_o(f"Responsable logistique {i}", 10 + i, pays="bj") for i in range(8)]
    r = p.classe(beaucoup + [offres[0]] + _AUTRES, ["chauffeur"], candidat={"iso": "bj"})
    assert [o["pays"] for o in r] == ["bj", "bj", "bj", "td"], "le domaine complète, il ne remplit pas, même chez soi"


def test_viser_un_pays_ou_le_travail_a_distance_leve_la_regle():
    offres = [_o("Comptable", 1, pays="bj"), _o("Comptable senior", 2, pays="ca")]
    assert p.classe(offres, ["comptable"], candidat={"iso": "bj"}, vises=["ca"])[0]["pays"] == "ca"
    for plus in ({"vises": ["ca"]}, {"a_distance": True}):
        assert all("_palier" not in o for o in p.classe(offres, ["comptable"], candidat={"iso": "bj"}, **plus))
    assert all("_palier" not in o for o in p.classe(offres, ["comptable"])), "sans savoir où elle vit, rien n'est loin"


def test_une_bourse_ne_recule_pas_parce_quelle_est_ailleurs():
    offres = [_o("Bourse en informatique", 1, type="bourse", pays="fr"), _o("Informaticien", 2, pays="ke")]
    assert p.classe(offres, ["informatique"], candidat={"iso": "bj"})[0]["type"] == "bourse"


def test_chaque_pays_dafrique_a_des_voisins():
    import sources_officielles as so
    seuls = [i for i, x in so.PAYS.items() if x["continent"] == "AF" and not so.proches({i})]
    assert set(seuls) <= {"eg", "er", "sd"}, seuls
    assert "bj" not in so.proches({"bj"}) and {"tg", "ne", "bf", "ng"} <= so.proches({"bj"}) and so.proches({"fr"}) == set()


def test_dire_le_metier_dans_le_texte_ne_fait_pas_perdre_de_points():
    """« Comptables », dont le texte dit « comptabilité », valait moitié moins que la même annonce sans texte : la première lecture trouvée l'emportait
    sur la meilleure. Qui cherchait « comptabilité » ne la recevait pas le matin (01/01/2027)."""
    [terme] = p.termes(["comptabilité"])
    assert terme.force("comptables", "bac+3 en comptabilite") == terme.force("comptables", "") > terme.force("caissiere", "notions de comptabilite") > 0


def test_un_domaine_dit_dun_mot_trouve_ses_postes():
    for domaine, poste in (("logistique", "Magasinier"), ("conduite", "Chauffeur"), ("btp", "Conducteur de travaux"), ("banque", "Chargé de clientèle"), ("santé", "Infirmier"), ("vente", "Vendeuse")):
        assert p.classe([{"titre": poste, "type": "emploi", "pays": "bj", "url": "", "resume": ""}], [domaine], vises={"bj"}, voisins=False), domaine
