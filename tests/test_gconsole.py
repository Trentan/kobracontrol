"""The G-code console (gconsole.py, service.cmd_console, rinkhals.RinkhalsPrinter.console): off by default, only through
Rinkhals' Moonraker on the LAN, only while the printer is idle, never a heating command, never a macro or a command it
doesn't know. Everything talks to FakeMoonraker on 127.0.0.1: no printer. Run from tests/: python3 -m unittest test_gconsole"""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import gconsole  # noqa: E402
import kobra  # noqa: E402
import rinkhals  # noqa: E402
import service  # noqa: E402
import test_rinkhals  # noqa: E402 (not its classes: unittest would run them here too)


class Check(unittest.TestCase):
    def refused(self, script, word):
        with self.assertRaises(ValueError) as e:
            gconsole.check(script)
        self.assertIn(word, str(e.exception), script)

    def test_plain_commands_go_as_typed(self):
        self.assertEqual(gconsole.check("G28\n  g1 x10 f3000  ; over\n\nM106 S128\nGET_POSITION\nm114\nN3 G01 X1*42\nG28 X Y"),
                         ["G28", "g1 x10 f3000", "M106 S128", "GET_POSITION", "m114", "N3 G01 X1*42", "G28 X Y"])

    def test_heating_is_refused_however_it_is_written(self):
        for script in ("M104 S200", "m109 s200", "M140S60", "M190 S60", "M141 S40", "M191 S40", "  M 104 S200",
                       "N10 M104 S200*33", "M1 0 4 S200", "M104\tS200", "M0104 S200", "M104.0 S200",
                       "SET_HEATER_TEMPERATURE HEATER=extruder TARGET=200",
                       "set_heater_temperature heater=heater_bed target=60", "TEMPERATURE_WAIT SENSOR=extruder MINIMUM=200",
                       "PID_CALIBRATE HEATER=extruder TARGET=200", "M303 E0 S200 C8", "M568 P0 S200", "M116",
                       "PREHEAT", "HEAT_SOAK", "G28\nM104 S200", "G28 M104 S200", "G1M104", "G1 X1 ; M104 S200",
                       "M400 ; x\nM104 S200", "M114\rM140 S60", "SET_HEATER_TEMPERATURE\rHEATER=extruder"):
            self.refused(script, "heat")

    def test_only_allowed_commands_in_their_strict_form(self):
        for script in ("PRINT_START", "LOAD_FILAMENT", "MMU_LOAD GATE=0", "SAVE_CONFIG", "FIRMWARE_RESTART", "M112",
                       "SET_PIN PIN=x VALUE=1", "G29", "G28\nCLEAN_NOZZLE", "T0", "QUERY_PROBE",
                       "G4 P999999999", "M220 S10", "M221 S9999", "M117 hi", "M118 // action:cancel",
                       "G1 SAVE_CONFIG", "G28 FIRMWARE_RESTART", "G1_SAVE_CONFIG", "G0 G28", "G90G91", "1G1", "$G1",
                       "G1 X10 M84", "G1 X10 T1", "G1 X10 N5", "STATUS X1", "HELP ME", "G1 X1 # SAVE_CONFIG",
                       "G1 PAUSE", "G1PAUSE", "G1 SAVE", "G1 LOAD", "G1 CLEAR", "G1 BED", "G28 HELP", "G1 X-1e5", "G1 X10Y5"):
            self.refused(script, "only")

    def test_size_and_characters(self):
        self.refused("", "empty")
        self.refused("; only a comment", "empty")
        self.refused("\n".join(["G4 P1"] * (gconsole.MAX_LINES + 1)), "lines")
        self.refused("M117 " + "x" * gconsole.MAX_LINE, "long")
        self.refused("M117 café", "character")
        self.refused("G28\x00M104 S200", "character")
        self.refused(None, "empty")


class Console(unittest.TestCase):
    """test_rinkhals.Commands' service and fake printer, without running its tests twice."""
    run_cmd, ok, printing = test_rinkhals.Commands.run_cmd, test_rinkhals.Commands.ok, test_rinkhals.Commands.printing

    def setUp(self):
        test_rinkhals.Commands.setUp(self)
        self.svc.target.console_enabled = True
        self.fake.gcode_store = [{"message": "G28", "time": 5.0, "type": "command"},
                                 {"message": "ok old", "time": 6.0, "type": "response"}]

    def test_off_by_default(self):
        self.assertFalse(service.Target("10.0.0.5").console_enabled)
        self.svc.target.console_enabled = False
        self.assertIn("turn it on", self.run_cmd("console", script="G28")["error"])
        self.assertEqual(self.fake.scripts(), [])

    def test_sends_and_shows_the_printers_answer(self):
        self.fake.respond = {"M114": ["X:0.000 Y:0.000 Z:0.000 E:0.000"]}
        reply = self.ok("console", script="M114\nGET_POSITION")
        self.assertEqual(self.fake.scripts(), ["M114\nGET_POSITION"])
        self.assertEqual(reply["result"]["lines"], ["X:0.000 Y:0.000 Z:0.000 E:0.000"], "only what came after the send")

    def test_a_refused_command_shows_the_printers_error(self):
        self.fake.fail_script = "Unknown command:\"G1X\""
        reply = self.ok("console", script="G1 X10")
        self.assertIn("Unknown command", reply["result"]["error"])

    def test_heating_and_macros_send_nothing(self):
        self.assertIn("heat", self.run_cmd("console", script="M104 S200")["error"])
        self.assertIn("only", self.run_cmd("console", script="PRINT_START")["error"])
        self.assertEqual(self.fake.scripts(), [])

    def test_refused_while_printing_or_paused(self):
        for state in ("printing", "paused"):
            self.printing(state)
            self.assertIn("prints or is paused", self.run_cmd("console", script="M114")["error"])
            self.assertFalse(self.svc._data(self.conn)["can"]["console"])
        self.assertEqual(self.fake.scripts(), [])

    def test_a_print_started_since_the_last_poll_gets_nothing(self):
        self.fake.status["print_stats"] = {"state": "printing", "filename": "cube.gcode"}   # not polled yet
        self.assertIn("prints or is paused", self.run_cmd("console", script="M114")["error"])
        self.assertEqual(self.fake.scripts(), [])

    def test_multi_line_answers_are_split_and_an_error_said_once(self):
        self.fake.respond = {"HELP": ["// G28: home\n// M114: position"]}
        self.assertEqual(self.ok("console", script="HELP")["result"]["lines"], ["// G28: home", "// M114: position"])
        self.fake.fail_script, self.fake.respond = "Must home axis first", {}
        self.fake.gcode_store.append({"message": "!! Must home axis first", "time": 99.0, "type": "response"})
        result = self.ok("console", script="G1 X10")["result"]
        self.assertEqual(result["lines"], [])
        self.assertIn("Must home axis first", result["error"])

    def test_no_answer_in_time_is_not_an_offline_printer(self):
        with mock.patch.object(rinkhals.MoonrakerPrinter, "gcode", side_effect=kobra.KobraError("timed out", code="unreachable")):
            result = self.ok("console", script="G28")["result"]
        self.assertIn("may still be running", result["error"])
        self.assertTrue(self.conn.connected)

    def test_an_unreadable_store_after_the_send_shows_no_lines(self):
        real = rinkhals.MoonrakerPrinter._store
        calls = []

        def store(printer, count):
            calls.append(count)
            if len(calls) > 1:
                raise kobra.KobraError("gone", code="unreachable")
            return real(printer, count)
        with mock.patch.object(rinkhals.MoonrakerPrinter, "_store", store):
            self.assertEqual(self.ok("console", script="M114")["result"], {"lines": [], "error": ""})
        self.assertEqual(self.fake.scripts(), ["M114"])

    def test_with_heating_off_only_the_printers_load_macro_can_heat(self):
        """Owner decision 2026-12-09: with rinkhals.HEAT_ENABLED off, Load / Unload may heat the nozzle (the printer's own
        MMU_LOAD / MMU_UNLOAD heat as needed) and nothing else may: every other control and every heating console
        line sends nothing that heats, and no drying starts."""
        self.assertFalse(rinkhals.HEAT_ENABLED)
        for script in ("M104 S200", "M109 S200", "M140 S60", "M190 S60", "M141 S40", "SET_HEATER_TEMPERATURE HEATER=extruder TARGET=200",
                       "G1 X1 ; M104 S200", "PREHEAT", "MMU_LOAD GATE=0", "MMU_HEAT"):
            self.assertIn("error", self.run_cmd("console", script=script), script)
        for cmd, args in (("set_temp", {"nozzle": 200}), ("set_temp", {"bed": 60}), ("set_temp", {"chamber": 40}),
                          ("dry_start", {"aces": [0], "temp": 50, "minutes": 60})):
            self.assertIn("error", self.run_cmd(cmd, **args), (cmd, args))
        for cmd, args in (("set_fan", {"pct": 50}), ("set_light", {"on": True}), ("move", {"axis": "x", "distance": 1}),
                          ("home", {"axes": "xy"}), ("motors_off", {}), ("dry_stop", {"aces": [0]}),
                          ("console", {"script": "M114"}), ("slot_feed", {"slot": 0}), ("slot_retract", {"slot": -1})):
            self.ok(cmd, **args)
        sent = [line for script in self.fake.scripts() for line in script.splitlines()]
        heats = [line for line in sent if gconsole._HEAT.search(line.upper().replace(" ", "")) or line.startswith("MMU_")]
        self.assertEqual(heats, ["MMU_LOAD GATE=0", "MMU_UNLOAD GATE=1"])   # Load / Unload only: the accepted exception
        self.assertEqual(self.fake.calls("POST", "/server/filament_hub/start_drying"), [])

    def test_can_console_only_through_rinkhals(self):
        self.assertTrue(self.svc._data(self.conn)["can"]["console"])
        view = {"transport": "lan", "connected": True, "state": "idle", "mode_id": "20025"}
        self.assertFalse(service.can_flags(view)["console"])
        self.assertFalse(service.can_flags({**view, "transport": "cloud"})["console"])
        self.assertTrue(service.can_flags({**view, "transport": "rinkhals"})["console"])

    def test_refused_over_the_lan_and_the_cloud(self):
        for transport in ("lan", "cloud"):
            data = {**self.svc._data(self.conn), "transport": transport}
            with self.assertRaises(Exception) as e:
                self.svc._console_allowed(data)
            self.assertIn("Rinkhals", str(e.exception))


if __name__ == "__main__":
    unittest.main()
