"""Les textes de campagne passent par les mêmes filets que le code.

Pourquoi ce fichier existe. Le 20 décembre 2026, quatorze textes sur vingt-cinq
ont été corrigés — marqueurs d'écriture automatique, « nous » d'entreprise,
codes de source incohérents. Le 22 décembre, la moitié de ces corrections
avaient disparu : elles vivaient dans Notion, le kit de publication en portait
une copie antérieure, et une relecture ultérieure avait été rebâtie sur
l'ancienne version. Personne ne l'a vu, parce que rien ne le vérifiait.

Le code du projet a plus de 1 600 tests, ruff et un plancher de CI. Les
textes, qui sont ce que le public lit en premier, n'avaient rien. Ce fichier ferme l'écart :
chaque règle éditoriale du projet devient une assertion, et une régression
fait échouer la CI comme n'importe quel bug.

Les règles portent sur la FAMILLE, pas sur l'exemplaire : un test par motif,
appliqué à tous les textes, et non un test par phrase fautive.
"""

import json
import pathlib
import re

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
SOURCE = RACINE / "campagne" / "posts.json"

_DONNEES = json.loads(SOURCE.read_text(encoding="utf-8"))
POSTS = _DONNEES["posts"]

# Les canaux sur lesquels un post peut partir, et la règle de hashtags associée.
# La table vient du kit de publication, section « Hashtags ».
HASHTAGS_ATTENDUS = {
    "li": (3, 5),      # LinkedIn : 3 à 5, à la fin
    "fb": (1, 2),      # Facebook : 1 ou 2 maximum
    "wa": (0, 0),      # Statut WhatsApp : aucun
    "grp": (0, 0),     # Groupes WhatsApp : aucun
    "tg": (0, 0),      # Telegram : aucun
    "tk": (1, 2),      # TikTok : même régime que Facebook
}

# Un post porte un texte principal, écrit pour son canal le plus exigeant.
PRIORITE_CANAL = ["li", "fb", "tk", "wa", "grp", "tg"]

# Les seuls posts autorisés à n'avoir aucun hashtag là où la règle en demande,
# avec la raison. Toute autre exception doit faire échouer le test.
SANS_HASHTAG_ASSUME = {
    "reprise-un-compte-qui-dort-n-est-pas-un-compte-n":
        "Sa propre page l'interdit : pas de produit, pas de lien, pas de CTA, "
        "pas de hashtag promotionnel. Un post qui vend quelque chose à la fin "
        "de son propre récit perd les deux.",
    "d-mo-vid-o-ton-cv-des-offres-not-es":
        "N'est jamais sorti et attend sa vidéo ; les hashtags sont posés mais "
        "le post est en « Idée ».",
}


def _canal_principal(post):
    for c in PRIORITE_CANAL:
        if c in post["canaux"]:
            return c
    return None


def _textes(post):
    """Les morceaux publiables d'un post, avec le canal qui les régit."""
    morceaux = []
    principal = _canal_principal(post)
    if post.get("texte") and principal:
        morceaux.append(("texte", principal, post["texte"]))
    if post.get("premier_commentaire"):
        # Un premier commentaire ne porte jamais de hashtag, quel que soit le canal.
        morceaux.append(("premier_commentaire", "tg", post["premier_commentaire"]))
    if post.get("version_statut"):
        morceaux.append(("version_statut", "wa", post["version_statut"]))
    return morceaux


def _sans_citations(texte):
    """Retire ce qui est entre guillemets français.

    Une citation est la parole d'un autre — celle du bot, celle d'un lecteur.
    On ne la corrige pas : on la rapporte. Les règles de style ne s'y
    appliquent donc pas.
    """
    return re.sub(r"«[^»]*»", "«»", texte)


IDS = [p["id"] for p in POSTS]
PAR_ID = {p["id"]: p for p in POSTS}


def test_la_source_est_lisible_et_non_vide():
    assert len(POSTS) >= 20, "le fichier de campagne s'est vidé"
    assert len({p["id"] for p in POSTS}) == len(POSTS), "deux posts partagent un identifiant"


@pytest.mark.parametrize("pid", IDS)
def test_chaque_post_a_un_canal_connu(pid):
    post = PAR_ID[pid]
    assert post["canaux"], f"{pid} ne part sur aucun canal"
    for c in post["canaux"]:
        assert c in HASHTAGS_ATTENDUS, f"{pid} : canal inconnu « {c} »"


@pytest.mark.parametrize("pid", IDS)
def test_les_hashtags_suivent_la_table_du_kit(pid):
    post = PAR_ID[pid]
    for nom, canal, texte in _textes(post):
        n = len(re.findall(r"#[A-Za-zÀ-ÿ0-9]+", texte))
        mini, maxi = HASHTAGS_ATTENDUS[canal]
        if n == 0 and mini > 0 and pid in SANS_HASHTAG_ASSUME:
            continue
        assert mini <= n <= maxi, (
            f"{pid} · {nom} (canal {canal}) : {n} hashtag(s), "
            f"la règle en demande {mini} à {maxi}"
        )


@pytest.mark.parametrize("pid", IDS)
def test_aucune_fleche(pid):
    """La flèche → est le marqueur typographique le plus reconnaissable."""
    for nom, _, texte in _textes(PAR_ID[pid]):
        assert "→" not in texte, f"{pid} · {nom} : contient une flèche →"


@pytest.mark.parametrize("pid", IDS)
def test_aucun_tiret_cadratin_hors_citation(pid):
    for nom, _, texte in _textes(PAR_ID[pid]):
        nu = _sans_citations(texte)
        assert " — " not in nu, (
            f"{pid} · {nom} : tiret cadratin en incise hors citation"
        )


@pytest.mark.parametrize("pid", IDS)
def test_aucune_cloture_de_modele(pid):
    """« Voilà. » et « C'est tout. » commentent le texte au lieu de le finir."""
    motifs = [
        (r"(?:^|\n)\s*Voilà\s*\.", "« Voilà. » en ouverture de paragraphe"),
        (r"\bC'est tout\s*\.", "« C'est tout. » en clôture"),
        (r"[Cc]e que j(?:e|'en) retiens", "« Ce que je retiens » annonce la conclusion"),
        (r"\bEt le plus (?:drôle|fou|dur|beau)\b", "« Et le plus drôle, c'est que »"),
        # « ce QUE » appuie ; « ce QUI s'est passé » rapporte un fait, et reste permis.
        (r"\bexactement ce que\b", "« exactement ce que » appuie à la place du fait"),
    ]
    for nom, _, texte in _textes(PAR_ID[pid]):
        nu = _sans_citations(texte)
        for motif, quoi in motifs:
            assert not re.search(motif, nu), f"{pid} · {nom} : {quoi}"


@pytest.mark.parametrize("pid", IDS)
def test_aucune_voix_d_entreprise(pid):
    """NexMove est tenu par une personne seule.

    Le « nous » d'entreprise sonne faux sur une page dont les lecteurs savent
    qu'elle est tenue par quelqu'un, et il abîme la confiance que ces textes
    cherchent à construire. Le « on » impersonnel du français courant
    (« on postule partout », « ce qu'on a pensé à vérifier ») reste permis :
    ce n'est pas la même tournure.
    """
    interdits = [
        # Un pronom complément peut s'intercaler : « nous le dire », « nous l'avons ».
        r"\bnous (?:l[ea']\s?|les )?(?:avons|dire|ont dit|préférons|demandons)\b",
        r"\bnotre (?:équipe|outil|produit)\b",
        r"\bon (?:a mis|a fait|préfère|demande|ne va pas te dire)\b",
        # « Savoir ce qu'on a construit empêche de le voir » est une maxime :
        # le « on » y désigne n'importe qui. L'exception vaut pour cette tournure
        # seule — « ce qu'on demande en échange », lui, est bien NexMove qui parle.
        r"(?<!qu')\bon a construit\b",
        r"\bon l'a fait\b",
    ]
    for nom, _, texte in _textes(PAR_ID[pid]):
        nu = _sans_citations(texte)
        for motif in interdits:
            m = re.search(motif, nu, re.I)
            assert not m, f"{pid} · {nom} : voix d'entreprise « {m.group(0)} »"


@pytest.mark.parametrize("pid", IDS)
def test_le_code_de_source_porte_le_bon_canal(pid):
    """Un lien /wa/ mesuré « fb » attribue à Facebook des clics venus de WhatsApp.

    La convention : le segment de chemin dit la destination, le code dit la
    source. Les deux doivent être cohérents, sinon /srcstats ment.
    """
    attendus = {"wa": {"wa"}, "tg": {"fb", "li", "tg"}}
    for nom, _, texte in _textes(PAR_ID[pid]):
        for dest, code_canal in re.findall(
            r"/(wa|tg)/src_[a-z]{3}_([a-z]{2})_\d{4}", texte
        ):
            assert code_canal in attendus[dest], (
                f"{pid} · {nom} : lien /{dest}/ avec un code « {code_canal} » — "
                f"attendu {' ou '.join(sorted(attendus[dest]))}"
            )


@pytest.mark.parametrize("pid", IDS)
def test_le_mois_du_code_suit_le_mois_de_publication(pid):
    """Un texte de décembre publié en janvier prend src_jan_, pas src_dec_."""
    post = PAR_ID[pid]
    if not post.get("date"):
        return  # le stock n'a pas de date : son code porte encore JJMM
    mois = {"12": "dec", "01": "jan", "02": "fev", "03": "mar"}.get(post["date"][5:7])
    if not mois:
        return
    for nom, _, texte in _textes(post):
        for trouve in re.findall(r"src_([a-z]{3})_[a-z]{2}_\d{4}", texte):
            assert trouve == mois, (
                f"{pid} · {nom} : code « src_{trouve}_ » sur un post daté "
                f"{post['date']} — attendu « src_{mois}_ »"
            )


@pytest.mark.parametrize("pid", IDS)
def test_aucune_promesse_de_resultat(pid):
    """Ni visa, ni admission, ni emploi. Qui le promet ment, et on le dit."""
    # La règle vise NOS promesses. « on te garantit le résultat » cité comme
    # signe d'arnaque est l'inverse d'une promesse : c'est une mise en garde.
    interdits = [
        r"\b(?:je|NexMove|le bot)\s+(?:te\s+|vous\s+)?garanti", r"\bje t'assure (?:un|une|le|la)\b",
        r"\bobtiens? (?:ton|un) visa\b", r"\btrouve[rz]? (?:forcément|à coup sûr)\b",
        r"\b(?:des centaines|des milliers) de\b",
    ]
    for nom, _, texte in _textes(PAR_ID[pid]):
        nu = _sans_citations(texte)
        for motif in interdits:
            m = re.search(motif, nu, re.I)
            assert not m, f"{pid} · {nom} : promesse ou chiffre non mesuré « {m.group(0)} »"


@pytest.mark.parametrize("pid", IDS)
def test_on_ne_pretend_pas_lire_les_conversations(pid):
    """On ne lit pas les conversations des gens, et on ne le laisse pas croire."""
    for nom, _, texte in _textes(PAR_ID[pid]):
        assert not re.search(r"lu\w*\s+chaque semaine|on lit tout", texte, re.I), (
            f"{pid} · {nom} : laisse croire qu'on lit les conversations"
        )


@pytest.mark.parametrize("pid", IDS)
def test_aucune_donnee_personnelle(pid):
    """Ces textes partent en public et le dépôt est public."""
    for nom, _, texte in _textes(PAR_ID[pid]):
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", texte), (
            f"{pid} · {nom} : contient une adresse e-mail"
        )
        assert not re.search(r"\+229\s?\d", texte), (
            f"{pid} · {nom} : contient un numéro de téléphone"
        )


def test_une_seule_echeance_reelle_est_citee():
    """La seule date réelle du projet est le 1er mars 2027.

    Toute autre échéance dans un texte est soit une source externe vérifiée
    (Campus France), soit une rareté inventée — et la rareté inventée est
    exactement ce que cette campagne reproche aux autres.
    """
    autorisees = {"1er mars 2027", "1er mars", "28 février 2027", "18 janvier",
                  "11 mars", "1er avril", "17 décembre", "8 décembre"}
    for post in POSTS:
        for nom, _, texte in _textes(post):
            for trouve in re.findall(
                r"\b(\d{1,2}(?:er)?\s+(?:janvier|février|mars|avril|mai|juin|juillet"
                r"|août|septembre|octobre|novembre|décembre)(?:\s+\d{4})?)\b", texte
            ):
                assert trouve in autorisees, (
                    f"{post['id']} · {nom} : échéance « {trouve} » non autorisée. "
                    "Si elle est réelle, ajoute-la à la liste avec sa source."
                )


def test_les_accolades_restent_des_trous_a_remplir():
    """Un {placeholder} publié tel quel est un post raté.

    On ne les interdit pas — le bilan du mois ne peut pas être écrit avant
    d'avoir les chiffres. On vérifie qu'ils sont connus et comptés, pour
    qu'aucun n'apparaisse par surprise le jour de la publication.
    """
    attendus = {
        # Les chiffres n'existent qu'au 29 décembre, relevés avec /srcstats.
        "bilan-honn-te-du-mois",
        # Passé, et sa sortie n'est pas établie. Le lien du post LinkedIn n'a été
        # noté nulle part : on ne l'invente pas après coup.
        "whatsapp-le-compte-est-revenu-voici-le-post-que-",
    }
    avec_trous = {
        p["id"] for p in POSTS
        for _, _, t in _textes(p)
        if re.search(r"\{[^}]{3,}\}", t)
    }
    assert avec_trous == attendus, (
        f"posts à trous : {sorted(avec_trous)} — attendu {sorted(attendus)}. "
        "Si un trou est légitime, ajoute son identifiant ici ; sinon, remplis-le."
    )
