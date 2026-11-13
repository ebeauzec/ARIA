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
       'shelves': [shelf(0, [{'p': '0a', 'pm': 'A', 's': '0d', 'sm': 'B', 'n': 24}], bays={'total': 60, 'empty': 36}, slots=list(range(24))),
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

def lport(n):
    return {'n': n, 'slot': '0', 'st': '', 'gbps': 0, 'plug': '', 'cable': '', 'proto': 'FIBRE_CHANNEL'}


LONG = {'ports': [],
        'shelves': [shelf(10, [{'p': 'FC_Switch_A_2:8', 'pm': 'A', 's': 'FC_switch_A_1:9', 'sm': 'B', 'n': 12}, {'p': 'FC_Switch_A_2:9', 'pm': 'A', 's': 'FC_switch_A_1:8', 'sm': 'B', 'n': 12}], dev='FC_Switch_A_2.10'),
                    shelf(11, [{'p': 'FC_Switch_A_2:8', 'pm': 'A', 's': 'FC_switch_A_1:9', 'sm': 'B', 'n': 24}], dev='A_very_long_shelf_name_from_the_cluster_2.11')]}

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
        pg.evaluate("([g, bad, asup, lg]) => { const s = state.systems.filter(x => _platformFamily(x) === 'ontap'); s[0].cabling = g; s[1].cabling = bad; s[Math.min(2, s.length - 1)].cabling = asup; s[3].cabling = lg; const rk = (n, d, sev, id) => ({ id, description: n, riskDetail: d, severity: sev, guidance: [{ url: '', displayName: 'SAS and ACP Cabling Guide' }] }); s[1].risks = (s[1].risks || []).concat([rk('All Shelves in a stack are on the same SAS Path', 'The following adapter(s) have shelves connected via the same SAS path; 0a and 0d.', 'medium', 90001), rk('All cluster ports on a node are plugged into a single switch', 'All cluster network ports are plugged into a single cluster switch.', 'medium', 90002)]); s[1].switches = [{ type: 'Cluster Interconnect', deviceName: 'cluster-sw-1', model: 'Nexus', sourcePort: 'e0a', connectedPort: 'Ethernet1/1', portState: 'up', portSpeed: '100G', status: 'Optimal' }, { type: 'Cluster Interconnect', deviceName: 'cluster-sw-1', model: 'Nexus', sourcePort: 'e0b', connectedPort: 'Ethernet1/2', portState: 'up', portSpeed: '100G', status: 'Optimal' }]; s[Math.min(2, s.length - 1)].risks = (s[Math.min(2, s.length - 1)].risks || []).concat([rk('Mixed Path System', 'Shelf adapter e10b has the following hard drives attached with single paths: e10b.10.3.0', 'medium', 90003)]); window.__cabSerials = [String(s[0].serialNumber), String(s[1].serialNumber), String(s[Math.min(2, s.length - 1)].serialNumber), String(s[3].serialNumber)]; }", [GOOD, BAD, ASUP, LONG])
        pg.evaluate("() => { window.alert = () => {}; const sel = document.getElementById('planTargetSelect'); if (sel) { const o = [...sel.options].find(x => x.value === 'ALL') || sel.options[0]; if (o) sel.value = o.value; } try { generateActionPlan(); } catch (e) { window.__genErr = String(e); } }")
        pg.wait_for_timeout(6000)
        print('generate error:', pg.evaluate('() => window.__genErr || null'))
        print('tab button:', pg.evaluate("() => !!document.querySelector('[data-tab-index=\"32\"]')"))
        pg.evaluate("() => { switchTab('plan'); const h = document.getElementById('planTabsHeader'); if (h) h.style.display = ''; switchPlanTab(32); }")
        pg.wait_for_timeout(500)
        for i, nm in enumerate(('good', 'bad', 'asup', 'long')):
            pg.evaluate("(i) => { const sel = document.querySelector('#cabSystem'); sel.value = window.__cabSerials[i]; sel.dispatchEvent(new Event('change')); }", i)
            pg.wait_for_timeout(400)
            txt = pg.evaluate("() => document.querySelector('.plan-section[data-section-index=\"32\"]').innerText")
            open(os.path.join(out, nm + '.txt'), 'w', encoding='utf-8').write(txt)
            el = pg.query_selector('.plan-section[data-section-index="32"]')
            el.screenshot(path=os.path.join(out, nm + '.png'))
            print('==', nm, '\n', txt[:900])
            if nm == 'good' and 'reports no cabling or connectivity issue' not in txt: fail.append('healthy system flagged')
            if nm == 'asup' and ('Active IQ flags' not in txt or 'Network neighbours' not in txt): fail.append('asup view incomplete')
            if nm == 'bad' and ('Active IQ flags 2' not in txt or 'second cluster switch' not in txt and 'Node ports and the switch ports' not in txt): fail.append('faulty system not flagged by Active IQ risks')
            if nm == 'bad' and 'What the cabling data shows on its own' in txt and 'not findings' not in txt: fail.append('observations not kept apart')
        thru = pg.evaluate("() => { const r = enrichSystemTelemetry(Object.assign({}, state.systems.find(x => _platformFamily(x) === 'ontap'), { cabling: { ports: [{ n: '0a' }], shelves: [] } })); return !!(r && r.cabling); }")
        print('cabling survives enrichSystemTelemetry:', thru)
        if not thru: fail.append('cabling dropped by enrichSystemTelemetry')
        md = pg.evaluate("() => compileCablingWordMd(state.systems.filter(x => x.cabling), 'Customer_Test')")
        guard = pg.evaluate("() => _cabConsistency(state.systems.filter(x => x.cabling))")
        print('representation guard:', guard)
        if guard: fail.append('representation guard: ' + str(guard))
        open(os.path.join(out, 'word.md'), 'w', encoding='utf-8').write(md)
        print('word md chars:', len(md))
        for need in ('What To Fix First', 'Stacks that contain the affected shelves', 'Cluster and switch connections', 'Issue reported by Active IQ'):
            if need not in md: fail.append('word document lacks ' + need)
        sp = pg.evaluate("() => { const s = deckSpec('cabling', state.systems.filter(x => x.cabling), 'Customer_Test'); return { n: s.slides.length, lint: deckLint(s), titles: s.slides.map(x => x.title) }; }")
        print('deck:', sp)
        if sp['n'] < 3 or sp['lint']: fail.append('cabling deck: ' + str(sp))
        sz = pg.evaluate("async () => { const b = await deckBlob(deckSpec('cabling', state.systems.filter(x => x.cabling), 'Customer_Test')); return b.size; }")
        print('pptx bytes:', sz)
        if not sz or sz < 20000: fail.append('deck did not render')
        print('dbg:', pg.evaluate("() => ({ body: !!document.getElementById('generatedPlanBody'), sec: !!document.querySelector('#generatedPlanBody .plan-section[data-section-index=\\\"32\\\"]'), fn: typeof downloadPlanSectionWord })"))
        pg.evaluate("() => { window.__dlFmtOverride = 'docx'; window.__trace = []; const o = window._dlBlob; window._dlBlob = function(n, b) { window.__trace.push(n + ':' + b.size); return o.apply(this, arguments); }; }")
        pg.on('console', lambda m: print('console:', m.text[:200]) if m.type in ('error', 'warning') else None)
        pg.on('pageerror', lambda e: print('pageerror:', str(e)[:200]))
        pg.evaluate("() => downloadPlanSectionWord('32')")
        tr = pg.evaluate('() => window.__trace')
        print('word download:', tr)
        if not tr or not tr[0].endswith('.docx:' + tr[0].split(':')[-1]) or int(tr[0].split(':')[-1]) < 10000: fail.append('word download missing')
        jobs = pg.evaluate("() => ({ cat: _DELIVERABLE_CATEGORIES.RISK, decks: _DECK_DOWNLOADS })")
        print('download all:', jobs)
        if 'CABLING_SHELVES' not in jobs['cat'] or 'cabling' not in jobs['decks']: fail.append('not in download all')
        b.close()
finally:
    devlib.stop_server()
print('FAIL: ' + '; '.join(fail) if fail else 'OK')
sys.exit(1 if fail else 0)
