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


def text_helpers(src):
    """The app.js helpers _dfMarkText reads for the plain-text tables."""
    h = "".join(re.search(r"function " + n + r"\(.*?\n", src).group(0) for n in ("_dxSplitCols", "_dxLooksHeader", "_dxIsRule"))
    return h + re.search(r"const _DX_KV_ALIGNED = [^\n]*\n", src).group(0)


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

    def test_a_scope_of_directly_read_systems_alone_is_marked(self):
        blocks = [table(["System", "Release"], ["dirsys", "9.15.1"], ["dir2", "9.16.1"])]
        out = self.run_js(blocks, [{"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}, {"systemName": "dir2", "clusterName": "dir2", "_direct": True}])
        self.assertEqual(out[0]["rows"][1][0], "dirsys †")
        self.assertEqual(out[0]["rows"][2][0], "dir2 †")
        self.assertIn("†", out[1]["text"])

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


    def run_deck(self, spec, systems):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        app = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        decks = open(os.path.join(ROOT, "decks.js"), encoding="utf-8").read()
        a = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n", app, re.S).group(0)
        b = re.search(r"function _dkMarkDirect\(spec, systems\) \{.*?\n\}\r?\n", decks, re.S).group(0)
        code = a + b + "\nconst spec = JSON.parse(process.argv[1]); _dkMarkDirect(spec, JSON.parse(process.argv[2])); console.log(JSON.stringify(spec));"
        r = subprocess.run([node, "-e", code, json.dumps(spec), json.dumps(systems)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_deck_tiles_and_charts(self):
        spec = {"slides": [{"type": "headline", "tiles": [{"label": "Ransomware protection on", "value": "25%"}, {"label": "Open findings", "value": "9"}], "source": "Source: x"},
                           {"type": "chart", "title": "Data reduction by system", "labels": ["a"], "series": [{"name": "Ratio"}], "source": "Source: x"}]}
        only_fill = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "_directFilled": {"isARPEnabled": "t"}}]
        out = self.run_deck(spec, only_fill)["slides"]
        self.assertEqual([t["label"] for t in out[0]["tiles"]], ["Ransomware protection on\u00a0\u2021", "Open findings"])   # only the tile about the filled value
        self.assertIn("where Active IQ had no value", out[0]["source"])
        self.assertEqual(out[1]["source"], "Source: x")                                                                  # a chart about something else is untouched
        with_direct = only_fill + [{"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]
        out = self.run_deck(spec, with_direct)["slides"]
        self.assertEqual([t["label"] for t in out[0]["tiles"]], ["Ransomware protection on\u00a0\u2020", "Open findings\u00a0\u2020"])   # a direct-only system is added up in every tile
        self.assertIn("includes systems read directly", out[0]["source"])
        self.assertIn("includes systems read directly", out[1]["source"])


    def test_deck_text_lists_findings_and_decisions(self):
        spec = {"slides": [{"type": "findings", "items": [{"sev": "high", "text": "Release below the minimum on dirsys and aiqcl"}, {"sev": "high", "text": "Ransomware protection is off"}], "source": "Source: x"},
                           {"type": "decisions", "items": [{"what": "Upgrade dirsys first", "who": "Ops", "when": "30 days"}, {"what": "Plan capacity", "who": "Ops", "when": "60 days"}], "source": "Source: y"}]}
        direct = [{"systemName": "aiqcl-01", "clusterName": "aiqcl"}, {"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]
        out = self.run_deck(spec, direct)["slides"]
        self.assertEqual(out[0]["items"][0]["text"], "Release below the minimum on dirsys † and aiqcl")   # the directly read system is marked where it is named
        self.assertEqual(out[0]["items"][1]["text"], "Ransomware protection is off")                  # no directly read system carries it
        withrisk = [direct[0], dict(direct[1], risks=[{"description": "Ransomware protection is off on the cluster"}])]
        out = self.run_deck(spec, withrisk)["slides"]
        self.assertEqual(out[0]["items"][1]["text"], "Ransomware protection is off †")   # a finding a directly read system carries
        self.assertEqual(out[1]["items"][0]["what"], "Upgrade dirsys † first")
        self.assertIn("read directly from the system itself; Active IQ does not list it", out[0]["source"])
        self.assertIn("read directly from the system itself; Active IQ does not list it", out[1]["source"])
        filled = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "_directFilled": {"isARPEnabled": "t"}}]
        out = self.run_deck(spec, filled)["slides"]
        self.assertEqual(out[0]["items"][1]["text"], "Ransomware protection is off ‡")                 # only the line about the filled value
        self.assertEqual(out[0]["items"][0]["text"], "Release below the minimum on dirsys and aiqcl")


    def test_deck_changes_and_plans_slides(self):
        spec = {"slides": [{"type": "changes", "rows": [{"label": "Ransomware protection", "now": 1, "then": 1}, {"label": "Critical risks", "now": 2, "then": 2}, {"label": "Open severity 1 and 2 cases", "now": 3, "then": 1}], "source": "Source: x"},
                           {"type": "plans", "rows": [{"name": "Critical Risk Remediation"}, {"name": "Ransomware and security hardening"}], "source": "Source: y"},
                           {"type": "plan", "title": "p", "measure": "Open findings", "source": "Source: z"}]}
        filled = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "_directFilled": {"isARPEnabled": "t"}}]
        out = self.run_deck(spec, filled)["slides"]
        self.assertEqual([r["label"] for r in out[0]["rows"]], ["Ransomware protection ‡", "Critical risks", "Open severity 1 and 2 cases"])
        self.assertEqual([r["name"] for r in out[1]["rows"]], ["Critical Risk Remediation", "Ransomware and security hardening ‡"])
        self.assertEqual(out[2]["measure"], "Open findings")
        direct = filled + [{"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]
        out = self.run_deck(spec, direct)["slides"]
        self.assertEqual([r["label"] for r in out[0]["rows"]], ["Ransomware protection †", "Critical risks †", "Open severity 1 and 2 cases"])   # cases come from Active IQ alone
        self.assertEqual(out[2]["measure"], "Open findings †")
        self.assertIn("the scope includes systems read directly", out[0]["source"])


    def test_deck_grid_in_a_direct_only_scope(self):
        spec = {"slides": [{"type": "grid", "head": ["Vulnerability", "Systems"], "rows": [{"cells": ["CVE-1", "4"]}], "source": "Source: x"},
                           {"type": "grid", "head": ["Cluster", "Running"], "rows": [{"cells": ["1. dirsys", "9.15.1"]}], "source": "Source: y"}]}
        sy = [{"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]
        s = self.run_deck(spec, sy)["slides"]
        self.assertIn("includes systems read directly", s[0]["source"])     # counts only: the source line says so
        self.assertEqual(s[1]["rows"][0]["cells"][0], "1. dirsys †")  # names a system: the row is marked
        self.assertIn("read directly from the system itself", s[1]["source"])

    def test_deck_count_grid_in_a_mixed_scope(self):
        spec = {"slides": [{"type": "grid", "head": ["Vulnerability", "Systems"], "rows": [{"cells": ["CVE-1", "4"]}], "source": "Source: x"}]}
        sy = [{"systemName": "aiqcl-01", "clusterName": "aiqcl"}, {"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]
        self.assertIn("includes systems read directly", self.run_deck(spec, sy)["slides"][0]["source"])
        self.assertEqual(self.run_deck(spec, [sy[0]])["slides"][0]["source"], "Source: x")

    def test_export_source_labels(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        f = re.search(r"const _DF_FIELD_NAMES = .*?\nfunction _dfSourceMixed\(.*?\nfunction _dfSourceLabel\(x\) \{.*?\n\}\r?\n", src, re.S).group(0)
        code = f + "\nconsole.log(JSON.stringify([_dfSourceMixed(JSON.parse(process.argv[1])), _dfSourceLabel({_direct: true}), _dfSourceLabel({_directFilled: {osVersion: 1, isARPEnabled: 1}}), _dfSourceLabel({})]));"
        r = subprocess.run([node, "-e", code, json.dumps(self.SYS)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        mixed, d, filled, plain = json.loads(r.stdout)
        self.assertTrue(mixed)
        self.assertTrue(d.startswith("Read directly"))
        self.assertEqual(filled, "Active IQ; read directly where Active IQ had no value: release, ransomware protection")
        self.assertEqual(plain, "Active IQ")

    def test_marking_a_text_twice_changes_nothing_more(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        m = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n", src, re.S).group(0)
        f = re.search(r"function _dfMarkText\(text, systems\) \{.*?\n\}\r?\n", src, re.S).group(0)
        code = m + text_helpers(src) + f + "\nconst a = _dfMarkText(process.argv[1], JSON.parse(process.argv[2])); console.log(JSON.stringify([a, _dfMarkText(a, JSON.parse(process.argv[2]))]));"
        text = "| System | Release |\n| --- | --- |\n| aiqcl | 9.16.1P11 |\n| dirsys | 9.15.1 |\n"
        r = subprocess.run([node, "-e", code, text, json.dumps(self.SYS)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        first, second = json.loads(r.stdout)
        self.assertIn("†", first)
        self.assertEqual(first, second)    # the email is marked when compiled and again when downloaded

    def test_deck_diagram_slides_and_the_cover_legend(self):
        spec = {"slides": [{"type": "diagram", "title": "dirsys: where the issue is", "lead": "One path. Red marks what Active IQ flags.", "source": "Source: x"},
                           {"type": "diagram", "title": "aiqcl: where the issue is", "lead": "One path. Red marks what Active IQ flags.", "source": "Source: y"},
                           {"type": "diagram", "title": "plain: where the issue is", "lead": "L", "source": "Source: z"}]}
        sy = [{"systemName": "aiqcl-01", "clusterName": "aiqcl", "_directFilled": {"cabling": "t"}}, {"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}, {"systemName": "p", "clusterName": "plain"}]
        out = self.run_deck(spec, sy)
        s = out["slides"]
        self.assertEqual(s[0]["title"], "dirsys: where the issue is †")
        self.assertIn("what the direct read flags", s[0]["lead"])                  # the flags of a directly read system come from the direct read
        self.assertEqual(s[1]["title"], "aiqcl: where the issue is ‡")
        self.assertIn("what Active IQ flags", s[1]["lead"])
        self.assertEqual(s[2]["title"], "plain: where the issue is")
        self.assertIn("†", out["legend"])
        self.assertIn("‡", out["legend"])

    def test_deck_timeline_slide(self):
        spec = {"slides": [{"type": "timeline", "cols": [{"head": "Next 30 days", "items": ["Upgrade dirsys", "Plan capacity"]}], "source": "Source: x"}]}
        sy = [{"systemName": "aiqcl-01", "clusterName": "aiqcl"}, {"systemName": "dirsys", "clusterName": "dirsys", "_direct": True}]
        s = self.run_deck(spec, sy)["slides"][0]
        self.assertEqual([x.replace(" ", " ") for x in s["cols"][0]["items"]], ["Upgrade dirsys †", "Plan capacity"])
        self.assertIn("read directly", s["source"])

    def test_markdown_and_plain_text_downloads(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        m = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n", src, re.S).group(0)
        f = re.search(r"function _dfMarkText\(text, systems\) \{.*?\n\}\r?\n", src, re.S).group(0)
        code = m + text_helpers(src) + f + "\nconsole.log(JSON.stringify(_dfMarkText(process.argv[1], JSON.parse(process.argv[2]))));"
        text = "# T\n\n| System | Release |\n| --- | --- |\n| aiqcl | 9.16.1P11 |\n| dirsys | 9.15.1 |\n\nafter\n"
        r = subprocess.run([node, "-e", code, text, json.dumps(self.SYS)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("| aiqcl | 9.16.1P11 ‡ |", out)
        self.assertIn("| dirsys † | 9.15.1 |", out)
        self.assertIn("read directly from the system itself; Active IQ does not list it.", out)
        self.assertIn("after", out)

    def test_plain_text_column_tables(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        m = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n", src, re.S).group(0)
        f = re.search(r"function _dfMarkText\(text, systems\) \{.*?\n\}\r?\n", src, re.S).group(0)
        code = m + text_helpers(src) + f + "\nconsole.log(JSON.stringify(_dfMarkText(process.argv[1], JSON.parse(process.argv[2]))));"
        text = "SYSTEMS\n\nSystem   Release    Notes\n──────── ────────── ─────\naiqcl    9.16.1P11  ok\ndirsys   9.15.1     ok\n\nafter\n"
        r = subprocess.run([node, "-e", code, text, json.dumps(self.SYS)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout).split("\n")
        rows = [x for x in out if x.startswith("aiqcl") or x.startswith("dirsys")]
        self.assertEqual(len(rows), 2)
        self.assertIn("9.16.1P11 ‡", rows[0])
        self.assertIn("dirsys †", rows[1])
        col = out[2].index("Release")
        self.assertEqual(rows[0].index("9.16.1P11"), col)    # the columns stay aligned
        self.assertEqual(rows[1].index("9.15.1"), col)
        self.assertIn("read directly from the system itself", json.loads(r.stdout))

    def test_plain_text_space_aligned_tables(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        m = re.search(r"const _DF_DIRECT_COLS = .*?\nconst _DF_DIRECT_NOTE = [^\n]*\n", src, re.S).group(0)
        helpers = "".join(re.search(r"function " + n + r"\(.*?\n", src).group(0) for n in ("_dxSplitCols", "_dxLooksHeader", "_dxIsRule"))
        kv = re.search(r"const _DX_KV_ALIGNED = [^\n]*\n", src).group(0)
        f = re.search(r"function _dfMarkText\(text, systems\) \{.*?\n\}\r?\n", src, re.S).group(0)
        code = m + helpers + kv + f + "\nconsole.log(JSON.stringify(_dfMarkText(process.argv[1], JSON.parse(process.argv[2]))));"
        text = "SYSTEMS\n\nSystem    Release     Notes\naiqcl     9.16.1P11   ok\ndirsys    9.15.1      ok\n\nafter\n"
        r = subprocess.run([node, "-e", code, text, json.dumps(self.SYS)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        out = res.split("\n")
        rows = [x for x in out if x.startswith("aiqcl") or x.startswith("dirsys")]
        self.assertEqual(len(rows), 2)
        self.assertIn("9.16.1P11 ‡", rows[0])
        self.assertIn("dirsys †", rows[1])
        col = out[2].index("Release")
        self.assertEqual(rows[0].index("9.16.1P11"), col)
        self.assertEqual(rows[1].index("9.15.1"), col)
        self.assertIn("read directly from the system itself", res)


if __name__ == "__main__":
    unittest.main()
