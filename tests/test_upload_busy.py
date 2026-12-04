"""Upload while the printer prints, start later: OrcaSlicer's Send through the printer agent, the bridge's Upload, and
Kobra print setup's "Upload only" while the printer is busy. Print and Upload-and-Print stay refused while it prints, and
the file being printed is never overwritten. FakeKobra on 127.0.0.1; no real printer.
Run: python3 -m unittest tests/test_upload_busy.py -v"""

import os
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import test_plugin  # noqa: E402  (installs the fake orca module first)
import fake_orca  # noqa: E402
from test_noagent import gcode_file, slicing_ctx  # noqa: E402
from test_service import wait  # noqa: E402
import plugin  # noqa: E402
import printsetup  # noqa: E402

pa = test_plugin.pa
orca = test_plugin.orca


class Case(test_plugin.Base):
    """test_noagent.PrintSetup's helpers, without running its tests again."""

    def setUp(self):
        super().setUp()
        self.addCleanup(plugin._setups.clear)
        self.fake.reply("file", "listLocal", {"records": []}, code=200)
        self.connect()
        self.path = gcode_file(self.tmp)
        self.booked = []
        self.enterContext(mock.patch.object(plugin._service, "remember_job",
                                            lambda *a, **k: self.booked.append((a, k))))

    def setup(self, answer):
        plugin.get_store().update({"print_dialog": True})
        windows = []

        def create_window(html, on_message=None, on_submit=None, **kw):
            data = test_plugin.json.loads(test_plugin.re.search(r'id="kobra-boot">(.*?)</script>', html, test_plugin.re.S).group(1))["data"]
            windows.append(data)
            return fake_orca.FakeWindow(on_message, on_submit, answer)
        with mock.patch.object(orca.host.ui, "create_window", create_window):
            result = plugin.KobraPrintSetup().execute(slicing_ctx(self.path))
        return result, windows

    def upload(self, start=True):
        return plugin._bridge_upload(self.path, "cube.gcode", 1, start)


class WhilePrinting(Case):
    state = "printing"

    # -- OrcaSlicer's Send through the printer agent
    def test_agent_send_stores_the_file_while_printing(self):
        params = pa.PrintParams(filename=self.path, project_name="cube", plate_index=1)
        updates = []
        code = self.agent.start_send_gcode_to_sdcard(params, lambda *a: updates.append(a), lambda: False, None)
        self.assertEqual(code, 0, updates)
        self.assertEqual(self.fake.uploads[-1]["filename"], "cube.gcode")
        self.assertEqual(self.sent("print", "start"), [])

    def test_agent_send_never_overwrites_the_file_being_printed(self):
        printing = plugin._service.view_for(self.fake.host).get("filename") or "a.gcode"
        with mock.patch.object(plugin._service, "_data",
                               lambda conn, real=plugin._service._data: {**real(conn), "state": "printing", "filename": printing}):
            params = pa.PrintParams(filename=self.path, project_name=printing.rsplit(".", 1)[0], plate_index=1)
            code = self.agent.start_send_gcode_to_sdcard(params, lambda *a: None, lambda: False, None)
        self.assertNotEqual(code, 0)
        self.assertEqual(self.fake.uploads, [])

    # -- the bridge without Kobra print setup
    def test_bridge_upload_stores_the_file_while_printing(self):
        self.assertEqual(self.upload(start=False), {"name": "cube.gcode"})
        self.assertEqual(self.fake.uploads[-1]["filename"], "cube.gcode")
        self.assertEqual(self.sent("print", "start"), [])

    def test_bridge_upload_and_print_is_still_refused_while_printing(self):
        with self.assertRaises(plugin.bridge.Refused) as e:
            self.upload(start=True)
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(self.fake.uploads, [])

    # -- Kobra print setup while the printer prints
    def test_print_setup_offers_upload_only_while_printing(self):
        result, windows = self.setup({"cancelled": True})
        self.assertTrue(windows[0]["printer"].get("upload_only"))
        self.assertFalse(windows[0]["printer"]["can_print"])

    def test_upload_only_then_upload_and_print_stores_without_starting(self):
        result, _ = self.setup({"upload_only": True})
        self.assertEqual(result.status, "success", result.message)
        self.assertIn("Files", result.message)
        self.assertIsNotNone(printsetup.read_setup(self.path))
        answer = self.upload(start=True)   # OrcaSlicer's "Upload and Print": the choice says upload only
        self.assertEqual(answer["name"], "cube.gcode")
        self.assertNotIn("pending", answer)
        self.assertEqual(self.fake.uploads[-1]["filename"], "cube.gcode")
        time.sleep(0.3)
        self.assertEqual((self.sent("print", "start"), self.booked), ([], []))
        self.assertIsNone(plugin._service.bridge_pending_for(self.fake.host))

    def test_upload_only_then_upload_stores_without_starting(self):
        self.assertEqual(self.setup({"upload_only": True})[0].status, "success")
        self.assertEqual(self.upload(start=False), {"name": "cube.gcode"})
        time.sleep(0.3)
        self.assertEqual(self.sent("print", "start"), [])

    def test_upload_only_never_overwrites_the_file_being_printed(self):
        self.assertEqual(self.setup({"upload_only": True})[0].status, "success")
        with mock.patch.object(plugin._service, "_data",
                               lambda conn, real=plugin._service._data: {**real(conn), "state": "printing", "filename": "cube.gcode"}):
            with self.assertRaises(plugin.bridge.Refused):
                self.upload(start=True)
        self.assertEqual(self.fake.uploads, [])

    def test_a_print_answer_while_printing_is_still_refused(self):
        result, _ = self.setup({})
        self.assertEqual(result.status, "success")   # the choice is kept: the printer is checked again at the upload
        with self.assertRaises(plugin.bridge.Refused):
            self.upload(start=True)
        self.assertEqual(self.fake.uploads, [])


class Idle(Case):
    def test_upload_only_is_not_offered_while_idle(self):
        result, windows = self.setup({"cancelled": True})
        self.assertFalse(windows[0]["printer"].get("upload_only"))

    def test_an_upload_only_answer_while_idle_is_refused_not_printed(self):
        result, _ = self.setup({"upload_only": True})
        self.assertNotEqual(result.status, "success")
        self.assertEqual(self.fake.uploads, [])

    def test_the_agents_print_window_never_offers_upload_only(self):
        with mock.patch.object(plugin._service, "_data",
                               lambda conn, real=plugin._service._data: {**real(conn), "state": "printing", "can": {**real(conn)["can"], "print": False}}):
            page = {}
            with mock.patch.object(plugin, "_show_print_dialog",
                                   lambda p, *a, **k: (page.update(p=p), ({"upload_only": True}, a[2]))[1]):
                with self.assertRaises(Exception):
                    plugin.ask_print("cube", 1, printsetup.gcode_summary(self.path), self.fake.host, [-1], [],
                                     {}, lambda: False)
        self.assertNotIn('"upload_only": true', page.get("p", ""))


if __name__ == "__main__":
    unittest.main()
