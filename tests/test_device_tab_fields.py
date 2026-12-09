"""Neon review #18: the Device tab's page may not change what only Kobra Control's own tab may (plugin.BROWSER_LOCKED:
the save is refused there with TabOnly). Every such field is disabled on that page, so nothing invites a refused save."""

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "tests")]

import test_plugin  # noqa: E402,F401  (the fake orca, before plugin)
import plugin  # noqa: E402

COMPONENTS = os.path.join(ROOT, "ui", "src", "components")
FIELD_IDS = {"bridge_enabled": "c-bridge", "bridge_port": "c-bridge-port", "ffmpeg_path": "c-ffmpeg", "console_enabled": "c-console"}


def tag_with_id(field_id):
    """The opening tag of the component that carries input id / id field_id."""
    for name in os.listdir(COMPONENTS):
        with open(os.path.join(COMPONENTS, name), encoding="utf-8") as f:
            text = f.read()
        for tag in re.findall(r"<[A-Z][A-Za-z]*\s[^<>]*>", text):
            if re.search(r'\b(?:input-id|id)="%s"' % re.escape(field_id), tag):
                return tag
    return None


class DeviceTabLockedFields(unittest.TestCase):
    def test_every_tab_only_setting_is_disabled_on_the_device_tab(self):
        self.assertEqual(set(FIELD_IDS), set(plugin.BROWSER_LOCKED))
        for key, field_id in FIELD_IDS.items():
            with self.subTest(key=key):
                tag = tag_with_id(field_id)
                self.assertIsNotNone(tag, field_id)
                self.assertIn(':disabled="deviceTab"', tag)


if __name__ == "__main__":
    unittest.main()
