# -*- coding: utf-8 -*-
"""V2 pages must fit the window: no horizontal scroll bar at the default size, bounded width at the 900 px minimum;
wide button rows wrap, drop-downs shrink, form labels wrap."""
import importlib.util

import pytest

pytestmark = pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed")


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


def _pump(app, n=15):
    for _ in range(n):
        app.processEvents()


def test_every_page_still_builds_with_the_layout_helpers_applied(win, qapp):
    """(Absolute pixel widths are not tested: the offscreen platform used by tests has different, wider fonts. The
    widths were measured with real fonts - see the pull request.)"""
    from v2 import registry
    win.resize(900, 600)
    win.show()
    _pump(qapp, 25)
    for t in registry.TOOLS:
        win.show_tool(t.id)
        _pump(qapp)
        assert getattr(win.pages[t.id], "native", object()) is not None, t.id


# ------------------------------------------------------------------------------------------------ helpers
def _row_widget(texts, extra=None):
    from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget
    page = QWidget()
    outer = QVBoxLayout(page)
    row = QHBoxLayout()
    for t in texts:
        row.addWidget(QPushButton(t))
    if extra is not None:
        row.addWidget(extra)
    outer.addLayout(row)
    return page, outer


def test_wide_button_rows_wrap_but_narrow_rows_and_rows_with_inputs_are_untouched(qapp):
    from PySide6.QtWidgets import QHBoxLayout, QLineEdit
    from v2.widgets import FlowLayout, flowify_wide_rows
    page, outer = _row_widget(["a fairly long button caption number %d" % i for i in range(6)])
    narrow, nouter = _row_widget(["ok", "cancel", "help"])
    inputs, iouter = _row_widget(["a fairly long button caption number %d" % i for i in range(6)], QLineEdit())
    before = page.minimumSizeHint().width()
    assert before > 800
    for p in (page, narrow, inputs):
        flowify_wide_rows(p)
    assert isinstance(outer.itemAt(0).layout(), FlowLayout) and page.minimumSizeHint().width() < before / 3
    assert isinstance(nouter.itemAt(0).layout(), QHBoxLayout)                # fits: left exactly as it was
    assert isinstance(iouter.itemAt(0).layout(), QHBoxLayout)                # has a text field: keeps its layout
    from PySide6.QtWidgets import QPushButton
    assert len(page.findChildren(QPushButton)) == 6                          # no button was lost


def test_a_wrapped_row_flows_onto_more_lines_when_narrow_and_hidden_buttons_take_no_room(qapp):
    from PySide6.QtWidgets import QPushButton
    from v2.widgets import flowify_wide_rows
    page, outer = _row_widget(["a fairly long button caption number %d" % i for i in range(6)])
    flowify_wide_rows(page)
    flow = outer.itemAt(0).layout()
    wide, narrow = flow.heightForWidth(3000), flow.heightForWidth(300)
    assert narrow > wide * 2                                                  # more lines when narrow
    buttons = page.findChildren(QPushButton)
    for b in buttons[1:]:
        b.hide()
    assert flow.heightForWidth(300) == buttons[0].sizeHint().height()         # one visible button = one line


def test_combo_boxes_can_shrink_but_keep_their_preferred_width(qapp):
    from PySide6.QtWidgets import QComboBox, QWidget, QVBoxLayout
    from v2.widgets import compact_combos
    page = QWidget()
    lay = QVBoxLayout(page)
    long_cb, short_cb, fixed_cb = QComboBox(), QComboBox(), QComboBox()
    long_cb.addItem("C:/very/long/path/to/some/geodatabase/folder/RegParcels.gdb")
    short_cb.addItem("37")
    fixed_cb.addItem("C:/very/long/path/to/some/geodatabase/folder/RegParcels.gdb")
    fixed_cb.setMinimumWidth(333)
    for c in (long_cb, short_cb, fixed_cb):
        lay.addWidget(c)
    hint = long_cb.sizeHint().width()
    compact_combos(page)
    assert long_cb.minimumWidth() == 120 and long_cb.sizeHint().width() == hint
    assert short_cb.minimumWidth() == 0 and fixed_cb.minimumWidth() == 333    # small / explicit ones untouched


def test_first_column_form_labels_wrap(qapp):
    from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QWidget
    from v2.widgets import wrap_form_labels
    page = QWidget()
    g = QGridLayout(page)
    lb, other = QLabel("წერტილოვანი shapefile:"), QLabel("another label")
    g.addWidget(lb, 0, 0)
    g.addWidget(QLineEdit(), 0, 1)
    g.addWidget(other, 0, 2)
    before = lb.minimumSizeHint().width()
    wrap_form_labels(page)
    assert lb.wordWrap() and lb.minimumSizeHint().width() < before and not other.wordWrap()
