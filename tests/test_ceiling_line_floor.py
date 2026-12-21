"""
test_ceiling_line_floor.py - a cluster on an out-of-support line whose hardware caps it below Active IQ's recommended release is planned on the newest line the hardware supports.
=========================================================================================================================================================================
Owner follow-up, 2026-12-21: two AFF A200 on 9.7 were planned on 9.7 (9.7P16 -> 9.7P23) while NetApp's hardware list supports the A200 up to 9.11.1 (9.12.1 and later are
not supported). `_dfCeilingLineFloor` (app.js) gives the release such a cluster moves to: the fix floor of the newest release line below the hardware ceiling, or null.
Runs the real function in a node vm sandbox with `_advLineFloor` stubbed to a table (the same pattern as test_hardware_limit_switch_evidence.py).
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
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n}\n', i); return src.slice(i, j + 3); };
const fl = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); return src.slice(i, src.indexOf('\n', i)); };   // a function written on one line
const rel = src.slice(src.indexOf('const _ONTAP_REL ='), src.indexOf('];', src.indexOf('const _ONTAP_REL =')) + 2);
const code = [rel].concat(['_dfCeilingLineFloor', '_dfVerParse', '_dfVerParseRaw', 'versionLt'].map(fn)).concat(['_dfVerCmp', '_dfSameBranch'].map(fl)).join('\n');
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = { _verParseMemo: new Map(), console, Set, Map, Object, Array, String, Number, parseInt, isNaN, Math, JSON, RegExp,
  _advLineFloor: cur => { const t = input.floors[cur.n.slice(0, 3).join('.')]; return t ? { v: ctx.__api._dfVerParse(t), adv: 'x' } : null; } };
vm.createContext(ctx);
vm.runInContext(code + '\nthis.__api = { _dfCeilingLineFloor, _dfVerParse };', ctx);
const r = ctx.__api._dfCeilingLineFloor({}, input.ceil, ctx.__api._dfVerParse(input.cur));
console.log(JSON.stringify({ out: r && r.text }));
"""


def run(cur, ceil, floors):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        f = Path(d) / "in.json"
        f.write_text(json.dumps({"cur": cur, "ceil": ceil, "floors": floors}), encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), str(f)], capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise AssertionError(r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])["out"]


@unittest.skipUnless(NODE, "node is needed")
class CeilingLineFloor(unittest.TestCase):
    def test_moves_to_newest_supported_line(self):
        self.assertEqual(run("9.7P16", "9.12.1", {"9.11.1": "9.11.1P20HF1", "9.9.1": "9.9.1P22"}), "9.11.1P20HF1")

    def test_none_when_line_has_no_floor(self):
        self.assertIsNone(run("9.7P16", "9.12.1", {"9.9.1": "9.9.1P22"}))

    def test_none_when_ceiling_line_is_the_installed_line(self):
        self.assertIsNone(run("9.11.1P20", "9.12.1", {"9.11.1": "9.11.1P20HF1"}))

    def test_never_reaches_the_ceiling(self):
        self.assertIsNone(run("9.7P16", "9.9.1", {"9.9.1": "9.9.1P22"}))
        self.assertEqual(run("9.7P16", "9.9.1", {"9.8.0": "9.8P20"}), "9.8P20")


if __name__ == "__main__":
    unittest.main()
