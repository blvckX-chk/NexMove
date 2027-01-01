"""Sources OFFICIELLES : pays, portails d'État, organismes internationaux, règles d'accès.

Module PUR (aucun réseau, aucun LLM) : tout est déterministe et testable. Les requêtes partent
de main.py, qui passe ici ce qu'il a reçu.

POURQUOI CE MODULE, posé le 23/12/2026. À la question « les sources officielles de chaque pays
sont-elles prises en compte ? », la mesure a répondu non : sur les 134 sources du catalogue,
quatre domaines étaient officiels (gouv.bj, ANIP, ReliefWeb, FUN-MOOC). Et l'outil ne
reconnaissait que dix pays comme destination.

TROIS NIVEAUX, À NE PAS CONFONDRE quand on parle de couverture :
  1. LUE       : on ingère ses annonces (SOURCE_CATALOG dans main.py, `"officiel": True`).
  2. ORIENTÉE  : on connaît le portail d'État, vérifié, et on y envoie la personne (PORTAILS).
  3. RECONNUE  : on sait que le pays existe, on n'a trouvé aucun portail lisible (PAYS seul).
`couverture()` compte les trois. Ne jamais annoncer le total du niveau 3 comme une couverture.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timezone
from html import unescape
from urllib.parse import unquote, urlparse

VERIFIE_LE = "2026-12-23"      # dernier passage de scripts/sonde-officiels.py


def plie(s) -> str:
    """Minuscules sans accents, apostrophes et espaces normalisés."""
    s = str(s or "").lower().replace("’", "'").replace("œ", "oe")
    if not s.isascii():
        s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


# ══ 1. LES PAYS ═══════════════════════════════════════════════════════════════════════════
# iso | nom | continent | indicatif | anglais | nationalité (féminin) | autres noms (;)
# UN SEUL tableau : main.py en tire ses alias géographiques, ses nationalités et ses
# indicatifs. Avant, trois tables partielles se contredisaient (« Nigéria » ici, « Nigeria »
# là) et un Nigérian se voyait refuser les offres « for Nigerians ».
# L'indicatif reste vide quand il est partagé (1, 7) : on ne devine pas un pays.
# Pas d'alias nu pour Maurice et Dominique (prénoms) ni pour la Grenade (ville d'Espagne).
# « * » marque une VILLE : elle désigne le pays quand on lit un lieu ou une destination, mais
# « sauf Cotonou » n'exclut pas le Bénin.
_TABLE_PAYS = """
dz|Algérie|AF|213|Algeria|algérienne|
ao|Angola|AF|244|Angola|angolaise|
bj|Bénin|AF|229|Benin|béninoise|*cotonou;*porto-novo;*parakou;*abomey-calavi;*abomey;*calavi;*bohicon;*ouidah;*djougou;*natitingou;*lokossa;*kandi
bw|Botswana|AF|267|Botswana|botswanaise|
bf|Burkina Faso|AF|226|Burkina Faso|burkinabè|burkina;*ouagadougou;burkinabé;burkinabe
bi|Burundi|AF|257|Burundi|burundaise|
cv|Cap-Vert|AF|238|Cape Verde|cap-verdienne|cabo verde
cm|Cameroun|AF|237|Cameroon|camerounaise|*yaounde;*douala
cf|Centrafrique|AF|236|Central African Republic|centrafricaine|république centrafricaine;rca
km|Comores|AF|269|Comoros|comorienne|
cg|Congo|AF|242|Congo|congolaise|congo-brazzaville;*brazzaville
cd|RD Congo|AF|243|Democratic Republic of the Congo|congolaise (RDC)|rdc;république démocratique du congo;congo-kinshasa;*kinshasa;drc;dr congo
ci|Côte d'Ivoire|AF|225|Ivory Coast|ivoirienne|ivoire;*abidjan;cote d'ivoire
dj|Djibouti|AF|253|Djibouti|djiboutienne|
eg|Égypte|AF|20|Egypt|égyptienne|
er|Érythrée|AF|291|Eritrea|érythréenne|
sz|Eswatini|AF|268|Eswatini|swazie|swaziland
et|Éthiopie|AF|251|Ethiopia|éthiopienne|*addis-abeba;*addis ababa
ga|Gabon|AF|241|Gabon|gabonaise|*libreville
gm|Gambie|AF|220|Gambia|gambienne|
gh|Ghana|AF|233|Ghana|ghanéenne|*accra
gn|Guinée|AF|224|Guinea|guinéenne|guinée conakry;*conakry
gw|Guinée-Bissau|AF|245|Guinea-Bissau|bissau-guinéenne|bissau
gq|Guinée équatoriale|AF|240|Equatorial Guinea|équato-guinéenne|
ke|Kenya|AF|254|Kenya|kényane|*nairobi
ls|Lesotho|AF|266|Lesotho|lésothienne|
lr|Libéria|AF|231|Liberia|libérienne|
ly|Libye|AF|218|Libya|libyenne|
mg|Madagascar|AF|261|Madagascar|malgache|
mw|Malawi|AF|265|Malawi|malawienne|
ml|Mali|AF|223|Mali|malienne|*bamako
ma|Maroc|AF|212|Morocco|marocaine|*casablanca;*rabat
mu|Maurice|AF|230|Mauritius|mauricienne|île maurice
mr|Mauritanie|AF|222|Mauritania|mauritanienne|
mz|Mozambique|AF|258|Mozambique|mozambicaine|
na|Namibie|AF|264|Namibia|namibienne|
ne|Niger|AF|227|Niger|nigérienne|*niamey
ng|Nigéria|AF|234|Nigeria|nigériane|*lagos;*abuja
ug|Ouganda|AF|256|Uganda|ougandaise|
rw|Rwanda|AF|250|Rwanda|rwandaise|*kigali
st|Sao Tomé-et-Principe|AF|239|Sao Tome and Principe|santoméenne|sao tomé
sn|Sénégal|AF|221|Senegal|sénégalaise|*dakar
sc|Seychelles|AF|248|Seychelles|seychelloise|
sl|Sierra Leone|AF|232|Sierra Leone|sierra-léonaise|
so|Somalie|AF|252|Somalia|somalienne|
sd|Soudan|AF|249|Sudan|soudanaise|
ss|Soudan du Sud|AF|211|South Sudan|sud-soudanaise|
za|Afrique du Sud|AF|27|South Africa|sud-africaine|
tz|Tanzanie|AF|255|Tanzania|tanzanienne|
td|Tchad|AF|235|Chad|tchadienne|*ndjamena;*n'djamena
tg|Togo|AF|228|Togo|togolaise|*lomé
tn|Tunisie|AF|216|Tunisia|tunisienne|*tunis
zm|Zambie|AF|260|Zambia|zambienne|
zw|Zimbabwe|AF|263|Zimbabwe|zimbabwéenne|
al|Albanie|EU|355|Albania|albanaise|
de|Allemagne|EU|49|Germany|allemande|germany;*berlin
ad|Andorre|EU|376|Andorra|andorrane|
at|Autriche|EU|43|Austria|autrichienne|
be|Belgique|EU|32|Belgium|belge|*bruxelles
by|Biélorussie|EU|375|Belarus|biélorusse|bélarus
ba|Bosnie-Herzégovine|EU|387|Bosnia and Herzegovina|bosnienne|bosnie
bg|Bulgarie|EU|359|Bulgaria|bulgare|
cy|Chypre|EU|357|Cyprus|chypriote|
hr|Croatie|EU|385|Croatia|croate|
dk|Danemark|EU|45|Denmark|danoise|
es|Espagne|EU|34|Spain|espagnole|
ee|Estonie|EU|372|Estonia|estonienne|
fi|Finlande|EU|358|Finland|finlandaise|
fr|France|EU|33|France|française|*paris;*lyon;*lille;*marseille;*toulouse;*bordeaux;*nantes;*rennes;*strasbourg;*montpellier;*grenoble;*toulon;*dijon;*villeurbanne;*clermont-ferrand;*saint-etienne;*le havre;*havre;*aix-en-provence;*nanterre;*creteil;*versailles;*ile-de-france;*perpignan;*besancon;*poitiers;*mulhouse;*limoges;*amiens;*nice, france;*nice france
gr|Grèce|EU|30|Greece|grecque|
hu|Hongrie|EU|36|Hungary|hongroise|
ie|Irlande|EU|353|Ireland|irlandaise|
is|Islande|EU|354|Iceland|islandaise|
it|Italie|EU|39|Italy|italienne|
xk|Kosovo|EU|383|Kosovo|kosovare|
lv|Lettonie|EU|371|Latvia|lettone|
li|Liechtenstein|EU|423|Liechtenstein|liechtensteinoise|
lt|Lituanie|EU|370|Lithuania|lituanienne|
lu|Luxembourg|EU|352|Luxembourg|luxembourgeoise|
mk|Macédoine du Nord|EU|389|North Macedonia|macédonienne|macédoine
mt|Malte|EU|356|Malta|maltaise|
md|Moldavie|EU|373|Moldova|moldave|
mc|Monaco|EU|377|Monaco|monégasque|
me|Monténégro|EU|382|Montenegro|monténégrine|
no|Norvège|EU|47|Norway|norvégienne|
nl|Pays-Bas|EU|31|Netherlands|néerlandaise|hollande
pl|Pologne|EU|48|Poland|polonaise|
pt|Portugal|EU|351|Portugal|portugaise|
cz|Tchéquie|EU|420|Czechia|tchèque|république tchèque;czech republic
ro|Roumanie|EU|40|Romania|roumaine|
gb|Royaume-Uni|EU|44|United Kingdom|britannique|angleterre;uk;grande-bretagne;*londres;écosse
ru|Russie|EU||Russia|russe|
sm|Saint-Marin|EU|378|San Marino|saint-marinaise|
rs|Serbie|EU|381|Serbia|serbe|
sk|Slovaquie|EU|421|Slovakia|slovaque|
si|Slovénie|EU|386|Slovenia|slovène|
se|Suède|EU|46|Sweden|suédoise|
ch|Suisse|EU|41|Switzerland|suisse|*genève
ua|Ukraine|EU|380|Ukraine|ukrainienne|
va|Vatican|EU||Holy See|vaticane|
ag|Antigua-et-Barbuda|AM||Antigua and Barbuda|antiguaise|antigua
ar|Argentine|AM|54|Argentina|argentine|
bs|Bahamas|AM||Bahamas|bahaméenne|
bb|Barbade|AM||Barbados|barbadienne|
bz|Belize|AM|501|Belize|bélizienne|
bo|Bolivie|AM|591|Bolivia|bolivienne|
br|Brésil|AM|55|Brazil|brésilienne|
ca|Canada|AM||Canada|canadienne|québec;*montréal;*toronto;*ottawa
cl|Chili|AM|56|Chile|chilienne|
co|Colombie|AM|57|Colombia|colombienne|
cr|Costa Rica|AM|506|Costa Rica|costaricienne|
cu|Cuba|AM|53|Cuba|cubaine|
dm|Dominique|AM||Dominica|dominiquaise|
do|République dominicaine|AM||Dominican Republic|dominicaine|
ec|Équateur|AM|593|Ecuador|équatorienne|
us|États-Unis|AM||United States|américaine|usa;etats-unis;u.s.a
gd|Grenade|AM||Grenada|grenadienne|
gt|Guatemala|AM|502|Guatemala|guatémaltèque|
gy|Guyana|AM|592|Guyana|guyanienne|
ht|Haïti|AM|509|Haiti|haïtienne|
hn|Honduras|AM|504|Honduras|hondurienne|
jm|Jamaïque|AM||Jamaica|jamaïcaine|
mx|Mexique|AM|52|Mexico|mexicaine|
ni|Nicaragua|AM|505|Nicaragua|nicaraguayenne|
pa|Panama|AM|507|Panama|panaméenne|
py|Paraguay|AM|595|Paraguay|paraguayenne|
pe|Pérou|AM|51|Peru|péruvienne|
kn|Saint-Christophe-et-Niévès|AM||Saint Kitts and Nevis|kittitienne|
lc|Sainte-Lucie|AM||Saint Lucia|saint-lucienne|
vc|Saint-Vincent-et-les-Grenadines|AM||Saint Vincent and the Grenadines|vincentaise|
sv|Salvador|AM|503|El Salvador|salvadorienne|el salvador
sr|Suriname|AM|597|Suriname|surinamaise|
tt|Trinité-et-Tobago|AM||Trinidad and Tobago|trinidadienne|
uy|Uruguay|AM|598|Uruguay|uruguayenne|
ve|Venezuela|AM|58|Venezuela|vénézuélienne|
af|Afghanistan|AS|93|Afghanistan|afghane|
sa|Arabie saoudite|AS|966|Saudi Arabia|saoudienne|
am|Arménie|AS|374|Armenia|arménienne|
az|Azerbaïdjan|AS|994|Azerbaijan|azerbaïdjanaise|
bh|Bahreïn|AS|973|Bahrain|bahreïnienne|
bd|Bangladesh|AS|880|Bangladesh|bangladaise|
bt|Bhoutan|AS|975|Bhutan|bhoutanaise|
mm|Birmanie|AS|95|Myanmar|birmane|
bn|Brunei|AS|673|Brunei|brunéienne|
kh|Cambodge|AS|855|Cambodia|cambodgienne|
cn|Chine|AS|86|China|chinoise|*pékin
kp|Corée du Nord|AS|850|North Korea|nord-coréenne|
kr|Corée du Sud|AS|82|South Korea|sud-coréenne|corée;*séoul
ae|Émirats arabes unis|AS|971|United Arab Emirates|émirienne|émirats;*dubaï;*dubai;uae
ge|Géorgie|AS|995|Georgia|géorgienne|
hk|Hong Kong|AS|852|Hong Kong|hongkongaise|
in|Inde|AS|91|India|indienne|
id|Indonésie|AS|62|Indonesia|indonésienne|
iq|Irak|AS|964|Iraq|irakienne|
ir|Iran|AS|98|Iran|iranienne|
il|Israël|AS|972|Israel|israélienne|
jp|Japon|AS|81|Japan|japonaise|*tokyo
jo|Jordanie|AS|962|Jordan|jordanienne|
kz|Kazakhstan|AS||Kazakhstan|kazakhe|
kg|Kirghizistan|AS|996|Kyrgyzstan|kirghize|
kw|Koweït|AS|965|Kuwait|koweïtienne|
la|Laos|AS|856|Laos|laotienne|
lb|Liban|AS|961|Lebanon|libanaise|
my|Malaisie|AS|60|Malaysia|malaisienne|
mv|Maldives|AS|960|Maldives|maldivienne|
mn|Mongolie|AS|976|Mongolia|mongole|
np|Népal|AS|977|Nepal|népalaise|
om|Oman|AS|968|Oman|omanaise|
uz|Ouzbékistan|AS|998|Uzbekistan|ouzbèke|
pk|Pakistan|AS|92|Pakistan|pakistanaise|
ps|Palestine|AS|970|Palestine|palestinienne|
ph|Philippines|AS|63|Philippines|philippine|
qa|Qatar|AS|974|Qatar|qatarienne|
sg|Singapour|AS|65|Singapore|singapourienne|
lk|Sri Lanka|AS|94|Sri Lanka|sri-lankaise|
sy|Syrie|AS|963|Syria|syrienne|
tj|Tadjikistan|AS|992|Tajikistan|tadjike|
tw|Taïwan|AS|886|Taiwan|taïwanaise|
th|Thaïlande|AS|66|Thailand|thaïlandaise|
tl|Timor oriental|AS|670|Timor-Leste|timoraise|
tm|Turkménistan|AS|993|Turkmenistan|turkmène|
tr|Turquie|AS|90|Turkey|turque|türkiye;*istanbul
vn|Vietnam|AS|84|Vietnam|vietnamienne|viet nam
ye|Yémen|AS|967|Yemen|yéménite|
au|Australie|OC|61|Australia|australienne|
fj|Fidji|OC|679|Fiji|fidjienne|
ki|Kiribati|OC|686|Kiribati|kiribatienne|
mh|Îles Marshall|OC|692|Marshall Islands|marshallaise|
fm|Micronésie|OC|691|Micronesia|micronésienne|
nr|Nauru|OC|674|Nauru|nauruane|
nz|Nouvelle-Zélande|OC|64|New Zealand|néo-zélandaise|
pw|Palaos|OC|680|Palau|palaosienne|
pg|Papouasie-Nouvelle-Guinée|OC|675|Papua New Guinea|papouasienne|
sb|Îles Salomon|OC|677|Solomon Islands|salomonaise|
ws|Samoa|OC|685|Samoa|samoane|
to|Tonga|OC|676|Tonga|tongienne|
tv|Tuvalu|OC|688|Tuvalu|tuvaluane|
vu|Vanuatu|OC|678|Vanuatu|vanuataise|
"""

_SANS_ALIAS_NU = {"mu", "dm", "gd"}       # voir la note au-dessus

PAYS: dict[str, dict] = {}
for _l in _TABLE_PAYS.strip().splitlines():
    _iso, _nom, _cont, _ind, _en, _nat, _al = (x.strip() for x in _l.split("|"))
    PAYS[_iso] = {"nom": _nom, "continent": _cont, "indicatif": _ind, "en": _en,
                  "nationalite": _nat, "alias": tuple(a for a in _al.split(";") if a and a[0] != "*"),
                  "villes": tuple(a[1:] for a in _al.split(";") if a.startswith("*"))}

CONTINENTS = {"AF": "Afrique", "EU": "Europe", "AM": "Amériques", "AS": "Asie", "OC": "Océanie"}

# Ce que quelqu'un écrit quand il vise une région, pas un pays.
_REGIONS = {
    "afrique": {i for i, p in PAYS.items() if p["continent"] == "AF"},
    "europe": {i for i, p in PAYS.items() if p["continent"] == "EU"},
    "asie": {i for i, p in PAYS.items() if p["continent"] == "AS"},
    "amerique": {i for i, p in PAYS.items() if p["continent"] == "AM"},
    "cedeao": {"bj", "cv", "ci", "gm", "gh", "gn", "gw", "lr", "ng", "sn", "sl", "tg"},
    "uemoa": {"bj", "bf", "ci", "gw", "ml", "ne", "sn", "tg"},
    "cemac": {"cm", "cf", "cg", "ga", "gq", "td"},
}


def alias_du_pays(iso: str) -> set:
    """Les noms qu'une personne écrit pour ce pays, villes non comprises."""
    p = PAYS[iso]
    noms = set(p["alias"])
    if iso not in _SANS_ALIAS_NU:
        noms.add(p["nom"].lower())
    return noms


def _construit_lexique() -> list:
    lex = {}
    for iso, p in PAYS.items():
        for a in alias_du_pays(iso) | {p["en"]} | set(p["villes"]):
            lex.setdefault(plie(a), iso)
    # Le plus LONG d'abord : « guinée-bissau » avant « guinée », « rd congo » avant « congo ».
    return sorted(lex.items(), key=lambda kv: -len(kv[0]))


# Lieux d'affectation des organismes internationaux : lus dans une OFFRE, jamais dans la
# phrase de quelqu'un (Santiago, Victoria et Florence sont aussi des prénoms).
_VILLES_AFFECTATION = dict(x.split(":") for x in """
new york:us|washington:us|geneva:ch|bern:ch|vienna:at|rome:it|brindisi:it|florence:it|bonn:de
the hague:nl|copenhagen:dk|brussels:be|madrid:es|valencia:es|london:gb|lyon:fr|budapest:hu
turin:it|pristina:xk|sarajevo:ba|belgrade:rs|kyiv:ua|kiev:ua|tirana:al|chisinau:md|minsk:by
ankara:tr|bangkok:th|dhaka:bd|cox's bazar:bd|kathmandu:np|islamabad:pk|kabul:af|colombo:lk
new delhi:in|beijing:cn|manila:ph|jakarta:id|hanoi:vn|vientiane:la|phnom penh:kh|yangon:mm
kuala lumpur:my|dili:tl|suva:fj|apia:ws|honiara:sb|port moresby:pg|port vila:vu|tashkent:uz
bishkek:kg|dushanbe:tj|almaty:kz|astana:kz|tbilisi:ge|yerevan:am|baku:az|amman:jo|beirut:lb
naqoura:lb|damascus:sy|aleppo:sy|baghdad:iq|erbil:iq|sana'a:ye|aden:ye|doha:qa|riyadh:sa
jerusalem:ps|gaza:ps|west bank:ps|ramallah:ps|cairo:eg|khartoum:sd|port sudan:sd|juba:ss
tripoli:ly|algiers:dz|entebbe:ug|kampala:ug|goma:cd|beni:cd|bukavu:cd|bunia:cd|bangui:cf
bujumbura:bi|dar es salaam:tz|arusha:tz|dodoma:tz|lusaka:zm|harare:zw|lilongwe:mw|maputo:mz
pretoria:za|johannesburg:za|durban:za|windhoek:na|gaborone:bw|antananarivo:mg|mogadishu:so
mogadiscio:so|hargeisa:so|asmara:er|nouakchott:mr|freetown:sl|monrovia:lr|banjul:gm|praia:cv
malabo:gq|port-au-prince:ht|santo domingo:do|kingston:jm|bridgetown:bb|port of spain:tt
mexico city:mx|tapachula:mx|guatemala city:gt|san salvador:sv|tegucigalpa:hn|managua:ni
san jose:cr|panama city:pa|bogota:co|quito:ec|lima:pe|la paz:bo|santiago:cl|buenos aires:ar
montevideo:uy|asuncion:py|brasilia:br|caracas:ve|georgetown:gy|paramaribo:sr|nassau:bs
lao people's democratic republic:la|syrian arab republic:sy|republic of korea:kr
republic of moldova:md|viet nam:vn|russian federation:ru|cabo verde:cv
incheon:kr|benghazi:ly|rio de janeiro:br|havana:cu|jenin:ps|thimphu:bt|ashkhabad:tm|sidon:lb
londres:gb|le caire:eg|beyrouth:lb|pekin:cn|singapour:sg|hong kong:hk|katmandou:np|dar es salam:tz|tananarive:mg|djibouti:dj
abu dhabi:ae|al dhafra:ae|sydney:au|canberra:au|helsinki:fi|bratislava:sk|dusseldorf:de|santiago de chile:cl|panama ciudad:pa|la nouvelle-orleans:us
""".strip().replace("\n", "|").split("|"))


_LEXIQUE = _construit_lexique()
_VERS_ISO = dict(_LEXIQUE)
_LIEUX = {**_VERS_ISO, **{plie(k): v for k, v in _VILLES_AFFECTATION.items()}}


def _regex_de(noms) -> re.Pattern:
    # Bornes sans tiret : « guinée » ne doit pas se lire dans « guinée-bissau ».
    return re.compile(r"(?<![a-z0-9-])(" + "|".join(
        re.escape(a) for a in sorted(noms, key=len, reverse=True)) + r")(?![a-z0-9]|-[a-z])")


_BENIN_CITY = re.compile(r"\bbenin(?:\s+city\b|\s*,\s*(?:edo|nigeria)\b)")
# WordPress efface l'apostrophe (« cote-divoire »), d'autres la changent en tiret (« cote-d-ivoire »).
_SANS_APOSTROPHE = {re.sub(r"[^a-z]+", " ", k.replace("'", a)).strip(): v for k, v in _VERS_ISO.items() if len(k) > 3 for a in (" ", "")}
_RE_PAYS, _RE_LIEUX = _regex_de(_VERS_ISO), _regex_de(_LIEUX)

# « UNESCO-Equatorial Guinea » : le tiret cachait le nom entier, et il restait « Guinea ». Vaut pour tout nom qui en contient un autre (Sud-Soudan, RD Congo…).
_COLLE_A_UN_PAYS = re.compile(r"(?<=[a-z0-9])-(?=(?:" + "|".join(
    re.escape(n) for n, iso in _LEXIQUE if " " in n and any(_VERS_ISO.get(bout, iso) != iso for bout in (n.split(" ", 1)[1], n.rsplit(" ", 1)[0]))) + r")(?![a-z0-9]))")


# « Musique Afrique » : le continent dit où chercher, il n'est pas dans le métier.
RE_ZONE = re.compile(r"\b(?:europe|afrique(?:\s+(?:de\s+l'ouest|centrale|de\s+l'est|du\s+nord|australe))?|asie|amerique(?:\s+(?:du\s+nord|latine))?|cedeao|uemoa)\b")


def sans_lieux(texte: str, par: str = " ") -> str:
    """`texte` en minuscules sans accents, chaque lieu remplacé (`par` répété, longueur gardée).
    « menuiserie alu Côte d'Ivoire » se cherchait « menuiserie alu côte », et ramenait tout ce qui
    portait « Côte d'Ivoire » dans son titre."""
    p = _RE_LIEUX.sub(lambda m: m.group(0).replace(m.group(1), par * len(m.group(1))), plie(texte))
    return p if "banque" in p else RE_ZONE.sub(lambda m: par * len(m.group(0)), p)


# Les villes qu'on cherche dans une annonce de CE pays, jamais ailleurs : il y a un Saint-Louis au Sénégal et un autre aux États-Unis.
VILLES_ECRITES = {
    "bj": "Cotonou;Porto-Novo;Abomey-Calavi;Parakou;Abomey;Bohicon;Ouidah;Djougou;Natitingou;Lokossa;Kandi;Godomey;Sèmè-Kpodji;Allada;Comè;Grand-Popo;"
          "Malanville;Savè;Savalou;Dassa-Zoumè;Pobè;Kétou;Sakété;Tanguiéta;Nikki;Banikoara;Aplahoué;Dogbo;Tchaourou;Bassila;"
          "Kouandé;Kilibo;Tchatchou;Zinvié;Glo-Djigbé;Bembèrèkè;Ségbana;Karimama;Covè;Zagnanado;Glazoué;Ouèssè",
    "tg": "Lomé;Kara;Sokodé;Atakpamé;Kpalimé;Dapaong;Tsévié", "bf": "Ouagadougou;Bobo-Dioulasso;Koudougou;Ouahigouya;Kaya;Fada N'Gourma",
    "ne": "Niamey;Zinder;Maradi;Agadez;Tahoua;Diffa;Dosso;Tillabéri", "ci": "Abidjan;Bouaké;Yamoussoukro;San-Pédro;Korhogo;Daloa;Man;Odienné",
    "sn": "Dakar;Thiès;Saint-Louis;Kaolack;Ziguinchor;Tambacounda;Kolda;Diourbel", "ml": "Bamako;Sikasso;Kayes;Ségou;Mopti;Gao;Tombouctou",
    "gn": "Conakry;Kankan;Nzérékoré;Labé;Kindia;Boké", "cm": "Douala;Yaoundé;Garoua;Bafoussam;Maroua;Bamenda;Ngaoundéré;Bertoua",
    "ga": "Libreville;Port-Gentil;Franceville;Oyem;Mouila", "cg": "Brazzaville;Pointe-Noire;Dolisie",
    "cd": "Kinshasa;Lubumbashi;Goma;Bukavu;Kisangani;Bunia;Matadi;Kananga;Mbuji-Mayi;Kolwezi", "td": "N'Djamena;Moundou;Abéché;Sarh",
    "ng": "Lagos;Abuja;Ibadan;Port Harcourt;Kano;Maiduguri;Enugu", "gh": "Accra;Kumasi;Tamale;Takoradi",
    "fr": "Paris;Lyon;Villeurbanne;Marseille;Aix-en-Provence;Toulouse;Lille;Bordeaux;Nantes;Rennes;Strasbourg;Montpellier;Grenoble;Nice;Toulon;Dijon;"
          "Clermont-Ferrand;Saint-Étienne;Le Havre;Nanterre;Créteil;Versailles;Perpignan;Besançon;Poitiers;Mulhouse;Limoges;Amiens;Île-de-France",
}
_ECRITE = {plie(v): v for noms in VILLES_ECRITES.values() for v in noms.split(";")}
_VILLES = {plie(v): iso for iso, p in PAYS.items() for v in p["villes"]}
_RE_VILLES = _regex_de(_VILLES)


_ALIAS = {"nice, france": "nice", "nice france": "nice", "havre": "le havre"}


def villes_dans(texte: str, pays) -> list:
    """Les villes de ces pays que nomme une demande, sans accents : « alternance à Lyon » → ["lyon"]."""
    return list(dict.fromkeys(_ALIAS.get(v, v) for v in _RE_VILLES.findall(plie(texte)) if _VILLES[v] in pays))


def nom_ville(ville: str) -> str:
    """« lome » → « Lomé », pour l'écrire à la personne."""
    return _ECRITE.get(plie(ville)) or str(ville).title()


def a_la_ville(ville: str) -> str:
    """« à Lyon », « au Havre », « en Île-de-France »."""
    nom = nom_ville(ville)
    return f"en {nom}" if nom == "Île-de-France" else f"au {nom[3:]}" if nom.startswith("Le ") else f"à {nom}"


def retire_lieux(texte: str) -> str:
    """La phrase telle qu'écrite, moins ses lieux. Rendue intacte si les longueurs ne s'alignent pas."""
    brut = re.sub(r"\s+", " ", str(texte or "")).strip()
    masque = sans_lieux(brut, "|")
    return "".join(" " if m == "|" else c for c, m in zip(brut, masque, strict=True)) if len(masque) == len(brut) else brut


# Noms anglais qu'on accepte dans le lieu d'une offre, jamais dans la phrase de quelqu'un :
# « Jordan » et « Chad » sont aussi des prénoms, « Georgia » un État américain.
_AMBIGUS_DANS_UNE_PHRASE = {"jordan", "chad", "georgia"}


def iso_dans_une_adresse(nom: str) -> str:
    """Code ISO si `nom` est EXACTEMENT un pays (« cote d ivoire », « egypt », comme les adresses l'écrivent), "" sinon."""
    p = plie(nom).strip()
    return _VERS_ISO.get(p) or _SANS_APOSTROPHE.get(p, "")


def pays_dans(texte: str, phrase: bool = True) -> list:
    """Codes ISO des pays nommés dans `texte`, dans l'ordre où ils apparaissent."""
    vus = []
    # Benin City est au Nigeria. Un poste d'Ekpoma (« Benin, Nigeria ») arrivait à Cotonou comme une offre du pays.
    for m in (_RE_PAYS if phrase else _RE_LIEUX).finditer(_COLLE_A_UN_PAYS.sub(" ", _BENIN_CITY.sub("nigeria", plie(texte)))):
        if phrase and m.group(1) in _AMBIGUS_DANS_UNE_PHRASE:
            continue
        iso = _LIEUX[m.group(1)]
        if iso not in vus:
            vus.append(iso)
    return vus


# « quitte Lomé », « je vis à Cotonou », « vient du Togo » : un point de DÉPART, pas un but.
_RE_DEPART = re.compile(
    r"(?:(?:quitt\w*|depuis|vi[st]|habit\w*|resid\w*|bas[ée]e?|suis|rest(?:e|ons)|(?:vien[st]|venu\w*|originaire)|"
    r"(?:on|il|elle)\s+est|nous\s+sommes)"
    r"\s+(?:(?:actuellement|pas|plus)\s+)?(?:a|au|aux|en|de|du|des|d'|la|le|l')?\s*(?:la\s+|l')?"
    # « I am from Nigeria » cherchait des bourses AU Nigeria (conversations rejouées, 24/12/2026).
    r"|\b(?:from|(?:live|living|based|am|are)\s+(?:currently\s+)?in)\s+(?:the\s+)?)$")
# « oublie le Maroc », « pas la France », « plus aller au Canada » : nommé pour être écarté. Le mot qui écarte
# doit toucher le pays : « sans expérience au Canada » n'écarte pas le Canada.
_ARTICLE = r"(?:(?:a|au|aux|en|de|du|des|d'|vers|pour|in|to)\s*)?(?:(?:la|le|les|the)\s+|l')?"
_RE_ECARTE = re.compile(
    r"\b(?:oublie[rsz]?|sauf|sans|hors|hormis|evite[rsz]?|exclu\w*|except\w*|a\s+part|autres?\s+que|ni|not|forget|avoid|"
    r"pas|plus|(?:don'?t|do\s+not)\s+want(?:\s+to)?)\s+"
    r"(?:(?:aller|partir|travailler|etudier|vivre|m'installer|chercher|interesse\w*\s+par|go|work|study|live)\s+)?"
    + _ARTICLE + "$")
_RE_ECARTE_APRES = re.compile(r"\s+ne\s+m'?\s*(?:interesse\w*|attire\w*|tente\w*)\s+(?:pas|plus)\b")
_RE_NOUBLIE_PAS = re.compile(r"\boublie[rsz]?\s+(?:surtout\s+)?pas\b|\bpas\s+oublier\b|\bwhy\s+not\b")     # « n'oublie pas le Canada », « why not Canada »
# « oublie la France et le Bénin » : la suite de la liste. Une virgule ne suffit pas quand la phrase repart :
# « oublie la France, le Canada m'intéresse ».
_RE_SUITE = re.compile(r"\s*(?:,|/|et|ou|ni|and|or)\s*(?:ni\s+)?" + _ARTICLE)
_RE_FIN_DE_MEMBRE = re.compile(r"\s*(?:$|[.,;:!?)/]|(?:et|ou|ni|and|or)\b)")


def lieux_lus(motif: re.Pattern, plie_: str):
    """(lieu trouvé, "vise", "ecarte" ou "depart") pour chaque lieu d'un texte déjà plié."""
    t = _RE_NOUBLIE_PAS.sub(lambda m: "." * len(m.group(0)), plie_)
    fin = None
    for m in motif.finditer(t):
        suite = fin is not None and _RE_SUITE.fullmatch(t[fin:m.start()]) and _RE_FIN_DE_MEMBRE.match(t[m.end():])
        avant, sens = t[:m.start()], "vise"
        if _RE_DEPART.search(avant):          # avant l'écart : « je ne suis pas en France » n'écarte pas la France
            sens = "depart"
        elif suite or _RE_ECARTE.search(avant) or _RE_ECARTE_APRES.match(t[m.end():]):
            sens = "ecarte"
        fin = m.end() if sens == "ecarte" else None
        yield m, sens


# « Étudiant à Cotonou, … » ouvre la phrase sans verbe ; « un logement étudiant à Lyon » ou « un visa étudiant au Canada » ne disent pas où l'on est.
JE_SUIS_A = re.compile(r"\bje\s+(?:suis|vis|habite|reside|travaille|bosse|etudie)\b"
                       r"|(?:^|[,.;:!]\s*)(?:etudiante?|lyceen(?:ne)?|eleve|bachelier|bacheliere|diplomee?)\b")
_MOUVEMENT = re.compile(r"\b(?:partir|aller|veux|voudrais|cherche|etudier|travailler|rejoindre|visa|vers|"
                        r"immigrer|aimerais|postuler|bourse|(?<!en )(?<!sans )(?:emploi|poste|stage|alternance))\b")
_RE_LA_OU = re.compile(r"\b(?:a|au|aux|en)\s+$")


def chez_soi(texte: str) -> list:
    """Pays où la personne dit être : « je suis étudiant en licence à Cotonou ». On ne lit que les mots placés AVANT le lieu :
    « plombier à Porto-Novo, je veux gagner plus » ne veut partir nulle part."""
    t = plie(texte)
    ou = JE_SUIS_A.search(t)
    return list(dict.fromkeys(_VERS_ISO[m.group(1)] for m in _RE_PAYS.finditer(t, ou.end())
                              if _RE_LA_OU.search(t[:m.start()]) and not _MOUVEMENT.search(t[ou.end():m.start()]))) if ou else []


def destinations(texte: str) -> list:
    """Pays VISÉS par une phrase : ceux qu'elle nomme, moins ceux qu'elle écarte et ceux d'où l'on part."""
    vus = list(dict.fromkeys(_VERS_ISO[m.group(1)] for m, sens in lieux_lus(_RE_PAYS, plie(texte))
                             if sens == "vise" and m.group(1) not in _AMBIGUS_DANS_UNE_PHRASE))
    # « Étudiant à Cotonou, je veux une alternance en France » cherchait aussi au Bénin (31/12/2026). Seul pays nommé, il reste : on cherche là où l'on vit.
    return ([x for x in vus if x not in chez_soi(texte)] or vus) if len(vus) > 1 else vus


def pays_cites(texte: str) -> set:
    """Tous les pays nommés, sans juger le sens : une liste de pays éligibles n'est pas une phrase."""
    return {_VERS_ISO[m.group(1)] for m in _RE_PAYS.finditer(plie(texte))}


def ecartes(texte: str) -> list:
    """Pays nommés pour être ÉCARTÉS : « non, oublie le Maroc »."""
    return list(dict.fromkeys(_VERS_ISO[m.group(1)] for m, sens in lieux_lus(_RE_PAYS, plie(texte)) if sens == "ecarte"))


def zone_visee(texte: str) -> set:
    """Pays visés par un texte : pays nommés, sinon tous ceux de la région nommée."""
    pays = set(destinations(texte))
    if pays:
        return pays
    t = plie(texte)
    out: set = set()
    for region, isos in _REGIONS.items():
        if any(sens == "vise" for _, sens in lieux_lus(re.compile(rf"(?<![a-z]){region}"), t)):
            out |= isos
    return out


# À part de `_REGIONS`, dont les clés sont aussi des mots qu'on cherche dans une phrase. Communautés économiques, élargies au voisin
# qu'elles oublient : la Mauritanie touche le Sénégal et le Mali, la RDC touche le Congo et la Centrafrique.
_VOISINAGES = (
    _REGIONS["cedeao"] | _REGIONS["uemoa"] | {"mr"},
    _REGIONS["cemac"] | {"cd", "st"},
    {"bi", "cd", "ke", "rw", "so", "ss", "tz", "ug", "et", "dj"},
    {"ao", "bw", "cd", "km", "ls", "mg", "mw", "mu", "mz", "na", "sc", "za", "sz", "tz", "zm", "zw"},
    {"dz", "ly", "ma", "mr", "tn"},
)


def proches(pays) -> set:
    """Les pays voisins de ceux-ci, sans eux. Vide pour un pays hors d'Afrique : on n'y a pas de quoi départager."""
    pays = set(pays or ())
    return {i for v in _VOISINAGES if v & pays for i in v} - pays


def autour(pays: set) -> list:
    """Les régions qui contiennent un de ces pays, sans eux, de la plus proche à la plus large : UEMOA, CEDEAO, Afrique."""
    return [r - pays for r in sorted((r for r in _REGIONS.values() if r & pays), key=len) if r - pays]


_NATIONALITES = {}
for _iso, _p in PAYS.items():
    _f = plie(_p["nationalite"])
    _NATIONALITES.setdefault(_f, _iso)
    # Masculin approché : béninoise -> béninois, malienne -> malien. « congolaise » seul = Congo.
    if _f.endswith("enne"):
        _NATIONALITES.setdefault(_f[:-2], _iso)
    elif _f.endswith("e"):
        _NATIONALITES.setdefault(_f[:-1], _iso)
_NATIONALITES.update({"burkinabe": "bf", "malgache": "mg", "belge": "be", "russe": "ru", "turc": "tr", "grec": "gr"})


def iso_nationalite(texte: str) -> str:
    """« béninoise », « Béninois », « je suis du Togo » -> code ISO, "" si illisible."""
    t = plie(texte)
    if not t:
        return ""
    if t in _NATIONALITES:
        return _NATIONALITES[t]
    # Mots entiers, jamais une sous-chaîne : « nigérien » vit dans « nigérienne ».
    for mot in sorted(_NATIONALITES, key=len, reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(mot)}s?(?![a-z])", t):
            return _NATIONALITES[mot]
    trouves = pays_dans(t)
    return trouves[0] if trouves else ""


def iso_du_nom(nom: str) -> str:
    """« Nigeria », « Nigéria », « nigeria » -> « ng ». Un seul pays, une seule écriture."""
    return _VERS_ISO.get(plie(nom), "") or next(
        (i for i, p in PAYS.items() if plie(p["nom"]) == plie(nom)), "")


def nom_pays(iso: str) -> str:
    return PAYS.get(iso, {}).get("nom", "")


_MASCULIN_EN_E = {"gb", "mx", "kh", "mz", "zw", "bz", "sr"}
_SANS_ARTICLE = {"cu", "cy", "mt", "mu", "mg", "mc", "sg", "dj", "bh", "om", "tw", "hk", "st", "sm", "lc", "vc", "kn",
                 "ag", "tt", "ws", "to", "tv", "nr", "ki", "bn"}
_ARTICLE_LA = {"dm", "bb", "gd"}


def dans_pays(iso: str) -> str:
    """« au Togo », « en Côte d'Ivoire », « aux États-Unis », « à Madagascar »."""
    nom = nom_pays(iso)
    if not nom:
        return ""
    tete = nom.split()[0].split("-")[0]
    if iso in _SANS_ARTICLE:
        return "à " + nom
    if iso in _ARTICLE_LA:
        return "à la " + nom
    if iso == "fj" or (tete.endswith("s") and iso not in ("la", "hn", "ls")):
        return "aux " + nom.replace("Îles", "îles")
    if iso in ("cd", "sl", "ht") or (iso not in _MASCULIN_EN_E and (tete.endswith("e") or plie(tete)[0] in "aeiou")):
        return "en " + nom
    return "au " + nom


# ══ 2. LES PORTAILS D'ÉTAT ════════════════════════════════════════════════════════════════
# iso | besoin (emploi / etudes) | titre | url
# RÈGLE D'ENTRÉE : la page a été LUE (http 200, titre cohérent) le 23/12/2026. Un portail qui
# n'a pas répondu n'entre pas, même quand on « sait » qu'il existe : envoyer quelqu'un sur une
# page morte coûte plus que de ne rien proposer. Ceux-là sont nommés dans PORTAILS_NON_LUS.
# « emploi » : service public de l'emploi, fonction publique, ou ministère qui publie les postes.
# « etudes » : portail d'État des études et bourses, pour les étrangers ou pour les nationaux.
_TABLE_PORTAILS = """
bj|emploi|Opportunités publiques du Bénin (gouv.bj)|https://www.gouv.bj/opportunites
bj|etudes|Direction des Bourses du Bénin (DBAU)|https://bourses.enseignementsuperieur.gouv.bj/
bj|etudes|Ministère de l'Enseignement supérieur du Bénin|https://enseignementsuperieur.gouv.bj/
bj|etudes|Inscription dans les universités publiques du Bénin|https://etudiant.bj/
ao|emploi|INEFOP Angola|https://www.inefop.gov.ao/
bf|emploi|E-concours, fonction publique du Burkina Faso|https://www.econcours.gov.bf/
bf|etudes|CampusFaso|https://campusfaso.bf/
cv|emploi|IEFP Cap-Vert|https://iefp.cv/
cm|emploi|Fonds National de l'Emploi du Cameroun|https://fnecm.org/offres
cm|emploi|Concours de la fonction publique du Cameroun|https://www.minfopra.gov.cm/index.php/fr/
cm|etudes|Ministère de l'Enseignement supérieur du Cameroun|https://www.minesup.gov.cm/
cf|emploi|ACFPE Centrafrique|https://www.acfpe-rca.org/
cg|emploi|ACPE Congo, offres d'emploi|https://acpe.cg/offres-emplois
cd|emploi|ONEM, Office national de l'emploi de RD Congo|https://www.onem.cd/
ci|emploi|Agence Emploi Jeunes de Côte d'Ivoire|https://agenceemploijeunes.ci/
ci|etudes|Ministère de l'Enseignement supérieur de Côte d'Ivoire|https://www.enseignement.gouv.ci/accueil
eg|emploi|Ministère du Travail d'Égypte|https://www.labour.gov.eg/
et|emploi|LMIS, marché du travail d'Éthiopie|https://lmis.gov.et/
gh|emploi|GLMIS, marché du travail du Ghana|https://www.glmis.gov.gh/
gh|emploi|Public Services Commission du Ghana|https://psc.gov.gh/
gh|etudes|Ghana Scholarships Authority|https://scholarships.gov.gh/opportunities
gn|emploi|AGUIPE Guinée|https://www.aguipe.gov.gn/
ke|emploi|Public Service Commission du Kenya|https://www.publicservice.go.ke/
ke|emploi|National Employment Authority du Kenya|https://neaims.go.ke/
lr|emploi|Civil Service Agency du Libéria|https://csa.gov.lr/
ly|emploi|Ministère du Travail de Libye|https://labour.gov.ly/
mw|emploi|Ministère du Travail du Malawi|https://www.labour.gov.mw/
ml|emploi|ANPE Mali, offres d'emploi|https://anpe-mali.org/offres-demploi/
ma|etudes|AMCI, coopération et bourses du Maroc|https://www.amci.ma/
mu|emploi|Mauritius Jobs|https://mauritiusjobs.govmu.org/
mu|etudes|Ministère de l'Éducation de Maurice|https://education.govmu.org/
ne|emploi|ANPE Niger, offres d'emploi|https://anpe-niger.ne/offres-demploi/
ne|etudes|Agence nigérienne des bourses (ANAB)|https://www.anab.ne/
ng|emploi|NELEX, bourse de l'emploi du Nigéria|https://nelex.gov.ng/jobs
ng|emploi|Fonction publique fédérale du Nigéria|https://recruitment.fedcivilservice.gov.ng/vacancies
ng|etudes|Ministère fédéral de l'Éducation du Nigéria|https://education.gov.ng/
rw|emploi|E-Recruitment, fonction publique du Rwanda|https://recruitment.mifotra.gov.rw/
rw|etudes|Higher Education Council du Rwanda|https://www.hec.gov.rw/home
sn|emploi|ANPEJ Sénégal|https://anpej.sn/
sn|emploi|Ministère de la Fonction publique du Sénégal|https://www.fonctionpublique.gouv.sn/
sn|etudes|3FPT, financement de la formation au Sénégal|https://www.3fpt.sn/
sc|emploi|Ministère de l'Emploi des Seychelles|https://www.employment.gov.sc/
so|emploi|National Civil Service Commission de Somalie|https://ncsc.gov.so/
sd|etudes|Ministère de l'Enseignement supérieur du Soudan|https://mohe.gov.sd/
za|emploi|Employment Services of South Africa (ESSA)|https://essa.labour.gov.za/EssaOnline/WebBeans/
za|emploi|Postes de la fonction publique sud-africaine (DPSA)|https://www.dpsa.gov.za/newsroom/psvc/
za|etudes|Bourses internationales (DHET, Afrique du Sud)|https://www.internationalscholarships.dhet.gov.za/
tz|emploi|Ajira Portal, fonction publique de Tanzanie|https://portal.ajira.go.tz/
tz|emploi|NLMIS, marché du travail de Tanzanie|https://jobs.kazi.go.tz/
td|emploi|ONAPE Tchad, offres d'emploi|https://onape.td/offres-recemment-publiees/
tg|emploi|ANPE Togo, offres d'emploi|https://anpetogo.org/offres
tg|emploi|Ministère de la Fonction publique du Togo|https://fonctionpublique.gouv.tg/
zw|emploi|Public Service Commission du Zimbabwe|https://psc.gov.zw/
fr|emploi|France Travail, offres d'emploi|https://candidat.francetravail.fr/offres/recherche
fr|emploi|PASS, stages et apprentissage de l'État (France)|https://www.pass.fonction-publique.gouv.fr/
fr|emploi|Choisir le service public (France)|https://choisirleservicepublic.gouv.fr/
fr|etudes|CampusBourses, annuaire officiel des bourses (Campus France)|https://campusbourses.campusfrance.org/
fr|etudes|Campus France|https://www.campusfrance.org/fr
de|emploi|Bundesagentur für Arbeit, service public allemand|https://www.arbeitsagentur.de/
de|etudes|DAAD, bourses pour l'Allemagne (site provisoire officiel)|https://www.daad-interim.de/en/
be|emploi|Actiris, emploi à Bruxelles|https://www.actiris.brussels/fr/citoyens/
be|emploi|Le Forem, emploi en Wallonie|https://www.leforem.be/
be|emploi|VDAB, emploi en Flandre|https://www.vdab.be/
be|etudes|Study in Belgium|https://www.studyinbelgium.be/en
be|etudes|VLIR-UOS, bourses de Flandre|https://www.vliruos.be/
ch|emploi|Job-Room, service public suisse de l'emploi|https://www.job-room.ch/
ch|etudes|Bourses d'excellence de la Confédération suisse|https://www.sbfi.admin.ch/en/swiss-government-excellence-scholarships
lu|emploi|ADEM Luxembourg|https://adem.public.lu/fr.html
lu|etudes|MengStudien, études au Luxembourg|https://mengstudien.public.lu/fr.html
nl|etudes|Study in NL|https://www.studyinnl.org/
nl|etudes|Nuffic|https://www.nuffic.nl/en
at|emploi|AMS Autriche|https://www.ams.at/
at|etudes|Grants.at, base officielle des bourses autrichiennes|https://grants.at/en/
at|etudes|OeAD Autriche|https://oead.at/en/
es|emploi|SEPE, service public de l'emploi d'Espagne|https://www.sepe.es/HomeSepe
es|etudes|Fundación Carolina (Amérique latine)|https://www.fundacioncarolina.es/
pt|emploi|IEFP Portugal|https://iefponline.iefp.pt/
pt|etudes|Study & Research in Portugal|https://study-research.pt/
pt|etudes|Instituto Camões|https://www.instituto-camoes.pt/
it|emploi|Cliclavoro Italie|https://www.cliclavoro.gov.it/
it|emploi|inPA, recrutement public d'Italie|https://www.inpa.gov.it/
it|etudes|Study in Italy, ministère des Affaires étrangères|https://studyinitaly.esteri.it/
gb|etudes|Chevening, bourses du gouvernement britannique|https://www.chevening.org/
ie|emploi|JobsIreland|https://jobsireland.ie/
ie|etudes|Education in Ireland|https://www.educationinireland.com/en/
dk|etudes|Study in Denmark|https://studyindenmark.dk/
dk|emploi|Jobnet Danemark|https://jobnet.dk/
se|emploi|Arbetsförmedlingen, service public suédois|https://arbetsformedlingen.se/
se|etudes|Study in Sweden|https://studyinsweden.se/
se|etudes|Swedish Institute, bourses|https://si.se/en/
no|emploi|Arbeidsplassen, service public norvégien|https://arbeidsplassen.nav.no/
no|etudes|Study in Norway|https://studyinnorway.no/
fi|emploi|Job Market Finland|https://tyomarkkinatori.fi/en
fi|etudes|Study in Finland|https://www.studyinfinland.fi/
is|emploi|Vinnumálastofnun, emploi en Islande|https://island.is/s/vinnumalastofnun
is|etudes|Study in Iceland|https://study.iceland.is/
pl|etudes|NAWA, agence polonaise d'échanges|https://nawa.gov.pl/en/
pl|etudes|Study in Poland|https://study.gov.pl/
cz|etudes|Study in Czechia|https://studyin.gov.cz/
sk|emploi|Services de l'emploi de Slovaquie|https://www.sluzbyzamestnanosti.gov.sk/
sk|etudes|Bourses du gouvernement slovaque|https://www.vladnestipendia.sk/en/
sk|etudes|National Scholarship Programme de Slovaquie|https://www.scholarships.sk/en/
hu|etudes|Stipendium Hungaricum|https://stipendiumhungaricum.hu/
ro|emploi|ANOFM Roumanie|https://www.anofm.ro/
ro|etudes|Bourses du gouvernement roumain|https://scholarships.studyinromania.gov.ro/
bg|etudes|Study in Bulgaria|https://studyinbulgaria.bg/
gr|etudes|Study in Greece|https://studyingreece.edu.gr/
gr|etudes|IKY, fondation des bourses d'État de Grèce|https://www.iky.gr/en/
hr|etudes|Study in Croatia|https://www.studyincroatia.hr/
si|emploi|ZRSZ, emploi en Slovénie|https://www.ess.gov.si/iskalci-zaposlitve/
si|etudes|Study in Slovenia|https://studyinslovenia.si/
ee|emploi|Töötukassa, emploi en Estonie|https://www.tootukassa.ee/
ee|etudes|Study in Estonia|https://studyinestonia.ee/
lv|etudes|Study in Latvia|https://studyinlatvia.lv/
lt|etudes|Study in Lithuania|https://studyin.lt/
mt|emploi|Jobsplus Malte|https://jobsplus.gov.mt/
cy|emploi|Service public de l'emploi de Chypre|https://www.pescps.dl.mlsi.gov.cy/CPSWeb/
rs|emploi|Service national de l'emploi de Serbie|https://nsz.gov.rs/
rs|etudes|Study in Serbia|https://studyinserbia.rs/
me|emploi|Service de l'emploi du Monténégro|https://www.zzzcg.me/
mk|emploi|Agence pour l'emploi de Macédoine du Nord|https://av.gov.mk/
xk|emploi|Agence pour l'emploi du Kosovo|https://aprk.rks-gov.net/
md|emploi|ANOFM Moldavie|https://anofm.md/
ua|emploi|Service public de l'emploi d'Ukraine|https://dcz.gov.ua/
ua|etudes|Study in Ukraine|https://studyinukraine.gov.ua/
by|emploi|Service public de l'emploi de Biélorussie|https://gsz.gov.by/
ru|etudes|Study in Russia|https://studyinrussia.ru/en/
li|emploi|AMS Liechtenstein|https://www.ams.li/
ca|emploi|Guichet-Emplois, gouvernement du Canada|https://www.guichetemplois.gc.ca/accueil
ca|emploi|Québec en tête, recrutement international|https://www.quebecentete.com/
ca|etudes|EduCanada, bourses pour étudiants étrangers|https://www.educanada.ca/scholarships-bourses/non_can/index.aspx?lang=eng
us|emploi|USAJOBS (citoyens américains, sauf exception)|https://www.usajobs.gov/
us|etudes|Foreign Fulbright Program|https://foreign.fulbrightonline.org/
us|etudes|EducationUSA|https://educationusa.state.gov/
mx|emploi|Portal del Empleo, Mexique|https://www.empleo.gob.mx/
mx|etudes|AMEXCID, coopération du Mexique|https://www.gob.mx/amexcid
bz|emploi|Ministère du Travail du Belize|https://www.labour.gov.bz/
hn|emploi|Secretaría de Trabajo du Honduras|https://www.trabajo.gob.hn/
sv|emploi|Ministère du Travail du Salvador|https://www.mtps.gob.sv/
cr|emploi|ANE, agence nationale de l'emploi du Costa Rica|https://ane.cr/
pa|etudes|IFARHU, bourses du Panama|https://www.ifarhu.gob.pa/
ht|etudes|Ministère de l'Éducation d'Haïti|https://www.menfp.gouv.ht/
do|etudes|MESCyT, République dominicaine|https://mescyt.gob.do/
jm|emploi|LMIS, marché du travail de Jamaïque|https://www.lmis.gov.jm/
tt|emploi|EmployTT, Trinité-et-Tobago|https://employtt.gov.tt/
bb|emploi|Ministère du Travail de la Barbade|https://labour.gov.bb/
pe|etudes|PRONABEC, bourses du Pérou|https://www.gob.pe/pronabec
bo|emploi|Ministère du Travail de Bolivie|https://mintrabajo.gob.bo/
br|emploi|SINE, emploi public du Brésil|https://www.gov.br/pt-br/servicos/buscar-emprego-no-sistema-nacional-de-emprego-sine
br|etudes|CAPES, bourses du Brésil|https://www.gov.br/capes/pt-br
py|emploi|Ministère du Travail du Paraguay|https://www.mtess.gov.py/
uy|emploi|Uruguay Concursa|https://www.uruguayconcursa.gub.uy/
cl|etudes|AGCID, coopération et bourses du Chili|https://www.agcid.gob.cl/
jp|emploi|Hello Work, service public japonais|https://www.hellowork.mhlw.go.jp/
jp|etudes|Study in Japan, dont bourses MEXT|https://www.studyinjapan.go.jp/en/
kr|emploi|Work24, service public coréen|https://www.work24.go.kr/cm/main.do
tw|emploi|TaiwanJobs|https://www.taiwanjobs.gov.tw/Internet/Index/index.aspx
tw|etudes|Taiwan Scholarship|https://taiwanscholarship.moe.gov.tw/web/index.aspx
tw|etudes|TaiwanICDF, bourses de coopération|https://www.icdf.org.tw/wSite/mp?mp=2
hk|etudes|Study in Hong Kong|https://www.studyinhongkong.edu.hk/en/
kh|emploi|National Employment Agency du Cambodge|https://www.nea.gov.kh/
mm|emploi|Ministère du Travail de Birmanie|https://www.mol.gov.mm/my/
my|emploi|MYFutureJobs Malaisie|https://myfuturejobs.gov.my/
my|etudes|Bourses du gouvernement malaisien|https://biasiswa.mohe.gov.my/INTER/index.php
my|etudes|Education Malaysia|https://educationmalaysia.gov.my/
sg|emploi|MyCareersFuture Singapour|https://www.mycareersfuture.gov.sg/
id|emploi|Karirhub Indonésie|https://karirhub.kemnaker.go.id/
in|emploi|National Career Service, Inde|https://ncs.gov.in/
in|etudes|Bourses ICCR du gouvernement indien|https://a2ascholarships.iccr.gov.in/
in|etudes|ITEC, formations courtes du gouvernement indien|https://www.itecgoi.in/index
bd|etudes|Enseignement supérieur du Bangladesh|https://shed.gov.bd/
lk|etudes|Ministère de l'Éducation du Sri Lanka|https://mohe.gov.lk/index.php?lang=en
np|emploi|Public Service Commission du Népal|https://psc.gov.np/
kz|emploi|Enbek, bourse de l'emploi du Kazakhstan|https://www.enbek.kz/kk
tm|emploi|Ministère du Travail du Turkménistan|https://www.mlsp.gov.tm/
az|emploi|Agence nationale de l'emploi d'Azerbaïdjan|https://dma.gov.az/
az|etudes|Study in Azerbaijan|https://studyinazerbaijan.edu.az/
tr|emploi|İŞKUR Turquie|https://www.iskur.gov.tr/
tr|etudes|Türkiye Bursları, bourses du gouvernement turc|https://www.turkiyeburslari.gov.tr/
lb|emploi|Conseil de la fonction publique du Liban|https://portal.csb.gov.lb/ar/Main
sy|emploi|Ministère du Travail de Syrie|https://mosal.gov.sy/
om|emploi|Ministère du Travail d'Oman|https://www.mol.gov.om/
ae|emploi|Portail officiel des Émirats, emploi|https://u.ae/en/information-and-services/jobs
bh|emploi|Ministère du Travail de Bahreïn|https://www.mol.gov.bh/
au|emploi|Workforce Australia|https://www.workforceaustralia.gov.au/
dz|etudes|Ministère de l'Enseignement supérieur d'Algérie|https://www.mesrs.dz/
tn|emploi|Ministère de l'Emploi de Tunisie|https://www.emploi.gov.tn/
ga|emploi|PNPE, pôle de l'emploi du Gabon|https://pnpe.ga/
ga|emploi|Ministère de la Fonction publique du Gabon|https://www.fonction-publique.gouv.ga/
mg|etudes|Ministère de l'Enseignement supérieur de Madagascar|https://www.mesupres.gov.mg/
mr|etudes|Ministère de l'Enseignement supérieur de Mauritanie|https://www.mesrs.gov.mr/
ug|emploi|Ministère de la Fonction publique d'Ouganda|https://www.publicservice.go.ug/
zm|etudes|HELSB, prêts et bourses de Zambie|https://www.helsb.gov.zm/
na|etudes|NSFAF, aide aux étudiants de Namibie|https://www.nsfaf.na/
gb|emploi|Find a job, service public britannique|https://www.gov.uk/find-a-job
al|emploi|AKPA, agence de l'emploi d'Albanie|https://akpa.gov.al/
ar|emploi|Ministère du Travail d'Argentine|https://www.argentina.gob.ar/trabajo
ar|etudes|Campus Argentina Global, bourses|https://www.argentina.gob.ar/educacion/campusglobal
co|etudes|Minciencias, appels et bourses de Colombie|https://www.minciencias.gov.co/
ec|etudes|SENESCYT, services aux étudiants d'Équateur|https://siau.senescyt.gob.ec/
gt|emploi|Ministère du Travail du Guatemala|https://www.mintrabajo.gob.gt/
gy|emploi|Ministère du Travail du Guyana|https://labour.gov.gy/
cn|etudes|Campus China, bourses du gouvernement chinois|https://www.campuschina.org/
sa|emploi|Ministère des Ressources humaines d'Arabie saoudite|https://hrsd.gov.sa/en
sa|etudes|Bourses des universités publiques saoudiennes|https://moe.gov.sa/en/education/admission-and-registration/publicuniversitiesscholarships
pk|emploi|Ministère des Pakistanais de l'étranger et des Ressources humaines|https://ophrd.gov.pk/
ph|emploi|Department of Migrant Workers (Philippins partant travailler à l'étranger)|https://dmw.gov.ph/
ph|etudes|TESDA, formation professionnelle des Philippines|https://www.tesda.gov.ph/
th|etudes|TICA, bourses de coopération de Thaïlande|https://tica-thaigov.mfa.go.th/en/
am|emploi|Ministère du Travail d'Arménie|https://www.mlsa.am/
ge|etudes|Ministère de l'Éducation de Géorgie|https://www.mes.gov.ge/
nz|emploi|NZ Government Jobs|https://jobs.govt.nz/
nz|etudes|Manaaki, bourses du gouvernement néo-zélandais|https://www.mfat.govt.nz/en/aid-and-development/new-zealand-government-scholarships
de|emploi|Make it in Germany, travailler en Allemagne|https://www.make-it-in-germany.com/en/
"""

# Deux de ces portails montrent un mur aux robots et s'ouvrent dans un navigateur : Campus China
# (HTTP 412) et Make it in Germany. On ne les LIT pas, on y ENVOIE la personne. Leur adresse est
# confirmée ailleurs : l'ambassade de Chine aux États-Unis donne campuschina.org comme site de
# candidature des bourses 2027-2028 (relevé le 23/12/2026).

PORTAILS: dict[str, list] = {}
for _l in _TABLE_PORTAILS.strip().splitlines():
    _iso, _besoin, _titre, _url = (x.strip() for x in _l.split("|"))
    PORTAILS.setdefault(_iso, []).append({"besoin": _besoin, "titre": _titre, "url": _url})

# Portails officiels connus qui n'ont PAS répondu depuis nos deux passages du 23/12/2026
# (connexion coupée, certificat invalide, 403, 503). On ne les propose pas. Ils sont nommés
# pour être re-sondés depuis le serveur : un refus vu d'un centre de données n'est pas une mort.
PORTAILS_NON_LUS = {
    "dz": "https://www.anem.dz/", "ma": "https://www.anapec.org/",
    "tn": "https://www.emploi.nat.tn/", "bw": "https://www.gov.bw/",
    "zm": "https://www.mlss.gov.zm/", "ug": "https://www.psc.go.ug/",
    "mr": "https://techghil.mr/", "bf": "https://www.anpe.bf/",
    "gb": "https://findajob.dwp.gov.uk/",
    "pk": "https://www.hec.gov.pk/", "ph": "https://philjobnet.gov.ph/",
    "co": "https://www.serviciodeempleo.gov.co/", "ec": "https://encuentraempleo.trabajo.gob.ec/",
    "gt": "https://tuempleo.mintrabajo.gob.gt/", "th": "https://www.doe.go.th/",
    "vn": "https://vieclamvietnam.gov.vn/", "sa": "https://www.jadarat.sa/",
    "jo": "https://www.mol.gov.jo/", "qa": "https://www.mol.gov.qa/",
    "kw": "https://www.manpower.gov.kw/", "uz": "https://ish.mehnat.uz/",
    "ge": "https://worknet.moh.gov.ge/", "il": "https://www.taasuka.gov.il/",
}

# Organismes internationaux : page de recrutement ou de bourses, lue le 23/12/2026.
ORGANISMES = [
    {"titre": "Nations unies, carrières", "url": "https://careers.un.org/", "besoin": "emploi"},
    {"titre": "Union africaine, carrières", "url": "https://jobs.au.int/", "besoin": "emploi"},
    {"titre": "PNUD, offres d'emploi", "url": "https://jobs.undp.org/cj_view_jobs.cfm", "besoin": "emploi"},
    {"titre": "HCR, carrières", "url": "https://www.unhcr.org/careers", "besoin": "emploi"},
    {"titre": "PAM, offres d'emploi", "url": "https://www.wfp.org/careers/job-openings", "besoin": "emploi"},
    {"titre": "UNICEF, offres d'emploi", "url": "https://jobs.unicef.org/jobs/search", "besoin": "emploi"},
    {"titre": "Banque mondiale, bourses", "url": "https://www.worldbank.org/en/programs/scholarships", "besoin": "etudes"},
    {"titre": "Banque islamique de développement, bourses", "url": "https://www.isdb.org/scholarships", "besoin": "etudes"},
    {"titre": "Université panafricaine (Union africaine)", "url": "https://pau-au.africa/", "besoin": "etudes"},
]


# Où déposer un projet, soumis par le Propriétaire et vérifié le 28/12/2026. On y ENVOIE la personne, on n'y lit rien : les conditions de
# VC4A et de Hub Africa interdisent la copie automatique, fundsforngos refuse nos lectures, et les autres publient surtout leurs
# actualités. Hors d'ORGANISMES : ce ne sont pas tous des sites officiels, et leurs adresses ne doivent pas passer pour telles.
FINANCEMENTS = [
    {"titre": "VC4A, programmes pour entreprises", "url": "https://vc4a.com/programs/", "pour": "entreprise"},
    {"titre": "Hub Africa, fonds et subventions", "url": "https://hub.africa/browse?category=opportunities&type=startup-funding", "pour": "entreprise"},
    {"titre": "Africa Enterprise Challenge Fund, appels", "url": "https://www.aecfafrica.org/approach/competitions/", "pour": "entreprise"},
    {"titre": "Portail des partenaires de l'ONU, appels aux ONG", "url": "https://www.unpartnerportal.org/cfei/open", "pour": "association"},
    {"titre": "Union européenne, appels à projets",
     "url": "https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/opportunities/calls-for-proposals", "pour": "association"},
    {"titre": "Funds for NGOs (en anglais)", "url": "https://www.fundsforngos.org/", "pour": "association"},
]


def portails(iso: str, besoin: str = "") -> list:
    """Portails d'État vérifiés de ce pays, ceux du besoin demandé d'abord."""
    tous = PORTAILS.get(iso, [])
    if besoin:
        tous = [p for p in tous if p["besoin"] == besoin]
    return [dict(p, pays=iso) for p in tous]


def pays_du_site(url: str) -> str:
    """Pays d'un site d'emploi NATIONAL, lu dans son nom : jobartis.ga, jobwebkenya.com.

    Afrique seulement : ailleurs, une terminaison (.co, .io, .me) ne dit plus rien du pays.
    """
    hote = (urlparse(url or "").netloc or "").lower().removeprefix("www.")
    fin = hote.rsplit(".", 1)[-1]
    if PAYS.get(fin, {}).get("continent") == "AF":
        return fin
    nu = re.sub(r"[^a-z]", "", hote.rsplit(".", 1)[0])
    trouves = [(len(n), iso) for iso, p in PAYS.items() if p["continent"] == "AF"
               for n in {plie(p["nom"]).replace(" ", ""), plie(p["en"]).replace(" ", "")} if len(n) >= 4 and n in nu]
    return max(trouves)[1] if trouves else ""


def domaines_officiels() -> set:
    """Domaines du registre, sans « www. » : ils servent à valider un lien produit par l'IA."""
    urls = [p["url"] for ps in PORTAILS.values() for p in ps] + [o["url"] for o in ORGANISMES]
    return {urlparse(u).netloc.lower().removeprefix("www.") for u in urls}


_DOMAINES = domaines_officiels()
# Suffixes que seul un État (ou une organisation intergouvernementale) peut enregistrer.
_RE_ETAT = re.compile(
    r"(?:^|\.)(?:gouv|gov|gob|gub|govt|gc|admin|go|europa)\.[a-z]{2,3}$|(?:^|\.)gov$|(?:^|\.)int$|"
    r"(?:^|\.)(?:un|undp|unicef|unesco|icrc|iom|worldbank)\.org$|(?:^|\.)govmu\.org$")


def est_officiel(url: str) -> bool:
    """Vrai si l'adresse appartient à un État ou à une organisation intergouvernementale.

    Conservateur : « .org » ne prouve rien (n'importe qui en achète un), donc il ne suffit pas.
    """
    hote = urlparse(str(url or "")).netloc.lower().split(":")[0].removeprefix("www.")
    if not hote:
        return False
    if any(hote == d or hote.endswith("." + d) for d in _DOMAINES):
        return True
    m = re.search(r"\.(go|gc|admin)\.([a-z]{2,3})$", "." + hote)
    if m:       # « go », « gc » et « admin » ne sont réservés à l'État que dans certains pays
        return (m.group(1), m.group(2)) in {
            ("go", "ke"), ("go", "tz"), ("go", "ug"), ("go", "jp"), ("go", "kr"), ("go", "th"),
            ("go", "id"), ("go", "cr"), ("gc", "ca"), ("admin", "ch")}
    return bool(_RE_ETAT.search(hote))


# ══ 3. QUI PEUT VRAIMENT POSTULER ═════════════════════════════════════════════════════════
# Règle du projet : on n'écarte que sur une PREUVE écrite dans l'annonce. Nationalité inconnue,
# lieu inconnu, grade absent : on garde. Les quatre fermetures ci-dessous ont été relevées sur
# les annonces réelles de l'ONU, du FNUAP et de l'OIM lues le 23/12/2026 (chiffres : CHANGELOG
# v4.65). Un Béninois qui prépare un dossier pour un poste « Nationals Only » à Bichkek perd
# sa soirée, et rien dans le titre français d'un agrégateur ne le lui dit.
_RE_NATIONAUX = re.compile(
    r"\bnationals?\s+only\b|\bonly\s+nationals\b|\bnationals?\s+of\s+(?:the\s+)?(?:duty|host)\b|"
    r"\bfor\s+(?:the\s+)?nationals?\b(?!\s+[a-z]*(?:park|security))|"
    r"\bnational\s+(?:post|position)\b|\bposte\s+national\b|"
    # « Consultant national », « Chargé(e) national(e) de projet » : le mot des organismes, repris tel quel par les sites qui relaient leurs annonces.
    # « National Marketing Manager » dit un périmètre, « consultant national ou international » prend tout le monde.
    r"\b(?:consultant|expert|charg[ée])(?:\(?e\)?)?(?:\(?s\)?)?\s+national(?:\(?e\)?)?s?\b(?!\s+(?:ou|et|or|and|/)\s+international|\s+d[ée]tach)|"
    r"(?<!international or )(?<!international and )\bnational\s+(?:consultants?|experts?)\b", re.I)
# Propres aux organismes : hors d'eux, « NOC » est un centre d'exploitation réseau et
# « National … » le début de n'importe quel nom.
_RE_NATIONAUX_ORG = re.compile(
    r"^\W*(?:expedited\W+|senior\s+|individual\s+)*(?:national|local)\b|\(national\)|"
    r"\b(?:consultant|expert|coordinat\w+|coordinador)\W*\w{0,4}\W*\s*(?:expert\W*\w?\W*\s*)?na[ct]ional|"
    r"\bnational\s+consultant|\bno[\s-]?[a-e]\b", re.I)
# Services généraux : recrutés sur place, dans la ville d'affectation.
_RE_LOCAUX = re.compile(r"(?<![a-z0-9])(?:gs?[\s-]?[2-7]|npsa[\s-]?\d{1,2}|lsc[\s-]?\d{1,2}|sb[\s-]?[1-5]|tc-?\d)(?![0-9a-z])", re.I)
_RE_INTERNE = re.compile(
    r"\baffected\s+staff\b|\b(?:staff|personnel)\s+only\b|\binternal\s+(?:candidates?|applicants?|staff)\s+only\b|"
    r"\btier\s+0,\s*1\b|\br[ée]serv[ée]e?\s+au\s+personnel\b", re.I)


# « Scholarships for Nigerians », « South African students » : l'annonce nomme qui peut postuler.
# Le motif vise le DÉMONYME suivi de personnes, jamais le nom du pays : « in South Africa » est
# un lieu, il n'exclut personne.
_DEMONYMES_EN = dict(x.split(":") for x in """
algerian:dz angolan:ao beninese:bj botswanan:bw burkinabe:bf burundian:bi cameroonian:cm chadian:td
egyptian:eg eritrean:er ethiopian:et gabonese:ga gambian:gm ghanaian:gh guinean:gn ivorian:ci
kenyan:ke lesotho:ls liberian:lr libyan:ly malagasy:mg malawian:mw malian:ml mauritian:mu
moroccan:ma mozambican:mz namibian:na nigerien:ne nigerian:ng rwandan:rw senegalese:sn
somali:so sudanese:sd tanzanian:tz togolese:tg tunisian:tn ugandan:ug zambian:zm zimbabwean:zw
afghan:af bangladeshi:bd bhutanese:bt burmese:mm cambodian:kh chinese:cn filipino:ph indian:in
indonesian:id iranian:ir iraqi:iq japanese:jp jordanian:jo korean:kr lebanese:lb malaysian:my
mongolian:mn nepalese:np nepali:np pakistani:pk palestinian:ps singaporean:sg syrian:sy thai:th
turkish:tr ukrainian:ua vietnamese:vn yemeni:ye australian:au brazilian:br canadian:ca colombian:co
haitian:ht jamaican:jm mexican:mx peruvian:pe irish:ie italian:it polish:pl scottish:gb
""".split())
_DEMONYMES_EN["south african"] = "za"
_QUI = (r"students?|citizens?|nationals?|residents?|youths?|entrepreneurs?|startups?|graduates?|"
        r"women|girls|founders?|professionals?|leaders?|journalists?|artists?|writers?|applicants?|farmers?|teachers?|researchers?|undergraduates?|scholars?")
_RE_DEMONYME = re.compile(
    r"(?<!-)\b(?:for\s+(?:young\s+)?(" + "|".join(d.replace(" ", r"[\s-]+") for d in _DEMONYMES_EN) + r")s?\b(?!\s+(?:language|studies|history|art|law))|("
    + "|".join(d.replace(" ", r"[\s-]+") for d in _DEMONYMES_EN) + r")\s+(?:" + _QUI + r"))\b", re.I)


# Le FRANÇAIS. Jusqu'au 24/12/2026 la règle ne lisait que l'anglais : sur seize annonces réservées
# écrites comme on les écrit ici (« réservée aux jeunes Ivoiriens », « être de nationalité
# camerounaise »), treize passaient. Les nationalités viennent du registre, pas d'une seconde liste.
_DEM = r"(?:" + "|".join(re.escape(d).replace(r"\-", r"[\s-]") for d in sorted(
    (d for d in _NATIONALITES if "(" not in d), key=len, reverse=True)) + r")"
_LISTE_DEM = _DEM + r"s?(?:\s*(?:,|/|\bet\b|\bou\b)\s*(?:(?:les|aux)\s+)?" + _DEM + r"s?)*(?![a-z-])"
_QUI_FR = (r"(?:etudiant|eleve|lyceen|bachelier|diplome|jeune|candidat|citoyen|ressortissant|national|femme|fille|homme|entrepreneur|"
           r"entrepreneuse|chercheur|chercheuse|enseignant|artisan|artiste|agriculteur|agricultrice|journaliste|travailleur|chomeur|"
           r"demandeur|professionnel|cadre|fonctionnaire|participant)(?:e|ne|ere|le)?s")
# Les formules qui ne disent rien d'autre qu'une condition : on les croit partout dans le texte.
_RE_FORT_FR = re.compile(
    r"\bnationalites?\s+(" + _LISTE_DEM + r")|"
    r"\b(?:reserve|exclusivement\s+ouvert|uniquement\s+ouvert)(?:e|s|es)?\s+(?:exclusivement\s+|uniquement\s+)?aux\s+(?:seule?s\s+|jeunes\s+|" + _QUI_FR + r"\s+)*(" + _LISTE_DEM + r")|"
    r"\b(?:citoyen|ressortissant)(?:ne|e)?s?\s+(" + _LISTE_DEM + r")")
# « Bourses pour les étudiants sénégalais » : vrai d'un titre, pas d'une phrase au milieu d'un article.
_RE_TITRE_FR = re.compile(
    r"\b" + _QUI_FR + r"\s+(" + _LISTE_DEM + r")|"
    r"\b(?:pour\s+les|aux)\s+(?:seule?s\s+|jeunes\s+)*(?!philippines)(" + _LISTE_DEM + r")")
# « Ressortissants du Mali et du Niger », « citizens of Ghana only », « nationals of the EU ».
_RE_FORT_PAYS = re.compile(r"\b(?:ressortissant|citoyen)(?:ne|e)?s?\s+(?:du|de\s+la|de\s+l'|des|de|d')\s*([^.;:!?|]{2,90})|"
                           r"\b(?:citizens?|nationals?)\s+of\s+([^.;:!?|]{2,90})")
_RE_FORT_EN = re.compile(r"\bmust\s+be\s+(?:an?\s+)?(" + "|".join(d.replace(" ", r"[\s-]+") for d in _DEMONYMES_EN) + r")\b(?!\s+(?:speak|language))")
UNION_EUROPEENNE = frozenset("de at be bg cy hr dk es ee fi fr gr hu ie it lv lt lu mt nl pl pt cz ro sk si se".split())
_ENSEMBLES = (("uemoa", _REGIONS["uemoa"]), ("cedeao|ecowas", _REGIONS["cedeao"]), ("cemac", {"cm", "cf", "cg", "ga", "gq", "td"}),
              ("asean", {"bn", "id", "kh", "la", "mm", "my", "ph", "sg", "th", "vn"}),
              (r"ue|eu|union europeenne|european union", UNION_EUROPEENNE))
# Un professeur « pour étudiants chinois » n'a pas à être chinois : c'est le public du poste.
_RE_PUBLIC_DU_POSTE = re.compile(r"\b(?:professeur|enseignante?|tut(?:eur|rice|or)|format(?:eur|rice)|conseill\w+|animat\w+|mentor|coach|teacher|"
                                 r"instructor|advis[eo]r|counsell?or|accompagn\w+)\b[^.|:;]{0,50}$")


# Chercher quatre cents nationalités dans chaque annonce coûte cher ; regarder d'abord si l'un de ses
# mots en est une, presque rien. Pour « sud-africain », le dernier mot suffit.
_MOTS_DEM = frozenset(f"{re.split(r'[ -]', d)[-1]}{s}" for d in (*_NATIONALITES, *_DEMONYMES_EN) if "(" not in d for s in ("", "s"))


def _isos_nommes(fragment: str) -> set:
    isos = set()
    for m in re.finditer(r"(?<![a-z-])(" + _DEM + r")s?(?![a-z-])", fragment):
        d = re.sub(r"\s", "-", m.group(1))
        isos |= {"cg", "cd"} if d.startswith("congolais") else {_NATIONALITES.get(d) or _NATIONALITES.get(m.group(1), "")}
    return isos - {""}


_RE_EXCEPTION = re.compile(r"\b(?:other\s+than|except|excluding|sauf|hors|a\s+l'exception|autres?\s+que)\b")


_RE_LISTE_OUVERTE = re.compile(r"\b(?:including|such\s+as|notamment|y\s+compris|tel(?:le)?s?\s+que|dont|par\s+exemple)\b")


def _isos_du_groupe(fragment: str) -> set:
    fragment = _RE_EXCEPTION.split(fragment)[0]      # « citizens of ASEAN countries other than Singapore »
    if _RE_LISTE_OUVERTE.search(fragment):           # « countries in Asia and the Pacific, including Russia »
        return set()
    isos = {_VERS_ISO[m.group(1)] for m in _RE_PAYS.finditer(fragment)}
    for noms, membres in _ENSEMBLES:
        if re.search(rf"\b(?:{noms})\b", fragment):
            isos |= membres
    return isos


# « Les ressortissants de l'UE n'ont pas besoin de visa », « EU citizens pay no tuition fees » : on
# parle d'eux, on ne leur réserve rien.
# « Étudiants français et étrangers », « de nationalité ivoirienne ou étrangère ». « À l'étranger » est un lieu.
OUVERT_A_TOUS = (r"\b(?:all|any)\s+(?:nationalit|countr)|\binternational\s+(?:students?|applicants?|candidates?)\b|"
                 r"\b(?:etudiants|candidats|eleves|chercheurs|talents|jeunes|et|ou)\s+(?:etrangers|etrangere|internationaux)\b|"
                 r"\btoutes?\s+(?:les\s+)?nationalites?\b|\bquelle\s+que\s+soit\s+(?:la|leur|ta|votre)\s+nationalite\b")
_RE_OUVERT_A_TOUS = re.compile(OUVERT_A_TOUS)
RE_PAS_UNE_CONDITION = re.compile(     # une dispense, pas le simple mot « visa » ou « fees » : une bourse les couvre souvent
    r"\bdispens|\bexoner|\bexempt|\bvisa[\s-]free\b|\bsans\s+visa\b|\bpas\s+(?:besoin|de\s+frais|de\s+visa)|\bne\s+paient\s+pas\b|"
    r"\b(?:no|free)\s+tuition\b|\bpay\s+no\b|\bnot\s+(?:need|require|have\s+to|pay)\b|\bno\s+visa\b")
_RE_CONDITION = re.compile(r"\breserve|\bexclusi|\buniquement\b|\bseule?s\b|\bonly\b|\bmust\b|\bexige|\brequi[sr]|\bcondition|\bcritere|\beligib|\bdoi(?:t|vent)\b|"
                           r"\betre\s+(?:de\s+nationalite|ressortissant|citoyen)|\b(?:open|ouverte?s?)\s+(?:to|aux?)\b")


def pays_exiges(texte: str, corps: bool = False) -> tuple:
    """(codes ISO, fragment) pour les seules formules qui énoncent une CONDITION.

    `corps` : le texte d'une page, et non un titre. Il faut alors que la phrase dise que c'en est une."""
    t, isos, vu = plie(texte), set(), ""
    if corps and _RE_OUVERT_A_TOUS.search(t):
        return isos, vu                   # l'article parle aussi des autres : on s'abstient
    motifs = [(_RE_FORT_PAYS, _isos_du_groupe)]
    if not _MOTS_DEM.isdisjoint(re.findall(r"[a-z]+", t)):
        motifs += [(_RE_FORT_FR, _isos_nommes), (_RE_FORT_EN, lambda f: {_DEMONYMES_EN[re.sub(r"[\s-]+", " ", f)]})]
    for motif, lit in motifs:
        for m in motif.finditer(t):
            autour = t[max(0, m.start() - 70):m.end() + 60]
            if RE_PAS_UNE_CONDITION.search(autour) or (corps and not _RE_CONDITION.search(autour)):
                continue
            trouves = lit(next(g for g in m.groups() if g))
            isos |= trouves
            vu = vu or (m.group(0)[:60] if trouves else "")
    return isos, vu.strip()


# « Empowering youths across ASEAN » partait à une Togolaise. Nos trois ensembles africains, eux, s'écrivent aussi comme employeurs.
_RE_ENSEMBLE_TITRE = re.compile(r"\b(?:across|for|from)\s+(?:the\s+)?asean\b(?!\s+(?:secretariat|centre|center))|\basean\s+(?:youths?|students?|citizens?|nationals?)\b")


def pays_reserves(texte: str) -> tuple:
    """(codes ISO nommés comme destinataires, fragment lu). Vide si l'annonce ne le dit pas."""
    isos, vu = pays_exiges(texte)
    t = plie(texte)
    if m := _RE_ENSEMBLE_TITRE.search(t):
        isos, vu = isos | dict(_ENSEMBLES)["asean"], vu or m.group(0)
    if _MOTS_DEM.isdisjoint(re.findall(r"[a-z]+", t)):
        return isos, vu
    for m in _RE_DEMONYME.finditer(t):
        if not _RE_PUBLIC_DU_POSTE.search(t[:m.start()]):
            isos.add(_DEMONYMES_EN[re.sub(r"[\s-]+", " ", m.group(1) or m.group(2))])
            vu = vu or m.group(0)
    for m in _RE_TITRE_FR.finditer(t):
        if not _RE_PUBLIC_DU_POSTE.search(t[:m.start()]):
            isos |= _isos_nommes(m.group(1) or m.group(2))
            vu = vu or m.group(0)
    return isos, vu.strip()


def _champ(offre: dict, *noms) -> str:
    return next((str(offre[n]) for n in noms if offre.get(n)), "")


def reserve_aux_nationaux(titre: str, resume: str = "", organisme: bool = False) -> bool:
    if _RE_NATIONAUX.search(f"{titre} | {resume[:200]}"):
        return True
    return organisme and bool(_RE_NATIONAUX_ORG.search(plie(titre)))


def restreint(offre: dict) -> str:
    """Ce que le titre ferme à presque tout le monde, lu sans savoir qui regarde : « interne », « nationaux » ou ""."""
    titre = _champ(offre, "titre", "title")
    if _RE_INTERNE.search(titre):
        return "interne"
    return "nationaux" if reserve_aux_nationaux(titre, _champ(offre, "resume", "content"), bool(offre.get("officiel")) and not offre.get("national")) else ""


# Un site d'emploi du Golfe dit la région, pas le pays : on garde ce qu'il dit, sans deviner.
GOLFE = frozenset(("sa", "ae", "qa", "kw", "bh", "om"))
REGION_GOLFE = "Pays du Golfe"

# « NO SPONSORSHIP » : l'employeur ne fera pas de visa de travail. Mesuré le 23/12/2026 : c'était
# la première offre servie à une infirmière de Lagos qui vise le Royaume-Uni.
_RE_SANS_VISA = re.compile(r"\bno (?:visa )?sponsorship|sponsorship (?:is )?(?:not|un)[ -]?(?:available|offered|provided)|"
                           r"\b(?:unable|not able) to (?:offer |provide )?(?:visa )?sponsor|does not (?:offer |provide )?(?:visa )?sponsor", re.I)


def refus(offre: dict, candidat: dict) -> str:
    """Raison qui ferme cette offre à ce candidat, "" si elle lui reste ouverte.

    candidat : iso (nationalité), residence (iso), niveaux (set), annees_max (int ou None).
    """
    titre = _champ(offre, "titre", "title")
    resume = _champ(offre, "resume", "content")
    org = bool(offre.get("officiel")) and not offre.get("national")
    if _RE_INTERNE.search(titre):
        return "réservé au personnel en poste"
    iso, lieu = candidat.get("iso") or "", str(offre.get("pays") or "")
    chez_lui = {x for x in (iso, candidat.get("residence")) if x}
    eligibles = {x for x in str(offre.get("eligibles") or "").split(",") if x}
    if iso and eligibles and iso not in eligibles:
        return "nationalité hors de la liste officielle"
    if chez_lui and lieu and lieu not in chez_lui and _RE_SANS_VISA.search(f"{titre} | {resume}"):
        return f"pas de visa de travail ({nom_pays(lieu)})"
    if iso and lieu and lieu != iso and reserve_aux_nationaux(titre, resume, org):
        return f"réservé aux ressortissants ({nom_pays(lieu)})"
    if iso and not lieu and org and reserve_aux_nationaux(titre, resume, org):
        return "réservé aux ressortissants d'un pays que l'annonce ne dit pas"
    if chez_lui and org and lieu and lieu not in chez_lui and _RE_LOCAUX.search(f"{titre} | {resume[:120]}"):
        return f"recrutement sur place ({nom_pays(lieu)})"
    dits, vises = {x for x in str(offre.get("niveaux") or "").split(",") if x}, candidat.get("niveaux") or set()
    if dits and vises and not dits & set(vises):
        return "niveau d'études : " + ", ".join(sorted(dits))
    plafond = candidat.get("annees_max")
    if plafond is not None and offre.get("officiel"):
        n = annees_exigees(titre, resume)
        if n is not None and n > plafond:
            return f"{n} ans d'expérience exigés"
    return ""


# Grades de la fonction publique internationale -> années d'expérience habituellement exigées
# au Secrétariat de l'ONU : P-2 deux ans, P-3 cinq, P-4 sept, P-5 dix, D-1 quinze. On ne lit
# que des grades écrits, jamais une impression de séniorité.
_ANNEES_PAR_GRADE = {"p1": 0, "p2": 2, "p3": 5, "p4": 7, "p5": 10, "d1": 15, "d2": 15}


def annees_exigees(titre: str, resume: str = "") -> int | None:
    """Années d'expérience exigées si l'annonce le dit, None sinon."""
    t = plie(f"{titre} {resume}")
    m = re.search(r"(?<![a-z0-9])([pd])-?([1-5])(?![0-9a-z])", t)
    if m and (m.group(1) + m.group(2)) in _ANNEES_PAR_GRADE:
        return _ANNEES_PAR_GRADE[m.group(1) + m.group(2)]
    if re.search(r"(?<![a-z])(intern|internship|stage|stagiaire|traineeship|i-1)(?![a-z])", t):
        return 0
    m = re.search(r"(\d{1,2})\s*(?:\+\s*)?(?:years?|ans)\b[^.]{0,30}experience|"
                  r"experience[^.]{0,30}?(\d{1,2})\s*(?:years?|ans)\b", t)
    if m:
        n = int(m.group(1) or m.group(2))
        return n if n <= 20 else None
    return None


# ── Niveau d'études : ce que la personne peut viser après son dernier diplôme ──────────────
_DIPLOMES = [        # du plus haut au plus bas ; on s'arrête au premier trouvé
    ("doctorat", r"doctorat|ph\.?\s?d\b|these"),
    ("master", r"master|\bm[12]\b|ingenieur|dess|dea|maitrise|\bmba\b|bac\s*\+\s*5"),
    ("licence", r"licence|bachelor|\bbts\b|\bdut\b|\bdti\b|bac\s*\+\s*[234]|\bl3\b"),
    ("bac", r"\bbac\b|baccalaureat|terminale|high school"),
]
_SUITE = {"bac": {"licence"}, "licence": {"licence", "master"},
          "master": {"master", "doctorat"}, "doctorat": {"doctorat", "postdoctorat"}}


def niveaux_vises(diplomes: str, demande: str = "") -> set:
    """Niveaux de bourse utiles. La demande écrite l'emporte sur le diplôme ; vide = on ignore."""
    d = plie(demande)
    dits = {n for n, motif in (("postdoctorat", r"post-?\s?doc"), ("doctorat", r"(?<!post)(?<!post-)doctora|\bphd\b|these"),
                               ("master", r"master"), ("licence", r"licence|bachelor"))
            if re.search(motif, d)}
    if dits:
        return dits
    t = plie(diplomes)
    for niveau, motif in _DIPLOMES:
        if re.search(motif, t):
            return set(_SUITE[niveau])
    return set()


# ══ 4. LECTEURS : du format de l'organisme à notre format commun ═════════════════════════
def _texte(s) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


# Codes pays de CampusBourses, extraits de son application le 23/12/2026 (181 entrées).
_CF_PAYS = dict(x.split(":") for x in """
1:za 3:ao 5:bj 6:bw 7:bf 8:bi 9:cm 11:cv 12:cf 13:km 14:cg 16:ci 17:dj 19:er 55:sz 20:et 21:ga
22:gm 23:gh 24:gn 25:gw 307:gq 27:ke 28:ls 29:lr 30:ly 31:mg 33:mw 34:ml 36:mu 37:mr 39:mz 40:na
41:ne 42:ng 43:ug 300:cd 45:rw 49:sn 50:sc 51:sl 52:so 54:sd 56:tz 57:td 58:tg 61:zm 62:zw 66:ar
70:bz 72:bo 73:br 75:ca 264:ca 76:cl 77:co 78:cr 79:cu 81:dm 83:ec 84:us 89:gt 90:gy 92:ht 93:hn
94:jm 96:mx 98:ni 99:pa 100:py 101:pe 80:do 104:lc 82:sv 107:sr 108:tt 110:uy 111:ve 2:dz 119:sa
122:bh 18:eg 132:ae 137:iq 138:ir 139:il 141:jo 144:kw 146:lb 35:ma 154:om 159:qa 162:sy 157:ps
60:tn 171:ye 118:af 229:au 123:bd 124:bt 151:mm 125:bn 126:kh 127:cn 130:kp 131:kr 134:hk 135:in
136:id 140:jp 145:la 308:vn 148:my 149:mv 150:mn 152:np 246:nz 156:pk 248:pg 158:ph 160:sg 161:lk
164:tw 165:th 167:tl 257:vu 262:vn 174:al 175:de 176:ad 120:am 178:at 121:az 179:be 180:by 181:ba
182:bg 183:cy 184:hr 185:dk 186:es 187:ee 189:fi 133:ge 192:gr 195:hu 196:ie 197:is 198:it 142:kz
143:kg 302:rs 201:lv 202:li 203:lt 204:lu 206:mt 208:md 303:mc 304:me 210:no 155:uz 211:nl 212:pl
213:pt 205:mk 225:cz 214:ro 215:gb 216:ru 305:sm 306:rs 220:sk 221:si 223:se 224:ch 163:tj 168:tm
169:tr 226:ua 301:va""".split())
_CF_NIVEAUX = {"1": "licence", "2": "master", "3": "doctorat", "4": "postdoctorat"}
_CF_DOMAINES = {
    "10000": "agriculture agroalimentaire", "20000": "architecture urbanisme",
    "30000": "arts culture design mode", "40000": "biologie", "50000": "chimie",
    "60000": "communication journalisme", "70000": "droit", "80000": "environnement",
    "90000": "informatique", "100000": "langues lettres",
    "110000": "management gestion finance commerce", "120000": "mathématiques",
    "130000": "physique", "140000": "santé social", "150000": "éducation",
    "160000": "ingénierie", "170000": "économie politique", "180000": "sciences humaines",
    "190000": "sport", "200000": "tourisme hôtellerie restauration",
    "210000": "transport logistique",
}


def lire_campusbourses(data: dict, aujourdhui: date | None = None) -> list:
    """Annuaire officiel des bourses (Campus France) -> format commun.

    Chaque programme porte sa date de clôture, ses niveaux, ses domaines et la LISTE EXACTE des
    nationalités admises : c'est la seule source du catalogue qui permette de dire oui ou non
    au lieu de deviner. Les programmes clos sont écartés ici. Le 23/12/2026, l'annuaire en
    servait 378, dont 348 clos : les garder aurait fait postuler dans le vide.
    """
    jour = (aujourdhui or datetime.now(timezone.utc).date()).isoformat()
    out = []
    for p in (data or {}).get("programs") or []:
        fin = str(p.get("endAt") or "")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fin) or fin < jour:
            continue
        titre, num = _texte(p.get("title")), str(p.get("bourseId") or "")
        if not titre or not num.isdigit():
            continue
        codes = [c for c in str(p.get("countryListId") or "").split(",") if c]
        # Un code inconnu de notre table ne doit exclure personne : on garde ce qu'on lit.
        eligibles = sorted({_CF_PAYS[c] for c in codes if c in _CF_PAYS})
        niveaux = [_CF_NIVEAUX[n] for n in str(p.get("levelListId") or "").split(",") if n in _CF_NIVEAUX]
        doms = [d for d in str(p.get("domainListId") or "").split(",") if d]
        tous = len(doms) >= 18 or not doms
        sujet = "tous domaines" if tous else ", ".join(_CF_DOMAINES.get(d, "") for d in doms if d in _CF_DOMAINES)
        out.append({
            "titre": titre[:180], "type": "bourse", "scope": "intl", "officiel": 1,
            "url": f"https://campusbourses.campusfrance.org/search?search=BC{num.zfill(4)}&lang=fr",
            "resume": (f"Niveau : {', '.join(niveaux) or 'non précisé'} · {sujet} · "
                       f"{_texte(p.get('synthese'))}")[:300],
            "date": str(p.get("updatedAt") or ""), "deadline_iso": fin, "pays": "fr",
            "eligibles": ",".join(eligibles), "niveaux": ",".join(niveaux),
            "tous_domaines": 1 if tous else 0})
    return out


def _date_us(s: str) -> str:
    """« 01/03/2027 23:59 » écrit à New York : le 3 janvier, pas le 1er mars."""
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", s or "")
    return f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m and int(m.group(1)) <= 12 else ""


def lire_onu(xml: str) -> list:
    """Flux des postes de l'ONU -> format commun.

    Un lecteur à part pour DEUX raisons mesurées le 23/12/2026 : le lecteur RSS s'arrête à 30
    entrées sur 513, et les dates y sont écrites à l'américaine, que notre lecteur de dates
    françaises inverse (une clôture au 3 janvier devenait le 1er mars).
    """
    out = []
    for bloc in re.findall(r"<item>(.*?)</item>", xml or "", re.S):
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", bloc, re.S)
        lien = re.search(r"<link>\s*(.*?)\s*</link>", bloc, re.S)
        if not t or not lien:
            continue
        champs = dict(re.findall(r"([A-Z][A-Za-z/ ]+?) : (.*?)\s*(?:<br>|\]\]>|$)", bloc))
        titre, grade = _texte(t.group(1)), champs.get("Level", "").strip()
        ville = _texte(champs.get("Duty Station", ""))
        if len(titre) < 4:
            continue
        out.append({
            "titre": (titre.title() if titre.isupper() else titre)[:160] + (f" ({grade})" if grade else ""),
            "url": unescape(lien.group(1)).strip(), "type": "emploi", "scope": "intl", "officiel": 1,
            "resume": f"{ville.title()} · {_texte(champs.get('Job Family', ''))} · "
                      f"{_texte(champs.get('Department/Office', ''))}"[:300],
            "date": _date_us(champs.get("Posted Date", "")), "deadline_iso": _date_us(champs.get("Deadline", "")),
            "pays": (pays_dans(ville, phrase=False) or [""])[0]})
    return out


_RE_CREUX = re.compile(r"duties and responsibilities|apply by: ?[\w/]+|iom, un migration agency[^.]*\.?", re.I)


def lire_oracle(data: dict, base: str, site: str) -> list:
    """Offres d'un site de carrières Oracle (FNUAP, OIM) -> format commun.

    Pas le PNUD : son robots.txt interdit toute lecture automatique (« Disallow: / »). Son
    API répond, mais passer par la porte de service d'un refus reste un contournement.
    """
    items = (data or {}).get("items") or []
    offres = (items[0].get("requisitionList") or []) if items and isinstance(items[0], dict) else []
    out = []
    for r in offres:
        titre, num = _texte(r.get("Title")), str(r.get("Id") or "")
        if len(titre) < 5 or not num:
            continue
        lieu = _texte(r.get("PrimaryLocation"))
        iso = str(r.get("PrimaryLocationCountry") or "").lower()
        out.append({
            "titre": titre[:180], "type": "emploi", "scope": "intl", "officiel": 1,
            "url": f"{base}/hcmUI/CandidateExperience/en/sites/{site}/job/{num}",
            "resume": f"{lieu} · {_RE_CREUX.sub('', _texte(r.get('ShortDescriptionStr')))}".strip(" ·")[:300],
            "date": str(r.get("PostedDate") or ""),
            "deadline_iso": str(r.get("PostingEndDate") or "")[:10],
            "pays": iso if iso in PAYS else (pays_dans(lieu, phrase=False) or [""])[0]})
    return out


def lire_plan_du_site(xml: str, motif: str, limite: int = 0) -> list:
    """Offres nommées dans un sitemap : le titre vit dans l'adresse.

    Pour l'Union africaine et l'OIT, dont la page de liste est construite en JavaScript et dont
    le flux RSS (/services/) est interdit par robots.txt. Le plan du site, lui, est publié
    exprès pour les robots. Pas de date : son <lastmod> date la carte, pas l'annonce.
    `limite` : ne garder que les adresses touchées le plus récemment. careersingulf.com publie
    16 675 annonces dans son plan, archives comprises : tout prendre remplirait le pool deux fois.
    """
    out, vus = [], set()
    blocs = re.findall(r"<url>(.*?)</url>", xml or "", re.S)
    if limite:
        blocs = [b for b in blocs if (m := re.search(r"<loc>\s*([^<]+?)\s*</loc>", b)) and re.search(motif, unescape(m.group(1)))]
        blocs.sort(key=lambda b: (re.search(r"<lastmod>([^<]+)", b) or ["", ""])[1], reverse=True)
        blocs = blocs[:limite]
    for bloc in blocs:
        m = re.search(r"<loc>\s*([^<]+?)\s*</loc>", bloc)
        if not m:
            continue
        lien = unescape(m.group(1))
        n = re.search(motif, lien)
        if not n or lien in vus:
            continue
        vus.add(lien)
        titre = re.sub(r"\s+", " ", unquote(n.group(1)).replace("-", " ").replace("_", ".")).strip()
        titre = re.sub(r"(?: [A-Z]{2})? \d+$", "", titre)       # code postal ou de doublon collé
        if titre.islower():
            titre = titre[:1].upper() + titre[1:]
        if len(titre) < 8:
            continue
        # Ces adresses commencent par la ville : elle décrit le lieu, pas le poste.
        lieu, ville = "", _RE_LIEUX.match(plie(titre))
        if ville and len(titre) - ville.end() >= 5 and len(plie(titre)) == len(titre):
            lieu, titre = titre[:ville.end()], titre[ville.end():].strip(" -,")
        out.append({"titre": titre[:180], "url": lien, "resume": lieu, "date": "",
                    "pays": _LIEUX[ville.group(1)] if ville else (pays_dans(titre, phrase=False) or [""])[0]})
    return out


def lire_unicef(xml: str) -> list:
    """Postes de l'UNICEF, lus dans le plan du site qu'il publie pour les robots.

    Sa page de recherche a un mur anti-robot ; son plan, non, et son robots.txt l'annonce.
    L'adresse se termine par le pays : « security-manager-p-4-ft-063635-abuja-nigeria-wcar-nigeria ».
    Le numéro, le contrat et le bureau régional ne disent rien à personne : on les retire.
    """
    out = []
    for o in lire_plan_du_site(xml, r"/jobs/([a-z0-9-]{12,})/?$"):
        brut = o["url"].rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
        o["pays"] = (pays_dans(brut, phrase=False) or [""])[-1]
        t = re.sub(r"\b(?:re advertisement|internal external|readvertisement|\d{5,}|wcar|esar|esaro|wcaro|eapro|lacro|ecaro|"
                   r"ecamena|mena|menaro|rosa|req|ft|ta)\b", " ", brut, flags=re.I)
        t = re.sub(r"\b(no|p|g|gs|d) (\d)\b", lambda m: f"{m.group(1).upper()}-{m.group(2)}", t)
        t = re.sub(r"\s+", " ", t).strip()
        mots = t.split()
        if len(mots) > 2 and mots[-1] in mots[:-1]:       # « nigeria … nigeria »
            t = " ".join(mots[:-1])
        o["titre"] = (t[:1].upper() + t[1:])[:170]
        o["resume"] = t[:300] if len(t) > 170 else ""     # « nationals only » vit souvent à la fin
        out.append(o)
    return out


def lire_nhs(xml: str) -> list:
    """NHS Jobs, le service public de santé britannique, par son API XML ouverte."""
    out = []
    for bloc in re.findall(r"<vacancyDetails>(.*?)</vacancyDetails>", xml or "", re.S):
        def _v(nom, bloc=bloc):
            m = re.search(rf"<{nom}>(.*?)</{nom}>", bloc, re.S)
            return _texte(m.group(1)) if m else ""
        titre, lien, qui = _v("title"), _v("url"), _v("employer")
        if not titre or not lien.startswith("https://"):
            continue
        out.append({"titre": f"{titre} · {qui}"[:180] if qui else titre, "url": lien,
                    "resume": " · ".join(x for x in (_v("location"), _v("salary"), _v("type"), _v("description")) if x)[:300],
                    "date": _v("postDate")[:10], "deadline_iso": _v("closeDate")[:10], "pays": "gb"})
    return out


def lire_unvacancies(xml: str) -> list:
    """Postes du système des Nations unies relayés par unvacancies.org.

    C'est la voie qui remplace les portails fermés aux robots (PNUD, HCR, PAM, Banque mondiale).
    On ne contourne rien : ce site indépendant OFFRE ce flux aux autres sites (« no account or
    agreement »), son robots.txt autorise l'indexation avec renvoi, et chaque fiche mène au
    portail officiel, où se fait la candidature. On dit donc « via unvacancies.org ».
    """
    out = []
    for bloc in re.findall(r"<item>(.*?)</item>", xml or "", re.S):
        def _v(nom, bloc=bloc):
            m = re.search(rf"<{nom}(?: [^>]*)?>(.*?)</{nom}>", bloc, re.S)
            return _texte(re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))) if m else ""
        titre, lien, org = _v("title"), _v("link"), _v("category")
        if not titre or not lien.startswith("https://"):
            continue
        resume = re.sub(r"^Closes [^.]*\. ?", "", _v("description"))
        out.append({"titre": titre[:180], "url": lien, "resume": resume[:300], "date": "",
                    "deadline_iso": _v("schema:validThrough")[:10],
                    "pays": (pays_dans(titre, phrase=False) or [""])[0],
                    "organisme": f"{org} (via unvacancies.org)" if org else "Nations unies (via unvacancies.org)"})
    return out


# ══ 5. LA COUVERTURE, COMPTÉE ═════════════════════════════════════════════════════════════
def couverture() -> dict:
    """Par continent : pays reconnus, pays avec un portail vérifié (emploi, études), manquants."""
    out = {}
    for code, nom in CONTINENTS.items():
        isos = [i for i, p in PAYS.items() if p["continent"] == code]
        avec = [i for i in isos if i in PORTAILS]
        out[nom] = {
            "pays": len(isos), "avec_portail": len(avec),
            "emploi": sum(1 for i in isos if portails(i, "emploi")),
            "etudes": sum(1 for i in isos if portails(i, "etudes")),
            "sans_portail": sorted(nom_pays(i) for i in isos if i not in PORTAILS)}
    return out
