"""The Anycubic Cloud camera (cloud_camera.py) against tests/test_cloud.FakeApi: nothing reaches Anycubic, Agora or AWS.
Run: python3 -m unittest tests/test_cloud_camera.py -v"""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import bridge  # noqa: E402
import cloud  # noqa: E402
import cloud_camera  # noqa: E402
import pagehost  # noqa: E402
import service  # noqa: E402
from test_cloud import ACCESS, FakeApi  # noqa: E402
from test_service import FakeCamera, FakeSpoolman  # noqa: E402

SECRET = "007eJxSecretRtcToken"
ORDER_DATA = {"shengwang": {"appid": "app1", "channel": "ch1", "rtc_token": SECRET, "client_uid": 4242,
                            "encryption_mode": "AES_128_GCM2", "encryption_key": "k3y", "encryption_kdf_salt": "c2FsdA=="},
              "shengwang_device": {"uid": 9}, "token": {"region": "us-east-2", "tmpSecretId": "id", "tmpSecretKey": "sk",
                                                         "sessionToken": "st"}}
HOME = "/v5/printer/home?printer_id=52074"


class Helpers(unittest.TestCase):
    def test_features_list_or_object(self):
        self.assertEqual(cloud_camera.features([{"name": "shengwang_rdt_support", "value": 1}, {"name": "x", "value": 0}, "junk"]),
                         {"shengwang_rdt_support": True, "x": False})
        self.assertEqual(cloud_camera.features({"shengwang_rdt_support": True}), {"shengwang_rdt_support": True})
        self.assertEqual(cloud_camera.features(None), {})

    def test_has_camera(self):
        self.assertTrue(cloud_camera.has_camera({}))   # unknown: try
        self.assertTrue(cloud_camera.has_camera({"has_camera": 1, "type_function_ids": [1, 22]}))
        self.assertTrue(cloud_camera.has_camera({"type_function_ids": "1,22,30"}))
        self.assertFalse(cloud_camera.has_camera({"has_camera": 0}))
        self.assertFalse(cloud_camera.has_camera({"type_function_ids": [1, 2]}))

    def test_agora_ticket(self):
        t = cloud_camera.agora_ticket(ORDER_DATA)
        self.assertEqual(t, {"kind": "agora", "appid": "app1", "channel": "ch1", "token": SECRET, "uid": 4242, "printer_uid": 9,
                             "encryption": {"mode": "aes-128-gcm2", "key": "k3y", "salt": "c2FsdA=="}})
        with self.assertRaises(cloud.CloudError):
            cloud_camera.agora_ticket({"token": ORDER_DATA["token"]})   # only AWS credentials: not playable here

    def test_sdk_ships_unmodified_with_its_header(self):
        text = cloud_camera.sdk_text()
        self.assertIn("Copyright AgoraInc.", text[:200])
        parts = [service.Service.cmd_cloud_camera_sdk(None, part=i) for i in range(-(-len(text) // cloud_camera.SDK_PART))]
        self.assertEqual("".join(p["text"] for p in parts), text)
        self.assertEqual({p["parts"] for p in parts}, {len(parts)})
        with self.assertRaises(ValueError):
            service.Service.cmd_cloud_camera_sdk(None, part=len(parts))

    def test_device_tab_csp_lets_the_sdk_reach_agora(self):
        csp = pagehost.page_with_nonce("<script></script>")[1]
        self.assertIn("connect-src 'self' https://*.agora.io:* wss://*.agora.io:*", csp)
        self.assertIn("wss://*.sd-rtn.com:*", csp)
        self.assertIn(bridge.CLOUD_CAMERA_CONNECT, pagehost.CSP)
        self.assertIn("script-src 'nonce-", csp)   # still only the page's own scripts


class Command(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.logs = []
        self.svc = service.Service(lambda m: None, self.logs.append, cert_dir=self.dir, tls=lambda: None,
                                   camera_factory=FakeCamera, relay_factory=FakeCamera, spoolman_factory=FakeSpoolman)
        self.addCleanup(self.svc.close)
        self.api = FakeApi()
        self.api.answers[HOME] = {"code": 1, "data": {"features": [{"name": "shengwang_rdt_support", "value": 1}]}}
        self.orders = []
        self.api.send_order = lambda body: self.orders.append(body) or {"code": 1, "data": ORDER_DATA}
        self.account = cloud.Account(os.path.join(self.dir, "cloud.json"), self.logs.append, http=self.api)
        self.account.sign_in(ACCESS)
        self.conn = cloud.CloudConnection("cloud:52074", self.account, self.logs.append, tls=lambda: None)
        self.svc._conn = lambda: self.conn

    def test_agora_printer_gets_a_ticket_after_one_order_1001(self):
        t = self.svc.cmd_cloud_camera()
        self.assertEqual((t["kind"], t["channel"], t["token"]), ("agora", "ch1", SECRET))
        self.assertEqual(self.orders, [{"order_id": 1001, "printer_id": 52074, "shengwang_rtc_support": True}])
        self.svc.cmd_cloud_camera()
        self.assertEqual(self.api.paths().count(HOME), 1, "features read once per printer")
        self.assertEqual(len(self.orders), 2, "each start asks again (a fresh token)")
        self.assertFalse([line for line in self.logs if SECRET in line or "k3y" in line], "no token or key in the log")

    def test_kvs_printer_sends_nothing(self):
        self.api.answers[HOME] = {"code": 1, "data": {"features": {"shengwang_rdt_support": False}}}
        self.assertEqual(self.svc.cmd_cloud_camera(), {"kind": "kvs"})
        self.assertEqual(self.orders, [])

    def test_no_camera_sends_nothing(self):
        self.api.printers[0]["has_camera"] = 0
        self.assertEqual(self.svc.cmd_cloud_camera(), {"kind": "none"})
        self.assertEqual(self.orders, [])
        self.assertNotIn(HOME, self.api.paths())

    def test_offline_printer_is_refused(self):
        self.api.printers[0]["device_status"] = 2
        with self.assertRaises(cloud.CloudError):
            self.svc.cmd_cloud_camera()
        self.assertEqual(self.orders, [])

    def test_lan_printer(self):
        self.svc._conn = lambda: object()
        self.assertEqual(self.svc.cmd_cloud_camera(), {"kind": "lan"})

    def test_rotated_token_is_renewed_once(self):
        answers = [{"code": 10001, "msg": "token invalid"}, {"code": 1, "data": ORDER_DATA}]
        self.api.send_order = lambda body: answers.pop(0)
        self.assertEqual(self.svc.cmd_cloud_camera()["kind"], "agora")
        self.assertEqual(self.api.paths().count("/v3/public/loginWithAccessToken"), 2, "signed in, then renewed")

    def test_video_report_reaches_the_page_status(self):
        self.conn._report("video/report", {"type": "video", "action": "stopCapture", "state": "pushStopped", "code": 11404})
        self.conn._report("video/report", {"type": "video", "action": "startCapture", "state": "pushStarted", "code": 200})
        self.assertEqual(self.conn.view()["cloud_video"], {"n": 2, "action": "startCapture", "state": "pushStarted", "code": 200})


if __name__ == "__main__":
    unittest.main()
