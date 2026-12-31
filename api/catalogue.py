"""Le catalogue des sources, et la raison de chaque refus.

Sorti de `main.py` le 25/12/2026. Ce fichier est une donnée : ajouter une source, c'est ajouter une ligne ici, avec
la date et ce qui a été constaté. Les notes de refus comptent autant que les sources : sans elles, on sonde deux
fois le même site. Le code qui lit ces sources est dans `collecte.py`.
"""
import os

import sources_officielles as so

# ── Catalogue de sources STRUCTURÉ (scope: local/intl/both, type: voir TYPES_DE_SOURCE) ──
# `active_env` (optionnel) : la source n'est active que si la variable d'env correspondante est vraie.

# La NOMENCLATURE vit ici, en un seul endroit. Posée le 19/12/2026 en séparant « ong » : la
# liste des types était recopiée à la main dans trois tests et deux branches de code, et une
# faute de frappe ou un type nouveau obligeait à retrouver chaque copie — exactement la famille
# que le CLAUDE.md interdit. Les tests lisent désormais CETTE liste.
#   emploi      un poste salarié                      ong          un poste DANS une ONG
#   stage       un stage                              benevolat    un engagement non rémunéré
#   bourse      un financement d'ÉTUDES               financement  une subvention de PROJET
#   fellowship  un programme de recherche ou de leadership, souvent financé
#   formation   un cours, un MOOC, une école d'été
# Pourquoi « bourse » et « fellowship » restent séparés alors qu'ils se recouvrent : c'est un
# arbitrage du Propriétaire, pas une mesure. Noté dans docs/ETAT-ACTUEL.md.
TYPES_DE_SOURCE = ("emploi", "stage", "alternance", "bourse", "fellowship", "formation",
                   "ong", "financement", "benevolat")

# FUN-MOOC dit lui-même si l'on peut encore s'inscrire (`state.priority`) : 0 à 3 = ouvert ou à
# venir, 4 à 7 = inscriptions closes ou cours archivé. Mesuré le 24/12/2026 : 309 cours sur 574
# étaient fermés, et on les proposait.
_FUN_MOOC = {"kind": "json", "chemin": "objects", "limite": 50, "admis": {"state.priority": (0, 1, 2, 3)},
             "champs": {"titre": "title", "url": "absolute_url", "resume": "introduction",
                        "faits": ("offer", "duration", "organization_highlighted")}}

SOURCE_CATALOG = [
    {"url": "https://www.scholars4dev.com/feed/",              "type": "bourse",     "scope": "intl"},
    # CINQUIÈME SOURCE ÉCARTÉE le 18/12/2026, et la plus coûteuse : trois mesures, trois
    # délais d'attente dépassés (35 s mesurées). Un flux qui ne répond pas fait patienter
    # CHAQUE recherche jusqu'au bout du délai, comme youthop en décembre. Sa rubrique
    # « fellowships », elle, répond en 1 s et sert dix éléments : elle est déclarée plus bas,
    # et c'est elle qui porte désormais Opportunity Desk dans le catalogue.
    {"url": "https://opportunitydesk.org/feed/",               "type": "bourse",     "scope": "both",
     "active_env": "ENABLE_OPPORTUNITYDESK"},         # délai dépassé le 18/12/2026
    {"url": "https://www.opportunitiesforafricans.com/feed/",  "type": "bourse",     "scope": "both"},
    # QUATRIÈME SOURCE MORTE, trouvée le 18/12/2026 — et celle-ci ne ressemblait pas à une
    # morte : HTTP 200, flux RSS valide, un élément servi. sonde-sources.py l'affichait « OK ».
    # Ce qui l'a démasquée, c'est le TITRE : « Hello world! ». C'est l'article par défaut de
    # WordPress. Le site a été réinstallé ou vidé, et son flux ne sert plus que le billet
    # d'exemple. Leçon pour la sonde, et pourquoi elle imprime deux titres d'exemple : un
    # compte d'éléments ne dit pas si ce sont des opportunités. « 1 élément » aurait pu être
    # une journée calme ; « Hello world! » ne peut être qu'une source vidée.
    {"url": "https://afterschoolafrica.com/feed/",             "type": "bourse",     "scope": "both",
     "active_env": "ENABLE_AFTERSCHOOLAFRICA"},       # ne sert que « Hello world! » le 18/12/2026
    # « https://www.opportunitiesforyouth.org/feed/ » RETIRÉE ICI le 19/12/2026 : c'était le
    # MÊME flux que le domaine nu, déclaré plus bas, et les deux étaient interrogés à chaque
    # cycle. Voir l'explication complète à l'endroit où le domaine nu est déclaré.
    # Mesuré le 13/12/2026, deux essais : délai d'attente dépassé à chaque fois. Un flux mort
    # ne coûte pas rien — il fait patienter CHAQUE recherche jusqu'au bout du délai de 15 s
    # avant de rendre une liste vide. On le désactive plutôt que de le supprimer : si le site
    # revient, il suffit de la variable. Le site reste atteignable par la recherche web.
    {"url": "https://youthop.com/feed/",                       "type": "fellowship", "scope": "both",
     "active_env": "ENABLE_YOUTHOP"},
    {"url": "https://mladiinfo.eu/feed/",                      "type": "bourse",     "scope": "intl"},
    # Bourses & mobilité internationales (études France/Europe/Canada) · A3
    # Mesuré le 13/12/2026, deux essais : erreur TLS (« tlsv1 unrecognized name »), c'est-à-dire
    # un certificat qui ne correspond plus au domaine. Rien à contourner de notre côté — et on
    # ne désactive jamais la vérification TLS pour faire passer une source.
    {"url": "https://scholarship-positions.com/feed/",         "type": "bourse",     "scope": "intl",
     "active_env": "ENABLE_SCHOLARSHIP_POSITIONS"},
    {"url": "https://www.opportunitiescircle.com/feed/",       "type": "bourse",     "scope": "both"},
    # ── TROIS FLUX MORTS, désactivés le 18/12/2026 ────────────────────────────────────────
    # Mesurés par scripts/sonde-sources.py, qui existe précisément parce que personne ne
    # savait répondre à « est-ce que nos sources répondent ? ». Elles étaient déclarées,
    # interrogées à chaque cycle, et rendaient zéro depuis un temps inconnu. Un flux mort ne
    # fait pas de bruit : il rend une liste vide, exactement comme un flux calme.
    # Les chemins de remplacement ont été sondés avant de renoncer (/rss, /feed, /rss.xml,
    # /feed.xml) : tous en 404 aussi. Ce n'est pas le chemin qui a bougé, c'est le flux qui
    # n'existe plus. On désactive plutôt que de supprimer, comme pour youthop : si le site
    # remet un flux en ligne, il suffit de la variable d'environnement.
    {"url": "https://www.scholarshipsads.com/feed/",           "type": "bourse",     "scope": "both",
     "active_env": "ENABLE_SCHOLARSHIPSADS"},        # HTTP 404 le 18/12/2026
    {"url": "https://oyaop.com/feed/",                         "type": "bourse",     "scope": "both"},
    {"url": "https://www.oxfordscholarships.com/feed/",        "type": "bourse",     "scope": "intl",
     "active_env": "ENABLE_OXFORDSCHOLARSHIPS"},     # HTTP 502 le 18/12/2026
    {"url": "https://armacad.info/feed",                       "type": "bourse",     "scope": "intl",
     "active_env": "ENABLE_ARMACAD"},                # HTTP 404 le 18/12/2026
    # Emplois (télétravail international, sans clé)
    {"url": "https://weworkremotely.com/remote-jobs.rss",     "type": "emploi",     "scope": "both"},
    {"url": "https://remotive.com/remote-jobs/feed",          "type": "emploi",     "scope": "both"},
    # Humanitaire / ONG (emplois & consultances) · activable via ENABLE_RELIEFWEB=1.
    # Laissé désactivé par défaut même depuis l'approbation de l'API : ce flux est MONDIAL et non
    # filtrable (20 entrées, 0 Bénin le 21/12/2026). C'est `fetch_reliefweb()` qui sert la région.
    {"url": "https://reliefweb.int/jobs/rss.xml",              "type": "ong",        "scope": "both",
     "active_env": "ENABLE_RELIEFWEB"},
    # ── BÉNIN · sources LOCALES (ajoutées en v4.16) ───────────────────────────────────────
    # L'angle mort du produit : les 16 sources ci-dessus sont toutes internationales. Quelqu'un
    # qui cherche du travail À COTONOU recevait des bourses pour l'Europe. Vérifié le 26/11/2026
    # avant ajout — ce qui suit est mesuré, pas supposé.
    #
    # Novojob Bénin : vrai flux RSS par pays, mais **0 offre au Bénin ce jour-là** (le flux et la
    # page sont vides ; Sénégal 3, Côte d'Ivoire 20). On l'ajoute quand même : il ne coûte rien
    # tant qu'il est vide et il se remplira si la plateforme prend au Bénin.
    {"url": "https://www.novojob.com/benin/rss",               "type": "emploi",     "scope": "local"},
    # Novojob Côte d'Ivoire : le MÊME flux par pays, remesuré le 11/12/2026 — http 200 et
    # 20 offres réelles ce jour-là (« Mécanicien Tourneur Fraiseur H/F », « 01 Chargé de comptes
    # entreprises H/F »), là où /benin/rss reste vide. Même plateforme, même format, aucun code
    # nouveau : c'est le gain le moins cher de la liste. scope "both" et non "local" — Abidjan
    # n'est pas Cotonou, et la faire passer pour locale fausserait le tri.
    {"url": "https://www.novojob.com/cote-d-ivoire/rss",       "type": "emploi",     "scope": "both"},
    # Jobs Bénin : pas de flux RSS, mais la liste est rendue par le SERVEUR et les URL d'offres
    # suivent /offres/<slug>/. Contenu vérifié : emplois, stages ET formations, tous au Bénin.
    {"url": "https://jobsbenin.org/offres/",                   "type": "emploi",     "scope": "local",
     "kind": "html", "motif": r"/offres/[a-z0-9][a-z0-9-]{12,}/?$"},
    # ── AFRIQUE DE L'OUEST · source RÉGIONALE (ajoutée en v4.30) ──────────────────────────
    # Yaemploi-ici, proposé par le Propriétaire le 11/12/2026. Mesuré avant ajout, comme les
    # deux précédentes :
    #   · pas de flux RSS, mais la liste est rendue par le SERVEUR (aucun __NEXT_DATA__,
    #     aucun point de montage React, Angular ou Nuxt dans le HTML) ;
    #   · sitemap.xml déclaré, 145 offres au motif /offre/<id>/<slug> ;
    #   · fetch_html_listing, tel qu'il est écrit, en extrait 18 offres de la page de liste,
    #     avec des titres riches : type de contrat, employeur, ville et pays ;
    #   · une page d'offre fait ~4 600 signes de texte lisible côté serveur ;
    #   · robots.txt autorise explicitement ClaudeBot et les autres agents, et n'interdit que
    #     les espaces privés (/profil, /cv, /candidatures…), pas /offre.
    # Périmètre : CEDEAO, pas le Bénin. Sur l'échantillon relevé, Mali en tête, puis Côte
    # d'Ivoire, Sénégal, Togo, Cameroun, avec des employeurs réels (UEMOA, Orabank, UNHCR,
    # Moov Africa). D'où scope "both" et non "local" : à Cotonou, une offre à Bamako n'est pas
    # locale, et la faire remonter comme telle tromperait le tri. "both" ne prend ni bonus ni
    # malus de périmètre, elle reste éligible partout sans fausser le classement.
    # À savoir : ce site est aussi un CONCURRENT direct (générateur de CV, lettre de
    # motivation, assistant, page de tarifs). On l'ajoute pour ses offres, qui sont réelles ;
    # c'est un arbitrage du Propriétaire, pris en connaissance de cause le 11/12/2026.
    {"url": "https://www.yaemploi-ici.com/offre",              "type": "emploi",     "scope": "both",
     "kind": "html", "motif": r"/offre/\d+/[a-z0-9][a-z0-9-]+$"},
    # ── SOURCES PROPOSÉES PAR LE PROPRIÉTAIRE le 11/12/2026 ──────────────────────────────
    # Vingt-huit sites soumis, quatre passes de sondage (robots.txt lu, user-agent déclaré,
    # délai entre requêtes), et la même règle qu'en v4.16 : on mesure avant d'ajouter, et on
    # écrit pourquoi on refuse. Quatre sites ont passé la mesure ; la liste des refus, avec la
    # raison relevée pour chacun, est juste après la fin du catalogue.
    #
    # Piège rencontré, qui vaut d'être noté pour la prochaine fois : au deuxième essai, cinq
    # sites semblaient fournir des dizaines de liens. C'étaient leurs CATÉGORIES, pas leurs
    # offres (« L'Enseignement, La Formation Et Les Langues », /offres/categorie/emplois). Un
    # motif trop large transforme une source en annuaire de rubriques. Les motifs ci-dessous
    # exigent donc tous une marque d'offre INDIVIDUELLE : un identifiant numérique, une
    # empreinte, ou un préfixe que les pages de rubrique n'ont pas.
    #
    # 1) gouv.bj — les opportunités publiques de l'État béninois. 60 liens au motif
    #    /opportunite/<id>/<slug>, dont 33 titrés côté serveur, avec de vrais intitulés
    #    (« Recrutement multipostes pour l'unité de gestion du Programme Dogo-bis »).
    #    RÉSERVE MESURÉE, et c'est ce qui dicte le motif : la page mélange des recrutements et
    #    des AVIS DE MARCHÉ (demandes de renseignements et de prix, locations d'espaces, appels
    #    à projets, prix littéraires). Envoyer un appel d'offres à quelqu'un qui cherche un
    #    emploi, c'est un faux positif qui coûte la confiance. Le motif exige donc « recrut »
    #    dans le slug : 39 liens gardés sur 60, et les 21 écartés sont bien les avis de marché
    #    et les sélections de bénéficiaires. Filtrer sur l'URL est grossier mais vérifiable ;
    #    mieux vaut rater un poste que livrer une commande de mobilier de bureau.
    {"url": "https://www.gouv.bj/opportunites",                "type": "emploi",     "scope": "local",
     "kind": "html", "motif": r"/opportunite/\d+/[a-z0-9.-]*recrut[a-z0-9.-]*/?$",
     "officiel": 1, "national": 1, "pays": "bj", "organisme": "Gouvernement du Bénin"},
    # 2) emploisbenin.bj — RENVERSE LE REFUS DE NOVEMBRE, et il faut le dire franchement : en
    #    v4.16 j'ai écrit que ce site construisait sa liste en JavaScript. C'était faux, ou ce
    #    n'est plus vrai. Remesuré le 11/12/2026 : 15 liens au motif /post/<id>, 15 titrés côté
    #    serveur, avec le niveau requis et l'employeur dans l'intitulé (« Niveau BAC+3 Committed
    #    To Good (CTG) recrute 02 chargés de su… »). Offres béninoises, d'où scope "local".
    {"url": "https://emploisbenin.bj/",                        "type": "emploi",     "scope": "local",
     "kind": "html", "motif": r"/post/\d{3,}$"},
    # 3) jobartis.ga — plateforme GABONAISE. 20 à 22 liens, tous titrés, employeurs réels
    #    (École internationale de Genève, Total VIE, Kawas Consulting). Attention au motif :
    #    /emplois/<slug> renvoie les RUBRIQUES, les offres sont à la racine avec le préfixe
    #    « emploi- ». Le motif exige ce préfixe et un slug long, ce qui écarte les rubriques.
    #    scope "both" : le Gabon n'est ni le Bénin ni la CEDEAO, une offre à Libreville n'est
    #    pas locale pour Cotonou, mais elle reste légitime pour qui cherche en Afrique centrale.
    {"url": "https://www.jobartis.ga/emplois",                 "type": "emploi",     "scope": "both",
     "kind": "html", "motif": r"/emploi-[a-z0-9][a-z0-9-]{14,}$"},
    # 4) matchworks.app — 50 liens au motif /offres/<slug>-<empreinte 8 hex>, 50 titrés, employeurs
    #    béninois nommés (« Finance Plus Bénin · Comptable junior »). La structure est donc bonne.
    #    MAIS : sur les 50 relevés, toutes les dates limites affichées tombaient au 17 novembre
    #    2026, soit TROIS SEMAINES AVANT la mesure. Une source qui ne sert que des offres
    #    périmées est pire qu'une source absente : elle fait postuler dans le vide. Elle est donc
    #    déclarée mais INACTIVE par défaut, derrière ENABLE_MATCHWORKS=1, en attendant de vérifier
    #    si la plateforme se réalimente. Le jour où des dates fraîches apparaissent, il suffit de
    #    la variable d'environnement — aucun code à reprendre.
    {"url": "https://matchworks.app/offres/categorie/emplois", "type": "emploi",     "scope": "local",
     "kind": "html", "motif": r"/offres/[a-z0-9][a-z0-9-]+-[0-9a-f]{8}$",
     "active_env": "ENABLE_MATCHWORKS"},
    # 5) ANIP — Agence nationale d'identification des personnes, mesurée le 18/12/2026.
    #    Demandée par le Propriétaire sur https://anip.bj/nous-rejoindre, et c'est le cas
    #    d'école du refus « rendu en JavaScript » : la page servie contient 19 href, dont
    #    zéro offre — rien que des favicons et dix fragments JS. Le site est une application
    #    Angular.
    #
    #    LA SOLUTION, celle de FUN-MOOC en décembre : on ne rend pas le JavaScript, on
    #    demande à l'API que ce JavaScript interroge. Relevé en écoutant les requêtes de la
    #    page : apiportail.anip.bj/api/public/articles, paginé, filtré par type d'article.
    #    Les types sont publiés sur /api/public/resources/types, et c'est ce qui rend cette
    #    source MEILLEURE que gouv.bj : « Recrutement » et « Appel d'offres » y sont deux
    #    types distincts. Là où gouv.bj oblige à filtrer « recrut » dans l'URL pour écarter
    #    les avis de marché, ici la séparation est faite à la source. Le filtre `type=` du
    #    lien ci-dessous est l'identifiant de « Recrutement ».
    #
    #    Relevé : 11 offres, 11 de type recrutement, 11 avec leur avis en PDF, une seule
    #    page (perPage=50 suffit). Postes réels et datés (« INGENIEUR DevSecOps », date
    #    limite au 27 décembre), déposés la veille de la mesure. robots.txt autorise tout
    #    sauf /login et /dashboard — ni l'un ni l'autre n'est touché ici.
    #
    #    DEUX PARTICULARITÉS, qui ont demandé d'élargir le lecteur JSON :
    #    · aucune offre n'a d'URL publique propre. Le bouton « En savoir plus » ouvre le
    #      PDF, il n'y a pas de page par offre. Le lien servi est donc `media.0`, l'avis
    #      officiel lui-même — et c'est aussi ce qui les distingue : les dix offres
    #      pointeraient sinon toutes sur la même page et neuf seraient perdues au dédoublon.
    #    · le texte arrive en HTML avec des entités (`Date&nbsp;limite`). D'où `_texte_de_flux`.
    {"url": ("https://apiportail.anip.bj/api/public/articles"
             "?page=1&perPage=50&type=a2f369b7-1806-4831-9889-762198fe7b0f"),
     "type": "emploi", "scope": "local", "kind": "json", "chemin": "data",
     "champs": {"titre": "name", "url": "media.0", "resume": "content"},
     "base_liens": "https://anip.bj", "titre_min": 6,
     "officiel": 1, "national": 1, "pays": "bj", "organisme": "ANIP Bénin"},
    # ── FORMATIONS · le trou le plus large du catalogue, comblé le 13/12/2026 ────────────
    # Constat de l'audit du 12/12 : SOURCE_CATALOG ne contenait AUCUNE source de type
    # « formation ». Tout ce que `/formations` renvoyait venait de la recherche web, et
    # l'invite du modèle nommait explicitement Coursera, edX, OpenClassrooms, AWS et Cisco.
    # Autrement dit : une couturière qui demandait une formation recevait des MOOC de code.
    # C'est la même dérive que le produit entier avait — écrit comme si tout le monde
    # cherchait un poste de développeur.
    #
    # Mesurées le 13/12/2026, même méthode que pour les offres : robots lu, agent déclaré,
    # délai entre requêtes, et on ne déclare que ce dont on a VU les fiches.
    #
    # ReliefWeb · formations : lues par `fetch_reliefweb_formations()`, sur leur API. Leur flux
    # RSS refuse le serveur de production (HTTP 202, page de contrôle, le 24/12/2026).
    #
    # Educarriere · Côte d'Ivoire : 12 fiches au relevé, et c'est le REGISTRE qui compte —
    # « Devenir technicien de sécurité incendie », « Assistant comptable et gestion »,
    # « Transport logistique et supply chain », « Gestion de la paie ». Du professionnel
    # francophone ouest-africain, pas du MOOC de la Silicon Valley. robots.txt n'interdit
    # que d'anciens espaces d'administration.
    {"url": "https://www.educarriere.ci/formations",          "type": "formation", "scope": "both",
     "kind": "html", "motif": r"/formation-[a-z0-9][a-z0-9-]{9,}\.html$"},
    # FUN-MOOC : la page de liste est construite en JavaScript — refusée, donc, par la
    # méthode habituelle. Mais la plateforme publie une API ouverte, et c'est ce qui a
    # motivé `fetch_json_listing`. 50 cours par requête, gratuits, certifiants, en
    # français : « Les fondamentaux de la prévention des risques au travail » vaut mieux,
    # pour ce public, que dix cours de machine learning. Aucun robots.txt (404).
    {"url": "https://www.fun-mooc.fr/api/v1.0/courses/?limit=50", "type": "formation", "scope": "both",
     **_FUN_MOOC},
    # ══ ÉLARGISSEMENT DU 18/12/2026 ═══════════════════════════════════════════════════════
    # Demande du Propriétaire : « complète au moins 50 sources fonctionnelles dans chaque
    # domaine ». Ce qui suit est ce que la MESURE a validé, pas ce qu'on espérait trouver.
    # 260 candidates sondées par scripts/sonde-candidats.py, sept passes. Ce qui s'est passé,
    # pour que personne ne recommence à l'aveugle :
    #   · le RSS a largement disparu du web. Sur 260 candidates, la majorité rend un 404, un
    #     403, ou pire : une page HTML servie en 200 à l'adresse /feed (un faux 404, que seul
    #     un lecteur attentif distingue d'un flux calme) ;
    #   · une vingtaine de noms de domaine essayés n'existent tout simplement pas — vérifié au
    #     DNS, pas déduit d'un code HTTP ;
    #   · DEUX sources ont été écartées sur la seule lecture de leurs titres, après avoir
    #     passé toutes les vérifications techniques : jobwebethiopia.com ne sert plus que du
    #     spam de casino, youthvillage.co.za sert de l'actualité people. HTTP 200, flux
    #     valide, dix éléments : la technique disait oui, le contenu disait non.
    # D'où la règle désormais outillée : la sonde imprime deux TITRES, pas seulement un compte.
    #
    # ── 1) Jobicy · 19 flux par métier (télétravail international) ────────────────────────
    # Pourquoi des flux par métier et pas seulement le générique : MESURÉ. Le flux générique
    # sert 30 offres ; chaque flux de métier en sert 30 AUTRES. Recouvrement relevé avec le
    # générique : 0 % à 36 % selon le métier. Ce ne sont donc pas des doublons, c'est la même
    # plateforme vue par dix-neuf fenêtres au lieu d'une — environ 570 offres au lieu de 30.
    # Onze autres libellés de métier ont été essayés et rendent un flux vide : ils ne sont pas
    # dans la liste ci-dessous, et c'est voulu, une source muette coûte une requête pour rien.
    # Le télétravail compte DOUBLE pour ce public : c'est le seul type de poste qu'on peut
    # prendre depuis Cotonou sans visa ni billet d'avion.
    *[{"url": f"https://jobicy.com/?feed=job_feed&job_categories={_m}", "type": "emploi",
       "scope": "both"}
      for _m in ("accounting-finance", "business", "copywriting", "data-science",
                 "design-multimedia", "dev", "education", "engineering", "healthcare", "hr",
                 "legal", "management", "project-management", "seller", "smm", "supporting",
                 "technical-support", "admin")],
    {"url": "https://jobicy.com/?feed=job_feed", "type": "emploi", "scope": "both"},
    # ── 2) We Work Remotely · 11 flux par catégorie ───────────────────────────────────────
    # Même mesure, même conclusion : le générique sert 30 offres, les catégories en servent
    # 30 autres chacune, recouvrement de 0 % à 33 %. Les trois sous-catégories de
    # développement (full-stack, back-end, front-end) ne recoupent PAS « programming » :
    # 1, 0 et 0 offre en commun sur 30. La plateforme range, elle ne duplique pas.
    # C'est aussi ce flux qui a révélé que la garde de taille était trop serrée : « Sales and
    # Marketing » pèse 5,17 Mo et était refusé en silence (voir _FLUX_MAX_OCTETS).
    *[{"url": f"https://weworkremotely.com/categories/{_c}.rss", "type": "emploi",
       "scope": "both"}
      for _c in ("remote-programming-jobs", "remote-full-stack-programming-jobs",
                 "remote-back-end-programming-jobs", "remote-front-end-programming-jobs",
                 "remote-design-jobs", "remote-customer-support-jobs",
                 "remote-devops-sysadmin-jobs", "remote-product-jobs",
                 "remote-sales-and-marketing-jobs", "remote-management-and-finance-jobs",
                 "all-other-remote-jobs")],
    # ── 3) Deux API ouvertes, sans clé ────────────────────────────────────────────────────
    # RemoteOK : son flux RSS historique (/index.rss) répond 410 — supprimé pour de bon. Son
    # API, elle, répond. C'est le même enseignement qu'à l'ANIP, pris par l'autre bout : quand
    # la porte RSS se ferme, l'API reste souvent ouverte. Le premier élément du tableau est un
    # avis légal, pas une offre, mais il n'a pas de titre et le lecteur l'écarte seul.
    {"url": "https://remoteok.com/api", "type": "emploi", "scope": "both",
     "kind": "json", "chemin": "", "champs": {"titre": "position", "url": "url",
                                              "resume": "description"}},
    # Arbeitnow : offres européennes, souvent en allemand, avec une part de télétravail.
    # scope "intl" assumé — ce n'est pertinent que pour qui vise l'Europe, et le faire passer
    # pour une source locale fausserait le tri.
    {"url": "https://www.arbeitnow.com/api/job-board-api", "type": "emploi", "scope": "intl",
     "kind": "json", "chemin": "data", "champs": {"titre": "title", "url": "url",
                                                  "resume": "description"}},
    # ── 4) Afrique · la famille « jobweb » et les boards nationaux ────────────────────────
    # Cinq pays, cinq flux, tous mesurés le 18/12/2026 avec de vraies offres nommées
    # (« Environment Assistants at Danish Refugee Council », « Medical Doctor at MSI
    # Tanzania »). Le sixième de la famille, jobwebethiopia.com, est écarté : son flux ne
    # sert plus que du spam de casino. Un nom de famille rassurant ne vaut pas une mesure.
    {"url": "https://www.jobwebghana.com/feed/",                "type": "emploi", "scope": "both"},
    {"url": "https://www.jobwebkenya.com/feed/",                "type": "emploi", "scope": "both"},
    {"url": "https://jobwebuganda.com/feed/",                   "type": "emploi", "scope": "both"},
    {"url": "https://jobwebtanzania.com/feed/",                 "type": "emploi", "scope": "both"},
    {"url": "https://jobwebrwanda.com/feed/",                   "type": "emploi", "scope": "both"},
    {"url": "https://jobwebzambia.com/feed/",                   "type": "emploi", "scope": "both"},
    {"url": "https://www.jobsinnigeria.careers/feed/",          "type": "emploi", "scope": "both"},
    # VueRadar : un flux par pays d'Afrique, à jour le 29/12/2026. C'est lui qui donne enfin des postes au Burkina, au Niger, à la
    # Mauritanie, au Botswana. Conditions lues ce jour-là : aucune interdiction ; robots.txt ouvert ; chaque fiche mène à l'annonce de
    # l'employeur. On écarte ses avis de marché (« Appel d'offres »), son annuaire et ses articles.
    # Six lectures par jour, pas une de plus : le Bénin chaque matin, et les pays que nos autres sources servent mal une fois par semaine
    # (`jour`, 0 = lundi). Un flux y porte une à deux semaines d'annonces. Le Nigéria ou le Kenya n'y sont pas : ils en ont cent ailleurs.
    *[{"url": f"https://vueradar.org/pays/{_iso}/feed/", "type": "emploi", "scope": "both", "pays": _iso, "motif": r"/offres/",
       "sauf": r"(?i)appels? d.offres|pr[ée]qualification|manifestation d.int[ée]r[êe]t|avis de march[ée]|à distance|télétravail"
               r"|^sun king\b",          # lu chez l'employeur (v5.0) : la même annonce arrivait deux fois, en français et en anglais
       **({} if _n is None else {"jour": _n % 7})}
      for _n, _iso in [(None, "bj"), *enumerate("tg bf ne ci sn ml gn cm ga td cg cf cd gw mr gq st dj km bw sz ls na zw mw ao so sd er sc mu cv lr sl gm".split())]],
    # ── BÉNIN, À LA SOURCE (31/12/2026) ── « On commence par les offres au Bénin à enrichir. » 44 de nos 56 offres béninoises venaient de
    # deux sites qui refusent la reprise. On va donc chez l'employeur, sur la page qu'il publie lui-même. Sun King, Afreximbank et
    # Reengine Ventures sont dans `employeurs.py` ; ici, ceux dont le logiciel publie un flux ou une page.
    # Talentsoft publie un flux par pays (« Flux RSS et autres flux », sur le site même) et n'interdit rien (robots.txt vide). AGL tient le
    # terminal à conteneurs de Cotonou et recrute dans trente pays : le Bénin chaque matin, les autres une fois par semaine.
    *[{"url": f"https://acareerbyagl.talent-soft.com/handlers/offerRss.ashx?LCID=1036&Rss_JobCountry={_n}", "type": "emploi", "scope": "both",
       "pays": _iso, "organisme": "AGL (Africa Global Logistics)", "titre_sans": r"^[\w-]*\d{3,}\s*-\s+", **({} if _iso == "bj" else {"jour": _j % 7})}
      for _j, (_iso, _n) in enumerate({"bj": 50, "ci": 64, "gn": 98, "ga": 91, "cm": 67, "sn": 196, "tg": 204, "bf": 46, "td": 203, "cg": 61,
                                       "cd": 60, "mz": 159, "ug": 216, "rw": 185, "ke": 121, "zm": 228, "mg": 146}.items())],
    # CFAO : Laborex Bénin, CFAO Mobility Bénin.
    *[{"url": f"https://cfaocareers.talent-soft.com/handlers/offerRss.ashx?LCID=1036&Rss_JobCountry={_n}", "type": "emploi", "scope": "both",
       "pays": _iso, "organisme": "CFAO", "titre_sans": r"^[\w-]*\d{3,}\s*-\s+", **({} if _iso == "bj" else {"jour": _j % 7})}
      for _j, (_iso, _n) in enumerate({"bj": 41, "ci": 65, "tg": 185, "sn": 166, "cm": 54, "ga": 80, "bf": 51, "cd": 1719, "td": 183, "mg": 122,
                                       "dz": 28}.items())],
    # Lapaire, opticien dans huit pays d'Afrique (Cotonou, Parakou) : sa page de recrutement tient en une liste, pays écrit dans le titre.
    {"url": "https://lapaireglasses.applytojob.com/apply", "type": "emploi", "scope": "both", "kind": "html", "organisme": "Lapaire",
     "motif": r"/apply/[A-Za-z0-9]{10}/[^/]+$", "titre_sans": r"(?<=[^\W\d_])\d$|(?<=[^\W\d_])\d(?=,)|\(\d\)$"},
    # MTN et Ecobank : le même logiciel que le FNUAP, sans robots.txt. Rien au Bénin ce jour-là, dix postes ailleurs chacun ; le jour où
    # MTN Bénin publie, l'offre arrive avec sa date de clôture.
    *[{"url": (f"{_h}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList"
               f"&finder=findReqs;siteNumber={_s},limit=200,sortBy=POSTING_DATES_DESC"),
       "type": "emploi", "scope": "both", "kind": "oracle", "site": _s, "prive": 1, "organisme": _o}
      for _h, _s, _o in (("https://ehle.fa.em2.oraclecloud.com", "CX_1", "MTN"),
                         ("https://fa-emqf-saasfaprod1.fa.ocs.oraclecloud.com", "CX_1004", "Ecobank"))],
    # Falcon Consulting International (FCI), cabinet de Cotonou : 99 postes béninois dans son plan, presque tous clos. La page de chacun porte
    # sa date de clôture ; on lit les huit derniers numéros. Pas de page de conditions sur le site.
    {"url": "https://falcon-consulting-international.odoo.com/sitemap.xml", "type": "emploi", "scope": "both", "kind": "odoo", "pays_defaut": "bj",
     "organisme": "Falcon Consulting International"},
    # Talents Plus Afrique, cabinet de Cotonou : cinq postes ouverts ce jour-là, date et ville sur la carte. Ses conditions interdisent la
    # reproduction : le lien seulement (`REFUSES`).
    {"url": "https://www.talentsplusafrique.com/jobs", "type": "emploi", "scope": "both", "kind": "cartes", "carte": r"<h3\b",
     "titre_sans": r"(?i)^une?\s*\(0?1\)\s*|\s*\(\s*r[ée]f[^)]*\)?", "organisme": "Talents Plus Afrique",
     "champs": {"titre": r"^[^>]*>(.*?)</h3>", "url": r'href="(https://www\.talentsplusafrique\.com/offres/[^"]+)"',
                "lieu": r'mdi-map-marker"></i>\s*([^<]+)', "fin": r'class="badge badge-\w+">\s*(\d\d/\d\d/\d{4})'}},
    # Les Opportunités : une page par pays, avis de recrutement, stages et volontariat. robots.txt ouvert, reproduction interdite : le lien
    # seulement. Le pays se lit dans l'adresse, la parution et la date limite dans chaque page (dix par jour et par pays). Le Bénin chaque matin, les autres une fois par semaine.
    *[{"url": f"https://www.lesopportunites.com/opportunite/{_p}/", "type": "emploi", "scope": "both", "kind": "html",
       "motif": r"/opportunite/[a-z-]+/(?:avis-de-recrutement|stages|volontaires)/[a-z0-9-]+/[^/]{12,}/$", "pays_adresse": 1,
       "corps": r'class="[^"]*post-content[^>]*>(.*?)<div class="related-posts"', **({} if _j < 0 else {"jour": _j % 7})}
      for _j, _p in enumerate("benin togo cote-divoire senegal niger burkina-faso mali cameroun guinee gabon tchad".split(), -1)],
    # Emploi Togo : le voisin immédiat, et le seul board d'Afrique de l'Ouest francophone de
    # ce lot dont le flux répond. Ses titres portent la date limite (« recrute-26/12/2026 »),
    # ce que la lecture des échéances exploite directement.
    {"url": "https://www.emploitogo.info/feed/",                "type": "emploi", "scope": "both"},
    # Concours N : recrutements humanitaires et ONG en français (« MDM recrute 01 Psychologue
    # Clinicien.ne »). Registre francophone, intitulés précis, format « 01 poste » familier
    # au Bénin.
    {"url": "https://www.concoursn.com/feed/",                  "type": "emploi", "scope": "both"},
    # TanitJobs (Tunisie) : francophone, postes nommés en clair (« Coordinateur Logistique
    # Export », « Directeur Comptable »). Maghreb, donc scope "both" et pas "local".
    {"url": "https://www.tanitjobs.com/rss",                    "type": "emploi", "scope": "both", "pays_defaut": "tn"},
    # ── 5) Blogs d'opportunités · les RUBRIQUES, mesurées une par une ─────────────────────
    # Un flux de rubrique n'est utile que s'il sert autre chose que le flux général. On a donc
    # comparé les URL, rubrique par rubrique, et on n'a gardé que ce qui apporte :
    #   · gardées : 0 à 4 éléments en commun sur 10 ;
    #   · ÉCARTÉES pour doublon : scholarshiproar.com/category/scholarships (9 sur 10 en
    #     commun avec son flux général) et scholarshipregion.com/category/scholarships (8
    #     sur 10). Techniquement « retenues » par la sonde, inutiles en pratique.
    # Également écartées parce que leur contenu date de 2019 à 2024 : les rubriques « jobs »
    # et « grants » d'opportunitiesforafricans. Une source périmée fait postuler dans le vide.
    {"url": "https://www.opportunitiesforafricans.com/category/scholarships/feed/",
     "type": "bourse", "scope": "both"},
    {"url": "https://www.opportunitiesforafricans.com/category/fellowships/feed/",
     "type": "fellowship", "scope": "both"},
    {"url": "https://www.opportunitiesforafricans.com/category/internships/feed/",
     "type": "emploi", "scope": "both"},
    # RÉSERVE À SURVEILLER : la rubrique répond en 1 s à la plupart des mesures, mais une
    # passe sur trois l'a vue mettre 16 s — au delà du délai de 15 s du lecteur, donc rendue
    # vide ce tour-là. Le domaine entier est lent, c'est ce qui a condamné son flux général.
    # Gardée parce qu'elle sert dix fellowships réels, à re-sonder si elle se met à traîner.
    {"url": "https://opportunitydesk.org/category/fellowships/feed/",
     "type": "fellowship", "scope": "both"},
    {"url": "https://scholarshipunion.com/category/scholarships/feed/",
     "type": "bourse", "scope": "intl"},
    {"url": "https://scholarshipunion.com/category/fellowships/feed/",
     "type": "fellowship", "scope": "intl"},
    {"url": "https://opportunitiescorners.info/category/fellowships/feed/",
     "type": "fellowship", "scope": "intl"},
    {"url": "https://youthopportunitieshub.com/category/scholarships/feed/",
     "type": "bourse", "scope": "both"},
    {"url": "https://youthopportunitieshub.com/category/fellowships/feed/",
     "type": "fellowship", "scope": "both"},
    {"url": "https://youthopportunitieshub.com/category/jobs/feed/",
     "type": "emploi", "scope": "both"},
    # ── 6) Bourses · quatre nouveaux sites qui répondent ──────────────────────────────────
    {"url": "https://www.scholarshipregion.com/feed/",          "type": "bourse", "scope": "both"},
    {"url": "https://www.scholarshiproar.com/feed/",            "type": "bourse", "scope": "intl"},
    {"url": "https://scholarshipunion.com/feed/",               "type": "bourse", "scope": "intl"},
    {"url": "https://opportunitiescorners.info/feed/",          "type": "bourse", "scope": "intl"},
    # Opportunities for Youth, flux général. La variante « www. » a été RETIRÉE le 19/12/2026 :
    # elle avait été gardée le 18/12 comme redondance (« si l'un des deux retombe, l'autre
    # tient »), parce que www répondait alors 403. Mesure du 19/12 : les DEUX répondent, et
    # servent les mêmes titres. La redondance ne protégeait donc plus rien, et elle coûtait
    # cher : l'hôte était à SEPT requêtes par cycle, au-dessus de notre propre plafond de six,
    # sans que rien ne le signale — le test comptait « www.opportunitiesforyouth.org » et
    # « opportunitiesforyouth.org » comme deux hôtes distincts. Les deux gardes normalisent
    # désormais l'hôte.
    # TYPE CORRIGÉ le 19/12/2026, sur mesure des titres : déclaré « fellowship », ce flux
    # général sert en réalité 56 % d'emploi, 33 % de bourse et 11 % de fellowship. Les vraies
    # rubriques fellowship et bourse de ce site sont déclarées à part, plus bas.
    {"url": "https://opportunitiesforyouth.org/feed/",          "type": "emploi", "scope": "both"},
    # ProFellow : blog spécialisé bourses doctorales et fellowships. RÉSERVE ASSUMÉE — ses
    # titres sont souvent des récapitulatifs (« Upcoming Fellowship Deadlines: January 2027 »)
    # et non des annonces unitaires, et une partie vise les citoyens américains. Gardé parce
    # que les récapitulatifs de dates limites sont précisément ce qui manque ailleurs.
    {"url": "https://www.profellow.com/feed/",                  "type": "fellowship", "scope": "intl"},
    # ── 7) ONG & financements ─────────────────────────────────────────────────────────────
    # Terra Viva Grants : remplace les deux flux de fundsforngos, qui refusent le serveur de
    # production (HTTP 403, le 24/12/2026). Un annuaire d'appels à projets pour les pays en
    # développement : agriculture, énergie, environnement, climat. Réserve écrite : trois des dix
    # entrées au relevé sont des fellowships ; l'annuaire ne les sépare pas dans son flux.
    {"url": "https://www.terravivagrants.org/feed/", "type": "financement", "scope": "both"},
    # ngojobsinafrica RESTE « ong », avec une réserve écrite : sur dix titres mesurés le 19/12,
    # la moitié sont de vrais postes (« Nurse Manager – Niger ») et l'autre des programmes et
    # des bourses (PTDF Master's Scholarship, Airtel Fellowship). Son nom annonce de l'emploi et
    # c'est sa part dominante, mais si le rapport s'inverse elle changera de type — pas de
    # catalogue. Elle est déjà sous surveillance pour sa fraîcheur (4 récents sur 10 le 19/12).
    {"url": "https://ngojobsinafrica.com/feed/",                "type": "ong", "scope": "both"},
    {"url": "https://ngojobsite.com/feed/",                     "type": "ong", "scope": "intl"},
    # ── 8) FUN-MOOC · tous les cours ouverts, et non les cinquante premiers ───────────────
    # C'est la PAGINATION qui ouvre le catalogue, 50 cours par page. L'API range les cours ouverts
    # d'abord, les fermés ensuite : mesuré le 24/12/2026, 265 ouverts sur 574, tous avant le 300e.
    # Sept pages les couvrent, avec une de marge ; les cinq suivantes ne servaient que des cours
    # fermés. C'est UNE plateforme, pas sept : docs/ETAT-ACTUEL.md le dit.
    *[{"url": f"https://www.fun-mooc.fr/api/v1.0/courses/?limit=50&offset={_o}",
       "type": "formation", "scope": "both", **_FUN_MOOC}
      for _o in range(50, 350, 50)],
    # ── 9) LE PLAN DU SITE : une troisième porte, trouvée le 18/12/2026 ───────────────────
    # jobivoire.ci avait été refusé DEUX FOIS (v4.16, puis le 11/12) : « zéro lien d'offre
    # extrait, quel que soit le motif essayé ». C'était vrai de sa page de liste. En
    # l'ouvrant dans un navigateur sans tête, on voit vingt offres apparaître après coup,
    # mais AUCUNE réponse JSON n'est échangée : les données arrivent inscrites dans la page,
    # pas par une API. Ni la voie HTML ni la voie JSON ne l'ouvraient, donc.
    #
    # La porte, c'était son PLAN DU SITE. /plan-du-site est une page rendue par le serveur,
    # avec de vraies ancres `<a href>` et de vrais intitulés : 536 offres listées, 30 lues
    # par `fetch_html_listing` sans une ligne de code nouvelle. La méthode se range donc à
    # côté des deux autres : liste rendue par le serveur, API derrière le JavaScript, et
    # maintenant plan du site.
    # Attention — cela ne vaut QUE pour un plan du site en HTML. Un sitemap.xml ne porte que
    # des URL, sans intitulé : `yaemploi-ici.com/sitemap.xml` en aligne 140 et le lecteur
    # n'en tire rien, faute de titre. Vérifié aussi sur emploisbenin.bj (sitemap-jobs.xml) et
    # matchworks.app (6 944 offres en XML) : même limite.
    # robots.txt de jobivoire n'interdit que /manager, /mon-compte, /paiement et /mes-achats.
    {"url": "https://www.jobivoire.ci/plan-du-site",           "type": "emploi", "scope": "both",
     "kind": "html", "motif": r"/job/[A-Za-z0-9_-]{9}$"},
    # MinaJobs (Cameroun) : son /feed rend une page HTML en 200 — le faux 404 habituel, qui
    # l'avait fait écarter quelques heures plus tôt. Sa page /emplois, elle, est rendue par
    # le serveur : 17 offres lues, employeurs nommés. RÉSERVE ASSUMÉE : les intitulés portent
    # le bandeau du site en préfixe (« À la une Nouveau Temps complet 02 Intégrateurs… »).
    # C'est laid et ça reste exact : le poste et son nombre y sont, et on ne réécrit pas le
    # titre d'une source, sous peine de lui faire dire ce qu'elle ne dit pas.
    # Le motif est ANCRÉ sur $, comme l'exige le garde-fou de tests/test_sources_locales.py —
    # et c'est lui qui l'a rattrapé : la première version ne l'était pas et aurait happé les
    # sous-pages. Vérifié après correction : les mêmes 17 offres, aucune perte. Exiger en plus
    # l'identifiant numérique final ferait tomber à 10 : plusieurs offres n'en portent pas.
    {"url": "https://minajobs.net/emplois",                    "type": "emploi", "scope": "both", "pays_defaut": "cm",
     "kind": "html", "motif": r"/emploi[s]?/[a-z0-9][a-z0-9-]{8,}$"},
    # Jobberman (Nigeria) : /feed répond 404, la page de liste est rendue par le serveur.
    # 16 offres, intitulés nets (« Customer Support & Software Implementation Officer »).
    {"url": "https://www.jobberman.com/jobs",                  "type": "emploi", "scope": "both", "pays_defaut": "ng",
     "kind": "html", "motif": r"/listings/[a-z0-9][a-z0-9-]{8,}$"},

    # ══ ÉLARGISSEMENT DU 19/12/2026 · LES RUBRIQUES ════════════════════════════════════════
    # OBJECTIF : les quatre domaines autres que l'emploi. Au 18/12 : bourse 13, formation 14,
    # fellowship 8, ONG 4 — contre un objectif de 50. Les sites neufs manquent, mais les sites
    # DÉJÀ au catalogue publient chacun dans dix à vingt rubriques, et chaque rubrique a son
    # propre flux. Un même site rend donc dix offres par flux au lieu de dix en tout.
    #
    # COMMENT LES RUBRIQUES ONT ÉTÉ TROUVÉES. Pas devinées : lues. Deviner les slugs a échoué
    # le 18/12 (/category/scholarships/feed/ vide sur l'un, 404 sur l'autre, et deux sites
    # n'utilisent aucun préfixe /category/). On lit maintenant le category-sitemap.xml de
    # chaque site, qui liste ses rubriques réelles. 118 candidates relevées ainsi.
    #
    # CE QUI LES A ÉCARTÉES, dans l'ordre où la mesure est tombée :
    #   118 candidates sondées -> 100 retenues, 18 vides.
    #   -62 : apport propre insuffisant (moins de 4 URL que les flux déjà déclarés ne servent
    #         pas) OU plafond de SIX requêtes par hôte et par cycle, flux déjà déclarés
    #         COMPRIS. Mesurés à 33 et 30 au moment du tri ; la frontière entre les deux a
    #         bougé ensuite, voir les MISES DE CÔTÉ plus bas. La cadence du cron n'est pas dans
    #         le dépôt (elle vit dans la crontab du VPS) : on ne sait pas combien de fois par
    #         jour on frapperait, et dix-sept requêtes par cycle sur un petit WordPress, c'est
    #         se comporter comme ce qu'on prétend ne pas être.
    #   -10 : GELÉES. Elles répondent 200, rendent dix à douze éléments, et ces éléments sont
    #         de vraies opportunités — closes. mladiinfo.eu sert du 2026 dans son flux général
    #         et du 2019-2025 dans ses six rubriques : ses archives ne sont plus alimentées.
    #         Voir fraicheur_de_flux() : c'est la mesure que les contrôles n'avaient pas, et
    #         la raison pour laquelle les deux sondes la font désormais à chaque passage.
    #   -1  : youthopportunitieshub /category/jobs/ — doublon mesuré du flux général.
    # Restent 24, toutes vérifiées le 19/12 : robots.txt, statut, titres, fraîcheur.
    # Apport global MESURÉ : +221 URL distinctes au-dessus des 82 que ces hôtes servaient déjà.
    #
    # LE PLAFOND SE PAIE OÙ LE CATALOGUE EST RICHE. Sur scholarshipregion.com il fallait en
    # retirer une ; l'apport brut désignait la rubrique « fellowships » (8 URL propres). On a
    # retiré une BOURSE à la place (phd-scholarships, 9) : fellowship est le domaine le plus
    # pauvre, bourse le mieux servi. Un classement par volume seul coupe là où ça manque.
    *[{"url": _u, "type": _t, "scope": "both"} for _u, _t in (
        # scholars4dev — quatre axes qui ne se recouvrent pas : un pays, une discipline, une
        # éligibilité, une échéance. 8 à 9 URL propres chacune.
        ("https://www.scholars4dev.com/canada-scholarships/feed/", "bourse"),
        ("https://www.scholars4dev.com/engineering-scholarships/feed/", "bourse"),
        ("https://www.scholars4dev.com/any-developing-country-scholarships/feed/", "bourse"),
        ("https://www.scholars4dev.com/april-june-deadline/feed/", "bourse"),
        # opportunitydesk — le flux général a été désactivé le 18/12 (35 s de délai) ; ses
        # rubriques, elles, répondent en une seconde.
        ("https://opportunitydesk.org/category/fellowships-and-scholarships/masters-postgraduate/feed/",
         "bourse"),
        ("https://opportunitydesk.org/category/training-and-conference/feed/", "formation"),
        ("https://opportunitydesk.org/category/jobs-and-internships/volunteering/feed/", "benevolat"),
        # oyaop — ses rubriques ne portent pas de préfixe /category/, d'où l'échec des slugs
        # devinés le 18/12. Chemins relevés dans son sitemap.
        ("https://oyaop.com/opportunities/competitions-and-awards/feed/", "bourse"),
        ("https://oyaop.com/opportunities/exchange-programs/feed/", "bourse"),
        ("https://oyaop.com/opportunities/internships/feed/", "emploi"),
        ("https://oyaop.com/opportunities/conferences/feed/", "formation"),
        # scholarshipregion — les rubriques par public (femmes, Nigéria) sont celles qui
        # apportent le plus de propre : 10 sur 10 hors socle.
        ("https://www.scholarshipregion.com/category/scholarships-for-women/feed/", "bourse"),
        ("https://www.scholarshipregion.com/category/scholarships-for-nigerians/feed/", "bourse"),
        ("https://www.scholarshipregion.com/category/competitions/feed/", "bourse"),
        ("https://www.scholarshipregion.com/category/internships/feed/", "emploi"),
        ("https://www.scholarshipregion.com/category/scholarships/fellowships/feed/",
         "fellowship"),
        # opportunitiesforyouth — six rubriques, dont les deux seules sources « ONG » et
        # « fellowship » gagnées ce jour-là en dehors de scholarshipregion.
        ("https://opportunitiesforyouth.org/category/short-courses/feed/", "formation"),
        ("https://opportunitiesforyouth.org/category/conferences/feed/", "formation"),
        ("https://opportunitiesforyouth.org/category/fellowship/feed/", "fellowship"),
        ("https://opportunitiesforyouth.org/category/volunteering/feed/", "benevolat"),
        # youthopportunitieshub — déjà quatre flux déclarés, donc deux places restantes sous
        # le plafond. RÉSERVE ÉCRITE : /entrepreneurship/ mêle un vrai prix (« Africa AiPreneur
        # Prize 2027 ») et un billet de blog (« What business can I start with R500 »). Gardée
        # avec la même réserve que profellow.com : le bruit se voit, il ne fait pas postuler
        # dans le vide. Si le ratio se dégrade, elle part.
        ("https://youthopportunitieshub.com/category/entrepreneurship/feed/", "formation"),
        ("https://youthopportunitieshub.com/category/internships/feed/", "emploi"),
    )],

    # ── LES ARTICLES QUI SORTENT DU FLUX, relevés le 31/12/2026 ────────────────────────────
    # Un flux ne rend que ses dix derniers articles. Le stage rémunéré de la FAO pour l'Afrique, paru le 21 septembre et ouvert jusqu'au
    # 31 décembre, était sur deux de ces sites et n'est jamais arrivé chez nous. Sur cinq mois, 220 appels encore ouverts manquaient ainsi.
    # Ces sites sont sous WordPress, qui rend cent articles entiers par demande, avec leur rubrique : `collecte.lire_archives` y lit
    # chaque jour les trois derniers jours, et `main.rattraper_les_vieux_appels` remonte cinq mois une fois par mois.
    # robots.txt lu pour chacun : `/wp-json/` est permis. scholars4dev.com n'y est pas : ses conditions interdisent la reproduction.
    # Quatre flux devenus inutiles sont partis, pour rester à six demandes par site : ce qu'ils rendaient est ici.
    *[{"url": f"https://{_h}/wp-json/wp/v2/posts?per_page=100&_fields=date,link,title,content,class_list", "kind": "archives",
       "type": "bourse", "scope": "both"} for _h in (
        "www.opportunitiesforafricans.com", "opportunitydesk.org", "opportunitiesforyouth.org", "oyaop.com",
        "youthopportunitieshub.com", "www.opportunitiescircle.com")],

    # ── ÉLARGISSEMENT DU 19/12/2026 (2e passe) · LES PLACES LIBRES ────────────────────────
    # Celle-ci ne part pas d'une liste de sites, mais d'un COMPTE : après la 1re passe, le
    # catalogue servait fellowship 8 et ong 6. On a cherché où il restait de la place SOUS le
    # plafond de six requêtes par hôte, et ce que cette place pouvait rendre aux deux domaines
    # les plus pauvres. Cinq places sur opportunitiescircle.com, une sur opportunitydesk.org,
    # une sur scholars4dev.com, une sur oyaop.com.
    #
    # LE SITE AVAIT COUPÉ SES FLUX PAR RUBRIQUE. Les 23 rubriques d'opportunitiescircle sont
    # réelles — son category-sitemap.xml les donne — mais /<rubrique>/feed/ y répond 200 en
    # servant du HTML, pas du XML : les flux par rubrique sont désactivés, alors que le flux
    # GÉNÉRAL, lui, est bien du RSS. La 1re passe aurait conclu « 12 rubriques vides » et serait
    # passée à autre chose. C'est la deuxième porte qui ouvre ici : la page de rubrique est
    # rendue par le serveur et porte ses offres dans un <h3> propre. D'où `kind: html`.
    #
    # CE QUE LE MOTIF DOIT ÉVITER. Le lecteur HTML fait porter le motif sur l'URL du lien et
    # prend le TEXTE du lien comme titre. Or ici les liens de rubrique sont, comme les offres,
    # des slugs à la racine : un motif large rendrait « Exchange Programs » comme une offre.
    # Le motif exige donc un slug d'au moins 20 caractères, ce que les rubriques n'ont pas et
    # que les offres ont toutes. Vérifié en faisant tourner le vrai lecteur sur les dix pages :
    # aucune rubrique n'a fuité, 2027 partout.
    #
    # CE QUE CES PAGES COÛTENT. Une page de rubrique pèse ~460 Ko, contre quelques Ko pour un
    # flux. Cinq rubriques, c'est ~2,3 Mo par cycle sur ce seul hôte. C'est le prix d'un site
    # qui a coupé ses flux ; on l'écrit pour que ce soit le premier endroit où regarder si le
    # temps de collecte se dégrade.
    *[{"url": _u, "type": _t, "kind": "html",
       "motif": r"opportunitiescircle\.com/[a-z0-9-]{20,}/$", "scope": "both"} for _u, _t in (
        ("https://www.opportunitiescircle.com/fellowships/",    "fellowship"),
        ("https://www.opportunitiescircle.com/training/",       "formation"),
        ("https://www.opportunitiescircle.com/online-courses/",  "formation"),
        ("https://www.opportunitiescircle.com/summer-course/",   "formation"),
    )],
    # Opportunity Desk, rubrique « grants » : la DERNIÈRE place libre de cet hôte. On lui a
    # préféré « awards-and-grants », qui apportait pourtant un élément de plus (8 nouveaux
    # contre 7), parce que ses titres mélangent prix d'étudiants et financements d'organisation :
    # elle serait entrée sous une étiquette à moitié fausse. « grants » sert vraiment du
    # financement (fonds ETH4D, Canada Fund for Local Initiatives, GSMA Innovation Fund). Un
    # élément de moins et un type vrai valent mieux qu'un élément de plus et un type approximatif
    # — c'est la correction qu'on venait de faire sur le flux général d'Opportunities for Youth.
    # Réserve écrite : 3 des 10 éléments sont les propres annonces du site (« ODIC 2026 »,
    # « 100 Global Scholarships… Closing Soon »). Sept offres réelles sur dix, c'est au-dessus
    # de ce qu'on exige, mais si la part d'auto-promotion monte, elle part.
    {"url": "https://opportunitydesk.org/category/grants/feed/", "type": "financement", "scope": "both"},

    # ══ SOURCES OFFICIELLES, mesurées le 23/12/2026 ══════════════════════════════════════
    # La question du Propriétaire : les sources officielles de chaque pays et les organismes
    # internationaux sont-ils pris en compte ? Réponse mesurée ce jour-là : non, quatre
    # domaines sur 134 sources. Chaque entrée ci-dessous a été lue, titres compris, avec son
    # robots.txt. Ce qu'on ne LIT pas mais où l'on ENVOIE vit dans sources_officielles.PORTAILS.
    #
    # ── Bourses ──
    # Direction des Bourses du Bénin : les bourses de coopération ouvertes aux Béninois (Chine,
    # BID, Égypte…), publiées par l'État. Le flux le plus utile de tout ce lot.
    {"url": "https://bourses.enseignementsuperieur.gouv.bj/feed/", "type": "bourse", "scope": "both",
     "officiel": 1, "national": 1, "eligibles": "bj", "organisme": "Direction des Bourses du Bénin",
     # « Bourse chinoise 2027-2028 » ne nomme aucun domaine : sans ceci, une étudiante en droit
     # ne la verrait jamais. Le séminaire et les inscriptions, eux, ne sont pas des bourses.
     "tous_domaines": 1, "sauf": r"(?i)s[ée]minaire|sélections? à titre payant|allocations universitaires"},
    # CampusBourses : 378 programmes, dont 30 encore ouverts, avec la LISTE des nationalités
    # admises. Les programmes clos sont écartés à la lecture (voir lire_campusbourses).
    {"url": "https://bourses-api.campusfrance.org/sgetgrants/fr", "type": "bourse", "scope": "intl",
     "kind": "campusbourses", "officiel": 1, "organisme": "Campus France"},
    # ── Organismes internationaux ──
    {"url": "https://careers.un.org/jobfeed", "type": "emploi", "scope": "intl", "kind": "onu",
     "officiel": 1, "organisme": "Nations unies"},
    *[{"url": (f"{_h}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList"
               f"&finder=findReqs;siteNumber={_s},limit=200,sortBy=POSTING_DATES_DESC"),
       "type": "emploi", "scope": "intl", "kind": "oracle", "site": _s, "officiel": 1, "organisme": _o}
      for _h, _s, _o in (
        ("https://estm.fa.em2.oraclecloud.com", "CX_2003", "FNUAP (ONU)"),
        ("https://fa-evlj-saasfaprod1.fa.ocs.oraclecloud.com", "CX_1001", "OIM (ONU)"),
    )],
    # Leur flux RSS vit sous /services/, que leur robots.txt interdit : on lit la page de
    # recherche, autorisée. Pour l'UA et l'OIT, elle est en JavaScript : on lit le plan du site,
    # publié pour les robots.
    *[{"url": f"https://{_h}/search/?q=&sortColumn=referencedate&sortDirection=desc", "type": "emploi",
       "scope": "intl", "kind": "html", "motif": r"/job/[^/]+/\d+/?$", "officiel": 1, "organisme": _o}
      for _h, _o in (
        ("careers.unesco.org", "UNESCO"), ("jobs.itu.int", "UIT (ONU)"), ("careers.icrc.org", "CICR"),
        ("careers.unido.org", "ONUDI"), ("jobs.enabel.be", "Enabel (Belgique)"),
    )],
    {"url": "https://jobs.au.int/sitemap.xml", "type": "emploi", "scope": "intl", "kind": "sitemap",
     "motif": r"/job/([^/]+)/\d+/?$", "officiel": 1, "organisme": "Union africaine",
     "eligibles": ",".join(sorted(i for i, p in so.PAYS.items() if p["continent"] == "AF"))},
    {"url": "https://jobs.ilo.org/sitemap.xml", "type": "emploi", "scope": "intl", "kind": "sitemap",
     "motif": r"/job/([^/]+)/\d+/?$", "officiel": 1, "organisme": "OIT (ONU)"},
    # ── Coopérations et services publics de l'emploi ──
    {"url": "https://careers.luxdev.lu/go/Tous-les-postes/8586955/", "type": "emploi", "scope": "intl",
     "kind": "html", "motif": r"/job/[^/]+/\d+/?$", "officiel": 1, "organisme": "LuxDev (Luxembourg)"},
    {"url": "https://expertise-france.gestmax.fr/search/list", "type": "emploi", "scope": "intl",
     "kind": "html", "requete": True, "motif": r"gestmax\.fr/\d+/1/[a-z0-9-]+/fr_FR$",
     "officiel": 1, "organisme": "Expertise France"},
    # Guichet-Emplois : le filtre fsrc=32 ne garde que les offres ouvertes aux candidats
    # étrangers. Trois le jour de la mesure : peu, mais toutes accessibles.
    {"url": "https://www.jobbank.gc.ca/jobsearch/feed/jobSearchRSSfeed?fsrc=32&sort=D&rows=100",
     "type": "emploi", "scope": "intl", "officiel": 1, "national": 1, "pays": "ca",
     "organisme": "Guichet-Emplois Canada"},
    {"url": "https://euraxess.ec.europa.eu/job-feed", "type": "emploi", "scope": "intl",
     "officiel": 1, "organisme": "EURAXESS (UE)"},
    # ── France (v5.3), lue le 31/12/2026 à la demande du Propriétaire : « Quelqu'un en France qui cherche une alternance, un travail un stage,
    # NexMove lui présente quoi ? » Réponse mesurée ce jour-là : trois stages et treize emplois.
    # PASS est le portail de l'État pour les stages et l'apprentissage. Son robots.txt n'interdit que l'administration du site.
    *[{"url": f"https://www.pass.fonction-publique.gouv.fr/flux/{_f}", "type": _t, "scope": "both", "kind": "pass",
       "officiel": 1, "national": 1, "organisme": "Service public français"} for _f, _t in (("offres_stages", "stage"), ("offres", "alternance"))],
    # « Choisir le service public » ne sert que ses vingt dernières annonces par flux, et un flux par domaine : chacun a son jour de la semaine, le site ne
    # reçoit donc que cinq demandes par jour au plus. `Rss_Contract=2267` ne garde que les postes ouverts aux contractuels, les seuls qu'un étranger non
    # européen peut occuper. Laissés : défense, renseignement, justice et sécurité, où l'emploi est le plus souvent réservé aux Français.
    *[{"url": f"https://place-ep-recrute.talent-soft.com/handlers/offerRss.ashx?LCID=1036&Rss_Contract=2267&Rss_JobFamily={_c}", "type": "emploi",
       "scope": "both", "kind": "service_public", "officiel": 1, "national": 1, "pays": "fr", "organisme": "Service public français", "jour": _i % 7}
      for _i, _c in enumerate((3522, 3521, 3516, 3520, 3528, 3509, 3530, 3508, 3513, 3525, 3531, 3505, 3503, 3514, 3526, 3507, 3510, 3517, 3523, 3524, 3506, 3504, 3515, 3519))],
    # Les postes français en Afrique : ambassades, IRD, experts auprès des ministères. Le pays est dans l'annonce.
    {"url": "https://place-ep-recrute.talent-soft.com/handlers/offerRss.ashx?LCID=1036&Rss_JobGeographicalArea=19", "type": "emploi", "scope": "both",
     "kind": "service_public", "officiel": 1, "national": 1, "organisme": "Service public français"},
    # Agences nationales de l'emploi des pays voisins : c'est là que vivent les métiers manuels
    # que les organismes internationaux ne publient jamais.
    {"url": "https://anpetogo.org/offres", "type": "emploi", "scope": "both", "kind": "html",
     "motif": r"/offres/[a-z0-9-]{8,}$", "officiel": 1, "national": 1, "pays": "tg", "organisme": "ANPE Togo",
     # Elle relaie aussi des postes à Genève ou Brasilia, notés « Autre pays » : ils passaient pour des postes togolais.
     "ailleurs": r"([^,()]{3,40}), Autre pays"},
    {"url": "https://fnecm.org/offres", "type": "emploi", "scope": "both", "kind": "html",
     "motif": r"/offre/[A-Z0-9-]{4,}$", "officiel": 1, "national": 1, "pays": "cm", "organisme": "FNE Cameroun"},
    {"url": "https://nelex.gov.ng/jobs", "type": "emploi", "scope": "both", "kind": "html",
     "motif": r"/job/[a-z0-9-]{8,}$", "officiel": 1, "national": 1, "pays": "ng", "organisme": "NELEX Nigéria"},
    {"url": "https://onape.td/feed/?post_type=job_listing", "type": "emploi", "scope": "both",
     "officiel": 1, "national": 1, "pays": "td", "organisme": "ONAPE Tchad"},
    {"url": "https://anpe-mali.org/feed/?post_type=job_listing", "type": "emploi", "scope": "both",
     "officiel": 1, "national": 1, "pays": "ml", "organisme": "ANPE Mali"},

    # ══ LES AUTRES VOIES ET LES AUTRES CONTINENTS, mesurés le 23/12/2026 (v4.66) ══════════
    # La demande du Propriétaire : trouver comment servir les sites écartés, « tous les
    # continents », et « pas seulement pour les recherches des Béninois ». Chaque entrée a été
    # lue, titres compris, robots.txt vérifié. Aucune ne contourne un refus : quand la page est
    # fermée, on prend la voie que l'éditeur ouvre lui-même (plan du site, flux, API).
    #
    # ── Organismes écartés en v4.65 ──
    {"url": "https://jobs.unicef.org/sitemap.xml", "type": "emploi", "scope": "intl", "kind": "unicef",
     "officiel": 1, "organisme": "UNICEF"},
    *[{"url": f"https://unvacancies.org/feed.xml{_q}", "type": _t, "scope": "intl", "kind": "unvacancies",
       "officiel": 1, "organisme": "Système des Nations unies (via unvacancies.org)"}
      for _q, _t in (("", "emploi"), ("?organization=undp", "emploi"), ("?organization=wfp", "emploi"),
                     ("?organization=unhcr", "emploi"), ("?grade=intern", "stage"))],
    # ── Services publics ouverts aux étrangers ──
    # NHS Jobs : la santé britannique. Les titres de sage-femme et d'infirmière n'existaient
    # presque nulle part dans le pool.
    *[{"url": f"https://www.jobs.nhs.uk/api/v1/search_xml?keyword={_k}", "type": "emploi", "scope": "intl",
       "kind": "nhs", "officiel": 1, "national": 1, "pays": "gb", "organisme": "NHS Jobs (Royaume-Uni)"}
      for _k in ("midwife", "nurse", "sponsorship")],
    # Service public suédois. « english » écarte l'essentiel des annonces qui exigent le suédois.
    {"url": "https://jobsearch.api.jobtechdev.se/search?q=english&limit=40", "type": "emploi", "scope": "intl",
     "kind": "json", "chemin": "hits", "titre_min": 6,
     "champs": {"titre": "headline", "url": "webpage_url", "resume": "workplace_address.municipality"},
     "sauf": r"[åäöÅÄÖ]",                  # un titre en suédois annonce un poste en suédois
     "officiel": 1, "national": 1, "pays": "se", "organisme": "Arbetsförmedlingen (Suède)"},
    # ── Afrique ──
    *[{"url": f"https://www.myjobmag.{_d}/jobsxml.xml", "type": "emploi", "scope": "both", "pays": _p}
      for _d, _p in (("com", "ng"), ("co.ke", "ke"), ("co.za", "za"), ("co.uk", "gb"))],
    *[{"url": f"https://www.brightermonday.co.{_p}/jobs", "type": "emploi", "scope": "both", "pays": _p,
       "kind": "html", "motif": r"/listings/[a-z0-9][a-z0-9-]{8,}$"} for _p in ("ke", "ug")],
    {"url": "https://www.mediacongo.net/emplois.html", "type": "emploi", "scope": "both", "pays": "cd",
     "kind": "html", "motif": r"emploi-societe-\d+_[a-z0-9_]+\.html$"},
    {"url": "https://senjob.com/sn/offres-d-emploi.php", "type": "emploi", "scope": "both", "pays": "sn",
     "kind": "html", "motif": r"/jobseekers/[a-z0-9-]+_e_\d+\.html$"},
    {"url": "https://www.asako.mg/sitemap-jobs.xml", "type": "emploi", "scope": "both", "pays": "mg",
     "kind": "sitemap", "motif": r"/annonces/([a-z0-9-]+?)-[0-9a-f]{8}$", "limite": 80},
    {"url": "https://vacancymail.co.zw/jobs/", "type": "emploi", "scope": "both", "pays": "zw",
     "kind": "html", "motif": r"/jobs/[a-z0-9-]+-\d{4,}/$", "titre_adresse": r"/jobs/([a-z0-9-]+)-\d{4,}/$"},
    {"url": "https://www.emploitic.com/offres-d-emploi", "type": "emploi", "scope": "both", "pays": "dz",
     "kind": "html", "motif": r"/offres-d-emploi/[a-z0-9-]+/[a-z0-9-]+-[a-z0-9]{5}$",
     "titre_adresse": r"/([a-z0-9-]+)-[a-z0-9]{5}$"},
    {"url": "https://wuzzuf.net/sitemap-job-1.xml", "type": "emploi", "scope": "both",
     "kind": "sitemap", "motif": r"/jobs/p/[a-z0-9]{8,}-([a-z0-9-]{8,})$", "limite": 80, "pays_en_fin": 1},
    # ── Moyen-Orient : hôtellerie, santé, chantier, là où l'on recrute le plus à l'étranger ──
    {"url": "https://careersingulf.com/jb-xml-sitemap.php", "type": "emploi", "scope": "intl",
     "kind": "sitemap", "motif": r"/job/[a-z0-9-]+/([a-z0-9-]{6,})/\d+$", "limite": 200,
     "region": so.REGION_GOLFE},
    {"url": "https://www.arabjobs.com", "type": "emploi", "scope": "intl",
     "kind": "html", "motif": r"/en/jobs/j/[a-z0-9-]+/[a-z-]+/\d+$",
     "titre_adresse": r"/j/([a-z0-9-]+)/[a-z-]+/\d+$"},
    # ── Europe et monde ──
    {"url": "https://eurobrussels.com/jobs", "type": "emploi", "scope": "intl",
     "kind": "html", "motif": r"/job_display/\d+/[^/]{8,}$"},
    {"url": "https://www.jobs.ac.uk/search/?keywords=phd", "type": "emploi", "scope": "intl", "pays": "gb",
     "kind": "html", "motif": r"/job/[A-Z]{3}\d{3}/[a-z0-9-]{8,}$"},
    {"url": "https://www.environmentjob.co.uk/jobs.rss", "type": "emploi", "scope": "intl", "pays": "gb"},
    {"url": "https://www.devnetjobs.org/", "type": "ong", "scope": "both",
     "kind": "html", "garde_requete": True, "motif": r"/jobdescription\.aspx$"},
    # ── Amériques : le premier site d'emploi numérique d'Amérique latine, par son API publique ──
    *[{"url": f"https://www.getonbrd.com/api/v0/categories/{_c}/jobs?per_page=40", "type": "emploi", "scope": "intl",
       "kind": "json", "chemin": "data", "titre_min": 6,
       "champs": {"titre": "attributes.title", "url": "links.public_url", "resume": "attributes.functions"}}
      for _c in ("programming", "customer-support", "operations-management")],
    # ── Télétravail ──
    {"url": "https://www.workingnomads.com/api/exposed_jobs/", "type": "emploi", "scope": "intl",
     "kind": "json", "chemin": "", "titre_min": 6,
     "champs": {"titre": "title", "url": "url", "resume": "category_name"}},
]
# ── SOURCES OFFICIELLES REFUSÉES le 23/12/2026, chacune avec sa raison ────────────────────
#   · PNUD (jobs.undp.org) — robots.txt « Disallow: / ». Son API répond sur un autre hôte :
#     passer par là serait contourner le refus. On y envoie la personne, on ne la lit pas.
#   · BID (jobs.iadb.org) — lisible, mais réservée aux ressortissants de ses pays membres.
#   · OCDE et institutions de l'UE — ressortissants des membres seulement.
#   · HCR, PAM, AUF, BAD, FMI — mur anti-robot (202, 403, 429).
#   VOIES TROUVÉES en v4.66, le même jour. UNICEF : son plan du site, publié pour les robots,
#   liste ses postes. PNUD, HCR, PAM, Banque mondiale : le flux qu'unvacancies.org offre aux
#   autres sites, et l'API de ReliefWeb. Restent sans voie : AUF, BAD, FMI.
# ── SITES REFUSÉS le 31/12/2026, en cherchant des offres au Bénin ──
#   · afriqueemplois.com : « strictement interdit d'utiliser des systèmes automatisés pour accéder au Site ». Même éditeur et mêmes annonces
#     qu'emploisbenin.bj, dont les conditions disent la même chose : à régler avec lui par une demande d'accord, pas par un deuxième lecteur.
#   · cdiscussion.com : « ne pas utiliser de robot, spider, scraper ». · yop.l-frii.com : pas d'extraction ni de réutilisation commerciale sans
#     autorisation. · unjoblink.org et orabank.net : 403. · recruiting.ultipro.com (TechnoServe) : robots.txt ferme la recherche d'offres.
#   · africarrieres.com : reproduction interdite, et ses huit offres du Bénin sont celles d'AGL, de l'IITA et de M-KOPA, déjà lues à la source.
#   · jobs.enabel.be et jobs.plan-international.org : lisibles, zéro poste au Bénin ce jour-là. · celtiis.bj : pas de page d'offres (404).
# ── SITES PRIVÉS REFUSÉS le 23/12/2026 (v4.66) ──
#   · LinkedIn — « strictly prohibited » en tête du robots.txt, Disallow: /. Voir employeurs.py.
#   · SmartRecruiters, Rekrute, Jobzella, Akhtaboot, landing.jobs, jobspresso, emprego.co.mz,
#     jobsrwanda.com — interdits par robots.txt.
#   · Bayt, GulfTalent, Seek, JobStreet, Fuzu, Careers24, Impactpool, emploi.ci,
#     emploi.cm, africawork.com, Dreamjob, Jobillico, CharityJob, HelloWork, Apec — mur (403).
#   · freejobalert.com — concours de l'État indien, fermés aux étrangers et bavards.
#   · catererglobal.com — laisse nos lectures sans réponse jusqu'au délai (deux fois sur deux).
#   · hosco.com (4 annonces dans la page servie), sciencecareers.org (chaires universitaires),
#     realworkfromanywhere.com (XML invalide) — lus, et sans utilité.
#   · jobsinchina.com — annonces sans aucune date : impossible de savoir si elles vivent encore.
#   · CEDEAO, OIF, CAMES, AfCFTA, IGAD : leurs flux servent des ACTUALITÉS, pas des postes.
#   · COMESA (gelée depuis 2024) · Congo ACPE (liens sans titre) · ANPE Niger (403).
# ── SITES NON AJOUTÉS, chacun avec la raison RELEVÉE le 11/12/2026 ────────────────────────
# Cette liste existe pour qu'on ne redemande pas deux fois la même chose, et pour qu'on sache
# quoi reprendre si un site change. Tous restent atteignables par la recherche web (Tavily),
# qui indexe les pages rendues : ne pas être dans le catalogue n'est pas être invisible.
#
# Liste rendue en JavaScript — aucun lien d'offre dans le HTML servi :
#   · jobbenin.com — refus de v4.16 MAINTENU et revérifié : l'accueil ne sert que des
#     href="/void(0);" et /offres ne contient aucun lien d'offre côté serveur.
#   · jobivoire.ci — REFUS LEVÉ LE 18/12/2026, par son PLAN DU SITE : voir l'entrée du
#     catalogue. Le refus portait sur sa page de liste, et il était exact.
#   RÉOUVERT LE 18/12/2026 — « rendu en JavaScript » n'est plus un refus définitif. Une page
#   en JavaScript interroge une API, et cette API, elle, répond en JSON. C'est ainsi que
#   FUN-MOOC est entré le 13/12 et l'ANIP le 18/12. La méthode, pour la prochaine fois :
#   ouvrir la page dans un navigateur sans tête, écouter les réponses de type JSON, garder
#   celle qui porte la liste, et la déclarer en `kind: "json"`. Les deux sites ci-dessus
#   RE-SONDÉS DE CETTE FAÇON LE 18/12/2026, les deux. Résultat :
#   · jobivoire.ci n'échange AUCUNE réponse JSON — ses données arrivent inscrites dans la
#     page. Ni la voie HTML ni la voie JSON ne l'ouvraient. C'est son plan du site qui l'a
#     ouvert, et il est désormais déclaré.
#   · jobbenin.com répond 403 à toute lecture automatique depuis le 18/12 (sa page de liste
#     comme son plan du site), là où elle répondait 200 le 11/12. Et quand on l'ouvre dans un
#     navigateur sans tête, la page se rend entièrement — 66 liens — SANS la moindre offre :
#     rien que des rubriques, dans toutes les catégories essayées. Le site est vivant et ne
#     publie rien. Ce n'était donc jamais une affaire de JavaScript.
#   La dette de mesure est soldée pour ces deux-là.
#
# Accès refusé à un lecteur automatique (on ne contourne pas) :
#   · anpe.bj — http 503 sur toutes les tentatives.
#   · emploibenin.com — http 403.      · devex.com — http 403.
#   · fr.jooble.org — http 403.
#   · fr.indeed.com — http 401, et un robots.txt de 166 règles. Indeed interdit le moissonnage
#     dans ses conditions d'utilisation : c'est un non définitif, pas un obstacle technique.
#
# Pas d'offre individuelle au motif testé — la page ne sert que de la navigation, des rubriques
# ou des pages d'institution :
#   · setondji.org — RAISON CORRIGÉE le 18/12/2026, et c'est une correction qui compte : son
#     sitemap aligne 186 pages /explore/opportunites/<id>, donc les offres existent bel et
#     bien, contrairement à ce qu'on avait écrit. Mais son robots.txt INTERDIT ce chemin.
#     C'est un non, pas un obstacle : on ne le contourne pas. La raison de novembre (« des
#     types, pas des offres ») était fausse ; celle-ci est définitive.
#   · careers.au.int et ecowas.int/careers (pages d'institution ; les flux trouvés sont des
#     fils d'actualité, pas des vacances de poste)
#   · gdiz-benin.com/careers et /fr/nous-rejoindre (pages corporate, pas de liste de postes)
#   · beninformations.bj · emploibougebenin.com · optioncarriere.bj
#
# Zéro lien exploitable relevé :
#   · travail.gouv.bj · concoursfonctionpublique.gouv.bj · service-public.bj · offresdemplois.bj
#   · emploi.bsmgroupe.com
#
# opportunitiesforafricans.com : DÉJÀ présent plus haut dans ce catalogue (type bourse).
#
# ── REFUS DU 18/12/2026, sur 260 candidates sondées ───────────────────────────────────────
# Même discipline : on écrit pourquoi, pour ne pas redemander deux fois la même chose.
#
# robots.txt INTERDIT le chemin — c'est un non, pas un obstacle :
#   · api.coursera.org — l'API du catalogue répond parfaitement, et robots.txt l'interdit.
#     On ne la déclare pas. C'est la règle du projet, pas une appréciation : un refus écrit
#     se respecte même quand la porte n'est pas fermée à clé.
#   · unjobs.org · jobs.undp.org — mêmes raisons, mêmes conséquences.
#
# Accès refusé à un lecteur automatique (403, 503, ou un mur anti-robot) :
#   · coordinationsud.org et charityjob.co.uk répondent 200… avec « Just a moment… », la page
#     d'attente de Cloudflare. HTTP 200 ne veut pas dire « servi » : il faut lire le corps.
#   · scholarshiptab.com · scholarshipscorner.website · classcentral.com · futurelearn.com
#   · open.edu/openlearn · auf.org · afdb.org · academicpositions.com · findaphd.com
#   · infobourses.com · youthhubafrica.org · opportunitiesforyoungkenyans.co.ke
#   · devjobsmail.com · devex.com · careers.un.org · daad.de (503)
#   Essayés aussi sans le « www » : même refus, sauf opportunitiesforyouth.org, où le domaine
#   nu répond là où le sous-domaine www échoue. Vérifier les deux formes coûte une requête.
#
# L'API existe mais demande une inscription — demandée, pas contournée :
#   · api.reliefweb.int — la v1 est hors service, la v2 exige un « appname » approuvé.
#     Demandé le 20/12/2026 par leur formulaire, **approuvé le 21/12/2026**. Câblée dans
#     `fetch_reliefweb()` ; l'appname vit dans le .env du serveur (RELIEFWEB_APPNAME), jamais ici.
#     Mesure du 21/12/2026 qui justifie le détour : le flux RSS sert 20 entrées mondiales et
#     **zéro mention du Bénin** ; l'API filtre par pays — 862 offres dans le monde, dont Nigeria 26,
#     Tchad 12, Sénégal 9, Cameroun 6, Côte d'Ivoire 4, Mali 4, Ghana 3, Niger 3, Togo 2, Bénin 0
#     ce jour-là. Le Bénin seul ne remplit pas une page : c'est la région qui fait la source.
#
# Le flux RSS a disparu, l'adresse ne répond plus (404, 410, 500) :
#   · remoteok.com/index.rss (410 — mais son API répond, elle est déclarée plus haut)
#   · nodesk.co · myjobmag.com · joblistghana.com · jobsinghana.com · brightermonday.co.ke
#   · jobberman.com · fuzu.com · rekrute.com · impactpool.org · idealist.org · globaljobs.org
#   · unicef.org · wfp.org · ilo.org · unv.org · alison.com · oercommons.org
#   · unevoc.unesco.org · campusfrance.org · mooc-francophone.com (410) · wemakescholars.com
#   · etudionsaletranger.fr · boursesetudiants.com · jeunesafricains.com · freeeducator.com
#   · jobs.ac.uk (500) · remotive.com (ses flux par métier ; le générique marche)
#
# Une page HTML servie en 200 à l'adresse d'un flux — le faux 404, le plus trompeur de tous,
# parce que rien dans le code HTTP ne le signale :
#   · minajobs.net · ngcareers.com · senjob.com · justremote.co · hotnigerianjobs.com
#   · emploidakar.com · emploi.educarriere.ci · emploisenegal.com
#
# Le nom de domaine n'existe pas — vérifié au DNS, pas déduit d'une erreur de proxy :
#   · bourses-afrique.com · ngojobs.africa · humanitarian.careers · opportunitiesnest.com
#   · scholarshipsinafrica.com · opportunitiesbox.org · africanjobboard.com · jobsinafrica.com
#   · scholarshipsgrantsloan.com · talents2africa.com · nigerianjobsonline.com
#   Ces noms venaient de MES suppositions, pas d'une source. Ils sont listés pour qu'on ne
#   les ressuppose pas.
#
# Le flux répond et sert de VRAIS éléments, mais pas ce qu'on cherche — écarté sur LECTURE
# des titres, après avoir passé toute la vérification technique. C'est la catégorie la plus
# importante de cette liste, parce que c'est la seule qu'un automate ne voit pas :
#   · jobwebethiopia.com — ne sert plus que du spam de casino (« Fixbet Giriş Kılavuzu »).
#     Les cinq autres sites de la même famille « jobweb » sont sains et déclarés.
#   · youthvillage.co.za — actualité people (« Kwaito Star Msawawa Passes Away »).
#   · fundsforngos.org (domaine principal) — contenu de démarchage (« A Sample Grant
#     Proposal on… »), pas des appels. Son www2 et fundsforcompanies publient les vrais, mais
#     refusent le serveur de production (403, le 24/12/2026) : retirés, un refus est un refus.
#   · euremotejobs.com, atingi.org, studyabroadnations.com, profellow.com — des ARTICLES de
#     blog, pas des annonces. ProFellow est quand même gardé, pour ses récapitulatifs de
#     dates limites ; les trois autres non.
#   · reliefweb.int/updates — des rapports de situation, pas des opportunités.
#   · erasmus-plus.ec.europa.eu et topuniversities.com — de l'actualité institutionnelle et
#     des fiches d'université.
#   · les rubriques « jobs » et « grants » d'opportunitiesforafricans, et la rubrique
#     « scholarships » de mladiinfo — contenu périmé. Relevé ÉTENDU le 19/12/2026 : ce ne
#     sont pas une ou deux rubriques de mladiinfo mais les SIX, de 2019 à 2025. Voir les
#     « GELÉES » plus bas, où la mesure complète est écrite.
#
# Doublon mesuré : la rubrique sert la même chose que le flux général (URL comparées) :
#   · scholarshiproar.com/category/scholarships (9 éléments sur 10 en commun)
#   · scholarshipregion.com/category/scholarships (8 sur 10)
#   · les variantes /feed/atom/ des sites déjà déclarés · himalayas.app/jobs/api (son RSS
#     sert plus d'offres) · reliefweb.int/training?legacy-river-page=2 (identique à la page 1)
#
# Flux valide mais VIDE le jour de la mesure — ni mort ni utile, donc non déclaré :
#   · novojob.com pour le Togo, le Burkina, le Mali, le Niger, la Guinée, le Gabon, le Congo
#     et le Cameroun. Seule la Côte d'Ivoire sert des offres ; le Bénin reste déclaré et vide,
#     par choix assumé depuis la v4.16. Ajouter huit flux vides, c'est huit requêtes par cycle
#     pour rien.
#   · onze libellés de métier de Jobicy et quatre de We Work Remotely, sur les trente-cinq
#     essayés. Les dix-neuf et onze qui servent des offres sont déclarés.
#
# ── REFUS DU 19/12/2026, sur 118 rubriques sondées ────────────────────────────────────────
# Une rubrique de site déjà déclaré a son propre flux. 118 relevées dans les
# category-sitemap.xml (lues, pas devinées : voir le bloc du 19/12 plus haut), 24 retenues.
#
# GELÉES — le refus NEUF de cette journée, et le seul qu'aucun contrôle précédent n'attrapait.
# Elles répondent 200, rendent dix à douze éléments, leurs titres sont de vraies opportunités.
# Ces opportunités sont closes. Une source gelée est pire qu'une source absente : elle fait
# postuler dans le vide. Même raison que matchworks.app derrière ENABLE_MATCHWORKS.
#   · mladiinfo.eu — SIX rubriques (scholarships, scholarships/fellowship, grants,
#     volunteering, trainings-conferences, jobs-internships) : 2019 à 2025. Son flux GÉNÉRAL,
#     lui, ne sert que du 2026 et reste déclaré. Le site vit ; ses archives de rubrique ne sont
#     plus alimentées. C'est précisément ce qui rend le défaut invisible.
#     Sa rubrique « volunteering » avait de surcroît un second défaut : elle sert le
#     recrutement interne de MladiInfo, pas des opportunités ouvertes à tous.
#   · opportunitydesk.org/category/fellowships-and-scholarships/study-abroad (2 récents sur 10)
#   · scholars4dev.com/germany-scholarships (3/11) et /training-scholarships (4/11) — deux
#     rubriques dormantes d'un site par ailleurs à jour : quatre de ses rubriques sont gardées.
#   · oyaop.com/opportunities/entrepreneurship-events (4/10)
# La mesure est désormais faite à CHAQUE passage des deux sondes, pas une seule fois ici.
#
# MISES DE CÔTÉ, ni mortes ni gelées : 62 rubriques qui servent des éléments récents et que
# l'on n'a PAS déclarées. Deux motifs, mesurés à 33 et 30 au moment du tri — la frontière
# entre les deux a bougé quand la mesure de fraîcheur a retiré six candidates de plus, donc on
# ne prétend pas ici dire laquelle relève de quel motif :
#   · APPORT PROPRE INSUFFISANT — moins de 4 URL que les flux déjà déclarés ne servent pas.
#     Une rubrique qui recopie le flux général coûte une requête par cycle pour rien.
#   · PLAFOND DE SIX REQUÊTES PAR HÔTE ET PAR CYCLE, flux déjà déclarés compris. La cadence du
#     cron n'est pas dans le dépôt — elle vit dans la crontab du VPS — donc on ignore combien
#     de fois par jour on frapperait.
# Les 62 sont listées dans l'historique de suivi du 19/12/2026, avec le nombre d'éléments
# relevé pour chacune : c'est le vivier à re-mesurer si le plafond est relevé un jour.
#
# ── CE QUE « ONG » VOULAIT DIRE — séparation du 19/12/2026 ────────────────────────────────
# Le type « ong » ne nommait pas un domaine, il nommait un SECTEUR, et sous ce mot vivaient
# trois offres qui ne s'adressent pas aux mêmes personnes et n'appellent pas le même dossier :
#
#   · « ong »         — un POSTE dans une ONG. On y postule avec un CV.
#                       ngojobsite.com (10 titres sur 10 : « Accountant at DRDI-DAG »,
#                       « M&E Officer at DRDI-DAG »…), reliefweb.int/jobs.
#   · « financement »  — une SUBVENTION pour un projet, une organisation, une startup. On n'y
#                       postule pas avec un CV mais avec un projet et un budget.
#                       terravivagrants.org (« Africa AiPreneur Prize 2027 »),
#                       opportunitydesk/grants (« ETH4D Grant », « GSMA Innovation Fund »).
#   · « benevolat »   — un ENGAGEMENT non rémunéré : ambassadeur, mentor, conseil de jeunes.
#                       Les deux rubriques « volunteering » (« Parliament Youth Ambassador »,
#                       « Open Call for Volunteer Mentors », « Youth Policy Board »).
#
# POURQUOI CE N'EST PAS QU'UNE QUESTION DE COMPTE. « ong » était rangé AVEC « emploi » dans le
# filtre de `_feed_candidates` : quelqu'un qui demandait un emploi recevait donc des subventions
# pour ONG et des appels à bénévoles. Un jeune à qui l'on répond « voici un emploi » en lui
# servant un appel à mentors bénévoles perd son temps, et nous perdons sa confiance. La
# séparation corrige d'abord cela ; le compte par domaine n'en est que la conséquence.
#
# CE QUE LA SÉPARATION NE RÈGLE PAS. Elle ne crée pas de sources : 7 sources deviennent
# 2 « ong » + 3 « financement » + 2 « benevolat ». Aucun des trois n'approche 50. Un domaine
# découpé en trois n'est pas un domaine trois fois mieux pourvu, et il ne faut pas lire la
# table d'ETAT-ACTUEL autrement.

# ── REFUS DU 19/12/2026 (2e passe), sur les places libres ─────────────────────────────────
# Cette passe visait les deux domaines les plus pauvres. Trois places libres sont restées
# VIDES, et c'est un résultat, pas un abandon : on ne remplit pas un quota avec une source
# qu'il faudrait mal étiqueter.
#   · scholars4dev.com/fellowship — 3 éléments, dont un billet collant sans année (UNICAF),
#     un article de liste (« Top 8 International Fellowships ») et une offre de 2023. Le
#     domaine fellowship est le plus pauvre du catalogue, et cette rubrique l'aurait rempli
#     d'un chiffre sans le remplir d'offres. La place de cet hôte reste libre.
#   · scholars4dev.com/non-degree-scholarships — 10 éléments, 9 nouveaux, titres réels. Refusée
#     sur son TYPE : sondée en « formation », elle sert en fait des bourses d'études nommées
#     (Marshal Papworth, Global UGRAD, Gilman, DAAD). L'ajouter en formation aurait refait
#     exactement l'erreur corrigée le matin même sur le flux général d'Opportunities for Youth.
#     En « bourse », son apport réel tombe dans le domaine le mieux pourvu.
#   · oyaop.com/opportunities/scholarships-and-fellowships — 10 éléments mais 3 nouveaux
#     seulement : les cinq flux déjà déclarés de cet hôte servent déjà le reste.
#   · opportunitiescircle.com/jobs — 3 éléments, tous les RECRUTEMENTS DU SITE LUI-MÊME
#     (« Join Our Team », « Hiring Operation Manager at Opportunities Circle »). Même défaut
#     que la rubrique volunteering de MladiInfo, relevé plus haut.
#   · opportunitiescircle.com/grants (1 élément) et /phd-fellowships (1 élément) — vérifié sur
#     le HTML brut : le site n'y a réellement qu'un article. Une page de 460 Ko par cycle pour
#     une offre, dans les deux domaines les plus pauvres, ne se justifie pas.
#   · opportunitiescircle.com/awards (4 nouveaux) — écartée au profit de /summer-course
#     (3 nouveaux) pour le 5e et dernier créneau de l'hôte : un élément de moins, mais en
#     formation (19 sources) plutôt qu'en bourse (25). Même arbitrage qu'en 1re passe.
#     /conferences est tombée d'elle-même : 4 éléments, mais 2 seulement que les quatre autres
#     rubriques retenues ne servaient pas déjà.
#   · opportunitiescircle.com/expire-opportunities — une rubrique que le site consacre aux
#     offres EXPIRÉES. Nommée ici pour qu'elle ne soit jamais sondée par erreur.

def _source_active(s: dict) -> bool:
    env = s.get("active_env")
    return True if not env else str(os.getenv(env, "")).strip().lower() in ("1", "true", "yes", "on", "oui")


# Flux RSS supplémentaires ajoutables sans toucher au code (URLs séparées par des virgules ; scope 'both').
for _u in (u.strip() for u in os.getenv("SOURCE_FEEDS_EXTRA", "").split(",") if u.strip()):
    SOURCE_CATALOG.append({"url": _u, "type": "bourse", "scope": "both"})

_SOURCE_META = {s["url"]: s for s in SOURCE_CATALOG}
# Liste plate des feeds ACTIFS (rétro-compat : ingest_feeds itère dessus).
SOURCE_FEEDS = [s["url"] for s in SOURCE_CATALOG if _source_active(s)]


def du_jour(jour: int) -> list:
    """Les sources actives à lire ce jour de la semaine (0 = lundi) : toutes, sauf celles qui ont un autre jour à elles."""
    return [s for s in (_SOURCE_META.get(u) or {"url": u} for u in SOURCE_FEEDS) if s.get("jour", jour) == jour]
