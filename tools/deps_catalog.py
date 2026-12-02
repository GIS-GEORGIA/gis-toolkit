"""Catalogue of the components GIS_BOX needs, and how to detect them (no Qt, nothing is imported heavy).

kind "pip"      - a Python package; can be installed with pip when GIS_BOX runs from source
kind "system"   - something the operating system provides (Tk on Linux, the Access ODBC driver on Windows)
kind "external" - a separate program (ogr2ogr from GDAL / QGIS)

This list is also the ALLOWLIST of what the installer may ever install: nothing outside it can be requested
(tools/deps_installer.py builds its commands only from ``Component.pip``).
"""
from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import sys
from dataclasses import dataclass

PIP, SYSTEM, EXTERNAL = "pip", "system", "external"


@dataclass(frozen=True)
class Component:
    id: str
    kind: str
    desc: tuple                      # (ka, en) one-line description
    module: str = ""                 # top-level import name (pip / tkinter)
    dist: str = ""                   # distribution name for the version lookup
    pip: str = ""                    # requirement spec - must match requirements-core/optional.txt
    required: bool = False
    platforms: tuple = ()            # () = every system, else sys.platform prefixes
    tools: tuple = ()                # V2 tool ids that need it ("" = the whole program)
    apt: str = ""                    # Debian/Ubuntu package(s)
    url: str = ""                    # official download page


ACCESS_URL = "https://www.microsoft.com/en-us/download/details.aspx?id=54920"
QGIS_URL = "https://qgis.org/download/"

COMPONENTS = (
    # --- required Python packages (requirements-core.txt) ---
    Component("geopandas", PIP, ("გეომეტრიის დამუშავება", "Vector data handling"), "geopandas", "geopandas",
              "geopandas>=1.0", True),
    Component("shapely", PIP, ("გეომეტრიული ოპერაციები", "Geometry operations"), "shapely", "shapely",
              "shapely>=2.0", True),
    Component("pyproj", PIP, ("კოორდინატთა სისტემები (PROJ)", "Coordinate systems (PROJ)"), "pyproj", "pyproj",
              "pyproj>=3.6", True),
    Component("pyogrio", PIP, ("ფაილების წაკითხვა/ჩაწერა (GDAL)", "File read/write (GDAL)"), "pyogrio", "pyogrio",
              "pyogrio>=0.9", True),
    Component("pandas", PIP, ("ცხრილები", "Tables"), "pandas", "pandas", "pandas>=2.0", True),
    Component("openpyxl", PIP, ("Excel ფაილები", "Excel files"), "openpyxl", "openpyxl", "openpyxl>=3.1", True),
    # --- optional Python packages (requirements-optional.txt) ---
    Component("PySide6", PIP, ("ახალი (V2) ინტერფეისი", "The new (V2) interface"), "PySide6", "PySide6",
              "PySide6>=6.6", False),
    Component("ezdxf", PIP, ("DWG/DXF კონვერტაცია", "DWG/DXF conversion"), "ezdxf", "ezdxf", "ezdxf>=1.4", False,
              tools=("dwg_convert", "geom_collect")),
    Component("psycopg", PIP, ("PostgreSQL / PostGIS კავშირი", "PostgreSQL / PostGIS connection"), "psycopg",
              "psycopg", "psycopg[binary]>=3.1", False, tools=("gdb2pg",)),
    Component("numpy", PIP, ("რიცხვითი გამოთვლები", "Numeric arrays"), "numpy", "numpy", "numpy>=1.23", False,
              tools=("coord_extractor",)),
    Component("opencv", PIP, ("სურათების დამუშავება", "Image processing"), "cv2", "opencv-python",
              "opencv-python>=4.6", False, tools=("coord_extractor",)),
    Component("Pillow", PIP, ("სურათები", "Images"), "PIL", "Pillow", "Pillow>=9.0", False,
              tools=("coord_extractor",)),
    Component("PyMuPDF", PIP, ("PDF-ის გახსნა", "Opening PDF files"), "fitz", "PyMuPDF", "PyMuPDF>=1.23", False,
              tools=("coord_extractor",)),
    Component("rapidocr", PIP, ("OCR (ტექსტის ამოცნობა)", "OCR (text recognition)"), "rapidocr_onnxruntime",
              "rapidocr-onnxruntime", "rapidocr-onnxruntime>=1.3", False, tools=("coord_extractor",)),
    Component("pyodbc", PIP, (".mdb ბაზებთან მუშაობა", "Working with .mdb databases"), "pyodbc", "pyodbc",
              "pyodbc>=5.0", False, platforms=("win32",), tools=("db_transfer",)),
    # --- system components ---
    Component("tkinter", SYSTEM, ("კლასიკური ფანჯარა (Tk)", "The classic window (Tk)"), "tkinter", "", "", False,
              platforms=("linux",), apt="python3-tk"),
    Component("access_driver", SYSTEM, ("Microsoft Access Database Engine (64-ბიტი), .mdb-სთვის",
                                        "Microsoft Access Database Engine (64-bit), for .mdb"),
              required=False, platforms=("win32",), tools=("db_transfer",), url=ACCESS_URL),
    # --- external programs ---
    Component("ogr2ogr", EXTERNAL, ("GDAL ogr2ogr (QGIS / OSGeo4W), GDB → PostGIS-სთვის",
                                    "GDAL ogr2ogr (QGIS / OSGeo4W), for GDB → PostGIS"),
              required=False, tools=("gdb2pg",), apt="gdal-bin", url=QGIS_URL),
)

BY_ID = {c.id: c for c in COMPONENTS}


def applicable(c, platform=None):
    p = platform or sys.platform
    return not c.platforms or any(p.startswith(x) for x in c.platforms)


def pip_spec(c, platform=None, py=None):
    """The requirement to install. PySide6 6.12.0 aborts the process on Linux with Python < 3.12 (see
    requirements-optional.txt), so it is excluded there."""
    p = platform or sys.platform
    v = py or sys.version_info[:2]
    if c.id == "PySide6" and not p.startswith("win") and tuple(v) < (3, 12):
        return "PySide6>=6.6,!=6.12.0"
    return c.pip


def allowed_specs(platform=None, py=None):
    """Every requirement string the installer may pass to pip."""
    return {pip_spec(c, platform, py) for c in COMPONENTS if c.kind == PIP and applicable(c, platform)}


# ------------------------------------------------------------------------------------------- detection
def _version(c):
    mod = sys.modules.get(c.module)
    v = getattr(mod, "__version__", "") if mod is not None else ""
    if not v and c.dist:
        try:
            v = importlib.metadata.version(c.dist)
        except Exception:                                       # noqa: BLE001 - not found / no metadata (exe)
            v = ""
    return str(v or "")


def ogr2ogr_override():
    """The ogr2ogr path the user saved in the GDB -> PostGIS settings ('' if none)."""
    try:
        from tools import gdb2postgis_cli as cli
        return str(cli.load_cfg().get("ogr2ogr", "") or "")
    except Exception:                                           # noqa: BLE001
        return ""


def _detect_pip(c):
    try:
        found = importlib.util.find_spec(c.module) is not None
    except (ImportError, ValueError):
        found = False
    if not found:
        return False, "", ""
    if c.id in ("psycopg", "pyodbc"):                           # a present package can still be unusable (no libpq)
        try:
            importlib.import_module(c.module)
        except Exception as e:                                  # noqa: BLE001
            return False, "", "{}: {}".format(type(e).__name__, e)
    return True, _version(c), ""


def detect(c):
    """-> dict(id, ok, version, detail). Cheap: no heavy module is imported (cv2 / onnx / Qt stay untouched)."""
    if c.id == "access_driver":
        try:
            import pyodbc
            drivers = [d for d in pyodbc.drivers() if "access" in d.lower()]
        except Exception:                                       # noqa: BLE001 - no pyodbc -> cannot tell
            drivers = []
        return {"id": c.id, "ok": bool(drivers), "version": "", "detail": drivers[0] if drivers else ""}
    if c.id == "ogr2ogr":
        try:
            from tools import gdb2postgis_core as core
            path = core.find_tool("ogr2ogr", ogr2ogr_override() or None)
        except Exception:                                       # noqa: BLE001
            path = None
        return {"id": c.id, "ok": bool(path), "version": "", "detail": path or ""}
    ok, ver, detail = _detect_pip(c)
    return {"id": c.id, "ok": ok, "version": ver, "detail": detail}


def detect_all(platform=None):
    importlib.invalidate_caches()                               # see packages installed a moment ago
    return [dict(detect(c), component=c) for c in COMPONENTS if applicable(c, platform)]


def missing_for_tool(tool_id, results=None):
    """Components a V2 tool needs that are not available (for the 'X is missing' banner)."""
    results = results if results is not None else detect_all()
    return [r["component"] for r in results if not r["ok"] and tool_id in r["component"].tools]
