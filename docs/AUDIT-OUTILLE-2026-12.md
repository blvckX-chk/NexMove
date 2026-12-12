# Audit outillé — 12 décembre 2026

> 📘 **Guide de tâche** · 12 décembre 2026 · **à jour**.
>
> Premier audit automatique complet du code, à la version **v4.38.0**. Ce document explique
> ce que chaque outil cherche, ce qu'il a trouvé, et ce qui a été écarté **avec sa raison**.
> Il se relit avant d'ouvrir un nouveau palier de règles.

## Pourquoi cet audit a eu lieu

Le Propriétaire a demandé s'il était possible de vérifier **toutes les lignes du bot** de manière
rassurante, ou s'il fallait confier cela à un développeur externe ou à un outil.

La réponse tenait dans un constat de la veille : **le seul défaut capable de planter la
production a été trouvé par un linter, pas par une relecture, ni par 1 320 tests.** Une variable
indéfinie sur un chemin que les tests ne pouvaient pas atteindre faute de clé API en local.

Lire 14 300 lignes à la main prendrait des jours et ne garantirait rien. Trois outils les
parcourent en moins d'une minute, et surtout **recommencent à chaque modification**. C'est cette
répétition qui rassure, pas l'exhaustivité d'une lecture unique.

## Les trois outils

| Outil | Ce qu'il cherche | Avant | Après |
|---|---|---|---|
| **ruff** (palier 1) | bugs réels : noms indéfinis, pièges async, sécurité | 134 | **31** |
| **mypy** `--check-untyped-defs` | types incompatibles dans les corps non annotés | 134 | 131 |
| **bandit** | failles de sécurité | 65 dont **6 HIGH** | 58 dont **0 HIGH** |

Avec *toutes* les règles ouvertes, ruff signale **7 458** points. Ce chiffre ne veut presque rien
dire : 4 121 sont des lignes trop longues, et une grande part du reste des docstrings absentes.
Les ouvrir d'un coup noierait les vrais défauts. D'où un découpage en paliers, écrit dans
`ruff.toml`.

## Ce qui a été trouvé, et corrigé

### 1. Aucune limite de taille avant de parser un flux externe · **sécurité, réel**

Le bot interroge seul **22 flux qu'il ne contrôle pas**. `ET.fromstring(r.content)` lisait la
réponse entière sans borne. Un flux piraté, mal configuré ou simplement cassé renvoyant un corps
énorme faisait gonfler la mémoire du conteneur — le genre de panne qui n'arrive jamais pendant
des mois, puis prend toute la production un dimanche.

`_xml_sur()` borne désormais à 4 Mo (le plus gros flux réel mesuré fait environ 900 Ko), rend
`None` plutôt que de lever — un flux hostile ne doit pas casser la recherche pour les 21 autres —
et **journalise** l'incident au lieu de l'avaler.

### 2. `lstrip("www.")` déformait les noms de domaine · **visible par l'utilisateur**

Deux endroits, tous deux dans un message qui **met l'utilisateur en garde** sur la fiabilité d'un
lien. `lstrip("www.")` ne retire pas le préfixe : il retire, en tête, tout caractère de
l'ensemble `{w, .}`.

| Domaine réel | Ce qui était affiché |
|---|---|
| `www.exemple.com` | `exemple.com` *(juste, par chance)* |
| `wallstreet.com` | `allstreet.com` |
| `wwf.org` | `f.org` |

Donner un domaine déformé au moment précis où l'on alerte quelqu'un décrédibilise
l'avertissement. Remplacé par `_sans_www()`, qui ne retire que le préfixe.

### 3. SHA1 signalé six fois en **HIGH** · **faux positifs, mais à déclarer**

Les six usages servent à dédupliquer une offre, à construire une clé de cache ou à nommer un
dossier. Aucun n'est une signature. `usedforsecurity=False` dit la vérité au lecteur **et** à
l'outil. Six alertes HIGH qui restent affichées finissent par en cacher une vraie.

### 4. Un motif d'expression régulière écrit deux fois · **fragile**

`orientation.py` testait un motif, puis le **ré-écrivait** pour lire son groupe. Correct
aujourd'hui, cassé le jour où quelqu'un modifierait l'un sans l'autre. Le résultat du test est
désormais conservé.

### 5. Neuf ré-exportations retirées par un autofix · **leçon de méthode**

La correction automatique de ruff a supprimé neuf imports « inutilisés » — et **la suite de tests
a cassé immédiatement**. `main.py` est volontairement une **façade** : il ré-exporte des noms que
les tests et les autres modules atteignent sous `main.X`. Un outil ne peut pas deviner cette
intention.

C'est la démonstration la plus utile de tout l'audit : **un autofix ne se fait jamais sans
rejouer les tests derrière.** Une note en tête de `main.py` explique maintenant la façade.

## Ce qui a été examiné et volontairement NON corrigé

Un *ignore* sans raison est une dette invisible. Chacun est écrit dans `ruff.toml`.

| Signalement | Nombre | Pourquoi on n'y touche pas |
|---|---|---|
| `S608` injection SQL | 3 | **Vérifiés un par un : tous faux.** Les noms de table viennent d'une constante du code, jamais d'une entrée utilisateur ; les valeurs sont toujours liées par paramètre. Réécrire du SQL correct pour faire taire un outil serait une régression de lisibilité. |
| `DTZ001` / `DTZ007` dates sans fuseau | 8 | **Tous appellent `.date()` dans la foulée.** Une date sans heure n'a pas de fuseau. À rouvrir le jour où une HEURE sera manipulée — le code de l'échéance est le premier endroit à surveiller. |
| `S110` / `S112` `except: pass` | 51 | Presque tous délibérés : une source qui tombe ne doit pas casser la recherche pour les autres. **Le vrai défaut n'est pas le `pass`, c'est l'absence de journal.** Chantier de fond, à reprendre bloc par bloc — le faire mécaniquement rendrait le code plus bavard sans le rendre plus sûr. |
| `E501` lignes trop longues | 4 121 | Le code porte des commentaires explicatifs assumés. Les reformater noierait tout le reste. |

## Ce qui reste ouvert pour l'étape suivante

Les **31** signalements du palier 1 encore présents, à traiter avant d'allumer la CI complète :

- `RUF013` Optional implicite (9) — une annotation qui ment sur sa valeur par défaut
- `F811` redéfinitions (6) — toutes des variables d'environnement ré-importées depuis `llm`
- `B905` `zip()` sans `strict=` (4) — masque silencieusement des listes de longueurs différentes
- `B008` appel de fonction en valeur par défaut (3)
- `F401` (4), `B904` (2), `F841` (2), `RUF100` (1)

## La réponse à la question posée

**Un développeur externe n'est pas le bon investissement aujourd'hui.** Il passerait une semaine à
comprendre le domaine et trouverait surtout ce qu'un outil trouve en trente secondes.

Ce qui a réellement trouvé des défauts, par ordre d'efficacité mesurée :

1. **Les matrices de simulation** — 6 défauts majeurs de routage en une exécution (v4.37)
2. **Les outils automatiques** — un crash de production que 1 320 tests n'ont pas vu
3. **Les captures d'écran du Propriétaire** — l'affaire ICP Connect, les numéros d'affiche

La relecture humaine, la mienne comprise, est la méthode qui en a trouvé le moins.
