"""Persistance NexMove — 3 stores SQLite + singletons.
Extrait de main.py sans changement de comportement (PR-A du plan de refactor).
Base : `data/sessions.db` (mono-fichier, WAL). Toutes les méthodes ouvrent leur
propre connexion (timeout 10s) et la referment ; c'est le pattern historique.
"""
from __future__ import annotations
import os, json, re, sqlite3, hashlib, time, secrets
from datetime import date, datetime, timezone, timedelta
from itertools import islice
from typing import Optional
from urllib.parse import urlparse

import arrivees
import fiches
import pertinence

# Alphabet du code de récupération : sans caractères ambigus (0/O, 1/I/L).
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _new_recovery_code() -> str:
    return "NEX-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(5))


def profile_quality(data: dict) -> int:
    """Score de richesse d'un profil — sert à ne garder QUE la meilleure version enregistrée."""
    d = data or {}
    profil = d.get("profil", d) or {}
    prefs = profil.get("preferences") or {}
    q = 0
    nom = (profil.get("identite") or {}).get("nom") or ""
    if nom and nom not in ("—", "N/A", "NA"):
        q += 2
    q += min(len(profil.get("formation") or []), 3) * 2
    q += min(len(profil.get("experience") or []), 3) * 2
    comp = profil.get("competences") or {}
    q += min(sum(len(v or []) for v in comp.values()), 10)
    q += sum(1 for k in ("objectif", "pays_cibles", "nationalite", "financement", "niveau",
                         "mots_cles", "langues_opportunite", "certifs_langue") if prefs.get(k))
    if profil.get("bilan"):
        q += 2
    return q

DB_PATH = os.getenv("NEXMOVE_DB_PATH", "data/sessions.db")


class SessionManager:
    def __init__(self, path: str = DB_PATH):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE IF NOT EXISTS sessions (user_id TEXT PRIMARY KEY, data TEXT)")
        con.commit(); con.close()

    def get(self, user_id: str) -> Optional[dict]:
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT data FROM sessions WHERE user_id=?", (str(user_id),)).fetchone()
        con.close()
        return json.loads(row[0]) if row else None

    def set(self, user_id: str, session: dict):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("INSERT INTO sessions(user_id, data) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data",
                    (str(user_id), json.dumps(session, ensure_ascii=False)))
        con.commit(); con.close()

    def count(self) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        n = con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        con.close()
        return int(n)

    def list_active(self) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT data FROM sessions").fetchall()
        con.close()
        out = []
        for (d,) in rows:
            try:
                s = json.loads(d)
            except ValueError:
                continue
            if s.get("onboarding_complete"):
                out.append(s)
        return out

    def sources_stats(self) -> list:
        """Attribution marketing : par source (src_...), total d'utilisateurs, onboarding complété, payants."""
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT data FROM sessions").fetchall()
        con.close()
        agg = {}
        for (d,) in rows:
            try:
                s = json.loads(d)
            except ValueError:
                continue
            src = arrivees.separer(s.get("source") or "(direct)")[0]      # « src_site_tg-bj » : même bouton, le pays n'en fait pas une autre source
            a = agg.setdefault(src, {"total": 0, "onboarded": 0, "paid": 0})
            a["total"] += 1
            if s.get("onboarding_complete"):
                a["onboarded"] += 1
            exp = s.get("premium_until")
            if exp and (s.get("premium_tier") or "free") in ("premium", "pro", "vip"):
                try:
                    if datetime.fromisoformat(exp) > datetime.now(timezone.utc):
                        a["paid"] += 1
                except (TypeError, ValueError):
                    continue
        return sorted(({"source": k, **v} for k, v in agg.items()), key=lambda x: -x["total"])

    def list_all(self) -> list:
        """Toutes les sessions (y compris onboarding non terminé) — pour les relances."""
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT data FROM sessions").fetchall()
        con.close()
        out = []
        for (d,) in rows:
            try:
                out.append(json.loads(d))
            except ValueError:
                continue
        return out

    def create_default(self, user_id: str, chat_id: str, username: str) -> dict:
        return {"user_id": str(user_id), "chat_id": str(chat_id), "username": username, "etape": "WELCOME",
                "profil": {}, "historique": [], "cv_parsed": False, "cv_file_id": None,
                "onboarding_complete": False, "created_at": datetime.now(timezone.utc).isoformat()}


class OppStore:
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS offres (
            id TEXT PRIMARY KEY, user_id TEXT, titre TEXT, organisation TEXT, type TEXT,
            url TEXT, pays TEXT, financement TEXT, deadline TEXT, score INTEGER, raison TEXT,
            statut TEXT DEFAULT 'nouvelle', notified INTEGER DEFAULT 0, created_at TEXT)""")
        # Même défaut, même correction — et ici c'est PIRE : ces offres partent en
        # notification, donc sans qu'on les ait demandées. Une annonce close qu'on pousse
        # fait perdre du temps à quelqu'un qui n'avait rien demandé.
        try:
            con.execute("ALTER TABLE offres ADD COLUMN deadline_iso TEXT DEFAULT ''")
        except sqlite3.OperationalError:      # colonne déjà là
            pass
        try:                                  # pour quels critères cette offre a été choisie (v4.91.1)
            con.execute("ALTER TABLE offres ADD COLUMN pour TEXT DEFAULT ''")
        except sqlite3.OperationalError:      # colonne déjà là
            pass
        # Lue pour chaque personne à chaque tournée. Sans index, toute la table était relue à chaque fois.
        con.execute("CREATE INDEX IF NOT EXISTS offres_en_attente ON offres(user_id, notified, score)")
        con.execute("""CREATE TABLE IF NOT EXISTS candidatures (
            id TEXT PRIMARY KEY, user_id TEXT, cible TEXT, deadline TEXT,
            statut TEXT DEFAULT 'en_preparation', created_at TEXT)""")
        for ddl in ("ALTER TABLE candidatures ADD COLUMN deadline_iso TEXT DEFAULT ''",
                    "ALTER TABLE candidatures ADD COLUMN reminders_sent TEXT DEFAULT ''",
                    "ALTER TABLE candidatures ADD COLUMN note TEXT DEFAULT ''",
                    "ALTER TABLE candidatures ADD COLUMN updated_at TEXT DEFAULT ''",
                    "ALTER TABLE candidatures ADD COLUMN url TEXT DEFAULT ''"):
            try:
                con.execute(ddl)
            except sqlite3.OperationalError:      # colonne déjà là
                pass
        con.execute("""CREATE TABLE IF NOT EXISTS sources_offres (
            id TEXT PRIMARY KEY, titre TEXT, url TEXT, resume TEXT, date TEXT, created_at TEXT)""")
        for ddl in ("ALTER TABLE sources_offres ADD COLUMN type TEXT DEFAULT 'bourse'",
                    "ALTER TABLE sources_offres ADD COLUMN scope TEXT DEFAULT 'both'",
                    # 17/12/2026 : l'échéance, calculée UNE FOIS à l'écriture par main.py
                    # (lecteur unique de la v4.44). Vide = pas de date sûre = jamais retirée.
                    "ALTER TABLE sources_offres ADD COLUMN deadline_iso TEXT DEFAULT ''",
                    # 23/12/2026 : ce que les sources OFFICIELLES disent et que l'on jetait.
                    # `eligibles` = codes ISO admis, `niveaux` = licence,master… (vide = inconnu).
                    "ALTER TABLE sources_offres ADD COLUMN officiel INTEGER DEFAULT 0",
                    "ALTER TABLE sources_offres ADD COLUMN national INTEGER DEFAULT 0",
                    "ALTER TABLE sources_offres ADD COLUMN tous_domaines INTEGER DEFAULT 0",
                    "ALTER TABLE sources_offres ADD COLUMN pays TEXT DEFAULT ''",
                    "ALTER TABLE sources_offres ADD COLUMN organisme TEXT DEFAULT ''",
                    "ALTER TABLE sources_offres ADD COLUMN eligibles TEXT DEFAULT ''",
                    "ALTER TABLE sources_offres ADD COLUMN niveaux TEXT DEFAULT ''",
                    # Ce que l'article exige (âge, langue, domaines), en JSON : voir fiches.py. « lue_le » = page déjà ouverte.
                    "ALTER TABLE sources_offres ADD COLUMN conditions TEXT DEFAULT ''",
                    "ALTER TABLE sources_offres ADD COLUMN lue_le TEXT DEFAULT ''",
                    # Ce que l'annonce dit, en bref, pour sa page publique : voir extraits.py. NULL = jamais ouverte, « [] » = rien à en tirer.
                    "ALTER TABLE sources_offres ADD COLUMN extrait TEXT",
                    # 31/12/2026 : « web » = trouvée par la recherche ciblée, sur un site que nous n'avons pas choisi (voir ciblee.py).
                    "ALTER TABLE sources_offres ADD COLUMN origine TEXT DEFAULT ''",
                    # Dernier jour où la source publiait encore cette annonce.
                    "ALTER TABLE sources_offres ADD COLUMN vu_le TEXT DEFAULT ''"):
            try:
                con.execute(ddl)
            except sqlite3.OperationalError:      # colonne déjà là
                pass
        # Liens FUN-MOOC mal collés jusqu'au 24/12/2026. Du pool, on les retire : la collecte ramène
        # les cours encore ouverts, avec le bon lien. Chez les gens, on répare l'adresse.
        con.execute("DELETE FROM sources_offres WHERE url LIKE 'https://www.fun-mooc.frfr/%'")
        con.execute("UPDATE offres SET url=replace(url,'fun-mooc.frfr/','fun-mooc.fr/fr/') "
                    "WHERE url LIKE 'https://www.fun-mooc.frfr/%'")
        con.commit(); con.close()

    # ── L'échéance se calcule à UN SEUL endroit : ici ───────────────────────────────────
    # Treize points d'écriture appellent ce magasin. Les envelopper un par un, c'est
    # garantir qu'on oubliera le quatorzième — et c'est très exactement la famille de
    # défauts qu'on vient de mettre en règle (CLAUDE.md § 3). Le lecteur de dates vit dans
    # main.py et db.py ne peut pas l'importer : on le lui INJECTE au démarrage.
    # Sans lecteur injecté (tests, scripts), l'échéance reste vide — donc rien n'est jamais
    # retiré par erreur.
    def set_echeance_fn(self, fn) -> None:
        self._echeance_fn = fn

    def _echeance(self, it: dict) -> str:
        deja = str((it or {}).get("deadline_iso", "") or "").strip()[:10]
        if deja:
            return deja
        if fin := fiches.lire((it or {}).get("conditions")).get("fin"):
            return fin
        fn = getattr(self, "_echeance_fn", None)
        if not fn:
            return ""
        try:
            return str(fn((it or {}).get("titre", ""),
                          f"{(it or {}).get('resume', '')} {(it or {}).get('deadline', '')}") or "")[:10]
        except Exception:
            return ""

    # ---- sources (pool global de veille) ----
    _FAITS = ("officiel", "national", "tous_domaines", "pays", "organisme", "eligibles", "niveaux", "conditions")
    # Une annonce SANS date limite n'est servie que si sa source la publiait encore récemment.
    # Avant, elle l'était indéfiniment : seul le hasard de la fenêtre de 80 lignes la cachait.
    _JOURS_SANS_DATE = 45
    _OUVERTE = "(deadline_iso>=? OR (deadline_iso='' AND COALESCE(NULLIF(vu_le,''),substr(created_at,1,10))>=?))"

    # Adzuna signe chaque lien : la même annonce arrivait avec une adresse neuve à chaque collecte, et s'ajoutait à chaque fois.
    _ADZUNA = re.compile(r"\badzuna\.[a-z.]+/(?:jobs/)?(?:land/ad|details)/(\d+)")

    @classmethod
    def _cle(cls, url, avant: str = "") -> str:
        m = cls._ADZUNA.search(str(url or ""))
        return hashlib.sha1((avant + (f"adzuna|{m[1]}" if m else str(url or ""))).encode("utf-8", "ignore"), usedforsecurity=False).hexdigest()

    def add_source(self, it) -> bool:
        """Ajoute une annonce. Rend False si on la connaissait (sa présence est alors rafraîchie)."""
        oid = self._cle(it.get("url"))
        # Un site relais montre encore en décembre ce qu'il a publié en septembre : là, la preuve de vie est la parution, pas le passage du jour.
        jour = min(datetime.now(timezone.utc).date(), date.fromisoformat(it.get("vu_le") or "9999-12-31"))
        faits = [it.get(k) or (0 if k in ("officiel", "national", "tous_domaines") else "") for k in self._FAITS]
        con = sqlite3.connect(self._path, timeout=10)
        try:
            deja = con.execute("SELECT vu_le,deadline_iso,pays,titre FROM sources_offres WHERE id=?", (oid,)).fetchone()
            if deja:
                # Écrire à chaque passage coûterait une transaction par annonce et par collecte.
                # Tous les trois jours suffit, sauf si la source a repoussé la clôture.
                # Relue à chaque passage : une date mal comprise à l'entrée se corrige toute seule
                # quand le lecteur de dates s'améliore. Avant, elle restait fausse jusqu'à la purge.
                fin = self._echeance(it)
                # Même règle pour le pays : une annonce rangée sans pays le reçoit dès qu'on sait le lire.
                if ((deja[0] or "") < (jour - timedelta(days=3)).isoformat() or (fin and fin != deja[1])
                        or (it.get("pays") and not deja[2])
                        # Un titre mieux nettoyé corrige l'ancien. Plus court seulement : une source peut aussi en rendre un plus sale.
                        or (it.get("titre") and len(it["titre"]) < len(deja[3] or ""))):
                    titre = min((x for x in (it.get("titre"), deja[3]) if x), key=len, default="")
                    con.execute("UPDATE sources_offres SET vu_le=?, deadline_iso=?, titre=?, resume=COALESCE(NULLIF(resume,''),?), origine=?, "
                                # La fiche d'une page lue la nuit ne s'efface pas quand le flux, lui, n'en donne pas.
                                + ", ".join("conditions=COALESCE(NULLIF(?,''),conditions)" if k == "conditions" else f"{k}=?" for k in self._FAITS) + " WHERE id=?",
                                (jour.isoformat(), fin or deja[1] or "", titre, it.get("resume") or "", it.get("origine") or "", *faits, oid))
                    con.commit()
                return False
            con.execute("INSERT INTO sources_offres(id,titre,url,resume,date,type,scope,deadline_iso,created_at,vu_le,origine,"
                        + ",".join(self._FAITS) + ") VALUES(" + ",".join("?" * (11 + len(self._FAITS))) + ")",
                        (oid, it.get("titre", ""), it.get("url", ""), it.get("resume", ""), it.get("date", ""),
                         it.get("type", "bourse"), it.get("scope", "both"),
                         self._echeance(it), datetime.now(timezone.utc).isoformat(), jour.isoformat(), it.get("origine") or "", *faits))
            con.commit(); return True
        finally:
            con.close()

    def connues(self, urls) -> set:
        """Celles de ces adresses que la base a déjà : inutile de rouvrir leur page, et ce qu'une source en dit vaut mieux que ce qu'on y lirait."""
        cles = {self._cle(u): u for u in urls}
        con = sqlite3.connect(self._path, timeout=10)
        try:
            return {cles[i] for (i,) in con.execute(f"SELECT id FROM sources_offres WHERE id IN ({','.join('?' * len(cles))})", list(cles))}
        finally:
            con.close()

    def trouvees_sur_le_web(self) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            return con.execute("SELECT COUNT(*) FROM sources_offres WHERE origine='web'").fetchone()[0]
        finally:
            con.close()

    def retirer_source(self, url: str) -> bool:
        """Une annonce déposée chez nous qu'on retire : elle ne part plus dans les offres du matin."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            n = con.execute("DELETE FROM sources_offres WHERE id=?", (self._cle(url),)).rowcount
            con.commit()
            return n > 0
        finally:
            con.close()

    def purge_perimees(self, jours: int = 90) -> dict:
        """Supprime ce qui est clos depuis plus de `jours`, ou que sa source ne publie plus depuis autant. Rend le compte par table.

        Pourquoi si tard, et pourquoi pas dès l'échéance : une offre close reste une PREUVE
        utile — elle dit que la source est vivante, et elle sert à mesurer le taux de
        péremption par site. Elle n'est simplement plus SERVIE (voir les lectures ci-dessus).
        La suppression est irréversible, une mauvaise lecture de date ne l'est pas : on laisse
        donc un trimestre entre « on arrête de la montrer » et « on l'efface ».
        """
        limite = (datetime.now(timezone.utc) - timedelta(days=max(1, jours))).date().isoformat()
        con = sqlite3.connect(self._path, timeout=10)
        out = {}
        for table in ("sources_offres", "offres"):
            try:
                cur = con.execute(f"DELETE FROM {table} WHERE deadline_iso!='' AND deadline_iso<?", (limite,))
                out[table] = cur.rowcount or 0
            except Exception:
                out[table] = 0
        # Sans date limite, une annonce cessait d'être servie au bout de 45 jours et restait pour toujours : la base ne faisait que grossir.
        out["sans_date"] = con.execute("DELETE FROM sources_offres WHERE deadline_iso='' AND COALESCE(NULLIF(vu_le,''),substr(created_at,1,10))<?",
                                       (limite,)).rowcount or 0
        out["doublons"] = self._regrouper(con)
        con.commit(); con.close()
        return out

    def relire_cartes(self, lire) -> int:
        """Relit les titres rangés avant qu'on sache lire une carte de site : « … 24 déc. 2026 0 Voir plus ».

        `add_source` ne corrige que ce que la source publie encore. Une annonce retirée de sa page d'accueil gardait son titre et, sans date
        limite connue, restait servie comme ouverte après sa clôture : vingt-deux l'étaient le 30/12/2026. `lire(titre, url)` : `collecte.lire_la_carte`."""
        con, n = sqlite3.connect(self._path, timeout=10), 0
        try:
            for table in ("sources_offres", "offres"):
                for oid, titre, url, fin in con.execute(f"SELECT id,titre,url,deadline_iso FROM {table}").fetchall():
                    propre, lue, _ = lire(titre, url)
                    if propre and (propre != titre or (lue and not fin)):
                        con.execute(f"UPDATE {table} SET titre=?, deadline_iso=COALESCE(NULLIF(deadline_iso,''),?) WHERE id=?", (propre, lue, oid))
                        n += 1
            con.commit()
            return n
        finally:
            con.close()

    def rattraper_les_fins(self) -> int:
        """Ramène à la bonne année les annonces de senjob.com rangées avec un an de trop, et rend leur nombre.

        Ce site écrit ses deux dates côte à côte, « 30 Déc. 2027-01-14 », et nous lisions « 30 décembre 2027 » (voir `dates._ANNEE`, corrigé en v5.9).
        `add_source` ne reprend la date que d'une annonce encore publiée : onze offres closes fin décembre restaient affichées ouvertes pour un an
        (02/01/2027). Une annonce de ce site ne court jamais dix mois. À retirer en 2028 : plus aucune date de ce genre n'entre."""
        con, n = sqlite3.connect(self._path, timeout=10), 0
        try:
            for table in ("sources_offres", "offres"):
                n += con.execute(f"""UPDATE {table} SET deadline_iso=date(deadline_iso,'-1 year') WHERE deadline_iso!='' AND (url LIKE '%://senjob.com/%' OR url LIKE '%.senjob.com/%')
                                     AND julianday(deadline_iso)-julianday(substr(created_at,1,10))>300""").rowcount or 0
            con.commit()
            return n
        finally:
            con.close()

    def relire_les_types(self, lire) -> int:
        """« Stagiaire en développement local », rangé en emploi avant la v5.0 : la rubrique Stages du Togo restait vide avec l'offre en base (31/12/2026).

        Le même jour, une centaine de stages et des recrutements dormaient en « Bourses ». `add_source` ne touche pas au type d'une annonce
        connue. `lire(type, titre, url)` : `collecte.type_dit`, la même règle qu'à l'entrée."""
        con, n = sqlite3.connect(self._path, timeout=10), 0
        try:
            for table in ("sources_offres", "offres"):
                a_changer = [(dit, oid) for oid, genre, titre, url in con.execute(
                    f"SELECT id,type,titre,url FROM {table} WHERE type IN ('emploi','bourse','fellowship')").fetchall()
                             if (dit := lire(genre, titre or "", url or "")) != genre]
                con.executemany(f"UPDATE {table} SET type=? WHERE id=?", a_changer)
                n += len(a_changer)
            con.commit()
            return n
        finally:
            con.close()

    def _regrouper(self, con) -> int:
        """Les copies d'une même annonce Adzuna, écrites avant que `_cle` ne les reconnaisse : une seule reste, la plus récente."""
        vues, copies = set(), []
        for oid, url in con.execute("SELECT id,url FROM sources_offres WHERE url LIKE '%adzuna.%' ORDER BY vu_le DESC, created_at DESC").fetchall():
            if (cle := self._cle(url)) in vues:
                copies.append((oid,))
            else:
                vues.add(cle)
        con.executemany("DELETE FROM sources_offres WHERE id=?", copies)
        # L'identifiant suit la nouvelle règle, une fois les copies parties : la prochaine collecte la reconnaîtra.
        con.executemany("UPDATE sources_offres SET id=? WHERE id=?", [(self._cle(u), i) for i, u in con.execute(
            "SELECT id,url FROM sources_offres WHERE url LIKE '%adzuna.%'").fetchall() if self._cle(u) != i])
        return len(copies)

    def search_sources(self, keywords, limit=10, prefer_scope=None, types=None, en_plus=(), **profil):
        """Les meilleures annonces du pool pour cette personne (classement : pertinence.py).

        `types` : types admis, filtrés AVANT la coupe. `profil` : vises, candidat, langues,
        garde, refuses, transmis tels quels à `pertinence.classe`. `en_plus` : annonces venues d'ailleurs à l'instant, classées avec les nôtres.
        """
        # On ne ressert JAMAIS une offre dont l'échéance est passée. Une échéance vide veut
        # dire « aucune date sûre lue » : on garde tant que la source la publiait récemment.
        auj = datetime.now(timezone.utc).date()
        colonnes = ("titre", "url", "resume", "type", "scope", "deadline_iso", *self._FAITS)
        sql = f"SELECT {','.join(colonnes)} FROM sources_offres WHERE {self._OUVERTE}"
        args = [auj.isoformat(), (auj - timedelta(days=self._JOURS_SANS_DATE)).isoformat()]
        if types:
            sql += f" AND type IN ({','.join('?' * len(types))})"
            args += list(types)
        con = sqlite3.connect(self._path, timeout=10)
        # 12 000 : garde-fou de mémoire, pas un réglage de pertinence. S'il mord un jour, ce sont
        # les annonces privées que leur source ne publie plus qui tombent, pas les officielles.
        rows = con.execute(sql + " ORDER BY officiel DESC, vu_le DESC, created_at DESC LIMIT 12000", args).fetchall()
        con.close()
        offres = [dict(zip(colonnes, r, strict=True)) for r in rows]
        for o in offres:
            o["type"], o["scope"] = o["type"] or "bourse", o["scope"] or "both"
            fiches.completer(o)
        return pertinence.classe([*offres, *en_plus], keywords, limite=limit, prefer_scope=prefer_scope, **profil)

    def offres_ouvertes(self, garde=None) -> list:
        """Les annonces encore servables que `garde` accepte, la plus récente d'abord. Même règle d'ouverture que `search_sources`.

        `garde` passe AVANT la coupe. Jusqu'à la v4.99.5, on prenait 12 000 lignes sans ordre, donc les plus vieilles : passé ce
        nombre, aucune annonce neuve n'atteignait la page publique (production, 29/12/2026 : rien après le 27 novembre)."""
        auj = datetime.now(timezone.utc).date()
        colonnes = ("id", "titre", "url", "resume", "date", "type", "scope", "deadline_iso", "created_at", "officiel", "national", "pays", "organisme", "eligibles", "origine", "conditions")
        con = sqlite3.connect(self._path, timeout=10)
        try:
            lignes = (dict(zip(colonnes, r, strict=True)) for r in con.execute(
                f"SELECT {','.join(colonnes)} FROM sources_offres WHERE {self._OUVERTE} ORDER BY created_at DESC",
                (auj.isoformat(), (auj - timedelta(days=self._JOURS_SANS_DATE)).isoformat())))
            return list(islice((o for o in lignes if garde is None or garde(o)), 12000))
        finally:
            con.close()

    def par_nom(self, mots: list, limite: int = 5) -> list:
        """[(titre, url, échéance)] des annonces datées qui portent TOUS ces mots, deux au moins dans le titre."""
        con = sqlite3.connect(self._path, timeout=10)
        lignes = con.execute("SELECT titre,url,deadline_iso,resume FROM sources_offres WHERE deadline_iso!='' ORDER BY vu_le DESC, created_at DESC").fetchall()
        con.close()
        motifs, out = [re.compile(rf"(?<![a-z0-9]){re.escape(pertinence.plie(m))}") for m in mots], []
        for titre, url, fin, resume in lignes:
            t = pertinence.plie(titre)
            if sum(bool(m.search(t)) for m in motifs) >= 2 and all(m.search(t) or m.search(pertinence.plie(resume)) for m in motifs):
                out.append((titre, url, fin))
        return out[:limite]

    # Les pages à ouvrir : les programmes dont l'article n'est pas dans le flux. Un cours en ligne n'a ni âge ni date à lire.
    def a_lire(self, limite: int = 60, par_site: int = 8) -> list:
        """[(id, titre, url)] des programmes récents, sans fiche, jamais ouverts ; puis ceux dont la fiche date d'une lecture ancienne, une fois par
        semaine au plus. `par_site` : on ne charge pas un petit site."""
        ici, con = datetime.now(timezone.utc), sqlite3.connect(self._path, timeout=10)
        lignes = con.execute("SELECT id,titre,url FROM sources_offres WHERE type IN ('bourse','fellowship','formation','financement','benevolat') AND officiel=0 "
                             "AND (COALESCE(conditions,'')='' AND COALESCE(lue_le,'')='' OR COALESCE(conditions,'')<>'' AND conditions NOT LIKE ? AND COALESCE(lue_le,'')<?) "
                             "AND url NOT LIKE '%fun-mooc%' AND created_at>=? ORDER BY COALESCE(conditions,'')='' DESC, created_at DESC",
                             (f'%"v":{fiches.LECTURE}%', (ici - timedelta(days=7)).date().isoformat(),
                              (ici - timedelta(days=self._JOURS_SANS_DATE)).isoformat())).fetchall()
        con.close()
        par, out = {}, []
        for oid, titre, url in lignes:
            hote = urlparse(url).netloc
            par[hote] = par.get(hote, 0) + 1
            if par[hote] <= par_site and len(out) < limite:
                out.append((oid, titre, url))
        return out

    def ranger_fiche(self, oid: str, conditions: str = "") -> None:
        """La fiche d'une page ouverte, ou seulement le jour où on l'a ouverte : une page muette ne se relit pas chaque nuit."""
        fin = fiches.lire(conditions).get("fin") or ""
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("UPDATE sources_offres SET conditions=COALESCE(NULLIF(?,''),conditions), lue_le=?, deadline_iso=COALESCE(NULLIF(deadline_iso,''),?) WHERE id=?",
                    (conditions, datetime.now(timezone.utc).date().isoformat(), fin, oid))
        con.commit(); con.close()

    # Le site ne connaît que les douze premiers signes d'un identifiant. GLOB, et non substr() : il se sert de l'index.
    def extrait(self, debut: str, version: int) -> Optional[list]:
        """Les rubriques lues sur la page de l'annonce. None : personne ne l'a encore ouverte, ou elle l'a été par une lecture moins bonne."""
        con = sqlite3.connect(self._path, timeout=10)
        r = con.execute("SELECT extrait FROM sources_offres WHERE id GLOB ? LIMIT 1", (debut + "*",)).fetchone()
        con.close()
        lu = json.loads(r[0]) if r and r[0] else None
        return lu["rubriques"] if isinstance(lu, dict) and lu.get("version") == version else None

    def ranger_extrait(self, debut: str, rubriques: list, version: int) -> None:
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("UPDATE sources_offres SET extrait=? WHERE id GLOB ?", (json.dumps({"version": version, "rubriques": rubriques}, ensure_ascii=False), debut + "*"))
        con.commit(); con.close()

    # ---- candidatures (dossiers suivis) ----
    def add_candidature(self, user_id, cible, deadline="", deadline_iso="", url=""):
        """Reprendre un dossier déjà suivi ne lui retire ni sa date ni son lien. Une date qui change remet ses rappels à zéro."""
        oid = hashlib.sha1(f"cand|{user_id}|{cible}".encode("utf-8", "ignore"), usedforsecurity=False).hexdigest()
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""INSERT INTO candidatures(id,user_id,cible,deadline,deadline_iso,statut,created_at,url)
                       VALUES(?,?,?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET
                         reminders_sent=CASE WHEN excluded.deadline_iso NOT IN ('', COALESCE(deadline_iso,'')) THEN '' ELSE reminders_sent END,
                         deadline=CASE WHEN excluded.deadline!='' THEN excluded.deadline ELSE deadline END,
                         deadline_iso=CASE WHEN excluded.deadline_iso!='' THEN excluded.deadline_iso ELSE deadline_iso END,
                         url=CASE WHEN excluded.url!='' THEN excluded.url ELSE url END""",
                    (oid, str(user_id), cible, deadline, deadline_iso, "en_preparation", datetime.now(timezone.utc).isoformat(), url))
        con.commit(); con.close()

    def list_candidatures(self, user_id):
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT cible,deadline,statut FROM candidatures WHERE user_id=? ORDER BY created_at DESC",
                           (str(user_id),)).fetchall()
        con.close()
        return rows

    def update_statut(self, user_id, cible_query, statut) -> int:
        """Met à jour le statut de la/les candidature(s) dont la cible contient `cible_query`.
        Renvoie le nombre de lignes modifiées."""
        con = sqlite3.connect(self._path, timeout=10)
        now = datetime.now(timezone.utc).isoformat()
        con.execute("UPDATE candidatures SET statut=?, updated_at=? WHERE user_id=? AND lower(cible) LIKE ?",
                    (str(statut), now, str(user_id), f"%{str(cible_query).lower()}%"))
        n = con.total_changes
        con.commit(); con.close()
        return int(n)

    def set_note(self, user_id, cible_query, note) -> int:
        """Ajoute/remplace la note libre d'une candidature (ex. « entretien jeudi 14h »).
        Renvoie le nombre de lignes modifiées."""
        con = sqlite3.connect(self._path, timeout=10)
        now = datetime.now(timezone.utc).isoformat()
        con.execute("UPDATE candidatures SET note=?, updated_at=? WHERE user_id=? AND lower(cible) LIKE ?",
                    (str(note)[:500], now, str(user_id), f"%{str(cible_query).lower()}%"))
        n = con.total_changes
        con.commit(); con.close()
        return int(n)

    def list_candidatures_full(self, user_id):
        """Liste enrichie pour le suivi : cible, deadline, statut, note, dates."""
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("""SELECT cible,deadline,statut,note,created_at,updated_at
                              FROM candidatures WHERE user_id=? ORDER BY created_at DESC""",
                           (str(user_id),)).fetchall()
        con.close()
        return rows

    def a_rappeler(self):
        """Les dossiers datés qui ne sont pas encore partis : on ne presse pas quelqu'un qui a déjà envoyé le sien."""
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("""SELECT id,user_id,cible,deadline_iso,reminders_sent,COALESCE(url,'') FROM candidatures
                              WHERE deadline_iso IS NOT NULL AND deadline_iso!='' AND COALESCE(statut,'') IN ('','en_preparation')""").fetchall()
        con.close()
        return rows

    def mark_reminder(self, cand_id, milestone):
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT reminders_sent FROM candidatures WHERE id=?", (cand_id,)).fetchone()
        parts = [p for p in ((row[0] or "").split(",") if row else []) if p]
        if str(milestone) not in parts:
            parts.append(str(milestone))
        con.execute("UPDATE candidatures SET reminders_sent=? WHERE id=?", (",".join(parts), cand_id))
        con.commit(); con.close()

    # ---- offres (par utilisateur, notif digest) ----
    def add(self, user_id, opp, pour: str = "", montree: bool = False) -> bool:
        """Garde une offre pour cette personne. Vrai si elle est nouvelle.

        `pour` : l'empreinte des critères du moment. Qui change de métier ne reçoit plus, le lendemain, les offres de
        l'ancien. `montree` : elle vient de s'afficher, l'envoyer demain matin serait une redite."""
        url = opp.get("url") or opp.get("portail_officiel") or (str(opp.get("titre", "")) + str(opp.get("organisation", "")))
        oid = self._cle(url, f"{user_id}|")
        con = sqlite3.connect(self._path, timeout=10)
        try:
            if con.execute("SELECT 1 FROM offres WHERE id=?", (oid,)).fetchone():
                if montree:
                    con.execute("UPDATE offres SET notified=1 WHERE id=?", (oid,))
                elif pour:                    # encore en attente, et choisie de nouveau : ses critères sont ceux d'aujourd'hui
                    con.execute("UPDATE offres SET pour=?, score=? WHERE id=? AND notified=0",
                                (pour, int(opp.get("score_composite", 0) or 0), oid))
                con.commit(); return False
            con.execute("""INSERT INTO offres(id,user_id,titre,organisation,type,url,pays,financement,deadline,deadline_iso,score,raison,statut,notified,created_at,pour)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (oid, str(user_id), opp.get("titre", ""), opp.get("organisation", ""), opp.get("type", ""),
                         url, opp.get("pays", ""), opp.get("financement", ""), opp.get("deadline", ""),
                         self._echeance(opp),
                         int(opp.get("score_composite", 0) or 0), opp.get("raison", ""), "nouvelle", int(montree),
                         datetime.now(timezone.utc).isoformat(), pour))
            con.commit(); return True
        finally:
            con.close()

    def pending(self, user_id, min_score: int = 60) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        # Jamais de notification sur une offre close : on pousse, la personne n'a rien demandé.
        _auj = datetime.now(timezone.utc)
        # Depuis la v4.81, une offre attend parfois des semaines que la personne revienne sur WhatsApp.
        # Sans date limite connue, au-delà de 30 jours, on ne sait plus si elle est ouverte.
        rows = con.execute("""SELECT id,titre,organisation,type,url,financement,deadline,score,raison,pays,pour
                              FROM offres WHERE user_id=? AND notified=0 AND score>=?
                                AND (deadline_iso>=? OR ((deadline_iso IS NULL OR deadline_iso='') AND created_at>=?))
                              ORDER BY score DESC""",
                           (str(user_id), min_score, _auj.date().isoformat(), (_auj - timedelta(days=30)).isoformat())).fetchall()
        con.close()
        return rows

    def mark_notified(self, ids: list):
        if not ids:
            return
        con = sqlite3.connect(self._path, timeout=10)
        con.executemany("UPDATE offres SET notified=1 WHERE id=?", [(i,) for i in ids])
        con.commit(); con.close()

    def count_pending(self, min_score: int = 60) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        _auj = datetime.now(timezone.utc).date().isoformat()
        n = con.execute("SELECT COUNT(*) FROM offres WHERE notified=0 AND score>=?"
                        " AND (deadline_iso IS NULL OR deadline_iso='' OR deadline_iso>=?)",
                        (min_score, _auj)).fetchone()[0]
        con.close()
        return int(n)

    def user_stats(self, user_id, days: int = 7) -> dict:
        """Total d'offres et nombre ajouté sur les N derniers jours (gamification / preuve sociale)."""
        con = sqlite3.connect(self._path, timeout=10)
        total = con.execute("SELECT COUNT(*) FROM offres WHERE user_id=?", (str(user_id),)).fetchone()[0]
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        recent = con.execute("SELECT COUNT(*) FROM offres WHERE user_id=? AND created_at>=?",
                             (str(user_id), since)).fetchone()[0]
        con.close()
        return {"total": int(total), "recent": int(recent)}

    # ---- feedback appris 👍/👎 ----
    def _ensure_feedback(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS feedback (
            user_id TEXT, signal TEXT, score INTEGER DEFAULT 0, updated_at TEXT,
            PRIMARY KEY(user_id, signal))""")
        con.commit(); con.close()

    def add_feedback(self, user_id, signal, vote):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""INSERT INTO feedback(user_id,signal,score,updated_at) VALUES(?,?,?,?)
                       ON CONFLICT(user_id,signal) DO UPDATE SET score=score+excluded.score, updated_at=excluded.updated_at""",
                    (str(user_id), str(signal), int(vote), datetime.now(timezone.utc).isoformat()))
        con.commit(); con.close()

    def feedback_delta(self, user_id, signal) -> int:
        # Signal appris : +👍/-👎 cumulés → ajustement borné du score (±25).
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT score FROM feedback WHERE user_id=? AND signal=?",
                          (str(user_id), str(signal))).fetchone()
        con.close()
        if not row:
            return 0
        return max(-25, min(25, int(row[0]) * 8))

    def feedback_counts(self) -> tuple:
        """(nb signaux aimés, nb signaux rejetés) — pour le panel /retours admin."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            pos = con.execute("SELECT COUNT(*) FROM feedback WHERE score > 0").fetchone()[0]
            neg = con.execute("SELECT COUNT(*) FROM feedback WHERE score < 0").fetchone()[0]
        except Exception:
            pos = neg = 0
        con.close()
        return int(pos or 0), int(neg or 0)

    # ---- journal des « incompris » (persistant : survit aux redéploiements, v3.89) ----
    def _ensure_misses(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS misses (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, uid TEXT, canal TEXT,
            kind TEXT, etape TEXT, text TEXT)""")
        con.commit(); con.close()

    def add_miss(self, row: dict) -> None:
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("INSERT INTO misses(ts,uid,canal,kind,etape,text) VALUES(?,?,?,?,?,?)",
                    (row.get("ts", ""), row.get("uid", ""), row.get("canal", ""),
                     row.get("kind", ""), row.get("etape", ""), str(row.get("text", ""))[:200]))
        # Rétention bornée : on garde les 2000 derniers.
        con.execute("DELETE FROM misses WHERE id <= (SELECT MAX(id) FROM misses) - 2000")
        con.commit(); con.close()

    def oublier_misses(self, uid: str, depuis: str = "") -> None:
        """Les phrases mal comprises de cette personne, toutes ou à partir de `depuis`."""
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("DELETE FROM misses WHERE uid=? AND ts>=?", (str(uid), depuis))
        con.commit(); con.close()

    def list_misses(self, limit: int = 40) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT ts,uid,canal,kind,etape,text FROM misses ORDER BY id DESC LIMIT ?",
                           (int(limit),)).fetchall()
        con.close()
        # strict=True : les noms viennent du SELECT juste au-dessus. S'ils cessent de
        # correspondre, la colonne en trop disparaissait en silence et le journal mentait.
        return [dict(zip(("ts", "uid", "canal", "kind", "etape", "text"), r, strict=True))
                for r in rows]

    # ---- journal des REGROUPEMENTS entre sources (v4.43) ----
    # Pourquoi ce journal existe, et pourquoi il n'y a pas d'apprentissage automatique
    # derrière : le seuil de recoupement (0,75) a été réglé sur 285 offres relevées un
    # jour donné. C'est honnête, mais c'est un échantillon. Un système qui ajusterait ce
    # seuil tout seul en production dériverait en silence, et quand on s'en apercevrait on
    # ne saurait plus quand ça a commencé — exactement la famille de défauts qu'on passe
    # la semaine à déterrer.
    #
    # On journalise donc les décisions, et c'est le PROPRIÉTAIRE qui tranche. `/recoupements`
    # montre les derniers regroupements avec leur proximité : il voit, il dit ce qui est
    # faux, on re-règle sur des preuves. Semi-automatique, moins impressionnant, et c'est
    # ce qui tient.
    #
    # Aucune donnée personnelle ici : on enregistre des TITRES D'OFFRES PUBLIQUES et des
    # noms de domaines, jamais qui a fait la recherche.
    def _ensure_recoupements(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS recoupements (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, garde TEXT, fusionnes TEXT,
            domaines TEXT, proximite REAL, seuil REAL, n INTEGER)""")
        con.commit(); con.close()

    def add_recoupement(self, row: dict) -> None:
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""INSERT INTO recoupements(ts,garde,fusionnes,domaines,proximite,seuil,n)
                       VALUES(?,?,?,?,?,?,?)""",
                    (row.get("ts", ""), str(row.get("garde", ""))[:140],
                     str(row.get("fusionnes", ""))[:400], str(row.get("domaines", ""))[:200],
                     float(row.get("proximite", 0) or 0), float(row.get("seuil", 0) or 0),
                     int(row.get("n", 0) or 0)))
        # Rétention bornée, comme pour les ratés : on garde les 1000 derniers.
        con.execute("DELETE FROM recoupements WHERE id <= (SELECT MAX(id) FROM recoupements) - 1000")
        con.commit(); con.close()

    def list_recoupements(self, limit: int = 30) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            rows = con.execute("""SELECT ts,garde,fusionnes,domaines,proximite,seuil,n
                                  FROM recoupements ORDER BY id DESC LIMIT ?""",
                               (int(limit),)).fetchall()
        except sqlite3.OperationalError:
            rows = []
        con.close()
        return [dict(zip(("ts", "garde", "fusionnes", "domaines", "proximite", "seuil", "n"),
                         r, strict=True))                      # voir list_misses
                for r in rows]

    def stats_recoupements(self) -> dict:
        """De quoi re-régler le seuil sur des PREUVES : combien de regroupements, et à
        quelle proximité ils se sont faits. Si la plupart se jouent à 0,76, le seuil est
        au bon endroit ; s'ils se jouent tous à 0,95, on peut le descendre sans risque."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            n = con.execute("SELECT COUNT(*) FROM recoupements").fetchone()[0]
            mini = con.execute("SELECT MIN(proximite) FROM recoupements").fetchone()[0]
            moy = con.execute("SELECT AVG(proximite) FROM recoupements").fetchone()[0]
            serres = con.execute("SELECT COUNT(*) FROM recoupements WHERE proximite < seuil + 0.05").fetchone()[0]
        except sqlite3.OperationalError:
            n = serres = 0; mini = moy = None
        con.close()
        return {"total": int(n or 0), "proximite_min": mini, "proximite_moyenne": moy,
                "proches_du_seuil": int(serres or 0)}

    # ---- ce qu'on demande souvent (v5.1) ----
    # Un métier du lexique, un genre, un pays, et un nombre par jour. Ni phrase, ni identifiant : voir ciblee.py. Une demande vieille de
    # deux mois ne dit plus rien de ce qu'on cherche aujourd'hui, elle s'efface.
    def noter_demande(self, demande: tuple) -> None:
        jour = datetime.now(timezone.utc).date()
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("CREATE TABLE IF NOT EXISTS demandes (jour TEXT, metier TEXT, genre TEXT, pays TEXT, n INTEGER NOT NULL, PRIMARY KEY(jour, metier, genre, pays))")
        con.execute("INSERT INTO demandes VALUES(?,?,?,?,1) ON CONFLICT(jour,metier,genre,pays) DO UPDATE SET n=n+1", (jour.isoformat(), *demande))
        con.execute("DELETE FROM demandes WHERE jour<?", ((jour - timedelta(days=60)).isoformat(),))
        con.commit(); con.close()

    def demandes_frequentes(self, jours: int = 30) -> list:
        """[((métier, genre, pays), nombre)], la plus demandée d'abord."""
        depuis = (datetime.now(timezone.utc).date() - timedelta(days=jours)).isoformat()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            return [((m, g, p), n) for m, g, p, n in con.execute(
                "SELECT metier,genre,pays,SUM(n) FROM demandes WHERE jour>=? GROUP BY metier,genre,pays ORDER BY 4 DESC, 1, 2, 3", (depuis,))]
        except sqlite3.OperationalError:      # personne n'a encore cherché
            return []
        finally:
            con.close()

    # ---- compteurs de routage ----
    # En mémoire, ces compteurs mentaient deux fois : uvicorn tourne avec 2 workers, donc
    # chacun ne voyait que la moitié du trafic et `/misses` affichait l'un ou l'autre au
    # hasard ; et tout repartait à zéro à chaque déploiement. Un taux de compréhension qui
    # dépend du worker qui répond ne vaut rien.
    def _ensure_compteurs(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("CREATE TABLE IF NOT EXISTS compteurs (nom TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0)")
        con.commit(); con.close()

    def bump_counter(self, nom: str, n: int = 1) -> None:
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("INSERT INTO compteurs(nom, n) VALUES(?, ?) "
                    "ON CONFLICT(nom) DO UPDATE SET n = n + excluded.n", (str(nom)[:40], int(n)))
        con.commit(); con.close()

    def poser_compteur(self, nom: str, n: int) -> None:
        """Écrit la valeur si le nom est libre, sinon ne touche à rien : la première gagne."""
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("INSERT INTO compteurs(nom, n) VALUES(?, ?) ON CONFLICT(nom) DO NOTHING", (str(nom)[:40], int(n)))
        con.commit(); con.close()

    def get_counters(self) -> dict:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT nom, n FROM compteurs").fetchall()
        con.close()
        return {r[0]: int(r[1]) for r in rows}

    def reset_counters(self, noms=None) -> None:
        con = sqlite3.connect(self._path, timeout=10)
        if noms:
            con.executemany("DELETE FROM compteurs WHERE nom = ?", [(str(x),) for x in noms])
        else:
            con.execute("DELETE FROM compteurs")
        con.commit(); con.close()

    # ---- bannières de la vitrine ----
    #
    # Une file de programmes datés, de pays différents, affichés EN ROTATION sur la
    # vitrine. Chaque programme reste dans la rotation jusqu'à sa date limite, puis en
    # sort seul — c'est la règle « à la une jusqu'à expiration » du Propriétaire
    # (26/11/2026), appliquée à plusieurs programmes à la fois plutôt qu'à un seul.
    #
    # Première version (v4.19) : une seule « vedette » collante. Elle ne pouvait pas
    # répondre à la demande du 27/11 — voir défiler plusieurs pays et annoncer ce qui
    # arrive pour se préparer tôt. D'où la rotation et les entrées « à venir ».
    #
    # Deux états de publication :
    #   - `publiee`   : visible sur la vitrine ;
    #   - `a_valider` : trouvée par le cron, invisible tant qu'un humain n'a pas validé.
    # Pourquoi : le 27/11/2026, les agrégateurs annonçaient la première soumission
    # Campus France au 15 et au 20 novembre, la page officielle disait le 1er décembre.
    # Un cron qui publie ce qu'il lit dans des résultats de recherche aurait affiché ces
    # fausses dates en public.
    #
    # Règle d'or inchangée : rien n'entre sans `fin` (date limite réelle) ni `url`.
    def _ensure_bannieres(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS bannieres (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pays TEXT NOT NULL, titre TEXT NOT NULL, texte TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE, debut TEXT NOT NULL, fin TEXT NOT NULL,
            vedette INTEGER DEFAULT 0, retiree INTEGER DEFAULT 0,
            origine TEXT DEFAULT 'cron', created_at TEXT)""")
        # Colonnes ajoutées en v4.21 — sur une base existante, l'ALTER échoue si elles
        # sont déjà là, ce qui est le cas normal après la première migration.
        for ddl in ("ALTER TABLE bannieres ADD COLUMN ouverture TEXT DEFAULT ''",
                    "ALTER TABLE bannieres ADD COLUMN statut TEXT DEFAULT 'publiee'"):
            try:
                con.execute(ddl)
            except sqlite3.OperationalError:
                pass
        con.commit(); con.close()

    def banniere_add(self, pays: str, titre: str, texte: str, url: str,
                     debut: str, fin: str, origine: str = "cron",
                     ouverture: str = "", statut: str = "publiee") -> int:
        """Ajoute un programme à la file. Renvoie son id, ou 0 si l'URL est déjà connue
        (l'unicité par URL évite qu'un cron empile dix fois le même programme)."""
        if not (pays and titre and texte and url and debut and fin):
            return 0
        if statut not in ("publiee", "a_valider"):
            statut = "a_valider"           # dans le doute, on ne publie pas
        con = sqlite3.connect(self._path, timeout=10)
        try:
            cur = con.execute(
                "INSERT INTO bannieres(pays,titre,texte,url,debut,fin,origine,created_at,"
                "ouverture,statut) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (str(pays)[:60], str(titre)[:200], str(texte)[:400], str(url)[:500],
                 str(debut)[:10], str(fin)[:10], str(origine)[:20],
                 datetime.now(timezone.utc).isoformat(), str(ouverture or "")[:10], statut))
            con.commit()
            return int(cur.lastrowid or 0)
        except sqlite3.IntegrityError:
            return 0
        finally:
            con.close()

    def banniere_liste(self, inclure_retirees: bool = False) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        q = ("SELECT id,pays,titre,texte,url,debut,fin,vedette,retiree,origine,"
             "COALESCE(ouverture,''),COALESCE(statut,'publiee') FROM bannieres")
        if not inclure_retirees:
            q += " WHERE retiree = 0"
        q += " ORDER BY fin ASC"
        rows = con.execute(q).fetchall()
        con.close()
        return [{"id": r[0], "pays": r[1], "titre": r[2], "texte": r[3], "url": r[4],
                 "debut": r[5], "fin": r[6], "vedette": bool(r[7]), "retiree": bool(r[8]),
                 "origine": r[9], "ouverture": r[10], "statut": r[11]} for r in rows]

    @staticmethod
    def _entrelacer(items: list) -> list:
        """Ordonne en évitant deux pays identiques de suite, sans casser la priorité.

        Glouton : à chaque pas, on prend le premier élément restant dont le pays diffère
        du précédent ; s'il n'y en a pas, le premier tout court. La variété est une
        préférence, pas une condition — un bandeau du même pays vaut mieux que rien."""
        out, restants = [], list(items)
        while restants:
            dernier = out[-1]["pays"] if out else None
            idx = next((i for i, r in enumerate(restants) if r["pays"] != dernier), 0)
            out.append(restants.pop(idx))
        return out

    def banniere_actives(self, aujourdhui: str, limite: int = 6,
                         horizon_jours: int = 60) -> list:
        """Les programmes à faire défiler aujourd'hui, dans l'ordre d'affichage.

        D'abord les programmes OUVERTS, échéance la plus proche en tête ; puis ceux À
        VENIR dans les `horizon_jours`, ouverture la plus proche en tête. Pays alternés.
        Seuls les programmes `publiee` sortent d'ici : un programme à valider n'est
        jamais public, quel que soit le chemin qui l'a fait entrer."""
        try:
            j = datetime.fromisoformat(str(aujourdhui)[:10]).date()
        except Exception:
            return []
        horizon = (j + timedelta(days=int(horizon_jours))).isoformat()
        hui = j.isoformat()
        out_ouverts, out_venir = [], []
        for b in self.banniere_liste():
            if b["statut"] != "publiee" or b["fin"] < hui or b["debut"] > hui:
                continue
            ouv = b["ouverture"]
            if ouv and ouv > hui:
                if ouv <= horizon:
                    out_venir.append({**b, "etat": "bientot"})
            else:
                out_ouverts.append({**b, "etat": "ouvert"})
        out_ouverts.sort(key=lambda b: b["fin"])
        out_venir.sort(key=lambda b: b["ouverture"])
        return self._entrelacer(out_ouverts + out_venir)[:max(1, int(limite))]

    def banniere_vedette(self, aujourdhui: str) -> dict:
        """Compatibilité : le premier programme de la rotation, ou {}."""
        a = self.banniere_actives(aujourdhui, limite=1)
        return a[0] if a else {}

    def banniere_valider(self, bid: int) -> bool:
        """Rend public un programme trouvé par le cron. Geste humain obligatoire."""
        con = sqlite3.connect(self._path, timeout=10)
        cur = con.execute("UPDATE bannieres SET statut = 'publiee' "
                          "WHERE id = ? AND retiree = 0", (int(bid),))
        con.commit(); con.close()
        return bool(cur.rowcount)

    def banniere_retirer(self, bid: int) -> bool:
        """Retire sans supprimer : on garde la trace de ce qui a été affiché publiquement."""
        con = sqlite3.connect(self._path, timeout=10)
        cur = con.execute("UPDATE bannieres SET retiree = 1, vedette = 0 WHERE id = ?", (int(bid),))
        con.commit(); con.close()
        return bool(cur.rowcount)

    def banniere_pays_en_file(self, aujourdhui: str) -> list:
        """Les pays déjà présents dans la file (publiés OU en attente) et non expirés —
        pour que le cron cherche AILLEURS plutôt que d'empiler le même pays, et ne
        repropose pas un pays qui attend déjà une validation."""
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT DISTINCT pays FROM bannieres "
                           "WHERE retiree = 0 AND fin >= ?", (aujourdhui,)).fetchall()
        con.close()
        return [r[0] for r in rows if r[0]]

    def banniere_purge(self, avant: str) -> int:
        """Marque retirées les bannières expirées (hygiène, pas affichage : l'expiration
        est déjà gérée par la fenêtre)."""
        con = sqlite3.connect(self._path, timeout=10)
        cur = con.execute("UPDATE bannieres SET retiree = 1, vedette = 0 "
                          "WHERE retiree = 0 AND fin < ?", (str(avant)[:10],))
        con.commit(); con.close()
        return int(cur.rowcount or 0)

    # ---- journal /contact ----
    def _ensure_contacts(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, username TEXT,
            message TEXT, forwarded INTEGER DEFAULT 0, created_at TEXT)""")
        con.commit(); con.close()

    def add_contact(self, user_id, username, message, forwarded: bool) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        cur = con.execute("INSERT INTO contacts(user_id,username,message,forwarded,created_at) VALUES(?,?,?,?,?)",
                          (str(user_id), str(username or ""), str(message or "")[:4000],
                           1 if forwarded else 0, datetime.now(timezone.utc).isoformat()))
        cid = cur.lastrowid
        con.commit(); con.close()
        return int(cid or 0)

    def list_contacts(self, limit: int = 20) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("""SELECT id, user_id, username, message, forwarded, created_at
                              FROM contacts ORDER BY id DESC LIMIT ?""", (int(limit),)).fetchall()
        con.close()
        return rows

    def _ensure_broadcasts(self):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS broadcasts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id TEXT, filtres TEXT,
            message TEXT, cibles INTEGER DEFAULT 0, envoyes INTEGER DEFAULT 0,
            echecs INTEGER DEFAULT 0, created_at TEXT)""")
        con.commit(); con.close()

    def add_broadcast(self, admin_id, filtres: str, message: str, cibles: int, envoyes: int, echecs: int) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        cur = con.execute(
            "INSERT INTO broadcasts(admin_id,filtres,message,cibles,envoyes,echecs,created_at) VALUES(?,?,?,?,?,?,?)",
            (str(admin_id or ""), str(filtres or "")[:400], str(message or "")[:2000],
             int(cibles), int(envoyes), int(echecs), datetime.now(timezone.utc).isoformat()))
        bid = cur.lastrowid
        con.commit(); con.close()
        return int(bid or 0)

    def list_broadcasts(self, limit: int = 15) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("""SELECT id, admin_id, filtres, message, cibles, envoyes, echecs, created_at
                              FROM broadcasts ORDER BY id DESC LIMIT ?""", (int(limit),)).fetchall()
        con.close()
        return rows


VERSIONS_GARDEES = 5


class ProfileStore:
    """Persistance des profils par IDENTIFIANT (code de récupération).
    - Chaque utilisateur reçoit un code stable (NEX-XXXXX) à la 1re sauvegarde.
    - Chaque sauvegarde archive une VERSION ; on ne restaure que la MEILLEURE (plus riche),
      pour « garder les meilleures données » même si l'utilisateur change de canal/appareil.
    """
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS profiles (
            code TEXT PRIMARY KEY, user_id TEXT, data TEXT, quality INTEGER DEFAULT 0,
            version INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT)""")
        con.execute("CREATE TABLE IF NOT EXISTS profile_user_map (user_id TEXT PRIMARY KEY, code TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS profile_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, user_id TEXT,
            data TEXT, quality INTEGER DEFAULT 0, created_at TEXT)""")
        con.execute("CREATE INDEX IF NOT EXISTS i_profile_versions ON profile_versions(code, id)")
        # Jusqu'à la v4.97, chaque enregistrement ajoutait une copie entière de la session, sans fin.
        con.execute("""DELETE FROM profile_versions WHERE id IN (SELECT id FROM (
            SELECT id, ROW_NUMBER() OVER (PARTITION BY code ORDER BY id DESC) AS rang FROM profile_versions) WHERE rang > ?)""",
                    (VERSIONS_GARDEES,))
        con.commit(); con.close()

    def code_for(self, user_id: str) -> Optional[str]:
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT code FROM profile_user_map WHERE user_id=?", (str(user_id),)).fetchone()
        con.close()
        return row[0] if row else None

    def _fresh_code(self, con) -> str:
        for _ in range(8):
            code = _new_recovery_code()
            if not con.execute("SELECT 1 FROM profiles WHERE code=?", (code,)).fetchone():
                return code
        return _new_recovery_code() + secrets.choice(_CODE_ALPHABET)

    def save(self, user_id: str, data: dict) -> str:
        """Enregistre une version du profil et renvoie le code de récupération (créé si besoin).
        La ligne `profiles` conserve la MEILLEURE version (quality maximale)."""
        now = datetime.now(timezone.utc).isoformat()
        q = profile_quality(data)
        payload = json.dumps(data, ensure_ascii=False)
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT code FROM profile_user_map WHERE user_id=?", (str(user_id),)).fetchone()
            code = row[0] if row else self._fresh_code(con)
            if not row:
                con.execute("INSERT OR REPLACE INTO profile_user_map(user_id,code) VALUES(?,?)", (str(user_id), code))
            # Historique, borné : la plus riche est déjà dans `profiles`, celles-ci ne servent qu'à réparer.
            con.execute("INSERT INTO profile_versions(code,user_id,data,quality,created_at) VALUES(?,?,?,?,?)",
                        (code, str(user_id), payload, q, now))
            con.execute("""DELETE FROM profile_versions WHERE code=? AND id NOT IN (
                SELECT id FROM profile_versions WHERE code=? ORDER BY id DESC LIMIT ?)""", (code, code, VERSIONS_GARDEES))
            # Ligne principale : on ne remplace que si la nouvelle version est AU MOINS aussi riche.
            cur = con.execute("SELECT quality, version FROM profiles WHERE code=?", (code,)).fetchone()
            if cur is None:
                con.execute("INSERT INTO profiles(code,user_id,data,quality,version,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                            (code, str(user_id), payload, q, 1, now, now))
            elif q >= int(cur[0] or 0):
                con.execute("UPDATE profiles SET user_id=?, data=?, quality=?, version=?, updated_at=? WHERE code=?",
                            (str(user_id), payload, q, int(cur[1] or 1) + 1, now, code))
            con.commit()
            return code
        finally:
            con.close()

    def oublier(self, user_id: str, data: dict) -> int:
        """Remplace la copie par `data` et jette les anciennes versions, même plus riches : `best` rendrait ce que la personne vient de
        faire oublier. Rend le nombre d'autres comptes reliés au même code (WhatsApp et Telegram, par exemple)."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT code FROM profile_user_map WHERE user_id=?", (str(user_id),)).fetchone()
            if not row:
                return 0
            con.execute("DELETE FROM profile_versions WHERE code=?", row)
            con.execute("UPDATE profiles SET data=?, quality=?, version=version+1, updated_at=? WHERE code=?",
                        (json.dumps(data, ensure_ascii=False), profile_quality(data), datetime.now(timezone.utc).isoformat(), row[0]))
            con.commit()
            return con.execute("SELECT COUNT(*) FROM profile_user_map WHERE code=? AND user_id<>?", (row[0], str(user_id))).fetchone()[0]
        finally:
            con.close()

    def relies(self, user_id: str) -> int:
        """Le nombre d'autres comptes qui partagent son code : ils gardent leur copie du profil."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            return con.execute("SELECT COUNT(*) FROM profile_user_map WHERE user_id<>? AND code=(SELECT code FROM profile_user_map WHERE user_id=?)",
                               (str(user_id), str(user_id))).fetchone()[0]
        finally:
            con.close()

    def best(self, code: str) -> Optional[dict]:
        """Meilleure version connue pour ce code (profiles = déjà la max ; repli sur l'historique)."""
        code = (code or "").strip().upper()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT data, quality FROM profiles WHERE code=?", (code,)).fetchone()
            best_data, best_q = (json.loads(row[0]), int(row[1] or 0)) if row else (None, -1)
            vrow = con.execute("SELECT data, quality FROM profile_versions WHERE code=? ORDER BY quality DESC LIMIT 1", (code,)).fetchone()
            if vrow and int(vrow[1] or 0) > best_q:
                best_data = json.loads(vrow[0])
            return best_data
        finally:
            con.close()

    def restore(self, code: str, new_user_id: str) -> Optional[dict]:
        """Restaure le meilleur profil du code sur un nouvel utilisateur (portage inter-canaux)."""
        data = self.best(code)
        if data is None:
            return None
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("INSERT OR REPLACE INTO profile_user_map(user_id,code) VALUES(?,?)",
                    (str(new_user_id), (code or "").strip().upper()))
        con.commit(); con.close()
        return data


class UsageStore:
    """Compteurs d'usage par jour et par fonctionnalité — support des quotas gratuits.
    (L'admin n'est jamais compté : la vérification se fait côté appelant.)"""
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS usage (
            user_id TEXT, day TEXT, feature TEXT, count INTEGER DEFAULT 0,
            PRIMARY KEY(user_id, day, feature))""")
        con.commit(); con.close()

    @staticmethod
    def _today() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def count(self, user_id: str, feature: str, day: Optional[str] = None) -> int:
        day = day or self._today()
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT count FROM usage WHERE user_id=? AND day=? AND feature=?",
                          (str(user_id), day, str(feature))).fetchone()
        con.close()
        return int(row[0]) if row else 0

    def bump(self, user_id: str, feature: str, day: Optional[str] = None) -> int:
        """Incrémente et renvoie le nouveau compteur du jour."""
        day = day or self._today()
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("""INSERT INTO usage(user_id,day,feature,count) VALUES(?,?,?,1)
                       ON CONFLICT(user_id,day,feature) DO UPDATE SET count=count+1""",
                    (str(user_id), day, str(feature)))
        n = con.execute("SELECT count FROM usage WHERE user_id=? AND day=? AND feature=?",
                       (str(user_id), day, str(feature))).fetchone()[0]
        con.commit(); con.close()
        return int(n)


class PremiumStore:
    """Codes d'abonnement premium : générés en lots (vendus sur Chariow), activés via /premium.
    Un code = un tier (premium/pro/vip) + une durée en jours ; usage unique."""
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS premium_codes (
            code TEXT PRIMARY KEY, tier TEXT, days INTEGER, batch TEXT,
            status TEXT DEFAULT 'unused', used_by TEXT, used_at TEXT, created_at TEXT)""")
        con.commit(); con.close()

    def _fresh_code(self, con) -> str:
        for _ in range(10):
            code = "PRM-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
            if not con.execute("SELECT 1 FROM premium_codes WHERE code=?", (code,)).fetchone():
                return code
        return "PRM-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(10))

    def create_codes(self, tier: str, days: int, count: int, batch: str = "") -> list:
        now = datetime.now(timezone.utc).isoformat()
        out = []
        con = sqlite3.connect(self._path, timeout=10)
        try:
            for _ in range(max(1, int(count))):
                code = self._fresh_code(con)
                con.execute("INSERT INTO premium_codes(code,tier,days,batch,status,created_at) VALUES(?,?,?,?, 'unused', ?)",
                            (code, tier, int(days), batch or now[:10], now))
                out.append(code)
            con.commit()
        finally:
            con.close()
        return out

    def info(self, code: str) -> Optional[dict]:
        code = (code or "").strip().upper()
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT code,tier,days,status,used_by,used_at FROM premium_codes WHERE code=?", (code,)).fetchone()
        con.close()
        if not row:
            return None
        return {"code": row[0], "tier": row[1], "days": int(row[2] or 0), "status": row[3],
                "used_by": row[4], "used_at": row[5]}

    def redeem(self, code: str, user_id: str) -> dict:
        """Consomme un code (usage unique). Renvoie {ok, tier, days} ou {ok:False, reason}."""
        code = (code or "").strip().upper()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT tier,days,status FROM premium_codes WHERE code=?", (code,)).fetchone()
            if not row:
                return {"ok": False, "reason": "introuvable"}
            if row[2] == "used":
                return {"ok": False, "reason": "déjà utilisé"}
            con.execute("UPDATE premium_codes SET status='used', used_by=?, used_at=? WHERE code=? AND status='unused'",
                        (str(user_id), datetime.now(timezone.utc).isoformat(), code))
            if con.total_changes == 0:      # course : consommé entre-temps
                return {"ok": False, "reason": "déjà utilisé"}
            con.commit()
            return {"ok": True, "tier": row[0], "days": int(row[1] or 0)}
        finally:
            con.close()

    def stats(self) -> dict:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT status, COUNT(*) FROM premium_codes GROUP BY status").fetchall()
        con.close()
        return {s: int(n) for s, n in rows}

    def list_codes(self, status: Optional[str] = None, limit: int = 100) -> list:
        """Liste les codes (optionnellement filtrés par statut 'used'/'unused'),
        les plus récents d'abord. Renvoie des dicts {code,tier,days,status,used_by,used_at,created_at,batch}."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            q = ("SELECT code,tier,days,status,used_by,used_at,created_at,batch "
                 "FROM premium_codes")
            args: list = []
            if status in ("used", "unused"):
                q += " WHERE status=?"
                args.append(status)
            q += " ORDER BY created_at DESC LIMIT ?"
            args.append(int(limit))
            rows = con.execute(q, args).fetchall()
        finally:
            con.close()
        return [{"code": r[0], "tier": r[1], "days": int(r[2] or 0), "status": r[3],
                 "used_by": r[4], "used_at": r[5], "created_at": r[6], "batch": r[7]} for r in rows]

    def statuses(self, codes: list) -> dict:
        """Statut de codes PRÉCIS (cross-check d'une liste collée) : {CODE: 'unused'|'used'|'unknown'}."""
        norm = [c.strip().upper() for c in (codes or []) if c and c.strip()]
        if not norm:
            return {}
        out = {c: "unknown" for c in norm}
        con = sqlite3.connect(self._path, timeout=10)
        try:
            qmarks = ",".join("?" * len(norm))
            rows = con.execute(f"SELECT code,status FROM premium_codes WHERE code IN ({qmarks})", norm).fetchall()
            for code, st in rows:
                out[str(code).upper()] = st
        finally:
            con.close()
        return out


class CreditStore:
    """Codes de crédits FONGIBLES : chaque code = N crédits utilisables sur n'importe quelle action.
    Usage unique. Vendus sur Chariow, activés via /credits <code>. (Monétisation flexible sans abonnement.)"""
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS credit_codes (
            code TEXT PRIMARY KEY, credits INTEGER, batch TEXT,
            status TEXT DEFAULT 'unused', used_by TEXT, used_at TEXT, created_at TEXT)""")
        con.commit(); con.close()

    def _fresh_code(self, con) -> str:
        for _ in range(10):
            code = "CRD-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
            if not con.execute("SELECT 1 FROM credit_codes WHERE code=?", (code,)).fetchone():
                return code
        return "CRD-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(10))

    def create_codes(self, credits: int, count: int, batch: str = "") -> list:
        now = datetime.now(timezone.utc).isoformat()
        out = []
        con = sqlite3.connect(self._path, timeout=10)
        try:
            for _ in range(max(1, int(count))):
                code = self._fresh_code(con)
                con.execute("INSERT INTO credit_codes(code,credits,batch,status,created_at) VALUES(?,?,?, 'unused', ?)",
                            (code, int(credits), batch or now[:10], now))
                out.append(code)
            con.commit()
        finally:
            con.close()
        return out

    def redeem(self, code: str, user_id: str) -> dict:
        """Consomme un code (usage unique). Renvoie {ok, credits} ou {ok:False, reason}."""
        code = (code or "").strip().upper()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT credits,status FROM credit_codes WHERE code=?", (code,)).fetchone()
            if not row:
                return {"ok": False, "reason": "introuvable"}
            if row[1] == "used":
                return {"ok": False, "reason": "déjà utilisé"}
            con.execute("UPDATE credit_codes SET status='used', used_by=?, used_at=? WHERE code=? AND status='unused'",
                        (str(user_id), datetime.now(timezone.utc).isoformat(), code))
            if con.total_changes == 0:
                return {"ok": False, "reason": "déjà utilisé"}
            con.commit()
            return {"ok": True, "credits": int(row[0] or 0)}
        finally:
            con.close()

    def stats(self) -> dict:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT status, COUNT(*) FROM credit_codes GROUP BY status").fetchall()
        con.close()
        return {s: int(n) for s, n in rows}


class ReferralStore:
    """Parrainage : un code stable par utilisateur ; chaque filleul n'est parrainé qu'une fois."""
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("CREATE TABLE IF NOT EXISTS referral_codes (user_id TEXT PRIMARY KEY, code TEXT UNIQUE)")
        con.execute("""CREATE TABLE IF NOT EXISTS referrals (
            referred_user TEXT PRIMARY KEY, referrer_user TEXT, status TEXT DEFAULT 'pending', created_at TEXT)""")
        con.commit(); con.close()

    def code_for(self, user_id: str) -> str:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT code FROM referral_codes WHERE user_id=?", (str(user_id),)).fetchone()
            if row:
                return row[0]
            for _ in range(10):
                code = "P" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
                if not con.execute("SELECT 1 FROM referral_codes WHERE code=?", (code,)).fetchone():
                    con.execute("INSERT INTO referral_codes(user_id,code) VALUES(?,?)", (str(user_id), code))
                    con.commit(); return code
            code = "P" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
            con.execute("INSERT INTO referral_codes(user_id,code) VALUES(?,?)", (str(user_id), code))
            con.commit(); return code
        finally:
            con.close()

    def user_by_code(self, code: str) -> Optional[str]:
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT user_id FROM referral_codes WHERE code=?", ((code or "").strip(),)).fetchone()
        con.close()
        return row[0] if row else None

    def attribute(self, referred_user: str, referrer_user: str) -> bool:
        """Enregistre un filleul (une seule fois, jamais soi-même). True si nouvellement enregistré."""
        if not referrer_user or str(referred_user) == str(referrer_user):
            return False
        con = sqlite3.connect(self._path, timeout=10)
        try:
            if con.execute("SELECT 1 FROM referrals WHERE referred_user=?", (str(referred_user),)).fetchone():
                return False
            con.execute("INSERT INTO referrals(referred_user,referrer_user,status,created_at) VALUES(?,?, 'pending', ?)",
                        (str(referred_user), str(referrer_user), datetime.now(timezone.utc).isoformat()))
            con.commit(); return True
        finally:
            con.close()

    def mark_completed(self, referred_user: str) -> Optional[str]:
        """Marque le filleul comme complété (onboarding fini). Renvoie le parrain SI transition réussie."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT referrer_user, status FROM referrals WHERE referred_user=?",
                             (str(referred_user),)).fetchone()
            if not row or row[1] == "completed":
                return None
            con.execute("UPDATE referrals SET status='completed' WHERE referred_user=? AND status!='completed'",
                        (str(referred_user),))
            con.commit()
            return row[0] if con.total_changes else None
        finally:
            con.close()

    def count_completed(self, referrer_user: str) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        n = con.execute("SELECT COUNT(*) FROM referrals WHERE referrer_user=? AND status='completed'",
                       (str(referrer_user),)).fetchone()[0]
        con.close()
        return int(n)


class Cache:
    """Cache TTL sur SQLite (utilisé pour Tavily 6 h et embeddings 7 j)."""
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT, expires REAL)")
        con.commit(); con.close()

    def get(self, key):
        con = sqlite3.connect(self._path, timeout=10)
        row = con.execute("SELECT v,expires FROM cache WHERE k=?", (key,)).fetchone()
        con.close()
        if row and row[1] > time.time():
            try:
                return json.loads(row[0])
            except Exception:
                return None
        return None

    def set(self, key, value, ttl: int = 21600):
        con = sqlite3.connect(self._path, timeout=10)
        con.execute("INSERT INTO cache(k,v,expires) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v, expires=excluded.expires",
                    (key, json.dumps(value, ensure_ascii=False), time.time() + ttl))
        con.commit(); con.close()

    def ajouter(self, key, n: float, ttl: int) -> float:
        """Ajoute `n` à un compteur et rend le nouveau total. Une seule instruction, pour que deux workers ne s'effacent pas l'un l'autre."""
        maintenant = time.time()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            con.execute("INSERT INTO cache(k,v,expires) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET "
                        "v=CASE WHEN cache.expires>? THEN CAST(cache.v AS REAL) ELSE 0 END + excluded.v, expires=excluded.expires",
                        (key, float(n), maintenant + ttl, maintenant))
            total = con.execute("SELECT CAST(v AS REAL) FROM cache WHERE k=?", (key,)).fetchone()[0]
            con.commit()
            return total
        finally:
            con.close()

    def prendre(self, key, ttl: int) -> bool:
        """Réserve `key` et dit si c'est NOUS qui l'avons eue. Vrai pour un seul worker.

        `get` puis `set` sont deux instructions : deux workers qui démarrent ensemble lisent
        tous deux « absent » avant que l'un écrive, et tous deux agissent. Le 23/12/2026,
        l'admin a reçu deux fois « NexMove en ligne ». Ici, une seule instruction : c'est
        SQLite qui départage, pas l'ordre d'arrivée."""
        maintenant = time.time()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            cur = con.execute("INSERT INTO cache(k,v,expires) VALUES(?,'1',?) ON CONFLICT(k) DO UPDATE "
                              "SET v='1', expires=excluded.expires WHERE cache.expires<=?",
                              (key, maintenant + ttl, maintenant))
            con.commit()
            return cur.rowcount == 1
        finally:
            con.close()

    def purger(self) -> None:
        """Retire les entrées expirées. Elles ne servaient plus à rien et restaient pour toujours."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            con.execute("DELETE FROM cache WHERE expires<=?", (time.time(),))
            con.commit()
        finally:
            con.close()

    def cles(self, prefixe: str) -> list:
        """Les clés vivantes qui commencent par `prefixe`."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            return [k for (k,) in con.execute(
                "SELECT k FROM cache WHERE substr(k, 1, ?)=? AND expires>? ORDER BY k",
                (len(prefixe), prefixe, time.time()))]
        finally:
            con.close()

    def rendre(self, key) -> bool:
        """Libère `key`. Vrai pour celui qui l'a effectivement libérée, donc pour un seul worker."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            cur = con.execute("DELETE FROM cache WHERE k=?", (key,))
            con.commit()
            return cur.rowcount == 1
        finally:
            con.close()


class ComptesWhatsApp:
    """Relie l'identifiant que WhatsApp donne à une personne au compte qu'elle a déjà chez nous."""
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("CREATE TABLE IF NOT EXISTS comptes_wa (ident TEXT PRIMARY KEY, user_id TEXT NOT NULL)")
        con.commit(); con.close()

    def relier(self, ident: str, compte: str) -> str:
        """Rend le compte de cet identifiant. Le premier relié gagne : il porte le profil."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            lu = con.execute("SELECT user_id FROM comptes_wa WHERE ident=?", (ident,)).fetchone()
            if not lu:
                con.execute("INSERT INTO comptes_wa(ident,user_id) VALUES(?,?) ON CONFLICT(ident) DO NOTHING", (ident, compte))
                con.commit()
                lu = con.execute("SELECT user_id FROM comptes_wa WHERE ident=?", (ident,)).fetchone()
            return lu[0]
        finally:
            con.close()


class Accords:
    """Ce que chacun a répondu quand on lui a demandé s'il accepte nos annonces.

    La loi béninoise (Code du numérique, art. 332) met la preuve de l'accord à notre charge : chaque réponse est une ligne de plus, avec
    sa date, le texte montré et la façon de répondre. La dernière compte. Rien n'est recopié dans la session : deux vérités finiraient
    par se contredire, et c'est celle-ci qui autorise un envoi.
    """
    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS accords (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, choix TEXT NOT NULL,
            texte TEXT, canal TEXT, moyen TEXT, le TEXT NOT NULL)""")
        con.execute("CREATE INDEX IF NOT EXISTS i_accords ON accords(user_id, id)")
        con.commit(); con.close()

    def noter(self, user_id: str, choix: str, texte: str, canal: str, moyen: str) -> None:
        if choix not in ("oui", "non") or not str(user_id or ""):
            raise ValueError("accord illisible")
        con = sqlite3.connect(self._path, timeout=10)
        try:
            con.execute("INSERT INTO accords(user_id,choix,texte,canal,moyen,le) VALUES(?,?,?,?,?,?)",
                        (str(user_id), choix, texte, canal, moyen, datetime.now(timezone.utc).isoformat()))
            con.commit()
        finally:
            con.close()

    def dernier(self, user_id: str) -> Optional[dict]:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            lu = con.execute("SELECT choix, le FROM accords WHERE user_id=? ORDER BY id DESC LIMIT 1", (str(user_id),)).fetchone()
        finally:
            con.close()
        return {"choix": lu[0], "le": lu[1]} if lu else None

    def reponses(self) -> dict:
        """{identifiant: « oui » ou « non »} : la dernière réponse de chacun."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            return dict(con.execute("SELECT user_id, choix FROM accords WHERE id IN (SELECT MAX(id) FROM accords GROUP BY user_id)"))
        finally:
            con.close()


class Temoignages:
    """Les avis que leurs auteurs acceptent de voir publiés, avec la preuve de cet accord. Un refus ne laisse rien ici.

    `statut` : « propose » (question posée), « accorde » (elle a dit oui), « publie » (relu, visible sur le site).
    """
    _COLONNES = ("id", "user_id", "texte", "nom", "statut", "version", "canal", "moyen", "demande_le", "accorde_le", "publie_le")

    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS temoignages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, texte TEXT NOT NULL, nom TEXT DEFAULT '',
            statut TEXT NOT NULL, version TEXT, canal TEXT, moyen TEXT, demande_le TEXT, accorde_le TEXT, publie_le TEXT)""")
        con.commit(); con.close()

    def _ecrire(self, sql: str, args: tuple) -> int:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            n = con.execute(sql, args).rowcount
            con.commit()
            return n
        finally:
            con.close()

    def proposer(self, user_id: str, texte: str, version: str, canal: str) -> None:
        """Une seule question en cours par personne : la nouvelle remplace celle restée sans réponse."""
        self._ecrire("DELETE FROM temoignages WHERE user_id=? AND statut='propose'", (str(user_id),))
        self._ecrire("INSERT INTO temoignages(user_id,texte,statut,version,canal,demande_le) VALUES(?,?,'propose',?,?,?)",
                     (str(user_id), texte, version, canal, datetime.now(timezone.utc).isoformat()))

    def accorder(self, user_id: str, nom: str, moyen: str) -> int:
        """Son numéro, 0 s'il n'y avait pas de question en cours."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            lu = con.execute("SELECT id FROM temoignages WHERE user_id=? AND statut='propose' ORDER BY id DESC LIMIT 1", (str(user_id),)).fetchone()
        finally:
            con.close()
        return lu[0] if lu and self._ecrire("UPDATE temoignages SET statut='accorde', nom=?, moyen=?, accorde_le=? WHERE id=? AND statut='propose'",
                                            (nom, moyen, datetime.now(timezone.utc).isoformat(), lu[0])) else 0

    def refuser(self, user_id: str) -> int:
        return self._ecrire("DELETE FROM temoignages WHERE user_id=? AND statut='propose'", (str(user_id),))

    def retirer(self, user_id: str = "", ident: int = 0) -> int:
        """Tous ceux d'une personne, ou un seul. La ligne part : un avis retiré n'a plus à être gardé."""
        return (self._ecrire("DELETE FROM temoignages WHERE id=? AND statut!='propose'", (ident,)) if ident
                else self._ecrire("DELETE FROM temoignages WHERE user_id=? AND statut!='propose'", (str(user_id),)))

    def publier(self, ident: int) -> bool:
        return bool(self._ecrire("UPDATE temoignages SET statut='publie', publie_le=? WHERE id=? AND statut='accorde'",
                                 (datetime.now(timezone.utc).isoformat(), ident)))

    def liste(self, statut: str, limite: int = 30) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            rows = con.execute(f"SELECT {','.join(self._COLONNES)} FROM temoignages WHERE statut=? ORDER BY COALESCE(publie_le,accorde_le) DESC LIMIT ?",
                               (statut, limite)).fetchall()
        finally:
            con.close()
        return [dict(zip(self._COLONNES, x, strict=True)) for x in rows]


class VerrouPartage:
    """Verrou par utilisateur PARTAGÉ entre les deux workers uvicorn.

    Un `asyncio.Lock` ne vaut que dans son processus, et il y en a deux. Deux messages rapprochés
    d'une même personne, tombés chacun sur un worker, n'étaient donc pas mis en file. La session
    est écrite en un seul bloc JSON : la seconde écriture effaçait ce que la première avait fait.

    Le verrou expire vite et son porteur le prolonge (`prolonger`) tant qu'il travaille. Un
    worker tué par un redéploiement libère donc la personne en moins d'une minute, sans qu'un
    traitement long perde son verrou en route.

    La clé est hachée et la ligne disparaît dès que le verrou est rendu : la table ne garde
    pas de liste de qui a écrit.
    """

    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE IF NOT EXISTS verrous (cle TEXT PRIMARY KEY, "
                    "proprietaire TEXT, expire_a REAL)")
        con.commit(); con.close()

    @staticmethod
    def _cle(uid: str) -> str:
        return hashlib.sha256(str(uid or "").encode("utf-8")).hexdigest()[:24]

    def _ecrire(self, sql: str, params: tuple) -> bool:
        """Une instruction, une transaction. Vrai si elle a touché une ligne."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            n = con.execute(sql, params).rowcount
            con.commit()
            return n > 0
        finally:
            con.close()

    def essayer(self, uid: str, ttl: float) -> str:
        """Prend le verrou sans attendre. Rend un jeton, ou "" s'il est tenu par un autre."""
        jeton, maintenant = secrets.token_hex(8), time.time()
        pris = self._ecrire(
            "INSERT INTO verrous(cle, proprietaire, expire_a) VALUES(?,?,?) "
            "ON CONFLICT(cle) DO UPDATE SET proprietaire=excluded.proprietaire, "
            "expire_a=excluded.expire_a WHERE verrous.expire_a <= ?",
            (self._cle(uid), jeton, maintenant + ttl, maintenant))
        return jeton if pris else ""

    def prolonger(self, uid: str, jeton: str, ttl: float) -> bool:
        """Repousse l'expiration. Faux si le verrou est passé à un autre."""
        return self._ecrire("UPDATE verrous SET expire_a=? WHERE cle=? AND proprietaire=?",
                            (time.time() + ttl, self._cle(uid), jeton))

    def rendre(self, uid: str, jeton: str) -> bool:
        """Rend le verrou, seulement si c'est encore le nôtre."""
        return self._ecrire("DELETE FROM verrous WHERE cle=? AND proprietaire=?",
                            (self._cle(uid), jeton))

    def purger(self) -> None:
        """Retire les verrous laissés par un worker tué. Appelé au démarrage."""
        self._ecrire("DELETE FROM verrous WHERE expire_a <= ?", (time.time(),))


class Limites:
    """Compte ce que chacun fait dans une fenêtre de temps, pour les deux workers ensemble. En mémoire, chacun comptait de son côté et
    la limite valait le double. La clé est hachée : la table ne dit pas qui a écrit."""

    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("CREATE TABLE IF NOT EXISTS limites (cle TEXT, fin REAL)")
        con.execute("CREATE INDEX IF NOT EXISTS i_limites ON limites(cle, fin)")
        con.commit(); con.close()

    def passer(self, cle: str, n: int, secondes: float) -> bool:
        """Vrai, et compté, s'il y en a eu moins de `n` dans les dernières `secondes`. Une seule instruction : SQLite départage."""
        k, maintenant = VerrouPartage._cle(cle), time.time()
        con = sqlite3.connect(self._path, timeout=5)
        try:
            pris = con.execute("INSERT INTO limites(cle, fin) SELECT ?, ? WHERE (SELECT COUNT(*) FROM limites WHERE cle=? AND fin>?) < ?",
                               (k, maintenant + secondes, k, maintenant, n)).rowcount == 1
            con.commit()
            return pris
        finally:
            con.close()

    def purger(self) -> None:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            con.execute("DELETE FROM limites WHERE fin<=?", (time.time(),))
            con.commit()
        finally:
            con.close()


class BoiteReception:
    """Messages reçus et pas encore traités. Ce qui y entre reçoit une réponse, même après un arrêt.

    Le webhook répond « bien reçu » tout de suite, puis traite. Telegram et Meta considèrent alors
    le message livré et ne le renvoient plus. Mesuré le 24/12/2026 sur deux vrais workers : vingt
    messages en cours au moment d'un redémarrage, vingt perdus, sans réponse et sans trace. Or
    chaque déploiement est un redémarrage.

    Le message est donc écrit ICI avant la réponse. Son worker le tient par un bail court, qu'il
    prolonge tant qu'il vit ; un bail expiré veut dire que le worker est mort, et un autre reprend.

    Un message traité est vidé aussitôt : il ne reste que son numéro, sans contenu ni auteur, pour
    reconnaître une seconde livraison du même message.
    """

    GARDE_NUMEROS_S = 24 * 3600

    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE IF NOT EXISTS recus (cle TEXT PRIMARY KEY, canal TEXT, user_id TEXT, "
                    "chat_id TEXT, nom TEXT, brut TEXT, recu_a REAL, essais INTEGER, porteur TEXT, "
                    "tenu_jusqua REAL, fini INTEGER DEFAULT 0)")
        con.execute("CREATE INDEX IF NOT EXISTS recus_attente ON recus(fini, tenu_jusqua)")
        con.commit(); con.close()

    def _ecrire(self, sql: str, params: tuple) -> list:
        """Une instruction, une transaction. Rend les lignes de RETURNING, s'il y en a."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            lignes = con.execute(sql, params).fetchall()
            con.commit()
            return lignes
        finally:
            con.close()

    def deposer(self, cle: str, canal: str, user_id: str, chat_id: str, nom: str, brut: dict,
                porteur: str, ttl: float) -> bool:
        """Écrit le message. Faux s'il est déjà connu : c'est une seconde livraison."""
        maintenant = time.time()
        return bool(self._ecrire(
            "INSERT INTO recus(cle, canal, user_id, chat_id, nom, brut, recu_a, essais, porteur, "
            "tenu_jusqua) VALUES(?,?,?,?,?,?,?,1,?,?) ON CONFLICT(cle) DO NOTHING RETURNING cle",
            (cle, canal, str(user_id), str(chat_id), nom, json.dumps(brut),
             maintenant, porteur, maintenant + ttl)))

    def finir(self, cle: str) -> None:
        self._ecrire("UPDATE recus SET fini=1, canal='', user_id='', chat_id='', nom='', brut='' "
                     "WHERE cle=?", (cle,))

    def prolonger(self, porteur: str, ttl: float) -> None:
        self._ecrire("UPDATE recus SET tenu_jusqua=? WHERE porteur=? AND fini=0",
                     (time.time() + ttl, porteur))

    def relacher(self, porteur: str) -> None:
        """À l'arrêt : ce qui n'est pas fini est tout de suite à prendre, sans attendre le bail."""
        self._ecrire("UPDATE recus SET tenu_jusqua=0 WHERE porteur=? AND fini=0", (porteur,))

    def reprendre(self, porteur: str, ttl: float) -> list:
        """Prend TOUS les messages abandonnés, du plus ancien au plus récent.

        Une seule instruction, donc un seul worker a le lot : partagé entre deux, les messages
        d'une même personne pourraient être traités dans le désordre."""
        maintenant = time.time()
        lignes = self._ecrire(
            "UPDATE recus SET porteur=?, tenu_jusqua=?, essais=essais+1 WHERE fini=0 AND tenu_jusqua<=? "
            "RETURNING cle, canal, user_id, chat_id, nom, brut, recu_a, essais",
            (porteur, maintenant + ttl, maintenant))
        cles = ("cle", "canal", "user_id", "chat_id", "nom", "brut", "recu_a", "essais")
        recus = [dict(zip(cles, ligne, strict=True)) for ligne in lignes]
        for m in recus:
            m["brut"] = json.loads(m["brut"])
        return sorted(recus, key=lambda m: m["recu_a"])

    def en_attente(self) -> int:
        return self._ecrire("SELECT COUNT(*) FROM recus WHERE fini=0", ())[0][0]

    def purger(self) -> None:
        self._ecrire("DELETE FROM recus WHERE fini=1 AND recu_a<?", (time.time() - self.GARDE_NUMEROS_S,))


class LinkStore:
    """Raccourcisseur de liens maison : un code court -> URL cible, avec comptage de clics.
    Sert à n'afficher QU'UN lien propre par offre et à pouvoir mesurer/mettre à jour ensuite."""
    _ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"  # sans caractères ambigus

    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS links (
            code TEXT PRIMARY KEY, url TEXT UNIQUE, clicks INTEGER DEFAULT 0, created_at TEXT)""")
        # Les liens courts déjà envoyés rouvrent le bon cours (voir OppStore, 24/12/2026).
        con.execute("UPDATE OR IGNORE links SET url=replace(url,'fun-mooc.frfr/','fun-mooc.fr/fr/') "
                    "WHERE url LIKE 'https://www.fun-mooc.frfr/%'")
        con.commit(); con.close()

    def _gen_code(self, n: int = 6) -> str:
        import secrets
        return "".join(secrets.choice(self._ALPHABET) for _ in range(n))

    def shorten(self, url: str) -> str:
        """Retourne un code court stable pour cette URL (réutilisé si déjà vu)."""
        url = (url or "").strip()
        if not url:
            return ""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT code FROM links WHERE url=?", (url,)).fetchone()
            if row:
                return row[0]
            for _ in range(5):
                code = self._gen_code()
                try:
                    con.execute("INSERT INTO links(code,url,clicks,created_at) VALUES(?,?,0,?)",
                                (code, url, datetime.now(timezone.utc).isoformat()))
                    con.commit()
                    return code
                except sqlite3.IntegrityError:
                    # collision de code (rare) : on réessaie ; ou l'URL a été insérée entre-temps
                    row = con.execute("SELECT code FROM links WHERE url=?", (url,)).fetchone()
                    if row:
                        return row[0]
            return ""
        finally:
            con.close()

    def resolve(self, code: str, compter: bool = True) -> Optional[str]:
        """Retourne l'URL cible et, si `compter`, incrémente le compteur de clics."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            row = con.execute("SELECT url FROM links WHERE code=?", (str(code or ""),)).fetchone()
            if not row:
                return None
            if compter:
                con.execute("UPDATE links SET clicks=clicks+1 WHERE code=?", (str(code),))
                con.commit()
            return row[0]
        finally:
            con.close()


class RecruiterOfferStore:
    """Offres déposées par des RECRUTEURS via le bot. Chaque offre passe par une
    validation admin (et un paiement, l'offre de recrutement étant payante) avant
    d'être diffusée aux profils correspondants ou à tous.
    Statuts : 'en_attente' (déposée, à valider+payer) · 'validee' (diffusée) · 'refusee'."""
    _FIELDS = ("titre", "entreprise", "lieu", "contrat", "description",
               "profil_recherche", "remuneration", "postuler", "deadline")

    def __init__(self, path: str = DB_PATH):
        self._path = path
        con = sqlite3.connect(self._path)
        con.execute("""CREATE TABLE IF NOT EXISTS recruiter_offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recruiter_id TEXT, recruiter_channel TEXT, recruiter_chat_id TEXT, recruiter_name TEXT,
            titre TEXT, entreprise TEXT, lieu TEXT, contrat TEXT, description TEXT,
            profil_recherche TEXT, remuneration TEXT, postuler TEXT, deadline TEXT,
            status TEXT DEFAULT 'en_attente', created_at TEXT,
            decided_at TEXT, decided_by TEXT, broadcast_count INTEGER DEFAULT 0, en_ligne INTEGER DEFAULT 0)""")
        # Les annonces d'avant la v4.99.3 n'ont pas été prévenues qu'elles paraîtraient sur le site : elles gardent 0.
        try:
            con.execute("ALTER TABLE recruiter_offers ADD COLUMN en_ligne INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        con.commit(); con.close()

    def add(self, recruiter: dict, offer: dict) -> int:
        now = datetime.now(timezone.utc).isoformat()
        con = sqlite3.connect(self._path, timeout=10)
        try:
            cur = con.execute(
                """INSERT INTO recruiter_offers
                (recruiter_id, recruiter_channel, recruiter_chat_id, recruiter_name,
                 titre, entreprise, lieu, contrat, description, profil_recherche,
                 remuneration, postuler, deadline, status, created_at, en_ligne)
                VALUES (?,?,?,?, ?,?,?,?,?,?, ?,?,?, 'en_attente', ?, ?)""",
                (str(recruiter.get("user_id", "")), recruiter.get("channel", ""),
                 str(recruiter.get("chat_id", "")), recruiter.get("name", ""),
                 offer.get("titre", ""), offer.get("entreprise", ""), offer.get("lieu", ""),
                 offer.get("contrat", ""), offer.get("description", ""),
                 offer.get("profil_recherche", ""), offer.get("remuneration", ""),
                 offer.get("postuler", ""), offer.get("deadline", ""), now, int(bool(offer.get("en_ligne")))))
            con.commit()
            return int(cur.lastrowid)
        finally:
            con.close()

    def _row_to_dict(self, r) -> dict:
        cols = ("id", "recruiter_id", "recruiter_channel", "recruiter_chat_id", "recruiter_name",
                "titre", "entreprise", "lieu", "contrat", "description", "profil_recherche",
                "remuneration", "postuler", "deadline", "status", "created_at",
                "decided_at", "decided_by", "broadcast_count", "en_ligne")
        return {c: r[i] for i, c in enumerate(cols)}

    def get(self, offer_id: int) -> Optional[dict]:
        con = sqlite3.connect(self._path, timeout=10)
        r = con.execute("SELECT * FROM recruiter_offers WHERE id=?", (int(offer_id),)).fetchone()
        con.close()
        return self._row_to_dict(r) if r else None

    def validees(self, recruiter_id: str = "", en_ligne: bool = False) -> list:
        """Les annonces acceptées : celles d'un recruteur, ou celles qui paraissent sur le site."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            rows = con.execute("SELECT * FROM recruiter_offers WHERE status='validee' AND (?='' OR recruiter_id=?) AND en_ligne>=? ORDER BY id DESC",
                               (str(recruiter_id), str(recruiter_id), int(en_ligne))).fetchall()
        finally:
            con.close()
        return [self._row_to_dict(r) for r in rows]

    def en_cours(self, recruiter_id: str) -> list:
        """Les annonces d'un recruteur qui sont en ligne ou qui attendent d'être relues."""
        con = sqlite3.connect(self._path, timeout=10)
        try:
            rows = con.execute("SELECT * FROM recruiter_offers WHERE recruiter_id=? AND recruiter_id<>'' AND status IN ('validee', 'en_attente') ORDER BY id DESC",
                               (str(recruiter_id),)).fetchall()
        finally:
            con.close()
        return [self._row_to_dict(r) for r in rows]

    def list_by_status(self, status: Optional[str] = None, limit: int = 30) -> list:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            if status:
                rows = con.execute("SELECT * FROM recruiter_offers WHERE status=? ORDER BY id DESC LIMIT ?",
                                   (status, int(limit))).fetchall()
            else:
                rows = con.execute("SELECT * FROM recruiter_offers ORDER BY id DESC LIMIT ?",
                                   (int(limit),)).fetchall()
        finally:
            con.close()
        return [self._row_to_dict(r) for r in rows]

    def corriger(self, offer_id: int, champs: dict) -> bool:
        """Change des cases d'une annonce pas encore publiée. Faux si elle l'est déjà, ou si aucune case n'est à nous."""
        siens = {c: v for c, v in champs.items() if c in self._FIELDS}
        if not siens:
            return False
        con = sqlite3.connect(self._path, timeout=10)
        try:
            n = con.execute(f"UPDATE recruiter_offers SET {', '.join(f'{c}=?' for c in siens)} WHERE id=? AND status='en_attente'",
                            (*siens.values(), int(offer_id))).rowcount
            con.commit()
            return n > 0
        finally:
            con.close()

    def set_status(self, offer_id: int, status: str, by: str = "", broadcast_count: int = 0) -> bool:
        con = sqlite3.connect(self._path, timeout=10)
        try:
            con.execute("""UPDATE recruiter_offers
                SET status=?, decided_at=?, decided_by=?, broadcast_count=? WHERE id=?""",
                        (status, datetime.now(timezone.utc).isoformat(), str(by),
                         int(broadcast_count), int(offer_id)))
            con.commit()
            return con.total_changes > 0
        finally:
            con.close()

    def stats(self) -> dict:
        con = sqlite3.connect(self._path, timeout=10)
        rows = con.execute("SELECT status, COUNT(*) FROM recruiter_offers GROUP BY status").fetchall()
        con.close()
        return {s: int(n) for s, n in rows}


# ── Singletons partagés — même contrat qu'avant la PR-A ──
session_manager = SessionManager()
opp_store = OppStore()
opp_store._ensure_feedback()
opp_store._ensure_contacts()
opp_store._ensure_broadcasts()
opp_store._ensure_misses()
opp_store._ensure_recoupements()
opp_store._ensure_compteurs()
opp_store._ensure_bannieres()
profile_store = ProfileStore()
usage_store = UsageStore()
premium_store = PremiumStore()
credit_store = CreditStore()
referral_store = ReferralStore()
cache = Cache()
comptes_wa = ComptesWhatsApp()
verrous = VerrouPartage()
limites = Limites()
accord_store = Accords()
temoin_store = Temoignages()
boite = BoiteReception()
link_store = LinkStore()
recruiter_offer_store = RecruiterOfferStore()


# ── Droit à l'effacement (RGPD art. 17) ────────────────────────────────────────────────────────
# Toutes les tables vivent dans le MÊME fichier SQLite : un effacement complet tient donc dans
# UNE transaction (tout ou rien — jamais de suppression à moitié faite).
#
# Deux traitements distincts, assumés et documentés dans la politique de confidentialité :
#  • EFFACÉ   : tout ce qui décrit la personne (profil, CV, historique, candidatures, messages…).
#  • ANONYMISÉ: les lignes qu'on doit garder pour empêcher la fraude (un code promo doit rester
#               « utilisé », sinon il redevient réutilisable) ou pour ne pas amputer les données
#               d'AUTRES utilisateurs (le parrainage de quelqu'un d'autre). L'identifiant y est
#               remplacé par une chaîne vide : plus aucun lien avec la personne.
_DELETE_BY_USER = [          # (table, colonne identifiant)
    ("sessions",          "user_id"),   # profil, CV analysé, historique de conversation
    ("offres",            "user_id"),   # opportunités trouvées pour elle (+ scores)
    ("candidatures",      "user_id"),
    ("feedback",          "user_id"),   # ses 👍/👎 sur les offres
    ("usage",             "user_id"),   # compteurs d'usage quotidiens
    ("contacts",          "user_id"),   # messages envoyés à l'équipe
    ("accords",           "user_id"),   # ses réponses à « acceptes-tu nos annonces ? »
    ("temoignages",       "user_id"),   # son avis publié, et l'accord qui va avec
    ("comptes_wa",        "user_id"),   # son identifiant WhatsApp
    ("recus",             "user_id"),   # messages reçus, pas encore traités
    ("misses",            "uid"),       # messages non compris, journalisés avec leur texte
    ("profiles",          "user_id"),   # profil PORTABLE (/moncode) — sinon le CV survivait
    ("profile_versions",  "user_id"),
    ("profile_user_map",  "user_id"),
    ("referral_codes",    "user_id"),
    ("referrals",         "referred_user"),
    ("recruiter_offers",  "recruiter_id"),
]
_ANONYMIZE_BY_USER = [       # (table, colonne) — la ligne reste, l'identifiant disparaît
    ("referrals",     "referrer_user"),   # garde le parrainage des AUTRES intact
    ("premium_codes", "used_by"),         # garde le code « utilisé » (anti-réutilisation)
    ("credit_codes",  "used_by"),
    ("broadcasts",    "admin_id"),        # une diffusion a eu lieu ; qui l'a lancée peut s'effacer
    ("recruiter_offers", "decided_by"),
]
# Les tables qui ne parlent de personne, et pourquoi. `tests/test_donnees.py` refuse une table qui n'est ni ici, ni au-dessus :
# une table oubliée survivrait à /supprimer et manquerait à la copie.
SANS_PERSONNE = {
    "sources_offres": "offres publiques collectées",
    "recoupements": "annonces en double",
    "compteurs": "totaux, sans qui",
    "demandes": "métier du lexique, genre, pays et nombre de demandes par jour, sans qui",
    "bannieres": "affiches du site",
    "cache": "réponses de sites publics et états du service",
    "links": "liens courts et nombre de clics",
    "verrous": "empreinte irréversible, effacée en moins d'une minute",
    "limites": "empreinte irréversible, effacée quand la limite expire",
}


def delete_user_data(user_id: str, path: str = DB_PATH) -> dict:
    """Efface TOUTES les données d'une personne, en une seule transaction.

    Retourne le détail par table ({'sessions': 1, 'offres': 12, …}) pour pouvoir le prouver
    (journal, test, réponse à une demande RGPD). Lève l'exception en cas d'échec : l'appelant
    ne doit JAMAIS annoncer une suppression qui n'a pas eu lieu.
    """
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("delete_user_data : user_id vide")
    detail: dict = {}
    con = sqlite3.connect(path, timeout=30)
    try:
        with con:                                  # COMMIT si tout passe, ROLLBACK sinon
            for table, col in _DELETE_BY_USER:
                try:
                    cur = con.execute(f"DELETE FROM {table} WHERE {col} = ?", (uid,))
                except sqlite3.OperationalError:   # table pas encore créée sur cette instance
                    continue
                if cur.rowcount:
                    detail[table] = detail.get(table, 0) + cur.rowcount
            for table, col in _ANONYMIZE_BY_USER:
                try:
                    cur = con.execute(f"UPDATE {table} SET {col} = '' WHERE {col} = ?", (uid,))
                except sqlite3.OperationalError:
                    continue
                if cur.rowcount:
                    detail[f"{table}.{col} (anonymisé)"] = cur.rowcount
    finally:
        con.close()
    return detail


def traces(user_id: str, path: str = DB_PATH) -> list:
    """Où cette personne apparaît encore : ["table.colonne", …]. Vide : elle n'y est plus.

    Relit la base telle qu'elle est, sans se fier à la liste des tables à effacer : c'est cette liste qu'on vérifie."""
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("traces : user_id vide")
    con = sqlite3.connect(path, timeout=30)
    try:
        restes = []
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            if table in SANS_PERSONNE:
                continue
            for col in [c[1] for c in con.execute(f"PRAGMA table_info({table})")]:
                # Entier, ou comme valeur d'un JSON. Un numéro de neuf chiffres peut se trouver par hasard dans l'adresse d'une offre.
                if con.execute(f"SELECT 1 FROM {table} WHERE {col} = ? OR instr({col}, ?) OR instr({col}, ?) LIMIT 1",
                               (uid, f'"{uid}"', f'": {uid}')).fetchone():
                    restes.append(f"{table}.{col}")
        return restes
    finally:
        con.close()


def copie_de(user_id: str, path: str = DB_PATH) -> dict:
    """Tout ce que la base garde sur cette personne : {table: [{colonne: valeur}, …]}. Les mêmes tables que l'effacement, par construction."""
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("copie_de : user_id vide")
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    out: dict = {}
    try:
        for table, col in [*_DELETE_BY_USER, *_ANONYMIZE_BY_USER]:
            try:
                lignes = [dict(x) for x in con.execute(f"SELECT * FROM {table} WHERE {col} = ?", (uid,))]
            except sqlite3.OperationalError:       # table pas encore créée sur cette instance
                continue
            if lignes:
                out.setdefault(table, []).extend(x for x in lignes if x not in out.get(table, []))
    finally:
        con.close()
    return out
