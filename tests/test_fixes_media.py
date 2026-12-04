"""A bug in jobs.py found in the December 2026 review, with the test that failed before its fix.
Run: python3 -m unittest tests/test_fixes_media.py -v"""

import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "src", "kobracontrol"), os.path.join(ROOT, "tests")]

import jobs  # noqa: E402
import kobra  # noqa: E402


class PlateIndexDigits(unittest.TestCase):
    """jobs.py:66 guards int(plate_index) with str.isdigit(), which is True for superscripts and other Unicode
    digits int() refuses ("²", "①"): plate_source then raises a bare ValueError instead of falling back to plate 1
    (or a KobraError), and check_gcode/print_job callers get an unexpected exception type."""

    def test_unicode_digit_plate_index_falls_back_or_refuses_cleanly(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "a.3mf")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("Metadata/plate_1.gcode", "G28\n")
        for plate in ("²", "①"):
            try:
                with jobs.plate_source(path, plate) as (src, _, _):
                    self.assertEqual(src.read(), b"G28\n")
            except kobra.KobraError:
                pass   # a clean refusal is fine too


if __name__ == "__main__":
    unittest.main()
