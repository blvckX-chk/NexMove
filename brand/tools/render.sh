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
post(){ # $1 sortie  $2 kicker  $3 titre  $4 texte  $5 folio  [$6 options : th=creme|ambre, img=…&iy=…]
  node tools/shot.js "$B/post.html?k=$(enc "$2")&t=$(enc "$3")&b=$(enc "$4")&n=$(enc "$5")&${6:-}" "out/$1" 1080 1350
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
K2="Programme testeurs · ouvert à tous"; T2="Tout est ouvert|jusqu'au *1er mars*."
B2="CV, lettres, entretiens, offres et bourses. Sans quota, sans carte bancaire. En échange : dis-nous quand ça ne marche pas. Tape /testeur."
K3="Comment ça marche";      T3="Ton CV, noté|*offre par offre*."
B3="Pour chaque offre, un score expliqué : ce que tu as déjà, ce qui manque, ce que tu peux faire. Puis la lettre et le CV adaptés."
K4="Avant de te lancer";     T4="Regarde-le|*travailler*."
B4="Trois conversations complètes sont sur le site : quand tu ne sais pas par où commencer, quand tu envoies ton CV, quand on te demande de l'argent."
K5="À faire circuler";       T5="Un visa|ne s'achète *pas.*"
B5="Un vrai employeur, une vraie école, une vraie ambassade ne te demandent jamais d'argent. Les seuls frais se paient au guichet officiel, avec un reçu à ton nom."
K6="Programme testeurs · mode d'emploi"; T6="Teste-le|en *3 étapes*."
B6="Ouvre le bot et tape \`/testeur\` : tout est ouvert jusqu'au 1er mars 2027.¶Tape \`/mission\` : il te propose cinq choses à essayer.¶Quand ça coince, dis-le avec tes mots : « ça marche pas », « j'ai pas compris ». Le bot le note, on lit tout chaque semaine."
# Alternance voulue : le fond ET la mise en page changent d'une affiche à l'autre.
#   01 crème · édito   02 nuit · géant   03 crème · édito
#   04 nuit · démo     05 ambre · géant  06 crème · étapes
O1="th=creme"; O2="l=geant"; O3="th=creme"; O4="img=../assets/scenes/scene-3.png&iy=125"
O5="th=ambre&l=geant"; O6="th=creme"
post POST_01_constat.png  "$K1" "$T1" "$B1" "01 / 06" "$O1"
post POST_02_testeurs.png "$K2" "$T2" "$B2" "02 / 06" "$O2"
post POST_03_score.png    "$K3" "$T3" "$B3" "03 / 06" "$O3"
post POST_04_regarde.png  "$K4" "$T4" "$B4" "04 / 06" "$O4"
post POST_05_visa.png     "$K5" "$T5" "$B5" "05 / 06" "$O5"
post POST_06_tester.png   "$K6" "$T6" "$B6" "06 / 06" "$O6"
# Versions PDF à texte vectoriel des visuels réseaux (importables et MODIFIABLES dans Canva)
mkdir -p out/pdf
mm(){ python3 -c "print(round($1*25.4/96,2))"; }
node tools/print.js "$B/hero.html" out/pdf/HERO_v2 $(mm 1080) $(mm 1080) >/dev/null
node tools/print.js "$B/og.html" out/pdf/og $(mm 1200) $(mm 630) >/dev/null
postpdf(){ node tools/print.js "$B/post.html?k=$(enc "$2")&t=$(enc "$3")&b=$(enc "$4")&n=$(enc "$5")&${6:-}" "out/pdf/$1" $(mm 1080) $(mm 1350) >/dev/null; }
postpdf POST_01_constat  "$K1" "$T1" "$B1" "01 / 06" "$O1"
postpdf POST_02_testeurs "$K2" "$T2" "$B2" "02 / 06" "$O2"
postpdf POST_03_score    "$K3" "$T3" "$B3" "03 / 06" "$O3"
postpdf POST_04_regarde  "$K4" "$T4" "$B4" "04 / 06" "$O4"
postpdf POST_05_visa     "$K5" "$T5" "$B5" "05 / 06" "$O5"
postpdf POST_06_tester   "$K6" "$T6" "$B6" "06 / 06" "$O6"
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
