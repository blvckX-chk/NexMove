// La vigie : regarde le bot de l'extérieur, toutes les cinq minutes, depuis Cloudflare (v4.92).
//
// GitHub devait le faire quatre fois par heure. Relevé le 27/12/2026 : cinq passages en 26 heures, dont près de
// sept heures sans personne. Il garde ce rôle en second (scripts/vigie.py) ; ici, l'horaire est tenu.
//
// Une panne s'annonce une fois sur Telegram, puis toutes les six heures si elle dure, et son retour aussi. Deux
// secrets, à poser une fois dans Cloudflare (docs/RUNBOOK.md, « La vigie ») : VIGIE_TELEGRAM_TOKEN et VIGIE_CHAT_ID.
// Sans eux elle regarde, ne peut prévenir personne, et le dit au bot par l'en-tête X-Vigie.
//
// Ce Worker porte aussi le site, servi par Cloudflare sans passer par ce code, sauf les pages d'offres (offres.mjs) et les liens courts /wa, /tg et /chaine (liens.mjs). Le site, lui, est surveillé par le bot.

import { servirLien } from "./liens.mjs";
import { servirOffres } from "./offres.mjs";

const API = "https://api-nexmove.blvckunlimited.space/health";
const ESSAIS = 3;
const PAUSE_MS = 30_000;                 // un déploiement coupe l'API moins longtemps que trois essais
const REDIRE_MS = 6 * 3600_000;

const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const peutPrevenir = (env) => Boolean(env.VIGIE_TELEGRAM_TOKEN && env.VIGIE_CHAT_ID);

/** "" si l'API répond, sinon ce qui ne va pas. « degrade » n'est pas une panne : le bot vit, et l'annonce lui-même. */
export async function regarder(env, appeler = fetch, pause = dormir) {
  let raison = "";
  for (let essai = 0; essai < ESSAIS; essai++) {
    if (essai) await pause(PAUSE_MS);
    try {
      const r = await appeler(API, {
        headers: { "User-Agent": "vigie", "X-Vigie": peutPrevenir(env) ? "telegram" : "muette" },
        signal: AbortSignal.timeout(20_000),
      });
      if (r.status === 200 && ["ok", "degrade"].includes((await r.json()).status)) return "";
      raison = r.status === 503 ? "la base ne répond plus (503)" : `HTTP ${r.status}`;
    } catch (e) {
      raison = e.name === "TimeoutError" ? "aucune réponse en 20 secondes" : `injoignable (${e.name})`;
    }
  }
  return raison;
}

async function prevenir(env, texte, appeler) {
  if (!peutPrevenir(env)) return false;
  try {
    const r = await appeler(`https://api.telegram.org/bot${env.VIGIE_TELEGRAM_TOKEN}/sendMessage`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: env.VIGIE_CHAT_ID, text: texte }), signal: AbortSignal.timeout(20_000),
    });
    if (!r.ok) console.error(`Telegram refuse l'alerte : HTTP ${r.status}`);
    return r.ok;
  } catch (e) {
    console.error(`Telegram injoignable : ${e.name}`);      // le message de l'erreur citerait l'adresse, donc le jeton
    return false;
  }
}

const duree = (ms) => {
  const min = Math.max(1, Math.round(ms / 60_000));
  return min < 90 ? `${min} min` : `${Math.round(min / 60)} h`;
};

/** Un passage. `avant` = {depuis, dit} pendant une panne, null sinon ; rend ce qu'il faut retenir. */
export async function passer(env, avant, maintenant = Date.now(), appeler = fetch, pause = dormir) {
  const raison = await regarder(env, appeler, pause);
  if (raison) {
    const panne = avant ?? { depuis: maintenant, dit: 0 };
    if (panne.dit && maintenant - panne.dit < REDIRE_MS) return panne;
    const texte = panne.dit
      ? `🚨 NexMove ne répond toujours pas, depuis ${duree(maintenant - panne.depuis)} : ${raison}.`
      : `🚨 NexMove ne répond plus : ${raison}.\nVu ${ESSAIS} fois de suite. Que faire : docs/RUNBOOK.md, §2.`;
    return { ...panne, dit: (await prevenir(env, texte, appeler)) ? maintenant : panne.dit };
  }
  // Un retour que Telegram n'a pas pris se redit au passage suivant.
  if (avant?.dit && !(await prevenir(env, `✅ NexMove répond de nouveau, après ${duree(maintenant - avant.depuis)}.`, appeler)))
    return avant;
  return null;
}

/** La mémoire entre deux passages. Une seule instance : deux passages qui se chevauchent n'annoncent pas deux fois. */
export class Veilleur {
  constructor(etat, env) { this.memoire = etat.storage; this.env = env; }

  async fetch() {
    if (this.enCours) return new Response("déjà en cours");
    this.enCours = true;
    try {
      // Une alerte qui n'arrive pas ne se découvre que le jour de la panne : la vigie se présente, une fois.
      if (peutPrevenir(this.env) && !(await this.memoire.get("presentee"))
          && await prevenir(this.env, "👋 La vigie de NexMove est branchée. Elle regarde le bot toutes les cinq minutes et n'écrit ici qu'en cas de panne.", fetch))
        await this.memoire.put("presentee", true);
      const avant = (await this.memoire.get("panne")) ?? null;
      const apres = await passer(this.env, avant);
      if (apres) await this.memoire.put("panne", apres);
      else if (avant) await this.memoire.delete("panne");
      return new Response(apres ? "panne" : "ok");
    } finally {
      this.enCours = false;
    }
  }
}

export default {
  async scheduled(evenement, env) {
    await env.VEILLEUR.get(env.VEILLEUR.idFromName("unique")).fetch("https://vigie/");
  },
  // Appelé seulement pour une adresse qui n'existe pas dans web/ : les liens courts, les pages d'offres, sinon la page 404 du site.
  async fetch(requete, env) {
    const reponse = await servirLien(requete) ?? await servirOffres(requete);
    return reponse instanceof Response ? reponse : env.ASSETS.fetch(requete);
  },
};
