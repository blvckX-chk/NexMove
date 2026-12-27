# Runbook — quand ça casse, et quand personne n'est là

> 📘 **Guide de tâche** · 22 novembre 2026 · **à jour**.
> Écrit pour être suivi **par quelqu'un d'autre que la personne qui a construit NexMove**, un
> jour où elle est injoignable. Vue d'ensemble : [ETAT-ACTUEL.md](ETAT-ACTUEL.md).

## 0. Les 3 choses à savoir avant tout

1. **Le bot est muet ?** → §2. **Le site est down ?** → §3. **Données perdues ?** → §4.
2. **Rien ne se répare en modifiant le code en urgence.** Presque toutes les pannes viennent
   d'un secret manquant, d'un tunnel arrêté ou d'un conteneur qui ne démarre pas.
3. **Ne jamais pousser directement sur `main`** : la CI est obligatoire, et elle existe parce
   qu'une fusion sans tests a déjà mis la production à terre (v3.96).

**Qui prévient ?** Le bot, sur Telegram, tant qu'il vit : tâche planifiée absente, sauvegarde en échec, disque,
base, site, messages que Telegram ne livre plus (v4.82). S'il est mort, c'est la vigie, chez Cloudflare : elle le
regarde toutes les cinq minutes et prévient sur Telegram en six minutes environ (v4.92). Une seconde vigie, chez
GitHub, ouvre un ticket, donc un e-mail. Elle ne passe que quelques fois par jour : cinq passages relevés en 26 heures,
au lieu de quatre par heure.

### La vigie : à brancher une fois

Elle se publie avec le site, mais elle a besoin de deux secrets pour écrire sur Telegram. Tant qu'ils manquent, `/stats`
affiche « ne peut prévenir personne ».

1. Sur Telegram, ouvrir `@BotFather`, envoyer `/newbot` et créer un petit bot réservé aux alertes. Son jeton ne donne
   accès à rien d'autre : ne pas réutiliser celui de NexMove.
2. Ouvrir ce nouveau bot et appuyer sur *Démarrer*, sinon il n'a pas le droit d'écrire.
3. Dans Cloudflare : *Workers & Pages* → `nexmove` → *Settings* → *Variables and Secrets*. Ajouter deux entrées de type
   **Secret** : `VIGIE_TELEGRAM_TOKEN` (le jeton du nouveau bot) et `VIGIE_CHAT_ID` (l'identifiant Telegram de
   l'administrateur, celui de `ADMIN_CHAT_ID` dans le `.env`, ou la réponse de NexMove à `/id`).
4. Dans les cinq minutes, le nouveau bot écrit « La vigie de NexMove est branchée ». Sans ce message, revoir l'étape 2.

## 1. Où se trouve quoi

| Quoi | Où |
|---|---|
| Code source | `https://github.com/blvckX-chk/NexMove` (public) |
| Sur le serveur, dépôt | `~/infra/nexmove-src` |
| Sur le serveur, déploiement | `~/infra/forge-nex-api` — contient **`.env`** et **`data/`** |
| Base de données | `~/infra/forge-nex-api/data/sessions.db` |
| Sauvegardes chiffrées | `~/nexmove-backups/` |
| Phrase secrète des sauvegardes | `~/.nexmove-backup-pass` **et** le gestionnaire de mots de passe du propriétaire |
| Tunnel (URL publique) | `cloudflared`, lancé par `scripts/nexmove-named-tunnel.sh` (crontab `@reboot`) |

## 2. Le bot ne répond plus

Dans l'ordre, sans sauter d'étape :

```bash
# a) L'API répond-elle ?
curl -s https://api-nexmove.blvckunlimited.space/health
```
- **Réponse JSON avec une version et `"status":"ok"`** → l'API va bien, le problème est côté canal (voir e).
- **`degrade`** → le bot tourne et connaît un souci : l'alerte est sur Telegram, le détail dans `/stats`.
- **`panne`** (code 503) → la base ne répond plus : disque plein, ou §4.
- **Pas de réponse** → continuer.

```bash
# b) Le conteneur tourne-t-il ?
docker ps --filter name=forge-nex-api
cd ~/infra/forge-nex-api && docker compose logs --tail=50
```
Les pannes déjà vues et leur cause :

| Dans les logs | Cause | Correction |
|---|---|---|
| `data/ n'a pas pu être rendu au compte nexmove` | le conteneur n'a pas le droit de changer le propriétaire de `data/` ; l'API tourne quand même, en administrateur | vérifier `cap_add` dans `docker-compose.override.yml`, puis redéployer |
| `unable to open database file` ou `readonly database` | un fichier de `data/` appartient à un autre compte | `docker compose restart` : le démarrage rend `data/` au bon compte |
| `[atelier] … arrêté : -9` | un fichier reçu dépassait la mémoire ou le temps permis ; la personne a été prévenue, le bot n'a rien senti | rien à faire |
| `ModuleNotFoundError` | un fichier n'a pas été copié au déploiement | `cd ~/infra/nexmove-src && git pull && ./scripts/deploy.sh` |
| `Clé API non configurée` (503) | `FORGE_NEX_API_KEY` vide dans `.env` | voir [SECURITE.md](SECURITE.md) |
| le conteneur redémarre en boucle | erreur au démarrage | lire les 50 dernières lignes, c'est écrit dedans |
| `[acces] … refuse l'accès`, ou l'alerte Telegram 🔑 | la clé du service nommé est refusée, expirée ou au bout de son offre | corriger la valeur dans `.env`, puis `docker compose up -d` ; le bot annonce le retour tout seul |
| alerte 🚨 « à regarder » : une tâche qui « n'a plus rien » ou « jamais vue » | sa ligne manque dans le crontab, ou l'API était arrêtée à cette heure | `crontab -l`, comparer à l'en-tête de `scripts/nex-cron.sh`, puis lancer la tâche à la main |
| alerte 🚨 « La base ne s'écrit plus » | disque plein, ou base abîmée | `df -h`, libérer (`docker system prune -af`) ; sinon §4 |
| alerte ⚠️ « message(s) non traité(s) » | un message a échoué deux fois, peut-être en faisant tomber le serveur | chercher `[boite]` et l'erreur juste avant dans les logs |

**Suivre une personne dans les journaux.** Ils ne montrent aucun numéro : chacun y porte un nom de code stable.
Pour trouver celui d'un numéro WhatsApp ou d'un identifiant Telegram :

```bash
docker exec forge-nex-api python -c "import journal; print(journal.pseudo('22901000000'))"   # -> u:1a2b3c4d
docker logs forge-nex-api 2>&1 | grep u:1a2b3c4d
```
Le nom de code change si `FORGE_NEX_API_KEY` change.

```bash
# c) Le tunnel est-il debout ? (API vivante en local mais injoignable de l'extérieur)
curl -s http://127.0.0.1:8000/health      # si ça répond ici mais pas dehors -> tunnel
pgrep -a cloudflared || ~/infra/nexmove-src/scripts/nexmove-named-tunnel.sh &
```

```bash
# d) Redémarrage complet (sans perte de données : data/ et .env ne sont pas touchés)
cd ~/infra/forge-nex-api && docker compose up -d --build
```

**e) L'API va bien mais le bot reste muet sur Telegram** → le webhook a sauté :
```bash
curl -s "https://api.telegram.org/bot<TELEGRAM_TOKEN>/getWebhookInfo"
```
S'il est vide ou pointe ailleurs, le redéclarer (commande admin `/setwebhook` dans le bot,
ou voir [INSTALLATION.md](INSTALLATION.md) §5).

### Un canal ne reçoit plus rien (v4.95)
L'administrateur reçoit « 🔒 Une livraison WhatsApp a été refusée », ou `deploy.sh` s'arrête sur `META_APP_SECRET`.

1. **WhatsApp ou Messenger** : la clé secrète du `.env` manque ou n'est pas celle de l'app. developers.facebook.com, ton app, Paramètres
   de l'app, De base, Clé secrète. Corriger `META_APP_SECRET`, puis `docker compose up -d --force-recreate`.
   WhatsApp renvoie seul les messages refusés pendant sept jours. Messenger ne les renvoie pas.
2. **Telegram** : si `TELEGRAM_WEBHOOK_SECRET` est vide, le bot redonne son secret à Telegram en dix minutes au plus. S'il est rempli, il doit
   être celui donné à Telegram. Le plus simple est de le vider et de relancer le conteneur.

## 3. La vitrine est inaccessible
Elle est servie par Cloudflare, indépendamment du serveur : **le bot peut très bien
fonctionner pendant que le site est down, et inversement.** Vérifier le build du projet
`nexmove` dans Cloudflare (Workers & Pages). Une nouvelle fusion sur `main` relance la
publication.

## 4. Données perdues ou base corrompue
→ [SAUVEGARDE.md](SAUVEGARDE.md). En résumé, **arrêter le conteneur avant de restaurer** :
```bash
cd ~/infra/forge-nex-api && docker compose down
cd ~/infra/nexmove-src && ./scripts/restore.sh          # inspection, n'écrit rien
cd ~/infra/nexmove-src && ./scripts/restore.sh --oui    # restauration réelle
cd ~/infra/forge-nex-api && docker compose up -d
```
L'état d'avant restauration est conservé dans `avant-restauration-<date>/`.

## 5. Le serveur est perdu (incendie, résiliation, disque mort)
1. Louer un VPS, installer Docker, créer un utilisateur.
2. `git clone https://github.com/blvckX-chk/NexMove.git ~/infra/nexmove-src`
3. Récupérer **une sauvegarde** (hors serveur) et la restaurer : elle contient la base **et**
   le `.env` complet. → [SAUVEGARDE.md](SAUVEGARDE.md)
4. Refaire le tunnel nommé → [DOMAINE-ET-TUNNEL.md](DOMAINE-ET-TUNNEL.md)
5. Redéclarer les webhooks (Telegram, et Meta si WhatsApp/Messenger sont actifs).
6. `./scripts/deploy.sh`, puis vérifier `/health`.

> Sans la **phrase secrète** des sauvegardes, l'étape 3 est impossible. C'est le point de
> défaillance unique du système : elle doit exister ailleurs que sur le serveur.

## 6. Accès de secours — à préparer AVANT d'en avoir besoin

C'est le point que personne ne traite à temps. Si le propriétaire est injoignable, il faut
qu'une **deuxième personne de confiance** puisse accéder à ces éléments :

| Accès | Pourquoi c'est bloquant |
|---|---|
| Compte GitHub (ou un collaborateur avec droits d'écriture) | sans lui, aucune correction ne peut être déployée |
| SSH du serveur | sans lui, aucune intervention |
| Compte Cloudflare | domaine, tunnel et vitrine en dépendent |
| **Phrase secrète des sauvegardes** | sans elle, les sauvegardes sont du bruit chiffré |
| Compte Telegram administrateur (`@BotFather`) | jeton du bot, alertes |
| Comptes des fournisseurs d'IA | renouvellement des clés |

**Moyen simple et suffisant** : un gestionnaire de mots de passe avec un contact de confiance
et un accès d'urgence (la plupart en proposent un, avec délai de carence). À défaut, une
enveloppe scellée chez une personne de confiance, mise à jour à chaque rotation de clé.

**À faire dès maintenant, dans l'ordre d'importance :**
1. La phrase secrète des sauvegardes est-elle ailleurs que sur le serveur ? Si non, c'est
   l'action la plus urgente du projet — plus urgente que n'importe quel correctif de code.
2. Une sauvegarde a-t-elle été copiée hors du serveur cette semaine ?
3. Une deuxième personne peut-elle accéder au serveur et à GitHub ?

## 7. Vérifier que tout va bien (2 minutes)
```bash
curl -s https://api-nexmove.blvckunlimited.space/health        # version attendue
curl -s -o /dev/null -w "%{http_code}\n" https://nexmove.blvckunlimited.space/
ls -lt ~/nexmove-backups/ | head -3                            # sauvegarde récente ? (`/stats` le dit aussi)
```
Et dans Telegram : écrire `bonjour` au bot — c'est le seul test qui prouve que la chaîne
complète fonctionne.
