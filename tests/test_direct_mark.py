"""_dfMarkDoc (app.js): inside the tables of a Word document, a system that Active IQ does not list gets a dagger and each value the direct read supplied gets a double dagger (the cell under the
column that shows it), in a table that names a system Active IQ lists too, with one footnote."""
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def table(*rows):
    return {"t": "table", "header": True, "rows": [list(r) for r in rows]}


class MarkTests(unittest.TestCase):
    def run_js(self, blocks, systems):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        m = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n// Word documents:[^\n]*\nfunction _dfMarkDoc\(doc, systems\) \{.*?\n\}\r?\n", src, re.S)
        self.assertTrue(m)
        code = m.group(0) + "\nconst doc = { blocks: JSON.parse(process.argv[1]) }; _dfMarkDoc(doc, JSON.parse(process.argv[2])); console.log(JSON.stringify(doc.blocks));"
        r = subprocess.run([node, "-e", code, json.dumps(blocks), json.dumps(systems)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    SYS = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "osVersion": "9.16.1P11", "_directFilled": {"osVersion": "t", "isARPEnabled": "t", "shelves": "t", "lastRebootTime": "t"}},
           {"systemName": "p", "clusterName": "other"}, {"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]

    def test_marks_names_and_filled_values(self):
        blocks = [table(["System", "Release", "Ransomware protection", "Shelves", "Last reboot"], ["aiqcl", "9.16.1P11", "Enabled", "4", "2026-11-01"], ["dirsys", "9.15.1", "Enabled", "2", "-"], ["other", "9.16.1P11", "Enabled", "2", "-"])]
        out = self.run_js(blocks, self.SYS)
        rows = out[0]["rows"]
        self.assertEqual(rows[1], ["aiqcl", "9.16.1P11 ‡", "Enabled ‡", "4 ‡", "2026-11-01 ‡"])
        self.assertEqual(rows[2][0], "dirsys †")
        self.assertEqual(rows[3], ["other", "9.16.1P11", "Enabled", "2", "-"])
        self.assertEqual(rows[0][0], "System")                              # the header is never marked
        self.assertIn("read directly from the system itself; Active IQ does not list it.", out[1]["text"])

    def test_a_table_of_directly_read_systems_alone_is_not_marked(self):
        blocks = [table(["System", "Release"], ["dirsys", "9.15.1"])]
        out = self.run_js(blocks, self.SYS)
        self.assertEqual(out, blocks)

    def test_no_marks_without_direct_reads(self):
        blocks = [table(["System", "Release"], ["other", "9.16.1P11"])]
        self.assertEqual(self.run_js(blocks, [{"systemName": "p", "clusterName": "other"}]), blocks)

    def test_deck_grid_cells_are_marked_and_the_source_line_says_so(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        app = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        decks = open(os.path.join(ROOT, "decks.js"), encoding="utf-8").read()
        a = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n", app, re.S).group(0)
        b = re.search(r"function _dkMarkDirect\(spec, systems\) \{.*?\n\}\r?\n", decks, re.S).group(0)
        spec = {"slides": [{"type": "grid", "head": ["Cluster", "Running"], "rows": [{"cells": ["1. aiqcl", "9.16.1P11"]}, {"cells": ["2. dirsys", "9.15.1"]}], "source": "Source: x"}]}
        code = a + b + "\nconst spec = JSON.parse(process.argv[1]); _dkMarkDirect(spec, JSON.parse(process.argv[2])); console.log(JSON.stringify(spec));"
        r = subprocess.run([node, "-e", code, json.dumps(spec), json.dumps(self.SYS)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)["slides"][0]
        self.assertEqual(out["rows"][0]["cells"], ["1. aiqcl", "9.16.1P11 \u2021"])
        self.assertEqual(out["rows"][1]["cells"][0], "2. dirsys \u2020")
        self.assertIn("read directly", out["source"])


if __name__ == "__main__":
    unittest.main()
