"""Regressions (ui-foundation 5.19.7 filmatch): a PET-CF spool is reported as a PET-CF preset when one exists, never
plain PETG; a PA6-CF or PA12-CF spool as its own preset, never plain PA or the other nylon (5.19.9). Run: python3 -m unittest tests/test_petcf.py -v"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import test_plugin  # noqa: E402,F401  (installs the fake orca module first)
import filmatch  # noqa: E402
import spooler_bridge as sb  # noqa: E402

PET_CF, PETG = "Generic PET-CF @Anycubic Kobra X", "Generic PETG @Anycubic Kobra X"


def ctx(ids):
    return {"presets": [], "label": "Anycubic Kobra X", "users": [], "profiles": {}, "stores": [], "ids": ids}


class PetCf(unittest.TestCase):
    def slot(self, kind):
        return {"type": kind, "color": [20, 20, 20], "global_index": 0, "status": 5}

    def test_a_pet_cf_spool_picks_the_pet_cf_preset(self):
        for kind in ("PET-CF", "PET CF", "pet-cf"):
            match = sb.slot_match(ctx({PET_CF: "OFpetcf1", PETG: "OFYPdQJh"}), self.slot(kind), None)
            self.assertEqual(match["name"], PET_CF, kind)

    def test_plain_petg_still_picks_petg(self):
        match = sb.slot_match(ctx({PET_CF: "OFpetcf1", PETG: "OFYPdQJh"}), self.slot("PETG"), None)
        self.assertIn(match["name"], (PETG, "Generic PETG"))   # a PETG preset, never the PET-CF one

    def test_no_pet_cf_preset_keeps_the_generic_fallback(self):
        match = sb.slot_match(ctx({PETG: "OFYPdQJh"}), self.slot("PET-CF"), None)
        self.assertEqual(match["name"], "Generic PETG")   # nothing of its own: the family's Generic, as before

    def test_the_ranking_puts_pet_cf_first(self):
        ranked = filmatch.rank_filament_presets(["Generic PETG", PET_CF, PETG], {"type": "PET-CF"}, None, "Kobra X")
        self.assertEqual(ranked[0]["name"], PET_CF)


class PaCf(unittest.TestCase):
    PRESETS = {"Generic PA6-CF @Anycubic Kobra X": "a", "Generic PA @Anycubic Kobra X": "b",
               "Generic PA12-CF @Anycubic Kobra X": "c"}

    def test_each_nylon_cf_picks_its_own(self):
        for kind, want in (("PA6-CF", "Generic PA6-CF @Anycubic Kobra X"), ("PA12-CF", "Generic PA12-CF @Anycubic Kobra X")):
            match = sb.slot_match(ctx(self.PRESETS), {"type": kind, "color": [0, 0, 0], "global_index": 0, "status": 5}, None)
            self.assertEqual(match["name"], want, kind)


if __name__ == "__main__":
    unittest.main()
