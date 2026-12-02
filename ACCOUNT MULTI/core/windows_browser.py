"""Run installed Chrome with its normal security settings and manage only its windows."""
import asyncio
import ctypes
import os
import subprocess
import sys
from pathlib import Path

from core.browser import BrowserManager
from core.login import CLOSED, OPEN, OPENING
from core.windows import chrome_windows, close_windows, tile_windows, visible_bounds, window_bounds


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
        self.last_bounds = None
        self.process = self.launch(target)

    def launch(self, target):
        args = [str(self.executable), f"--user-data-dir={self.profile}", "--no-first-run",
                "--no-default-browser-check", "--disable-background-mode"]
        if target.proxy:
            args.append(f"--proxy-server={target.proxy}")
        bounds = visible_bounds(target.bounds)
        if bounds:
            x, y, width, height = bounds
            args.extend((f"--window-position={x},{y}", f"--window-size={width},{height}"))
        # Frozen applications supply a private DLL directory. Chrome needs the system default.
        kernel = ctypes.windll.kernel32 if getattr(sys, "frozen", False) else None
        if kernel:
            kernel.SetDllDirectoryW(None)
        try:
            return subprocess.Popen(
                [*args, target.url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        finally:
            if kernel:
                kernel.SetDllDirectoryW(ctypes.c_wchar_p(sys._MEIPASS))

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

    async def open_target(self, context, target, timeout=12, retries=1):
        if not context.starting:
            if target.proxy != context.proxy:
                raise OSError("Hãy đóng và mở lại hồ sơ để áp dụng proxy mới.")
            try:
                context.launch(target)
            except OSError:
                raise OSError("Không mở được trang đích trong hồ sơ Chrome.") from None
            return OPEN

        context.starting = False
        loop = asyncio.get_running_loop()
        for attempt in range(retries + 1):
            deadline = loop.time() + timeout
            while loop.time() < deadline:
                if context.process.poll() is not None:
                    break
                user32, windows = chrome_windows({context.process.pid})
                if windows:
                    self.remember_bounds(target.account, context, user32, windows)
                    return OPEN
                await asyncio.sleep(.2)

            result = context.process.poll()
            if result == 0:
                self.closed(target.account, context)
                raise OSError("Hồ sơ có thể đang mở ở cửa sổ Chrome khác. Hãy đóng cửa sổ đó rồi thử lại.")
            if attempt == retries:
                if result is not None:
                    self.closed(target.account, context)
                else:
                    context.starting = True
                raise OSError("Chrome chưa mở được cửa sổ. Hãy kiểm tra Chrome và thử lại.")

            if result is None:
                await context.close()
            self.report(target.account, OPENING, f"{target.email} · Đang thử mở lại Chrome.")
            await asyncio.sleep(.5)
            try:
                context.process = context.launch(target)
            except OSError:
                self.closed(target.account, context)
                raise OSError("Không thể khởi chạy lại Chrome.") from None

    def remember_bounds(self, account, context, user32, windows):
        bounds = window_bounds(user32, windows)
        if bounds and bounds != context.last_bounds:
            context.last_bounds = bounds
            self.geometry_changed.emit(account, bounds)

    async def monitor(self):
        while True:
            for account, context in tuple(self.contexts.items()):
                if account in self.tasks or account in self.account_closures:
                    continue
                if context.process.poll() is not None:
                    self.closed(account, context)
                else:
                    user32, windows = chrome_windows({context.process.pid})
                    if windows:
                        self.remember_bounds(account, context, user32, windows)
                    elif self.last_status.get(account) == OPEN:
                        self.report(account, CLOSED)
            await asyncio.sleep(.5)

    async def close(self, account):
        task = self.tasks.get(account)
        if task is not None and account in self.contexts:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        context = self.contexts.get(account)
        if context and context.process.poll() is None:
            user32, windows = chrome_windows({context.process.pid})
            self.remember_bounds(account, context, user32, windows)
        try:
            await super().close(account)
        except OSError:
            self.message.emit("Hãy đóng cửa sổ Chrome của tài khoản này rồi thử lại.")
            raise
        self.contexts.pop(account, None)

    async def tile(self, left, top, width, height):
        pids = {session.process.pid for session in self.contexts.values() if session.process.poll() is None}
        moved, total = tile_windows(pids, left, top, width, height)
        for account, session in tuple(self.contexts.items()):
            if session.process.poll() is None:
                user32, windows = chrome_windows({session.process.pid})
                self.remember_bounds(account, session, user32, windows)
        self.message.emit(f"Đã xếp {moved}/{total} cửa sổ." if total else "Chưa có cửa sổ Chrome để xếp.")
