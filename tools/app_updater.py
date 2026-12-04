"""Scheduled update check: keeps an installation that was cloned from the repository current, so it also receives the reference data and the procedures written on the
maintainer machine (they travel in the repository: the reference pack, the shipped procedures, the library copy).

What it does, once a day (and on demand): `git fetch`, and when the installation is behind, `git pull --ff-only` (never over local changes), then it takes the reference
pack that came with the new version in. Server code is loaded at start, so when program files changed the status says a restart is needed.
Mode (config `appUpdateMode`): 'apply' (default) fetch and pull, 'check' only report, 'off' do nothing. Only runs in a git checkout; a copy without .git reports that.
Nothing here sends any data of the installation anywhere: the only network call is git talking to the repository the installation was cloned from."""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

STATE_NAME = 'app_update.json'
PROGRAM_FILES = ('server.py', 'app.js', 'decks.js', 'direct.js', 'direct_docs.js', 'direct_adapter.js', 'direct_view.js', 'index_src.html', 'styles.css')


def _now():
    return datetime.now(timezone.utc).isoformat()


def _git(base_dir, *args, timeout=120):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if sys.platform == 'win32' else 0
    r = subprocess.run(['git', '-C', base_dir] + list(args), capture_output=True, text=True, timeout=timeout, creationflags=flags)
    return r.returncode, (r.stdout or '').strip(), (r.stderr or '').strip()


def load_state(base_dir):
    try:
        with open(os.path.join(base_dir, 'data', STATE_NAME), 'r', encoding='utf-8') as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def _save(base_dir, st):
    d = os.path.join(base_dir, 'data')
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, STATE_NAME + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(st, fh, indent=1)
    os.replace(tmp, os.path.join(d, STATE_NAME))


def check(base_dir, mode='apply', branch='main', log=print):
    """One check. Returns the state dict that is also saved to data/app_update.json."""
    st = load_state(base_dir)
    st.update({'checkedAt': _now(), 'mode': mode, 'error': ''})
    if mode == 'off':
        st['state'] = 'off'
        _save(base_dir, st)
        return st
    if not os.path.isdir(os.path.join(base_dir, '.git')):
        st.update({'state': 'not-a-checkout', 'behind': 0, 'message': 'This copy was not cloned from the repository, so it cannot update itself. Download the newer version.'})
        _save(base_dir, st)
        return st
    try:
        rc, out, err = _git(base_dir, 'fetch', '--quiet', 'origin', branch, timeout=180)
        if rc != 0:
            raise RuntimeError(err or out or 'git fetch failed')
        _, head, _ = _git(base_dir, 'rev-parse', 'HEAD')
        _, remote, _ = _git(base_dir, 'rev-parse', 'origin/' + branch)
        _, behind, _ = _git(base_dir, 'rev-list', '--count', 'HEAD..origin/' + branch)
        behind = int(behind or 0)
        st.update({'head': head[:10], 'remote': remote[:10], 'behind': behind})
        if behind == 0:
            st.update({'state': 'current', 'message': 'This installation is up to date.'})
        elif mode == 'check':
            st.update({'state': 'available', 'message': f'{behind} newer commit(s) are available; mode is check only.'})
        else:
            _, dirty, _ = _git(base_dir, 'status', '--porcelain', '--untracked-files=no')
            if dirty:
                st.update({'state': 'blocked', 'message': 'Not updated: files tracked by git have local changes (' + str(len(dirty.splitlines())) + '). Commit or discard them, then update.'})
            else:
                rc, out, err = _git(base_dir, 'pull', '--ff-only', '--quiet', 'origin', branch, timeout=300)
                if rc != 0:
                    raise RuntimeError(err or out or 'git pull failed')
                _, new_head, _ = _git(base_dir, 'rev-parse', 'HEAD')
                _, changed, _ = _git(base_dir, 'diff', '--name-only', head, new_head)
                names = set(changed.splitlines())
                restart = any(n in PROGRAM_FILES or (n.startswith('tools/') and n.endswith('.py')) for n in names)
                imported = ''
                try:
                    tdir = os.path.join(base_dir, 'tools')
                    if tdir not in sys.path:
                        sys.path.insert(0, tdir)
                    import reference_pack as rp
                    seeded, upd = rp.seed_refresh(base_dir)
                    imported = f'{seeded} filled in, {upd} refreshed'
                except Exception as e:   # the pack is also taken in at the next start
                    imported = 'pack import deferred to the next start (' + str(e)[:80] + ')'
                st.update({'state': 'updated', 'behind': 0, 'head': new_head[:10], 'updatedAt': _now(), 'from': head[:10], 'to': new_head[:10], 'filesChanged': len(names),
                           'restartNeeded': restart, 'referencePack': imported,
                           'message': f'Updated from {head[:7]} to {new_head[:7]} ({len(names)} files)' + ('; restart AutoTAM to run the new program code.' if restart else '; reference data taken in.')})
                log('  [UPDATE] ' + st['message'])
    except Exception as e:
        st.update({'state': 'error', 'error': str(e)[:300], 'message': 'Update check failed: ' + str(e)[:200]})
        log('  [UPDATE] ' + st['message'])
    _save(base_dir, st)
    return st


class Scheduler:
    def __init__(self, base_dir, get_config, interval_hours=24, log=print):
        self.base_dir, self.get_config, self.interval, self.log = base_dir, get_config, max(1, interval_hours), log
        self._lock = threading.Lock()
        self._running = False

    def running(self):
        return self._running

    def run_now(self):
        if self._running:
            return {'started': False, 'running': True}
        threading.Thread(target=self._run, daemon=True).start()
        return {'started': True}

    def _run(self):
        with self._lock:
            self._running = True
            try:
                cfg = self.get_config() or {}
                check(self.base_dir, mode=str(cfg.get('appUpdateMode') or 'apply'), branch=str(cfg.get('appUpdateBranch') or 'main'), log=self.log)
            finally:
                self._running = False

    def _loop(self, delay):
        time.sleep(delay)
        while True:
            try:
                last = load_state(self.base_dir).get('checkedAt') or ''
                due = True
                if last:
                    try:
                        due = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() >= self.interval * 3600
                    except ValueError:
                        due = True
                if due:
                    self._run()
            except Exception as e:
                self.log('  [UPDATE] ' + str(e)[:150])
            time.sleep(1800)

    def start(self, delay=120):
        threading.Thread(target=self._loop, args=(delay,), daemon=True).start()
