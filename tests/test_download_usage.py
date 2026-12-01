"""File names say what a download is for (app.js, _dlUsage / _dlFilename): Management (to present), Working (all the detail), Presentation (decks), Data. Skipped without node."""
import json, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const _DL_USAGE_RE'), b = src.indexOf('// ── Documents carry no product name');
const ctx = { console, RegExp, Date, String };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__f = _dlFilename; this.__u = _dlUsage;', ctx);
console.log(JSON.stringify(JSON.parse(process.argv[3]).map(([t, e]) => [ctx.__u(t, e), ctx.__f(t, 'Cust', e)])));
"""


class DownloadUsage(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_usage_prefixes(self):
        cases = [["Executive Summary", "docx"], ["Management Summary", "txt"], ["Management Summary", "pptx"], ["Technical Risks", "docx"], ["CLI Runbooks and Upgrade Execution Plans", "txt"],
                 ["Risk and Remediation Brief", "txt"], ["Technical Solution and Architecture Proposal", "txt"], ["Security Posture Executive Brief", "txt"], ["Systems Audit", "csv"], ["Sales Refresh and Renewal Proposal", "txt"]]
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(cases)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
        got = [x[0] for x in json.loads(r.stdout)]
        self.assertEqual(got, ["Management", "Management", "Presentation", "Working", "Working", "Working", "Working", "Management", "Data", "Management"])
        self.assertTrue(json.loads(r.stdout)[0][1].startswith("Management - Executive Summary - Cust - "))


if __name__ == "__main__":
    unittest.main()
