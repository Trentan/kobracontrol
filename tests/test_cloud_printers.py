"""LAN and Anycubic Cloud printers in one list (Settings > Printers): the account's printers are adopted once, the
cloud printer chosen before 0.28 is migrated into the list, and the setup guide offers LAN mode or Anycubic Cloud.
Fakes only: no printer, no network. Run: python3 -m unittest tests/test_cloud_printers.py -v"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import test_wizard  # noqa: E402  (installs the fake orca module first)
import guide  # noqa: E402
import plugin  # noqa: E402
import settings  # noqa: E402

K2 = {"id": "52074", "name": "Shop K2", "model": "Anycubic Kobra 2 Pro", "online": True, "printing": False}
S1 = {"id": "60001", "name": "", "model": "Anycubic Kobra S1", "online": False, "printing": False}


class Adopt(unittest.TestCase):
    def test_a_lan_user_keeps_the_printer_in_use_and_gets_the_account_printers(self):
        cfg = dict(settings.DEFAULTS, printer_name="Garage")
        changes = settings.adopt_cloud(cfg, [K2, S1], lan_host="192.0.2.5")
        rows = [(p["name"], p["host"], p["cloud"]) for p in changes["printers"]]
        self.assertEqual(rows, [("Garage", "192.0.2.5", ""), ("Shop K2", "", "52074"), ("Anycubic Kobra S1", "", "60001")])
        self.assertEqual(changes["active_printer"], changes["printers"][0]["id"])
        self.assertEqual(changes["cloud_known"], ["52074", "60001"])

    def test_the_cloud_printer_chosen_before_becomes_the_saved_printer_in_use(self):
        cfg = dict(settings.DEFAULTS, printer_name="Garage", host="192.0.2.5", cloud_enabled=True, cloud_printer="52074")
        changes = settings.adopt_cloud(cfg, [K2])
        self.assertEqual([(p["name"], p["host"], p["cloud"]) for p in changes["printers"]], [("Garage", "192.0.2.5", "52074")])
        self.assertEqual(changes["cloud_printer"], "")
        st = settings.Store()
        st.update(dict(cfg, **changes))
        eff = st.effective()   # what the tab drives is the same as before: that cloud printer, under the same name
        self.assertEqual((eff["cloud_printer"], eff["printer_name"], eff["host"]), ("52074", "Garage", "192.0.2.5"))

    def test_a_printer_removed_after_it_was_offered_is_not_added_again(self):
        st = settings.Store()
        st.update(settings.adopt_cloud(st.effective(), [K2]))
        self.assertEqual(settings.adopt_cloud(st.effective(), [K2]), {})
        st.update({"printers": [], "active_printer": ""})
        self.assertEqual(settings.adopt_cloud(st.effective(), [K2]), {})
        added = settings.adopt_cloud(st.effective(), [K2, S1])
        self.assertEqual([p["cloud"] for p in added["printers"]], ["60001"])

    def test_nothing_known_and_nothing_found_changes_nothing(self):
        self.assertEqual(settings.adopt_cloud(dict(settings.DEFAULTS), []), {})
        self.assertEqual(settings.invalid({"cloud_known": ["1", "x"]}), [])
        self.assertEqual(settings.Store()._effective({"cloud_known": ["1", "x"]})["cloud_known"], ["1"])


class FakeAccount:
    """The service's cloud commands, as guide.actions calls them."""

    def __init__(self, signed_in=False, token=""):
        self.signed_in, self.token, self.listed = signed_in, token, 0

    def cmd_cloud_state(self):
        return {"enabled": True, "signed_in": self.signed_in, "email": "", "slicer_log": True}

    def cmd_cloud_find(self):
        if not self.token:
            raise RuntimeError("No Anycubic sign-in was found")
        self.signed_in = True
        return {"email": "someone@example.com"}

    def cmd_cloud_sign_in(self, token=""):
        self.signed_in = True
        return {"email": "someone@example.com"}

    def cmd_cloud_printers(self):
        self.listed += 1
        return [K2, S1]


class Guide(unittest.TestCase):
    def setUp(self):
        self.store, self.account, self.saved = settings.Store(), FakeAccount(token="t"), []
        self.actions = guide.actions(self.store, search=lambda: [("192.0.2.10", {})], account=self.account,
                                     on_saved=lambda: self.saved.append(1))

    def test_the_lan_path_leaves_the_cloud_off_and_saves_the_address(self):
        a = self.actions
        self.assertEqual(a["connection_values"]({})["data"]["values"], {"how": "lan"})
        a["save_connection"]({"values": {"how": "lan"}})
        self.assertTrue(a["sign_in"]({"values": {"token": ""}})["ok"])   # nothing to sign in to
        self.assertFalse(self.store.effective()["cloud_enabled"])
        self.assertEqual([i["id"] for i in a["find_printers"]({})["data"]["items"]], ["192.0.2.10"])
        self.assertEqual(self.account.listed, 0)
        self.assertTrue(a["use_printer"]({"item": {"id": "192.0.2.10"}})["ok"])
        self.assertEqual((self.store.effective()["host"], self.store.effective()["printers"]), ("192.0.2.10", []))

    def test_the_cloud_path_signs_in_lists_the_account_and_picks_a_cloud_printer(self):
        a, cloud_on = self.actions, []
        a = guide.actions(self.store, search=lambda: [("192.0.2.10", {})], account=self.account,
                          on_cloud=lambda: cloud_on.append(1))
        a["save_connection"]({"values": {"how": "cloud"}})
        self.assertTrue(self.store.effective()["cloud_enabled"])
        self.assertEqual(cloud_on, [1])
        self.assertTrue(a["sign_in"]({"values": {"token": ""}})["ok"])   # Anycubic Slicer Next's sign-in first
        items = a["find_printers"]({})["data"]["items"]
        self.assertEqual([i["id"] for i in items], ["192.0.2.10", "cloud:52074", "cloud:60001"])
        self.assertEqual(items[1]["detail"], "Anycubic Kobra 2 Pro · Anycubic Cloud")
        self.assertTrue(a["use_printer"]({"item": items[1]})["ok"])
        cfg = self.store.effective()
        self.assertEqual((cfg["cloud_printer"], cfg["printer_name"]), ("52074", "Shop K2"))
        self.assertTrue(a["use_printer"]({"item": {"id": "192.0.2.10", "label": "Anycubic printer"}})["ok"])
        cfg = self.store.effective()   # a LAN printer joins the saved ones once there are any
        self.assertEqual((cfg["host"], cfg["cloud_printer"], len(cfg["printers"])), ("192.0.2.10", "", 2))

    def test_no_sign_in_found_asks_for_a_token(self):
        self.account.token = ""
        self.store.update({"cloud_enabled": True})
        out = self.actions["sign_in"]({"values": {"token": ""}})
        self.assertFalse(out["ok"])
        self.assertIn("No Anycubic sign-in", out["text"])
        self.assertTrue(self.actions["sign_in"]({"values": {"token": "eyJ.x.y"}})["ok"])
        self.assertTrue(self.account.signed_in)


class PluginSide(test_wizard.Base):
    def test_an_old_cloud_printer_choice_is_migrated_on_hello(self):
        self.register()
        plugin.get_store().update({"cloud_enabled": True, "cloud_printer": "52074", "printer_name": "Garage"})
        plugin.migrate_cloud_printer()
        cfg = plugin.get_store().effective()
        self.assertEqual([(p["name"], p["cloud"]) for p in cfg["printers"]], [("Garage", "52074")])
        self.assertEqual((cfg["cloud_printer"], plugin.get_store().raw()["cloud_printer"]), ("52074", ""))
        self.assertEqual(plugin.selected_host(), "cloud:52074")

    def test_a_cloud_choice_while_the_cloud_is_off_is_left_alone(self):
        self.register()
        plugin.get_store().update({"cloud_enabled": False, "cloud_printer": "52074"})
        plugin.migrate_cloud_printer()
        self.assertEqual(plugin.get_store().effective()["printers"], [])

    def test_listing_the_account_adopts_its_printers_and_summaries_cover_each(self):
        self.register()
        plugin.get_store().update({"cloud_enabled": True})
        with mock.patch.object(plugin, "_service", None):
            self.assertTrue(plugin.adopt_cloud_printers([K2, S1]))
            self.assertFalse(plugin.adopt_cloud_printers([K2, S1]))
            rows = plugin.printer_summaries()
        self.assertEqual([(r["name"], r["host"], r["active"], r["connected"]) for r in rows],
                         [("Shop K2", "cloud:52074", True, False), ("Anycubic Kobra S1", "cloud:60001", False, False)])


if __name__ == "__main__":
    unittest.main()
