"""A cloud printer ("cloud:<id>") that runs Rinkhals at its LAN address: moves, the fan and the camera go through
Rinkhals' Moonraker while prints, files and the ACE stay on Anycubic Cloud. Everything here talks to FakeApi,
FakeKobra and FakeMoonraker on 127.0.0.1: no printer, no Anycubic. Run: python3 -m unittest tests/test_cloud_rinkhals.py -v"""

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import cloud  # noqa: E402
import connection  # noqa: E402
import rinkhals  # noqa: E402
import service  # noqa: E402
from fake_kobra import FakeKobra  # noqa: E402
from fake_moonraker import FakeMoonraker  # noqa: E402
from test_cloud import ACCESS, PRINTER, FakeApi  # noqa: E402
from test_rinkhals import closed_port  # noqa: E402
from test_service import FakeCamera, FakeSpoolman, wait  # noqa: E402

SAVED = [{"id": "a1", "name": "S1", "host": "127.0.0.1", "cloud": "52074"}]


class CloudWithRinkhals(unittest.TestCase):
    def start(self, saved=SAVED, preset_host="", granted=None, port=None):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.broker = FakeKobra().start()
        self.addCleanup(self.broker.stop)
        self.broker.mode_id, self.broker.device_id = "20021", PRINTER["key"]
        self.broker.username, self.broker.password = "user|pcf|someone@example.com|x", "pw"
        patcher = mock.patch.object(cloud, "mqtt_login", lambda token, email, key="": ("pcf_x", self.broker.username, "pw"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.moon = FakeMoonraker().start()
        self.addCleanup(self.moon.stop)
        self.api = FakeApi()
        self.account = cloud.Account(os.path.join(self.dir, "cloud.json"), http=self.api, sleep=lambda s: None)
        self.account.sign_in(ACCESS)
        self.published = []
        self.svc = service.Service(self.published.append, lambda m: None, cert_dir=self.dir, tls=lambda: None,
                                   camera_factory=FakeCamera, relay_factory=FakeCamera, spoolman_factory=FakeSpoolman,
                                   granted=granted)
        self.addCleanup(self.svc.close)
        self.svc.cloud = self.account

        def make(host):
            conn = cloud.CloudConnection(host, self.account, lambda m: None, tls=lambda: None,
                                         mqtt_host=self.broker.host, mqtt_port=self.broker.mqtt_port)
            conn.rinkhals_port = port or self.moon.port
            return conn
        self.svc.cloud_connection = make
        self.svc.set_target(service.Target("cloud:52074", preset_host=preset_host, saved=saved))
        self.conn = self.svc.connections["cloud:52074"]
        wait(lambda: self.conn.connected)

    def run_cmd(self, cmd, **args):
        rid = "r%s%f" % (cmd, time.monotonic())
        self.svc.submit(rid, cmd, args)
        return wait(lambda: next((m for m in self.published if m.get("type") == "reply" and m.get("id") == rid), None))

    def gcodes(self):
        return [r["query"].get("script") for r in self.moon.requests if r["path"] == "/printer/gcode/script"]

    def test_saved_address_runs_rinkhals_moves_fan_and_camera(self):
        self.start()
        wait(lambda: self.conn.view().get("rinkhals_host") == "127.0.0.1")
        data, _ = service.status_data(self.conn.view())
        self.assertEqual(data["transport"], "cloud")   # prints, files and the ACE still go through the cloud
        self.assertTrue(data["can"]["move"])
        self.assertFalse(data["can"]["heat"])          # heating stays off: cloud and Rinkhals flags alike
        self.assertTrue(self.run_cmd("move", axis="x", distance=10)["result"])
        self.assertTrue(self.run_cmd("set_fan", pct=40)["result"])
        self.assertTrue(self.run_cmd("motors_off")["result"])
        self.assertEqual(self.gcodes(), ["G91\nG1 X10.000 F3000", "G90", "M106 S102", "M84"])
        self.assertIn("error", self.run_cmd("set_temp", nozzle=200))
        self.assertFalse(any("M104" in (g or "") or "M140" in (g or "") for g in self.gcodes()))
        self.assertEqual(self.svc._camera_url(), "http://127.0.0.1/webcam/?action=stream")
        self.assertEqual(self.broker.requests, [])     # nothing published on the cloud broker

    def test_preset_address_when_nothing_is_saved(self):
        self.start(saved=(), preset_host="127.0.0.1")
        wait(lambda: self.conn.view().get("rinkhals_host") == "127.0.0.1")

    def test_no_rinkhals_keeps_the_cloud_only(self):
        self.start(port=closed_port())
        self.conn.poll_now()
        data, _ = service.status_data(self.conn.view())
        self.assertNotIn("rinkhals_host", data)
        self.assertFalse(data["can"]["move"])
        self.assertEqual(self.svc._camera_url(), "")
        self.assertIn("error", self.run_cmd("move", axis="x", distance=10))

    def test_an_address_orcaslicer_has_not_allowed_is_never_reached(self):
        self.start(granted=set())
        self.conn.poll_now()
        self.assertNotIn("rinkhals_host", self.conn.view())
        self.assertEqual(self.moon.requests, [])

    def test_rinkhals_going_away_falls_back_to_the_cloud(self):
        self.start()
        wait(lambda: self.conn.view().get("rinkhals_host"))
        self.moon.stop()
        wait(lambda: "rinkhals_host" not in self.conn.view())
        self.assertFalse(service.status_data(self.conn.view())[0]["can"]["move"])

    def test_a_failed_move_ends_the_side_session_at_once(self):
        self.start()
        wait(lambda: self.conn.view().get("rinkhals_host"))
        self.moon.stop()
        self.assertIn("error", self.run_cmd("move", axis="x", distance=10))
        self.assertNotIn("rinkhals_host", self.conn.view())

    def test_commands_never_wait_on_rinkhals(self):
        self.start(saved=[{"id": "a1", "name": "S1", "host": "127.0.0.1", "cloud": "52074"}], port=closed_port())
        threads, tick = [], self.conn._side_tick
        self.conn._side_tick = lambda: threads.append(threading.get_ident()) or tick()
        self.conn.poll_now()   # what pause, print and the ACE orders call on the command's thread
        self.assertNotIn(threading.get_ident(), threads)

    def test_heating_flags_stay_off(self):
        self.assertFalse(rinkhals.HEAT_ENABLED or cloud.PRINT_SETTINGS_ENABLED or cloud.DRYING_ENABLED)
        self.assertTrue(connection.LAN_RECHECK > 0)


if __name__ == "__main__":
    unittest.main()
