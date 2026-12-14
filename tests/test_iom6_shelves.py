"""IOM6 shelf modules: ONTAP 9.16.1 and later do not support them (NetApp's list of hardware no longer supported).
Active IQ raises its finding only on a system that already runs 9.16.1 or newer, so a system below 9.16.1 is recognised by its shelf
inventory; an upgrade past 9.15.x is blocked for it, and a system already past it is flagged as unsupported now."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf("const _IOM6_CEILING"), b = src.indexOf('function _dfIom6Blocks');
const c = src.indexOf('\n', b);
global.versionLt = (x, y) => { const p = v => String(v).replace(/[^0-9.].*$/, '').split('.').map(Number); const A = p(x), B = p(y); for (let i = 0; i < 3; i++) { if ((A[i] || 0) !== (B[i] || 0)) return (A[i] || 0) < (B[i] || 0); } return false; };
eval(src.slice(a, c).replace(/const _IOM6_CEILING/, 'global._IOM6_CEILING').replace(/function (_dfIom6\w*)/g, 'global.$1 = function $1'));
const sh = (m) => ({ moduleHardwareModel: { name: m }, hardwareModel: { name: 'DS2246' } });
const out = {
  belowShelves: [_dfIom6({ ontapVersion: '9.15.1P5', shelves: [sh('IOM6')], risks: [] }), _dfIom6Blocks({ ontapVersion: '9.15.1P5', shelves: [sh('IOM6')], risks: [] }, '9.16.1P2')],
  belowToSameLine: _dfIom6Blocks({ ontapVersion: '9.15.1P5', shelves: [sh('IOM6')], risks: [] }, '9.15.1P21'),
  iom12Only: _dfIom6({ ontapVersion: '9.15.1P5', shelves: [sh('IOM12')], risks: [] }),
  pastWithShelves: _dfIom6Past({ ontapVersion: '9.16.1P16HF1', shelves: [sh('IOM6')], risks: [] }),
  pastWithFinding: _dfIom6Past({ ontapVersion: '9.17.1', shelves: [], risks: [{ description: 'ONTAP 9.16.1 and newer releases do not support IOM6 Modules' }] }),
  belowIsNotPast: _dfIom6Past({ ontapVersion: '9.15.1P5', shelves: [sh('IOM6')], risks: [] }),
};
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node not installed")
class Iom6Shelves(unittest.TestCase):
    def test_rules(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            o = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual(o["belowShelves"], [True, True])      # a system below 9.16.1 is recognised from its shelves and blocked from 9.16.1+
            self.assertFalse(o["belowToSameLine"])                  # a patch on 9.15.1 is fine
            self.assertFalse(o["iom12Only"])
            self.assertTrue(o["pastWithShelves"])                   # already past 9.16.1: unsupported now
            self.assertTrue(o["pastWithFinding"])
            self.assertFalse(o["belowIsNotPast"])


if __name__ == "__main__":
    unittest.main()
