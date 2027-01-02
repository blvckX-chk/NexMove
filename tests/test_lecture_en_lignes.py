"""v5.17 : une annonce se lit comme elle est écrite. Une page range ce qu'elle paie en listes, une publication LinkedIn colle de faux caractères gras,
et « visa fees are not covered » dit le contraire de « visa fees are covered »."""
import asyncio
from datetime import date

import pytest
from test_fil import _inscrit

import chaine
import collecte
import conditions
import db
import doute
import employeurs as emp
import fiches
import main
import offres_publiques as op
from texte import ecriture_simple, nom_cite, sans_ses_mots

JOUR = date(2027, 1, 2)


def _gras(t):
    def une(c):
        return chr(0x1D5D4 + ord(c) - 65) if "A" <= c <= "Z" else chr(0x1D5EE + ord(c) - 97) if "a" <= c <= "z" else chr(0x1D7EC + ord(c) - 48) if "0" <= c <= "9" else c
    return "".join(map(une, t))


def _argent(texte):
    return {k: v[0] for k, v in conditions.lire(texte, JOUR)["argent"].items()}


PAGE = """<h1>Relais Essai Youth Fellowship 2027</h1><p>It is open to Africans aged 18 to 35 only.</p>
<h2>2. Who can apply</h2><ul><li>Africans aged 18–35 inclusive on the closing date, 30 May 2027.</li><li><p>Young people working on climate or health.</p></li></ul>
<h2>3. What the funded place covers</h2><ul><li>Approved return travel to Kigali.</li><li><p>Accommodation for five nights.</p></li><li>Airport transfers.</li></ul>
<p>Not covered: visa fees, travel insurance, passport costs and personal expenses. There is no application fee.</p>
<h2>4. How to apply</h2><p>The form takes ten minutes. Applications close 30 May 2027 at 23:59 East Africa Time (EAT).</p>
<h2>5. Questions</h2><ul><li>Does the fellowship cover meals?</li></ul><p>The organisers have not confirmed meals.</p>"""

PUBLICATION = f"""✈️ {_gras("Et si tu partais en juillet 2027")} ?

Le programme {_gras("Relais Essai 2027")} offre {_gras("50 places")} à de jeunes Africains pour participer au Sommet des associations, à {_gras("Kigali")}, au Rwanda.

👥 {_gras("Qui peut postuler")}
🔹 Les Africains âgés de {_gras("18")} à {_gras("35 ans")} au 30 mai 2027
🔹 Les jeunes engagés dans leur quartier, avec ou sans association

🎁 {_gras("Ce qui est pris en charge")}
🔹 Le {_gras("billet aller-retour")}
🔹 {_gras("Cinq nuits d'hébergement")}

📝 {_gras("Comment postuler")}
Le formulaire prend dix minutes.

🔗 https://lnkd.in/essai

⏳ Date limite : {_gras("30 mai 2027")} à {_gras("20 h 59")}, heure de Dakar

⚠️ Le visa et l'assurance voyage restent à {_gras("votre charge")}."""


@pytest.mark.parametrize("texte, attendu", [
    # Une négation l'emporte toujours. Les quatre premières se lisaient « pris en charge » ou « remboursé ».
    ("Visa fees are not covered.", {"visa": "charge"}),
    ("L'hébergement n'est pas pris en charge.", {"logement": "charge"}),
    ("Travel expenses will not be reimbursed.", {"billet": "charge"}),
    ("Participants cover their own travel costs.", {"billet": "charge"}),
    ("The rest of the expenses, including accommodation, have to be covered by the candidate themselves.", {"logement": "charge"}),
    ("Recipients must plan for accommodation and travel.", {"logement": "charge", "billet": "charge"}),
    ("Les frais de visa ne sont pas couverts.", {"visa": "charge"}),
    ("All costs are covered except meals.", {"repas": "charge"}),
    # La proposition, pas la phrase.
    ("We cover flights and accommodation, but participants are responsible for visa fees and meals.", {"billet": "paye", "logement": "paye", "repas": "charge", "visa": "charge"}),
    ("The fellowship covers flights, accommodation and meals, not including visa fees.", {"billet": "paye", "logement": "paye", "repas": "paye", "visa": "charge"}),
    ("Travel, accommodation and visa fees are fully covered.", {"billet": "paye", "logement": "paye", "visa": "paye"}),
    ("Le logement est à la charge de l'organisateur.", {"logement": "paye"}),
    # L'assurance voyage n'est pas le voyage, un comité n'est pas une pension, la science des aliments n'est pas un repas.
    ("Travel insurance is not covered.", {}), ("Supported by contributions from donors and board members.", {}),
    ("We provide support to students in Food Science and Technology.", {}),
    # Ne pas savoir n'est ni oui ni non.
    ("The announcement does not specify whether accommodation is provided.", {}), ("Does the bursary cover accommodation?", {}),
    ("Unlike some programmes that cover accommodation and meals, this one pays fees.", {}),
    ("Applicants should consider the implications of spending a year abroad, including travel.", {}),
    ("Does the bursary cover accommodation? No, students find their own room.", {"logement": "charge"}),
    # « Nous ne parrainons pas de visa » : souvent, il faut déjà avoir le droit de travailler là-bas.
    ("The Foundation cannot offer visa sponsorship.", {"visa": "sans"}),
])
def test_ce_qui_est_paye_et_ce_qui_ne_lest_pas(texte, attendu):
    assert _argent(texte) == attendu


@pytest.mark.parametrize("texte, attendu", [
    ("Benefits\n• Round-trip airfare\n• Accommodation and meals\n• Visa costs\nEligibility\n• Travel to remote areas is required", {"billet": "paye", "logement": "paye", "repas": "paye", "visa": "paye"}),
    ("Ce qui est pris en charge\n- Le billet aller-retour\n- Cinq nuits d'hébergement\nÀ votre charge\n- Le visa et l'assurance voyage\n- Les repas", {"billet": "paye", "logement": "paye", "visa": "charge", "repas": "charge"}),
    ("Expenses Not Covered by the Bursary\nApplicants should plan ahead.\nThese include:\n• Meals.\n• Transport to campus.", {"repas": "charge"}),          # aller en cours n'est pas un voyage
    ("The programme does not confirm coverage for:\n• Accommodation\n• Meals", {}),
    ("Benefits: flight, accommodation", {"billet": "paye", "logement": "paye"}),
])
def test_le_titre_dune_liste_vaut_pour_ses_lignes(texte, attendu):
    assert _argent(texte) == attendu


@pytest.mark.parametrize("texte, attendu", [
    ("Applicants must be aged 18–35 years.", (18, [35])), ("Youth aged 18 to 35 only.", (18, [35])), ("Ages 18–35 can apply.", (18, [35])),
    ("38 percent of youth aged 18 to 24 are not in employment.", (None, [])), ("One category is for organisations led by individuals aged 18-30.", (None, [])),
])
def test_lage_ecrit_avec_un_long_tiret(texte, attendu):
    c = conditions.lire(texte, JOUR)
    assert (c.get("mini"), c["maxis"]) == attendu


def test_une_page_entiere():
    c = conditions.lire(collecte._lignes_de_flux(PAGE), JOUR)
    assert {k: v[0] for k, v in c["argent"].items()} == {"billet": "paye", "logement": "paye", "visa": "charge"}
    assert (c["mini"], set(c["maxis"]), c["age_au"], c["dates"]) == (18, {35}, date(2027, 5, 30), [date(2027, 5, 30)])


def test_le_texte_a_plat_na_pas_change():
    """Les dates, les pays exigés et les résumés se lisent toujours sur le texte d'avant."""
    assert collecte._a_plat(collecte._lignes_de_flux(PAGE)) == collecte._texte_de_flux(PAGE)
    p = main._HTMLText()
    p.feed(PAGE + "<script>var visa = 'covered';</script>")
    assert p.text() == collecte._texte_de_flux(PAGE) and p.lignes().count("\n• ") == 6 and "• Accommodation for five nights." in p.lignes()


# ── L'heure de clôture ────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("texte, pays, attendu", [
    ("Applications close 30 May 2027 at 23:59 East Africa Time (EAT)", "bj", "Ça ferme à 23 h 59, heure d'Afrique de l'Est : 21 h 59 au Bénin."),
    ("Date limite : 30 mai 2027 à 20 h 59, heure de Dakar", "sn", "Ça ferme à 20 h 59, heure GMT."),
    ("Deadline: 15 January 2027, 11:59 PM GMT", "bj", "Ça ferme à 23 h 59, heure GMT : le 16 janvier 2027 à 0 h 59 au Bénin."),
    ("Deadline: 15 January 2027 at 5pm SAST", "bj", "Ça ferme à 17 h, heure d'Afrique australe : 16 h au Bénin."),
    ("Apply before 23:59 GMT on 15 January 2027. Deadline: 15 January 2027", "", "Ça ferme à 23 h 59, heure GMT."),
])
def test_lheure_de_cloture_chez_la_personne(texte, pays, attendu):
    assert conditions.echeance(conditions.lire(texte, JOUR), [], JOUR, pays)[1] == attendu


@pytest.mark.parametrize("texte", ["Deadline: 15 January 2027. Webinar on 10 January 2027 at 10:00 GMT.", "Deadline: 15 January 2027 at 17:00", "Deadline: 15 January 2027 (23:59 GMT). Closing date: 15 January 2027, 17:00 GMT"])
def test_sans_heure_sure_on_nen_donne_pas(texte):
    assert "heure" not in conditions.lire(texte, JOUR)


# ── Une publication collée ────────────────────────────────────────────────────────────────────────
def test_les_faux_caracteres_gras_redeviennent_du_texte():
    assert ecriture_simple(_gras("30 mai 2027")) == "30 mai 2027" and ecriture_simple("L’été « à Lomé » 😀 5 000 F") == "L'été « à Lomé » 😀 5 000 F"
    assert ecriture_simple(_gras("e") + "\u0301t" + _gras("e") + "\u0301") == "été"


def test_laccroche_nest_pas_le_titre():
    lue = emp.lire_annonce_collee(ecriture_simple(PUBLICATION))
    assert (lue["titre"], lue["type"], lue["pays"]) == ("Relais Essai 2027", "fellowship", "rw")
    assert lue["resume"].startswith("Et si tu partais") and "Le programme Relais Essai 2027 offre 50 places" in lue["resume"]
    assert emp.lire_annonce_collee("Envie de bouger ?\nComptable à Parakou, CDD d'un an\nhttps://exemple.com/a")["titre"] == "Comptable à Parakou, CDD d'un an"
    assert emp.lire_annonce_collee("Chargé de projet : organiser des conférences\nhttps://exemple.com/b")["type"] == "emploi"
    assert nom_cite("Une bourse 2027\nDate limite demain") == ""


def test_ses_mots_ne_font_pas_partie_de_lannonce():
    colle = ecriture_simple(PUBLICATION) + "\n\nC'est vrai ? J'ai 24 ans et je suis au Bénin"
    assert doute.est_une_annonce(colle) and conditions.annonce_sans_nom(colle)[0][0] == "Relais Essai 2027"
    recit = "Bonjour\n" + "\n".join(f"Ligne {n}. Je cherche un stage et j'ai déposé mon dossier de candidature à l'université depuis longtemps." for n in range(7))
    assert not doute.est_une_annonce(recit) and sans_ses_mots("Je suis Paul Essai", lambda x: True) == "Je suis Paul Essai"


def _bot(monkeypatch, texte, uid):
    async def dit(session, m, **k):
        return True

    async def ia(*a, **k):
        raise AssertionError("une annonce collée se lit sans modèle")
    monkeypatch.setattr(main, "deliver_text", dit)
    monkeypatch.setattr(main, "call_groq", ia)
    monkeypatch.setattr(main, "TAVILY_API_KEY", "")
    session = _inscrit(uid)
    session["profil"] = {"preferences": {"nationalite": "Béninoise"}}
    return asyncio.run(main.process_text_message(session, texte))[0]


@pytest.mark.parametrize("canal", ["whatsapp", "telegram", "messenger"])
def test_le_texte_est_deja_la(monkeypatch, canal):
    """Jusqu'à la v5.16 : « LinkedIn interdit aux robots de lire ses pages. Copie le texte de l'annonce », à qui venait de coller toute l'annonce."""
    rep = _bot(monkeypatch, PUBLICATION, f"{canal}_990517")
    for dit in ("Relais Essai 2027", "entre 18 et 35 ans", "Billet : pris en charge", "Logement : pris en charge", "Visa : à ta charge", "21 h 59 au Bénin"):
        assert dit in rep
    assert "LinkedIn" not in rep


def test_cest_vrai_repond_sur_le_texte_colle(monkeypatch):
    rep = _bot(monkeypatch, PUBLICATION + "\n\nC'est vrai ? J'ai 24 ans", "whatsapp_990518")
    assert "Rien de ce que j'y ai lu ne t'écarte" in rep and "Colle-moi le texte" not in rep


def test_un_lien_linkedin_seul_reste_ferme(monkeypatch):
    assert "LinkedIn interdit aux robots" in _bot(monkeypatch, "https://www.linkedin.com/jobs/view/123456", "whatsapp_990519")


# ── L'administrateur ajoute une opportunité ───────────────────────────────────────────────────────
def test_le_lien_officiel_seul_suffit(monkeypatch):
    lus = []

    async def page(url, avec_html=False):
        lus.append(url)
        p = main._HTMLText()
        p.feed(PAGE)
        return {"ok": True, "url": url, "title": "Relais Essai Youth Fellowship 2027: 50 Places in Kigali | Essai", "text": p.text(), "corps": p.text(), "lignes": p.lignes()}
    monkeypatch.setattr(main, "fetch_url_text", page)
    monkeypatch.setattr(main, "_is_admin", lambda s: True)
    rep = _bot(monkeypatch, "/offre https://relais-essai.example/2027/", "telegram_990520")
    assert "Offre ajoutée" in rep and "*Relais Essai Youth Fellowship 2027: 50 Places in Kigali*" in rep and "clôture 2027-05-30" in rep and "fellowship" in rep
    assert "réseau social" not in rep and lus == ["https://relais-essai.example/2027/"]
    rep = _bot(monkeypatch, "/offre " + PUBLICATION, "telegram_990520")
    assert "Offre ajoutée" in rep and "lien officiel" in rep and len(lus) == 1          # le lien du réseau n'a pas été ouvert


# ── Ce que la page de l'offre et la chaîne en disent ──────────────────────────────────────────────
def _offre(url="https://opportunitiescircle.com/relais-essai/"):
    brute = {"id": "abcdef012345", "titre": "Relais Essai Youth Fellowship 2027", "url": url, "type": "fellowship", "resume": "", "pays": "rw", "deadline_iso": "2027-05-30",
             "conditions": fiches.faire("Relais Essai Youth Fellowship 2027", collecte._lignes_de_flux(PAGE) + "\n" + "Un paragraphe de plus. " * 20, JOUR)}
    return op._une(brute)


def test_la_page_et_la_chaine_disent_ce_qui_est_paye():
    dit = {x["nom"]: x["texte"] for x in _offre()["a_savoir"]}
    assert dit == {"Âge": "18 à 35 ans au 30 mai 2027", "Pris en charge selon l'annonce": "voyage, logement", "À ta charge": "visa"}
    assert [x["nom"] for x in op.fiche([_offre()], "abcdef012345", JOUR)["details"]] == ["Âge", "Pris en charge selon l'annonce", "À ta charge"]
    texte = chaine.message(_offre(), JOUR, [])
    assert "• Âge : 18 à 35 ans au 30 mai 2027" in texte and "💰 Pris en charge selon l'annonce : voyage, logement" in texte and "💰 À ta charge : visa" in texte


def test_un_site_dont_on_ne_reprend_rien_reste_un_lien():
    assert _offre("https://site-inconnu.example/relais/")["a_savoir"] == []


def test_lancienne_lecture_de_largent_ne_sert_plus(tmp_path):
    ancienne = '{"mini":18,"maxis":[35],"argent":{"visa":["paye",""]}}'
    assert fiches.lire(ancienne)["argent"] == {} and fiches.lire(ancienne)["maxis"] == [35] and fiches.lire('{"v":2}') == {}
    pool = db.OppStore(str(tmp_path / "a.sqlite"))
    pool.add_source({"titre": "Relais Essai Fellowship", "url": "https://exemple.com/f", "resume": "", "type": "fellowship", "scope": "intl", "date": "", "conditions": ancienne})
    (oid, *_), = pool.a_lire()
    pool.ranger_fiche(oid, "")                     # la page ne se lit plus : on garde l'ancienne, et on ne la redemande pas demain
    assert pool.a_lire() == [] and fiches.lire(pool.offres_ouvertes()[0]["conditions"])["maxis"] == [35]
