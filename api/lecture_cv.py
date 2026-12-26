"""Lire un CV : reconnaître le document, retrouver le nom, ranger les formations, résumer ce qui a été lu.

Aucun appel à un modèle d'IA, aucune session, aucun canal. Qui a le droit d'envoyer un CV, à qui il est et ce
qu'on en garde se décident dans `main.py`.
"""
import re

from texte import _TRAIL_STOP, _looks_truncated, _md_clean


_NIVEAU_RANK = [
    (("doctorat", "phd", "ph.d", "doctorate"), 5),
    (("master", "ingénieur", "ingenieur", "msc", "mba", "m2", "m1", "dea", "dess", "magist"), 4),
    (("licence", "bachelor", "bsc", "l3", "maîtrise", "maitrise"), 3),
    (("bts", "dut", "deug", "dts", "l2", "l1"), 2),
    (("baccalauréat", "baccalaureat", "bac", "high school"), 1),
]


def _diplome_rank(f: dict):
    txt = f"{f.get('diplome','')} {f.get('domaine','')}".lower()
    lvl = 0
    for kws, r in _NIVEAU_RANK:
        if any(k in txt for k in kws):
            lvl = max(lvl, r)
    m = re.search(r"(19|20)\d{2}", str(f.get("annee", "")))
    return (lvl, int(m.group(0)) if m else 0)


def _sort_formations(formation):
    """Trie les formations du diplôme le PLUS ÉLEVÉ/récent au plus ancien (retour testeur :
    le bot retenait la licence au lieu du master)."""
    return sorted([f for f in (formation or []) if isinstance(f, dict)], key=_diplome_rank, reverse=True)


# Mots parasites d'un nom de fichier de CV (à ignorer pour deviner le nom du candidat).
# Mots de « bruit » dans un nom de fichier de CV : commandes/formats + noms de MODÈLES/STYLES
# (Canva, Word…) qu'il ne faut JAMAIS prendre pour le nom de la personne.
_CV_TEMPLATE_WORDS = {"moderne", "modern", "simple", "classique", "classic", "elegant", "élégant",
                      "elegante", "élégante", "minimaliste", "minimalist", "template", "modele",
                      "modèle", "professionnel", "professionnelle", "pro", "design", "clean",
                      "basic", "standard", "original", "creatif", "créatif", "creative",
                      "bleu", "blue", "rouge", "red", "vert", "green", "noir", "black", "gris",
                      "gray", "grey", "blanc", "white", "jaune", "orange", "violet", "rose",
                      "francais", "français", "anglais", "english", "canva", "francaise", "française"}

_CV_FILENAME_NOISE = {"cv", "resume", "résumé", "resumé", "curriculum", "vitae", "final", "finale",
                      "copie", "copy", "doc", "document", "def", "version", "new", "nouveau",
                      "mon", "my", "the", "pdf", "docx", "word", "scan", "scanned", "photo",
                      "img", "image", "portfolio", "profil", "profile", "candidature", "maj"} | _CV_TEMPLATE_WORDS


def _looks_like_template_name(nom: str) -> bool:
    """True si le « nom » extrait ressemble à un nom de MODÈLE/STYLE de CV (ex. « Français Simple
    Moderne ») plutôt qu'à un vrai nom de personne. On regarde si tous les mots signifiants sont
    des mots de template/bruit."""
    mots = [m for m in re.sub(r"[^A-Za-zÀ-ÿ ]", " ", str(nom or "")).lower().split() if len(m) > 1]
    if not mots:
        return False
    noise = _CV_FILENAME_NOISE
    signifiants = [m for m in mots if m not in noise]
    # Si aucun mot « réel » ne subsiste (que du template/bruit) -> c'est un nom de modèle.
    return len(signifiants) == 0


def _name_from_filename(filename: str) -> str:
    """Devine un nom à partir du nom de fichier du CV · repli quand l'OCR/LLM ne trouve pas le nom
    (ex. « CV_Judicael.pdf » -> « Judicael », « cv-jean-dupont.pdf » -> « Jean Dupont »)."""
    base = (filename or "").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    base = re.sub(r"[_\-.+]+", " ", base)
    base = re.sub(r"\d+", " ", base)
    mots = [m for m in base.split()
            if len(m) > 1 and m.lower() not in _CV_FILENAME_NOISE and re.search(r"[A-Za-zÀ-ÿ]", m)]
    if not mots:
        return ""
    return " ".join(m.capitalize() for m in mots[:3]).strip()


def _name_tokens(s: str) -> set:
    """Mots d'un nom, sans accents ni casse (« KARANTAO Awa » -> {karantao, awa})."""
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z]{2,}", s))


def _reconcile_cv_name(nom: str, filename: str, cv_text: str):
    """Recoupe le nom extrait par l'IA avec le nom du FICHIER et le TEXTE du CV.
    Retour terrain : nom de fichier « CV Prénom NOM.pdf » -> l'IA a sorti un autre nom (une
    adresse lue dans le CV), deux fois de suite. Si le nom du fichier est CONFIRMÉ par le contenu du CV et ne
    partage aucun mot avec le nom extrait, c'est lui le bon. Retourne (nom, corrigé: bool)."""
    devine = _name_from_filename(filename)
    if not devine or _looks_like_template_name(devine):
        return nom, False
    dt, nt = _name_tokens(devine), _name_tokens(nom)
    if not dt or (dt & nt):
        return nom, False                 # cohérents (au moins un mot commun) -> on garde l'IA
    if dt <= _name_tokens(cv_text):       # le nom du fichier figure bien dans le CV
        return devine, True
    return nom, False


def _clean_formations_vs_name(forms: list, nom: str) -> list:
    """Retire le NOM de la personne pris à tort pour un établissement / diplôme
    (retour terrain : « Logistique · NOM PRÉNOM » = le titre du CV lu comme une formation)."""
    nt = _name_tokens(nom)
    if not nt:
        return forms or []
    out = []
    for f in forms or []:
        f = dict(f)
        if _name_tokens(f.get("etablissement")) and _name_tokens(f.get("etablissement")) <= nt:
            f["etablissement"] = ""
        tete = f.get("diplome") or f.get("domaine") or ""
        if _name_tokens(tete) and _name_tokens(tete) <= nt:
            continue                      # « diplôme » = le nom -> entrée bidon
        out.append(f)
    return out


def _profil_looks_truncated(profil: dict) -> bool:
    """Détecte une analyse de CV coupée par la limite de tokens (résumé ou dernier item de bilan
    qui finit en l'air). Sert à relancer l'analyse avec plus de marge (ceinture + bretelles)."""
    if not isinstance(profil, dict):
        return False
    def _frag_cut(s: str) -> bool:
        s = (s or "").strip()
        if not s:
            return False
        if _looks_truncated(s):
            return True
        # mot de liaison pendant en fin (« …en Europe ou ») = coupure, non vue par _looks_truncated
        mots = s.rstrip(" .!?)»").split()
        return bool(mots) and s[-1] not in ".!?)»" and mots[-1].lower().strip(",;:") in _TRAIL_STOP
    if _frag_cut(str(profil.get("resume_profil", "") or "")):
        return True
    bilan = profil.get("bilan", {}) or {}
    for k in ("forces", "axes", "pistes"):
        items = bilan.get(k) or []
        if items and _frag_cut(str(items[-1])):
            return True
    return False


def _render_formation_recap(forms: list) -> str:
    """Rend la liste des formations pour le récap d'analyse CV. Assemble UNIQUEMENT les morceaux
    présents, joints par « · » (jamais de séparateur orphelin « • · ESDAM » quand le diplôme manque)."""
    forms = forms or []
    if not forms:
        return "   • _Aucune formation détectée dans ton CV · dis-le-moi si c'est une erreur._"
    lignes_f = []
    for f in forms[:3]:
        dip = (f.get("diplome", "") or "").strip()
        dom = (f.get("domaine", "") or "").strip()
        etab = (f.get("etablissement", "") or "").strip()
        an = (f.get("annee", "") or "").strip()
        tete = dip or dom   # repli sur le domaine si pas de diplôme
        bouts = [b for b in (tete, etab) if b]
        ligne = " · ".join(bouts) + (f" ({an})" if an else "")
        if ligne.strip():
            lignes_f.append("   • " + _md_clean(ligne))
    txt = "\n".join(lignes_f) if lignes_f else "   • _non précisé_"
    if len(forms) > 3:
        txt += f"\n   • _(+{len(forms) - 3} autre·s)_"
    return txt


def _cv_brief(profil: dict) -> str:
    """Résumé COURT du CV analysé, injecté dans l'onboarding pour ne pas redemander ce qui y figure."""
    if not isinstance(profil, dict):
        return ""
    bits = []
    comp = profil.get("competences", {}) or {}
    skills = []
    for k in ("techniques", "outils"):
        skills += [c for c in (comp.get(k) or []) if isinstance(c, str) and c.strip()]
    # Savoir-être (v4.06) : déjà extrait du CV, il servait à la conversation mais PAS au
    # raisonnement d'orientation — or « rigoureux », « à l'aise à l'oral » ou « sens du contact »
    # orientent autant qu'un langage de programmation.
    soft = [c for c in (comp.get("soft_skills") or []) if isinstance(c, str) and c.strip()][:4]
    form = profil.get("formation") or []
    dom = (form[0].get("domaine") or form[0].get("diplome") if form and isinstance(form[0], dict) else "") or ""
    if dom:
        bits.append(f"domaine/formation : {dom}")
    if skills:
        bits.append("compétences : " + ", ".join(dict.fromkeys(skills))[:120])
    exp = profil.get("experience") or []
    if exp:
        postes = [e.get("poste", "") for e in exp if isinstance(e, dict) and e.get("poste")][:3]
        if postes:
            bits.append("expérience : " + ", ".join(postes))
    if soft:
        bits.append("savoir-être : " + ", ".join(dict.fromkeys(soft))[:90])
    niv = profil.get("niveau_global")
    if niv:
        bits.append(f"niveau : {niv}")
    langs = [str(l) for l in ((profil.get("identite") or {}).get("langues") or []) if str(l).strip()]
    if langs:
        bits.append("langues : " + ", ".join(langs)[:60])
    return " · ".join(bits)


_OPP_CUES = ("offre", "poste", "recrut", "candidat", "candidature", "bourse", "scholarship", "stage",
             "cdi", "cdd", "alternance", "deadline", "date limite", "postuler", "profil recherché",
             "profil recherche", "nous recrutons", "appel à candidature", "appel a candidature",
             "fellowship", "admission", "concours", "mission", "contrat", "rémunération", "remuneration",
             "h/f", "temps plein", "temps partiel")

_OPP_STRONG = ("recrut", "nous recrutons", "nous embauchons", "embauche", "offre d'emploi",
               "offres d'emploi", "appel à candidature", "appel a candidature", "poste à pourvoir",
               "poste a pourvoir", "avis de recrutement")

_DIPLOMA_CUES = ("diplôme", "diplome", "licence", "master", "baccalauréat", "baccalaureat", "bts", "dut",
                 "doctorat", "relevé de notes", "releve de notes", "bulletin", "attestation", "certificat",
                 "mention", "semestre", "crédits ects", "credits ects", "ects", "moyenne générale",
                 "moyenne generale", "délivré à", "delivre a", "université", "universite", "faculté",
                 "faculte", "institut", "année universitaire", "annee universitaire", "parchemin")


def _looks_like_diploma(text: str) -> bool:
    """Le texte lu (OCR/vision) ressemble-t-il à un DOCUMENT ACADÉMIQUE (diplôme, relevé, attestation) ?"""
    low = (text or "").lower()
    if len(low) < 25:
        return False
    return sum(1 for c in _DIPLOMA_CUES if c in low) >= 2


def _looks_like_opportunity(text: str) -> bool:
    """Heuristique : un texte (OCR d'une photo, scan, copier-coller) ressemble-t-il à une
    annonce d'opportunité (emploi/bourse/stage) ?"""
    low = (text or "").lower()
    if len(low) < 25:
        return False
    # Signal FORT : « X recrute », « nous recrutons », « avis de recrutement » = annonce sans ambiguïté
    # (même courte, comme une affiche « UMO RECRUTE … LOGISTICIEN »). 1 suffit.
    if any(s in low for s in _OPP_STRONG):
        return True
    return sum(1 for c in _OPP_CUES if c in low) >= 2
