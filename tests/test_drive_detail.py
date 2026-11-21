import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server


class DriveDetail(unittest.TestCase):
    def test_summary(self):
        sh = [{"drives": {"drives": [
            {"mode": "SPARE", "powerOnHours": 50000, "firmwareRevision": "NA01", "hardwareModel": {"name": "X371"}, "secondaryPath": "a"},
            {"mode": "SHARED", "powerOnHours": 8766, "firmwareRevision": "NA01", "hardwareModel": {"name": "X371"}, "secondaryPath": None},
        ]}}, {"drives": None}]
        d = server._drive_detail_summary(sh)
        self.assertEqual(d["drives"], 2)
        self.assertEqual(d["modes"], {"SPARE": 1, "SHARED": 1})
        self.assertEqual(d["firmware"], {"NA01": 2})
        self.assertEqual(d["noSecondPath"], 1)
        self.assertEqual(d["powerOnYears"]["over5"], 1)
        self.assertEqual(d["powerOnYears"]["oldest"], 5.7)

    def test_tiered_measured(self):
        self.assertEqual(server._tiered_measured_tb({"workload": {"tieredKiB": 1024 ** 3 * 2}}), 2.0)
        self.assertIsNone(server._tiered_measured_tb({"workload": {"tieredKiB": 0}}))
        self.assertIsNone(server._tiered_measured_tb(None))

    def test_empty(self):
        self.assertIsNone(server._drive_detail_summary([]))
        self.assertIsNone(server._drive_detail_summary(None))


if __name__ == "__main__":
    unittest.main()
