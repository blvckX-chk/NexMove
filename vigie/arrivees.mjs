// Fichier GÉNÉRÉ, ne pas modifier à la main. Source : api/arrivees.py. Régénérer : python3 scripts/gen-arrivees.py
//
// /wa/<code> ouvre WhatsApp avec une phrase normale, « J'ai vu la publication du 12 janvier sur Facebook. », que le bot sait relire. Le numéro n'est
// écrit qu'ici, et n'apparaît qu'une fois WhatsApp ouvert. 302 et non 301 : une redirection permanente reste en mémoire, on ne pourrait plus en changer.
const D = {
  "bonjour": "Bonjour NexMove 👋 ",
  "offre": "Cette offre m'intéresse : https://nexmove.blvckunlimited.space/o/",
  "ami": "Un ami m'a parlé de NexMove. Code parrain : ",
  "cherche": " Je cherche : ",
  "statut": {
    "story": "wa",
    "tt": "tk"
  },
  "mois": [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre"
  ],
  "jours": [
    "lundi",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche"
  ],
  "canaux": {
    "fb": "J'ai vu la publication {quand} sur Facebook.",
    "li": "J'ai vu la publication {quand} sur LinkedIn.",
    "tk": "J'ai vu la vidéo {quand} sur TikTok.",
    "tg": "J'ai vu la publication {quand} sur Telegram.",
    "ig": "J'ai vu la publication {quand} sur Instagram.",
    "yt": "J'ai vu la vidéo {quand} sur YouTube.",
    "x": "J'ai vu la publication {quand} sur X.",
    "grp": "J'ai vu le message {quand} dans un groupe WhatsApp.",
    "chaine": "J'ai vu le message {quand} sur la chaîne WhatsApp.",
    "wa": "J'ai vu le statut WhatsApp {quand}."
  },
  "phrases": {
    "src_site_wa": "Je viens du site.",
    "src_tous_webherowa": "Je découvre NexMove sur le site.",
    "src_tous_webmenu": "Je viens du site NexMove.",
    "src_tous_webpiedwa": "J'ai visité le site NexMove.",
    "src_tous_webfinwa": "J'ai lu la page d'accueil du site.",
    "src_tous_webbandeau": "J'ai vu l'annonce en haut du site.",
    "src_tous_webgratuit": "J'ai vu sur le site que je peux commencer gratuitement.",
    "src_tous_webavis": "J'ai lu les avis sur le site.",
    "src_tous_webccmwa": "J'ai lu « Comment ça marche » sur le site.",
    "src_tous_weboffres": "J'ai vu les offres sur le site.",
    "src_offres": "J'ai regardé la page des offres.",
    "src_tous_weborientation": "Je cherche ma voie, je viens de la page orientation.",
    "src_tous_webguides": "J'ai lu les guides sur le site.",
    "src_tous_webguidefrance": "J'ai lu le guide sur les études en France.",
    "src_tous_webguidecv": "J'ai lu le guide sur le CV.",
    "src_tous_webguidebourse": "J'ai lu le guide sur les bourses.",
    "src_tous_webtesteurs": "Je veux bien tester NexMove.",
    "src_tous_web404": "Je cherchais une page du site.",
    "src_recr_webrecruteurs": "Je recrute, je viens de la page recruteurs.",
    "src_recr_webrecruteursfin": "Je recrute, j'ai lu la page recruteurs.",
    "src_print_wa": "J'ai vu l'affiche NexMove.",
    "src_chaine_wa": "Je viens de la chaîne WhatsApp.",
    "src_lien_wa": "On m'a partagé le lien."
  }
};

/** La phrase d'un code. Un code inconnu n'est jamais recopié dans le message : il donne la phrase passe-partout. */
export function phrase(brut) {
  if (/^P[A-Z0-9]{6,8}$/.test(brut ?? "")) return D.ami + brut;
  const code = String(brut ?? "").toLowerCase();
  if (Object.hasOwn(D.phrases, code)) return D.phrases[code];
  const offre = /^src_offre_([a-z0-9]{2,16})$/.exec(code);
  if (offre) return D.offre + offre[1];
  const m = /^src_([a-z]+)_([a-z]+)(?:_(\d\d)(\d\d))?$/.exec(code);
  const canal = m && (D.statut[m[2]] ?? m[2]);
  if (!m || !Object.hasOwn(D.canaux, canal)) return D.phrases.src_lien_wa;
  const [j, mo] = [Number(m[3] ?? 0), Number(m[4] ?? 0)];
  const quand = j >= 1 && j <= 31 && mo >= 1 && mo <= 12 ? `du ${j > 1 ? j : "1er"} ${D.mois[mo - 1]}` : D.jours.includes(m[1]) ? `de ${m[1]}` : "";
  return D.canaux[canal].replace(" {quand}", quand ? ` ${quand}` : "");
}

/** /wa et /wa/<code> : vers WhatsApp. null pour toute autre adresse. */
export function versWhatsapp(adresse) {
  const url = new URL(adresse), m = /^\/wa(?:\/([^/]*))?\/?$/.exec(url.pathname);
  if (!m) return null;
  // `d` : ce que la personne vient de taper dans la recherche du site. Elle le relit avant d'envoyer, et le bot le lit comme sa demande.
  const demande = (url.searchParams.get("d") ?? "").replace(/[\p{C}\s]+/gu, " ").trim().slice(0, 120);
  const texte = D.bonjour + phrase(m[1] || "src_site_wa") + (demande && D.cherche + demande);
  return new Response(null, { status: 302, headers: { Location: `https://wa.me/22962118761?text=${encodeURIComponent(texte)}`, "Cache-Control": "no-store" } });
}
