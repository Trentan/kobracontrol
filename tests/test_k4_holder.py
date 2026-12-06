"""A Kobra 4 (model 20028) with no ACE: the spool holder and the slot-change alert. Orca Cloud report 2026-12-04,
firmware 1.2.1.3: setting the holder's material failed with "The printer refused the last slot change", and that
alert also showed around Sync to project. No Kobra 4 has been seen by Kobra Control: these tests drive kobra.State
and Service with the reports such a printer sends by the model table (feeder "ace": no head box -1)."""

import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import connection  # noqa: E402
import diagnostics  # noqa: E402
import holder  # noqa: E402
import kobra  # noqa: E402
import service  # noqa: E402
from test_edges_service import HOST, FakeConn, attach, bare_service  # noqa: E402

K4 = {"mode_id": "20028", "model": "Anycubic Kobra 4"}


def k4_state():
    """kobra.State of an idle, connected Kobra 4 whose getInfo answers list no box at all (no ACE, no head box)."""
    s = kobra.State("")
    s.connected = True
    s.apply("info/report", {"action": "report", "state": "done", "data": {"state": "free", "project": None}})
    for _ in range(kobra.EMPTY_BOX_REPORTS):
        s.apply("multiColorBox/report", {"action": "getInfo", "state": "success", "data": {"multi_color_box": []}})
    return s


def view_of(state):
    return {**state.view(), **K4}


class HolderWithoutAce(unittest.TestCase):
    def setUp(self):
        self.state = k4_state()
        self.svc, _, _ = bare_service(self)
        self.printer = mock.Mock()
        self.printer.set_ams_slot_info.return_value = True
        self.printer.creds = types.SimpleNamespace(device_id="SN-K4")
        self.conn = FakeConn(view=view_of(self.state), printer=self.printer)
        attach(self.svc, self.conn)

    def test_the_holder_is_one_external_slot(self):
        data, _ = service.status_data(view_of(self.state))
        self.assertEqual(data["mode"], "toolhead")
        self.assertEqual([(s["box_id"], s["index"], s.get("external")) for s in data["slots"]], [(-1, 0, True)])

    def test_no_set_info_for_a_box_the_printer_never_reported(self):
        """The holder slot of a printer without a head box is Kobra Control's own: multiColorBox/setInfo on box -1
        names a box the printer does not have, and the printer answers state "failed"."""
        try:
            self.svc.call(HOST, "slot_set", slot=0, type="PETG", colour="#00FF00")
        except Exception:
            pass   # refusing with a clear reason is fine; sending setInfo for box -1 is not
        sent = [c.args for c in self.printer.set_ams_slot_info.call_args_list]
        self.assertNotIn(-1, [args[0] for args in sent], "setInfo sent for box -1: %r" % sent)

    def test_the_material_is_kept_per_serial_and_shown(self):
        self.assertTrue(self.svc.call(HOST, "slot_set", slot=0, type="petg", colour="#00ff00"))
        self.printer.set_ams_slot_info.assert_not_called()
        held = self.svc.holders.get("SN-K4")
        self.assertEqual(held, {"type": "PETG", "color": [0, 255, 0]})
        self.assertIsNone(self.svc.holders.get("another"))
        slot = service.status_data({**view_of(self.state), "holder": held})[0]["slots"][0]
        self.assertEqual((slot["type"], slot["color"], slot["external"]), ("PETG", [0, 255, 0], True))

    def test_a_reported_head_box_still_takes_set_info(self):
        """A printer that lists box -1 keeps its holder's material itself: setInfo, as before."""
        self.state.apply("multiColorBox/report", {"action": "getInfo", "state": "success", "data": {
            "multi_color_box": [{"id": -1, "slots": [{"index": 0, "status": 5, "type": "PLA", "color": [1, 2, 3]}]}]}})
        self.conn._view = view_of(self.state)
        self.svc.call(HOST, "slot_set", slot=0, type="PETG", colour="#00FF00")
        self.printer.set_ams_slot_info.assert_called_once_with(-1, 0, "PETG", [0, 255, 0])
        self.assertIsNone(self.svc.holders.get("SN-K4"))
        held = {"type": "ABS", "color": [9, 9, 9]}   # never laid over a slot the printer reports
        self.assertEqual(service.status_data({**view_of(self.state), "holder": held})[0]["slots"][0]["type"], "PLA")


class KeptAcrossRestarts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "holder.json")

    def test_survives_a_restart(self):
        holder.Holders(self.path).set("SN1", "PETG", [0, 255, 0])
        self.assertEqual(holder.Holders(self.path).get("SN1"), {"type": "PETG", "color": [0, 255, 0]})

    def test_a_damaged_file_starts_empty(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{nope")
        logs = []
        self.assertIsNone(holder.Holders(self.path, logs.append).get("SN1"))
        self.assertTrue(logs)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "printers": {"SN1": {"type": "PLA", "color": [300, 0, 0]}, "SN2": "x"}}, f)
        self.assertIsNone(holder.Holders(self.path).get("SN1"))

    def test_two_windows_keep_each_others_materials(self):
        """Review round 3: each window cached the whole file and wrote it back, dropping the other window's printer."""
        a, b = holder.Holders(self.path), holder.Holders(self.path)
        self.assertIsNone(a.get("SN-A"))
        self.assertIsNone(b.get("SN-B"))
        a.set("SN-A", "PETG", [0, 255, 0])
        b.set("SN-B", "ABS", [0, 0, 255])
        fresh = holder.Holders(self.path)
        self.assertEqual(fresh.get("SN-A"), {"type": "PETG", "color": [0, 255, 0]})
        self.assertEqual(fresh.get("SN-B"), {"type": "ABS", "color": [0, 0, 255]})
        self.assertEqual(a.get("SN-B"), {"type": "ABS", "color": [0, 0, 255]})   # a sees b's save without a restart

    def test_a_busy_file_keeps_the_material_for_this_session(self):
        h = holder.Holders(self.path)
        with mock.patch.object(holder.filelock, "locked", side_effect=holder.filelock.Busy("busy")):
            with self.assertRaises(OSError):
                h.set("SN1", "PLA", [1, 2, 3])
        self.assertEqual(h.get("SN1"), {"type": "PLA", "color": [1, 2, 3]})

    def test_bounded(self):
        h = holder.Holders(self.path)
        for i in range(holder.MAX_PRINTERS + 5):
            h.set("SN%d" % i, "PLA", [1, 2, 3])
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["printers"]), holder.MAX_PRINTERS)

    def test_the_connection_view_carries_it(self):
        conn = connection.Connection("192.0.2.9", lambda: None, lambda *a: None)
        conn.holders = holder.Holders(self.path)
        conn.holders.set("SN1", "PETG", [0, 255, 0])
        self.assertNotIn("holder", conn.view())   # no printer logged in yet: no serial
        conn.printer = types.SimpleNamespace(creds=types.SimpleNamespace(device_id="SN1"))
        self.assertEqual(conn.view()["holder"]["type"], "PETG")


class RawReports(unittest.TestCase):
    def test_off_by_default_bounded_and_masked(self):
        raw = diagnostics.RawReports()
        raw.note("multiColorBox/report", {"state": "failed"})
        self.assertEqual(raw.lines(), [])
        raw.enabled = True
        raw.note("print/report", {"progress": 1})   # not a type kept
        for i in range(diagnostics.RAW_KEPT + 3):
            raw.note("multiColorBox/report", {"n": i, "pad": "x" * 5000})
        lines = raw.lines()
        self.assertEqual(len(lines), diagnostics.RAW_KEPT)
        self.assertTrue(all(len(line) < diagnostics.RAW_CHARS + 60 for line in lines))
        raw.clear()
        raw.note("properties/report", {"ip": "10.0.0.5", "token": "abcdef123456"})
        text = diagnostics.mask(diagnostics.report([], [], [], raw.lines()))
        self.assertIn("properties/report", text)
        self.assertNotIn("10.0.0.5", text)
        self.assertNotIn("abcdef123456", text)
        self.assertNotIn("Raw printer reports", diagnostics.report([], [], []))


class SlotChangeAlert(unittest.TestCase):
    def test_a_failed_get_info_is_not_a_refused_slot_change(self):
        """A printer without the multiColorBox feature (or a poll it can't answer) reports getInfo as "failed": no slot
        change was made, so the slot-change alert stays off."""
        s = k4_state()
        s.apply("multiColorBox/report", {"action": "getInfo", "state": "failed", "code": 10000, "msg": "failed",
                                         "data": None})
        self.assertFalse(s.view()["box_set_failed"])

    def test_a_refused_set_info_still_raises_the_alert(self):
        s = k4_state()
        s.apply("multiColorBox/report", {"action": "setInfo", "state": "failed", "data": ["multi_color_box", []]})
        self.assertTrue(s.view()["box_set_failed"])


if __name__ == "__main__":
    unittest.main()
