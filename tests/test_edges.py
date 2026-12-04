"""Edge cases found in the December 2026 review: damaged sliced files, damaged saved certificates, retry while
connected, a missing certificate on a one-client printer, a printer without an identity, odd sign-in tokens, preset
labels that only share a prefix, IPv6 Spoolman addresses, a clock that jumps back and ACE boxes without ids.
No printer or network is contacted. Run: python3 -m unittest tests/test_edges.py -v"""

import base64
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import cloud  # noqa: E402
import connection  # noqa: E402
import jobs  # noqa: E402
import kobra  # noqa: E402
import locate  # noqa: E402
import spooler_bridge as sb  # noqa: E402
import spoolman as sm  # noqa: E402


def _tmpdir(case):
    d = tempfile.mkdtemp(prefix="kc-edges-")
    case.addCleanup(shutil.rmtree, d, ignore_errors=True)
    return d


def _jwt_with_payload(raw):
    enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return "%s.%s.sig_%s" % (enc(b'{"alg":"RS256","typ":"JWT"}'), enc(raw), "x" * 40)


class DamagedSlicedFile(unittest.TestCase):
    def test_a_truncated_3mf_is_refused_not_sent_as_gcode(self):
        d = _tmpdir(self)
        path = os.path.join(d, "part.gcode.3mf")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Metadata/plate_1.gcode", "G28\n" * 100)
        with open(path, "wb") as f:
            f.write(buf.getvalue()[:-30])
        with self.assertRaises(kobra.KobraError):
            with jobs.plate_source(path):
                pass

    def test_plain_gcode_still_streams(self):
        d = _tmpdir(self)
        path = os.path.join(d, "part.gcode")
        with open(path, "wb") as f:
            f.write(b"G28\n")
        with jobs.plate_source(path) as (src, size, weights):
            self.assertEqual((src.read(), size, weights), (b"G28\n", 4, {}))


class DamagedSavedCertificate(unittest.TestCase):
    def test_a_saved_certificate_with_a_bom_falls_back_to_the_bundled_one(self):
        import certs
        d = _tmpdir(self)
        for path in certs.paths(d):
            with open(path, "wb") as f:
                f.write(b"\xef\xbb\xbf-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n")
        with self.assertRaises(certs.CertError):
            certs.load(d)
        self.assertIsNotNone(connection.tls_from(d)())


class RetryWhileConnected(unittest.TestCase):
    def test_retry_while_connected_does_not_skip_the_next_backoff(self):
        c = connection.Connection("192.0.2.10", lambda: None, log=lambda m: None)
        printer = mock.Mock(connected=True)
        c.printer, c.state.connected = printer, True
        with mock.patch.object(c, "start"):
            c.retry()
        done = threading.Event()
        threading.Thread(target=lambda: (c._backoff([60.0]), done.set()), daemon=True).start()
        self.assertFalse(done.wait(0.3), "the next drop reconnected at once")
        c.stop()
        self.assertTrue(done.wait(2))

    def test_retry_while_disconnected_cuts_the_wait_short(self):
        c = connection.Connection("192.0.2.10", lambda: None, log=lambda m: None)
        with mock.patch.object(c, "start"):
            c.retry()
        t = time.monotonic()
        c._backoff([60.0])
        self.assertLess(time.monotonic() - t, 1)


class MissingCertificateOnOneClientPrinter(unittest.TestCase):
    def test_a_missing_certificate_is_not_reported_as_another_app_holding_the_printer(self):
        def no_cert():
            raise connection.NoCertificate("no certificate")
        c = connection.Connection("192.0.2.10", no_cert, log=lambda m: None)
        c.state.set_model("20024", "Kobra S1")
        for _ in range(connection.HELD_AFTER + 1):
            c._open()
        self.assertFalse(c.held)
        self.assertTrue(c.no_certificate)


class PrinterWithoutIdentity(unittest.TestCase):
    def test_a_remembered_printer_without_an_id_is_used_again(self):
        record = {"ip": "192.0.2.10", "id": "", "fp": "ab", "ph": "192.0.2.10"}
        found = locate.locate(None, "192.0.2.10", record=record,
                              probe=lambda h: {"ip": h, "name": "K", "model": "", "id": ""}, search=lambda: [])
        self.assertEqual((found.host, found.source), ("192.0.2.10", "remembered"))

    def test_another_printer_at_a_remembered_address_is_still_refused(self):
        record = {"ip": "192.0.2.10", "id": "abc", "fp": "ab", "ph": "192.0.2.10"}
        with self.assertRaises(locate.NotFound):
            locate.locate(None, "192.0.2.10", record=record,
                          probe=lambda h: {"ip": h, "name": "K", "model": "", "id": "xyz"}, search=lambda: [])


class OddSignInTokens(unittest.TestCase):
    def scan(self, *tokens):
        d = _tmpdir(self)
        with open(os.path.join(d, "a.log"), "w") as f:
            f.write("".join("x?id_token=%s\n" % t for t in tokens))
        return cloud.find_slicer_token([d], now=2000)

    def test_a_payload_that_is_not_an_object_is_skipped(self):
        good = _jwt_with_payload(b'{"exp":4102444800}')
        self.assertEqual(cloud.jwt_claims(_jwt_with_payload(b"[1]")), {})
        self.assertEqual(self.scan(_jwt_with_payload(b"[1]"), good), good)

    def test_an_exp_that_is_not_a_whole_number_is_skipped(self):
        good = _jwt_with_payload(b'{"exp":4102444800}')
        self.assertEqual(self.scan(_jwt_with_payload(b'{"exp":"1.9e9"}'), good), good)
        self.assertEqual(self.scan(_jwt_with_payload(b'{"exp":{"a":1}}')), "")


class PresetLabelPrefix(unittest.TestCase):
    PROFILES = {"version": 1, "filaments": {"7": {"Anycubic Kobra 3 Max 0.4": "Max preset"},
                                             "8": {"Anycubic Kobra 3 0.4 nozzle": "K3 preset"}}}

    def setUp(self):
        self.profiles = dict(self.PROFILES, version=sb.PROFILES_VERSION)

    def test_another_model_whose_name_starts_the_same_is_not_matched(self):
        self.assertIsNone(sb.profile_lookup(self.profiles, 7, "Anycubic Kobra 3"))

    def test_a_label_with_a_nozzle_suffix_still_matches(self):
        self.assertEqual(sb.profile_lookup(self.profiles, 8, "Anycubic Kobra 3"), "K3 preset")


class SpoolmanIpv6(unittest.TestCase):
    def test_an_ipv6_address_without_a_scheme(self):
        self.assertEqual(sm.clean_url("[fd00::5]:7912"), "http://[fd00::5]:7912")
        self.assertEqual(sm.clean_url("[fd00::5]"), "http://[fd00::5]")

    def test_other_spellings_are_unchanged(self):
        self.assertEqual(sm.clean_url("box:7912"), "http://box:7912")
        self.assertEqual(sm.clean_url("box"), "http://box")
        self.assertEqual(sm.clean_url("HTTPS://Box:7912/"), "https://box:7912")
        self.assertIsNone(sm.clean_url("javascript:alert(1)", strict=False))
        self.assertIsNone(sm.clean_url("file:/x", strict=False))


class AceBoxesWithoutIds(unittest.TestCase):
    def test_boxes_without_an_id_are_kept_apart(self):
        s = kobra.State()
        boxes = [{"slots": [{"index": 0}]}, {"slots": [{"index": 0}, {"index": 1}]}]
        s.apply("multiColorBox/report", {"data": {"multi_color_box": boxes}})
        self.assertEqual(len(s.view()["multi_color_box"]), 2)

    def test_boxes_with_ids_still_merge(self):
        s = kobra.State()
        s.apply("multiColorBox/report", {"data": {"multi_color_box": [{"id": 0, "slots": [{"index": 0, "type": "PLA"}]}]}})
        s.apply("multiColorBox/report", {"data": {"multi_color_box": [{"id": 0, "temp": 30}]}})
        self.assertEqual(s.view()["multi_color_box"], [{"id": 0, "temp": 30, "slots": [{"index": 0, "type": "PLA"}]}])


if __name__ == "__main__":
    unittest.main()
