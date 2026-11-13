"""Rule (owner, 2026-11-13): an issue is reported only where Active IQ reports it or the system itself shows it. Live cache of this machine, counts only: python tools/dev/onlyreal_check.py
Fails (exit 1) if a system that came from Active IQ carries a risk AutoTAM makes up: ids 501-503, 505, 525; a hardware end-of-availability risk (504) without Active IQ's own date;
or an out-of-support release line (507) whose end of limited support has not passed. The advisories matched by NetApp's published affected-version ranges (510+, and the version-range
bulletins) are not made up: they are a documented NetApp rule applied to the installed release, and they apply to every system, whichever way it was read (owner, 2026-11-14)."""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """() => {
  const bad = {}, n = { systems: 0, r504: 0, r507: 0, r506: 0 }, put = k => bad[k] = (bad[k] || 0) + 1;
  state.systems.forEach(s => {
    if (s._demo || s._source === 'direct') return; n.systems++;
    (s.risks || []).forEach(r => {
      if ([501, 502, 503, 505, 525].includes(r.id)) put('made-up risk ' + r.id);
      if (r.id === 504) { n.r504++; const e = Date.parse(s.hwEndOfAvailability || ''); if (isNaN(e) || e > Date.now()) put('504 without a passed Active IQ date'); }
      if (r.id === 507) { n.r507++; if (!_ontapLimitedEnded(s, s.ontapVersion || s.osVersion)) put('507 but limited support has not ended'); }
      if (r.id === 506) n.r506++;
    });
  });
  return { n, bad };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 100', timeout=240000); pg.wait_for_timeout(25000)
        r = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
print(json.dumps(r)); print('FAIL' if r['bad'] else 'OK'); sys.exit(1 if r['bad'] else 0)
