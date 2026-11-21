"""An empty section (a heading whose only line was an all-clear sentence) is dropped even when the document does not start with a "# " title (app.js, _dfDropNotApplicable)."""
import json, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
H = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const _DF_ALLCLEAR'), b = src.indexOf('function _dfUnbrand(');
const ctx = { console, RegExp, Math, JSON, Set, Map, String, Array, Object, _dfRenumberMd: x => x, _dfRenumber: x => x };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__f = _dfDropNotApplicable;', ctx);
console.log(JSON.stringify(ctx.__f(JSON.parse(process.argv[3]))));
"""


@unittest.skipUnless(NODE, "node not installed")
class EmptySectionDrop(unittest.TestCase):
    def test_all_clear_section_goes_with_its_heading(self):
        t = "Prepared today.\n\n## Unowned Drives\n\n**Finding:** Active IQ reports no unowned drives or partitions on the systems in scope.\n\n## SnapMirror Health\n\n**Finding:** 9 clusters report SnapMirror relationships.\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.js"; p.write_text(H, encoding="utf-8")
            r = subprocess.run([NODE, str(p), str(ROOT / "app.js"), json.dumps(t)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout)
        self.assertNotIn("Unowned Drives", o)
        self.assertIn("## SnapMirror Health", o)


if __name__ == "__main__":
    unittest.main()
