// Vérification des affiches : chevauchements, débordements, bandes vides.
//
// Pourquoi un script et pas un coup d'œil : les défauts signalés depuis le 1er décembre
// (« des écrits se chevauchent », « il y a de l'espace entre le paragraphe et le pied »,
// « le titre passe par-dessus le téléphone ») sont tous mesurables. Les mesurer, c'est ne
// plus les redécouvrir après publication.
//
// Usage : node tools/verifie.js        (depuis brand/, un serveur local est lancé par render.sh
//         ou par PORT=… node tools/verifie.js si le serveur tourne déjà)
// Sortie : une ligne par affiche, puis le bilan. Code de sortie 1 si un défaut est trouvé.

const { chromium } = require('playwright');

const PORT = process.env.PORT || 8799;
const B = `http://localhost:${PORT}/templates`;

// Mêmes définitions que tools/render.sh. Si l'une des deux change, l'autre doit suivre.
const enc = encodeURIComponent;
const AFFICHES = [
  ['01 constat', 'th=creme'],
  ['02 testeurs', ''],
  ['03 score', 'th=creme'],
  ['04 regarde', 'img=../assets/scenes/scene-3.png&iy=125'],
  ['05 visa', 'th=ambre&l=geant'],
  ['06 tester', 'th=creme'],
  ['07 dossier', ''],
  ['08 limites', ''],
  ['09 retours', 'th=creme'],
  ['10 cv', ''],
  // Ajoutées le 13/12/2026, validées par le Propriétaire. Déclarées ici ET dans
  // textes.json : sans ça, le vérificateur contrôlerait moins que ce qu'on publie.
  ['11 metiers', 'th=creme'],
  ['12 etat', ''],
  ['13 formations', 'th=creme'],
];

// Les textes réels, repris de render.sh : vérifier sur du faux texte ne prouverait rien.
const T = require('./textes.json');

// Quand une bande vide est-elle un défaut ? Pas à partir d'un nombre de pixels choisi au
// hasard : à partir du moment où ON AURAIT PU LA REMPLIR. Le texte grandit par paliers, et le
// plus gros palier est une ligne de titre. Tant que la bande restante est plus petite qu'une
// ligne de titre, aucun agrandissement ne l'aurait supprimée : c'est la marge sous le
// paragraphe, pas un trou. Au-delà, c'est que l'agrandissement s'est arrêté trop tôt.
// Le plancher en lignes de texte évite de tout accepter sur une affiche à très gros titre.
const PLANCHER_LIGNES_TEXTE = 1.2;
const PART_LIGNE_TITRE = 0.85;
const TOLERANCE_CHEV = 0;    // aucun chevauchement toléré

function croise(a, b) {
  return a.x < b.x + b.width - TOLERANCE_CHEV && b.x < a.x + a.width - TOLERANCE_CHEV
      && a.y < b.y + b.height - TOLERANCE_CHEV && b.y < a.y + a.height - TOLERANCE_CHEV;
}

(async () => {
  const nav = await chromium.launch();
  const defauts = [];
  for (const format of ['4:5', '9:16']) {
    const [W, H] = format === '4:5' ? [1080, 1350] : [1080, 1920];
    const page = await nav.newPage({ viewport: { width: W, height: H } });
    for (const [nom, opt] of AFFICHES) {
      const n = nom.slice(0, 2);
      const t = T[n];
      const url = `${B}/post.html?${format === '9:16' ? 'f=story&' : ''}`
        + `k=${enc(t.k)}&t=${enc(t.t)}&b=${enc(t.b)}&n=&${opt}`;
      await page.goto(url, { waitUntil: 'networkidle' });
      await page.waitForFunction(() => document.documentElement.dataset.k !== undefined, { timeout: 5000 });
      const r = await page.evaluate(() => {
        const q = s => document.querySelector(s);
        const bb = el => el ? el.getBoundingClientRect().toJSON() : null;
        const mid = q('.mid'), body = q('#b'), titre = q('#t'), kick = q('#k');
        return {
          k: +document.documentElement.dataset.k,
          pageDeborde: document.documentElement.scrollHeight > window.innerHeight + 1
                    || document.documentElement.scrollWidth > window.innerWidth + 1,
          midDeborde: mid.scrollHeight > mid.clientHeight + 1,
          debordeLargeur: titre.scrollWidth > titre.clientWidth + 1 || body.scrollWidth > body.clientWidth + 1,
          mid: bb(mid), foot: bb(q('.foot')), phone: bb(q('.phone')),
          titre: bb(titre), body: bb(body), kick: bb(kick),
          marque: bb(q('.foot .mark, .foot .mk, .foot .mark-slot')),
          tailleTitre: parseFloat(getComputedStyle(titre).fontSize),
          tailleTexte: parseFloat(getComputedStyle(body).fontSize),
          basDuTexte: Math.max(bb(body).bottom || 0, bb(titre).bottom || 0),
          hautDuPied: bb(q('.foot')).top,
        };
      });

      const ecarts = [];
      if (r.pageDeborde) ecarts.push('la page déborde du cadre');
      if (r.midDeborde) ecarts.push('le bloc de texte déborde de sa zone');
      if (croise(r.titre, r.body)) ecarts.push('le titre chevauche le texte');
      if (croise(r.kick, r.titre)) ecarts.push('le sur-titre chevauche le titre');
      if (croise(r.mid, r.foot)) ecarts.push('le texte chevauche le pied');
      if (r.phone && croise(r.mid, r.phone)) ecarts.push('le texte chevauche le téléphone');
      if (r.phone && croise(r.foot, r.phone)) ecarts.push('le pied chevauche le téléphone');
      const vide = Math.round(r.hautDuPied - r.basDuTexte);
      // En mise en page « demo », le téléphone occupe toute la hauteur à droite de la colonne :
      // l'espace sous le texte n'est pas une bande vide, c'est l'appareil. On ne le compte pas.
      const seuil = Math.round(Math.max(PLANCHER_LIGNES_TEXTE * r.tailleTexte,
                                        PART_LIGNE_TITRE * r.tailleTitre * 0.94));
      if (!r.phone && vide > seuil) ecarts.push(`bande vide de ${vide} px avant le pied (seuil ${seuil})`);
      if (r.debordeLargeur) ecarts.push('un mot dépasse de sa colonne');
      const rapport = (r.tailleTitre / r.tailleTexte).toFixed(2);

      const etat = ecarts.length ? '✗' : '✓';
      console.log(`${etat} ${format.padEnd(5)} ${nom.padEnd(12)} k=${r.k.toFixed(2)}  `
        + `titre ${Math.round(r.tailleTitre)}px / texte ${Math.round(r.tailleTexte)}px = ${rapport}  `
        + `vide ${vide}px${ecarts.length ? '  → ' + ecarts.join(' · ') : ''}`);
      if (ecarts.length) defauts.push(`${format} ${nom} : ${ecarts.join(', ')}`);
    }
    await page.close();
  }

  // La story à compte à rebours, qui a son propre gabarit.
  const page = await nav.newPage({ viewport: { width: 1080, height: 1920 } });
  for (const th of ['nuit', 'creme']) {
    await page.goto(`${B}/compte.html?d=2026-12-08&th=${th}`, { waitUntil: 'networkidle' });
    const r = await page.evaluate(() => {
      const bb = s => document.querySelector(s).getBoundingClientRect().toJSON();
      return {
        jours: document.getElementById('j').textContent,
        deborde: document.documentElement.scrollHeight > window.innerHeight + 1,
        chev: (() => { const a = bb('.mid'), b = bb('.foot'); return a.bottom > b.top + 1; })(),
      };
    });
    const ecarts = [];
    if (r.deborde) ecarts.push('la page déborde du cadre');
    if (r.chev) ecarts.push('le texte chevauche le pied');
    if (r.jours !== '83') ecarts.push(`compte à rebours faux : ${r.jours} au lieu de 83 le 8 décembre 2026`);
    console.log(`${ecarts.length ? '✗' : '✓'} 9:16  rebours ${th.padEnd(6)} J-${r.jours}`
      + (ecarts.length ? '  → ' + ecarts.join(' · ') : ''));
    if (ecarts.length) defauts.push(`rebours ${th} : ${ecarts.join(', ')}`);
  }
  await nav.close();

  console.log(defauts.length ? `\n${defauts.length} défaut(s) :\n- ` + defauts.join('\n- ')
                             : '\nAucun chevauchement, aucun débordement, aucune bande vide.');
  process.exit(defauts.length ? 1 : 0);
})();
