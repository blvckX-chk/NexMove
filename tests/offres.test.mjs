// Les pages d'offres du site, contre une fausse API. Lancé par tests/test_offres_publiques.py ; rien ne sort sur internet.
import assert from "node:assert/strict";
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
  assert.match(t, /href="https:\/\/essai\.org\/1" rel="noopener">l'annonce d'origine, publiée par essai\.org/);
  assert.match(t, /noindex/);
  assert.equal((await lire("/o/a1b2c3d4e5f6", api({ inconnu: true }))).status, 410);
});

test("un site qui ne permet pas la reprise n'a qu'un titre et un lien chez lui", async () => {
  const directe = { ...offre, direct: true, url: "https://essai.org/1?a=1&b=2" };
  const t = await (await lire("/offres/benin", api(liste({ offres: [directe] })))).text();
  assert.match(t, /href="https:\/\/essai\.org\/1\?a=1&#38;b=2" rel="noopener"/);
  assert.match(t, /Lire sur essai\.org ↗/);
  assert.ok(!t.includes("/o/a1b2c3d4e5f6") && !t.includes("Structure Essai"));
  const r = await lire("/o/a1b2c3d4e5f6", api(directe));
  assert.deepEqual([r.status, r.headers.get("Location")], [302, "https://essai.org/1?a=1&b=2"]);
  assert.equal((await lire("/o/a1b2c3d4e5f6", api({ ...directe, url: "javascript:alert(1)" }))).status, 200);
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
