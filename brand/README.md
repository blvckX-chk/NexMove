# Identité visuelle NexMove

Source de vérité versionnée de la marque (gabarits + outil de rendu). Les fichiers produits
vont dans `out/` (non versionné) ; l'image de partage de la vitrine est copiée dans `web/og.png`.


## La couleur dans les titres

**La couleur tombe sur ce qui porte le message — le nom dont on parle, et le verbe qui dit ce
qui se passe. Jamais sur un mot-outil** (article, préposition, conjonction, auxiliaire de
négation isolé), **jamais sur un fragment de mot.**

Dans `tools/textes.json`, le champ `t` marque la couleur avec des astérisques et la coupure de
ligne avec `|` : `"*Dis-le*|dans le *bot*."`

Pourquoi la règle existe : l'affiche 09 disait `Dis-le|*dans* le bot.` L'œil va à la couleur ;
il allait donc sur **dans**, le mot le plus vide de la phrase. Relevé par le Propriétaire le
14/12/2026 en regardant les treize affiches côte à côte.

| Affiche | Titre | Ce qui est coloré |
|---|---|---|
| 05 | Un **visa** ne **s'achète pas**. | nom + verbe (« ne » reste noir) |
| 07 | Ton **scan** fait **12 Mo**. La limite est à **2**. | le contraste EST le message |
| 09 | **Dis-le** dans le **bot**. | verbe + nom |
| 12 | Les **recrutements** de **gouv.bj**. | nom + nom (« de » reste noir) |
| 13 | Un **métier**, ça **s'apprend**. | nom + verbe |

`tests/test_affiches_couleur.py` interdit la chose précise qui s'était produite : un groupe
coloré fait uniquement de mots-outils. Il ne juge pas le goût.

**Une seule source de texte.** `render.sh` ET `verifie.js` lisent `tools/textes.json`. Les
textes y étaient écrits deux fois — en dur dans le script de rendu, et dans le JSON du
vérificateur. Deux copies d'une même chose, c'est une chose et un piège : le jour où elles
divergent, le vérificateur passe au vert sur une affiche que personne ne publie.


## Système « Mobilité éditoriale »

| Élément | Règle |
|---|---|
| Titres | **Big Shoulders** 800, condensé, fer à gauche, interlignage serré |
| Texte | **Instrument Sans** 400 / 700 |
| Labels, URL, kickers, folios | **Geist Mono** 700, capitales espacées |
| Fond | un seul : nuit `#0B1326` (+ texture losanges adinkra à 6 %) |
| Encre | crème `#F4F1EA` · secondaire `#9FAAC6` |
| Accent | **un seul accent saturé : ambre `#E0A020`**, avec parcimonie (1 mot, 1 filet, 1 ruban) |
| Bleu | `#1B52B0` / `#2f6ad6` en secondaire (le « Move » du wordmark) |
| Signature | wordmark texte « Nex**Move** » en haut à gauche + filet ambre + folio mono ; marque N en ancrage |

### Ce qu'on s'interdit (réflexes « IA »)
- lueurs, halos, orbes décoratives derrière le logo ;
- dégradés de fond, semis de points décoratifs ;
- logo en double (wordmark texte **ou** lockup image, jamais les deux côte à côte) ;
- chiffres, témoignages ou logos clients inventés ;
- redessiner le logo : on utilise **toujours le fichier officiel**.

## Logo
- `assets/mark.png` : symbole (N maison + flèche ambre) détouré, fond transparent.
- `assets/mark.svg` : le même en **vectoriel**, obtenu par **tracé des contours** de l'affiche (pas un redessin).
- `assets/source/affiche-base.png` : l'affiche d'origine dont il est extrait.

⚠️ **Version provisoire** extraite d'une capture de l'affiche (Canva) : fidèle et nette jusqu'à ~1500 px,
mais deux angles du SVG sont très légèrement biseautés. Dès que le fichier source final existe, le
déposer ici (mêmes noms) puis relancer `brand/tools/render.sh` : tout le set et la vitrine se mettent à jour.
Réextraction depuis une nouvelle affiche : `python3 brand/tools/extract_mark.py <recadrage.png> mark.png mark.svg`.

Sans `mark.png`, les gabarits affichent un emplacement « MARQUE N » au lieu d'un faux logo.
**Règle** : le logo n'est jamais coupé par le bord, jamais redessiné, jamais accompagné d'une lueur.

## Générer le set
```bash
brand/tools/render.sh
```
Produit dans `brand/out/` : `HERO_v2.png` (1080×1080), `og.png` (1200×630) et les posts `POST_0x_*.png`
(1080×1350, format 4:5). Avec le logo présent, met aussi à jour la vitrine : `web/og.png`, `favicon.svg/.png/.ico`,
`apple-touch-icon.png` et `logo-nexmove.png`.

Nouveau post : ajouter une ligne `post …` dans `tools/render.sh`. Trois fonds à alterner (`th=creme`, `th=ambre` réservé à la prévention, nuit par défaut), une capture de conversation dans un téléphone (`img=…&iy=…&iz=…`, captures dans `assets/scenes/`), et des étapes numérotées (lignes séparées par `¶`). Un fil où tout est nuit se confond.

**Composition (02/12/2026).** Le **motif de losanges adinkra de la vitrine couvre toute l'affiche** : il n'y a
plus d'aplat, donc plus de zone vide, seulement des respirations texturées. Le **bandeau kente** (bleu · ambre ·
orange) vient aussi du site.

| | Ce qui relie les affiches | Ce qui les différencie |
|---|---|---|
| | fond à losanges, bandeau kente, marque en haut à gauche, folio en haut à droite, pied en libellés | la mise en page `l=` et le fond `th=`, alternés d'une affiche à l'autre |

Quatre mises en page : `edito` (titre en haut, texte en bas, texture encadrée entre les deux), `geant`
(titre de 148 px qui tient la page), `demo` (téléphone, automatique avec `img=`), `etapes` (liste numérotée,
automatique avec des `¶`). Le téléphone est au format réel 9:19,5 et déborde du bas.
Choisir la capture dont le contenu remplit l'écran (`scene-3` fait la bonne hauteur) : un écran à moitié blanc
se voit tout de suite.

Avant publication, relire chaque texte avec le skill `.claude/skills/humaniser-fr`.

Ancienne consigne :
(`*mot*` = accent ambre, `|` = saut de ligne dans le titre).

## Profil et couvertures (page Facebook, bannière LinkedIn)
`exports/profil/` — trois versions de chaque, à changer au fil de la campagne :

| Fichier | Format | Quand |
|---|---|---|
| `PROFIL_nuit.png` | 1080×1080, tout dans le cercle | référence, toute l'année |
| `PROFIL_creme.png` | 1080×1080 | variante claire (se détache dans un fil sombre) |
| `PROFIL_ouvert.png` | 1080×1080, anneau ambre daté | du 8 décembre 2026 au 28 février 2027 |
| `COUV_FB_avant.png` · `COUV_LI_avant.png` | 1640×624 · 1584×396 | jusqu'au 7 décembre 2026 |
| `COUV_FB_pendant.png` · `COUV_LI_pendant.png` | idem | du 8 décembre 2026 au 28 février 2027 |
| `COUV_FB_durable.png` · `COUV_LI_durable.png` | idem | à partir du 1er mars 2027 |

Facebook : le message tient dans la bande centrale (le mobile recadre les côtés). LinkedIn : la
photo de profil couvre le bas gauche, le message est à droite. **La bannière LinkedIn va sur le
profil personnel du fondateur, dont la photo reste un vrai portrait** — jamais le logo.

## Supports imprimés
| Fichier | Format | Usage |
|---|---|---|
| `exports/print/affiche-a4.pdf` | A4 + 3 mm de fond perdu (216×303 mm) | affiche / flyer de découverte, 2 QR (WhatsApp, Telegram) |
| `exports/print/carte-visite.pdf` | 85×55 mm + 3 mm de fond perdu, recto-verso | carte produit, QR WhatsApp |

PDF vectoriels (texte et QR nets à toute taille), polices incorporées, en RVB : demander à
l'imprimeur s'il accepte le RVB, sinon conversion CMJN avec son profil (vérifier le bleu).
Le trait de coupe est à 3 mm du bord du fichier ; tout le texte est dans la zone de sécurité.
**Coordonnées** (numéro du bot, site) : une seule source, `contact.json`, puis `tools/render.sh`.
Ambre sur fond clair : `#B57A00` (variante foncée de l'ambre, pour rester lisible).

## Canva (modifiable)
`exports/canva/*.pdf` : HERO, posts et og en PDF à texte vectoriel. Dans Canva : *Créer un design
→ Importer un fichier* → choisir le PDF : il devient un design dont les textes sont modifiables.
