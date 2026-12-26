# Sauvegarde et restauration

Sans sauvegarde, un disque perdu = **toutes les données utilisateurs perdues définitivement**
(profils, CV analysés, candidatures, abonnements). C'est le seul incident dont on ne peut pas
se remettre. Ces scripts existent pour ça.

## Mise en place (une seule fois, sur le serveur)

```bash
cd ~/infra/nexmove-src

# 1. Phrase secrète de chiffrement
python3 -c "import secrets; print(secrets.token_urlsafe(24))" > ~/.nexmove-backup-pass
chmod 600 ~/.nexmove-backup-pass
cat ~/.nexmove-backup-pass      # ⚠️ NOTE-LA dans ton gestionnaire de mots de passe
```

> ⚠️ **Sans cette phrase, les sauvegardes sont irrécupérables.** Elle ne doit pas exister
> *uniquement* sur le serveur : si tu perds le serveur, tu perds aussi la phrase, donc tout.

```bash
# 2. Première sauvegarde
./scripts/backup.sh
```

```bash
# 3. Automatiser (tous les jours à 3h17)
(crontab -l 2>/dev/null; echo "17 3 * * * /root/infra/nexmove-src/scripts/nex-cron.sh sauvegarde >> /root/backup.log 2>&1") | crontab -
```

**Savoir que ça marche** (v4.82) : le script dit au bot comment il a fini. `/stats` affiche l'âge de la
dernière sauvegarde, sa taille, et si une copie existe hors du serveur. Un échec, ou plus rien depuis
30 heures : l'administrateur reçoit une alerte sur Telegram. Une ancienne ligne qui lance `backup.sh`
directement marche aussi ; il ne faut pas garder les deux.

## Ce que contient l'archive
`sessions.db` (toutes les données), `.env` (**tous les secrets de production**) et
`docker-compose.yml`. Chiffrée en AES-256, droits `600`.

Volontairement **exclus** : les fichiers déposés par les utilisateurs (volumineux, et
reconstituables — ils peuvent renvoyer leur CV).

## La règle qui compte : sortir l'archive du serveur
Une sauvegarde qui dort à côté de la base ne protège **que** d'une bêtise logicielle, pas de la
perte du serveur. Depuis la v4.82, `backup.sh` copie chaque archive ailleurs, tout seul, dès qu'un
endroit est indiqué.

**Dans l'Union européenne, obligatoirement** : le site dit que les données y sont stockées, sauvegardes
comprises. Un Google Drive personnel ne permet pas de le garantir. Le réglage conseillé est
**Cloudflare R2** : le compte existe déjà (site et tunnel), 10 Go par mois sont gratuits, et l'Union
européenne se choisit à la création. Cloudflare demande une carte à l'activation.

1. Tableau de bord Cloudflare, **R2 object storage**, **Create bucket**. Nom : `nexmove-sauvegardes`.
   Sous **Location**, **Specify jurisdiction**, puis **European Union**. Ce choix ne se change plus.
2. Dans le bucket, **Settings**, deux règles :
   - **Object Lifecycle Rules** : effacer les objets après **29 jours** (la page de confidentialité promet 30) ;
   - **Bucket lock rules** : garder les objets **14 jours**. Même un serveur piraté ne peut pas les effacer avant.
3. Page R2, **Account Details**, **API Tokens**, **Manage** : un jeton **Object Read & Write**, limité à ce
   bucket. La clé secrète ne s'affiche qu'une fois : garde la page ouverte.
4. Sur le serveur, en remplaçant les trois valeurs par les tiennes (jamais dans une conversation ni un ticket) :

```bash
apt-get install -y rclone && mkdir -p ~/.config/rclone && nano ~/.config/rclone/rclone.conf
```
```ini
[r2]
type = s3
provider = Cloudflare
access_key_id = TON_ACCESS_KEY_ID
secret_access_key = TA_SECRET_ACCESS_KEY
endpoint = https://TON_ACCOUNT_ID.eu.r2.cloudflarestorage.com
no_check_bucket = true
```
```bash
chmod 600 ~/.config/rclone/rclone.conf
echo "r2:nexmove-sauvegardes" > ~/.nexmove-backup-remote
~/infra/nexmove-src/scripts/nex-cron.sh sauvegarde     # doit finir par « copiée et vérifiée »
```

5. Ajouter R2 au tableau des prestataires de `web/confidentialite.html` (§4) le jour où la copie est active.

Le script n'efface jamais rien hors du serveur : ce sont les règles du bucket qui le font. Un autre
hébergeur convient si `rclone` le connaît et si les données restent dans l'Union européenne.

## Restaurer

Le serveur est perdu ? Sur le nouveau, après le réglage de `rclone` ci-dessus et la phrase secrète :
`rclone copy r2:nexmove-sauvegardes ~/nexmove-backups --max-age 3d`, puis la suite.

```bash
# 1. Regarder ce que contient la dernière sauvegarde (n'écrit RIEN)
./scripts/restore.sh

# 2. Restaurer pour de vrai
cd ~/infra/forge-nex-api && docker compose down
cd ~/infra/nexmove-src && ./scripts/restore.sh --oui
cd ~/infra/forge-nex-api && docker compose up -d
```

Garde-fous : l'archive est vérifiée avant d'écrire, le conteneur doit être arrêté (restaurer
sous une base ouverte la corromprait), et l'état actuel est copié dans
`avant-restauration-<date>/` avant tout écrasement — on peut toujours revenir en arrière.

**Après une restauration** : ce qui s'est passé entre l'archive et la panne est perdu, 24 heures au plus.
Un compte supprimé dans ces heures-là est donc revenu, et rien ne dit lequel : la personne devra renvoyer
`/supprimer`. Effacer aussi `avant-restauration-<date>/` une fois le service vérifié.

## Vérifications
- La sauvegarde **se teste elle-même** : elle rouvre l'archive, contrôle l'intégrité SQLite et
  compte les sessions. Elle échoue plutôt que de laisser une archive douteuse.
- `tests/test_backup.py` rejoue en CI le cycle complet : sauvegarde → base détruite →
  restauration → données vérifiées.
- À faire une fois par trimestre, à la main : restaurer dans un dossier de test
  (`NEXMOVE_DEPLOY_DIR=/tmp/essai ./scripts/restore.sh --oui`) pour confirmer que **ta** phrase
  secrète fonctionne toujours.

## En cas d'incident
1. Ne pas réinstaller par-dessus : d'abord `./scripts/restore.sh` (inspection seule).
2. Arrêter le conteneur, restaurer, redémarrer.
3. Vérifier : `curl -s https://api-nexmove.blvckunlimited.space/health`
