"""Les journaux du serveur, sans personne dedans.

L'audit du 25/12/2026 y a trouvé le début des messages, les noms lus sur les CV, les noms de fichiers,
l'humeur captée et les numéros de téléphone. Un journal se lit, se copie et se colle dans une conversation
d'aide : rien de tout cela n'a à y être.

Deux gestes. Le code n'écrit plus de contenu (un test lit tous les appels). Et chaque ligne passe par
`propre`, qui rattrape ce que personne n'écrit exprès : l'identifiant ou le jeton cité par une erreur.

Une personne reste suivie d'une ligne à l'autre par un pseudonyme stable, `u:1a2b3c4d`. Pour le retrouver à
partir d'un identifiant connu, sur le serveur :

    docker exec forge-nex-api python -c "import journal; print(journal.pseudo('22901000000'))"
"""
from __future__ import annotations
import hmac
import json
import logging
import os
import re
import secrets
import traceback
from datetime import datetime, timezone

# Avec une clé : un numéro de téléphone se devine en les essayant tous, une empreinte simple ne cache rien.
_CLE = (os.getenv("FORGE_NEX_API_KEY") or secrets.token_hex(16)).encode()


def pseudo(ident) -> str:
    return "u:" + hmac.new(_CLE, str(ident).encode(), "sha256").hexdigest()[:8]


_EXT = r"\.(pdf|docx?|odt|jpe?g|png|webp|heic|ogg|oga|mp3|m4a)\b"
# Chaque motif part d'un début de mot et s'arrête à une longueur : sinon une ligne énorme bloquerait le serveur.
_REGLES = (
    (re.compile(r"(?<!\d)\d{6,20}:[\w-]{25,}"), "[jeton]"),                                     # bot Telegram
    (re.compile(r"(?i)\b((?:access_|verify_)?token|(?:api_?|app_?)?key|app_?id|appname|secret|password)=[^&\s'\"]+"),
     r"\1=[masqué]"),
    (re.compile(r"(?i)\bBearer\s+[\w.~+/-]+=*"), "Bearer [masqué]"),
    (re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}\.[\w.-]{1,190}"), "[e-mail]"),
    (re.compile(r"(['\"])[^'\"\n]{1,400}" + _EXT + r"\1", re.I), r"[fichier].\2"),           # « CV Prénom Nom.pdf »
    (re.compile(r"(?<![^\s/'\"])[^\s/'\"]{1,255}" + _EXT, re.I), r"[fichier].\1"),
    # L'identifiant d'un message WhatsApp contient le numéro de la personne, en base 64.
    (re.compile(r"\bwamid\.[\w+/=-]+"), lambda m: pseudo(m[0])),
    (re.compile(r"\b[A-Z]{2}\.\d{6,}\w*"), lambda m: pseudo(m[0])),                    # WhatsApp sans numéro
    (re.compile(r"(?<![\w.])\d{7,}(?!\w)"), lambda m: pseudo(m[0])),                   # numéro, compte Telegram
)


def propre(texte) -> str:
    texte = str(texte)
    for motif, par in _REGLES:
        texte = motif.sub(par, texte)
    return texte


class Propre(logging.Filter):
    """Posé sur le journal lui-même : la ligne est propre avant d'atteindre la moindre sortie."""
    def filter(self, r: logging.LogRecord) -> bool:
        if r.name == "uvicorn.access" and isinstance(r.args, tuple):     # son format lit les arguments un à un
            r.args = tuple(propre(a) if isinstance(a, str) else a for a in r.args)
        else:
            try:
                r.msg, r.args = propre(r.getMessage()), None
            except (TypeError, ValueError):          # message mal formé : il ne doit pas casser la conversation
                r.msg, r.args = propre(r.msg), None
        if r.exc_info:
            r.exc_text = propre("".join(traceback.format_exception(*r.exc_info)).rstrip())
        return True


class EnJson(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        ligne = {"ts": datetime.now(timezone.utc).isoformat(), "level": r.levelname, "service": "forge-nex-api",
                 "msg": r.getMessage(), "module": r.module}
        if r.exc_text:                       # l'ancien format perdait la trace, donc l'endroit de la panne
            ligne["trace"] = r.exc_text
        return json.dumps(ligne, ensure_ascii=False)


def installer() -> logging.Logger:
    """Une fois par worker. Rend le journal du bot."""
    journal = logging.getLogger("forge-nex")
    if not any(isinstance(f, Propre) for f in journal.filters):
        sortie = logging.StreamHandler()
        sortie.setFormatter(EnJson())
        journal.addHandler(sortie)
        journal.setLevel(logging.INFO)
        for nom in ("forge-nex", "uvicorn.access", "uvicorn.error"):
            logging.getLogger(nom).addFilter(Propre())
        logging.lastResort.addFilter(Propre())       # bibliothèques sans sortie à elles (asyncio, httpx)
    return journal
