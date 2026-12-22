"""Les failles ignorées par le job `audit` doivent le rester pour une bonne raison.

Une exception d'audit est une porte qu'on laisse ouverte. Celle-ci n'est acceptable que tant
que sa justification est vraie ; ces tests la vérifient, pour qu'elle ne survive pas à sa raison.
"""

import pathlib
import re

RACINE = pathlib.Path(__file__).resolve().parent.parent
CI = (RACINE / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
REQ = (RACINE / "api" / "requirements.txt").read_text(encoding="utf-8")


def _pin(paquet):
    m = re.search(rf"^{paquet}==([^\s#]+)", REQ, re.I | re.M)
    return m.group(1) if m else None


def test_imagemath_n_est_jamais_utilise():
    """CVE-2026-137940 ne touche que ImageMath. Le jour où le code s'en sert, l'exception
    devient une faille réelle : ce test casse avant."""
    for f in (RACINE / "api").rglob("*.py"):
        assert "ImageMath" not in f.read_text(encoding="utf-8"), f"{f.name} utilise ImageMath"


def test_l_exception_pillow_tombe_avec_la_version():
    """Elle ne vaut que pour Pillow 13.0.0, la dernière version touchée. Une mise à jour de
    Pillow doit retirer l'exception du job, sinon elle protégerait une version qui n'en a
    plus besoin, et masquerait la prochaine faille du même identifiant."""
    if "CVE-2026-137940" in CI:
        assert _pin("Pillow") == "13.0.0", (
            "Pillow a changé de version : retirer --ignore-vuln CVE-2026-137940 / "
            "GHSA-rr9w-vmjp-9cg9 de .github/workflows/ci.yml")


def test_chaque_exception_a_sa_raison():
    for ident in re.findall(r"--ignore-vuln\s+(\S+)", CI):
        assert CI.count(ident) >= 2, f"{ident} ignoré sans justification écrite dans ci.yml"
