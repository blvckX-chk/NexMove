"""Une offre gardée, et le rappel qui part avant sa date limite.

Constaté le 30/12/2026 : le bouton « Suivre » rangeait une offre sans sa date, donc aucun rappel n'est jamais parti pour elle, et une offre
ouverte depuis le site n'en proposait pas. Le premier concurrent du Bénin prévient 7 jours et 2 jours avant.

Sur WhatsApp et Messenger, Meta n'accepte un message que dans les vingt-quatre heures qui suivent celui de la personne : on ne peut pas y
promettre un rappel. L'agenda du téléphone, lui, sonne quoi qu'il arrive. D'où le lien, donné sur tous les canaux.
"""
import re
from datetime import date, timedelta
from urllib.parse import urlencode

from dates import _date_ecrite, _deadline_days_left
from sources_officielles import plie

PALIERS = (1, 3, 7, 14)                    # jours avant la fin où l'on écrit

_DEMANDE = re.compile(
    r"(?:(?:oui|ok|d'accord|stp|svp)[ ,]+)*"
    r"(?:rappelles?[ -](?:(?:le|la)[ -])?moi(?:[ -](?:le|la|ca))?|(?:tu peux |peux[ -]tu |il faut )?me (?:le |la )?rappeler|(?:(?:mets?|mettre|cree|creer)[ -](?:moi[ -])?)?un rappel|rappel)"
    r"(?: (?:cette|l')\s?(?:offre|annonce|bourse))?(?: avant(?: (?:la |sa )?(?:date(?: limite)?|fin|cloture|deadline))?)?(?:[ ,]+(?:stp|svp|merci|s'il te plait|s'il vous plait))?\W*")


def demande(texte: str) -> bool:
    """« rappelle-moi », « me rappeler avant la fin ». La phrase entière : « rappelle-moi ce que tu sais de moi » parle d'autre chose."""
    return bool(_DEMANDE.fullmatch(plie(texte).replace("’", "'").strip()))


def fin_lue(texte: str, jour: date) -> str:
    """La date qu'une annonce écrit en toutes lettres, au format ISO. "" si elle n'en dit pas, ou si elle est passée."""
    reste = _deadline_days_left(texte, jour)
    return "" if reste is None else (jour + timedelta(days=reste)).isoformat()


def _jour_iso(fin: str) -> date | None:
    try:
        return date.fromisoformat(str(fin or "")[:10])
    except ValueError:
        return None


def palier(fin: str, jour: date) -> int | None:
    """Le rappel dû aujourd'hui pour cette date, ou None."""
    d = _jour_iso(fin)
    reste = (d - jour).days if d else -1
    return next((p for p in PALIERS if 0 <= reste <= p), None)


def agenda(titre: str, fin: str, url: str, jour: date) -> str:
    """Un lien qui ouvre Google Agenda, déjà rempli : trois jours avant la fin, à 8 h, heure du téléphone. "" sans date à venir."""
    d = _jour_iso(fin)
    if not d or d <= jour:
        return ""
    quand = max(jour + timedelta(days=1), d - timedelta(days=3))
    return "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE", "text": f"Postuler avant le {_date_ecrite(d)} : {titre[:90]}",
        "dates": f"{quand:%Y%m%d}T080000/{quand:%Y%m%d}T083000", "details": url})


def gardee(titre: str, fin: str, jour: date, *, joignable: bool, coupe: bool, lien: str = "") -> str:
    """Ce qu'on répond quand la personne garde une offre. On ne promet que ce qu'on pourra faire."""
    debut, d = f"🗂️ *{titre}* est dans ton suivi : /mescandidatures.\n\n", _jour_iso(fin)
    if not d:
        return debut + "Je n'ai pas vu de date limite dans l'annonce, donc je ne peux pas te la rappeler. Regarde sur la page, et postule dès que ton dossier est prêt."
    if d < jour:
        return debut + f"Attention, la date limite est passée depuis le {_date_ecrite(d)}. Vérifie sur la page si l'offre a été prolongée."
    reste = (d - jour).days
    if reste <= 1:
        return debut + f"⏳ C'est {'demain' if reste else 'aujourd’hui'} le dernier jour : envoie ta candidature maintenant."
    if joignable and not coupe:
        dit = f"⏰ Je te le rappelle {'14 jours avant, puis 7, 3, et' if reste > 14 else 'avant la fin, et encore'} la veille."
        return debut + f"⏳ Jusqu'au {_date_ecrite(d)}.\n{dit}" + (f"\n\n📅 Tu peux aussi la mettre dans Google Agenda : {lien}" if lien else "")
    pourquoi = ("Tu as arrêté mes messages automatiques, donc je ne t'écrirai pas avant la date. Pour les remettre : /rappels on." if coupe else
                "Ici, je ne peux t'écrire que dans les 24 heures qui suivent ton dernier message : c'est la règle de cette messagerie. Écris-moi de temps en temps, et je te le redis.")
    return debut + f"⏳ Jusqu'au {_date_ecrite(d)}.\n{pourquoi}" + (
        f"\n\n📅 *Pour ne pas la rater*, mets-la dans l'agenda de ton téléphone. Un appui suffit, et il sonne avant la fin : {lien}" if lien else "")


def rappel(titre: str, fin: str, jour: date, lien: str = "", alerte: str = "") -> str:
    d = _jour_iso(fin)
    reste = (d - jour).days
    combien = "C'est aujourd'hui le dernier jour" if not reste else "Dernier jour demain" if reste == 1 else f"Plus que {reste} jours"
    return (f"⏰ *{combien}*\n🗂️ {titre[:90]}\n📅 Jusqu'au {_date_ecrite(d)}" + (f"\n👉 {lien}" if lien else "")
            + (f"\n⚠️ {alerte}" if alerte else "") + f"\n\nTon CV et ta lettre ne sont pas prêts ? `/postuler {titre[:34].strip()}`\nC'est déjà envoyé ? `/candidature envoyée {titre[:34].strip()}` et je n'en parle plus."
              "\n\n_/stop pour ne plus recevoir de rappels._")
