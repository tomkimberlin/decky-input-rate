"""Steam Input polling control for Decky. Runs as the logged-in Steam user."""

import asyncio
import fcntl
import os
from pathlib import Path
import re
import select
import struct
import tempfile
import threading
import time

import decky

INTERVALS = (2000, 1000, 500, 250, 125)
REPLY = re.compile(rb'^(?:\[[^\]\r\n]+\]\s*)?"controller_rate"\s*=\s*"(\d+)"\s*$', re.M)


# The test observes only Steam's virtual Xbox pad. It never grabs input.
EVENT = struct.Struct("@llHHi")
EVIOCGID = 0x80084502
EVIOCSCLOCKID = 0x400445A0
STEAM_PAD = (0x28DE, 0x11FF)
NO_MOTION = "Circle a stick for 3 seconds."
NO_PAD = "No virtual pad. Check Steam Input."


class SampleError(Exception):
    pass


def find_pad(root=Path("/sys/devices/virtual/input")):
    pads = []
    for path in root.glob("input[0-9]*"):
        try:
            ids = tuple(int((path / "id" / key).read_text(), 16)
                        for key in ("vendor", "product"))
            if ids == STEAM_PAD:
                pads.extend(Path("/dev/input") / e.name for e in path.glob("event[0-9]*")
                            if re.fullmatch(r"event[0-9]+", e.name))
        except (OSError, ValueError):
            continue
    if not pads:
        raise SampleError(NO_PAD)
    if len(pads) > 1:
        raise SampleError("Use one gamepad for this test.")
    return pads[0]


class StickSample:
    """Count changed packets for each stick in rolling one-second windows."""

    def __init__(self, start_us):
        self.start = start_us
        self.changed = 0
        # 50 ms bins allow both 100 ms motion checks and 250 ms refreshes.
        self.counts = [[0] * 60 for _ in range(2)]
        self.limits = [{} for _ in range(12)]

    def feed(self, data):
        for sec, usec, kind, code, value in EVENT.iter_unpack(data):
            elapsed = sec * 1_000_000 + usec - self.start
            if not 0 <= elapsed < 3_000_000:
                self.changed = 0
                continue
            if kind == 0:
                if code == 3:  # SYN_DROPPED
                    raise SampleError("Updates lost. Try again.")
                if code == 0:  # Count both axes of a stick only once per SYN_REPORT.
                    tick = elapsed // 50_000
                    if self.changed & 1:
                        self.counts[0][tick] += 1
                    if self.changed & 2:
                        self.counts[1][tick] += 1
                    self.changed = 0
            elif kind == 3 and code in (0, 1, 3, 4):  # ABS_X/Y, ABS_RX/RY
                self.changed |= 1 if code < 2 else 2
                bounds = self.limits[elapsed // 250_000]
                low, high = bounds.get(code, (value, value))
                if value < low or value > high or code not in bounds:
                    bounds[code] = (value if value < low else low, value if value > high else high)

    def rate(self, quarter):
        if not 4 <= quarter <= 12:
            return None
        limits = self.limits[quarter - 4:quarter]
        best = 0
        for counts, axes in zip(self.counts, ((0, 1), (3, 4))):
            bins = counts[quarter * 5 - 20:quarter * 5]
            if any(bins[i] + bins[i + 1] < 2 for i in range(0, 20, 2)):
                continue
            # Require sustained motion on the same stick. A single flick mixed
            # with drift on the other stick must not yield a speed reading.
            moving = 0
            for bounds in limits:
                if any(a in bounds and bounds[a][1] - bounds[a][0] >= 1024 for a in axes):
                    moving += 1
            if moving < 3:
                continue
            for axis in axes:
                spans = [part[axis] for part in limits if axis in part]
                if spans and max(hi for _, hi in spans) - min(lo for lo, _ in spans) >= 8192:
                    best = max(best, sum(bins))
                    break
        return best or None

    def best(self):
        peak = max(self.rate(q) or 0 for q in range(4, 13))
        if not peak:
            raise SampleError(NO_MOTION)
        return peak


def _drain(fd, sample):
    # Bound the final drain even if the input stream never goes idle.
    size = EVENT.size * 256
    for _ in range(8):
        try:
            data = os.read(fd, size)
        except BlockingIOError:
            return
        if not data:
            raise SampleError("Gamepad disconnected. Retry.")
        sample.feed(data)
        if len(data) < size:
            return
    raise SampleError("Too many queued updates. Retry.")


def _open_input(path, flags):
    return os.open(path, flags | os.O_NONBLOCK | os.O_NOFOLLOW)


def capture_stick(stop, progress=None):
    with open(find_pad(), "rb", buffering=0, opener=_open_input) as pad:
        fd = pad.fileno()
        # A hotplug can recycle the device number between discovery and open.
        if struct.unpack("@4H", fcntl.ioctl(fd, EVIOCGID, bytes(8)))[1:3] != STEAM_PAD:
            raise SampleError(NO_PAD)
        fcntl.ioctl(fd, EVIOCSCLOCKID, struct.pack("@i", time.CLOCK_MONOTONIC))
        poller = select.poll()
        poller.register(fd, select.POLLIN)
        start = time.monotonic_ns() // 1000
        sample = StickSample(start)
        # Wake on input when idle. Batch busy streams without changing event timing.
        # Allow a short drain after the last window for packets already queued.
        deadline = (start + 3_020_000) / 1_000_000
        if progress:
            progress(0, None)
        quarter = 0
        while not stop.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _drain(fd, sample)
                return sample.best()
            # Finish each window before reporting it. The final quarter is
            # included in best() and returned with the normal RPC response.
            due = min(11, int((3.0 - remaining) * 4))
            if progress and due > quarter:
                _drain(fd, sample)
                quarter = due
                progress(quarter, sample.rate(quarter))
            if not poller.poll(min(50, int(remaining * 1000) + 1)):
                continue
            _drain(fd, sample)
            stop.wait(0.0008)
    raise SampleError("Test interrupted. Try again.")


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
        # A rotated or truncated log invalidates our offset. Ask Steam again from
        # the new end so old replies can never stand in for a missing response.
        for _ in range(2):
            with self.console.open("rb") as stream:
                stream.seek(0, os.SEEK_END)
                opened = os.fstat(stream.fileno())
                await self._send(["+controller_rate"])
                tail = b""
                for _ in range(40):
                    current = self.console.stat()
                    if not os.path.samestat(opened, current) or current.st_size < stream.tell():
                        break
                    chunk = stream.read(32768)
                    if chunk:
                        tail = (tail + chunk)[-65536:]
                        matches = REPLY.findall(tail)
                        if matches:
                            return int(matches[-1])
                    await asyncio.sleep(0.05)
                else:
                    break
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
        self.testing = False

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
                handle.write(f"{us}\n".encode("ascii"))
                handle.flush()
                path.replace(self.preference)
            finally:
                path.unlink(missing_ok=True)

    async def _run(self, requested=None, save=False):
        async with self.lock:
            if requested is not None and self.testing:
                return {"us": None, "saved": self._saved(), "error": "Wait for the test to finish."}
            current = None
            error = None
            try:
                if requested is None:
                    current = await self.steam.query()
                else:
                    current = await self.steam.apply(requested)
                    if current != requested:
                        error = "Steam kept a different rate. Try again."
                    elif save:
                        self._save(current)
            except (TimeoutError, asyncio.TimeoutError):
                error = "Steam did not confirm the interval. Try again."
            except OSError:
                error = ("Steam changed the interval but could not save it." if current is not None
                         else "Couldn’t reach Steam. Check that Gaming Mode is running.")
            return {"us": current, "saved": self._saved(), "error": error}

    async def test_output(self, token=0):
        if type(token) is not int or not 0 <= token < 2**53:
            return {"error": "Invalid test ID."}
        if self.testing:
            return {"error": "A test is already running."}
        if self.lock.locked():
            return {"error": "Still checking the rate. Retry."}
        self.testing = True
        try:
            # Return focus to the game first. Send only aggregate counts to Decky.
            await asyncio.sleep(0.7)
            stop = threading.Event()
            loop = asyncio.get_running_loop()

            # At most twelve sends. A stalled toast must never outlive its test.
            notifications = []

            def progress(quarter, rate):
                if token and not stop.is_set():
                    message = decky.emit("stick_progress", token, quarter, rate)
                    notifications.append(asyncio.run_coroutine_threadsafe(message, loop))

            reader = asyncio.create_task(asyncio.to_thread(capture_stick, stop, progress))
            try:
                return {"best": await asyncio.shield(reader)}
            except asyncio.CancelledError:
                stop.set()
                await asyncio.gather(reader, return_exceptions=True)
                raise
            finally:
                for notification in notifications:
                    notification.cancel()
        except SampleError as exc:
            return {"error": str(exc)}
        except PermissionError:
            return {"error": "SteamOS blocked gamepad access."}
        except OSError:
            return {"error": "Couldn’t read the virtual pad."}
        finally:
            self.testing = False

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
