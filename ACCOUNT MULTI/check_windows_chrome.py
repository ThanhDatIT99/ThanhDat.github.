import asyncio
import faulthandler
import tempfile
from pathlib import Path
from core.browser import Target
from core.login import OPEN
from core.windows_browser import WindowsBrowserManager, chrome_windows

async def check():
    manager = WindowsBrowserManager()
    manager.contexts = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        sessions = []
        try:
            for account in ("one", "two"):
                target = Target(account, account, Path(directory) / account, "about:blank")
                session = await manager.start_session(target)
                sessions.append(session)
                assert await manager.open_target(session, target) == OPEN
                assert chrome_windows({session.process.pid})[1]
                assert session.process.args[1:] == [
                        f"--user-data-dir={target.profile}", "--no-first-run",
                        "--no-default-browser-check", "--disable-background-mode", "about:blank",
                    ]
            assert sessions[0].process.pid != sessions[1].process.pid
        finally:
            for session in sessions:
                await session.close()



def check_gui():
    import threading
    import pyotp
    from http.cookies import SimpleCookie
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from time import monotonic, time

    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QPushButton

    from core.db import Database
    from ui.window import MainWindow

    requests = {}
    lock = threading.Lock()

    class TestSite(BaseHTTPRequestHandler):
        def do_GET(self):
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            account = cookie.get("account")
            if self.path.startswith(("/start/", "/return/")):
                with lock:
                    requests[self.path] = account.value if account else None
            page = b"<!doctype html><title>Account Multi test</title><p>Test website</p>"
            self.send_response(200)
            if self.path.startswith("/start/"):
                token = self.path.removeprefix("/start/")
                self.send_header("Set-Cookie", f"account={token}; Max-Age=3600; Path=/")
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), TestSite)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)

    def wait_for(predicate, message):
        deadline = monotonic() + 35
        while not predicate():
            if monotonic() >= deadline:
                raise AssertionError(message)
            QTest.qWait(50)

    def opened(paths):
        with lock:
            return all(path in requests for path in paths)

    def show(db):
        window = MainWindow(db)
        window.show()
        wait_for(lambda: window.browser_ready, "Windows browser worker did not start")
        return window

    def close(window):
        window.close()
        wait_for(lambda: not window.isVisible() and not window.worker.isRunning(),
                 "The application did not close its Chrome profiles")

    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            db = Database(Path(directory))
            db.unlock("test master password")
            db.save_settings([2, 0, 0])
            accounts = {}
            sites = {}
            for token in ("alpha", "beta"):
                with db.conn:
                    accounts[token] = db.save_account({
                        "email": token + "@example.test", "password": "test-" + token,
                        "totp_secret": "JBSWY3DPEHPK3PXP",
                    })
                db.save_site(None, token, base_url + "/start/" + token, "")
                sites[token] = next(row["id"] for row in db.sites() if row["name"] == token)
                db.assign([(accounts[token], sites[token])])

            window = show(db)
            try:
                alpha_row = window.rows[accounts["alpha"]]
                actions = window.accounts_table.cellWidget(alpha_row, 5)
                buttons = {button.text(): button for button in actions.findChildren(QPushButton)}
                print("Checking clipboard and account filter", flush=True)
                buttons["Copy pass"].click()
                assert app.clipboard().text() == "test-alpha"
                assert window.clipboard_timer.interval() == 30000
                window.clipboard_timer.start(50)
                wait_for(lambda: not app.clipboard().text(), "The password clipboard did not clear")
                buttons["Copy 2FA"].click()
                expected = pyotp.TOTP("JBSWY3DPEHPK3PXP")
                assert app.clipboard().text() in (expected.now(), expected.at(time() - 1))
                app.clipboard().setText("unrelated")
                window.clear_clipboard()
                assert app.clipboard().text() == "unrelated"
                window.accounts_table.cellWidget(alpha_row, 6).click()
                window.ready_filter.setCurrentIndex(1)
                assert set(window.rows) == {accounts["alpha"]}
                window.ready_filter.setCurrentIndex(0)

                print("Checking data round trips", flush=True)
                for suffix in (".txt", ".csv"):
                    export = Path(directory) / ("test-export" + suffix)
                    db.export_accounts(export)
                    other = Database(Path(directory) / ("import" + suffix))
                    other.unlock("another test master password")
                    assert other.import_accounts(export) == (2, 0)
                    imported = next(row for row in other.accounts() if row["email"] == "alpha@example.test")
                    assert other.secret(imported["id"], "password") == "test-alpha"
                    other.conn.close()
                print("Checking batch launch", flush=True)
                launch = next(button for button in window.findChildren(QPushButton)
                              if button.text() == "Mở tất cả")
                window.select_visible.click()
                launch.click()
                wait_for(lambda: opened(["/start/alpha", "/start/beta"]),
                         "The batch button did not open both assigned websites")
                wait_for(lambda: all(row["status"] == OPEN for row in window.account_list.values()),
                         "Both windows did not reach the opened status")
                window.tile()
                wait_for(lambda: "Đã xếp 2/2" in window.logs.toPlainText(), "Chrome windows did not tile")
                wait_for(lambda: all(db.window_geometry(key) for key in accounts.values()),
                         "Window geometry was not saved")
                prior_bounds = {token: db.window_geometry(key) for token, key in accounts.items()}
                assert prior_bounds["alpha"] != prior_bounds["beta"]
                with lock:
                    assert requests["/start/alpha"] is None and requests["/start/beta"] is None
            finally:
                close(window)

            db = Database(Path(directory))
            db.unlock("test master password")
            assert db.settings() == [2, 0, 0, 12, 1]
            assert all(db.window_geometry(key) == prior_bounds[token] for token, key in accounts.items())
            for token, site in sites.items():
                db.save_site(site, token, base_url + "/return/" + token, "")

            window = show(db)
            try:
                assert window.account_list[accounts["alpha"]]["login_ready"] == 1
                for key in accounts.values():
                    actions = window.accounts_table.cellWidget(window.rows[key], 5)
                    next(button for button in actions.findChildren(QPushButton)
                         if button.text() == "Mở").click()
                wait_for(lambda: opened(["/return/alpha", "/return/beta"]),
                         "The row buttons did not open both updated websites")
                wait_for(lambda: all(row["status"] == OPEN for row in window.account_list.values()),
                         "Both reopened windows did not reach the opened status")
                with lock:
                    assert requests["/return/alpha"] == "alpha", requests
                    assert requests["/return/beta"] == "beta", requests
            finally:
                close(window)
    finally:
        server.shutdown()
        server.server_close()
    print("PASS: Windows GUI launch, separate persistent sessions, clipboard, TOTP, login filter and TXT/CSV round trips")


if __name__ == "__main__":
    faulthandler.dump_traceback_later(90, exit=True)
    try:
        asyncio.run(check())
        print("PASS: Chrome process startup", flush=True)
        check_gui()
    finally:
        faulthandler.cancel_dump_traceback_later()
