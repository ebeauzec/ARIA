"""An unquoted attribute value holding a colon (div[style*=position:fixed]) is not a valid selector: closest() throws.
ARIA_APP_JS replaces the source file for mutation checks."""
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = Path(os.environ.get("ARIA_APP_JS") or ROOT / "app.js")


class SelectorTests(unittest.TestCase):
    def test_no_unquoted_style_attribute_selector(self):
        s = APP.read_text(encoding="utf-8")
        bad = re.findall(r"\[style\*?=[^\]'\"]*:[^\]]*\]", s)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
