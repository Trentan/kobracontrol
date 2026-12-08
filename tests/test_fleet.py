"""The Printers tab (fleet.py): every saved printer's card, LAN connections held only while the tab asks, one camera
picture per printer at most two at a time, the cloud from two account calls, Pause/Resume/Stop on a listed printer only.
Fakes only: no printer, no Anycubic, no ffmpeg. Run: python3 -m unittest tests/test_fleet.py -v"""

import os
import subprocess
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import camera  # noqa: E402
import cloud  # noqa: E402
import fleet  # noqa: E402
import kobra  # noqa: E402
import test_edges_plugin  # noqa: E402,F401  (installs the fake orca module first)
import plugin  # noqa: E402

JPEG = b"\xff\xd8JPEG\xff\xd9"
LAN_VIEW = {"connected": True, "state": "printing", "filename": "benchy.gcode", "progress": 42, "remaining_s": 1200,
            "nozzle_temp": 210.4, "nozzle_target": 210, "bed_temp": 60, "bed_target": 60,
            "camera_url": "http://192.0.2.5:18088/flv", "camera_url_rev": 1}


class FakePrinter:
    def __init__(self):
        self.captures = 0

    def start_camera(self):
        self.captures += 1


class FakeConn:
    def __init__(self, host, view):
        self.host, self._view, self.error = host, view, "" if view.get("connected") else "timed out"
        self.printer = FakePrinter() if view.get("connected") else None
        self.listeners = []

    def view(self):
        return dict(self._view)

    def add_listener(self, fn):
        self.listeners.append(fn)

    def remove_listener(self, fn):
        self.listeners.remove(fn)


class FakeRequirements:
    def ffmpeg(self):
        return sys.executable   # any executable file: the snapshot itself is faked


class FakeAccount:
    def __init__(self, printers, projects):
        self._printers, self._projects, self.calls, self.orders = printers, projects, 0, []

    def printers(self):
        self.calls += 1
        return self._printers

    def active_projects(self):
        self.calls += 1
        return self._projects

    def control(self, pid, action):
        self.orders.append((pid, action))


class FakeService:
    def __init__(self, views, account=None):
        self.views, self.cloud, self.target = views, account, None
        self.requirements, self.opened, self.released, self.calls = FakeRequirements(), {}, [], []

    def connection(self, host):
        if host not in self.views:
            raise kobra.KobraError("no")
        return self.opened.setdefault(host, FakeConn(host, self.views[host]))

    def release(self, host):
        self.released.append(host)

    def call(self, host, command, **args):
        self.calls.append((host, command))


def rows(*specs):
    return [{"id": i, "name": n, "host": h, "active": a, "connected": False, "state": "", "progress": None, "filename": ""}
            for i, n, h, a in specs]


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class Cards(unittest.TestCase):
    def test_lan_card_shows_the_job_only_while_there_is_one(self):
        card = fleet.lan_card({"id": "a"}, LAN_VIEW)
        self.assertEqual((card["state"], card["filename"], card["progress"], card["left"]), ("printing", "benchy.gcode", 42, 1200))
        self.assertEqual(card["nozzle"], {"temp": 210.4, "target": 210})
        idle = fleet.lan_card({"id": "a"}, {**LAN_VIEW, "state": "finished"})
        self.assertEqual((idle["filename"], idle["progress"], idle["left"]), ("", None, None))
        off = fleet.lan_card({"id": "a"}, None, "timed out")
        self.assertEqual((off["online"], off["state"], off["error"], off["nozzle"]), (False, "offline", "timed out", None))

    def test_cloud_card_from_the_list_entry_and_the_job(self):
        entry = {"id": 7, "name": "K2", "device_status": 1,
                 "parameter": {"curr_nozzle_temp": 200, "target_nozzle_temp": 205, "curr_hotbed_temp": 55, "target_hotbed_temp": 60}}
        job = {"printer_id": 7, "print_status": 1, "pause": 0, "progress": 30, "remain_time": 25, "gcode_name": "cube.gcode"}
        card = fleet.cloud_card({"id": "c", "name": "K2", "host": "cloud:7"}, entry, job)
        self.assertEqual((card["cloud"], card["state"], card["filename"], card["progress"], card["left"]), (True, "printing", "cube.gcode", 30, 1500))
        self.assertEqual(card["bed"], {"temp": 55, "target": 60})
        self.assertEqual(fleet.cloud_card({"id": "c", "name": "K2", "host": "cloud:7"}, entry, {**job, "pause": 1})["state"], "paused")
        self.assertEqual(fleet.cloud_card({"id": "c", "name": "K2", "host": "cloud:7"}, entry, None)["state"], "idle")
        offline = fleet.cloud_card({"id": "c", "name": "K2", "host": "cloud:7"}, {**entry, "device_status": 2}, None)
        self.assertEqual((offline["online"], offline["state"]), (False, "offline"))
        self.assertIn("K2", offline["error"])
        gone = fleet.cloud_card({"id": "c", "name": "K2", "host": "cloud:7"}, None, None)
        self.assertFalse(gone["online"])


class Summary(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.account = FakeAccount([{"id": 7, "name": "K2", "device_status": 1}], {"7": {"print_status": 1, "progress": 5, "gcode_name": "x.gcode"}})
        self.svc = FakeService({"192.0.2.5": LAN_VIEW, "192.0.2.6": {"connected": False}}, self.account)
        self.snaps = []
        self.fleet = fleet.Fleet(self.svc, lambda m: None, snapshot=self._snap, clock=self.clock)
        self.addCleanup(self.fleet.let_go)
        self.rows = rows(("a", "Shop", "192.0.2.5", True), ("b", "Garage", "192.0.2.6", False), ("c", "K2", "cloud:7", False))

    def _snap(self, url, exe):
        self.snaps.append(url)
        return JPEG

    def test_every_saved_printer_has_a_card_in_order(self):
        cards = self.fleet.summary(self.rows, camera_on=False)
        self.assertEqual([(c["id"], c["online"], c["state"]) for c in cards],
                         [("a", True, "printing"), ("b", False, "offline"), ("c", True, "printing")])
        self.assertEqual(cards[1]["error"], "timed out")
        self.assertEqual(sorted(self.svc.opened), ["192.0.2.5", "192.0.2.6"], "only the saved LAN printers")

    def test_the_cloud_is_asked_twice_for_all_its_printers_and_not_again_for_a_while(self):
        self.fleet.summary(self.rows, camera_on=False)
        self.fleet.summary(self.rows, camera_on=False)
        self.assertEqual(self.account.calls, 2)
        self.clock.t += fleet.CLOUD_EVERY
        self.fleet.summary(self.rows, camera_on=False)
        self.assertEqual(self.account.calls, 4)

    def test_cloud_off_says_so_on_its_cards(self):
        self.svc.cloud = None
        card = self.fleet.summary(self.rows, camera_on=False)[2]
        self.assertFalse(card["online"])
        self.assertIn("Anycubic Cloud is off", card["error"])

    def test_held_connections_are_let_go_when_the_tab_hides(self):
        self.fleet.summary(self.rows, camera_on=False)
        conn = self.svc.opened["192.0.2.5"]
        self.assertEqual(len(conn.listeners), 1, "held open for the tab")
        self.fleet.let_go()
        self.assertEqual(conn.listeners, [])
        self.assertEqual(sorted(self.svc.released), ["192.0.2.5", "192.0.2.6"])

    def test_a_printer_removed_from_the_list_is_let_go(self):
        self.fleet.summary(self.rows, camera_on=False)
        self.fleet.summary(self.rows[:1], camera_on=False)
        self.assertEqual(self.svc.released, ["192.0.2.6"])

    def test_nobody_asking_lets_go_after_the_hold(self):
        self.fleet.summary(self.rows, camera_on=False)
        self.clock.t += fleet.HOLD_S
        self.assertTrue(wait_for(lambda: len(self.svc.released) == 2, 3.0))

    def test_lan_picture_comes_from_one_frame_and_is_renewed_only_after_a_while(self):
        first = self.fleet.summary(self.rows)[0]
        self.assertIsNone(first["image"], "the first ask starts the grab")
        self.assertTrue(wait_for(lambda: self.snaps))
        self.assertTrue(wait_for(lambda: self.fleet.summary(self.rows)[0]["image"] is not None))
        self.assertTrue(self.fleet.summary(self.rows)[0]["image"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(self.snaps, ["http://192.0.2.5:18088/flv"])
        self.assertEqual(self.svc.opened["192.0.2.5"].printer.captures, 1, "the stream is asked for once")
        self.clock.t += fleet.SNAP_EVERY
        self.fleet.summary(self.rows)
        self.assertTrue(wait_for(lambda: len(self.snaps) == 2))

    def test_at_most_two_pictures_at_once(self):
        gate, running, peak = threading.Event(), [0], [0]
        lock = threading.Lock()

        def slow(url, exe):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            gate.wait(2)
            with lock:
                running[0] -= 1
            return JPEG
        hosts = ["192.0.2.%d" % i for i in range(10, 15)]
        self.svc.views.update({h: {**LAN_VIEW, "camera_url": "http://%s/flv" % h} for h in hosts})
        self.fleet.snapshot = slow
        self.fleet.summary(rows(*[(h, h, h, False) for h in hosts]))
        time.sleep(0.2)
        gate.set()
        self.assertTrue(wait_for(lambda: all(self.fleet._images.get(h, (0, None))[1] for h in hosts)))
        self.assertEqual(peak[0], fleet.SNAP_WORKERS)

    def test_cloud_job_picture_only_from_a_known_host(self):
        fetched = []
        self.fleet.https = lambda m, host, path, h, b, t: fetched.append(host) or (200, b"\x89PNG\r\n\x1a\nxx")
        self.account._projects["7"]["img"] = "https://elsewhere.example/p.png"
        self.fleet.summary(self.rows)
        self.account._projects["7"]["img"] = "https://cloud-slice-prod.s3.us-east-2.amazonaws.com/p/x.png?X-Amz-Signature=s"
        self.clock.t += fleet.CLOUD_EVERY
        self.fleet.summary(self.rows)
        self.assertTrue(wait_for(lambda: fetched))
        self.assertEqual(fetched, ["cloud-slice-prod.s3.us-east-2.amazonaws.com"])
        self.assertIn("cloud-slice-prod.s3.us-east-2.amazonaws.com", plugin.cloud_hosts(), "asked for with the other cloud hosts")
        self.assertTrue(wait_for(lambda: (self.fleet.summary(self.rows)[2]["image"] or "").startswith("data:image/png")))


class Actions(unittest.TestCase):
    def setUp(self):
        self.account = FakeAccount([], {})
        self.svc = FakeService({}, self.account)
        self.fleet = fleet.Fleet(self.svc, lambda m: None)
        self.rows = rows(("a", "Shop", "192.0.2.5", True), ("c", "K2", "cloud:7", False))

    def test_lan_goes_through_the_service_command_and_cloud_through_the_account(self):
        self.assertEqual(self.fleet.act(self.rows, "a", "pause"), {"id": "a", "action": "pause"})
        self.fleet.act(self.rows, "c", "stop")
        self.assertEqual(self.svc.calls, [("192.0.2.5", "pause")])
        self.assertEqual(self.account.orders, [("7", "stop")])

    def test_only_listed_printers_and_known_actions(self):
        with self.assertRaises(ValueError):
            self.fleet.act(self.rows, "zzz", "pause")
        with self.assertRaises(ValueError):
            self.fleet.act(self.rows, "a", "home")
        self.assertEqual((self.svc.calls, self.account.orders), ([], []))


class Snapshot(unittest.TestCase):
    def test_one_frame_from_ffmpeg_with_frames_1(self):
        seen = []

        def popen(cmd, **kw):
            seen.append(cmd)
            script = "import sys; sys.stdout.buffer.write(b'junk\\xff\\xd8A\\xff\\xd9\\xff\\xd8B\\xff\\xd9')"
            return subprocess.Popen([sys.executable, "-c", script], **kw)
        self.assertEqual(camera.snapshot("http://192.0.2.5/flv", "ffmpeg", popen=popen), b"\xff\xd8A\xff\xd9")
        self.assertEqual(seen[0][-3:], ["-frames:v", "1", "pipe:1"])

    def test_a_stream_that_never_answers_is_killed(self):
        def popen(cmd, **kw):
            return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **kw)
        started = time.monotonic()
        self.assertIsNone(camera.snapshot("http://192.0.2.5/flv", "ffmpeg", timeout=0.3, popen=popen))
        self.assertLess(time.monotonic() - started, 5)


class AccountProjects(unittest.TestCase):
    def test_one_call_gives_each_printers_newest_open_job(self):
        acc = cloud.Account.__new__(cloud.Account)
        acc.call = lambda method, path, body=None: {"data": [
            {"printer_id": 7, "print_status": 1, "id": 3}, {"printer_id": 7, "print_status": 1, "id": 2},
            {"printer_id": 8, "print_status": 2, "id": 1}, {"printer_id": 9, "print_status": 4, "id": 9}]}
        self.assertEqual({k: v["id"] for k, v in acc.active_projects().items()}, {"7": 3, "9": 9})
        self.assertEqual(acc.active_project(7)["id"], 3)
        self.assertIsNone(acc.active_project(8))


class PluginMessage(unittest.TestCase):
    """plugin.py's "fleet" message: cards, actions and hidden, each answered from its own thread with the saved rows."""

    def test_the_page_message_reaches_the_fleet_and_is_answered(self):
        from unittest import mock

        class Case(test_edges_plugin.PageCase):
            def runTest(inner):
                fake = mock.Mock()
                fake.summary.return_value = [{"id": "a"}]
                fake.act.return_value = {"id": "a", "action": "pause"}
                inner.patch(plugin, "printers_fleet", lambda svc: fake)
                inner.patch(plugin, "printer_summaries", lambda: [{"id": "a", "host": "cloud:7"}])
                for i, msg in enumerate(({"type": "fleet"}, {"type": "fleet", "printer": "a", "action": "pause"},
                                         {"type": "fleet", "hidden": True}, {"type": "fleet", "camera": False})):
                    inner.page.handle({**msg, "id": i})
                    self.assertTrue(wait_for(lambda: inner.replies(i)), msg)
                self.assertEqual([r.get("result") for r in inner.replies() if r["id"] < 10],
                                 [{"printers": [{"id": "a"}]}, {"id": "a", "action": "pause"}, {}, {"printers": [{"id": "a"}]}])
                used = []
                inner.patch(plugin, "use_printer", lambda pid: used.append(pid) or pid == "a")
                inner.page.handle({"type": "fleet", "printer": "a", "use": True, "id": 10})
                inner.page.handle({"type": "fleet", "printer": "zz", "use": True, "id": 11})
                self.assertTrue(wait_for(lambda: inner.replies(10) and inner.replies(11)))
                self.assertEqual(inner.replies(10)[0]["result"], {"id": "a"})
                self.assertIn("not in Settings > Printers", inner.replies(11)[0]["error"])
                self.assertEqual(sorted(used), ["a", "zz"])
                fake.act.assert_called_once_with([{"id": "a", "host": "cloud:7"}], "a", "pause")
                fake.let_go.assert_called_once_with()
                self.assertEqual([c.args[1] for c in fake.summary.call_args_list], [True, False])
        result = unittest.TestResult()
        Case().run(result)
        self.assertEqual(result.errors + result.failures, [])


if __name__ == "__main__":
    unittest.main()
