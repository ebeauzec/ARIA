"""Risk 509 (app.js, D4): AutoSupport performance / management log messages stopped while the regular message still arrives."""
import json, shutil, subprocess, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const a = src.indexOf('// D4. AutoSupport message types'), b = src.indexOf('// E. CVE/Advisory Version-Range');
const run = new Function('s', 'name', 'isStorageGrid', 'isEseries', 'risks', src.slice(a, b) + '\nreturn risks;');
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(s => run(s, 'sys', false, false, []))));
"""


def ago(d):
    return (datetime.now(timezone.utc) - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def sysm(**ages):
    return {"asupByType": [{"type": t, "receivedDate": ago(d)} for t, d in ages.items()]}


def run(systems):
    if not NODE:
        raise unittest.SkipTest("node not found")
    o = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js"), json.dumps(systems)], capture_output=True, text=True, encoding="utf-8")
    assert o.returncode == 0, o.stderr
    return json.loads(o.stdout)


class AsupTypes(unittest.TestCase):
    def test_stale_types_with_fresh_regular_are_reported(self):
        r = run([{"asupByType": [{"type": "DOT-REGULAR", "receivedDate": ago(2)}, {"type": "DOT-PERF", "receivedDate": ago(60)}, {"type": "DOT-MGMTLOG", "receivedDate": ago(1)}]}])[0]
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["id"], 509)
        self.assertIn("performance", r[0]["description"])
        self.assertNotIn("management log", r[0]["description"])

    def test_no_finding_when_regular_is_old_or_types_are_fresh_or_absent(self):
        out = run([
            {"asupByType": [{"type": "DOT-REGULAR", "receivedDate": ago(40)}, {"type": "DOT-PERF", "receivedDate": ago(60)}]},
            {"asupByType": [{"type": "DOT-REGULAR", "receivedDate": ago(2)}, {"type": "DOT-PERF", "receivedDate": ago(5)}]},
            {"asupByType": [{"type": "DOT-REGULAR", "receivedDate": ago(2)}]},
            {},
        ])
        self.assertEqual([len(x) for x in out], [0, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()
