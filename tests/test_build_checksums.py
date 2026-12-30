# -*- coding: utf-8 -*-
"""The SHA-256 list written after every build (antivirus / EDR allow-listing of the unsigned program)."""
import hashlib
import os

from tools import build_checksums as bc


def _build(tmp_path):
    d = tmp_path / "GIS_BOX"
    (d / "_internal" / "pkg").mkdir(parents=True)
    (d / "GIS_BOX.exe").write_bytes(b"MZ main program")
    (d / "_internal" / "a.dll").write_bytes(b"MZ library")
    (d / "_internal" / "pkg" / "ბიბლიოთეკა.so.1").write_bytes(b"\x7fELF shared")
    (d / "_internal" / "data.txt").write_text("not a program")
    (d / "_internal" / "empty").write_bytes(b"")
    return d


def test_lists_only_program_files_with_correct_hashes_main_program_first(tmp_path):
    d = _build(tmp_path)
    out = tmp_path / bc.FILE_NAME
    count, main = bc.write(str(d), str(out))
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw        # `sha256sum -c` can read it
    lines = [ln.split("  ", 1) for ln in raw.decode("utf-8").splitlines()]
    assert [p for _h, p in lines] == ["GIS_BOX.exe", "_internal/a.dll", "_internal/pkg/ბიბლიოთეკა.so.1"]
    for digest, rel in lines:
        assert digest == hashlib.sha256((d / rel).read_bytes()).hexdigest()
    assert count == 3 and main == lines[0][0]


def test_a_list_from_an_earlier_build_is_replaced(tmp_path):
    d = _build(tmp_path)
    out = tmp_path / bc.FILE_NAME
    out.write_text("old hashes")
    bc.write(str(d), str(out))
    (d / "GIS_BOX.exe").write_bytes(b"MZ rebuilt")
    _count, main = bc.write(str(d), str(out))
    assert main == hashlib.sha256(b"MZ rebuilt").hexdigest() and "old" not in out.read_text(encoding="utf-8")


def test_the_build_spec_writes_the_list():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = open(os.path.join(root, "gis_box.spec"), encoding="utf-8").read()
    assert spec.index("build_checksums") > spec.index("coll = COLLECT(")     # after the files exist
