"""The workaround an advisory gives is shown only for the product the system runs, and as plain text: a StorageGRID workaround must not appear on an ONTAP system, and no HTML (<br>, <a href>) reaches a finding.
Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8117")
sys.path.insert(0, str(ROOT / "tools" / "dev"))
try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

SG = 'StorageGRID (formerly StorageGRID Webscale): <br>\n<a href="https://kb.netapp.com/hybrid/SGRID/Grid_Tenant_Manager_Issues/CSG-28196">https://kb.netapp.com/hybrid/SGRID/Grid_Tenant_Manager_Issues/CSG-28196</a>'
MIXED = 'ONTAP: <br>\nRestrict access to the management LIF. <br>\nStorageGRID (formerly StorageGRID Webscale): <br>\nApply the grid firewall rule.'
SRC = ['https://docs.netapp.com/us-en/storagegrid-appliances/sg6000/x.html', 'https://docs.netapp.com/us-en/e-series-santricity/sm-support/y.html', 'https://docs.netapp.com/us-en/ontap/z.html', 'https://kb.netapp.com/on-prem/ontap/OHW/OHW-KBs/some_article', 'https://security.netapp.com/advisory/ntap-20240105-0004/']
JS_SRC = "(src) => { const mk = (fam, extra) => Object.assign({}, state.systems[0], extra || {}); const norm = (fam, sys) => _dpSourcesFor(sys, fam, src).map(u => u.replace(/^https:\/\//, '').split('/').slice(0, 3).join('/')); return { ontap: norm('ontap', {}), storagegrid: norm('storagegrid', {}), standalone: norm('eseries', { systemName: 'standalone-test-01', model: '2812', platformExtras: {}, platformType: 'E-SERIES' }), appliance: norm('eseries', { systemName: 'x-sg-st01', model: '2806', platformExtras: { parentGrid: 'g' } }) }; }"
JS = "([a, b]) => [_advWorkaroundSummary(a, 'ontap'), _advWorkaroundSummary(a, 'storagegrid'), _advWorkaroundSummary(b, 'ontap'), _advWorkaroundSummary(b, 'storagegrid')]"


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class AdvisoryWorkaround(unittest.TestCase):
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

    def test_a_workaround_for_another_product_is_not_shown_and_no_html_is(self):
        sg_on_ontap, sg_on_sg, mixed_ontap, mixed_sg = self.page.evaluate(JS, [SG, MIXED])
        self.assertEqual(sg_on_ontap, '')                                   # a StorageGRID-only workaround says nothing for ONTAP
        self.assertIn('CSG-28196', sg_on_sg)                                # and is kept for StorageGRID, as plain text
        for s in (sg_on_ontap, sg_on_sg, mixed_ontap, mixed_sg):
            self.assertNotRegex(s, r'<[^>]+>')
        self.assertIn('management LIF', mixed_ontap)
        self.assertNotIn('grid firewall', mixed_ontap)
        self.assertIn('grid firewall', mixed_sg)

    def test_documentation_of_another_product_is_not_listed_as_a_source(self):
        r = self.page.evaluate(JS_SRC, SRC)
        self.assertEqual([x for x in r['ontap'] if 'storagegrid' in x or 'e-series' in x], [])                  # an ONTAP cluster is not pointed at StorageGRID or SANtricity pages
        self.assertIn('docs.netapp.com/us-en/ontap', r['ontap'])
        self.assertEqual([x for x in r['standalone'] if 'storagegrid' in x or x == 'docs.netapp.com/us-en/ontap'], [])               # nor a standalone E-Series array at StorageGRID appliance or ONTAP pages
        self.assertTrue(any('e-series' in x for x in r['standalone']))
        self.assertTrue(any('storagegrid' in x for x in r['appliance']) and any('e-series' in x for x in r['appliance']))   # an appliance controller keeps both
        for k in ('ontap', 'standalone', 'appliance'):
            self.assertIn('kb.netapp.com/on-prem/ontap', r[k])                                                  # pages that name no product family always stay


if __name__ == '__main__':
    unittest.main()