"""Steam Input polling control for Decky. Runs as the logged-in Steam user."""

import asyncio
import os
from pathlib import Path
import re
import tempfile

import decky

INTERVALS = (2000, 1000, 500, 250, 125)
REPLY = re.compile(rb'^(?:\[[^\]\r\n]+\]\s*)?"controller_rate"\s*=\s*"(\d+)"\s*$', re.M)


class Steam:
    def __init__(self, home):
        self.home = Path(home)
        root = self.home / ".steam/root"
        self.remote = root / "ubuntu12_32/steam-runtime/amd64/usr/bin/steam-runtime-steam-remote"
        self.console = root / "logs/console_log.txt"
        self.pipe = self.home / ".steam/steam.pipe"

    async def _send(self, args):
        # Use the runtime's command forwarder. Never start a second Steam client.
        if not self.pipe.is_fifo() or not self.remote.is_file():
            raise OSError("Steam unavailable")
        proc = await asyncio.create_subprocess_exec(
            str(self.remote), *args, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin",
                 "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"})
        try:
            if await asyncio.wait_for(proc.wait(), 3):
                raise OSError("Command failed")
        finally:
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()

    async def query(self):
        # Only read newly appended lines. Never use a cached value after a command.
        with self.console.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            await self._send(["+controller_rate"])
            tail = b""
            for _ in range(40):
                tail = (tail + stream.read(32768))[-65536:]
                matches = REPLY.findall(tail)
                if matches:
                    return int(matches[-1])
                await asyncio.sleep(0.05)
        raise TimeoutError("Steam did not report an interval")

    async def apply(self, us):
        if type(us) is not int or us not in INTERVALS:
            raise ValueError("Unsupported interval")
        await self._send(["+controller_rate", str(us)])
        return await self.query()


class Plugin:
    def __init__(self):
        self.steam = Steam(decky.DECKY_USER_HOME)
        self.preference = Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "active-us"
        self.lock = asyncio.Lock()

    def _saved(self):
        try:
            us = int(self.preference.read_text(encoding="ascii").strip())
            return us if us in INTERVALS else None
        except (OSError, ValueError):
            return None

    def _save(self, us):
        parent = self.preference.parent
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=parent, delete=False) as handle:
            path = Path(handle.name)
        try:
            path.write_text(f"{us}\n", encoding="ascii")
            path.replace(self.preference)
        finally:
            path.unlink(missing_ok=True)

    async def _run(self, requested=None, save=False):
        async with self.lock:
            current = None
            error = None
            try:
                if requested is None:
                    current = await self.steam.query()
                else:
                    current = await self.steam.apply(requested)
                    if current != requested:
                        error = "Steam returned a different interval. Your choice was not saved."
                    elif save:
                        self._save(current)
            except (TimeoutError, asyncio.TimeoutError):
                error = "Steam did not confirm the interval. Try again."
            except OSError:
                error = ("Steam changed the interval but could not save it." if current is not None
                         else "Couldn’t reach Steam. Check that Gaming Mode is running.")
            return {"us": current, "saved": self._saved(), "error": error}

    async def read_rate(self):
        return await self._run()

    async def set_rate(self, us):
        if type(us) is not int or us not in INTERVALS:
            return {"us": None, "saved": self._saved(), "error": "Unsupported interval."}
        return await self._run(us, save=True)

    async def restore_rate(self):
        # Called on frontend load, when Steam is ready. First install is read-only.
        us = self._saved()
        if us is not None:
            return await self._run(us)
        return None
