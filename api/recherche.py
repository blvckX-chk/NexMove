"""Comprendre une recherche : qui cherche, quoi, où, et avec quels mots interroger le web.

Aucun appel réseau, aucun modèle d'IA, aucune session. Interroger le web et la base se fait dans `main.py`.
"""
import os
import re
from datetime import datetime, timezone

import accueil
import catalogue
import pertinence
import routage as rt
import sources_officielles as so
from annonces import _domain


# ─────────────────────────────────────────────────────────────────────────────
# TABLE D'INTENTIONS (source de vérité unique) — routage NL DÉTERMINISTE des commandes
# critiques, pour ne plus dépendre du LLM (passage systématique v3.65). Chaque entrée :
#   name, trigger (re), cmd, takes_target (bool), lead (re à retirer pour extraire la cible), exclude (re)
# Ordre = priorité : le PLUS SPÉCIFIQUE d'abord (simulation avant entretien, chances avant postuler…).
# Les tests (matrice test_nl_intents) verrouillent positifs ET négatifs.
# ─────────────────────────────────────────────────────────────────────────────
# ── Lexique des métiers et domaines ──────────────────────────────────────────────────────
# Né d'une régression, le 12/12/2026. Pour router « travail de sécurité » et « poste de
# magasinier », j'avais accepté la forme « <mot ambigu> de <quelque chose> ». Un test écrit
# bien avant l'a refusée sur-le-champ : « poste de télé » partait en recherche d'emploi.
# Le discriminant n'est pas grammatical, il est SÉMANTIQUE — « sécurité » est un domaine,
# « télé » est un objet. D'où cette liste, volontairement large sur les filières manuelles,
# agricoles, sanitaires et administratives : c'est là que sont la plupart des gens, et le
# produit était jusqu'ici beaucoup trop centré sur les métiers de bureau et l'informatique.
#
# Elle ne décide jamais seule : elle sert à CONFIRMER une tournure déjà ambiguë. Un domaine
# absent de la liste ne bloque rien — la phrase est simplement traitée comme avant.
_METIERS_ET_DOMAINES = frozenset("""
sante santé soin soins infirmier infirmiere infirmière aide-soignant aide-soignante soignant
medecin médecin pharmacie pharmacien laborantin laboratoire sage-femme sagefemme kine
kinesitherapeute dentaire dentiste ambulancier hopital hôpital clinique secourisme
droit juridique juriste avocat notaire huissier greffe justice contentieux fiscalite fiscalité
comptabilite comptabilité comptable gestion finance financier audit paie fiscal tresorerie
banque bancaire microfinance assurance credit crédit guichet caisse caissier caissiere
btp batiment bâtiment maconnerie maçonnerie macon maçon coffrage ferraillage carrelage carreleur
peinture plomberie plombier electricite électricité electricien électricien menuiserie
menuisier soudure soudeur metallerie serrurerie charpente couverture topographie geometre
géomètre genie génie travaux chantier conducteur
mecanique mécanique mecanicien mécanicien automobile moto tolerie tôlerie carrosserie
frigoriste climatisation froid maintenance industriel industrielle usinage chaudronnerie
agriculture agricole agriculteur agricultrice agronomie agronome elevage élevage eleveur éleveur
eleveuse éleveuse volaille aviculture aviculteur pisciculture piscicultrice
peche pêche pecheur pêcheur pecheuse pêcheuse maraicher maraîcher maraichere maraîchère
maraichage maraîchage semence irrigation agroalimentaire agro transformation
veterinaire vétérinaire foresterie environnement assainissement eau
logistique transport transporteur transporteuse chauffeur chauffeuse conduite magasinier
magasiniere magasinière magasinage stock entrepot entrepôt
approvisionnement achat achats douane transit dedouanement dédouanement fret manutention
commerce vente vendeur vendeuse commercial marchandisage caisse boutique distribution
marketing communication publicite publicité relation clientele clientèle
hotellerie hôtellerie restauration restaurateur restauratrice cuisine cuisinier cuisiniere
cuisinière patisserie pâtisserie patissier pâtissier patissiere pâtissière boulangerie
boulanger boulangere boulangère
serveur serveuse reception réception tourisme guide evenementiel événementiel traiteur
couture couturier couturiere couturière mode stylisme styliste modelisme
broderie brodeur brodeuse textile tissage tisserand teinture teinturier teinturiere
teinturière maroquinerie maroquinier
coiffure coiffeur coiffeuse esthetique esthétique beaute beauté cosmetique cosmétique
manucure barbier
securite sécurité surveillance gardiennage protection incendie
enseignement education éducation enseignant professeur instituteur pedagogie pédagogie
formation alphabetisation alphabétisation animation
social humanitaire travailleur assistant psychologie psychologue sociologie
administration secretariat secrétariat secretaire secrétaire bureautique archivage
ressources humaines rh recrutement administratif
journalisme presse redaction rédaction medias médias audiovisuel montage photographie
photographe graphisme design imprimerie serigraphie sérigraphie
art artisanat musique danse theatre théâtre culture sport coaching
energie énergie solaire petrole pétrole mines mine geologie géologie
telecom télécom reseau réseau electronique électronique
""".split())

# ── « Ailleurs » ne veut pas dire « la France » ──────────────────────────────────────────
# Trouvé le 13/12/2026 en relisant ce qu'on DIT au modèle, commande par commande — ce
# qu'aucun outil d'analyse ne regarde. Trois commandes supposaient en dur que la personne
# est ÉTUDIANTE et qu'elle part en FRANCE :
#   · /logement : ville par défaut « France », requête contenant CROUS, résidence
#     universitaire et garant Visale — trois dispositifs français réservés aux étudiants ;
#   · /budget : ville par défaut « France », budget demandé EN EUROS, et rappel des
#     « ressources à justifier pour le visa/Campus France » ;
#   · /dossier : invite « conseiller en candidatures internationales (Campus France) ».
# Quelqu'un qui déménage à Cotonou pour un poste de magasinier recevait donc des conseils
# sur le CROUS et un budget en euros. C'est la même faute que l'invite de /formations qui
# nommait Coursera : le modèle suivait la consigne, la consigne était fausse.
_ZONE_FCFA = ("benin", "togo", "niger", "burkina", "mali", "senegal", "ivoire", "cotonou",
              "porto-novo", "parakou", "abidjan", "dakar", "lome", "ouagadougou", "bamako",
              "niamey", "guinee-bissau", "bissau")
_ZONE_CAD = ("canada", "quebec", "montreal", "toronto", "ottawa")
_ZONE_EURO = ("france", "belgique", "allemagne", "espagne", "italie", "portugal", "irlande",
              "pays-bas", "autriche", "grece", "finlande", "paris", "lyon", "marseille",
              "toulouse", "bruxelles", "berlin", "madrid")


def _is_travail(objectif) -> bool:
    return any(k in str(objectif or "").lower() for k in ("travail", "emploi", "job", "poste", "stage"))


# Indices d'une cible de mobilité internationale (=> nationalité/passeport + certifs pertinents).
_INTL_HINTS = ("france", "canada", "belg", "allemag", "suisse", "luxembourg", "pays-bas",
               "europe", "usa", "état-unis", "etats-unis", "états unis", "etats unis",
               "royaume", " uk", "angleterre", "étrang", "etrang", "international", "monde",
               "ailleurs", "expat", "dubai", "émirat", "emirat", "qatar", "maroc", "tunisie",
               "algér", "alger", "afrique du sud", "sénégal", "senegal", "côte d'ivoire",
               "cote d'ivoire", "abidjan", "portugal", "espagne", "italie", "chine", "japon",
               "australie", "turquie", "russie", "inde")


def _vise_international(prefs: dict) -> bool:
    """L'utilisateur vise-t-il (aussi) l'étranger ? Si les pays ne sont pas encore connus,
    on renvoie True (on ne prive pas l'utilisateur d'une question tant qu'on ne sait pas)."""
    pays = str(prefs.get("pays_cibles", "")).lower().strip()
    if not pays:
        return True
    if any(k in pays for k in ("tous", "peu importe", "partout", "n'importe", "monde")):
        return True
    return any(h in pays for h in _INTL_HINTS)


_REMOTE_KW = ("télétravail", "teletravail", "télé-travail", "remote", "à distance", "a distance",
              "en ligne", "freelance", "free-lance", "free lance", "distanciel", "en remote",
              "home office", "nomade")


def _is_remote_profil(prefs: dict, cible: str = "") -> bool:
    """Variante sans session (pour run_osint) : télétravail détecté depuis les préférences + la cible."""
    blob = " ".join([str(prefs.get("objectif", "")), str(prefs.get("mots_cles", "")),
                     str(prefs.get("type_emploi", "")), str(prefs.get("pays_cibles", "")),
                     str(cible or "")]).lower()
    return any(k in blob for k in _REMOTE_KW)


# Indicatif téléphonique -> pays : le numéro WhatsApp révèle où vit la personne, sans rien lui
# demander. Tiré du registre depuis le 23/12/2026 (l'ancienne table rangeait la Guinée-Bissau
# en Guinée et la RD Congo au Congo). « 1 » est partagé par toute l'Amérique du Nord : on garde
# le Canada, première destination de notre public, et on le sait approximatif.
_PHONE_CC = {**{p["indicatif"]: p["nom"] for p in so.PAYS.values() if p["indicatif"]}, "1": "Canada"}

def _pays_from_phone(number: str) -> str:
    """Déduit le pays à partir d'un numéro international (ex. WhatsApp 22962… -> Bénin), ou de
    l'identifiant que WhatsApp donne quand le numéro est caché (« BJ.1349… »)."""
    if m := re.match(r"([A-Z]{2})\.", str(number or "")):
        return so.nom_pays(m[1].lower())
    d = re.sub(r"\D", "", str(number or ""))
    if d.startswith("00"):
        d = d[2:]
    for ln in (3, 2, 1):
        if len(d) > ln and d[:ln] in _PHONE_CC:
            return _PHONE_CC[d[:ln]]
    return ""

def _pays_from_nat(nat: str) -> str:
    """« béninoise », « je suis togolais » -> nom du pays, "" si illisible."""
    return so.nom_pays(so.iso_nationalite(nat))


def _residence(profil: dict, user_id: str = "", channel: str = "") -> str:
    """Code ISO du pays où la personne VIT, "" si rien ne le dit.

    Du plus sûr au moins sûr : l'indicatif de son numéro, l'adresse de son CV, le téléphone de
    son CV. La nationalité n'y est pas : un Camerounais de Dakar cherche d'abord à Dakar.
    """
    ident = (profil or {}).get("identite") or {}
    ident = ident if isinstance(ident, dict) else {}
    # L'identifiant Messenger est un numéro interne de Facebook, pas un téléphone : lu comme un
    # indicatif, il plaçait la personne en Inde ou au Congo, et triait ses bourses là-dessus.
    vit = so.iso_du_nom(_pays_from_phone(user_id)) if channel == "whatsapp" else ""
    if not vit:
        vit = (so.pays_dans(str(ident.get("localisation") or ""), phrase=False) or [""])[0]
    tel = str(ident.get("telephone") or "").strip()
    if not vit and tel.startswith(("+", "00")):          # sans indicatif, un numéro ne dit rien
        vit = so.iso_du_nom(_pays_from_phone(tel))
    return vit


def _candidat(profil: dict, user_id: str = "", channel: str = "", demande: str = "") -> dict:
    """Ce que le profil PROUVE, sous la forme que les règles d'accès attendent.

    Un champ absent reste absent : les règles s'abstiennent au lieu de supposer. Jusqu'à la
    v4.65, une personne qui n'avait rien dit était comptée béninoise : une Haïtienne sur
    Telegram perdait les bourses ouvertes à Haïti et recevait celles réservées au Bénin.
    """
    prefs = (profil or {}).get("preferences") or {}
    vit = _residence(profil, user_id, channel)
    iso = so.iso_nationalite(prefs.get("nationalite") or "") or vit
    niveau = so.plie(prefs.get("niveau") or "")
    diplomes = " ".join(str(f.get("diplome") or "") for f in (profil or {}).get("formation") or []
                        if isinstance(f, dict))
    return {"iso": iso, "residence": vit or iso,
            "niveaux": so.niveaux_vises(f"{diplomes} {niveau}", demande),
            "annees_max": 2 if "debut" in niveau else 7 if "intermed" in niveau else None}


def _langues_du_profil(profil: dict) -> set:
    prefs = (profil or {}).get("preferences") or {}
    langues = ((profil or {}).get("identite") or {}).get("langues") or ""
    return pertinence.langues_lues(prefs.get("langues_opportunite") or "", str(langues))


# Portails d'emploi LOCAUX réels (vérifiés) par pays · pour ancrer la veille locale sans flux RSS.
# Complétable via env LOCAL_SOURCES_EXTRA_<PAYS> (ex. LOCAL_SOURCES_EXTRA_BENIN=site1.com,site2.com).
LOCAL_JOB_SOURCES = {
    "Bénin": ["emploibenin.com", "jobbenin.com", "offresdemplois.bj", "talentsplusafrique.com",
              "afriqueemplois.com/bj", "goafricaonline.com/bj/emploi", "bj.coinafrique.com",
              "emploibougebenin.com", "emploi.bsmgroupe.com", "setondji.org", "cadreannonces.com",
              "matchworks.app", "beninformations.bj", "optioncarriere.bj", "jobartis.com",
              "emploi-pipeline.gouv.bj", "gouv.bj (offres publiques)"],
    "Côte d'Ivoire": ["emploi.ci", "educarriere.ci", "emploi.educarriere.ci", "novojob.com",
                      "novajobs.ci", "toumodi-jobs.com", "goafricaonline.com/ci/emploi"],
    "Sénégal": ["emploisenegal.com", "novojob.com", "senjob.com", "emploi.educarriere.sn",
                "emploi.gouv.sn", "goafricaonline.com/sn/emploi"],
    "Togo": ["emploitogo.info", "togocarriere.com"],
    "Burkina Faso": ["emploiburkina.com", "burkinajob.com"],
    "Cameroun": ["minajobs.net", "emploicamer.net", "jobinfocamer.com", "emploi.cm",
                 "jobinfocameroun.com", "recrutement.cameroun247.com"],
    "Mali": ["malipages.com", "novojob.com"],
    "Niger": ["nigeremploi.com"],
    # Voisins (diaspora / mobilité régionale)
    "Ghana": ["jobberman.com.gh", "ghanajob.com"],
    "Nigéria": ["jobberman.com", "myjobmag.com", "hotnigerianjobs.com"],
}
# Sources régionales / panafricaines + grandes plateformes (servent tous les pays d'Afrique de l'Ouest).
_REGIONAL_JOB_SOURCES = ["Jooble (fr.jooble.org)", "Novojob", "Talent2Africa", "AfricaWork",
                         "ReliefWeb (ONG/humanitaire)", "emploihumanitaire.org", "humanitairehub.com",
                         "pageshumanitaires.com", "Emploi.org", "goafricaonline.com",
                         "Indeed (fr.indeed.com)", "LinkedIn (linkedin.com/jobs)", "Jobberman", "Glassdoor"]

# Portails d'OPPORTUNITÉS / BOURSES panafricains & francophones (agrégateurs réels, ciblés via site:).
# Comblent l'angle mort des bourses LOCALES (au-delà de Campus France / DAAD / Erasmus).
_AFRICA_OPP_SITES = ["greatyop.com", "opportunitiesforafricans.com", "opportunitiesforyouths.com",
                     "opportunitydesk.org", "afterschoolafrica.com", "youthop.com", "heysuccess.com",
                     "campusbourses.campusfrance.org", "leboursier.net", "scholarshipsforafricans.com",
                     "bourses-etudes-africains.info", "opportunitiescircle.com", "fundsforngos.org",
                     "2ie-edu.org", "mladiinfo.eu", "campusfrance.org"]
_AFRICA_OPP_LABELS = ["GreatYop", "Opportunities For Africans", "Opportunity Desk",
                      "After School Africa", "Youth Opportunities", "CampusBourses (Campus France)",
                      "Le Boursier", "Scholarships For Africans"]

_ACCENTS = str.maketrans("àâäéèêëïîôöùûüçÀÂÄÉÈÊËÏÎÔÖÙÛÜÇ", "aaaeeeeiioouuucAAAEEEEIIOOUUUC")

def _env_key(pays: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", str(pays or "").translate(_ACCENTS)).upper()

def _sites_locaux(pays: str) -> list:
    """Sites d'emploi d'un pays : la table vérifiée à la main, sinon ses portails d'État et les
    sites du catalogue qui le servent. Dix pays avaient une réponse ; tous les autres, aucune."""
    if pays in LOCAL_JOB_SOURCES:
        return list(LOCAL_JOB_SOURCES[pays])
    iso = so.iso_du_nom(pays)
    if not iso:
        return []
    urls = [s["url"] for s in catalogue.SOURCE_CATALOG if s.get("pays") == iso and s["type"] == "emploi"] \
        + [p["url"] for p in so.portails(iso, "emploi")]
    return list(dict.fromkeys(_domain(u) for u in urls))


def _local_sources_txt(pays: str) -> str:
    """Snippet de prompt : liste des portails locaux réels à privilégier pour la veille locale."""
    locales = _sites_locaux(pays)
    extra = os.getenv("LOCAL_SOURCES_EXTRA_" + _env_key(pays), "")
    locales += [s.strip() for s in extra.split(",") if s.strip()]
    src = locales + _REGIONAL_JOB_SOURCES
    if not src:
        return ""
    return ("PORTAILS LOCAUX RÉELS à privilégier (cite des offres concrètes issues de ces sources quand "
            "c'est pertinent, avec le lien du portail) : " + ", ".join(src) + ".\n")


# Portails RÉELS, utilisés UNIQUEMENT en repli quand la recherche ne rend rien.
# Objectif : ne jamais inventer d'opportunité, orienter vers une source officielle.
# Depuis le 23/12/2026 ils dépendent du PAYS demandé. Avant, « bourse en Turquie » et « bourse au
# Japon » recevaient la même liste (France, Allemagne, Royaume-Uni), et la liste des emplois,
# annoncée « officielle », se composait de LinkedIn, Indeed et Jobberman.
def _portail(p: dict, typ: str) -> dict:
    return {"titre": p["titre"], "url": p["url"], "type": typ, "organisation": _domain(p["url"]),
            "confiance": "officiel", "score_composite": 0, "_portail": True,
            "raison": "Portail officiel à consulter directement."}


_REAL_SCHOLARSHIP_PORTALS = [
    *[_portail(p, "bourse") for p in reversed(so.portails("fr", "etudes"))],
    {**_portail({"titre": "Erasmus Mundus · masters conjoints (bourse complète)",
                 "url": "https://www.eacea.ec.europa.eu/scholarships/erasmus-mundus-catalogue_en"}, "bourse")},
    *[_portail(p, "bourse") for i in ("de", "ca") for p in so.portails(i, "etudes")],
]
_REAL_JOB_PORTALS = [
    _portail({"titre": "ReliefWeb Jobs (ONG et humanitaire, ONU)", "url": "https://reliefweb.int/jobs"}, "emploi"),
    *[_portail(o, "emploi") for o in so.ORGANISMES if o["besoin"] == "emploi"],
]


def _portails_de_repli(bourse: bool, vises: list, residence: str, limite: int = 6) -> list:
    """Portails du pays demandé, puis du pays où la personne vit, puis les généraux."""
    besoin, typ = ("etudes", "bourse") if bourse else ("emploi", "emploi")
    out = []
    for iso in list(vises)[:3] + ([residence] if residence and residence not in vises else []):
        out += [_portail(p, typ) for p in so.portails(iso, besoin)[:3]]
    if bourse:
        out += [_portail(o, typ) for o in so.ORGANISMES if o["besoin"] == "etudes"][:0 if vises else 2]
    vus, uniques = set(), []
    for p in out + (_REAL_SCHOLARSHIP_PORTALS if bourse else _REAL_JOB_PORTALS):
        if p["url"] not in vus:
            vus.add(p["url"]); uniques.append(p)
    return [dict(p) for p in uniques[:limite]]

# Nombre de requêtes web PARALLÈLES par tier (free 2, premium 3, pro 4, vip 5, admin = max).
_TIER_QUERIES = {"free": 2, "premium": 3, "pro": 4, "vip": 5, "admin": 8}
_TIER_CONC = {"free": 2, "premium": 3, "pro": 4, "vip": 6, "admin": 8}

# ══════════════════════════════════════════════════════════════════════════════════════════
# CE QUE LA PERSONNE DEMANDE DOIT PILOTER LA RECHERCHE · posé le 16/12/2026
#
# Défaut constaté en production, sur un vrai besoin. Le Propriétaire a écrit :
#   « J'ai quelqu'un qui a des notions en DEVOPS qui quitte Lomé pour s'installer à Cotonou,
#     quelles opportunités il peut avoir actuellement ? »
# Le bot a renvoyé une page d'accueil de job board, une offre de dessinateur BIM, et la
# « page 2 sur 117 » d'un site de bourses — notées 81, 76 et 73 sur 100.
#
# La cause, reproduite : `_profil_search_terms` ne lisait QUE le profil enregistré. La phrase
# tapée servait au pays, au type et au télétravail — jamais au SUJET. Profil vide, le domaine
# tombait sur la chaîne littérale « opportunités », et la requête envoyée au web était :
#       « opportunités Bénin 2026 candidature »
# Les trois résultats sont exactement ce que cette requête retourne. Le mot « devops » n'a
# jamais été cherché. Le bot l'a d'ailleurs reconnu quand on l'a interrogé — mais APRÈS, et
# seulement parce qu'on lui a demandé.
#
# Ce qu'on en retient, et qui dépasse ce cas : quand quelqu'un prend la peine d'écrire ce
# qu'il veut, c'est CE QU'IL ÉCRIT qui compte, pas ce qu'on sait déjà de lui. Un profil
# enregistré décrit son passé ; sa phrase décrit son besoin d'aujourd'hui — et parfois le
# besoin de quelqu'un d'autre.
# ══════════════════════════════════════════════════════════════════════════════════════════

# Mots qui ENCADRENT une demande sans jamais la décrire : on les retire avant de chercher le
# sujet. Liste bâtie sur des phrases réelles, pas sur une intuition de grammaire.
_CADRE_DEMANDE = frozenset("""
quel quels quelle quelles quoi comment pourquoi combien ou est-ce esce
j ai jai nous on tu te toi il elle lui ils elles se me moi mon ma mes son sa ses leur leurs
ton ta tes notre nos votre vos ce cet cette ces un une des du de la le les d l au aux
quelquun quelque personne gens ami amie amis copain copine frere soeur cousin cousine
collegue connaissance voisin fils fille femme mari epoux epouse parent parents
notion notions connaissance connaissances niveau base bases peu bases rudiments
avoir eu peut peux peuvent veut veux veulent souhaite souhaites cherche cherches cherchent
chercher trouver trouve besoin aimerait aimerais voudrais voudrait doit dois
quitte quitter part partir partent installe installer installant deplace demenage
vient venir arrive arriver reste rester vit habite habiter aller travailler travaille bosser vivre
montre montrer envoie envoyer donne donner prends prendre dire dit dis vite rapidement urgent urgence asap
recrute recruter ans age mois jour jours semaine chaque quand nouvelle nouvelles nouveau nouveaux autres rien
looking for the and with from want need job please am
est sont etre etait suis es sommes etes fait faire fais font
actuellement maintenant aujourdhui bientot moment present deja encore toujours
opportunite opportunites offre offres emploi emplois job jobs poste postes travail boulot
formation formations bourse bourses stage stages concours alternance apprentissage
possibilite possibilites chose choses truc trucs
pour avec sans dans sur sous vers chez par en et ou mais donc or ni car que qui dont si
plus moins tres bien mal bon bonne grand petit autre autres meme
merci stp svp salut bonjour bonsoir coucou hello
""".split())

# Les lieux sont traités par la logique « pays » : ils ne doivent pas devenir le SUJET.
_LIEUX_CONNUS = frozenset(list(_ZONE_FCFA) + list(_ZONE_CAD) + list(_ZONE_EURO))


def _sujet_de_la_demande(texte: str) -> tuple:
    """Extrait (domaine, mots-clés) de la PHRASE tapée. Rend ('', []) si elle ne dit rien.

    Règle : on retire l'encadrement (qui parle, pour qui, quand, où) et il reste le sujet.
    Un métier connu l'emporte comme domaine ; sinon c'est le premier mot porteur restant.

    Conservateur par construction : quand rien de sûr ne reste, on rend ('', []) et l'appelant
    retombe sur le profil. On ne remplace jamais une information par une devinette.
    """
    brut = str(texte or "")
    if not brut.strip():
        return "", []
    mots = []
    for m in re.split(r"[^0-9A-Za-zÀ-ÿ+#'\-]+", so.retire_lieux(brut)):
        # Élision : « j'ai » -> « ai », « s'installer » -> « installer », « qu'il » -> « il ».
        # Sans ça, « J'ai » survivait en un seul mot, échappait à la liste d'encadrement, et
        # devenait le SUJET de la recherche. Constaté en mesurant, le 16/12/2026.
        m = re.sub(r"^(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu|quoiqu)'", "", m, flags=re.I)
        m = m.strip("'-")
        if len(m) < 3:
            continue
        plie = rt._plie(m)
        # « quelqu'un » n'est pas une élision (« qu' » n'est pas en tête) : il traverse le
        # découpage entier. On compare donc sans apostrophe, la liste étant écrite ainsi.
        plie_cmp = plie.replace("'", "")
        if not plie or plie_cmp in _CADRE_DEMANDE or plie_cmp in _LIEUX_CONNUS:
            continue
        if plie.isdigit():
            continue
        if plie_cmp not in [rt._plie(x).replace("'", "") for x in mots]:
            mots.append(m)
    # L'expression entière d'abord : « sage femme » se cherchait « sage » et ramenait un logiciel de
    # comptabilité, « public health » se cherchait « public » (conversations rejouées, 24/12/2026).
    dits = [x.strip() for x in accueil.lire(brut).get("domaine", "").split(",") if x.strip()]
    if dits:
        deja = " ".join(rt._plie(d) for d in dits)
        return dits[0], (dits + [m for m in mots if rt._plie(m) not in deja])[:6]
    if not mots:
        return "", []
    # Un métier reconnu passe devant : c'est le mot qui décrit le mieux ce qu'on cherche.
    metier = next((m for m in mots if rt._plie(m) in _METIERS_ET_DOMAINES), "")
    domaine = metier or mots[0]
    # Le domaine en tête, puis le reste : la requête la plus utile commence par le sujet.
    kws = [domaine] + [m for m in mots if m != domaine]
    return domaine, kws[:6]


def _profil_search_terms(profil: dict, demande: str = "") -> dict:
    """Dérive les termes de recherche. La PHRASE TAPÉE l'emporte sur le profil enregistré.

    Pourquoi dans cet ordre : le profil décrit le passé de la personne, sa phrase décrit son
    besoin d'aujourd'hui — et parfois celui de quelqu'un d'autre (« j'ai un ami qui… »). Quand
    elle a pris la peine d'écrire ce qu'elle veut, chercher autre chose est une faute.
    Voir le bloc au-dessus : le 16/12/2026, « devops » n'est jamais entré dans la recherche.
    """
    _dom_dem, _kw_dem = _sujet_de_la_demande(demande)
    if _dom_dem:
        return {"domaine": _dom_dem, "keywords": _kw_dem, "mots_list": _kw_dem,
                "_source": "demande"}
    prefs = (profil.get("preferences") or {})
    mots = prefs.get("mots_cles") or ""
    mots_list = [m.strip() for m in re.split(r"[,/;]| et ", mots) if m.strip()] \
        if mots and mots.lower() not in ("tous", "aucun", "aucune", "-", "") else []
    exp = profil.get("experience") or []
    last_poste = (exp[0].get("poste", "") if exp and isinstance(exp[0], dict) else "")
    comp = (profil.get("competences", {}).get("techniques", []) +
            profil.get("competences", {}).get("securite", []))[:6]
    form_dom = next((f.get("domaine", "") for f in (profil.get("formation") or []) if f.get("domaine")), "")
    # Priorité : mots-clés visés > dernier poste > domaine de formation > résumé.
    domaine = (mots_list[0] if mots_list else "") or last_poste or form_dom \
        or (str(profil.get("resume_profil", ""))[:50]) or "opportunités"
    # RECONVERSION CONFIRMÉE (la personne a répondu à la question d'orientation) : on NE rajoute PAS
    # les compétences/poste de l'ancien domaine — sinon on ressort des offres du passé (ex. profil dev
    # qui vise la finance → pas d'offres de développeur). On se fie au flag EXPLICITE, pas à une
    # heuristique de tokens (qui confondrait un simple écart de vocabulaire avec une reconversion).
    reconv = bool(mots_list) and bool((profil.get("profil_plus") or {}).get("reconversion_active"))
    if reconv:
        kw = list(dict.fromkeys([m for m in mots_list if m.strip()]))[:6]
    else:
        kw = []
        for x in (mots_list + [last_poste, form_dom] + list(comp)):
            x = (x or "").strip()
            if x and x.lower() not in [k.lower() for k in kw]:
                kw.append(x)
    return {"domaine": domaine, "keywords": kw[:6], "mots_list": mots_list,
            "_source": "profil"}

def _build_osint_queries(terms: dict, objectif: str, type_mot: str, zone: str,
                         local_pays: str, type_emploi: str, veut_local: bool, remote: bool = False,
                         officiels: list | None = None) -> list:
    """Construit une liste ORDONNÉE de requêtes complémentaires (angles différents).
    Les comptes gratuits en prennent les 2 premières (les plus utiles), les premium plus."""
    domaine = terms["domaine"]; kws = terms["keywords"]; year = datetime.now(timezone.utc).year
    z = zone or ""
    Q = []
    if remote:
        # Télétravail : SANS pays, sur les job boards remote + freelance (portée mondiale).
        Q.append(f"{domaine} emploi télétravail OR remote OR freelance à distance {year}")
        Q.append(f"remote {domaine} jobs site:remoteok.com OR site:remotive.com OR site:weworkremotely.com "
                 f"OR site:jobicy.com OR site:remote.co OR site:wellfound.com")
        Q.append(f"{domaine} freelance mission à distance site:upwork.com OR site:malt.fr OR site:freelancer.com")
        if len(kws) > 1:
            Q.append(f"{kws[1]} remote OR télétravail {year}")
        Q.append(f"{domaine} emploi francophone télétravail OR remote {year}")
        if len(kws) > 2:
            Q.append(f"{kws[2]} remote freelance")
        seen = set(); out = []
        for q in Q:
            q = re.sub(r"\s+", " ", q).strip()
            if q and q.lower() not in seen:
                seen.add(q.lower()); out.append(q)
        return out
    Q.append(f"{type_mot} {domaine} {type_emploi} {z} {year} candidature")
    _is_job = (type_mot == "emploi" or objectif in ("travailler", "tous", "tout", ""))
    if _is_job:
        # LinkedIn est mal indexé par les moteurs (anti-robots) : beaucoup d'offres n'y sont pas
        # récupérables. On combine LinkedIn avec des AGRÉGATEURS bien indexés qui re-listent les mêmes
        # annonces (Jooble, Indeed, Glassdoor, goafricaonline) → couverture nettement plus large.
        # Placée AVANT la requête locale pour que les comptes gratuits (2 requêtes) en bénéficient.
        Q.append(f"{domaine} {z} {type_emploi} emploi recrutement "
                 f"site:linkedin.com/jobs OR site:fr.indeed.com OR site:fr.jooble.org "
                 f"OR site:glassdoor.com OR site:goafricaonline.com")
    if officiels:
        # Les portails d'État du pays demandé. Pour une bourse, tout de suite : c'est là qu'elle
        # se publie. Pour un emploi, après les agrégateurs, qui indexent bien mieux les postes.
        _off = f"{'scholarship OR bourse' if not _is_job else 'emploi OR job'} {domaine} {z} " + \
               " OR ".join(f"site:{d}" for d in officiels[:4])
        Q.insert(len(Q) if _is_job else 1, _off)
    if veut_local and local_pays:
        locs = " OR ".join(p.split()[0] for p in _sites_locaux(local_pays)[:3])
        Q.append(f"{type_mot} {domaine} {local_pays} {locs}")
    if type_mot != "emploi" or objectif in ("tous", "tout", ""):
        Q.append(f"bourse {domaine} {z} site:campusfrance.org OR DAAD OR Erasmus Mundus OR Chevening")
        # Portails d'opportunités panafricains (comble les bourses/opportunités LOCALES).
        _sites = " OR ".join(f"site:{s}" for s in _AFRICA_OPP_SITES[:7])
        Q.append(f"bourse OR opportunité OR fellowship {domaine} Afrique {year} {_sites}")
    if _is_job:
        # Angle ONG / développement / ONU — très présent au Bénin et en Afrique de l'Ouest,
        # sur des agrégateurs BIEN indexés (contrairement à LinkedIn).
        Q.append(f"{domaine} {z} emploi OR stage site:reliefweb.int OR site:unjobs.org "
                 f"OR site:devex.com OR site:impactpool.org OR site:ngojobsonline.com")
    if len(kws) > 1:
        Q.append(f"{type_mot} {kws[1]} {z} {year}")
    Q.append(f"{domaine} {type_mot} télétravail OR remote OR international {year}")
    if len(kws) > 2:
        Q.append(f"{type_mot} {kws[2]} {z}")
    if type_mot == "emploi":
        Q.append(f"stage OR alternance {domaine} {z} {year}")
    seen = set(); out = []
    for q in Q:
        q = re.sub(r"\s+", " ", q).strip()
        if q and q.lower() not in seen:
            seen.add(q.lower()); out.append(q)
    return out


# Ce qu'on sert à qui demande… Filtré AVANT la coupe, dans la base (23/12/2026) : après, les
# dix places pouvaient partir au mauvais type et la personne ne recevait rien.
# SÉPARATION DU 19/12/2026 : « ong » est un emploi (un poste dans une ONG). « financement »
# (subvention de PROJET) et « benevolat » n'en sont pas, et ne sont pas non plus des bourses
# d'ÉTUDES : quelqu'un qui demandait un emploi recevait des appels à projets.
_TYPES_PAR_BESOIN = {
    "formation": ("formation",),
    "emploi": ("emploi", "stage", "ong", "both"),
    "bourse": ("bourse", "fellowship", "both"),
    "financement": ("financement", "fellowship", "concours"),
}


_FORME_FORMATION = re.compile(
    r"\b(?:gratuit\w*|payant\w*|sans\s+payer|pas\s+ch[eè]re?s?|free|en\s+ligne|online|[aà]\s+distance|moocs?|"
    r"certifi\w+|formations?|cours|apprendre|courtes?|rapides?)\b", re.I)


def _sujets_formation(domaine: str) -> list:
    """Le métier seul, sans la forme du cours ni le lieu : « gratuite en hacking » donne « hacking »,
    « soudure à Cotonou » donne « soudure ».

    Gardé, « gratuite » ramènerait tout résumé qui dit « gratuit ». Gardé, « Cotonou » faisait
    passer la demande pour un lieu, et le pool rendait n'importe quoi. Rien d'utile : liste vide.
    """
    out = []
    for b in re.split(r"[,;/·\n]+", domaine or ""):
        b = re.sub(r"\s+", " ", _FORME_FORMATION.sub(" ", b)).strip()
        tete, *suite = re.split(r"\s+(?=(?:à|a|au|aux|en|dans)\s)", b)
        b = " ".join([tete, *(x for x in suite if not so.pays_dans(x))])
        b = re.sub(r"^(?:(?:en|de|du|des|la|le|les|à|au|sur|pour)\s+|[ld]['’])+", "", b, flags=re.I).strip()
        if pertinence.termes([b]):
            out.append(b)
    return out


def _faits_officiels(s: dict, iso: str) -> str:
    """Ce que la source affirme, pour le sélecteur : des faits, pas une impression."""
    bouts = []
    if s.get("officiel"):
        bouts.append(f"OFFICIEL {s.get('organisme') or ''}".strip())
    if s.get("pays"):
        bouts.append(f"lieu {so.nom_pays(s['pays'])}")
    if s.get("deadline_iso"):
        bouts.append(f"clôture {s['deadline_iso']}")
    if iso and iso in str(s.get("eligibles") or "").split(","):
        bouts.append("nationalité du candidat admise")
    return f" [{' · '.join(bouts)}]" if bouts else ""


def _fenetre(grounded: list, taille: int, reserve: int = 4) -> list:
    """Les `taille` premiers, avec au moins `reserve` annonces du pool si elles existent.

    Le web rend seize résultats et passe devant : sans places réservées, l'annonce datée et
    vérifiée du pool n'arrivait jamais devant le sélecteur.
    """
    tete, reste = grounded[:taille], [s for s in grounded[taille:] if s.get("_feed")]
    manque = min(reserve - sum(1 for s in tete if s.get("_feed")), len(reste))
    if manque <= 0:
        return tete
    web = [s for s in tete if not s.get("_feed")]
    sortent = {id(s) for s in web[-manque:]}
    return [s for s in tete if id(s) not in sortent] + reste[:len(sortent)]
