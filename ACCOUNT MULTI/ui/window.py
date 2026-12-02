import csv
import sqlite3
from uuid import uuid4

import pyotp
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QMimeData, Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from core.browser import Target
from core.login import CLOSED, ERROR
from core.proxy import proxy_endpoint
from core.windows_browser import WindowsBrowserManager
from ui.dialogs import AccountDialog, SettingsDialog, SiteDialog


CLIPBOARD_TAG = "application/x-quick-launcher-copy"


class MainWindow(QMainWindow):
    def __init__(self, db, *, executable_path=None):
        super().__init__()
        self.db = db
        self.checked = set()
        self.rows = {}
        self.pending_deletion = set()
        self.closing = False
        self.close_after_deletion = False
        self.browser_ready = False
        self.clipboard_token = b""
        self.clipboard_timer = QTimer(self)
        self.clipboard_timer.setSingleShot(True)
        self.clipboard_timer.timeout.connect(self.clear_clipboard)
        self.setWindowTitle("Multi-Account Quick Launcher")
        self.resize(1360, 730)
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.account_tab()
        self.site_tab()
        self.preset_tab()
        self.log_tab()
        self.refresh()
        self.worker = WindowsBrowserManager(self, executable_path=executable_path or db.chrome_executable())
        self.worker.status.connect(self.update_status)
        self.worker.message.connect(self.log)
        self.worker.removed.connect(self.profile_removed)
        self.worker.geometry_changed.connect(self.save_window_geometry)
        self.worker.ready.connect(self.on_browser_ready)
        self.worker.finished.connect(self.worker_finished)
        self.worker.start()

    def tab(self, label):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        self.tabs.addTab(widget, label)
        return layout

    @staticmethod
    def button(text, action, layout):
        button = QPushButton(text)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    @staticmethod
    def toolbar(layout):
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        return toolbar

    @staticmethod
    def table(labels):
        table = QTableWidget(0, len(labels))
        table.setHorizontalHeaderLabels(labels)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(44)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        return table

    def account_tab(self):
        layout = self.tab("Tài khoản")
        heading = QLabel("Tài khoản Google")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        first = self.toolbar(layout)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm theo email hoặc nhóm…")
        self.search.textChanged.connect(self.show_accounts)
        first.addWidget(self.search, 1)
        self.groups = QComboBox()
        self.groups.currentIndexChanged.connect(self.show_accounts)
        first.addWidget(self.groups)
        self.ready_filter = QComboBox()
        self.ready_filter.addItem("Mọi trạng thái đăng nhập", None)
        self.ready_filter.addItem("Đã đăng nhập", True)
        self.ready_filter.addItem("Chưa đăng nhập", False)
        self.ready_filter.currentIndexChanged.connect(self.show_accounts)
        first.addWidget(self.ready_filter)
        self.button("Thêm tài khoản", self.edit_account, first)
        self.button("Nhập tài khoản", self.import_accounts, first)
        self.button("Xuất tài khoản", self.export_accounts, first)
        self.button("Xóa tài khoản", self.delete_account, first)

        controls = self.toolbar(layout)
        self.select_visible = QCheckBox("Chọn dòng hiển thị")
        self.select_visible.clicked.connect(self.pick_visible)
        controls.addWidget(self.select_visible)
        self.count = QLabel()
        controls.addWidget(self.count)
        controls.addStretch()
        self.button("Gán trang đích", self.bulk_assign, controls)
        self.button("Lưu bộ cấu hình", self.save_preset, controls)
        launch = self.button("Mở tất cả", self.launch_selected, controls)
        launch.setObjectName("primary")
        self.accounts_table = self.table(["Chọn", "Email", "Nhóm", "Trang đích", "Trạng thái", "Thao tác", "Đã đăng nhập"])
        self.accounts_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.accounts_table, 1)
        bottom = self.toolbar(layout)
        self.button("Đóng tài khoản đang chọn", self.close_selected, bottom)
        self.button("Đóng tất cả", lambda: self.run_browser(self.worker.close_all), bottom)
        self.button("Xếp cửa sổ", self.tile, bottom)
        bottom.addStretch()
        self.button("Cài đặt", self.settings, bottom)

    def site_tab(self):
        layout = self.tab("Thư viện website")
        actions = self.toolbar(layout)
        self.button("Thêm website", self.edit_site, actions)
        self.button("Sửa website", lambda: self.edit_site(edit=True), actions)
        self.button("Xóa website", self.delete_site, actions)
        actions.addStretch()
        self.sites_table = self.table(["Tên website", "URL"])
        self.sites_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.sites_table)

    def preset_tab(self):
        layout = self.tab("Bộ cấu hình")
        actions = self.toolbar(layout)
        self.button("Nạp", lambda: self.apply_preset(False), actions)
        self.button("Nạp và mở", lambda: self.apply_preset(True), actions)
        self.button("Xóa bộ cấu hình", self.delete_preset, actions)
        actions.addStretch()
        self.presets_table = self.table(["Tên bộ cấu hình", "Số cặp tài khoản / website"])
        self.presets_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.presets_table)

    def log_tab(self):
        layout = self.tab("Nhật ký")
        actions = self.toolbar(layout)
        self.button("Xuất nhật ký", self.export_log, actions)
        actions.addStretch()
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(10000)
        layout.addWidget(self.logs)

    def warn(self, text):
        QMessageBox.warning(self, "Multi-Account Quick Launcher", text)

    def confirm(self, text):
        return QMessageBox.question(self, "Xác nhận", text) == QMessageBox.StandardButton.Yes

    def log(self, text):
        self.logs.appendPlainText(datetime.now().strftime("%H:%M:%S") + "  " + text)
        self.statusBar().showMessage(text, 7000)

    @staticmethod
    def cell(table, row, col, text, key=None):
        item = QTableWidgetItem(str(text))
        if key is not None:
            item.setData(Qt.ItemDataRole.UserRole, key)
        table.setItem(row, col, item)

    def selected(self, table, col=0):
        item = table.item(table.currentRow(), col)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self):
        self.site_list = {site["id"]: site for site in self.db.sites()}
        self.account_list = {row["id"]: row for row in self.db.accounts()}
        self.checked.intersection_update(self.account_list)
        previous = self.groups.currentData()
        self.groups.blockSignals(True)
        self.groups.clear()
        self.groups.addItem("Tất cả nhóm", None)
        self.groups.addItem("Không có nhóm", "")
        for group in sorted({row["account_group"] for row in self.account_list.values()} - {""}):
            self.groups.addItem(group, group)
        self.groups.setCurrentIndex(max(0, self.groups.findData(previous)))
        self.groups.blockSignals(False)
        self.show_accounts()
        self.sites_table.setRowCount(len(self.site_list))
        for index, site in enumerate(self.site_list.values()):
            self.cell(self.sites_table, index, 0, site["name"], site["id"])
            self.cell(self.sites_table, index, 1, site["url"])
        presets = self.db.presets()
        self.presets_table.setRowCount(len(presets))
        for index, preset in enumerate(presets):
            self.cell(self.presets_table, index, 0, preset["name"], preset["id"])
            self.cell(self.presets_table, index, 1, len(self.db.preset_items(preset["id"])))

    def visible(self):
        group = self.groups.currentData()
        ready = self.ready_filter.currentData()
        query = self.search.text().strip().casefold()
        return [row for row in self.account_list.values() if
                (group is None or row["account_group"] == group) and
                (ready is None or bool(row["login_ready"]) == ready) and
                (query in row["email"].casefold() or query in row["account_group"].casefold())]

    def show_accounts(self):
        selected = self.selected(self.accounts_table, 1)
        visible = self.visible()
        self.rows.clear()
        self.accounts_table.clearContents()
        self.accounts_table.setRowCount(len(visible))
        for index, row in enumerate(visible):
            key = row["id"]
            self.rows[key] = index
            check = QCheckBox()
            check.setAccessibleName("Chọn " + row["email"])
            check.setChecked(key in self.checked)
            check.toggled.connect(lambda on, account=key: self.pick(account, on))
            self.accounts_table.setCellWidget(index, 0, check)
            self.cell(self.accounts_table, index, 1, row["email"], key)
            self.cell(self.accounts_table, index, 2, row["account_group"])
            sites = QComboBox()
            sites.setAccessibleName("Trang đích của " + row["email"])
            sites.addItem("Chọn website", None)
            for site in self.site_list.values():
                sites.addItem(site["name"], site["id"])
            sites.setCurrentIndex(max(0, sites.findData(row["site_id"])))
            sites.currentIndexChanged.connect(lambda _, account=key, box=sites: self.assign_one(account, box.currentData()))
            self.accounts_table.setCellWidget(index, 3, sites)
            self.cell(self.accounts_table, index, 4, row["status"])
            actions = QWidget()
            toolbar = QHBoxLayout(actions)
            toolbar.setContentsMargins(3, 1, 3, 1)
            self.button("Mở", lambda _, account=key: self.launch([account]), toolbar)
            self.button("Đóng", lambda _, account=key: self.run_browser(self.worker.close, account), toolbar)
            self.button("Sửa", lambda _, account=key: self.edit_account(account=account), toolbar)
            self.button("Copy pass", lambda _, account=key: self.copy_secret(account, "password"), toolbar)
            self.button("Copy 2FA", lambda _, account=key: self.copy_secret(account, "totp_secret"), toolbar)
            self.accounts_table.setCellWidget(index, 5, actions)

            ready = QCheckBox()
            ready.setAccessibleName("Đã đăng nhập " + row["email"])
            ready.setChecked(bool(row["login_ready"]))
            ready.toggled.connect(lambda on, account=key: self.mark_ready(account, on))
            self.accounts_table.setCellWidget(index, 6, ready)
            if key == selected:
                self.accounts_table.selectRow(index)
        self.update_count()

    def mark_ready(self, key, ready):
        self.db.set_login_ready(key, ready)
        self.account_list[key] = dict(self.account_list[key], login_ready=int(ready))
        if self.ready_filter.currentData() is not None:
            QTimer.singleShot(0, self.show_accounts)

    def copy_secret(self, key, field):
        try:
            value = self.db.secret(key, field)
            if not value:
                self.statusBar().showMessage("Tài khoản chưa lưu dữ liệu này.", 5000)
                return
            if field == "totp_secret":
                value = pyotp.TOTP("".join(value.split()).upper(), digits=6).now()
        except (ValueError, TypeError):
            self.statusBar().showMessage("Không thể đọc mật khẩu hoặc tạo mã TOTP. Hãy kiểm tra dữ liệu đã lưu.", 7000)
            return
        self.clipboard_token = uuid4().hex.encode()
        mime = QMimeData()
        mime.setText(value)
        mime.setData(CLIPBOARD_TAG, self.clipboard_token)
        QApplication.clipboard().setMimeData(mime)
        self.clipboard_timer.start(30000)
        self.statusBar().showMessage("Đã sao chép. Ứng dụng sẽ xóa nội dung này sau 30 giây.", 6000)

    def clear_clipboard(self):
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData()
        if self.clipboard_token and mime and bytes(mime.data(CLIPBOARD_TAG)) == self.clipboard_token:
            clipboard.clear()
        self.clipboard_token = b""

    def pick(self, account, on):
        if on:
            self.checked.add(account)
        else:
            self.checked.discard(account)
        self.update_count()

    def pick_visible(self, on):
        if on:
            self.checked.update(self.rows)
        else:
            self.checked.difference_update(self.rows)
        self.show_accounts()

    def update_count(self):
        shown = len(self.checked.intersection(self.rows))
        self.count.setText(f"Đã chọn {len(self.checked)} · Hiển thị {shown}")
        self.select_visible.setEnabled(bool(self.rows))
        self.select_visible.setChecked(bool(self.rows) and shown == len(self.rows))

    def assign_one(self, account, site):
        self.db.assign([(account, site)])
        self.account_list = {row["id"]: row for row in self.db.accounts()}

    def bulk_assign(self):
        if not self.checked:
            self.warn("Hãy đánh dấu tài khoản cần gán.")
            return
        if not self.site_list:
            self.warn("Hãy thêm website trong thư viện trước.")
            return
        names = {site["name"]: site["id"] for site in self.site_list.values()}
        name, ok = QInputDialog.getItem(self, "Gán trang đích",
                                       f"Website cho {len(self.checked)} tài khoản đã đánh dấu",
                                       list(names), editable=False)
        if ok:
            self.db.assign([(account, names[name]) for account in self.checked])
            self.refresh()
            self.log(f"Đã gán {name} cho {len(self.checked)} tài khoản.")

    def edit_account(self, _=False, account=None):
        if account in self.pending_deletion:
            return
        dialog = AccountDialog(self, self.account_list.get(account))
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                with self.db.conn:
                    self.db.save_account(dialog.data(), account, not dialog.clear.isChecked())
            except (ValueError, sqlite3.IntegrityError) as exc:
                self.warn(str(exc) if isinstance(exc, ValueError) else "Email đã tồn tại.")
                continue
            self.refresh()
            return

    def delete_account(self):
        key = self.selected(self.accounts_table, 1)
        if key is None or key in self.pending_deletion:
            self.warn("Hãy chọn một dòng tài khoản để xóa.")
            return
        row = self.account_list[key]
        if not self.browser_ready:
            self.warn("Chưa sẵn sàng để đóng và xóa hồ sơ Chrome.")
            return
        if self.confirm(f"Xóa tài khoản {row['email']} và toàn bộ phiên Chrome của tài khoản này?"):
            self.pending_deletion.add(key)
            self.run_browser(self.worker.delete_profile, key, self.profile(row))

    def profile_removed(self, key, success):
        self.pending_deletion.discard(key)
        if success:
            with self.db.conn:
                self.db.conn.execute("DELETE FROM accounts WHERE id=?", (key,))
            self.refresh()
            self.log("Đã xóa tài khoản và hồ sơ Chrome.")
        else:
            self.warn("Không xóa được hồ sơ Chrome. Hãy đóng cửa sổ của hồ sơ và thử lại.")
        if self.close_after_deletion and not self.pending_deletion:
            QTimer.singleShot(0, self.close)

    def edit_site(self, _=False, edit=False):
        key = self.selected(self.sites_table)
        if edit and key is None:
            self.warn("Hãy chọn website cần sửa.")
            return
        dialog = SiteDialog(self, self.site_list[key] if edit else None)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.db.save_site(key if edit else None, *dialog.data())
            except (ValueError, sqlite3.IntegrityError) as exc:
                self.warn(str(exc) if isinstance(exc, ValueError) else "Tên website đã tồn tại.")
                continue
            self.refresh()
            return

    def delete_site(self):
        key = self.selected(self.sites_table)
        if key is None:
            self.warn("Hãy chọn website cần xóa.")
        elif self.confirm("Xóa website và các gán trang đích liên quan?"):
            with self.db.conn:
                self.db.conn.execute("DELETE FROM sites WHERE id=?", (key,))
            self.refresh()

    def import_accounts(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Nhập tài khoản", "", "Tệp tài khoản (*.txt *.csv *.qlbackup);;Tất cả (*)")
        if path:
            try:
                if Path(path).suffix.lower() == ".qlbackup":
                    password, ok = QInputDialog.getText(
                        self, "Mở bản sao lưu", "Mật khẩu chính khi tạo bản sao lưu", QLineEdit.EchoMode.Password)
                    if not ok:
                        return
                    added, skipped = self.db.restore_accounts(path, password)
                else:
                    added, skipped = self.db.import_accounts(path)
            except (OSError, UnicodeError, csv.Error):
                self.warn("Không đọc được tệp. Hãy lưu tệp dưới dạng UTF-8.")
            except ValueError as exc:
                self.warn(str(exc))
            else:
                self.refresh()
                self.log(f"Đã nhập {added} tài khoản. Bỏ qua {skipped} email trùng.")

    def export_accounts(self):
        path, kind = QFileDialog.getSaveFileName(
            self, "Xuất tài khoản", "tai-khoan",
            "Bản sao lưu mã hóa (*.qlbackup);;Tệp TXT (*.txt);;Tệp CSV (*.csv)")
        if not path:
            return
        try:
            if "*.qlbackup" in kind:
                self.db.backup_accounts(path if path.lower().endswith(".qlbackup") else path + ".qlbackup")
                self.log("Đã xuất bản sao lưu tài khoản mã hóa.")
            elif self.confirm("Tệp TXT/CSV sẽ chứa mật khẩu và khóa TOTP dạng văn bản. Bạn muốn tiếp tục?"):
                suffix = ".txt" if "*.txt" in kind else ".csv"
                self.db.export_accounts(path if path.lower().endswith(suffix) else path + suffix)
                self.log("Đã xuất danh sách tài khoản.")
        except (OSError, ValueError):
            self.warn("Không thể ghi tệp xuất tài khoản.")

    def export_log(self):
        path, _ = QFileDialog.getSaveFileName(self, "Xuất nhật ký", "nhat-ky.txt", "TXT (*.txt)")
        if path:
            try:
                Path(path).write_text(self.logs.toPlainText(), encoding="utf-8")
            except OSError:
                self.warn("Không thể ghi tệp nhật ký.")

    def save_preset(self):
        pairs = [(key, self.account_list[key]["site_id"]) for key in self.checked]
        if not pairs or any(site is None for _, site in pairs):
            self.warn("Hãy đánh dấu tài khoản và gán trang đích cho tất cả tài khoản đã chọn.")
            return
        name, ok = QInputDialog.getText(self, "Lưu bộ cấu hình", "Tên bộ cấu hình")
        name = name.strip()
        if not ok or not name:
            return
        if any(preset["name"] == name for preset in self.db.presets()) and not self.confirm("Ghi đè bộ cấu hình đã có?"):
            return
        self.db.save_preset(name, pairs)
        self.refresh()
        self.log(f"Đã lưu bộ cấu hình gồm {len(pairs)} tài khoản.")

    def apply_preset(self, launch):
        key = self.selected(self.presets_table)
        pairs = self.db.preset_items(key) if key is not None else []
        if not pairs:
            self.warn("Hãy chọn bộ cấu hình còn tài khoản và website.")
            return
        self.db.assign(pairs)
        self.checked = {account for account, _ in pairs}
        self.search.clear()
        self.groups.setCurrentIndex(0)
        self.ready_filter.setCurrentIndex(0)
        self.refresh()
        self.tabs.setCurrentIndex(0)
        if launch:
            self.launch_selected()

    def delete_preset(self):
        key = self.selected(self.presets_table)
        if key is not None and self.confirm("Xóa bộ cấu hình này?"):
            with self.db.conn:
                self.db.conn.execute("DELETE FROM presets WHERE id=?", (key,))
            self.refresh()

    def profile(self, row):
        return self.db.directory / "profiles" / row["profile_dir"]

    def launch(self, accounts):
        targets = []
        missing = 0
        for key in sorted(accounts, key=lambda account: self.account_list[account]["email"]):
            if key in self.pending_deletion:
                continue
            row = self.account_list[key]
            site = self.site_list.get(row["site_id"])
            if site:
                try:
                    proxy = proxy_endpoint(self.db.secret(key, "proxy"))
                except ValueError:
                    self.update_status(key, ERROR, f"{row['email']} · Proxy không hợp lệ. Hãy sửa tài khoản.")
                    continue
                targets.append(Target(key, row["email"], self.profile(row), site["url"], proxy,
                                      self.db.window_geometry(key)))
            else:
                missing += 1
        if missing:
            self.log(f"Bỏ qua {missing} tài khoản chưa có trang đích.")
        if targets:
            self.run_browser(self.worker.open_batch, targets, *self.db.settings())
        elif not accounts:
            self.warn("Hãy đánh dấu ít nhất một tài khoản.")

    def launch_selected(self):
        self.launch(self.checked)

    def close_selected(self):
        key = self.selected(self.accounts_table, 1)
        if key is None:
            self.warn("Hãy chọn một dòng tài khoản để đóng.")
            return
        self.run_browser(self.worker.close, key)

    def tile(self):
        area = self.screen().availableGeometry()
        self.run_browser(self.worker.tile, area.x(), area.y(), area.width(), area.height())

    def save_window_geometry(self, account, bounds):
        if account in self.account_list and account not in self.pending_deletion:
            self.db.save_window_geometry(account, bounds)

    def settings(self):
        dialog = SettingsDialog(self, self.db.settings(), self.db.chrome_executable())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.db.save_settings(dialog.data())
            chrome_path = dialog.chrome_path.text().strip()
            self.db.save_chrome_executable(chrome_path)
            self.worker.executable_path = chrome_path
            self.log("Đã lưu cài đặt cho các lượt mở mới.")

    def on_browser_ready(self):
        self.browser_ready = True

    def run_browser(self, operation, *args):
        if not self.browser_ready:
            self.warn("Bộ điều khiển Chrome chưa sẵn sàng.")
            return
        self.worker.submit(operation, *args)

    def update_status(self, key, status, detail):
        if key not in self.account_list:
            return
        with self.db.conn:
            self.db.conn.execute("UPDATE accounts SET status=? WHERE id=?", (status, key))
        self.account_list[key] = dict(self.account_list[key], status=status)
        if key in self.rows:
            self.cell(self.accounts_table, self.rows[key], 4, status)
        if detail:
            self.log(detail)
        elif status not in (CLOSED, ERROR):
            self.log(f"{self.account_list[key]['email']} · {status}")

    def worker_finished(self):
        self.browser_ready = False
        if self.closing:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        self.clear_clipboard()
        if self.pending_deletion and self.worker.isRunning():
            event.ignore()
            self.close_after_deletion = True
            self.statusBar().showMessage("Đang xóa hồ sơ Chrome trước khi thoát.")
            return
        if self.worker.isRunning():
            event.ignore()
            if not self.closing:
                self.closing = True
                self.setEnabled(False)
                if self.browser_ready:
                    self.worker.submit(self.worker.shutdown)
                else:
                    self.worker.ready.connect(lambda: self.worker.submit(self.worker.shutdown))
            return
        self.db.conn.close()
        event.accept()
