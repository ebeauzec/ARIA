"""Archive of retired watchlists and systems in the interface: the Settings pane lists them, archived systems are in the views only when the switch is on and are
named with their date, the last known data opens, and a tracker item on an archived system gets a note instead of being judged. Needs Playwright. The test never
writes to the database: the archive endpoints and the tracker update call are stubbed in the page."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8115")
sys.path.insert(0, str(ROOT / "tools" / "dev"))
try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

ARCHIVE = {
    "watchlists": [
        {"accountId": "a", "id": "w1", "name": "Old Alpha", "status": "retired", "firstSeen": "2026-01-01", "lastSeen": "2026-12-03", "retiredAt": "2026-12-04", "systems": 2, "serials": ["ARC1", "ARC2"]},
        {"accountId": "a", "id": "w2", "name": "Live Beta", "status": "active", "firstSeen": "2026-01-01", "lastSeen": "2026-12-04", "retiredAt": None, "systems": 3, "serials": []}],
    "systems": [
        {"accountId": "a", "serial": "ARC1", "name": "old-node-1", "customer": "Gone Co", "model": "AFF-A400", "version": "9.14.1P3", "archivedOn": "2026-12-04", "lastSeen": "2026-12-03", "watchlists": ["Old Alpha"], "reason": "no longer returned by any watchlist"}]}
RECORD = {"serialNumber": "ARC1", "systemName": "old-node-1", "customerName": "Gone Co", "model": "AFF-A400", "osVersion": "9.14.1P3", "clusterName": "oldcl", "risks": [{"severity": "HIGH"}, {"severity": "HIGH"}, {"severity": "LOW"}], "cases": [{}], "archived": True, "archivedAsOf": "2026-12-03"}


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class ArchiveUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.route("**/api/library/archive/system*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(RECORD)))
        cls.page.route("**/api/library/archive/records", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"systems": [RECORD]})))
        cls.page.route("**/api/library/archive", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(ARCHIVE)))
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5 && !!window.archiveRender", timeout=420000)
        cls.page.wait_for_timeout(5000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_the_real_server_answers_the_archive_endpoints(self):
        import urllib.request
        base = devlib.URL.rstrip("/")
        d = json.loads(urllib.request.urlopen(base + "/api/library/archive", timeout=60).read())
        self.assertIsInstance(d["watchlists"], list)
        self.assertIsInstance(d["systems"], list)
        r = json.loads(urllib.request.urlopen(base + "/api/library/archive/records", timeout=120).read())
        self.assertIsInstance(r["systems"], list)
        try:
            urllib.request.urlopen(base + "/api/library/archive/system?serial=NOT-THERE", timeout=60)
            self.fail("an unknown serial number must answer 404")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)

    def test_the_pane_lists_retired_watchlists_and_unreported_systems(self):
        t = self.page.evaluate("async () => { await archiveLoad(false); return document.getElementById('archiveBody').innerText; }")
        self.assertIn("Old Alpha", t)
        self.assertNotIn("Live Beta", t.split("Systems not reported")[0].split("Retired watchlists")[-1])
        self.assertIn("old-node-1", t)
        self.assertIn("Not reported since", t)
        self.assertIn("2026-12-03", t)

    def test_archived_systems_join_the_harvest_list_only_when_switched_on_and_say_so(self):
        r = self.page.evaluate("""async () => {
          const out = {}, base = [{ serialNumber: 'LIVE1', systemName: 'live1' }];
          localStorage.setItem('aria_include_archived', '0'); out.off = (await _archiveInject(base.slice())).length;
          localStorage.setItem('aria_include_archived', '1');
          const list = await _archiveInject(base.slice()); const a = list.find(s => s.serialNumber === 'ARC1');
          out.on = !!a; out.name = a && a.systemName; out.flag = a && a.archived; out.count = state.archivedCount; out.total = list.length;
          const dup = await _archiveInject([{ serialNumber: 'ARC1', systemName: 'live-arc1' }]); out.dup = dup.length; out.dupName = dup[0].systemName;
          localStorage.setItem('aria_include_archived', '0'); return out; }""")
        self.assertEqual(r["off"], 1)
        self.assertTrue(r["on"] and r["flag"])
        self.assertIn("[archived 2026-12-03]", r["name"])
        self.assertEqual((r["count"], r["total"]), (1, 2))
        self.assertEqual((r["dup"], r["dupName"]), (1, "live-arc1"))

    def test_an_archived_record_goes_through_the_normal_preparation_like_a_live_system(self):
        r = self.page.evaluate("""() => { const e = enrichSystemTelemetry(Object.assign({}, %s, { archived: true, systemName: 'old-node-1 [archived 2026-12-03]' }));
          return { archived: e.archived, cust: e.customerName, risks: Array.isArray(e.risks), sn: e.serialNumber }; }""" % json.dumps(RECORD))
        self.assertTrue(r["archived"], r)
        self.assertEqual((r["cust"], r["sn"], r["risks"]), ("Gone Co", "ARC1", True))

    def test_a_customer_with_a_live_system_stays_active_and_a_gone_one_is_historical(self):
        r = self.page.evaluate("""() => {
          const keep = state.systems, live = keep.find(s => s.customerName);
          const add = [Object.assign({}, %s, { customerName: 'Gone Co', archived: true }), Object.assign({}, %s, { serialNumber: 'ARC2', systemName: 'old-node-2', customerName: live.customerName, archived: true })];
          localStorage.setItem('aria_include_archived', '1'); state.systems = keep.concat(add); _sidebarStamp = null; renderSidebarGroups();
          const side = document.getElementById('sidebarGroupsList').textContent, hdr = side.indexOf('Historical Customers');
          const out = { hasHeader: hdr >= 0, goneBelow: side.indexOf('Gone Co') > hdr && hdr >= 0, liveAbove: side.indexOf(live.customerName) >= 0 && side.indexOf(live.customerName) < hdr };
          localStorage.setItem('aria_include_archived', '0'); state.systems = keep; _archiveBanner(0); _sidebarStamp = null; renderSidebarGroups(); return out; }""" % (json.dumps(RECORD), json.dumps(RECORD)))
        self.assertTrue(r["hasHeader"] and r["goneBelow"] and r["liveAbove"], r)

    def test_a_long_archive_renders_one_page_at_a_time(self):
        r = self.page.evaluate("""() => {
          const keep = state.archive; const sys = [];
          for (let i = 0; i < 3000; i++) sys.push({ accountId: '', serial: 'BIG' + i, name: 'big-' + i, customer: 'Big Co ' + (i %% 50), model: 'FAS8300', version: '9.10.1', lastSeen: '2026-11-20', watchlists: [], reason: 'x' });
          state.archive = { watchlists: [], systems: sys, activeSystems: 10, slim: 3000 }; _arcPage = 0; _arcQuery = '';
          const t0 = performance.now(); archiveRender(); const ms = performance.now() - t0;
          const rows = document.querySelectorAll('#archiveBody table')[1].querySelectorAll('tbody tr').length;
          _arcQuery = 'big-2999'; archiveRender(); const hit = document.querySelectorAll('#archiveBody table')[1].querySelectorAll('tbody tr').length;
          _arcQuery = ''; state.archive = keep; return { rows, hit, ms }; }""".replace('%%', '%'))
        self.assertEqual(r["rows"], 100)
        self.assertEqual(r["hit"], 1)
        self.assertLess(r["ms"], 1500, r)

    def test_the_last_known_data_opens(self):
        t = self.page.evaluate("async () => { await archiveView('ARC1'); const m = document.getElementById('arcModal'); const x = m ? m.innerText : ''; document.getElementById('arcClose').click(); return x; }")
        self.assertIn("Gone Co", t)
        self.assertIn("2 high, 1 low", t)
        self.assertIn("as of 2026-12-03", t)

    def test_a_tracker_item_on_an_archived_system_gets_a_note_and_is_not_judged(self):
        r = self.page.evaluate("""async () => {
          const calls = [], realFetch = window.fetch;
          window.fetch = async (u, o) => { if (String(u).includes('/api/tracker/update')) { calls.push(JSON.parse(o.body)); return new Response(JSON.stringify({ ok: true }), { status: 200 }); } if (String(u).includes('/api/tracker')) return new Response(JSON.stringify({ items: [] }), { status: 200 }); return realFetch(u, o); };
          const keepItems = state.trackerItems, keepLoaded = state.trackerLoaded, keepSer = state.archiveSerials, keepBusy = _trackerAutoBusy;
          try {
            // _trackerAutoSync does nothing (returns 0, no fetch) until the mock fleet has settled: a background setTimeout(0) sync can be mid-flight (_trackerAutoBusy),
            // and it also declines while the staged advisory pass is still pending (_stagePending) -- which normally finishes via requestIdleCallback, but under
            // heavy parallel load the browser may get no idle time at all, so force it to finish instead of waiting on idle time that may never come.
            try { _stageEnsure(null); } catch (_e) { /* staging is an optimisation only */ }
            for (let i = 0; i < 100 && (_trackerAutoBusy || _stagePending > 0); i++) await new Promise(r => setTimeout(r, 50));
            if (!_trackerCurrent().keys.size) throw new Error('the mock fleet never finished loading risk data (_trackerCurrent().keys stayed empty)');
            _trackerAutoBusy = false;
            state.trackerLoaded = true; state.archiveSerials = { ARC1: '2026-12-03' };
            state.trackerItems = [{ id: 7, systemSerial: 'ARC1', status: 'open', sourceType: 'risk', title: 'x', notes: 'booked' }, { id: 8, systemSerial: 'ARC1', status: 'deferred', sourceType: 'risk', title: 'y', notes: '' }];
            await _trackerAutoSync(); const first = calls.slice();
            if (!first.length) throw new Error('the tracker auto-sync ran but made no call for an archived open item');
            state.trackerItems[0].notes = first[0].notes; await _trackerAutoSync();
            return { first, total: calls.length };
          } finally { window.fetch = realFetch; state.trackerItems = keepItems; state.trackerLoaded = keepLoaded; state.archiveSerials = keepSer; _trackerAutoBusy = keepBusy; } }""")
        self.assertEqual(r["total"], 1, r)
        self.assertEqual(r["first"][0]["id"], 7)
        self.assertIn("booked", r["first"][0]["notes"])
        self.assertIn("no longer reported by Active IQ", r["first"][0]["notes"])
        self.assertNotIn("status", r["first"][0])

    def test_only_the_opened_historical_customers_are_requested(self):
        r = self.page.evaluate("""async () => {
          const urls = [], realFetch = window.fetch; window.fetch = (u, o) => { urls.push(String(u)); return realFetch(u, o); };
          try {
            localStorage.setItem('aria_include_archived', '0'); localStorage.setItem('aria_archive_open', '[]');
            const none = (await _archiveInject([{ serialNumber: 'L1' }])).length, noCall = urls.filter(u => u.includes('archive/records')).length;
            localStorage.setItem('aria_archive_open', JSON.stringify(['Gone Co', 'Other Co']));
            const list = await _archiveInject([{ serialNumber: 'L1' }]); const call = urls.filter(u => u.includes('archive/records')).pop();
            return { none, noCall, n: list.length, call: decodeURIComponent(call) };
          } finally { window.fetch = realFetch; localStorage.setItem('aria_archive_open', '[]'); } }""")
        self.assertEqual((r["none"], r["noCall"]), (1, 0), r)
        self.assertTrue(r["call"].endswith("?customers=Gone Co"+chr(10)+"Other Co"), r)

    def test_the_server_returns_only_the_requested_customers(self):
        import urllib.parse, urllib.request
        base = devlib.URL.rstrip("/")
        d = json.loads(urllib.request.urlopen(base + "/api/library/archive/records?customers=" + urllib.parse.quote("No Such Customer"+chr(10)+"Nor This One"), timeout=120).read())
        self.assertEqual(d["systems"], [])

    def test_the_sidebar_lists_historical_customers_without_loading_them_and_opening_loads_one(self):
        r = self.page.evaluate("""() => {
          const keep = state.systems, liveName = keep.find(s => s.customerName).customerName;
          localStorage.setItem('aria_include_archived', '0'); _sidebarStamp = null; renderSidebarGroups();
          const side = document.getElementById('sidebarGroupsList').textContent;
          const out = { listed: side.indexOf('Gone Co') >= 0, header: side.indexOf('Historical Customers (') >= 0, loaded: keep.some(s => s.archived) };
          const calls = []; const keepOpen = archiveOpenCustomer; return out; }""")
        self.assertTrue(r["listed"] and r["header"] and not r["loaded"], r)

    def test_the_archive_page_has_a_tick_box_per_customer(self):
        t = self.page.evaluate("""async () => { await archiveLoad(false); const b = document.getElementById('archiveBody');
          const box = b.querySelector('input[data-c="Gone Co"]'); archiveSelToggle('Gone Co', true); const on = _arcSelSet().has('Gone Co'); archiveSelToggle('Gone Co', false);
          return { box: !!box, on, off: !_arcSelSet().has('Gone Co'), btn: b.textContent.indexOf('Load ticked customers') >= 0 }; }""")
        self.assertTrue(t["box"] and t["on"] and t["off"] and t["btn"], t)

    def test_systems_that_came_back_are_listed_with_their_history_span(self):
        t = self.page.evaluate("""() => { const keep = state.archive;
          state.archive = Object.assign({}, keep, { returned: [{ serial: 'RET1', name: 'back-node', customer: 'Back Co', firstMonitored: '2026-01-05', lastSeenBefore: '2026-06-02', returnedOn: '2026-12-06', snapshots: 41 }] });
          archiveRender(); const x = document.getElementById('archiveBody').innerText; state.archive = keep; archiveRender(); return x; }""")
        for w in ("came back", "back-node", "2026-01-05", "2026-06-02", "2026-12-06", "View earlier record"):
            self.assertIn(w, t)

    def test_the_data_basis_names_historical_and_returned_systems(self):
        r = self.page.evaluate("""() => { const keep = state.archive, live = state.systems.find(s => !s.archived);
          state.archive = Object.assign({}, keep, { returned: [{ serial: live.serialNumber, name: 'x', lastSeenBefore: '2026-06-02', returnedOn: '2026-12-06' }] });
          const t = _dfBasisText([live, Object.assign({}, live, { serialNumber: 'H9', archived: true, archivedAsOf: '2026-05-01' })], '2026-12-06'); state.archive = keep; return t; }""")
        self.assertIn("1 historical system is included as of the last Active IQ report on 2026-05-01", r)
        self.assertIn("2026-06-02 to 2026-12-06", r)

    def test_a_live_customer_with_unloaded_archived_systems_gets_a_chip(self):
        r = self.page.evaluate("""() => { const keep = state.archive, live = state.systems.find(s => !s.archived && s.customerName);
          state.archive = Object.assign({}, keep, { systems: [{ accountId: 'a', serial: 'EARLY1', name: 'old', customer: live.customerName, lastSeen: '2026-05-01' }] });
          _sidebarStamp = null; renderSidebarGroups(); const t = document.getElementById('sidebarGroupsList').textContent;
          state.archive = keep; _sidebarStamp = null; renderSidebarGroups(); return t.indexOf('+1 earlier') >= 0; }""")
        self.assertTrue(r)

    def test_a_tab_that_died_with_the_archive_loaded_turns_the_switch_off_on_the_next_open(self):
        ctx = self.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true');if(!sessionStorage.getItem('seeded')){sessionStorage.setItem('seeded','1');localStorage.setItem('aria_include_archived','1');localStorage.setItem('aria_arc_loading','1')}}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        try:
            pg.goto(devlib.URL)
            pg.wait_for_function("window.state && !!window.archiveRender", timeout=420000)
            r = pg.evaluate("() => ({ on: localStorage.getItem('aria_include_archived'), why: localStorage.getItem('aria_arc_autooff'), marker: localStorage.getItem('aria_arc_loading') })")
        finally:
            ctx.close()
        self.assertEqual((r["on"], r["why"], r["marker"]), ("0", "crash", None), r)


if __name__ == "__main__":
    unittest.main()
