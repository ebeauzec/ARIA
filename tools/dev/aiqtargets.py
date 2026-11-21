"""Compare every ONTAP system's plan target with the upgrade versions Active IQ itself lists for that system (the raw capture, field osRecommendation.customUpgradeVersionStates:
each version has a support state, RECOMMENDED or STANDARD). Prints counts and release numbers only; runs on the local cache through a test server (port 8091).

    python tools/dev/aiqtargets.py

Per system: plan target on the system's own line / another line, and whether the target is one Active IQ lists as RECOMMENDED, lists as STANDARD, or does not list at all.
"""
import collections
import json
import os
import sqlite3
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
con = sqlite3.connect('file:' + os.path.join(ROOT, 'aiq_cache.db') + '?mode=ro', uri=True, timeout=60)
AIQ = {}
for sn, z in con.execute("select serial_number, data_z from aiq_raw where is_latest=1 and field in ('cluster.osRecommendation','osRecommendation')"):
    try:
        o = json.loads(zlib.decompress(z))
    except Exception:
        continue
    o = o.get('osRecommendation', o) if isinstance(o, dict) else None
    st = (o or {}).get('customUpgradeVersionStates') or []
    if st:
        AIQ[sn] = {v['version']: v['supportState'] for v in st if v.get('version')}
con.close()

JS = """() => state.systems.filter(s => _platformFamily(s) === 'ontap').map(s => { const u = s.upgrades || {}; const t = u.targetVersion && u.targetVersion !== 'Up to Date' ? u.targetVersion : ''; return { sn: s.serialNumber, name: s.systemName, cur: s.ontapVersion || s.osVersion, target: t, raised: !!(u.raisedToFix || u.raisedToMinimum) }; })"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=180000)
        pg.wait_for_timeout(30000)
        rows = pg.evaluate(JS)
        b.close()
finally:
    devlib.stop_server()


def line(v):
    p = str(v or '').replace('RC', '.').split('P')[0].split('.')
    return '.'.join(p[:2])


res = collections.Counter(); samples = []
for r in rows:
    a = AIQ.get(r['sn'])
    if not a or not r['target']:
        res['no target or no Active IQ list'] += 1
        continue
    t = r['target']
    same = line(t) == line(r['cur'])
    state = a.get(t) or 'not listed'
    res[('same line' if same else 'other line') + ' / ' + state] += 1
    if state == 'not listed' and len(samples) < 12:
        samples.append((r['name'], r['cur'], 'plan', t, 'Active IQ lists', ', '.join(k for k, v in a.items() if v == 'RECOMMENDED')))
print(json.dumps(dict(res), indent=1))
for s in samples:
    print(s)
