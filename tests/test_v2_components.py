# -*- coding: utf-8 -*-
"""V2 Components page: missing-module list, install flow (pip is faked), banners on tool pages."""
import importlib.util
import time

import pytest

from tools import deps_catalog as cat
from tools import deps_installer as inst

needs_qt = pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed")
pytestmark = needs_qt


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp, tmp_path):
    from v2.main_window import MainWindow
    from v2.settings import Settings
    w = MainWindow(Settings(str(tmp_path / "s.json")))
    yield w
    w.task = None
    w.close()


def wait_for(cond, timeout=15):
    from PySide6.QtCore import QCoreApplication
    t0 = time.time()
    while not cond() and time.time() - t0 < timeout:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return cond()


def fake_results(missing=("psycopg", "ogr2ogr", "tkinter"), platform="linux"):
    return [{"id": c.id, "ok": c.id not in missing, "version": "1.0" if c.id not in missing else "",
             "detail": "", "component": c} for c in cat.COMPONENTS if cat.applicable(c, platform)]


def env(**kw):
    base = dict(frozen=False, in_venv=True, externally_managed=False, pip_ok=True, platform="linux",
                python="/usr/bin/python3", app_dir="/opt/gisbox")
    base.update(kw)
    return inst.Env(**base)


@pytest.fixture
def state(monkeypatch):
    """Mutable fake detection result + a record of what the page asked / showed."""
    st = {"missing": {"psycopg", "ogr2ogr", "tkinter"}, "answers": [], "asks": [], "infos": [], "warns": [],
          "urls": [], "copied": [], "ran": []}
    monkeypatch.setattr(cat, "detect_all", lambda platform=None: fake_results(st["missing"]))
    return st


def make_page(win, state, **envkw):
    win.show_tool("components")
    p = win.pages["components"].native
    p.env = env(**envkw)
    p._confirm = lambda t: state["asks"].append(t) or (state["answers"].pop(0) if state["answers"] else True)
    p._info = state["infos"].append
    p._warn = state["warns"].append
    p._open_url = state["urls"].append
    p._copy = state["copied"].append
    p.refresh()
    return p


def fake_run(state, lines=("Collecting psycopg", "Successfully installed psycopg"), exc=None, on_ok=None):
    def run(plan, log, cancelled):
        state["ran"].append(plan)
        for ln in lines:
            log(ln)
        if exc:
            raise exc
        if on_ok:
            on_ok()
        return len(plan.steps)
    return run


def test_page_lists_components_with_status_and_tools(win, state):
    p = make_page(win, state)
    assert p.table.rowCount() == len(fake_results())
    rows = {p.table.item(r, 0).text(): r for r in range(p.table.rowCount())}
    assert p.table.item(rows["psycopg"], 1).text() == p._t("cp_missing")
    assert p.table.item(rows["geopandas"], 1).text() == p._t("cp_ok")
    assert "GDB → PostGIS" in p.table.item(rows["psycopg"], 3).text() or "PostGIS" in p.table.item(rows["psycopg"], 3).text()
    assert ("psycopg", "install") in p.buttons and ("geopandas", "install") not in p.buttons
    assert ("ogr2ogr", "find") in p.buttons and ("ogr2ogr", "download") in p.buttons and ("ogr2ogr", "copy") in p.buttons
    assert ("tkinter", "copy") in p.buttons


def test_install_confirms_with_the_exact_command_runs_and_rechecks(win, state, monkeypatch):
    p = make_page(win, state)
    monkeypatch.setattr(inst, "run_plan", fake_run(state, on_ok=lambda: state["missing"].discard("psycopg")))
    p.buttons[("psycopg", "install")].click()
    assert len(state["asks"]) == 1
    ask = state["asks"][0]
    assert "psycopg[binary]>=3.1" in ask and "--only-binary" in ask and "pip install" in ask
    assert wait_for(lambda: win.task is None and state["infos"])
    assert "psycopg" in state["infos"][-1]
    assert "Successfully installed psycopg" in p.log.toPlainText()
    assert ("psycopg", "install") not in p.buttons                       # re-checked: now present
    assert state["ran"][0].mode == "pip" and state["ran"][0].ids == ["psycopg"]


def test_declining_runs_nothing(win, state, monkeypatch):
    p = make_page(win, state)
    monkeypatch.setattr(inst, "run_plan", fake_run(state))
    state["answers"] = [False]
    assert p.install(["psycopg"]) is None
    assert state["ran"] == [] and win.task is None


def test_install_all_missing_only_takes_catalogue_pip_components(win, state, monkeypatch):
    p = make_page(win, state)
    assert p.missing_pip_ids() == ["psycopg"]                            # ogr2ogr / tkinter are not pip
    monkeypatch.setattr(inst, "run_plan", fake_run(state))
    p.btn_all.click()
    assert wait_for(lambda: win.task is None and state["ran"])
    assert state["ran"][0].ids == ["psycopg"]
    state["missing"].clear()
    p.refresh()
    assert not p.btn_all.isEnabled()                                     # nothing left to install
    assert p.install_missing() is None and state["infos"][-1] == p._t("cp_nothing")


def test_exe_has_no_pip_nothing_is_installed(win, state, monkeypatch):
    p = make_page(win, state, frozen=True, in_venv=False)
    monkeypatch.setattr(inst, "run_plan", fake_run(state))
    assert ("psycopg", "install") not in p.buttons                       # a hint instead of a button
    assert p.install(["psycopg"]) is None
    assert state["infos"][-1] == p._t("cp_bundled_info") and state["ran"] == [] and state["asks"] == []


def test_externally_managed_python_explains_the_own_venv(win, state, monkeypatch):
    p = make_page(win, state, in_venv=False, externally_managed=True)
    monkeypatch.setattr(inst, "run_plan", fake_run(state))
    p.install(["psycopg"])
    ask = state["asks"][0]
    assert "PEP 668" in ask and ".venv" in ask and "sudo" not in ask.replace("without sudo", "")
    assert wait_for(lambda: win.task is None and state["infos"])
    assert state["ran"][0].mode == "venv" and "GIS_BOX_V2.sh" in state["infos"][-1]


def test_failure_is_shown_in_the_log_and_the_page_recovers(win, state, monkeypatch):
    p = make_page(win, state)
    monkeypatch.setattr(inst, "run_plan", fake_run(state, lines=("ERROR: No matching distribution",),
                                                   exc=inst.InstallError("step 1/1 failed (exit code 1).")))
    p.install(["psycopg"])
    assert wait_for(lambda: win.task is None)
    assert "No matching distribution" in p.log.toPlainText() and "exit code 1" in p.log.toPlainText()
    assert p.btn_all.isEnabled() and ("psycopg", "install") in p.buttons


def test_cancel_is_reported_as_cancelled_not_as_an_error(win, state, monkeypatch):
    p = make_page(win, state)
    monkeypatch.setattr(inst, "run_plan", fake_run(state, exc=inst.InstallCancelled()))
    p.install(["psycopg"])
    assert wait_for(lambda: win.task is None)
    assert p._t("cp_cancelled") in p.log.toPlainText() and state["infos"] == []


def test_a_component_outside_the_catalogue_is_refused(win, state, monkeypatch):
    p = make_page(win, state)
    monkeypatch.setattr(inst, "run_plan", fake_run(state))
    assert p.install(["requests; rm -rf /"]) is None
    assert state["warns"] and state["ran"] == [] and state["asks"] == []


def test_find_ogr2ogr_saves_the_found_path_after_confirmation(win, state, monkeypatch):
    p = make_page(win, state)
    saved = []
    monkeypatch.setattr(inst, "find_ogr2ogr", lambda: "/opt/qgis/bin/ogr2ogr")
    monkeypatch.setattr(inst, "save_ogr2ogr", saved.append)
    state["answers"] = [False]
    assert p.find_ogr2ogr() is False and saved == []                     # declined: nothing saved
    state["answers"] = [True]
    assert p.find_ogr2ogr() is True and saved == ["/opt/qgis/bin/ogr2ogr"]


def test_find_ogr2ogr_falls_back_to_picking_a_file(win, state, monkeypatch):
    p = make_page(win, state)
    saved = []
    monkeypatch.setattr(inst, "find_ogr2ogr", lambda: "")
    monkeypatch.setattr(inst, "save_ogr2ogr", saved.append)
    p._pick_file = lambda: "/x/ogr2ogr"
    assert p.find_ogr2ogr() is True and saved == ["/x/ogr2ogr"] and state["infos"][0] == p._t("cp_ogr_pick")
    p._pick_file = lambda: ""
    assert p.find_ogr2ogr() is False


def test_download_page_and_apt_command_are_only_opened_or_copied(win, state):
    p = make_page(win, state)
    p.buttons[("ogr2ogr", "download")].click()
    assert state["urls"] == [cat.QGIS_URL]
    p.buttons[("ogr2ogr", "copy")].click()
    assert state["copied"] == ["sudo apt install gdal-bin"]
    p.buttons[("tkinter", "copy")].click()
    assert state["copied"][-1] == "sudo apt install python3-tk"


def test_banner_on_a_tool_page_names_the_missing_component_and_opens_the_page(win, state):
    win.show_tool("gdb2pg")
    box = win._banners["gdb2pg"]
    assert not box.isHidden() and "psycopg" in box.label.text() and "ogr2ogr" in box.label.text()
    win.show_tool("rename")
    assert win._banners["rename"].isHidden()                             # nothing missing for this tool
    win.show_tool("components")
    assert "components" not in win._banners
    state["missing"].clear()
    win.refresh_banners()
    assert box.isHidden()


def test_environment_check_menu_opens_the_components_page(win, state):
    win.show_env_check()
    assert win.current == "components" and win.pages["components"].native is not None
