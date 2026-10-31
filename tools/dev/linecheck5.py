"""A BIOS or BMC firmware fix ("..._SERVICE_IMAGE_18.10.zip") must never become the ONTAP upgrade target ("ONTAP 18.10").
Builds an ONTAP system on 9.12.1P11 (model A900) and a finding whose advisory lists an ONTAP fix and a BIOS fix for that model; the target must be the ONTAP release,
and with only the BIOS fix listed there must be no upgrade target at all. Exit 1 on any problem."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = r"""async () => {
  const out = [], chk = (c, m) => { if (!c) out.push({ unit: m }); };
  const s0 = state.systems.find(s => _platformFamily(s) === 'ontap');
  const mk = (fixes) => {
    const id = 'ntap-20990101-0001';
    ADVISORY_RES[id] = { id, fixes, affected: fixes.map(f => f.product), unaffected: [] };
    _advResVersion++;
    const s = JSON.parse(JSON.stringify(s0)); s.ontapVersion = '9.12.1P11'; s.osVersion = '9.12.1P11'; s.model = 'AFF A900'; s.platform = 'AFF A900';
    s.risks = [{ id: 1, severity: 'critical', category: 'Security', advisoryId: id, description: 'test', recommendation: 'Update.' }];
    return { s, r: s.risks[0] };
  };
  const bios = { product: 'FAS/AFF BIOS - A900/9500', versions: ['308-04181_A0_SERVICE_IMAGE_18.10.zip'], links: [], wontfix: false };
  const ont = { product: 'ONTAP 9', versions: ['9.12.1P20', '9.16.1P12'], links: [], wontfix: false };
  let t = mk([ont, bios]); let res = riskResolution(t.s, t.r);
  chk(/9\.12\.1P20/.test(res.minVersion || ''), 'ONTAP fix is the target with a BIOS fix beside it (' + res.minVersion + ')');
  chk(!/18\.10/.test(JSON.stringify(res)), 'no 18.10 anywhere in the resolution');
  t = mk([bios]); res = riskResolution(t.s, t.r);
  chk(!/18\.10/.test(JSON.stringify(res)), 'a BIOS-only advisory gives no ONTAP target (' + res.minVersion + ')');
  // Active IQ's own fixed-version list on a firmware finding (a BMC image) is not an ONTAP release either
  { const t2 = mk([]); t2.r.advisoryId = ''; t2.r.fixedVersions = [{ displayName: '13.12' }, { displayName: '9.14.1P8' }];
    res = riskResolution(t2.s, t2.r); chk(!/13\.12/.test(JSON.stringify(res)), 'a BMC version in the risk fixed list is ignored (' + res.minVersion + ')'); }
  // another product with an ONTAP-like release (the Storage Replication Adapter 9.7) is not an ONTAP fix
  t = mk([{ product: 'Storage Replication Adapter for Clustered Data ONTAP', versions: ['9.7'], links: [], wontfix: false }]); res = riskResolution(t.s, t.r);
  chk(!/ONTAP 9\.7/.test(res.minVersion || ''), 'a Storage Replication Adapter release is not an ONTAP target (' + res.minVersion + ')');
  chk(_dfSwRelease('ontap', '9.8P8') && _dfSwRelease('ontap', 'ONTAP 9.16.1P12HF1') && !_dfSwRelease('ontap', '18.10') && !_dfSwRelease('ontap', '11.70.3') && !_dfSwRelease('ontap', '1.2'), 'ONTAP release shapes');
  chk(_dfSwRelease('eseries', '11.90R2') && !_dfSwRelease('eseries', '9.16.1') && _dfSwRelease('storagegrid', '11.9.0.5') && !_dfSwRelease('storagegrid', '9.16.1'), 'SANtricity and StorageGRID release shapes');
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(8000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
print('problems:', len(res))
for r in res:
    print(r)
sys.exit(1 if res else 0)
