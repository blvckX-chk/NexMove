// Rend une vidéo de marque à partir d'un gabarit HTML animé, image par image.
//
// Pourquoi image par image plutôt qu'un enregistrement d'écran : un enregistrement dépend de
// la charge de la machine, saute des images et ne redonne jamais deux fois le même fichier.
// Ici, le gabarit expose `poser(t)`, qui calcule l'état exact de l'instant t. On pose, on
// photographie, on avance. Le rendu est reproductible, et une image manquée n'existe pas.
//
// Usage :  node tools/video.js video-visa [fps] [sortie]
// Défaut :  30 images/s, sortie dans out/video/<gabarit>.mp4
// Prérequis : un serveur local sur $PORT (render.sh en lance un), playwright, ffmpeg.

const { chromium } = require('playwright');
const { spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const GABARIT = process.argv[2] || 'video-visa';
const FPS = parseInt(process.argv[3] || '30', 10);
const PORT = process.env.PORT || 8799;
const SORTIE = process.argv[4] || `out/video/${GABARIT}.mp4`;
const TMP = `out/video/.frames-${GABARIT}`;

(async () => {
  fs.mkdirSync(TMP, { recursive: true });
  for (const f of fs.readdirSync(TMP)) fs.unlinkSync(path.join(TMP, f));

  const nav = await chromium.launch();
  const page = await nav.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  await page.goto(`http://localhost:${PORT}/templates/${GABARIT}.html?play=0`, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => typeof window.poser === 'function' && document.title === 'pose', { timeout: 15000 });

  const duree = await page.evaluate(() => window.DUREE);
  const total = Math.round(duree * FPS);
  process.stdout.write(`${GABARIT} · ${duree}s · ${FPS} i/s · ${total} images\n`);

  for (let i = 0; i < total; i++) {
    await page.evaluate(t => window.poser(t), i / FPS);
    await page.screenshot({ path: path.join(TMP, String(i).padStart(5, '0') + '.png') });
    if (i % 60 === 0) process.stdout.write(`   ${i}/${total}\r`);
  }
  await nav.close();

  // yuv420p et une largeur paire : sans ça, le fichier ne se lit pas sur certains téléphones.
  // CRF 20 : la qualité qu'on veut pour du texte plein écran, sans un fichier de 60 Mo.
  const r = spawnSync('ffmpeg', ['-y', '-framerate', String(FPS), '-i', path.join(TMP, '%05d.png'),
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '20', '-pix_fmt', 'yuv420p',
    '-movflags', '+faststart', SORTIE], { stdio: ['ignore', 'ignore', 'pipe'] });
  if (r.status !== 0) { process.stderr.write(r.stderr.toString().split('\n').slice(-12).join('\n')); process.exit(1); }

  for (const f of fs.readdirSync(TMP)) fs.unlinkSync(path.join(TMP, f));
  fs.rmdirSync(TMP);
  const ko = Math.round(fs.statSync(SORTIE).size / 1024);
  process.stdout.write(`saved ${SORTIE} · ${ko} Ko\n`);
})();
