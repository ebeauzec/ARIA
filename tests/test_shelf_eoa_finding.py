"""Risk 508 (app.js, D3): disk shelves past end of availability, from the dates Active IQ reports for the shelf model."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const a = src.indexOf('// D3. Disk shelves'), b = src.indexOf('// E. CVE/Advisory Version-Range');
const body = src.slice(a, b);
const run = new Function('state', 's', 'isStorageGrid', 'isEseries', 'risks', body + '\nreturn risks;');
const systems = JSON.parse(process.argv[2]);
console.log(JSON.stringify(systems.map(s => run({ systems: systems }, s, false, false, []))));
"""


def run(systems):
    if not NODE:
        raise unittest.SkipTest("node not found")
    out = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js"), json.dumps(systems)], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def shelf(model, eoa="", eos="", sid="1.1"):
    return {"shelfId": sid, "serialNumber": "S" + sid, "hardwareModel": {"name": model, "endOfAvailability": eoa, "endOfHwSupport": eos}}


class ShelfEoa(unittest.TestCase):
    def test_past_dates_raise_one_finding_naming_models_and_ids(self):
        r = run([{"shelves": [shelf("DS2246", "2019-12-09", "2025-01-31", "10"), shelf("DS2246", "2019-12-09", "2025-01-31", "11"), shelf("DS4486", "2019-02-11", "2024-03-31", "20")]}])[0]
        self.assertEqual(len(r), 1)
        f = r[0]
        self.assertEqual((f["id"], f["severity"]), (508, "high"))
        for w in ("DS2246", "DS4486"):
            self.assertIn(w, f["description"])
        self.assertIn("2 shelves of model DS2246 (shelf ID 10, 11)", f["remediationPlan"]["cause"])
        self.assertIn("(passed)", f["remediationPlan"]["cause"])

    def test_models_without_a_date_or_with_a_future_date_are_not_reported(self):
        r = run([{"shelves": [shelf("DS224-12"), shelf("NS224NSM100", "", ""), shelf("DSX", "2099-01-01", "2104-01-01")]}])[0]
        self.assertEqual(r, [])

    def test_far_support_end_is_medium(self):
        r = run([{"shelves": [shelf("DSY", "2020-01-01", "2099-01-01")]}])[0]
        self.assertEqual(r[0]["severity"], "medium")

    def test_cluster_nodes_raise_it_once(self):
        sh = [shelf("DS2246", "2019-12-09", "2025-01-31")]
        a = {"serialNumber": "A1", "customerName": "C", "clusterName": "cl", "shelves": sh}
        b = {"serialNumber": "B2", "customerName": "C", "clusterName": "cl", "shelves": sh}
        r = run([a, b])
        self.assertEqual([len(x) for x in r], [1, 0])
        self.assertIn("on this cluster", r[0][0]["description"])

    def test_dates_from_the_shelf_summary_add_models_the_shelves_do_not_date(self):
        summ = [{"count": 3, "hardwareModel": {"name": "DSNEW", "endOfAvailability": "2020-01-01", "endOfHwSupport": "2024-01-01"}, "moduleHardwareModel": {"name": "IOMX"}},
                {"count": 2, "hardwareModel": {"name": "DS2246", "endOfAvailability": "2019-12-09"}, "moduleHardwareModel": {"name": "IOM6"}}]
        r = run([{"shelves": [shelf("DS2246", "2019-12-09", "2025-01-31")], "shelvesSummary": summ}])[0]
        self.assertEqual(len(r), 1)
        self.assertIn("3 shelves of model DSNEW", r[0]["remediationPlan"]["cause"])
        self.assertIn("1 shelf of model DS2246", r[0]["remediationPlan"]["cause"])   # the shelf list wins for a model it already dates
        self.assertIn("4 shelves", r[0]["description"])

    def test_single_shelf_wording(self):
        r = run([{"shelves": [shelf("DS4246", "2019-12-09", "2025-01-31")]}])[0]
        self.assertIn("1 shelf of model DS4246", r[0]["remediationPlan"]["cause"])
        self.assertNotIn("shelfves", json.dumps(r))


if __name__ == "__main__":
    unittest.main()
