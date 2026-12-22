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
# Vœux (brief du Propriétaire, 22/12/2026) : 4:5 pour Facebook et LinkedIn, 9:16 pour les statuts.
mkdir -p out/story
node tools/shot.js "$B/voeux.html?v=noel" out/VOEUX_noel.png 1080 1350
node tools/shot.js "$B/voeux.html?v=noel&f=story" out/story/VOEUX_noel.png 1080 1920
node tools/shot.js "$B/voeux.html?v=an&a=2027" out/VOEUX_2027.png 1080 1350
node tools/shot.js "$B/voeux.html?v=an&a=2027&f=story" out/story/VOEUX_2027.png 1080 1920
DSF=1 node tools/shot.js "$B/og.html" out/og.png 1200 630
# Set de campagne de décembre 2026 — 6 posts. Textes vérifiés le 27/11/2026, revus le 01/12/2026 :
# - POST_02 remplacé : l'ancien disait « places limitées » (faux, le programme est ouvert à tous
#   jusqu'au 1er mars 2027) et promettait « un code Premium offert » (périmé : /testeur ouvre tout).
# - Trois fonds en alternance (nuit, crème, ambre) et une capture réelle dans un téléphone : un fil
#   où tout est nuit se confond. L'ambre est réservé à la prévention (POST_05).
# - POST_06 : mode d'emploi du test. /testeur, /mission et les retours dits avec ses mots
#   (« ça marche pas ») existent dans le bot ; ne pas promettre une commande qui n'existe pas.
# - Aucun chiffre, aucun témoignage, aucune rareté inventés (règle de brand/README.md).
# Trois affiches ajoutées le 08/12/2026 (passe senior) : elles comblent trois trous du mois.
# - 07 : les outils de dossier existent (/outils) et n'étaient cités nulle part.
# - 08 : dire ce qu'on NE fait PAS construit la confiance plus vite que dix promesses.
# - 09 : aucun support n'expliquait comment remonter un retour depuis le bot.
# Commandes vérifiées dans api/main.py le 08/12/2026 : /enpdf, /compresser, /traduire,
# /decouper, /outils, /bug, /contact, /avis, /testeur, /mission, /supprimer.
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

# ── UNE SEULE SOURCE DE TEXTE : tools/textes.json ─────────────────────────────────────────
# Les textes étaient écrits DEUX FOIS : en dur ici, et dans textes.json que lit verifie.js.
# Deux copies d'une même chose, c'est une chose et un piège : le jour où elles divergent, le
# vérificateur contrôle une affiche que personne ne publie, et il passe au vert sur un défaut
# réel. C'est exactement le défaut qu'on venait de corriger dans la lecture des dates
# (api/main.py, 14/12/2026), trouvé parce qu'une correction n'avait été faite que dans une
# copie. Le rendu lit donc maintenant le MÊME fichier que le vérificateur.
lit(){ python3 -c 'import json,sys; print(json.load(open("tools/textes.json"))[sys.argv[1]][sys.argv[2]])' "$1" "$2"; }
for i in 01 02 03 04 05 06 07 08 09 10 11 12 13; do
  n=$((10#$i))
  eval "K$n=\$(lit $i k)"; eval "T$n=\$(lit $i t)"; eval "B$n=\$(lit $i b)"
done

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
