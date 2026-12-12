"""Live cache of this machine: runs the consistency audit (_dfConsistencyAudit in app.js) over every system and prints violations by rule, with examples.
A violation is a statement AutoTAM makes that its own evidence or another screen contradicts. Exit code 1 when any rule other than 'fabricpool-unevidenced' (informational until the next harvest) fires.
    python tools/dev/consistency_check.py [rule ...]     (rule names limit the examples shown)"""
import os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """async () => { await _ensureDataPlaybooks(); const bad = _dfConsistencyAudit(state.systems); return { n: state.systems.length, bad }; }"""
INFO = {'fabricpool-unevidenced'}
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=420000); pg.wait_for_timeout(25000)
        pg.wait_for_function('() => typeof _stagePending !== "undefined" && _stagePending === 0 && typeof _advResLoading !== "undefined" && _advResLoading === false && Object.keys(ADVISORY_RES || {}).length > 0', timeout=900000, polling=2000); pg.wait_for_timeout(5000)   # the staged advisory pass must be finished, or the audit reads half-prepared systems
        res = pg.evaluate(JS)
        first = len(res['bad'])
        for _again in range(2):   # a violation that is still there after the page has settled is real; one that clears was read from a page still being prepared (seen on release runs, never on a stand-alone run)
            if not res['bad']:
                break
            pg.wait_for_timeout(90000)
            pg.wait_for_function('() => _stagePending === 0 && _advResLoading === false', timeout=900000, polling=2000)
            res = pg.evaluate(JS)
        if first != len(res['bad']):
            print('NOTE: the first audit found %d violations, the audit after waiting %d: the page was still being prepared at the first one' % (first, len(res['bad'])))
        res['st'] = pg.evaluate('() => ({ resolved: Object.keys(ADVISORY_RES || {}).length, indexReady: !!ADVISORY_INDEX_READY, passes: _advResVersion })'); b.close()
finally:
    devlib.stop_server()
by = collections.defaultdict(list)
for x in res['bad']:
    by[x['rule']].append(x)
print(f"{res['n']} systems, {len(res['bad'])} violations", '(page errors: %s)' % errs[:2] if errs else '')
print('advisory data when audited: %(resolved)d resolutions, index ready: %(indexReady)s, %(passes)d passes' % res['st'])   # a mass of procedure/decision mismatches with few resolutions here means the page was audited half-prepared
want = set(sys.argv[1:])
for rule, xs in sorted(by.items(), key=lambda kv: -len(kv[1])):
    print(f"\n{rule}: {len(xs)}" + ('  (informational)' if rule in INFO else ''))
    if want and rule not in want:
        continue
    seen = set()
    for x in xs:
        k = x['detail'][:90]
        if k in seen:
            continue
        seen.add(k)
        print('   ', x['system'], '|', x['detail'][:200])
        if len(seen) >= 6:
            break
sys.exit(1 if any(r not in INFO for r in by) else 0)
