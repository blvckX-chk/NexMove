# Sécurité NexMove — ce qui est public, ce qui ne l'est pas

Le dépôt GitHub est **public**. Tout ce qui y est écrit doit être considéré comme connu de tous.

## Ce qui est volontairement public
| Élément | Risque |
|---|---|
| Vitrine `nexmove.blvckunlimited.space` (HTML statique) | aucun : pas de donnée utilisateur, pas de clé |
| Domaine de l'API `api-nexmove.blvckunlimited.space` | aucun seul : toutes les routes de données exigent une clé |
| `/health`, `/` de l'API | version et « WhatsApp configuré oui/non », rien d'autre |
| `admin.html` | une page vide sans la clé ; aucune clé ni donnée dans le fichier |
| Numéros du bot et de l'équipe, e-mail de contact | publiés exprès |

## Ce qui doit rester secret (jamais dans le dépôt)
`.env` de l'API et de l'infra : `FORGE_NEX_API_KEY`, `TELEGRAM_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`,
`WHATSAPP_TOKEN`, `MESSENGER_TOKEN`, `META_APP_SECRET`, clés des fournisseurs IA.
Un historique de 267 commits a été analysé (motifs de jetons Telegram, Meta, Google, OpenAI, Groq, etc.) : aucun secret réel trouvé.

## Ce qu'un fichier piégé peut atteindre (v4.92)
Le bot ouvre des PDF, des photos et des Word envoyés par des inconnus. Ils s'ouvrent dans un processus à part
(`api/atelier.py`), qui ne reçoit aucun secret et que le noyau empêche de voir la base, le bot et le réseau. Les tests
essaient chaque évasion pour de vrai (`tests/test_atelier.py`). L'API elle-même tourne sans droits d'administrateur
(`api/demarrer.py`).
Le verrou des fichiers demande un noyau 5.13 et l'option Landlock ; celui du réseau, un noyau 6.7. Sur un noyau plus
ancien, restent les plafonds de mémoire et de temps, et l'absence de secret. Pour savoir :
`docker exec forge-nex-api python -c "import atelier; print(atelier.verrou_du_noyau())"` (0 : aucun verrou ; 4 ou plus : les deux).

## Ce qu'un texte piégé peut obtenir (v4.94)

Aucune consigne ne rend un modèle d'IA incorruptible. On suppose donc qu'il peut se laisser prendre, et on borne ce que cela donne :

1. **Ce qu'il lance** : une liste d'actions sans effacement ni paiement (`_VALID_INTENTS`). Changer le profil demande un « oui ».
2. **Ce qu'il dit** : relu par `api/garde.py` avant l'envoi (secrets, argent, adresses jamais lues).
3. **Ce qu'il lit** : séparé de nos consignes, nettoyé du texte invisible, entre deux bornes tirées au hasard.
4. **Ce que la personne voit** : un avertissement et pas de note, quand un ordre écrit pour une IA est reconnu.

Limites connues : un ordre tourné autrement passe la reconnaissance (3 vus sur 14 phrases neuves). Un mensonge ordinaire (« organisme agréé »)
n'est pas un piège pour l'IA mais pour la personne : les signaux d'arnaque restent la défense. Les consignes du bot ne sont pas un secret,
ce dépôt est public.

## Qui entre, et où le bot va chercher (v4.95)

Les règles sont dans `api/portes.py`, les essais dans `tests/test_portes.py`.

- **Meta** : toute livraison est signée avec `META_APP_SECRET`. Sans cette clé, WhatsApp et Messenger sont fermés. Un message WhatsApp refusé
  reçoit 403 : Meta le garde et le renvoie pendant sept jours. Messenger reçoit « bien reçu », car il débranche un bot qui refuse
  pendant une heure ([documentation](https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks)).
- **Telegram** : un secret à chaque livraison, choisi (`TELEGRAM_WEBHOOK_SECRET`) ou tiré du jeton du bot.
- **Taille** : 64 Ko sans clé API, 4 Mo pour un webhook, 26 Mo avec la clé. Un fichier reçu s'arrête à 20 Mo pendant le téléchargement.
- **Rythme** : 20 messages et 30 fichiers par minute et par personne, pour tous les workers ensemble.
- **Liens collés et pièces jointes Messenger** : une adresse interne est refusée, à chaque redirection. On se connecte à l'adresse vérifiée,
  sans redemander le nom ; le certificat reste contrôlé pour le nom.

Reste connu : la limite par adresse IP (120 par minute) se compte encore dans chaque worker. Elle ne protège que les pages publiques, et
l'écrire en base donnerait à un inconnu le moyen de la charger.

## La clé API (`FORGE_NEX_API_KEY`)
Elle protège les sessions utilisateurs (`/api/session/…`), les statistiques, les contacts et le **broadcast**.
- L'ancienne valeur d'exemple `forge_nex_secret_2026` a été publiée dans le dépôt (docs, `.env.example`,
  workflows n8n). Depuis la v3.95, **l'API la refuse** (réponse 503) même si elle est configurée.
- Sans clé, l'API refuse aussi `/api/*` dès qu'un canal (Telegram, WhatsApp, Messenger) est configuré.
- Au démarrage, l'admin reçoit une alerte si la clé est absente, publique ou trop courte.

### Changer la clé (sur le serveur)
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"     # génère une clé
# la coller dans le .env de l'API : FORGE_NEX_API_KEY=...
# si n8n tourne encore : même valeur dans le .env de l'infra : FORGE_NEX_KEY=...
./scripts/deploy.sh
```
Puis, dans le panneau admin, saisir la nouvelle clé.

**Vérifier** que l'ancienne ne marche plus (doit afficher `503` ou `401`, jamais `200`) :
```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "X-Forge-Nex-Key: forge_nex_secret_2026" \
  https://api-nexmove.blvckunlimited.space/api/admin/stats
```

## Dépendances
Les versions sont **figées** (reproductibilité) et **auditées à chaque PR** par le job CI
`audit` (`pip-audit`). Une faille connue dans une dépendance de production fait échouer la CI.
Dependabot propose une mise à jour groupée chaque semaine.

> Pourquoi ça compte ici : `Pillow` lit les **photos de CV envoyées par des inconnus**,
> `starlette` traite **chaque requête HTTP**, `python-multipart` analyse les **fichiers
> téléversés**. Au 22/11/2026, ces trois paquets cumulaient **68 failles connues** ; ils ont
> été mis à jour. Les versions en place sont dans `api/requirements.txt`, et nulle part ailleurs.

Vérifier à la main :
```bash
pip install pip-audit && pip-audit -r api/requirements.txt
```

## Autres protections en place
- Documentation interactive de l'API (`/docs`) désactivée par défaut.
- Panneau admin : toutes les valeurs venant des utilisateurs sont échappées ; la clé est gardée
  dans l'onglet seulement (oubliée à sa fermeture).
- Source marketing `/start src_…` réduite à `[A-Za-z0-9_-]`.
- Vitrine : en-têtes de sécurité (`web/_headers`) : HTTPS forcé (HSTS), pas d'intégration dans une
  autre page, CSP limitant scripts/connexions au site et à l'API, admin non indexé et non mis en cache.
- Verify tokens Meta : choisir un mot à soi (`WHATSAPP_VERIFY_TOKEN`, `MESSENGER_VERIFY_TOKEN`) plutôt que
  la valeur par défaut `nexmove_verify` (risque faible : ce jeton sert seulement à la poignée de main Meta).
