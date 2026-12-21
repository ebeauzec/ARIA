"""Daily upkeep of the information library on the development PC (a standing rule of the project).

    python tools/dev/daily_upkeep.py            run now (a Windows scheduled task runs it every night; see docs/DAILY_UPKEEP.md)
    python tools/dev/daily_upkeep.py --no-release   do everything except the release (nothing is committed or pushed)

One run does, in order (a step that fails is recorded and the next one still runs):
  1. git: fetch, and fast-forward when this copy is behind (never a merge, never a force);
  2. the documentation crawl (tools/docs_mirror.py) for up to CRAWL_MINUTES at the pace the site accepts (two readers, one request a second, stops on a 403 or 429);
  3. the Active IQ API pages from the Apollo schema (tools/schema_docs.py);
  4. the maintenance sweep (tools/dev/maintenance.py): every reference source, drafts approved, commands verified, currency scan, library demand, procedure coverage,
     upgrade plan check, weekly link and schema scans, the Active IQ documentation check;
  5. the upkeep job (tools/upkeep.py): procedures drafted from public task pages, drafted procedures rewritten when their page changed, drafts approved when they pass;
  6. the discovery of new sources: new documentation sections and pages found in the sitemaps (they join the crawl by themselves), new products, schema changes,
     review items still open; all listed in the report;
  7. the release, only when it is safe: the working copy has no changes besides the reference files this job owns, the seed pack was rebuilt and differs, the
     syntax check and the whole test suite pass and the sensitive-data guard is clean. Then: version bump (release.py), commit (no assistant credit), push (fast-forward).
     Otherwise nothing is committed and the report says why; the next run tries again.

The report is data/daily_upkeep_report.json (shown at session start); the log is data/dev/daily_upkeep.log. Wording that goes into the changelog stays generic.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))

CRAWL_MINUTES = 150
STEP_SECONDS = 30 * 60      # the longest time one step may take; the crawl and the sweep have their own limits below
CRAWL_STEP_SECONDS = (CRAWL_MINUTES + 30) * 60
SWEEP_STEP_SECONDS = 2 * 3600
REPORT = os.path.join('data', 'daily_upkeep_report.json')
LOCK = os.path.join('data', 'dev', 'daily_upkeep.lock')
# files the job may commit when it changed them (everything else dirty in the working copy means someone is mid-edit: no automatic release)
OWNED = ('tools/playbooks.json', 'tools/library_sources.json', 'reference/seed/seed_pack.zip', 'reference/netapp-library/')
BASELINE_DIRTY = ('tools/public_portal_links.json',)     # kept out of commits by the owner's rule
RELEASE_FILES = ('version.json', 'app.js', 'CHANGELOG.md', 'index_src.html', 'README.md')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def run(cmd, timeout=600, root=ROOT):
    r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, encoding='utf-8', errors='replace')
    return r.returncode, ((r.stdout or '') + (r.stderr or '')).strip()


def classify_dirty(porcelain):
    """Split `git status --porcelain` into (owned, other): tracked files the job owns, and tracked changes that belong to someone else. Untracked files are ignored."""
    owned, other = [], []
    for line in porcelain.splitlines():
        m = re.match(r'^\s*[MADRCUT?!]{1,2}\s+(.*)$', line)   # run() strips its output, so the first line has lost its leading space: ' M path' arrives as 'M path' (the path was cut to 'eference/seed/...' and the release was refused for months)
        if not m or line.lstrip().startswith('??'):
            continue
        path = m.group(1).strip().strip('"').split(' -> ')[-1]
        if path in BASELINE_DIRTY:
            continue
        (owned if path.startswith(OWNED) else other).append(path)
    return owned, other


def release_items(owned):
    """The changelog entry: generic wording only (the owner's keep-it-quiet rule)."""
    parts = []
    if any(p.startswith('tools/playbooks.json') for p in owned):
        parts.append('procedures')
    if any(p.startswith('reference/') for p in owned):
        parts.append('reference data and library')
    return ['Reference updater: daily content update (' + (', '.join(parts) or 'content') + ' checks).']


def run_limited(fn, limit):
    """(ok, note). fn runs in a daemon thread; when it has not finished after `limit` seconds the caller goes on (the thread cannot be stopped)."""
    box = {}

    def work():
        try:
            box['note'] = fn()
        except BaseException as e:
            box['err'] = e
    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(limit)
    if th.is_alive():
        return False, f'TimedOut: no result after {int(limit)} s; the job went on without it'
    if 'err' in box:
        return False, f"{type(box['err']).__name__}: {str(box['err'])[:300]}"
    return True, str(box.get('note'))


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    no_release = '--no-release' in a
    os.makedirs(os.path.join(ROOT, 'data', 'dev'), exist_ok=True)
    lock = os.path.join(ROOT, LOCK)
    try:
        if os.path.exists(lock) and time.time() - os.path.getmtime(lock) < 10 * 3600:
            print('another daily run is in progress')
            return 0
    except OSError:
        pass
    open(lock, 'w').write(str(os.getpid()))
    rep = {'startedAt': now(), 'steps': [], 'release': None}

    def save():
        with open(os.path.join(ROOT, REPORT), 'w', encoding='utf-8') as fh:
            json.dump(rep, fh, indent=1)

    def step(name, fn, limit=STEP_SECONDS):
        """Run one step with a time limit. A step that does not finish is recorded as failed and the job goes on (the 2026-12-14 run stopped after the crawl and the sweep never wrote a result: one blocked read stopped the whole night).
        The step keeps running in a daemon thread that cannot be stopped, so a release is not made after a timeout."""
        t0 = time.time()
        print(f'[{now()}] {name}', flush=True)
        ok, note = run_limited(fn, limit)
        if note.startswith('TimedOut'):
            rep['timedOut'] = True
        rep['steps'].append({'step': name, 'ok': ok, 'seconds': int(time.time() - t0), 'note': note[:400]})
        print('   ' + rep['steps'][-1]['note'], flush=True)
        save()

    try:
        try:   # keep the PC awake for the run (idle sleep only)
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
        except Exception:
            pass

        def git_sync():
            rc, out = run(['git', 'fetch', 'origin', 'main'], 300)
            rc, behind = run(['git', 'rev-list', '--count', 'HEAD..origin/main'])
            if rc == 0 and behind.strip() not in ('', '0'):
                rc, out = run(['git', 'merge', '--ff-only', 'origin/main'], 300)
                return ('fast-forwarded: ' if rc == 0 else 'could not fast-forward (local work present): ') + out[-120:]
            return 'up to date'
        step('git: fetch and fast-forward', git_sync)

        def crawl():
            import docs_mirror as dm
            r = dm.crawl(ROOT, max_pages=100000, minutes=CRAWL_MINUTES, workers=2, gap=1.0, log=lambda *x: None)
            return f"{r.get('read', 0)} page(s) read, {r.get('left')} left" + (' (the site refused: cooling down)' if r.get('blocked') else '') + (' (skipped: ' + r['skipped'] + ')' if r.get('skipped') else '') + '. ' + dm.summary(dm.status(ROOT))
        step('documentation crawl', crawl, CRAWL_STEP_SECONDS)

        def api_pages():
            import schema_docs as sd
            return f'{sd.build(ROOT)} Active IQ API page(s)'
        step('Active IQ API pages from the Apollo schema', api_pages)

        def advisory_seed():
            import advisory_seed as asd
            t = asd.build(ROOT)
            with open(os.path.join(ROOT, 'data', asd.OUT), 'w', encoding='utf-8') as fh:
                json.dump(t, fh, ensure_ascii=False, separators=(',', ':'))
            return f"{len(t['advisories'])} advisory fix list(s)"
        step('advisory fix lists from the advisory feed', advisory_seed)

        def ems_table():
            import ems_reference as er
            t = er.build(ROOT)
            with open(os.path.join(ROOT, 'data', er.OUT), 'w', encoding='utf-8') as fh:
                json.dump(t, fh, ensure_ascii=False, indent=0, separators=(',', ':'))
            return f"{len(t['events'])} EMS event(s)"
        step('ONTAP EMS event table from the public EMS reference', ems_table)

        def page_links():
            import page_links as pl
            t = pl.build(ROOT)
            with open(os.path.join(ROOT, 'data', pl.OUT), 'w', encoding='utf-8') as fh:
                json.dump(t, fh, ensure_ascii=False, separators=(',', ':'))
            return f"{len(t['kb'])} knowledge-base id(s), {len(t['tr'])} technical-report id(s)"
        step('Exact-id page links (knowledge base, technical reports)', page_links)

        def command_matrix():
            import command_matrix as cmx
            t = cmx.build(ROOT)
            with open(os.path.join(ROOT, 'data', cmx.OUT), 'w', encoding='utf-8') as fh:
                json.dump(t, fh, ensure_ascii=False, separators=(',', ':'))
            return f"{len(t['commands'])} command(s) over {len(t['releases'])} release(s)"
        step('ONTAP command matrix from the public command reference', command_matrix)

        def maintenance():
            import maintenance as mt
            mt.background(ROOT, sweep_budget=250)   # the key pages always, then the due and oldest 250: a full 1000-page sweep took 7 hours and the job hit its 10-hour limit before the release step (2026-12-06)
            st = json.load(open(os.path.join(ROOT, 'data', 'dev', 'maintenance_status.json'), encoding='utf-8'))
            bad = [s['step'] for s in st.get('steps', []) if not s.get('ok')]
            return f"{len(st.get('steps', []))} step(s)" + (f"; failed: {', '.join(bad)}" if bad else '')
        step('maintenance sweep (sources, drafts, verification, currency, demand, coverage)', maintenance, SWEEP_STEP_SECONDS)

        def upkeep():
            import upkeep as uk
            uk.run(ROOT, steps={'sweep': lambda: 'read in the maintenance sweep above'}, log=lambda *x: None)
            st = uk._load(os.path.join(ROOT, 'data', uk.STATUS_NAME))
            return '; '.join(f"{s['step']}: {s['note']}"[:120] for s in st.get('steps', []))[:380]
        step('procedures: draft from public pages, rewrite when a page changed, approve', upkeep, 90 * 60)

        def discovery():
            out = []
            sm = json.load(open(os.path.join(ROOT, 'data', 'library_sitemap_state.json'), encoding='utf-8')).get('summary', {})
            if sm.get('newSections'):
                out.append('new documentation sections: ' + ', '.join(sm['newSections'][:10]))
            npg = sum(v if isinstance(v, int) else len(v) for v in (sm.get('newPages') or {}).values())
            if npg:
                out.append(f'{npg} new page(s) in the sitemaps (they are read by the crawl)')
            q = json.load(open(os.path.join(ROOT, 'data', 'library_update_queue.json'), encoding='utf-8')).get('items', {})
            out.append(f"{len([i for i in q.values() if i.get('status') == 'open'])} review item(s) open")
            sw = os.path.join(ROOT, 'data', 'aiq_schema_report.json')
            if os.path.exists(sw):
                r = json.load(open(sw, encoding='utf-8'))
                if r.get('changed') and not r.get('acknowledged'):
                    out.append('the Active IQ schema changed')
            return '; '.join(out)
        step('new sources and changes', discovery)

        if no_release:
            rep['release'] = 'skipped (--no-release)'
        elif rep.get('timedOut'):
            rep['release'] = 'not releasing: a step did not finish in its time limit (see the steps above)'
        else:
            rep['release'] = release(rep, step)
    finally:
        rep['finishedAt'] = now()
        save()
        try:
            os.remove(lock)
        except OSError:
            pass
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        except Exception:
            pass
    return 0


def release(rep, step):
    """Commit and push the reference update when it is safe. Returns a sentence."""
    box = {}

    def prepare():
        rc, out = run(['python', 'tools/reference_pack.py', 'refresh-seed'], 600)
        rc, st = run(['git', 'status', '--porcelain'])
        owned, other = classify_dirty(st)
        box['owned'], box['other'] = owned, other
        if other:
            return 'not releasing: other changes in the working copy (' + ', '.join(other[:5]) + ')'
        if not owned:
            return 'nothing changed in the reference files'
        return 'changed: ' + ', '.join(owned[:6])
    def pages_gate():
        import playbook_pages as pp
        rep_ = pp.run(ROOT)
        rev = [e['id'] for e in rep_['entries'] if e['status'] == 'review']
        box['review'] = rev
        return f"{rep_['counts']}" + (f"; to read before any release: {', '.join(rev[:8])}" if rev else '')
    step('procedures against their cited pages', pages_gate, limit=5400)   # 333 procedures read the 220 MB mirror: 2072 s on 2026-12-21, over the 1800 s default that timed the step out
    step('release: what changed', prepare)
    if box.get('other') or not box.get('owned'):
        return rep['steps'][-1]['note']
    if box.get('review'):
        return 'not releasing: procedures with claims their cited pages do not support (' + ', '.join(box['review'][:6]) + '); a person reads the page and corrects them'
    items = os.path.join(ROOT, 'data', 'dev', 'daily_items.json')
    json.dump(release_items(box['owned']), open(items, 'w', encoding='utf-8'))
    checks = []

    def do(name, cmd, timeout):
        rc, out = run(cmd, timeout)
        checks.append((name, rc, out[-300:]))
        return rc == 0
    rc, out = run([sys.executable, 'tools/dev/release.py', '--title', 'Daily content update', '--notes', 'Content checks', '--items', items], 1500)   # includes the consistency check on the live cache
    if rc:
        step('release: version bump', lambda: (_ for _ in ()).throw(RuntimeError(out[-200:])))
        return 'version bump failed'
    ok = do('syntax check', ['node', '--check', 'app.js'], 120) and do('tests', [sys.executable, 'tests/run_tests.py'], 2400) and do('guard', [sys.executable, 'tools/guard_sensitive.py', '--tree', 'HEAD'], 1800)
    step('release: checks (syntax, tests, guard)', lambda: '; '.join(f"{n}: {'ok' if rc == 0 else 'FAILED ' + o[-120:]}" for n, rc, o in checks))
    if not ok:
        return 'checks failed: nothing committed (the changes stay in the working copy; the next run tries again)'
    import json as _j
    ver = _j.load(open(os.path.join(ROOT, 'version.json'), encoding='utf-8')).get('version', '')
    rc, st = run(['git', 'status', '--porcelain'])
    owned, other = classify_dirty(st)
    add = sorted(set(owned) | {f for f in RELEASE_FILES})
    rc, out = run(['git', 'add'] + add)
    rc, out = run(['git', 'commit', '-q', '-m', f'AutoTAM {ver}: daily content update'], 900)
    if rc:
        return 'commit refused: ' + out[-200:]
    rc, out = run(['git', 'push', 'origin', 'main'], 3000)
    step('release: commit and push', lambda: f'{ver}: ' + ('pushed' if rc == 0 else 'push failed: ' + out[-200:]))
    return f'{ver} committed' + (' and pushed' if rc == 0 else '; the push failed, see the log')


if __name__ == '__main__':
    sys.exit(main())
