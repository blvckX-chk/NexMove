"""Le script que le Propriétaire lance sur le serveur (v4.99.10) : il dit vrai, ne change rien et n'affiche aucun secret."""
import os
import pathlib
import re
import stat
import subprocess
import time

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = RACINE / "scripts" / "verifier-serveur.sh"
CRON = "\n".join(l[4:] for l in (RACINE / "scripts" / "nex-cron.sh").read_text(encoding="utf-8").splitlines() if re.match(r"#   \d", l))
VERSION = re.search(r'^VERSION = "([^"]+)"', (RACINE / "api" / "main.py").read_text(encoding="utf-8"), re.M)[1]
SECRET = "un-secret-invente-7f3a"
ENV = "\n".join(f"{k}={SECRET}" for k in ("FORGE_NEX_API_KEY", "TELEGRAM_TOKEN", "ADMIN_CHAT_ID", "WHATSAPP_TOKEN", "META_APP_SECRET", "GROQ_API_KEY",
                                       "GEMINI_API_KEY", "TCHAVI_API_KEY")) + "\nIA_BUDGET_JOUR_FCFA=500\nRECRUIT_PRIX_FCFA=5000\nWHATSAPP_MODELE=offres_en_attente\n"


@pytest.fixture
def serveur(tmp_path):
    """Un faux serveur en ordre. Chaque commande extérieure est remplacée par une réponse écrite ici."""
    prod, coffre, outils = (tmp_path / n for n in ("prod", "coffre", "bin"))
    for d in (prod, coffre, outils):
        d.mkdir()
    (prod / ".env").write_text(ENV)
    os.chmod(prod / ".env", 0o600)
    (coffre / "nexmove-20261229-031700.tar.gz.gpg").write_bytes(b"x" * 4096)
    (tmp_path / "phrase").write_text(SECRET)
    os.chmod(tmp_path / "phrase", 0o600)
    (tmp_path / "distant").write_text("r2:essai\n")
    (tmp_path / "cron").write_text(CRON)

    def outil(nom, corps):
        (outils / nom).write_text("#!/bin/bash\n" + corps + "\n")
        os.chmod(outils / nom, 0o700)
    outil("crontab", f"cat {tmp_path / 'cron'}")
    outil("curl", f"echo '{{\"status\":\"ok\",\"version\":\"{VERSION}\"}}'")
    outil("rclone", "echo nexmove-20261229-031700.tar.gz.gpg")
    outil("docker", 'case "$*" in *Running*) echo true;; *RestartCount*) echo 0;; *exec*) echo 6;; esac')
    outil("df", "printf 'Filesystem 1024-blocks Used Available Capacity Mounted\\n/dev/x 100 40 60 40%% /\\n'")

    class Serveur:
        dossier, env = tmp_path, prod / ".env"

        @staticmethod
        def lancer():
            r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, timeout=60, env={
                **os.environ, "PATH": f"{outils}:{os.environ['PATH']}", "NEXMOVE_DEPLOY_DIR": str(prod), "BACKUP_DIR": str(coffre), "BACKUP_REMOTE": "",
                "NEXMOVE_BACKUP_PASS_FILE": str(tmp_path / "phrase"), "NEXMOVE_BACKUP_REMOTE_FILE": str(tmp_path / "distant")})
            assert not r.stderr, r.stderr
            assert SECRET not in r.stdout, "un secret s'affiche"
            return r.returncode, r.stdout
    Serveur.outil, Serveur.coffre = staticmethod(outil), coffre
    return Serveur


def test_un_serveur_en_ordre(serveur):
    code, dit = serveur.lancer()
    assert code == 0 and "❌" not in dit and "🟠" not in dit, dit
    assert len(re.findall(r"^✅ (?:collect|notify|relances|accords|nudge|rappel-testeurs|banniere|rapport|sauvegarde)$", dit, re.M)) == CRON.count("nex-cron.sh") == 9


def _sans(motif):
    return "\n".join(l for l in CRON.splitlines() if motif not in l)


@pytest.mark.parametrize("cas, faire, dit", [
    ("tâche absente", lambda s: (s.dossier / "cron").write_text(_sans(" accords")), "❌ accords : la ligne manque"),
    ("tâche en commentaire", lambda s: (s.dossier / "cron").write_text(CRON.replace("30 6 * * *", "# 30 6 * * *")), "❌ notify : la ligne manque"),
    ("tâche deux fois", lambda s: (s.dossier / "cron").write_text(CRON + "\n17 3 * * * /x/scripts/backup.sh"), "🟠 sauvegarde : 2 lignes"),
    ("pas de crontab", lambda s: s.outil("crontab", "exit 1"), "❌ Aucune tâche planifiée"),
    ("sauvegarde vieille", lambda s: os.utime(next(s.coffre.iterdir()), (time.time() - 50 * 3600,) * 2), "❌ la dernière a 50 h"),
    ("aucune sauvegarde", lambda s: next(s.coffre.iterdir()).unlink(), "❌ Aucune sauvegarde"),
    ("rien hors du serveur", lambda s: (s.dossier / "distant").unlink(), "❌ aucune copie hors du serveur"),
    ("copie arrêtée", lambda s: s.outil("rclone", "exit 0"), "❌ aucune copie de moins de 30 h"),
    ("phrase lisible", lambda s: os.chmod(s.dossier / "phrase", 0o644), "❌ phrase secrète lisible"),
    ("clé Meta vide", lambda s: s.env.write_text(ENV.replace(f"META_APP_SECRET={SECRET}", "META_APP_SECRET=   # à remplir")), "❌ META_APP_SECRET est vide"),
    ("modèle arrêté", lambda s: s.env.write_text(ENV + "TCHAVI_GENERATE_MODEL=gpt-4o\n"), "🟠 TCHAVI_GENERATE_MODEL demande un modèle GPT-4o"),
    ("modèle arrêté, autre ligne", lambda s: s.env.write_text(ENV + 'TCHAVI_MODEL="openai/gpt-4o-mini"\n'), "🟠 TCHAVI_MODEL demande"),
    ("prix à zéro", lambda s: s.env.write_text(ENV.replace("RECRUIT_PRIX_FCFA=5000", "RECRUIT_PRIX_FCFA=0")), "🟠 RECRUIT_PRIX_FCFA"),
    ("API muette", lambda s: s.outil("curl", "exit 7"), "❌ L'API ne répond pas"),
    ("API en panne", lambda s: s.outil("curl", f"echo '{{\"status\":\"panne\",\"version\":\"{VERSION}\"}}'"), "❌ L'API se dit « panne »"),
    ("version ancienne", lambda s: s.outil("curl", "echo '{\"status\":\"ok\",\"version\":\"4.1\"}'"), "🟠 v4.1 en ligne"),
    ("disque plein", lambda s: s.outil("df", "printf 'x\\n/dev/x 100 96 4 96%% /\\n'"), "❌ disque : 4 %"),
    ("conteneur arrêté", lambda s: s.outil("docker", "exit 1"), "❌ conteneur forge-nex-api arrêté"),
    ("sans Landlock", lambda s: s.outil("docker", 'case "$*" in *Running*) echo true;; *) echo 0;; esac'), "🟠 Landlock absent"),
])
def test_chaque_oubli_se_voit(serveur, cas, faire, dit):
    faire(serveur)
    code, sortie = serveur.lancer()
    assert dit in sortie, sortie
    assert code == (1 if "❌" in sortie else 0)


def test_il_ne_change_rien():
    """Lire seulement : ni écriture, ni redémarrage. Les commandes qu'il conseille sont dans du texte, entre guillemets."""
    code = re.sub(r'"[^"\n]*"', '""', "\n".join(l for l in SCRIPT.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#")))
    assert not re.search(r"\b(rm|mv|cp|chmod|tee|sed -i|crontab -[er]|docker (?:restart|stop|compose|rm))\b", code)
    assert {x.rstrip(";)") for x in re.findall(r">+\s*(\S+)", code)} <= {"/dev/null", "&1"}
    assert os.stat(SCRIPT).st_mode & stat.S_IXUSR


def test_ce_quil_demande_au_bot_existe():
    import sys
    sys.path.insert(0, str(RACINE / "api"))
    import atelier
    nom = re.search(r"atelier\.(\w+)\(\)", SCRIPT.read_text(encoding="utf-8"))[1]
    assert isinstance(getattr(atelier, nom)(), int)
