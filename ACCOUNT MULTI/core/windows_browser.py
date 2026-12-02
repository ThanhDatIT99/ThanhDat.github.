"""Run installed Chrome with its normal security settings and manage only its windows."""
import asyncio
import os
import subprocess
from pathlib import Path

from core.browser import BrowserManager
from core.login import CLOSED, OPEN
from core.windows import chrome_windows, close_windows, tile_windows


def chrome_path():
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        directory = os.getenv(variable)
        if directory:
            candidate = Path(directory) / "Google/Chrome/Application/chrome.exe"
            if candidate.is_file():
                return candidate
    raise OSError("Không tìm thấy Google Chrome. Hãy cài Chrome rồi thử lại.")


class ChromeSession:
    def __init__(self, executable, target):
        self.executable = executable
        self.profile = target.profile
        self.starting = True
        self.proxy = target.proxy
        self.process = self.launch(target)

    def launch(self, target):
        args = [str(self.executable), f"--user-data-dir={self.profile}", "--no-first-run",
                "--no-default-browser-check", "--disable-background-mode"]
        if target.proxy:
            args.append(f"--proxy-server={target.proxy}")
        if target.bounds:
            x, y, width, height = target.bounds
            args.extend((f"--window-position={x},{y}", f"--window-size={width},{height}"))
        return subprocess.Popen(
            [*args, target.url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    async def close(self):
        for _ in range(12):
            if self.process.poll() is not None:
                return
            close_windows(self.process.pid)
            await asyncio.sleep(1)
        if self.process.poll() is not None:
            return
        raise OSError("Hãy thoát Chrome của hồ sơ này rồi thử lại.")


class WindowsBrowserManager(BrowserManager):
    async def start_session(self, target):
        try:
            target.profile.mkdir(parents=True, exist_ok=True)
            executable = Path(self.executable_path) if self.executable_path else chrome_path()
            if not executable.is_file() or executable.name.casefold() != "chrome.exe":
                raise OSError("Đường dẫn Chrome không hợp lệ. Hãy chọn chrome.exe trong Cài đặt.")
            return ChromeSession(executable.resolve(), target)
        except OSError as error:
            if error.errno is None:
                raise
            raise OSError("Không khởi chạy được Google Chrome hoặc không mở được hồ sơ.") from error

    async def open_target(self, context, target):
        if context.starting:
            context.starting = False
            for _ in range(60):
                if context.process.poll() is not None:
                    self.closed(target.account, context)
                    raise OSError("Chrome đã dừng trước khi mở hồ sơ. Hãy đóng cửa sổ của hồ sơ này và thử lại.")
                if chrome_windows({context.process.pid})[1]:
                    return OPEN
                await asyncio.sleep(.2)
            raise OSError("Chrome chưa hiện cửa sổ. Hãy kiểm tra màn hình và thử mở lại.")
        else:
            if target.proxy != context.proxy:
                raise OSError("Hãy đóng và mở lại hồ sơ để áp dụng proxy mới.")
            try:
                context.launch(target)
            except OSError:
                raise OSError("Không mở được trang đích trong hồ sơ Chrome.") from None
        return OPEN

    async def monitor(self):
        while True:
            for account, context in tuple(self.contexts.items()):
                if account in self.tasks or account in self.account_closures:
                    continue
                if context.process.poll() is not None:
                    self.closed(account, context)
                elif self.last_status.get(account) == OPEN and not chrome_windows({context.process.pid})[1]:
                    self.report(account, CLOSED)
            await asyncio.sleep(.5)

    async def close(self, account):
        task = self.tasks.get(account)
        if task is not None and account in self.contexts:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        try:
            await super().close(account)
        except OSError:
            self.message.emit("Hãy đóng cửa sổ Chrome của tài khoản này rồi thử lại.")
            raise
        self.contexts.pop(account, None)

    async def tile(self, left, top, width, height):
        pids = {session.process.pid for session in self.contexts.values() if session.process.poll() is None}
        moved, total = tile_windows(pids, left, top, width, height)
        self.message.emit(f"Đã xếp {moved}/{total} cửa sổ." if total else "Chưa có cửa sổ Chrome để xếp.")
