// Les liens courts : /wa/<code>, /tg/<code> et /chaine (v4.99.19).
//
// Une personne est redirigée tout de suite. Le programme qui prépare l'aperçu d'un lien (WhatsApp, Facebook, LinkedIn, Telegram…) reçoit
// une petite page avec un titre et une image à nous : suivre la redirection lui faisait montrer le nom du compte WhatsApp, pas NexMove.
//
// Pourquoi des liens courts : `wa.me/229…?text=…` affiche le numéro du bot dans chaque post et chaque capture d'écran. Ici, on ne voit que notre
// domaine, et le code de la source voyage dans l'adresse, donc /srcstats le compte. 302 et non 301 : une redirection permanente reste en mémoire,
// on ne pourrait plus changer de numéro ni de bot.

import { versWhatsapp } from "./arrivees.mjs";
import { chezLui, demander, enBref, habiller, imageDe, prepareUnApercu, rendre } from "./offres.mjs";

const TELEGRAM = "https://t.me/nex_move_bot?start=";
const CHAINE = "https://whatsapp.com/channel/0029VbFAMP2ISTkKaaeNo73w";       // ouverte par le Propriétaire le 29/12/2026, écrite ici seulement

/** Ce que montre chaque lien. `scripts/gen-apercus.py` lit ces textes pour dessiner les images de `web/apercus/`. */
export const CARTES = {
  whatsapp: ["Parle à NexMove sur WhatsApp", "Emploi, études, bourses, orientation : dis ta situation avec tes mots, il cherche et prépare avec toi."],
  telegram: ["Parle à NexMove sur Telegram", "Emploi, études, bourses, orientation : dis ta situation avec tes mots, il cherche et prépare avec toi."],
  chaine: ["La chaîne WhatsApp de NexMove", "Les nouvelles offres, et des conseils pour candidater."],
  invitation: ["Un ami t'invite sur NexMove", "Emploi, études, bourses, orientation : dis ta situation avec tes mots, il cherche et prépare avec toi."],
};

/** Un numéro WhatsApp dit son pays, un compte Telegram non : le lien le lui apprend, pour que l'accueil propose d'abord ce qui est ouvert là-bas. Le bot le
    présente comme une supposition et ne le retient que si la personne dit oui. Pas sur un lien qui annonce déjà la raison de la visite. */
const avecLePays = (code, pays) => (/^src_(?:site_tg|offres|tous_[a-z0-9]+)$/.test(code) && !/_web(?:recruteurs|testeurs|retour|orientation)/.test(code) && pays ? `${code}-${pays}` : code);

const vers = (adresse) => new Response(null, { status: 302, headers: { Location: adresse, "Cache-Control": "no-store" } });

async function carte(nom, code, chemin, appeler) {
  const offre = /^src_offre_([a-z0-9]{2,16})$/i.exec(code)?.[1].toLowerCase();
  const o = offre && await demander(`/${offre}`, appeler);
  const connue = o && !o.inconnu;
  const [titre, description] = connue ? [o.titre, enBref(o)] : CARTES[nom];
  return rendre(habiller({ titre, description, canonique: chemin, indexer: false, image: connue ? imageDe(`/o/${offre}`) : `/apercus/${nom}.jpg`,
    corps: `<h1>NexMove</h1><p class="boutons"><a class="btn" href="/wa/src_site_wa">Ouvrir WhatsApp</a></p>` }), 200, { "Cache-Control": "no-store" });
}

/** La réponse pour un lien court, ou null si ce n'en est pas un. */
export async function servirLien(requete, appeler = fetch) {
  const m = /^\/(wa|tg|chaine)(?:\/([^/]*))?\/?$/.exec(new URL(requete.url).pathname);
  if (!m || (m[1] === "chaine" && m[2])) return null;
  const [, sorte, brut = ""] = m, code = /^[\w-]{1,64}$/.test(brut) ? brut : "";
  if (prepareUnApercu(requete))
    return carte(/^P[A-Z0-9]{6,8}$/.test(code) ? "invitation" : { wa: "whatsapp", tg: "telegram", chaine: "chaine" }[sorte], code, `/${sorte}${code && "/" + code}`, appeler);
  return sorte === "wa" ? versWhatsapp(requete.url) : vers(sorte === "tg" ? TELEGRAM + avecLePays(code || "src_site_tg", chezLui(requete)) : CHAINE);
}
