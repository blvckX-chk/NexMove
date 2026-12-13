#!/usr/bin/env bash
# Génère tout le set visuel NexMove dans brand/out/ (et l'og.png de la vitrine).
# Prérequis : node + playwright. Le vrai logo doit être dans brand/assets/mark.png
# (sinon un emplacement « MARQUE N » est rendu à la place — jamais de faux logo).
set -euo pipefail
cd "$(dirname "$0")/.."            # -> brand/
PORT=${PORT:-8799}
python3 -m http.server "$PORT" >/dev/null 2>&1 &
SRV=$!; trap 'kill $SRV 2>/dev/null' EXIT; sleep 1
B="http://localhost:$PORT/templates"
enc(){ python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$1"; }
# ── Le folio (« 07 / 10 ») est RETIRÉ depuis le 12/12/2026 ────────────────────────────────
# Il était posé en haut à droite de chaque affiche. Raison d'origine, écrite dans post.html :
# « ce qui relie les affiches entre elles […] folio en haut à droite ». C'est un réflexe de
# mise en page IMPRIMÉE — dans un magazine, les pages se suivent, donc numéroter aide.
#
# Sur un réseau social, les publications ne se suivent pas. Le Propriétaire l'a relevé le
# 12/12 en partageant une affiche sur WhatsApp et Facebook : pour quelqu'un qui tombe dessus
# seul, « 07 / 10 » dit trois choses, toutes mauvaises —
#   · « tu as raté les six premières » : un retardataire se sent en retard, donc il passe ;
#   · « il n'y en aura que dix » : ça plafonne la campagne, et rend la onzième illisible ;
#   · ça expose un plan de production interne à des gens à qui il n'apporte rien.
# Les trois séries sont concernées : affiches 4:5, stories 9:16 et PDF d'impression. Le 5e
# paramètre reste accepté : on passe "" partout. Si une planche de contrôle INTERNE a besoin
# un jour d'une numérotation, le gabarit sait toujours la poser.
post(){ # $1 sortie  $2 kicker  $3 titre  $4 texte  $5 folio (vide : voir ci-dessus)  [$6 options]
  node tools/shot.js "$B/post.html?k=$(enc "$2")&t=$(enc "$3")&b=$(enc "$4")&n=$(enc "$5")&${6:-}" "out/$1" 1080 1350
}
# Même affiche en 9:16 (1080×1920) : statuts WhatsApp, Telegram, TikTok, Instagram. Le 4:5 y est
# rogné en haut et en bas et le titre saute ; ce format-là est cadré pour l'interface du réseau.
story(){
  node tools/shot.js "$B/post.html?f=story&k=$(enc "$2")&t=$(enc "$3")&b=$(enc "$4")&n=$(enc "$5")&${6:-}" "out/story/$1" 1080 1920
}
mkdir -p out
python3 tools/build_print.py                        # QR + coordonnées (contact.json) -> gabarits imprimés
node tools/shot.js "$B/hero.html" out/HERO_v2.png 1080 1080
DSF=1 node tools/shot.js "$B/og.html" out/og.png 1200 630
# Set de campagne de décembre 2026 — 6 posts. Textes vérifiés le 27/11/2026, revus le 01/12/2026 :
# - POST_02 remplacé : l'ancien disait « places limitées » (faux, le programme est ouvert à tous
#   jusqu'au 1er mars 2027) et promettait « un code Premium offert » (périmé : /testeur ouvre tout).
# - Trois fonds en alternance (nuit, crème, ambre) et une capture réelle dans un téléphone : un fil
#   où tout est nuit se confond. L'ambre est réservé à la prévention (POST_05).
# - POST_06 : mode d'emploi du test. /testeur, /mission et les retours dits avec ses mots
#   (« ça marche pas ») existent dans le bot ; ne pas promettre une commande qui n'existe pas.
# - Aucun chiffre, aucun témoignage, aucune rareté inventés (règle de brand/README.md).
K1="Le constat";             T1="Tu postules partout.|*Personne* ne répond."
B1="NexMove lit ton CV, trouve de vraies opportunités et note chacune selon ton profil. Tu sais où postuler, et pourquoi."
K2="Programme testeurs · ouvert à tous"; T2="Tout est|ouvert|jusqu'au|*1er mars*."
B2="CV, lettres, entretiens, offres et bourses. Sans quota, sans carte bancaire. En échange, tu nous dis quand ça ne marche pas. Tape /testeur."
K3="Comment ça marche";      T3="Ton CV, noté|*offre par offre*."
B3="Pour chaque offre, un score expliqué : ce que tu as déjà, ce qui manque, ce que tu peux faire. Puis la lettre et le CV adaptés."
K4="Avant de te lancer";     T4="Regarde-le|*travailler*."
B4="Trois conversations complètes sont sur le site : quand tu ne sais pas par où commencer, quand tu envoies ton CV, quand on te demande de l'argent."
K5="À faire circuler";       T5="Un visa|ne s'achète *pas.*"
B5="Un vrai employeur, une vraie école, une vraie ambassade ne te demandent jamais d'argent. Les seuls frais se paient au guichet officiel, avec un reçu à ton nom."
K6="Programme testeurs · mode d'emploi"; T6="Teste-le|en *3 étapes*."
B6="Ouvre le bot et tape \`/testeur\` : tout est ouvert jusqu'au 1er mars 2027.¶Tape \`/mission\` : il te propose cinq choses à essayer.¶Quand ça coince, dis-le avec tes mots : « ça marche pas », « j'ai pas compris ». Le bot le note, on lit tout chaque semaine."
# Trois affiches ajoutées le 08/12/2026 (passe senior) : elles comblent trois trous du mois.
# - 07 : les outils de dossier existent (/outils) et n'étaient cités nulle part.
# - 08 : dire ce qu'on NE fait PAS construit la confiance plus vite que dix promesses.
# - 09 : aucun support n'expliquait comment remonter un retour depuis le bot.
# Commandes vérifiées dans api/main.py le 08/12/2026 : /enpdf, /compresser, /traduire,
# /decouper, /outils, /bug, /contact, /avis, /testeur, /mission, /supprimer.
K7="Un dossier, c'est aussi des fichiers"; T7="Ton scan fait 12 Mo.|La limite est à *2*."
B7="Plusieurs photos d'un relevé à réunir en un seul PDF : \`/enpdf\`.¶Un fichier trop lourd à alléger : \`/compresser\`.¶Un document à traduire, un gros PDF à découper : \`/traduire\`, \`/decouper\`.¶Tu ne sais plus lequel : \`/outils\`. Tu envoies le fichier, tu dis ce que tu veux."
K8="Les limites, dites franchement"; T8="Ce qu'il ne|fera *pas*."
B8="Personne ne peut te garantir un visa ou une admission. Qui te le promet te ment.¶Il ne postule pas à ta place : il prépare ton dossier, tu l'envoies.¶Il ne remplace ni Campus France, ni une ambassade, ni une université.¶Tes données restent dans l'Union européenne et \`/supprimer\` efface tout, tout de suite.¶Il se trompe encore. C'est pour ça qu'il est en test, et qu'on te demande de le dire."
K9="Un retour, mode d'emploi"; T9="Dis-le|*dans* le bot."
B9="Quelque chose est cassé ? Tape \`/bug\` et décris en une phrase. Une capture suffit.¶Une idée ou un manque ? Tape \`/contact\`.¶Ça t'a servi ? Tape \`/avis\`, une phrase suffit.¶Et si tu ne sais pas quoi taper, écris-le comme tu le dirais : « ça marche pas ». C'est noté, et c'est lu chaque semaine."
K10="Le CV, de zéro ou déjà écrit"; T10="Pas de CV ?|*Il en fait un.*"
B10="Tape \`/creercv\` : il te pose les questions une par une, et le CV sort à la fin.¶Tu en as déjà un ? Envoie-le : il te dit ce qui le fait écarter avant qu'un humain le lise.¶Deux versions : ATS, sobre, celle que lisent les logiciels de tri des recruteurs. Graphique, dix modèles, pour un envoi direct.¶Un détail à corriger ? Tu le dis, il refait. Et en Word modifiable si tu veux retoucher toi-même."
# Alternance voulue : le fond ET la mise en page changent d'une affiche à l'autre.
#   01 crème · édito   02 nuit · édito   03 crème · édito
#   04 nuit · démo     05 ambre · géant  06 crème · étapes
# ── Trois affiches ajoutées le 13/12/2026, validées par le Propriétaire ──────────────────
# Elles viennent de l'audit, pas d'une idée : chacune dit une capacité RÉELLE que la
# campagne ne mentionnait nulle part.
# - 11 : le bot reconnaît 279 métiers, dont la maçonnerie, la couture, l'élevage et la
#   soudure. Toute la campagne parlait d'études à l'étranger et de CV de bureau. C'est la
#   seule affiche qui élargit le public au lieu d'améliorer la conversion.
# - 12 : les recrutements publiés par l'État béninois arrivent dans le bot (v4.34), avec le
#   tri qui écarte les avis de marché. Local, officiel, vérifiable en trois secondes.
# - 13 : les formations existent enfin (v4.39) — 71 là où il y en avait zéro. Les quatre
#   domaines cités sont des titres RÉELS des sources branchées, rien d'inventé.
#   Elle remplace une proposition écartée par le Propriétaire (« 28 sites testés, 5
#   marchent ») : avouer publiquement 23 échecs nomme les concurrents et se lit comme une
#   faiblesse. On parle de ce que la personne gagne, pas de ce qu'on a traversé.
K11="Pas que pour les bureaux"; T11="Maçon, couturière,|*aide-soignante*."
B11="Dis ce que tu fais, avec tes mots : « je suis maçon, il y a du travail ? », « je veux une formation en couture ». Il cherche sur des sources réelles, au Bénin et ailleurs, et note chaque offre selon ton profil. Pas de CV ? Il t'en fait un. Et tu n'as rien à envoyer pour commencer."
K12="Sources locales";          T12="Les recrutements|de *l'État*."
B12="Les avis de recrutement publiés sur gouv.bj arrivent dans le bot, avec le lien vers la page officielle. Les avis de marché sont écartés : tu cherches un poste, pas un appel d'offres. Quatre autres sources béninoises à côté, et les sites régionaux quand tu vises plus loin."
K13="Se former, pas seulement postuler"; T13="Un métier,|ça *s'apprend*."
B13="Sécurité incendie, comptabilité, logistique, prévention des risques au travail : il cherche des formations réelles, en français, et te dit lesquelles sont gratuites. Tape /formations suivi de ce que tu veux apprendre. Si tu ne sais pas encore, dis-lui où tu en es : il t'aide à choisir avant de chercher."
O1="th=creme"; O2=""; O3="th=creme"; O4="img=../assets/scenes/scene-3.png&iy=125"
O5="th=ambre&l=geant"; O6="th=creme"; O7=""; O8=""; O9="th=creme"; O10=""
# L'alternance continue : 10 nuit, 11 crème, 12 nuit, 13 crème.
O11="th=creme"; O12=""; O13="th=creme"
post POST_01_constat.png  "$K1" "$T1" "$B1" "" "$O1"
post POST_02_testeurs.png "$K2" "$T2" "$B2" "" "$O2"
post POST_03_score.png    "$K3" "$T3" "$B3" "" "$O3"
post POST_04_regarde.png  "$K4" "$T4" "$B4" "" "$O4"
post POST_05_visa.png     "$K5" "$T5" "$B5" "" "$O5"
post POST_06_tester.png   "$K6" "$T6" "$B6" "" "$O6"
post POST_07_dossier.png  "$K7" "$T7" "$B7" "" "$O7"
post POST_08_limites.png  "$K8" "$T8" "$B8" "" "$O8"
post POST_09_retours.png  "$K9" "$T9" "$B9" "" "$O9"
post POST_10_cv.png       "$K10" "$T10" "$B10" "" "$O10"
post POST_11_metiers.png       "$K11" "$T11" "$B11" "" "$O11"
post POST_12_etat.png       "$K12" "$T12" "$B12" "" "$O12"
post POST_13_formations.png       "$K13" "$T13" "$B13" "" "$O13"
# Les mêmes en 9:16, pour les statuts
mkdir -p out/story
story POST_01_constat.png  "$K1" "$T1" "$B1" "" "$O1"
story POST_02_testeurs.png "$K2" "$T2" "$B2" "" "$O2"
story POST_03_score.png    "$K3" "$T3" "$B3" "" "$O3"
story POST_04_regarde.png  "$K4" "$T4" "$B4" "" "$O4"
story POST_05_visa.png     "$K5" "$T5" "$B5" "" "$O5"
story POST_06_tester.png   "$K6" "$T6" "$B6" "" "$O6"
story POST_07_dossier.png  "$K7" "$T7" "$B7" "" "$O7"
story POST_08_limites.png  "$K8" "$T8" "$B8" "" "$O8"
story POST_09_retours.png  "$K9" "$T9" "$B9" "" "$O9"
story POST_10_cv.png       "$K10" "$T10" "$B10" "" "$O10"
story POST_11_metiers.png       "$K11" "$T11" "$B11" "" "$O11"
story POST_12_etat.png       "$K12" "$T12" "$B12" "" "$O12"
story POST_13_formations.png       "$K13" "$T13" "$B13" "" "$O13"
# Story à compte à rebours vers la fin de l'accès libre. Le nombre de jours est calculé pour le
# jour du rendu : régénérer avant chaque publication (DATE=AAAA-MM-JJ ./tools/render.sh).
CJOUR=${DATE:-$(date -u +%F)}
node tools/shot.js "$B/compte.html?d=$CJOUR" out/story/STORY_rebours.png 1080 1920
node tools/shot.js "$B/compte.html?d=$CJOUR&th=creme" out/story/STORY_rebours_creme.png 1080 1920
# Versions PDF à texte vectoriel des visuels réseaux (importables et MODIFIABLES dans Canva)
mkdir -p out/pdf
mm(){ python3 -c "print(round($1*25.4/96,2))"; }
node tools/print.js "$B/hero.html" out/pdf/HERO_v2 $(mm 1080) $(mm 1080) >/dev/null
node tools/print.js "$B/og.html" out/pdf/og $(mm 1200) $(mm 630) >/dev/null
postpdf(){ node tools/print.js "$B/post.html?k=$(enc "$2")&t=$(enc "$3")&b=$(enc "$4")&n=$(enc "$5")&${6:-}" "out/pdf/$1" $(mm 1080) $(mm 1350) >/dev/null; }
postpdf POST_01_constat  "$K1" "$T1" "$B1" "" "$O1"
postpdf POST_02_testeurs "$K2" "$T2" "$B2" "" "$O2"
postpdf POST_03_score    "$K3" "$T3" "$B3" "" "$O3"
postpdf POST_04_regarde  "$K4" "$T4" "$B4" "" "$O4"
postpdf POST_05_visa     "$K5" "$T5" "$B5" "" "$O5"
postpdf POST_06_tester   "$K6" "$T6" "$B6" "" "$O6"
postpdf POST_07_dossier  "$K7" "$T7" "$B7" "" "$O7"
postpdf POST_08_limites  "$K8" "$T8" "$B8" "" "$O8"
postpdf POST_09_retours  "$K9" "$T9" "$B9" "" "$O9"
postpdf POST_10_cv       "$K10" "$T10" "$B10" "" "$O10"
postpdf POST_11_metiers       "$K11" "$T11" "$B11" "" "$O11"
postpdf POST_12_etat       "$K12" "$T12" "$B12" "" "$O12"
postpdf POST_13_formations       "$K13" "$T13" "$B13" "" "$O13"
# Supports imprimés (PDF prêt à imprimer + aperçus 300 DPI)
node tools/print.js "$B/affiche-a4.html" out/affiche-a4 216 303
node tools/print.js "$B/carte-visite.html" out/carte-visite 91 61 .card
if [ -f assets/mark.png ]; then
  cp out/og.png ../web/og.png && echo "web/og.png mis à jour"
  TRANSPARENT=1 DSF=1 node tools/shot.js "$B/icon.html" out/icon-1000.png 1000 1000
  python3 tools/make_icons.py
else
  echo "⚠️  assets/mark.png absent : og.png et icônes de la vitrine NON remplacés"
fi
