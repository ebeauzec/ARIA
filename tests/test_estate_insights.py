import json, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
H = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// ── Estate Insights'), b = src.indexOf('// ── Management Software (TAM view)');
if (a < 0 || b < 0) { console.error('markers'); process.exit(2); }
const ctx = { console, String, Set, Map, Number, Math, Date, Object, Array, JSON, parseFloat, localStorage: { getItem: () => '10', setItem() {}, removeItem() {} }, document: { getElementById: () => null } };
ctx._driveInventory = () => []; ctx.state = {}; ctx._normaliseEstate = () => ({ checked: 2, fixed: {}, issues: [], bySource: {} }); ctx._dkCapReps = s => s; ctx._unitOf = s => ({ key: s.serialNumber, name: s.systemName }); ctx._capacityUsedPct = s => s.util; ctx._platformFamily = s => 'ontap';
ctx._capPair = () => null; ctx.computeFleetCapacitySummary = () => ({ fleetGrowthGBDay: 1024, savedTB: 100 }); ctx._dfDays = d => { const t = d ? Date.parse(d) : NaN; return isNaN(t) ? null : Math.ceil((t - Date.now()) / 86400000); };
ctx._dfForecastSplit = () => ({ forecastRows: [{ system: 'a', customer: 'c', powerW: 500, carbonKg: 20 }] }); ctx._esc = x => String(x); ctx._dfPlural = (n, w, w2) => n + ' ' + (n === 1 ? w : (w2 || w + 's')); ctx._wdTable = (h, r) => h.join('|') + '\n' + r.map(x => x.join('|')).join('\n') + '\n\n';
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__m = _insModel(__sys); this.__t = _insMd(__sys, "lines", 5); this.__h = _renderEstateInsights(__sys);', Object.assign(ctx, { __sys: JSON.parse(process.argv[3]) }));
console.log(JSON.stringify({ m: ctx.__m, t: ctx.__t, h: ctx.__h.length }));
"""


@unittest.skipUnless(NODE, "node not installed")
class EstateInsights(unittest.TestCase):
    def test_model_and_text(self):
        soon = "2027-01-01"
        sys_ = [{"systemName": "c1", "serialNumber": "1", "customerName": "Cust", "util": 80, "projections": {"daysToLimit": 100}, "efficiency": {"rawCapacityTB": 100},
                 "siteName": "S1", "model": "FAS8200", "perfTierHistory": [{"month": "2026-%02d" % i, "usableKiB": 100 * 1024 ** 3, "perfUsedKiB": (50 + i) * 1024 ** 3} for i in range(1, 7)], "siteCarbon": {"emissionFactorPerKwh": 0.33}, "hwEndOfSupport": soon, "_directFilled": {"osVersion": 1}},
                {"systemName": "c2", "serialNumber": "2", "customerName": "Cust", "util": 40, "efficiency": {"rawCapacityTB": 50}, "_direct": True}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.js"; p.write_text(H, encoding="utf-8")
            r = subprocess.run([NODE, str(p), str(ROOT / "app.js"), json.dumps(sys_)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout); m = o["m"]
        self.assertEqual((m["sources"]["both"], m["sources"]["direct"], m["sources"]["aiqOnly"]), (1, 1, 0))
        self.assertEqual(m["runway"][0]["days"], 100)
        self.assertEqual(m["money"]["savedValue"], 1000)         # 100 TB x 10 per TB per year
        self.assertEqual(m["refresh"][0]["model"], "FAS8200")
        self.assertEqual(m["sustain"]["powerW"], 500)
        self.assertEqual(m["runway"][0]["perfPerMonthTB"], 1.0)      # one TB a month on the performance tier
        self.assertEqual(m["sustain"]["carbonFactor"]["n"], 1)
        t = o["t"]["text"]
        self.assertIn("5. CAPACITY RUNWAY", t)
        self.assertIn("WHERE THE FIGURES COME FROM", t)
        self.assertGreater(o["h"], 500)


if __name__ == "__main__":
    unittest.main()
