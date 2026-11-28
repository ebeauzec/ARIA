"""Compatibility ranges read from the vendor's own pages (tools/imt_ranges.py): a range is added only when the page states it for the newest release; nothing is guessed."""
import json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import imt_ranges as R  # noqa: E402

OTV = "<html><body><table><tr><td>ONTAP systems</td><td>9.16.1, 9.17.1, 9.18.1, 9.19.1</td></tr><tr><td>VASA Provider</td><td>3.0</td></tr><tr><td>OVA Application</td><td>10.6</td></tr><tr><td>vCenter Server instances managed by ONTAP tools</td><td>8.0U3 onwards</td></tr></table></body></html>"
VEEAM = "<html><body><h1>Veeam Backup &amp; Replication 13</h1><p>NFS or SMB (CIFS) connectivity ONTAP cluster-mode versions 9.7 to 9.18 ONTAP 7-mode is not supported</p></body></html>"


def db():
    return {"_comment": "x",
            "vmware_otv": {"name": "OTV", "currentRecommended": "10.3", "latestReleased": "10.6", "versions": {"10.3": {"minOntap": "9.12.1", "maxOntap": "9.19.1", "status": "current"}}},
            "veeam": {"name": "Veeam", "currentRecommended": "12.3", "latestReleased": "13.1.2.57", "versions": {"12.3": {"minOntap": "9.8", "maxOntap": "9.19.1", "status": "current"}}},
            "host_utilities_linux": {"name": "HU", "currentRecommended": "7.2", "latestReleased": "8.0", "versions": {"7.2": {"minOntap": "9.8", "maxOntap": "9.19.1", "status": "current"}}}}


class Ranges(unittest.TestCase):
    def run_apply(self, pages):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "imt_interop.json"), "w", encoding="utf-8") as fh:
                json.dump(db(), fh)
            res = R.apply(d, lambda u: (pages.get(u), None if pages.get(u) else "none"))
            with open(os.path.join(d, "imt_interop.json"), encoding="utf-8") as fh:
                return res, json.load(fh)

    def test_stated_ranges_are_added_with_their_source_and_become_the_recommendation(self):
        res, out = self.run_apply({R.SOURCES["vmware_otv"]: OTV, R.SOURCES["veeam"]: VEEAM})
        o = out["vmware_otv"]
        self.assertEqual(o["currentRecommended"], "10.6")
        self.assertEqual((o["versions"]["10.6"]["minOntap"], o["versions"]["10.6"]["maxOntap"]), ("9.16.1", "9.19.1"))
        self.assertEqual(o["versions"]["10.3"]["status"], "supported")
        self.assertIn("ONTAP systems", o["versions"]["10.6"]["rangeQuote"])
        v = out["veeam"]["versions"]["13.1"]
        self.assertEqual((v["minOntap"], v["maxOntap"]), ("9.7", "9.18"))
        self.assertIn("notes", v)                                  # the vendor lists fewer ONTAP releases than the previous row: said, not hidden
        self.assertIn("host_utilities_linux", res["pending"])       # the vendor publishes no range: reported, not guessed
        self.assertNotIn("8.0", out["host_utilities_linux"]["versions"])

    def test_a_page_about_another_release_or_without_a_statement_changes_nothing(self):
        old_otv = OTV.replace("10.6", "10.4")
        res, out = self.run_apply({R.SOURCES["vmware_otv"]: old_otv, R.SOURCES["veeam"]: "<html>no range here</html>"})
        self.assertEqual(out["vmware_otv"]["currentRecommended"], "10.3")
        self.assertEqual(out["veeam"]["currentRecommended"], "12.3")
        self.assertIn("vmware_otv", res["pending"])
        self.assertIn("veeam", res["pending"])

    def test_an_unreachable_page_changes_nothing(self):
        res, out = self.run_apply({})
        self.assertEqual(res["added"], {})
        self.assertEqual(out["vmware_otv"]["currentRecommended"], "10.3")


if __name__ == "__main__":
    unittest.main()
