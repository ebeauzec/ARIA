"""The MTU mismatch evidence of the configuration review: one line per broadcast domain once more than three domains differ,
so a large cluster does not produce one 1,000-character paragraph in the documents. ARIA_APP_JS replaces the source for mutation checks."""
import os
import re
import unittest
from pathlib import Path

APP = os.environ.get("ARIA_APP_JS") or str(Path(__file__).resolve().parent.parent / "app.js")


class MtuEvidenceLayout(unittest.TestCase):
    def test_domains_go_on_separate_lines_when_many(self):
        src = Path(APP).read_text(encoding="utf-8")
        i = src.index("id: 'mtu', src: 'aria'")
        seg = src[i:i + 1500]
        self.assertRegex(seg, r"\.join\(bad\.length > 3 \? '\\n' : '; '\)")
        self.assertIn(".join(' but ')", seg)


if __name__ == "__main__":
    unittest.main()
