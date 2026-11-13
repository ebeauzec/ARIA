"""Recount the procedure coverage of the real harvest (what the page does after every load) and print the gaps: python tools/dev/gapcheck.py"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 100', timeout=240000); pg.wait_for_timeout(20000)
        pg.evaluate("async () => { try { await _ensureDataPlaybooks(); } catch (e) {} _gapSig = ''; await reportPlaybookGaps(state.systems); }")
        pg.wait_for_timeout(3000); b.close()
finally:
    devlib.stop_server()
d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'playbook_gaps.json'), encoding='utf-8'))
print(d['updated'], 'coverage', d['pct'], '% | gaps', len(d['gaps']))
for k, g in d['gaps'].items(): print(g['count'], k[:130])
