"""Render the Cabling & Shelves deck from synthetic cabling data and export the slides to PNG (PowerPoint on Windows).
    python tools/dev/cabdeck.py "<part of a customer name>" <out dir>
The fixtures are the ones of cablingcheck.py (synthetic: a healthy stack, a stack with a single-path shelf, a measured chain with errors) plus a MetroCluster example."""
import base64, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan
from playwright.sync_api import sync_playwright

src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cablingcheck.py'), encoding='utf-8').read()
head = src[src.index('def mods('):src.index('pid = devlib.start_server()')]
ns = {}
exec(head, ns)
cust, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
MCC = {'links': [{'adapter': 'cxgb3_0', 'type': 'iwarp_rdma', 'partner': 'dr', 'state': 'up', 'addr': ['192.0.2.5'], 'mirror': True, 'mirrorState': 'enabled'},
                 {'adapter': 'cxgb3_1', 'type': 'iwarp_rdma', 'partner': 'dr', 'state': 'down', 'addr': ['192.0.2.6'], 'mirror': False, 'mirrorState': 'disabled'}], 'pairs': []}
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000); pg.wait_for_timeout(15000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        r = pg.evaluate(docscan.SETUP, cust); print(r)
        pg.evaluate("n => { window.__custName = n; }", r['name'])
        pg.evaluate("([g, bad, asup, mcc]) => { const s = state.systems.filter(x => x.customerName === window.__custName && _platformFamily(x) === 'ontap'); s[0].cabling = g; s[1].cabling = bad; if (s[2]) s[2].cabling = asup; if (s[3]) s[3].cabling = { source: 'ontap', mcc }; }",
                    [ns['GOOD'], ns['BAD'], ns['ASUP'], MCC])
        pg.evaluate("""() => { const s = state.systems.filter(x => x.customerName === window.__custName && _platformFamily(x) === 'ontap');
          const rk = (n, d, sev, id) => ({ id, description: n, riskDetail: d, severity: sev, guidance: [{ url: '', displayName: 'SAS and ACP Cabling Guide' }] });
          s[1].risks = (s[1].risks || []).concat([rk('All Shelves in a stack are on the same SAS Path', 'The following adapter(s) have shelves connected via the same SAS path; 0a and 0d.', 'medium', 90001), rk('All cluster ports on a node are plugged into a single switch', 'All cluster network ports are plugged into a single cluster switch.', 'medium', 90002)]);
          s[1].switches = [{ type: 'Cluster Interconnect', deviceName: 'cluster-sw-1', model: 'Nexus', sourcePort: 'e0a', connectedPort: 'Ethernet1/1', portState: 'up', portSpeed: '100G', status: 'Optimal' }, { type: 'Cluster Interconnect', deviceName: 'cluster-sw-1', model: 'Nexus', sourcePort: 'e0b', connectedPort: 'Ethernet1/2', portState: 'up', portSpeed: '100G', status: 'Optimal' }];
          if (s[2]) s[2].risks = (s[2].risks || []).concat([rk('Mixed Path System', 'Shelf adapter e10b has drives attached with single paths.', 'medium', 90003)]); }""")
        res = pg.evaluate("""async () => { const sc = { systems: state.systems.filter(s => s.customerName === window.__custName), title: 'Customer_' + window.__custName };
          const spec = deckSpec('cabling', sc.systems, sc.title), problems = deckLint(spec), blob = await deckBlob(spec);
          const b64 = await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(String(fr.result).split(',')[1]); fr.readAsDataURL(blob); });
          return { slides: spec.slides.map(s => s.type + ': ' + s.title), problems, b64 }; }""")
        print(res['slides'], res['problems'])
        open(os.path.join(out, 'cabling.pptx'), 'wb').write(base64.b64decode(res['b64']))
        b.close()
finally:
    devlib.stop_server()
if os.name == 'nt':
    ps = os.path.join(out, 'export.ps1')
    open(ps, 'w').write("$o=New-Object -ComObject PowerPoint.Application; $pr=$o.Presentations.Open('%s',$true,$false,$false); $pr.Export('%s','PNG',1600,900); $pr.Close(); $o.Quit()" % (os.path.abspath(os.path.join(out, 'cabling.pptx')), os.path.abspath(out)))
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ps])
