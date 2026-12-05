"""Kobra Control's colour decisions on filmatch.delta_e (ui-foundation 5.22): DELTA_E_NEAR where the redmean cap was
120, DELTA_E_FAR where the print setup's plain RGB 0.25 was, and offsets scaled by 15/120. Never a delta_e compared
with an old-scale number: a cap of 120 on the delta_e scale would match every colour (the 5.19.6 kind of regression)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import fake_orca  # noqa: E402

fake_orca.install_orca()
import filmatch  # noqa: E402
import printsetup  # noqa: E402
import spooler_bridge  # noqa: E402
import spoolman as sm  # noqa: E402


def slot(tray, type_, rgb):
    return {"global_index": tray, "box_id": 0, "box_pos": 0, "index": tray, "status": 5, "type": type_, "color": rgb,
            "tray": tray, "usable": True}


class Thresholds(unittest.TestCase):
    def test_every_cap_is_on_the_delta_e_scale(self):
        self.assertEqual(spooler_bridge.COLOUR_CAP, filmatch.DELTA_E_NEAR)
        self.assertEqual(printsetup.COLOUR_FAR, filmatch.DELTA_E_FAR)
        self.assertEqual(sm.best_spool.__defaults__[-1], filmatch.DELTA_E_NEAR)

    def test_far_colours_are_never_the_same_spool(self):
        """Red against blue: no pick at any cap on the delta_e scale (redmean 120 there would take anything)."""
        spool = {"vendor": "eSun", "material": "PLA", "colour": "#FF0000"}
        presets = [{"name": "eSun PLA Blue", "vendor": "eSun", "colour": "#0000FF"}]
        self.assertIsNone(spooler_bridge.preset_for_spool(presets, spool))
        self.assertIsNone(sm.best_spool({"type": "PLA", "color": [255, 0, 0]}, [{"id": 1, "material": "PLA", "colour": "#0000FF"}]))

    def test_near_shades_still_match(self):
        spool = {"vendor": "eSun", "material": "PLA", "colour": "#D02727"}
        presets = [{"name": "eSun PLA Red", "vendor": "eSun", "colour": "#FF0000"},
                   {"name": "eSun PLA Black", "vendor": "eSun", "colour": "#000000"}]
        self.assertEqual(spooler_bridge.preset_for_spool(presets, spool), "eSun PLA Red")
        self.assertEqual(sm.best_spool({"type": "PLA", "color": [208, 39, 39]},
                                       [{"id": 1, "material": "PLA", "colour": "#FF0000"}])["id"], 1)

    def test_material_still_outweighs_colour_in_the_print_setup(self):
        """A same-material slot of another colour beats a same-colour slot of another material."""
        slots = [slot(0, "PETG", [255, 0, 0]), slot(1, "PLA", [0, 0, 255])]
        self.assertEqual(printsetup.auto_match([{"index": 0, "type": "PLA", "colour": "#FF0000"}], slots, "ace_direct"), {0: 1})

    def test_the_colour_hint_uses_delta_e_far(self):
        slots = [slot(0, "PLA", [255, 215, 0])]
        near = [{"index": 0, "type": "PLA", "colour": "#E4BD68"}]     # gold against honey: delta_e 12
        far = [{"index": 0, "type": "PLA", "colour": "#3F8FD8"}]
        self.assertEqual(printsetup.check(near, slots, "ace_direct", {0: 0})[2], [])
        self.assertEqual([h["kind"] for h in printsetup.check(far, slots, "ace_direct", {0: 0})[2]], ["colour"])


if __name__ == "__main__":
    unittest.main()
