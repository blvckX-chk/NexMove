"""Le site tient ensemble : un seul menu, aucun lien mort, rien de fictif (v4.99.5).

Le 29/12/2026, l'accueil faisait 23 écrans de téléphone et huit onglets, les autres pages n'avaient qu'un lien de retour, et la
première chose montrée était une liste d'offres inventées. Ces tests gardent la réorganisation : le menu vient d'un seul fichier,
chaque lien mène quelque part, et une adresse déjà publiée dans un post continue de marcher.
"""
import os
import pathlib
import re
import subprocess
import sys

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import main

WEB = RACINE / "web"
PAGES = sorted(p for p in WEB.glob("*.html") if p.name != "admin.html" and not p.name.startswith("google"))
ACCUEIL = (WEB / "index.html").read_text(encoding="utf-8")


def _lire(p):
    return p.read_text(encoding="utf-8")


def _corps(html):
    return html.split("<!-- /cadre:entete -->")[1].split("<!-- cadre:pied -->")[0]


def test_le_menu_et_le_pied_sont_a_jour_partout():
    r = subprocess.run(["node", str(RACINE / "scripts" / "gen-cadre.mjs"), "--verifie"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "./cadre.mjs" in _lire(RACINE / "vigie" / "offres.mjs"), "les pages d'offres doivent prendre le même menu"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_aucun_lien_interne_ne_mene_nulle_part(page):
    html = _lire(page)
    for lien in re.findall(r'(?:href|src)="([^"]+)"', html):
        if re.match(r"https?:|mailto:|data:", lien) or "' +" in lien:
            continue
        chemin, _, ancre = lien.partition("#")
        if re.match(r"/(?:wa|tg)/\w|/chaine$|/offres(?:[/?]|$)", chemin):       # vigie/liens.mjs et vigie/offres.mjs
            continue
        assert not chemin.endswith(".html"), f"{lien} : cette forme répond par une redirection, à chaque clic"
        cible = page if not chemin else WEB / "index.html" if chemin == "/" else WEB / chemin.lstrip("/")
        cible = cible if cible.is_file() else cible.with_suffix(".html")
        assert cible.is_file(), f"{page.name} → {lien}"
        assert not ancre or f'id="{ancre}"' in _lire(cible), f"{page.name} → {lien} : ancre absente"


def test_les_adresses_deja_publiees_marchent_encore():
    """Des posts, des affiches et des messages pointent vers ces ancres. Quatre sont restées sur l'accueil, cinq ont leur page."""
    for ancre in ("prix", "faq", "temoignages", "contact", "comment"):
        assert f'id="{ancre}"' in ACCUEIL, ancre
    deplacees = dict(re.findall(r"(\w+):'(/[^']+)'", ACCUEIL.split("var page={")[1].split("}")[0]))
    assert set(deplacees) == {"recruteurs", "testeurs", "soutenir", "orientation", "fonctions"}
    for ancre, ou in deplacees.items():
        assert f'id="{ancre}"' not in ACCUEIL, f"#{ancre} est sur l'accueil ET redirigée"
        chemin, _, cible = ou.partition("#")
        assert not cible or f'id="{cible}"' in _lire(WEB / f"{chemin[1:]}.html"), ou
    assert ACCUEIL.index("location.replace") < ACCUEIL.index("<body>"), "la redirection doit précéder l'affichage"


def test_l_accueil_reste_court():
    """Six parties et un dernier appel. Ce qui n'y tient pas a sa page."""
    assert len(re.findall(r"<section\b", ACCUEIL)) <= 7
    assert len(re.findall(r'<a href="[^"]+"(?: aria-current="page")?>', ACCUEIL.split('id="onglets"')[1].split("</nav>")[0])) == 5


def test_whatsapp_passe_avant_telegram():
    """« Prends WhatsApp en priorité parce que beaucoup l'utilisent plus que Telegram » (23/12/2026)."""
    for page in PAGES:
        corps = _corps(_lire(page))
        wa, tg = [min((m.start() for m in re.finditer(m, corps)), default=None) for m in (r'href="/wa/|Continuer sur WhatsApp', r'href="/tg/|Continuer sur Telegram')]
        assert tg is None or (wa is not None and wa < tg), page.name


def test_les_offres_de_l_accueil_sont_vraies():
    """Elles viennent de l'API, entrent par textContent, et leur absence ne montre rien d'inventé."""
    assert "Données d'exemple" not in ACCUEIL and ACCUEIL.count("lire(offres") == 2, "au chargement et au choix d'une catégorie"
    script = ACCUEIL.split("/* Les offres du jour et les avis")[1]
    assert set(re.findall(r"innerHTML = (\w+)", script)) == {"repli"}, "seul le texte de cette page peut revenir en HTML"
    assert "/^https?:\\/\\//.test(o.url" in script


def test_les_dates_affichees_sont_celles_du_bot():
    """Une gratuité annoncée jusqu'à une date disparaît le lendemain, et la date est celle que le code applique."""
    vues = [d for p in PAGES for d in re.findall(r'data-jusquau="([^"]+)"', _lire(p))]
    assert len(vues) >= 3 and set(vues) == {main.LANCEMENT_FIN}
    for page in PAGES:
        hors = re.sub(r"<(\w+)[^>]*data-jusquau.*?</\1>", "", _corps(_lire(page)), flags=re.S)
        assert "mars 2027" not in re.sub(r"<script.*?</script>", "", hors, flags=re.S), f"{page.name} : une date qui ne s'effacera pas"


def test_aucune_popularite_inventee():
    for page in PAGES:
        assert not re.search(r"plus choisi|plus populaire|best.?seller", _lire(page), re.I), page.name


def test_la_page_des_recruteurs_dit_ce_que_le_bot_demande():
    page = _lire(WEB / "recruteurs.html")
    champs = {"titre": "poste", "entreprise": "structure", "lieu": "lieu", "contrat": "contrat", "description": "missions", "profil_recherche": "profil recherché",
              "remuneration": "rémunération", "postuler": "postuler", "deadline": "date limite"}
    assert set(champs) == {c for c, _ in main.RECRUIT_STEPS}, "une question a changé : la page des recruteurs aussi"
    demande = page.split("Ce que l'annonce doit dire")[1].split("</ul>")[0].lower()
    assert all(mot in demande for mot in champs.values())
    assert "/api/prix" in page and "FCFA" not in re.sub(r"<script.*?</script>", "", page, flags=re.S), "le prix vient du bot"


def test_les_couleurs_ne_sont_ecrites_qu_une_fois():
    for f in [*WEB.glob("*.css"), *PAGES]:
        if f.name != "site.css":
            assert not re.search(r"--(?:bleu2?|txt|gris|bg|carte|bord)\s*:", _lire(f)), f.name


def test_le_plan_du_site_liste_chaque_page():
    plan = _lire(WEB / "sitemap.xml")
    for page in PAGES:
        if page.stem not in ("index", "404"):
            adresse = f"https://nexmove.blvckunlimited.space/{page.stem}"
            assert f"<loc>{adresse}</loc>" in plan and f'<link rel="canonical" href="{adresse}">' in _lire(page), page.name


def test_lidentite_a_lessai_est_retiree_et_reste_en_sauvegarde():
    """Le 1er janvier, le Propriétaire a trouvé ces motifs chargés. La feuille est gardée : une ligne dans l'accueil la remet."""
    assert "/motifs.css" not in ACCUEIL and (WEB / "motifs.css").is_file()
    for f in WEB.glob("*.css"):
        assert f.name == "motifs.css" or not re.search(r"\.sep\b|data-g|--bande", _lire(f)), f.name


def test_un_bouton_une_offre_et_la_recherche_ne_se_dessinent_qua_un_endroit():
    """Trois feuilles décrivaient trois boutons, et l'accueil avait ses propres cartes : chaque retouche en oubliait une."""
    socle = _lire(WEB / "site.css")
    for regle in (r"\.btn\{", r"\.btn\.wa\{", r"\.sur\{", r"\.offre\{", r"\.champ\{"):
        assert re.search("^" + regle, socle, re.M), regle
        for f in [*PAGES, WEB / "vitrine.css", WEB / "blog.css", WEB / "offres.css"]:
            assert not re.search(r"^\s*" + regle, _lire(f), re.M), f"{f.name} redessine {regle}"


def test_ce_qui_mene_a_whatsapp_est_vert_ou_borde():
    """Un visiteur reconnaît la couleur avant de lire : bleu sur la page d'une offre, blanc sur les guides, le même geste changeait d'air."""
    pages = {p.name: _lire(p) for p in PAGES} | {"offres.mjs": _lire(RACINE / "vigie" / "offres.mjs")}
    for nom, html in pages.items():
        for classes in re.findall(r'<a class="(btn[^"]*)" href="/wa/', html):
            assert {"wa", "bord"} & set(classes.split()), f"{nom} : {classes}"
