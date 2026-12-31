"""Des offres qui correspondent, et une plainte qui répare (v4.91.1).

Le 26/12/2026, une personne écrit sur WhatsApp « Les offres ne correspondent pas ». Elle avait raison. Le bot prenait les
compétences du CV pour des métiers : « Excel » envoyait à un infirmier « LEAD (Learn, Excel, Achieve…) Field Engineer ».
Et il répondait à la plainte en demandant une capture d'écran. Les noms de personnes sont inventés.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from test_accueil_adaptatif import _parle as _echange
from test_accueil_adaptatif import _sans_ia_ni_recherche  # noqa: F401  (fixture autouse)
from test_fil import _inscrit, _sans_quota  # noqa: F401  (fixture autouse)

import accueil
import main
import pertinence
import recherche as rc


def _parle(session, dit):
    messages, session = _echange(session, dit)
    return "\n".join(messages) if isinstance(messages, list) else messages, session


def _cv(poste="", etudes="", *savoirs, mots_cles="", **prefs):
    return {"experience": [{"poste": poste}] if poste else [], "formation": [{"domaine": etudes}] if etudes else [],
            "competences": {"techniques": list(savoirs)},
            "preferences": {"objectif": "travailler", "pays_cibles": "Bénin", "nationalite": "béninoise", "mots_cles": mots_cles, **prefs}}


BUREAU = ("Excel", "Word", "PowerPoint", "Sage", "saisie")


# ── 1. Le métier choisit, les compétences départagent ────────────────────────────────────────
@pytest.mark.parametrize("profil, metier", [
    (_cv("Aide comptable", "gestion", *BUREAU), ["Aide comptable", "gestion"]),
    (_cv("Aide comptable", "gestion", *BUREAU, mots_cles="Excel, Word, PowerPoint, Sage, saisie"), ["Aide comptable", "gestion"]),
    (_cv("Caissière", "", "Excel", "accueil", mots_cles="logistique, transport"), ["logistique", "transport"]),
    (_cv("Stagiaire", "droit", "Word"), ["droit"]),                       # « stagiaire » n'est pas un métier
    (_cv("Stagiaire", "informatique", "Python", objectif="bourse"), ["informatique"]),
    (_cv("Caissière", "santé publique", objectif="bourse"), ["santé publique", "Caissière"]),    # une bourse suit les études
    (_cv("", "", "Excel", "Word", "couture"), ["couture"]),               # Word n'est le métier de personne
    (_cv("", "", "Excel", "Word"), []),
    (_cv("", "", mots_cles="tous"), []),
    (_cv("", "", mots_cles="suivi et évaluation"), ["suivi et évaluation"]),
    (_cv("", "", mots_cles="audit et fiscalité"), ["audit", "fiscalité"]),
])
def test_le_metier(profil, metier):
    assert rc.metier_et_atouts(profil)[0] == metier


def test_les_competences_restent_des_atouts():
    metier, atouts = rc.metier_et_atouts(_cv("Aide comptable", "gestion", *BUREAU))
    assert "Sage" in atouts and not set(metier) & set(atouts)
    en_reconversion = _cv("Développeur web", "informatique", "Python", mots_cles="finance")
    en_reconversion["profil_plus"] = {"reconversion_active": True}
    assert rc.metier_et_atouts(en_reconversion) == (["finance"], [])


def _offre(titre, pays="bj", **plus):
    return {"titre": titre, "url": f"https://{abs(hash(titre))}.test/o", "resume": titre, "type": "emploi", "scope": "both", "pays": pays, **plus}


def test_un_atout_departage_et_nadmet_rien():
    offres = [_offre("Comptable"), _offre("Comptable, maîtrise de Sage"), _offre("Consultant Sage"), _offre("LEAD (Learn, Excel, Achieve) Field Engineer")]
    rendues = [o["titre"] for o in pertinence.classe(offres, ["comptable"], atouts=["Sage", "Excel"])]
    assert rendues == ["Comptable, maîtrise de Sage", "Comptable"]


def test_la_gestion_est_un_metier():
    """Une des études les plus courantes au Bénin comptait comme un mot vide : elle ramenait n'importe quelle offre du pays."""
    offres = [_offre("Spécialiste administrateur système"), _offre("Unité de gestion du projet : chauffeur"), _offre("Gestionnaire junior")]
    assert [o["titre"] for o in pertinence.classe(offres, ["gestion"])] == ["Gestionnaire junior"]


def test_un_developpeur_ne_vend_pas():
    offres = [_offre("Business Developer"), _offre("Développeur commercial"), _offre("Full-stack developer")]
    assert [o["titre"] for o in pertinence.classe(offres, ["développeur web"])] == ["Full-stack developer"]


# ── 2. La collecte et l'envoi du matin ───────────────────────────────────────────────────────
@pytest.fixture()
def matin(monkeypatch):
    class M:
        envois, alertes, comptes = [], [], []
    M.envois, M.alertes, M.comptes = [], [], []

    async def _zero(*a, **k):
        return 0

    async def _rien(*a, **k):
        return None

    async def _livre(s, texte, **k):
        M.envois.append((s["user_id"], texte)); return True

    async def _alerte(cid, texte, *a, **k):
        M.alertes.append(texte); return True
    for nom, f in (("ingest_feeds", _zero), ("ingest_structured", _zero), ("semantic_scores", _rien), ("deliver_text", _livre), ("send_message", _alerte)):
        monkeypatch.setattr(main, nom, f)
    monkeypatch.setattr(main, "ADMIN_CHAT_ID", "9"); monkeypatch.setattr(main, "TELEGRAM_TOKEN", "t")
    monkeypatch.setattr(main.session_manager, "list_active", lambda: [main.session_manager.get(u) for u in M.comptes])
    pool = []
    monkeypatch.setattr(main.opp_store, "search_sources", lambda mots, limit=10, prefer_scope=None, types=None, en_plus=(), **k:
                        pertinence.classe([*(dict(o) for o in pool), *en_plus], mots, limite=limit, prefer_scope=prefer_scope, **k))
    M.pool = pool

    def compte(uid, profil, **plus):
        ici = datetime.now(timezone.utc).isoformat()
        main.session_manager.set(uid, {**_inscrit(uid), "chat_id": uid, "username": "x", "derniere_activite": ici, "dernier_recu": ici, "profil": profil, **plus})
        M.comptes.append(uid)
    M.compte = compte

    def tournee():
        M.envois.clear()
        asyncio.run(main.collect(_auth=True)); asyncio.run(main.notify(_auth=True))
        return dict(M.envois)
    M.tournee = tournee
    return M


def test_le_matin_dun_aide_comptable(matin):
    matin.pool += [_offre("LEAD (Learn, Excel, Achieve) Field Engineer"), _offre("Accountant, London", "gb"), _offre("Accountant, remote", ""),
                   _offre("Accountant, Nairobi", "ke", officiel=True), _offre("Finance Officer"), _offre("Recrutement d'un comptable à Cotonou"),
                   _offre("Agent de saisie"), *[_offre(f"Chauffeur {i}") for i in range(20)]]
    matin.compte("22901970201", _cv("Aide comptable", "", *BUREAU, mots_cles="Excel, Word, PowerPoint, Sage, saisie"))
    texte = matin.tournee()["22901970201"]
    assert texte.index("comptable à Cotonou") < texte.index("Accountant, remote")         # chez elle d'abord
    assert "Engineer" not in texte and "saisie" not in texte
    assert "Finance" not in texte                      # un domaine voisin, bon pour /veille, pas pour un envoi non demandé
    assert "London" not in texte and "Nairobi" not in texte   # elle a répondu « Bénin », et n'a rien demandé ce matin
    assert "emploi · Aide comptable · Bénin" in texte and "/stop" in texte
    assert "/100" not in texte                         # personne n'a noté ces offres
    assert "Offre d'emploi · Bénin" in texte and "à distance, pays à vérifier" in texte
    s = main.session_manager.get("22901970201")
    assert s["profil"]["preferences"]["mots_cles"] == "Aide comptable"      # notre vieille devinette est refaite
    assert "_feedback_kb" not in s and len(s["last_offers"]) == 2


def test_un_domaine_dit_ne_bouge_pas(matin):
    for i, dit in enumerate(("Excel", "logistique", "audit et fiscalité")):
        matin.compte(f"2290197021{i}", _cv("Aide comptable", "gestion", *BUREAU, mots_cles=dit))
    matin.tournee()
    assert [main.session_manager.get(f"2290197021{i}")["profil"]["preferences"]["mots_cles"] for i in range(3)] == ["Excel", "logistique", "audit et fiscalité"]


def test_qui_change_de_metier_ne_recoit_plus_lancien(matin):
    matin.pool += [_offre("Recrutement d'un comptable à Cotonou"), _offre("Magasinier à Cotonou")]
    matin.compte("22901970220", _cv(mots_cles="comptable"))
    asyncio.run(main.collect(_auth=True))              # choisie hier, pas encore envoyée
    s = main.session_manager.get("22901970220")
    s["profil"]["preferences"]["mots_cles"] = "magasinier"; main.session_manager.set("22901970220", s)
    texte = matin.tournee()["22901970220"]
    assert "Magasinier" in texte and "comptable" not in texte


def test_qui_change_de_pays_ne_recoit_plus_celles_de_lancien(matin):
    matin.pool += [_offre("Recrutement d'un comptable à Cotonou"), _offre("Comptable à Lomé", "tg")]
    matin.compte("22901970221", _cv(mots_cles="comptable"))
    asyncio.run(main.collect(_auth=True))
    s = main.session_manager.get("22901970221")
    s["profil"]["preferences"]["pays_cibles"] = "Togo"; main.session_manager.set("22901970221", s)
    texte = matin.tournee()["22901970221"]
    assert "Lomé" in texte and "Cotonou" not in texte


def test_les_offres_davant_la_v4911_sont_relues(matin):
    """Choisies par l'ancienne règle, elles attendaient déjà en base le jour du déploiement."""
    uid = "22901970230"
    matin.compte(uid, _cv(mots_cles="infirmier"))
    for t in ("LEAD (Learn, Excel, Achieve) Field Engineer", "Infirmier diplômé d'État"):
        main.opp_store.add(uid, {"titre": t, "url": f"https://vieux.test/{len(t)}", "type": "emploi", "score_composite": 62})
    texte = matin.tournee()[uid]
    assert "Infirmier" in texte and "Engineer" not in texte
    assert main.opp_store.pending(uid, 60) == []       # et l'autre ne reviendra pas demain


def test_une_offre_deja_montree_ne_revient_pas_le_matin(matin):
    uid, vue = "22901970240", _offre("Comptable à Cotonou")
    matin.pool += [vue]
    matin.compte(uid, {**_cv(mots_cles="comptable"), "memoire": {"vus": [vue["url"]]}})
    assert matin.tournee() == {}
    main.opp_store.add(uid, {**_offre("Comptable à Parakou"), "score_composite": 80}, montree=True)
    assert main.opp_store.pending(uid, 60) == []


def test_un_seul_pouce_baisse_ne_supprime_pas_le_metier(matin):
    """Un 👎 passait l'offre de 62 à 54, donc sous le seuil d'envoi : plus un seul poste de ce type, sans le dire."""
    matin.pool += [_offre("Comptable à Cotonou")]
    signal = main._offer_signal({"titre": "Comptable à Cotonou", "type": "emploi"})
    for uid, votes in (("22901970250", 1), ("22901970251", 3)):
        matin.compte(uid, _cv(mots_cles="comptable"))
        for _ in range(votes):
            main.opp_store.add_feedback(uid, signal, -1)
    assert list(matin.tournee()) == ["22901970250"]


def test_un_pouce_baisse_recule_loffre_sans_la_perdre(matin):
    """Au dixième rang, huit points de moins passaient sous le seuil d'envoi : l'offre disparaissait sans un mot."""
    uid = "22901970252"
    matin.pool += [_offre(f"Comptable à {v}") for v in ("Cotonou", "Parakou", "Ouidah", "Bohicon", "Abomey", "Natitingou", "Djougou", "Kandi", "Lokossa", "Allada")]
    matin.compte(uid, _cv(mots_cles="comptable"))
    assert len({main._offer_signal(o) for o in matin.pool}) == 1      # un vote les touche toutes
    main.opp_store.add_feedback(uid, main._offer_signal(matin.pool[0]), -1)
    asyncio.run(main.collect(_auth=True))
    assert len(main.opp_store.pending(uid, 60)) == len(pertinence.classe(matin.pool, ["comptable"])) >= 9


# ── 3. Répondre aux offres du matin ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("dit, cherche, profil", [
    ("plutôt logistique", "emploi logistique Bénin", ("logistique", "Bénin")),
    ("non, au Togo", "emploi comptable Togo", ("comptable", "Togo")),
    ("et au Canada ?", "emploi comptable Canada", ("comptable", "Bénin")),        # elle explore, elle ne change pas de cible
    ("et pour ma sœur infirmière ?", None, ("comptable", "Bénin")),
])
def test_repondre_a_lenvoi_du_matin(matin, _sans_ia_ni_recherche, dit, cherche, profil):  # noqa: F811
    uid = f"2290197027{len(dit)}"                      # un compte par cas : une offre envoyée ne revient pas
    matin.pool += [_offre("Comptable à Cotonou")]
    matin.compte(uid, _cv(mots_cles="comptable"))
    matin.tournee()
    s = main.session_manager.get(uid)
    s["recherche"]["le"] = (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat()      # elle lit à midi
    msg, s = _parle(s, dit)
    assert ("Réponds *oui* ou *non*" in msg) == (profil != ("comptable", "Bénin"))
    assert s["profil"]["preferences"]["mots_cles"] == "comptable" and s["profil"]["preferences"]["pays_cibles"] == "Bénin"
    if "Réponds *oui*" in msg:
        _, s = _parle(s, "oui")
    if cherche:
        assert _sans_ia_ni_recherche["recherches"][-1] == cherche
    prefs = s["profil"]["preferences"]
    assert (prefs["mots_cles"], prefs["pays_cibles"]) == profil


def test_la_premiere_minteresse_apres_lenvoi_du_matin(matin):
    matin.pool += [_offre("Comptable à Cotonou")]
    matin.compte("22901970261", _cv(mots_cles="comptable"))
    matin.tournee()
    msg, _ = _parle(main.session_manager.get("22901970261"), "la 1re m'intéresse")
    assert "Comptable à Cotonou" in msg and "/postuler" in msg


# ── 4. « Les offres ne correspondent pas » ───────────────────────────────────────────────────
PLAINTES = {
    "tout": ["Les offres ne correspondent pas", "les offres correspondent pas à mon profil", "vos offres ne m'intéressent pas", "aucune offre ne m'intéresse",
             "aucune ne me correspond", "ça ne correspond pas à ce que je cherche", "ce n'est pas ce que je cherche", "pas adapté à mon profil",
             "il n'y a rien d'intéressant", "offres pas pertinentes", "pas intéressé", "hors sujet", "tes offres sont nulles", "👎",
             "tu m'envoies toujours les mêmes offres", "pourquoi tu m'envoies ça ?", "pourquoi je reçois ces offres"],
    "metier": ["c'est pas mon domaine", "rien à voir avec mon métier", "je ne suis pas informaticien"],
    "pays": ["les offres sont trop loin", "c'est pas dans mon pays", "elles sont toutes au Canada", "il n'y a rien au Bénin"],
    "niveau": ["je n'ai pas le niveau pour ces offres", "ils demandent trop d'expérience", "je n'ai pas le diplôme demandé"],
    "perime": ["les offres sont expirées", "la 2 est clôturée", "cette offre n'est plus disponible"],
    "lien": ["les liens ne marchent pas", "le lien est mort"],
    "rien_recu": ["je ne reçois plus d'offres", "je reçois pas les offres", "je ne reçois aucune offre"],
}
PAS_DES_PLAINTES = [
    "les offres correspondent bien", "merci", "quelles offres correspondent à mon profil ?", "je cherche une offre de stage", "au Togo", "comptable",
    "l'offre 2 m'intéresse", "c'est quoi le salaire ?", "mon passeport est expiré", "je ne suis pas inscrit", "je ne suis pas béninois",
    "je n'ai pas de CV", "je n'ai pas d'expérience", "comment postuler à la 2 ?", "non", "je veux des offres au Bénin", "la première me plaît",
    "je n'ai pas d'argent pour les frais", "je ne reçois pas mon CV", "l'offre est encore ouverte ?", "👍"]


@pytest.mark.parametrize("raison, dit", [(r, d) for r, dits in PLAINTES.items() for d in dits])
def test_une_plainte_est_comprise(raison, dit):
    assert accueil.offres_refusees(dit, True)[0] == raison


@pytest.mark.parametrize("dit", PAS_DES_PLAINTES)
def test_une_demande_nest_pas_une_plainte(dit):
    assert accueil.offres_refusees(dit, True) == ("", "")


@pytest.mark.parametrize("dit", ["trop loin", "c'est pas mon domaine", "je n'ai pas le niveau", "mon lien ne marche pas", "le cours ne me plaît pas", "👎"])
def test_sans_offres_sous_les_yeux_on_ne_devine_pas(dit):
    assert accueil.offres_refusees(dit, False) == ("", "")


def _apres_des_offres(uid="22901970270", **plus):
    s = {**_inscrit(uid), "username": "x", **plus}
    main._attach_feedback(s, [{"titre": "Vendeur", "type": "emploi", "url": "https://a.test/1"}, {"titre": "Caissier", "type": "emploi", "url": "https://a.test/2"}])
    main._push(s, "user", "/veille"); main._push(s, "assistant", "1. Vendeur 2. Caissier")
    main._noter_recherche(s, "", "1. Vendeur 2. Caissier")
    main._push(s, "user", "non"); main._push(s, "assistant", "Je note que tu ne souhaites pas préparer ta candidature.")
    return s


def test_le_message_recu_ce_matin_la(matin, _sans_ia_ni_recherche):  # noqa: F811
    msg, s = _parle(_apres_des_offres(), "Les offres ne correspondent pas")
    assert "emploi · gestion · Bénin" in msg and "Qu'est-ce qui ne va pas" in msg and "capture" not in msg
    assert not _sans_ia_ni_recherche["recherches"]     # on demande d'abord : relancer la même chose ne servirait à rien
    assert len(matin.alertes) == 1 and "1. Vendeur ; 2. Caissier" in matin.alertes[0] and "emploi · gestion · Bénin" in matin.alertes[0]
    assert "Le bot venait d'écrire" in matin.alertes[0]
    s["recherche"]["le"] = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    msg, s = _parle(s, "je suis comptable")
    assert _sans_ia_ni_recherche["recherches"] == ["emploi comptable Bénin"] and "Réponds *oui* ou *non*" in msg
    msg, s = _parle(s, "oui")
    assert s["profil"]["preferences"]["mots_cles"] == "comptable" and "C'est noté" in msg


def test_chaque_exemple_propose_relance_la_recherche(_sans_ia_ni_recherche):  # noqa: F811
    """Le bot dit « réponds : plutôt comptable, au Togo, un stage… ». Une réponse qu'il ne suivrait pas serait un mensonge."""
    import re
    for raison in ("tout", "pays", "niveau", "rien_recu"):
        exemples = re.findall(r"«\s*(.+?)\s*»", accueil.que_changer(raison, "emploi · gestion · Bénin"))
        assert exemples
        for dit in exemples:
            _sans_ia_ni_recherche["recherches"].clear()
            s = _apres_des_offres()
            main._demander_quoi_changer(s, raison)
            main._push(s, "assistant", accueil.que_changer(raison, "emploi · gestion · Bénin"))
            _parle(s, dit)
            assert _sans_ia_ni_recherche["recherches"], dit


@pytest.mark.parametrize("dit, cherche", [
    ("les offres ne correspondent pas, plutôt comptable", "emploi comptable Bénin"),
    ("c'est pas mon domaine, je fais de la couture", "emploi couture Bénin"),
    ("les offres sont trop loin, je cherche au Togo", "emploi gestion Togo"),
])
def test_la_correction_dite_dans_la_plainte(matin, _sans_ia_ni_recherche, dit, cherche):  # noqa: F811
    msg, _ = _parle(_apres_des_offres(), dit)
    assert _sans_ia_ni_recherche["recherches"] == [cherche] and "Qu'est-ce qui" not in msg and matin.alertes


def test_seul_un_refus_du_metier_compte_comme_un_vote(monkeypatch):
    votes = []
    monkeypatch.setattr(main.opp_store, "add_feedback", lambda uid, sig, v: votes.append((sig, v)))
    for dit in ("Les offres ne correspondent pas", "trop loin", "aucune offre ne m'intéresse"):
        _parle(_apres_des_offres(), dit)
    assert votes == []                                 # chez un comptable, « trop loin » écartait la comptabilité
    _parle(_apres_des_offres(), "c'est pas mon métier")
    assert votes == [("emploi|vendeur", -1), ("emploi|caissier", -1)]


def test_un_non_sans_raison_ne_vote_pas(monkeypatch):
    """Dit de vieilles offres, « pas pour moi » comptait contre leur métier ; il ne doit pas non plus compter pour."""
    votes = []
    monkeypatch.setattr(main.opp_store, "add_feedback", lambda uid, sig, v: votes.append(v))
    s = {**_inscrit("22901970276"), "last_offers": [{"titre": "Comptable", "sig": "x"}]}
    msg, _ = asyncio.run(main._ap_avis_offres(s, "pas pour moi", "pas pour moi", "", "down"))
    assert votes == [] and "Qu'est-ce qui ne va pas" in msg
    asyncio.run(main._ap_avis_offres(s, "super", "super", "", "up"))
    assert votes == [1]


def test_corriger_pour_un_proche_ne_touche_pas_au_profil():
    _, s = _parle(_apres_des_offres(), "Les offres ne correspondent pas")
    _, s = _parle(s, "comptable, c'est pour mon frère")
    assert s["profil"]["preferences"]["mots_cles"] == "gestion"


def test_aucune_offre_ne_minteresse_nest_pas_un_compliment():
    s = {"last_offers": [{"sig": "a"}]}
    assert main._offers_feedback_nl("aucune offre ne m'intéresse", s) == "down"
    assert main._offers_feedback_nl("ca correspond pas", s) == "down"
    assert main._offers_feedback_nl("pas mal, ça correspond", s) == "up" == main._offers_feedback_nl("👍", s)


def test_une_caissiere_qui_vise_la_caisse_ne_change_pas_de_metier():
    assert not main._is_reconversion({"profil": _cv("Caissière", "", "Excel", "accueil", mots_cles="Caissière"), "historique": []})


# ── 5. Se sentir écouté ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dit, attendu", [
    ("tu ne comprends rien", "répondu à côté"), ("tu réponds à côté", "répondu à côté"), ("tu répètes la même chose", "répondu à côté"),
    ("le bot est nul", "je suis désolé"), ("je suis déçu", "je suis désolé"), ("je perds mon temps", "je suis désolé"),
    ("merci pour rien", "je suis désolé"), ("ça ne sert à rien", "je suis désolé"),
    ("ça ne marche pas", "capture"), ("je n'ai pas compris", "mal exprimé"),
])
def test_un_reproche_est_entendu_et_transmis(matin, dit, attendu):
    msg, _ = _parle(_inscrit("22901970280"), dit)
    assert attendu in msg and len(matin.alertes) == 1
    if "capture" not in attendu and "exprimé" not in attendu:
        assert "Ce que j'ai retenu de toi" in msg and "emploi · gestion · Bénin" in msg and "capture" not in msg


def test_corriger_ce_que_le_bot_a_retenu_relance(matin, _sans_ia_ni_recherche):  # noqa: F811
    _, s = _parle(_inscrit("22901970281"), "tu ne comprends rien")
    msg, s = _parle(s, "je cherche en logistique")
    assert _sans_ia_ni_recherche["recherches"] == ["emploi logistique Bénin"]
    _, s = _parle(s, "oui")
    assert s["profil"]["preferences"]["mots_cles"] == "logistique"


@pytest.mark.parametrize("dit", ["je suis découragée", "j'ai postulé partout et rien", "ça fait six mois que je cherche", "j'ai envoyé 40 CV sans réponse"])
def test_la_fatigue_de_chercher_nest_pas_un_bug(matin, dit):
    msg, _ = _parle(_inscrit("22901970282"), dit)
    assert "ne dit rien de ta valeur" in msg and matin.alertes == []


def test_une_demande_passe_avant_la_consolation(matin, _sans_ia_ni_recherche):  # noqa: F811
    msg, _ = _parle(_inscrit("22901970283"), "ça fait six mois que je cherche un poste de comptable")
    assert "valeur" not in msg


@pytest.mark.parametrize("dit", ["je suis déçu par mes résultats au bac", "ce programme est-il une perte de temps", "ma sœur est nulle en maths", "le service est ouvert le lundi",
                                 "j'en ai marre de mon travail"])
def test_une_deception_qui_ne_parle_pas_de_nous(dit):
    import routage
    assert routage.retour_dit(dit) == "" and not routage.decourage(dit), dit


def test_etre_decourage_par_le_bot_nest_pas_la_fatigue_de_chercher():
    import routage
    assert routage.decourage("je suis découragé") and not routage.decourage("tu m'as découragé")


def test_qui_se_plaint_deux_fois_nentend_pas_deux_fois_la_meme_chose(matin):
    un, s = _parle(_apres_des_offres("22901970284"), "Les offres ne correspondent pas")
    main._attach_feedback(s, s["last_offers"])
    deux, s = _parle(s, "les offres ne correspondent toujours pas")
    assert "déjà dit" in deux and "Décris-moi le poste" in deux and deux != un


def test_ne_plus_rien_recevoir_a_deux_explications(matin):
    msg, _ = _parle(_inscrit("22901970285"), "je ne reçois plus d'offres")
    assert "je n'envoie rien" in msg and "On élargit" in msg
    msg, _ = _parle(_inscrit("22901970285") | {"notif": {"enabled": False, "freq": "quotidien"}}, "je ne reçois plus d'offres")
    assert "/rappels on" in msg


# ── 6. Le tri : le pays est lu où il est écrit ───────────────────────────────────────────────
@pytest.mark.parametrize("offre, source, pays", [
    ({"titre": "Mécanicien H/F", "url": "https://www.novojob.com/cote-d-ivoire/offres-d-emploi/abidjan/1-mecanicien"}, {}, "ci"),
    ({"titre": "MEAL Assistant", "url": "https://reliefweb.int/job/1/meal", "resume": "Country: Kenya Organization: ACTED Closing date: 31 Dec"}, {}, "ke"),
    ({"titre": "Driver – WFP", "url": "https://unvacancies.org/jobs/1", "resume": "Drive for WFP in Serbia."}, {}, "rs"),
    ({"titre": "Consultant", "url": "https://unvacancies.org/jobs/2", "resume": "Work across Italy and Tunisia."}, {}, ""),
    ({"titre": "Réceptionniste", "url": "https://www.tanitjobs.com/job/1/x"}, {"pays_defaut": "tn"}, "tn"),
    ({"titre": "UNFPA Global Internship Roster", "url": "https://minajobs.net/emplois/unfpa-global-1"}, {"pays_defaut": "cm"}, ""),
    ({"titre": "Chargé de projet, Dakar", "url": "https://minajobs.net/emplois/charge-de-projet-1"}, {"pays_defaut": "cm"}, "sn"),
    ({"titre": "Sales Executive", "url": "https://jobs.test/9", "resume": ""}, {}, ""),
])
def test_le_pays_dun_poste(offre, source, pays):
    import collecte
    assert collecte._enrichit(dict(offre), {"type": "emploi", "scope": "both", **source})["pays"] == pays


def test_benin_city_est_au_nigeria():
    import sources_officielles as so
    assert so.pays_dans("Benin City", phrase=False) == ["ng"] == so.pays_dans("Benin, Nigeria · Smartphones", phrase=False)
    assert so.pays_dans("Cotonou, Bénin", phrase=False) == ["bj"]


def test_un_pays_appris_plus_tard_est_ecrit():
    import sqlite3
    o = {"titre": "Mécanicien", "url": "https://pays-tardif.test/1", "type": "emploi"}
    assert main.opp_store.add_source(o) and not main.opp_store.add_source({**o, "pays": "ci"})
    con = sqlite3.connect(main.opp_store._path)
    assert con.execute("SELECT pays FROM sources_offres WHERE url=?", (o["url"],)).fetchone() == ("ci",)


def test_un_onglet_de_menu_nest_pas_une_offre():
    onglet = {**_offre("Banque, microfinance, assurance", ""), "url": "https://minajobs.net/emplois/banque-assurance-finance"}
    assert pertinence.pas_une_offre(onglet["titre"], onglet["url"]) and not pertinence.pas_une_offre("Chargé de banque", "https://minajobs.net/emplois/charge-de-banque-douala-12")
    assert pertinence.classe([onglet, _offre("Agent de banque")], ["banque"]) != [] and onglet not in pertinence.classe([onglet], ["banque"])


def test_le_matin_on_nenvoie_pas_le_voisinage():
    voisin, loin = _offre("Finance Officer"), _offre("Traineeship, Tailor-Made Training", "")
    autres = [_offre(f"Chauffeur {i}") for i in range(20)]
    muet = _offre("Avis de recrutement multipostes") | {"resume": "comptable, chauffeur"}
    assert pertinence.classe([voisin, *autres], ["comptable"]) == [voisin]                      # à la demande, une réponse maigre se complète
    nomme = _offre("Avis de recrutement d'un gardien") | {"resume": "comptable, chauffeur"}      # le titre dit le poste : ce n'en est pas un
    assert [o["url"] for o in pertinence.classe([voisin, muet, nomme, *autres], ["comptable"], vises={"bj"}, voisins=False)] == [muet["url"]]
    assert pertinence.classe([loin], ["couture"]) == []
    assert pertinence.classe([_offre("Stagiaire réseaux sociaux")], ["réseaux informatiques"]) == []


def test_un_onglet_nentre_pas_au_pool(monkeypatch):
    rangees = []

    async def _front(sources):
        yield {"url": "https://minajobs.net", "type": "emploi", "scope": "both"}, [
            {"titre": "Banque, microfinance, assurance", "url": "https://minajobs.net/emplois/banque-assurance-finance"},
            {"titre": "Chargé de banque", "url": "https://minajobs.net/emplois/charge-de-banque-douala-12"}]

    async def _range(offres):
        rangees.extend(o["titre"] for o in offres); return len(offres)
    monkeypatch.setattr(main.collecte, "lire_de_front", _front); monkeypatch.setattr(main, "_range_au_pool", _range)
    monkeypatch.setattr(main.surveillance, "noter_sources", lambda *a: None)
    asyncio.run(main.ingest_feeds())
    assert rangees == ["Chargé de banque"]


def test_reserve_aux_nationaux_dun_pays_quon_ignore():
    import sources_officielles as so
    offre = {"titre": "Programme Officer, for nationals only", "type": "ong", "officiel": True, "pays": ""}
    assert so.refus(offre, {"iso": "bj"}) and not so.refus({**offre, "pays": "bj"}, {"iso": "bj"})
