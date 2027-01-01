// Ce que toutes les pages du site ont en commun : la tête, le menu, le pied, et la barre de recherche de celles qui en ont une. Écrit ici, et nulle part ailleurs.
//
// Les pages de `web/` le reçoivent par `node scripts/gen-cadre.mjs`, qui remplit leurs blocs « cadre: ». Les pages d'offres, fabriquées
// à la demande, l'importent directement (offres.mjs). Avant la v4.99.5, chaque page avait le sien : l'accueil portait huit onglets, les
// autres pages un seul lien de retour, et personne ne pouvait passer d'un guide aux offres.

const LOGO = `<svg viewBox="0 0 1471 1362" aria-hidden="true"><path fill="#FFFFFF" fill-rule="evenodd" d="M446,65 L33,474 L32,1325 L248,1325 L248,570 L451,371 L943,864 L946,1170 L938,1173 L455,697 L453,997 L786,1330 L1155,1329 L1159,765 Z"/><path fill="#E0A020" fill-rule="evenodd" d="M953,36 L955,196 L1163,205 L951,427 L955,445 L1051,539 L1068,536 L1270,343 L1282,485 L1437,484 L1433,32 Z"/></svg>`;

/** Cinq onglets, dans l'ordre du besoin. Le reste est en bas de page. */
export const ONGLETS = [
  ["offres", "/offres", "Offres"],
  ["orientation", "/orientation", "Orientation"],
  ["guides", "/guides", "Guides"],
  ["tarifs", "/#prix", "Tarifs"],
  ["recruteurs", "/recruteurs", "Recruteurs"],
];

export const tete = `<script>(function(){try{var t=localStorage.getItem('nex-theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t);}catch(e){}})();</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Big+Shoulders:wght@700;800&family=Instrument+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/site.css">`;

/** Ce qu'on peut chercher, montré par l'exemple. Sans pays : les résultats du pays du visiteur passent devant. */
const ESSAIS = ["commercial", "chauffeur", "bourse Canada"];
export const LONGUEUR_RECHERCHE = 120;

/** `valeur` : déjà échappée par celui qui appelle. `plus` : les attributs propres à une page. */
export const barre = (valeur = "", plus = "") => `<form class="cherche" action="/offres" method="get" role="search"${plus}>
  <label for="q">Cherche avec tes mots</label>
  <div class="champ"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/></svg><input id="q" type="search" name="q" value="${valeur}" maxlength="${LONGUEUR_RECHERCHE}" placeholder="Métier, ville, bourse…" autocomplete="off" enterkeyhint="search" required><button class="btn" type="submit">Chercher</button></div>
  <p class="essais">Essaie ${ESSAIS.map((m) => `<a href="/offres?q=${m.replaceAll(" ", "+")}" rel="nofollow">${m}</a>`).join("")}</p>
</form>`;

/** `ici` : l'onglet de la page affichée, ou rien. */
export const entete = (ici = "") => `<a class="passer" href="#contenu">Aller au contenu</a>
<div class="motif" aria-hidden="true"></div>
<header class="tete"><div class="barre">
  <a class="marque" href="/"><span class="logo">${LOGO}</span> NexMove</a>
  <nav class="onglets" id="onglets" aria-label="Menu principal">
    ${ONGLETS.map(([cle, lien, nom]) => `<a href="${lien}"${cle === ici ? ' aria-current="page"' : ""}>${nom}</a>`).join("\n    ")}
  </nav>
  <div class="outils">
    <button class="theme" type="button" aria-label="Changer le thème clair ou sombre">
      <svg class="soleil" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4"/></svg>
      <svg class="lune" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
    </button>
    <button class="menu" type="button" aria-label="Menu" aria-expanded="false" aria-controls="onglets"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
  </div>
</div></header>
<div class="kente" aria-hidden="true"></div>`;

export const pied = `<div class="kente" aria-hidden="true"></div>
<footer class="pied"><div class="large">
  <div class="colonnes">
    <nav aria-label="Pour toi"><strong>Pour toi</strong>
      <a href="/offres">Offres</a><a href="/orientation">Test d'orientation</a><a href="/guides">Guides</a><a href="/comment-ca-marche">Comment ça marche</a><a href="/#prix">Tarifs</a></nav>
    <nav aria-label="Avec nous"><strong>Avec nous</strong>
      <a href="/recruteurs">Publier une offre</a><a href="/participer">Devenir testeur</a><a href="/participer#soutenir">Soutenir le projet</a></nav>
    <nav aria-label="Ouvrir NexMove"><strong>Ouvrir NexMove</strong>
      <a href="/wa/src_tous_webpiedwa">WhatsApp</a><a href="/tg/src_tous_webpied">Telegram</a><a href="/chaine">Chaîne WhatsApp</a></nav>
    <nav id="contact" aria-label="Contacter l'équipe"><strong>Contacter l'équipe</strong>
      <a href="https://wa.me/22994078765?text=Bonjour%2C%20je%20souhaite%20contacter%20l%27%C3%A9quipe%20NexMove%20%3A">WhatsApp de l'équipe</a><a href="mailto:contact@blvckunlimited.space">contact@<wbr>blvckunlimited.space</a></nav>
  </div>
  <p class="legal"><a href="/cgu">CGU</a><a href="/confidentialite">Confidentialité</a><a href="/mentions">Mentions légales</a></p>
  <p>Un produit blvckUnlimited · Cotonou, Bénin. NexMove est un conseiller qui utilise l'intelligence artificielle. Il n'est affilié ni à Campus France, ni à IRCC, ni à une ambassade, ni à aucun organisme officiel : il aide à préparer les démarches, sans s'y substituer.</p>
</div></footer>
<script src="/site.js" defer></script>`;
