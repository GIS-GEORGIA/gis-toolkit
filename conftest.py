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

import pytest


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
