"""Tu ou vous, comme la personne (v4.97).

Le bot tutoie. Quelqu'un qui écrit « pouvez-vous m'aider ? » recevait « envoie ton CV » : une familiarité qu'il n'a pas choisie.
Ici : lire la forme qu'elle emploie, et passer au vouvoiement tout ce qui lui est envoyé.

Les textes du bot restent écrits une seule fois, au « tu ». `vouvoyer` les convertit au moment de l'envoi, avec des verbes connus d'avance :
une conjugaison devinée se lit comme une faute. Un seul mot qu'on ne sait pas convertir, et le message part entier au « tu », comme avant.
"""
import contextvars
import logging
import re

logger = logging.getLogger("forge-nex")

# La forme de la personne à qui l'on répond, pour les invites d'IA construites loin de sa session.
VOUS: contextvars.ContextVar = contextvars.ContextVar("vous", default=False)

# ── 1. Lire la forme de la personne ─────────────────────────────────────────────────────────

_ENTRE_GUILLEMETS = re.compile(r"«[^»]*»?|“[^”]*”?|\"[^\"]*\"?")
_RAPPORTE = re.compile(r"\b(?:message|sms|mail|e-?mail|annonce|recruteur|agence|entreprise|dame|monsieur|quelqu'?un|il|elle|ils|elles|on)\b[^.?!]{0,40}"
                       r"\b(?:dit|disent|dis(?:ai[st]|aient)|écrit|ecrit|demandé?|demande|demandent|répondu|repondu|envoyé|envoye|reçu|recu)\b.*", re.I | re.S)
# « Mon patron me dit vous êtes viré » : c'est lui qui parle.
_RAPPORTE_PROCHE = re.compile(r"\b(?:mon|ma|mes|le|la|un|une)\s+[\w-]+\s+(?:me|m'|nous)\s*(?:a|ont)?\s*(?:dit|disent|disait|répète|repete|écrit|ecrit)\b.*", re.I | re.S)
_SANS_VOUS = re.compile(r"\brendez[- ]vous\b|^\W*allez\b(?=\s*[,!.]|\s+(?:bonne|bye|merci|ciao|au revoir|à\s))", re.I)
_EZ_AUTRES = {"chez", "assez", "nez", "rez", "suez", "fez", "gomez", "lopez", "perez", "sanchez", "martinez", "rodriguez", "gonzalez", "fernandez",
              "hernandez", "ramirez", "alvarez", "gutierrez", "dominguez", "vasquez", "vazquez", "velasquez", "jimenez", "nunez", "valdez", "cortez",
              "cadez", "ez", "oyez", "biz", "sofitez", "rendez"}
_TU = re.compile(r"\b(?:tu|toi|ton|ta|tes|te|stp)\b|\bt['’ ](?:es|as|a|en|y|avais|étais|etais|appelles?|aides?|inquiète)\b", re.I)
_LE_TON = re.compile(r"\b(?:le|un|ce|du|au|bon|même|quel|quelle|son) ton\b", re.I)
_VOUS_MOT = re.compile(r"\b(?:vous|votre|vos|vs (?=\w+ez\b)|(?:dites|faites|êtes|etes)\b)", re.I)
_VERBES_MOI = r"(?:aide|dis|donne|montre|envoie|envoi|trouve|cherche|explique|propose|parle|écris|ecris|fais|rappelle|conseille|guide|oriente|corrige|prépare|prepare)"
_TU_IMPERATIF = re.compile(rf"(?:^|[.!?,;]\s*|\b(?:et|alors|donc|plaît|plait|svp|bonjour|salut|bonsoir)\s+){_VERBES_MOI}[- ]?(?:moi|nous)\b", re.I)
_VOUS_ENTENDU = re.compile(r"^\W*(?:\w+\s+)?(?:aider|donner|montrer|envoyer|trouver|chercher|expliquer|proposer|parler|orienter|guider)[- ](?:moi|nous)\b", re.I)

_DIT_VOUS = re.compile(r"\bvouvoi\w*[- ]moi\b|\bvouvoyez\b|\b(?:arr[êe]te[sz]?|cesse[sz]?|[ée]vite[sz]?) de me tutoyer\b|\bne me (?:tutoie[sz]?|tutoyez) (?:pas|plus)\b|"
                       r"\bme tutoie[sz]? pas\b|\bpourquoi\b[^.?!]{0,25}\btuto|\b(?:peux|peut|pouvez|pourrais|pourriez|préfère|prefere|veux|voudrais|aimerais)\b"
                       r"[^.?!]{0,25}\b(?:vouvoyer|vouvoie|vouvoyiez|vouvoiement)\b|\b(?:pas|sans|plus) de tutoiement\b|\b(?:pas|sans) tutoiement\b|"
                       r"\bdi[st](?:es)?[- ]moi vous\b", re.I)
_DIT_TU = re.compile(r"\btutoie[sz]?[- ]moi\b|\btutoyez[- ]moi\b|\b(?:peux|peut|pouvez|pourrais|pourriez|préfère|prefere|veux|voudrais|aimerais|on)\b"
                     r"[^.?!]{0,25}\b(?:tutoyer|tutoie|tutoyiez|tutoiement|dire tu)\b|\b(?:pas besoin|pas la peine|inutile|arr[êe]te[sz]?) de (?:me )?vouvoyer\b|"
                     r"\bne me vouvo\w+ (?:pas|plus)\b", re.I)


def demandee(texte: str) -> str:
    """« vous » ou « tu » si la personne DIT comment elle veut qu'on lui parle, sinon ""."""
    t = _ENTRE_GUILLEMETS.sub(" ", (texte or "").replace("’", "'"))
    if len(t) > 160:
        return ""
    return "vous" if _DIT_VOUS.search(t) else "tu" if _DIT_TU.search(t) else ""


_AUTOUR = re.compile(r"\b(?:s'il (?:te|vous) pla[iî]t|svp|stp|merci|bonjour|bonsoir|salut|si possible|d['’]accord|ok|oui|non|on|se|me|moi|tu|vous|je|j'|qu'|que|et|"
                     r"pas|ne|n'|c'est|mieux|plus|désormais|maintenant|aussi|bien|entre nous|alors|mais|pourquoi|est-ce|toujours|encore)\b", re.I)


def seulement(texte: str) -> str:
    """La forme demandée quand le message ne dit rien d'autre. « Vouvoyez-moi, et trouvez-moi un stage » attend aussi un stage."""
    dite = demandee(texte)
    if not dite:
        return ""
    t = (_DIT_VOUS if dite == "vous" else _DIT_TU).sub(" ", (texte or "").replace("’", "'"))
    return dite if len(re.findall(r"[a-zà-ÿ]{2,}", _AUTOUR.sub(" ", t), re.I)) <= 1 else ""


def lue(texte: str) -> str:
    """La forme que la personne emploie en nous parlant : « vous », « tu », « tu? » (un impératif seul), ou "" quand rien ne le dit.

    Un texte long, une citation ou des paroles rapportées ne disent rien d'elle : « ils m'ont dit : vous devez payer »."""
    t = (texte or "").replace("’", "'").strip()
    if not t or len(t) > 220 or t.count("\n") > 3:
        return ""
    t = _ENTRE_GUILLEMETS.sub(" ", t)
    t = re.sub(r":\s.*", " ", t, flags=re.S) if re.search(r":\s", t) else t
    t = _SANS_VOUS.sub(" ", _RAPPORTE.sub(" ", _RAPPORTE_PROCHE.sub(" ", t)))
    vous = bool(_VOUS_MOT.search(t) or _VOUS_ENTENDU.search(t)
                or any(m.lower() not in _EZ_AUTRES and len(m) > 3 and (m[0].islower() or i == 0)
                       for i, m in ((x.start(), x[0]) for x in re.finditer(r"\b\w+ez\b", t))))
    tu = bool(_TU.search(_LE_TON.sub(" ", t)))
    if vous and tu:
        return ""
    return "vous" if vous else "tu" if tu else "tu?" if _TU_IMPERATIF.search(t) else ""


def suivre(session: dict, texte: str) -> str:
    """Met à jour la forme gardée dans la session. Rend la forme si la personne vient de la demander, sinon ""."""
    dite = demandee(texte)
    if dite:
        session["forme"] = {"est": dite, "dite": True}
        return dite
    garde = session.get("forme") or {}
    if garde.get("dite"):
        return ""                                   # ce qu'elle a demandé tient, quoi qu'elle écrive ensuite
    vu = lue(texte)
    # « dis moi » s'écrit souvent pour « dites-moi » : seul, il ne fait pas revenir au « tu » quelqu'un qui vouvoie.
    if vu == "vous" or (vu == "tu" and garde):
        session["forme"] = {"est": vu}
    return ""


def vouvoie(session: dict) -> bool:
    return ((session or {}).get("forme") or {}).get("est") == "vous"


# ── 2. Conjuguer : la 2e personne du singulier vers le pluriel ──────────────────────────────

_IRREGULIERS = dict(x.split(":") for x in (
    "es:êtes as:avez vas:allez fais:faites refais:refaites dis:dites redis:redites peux:pouvez veux:voulez dois:devez sais:savez vois:voyez "
    "revois:revoyez reçois:recevez viens:venez reviens:revenez préviens:prévenez deviens:devenez souviens:souvenez tiens:tenez obtiens:obtenez "
    "retiens:retenez maintiens:maintenez prends:prenez reprends:reprenez apprends:apprenez comprends:comprenez mets:mettez remets:remettez "
    "permets:permettez promets:promettez transmets:transmettez soumets:soumettez admets:admettez écris:écrivez réécris:réécrivez décris:décrivez "
    "inscris:inscrivez lis:lisez relis:relisez élis:élisez suis:suivez poursuis:poursuivez vis:vivez crois:croyez connais:connaissez "
    "reconnais:reconnaissez pars:partez repars:repartez sors:sortez sers:servez dors:dormez sens:sentez ressens:ressentez conduis:conduisez "
    "construis:construisez traduis:traduisez produis:produisez réduis:réduisez déduis:déduisez rejoins:rejoignez joins:joignez crains:craignez "
    "extrais:extrayez vaux:valez cours:courez perds:perdez convaincs:convainquez "
    "sois:soyez aies:ayez aie:ayez sache:sachez saches:sachiez veuille:veuillez ailles:alliez puisses:puissiez fasses:fassiez viennes:veniez "
    "obtiennes:obteniez prennes:preniez comprennes:compreniez reçoives:receviez doives:deviez veuilles:vouliez voies:voyiez "
    "achètes:achetez pèses:pesez lèves:levez relèves:relevez enlèves:enlevez mènes:menez amènes:amenez emmènes:emmenez "
    "préfères:préférez répètes:répétez complètes:complétez espères:espérez gères:gérez suggères:suggérez possèdes:possédez considères:considérez "
    "allèges:allégez accélères:accélérez intègres:intégrez cèdes:cédez repères:repérez récupères:récupérez exagères:exagérez "
    "inquiètes:inquiétez protèges:protégez règles:réglez énumères:énumérez révèles:révélez opères:opérez libères:libérez génères:générez "
    "appelles:appelez rappelles:rappelez épelles:épelez renouvelles:renouvelez jettes:jetez rejettes:rejetez projettes:projetez").split())
_GROUPE_2 = {x: x[:-1] + "ssez" for x in (
    "choisis finis remplis réussis réfléchis saisis agis définis fournis grandis convertis élargis garantis investis établis enrichis "
    "raccourcis approfondis réunis rebondis applaudis nourris guéris ralentis réagis bâtis vieillis franchis avertis").split()}
_SUBJONCTIF = re.compile(r"(?:pour|afin|avant|sans|bien|moins|jusqu['’]à ce|faut|faudrait|faille|vaut mieux|souhaite|voudrais|aimerais|quoi|possible|"
                         r"dommage|content|normal|important)\s+qu(?:e\s+|['’])[*_]*$", re.I)


def _pluriel(verbe: str, subjonctif: bool = False) -> str:
    """« envoies » → « envoyez ». "" quand on ne sait pas : mieux vaut ne pas convertir que se tromper."""
    v = verbe.lower()
    if v in _IRREGULIERS:
        return _IRREGULIERS[v]
    if v in _GROUPE_2:
        return _GROUPE_2[v]
    if v.endswith("ras") and len(v) > 4:
        return v[:-2] + "ez"
    if v.endswith("ais") and len(v) > 4:
        return v[:-3] + "iez"
    if v.endswith("ds") and len(v) > 4:
        return v[:-1] + "ez"
    if v.endswith("es") and len(v) > 3:
        base = v[:-2]
        if re.search(r"è[^aeiouyéè]+$", base) or re.search(r"(?:ell|ett)$", base) and v not in ("travailles",) and base[-3:] == "ell":
            return ""
        if re.search(r"[aou]i$", base):
            base = base[:-1] + "y"
        return base + ("iez" if subjonctif else "ez")
    return ""


# Les verbes que le bot emploie à l'impératif. Liste fermée : « demande », « note » ou « envoie » peuvent aussi être un nom, ou parler d'un autre.
_IMPERATIFS = set((
    "abandonne accepte accroche achète active adapte ajoute allège améliore annule appelle applique apporte apprends appuie arrête assure attends "
    "augmente autorise avance base bloque calcule change cherche choisis cible cite clique colle commence compare complète compresse compte concentre "
    "confirme conserve consulte contacte continue convertis copie corrige coupe crée crois décide découpe découvre décris demande démarre "
    "dépose détaille détermine développe dis dors écoute écris écarte efface élargis encourage enlève enregistre entraîne envoie essaie estime étudie "
    "évalue évite exige explique exporte fais ferme fie finis force fournis fusionne garde glisse gratte hésite identifie ignore illustre imprime indique "
    "informe inquiète inscris insiste installe invite joins justifie laisse lance limite lis liste mentionne mesure méfie mets mise modifie montre "
    "négocie nomme note numérise obtiens oublie ouvre organise paie paye parle parraine partage participe passe patiente pense personnalise planifie "
    "pose postule précise prends prépare présente préviens privilégie profite propose prouve publie quitte raconte rajoute rappelle rassemble rassure rate "
    "réagis réécris réessaie recharge recherche recommence reconnecte recopie redemande redis réduis réécoute refais reformule refuse regarde rejoins "
    "relance relis remets remplace remplis renonce renouvelle renseigne renvoie répare répète réponds repose reprends reprogramme respecte respire reste "
    "résume retape retiens retire retourne retouche retrouve réunis réussis reviens révise rédige sauvegarde sélectionne signale signe simplifie situe "
    "soigne souligne souviens suis supprime surveille tape télécharge tente termine teste tire touche traduis traite transfère transmets travaille trouve "
    "utilise va valide valorise vas verse vends vérifie viens vise visite voyage sois aie sache reconnais formule donne génère récupère gagne épelle retente finalise règle").split())
# Aussi un nom, ou souvent à la 3e personne : il leur faut une suite qui ne laisse pas de doute (« demande ton relevé », pas « demande de visa »).
_AUSSI_NOMS = set("demande note liste compte copie signe limite mesure change force cible visite mise base marche relance reste avance tente place touche "
                  "passe sauvegarde suis teste traite voyage présente active garde règle formule recherche".split())
_DETERMINANT = (r"(?=[\s*_]+(?:(?:le|la|les|un|une|ton|ta|tes|ce|cet|cette|ces|moi|me|que|qu|en|y|bien|ici|juste|simplement|directement|d'abord|aussi|plutôt|"
                r"toujours|seulement|chaque|tout|toutes|tous|plusieurs|deux|trois|comment|quel|quelle|quels|quelles|mon|ma|mes)\b|l['’]|d['’]abord|qu['’]|"
                r"à (?:ton|ta|tes|la suite|un|une)\b|/|«|`|\x02|\d))")
_PLUS_LIBRES = {"passe", "relance", "cible"}          # « Passe par Telegram », « Relance avec une cible plus haute »
# Jamais à la 3e personne dans nos textes : « Je n'y arrive pas, réessaie » s'adresse toujours à la personne.
_TOUJOURS = {"réessaie", "retente"}
_CLITIQUES = r"(?:(?:ne|me|te|le|la|les|lui|leur|nous|y|en)\s+|[nmtl]['’]\s*)*"
_MOT = r"[a-zà-öø-ÿœ]+"
_DEBUTS = (r"(?:pour|si|sinon|après|apres|avant|ensuite|puis|enfin|d['’]abord|dans|en|quand|voilà|merci|désolé|non|oui|bonjour|alors|donc|là|ici|maintenant|"
           r"sans|avec|dès|une fois|même|au|à|sur|et|mais|le plus|sache|pas|tant|depuis|comme|lorsque|note|attention|parfait|super|bien|ok|d['’]accord|"
           r"ça marche|entendu|noté|compris|bravo|courage|tu|toi|vas-y|allez|surtout|gratuit|exemple|astuce|conseil)\b")

_PROTEGE = re.compile(r"`[^`]*`|«[^»]*»|“[^”]*”|\"[^\"\n]{1,200}\"|https?://\S+|\S+@\S+|(?<!\w)/[a-zà-ÿ_]+|#\w+|(?-i:\bTU (?=[A-Z]))", re.I)
# Le trait de soulignement met en italique : « _Tape /terminer_ » commence bien par « Tape », et `\b` ne le voit pas.
_G, _D = r"(?<![^\W_])", r"(?![^\W_])"
_RESTE_TU = re.compile(rf"{_G}(?:tu|toi|te|ta|tes|tiens){_D}|{_G}(?<!-)t['’](?=[a-zà-ÿ])", re.I)
_SUJET = re.compile(r"\b(?:je|j['’]|il|elle|on|ils|elles|qui|ça|cela|nous|c['’]est|personne|nexmove)\b", re.I)


def _casse(modele: str, mot: str) -> str:
    if len(modele) > 1 and modele.isupper():
        return mot.upper()
    return mot[:1].upper() + mot[1:] if modele[:1].isupper() else mot


def _imp(verbe: str) -> str:
    v = verbe.lower()
    return _pluriel(v if v in _IRREGULIERS or v.endswith("s") else v + "s")


_TU_VERBE = re.compile(rf"{_G}(tu)([*_]*\s+[*_]*)({_CLITIQUES})([*_]*)({_MOT}){_D}", re.I)
_TOI_QUI = re.compile(rf"{_G}(toi)(\s+qui\s+)({_CLITIQUES})()({_MOT}){_D}", re.I)
_VERBE_TU = re.compile(rf"{_G}({_MOT})-(tu|toi){_D}", re.I)
_ENCLITIQUE = re.compile(rf"{_G}({_MOT})(?=-(?:moi|le|la|les|lui|leur|nous|y|en){_D}|-m['’]en\b)", re.I)
_DEBUT_IMP = re.compile(rf"((?:^|[.!?:;(→—–·•\n]|\b(?:et|ou|puis|alors|donc|mais|sinon|ensuite|surtout)\b|,)(?:[^\w«`\"/]|_)*(?:(?:et|ou|puis|alors|donc|mais|sinon|ensuite|surtout)\s+[*_]*)?)"
                        rf"((?:ne\s+|n['’])?{_CLITIQUES})({_MOT}){_D}", re.I)


def _phrase(p: str) -> str:
    """Une phrase, sans texte protégé dedans qui compte : verbes d'abord, puis pronoms et possessifs."""
    # 1. « tu ne les vois pas », « si tu veux ».
    def _tu(m):
        pl = _pluriel(m[5], bool(_SUBJONCTIF.search(p[:m.start()])))
        return f"{_casse(m[1], 'vous')}{m[2]}{m[3]}{m[4]}{_casse(m[5], pl)}\x01" if pl else m[0]
    p = re.sub(rf"{_G}(c)opie-colle{_D}", lambda m: _casse(m[1], "copiez-collez"), p, flags=re.I)
    p2 = _TOI_QUI.sub(_tu, _TU_VERBE.sub(_tu, p))

    # 2. « peux-tu », « souviens-toi », puis « dis-moi », « envoie-le ».
    def _inverse(m):
        pl = _pluriel(m[1]) if m[2].lower() == "tu" else (_imp(m[1]) if m[1].lower() in _IMPERATIFS else "")
        return f"{_casse(m[1], pl)}-{_casse(m[2], 'vous')}\x01" if pl else m[0]
    p2 = _VERBE_TU.sub(_inverse, p2)
    p2 = _ENCLITIQUE.sub(lambda m: _casse(m[1], _imp(m[1])) + "\x01" if m[1].lower() in _IMPERATIFS and _imp(m[1]) else m[0], p2)

    # 3. Les impératifs, de gauche à droite : chacun dit si la phrase s'adresse encore à la personne.
    sortie, i = [], 0
    for m in _DEBUT_IMP.finditer(p2):
        v = m[3].lower()
        if m.start(3) < i or (v not in _IMPERATIFS and not (v.endswith("s") and v[:-1] in _IMPERATIFS)):
            continue
        suite = p2[m.end():]
        if re.match(r"-(?:t-|il\b|elle\b|on\b)", suite):
            continue                                        # « cherche-t-elle » parle d'une autre personne
        if v in _AUSSI_NOMS or v.rstrip("s") in _AUSSI_NOMS:
            if not re.match(_DETERMINANT, suite, re.I) and not (v in _PLUS_LIBRES and re.match(r"[\s*_]+(?:au|aux|par|avec|si)\b", suite, re.I)):
                continue
        avant = "".join(sortie) + p2[i:m.start(2)]
        lie = re.search(r"(?:,|\b(?:et|ou|puis|alors|donc|mais|sinon|ensuite|surtout))[^\w]*(?:(?:et|ou|puis|alors|donc|mais|sinon|ensuite|surtout)\s+)?$", avant, re.I)
        tete = avant[:lie.start()] if lie else ""
        if v in _TOUJOURS:
            pass
        elif tete.strip() and not re.search(r"[.!?:;(→—–·•\n]\W*$", tete):
            dernier = tete.rfind("\x01")
            parle = dernier >= 0 and not _SUJET.search(tete[dernier:])
            debut = re.split(r"[.!?:;(→—–·•\n]", re.sub(r"\([^()]*\)", "", tete))[-1]
            debut = re.sub(r"^[^\w]*_*", "", debut)
            if not parle and not (re.match(r"[,]", avant[lie.start():]) and re.match(_DEBUTS, debut, re.I)) \
                    and not (re.match(r"sinon|alors|donc|puis|ensuite|surtout", avant[lie.start():], re.I) and "\x01" in tete):
                continue
        elif v.endswith("s") and v not in _IMPERATIFS:
            continue                                        # « listes » en tête de phrase est un nom
        pl = _imp(v)
        if not pl:
            continue
        sortie.append(p2[i:m.start(3)] + _casse(m[3], pl) + "\x01")
        i = m.end()
    p2 = "".join(sortie) + p2[i:]
    return p2


_POSSESSIFS = ((re.compile(r"\b(le|la|du|au|les|des|aux) (tien|tienne|tiens|tiennes)\b", re.I),
                lambda m: f"{m[1]} vôtre" + ("s" if m[2].lower().endswith("s") else "")),
               (re.compile(rf"{_G}(?<!-)t['’]as{_D}", re.I), lambda m: _casse(m[0], "vous avez")),
               (re.compile(rf"{_G}(?<!-)t['’](?=[a-zà-ÿ])", re.I), lambda m: _casse(m[0][0], "vous") + " "),
               (re.compile(rf"{_G}(?:te|toi){_D}", re.I), lambda m: _casse(m[0], "vous")),
               (re.compile(rf"{_G}tes{_D}", re.I), lambda m: _casse(m[0], "vos")),
               (re.compile(rf"{_G}ta{_D}", re.I), lambda m: _casse(m[0], "votre")),
               (re.compile(r"(?<!\ble )(?<!\bun )(?<!\bce )(?<!\bdu )(?<!\bau )(?<!\bbon )(?<!\bmême )(?<!\bquel )(?<![^\W_])ton(?![^\W_])", re.I), lambda m: _casse(m[0], "votre")))


def vouvoyer(texte: str) -> str:
    """Le même message au « vous », ou le texte d'origine s'il reste un seul mot qu'on ne sait pas convertir.

    Ce qui est à recopier (« entre guillemets », `code`, /commandes, liens) n'est pas touché."""
    t = texte or ""
    gardes: list = []

    def _cacher(m):
        gardes.append(m[0])
        return f"\x02{len(gardes) - 1}\x03"
    u = _phrase(_PROTEGE.sub(_cacher, t))
    for motif, rempl in _POSSESSIFS:
        u = motif.sub(rempl, u)
    if _RESTE_TU.search(u):
        logger.info(f"[ton] vouvoiement incomplet, message laissé au « tu » ({len(t)} caractères)")
        return t
    return re.sub(r"\x02(\d+)\x03", lambda m: gardes[int(m[1])], u.replace("\x01", ""))


# ── 3. Les réponses d'IA ────────────────────────────────────────────────────────────────────

_CONSIGNE_TU = re.compile(r"tuto(?:ie|yant|ient)", re.I)
_ECHANGE = {"tu": "vous", "ton": "votre", "tes": "vos", "vous": "tu", "votre": "ton", "vos": "tes"}


def accorder(invite: str) -> str:
    """L'invite qui demande de tutoyer demande de vouvoyer quand la personne vouvoie. Les deux ordres dans la même invite laisseraient
    le modèle choisir. Une invite qui n'en dit rien (lecture de CV, tri) ne change pas."""
    if not VOUS.get() or not _CONSIGNE_TU.search(invite or ""):
        return invite

    def _un(m):
        ordre = re.sub("tuto", lambda x: _casse(x[0] if not x[0].isupper() else "TUTO", "vouvo"), m[1], flags=re.I)
        return ordre + re.sub(r"« (tu|ton|tes|vous|votre|vos) »", lambda x: f"« {_ECHANGE[x[1]]} »", m[2])
    return (re.sub(r"(tuto(?:ie|yant|ient))([^\n.]{0,120})", _un, invite, flags=re.I)
            + "\nCette personne nous vouvoie : écris-lui « vous », « votre », « vos », même si le dialogue récent dit « tu ».")


_VOUS_RE = re.compile(r"\b(vous|votre|vos|v[ôo]tres?)\b", re.I)

# Conversions sûres, vérifiées une à une. Tout ce qui n'est pas ici n'est PAS converti :
# un vouvoiement résiduel se lit comme un ton un peu formel, une conjugaison ratée se lit
# comme une faute. Entre les deux, le choix est vite fait.
_TUTOIE_REGLES = [
    (r"\bvous\s+pourrez\b", "tu pourras"), (r"\bvous\s+pouvez\b", "tu peux"),
    (r"\bvous\s+devez\b", "tu dois"), (r"\bvous\s+devrez\b", "tu devras"),
    (r"\bvous\s+avez\b", "tu as"), (r"\bvous\s+aurez\b", "tu auras"),
    (r"\bvous\s+[êe]tes\b", "tu es"), (r"\bvous\s+serez\b", "tu seras"),
    (r"\bvous\s+souhaitez\b", "tu souhaites"), (r"\bvous\s+voulez\b", "tu veux"),
    (r"\bvous\s+visez\b", "tu vises"), (r"\bvous\s+cherchez\b", "tu cherches"),
    (r"\bvous\s+permettra\b", "te permettra"), (r"\bvous\s+permettront\b", "te permettront"),
    (r"\bvous\s+d[ée]marquer\b", "te démarquer"), (r"\bvous\s+former\b", "te former"),
    (r"\bvous\s+lancer\b", "te lancer"), (r"\bvous\s+orienter\b", "t'orienter"),
    (r"\bcommencez\b", "commence"), (r"\bprivil[ée]giez\b", "privilégie"),
    (r"\bvisez\b", "vise"), (r"\bchoisissez\b", "choisis"), (r"\bpensez\b", "pense"),
    (r"\bn'h[ée]sitez\s+pas\b", "n'hésite pas"), (r"\bgardez\b", "garde"),
    (r"\bvotre\s+cv\b", "ton CV"), (r"\bvotre\s+profil\b", "ton profil"),
    (r"\bvotre\s+parcours\b", "ton parcours"), (r"\bvotre\s+expertise\b", "ton expertise"),
    (r"\bvotre\s+niveau\b", "ton niveau"), (r"\bvotre\s+dossier\b", "ton dossier"),
    (r"\bvotre\s+candidature\b", "ta candidature"), (r"\bvotre\s+formation\b", "ta formation"),
    (r"\bvos\s+(comp[ée]tences|chances|options|atouts|acquis|projets)\b", r"tes \1"),
]


def tutoyer(texte: str) -> str:
    """Passe un texte au tutoiement — mais seulement si la conversion est COMPLÈTE.

    Le bot tutoie partout ; une invite demandait déjà le tutoiement, mais une invite n'est
    pas un garde-fou (constaté : « Commencez par… pour enrichir votre CV »). On convertit
    donc dans le code, avec une liste de règles vérifiées. S'il reste du vouvoiement après
    coup, on rend le texte D'ORIGINE : un ton formel se pardonne, une conjugaison cassée non.
    """
    t = texte or ""
    if VOUS.get() or not _VOUS_RE.search(t):
        return t
    out = t
    for motif, rempl in _TUTOIE_REGLES:
        out = re.sub(motif, rempl, out, flags=re.I)
    if _VOUS_RE.search(out):
        logger.info("[ton] vouvoiement non converti, texte laissé tel quel")
        return t
    if t[:1].isupper() and out[:1].islower():
        out = out[0].upper() + out[1:]      # « Commencez » ne doit pas devenir « commence »
    return out
