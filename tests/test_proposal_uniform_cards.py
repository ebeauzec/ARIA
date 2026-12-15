"""The findings listed after the prioritised actions of the Technical Solution Proposal (SAN/NAS, StorageGRID, E-Series, platform) use the same card shape as the actions
before them, so the Word document and the deck show one look for every numbered item. Playwright, demo data, no state changed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools" / "dev"))
import devlib

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

CASE = """() => {
  const a = _spExtraCard(13, 'best practice', 'SAN/NAS STORAGE', '2 volumes have a large snapshot footprint (over 30%). Review snapshot retention.');
  const b = _spExtraCard(14, 'high', 'ONTAP PLATFORM', 'cluster-a: Drive model past end of support', '36 x X318: end of support 30 Sep 2026.');
  const L = s => s.split('\\n');
  return { a, b, startA: _dxCardStart(L(a)[0]), startB: _dxCardStart(L(b)[0]), cardA: _dxCollectCard(L(a), 0, _dxCardStart(L(a)[0])), cardB: _dxCollectCard(L(b), 0, _dxCardStart(L(b)[0])) };
}"""


@unittest.skipUnless(sync_playwright, "playwright is not installed")
class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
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

    def test_extra_findings_become_cards(self):
        r = self.page.evaluate(CASE)
        self.assertEqual(r["startA"]["sev"], "BEST PRACTICE", r)
        self.assertEqual(r["startA"]["cls"], "SAN/NAS STORAGE", r)
        self.assertEqual(r["startB"]["sev"], "HIGH", r)
        self.assertTrue(r["cardA"] and r["cardA"]["block"]["rows"], r)
        self.assertTrue(r["cardB"] and r["cardB"]["block"]["rows"], r)
        self.assertEqual(r["cardB"]["block"]["rows"][0][0], "Finding", r)

    def test_a_headline_is_not_cut_inside_a_quotation(self):
        h = self.page.evaluate("() => _dxHeadline('Follow NetApp guidance \"ONTAP node in reboot loop after 9.19.1 upgrade with error: page fault\" to correct the configuration')")
        self.assertNotEqual(h["head"].count('"') % 2, 1, h)

    def test_a_single_finding_has_the_same_shape_as_a_group(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("-> Fix: ${g.fix}", src)

    def test_the_category_tag_keeps_its_acronyms(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        i = src.index("cls = b.cls ?")
        self.assertIn("_DX_ACRONYMS.has(w.toLowerCase()) ? w.toUpperCase()", src[i:i + 400])

    def test_the_finding_detail_is_not_cut_at_220_characters(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertNotIn(".trim().slice(0, 220), advisory:", src)

    def test_repeated_closing_blocks_keep_only_the_last_copy(self):
        r = self.page.evaluate("""() => { const h = '## What Changed (Last 30 Days)', rel = '## Related Findings, and Where the Complete List Is';
          const d = 'a\\n\\n' + h + '\\n\\nA1\\n\\n' + rel + '\\n\\nR1\\n\\n17. LIFECYCLE & RENEWAL\\n' + '-'.repeat(30) + '\\nbody\\n\\n' + h + '\\n\\nA2\\n\\n' + rel + '\\n\\nR2\\n';
          return _dfDropRepeatedBlocks(d); }""")
        self.assertEqual(r.count("What Changed (Last 30 Days)"), 1, r)
        self.assertIn("A2", r)
        self.assertNotIn("A1", r)
        self.assertIn("17. LIFECYCLE & RENEWAL", r)

    def test_a_long_heading_is_cut_at_a_sentence_not_with_an_ellipsis(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        i = src.index("function _dxSplitLongHeadings")
        self.assertIn("dot = t.indexOf('. ', 20)", src[i:i + 900])

    def test_the_new_risk_table_does_not_print_an_underscore_label(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("g.sev.toLowerCase().replace(/_/g, ' ')", src)

    def test_the_coverage_lines_are_separate_paragraphs(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("_cv.join(' ')", src)

    def test_the_email_lists_one_shape_for_every_action(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("+ '\\nFix: ' + g.fix", src)
        self.assertIn("**[OPERATIONAL]** Restore AutoSupport on", src)

    def test_every_procedure_numbers_its_steps_one_after_the_other(self):
        import json
        d = json.loads((Path(__file__).parent.parent / "tools" / "playbooks.json").read_text(encoding="utf-8"))
        pbs = d if isinstance(d, list) else list(d.get("playbooks", d).values()) if isinstance(d.get("playbooks", d), dict) else d["playbooks"]
        import re
        for p in pbs:
            nums = [int(m.group(1)) for x in p.get("steps", []) for m in [re.match(r"(\d+)\.\s", x)] if m]
            self.assertEqual(nums, list(range(1, len(nums) + 1)), p.get("id"))

    def test_the_guidance_links_continue_the_step_numbers(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("`${_n0 + 1 + i}. `", src)

    def test_the_remaining_layout_fixes_are_in_the_source(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("const _seen = new Set([String(risk.advisoryUrl", src)   # a Source line is not repeated, nor the Reference page
        self.assertIn("&& !(plan.steps || []).some(st => String(st).includes(ref))", src)   # the ticket does not repeat the procedure's Reference
        self.assertIn("'StorageGRID node '", src)   # a grid node known only by its serial number is labelled
        self.assertIn("String(e.name).replace(/(\\S)\\(/, '$1 (')", src)   # a switch name breaks before the bracket, not inside the serial number

    def test_device_names_are_not_links_and_nvmem_is_not_nvme(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("a host name such as SW01.example.gov is a device name", src)
        self.assertIn("/nvme(?!m)/.test(desc)", src)
        self.assertNotIn('desc.includes("nvme")', src)

    def test_commands_and_clipped_text_read_the_same_in_every_cell(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("(_dxCmdSpans(m[4]).length || /\\S\\s+\\S/.test(m[4]))", src)   # every multi-word code span is bold Courier, not only the known commands
        self.assertIn("if (sp > n * 0.6) c = c.slice(0, sp); return c.replace(/[\\s,;:(\\-]+$/, '') + '\u2026'; };   // cut at a word", src)
        self.assertNotIn("'Firmware', 'Recommended', 'End of Support'", src)   # the header broke as "Recommende / d"

    def test_a_gated_guidance_link_becomes_the_sign_in_pointer_not_a_dash(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("if (a.url && _GATED_FIX_RX.test(String(a.url))) return `${i + 1}. ${_SIGNIN_FIX_LEAD}${a.url}`;", src)

    def test_the_official_fix_pointer_is_written_once_and_prose_is_not_a_link_entry(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("!String(x).includes(_SIGNIN_FIX_LEAD) && ", src)   # the pointer built from the guidance is not added a second time
        self.assertIn("/\\s\\u2014\\s+https?:\\/\\/\\S+\\s*$/.test(String(x))", src)   # only "title - address" entries are guidance links
        self.assertIn("!/^MC-[A-Z]+$/.test(c)", src)   # MC-CORE, MC-STOR stay as written in a heading

    def test_the_proposal_no_longer_writes_plain_lines(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertNotIn(". [SAN/NAS STORAGE] ${f}", src)
        self.assertNotIn(". [STORAGEGRID] ${f.grid}", src)
        self.assertIn("_spExtraCard(", src)


if __name__ == "__main__":
    unittest.main()
