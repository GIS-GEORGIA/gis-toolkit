"""Components page: what GIS_BOX is missing, which tool needs it, and a button to fix it.

* Python packages: "Install" (pip, only from the catalogue, after the user's confirmation, no admin rights) when
  GIS_BOX runs from source; the packaged exe has no pip - there the packages ship inside the build.
* System / external parts (Tk, Access driver, ogr2ogr): never installed automatically - "Find…", the official
  download page, or a command to copy (Linux apt, run by the user).
Logic lives in ``tools/deps_catalog`` and ``tools/deps_installer``.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from tools import deps_catalog as cat
from tools import deps_installer as inst
from v2 import registry, workers
from v2.i18n import tr

COLS = ("cp_col_name", "cp_col_status", "cp_col_version", "cp_col_tools", "cp_col_action")


class ComponentsPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.lang = shell.lang
        self.results = []
        self.env = inst.environment()
        self.buttons = {}                                     # (component id, action) -> QPushButton
        self._installing = False
        self._build()
        self.refresh()
        shell.busy_changed.connect(self._on_busy)

    def _t(self, k, **f):
        return tr(self.lang, k, **f)

    # ------------------------------------------------------------------ UI
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        note = QLabel(self._t("cp_note"))
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.run_label = QLabel(self._run_text())
        self.run_label.setWordWrap(True)
        lay.addWidget(self.run_label)

        row = QHBoxLayout()
        self.btn_check = QPushButton(self._t("cp_recheck"))
        self.btn_check.clicked.connect(self.refresh)
        self.btn_all = QPushButton(self._t("cp_install_all"))
        self.btn_all.setObjectName("primary")
        self.btn_all.clicked.connect(self.install_missing)
        row.addWidget(self.btn_check)
        row.addWidget(self.btn_all)
        row.addStretch(1)
        lay.addLayout(row)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([self._t(c) for c in COLS])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setWordWrap(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.table, 3)

        lb = QLabel(self._t("cp_log"))
        lb.setStyleSheet("font-weight:600; background:transparent;")
        lay.addWidget(lb)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setMaximumHeight(150)
        lay.addWidget(self.log, 1)

    def _run_text(self):
        py = "{}.{}".format(*sys.version_info[:2])
        e = self.env
        if e.frozen:
            return self._t("cp_run_exe")
        if e.in_venv:
            return self._t("cp_run_venv", py=py)
        if e.externally_managed:
            return self._t("cp_run_managed", py=py)
        return self._t("cp_run_sys", py=py)

    # ------------------------------------------------------------------ test hooks (modal dialogs)
    def _confirm(self, text):
        return QMessageBox.question(self, "GIS_BOX", text) == QMessageBox.StandardButton.Yes

    def _info(self, text):
        QMessageBox.information(self, "GIS_BOX", text)

    def _warn(self, text):
        QMessageBox.warning(self, "GIS_BOX", text)

    def _open_url(self, url):
        QDesktopServices.openUrl(QUrl(url))

    def _copy(self, text):
        QApplication.clipboard().setText(text)

    def _pick_file(self):
        return QFileDialog.getOpenFileName(self, "ogr2ogr", "", "ogr2ogr (ogr2ogr*);;All (*.*)")[0]

    # ------------------------------------------------------------------ table
    def refresh(self):
        self.results = cat.detect_all()
        self._fill()
        refresh_banners = getattr(self.shell, "refresh_banners", None)
        if refresh_banners:
            refresh_banners()

    def _tools_text(self, c):
        names = [registry.BY_ID[t].name[self.lang] for t in c.tools if t in registry.BY_ID]
        if names:
            return ", ".join(names)
        return self._t("cp_all_tools") if c.required else c.desc[0 if self.lang == "ka" else 1]

    def _fill(self):
        self.table.setRowCount(0)
        self.buttons = {}
        for r in sorted(self.results, key=lambda x: x["ok"]):      # what is missing first (stable order inside)
            c = r["component"]
            row = self.table.rowCount()
            self.table.insertRow(row)
            name = QTableWidgetItem(c.id)
            name.setToolTip(c.desc[0 if self.lang == "ka" else 1])
            st = QTableWidgetItem(self._t("cp_ok") if r["ok"] else self._t("cp_missing"))
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, st)
            self.table.setItem(row, 2, QTableWidgetItem(r["version"] or r["detail"]))
            self.table.setItem(row, 3, QTableWidgetItem(self._tools_text(c)))
            self.table.setCellWidget(row, 4, self._actions(r))
        self.table.resizeRowsToContents()
        self._sync_buttons()

    def _button(self, c, key, text, slot, lay):
        b = QPushButton(text)
        b.clicked.connect(lambda _c=False: slot())
        lay.addWidget(b)
        self.buttons[(c.id, key)] = b
        return b

    def _actions(self, r):
        c = r["component"]
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(4, 2, 4, 2)
        if not r["ok"]:
            if c.kind == cat.PIP:
                if self.env.frozen:
                    lay.addWidget(QLabel(self._t("cp_bundled")))
                else:
                    self._button(c, "install", self._t("cp_install"), lambda cid=c.id: self.install([cid]), lay)
            if c.id == "ogr2ogr":
                self._button(c, "find", self._t("cp_find"), self.find_ogr2ogr, lay)
            if c.url:
                self._button(c, "download", self._t("cp_download"), lambda u=c.url: self._open_url(u), lay)
            if c.apt and self.env.platform.startswith("linux"):
                self._button(c, "copy", self._t("cp_copy"), lambda cid=c.id: self.copy_command(cid), lay)
            if c.id == "tkinter" and not self.env.platform.startswith("linux"):
                lay.addWidget(QLabel(self._t("cp_win_tk")))
        lay.addStretch(1)
        return w

    def _on_busy(self, busy):
        if not busy and self._installing:                       # the task ended (done / failed / cancelled): look again
            self._installing = False
            self.refresh()
        self._sync_buttons()

    def _sync_buttons(self):
        busy = self.shell.task is not None
        for b in self.buttons.values():
            b.setEnabled(not busy)
        self.btn_check.setEnabled(not busy)
        self.btn_all.setEnabled(not busy and bool(self.missing_pip_ids()))

    def missing_pip_ids(self):
        return [r["id"] for r in self.results if not r["ok"] and r["component"].kind == cat.PIP]

    # ------------------------------------------------------------------ actions
    def copy_command(self, cid):
        cmd = inst.apt_command([cid])
        self._copy(cmd)
        self.shell.notify(self._t("cp_copied", cmd=cmd), "info")
        return cmd

    def find_ogr2ogr(self):
        path = inst.find_ogr2ogr()
        if path:
            if not self._confirm(self._t("cp_ogr_use", path=path)):
                return False
        else:
            self._info(self._t("cp_ogr_pick"))
            path = self._pick_file()
            if not path:
                return False
        try:
            inst.save_ogr2ogr(path)
        except (OSError, ValueError) as e:
            self._warn(str(e))
            return False
        self.shell.notify(self._t("cp_ogr_saved"), "success")
        self.refresh()
        return True

    def install_missing(self):
        ids = self.missing_pip_ids()
        if not ids:
            self._info(self._t("cp_nothing"))
            return None
        return self.install(ids)

    def install(self, ids):
        """Plan -> show the exact commands -> ask -> run in the background (progress text in the log)."""
        try:
            plan = inst.install_plan(ids, self.env)
        except ValueError as e:                                 # not in the catalogue: never installed
            self._warn(str(e))
            return None
        if plan.mode == "nothing":
            return None
        if plan.mode == "bundled":
            self._info(self._t("cp_bundled_info"))
            return None
        if plan.mode == "blocked":
            self._warn(self._t("cp_no_pip"))
            return None
        names = ", ".join(plan.ids)
        text = self._t("cp_confirm", names=names, cmds="\n".join(plan.commands()), target=plan.target)
        if plan.mode == "venv":
            text = self._t("cp_confirm_venv", dir=plan.target) + text
        if not self._confirm(text):
            return None
        self.log.clear()

        def work(ctx):
            try:
                return inst.run_plan(plan, ctx.log, ctx.cancelled)
            except inst.InstallCancelled:
                ctx.log(self._t("cp_cancelled"))
                raise workers.Cancelled()
            except inst.InstallError as e:
                ctx.log(self._t("cp_failed", err=e))
                raise

        def done(_n):
            self._info(self._t("cp_done_venv" if plan.mode == "venv" else "cp_done", names=names))

        self._installing = True
        task = self.shell.run(work, "components.install", inputs=[], params={"ids": plan.ids, "mode": plan.mode},
                              on_done=done, on_log=self._append, owner=self)
        if task is None:
            self._installing = False
        return task

    def _append(self, line):
        self.log.appendPlainText(str(line))
