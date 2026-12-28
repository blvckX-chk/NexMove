// Rejoue des pannes contre la vraie vigie. Lancé par tests/test_vigie.py ; rien ne sort sur internet.
import assert from "node:assert/strict";
import { test } from "node:test";
import { passer, regarder, Veilleur } from "../vigie/vigie.mjs";

const ENV = { VIGIE_TELEGRAM_TOKEN: "jeton-test", VIGIE_CHAT_ID: "9" };
const H = 3600_000;
const sansPause = async () => {};
const rep = (code, corps) => new Response(typeof corps === "string" ? corps : JSON.stringify(corps ?? {}), { status: code });

/** Un faux internet : `sante` rend la réponse de l'API à chaque essai, `telegram` dit si le message part. */
function monde(sante, telegram = () => true) {
  const m = { messages: [], essais: 0, entetes: null };
  m.appeler = async (url, options) => {
    if (url.startsWith("https://api.telegram.org/")) {
      if (!telegram()) return rep(500);
      m.messages.push(JSON.parse(options.body).text);
      return rep(200);
    }
    m.essais++;
    m.entetes = options.headers;
    return sante(m.essais);
  };
  return m;
}
const vivant = () => rep(200, { status: "ok" });
const mort = () => { throw new TypeError("connexion refusée"); };

test("tout va bien : un seul essai, aucun message", async () => {
  const m = monde(vivant);
  assert.equal(await passer(ENV, null, 0, m.appeler, sansPause), null);
  assert.deepEqual([m.essais, m.messages.length, m.entetes["X-Vigie"]], [1, 0, "telegram"]);
});

test("un déploiement coupe l'API un instant : silence", async () => {
  const m = monde((n) => (n < 3 ? rep(502) : vivant()));
  assert.equal(await passer(ENV, null, 0, m.appeler, sansPause), null);
  assert.equal(m.messages.length, 0);
});

test("« degrade » n'est pas une panne : le bot vit et l'annonce lui-même", async () => {
  assert.equal(await regarder(ENV, monde(() => rep(200, { status: "degrade" })).appeler, sansPause), "");
});

test("la base en panne, une page d'erreur, un tunnel coupé", async () => {
  assert.match(await regarder(ENV, monde(() => rep(503, { status: "panne" })).appeler, sansPause), /base/);
  assert.match(await regarder(ENV, monde(() => rep(200, "<html>")).appeler, sansPause), /injoignable/);
  assert.equal(await regarder(ENV, monde(() => rep(530)).appeler, sansPause), "HTTP 530");
});

test("une panne se dit une fois, se redit six heures après, et son retour s'annonce", async () => {
  const m = monde(mort);
  let e = null;
  for (let t = H; t <= 8 * H; t += H / 12) e = await passer(ENV, e, t, m.appeler, sansPause);
  assert.equal(m.messages.length, 2);
  assert.match(m.messages[0], /ne répond plus/);
  assert.match(m.messages[1], /toujours pas, depuis 6 h/);
  const retour = monde(vivant);
  assert.equal(await passer(ENV, e, 8 * H, retour.appeler, sansPause), null);
  assert.match(retour.messages[0], /de nouveau, après 7 h/);
});

test("Telegram ne prend pas le message : on réessaie au passage suivant", async () => {
  const m = monde(mort, () => false);
  const e = await passer(ENV, null, 0, m.appeler, sansPause);
  assert.deepEqual(e, { depuis: 0, dit: 0 });
  const n = monde(mort);
  await passer(ENV, e, H, n.appeler, sansPause);
  assert.match(n.messages[0], /ne répond plus/);
  const r = monde(vivant, () => false);
  assert.deepEqual(await passer(ENV, { depuis: 0, dit: 1 }, H, r.appeler, sansPause), { depuis: 0, dit: 1 });
});

test("sans secret, elle le dit au bot et n'envoie rien", async () => {
  const m = monde(mort);
  assert.deepEqual(await passer({}, null, 5, m.appeler, sansPause), { depuis: 5, dit: 0 });
  assert.deepEqual([m.entetes["X-Vigie"], m.messages.length], ["muette", 0]);
});

test("la panne se retient d'un passage à l'autre", async (t) => {
  const boite = new Map();
  const stockage = { get: async (k) => boite.get(k), put: async (k, v) => boite.set(k, v), delete: async (k) => boite.delete(k) };
  const v = new Veilleur({ storage: stockage }, ENV);
  boite.set("panne", { depuis: 1, dit: 1 });
  const m = monde(vivant);
  t.mock.method(globalThis, "fetch", m.appeler);
  assert.equal(await (await v.fetch()).text(), "ok");
  assert.deepEqual([...boite.keys()], ["presentee"]);
  await v.fetch();
  assert.deepEqual(m.messages.map((x) => x.slice(0, 2)), ["👋", "✅ "]);          // elle se présente une seule fois
});
