import asyncio
import random
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.login import CLOSED, ERROR, OPENING


@dataclass(frozen=True)
class Target:
    account: str
    email: str
    profile: Path
    url: str
    proxy: str = ""
    bounds: tuple[int, int, int, int] | None = None


class BrowserManager(QThread):
    status = pyqtSignal(str, str, str)
    message = pyqtSignal(str)
    ready = pyqtSignal()
    removed = pyqtSignal(str, bool)
    geometry_changed = pyqtSignal(str, object)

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
            await self.serve_sessions()
        finally:
            self.loop = None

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

    async def open_batch(self, targets, cap, minimum, maximum, timeout=12, retries=1):
        await self.closed_all.wait()
        if self.stop.is_set():
            return
        for target in targets:
            if target.account in self.tasks:
                continue
            task = asyncio.create_task(self.open_one(target, cap, minimum, maximum, self.generation, timeout, retries))
            self.tasks[target.account] = task
            task.add_done_callback(lambda finished, account=target.account: self.finish_open(account, finished))

    def finish_open(self, account, task):
        if self.tasks.get(account) is task:
            self.tasks.pop(account)
        self.report_job(task)

    async def open_one(self, target, cap, minimum, maximum, generation, timeout, retries):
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
                        if sum(self.last_status.get(key) != CLOSED for key in self.contexts) < cap:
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
            if self.last_status.get(account) == CLOSED:
                self.report(account, OPENING)
            status = await self.open_target(context, target, timeout, retries)
            self.report(account, status, "Đã mở " + target.email)
        except OSError as error:
            self.report(account, ERROR, f"{target.email} · {error}")

    def closed(self, account, context):
        if self.contexts.get(account) is context:
            self.contexts.pop(account)
            if account not in self.account_closures:
                self.report(account, CLOSED)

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
        except OSError:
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
