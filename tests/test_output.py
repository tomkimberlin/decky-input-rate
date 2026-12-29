import asyncio
import math
import os
from pathlib import Path
import struct
import threading
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.modules.setdefault("decky", SimpleNamespace(DECKY_USER_HOME="/no-home",
                                               DECKY_PLUGIN_SETTINGS_DIR="/no-settings"))
import main


def event(us, kind, code, value=0):
    sec, micros = divmod(us, 1_000_000)
    return main.EVENT.pack(sec, micros, kind, code, value)


def motion(rate, start=0, amplitude=20000):
    for i in range(rate):
        t = start + i * 1_000_000 // rate
        x = amplitude if i % 2 else -amplitude
        yield event(t, 3, 0, x) + event(t, 3, 1, -x) + event(t, 0, 0)


class Samples(unittest.TestCase):
    def test_all_requested_rates(self):
        for hz in (500, 1000, 2000, 4000, 8000):
            sample = main.StickSample(123)
            sample.feed(b"".join(motion(hz, start=123)))
            self.assertEqual(sample.best(), hz)

    def test_highest_complete_second_and_bounds(self):
        sample = main.StickSample(0)
        for sec, hz in enumerate([500, 7801, 2000, 8000]):
            sample.feed(b"".join(motion(hz, sec * 1_000_000)))
        self.assertEqual(sample.best(), 7801)

    def test_partial_window_and_idle_noise(self):
        for data in (b"", b"".join(motion(500, amplitude=20)),
                     b"".join(motion(8000))[:main.EVENT.size * 3 * 6000]):
            sample = main.StickSample(0)
            sample.feed(data)
            with self.assertRaisesRegex(main.SampleError, "Circle"):
                sample.best()

    def test_trigger_buttons_and_empty_sync_do_not_count(self):
        sample = main.StickSample(0)
        sample.feed(event(1, 3, 2, 255) + event(1, 1, 304, 1) + event(1, 0, 0))
        sample.feed(event(2, 3, 4, 12345))
        sample.feed(event(2, 0, 0) + event(3, 0, 0))
        self.assertEqual(sum(map(sum, sample.counts)), 1)

    def test_clock_change_before_capture(self):
        sample = main.StickSample(10000)
        sample.feed(event(100, 0, 3))
        sample.feed(b"".join(motion(500, 10000)))
        self.assertEqual(sample.best(), 500)

    def test_dropped_data_invalidates_test(self):
        sample = main.StickSample(0)
        sample.feed(b"".join(motion(500)))
        with self.assertRaisesRegex(main.SampleError, "lost"):
            sample.feed(event(1_010_000, 0, 3))

    def test_filters_devices_and_rejects_multiple_pads(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for i, ids in enumerate((("045e","028e"), ("28de","11ff"), ("28de","11ff"))):
                p = root / f"input{i}"
                (p / "id").mkdir(parents=True)
                (p / f"event{i}").mkdir()
                for key, value in zip(["vendor", "product"], ids):
                    (p / "id" / key).write_text(value)
                if i == 1:
                    self.assertEqual(main.find_pad(root), Path("/dev/input/event1"))
                else:
                    with self.assertRaises(main.SampleError):
                        main.find_pad(root)

    def test_ignores_packet_crossing_start_and_late_drop(self):
        sample = main.StickSample(200)
        sample.feed(event(199, 3, 0, 12345) + event(200, 0, 0))
        sample.feed(b"".join(motion(500, 200)))
        sample.feed(event(3_000_200, 0, 3))
        self.assertEqual(sample.best(), 500)

    def test_right_stick_and_uneven_batches(self):
        sample = main.StickSample(0)
        for i in range(500):
            value = 10000 if i % 2 else -10000
            sample.feed(event(i * 2000, 3, 3, value))
            sample.feed(event(i * 2000, 3, 4, value) + event(i * 2000, 0, 0))
        self.assertEqual(sample.best(), 500)

    def test_drifting_stick_does_not_inflate_other_stick(self):
        sample = main.StickSample(0)
        for i in range(1000):
            t = i * 1000
            if i % 2:
                sample.feed(event(t, 3, 0, 50 if i % 4 == 1 else -50))
            else:
                sample.feed(event(t, 3, 3, 15000 if i % 4 else -15000))
            sample.feed(event(t, 0, 0))
        self.assertEqual(sample.best(), 500)

    def test_flick_plus_jitter_cannot_qualify(self):
        sample = main.StickSample(0)
        sample.feed(b"".join(motion(500, amplitude=60)))
        sample.feed(event(700_000, 3, 0, 30000) + event(700_000, 0, 0))
        self.assertIsNone(sample.rate(4))

    def test_slow_circle_on_either_stick(self):
        for first_axis in (0, 3):
            sample = main.StickSample(0)
            for i in range(250):
                angle = math.pi * i / 250
                t = i * 4000
                sample.feed(event(t, 3, first_axis, int(16000 * math.cos(angle)))
                            + event(t, 3, first_axis + 1, int(16000 * math.sin(angle)))
                            + event(t, 0, 0))
            self.assertEqual(sample.best(), 250)

    def test_final_drain_detects_drop_in_second_batch(self):
        sample = main.StickSample(0)
        with patch("main.os.read", side_effect=[event(1, 0, 0) * 256, event(2_999_999, 0, 3)]):
            with self.assertRaisesRegex(main.SampleError, "lost"):
                main._drain(1, sample)

    def test_absent_and_saturated_queues(self):
        sample = main.StickSample(0)
        with patch("main.os.read", side_effect=BlockingIOError):
            main._drain(1, sample)
        with patch("main.os.read", return_value=event(1, 0, 0) * 256):
            with self.assertRaisesRegex(main.SampleError, "queued"):
                main._drain(1, sample)

    def test_device_reused_after_discovery(self):
        with patch("main.find_pad", return_value=os.devnull), patch("main.fcntl.ioctl",
                return_value=struct.pack("@4H", 3, 0x045e, 0x028e, 0)):
            with self.assertRaisesRegex(main.SampleError, "No virtual"):
                main.capture_stick(threading.Event())

    def test_eof_closes_reader(self):
        read_fd, write_fd = os.pipe()
        os.close(write_fd)
        stream = os.fdopen(read_fd, "rb", buffering=0)
        with patch("main.find_pad", return_value="unused"), patch("builtins.open", return_value=stream), \
                patch("main.fcntl.ioctl", side_effect=[struct.pack("@4H", 3, *main.STEAM_PAD, 1), b""]):
            with self.assertRaisesRegex(main.SampleError, "disconnected"):
                main.capture_stick(threading.Event())
        self.assertTrue(stream.closed)

    def test_rolling_window_catches_motion_between_fixed_seconds(self):
        sample = main.StickSample(0)
        sample.feed(b"".join(motion(8000, start=500_000)))
        self.assertIsNone(sample.rate(4))
        self.assertEqual(sample.rate(6), 8000)
        self.assertIsNone(sample.rate(8))
        self.assertEqual(sample.best(), 8000)

    def test_no_guess_before_a_full_second_and_no_stale_value(self):
        sample = main.StickSample(0)
        sample.feed(b"".join(motion(1000)))
        for q in (0, 1, 2, 3, 5, 12):
            self.assertIsNone(sample.rate(q))
        self.assertEqual(sample.rate(4), 1000)

    def test_each_update_counts_one_rolling_second(self):
        sample = main.StickSample(0)
        sample.feed(b"".join(motion(500)))
        sample.feed(b"".join(motion(2000, start=1_000_000)))
        sample.feed(b"".join(motion(1000, start=2_000_000)))
        self.assertEqual([sample.rate(q) for q in range(4, 13)],
                         [500, 875, 1250, 1625, 2000, 1750, 1500, 1250, 1000])
        self.assertEqual(sample.best(), 2000)


class TestAPI(unittest.IsolatedAsyncioTestCase):
    async def test_error_recovery_and_no_rate_changes(self):
        with patch("main.asyncio.sleep", new=AsyncMock()), patch("main.capture_stick",
                side_effect=[PermissionError(), OSError(), main.SampleError(main.NO_PAD), 7975]):
            plugin = main.Plugin()
            plugin.steam._send = AsyncMock()
            for phrase in ("blocked", "read", "No virtual"):
                self.assertIn(phrase, (await plugin.test_output())["error"])
                self.assertFalse(plugin.testing)
            self.assertEqual(await plugin.test_output(), {"best": 7975})
            plugin.steam._send.assert_not_called()

    async def test_no_overlapping_readers(self):
        plugin = main.Plugin()
        plugin.testing = True
        self.assertIn("already running", (await plugin.test_output())["error"])

    async def test_cancel_stops_reader_before_releasing_guard(self):
        plugin = main.Plugin()
        started, ended = threading.Event(), threading.Event()

        def reader(stop, progress):
            started.set()
            stop.wait(2)
            ended.set()

        with patch("main.asyncio.sleep", new=AsyncMock()), patch("main.capture_stick", new=reader):
            task = asyncio.create_task(plugin.test_output())
            self.assertTrue(await asyncio.to_thread(started.wait, 1))
            self.assertTrue(plugin.testing)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(ended.is_set())
            self.assertFalse(plugin.testing)

    async def test_no_writes_during_measurement(self):
        plugin = main.Plugin()
        plugin.steam.apply = AsyncMock()
        plugin.testing = True
        with patch.object(plugin, "_saved", return_value=125):
            for action in (plugin.set_rate(2000), plugin.restore_rate()):
                self.assertIn("finish", (await action)["error"])
        plugin.steam.apply.assert_not_called()

    async def test_guard_when_rate_change_is_running(self):
        plugin = main.Plugin()
        async with plugin.lock:
            self.assertIn("checking", (await plugin.test_output())["error"])

    async def test_progress_contains_only_session_and_aggregate(self):
        def simulate(stop, progress):
            progress(0, None)
            progress(4, 8000)
            return 8000

        emit = AsyncMock()
        with patch("main.asyncio.sleep", new=AsyncMock()), patch("main.capture_stick", new=simulate), \
                patch.object(main.decky, "emit", emit, create=True):
            self.assertEqual(await main.Plugin().test_output(321), {"best": 8000})
            self.assertEqual([c.args for c in emit.await_args_list],
                             [("stick_progress", 321, 0, None), ("stick_progress", 321, 4, 8000)])

    async def test_invalid_session_cannot_start_capture(self):
        plugin = main.Plugin()
        with patch("main.capture_stick") as reader:
            for value in ("1", True, -1, 2**53):
                self.assertIn("Invalid", (await plugin.test_output(value))["error"])
            reader.assert_not_called()

    async def test_hung_notifications_cannot_block_capture(self):
        started = threading.Event()
        cancelled = asyncio.Event()

        async def slow_emit(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        def capture(stop, progress):
            progress(0, None)
            self.assertTrue(started.wait(1))
            return 1000

        with patch("main.asyncio.sleep", new=AsyncMock()), patch("main.capture_stick", new=capture), \
                patch.object(main.decky, "emit", slow_emit, create=True):
            self.assertEqual(await main.Plugin().test_output(5), {"best": 1000})
            await asyncio.wait_for(cancelled.wait(), timeout=1)
