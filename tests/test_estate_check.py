import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import estate_check


class EstateCheck(unittest.TestCase):
    def test_safe_corrections_and_issues(self):
        a = {"systemName": " c1-01 ", "serialNumber": "S1", "systemState": "ok", "capacityUsedKB": "1024", "clusterCapacityUtilPct": 140,
             "hwEndOfSupport": "2020-01-01", "hwEndOfAvailability": "2021-01-01", "osVersion": "9.15.1P3", "latestAsupDate": "01 Nov 2026"}
        b = {"systemName": "c1-02", "serialNumber": "S1", "efficiencyRatio": "abc", "osVersion": "weird", "platform": "AFF"}
        r = estate_check.normalise([a, b])
        self.assertEqual(r["checked"], 2)
        self.assertEqual((a["systemName"], a["systemState"], a["capacityUsedKB"]), ("c1-01", "OK", 1024))
        self.assertTrue(a["latestAsupDate"].startswith("2026-11-01"))
        probs = {(i["serial"], i["field"]) for i in r["issues"]}
        self.assertIn(("S1", "clusterCapacityUtilPct"), probs)
        self.assertIn(("S1", "hwEndOfSupport"), probs)
        self.assertIn(("S1", "efficiencyRatio"), probs)
        self.assertIn(("S1", "osVersion"), probs)
        self.assertIn(("S1", "serialNumber"), probs)

    def test_storagegrid_release_not_flagged_and_clean_record_is_quiet(self):
        s = {"systemName": "g1", "serialNumber": "G1", "platform": "StorageGRID", "osVersion": "11.8.0"}
        o = {"systemName": "n", "serialNumber": "N1", "osVersion": "9.16.1P4", "systemState": "OK"}
        r = estate_check.normalise([s, o, None])
        self.assertEqual(r["issues"], [])
        self.assertEqual(r["fixed"], {})


if __name__ == "__main__":
    unittest.main()
