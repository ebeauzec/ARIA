"""For systems whose fix target is on another line: do the driving findings' advisories list a release on the system's own line?  python tools/dev/linecheck2.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """() => {
  const line = v => { const m = String(v || '').match(/(9\.\d+)\.\d+/); return m ? m[1] : ''; };
  const out = [];
  state.systems.filter(s => _platformFamily(s) === 'ontap').forEach(s => {
    const cur = line(s.ontapVersion || s.osVersion), ft = _sysFixTarget(s); if (!cur || !ft || line(ft.vtext) === cur) return;
    ft.drivers.forEach(r => {
      const b = _rrBase(s, r), a = b.advisoryId || _advIdOf(r) || _advIdFromCve(_rrCveOf(r)), rec = a && ADVISORY_RES[a];
      const vs = []; (rec && rec.fixes || []).forEach(f => { if (_advClass(f.product) === 'ontap') (f.versions || []).forEach(v => vs.push(v)); });
      const same = vs.filter(v => line(v) === cur);
      out.push({ sys: s.systemName, cur: s.ontapVersion, target: ft.vtext, adv: a || '', minVersion: b.minVersion, sameLine: same, all: vs.slice(0, 8), desc: String(r.description || '').slice(0, 70), rec: String(r.recommendation || '').slice(0, 90) });
    });
  });
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(15000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
bad = [r for r in res if r['sameLine']]
print('driver findings', len(res), 'with a same-line fix listed:', len(bad))
for r in bad[:12]: print(r)
print('--- sample without')
for r in [r for r in res if not r['sameLine']][:8]: print(r)
