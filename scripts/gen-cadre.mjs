#!/usr/bin/env node
// Remplit les blocs « cadre: » des pages de web/ depuis vigie/cadre.mjs, seule source du menu et du pied.
//
// Usage : node scripts/gen-cadre.mjs [--verifie]
//   --verifie : ne réécrit rien, sort en erreur si une page n'est pas à jour (pour la CI).
//
// Une page déclare son onglet dans son premier bloc : <!-- cadre:entete guides -->…<!-- /cadre:entete -->
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { barre, entete, pied, tete } from "../vigie/cadre.mjs";

const WEB = new URL("../web/", import.meta.url);
// Cachée tant que l'API n'a pas dit qu'elle sait chercher : le site se met en ligne avant elle.
const BLOCS = { tete: () => tete, entete, pied: () => pied, recherche: () => barre("", ' id="cherche" hidden') };

// Ni l'écran d'administration, ni le fichier que Google demande pour prouver que le site est à nous.
const fautes = [];
for (const nom of readdirSync(WEB).filter((n) => n.endsWith(".html") && !/^(?:admin|google\w+)\.html$/.test(n)).sort()) {
  const avant = readFileSync(new URL(nom, WEB), "utf8");
  let apres = avant;
  for (const [bloc, rendre] of Object.entries(BLOCS)) {
    const motif = new RegExp(`(<!-- cadre:${bloc}(?: ([a-z]+))? -->\\n)[\\s\\S]*?(<!-- /cadre:${bloc} -->)`, "g");
    const combien = [...avant.matchAll(motif)].length;
    if (bloc === "recherche" && !combien) continue;                          // seules les pages qui montrent des offres en ont une
    if (combien !== 1) { fautes.push(`${nom} : il faut exactement un bloc cadre:${bloc}`); continue; }
    apres = apres.replace(motif, (_, debut, ici, fin) => `${debut}${rendre(ici)}\n${fin}`);
  }
  if (apres === avant) continue;
  if (process.argv.includes("--verifie")) fautes.push(`${nom} n'est pas à jour : node scripts/gen-cadre.mjs`);
  else { writeFileSync(new URL(nom, WEB), apres); console.log(`${nom} réécrite`); }
}
if (fautes.length) { console.error(fautes.join("\n")); process.exit(1); }
