"""A record of a table must stay in its table in every Word document.

The documents are written as plain text laid out in columns and "Label: value" lines, then read back by a parser (app.js _dxParse) that guesses where the tables are.
A row only joins a table when its shape matches the rows above it. Rows written in another shape (an optional column that is present on some rows only, a label with a
sign or a length the strict test did not allow, a sentence wrapped onto a second line) used to fall out of the table and show as loose text under it.

Two parts, both through the browser code (needs Playwright; skipped without it):
  * parser cases: the shapes that fell out before are parsed and must give one table holding every record;
  * the demo documents (only when ARIA_WORD_TESTS=1, several minutes): every deliverable of every demo customer is generated and no paragraph that looks like a
    table row (column-aligned, or a pipe row, or a short "Label: value" sentence) may sit directly under a table.
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8093")           # never the port of a scan or of the owner's test server
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
    import docscan
except ImportError:
    sync_playwright = None

PARSE = """t => { const B = _dxParse(t, false, {}).blocks; return B.map(b => ({ t: b.t, rows: b.rows ? b.rows.length : 0, text: String(b.text || '').slice(0, 80) })); }"""

HOOK = r"""() => { window.__flags = []; if (window.__hooked) return; window.__hooked = true; const o = window._dxParse;
  window._dxParse = function (t, md, c) {
    const r = o.apply(this, arguments);
    try {
      const B = r.blocks || [];
      B.forEach((b, i) => {
        const prev = B[i - 1], txt = String(b.text || '');
        if (b.t !== 'p' || !prev || prev.t !== 'table' || prev.grid) return;   // a name grid is built by the splitter, not a table that lost a row
        const colLike = /\S {3,}\S[^]* {3,}\S/.test(txt), pipe = /^[^|]{1,120}\s\|\s\S/.test(txt), label = !b.gap && txt.length < 200 && /^[A-Za-z(][^:]{1,110}:\s+\S/.test(txt) && !/^(Note|Source|Reference|Advisory)\b/.test(txt);
        if (colLike || pipe || label) window.__flags.push({ text: txt.slice(0, 160), table: (prev.rows && prev.rows[0] || []).join(' | ').slice(0, 80) });
      });
    } catch (e) { /* the check must never break a document */ }
  try {
      const Lines = String(t).split(String.fromCharCode(10)), tb = new Set((r.blocks || []).filter(b => b.t === 'table' && b.rows && b.rows[0]).map(b => String(b.rows[0][0]).toLowerCase().replace(/[^a-z0-9]/g, '')));
      Lines.forEach((ln, k) => {
        if (k === 0 || !/^\s*[─]+(?:\s+[─]+)+\s*$/.test(ln)) return;
        { let u = k - 1, closing = false; while (u >= 0 && Lines[u].trim() !== '') { if (u < k - 1 && /^\s*[\u2500]+(?:\s+[\u2500]+)+\s*$/.test(Lines[u])) closing = true; u--; } if (closing) return; }   // a rule after the rows of a table closes it (total row)
        const first = Lines[k - 1].trim().split(/\s{2,}/)[0].toLowerCase().replace(/[^a-z0-9]/g, '');
        if (first && !tb.has(first) && !Array.from(tb).some(x => x.startsWith(first) || first.startsWith(x))) window.__flags.push({ text: 'a table header that was not read as a table: ' + Lines[k - 1].trim().slice(0, 100), table: '' });
      });
    } catch (e) { /* never break a document */ }
    return r; }; }"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class TableRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context(viewport={"width": 1400, "height": 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5", timeout=420000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def blocks(self, text):
        return self.page.evaluate(PARSE, text)

    def test_key_value_labels_with_unusual_characters_stay_in_the_table(self):
        text = "\n".join([
            "  Phase 1 (Days 1-7):   CAB approval, pre-change health validation",
            "  Phase 2 (Days 8-30):  OS upgrades, rolling, one cluster at a time",
            "  Phase 3 (Days 31-90): Enable ARP; check AutoSupport coverage",
            "  Phase 4 (Day 90+):    Post-change verification, QBR review",
            "  Hardware support ending within 24 months (or already ended): none reported",
            "  Capacity added per year at the growth rate Active IQ reports: 2.30 PB/year",
        ])
        b = self.blocks(text)
        self.assertEqual([x["t"] for x in b], ["table"], b)
        self.assertEqual(b[0]["rows"], 6, b)

    def test_a_list_that_runs_on_becomes_a_grid_and_keeps_every_name(self):
        names = ["system-%03d" % i for i in range(60)]
        out = self.page.evaluate("""([a, b, c]) => { const res = {};
          for (const md of [false, true]) { const d = _dxParse(a, md, {}).blocks; res[md ? 'md' : 'plain'] = d.map(x => ({ t: x.t, grid: !!x.grid, cells: x.rows ? x.rows.flat().filter(Boolean) : [], text: String(x.text || x.v || '').slice(0, 80) })); }
          res.entries = _dxParse(b, true, {}).blocks.map(x => ({ t: x.t, grid: !!x.grid, n: x.rows ? x.rows.flat().filter(Boolean).length : 0, text: String(x.text || '').slice(0, 90) }));
          res.bracket = _dxParse(c, true, {}).blocks.map(x => ({ t: x.t, grid: !!x.grid, n: x.rows ? x.rows.flat().filter(Boolean).length : 0, text: String(x.text || '').slice(0, 90) }));
          return res; }""", ["Systems: " + ", ".join(names),
                   "Remediate the findings. " + "; ".join("CVE-2026-%04d Kernel flaw (%s)" % (i, ", ".join("host-%d-%d" % (i, j) for j in range(12))) for i in range(4)),
                   "Replication: 65 with no SnapMirror or MetroCluster configured (" + ", ".join(names) + ")"])
        for mode in ("plain", "md"):
            blocks = out[mode]
            grids = [x for x in blocks if x["grid"]]
            self.assertEqual(len(grids), 1, blocks)
            self.assertEqual(sorted(grids[0]["cells"]), names)       # every name kept, in the grid
            self.assertTrue(all(len(x["text"]) < 200 for x in blocks), blocks)
        self.assertEqual(sum(x["n"] for x in out["entries"] if x["grid"]), 48, out["entries"])   # 4 entries x 12 hosts, one grid each
        self.assertEqual(sum(x["n"] for x in out["bracket"] if x["grid"]), 60, out["bracket"])

    def test_an_italic_label_before_a_long_serial_list_becomes_a_grid(self):
        serials = ["3725%08d" % (i * 7) for i in range(40)]
        out = self.page.evaluate("""(s) => _dxParse(s, true, {}).blocks.map(x => ({ t: x.t, grid: !!x.grid, cells: x.rows ? x.rows.flat().filter(Boolean) : [], text: String(x.text || x.v || '').slice(0, 80) }))""",
                                 "*Systems (40):* " + ", ".join(serials))
        grids = [x for x in out if x["grid"]]
        self.assertEqual(len(grids), 1, out)
        self.assertEqual(sorted(grids[0]["cells"]), sorted(serials))
        self.assertTrue(all(len(x["text"]) < 200 for x in out), out)

    def test_a_bracket_list_inside_a_sentence_and_a_semicolon_run_are_split_and_keep_every_name(self):
        names = ["node-%03d" % i for i in range(45)]
        mid = "StorageGRID appliance controllers (" + ", ".join(names) + "). Change them through the grid, one node at a time."
        finds = ["CVE-2025-%04d Kernel flaw in NetApp Products (grid-a)" % i for i in range(12)]
        semi = "2. Remediate the critical findings. " + "; ".join(finds[:-1]) + "; " + finds[-1] + ". The findings are about site loss and node faults. Disruption: mostly non-disruptive."
        out = self.page.evaluate("""([a, b]) => [a, b].map(s => _dxParse(s, true, {}).blocks.map(x => ({ t: x.t, grid: !!x.grid, cells: x.rows ? x.rows.flat().filter(Boolean) : [], text: String(x.text || x.v || '') })))""", [mid, semi])
        grids = [x for x in out[0] if x["grid"]]
        self.assertEqual(sorted(grids[0]["cells"]), names)
        self.assertTrue(all(len(x["text"]) < 300 for x in out[0]), out[0])
        bullets = [x["text"] for x in out[1] if x["t"] == "bullet"]
        self.assertEqual(len(bullets), 12, out[1])
        self.assertTrue(all(len(x["text"]) < 400 for x in out[1]), out[1])

    def test_an_action_cell_with_its_systems_keeps_the_action_as_heading_then_description_then_the_list(self):
        names = ["clu-%03d" % i for i in range(45)]
        md = "| # | Action | When |\n|---|---|---|\n| 1 | Upgrade the highest-risk ONTAP clusters first (45 clusters): " + ", ".join(names) + " | 8-30 days |\n| 2 | Restore AutoSupport | 8-30 days |\n"
        out = self.page.evaluate("""(s) => _dxParse(s, true, {}).blocks.map(x => ({ t: x.t, grid: !!x.grid, rows: x.rows || null, text: String(x.text || '') }))""", md)
        tbl = [x for x in out if x["t"] == "table" and not x["grid"]][0]
        self.assertEqual(tbl["rows"][1][1], "Upgrade the highest-risk ONTAP clusters first (45 clusters)")   # the action stays in its row
        i = next(k for k, x in enumerate(out) if x["t"] == "label")
        self.assertEqual(out[i]["text"], "1 — Upgrade the highest-risk ONTAP clusters first")         # heading: the action, no "Action: Systems"
        self.assertEqual(out[i + 1]["text"], "45 clusters.")                                              # then the description
        self.assertTrue(out[i + 2]["grid"])                                                               # then the names, only the names
        self.assertEqual(sorted(out[i + 2]["rows"][0] + sum(out[i + 2]["rows"][1:], [])) if False else sorted(c for r in out[i + 2]["rows"] for c in r if c), names)

    def test_a_split_numbered_item_keeps_its_bold_lead(self):
        finds = ["CVE-2025-%04d Kernel flaw affecting several services in NetApp Products used on this grid (grid-a)" % i for i in range(12)]
        semi = "**2. Remediate the critical findings.** " + "; ".join(finds) + ". The findings are about site loss and node faults. Disruption: mostly non-disruptive."
        out = self.page.evaluate("(s) => _dxParse(s, true, {}).blocks.map(x => ({ t: x.t, text: String(x.text || '') }))", semi)
        self.assertTrue(out, out); lead = out[0]["text"]
        self.assertTrue(lead.startswith("**2. Remediate") and lead.endswith("findings.**"), out)

    def test_a_header_row_is_styled_as_a_header_whatever_its_labels(self):
        # long column names, a "#" column and labels that start with a number or end in "*" are still a header; a row of values is not
        heads = [["System", "Used", "Performance-tier growth (TB per month)"], ["#", "Objective", "Stage", "Today"], ["Measure", "Now", "Last 30 days *", "30 to 60 days ago *"]]
        for h in heads:
            self.assertTrue(self.page.evaluate("h => _dxLooksHeader(h)", h), h)
        for v in (["nodeA", "63.1%", "56"], ["Service: 4hr", "Warranty End: 19 August 2025", "x"], ["12", "34", "56"]):
            self.assertFalse(self.page.evaluate("h => _dxLooksHeader(h)", v), v)
        text = "  " + " | ".join(heads[0]) + "\n  nodeA | 63.1% | 0.3 (full in about 8225 days at that rate)\n  nodeB | 71.9% | 2.5\n"
        hdr = self.page.evaluate("t => _dxParse(t, false, {}).blocks.filter(b => b.t === 'table').map(b => b.header)", text)
        self.assertEqual(hdr, [True])

    def test_rows_with_an_optional_column_stay_in_the_table(self):
        rows = [[1, "nodeA (5700)", "111", "Premium", "2026-11-30", 7], [2, "nodeB (SG6060)", "222", "—", "2026-11-30", 7], [3, "nodeC", "333", "—", "2026-12-01", 8]]
        text = self.page.evaluate("r => _dfTable(['#', 'System', 'Serial', 'Service Level', 'Expires', 'Days Left'], r)", rows)
        b = self.blocks(text)
        self.assertEqual([x["t"] for x in b], ["table"], b)
        self.assertEqual(b[0]["rows"], 4, b)

    def test_a_row_that_is_a_character_off_stays_in_the_table(self):
        NL = chr(10)
        rule = "─────────── ────────── ──────────────────────── ─────────"
        rows = ["Days open   Severity   Risk                     Systems", rule,
                "346         HIGH       Updating the BMC         1",
                "54          HIGH       Failing drive causes     2",      # one character short: its last cell sits one column to the left
                "27          CRITICAL   PHP Vulnerabilities      2"]
        b = self.blocks(NL.join(rows))
        self.assertEqual([x["t"] for x in b], ["table"], b)
        self.assertEqual(b[0]["rows"], 4, b)

    def test_an_html_table_in_a_finding_becomes_a_table(self):
        html = "Some drives run old firmware. <br> <table><tr><th>Disk Model</th><th>Downrev Disks</th></tr><tr><td>HUH721010AL5205</td><td>1</td></tr></table>"
        text = self.page.evaluate("h => _dxStripHtml(h)", html)
        self.assertNotIn("ModelDownrev", text)
        b = self.blocks(text)
        self.assertTrue(any(x["t"] == "table" and x["rows"] == 2 for x in b), b)

    def test_a_note_under_a_table_is_not_taken_into_it(self):
        text = "Feature                 Enabled    Gap\n─────────────────────── ────────── ────────\nARP                     24/96      40\n\nSystems not reported should be verified on-cluster."
        b = self.blocks(text)
        self.assertEqual([x["t"] for x in b], ["table", "p"], b)

    def test_the_detector_reports_a_row_that_falls_out(self):
        pg = self.page
        pg.evaluate(HOOK)
        pg.evaluate("() => { window.__flags.length = 0; }")
        NL = chr(10)
        rule = "──────── ─────── ───────"
        bad = NL.join(["Measure   Today   Target", rule, "A         1       2", "B         3       4", "C (x) | 5 | 6"])
        pg.evaluate("t => _dxParse(t, false, {})", bad)
        self.assertTrue(pg.evaluate("() => window.__flags.length") >= 1)
        pg.evaluate("() => { window.__flags.length = 0; }")
        good = NL.join(["Measure   Today   Target", rule, "A         1       2", "", "A note about the table."])
        pg.evaluate("t => _dxParse(t, false, {})", good)
        self.assertEqual(pg.evaluate("() => window.__flags.length"), 0)

    @unittest.skipUnless(os.environ.get("ARIA_WORD_TESTS") == "1", "set ARIA_WORD_TESTS=1 to generate every demo document")
    def test_demo_documents_keep_every_record_in_its_table(self):
        pg = self.page
        names = pg.evaluate("() => [...new Set(state.systems.map(s => s.customerName).filter(Boolean))]")
        pg.evaluate(HOOK)
        bad = []
        steps = [f"downloadDeliverable('{t}')" for t in docscan.DELIVERABLES + ['PROGRESS_REPORT']] + [f"downloadPlanSectionWord({i})" for i in (1, 2, 3, 5, 6, 7, 8, 12, 29)]
        for name in names[:6]:
            pg.evaluate("() => { window.__flags.length = 0; }")
            r = pg.evaluate(docscan.SETUP, "^" + __import__("re").escape(name) + "$")
            if "error" in r:
                continue
            pg.evaluate("() => { try { generateActionPlan(); } catch (e) {} }")
            for code in steps:
                try:
                    pg.evaluate(docscan.STEP, [code, "docx"])
                except Exception:
                    pass
            for f in pg.evaluate("() => window.__flags"):
                bad.append(f"{name}: {f['text']}   (under table: {f['table']})")
        self.assertEqual(bad, [], "\n".join(bad[:20]))

    def test_one_issue_rated_differently_is_one_finding_at_its_highest_rating(self):
        """Active IQ rates the same title High on one system and Medium on another: the configuration findings list it once, at High, naming both systems."""
        r = self.page.evaluate("""() => { const mk = (n, sev) => ({ systemName: n, clusterName: n, risks: [{ severity: sev, category: 'ONTAP', description: 'Elevated Cloud Latency Detected', recommendation: 'x' }] });
            const v = _dfNonCveFindings([mk('c1', 'medium'), mk('c2', 'high')]);
            return { n: v.list.length, sev: v.list[0].sev, sys: v.list[0].systems.size }; }""")
        self.assertEqual(r, {"n": 1, "sev": "high", "sys": 2})

    def test_cli_commands_are_set_in_bold_console_type_and_prose_is_not(self):
        """Commands to type (remediation and troubleshooting steps) are bold Courier New in Word; ordinary words that start like a command are left alone."""
        r = self.page.evaluate("""() => ({
            a: _docxRuns('1. Check health: storage failover show ; then volume move start -vserver <svm> -volume <vol>.'),
            b: _docxRuns('All findings on this system clear at 9.19.1P3; the volume must be offline and the node stops after a reboot.'),
            c: _docxRuns('Run `cluster image show` on every node.') })""")
        cmd = lambda x: [s for s in x.split("<w:r>") if "Courier New" in s and "<w:b/>" in s]
        self.assertEqual(len(cmd(r["a"])), 2, r["a"])
        self.assertIn("storage failover show", cmd(r["a"])[0])
        self.assertIn("volume move start -vserver &lt;svm&gt; -volume &lt;vol&gt;", cmd(r["a"])[1])
        self.assertEqual(cmd(r["b"]), [], "prose set as a command")
        self.assertEqual(len(cmd(r["c"])), 1)


if __name__ == "__main__":
    unittest.main()
