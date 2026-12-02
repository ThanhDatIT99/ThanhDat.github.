"""Run installed Chrome with its normal security settings and manage only its windows."""
import asyncio
import ctypes
import math
import os
import subprocess
from contextlib import asynccontextmanager
from ctypes import wintypes
from pathlib import Path

from core.browser import BrowserManager
from core.login import OPEN


def chrome_path():
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        directory = os.getenv(variable)
        if directory:
            candidate = Path(directory) / "Google/Chrome/Application/chrome.exe"
            if candidate.is_file():
                return candidate
    raise OSError("Không tìm thấy Google Chrome. Hãy cài Chrome rồi thử lại.")


def chrome_windows(pids):
    handles = []
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (enum_proc, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)

    @enum_proc
    def inspect(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            class_name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, class_name, len(class_name))
            if class_name.value == "Chrome_WidgetWin_1":
                handles.append(hwnd)
        return True

    user32.EnumWindows(inspect, 0)
    return user32, handles


class ChromeSession:
    def __init__(self, executable, target):
        self.executable = executable
        self.profile = target.profile
        self.initial_target = target
        self.process = self.launch(target.url)

    def launch(self, url):
        return subprocess.Popen(
            [str(self.executable), f"--user-data-dir={self.profile}", "--no-first-run",
             "--disable-background-mode", "--new-window", url],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    async def close(self):
        for _ in range(12):
            if self.process.poll() is not None:
                return
            user32, windows = chrome_windows({self.process.pid})
            user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            for window in windows:
                user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE
            await asyncio.sleep(1)
        if self.process.poll() is not None:
            return
        raise OSError("Hãy thoát Chrome của hồ sơ này rồi thử lại.")


class WindowsBrowserManager(BrowserManager):
    @asynccontextmanager
    async def driver(self):
        yield

    async def start_session(self, target):
        try:
            target.profile.mkdir(parents=True, exist_ok=True)
            return ChromeSession(self.executable_path or chrome_path(), target)
        except OSError as error:
            if error.errno is None:
                raise
            raise OSError("Không khởi chạy được Google Chrome hoặc không mở được hồ sơ.") from error

    async def open_target(self, context, target):
        if context.initial_target is not None:
            context.initial_target = None
            for _ in range(60):
                if context.process.poll() is not None:
                    self.closed(target.account, context)
                    raise OSError("Chrome đã dừng trước khi mở hồ sơ. Hãy đóng cửa sổ của hồ sơ này và thử lại.")
                if chrome_windows({context.process.pid})[1]:
                    return OPEN
                await asyncio.sleep(.2)
            raise OSError("Chrome chưa hiện cửa sổ. Hãy kiểm tra màn hình và thử mở lại.")
        else:
            context.launch(target.url)
        return OPEN

    async def monitor(self):
        while True:
            for account, context in tuple(self.contexts.items()):
                if account not in self.tasks and context.process.poll() is not None:
                    self.closed(account, context)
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
        pids = {context.process.pid for context in self.contexts.values() if context.process.poll() is None}
        user32, windows = chrome_windows(pids)
        if not windows:
            self.message.emit("Chưa có cửa sổ Chrome để xếp.")
            return
        user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.MoveWindow.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, wintypes.BOOL)
        columns = math.ceil(math.sqrt(len(windows)))
        rows = math.ceil(len(windows) / columns)
        moved = 0
        for index, window in enumerate(windows):
            row, column = divmod(index, columns)
            x0, x1 = width * column // columns, width * (column + 1) // columns
            y0, y1 = height * row // rows, height * (row + 1) // rows
            user32.ShowWindow(window, 9)  # SW_RESTORE
            moved += bool(user32.MoveWindow(window, left+x0, top+y0, x1-x0, y1-y0, True))
        self.message.emit(f"Đã xếp {moved}/{len(windows)} cửa sổ.")
