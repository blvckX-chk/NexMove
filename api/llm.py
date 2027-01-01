"""IA — routeur multi-fournisseurs (Cerebras → Groq → Gemini) + embeddings + vision.
Extrait de main.py (PR-B du refactor). Comportement STRICTEMENT identique :
- même liste de fournisseurs / modèles configurables via env
- même bascule sur quota/erreur, même parsing JSON tolérant
- mêmes embeddings (essai multi-modèles, cache 7j via db.cache)
- même analyse vision Gemini pour les CV en image
"""
from __future__ import annotations
import os, json, hashlib, base64, asyncio, math, logging, contextvars, time
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException

import depense
import fond
import forme
import garde
from http_client import http
from db import cache
from dates import _date_ecrite
from lecture_cv import FORME_PROFIL

logger = logging.getLogger("forge-nex")

# ── Modèles retirés par leur fournisseur ──
# Le `.env` du serveur n'est jamais remplacé au déploiement : changer un défaut ici ne suffit pas, l'ancien nom y
# reste écrit. On le remplace donc à la lecture, et `/ia` dit lequel corriger.
# Lu le 25/12/2026 sur les pages « deprecations » de Google, Groq et Cerebras. Google répondait encore, avec un
# autre modèle que celui demandé ; Cerebras ne répondait plus.
_RETIRES = {
    "gemini-2.5-flash": "gemini-3.5-flash-lite", "gemini-2.5-pro": "gemini-3.8-flash",
    "llama3.1-8b": "gpt-oss-120b", "gemma-4-31b": "gpt-oss-120b",
    "llama-3.1-8b-instant": "openai/gpt-oss-20b", "llama-3.3-70b-versatile": "openai/gpt-oss-120b",
}
REMPLACES: dict = {}        # variable -> (nom écrit, nom utilisé)


def _modele(variable: str, defaut: str) -> str:
    nom = os.getenv(variable, "").strip() or defaut
    if nom not in _RETIRES:
        return nom
    REMPLACES[variable] = (nom, _RETIRES[nom])
    logger.warning(f"[llm] {variable}={nom} : modèle retiré, {_RETIRES[nom]} à la place")
    return _RETIRES[nom]


# ── Clés & modèles (configurables par env — voir .env.example) ──
GROQ_API_KEY       = os.getenv("GROQ_API_KEY", "")
GROQ_URL           = "https://api.groq.com/openai/v1/chat/completions"
CEREBRAS_API_KEY   = os.getenv("CEREBRAS_API_KEY", "")
GEMINI_API_KEY     = os.getenv("GEMINI_API_KEY", "")
# OpenRouter : 4e fournisseur, DERNIER RECOURS (pay-as-you-go). Dormant tant que la clé n'est pas fournie.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
# Tchavi (passerelle LLM OpenAI-compatible, à crédits). Fournisseur PREMIUM optionnel : dormant tant que
# la clé n'est pas fournie. Vérifie l'URL exacte dans ton tableau de bord Tchavi (section Clés API / doc).
TCHAVI_API_KEY  = os.getenv("TCHAVI_API_KEY", "")
TCHAVI_BASE_URL = os.getenv("TCHAVI_BASE_URL", "https://tchavi.com/api/v1").rstrip("/")
# Ce que chacun peut faire faire à ces modèles, et jusqu'à quelle dépense : api/depense.py.
def _tchavi(variable: str, defaut: str) -> str:
    """OpenAI retire GPT-4o et GPT-4o mini le 14/01/2027, et Tchavi refusera alors chaque appel (page des deux modèles, 29/12/2026)."""
    nom = os.getenv(variable, "").strip() or defaut
    if nom.rpartition("/")[2] not in ("gpt-4o", "gpt-4o-mini"):
        return nom
    REMPLACES[variable] = (nom, defaut)
    return defaut


TCHAVI_MODEL          = _tchavi("TCHAVI_MODEL", "anthropic/claude-haiku-5-5")             # le courant : conseil, choix, CV des comptes gratuits
TCHAVI_MODEL_FAST     = _tchavi("TCHAVI_MODEL_FAST", TCHAVI_MODEL)                        # classer un message, en secours seulement
TCHAVI_GENERATE_MODEL = _tchavi("TCHAVI_GENERATE_MODEL", "anthropic/claude-sonnet-5-6")   # le fort : CV et lettres des abonnés
TCHAVI_VISION_MODEL   = _tchavi("TCHAVI_VISION_MODEL", TCHAVI_MODEL)                      # doit savoir lire une image

_PREMIUM_PROVIDER_NAMES = {"tchavi", "openrouter", "tchavi-gen", "openrouter-gen"}
_COMPTE = contextvars.ContextVar("compte", default="interne")


def set_compte(tier: str) -> None:
    """À appeler dès qu'on sait qui écrit. Sans lui, un appel compte comme une tâche de fond : le payant n'y est qu'un secours."""
    _COMPTE.set(str(tier or "free"))


def _droit(usage: str) -> tuple:
    return depense.droit(usage, _COMPTE.get())


GROQ_MODEL          = _modele("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MODEL_FAST     = _modele("GROQ_MODEL_FAST", "openai/gpt-oss-20b")
CEREBRAS_MODEL      = _modele("CEREBRAS_MODEL", "gpt-oss-120b")
# Cerebras n'a plus de petit modèle : le grand y répond plus vite que les petits ailleurs.
CEREBRAS_MODEL_FAST = _modele("CEREBRAS_MODEL_FAST", "gpt-oss-120b")
GEMINI_MODEL        = _modele("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_MODEL_FAST   = _modele("GEMINI_MODEL_FAST", "gemini-2.5-flash-lite")
# Modèle VISION dédié à la lecture de texte sur affiches/annonces stylisées (plus costaud par défaut :
# lit mieux le texte par-dessus un visuel). Surchargable via l'env si besoin de coût/latence.
GEMINI_VISION_MODEL = _modele("GEMINI_VISION_MODEL", "gemini-3.8-flash")
OPENROUTER_MODEL      = os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b")
OPENROUTER_MODEL_FAST = os.getenv("OPENROUTER_MODEL_FAST", "openai/gpt-oss-20b")
# Modèle PREMIUM optionnel pour la rédaction CV/lettre (tier="quality"). Ex : "anthropic/claude-3.5-sonnet".
OPENROUTER_GENERATE_MODEL = os.getenv("OPENROUTER_GENERATE_MODEL", OPENROUTER_MODEL)
# Fournisseur PRÉFÉRÉ pour le tier "smart" (conversation, sélection, conseils) : meilleur suivi du
# contexte et des consignes anti-invention. Par défaut Gemini (fort, long contexte, déjà configuré).
SMART_LEAD_PROVIDER = os.getenv("SMART_LEAD_PROVIDER", "gemini").strip().lower()

# Dernier fournisseur/modèle ayant répondu avec succès (pour tracer qui a RÉDIGÉ chaque livrable :
# A/B Tchavi premium vs modèles gratuits). Mis à jour par call_groq à chaque appel abouti.
# ── Observabilité de la cascade IA (v4.06, audit A-10) ──────────────────────────────────────
# 195 `except` avalaient les échecs en silence : on ne savait ni quel fournisseur répondait,
# ni en combien de temps, ni pourquoi ça basculait. En mémoire (remis à zéro au redémarrage) :
# ça suffit pour diagnostiquer, et ça n'ajoute aucune dépendance.
_LLM_STATS: dict = {}

def _stat(nom: str) -> dict:
    return _LLM_STATS.setdefault(nom, {"appels": 0, "ok": 0, "bascules": 0, "erreurs": 0,
                                       "json_invalide": 0, "ms_total": 0, "ms_max": 0,
                                       "dernier_echec": "", "derniere_ok": ""})


# ── Fournisseur BLOQUÉ pour une raison qui ne passe pas toute seule (v4.61) ──────────────────
# 21/12/2026 — question du Propriétaire : « est-ce que j'ai une alerte quand les crédits Tchavi
# arrivent à une limite critique ? » Réponse : non, et c'était un trou. Un 402 (crédits épuisés)
# ou un 401 (clé révoquée) n'est PAS dans _LLM_FALLBACK_STATUS : il levait un RuntimeError,
# le `except Exception` de call_groq l'attrapait, et la cascade passait au fournisseur suivant
# EN SILENCE. Résultat : le premium s'éteint, les comptes payants reçoivent des modèles gratuits,
# et la seule trace est une ligne de log que personne ne lit en temps réel.
#
# Une panne transitoire (429, 503) se répare toute seule : on ne la signale pas. Une panne de
# facturation ou d'authentification ne se répare QUE si quelqu'un paie ou remplace la clé.
# C'est la différence qu'on code ici.
_STATUT_NON_TRANSITOIRE = {401: "cle_refusee", 402: "credits_epuises", 403: "acces_refuse", 404: "modele_retire"}
_FOURNISSEURS_BLOQUES: dict = {}
# 23/12/2026 — Cerebras, premier de la cascade, a répondu 402. Il était rappelé à CHAQUE message :
# un aller-retour perdu avant toute réponse, tant que personne ne paie. Un fournisseur bloqué
# passe donc en DERNIER pendant ce délai, puis on le réessaie à sa place. En dernier et non
# écarté : si tous les autres tombent, il reste une chance.
_PAUSE_BLOQUE_S = 600
_REFUS_A: dict = {}        # nom -> instant du dernier refus, pour la mise en pause
_ALERTE_CB = None


def _en_pause(nom: str) -> bool:
    return nom in _FOURNISSEURS_BLOQUES and time.monotonic() - _REFUS_A.get(nom, 0) < _PAUSE_BLOQUE_S


def set_alerte_fournisseur(cb) -> None:
    """Branche la notification admin. `main.py` l'appelle au démarrage ; `llm.py` ne connaît
    ni Telegram ni l'admin, et ne doit pas les connaître (il importerait main.py en boucle)."""
    global _ALERTE_CB
    _ALERTE_CB = cb


def fournisseurs_bloques() -> dict:
    """Copie de l'état, pour /sante, /qualite et le panel admin."""
    return {k: dict(v) for k, v in _FOURNISSEURS_BLOQUES.items()}


def _signaler(nom: str, code: int, detail: str) -> None:
    """Enregistre le blocage et prévient l'admin, UNE SEULE FOIS par épisode.

    Le cap n'est pas un détail : un fournisseur à crédits épuisés refuse CHAQUE appel. Alerter
    à chaque fois noierait l'admin et l'alerte deviendrait du bruit qu'on apprend à ignorer —
    exactement ce que fait `/api/selfcheck`, qui n'alerte que sur CHANGEMENT d'état.
    """
    motif = _STATUT_NON_TRANSITOIRE.get(code, "refus")
    deja = _FOURNISSEURS_BLOQUES.get(nom)
    _FOURNISSEURS_BLOQUES[nom] = {"code": code, "motif": motif, "detail": detail[:200],
                                  "depuis": (deja or {}).get("depuis")
                                  or datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _REFUS_A[nom] = time.monotonic()
    if deja and deja.get("code") == code:
        return
    if _ALERTE_CB:
        try:
            fond.lancer(_ALERTE_CB(nom, code, motif, detail[:200]), "alerte-ia")
        except RuntimeError:
            logger.error(f"[llm] {nom} bloqué ({motif}) — pas de boucle pour alerter")


def _refuser(nom: str, model: str, r) -> None:
    """Lève l'exception qui convient à une réponse d'erreur. Ne fait rien si tout va bien."""
    code = r.status_code
    if code == 200:
        return
    if code == 400 and "decommission" in r.text:        # Groq le dit avec un 400
        code = 404
    if code in _LLM_FALLBACK_STATUS:
        raise _LLMFallback(f"{nom} {code}")
    if code == 404:         # le modèle a disparu, pas le fournisseur : ses autres modèles servent encore
        raise _LLMBloque(f"{nom} · {model}", code, r.text)
    if code in _STATUT_NON_TRANSITOIRE:
        raise _LLMBloque(nom, code, r.text)
    raise RuntimeError(f"{nom} {code}: {r.text[:150]}")


def _debloquer(nom: str) -> None:
    """Appelé dès qu'un fournisseur répond de nouveau. Le rétablissement se dit aussi :
    sinon l'admin recharge des crédits et ne sait pas si ça a repris."""
    ancien = _FOURNISSEURS_BLOQUES.pop(nom, None)
    if ancien and _ALERTE_CB:
        try:
            fond.lancer(_ALERTE_CB(nom, 0, "retabli", ""), "alerte-ia")
        except RuntimeError:
            pass

def llm_stats() -> dict:
    """Vue lisible : qui répond, à quelle vitesse, et ce qui casse."""
    out = []
    for nom, c in _LLM_STATS.items():
        out.append({"fournisseur": nom, "appels": c["appels"], "ok": c["ok"],
                    "bascules": c["bascules"], "erreurs": c["erreurs"],
                    "json_invalide": c["json_invalide"],
                    "latence_moy_ms": round(c["ms_total"] / c["ok"]) if c["ok"] else 0,
                    "latence_max_ms": c["ms_max"],
                    "taux_ok": round(100 * c["ok"] / c["appels"]) if c["appels"] else 0,
                    "dernier_echec": c["dernier_echec"], "derniere_ok": c["derniere_ok"]})
    out.sort(key=lambda x: -x["appels"])
    return {"fournisseurs": out,
            "total_appels": sum(x["appels"] for x in out),
            "total_ok": sum(x["ok"] for x in out),
            "dernier_utilise": LAST_PROVIDER or "—"}

def reset_llm_stats() -> None:
    _LLM_STATS.clear()

LAST_PROVIDER = ""
LAST_MODEL = ""

# Pillow (utilisé par la vision) — import tolérant
try:
    from PIL import Image as _PILImage
except Exception:
    _PILImage = None


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# ── Fournisseurs LLM : Cerebras → Groq → Gemini (bascule auto) ──
_LLM_PROVIDERS = [
    {"name": "cerebras", "url": "https://api.cerebras.ai/v1/chat/completions",
     "key": CEREBRAS_API_KEY, "model": CEREBRAS_MODEL, "model_fast": CEREBRAS_MODEL_FAST,
     "api": "openai", "max_ctx": 8192},
    {"name": "groq", "url": GROQ_URL, "key": GROQ_API_KEY,
     "model": GROQ_MODEL, "model_fast": GROQ_MODEL_FAST,
     "api": "openai", "max_ctx": 32000},
    {"name": "gemini", "url": GEMINI_URL,
     "key": GEMINI_API_KEY, "model": GEMINI_MODEL, "model_fast": GEMINI_MODEL_FAST,
     "api": "gemini", "max_ctx": 1000000},
    # DERNIER RECOURS (payant) : ne s'active que si OPENROUTER_API_KEY est défini -> le bot ne tombe jamais.
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1/chat/completions",
     "key": OPENROUTER_API_KEY, "model": OPENROUTER_MODEL, "model_fast": OPENROUTER_MODEL_FAST,
     "api": "openai", "max_ctx": 120000},
    # Tchavi (premium, à crédits) : dormant sans clé. Dans le repli il passe EN DERNIER (coût maîtrisé) ;
    # sa vraie place dépend du travail et du compte (`depense.droit`).
    {"name": "tchavi", "url": f"{TCHAVI_BASE_URL}/chat/completions",
     "key": TCHAVI_API_KEY, "model": TCHAVI_MODEL, "model_fast": TCHAVI_MODEL_FAST,
     "api": "openai", "max_ctx": 100000},          # au-delà, Tchavi facture Haiku cinq fois plus cher
]
_LLM_FALLBACK_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


class _LLMFallback(Exception):
    pass


class _LLMBloque(Exception):
    """Refus qui ne se répare pas tout seul : crédits épuisés, clé révoquée, accès retiré.
    Porte le code pour que call_groq sache quoi signaler — un RuntimeError générique ne le
    permettait pas, et c'est pour ça que le trou existait."""
    def __init__(self, nom: str, code: int, detail: str):
        super().__init__(f"{nom} {code}: {detail[:150]}")
        self.nom, self.code, self.detail = nom, code, detail


def _llm_parse_json(raw):
    """Parse JSON avec repli sur les fences ```json ... ```."""
    try:
        return json.loads(raw)
    except Exception:
        c = (raw or "").strip()
        if c.startswith("```"):
            c = c.lstrip("`")
            if c[:4].lower() == "json":
                c = c[4:]
            c = c.strip("`").strip()
        return json.loads(c)


# Ces modèles réfléchissent avant de répondre, et leur réflexion se compte dans la longueur demandée. Une
# classification à 60 jetons revenait vide : tout était parti en réflexion. D'où cette marge, et une réflexion
# courte quand la réponse attendue l'est aussi. La marge ne coûte rien si elle ne sert pas.
_REFLEXION = 1000
_COURTE = 400


def _pour_claude(model: str, payload: dict) -> bool:
    """Un Claude récent, chez Tchavi, refuse `temperature` et le mode JSON simple (page du modèle, 29/12/2026), et réfléchit avant de
    répondre. La consigne demande déjà du JSON, et `_llm_parse_json` ôte la clôture que le modèle met autour."""
    if not model.rpartition("/")[2].startswith("claude"):
        return False
    payload.pop("temperature", None)
    payload["max_tokens"] += _REFLEXION if "haiku" in model else 2 * _REFLEXION       # le modèle fort réfléchit toujours, et plus
    return True


def _compter(model: str, corps: dict, envoye: int, recu: int) -> None:
    """La dépense d'une réponse payante, comptée même si on ne garde pas la réponse : elle est facturée."""
    if depense.compter(model, _COMPTE.get(), corps, envoye, recu) and _ALERTE_CB:
        fond.lancer(_ALERTE_CB("tchavi", 0, "budget_atteint", f"{depense.PLAFOND:.0f} F CFA"), "alerte-ia")


async def _llm_openai(prov, model, system_prompt, user_prompt, temperature, max_tokens, json_mode):
    payload = {"model": model,
               "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
               "temperature": temperature, "max_tokens": max_tokens}
    claude = _pour_claude(model, payload)
    if "gpt-oss" in model:
        payload["max_tokens"] += _REFLEXION
        if max_tokens <= _COURTE and prov["name"] in ("groq", "cerebras"):
            payload["reasoning_effort"] = "low"
    if json_mode and not claude:
        payload["response_format"] = {"type": "json_object"}
    r = await http().post(prov["url"], headers={"Authorization": f"Bearer {prov['key']}"}, json=payload,
                          timeout=60.0 if prov["name"].endswith("-gen") else 28.0)      # le modèle fort réfléchit plus longtemps
    _refuser(prov["name"], model, r)
    corps = r.json()
    dit = corps["choices"][0]["message"]["content"] or ""
    if prov["name"] in _PREMIUM_PROVIDER_NAMES:
        _compter(model, corps, len(system_prompt) + len(user_prompt), len(dit))
    return dit


async def _gemini(model, parts, max_tokens, temperature, json_mode=False, delai=45.0, systeme="") -> str:
    """Le seul appel de génération à Gemini : texte, image ou voix. `systeme` : nos consignes, à part du reste."""
    gen = {"maxOutputTokens": max_tokens}
    if model.startswith("gemini-2."):
        gen["temperature"] = temperature
    else:                   # depuis Gemini 3, la température est abandonnée et ce réglage la remplace
        gen["maxOutputTokens"] += _REFLEXION
        gen["thinkingConfig"] = {"thinkingLevel": "MINIMAL" if "lite" in model and max_tokens <= _COURTE else "LOW"}
    if json_mode:
        gen["responseMimeType"] = "application/json"
    # La clé voyage dans un en-tête : dans l'adresse, elle finissait recopiée dans les messages d'erreur.
    r = await http().post(f"{GEMINI_URL}/{model}:generateContent", headers={"x-goog-api-key": GEMINI_API_KEY},
                          json={"contents": [{"role": "user", "parts": parts}], "generationConfig": gen,
                                **({"systemInstruction": {"parts": [{"text": systeme}]}} if systeme else {})}, timeout=delai)
    _refuser("gemini", model, r)
    cands = r.json().get("candidates") or [{}]
    morceaux = (cands[0].get("content") or {}).get("parts") or []
    return "".join(m.get("text", "") for m in morceaux if not m.get("thought")).strip()


async def _llm_gemini(prov, model, system_prompt, user_prompt, temperature, max_tokens, json_mode):
    return await _gemini(model, [{"text": user_prompt}], max_tokens, temperature, json_mode, 28.0, system_prompt)


async def _appeler(prov, model, system_prompt, user_prompt, temperature, max_tokens, json_mode) -> str:
    """Le passage obligé de tout appel de texte, l'extraction du profil comprise : la consigne de sécurité est posée ici."""
    appel = _llm_gemini if prov["api"] == "gemini" else _llm_openai
    return await appel(prov, model, garde.CONSIGNE + garde.sans_invisibles(forme.accorder(system_prompt)), garde.sans_invisibles(user_prompt),
                       temperature, max_tokens, json_mode)


def _relue(sortie, entree=None):
    """La réponse après relecture. Le journal dit qu'un passage a sauté, jamais lequel."""
    propre = garde.relire(sortie, entree)
    if propre != sortie:
        logger.warning("[garde] réponse d'IA corrigée avant l'envoi")
    return propre


async def _lire(quoi: str, modeles: tuple, consigne: str, octets: bytes, mime: str, max_tokens: int,
                temperature: float = 0.0, json_mode: bool = False, dit: str = "") -> str:
    """Image ou voix : essaie les modèles dans l'ordre. '' si aucun ne répond. `dit` : les mots de la personne."""
    parts = [{"text": garde.sans_invisibles(dit) or "Voici le fichier."}, {"inline_data": {"mime_type": mime, "data": base64.b64encode(octets).decode()}}]
    for model in dict.fromkeys(modeles):
        try:
            lu = await _gemini(model, parts, max_tokens, temperature, json_mode, systeme=garde.CONSIGNE + forme.accorder(consigne))
        except _LLMBloque as b:
            logger.error(f"[{quoi}] {b}")
            _signaler(b.nom, b.code, b.detail)
            continue
        except Exception as e:
            logger.warning(f"[{quoi}] {model} : {e}")
            continue
        for nom in ("gemini", f"gemini · {model}"):
            _debloquer(nom)
        if lu:
            return lu
    return ""




def bloc_date() -> str:
    """La date du jour, ajoutée à TOUT prompt système.

    Défaut constaté le 26/11/2026 : aucun prompt ne disait quel jour on était. Un modèle
    sans date raisonne sur celle de son entraînement — il annonce « les candidatures
    ouvrent en janvier » pour une campagne close depuis des mois, avec l'aplomb du
    présent. L'interdiction d'inventer une date existait déjà ; elle ne suffisait pas,
    parce qu'un modèle qui ignore le jour ne peut même pas savoir qu'il se trompe.

    Recalculé à CHAQUE appel, jamais à l'import : le conteneur tourne des semaines
    d'affilée, une constante de module figerait la date du déploiement — exactement
    le défaut qu'on corrige, déplacé d'un cran.

    Placé dans `call_groq` et non dans chaque prompt : c'est le seul passage obligé des
    28 appels au modèle, donc le seul endroit qu'un prompt futur ne peut pas oublier.
    """
    d = datetime.now(timezone.utc)
    return (f"CONTEXTE TEMPOREL : nous sommes le {_date_ecrite(d)}. "
            "Sers-t'en pour dire si une échéance est passée ou encore à venir, et pour ne "
            "jamais parler d'une édition révolue au présent. En revanche tu ne connais PAS "
            "les calendriers en cours : n'annonce JAMAIS de mémoire une date d'ouverture, de "
            "clôture, de rentrée ou de concours — dis ce qui est vérifiable et renvoie vers "
            "la commande qui va chercher l'information réelle.\n\n")


async def call_groq(system_prompt: str, user_prompt: str, temperature: float = 0.2,
                    max_tokens: int = 1000, json_mode: bool = True, retries: int = 2,
                    tier: str = "smart", fidele: bool = False) -> Any:
    """Routeur LLM multi-fournisseurs. tier="fast" = petit modèle (conversation) ;
    tier="smart" (défaut) = haut de gamme (analyse, sélection) ;
    tier="quality" = rédaction (CV, lettre) ; tier="difficile" = une question à peser (`intentions.difficile`). Où passe un modèle payant, et pour quel compte : `depense.droit`.
    `fidele` : rendre le texte tel quel (une traduction ne se censure pas)."""
    # La date du jour en tête de CHAQUE prompt système — voir bloc_date().
    system_prompt = bloc_date() + system_prompt
    approx = (len(system_prompt) + len(user_prompt)) // 4 + max_tokens
    last = None
    tried = False
    place, niveau = _droit({"quality": "redaction", "fast": "tri", "difficile": "difficile"}.get(tier, "conseil"))
    gratuits = [p for p in _LLM_PROVIDERS if p["name"] not in _PREMIUM_PROVIDER_NAMES]
    payants = sorted((p for p in _LLM_PROVIDERS if p["name"] in _PREMIUM_PROVIDER_NAMES), key=lambda p: p["name"] != "tchavi")
    if tier != "fast":      # le gratuit préféré d'abord : meilleur suivi du contexte et des consignes. Tri stable.
        gratuits = sorted(gratuits, key=lambda p: p["name"] != SMART_LEAD_PROVIDER)
    forts = [{**p, "name": f"{p['name']}-gen", "model": m} for p in payants
             for m in [{"tchavi": TCHAVI_GENERATE_MODEL, "openrouter": OPENROUTER_GENERATE_MODEL}[p["name"]]]] if niveau == depense.FORT else []
    # Le modèle fort qui refuse laisse la place au courant, puis aux gratuits : la personne a toujours une réponse.
    providers = [*forts, *payants, *gratuits] if place == depense.TETE else [*gratuits, *payants] if place else gratuits
    def _du_niveau(p):
        return p.get("model_fast", p["model"]) if tier == "fast" else p["model"]
    providers = sorted(providers, key=lambda p: _en_pause(p["name"])            # tri stable
                       or _en_pause(f"{p['name']} · {_du_niveau(p)}"))
    for prov in providers:
        if not prov["key"]:
            continue
        if approx > prov["max_ctx"] * 0.95:
            continue
        tried = True
        model = _du_niveau(prov)
        c = _stat(prov["name"])
        for attempt in range(max(1, min(retries, 2))):
            c["appels"] += 1
            t0 = time.monotonic()
            try:
                raw = await _appeler(prov, model, system_prompt, user_prompt, temperature, max_tokens, json_mode)
                ms = int((time.monotonic() - t0) * 1000)
                if not str(raw or "").strip():      # une réponse vide partait telle quelle à la personne
                    c["bascules"] += 1; c["dernier_echec"] = "réponse vide"
                    logger.warning(f"[llm] {prov['name']} ({model}) {ms} ms · réponse vide -> bascule")
                    last = "réponse vide"
                    break
                try:
                    out = _llm_parse_json(raw) if json_mode else raw
                except Exception as je:
                    # JSON illisible : c'est un échec DU FOURNISSEUR, pas de l'app. On bascule.
                    c["json_invalide"] += 1
                    c["dernier_echec"] = f"json illisible ({type(je).__name__})"
                    logger.warning(f"[llm] {prov['name']} ({model}) {ms} ms · JSON illisible -> bascule")
                    last = je
                    break
                c["ok"] += 1; c["ms_total"] += ms; c["ms_max"] = max(c["ms_max"], ms)
                c["derniere_ok"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                for nom in (prov["name"], f"{prov['name']} · {model}"):
                    _debloquer(nom)
                logger.info(f"[llm] via {prov['name']} ({model}) · {ms} ms · tier={tier} · ~{approx} tk")
                global LAST_PROVIDER, LAST_MODEL
                LAST_PROVIDER, LAST_MODEL = prov["name"], model
                return out if fidele else _relue(out, f"{system_prompt}\n{user_prompt}")
            except _LLMFallback as f:
                last = f; c["bascules"] += 1
                c["dernier_echec"] = f"{type(f).__name__}: {str(f)[:100]}"
                if attempt < 1:
                    await asyncio.sleep(1.0)
                else:
                    logger.warning(f"[llm] bascule {prov['name']} après {int((time.monotonic()-t0)*1000)} ms : {f}")
            except _LLMBloque as b:
                # Crédits épuisés, clé révoquée, accès retiré. On bascule quand même — l'utilisateur
                # ne doit pas payer l'addition d'un problème de facturation — mais on ne le tait pas.
                last = b; c["erreurs"] += 1
                c["dernier_echec"] = f"bloqué {b.code} ({_STATUT_NON_TRANSITOIRE.get(b.code, 'refus')})"
                logger.error(f"[llm] {b.nom} BLOQUÉ {b.code} : {b.detail[:150]}")
                _signaler(b.nom, b.code, b.detail)
                break
            except Exception as e:
                last = e; c["erreurs"] += 1
                c["dernier_echec"] = f"{type(e).__name__}: {str(e)[:100]}"
                logger.error(f"[llm] {prov['name']} erreur après {int((time.monotonic()-t0)*1000)} ms : {e}")
                break
    if not tried:
        raise HTTPException(500, "Aucun fournisseur LLM configuré (clés manquantes).")
    logger.error(f"[llm] tous indisponibles: {last}")
    raise HTTPException(503, "Service IA temporairement surchargé. Réessaie dans un instant.")


# ─────────────────────────────────────────────────────────────────────────────
# CONSENSUS MULTI-MODÈLES — uniquement pour la DÉFINITION DU PROFIL (rare -> coût OK).
#   • Abonnés payants (premium autorisé) : PANEL + JUGE — plusieurs modèles extraient
#     en parallèle, un modèle « juge » fusionne en UN profil fidèle (zéro invention).
#   • Comptes gratuits : VOTE DE COHÉRENCE — même extraction sur plusieurs modèles
#     gratuits, on garde les champs qui font consensus ; la confiance = taux d'accord.
# Dans les deux cas on GARDE une confiance/provenance par champ dans profil["_meta"],
# + un hash de la source pour ne PAS relancer le panel si le profil n'a pas changé.
# ─────────────────────────────────────────────────────────────────────────────

# Champs scalaires votés à la majorité (chemins imbriqués).
_PROFILE_SCALAR_PATHS = [
    ("identite", "nom"), ("identite", "email"), ("identite", "telephone"),
    ("identite", "localisation"), ("identite", "linkedin"), ("identite", "github"),
    ("niveau_global",), ("resume_profil",),
]
# Champs listes : union dédupliquée. Pour les listes de dicts, clé de dédup.
_PROFILE_LIST_DICT_KEYS = {
    "formation": ("diplome", "annee"),
    "experience": ("poste", "organisation"),
    "projets": ("nom",),
}


def profile_source_hash(text: str) -> str:
    """Empreinte courte et stable de la source (texte du CV / réponses) pour l'idempotence."""
    return hashlib.sha256((text or "").strip().encode("utf-8", "ignore")).hexdigest()[:16]


def _available_provider_names(premium: bool) -> list:
    out = []
    for p in _LLM_PROVIDERS:
        if not p.get("key"):
            continue
        if not premium and p["name"] in _PREMIUM_PROVIDER_NAMES:
            continue
        out.append(p["name"])
    return out


def _dig(d, path):
    v = d
    for k in path:
        v = v.get(k) if isinstance(v, dict) else None
    return v


def _norm_val(v) -> str:
    return " ".join(str(v if v is not None else "").lower().split())


def _is_empty(v) -> bool:
    return v in (None, "", [], {}) or (isinstance(v, str) and not v.strip())


def _completeness(profil: dict) -> int:
    """Nombre de champs utiles remplis — sert à choisir la base la plus riche."""
    score = 0
    ident = profil.get("identite") or {}
    score += sum(1 for k in ("nom", "email", "telephone", "localisation") if not _is_empty(ident.get(k)))
    score += len(profil.get("formation") or [])
    score += len(profil.get("experience") or [])
    for vals in (profil.get("competences") or {}).values():
        score += len(vals or []) if isinstance(vals, list) else 0
    if not _is_empty(profil.get("resume_profil")):
        score += 2
    return score


def _vote_scalar(cands: list, path):
    """Majorité sur un champ scalaire ; renvoie (valeur_gagnante, confiance 0-1)."""
    from collections import Counter
    vals = [_dig(c, path) for c in cands]
    vals = [v for v in vals if not _is_empty(v)]
    if not vals:
        return None, 0.0
    counts = Counter(_norm_val(v) for v in vals)
    top_norm, n = counts.most_common(1)[0]
    winner = next(v for v in vals if _norm_val(v) == top_norm)
    return winner, round(n / len(cands), 2)


def _union_list(cands: list, field: str):
    """Union dédupliquée d'un champ liste ; confiance = fraction de candidats non vides."""
    dict_key = _PROFILE_LIST_DICT_KEYS.get(field)
    seen, merged = set(), []
    non_empty = 0
    for c in cands:
        lst = c.get(field)
        if not isinstance(lst, list) or not lst:
            continue
        non_empty += 1
        for item in lst:
            if isinstance(item, dict) and dict_key:
                sig = tuple(_norm_val(item.get(k)) for k in dict_key)
            else:
                sig = _norm_val(item) if not isinstance(item, (dict, list)) else _norm_val(json.dumps(item, sort_keys=True))
            if sig in seen:
                continue
            seen.add(sig)
            merged.append(item)
    return merged, round(non_empty / len(cands), 2) if cands else 0.0


def _vote_merge_profiles(cands: list):
    """VOTE DE COHÉRENCE (gratuit). Renvoie (profil_fusionné, confidence_map)."""
    base = dict(max(cands, key=_completeness))   # copie de la version la plus complète
    conf = {}
    # Scalaires : la majorité corrige la base.
    for path in _PROFILE_SCALAR_PATHS:
        val, c = _vote_scalar(cands, path)
        key = ".".join(path)
        if val is not None:
            tgt = base
            for k in path[:-1]:
                tgt = tgt.setdefault(k, {})
                if not isinstance(tgt, dict):
                    break
            else:
                tgt[path[-1]] = val
            conf[key] = c
    # Listes simples et de dicts : union.
    for field in ("formation", "experience", "projets", "certifications"):
        merged, c = _union_list(cands, field)
        if merged:
            base[field] = merged
            conf[field] = c
    # langues (dans identite) + compétences (dict de listes).
    lang, lc = _union_list([{"langues": (c.get("identite") or {}).get("langues")} for c in cands], "langues")
    if lang:
        base.setdefault("identite", {})["langues"] = lang
        conf["identite.langues"] = lc
    comp_keys = set()
    for c in cands:
        comp_keys.update((c.get("competences") or {}).keys())
    if comp_keys:
        base.setdefault("competences", {})
        for ck in comp_keys:
            merged, c = _union_list([{ck: (cc.get("competences") or {}).get(ck)} for cc in cands], ck)
            if merged:
                base["competences"][ck] = merged
                conf[f"competences.{ck}"] = c
    return base, conf


_JUDGE_SYSTEM = (
    "Tu es un JUGE d'extractions de CV. On te donne PLUSIEURS extractions JSON du MÊME document, "
    "faites par des modèles différents. Fusionne-les en UN SEUL profil, le plus fidèle et complet. "
    "RÈGLES STRICTES : n'invente AUCUNE information qui n'apparaît dans aucune extraction ; "
    "si les extractions se contredisent, garde la valeur la plus fréquente / la plus plausible ; "
    "pour les listes (formation, expérience, compétences, langues), fais l'UNION sans doublons ; "
    "identite.nom = le vrai nom de la personne, jamais un titre de modèle de CV. "
    "Réponds en JSON STRICT : {\"profil\": {<le profil fusionné, même schéma que les extractions>}, "
    "\"confidence\": {\"<champ>\": <0.0-1.0 = accord entre extractions>}}."
)


async def _judge_merge_profiles(cands: list, max_tokens: int):
    """PANEL + JUGE (payant). Renvoie (profil_fusionné, confidence_map) ou (None, None) si échec."""
    payload = "\n\n".join(f"Extraction {i+1} :\n{json.dumps(c, ensure_ascii=False)}" for i, c in enumerate(cands))
    try:
        out = await call_groq(_JUDGE_SYSTEM, payload, temperature=0.0,
                              max_tokens=max(max_tokens, 2500), tier="smart")
    except Exception as e:
        logger.warning(f"[consensus] juge échec: {e}")
        return None, None
    if not isinstance(out, dict):
        return None, None
    profil = out.get("profil") if isinstance(out.get("profil"), dict) else out
    conf = out.get("confidence") if isinstance(out.get("confidence"), dict) else {}
    if not isinstance(profil, dict) or not profil:
        return None, None
    return profil, conf


async def _extract_on(name: str, system_prompt: str, user_prompt: str, temperature: float, max_tokens: int):
    """Extraction forcée sur UN fournisseur nommé (sans repli). dict ou None."""
    prov = next((p for p in _LLM_PROVIDERS if p["name"] == name and p.get("key")), None)
    if not prov:
        return None
    try:
        d = _llm_parse_json(await _appeler(prov, prov["model"], system_prompt, user_prompt, temperature, max_tokens, True))
        return _relue(d, f"{system_prompt}\n{user_prompt}") if isinstance(d, dict) and d else None
    except Exception as e:
        logger.warning(f"[consensus] {name} échec: {e}")
        return None


async def build_profile_consensus(system_prompt: str, user_prompt: str, *, source_text: str = "",
                                  temperature: float = 0.1, max_tokens: int = 3500):
    """Construit un profil par CONSENSUS multi-modèles (voir en-tête de section).
    Renvoie un profil dict enrichi de profil["_meta"] = {method, confidence, providers,
    source_hash, built_at}. Repli propre sur une extraction simple si < 2 modèles dispos
    ou si tout le panel échoue. Respecte le gating tier (premium filtré pour le gratuit).

    CE QUE CETTE FONCTION NE GARANTIT PAS, corrigé le 20/12/2026. Elle a longtemps annoncé
    « jamais de panne ». C'était faux : le repli de dernier recours est lui-même un appel à
    `call_groq`, qui lève `HTTPException(503)` quand TOUS les fournisseurs sont indisponibles
    en même temps. L'exception remonte donc jusqu'à l'appelant, qui DOIT la traiter. Un testeur
    l'a vérifié pour nous en public : son CV est tombé pile sur cette fenêtre.
    Le repli couvre la défaillance d'UN modèle, pas celle de la chaîne entière."""
    premium = _droit("profil")[0] == depense.TETE
    # Le modèle qu'on paie d'abord, celui qui refuse en dernier : le panel s'arrête à trois, et n'en prenait jamais un payant.
    names = sorted(_available_provider_names(premium), key=lambda n: (_en_pause(n), premium and n != "tchavi"))
    meta = {"method": "single", "confidence": {}, "providers": names[:1],
            "source_hash": profile_source_hash(source_text or user_prompt)}

    def _finish(profil, method, conf, provs):
        if isinstance(profil, dict) and profil:
            meta.update(method=method, confidence=conf or {}, providers=provs)
            profil["_meta"] = meta
        return profil

    if len(names) < 2:
        profil = await call_groq(system_prompt, user_prompt, temperature=temperature, max_tokens=max_tokens)
        return _finish(profil if isinstance(profil, dict) else {}, "single", {}, names[:1])

    panel = names[:3]
    results = await asyncio.gather(
        *[_extract_on(n, system_prompt, user_prompt, temperature, max_tokens) for n in panel],
        return_exceptions=True)
    # strict=True : `gather` rend une réponse par modèle du panel, toujours. Si ce n'était
    # plus vrai, les résultats seraient attribués au mauvais modèle — en silence.
    cands = [(n, r) for n, r in zip(panel, results, strict=True) if isinstance(r, dict) and r]
    if not cands:
        # tous les modèles forcés ont échoué -> extraction standard avec repli interne
        profil = await call_groq(system_prompt, user_prompt, temperature=temperature, max_tokens=max_tokens)
        return _finish(profil if isinstance(profil, dict) else {}, "single", {}, [])
    if len(cands) == 1:
        return _finish(cands[0][1], "single", {}, [cands[0][0]])

    cand_profiles = [c[1] for c in cands]
    provs = [c[0] for c in cands]
    if premium:
        merged, conf = await _judge_merge_profiles(cand_profiles, max_tokens)
        if merged:
            return _finish(merged, "panel+judge", conf, provs)
        merged, conf = _vote_merge_profiles(cand_profiles)   # repli si le juge échoue
        return _finish(merged, "vote(fallback)", conf, provs)
    merged, conf = _vote_merge_profiles(cand_profiles)
    return _finish(merged, "vote", conf, provs)


# ── Embeddings (matching sémantique) ──
# On essaie dans l'ordre et on retient celui qui répond. Le seuil de 0,5 de la collecte a été choisi avec
# gemini-embedding-001 (en service jusqu'au 14/05/2028) : ne pas en changer sans le remesurer.
EMBED_MODELS = [m.strip() for m in os.getenv("EMBED_MODELS", "gemini-embedding-001").split(",") if m.strip()]
_embed_model_ok = None   # None = pas testé ; str = modèle OK ; False = aucun (repli lexical)


def _embeddings_available() -> bool:
    return bool(GEMINI_API_KEY) and _embed_model_ok is not False


async def embed_text(text: str):
    global _embed_model_ok
    text = (text or "").strip()
    if not text or not GEMINI_API_KEY or _embed_model_ok is False:
        return None
    empreinte = hashlib.sha1(text[:2000].encode("utf-8", "ignore"), usedforsecurity=False).hexdigest()
    models = [_embed_model_ok] if _embed_model_ok else list(EMBED_MODELS)
    all_404 = True
    for model in [m for m in models if m]:
        # Deux modèles rendent des vecteurs de même taille mais incomparables : chacun a ses clés. Le premier
        # garde l'ancienne forme, pour ne pas tout recalculer au déploiement.
        key = "emb:" + ("" if model == "gemini-embedding-001" else model + ":") + empreinte
        hit = cache.get(key)
        if hit is not None:
            return hit
        try:
            r = await http().post(f"{GEMINI_URL}/{model}:embedContent", headers={"x-goog-api-key": GEMINI_API_KEY}, json={"model": f"models/{model}", "content": {"parts": [{"text": text[:2000]}]}}, timeout=20.0)
        except Exception as e:
            logger.warning(f"[embed] {e}")
            return None
        if r.status_code == 404:
            continue   # modèle indispo pour cette clé → candidat suivant
        all_404 = False
        if r.status_code != 200:
            return None
        vec = (r.json().get("embedding") or {}).get("values")
        if vec:
            _embed_model_ok = model
            vec = [round(x, 5) for x in vec]      # 28 Ko au lieu de 68, pour un écart sans effet sur les notes
            cache.set(key, vec, 7 * 24 * 3600)
        return vec
    if all_404:
        _embed_model_ok = False
        logger.warning("[embed] aucun modèle d'embeddings dispo pour cette clé -> matching lexical (mots-clés)")
    return None


def _cosine(a, b) -> float:
    if not a or not b:
        return 0.0
    # Deux vecteurs de tailles différentes ne sont pas comparables. Ça n'arrive pas par bug
    # mais par CACHE : un embedding calculé avec un ancien modèle, relu après un changement
    # de modèle. `zip` tronquait sur le plus court et rendait un nombre — un score de
    # similarité inventé, qui classait des offres. Mieux vaut pas de score qu'un faux score.
    if len(a) != len(b):
        logger.warning("[embed] vecteurs de tailles différentes (%d vs %d) : similarité ignorée",
                       len(a), len(b))
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


async def semantic_scores(profil_txt: str, items: list, text_of) -> Optional[list]:
    """Renvoie une liste de similarités [0..1] alignée sur `items`, ou None si indisponible. Une note vaut None
    quand Google n'a pas répondu pour cet élément : « on ne sait pas » n'est pas « rien à voir ».
    `text_of(item)` fournit le texte représentatif ; embeddings calculés en parallèle et mis en cache."""
    if not items or not _embeddings_available():
        return None
    pv = await embed_text(profil_txt)
    if not pv:
        return None
    vecs = await asyncio.gather(*[embed_text(text_of(it) or "") for it in items])
    return [_cosine(pv, v) if v else None for v in vecs]


# ── Analyse vision (CV en image, Gemini multimodal) ──
async def analyze_cv_image_vision(img_bytes: bytes, mime: str = "image/jpeg", max_tokens: int = 3500) -> dict:
    """Analyse d'un CV en IMAGE via Gemini vision : renvoie le JSON du profil directement.
    Repli sur OCR géré par l'appelant (dans process_cv)."""
    if not (GEMINI_API_KEY and _PILImage):
        return {}
    system = ("Tu es expert en analyse de CV. Sur cette IMAGE de CV, extrais toutes les informations. "
              "Si ce n'est PAS un CV, mets \"est_cv\": false. Ajoute un \"bilan\" court (forces, axes, pistes). "
              "identite.nom = le VRAI nom de la personne (prénom + nom, l'en-tête le plus visible) — JAMAIS "
              "un nom de modèle/template ou de style (« CV Moderne », « Français Simple Moderne », « Bleu »), "
              "ni un titre de document, ni un intitulé de poste. Si tu n'es pas sûr du nom réel, laisse-le vide. "
              "Réponds en JSON strict, uniquement le JSON.")
    lu = await _lire("vision", (GEMINI_MODEL, GEMINI_VISION_MODEL), system + "\nSchéma attendu : " + FORME_PROFIL,
                     img_bytes, mime, int(max_tokens), 0.1, json_mode=True)
    try:
        return (_llm_parse_json(lu) or {}) if lu else {}
    except ValueError as e:
        logger.warning(f"[vision] JSON illisible : {type(e).__name__}")
        return {}


async def analyze_screenshot_vision(img_bytes: bytes, mime: str = "image/jpeg", context: str = "") -> str:
    """Mode /guide : analyse une CAPTURE D'ÉCRAN d'une plateforme (Campus France, Parcoursup,
    Études en France, un formulaire, un mail…) et renvoie un texte de guidage concret (étapes)."""
    if not (GEMINI_API_KEY and _PILImage):
        return ""
    system = (
        "Tu es NexMove, un conseiller en mobilité/orientation qui aide des francophones d'Afrique de "
        "l'Ouest (Bénin…) à s'inscrire sur des plateformes (Campus France « Études en France », Parcoursup, "
        "Mon Master, eCandidat, DAP, portails de visa, formulaires, e-mails d'admission…). "
        "À partir de la CAPTURE D'ÉCRAN, fais 3 choses, en français, en TUTOYANT, sans blabla :\n"
        "1) Identifie la plateforme/l'écran et OÙ en est l'utilisateur.\n"
        "2) Explique QUOI FAIRE MAINTENANT, étape par étape (clics, champs à remplir, pièces à joindre).\n"
        "3) Signale les pièges/erreurs visibles et le point de vigilance suivant.\n"
        "Si l'image est illisible ou hors sujet, dis-le et demande une capture plus nette. "
        "Réponds en texte court et actionnable (pas de JSON, pas de Markdown lourd)."
    )
    dit = f"Ce que la personne en dit : {context[:300]}" if context else ""
    return _relue(await _lire("guide-vision", (GEMINI_MODEL, GEMINI_VISION_MODEL), system, img_bytes, mime, 900, 0.3, dit=dit))


# Prompt VISION structuré : lit l'image et répond de façon PRÉSENTABLE (contexte -> réponse -> suite).
_VISION_SYSTEM = (
    "Tu es NexMove, conseiller emploi & mobilité senior pour des francophones d'Afrique de l'Ouest. "
    "On te donne une IMAGE (CV, capture de conversation, annonce, document, écran…) et le MESSAGE de la "
    "personne. Lis l'image en entier, puis réponds en français, en TUTOYANT, comme un vrai conseiller qui parle : "
    "naturel, précis, sans rubriques plaquées (jamais « Contexte / Réponse / Et après »).\n"
    "RÔLE : si le message montre que la personne aide QUELQU'UN D'AUTRE (« pour lui / elle », « son CV », "
    "« en tant que conseiller », « ma candidate »…), parle de cette personne à la 3e personne et donne des retours "
    "qu'elle pourra lui transmettre ; sinon, parle-lui de SON document.\n"
    "Si c'est un CV et qu'on demande un avis / une analyse / un retour : 1 phrase d'impression générale ; puis "
    "les points forts (3 max, précis, appuyés sur ce qui est écrit) ; puis les corrections prioritaires "
    "(3 à 5, concrètes, chacune avec un exemple de reformulation tiré du CV) ; puis UNE phrase de conclusion "
    "sur la priorité n°1. Aère : une idée par ligne, puces courtes.\n"
    "Sinon : réponds exactement à la question, en t'appuyant sur ce qui est visible, en 2 à 6 phrases.\n"
    "N'invente rien : si une info n'est pas visible, dis-le. Si l'image est illisible, dis-le et demande une "
    "capture plus nette. Pas de JSON. Gras *simple* (un astérisque) seulement, avec parcimonie."
)

async def _vision_tchavi(img_bytes: bytes, mime: str, question: str) -> str:
    """Analyse d'image via Tchavi (format OpenAI image_url). '' si pas de clé / modèle sans vision / échec
    / compte gratuit (les comptes gratuits passent par la vision gratuite Gemini)."""
    if not (TCHAVI_API_KEY and TCHAVI_VISION_MODEL) or not _droit("image")[0]:
        return ""
    data_uri = f"data:{mime};base64,{base64.b64encode(img_bytes).decode()}"
    payload = {"model": TCHAVI_VISION_MODEL,
               "messages": [{"role": "system", "content": garde.CONSIGNE + forme.accorder(_VISION_SYSTEM)},
                            {"role": "user", "content": [
                                {"type": "text", "text": garde.sans_invisibles(question or "Analyse cette image.")[:500]},
                                {"type": "image_url", "image_url": {"url": data_uri}}]}],
               "temperature": 0.3, "max_tokens": 900}
    _pour_claude(TCHAVI_VISION_MODEL, payload)
    try:
        r = await http().post(f"{TCHAVI_BASE_URL}/chat/completions",
                              headers={"Authorization": f"Bearer {TCHAVI_API_KEY}"}, json=payload, timeout=45.0)
        if r.status_code != 200:
            logger.warning(f"[img-q] tchavi {TCHAVI_VISION_MODEL} {r.status_code}: {r.text[:150]}")
            return ""
        corps = r.json()
        txt = (corps.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
        _compter(TCHAVI_VISION_MODEL, corps, 6000, len(txt))      # une photo vaut environ 2 000 jetons
        return _relue(txt.strip())
    except Exception as e:
        logger.warning(f"[img-q] tchavi {e}")
        return ""

async def _vision_gemini(img_bytes: bytes, mime: str, question: str) -> str:
    """Repli : analyse d'image via Gemini (inline_data). '' si indisponible."""
    if not GEMINI_API_KEY:
        return ""
    return _relue(await _lire("img-q", (GEMINI_VISION_MODEL, GEMINI_MODEL), _VISION_SYSTEM, img_bytes, mime, 900, 0.3,
                              dit=f"QUESTION : {question[:400]}" if question else ""))

async def analyze_image_question(img_bytes: bytes, mime: str = "image/jpeg", question: str = "") -> str:
    """Analyse GÉNÉRALE d'une image/capture à la demande (vision) : lit le contenu et répond à la QUESTION,
    de façon présentable. Le modèle payant passe avant ou après Gemini, selon le compte (`depense.droit`)."""
    voies = [("tchavi", _vision_tchavi), ("gemini", _vision_gemini)]
    for nom, voie in voies if _droit("image")[0] == depense.TETE else voies[::-1]:
        if rep := await voie(img_bytes, mime, question):
            logger.info(f"[img-q] analysé via {nom}")
            return rep
    return ""


async def extract_text_vision(img_bytes: bytes, mime: str = "image/jpeg") -> str:
    """Transcrit TOUT le texte visible d'une image (affiche/annonce stylisée, flyer, bannière…)
    via la vision — là où l'OCR classique (tesseract) échoue sur les visuels graphiques.
    Renvoie le texte brut, ou '' si indisponible. Sert au multimodal : lire une annonce prise en photo.
    N.B. : n'utilise PAS PIL (envoi direct des octets à Gemini) -> pas de dépendance à _PILImage."""
    if not (GEMINI_API_KEY and img_bytes):
        return ""
    system = ("Transcris FIDÈLEMENT tout le texte visible sur cette image (affiche, annonce, flyer, "
              "capture). Rends UNIQUEMENT le texte, dans l'ordre de lecture, sans commentaire ni mise en "
              "forme. N'invente rien ; si une zone est illisible, ignore-la. Inclus les URL et contacts visibles.")
    # Modèle costaud d'abord (lit mieux les affiches stylisées), repli sur le modèle standard.
    return await _lire("ocr-vision", (GEMINI_VISION_MODEL, GEMINI_MODEL), system, img_bytes, mime, 2000)


async def transcribe_audio(audio_bytes: bytes, mime: str = "audio/ogg") -> str:
    """Transcrit un message vocal (Telegram/WhatsApp) en texte via Gemini. Renvoie '' si échec.
    Permet aux utilisateurs qui préfèrent parler d'utiliser le bot naturellement."""
    if not (GEMINI_API_KEY and audio_bytes):
        return ""
    consigne = ("Transcris fidèlement ce message vocal en TEXTE. Rends UNIQUEMENT la transcription, "
                "sans commentaire ni guillemets. Si c'est du français, garde le français.")
    # 2 000 jetons, soit environ dix minutes de parole : à 500, la fin d'un long message vocal était perdue.
    return await _lire("transcribe", (GEMINI_MODEL_FAST, GEMINI_MODEL), consigne, audio_bytes, mime or "audio/ogg", 2000)
