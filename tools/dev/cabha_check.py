"""HA-partner cabling OBSERVATION rules check (observations are never findings: Active IQ flags decide, see tests/test_cabling_representation.py): python tools/dev/cabha_check.py
Runs _cabAnalyse on synthetic HA pairs in the demo page and checks NetApp's SAS cabling rules are applied across the pair:
  multipath HA (each node on both modules)            -> no issue
  node on A only, partner on B only, internal storage -> info (documented single-path HA exception)
  node on A only, partner on B only, no internal      -> medium (not multipath HA), not counted as a single-path shelf
  node on A only, partner on A only                   -> high single path
  node on A only, partner data missing                -> medium (cannot confirm)
  single node, A only                                 -> high single path
Exit 1 on any mismatch."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright

JS = """() => {
  const P = (pm, sm) => ({ p: '0a', pm, s: sm ? '0d' : '', sm: sm || '', n: 24 });
  const sh = (paths, internal) => ({ id: '1', dev: '0a.1', internal: !!internal, model: 'DS224-12', mods: { A: { ext: 4, conn: 2 }, B: { ext: 4, conn: 2 } }, drives: 24, noSecondary: 0, bad: [], spares: 0, slots: [], bays: { total: 24, empty: 0 }, paths });
  const node = (name, paths, internalShelf, ha) => ({ serialNumber: name, hostName: name, systemName: name, customerName: 'T', clusterName: 'C', haConfigured: ha !== false,
    haPartner: ha === false ? null : { hostName: name === 'n1' ? 'n2' : 'n1' }, cabling: { ports: [{ n: '0a', st: 'UP' }], shelves: [sh(paths)].concat(internalShelf ? [Object.assign(sh([]), { id: '0', internal: true })] : []) } });
  const run = (a, b) => { const sys = b ? [a, b] : [a]; const an = _cabAnalyse(a, b ? _cabPartner(a, sys) : null, sys.length); const f = _cabFleet(sys)[0]; return { sev: an.obs.map(i => i.sev), single: an.obs.filter(i => i.kind === 'single').length, text: an.obs.map(i => i.text.slice(0, 60)) }; };
  const both = [P('A', 'B')], aOnly = [P('A')], bOnly = [P('B')];
  return {
    multipath: run(node('n1', both), node('n2', both)),
    internalHA: run(node('n1', aOnly, true), node('n2', bOnly, true)),
    nonInternalHA: run(node('n1', aOnly), node('n2', bOnly)),
    sameModule: run(node('n1', aOnly), node('n2', aOnly)),
    noPartner: run(node('n1', aOnly)),
    singleNode: run(node('n1', aOnly, false, false)),
  };
}"""
want = {
    'multipath': (lambda r: r['sev'] == [] and r['single'] == 0),
    'internalHA': (lambda r: r['sev'] == ['info'] and r['single'] == 0),
    'nonInternalHA': (lambda r: r['sev'] == ['medium'] and r['single'] == 0),
    'sameModule': (lambda r: r['sev'] == ['high'] and r['single'] == 1),
    'noPartner': (lambda r: r['sev'] == ['medium'] and r['single'] == 1),
    'singleNode': (lambda r: r['sev'] == ['high'] and r['single'] == 1),
}
pid = devlib.start_server()
bad = []
try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000)
        res = pg.evaluate(JS)
        for k, f in want.items():
            ok = f(res[k]); print(('ok   ' if ok else 'FAIL ') + k, res[k]['sev'], res[k]['single'], res[k]['text'])
            if not ok: bad.append(k)
        b.close()
finally:
    devlib.stop_server()
sys.exit(1 if bad else 0)
