"""Install missing Python components with pip - only when GIS_BOX runs from source (no Qt).

Safety rules (enforced here, not only in the UI):
* only requirements from ``deps_catalog`` can be installed (``plan`` takes component ids, never free text);
* never administrator rights / sudo, never ``--break-system-packages``;
* wheels only (``--only-binary :all:``): no ``setup.py`` / build script of a package is ever executed;
* ``install_plan`` only builds commands - the caller shows them and asks the user before ``run_plan``;
* a PyInstaller exe has no pip: nothing is installed there (the packages ship inside the build).
"""
from __future__ import annotations

import importlib.util
import os
import shlex
import subprocess
import sys
import sysconfig
from dataclasses import dataclass, field

from tools import deps_catalog as cat

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass(frozen=True)
class Env:
    frozen: bool
    in_venv: bool
    externally_managed: bool
    pip_ok: bool
    platform: str
    python: str
    app_dir: str

    @property
    def venv_dir(self):
        return os.path.join(self.app_dir, ".venv")

    @property
    def venv_python(self):
        return os.path.join(self.venv_dir, "Scripts" if self.platform.startswith("win") else "bin",
                            "python.exe" if self.platform.startswith("win") else "python")


def environment():
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    stdlib = sysconfig.get_path("stdlib") or ""
    return Env(frozen=bool(getattr(sys, "frozen", False)), in_venv=in_venv,
               externally_managed=(not in_venv and os.path.isfile(os.path.join(stdlib, "EXTERNALLY-MANAGED"))),
               pip_ok=importlib.util.find_spec("pip") is not None, platform=sys.platform,
               python=sys.executable, app_dir=APP_DIR)


@dataclass
class InstallPlan:
    mode: str                                   # pip | pip_user | venv | bundled | blocked | nothing
    ids: list = field(default_factory=list)
    steps: list = field(default_factory=list)   # [[argv...], ...]
    reason: str = ""                            # blocked: no_pip | no_python
    target: str = ""                            # where the packages go (shown to the user)

    def commands(self):
        return [display_command(s) for s in self.steps]


def display_command(argv):
    return subprocess.list2cmdline(argv) if sys.platform == "win32" else shlex.join(argv)


def _specs(ids, env):
    out = []
    for i in ids:
        c = cat.BY_ID.get(i)
        if c is None or c.kind != cat.PIP or not cat.applicable(c, env.platform):
            raise ValueError("not an installable component: {!r}".format(i))     # nothing outside the catalogue
        s = cat.pip_spec(c, env.platform)
        if s not in out:
            out.append(s)
    return out


def _pip_cmd(python, specs, user=False):
    cmd = [python, "-m", "pip", "install", "--only-binary", ":all:", "--disable-pip-version-check", "--no-input"]
    if user:
        cmd.append("--user")
    return cmd + list(specs)


def install_plan(ids, env=None):
    env = env or environment()
    ids = list(dict.fromkeys(ids))
    if not ids:
        return InstallPlan("nothing")
    specs = _specs(ids, env)                                    # validates against the catalogue first
    if env.frozen:
        return InstallPlan("bundled", ids)
    if env.in_venv:
        if not env.pip_ok:
            return InstallPlan("blocked", ids, reason="no_pip")
        return InstallPlan("pip", ids, [_pip_cmd(env.python, specs)], target=sys.prefix)
    if env.externally_managed:                                  # Debian 12 / Ubuntu 23.04+: system pip is refused
        core = [c.id for c in cat.COMPONENTS if c.kind == cat.PIP and (c.required or c.id == "PySide6")
                and cat.applicable(c, env.platform)]
        all_specs = _specs(list(dict.fromkeys(core + ids)), env)
        steps = []
        if not os.path.isfile(env.venv_python):
            steps.append([env.python, "-m", "venv", env.venv_dir])
        steps.append(_pip_cmd(env.venv_python, all_specs))
        return InstallPlan("venv", ids, steps, target=env.venv_dir)
    if not env.pip_ok:
        return InstallPlan("blocked", ids, reason="no_pip")
    return InstallPlan("pip_user", ids, [_pip_cmd(env.python, specs, user=True)], target="user site-packages")


def apt_command(ids, env=None):
    """Debian/Ubuntu command to COPY (shown, never run by GIS_BOX)."""
    pk = []
    for i in ids:
        c = cat.BY_ID.get(i)
        if c and c.apt and c.apt not in pk:
            pk.append(c.apt)
    return "sudo apt install " + " ".join(pk) if pk else ""


# ------------------------------------------------------------------------------------------------- run
class InstallError(Exception):
    pass


class InstallCancelled(Exception):
    pass


def run_plan(plan, log=lambda s: None, cancelled=lambda: False, popen=subprocess.Popen):
    """Run the steps one after another, streaming the output to ``log``. Raises InstallError (non-zero exit)
    or InstallCancelled (the process is terminated). Returns the number of steps run."""
    if plan.mode not in ("pip", "pip_user", "venv"):
        raise InstallError("nothing to run (mode {})".format(plan.mode))
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1", PYTHONUTF8="1")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    for n, argv in enumerate(plan.steps, 1):
        log("$ " + display_command(argv))
        try:
            p = popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                      errors="replace", env=env, creationflags=flags, cwd=APP_DIR)
        except OSError as e:
            raise InstallError("{}: {}".format(type(e).__name__, e))
        tail = []
        for line in p.stdout:
            line = line.rstrip()
            if line:
                log(line)
                tail = (tail + [line])[-6:]
            if cancelled():
                p.terminate()
                try:
                    p.wait(timeout=10)
                except Exception:                               # noqa: BLE001
                    p.kill()
                raise InstallCancelled()
        code = p.wait()
        if code != 0:
            raise InstallError("step {}/{} failed (exit code {}).\n{}".format(n, len(plan.steps), code,
                                                                              "\n".join(tail)))
    return len(plan.steps)


# ------------------------------------------------------------------------------------------- ogr2ogr
def find_ogr2ogr():
    """Auto-detect ogr2ogr (PATH, QGIS, OSGeo4W) ignoring the saved path. '' if none."""
    from tools import gdb2postgis_core as core
    return core.find_tool("ogr2ogr") or ""


def save_ogr2ogr(path):
    """Remember the ogr2ogr path in the GDB -> PostGIS settings (same key the tool reads)."""
    from tools import gdb2postgis_cli as cli
    if not os.path.isfile(path):
        raise ValueError("not a file: {}".format(path))
    cfg = cli.load_cfg()
    cfg["ogr2ogr"] = os.path.normpath(path)
    cli.save_cfg(cfg)
