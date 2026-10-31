"""Phase 1 of the Plumb (StoragePerf) integration on the demo data: the measured runway replaces Active IQ's for a matched system with a fresh snapshot and goes back when the snapshot is stale;
a customer without a snapshot is untouched; the health score only counts performance when a snapshot matches. Exit 1 on any problem."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """async () => {
  const out = [], chk = (c, m) => { if (!c) out.push({ unit: m }); };
  await loadPerfData();
  const matched = state.systems.filter(s => getSystemPerf(s));
  chk(matched.length > 0, 'the demo has matched systems');
  // A long capture can show flat capacity, so the demo may have no runway entry: add one in memory to test the logic
  if (!matched.some(s => s.projections && _perfRunway(s))) {
    const t = matched.find(s => s.projections);
    if (t) { const a = getSystemPerf(t).array; a.capacity = (a.capacity || []).concat([{ metric_id: 'aggr_capacity', label: 'Aggregate Capacity Used', unit: '%', current: 88, critical: 90, days_to_critical: 40 }]); _applyPerfRunway(state.systems); }
  }
  const withProj = matched.filter(s => s.projections && _perfRunway(s));
  chk(withProj.length > 0, 'a matched system has a measured runway');
  const s = withProj.find(x => x.projections._aiq && x.projections._aiq.daysToLimit !== _perfRunway(x).days) || withProj[0];
  _applyPerfRunway(state.systems);   // loadPerfData has applied it once already: the Active IQ figure is the one kept in _aiq
  const aiq = s.projections._aiq.daysToLimit, aiqSrc = s.projections._aiq.growthSource, want = _perfRunway(s).days;
  chk(s.projections.growthSource === 'plumb' && s.projections.daysToLimit === want, 'measured runway applied: ' + s.projections.growthSource + ' ' + s.projections.daysToLimit + ' want ' + want);
  _applyPerfRunway(state.systems);
  chk(s.projections._aiq.daysToLimit === aiq && s.projections._aiq.growthSource === aiqSrc, 'Active IQ figure kept once, not overwritten by a second pass');
  const snap = getSystemPerf(s).snapshot, old = snap.generatedAt, oldp = snap.payload && snap.payload.generated_at;
  snap.generatedAt = '2020-01-01T00:00:00Z'; if (snap.payload) snap.payload.generated_at = '2020-01-01T00:00:00Z';
  _applyPerfRunway(state.systems);
  chk(s.projections.growthSource === aiqSrc && s.projections.daysToLimit === aiq && !s.projections.perfRunway, 'a stale snapshot puts the Active IQ figure back');
  chk(_perfHealthFactor(s) === null, 'no health factor from a stale snapshot');
  snap.generatedAt = old; if (snap.payload) snap.payload.generated_at = oldp;
  _applyPerfRunway(state.systems);
  const none = state.systems.filter(x => !getSystemPerf(x) && x.projections);
  chk(none.length > 0 && none.every(x => !x.projections.perfRunway && x.projections.growthSource !== 'plumb'), 'systems without a snapshot are untouched');
  const sc1 = computeAccountHealthScore([s]);
  const keep = state.perf.snapshots; state.perf.snapshots = [];
  const sc0 = computeAccountHealthScore([s]); state.perf.snapshots = keep;
  chk(typeof sc1 === 'number' && typeof sc0 === 'number', 'health scores compute');
  const hf = _perfHealthFactor(s); chk(hf !== null, 'matched fresh system has a health factor');
  const sn = state.perf.snapshots[0], srcs = state.perf.sources, via = sn.via;
  sn.via = 'import'; chk(!getSystemPerf(s) && !getScopePerf(state.systems).entries.length, 'an imported file is not used');
  sn.via = via; state.perf.sources = []; chk(!getSystemPerf(s), 'no source set up: not used');
  state.perf.sources = srcs.map(x => Object.assign({}, x, { enabled: false })); chk(!getSystemPerf(s), 'source switched off: not used');
  state.perf.sources = srcs; chk(!!getSystemPerf(s), 'direct connection: used');
  const cv = _pfCoverage(), c0 = cv[0];
  chk(cv.length === 1 && c0.rows.length > 0 && c0.rows.some(r => r.array), 'coverage lists the customer with its collected systems');
  chk(/collected/.test(_pfCoverageHtml()), 'coverage list renders');
  const keepSrc = state.perf.sources; state.perf.sources = [];
  chk(_pfCoverage().length === 0, 'coverage is empty without a direct source'); state.perf.sources = keepSrc;
  const arr = (getScopePerf(state.systems).entries[0] || {}).array, ser = arr && arr.latency ? _pfSeries(arr, arr.latency.metric_id) : null;
  chk(ser && ser.values.length === 8 && ser.labels.length === 8, 'latency trend series has 8 points');
  const tx = ['B4. x', '', '  Latency over the period, a', _dfTable(['Period', 'Latency, a (ms)'], [['16:35', 1.5], ['16:38', 1.6], ['16:41', 1.7]]), ''].join(String.fromCharCode(10));
  const tb = _dxParse(tx).blocks.find(x => x.t === 'table');
  chk(tb && tb.rows.length === 4 && !!_dxChartFor(tb.rows), 'two-column trend table parses and gets a chart');
  return { out, info: { matched: matched.length, runway: want, aiq, scoreWith: sc1, scoreWithout: sc0, factor: hf } };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(8000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
print(res['info'])
print('problems:', len(res['out']))
for r in res['out']: print(r)
sys.exit(1 if res['out'] else 0)
