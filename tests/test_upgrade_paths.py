"""The ONTAP upgrade path the app writes equals NetApp's published supported upgrade paths (automated upgrades), pair by pair.
The fixture tests/data/ontap_upgrade_paths_page.json is read from the public page; the old rule (two releases per step) wrote extra stages."""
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
const a = src.indexOf('const _ONTAP_REL'), b = src.indexOf('function calculateUpgradePath');
eval(src.slice(a, b).replace('const _ONTAP_REL', 'global._ONTAP_REL').replace('function _ontapPathStops', 'global._ontapPathStops = function _ontapPathStops'));
const fx = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')).paths, bad = [];
for (const [k, want] of Object.entries(fx)) { const [c, t] = k.split('|'); const got = _ontapPathStops(c, t); if (JSON.stringify(got) !== JSON.stringify(want)) bad.push(k + ' page ' + want.join('>') + ' app ' + (got || []).join('>')); }
console.log(JSON.stringify({ n: Object.keys(fx).length, bad }));
"""


@unittest.skipUnless(NODE, "node not installed")
class UpgradePaths(unittest.TestCase):
    def test_every_pair_of_the_page(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), str(ROOT / "tests" / "data" / "ontap_upgrade_paths_page.json")], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            o = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertGreater(o["n"], 100)
            self.assertEqual(o["bad"], [], o["bad"][:5])


if __name__ == "__main__":
    unittest.main()
