"""StorageGRID capacity is read the way Active IQ defines it: usedData already holds the metadata, Active IQ's monthly usedKiB adds the
metadata reserve, and months after the last AutoSupport are projections. Demo numbers only."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIB_TB = 1024 ** 3


def _server():
    if "server" in sys.modules:
        return sys.modules["server"]
    spec = importlib.util.spec_from_file_location("server", ROOT / "server.py")
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except SystemExit:
        pass
    return mod


def _site(reported="2026-12-05T08:00:00Z"):
    resv = 10 * KIB_TB
    cfg = {"usedDataKiB": 500 * KIB_TB, "usedMetadataKiB": 4 * KIB_TB, "reservedMetadataKiB": resv, "usableKiB": 490 * KIB_TB}
    months = [{"month": m, "configured": {"usedKiB": (u + 10) * KIB_TB, "usedDataKiB": None}, "physical": {"actualKiB": 1000 * KIB_TB}}
              for m, u in (("2026-10", 480), ("2026-11", 495), ("2026-12", 500), ("2027-01", 510))]
    return {"name": "SITE1", "siteCapacity": {"reportedOn": reported, "configured": cfg, "physical": {"actualKiB": 1000 * KIB_TB}}, "monthlyCapacity": months}


class GridCapacityReading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _server()._build_platform_extras({"gridSites": [_site()]})["siteCapacity"][0]

    def test_site_used_is_object_data_only(self):
        self.assertEqual(self.out["usedTB"], 500.0)           # not 504: the metadata is already inside usedData

    def test_monthly_series_is_filled_and_on_the_same_basis(self):
        by = {m["month"]: m["usedTB"] for m in self.out["monthly"]}
        self.assertEqual(by["2026-12"], 500.0)                # usedKiB 510 minus the 10 reserve equals the current figure
        self.assertEqual(by["2026-10"], 480.0)

    def test_months_after_the_last_report_are_projected(self):
        flags = {m["month"]: m["projected"] for m in self.out["monthly"]}
        self.assertEqual(flags, {"2026-10": False, "2026-11": False, "2026-12": False, "2027-01": True})


class ArchitectureModel(unittest.TestCase):
    def test_volume_name_normalisation_pairs_dr_copies(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import architecture_model as A
        self.assertEqual(A._norm_volume("ESXC_shared_09_dr"), A._norm_volume("ESXC_shared_09"))
        self.assertEqual(A._norm_volume("DR_sms_gw"), A._norm_volume("sms_gw"))

    def test_rules_file_has_no_customer_words(self):
        import json
        txt = (ROOT / "tools" / "architecture_rules.json").read_text(encoding="utf-8").lower()
        for w in ("stc", "saudi", "riyadh", "jeddah", "dammam"):
            self.assertNotIn(w, txt)

    def test_classify_reads_trident_volume_as_kubernetes(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import architecture_model as A
        self.assertIn("kubernetes", A.classify(["trident_pvc_1234"], "volume"))


if __name__ == "__main__":
    unittest.main()
