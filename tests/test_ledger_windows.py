"""Two OrcaSlicer windows on one storage folder share usage_ledger.json: each has its own Ledger, so a save must
merge with what the other window wrote, and a finished print is booked by one window only."""

import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import usage  # noqa: E402
from test_usage import PRINTER, FakeSpoolman, LedgerCase  # noqa: E402


def unconfirmed(id_):
    return {"id": id_, "at": 1.0, "spool": 7, "grams": 2.0, "slot": 0, "file": "a.gcode"}


class TwoWindowTests(LedgerCase):
    def paths(self):
        return sorted(j["path"] for j in self.saved()["jobs"])

    def test_jobs_added_in_both_windows_are_both_saved(self):
        a, b = self.start(), self.start()
        self.remember(a, "a.gcode")
        self.remember(b, "b.gcode")
        self.assertEqual(self.paths(), ["a.gcode", "b.gcode"])
        self.remember(a, "c.gcode")
        self.assertEqual(self.paths(), ["a.gcode", "b.gcode", "c.gcode"])

    def test_acknowledging_in_one_window_keeps_the_others_entries(self):
        a = self.start()
        a.ledger.unconfirmed_use(unconfirmed("u1"))
        b = self.start()
        self.remember(a, "a.gcode")
        a.ledger.unconfirmed_use(unconfirmed("u2"))
        b.cmd_usage_ack("u1")
        doc = self.saved()
        self.assertEqual([j["path"] for j in doc["jobs"]], ["a.gcode"])
        self.assertEqual([u["id"] for u in doc["unconfirmed"]], ["u2"])
        self.assertEqual([u["id"] for u in doc["acknowledged"]], ["u1"])
        self.remember(a, "c.gcode")   # a still holds u1 as unconfirmed: it must not come back
        doc = self.saved()
        self.assertEqual([u["id"] for u in doc["unconfirmed"]], ["u2"])
        self.assertEqual([u["id"] for u in doc["acknowledged"]], ["u1"])
        self.assertEqual(self.paths(), ["a.gcode", "c.gcode"])

    def test_a_job_removed_by_its_window_stays_removed_after_the_other_saves(self):
        a = self.start()
        self.remember(a, "a.gcode")
        b = self.start()                                  # b read a's job too
        self.feed(a, ("printing", "a.gcode"), ("cancelled", ""))
        self.assertEqual(self.saved()["jobs"], [])
        self.remember(b, "b.gcode")
        self.assertEqual(self.paths(), ["b.gcode"])
        c = self.start()                                  # b never held c's job
        self.remember(c, "c.gcode")
        self.feed(c, ("printing", "c.gcode"), ("cancelled", ""))
        self.remember(b, "d.gcode")
        self.assertEqual(self.paths(), ["b.gcode", "d.gcode"])

    def test_a_finished_job_both_windows_hold_is_booked_once(self):
        a = self.start()
        self.remember(a)
        b = self.start()
        self.feed(a, ("printing", "part.gcode"))
        self.feed(b, ("printing", "part.gcode"))
        self.feed(a, ("finished", ""))
        self.feed(b, ("finished", ""))
        self.assertEqual(sorted(FakeSpoolman.uses), [(7, 2.0), (9, 3.0)])
        self.assertEqual(self.saved()["jobs"], [])

    def test_both_windows_seeing_the_finish_before_either_books_book_once(self):
        a = self.start()
        self.remember(a)
        b = self.start()
        self.feed(a, ("printing", "part.gcode"))
        self.feed(b, ("printing", "part.gcode"))
        taken = [(h, j, o) for h in (a, b) for j, o in h.ledger.observe(PRINTER, "finished", "")]
        self.assertEqual([(h, o) for h, _, o in taken], [(a, "book")])
        for h, job, outcome in taken:
            h._settle(job, outcome)
        self.assertEqual(sorted(FakeSpoolman.uses), [(7, 2.0), (9, 3.0)])
        self.assertEqual(b.ledger.pending(), [])

    def test_a_retry_due_in_both_windows_is_booked_once(self):
        a = self.start()
        self.remember(a)
        b = self.start()
        self.feed(a, ("printing", "part.gcode"))
        self.feed(b, ("printing", "part.gcode"))
        FakeSpoolman.unreachable = True
        self.feed(a, ("finished", ""))
        self.feed(b, ("finished", ""))
        FakeSpoolman.unreachable = False
        later = usage.time.time() + usage.RETRY_AFTER + 1
        with mock.patch.object(usage.time, "time", return_value=later):
            a.retry_due()
            b.retry_due()
        self.assertEqual(sorted(FakeSpoolman.uses), [(7, 2.0), (9, 3.0)])

    def test_a_job_another_window_took_mid_booking_is_not_booked_again(self):
        """Review r2 (Gemini): begin_use said False for a job another window had removed or claimed, and _book took
        that for a failed save: retry_later wrote the job back and Try again booked the print a second time."""
        a = self.start()
        self.remember(a)
        self.feed(a, ("printing", "part.gcode"))
        taken = a.ledger.observe(PRINTER, "finished", "")
        self.assertEqual([o for _, o in taken], ["book"])
        doc = self.saved()
        doc["jobs"] = []   # another window booked it and removed it meanwhile
        Path(self.path).write_text(json.dumps(doc), encoding="utf-8")
        a._book(taken[0][0])
        self.assertEqual(FakeSpoolman.uses, [])
        self.assertEqual(self.saved()["jobs"], [])
        later = usage.time.time() + usage.RETRY_AFTER + 1
        with mock.patch.object(usage.time, "time", return_value=later):
            a.retry_due()
        self.assertEqual(FakeSpoolman.uses, [])
        self.assertFalse([n for n in a.notices if "waits" in n])

    def test_temporary_names_differ_between_processes(self):
        store = usage.LedgerStore(self.path)
        names = []
        for pid in (111, 222):
            with mock.patch.object(os, "getpid", return_value=pid), \
                    mock.patch.object(os, "replace", wraps=os.replace) as replace:
                store.save([], [])
            names.append(replace.call_args[0][0])
        self.assertNotEqual(names[0], names[1])
        self.assertEqual({os.path.dirname(n) for n in names}, {self.folder})


if __name__ == "__main__":
    unittest.main()
