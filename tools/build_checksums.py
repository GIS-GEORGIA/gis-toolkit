"""SHA-256 list of every program file of a build (stdlib only).

The builds are not digitally signed, so an antivirus / EDR may treat them as suspicious; its administrator can
allow them by hash. ``gis_box.spec`` writes ``SHA256SUMS_GIS_BOX.txt`` next to the build folder after every
build (the hashes change with every build). Format: ``sha256sum``'s "<hash>  <path>", check on Linux with
``cd dist/GIS_BOX && sha256sum -c ../SHA256SUMS_GIS_BOX.txt``.
"""
from __future__ import annotations

import hashlib
import os

FILE_NAME = "SHA256SUMS_GIS_BOX.txt"
_MAGIC = (b"MZ", b"\x7fELF")                  # Windows exe / dll / pyd, Linux program / shared library
_MAIN = ("GIS_BOX.exe", "GIS_BOX")


def is_program_file(path):
    """By content, not extension: Linux programs have none and libraries end in ``.so.1.2``."""
    with open(path, "rb") as fh:
        return fh.read(4).startswith(_MAGIC)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def program_files(build_dir):
    """Relative paths ("/" separated) of the program files, the main program first."""
    out = []
    for root, _dirs, files in os.walk(build_dir):
        for name in files:
            path = os.path.join(root, name)
            if not os.path.islink(path) and is_program_file(path):
                out.append(os.path.relpath(path, build_dir).replace(os.sep, "/"))
    return sorted(out, key=lambda rel: (rel not in _MAIN, rel.lower(), rel))


def write(build_dir, out_path):
    """Write the list to ``out_path``; -> (number of files, hash of the main program or None). A list left by an
    earlier build is removed first, so a stale one never survives a failed run."""
    if os.path.exists(out_path):
        os.remove(out_path)
    files = program_files(build_dir)
    sums = [(sha256_of(os.path.join(build_dir, rel)), rel) for rel in files]
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines("{}  {}\n".format(digest, rel) for digest, rel in sums)
    main = sums[0][0] if sums and sums[0][1] in _MAIN else None
    return len(sums), main
