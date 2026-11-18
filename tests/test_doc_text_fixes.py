"""Text clean-ups for the Word documents (app.js): a support case title with a repeated list, and a network speed that is not a score."""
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
const a = src.indexOf('function _dedupeCsv'), b = src.indexOf('function filterActiveCases');
const ctx = { console }; vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.f = _dedupeCsv;', ctx);
console.log(JSON.stringify(process.argv.slice(3).map(x => ctx.f(x))));
"""


@unittest.skipUnless(NODE, "node is not installed")
class DocTextFixes(unittest.TestCase):
    def _run(self, *texts):
        import json
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), *texts], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout)

    def test_repeated_list_items_and_line_breaks(self):
        out = self._run("List of EMS Log\nStrings:\n\nwaf_a_1,waf_a_1,waf_a_1,waf_b d_1,waf_a_1,w")
        self.assertEqual(out[0], "List of EMS Log Strings: waf_a_1, waf_bd_1")

    def test_text_without_repeats_is_left_alone(self):
        out = self._run("A title, with a comma, and more.", "Disks a1,b2,c3,d4 failed")
        self.assertEqual(out, ["A title, with a comma, and more.", "Disks a1,b2,c3,d4 failed"])

    def test_network_speed_is_not_coloured_as_a_score(self):
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn(r"\b\d{1,3}\s?\/\s?100(?![\w.])", src)


if __name__ == "__main__":
    unittest.main()
