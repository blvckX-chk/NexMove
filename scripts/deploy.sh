#!/usr/bin/env bash
# deploy.sh — déploie la dernière version de NexMove sur le VPS.
#
# Modèle de déploiement de ce VPS :
#   - le CODE est suivi par git dans ce repo (ex. ~/infra/nexmove-src)
#   - le DÉPLOIEMENT tourne dans un dossier séparé qui garde .env + data/ (ex. ~/infra/forge-nex-api)
# Le script met à jour le code (git pull), COPIE les fichiers de code vers le dossier de
# déploiement (sans toucher à .env ni data/), puis rebuild le conteneur là-bas.
#
# Déploiement « en place » : si ce repo contient lui-même .env + data/ dans api/, il build ici.
#
# Variables optionnelles :
#   NEXMOVE_DEPLOY_DIR=/chemin   -> force le dossier de déploiement
#   DEPLOY_BRANCH=main
#   HEALTH_URL=https://api-nexmove.blvckunlimited.space/health
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"
SRC_API="$ROOT/api"
BRANCH="${DEPLOY_BRANCH:-main}"
HEALTH_URL="${HEALTH_URL:-https://api-nexmove.blvckunlimited.space/health}"

# Fichiers de code à synchroniser (ceux que le Dockerfile COPIE) — JAMAIS .env ni data/.
# TOUS les modules Python (*.py) sont pris automatiquement : un nouveau module (ex. orientation.py)
# n'a plus besoin d'être ajouté à la main ici — l'oubli cassait le démarrage de l'API.
CODE_FILES=(requirements.txt Dockerfile)
for _py in "$SRC_API"/*.py; do
  [ -f "$_py" ] && CODE_FILES+=("$(basename "$_py")")
done

# Deux interrupteurs, pour que la CI puisse rejouer EXACTEMENT ce déploiement sans toucher
# à git ni à un vrai serveur (c'est ce chemin-là qui avait cassé la prod en v3.96) :
#   NEXMOVE_SKIP_GIT=1    -> ne met pas le dépôt à jour (on teste le code déjà présent)
#   NEXMOVE_SKIP_BUILD=1  -> s'arrête après la copie, sans lancer Docker
SKIP_GIT="${NEXMOVE_SKIP_GIT:-0}"
SKIP_BUILD="${NEXMOVE_SKIP_BUILD:-0}"

if [ "$SKIP_GIT" = "1" ]; then
  echo "➤ 1/4  Mise à jour du code IGNORÉE (NEXMOVE_SKIP_GIT=1)."
else
  echo "➤ 1/4  Mise à jour du code (origin/$BRANCH)…"
  git fetch origin "$BRANCH"
  git checkout "$BRANCH"
  git pull --ff-only origin "$BRANCH"
  echo "   version du repo : $(git rev-parse --short HEAD)"
fi

echo "➤ 2/4  Choix du dossier de déploiement…"
DEPLOY_DIR="${NEXMOVE_DEPLOY_DIR:-}"
if [ -z "$DEPLOY_DIR" ]; then
  for cand in "$ROOT/../forge-nex-api" "/root/infra/forge-nex-api" "$ROOT"; do
    if [ -f "$cand/docker-compose.yml" ] && [ -f "$cand/.env" ]; then DEPLOY_DIR="$(cd "$cand" && pwd)"; break; fi
    if [ -f "$cand/api/docker-compose.yml" ] && [ -f "$cand/api/.env" ]; then DEPLOY_DIR="$(cd "$cand/api" && pwd)"; break; fi
  done
fi
if [ -z "$DEPLOY_DIR" ]; then
  echo "⚠️  Impossible de trouver un dossier de déploiement contenant .env."
  echo "   Indique-le : NEXMOVE_DEPLOY_DIR=/root/infra/forge-nex-api ./scripts/deploy.sh"
  exit 1
fi
echo "   déploiement vers : $DEPLOY_DIR  (conserve .env + data/)"

# Depuis la v4.95, WhatsApp et Messenger sont fermés sans la clé qui prouve que les messages viennent de Meta. On s'en aperçoit
# ici, avant de toucher à quoi que ce soit : la version actuelle continue de tourner.
_rempli() { grep -qE "^[[:space:]]*$1=[\"']?[^\"'[:space:]#]" "$DEPLOY_DIR/.env"; }
if { _rempli WHATSAPP_TOKEN || _rempli MESSENGER_TOKEN; } && ! _rempli META_APP_SECRET \
   && ! grep -q "META_APP_SECRET" "$DEPLOY_DIR/docker-compose.yml"; then
  echo "❌ META_APP_SECRET est vide dans $DEPLOY_DIR/.env : WhatsApp et Messenger ne recevraient plus rien."
  echo "   1. developers.facebook.com > ton app > Paramètres de l'app > De base > Clé secrète > Afficher."
  echo "   2. nano $DEPLOY_DIR/.env   puis   META_APP_SECRET=<la clé, sans l'envoyer à personne>"
  echo "   3. Relance ce script. Rien n'a été changé : la version actuelle tourne toujours."
  exit 1
fi

if [ "$DEPLOY_DIR" != "$SRC_API" ]; then
  echo "➤ 3/4  Copie du code mis à jour…"
  for f in "${CODE_FILES[@]}"; do
    if [ -f "$SRC_API/$f" ]; then
      cp -f "$SRC_API/$f" "$DEPLOY_DIR/$f"
      echo "   ✓ $f"
    fi
  done
  # Le reste de ce que le Dockerfile copie (polices des images, liste des métiers), lu dans le Dockerfile lui-même : un fichier
  # nommé là-bas et oublié ici faisait échouer la construction.
  while read -r _quoi; do
    case "$_quoi" in requirements.txt|*.py) continue ;; esac
    if [ -d "$SRC_API/$_quoi" ]; then
      mkdir -p "$DEPLOY_DIR/$_quoi"
      cp -f "$SRC_API/$_quoi"/* "$DEPLOY_DIR/$_quoi/"
    else
      cp -f "$SRC_API/$_quoi" "$DEPLOY_DIR/$_quoi"
    fi
    echo "   ✓ $_quoi"
  done < <(awk '$1 == "COPY" && $2 !~ /^--/ {print $2}' "$SRC_API/Dockerfile")
else
  echo "➤ 3/4  Déploiement en place (le repo contient .env)."
fi

if [ "$SKIP_BUILD" = "1" ]; then
  echo "➤ 4/4  Build IGNORÉ (NEXMOVE_SKIP_BUILD=1) · fichiers synchronisés dans $DEPLOY_DIR"
  exit 0
fi

echo "➤ 4/4  Reconstruction et redémarrage du conteneur…"
# Le docker-compose.yml du serveur n'est jamais écrasé : il peut porter des réglages à lui.
grep -q "max-size" "$DEPLOY_DIR/docker-compose.yml" \
  || echo "   ℹ️  Journaux sans limite de taille : recopier le bloc « logging » de api/docker-compose.yml dans $DEPLOY_DIR/docker-compose.yml"
unset COMPOSE_FILE || true
cd "$DEPLOY_DIR"

# Mémoire et droits du conteneur, dans un fichier à part que `docker compose` ajoute tout seul au premier. Sans plafond,
# un fichier trop lourd épuisait les 2 Go du serveur : c'est alors le système qui choisissait quoi arrêter, tunnel compris.
MARQUE="# Écrit par deploy.sh (NexMove)"
SURCHARGE="docker-compose.override.yml"
SERVICES="$(docker compose -f docker-compose.yml config --services)"
NEUVE=0
if grep -q "mem_limit" docker-compose.yml; then
  echo "   limites déjà posées dans docker-compose.yml"
elif [ -f "$SURCHARGE" ] && ! grep -qF "$MARQUE" "$SURCHARGE"; then
  echo "   ℹ️  $SURCHARGE est à toi : limites non posées. Le bloc à recopier est dans api/docker-compose.yml."
elif [ "$(wc -w <<< "$SERVICES")" != "1" ]; then
  echo "   ℹ️  Plusieurs services dans docker-compose.yml : limites non posées. Le bloc à recopier est dans api/docker-compose.yml."
else
  [ -f "$SURCHARGE" ] || NEUVE=1
  cat > "$SURCHARGE" <<YML
$MARQUE. Refait à chaque déploiement : pour tes propres réglages, enlève cette ligne.
services:
  $SERVICES:
    init: true
    mem_limit: 1400m
    pids_limit: 256
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, KILL, SETGID, SETUID]
YML
  echo "   ✓ limites du conteneur ($SURCHARGE)"
fi

# L'image qui tourne en ce moment, pour y revenir si la nouvelle ne démarre pas.
SERVICE="$(head -n1 <<< "$SERVICES")"
AVANT="$(docker compose ps -q "$SERVICE" 2>/dev/null | head -n1 || true)"
IMAGE_AVANT=""; NOM_IMAGE=""; SECOURS="nexmove-avant:latest"
if [ -n "$AVANT" ]; then
  IMAGE_AVANT="$(docker inspect -f '{{.Image}}' "$AVANT")"
  NOM_IMAGE="$(docker inspect -f '{{.Config.Image}}' "$AVANT")"
  # Un nom à elle : dès que la nouvelle prend le sien, Docker peut effacer une image qui n'en a plus (vu en CI le 27/12/2026).
  if ! docker tag "$IMAGE_AVANT" "$SECOURS"; then
    echo "   ⚠️  Version actuelle introuvable dans Docker : pas de retour automatique possible cette fois."
    IMAGE_AVANT=""
  fi
fi

docker compose build                                    # s'il échoue, le script s'arrête et la version d'avant tourne toujours
docker compose up -d || echo "   ⚠️  Le conteneur n'a pas démarré."

echo "   Vérification de la santé de l'API…"
ok=0
for i in 1 2 3 4 5 6; do
  sleep 5
  if curl -fsS "$HEALTH_URL" >/tmp/nex_health.json 2>/dev/null; then ok=1; break; fi
  echo "   (tentative $i : pas encore prêt…)"
done

if [ "$ok" = "1" ]; then
  echo "✅ Déploiement terminé. Réponse /health :"
  cat /tmp/nex_health.json; echo
  grep -q '"whatsapp_configured":[[:space:]]*true' /tmp/nex_health.json && echo "   WhatsApp : configuré ✓" || true
else
  echo "⚠️  L'API ne répond pas encore sur $HEALTH_URL."
  # Vivante de l'intérieur : c'est le tunnel, et revenir en arrière ne changerait rien.
  if docker compose exec -T "$SERVICE" python -c \
      "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=10)" 2>/dev/null; then
    echo "   Elle répond pourtant dans son conteneur : regarde le tunnel (docs/RUNBOOK.md, §2)."
    exit 1
  fi
  echo "   Ses derniers journaux :"
  docker compose logs --tail=50 "$SERVICE" || true
  if [ -n "$IMAGE_AVANT" ]; then
    echo "↩️  Retour à la version d'avant…"
    [ "$NEUVE" = "0" ] || mv "$SURCHARGE" "$SURCHARGE.refuse"
    docker tag "$SECOURS" "$NOM_IMAGE"
    docker compose up -d --no-build --force-recreate || true
    for i in 1 2 3 4 5 6; do
      sleep 5
      if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
        echo "   ✅ La version d'avant répond de nouveau. Envoie les journaux ci-dessus avant de recommencer."
        exit 1
      fi
    done
    echo "   ❌ La version d'avant ne répond pas non plus : docs/RUNBOOK.md, §2."
  fi
  exit 1
fi
