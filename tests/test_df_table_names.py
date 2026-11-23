"""_dfTable (app.js) sizes its columns after model codes are renamed, so a renamed cell never pushes its row out of the table."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
const grab = n => { const i = src.indexOf('function ' + n + '('); let d = 0, j = src.indexOf('{', i); for (let k = j; k < src.length; k++) { if (src[k] === '{') d++; else if (src[k] === '}' && --d === 0) return src.slice(i, k + 1); } };
const ctx = { console, String, Math, Object, Array };
vm.createContext(ctx);
ctx._U = 1; vm.runInContext("const _DF_UNBRAND = [[/AutoTAM keeps no (firmware )?baseline for/g, 'no $1baseline is held for']];", ctx);
vm.runInContext(grab('_dfMarketingNames') + grab('_dfTable') + '\nthis.t = _dfTable;', ctx);
console.log(ctx.t(['Platform', 'Systems', 'Average age'], [['CDvM200', 8, 'not reported'], ['AFF-A800', 3, '4 years']]));
console.log('---');
console.log(ctx.t(['Switch', 'Check', 'RCF'], [['sw1', 'Not assessed: AutoTAM keeps no firmware baseline for NX3132V', 'x'], ['sw2', 'ok', 'y']]));
"""


class TableNames(unittest.TestCase):
    def test_row_keeps_column_gaps(self):
        if not NODE:
            self.skipTest("node not found")
        out = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js")], capture_output=True, text=True, encoding="utf-8").stdout
        row = [l for l in out.split("\n") if "CDvM200" in l][0]
        self.assertIn("Cloud Volumes ONTAP (CDvM200)", row)
        self.assertTrue(re.search(r"\) {2,}8 {2,}not reported", row), row)

    def test_unbranded_cell_keeps_column_gaps(self):
        if not NODE:
            self.skipTest("node not found")
        out = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js")], capture_output=True, text=True, encoding="utf-8").stdout.split("---")[1]
        rows = [l for l in out.split(chr(10)) if l.startswith("sw")]
        self.assertEqual(rows[0].rindex("x"), rows[1].rindex("y"), rows)   # the last column starts at the same place in every row
        self.assertIn("no firmware baseline is held for NX3132V", rows[0])


if __name__ == "__main__":
    unittest.main()
