"""Canaux d'envoi — Telegram, WhatsApp Cloud API, Messenger.
Extrait de main.py (PR-C du refactor). Comportement STRICTEMENT identique :
- même token Telegram (env ou fichier de repli), même fallback Markdown → texte brut
- mêmes buttons WhatsApp (jusqu'à 3) / list (au-delà)
- mêmes quick replies Messenger
"""
from __future__ import annotations
import os, json, logging, asyncio, hashlib, re, time
from datetime import date, datetime
from typing import Optional

import httpx

import db
import pannes
from http_client import http
from portes import lire_borne
from voeux import COTONOU

logger = logging.getLogger("forge-nex")

# La version de l'API de Meta s'écrit ici et nulle part ailleurs. Jusqu'à la v4.80, elle était répétée à
# six endroits, dont un resté en v19 après sa fin. Dates : journal des versions de Meta, lu le 25/12/2026.
GRAPH = "https://graph.facebook.com/v25.0"
GRAPH_FIN = date(2028, 7, 29)


# ── Lecture du token Telegram (env ou fichier de repli) ──
def _read_telegram_token() -> str:
    tok = os.getenv("TELEGRAM_TOKEN", "") or os.getenv("TELEGRAM_BOT_TOKEN", "")
    if tok:
        return tok.strip()
    for _p in ("data/telegram_token.txt", "/app/data/telegram_token.txt", "telegram_token.txt"):
        try:
            with open(_p) as _f:
                _v = _f.read().strip()
                if _v:
                    return _v
        except OSError:
            continue
    return ""


TELEGRAM_TOKEN        = _read_telegram_token()
WHATSAPP_TOKEN        = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_ID     = os.getenv("WHATSAPP_PHONE_ID", "")
MESSENGER_TOKEN       = os.getenv("MESSENGER_TOKEN", "")


# ── MIME helper (partagé par les 3 canaux) ──
# Meta refuse un fichier dont le type n'est pas dans sa liste ou ne correspond pas au contenu (erreur 131053).
# Seuls .pdf et .docx y étaient : sur WhatsApp, une image allégée, un texte extrait ou une feuille de route
# n'arrivaient donc jamais (vu en relisant les envois le 26/12/2026, contre la documentation de Meta).
_MIMES = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/plain", ".jpg": "image/jpeg",
          ".jpeg": "image/jpeg", ".png": "image/png", ".zip": "application/zip",
          ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _mime_for(filename: str) -> str:
    return _MIMES.get(os.path.splitext((filename or "").lower())[1], "application/octet-stream")


def type_audio(octets: bytes, annonce: str = "") -> str:
    """Le format d'un vocal, lu dans ses premiers octets. Messenger ne l'annonce pas, et un format faux fait refuser le fichier."""
    d = octets[:16]
    if d[4:8] == b"ftyp":
        return "audio/mp4"
    if d[:4] == b"RIFF" and d[8:12] == b"WAVE":
        return "audio/wav"
    for debut, mime in ((b"OggS", "audio/ogg"), (b"ID3", "audio/mp3"), (b"fLaC", "audio/flac"), (b"\xff\xf1", "audio/aac"), (b"\xff\xf9", "audio/aac"),
                        (b"\xff\xfb", "audio/mp3"), (b"\xff\xf3", "audio/mp3"), (b"\xff\xf2", "audio/mp3")):
        if d.startswith(debut):
            return mime
    return annonce or "audio/ogg"


# ── Découpage des messages longs (partagé par les 3 canaux) ──
# Chaque canal a une limite (Telegram 4096, WhatsApp 4096 / 1024 pour un message à boutons,
# Messenger 2000). Avant, on TRONQUAIT : la fin des messages longs (ex. récap CV + question)
# disparaissait. On découpe désormais proprement aux paragraphes, puis aux lignes, puis aux mots.
def split_message(text: str, limit: int) -> list:
    text = text or ""
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for para in text.split("\n\n"):
        cand = f"{cur}\n\n{para}" if cur else para
        if len(cand) <= limit:
            cur = cand
            continue
        if cur:
            parts.append(cur)
            cur = ""
        while len(para) > limit:
            cut = para.rfind("\n", 0, limit)
            if cut <= 0:
                cut = para.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            parts.append(para[:cut].rstrip())
            para = para[cut:].lstrip()
        cur = para
    if cur:
        parts.append(cur)
    return [p for p in parts if p.strip()] or [text[:limit]]


def split_head_tail(text: str, limit: int):
    """Pour un message À BOUTONS dont le corps est limité : renvoie (tête, queue) où la queue
    (≤ limit, idéalement le dernier paragraphe = la question) porte les boutons, et la tête
    (éventuellement vide) part en messages texte normaux avant."""
    text = text or ""
    if len(text) <= limit:
        return "", text
    head, sep, last = text.rpartition("\n\n")
    if sep and 0 < len(last) <= limit:
        return head, last
    parts = split_message(text, limit)
    return "\n\n".join(parts[:-1]), parts[-1]


# ── Envoi (partagé par les 3 canaux) ──
_PAUSES_ENVOI = (1.0, 3.0)      # deux nouveaux essais : la personne attend au pire 4 s de plus
_ATTENTE_MAX_429 = 15.0


async def _poster(url: str, **kw):
    """POST qui réessaie quand le message n'est PAS parti pour une raison passagère.

    Connexion impossible, 429, 5xx : on renvoie. Délai dépassé en attendant la réponse : le message
    est peut-être arrivé, donc on ne renvoie pas, la personne le recevrait deux fois.
    """
    for pause in (*_PAUSES_ENVOI, None):
        try:
            r = await http().post(url, **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            if pause is None:
                raise
        else:
            if pause is None or not (r.status_code == 429 or r.status_code >= 500):
                return r
            if r.status_code == 429:
                pause = max(pause, _delai_demande(r))
                if pause > _ATTENTE_MAX_429:
                    return r
        await asyncio.sleep(pause)


def _octets(data) -> bytes:
    """Un flux ne se lit qu'une fois : au second essai, le fichier partirait vide."""
    return data.getvalue() if hasattr(data, "getvalue") else data


def _delai_demande(r) -> float:
    """Combien de secondes le canal demande d'attendre (Telegram : corps, Meta : en-tête)."""
    try:
        return float((r.json().get("parameters") or {}).get("retry_after") or r.headers.get("retry-after") or 0)
    except (ValueError, TypeError, AttributeError):
        return 0.0


def _suivre_canal(canal: str, r) -> None:
    """Un jeton refusé éteint TOUT le canal : personne n'y reçoit plus rien. Meta l'annonce en 401,
    ou en 400 avec le code 190. Un 403 ne dit rien du jeton : la personne a bloqué le bot."""
    jeton_mort = r.status_code == 401 or (r.status_code == 400 and '"code":190' in r.text.replace(" ", ""))
    if jeton_mort or r.status_code == 200:
        pannes.noter(canal, 401 if jeton_mort else 200,
                     f"Plus personne ne reçoit de réponse sur {canal} : remplace le jeton dans le `.env`.")


# ───────────────────────── Telegram ─────────────────────────
async def _tg(method: str, payload: dict) -> bool:
    if not TELEGRAM_TOKEN:
        return False
    try:
        r = await _poster(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}", json=payload, timeout=25.0)
        if r.status_code != 200:
            logger.error(f"tg {method} chat={payload.get('chat_id')} {r.status_code}: {r.text[:150]}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"tg {method}: {e}")
        return False


_LIEN = re.compile(r"https?://[^\s)\]>\"'`]+")


def _apercu_tg(texte: str) -> dict:
    """Telegram montre l'aperçu d'un seul lien par message, le premier. Seul, il a toute sa place ; suivi d'autres, il reste petit pour ne pas
    faire croire que la première offre vaut mieux que les suivantes."""
    return {"prefer_small_media": True} if len(set(_LIEN.findall(texte or ""))) > 1 else {"is_disabled": False}


async def send_message(chat_id, text, keyboard=None) -> bool:
    parts = split_message(text, 4000)   # découpe (avant : tronqué à 4000)
    ok = True
    for i, part in enumerate(parts):
        payload = {"chat_id": str(chat_id), "text": part, "parse_mode": "Markdown", "link_preview_options": _apercu_tg(part)}
        if keyboard and i == len(parts) - 1:   # boutons sur la DERNIÈRE partie
            payload["reply_markup"] = keyboard
        sent = await _tg("sendMessage", payload)
        if not sent:
            # Repli sans Markdown : un */_/[ déséquilibré déclenche 400 "can't parse entities".
            payload.pop("parse_mode", None)
            sent = await _tg("sendMessage", payload)
        ok = sent and ok
    return ok


async def tg_prenom(chat_id) -> str:
    """Le prénom affiché sur le compte Telegram, "" si on ne l'a pas. Jamais bloquant : un message
    sans prénom vaut mieux que pas de message. Lu au moment d'écrire, donc rien à stocker."""
    if not TELEGRAM_TOKEN:
        return ""
    try:
        r = await _poster(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getChat", json={"chat_id": str(chat_id)}, timeout=10.0)
        return str(((r.json() or {}).get("result") or {}).get("first_name") or "") if r.status_code == 200 else ""
    except Exception as e:
        logger.warning(f"tg getChat: {e}")
        return ""


FICHIER_MAX = 20 * 1024 * 1024          # ce que le bot accepte de lire ; WhatsApp laisse envoyer cinq fois plus


async def _telecharger(url: str, **reglages) -> Optional[bytes]:
    """Le fichier, ou None s'il manque ou dépasse la limite. On s'arrête en route : le garder entier pour le refuser ensuite
    prenait sa place dans la mémoire du serveur."""
    async with http().stream("GET", url, **reglages) as r:
        if r.status_code != 200:
            return None
        octets, complet = await lire_borne(r, FICHIER_MAX)
        return octets if complet else None


async def tg_get_file(file_id: str):
    """Télécharge un fichier Telegram (getFile puis download). Renvoie les octets ou None.
    Sert au webhook Telegram natif (réception des CV en document/photo)."""
    if not (TELEGRAM_TOKEN and file_id):
        return None
    try:
        r = await http().get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getFile",
                             params={"file_id": file_id}, timeout=20.0)
        if r.status_code != 200:
            logger.error(f"tg getFile {r.status_code}: {r.text[:150]}")
            return None
        path = (r.json().get("result") or {}).get("file_path")
        if not path:
            return None
        return await _telecharger(f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{path}", timeout=45.0, follow_redirects=True)
    except Exception as e:
        logger.error(f"tg getFile: {e}")
        return None


async def edit_message(chat_id, message_id, text, keyboard=None) -> bool:
    try:
        mid = int(message_id)
    except Exception:
        return await send_message(chat_id, text, keyboard)
    payload = {"chat_id": str(chat_id), "message_id": mid, "text": (text or "")[:4000], "parse_mode": "Markdown", "link_preview_options": _apercu_tg(text)}
    if keyboard:
        payload["reply_markup"] = keyboard
    ok = await _tg("editMessageText", payload)
    if not ok:
        payload.pop("parse_mode", None)
        ok = await _tg("editMessageText", payload)
    return ok


async def answer_callback(cb_id, text: str = "") -> bool:
    return await _tg("answerCallbackQuery", {"callback_query_id": str(cb_id), "text": text[:180]})


async def _send_telegram_document(chat_id, filename, pdf_bytes, caption: str = "") -> bool:
    if not TELEGRAM_TOKEN:
        return False
    try:
        r = await _poster(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendDocument",
            data={"chat_id": str(chat_id), "caption": (caption or "")[:1000]},
            files={"document": (filename, _octets(pdf_bytes), _mime_for(filename))},
            timeout=45.0,
        )
        if r.status_code != 200:
            logger.error(f"sendDocument {r.status_code}: {r.text[:150]}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"sendDocument erreur: {e}")
        return False


def _btn(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def _kb(rows: list) -> dict:
    return {"inline_keyboard": rows}


def _tg_keyboard(options: list) -> dict:
    """Options [(label, action_id), ...] -> clavier inline Telegram (2 boutons/ligne)."""
    rows, cur = [], []
    for (lbl, aid) in options:
        cur.append(_btn(lbl, aid))
        if len(cur) == 2:
            rows.append(cur); cur = []
    if cur:
        rows.append(cur)
    return _kb(rows)


# ──────────────────────── WhatsApp Cloud API ────────────────────────
# Depuis 2026, qui choisit un nom d'utilisateur WhatsApp peut cacher son numéro. Meta donne à la place
# un identifiant propre à notre entreprise : le code du pays, un point, puis des lettres et chiffres.
_WA_IDENT = re.compile(r"[A-Z]{2}\.[A-Za-z0-9.]{1,140}")


def _wa_vers(adresse) -> dict:
    a = str(adresse)
    return {"recipient": a} if _WA_IDENT.fullmatch(a) else {"to": a}


def wa_expediteur(m: dict, contacts: list) -> tuple[str, str, str]:
    """(compte, adresse de réponse, nom affiché) d'un message reçu. Compte vide si rien ne dit qui écrit.

    Meta cesse de donner le numéro d'une personne qui l'a caché et qui n'a pas écrit depuis 30 jours. On
    relie donc l'identifiant au compte dès qu'on voit les deux : son profil la retrouve ce jour-là."""
    numero, ident = str(m.get("from") or ""), str(m.get("from_user_id") or "")
    c = next((c for c in contacts if (numero and c.get("wa_id") == numero)
              or (ident and c.get("user_id") == ident)), {})
    ident = ident or str(c.get("user_id") or "")
    compte = numero or ident
    if ident:
        try:
            compte = db.comptes_wa.relier(ident, compte)
        except Exception as e:
            logger.warning(f"[wa] identifiant non relié : {e}")
    return compte, numero or compte, (c.get("profile") or {}).get("name") or "utilisateur"


async def wa_send(payload: dict) -> bool:
    if not (WHATSAPP_TOKEN and WHATSAPP_PHONE_ID):
        return False
    try:
        r = await _poster(f"{GRAPH}/{WHATSAPP_PHONE_ID}/messages",
                          headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"}, json=payload, timeout=25.0)
        _suivre_canal("WhatsApp", r)
        if r.status_code != 200:
            logger.error(f"wa {r.status_code}: {r.text[:200]}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"wa send: {e}")
        return False


WA_PAIEMENT = "WhatsApp (paiement)"     # nom de la panne : tant qu'elle dure, Meta ne remet rien
_WA_PAIEMENT = 131042
WA_GRATUITS = 1000              # réponses remises, par mois et par numéro (Meta, depuis le 1er octobre 2026)
_WA_BIENTOT = 800
_WA_GARDE_S = 8 * 86400         # Meta peut renvoyer le même accusé pendant 7 jours
_WA_REMIS = ("delivered", "read")       # conversation ouverte : Meta n'envoie que « lu »


def _wa_neuf(st: dict) -> bool:
    """Vrai la première fois qu'on voit ce message. Son identifiant contient le numéro de la personne :
    on n'en garde qu'une empreinte."""
    return db.cache.prendre("_wa_vu:" + hashlib.sha256(str(st["id"]).encode()).hexdigest()[:24], ttl=_WA_GARDE_S)


def _wa_compter(st: dict) -> None:
    """Compte les réponses remises dans le mois, et prévient avant la fin du quota gratuit. Ne lève
    jamais : un compteur ne doit pas empêcher de traiter un message."""
    prix = st.get("pricing") or {}
    try:
        if prix.get("category") == "general_purpose_ai" and db.cache.prendre("_wa_service_ia", ttl=30 * 86400):
            pannes.dire(_WA_SERVICE_IA)
        if not st.get("id") or prix.get("category", "service") != "service":
            return
        if prix.get("type") == "free_entry_point":
            _wa_neuf(st)        # venu d'une publicité, hors quota : déjà vu, donc jamais compté
            return
        quand = datetime.fromtimestamp(int(st.get("timestamp") or time.time()), COTONOU)
        mois, n = f"{quand:%Y-%m}", 0
        if st.get("status") in _WA_REMIS and _wa_neuf(st):
            db.opp_store.poser_compteur("wa_depuis", int(quand.timestamp()))
            db.opp_store.bump_counter("wa:" + mois)
            n = db.opp_store.get_counters().get("wa:" + mois, 0)
        # Meta facture : le quota est fini, même si notre compte a commencé en cours de mois.
        if (prix.get("billable") is True or n >= WA_GRATUITS) and db.cache.prendre("_wa_epuise:" + mois, ttl=40 * 86400):
            pannes.dire("💬 *WhatsApp : le quota gratuit du mois est épuisé*\nMeta facture maintenant chaque réponse. "
                        "Sans moyen de paiement, il ne la remet plus.\n\n" + _WA_OU_PAYER)
        elif n >= _WA_BIENTOT and db.cache.prendre("_wa_bientot:" + mois, ttl=40 * 86400):
            pannes.dire(f"💬 *WhatsApp : {n} réponses remises ce mois-ci*\nMeta en offre {WA_GRATUITS}. Au-delà, chaque "
                        "réponse est facturée ; sans moyen de paiement, elle n'est plus remise.\n\n" + _WA_OU_PAYER)
    except Exception as e:
        logger.warning(f"[wa] accusé non compté : {e}")


# Conditions de WhatsApp Business, article 4.7, et liste des pays au 15/12/2026, lues le 25/12/2026.
_WA_SERVICE_IA = ("🚨 *Meta classe NexMove parmi les services d'IA*\nSes conditions (article 4.7) n'autorisent ces "
                  "services que dans certains pays, et le Bénin n'est pas dans la liste. WhatsApp peut être coupé.\n\n"
                  "À faire : réponds à Meta que NexMove est un service d'orientation, et rappelle à tes "
                  "utilisateurs que le bot existe aussi sur Telegram.")
_WA_OU_PAYER = ("À vérifier dans Meta Business Suite : Paramètres, Facturation et paiements, Comptes de messagerie.")


def wa_usage() -> dict:
    """Où en est le quota du mois. `depuis` : début du compte, None si Meta n'a encore rien annoncé."""
    c, mois = db.opp_store.get_counters(), f"{datetime.now(COTONOU):%Y-%m}"
    depuis = c.get("wa_depuis")
    return {"mois": mois, "remis": c.get("wa:" + mois, 0), "gratuits": WA_GRATUITS,
            "epuise": bool(db.cache.get("_wa_epuise:" + mois)),
            "depuis": datetime.fromtimestamp(depuis, COTONOU).isoformat() if depuis else None}


def wa_statut(st: dict) -> None:
    """Meta répond 200, puis peut refuser le message : il ne l'annonce qu'ici, par le webhook. Depuis
    le 1er octobre 2026, sans moyen de paiement, il ne remet plus rien au-delà de 1 000 messages par
    mois. Sans cette lecture, le bot serait muet sur WhatsApp et rien ne le dirait."""
    if st.get("status") in _WA_REMIS:
        pannes.noter(WA_PAIEMENT, 200)
    _wa_compter(st)
    if st.get("status") != "failed":
        return
    for e in st.get("errors") or [{}]:
        logger.error(f"wa non remis {e.get('code')}: {e.get('title')}")
        if e.get("code") == _WA_PAIEMENT:
            pannes.noter(WA_PAIEMENT, _WA_PAIEMENT, "Meta ne remet plus nos réponses sur WhatsApp : "
                         "vérifie le moyen de paiement dans le Billing Hub de Meta.")


async def wa_text(to, text: str) -> bool:
    ok = True
    for part in split_message(text, 4000):   # découpe au lieu de tronquer
        ok = await wa_send({"messaging_product": "whatsapp", **_wa_vers(to), "type": "text",
                            "text": {"body": part, "preview_url": True}}) and ok
    return ok


async def wa_menu(to, title: str, options: list) -> bool:
    opts = [(l[:20], a) for (l, a) in options][:10]
    # Corps d'un message interactif WhatsApp : 1024 car. max. Avant : coupé à 1000 (récap amputé).
    # Désormais : le début part en texte normal, la dernière partie porte les boutons.
    head, title = split_head_tail(title or "Menu", 1000)
    if head:
        await wa_text(to, head)
    if len(opts) <= 3:
        inter = {"type": "button", "body": {"text": title},
                 "action": {"buttons": [{"type": "reply", "reply": {"id": a[:200], "title": l}} for (l, a) in opts]}}
    else:
        inter = {"type": "list", "body": {"text": title},
                 "action": {"button": "Choisir", "sections": [{"title": "Options",
                            "rows": [{"id": a[:200], "title": l} for (l, a) in opts]}]}}
    return await wa_send({"messaging_product": "whatsapp", **_wa_vers(to), "type": "interactive", "interactive": inter})


async def wa_modele(to, modele: dict) -> bool:
    """Un message approuvé d'avance par Meta, le seul qui passe après 24 h de silence. Il est facturé."""
    return await wa_send({"messaging_product": "whatsapp", **_wa_vers(to), "type": "template", "template": modele})


async def wa_document(to, filename, data, caption: str = "") -> bool:
    if not (WHATSAPP_TOKEN and WHATSAPP_PHONE_ID):
        return False
    try:
        _mt = _mime_for(filename)
        up = await _poster(f"{GRAPH}/{WHATSAPP_PHONE_ID}/media",
                           headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
                           data={"messaging_product": "whatsapp", "type": _mt},
                           files={"file": (filename, _octets(data), _mt)}, timeout=45.0)
        if up.status_code != 200:
            logger.error(f"wa media {up.status_code}: {up.text[:200]}")
            return False
        media = {"id": up.json().get("id"), "caption": (caption or "")[:900]}
        # Une image n'est pas un « document » pour Meta : elle a son propre type de message.
        genre = "image" if _mt.startswith("image/") else "document"
        if genre == "document":
            media["filename"] = filename
        return await wa_send({"messaging_product": "whatsapp", **_wa_vers(to), "type": genre, genre: media})
    except Exception as e:
        logger.error(f"wa doc: {e}")
        return False


async def wa_get_media(media_id) -> Optional[bytes]:
    if not WHATSAPP_TOKEN:
        return None
    try:
        cli = http()
        meta = await cli.get(f"{GRAPH}/{media_id}",
                             headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"}, timeout=30.0)
        url = meta.json().get("url")
        if not url:
            return None
        return await _telecharger(url, headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"}, timeout=30.0)
    except Exception as e:
        logger.error(f"wa get_media: {e}")
        return None


# ─────────────────────── Messenger (Facebook Page) ───────────────────────
async def fb_send(payload: dict) -> bool:
    if not MESSENGER_TOKEN:
        return False
    try:
        r = await _poster(f"{GRAPH}/me/messages",
                          params={"access_token": MESSENGER_TOKEN}, json=payload, timeout=25.0)
        _suivre_canal("Messenger", r)
        if r.status_code != 200:
            logger.error(f"fb {r.status_code}: {r.text[:200]}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"fb send: {e}")
        return False


async def fb_text(to, text: str) -> bool:
    # Messenger : 2000 car. max par message -> on DÉCOUPE (avant : tronqué à 1900, fin de message perdue).
    ok = True
    for part in split_message(text, 1900):
        ok = await fb_send({"recipient": {"id": str(to)}, "message": {"text": part}}) and ok
    return ok


async def fb_menu(to, text: str, options: list) -> bool:
    qrs = [{"content_type": "text", "title": l[:20], "payload": a[:900]} for (l, a) in options[:13]]
    # Avant : texte coupé à 640 car. -> récap CV amputé (« Ces informations sont-elles correctes » / « Ce »).
    # Désormais : le corps long part en messages normaux, la DERNIÈRE partie porte les boutons.
    head, tail = split_head_tail(text or "Menu", 1900)
    if head:
        await fb_text(to, head)
    return await fb_send({"recipient": {"id": str(to)}, "message": {"text": tail, "quick_replies": qrs}})


async def fb_document(to, filename, data, caption: str = "") -> bool:
    if not MESSENGER_TOKEN:
        return False
    try:
        if caption:
            await fb_text(to, caption)
        r = await _poster(f"{GRAPH}/me/messages", params={"access_token": MESSENGER_TOKEN},
                          data={"recipient": json.dumps({"id": str(to)}),
                                "message": json.dumps({"attachment": {"type": "file", "payload": {"is_reusable": False}}})},
                          files={"filedata": (filename, _octets(data), _mime_for(filename))}, timeout=45.0)
        if r.status_code != 200:
            logger.error(f"fb doc {r.status_code}: {r.text[:200]}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"fb doc: {e}")
        return False
