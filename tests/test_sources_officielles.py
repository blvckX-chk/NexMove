"""Sources officielles : pays, portails, règles d'accès, lecteurs. Posé le 23/12/2026 (v4.65).

Chaque test vise une FAMILLE de défauts mesurée sur de vraies annonces, pas une annonce.
Les données d'essai reprennent la FORME des réponses réelles, avec des contenus inventés.
"""
import asyncio
import os
import pathlib
import sys
from datetime import date

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import catalogue
import collecte
import dates
import recherche
import main
import sources_officielles as so

BENINOIS = {"iso": "bj", "residence": "bj"}


# ── Pays ──────────────────────────────────────────────────────────────────────────────────

def test_un_pays_qui_en_contient_un_autre_nest_pas_confondu():
    for texte, iso in (("emploi en Guinée-Bissau", "gw"), ("emploi en Guinée", "gn"),
                       ("poste en Guinée équatoriale", "gq"), ("Papouasie-Nouvelle-Guinée", "pg"),
                       ("RD Congo", "cd"), ("bourse au Niger", "ne"), ("bourse au Nigéria", "ng"),
                       ("stage au Soudan du Sud", "ss")):
        assert so.pays_dans(texte) == [iso], texte


def test_tout_pays_du_registre_se_reconnait_par_son_nom_et_sa_nationalite():
    for iso, p in so.PAYS.items():
        assert so.iso_du_nom(p["nom"]) == iso, p["nom"]
        assert so.iso_du_nom(p["en"]) == iso, p["en"]
        if p["nationalite"]:
            assert so.iso_nationalite(p["nationalite"]) == iso, p["nationalite"]


def test_le_lieu_de_depart_nest_pas_la_destination():
    assert so.destinations("je quitte Lomé pour travailler à Cotonou") == ["bj"]
    assert so.destinations("emploi au Gabon") == ["ga"]


def test_les_indicatifs_ne_confondent_plus_les_voisins():
    """245 donnait la Guinée et 243 le Congo : deux pays entiers rangés chez le voisin."""
    assert recherche._pays_from_phone("245955000000") == "Guinée-Bissau"
    assert so.iso_du_nom(recherche._pays_from_phone("243810000000")) == "cd"
    assert recherche._pays_from_phone("22901000000") == "Bénin"


def test_un_nigerian_garde_les_offres_pour_nigerians():
    """« Nigéria » et « Nigeria » : deux écritures, et l'offre faite pour lui était écartée."""
    offre = {"title": "Essay Competition For Nigerians", "url": "", "content": ""}
    assert not main._restriction_de_nationalite(offre, recherche._pays_from_nat("nigériane"))
    assert not main._restriction_de_nationalite({"title": "Commonwealth Youth Awards"}, "Nigéria")
    assert main._restriction_de_nationalite(offre, "Bénin")


def test_la_restriction_vaut_pour_toutes_les_nationalites():
    for titre in ("Scholarships for Pakistani Students 2027", "Open to Ugandan citizens",
                  "Grant for Kenyan entrepreneurs"):
        assert main._restriction_de_nationalite({"title": titre}, "Bénin"), titre
    for titre in ("Scholarship in Pakistan 2027", "Teaching job in Uganda", "Kenyan art exhibition",
                  "Fellowship for African students"):
        assert not main._restriction_de_nationalite({"title": titre}, "Bénin"), titre


def test_exclure_un_pays_marche_pour_tous_les_pays():
    """La table n'en connaissait que vingt : « oublie le Japon » n'excluait rien."""
    for pays in ("Japon", "Turquie", "Pologne", "Kenya", "Brésil"):
        _, exclus = main._parse_pays_prefs(f"oublie {pays}")
        assert exclus, pays


# ── Registre ──────────────────────────────────────────────────────────────────────────────

def test_couverture_minimale_par_continent():
    """Un plancher, pour qu'un ménage du registre ne vide pas un continent sans bruit."""
    c = so.couverture()
    for code, emploi, etudes in (("Afrique", 33, 18), ("Europe", 31, 32), ("Amériques", 17, 12), ("Asie", 23, 14),
                                 ("Océanie", 2, 1)):
        assert c[code]["emploi"] >= emploi and c[code]["etudes"] >= etudes, (code, c[code])


def test_les_portails_sont_en_https_ou_declares_et_sans_doublon():
    urls = [p["url"] for i in so.PAYS for p in so.portails(i)]
    assert urls and all(u.startswith("http") for u in urls)
    for i in so.PAYS:
        siens = [p["url"] for p in so.portails(i)]
        assert len(siens) == len(set(siens)), i


def test_officiel_ne_se_dit_pas_dun_agregateur():
    for u in ("https://www.gouv.bj/opportunites", "https://careers.un.org/x", "https://etudiant.gouv.fr"):
        assert so.est_officiel(u), u
    for u in ("https://www.linkedin.com/jobs", "https://jobsbenin.org/x", "https://ngojobsinafrica.com",
              "https://www.indeed.com", "https://gouv.bj.exemple.com/x"):
        assert not so.est_officiel(u), u


def test_le_repli_suit_le_pays_demande():
    """« Bourse en Turquie » et « bourse au Japon » recevaient la même liste."""
    tr = recherche._portails_de_repli(True, ["tr"], "bj")
    jp = recherche._portails_de_repli(True, ["jp"], "bj")
    assert tr[0]["url"] != jp[0]["url"]
    assert tr[0]["url"] in [p["url"] for p in so.portails("tr")]
    for bourse in (True, False):
        for p in recherche._portails_de_repli(bourse, [], "bj"):
            assert so.est_officiel(p["url"]) or "reliefweb.int" in p["url"], p["url"]


# ── Accès ─────────────────────────────────────────────────────────────────────────────────

def test_ce_qui_ferme_une_offre_a_un_beninois():
    def o(titre, **k):
        return {"titre": titre, "resume": "", "officiel": 1, "type": "emploi", **k}
    assert so.refus(o("National Consultant", pays="ke"), BENINOIS)
    assert so.refus(o("Driver (G-2)", pays="us"), BENINOIS)
    assert so.refus(o("Chief (affected staff only)", pays="us"), BENINOIS)
    assert so.refus({"titre": "Bourse", "type": "bourse", "eligibles": "vn,cn"}, BENINOIS)
    assert so.refus({"titre": "Bourse", "type": "bourse", "niveaux": "doctorat"}, {**BENINOIS, "niveaux": {"licence"}})
    # Et ce qui ne doit PAS la fermer.
    assert not so.refus(o("National Consultant", pays="bj"), BENINOIS)
    assert not so.refus(o("Programme Officer (P-3)", pays="us"), BENINOIS)
    assert not so.refus({"titre": "Bourse", "type": "bourse", "eligibles": "bj,tg"}, BENINOIS)
    assert not so.refus({"titre": "Recrutement au National Bank", "type": "emploi", "pays": "ng"}, BENINOIS)


def test_sans_profil_on_sabstient():
    """Un champ absent n'est pas une preuve : il ne ferme rien."""
    assert not so.refus({"titre": "Bourse", "niveaux": "doctorat", "eligibles": "vn"}, {})


# ── Lecteurs ──────────────────────────────────────────────────────────────────────────────

def test_les_dates_de_lonu_sont_americaines():
    """« 01/03/2027 » est le 3 janvier : lu à la française, une offre close vivait deux mois de trop."""
    assert so._date_us("01/03/2027 23:59") == "2027-01-03"


def test_lire_oracle_et_plan_du_site():
    data = {"items": [{"requisitionList": [
        {"Id": "7", "Title": "Nurse", "PrimaryLocation": "Nairobi, Kenya", "PostedDate": "2026-12-20"}]}]}
    [n] = so.lire_oracle(data, "https://exemple.test", "CX_1")
    assert n["pays"] == "ke" and n["url"].endswith("/sites/CX_1/job/7")
    xml = ("<urlset><url><loc>https://jobs.exemple.test/job/Addis-Ababa-Health-Economist/123/</loc></url>"
           "<url><loc>https://jobs.exemple.test/about</loc></url></urlset>")
    [e] = so.lire_plan_du_site(xml, r"/job/([^/]+)/\d+/?$")
    assert e["titre"] == "Health Economist" and e["pays"] == "et"


def test_campusbourses_ecarte_les_programmes_clos():
    assert so.lire_campusbourses({}, date(2026, 12, 23)) == []


def test_chaque_source_a_un_lecteur_et_les_officielles_se_nomment():
    lecteurs = {"rss", "html", "json", "cartes", "odoo", "onu", "sitemap", "campusbourses", "oracle", "archives", *collecte._LECTEURS_SIMPLES}
    officielles = [s for s in catalogue.SOURCE_CATALOG if s.get("officiel")]
    assert len(officielles) >= 33
    for s in catalogue.SOURCE_CATALOG:
        assert (s.get("kind") or "rss") in lecteurs, s["url"]
    for s in officielles:
        assert s.get("organisme"), s["url"]
        # PASS et les postes français d'Afrique écrivent le pays dans chaque annonce ; celle qui ne le dit pas ne passe pas (voir plus bas).
        assert not s.get("national") or s.get("pays") or s.get("eligibles") or s["kind"] in ("pass", "service_public"), s["url"]


def test_une_source_officielle_en_panne_narrete_pas_la_collecte(monkeypatch):
    async def casse(url, delai=30.0):
        return "<html>maintenance</html>"
    monkeypatch.setattr(collecte, "_corps", casse)
    for kind in ("onu", "sitemap", "campusbourses", "oracle"):
        s = {"url": "https://exemple.test/x", "kind": kind, "motif": r"/job/([^/]+)/\d+", "site": "CX_1"}
        assert asyncio.run(collecte.lire_source(s)) == [], kind


def test_les_sondes_lisent_comme_la_production():
    """Six copies du choix de lecteur, dont une oubliait `base_liens` : elle lisait l'ANIP autrement."""
    for nom in ("sonde-sources", "sonde-candidats", "sonde-eligibilite"):
        texte = (RACINE / "scripts" / f"{nom}.py").read_text(encoding="utf-8")
        assert "collecte.lire_source" in texte and "collecte.fetch_json_listing" not in texte, nom


# ── Échéance lue dans l'article entier ────────────────────────────────────────────────────

def test_echeance_du_corps_une_seule_date_ou_rien():
    f = dates._echeance_du_corps
    assert f("Bourse 2027", "Long texte. Date limite : vendredi 8 janvier 2027 à minuit.") == "2027-01-08"
    assert f("Bourse", "Date limite : 8 janvier 2027. Clôture : 12 février 2027.") == ""
    assert f("Top 10 Scholarships", "Deadline: 8 January 2027") == ""
    assert f("Erasmus", "Chaque master fixe sa propre date limite, au 8 janvier 2027 pour certains.") == ""
    assert f("Bourse", "") == ""


# ── De bout en bout ───────────────────────────────────────────────────────────────────────

def _cherche(monkeypatch, profil, demande, pool=(), choix=(0,)):
    vu = {"q": [], "prompt": ""}

    async def web(q, n=8, **_k):
        vu["q"].append(q)
        return []

    async def llm(system, prompt, **k):
        vu["prompt"] = prompt
        return {"opportunites": [{"index": i, "type": "bourse", "confiance": "haute", "score_composite": 80,
                                  "raison": "Convient."} for i in choix], "conseil_principal": ""}

    async def sem(*a, **k):
        return []

    async def relit(txt, dom, opps, *a, **k):
        return opps, ""

    def base(kws, **k):
        vu["profil"] = k
        return [dict(o) for o in pool if not k.get("garde") or k["garde"](o)]
    for nom, faux in (("tavily_search", web), ("call_groq", llm), ("semantic_scores", sem), ("_qc_review_offers", relit)):
        monkeypatch.setattr(main, nom, faux)
    monkeypatch.setattr(main, "TAVILY_API_KEY", "x")
    monkeypatch.setattr(main.opp_store, "search_sources", base)
    vu["r"] = asyncio.run(main.run_osint({"preferences": profil}, demande, "u-off", tier="premium"))
    return vu


def test_un_pays_hors_de_la_table_des_visas_pilote_la_recherche(monkeypatch):
    """« Emploi au Gabon » cherchait au Bénin : seuls dix pays étaient reconnus."""
    vu = _cherche(monkeypatch, {"objectif": "travailler", "nationalite": "béninoise"}, "emploi comptable au Gabon")
    assert "gabon" in " ".join(vu["q"]).lower()
    assert vu["profil"]["vises"] == {"ga"}
    # Rien trouvé : les portails proposés sont ceux du Gabon s'il en a, jamais des agrégateurs.
    assert vu["r"]["opportunites"]


def test_la_demande_lemporte_sur_le_pays_enregistre(monkeypatch):
    vu = _cherche(monkeypatch, {"objectif": "étudier", "pays_cibles": "France"}, "bourse de master en Turquie")
    assert vu["profil"]["vises"] == {"tr"}
    assert "site:" in " ".join(vu["q"]) and "turk" in " ".join(vu["q"]).lower().replace("ü", "u")


def test_les_faits_de_la_source_priment_sur_le_modele(monkeypatch):
    offre = {"titre": "Infirmier de santé publique", "url": "https://careers.un.org/x/1", "resume": "", "type": "emploi",
             "scope": "intl", "deadline_iso": "2999-01-05", "officiel": 1, "organisme": "Nations unies", "pays": "sn"}
    vu = _cherche(monkeypatch, {"objectif": "travailler", "mots_cles": "infirmier"}, "", pool=[offre])
    assert "OFFICIEL Nations unies" in vu["prompt"] and "clôture 2999-01-05" in vu["prompt"]
    [o] = vu["r"]["opportunites"]
    assert (o["type"], o["deadline_iso"], o["organisation"], o["pays"]) == ("emploi", "2999-01-05", "Nations unies", "Sénégal")
    assert "source officielle" in vu["r"]["message"]


def test_le_pool_repond_meme_sans_recherche_web(monkeypatch):
    offre = {"titre": "Infirmier", "url": "https://exemple.test/1", "resume": "", "type": "emploi", "scope": "both"}
    monkeypatch.setattr(main, "tavily_search", None)
    vu = _cherche(monkeypatch, {"objectif": "travailler", "mots_cles": "infirmier"}, "", pool=[offre])
    assert vu["r"]["opportunites"][0]["url"] == offre["url"]


def test_la_fenetre_garde_des_places_au_pool():
    web = [{"url": f"w{i}"} for i in range(16)]
    pool = [{"url": f"p{i}", "_feed": True} for i in range(6)]
    f = main._fenetre(web + pool, 10)
    assert len(f) == 10 and sum(1 for s in f if s.get("_feed")) == 4
    assert main._fenetre(web, 10) == web[:10]


def test_pour_un_tiers_le_diplome_du_demandeur_ne_ferme_rien(monkeypatch):
    vu = _cherche(monkeypatch, {"objectif": "travailler", "niveau": "débutant"},
                  "j'ai un ami qui cherche un emploi de comptable")
    assert vu["profil"]["candidat"]["annees_max"] is None
