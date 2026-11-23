"""Hardware dates Active IQ reports per model are kept locally for directly collected systems (tools/derived_reference.write_model_lifecycle)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import derived_reference as dr  # noqa: E402


class ModelLifecycle(unittest.TestCase):
    def test_learns_platform_and_shelf_dates_and_keeps_them(self):
        d = tempfile.mkdtemp()
        dr.write_model_lifecycle(d, [{"model": "AFF A300", "hwEndOfAvailability": "2021-06-30T00:00:00Z", "hwEndOfSupport": "2026-06-30",
                                      "shelves": [{"hardwareModel": {"name": "DS2246", "endOfAvailability": "2019-12-09", "endOfHwSupport": "2025-01-31"}}, {"hardwareModel": {"name": "DS224-12"}}]}])
        dr.write_model_lifecycle(d, [{"model": "AFF-A300"}])   # a later harvest with no dates must not erase them
        t = json.load(open(os.path.join(d, "model_lifecycle.json")))
        self.assertEqual(t["platforms"]["A300"], {"eoa": "2021-06-30", "eos": "2026-06-30"})
        self.assertEqual(t["shelves"], {"DS2246": {"eoa": "2019-12-09", "eos": "2025-01-31"}})


if __name__ == "__main__":
    unittest.main()
