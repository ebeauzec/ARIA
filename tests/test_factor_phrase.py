"""A phrase factored into a footnote has its note written once per table, not once per "Priority n:" group (the Security Posture CVE matrix repeated it 25 times)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
JS = r"""
const fs = require('fs'), src = fs.readFileSync(process.argv[2], 'utf8');
const i = src.indexOf('function _dfFactorPhrase'), j = src.indexOf('function getStoragegridHopInfo');
eval(src.slice(i, j) + ';globalThis.f = _dfFactorPhrase');
let t = '## 3. Matrix\n\n'; for (let k = 3; k < 12; k++) t += `Priority ${k}: 1 CVE high (target release), 2 systems\n`;
t += '\n\nNext paragraph\n';
const o = f(t, '(target release)', '(2)', '2 note');
console.log((o.match(/Note:/g) || []).length, (o.match(/\(target release\)/g) || []).length);
"""


@unittest.skipUnless(NODE, "node is not installed")
class FactorPhraseTests(unittest.TestCase):
    def test_note_once_per_table(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.js"
            p.write_text(JS, encoding="utf-8")
            out = subprocess.run([NODE, str(p), str(ROOT / "app.js")], capture_output=True, text=True, timeout=60).stdout.split()
        self.assertEqual(out, ["1", "0"])


if __name__ == "__main__":
    unittest.main()
