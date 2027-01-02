# NexMove — état actuel du système

> **Statut : À JOUR** · version applicative **v5.17** · 2 janvier 2027
>
> **C'est le seul document de référence sur ce qu'est le système aujourd'hui.** Les autres
> fichiers de `docs/` sont soit des guides d'une tâche précise, soit des **documents
> historiques** conservés pour mémoire — ils portent un bandeau qui le dit. En cas de
> contradiction, **c'est cette page qui fait foi**, et le code tranche en dernier ressort.

## En une phrase
Un conseiller IA (emploi, études, bourses, orientation) accessible depuis Telegram, WhatsApp
et Messenger, servi par une API FastAPI sur un VPS, avec une vitrine statique.

## Architecture réelle

```
Telegram ─┐
WhatsApp ─┼─► webhooks ─► Cloudflare (tunnel nommé) ─► API FastAPI (127.0.0.1:8000, Docker)
Messenger ┘                                              │
                                                         ├─► SQLite (WAL, un fichier)
                                                         ├─► fournisseurs IA (repli en cascade)
                                                         └─► recherche web (opportunités réelles)

Vitrine  nexmove.blvckunlimited.space  ─► Cloudflare Workers (assets statiques, dossier web/)
         /comment-ca-marche.html = trois conversations montrées de bout en bout
         /orientation.html  = test d'intérêts jouable sur la page, 100 % local
         (aucune IA, aucun stockage, aucun appel à l'API ; renvoie vers le bot
          avec le résultat dans le lien : /start ori_SA)
API      api-nexmove.blvckunlimited.space
```

**Points à ne pas confondre avec les anciens documents :**
- **Telegram passe par un webhook natif** (`/webhook/telegram`), pas par n8n.
- **Le tunnel est un tunnel nommé Cloudflare**, pas ngrok. ngrok n'est plus utilisé nulle part.
- **n8n n'est plus sur le chemin critique.** Les fichiers de `workflows/` sont conservés pour
  mémoire ; le bot fonctionne sans eux.
- L'API n'est **pas** exposée directement : elle écoute sur `127.0.0.1`, derrière le tunnel.

## Code
| | |
|---|---|
| Modules Python | 61 dans `api/` : `main.py`, `intitules.py` (ce que dit un titre : le poste, l'employeur, la ville, et si deux annonces sont la même offre), `doute.py` (« cette annonce, c'est vrai ? » : ce qui cloche dans un texte, un lien ou une photo, et comment vérifier, sans IA), `chercher.py` (la barre de recherche du site, sans IA), `chaine.py` (la chaîne WhatsApp : quelle offre, à quelle heure, et le message qui dit ce qui est requis), `confidences.py` (ce qu'une personne confie d'utile, gardé avec ses mots au-delà du fil, et ce qu'on ne garde jamais), `relecture.py` (la réponse du conseiller, comparée à ce qu'il avait lu), `fil.py` (la conversation et les offres montrées, telles que le conseiller les relit), `guichets.py` (le site où l'on postule est-il ouvert : lu chaque matin, dit à côté de l'offre), `france.py` (les offres de l'État français, l'API La bonne alternance, la règle du séjour à dire avant de postuler), `ciblee.py` (viser des sites précis, garder l'annonce trouvée sur le web, préparer chaque matin ce qu'on demande le plus), `affiches.py` (une affiche photographiée devient une annonce : contact lu à part, chaque case vérifiée), `arrivees.py` (d'où vient la personne : la phrase que WhatsApp propose, et sa lecture), `rubriques.py` (les textes des réseaux qui ne sont pas des offres), `reseaux.py` (quoi publier aujourd'hui : statut, chaîne, Facebook, LinkedIn), `suivi.py` (garder une offre et prévenir avant sa date limite), `story.py` (dessiner l'image du statut et l'aperçu d'un lien), `relance.py` (prévenir sur WhatsApp après 24 h de silence), `depense.py` (modèles payants : quel travail, quel compte, quel plafond par jour), `jury_cv.py` (relire un CV avec huit regards : ligne vérifiée, mêmes faits, question quand il manque quelque chose), `genres.py` (bénévolat, échange, concours, école d'été : les reconnaître dans la phrase et dans le titre d'une annonce), `extraits.py` (l'essentiel d'une annonce, relevé sur sa page), `offres_publiques.py` (la page `/offres` et le message de la chaîne WhatsApp : ce qu'on a le droit de montrer, les adresses, le tri), `temoignages.py` (publier un avis, avec l'accord de son auteur), `fiches.py` (ce qu'un programme exige, lu une fois à la collecte : âge, date, domaines, ouvert à tous), `conditions.py` (vérifier une opportunité sur la page de l'organisme), `accords.py` (accepter ou refuser nos actualités), `copie.py` (la copie de ses données), `forme.py` (tu ou vous, comme la personne), `memoire.py` (ce qu'on retient d'une personne : le montrer, l'oublier), `portes.py` (qui entre, combien il envoie, où le bot va chercher une page), `garde.py` (séparer nos consignes des textes lus par l'IA, relire ses réponses), `db.py`, `llm.py`, `channels.py`, `http_client.py`, `orientation.py`, `routage.py`, `commandes.py` (quel mot appelle quelle commande), `intentions.py` (quelle commande une phrase libre demande), `langage.py` (remettre au propre SMS, fautes et anglais, pour comprendre seulement), `collecte.py` (lire une source, quel que soit son format), `recherche.py` (une recherche en étapes : comprendre, écarter, choisir, rédiger), `annonces.py` (juger une annonce : ouverte à qui, close, douteuse, en double), `lecture_cv.py` (reconnaître un CV, en tirer le nom et le récapitulatif), `texte.py` (nettoyer et couper un texte), `catalogue.py` (les sources, et la raison de chaque refus), `dates.py` (lire une date limite), `coordonnees.py` (l'e-mail et le téléphone d'un CV restent chez nous), `atelier.py` (ouvrir un fichier reçu dans un processus enfermé), `demarrer.py` (lancer l'API sans droits d'administrateur), `documents.py` (lire un CV ou une image, écrire CV et lettres, assembler et alléger des PDF), `journal.py` (les journaux, sans personne dedans), `surveillance.py` (tâches planifiées, sauvegarde, base et disque : prévenir), `voeux.py` (fêtes, vœux envoyés et reçus), `sources_officielles.py` (pays, portails d'État, règles d'accès), `pertinence.py` (classement du pool pour une personne), `employeurs.py` (offres prises chez l'employeur, annonces transmises), `accueil.py` (l'arrivée d'une personne : ce qu'elle a dit, la question suivante, les mots de l'accueil), `fond.py` (tâches de fond gardées et attendues à l'arrêt), `pannes.py` (un service refuse l'accès : prévenir une fois) |
| Taille | ~38 200 lignes au total, dont **~16 200 dans `main.py`** (monolithe assumé, extraction progressive) |
| Base de données | SQLite, un fichier, mode WAL — 25 tables |
| Fournisseurs IA | **En cascade** : si l'un tombe, le suivant prend le relais. La place des modèles payants (Tchavi, puis OpenRouter) dépend du travail et du compte : table dans `api/depense.py`. Abonné et administrateur : CV et lettres par le modèle fort, conseil et images par le modèle courant, puis les gratuits. Comprendre une phrase : gratuits d'abord pour tous. Testeurs : les mêmes modèles que les abonnés, avec la moitié du budget (`depense.OUVERT_A`, que la page de confidentialité doit suivre). Gratuits : modèles gratuits. Ordre des gratuits : Gemini d'abord pour le conseil et la rédaction (`SMART_LEAD_PROVIDER`), puis Cerebras et Groq ; pour les petites tâches, Cerebras, Groq, Gemini. Plafond : `IA_BUDGET_JOUR_FCFA`, 500 F CFA par jour ; dépense du jour dans `/ia` |

## Qualité
| | |
|---|---|
| Tests | **6559**, exécutés en ~50 s (`python3 -m pytest tests -q`) |
| Fichiers de test | 118, par domaine (unités, scénarios, orientation, test web, admin, routage, ordre de la chaîne d'aiguillage, journal des ratés, retours par familles de mots, boucle de relances, suite de conversation, testeurs, cas réels, vie privée, sources locales, apprentissage, bandeau daté, bannières multi-pays, page de présentation, mesure de campagne, offre de lancement, RGPD, sauvegarde, déploiement, pages légales…) |
| CI (`.github/workflows/ci.yml`) | 4 jobs : **`test`**, **`docker-smoke`** (l'image démarre), **`deploy-path`** (le chemin de déploiement réel fonctionne), **`audit`** (failles connues des dépendances) |
| Protection de `main` | Les jobs `test`, `docker-smoke` et `deploy-path` sont **obligatoires** : une PR en échec ne peut pas être fusionnée. Suppression de branche et force-push bloqués. |
| Vitrine | `deploy-vitrine.yml` = publication de **secours** manuelle ; la publication normale est faite par le build Cloudflare sur `main`. |

## Exploitation
| Quoi | Comment |
|---|---|
| Déployer l'API | `cd ~/infra/nexmove-src && ./scripts/backup.sh && git pull && ./scripts/deploy.sh && ./scripts/verifier-serveur.sh` |
| Déployer la vitrine | Automatique (Cloudflare) à chaque fusion sur `main` |
| Vérifier qu'aucun message ne promet une action qu'on ne fait pas | `python3 -m pytest tests/test_promesses_tenues.py -q` (v4.59) — lit **par l'AST** tous les textes passés à `deliver_text` dans `api/*.py` et refuse « dès que possible », « je reviens vers toi », « je te recontacte » et leurs voisins. L'AST et non `grep`, parce qu'une recherche de motif attraperait `CONSEILLER_PERSONA`, qui cite ces tournures justement pour les **interdire** au modèle. Il couvre les **quatre portes** par lesquelles un texte atteint une personne — `deliver_text`, `deliver_menu`, `deliver_feedback` et `send_message` — en écartant explicitement les alertes d'administration ; sa première version ne lisait que `deliver_text` et laissait la relance des testeurs sans surveillance. Deux tests gardent le garde-fou : l'un exige plus de 50 messages vus, l'autre au moins deux envois directs retenus, pour qu'une exclusion trop large ne laisse pas le reste au vert. |
| Vérifier que le rapport terrain ne publie l'identité de personne | `python3 -m pytest tests/test_rapport_sans_donnees_personnelles.py -q` (v4.63). Le rapport du 20/12/2026 a mis le **nom complet d'un utilisateur** dans le bloc marqué « À coller dans `tests/jeu_routage.jsonl` » — un fichier du dépôt **public**. Le bloc est fait pour être collé sans relecture : c'est le rapport qui doit refuser de servir ces lignes, pas le lecteur qui doit les repérer. `_donnee_personnelle()` écarte e-mail, numéro et message qui n'est qu'une identité ; le rapport dit combien il a retiré et pourquoi, et les messages restent comptés dans le taux de compréhension. **Ce n'est pas une anonymisation** : un nom glissé dans une phrase passe, et un test le dit explicitement pour qu'on ne s'y fie pas. |
| Vérifier que le bruit n'est pas compté comme incompris | `python3 -m pytest tests/test_routage.py -q` (v4.63). Le même rapport comptait « Bonjour 👋 », « Hellooo » et « C » parmi les six messages non compris — la moitié du signal, alors que ce signal sert à décider quelles routes écrire. Le filtre connaissait le mot du dictionnaire, pas la façon dont les gens écrivent : fin de message limitée à `[!?.…]` (un émoji la cassait) et aucune tolérance aux voyelles étirées. `_est_politesse()` remplace `_ACQUIT_RE` aux quatre points d'appel ; `_degonfle()` ne raccourcit qu'en **fin** de mot, sinon « bonne » deviendrait « bone ». |
| Vérifier la source ONG filtrée par pays | `python3 -m pytest tests/test_reliefweb.py -q` (v4.62), et en production le champ `reliefweb_configured` de `/api/admin/health`. L'API v2 de ReliefWeb exige un **appname approuvé**, obtenu le 21/12/2026 ; il vit dans `RELIEFWEB_APPNAME` du `.env` **du serveur**, jamais dans le dépôt (le dépôt est public). Sans lui, `fetch_reliefweb()` n'émet **aucun appel** — on ne frappe pas leur API sans être identifié. Pourquoi l'API et pas le flux RSS déjà au catalogue : mesuré le 21/12/2026, le flux sert 20 entrées **mondiales** et **zéro mention du Bénin** ; l'API filtre par pays et rend **62 offres ouvertes** sur les 12 pays configurés. Un seul appel couvre toute la région, et le filtre `type.name == "Job"` écarte les appels d'offres, que ReliefWeb range dans le même endpoint. |
| Vérifier que les offres du matin correspondent, et qu'une plainte est entendue | `python3 -m pytest tests/test_offres_du_matin.py -q` (v4.91.1). Le métier vient de `recherche.metier_et_atouts` : ce que la personne a dit, sinon son dernier poste et ses études, jamais ses compétences. L'envoi du matin ne sort ni du métier ni des pays visés (`voisins=False`, `_garde` dans `collect`). Les phrases de mécontentement sont dans `accueil._REFUS` (les offres) et `routage._REPROCHE` (le bot) |
| Vérifier que le profil ne change pas sans accord | `python3 -m pytest tests/test_accord_profil.py -q` (v4.91.2). Une recherche ne modifie jamais ce que la personne vise : `_demander_avant_de_changer` pose la question, `_ai_accord_profil` écrit après un « oui ». Toute nouvelle recherche en texte libre passe par `_chercher_puis_demander` |
| Vérifier que le conseiller voit la conversation, et qu'une question reçoit une réponse | `python3 -m pytest tests/test_fil_du_conseiller.py -q` (v5.4). Jeu : `tests/jeu_questions.jsonl` ; une phrase mal rangée s'y ajoute dans un lot neuf, lu une fois avant de corriger |
| Vérifier que la réponse du conseiller est relue | `python3 -m pytest tests/test_relecture.py -q` (v5.5). Jeu : `tests/jeu_relecture.jsonl`. En production, `/ia` compte sur sept jours les réponses relues, réécrites, et les défauts. Un défaut très fréquent veut dire que le modèle a changé, ou que la règle se trompe |
| Vérifier que le SMS, les fautes et l'anglais sont compris | `python3 -m pytest tests/test_langage.py -q` (v4.93). Jeu : `tests/jeu_langage.jsonl`. Après tout mot ajouté à `_MOTS` dans `api/langage.py`, relancer `scripts/mots_proches.py`, qui protège les vrais mots |
| Vérifier que les textes piégés n'obtiennent rien et que les réponses d'IA sont relues | `python3 -m pytest tests/test_garde.py -q` (v4.94). Jeu : `tests/jeu_pieges.jsonl` |
| Vérifier les portes d'entrée | `python3 -m pytest tests/test_portes.py -q` (v4.95). Dont un vrai serveur chiffré, et `deploy.sh` joué sans clé Meta |
| Vérifier ce que le titre d'une offre dit déjà (clôture, poste réservé, étiquettes collées) | `python3 -m pytest tests/test_titre_lu.py -q` (v5.8). Une nouvelle étiquette de site s'ajoute à `_COLLES` dans `api/collecte.py` : le stock est relu à la collecte suivante |
| Vérifier ce que le bot retient d'une confidence, et ce qu'il ne garde jamais | `python3 -m pytest tests/test_confidences.py -q` (v5.7), jeu `tests/jeu_confidences.jsonl` |
| Vérifier ce qui est retenu et oublié | `python3 -m pytest tests/test_memoire.py -q` (v4.96), jeu `tests/jeu_memoire.jsonl` |
| Vérifier le tu/vous et le ton | `python3 -m pytest tests/test_forme.py tests/test_ton.py -q` (v4.97), jeux `tests/jeu_forme.jsonl` et `tests/jeu_ton.jsonl`. Un verbe nouveau dans un texte du bot peut manquer à `api/forme.py` : le test des réponses écrites le dit |
| Vérifier ce que reçoit quelqu'un sans offre | `python3 -m pytest tests/test_semaine_sans_offre.py -q` (v4.92.1). Après sept jours vides, `_rien_cette_semaine` le dit et propose un pays où il a vu quelque chose. Le nombre de messages partis est dans le journal de `/api/notify` (`sans_offre=`). |
| Envoyer les vœux | Rien à lancer : le matin d'une fête (Noël, Nouvel An), le bot montre à l'administrateur son propre message, ce qui change pour les autres, le nombre de destinataires et un bouton. Rien ne part sans ce clic. `/voeux` montre la même chose à la demande, ou les prochains vœux. WhatsApp d'abord, pour qui a écrit depuis moins de 24 h (règle de Meta), puis Telegram ; comptes actifs depuis 30 jours, une fois par personne. `/voeux` plus tard reprend ceux qui ont écrit entre-temps. Chacun reçoit le sien : son prénom s'il est sûr, ce qu'il cherche, jamais sa religion supposée. Ajouter une fête : `api/voeux.py` |
| Écrire à quelqu'un qui n'a pas écrit depuis 24 h (WhatsApp, Messenger) | Rien à faire : offres, rappels, annonces et `/repondre` attendent, puis partent quand la personne réécrit (v4.81). `/api/notify` dit combien attendent : `attendent_leur_retour`. Tout nouvel envoi automatique passe par `_pousser` ou `_faire_savoir` ; un test le vérifie. |
| Compter les réponses WhatsApp | `/stats` : réponses remises dans le mois, sur les 1 000 que Meta offre (v4.80). Alerte à 800, puis quand le quota est épuisé. Le chiffre qui fait foi est chez Meta : Business Suite, Plus d'options, Gestionnaire WhatsApp, Statistiques |
| Savoir si un modèle d'IA a été retiré | `/ia` nomme la ligne du `.env` à corriger, et une alerte part dès qu'un fournisseur répond « modèle inconnu » (v4.84). La table des modèles retirés et de leur remplaçant est `_RETIRES` dans `api/llm.py`. Tests : `tests/test_modeles_ia.py` |
| Vérifier que les journaux ne montrent personne | `python3 -m pytest tests/test_journaux_et_config.py -q` (v4.83). Le code n'y écrit ni message, ni nom, ni nom de fichier (le test lit tous les appels), et `api/journal.py` masque les numéros, e-mails et jetons cités par une erreur. Le même fichier vérifie que `api/.env.example` contient chaque variable lue, avec la bonne valeur par défaut |
| Vérifier ce que « trouve-moi des opportunités » rend à chaque métier | `python3 -m pytest tests/test_opportunites.py -q` (v4.99). Un métier qui manque s'ajoute dans le lexique de `pertinence.py`. La collecte de 5 h 10 ouvre au plus 60 pages de programmes, huit par site, en deux minutes au plus : le journal dit « fiches de programmes faites » |
| Vérifier la lecture des opportunités | `python3 -m pytest tests/test_conditions.py -q` (v4.98.1), jeu `tests/jeu_conditions.jsonl`. Un programme à suivre s'ajoute dans `conditions.PAGES`, après avoir ouvert son adresse. « fermée » devant l'adresse : le site refuse les robots, on donne le lien sans l'appeler |
| Suivre la demande d'accord aux actualités | Rien à lancer une fois la ligne `accords` posée dans le crontab. La question part environ 24 h après l'accueil, puis à J+3, J+7, J+14 et tous les 30 jours, avec d'autres mots (`accords.FORMES`). Un refus clair : pas avant six mois. `/diffuser` montre combien ont accepté. Tests : `tests/test_accords_repetes.py` |
| Ajouter un canal | Lui écrire sa branche dans `deliver_text`, `deliver_menu`, `deliver_file` et `_extract_incoming`, puis l'ajouter à `CANAUX` dans `tests/test_accords_repetes.py`. Une fonction qui nomme un canal ailleurs fait échouer ce test tant qu'elle ne dit pas pourquoi |
| Vérifier l'accord, la copie et l'effacement | `python3 -m pytest tests/test_donnees.py -q` (v4.98), jeu `tests/jeu_donnees.jsonl`. Une table nouvelle dit dans `db.py` si elle parle de quelqu'un. Changer le sens de la question change `accords.TEXTE` et la page du site |
| Vérifier que /stop est respecté partout | `python3 -m pytest tests/test_voeux.py -q` (v4.78). Un envoi automatique demande `_accepte_messages(session)`, une offre poussée `_accepte_offres(session)`. Le test lit le code : une fonction qui parcourt les comptes et écrit sans le demander le fait échouer |
| Vérifier qu'aucune relance ne tourne en boucle | `python3 -m pytest tests/test_relances_bornees.py -q` (v4.61) — les **trois** relances du bot (`relances`, `rappel_testeurs`, `nudge`) doivent passer par `_relance_cap`. Chacune avait une fenêtre anti-doublon et **aucun plafond** : une fenêtre espace les rappels, elle ne les arrête pas, et un compte silencieux six mois en recevait une soixantaine. Le test est paramétré sur les trois, donc une quatrième relance ajoutée sans plafond le fera échouer. Il refuse aussi toute formule qui **affirme avoir trouvé des opportunités** pour quelqu'un sans avoir cherché — docstrings exclues de la lecture, sinon le commentaire qui interdit la tournure se fait signaler à la place du défaut. |
| Savoir si un fournisseur IA est à court de crédits | `python3 -m pytest tests/test_alerte_fournisseur.py -q` (v4.61), et en production `GET /api/selfcheck` ou le champ `fournisseurs_bloques` de `/api/sante`. Un **402** (crédits épuisés), **401** (clé révoquée) ou **403** (accès retiré) n'est pas une panne passagère : il ne repart pas tout seul. Avant la v4.61 il était avalé par le `except Exception` de `call_groq`, la cascade basculait sur les modèles gratuits et **le premium s'éteignait sans un mot**. L'admin reçoit désormais **une alerte par épisode** — pas une par appel refusé — et une seconde au rétablissement. Depuis la v4.67, **une seule pour les deux workers** (`cache.prendre`), et un fournisseur bloqué passe **en dernier** pendant 10 minutes au lieu d'être rappelé à chaque message. |
| Modifier le menu ou le pied du site | Éditer **`vigie/cadre.mjs`** uniquement, puis `node scripts/gen-cadre.mjs` (v4.99.5). Les pages de `web/` et les pages d'offres en sortent toutes ; la CI échoue si l'une n'est pas à jour. La barre de recherche est un bloc `cadre:recherche`, au même endroit. Boutons, cartes d'offres et couleurs sont dans `web/site.css` (les motifs essayés fin décembre sont gardés dans `web/motifs.css`, que plus aucune page ne charge), et nulle part ailleurs. |
| Modifier le test d'orientation | Éditer **`api/orientation.py`** uniquement, puis `python3 scripts/gen-orientation-web.py`. `web/orientation-data.js` est **généré** : la page web et le bot doivent poser le même test, et la CI échoue sinon. |
| Vérifier qu'aucun message reçu ne se perd | `python3 -m pytest tests/test_boite_reception.py -q` (v4.73) : tout message est écrit dans la table `recus` avant de répondre « bien reçu », et vidé une fois traité. Un worker arrêté ou mort est relayé par un autre. En production : `messages_en_attente` et `acces_refuses` dans `/api/selfcheck`. **Toute tâche de fond passe par `fond.lancer`** ; un test refuse `create_task` ailleurs |
| Vérifier que le bot suit une conversation entière | `python3 -m pytest tests/test_conversations.py -q` (v4.74) : la suite d'une recherche (« montre », « la 2e », « préviens-moi », « arrête »), le métier refusé ou quitté, le recruteur, le prix d'autre chose que NexMove, le visa sans pays. Il cherche aussi dans tout `api/` les variables lues sans être définies, le défaut qui cassait `/canada`. Sans IA : il ne juge pas les textes du modèle |
| Vérifier que deux workers ne s'écrasent pas | `python3 -m pytest tests/test_verrou_partage.py -q` (v4.68) — deux vrais processus passent par `route_incoming` pour la même personne, et aucune écriture ne se perd. La session d'une **autre** personne ne s'écrit que par `_maj_session` |
| Vérifier les sources | `python3 scripts/sonde-sources.py` (sur le serveur, par le conteneur : la commande est en tête du script) — interroge chaque source du catalogue et dit laquelle sert des éléments, laquelle répond sans rien offrir, et laquelle ne répond plus. **Un flux mort rend une liste vide, exactement comme un flux calme** : sans cette sonde, rien ne les distingue. Elle imprime aussi deux **titres** par source, parce qu'un compte d'éléments ne dit pas si ce sont des opportunités — c'est ce qui a démasqué un flux réduit à « Hello world! ». Depuis la v4.54 elle dit aussi **GELÉE** : une source qui répond 200 et ne sert que des offres closes. |
| Mesurer une source AVANT de l'ajouter | `python3 scripts/sonde-candidats.py candidats.json` — même format d'entrée que `SOURCE_CATALOG`, pour qu'une candidate retenue se recopie telle quelle. Lit `robots.txt` en premier (**un refus est un refus**), relève le statut HTTP, puis ce que le lecteur extrait vraiment — **et la DATE de ce qu'il extrait** (v4.54), parce qu'une source peut rendre dix vraies opportunités toutes expirées. `--retenues` n'imprime que ce qui passe. |
| Mesurer qui est ÉCARTÉ par sa nationalité | `python3 scripts/sonde-eligibilite.py --types bourse,fellowship` — dit combien d'offres servies aujourd'hui sont **fermées** au candidat, et **sur quel fragment de texte** le filtre a mordu. Elle appelle la fonction de production, jamais une copie : si la règle change, le chiffre change avec elle. Le résultat est un **plancher**, on ne lit que le titre, l'URL et le début de l'extrait. (v4.57) |
| Sauvegarder | `scripts/nex-cron.sh sauvegarde`, chaque nuit, avec copie hors du serveur si elle est réglée. `/stats` dit quand et où. Voir [SAUVEGARDE.md](SAUVEGARDE.md) |
| Poser les tâches planifiées | Le crontab complet est en tête de `scripts/nex-cron.sh`, et nulle part ailleurs |
| Restaurer | `./scripts/restore.sh` |
| Secrets | `.env` du dossier de déploiement, **jamais dans le dépôt** — voir [SECURITE.md](SECURITE.md) |
| Surveiller | Rien à lancer (v4.82) : le bot vérifie toutes les 10 min ses tâches planifiées, la sauvegarde, la base, le disque, le site et la livraison Telegram, et prévient l'administrateur une fois par souci. La vigie (`vigie/vigie.mjs`, v4.92) regarde l'API depuis Cloudflare toutes les 5 min et prévient sur Telegram, une fois ses deux secrets posés (`docs/RUNBOOK.md`). Une seconde (`.github/workflows/vigie.yml`) ouvre un ticket depuis GitHub, quelques fois par jour. Message au démarrage si un secret manque · `/ia` en admin et `/api/admin/llm` : qui répond, latence, bascules |
| Mesurer la compréhension | `/misses` (taux + messages sans route) · `/misses jeu` (au format du jeu d'évaluation) · `/misses reset` (fenêtre propre) |
| Vérifier le serveur | `./scripts/verifier-serveur.sh` : tâches planifiées, sauvegardes, réglages, conteneur. Il lit seulement |
| Comparer les modèles sur de vraies conversations | `docker exec -i -u nexmove forge-nex-api python - --payants --voir < scripts/banc-conversations.py` (40 F CFA au plus, `--budget` ; sans `--payants`, les gratuits seuls). Les conversations sont inventées, la base des utilisateurs n'est pas touchée |
| Savoir si un meilleur modèle vaut son prix pour les comptes gratuits | `/ia` : la ligne « Questions difficiles », sur sept jours, avec le coût. Ouvrir : `OUVERT_A` dans `api/depense.py` ET la page de confidentialité, dans le même commit, avec l'accord du Propriétaire |
| Comparer les modèles d'IA | `docker exec -i -u nexmove forge-nex-api python - --payants < scripts/banc-essai.py` (30 F CFA au plus, `--budget`) |
| Suivre le terrain | `/rapport` → fichier `.md` de **la semaine** envoyé sur Telegram (`/rapport 30` un mois, `/rapport jour` pour vérifier un correctif). **Hebdomadaire uniquement** : automatique le dimanche via `scripts/nex-cron.sh rapport` (crontab, voir l'en-tête du script). Plus de rapport du soir : au volume actuel, une journée ne dit rien. |
| Chaîne WhatsApp et page `/offres` | Une offre par message, sept messages par jour (7, 9, 11, 13, 16, 18 et 20 h), rubriques comprises : chaque texte arrive sur Telegram à l'heure de le poster, et vous le publiez vous-même (WhatsApp n'ouvre pas les chaînes aux programmes). Du 2 au 8 janvier 2027, ces textes sont dans le kit et le bot se tait (`reseaux.KIT_DE_LA_CHAINE`). Le calendrier est dans `chaine.PROGRAMME`, `/chaine programme` le montre. Le message dit ce qui est requis avec les mots de l'annonce (`chaine.exigences`), traduits si elle est en anglais. `extraits.LECTURE` augmente quand la lecture des pages s'améliore : les annonces déjà lues se relisent · `/chaine`, `/chaine bourses`, `/chaine ailleurs` ou `/chaine débuter` donnent le message suivant tout de suite · `/refuser <n>` retire une annonce de recruteur du site |
| Publier une affiche | L'envoyer en photo au bot depuis le compte administrateur : une carte par poste, puis Publier, Corriger ou Jeter. `/annonces` montre celles qui attendent |
| Publier l'annonce d'un recruteur | Il envoie sa photo, son PDF ou son texte ; vous recevez une carte avec ce qu'elle coûte et à combien de personnes elle va. **Publier** l'envoie aux personnes du métier, la met sur le site, dans les offres du matin et en tête de celles de la chaîne. `/refuser <n> <raison>` : il reçoit la raison. Il écrit « poste pourvu » : elle est retirée partout |
| Rubriques de `/offres` | Emplois, Sans diplôme, Stages, Bourses, Formations, Programmes, Subventions, Concours, Alternances, Recherche. Un programme se range d'après son titre : `genres.rayon`, la seule règle, lue par le site, la barre de recherche, la chaîne et les posts |
| Rappel de la cloche sur la chaîne | WhatsApp coupe les notifications d'une chaîne au départ. Le texte part le 1er du mois à 11 h, à la place d'une offre ; `/chaine cloche` le donne quand vous voulez. Épingler un message n'existe pas encore sur les chaînes |
| Annonces douteuses | `/verifier`, ou « cette annonce est vraie ? » avec un texte, un lien ou une photo. Les signes sont dans `api/doute.py`. L'âge du site vient du registre public des noms de domaine (rdap.org), qui reçoit le nom du site et rien d'autre ; les `.bj` n'y sont pas. `/stats` en donne le nombre |
| Publier sur les réseaux | Chaque texte arrive sur Telegram à son heure : 7 h statut et chaîne, 9 h LinkedIn, 18 h Facebook (`reseaux.MOMENTS`). `/social` donne tout, tout de suite |
| Aperçu des liens | `vigie/liens.mjs` pour `/wa`, `/tg` et `/chaine`, l'API pour une offre. Une page change de titre : `python3 scripts/gen-apercus.py` redessine son image |
| Avis à publier | `/temoignages` (à relire, en ligne) · `/temoignages publier <n>` · `/temoignages retirer <n>`. Le texte ne se corrige pas : l'accord porte sur ces mots-là |
| Piloter les bannières | `/banniere` (file + état) · `/banniere valider <id>` · `/banniere rafraichir [Pays, Pays]` (cherche maintenant ; sans argument, le balayage du cron sur 40 pays) · `/banniere ajouter Pays \| Titre \| URL \| AAAA-MM-JJ [\| ouverture]` · `/banniere retirer <id>`. Alimentation automatique : `scripts/nex-cron.sh banniere`, à valider avant publication. |
| Mesurer la campagne | `/srcstats` : arrivées par source. **Chaque lien vers le bot porte un code** `?start=src_<cible>_<canal>` — vitrine : un code par bouton (`src_tous_webhero`, `src_tous_webfin`, `src_tous_webbandeau`…) ; posts : `src_<mois>_<canal>_<jjmm>` (ex. `src_dec_fb_0312`). La première source vue est conservée. Sur WhatsApp, les liens `/wa/<code>` pré-remplissent une phrase normale (« J'ai vu la publication du 12 janvier sur Facebook. »), que le bot lit comme `/start <code>` (`api/arrivees.py`) ; un nouveau bouton du site se déclare dans `PHRASES`. Vers Telegram, le site ajoute le pays du visiteur et, depuis la recherche, sa demande (`src_offres-bj-emploi_comptable`, `arrivees.separer`) ; le compte par source n'en tient pas compte. **Un lien de campagne ou de test n'efface jamais une conversation entamée** : seul `/start` tapé seul repart de zéro (v4.64). |
| Recruter des testeurs | `/gencodes testeur 60 10` · le testeur tape `/mission` pour savoir quoi essayer |
| En cas de panne | [RUNBOOK.md](RUNBOOK.md) |

## Sources d'opportunités
**289 sources** dans `SOURCE_CATALOG` (`api/catalogue.py`), dont **280 actives** et 9 derrière une
variable d'environnement. 185 se lisent tous les matins, dont toutes celles du Bénin. Les 95 autres sont les flux par pays de VueRadar, d'AGL,
de CFAO et des Opportunités, et les domaines du service public français : un jour par semaine chacun (clé `jour`), pour ne pas peser sur un même site. Soit 197 à 201 lectures par jour.
Par type, **sources actives** : **215 emplois**, 30 bourses,
16 formations (dont 7 pages d'une même plateforme, FUN-MOOC), 9 fellowships, 2 financements, 3 ONG, 2 bénévolat, 2 stages, 1 alternance.
Par portée : 5 locales, 230 mixtes, 45 purement
internationales. Plus Adzuna, Himalayas, The Muse, Arbeitnow, RemoteOK, Remotive, Jobicy et
EURAXESS en API, et ReliefWeb (emplois et formations) avec l'appname du serveur. Chaque entrée porte un `scope` — `local`, `intl` ou `both` — et
`_sources_for_profile` écarte les sources 100 % internationales quand l'objectif déclaré est
purement local.

**Au Bénin, chez l'employeur d'abord** (v5.0) : Sun King, AGL, CFAO, Lapaire, Afreximbank, Reengine Ventures, MTN, Ecobank et le cabinet Falcon publient
eux-mêmes leurs postes, et on les lit là. Une offre du Bénin n'est jamais coupée par la limite de 40 par employeur. Talents Plus Afrique et Les Opportunités
interdisent la reproduction : le lien seulement. Un site relais qui garde ses archives en liste est relu page par page (`collecte.relire_les_pages`) :
close, ou parue depuis plus de trente jours sans date limite, l'annonce n'entre pas.

**Les articles qui sortent des flux** (v5.3, sources `archives`, `collecte.lire_archives`) : six sites de bourses et de stages donnent leurs articles entiers, cent par demande. On y lit
trois jours chaque matin, et cinq mois une fois par mois (`main.rattraper_les_vieux_appels`, en tâche de fond après la collecte).

**Le site où l'on postule est-il ouvert ?** (v5.3, `api/guichets.py`) : celui de la FAO, de l'OMS, de l'OMPI et de l'AIEA est lu chaque matin. Fermé, il l'est dit partout où l'offre se
montre (`guichets.marquer`), et une offre dont la date limite tombe avant la réouverture sort. Pour en ajouter un : lire son `robots.txt`, ouvrir la page d'une fiche, puis `GUICHETS`.

**En France** (v5.3, `api/france.py`, `tests/test_france.py`) : les stages et apprentissages de l'État (PASS) et les postes de Choisir le service public ouverts aux
contractuels, un domaine par jour. Les alternances des entreprises viennent de l'API La bonne alternance, au moment où une personne en cherche une : il faut
`LBA_API_KEY` dans le `.env`. Sans elle, le bot donne le lien du site. La France passe devant pour qui y vit ou la vise, jamais devant l'Afrique pour les autres.
Ajouter une ville : `sources_officielles.VILLES_ECRITES`, et son département dans `france._DEPARTEMENTS` (un test compare les deux).

**Plus 74 employeurs lus à la source** (v4.66, `api/employeurs.py`) : l'API ouverte de leur
logiciel de recrutement (Greenhouse, Lever, Ashby, Recruitee, Breezy, Pinpoint, Workable). 1 740 offres le 23/12/2026,
sur tous les continents. C'est la réponse à « comment avoir les offres de LinkedIn » : LinkedIn
interdit la lecture automatique et n'a pas d'API publique de recherche, mais beaucoup de ses
annonces ne sont que la copie de celles-ci. Pour le reste, l'administrateur colle le texte et le
lien d'un post dans `/offre`.

**« Local » se juge par rapport à la personne**, pas au Bénin. Son pays se lit dans l'indicatif de
son numéro, puis dans son CV, jamais dans un défaut : sans indice, NexMove le demande.

**Sondé le 19/12/2026 : les 30 rubriques ajoutées ce jour-là servent toutes des éléments
RÉCENTS**, et aucune source active du catalogue n'est gelée. La seule qui ne sert rien répond
200 sans rien offrir — `novojob.com/benin`, vide depuis novembre, déclarée par choix assumé
depuis la v4.16. `scripts/sonde-sources.py` donne ce relevé en une commande.

### Sources officielles : trois niveaux, à ne pas confondre (v4.66)

| Niveau | Ce que ça veut dire | Combien |
|---|---|---|
| **Lue** | NexMove collecte ses annonces | 60 sources : Bénin (gouv.bj, ANIP, Direction des Bourses), agences de l'emploi du Togo, Cameroun, Nigéria, Tchad et Mali, Campus France, ONU, FNUAP, OIM, OIT, UIT, UNESCO, ONUDI, CICR, Union africaine, Enabel, LuxDev, Expertise France, PASS et Choisir le service public (France), EURAXESS, Guichet-Emplois Canada, UNICEF (plan du site), NHS Jobs, service public suédois de l'emploi, et par le flux partenaire d'unvacancies.org : PNUD, HCR, PAM, stages de l'ONU |
| **Orientée** | on ne lit pas, mais on donne le bon portail d'État, vérifié | 136 pays sur 198 |
| **Reconnue** | le pays est compris dans une phrase, sans portail sûr à donner | les 62 autres |

Pays avec un portail : Afrique 40/54, Europe 41/46, Amériques 24/35, Asie 29/49, Océanie 2/14.
`python3 scripts/sonde-officiels.py` relit chaque adresse ; `--non-lus` retente les portails
officiels connus qui ne répondaient pas depuis notre session, **à lancer depuis le serveur**.
Refusés avec leur raison sous `SOURCE_CATALOG` : la BID (membres seulement), l'AUF, la BAD et le FMI
(mur anti-robot, aucune autre voie trouvée). Le PNUD, le HCR et le PAM refusent toujours les robots
chez eux : on passe par le relais qui offre leurs postes, et on dit « via unvacancies.org ».

**Ce qui répond, ce qui complète, ce qui n'a rien à y faire** (v5.2, `tests/test_filtre_juste.py`) : un pays nommé écarte les annonces sans pays et celles du bout du monde ; les voisins
complètent, pays écrit sur la ligne ; un poste d'un autre continent ne paraît que si rien n'est ouvert plus près, dans les deux sens ; s'il n'y a rien sur place, le bot le dit avant la liste. Un stage demandé ne rend que des stages, une formation ni bourse ni emploi. Deux postes au
même intitulé dans deux pays restent deux offres. À défaut du métier, le même domaine dans le pays, annoncé comme tel.

**Classement** : `api/pertinence.py`. Tout le pool est lu, le métier est cherché en français et
en anglais, et ce qui ferme une offre (nationalité, niveau, années, poste interne, pays exclu)
est jugé **avant** la coupe à dix. Une source se lit par `main.lire_source`, et nulle part ailleurs.

## Profilage : un champ demandé doit SERVIR

**`nationalite` était demandée et n'agissait nulle part** (corrigé en v4.57). Treize occurrences
dans le code : la question d'onboarding, un schéma JSON, un récapitulatif, une chaîne de prompt.
**Aucune dans un tri ni dans un score.** Pendant ce temps `pays_exclus` — ce que l'utilisateur ne
*veut* pas — était filtré de façon déterministe. NexMove respectait donc rigoureusement « pas la
France », et pas du tout « je suis béninois, cette bourse est réservée aux Indiens ».

**Ce que ça coûtait, mesuré** : sur 30 sources et 452 titres des domaines bourse, fellowship,
financement et formation, **16 offres (3,5 %) sont fermées à un candidat béninois** — Commonwealth
(le Bénin n'en est pas membre), « (India) », « For Nigerians », « for South African Students ».
Elles cessent d'être proposées. Le chiffre était un **plancher** : on ne lisait que le titre, l'URL
et le début de l'extrait, et seulement en anglais.

**Depuis la v4.75**, la règle lit aussi le français, et la collecte lit la condition dans l'article
entier quand le flux le livre (`sources_officielles.pays_exiges`). Elle est rangée dans `eligibles`,
que tout le classement respecte. **Une liste montrée à quelqu'un passe par `main._ouvertes_a`** :
le filtre ne vivait que dans la recherche d'offres, et `/formations` l'ignorait.
`scripts/sonde-eligibilite.py` mesure le tout.

**Pourquoi on exclut ici alors qu'ailleurs on préfère avertir** : une offre réservée à une autre
nationalité n'est pas *moins pertinente*, elle est **impossible**. La proposer, c'est faire
postuler dans le vide — le tort exact de la source gelée de la v4.54. Trois garde-fous l'encadrent :
une marque d'inclusion (« African », « all nationalities », « francophone ») **bat** une marque de
restriction ; le filtre **s'abstient** quand le pays du candidat lui est inconnu ; et il **ne vide
jamais** le pool de résultats.

**Deux fuites de ce garde-fou, trouvées en le mesurant contre lui-même** et non en le relisant :
`\bafrican?\b` matchait « **South** African », donc trois bourses sud-africaines étaient épargnées
à tort (11 écartées → 16 après correction) ; et « South-**African** » avec trait d'union échappait
au motif, `\s` ne matchant pas le tiret. Réserve écrite : « East African », « Southern African » et
« North African » excluent aussi un Béninois et ne sont **pas** traités — les écrire demanderait
d'énumérer les pays de chaque région, et une liste fausse exclurait à tort.

**Les critères durs passaient à la trappe par troncature.** La chaîne de profil envoyée au
relecteur qualité était construite dans l'ordre résumé, formations, expériences, compétences,
*puis* objectif, financement, nationalité — et le relecteur n'en recevait que les **400 premiers
caractères**. Un résumé de 200 plus deux formations suffisent à dépasser 400 : les critères qui
décident de l'éligibilité étaient coupés **avant d'arriver**. Il jugeait sur le récit du candidat
et jamais sur ses contraintes. Les critères durs sont désormais **en tête** (une troncature ne doit
pas pouvoir retirer ce qui décide) et la fenêtre est passée à 600.

**Quatre chaînes de profil existent, et c'est un test qui l'a appris.** Deux alimentent des prompts
qui demandent explicitement d'évaluer « l'éligibilité » et ne recevaient pas la nationalité : elles
la reçoivent. La quatrième, celle de la veille, s'en passe **exprès** — elle nourrit une mesure de
proximité sémantique, où « béninoise » ferait remonter les offres citant le Bénin par ressemblance
de mots et non par pertinence.

**`certifs_langue` et `niveau` n'atteignaient aucun prompt** non plus. Ils étaient demandés pendant
l'onboarding et affichés dans le récapitulatif. Demander une information qu'on n'utilise pas n'est
pas neutre : ça allonge l'onboarding et ça laisse croire que la réponse a servi.

## Sources d'opportunités, suite

**Le type déclaré d'une source est désormais mesuré, pas supposé** (v4.55). Jusqu'au 19/12 au
soir, chaque source était typée d'après le NOM de sa rubrique. Le contrôle — classer les titres
que chaque source sert vraiment — a trouvé un faux : le flux général d'Opportunities for Youth,
déclaré `fellowship`, servait 56 % d'emploi. Il est passé en `emploi`. Le même contrôle a
trouvé un vrai doublon (ce flux était déclaré deux fois, avec et sans `www.`), qui portait en
silence cet hôte à SEPT requêtes par cycle au-dessus de notre propre plafond de six : les deux
gardes normalisent désormais l'hôte avant de compter.

**Le compte par domaine, honnêtement.** La demande du Propriétaire était « au moins
50 sources fonctionnelles dans chaque domaine ». L'emploi y est. Les quatre autres progressent
sans y être, et ce n'est pas faute d'avoir cherché : **396 candidates ont été sondées** en deux
journées, et voici ce que la mesure dit du web tel qu'il est aujourd'hui.

| Domaine | 17/12 | 18/12 | 19/12 | **19/12 soir** | Objectif | Ce qui bloque |
|---|---|---|---|---|---|---|
| emploi | 16 | 57 | 60 | **62** | 50 | atteint |
| bourse | 6 | 13 | 25 | **25** | 50 | une poignée de blogs sérieux, beaucoup de sites morts ou en 403 |
| formation | 4 | 14 | 19 | **22** | 50 | presque aucune plateforme ne publie de flux ; les API demandent une clé |
| fellowship | 1 | 8 | 10 | **9** | 50 | recouvre largement « bourse » : ce sont les mêmes sites, autrement rangés |
| ong *(postes en ONG)* | 1 | 4 | 6 | **2** | 50 | les grands employeurs (ReliefWeb v2, UNDP, Devex) exigent une inscription ou interdisent la lecture automatique |
| financement *(subventions)* | — | — | — | **3** | 50 | séparé d'« ong » le 19/12 au soir |
| bénévolat | — | — | — | **2** | 50 | séparé d'« ong » le 19/12 au soir |

**Fellowship recule de 10 à 9, et c'est une correction, pas une perte** : la source retirée
était un doublon mal typé, pas une source de plus. Un chiffre qui monte parce qu'on compte deux
fois la même chose ne sert personne.

**`ong` a été SÉPARÉ** (v4.56, sur décision du Propriétaire). Ce mot ne nommait pas un domaine
mais un **secteur**, et il couvrait trois offres qui ne s'adressent pas aux mêmes personnes et
n'appellent pas le même dossier :

| type | ce que c'est | comment on y postule | actives |
|---|---|---|---|
| `ong` | un **poste** dans une ONG | avec un CV | 2 |
| `financement` | une **subvention** pour un projet, une organisation, une startup | avec un projet et un budget | 3 |
| `benevolat` | un **engagement non rémunéré** : ambassadeur, mentor, conseil de jeunes | avec une candidature, sans salaire | 2 |

**Ce n'était pas qu'une question de compte.** `ong` était rangé **avec `emploi`** dans le filtre
de `_feed_candidates` : quelqu'un qui demandait un emploi recevait donc des subventions pour ONG
et des appels à bénévoles. Un jeune à qui l'on répond « voici un emploi » en lui servant un appel
à mentors bénévoles perd son temps, et nous perdons sa confiance. C'est ce tort-là que la
séparation corrige d'abord ; le compte n'en est que la conséquence. Un test porte désormais sur
le **filtre** et non sur les sources, parce que c'est lui le défaut.

**Ce que la séparation ne règle pas** : elle ne crée aucune source. Sept deviennent 2 + 3 + 2.
Un domaine découpé en trois n'est pas un domaine trois fois mieux pourvu.

**Une question de définition reste ouverte, et elle est du ressort du Propriétaire.**
**`bourse` et `fellowship` se recouvrent.** Mesuré sur les titres : une « Fellowship (Fully
Funded) » est un financement d'études, c'est-à-dire une bourse. Tant que les deux domaines
existent séparément, le même site compte dans l'un ou dans l'autre selon son étiquette.

Les quatre raisons de fond, mesurées et non supposées :
1. **Le RSS a largement disparu.** Sur les 260 candidates du 18/12, la majorité rend 404, 403,
   ou une page HTML servie en 200 à l'adresse `/feed` — un faux 404, que seul un lecteur
   attentif distingue d'un flux calme.
2. **Les portes qui restent ouvertes demandent une clé ou interdisent l'accès.** L'API de
   ReliefWeb filtrerait par PAYS, donc par Bénin : ce serait la meilleure source ONG du
   catalogue. Sa v2 exige un « appname » approuvé — la démarche est détaillée plus bas, et elle
   attend une information que seul le Propriétaire a. L'API de Coursera, elle, répond
   parfaitement et son `robots.txt` l'interdit : on ne la déclare pas.
3. **Gonfler le chiffre serait facile et malhonnête.** Le 19/12, sur 118 rubriques sondées,
   **62 ont été mises de côté** alors qu'elles servent des éléments récents : soit elles
   recopient le flux général du même site — une requête par cycle pour rien — soit elles
   tombaient sous le plafond ci-dessous. Elles sont listées au suivi, avec leur compte
   d'éléments : c'est un vivier à re-mesurer, pas une liste de refus.
4. **On ne frappe pas un site plus de six fois par cycle**, flux déjà déclarés compris. La
   cadence du cron vit dans la crontab du VPS, pas dans le dépôt : on ignore combien de fois par
   jour on frapperait. Dix-sept requêtes par cycle sur un petit WordPress, ce serait se
   comporter comme ce qu'on prétend ne pas être. Deux exceptions nommées et justifiées : Jobicy
   et We Work Remotely, gros sites dont les libellés de métier ne se recouvrent pas (0 à 36 %
   mesuré le 18/12).

**La suite, pour franchir les 50 ailleurs qu'en emploi**, n'est pas « trouver d'autres flux » :
c'est lire les listes **rendues par le serveur** (`kind: "html"`) et les **API derrière le
JavaScript** (`kind: "json"`), site par site, avec un motif écrit à la main — la méthode qui a
fait entrer `jobsbenin.org`, `gouv.bj`, `emploisbenin.bj`, FUN-MOOC et l'ANIP. C'est du travail
à l'unité, une source à la fois, et c'est le seul chemin qui reste.

**Une source peut mourir sans cesser de répondre** (v4.54). C'est le défaut que les contrôles
n'attrapaient pas, et il est plus grave que les autres. Mesure du 19/12 : `mladiinfo.eu` sert
du 2026 dans son flux général et du **2019-2025 dans ses six rubriques**. Celles-ci répondent
200, rendent douze éléments, et leurs titres sont de vraies opportunités — closes. « Emerging
Voices Journalism Fellowship 2024 » est une offre, et elle est fermée depuis deux ans. Dix
rubriques ont été écartées sur ce seul motif. **Une source gelée est pire qu'une source
absente : elle fait postuler dans le vide** — la raison exacte pour laquelle `matchworks.app`
reste derrière son drapeau. La mesure vit désormais dans `fraicheur_de_flux()`, partagée par
les **deux** sondes, avec une fenêtre **glissante** de 400 jours et non « l'année en cours » :
au 2 janvier, un flux sain ne contient que du mois précédent et serait condamné à tort.
Vérification faite sur les 72 flux actifs du catalogue : **aucun n'est gelé**.

**Les rubriques : un même site, dix portes** (v4.54). Les sites neufs manquent, mais un site
déjà déclaré publie dans dix à vingt rubriques, chacune avec son flux. Les slugs ne se
devinent pas — l'essai du 18/12 a échoué, et deux sites n'utilisent aucun préfixe
`/category/` — alors on lit le `category-sitemap.xml` de chaque site, qui liste les vraies.
118 relevées ainsi, 24 retenues, **+221 URL distinctes** au-dessus des 82 que ces hôtes
servaient déjà. Un détail qui a failli passer : le plafond de six requêtes avait d'abord été
calculé **en oubliant les flux déjà déclarés**, et trois hôtes passaient à sept. Un test
compte désormais le catalogue entier.

**Une rubrique peut exister sans avoir de flux** (v4.55). Deuxième passe, partie du COMPTE et
non d'une liste de sites : où reste-t-il de la place sous le plafond, et que peut-elle rendre
aux domaines les plus pauvres ? Les 23 rubriques d'`opportunitiescircle.com` sont réelles — son
`category-sitemap.xml` les donne — mais `/<rubrique>/feed/` y répond **200 en servant du HTML**.
Les flux par rubrique sont coupés ; le flux général, lui, est bien du RSS. Une sonde qui
s'arrête là conclut « 12 rubriques vides ». La page de rubrique, elle, est rendue par le serveur
et porte ses offres : cinq sont entrées en `kind: "html"`, avec un motif qui exige un slug d'au
moins 20 caractères — sans quoi les liens de rubrique, eux aussi des slugs à la racine,
entreraient comme des offres. Prix à connaître : une page de rubrique pèse **~460 Ko** contre
quelques Ko pour un flux, soit ~2,3 Mo par cycle sur ce seul hôte — le premier endroit où
regarder si la collecte ralentit.

**Trois places libres sont restées vides, et c'est un résultat.** On ne remplit pas un quota
avec une source qu'il faudrait mal étiqueter : `scholars4dev.com/non-degree-scholarships` sert
10 éléments réels mais ce sont des **bourses**, pas des formations ; la déclarer en formation
aurait refait l'erreur corrigée le matin même. `scholars4dev.com/fellowship` n'a que trois
éléments, dont une offre de 2023 et un article de liste. `opportunitiescircle.com/jobs` ne sert
que les recrutements du site lui-même. Les raisons sont écrites source par source dans
`api/main.py`.

**Trois formats sont lus** :

| `kind` | Lecteur | Pour quoi |
|---|---|---|
| (absent) | `fetch_rss` | les flux RSS |
| `html` | `fetch_html_listing` | les pages de liste **rendues par le serveur** (v4.16), parce que la plupart des sites d'emploi ouest-africains n'ont pas de flux. Déclare un `"motif"` d'URL d'offre ; un test échoue s'il manque. |
| `json` | `fetch_json_listing` | l'**API publique** qu'une page en JavaScript interroge (v4.48 pour FUN-MOOC, v4.52 pour l'ANIP). Déclare `"chemin"` (la clé qui porte la liste) et `"champs"` (la correspondance, chemin pointé accepté : `media.0`). |

**Une page en JavaScript n'est plus un refus définitif** (v4.52). Elle ne sert aucun lien
d'offre dans son HTML, c'est vrai — mais elle interroge une API, et cette API répond en JSON.
La méthode : ouvrir la page dans un navigateur sans tête, écouter les réponses JSON, garder
celle qui porte la liste, la déclarer en `kind: "json"`. C'est ainsi que l'**ANIP** est entrée,
avec ses recrutements séparés à la source des avis de marché.

**Atom était un angle mort du lecteur** (v4.53). `fetch_rss` parcourait `root.iter("item")` :
c'est le nom que RSS 2.0 donne à ses entrées. Atom les appelle `<entry>`, dans son propre
espace de noms. **Tout flux Atom se lisait donc « source calme, rien aujourd'hui »** — 200, un
flux valide de 25 Ko, zéro élément, aucun message. Trouvé en sondant une candidate, corrigé
pour les deux formats, mesuré avant/après sur des flux réels (0 → 10 éléments sur Atom, aucun
changement sur les flux RSS). C'était une famille, pas un exemplaire : la correction porte sur
le lecteur, pas sur une source.

**Cinq sources sont mortes en silence, et c'est le vrai enseignement du 18/12.** Elles étaient
déclarées, interrogées à chaque cycle, et rendaient zéro depuis un temps que personne ne
savait dire. Deux en 404 (`scholarshipsads.com`, `armacad.info`), une en 502
(`oxfordscholarships.com`), une en délai dépassé (`opportunitydesk.org`, 35 s à chaque
recherche) — et une cinquième qui ne ressemblait pas du tout à une morte :
`afterschoolafrica.com` répond 200, sert un flux RSS valide et **un** élément. La sonde
affichait « OK ». Ce qui l'a démasquée, c'est son titre : **« Hello world! »**, l'article par
défaut de WordPress. D'où la règle désormais outillée : **la sonde imprime deux titres, pas
seulement un compte.** Un compte d'éléments ne dit pas si ce sont des opportunités.

Deux sources ont d'ailleurs été écartées sur cette seule lecture, après avoir passé toute la
vérification technique : `jobwebethiopia.com` ne sert plus que du spam de casino, et
`youthvillage.co.za` de l'actualité people. HTTP 200, flux valide, dix éléments : la technique
disait oui, le contenu disait non.

**Une troisième porte : le PLAN DU SITE** (v4.53). `jobivoire.ci` avait été refusé deux fois —
« zéro lien d'offre extrait, quel que soit le motif essayé » — et c'était exact de sa page de
liste. Ouvert dans un navigateur sans tête, on y voit vingt offres apparaître après coup, mais
**aucune réponse JSON n'est échangée** : les données arrivent inscrites dans la page. Ni la voie
HTML ni la voie JSON ne l'ouvraient. Son `/plan-du-site`, lui, est rendu par le serveur, avec de
vraies ancres et de vrais intitulés : 536 offres listées, 30 lues sans une ligne de code
nouvelle. Attention — cela ne vaut que pour un plan du site **en HTML** : un `sitemap.xml` ne
porte que des URL, sans intitulé, et le lecteur n'en tire rien (vérifié sur `yaemploi-ici.com`,
`emploisbenin.bj` et `matchworks.app`). La même porte a fait entrer `minajobs.net` et
`jobberman.com`, deux sites dont le `/feed` rendait une page HTML en 200.

**Ce qui reste écarté, et pourquoi** : `jobbenin.com` — et la raison a changé le 18/12/2026,
ce n'était pas le JavaScript. Le site se rend entièrement en navigateur sans tête, 66 liens, et
ne contient **aucune offre**, dans aucune catégorie. Il est vivant et ne publie rien.
`setondji.org` : ses offres existent (186 dans son sitemap), et son `robots.txt` **interdit** ce
chemin — un non, pas un obstacle. `api.coursera.org` : l'API répond parfaitement, et son
`robots.txt` l'interdit aussi. `anpe.bj` (503), `emploibenin.com` (403), `fr.indeed.com`
(conditions d'utilisation).
Tous restent atteignables par la recherche web. La liste complète des refus, chacun avec sa
raison relevée, est dans `api/catalogue.py`, juste après `SOURCE_CATALOG`.

À ne pas confondre : **`emploisbenin.bj` est VIVANT et déclaré** depuis le 11/12/2026. Le refus
de novembre portait sur `emploibenin.com`, un autre site.

## Dates : ne jamais servir une information périmée
Une information datée qui ne porte pas sa date devient fausse toute seule, sans erreur, sans
log, sans que personne ne s'en aperçoive. Trois endroits où ça se jouait, corrigés le
26/11/2026 (v4.18) :

| Où | Avant | Maintenant |
|---|---|---|
| **Recherches web** (`/parcours`, `/visa`, `/canada`, `/logement`, `/ecoles`, `/recours`…) | « 2026 » écrit en dur dans 15 requêtes. Le 2 janvier, elles seraient allées chercher le calendrier de l'année passée. | `_annee_courante()` pour ce qui se renouvelle par année civile (frais, barèmes, rondes) et `_annee_scolaire()` pour les calendriers universitaires, qui rend « 2026 2027 » comme les sources officielles l'écrivent. |
| **Prompts du modèle** | Aucun ne disait quel jour on était : le modèle raisonnait sur la date de son entraînement et parlait au présent d'éditions closes. | `llm.bloc_date()` est préfixé à **tous** les prompts système dans `call_groq` — le seul passage obligé des 28 appels. Recalculé à chaque appel, jamais à l'import. |
| **Bandeau de la vitrine** | Texte figé, aucune date : il invitait depuis des semaines à préparer un dossier Campus France sans que rien ne sache si la campagne était ouverte. | Liste `CAMPAGNES` datée dans `web/index.html`. Parmi les fenêtres ouvertes aujourd'hui, celle dont l'échéance est la plus proche s'affiche ; quand aucune ne correspond, **il n'y a pas de bandeau**. |

**Pourquoi « la plus proche » et non « la première »** : les fenêtres se chevauchent (entretiens
Campus France jusqu'au 15 mars, vœux Parcoursup jusqu'au 11), et un classement par ordre
d'écriture aurait caché la date couperet derrière la période qui dure.

**Comment on apprend que la liste s'épuise** : `tests/test_banniere.py` échoue quand il reste
moins de 21 jours de campagnes. Un mécanisme qui se tait quand il n'a plus rien à dire est un
mécanisme qu'on oublie ; ici c'est la CI qui prévient, avec trois semaines d'avance. Les dates
se relèvent sur **benin.campusfrance.org** — et seulement là : en novembre 2026 les
agrégateurs tiers annonçaient le 15 et le 20 novembre, la page officielle disait le 1er
décembre.

## Bannières de la vitrine (v4.21)
Le bandeau est la première chose qu'un visiteur lit. Il **fait défiler** les programmes ouverts
et à venir, de pays différents : chaque programme reste dans la rotation jusqu'à sa date limite,
puis en sort seul (règle du Propriétaire du 26/11/2026), et les programmes qui arrivent sont
annoncés pour qu'on se prépare tôt (demande du 27/11/2026).

Rappel de la décision de campagne, souvent mal résumée : la campagne démarre à sa date de
décembre, mais **on ne communique pas sur l'échéance Campus France** tant que l'outil n'a pas été
présenté. Ce n'est pas une campagne « passive » — une première rédaction de cette page le disait,
à tort.

| Pièce | Rôle |
|---|---|
| `CAMPAGNES` dans `web/index.html` | relevé officiel intégré à la vitrine, affiché tout de suite, sans attendre le réseau |
| Table `bannieres` | la file côté serveur : pays, phrase, URL source, fenêtre, date d'ouverture, statut |
| `POST /api/offres/chercher` | public : la barre de recherche du site. En POST pour que le texte tapé n'entre dans aucun journal ; rien n'est gardé |
| `GET /api/offres`, `/api/offres/plan`, `/api/offres/<id>` | publics, gardés 15 minutes : lus par le Worker du site (`vigie/offres.mjs`), qui met en page `/offres` et `/o/<id>` |
| `GET /api/temoignages`, `GET /api/prix` | publics : les avis relus, et le prix d'une annonce (0 tant qu'il n'est pas fixé) |
| `GET /api/banniere` | public : `items` (la rotation) + le premier programme à la racine, pour la vitrine v4.20 |
| `POST /api/banniere/refresh` | cron (`nex-cron.sh banniere`) : cherche dans des pays **absents** de la file |
| `/banniere` (admin) | voir, `valider`, `retirer`, `ajouter` (avec date d'ouverture facultative), `rafraichir` |

**Trois types d'entrées sur la vitrine** : *ouvert* (compte à rebours sous dix jours), *bientôt*
(date d'ouverture **officielle** connue ; l'annonce s'arrête la veille de l'ouverture), *à
surveiller* (appel attendu mais pas publié — ces entrées n'affichent **aucune date**, un test le
vérifie, et expirent à une date de révision au lieu de devenir fausses).

**Ordre** : l'échéance ouverte la plus proche d'abord, puis les annonces, puis ce qui est à
surveiller ; les pays alternent sans casser la tête de liste. Si l'API répond pendant
l'affichage, la rotation repart en tête ; plus tard, elle reprend là où en était le visiteur.

**Quatre règles non négociables**, dans cet ordre :

1. **Le modèle n'écrit jamais la phrase affichée.** Il extrait des champs ; la phrase est
   assemblée par `_banniere_phrase()`. La date montrée est donc celle qui est en base.
2. **Une URL absente des résultats de recherche est rejetée.**
3. **Pas de date limite lisible, pas de bannière.** Échéance à moins de dix jours : écartée.
4. **Ce que trouve le cron n'est pas public avant validation humaine** (`/banniere valider`).
   Les règles 1 à 3 garantissent qu'une date vient d'une vraie page, pas que cette page dit vrai :
   le 27/11/2026, les agrégateurs donnaient la première soumission Campus France au 15 et au
   20 novembre, la page officielle disait le 1er décembre. Désactivable (`BANNIERE_VALIDATION=0`),
   mais ce serait parier sur les agrégateurs.

**Pourquoi peu de pays pour l'instant.** Au 27/11/2026, aucun programme hors France n'a pu être
vérifié sur une source officielle comme ouvert aux candidats béninois avec au moins dix jours
devant lui : appels 2027 clos (MEXT, Fulbright), pas encore publiés (Türkiye Bursları, Stipendium
Hungaricum), derrière une agence nationale aux dates non publiques (Maurice), ou site officiel
injoignable (E-JUST). La variété viendra à mesure que les appels sortent — `/banniere rafraichir`
dit ce qui a été cherché, y compris quand rien n'est trouvé.

**Accessibilité** : pause au survol et au focus, bouton « suivant » de 44 px, aucune rotation
automatique si le visiteur a demandé moins de mouvement, rotation non annoncée aux lecteurs
d'écran sauf quand la personne demande la suite. Le texte de l'API entre par `textContent`.

## L'accueil s'adapte à la personne (v4.72)
Il n'y a plus de parcours d'inscription unique. `api/accueil.py` (module pur, sans IA ni réseau)
lit ce que la personne dit et choisit la suite :

| Ce qu'on sait | Ce qui change |
|---|---|
| Le bouton cliqué sur le site (recruteur, testeur, retour, orientation) | le premier message |
| L'indicatif WhatsApp | on commence par ce pays, et on le dit ; Telegram ne suppose rien |
| La situation (élève, étudiant, diplômé, sans emploi, artisan, cadre, projet) | la première question ; l'élève part en orientation, sans CV ni alertes |
| Le but, le domaine, le pays | jamais redemandés ; ce qui manque est demandé, une chose à la fois |
| « c'est pour ma sœur » | questions à la troisième personne, rien n'entre dans le profil de celui qui écrit |

**Trois questions au plus**, puis on cherche avec ce qu'on a. « Peu importe » est une réponse.
Les alertes se proposent **après** un premier résultat, une seule fois, et s'acceptent sans CV.
Ce que la personne a dit l'emporte ensuite sur ce que l'analyse du CV en déduit.

Le nom du compte n'entre pas dans l'accueil : il partirait au modèle avec l'historique, ce que
la page de confidentialité exclut. Tests : `tests/test_accueil_adaptatif.py`.

## Garde-fous déterministes (jamais confiés au modèle)
Trois situations où une réponse improvisée coûterait trop cher. Toutes détectées par
expression régulière dans `api/orientation.py`, testées, et placées **avant** tous les flux
guidés — un questionnaire en cours ne retient jamais quelqu'un dans l'une de ces situations.

| Situation | Ce que fait le bot |
|---|---|
| **Arnaque** (« paie et je te garantis le visa », voie illégale) | Énonce la règle : un vrai employeur, une vraie école, une vraie ambassade ne demandent **jamais** d'argent. Nomme les guichets officiels, puis propose la voie légale. |
| **Détresse** (souffrance profonde) | Accueille, dit qu'il n'est pas la bonne personne, oriente vers un humain de confiance, et reste disponible. |
| **Refus de visa ou d'admission** | Part sur `/recours`, pas sur l'information générale — le pire moment pour réexpliquer comment déposer. |

Les frais légitimes (Campus France, TLS/VFS/Capago, scolarité, loyer, caution) ne déclenchent
rien : crier au loup les rendrait suspects.

## Les commandes
Un message qui commence par « / » est cherché dans **`api/commandes.py`** : une table, un mot, une
commande, et une seule règle, **le mot le plus long gagne**. `main.py` a une fonction par commande
(`_cmd_<nom>`), listées dans `_COMMANDES`. Ajouter une commande, c'est ces trois lignes ;
`tests/test_commandes.py` vérifie qu'elles vont ensemble, et que le bot ne propose jamais une
commande qui n'existe pas.

## Chaîne d'aiguillage du texte libre
Avant les commandes, un message libre traverse une chaîne de 22 étapes : détresse, arnaque,
annonce collée, lien, parcours guidés, retours, faits produit, questions en attente, codes,
recruteur. **L'ordre est dans `api/routage.py`** (module pur), avec pour chaque étape la raison
de sa place ; `main.py` n'exécute que les gestionnaires. Les v4.25 à v4.28 avaient chacune
déplacé un bloc de cette chaîne sans qu'aucun test ne regarde l'ordre.

`tests/test_chaine_routage.py` verrouille les invariants payés par un incident (un lien passe
avant toute question en attente, l'annonce collée avant le lien…) et rejoue
`tests/jeu_chaine.jsonl` : un état de session, un message, l'étape attendue. Comme pour le jeu
de routage, seules les lignes `"source": "terrain"` mesurent quelque chose.

**La seconde moitié aussi (v4.31).** Après les commandes viennent 15 étapes : réparation de
conversation, suivi d'un document déjà analysé, questionnaires par étape, pré-onboarding,
captures de profil, édition de profil, changement de cible, suites de ce qui vient d'être
montré (documents, lien, offres, orientation), mots-clés, commande inconnue, puis le
conseiller, toujours en dernier : c'est ce qui garantit qu'un message reçoit toujours une réponse.
646 scénarios (37 messages × 17 états) rejoués avant et après l'extraction : sorties, appels
récursifs, profil et état de session identiques.

**Journal des ratés (`/misses`, `/rapport`).** Chaque fois que le modèle improvise une réponse
sans qu'aucune route ait pris le message, le message est compté « sans route » et journalisé,
avant comme après l'inscription (avant la v4.30, seuls les inscrits l'étaient). E-mails et
numéros sont masqués à l'écriture ; les noms ne le sont pas, d'où le rappel de relire dans
`/misses jeu`. Les ratés sont regroupés par famille de mots (emploi, bourse, études, départ,
documents, prix, orientation, autre) : une liste écrite à la main, qui regroupe sans router.

**Un retour dit en français (v4.31).** Personne ne tape `/avis` ni `/bug`. `routage.retour_dit`
croise une **cible** du produit (le lien, le test, ton truc, toi) avec une **panne** (ne passe
pas, bloqué, vide, erreur), et ajoute « réponse à côté », « signalement » et « hors produit » —
une difficulté de la vie (visa refusé, marché de l'emploi, école fermée) n'est pas un bug.
Mesure du 10/12/2026 : la liste de tournures exactes qui précédait voyait **9 plaintes sur 50** ;
les familles en voient 50 sur 50 sur ce lot, **59 %** sur un lot écrit après coup (le seul
chiffre honnête), et **zéro faux positif** sur les trois lots. Ce qui échappe encore aux
familles est signalé par le conseiller lui-même, dans le JSON qu'il rend déjà (aucun appel de
plus), et **pour le journal seulement** : sa réponse visible ne change pas, donc un faux
positif du modèle coûte une ligne de journal, jamais une demande perdue.

**Deux questions d'affilée sans rien faire avancer (v4.32).** `_relance_en_boucle` arrête la
deuxième redemande consécutive, la remplace par un message qui nomme les quatre types de
demandes, et journalise le cas sous `clarif_repetee`. Ce garde-fou ne comptait que ce que
`_est_relance` reconnaissait, c'est-à-dire neuf tournures du type « peux-tu préciser » :
mesuré le 10/12/2026 sur `tests/jeu_relances.jsonl`, **0 relance vue sur 20** écrites sans
reprendre ces tournures. Il ne gardait donc presque rien. Depuis, on ne devine plus la
formulation : un message qui nomme une commande, ou dont la dernière question propose au bot
d'agir (« on attaque la lettre ? »), fait avancer ; toute autre question compte comme un tour
sans avancée. **20 sur 20** sur ce lot, **zéro faux positif** sur 25 clôtures contextuelles.
Limite : les trois lots sont écrits, aucun ne vient du terrain, et le compteur ne voit que les
tours du conseiller. Les questions déterministes (domaine, objectif ambigu, reconversion),
chacune plafonnée à une par session, n'y entrent pas.

**L'étape recruteur ne paie plus pour les candidats (v4.32).** Elle réutilisait les indices du
routeur d'intention, qui contiennent « cv », « bourse », « emploi », « profil » : des mots que
candidat et recruteur emploient autant l'un que l'autre. Mesure : **6 des 68 messages** du jeu
de routage payaient un appel au modèle avant d'atteindre les mots-clés gratuits, tous des
messages de candidats. L'étape a maintenant ses propres indices, côté employeur seulement, et
une posture candidat élargie aux possessifs (« mes candidatures », « mon cv »). **0 sur 68**
après, les sept messages de recruteurs testés étant toujours pris.

## Programme testeurs
Le palier **testeur** n'est ni gratuit ni payant : même confort que le Premium (pas de quota,
pas de filigrane), mais surtout **le bot sait qu'il parle à un testeur** et peut lui demander
un retour au bon moment.

Un retour n'a pas besoin de commande : « ça marche pas », « j'ai pas compris », « c'est bizarre »
sont enregistrés, transmis à l'admin **avec la réponse qui précédait**, et comptés dans `/rapport`.
C'est la correction d'un défaut constaté : les meilleurs retours arrivaient dans le WhatsApp
personnel du propriétaire et n'entraient jamais dans le produit.

## Offre de lancement : tout est gratuit jusqu'au 1er mars 2027
Les formules et les packs de crédits **restent affichés avec leurs prix** — le modèle
économique n'est pas effacé, c'est la gratuité qui est datée. Pendant le lancement, qui
accepte d'être testeur (`/testeur`, ou « je veux être testeur ») obtient l'accès complet
sans quota jusqu'au `LANCEMENT_FIN`.

Ce que la gratuité achète n'est pas du volume, c'est du retour de terrain : la seule chose
qui ait jamais trouvé un défaut dans ce produit.

**L'offre s'arrête d'elle-même.** L'échéance est une date (`LANCEMENT_FIN`, surchargeable par
variable d'environnement), et le statut testeur expire par le mécanisme d'abonnement qui
existait déjà — `premium_until`. Le 2 mars, `/offres` redevient une page de tarifs et les
quotas ci-dessous reprennent, sans qu'une ligne de code change. Une promotion qui ne sait pas
s'arrêter devient un produit gratuit par oubli.

Deux pièges verrouillés par `tests/test_lancement.py` : un abonnement payant plus long que
l'offre n'est **jamais** dégradé en « testeur jusqu'au 1er mars » ; et « je veux être testeur
de logiciels » est une question de métier, pas une adhésion — la première version de la règle
de langage changeait le statut de qui parlait de sa carrière.

## Quotas gratuits (par jour)
Divisés par deux le 26/11/2026. Chacun est surchargeable par variable d'environnement.
Ils ne s'appliquent pas aux testeurs, donc en pratique pas avant le 2 mars 2027.

| Action | Gratuit | Variable |
|---|---|---|
| Analyse de CV | 4 | `FREE_CV_DAILY` |
| Recherches `/veille` + `/mobilite` | 3 | `FREE_VEILLE_DAILY` |
| Captures guidées (vision) | 6 | `FREE_GUIDE_DAILY` |
| Messages vocaux | 10 | `FREE_VOICE_DAILY` |
| Audit d'un lien | 2 | `FREE_LINK_DAILY` |
| `/chances` | 1 | `FREE_SCORE_DAILY` |
| `/commentpostuler` | 1 | `FREE_APPLY_DAILY` |
| Simulation d'entretien | 1 | `FREE_SIM_DAILY` |

Admin, testeurs et abonnés : aucun quota. Au-delà de la limite gratuite, un **crédit** peut
être consommé à la place.

## À vérifier avec le Propriétaire, semaine du 28 décembre 2026
Rien de ceci ne se voit depuis le dépôt : chaque ligne demande le serveur, Meta ou Cloudflare. Ne jamais coller une clé dans une conversation.

**`./scripts/verifier-serveur.sh`** répond d'un coup aux points 1, 2, 3 et 5 (v4.99.10). Son résultat ne contient aucun secret.

1. **Clés du `.env`**, `META_APP_SECRET` d'abord : sans elle, `deploy.sh` s'arrête (v4.95) et WhatsApp reste fermé.
2. **Tâches planifiées** : `crontab -l` sur le serveur, comparé à `scripts/nex-cron.sh`. Une ligne est nouvelle depuis la v4.99.1 : `accords`.
3. **Sauvegarde hors du serveur** : `docs/SAUVEGARDE.md`. Aujourd'hui, un serveur perdu emporte ses sauvegardes.
4. **Surveillance extérieure** : `VIGIE_TELEGRAM_TOKEN` et `VIGIE_CHAT_ID` dans Cloudflare (`docs/RUNBOOK.md`).
5. **Verrou des fichiers lus à part** : le noyau du serveur a-t-il Landlock (`docs/SECURITE.md`) ?
6. **Clé Gemini** : rattachée à une facturation, ou non (voir plus bas).
7. **Essais réels** : une recherche et une question d'éligibilité sur WhatsApp, un vocal sur Messenger.

## Ce qui est connu et non réglé
- `main.py` reste un monolithe (taille au tableau « Code ») : extraction progressive vers des modules purs
  et testés (modèle : `orientation.py`), au fil des zones qu'on touche. Pas de réécriture globale.
- **Le détecteur de retours plafonne vers 59 %** sur une tournure jamais vue (40 % sur les
  plaintes seules) : voir plus haut. Le conseiller rattrape le reste pour le journal, mais on ne
  sait pas combien, faute de terrain.
- Quotas et verrous par utilisateur vivent **en mémoire de chaque worker** (il y en a 2) : la
  limite réelle est donc le double de l'annoncée. Sans volume, c'est théorique.
- La politique de confidentialité ne connaît pas les **durées de conservation** chez les
  fournisseurs d'IA, et le dit plutôt que de les inventer. Le reste est désormais nommé :
  chaque fournisseur figure au tableau, et le lieu de stockage est renseigné — serveur loué
  chez Contabo, **dans l'Union européenne** (relevé sur le panneau Contabo le 26/11/2026).
  Le stockage est européen, le traitement par les modèles est américain. **Corrigé le 25/12/2026** : cette
  page et le site disaient que ces modèles ne reçoivent jamais l'identité de la personne. C'était faux pour un
  CV. Depuis la v4.86, l'e-mail et le téléphone sont retirés du texte d'un CV avant l'envoi ; le nom part avec le
  CV et avec les documents rédigés à ce nom, et le site le dit. Une photo de CV part telle quelle.
- **À vérifier par le Propriétaire : la clé Gemini est-elle rattachée à une facturation ?** Sur l'offre
  gratuite, Google peut lire et réutiliser ce qu'on lui envoie, et demande de ne pas y mettre de données
  personnelles (conditions de l'API Gemini, « Unpaid Services », lues le 25/12/2026). Un CV en est une.

## Documents de `docs/`
`docs/` ne contient **que** de la documentation opérationnelle : de quoi faire tourner, mettre à
jour et reconstruire le système. Dix fichiers, aucun doublon, chacun avec un rôle unique.

| Fichier | Rôle |
|---|---|
| **ETAT-ACTUEL.md** | ⭐ cette page — la référence sur ce qu'est le système |
| CHANGELOG.md | l'historique détaillé des versions |
| INSTALLATION.md | installer, mettre à jour, exploiter sur un VPS |
| DOMAINE-ET-TUNNEL.md | domaine, tunnel nommé Cloudflare, vitrine |
| GUIDE-WHATSAPP.md · GUIDE-MESSENGER.md | activer ces deux canaux (côté Meta) |
| SECURITE.md | ce qui est public, les secrets, la rotation des clés |
| SAUVEGARDE.md | sauvegarde chiffrée, restauration, changement de serveur |
| RUNBOOK.md | que faire quand ça casse — écrit pour quelqu'un d'autre que le constructeur |
| AUDIT-OUTILLE-2026-12.md | premier audit outillé (ruff, mypy, bandit) : ce qui a été corrigé, et ce qui est écarté avec sa raison mesurée |

Les documents de **stratégie** (monétisation, plan de lancement, kit de campagne, identité de
marque) ont été sortis du dépôt : il est public. Les anciennes analyses techniques et
spécifications ont été supprimées — elles décrivaient une architecture qui n'existe plus ; leur
contenu reste consultable dans l'historique Git.

## Entretenir cette page
Les chiffres ci-dessus (version, nombre de tests, modules, jobs CI) sont **vérifiés
automatiquement** par `tests/test_docs.py`. Si tu changes le système sans mettre cette page à
jour, la CI échoue — c'est volontaire : c'est ce qui empêche la documentation de redevenir
fausse en silence.
