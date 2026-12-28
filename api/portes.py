"""Qui a le droit d'entrer, combien il peut envoyer, et où le bot accepte d'aller chercher une page.

Rien ici ne connaît une personne, un canal ni la base.

POURQUOI (v4.95, 27/12/2026). Sans clé secrète sur le serveur, tout message se disant de Meta ou de Telegram était cru, y compris
« je suis l'administrateur ». Un message mal signé recevait « bien reçu » et disparaissait. Et l'adresse d'un lien collé était
vérifiée, puis cherchée une seconde fois au moment de s'y connecter : elle pouvait avoir changé entre les deux.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import socket
from dataclasses import dataclass

import httpx
from fastapi import HTTPException


# ── Qui entre ───────────────────────────────────────────────────────────────────────────────

def memes(a: str, b: str) -> bool:
    """Égalité sans indice de temps. En octets : un en-tête accentué faisait lever une erreur 500."""
    return bool(a and b) and hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))


def signe_par_meta(corps: bytes, entete: str, secret: str) -> bool:
    """Meta signe chaque livraison avec la clé secrète de l'app. Sans clé pour le vérifier, la réponse est non."""
    if not secret or not str(entete or "").startswith("sha256="):
        return False
    return memes(hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest(), entete[7:])


def secret_telegram(choisi: str, jeton: str) -> str:
    """Le mot que Telegram répète à chaque livraison. Personne n'en a choisi ? On le tire du jeton du bot, que nous et
    Telegram sommes seuls à connaître. `scripts/nexmove-tunnel.sh` fait le même calcul."""
    return choisi or (hmac.new(jeton.encode(), b"nexmove-webhook", hashlib.sha256).hexdigest() if jeton else "")


# ── Combien il peut envoyer ─────────────────────────────────────────────────────────────────

class PlafondCorps:
    """Refuse un corps trop gros sans le garder en mémoire. FastAPI lit le corps AVANT de vérifier la clé : sur 2 Go, quelques
    envois anonymes de 100 Mo suffisaient. `plafond(scope)` rend le nombre d'octets permis."""
    def __init__(self, app, plafond):
        self.app, self.plafond = app, plafond

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limite, recu = self.plafond(scope), 0
        annonce = dict(scope["headers"]).get(b"content-length", b"0")
        if annonce.isdigit() and int(annonce) > limite:
            await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"connection", b"close")]})
            return await send({"type": "http.response.body", "body": b'{"detail":"Trop lourd."}'})

        async def compte():
            nonlocal recu
            m = await receive()
            recu += len(m.get("body") or b"")
            if recu > limite:                       # taille non annoncée : on s'arrête en route
                raise HTTPException(413, "Trop lourd.")
            return m
        await self.app(scope, compte, send)


# ── Où l'on va chercher ─────────────────────────────────────────────────────────────────────

_PORTS = {80, 443, 8080, 8443}
_REDIRECTIONS = 4
_TLS = None


class AdresseRefusee(Exception):
    """L'adresse ne mène pas à un site public. Le message se dit à la personne."""


@dataclass
class Page:
    statut: int
    type: str
    corps: bytes
    url: str
    complet: bool = True


def adresse_interdite(ip: str) -> bool:
    """Vrai pour tout ce qui n'est pas sur l'Internet public : le serveur lui-même, ses voisins, les réseaux d'opérateur. Une adresse
    peut en cacher une autre (IPv4 écrite en IPv6) : c'est la cachée qu'on juge."""
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return True
    if a.version == 6:
        dedans = a.ipv4_mapped or a.sixtofour or (a.teredo or (None, None))[1]
        if dedans is None and a in ipaddress.ip_network("64:ff9b::/96"):
            dedans = ipaddress.ip_address(int(a) & 0xFFFFFFFF)
        if dedans is not None:
            return adresse_interdite(str(dedans))
    return not a.is_global or a.is_multicast or a.is_reserved


async def adresses_sures(hote: str) -> list:
    """Les adresses de ce nom, IPv4 d'abord. Une seule interdite, et le nom entier est refusé."""
    try:
        infos = await asyncio.wait_for(asyncio.to_thread(socket.getaddrinfo, hote, None), 8)
    except Exception:
        infos = []
    ips = list(dict.fromkeys(i[4][0] for i in infos))
    if not ips or any(adresse_interdite(ip) for ip in ips):
        raise AdresseRefusee("adresse non autorisée")
    return sorted(ips, key=lambda ip: ":" in ip)


async def aller_chercher(url: str, entetes: dict, plafond: int, delai: float = 20.0, types: tuple = ()) -> Page:
    """Lit une adresse donnée par quelqu'un. Chaque redirection est revérifiée.

    On se connecte à l'adresse vérifiée, pas au nom : redemander le nom donnerait à son propriétaire l'occasion d'en répondre une autre.
    Le certificat, lui, est contrôlé pour le nom. `types` : ne lire le corps que si son type contient l'un d'eux."""
    global _TLS
    if _TLS is None:
        _TLS = httpx.create_ssl_context()
    try:
        u = httpx.URL(url)
    except httpx.InvalidURL as e:
        raise AdresseRefusee("url non autorisée") from e
    for _ in range(_REDIRECTIONS + 1):
        if u.scheme not in ("http", "https") or not u.host or u.userinfo or (u.port or 443) not in _PORTS:
            raise AdresseRefusee("url non autorisée")
        nom = u.raw_host.decode("ascii")
        ips = (await adresses_sures(nom.strip("[]")))[:2]
        # Un client par saut, sans connexion gardée : deux sites derrière la même adresse ne doivent rien partager, cookies compris.
        async with httpx.AsyncClient(verify=_TLS, timeout=delai, limits=httpx.Limits(max_keepalive_connections=0)) as client:
            for i, ip in enumerate(ips):
                demande = client.build_request("GET", u.copy_with(host=ip), headers={**entetes, "Host": u.netloc.decode("ascii")},
                                               extensions={"sni_hostname": nom})
                try:
                    r = await client.send(demande, stream=True)
                    break
                except httpx.ConnectError:
                    if i == len(ips) - 1:
                        raise
            try:
                suite = r.headers.get("location")
                if r.status_code in (301, 302, 303, 307, 308) and suite:
                    try:
                        u = u.join(suite)
                    except httpx.InvalidURL as e:
                        raise AdresseRefusee("url non autorisée") from e
                    continue
                page = Page(r.status_code, (r.headers.get("content-type") or "").lower(), b"", str(u))
                if r.status_code >= 300 or (types and not any(t in page.type for t in types)):
                    return page
                page.corps, page.complet = await lire_borne(r, plafond)
                return page
            finally:
                await r.aclose()
    raise AdresseRefusee("trop de redirections")


async def lire_borne(reponse: httpx.Response, plafond: int) -> tuple:
    """(octets, complet ?). S'arrête au plafond au lieu de tout garder en mémoire."""
    morceaux, total = [], 0
    async for m in reponse.aiter_bytes(65536):
        morceaux.append(m)
        total += len(m)
        if total > plafond:
            return b"".join(morceaux)[:plafond], False
    return b"".join(morceaux), True
