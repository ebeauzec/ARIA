"""The procedure-gap record is taken only after the staged advisory pass has finished: before that the fleet holds findings the pass removes (an ONTAP advisory on a StorageGRID system)."""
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
const a = src.indexOf('async function reportPlaybookGaps'), b = src.indexOf('async function loadPlaybookCoverage');
const fn = src.slice(a, b);
const log = [];
global._stagePending = 3; global._advResLoading = true; global._gapSig = '';
global.state = { systems: [] };
global._platformFamily = () => 'ontap';
global.applyPlaybooksToFleet = () => log.push('apply@' + (global._stagePending) + '/' + global._advResLoading);
global.fetch = async () => { log.push('post'); return {}; };
setTimeout(() => { global._stagePending = 0; global._advResLoading = false; }, 2000);
eval(fn.replace('async function reportPlaybookGaps', 'global.reportPlaybookGaps = async function'));
reportPlaybookGaps().then(() => console.log(JSON.stringify(log)));
"""


@unittest.skipUnless(NODE, "node not installed")
class GapRecordWaits(unittest.TestCase):
    def test_nothing_is_recorded_while_the_staged_pass_runs(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js")], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            log = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual(log[0], "apply@0/false", log)     # the first read of the fleet happens after the pass


if __name__ == "__main__":
    unittest.main()
