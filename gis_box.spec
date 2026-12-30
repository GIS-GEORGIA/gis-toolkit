# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — GIS_BOX (onedir).

აწყობს: pyinstaller gis_box.spec  (რეპოს ძირიდან).
lazy-ად ჩატვირთული ხელსაწყოები collect_submodules('tools')-ით ემატება.
მძიმე GIS/OCR პაკეტები collect_all-ით (კოდი + data + dll-ები)."""

import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

# collect_submodules() can only find this repository's packages (tools, v2) when they are importable. With the
# `pyinstaller` command (unlike `python -m PyInstaller`) the repository is not on sys.path, and it then silently
# returns nothing: every lazily loaded tool and V2 page would be missing from the build.
if SPECPATH not in sys.path:  # noqa: F821 - SPECPATH is defined by PyInstaller
    sys.path.insert(0, SPECPATH)  # noqa: F821

datas = [
    ("shp", "shp"),
    ("gis_box.ico", "."),
    ("gis_box.png", "."),
    ("config.example.txt", "."),
    ("map_services.txt", "."),
    ("tools/coordextract/icon.ico", "tools/coordextract"),
    # GNU LibreDWG (vendored, GPL-3.0) — DWG → DXF კონვერტერისთვის, subprocess-ით
    # გამოძახებული (tools/dwg_convert_core.py); იხ. tools/vendor/libredwg/README.md
    ("tools/vendor/libredwg", "tools/vendor/libredwg"),
    # ცარიელი Personal Geodatabase-ის სქემა-შაბლონი (ახალი ბაზა თარიღის გარეშე ჩანაწერებისთვის)
    ("tools/data/pgdb_template.mdb", "tools/data"),
    # V2 theme assets (combo-box chevrons, SVG) - loaded through the Qt search path "gisbox:" (v2/themes.py)
    ("v2/assets", "v2/assets"),
]
binaries = []
# ხელსაწყოები lazy-ად იტვირთება — ცხადად ჩავრთოთ ყველა submodule
hiddenimports = collect_submodules("tools")
assert hiddenimports, "collect_submodules('tools') found nothing - is the repository on sys.path?"
# Excel-ის ღია ფაილის დახურვა COM-ით (Shp → კოორდინატები) — pywin32
hiddenimports += ["win32com", "win32com.client", "pythoncom", "pywintypes"]
# ბაზებს შორის მონაცემთა გადატანა (.mdb) — pyodbc (C-გაფართოება) + სისტემური Access ODBC დრაივერი
hiddenimports += ["pyodbc"]

# V2 ინტერფეისი (PySide6): `GIS_BOX.exe --v2`. v2/ გვერდები importlib-ით იტვირთება → ცხადად ჩავრთოთ.
# PySide6 არასავალდებულოა — თუ დაყენებული არაა, ბილდი მაინც შედგება (კლასიკური ინტერფეისით).
import importlib.util
import os
hiddenimports += collect_submodules("v2") + ["gis_box_v2"]
if importlib.util.find_spec("PySide6") is not None:
    # QtSvg: the qsvg image-format plugin needs it to draw the SVG chevrons of the V2 themes
    hiddenimports += ["PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtSvg"]
    # PyInstaller supports ONE Qt binding per build - exclude any others present in the environment
    _qt_excludes = [
        "PyQt5", "PyQt6", "PySide2",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
        "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore",
        "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtDesigner", "PySide6.QtCharts",
        "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtSql", "PySide6.QtTest",
    ]
else:
    _qt_excludes = []

# მძიმე პაკეტები — სრული შეგროვება (data ფაილები: GDAL, proj.db, OCR მოდელები…)
for pkg in ["pyogrio", "pyproj", "shapely", "geopandas", "fiona", "rasterio",
            "openpyxl", "pandas", "cv2", "pymupdf", "fitz",
            "rapidocr_onnxruntime", "onnxruntime", "PIL",
            "psycopg", "psycopg_binary"]:           # GDB -> PostGIS (psycopg[binary] carries its own libpq)
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# The exe has no pip (Components page), so every optional package must be INSIDE the build. Say loudly which
# ones this build environment lacks (install them with: pip install -r requirements-optional.txt).
try:
    from tools import deps_catalog as _dc
    _absent = [c.pip for c in _dc.COMPONENTS if c.kind == _dc.PIP and _dc.applicable(c)
               and importlib.util.find_spec(c.module) is None]
    if _absent:
        print("=" * 78)
        print("WARNING: NOT installed in this build environment, so NOT inside the exe: " + ", ".join(_absent))
        print("=" * 78)
except Exception as _e:                                 # noqa: BLE001 - never block a build on this notice
    print("component check skipped:", _e)

a = Analysis(
    ["gis_box.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # ბილდის გასამსუბუქებლად — პაკეტები, რომლებიც GIS_BOX-ს არ სჭირდება
    # (torch/tensorflow შესაძლოა სხვა ინსტალაციიდან შემოგვხვდეს — გამოვრიცხოთ).
    excludes=[
        "tkinter.test", "pytest",
        "torch", "torchvision", "torchaudio",
        "tensorflow", "matplotlib", "IPython", "jupyter", "notebook",
    ] + _qt_excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GIS_BOX",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                 # windowed GUI (კონსოლის გარეშე)
    icon="gis_box.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="GIS_BOX",
)

# The build is not digitally signed: list the SHA-256 of every program file, so an antivirus / EDR administrator
# can allow it by hash. The hashes change with every build, so the list is written here, every time.
try:
    from tools import build_checksums as _bc
    _sums = os.path.join(DISTPATH, _bc.FILE_NAME)
    _n, _main = _bc.write(os.path.join(DISTPATH, "GIS_BOX"), _sums)
    print("SHA-256 of {} program files -> {}".format(_n, _sums))
    print("SHA-256 of the program itself: {}".format(_main))
except Exception as _e:                                 # noqa: BLE001 - the build itself is complete
    print("=" * 78)
    print("WARNING: the SHA-256 list was NOT written:", _e)
    print("=" * 78)
