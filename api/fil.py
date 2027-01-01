"""Ce que le conseiller relit avant de répondre : la conversation, et les offres que la personne a sous les yeux.

Module PUR (aucun réseau, aucun modèle d'IA, aucune base).

POURQUOI (v5.4, 31/12/2026). Le conseiller ne recevait que les quatre derniers messages, coupés à 160 caractères. Il venait d'expliquer
trois voies, on lui demandait « la deuxième, ça dure combien de temps ? », et il ne voyait plus la deuxième. Sur trente-six questions de
suite essayées ce jour-là, il avait de quoi répondre dix-huit fois ; avec ce fil, trente-trois.

LA RÈGLE. La dernière réponse du bot est presque entière, parce que c'est d'elle qu'on parle. Les messages de la personne passent avant
les nôtres : ce qu'elle a dit d'elle il y a dix messages compte plus que notre phrase d'alors. Le tout tient dans un budget : au-delà,
le plus petit modèle gratuit refuse l'appel.
"""
import re
from datetime import date, datetime, timezone

from coordonnees import Masque
from dates import _date_ecrite

BUDGET = 6000                 # caractères, soit environ 1 700 jetons
MESSAGES = 24
_DERNIERE, _ELLE, _NOUS = 1800, 600, 400


def _sans_commandes(historique: list) -> list:
    """Une phrase dite à l'outil n'est pas une préférence : la commande et sa réponse partent ensemble."""
    garde, saute = [], False
    for h in historique:
        if h.get("role") != "assistant":
            saute = str(h.get("content", "")).lstrip().startswith("/")
        elif saute:
            saute = False
            continue
        if not saute:
            garde.append(h)
    return garde


def _quand(iso) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(iso))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _ecart(avant, apres) -> str:
    """« 3 jours plus tard » : sans elle, « demain » dit la semaine dernière est encore demain."""
    a, b = _quand(avant), _quand(apres)
    jours = (b.date() - a.date()).days if a and b else 0
    return "" if jours < 1 else "(le lendemain)" if jours == 1 else f"({jours} jours plus tard)"


def _coupe(texte: str, longueur: int) -> str:
    """Jamais au milieu d'un mot, et on dit qu'on a coupé : un modèle prend sinon une phrase tronquée pour la fin."""
    if len(texte) <= longueur:
        return texte
    return texte[:longueur].rsplit(" ", 1)[0].rstrip(" ,;:") + " […]"


def dialogue(historique: list, nom: str = "", maintenant: str = "", sans_commandes: bool = False, budget: int = BUDGET,
             masque: Masque | None = None) -> str:
    """La conversation, de la plus ancienne ligne qui tient à la plus récente. `nom` n'y figure pas : le site s'y engage, et il ne
    change rien au conseil. Les adresses et les numéros non plus : `masque.rendre` les remet dans la réponse, si elle en parle."""
    lignes = [h for h in (historique or []) if str(h.get("content") or "").strip()]
    if sans_commandes:
        lignes = _sans_commandes(lignes)
    lignes = lignes[-MESSAGES:]
    masque = masque or Masque()
    dites, reste, derniere_vue, apres = [], budget, False, maintenant
    for h in reversed(lignes):
        nous = h.get("role") == "assistant"
        longueur = _ELLE if not nous else _NOUS if derniere_vue else _DERNIERE
        derniere_vue = derniere_vue or nous
        texte = _coupe(re.sub(r"\s+", " ", masque.cacher(h["content"])).strip(), longueur)
        ligne = f"{'Toi' if nous else 'Utilisateur'}: {_sans_nom(texte, nom)}"
        if (saut := _ecart(h.get("ts"), apres)):
            ligne += f"\n{saut}"
        apres = h.get("ts") or apres
        if len(ligne) > reste:
            # Un vieux message à nous peut manquer. Un message d'elle, non : on s'arrête à lui plutôt que de laisser un trou.
            if nous and dites:
                continue
            break
        reste -= len(ligne)
        dites.append(ligne)
    return "\n".join(reversed(dites)) or "(début de conversation)"


def _sans_nom(texte: str, nom: str) -> str:
    """Un nom est parfois un mot courant (« Bon », « Pierre ») : sans majuscule, on le laisse."""
    mots = re.findall(r"[^\W\d_]{3,}", nom or "")
    if not mots:
        return texte
    return re.sub(rf"\b(?:{'|'.join(map(re.escape, mots))})\b", lambda m: m[0] if m[0][0].islower() else "[son nom]", texte, flags=re.I)


def offres_montrees(offres: list, aujourdhui: date) -> list:
    """Une ligne par offre, au numéro que la personne a vu. Les jours sont comptés ici : un modèle se trompe en comptant."""
    lignes = []
    for i, o in enumerate(offres or [], 1):
        nom = str(o.get("nom") or o.get("titre") or "").strip()
        if not nom:
            continue
        fin = _quand(o.get("fin"))
        if not fin:
            quand = "date limite inconnue"
        elif (jours := (fin.date() - aujourdhui).days) < 0:
            quand = f"FERMÉE depuis le {_date_ecrite(fin.date())}"
        else:
            quand = f"ferme le {_date_ecrite(fin.date())} ({'aujourd’hui' if not jours else 'demain' if jours == 1 else f'dans {jours} jours'})"
        lignes.append(" · ".join(x for x in (f"{i}. {nom}", str(o.get("org") or "").strip(), str(o.get("lieu") or "").strip(), quand) if x))
    return lignes
