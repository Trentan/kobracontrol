"""A bug in bambu.py found in the December 2026 review, with the tests that failed before its fix.
Run: python3 -m unittest tests/test_fixes_service.py -v"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import bambu  # noqa: E402


def bambu_slot(index, pos=0, box_id=0, status=5, typ="PLA", color=(255, 0, 0)):
    return {"index": index, "box_pos": pos, "box_id": box_id, "status": status, "type": typ, "color": list(color)}


class AmsBlockSortsBeforeItsGuard(unittest.TestCase):
    """bambu.py:77-80: ams_block skips "a malformed slot" (non-int index, index outside 0-3, negative box_pos) so it
    "never breaks the push", but it sorts the slots by (box_pos, index) first: one slot with a str or None index or
    box_pos next to a normal one raises TypeError before the guard runs, and the Device tab gets no AMS push."""

    def test_text_index_is_skipped_not_raised(self):
        block = bambu.ams_block([bambu_slot("1"), bambu_slot(2)])
        self.assertEqual([t.get("tray_type") for t in block["ams"][0]["tray"]], ["", "", "PLA", ""])

    def test_missing_box_position_is_skipped_not_raised(self):
        block = bambu.ams_block([bambu_slot(0, pos=None), bambu_slot(2)])
        self.assertEqual(len(block["ams"]), 1)


if __name__ == "__main__":
    unittest.main()
