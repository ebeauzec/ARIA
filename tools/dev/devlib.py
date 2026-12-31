"""Shared helpers for the development scripts in this folder: start/stop a test server, open the fleet in a browser, run node.

Nothing here is used by AutoTAM itself. Outputs go to data/dev/ (git-ignored; it sits in the shared folder, so another workstation sees them too, but treat them as
scratch). Customer names are never written in these scripts: pass them on the command line.

Rules the helpers keep (they come from hard lessons, see the handoff notes):
  * the test server runs on port 8091 only, one at a time, with authentication off, and is stopped by the PID it was started with, never by name;
  * the page is opened with the 'what's new' modal suppressed, and waited for until the fleet is loaded.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, 'data', 'dev')
PORT = int(os.environ.get('ARIA_DEV_PORT', 8091))
URL = f'http://127.0.0.1:{PORT}/'
PIDFILE = os.path.join(OUT, 'server.pid' if PORT == 8091 else 'server_%d.pid' % PORT)   # one pid file per port, so a second server never overwrites the first one's


def version():
    with open(os.path.join(ROOT, 'version.json'), encoding='utf-8') as fh:
        return json.load(fh)['version']


def port_open():
    try:
        urllib.request.urlopen(URL, timeout=2).read(1)
        return True
    except Exception:
        return False


def start_server(wait=150):
    """Start server.py on 8091 (auth off). Returns the PID, or the PID of the one already started by these helpers."""
    os.makedirs(OUT, exist_ok=True)
    if port_open():
        return int(open(PIDFILE).read()) if os.path.exists(PIDFILE) else None
    env = dict(os.environ, ARIA_AUTH='none', ARIA_PORT=str(PORT), ARIA_NO_AUTO_HARVEST='1')   # the test server shares the data folder and the token: it must never harvest
    log = open(os.path.join(OUT, 'server.log'), 'w')
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], cwd=ROOT, env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=(0x08000000 if os.name == 'nt' else 0))   # no console window on Windows
    with open(PIDFILE, 'w') as fh:
        fh.write(str(p.pid))
    t0 = time.time()
    while time.time() - t0 < wait:
        if port_open():
            return p.pid
        time.sleep(1)
    raise RuntimeError('the test server did not answer on port %d in %d s; see data/dev/server.log' % (PORT, wait))


def _pid_alive(pid):
    """Whether a process with this PID exists right now (not necessarily server.py -- just that the PID is taken)."""
    if os.name == 'nt':
        r = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid], capture_output=True, text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def stop_server():
    """Stop the server these helpers started, by its PID. Does nothing to any other process.
    Returns True once it is confirmed gone (or was never running). Returns False when the kill was attempted but
    the process is still alive afterwards -- in that case the pidfile is kept, not deleted, so orphans() can still
    find and report it; a caller that used to treat 'no pidfile' and 'still running' the same way silently lost
    track of a process a failed taskkill left behind (seen once: a stray server kept a port busy with nothing left
    to say which PID owned it)."""
    if not os.path.exists(PIDFILE):
        return True
    pid = int(open(PIDFILE).read())
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(pid), '/F', '/T'], capture_output=True)
        else:
            os.kill(pid, 15)
    except Exception:
        pass
    t0 = time.time()
    while port_open() and time.time() - t0 < 20:   # the next start must not find the dying server still answering on the port (it then loads half a page)
        time.sleep(0.3)
    if port_open() or _pid_alive(pid):
        return False
    os.remove(PIDFILE)
    return True


def orphans():
    """Every data/dev/server*.pid file whose PID is still a running process. Report-only -- it never kills anything:
    a process another script is legitimately still using looks the same as one stop_server() failed to stop, so only
    a person (or the script that started it) can tell them apart. Returns [{'port': int, 'pid': int, 'pidfile': str}]."""
    out = []
    if not os.path.isdir(OUT):
        return out
    for fn in sorted(os.listdir(OUT)):
        m = re.fullmatch(r'server(?:_(\d+))?\.pid', fn)
        if not m:
            continue
        path = os.path.join(OUT, fn)
        try:
            pid = int(open(path).read().strip())
        except Exception:
            continue
        if _pid_alive(pid):
            out.append({'port': int(m.group(1)) if m.group(1) else 8091, 'pid': pid, 'pidfile': path})
    return out


def open_fleet(pw, min_systems=100, settle=12000, width=1400, height=1000, timeout=600000):
    """(browser, page) with the fleet loaded. Needs `pip install playwright` and `playwright install chromium`.
    timeout (ms) is generous by default: this page load competes with other dev-server instances the caller may be
    running alongside it (release.py's gate runs three at once), and a real fleet of 1000+ systems takes a lot longer
    to settle under that contention than it does alone -- a tight timeout here failed release.py's gate though the
    page was still loading, not stuck."""
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={'width': width, 'height': height})
    ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % version())
    pg = ctx.new_page()
    pg.goto(URL)
    pg.wait_for_function('window.state && state.systems && state.systems.length > %d' % min_systems, timeout=timeout)
    pg.wait_for_timeout(settle)
    pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
    return b, pg


def node_available():
    try:
        return subprocess.run(['node', '--version'], capture_output=True, text=True).returncode == 0
    except OSError:
        return False
