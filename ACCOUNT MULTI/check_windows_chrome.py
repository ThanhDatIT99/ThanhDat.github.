import asyncio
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
                        "--disable-background-mode", "--new-window", "about:blank",
                    ]
            assert sessions[0].process.pid != sessions[1].process.pid
        finally:
            for session in sessions:
                await session.close()

asyncio.run(check())
