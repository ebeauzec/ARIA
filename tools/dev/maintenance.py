"""Keep AutoTAM's reference data and remediation playbooks up to date from NetApp's documentation, every time someone works on the project.

    python tools/dev/maintenance.py session-start   the session-start hook (the hook settings file): start the sweep in the background, print the report
    python tools/dev/maintenance.py report          print the report only
    python tools/dev/maintenance.py sweep           run the whole sweep now, in the foreground
    python tools/dev/maintenance.py check           exit 1 when review items are still open (use before a release)

What a session start does (nothing here needs an AI; the AI-written part is what the printed instructions ask the assistant to do):
  1. Starts, detached, `_background`: the reference updater over ALL its sources (release lists, advisories, end-of-availability, what's-new pages, and the NetApp
     pages every playbook was written from), then, when Playwright is installed, a headless load of the fleet that records which findings have no procedure.
     A sweep that started less than 45 minutes ago is not started twice.
  1b. Once a week (not more often, on any workstation sharing the data folder) re-checks that NetApp's public documentation still publishes each verified
     address AutoTAM may carry (tools/dev/verify_portal_links.py); an address NetApp stopped publishing is removed from tools/public_portal_links.json and the report
     says where AutoTAM still uses it, so the commit guard does not surprise anyone later.
  2. Prints what is waiting: the open review items by kind, the procedure coverage and the largest gaps, drafts that did not pass the checks, library entries not yet absorbed.
  3. Prints the standing instruction for the session (the handoff notes, "Session start"): work the queue before other work.

The state lives in data/ (shared with another workstation when the project folder is synchronised between machines); the run log is data/dev/maintenance.log.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))

LOCK_MINUTES = 45
PORTAL_DAYS = 7


def _paths(root):
    d = os.path.join(root, 'data')
    return {'data': d, 'dev': os.path.join(d, 'dev'), 'lock': os.path.join(d, 'dev', 'maintenance.lock'), 'status': os.path.join(d, 'dev', 'maintenance_status.json'),
            'log': os.path.join(d, 'dev', 'maintenance.log'), 'queue': os.path.join(d, 'library_update_queue.json'), 'state': os.path.join(d, 'library_update_state.json'),
            'gaps': os.path.join(d, 'playbook_gaps.json'), 'portal': os.path.join(d, 'dev', 'portal_links_check.json')}


def _jload(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _age(iso):
    try:
        t = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        s = (datetime.now(timezone.utc) - t).total_seconds()
    except (ValueError, TypeError):
        return 'never'
    return 'just now' if s < 90 else f'{int(s // 60)} min ago' if s < 5400 else f'{int(s // 3600)} h ago' if s < 172800 else f'{int(s // 86400)} days ago'


def portal_check(root=ROOT, force=False, verify=None, now=None):
    """Once a week: are the verified addresses AutoTAM may carry still published on NetApp's public pages? Returns a sentence.
    `verify` is the function that does the check (verify_portal_links.verify); it returns the addresses that are no longer published."""
    p = _paths(root)
    now = now or datetime.now(timezone.utc)
    st = _jload(p['portal'])
    try:
        last = datetime.fromisoformat(str(st.get('lastRun')).replace('Z', '+00:00'))
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if not force and (now - last).days < PORTAL_DAYS:
            return f"skipped: checked {_age(st['lastRun'])}, next after {PORTAL_DAYS} days"
    except (ValueError, TypeError):
        pass
    if verify is None:
        import published_links as vpl
        verify = lambda: vpl.verify(log=lambda *_a, **_k: None)
    dropped = list(verify() or [])
    used = []
    for u in dropped:
        tail = u.split('mysupport.netapp.com', 1)[-1] or u
        try:
            r = subprocess.run(['git', 'grep', '-l', '-F', tail, '--', ':!tools/public_portal_links.json', ':!tests'], cwd=root, capture_output=True, text=True, timeout=60)
            used.extend(x for x in r.stdout.split() if x not in used)
        except (OSError, subprocess.SubprocessError):
            pass
    os.makedirs(p['dev'], exist_ok=True)
    with open(p['portal'], 'w', encoding='utf-8') as fh:
        json.dump({'lastRun': now.isoformat(), 'removed': dropped, 'stillUsedIn': used}, fh, indent=1)
    return f"{len(dropped)} address(es) no longer published" + (' (' + ', '.join(dropped[:3]) + '; still used in: ' + (', '.join(used) or 'nowhere') + ')' if dropped else '')


def schema_scan(root=ROOT, force=False):
    """Once a week: scan the public Active IQ GraphQL schema (tools/aiq_schema_watch.py): what changed, what AutoTAM does not read yet, which gaps the new fields could fill. Returns a sentence."""
    import aiq_schema_watch as w
    r = w.scan(root, force=force)
    if r.get('skipped'):
        return 'skipped: ' + r['skipped']
    if r.get('error') and not r.get('at'):
        return 'failed: ' + r['error']
    return ('changed' if r.get('changed') else 'no change') + f", {sum(1 for o in r.get('opportunities', []) if o['status'] == 'open')} opportunities open"


def docs_check(root=ROOT):
    """tools/aiq_docs_check.py: the kept Active IQ API pages still say what AutoTAM relies on, and the documented example queries still validate. Returns a sentence."""
    import aiq_docs_check as d
    r = d.check(root)
    return ('PROBLEMS: ' + '; '.join(r['problems'][:2]) if r.get('problems') else 'clean') + (f", {len(r['changed'])} changed line(s)" if r.get('changed') else '')


def start_background(root=ROOT):
    """Start the sweep detached. Returns a sentence saying what happened."""
    p = _paths(root)
    os.makedirs(p['dev'], exist_ok=True)
    st = _jload(p['status'])
    try:
        age = time.time() - os.path.getmtime(p['lock'])
        if age < LOCK_MINUTES * 60:
            return f'a sweep started {int(age / 60)} min ago is still running'
    except OSError:
        pass                      # no lock: none is running
    if st.get('finishedAt'):
        try:
            done = datetime.fromisoformat(st['finishedAt'])
            if (datetime.now(timezone.utc) - done).total_seconds() < 10 * 60:
                return f'a sweep finished {_age(st["finishedAt"])}; not repeated so soon'
        except ValueError:
            pass
    with open(p['lock'], 'w') as fh:
        fh.write(str(os.getpid()))
    with open(p['status'], 'w', encoding='utf-8') as fh:
        json.dump({'startedAt': datetime.now(timezone.utc).isoformat(), 'steps': []}, fh)
    log = open(p['log'], 'a', encoding='utf-8')
    cmd = [sys.executable, os.path.join(HERE, 'maintenance.py'), '_background']
    kw = {'cwd': root, 'stdout': log, 'stderr': log, 'stdin': subprocess.DEVNULL}
    if os.name == 'nt':
        kw['creationflags'] = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw['start_new_session'] = True
    subprocess.Popen(cmd, **kw)
    return 'started in the background (about 4-6 minutes); run `python tools/dev/maintenance.py report` for the result'


def background(root=ROOT, sweep_budget=1000):
    """The detached job: the sweep, then (when Playwright is installed) the coverage record."""
    p = _paths(root)
    st = _jload(p['status']) or {'startedAt': datetime.now(timezone.utc).isoformat(), 'steps': []}

    def save():
        with open(p['status'], 'w', encoding='utf-8') as fh:
            json.dump(st, fh, indent=1)

    def step(name, fn):
        t0 = time.time()
        try:
            res = fn()
            st['steps'].append({'step': name, 'ok': True, 'seconds': int(time.time() - t0), 'note': res})
        except Exception as e:      # a step that fails is reported, the next one still runs
            st['steps'].append({'step': name, 'ok': False, 'seconds': int(time.time() - t0), 'note': f'{type(e).__name__}: {str(e)[:200]}'})
        save()

    def sweep():
        import library_manager as lm
        import library_updater as lu
        cfg = _jload(os.path.join(root, 'aiq_config.json'))
        rep = lu.run_update(root, cfg, budget=sweep_budget, library_manager=lm, log=lambda *_a, **_k: None)
        return f"{rep['checked']} page(s) read of {rep['sources']}, {rep['changedPages']} changed, {rep['openItems']} open item(s), {len(rep.get('unreachable') or [])} unreachable"

    def record():
        import importlib.util
        if not importlib.util.find_spec('playwright'):
            return 'skipped: Playwright is not installed (pip install playwright ; playwright install chromium)'
        if not os.path.exists(os.path.join(root, 'aiq_cache.db')):
            return 'skipped: no harvested fleet (aiq_cache.db) on this machine'
        r = subprocess.run([sys.executable, os.path.join(HERE, 'coverage.py'), 'record'], cwd=root, capture_output=True, text=True, timeout=900)
        return (r.stdout or r.stderr or '').strip()[-300:]

    def currency():
        r = subprocess.run([sys.executable, os.path.join(root, 'tools', 'currency_scan.py'), '--fix'], cwd=root, capture_output=True, text=True, timeout=3000)   # a release that is new to the catalog makes it read the release notes page by page at the polite pace: about 30 minutes
        return (r.stdout or r.stderr or '').strip().splitlines()[0][:240] if (r.stdout or r.stderr) else 'no output'

    def demand():
        sys.path.insert(0, os.path.join(root, 'tools'))
        import library_demand as ld
        return ld.summary(ld.report(root))

    def mirror():
        sys.path.insert(0, os.path.join(root, 'tools'))
        import docs_mirror as dm
        if not os.path.exists(os.path.join(p['data'], 'library_sitemap_state.json')):
            return 'skipped: no sitemap state yet'
        try:   # the Active IQ API reference (the Apollo schema kept on this machine): no request, rebuilt each time
            import schema_docs as sd
            sd.build(root)
        except Exception as e:
            print(f'  [MIRROR] Active IQ API pages not rebuilt ({type(e).__name__})')
        dm.crawl(root, max_pages=400, minutes=15, log=lambda *a: None)
        return dm.summary(dm.status(root))

    def plan_check():
        import importlib.util
        if not importlib.util.find_spec('playwright'):
            return 'skipped: Playwright is not installed'
        if not os.path.exists(os.path.join(root, 'aiq_cache.db')):
            return 'skipped: no harvested fleet (aiq_cache.db) on this machine'
        r = subprocess.run([sys.executable, os.path.join(HERE, 'targetcheck.py')], cwd=root, capture_output=True, text=True, timeout=1200)
        return ('PROBLEMS: ' if r.returncode else 'clean: ') + (r.stdout or r.stderr or '').strip().splitlines()[0][:240]

    def verify():
        import playbook_verify as pv
        pv.run(root)
        s = pv.summary(p['data'])
        t = s['totals']
        return f"{s['entriesOk']} of {s['entries']} playbooks fully verified; commands and menu paths: {t['verified']} verified, {t['param-missing']} wrong parameter, {t['not-found']} not found, {t['unchecked']} unchecked"

    def promote():
        import playbook_verify as pv
        ok, kept = pv.promote(root)
        return ('approved: ' + ', '.join(ok) if ok else 'no draft to approve') + ('; still drafts: ' + '; '.join(f'{k} ({v[0][:60]})' for k, v in kept.items()) if kept else '')

    step('reference updater sweep (all sources)', sweep)
    step('approve the drafts that pass the checks', promote)
    step('verify playbook commands against the NetApp command reference', verify)
    step('currency scan of the reference data (versions, release lines, platforms), corrected from the evidence', currency)
    step('library demand (what the fleet runs that the library does not cover)', demand)
    step('documentation mirror (pages whose sitemap date changed, at most 15 minutes)', mirror)
    step('procedure coverage record (headless)', record)
    step('upgrade plan check on the whole fleet (after the reference data is refreshed)', plan_check)
    step('verified links still published by NetApp (weekly)', lambda: portal_check(root))
    step('published Active IQ GraphQL schema scan (weekly)', lambda: schema_scan(root))
    step('Active IQ documentation check: facts, limits and example queries against the code and the schema', lambda: docs_check(root))
    st['finishedAt'] = datetime.now(timezone.utc).isoformat()
    save()
    try:
        os.remove(p['lock'])
    except OSError:
        pass


def report(root=ROOT, started_note=None):
    p = _paths(root)
    q = (_jload(p['queue']).get('items') or {})
    openq = [i for i in q.values() if i.get('status') == 'open']
    by = {}
    for i in openq:
        by.setdefault(i.get('kind', '?'), []).append(i)
    state = _jload(p['state'])
    st = _jload(p['status'])
    gaps = _jload(p['gaps'])
    out = [f"== AutoTAM maintenance, {datetime.now().strftime('%Y-%m-%d %H:%M')} (automatic at session start) =="]
    try:
        sys.path.insert(0, os.path.join(root, 'tools', 'dev'))
        import devlib as _dl
        orph = _dl.orphans()
        if orph:
            out.append('Orphaned dev-server process(es) (stop_server() could not confirm these stopped; report only, nothing killed automatically): '
                        + ', '.join(f"PID {o['pid']} on port {o['port']}" for o in orph))
    except Exception:
        pass
    if started_note:
        out.append('Sweep: ' + started_note + '.')
    if st.get('finishedAt'):
        out.append(f"Last background run finished {_age(st['finishedAt'])}: " + '; '.join(f"{s['step']} -> {'ok' if s['ok'] else 'FAILED'} ({s['note']})" for s in st.get('steps', [])))
    else:
        out.append(f"Reference updater last ran {_age(state.get('lastRun'))}.")
    if by:
        out.append(f'Open review items: {len(openq)} (' + ', '.join(f'{k} {len(v)}' for k, v in sorted(by.items())) + ').')
    else:
        out.append('Open review items: none.')
    try:
        import playbooks as pb
        ld = pb.load(p['data'], os.path.join(root, 'tools', 'playbooks.json'))
        w = pb.source_watch(p['data'], ld)
        out.append(f"Procedures: {ld['counts']['approved']} playbooks in use, {ld['counts']['pending']} draft(s) not approved yet, {ld['counts']['invalid']} invalid; "
                   + (f"coverage {gaps.get('pct')}% ({gaps.get('covered'):,} of {gaps.get('total'):,} findings), recorded {_age(gaps.get('updated'))}" if gaps.get('pct') is not None else 'coverage not recorded on this machine yet')
                   + f"; {w['read']} of {w['pages']} source pages read, {w['changedOpen']} changed since.")
        for g in sorted((gaps.get('gaps') or {}).values(), key=lambda x: -x.get('count', 0))[:6]:
            out.append(f"  gap: {g['count']:>5} x {g['key'][:100]}")
        try:
            import playbook_verify as pv
            vs = pv.summary(p['data'])
            t = vs['totals']
            out.append(f"  verification against NetApp's documentation ({_age(vs['at'])}): {t['verified']} commands and menu paths verified, {t['param-missing']} with a parameter the page does not have, {t['not-found']} not found, {t['unchecked']} unchecked")
            for r in vs['review'][:6]:
                out.append(f"  NEEDS REVIEW {r['id']}: {r['item']} ({r['status']})")
        except Exception:
            pass
        for d in ld['pending'][:5]:
            out.append(f"  draft that has not passed the checks: {d['id']} (python tools/playbook_verify.py --promote says why)")
        for x in ld['problems'][:3]:
            out.append(f"  INVALID playbook {x['id']}: {x['problems'][0]}")
    except Exception as e:
        out.append(f'Procedures: could not read ({e}).')
    cur = _jload(os.path.join(p['data'], 'currency_scan.json'))
    if cur:
        out.append(f"Reference data currency ({_age(cur.get('at'))}): {len(cur.get('found') or [])} out of date, {len(cur.get('fixed') or [])} corrected automatically, {len(cur.get('remaining') or [])} still open.")
        for t in (cur.get('fixed') or [])[:6]:
            out.append('  corrected: ' + t)
        for t in (cur.get('remaining') or [])[:6]:
            out.append('  OPEN: ' + t)
    if os.path.exists(os.path.join(p['data'], 'docs_mirror.db')):
        try:
            import docs_mirror as _dm
            out.append(_dm.summary(_dm.status(p['root'] if 'root' in p else os.path.dirname(p['data']))))
        except Exception:
            pass
    dly = _jload(os.path.join(p['data'], 'daily_upkeep_report.json'))
    if dly:
        bad = [s['step'] for s in dly.get('steps', []) if not s.get('ok')]
        out.append(f"Daily upkeep ({_age(dly.get('finishedAt') or dly.get('startedAt'))}): {len(dly.get('steps', []))} step(s)" + (f"; FAILED: {', '.join(bad)}" if bad else '') + f"; release: {dly.get('release')}")
    else:
        out.append('Daily upkeep: no report yet (scheduled task "AutoTAM Daily Upkeep", python tools/dev/daily_upkeep.py; docs/DAILY_UPKEEP.md)')
    dem = _jload(os.path.join(p['data'], 'library_demand.json'))
    if dem:
        for r in (dem.get('rows') or [])[:6]:
            out.append(f"Library demand: {r['what']} ({r['systems']} systems) is not covered by the reference library; look in: {r['where']}")
    plan = _jload(os.path.join(p['data'], 'plan_check.json'))
    if plan:
        sm = plan.get('summary') or {}
        out.append(f"Upgrade plan check (every system's plan target against the reference data, {_age(plan.get('at'))}, v{plan.get('version')}): "
                   + ('FAILED ' if plan.get('failed') else 'clean ') + f"({sm.get('withPlan')} plans, {sm.get('bad')} short of a fix, {sm.get('oldLinePlan')} old line planned on itself, {sm.get('cvoOldLine')} Cloud Volumes ONTAP on an old line, {sm.get('headMismatch')} heading mismatches).")
        for x in (plan.get('samples') or [])[:4]:
            out.append('  ' + ' | '.join(x))
    try:
        import aiq_schema_watch as _w
        _sr = _jload(os.path.join(p['data'], 'aiq_schema_report.json'))
        if isinstance(_sr, dict):
            _live = _w._raw_state(root)          # the saved scan is weekly: the capture's own state is read now
            if _live:
                _sr['raw'] = _live
        out.extend(_w.summary(_sr))
        _schema_work = _w.needs_attention(_sr)
        if _schema_work:
            out.append("  -> Tell the owner in your first reply what changed in the published Active IQ schema and which opportunities it opens (python tools/aiq_schema_watch.py --report), then mark it seen: python tools/aiq_schema_watch.py --ack")
    except Exception:
        _schema_work = False
    try:
        import aiq_docs_check as _d
        out.extend(_d.summary(_jload(os.path.join(p['data'], 'aiq_docs_report.json'))))
    except Exception:
        pass
    _match_work = False
    try:   # a procedure set to match the title only whose pattern occurs only in the detail text never fires (the finding then shows as a gap)
        import matchscan as _ms
        _mr = _ms.check(root)
        if _mr['never']:
            _match_work = True
            out.append('PROCEDURES THAT CANNOT MATCH THEIR FINDING (matchOn description, pattern only in the detail text): ' + ', '.join(x[0] for x in _mr['never'])
                       + '. Remove matchOn or fix the pattern in tools/playbooks.json AND data/playbooks_local.json; check with python tools/dev/matchscan.py.')
        else:
            out.append(f"Procedure matching: {_mr['ok']} of {_mr['procedures']} match a finding in this fleet's catalogue, none is blocked by its match rule ({len(_mr['untested'])} not seen in this fleet).")
    except Exception:
        pass
    pc = _jload(p['portal'])
    if pc.get('removed'):
        out.append('VERIFIED LINKS NetApp no longer publishes (removed from tools/public_portal_links.json): ' + ', '.join(pc['removed'][:4])
                   + ('; still used in ' + ', '.join(pc.get('stillUsedIn') or []) + ': replace them with neutral wording, then commit the list' if pc.get('stillUsedIn') else '; not used anywhere: commit the list'))
    try:
        import sync_library as _sl
        if _sl.behind():
            out.append('The library copy that ships with AutoTAM (reference/netapp-library/) is behind the external library: python tools/dev/sync_library.py, then release.')
    except Exception:
        pass
    try:
        import library_manager as lm
        lib = (lm.find_library(_jload(os.path.join(root, 'aiq_config.json'))) or {}).get('path')
        n = len(lm.unharvested(lib, p['data'])) if lib else None
        if n:
            out.append(f'Library entries not yet absorbed: {n} (python tools/library_manager.py --unharvested).')
    except Exception:
        pass
    work = bool(by) or bool(plan.get('failed')) or bool((cur or {}).get('remaining')) or bool(any('release needed' in x for x in (cur or {}).get('fixed') or [])) or (not gaps.get('pct') is None and bool(gaps.get('gaps'))) or bool(pc.get('removed')) or _schema_work or _match_work
    out.append('')
    if work:
        out.append("INSTRUCTION (the handoff notes, 'Session start'): before other work, unless the user's first message is urgent, work this queue: (1) library items and new releases/advisories: "
                   "docs/LIBRARY_HARVEST_ROUTINE.md section 2; (2) each `playbook-source-changed` item: read the page (tools/library_updater.http_get + html_to_text; WebFetch gets 403 from docs.netapp.com) "
                   "and correct the playbook; (3) the largest `playbook-gap` items, up to five this session: write the playbook as a draft from the NetApp pages only (docs/PLAYBOOKS.md), never from memory, then run `python tools/playbook_verify.py --promote` (new procedures are approved automatically when they pass the checks); "
                   "(00) when the reference data currency lines above say OPEN or 'release needed': python tools/currency_scan.py, correct what it names (a release line or product version, a platform list) from NetApp's public pages and release; (0) when the upgrade plan check above says FAILED: python tools/dev/targetcheck.py, find why those systems get that target (reference data or the planning code in app.js: _sysFixTarget, _applyUpgradeLineTargets, _raiseTargetsToFixes) and fix it; (4) tests, guard, release and push per the handoff notes; then say in one short paragraph what was done. If the user wants something else first, do that and come back to this.")
    else:
        out.append('Nothing in the queue needs doing now.')
    return '\n'.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('session-start', 'report', 'sweep', 'check', '_background'))
    ap.add_argument('--root', default=ROOT)
    a = ap.parse_args(argv)
    if a.cmd == 'session-start':
        note = start_background(a.root)
        print(report(a.root, note))
    elif a.cmd == 'report':
        print(report(a.root))
    elif a.cmd == 'sweep':
        background(a.root)
        print(report(a.root))
    elif a.cmd == '_background':
        background(a.root)
    elif a.cmd == 'check':
        q = (_jload(_paths(a.root)['queue']).get('items') or {})
        n = len([i for i in q.values() if i.get('status') == 'open'])
        print(f'{n} open review item(s)')
        cs = _jload(os.path.join(_paths(a.root)['data'], 'currency_scan.json'))
        if cs.get('remaining'):
            print('the reference data currency scan has open items: python tools/currency_scan.py')
            n += len(cs['remaining'])
        pl = _jload(os.path.join(_paths(a.root)['data'], 'plan_check.json'))
        if pl.get('failed'):
            print('the last upgrade plan check failed: python tools/dev/targetcheck.py, fix the planning code or the reference data')
        return 1 if (n or pl.get('failed')) else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
