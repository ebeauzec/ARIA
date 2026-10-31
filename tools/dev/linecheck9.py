"""Live cache: the systems whose plan target is on another release line than the one installed and the plan does not say so (crossLine), grouped by installed release shape and line.
    python tools/dev/linecheck9.py      (counts only, no names)"""
import json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """async () => {
  const line = v => { const m = String(v || '').match(/(9\.\d+)\.\d+/); return m ? m[1] : ''; };
  const out = [];
  state.systems.filter(s => _platformFamily(s) === 'ontap').forEach(s => {
    const cur = s.ontapVersion || s.osVersion, u = s.upgrades || {}, t = u.targetVersion;
    if (!cur || !t || t === 'Up to Date' || line(cur) === line(t)) return;
    out.push({ cur, t, cross: !!u.crossLine, parsed: !!_dfVerParse(cur), src: u.source || '', fix: (() => { try { const x = _sysFixTarget(s); return x ? x.vtext : ''; } catch (e) { return 'err'; } })(), rec: s.recommendedOSVersion, why: u.crossLineReason || u.reason || '' });
  });
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=180000); pg.wait_for_timeout(25000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
c = collections.Counter((r['cur'].split('P')[0].split('RC')[0] if r['parsed'] else 'UNPARSED ' + r['cur'], r['cross'], r['t'].split('P')[0]) for r in res)
print(len(res))
for k, n in c.most_common(25): print(n, k)
print([ (r['cur'], r['t'], r['src'], r['fix'], r['why']) for r in res[:3]])
