"""Issue #155: a slot's RFID tag (the SKU the printer reports for a read tag) links the Spoolman spool whose tag field
holds it, and a tag can be remembered for a spool (docs/protocol.md, "RFID tags and Spoolman")."""

import io
import json
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import ace  # noqa: E402
import settings  # noqa: E402
import spoolman as sm  # noqa: E402
from test_edges_service import FakeConn, FakeSm, ace_view, attach, bare_service, raw_spool  # noqa: E402


def slot(**raw):
    return ace._to_slot({"index": 0, "status": 5, "type": "PLA", "color": [255, 0, 0], **raw}, 0, 0, 0)


class SlotTag(unittest.TestCase):
    def test_a_tag_read_by_rfid_is_its_sku(self):
        self.assertEqual(slot(sku=" KC-0042 ", edit_status=0)["tag"], "KC-0042")

    def test_a_slot_set_by_hand_or_unknown_has_no_tag(self):
        self.assertEqual(slot(sku="KC-0042", edit_status=1)["tag"], "")
        self.assertEqual(slot(sku="KC-0042", edit_status=2)["tag"], "")

    def test_no_sku_no_tag_and_a_report_without_edit_status_keeps_the_sku(self):
        self.assertEqual(slot(sku="", edit_status=0)["tag"], "")
        self.assertEqual(slot()["tag"], "")
        self.assertEqual(slot(sku="AHPLBK-101")["tag"], "AHPLBK-101")

    def test_a_new_tag_is_a_slot_change(self):
        self.assertTrue(sm.slot_changed(slot(sku="A", edit_status=0), slot(sku="B", edit_status=0)))


class SpoolForTag(unittest.TestCase):
    def view(self, sid, tag=None, archived=False):
        extra = {} if tag is None else {"kobra_tag": json.dumps(tag), "other": json.dumps("x")}
        return sm.spool_view({**raw_spool(sid), "extra": extra, "archived": archived})

    def test_extras_are_decoded_in_the_view(self):
        self.assertEqual(self.view(1, "KC-1")["extra"], {"kobra_tag": "KC-1", "other": "x"})
        self.assertEqual(self.view(2)["extra"], {})

    def test_one_spool_with_the_tag_case_and_spacing_ignored(self):
        spools = [self.view(1, "KC-1"), self.view(2, "kc-2 ")]
        self.assertEqual(sm.spool_for_tag(spools, "kobra_tag", "KC-2")["id"], 2)

    def test_none_several_archived_or_no_field(self):
        spools = [self.view(1, "AHPLBK-101"), self.view(2, "AHPLBK-101"), self.view(3, "KC-3", archived=True)]
        self.assertIsNone(sm.spool_for_tag(spools, "kobra_tag", "AHPLBK-101"))   # a factory SKU on two spools
        self.assertIsNone(sm.spool_for_tag(spools, "kobra_tag", "KC-3"))
        self.assertIsNone(sm.spool_for_tag(spools, "kobra_tag", "KC-9"))
        self.assertIsNone(sm.spool_for_tag(spools, "", "KC-3"))
        self.assertIsNone(sm.spool_for_tag(spools, "kobra_tag", ""))


class TagFieldSetting(unittest.TestCase):
    def test_off_by_default_and_only_a_spoolman_key_is_kept(self):
        self.assertEqual(settings.DEFAULTS["spoolman_tag_field"], "")
        self.assertEqual(settings._clean("spoolman_tag_field", " Kobra_Tag "), "kobra_tag")
        self.assertEqual(settings._clean("spoolman_tag_field", ""), "")
        self.assertIsNone(settings._clean("spoolman_tag_field", "nfc id"))
        self.assertIsNone(settings._clean("spoolman_tag_field", "x" * 65))


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class RememberTag(unittest.TestCase):
    def client(self, fields, extra):
        calls = []

        def answer(req, timeout):
            body = json.loads(req.data) if req.data else None
            calls.append((req.get_method(), req.full_url.split("/api", 1)[1], body))
            if req.get_method() == "GET" and req.full_url.endswith("/field/spool"):
                return Resp(json.dumps(fields).encode())
            if req.get_method() == "GET":
                return Resp(json.dumps({"id": 7, "extra": extra}).encode())
            return Resp(b"{}")
        return sm.Spoolman("http://box:7912", opener=SimpleNamespace(open=answer)), calls

    def test_a_missing_field_is_registered_and_other_extras_are_kept(self):
        client, calls = self.client([{"key": "orca_filament_preset"}], {"orca_filament_preset": '"My PLA"'})
        client.remember_tag(7, "kobra_tag", "KC-0042")
        self.assertEqual(calls, [
            ("GET", "/v1/field/spool", None),
            ("POST", "/v1/field/spool/kobra_tag", {"name": "Kobra Control tag", "field_type": "text"}),
            ("GET", "/v1/spool/7", None),
            ("PATCH", "/v1/spool/7", {"extra": {"orca_filament_preset": '"My PLA"', "kobra_tag": '"KC-0042"'}})])

    def test_a_registered_field_is_not_registered_again(self):
        client, calls = self.client([{"key": "kobra_tag"}], None)
        client.remember_tag(7, "kobra_tag", "KC-0042")
        self.assertEqual([c[0] for c in calls], ["GET", "GET", "PATCH"])
        self.assertEqual(calls[-1][2], {"extra": {"kobra_tag": '"KC-0042"'}})


class FollowByTag(unittest.TestCase):
    """spoolman_auto with a tag field: a slot's tag beats the colour match."""

    def setUp(self):
        self.svc, self.published, _ = bare_service(self)
        self.conn = FakeConn(view=ace_view())
        self.target = attach(self.svc, self.conn, spoolman_url="http://sm.invalid", spoolman_tag_field="kobra_tag")
        self.slot = {"global_index": 0, "status": 5, "type": "PLA", "color": [255, 0, 0], "tag": "KC-0042"}
        self.svc._changed_slots = lambda conn: ({0: self.slot}, [0])
        self.other = FakeConn(host="10.0.0.99", view=ace_view())
        self.svc.connections[self.other.host] = self.other

    def follow(self):
        self.svc._follow_one(self.svc.generation, self.other, self.target, False)

    def test_the_tagged_spool_wins_over_a_closer_colour(self):
        FakeSm.spools_data = [raw_spool(1), {**raw_spool(2, colour="00FF00", name="Green"), "extra": {"kobra_tag": '"KC-0042"'}}]
        self.follow()
        self.assertEqual(FakeSm.calls, [(2, "Anycubic Kobra X S1")])
        self.assertIn("Anycubic Kobra X: S1 now uses the Spoolman spool V Green",
                      [m["text"] for m in self.published if m.get("type") == "notice"])

    def test_already_linked_to_the_tagged_spool_writes_nothing(self):
        FakeSm.spools_data = [{**raw_spool(2, location="Anycubic Kobra X S1"), "extra": {"kobra_tag": '"KC-0042"'}}]
        self.follow()
        self.assertEqual(FakeSm.calls, [])

    def test_an_unknown_tag_or_no_field_falls_back_to_colour(self):
        FakeSm.spools_data = [raw_spool(1), {**raw_spool(2, colour="00FF00"), "extra": {"kobra_tag": '"OTHER"'}}]
        self.follow()
        self.assertEqual(FakeSm.calls, [(1, "Anycubic Kobra X S1")])
        FakeSm.calls[:] = []
        self.target.spoolman_tag_field = ""
        FakeSm.spools_data = [raw_spool(1), {**raw_spool(2, colour="00FF00"), "extra": {"kobra_tag": '"KC-0042"'}}]
        self.follow()
        self.assertEqual(FakeSm.calls, [(1, "Anycubic Kobra X S1")])


class RememberCommand(unittest.TestCase):
    def setUp(self):
        self.svc, _, _ = bare_service(self)
        self.written = []
        FakeSm.remember_tag = lambda smc, sid, field, tag: self.written.append((sid, field, tag))
        self.addCleanup(delattr, FakeSm, "remember_tag")
        self.svc.spools = [sm.spool_view(raw_spool(7))]

    def test_writes_the_tag_and_the_list_knows_it(self):
        attach(self.svc, FakeConn(), spoolman_url="http://sm.invalid", spoolman_tag_field="kobra_tag")
        self.svc.cmd_remember_tag(7, "  KC-0042 ")
        self.assertEqual(self.written, [(7, "kobra_tag", "KC-0042")])
        self.assertEqual(self.svc.spools[0]["extra"], {"kobra_tag": "KC-0042"})

    def test_refused_without_a_field_a_tag_or_a_spool(self):
        attach(self.svc, FakeConn(), spoolman_url="http://sm.invalid")
        with self.assertRaises(ValueError):
            self.svc.cmd_remember_tag(7, "KC-0042")
        attach(self.svc, FakeConn(), spoolman_url="http://sm.invalid", spoolman_tag_field="kobra_tag")
        for sid, tag in ((7, ""), (7, None), (7, "x" * 65), (0, "KC"), (True, "KC")):
            with self.assertRaises(ValueError):
                self.svc.cmd_remember_tag(sid, tag)
        self.assertEqual(self.written, [])


if __name__ == "__main__":
    unittest.main()
