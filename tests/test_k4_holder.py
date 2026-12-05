"""A Kobra 4 (model 20028) with no ACE: the spool holder and the slot-change alert. Orca Cloud report 2026-12-04,
firmware 1.2.1.3: setting the holder's material failed with "The printer refused the last slot change", and that
alert also showed around Sync to project. No Kobra 4 has been seen by Kobra Control: these tests drive kobra.State
and Service with the reports such a printer sends by the model table (feeder "ace": no head box -1)."""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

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
