"""_dfMarkDirect (app.js): inside the tables of a document, a system that Active IQ does not list gets a dagger and a release the direct read supplied gets a double dagger,
only in a scope that mixes both sources, with one footnote."""
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class MarkTests(unittest.TestCase):
    def run_js(self, text, systems):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        m = re.search(r"const _DF_DIRECT_COLS = .*?\nfunction _dfMarkDirect\(text, systems\) \{.*?\n\}\r?\n", src, re.S)
        self.assertTrue(m)
        code = m.group(0) + "\nconsole.log(JSON.stringify(_dfMarkDirect(JSON.parse(process.argv[1]), JSON.parse(process.argv[2]))));"
        r = subprocess.run([node, "-e", code, json.dumps(text), json.dumps(systems)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    TABLE = "## A\n\n| System | Release |\n|---|---|\n| aiqcl | 9.16.1P11 |\n| dirsys | 9.15.1 |\n| other | 9.16.1P11 |\n"

    def test_marks_in_a_mixed_scope(self):
        sy = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "osVersion": "9.16.1P11", "_directFilled": {"osVersion": "t"}},
              {"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}, {"systemName": "p", "clusterName": "other"}]
        out = self.run_js(self.TABLE, sy)
        self.assertIn("| dirsys \u2020 | 9.15.1 |", out)
        self.assertIn("| aiqcl | 9.16.1P11 \u2021 |", out)
        self.assertIn("| other | 9.16.1P11 |", out)
        self.assertIn("read directly from the system itself; Active IQ does not list it.", out)
        self.assertNotIn("| System \u2020", out)                  # the header is never marked

    def test_marks_the_cell_under_the_column_that_shows_a_filled_value(self):
        t = "## A\n\n| System | Ransomware protection | Shelves | Last reboot | Owner |\n|---|---|---|---|---|\n| aiqcl | Enabled | 4 | 2026-11-01 | Ops |\n| other | Enabled | 2 | - | Ops |\n"
        sy = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "_directFilled": {"isARPEnabled": "t", "shelves": "t", "lastRebootTime": "t"}}, {"systemName": "x", "clusterName": "other"},
              {"systemName": "d", "clusterName": "d", "_direct": True}]
        out = self.run_js(t, sy)
        self.assertIn("| aiqcl | Enabled ‡ | 4 ‡ | 2026-11-01 ‡ | Ops |", out)
        self.assertIn("| other | Enabled | 2 | - | Ops |", out)

    def test_no_mark_without_a_mix(self):
        self.assertEqual(self.run_js(self.TABLE, [{"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]), self.TABLE)
        self.assertEqual(self.run_js(self.TABLE, [{"systemName": "p", "clusterName": "other"}]), self.TABLE)


if __name__ == "__main__":
    unittest.main()
