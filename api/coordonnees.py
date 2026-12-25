"""L'adresse e-mail et le téléphone d'un CV restent chez nous.

Pour lire un CV, on l'envoie à un modèle d'IA, aux États-Unis. Ce modèle n'a besoin ni de l'adresse ni du numéro
pour comprendre un parcours : on les remplace par des repères avant l'envoi, et on les remet dans sa réponse.

CE QUE CE MODULE NE FAIT PAS. Le nom, le parcours, l'adresse postale et les liens partent : ils sont mêlés au
texte, et un filtre qui promettrait de les attraper mentirait. Une photo ou un scan lu par l'IA part tel quel.
Le site dit la même chose (`web/confidentialite.html`) ; changer l'un oblige à changer l'autre.
"""
import re

_COURRIEL = re.compile(r"[\w.+\-]{1,64}@[\w\-]{1,63}(?:\.[\w\-]{1,63}){1,4}")
_SEP = r"[ .\-\u00a0\u202f/()]{0,3}"
_ICI = r"(?<![\w+.,\-])"
_TELEPHONE = re.compile(
    rf"(?P<mot>\b(?:t[ée]l(?:[ée]phone)?|phone|mobile|cell|gsm|whats ?app|contacts?)\W{{1,6}}?)"
    rf"(?P<annonce>\+?\d(?:{_SEP}\d){{7,14}})(?!\d)"                                  # Tél : 97000000
    rf"|(?P<seul>(?<![\w+])(?:\+|00){_SEP}\d(?:{_SEP}\d){{8,13}}"                     # +229 01 97 00 00 00
    rf"|{_ICI}0[1-9](?:[ .\-\u00a0\u202f]?\d{{2}}){{4}}"                             # 01 97 00 00 00
    rf"|{_ICI}[4-9]\d(?:[ .\-\u00a0\u202f]?\d{{2}}){{3}})(?!\d)", re.I)           # 97 00 00 00, l'ancien format
_REFERENCES = re.compile(r"\br[ée]f[ée]rences?\b|\breferees?\b", re.I)

# Des repères qui ressemblent à ce qu'ils remplacent : un modèle recopie une adresse, il traduit ou corrige un
# mot entre crochets. Ni l'un ni l'autre ne peut appartenir à quelqu'un (« .invalid » est réservé, RFC 2606).
_REPERE = re.compile(r"contact(\d{1,2})@exemple\.invalid|(?<!\d)\+?(0(?:[\s.\-()\u00a0]{0,2}\d){10})(?!\d)", re.I)

CONSIGNE = ("\n(Les adresses e-mail et les numéros de téléphone ont été remplacés par des repères comme "
            "contact1@exemple.invalid ou +00000000001. Recopie-les tels quels, chacun à sa place.)")


class Masque:
    """Cache les coordonnées d'un texte, puis les remet dans la réponse. Un masque par échange."""

    def __init__(self):
        self.courriels: list[str] = []
        self.telephones: list[str] = []
        self._apres_references: set[str] = set()

    def _repere(self, liste: list, vrai: str, forme: str) -> str:
        if vrai not in liste:
            if len(liste) >= 99:
                return ""
            liste.append(vrai)
        return forme.format(liste.index(vrai) + 1)

    def cacher(self, texte: str) -> str:
        texte = str(texte or "")
        coupe = _REFERENCES.search(texte)
        limite = coupe.start() if coupe else len(texte)

        def _courriel(m):
            if m.start() >= limite:
                self._apres_references.add(m[0])
            return self._repere(self.courriels, m[0], "contact{}@exemple.invalid")

        def _telephone(vrai):
            if texte.find(vrai) >= limite:
                self._apres_references.add(vrai)
            return self._repere(self.telephones, vrai, "+000000000{:02d}")

        return _TELEPHONE.sub(lambda m: (m["mot"] or "") + _telephone(m["annonce"] or m["seul"]),
                              _COURRIEL.sub(_courriel, texte))

    def rendre(self, reponse):
        """La réponse, vraies coordonnées remises. Un repère que le modèle a inventé est effacé."""
        if isinstance(reponse, dict):
            return {k: self.rendre(v) for k, v in reponse.items()}
        if isinstance(reponse, list):
            return [self.rendre(v) for v in reponse]
        if not isinstance(reponse, str):
            return reponse

        def _vrai(m):
            if m[1]:
                liste, rang = self.courriels, int(m[1])
            else:
                chiffres = re.sub(r"\D", "", m[2])
                if not chiffres.startswith("0" * 9):
                    return m[0]                               # un vrai numéro, pas un repère
                liste, rang = self.telephones, int(chiffres[9:])
            return liste[rang - 1] if 0 < rang <= len(liste) else ""
        return _REPERE.sub(_vrai, reponse)

    def completer(self, profil: dict) -> dict:
        """Remplit l'adresse et le numéro que le modèle aurait pris pour des exemples et laissés vides.
        Une coordonnée lue après « Références » est celle de quelqu'un d'autre : on ne la prend pas."""
        if not isinstance(profil, dict) or profil.get("est_cv") is False:
            return profil
        ident = profil.get("identite")
        if not isinstance(ident, dict):
            return profil
        for champ, liste in (("email", self.courriels), ("telephone", self.telephones)):
            siens = [v for v in liste if v not in self._apres_references]
            if siens and not str(ident.get(champ) or "").strip():
                ident[champ] = siens[0]
        return profil
