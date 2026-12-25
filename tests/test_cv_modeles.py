"""Les modèles de CV graphiques : lisibles, imprimables, et aucun qui plante.

Refonte du 18/12/2026, à la demande du Propriétaire (« enrichir jusqu'à 50 au moins, en
prenant en compte toutes les règles nécessaires et éventualités »).

CE QUE LA MESURE A TROUVÉ DANS L'EXISTANT
Le modèle « Teal » (#0D9488), l'un des dix livrés, avait un contraste de 3,74 sur blanc —
sous le seuil lisible de 4,5. Sur la mise en page « bandeau », c'est le NOM DU CANDIDAT qui
s'écrit dans cette couleur. Invisible à l'œil : 3,74 et 4,5 se ressemblent sur un écran neuf,
pas sur un CV imprimé puis photocopié.

LES ÉVENTUALITÉS COUVERTES ICI
  1. contraste insuffisant → mesuré, pas jugé ;
  2. impression en cybercafé → pas de fond plein en quasi-noir ;
  3. nom très long, accents, apostrophes → rendu pour de vrai ;
  4. profil creux (ni expérience, ni formation, ni résumé) → rendu pour de vrai ;
  5. profil surchargé (30 compétences, 10 postes) → rendu pour de vrai ;
  6. les dix anciens noms, qu'un utilisateur a pu mémoriser → toujours valides.
"""
import os
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")
import documents
import main


def test_il_y_a_au_moins_cinquante_modeles():
    assert len(main._CV_TEMPLATES) >= 50, len(main._CV_TEMPLATES)


def test_chaque_accent_est_lisible_sur_blanc():
    """La contrainte qui a rattrapé « Teal ». Elle couvre les DEUX usages de l'accent — texte
    blanc posé dessus, et texte de cette couleur sur blanc — parce que le rapport de contraste
    est symétrique."""
    fautifs = [(k, v["accent"], documents._contraste_sur_blanc(v["accent"]))
               for k, v in main._CV_TEMPLATES.items()
               if documents._contraste_sur_blanc(v["accent"]) < documents.CV_CONTRASTE_MIN]
    assert not fautifs, fautifs


def test_le_teal_dorigine_ne_serait_plus_accepte():
    """Le garde-fou nommé : si quelqu'un remet cette couleur, le test tombe."""
    assert documents._contraste_sur_blanc("#0D9488") < documents.CV_CONTRASTE_MIN


def test_pas_de_fond_plein_en_quasi_noir():
    """Beaucoup de CV s'impriment ici dans un cybercafé. Une bannière pleine teinte en
    quasi-noir sort baveuse, coûte cher, et se fait parfois refuser. Ce n'est pas une
    préférence esthétique : c'est un CV qui ne sort pas."""
    lourds = [(k, documents._contraste_sur_blanc(v["accent"])) for k, v in main._CV_TEMPLATES.items()
              if main._CV_LAYOUTS[v["layout"]][2]
              and documents._contraste_sur_blanc(v["accent"]) > documents.CV_ENCRE_LOURDE]
    assert not lourds, lourds


def test_les_cles_et_les_libelles_sont_uniques():
    labels = [v["label"] for v in main._CV_TEMPLATES.values()]
    assert len(set(labels)) == len(labels), "deux modèles portent le même nom"


def test_le_modele_par_defaut_existe():
    assert documents._CV_TEMPLATE_DEFAULT in main._CV_TEMPLATES


def test_les_dix_anciens_noms_marchent_toujours():
    """On ne casse jamais ce qu'un utilisateur a appris. « teal » menait à un accent illisible :
    il mène maintenant au pétrole, le plus proche qui soit lisible."""
    for ancien in ("moderne-bleu", "emeraude", "bordeaux", "corporate-ardoise", "teal",
                   "indigo-minimal", "noir-minimal", "elegant", "sidebar-marine",
                   "sidebar-anthracite"):
        t = main._resolve_cv_template(ancien)
        assert t and documents._contraste_sur_blanc(t["accent"]) >= documents.CV_CONTRASTE_MIN, ancien


def test_un_nom_partiel_rend_ce_quon_a_demande():
    """Quelqu'un qui tape « prune » veut du prune. Retomber muettement sur le bleu par défaut
    est pire qu'une erreur : la personne croit avoir choisi."""
    assert "Prune" in main._resolve_cv_template("prune")["label"]
    assert "Colonne" in main._resolve_cv_template("sidebar")["label"]
    assert "Centré" in main._resolve_cv_template("centre")["label"]


# ══════════════════════════════════════════════════════════════════════════════════════════
# LE TEST QUI COMPTE : on fabrique VRAIMENT les 61 PDF, sur trois profils hostiles.
# Un modèle qui plante au moment où quelqu'un en a besoin ne se rattrape pas.
# ══════════════════════════════════════════════════════════════════════════════════════════

_LONG = "Houndéhouénou-Agbodjélou Marie-Reine d'Almeida-Zinsou"

PROFILS = {
    "creux": {"identite": {"nom": "A"}},
    "normal": {
        "identite": {"nom": "Awa Koudjo", "email": "a@b.cv", "telephone": "+229 00 00 00 00",
                     "localisation": "Cotonou"},
        "formation": [{"diplome": "Licence", "etablissement": "UAC"}],
        "experience": [{"poste": "Aide-soignante", "organisation": "Clinique",
                        "missions": ["Soins", "Suivi"]}],
    },
    "hostile": {
        "identite": {"nom": _LONG,
                     "email": "prenom.nom+cv@exemple-tres-long-de-domaine.example",
                     "telephone": "+229 01 02 03 04 05",
                     "localisation": "Porto-Novo, Ouémé, Bénin"},
        "formation": [{"diplome": f"Diplôme « spécialisé » n°{i} <b>", "etablissement": "École & Cie"}
                      for i in range(6)],
        "experience": [{"poste": f"Chargé·e de l'évaluation & du suivi n°{i}",
                        "organisation": "Organisation internationale <test> & partenaires",
                        "missions": ["Mission très longue " * 6] * 5} for i in range(10)],
    },
}


def test_les_soixante_et_un_modeles_se_fabriquent_vraiment():
    rates = []
    for cle, tpl in main._CV_TEMPLATES.items():
        for nom_p, profil in PROFILS.items():
            try:
                buf = main.build_cv_pdf(
                    profil, titre="Titre de poste assez long pour déborder un peu",
                    resume="Résumé « avec » des <caractères> & spéciaux. " * 3,
                    competences=[f"Compétence {i}" for i in range(30)],
                    style="graphic", template=cle)
                taille = len(buf.getvalue())
                if taille < 1000:
                    rates.append((cle, nom_p, f"PDF vide ({taille} o)"))
            except Exception as e:
                rates.append((cle, nom_p, f"{type(e).__name__}: {e}"))
    assert not rates, rates[:10]


def test_le_cv_ats_reste_intact():
    """Le graphique est pour un envoi direct ; l'ATS est celui qui passe les robots de tri.
    La refonte ne doit avoir touché ni l'un ni l'autre dans son rôle."""
    buf = main.build_cv_pdf(PROFILS["normal"], titre="Aide-soignante", resume="Résumé",
                            competences=["Soins"], style="ats")
    assert len(buf.getvalue()) > 1000


# ══════════════════════════════════════════════════════════════════════════════════════
# LES MODÈLES À LA DEMANDE · « un CV sobre en bleu marine avec une colonne à gauche »
# Demandé par le Propriétaire. La règle qui tient tout : on honore la demande, ou on dit
# exactement en quoi on s'en est écarté. Rendre du marine à quelqu'un qui a demandé du
# turquoise, sans rien dire, c'est lui faire croire qu'il a choisi.
# ══════════════════════════════════════════════════════════════════════════════════════

def test_une_phrase_donne_la_forme_et_la_couleur():
    tpl, _notes, inconnus = main._cv_depuis_description(
        "un CV sobre en bleu marine avec une colonne à gauche")
    assert tpl["layout"] == "sidebar"
    assert tpl["accent"] == "#1A237E"
    assert inconnus == [], inconnus


def test_deux_mots_pour_une_couleur_ne_font_pas_une_erreur():
    """« bleu marine » : le second mot précise le premier, il n'est pas incompris."""
    for phrase in ("bleu marine", "vert émeraude, colonne latérale", "bleu nuit minimal"):
        _tpl, _n, inconnus = main._cv_depuis_description(phrase)
        assert inconnus == [], (phrase, inconnus)


def test_une_couleur_hors_palette_est_fabriquee():
    tpl, _notes, _i = main._cv_depuis_description("quelque chose de turquoise")
    assert tpl.get("_sur_mesure") is True
    assert documents._contraste_sur_blanc(tpl["accent"]) >= documents.CV_CONTRASTE_MIN


def test_une_couleur_trop_claire_est_foncee_et_on_le_dit():
    """Le turquoise demandé (#0D9488) vaut 3,74 : illisible imprimé. On le FONCE — on ne le
    remplace pas par une autre couleur — et la note le dit."""
    tpl, notes, _i = main._cv_depuis_description("turquoise")
    assert documents._contraste_sur_blanc(tpl["accent"]) >= documents.CV_CONTRASTE_MIN
    assert notes and "fonc" in notes[0].lower(), notes


def test_un_fond_plein_quasi_noir_est_eclairci_et_on_le_dit():
    tpl, notes, _i = main._cv_depuis_description("noir, bannière")
    assert documents._contraste_sur_blanc(tpl["accent"]) <= documents.CV_ENCRE_LOURDE
    assert notes and "clairci" in notes[0].lower(), notes


def test_la_teinte_est_conservee_quand_on_corrige():
    """On ajuste la CLARTÉ, jamais la teinte : du turquoise corrigé reste du turquoise."""
    import colorsys
    for depart in ("#0D9488", "#22C55E", "#F59E0B"):
        for plein in (True, False):
            arrivee, _note = documents._ajuste_pour_impression(depart, plein)
            t1 = colorsys.rgb_to_hls(*[int(depart.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)])[0]
            t2 = colorsys.rgb_to_hls(*[int(arrivee.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)])[0]
            assert abs(t1 - t2) < 0.02, (depart, arrivee, plein)


def test_toute_description_donne_un_modele_imprimable():
    """La garantie de fond : quoi qu'on demande, ce qui sort est lisible — et imprimable sur
    un fond plein. Une description ne peut pas produire un CV illisible."""
    mots = (list(documents._CV_MOTS_COULEUR) + list(documents._CV_MOTS_FORME) + list(documents._CV_MOTS_AMBIANCE))
    for mot in mots:
        for forme in ("", " bannière", " colonne", " minimal", " centré", " bandeau"):
            tpl, _n, _i = main._cv_depuis_description(mot + forme)
            assert tpl, (mot, forme)
            c = documents._contraste_sur_blanc(tpl["accent"])
            assert c >= documents.CV_CONTRASTE_MIN, (mot, forme, c)
            if main._CV_LAYOUTS[tpl["layout"]][2]:
                assert c <= documents.CV_ENCRE_LOURDE, (mot, forme, c)


def test_rien_compris_ne_rend_pas_le_defaut_en_silence():
    """Pire qu'une erreur annoncée : une personne qui croit avoir choisi."""
    for phrase in ("je veux un truc joli", "fais-moi quelque chose", "stp"):
        tpl, _n, _i = main._cv_depuis_description(phrase)
        assert tpl is None, (phrase, tpl)


def test_ce_quon_na_pas_compris_est_remonte():
    _tpl, _n, inconnus = main._cv_depuis_description("bleu ciel pastel")
    assert "pastel" in inconnus, inconnus


def test_un_modele_sur_mesure_se_fabrique_vraiment():
    """Le modèle à la demande n'est pas dans _CV_TEMPLATES : il doit traverser tout le
    chemin de rendu comme les autres, y compris sur un profil hostile."""
    for phrase in ("turquoise, bannière", "doré centré", "rose, colonne", "noir bannière"):
        tpl, _n, _i = main._cv_depuis_description(phrase)
        for nom_p, profil in PROFILS.items():
            buf = main.build_cv_pdf(profil, titre="Titre", resume="Résumé « test » & <co>",
                                    competences=[f"C{i}" for i in range(30)],
                                    style="graphic", template=tpl)
            assert len(buf.getvalue()) > 1000, (phrase, nom_p)


def test_un_nom_de_modele_connu_passe_toujours_par_la_liste():
    """La description ne doit pas court-circuiter les 61 : « bandeau-prune » reste exact."""
    assert main._resolve_cv_template("bandeau-prune")["label"] == "Bandeau Prune"
