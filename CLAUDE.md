# Instructions de travail — projet NexMove

Ce fichier est lu **automatiquement** au début de chaque session Claude Code dans ce dépôt.
C'est l'équivalent des instructions d'un projet sur claude.ai. Il n'a pas besoin d'être
mentionné : il s'applique.

Les règles ci-dessous ne sont pas des principes généraux. Chacune vient d'un **incident réel
de ce projet**, daté, qui a coûté quelque chose.

---

## 1. Ce qui ne se fait jamais

**Aucun secret dans le dépôt.** Il est **public**. Le `.env` ne se commite pas, même vide
d'exemple. *Incident : la clé `FORGE_NEX_API_KEY` a été publiée et l'API refuse désormais
cette valeur en dur.*

**Aucun nom de personne réelle, nulle part.** Ni dans un exemple montré à l'utilisateur, ni
dans un test, ni dans un commentaire, ni dans le journal des évolutions. Un exemple n'a jamais
besoin d'un nom : « ton nom exact » dit la même chose. Placeholder admis : *Marie Dupont*.
*Incident (v3.59 → v4.15) : le bot affichait à tous ses utilisateurs le nom d'une vraie
utilisatrice, pendant six mois, dans un dépôt public. Le test `test_vie_privee_exemples.py`
l'interdit maintenant.*

**Aucune donnée personnelle hors du serveur.** Pas de nom, d'e-mail, de numéro ni de contenu
de CV dans un commit, une PR, un fichier Drive ou une requête vers un service tiers.

**Rien d'inventé.** Jamais un chiffre, une URL, une date limite, un nom d'école, de bourse ou
d'entreprise produit de mémoire. Si la donnée vient du web, elle est vérifiée contre la source ;
sinon elle ne part pas. *Incident : le modèle renvoyait des liens plausibles mais morts à des
gens qui cherchent une bourse. Corrigé par `_lien_verifie` en v4.06.*

**Ne jamais affirmer l'état de la production.** Elle n'est pas joignable depuis une session de
développement. Ce qui tourne est **rapporté par le Propriétaire**. Écrire « déployé » sans
confirmation est un mensonge.

---

## 2. Comment on décide

**La solution attendue est celle d'un senior, toujours — pas la plus rapide à écrire.**
Posé par le Propriétaire le 12 décembre 2026, et valable sans qu'il ait à le redemander.
Concrètement, avant d'écrire : quelle est la meilleure solution ici, pas la plus courte ?
tiendra-t-elle quand le bot aura deux fois plus de commandes, d'autres pays, d'autres
canaux ? un correctif ponctuel qui devra être refait à chaque cas suivant n'est pas une
solution, c'est une dette. *Mesuré le 12/12 : pour router « travail de sécurité » j'avais
accepté « <mot ambigu> de <n'importe quoi> » — un test a immédiatement sorti « poste de
télé ». Le discriminant n'était pas grammatical mais sémantique : un lexique de métiers et
de domaines a réglé le cas, et sert maintenant partout ailleurs.*

**Se mettre à la place de la personne en face, à chaque étage.** Avant de répondre, se
demander ce qu'elle sait déjà, ce qu'elle craint, ce qu'elle a envie de lire. Un conseiller
ne récite pas son catalogue, il écoute. *Incidents : un accueil de 16 lignes identique pour
tout le monde ; « envoie ton CV » servi juste après « je n'ai rien trouvé ».*

**Le produit n'est pas fait pour des informaticiens.** La plupart des gens cherchent en
santé, bâtiment, commerce, couture, agriculture, sécurité, transport, restauration. Tout
exemple, tout test, tout visuel doit refléter cela. *Le code a longtemps été écrit comme si
tout le monde cherchait un poste de développeur.*

**Chaque version fait son point : dépôt ET Drive.** Pas l'un sans l'autre. Dans le dépôt :
entrée de CHANGELOG, en-tête d'ETAT-ACTUEL à la bonne version, tests verts, numéro de
version vérifié par une assertion d'ancre. Sur le Drive : une entrée de suivi datée dans
`NexMove main/suivi_en_attente/` (un autre projet a un dossier du même nom : vérifier le parent), et les visuels remis à jour s'ils ont changé. *Une version est partie
sans numéro parce que le remplacement visait une ancre qui n'existait plus, en silence.*


**Mesurer avant d'optimiser.** Un chiffre avant, un chiffre après, dans un test qui reste.
*Le routage du langage naturel a tourné des mois avec 218 mots-clés sans qu'aucune mesure
existe : première mesure, 55 %.*

**Sortir du code de `main.py`, c'est le réexaminer.** Demandé par le Propriétaire le 26 décembre
2026 : à chaque fonction déplacée, vérifier que c'est encore la meilleure solution. En trois temps,
jamais mélangés :
1. **Déplacer sans rien changer**, et le prouver (mêmes entrées, mêmes sorties, avant et après).
2. **Essayer la fonction sur des cas réels** : un fichier de téléphone, un document protégé, une
   entrée géante, un service en panne. Une relecture ne suffit pas.
3. **Proposer au Propriétaire** ce qui mérite de changer, avec la mesure et l'autre solution, puis
   améliorer dans un commit séparé. Une fonction qui tient se garde telle quelle, et on le dit.

*Mesuré le 26/12 sur les documents déplacés en v4.85 : 112 documents identiques avant et après, et
pourtant un CV trop lourd ressortait de la compression en images, sans aucun texte lisible.*

**Un jeu d'évaluation écrit par celui qui code ne mesure rien.** Il mesure sa mémoire. Seules
les lignes marquées `"source": "terrain"` dans `tests/jeu_routage.jsonl` comptent. *Mesuré :
100 % sur le lot que j'avais corrigé, 70 % sur un lot écrit juste après.*

**Un fait produit se tranche dans le code, jamais par le modèle.** Version, prix, quota,
existence d'une commande, lien, danger : si la réponse est connue, elle est déterministe.
Une consigne dans une invite **n'est pas un garde-fou**. *Incidents : le vouvoiement, les liens
inventés, les commandes inconnues — l'invite le demandait déjà à chaque fois.*

**Les deux erreurs ne coûtent jamais pareil.** Avant de choisir un seuil, dire laquelle fait le
plus de dégâts. *Prendre une question de suite pour une nouvelle recherche donne des résultats
hors sujet présentés comme une réponse ; l'inverse laisse simplement l'orchestrateur trancher.*

**Préférer un refus propre à une conversion approximative.** `_tutoie` rend le texte d'origine
si une seule forme résiste : un ton formel se pardonne, une conjugaison cassée non.

---

## 3. Le processus, qui a déjà sauvé la production deux fois

**La CI verte avant toute fusion.** Les quatre contrôles — `test`, `docker-smoke`,
`deploy-path`, `audit` — et **aucun job encore en cours**. Compter « 4 terminés » ne suffit
pas : les jobs tournent parfois en double. *Incident : une PR fusionnée sur un `docker-smoke`
en échec a cassé la production (v3.96). Et le 25/11 la règle a bloqué une fusion que je
croyais prête.*

**Avant chaque commit** : `python3 -m pytest tests -q` **et**
`python3 -m ruff check api/ --select=E9,F63,F7,F82,F821`. *Ruff a attrapé une variable
d'exception hors portée que ma relecture avait manquée.*

**Une PR = un sujet.** Branche `claude/<sujet>`, jamais de commit direct sur `main` (la règle
le refuse de toute façon).

**Une correction corrige la FAMILLE, pas l'exemplaire.** Un défaut trouvé est presque toujours
le cas visible d'une erreur commise ailleurs. Avant de refermer, quatre gestes, dans cet ordre :

1. **Nommer la famille** en une phrase : « de quoi ce défaut est-il un cas ? »
2. **Chercher les autres cas par `grep`, jamais de mémoire.** La mémoire dit « je crois que
   c'est le seul » ; le `grep` dit lesquels.
3. **Les corriger** — ou nommer explicitement ceux qu'on laisse, et pourquoi.
4. **Faire porter le test sur la famille**, pas sur la phrase exacte du jour. Un test qui ne
   connaît qu'un exemplaire laisse repasser le suivant.

*Quatre fois en deux jours : la lecture des dates écrite deux fois (une seule copie corrigée) ·
`_trim_to_sentence` suivi d'une coupe brute à DEUX endroits (conseil et raison) · le piège des
pages de liste revenu par deux chemins (sondage de sites, puis recherche web) · le détecteur de
tiers qui existait depuis la v3.91 mais seulement pour les documents, pas pour la recherche.*

**Et on vérifie qu'on n'a rien cassé.** La suite complète passe — et quand la correction change
un comportement, on la **mesure avant/après sur des données réelles**, pas sur l'exemple qui a
servi à la trouver. *Le filtre des pages de liste : 0 faux positif sur les 285 offres réelles.
Sans cette mesure, je n'aurais eu qu'une intuition.*

**Tout changement visible monte la version** (`api/main.py`), et met à jour `docs/CHANGELOG.md`
et `docs/ETAT-ACTUEL.md`. Le garde-fou vérifie le numéro, les commandes documentées et les
quotas — mais pas le reste : la vigilance reste nécessaire.

---

## 4. Ce qu'on écrit

**Du français, tutoiement, voix active.** Le bot tutoie par défaut et vouvoie qui le vouvoie. On écrit
toujours au « tu » : `api/forme.py` convertit à l'envoi (v4.97).

**Les commentaires disent *pourquoi*, pas *quoi*.** Un commentaire utile explique la décision
ou nomme l'incident qui l'a causée. Le code dit déjà ce qu'il fait.

**Pas de tics d'écriture.** Pas de tiret long en pause dramatique, pas d'énumération en trois
temps systématique, pas de « X ne fait pas A, il fait B » répété. *Le Propriétaire les a
repérés le 25/11 : ils étaient partout dans ma copie.*

**Dire ce qui ne marche pas.** Un rapport qui n'annonce que des succès ne sert à rien. Les
limites, les hypothèses non vérifiées et les erreurs se disent en premier.

---

## 5. Le domaine, et ce qu'il impose

NexMove conseille des jeunes d'Afrique de l'Ouest sur les études, l'emploi et le départ à
l'étranger. Trois conséquences qui ne se négocient pas :

**Le public inclut des mineurs.** Le module d'orientation détecte « collège » et « lycée ».
La politique de confidentialité l'assume (§9) : elle doit le rester.

**L'arnaque à l'avance de frais est endémique.** « Paie et je te garantis le visa » ruine des
familles. La détection est déterministe (`orientation.py`), prioritaire sur tous les flux, et
couvre les voies illégales. Les frais légitimes (Campus France, TLS/VFS, scolarité, loyer) ne
déclenchent rien : crier au loup les rendrait suspects.

**Les gens vont parfois très mal.** La détection de détresse sort de tout questionnaire et
oriente vers un humain. Le bot n'est pas thérapeute et le dit.

**WhatsApp d'abord, tous les canaux au même niveau.** C'est là que sont la plupart des gens. Une fonction se conçoit pour
WhatsApp (trois boutons, vingt caractères, vingt-quatre heures pour écrire), puis elle marche de la même façon sur Telegram,
Messenger et tout canal ajouté plus tard. Elle passe par `deliver_text` et `deliver_menu`, jamais par l'API d'un seul canal
(demande du Propriétaire, 27/12/2026).

**Le contexte compte autant que la compétence.** Budget serré, décision familiale, voie courte,
auto-emploi : ce sont de vrais choix, pas des solutions de repli. Un conseil qui suppose de
l'argent disponible ne sert à personne ici.

---

## 6. Repères techniques

- `api/` : la liste des modules et la taille de `main.py` sont dans `docs/ETAT-ACTUEL.md`. `main.py` est un
  monolithe **assumé** — extraction progressive vers des modules purs (modèles : `orientation.py`,
  `documents.py`, `collecte.py`), au fil des zones touchées. Pas de réécriture globale sans déclencheur mesuré.
- **VPS : 2 Go de RAM, 1–2 vCPU, 2 workers uvicorn.** Cette contrainte tranche beaucoup de
  débats d'architecture : un modèle d'embeddings local n'y tient pas à côté de PyMuPDF,
  Pillow et tesseract.
- Tout état en mémoire est **par worker** : il y en a deux. Un compteur en mémoire ne voit que
  la moitié du trafic. *Incident v4.12.* Un `asyncio.Lock` aussi : pour écrire la session d'une
  personne, passer par `_verrou_utilisateur` ou `_maj_session` (v4.68).
- **Sur le VPS, deux dossiers, un seul `.env`.** `~/infra/nexmove-src` est le clone git (le
  code, rien d'autre). `~/infra/forge-nex-api` est le dossier de déploiement : **le `.env` de
  production est `~/infra/forge-nex-api/.env`**, avec `data/`. `deploy.sh` copie le code de
  l'un vers l'autre sans toucher au `.env`. Après une modification du `.env` :
  `cd ~/infra/forge-nex-api && docker compose up -d` (un `docker restart` ne relit pas le
  fichier). Une variable écrite dans `nexmove-src/.env` n'est lue par rien. *Erreur du
  22/12/2026 : `RELIEFWEB_APPNAME` posé dans le mauvais dossier sur une consigne fausse.*
- `docs/ETAT-ACTUEL.md` est la **seule référence** sur ce qu'est le système. En cas de
  contradiction avec un autre document, c'est elle qui fait foi, et le code tranche en dernier.
- Le test d'orientation a **une seule source** : `api/orientation.py`. `web/orientation-data.js`
  est généré par `scripts/gen-orientation-web.py`, et la CI compare les deux implémentations.
- Le premier message WhatsApp a **une seule source** : `api/arrivees.py`, dont `scripts/gen-arrivees.py` tire `vigie/arrivees.mjs`. Un code ne s'y montre jamais.
- Le menu et le pied du site ont **une seule source** : `vigie/cadre.mjs`, posée dans chaque page par `scripts/gen-cadre.mjs`.

- **La couleur dans un titre d'affiche tombe sur ce qui porte le message** : le nom dont on
  parle, le verbe qui dit ce qui se passe. Jamais sur un mot-outil (`de`, `dans`, `en`, `ne`),
  jamais sur un fragment de mot. Règle posée par le Propriétaire le 14/12/2026, détaillée dans
  `brand/README.md`, tenue par `tests/test_affiches_couleur.py`.
- **Une chose écrite deux fois est une chose et un piège.** Deux copies finissent toujours par
  diverger, et c'est la copie qu'on ne regarde pas qui ment. Deux occurrences le même jour :
  la lecture des dates (corrigée dans une seule des deux fonctions) et les textes d'affiche
  (en dur dans `render.sh`, et dans le `textes.json` que lit le vérificateur). Quand on trouve
  une copie, on ne corrige pas les deux : on en supprime une.
- **Les posts de la campagne ont une seule source : le kit de publication** (page Claude du
  Propriétaire, modifiable, données dans son `posts.json`). Notion et le Drive ne portent plus
  de texte de post. Le kit ne contient **que ce qui se publie** : date, heure, visuel, et un
  texte par canal (Facebook, LinkedIn, statut WhatsApp, groupes WhatsApp, Telegram, TikTok)
  avec son premier commentaire. **Aucune note de travail, aucun point bloquant, aucun
  historique** : le Propriétaire s'y perd, et une note dans le kit devient vite un doublon.
  Les liens s'écrivent `{wa}`, `{tg}`, `{site}` et deviennent `src_<mois>_<canal>_<JJMM>` à
  l'affichage : déplacer un post déplace ses codes. Un canal sorti se coche dans le kit, canal
  par canal. Le rappel quotidien lit ce même fichier. *Règle posée le 22/12/2026.*
- **Ne jamais laisser croire qu'on lit les conversations.** « On lit tout chaque semaine »
  disait, sans le vouloir, qu'un humain ouvre les échanges. Un retour est *enregistré* et sert
  à corriger le bot — c'est ça qui est vrai, et c'est ça qu'on écrit. *Relevé le 14/12/2026.*
- **Aucun chiffre dans un texte public qu'on n'a pas besoin d'annoncer.** « Dix modèles »,
  « quatre autres sources » : ça se périme tout seul, ça plafonne ce qu'on fait, et ça n'aide
  personne à décider. On dit *plusieurs*, ou on ne compte pas. *Relevé le 14/12/2026.*

- **Ce que la personne écrit passe devant ce qu'on sait d'elle.** Un profil enregistré décrit
  son passé ; sa phrase décrit son besoin d'aujourd'hui — et parfois celui de quelqu'un
  d'autre (« j'ai un ami qui… »). Chercher autre chose que ce qu'elle a écrit est une faute,
  pas une approximation. *Constaté le 16/12/2026 : « devops » n'est jamais entré dans la
  recherche, qui est partie sur le mot « opportunités ».*
- **Une page de liste n'est pas une offre.** Accueil de site, rubrique, « page 2 sur 117 » :
  on ne leur met JAMAIS de note de correspondance ni de date limite. Quelqu'un qui lit
  « 81/100 » et tombe sur un moteur de recherche est plus mal servi que si on n'avait rien
  trouvé. Le piège est revenu deux fois par deux chemins différents (sondage de sites en
  décembre, recherche web le 16/12) : c'est une famille de défauts, pas un incident.
- **Une franchise qui attend d'être provoquée n'est pas de la franchise.** Le bot savait que
  sa liste était hors sujet ; il ne l'a dit qu'une fois interrogé. Ce qu'on n'a pas trouvé se
  dit en premier, sans qu'on le demande.

- **Une note dit « j'ai vérifié que ça te va ».** Si on n'a pas vérifié, on ne met pas de
  note. Un chiffre qui mesure la qualité de la source, ou la ressemblance à un profil qui
  n'est pas celui du candidat, rassure à tort — et rassurer à tort est la faute la plus
  coûteuse du produit. *Relevé par le Propriétaire le 16/12/2026.*
- **Chercher POUR QUELQU'UN D'AUTRE est un usage de premier rang**, pas un cas limite : c'est
  celui du conseiller, du recruteur, de l'intermédiaire, et de toute personne qui rend
  service à un proche. « Ton CV » adressé à qui cherche pour un tiers révèle qu'on n'a pas
  compris la demande.
- **On ne demande pas de noter ce qu'on sait mauvais.** Un 👎 sur une liste hors sujet
  apprend au système à écarter un métier, alors que c'est la recherche qui a échoué.

- **Une contradiction dans une invite finit toujours par être tranchée — rarement dans le bon
  sens.** « TUTOIE » et « c'est pour quelqu'un d'autre » cohabitaient : le modèle a écrit
  « ses compétences » à un endroit et « ton CV » à l'autre. On lève la contradiction, on
  n'espère pas. *Vu le 16/12/2026.*
- **Une coupe d'affichage ne se met jamais après une mise en forme qu'elle peut défaire**, et
  une fonction qui sert à décider des relances de modèle ne se durcit pas pour régler un
  problème d'affichage : on écrit l'outil d'affichage à part.

---

## 7. Quand demander

Demander avant : de toucher à l'infrastructure, de changer un prix ou un quota, de publier
quelque chose à l'extérieur, de modifier la politique de confidentialité ou les CGU.

Ne pas demander pour : corriger un défaut mesuré, ajouter un test, mettre la documentation à
jour. Ce sont des réparations, pas des décisions.
