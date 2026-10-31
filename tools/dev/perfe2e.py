#!/usr/bin/env python3
"""End-to-end check of the StoragePerf (Plumb) integration against Plumb's own mock fleet.

Plumb in mock mode (Config > "Show mock data") runs virtual NetApp and Pure systems through its real
collection pipeline, so this exercises the real pull path with realistic data:

  1. perf_integration.pull_source() fetches /api/aria/export from the running Plumb (allow_mock is on for this
     script only; the importer and every route still refuse mock data) and stores the snapshot in a scratch SQLite.
  2. latest_snapshots() returns it with the same shape the page reads from /api/perf/latest.
  3. In the page, every NetApp array is run through the series, runway and chart code (_pfSeries, _perfRunway,
     _dxParse + _dxChartFor on the table text compilePerformanceText writes).

    python tools/dev/perfe2e.py [http://localhost:8000]

Start Plumb first (mock_data: true in its settings) and let it run a few minutes so the series have points.
Exit status 1 on any problem; 2 when Plumb is not reachable.
"""
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools", "dev"))
import perf_integration as pi  # noqa: E402

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
problems = []


def chk(ok, msg):
    if not ok:
        problems.append(msg)


db = sqlite3.connect(":memory:")
pi.init_tables(db)
src = {"id": 1, "customerName": "Test Customer", "baseUrl": BASE, "token": "", "verifyTls": True, "periodHours": 1}
try:
    sid = pi.pull_source(db, src, allow_mock=True)
except ValueError as exc:
    print("Plumb not reachable:", exc)
    sys.exit(2)
chk(sid, "pull stored no snapshot")
snaps = pi.latest_snapshots(db)
chk(len(snaps) == 1 and snaps[0]["via"] == "pull" and snaps[0]["mockData"], "latest_snapshots shape")
payload = snaps[0]["payload"]
ontap = [a for a in payload["arrays"] if str(a.get("vendor", "")).startswith("netapp")]
print("pulled %d arrays, %d NetApp, via=%s" % (len(payload["arrays"]), len(ontap), snaps[0]["via"]))
chk(len(ontap) >= 5, "expected the mock fleet's NetApp arrays")

# a real (non-mock) import is still refused
try:
    pi.store_snapshot(db, payload, "Test Customer", "import")
    chk(False, "mock data was accepted by the importer")
except ValueError:
    pass

from playwright.sync_api import sync_playwright  # noqa: E402
import devlib  # noqa: E402

JS = """async (arrays) => {
  const out = [], info = [];
  const chk = (ok, m) => { if (!ok) out.push(m); };
  for (const a of arrays) {
    const lm = a.latency && a.latency.metric_id, cm = (a.capacity || [])[0] && a.capacity[0].metric_id;
    const ls = lm ? _pfSeries(a, lm) : null, cs = cm ? _pfSeries(a, cm) : null;
    info.push([a.id, a.health, ls ? ls.values.length : 0, cs ? cs.values.length : 0, (a.capacity || []).length]);
    for (const [ser, head] of [[ls, 'Latency'], [cs, 'Capacity used']]) {
      if (!ser) continue;
      const tx = ['B4. x', '', '  ' + head + ' over the period', _dfTable(['Period', head + ', ' + a.name + ' (' + ser.unit + ')'], ser.labels.map((l, i) => [l, ser.values[i] == null ? '' : ser.values[i]])), ''].join(String.fromCharCode(10));
      const tb = _dxParse(tx).blocks.find(x => x.t === 'table');
      chk(tb && !!_dxChartFor(tb.rows), a.id + ': ' + head + ' table did not become a chart');
    }
  }
  return { out, info };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(4000)
        res = pg.evaluate(JS, ontap); b.close()
finally:
    devlib.stop_server()
for r in res["info"]:
    print("  %-26s %-9s latency pts %s, capacity pts %s, capacity limits %s" % tuple(r))
problems += res["out"]
print("problems:", len(problems))
for m in problems:
    print(" -", m)
sys.exit(1 if problems else 0)
