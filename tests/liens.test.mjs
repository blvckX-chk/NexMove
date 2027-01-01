// Les liens courts et leurs aperçus. Lancé par tests/test_apercus.py ; rien ne sort sur internet.
import assert from "node:assert/strict";
import { test } from "node:test";
import { CARTES, servirLien } from "../vigie/liens.mjs";
import { servirOffres } from "../vigie/offres.mjs";

const SITE = "https://nexmove.blvckunlimited.space";
const demande = (chemin, ua = "") => new Request(SITE + chemin, { headers: { "User-Agent": ua } });
const jamais = () => assert.fail("l'API ne devait pas être appelée");
const og = (t, quoi) => new RegExp(`property="og:${quoi}" content="([^"]*)"`).exec(t)?.[1];
const PROGRAMMES = ["WhatsApp/2.23.20.0 A", "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)", "TelegramBot (like TwitterBot)",
  "LinkedInBot/1.0 (compatible; Mozilla/5.0; Apache-HttpClient +http://www.linkedin.com)", "Twitterbot/1.0", "Slackbot-LinkExpanding 1.0", "Mozilla/5.0 (compatible; Discordbot/2.0)"];
// Le navigateur intégré de Facebook, de LinkedIn et de Telegram : des personnes.
const PERSONNES = ["", "Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile [FBAN/FB4A;FBAV/480]", "Mozilla/5.0 (iPhone) [LinkedInApp]/9.30", "Mozilla/5.0 (Linux; Android 13) Telegram-Android/11.2",
  "Mozilla/5.0 (Windows NT 10.0) Chrome/130", "Mozilla/5.0 (compatible; Googlebot/2.1)"];
const offre = { id: "a1b2c3d4e5f6", titre: "Comptable <b>", organisme: "Structure Essai", lieu: "Bénin", fin_dite: "2 janvier 2027", source: "essai.org", url: "https://essai.org/1", genre: "Emploi" };
const api = (corps, statut = 200) => async () => new Response(JSON.stringify(corps), { status: statut });

test("une personne part tout de suite, où qu'elle ait touché le lien", async () => {
  for (const ua of PERSONNES) for (const [c, ou] of [["/wa/src_dec_fb_3012", /^https:\/\/wa\.me\/\d+\?text=Bonjour/], ["/wa", /^https:\/\/wa\.me/], ["/tg/src_dec_fb_3012", /start=src_dec_fb_3012$/],
    ["/tg", /start=src_site_tg$/], ["/tg/", /start=src_site_tg$/], ["/tg/a%3Cb%26c", /start=src_site_tg$/], ["/chaine", /^https:\/\/whatsapp\.com\/channel\//]]) {
    const r = await servirLien(demande(c, ua), jamais);
    assert.deepEqual([r.status, r.headers.get("Cache-Control")], [302, "no-store"], `${c} ${ua}`);
    assert.match(r.headers.get("Location"), ou);
  }
});

test("WhatsApp, Facebook, LinkedIn et Telegram montrent NexMove, pas le nom du compte", async () => {
  for (const ua of PROGRAMMES) for (const [c, nom] of [["/wa/src_dec_fb_3012", "whatsapp"], ["/tg/src_dec_fb_3012", "telegram"], ["/chaine", "chaine"], ["/wa/PAB2CD3", "invitation"]]) {
    const r = await servirLien(demande(c, ua), jamais), t = await r.text();
    assert.equal(r.status, 200, `${c} ${ua}`);
    assert.equal(og(t, "title").replaceAll("&#39;", "'"), CARTES[nom][0]);
    assert.equal(og(t, "image"), `${SITE}/apercus/${nom}.jpg`);
    assert.equal(og(t, "url"), SITE + c);
    assert.match(t, /name="robots" content="noindex/);
  }
});

test("le bouton d'une offre montre cette offre, ou la carte commune si l'API se tait", async () => {
  const t = await (await servirLien(demande("/wa/src_offre_A1b2c3d4e5f6", PROGRAMMES[0]), api(offre))).text();
  assert.deepEqual([og(t, "title"), og(t, "image")], ["Comptable &#60;b&#62;", `${SITE}/apercu/o/a1b2c3d4e5f6.jpg`]);
  for (const a of [api({}, 500), api({ inconnu: true })])
    assert.equal(og(await (await servirLien(demande("/wa/src_offre_a1b2c3d4e5f6", PROGRAMMES[0]), a)).text(), "image"), `${SITE}/apercus/whatsapp.jpg`);
});

test("ce qui n'est pas un lien court passe son chemin", async () => {
  for (const c of ["/", "/wax", "/tgx/a", "/chaine/a", "/wa/a/b", "/offres"]) assert.equal(await servirLien(demande(c), jamais), null, c);
});

test("une annonce publiée ailleurs : la personne y va, l'aperçu donne le titre et la source, jamais l'employeur", async () => {
  const ailleurs = api({ ...offre, direct: true });
  assert.equal((await servirOffres(demande("/o/a1b2c3d4e5f6", PERSONNES[1]), ailleurs)).headers.get("Location"), "https://essai.org/1");
  const t = await (await servirOffres(demande("/o/a1b2c3d4e5f6", PROGRAMMES[0]), ailleurs)).text();
  assert.equal(og(t, "description"), "À lire sur essai.org · Bénin · Jusqu&#39;au 2 janvier 2027");
  assert.equal(og(t, "image"), `${SITE}/apercu/o/a1b2c3d4e5f6.jpg`);
  assert.doesNotMatch(t, /Structure Essai/);
});

test("l'image vient de l'API ; si elle manque, celle du site prend sa place", async () => {
  const vu = [], image = async (u) => { vu.push(u); return new Response("jpeg", { headers: { "Content-Type": "image/jpeg" } }); };
  for (const c of ["o/a1b2c3d4e5f6", "offres", "offres/benin", "offres/benin/finance"]) {
    const r = await servirOffres(demande(`/apercu/${c}.jpg`), image);
    assert.deepEqual([r.status, r.headers.get("Content-Type")], [200, "image/jpeg"]);
    assert.ok(vu.at(-1).endsWith(`/api/apercu/${c}.jpg`));
  }
  for (const a of [api({}, 404), api({}), async () => { throw new TypeError("coupé"); }]) {
    const r = await servirOffres(demande("/apercu/offres/benin.jpg"), a);
    assert.deepEqual([r.status, r.headers.get("Location"), r.headers.get("Cache-Control")], [302, "/og.png", "no-store"]);
  }
  for (const c of ["/apercu/o/a.b.jpg", "/apercu/offres/a/b/c/d.jpg", "/apercu/offres/A%2F.jpg", "/apercu/x.jpg"]) assert.equal(await servirOffres(demande(c), jamais), null, c);
});

test("vers Telegram, le lien dit le pays ; un lien qui annonce déjà sa raison reste tel quel", async () => {
  const depuis = async (pays, c) => (await servirLien(Object.assign(demande(c), { cf: { country: pays } }), jamais)).headers.get("Location").split("start=")[1];
  for (const c of ["/tg", "/tg/src_site_tg"]) assert.equal(await depuis("BJ", c), "src_site_tg-bj");
  assert.equal(await depuis("TG", "/tg/src_tous_webhero"), "src_tous_webhero-tg");
  for (const c of ["src_recr_webrecruteurs", "src_tous_webtesteurs", "src_tous_weborientationtg", "src_offre_a1b2c3", "src_dec_fb_3012", "PAB2CD3", "src_offres-bj-emploi_comptable"])
    assert.equal(await depuis("TG", `/tg/${c}`), c);
  for (const faux of [undefined, "T1", "<b>"]) assert.equal(await depuis(faux, "/tg"), "src_site_tg");
});

test("vers WhatsApp, la recherche suit la phrase d'arrivée", async () => {
  const dit = async (c) => new URL((await servirLien(demande(c), jamais)).headers.get("Location")).searchParams.get("text");
  assert.equal(await dit("/wa/src_offres?d=emploi%20comptable%20parakou"), "Bonjour NexMove 👋 J'ai regardé la page des offres. Je cherche\u00a0: emploi comptable parakou");
  assert.equal(await dit("/wa/src_offres?d=%0A%20"), "Bonjour NexMove 👋 J'ai regardé la page des offres.");
  assert.ok((await dit(`/wa/src_offres?d=a%0Ab${"x".repeat(900)}`)).endsWith(`Je cherche\u00a0: a b${"x".repeat(117)}`));
});
