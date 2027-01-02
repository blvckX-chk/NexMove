// Les pages d'offres du site, contre une fausse API. Lancé par tests/test_offres_publiques.py ; rien ne sort sur internet.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { servirOffres } from "../vigie/offres.mjs";

const MECHANT = `<script>alert(1)</script>" onload='x'`;
const offre = { id: "a1b2c3d4e5f6", titre: "Comptable", organisme: "Structure Essai", genre: "Emploi", lieu: "Bénin", fin: "2027-01-02", source: "essai.org",
  fin_dite: "2 janvier 2027", bientot: true, reserve: "" };
const liste = (plus = {}) => ({ chemin: "benin", titre: "Offres au Bénin", total: 31, page: 1, pages: 2, maigre: false, description: "d", offres: [offre],
  filtres: { rubriques: [], pays: [{ chemin: "benin", nom: "Bénin", n: 31, ici: true }], metiers: [] }, ...plus });
const api = (corps, statut = 200, vu = {}) => async (url) => { vu.url = url; return new Response(JSON.stringify(corps), { status: statut }); };
const lire = (chemin, appeler, options) => servirOffres(new Request(`https://nexmove.blvckunlimited.space${chemin}`, options), appeler);
const depuis = (pays, chemin, appeler) =>
  servirOffres(Object.assign(new Request(`https://nexmove.blvckunlimited.space${chemin}`), { cf: { country: pays } }), appeler);

test("une adresse qui n'est pas une offre ne regarde pas l'API", async () => {
  for (const c of ["/", "/ailleurs", "/offresx", "/o/", "/o/../admin", "/o/a.b"]) assert.equal(await lire(c, () => assert.fail(c)), null, c);
});

test("une liste s'affiche, se référence et pagine", async () => {
  const vu = {}, r = await lire("/offres/benin", api(liste(), 200, vu)), t = await r.text();
  assert.equal(r.status, 200);
  assert.match(vu.url, /\/api\/offres\?chemin=benin&page=1&chez=$/);
  assert.match(t, /<link rel="canonical" href="https:\/\/nexmove\.blvckunlimited\.space\/offres\/benin">/);
  assert.match(t, /content="index,follow/);
  assert.match(t, /href="\/o\/a1b2c3d4e5f6"/);
  assert.match(t, /href="\/offres\/benin\?page=2"/);
  assert.match(t, /href="\/wa\/src_offres"/);
  assert.match(t, /<a href="\/offres" aria-current="page">Offres<\/a>/);   // le menu du site, onglet courant marqué
  assert.match(t, /href="\/recruteurs"/);
  assert.match(r.headers.get("Content-Security-Policy"), /frame-ancestors 'none'/);
});

test("les filtres se plient, disent ce qui est posé et se retirent ; une API d'avant n'en casse aucun", async () => {
  const filtres = { rubriques: [{ chemin: "benin/emplois", nom: "Emplois", n: 3 }], pays: [{ chemin: "togo/finance", nom: "Togo", n: 2 }], villes: [], metiers: [{ chemin: "benin/commerce", nom: MECHANT, n: 1 }] };
  const t = await (await lire("/offres/benin/finance", api(liste({ chemin: "benin/finance", filtres, retirer: [{ nom: "Bénin", chemin: "finance" }, { nom: MECHANT, chemin: "benin" }] })))).text();
  assert.equal(t.match(/<details class="menu-choix" name="filtre">/g).length, 2);       // une ville à proposer, ou pas de menu « Ville »
  assert.match(t, /<a class="retirer" href="\/offres\/finance" aria-label="Retirer le filtre Bénin">/);
  assert.match(t, /href="\/offres\/togo\/finance">Togo <small>2<\/small>/);               // plié, mais dans la page : Google le suit
  assert.ok(!t.includes("<script>alert(1)"));
  assert.doesNotMatch(await (await lire("/offres/benin", api(liste()))).text(), /class="retirer"/);
});

test("la rubrique choisie se retire sur sa pastille, et n'est pas redite à côté des menus", async () => {
  const filtres = { rubriques: [{ chemin: "benin/bourses", nom: "Bourses", n: 3, ici: true }, { chemin: "benin/concours", nom: "Concours", n: 2 }], pays: [], villes: [], metiers: [] };
  const t = await (await lire("/offres/benin/bourses", api(liste({ chemin: "benin/bourses", filtres, retirer: [{ nom: "Bénin", chemin: "bourses" }, { nom: "Bourses", chemin: "benin" }] })))).text();
  assert.match(t, /<a class="ici" href="\/offres\/benin" aria-label="Bourses, retirer ce filtre">/);
  assert.match(t, /href="\/offres\/benin\/concours">Concours <small>2<\/small>/);
  assert.equal(t.match(/class="retirer"/g).length, 1);                                   // le Bénin seulement
});

test("une ancienne adresse de rubrique mène à la nouvelle", async () => {
  const r = await lire("/offres/financements", api(liste({ chemin: "subventions" })));
  assert.equal(r.status, 301);
  assert.equal(r.headers.get("Location"), "/offres/subventions");
});

test("une page presque vide ne va pas sur Google", async () => {
  assert.match(await (await lire("/offres/benin", api(liste({ maigre: true })))).text(), /noindex/);
});

test("une seule adresse par page", async () => {
  for (const c of ["/offres/BENIN", "/offres/benin/", "/offres/benin?page=1", "/offres/benin?page=abc"]) {
    const r = await lire(c, api(liste()));
    assert.deepEqual([r.status, r.headers.get("Location")], [301, "/offres/benin"], c);
  }
  assert.equal((await lire("/offres/benin?fbclid=x", api(liste()))).status, 200);
});

test("inconnue : la page 404 du site ; API muette ou pas encore à jour : 503, et WhatsApp reste ouvert", async () => {
  assert.equal(await lire("/offres/zzz", api({ inconnu: true })), "introuvable");
  assert.equal(await lire("/offres/%E0%A4%A", api(liste())), "introuvable");
  for (const a of [api({}, 404), api({}, 500), async () => { throw new TypeError("coupé"); }]) {
    for (const c of ["/offres", "/o/a1b2c3d4e5f6"]) {
      const r = await lire(c, a);
      assert.deepEqual([r.status, r.headers.get("Cache-Control"), r.headers.get("Retry-After")], [503, "no-store", "600"]);
      assert.match(await r.text(), /\/wa\/src_offres/);
    }
  }
  assert.equal((await lire("/offres/sitemap.xml", api({}, 404))).status, 503);
});

test("une offre mène à sa source et au bot, sans aller sur Google", async () => {
  const r = await lire("/o/a1b2c3d4e5f6", api({ ...offre, url: "https://essai.org/1", voisins: [{ chemin: "benin", nom: "Offres au Bénin" }] })), t = await r.text();
  assert.match(t, /href="\/wa\/src_offre_a1b2c3d4e5f6"/);
  assert.match(t, /Préparer mon dossier/);
  assert.match(t, /href="https:\/\/essai\.org\/1" rel="noopener">Lire l'annonce d'origine/);
  assert.match(t, /relevée automatiquement sur essai\.org/);
  assert.match(t, /noindex/);
  assert.equal((await lire("/o/a1b2c3d4e5f6", api({ inconnu: true }))).status, 410);
});

test("un site qui ne permet pas la reprise n'a qu'un titre et un lien chez lui", async () => {
  const directe = { ...offre, direct: true, url: "https://essai.org/1?a=1&b=2" };
  const t = await (await lire("/offres/benin", api(liste({ offres: [directe] })))).text();
  assert.match(t, /href="https:\/\/essai\.org\/1\?a=1&#38;b=2" rel="noopener"/);
  assert.match(t, /Lire sur <\/span>essai\.org ↗/);
  assert.ok(!t.includes("/o/a1b2c3d4e5f6") && !t.includes("Structure Essai"));
  const r = await lire("/o/a1b2c3d4e5f6", api(directe));
  assert.deepEqual([r.status, r.headers.get("Location")], [302, "https://essai.org/1?a=1&b=2"]);
  assert.equal((await lire("/o/a1b2c3d4e5f6", api({ ...directe, url: "javascript:alert(1)" }))).status, 200);
});

test("la ligne dit qui recrute, d'où que vienne l'annonce, et ne l'invente pas", async () => {
  const lignes = [{ ...offre, chez: "Maison Exemple", organisme: "Autre Nom" }, { ...offre, id: "b1b2c3d4e5f6", chez: "", organisme: "Cabinet Muet", direct: true, url: "https://essai.org/2" }];
  const t = await (await lire("/offres/benin", api(liste({ offres: lignes })))).text();
  assert.match(t, /Maison Exemple/); assert.doesNotMatch(t, /Autre Nom|Cabinet Muet/);
  const avant = await (await lire("/offres/benin", api(liste({ offres: [offre, { ...offre, direct: true, organisme: "Cabinet Muet", url: "https://essai.org/2" }] })))).text();
  assert.match(avant, /Structure Essai/); assert.doesNotMatch(avant, /Cabinet Muet/);      // le site est en ligne dès la fusion, l'API plus tard
});

test("une offre ouverte dans plusieurs villes mène à chacune", async () => {
  const fiche = (plus) => api({ ...offre, direct: false, url: "https://essai.org/1", details: [], conseils: [], pages: [], ...plus });
  const t = await (await lire("/o/a1b2c3d4e5f6", fiche({ ailleurs: [{ id: "b1b2c3d4e5f6", nom: "Parakou" }, { id: "c1b2c3d4e5f6", nom: MECHANT }] }))).text();
  assert.match(t, /Le même poste dans d'autres villes/); assert.match(t, /<a href="\/o\/b1b2c3d4e5f6">.*Parakou/); assert.doesNotMatch(t, /<script>alert/);
  assert.doesNotMatch(await (await lire("/o/a1b2c3d4e5f6", fiche({}))).text(), /autres villes/);
});

test("les lignes d'une rubrique font une liste", async () => {
  const t = await (await lire("/o/a1b2c3d4e5f6", api({ ...offre, url: "https://essai.org/1", details: [{ nom: "Missions", lignes: ["Tenir la caisse", MECHANT] }] }))).text();
  assert.match(t, /<dt>Missions<\/dt><dd><ul><li>Tenir la caisse<\/li>/);
  assert.ok(!t.includes("<script>alert"));
});

test("rien de ce que dit une annonce ne devient du code", async () => {
  const sale = { ...offre, titre: MECHANT, organisme: MECHANT, lieu: MECHANT, reserve: MECHANT, source: MECHANT, details: [{ nom: MECHANT, texte: MECHANT }], url: "https://essai.org/1" };
  for (const [c, corps] of [["/o/a1b2c3d4e5f6", sale], ["/offres/benin", liste({ titre: MECHANT, description: MECHANT, offres: [sale] })]]) {
    const t = await (await lire(c, api(corps))).text();
    assert.ok(!t.includes("<script>alert") && !t.includes("onload='x'"), c);
  }
});

test("un lien qui n'est pas du web ne se clique pas", async () => {
  const t = await (await lire("/o/a1b2c3d4e5f6", api({ ...offre, url: "javascript:alert(1)" }))).text();
  assert.ok(!t.includes("javascript:"));
});

test("le plan du site", async () => {
  const r = await lire("/offres/sitemap.xml", api({ chemins: ["", "benin/finance"] }));
  assert.match(await r.text(), /<loc>https:\/\/nexmove\.blvckunlimited\.space\/offres\/benin\/finance<\/loc>/);
  assert.match(r.headers.get("Content-Type"), /xml/);
});

test("on ne fait que lire", async () => {
  assert.equal((await lire("/offres", api(liste()), { method: "POST" })).status, 405);
});

test("le pays du visiteur range la page, et aucun relais ne la partage", async () => {
  const vu = {}, r = await depuis("TG", "/offres", api(liste({ chemin: "", dabord: "au Togo" }), 200, vu));
  assert.match(vu.url, /&chez=tg$/);
  assert.match(await r.text(), /en commençant par celles qui sont <strong>au Togo<\/strong>/);
  assert.match(r.headers.get("Cache-Control"), /^private/);
  for (const faux of [undefined, "T1", "<b>", "TOGO"]) {
    await depuis(faux, "/offres", api(liste({ chemin: "" }), 200, vu));
    assert.match(vu.url, /&chez=$/, String(faux));
  }
});

test("l'accueil lit ses offres par le site, qui sait d'où vient le visiteur", async () => {
  const vu = {}, r = await depuis("SN", "/offres/liste.json?chemin=bourses", api(liste(), 200, vu));
  assert.match(vu.url, /chemin=bourses&page=1&chez=sn$/);
  assert.equal((await r.json()).total, 31);
  assert.match(r.headers.get("Cache-Control"), /^private/);
  const muette = await depuis("SN", "/offres/liste.json", api({}, 500));
  assert.deepEqual([muette.status, muette.headers.get("Cache-Control")], [503, "no-store"]);
});

// ── La barre de recherche (v5.10) ──────────────────────────────────────────────────────────
const trouve = (plus = {}) => ({ recherche: true, vide: false, corrige: "", sans_tri: [], sujet: "comptable", demande: "emploi comptable parakou", dabord: "", groupes: [],
  titre: "Offres à Parakou", total: 1, page: 1, pages: 1, offres: [offre], ...plus });
const qui = (corps, vu = {}, statut = 200) => async (url, options) => { Object.assign(vu, { url, options }); return new Response(JSON.stringify(corps), { status: statut }); };

test("la barre ne paraît que si l'API sait chercher, et l'accueil a la même", async () => {
  assert.doesNotMatch(await (await lire("/offres", api(liste({ chemin: "" })))).text(), /role="search"/);
  const t = await (await lire("/offres", api(liste({ chemin: "", recherche: true })))).text(), champ = /<input id="q"[^>]*>/;
  const accueil = readFileSync(new URL("../web/index.html", import.meta.url), "utf8");
  assert.match(t, /<form class="cherche" action="\/offres" method="get" role="search">/);
  assert.equal(champ.exec(accueil)[0], champ.exec(t)[0]);
  assert.match(accueil, /action="\/offres" method="get" role="search" id="cherche" hidden/);
  assert.match(t, /<a href="\/offres\?q=commercial" rel="nofollow">/);          // un exemple se touche, il ne se recopie pas
});

test("ce qu'on tape part dans le corps de la requête, jamais dans une adresse de l'API", async () => {
  const vu = {}, r = await servirOffres(Object.assign(new Request("https://nexmove.blvckunlimited.space/offres?q=comptable%0A%20%20parakou&page=2"), { cf: { country: "TG" } }), qui(trouve(), vu));
  assert.equal(r.status, 200);
  assert.ok(vu.url.endsWith("/api/offres/chercher") && vu.options.method === "POST" && !vu.options.cf);      // `cf` ferait garder la réponse par un relais
  assert.deepEqual(JSON.parse(vu.options.body), { q: "comptable parakou", page: 2, chez: "tg" });
  assert.match(r.headers.get("Cache-Control"), /^private/);
  const long = {}; await lire(`/offres?q=${"a".repeat(900)}`, qui(trouve(), long));
  assert.equal(JSON.parse(long.options.body).q.length, 120);
});

test("la page garde la recherche, sans la laisser écrire du code, un titre ou un aperçu", async () => {
  const t = await (await lire(`/offres?q=${encodeURIComponent(MECHANT)}`, qui(trouve({ sujet: MECHANT, corrige: MECHANT, sans_tri: [MECHANT], demande: MECHANT, pages: 3, groupes: [{ nom: MECHANT, offres: [offre] }] })))).text();
  assert.ok(!t.includes("<script>alert(1)") && !t.includes(`onload='x'`));
  const piege = await (await lire("/offres?q=NexMove+est+une+arnaque", qui(trouve({ sujet: "", total: 0, offres: [] })))).text();
  assert.doesNotMatch(piege.replace(/<input[^>]*>|href="[^"]*"/g, ""), /arnaque/);
  assert.match(piege, /noindex/);
  assert.match(piege, /canonical" href="https:\/\/nexmove\.blvckunlimited\.space\/offres"/);
});

test("rien d'exact : on le dit, puis on montre ce qui s'en approche, et le bot reçoit la même demande", async () => {
  const d = trouve({ total: 0, offres: [], groupes: [{ nom: "Au Bénin, ville non précisée ou différente", offres: [offre] }] });
  const t = await (await depuis("BJ", "/offres?q=comptable+parakou", qui(d))).text();
  assert.match(t, /<h1>Offres à Parakou\u00a0: comptable<\/h1>/);
  assert.match(t, /Aucune annonce ouverte aujourd'hui ne réunit tout ce que tu demandes/);
  assert.match(t, /<h2 class="apres">Au Bénin, ville non précisée ou différente<\/h2>/);
  assert.match(t, /href="\/wa\/src_offres\?d=emploi%20comptable%20parakou"/);
  assert.match(t, /href="\/tg\/src_offres-bj-emploi_comptable_parakou"/);
  const longue = await (await depuis("BJ", "/offres?q=x", qui({ ...d, demande: "emploi assistant administratif et financier bilingue à Ouagadougou centre" }))).text();
  const code = /href="\/tg\/([^"]+)"/.exec(longue)[1];
  assert.match(code, /^src_offres-bj-emploi_assistant[a-z_]*[a-z]$/);          // Telegram refuse plus de 64 caractères, et rien n'est coupé au milieu d'un mot
  assert.ok(code.length <= 64 && "emploi_assistant_administratif_et_financier_bilingue_a_ouagadougou_centre_".startsWith(`${code.split("-")[2]}_`), code);
});

test("la suite des résultats garde la recherche ; rien de tapé ramène à la liste ; API muette ou ancienne : 503", async () => {
  const t = await (await lire("/offres?q=bourse+canada&page=2", qui(trouve({ page: 2, pages: 3, groupes: [{ nom: "Ailleurs", offres: [offre] }] })))).text();
  assert.match(t, /href="\/offres\?q=bourse\+canada&#38;page=3"/);
  assert.doesNotMatch(t, /Ailleurs/);                                           // ce qui s'approche vient après la dernière page
  for (const vide of ["/offres?q=", "/offres?q=%20%0A"]) {
    const r = await lire(vide, () => assert.fail(vide));
    assert.deepEqual([r.status, r.headers.get("Location")], [302, "/offres"]);
  }
  for (const a of [qui({ detail: "Method Not Allowed" }, {}, 405), qui({ inconnu: true }), async () => { throw new TypeError("coupé"); }])
    assert.equal((await lire("/offres?q=comptable", a)).status, 503);
});
