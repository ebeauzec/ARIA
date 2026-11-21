import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools")); sys.path.insert(0, ROOT)
import direct_ontap, server


class DirectDriveDetail(unittest.TestCase):
    def test_same_numbers_as_the_harvest(self):
        disks = [{"container_type": "spare", "firmware_version": "NA01", "model": "X371", "stats": {"power_on_hours": 50000}, "paths": [1, 2], "shelf": {"uid": "u1"}},
                 {"container_type": "shared", "firmware_version": "NA01", "model": "X371", "stats": {"power_on_hours": 8766}, "paths": [1], "shelf": {"uid": "u1"}}]
        d = direct_ontap._drive_detail(disks)
        h = server._drive_detail_summary([{"serialNumber": "S1", "drives": {"drives": [
            {"mode": "SPARE", "powerOnHours": 50000, "firmwareRevision": "NA01", "hardwareModel": {"name": "X371"}, "secondaryPath": "a"},
            {"mode": "SHARED", "powerOnHours": 8766, "firmwareRevision": "NA01", "hardwareModel": {"name": "X371"}}]}}])["shelves"][0]
        d = d["shelves"][0]
        self.assertEqual(d["uid"], "u1")
        for k in ("drives", "modes", "firmware", "models", "noSecondPath", "hoursN", "hoursSum", "maxHours", "over5"):
            self.assertEqual(d[k], h[k], k)
        self.assertIsNone(direct_ontap._drive_detail([]))


if __name__ == "__main__":
    unittest.main()
