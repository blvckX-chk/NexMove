"""Ce que la personne DEMANDE doit piloter la recherche. Et un sommaire n'est pas une offre.

Les deux défauts viennent du même échange réel, le 16/12/2026. Le Propriétaire a écrit au bot :

    « J'ai quelqu'un qui a des notions en DEVOPS qui quitte Lomé pour s'installer à Cotonou,
      quelles opportunités il peut avoir actuellement ? »

Il a reçu : l'accueil d'un job board (81/100), une offre de dessinateur BIM (76/100), et la
« page 2 sur 117 » d'un site de bourses (73/100). Rien sur le devops.

Interrogé, le bot a répondu : « la liste que je t'ai envoyée était générale, pas ciblée
devops ». Il le savait. Il ne l'avait pas dit.
"""
import asyncio
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import annonces
import recherche
import main

DEMANDE_REELLE = ("J'ai quelqu'un qui a des notions en devops qui quitte Lomé pour "
                  "s'installer à Cotonou, quels opportunités il peut avoir actuellement ?")


# ══════════════════════════════════════════════════════════════════════════════════════════
# 1. LA DEMANDE ENTRE DANS LA RECHERCHE
#
# La cause exacte : `_profil_search_terms` ne lisait QUE le profil enregistré. La phrase tapée
# servait au pays, au type et au télétravail — jamais au sujet. Profil vide, le domaine tombait
# sur la chaîne littérale « opportunités », et la requête web était « opportunités Bénin 2026
# candidature ». Les trois résultats sont exactement ce que cette requête retourne.
# ══════════════════════════════════════════════════════════════════════════════════════════

def test_le_mot_du_demandeur_arrive_dans_la_requete_web():
    """Le test qui aurait attrapé le défaut : « devops » doit être DANS la requête."""
    termes = recherche._profil_search_terms({}, DEMANDE_REELLE)
    assert termes["domaine"].lower() == "devops"
    assert termes["_source"] == "demande"
    requetes = recherche._build_osint_queries(termes, "", "", "Bénin", "Bénin", "", True, False)
    assert any("devops" in q.lower() for q in requetes), requetes


def test_la_demande_passe_devant_le_profil_enregistre():
    """Le profil décrit le passé ; la phrase décrit le besoin d'aujourd'hui — et parfois celui
    de quelqu'un d'autre (« j'ai un ami qui… »). Quand les deux divergent, la phrase gagne."""
    profil = {"preferences": {"mots_cles": "intelligence artificielle"}}
    assert recherche._profil_search_terms(profil, "")["domaine"] == "intelligence artificielle"
    assert recherche._profil_search_terms(profil, DEMANDE_REELLE)["domaine"].lower() == "devops"


def test_le_domaine_nest_jamais_le_mot_opportunites():
    """C'est le symptôme visible : chercher le mot « opportunités » ne ramène que des
    sommaires. Avec une demande vide on retombe sur le profil, ce qui est le comportement
    voulu ; avec une demande qui dit quelque chose, jamais."""
    t = recherche._profil_search_terms({}, DEMANDE_REELLE)
    assert t["domaine"].lower() != "opportunités"


SUJETS = [
    # La phrase réelle, puis des demandes HORS informatique : la règle vaut pour tout le monde.
    (DEMANDE_REELLE, "devops"),
    ("Je suis maçon, il y a du travail à Cotonou ?", "maçon"),
    ("ma sœur est aide-soignante et cherche un poste à Parakou", "aide-soignante"),
    ("je veux une formation en couture", "couture"),
    ("quelles bourses pour un master en agronomie au Canada ?", "agronomie"),
    ("mon frère fait de la soudure, il cherche", "soudure"),
    ("des offres pour un comptable débutant", "comptable"),
    ("je suis chauffeur poids lourd", "chauffeur poids lourd"),   # l'expression entière (v4.74)
    ("je suis sage femme", "sage femme"),                          # et non « sage »
    ("je suis maçon à Calavi", "maçon"),
    ("I am looking for a PhD scholarship in public health", "public health"),
    ("un ami veut travailler dans la logistique à Abidjan", "logistique"),
]

RIEN_A_EN_TIRER = [
    "je cherche du travail",          # aucun sujet : on retombe sur le profil, c'est voulu
    "quelles opportunités actuellement ?",
    "salut",
    "je cherche un job vite",         # « vite » passait pour un métier
    "montre les offres",
    "",
]


def test_le_sujet_est_extrait_de_phrases_reelles():
    faux = [(p, recherche._sujet_de_la_demande(p)[0], att) for p, att in SUJETS
            if main.rt._plie(recherche._sujet_de_la_demande(p)[0]) != main.rt._plie(att)]
    assert not faux, faux


def test_une_phrase_qui_ne_dit_rien_laisse_la_main_au_profil():
    """L'erreur chère ici serait d'inventer un sujet à partir de mots d'encadrement et de
    chercher « quelqu'un » ou « actuellement ». Mesuré : c'est arrivé deux fois pendant
    l'écriture — « J'ai » (élision non coupée) puis « quelqu'un » (apostrophe interne)."""
    restes = [p for p in RIEN_A_EN_TIRER if recherche._sujet_de_la_demande(p)[0]]
    assert not restes, restes


def test_lelision_francaise_est_coupee():
    """« J'ai » devenait le sujet de la recherche. Une lettre et une apostrophe."""
    assert recherche._sujet_de_la_demande("J'ai un ami plombier")[0] == "plombier"
    assert recherche._sujet_de_la_demande("qu'est-ce qu'il faut pour la menuiserie ?")[0] == "menuiserie"
    # Et le trait d'union d'un vrai mot composé n'est JAMAIS coupé.
    assert recherche._sujet_de_la_demande("je suis aide-soignante")[0] == "aide-soignante"


def test_un_type_nest_pas_un_sujet():
    """« formation », « bourse », « stage » disent le FORMAT, pas ce qu'on veut faire.
    `_requested_type` les lit déjà, séparément. Sans ça, « une formation en couture »
    cherchait « formation » et non « couture »."""
    assert recherche._sujet_de_la_demande("je veux une formation en couture")[0] == "couture"
    assert recherche._sujet_de_la_demande("une bourse en agronomie")[0] == "agronomie"
    assert recherche._sujet_de_la_demande("un stage en comptabilité")[0] == "comptabilité"


# ══════════════════════════════════════════════════════════════════════════════════════════
# 2. UN SOMMAIRE N'EST PAS UNE OFFRE
#
# « Bourses d'études et opportunités au Bénin | Page 2 sur 117 | Greatyop », noté 73/100.
# La personne lit « correspond à ton profil », elle clique, elle tombe sur un moteur de
# recherche. C'est pire que de ne rien trouver.
# ══════════════════════════════════════════════════════════════════════════════════════════

SOMMAIRES = [
    ("Bourses d'études et opportunités au Bénin | Page 2 sur 117 | Greatyop",
     "https://greatyop.com/benin/page/2/"),
    ("Offres d'emploi au Bénin - JOBS BÉNIN", "https://jobsbenin.com/"),
    ("Emplois Bénin - Offres d'emploi à Cotonou et partout au Bénin | Emploi",
     "https://emploi.bj/offres"),
    ("Scholarships Page 3 of 48", "https://x.org/scholarships/page/3"),
    ("Recherche", "https://exemple.org/search"),
]


def test_les_trois_cas_reels_sont_reconnus_comme_des_sommaires():
    rates = [(t, u) for t, u in SOMMAIRES if not main._est_page_de_liste(t, u)]
    assert not rates, rates


def test_aucune_vraie_offre_nest_prise_pour_un_sommaire():
    """L'erreur chère est ici : écarter une vraie annonce la fait disparaître en silence.
    Mesuré sur les 285 offres réelles du catalogue : zéro faux positif."""
    vraies = [
        ("Avis de recrutement de deux pharmaciens",
         "https://www.gouv.bj/opportunite/1612/avis-de-recrutement-de-deux-pharmaciens/"),
        ("Comptable junior", "https://emploisbenin.bj/post/12345"),
        ("Fully Funded DAAD Scholarship 2027",
         "https://www.scholars4dev.com/daad-scholarship-2027/"),
        ("Mécanicien automobile H/F", "https://matchworks.app/offres/mecanicien-auto-9f3b2c71"),
        ("Chargé de suivi évaluation", "https://www.novojob.com/emploi-charge-de-suivi-evaluation"),
    ]
    pris = [(t, u) for t, u in vraies if main._est_page_de_liste(t, u)]
    assert not pris, pris


def _rendu(phrase, *offres, **k):
    """Le message d'une recherche, pour des offres données."""
    dem = recherche.comprendre({}, phrase, pour_un_tiers=main._pour_un_tiers(phrase))
    offres = [recherche._offre({"title": t, "url": u, "content": c, "deadline_iso": "2027-03-01"}, dem, score_composite=76, type="emploi")
              for t, u, c in offres]
    return recherche.rediger(dem, offres, lambda url, _tel_quel: url, **k)


SOMMAIRE = ("Bourses et opportunités | Page 2 sur 117", "https://essai.test/category/bourses/page/2", "")
AILLEURS = ("Dessinateur-Projeteur BIM à Cotonou", "https://essai.test/offres/dessinateur-bim-8842", "Bâtiment.")
DEVOPS = ("Ingénieur DevOps à Cotonou", "https://essai.test/offres/ingenieur-devops-8843", "Docker.")


def test_un_sommaire_ne_porte_pas_de_note_ni_de_date():
    """On ne peut pas mesurer l'adéquation d'un sommaire à un profil, et sa « date limite »
    serait celle d'un élément pris au hasard dans la liste."""
    msg, _ = _rendu("je cherche du devops", SOMMAIRE)
    assert "Page à explorer" in msg
    assert "/100" not in msg and "📅" not in msg


def test_quand_tout_est_sommaire_le_bot_le_dit_sans_quon_le_lui_demande():
    """Le bot a reconnu que sa liste était « générale, pas ciblée devops » — mais seulement
    après qu'on l'a interrogé. Une franchise qui attend d'être provoquée n'est pas de la
    franchise."""
    msg, rien = _rendu("", SOMMAIRE)
    assert rien and "que des pages de recherche" in msg


# ══════════════════════════════════════════════════════════════════════════════════════════
# 3. LES QUATRE POINTS RELEVÉS PAR LE PROPRIÉTAIRE, le 16/12/2026
#
#   1. aucun filtrage sur le métier ;
#   2. « le score note la qualité de la source, pas l'adéquation à la demande — donc il
#      rassure à tort » ;
#   3. « il ne le dit qu'une fois attrapé », et propose quand même de noter 👍/👎 ;
#   4. « il a pris le demandeur pour le candidat ».
# ══════════════════════════════════════════════════════════════════════════════════════════

TIERS = [
    ("J'ai quelqu'un qui a des notions en devops qui quitte Lomé", True),   # la phrase réelle
    ("un ami cherche du travail", True),
    ("ma sœur est aide-soignante", True),
    ("mon candidat vise le Canada", True),
    ("une personne qui veut se former en soudure", True),
    ("je cherche du devops", False),
    ("je suis maçon, il y a du travail ?", False),
    ("quelles bourses en agronomie ?", False),
    ("je veux une formation en couture", False),
]


def test_chercher_pour_quelquun_dautre_est_reconnu():
    """Point 4, le plus sérieux. Le motif de la v3.91 existait déjà — et ratait justement
    « j'ai quelqu'un qui », la formulation la plus naturelle de toutes."""
    faux = [(t, main._pour_un_tiers(t), att) for t, att in TIERS if main._pour_un_tiers(t) != att]
    assert not faux, faux


def test_on_ne_reclame_pas_le_cv_du_demandeur_pour_un_tiers():
    msg, rien = _rendu("j'ai un ami qui cherche du devops", AILLEURS)
    assert rien and "envoie-moi son CV" in msg and "ton CV" not in msg
    assert "envoie-moi ton CV" in _rendu("je cherche du devops", AILLEURS)[0]


def test_le_profil_du_demandeur_ne_sert_pas_dancre_pour_un_tiers(monkeypatch):
    """40 % du score mesurait la ressemblance au profil du DEMANDEUR. Sur « j'ai quelqu'un
    qui fait du devops », ça note la mauvaise personne."""
    ancres = []

    async def sens(ancre, sources, _texte):
        ancres.append(ancre)

    monkeypatch.setattr(main, "semantic_scores", sens)
    profil = {"resume_profil": "Infirmière à Parakou", "preferences": {"mots_cles": "santé"}}
    source = [{"title": "Offre", "url": "https://essai.test/1", "_feed": True}]
    for phrase, tiers in (("j'ai quelqu'un qui fait du devops", True), ("un emploi pour mon frère", True), ("", False)):
        asyncio.run(main._ouvertes_et_proches(recherche.comprendre(profil, phrase, pour_un_tiers=tiers), source, 8))
    assert "devops" in ancres[0] and "Parakou" not in ancres[0] + ancres[1]
    assert "Parakou" in ancres[2], "sans demande ni tiers, le profil reste la meilleure ancre"


def test_un_resultat_qui_ne_parle_pas_du_sujet_ne_porte_pas_de_note():
    """Point 2. Un dessinateur-projeteur BIM à 76/100 pour une demande devops : le chiffre
    ment, et il ment dans le sens qui rassure."""
    assert not annonces._mentionne_le_sujet(
        "devops", ["devops"], "Dessinateur-Projeteur BIM à Cotonou",
        "Poste technique recherché localement dans le bâtiment.")
    assert annonces._mentionne_le_sujet(
        "devops", ["devops"], "Ingénieur DevOps (H/F) — Cotonou", "Docker, CI/CD, Kubernetes.")
    # Le sujet peut n'apparaître que dans le corps du résultat, pas dans le titre.
    assert annonces._mentionne_le_sujet(
        "soudure", ["soudure"], "Offre technique", "Atelier cherche un ouvrier en soudure.")
    # Insensible à la casse, aux accents et à la ponctuation interne.
    assert annonces._mentionne_le_sujet("devops", [], "Dev-Ops Engineer", "")
    assert annonces._mentionne_le_sujet("agronomie", [], "Bourse en AGRONOMIE tropicale", "")


def test_la_note_disparait_dans_laffichage_quand_cest_hors_sujet():
    msg, _ = _rendu("je cherche du devops", AILLEURS, DEVOPS)
    bim, devops = msg.split("1. ")[1].split("2. ")
    assert "/100" not in bim and "ne parle pas de « devops »" in bim
    assert "76/100" in devops


def test_le_bot_le_dit_avant_pas_une_fois_attrape():
    """Point 3. « S'il peut le constater après, il pouvait le constater avant d'envoyer. »"""
    msg, rien = _rendu("je cherche du devops", AILLEURS, SOMMAIRE)
    assert rien and "Je te le dis tout de suite" in msg
    msg, rien = _rendu("je cherche du devops", AILLEURS, DEVOPS)
    assert not rien and "Je te le dis tout de suite" not in msg


def test_pas_de_pouce_sur_une_liste_annoncee_hors_sujet():
    """Un 👎 sur une liste hors sujet apprendrait au système à écarter un MÉTIER, alors que
    c'est la RECHERCHE qui a échoué. Un retour mal cadré empoisonne la mémoire."""
    sess = {"channel": "telegram"}
    main._attach_feedback(sess, [{"titre": "x", "url": "https://a.b/1"}], hors_sujet=True)
    assert "_feedback_kb" not in sess
    main._attach_feedback(sess, [{"titre": "x", "url": "https://a.b/1"}], hors_sujet=False)
    assert sess.get("_feedback_kb")
