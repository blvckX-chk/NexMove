"""L'atelier : les fichiers reçus d'inconnus s'ouvrent dans un processus à part, enfermé et jetable.

Un PDF ou une photo passe par des lecteurs écrits en C (MuPDF, Tesseract, Pillow), où l'on trouve des failles chaque
année. Ouvert dans le bot, un fichier piégé avait sous la main les jetons, la base de tout le monde et le réseau ; un
fichier trop lourd arrêtait le bot pour tous. Ici, il a une copie du fichier, un dossier vide et rien d'autre.

Quatre barrières, de la plus simple à la plus forte :
- aucun secret : l'enfant ne reçoit pas les variables d'environnement du bot ;
- des plafonds de mémoire, de temps et de taille, et la première place si le serveur manque de mémoire ;
- Landlock, le verrou du noyau Linux : ni la base, ni la mémoire du bot, ni (noyau 6.7 et plus) le réseau ;
- une réponse en JSON et en octets, jamais en `pickle`, qui exécuterait ce qu'un enfant compromis y mettrait.

    texte = await a_part(extract_text_pdf, octets)

Le même fichier sert aux deux côtés : importé par le bot, lancé tel quel pour l'enfant.
"""
from __future__ import annotations
import asyncio
import ctypes
import json
import logging
import os
import pickle
import resource
import signal
import struct
import sys
import tempfile

logger = logging.getLogger("forge-nex")

# Espace d'adresses. Mesuré le 27/12/2026 : 320 Mo pour un CV, 920 pour une photo de 59 mégapixels, la plus grande
# qu'on accepte. Un PDF fait d'images plus grandes encore demandait jusqu'à 1,8 Go : il s'arrête ici, pas le serveur.
MEMOIRE_MAX = 1_100 * 1024 * 1024
REPONSE_MAX = 150 * 1024 * 1024        # trente pages en PNG
DELAI_S = 240                          # huit pages à lire, à 25 s au plus chacune, et une marge
_GARDEES = ("PATH", "LANG", "LC_ALL", "TESSDATA_PREFIX", "OMP_THREAD_LIMIT",
            "OCR_LANG", "OCR_MAX_PAGES", "OCR_ZOOM", "OCR_DELAI_S")
_TROP_LOURD = ("Ce fichier est trop lourd ou trop compliqué pour moi. Allège-le, ou envoie seulement les pages utiles, "
               "puis réessaie.")


# ── Le côté du bot ──────────────────────────────────────────────────────────────────────────

_ICI = os.path.abspath(__file__)
_place: dict = {}                      # boucle -> sémaphore : un seul fichier à la fois par worker, sur 2 Go


async def a_part(f, *args, **options):
    """`f(*args, **options)`, une fonction de `documents.py`, dans l'enfant. Lève `Illisible` comme elle."""
    from documents import Illisible
    boucle = asyncio.get_running_loop()
    if boucle not in _place:
        _place.clear()
        _place[boucle] = asyncio.Semaphore(1)
    # Le bot range ses fichiers sous `data/`, un chemin relatif. L'enfant part d'un autre dossier.
    args = tuple([os.path.abspath(p) for p in a] if isinstance(a, list) else a for a in args)  # noqa: ASYNC240 : aucun accès disque
    async with _place[boucle]:
        with (tempfile.TemporaryDirectory(prefix="atelier-", ignore_cleanup_errors=True) as dossier,
              tempfile.TemporaryFile() as entree, tempfile.TemporaryFile() as sortie, tempfile.TemporaryFile() as dit):
            await asyncio.to_thread(_ecrire_demande, entree, (f.__name__, args, options))
            enfant = await asyncio.create_subprocess_exec(
                sys.executable, _ICI, stdin=entree, stdout=sortie, stderr=dit,
                cwd=dossier, env=_env(dossier), start_new_session=True)
            try:
                code = await asyncio.wait_for(enfant.wait(), DELAI_S)
            except asyncio.TimeoutError:
                code = "délai dépassé"
            finally:
                _tuer(enfant)          # Tesseract compris : il vit dans le même groupe
                await enfant.wait()
            dit.seek(0)
            if trace := dit.read(2000).decode("utf-8", "replace").strip():
                logger.warning(f"[atelier] {f.__name__} : {trace[-600:]}")
            if code != 0:
                logger.warning(f"[atelier] {f.__name__} arrêté : {code}")
                raise Illisible(_TROP_LOURD)
            etat, valeur = await asyncio.to_thread(_lire_reponse, sortie)
    if etat == "illisible":
        raise Illisible(valeur)
    if etat != "ok":
        raise RuntimeError(f"{f.__name__} : {valeur}")
    return valeur


def _env(dossier: str) -> dict:
    return {**{k: os.environ[k] for k in _GARDEES if k in os.environ},
            "HOME": dossier, "TMPDIR": dossier, "PYTHONDONTWRITEBYTECODE": "1"}


def _tuer(enfant) -> None:
    try:
        os.killpg(enfant.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _ecrire_demande(ou, demande) -> None:
    pickle.dump(demande, ou, protocol=5)       # du bot vers l'enfant : c'est nous qui l'écrivons
    ou.flush()
    ou.seek(0)


# ── La réponse : un en-tête JSON, puis les octets à la suite ────────────────────────────────

def _emballer(x, blocs: list):
    if isinstance(x, bytes):
        blocs.append(x)
        return {"octets": len(x)}
    if type(x).__name__ == "Allege":
        return {"allege": [_emballer(v, blocs) for v in x]}
    if isinstance(x, tuple):
        return {"tuple": [_emballer(v, blocs) for v in x]}
    if isinstance(x, list):
        return [_emballer(v, blocs) for v in x]
    if x is None or isinstance(x, (str, int, float, bool)):
        return x
    raise TypeError(f"type de réponse inconnu : {type(x).__name__}")


def _deballer(x, corps: bytes, ou: list):
    if isinstance(x, list):
        return [_deballer(v, corps, ou) for v in x]
    if not isinstance(x, dict):
        return x
    (sorte, v), = x.items()
    if sorte == "octets":
        debut, ou[0] = ou[0], ou[0] + int(v)
        return corps[debut:ou[0]]
    if sorte == "allege":
        from documents import Allege
        return Allege(*(_deballer(e, corps, ou) for e in v))
    return tuple(_deballer(e, corps, ou) for e in v)


def _lire_reponse(sortie) -> tuple:
    taille = sortie.seek(0, os.SEEK_END)
    if not 4 <= taille <= REPONSE_MAX:
        return "erreur", f"réponse de {taille} octets"
    sortie.seek(0)
    n, = struct.unpack(">I", sortie.read(4))
    etat, valeur = json.loads(sortie.read(min(n, taille)))
    return str(etat), _deballer(valeur, sortie.read(), [0])


# ── Le côté de l'enfant ─────────────────────────────────────────────────────────────────────

_CREER, _AJOUTER, _APPLIQUER = 444, 445, 446           # les trois appels de Landlock, les mêmes sur x86 et ARM
_EXECUTER, _LIRE, _LISTER = 1 << 0, 1 << 2, 1 << 3
# Tous les droits sur les fichiers, par version du noyau : ce qui n'est pas rendu plus bas est refusé.
_DROITS = {1: (1 << 13) - 1, 2: (1 << 14) - 1, 3: (1 << 15) - 1, 5: (1 << 16) - 1}
_SUR_UN_FICHIER = _EXECUTER | 1 << 1 | _LIRE | 1 << 14
_RESEAU = 0b11                                         # ouvrir un port, se connecter (noyau 6.7)
_DEHORS = 0b11                                         # parler à un autre processus, l'arrêter (noyau 6.12)


def _libc():
    return ctypes.CDLL(None, use_errno=True)


def verrou_du_noyau() -> int:
    """La version de Landlock, 0 si ce noyau ne l'a pas."""
    try:
        return max(0, _libc().syscall(_CREER, None, ctypes.c_size_t(0), 1))
    except Exception:
        return 0


def _enfermer(a_lire: list, a_ecrire: str) -> bool:
    """À partir d'ici, ce processus et ses enfants ne voient plus que ces chemins. Sans retour possible."""
    v, libc = verrou_du_noyau(), _libc()
    if libc.prctl(38, 1, 0, 0, 0) or not v:            # PR_SET_NO_NEW_PRIVS, exigé par Landlock
        return False
    droits = _DROITS[max(k for k in _DROITS if k <= v)]
    regle = struct.pack("Q", droits) + (struct.pack("Q", _RESEAU) if v >= 4 else b"") + (struct.pack("Q", _DEHORS) if v >= 6 else b"")
    fd = libc.syscall(_CREER, regle, ctypes.c_size_t(len(regle)), 0)
    if fd < 0:
        return False
    permis = [(p, _EXECUTER | _LIRE | _LISTER) for p in ("/usr", "/lib", "/lib64", "/bin", "/etc", sys.prefix, sys.base_prefix)]
    permis += [(p, _LIRE) for p in a_lire] + [("/dev/null", _LIRE | 2), ("/dev/urandom", _LIRE), (a_ecrire, droits)]
    for chemin, acces in permis:
        try:
            ici = os.open(chemin, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            continue
        acces &= droits if os.path.isdir(chemin) else droits & _SUR_UN_FICHIER
        rate = libc.syscall(_AJOUTER, fd, 1, struct.pack("=Qi", acces, ici), 0)
        os.close(ici)
        if rate:
            return False
    return libc.syscall(_APPLIQUER, fd, 0) == 0


def _plafonner() -> None:
    for quoi, combien in ((resource.RLIMIT_AS, MEMOIRE_MAX), (resource.RLIMIT_FSIZE, REPONSE_MAX),
                          (resource.RLIMIT_CPU, DELAI_S), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 256)):
        resource.setrlimit(quoi, (combien, combien))
    try:                                               # serveur à court de mémoire : que ce soit l'enfant, pas le bot
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass


def _enfant() -> None:
    sortie = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)                                      # une bibliothèque bavarde n'écrit pas dans la réponse
    nom, args, options = pickle.load(sys.stdin.buffer)  # noqa: S301 : écrit par le bot, avant que le fichier soit ouvert
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    _plafonner()
    import documents                                   # avant d'enfermer : ensuite, `/app` n'existe plus
    chemins = [p for a in args if isinstance(a, list) for p in a]
    if not _enfermer(chemins, os.getcwd()) and verrou_du_noyau():
        raise SystemExit("le verrou du noyau a refusé")
    blocs: list = []
    try:
        reponse = ["ok", _emballer(getattr(documents, nom)(*args, **options), blocs)]
    except documents.Illisible as e:
        reponse, blocs = ["illisible", str(e)], []
    except MemoryError:
        reponse, blocs = ["illisible", _TROP_LOURD], []
    except Exception as e:                             # MuPDF dit « malloc failed » au lieu de lever MemoryError
        blocs = []
        reponse = ["illisible", _TROP_LOURD] if "malloc" in str(e) else ["erreur", f"{type(e).__name__} {e}"[:300]]
    tete = json.dumps(reponse).encode()
    sortie.write(struct.pack(">I", len(tete)) + tete)
    for b in blocs:
        sortie.write(b)
    sortie.close()


if __name__ == "__main__":
    _enfant()
