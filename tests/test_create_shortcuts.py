# -*- coding: utf-8 -*-
"""create_shortcuts.py: the Linux .desktop text (any OS) and the real Windows .lnk (Windows only)."""
import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("create_shortcuts", os.path.join(ROOT, "create_shortcuts.py"))
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


def test_desktop_entry_quotes_paths_with_spaces_and_points_to_the_v2_launcher():
    root = "/home/u/my apps/GIS $BOX"
    txt = cs.desktop_entry(root)
    lines = dict(l.split("=", 1) for l in txt.splitlines() if "=" in l)
    assert lines["Exec"] == '"/home/u/my apps/GIS \\$BOX/GIS_BOX_V2.sh"'     # spaces quoted, $ escaped
    assert lines["Icon"] == "/home/u/my apps/GIS $BOX/gis_box.png" and lines["Path"] == root
    assert lines["Name"] == "GIS_BOX 2.0" and lines["Terminal"] == "false" and txt.startswith("[Desktop Entry]")


def test_repo_desktop_file_is_location_independent():
    txt = open(os.path.join(ROOT, "GIS_BOX_V2.desktop"), encoding="utf-8").read()
    assert "GIS_BOX_V2.sh" in txt and "%k" in txt and "/PATH/TO" not in txt
    for line in txt.splitlines():
        assert not (line.startswith(("Exec=", "Icon=", "Path=")) and "/home/" in line)   # no machine-specific path


def test_launchers_and_icons_exist():
    for f in ("GIS_BOX_V2.sh", "GIS_BOX_V2.bat", "gis_box.png", "gis_box.ico", "gis_box_v2.py"):
        assert os.path.isfile(os.path.join(ROOT, f)), f


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcut")
def test_windows_lnk_is_created_and_points_to_the_v2_launcher(tmp_path, monkeypatch):
    import subprocess
    made = cs.create_windows(ROOT, str(tmp_path))
    desk = str(tmp_path / "GIS_BOX 2.0.lnk")
    assert desk in made and os.path.isfile(desk)
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{}'); $s.TargetPath; $s.Arguments; $s.WorkingDirectory"
         .format(desk)], capture_output=True, text=True).stdout.splitlines()
    target, args, wd = out[0], out[1], out[2]
    exe = os.path.join(ROOT, "dist", "GIS_BOX", "GIS_BOX.exe")
    if os.path.isfile(exe):
        assert os.path.normcase(target) == os.path.normcase(exe) and args == "--v2"
    else:
        assert target.lower().endswith(("pythonw.exe", "python.exe")) and "gis_box_v2.py" in args
    os.remove(os.path.join(ROOT, "GIS_BOX_V2.lnk"))          # created next to the repo files too: gitignored, remove


def test_ps_quote_doubles_single_quotes():
    assert cs._ps_quote("O'Brien") == "'O''Brien'"
