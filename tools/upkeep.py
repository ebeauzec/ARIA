"""Built-in upkeep job: what tools/dev/maintenance.py sweep and the link check do, run by AutoTAM itself on a schedule (no AI, nothing to start by hand).

One run does, in order (a step that fails is reported and the next one still runs):
  1. a full sweep of every source the reference updater knows (the daily sweep reads a batch; this one reads them all), unless the daily sweep is running;
  2. approves the drafts of remediation procedures that pass every automatic check (valid, and every command verified against NetApp's documentation);
  3. verifies every command and menu path of the procedures against NetApp's documentation (pages are cached; the page watch handles changes);
  4. once a week: re-checks that NetApp's public documentation still publishes each address on the list of verified links (tools/published_links.py).
     An address that is no longer published is removed from the list and a review item names it and every file that still uses it.

The result is kept in data/upkeep_status.json and shown in Settings > Data & Sync > Automatic upkeep. Settings in aiq_config.json: upkeepEnabled (default
true), upkeepIntervalHours (default 168: weekly; the timer looks every 6 hours and runs when a run is due, so a machine that is off on Monday catches up).
"""
import hashlib
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS_NAME = 'upkeep_status.json'
LINK_DAYS = 7


def _now():
    return datetime.now(timezone.utc)


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _save(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def status(base_dir):
    """What the last run did, for the Settings card."""
    st = _load(os.path.join(base_dir, 'data', STATUS_NAME))
    st.setdefault('steps', [])
    return st


def due(base_dir, interval_hours=168, now=None):
    st = _load(os.path.join(base_dir, 'data', STATUS_NAME))
    try:
        last = datetime.fromisoformat(str(st.get('finishedAt')).replace('Z', '+00:00'))
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return True
    return (now or _now()) - last >= timedelta(hours=interval_hours)


def _files_using(base_dir, address):
    """Files of the installation that still carry an address (app.js, server, tools, docs)."""
    tail = address.split('mysupport.netapp.com', 1)[-1] or address
    out = []
    for sub in ('app.js', 'server.py', 'tools', 'docs'):
        p = os.path.join(base_dir, sub)
        walk = [(os.path.dirname(p), [], [os.path.basename(p)])] if os.path.isfile(p) else (os.walk(p) if os.path.isdir(p) else [])
        for dp, dn, fn in walk:
            dn[:] = [d for d in dn if d not in ('__pycache__', 'dev')]
            for f in fn:
                if not f.endswith(('.js', '.py', '.md', '.html')) or f == 'public_portal_links.json':
                    continue
                fp = os.path.join(dp, f)
                try:
                    if tail in open(fp, encoding='utf-8', errors='replace').read():
                        out.append(os.path.relpath(fp, base_dir).replace('\\', '/'))
                except OSError:
                    pass
    return sorted(set(out))


def _queue_removed(base_dir, removed, used):
    """A review item naming the addresses NetApp no longer publishes and where they are still used."""
    import library_updater as lu
    data = os.path.join(base_dir, 'data')
    q = lu.load_queue(data)
    iid = 'link-check-' + hashlib.sha1('|'.join(sorted(removed)).encode()).hexdigest()[:10]
    if iid not in q:
        q[iid] = {'id': iid, 'kind': 'link-check', 'title': f'{len(removed)} verified link{"s" if len(removed) != 1 else ""} no longer published',
                  'detail': 'No longer on NetApp\'s public pages: ' + ', '.join(removed[:4]) + ('; still used in ' + ', '.join(used) + ': replace those with neutral wording' if used else '; not used anywhere')
                  + '. The address was removed from tools/public_portal_links.json.',
                  'category': 'Upkeep', 'firstSeen': _now().strftime('%Y-%m-%d'), 'status': 'open'}
        lu.save_queue(data, q)


def run(base_dir, cfg=None, fetch=None, log=print, steps=None, busy=None, force_links=False, now=None):
    """One run. `steps` can replace any step (tests): {'sweep', 'draft', 'promote', 'verify', 'links'} -> callable returning a sentence."""
    now = now or _now()
    p = os.path.join(base_dir, 'data', STATUS_NAME)
    old = _load(p)
    st = {'startedAt': now.isoformat(), 'steps': [], 'links': old.get('links') or {}}
    steps = steps or {}

    def step(name, key, fn):
        t0 = time.time()
        try:
            note = (steps.get(key) or fn)()
            st['steps'].append({'step': name, 'ok': True, 'seconds': int(time.time() - t0), 'note': note})
        except Exception as e:
            st['steps'].append({'step': name, 'ok': False, 'seconds': int(time.time() - t0), 'note': f'{type(e).__name__}: {str(e)[:200]}'})
            log(f'  [UPKEEP] {name} failed: {type(e).__name__}: {e}')
        _save(p, st)

    def sweep():
        if busy and busy():
            return 'skipped: the daily sweep is running'
        import library_manager as lm
        import library_updater as lu
        rep = lu.run_update(base_dir, cfg or {}, fetch=fetch or lu.http_get, budget=1000, log=lambda *_a, **_k: None, library_manager=lm)
        return f"{rep['checked']} page(s) read of {rep['sources']}, {rep['changedPages']} changed, {rep['openItems']} open item(s), {len(rep.get('unreachable') or [])} unreachable"

    def draft():
        import playbook_drafter as pd
        r = pd.run(base_dir, fetch=fetch, log=lambda *_a, **_k: None)
        return ('drafted: ' + ', '.join(r['drafted']) if r['drafted'] else 'nothing to draft') + (f"; {len(r['left'])} need a person" if r['left'] else '')

    def refresh():
        import playbook_drafter as pd
        r = pd.refresh_auto(base_dir, log=lambda *_a, **_k: None)
        return ('rewritten from changed pages: ' + ', '.join(r)) if r else 'no drafted procedure has a changed source page'

    def promote():
        import playbook_verify as pv
        ok, kept = pv.promote(base_dir, fetch=fetch)
        return ('approved: ' + ', '.join(ok) if ok else 'no draft to approve') + ('; still drafts: ' + '; '.join(f'{k} ({v[0][:60]})' for k, v in kept.items()) if kept else '')

    def verify():
        import playbook_verify as pv
        pv.run(base_dir, fetch=fetch)
        t = pv.summary(os.path.join(base_dir, 'data'))
        tt = t['totals']
        return f"{t['entriesOk']} of {t['entries']} procedures fully verified ({t['entriesNoCommands']} more have no command or menu path to check); commands and menu paths: {tt['verified']} verified, {tt['param-missing']} wrong parameter, {tt['not-found']} not found, {tt['unchecked']} unchecked"

    def links():
        last = (st['links'] or {}).get('lastRun')
        try:
            lt = datetime.fromisoformat(str(last).replace('Z', '+00:00'))
            if lt.tzinfo is None:
                lt = lt.replace(tzinfo=timezone.utc)
            if not force_links and (now - lt).days < LINK_DAYS:
                return f'skipped: checked {(now - lt).days} day(s) ago, next after {LINK_DAYS} days'
        except (ValueError, TypeError):
            pass
        import published_links as pl
        removed = list(pl.verify(log=lambda *_a, **_k: None, fetch=fetch) or [])
        used = sorted({f for u in removed for f in _files_using(base_dir, u)})
        if removed:
            _queue_removed(base_dir, removed, used)
        st['links'] = {'lastRun': now.isoformat(), 'removed': removed, 'stillUsedIn': used}
        return f'{len(removed)} address(es) no longer published' + (f' (still used in {", ".join(used)})' if removed and used else '')

    step('full sweep of the reference sources', 'sweep', sweep)
    step('draft procedures from the NetApp pages the findings link', 'draft', draft)
    step('rewrite drafted procedures whose NetApp page changed', 'refresh', refresh)
    step('approve the drafts that pass the checks', 'promote', promote)
    step('verify procedures against NetApp\'s documentation', 'verify', verify)
    step('verified links still published (weekly)', 'links', links)
    st['finishedAt'] = _now().isoformat()
    _save(p, st)
    return st


class Scheduler:
    """Looks every 6 hours and runs the upkeep when a run is due (default weekly), starting a few minutes after start-up."""

    def __init__(self, base_dir, cfg_loader, interval_hours=168, fetch=None, busy=None, log=print):
        self.base_dir, self.cfg_loader, self.interval, self.fetch, self.busy, self.log = base_dir, cfg_loader, max(6, int(interval_hours)), fetch, busy, log
        self._lock = threading.Lock()
        self._running = False
        self._timer = None

    def running(self):
        return self._running

    def start(self, delay=900):
        self._timer = threading.Timer(delay, self._tick)
        self._timer.daemon = True
        self._timer.start()

    def stop(self):
        if self._timer:
            self._timer.cancel()

    def _tick(self):
        try:
            cfg = self.cfg_loader() or {}
            if cfg.get('upkeepEnabled', True) and due(self.base_dir, self.interval):
                self.run_now(sync=True)
        finally:
            self._timer = threading.Timer(6 * 3600, self._tick)
            self._timer.daemon = True
            self._timer.start()

    def run_now(self, sync=False, force_links=False):
        with self._lock:
            if self._running:
                return {'started': False, 'reason': 'already running'}
            self._running = True

        def work():
            try:
                run(self.base_dir, cfg=self.cfg_loader() or {}, fetch=self.fetch, log=self.log, busy=self.busy, force_links=force_links)
            except Exception as e:
                self.log(f'  [UPKEEP] Upkeep failed: {type(e).__name__}: {e}')
            finally:
                self._running = False
        if sync:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()
        return {'started': True}
