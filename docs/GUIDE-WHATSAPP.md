# NexMove — Guide de mise en service WhatsApp Cloud API

> 📘 **Guide de tâche** · dernière modification : octobre 2026. Vue d'ensemble du système : [ETAT-ACTUEL.md](ETAT-ACTUEL.md).

Le **code est prêt** (channels.py + endpoints webhook + parseur photos/documents/boutons/vocaux). Il ne
reste qu'à faire la **config côté Meta** — ~30 min. Suis les étapes dans l'ordre.

> ✅ **App déjà créée** : « NexMove » — ID `1590553112520815`, portefeuille **BlvckUnlimited**, mode
> *Développement*. Tu peux donc **sauter les étapes 1 et 2** et aller directement à l'étape 3 (récupérer
> les clés). Les étapes 1–2 restent documentées au cas où.

---

## 0. Ce qui est déjà fait côté NexMove

- ✅ Envoi de messages texte, boutons, PDF/DOCX/images (`wa_text`, `wa_menu`, `wa_document`)
- ✅ Réception : texte, boutons (button_reply / list_reply), documents PDF/Word, **photos** (analyse
  vision Gemini), **notes vocales** (transcription Gemini), rejet poli vidéo/sticker
- ✅ Traitement **en tâche de fond** (réponse immédiate à Meta → pas de timeout/retry) + vérification
  **signature X-Hub-Signature-256** avec `META_APP_SECRET`
- ✅ Endpoints webhook : `GET /webhook/whatsapp` (verify) et `POST /webhook/whatsapp` (messages)
- ✅ Menus, /commands, procédures, outils, tout fonctionne — c'est le même code métier que Telegram

---

## 1. Créer un compte Meta Developers (5 min)

1. Va sur **https://developers.facebook.com/** → connecte-toi avec ton compte Facebook.
2. Complète ton profil dev (nom, email pro, pays).
3. Accepte les conditions.

---

## 2. Créer une App WhatsApp Business (5 min)

1. Sur **My Apps** → **Create App** → choisis **Business** comme type.
2. Nom de l'app : `NexMove` (ou ce que tu veux). Email de contact.
3. Après création, sur le tableau de l'app → **Add Products** → **WhatsApp** → **Set Up**.
4. Meta te demande de créer/lier un **Meta Business Portfolio** (portefeuille pro) — accepte, remplis ton
   entreprise (peut être un nom perso pour débuter).

---

## 3. Récupérer tes clés (2 min)

Dans le menu gauche → **WhatsApp** → **API Setup**. Tu vois :

- **Access token (temporaire)** — long jeton `EAAxxxxxxxxx...` valable **24 h**. Copie-le → ce sera ton
  `WHATSAPP_TOKEN` pour les tests.
- **Phone number ID** (sous « From ») — un nombre à ~15 chiffres. C'est ton `WHATSAPP_PHONE_ID`.
- **Test number** (colonne « From ») : Meta te fournit un numéro de test gratuit. Ne pas s'en servir pour le
  grand public.

> 🔒 **Pour la production (plus tard)** : il faut un **System User** dans le Business Portfolio → génère
> un **token permanent** avec les permissions `whatsapp_business_messaging` + `whatsapp_business_management`.
> Sans ça, tu devras régénérer le token toutes les 24 h.

---

## 4. Configurer NexMove (2 min)

Sur ton VPS, édite `.env` :

```bash
cd ~/infra/forge-nex-api
nano .env
```

Ajoute (ou remplace) :

```bash
WHATSAPP_TOKEN=EAAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx     # le jeton copié à l'étape 3
WHATSAPP_PHONE_ID=123456789012345                        # le Phone number ID
WHATSAPP_VERIFY_TOKEN=nexmove_verify                     # secret partagé avec Meta (au choix)
META_APP_SECRET=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx         # obligatoire, voir ci-dessous
```

> 🔒 **`META_APP_SECRET`** (obligatoire depuis la v4.95) : Meta **signe** chaque livraison. Sans cette clé, on ne peut pas
> vérifier que le message vient de Meta, et WhatsApp reste fermé. `deploy.sh` refuse de déployer tant qu'elle manque.
> Où le trouver : **Meta > Paramètres de l'app > De base > Clé secrète** (App Secret).

Puis :

```bash
docker compose up -d --build
curl -s http://localhost:8000/health | python3 -m json.tool | grep whatsapp
# doit afficher : "whatsapp_configured": true
```

---

## 5. Ajouter un testeur (2 min)

Meta bride le numéro de test : seuls les numéros **ajoutés à la whitelist** reçoivent les messages du bot.

- Toujours dans **API Setup** → section **Recipient phone numbers** → **Add phone number**.
- Ajoute ton numéro perso (format international, ex. `+229...`). Meta t'envoie un code par WhatsApp, tu le
  saisis dans l'interface pour confirmer.

---

## 6. Brancher le webhook (5 min) — le point le plus délicat

Meta va **appeler ton API** à chaque message reçu. Il faut lui donner ton URL publique **fixe** (le
tunnel nommé — voir `docs/DOMAINE-ET-TUNNEL.md`).

- Menu gauche → **WhatsApp** → **Configuration** → **Webhook** → **Edit**.
- **Callback URL** : `https://api-nexmove.blvckunlimited.space/webhook/whatsapp`
- **Verify token** : `nexmove_verify` (exactement la même valeur que `WHATSAPP_VERIFY_TOKEN` dans `.env`)
- Clique **Verify and save**.

Si tu vois « Verified ✓ » → parfait. Sinon → **check `docker logs forge-nex-api | tail`** et vérifie que
`https://api-nexmove.blvckunlimited.space/health` répond bien de l'extérieur.

Puis, juste en dessous, **Webhook fields** → clique **Manage** et **coche** :
- `messages` ✅ (obligatoire — c'est là que passent les vrais messages)

Optionnels (à ignorer au début) : `message_template_status_update`, `account_update`.

---

## 7. Premier test (1 min)

Depuis ton **compte perso WhatsApp** (le numéro ajouté à l'étape 5) → envoie **« bonjour »** au **numéro
de test** fourni par Meta.

Résultat attendu : le bot te répond avec le message d'accueil (« envoie ton CV… »).

Vérifs :

```bash
docker logs forge-nex-api --tail 20
# aucune ligne "ERROR" (les journaux ne montrent ni message ni numéro, c'est voulu)
```

**Teste ensuite** :
- Envoie un PDF (📎 → Document) → analyse OK
- **Envoie une photo de CV** (directement 📸) → analyse via vision Gemini ✅
- **Envoie une note vocale** → le bot la transcrit et répond au contenu ✅
- Tape `/version` → doit afficher la version

---

## 8. Passer en production (plus tard)

Quand tu es prêt à ouvrir à tout le monde :

1. **Business Verification** (Meta) — vérifie ton entreprise avec des documents.
2. **Numéro WhatsApp perso** → dédié à ton bot (pas le numéro de test).
3. **Token permanent** via System User (voir note § 3).
4. **App Review** — nécessaire pour toucher > 250 users. Meta relit ton flow et valide.
5. **Templates de notifications** — obligatoires pour envoyer un message > 24 h après la dernière interaction
   utilisateur (contrainte Meta). À créer dans **Message Templates**.

---

## Relancer après 24 h

Une personne qui n'a plus écrit depuis 24 h ne peut recevoir qu'un modèle approuvé. Le bot sait l'envoyer (v4.99.10) ; il attend que tu le fasses
approuver. Meta Business Suite, **Gestionnaire WhatsApp**, **Modèles de messages**, **Créer un modèle**.

| Champ | À mettre |
|---|---|
| Catégorie | Marketing |
| Nom | `offres_en_attente` |
| Langue | Français |
| Corps | `Bonjour, NexMove a mis de côté {{1}} depuis notre dernier échange. Appuie sur un bouton pour lire la liste, ou pour ne plus recevoir ce message.` |
| Exemple pour `{{1}}` | `3 nouvelles offres` |
| Bouton 1, réponse rapide | `Voir les offres` |
| Bouton 2, réponse rapide | `Ne plus recevoir` |

L'ordre des deux boutons compte : le premier montre, le second arrête. Une fois le modèle marqué « Actif », dans le `.env` du serveur :
`WHATSAPP_MODELE=offres_en_attente`, puis `./scripts/deploy.sh`.

**Qui le reçoit** : une personne qui a accepté nos actualités, qui se tait depuis 3 à 60 jours, et pour qui des offres attendent. Au plus une fois par semaine, trois
fois de suite, puis plus rien tant qu'elle n'a pas réécrit. **Ce que cela coûte** : 0,0225 $ l'unité, 100 par mois au plus (`WHATSAPP_MODELE_PAR_MOIS`).
Il faut un moyen de paiement chez Meta.

---

## Dépannage rapide

| Symptôme | Cause probable | Fix |
|---|---|---|
| Webhook « Verify failed » | `WHATSAPP_VERIFY_TOKEN` ≠ celui saisi sur Meta | Aligner les deux, `docker compose up -d --build` |
| Bot ne répond pas | Numéro pas dans la whitelist (étape 5) | Ajouter le numéro |
| `whatsapp_configured: false` sur `/health` | `.env` pas rechargé | Rebuild : `docker compose up -d --build` |
| Erreur 401 dans les logs | Token expiré (>24 h avec token temp) | Régénérer le token dans API Setup, ou passer au token permanent |
| Erreur 190 | Token invalide/révoqué | Idem — régénérer |
| Photo/CV en photo ignoré | Code < v2.29.0 | Déployer v2.29+ |

---

## Coûts

Règles en vigueur depuis le **1er octobre 2026**, lues sur la page de Meta le 25/12/2026 :

- **Réponses du bot** (messages libres, dans les 24 h après le dernier message de la personne) : **1 000 gratuites
  par mois et par numéro**, comptées par message remis. Une réponse coupée en trois compte trois fois. Le compteur
  repart à zéro chaque mois.
- **Au-delà, sans moyen de paiement enregistré, Meta ne remet plus les messages** : le bot devient muet sur
  WhatsApp jusqu'au mois suivant. La carte (Visa ou Mastercard, Bénin accepté) s'ajoute dans Meta Business Suite :
  Paramètres, Facturation et paiements, Comptes de messagerie. Le bot alerte l'administrateur si Meta signale
  un problème de paiement (v4.79).
- **Où en est le mois** : `/stats` (v4.80), et chez Meta : Business Suite, Plus d'options, Gestionnaire WhatsApp,
  Statistiques.
- **Après 24 h sans message de la personne** : seulement un modèle approuvé par Meta, toujours payant. Pour le
  Bénin (tarif « Rest of Africa », le même au 1er janvier 2027) : 0,0225 $ par message marketing remis,
  0,004 $ par message utilitaire. Une réponse au-delà des 1 000 gratuites coûte 0,004 $.
- **Sans modèle, rien n'est perdu** (v4.81) : offres, rappels de date limite, annonces de recruteurs et réponses de
  l'équipe attendent que la personne réécrive, puis partent en un seul message après sa réponse.

---

## Ce que Meta change en 2026 et 2027

- **Numéro caché** : une personne peut prendre un nom d'utilisateur WhatsApp. Si elle n'a pas écrit depuis 30 jours,
  Meta n'envoie plus son numéro, seulement un identifiant (`BJ.` suivi de chiffres). Le bot relie les deux dès qu'il
  les voit ensemble, et sait répondre à un identifiant seul (v4.81).
- **Version de l'API** : v25.0, écrite une seule fois dans `api/channels.py` (`GRAPH`). Meta l'arrête le
  29 juillet 2028. Le bot prévient l'administrateur 60 jours avant.
- **Services d'IA** : les conditions de WhatsApp Business (article 4.7) interdisent les services dont l'IA est la
  fonction principale, sauf dans certains pays. Le Bénin n'y est pas (liste du 15 décembre 2026). Meta décide seul
  de ce qui est « principal ». S'il classe un message ainsi, l'administrateur est prévenu (v4.81).
- Pour tes tests : **0 €** tant que tu restes sur le numéro de test avec ta whitelist.

Voir : https://developers.facebook.com/docs/whatsapp/pricing
