"""Cabling section check: python tools/dev/cablingcheck.py <out dir>
Starts the test server (demo data), gives three systems cabling data shaped like Active IQ's (a healthy stack, a stack with a single-path shelf and
a dead module, and a stack with both drive paths on one module), opens Action Planner > Cabling and saves a screenshot per system plus the section text.
Needs Playwright. Exit 1 when the section does not render or flags nothing on the faulty system."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan
from playwright.sync_api import sync_playwright

out = sys.argv[1] if len(sys.argv) > 1 else 'data/dev/cabcheck'
os.makedirs(out, exist_ok=True)


def mods(a_conn=2, b_conn=2):
    return {'A': {'ext': 4, 'conn': a_conn, 'cable': 'COPPER'}, 'B': {'ext': 4, 'conn': b_conn, 'cable': 'COPPER'}}


def shelf(i, paths, mod=None, **kw):
    n = sum(p['n'] for p in paths)
    d = {'bad': [], 'spares': 0, 'slots': list(range(n)), 'bays': {'total': 24, 'empty': 24 - n}, 'id': str(i), 'dev': '0a.%d' % i, 'internal': False, 'model': 'DS224-12', 'iom': 'IOM12', 'mods': mod or mods(), 'drives': n, 'noSecondary': 0, 'paths': paths}
    d.update(kw)
    return d


def port(n, st='UP', proto='SAS'):
    return {'n': n, 'slot': '0', 'st': st, 'gbps': 12, 'plug': 'MiniSAS HD', 'cable': 'COPPER', 'proto': proto}


GOOD = {'ports': [port('0a'), port('0b'), port('0c'), port('0d')],
        'shelves': [shelf(i, [{'p': '0a', 'pm': 'A', 's': '0d', 'sm': 'B', 'n': 24}]) for i in (0, 1, 2)]}
BAD = {'ports': [port('0a'), port('0b'), port('0c', 'DOWN'), port('0d')],
       'shelves': [shelf(0, [{'p': '0a', 'pm': 'A', 's': '0d', 'sm': 'B', 'n': 24}]),
                   shelf(1, [{'p': '0a', 'pm': 'A', 's': '', 'sm': '', 'n': 24}], noSecondary=24),
                   shelf(2, [{'p': '0a', 'pm': 'A', 's': '0d', 'sm': 'B', 'n': 24}], mod=mods(2, 0), bad=[{'slot': 7, 'mode': 'BROKEN'}, {'slot': 12, 'mode': 'MAINTENANCE'}]),
                   shelf(5, [{'p': '0b', 'pm': 'B', 's': '0c', 'sm': 'B', 'n': 12}]),
                   shelf(6, [])]}

def lv(i, shelf, slot, nxt=None):
    return {'level': i, 'shelf': shelf, 'serial': 'SN' + shelf.replace('.', ''), 'product': 'DS224IOM12', 'slot': slot, 'wwn': 'w' + shelf, 'next': nxt}


CAB = {'tech': 'passive-copper', 'len': '2m', 'conn': True, 'err': False}
ASUP = {'source': 'asup', 'ports': [], 'chains': [
    {'channel': '0a', 'state': 'UP', 'phy': [{'phy': 0, 'gbps': 12.0, 'invalid': 0, 'disparity': 0, 'lost': 0, 'reset': 0}], 'levels': [lv(1, '1.0', 'B', CAB), lv(2, '1.1', 'B', None), lv(3, '1.2', 'B')]},
    {'channel': '0b', 'state': 'UP', 'phy': [{'phy': 4, 'gbps': 12.0, 'invalid': 14, 'disparity': 3, 'lost': 0, 'reset': 0}], 'levels': [lv(1, '1.2', 'A', CAB), lv(2, '1.1', 'A', dict(CAB, conn=False))]}],
    'shelfPorts': [{'shelf': '1.0'}], 'neighbors': [{'node': 'node-a', 'port': 'e0a', 'proto': 'cdp', 'device': 'switch-1', 'remote': 'Ethernet1/5', 'ip': '10.0.0.1', 'platform': 'N9K-C9336C'}]}

pid = devlib.start_server()
fail = []
try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(); ctx = b.new_context(viewport={'width': 1300, 'height': 1100})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000); pg.wait_for_timeout(12000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        print(pg.evaluate(docscan.SETUP, 'Harbourview'))
        pg.evaluate("([g, bad, asup]) => { const s = state.systems.filter(x => _platformFamily(x) === 'ontap'); s[0].cabling = g; s[1].cabling = bad; s[Math.min(2, s.length - 1)].cabling = asup; window.__cabSerials = [String(s[0].serialNumber), String(s[1].serialNumber), String(s[Math.min(2, s.length - 1)].serialNumber)]; }", [GOOD, BAD, ASUP])
        pg.evaluate("() => { window.alert = () => {}; const sel = document.getElementById('planTargetSelect'); if (sel) { const o = [...sel.options].find(x => x.value === 'ALL') || sel.options[0]; if (o) sel.value = o.value; } try { generateActionPlan(); } catch (e) { window.__genErr = String(e); } }")
        pg.wait_for_timeout(6000)
        print('generate error:', pg.evaluate('() => window.__genErr || null'))
        print('tab button:', pg.evaluate("() => !!document.querySelector('[data-tab-index=\"32\"]')"))
        pg.evaluate("() => { switchTab('plan'); const h = document.getElementById('planTabsHeader'); if (h) h.style.display = ''; switchPlanTab(32); }")
        pg.wait_for_timeout(500)
        for i, nm in enumerate(('good', 'bad', 'asup')):
            pg.evaluate("(i) => { const sel = document.querySelector('#cabSystem'); sel.value = window.__cabSerials[i]; sel.dispatchEvent(new Event('change')); }", i)
            pg.wait_for_timeout(400)
            txt = pg.evaluate("() => document.querySelector('.plan-section[data-section-index=\"32\"]').innerText")
            open(os.path.join(out, nm + '.txt'), 'w', encoding='utf-8').write(txt)
            el = pg.query_selector('.plan-section[data-section-index="32"]')
            el.screenshot(path=os.path.join(out, nm + '.png'))
            print('==', nm, '\n', txt[:900])
            if nm == 'good' and 'No cabling issue' not in txt: fail.append('healthy system flagged')
            if nm == 'asup' and ('single path' not in txt or 'Network neighbours' not in txt): fail.append('asup view incomplete')
            if nm == 'bad' and 'cabling issue' not in txt: fail.append('faulty system not flagged')
        b.close()
finally:
    devlib.stop_server()
print('FAIL: ' + '; '.join(fail) if fail else 'OK')
sys.exit(1 if fail else 0)
