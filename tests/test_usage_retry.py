"""Try again on a failed Spoolman booking (usage.UsageMixin.cmd_usage_retry): a use that may have reached Spoolman is
never booked twice. The spool's used weight is read before every send; a retry first reads it again, and a rise of
the booking's grams since means the earlier call did land. Spoolman is an in-memory fake; no network."""

import os
import socket
import sys
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import spoolman as sm  # noqa: E402
import test_usage  # noqa: E402 (its fixtures; not its classes, which unittest would run here again)
import usage  # noqa: E402


class Spoolman(test_usage.FakeSpoolman):
    """Keeps each spool's used weight. `landed`: spools whose next use is applied and then times out."""
    used, landed, refuse, down = {}, set(), set(), False

    def used_weight(self, sid):
        if Spoolman.down:
            raise sm.SpoolmanError("can't reach Spoolman", "unreachable", maybe_applied=False)
        return Spoolman.used.get(sid, 0.0)

    def use_weight(self, sid, grams):
        if sid in Spoolman.refuse:
            raise sm.SpoolmanError("Spoolman said HTTP 400", "rejected", maybe_applied=False)
        if sid in test_usage.FakeSpoolman.fail_on:
            if sid in Spoolman.landed:
                Spoolman.used[sid] = Spoolman.used.get(sid, 0.0) + grams
            raise sm.SpoolmanError("timed out", "unreachable", maybe_applied=True)
        Spoolman.used[sid] = Spoolman.used.get(sid, 0.0) + grams
        test_usage.FakeSpoolman.uses.append((sid, grams))


class Retry(test_usage.LedgerCase):
    def setUp(self):
        super().setUp()
        Spoolman.used, Spoolman.landed, Spoolman.refuse, Spoolman.down = {7: 100.0, 9: 50.0}, set(), set(), False

    def start(self, **kw):
        host = super().start(**kw)
        host.spoolman_factory = Spoolman
        return host

    @staticmethod
    def uses7():
        return [u for u in test_usage.FakeSpoolman.uses if u[0] == 7]

    def failed(self, landed=False, refused=False):
        """A finished print whose slot 0 (spool 7, 2 g) failed to book (slot 1 waits for the next retry)."""
        host = self.start()
        if refused:
            Spoolman.refuse = {7}
        else:
            test_usage.FakeSpoolman.fail_on = {7}
            Spoolman.landed = {7} if landed else set()
        self.remember(host)
        self.feed(host, ("printing", "part.gcode"), ("finished", ""))
        test_usage.FakeSpoolman.fail_on, Spoolman.landed, Spoolman.refuse = set(), set(), set()
        [entry] = host.cmd_usage()["unconfirmed"]
        return host, entry

    def test_a_timeout_that_landed_is_found_not_booked_again(self):
        host, entry = self.failed(landed=True)
        self.assertTrue(entry["retry"])
        self.assertEqual(Spoolman.used[7], 102.0)
        result = host.cmd_usage_retry(entry["id"])
        self.assertEqual(self.uses7(), [], "nothing sent again")
        self.assertEqual(Spoolman.used[7], 102.0)
        self.assertEqual(result["unconfirmed"], [])
        self.assertEqual(result["acknowledged"][-1]["id"], entry["id"])
        self.assertTrue(result["acknowledged"][-1]["found"])

    def test_a_timeout_that_did_not_land_is_booked_once(self):
        host, entry = self.failed()
        result = host.cmd_usage_retry(entry["id"])
        self.assertEqual(self.uses7(), [(7, 2.0)])
        self.assertEqual(Spoolman.used[7], 102.0)
        self.assertEqual(result["unconfirmed"], [])
        self.assertFalse(result["acknowledged"][-1].get("found"))
        self.assertIn("retried_at", result["acknowledged"][-1])
        with self.assertRaises(ValueError):
            host.cmd_usage_retry(entry["id"])   # gone: a second press sends nothing
        self.assertEqual(self.uses7(), [(7, 2.0)])

    def test_a_refusal_is_retried_as_sent_nothing(self):
        host, entry = self.failed(refused=True)
        self.assertTrue(entry["retry"])
        host.cmd_usage_retry(entry["id"])
        self.assertEqual(Spoolman.used[7], 102.0)

    def test_a_retry_that_times_out_again_keeps_the_entry_and_its_new_mark(self):
        host, entry = self.failed()
        test_usage.FakeSpoolman.fail_on, Spoolman.landed = {7}, {7}   # applied, then the answer is lost again
        with self.assertRaises(ValueError) as e:
            host.cmd_usage_retry(entry["id"])
        self.assertIn("may", str(e.exception))
        [kept] = host.cmd_usage()["unconfirmed"]
        self.assertEqual((kept["id"], kept["used_before"]), (entry["id"], 100.0))
        test_usage.FakeSpoolman.fail_on, Spoolman.landed = set(), set()
        host = self.start()                                            # after a restart too
        result = host.cmd_usage_retry(entry["id"])
        self.assertTrue(result["acknowledged"][-1]["found"])
        self.assertEqual(Spoolman.used[7], 102.0, "booked once in all")

    def test_spoolman_down_sends_nothing_and_keeps_the_entry(self):
        host, entry = self.failed()
        Spoolman.down = True
        with self.assertRaises(ValueError):
            host.cmd_usage_retry(entry["id"])
        self.assertEqual(Spoolman.used[7], 100.0)
        self.assertEqual([u["id"] for u in host.cmd_usage()["unconfirmed"]], [entry["id"]])

    def test_no_mark_no_retry(self):
        """A use that may have landed with no weight read before it (an older file, a crash mid-call, a failed
        read) can't be told apart: only "I checked it in Spoolman"."""
        host, entry = self.failed()
        host.ledger.unconfirmed[0] = {**host.ledger.unconfirmed[0], "used_before": None}
        self.assertFalse(host.cmd_usage()["unconfirmed"][0]["retry"])
        with self.assertRaises(ValueError):
            host.cmd_usage_retry(entry["id"])
        self.assertEqual(Spoolman.used[7], 100.0)

    def test_prints_not_seen_finishing_are_not_retried(self):
        host = self.start()
        self.remember(host)
        self.feed(host, ("printing", "part.gcode"))
        host = self.start()
        self.feed(host, ("finished", ""))
        self.assertTrue(host.cmd_usage()["unconfirmed"])
        self.assertFalse(any(u["retry"] for u in host.cmd_usage()["unconfirmed"]))

    def test_a_mark_that_cannot_be_saved_sends_nothing(self):
        host, entry = self.failed()
        with mock.patch.object(usage.LedgerStore, "save", side_effect=OSError("disk full")):
            with self.assertRaises(ValueError):
                host.cmd_usage_retry(entry["id"])
        self.assertEqual(Spoolman.used[7], 100.0)


class MaybeApplied(unittest.TestCase):
    """spoolman.Spoolman.call: whether a failed call may still have been applied (Spooler's rfid.maybe_applied)."""

    def fails(self, error):
        client = sm.Spoolman("http://box:7912", opener=mock.Mock(open=mock.Mock(side_effect=error)))
        with self.assertRaises(sm.SpoolmanError) as e:
            client.use_weight(7, 2.0)
        return e.exception.maybe_applied

    def test_kinds(self):
        http = lambda code: urllib.error.HTTPError("u", code, "x", {}, None)  # noqa: E731
        self.assertTrue(self.fails(socket.timeout("timed out")))
        self.assertTrue(self.fails(urllib.error.URLError(socket.timeout("timed out"))))
        self.assertTrue(self.fails(ConnectionResetError()))
        self.assertTrue(self.fails(http(500)))
        self.assertFalse(self.fails(http(400)))
        self.assertFalse(self.fails(http(404)))
        self.assertFalse(self.fails(urllib.error.URLError(ConnectionRefusedError())))
        self.assertFalse(self.fails(urllib.error.URLError(socket.gaierror())))


if __name__ == "__main__":
    unittest.main()
