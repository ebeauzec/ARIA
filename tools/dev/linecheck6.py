"""Upgrade fixes on one release line get the common-release wording: the highest release on the line is the one that fixes everything. Exit 1 on any problem."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = r"""async () => {
  const out = [], chk = (c, m) => { if (!c) out.push({ unit: m }); };
  const mk = f => ({ fix: f, findings: [], systems: [], count: 1 });
  const gs = [mk('Upgrade ONTAP to at least 9.12.1P20'), mk('Upgrade ONTAP to at least 9.12.1P17'), mk('Upgrade ONTAP to at least 9.10.1P20'), mk('Upgrade ONTAP to at least 9.9.1P16'), mk('Upgrade SANtricity to at least 11.80')];
  _dfMarkCommonRelease(gs);
  chk(/common release for all ONTAP 9\.12\.1 systems/.test(gs[0].fix) && /9\.12\.1P20 is the common release/.test(gs[0].commonNote), 'top of the line is the common release: ' + gs[0].fix);
  chk(/or 9\.12\.1P20, the common release/.test(gs[1].fix) && /9\.12\.1P17 fixes the issues listed here/.test(gs[1].commonNote), 'lower release points to it: ' + gs[1].fix);
  chk(gs[2].fix === 'Upgrade ONTAP to at least 9.10.1P20' && !gs[2].commonNote && !gs[3].commonNote && !gs[4].commonNote, 'a line with one release is left alone');
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(5000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
print('problems:', len(res))
for r in res: print(r)
sys.exit(1 if res else 0)
