"""Offres prises chez l'employeur, annonces transmises, et recherche pour N'IMPORTE QUEL pays.

La demande du Propriétaire, le 23/12/2026 : contourner le blocage des sites écartés sans forcer
aucune porte, couvrir tous les continents, « pas seulement pour les recherches des Béninois »,
et savoir quoi faire des annonces trouvées sur LinkedIn.
"""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test")

import employeurs as emp
import catalogue
import collecte
import recherche
import main
import pertinence
import sources_officielles as so


# ── Les employeurs ──────────────────────────────────────────────────────────────────────────
def test_les_employeurs_sont_uniques_et_leur_logiciel_est_lu():
    cles = [(e["logiciel"], e["id"]) for e in emp.EMPLOYEURS]
    assert len(cles) == len(set(cles)) >= 70
    for e in emp.EMPLOYEURS:
        assert e["logiciel"] in emp.API and e["type"] in catalogue.TYPES_DE_SOURCE, e
    assert not any("smartrecruiters" in u or "linkedin" in u for u in emp.API.values())


@pytest.mark.parametrize("logiciel, brut", [
    ("greenhouse", {"jobs": [{"title": "Comptable", "absolute_url": "https://e.test/1",
                              "location": {"name": "Abidjan"}, "first_published": "2026-12-01T08:00:00Z"}]}),
    ("lever", [{"text": "Comptable", "hostedUrl": "https://e.test/1", "createdAt": 1796112000000,
                "country": "CI", "categories": {"location": "Abidjan"}}]),
    ("ashby", {"jobs": [{"title": "Comptable", "jobUrl": "https://e.test/1", "location": "Abidjan",
                         "publishedAt": "2026-12-01", "isListed": True}]}),
    ("recruitee", {"offers": [{"title": "Comptable", "careers_url": "https://e.test/1", "country_code": "CI",
                               "location": "Abidjan", "published_at": "2026-12-01 08:00:00 UTC"}]}),
    ("breezy", [{"name": "Comptable", "url": "https://e.test/1", "published_date": "2026-12-01T00:00:00Z",
                 "location": {"city": "Abidjan", "country": {"id": "CI", "name": "Ivory Coast"}}}]),
    ("workable", {"jobs": [{"title": "Comptable", "url": "https://e.test/1", "city": "Abidjan", "country": "Côte d'Ivoire",
                            "published_on": "2026-12-01"}]}),
])
def test_chaque_logiciel_rend_le_format_commun(logiciel, brut):
    (o,) = emp.lire({"logiciel": logiciel, "id": "x", "nom": "Exemple", "type": "emploi"}, brut)
    assert (o["titre"], o["url"], o["pays"], o["date"]) == ("Comptable · Exemple", "https://e.test/1", "ci", "2026-12-01")


def test_un_gros_employeur_montre_tous_ses_pays():
    """Les 40 premières offres de Zipline sont en Californie : Abidjan arrivait après la coupe."""
    jobs = [{"title": f"Engineer {i}", "absolute_url": f"https://e.test/{i}", "location": {"name": "Austin, TX"}}
            for i in range(200)]
    jobs.append({"title": "Comptable", "absolute_url": "https://e.test/ci", "location": {"name": "Abidjan"}})
    out = emp.lire({"logiciel": "greenhouse", "id": "x", "nom": "X", "type": "emploi"}, {"jobs": jobs})
    assert len(out) == emp.PAR_EMPLOYEUR and {"us", "ci"} == {o["pays"] for o in out}


def test_les_viviers_et_les_reponses_inattendues_ne_donnent_rien():
    e = {"logiciel": "greenhouse", "id": "x", "nom": "X", "type": "emploi"}
    assert emp.lire(e, {"jobs": [{"title": "Join our Talent Community", "absolute_url": "https://e.test/1"}]}) == []
    for casse in (None, "maintenance", {"error": 1}, [None, 3], {"jobs": None}):
        assert emp.lire(e, casse) == []


@pytest.mark.parametrize("lieu, iso", [
    ("Atlanta, Georgia", "us"), ("Austin, TX", "us"), ("Lagos", "ng"),
    ("Home based - Worldwide", ""), ("Nairobi, Kenya", "ke"), ("São Paulo, Brasil", "br"), ("Lille, fr", "fr"),
])
def test_le_pays_dun_lieu(lieu, iso):
    assert emp.pays_du_lieu(lieu) == iso


def test_un_employeur_en_panne_narrete_pas_les_autres(monkeypatch):
    async def corps(url, delai=30.0):
        if "moniepoint" in url:
            return "<html>maintenance</html>"
        return '{"jobs": [{"title": "Comptable", "absolute_url": "%s/1", "location": {"name": "Lagos"}}]}' % url
    async def sans_attente(_):
        return None
    monkeypatch.setattr(collecte, "_corps", corps)
    monkeypatch.setattr(main.asyncio, "sleep", sans_attente)
    out = asyncio.run(collecte.fetch_employeurs())
    assert len(out) >= 20 and not any(o["organisme"] == "Moniepoint" for o in out)


# ── Les voies trouvées pour les organismes écartés ─────────────────────────────────────────
def test_lunicef_se_lit_dans_son_plan_du_site():
    xml = ("<urlset><url><loc>https://jobs.unicef.org/en-us/jobs/security-manager-p-4-ft-063635-abuja-nigeria-wcar-nigeria"
           "</loc></url><url><loc>https://jobs.unicef.org/en-us/listing/</loc></url></urlset>")
    (o,) = so.lire_unicef(xml)
    assert o["pays"] == "ng" and o["titre"].startswith("Security manager P-4") and "063635" not in o["titre"]


def test_le_nhs_donne_la_cloture():
    xml = ("<nhsJobs><vacancyDetails><title>Midwife</title><employer>Exemple Trust</employer>"
           "<url>https://beta.jobs.nhs.uk/x/1</url><closeDate>2027-01-04T23:59:59</closeDate>"
           "<postDate>2026-12-20T00:00:00</postDate></vacancyDetails></nhsJobs>")
    (o,) = so.lire_nhs(xml)
    assert (o["titre"], o["deadline_iso"], o["pays"]) == ("Midwife · Exemple Trust", "2027-01-04", "gb")


def test_le_relais_de_lonu_se_dit_relais():
    """Le lien mène à unvacancies.org : le dire, sans laisser croire que c'est le PNUD."""
    xml = ("<item><title>Driver, Juba, South Sudan</title><link>https://unvacancies.org/jobs/1</link>"
           "<category>UNDP</category><description>Closes 7 January 2027. Conduite.</description>"
           "<schema:validThrough>2027-01-07T23:59:00Z</schema:validThrough></item>")
    (o,) = so.lire_unvacancies(xml)
    assert o["deadline_iso"] == "2027-01-07" and o["organisme"] == "UNDP (via unvacancies.org)"
    assert o["resume"] == "Conduite."


def test_le_plan_du_site_garde_les_plus_recentes():
    xml = "".join(f"<url><loc>https://x.test/job/poste-de-comptable-{i}/{i}</loc><lastmod>2026-12-{i:02}</lastmod></url>"
                  for i in range(1, 21))
    out = so.lire_plan_du_site(xml, r"/job/([^/]+)/\d+$", 3)
    assert [o["url"].rsplit("/", 1)[-1] for o in out] == ["20", "19", "18"]


def test_la_carte_ne_colle_plus_au_titre(monkeypatch):
    html = ('<a href="/jobs/chef-de-service-paie-12345/"><style>.a{color:red}</style>Chef de service paie EXEMPLE SARL '
            'Alger Aujourd\'hui</a><a href="fiche.aspx?id=7&amp;l=fr">Chargé de projet en agriculture</a>')

    class R:
        status_code, text = 200, html

    class C:
        async def get(self, *a, **k):
            return R()
    monkeypatch.setattr(collecte, "http", C)
    (o,) = asyncio.run(collecte.fetch_html_listing("https://x.test/l", r"/jobs/[a-z0-9-]+-\d{4,}/$",
                                               titre_adresse=r"/jobs/([a-z0-9-]+)-\d{4,}/$"))
    assert o["titre"] == "Chef de service paie" and "Alger" in o["resume"] and "color" not in o["resume"]
    (o,) = asyncio.run(collecte.fetch_html_listing("https://x.test/a/l", r"fiche\.aspx$", garde_requete=True))
    assert o["url"] == "https://x.test/a/fiche.aspx?id=7&l=fr"


def test_chaque_continent_a_des_sources_privees_ou_publiques():
    pays = {s["pays"] for s in catalogue.SOURCE_CATALOG if s.get("pays")}
    assert {"ng", "ke", "za", "ug", "cd", "sn", "mg", "zw", "dz", "gb", "se", "ca"} <= pays
    lieux = {emp._VILLES.get(v) for v in emp._VILLES}
    for continent in ("AF", "EU", "AM", "AS", "OC"):
        assert any(so.PAYS[i]["continent"] == continent for i in lieux if i in so.PAYS), continent


# ── N'importe quelle nationalité ────────────────────────────────────────────────────────────
def _profil(nat="", loc="", tel="", **prefs):
    return {"identite": {"localisation": loc, "telephone": tel}, "preferences": {"nationalite": nat, **prefs}}


@pytest.mark.parametrize("profil, uid, canal, vit, iso", [
    (_profil("sénégalaise", "Dakar, Sénégal"), "1", "telegram", "sn", "sn"),
    (_profil("haïtienne", "Port-au-Prince, Haïti"), "1", "telegram", "ht", "ht"),
    (_profil("indienne", "Mumbai, Inde"), "1", "telegram", "in", "in"),
    (_profil("camerounaise", "Dakar, Sénégal"), "1", "telegram", "sn", "cm"),
    (_profil(tel="+2250700000000"), "1", "telegram", "ci", "ci"),
    (_profil(tel="97000000"), "1", "telegram", "", ""),
    (_profil(), "22960000000", "whatsapp", "bj", "bj"),
    (_profil(), "22960000000", "telegram", "", ""),           # un identifiant Telegram n'est pas un numéro
])
def test_le_pays_vient_du_profil_jamais_dun_defaut(profil, uid, canal, vit, iso):
    c = main._candidat(profil, uid, canal)
    assert (c["residence"], c["iso"]) == (vit, iso)


def _o(titre, pays="", scope="both", **k):
    return {"titre": titre, "url": f"https://{k.pop('hote', 'a')}.test/{titre}", "resume": "", "type": "emploi",
            "scope": scope, "pays": pays, **k}


def test_local_veut_dire_chez_la_personne():
    pool = [_o("Comptable à Cotonou", "bj", "local", hote="a"), _o("Comptable à Dakar", "sn", hote="b")]
    def premier(iso):
        return pertinence.classe(pool, ["comptabilité"], prefer_scope="local",
                                 candidat={"iso": iso, "residence": iso})[0]["pays"]
    assert premier("sn") == "sn" and premier("bj") == "bj"


def test_un_pays_inconnu_ne_favorise_ni_nexclut_personne():
    pool = [_o("Comptable à Dakar", "sn", hote="b"), _o("Comptable à Lomé", "tg", hote="c")]
    assert len(pertinence.classe(pool, ["comptabilité"], candidat={"iso": "", "residence": ""})) == 2


def test_pas_de_visa_ferme_loffre_a_qui_vit_ailleurs():
    o = _o("Staff Nurse (NO SPONSORSHIP)", "gb")
    assert "visa" in so.refus(o, {"iso": "ng", "residence": "ng"})
    assert not so.refus(o, {"iso": "ng", "residence": "gb"})
    assert not so.refus(_o("Staff Nurse, visa sponsorship available", "gb"), {"iso": "ng", "residence": "ng"})


def test_le_golfe_sert_a_qui_vise_le_golfe():
    pool = [_o("Kitchen assistant", "fr", hote="b"), {**_o("Kitchen supervisor"), "resume": so.REGION_GOLFE}]
    def premier(vise):
        return pertinence.classe(pool, ["cuisine"], vises={vise}, candidat={"iso": "ph", "residence": "ph"})[0]["pays"]
    assert premier("qa") == "" and premier("fr") == "fr"


def test_le_filtre_couteux_ne_lit_que_ce_quon_sert():
    pool = [_o(f"Comptable {i}", hote=f"h{i}") for i in range(300)]
    vus = []
    assert len(pertinence.classe(pool, ["comptabilité"], garde=lambda o: vus.append(o) or True)) == 10
    assert len(vus) == 10


def test_adzuna_suit_les_pays_des_utilisateurs(monkeypatch):
    class Faux:
        def list_active(self):
            return [{"user_id": "1", "channel": "telegram", "profil": _profil("indienne", "Mumbai, Inde")},
                    {"user_id": "2", "channel": "telegram", "profil": _profil("sénégalaise", "Dakar", pays_cibles="Allemagne")},
                    {"user_id": "3", "channel": "telegram", "profil": None}]
    monkeypatch.setattr(main, "session_manager", Faux())
    assert {"in", "sn", "de"} <= set(main._pays_des_profils())


def test_un_pays_sans_table_a_quand_meme_ses_sites():
    assert recherche._sites_locaux("Madagascar") and recherche._sites_locaux("Pays-qui-n'existe-pas") == []


def test_plus_aucun_defaut_beninois_dans_la_recherche():
    import inspect
    src = inspect.getsource(main.run_osint) + inspect.getsource(main._candidat)
    assert 'or "béninoise"' not in src and 'or "bj"' not in src


def test_ranger_les_annonces_ne_bloque_pas_les_messages(monkeypatch):
    import threading
    fils = set()

    class Pool:
        def add_source(self, o):
            fils.add(threading.get_ident())
            return o["titre"] != "2"
    monkeypatch.setattr(main, "opp_store", Pool())
    assert asyncio.run(main._range_au_pool([{"titre": t} for t in "123"])) == 2
    assert threading.get_ident() not in fils


# ── LinkedIn et les annonces transmises ─────────────────────────────────────────────────────
@pytest.mark.parametrize("url, oui", [
    ("https://www.linkedin.com/jobs/view/123456789", True), ("https://lnkd.in/abc", True),
    ("https://fr.linkedin.com/posts/x", True), ("https://linkedin.com.exemple.test/x", False),
    ("https://notlinkedin.com/x", False),
])
def test_reconnaitre_linkedin(url, oui):
    assert emp.est_linkedin(url) is oui


def test_le_pistage_tombe_et_lidentifiant_reste():
    assert emp.nettoie_lien("https://www.linkedin.com/jobs/view/comptable-at-x-4012345678/?trk=abc") == \
        "https://www.linkedin.com/jobs/view/4012345678"
    assert emp.nettoie_lien("https://e.test/a?id=7&utm_source=li&fbclid=z") == "https://e.test/a?id=7"


def test_une_annonce_collee_devient_une_offre():
    o = emp.lire_annonce_collee("🚨 Nous recrutons !\n\nComptable confirmé à Dakar, Sénégal\nCDI, 3 ans.\n"
                                "https://lnkd.in/xyz\nPostuler : https://exemple.test/poste?utm_source=linkedin #emploi")
    assert (o["titre"], o["url"], o["pays"], o["type"]) == \
        ("Comptable confirmé à Dakar, Sénégal", "https://exemple.test/poste", "sn", "emploi")
    assert emp.lire_annonce_collee("https://www.linkedin.com/jobs/view/4012345678")["manque"] == "texte"
    assert emp.lire_annonce_collee("Comptable à Dakar")["manque"] == "lien"


def test_un_lien_linkedin_est_explique_sans_rien_telecharger_ni_debiter(monkeypatch):
    def interdit(*a, **k):
        raise AssertionError("ni quota ni téléchargement pour un lien qu'on sait fermé")
    monkeypatch.setattr(main, "_quota_or_credit", interdit)
    monkeypatch.setattr(collecte, "http", interdit)
    s = {"user_id": "u", "historique": [], "profil": {}}
    msg, _ = asyncio.run(main.audit_opportunity_link(s, "https://www.linkedin.com/jobs/view/4012345678"))
    assert "LinkedIn" in msg and "texte" in msg


def test_offre_collee_par_ladmin_de_bout_en_bout(monkeypatch):
    recues = []

    class Pool:
        def add_source(self, o):
            recues.append(o)
            return True
    monkeypatch.setattr(main, "_ADMIN_IDS", {"99"})
    monkeypatch.setattr(main, "opp_store", Pool())

    def envoie(texte):
        s = {"user_id": "99", "channel": "telegram", "historique": [], "profil": {}, "etape": "menu"}
        return asyncio.run(main.process_text_message(s, texte))[0]
    msg = envoie("/offre Nous recrutons !\nComptable confirmé à Dakar, Sénégal\nDate limite : 15 janvier 2027\n"
                 "https://exemple.test/poste?utm_source=linkedin")
    assert "ajoutée" in msg and "Sénégal" in msg
    assert (recues[0]["url"], recues[0]["pays"], recues[0]["deadline_iso"]) == \
        ("https://exemple.test/poste", "sn", "2027-01-15")
    assert "LinkedIn" in envoie("/offre https://www.linkedin.com/jobs/view/4012345678") and len(recues) == 1
    envoie("/offre emploi | Maçon à Cotonou | https://exemple.test/m?fbclid=1 | Chantier | local")
    assert (recues[1]["url"], recues[1]["pays"], recues[1]["scope"]) == ("https://exemple.test/m", "bj", "local")
