"""Les journaux ne montrent personne, et le fichier d'exemple dit ce que le code lit (v4.83)."""
import ast
import asyncio
import json
import logging
import os
import pathlib
import re
import sqlite3
import sys
import time

import pytest
from uvicorn.logging import AccessFormatter

RACINE = pathlib.Path(__file__).resolve().parent.parent
API = RACINE / "api"
sys.path.insert(0, str(API))
os.environ.setdefault("FORGE_NEX_API_KEY", "test-key")

import db
import journal
import main


# ── 1. Ce que le filtre rattrape ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("brut, interdit", [
    ("tg sendMessage chat=7700112233 403: blocked", "7700112233"),
    ("[notify] 22901000000: boum", "22901000000"),
    ("wa BJ.1349000000000001 131047", "1349000000000001"),
    ("[boite] déjà reçu : whatsapp:wamid.HBgLMjI5MDEwMDAwMDAVAgASGBQ=", "MjI5MDEwMDAwMDAV"),
    ("Client error for url 'https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/getMe'", "AAHdq"),
    ("GET https://x.org/v1/models/m:generateContent?key=AIzaSyFausseCle_123&alt=json", "FausseCle"),
    ("GET /webhook/whatsapp?hub.mode=subscribe&hub.verify_token=mon-mot&hub.challenge=1", "mon-mot"),
    ("Authorization: Bearer abc.def-123", "abc.def"),
    ("écrire à une.personne@exemple.org", "une.personne"),
    ("No such file: 'data/outils/x/CV Prénom Nom.pdf'", "Prénom"),
    ("[merge] CV_Prenom_Nom.docx: illisible", "Prenom"),
])
def test_ce_qui_designe_quelquun_ou_ouvre_une_porte_est_masque(brut, interdit):
    assert interdit in brut and interdit not in journal.propre(brut)


@pytest.mark.parametrize("ligne", [
    "[collect] users=94 sources_ingerees=1203 nouvelles=88", "[llm] via groq (openai/gpt-oss-120b) · 812 ms · tier=smart",
    "RSS https://exemple.org/flux-2026.xml: ReadTimeout", "[ocr] 123456 caractères extraits (lang=fra+eng)",
    "deadline 2027-01-15T10:00:00+00:00", "score 0.8123456789", "[lien] parse exemple.org: ValueError"])
def test_ce_qui_sert_a_reparer_reste_lisible(ligne):
    assert journal.propre(ligne) == ligne


def test_une_personne_se_suit_sans_etre_nommee():
    a, b = journal.propre("[a] 22901000000"), journal.propre("[b] user=22901000000 ok")
    assert journal.pseudo("22901000000") in a and journal.pseudo("22901000000") in b
    assert journal.pseudo("22901000001") != journal.pseudo("22901000000")


def test_le_pseudonyme_depend_de_la_cle(monkeypatch):
    """Sans clé, il suffirait d'essayer tous les numéros du Bénin pour retrouver le bon."""
    avant = journal.pseudo("22901000000")
    monkeypatch.setattr(journal, "_CLE", b"autre")
    assert journal.pseudo("22901000000") != avant


def _capter(nom):
    """Une sortie branchée APRÈS le filtre, comme en production."""
    lignes = []

    class _S(logging.Handler):
        def emit(self, r):
            lignes.append(json.loads(journal.EnJson().format(r)) if nom == "forge-nex" else
                          AccessFormatter('%(request_line)s %(status_code)s', use_colors=False).format(r))
    s = _S(); logging.getLogger(nom).addHandler(s)
    return lignes, s


def test_la_trace_dune_erreur_est_gardee_et_propre():
    lignes, s = _capter("forge-nex")
    try:
        try:
            raise ValueError("compte 22901000000")
        except ValueError as e:
            main.logger.error(f"[essai] {e}", exc_info=True)
    finally:
        main.logger.removeHandler(s)
    assert "test_journaux_et_config.py" in lignes[0]["trace"] and "22901000000" not in json.dumps(lignes)


def test_le_journal_des_acces_ne_montre_ni_numero_ni_mot_de_passe():
    """uvicorn écrit chaque adresse demandée, donc /api/session/<numéro>."""
    j = logging.getLogger("uvicorn.access"); niveau = j.level; j.setLevel(logging.INFO)
    lignes, s = _capter("uvicorn.access")
    try:
        j.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5", "GET", "/api/session/22901000000?key=abc", "1.1", 200)
    finally:
        j.removeHandler(s); j.setLevel(niveau)
    assert "22901000000" not in lignes[0] and "abc" not in lignes[0] and lignes[0].endswith("200 OK")


def test_un_message_mal_forme_ne_casse_pas_la_conversation():
    lignes, s = _capter("forge-nex")
    try:
        main.logger.info("reste %d", "22901000000")
    finally:
        main.logger.removeHandler(s)
    assert lignes[0]["msg"] == "reste %d"


@pytest.mark.parametrize("motif", ["a", "a.", "'", "1", "a@", "x.p", "wamid.", "key="])
def test_une_ligne_enorme_ne_bloque_pas_le_serveur(motif):
    debut = time.perf_counter()
    journal.propre(motif * (100_000 // len(motif)))
    assert time.perf_counter() - debut < 2


# ── 2. Ce que le code n'écrit plus ───────────────────────────────────────────────────────────

_CONTENU = re.compile(r"request\.text|transcript|filename|\bfn\b|_nom2|(?<!type_)cible\b|username|historique|\['urgence'\]|"
                      r"contr\[|\bpp\.get|content'|profil'|raw_text|cv_text|\bmsg\b|\btexte?\b")
_PERMIS = re.compile(r"len\([\w.]+\)|(r|up)\.text\[:\d+\]")       # une longueur ; le motif d'un refus chez un prestataire

# Dans `main.py`, `nom` est celui d'une personne. Trois lignes l'écrivaient à chaque CV reçu (26/12/2026) ; les
# autres modules appellent ainsi une tâche, un modèle ou une source.
_DE_LA_PERSONNE = {"nom", "nom_aff", "qui", "dit", "legende", "caption"}


def test_aucune_ligne_du_journal_ne_cite_ce_que_la_personne_ecrit():
    """Lit tous les appels au journal. `len(texte)` est permis, `texte` ne l'est pas."""
    vus, fautes = 0, []
    for f in API.glob("*.py"):
        for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not (isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
                    and isinstance(x.func.value, ast.Name) and x.func.value.id == "logger"):
                continue
            vus += 1
            valeurs = [ast.unparse(v.value) for a in x.args for v in ast.walk(a) if isinstance(v, ast.FormattedValue)]
            valeurs += [ast.unparse(a) for a in x.args[1:]]
            fautes += [f"{f.name}:{x.lineno} {v}" for v in valeurs
                       if (_CONTENU.search(v) or (f.name == "main.py" and v.split("!")[0] in _DE_LA_PERSONNE)) and not _PERMIS.fullmatch(v)
                       and (f.name, v) != ("pannes.py", "texte")]                    # une alerte technique
    assert vus > 250 and fautes == []


def test_une_conversation_ne_laisse_aucun_mot_dans_les_journaux(monkeypatch):
    async def _ia(*a, **k):
        raise RuntimeError("pas d'IA ici")
    monkeypatch.setattr(main, "call_groq", _ia)
    lignes, s = _capter("forge-nex")
    uid = "22901999888"

    async def _tout():
        sess = main.session_manager.create_default(uid, uid, "Marie")
        for t in ("bonjour, je m'appelle Marie Dupont", "je suis stressée, c'est urgent, mon loyer de zinnia",
                  "je cherche un emploi de zythologue à Cotonou", "/cv", "je suis enceinte et je ne peux pas voyager",
                  "réponds-moi plus court", "/veille zythologue"):
            try:
                _, sess = await main.process_text_message(sess, t)
            except RuntimeError:
                continue
        await main.chat(main.ChatRequest(user_id=uid, chat_id=uid, text="mon secret de zinnia"), _auth=True)
    try:
        asyncio.run(_tout())
    finally:
        main.logger.removeHandler(s)
    assert lignes, "sans aucune ligne, ce test ne prouve rien"
    dit = json.dumps(lignes, ensure_ascii=False).lower()
    assert [m for m in ("marie", "dupont", "zinnia", "zythologue", "enceinte", uid) if m in dit] == []


# ── 3. Le fichier d'exemple ──────────────────────────────────────────────────────────────────

def _lues():
    """{variable: valeur par défaut, ou None si elle se calcule}"""
    out = {}
    for f in API.glob("*.py"):
        for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(x, ast.Call) and ast.unparse(x.func) in ("os.getenv", "os.environ.get", "_env_bool", "_modele", "_tchavi", "_nombre") \
                    and isinstance(x.args[0], ast.Constant):
                d = x.args[1] if len(x.args) > 1 else None
                out.setdefault(x.args[0].value, d.value if isinstance(d, ast.Constant) else None)
    return out


def _exemple():
    texte = (API / ".env.example").read_text(encoding="utf-8")
    return {m[2]: (bool(m[1]), m[3].strip()) for m in re.finditer(r"^(# )?([A-Z][A-Z0-9_]{3,})=(.*)$", texte, re.M)}


def test_chaque_variable_lue_est_dans_lexemple_et_reciproquement():
    lues, ex = set(_lues()), set(_exemple())
    ex = {v for v in ex if not v.startswith("LOCAL_SOURCES_EXTRA_")}      # une par pays, nom calculé
    assert lues - ex == set(), "à ajouter dans api/.env.example"
    assert ex - lues == set(), "plus lues par le code"


def test_un_defaut_montre_est_celui_du_code():
    """Le 25/12/2026, l'exemple recommandait un modèle Cerebras que le code disait inexistant."""
    lues, faux = _lues(), {}
    for nom, (commente, valeur) in _exemple().items():
        d = lues.get(nom)
        d = {True: "1", False: "0"}.get(d, d) if isinstance(d, bool) else d
        if commente and d is not None and str(d) != valeur:
            faux[nom] = (valeur, d)
    assert faux == {}


def test_lexemple_ne_contient_aucun_secret():
    for nom, (_, valeur) in _exemple().items():
        if re.search(r"KEY|TOKEN|SECRET|APPNAME|APP_ID", nom):
            assert valeur == "", nom


# ── 4. Base, en-têtes, conteneur ─────────────────────────────────────────────────────────────

def test_les_offres_dune_personne_se_lisent_par_un_index(tmp_path):
    chemin = str(tmp_path / "o.db")
    magasin = db.OppStore(chemin)
    vues = []
    vrai = sqlite3.connect

    def _espion(*a, **k):
        con = vrai(*a, **k); con.set_trace_callback(vues.append)
        return con
    db.sqlite3.connect = _espion
    try:
        magasin.pending("u1", 60)
    finally:
        db.sqlite3.connect = vrai
    requete = next(q for q in vues if "FROM offres" in q)
    con = sqlite3.connect(chemin)
    plan = " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + requete)); con.close()
    assert "USING INDEX offres_en_attente" in plan, plan


def test_lapi_impose_https():
    assert "max-age=" in main._SEC_HEADERS["Strict-Transport-Security"]


def test_les_journaux_du_conteneur_ont_une_taille_limite():
    assert "max-size" in (API / "docker-compose.yml").read_text(encoding="utf-8")
