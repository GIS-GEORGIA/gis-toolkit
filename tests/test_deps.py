# -*- coding: utf-8 -*-
"""Component catalogue + pip installer plans (no Qt, no network: pip is replaced by a fake process)."""
import io
import os
import re

import pytest

from tools import deps_catalog as cat
from tools import deps_installer as inst

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _requirements():
    """{name: [specs]} from requirements-core.txt + requirements-optional.txt (markers dropped, extras kept)."""
    out = {}
    for fn in ("requirements-core.txt", "requirements-optional.txt"):
        for line in open(os.path.join(ROOT, fn), encoding="utf-8"):
            line = line.split("#")[0].split(";")[0].strip()
            if not line:
                continue
            name = re.match(r"[A-Za-z0-9_.\-]+", line).group(0)
            out.setdefault(name.lower(), []).append(line)
    return out


# ------------------------------------------------------------------------------------------- catalogue
def test_catalogue_matches_the_requirements_files():
    reqs = _requirements()
    pip = [c for c in cat.COMPONENTS if c.kind == cat.PIP]
    for c in pip:
        name = re.match(r"[A-Za-z0-9_.\-]+", c.pip).group(0).lower()
        assert name in reqs, "{} is not in requirements-*.txt".format(c.pip)
        assert any(r.replace(" ", "") == c.pip.replace(" ", "") or r.replace(" ", "").startswith(c.pip.replace(" ", "")
                                                                                              .split(",")[0])
                   for r in reqs[name]), (c.pip, reqs[name])
    catalogued = {re.match(r"[A-Za-z0-9_.\-]+", c.pip).group(0).lower() for c in pip}
    assert set(reqs) - catalogued == set(), "requirement without a catalogue entry"


def test_every_tool_id_in_the_catalogue_exists_in_the_registry():
    from v2 import registry
    for c in cat.COMPONENTS:
        for t in c.tools:
            assert t in registry.BY_ID, (c.id, t)


def test_pyside6_6_12_0_is_excluded_on_linux_python_311_only():
    c = cat.BY_ID["PySide6"]
    assert cat.pip_spec(c, "linux", (3, 11)) == "PySide6>=6.6,!=6.12.0"
    assert cat.pip_spec(c, "linux", (3, 12)) == "PySide6>=6.6"
    assert cat.pip_spec(c, "win32", (3, 11)) == "PySide6>=6.6"


def test_platforms_are_respected():
    ids_win = {c.id for c in cat.COMPONENTS if cat.applicable(c, "win32")}
    ids_lin = {c.id for c in cat.COMPONENTS if cat.applicable(c, "linux")}
    assert {"pyodbc", "access_driver"} <= ids_win and not ({"pyodbc", "access_driver"} & ids_lin)
    assert "tkinter" in ids_lin and "tkinter" not in ids_win


def test_detect_finds_installed_and_reports_a_missing_package(monkeypatch):
    r = {x["id"]: x for x in cat.detect_all()}
    assert r["shapely"]["ok"] and r["shapely"]["version"]         # shapely is in every CI job (geopandas is not)
    ghost = cat.Component("ghost", cat.PIP, ("x", "x"), "no_such_module_xyz", "no-such-dist", "ghost>=1")
    d = cat.detect(ghost)
    assert d["ok"] is False and d["version"] == ""


def test_missing_for_tool(monkeypatch):
    fake = [{"id": "psycopg", "ok": False, "version": "", "detail": "", "component": cat.BY_ID["psycopg"]},
            {"id": "ezdxf", "ok": True, "version": "1", "detail": "", "component": cat.BY_ID["ezdxf"]}]
    assert [c.id for c in cat.missing_for_tool("gdb2pg", fake)] == ["psycopg"]
    assert cat.missing_for_tool("dwg_convert", fake) == []


# ------------------------------------------------------------------------------------------- plans
def _env(**kw):
    base = dict(frozen=False, in_venv=False, externally_managed=False, pip_ok=True, platform="linux",
                python="/usr/bin/python3", app_dir="/opt/gis box")
    base.update(kw)
    return inst.Env(**base)


def test_only_catalogue_components_can_be_installed():
    for bad in ("pip; rm -rf /", "requests", "--index-url=http://evil", "ogr2ogr", "tkinter", ""):
        with pytest.raises(ValueError):
            inst.install_plan([bad], _env())
    assert inst.install_plan([], _env()).mode == "nothing"


def test_frozen_exe_installs_nothing():
    p = inst.install_plan(["psycopg"], _env(frozen=True, platform="win32"))
    assert p.mode == "bundled" and p.steps == []


def test_venv_installs_into_the_venv_without_user_flag():
    p = inst.install_plan(["psycopg", "ezdxf"], _env(in_venv=True))
    (cmd,) = p.steps
    assert cmd[:4] == ["/usr/bin/python3", "-m", "pip", "install"] and "--user" not in cmd
    assert "--only-binary" in cmd and cmd[cmd.index("--only-binary") + 1] == ":all:"
    assert cmd[-2:] == ["psycopg[binary]>=3.1", "ezdxf>=1.4"] and p.mode == "pip"


def test_plain_system_python_installs_for_the_user_only():
    p = inst.install_plan(["psycopg"], _env())
    assert p.mode == "pip_user" and "--user" in p.steps[0]


def test_externally_managed_python_gets_its_own_venv_never_break_system_packages(tmp_path):
    env = _env(externally_managed=True, app_dir=str(tmp_path))
    p = inst.install_plan(["psycopg"], env)
    assert p.mode == "venv" and p.target == str(tmp_path / ".venv")
    assert p.steps[0] == ["/usr/bin/python3", "-m", "venv", str(tmp_path / ".venv")]
    pip_step = p.steps[1]
    assert pip_step[0] == env.venv_python and "--break-system-packages" not in pip_step and "--user" not in pip_step
    for spec in ("geopandas>=1.0", "pyogrio>=0.9", "psycopg[binary]>=3.1"):
        assert spec in pip_step
    assert any(s.startswith("PySide6") for s in pip_step)
    assert "sudo" not in " ".join(sum(p.steps, []))


def test_existing_venv_is_reused(tmp_path):
    env = _env(externally_managed=True, app_dir=str(tmp_path))
    os.makedirs(os.path.dirname(env.venv_python))
    open(env.venv_python, "w").close()
    p = inst.install_plan(["psycopg"], env)
    assert len(p.steps) == 1 and p.steps[0][0] == env.venv_python


def test_no_pip_is_reported_not_guessed():
    assert inst.install_plan(["psycopg"], _env(pip_ok=False)).reason == "no_pip"
    assert inst.install_plan(["psycopg"], _env(in_venv=True, pip_ok=False)).mode == "blocked"


def test_apt_command_is_text_only():
    assert inst.apt_command(["tkinter", "ogr2ogr", "psycopg"]) == "sudo apt install python3-tk gdal-bin"
    assert inst.apt_command(["psycopg"]) == ""


# ------------------------------------------------------------------------------------------- running
class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = io.StringIO("".join(l + "\n" for l in lines))
        self.code, self.terminated = code, False

    def wait(self, timeout=None):
        return self.code

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True


def _plan():
    return inst.InstallPlan("pip", ["psycopg"], [["py", "-m", "pip", "install", "x"], ["py", "-V"]])


def test_run_plan_streams_output_and_runs_every_step():
    logs, procs = [], []

    def popen(argv, **kw):
        procs.append((argv, kw))
        return FakeProc(["Collecting x", "Successfully installed x-1"])
    assert inst.run_plan(_plan(), logs.append, lambda: False, popen) == 2
    assert logs[0].startswith("$ ") and "Successfully installed x-1" in logs
    assert all(kw["env"]["PIP_NO_INPUT"] == "1" for _a, kw in procs)


def test_run_plan_failure_reports_the_tail():
    with pytest.raises(inst.InstallError) as e:
        inst.run_plan(_plan(), lambda s: None, lambda: False,
                      lambda argv, **kw: FakeProc(["ERROR: No matching distribution"], code=1))
    assert "exit code 1" in str(e.value) and "No matching distribution" in str(e.value)


def test_run_plan_cancel_terminates_the_process():
    procs = []

    def popen(argv, **kw):
        procs.append(FakeProc(["a", "b", "c"]))
        return procs[-1]
    with pytest.raises(inst.InstallCancelled):
        inst.run_plan(_plan(), lambda s: None, lambda: True, popen)
    assert procs[0].terminated and len(procs) == 1


def test_run_plan_refuses_bundled_and_blocked_plans():
    for mode in ("bundled", "blocked", "nothing"):
        with pytest.raises(inst.InstallError):
            inst.run_plan(inst.InstallPlan(mode), popen=lambda *a, **k: None)


# ------------------------------------------------------------------------------------------- ogr2ogr
def test_save_ogr2ogr_keeps_other_settings(tmp_path, monkeypatch):
    from tools import gdb2postgis_cli as cli
    settings = str(tmp_path / "gis_box_settings.json")
    monkeypatch.setattr(cli, "SETTINGS_FILE", settings)
    exe = tmp_path / "ogr2ogr.exe"
    exe.write_text("x")
    cli.save_cfg({"host": "h", "layers": ["a"]}, settings)
    inst.save_ogr2ogr(str(exe))
    cfg = cli.load_cfg(settings)
    assert cfg["host"] == "h" and cfg["layers"] == ["a"] and cfg["ogr2ogr"] == os.path.normpath(str(exe))
    assert cat.ogr2ogr_override() == os.path.normpath(str(exe))
    with pytest.raises(ValueError):
        inst.save_ogr2ogr(str(tmp_path / "missing.exe"))
