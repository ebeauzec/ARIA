"""Risk instances carry the objects a finding names and the System Manager link (5.6.708), run time only, with a fall-back to the earlier query if Active IQ refuses the extra fields."""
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
const a = src.indexOf('function _affectedSteps('), b = src.indexOf('function _signInFixSteps(');
const ctx = {};
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__f = _affectedSteps;', ctx);
console.log(JSON.stringify(ctx.__f(JSON.parse(process.argv[3]), 5)));
"""


class RiskAffectedTests(unittest.TestCase):
    def test_queries(self):
        q = json.loads((ROOT / "api_queries.json").read_text(encoding="utf-8"))["graphql"]
        for f in ("affectedObjects", "systemManagerURL", "playbook"):
            self.assertIn(f, q["risk_instances_page"]["query"])
            self.assertNotIn(f, q["risk_instances_page_lite"]["query"])         # the earlier query, used when the extra fields are refused
        self.assertIn("correctiveAction", q["risk_instances_page_lite"]["query"])

    def test_harvest_falls_back_and_keeps_the_values_out_of_shared_files(self):
        s = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('"risk_instances_page_lite"', s)
        self.assertIn("the extra fields were refused", s)
        self.assertIn('risk_entry["affectedObjects"]', s)

    @unittest.skipUnless(NODE, "node not installed")
    def test_plan_lines(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            def run(r):
                p = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(r)], capture_output=True, text=True, timeout=60)
                assert p.returncode == 0, p.stderr
                return json.loads(p.stdout)
            lines = run({"affectedObjects": ["vol_a", "vol_b"], "systemManagerURL": "https://x.example/sm"})
            self.assertEqual(len(lines), 2)
            self.assertIn("vol_a, vol_b", lines[0])
            self.assertTrue(lines[0].startswith("5."))
            self.assertTrue(lines[1].startswith("6."))
            self.assertEqual(run({"affectedObjects": [], "systemManagerURL": ""}), [])       # nothing to say: nothing said


if __name__ == "__main__":
    unittest.main()
