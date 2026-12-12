"""
test_cab_stack_diagram.py - the stack drawing of the cabling views.
===================================================================
Playwright, demo data. Two faults seen in a customer document (Stack 2: adapters e4b, e5a, 1 shelf):
  * Both adapters were drawn red and the analysis raised a high finding "Controller port e4b carries a shelf path but reports auto-100g_cr4-fd-up": an Ethernet shelf port
    reports its negotiated speed and duplex followed by the link state ("...-fd-up"), and every state other than exactly "UP" was read as down.
  * With one module the path stood in the middle of the picture, where the shelf box stands, so the grey line and the green connector ran through the shelf's text.

Run via: python tests/run_tests.py  (or directly: python tests/test_cab_stack_diagram.py)
"""

import re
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


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class CabStackDiagramTests(unittest.TestCase):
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

    def test_a_port_state_is_read_by_its_last_word(self):
        r = self.page.evaluate("""() => ['up', 'UP', 'down', 'auto-100g_cr4-fd-up', 'auto-25g-fd-down', 'online', 'offline', 'auto', 'unknown', '', null].map(_cabPortState)""")
        self.assertEqual(r, ['up', 'up', 'down', 'up', 'down', 'up', 'down', '', '', '', ''])

    def _svg(self, state):
        return self.page.evaluate("""(state) => {
          const shelf = { id: '20', num: 20, model: 'NS224NSM100', drives: 12, spares: 0, bays: { total: 24, empty: 12 }, slots: [0, 1, 2], bad: [], reach: { A: { adapters: ['e4b', 'e5a'] } }, mods: { A: { conn: 4, ext: 4 } }, hit: false };
          const st = { adapters: new Set(['e4b', 'e5a']), shelves: [shelf] };
          const an = { portBy: { e4b: { n: 'e4b', st: state, gbps: 100 }, e5a: { n: 'e5a', st: state } }, hitAdapters: new Set() };
          return _cabStackSvg(st, an, 'Stack 2: adapters e4b, e5a, 1 shelf'); }""", state)

    def test_an_ethernet_shelf_port_that_is_up_is_not_drawn_red(self):
        svg = self._svg("auto-100g_cr4-fd-up")
        boxes = re.findall(r'<rect x="[\d.]+" y="[\d.]+" width="[\d.]+" height="36" rx="6" fill="none" stroke="(#[0-9A-F]{6})"', svg)
        self.assertEqual(boxes, ["#1D9E75", "#1D9E75"], boxes)
        self.assertNotEqual(self._svg("auto-100g_cr4-fd-down").count("#E24B4A"), 0)   # a port that is down is still red

    def test_the_analysis_raises_no_finding_for_a_port_that_is_up(self):
        r = self.page.evaluate("""() => { const src = _cabPortState.toString(); return ['auto-100g_cr4-fd-up', 'up', 'auto-100g_cr4-fd-down'].map(x => _cabPortState(x) === 'down'); }""")
        self.assertEqual(r, [False, False, True])

    def test_with_one_module_the_path_does_not_cross_the_shelf_box(self):
        svg = self._svg("up")
        shelf = re.search(r'<rect x="([\d.]+)" y="[\d.]+" width="250" height="52"', svg)
        self.assertIsNotNone(shelf, svg[:400])
        x0 = float(shelf.group(1))
        # every vertical line of the path and the start of the connector lie left of the shelf box
        xs = [float(x) for x in re.findall(r'<line x1="([\d.]+)" y1="[\d.]+" x2="\1" y2="[\d.]+" stroke="#888780"', svg)]
        self.assertTrue(xs and all(x < x0 for x in xs), (xs, x0))
        conn = re.search(r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="\2" stroke="#1D9E75"', svg)
        self.assertIsNotNone(conn)
        self.assertLess(float(conn.group(1)), x0)
        self.assertAlmostEqual(float(conn.group(3)), x0, delta=0.5)   # the connector ends on the shelf's edge, not in its middle

    def test_both_adapters_of_a_module_are_joined_to_the_path(self):
        svg = self._svg("up")
        segs = re.findall(r'<line x1="120" y1="([\d.]+)" x2="120" y2="([\d.]+)" stroke="#888780"', svg)
        self.assertGreaterEqual(len(segs), 2, segs)   # the short link between the two adapter boxes, then the path to the shelf


if __name__ == "__main__":
    unittest.main()
