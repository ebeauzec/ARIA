"""Live cache of this machine: runs the engine audit (_dfEngineAudit) and the fleet decision (_fleetDecision) over every system. Prints counts and the first violations; systems by number.
    python tools/dev/audit_fleet.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """async () => { await _ensureDataPlaybooks(); const bad = _dfEngineAudit(state.systems); const fd = _fleetDecision(state.systems);
  const by = {}; bad.forEach(b => { by[b.rule] = (by[b.rule] || 0) + 1; });
  const pb = _pbBestUpgrade(state.systems), ln = new Map(); pb.forEach(k => { const x = /^(\S+) upgrade to (\S+)/.exec(k), v = x && _dfVerParse(x[2]); if (!v) return; const l = x[1] + ' ' + v.n.slice(0, v.major === 9 ? 3 : 2).join('.'); if (!ln.has(l)) ln.set(l, new Set()); ln.get(l).add(k); });
  const split = [...ln.entries()].filter(([l, ks]) => ks.size > 1).map(([l, ks]) => l + ': ' + [...ks].join(' | '));
  return { split, n: state.systems.length, bad: bad.length, by, sample: bad.slice(0, 8).map(b => b.rule + ': ' + b.detail), fleet: fd && { count: fd.count, common: fd.common.text, perLine: fd.perLine.map(v => v.text) } }; }"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=420000); pg.wait_for_timeout(25000)
        res = pg.evaluate(JS); print('page errors:', errs[:3]); b.close()
finally:
    devlib.stop_server()
print(res)
sys.exit(1 if res['bad'] else 0)
