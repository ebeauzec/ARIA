"""Replication wording (app.js, _dfReplicationHonest and _DF_ZERO_LINE): replication Active IQ never reported is not shown as "0 in use", and zero-value lines are dropped. Skipped without node."""
import json, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// Replication that Active IQ never reported'), b = src.indexOf('function _dfDropNotApplicable(text)');
const ctx = { console, RegExp, Math, JSON };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__h = _dfReplicationHonest; this.__z = _DF_ZERO_LINE;', ctx);
const t = JSON.parse(process.argv[3]);
console.log(JSON.stringify({ out: ctx.__h(t), zero: t.split('\n').map(l => ctx.__z.some(r => r.test(l.trim()))) }));
"""


def _run(text):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(text)], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class ReplicationWording(unittest.TestCase):
    def test_not_reported_is_not_zero_in_use(self):
        t = "  Replication in use:  0 of 4 ONTAP clusters (SnapMirror or MetroCluster; optional)\n  Without replication: None confirmed; SnapMirror status not reported by Active IQ for 4 systems\n  HA Configured: 4/4"
        o = _run(t)["out"]
        self.assertIn("not reported by Active IQ for 4 clusters", o)
        self.assertNotIn("0 of 4", o)
        self.assertNotIn("Without replication", o)
        self.assertIn("HA Configured", o)

    def test_reported_zero_is_left_alone(self):
        t = "  Replication in use:  0 of 4 ONTAP clusters (SnapMirror or MetroCluster; optional)\n  Without replication: 4 with no SnapMirror or MetroCluster configured (a, b, c, d)"
        self.assertEqual(_run(t)["out"], t)

    def test_zero_lines_are_recognised(self):
        t = "- Total DR Relationships: 0 relationships on 0 systems\n- MetroCluster: 0 systems\n- RPO Lag Warnings: N/A (no SnapMirror relationships)\n- Amber Zone (70-85%): 0 systems\n- Red Zone (>85%): 1 system"
        self.assertEqual(_run(t)["zero"], [True, True, True, True, False])


if __name__ == "__main__":
    unittest.main()
