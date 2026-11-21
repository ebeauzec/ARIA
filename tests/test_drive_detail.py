import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server


class DriveDetail(unittest.TestCase):
    def test_summary(self):
        sh = [{"serialNumber": "S1", "isInternal": True, "drives": {"drives": [
            {"mode": "SPARE", "powerOnHours": 50000, "firmwareRevision": "NA01", "hardwareModel": {"name": "X371"}},
            {"mode": "SHARED", "powerOnHours": 8766, "firmwareRevision": "NA01", "hardwareModel": {"name": "X371"}}]}},
              {"serialNumber": "S2", "isInternal": False, "drives": {"drives": [{"mode": "SHARED", "powerOnHours": 100, "secondaryPath": None}]}}, {"drives": None}]
        d = server._drive_detail_summary(sh)["shelves"]
        self.assertEqual(len(d), 2)
        self.assertEqual((d[0]["serial"], d[0]["internal"], d[0]["drives"]), ("S1", True, 2))
        self.assertEqual(d[0]["modes"], {"SPARE": 1, "SHARED": 1})
        self.assertEqual(d[0]["firmware"], {"NA01": 2})
        self.assertEqual(d[0]["noSecondPath"], 2)
        self.assertEqual((d[0]["hoursN"], d[0]["hoursSum"], d[0]["maxHours"], d[0]["over5"]), (2, 58766, 50000, 1))
        self.assertEqual((d[1]["internal"], d[1]["noSecondPath"]), (False, 1))

    def test_tiered_measured(self):
        self.assertEqual(server._tiered_measured_tb({"workload": {"tieredKiB": 1024 ** 3 * 2}}), 2.0)
        self.assertIsNone(server._tiered_measured_tb({"workload": {"tieredKiB": 0}}))
        self.assertIsNone(server._tiered_measured_tb(None))

    def test_more_detail_reducers(self):
        self.assertEqual(server._shelf_detail({"shelves": [{"serialNumber": "S1", "moduleType": "NSM16E", "logicalIdentifier": "0x1"}]}), {"S1": {"moduleType": "NSM16E", "logicalIdentifier": "0x1"}})
        self.assertIsNone(server._shelf_detail({"shelves": [{"serialNumber": "S1"}]}))
        lf = server._lif_failover_summary({"cluster": {"vservers": [{"name": "v", "logicalInterfaces": [
            {"name": "a", "failoverConfiguration": {"isAutoRevertToHomeEnabled": False, "groupName": "g"}}, {"name": "b", "failoverConfiguration": {"isAutoRevertToHomeEnabled": True}}]}]}})
        self.assertEqual((lf["lifs"], lf["autoRevertOff"], lf["groups"]), (2, ["v/a"], ["g"]))
        h = server._perf_history({"cluster": {"monthlyCapacity": [{"month": "2026-02", "physical": {"usedPerformanceTierKiB": 5}}, {"month": "2026-01", "physical": {"usedPerformanceTierKiB": 4}}, {"month": "2025-12", "physical": {}}]}})
        self.assertEqual([x["month"] for x in h], ["2026-01", "2026-02"])
        self.assertEqual(server._site_carbon({"site": {"carbonEmission": {"emissionFactorPerKwh": 0.3, "carbonMitigation": {"mitigationPercentage": 10}}}})["emissionFactorPerKwh"], 0.3)
        self.assertIsNone(server._site_carbon({"site": None}))

    def test_empty(self):
        self.assertIsNone(server._drive_detail_summary([]))
        self.assertIsNone(server._drive_detail_summary(None))


if __name__ == "__main__":
    unittest.main()
