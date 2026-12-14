"""Upgrade section of the tickets and runbooks: a planned move that clears no listed finding is still written, and findings about the upgrade itself are named.

Helpers are cut out of app.js and run in node (skipped without it). ARIA_APP_JS replaces the source file to check that a test fails without its fix.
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
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); return src.slice(i, src.indexOf('\n}\n', i) + 3); };
const input = JSON.parse(process.argv[3]);
const V = t => { const m = /^9\.(\d+)\.(\d+)(?:P(\d+))?/.exec(t); return { text: t, n: [9, +m[1], +m[2], +(m[3] || 0)] }; };
const ctx = { console, Math, Number, String, Array, Object, Set, RegExp,
  _platformFamily: () => 'ontap',
  _dfVerCmp: (a, b) => { for (let i = 0; i < 4; i++) if (a.n[i] !== b.n[i]) return a.n[i] - b.n[i]; return 0; },
  _dfUpgradeLimits: () => [], versionLt: () => false, _dfLimitsText: () => '',
  _sysDecision: () => ({ target: input.target ? V(input.target) : null, current: V(input.current) }),
  _sysChangePlan: () => ({ target: V(input.target), recommended: input.rec ? V(input.rec) : null, recClears: [] }) };
vm.createContext(ctx);
vm.runInContext(fn('_dfMoveTarget') + fn('_dfRecNote') + fn('_dfUpgradeCautions') + '\nthis.api = { _dfMoveTarget, _dfRecNote, _dfUpgradeCautions };', ctx);
const sys = { upgrades: input.aiq ? { targetVersion: input.aiq } : {}, risks: input.risks || [] };
console.log(JSON.stringify({ move: ctx.api._dfMoveTarget(sys), rec: ctx.api._dfRecNote(sys), cautions: ctx.api._dfUpgradeCautions(sys) }));
"""


def run(**kw):
    d = tempfile.mkdtemp()
    h = Path(d) / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    out = subprocess.run([NODE, str(h), APP, json.dumps(kw)], capture_output=True, text=True, encoding="utf-8")
    shutil.rmtree(d, ignore_errors=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node not installed")
class UpgradeNotes(unittest.TestCase):
    def test_planned_move_without_active_iq_target_is_written(self):
        self.assertEqual(run(current="9.12.1", target="9.12.1P20", aiq="")["move"], "9.12.1P20")

    def test_no_move_keeps_active_iq_target(self):
        self.assertEqual(run(current="9.15.1", target="9.15.1", aiq="9.16.1")["move"], "9.16.1")

    def test_recommended_release_above_target_is_named(self):
        self.assertIn("9.19.1P4", run(current="9.16.1", target="9.17.1P11", rec="9.19.1P4")["rec"])
        self.assertEqual(run(current="9.16.1", target="9.17.1P11")["rec"], "")

    def test_finding_about_the_upgrade_on_the_target_line_is_named(self):
        r = {"description": "FAS systems may fail to boot", "riskDetail": "An upgrade to 9.19.1 and above can make this node fail to boot."}
        other = {"description": "Unrelated", "riskDetail": "Upgrade to 9.17.1 is fine."}
        c = run(current="9.18.1", target="9.19.1P4", risks=[r, other])["cautions"]
        self.assertEqual(len(c), 1)
        self.assertIn("fail to boot", c[0])


SITE_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const s = fs.readFileSync(process.argv[2], 'utf8');
const i = s.indexOf('function _dfSiteText(');
const f = s.slice(i, s.indexOf('\n}\n', i) + 3);
const c = {}; vm.createContext(c); vm.runInContext(f + 'this.f = _dfSiteText;', c);
const a = JSON.parse(process.argv[3]);
console.log(JSON.stringify(a.map(x => c.f(x))));
"""


@unittest.skipUnless(NODE, "node not installed")
class SiteText(unittest.TestCase):
    def test_repeated_city_and_replacement_character(self):
        d = tempfile.mkdtemp()
        hp = Path(d) / "s.js"
        hp.write_text(SITE_HARNESS, encoding="utf-8")
        out = subprocess.run([NODE, str(hp), APP, json.dumps(["Berlin, Berlin, DE", "Johannesburg" + chr(0xFFFD) + ", Gauteng, ZA"])], capture_output=True, text=True, encoding="utf-8")
        shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), ["Berlin, DE", "Johannesburg, Gauteng, ZA"])



if __name__ == "__main__":
    unittest.main()
