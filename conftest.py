# pytest — რეპოს ძირი sys.path-ზე, რომ `tools.*` იმპორტირებადი იყოს.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Qt must be loaded BEFORE geopandas/shapely/pyogrio (the other order crashes with an access
# violation on Windows). Importing it first here keeps the whole test session safe.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    import PySide6.QtCore  # noqa: F401
except ImportError:
    pass

import gc

import pytest

# --- Tk garbage must be collected on the MAIN thread --------------------------------------------------------
# A closed tkinter window leaves Variable / Image objects in reference cycles. When the cyclic garbage collector
# runs in a worker thread (tests that start threads: the logging manager, V2 background tasks), their __del__ calls
# into Tcl from that thread, and Tcl then waits for the main thread, which is blocked in join(): a deadlock, or
# minutes of stall. Seen as a 100+ s `test_logging_manager.py::test_thread_safety` (normally 1.5 s) with
# `tkinter/__init__.py __del__` on the worker's stack, and as hosted CI jobs that hung. So: count the Tk roots a
# test creates and collect their garbage right after that test, on the main thread.
_TK_CREATED = {"n": 0}


def _count_tk_roots():
    try:
        import tkinter
    except ImportError:
        return
    if getattr(tkinter.Tk.__init__, "_gb_counting", False):
        return
    original = tkinter.Tk.__init__

    def counting_init(self, *a, **k):
        _TK_CREATED["n"] += 1
        return original(self, *a, **k)
    counting_init._gb_counting = True
    tkinter.Tk.__init__ = counting_init


_count_tk_roots()


@pytest.fixture(autouse=True)
def _collect_tk_garbage_on_the_main_thread():
    yield
    if _TK_CREATED["n"]:
        _TK_CREATED["n"] = 0
        gc.collect()


@pytest.fixture(autouse=True)
def _isolated_log_dir(tmp_path_factory, monkeypatch):
    """Tests must never write to the user's real GIS_BOX log folder / history."""
    from tools import logging_manager as lm
    d = tmp_path_factory.mktemp("gisbox_logs")
    monkeypatch.setenv("GIS_BOX_LOG_DIR", str(d))
    lm.set_manager(None)
    yield
    lm.set_manager(None)


def pytest_sessionfinish(session, exitstatus):
    """Clear the clipboard before the interpreter shuts down - and do NOTHING else.

    With the Qt `offscreen` platform (tests / CI) a clipboard that still holds data set by a test
    (QMimeData / an image) crashes the process during shutdown - access violation on Windows,
    segmentation fault on Linux - AFTER all tests passed, so CI reported a failure.

    Do not pump the event loop here (processEvents / sendPostedEvents / deleteLater of leftover windows):
    that fires the timers of windows the tests left behind, and one of them can open a modal dialog that
    nobody can answer. Hosted CI jobs hung that way - every test had passed (progress at 100 %), the summary
    line never appeared, and the job ran until it was cancelled (PR 9, PR 12, main d65a32f)."""
    import faulthandler
    faulthandler.dump_traceback_later(120, exit=False)       # if the cleanup ever hangs again: show where
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.clipboard().clear()
    except ImportError:
        pass
    finally:
        faulthandler.cancel_dump_traceback_later()


@pytest.fixture(autouse=True)
def _isolated_v2_dir(tmp_path_factory, monkeypatch):
    """V2 settings/updates/backups must never touch the real per-user folder in tests."""
    monkeypatch.setenv("GIS_BOX_V2_DIR", str(tmp_path_factory.mktemp("gisbox_v2")))
