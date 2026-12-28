#!/usr/bin/env bash
# nex-cron.sh — appelle un endpoint cron de l'API NexMove en LOCAL (clé lue depuis .env).
# Usage : nex-cron.sh <collect|notify|relances|accords|nudge|rappel-testeurs|banniere|rapport|sauvegarde>
# L'API écoute sur 127.0.0.1:8000 (pas besoin du tunnel pour les tâches internes).
#
# Le crontab complet (crontab -e). Garde tes heures si une ligne y est déjà ; une seule ligne par tâche.
# Le bot retient quand chacune a tourné et prévient l'administrateur si l'une manque : les délais sont
# dans api/surveillance.py, et un test vérifie qu'ils suivent ce tableau.
#   10 5 * * *    /root/infra/nexmove-src/scripts/nex-cron.sh collect          # collecte des offres
#   30 6 * * *    /root/infra/nexmove-src/scripts/nex-cron.sh notify           # offres du jour et rappels de date limite
#   20 16 * * *   /root/infra/nexmove-src/scripts/nex-cron.sh relances         # personnes devenues silencieuses
#   25 7-19/3 * * * /root/infra/nexmove-src/scripts/nex-cron.sh accords        # « veux-tu nos actualités ? », avant que WhatsApp ne ferme
#   40 9 * * *    /root/infra/nexmove-src/scripts/nex-cron.sh nudge            # recruteurs dont l'offre attend des crédits
#   15 17 * * 2,5 /root/infra/nexmove-src/scripts/nex-cron.sh rappel-testeurs  # mardi et vendredi
#   40 6 * * 1,4  /root/infra/nexmove-src/scripts/nex-cron.sh banniere         # file de bannières (lundi, jeudi)
#   30 18 * * 0   /root/infra/nexmove-src/scripts/nex-cron.sh rapport          # rapport de la semaine (dimanche)
#   17 3 * * *    /root/infra/nexmove-src/scripts/nex-cron.sh sauvegarde >> /root/backup.log 2>&1
#
# Le rapport est HEBDOMADAIRE uniquement (décision du 01/12/2026) : au volume actuel, un rapport
# quotidien ne contient presque rien. Il ne part QUE s'il a quelque chose à dire.
# `rapport-hebdo` reste accepté pour les crontabs déjà posées ; la ligne du soir est à retirer.
set -uo pipefail
ENV_FILE="${ENV_FILE:-/root/infra/forge-nex-api/.env}"
PORT="${API_PORT:-8000}"
EP="${1:-}"
QS=""
case "$EP" in
  collect|notify|relances|accords|nudge|rappel-testeurs) ;;
  sauvegarde)     exec "$(dirname "$0")/backup.sh" ;;
  # Le compte rendu de backup.sh, pas la sauvegarde elle-même : c'est lui qui l'envoie.
  compte-rendu)   EP="sauvegarde"; QS="?${2:-}" ;;
  banniere)       EP="banniere/refresh" ;;
  rapport|rapport-hebdo) EP="rapport"; QS="?jours=7" ;;
  *) echo "usage: $0 <collect|notify|relances|accords|nudge|rappel-testeurs|banniere|rapport|sauvegarde>"; exit 2;;
esac
KEY="$(grep -E '^FORGE_NEX_API_KEY=' "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2- | tr -d "\"' ")"
# En-tête attendu par l'API : X-Forge-Nex-Key (voir api_key_header dans main.py).
code="$(curl -s -o /dev/null -w '%{http_code}' -X POST "http://localhost:${PORT}/api/${EP}${QS}" -H "X-Forge-Nex-Key: ${KEY}")"
[ "$code" = "200" ] && exit 0 || { echo "nex-cron ${EP}: HTTP ${code}" >&2; exit 1; }
