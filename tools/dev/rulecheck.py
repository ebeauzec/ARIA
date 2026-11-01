#!/usr/bin/env python3
"""A firmware rule that names "*" as its platform applies to every model; a rule with named models still does not.

    python tools/dev/rulecheck.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import devlib
from playwright.sync_api import sync_playwright

JS = """() => {
  const out = [], chk = (c, m) => { if (!c) out.push(m); };
  const mk = (model, type, ver) => ({ model, platform: model, systemFirmware: [{ type, currentVersion: ver }] });
  const ids = s => _fwKnownIssues(s).map(r => r.id);
  ['AFF A900', 'FAS2750', 'AFF A250', 'AFF A400', 'ASA C30'].forEach(m => chk(ids(mk(m, 'BMC', '13.11P1')).includes('CFBMC-7504'), 'CFBMC-7504 missing on ' + m + ' at 13.11P1'));
  chk(!ids(mk('AFF A900', 'BMC', '13.12')).includes('CFBMC-7504'), 'CFBMC-7504 on 13.12');
  chk(!ids(mk('AFF A900', 'BMC', '13.11')).includes('CFBMC-7504'), 'CFBMC-7504 on 13.11');
  chk(!ids(mk('AFF A900', 'SP', '13.11P1')).includes('CFBMC-7504'), 'CFBMC-7504 on an SP');
  chk(!ids(mk('AFF A900', 'BMC', '13.11P1')).includes('CFBMC-6022') && ids(mk('AFF A400', 'BMC', '13.11P1')).includes('CFBMC-6022'), 'a rule with named models changed behaviour');
  const pid = (a, b) => _upgradePathIssues(a, b).map(r => r.id);
  const hit = (a, b) => pid(a, b).includes('CONTAP-697831');
  ['9.15.1P16', '9.15.1P19', '9.16.1P9', '9.16.1P13', '9.17.1P2', '9.17.1P8', '9.18.1RC1', '9.18.1', '9.18.1P3', '9.19.1RC1'].forEach(t => chk(hit('9.14.1P5', t), 'CONTAP-697831 missing for a target of ' + t));
  ['9.15.1P15', '9.15.1P20', '9.16.1P8', '9.16.1P14', '9.17.1P1', '9.17.1P9', '9.18.1P4', '9.19.1', '9.19.1P1', '9.14.1P5'].forEach(t => chk(!hit('9.13.1P5', t), 'CONTAP-697831 on a target of ' + t));
  chk(pid('9.16.1P1', '9.19.1').includes('CONTAP-799924') && !hit('9.16.1P1', '9.19.1'), 'the from/to-line rule changed behaviour');
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5 && typeof RESOLUTION_RULES !== "undefined" && RESOLUTION_RULES.firmwareKnownIssues', timeout=120000)
        res = pg.evaluate(JS)
        b.close()
finally:
    devlib.stop_server()
print('problems:', len(res))
for m in res:
    print(' -', m)
sys.exit(1 if res else 0)
