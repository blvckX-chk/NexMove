"""Ce qu'une personne a confié et qu'on retient au-delà des derniers messages (v5.7)."""
import asyncio
import datetime
import json
import pathlib
import re

import pytest
from test_fil import _inscrit
from test_offres_du_matin import _parle

import accords
import confidences
import main
import memoire

ICI = pathlib.Path(__file__).resolve().parent
JEU = [x for x in map(json.loads, (ICI / "jeu_confidences.jsonl").read_text(encoding="utf-8").splitlines()) if "dit" in x]
LUNDI = datetime.date(2026, 12, 28)


@pytest.fixture(autouse=True)
def _un_modele_muet(monkeypatch):
    """Le pire cas : l'IA ne rend rien. Ce qui est retenu l'est par le code seul."""
    vus = []

    async def _ia(system, user, **k):
        vus.append(system)
        return {} if k.get("json_mode", True) else ""
    monkeypatch.setattr(main, "call_groq", _ia)
    monkeypatch.setattr(main, "_aujourdhui", lambda: LUNDI)
    return vus


def _dits(s):
    return [n["dit"] for n in main._dits(s)]


def _plus_tard(s, tours=16):
    for _ in range(tours):
        main._push(s, "user", "d'accord")
        main._push(s, "assistant", "Je reste là si tu as une question.")
    return s


# ── 1. Lire ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("x", [x for x in JEU if not x.get("limite")], ids=lambda x: f"{x['lot']}-{x['dit'][:45]}")
def test_chaque_phrase_du_jeu(x):
    assert bool(confidences.lues(x["dit"], LUNDI)) == x["garde"]


def test_rien_de_sensible_nest_garde_meme_dans_une_phrase_utile():
    for t in ("j'ai raté mon bac parce que j'étais malade", "je suis enceinte et je cherche un travail assis", "j'ai arrêté la fac à cause de ma dépression",
              "je ne peux pas travailler le vendredi, je vais à la mosquée", "j'ai perdu mon emploi quand mon mari est mort", "je n'ai pas de papiers donc pas de compte bancaire"):
        assert confidences.lues(t, LUNDI) == [], t
    assert confidences.lues("grâce à Dieu j'ai eu mon bac l'an dernier", LUNDI)[0]["dit"] == "j'ai eu mon bac l'an dernier"
    assert confidences.lues("j'ai travaillé deux ans à l'hôpital comme aide-soignante", LUNDI), "un métier, pas une maladie"


def test_ce_quelle_dit_delle_un_mauvais_jour_ne_la_definit_pas():
    for t in ("je suis un échec", "mes parents pensent que je suis un raté", "je suis bon à rien et sans emploi", "je suis une incapable, j'ai raté mon bac"):
        assert confidences.lues(t, LUNDI) == [], t


def test_une_annonce_ou_une_commande_nest_pas_une_confidence():
    for t in ("efface mon adresse", "/orientation j'ai raté mon bac", "j'ai vu ça : https://exemple.org/offre et j'ai 3 ans d'expérience", "J'ai le plaisir de postuler.\n" * 10, "si j'ai mon bac je peux faire quoi ?",
              "mon numéro est le 97 00 00 00 et je travaille le soir"):
        assert confidences.lues(t, LUNDI) == [], t


def test_un_eleve_ne_laisse_rien_sur_sa_famille():
    """La page de confidentialité, §9 : « Pas d'adresse, pas de données sur ta famille »."""
    s = _inscrit("conf-eleve", niveau="terminale")
    assert accords.mineur(s)
    for t in ("mon père veut que je fasse médecine", "mes parents peuvent mettre 300 000 par an", "je ne peux pas quitter Cotonou, j'ai des enfants à garder", "je déteste les maths"):
        _, s = _parle(s, t)
    assert _dits(s) == ["je déteste les maths"]
    garde = json.dumps({k: s["profil"].get(k) for k in ("contraintes", "profil_plus")}, ensure_ascii=False)
    assert not re.search(r"père|parents|enfants", garde), garde
    page = (ICI.parent / "web/confidentialite.html").read_text(encoding="utf-8")
    assert "pas de données sur ta famille" in page


def test_qui_se_dit_eleve_apres_coup_perd_ces_notes():
    notes = confidences.lues("j'ai deux frères à charge. j'adore le dessin", LUNDI) + confidences.lues("mon oncle paie ma scolarité", LUNDI)
    assert [n["dit"] for n in confidences.garder(notes, [], LUNDI, mineur=True)] == ["j'adore le dessin"]


# ── 2. Retenir ──────────────────────────────────────────────────────────────────
def test_la_derniere_version_lemporte():
    notes = confidences.lues("je n'ai pas d'ordinateur", LUNDI)
    notes = confidences.garder(notes, confidences.lues("j'ai acheté un ordinateur", LUNDI), LUNDI)
    assert [n["dit"] for n in notes] == ["j'ai acheté un ordinateur"]


def test_douze_au_plus_et_les_phrases_de_passage_ne_chassent_pas_le_reste():
    notes = confidences.lues("j'ai deux enfants", LUNDI)
    for dit in ("je vends du gari", "mon patron voyage souvent", "j'apprends la soudure", "je partage une chambre", "mon téléphone capte mal", "je range un dépôt",
                "notre atelier ferme tôt", "je répare des vélos"):
        notes = confidences.garder(notes, [{"f": "situation", "dit": dit, "le": "2026-12-28"}], LUNDI)
    assert notes[0]["dit"] == "j'ai deux enfants" and len(notes) == 1 + confidences.DE_PASSAGE
    beaucoup = [{"f": "famille", "dit": f"ma cousine {i} vit avec moi", "le": "2026-12-28"} for i in range(30)]
    assert len(confidences.garder([], beaucoup, LUNDI)) == confidences.PLUSIEURS


def test_ce_quelle_a_dit_se_relit_seize_echanges_plus_loin():
    """En v5.6, cinq confidences sur cent quatre étaient encore sous les yeux du conseiller à ce moment-là."""
    s = _inscrit("conf-loin")
    _, s = _parle(s, "j'ai deux enfants et je ne peux pas quitter Cotonou")
    _plus_tard(s)
    assert "enfants" not in json.dumps(s["historique"]), "le fil, lui, est passé à autre chose"
    lu = main._consigne_conseiller(s, "tu me conseilles quoi ?", "tu me conseilles quoi ?").lu
    assert "« j'ai deux enfants et je ne peux pas quitter Cotonou » (dit le 28 décembre 2026)" in lu


def test_ce_qui_est_encore_dans_le_fil_nest_pas_ecrit_deux_fois():
    s = _inscrit("conf-pres")
    _, s = _parle(s, "je n'ai pas d'ordinateur")
    assert "confié plus tôt" not in main._conversation_context(s)


def test_son_nom_ne_part_pas_avec_une_confidence():
    s = _inscrit("conf-nom")
    s["profil"]["identite"] = {"nom": "Marie Dupont"}
    _, s = _parle(s, "moi Marie j'ai travaillé trois ans comme caissière")
    lu = main._consigne_conseiller(_plus_tard(s), "et alors ?", "et alors ?").lu
    assert "caissière" in lu and "Marie" not in lu


def test_un_premier_visiteur_reste_un_premier_visiteur():
    """Une case vide écrite dans le profil faisait dire « content de te revoir » à qui arrivait."""
    s = {"user_id": "conf-neuf", "chat_id": "1", "channel": "whatsapp", "etape": "WELCOME", "historique": [], "profil": {}}
    msg, s = _parle(s, "/start")
    assert "revoir" not in msg and "dits" not in (s["profil"].get("profil_plus") or {})


# ── 3. Le modèle montre du doigt, le code décide ────────────────────────────────
def test_le_modele_designe_mais_necrit_pas():
    t = "Bon voilà. Ma vie c'est le tissage depuis toujours. Tu me conseilles quoi ?"
    assert confidences.lues(t, LUNDI) == [], "les motifs ne l'ont pas vu"
    assert [n["dit"] for n in confidences.proposee("ma vie c'est le tissage depuis toujours", t, LUNDI)] == ["Ma vie c'est le tissage depuis toujours"]
    for invente in ("elle a trois enfants et vit à Parakou", "tisserande depuis vingt ans", "", "  "):
        assert confidences.proposee(invente, t, LUNDI) == [], invente


def test_le_modele_ne_passe_pas_outre_les_interdits():
    for t in ("ma vie c'est la prière", "je porte le voile à cause de ma religion", "je suis suivie pour un cancer"):
        assert confidences.proposee(t, t, LUNDI) == [], t
    assert confidences.proposee("ma tante me loge", "ma tante me loge", LUNDI, mineur=True) == []


def test_la_phrase_designee_est_gardee_par_le_conseiller(monkeypatch):
    async def _ia(system, user, **k):
        assert confidences.FORME_RETENIR in system
        return {"retenir": "ma vie c'est le tissage", "message": "Le tissage peut devenir un métier. Tu vends déjà ?"}
    monkeypatch.setattr(main, "call_groq", _ia)
    s = _inscrit("conf-designe")
    asyncio.run(main._ap_conseiller(s, "tu sais, ma vie c'est le tissage", "tu sais, ma vie c'est le tissage", "2026-12-28T00:00:00+00:00", None))
    assert _dits(s) == ["tu sais, ma vie c'est le tissage"], "sa phrase entière, pas celle du modèle"


# ── 4. Montrer, oublier ─────────────────────────────────────────────────────────
def test_elle_les_voit_et_en_oublie_une_seule():
    s = _inscrit("conf-oubli")
    for t in ("j'ai deux enfants et je ne peux pas quitter Cotonou", "mes parents peuvent mettre 300 000 par an maximum"):
        _, s = _parle(s, t)
    fiche, s = _parle(s, "que sais-tu de moi ?")
    assert "« j'ai deux enfants et je ne peux pas quitter Cotonou » (28 décembre 2026)" in fiche and "300 000" in fiche
    assert fiche.count("quitter") == 1, "le bout de phrase relevé à côté ne se répète pas"
    demande, s = _parle(s, "oublie mes enfants")
    assert "J'oublie ça" in demande and "deux enfants" in demande and "300 000" not in demande
    fait, s = _parle(s, "oui")
    assert "C'est oublié" in fait and "enfants" not in fait
    assert _dits(s) == ["mes parents peuvent mettre 300 000 par an maximum"]
    reste = json.dumps({k: v for k, v in s.items() if k != "_retenu"}, ensure_ascii=False)
    assert "enfants" not in reste and "quitter" not in reste


def test_oublie_ca_retire_ce_que_le_dernier_message_a_appris():
    s = _inscrit("conf-ca")
    _, s = _parle(s, "bonjour")
    _, s = _parle(s, "je n'ai pas d'ordinateur")
    msg, s = _parle(s, "oublie ça")
    assert "ordinateur" in msg
    _, s = _parle(s, "oui")
    assert _dits(s) == []


def test_la_fiche_montre_tout_ce_qui_est_note():
    s = _inscrit("conf-tout")
    s["profil"]["profil_plus"] = {"dits": [{"f": "famille", "dit": f"ma cousine numéro {i} vit avec moi depuis {i} ans", "le": "2026-12-28"} for i in range(1, 13)]}
    assert all(f"cousine numéro {i} " in memoire.fiche(s) for i in range(1, 13))


def test_la_copie_de_ses_donnees_les_montre_en_clair():
    s = _inscrit("conf-copie")
    _, s = _parle(s, "j'ai deux enfants")
    copie_ = main.copie.rediger({"profiles": [{"data": json.dumps({"profil": s["profil"]})}], "sessions": [{"data": json.dumps(s)}]}, "conf-copie", [], datetime.datetime(2026, 12, 31))
    assert "choses confiées :" in copie_ and "« j'ai deux enfants » (28 décembre 2026)" in copie_
    assert not re.search(r"^\s*(?:f|dit) :", copie_, re.M)


# ── 5. Prendre des nouvelles ────────────────────────────────────────────────────
@pytest.mark.parametrize("dit,jour", [("j'ai un entretien demain", "2026-12-29"), ("j'ai un examen mardi", "2026-12-29"), ("je passe le concours le 12 janvier", "2027-01-12"),
                                      ("j'ai un entretien dans trois jours à la banque", "2026-12-31"), ("j'ai rendez-vous à la banque après-demain", "2026-12-30"), ("j'ai un oral lundi", "2027-01-04")])
def test_le_jour_du_rendez_vous(dit, jour):
    assert confidences.lues(dit, LUNDI)[0]["pour"] == jour


def test_elle_revient_apres_son_entretien(monkeypatch, _un_modele_muet):
    s = _inscrit("conf-retour")
    _, s = _parle(s, "j'ai un entretien mercredi à la banque")
    avant, s = _parle(s, "bonjour")
    assert "passé comment" not in avant, "il n'a pas encore eu lieu"
    monkeypatch.setattr(main, "_aujourdhui", lambda: datetime.date(2027, 1, 2))
    msg, s = _parle(s, "bonjour")
    assert "« j'ai un entretien mercredi à la banque »" in msg and "passé comment" in msg
    assert "ELLE REVIENT TE SALUER" in _un_modele_muet[-1]
    encore, s = _parle(s, "bonjour")
    assert "passé comment" not in encore, "une seule fois"
    assert "c'était le 30 décembre 2026, c'est passé" in main._consigne_conseiller(_plus_tard(s), "ok", "ok").lu


def test_un_vieux_rendez_vous_sefface():
    note = confidences.lues("j'ai un entretien demain", LUNDI)
    assert confidences.garder(note, [], LUNDI + datetime.timedelta(days=30)) and not confidences.garder(note, [], LUNDI + datetime.timedelta(days=60))
    assert confidences.des_nouvelles(note, LUNDI + datetime.timedelta(days=30)) is None, "un mois après, la question arrive trop tard"


# ── 6. Ne rien perdre, ne rien garder de trop ───────────────────────────────────
def test_un_nouveau_cv_ne_fait_pas_oublier_ce_quelle_a_dit():
    """Envoyer ou créer un CV remplaçait le profil : le test d'orientation, les contraintes et les confidences partaient avec l'ancien."""
    s = _inscrit("conf-cv", mots_cles="couture")
    s["profil"].update(profil_plus={"orientation": {"riasec": ["A"]}, "dits": confidences.lues("j'ai deux enfants", LUNDI)}, contraintes={"budget": "pas d'argent"})
    assert main._changer_de_cv(s, {"identite": {"nom": "Marie Dupont"}, "preferences": {"mots_cles": "vente", "niveau": "licence"}})
    p = s["profil"]
    assert _dits(s) == ["j'ai deux enfants"] and p["profil_plus"]["orientation"] and p["contraintes"]["budget"] and p["preferences"]["mots_cles"] == "couture"
    code = (ICI.parent / "api/main.py").read_text(encoding="utf-8")
    assert len(re.findall(r"^    deja_la = _changer_de_cv\(session, profil\)$", code, re.M)) == 2, "les deux chemins, envoyé et créé"


def test_les_autres_captures_respectent_les_memes_interdits(monkeypatch):
    async def _ia(system, user, **k):
        return {"motivation": "prier davantage", "contraintes": "enceinte de quatre mois", "aspiration": "ouvrir un atelier", "interets": "couture"}
    monkeypatch.setattr(main, "call_groq", _ia)
    s = _inscrit("conf-ancien")
    asyncio.run(main._enrich_profile(s, "je veux ouvrir un atelier plus tard, parce que j'aime la couture"))
    assert s["profil"]["profil_plus"] == {"aspiration": "ouvrir un atelier", "interets": "couture"}
    main._capture_life_constraints(s, "je suis sans papiers et je n'ai pas les moyens")
    assert "visa" not in s["profil"]["contraintes"]


def test_un_entretien_simule_nest_pas_une_confidence():
    s = _inscrit("conf-simule")
    s["sim_mode"] = True
    _parle(s, "j'ai travaillé trois ans comme caissière")
    assert _dits(s) == []
