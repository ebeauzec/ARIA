"""Wording and arithmetic fixes of the document clean-up pass: clipped guidance titles, firmware parts nothing reports on, run-together site text.

Small helpers are cut out of app.js and run in node (skipped without it). The source file can be replaced with ARIA_APP_JS to check that a test fails without its fix.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
APP = os.environ.get("ARIA_APP_JS") or str(ROOT / "app.js")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const line = n => { const i = src.indexOf(n); if (i < 0) throw new Error('missing ' + n); return src.slice(i, src.indexOf('\n', i)); };
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); return src.slice(i, src.indexOf('\n}\n', i) + 3); };
const ctx = { console, Math, Number, String, Array, Object, Set };
vm.createContext(ctx);
vm.runInContext(line('const _rrClip =') + '\n' + fn('_dfFwLine') + '\nthis.api = { _rrClip, _dfFwLine };', ctx);
const input = JSON.parse(process.argv[3]);
console.log(JSON.stringify({ clip: ctx.api._rrClip(input.title, 60), fw: ctx.api._dfFwLine(input.fw, true) }));
"""


def run(title, fw):
    d = tempfile.mkdtemp()
    h = Path(d) / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    out = subprocess.run([NODE, str(h), APP, json.dumps({"title": title, "fw": fw})], capture_output=True, text=True, encoding="utf-8")
    shutil.rmtree(d, ignore_errors=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node not installed")
class Wording(unittest.TestCase):
    def test_clipped_title_ends_on_a_whole_word(self):
        t = "LDAP connections to Active Directory fail with Invalid Credentials after Microsoft October 2026 domain controller updates"
        c = run(t, {"overallFwScore": 50})["clip"]
        self.assertLessEqual(len(c), 60)
        self.assertTrue(c.endswith("…"))
        self.assertFalse(c.endswith(" d…") or c.endswith("..."))
        self.assertIn(c[:-1].rsplit(" ", 1)[-1], t.split())

    def test_firmware_part_nothing_reports_on_is_not_0_percent(self):
        fw = {"overallFwScore": 58, "spPct": 64, "mbPct": 73, "dqpPct": 26, "shelfPct": 0, "drivePct": 89,
              "spTotal": 10, "mbTotal": 10, "dqpTotal": 10, "shelfFwTotal": 0, "drvTotal": 10}
        self.assertIn("Shelf not reported", run("x", fw)["fw"])


if __name__ == "__main__":
    unittest.main()
