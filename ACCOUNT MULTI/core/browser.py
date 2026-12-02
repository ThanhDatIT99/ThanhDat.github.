import asyncio
import math
import random
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import Error, async_playwright
from PyQt6.QtCore import QThread, pyqtSignal

from core.login import CLOSED, ERROR, OPEN, OPENING, session_status


@dataclass(frozen=True)
class Target:
    account: str
    email: str
    profile: Path
    url: str
    indicator: str = ""


class BrowserManager(QThread):
    status = pyqtSignal(str, str, str)
    message = pyqtSignal(str)
    ready = pyqtSignal()
    removed = pyqtSignal(str, bool)

    def __init__(self, parent=None, *, executable_path=None):
        super().__init__(parent)
        self.executable_path = executable_path
        self.loop = None
        self.contexts = {}
        self.tasks = {}
        self.last_status = {}

    def run(self):
        asyncio.run(self.serve())

    async def serve(self):
        self.loop = asyncio.get_running_loop()
        self.stop = asyncio.Event()
        self.launch_lock = asyncio.Lock()
        self.closing = False
        self.closed_all = asyncio.Event()
        self.closed_all.set()
        self.account_closures = {}
        self.generation = 0
        try:
            async with self.driver():
                await self.serve_sessions()
        except (Error, OSError):
            self.message.emit("Không khởi động được Playwright.")
        finally:
            self.loop = None

    @asynccontextmanager
    async def driver(self):
        async with async_playwright() as playwright:
            self.chrome = playwright.chromium
            yield

    async def serve_sessions(self):
        self.ready.emit()
        monitor = asyncio.create_task(self.monitor())
        try:
            await self.stop.wait()
        finally:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
            await self.close_all()

    def submit(self, operation, *args):
        loop = self.loop
        if loop is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(self.schedule, operation, args)

    def schedule(self, operation, args):
        task = asyncio.create_task(operation(*args))
        task.add_done_callback(self.report_job)

    def report_job(self, task):
        if not task.cancelled() and task.exception() is not None:
            self.message.emit("Không thể hoàn tất thao tác với Chrome.")

    def report(self, account, status, detail=""):
        self.last_status[account] = status
        self.status.emit(account, status, detail)

    async def open_batch(self, targets, cap, minimum, maximum):
        await self.closed_all.wait()
        if self.stop.is_set():
            return
        for target in targets:
            if target.account in self.tasks:
                continue
            task = asyncio.create_task(self.open_one(target, cap, minimum, maximum, self.generation))
            self.tasks[target.account] = task
            task.add_done_callback(lambda finished, account=target.account: self.finish_open(account, finished))

    def finish_open(self, account, task):
        if self.tasks.get(account) is task:
            self.tasks.pop(account)
        self.report_job(task)

    async def open_one(self, target, cap, minimum, maximum, generation):
        account = target.account
        closure = self.account_closures.get(account)
        if closure is not None:
            await closure.wait()
        context = self.contexts.get(account)
        try:
            if context is None:
                self.report(account, "Đang chờ")
                while context is None:
                    async with self.launch_lock:
                        if self.closing or generation != self.generation:
                            self.report(account, CLOSED)
                            return
                        if len(self.contexts) < cap:
                            await asyncio.sleep(random.uniform(minimum, maximum))
                            if self.closing or generation != self.generation:
                                self.report(account, CLOSED)
                                return
                            self.report(account, OPENING)
                            context = await self.start_session(target)
                            self.contexts[account] = context
                    if context is None:
                        await asyncio.sleep(.3)
            if self.closing or generation != self.generation:
                return
            status = await self.open_target(context, target)
            self.report(account, status, "Đã mở " + target.email)
        except Error:
            if self.last_status.get(account) != CLOSED:
                self.report(account, ERROR, "Không mở được Chrome hoặc website cho " + target.email +
                            ". Kiểm tra Chrome, mạng và hồ sơ đang sử dụng.")
        except OSError as error:
            self.report(account, ERROR, f"{target.email} · {error}")

    async def start_session(self, target):
        options = {"headless": False}
        if self.executable_path:
            options["executable_path"] = self.executable_path
        else:
            options["channel"] = "chrome"
        context = await self.chrome.launch_persistent_context(str(target.profile), **options)
        context.on("close", lambda _: self.closed(target.account, context))
        return context

    async def open_target(self, context, target):
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(target.url, wait_until="domcontentloaded", timeout=25000)
        await page.bring_to_front()
        context.quick_login_page = page
        context.quick_login_indicator = target.indicator
        return await session_status(page, target.indicator)

    def closed(self, account, context):
        if self.contexts.get(account) is context:
            self.contexts.pop(account)
            if account not in self.account_closures:
                self.report(account, CLOSED)

    async def monitor(self):
        while True:
            for account, context in tuple(self.contexts.items()):
                page = getattr(context, "quick_login_page", None)
                if not context.pages and account not in self.tasks:
                    await context.close()
                elif account not in self.tasks and page is not None and not page.is_closed():
                    if self.last_status.get(account) == ERROR:
                        continue
                    status = await session_status(page, context.quick_login_indicator)
                    if self.contexts.get(account) is context and self.last_status.get(account) != status:
                        self.report(account, status)
            await asyncio.sleep(1)

    async def close(self, account):
        closure = self.account_closures.get(account)
        if closure is not None:
            await closure.wait()
            return
        closure = self.account_closures[account] = asyncio.Event()
        try:
            task = self.tasks.get(account)
            if task is not None and account not in self.contexts:
                # Let an in-flight Chrome launch settle so its context can be closed.
                if self.last_status.get(account) != OPENING:
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            context = self.contexts.get(account)
            if context is not None:
                await context.close()
            self.report(account, CLOSED)
        finally:
            self.account_closures.pop(account)
            closure.set()

    async def delete_profile(self, account, path):
        import shutil

        try:
            await self.close(account)
            if path.exists():
                await asyncio.to_thread(shutil.rmtree, path)
        except (OSError, Error):
            self.removed.emit(account, False)
        else:
            self.removed.emit(account, True)

    async def close_all(self):
        if not self.closed_all.is_set():
            await self.closed_all.wait()
            return
        self.closed_all.clear()
        self.closing = True
        self.generation += 1
        try:
            await asyncio.gather(*(self.close(account) for account in set(self.tasks) | set(self.contexts)),
                                 return_exceptions=True)
        finally:
            self.closing = False
            self.closed_all.set()

    async def shutdown(self):
        self.closing = True
        self.stop.set()

    async def tile(self, left, top, width, height):
        windows = []
        for context in tuple(self.contexts.values()):
            if not context.pages:
                continue
            try:
                protocol = await context.new_cdp_session(context.pages[0])
                window = await protocol.send("Browser.getWindowForTarget")
                windows.append((protocol, window["windowId"]))
            except Error:
                continue
        if not windows:
            self.message.emit("Chưa có cửa sổ Chrome để xếp.")
            return
        columns = math.ceil(math.sqrt(len(windows)))
        rows = math.ceil(len(windows) / columns)
        failed = 0
        for index, (protocol, window_id) in enumerate(windows):
            row, column = divmod(index, columns)
            x0, x1 = width * column // columns, width * (column + 1) // columns
            y0, y1 = height * row // rows, height * (row + 1) // rows
            try:
                await protocol.send("Browser.setWindowBounds", {"windowId": window_id,
                                    "bounds": {"windowState": "normal"}})
                await protocol.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {
                    "left": left + x0, "top": top + y0, "width": x1 - x0, "height": y1 - y0}})
            except Error:
                failed += 1
            finally:
                try:
                    await protocol.detach()
                except Error:
                    pass
        self.message.emit(f"Đã xếp {len(windows) - failed}/{len(windows)} cửa sổ.")
