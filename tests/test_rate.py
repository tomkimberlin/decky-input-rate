import asyncio
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.modules["decky"] = SimpleNamespace(DECKY_USER_HOME="/no-home",
                                      DECKY_PLUGIN_SETTINGS_DIR="/no-settings")
import main


class RateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.plugin = main.Plugin()
        self.plugin.preference = root / "settings/active-us"
        self.steam = self.plugin.steam = main.Steam(root)
        self.steam.console.parent.mkdir(parents=True)
        self.steam.console.write_bytes(b'[then] "controller_rate" = "1000"\r\n')
        self.current = 2000
        self.sent = []

        async def fake_send(args):
            self.sent.append(args)
            if len(args) == 2:
                self.current = int(args[1])
            else:
                with self.steam.console.open("ab") as out:
                    out.write(b'[now] unrelated message\n')
                    out.write(f'[now] "controller_rate" = "{self.current}"\r\n'.encode())
        self.steam._send = fake_send

    async def test_first_load_reads_without_setting(self):
        self.assertIsNone(await self.plugin.restore_rate())
        self.assertEqual((await self.plugin.read_rate())["us"], 2000)
        self.assertEqual(self.sent, [["+controller_rate"]])
        self.assertFalse(self.plugin.preference.exists())

    async def test_five_rates_and_restore(self):
        for us in main.INTERVALS:
            state = await self.plugin.set_rate(us)
            self.assertEqual(state, {"us": us, "saved": us, "error": None})
            self.assertEqual(self.sent[-2:], [["+controller_rate", str(us)], ["+controller_rate"]])
        self.current = 2000
        self.assertEqual((await self.plugin.restore_rate())["us"], 125)
        self.assertEqual(self.current, 125)

    async def test_invalid_inputs_never_reach_steam(self):
        for value in [True, None, "125", 0, 999, 125.0, ["125"], "125 +quit"]:
            self.assertIsNotNone((await self.plugin.set_rate(value))["error"])
        self.assertEqual(self.sent, [])

    async def test_old_log_lines_do_not_confirm_a_change(self):
        self.steam._send = AsyncMock()
        with patch("main.asyncio.sleep", new=AsyncMock()):
            state = await self.plugin.set_rate(1000)
        self.assertIsNone(state["us"])
        self.assertIsNotNone(state["error"])
        self.assertFalse(self.plugin.preference.exists())

    async def test_mismatch_keeps_last_good_selection(self):
        await self.plugin.set_rate(250)
        self.steam.apply = AsyncMock(return_value=2000)
        state = await self.plugin.set_rate(125)
        self.assertEqual((state["us"], state["saved"]), (2000, 250))
        self.assertIsNotNone(state["error"])

    async def test_bad_saved_value_and_unavailable_steam(self):
        await self.plugin.set_rate(500)
        self.plugin.preference.write_text("0 +quit")
        self.sent.clear()
        await self.plugin.restore_rate()
        self.assertEqual(self.sent, [])
        self.steam._send = AsyncMock(side_effect=OSError)
        self.assertIsNotNone((await self.plugin.read_rate())["error"])

    async def test_concurrent_requests_stay_in_order(self):
        results = await asyncio.gather(self.plugin.set_rate(1000), self.plugin.set_rate(125))
        self.assertEqual([r["us"] for r in results], [1000, 125])
        self.assertEqual(self.plugin._saved(), 125)

    async def test_rotation_retries_without_returning_stale_reply(self):
        async def rotate(args):
            self.sent.append(args)
            p = self.steam.console
            if len(self.sent) == 1:
                p.rename(p.with_suffix(".old"))
                p.write_bytes(b'[old] "controller_rate" = "250"\n')
            else:
                with p.open("ab") as f:
                    f.write(b'[new] "controller_rate" = "125"\n')
        self.steam._send = rotate
        self.assertEqual((await self.plugin.read_rate())["us"], 125)
        self.assertEqual(self.sent, [["+controller_rate"], ["+controller_rate"]])

    async def test_partial_response_and_unrelated_messages(self):
        p = self.steam.console
        async def split(args):
            with p.open("ab") as f:
                f.write(b'[new] "controller_rate" = "5')
        async def finish(_delay):
            with p.open("ab") as f:
                f.write(b'00"\r\n[log] invalid "controller_rate" = "250"\n')
        self.steam._send = split
        with patch("main.asyncio.sleep", new=finish):
            self.assertEqual((await self.plugin.read_rate())["us"], 500)

    async def test_failed_persistence_preserves_old_file(self):
        await self.plugin.set_rate(125)
        with patch.object(Path, "replace", side_effect=OSError):
            result = await self.plugin.set_rate(2000)
        self.assertEqual(result["saved"], 125)
        self.assertEqual(result["us"], 2000)
        self.assertIn("save", result["error"])
        self.assertEqual(list(self.plugin.preference.parent.iterdir()), [self.plugin.preference])

    async def test_failed_read_keeps_preference_and_sends_no_write(self):
        await self.plugin.set_rate(125)
        self.steam._send = AsyncMock(side_effect=OSError)
        result = await self.plugin.read_rate()
        self.assertEqual(result["saved"], 125)
        self.assertIsNone(result["us"])
        self.steam._send.assert_awaited_once_with(["+controller_rate"])
