#!/usr/bin/env bash
# verifier-serveur.sh — ce que le dépôt ne peut pas voir : tâches planifiées, sauvegardes, réglages, conteneur.
#
#   cd ~/infra/nexmove-src && ./scripts/verifier-serveur.sh
#
# Il LIT seulement : rien n'est changé, rien n'est envoyé. Aucune clé, aucun numéro et aucun nom de compte n'est affiché : le résultat peut se copier
# dans une conversation. Pour chaque point à revoir, il dit quoi faire. Sortie 1 s'il reste un point ❌.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
CONTENEUR="${NEXMOVE_CONTENEUR:-forge-nex-api}"
SANTE="${HEALTH_URL:-https://api-nexmove.blvckunlimited.space/health}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/nexmove-backups}"
PASS_FILE="${NEXMOVE_BACKUP_PASS_FILE:-$HOME/.nexmove-backup-pass}"
REMOTE_FILE="${NEXMOVE_BACKUP_REMOTE_FILE:-$HOME/.nexmove-backup-remote}"
KO=0
bon()    { echo "✅ $*"; }
revoir() { echo "🟠 $*"; }
faux()   { echo "❌ $*"; KO=$((KO + 1)); }
titre()  { echo; echo "── $* ──"; }

DEPLOY_DIR="${NEXMOVE_DEPLOY_DIR:-}"
if [ -z "$DEPLOY_DIR" ]; then
  for cand in "$ROOT/../forge-nex-api" "/root/infra/forge-nex-api" "$ROOT/api"; do
    if [ -f "$cand/.env" ]; then DEPLOY_DIR="$(cd "$cand" && pwd)"; break; fi
  done
fi
[ -n "$DEPLOY_DIR" ] && [ -f "$DEPLOY_DIR/.env" ] || { echo "❌ Dossier de production introuvable (NEXMOVE_DEPLOY_DIR=…)."; exit 1; }
ENV_FILE="$DEPLOY_DIR/.env"
# La valeur sert à répondre oui ou non, jamais à être affichée. Un commentaire en fin de ligne n'est pas une valeur.
valeur() { grep -E "^[[:space:]]*$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | sed -E "s/[[:space:]]+#.*$//; s/^[[:space:]\"']+//; s/[[:space:]\"']+$//; s/^#.*$//"; }
rempli() { [ -n "$(valeur "$1")" ]; }

titre "Version"
ICI="$(grep -oE '^VERSION = "[^"]+"' api/main.py | cut -d'"' -f2)"
REP="$(curl -s -m 15 "$SANTE" 2>/dev/null)"
EN_LIGNE="$(printf '%s' "$REP" | grep -oE '"version" *: *"[^"]+"' | cut -d'"' -f4)"
ETAT="$(printf '%s' "$REP" | grep -oE '"status" *: *"[^"]+"' | cut -d'"' -f4)"
if [ -z "$EN_LIGNE" ]; then faux "L'API ne répond pas à $SANTE. Voir docs/RUNBOOK.md."
elif [ "$EN_LIGNE" = "$ICI" ]; then bon "v$EN_LIGNE en ligne, la même que dans ce dossier"
else revoir "v$EN_LIGNE en ligne, v$ICI dans ce dossier : ./scripts/deploy.sh"; fi
[ -z "$ETAT" ] || [ "$ETAT" = "ok" ] || faux "L'API se dit « $ETAT » : /stats sur Telegram dit pourquoi"

titre "Tâches planifiées"
if CRON="$(crontab -l 2>/dev/null)"; then
  CRON="$(printf '%s\n' "$CRON" | grep -vE '^[[:space:]]*(#|$)')"
  while read -r tache; do
    case "$tache" in
      sauvegarde) motif='nex-cron\.sh sauvegarde|backup\.sh' ;;
      rapport)    motif='nex-cron\.sh rapport(-hebdo)?([[:space:]]|$)' ;;
      *)          motif="nex-cron\\.sh $tache([[:space:]]|\$)" ;;
    esac
    n="$(printf '%s\n' "$CRON" | grep -cE "$motif")"
    if [ "$n" = 1 ]; then bon "$tache"
    elif [ "$n" = 0 ]; then faux "$tache : la ligne manque. Copie-la depuis l'en-tête de scripts/nex-cron.sh (crontab -e)."
    else revoir "$tache : $n lignes au lieu d'une"; fi
  done < <(grep -oE '^#   [0-9].*nex-cron\.sh [a-z-]+' scripts/nex-cron.sh | awk '{print $NF}')
else
  faux "Aucune tâche planifiée sur ce compte : colle celles de l'en-tête de scripts/nex-cron.sh (crontab -e)"
fi

titre "Sauvegardes"
DERNIERE="$(find "$BACKUP_DIR" -maxdepth 1 -name 'nexmove-*.tar.gz.gpg' -printf '%T@ %s\n' 2>/dev/null | sort -rn | head -1)"
if [ -z "$DERNIERE" ]; then faux "Aucune sauvegarde dans $BACKUP_DIR : ./scripts/backup.sh"
else
  AGE=$(( ($(date +%s) - ${DERNIERE%%.*}) / 3600 )); TAILLE=$(( ${DERNIERE##* } / 1024 ))
  if [ "$AGE" -le 30 ]; then bon "la dernière a $AGE h et pèse $TAILLE Ko"; else faux "la dernière a $AGE h : la tâche « sauvegarde » ne tourne pas"; fi
fi
if [ -s "$PASS_FILE" ]; then
  [ "$(stat -c%a "$PASS_FILE")" = 600 ] && bon "phrase secrète présente. Est-elle AUSSI dans ton gestionnaire de mots de passe ?" || faux "phrase secrète lisible par d'autres : chmod 600 $PASS_FILE"
else faux "pas de phrase secrète : docs/SAUVEGARDE.md"; fi
DISTANT="${BACKUP_REMOTE:-$(head -n1 "$REMOTE_FILE" 2>/dev/null)}"
if [ -z "$DISTANT" ]; then faux "aucune copie hors du serveur : un serveur perdu emporte tout. docs/SAUVEGARDE.md, dix minutes."
elif ! command -v rclone >/dev/null; then faux "copie hors du serveur réglée, mais rclone n'est pas installé"
elif [ -n "$(timeout 40 rclone lsf "$DISTANT" --max-age 30h --include 'nexmove-*.tar.gz.gpg' 2>/dev/null)" ]; then bon "copie hors du serveur de moins de 30 h"
else faux "aucune copie de moins de 30 h hors du serveur"; fi

titre "Réglages (.env)"
[ "$(stat -c%a "$ENV_FILE")" = 600 ] && bon "lisible par ce compte seulement" || revoir ".env lisible par d'autres comptes : chmod 600 $ENV_FILE"
for v in FORGE_NEX_API_KEY TELEGRAM_TOKEN ADMIN_CHAT_ID; do rempli "$v" && bon "$v" || faux "$v est vide"; done
if rempli WHATSAPP_TOKEN || rempli MESSENGER_TOKEN; then rempli META_APP_SECRET && bon "META_APP_SECRET" || faux "META_APP_SECRET est vide : WhatsApp et Messenger restent fermés"; fi
IA=0; for v in GROQ_API_KEY GEMINI_API_KEY CEREBRAS_API_KEY; do rempli "$v" && IA=$((IA + 1)); done
if [ "$IA" -ge 2 ]; then bon "$IA fournisseurs d'IA gratuits"; elif [ "$IA" = 1 ]; then revoir "un seul fournisseur d'IA gratuit : s'il refuse, le bot n'a plus d'IA"; else faux "aucune clé d'IA gratuite"; fi
if rempli TCHAVI_API_KEY; then
  for v in TCHAVI_MODEL TCHAVI_MODEL_FAST TCHAVI_VISION_MODEL TCHAVI_GENERATE_MODEL; do
    case "$(valeur "$v")" in *gpt-4o*) revoir "$v demande un modèle GPT-4o, arrêté le 14 janvier 2027 : supprime la ligne, le bot choisit" ;; esac
  done
  rempli IA_BUDGET_JOUR_FCFA && bon "plafond de l'IA payante : $(valeur IA_BUDGET_JOUR_FCFA | tr -cd '0-9.') F CFA par jour" || revoir "IA_BUDGET_JOUR_FCFA absent : le bot s'arrête à 500 F CFA par jour"
fi
[ "$(valeur RECRUIT_PRIX_FCFA | tr -cd 0-9 | sed "s/^0*//")" ] && bon "prix des annonces de recruteurs fixé" || revoir "RECRUIT_PRIX_FCFA absent : les annonces payantes n'affichent aucun prix"
rempli WHATSAPP_MODELE && bon "relance WhatsApp réglée" || revoir "WHATSAPP_MODELE absent : aucune relance après 24 h (docs/GUIDE-WHATSAPP.md)"

titre "Machine"
LIBRE="$(df -P "$DEPLOY_DIR" | awk 'NR==2 {print 100 - $5}')"
if [ "$LIBRE" -ge 15 ]; then bon "disque : $LIBRE % libres"; else faux "disque : $LIBRE % libres seulement"; fi
if command -v docker >/dev/null && [ "$(docker inspect -f '{{.State.Running}}' "$CONTENEUR" 2>/dev/null)" = true ]; then
  bon "conteneur démarré, $(docker inspect -f '{{.RestartCount}}' "$CONTENEUR") redémarrage(s)"
  V="$(docker exec -u nexmove "$CONTENEUR" python -c 'import atelier;print(atelier.verrou_du_noyau())' 2>/dev/null)"
  if [ "${V:-0}" -gt 0 ] 2>/dev/null; then bon "fichiers reçus lus à part (Landlock $V)"; else revoir "Landlock absent ou illisible : docs/SECURITE.md dit ce que cela change"; fi
else faux "conteneur $CONTENEUR arrêté ou docker absent"; fi

titre "À regarder toi-même"
echo "· Cloudflare : VIGIE_TELEGRAM_TOKEN et VIGIE_CHAT_ID, pour être prévenu si ce serveur tombe (docs/RUNBOOK.md)"
echo "· Google AI Studio : la clé Gemini est-elle rattachée à une facturation ? Sans elle, Google peut réutiliser ce qu'on lui envoie."
echo "· Meta : moyen de paiement enregistré, sinon WhatsApp se tait après 1 000 réponses dans le mois"
echo
[ "$KO" = 0 ] && echo "Rien de grave." || echo "$KO point(s) ❌ à corriger."
[ "$KO" = 0 ]
