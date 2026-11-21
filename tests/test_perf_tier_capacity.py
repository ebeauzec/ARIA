"""Performance-tier capacity (5.6.706): Active IQ's usedPerformanceTierKiB is the use judged against usable capacity; physical.usedKiB can run far above it.

Checked on a live capture: usable capacity x utilisation reproduces Active IQ's performance-tier use (46 watchlists, median ratio 1.00), while physical.usedKiB was 129-240% of
usable on several clusters. Also the ship-date and age fallbacks, and that the harvest asks for the field.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('function _capPair('), b = src.indexOf('// Nodes of one cluster often report');
const ctx = { Math };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__p = _capPair;', ctx);
console.log(JSON.stringify(ctx.__p(JSON.parse(process.argv[3]), process.argv[4])));
"""


def _pair(s, basis="usable"):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(s), basis], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


class PerfTierTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "node not installed")
    def test_use_is_the_performance_tier_figure_not_the_all_tier_one(self):
        s = {"clusterPerfTierUsedTB": 57, "clusterCapacityUtilPct": 58, "efficiency": {"physicalUsedTB": 817, "usableCapacityTB": 99.3, "rawCapacityTB": 118.5}}
        p = _pair(s)
        self.assertEqual(p["used"], 57)
        self.assertAlmostEqual(p["total"], 99.3)
        self.assertAlmostEqual(p["over"], 760)            # reported above the performance tier, named rather than hidden

    @unittest.skipUnless(NODE, "node not installed")
    def test_without_the_field_the_older_rule_still_applies(self):
        s = {"clusterCapacityUtilPct": 58, "efficiency": {"physicalUsedTB": 817, "usableCapacityTB": 99.3}}
        p = _pair(s)
        self.assertAlmostEqual(p["used"], 99.3 * 0.58, places=1)

    def test_ship_date_and_age_fall_back_to_the_shipment_date(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        i, j = src.index("def _ship_date_of"), src.index("def _build_platform_extras")
        ns = {}
        exec("from datetime import datetime\n" + src[i:j], ns)
        self.assertEqual(ns["_ship_date_of"]({"pExtras": {"shipDate": "2019-05-20T00:00:00.000Z"}}), "2019-05-20T00:00:00.000Z")
        self.assertEqual(ns["_ship_date_of"]({"originalShipDate": "2020-01-01"}), "2020-01-01")
        self.assertEqual(ns["_age_of"]({"ageInYears": 7}), 7)                                                     # a plausible reported age stands
        self.assertIsNotNone(ns["_age_of"]({"ageInYears": None, "pExtras": {"shipDate": "2019-05-20"}}))         # missing: counted from the shipment date
        self.assertGreaterEqual(ns["_age_of"]({"ageInYears": -7972, "pExtras": {"shipDate": "2019-05-20"}}), 0)  # impossible: counted from it too
        self.assertIsNone(ns["_age_of"]({"ageInYears": None}))

    def test_the_harvest_does_not_add_a_field_to_its_systems_query(self):
        # 5.6.706 added usedPerformanceTierKiB to the systems selections and Active IQ answered "Maximum height (field count) limit exceeded" for every watchlist, so the harvest fell
        # back to thinner tiers. The figure is usable capacity x utilisation instead (equal to it on a live capture), so the selection must stay as it was.
        # Since 5.6.728 the monthly history asks for it in its own small query (ONTAP_PERF_HISTORY_FIELDS), never in the systems selections.
        import json
        q = json.loads((ROOT / "api_queries.json").read_text(encoding="utf-8"))
        q = {**{k: v for k, v in q.items() if k != "fragments"}, **(q.get("fragments") or {})}
        offenders = [k for k, v in q.items() if k != "ONTAP_PERF_HISTORY_FIELDS" and "usedPerformanceTierKiB" in json.dumps(v)]
        self.assertEqual(offenders, [])
        self.assertIn('"clusterPerfTierUsedTB"', (ROOT / "server.py").read_text(encoding="utf-8"))
        self.assertIn("clusterPerfTierUsedTB", (ROOT / "direct_adapter.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
