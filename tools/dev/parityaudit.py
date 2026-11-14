"""Where a dark-site (direct-only) estate falls short of an Active IQ estate, measured in the running page rather than guessed.

    python tools/dev/parityaudit.py [out dir]        (needs Playwright; demo data, mock mode)

Method. Session A is the Active IQ demo estate (the directly read demo systems switched off). Every system record is wrapped so that each property the page reads is counted (top level and one
level down: `efficiency.ratio`), while the Action Planner is generated for the biggest customer, every planner tab is opened and the main tabs are switched. That gives the set of fields the
interface, the documents and the decks actually use. Session B is the same demo with directly read systems only (dark site mode). For every field read in session A, per platform family, the script
reports how many systems carry a value in each session. A field with a value on most Active IQ systems and on none of the direct ones is a gap; the report says how much the page reads it.

The result goes to <out>/gaps.json and a table to the console. It is a measuring tool: it changes nothing in the product.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

# What Active IQ holds because NetApp keeps it (contracts and entitlement, sales and support contacts, CRM sites, AutoSupport as received at NetApp, health and sustainability scores, the
# vCenter/Cloud Insights discovery, history Active IQ keeps): nothing on the system itself can reproduce it, so it is not a gap to close. Named here so the report separates it.
AIQ_ONLY = re.compile(r'^(_demo|accountId|accountLabel|customerId|csm|sam|salesRep|resellerCompany|domesticParentName|gard|nagp|site(City|Country|State|Id)$|systemId|contract|warranty|serviceLevel|serviceTier|'
                      r'originalShipDate|hasPvr|eosPVR|propensityCategory|techRefreshStatus|sustainabilityScores|monthlyCarbonStats|monthlyAutoResolvedCases|asupHistory|asupByType|asupOnDemand|latestAsup(Id|Subject|Type)|'
                      r'latestRegularAsupDate|risksNotApplicable|risksUnverified|bulletinsCleared|bulletinsUnverified|vcenters|hypervisors|lifecycleEvents|cluster(QoQ|YoY)UtilPct|clusterCapacityReportedOn|'
                      r'upgrades\.(aiq|benefits$)|platformExtras\.(energy|ciHosts|talkingPoints|hwLimits)|marketingType|aiqHealth)')
# Worked out by the page from reference tables that ship with AutoTAM (recommended releases, end-of-support dates, hardware limits) once the system's own values are known.
REFERENCE = re.compile(r'^(swRec|swEndOf|swReleaseDate|recommendedOSVersion|hwEnd|eos(Earliest|Latest)$|recommended(Drive|Shelf)Firmwares|upgrades\.)')
# The system can answer, but NetApp's public reference does not say where (the categories of the automatic update settings are not listed, the disk qualification package
# version and the adapter inventory are not REST properties): not built, because a field name that cannot be confirmed would be a guess.
BLOCKED = re.compile(r'^(autoUpdateSettings|diskQualificationPackage|platformExtras\.adapters)')


def klass(field):
    top = field.split('.')[0]
    return 'aiq-only' if AIQ_ONLY.match(field) or AIQ_ONLY.match(top) else 'blocked' if BLOCKED.match(field) or BLOCKED.match(top) else 'reference' if REFERENCE.match(field) or REFERENCE.match(top) else 'read'


out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(devlib.OUT, 'parity')
os.makedirs(out, exist_ok=True)

TRACK = r"""() => {
  window.__reads = {};
  const hit = k => { window.__reads[k] = (window.__reads[k] || 0) + 1; };
  const plain = v => v && typeof v === 'object' && !Array.isArray(v) && Object.getPrototypeOf(v) === Object.prototype;
  const wrap = (o, path, depth) => new Proxy(o, { get(t, k, r) {
    const v = Reflect.get(t, k, r);
    if (typeof k !== 'string') return v;
    const p = path ? path + '.' + k : k; hit(p);
    return depth < 1 && plain(v) ? wrap(v, p, depth + 1) : v;
  } });
  state.systems = state.systems.map(s => wrap(s, '', 0));
  return state.systems.length;
}"""

EXERCISE = r"""async (cust) => {
  window.alert = () => {}; window._dlBlob = () => {};
  const names = Object.keys(state.systems.reduce((a, s) => (a[s.customerName] = (a[s.customerName] || 0) + 1, a), {}));
  const name = names.sort((a, b) => state.systems.filter(s => s.customerName === b).length - state.systems.filter(s => s.customerName === a).length)[0];
  const sel = document.getElementById('planTargetSelect'); const v = 'CUST:' + name;
  if (![...sel.options].some(o => o.value === v)) { const o = document.createElement('option'); o.value = v; o.textContent = name; sel.appendChild(o); } sel.value = v;
  try { generateActionPlan(); } catch (e) { window.__genErr = String(e); }
  const log = [];
  for (let i = 0; i < 40; i++) { try { switchPlanTab(i); } catch (e) { log.push('tab ' + i + ': ' + String(e.message).slice(0, 60)); } }
  for (const t of ['overview', 'systems', 'risks', 'capacity', 'lifecycle', 'cases', 'security', 'reports']) { try { switchTab(t); } catch (e) { /* no such tab */ } }
  for (const code of ['TICKET', 'IMPLEMENTATION', 'CONFIGURATION_REVIEW', 'EMAIL', 'SOLUTION_PROPOSAL', 'SALES_PROPOSAL', 'RISK_REMEDIATION_BRIEF', 'SECURITY_BRIEF', 'SUSTAINABILITY_REPORT', 'MANAGEMENT_SUMMARY', 'SUCCESS_PLAN', 'MSP_REPORT', 'HANDOVER_BRIEF']) {
    window.__dlFmtOverride = 'md';
    try { const r = downloadDeliverable(code); if (r && r.then) await r; } catch (e) { log.push(code + ': ' + String(e.message).slice(0, 60)); }
  }
  for (const k of ['summary', 'exec', 'ops', 'security', 'capacity']) { try { deckSpec(k, state.systems.filter(s => s.customerName === name), 'Customer_' + name); } catch (e) { log.push('deck ' + k + ': ' + String(e.message).slice(0, 60)); } }
  window.__dlFmtOverride = null;
  return { name, log, genErr: window.__genErr || null };
}"""

SNAPSHOT = r"""() => {
  const empty = v => v === undefined || v === null || v === '' || (typeof v === 'number' && isNaN(v)) || (Array.isArray(v) && !v.length) || (typeof v === 'object' && v && !Array.isArray(v) && !Object.keys(v).length);
  const fam = s => { const t = String(s.platformType || s.platform || '').toUpperCase(); return /E-?SERIES|EF\d|SANTRICITY/.test(t) ? 'eseries' : /STORAGEGRID/.test(t) ? 'storagegrid' : /FLASH(ARRAY|BLADE)|PURE/.test(t) ? 'pure' : 'ontap'; };
  const out = { count: {}, filled: {} };
  state.systems.forEach(raw => {
    const s = JSON.parse(JSON.stringify(raw));   // plain copy, so reading it here is not counted
    const f = fam(s); out.count[f] = (out.count[f] || 0) + 1;
    const f2 = out.filled[f] = out.filled[f] || {};
    Object.keys(s).forEach(k => {
      if (!empty(s[k])) f2[k] = (f2[k] || 0) + 1;
      const v = s[k];
      if (v && typeof v === 'object' && !Array.isArray(v)) Object.keys(v).forEach(j => { if (!empty(v[j])) f2[k + '.' + j] = (f2[k + '.' + j] || 0) + 1; });
    });
  });
  return out;
}"""


def session(p, direct_only):
    b = p.chromium.launch()
    ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
    ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true');%s}catch(e){}" % (devlib.version(), '' if direct_only else "localStorage.setItem('autotam_direct_demo','off')"))
    pg = ctx.new_page()
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('dialog', lambda d: d.dismiss())
    pg.goto(devlib.URL)
    pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000)
    pg.wait_for_timeout(15000)
    pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
    if direct_only:
        pg.wait_for_function('window.DirectFleet && DirectFleet.loaded && DirectFleet.systems.length', timeout=60000)
        pg.evaluate("(()=>{Object.defineProperty(DirectFleet,'dark',{get:()=>true});DirectAdapter.lastSig='';DirectAdapter.merge();})()")
        pg.wait_for_timeout(5000)
    return b, pg, errs


devlib.start_server()
try:
    with sync_playwright() as p:
        b, pg, errs_a = session(p, False)
        snap_a_before = pg.evaluate(SNAPSHOT)
        print('Active IQ estate:', snap_a_before['count'])
        pg.evaluate(TRACK)
        ex = pg.evaluate(EXERCISE, '')
        print('exercised customer', ex['name'], '| problems:', ex['log'][:6], ex['genErr'])
        reads = pg.evaluate('window.__reads')
        snap_a = pg.evaluate(SNAPSHOT)
        b.close()
        b, pg, errs_b = session(p, True)
        snap_b = pg.evaluate(SNAPSHOT)
        print('dark site estate:', snap_b['count'])
        b.close()
finally:
    devlib.stop_server()

rows = []
for fam in sorted(set(snap_a['count']) & set(snap_b['count'])):
    na, nb = snap_a['count'][fam], snap_b['count'][fam]
    fa, fb = snap_a['filled'][fam], snap_b['filled'][fam]
    for path, n_read in reads.items():
        ra, rb = fa.get(path, 0) / na, fb.get(path, 0) / nb
        if ra >= 0.3 and rb < 0.5 * ra:
            rows.append({'family': fam, 'field': path, 'reads': n_read, 'active_iq': round(ra, 2), 'direct': round(rb, 2), 'class': klass(path)})
rows.sort(key=lambda r: (r['family'], r['class'], -r['reads']))
json.dump({'counts_active_iq': snap_a['count'], 'counts_direct': snap_b['count'], 'gaps': rows}, open(os.path.join(out, 'gaps.json'), 'w', encoding='utf-8'), indent=1)
print('\n%d (family, field) gaps; the fields the page reads, filled on at least 30%% of Active IQ systems and on under half of that share of the direct ones' % len(rows))
cur = None
for r in rows:
    if (r['family'], r['class']) != cur:
        if not cur or cur[0] != r['family']:
            print('\n[%s]  Active IQ %d systems, direct %d systems' % (r['family'], snap_a['count'][r['family']], snap_b['count'][r['family']]))
        cur = (r['family'], r['class'])
        n_cls = sum(1 for x in rows if (x['family'], x['class']) == cur)
        print('  -- %s (%d)%s' % (r['class'], n_cls, '  <- can be closed from the system itself' if r['class'] == 'read' else '  <- needs shipped reference data' if r['class'] == 'reference' else '  <- the system can answer; the public reference does not say where' if r['class'] == 'blocked' else '  <- only Active IQ holds it'))
    if r['class'] == 'aiq-only' and len([x for x in rows if (x['family'], x['class']) == cur]) > 0 and not os.environ.get('PARITY_ALL'):
        continue
    print('  %-44s reads %6d   Active IQ %3d%%   direct %3d%%' % (r['field'], r['reads'], r['active_iq'] * 100, r['direct'] * 100))
print('\npage errors:', errs_a[:3], errs_b[:3])
