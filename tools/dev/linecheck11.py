"""Live cache of this machine: systems whose findings name MORE THAN ONE upgrade target in their procedure steps (one upgrade moves a system once: the steps of its findings must name one release),
and systems whose resolution lines name more than one 'at least' release.
    python tools/dev/linecheck11.py      (prints counts and the first examples; nothing is written; systems are printed as numbers)"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'linecheck11.js'), encoding='utf-8').read()
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); _errs = []; pg.on('pageerror', lambda e: _errs.append(str(e))); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=420000); pg.wait_for_timeout(25000)
        res = pg.evaluate(JS); print('page errors:', _errs[:3]); b.close()
finally:
    devlib.stop_server()
print('ONTAP systems:', res['n'], '| leaving an unsupported line:', res['left'], '| upgrade findings:', res['upFindings'], 'in', res['groups'], 'groups | systems with several step targets:', len(res['stepMulti']), '| several resolution targets:', len(res['resMulti']), '| E-Series/StorageGRID systems with several versions named:', len(res['otherMulti']), 'of', res['other'])
for k in ('stepMulti', 'resMulti', 'otherMulti'):
    for o in res[k][:8]: print(k, o)
sys.exit(1 if res['stepMulti'] else 0)
