"""Live cache of this machine: how many risks ARIA itself adds (ids 501-507, 525) and on what evidence. Counts only. python tools/dev/localrisk_probe.py"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """() => {
  const c = {}, add = (k, v) => { c[k] = (c[k] || 0) + (v == null ? 1 : v); };
  const ex = {};
  state.systems.forEach(s => {
    add('systems');
    (s.risks || []).filter(r => [501,502,503,504,505,506,507,525].includes(r.id)).forEach(r => {
      add('id' + r.id);
      if (r.id === 504) { const real = !isNaN(Date.parse(s.hwEndOfAvailability || '')) && Date.parse(s.hwEndOfAvailability) <= Date.now(); add(real ? '504_from_aiq_date' : '504_from_name_match'); if (!real) (ex.e504 = ex.e504 || new Set()).add((s.platform || s.model) + ' | aiqEOA=' + (s.hwEndOfAvailability || 'none')); }
      if (r.id === 525) { const p = (s.protocols || []); add(p.length ? ((p.join(',').match(/cifs|smb/i)) ? '525_cifs' : '525_nfs_only_or_other') : '525_protocols_unknown'); }
      if (r.id === 505) (ex.e505 = ex.e505 || new Set()).add((s.switches || []).map(w => w.name || w.model).join('/').slice(0, 60));
      if (r.id === 501) add('501_live=' + (s.isLive !== false));
    });
  });
  Object.keys(ex).forEach(k => ex[k] = [...ex[k]].slice(0, 12));
  return { c, ex };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 100', timeout=240000); pg.wait_for_timeout(25000)
        print(json.dumps(pg.evaluate(JS), indent=1)); b.close()
finally:
    devlib.stop_server()
