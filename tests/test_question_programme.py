"""Une question SUR un programme nommé n'est pas une demande de recherche.

Constat du 12/12/2026, capture du Propriétaire. Il écrit au bot :

    « Tu sais quoi de la bourse ICP connect ? »

Le mot « bourse » suffisait à router la phrase en `/mobilite <toute la phrase>`. Le bot n'a
jamais essayé de répondre à la question posée : il a lancé une recherche générique et servi
« Bourses d'études 2026 au Bénin · 71/100 » — une offre sans aucun rapport avec ICP Connect,
présentée avec un score de pertinence comme si c'était la réponse.

C'est la même faute que le bandeau AUF du 06/12 : fabriquer une correspondance et la donner
pour un résultat. La corriger demande deux choses, et ce fichier vérifie les deux :
  1. SÉPARER la question de la recherche, sans casser la recherche (l'erreur chère est le
     faux positif : détourner « trouve-moi des bourses » rendrait le produit inutilisable) ;
  2. quand le programme est inconnu, le DIRE, au lieu de servir autre chose à la place.

Aucun test ici ne touche au réseau.
"""
import pytest

import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import catalogue
import annonces
import main


def _route(t: str) -> str:
    return main._free_text_to_command(t.lower(), t)


# ── 1. Les questions nommées partent en /programme ──────────────────────────────────────
QUESTIONS_NOMMEES = [
    "Tu sais quoi de la bourse ICP connect ?",   # la phrase exacte de la capture
    "tu sais quoi de la bourse icp connect",     # la même, sans majuscules ni ponctuation
    "c'est quoi la bourse Eiffel ?",
    "tu connais le programme Mastercard Foundation ?",
    "parle moi de la bourse Chevening",
    "que sais-tu de DAAD ?",
    "tu as des infos sur Erasmus Mundus ?",
    "la bourse Eiffel c'est quoi ?",             # le nom AVANT la question
    "le concours ENAM c'est quoi",
    "c'est quoi AIMS ?",
    "dis moi ce que tu sais de la fondation Zinsou",
    "tu connais la bourse Orange Digital Center ?",
]


def test_la_phrase_de_la_capture_ne_part_plus_en_recherche():
    """Le cas qui a tout déclenché, isolé pour qu'une régression se voie tout de suite."""
    cmd = _route("Tu sais quoi de la bourse ICP connect ?")
    assert cmd.startswith("/programme "), cmd
    assert "ICP connect" in cmd, cmd
    assert not cmd.startswith("/mobilite"), "la question repart en recherche générique"


def test_toutes_les_questions_nommees_partent_en_programme():
    rates = [t for t in QUESTIONS_NOMMEES if not _route(t).startswith("/programme")]
    assert not rates, rates


def test_le_nom_extrait_ne_contient_pas_le_cadre_de_la_question():
    """Ce qui part à la recherche web doit être le NOM, pas la phrase entière : sinon on
    cherche « tu sais quoi de la bourse… » et on ne trouve évidemment rien."""
    for t, attendu in [("c'est quoi la bourse Eiffel ?", "eiffel"),
                       ("que sais-tu de DAAD ?", "daad"),
                       ("tu connais le programme Mastercard Foundation ?", "mastercard foundation")]:
        nom = _route(t).split(" ", 1)[1].lower()
        assert nom == attendu, (t, nom)


# ── 2. Les vraies recherches ne sont PAS détournées ─────────────────────────────────────
VRAIES_RECHERCHES = [
    "trouve moi des bourses pour le Canada",
    "je cherche une bourse",
    "des bourses pour étudier en France",
    "c'est quoi une bourse ?",                   # générique : le conseiller explique
    "tu connais des bourses pour le Canada ?",   # indéfini pluriel : c'est une recherche
    "je veux des offres à Cotonou",
    "montre moi des opportunités",
    "c'est quoi NexMove ?",                      # le produit, pas un programme
    "tu connais mon CV ?",                       # un programme n'appartient à personne
    "parle moi de toi",
    "c'est quoi le visa ?",
    "je veux un CV",
    "comment postuler à une bourse",
    "tu peux me trouver un stage en informatique ?",
    "des formations en comptabilité",
    "c'est quoi les études en France",           # générique, malgré le mot « France »
]


def test_aucune_vraie_recherche_nest_detournee():
    """L'erreur CHÈRE : un faux positif ici casserait l'usage principal du produit."""
    detournees = [t for t in VRAIES_RECHERCHES if _route(t).startswith("/programme")]
    assert not detournees, detournees


def test_un_lien_colle_reste_une_analyse_de_lien():
    """Garde-fou de v4.28 : un lien n'est la réponse à aucune question, et surtout pas une
    question sur un programme."""
    assert not _route("tu connais https://exemple.org/bourse-machin ?").startswith("/programme")


# ── 3. Une question ne demande rien de personnel ────────────────────────────────────────
def test_une_question_sur_un_programme_marche_sans_cv():
    """Le Propriétaire : « peut-être qu'il veut discuter sans partager ses informations ».
    Une question sur un programme ne doit donc PAS être mise en attente derrière le CV."""
    assert "programme" in main._PREONB_DIRECT


# ── 4. Ne jamais envoyer vers une porte fermée ──────────────────────────────────────────
def test_le_conseil_ne_recommande_plus_les_sites_morts():
    """Dans la capture, le « Conseil » disait : « Explore les sites JobBénin, Emploibenin.com
    et ReliefWeb ». Les deux premiers sont exactement ceux mesurés la veille comme
    inutilisables — le bot envoyait vers des portes fermées."""
    cons = ("Explore les sites JobBénin, Emploibenin.com et ReliefWeb. "
            "Prépare tes lettres de motivation en français et en anglais.")
    net = main._sans_sites_morts(cons)
    for mort in ("jobbénin", "jobbenin", "emploibenin.com"):
        assert mort not in net.lower(), net
    assert "lettres de motivation" in net, "la phrase saine a été perdue avec la mauvaise"


def test_le_filtre_nattrape_pas_les_sources_vivantes():
    """Piège de relecture : emploiSbenin.bj et jobSbenin.org sont VIVANTS et déclarés au
    catalogue, alors que emploibenin.com et jobbenin.com sont morts. Un filtre par sous-chaîne
    mal écrit supprimerait les quatre."""
    vivant = ("Regarde emploisbenin.bj et jobsbenin.org, "
              "ce sont des sources que nous lisons vraiment.")
    assert main._sans_sites_morts(vivant) == vivant


def test_un_conseil_entierement_mauvais_disparait():
    """Si toutes les phrases recommandent des sites morts, on n'affiche rien : mieux vaut
    aucun conseil qu'une mauvaise adresse."""
    assert main._sans_sites_morts("Va voir sur jobbenin.com.") == ""


def test_les_sites_morts_du_filtre_sont_ceux_refuses_au_catalogue():
    """Les deux listes doivent rester d'accord : un site qui redevient exploitable se retire
    des deux endroits, et ce test le rappellera si on n'en fait qu'un."""
    urls = " ".join(s["url"] for s in catalogue.SOURCE_CATALOG)
    for mort in annonces._SITES_MORTS:
        assert mort not in urls, f"{mort} est déconseillé ET déclaré comme source"


# ── 5. L'accueil ────────────────────────────────────────────────────────────────────────
def _accueils():
    """Tous les premiers messages possibles, tels qu'ils partent. Le test lisait 1 200 caractères
    de main.py : depuis la v4.72 l'accueil varie selon la personne, on lit donc chaque variante."""
    import accueil
    return [accueil.bienvenue(source, pays, parraine)
            for source in ("", "src_dec_fb_0312", *(f"src_tous_{lieu}" for lieu in accueil._VENU_POUR))
            for pays in ("", "Bénin", "Togo") for parraine in (False, True)]


def test_laccueil_ne_met_plus_campus_france_en_vitrine():
    """Le Propriétaire : « Pourquoi Campus France en gras et mis en avant ? On avait dit que
    c'était un type de procédure ! » — c'en est une parmi d'autres (Canada, visa, concours
    locaux). La mettre en vitrine oriente avant d'avoir écouté."""
    textes = _accueils()
    assert len(textes) >= 30
    for texte in textes:
        assert "Campus France" not in texte, texte


def test_laccueil_nexige_pas_le_cv_pour_demarrer():
    for texte in _accueils():
        assert "Pour commencer, envoie ton CV" not in texte, texte
    assert "rien à m'envoyer pour commencer" in _accueils()[0]


def test_pas_de_relance_cv_apres_une_question_sur_un_programme():
    """Relevé en regardant le rendu réel : après « je n'ai rien trouvé », le bot enchaînait
    sur « envoie ton CV ». La personne a posé une question factuelle ; lui réclamer ses
    documents est à côté de la plaque, et ça noie le seul geste utile qu'on lui demande —
    coller le lien pour qu'on puisse lire la page."""
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    debut = src.index("_cv_nudge_due(session)")
    assert '"programme"' in src[debut:debut + 900], src[debut:debut + 500]


# ── 6. Le chemin « trouvé » doit s'exécuter pour de vrai ────────────────────────────────
# Il ne s'exécutait JAMAIS en test : sans clé Tavily, la recherche rend [], donc seul le
# chemin « je n'ai rien trouvé » était couvert. Un `channel` indéfini y est resté jusqu'à ce
# que le linter de la CI le voie — une erreur qui aurait planté en production, pas en local.
# Ce test simule une source qui confirme le nom, pour que le chemin complet soit exercé.
def test_le_chemin_trouve_sexecute_sans_planter(monkeypatch):
    import asyncio

    async def _faux_tavily(q, n=7):
        return [{"title": "Bourse Machin — appel à candidatures",
                 "url": "https://exemple-officiel.org/bourse-machin",
                 "content": "La bourse Machin finance des études de master. Candidatures ouvertes."}]

    async def _faux_groq(system, prompt, **k):
        return {"resume": "Une bourse de master.",
                "points": [{"titre": "Qui peut candidater", "detail": "Niveau licence",
                            "lien": "https://exemple-officiel.org/bourse-machin"}],
                "pour_toi": ""}

    monkeypatch.setattr(main, "tavily_search", _faux_tavily)
    monkeypatch.setattr(main, "call_groq", _faux_groq)
    sess = {"user_id": "t", "chat_id": "t", "historique": [], "profil": {},
            "onboarding_complete": True, "etape": "ACTIF"}
    loop = asyncio.new_event_loop()
    try:
        msg, _ = loop.run_until_complete(main.process_text_message(sess, "/programme Machin"))
    finally:
        loop.close()
    assert "Machin" in msg
    assert "Qui peut candidater" in msg
    assert "exemple-officiel.org" in msg          # le lien vérifié est bien rendu
    assert "Vérifie toujours l'échéance" in msg


@pytest.mark.parametrize("nom,dit", [("Zorglub Connect", "rien trouvé de fiable"),
                                     ("ICP Connect", "Je n'ai pas pu lire sa page officielle")])     # connu depuis la v4.98.1 : son lien est donné
def test_le_modele_nest_pas_appele_si_le_web_ne_confirme_pas_le_nom(monkeypatch, nom, dit):
    """La règle de fer : on ne répond jamais de mémoire. Si aucune source ne contient les
    mots du nom, le modèle ne doit même pas être sollicité — sinon il résume les résultats
    voisins et les attribue au programme demandé, ce qui est exactement le défaut d'origine."""
    import asyncio
    appels = []

    async def _faux_tavily(q, n=7):
        return [{"title": "Bourses au Bénin 2026", "url": "https://autre.org/x",
                 "content": "Des bourses d'études ouvertes au Bénin."}]

    async def _faux_groq(system, prompt, **k):
        appels.append(1)
        return {}

    async def _page_en_panne(url):
        return {"ok": False}

    monkeypatch.setattr(main, "fetch_url_text", _page_en_panne)
    monkeypatch.setattr(main, "tavily_search", _faux_tavily)
    monkeypatch.setattr(main, "call_groq", _faux_groq)
    sess = {"user_id": "t", "chat_id": "t", "historique": [], "profil": {},
            "onboarding_complete": True, "etape": "ACTIF"}
    loop = asyncio.new_event_loop()
    try:
        msg, _ = loop.run_until_complete(
            main.process_text_message(sess, f"/programme {nom}"))
    finally:
        loop.close()
    assert not appels, "le modèle a été appelé alors qu'aucune source ne confirme le nom"
    assert dit in msg
    assert "71/100" not in msg and "Bourses au Bénin" not in msg


# ══════════════════════════════════════════════════════════════════════════════════════════
# RELECTURE QC du 12/12/2026 — trois défauts trouvés dans le correctif v4.35 lui-même.
# Ils sont consignés ici parce qu'un correctif qui se croit complet est le plus dangereux.
# ══════════════════════════════════════════════════════════════════════════════════════════

# ── Défaut 1 : les gens disent bonjour ──────────────────────────────────────────────────
# Les motifs étaient ancrés sur le DÉBUT du message. « Salut, tu sais quoi de la bourse ICP
# Connect ? » ne correspondait donc à rien et repartait en /mobilite — exactement le bug
# qu'on prétendait avoir corrigé. Sept tournures ordinaires passaient à travers.
POLITESSES_ET_SUITES = [
    "Salut, tu sais quoi de la bourse ICP Connect ?",
    "Bonjour. C'est quoi la bourse Eiffel ?",
    "slt tu connais Chevening ?",
    "merci. et le programme Mastercard Foundation ?",
    "Tu sais quoi de la bourse ICP Connect ? Et comment postuler ?",
    "ICP Connect c'est fiable ?",          # le nom seul, sans mot de catégorie
    "est-ce que tu connais Erasmus Mundus",
    "la bourse Eiffel ?",                  # la question réduite au minimum
    "coucou, le concours ENAM ?",
]


def test_une_salutation_ne_casse_plus_la_detection():
    rates = [t for t in POLITESSES_ET_SUITES if not _route(t).startswith("/programme")]
    assert not rates, rates


# Le cadre « nom nu » et le cadre court sont bien plus permissifs que les autres : ils
# n'exigent aucun verbe. Ils ne doivent donc JAMAIS passer sans signal fort (sigle ou
# capitale). Ce lot existe pour que cette permissivité reste sous contrôle.
NEGATIFS_DES_CADRES_PERMISSIFS = [
    "bonjour c'est quoi ?",
    "et voilà c'est quoi",
    "mon dossier c'est quoi",
    "ça c'est quoi",
    "salut tu connais ?",
    "trouve moi une bourse. tu connais le Canada ?",
    "je veux travailler, c'est quoi la procédure ?",
    "le CV c'est quoi",
    "des bourses pour le Canada ?",
    "une formation en informatique ?",
    "salut",
    "bonjour, tu peux m'aider ?",
    "la bourse ?",
    "des offres à Cotonou ?",
    "merci beaucoup",
    "le programme c'est quoi ?",
]


def test_les_cadres_permissifs_ne_creent_aucun_faux_positif():
    fp = [(t, _route(t)) for t in NEGATIFS_DES_CADRES_PERMISSIFS
          if _route(t).startswith("/programme")]
    assert not fp, fp


def test_une_demande_de_recherche_dans_la_phrase_bloque_tout_le_message():
    """Le garde-fou « demande de recherche » se mesure sur le message ENTIER, pas sur la
    phrase : sinon « trouve moi une bourse. tu connais le Canada ? » se faufilerait par sa
    deuxième phrase."""
    assert not _route("trouve moi une bourse. tu connais le Canada ?").startswith("/programme")


# ── Défaut 2 : le filtre des sites morts ne couvrait qu'une sortie sur cinq ─────────────
def test_le_filtre_couvre_toutes_les_sorties_de_texte_libre():
    """Il n'était appliqué qu'au conseil des résultats de recherche. Les quatre autres
    endroits où le modèle écrit librement — l'intro, le détail d'un point et le conseil de
    `_conseil_ancre_web` (qui alimente /ecoles, /logement, /entretien, /canada), et la toute
    première réponse faite à un visiteur — passaient sans contrôle. Une source morte
    recommandée dans la PREMIÈRE réponse est la pire des trois."""
    src = "".join((RACINE / "api" / f"{m}.py").read_text(encoding="utf-8") for m in ("main", "recherche"))
    assert src.count("_sans_sites_morts(") >= 5, src.count("_sans_sites_morts(")


def test_la_premiere_reponse_ne_tombe_pas_dans_le_vide_si_tout_est_filtre():
    """Si le filtre vide entièrement la réponse générée, il ne faut pas renvoyer du vide :
    la relance contextuelle prend le relais."""
    src = (RACINE / "api" / "main.py").read_text(encoding="utf-8")
    debut = src.index("best = _sans_sites_morts(best)")
    assert "if best:" in src[debut:debut + 120], src[debut:debut + 200]
