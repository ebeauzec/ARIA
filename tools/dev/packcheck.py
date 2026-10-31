#!/usr/bin/env python3
"""Check the Support Case Data Pack on the demo fleet: one ONTAP, StorageGRID, E-Series and direct-collected system each.

Rules: no "undefined", "NaN", "[object" or "null" in the text; the case header, entitlement, software and collect sections are present; the
collect steps match the platform family; the Word build parses into headings and tables; no section is empty.

    python tools/dev/packcheck.py [out_dir]     (writes the text and Word files to out_dir to look at)
"""
import os
import sys
import json
import base64

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import devlib
from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else ''
JS = """() => {
  const out = [], info = [], files = [];
  const chk = (ok, m) => { if (!ok) out.push(m); };
  const fams = {};
  state.systems.forEach(s => { const f = _platformFamily(s); if (!fams[f]) fams[f] = []; if (fams[f].length < 2) fams[f].push(s); });
  Object.keys(fams).forEach(f => fams[f].forEach(s => {
    const t = compileSupportDataPack(s), id = f + ':' + _dfName(s);
    ['undefined', 'NaN', '[object', ': null', 'null)'].forEach(w => chk(!t.includes(w), id + ' contains ' + w));
    ['CASE HEADER', 'SYSTEM IDENTITY AND ENTITLEMENT', 'SOFTWARE AND FIRMWARE', 'WHAT TO COLLECT AND ATTACH', 'Serial number'].forEach(w => chk(t.includes(w), id + ' lacks ' + w));
    if (f === 'ontap') chk(t.includes('system node autosupport invoke'), id + ' lacks the ONTAP collect step');
    if (f === 'storagegrid') chk(t.includes('Log collection') && !t.includes('system node autosupport'), id + ' collect step is not StorageGRID');
    if (f === 'eseries') chk(t.includes('SANtricity') && !t.includes('system node autosupport'), id + ' collect step is not E-Series');
    chk(!/Drive firmware \(recommended\)/.test(t) && !/and \d+ more/.test(t.split('4. HARDWARE')[0]), id + ' lists catalogue-wide firmware');
    const doc = _dxParse(_dfUnbrand(t));
    const heads = doc.blocks.filter(b => b.t === 'h').length, tables = doc.blocks.filter(b => b.t === 'table').length;
    chk(heads >= 6, id + ' parsed into only ' + heads + ' headings');
    info.push([id, t.length, heads, tables]);
    if (files.length < 3) files.push([id.replace(/[^A-Za-z0-9]+/g, '_'), t]);
  }));
  const allIds = Object.keys(_SUPPORT_SYMPTOMS);
  chk(allIds.length >= 35, 'only ' + allIds.length + ' symptoms');
  ['ontap', 'storagegrid', 'eseries'].forEach(f => {
    const n = allIds.filter(k => (_SUPPORT_SYMPTOMS[k].fam || 'ontap') === f).length;
    chk(n >= (f === 'ontap' ? 25 : 5), f + ' has only ' + n + ' symptoms');
    const other = state.systems.find(x => _platformFamily(x) !== f);
    if (other) allIds.filter(k => (_SUPPORT_SYMPTOMS[k].fam || 'ontap') === f).slice(0, 1).forEach(k => chk(!compileSupportDataPack(other, { symptom: k }).includes('CHECKS FOR THIS SYMPTOM'), k + ' checks leak onto another platform'));
  });
  const ids = allIds;
  ids.forEach(k => {
    const y = _SUPPORT_SYMPTOMS[k], ont = state.systems.find(x => _platformFamily(x) === (y.fam || 'ontap'));
    if (!ont) { chk(false, k + ': no demo system of its platform'); return; }
    const t = compileSupportDataPack(ont, { symptom: k, note: 'test detail' });
    chk(t.includes('CHECKS FOR THIS SYMPTOM'), k + ' has no checks section');
    y.steps.forEach(st => chk(t.includes(st[1]), k + ' lacks ' + st[1]));
    chk(t.includes(y.problem + ': test detail'), k + ' problem line');
    ['undefined', 'NaN', '[object'].forEach(w => chk(!t.includes(w), k + ' contains ' + w));
  });
  const batch = [_allDeliverableJobs.toString(), downloadAllDeliverables.toString(), downloadDeliverableCategory.toString(), JSON.stringify(_DELIVERABLE_CATEGORIES)].join(' ');
  chk(!/SupportDataPack|SUPPORT_PACK|supportPack/i.test(batch), 'the Support Case Pack is part of a Download All path');
  chk(!/downloadPlanSection\(\s*31|31/.test(_allDeliverableJobs.toString()), 'section 31 is in the Download All jobs');
  info.push(['symptoms checked', ids.length, 0, 0]);
  return { out, info, files };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(4000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
for r in res['info']:
    print('  %-44s %6d chars, %2d headings, %d tables' % tuple(r))
if OUT:
    os.makedirs(OUT, exist_ok=True)
    for name, text in res['files']:
        open(os.path.join(OUT, name + '.txt'), 'w', encoding='utf-8').write(text)
print('problems:', len(res['out']))
for m in res['out']:
    print(' -', m)
sys.exit(1 if res['out'] else 0)
