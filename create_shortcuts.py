#!/usr/bin/env python3
"""Create the "GIS_BOX 2.0" shortcut for the current system (stdlib only, no admin / sudo needed).

    python create_shortcuts.py                 # Desktop (+ repo folder on Windows, app menu on Linux)
    python create_shortcuts.py --no-desktop    # do not touch the Desktop
    python create_shortcuts.py --desktop DIR   # put the Desktop shortcut into DIR (tests / special setups)

Windows : GIS_BOX 2.0.lnk   -> dist\\GIS_BOX\\GIS_BOX.exe --v2   (or, without a build, pythonw gis_box_v2.py)
Linux   : GIS_BOX 2.0.desktop -> GIS_BOX_V2.sh  (uses .venv if install_linux.sh made one)
Existing shortcuts are replaced (they only point to this folder); nothing else is changed.
"""
import argparse
import base64
import os
import posixpath
import shutil
import stat
import subprocess
import sys

NAME = "GIS_BOX 2.0"
COMMENT = "GIS_BOX 2.0 - GIS tools"
ROOT = os.path.dirname(os.path.abspath(__file__))


# ------------------------------------------------------------------------------------------- Windows
def windows_target(root):
    """(target, arguments, icon) of the Windows shortcut: the built exe if there is one, else pythonw."""
    exe = os.path.join(root, "dist", "GIS_BOX", "GIS_BOX.exe")
    if os.path.isfile(exe):
        return exe, "--v2", exe + ",0"
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    target = pyw if os.path.isfile(pyw) else sys.executable
    return target, '"{}"'.format(os.path.join(root, "gis_box_v2.py")), os.path.join(root, "gis_box.ico")


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def write_lnk(path, target, arguments, workdir, icon, description=COMMENT):
    """Create a .lnk through the Windows scripting host (PowerShell, no extra packages)."""
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut({p}); "
        "$s.TargetPath = {t}; $s.Arguments = {a}; $s.WorkingDirectory = {w}; "
        "$s.IconLocation = {i}; $s.Description = {d}; $s.Save()"
    ).format(p=_ps_quote(path), t=_ps_quote(target), a=_ps_quote(arguments), w=_ps_quote(workdir),
             i=_ps_quote(icon), d=_ps_quote(description))
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-EncodedCommand", enc], check=True, capture_output=True)


def windows_desktop():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "[Environment]::GetFolderPath('Desktop')"], capture_output=True, text=True)
    p = (out.stdout or "").strip()
    return p if p and os.path.isdir(p) else os.path.join(os.path.expanduser("~"), "Desktop")


def create_windows(root, desktop_dir):
    target, args, icon = windows_target(root)
    workdir = os.path.dirname(target) if target.lower().endswith("gis_box.exe") else root
    made = []
    for folder, fname in ((root, "GIS_BOX_V2.lnk"), (desktop_dir, NAME + ".lnk")):
        if not folder:
            continue
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, fname)
        write_lnk(path, target, args, workdir, icon)
        made.append(path)
    return made


# --------------------------------------------------------------------------------------------- Linux
def _quote_exec(path):
    """Quote a path for the Exec= key of a .desktop file (spaces, quotes, $, backticks, backslashes)."""
    esc = path.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return '"{}"'.format(esc)


def desktop_entry(root):
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=" + NAME,
        "Comment=" + COMMENT,
        "Exec=" + _quote_exec(posixpath.join(root, "GIS_BOX_V2.sh")),
        "Path=" + root,
        "Icon=" + posixpath.join(root, "gis_box.png"),
        "Terminal=false",
        "Categories=Utility;Science;Geoscience;",
        "StartupWMClass=GIS_BOX",
        "",
    ])


def linux_desktop():
    try:
        out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True).stdout.strip()
        if out and os.path.isdir(out):
            return out
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def create_linux(root, desktop_dir):
    launcher = os.path.join(root, "GIS_BOX_V2.sh")
    if os.path.isfile(launcher):                                   # a git checkout can lose the exec bit
        os.chmod(launcher, os.stat(launcher).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    apps = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"),
                        "applications")
    made = []
    for folder, fname in ((desktop_dir, NAME + ".desktop"), (apps, "gis-box-2.desktop")):
        if not folder:
            continue
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, fname)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(desktop_entry(root))
        os.chmod(path, 0o755)
        if folder == desktop_dir and shutil.which("gio"):          # GNOME: "Allow launching" without a click
            subprocess.run(["gio", "set", path, "metadata::trusted", "true"], capture_output=True)
        made.append(path)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", apps], capture_output=True)
    return made


# ---------------------------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Create the GIS_BOX 2.0 shortcut for this system.")
    ap.add_argument("--no-desktop", action="store_true", help="do not create a Desktop shortcut")
    ap.add_argument("--desktop", help="Desktop folder to use (default: the user's Desktop)")
    args = ap.parse_args(argv)
    if sys.platform == "win32":
        desk = None if args.no_desktop else (args.desktop or windows_desktop())
        made = create_windows(ROOT, desk)
    elif sys.platform.startswith("linux"):
        desk = None if args.no_desktop else (args.desktop or linux_desktop())
        made = create_linux(ROOT, desk)
    else:
        print("This script creates shortcuts on Windows and Linux only (macOS: use GIS_BOX_V2.sh).", file=sys.stderr)
        return 2
    for p in made:
        print("created:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
