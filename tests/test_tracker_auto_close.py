"""Remediation tracker: a task that is finished outside AutoTAM is closed when Active IQ no longer reports the finding, keeping owner, due date and notes, with a dated
reason; it reopens if the finding returns; an item for a system that is not in the harvest, and one the user deferred, are left alone. Needs Playwright."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8114")
sys.path.insert(0, str(ROOT / "tools" / "dev"))
try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const read = async () => (await (await fetch('/api/tracker', { cache: 'no-store' })).json()).items;
  // load, let the background check that loading starts finish, then run the check once more by hand
  const settle = async () => { await loadTrackerItems(); await wait(1200); await _trackerAutoSync(); await wait(400); return read(); };
  if (!state.mockMode) throw new Error('the test must run on the demo data: it must never write to the real tracker');
  await wait(6000);   // the demo data finishes loading and may rebuild the systems and the tracker once
  const sys0 = state.systems.find(s => (s.risks || []).length && s.contracts && s.contracts.daysRemaining != null);
  const serial = sys0.serialNumber, S = () => state.systems.find(x => x.serialNumber === serial), sys = sys0, r = sys.risks[0], post = it => fetch('/api/tracker', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items: [it] }) });
  const base = { accountId: '', customerName: 'Demo', systemSerial: sys.serialNumber, systemName: sys.systemName, sourceType: 'risk', severity: 'high', detail: '' };
  const live = _trackerRiskTitle(r), gone = 'Software: a finding that Active IQ no longer lists';
  const upd = async (items, t, patch) => fetch('/api/tracker/update', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: items.find(i => i.title === t && i.systemSerial === sys.serialNumber).id, ...patch }) });
  await post({ ...base, itemKey: _trackerItemKey('risk', sys.serialNumber, live), title: live });
  await post({ ...base, itemKey: _trackerItemKey('risk', sys.serialNumber, gone + ' deferred'), title: gone + ' deferred' });
  await post({ ...base, itemKey: _trackerItemKey('risk', 'NOT-IN-HARVEST', gone), title: gone, systemSerial: 'NOT-IN-HARVEST' });
  // a task that was assigned (owner, due date, notes) for a finding that is no longer reported
  await post({ ...base, itemKey: _trackerItemKey('risk', sys.serialNumber, gone), title: gone });
  let items = await read();
  await upd(items, gone, { status: 'in_progress', owner: 'Sam', dueDate: '2026-12-31', notes: 'booked for the window' });
  await upd(items, gone + ' deferred', { status: 'deferred' });
  items = await settle();
  const pick = (t, ser) => ({ ...(items.find(i => i.title === t && i.systemSerial === (ser || sys.serialNumber)) || {}) });
  const a = pick(gone), l = pick(live), d = pick(gone + ' deferred'), o = pick(gone, 'NOT-IN-HARVEST');
  // the finding comes back
  S().risks.push({ category: 'Software', description: 'a finding that Active IQ no longer lists', severity: 'high' });
  items = await settle();
  const b = pick(gone);
  // a renewed contract
  const ser2 = state.systems.find(s => s.contracts && s.contracts.daysRemaining != null && (s.risks || []).length).serialNumber, sy2 = state.systems.find(x => x.serialNumber === ser2);
  const ct = 'Support contract expiring in 20 day(s)';
  sy2.contracts.daysRemaining = 400;
  await post({ ...base, systemSerial: sy2.serialNumber, sourceType: 'contract', itemKey: _trackerItemKey('contract', sy2.serialNumber, ct), title: ct });
  items = await settle();
  const c = pick(ct, sy2.serialNumber);
  return { a, l, d, o, b, c };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class TrackerAutoCloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5 && !!window._trackerAutoSync", timeout=420000)
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_an_assigned_task_is_closed_when_the_finding_is_gone_and_keeps_its_owner_and_notes(self):
        a = self.r["a"]
        self.assertEqual(a["status"], "resolved")
        self.assertEqual(a["owner"], "Sam")
        self.assertEqual(a["dueDate"], "2026-12-31")
        self.assertIn("booked for the window", a["notes"])
        self.assertIn("[auto] Closed", a["notes"])

    def test_a_finding_still_reported_stays_open(self):
        self.assertEqual(self.r["l"]["status"], "open")

    def test_deferred_items_and_systems_outside_the_harvest_are_left_alone(self):
        self.assertEqual(self.r["d"]["status"], "deferred")
        self.assertEqual(self.r["o"]["status"], "open")

    def test_the_item_reopens_when_the_finding_returns(self):
        self.assertEqual(self.r["b"]["status"], "open")
        self.assertIn("[auto] Reopened", self.r["b"]["notes"])

    def test_a_renewed_contract_closes_its_item(self):
        self.assertEqual(self.r["c"]["status"], "resolved")


if __name__ == "__main__":
    unittest.main()
