// Les pages d'offres du site : /offres, /offres/benin, /offres/benin/finance, /o/<offre>, et leur plan (v4.99.3).
//
// L'API choisit les offres et connaît les métiers, les pays et les adresses qui existent. Ici, on met en page, côté serveur :
// Google et l'aperçu d'un lien WhatsApp lisent la page sans exécuter de code. Rien de ce qui vient de l'API n'est écrit sans `e()`.
//
// Le site se met en ligne dès la fusion, l'API plus tard : tant qu'elle ne connaît pas ces adresses, ou si elle ne répond pas, la page
// le dit (503, « revenez plus tard » pour les moteurs) et garde ouvert le chemin vers WhatsApp.

import { LONGUEUR_RECHERCHE, barre, entete, pied, tete } from "./cadre.mjs";

const API_BASE = "https://api-nexmove.blvckunlimited.space/api", API = `${API_BASE}/offres`;
const SITE = "https://nexmove.blvckunlimited.space";
const GARDER_S = 900;

// Le navigateur intégré d'une application (Facebook, LinkedIn…) porte un autre nom : une personne n'est jamais prise pour un robot.
const PREPARE_UN_APERCU = /^WhatsApp\/|facebookexternalhit|facebookcatalog|TelegramBot|LinkedInBot|Twitterbot|Slackbot|Discordbot|SkypeUriPreview|Snap URL Preview|Pinterestbot|redditbot|Viber\/.*bot/i;
export const prepareUnApercu = (requete) => PREPARE_UN_APERCU.test(requete.headers.get("User-Agent") ?? "");

/** Le pays du visiteur, tel que Cloudflare le donne à chaque requête. Deux lettres, pour ranger la page : on ne l'écrit nulle part. */
export const chezLui = (requete) => (/^[A-Z]{2}$/.test(requete.cf?.country ?? "") ? requete.cf.country.toLowerCase() : "");

// `_headers` ne s'applique qu'aux fichiers : une page fabriquée ici doit porter les mêmes protections.
const ENTETES = {
  "Content-Type": "text/html; charset=utf-8",
  "Strict-Transport-Security": "max-age=31536000",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
  "Cross-Origin-Opener-Policy": "same-origin",
  "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'; upgrade-insecure-requests",
};

const e = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const adresse = (chemin, page = 1) => `/offres${chemin ? "/" + chemin : ""}${page > 1 ? "?page=" + page : ""}`;
/** L'image que WhatsApp ou Facebook montre sous le lien. L'API la dessine, `servirOffres` la relaie. */
export const imageDe = (chemin) => `/apercu${chemin}.jpg`;
const nombre = (n) => Number(n).toLocaleString("fr-FR");

/** Ce que la personne a tapé, sur une ligne. */
const tape = (t) => String(t ?? "").replace(/[\p{C}\s]+/gu, " ").trim().slice(0, LONGUEUR_RECHERCHE);

/** Les résultats, ou null si l'API ne peut pas répondre. En POST : ce qu'une personne tape n'entre ni dans une adresse de l'API, ni dans ses journaux. */
async function chercher(q, page, chez, appeler) {
  try {
    const r = await appeler(`${API}/chercher`, { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ q, page, chez }), signal: AbortSignal.timeout(8000) });
    return r.status === 200 ? await r.json() : null;
  } catch {
    return null;
  }
}

/** Le JSON de l'API, ou null si elle ne peut pas répondre maintenant. */
export async function demander(suite, appeler) {
  try {
    const r = await appeler(API + suite, {
      headers: { Accept: "application/json" }, signal: AbortSignal.timeout(8000),
      cf: { cacheEverything: true, cacheTtlByStatus: { "200-299": GARDER_S, "300-599": 0 } },
    });
    return r.status === 200 ? await r.json() : null;
  } catch {
    return null;
  }
}

export function habiller({ titre, description, canonique, indexer, corps, image = "/og.png" }) {
  return `<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${e(titre)} · NexMove</title>
<meta name="description" content="${e(description)}">
<meta name="robots" content="${indexer ? "index,follow,max-image-preview:large" : "noindex,follow"}">
<meta name="theme-color" content="#f7f9fc" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0f1629" media="(prefers-color-scheme: dark)">
<link rel="canonical" href="${SITE}${e(canonique)}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/favicon.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:title" content="${e(titre)}">
<meta property="og:description" content="${e(description)}">
<meta property="og:url" content="${SITE}${e(canonique)}">
<meta property="og:site_name" content="NexMove">
<meta property="og:locale" content="fr_FR">
<meta property="og:image" content="${SITE}${e(image)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="${e(titre)}">
<meta name="twitter:card" content="summary_large_image">
${tete}
<link rel="stylesheet" href="/blog.css">
<link rel="stylesheet" href="/offres.css">
</head>
<body>
${entete("offres")}
<main id="contenu"><div class="wrap">
${corps}
</div></main>
${pied}
</body>
</html>`;
}

/** L'employeur tel que l'API le donne : d'une annonce qu'on ne reprend pas, elle ne dit que ce que son titre disait. Sans `chez`, l'API est d'avant la v5.16. */
const chez = (o) => o.chez ?? (o.direct ? "" : o.organisme);

/** Chez qui, où et jusqu'à quand. Une annonce qu'on ne reprend pas dit où la lire. */
export const enBref = (o) => [chez(o), o.direct && `À lire sur ${o.source}`, o.lieu, o.fin_dite && `Jusqu'au ${o.fin_dite}`].filter(Boolean).join(" · ") || "Offre ouverte sur NexMove";

export const rendre = (html, statut = 200, entetes = {}) =>
  new Response(html, { status: statut, headers: { ...ENTETES, "Cache-Control": `public, max-age=${GARDER_S}`, ...entetes } });

/** `suite` : la demande et le pays, pour que la conversation reprenne où la recherche s'arrête. Un lien Telegram ne porte que 64 lettres, chiffres et tirets. */
function appel(ref, titre, texte, suite = {}) {
  const mots = tape(suite.demande), tete64 = `${ref}-${suite.ici || "xx"}-`;
  const court = mots.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  const tient = court.length <= 64 - tete64.length ? court : court.slice(0, 64 - tete64.length + 1).replace(/_[^_]*$/, "").slice(0, 64 - tete64.length);
  return `<div class="cta">
  <h2>${titre}</h2>
  <p>${texte}</p>
  <p class="boutons"><a class="btn wa" href="/wa/${ref}${mots ? `?d=${e(encodeURIComponent(mots))}` : ""}">Ouvrir WhatsApp</a><a class="btn bord" href="/tg/${tient.length > 1 ? tete64 + tient : ref}">Telegram</a></p>
</div>
<p class="aussi">Vous recrutez&nbsp;? <a href="/recruteurs">Envoyez votre affiche</a>, la première annonce est gratuite.</p>`;
}

/** Une ligne : quoi, où, jusqu'à quand, et chez qui lire. La même sur les cartes de l'accueil (web/index.html). */
const faits = (o, entiere) => [
  o.genre && `<b>${e(o.genre)}</b>`, o.lieu && `<span>${e(o.lieu)}</span>`,
  o.fin_dite ? `<span${o.bientot ? ' class="bientot"' : ""}>Jusqu'au ${e(o.fin_dite)}</span>` : entiere && `<span>Date limite à vérifier sur l'annonce</span>`,
  o.direct && !entiere && `<span><span class="cache">Lire sur </span>${e(o.source)} ↗</span>`,
  o.reserve && `<span class="reserve">${e(o.reserve)}</span>`, o.guichet && `<span class="reserve">${e(o.guichet)}</span>`,
].filter(Boolean).join("");

const web = (u) => (/^https?:\/\//.test(u ?? "") ? u : "");

/** `direct` : la source ne permet pas la reprise, ou personne n'a lu ses conditions. Un titre, et le lien va chez elle. */
const carte = (o) => `<li><a class="offre" href="${o.direct && web(o.url) ? `${e(o.url)}" rel="noopener` : `/o/${e(o.id)}`}">
  <strong>${e(o.titre)}</strong>
  ${chez(o) ? `<span class="chez">${e(chez(o))}</span>` : ""}
  <span class="faits">${faits(o)}</span>
</a></li>`;

const lien = (c) => `<a href="${e(adresse(c.chemin))}"${c.ici ? ' class="ici" aria-current="page"' : ""}>${e(c.nom)} <small>${nombre(c.n)}</small></a>`;

/** Un choix qui se déplie, sans script : ouvert, il tient sur la liste au lieu de la pousser plus bas. Tous les liens sont dans la page, Google les suit. */
function menu(nom, choix) {
  if (!choix?.length) return "";
  return `<details class="menu-choix" name="filtre"><summary>${nom}</summary><div class="choix">${choix.map(lien).join("")}</div></details>`;
}

/** Les filtres sur deux lignes : empilés, ils cachaient les offres sous un écran entier. `retirer` : chaque filtre posé, et la page sans lui. */
function filtres(d) {
  const f = d.filtres ?? {};
  // La rubrique choisie se retire là où on l'a choisie : la pastille pleine porte la croix, et n'est pas redite à côté des menus.
  const choisie = f.rubriques?.find((c) => c.ici), posee = choisie && d.retirer?.find((r) => r.nom === choisie.nom);
  const pastille = (c) => (c === choisie && posee
    ? `<a class="ici" href="${e(adresse(posee.chemin))}" aria-label="${e(c.nom)}, retirer ce filtre">${e(c.nom)} <small>${nombre(c.n)}</small> <span aria-hidden="true">×</span></a>` : lien(c));
  return `<nav class="filtres" aria-label="Trier les offres">
${f.rubriques?.length ? `<div class="choix rang">${f.rubriques.map(pastille).join("")}</div>` : ""}
<div class="menus">${menu("Pays", f.pays)}${menu("Ville", f.villes)}${menu("Métier", f.metiers)}${
    (d.retirer ?? []).filter((r) => r !== posee).map((r) => `<a class="retirer" href="${e(adresse(r.chemin))}" aria-label="Retirer le filtre ${e(r.nom)}">${e(r.nom)} <span aria-hidden="true">×</span></a>`).join("")}</div>
</nav>`;
}

const pages = (d, ou) => (d.pages > 1 ? `<nav class="pages" aria-label="Pages">
  ${d.page > 1 ? `<a rel="prev" href="${e(ou(d.page - 1))}">← Précédentes</a>` : "<span></span>"}
  <span>Page ${d.page} sur ${d.pages}</span>
  ${d.page < d.pages ? `<a rel="next" href="${e(ou(d.page + 1))}">Suivantes →</a>` : "<span></span>"}
</nav>` : "");
const ouvertes = (n) => `${nombre(n)} annonce${n > 1 ? "s" : ""} encore ouverte${n > 1 ? "s" : ""}`;
const dabord = (d) => (d.dabord ? `, en commençant par celles qui sont <strong>${e(d.dabord)}</strong>` : "");
const PRUDENCE = `<p class="note">NexMove ne reçoit pas les candidatures de ces annonces : tu postules auprès de l'organisme. Aucun employeur sérieux ne demande d'argent pour un recrutement.</p>`;

/** « comptable parakou » : ce qui répond, puis ce qui s'en approche, sous un titre qui dit en quoi c'est différent.
    Le titre et l'aperçu de la page ne reprennent pas ce qui est tapé : un lien piégé ne fait pas dire n'importe quoi à NexMove. */
function pageRecherche(d, q, ici) {
  const rien = !d.total && !d.groupes.length;
  const dit = d.vide ? "Écris un métier, un diplôme, une ville ou un pays."
    : d.total ? `${ouvertes(d.total)}${dabord(d)}.${d.dabord ? " Ajoute un pays ou une ville pour chercher ailleurs." : ""}`
    : rien ? "Aucune annonce ouverte ne correspond aujourd'hui. Essaie avec le métier seul, ou sans la ville."
    : "Aucune annonce ouverte aujourd'hui ne réunit tout ce que tu demandes. Voici ce qui s'en approche le plus.";
  const notes = [d.note && e(d.note), d.corrige && `J'ai lu «\u00a0${e(d.corrige)}\u00a0».`, d.sans_tri.length && `Les annonces précisent rarement «\u00a0${d.sans_tri.map(e).join("\u00a0», «\u00a0")}\u00a0»\u00a0: vérifie ce point en les ouvrant.`].filter(Boolean);
  const bloc = (offres) => `<ul class="offres">${offres.map(carte).join("\n")}</ul>`;
  return habiller({
    titre: "Chercher une offre", description: "Emplois, stages, bourses et formations encore ouverts : dis ce que tu cherches avec tes mots.",
    canonique: "/offres", indexer: false, image: imageDe("/offres"),
    corps: `<nav class="crumb"><a href="/">Accueil</a> › <a href="/offres">Offres</a> › Recherche</nav>
<h1>${d.vide || rien ? "Ta recherche" : e(d.titre + (d.sujet ? `\u00a0: ${d.sujet}` : ""))}</h1>
${barre(e(q))}
<p class="lead">${dit}</p>
${notes.length ? `<p class="note">${notes.join(" ")}</p>` : ""}
${d.offres.length ? bloc(d.offres) : ""}
${pages(d, (n) => `/offres?${new URLSearchParams({ q, page: n })}`)}
${d.page === d.pages ? d.groupes.map((g) => `<h2 class="apres">${e(g.nom)}</h2>\n${bloc(g.offres)}`).join("\n") : ""}
${appel("src_offres", rien ? "NexMove peut chercher plus loin" : "Continue dans la conversation",
    "Ta demande part avec toi : NexMove cherche, vérifie les conditions et t'aide à candidater.", { demande: d.demande, ici })}
${PRUDENCE}`,
  });
}

function pageListe(d) {
  return habiller({
    titre: d.titre + (d.page > 1 ? `, page ${d.page}` : ""), description: d.description,
    canonique: adresse(d.chemin, d.page), indexer: !d.maigre, image: imageDe(adresse(d.chemin)),
    corps: `<nav class="crumb"><a href="/">Accueil</a> › ${d.chemin || d.page > 1 ? '<a href="/offres">Offres</a>' : "Offres"}</nav>
<h1>${e(d.titre)}</h1>
${d.recherche ? barre() : ""}
${filtres(d)}
<p class="combien">${ouvertes(d.total)}${dabord(d)}. La flèche ↗ mène au site qui publie l'annonce.</p>
${d.note ? `<p class="note">${e(d.note)}</p>` : ""}
<ul class="offres">${d.offres.map(carte).join("\n")}</ul>
${pages(d, (n) => adresse(d.chemin, n))}
${appel("src_offres", "Celles qui te vont, seulement", "Dis à NexMove ton métier ou ton diplôme, et où tu vis. Il cherche pour toi, vérifie les conditions et t'aide à candidater.")}
<p class="note">Les nouvelles offres passent aussi sur <a href="/chaine">la chaîne WhatsApp de NexMove</a>.</p>
${PRUDENCE}`,
  });
}

function pageOffre(brute) {
  const o = { ...brute, url: web(brute.url) };
  const ref = `src_offre_${o.id}`;
  return habiller({
    titre: o.titre, canonique: `/o/${o.id}`, indexer: false, image: imageDe(`/o/${o.id}`),
    description: enBref(o),
    corps: `<nav class="crumb"><a href="/">Accueil</a> › <a href="/offres">Offres</a></nav>
<h1 class="titre-offre">${e(o.titre)}</h1>
${chez(o) ? `<p class="lead">${e(chez(o))}</p>` : ""}
<p class="faits grands">${faits(o, true)}</p>
<p class="boutons">
  <a class="btn wa" href="/wa/${e(ref)}">${o.url ? "Préparer mon dossier sur WhatsApp" : "Répondre sur WhatsApp"}</a>
  ${o.url ? `<a class="btn bord" href="${e(o.url)}" rel="noopener">Lire l'annonce d'origine ↗</a>` : ""}
</p>
<p class="aussi"><a href="/tg/${e(ref)}">${o.url ? "Préparer" : "Répondre"} sur Telegram</a>${web(o.agenda) ? `<a href="${e(web(o.agenda))}" rel="noopener">Noter la date limite dans Google Agenda</a>` : ""}</p>
${o.details?.length ? `<dl class="details">${o.details.map((d) => `<dt>${e(d.nom)}</dt><dd>${d.lignes?.length ? `<ul>${d.lignes.map((l) => `<li>${e(l)}</li>`).join("")}</ul>` : e(d.texte)}</dd>`).join("")}</dl>` : ""}
<p class="note">${o.url ? `NexMove vérifie avec toi que tu remplis les conditions, puis prépare ton CV et ta lettre pour cette annonce. Tu envoies ta candidature à l'organisme. Annonce relevée automatiquement sur ${e(o.source)}\u00a0: c'est l'originale qui fait foi.`
    : `Annonce ${o.affiche ? "relevée sur l'affiche du recruteur" : "déposée par un recruteur"} et relue par NexMove. Son contact t'est donné par le bot.`} Aucun employeur sérieux ne demande d'argent pour un recrutement.</p>
${o.ailleurs?.length ? `<div class="related"><h2>Le même poste dans d'autres villes</h2>${o.ailleurs.map((v) => `<a href="/o/${e(v.id)}"><span>◆</span>${e(v.nom)}</a>`).join("")}</div>` : ""}
${o.voisins?.length ? `<div class="related"><h2>D'autres offres ouvertes</h2>${o.voisins.map((v) => `<a href="${e(adresse(v.chemin))}"><span>◆</span>${e(v.nom)}</a>`).join("")}</div>` : ""}`,
  });
}

/** Une annonce qu'on n'a pas le droit de reprendre : son titre, et d'où elle vient. Vue seulement par le programme qui prépare l'aperçu du lien. */
const pageDehors = (o) => habiller({
  titre: o.titre, canonique: `/o/${o.id}`, indexer: false, image: imageDe(`/o/${o.id}`),
  description: enBref(o),
  corps: `<h1>${e(o.titre)}</h1><p class="lead"><a href="${e(o.url)}" rel="noopener">Lire sur ${e(o.source)} ↗</a></p>`,
});

const message = (titre, texte, ref) => habiller({
  titre, description: texte, canonique: "/offres", indexer: false,
  corps: `<nav class="crumb"><a href="/">Accueil</a> › <a href="/offres">Offres</a></nav><h1>${e(titre)}</h1><p class="lead">${e(texte)}</p>
${appel(ref, "NexMove peut chercher pour toi", "Dis-lui ton métier ou ton diplôme, et où tu vis. Il te répond avec les offres ouvertes.")}`,
});

const indisponible = () => rendre(message("Les offres reviennent bientôt", "La liste ne s'affiche pas pour l'instant. Réessaie dans quelques minutes, ou demande directement au bot.", "src_offres"),
  503, { "Cache-Control": "no-store", "Retry-After": "600" });

/** L'image d'aperçu d'une offre ou d'une liste. Sans réponse de l'API, celle du site : un lien partagé n'est jamais nu. */
async function relayerLApercu(quoi, appeler) {
  try {
    const r = await appeler(`${API_BASE}/apercu/${quoi}.jpg`, { signal: AbortSignal.timeout(8000), cf: { cacheEverything: true, cacheTtlByStatus: { "200-299": 86400, "300-599": 0 } } });
    if (r.status === 200 && r.headers.get("Content-Type") === "image/jpeg")
      return new Response(r.body, { headers: { "Content-Type": "image/jpeg", "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=86400" } });
  } catch { /* l'image du site prend le relais */ }
  return new Response(null, { status: 302, headers: { Location: "/og.png", "Cache-Control": "no-store" } });
}

/** La réponse pour une adresse d'offres, ou null si ce n'en est pas une. */
export async function servirOffres(requete, appeler = fetch) {
  const url = new URL(requete.url);
  const chemin = url.pathname.replace(/\/+$/, "");
  const liste = /^\/offres(?:\/(.+))?$/.exec(chemin), une = /^\/o\/([a-z0-9]{2,20})$/i.exec(chemin);
  const apercu = /^\/apercu\/((?:o\/[a-z0-9]{2,20})|(?:offres(?:\/[a-z0-9-]{1,60}){0,3}))\.jpg$/.exec(chemin);
  if (!liste && !une && !apercu) return null;
  if (requete.method !== "GET" && requete.method !== "HEAD") return new Response("Méthode refusée", { status: 405, headers: { Allow: "GET, HEAD" } });
  if (apercu) return relayerLApercu(apercu[1], appeler);

  if (une) {
    const o = await demander(`/${une[1].toLowerCase()}`, appeler);
    if (!o) return indisponible();
    if (o.inconnu) return rendre(message("Cette offre n'est plus en ligne", "Elle est close, ou sa source l'a retirée. D'autres sont ouvertes.", "src_offres"), 410);
    // Nos messages donnent toujours la même adresse courte ; ici, elle mène au site qui publie. L'adresse vient de notre base, jamais du visiteur.
    if (o.direct && web(o.url) && prepareUnApercu(requete)) return rendre(pageDehors(o), 200, { "Cache-Control": "no-store" });
    if (o.direct && web(o.url)) return new Response(null, { status: 302, headers: { Location: o.url, "Cache-Control": "no-store", "Referrer-Policy": "strict-origin-when-cross-origin" } });
    return rendre(pageOffre(o));
  }
  const ici = chezLui(requete);
  // La page d'accueil lit ses offres ici, et non chez l'API : elle seule ne saurait pas d'où vient le visiteur.
  if (liste[1] === "liste.json") {
    const d = await demander(`?${new URLSearchParams({ chemin: (url.searchParams.get("chemin") ?? "").slice(0, 120), page: 1, chez: ici })}`, appeler);
    return new Response(JSON.stringify(d ?? { inconnu: true }), { status: d ? 200 : 503,
      headers: { "Content-Type": "application/json; charset=utf-8", "X-Content-Type-Options": "nosniff", "Cache-Control": d ? `private, max-age=${GARDER_S}` : "no-store" } });
  }
  if (liste[1] === "sitemap.xml") {
    const p = await demander("/plan", appeler);
    if (!p?.chemins) return new Response("", { status: 503, headers: { "Retry-After": "600" } });
    const lignes = p.chemins.map((c) => `<url><loc>${SITE}${e(adresse(c))}</loc><changefreq>daily</changefreq></url>`).join("\n");
    return new Response(`<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${lignes}\n</urlset>\n`,
      { headers: { "Content-Type": "application/xml; charset=utf-8", "Cache-Control": `public, max-age=${GARDER_S}` } });
  }
  const page = Math.max(1, Math.min(999, parseInt(url.searchParams.get("page") ?? "1", 10) || 1));
  if (!liste[1] && url.searchParams.has("q")) {
    const q = tape(url.searchParams.get("q"));
    if (!q) return new Response(null, { status: 302, headers: { Location: "/offres", "Cache-Control": "no-store" } });
    const d = await chercher(q, page, ici, appeler);
    return d?.recherche ? rendre(pageRecherche(d, q, ici), 200, { "Cache-Control": "private, max-age=300" }) : indisponible();
  }
  let demande;
  try { demande = decodeURIComponent(liste[1] ?? "").toLowerCase(); } catch { return "introuvable"; }
  const d = await demander(`?${new URLSearchParams({ chemin: demande, page, chez: ici })}`, appeler);
  if (!d) return indisponible();
  if (d.inconnu) return "introuvable";
  // Une seule adresse par page : « /offres/finance/benin » et « /offres/BENIN/ » mènent à « /offres/benin/finance ».
  const juste = adresse(d.chemin, d.page);
  if (url.pathname + (url.searchParams.has("page") ? `?page=${url.searchParams.get("page")}` : "") !== juste)
    return new Response(null, { status: 301, headers: { Location: juste } });
  // La même adresse ne montre pas la même page à Lomé et à Cotonou : le navigateur du visiteur la garde, aucun relais ne la partage.
  return rendre(pageListe(d), 200, { "Cache-Control": `private, max-age=${GARDER_S}` });
}
