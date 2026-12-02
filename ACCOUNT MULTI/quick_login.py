import argparse
import sqlite3
import sys
from pathlib import Path

from PyQt6.QtCore import QLockFile
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from core.db import Database, data_root
from ui.dialogs import UnlockDialog
from ui.window import MainWindow


def apply_theme(app):
    app.setStyle("Fusion")
    palette = QPalette()
    role = QPalette.ColorRole
    for name, color in {
        role.Window: "#f4f6fa",
        role.WindowText: "#15233c",
        role.Base: "#ffffff",
        role.AlternateBase: "#eef4fb",
        role.Text: "#15233c",
        role.PlaceholderText: "#56657a",
        role.Button: "#ffffff",
        role.ButtonText: "#183256",
        role.Highlight: "#3268b4",
        role.HighlightedText: "#ffffff",
        role.ToolTipBase: "#ffffff",
        role.ToolTipText: "#15233c",
    }.items():
        palette.setColor(name, QColor(color))
    for name in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
        palette.setColor(QPalette.ColorGroup.Disabled, name, QColor("#56657a"))
    app.setPalette(palette)
    app.setStyleSheet("""
        QMainWindow, QDialog { background: #f4f6fa; }
        QLabel, QCheckBox, QStatusBar { color: #15233c; }
        QToolTip { background: #ffffff; color: #15233c; border: 1px solid #cdd7e5; }
        QTabWidget::pane { border: 1px solid #d6deea; background: #f4f6fa; }
        QLabel#heading { font-size: 25px; font-weight: 700; color: #172948; }
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTableWidget {
            background: white; color: #15233c; border: 1px solid #cdd7e5;
            border-radius: 5px; padding: 4px; selection-background-color: #3268b4;
            selection-color: white;
        }
        QTableWidget { alternate-background-color: #eef4fb; gridline-color: #dbe4ef; }
        QHeaderView::section { background: #e4edf8; color: #243d5e; padding: 8px; border: 0; }
        QPushButton {
            background: white; color: #183256; border: 1px solid #cdd7e5;
            border-radius: 5px; padding: 6px 10px; font-weight: 600;
        }
        QPushButton:hover { background: #e9f1ff; }
        QPushButton#primary { background: #245cc2; color: white; border-color: #245cc2; }
        QPushButton#primary:hover { background: #1d4897; }
        QPushButton:disabled { color: #728098; }
    """)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=data_root())
    parser.add_argument("--chrome", help="Override Chrome's executable path for local testing")
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Multi-Account Quick Launcher")
    apply_theme(app)
    if sys.platform != "win32":
        QMessageBox.information(None, app.applicationName(), "Ứng dụng này chạy trên Windows.")
        return 1
    try:
        args.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = QLockFile(str(args.data_dir / "application.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            QMessageBox.information(None, app.applicationName(), "Ứng dụng đang mở hoặc thư mục dữ liệu đang bị khóa.")
            return 0
        db = Database(args.data_dir)
    except (OSError, sqlite3.Error):
        QMessageBox.critical(None, app.applicationName(), "Không mở được thư mục dữ liệu hoặc cơ sở dữ liệu.")
        return 1
    if UnlockDialog(db).exec() != QDialog.DialogCode.Accepted:
        db.conn.close()
        return 0
    window = MainWindow(db, executable_path=args.chrome)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
