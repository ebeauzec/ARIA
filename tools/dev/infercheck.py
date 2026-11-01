#!/usr/bin/env python3
"""The readings of the history (_dfInferences): each rule on built-up systems, no false alarm on healthy ones, wording always lists more than one possibility,
the section appears once in the working documents and in the Management Summary document and deck.

    python tools/dev/infercheck.py [out_dir]     (writes the demo fleet's readings to out_dir/readings.md to look at)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import devlib
from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else ''
JS = """() => {
  const out = [], chk = (c, m) => { if (!c) out.push(m); };
  const NOW = Date.parse('2026-11-01T00:00:00Z'), day = n => new Date(NOW - n * 86400000).toISOString();
  const flat = (start, step, n) => Array.from({ length: n }, (_, i) => ({ month: new Date(Date.UTC(2026, 10 - (n - 1 - i), 1)).toISOString().slice(0, 7), usedTB: start + step * i, rawTB: 100 }));
  const mk = (o) => Object.assign({ customerName: 'Cust A', systemName: 'sys', clusterName: 'sys', serialNumber: String(Math.random()), latestAsupDate: day(2), contractActive: true, contractEndDate: '2027-06-01' }, o);
  const ids = l => l.map(r => r.id);
  // healthy fleet: nothing
  const healthy = [mk({ systemName: 'a1', clusterName: 'a1', clusterMonthlyCapacity: flat(40, 1, 10) }), mk({ systemName: 'a2', clusterName: 'a2', clusterMonthlyCapacity: flat(60, 1.2, 10) })];
  chk(_dfInferences(healthy, { now: NOW }).length === 0, 'a healthy fleet produced readings: ' + ids(_dfInferences(healthy, { now: NOW })));
  // AutoSupport quiet, with a shared cause
  const q = [mk({ systemName: 'q1', clusterName: 'q1', latestAsupDate: day(60) }), mk({ systemName: 'q2', clusterName: 'q2', latestAsupDate: day(61) }), mk({ systemName: 'q3', clusterName: 'q3', latestAsupDate: day(59) }), mk({ systemName: 'ok', clusterName: 'ok' })];
  let r = _dfInferences(q, { now: NOW }), a = r.find(x => x.id === 'asup-quiet');
  chk(a && a.names.length === 3 && !a.names.includes('ok'), 'asup-quiet names ' + (a && a.names));
  chk(a && a.shows.some(x => /within a week of each other/.test(x)), 'shared cause not noted');
  chk(a && a.maybe.length >= 2 && a.confirm, 'asup-quiet lacks possibilities or a confirm line');
  chk(_dfInferences([mk({ latestAsupDate: day(20) })], { now: NOW }).length === 0, 'a 20-day gap should not be a reading');
  // a step in capacity, with a sibling that fell in the same month
  const up = flat(40, 1, 10); up[8].usedTB += 14; up[9].usedTB += 14;
  const dn = flat(80, 1, 10).map((x, i) => i >= 8 ? Object.assign({}, x, { usedTB: x.usedTB - 25 }) : x);
  r = _dfInferences([mk({ systemName: 'u1', clusterName: 'u1', clusterMonthlyCapacity: up }), mk({ systemName: 'd1', clusterName: 'd1', clusterMonthlyCapacity: dn })], { now: NOW });
  const c = r.find(x => x.id === 'capacity-step');
  chk(c && c.names.includes('u1') && !c.names.includes('d1'), 'capacity-step names ' + (c && c.names));
  chk(c && /d1 fell by/.test(c.shows.join(' ')), 'sibling that fell not named: ' + (c && c.shows.join(' ')));
  chk(c && /moved between the two clusters/.test(c.maybe.join(' ')), 'sibling possibility missing');
  r = _dfInferences([mk({ systemName: 'u2', clusterName: 'u2', clusterMonthlyCapacity: up })], { now: NOW });
  chk(r.find(x => x.id === 'capacity-step') && r.find(x => x.id === 'capacity-step').strength === 'weak', 'a step with no sibling is weak');
  // the retired-or-abandoned pattern: contract + silence, then all three
  const d2 = [mk({ systemName: 'z1', clusterName: 'z1', contractActive: false, contractEndDate: '2026-01-01', latestAsupDate: day(120) })];
  r = _dfInferences(d2, { now: NOW });
  chk(ids(r).includes('decommission-pattern') && !ids(r).includes('asup-quiet'), 'two signals: ' + ids(r));
  chk(r[0].strength === 'moderate' && r[0].maybe.length >= 3, 'pattern strength or possibilities');
  const gone = flat(120, -1, 10).map((x, i) => Object.assign({}, x, { usedTB: i < 4 ? 120 : 30 }));
  r = _dfInferences([mk({ systemName: 'z2', clusterName: 'z2', contractActive: false, contractEndDate: '2026-01-01', latestAsupDate: day(120), clusterMonthlyCapacity: gone })], { now: NOW });
  chk(r.find(x => x.id === 'decommission-pattern') && r.find(x => x.id === 'decommission-pattern').strength === 'strong', 'three signals should be strong: ' + JSON.stringify(r.map(x => x.id + x.strength)));
  // upgrade history: a rollback, a burst, a frozen release; an ordinary history is no reading
  const U = (from, to, n) => ({ from, to, date: day(n) });
  const okH = [mk({ systemName: 'h1', clusterName: 'h1', upgradeHistory: [U('9.12.1P4', '9.14.1P8', 400), U('9.14.1P8', '9.16.1P6', 60)] })];
  chk(_dfInferences(okH, { now: NOW }).length === 0, 'an ordinary upgrade history produced readings: ' + ids(_dfInferences(okH, { now: NOW })));
  r = _dfInferences([mk({ systemName: 'v1', clusterName: 'v1', upgradeHistory: [U('9.14.1P8', '9.16.1P6', 100), U('9.16.1P6', '9.14.1P8', 80)] })], { now: NOW });
  chk(r.find(x => x.id === 'upgrade-revert') && r.find(x => x.id === 'upgrade-revert').names.includes('v1'), 'rollback not found: ' + ids(r));
  r = _dfInferences([mk({ systemName: 'b1', clusterName: 'b1', upgradeHistory: [U('9.14.1P4', '9.14.1P8', 150), U('9.14.1P8', '9.14.1P10', 90), U('9.14.1P10', '9.14.1P12', 20)] })], { now: NOW });
  chk(r.find(x => x.id === 'upgrade-burst') && /3 times/.test(r.find(x => x.id === 'upgrade-burst').shows.join(' ')), 'burst not found: ' + ids(r));
  r = _dfInferences([mk({ systemName: 'f1', clusterName: 'f1', upgradeHistory: [U('9.7P3', '9.8P10', 1700)] })], { now: NOW });
  chk(r.find(x => x.id === 'line-frozen') && /4 years/.test(r.find(x => x.id === 'line-frozen').shows.join(' ')), 'frozen release not found: ' + JSON.stringify(r.map(x => x.shows)));
  // the same finding on many clusters in a week
  const wv = Array.from({ length: 6 }, (_, i) => mk({ systemName: 'w' + i, clusterName: 'w' + i, risks: [{ id: 'X1', description: 'Shared advisory', firstSeen: day(2) }, { id: 'old', description: 'Old', firstSeen: day(200) }] }));
  r = _dfInferences(wv, { now: NOW });
  chk(r.find(x => x.id === 'finding-wave') && /6 of 6 clusters/.test(r.find(x => x.id === 'finding-wave').shows.join(' ')), 'finding wave not found: ' + ids(r));
  chk(!ids(_dfInferences(wv.slice(0, 3), { now: NOW })).includes('finding-wave'), 'three clusters should not be a wave');
  // measured latency: rising without load, a daily peak, and a calm array
  const T0 = NOW / 1000 - 72 * 3600, series = (f, n) => Array.from({ length: n }, (_, i) => [T0 + i * 3600, f(i)]);
  const arr = (nm, lat, cpu) => ({ array: { name: nm, metrics: [{ id: 'volume_avg_latency', sparkline: lat }, { id: 'node_cpu_busy', sparkline: cpu }, { id: 'aggr_disk_busy', sparkline: cpu }] } });
  const calm = series(i => 20 + (i % 3) * 0.2, 72);
  r = _dfInferences([mk({})], { now: NOW, perf: [arr('P1', series(i => 2 + i * 0.1, 72), calm)] });
  chk(r.find(x => x.id === 'latency-unexplained') && r.find(x => x.id === 'latency-unexplained').names.includes('P1'), 'unexplained latency not found: ' + ids(r));
  r = _dfInferences([mk({})], { now: NOW, perf: [arr('P2', series(i => 2 + i * 0.1, 72), series(i => 20 + i * 0.5, 72))] });
  chk(!ids(r).includes('latency-unexplained'), 'latency that follows load should not be a reading');
  r = _dfInferences([mk({})], { now: NOW, perf: [arr('P3', series(i => (i % 24 === 14 ? 12 : 2), 72), calm)] });
  const pk = r.find(x => x.id === 'latency-peak');
  chk(pk && /around \\d\\d:00 UTC on 3 of 4 days|on 3 of 3 days|on [23] of \\d days/.test(pk.shows.join(' ')), 'daily peak not found: ' + (pk && pk.shows));
  r = _dfInferences([mk({})], { now: NOW, perf: [arr('P4', series(i => 2 + (i % 5) * 0.1, 72), calm)] });
  chk(!ids(r).some(x => /^latency/.test(x)), 'a calm array produced readings: ' + ids(r));
  r = _dfInferences([mk({})], { now: NOW, perf: [arr('P5', series(i => (i === 14 ? 12 : 2), 24), calm.slice(0, 24))] });
  chk(!ids(r).includes('latency-peak'), 'a 24-hour window cannot show a recurring peak');
  // wording: never undefined/NaN, never a flat cause
  const all = _dfInferences(wv, { now: NOW }).concat(_dfInferences([mk({ systemName: 'v1', clusterName: 'v1', upgradeHistory: [U('9.14.1P8', '9.16.1P6', 100), U('9.16.1P6', '9.14.1P8', 80), U('9.7P3', '9.8P10', 1700)] })], { now: NOW }), _dfInferences([mk({})], { now: NOW, perf: [arr('P1', series(i => 2 + i * 0.1, 72), calm), arr('P3', series(i => (i % 24 === 14 ? 12 : 2), 72), calm)] }), r.slice(0, 0)).concat(_dfInferences(q, { now: NOW }), _dfInferences([mk({ systemName: 'u1', clusterName: 'u1', clusterMonthlyCapacity: up })], { now: NOW }));
  all.forEach(x => { const t = [x.title, ...x.shows, ...x.maybe, x.confirm].join(' '); ['undefined', 'NaN', '[object', 'null'].forEach(w => chk(!t.includes(w), x.id + ' contains ' + w)); chk(x.maybe.length >= 2, x.id + ' gives a single reason'); });
  // documents
  const md = _dfInferenceMd(q, 0);
  chk(/^## What the History Suggests/.test(md) && /\\*\\*It may mean\\*\\*/.test(md), 'markdown section shape');
  chk(_dfAppendReadings(_dfAppendReadings('Doc\\n', q), q).split('What the History Suggests').length === 2, 'section appended twice');
  // the demo fleet
  const demo = _dfInferences(state.systems);
  const info = demo.map(x => [x.id, x.strength, x.names.length]);
  const ms = compileManagementSummary(state.systems, 'Customer: Harbourview'), spec = deckBuild_summary(state.systems, 'Customer: Harbourview'), lint = deckLint(spec);
  chk(!demo.length || /WHAT THE HISTORY SUGGESTS/.test(ms), 'Management Summary lacks the readings');
  chk(!demo.length || spec.slides.some(s => s.title === 'What the history suggests'), 'summary deck lacks the readings slide');
  chk(lint.length === 0, 'deck lint: ' + lint.join('; '));
  ['undefined', 'NaN', '[object'].forEach(w => chk(!ms.includes(w), 'Management Summary contains ' + w));
  return { out, info, text: _dfInferenceMd(state.systems, 0) };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000)
        pg.wait_for_timeout(3000)
        res = pg.evaluate(JS)
        b.close()
finally:
    devlib.stop_server()
print('demo fleet readings:', res['info'])
if OUT:
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, 'readings.md'), 'w', encoding='utf-8').write(res['text'])
print('problems:', len(res['out']))
for m in res['out']:
    print(' -', m)
sys.exit(1 if res['out'] else 0)
