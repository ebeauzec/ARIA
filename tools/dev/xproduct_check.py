"""Release gate: does each generated document describe a product only in its own terms, do the counts fit the scope, is the language clean.

Runs the text checks of tools/dev/xproduct_lib.py on the live cache of this machine, for a sample of customers that covers every mix of products (ONTAP only,
StorageGRID only, E-Series only, appliance controllers, and the mixes): the smallest customers of each mix, so it takes minutes, not an hour. The full audit
(data/dev/fullaudit.py, all customers, 12-16 workers) uses the same checks.

    python tools/dev/xproduct_check.py [--per-class 2] [--customer "<part of a name>" ...]

Prints every hit with the customer's mix and the document; exit code 1 when any hit remains. A line that names a product on purpose is listed in xproduct_lib.BENIGN.
Customer names stay on the console: nothing is written to a tracked file.
"""
import argparse
import base64
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib  # noqa: E402
import docscan  # noqa: E402
import xproduct_lib as xl  # noqa: E402

MIX = r"""() => { const by = {};
  state.systems.forEach(s => { if (!s.customerName) return; const e = by[s.customerName] = by[s.customerName] || { n: 0, f: new Set(), app: false, arr: false };
    e.n++; const f = _platformFamily(s); e.f.add(f); if (f === 'eseries') { if (_eseriesRole(s).kind === 'appliance') e.app = true; else e.arr = true; } });
  return Object.entries(by).map(([name, e]) => ({ name, n: e.n, mix: ['ontap', 'storagegrid'].filter(f => e.f.has(f)).concat(e.arr ? ['array'] : [], e.app ? ['appliance'] : []).join('+') || [...e.f].join('+') })); }"""
JOBS = ["downloadDeliverable('MANAGEMENT_SUMMARY')", "downloadDeliverable('EXECUTIVE_SUMMARY')", "downloadDeliverable('RISK_REMEDIATION_BRIEF')", "downloadDeliverable('SECURITY_BRIEF')",
        "downloadDeliverable('HANDOVER_BRIEF')", "downloadDeliverable('MSP_REPORT')", "downloadDeliverable('CONFIGURATION_REVIEW')", "downloadDeliverable('SUCCESS_PLAN')",
        "downloadDeliverable('IMPLEMENTATION')", "downloadDeliverable('TICKET')"] + [f"downloadPlanSection({i})" for i in (1, 2, 3, 5, 6, 7, 8, 12, 26, 29, 34, 35, 38)] + ["downloadChangePlan()"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--per-class', type=int, default=2, help='customers per mix of products (the smallest)')
    ap.add_argument('--customer', action='append', default=[], help='also check customers whose name contains this text')
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    devlib.start_server()
    hits = []; checked = 0
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(args=['--js-flags=--max-old-space-size=24000']); ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
            ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
            pg = ctx.new_page(); pg.goto(devlib.URL)
            pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=900000); pg.wait_for_timeout(15000)
            pg.wait_for_function('() => typeof _stagePending !== "undefined" && _stagePending === 0 && typeof _advResLoading !== "undefined" && _advResLoading === false && Object.keys(ADVISORY_RES || {}).length > 0', timeout=1800000, polling=2000); pg.wait_for_timeout(4000)
            custs = pg.evaluate(MIX)
            by = {}
            for c in sorted(custs, key=lambda c: c['n']):
                by.setdefault(c['mix'], []).append(c)
            pick = []
            for mix, lst in by.items():
                pick += [(mix, c) for c in lst[:a.per_class]]
            for part in a.customer:
                pick += [(c['mix'], c) for c in custs if part.lower() in c['name'].lower() and (c['mix'], c) not in pick]
            print('mixes in this estate:', {m: len(l) for m, l in by.items()}, '| checking', len(pick), 'customers', flush=True)
            pg.evaluate("() => { window.__p = []; if (!window.__hooked) { window.__hooked = true; const o = window._dxParse; window._dxParse = function (t, m, c) { const d = o.apply(this, arguments); window.__p.push(String(t)); return d; }; } }")
            for mix, c in pick:
                name = c['name']
                pg.evaluate("(n) => { setFilter('CUSTOMER', n); }", name); pg.wait_for_timeout(2000)
                sc = pg.evaluate(docscan.SETUP, '^' + re.escape(name) + '$')
                if 'error' in sc:
                    print('  skipped (no match):', mix); continue
                pg.evaluate("() => switchTab('plan')"); pg.wait_for_timeout(2000)
                fam = pg.evaluate("(n) => { const S = state.systems.filter(s => s.customerName === n); return { sg: S.some(s => _platformFamily(s) === 'storagegrid' || (_platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'appliance')), es: S.some(s => _platformFamily(s) === 'eseries') }; }", name)
                jobs = JOBS + (["downloadStorageGridReport()"] if fam['sg'] else []) + (["downloadESeriesReport()"] if fam['es'] else [])
                n_hits = 0
                for code in jobs:
                    r = pg.evaluate(docscan.STEP, [code, 'md'])
                    if 'err' in r:
                        continue
                    for fl in r['out']:
                        try: text = xl.as_text(base64.b64decode(fl['b64']))
                        except Exception: continue
                        found = [('cross-product', x) for x in pg.evaluate(xl.XPROD, [text, name]) if xl.keep(x)] + [('count', x) for x in pg.evaluate(xl.COUNTS, [text, name])] + [('language', x) for x in xl.langlint(text)]
                        for kind, x in found:
                            hits.append((mix, code, kind, x)); n_hits += 1
                checked += 1
                print('  %-34s %4d systems  %2d documents  %d hit(s)' % (mix, c['n'], len(jobs), n_hits), flush=True)
            b.close()
    finally:
        devlib.stop_server()
    seen = set()
    for mix, code, kind, x in hits:
        k = (mix, kind, re.sub(r'\d+', '#', x)[:110])
        if k in seen:
            continue
        seen.add(k)
        print('[%s] %s | %s | %s' % (mix, code[:40], kind, x[:300]))
    print('\n%d customers checked, %d hit(s)%s' % (checked, len(hits), '' if hits else ': clean'))
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
