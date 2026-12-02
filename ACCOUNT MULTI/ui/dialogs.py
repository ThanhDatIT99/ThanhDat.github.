from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QFileDialog, QHBoxLayout, QMessageBox, QPushButton, QSpinBox, QWidget,
)

from core.db import SENSITIVE

LABELS = {
    "email": "Email Google", "account_group": "Nhóm", "password": "Mật khẩu Google",
    "recovery_email": "Email khôi phục", "totp_secret": "Khóa TOTP",
    "note": "Ghi chú", "proxy": "Proxy",
}


def buttons(dialog, layout):
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Save).setText("Lưu")
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("Hủy")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    layout.addRow(box)


class UnlockDialog(QDialog):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.first = db.meta("salt") is None
        self.setWindowTitle("Multi-Account Quick Launcher")
        self.setMinimumWidth(410)
        layout = QFormLayout(self)
        layout.addRow(QLabel("Tạo mật khẩu chính" if self.first else "Mở khóa dữ liệu tài khoản"))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addRow("Mật khẩu chính", self.password)
        if self.first:
            self.confirm = QLineEdit()
            self.confirm.setEchoMode(QLineEdit.EchoMode.Password)
            layout.addRow("Nhập lại mật khẩu", self.confirm)
            layout.addRow(QLabel("Ít nhất 8 ký tự. Mật khẩu này dùng để giải mã dữ liệu đã lưu."))
        buttons(self, layout)

    def accept(self):
        password = self.password.text()
        if self.first and password != self.confirm.text():
            QMessageBox.warning(self, "Mật khẩu chính", "Hai mật khẩu chưa khớp.")
            return
        try:
            self.db.unlock(password)
        except ValueError as exc:
            QMessageBox.warning(self, "Mật khẩu chính", str(exc))
            return
        self.password.clear()
        if self.first:
            self.confirm.clear()
        super().accept()


class AccountDialog(QDialog):
    def __init__(self, parent, row=None):
        super().__init__(parent)
        self.setWindowTitle("Sửa tài khoản" if row else "Thêm tài khoản")
        self.setMinimumWidth(450)
        self.fields = {}
        form = QFormLayout(self)
        for key, label in LABELS.items():
            value = QLineEdit()
            value.setMaxLength(2048)
            if key in SENSITIVE:
                value.setEchoMode(QLineEdit.EchoMode.Password)
                value.setPlaceholderText("Để trống để giữ giá trị đã lưu" if row else "Không bắt buộc")
            elif row:
                value.setText(row[key])
            if key == "proxy":
                value.setToolTip("host:port hoặc host:port:user:pass. Nếu cần, nhập xác thực trong Chrome.")
            self.fields[key] = value
            form.addRow(label, value)
        self.clear = QCheckBox("Xóa giá trị đã lưu ở các ô bảo mật để trống")
        if row:
            form.addRow(self.clear)
        buttons(self, form)

    def data(self):
        return {key: widget.text() for key, widget in self.fields.items()}


class SiteDialog(QDialog):
    def __init__(self, parent, row=None):
        super().__init__(parent)
        self.setWindowTitle("Sửa website" if row else "Thêm website")
        self.setMinimumWidth(470)
        form = QFormLayout(self)
        self.fields = {}
        for field, label in (("name", "Tên website"), ("url", "URL")):
            widget = QLineEdit(row[field] if row else "")
            self.fields[field] = widget
            form.addRow(label, widget)
        buttons(self, form)

    def data(self):
        return [self.fields[key].text().strip() for key in ("name", "url")]


class SettingsDialog(QDialog):
    def __init__(self, parent, settings, chrome_path=""):
        super().__init__(parent)
        self.setWindowTitle("Cài đặt mở cửa sổ")
        form = QFormLayout(self)
        self.fields = []
        for value, label, low, high in zip(settings, (
            "Số cửa sổ Chrome tối đa", "Trễ tối thiểu (giây)", "Trễ tối đa (giây)",
            "Thời gian chờ mở Chrome (giây)", "Số lần thử lại",
        ), (1, 0, 0, 3, 0), (99, 300, 300, 120, 5)):
            spin = QSpinBox()
            spin.setRange(low, high)
            spin.setValue(value)
            self.fields.append(spin)
            form.addRow(label, spin)
        path_row = QWidget()
        path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        self.chrome_path = QLineEdit(chrome_path)
        self.chrome_path.setPlaceholderText("Tự tìm Chrome khi để trống")
        browse = QPushButton("Chọn tệp")
        browse.clicked.connect(self.browse)
        path_layout.addWidget(self.chrome_path, 1)
        path_layout.addWidget(browse)
        form.addRow("Đường dẫn Chrome", path_row)
        self.setMinimumWidth(540)
        buttons(self, form)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn Chrome", self.chrome_path.text(), "Chrome (chrome.exe)")
        if path:
            self.chrome_path.setText(path)

    def data(self):
        return [field.value() for field in self.fields]

    def accept(self):
        _, minimum, maximum, _, _ = self.data()
        if minimum > maximum:
            QMessageBox.warning(self, "Cài đặt", "Thời gian trễ tối đa phải từ mức tối thiểu trở lên.")
            return
        chrome = self.chrome_path.text().strip()
        if chrome:
            path = Path(chrome)
            if not path.is_absolute() or not path.is_file() or path.name.casefold() != "chrome.exe":
                QMessageBox.warning(self, "Cài đặt", "Hãy chọn tệp chrome.exe đã cài đặt.")
                return
        super().accept()
