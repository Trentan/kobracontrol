"""Settings > Printers: several saved printers, one in use. The tab, the printer agent, Print and Send follow it; the
print setup can pick another. Two saved printers here are "127.0.0.1" and "localhost": two connections (two printers
to the plugin) that reach the same FakeKobra. Run: python3 -m unittest tests/test_printers.py -v"""

import os
import sys
import threading
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_plugin  # noqa: F401  (installs the fake orca module first)
from test_plugin import Base, ShowDialog, make_3mf, orca, pa, plugin, wait
import settings

A, B = {"id": "a", "name": "Shop", "host": "127.0.0.1", "cloud": ""}, {"id": "b", "name": "Desk", "host": "localhost", "cloud": ""}


class StoreTests(unittest.TestCase):
    def test_no_saved_printers_is_one_printer_as_before(self):
        st = settings.Store()
        st.update({"host": "10.0.0.5", "printer_name": "Mine"})
        cfg = st.effective()
        self.assertEqual((cfg["host"], cfg["printer_name"], cfg["printers"], settings.active(cfg)), ("10.0.0.5", "Mine", [], None))

    def test_the_printer_in_use_stands_for_host_name_and_cloud(self):
        st = settings.Store()
        st.update({"host": "10.0.0.5", "printers": [A, dict(B, host="", cloud="42")], "active_printer": "b"})
        cfg = st.effective()
        self.assertEqual((cfg["host"], cfg["printer_name"], cfg["cloud_printer"]), ("", "Desk", "42"))
        st.update({"active_printer": "a"})
        self.assertEqual((st.effective()["host"], st.effective()["cloud_printer"]), ("127.0.0.1", ""))
        st.update({"active_printer": "gone"})   # not saved: the one printer of host and printer_name again
        self.assertEqual(st.effective()["host"], "10.0.0.5")

    def test_name_and_address_edits_go_to_the_printer_in_use(self):
        st = settings.Store()
        st.update({"host": "10.0.0.5", "printer_name": "Mine", "printers": [A, B], "active_printer": "b"})
        st.update({"printer_name": " Desk  2 ", "host": "10.0.0.9"})
        raw = st.raw()
        self.assertEqual((raw["host"], raw["printer_name"]), ("10.0.0.5", "Mine"))   # the one printer's stay
        self.assertEqual(raw["printers"][1], {"id": "b", "name": "Desk 2", "host": "10.0.0.9", "cloud": ""})
        self.assertEqual(raw["printers"][0], A)
        st.update({"host": ""})   # a saved printer without an address or a cloud printer is not stored
        self.assertEqual(st.effective()["host"], "10.0.0.9")

    def test_invalid_lists_are_refused(self):
        for bad in ([A, A], [dict(A, id="")], [dict(A, id="a/b")], [dict(A, host="", cloud="")], [dict(A, cloud="x1")],
                    [dict(A, host="a b")], [A] * 17, "a", [1]):
            self.assertEqual(settings.invalid({"printers": bad}), ["printers"], bad)
        self.assertEqual(settings.clean_printers([dict(A, name="  ")])[0]["name"], settings.DEFAULT_PRINTER_NAME)


class Printers(Base):
    def save(self, page, n, **changes):
        page.on_message({"type": "save_settings", "id": n, "settings": changes})
        reply = wait(lambda: next((m for m in page.posted if m.get("type") == "reply" and m.get("id") == n), None))
        self.assertNotIn("error", reply)

    def page(self):
        page = plugin.KobraControlPage()
        page.posted = []
        page.post_message = page.posted.append
        return page

    def test_switching_printers_moves_the_tab_and_releases_the_old_connection(self):
        page, svc = self.page(), plugin._service
        page.on_message({"type": "hello", "id": 1})
        self.save(page, 2, printers=[A, B], active_printer="a")
        wait(lambda: svc.view_for("127.0.0.1") and svc.view_for("127.0.0.1")["connected"])
        gen = svc.generation
        self.save(page, 3, active_printer="b")
        self.assertEqual((svc.target.host, svc.target.name), ("localhost", "Desk"))
        self.assertGreater(svc.generation, gen)   # a command for the old printer is refused as stale
        wait(lambda: "127.0.0.1" not in svc.connections)   # its MQTT session was closed, not leaked
        wait(lambda: svc.view_for("localhost") and svc.view_for("localhost")["connected"])

    def test_agent_and_send_follow_the_printer_in_use(self):
        plugin.get_store().update({"printers": [A, B], "active_printer": "b"})
        params = pa.PrinterConnectionParams(dev_id="127.0.0.1", host=self.fake.host, password="1234")
        self.assertEqual(self.agent.connect_printer(params), 0)
        self.assertEqual(self.agent.host, "localhost")
        job = pa.PrintParams(project_name="cube", filename=make_3mf(self.tmp), dev_ip="127.0.0.1")
        self.assertEqual(self.agent._job_host(job), "localhost")
        page = self.page()
        self.save(page, 1, active_printer="a")
        self.assertEqual((self.agent.host, self.agent._job_host(job)), ("127.0.0.1", "127.0.0.1"))

    def test_no_saved_printers_sends_where_the_job_says(self):
        job = pa.PrintParams(project_name="cube", filename=make_3mf(self.tmp), dev_ip="127.0.0.1")
        self.agent.host = "localhost"
        self.assertEqual(self.agent._job_host(job), "127.0.0.1")

    def test_quick_adds_list_known_and_found_printers(self):
        svc = plugin._service
        svc.search = lambda: [("192.168.1.20", {}), ("127.0.0.1", {})]
        svc.target = types.SimpleNamespace(host="127.0.0.1")
        found = svc.cmd_printers_found()
        self.assertEqual([f["host"] for f in found], ["127.0.0.1", "192.168.1.20"])


class PrintSetupPicksAPrinter(ShowDialog, Base):
    def test_picking_another_printer_sends_the_job_there(self):
        plugin.get_store().update({"printers": [A, B], "active_printer": "a", "remember_print_options": True})
        self.connect()
        posted = []

        def create_window(html, on_message=None, on_submit=None, **kw):
            on_message({"ready": True})
            w = types.SimpleNamespace(is_open=lambda: True, close=lambda: None, post=posted.append)

            def answer():
                on_message({"printer": "b"})
                page = wait(lambda: next((p["page"] for p in posted if "page" in p), None), 20)
                on_submit({"trays": page["trays"], "options": {}, "remember": True})
            threading.Thread(target=answer, daemon=True).start()
            return w
        params = pa.PrintParams(project_name="cube", filename=make_3mf(self.tmp), ams_mapping="[0]", dev_ip="127.0.0.1",
                                ams_mapping_info='[{"sourceColor": "#FF0000FF", "filamentType": "PLA"}]')
        with mock.patch.object(plugin, "DIALOG_REFRESH", 0.1), mock.patch.object(orca.host.ui, "create_window", create_window):
            code = self.agent.start_local_print(params, None, lambda: False)
        self.assertEqual(code, 0)
        page = next(p["page"] for p in posted if "page" in p)
        self.assertEqual((page["printer"]["host"], page["printer"]["name"], page["printer"]["id"]), ("localhost", "Desk", "b"))
        self.assertEqual([c["id"] for c in page["printer"]["choices"]], ["a", "b"])
        wait(lambda: self.sent("print", "start"))
        cfg = plugin.get_store().effective()
        self.assertEqual(cfg["active_printer"], "b")   # the pick is remembered
        self.assertIn("localhost", cfg["print_memory"])   # the options were remembered for the printer it went to

    def test_an_answer_for_the_printer_switched_away_from_sends_nothing(self):
        plugin.get_store().update({"printers": [A, B], "active_printer": "a"})
        self.connect()
        posted = []

        def create_window(html, on_message=None, on_submit=None, **kw):
            on_message({"ready": True})
            w = types.SimpleNamespace(is_open=lambda: True, close=lambda: None, post=posted.append)

            def answer():
                on_message({"printer": "b"})
                page = wait(lambda: next((p["page"] for p in posted if "page" in p), None), 20)
                on_submit({"trays": page["trays"], "options": {}, "printer": "a"})   # built for the old printer
            threading.Thread(target=answer, daemon=True).start()
            return w
        params = pa.PrintParams(project_name="cube", filename=make_3mf(self.tmp), ams_mapping="[0]",
                                ams_mapping_info='[{"sourceColor": "#FF0000FF", "filamentType": "PLA"}]')
        with mock.patch.object(plugin, "DIALOG_REFRESH", 0.1), mock.patch.object(orca.host.ui, "create_window", create_window):
            code = self.agent.start_local_print(params, None, lambda: False)
        self.assertEqual((code, self.fake.uploads), (plugin.ERR_LP_PUBLISH, []))

    def test_dialog_lists_no_choices_without_saved_printers(self):
        self.connect()
        _, data, _ = self.show({"cancelled": True})
        self.assertEqual(data["printer"]["choices"], [])


if __name__ == "__main__":
    unittest.main()
