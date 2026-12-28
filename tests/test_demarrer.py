"""Le démarrage sans droits d'administrateur (v4.92). Le vrai conteneur est essayé dans la CI (`deploy-path`)."""
import os
import pathlib
import sys

import pytest

API = pathlib.Path(__file__).resolve().parent.parent / "api"
sys.path.insert(0, str(API))
import demarrer


def test_data_change_de_main_sans_suivre_les_liens(tmp_path, monkeypatch):
    dehors = tmp_path / "dehors"
    dehors.mkdir()
    (dehors / "a_lhote").write_text("x")
    data = tmp_path / "data"
    (data / "tmp").mkdir(parents=True)
    (data / "sessions.db").write_text("x")
    (data / "lien").symlink_to(dehors)
    vus = []
    monkeypatch.setattr(os, "lchown", lambda p, u, g: vus.append((pathlib.Path(p).name, u, g)))
    demarrer.rendre(str(data), 10001)
    assert sorted(vus) == [(n, 10001, 10001) for n in ("data", "lien", "sessions.db", "tmp")]


@pytest.mark.parametrize("rate", [False, True])
def test_les_droits_partent_et_une_base_non_rendue_narrete_pas_le_bot(monkeypatch, capsys, rate):
    faits = []

    def _rendre(*a):
        if rate:
            raise PermissionError("lecture seule")
    monkeypatch.setattr(os, "getuid", lambda: 0)
    monkeypatch.setattr(demarrer, "rendre", _rendre)
    monkeypatch.setattr(demarrer, "quitter_les_droits", lambda c: faits.append(c))
    monkeypatch.setattr(os, "execvp", lambda f, a: faits.append(f))
    monkeypatch.setenv("HOME", "/root")
    demarrer.main()
    assert faits == (["uvicorn"] if rate else [10001, "uvicorn"])
    assert ("lecture seule" in capsys.readouterr().out) == rate


def test_limage_et_les_deux_reglages_disent_la_meme_chose():
    """Les limites sont écrites deux fois : pour une installation neuve, et pour un serveur qui a déjà la sienne."""
    image = (API / "Dockerfile").read_text(encoding="utf-8")
    assert f"--uid {demarrer.COMPTE} " in image and 'CMD ["python", "demarrer.py"]' in image
    compose, deploy = (API / "docker-compose.yml").read_text(encoding="utf-8"), (API.parent / "scripts" / "deploy.sh").read_text(encoding="utf-8")
    for ligne in ("init: true", "mem_limit: 1400m", "pids_limit: 256", 'security_opt: ["no-new-privileges:true"]', "cap_drop: [ALL]",
                  "cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, KILL, SETGID, SETUID]"):
        assert f"    {ligne}\n" in compose and f"    {ligne}\n" in deploy, ligne
