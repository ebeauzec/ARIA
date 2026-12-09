"""The nodes of one cluster get one release even when Active IQ and a direct read spell the cluster name in different letter case.
The cluster lookups use the unit key (lower-cased cluster name), not the raw name. ARIA_APP_JS replaces the source for mutation checks."""
import os
import unittest
from pathlib import Path

APP = os.environ.get("ARIA_APP_JS") or str(Path(__file__).resolve().parent.parent / "app.js")


class ClusterTargetCase(unittest.TestCase):
    def test_lookups_use_the_unit_key(self):
        src = Path(APP).read_text(encoding="utf-8")
        i = src.index("function _commonTargetsFor(")
        seg = src[i:src.index("function _dfRecNote(", i)]
        self.assertEqual(seg.count("_unitOf(s).key"), 1)
        self.assertEqual(seg.count("'|' + _unitOf(s).key"), 1)
        self.assertIn("'|' + _unitOf(sys).key) || null", seg)
        self.assertNotIn("_unitOf(s).name", seg)
        self.assertNotIn("_unitOf(sys).name", seg)
        j = src.index("function _fleetTargets(") if "function _fleetTargets(" in src else 0
        self.assertNotIn("'|' + _unitOf(s).name, c = cluster.get(k)", src)


if __name__ == "__main__":
    unittest.main()
