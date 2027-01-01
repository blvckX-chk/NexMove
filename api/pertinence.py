"""Classer le pool d'offres pour UNE personne : vocabulaire, adéquation, accès, diversité.

Module PUR (aucun réseau, aucun LLM, aucune base) : db.py lui donne les offres, il rend les
meilleures dans l'ordre.

POURQUOI, mesuré le 23/12/2026. L'ancien classement regardait les 80 dernières offres reçues
et comptait des sous-chaînes. Trois conséquences :
  · une seule collecte un peu grosse (l'ONU publie 513 postes d'un coup) chassait tout le reste
    de la fenêtre : les bourses devenaient introuvables jusqu'au lendemain ;
  · les profils sont en français et les organismes publient en anglais : « infirmière » ne
    trouvait jamais « Nurse » ;
  · « pas pour toi » (nationalité, niveau, poste interne) n'intervenait qu'APRÈS la coupe à
    dix, donc une offre fermée prenait la place d'une offre ouverte.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from urllib.parse import urlparse

import sources_officielles as so

plie = so.plie

# ── Vocabulaire ─────────────────────────────────────────────────────────────────────────────
# Une ligne = un métier. À gauche de « | », le métier lui-même (français et anglais) ; à droite,
# son domaine, qui compte beaucoup moins. « * » = tout mot qui commence ainsi.
# Couvre le public de NexMove, pas seulement les métiers de bureau (CLAUDE.md § 2).
_METIERS = """
infirmier*;infirmiere*;nurse*;nursing;soins infirmiers|sante;health;medical;clinic*;hopital;hospital
sage-femme*;sage femme*;sages-femmes;midwi*;maieutique|sante;health;maternal;reproductive
medecin*;docteur en medecine;physician*;medical officer;medical doctor;medico|sante;health;medical;clinic*
aide-soignant*;aide soignant*;nurse assistant*;nursing assistant*;caregiver*;auxiliaire de vie|sante;health
pharmac*|sante;health;medical;drug*
laborantin*;laboratoire*;laborator*;biologiste*;technicien de laboratoire|sante;health;biolog*
nutrition*;dietetic*|sante;health;food security;securite alimentaire
sante;sante publique;public health;health|medical;hiv;epidemi*;immuniz*
psycholog*;mhpss;sante mentale;mental health|social;protection;counsel*
travailleur social;travailleuse sociale;assistant* social*;social worker*;action sociale|social;protection;community
comptab*;compta;accounts;account assistant*;accountant*;accounting|finance*;audit*;tresor*;fiscal*;budget*
finance*;financier*;financial;tresor*;treasury|comptab*;accounting;accountant*;budget*;bank*;investment*
audit*;controle interne;internal control|finance*;comptab*;accounting;compliance
banque*;bancaire*;banking;microfinance;analyste* credit;credit analyst*|finance*;credit*
droit;juriste*;juridique*;avocat*;legal;lawyer*;law|justice;human rights;droits de l'homme
ressources humaines;rh;human resources;hr;recruteur*;recruitment officer|administrati*;talent
secretaire*;secretariat;assistanat;assistant* de direction;assistant* administrati*;administrative assistant*;administrative associate*;executive assistant*|administrati*;office
administrat*;administration publique;public administration|gouvernance;governance;office
gestion;gestion d'entreprise*;gestion des entreprises;gestionnaire*;management;business administration;administration des affaires|comptab*;accountant*;financ*;administrati*;ressources humaines;office manager*
macon*;ouvrier* du batiment;mason*;bricklay*|btp;batiment;construction;chantier*;civil works
btp;batiment*;genie civil;travaux publics;construction;civil engineer*;site engineer*;civil works|chantier*;infrastructure*;architect*
architect*;urbanis*;urban planning|construction;batiment;infrastructure*
topograph*;geometre*;surveyor*|cartograph*;gis;sig;geospatial
electricien*;electricite;electrician*;electrical|energie;energy;power;solar;solaire
plombier*;plomberie;plumber*;plumbing|wash;water;batiment;construction
soudeur*;soudure;welder*;welding;metallier*|mecani*;construction
menuisier*;menuiserie;carpenter*;carpentry;charpent*|construction;batiment;bois
mecanicien*;mecanique*;mechanic*;mechanical|maintenance;automobile;vehicle*;fleet
frigoriste*;climatisation;froid;refrigeration;hvac|maintenance;electric*
couture;couturier*;couturiere*;tailor*;sewing;seamstress*;styliste*;stylisme;la mode;mode et;fashion design*;textile*;garment*|artisan*
coiffure;coiffeu*;hairdress*;esthetique;esthetic*;beauty|artisan*
agricult*;agricole*;farm*;agripreneur*|rural;food security;securite alimentaire;agro*
agronom*;agrono*;agroecolog*;agricult*|agricole*;rural;food security;environnement
elevage;eleveu*;livestock;animal production;avicult*;poultry;poulet*;poulailler;volaille*;porcherie;zootechn*|agricult*;veterinar*;rural
veterinaire*;veterinar*|elevage;livestock;animal health;sante animale
peche*;pecheu*;pisciculture;aquacult*;fisher*|agricult*;maritime
agroalimentaire*;transformation alimentaire;food processing;food technolog*|agricult*;food;qualite
maraich*;horticult*;greenhouse*;jardin*|agricult*;farm*
chauffeur*;conducteur*;driver*|transport*;logisti*;fleet
livreur*;livreuse*;coursier*;coursiere*;delivery driver*;delivery rider*;courier*|chauffeur*;transport*;logisti*
taxi moto*;zemidjan*;moto taxi*|chauffeur*;livreur*;transport*
manutentionnaire*;agent de quai;warehouse worker*;dock worker*|magasin*;logisti*;warehouse*
caissier*;caissiere*;cashier*;employe de caisse;employee de caisse;employe(e) de caisse;agent* de caisse;hotesse* de caisse|vente*;vendeu*;retail
serveuse*;serveur de restaurant;chef de rang;barman;barmaid;waiter*;waitress*|restaura*;hotel*;catering
nounou*;garde d'enfant*;baby sitter*;babysitter*;nanny;auxiliaire de vie|menage;petite enfance
carreleur*;carrelage;etancheur*;staffeur*;vitrier*;ferrailleur*|construction;batiment
teleconseiller*;teleoperateur*;call center;centre d'appel*;customer support;customer service executive*;customer service representative*|relation client;customer service
transitaire*;declarant en douane;agent de transit;freight forward*;customs broker*|logisti*;transport*;import*
banquier*;banquiere*|banque*;finance*;credit
kinesitherapeute*;physiotherap*|sante;health
dentiste*;dentaire;dentist*;dental|sante;health
bibliothecaire*;bibliotheque*;library;libraries;archiviste*;documentaliste*;librarian*;archivist*|documentation
enqueteur*;enquetrice*;enumerator*;agent de collecte*|collecte de donnees;survey*;sondage*
sociologue*;sociolog*;anthropolog*|sciences sociales;social science*;recherche
electronicien*;electronique|electric*;maintenance
numerique;metiers du numerique|digital;informatique*;software;web;data
logisti*;supply chain;approvisionnement*;chaine d'approvisionnement|transport*;procurement;achat*;warehouse*;magasin*
achat*;acheteu*;procurement;purchasing;passation de marches|logisti*;supply
magasinier*;magasiniere*;warehouse*;storekeeper*;gestion de stock*|logisti*;supply
transport*;transit;douane*;customs;freight|logisti*
commercial*;vente*;vendeu*;sales;business development;business developer*;business developper*;area business manager*;regional business manager*;store executive*;store coordinator*;account executive*|commerce;marketing;client*
commerce;commercant*;trade|commercial*;vente*;marketing;private sector
marketing;marketing digital;digital marketing;community manager;community management|communication*;media*;commercial*
communication*;charge de communication;communications officer;relations publiques;public information|media*;journalis*;marketing
journalis*;redacteu*;redaction;reporter*;editor*|communication*;media*
graphis*;graphic design*;designer*;infographi*;design|communication*;multimedia;art*
photograph*;video*;audiovisuel*|communication*;media*
cuisin*;cook;cooking;kitchen;chef de cuisine;restauration;catering;patissi*;boulang*|hotel*;food;tourisme
hotel*;tourism*;guide* touristique*;tour guide*;reception*;hospitality|restauration;catering;travel
menage;agent d'entretien;cleaner*;cleaning;nettoyage;femme de menage|facility;facilities;service*
securite;agent de securite;gardien*;security guard*;security officer*;security associate*;security assistant*|surveillance;safety
hse;qhse;hygiene;environmental health and safety|securite;safety;qualite
qualite;quality;assurance qualite;quality assurance|hse;controle;compliance
enseignant*;enseignement;professeur*;professor*;tutor;repetiteur*;instituteur*;institutrice*;teacher*;teaching;lecturer*|education*;school*;formation
education*;pedagog*;educat*|enseign*;teacher*;school*;formation;training
formateur*;formatrice*;trainer*;capacity building|education*;training
informatique*;informaticien*;information technolog*;ict;tic;it officer*;it support;computer*|software;systeme*;system*;digital;numerique
developpeu*;developpement web;developpement mobile;developpement d'application*;developpement logiciel*;web development;developer*;software;programmeu*;programmation;full stack;frontend;backend|informatique*;ict;digital;web
devops;sysadmin;administrateur systeme*;system administrator*;cloud;linux|ict;informatique*;reseau*;network*;infrastructure
cybersecurite;cyber securite;cybersecurity;cyber security;information security;soc;pentest*;hacking;hacker*;piratage;securite informatique|ict;informatique*;information technolog*;reseau*
reseau*;network engineer*;network administrator*;telecom*|ict;informatique*;system*
data;donnees;data analyst*;data scientist*;analyste de donnees;statisti*;information management|analyst*;ict;monitoring
intelligence artificielle;ia;artificial intelligence;ai;machine learning|data;informatique*;digital
projet*;chef de projet;cheffe de projet;gestion de projet*;gestion des projet*;project manager*;project officer*;project management;programme officer*|programme*;coordinat*
suivi-evaluation;suivi evaluation;suivi et evaluation;monitoring and evaluation;m&e;meal|programme*;data;evaluation
environnement*;environment*;climat*;climate|biodivers*;durable;sustainab*;energy;resilience
eau;wash;assainissement;water;sanitation;hydraul*|environnement*;hygiene
energie*;energy;solaire*;solar;renouvelable*;renewable*|electric*;environnement*;climat*
petrole*;oil and gas;mines;minier*;mining;geolog*|energie*;energy
humanitaire*;humanitarian;emergency;urgence*|protection;refug*;relief
droits de l'homme;droits humains;human rights|juridique*;legal;protection
genre;gender;femmes;women;vbg;gbv|protection;social
economi*;economist*|finance*;development;developpement;policy
relations internationales;international relations;diplomat*;political affairs;science politique;sciences politiques;political science|governance;gouvernance;policy
traduct*;traductrice*;translator*;interpret*|langue*;language*;linguist*
artisan*;artisanat;craft*|couture;menuiserie;design
sport*;coach sportif|jeunesse;youth
biologie;biologi*;biology;life science*;biotechnolog*;microbiolog*;biochim*;biochem*;genetique;genetics;genomic*|sante;health;science*;recherche;laborat*
chimie;chimiste*;chemistry;chemist*;chemical*|laborat*;science*
physique;physicien*;physics;physicist*|science*;recherche
mathemati*|statisti*;data;science*
langues;linguist*;lettres modernes;languages|traduct*;translator*;interpret*;enseign*
import export;import-export;commerce international;commerce exterieur;international trade|douane*;customs;logisti*;transit
musique;musicien*;music;musician*;chanteu*|art;arts;culture;cultural
cinema;cineaste*;film;films;filmmak*;filmmaking;realisateur*;realisatrice*|audiovisuel*;video*;media*
art;arts;artiste*;artist*;culture;culturel*;cultural;patrimoine;heritage;musee*;museum*|creati*
entrepreneur*;startup*;start-up*;incubat*;creation d'entreprise;business plan*|innovat*;pme;sme
aeronautique*;aviation;aerospace;aerospatial*;airport*;aircraft;pilote de ligne|maintenance;mecani*
maritime*;marin;marins;shipping;naval*;seafarer*|logisti*;peche*;transport*
recherche;chercheu*;researcher*;research|science*;scientifi*;universit*
"""


def _regex_terme(t: str) -> str:
    """Un terme en motif, bornes de mot comprises. Court = exact ; long = accord toléré."""
    # L'étoile peut aussi être AU MILIEU (« assistant* de direction ») : échappée telle quelle, elle
    # cherchait un astérisque, et ces métiers ne ressortaient jamais (24/12/2026).
    corps = r"[\s-]+".join(re.escape(m.rstrip("*")) + ("[a-z]*" if m.endswith("*") else "") for m in t.rstrip("*").split())
    # « Recrute 14 agents médicaux », « des commerciaux » : le pluriel en -aux échappait à « medical » et à « commercial* » (31/12/2026).
    if corps.endswith("al") and len(t) >= 6:
        return rf"{corps[:-1]}(?:{'l[a-z]*' if t.endswith('*') else 'l(?:s|e|es)?'}|ux)(?![a-z0-9])"
    if t.endswith("*"):
        fin = r"[a-z]*"
    else:
        fin = r"(?:s|x|es)?"
    return rf"{corps}{fin}(?![a-z0-9])"


def _motif(noms) -> re.Pattern:
    """Plusieurs termes en un motif. La borne de gauche est factorisée : essayée une fois par
    lettre et non une fois par terme, elle divise le temps de recherche par trois."""
    # Tout début de terme est une lettre ou un chiffre : le dire d'abord évite d'essayer le reste.
    # « j'ai » n'est pas un intérêt pour l'intelligence artificielle (AI) : relevé le 24/12/2026,
    # toute phrase à la première personne ramenait des offres d'IA.
    return re.compile(r"(?<![a-z0-9])(?<!\bj')(?=[a-z0-9])(?:" + "|".join(map(_regex_terme, noms)) + ")")


_GROUPES = []
for _l in _METIERS.strip().splitlines():
    _exact, _, _large = _l.partition("|")
    _GROUPES.append((tuple(_exact.split(";")), tuple(x for x in _large.split(";") if x)))
_RECO = [_motif(e) for e, _ in _GROUPES]

# Ces mots disent QUEL GENRE d'opportunité on cherche, ou à quel endroit : jamais dans quoi.
# Le type et le pays sont traités à part ; les compter ici ferait remonter n'importe quoi.
_GENERIQUES = frozenset(plie(x) for x in """
emploi emplois job jobs travail travailler poste postes stage stages alternance recrutement boulot
bourse bourses scholarship scholarships etude etudes etudier formation formations former financement
opportunite opportunites offre offres mission missions international internationale internationaux
etranger local locale tous tout aucun aucune partout afrique europe asie amerique monde master
licence doctorat bachelor fellowship universite pays recherche cherche trouver niveau annee
junior senior debutant confirme experience professionnel professionnelle temps plein partiel
teletravail remote distance urgent gestion charge responsable assistant agent technicien service
mobilite programme candidature postuler entreprise secteur domaine
stagiaire stagiaires benevole benevoles volontaire volontaires employe employee employes
""".split())
# Seul, ce bout d'expression désigne autre chose : « développement web » ramenait « développement des compétences » (27/12/2026).
# « Enseignant de français » ramenait un « assistant bilingue français-anglais » : la langue précise le métier, elle n'en est pas un (31/12/2026).
_LANGUES = frozenset("francais francaise anglais anglaise espagnol allemand portugais arabe".split())
_VAGUES = frozenset("developpement development international internationales affaires sciences general generale".split()) | _LANGUES
_VIDES = frozenset("de des du la le les l d et en a au aux un une pour avec dans sur ou the of and for in".split())


_AUTRE_SECURITE = re.compile(
    r"\b(?:securite\s+(?:sociale|alimentaire|informatique|economique|juridique|sanitaire|routiere|materielle|des\s+(?:systemes|donnees))|"
    r"(?:cyber|food|social|information|network|data|it|health|energy|nutrition\s+and)[\s-]*security)\b")


# « Business Developer », « développeur commercial » : des vendeurs, proposés à un développeur web (26/12/2026).
_AUTRE_DEV = re.compile(r"\b(?:business|sales|commercial|property|real\s+estate|partnerships?|market)\s+(?:and\s+\w+\s+)?develop\w*|"
                        r"\bdeveloppeu(?:r|se)s?\s+(?:d'affaires|commercial\w*)")


# « Unité de gestion du projet », « gestion de stock » : le mot est partout, l'étude de gestion non.
_AUTRE_GESTION = re.compile(r"\b(?:unite\s+de\s+)?gestion\s+(?:(?:de\s+la|de|du|des)\s+|d')(?!entreprise)\w+|"
                            r"\b(?:information|project|programme|program|knowledge|data|supply\s+chain|disaster|water|product)\s+management\b")


# « Réseaux sociaux », « réseau électrique » : pas des réseaux informatiques. « Tailor-made » : pas de la couture.
_AUTRE_RESEAU = re.compile(r"\breseaux?\s+(?:sociaux|electriques?|routiers?|commercia\w+|de\s+(?:distribution|vente|transport)|d'agences?)\b|"
                           r"\b(?:au|du)\s+reseau\b|\bsocial\s+networks?\b")
_SUR_MESURE = re.compile(r"\btailor(?:ed|ing)?[- ](?:made|to|for)\b|\btailored\b")
# « Serveur » cherche une salle de restaurant, pas « une infrastructure systèmes et réseaux » (essai du 31/12/2026).
_AUTRE_SERVEUR = re.compile(r"\bserveurs?\b(?=.{0,40}\b(?:linux|windows|web|informati\w+|systemes?|bases? de donnees|applicati\w+|fichiers?|virtuel\w*))|"
                            r"\b(?:linux|windows|web|informati\w+|systemes?|reseaux?|infrastructures?|cloud|bases? de donnees|administrat\w+)\b.{0,40}\bserveurs?\b")
_MEME_METIER = {"serveur": "serveuse", "serveurs": "serveuse", "conduite": "chauffeur"}          # le lexique ne connaît que « serveuse » : « serveur » y ramènerait des informaticiens
_MASQUES = (("securite", _AUTRE_SECURITE), ("developer*", _AUTRE_DEV), ("gestion", _AUTRE_GESTION), ("reseau*", _AUTRE_RESEAU),
            ("tailor*", _SUR_MESURE), ("serveuse*", _AUTRE_SERVEUR))


# Un domaine dit d'un mot, dont les postes portent d'autres noms : « du travail dans le commerce » ne trouvait pas « recrute des
# commerciaux en boutique », à Cotonou, et rendait « International Trade » au Mexique (29/12/2026). L'inverse n'est pas vrai : un
# infirmier ne cherche pas un poste de médecin, d'où cette table à part du lexique.
_POSTES_DU_DOMAINE = {
    "sante": ("infirmier*", "infirmiere*", "medecin*", "sage-femme*", "sages-femmes", "aide-soignant*", "pharmacien*", "laborantin*", "medica*"),
    "commerce": ("commercial*", "commerciaux", "vendeu*", "vente*", "caissier*"),
    "btp": ("macon*", "electricien*", "plombier*", "carreleur*", "ferrailleur*", "coffreur*", "topograph*", "chef* de chantier", "conducteur* de travaux", "conductrice* de travaux"),
    "logistique": ("magasinier*", "magasiniere*", "cariste*", "gestionnaire* de stock*"),
    "banque": ("charge* de clientele", "guichetier*", "guichetiere*", "caissier* de banque"),
    "transport": ("chauffeur*", "livreur*", "conducteur* poids lourd*", "driver*"),
    "informatique": ("data analyst*", "data scientist*", "webmaster*", "webmestre*"),
    "ong": ("croix-rouge", "red cross", "caritas", "oxfam", "plan international", "medecins sans frontieres", "humanitaire*", "association*"),
}
# Pour ces domaines, le lexique sait déjà quels métiers en sont : ceux qui le citent à droite de leur ligne. « Offre d'emploi en informatique », demandée
# de Cotonou, rendait un poste au Brésil pendant que « Développeur mobile senior » attendait au Bénin (31/12/2026).
_DOMAINES = frozenset("informatique sante btp batiment construction transport agriculture finance education enseignement communication energie "
                      "hotellerie restauration administration maintenance".split())
_VEUT_UNE_ONG = frozenset("ong ongs ngo humanitaire humanitaires".split())
# « Formateur en sécurité », « 3 PhD Positions, The Law of… » : on y enseigne ou on y étudie le métier, on ne l'exerce pas.
_ON_L_ENSEIGNE = re.compile(r"^\W*(?:\d+\s+)?(?:format(?:eur|rice)|trainer|enseignant|professeur|(?:assistant|associate|full|visiting)?\s*professor|lecturer|"
                            r"ph\.?d|doctoral|doctorant|post-?doc)")


class Terme:
    """Un mot-clé de la personne, prêt à être cherché dans des milliers d'offres."""
    __slots__ = ("mot", "exact", "voisin", "partiel", "large", "noms", "masque", "metiers", "enseigne")

    def __init__(self, mot: str):
        brut = plie(mot)
        self.mot = _MEME_METIER.get(brut, brut)
        exacts, larges = [], []
        # Le métier reconnu apporte ses équivalents français ET anglais. On retient les lignes
        # dont le mot EST le métier ; à défaut celles qu'il contient (« comptable junior »).
        entiers = [i for i, r in enumerate(_RECO) if r.fullmatch(self.mot)]
        for i in entiers or [i for i, r in enumerate(_RECO) if (m := r.search(self.mot)) and m.group(0) not in _GENERIQUES][:2]:
            exacts += _GROUPES[i][0]
            larges += _GROUPES[i][1]
        exacts += _POSTES_DU_DOMAINE.get(self.mot, ())
        # « sécurité sociale » et « Cyber Security Officer » étaient proposées à un gardien.
        du_domaine = [n for e, larges_ in _GROUPES if larges_ and _motif(larges_).fullmatch(self.mot) for n in e] if self.mot in _DOMAINES else []
        self.metiers = _motif(du_domaine) if du_domaine else None
        self.enseigne = any(n in exacts for n in ("enseignant*", "formateur*", "recherche", "education*"))
        # Tous ceux qui valent : l'informatique a ses faux développeurs ET ses faux réseaux.
        masques = [m.pattern for cle, m in _MASQUES if (cle in exacts or cle in du_domaine) and not m.search(self.mot)]
        self.masque = re.compile("|".join(masques)) if masques else None
        self.exact = _motif(list({brut, self.mot}))
        self.voisin = _motif(exacts) if exacts else None
        bouts = [w for w in re.split(r"[^a-z0-9+#]+", self.mot)
                 if len(w) >= 4 and w not in _VIDES and w not in _GENERIQUES and w not in _VAGUES]
        self.partiel = (_motif([b + ("*" if len(b) >= 6 else "") for b in bouts])
                        if bouts and not entiers else None)
        self.large = _motif(larges) if larges else None
        self.noms = {brut, self.mot, *exacts, *larges, *du_domaine, *(b + ("*" if len(b) >= 6 else "") for b in bouts)}

    def force(self, titre: str, resume: str) -> float:
        """0 à 1 : dans le titre plutôt que le résumé, le métier plutôt que son domaine."""
        if self.masque is not None:
            titre, resume = self.masque.sub(" ", titre), self.masque.sub(" ", resume)
        # La meilleure des lectures, pas la première : « Comptables », dont le texte dit « comptabilité », valait moitié moins qu'une annonce muette (01/01/2027).
        mieux = 0.0
        for motif, poids in ((self.exact, 1.0), (self.voisin, 0.9), (self.metiers, 0.7), (self.partiel, 0.55), (self.large, 0.35)):
            if poids <= mieux:
                break
            if motif is None:
                continue
            if motif.search(titre):
                return poids
            if poids > 0.35 and not mieux and motif.search(resume):
                mieux = poids * 0.5
        return mieux


def termes(mots) -> list:
    """Mots-clés utiles : dédoublonnés, sans les mots génériques ni les noms de pays."""
    out, vus = [], set()
    for m in mots or []:
        p = plie(m)
        if len(p) < 2 or p in vus or p in _VIDES:
            continue
        utiles = [w for w in re.split(r"[^a-z0-9+#&]+", p) if w and w not in _VIDES]
        # « gestion », seul, est une étude très courante : pris pour un mot vide, il ramenait n'importe quelle offre du pays.
        if not utiles or (all(w in _GENERIQUES for w in utiles) and not est_un_metier(p)) or (so.pays_dans(p) and len(utiles) <= 3):
            continue
        if len(p) == 2 and not any(r.fullmatch(p) for r in _RECO):
            continue
        vus.add(p)
        out.append(Terme(m))
    if len(out) > 1 and any(t.voisin for t in out):      # « enseignant de français » : la langue précise le métier, elle ne le remplace pas
        out = [t for t in out if t.voisin or t.mot not in _LANGUES]
    return out[:8]


# Reconnus comme métiers dans un titre d'annonce, ces mots sont trop courants dans une phrase :
# « j'ai un projet », « mes données », « quel genre de travail », « financer mes études ».
_PAS_UN_SUJET = frozenset(("projet projets genre genres urgence urgences femme femmes donnees financer "
                           "finances financement financements economies achat achats climat qualite eau "
                           "froid art recherche recherches ai").split())


def est_un_metier(mot: str) -> bool:
    """Le lexique connaît-il ce mot, entier, comme un métier ou un domaine ?"""
    return any(r.fullmatch(plie(mot)) for r in _RECO)


def precise(metier: str, domaine: str) -> bool:
    """« Aide-soignante » précise « santé » : le domaine dit est celui de ce métier."""
    m, d = plie(metier), plie(domaine)
    return bool(d) and any(r.search(m) and not r.fullmatch(d) and larges and _motif(larges).fullmatch(d)
                           for r, (_, larges) in zip(_RECO, _GROUPES, strict=True))


def nomme_un_metier(titre_plie: str) -> bool:
    """Le titre cite-t-il un métier ou un domaine que nous connaissons ?"""
    return any((m := r.search(titre_plie)) and m.group(0) not in _GENERIQUES for r in _RECO)


def metiers_du_titre(titre: str) -> list:
    """Les métiers que ce titre nomme, sous le premier nom de leur ligne du lexique (« infirmier* »)."""
    t = _plis(str(titre or ""), "")[0]
    return [e[0] for r, (e, _) in zip(_RECO, _GROUPES, strict=True) if (m := r.search(t)) and m.group(0) not in _GENERIQUES]


def sans_les_metiers(titre: str) -> str:
    """Le titre, noms de métiers retirés : ce qui reste distingue un poste d'un autre du même métier."""
    t = plie(titre)
    for r in _RECO:
        t = r.sub(" ", t)
    return t


def parle_de(titre: str, texte: str, mots) -> bool:
    """Cette annonce parle-t-elle d'un de ces métiers ? Même seuil que `classe`."""
    vu = _plis(str(titre or ""), str(texte or ""))
    return any(t.force(*vu) >= _PLANCHER for t in termes(mots))


def sujet(texte: str) -> str:
    """Le métier ou le domaine nommé dans une phrase, avec les mots de la personne. "" sinon."""
    p = plie(texte)
    trouves = [m for r in _RECO for m in r.finditer(p)
               if m.group(0) not in _PAS_UN_SUJET and m.group(0) not in _GENERIQUES]
    if not trouves:
        return ""
    # Le plus précis (« agent de sécurité » plutôt que « sécurité »), et à égalité le premier dit.
    m = max(trouves, key=lambda x: (len(x.group(0).split()), -x.start()))
    brut = re.sub(r"\s+", " ", str(texte)).strip()
    return (brut[m.start():m.end()] if len(brut) == len(p) else m.group(0)).lower()


# ── Langue d'une annonce, lue sur son titre ─────────────────────────────────────────────────
_INDICES_LANGUE = {
    "es": re.compile(r"\b(?:del|el|los|las|para|y|con|consultor|consultora|asistente|asociad[oa]|analista|coordinador|coordinadora|medico internista|beca|becas|especialista|desarrollador|desarrolladora|vendedor|vendedora|asesor|asesora|gerente)\b"),
    "pt": re.compile(r"\b(?:para|uma|dos|das|bolsa|bolsas|pesquisa|exterior|gestao|servicos|em|vaga|vagas|pessoa|pessoas|engenheiro|engenheira|desenvolvedor|desenvolvedora)\b"),
    "fr": re.compile(r"\b(?:et|des|du|les|pour|le|aux|bourse|bourses|charge|chargee|responsable|recrutement|conseiller|conseillere|un|une|expert|experte|assistante|dans|etudes|chef|cheffe)\b"),
    "en": re.compile(r"\b(?:and|of|the|for|officer|manager|assistant|associate|specialist|intern|internship|engineer|scholarship|scholarships|fellowship|coordinator|advisor|head|chief|with|analyst|senior)\b"),
}


_LANGUES_RARES = {"es": "espagnol", "pt": "portugais", "de": "allemand"}    # servies seulement à qui les parle


def langue_du_titre(titre: str) -> str:
    """« fr », « en », « es », « pt », « de » ou "" quand le titre ne le dit pas."""
    t = plie(titre)
    # « (m/w/d) » est la mention légale des annonces allemandes, même quand le titre est en anglais. 44 vraies offres
    # sur 6 079 partaient vers des gens qui n'ont jamais dit parler allemand (26/12/2026).
    if re.search(r"\b(?:m/w/d|w/m/d|werkstudent\w*|mitarbeiter\w*)\b", t):
        return "de"
    notes = {k: len(set(r.findall(t))) for k, r in _INDICES_LANGUE.items()}
    if re.search(r"ñ|ción\b", titre.lower()):
        notes["es"] += 2
    if re.search(r"ção\b|ões\b", titre.lower()):
        notes["pt"] += 2
    k = max(notes, key=notes.get)
    return k if notes[k] and sorted(notes.values())[-2] < notes[k] else ""


def langues_lues(preference: str, autres: str = "") -> set:
    """Langues que la personne accepte. Sans réponse : français et anglais."""
    p, a = plie(preference), plie(autres)
    out = set()
    if "franc" in p:
        out.add("fr")
    if "angl" in p:
        out.add("en")
    if not out or "deux" in p:
        out |= {"fr", "en"}
    if "espagnol" in p + a:
        out.add("es")
    if "portug" in p + a:
        out.add("pt")
    if "allemand" in p + a:
        out.add("de")
    return out


# ── Classement ──────────────────────────────────────────────────────────────────────────────
_PLANCHER = 0.3        # sous ce seuil, le seul lien est un mot de domaine perdu dans un résumé
_LARGE = 0.5           # le métier hors du titre, ou le domaine seul (« santé » pour une sage-femme)
_COMPLEMENT = 3        # ces offres-là complètent une réponse maigre, elles ne la remplissent pas
_NOTE_MIN = 0.2        # après bonus et malus : mieux vaut trois offres justes que dix douteuses
_APPUI = re.compile(r"\b(?:assistant|assistante|associate|driver|clerk|chauffeur|storekeeper)\b(?!.*\((?:con|p)\))")
# Sites de télétravail : justes pour un développeur, hors de propos pour un maçon qui cherche ici.
TELETRAVAIL = re.compile(r"\b(?:remote|teletravail|a distance|work from home)\b")
_A_DISTANCE = ("weworkremotely.com", "jobicy.com", "remoteok.com", "remotive.com", "himalayas.app",
               "workingnomads.com", "arbeitnow.com")
POSTES = ("emploi", "stage", "alternance", "ong")          # ce qui se tient quelque part : le pays de la personne compte. La seule liste, les autres modules la lisent
_FINANCE = re.compile(r"\b(?:fully|entierement|integralement)[ -](?:funded|financ\w+)")
_AFRICAIN = re.compile(r"\b(?:africa|africans?|afrique|africaine?s?|developing countr\w+)\b")
# « Recrutement multipostes », « recrute (02 postes) » : le titre ne nomme aucun poste, le métier est dans le texte.
_TITRE_MUET = re.compile(r"\bmulti-?postes?\b|\bplusieurs (?:postes|profils|domaines)\b|\b\d+\s+(?:postes|profils)\b|\brecrute(?:nt)?\s+(?:\w+\s+)?\(?\d+\)?\s+(?:agents?|personnes|jeunes|collaborateurs)\b|"
                         r"\brecrute(?:nt|ment)?\s*(?:$|[-(:0-9]|pour\b|dans\b)")
_PAR_HOTE = 3          # sans plafond, un organisme qui publie 500 postes prend toute la réponse


_EMPLOYEUR = re.compile(r"^(?!.*multipostes)(.*\brecrutement\b.{8,}?) (pour (?:le |la |les |l'|une? |des ).*)$")


@lru_cache(maxsize=14000)      # plus que le plafond de lecture du pool (db.py), sinon il se vide en boucle
def _plis(titre: str, resume: str) -> tuple:
    """(titre, résumé) prêts à comparer. Gardés en mémoire : le pool change deux fois par jour,
    les recherches le relisent en entier, et plier les accents coûtait plus que chercher."""
    t, r = plie(titre), plie(resume)
    # « Recrutement d'un comptable pour la Société de la Logistique » : l'employeur n'est pas
    # le métier. Il descend dans le résumé.
    m = _EMPLOYEUR.match(t)
    return (m.group(1), f"{m.group(2)} {r}") if m else (t, r)


# Ce que des sites publient au milieu de leurs offres. « Banque, microfinance, assurance » est arrivé à une personne
# comme une offre du jour : c'était un onglet du menu (26/12/2026).
_PAS_UNE_OFFRE = re.compile(r"^how to (?:craft|improve|boost|write|make|prepare|win|apply|get|find|choose|become)\b(?!.*\b(?:courses?|training|workshops?|webinars?|class)\b)|"
                            # Un portrait d'ancien lauréat, un article de conseils : « Why Am I Getting Rejected… », « Will AI Take All Our Jobs by 2050? » (01/01/2027).
                            r"\byoung person of the month\b|^(?!.*\b(?:courses?|training|workshops?|webinars?|class)\b)[^:|]{5,40} on (?:applying|winning|getting)\b|"
                            r"^(?:why|will|what)\b(?!.*\b(?:courses?|training|workshops?|webinars?|class|scholarship|fellowship)\b)|"
                            # Un marché déjà attribué, une annonce retirée par son auteur, le récapitulatif du jour : rien à quoi postuler (01/01/2027).
                            r"^attribution (?:de marche|du contrat)|\bdo not apply\b|\brecapitulatif du \d|"
                            # Un marché à prendre s'adresse à des entreprises : « recrute 02 agences pour la gestion des équipements ».
                            r"\blance (?:un |des )?(?:appels? d'offres?|consultations?)\b|\brecrute(?:nt)? (?:une?|des|\d+|deux|trois|quatre|cinq)\s*(?:\(\d+\) )?(?:prestataires?|fournisseurs?|agences?|bureaux?|cabinets?|entreprises?|firmes?|societes?) (?:pour|en vue|charge\w*|de )|"
                            r"\b(?:list of successful candidates|successful candidates for|candidatures spontanees|"
                            r"liste des (?:admis|candidats retenus)|tips (?:for|to)|"
                            r"epreuves? (?:de|d'|et)[^|]*\b(?:reponses|corriges?)|(?:anciens )?sujets (?:et|avec) corriges?|annales)\b")
_ONGLETS = re.compile(r"minajobs\.net/emplois/(?:ong-nationale-internationale|nations-unies-organisations-internationales|"
                      r"banque-assurance-finance|fonction-publique-concours|candidatures-spontanees|commercial-vente|"
                      r"informatique-developpeur)/?$")


def pas_une_offre(titre: str, url: str = "") -> bool:
    return bool(_ONGLETS.search(str(url or "").lower()) or _PAS_UNE_OFFRE.search(plie(titre)))


# Où est le poste, pour qui n'a visé aucun pays. Un simple bonus ne suffisait pas : « du travail dans le commerce », demandé de Cotonou,
# donnait d'abord un poste au Mexique, parce que son titre disait mieux « commerce » (29/12/2026).
CHEZ_SOI, SANS_LIEU, A_COTE, LOIN = 0, 1, 2, 3


_AFRIQUE = so.zone_visee("afrique")


def meme_domaine(mots) -> list:
    """Les domaines d'un métier : « sage-femme » donne « santé ». Pour dire « rien pour toi ici, mais voici ce qui s'ouvre dans la santé »."""
    p = [plie(m) for m in mots or []]
    larges = [n.rstrip("*") for r, (_, l_) in zip(_RECO, _GROUPES, strict=True) if any(r.fullmatch(m) for m in p) for n in l_]
    return list(dict.fromkeys(d for n in larges for d in sorted(_DOMAINES) if len(n) >= 5 and d.startswith(n)))


def palier(o: dict, chez_lui: set, large: bool = False) -> int:
    """`CHEZ_SOI` à `LOIN`. `large` : le poste est du domaine, pas du métier exact ; chez soi, il passe encore avant le métier exact au loin."""
    if not chez_lui or o.get("type") not in POSTES:
        return SANS_LIEU                      # un programme se choisit pour ce qu'il offre : presque tous sont ailleurs
    lieu = o.get("pays") or ("bj" if o.get("scope") == "local" else "")
    if not lieu and str(o.get("resume") or "").startswith(so.REGION_GOLFE):
        return CHEZ_SOI if chez_lui & so.GOLFE else LOIN
    if lieu in chez_lui:
        return SANS_LIEU if large else CHEZ_SOI
    return A_COTE if lieu and lieu in so.proches(chez_lui) else LOIN


def classe(offres: list, mots, *, limite: int = 10, prefer_scope: str | None = None,
           vises=(), candidat: dict | None = None, langues=None, garde=None,
           refuses: list | None = None, a_distance: bool = False, atouts=(),
           voisins: bool = True, metier_dabord: bool = False, apres: str = "", villes=()) -> list:
    """Les `limite` meilleures offres pour cette personne.

    offres    : dicts titre, url, resume, type, scope, officiel, pays, eligibles, niveaux…
    vises     : codes ISO des pays demandés (vide = pas de pays demandé)
    candidat  : voir `sources_officielles.refus`
    garde     : filtre supplémentaire de l'appelant, vrai = on garde
    refuses   : si fourni, reçoit (offre, raison) pour le journal et les mesures
    atouts    : compétences du CV. Elles départagent deux offres du métier, elles n'en font entrer aucune :
                « Excel », compté comme un métier, envoyait à un infirmier « LEAD (Learn, Excel, Achieve…) Field
                Engineer » (26/12/2026).
    apres     : type d'annonce qui complète sans passer devant. Qui veut un emploi voit les stages en dernier.
    villes    : les villes nommées dans la demande. « Alternance à Lyon » : Lyon d'abord, le reste de la France ensuite.
    voisins   : faux = le métier seulement, jamais son domaine. Pour ce qu'on envoie sans qu'on nous l'ait demandé.
    metier_dabord : elle a écrit « soudeur », rien de plus. Les programmes ouverts à tous complètent une réponse
                maigre, comme les offres du domaine voisin : ils prenaient neuf places sur dix (27/12/2026).
    """
    if not mots:
        return []
    ts, plus = termes(mots), termes(atouts)
    vises, candidat = set(vises or ()), candidat or {}
    chez_lui = {x for x in (candidat.get("residence") or candidat.get("iso"),) if x}
    ici = set() if vises or a_distance else chez_lui      # qui vise un pays, ou travaille à distance, n'attend pas son voisinage d'abord
    # Un pays nommé, et non une région : une annonce qui ne dit pas où elle est, ou qui est à l'autre bout du monde, n'est pas une réponse.
    # « Technicien solaire Bénin » rendait une thèse aux Pays-Bas, « nutrition au Mali » un poste à Bogota (31/12/2026).
    precis = vises if len(vises) <= 5 and not a_distance else set()
    autour = (so.proches(precis) | chez_lui) - precis if precis else set()
    ong = any(t.mot in _VEUT_UNE_ONG for t in ts)
    la_ville = so._regex_de(villes) if villes else None
    # Un seul motif pour écarter d'un coup les neuf offres sur dix qui ne parlent pas du sujet.
    noms = {n for t in ts for n in t.noms}
    crible = _motif(sorted(noms)) if noms else None
    notes, df = [], [0] * len(ts)
    for o in offres:
        titre, resume = _plis(str(o.get("titre") or ""), f"{o.get('resume') or ''} {o.get('domaines') or ''}")
        dans_une_ong = ong and o.get("type") == "ong"
        if crible and not o.get("tous_domaines") and not dans_une_ong and not crible.search(titre) and not crible.search(resume):
            continue
        f = [0.9 if dans_une_ong and t.mot in _VEUT_UNE_ONG else t.force(titre, resume) for t in ts]
        if o.get("type") in POSTES and _ON_L_ENSEIGNE.match(titre):
            f = [x if t.enseigne else min(x, 0.35) for x, t in zip(f, ts, strict=True)]
        for i, x in enumerate(f):
            df[i] += x > 0
        # Une bourse « tous domaines » convient à tout le monde, sans nommer aucun métier.
        ouvert = 0.4 if o.get("tous_domaines") else 0.0
        if ts and max(f, default=0) < _PLANCHER and not ouvert:
            continue
        notes.append((o, f, ouvert))
    n = len(offres) or 1
    # Un mot présent partout distingue peu : « projet » pèse moins que « sage-femme ».
    poids = [min(1.0, max(0.35, math.log((n + 1) / (d + 1)) / math.log(n + 1) * 1.5)) for d in df]
    scores = []
    for rang, (o, f, ouvert) in enumerate(notes):
        base = max(sum(sorted((x * p for x, p in zip(f, poids, strict=True)), reverse=True)[:3]), ouvert) if ts else 0.4 if ouvert else 0.25
        # Le poids d'un mot très répandu (« informatique », dans une annonce sur six) mettait les bourses du domaine derrière celles qui prennent tout.
        if o.get("type") not in POSTES and max(f, default=0) >= 0.45:
            base = max(base, 0.4 + 0.5 * max(f))
        if ouvert:                            # entre dix programmes ouverts à tous : le daté, le financé, celui qui vise le continent
            t_plie = plie(o.get("titre"))
            base += (0.1 * bool(o.get("deadline_iso")) + 0.1 * bool(_FINANCE.search(t_plie))
                     + 0.15 * bool(_AFRICAIN.search(t_plie) and chez_lui & so.zone_visee("afrique")))
        raison = so.refus(o, candidat)
        if not raison and langues:
            lg = langue_du_titre(str(o.get("titre") or ""))
            if lg in _LANGUES_RARES and lg not in langues:
                raison = f"annonce en {_LANGUES_RARES[lg]}"
            elif lg and lg not in langues:
                base -= 0.3
        if raison:
            if refuses is not None:
                refuses.append((o, raison))
            continue
        lieu, portee = o.get("pays") or "", o.get("scope") or "both"
        # « local » dépend de la personne. Le catalogue l'écrit pour le Bénin : pour une
        # Sénégalaise, une offre de Dakar est locale et une offre de Cotonou ne l'est pas.
        # Sans pays connu, on garde ce que dit la source : c'est à l'appelant de ne pas demander
        # du « local » pour quelqu'un dont on ignore où il vit.
        if chez_lui and portee == "local" and not lieu:
            lieu = "bj"                       # annonces collectées avant que la source ne dise son pays
        if lieu and chez_lui and (portee == "local" or o.get("type") in POSTES):
            portee = "local" if lieu in chez_lui else "intl" if portee == "local" else portee
        if prefer_scope and portee != "both":
            base += 0.6 if portee == prefer_scope else -0.5
        golfe = not lieu and str(o.get("resume") or "").startswith(so.REGION_GOLFE)
        poste, dehors = o.get("type") in POSTES, False
        if precis and metier_dabord and o.get("type") == "formation" and lieu not in precis:
            continue                          # « agent de sécurité Lomé » cherche un poste, pas un cours en ligne sur l'incendie
        if precis and lieu not in precis and not (golfe and precis & so.GOLFE):
            nommes = set() if lieu else set(so.pays_dans(f"{o.get('titre')}. {o.get('resume') or ''}"))
            # Un poste à distance se tient aussi depuis le Bénin : il complète, et la fiche dit que le pays est à vérifier.
            if poste and lieu not in autour and not nommes & precis and (lieu or not TELETRAVAIL.search(plie(o.get("titre")))):
                if refuses is not None:
                    refuses.append((o, "ailleurs que le pays demandé"))
                continue
            dehors = not nommes & precis      # une bourse dit rarement son pays : elle complète, après celles qui le disent
        if golfe and vises:                   # le site dit la région, jamais le pays
            base += 0.6 if vises & so.GOLFE else -0.5
        elif golfe and chez_lui:
            base += 0.35 if chez_lui & so.GOLFE else -0.3
        elif vises and lieu:
            base += 0.6 if lieu in vises else -0.2 if poste and lieu in autour else -0.5
        elif lieu and chez_lui:               # sans savoir où vit la personne, rien n'est « loin »
            # Un poste local d'un autre pays est loin, même publié par son État ; un organisme international, lui, recrute partout.
            base += 0.35 if lieu in chez_lui else -0.1 if (o.get("officiel") and not o.get("national")) or o.get("type") not in POSTES else -0.3
        if not a_distance and (vises or prefer_scope == "local") and any(
                h in str(o.get("url") or "").lower() for h in _A_DISTANCE):
            base -= 0.5
        if o.get("officiel"):
            base += 0.2
            # Usage des organismes : assistants, associés et chauffeurs sont recrutés sur place,
            # même quand l'annonce ne le dit pas. Un indice, donc un recul, pas une exclusion.
            if lieu and lieu not in chez_lui and not o.get("national") and _APPUI.search(plie(o.get("titre"))):
                base -= 0.45
        if len(candidat.get("niveaux") or ()) == 1 and o.get("niveaux") and o.get("type") not in POSTES:
            base += 0.3                       # « bourse de doctorat » : celle qui dit PhD, avant celle qui ne dit rien
        if o.get("eligibles") and candidat.get("iso"):
            base += 0.3                       # la liste officielle le nomme : c'est un vrai oui
        if apres and o.get("type") == apres:
            base -= 0.3
        if la_ville and poste and la_ville.search(plie(f"{o.get('titre')} | {o.get('resume') or ''}")):
            base += 0.5
        if plus:
            base += 0.15 * max(t.force(*_plis(str(o.get("titre") or ""), str(o.get("resume") or ""))) for t in plus)
        # Une bourse dit ses domaines dans sa page, un poste dit son métier dans son titre.
        du_domaine = o.get("type") not in POSTES and max(f, default=0) >= 0.45
        if du_domaine:
            base += 0.2                       # celle de son domaine, avant celle qui s'ouvre à tous
        if ts and base < _NOTE_MIN:
            continue
        # Le métier d'abord, le domaine ensuite : aucun bonus de pays ne doit faire passer un
        # poste de comptable « à la Société de la Logistique » devant un poste de chauffeur.
        large = bool(ts) and max(f, default=0) <= _LARGE and not ouvert and not du_domaine
        # Le métier écrit dans le texte suffit chez soi quand le titre ne nomme aucun poste ; sinon il faut qu'il soit le poste.
        # Une bourse, elle, dit ses domaines dans son texte : elle n'est pas concernée.
        plusieurs = large and poste and bool(lieu) and lieu in (vises or chez_lui) and bool(_TITRE_MUET.search(plie(o.get("titre"))))
        if large and not voisins and poste and not (max(f) >= 0.45 and plusieurs):
            continue
        en_plus = metier_dabord and bool(ts) and bool(ouvert) and not du_domaine and max(f, default=0) <= _LARGE
        ou = palier(o, ici, large)
        # Du domaine, mais chez soi : avant le métier exact ailleurs. Du domaine et ailleurs : en complément seulement.
        en_reserve = en_plus or dehors or (large and not (ici and ou == SANS_LIEU and poste))
        # Le classement a lu les deux langues et le lexique : son verdict suit l'offre, il ne se rejuge pas plus loin. « Physical AI Fellowship » perdait
        # sa place devant une bourse ouverte à tous, à qui veut étudier l'informatique (31/12/2026).
        du_sujet = (ong and o.get("type") == "ong") or (not poste and max(f, default=0) >= 0.7)
        marque = {"_plusieurs": True} if plusieurs else {"_du_sujet": True} if du_sujet else {}
        hors_continent = ou == LOIN and bool(ici & _AFRIQUE) != (lieu in _AFRIQUE)      # dans les deux sens : un serveur de Lyon n'attend pas une salle d'Abomey-Calavi
        scores.append((en_reserve, ou, hors_continent, -base, rang, {**o, **marque}, large))
    scores.sort(key=lambda x: x[:5])
    out, par_hote, vus, du_domaine_ici, du_metier, pres = [], {}, set(), 0, 0, False
    for en_reserve, ou, hors_continent, _, _, o, large in scores:
        if en_reserve and len(out) >= _COMPLEMENT:
            break
        # Au loin, on complète, on ne remplit pas ; et hors du continent, seulement si rien n'est ouvert plus près : « caissière », demandé de
        # Cotonou, finissait par une banque de Londres (31/12/2026).
        if ou == LOIN and (du_metier >= _COMPLEMENT or (pres and hors_continent)):
            continue
        if large and not en_reserve and du_domaine_ici >= _COMPLEMENT:
            continue
        cle = (plie(o.get("titre")), o.get("pays") or "")
        if cle in vus:                        # le même poste publié deux fois, deux numéros
            continue
        if pas_une_offre(cle[0], o.get("url")):      # rangée avant qu'on sache la reconnaître
            continue
        vus.add(cle)
        hote = urlparse(str(o.get("url") or "")).netloc.lower().removeprefix("www.")
        if hote and par_hote.get(hote, 0) >= _PAR_HOTE:
            continue
        # Le filtre de l'appelant se paie ICI, sur la douzaine d'offres qu'on allait servir, et non
        # sur les huit cents qui parlaient du sujet : il prenait un tiers du temps (23/12/2026).
        if garde and not garde(o):
            if refuses is not None:
                refuses.append((o, "filtre de l'appelant"))
            continue
        par_hote[hote] = par_hote.get(hote, 0) + 1
        du_domaine_ici += large and not en_reserve
        du_metier += not large
        pres = pres or not hors_continent
        out.append({**o, "_palier": ou} if ici else o)
        if len(out) >= limite:
            break
    return out
