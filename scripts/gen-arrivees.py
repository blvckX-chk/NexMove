#!/usr/bin/env python3
"""Génère vigie/arrivees.mjs à partir de api/arrivees.py : le site écrit la phrase d'arrivée sur WhatsApp, le bot la lit.

Usage : python3 scripts/gen-arrivees.py [--verifier]        (--verifier : ne réécrit rien, sort en erreur si le fichier est périmé)
"""
import json
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "api"))
import arrivees as a

CIBLE = RACINE / "vigie" / "arrivees.mjs"
CORPS = """// Fichier GÉNÉRÉ, ne pas modifier à la main. Source : api/arrivees.py. Régénérer : python3 scripts/gen-arrivees.py
//
// /wa/<code> ouvre WhatsApp avec une phrase normale, « J'ai vu la publication du 12 janvier sur Facebook. », que le bot sait relire. Le numéro n'est
// écrit qu'ici, et n'apparaît qu'une fois WhatsApp ouvert. 302 et non 301 : une redirection permanente reste en mémoire, on ne pourrait plus en changer.
const D = %s;

/** La phrase d'un code. Un code inconnu n'est jamais recopié dans le message : il donne la phrase passe-partout. */
export function phrase(brut) {
  if (/^P[A-Z0-9]{6,8}$/.test(brut ?? "")) return D.ami + brut;
  const code = String(brut ?? "").toLowerCase();
  if (Object.hasOwn(D.phrases, code)) return D.phrases[code];
  const offre = /^src_offre_([a-z0-9]{2,16})$/.exec(code);
  if (offre) return D.offre + offre[1];
  const m = /^src_([a-z]+)_([a-z]+)(?:_(\\d\\d)(\\d\\d))?$/.exec(code);
  const canal = m && (D.statut[m[2]] ?? m[2]);
  if (!m || !Object.hasOwn(D.canaux, canal)) return D.phrases.src_lien_wa;
  const [j, mo] = [Number(m[3] ?? 0), Number(m[4] ?? 0)];
  const quand = j >= 1 && j <= 31 && mo >= 1 && mo <= 12 ? `du ${j > 1 ? j : "1er"} ${D.mois[mo - 1]}` : D.jours.includes(m[1]) ? `de ${m[1]}` : "";
  return D.canaux[canal].replace(" {quand}", quand ? ` ${quand}` : "");
}

/** /wa et /wa/<code> : vers WhatsApp. null pour toute autre adresse. */
export function versWhatsapp(adresse) {
  const url = new URL(adresse), m = /^\\/wa(?:\\/([^/]*))?\\/?$/.exec(url.pathname);
  if (!m) return null;
  // `d` : ce que la personne vient de taper dans la recherche du site. Elle le relit avant d'envoyer, et le bot le lit comme sa demande.
  const demande = (url.searchParams.get("d") ?? "").replace(/[\\p{C}\\s]+/gu, " ").trim().slice(0, 120);
  const texte = D.bonjour + phrase(m[1] || "src_site_wa") + (demande && D.cherche + demande);
  return new Response(null, { status: 302, headers: { Location: `https://wa.me/22962118761?text=${encodeURIComponent(texte)}`, "Cache-Control": "no-store" } });
}
"""


def construire() -> str:
    return CORPS % json.dumps({"bonjour": a.BONJOUR, "offre": a.OFFRE, "ami": a.AMI, "cherche": a.CHERCHE, "statut": a.STATUT, "mois": a.MOIS, "jours": a.SEMAINE,
                               "canaux": a.CANAUX, "phrases": a.PHRASES}, ensure_ascii=False, indent=2)


def main() -> int:
    attendu, nom = construire(), CIBLE.relative_to(RACINE)
    if CIBLE.exists() and CIBLE.read_text(encoding="utf-8") == attendu:
        print(f"✅ {nom} est à jour ({len(a.PHRASES)} boutons, {len(a.CANAUX)} canaux)")
        return 0
    if "--verifier" in sys.argv:
        print(f"❌ {nom} ne correspond plus à api/arrivees.py. Lance : python3 scripts/gen-arrivees.py", file=sys.stderr)
        return 1
    CIBLE.write_text(attendu, encoding="utf-8")
    print(f"✍️  {nom} régénéré")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
