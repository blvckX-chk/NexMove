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
import main  # noqa: E402


def test_il_y_a_au_moins_cinquante_modeles():
    assert len(main._CV_TEMPLATES) >= 50, len(main._CV_TEMPLATES)


def test_chaque_accent_est_lisible_sur_blanc():
    """La contrainte qui a rattrapé « Teal ». Elle couvre les DEUX usages de l'accent — texte
    blanc posé dessus, et texte de cette couleur sur blanc — parce que le rapport de contraste
    est symétrique."""
    fautifs = [(k, v["accent"], main._contraste_sur_blanc(v["accent"]))
               for k, v in main._CV_TEMPLATES.items()
               if main._contraste_sur_blanc(v["accent"]) < main.CV_CONTRASTE_MIN]
    assert not fautifs, fautifs


def test_le_teal_dorigine_ne_serait_plus_accepte():
    """Le garde-fou nommé : si quelqu'un remet cette couleur, le test tombe."""
    assert main._contraste_sur_blanc("#0D9488") < main.CV_CONTRASTE_MIN


def test_pas_de_fond_plein_en_quasi_noir():
    """Beaucoup de CV s'impriment ici dans un cybercafé. Une bannière pleine teinte en
    quasi-noir sort baveuse, coûte cher, et se fait parfois refuser. Ce n'est pas une
    préférence esthétique : c'est un CV qui ne sort pas."""
    lourds = [(k, main._contraste_sur_blanc(v["accent"])) for k, v in main._CV_TEMPLATES.items()
              if main._CV_LAYOUTS[v["layout"]][2]
              and main._contraste_sur_blanc(v["accent"]) > main.CV_ENCRE_LOURDE]
    assert not lourds, lourds


def test_les_cles_et_les_libelles_sont_uniques():
    labels = [v["label"] for v in main._CV_TEMPLATES.values()]
    assert len(set(labels)) == len(labels), "deux modèles portent le même nom"


def test_le_modele_par_defaut_existe():
    assert main._CV_TEMPLATE_DEFAULT in main._CV_TEMPLATES


def test_les_dix_anciens_noms_marchent_toujours():
    """On ne casse jamais ce qu'un utilisateur a appris. « teal » menait à un accent illisible :
    il mène maintenant au pétrole, le plus proche qui soit lisible."""
    for ancien in ("moderne-bleu", "emeraude", "bordeaux", "corporate-ardoise", "teal",
                   "indigo-minimal", "noir-minimal", "elegant", "sidebar-marine",
                   "sidebar-anthracite"):
        t = main._resolve_cv_template(ancien)
        assert t and main._contraste_sur_blanc(t["accent"]) >= main.CV_CONTRASTE_MIN, ancien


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
