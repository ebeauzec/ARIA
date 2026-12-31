"""devlib.stop_server() must not lose track of a dev-server process it failed to kill: it used to delete the pidfile
unconditionally, so a taskkill failure (seen once this session, a stray port-8091 process with no pidfile left to
find it by) left an orphan with no record anywhere. Now the pidfile is kept when the process is still alive after
the kill attempt, and devlib.orphans() reports every such still-alive pidfile. No real server.py or Playwright needed:
this exercises the pidfile/process bookkeeping only, against a real throwaway subprocess standing in for a stuck server."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "dev"))
import devlib  # noqa: E402


class DevlibOrphansTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="devlib_orphan_test_")
        self._old_out, self._old_pidfile, self._old_port_open = devlib.OUT, devlib.PIDFILE, devlib.port_open
        devlib.OUT = self.tmp
        devlib.PIDFILE = os.path.join(self.tmp, "server_9999.pid")
        devlib.port_open = lambda: False  # the port side of stop_server() is not under test here
        self.proc = None

    def tearDown(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill(); self.proc.wait()
        devlib.OUT, devlib.PIDFILE, devlib.port_open = self._old_out, self._old_pidfile, self._old_port_open

    def _spawn_dummy(self):
        self.proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        time.sleep(0.3)
        return self.proc.pid

    def test_stop_server_keeps_pidfile_when_process_survives(self):
        pid = self._spawn_dummy()
        with open(devlib.PIDFILE, "w") as fh:
            fh.write(str(pid))
        real_run = devlib.subprocess.run
        # only the taskkill (or `kill -15`) attempt is neutered, to simulate a failed kill; tasklist (used by
        # _pid_alive to check whether the process survived) must still run for real.
        devlib.subprocess.run = lambda args, **k: None if 'taskkill' in args[0] else real_run(args, **k)
        try:
            ok = devlib.stop_server()
        finally:
            devlib.subprocess.run = real_run
        self.assertFalse(ok, "stop_server() must report failure when the process is still alive afterwards")
        self.assertTrue(os.path.exists(devlib.PIDFILE), "the pidfile must survive a failed stop, or orphans() has nothing left to find")

    def test_orphans_reports_a_still_alive_pidfile(self):
        pid = self._spawn_dummy()
        with open(devlib.PIDFILE, "w") as fh:
            fh.write(str(pid))
        found = devlib.orphans()
        self.assertTrue(any(o["pid"] == pid and o["port"] == 9999 for o in found), found)

    def test_orphans_ignores_a_dead_pid(self):
        pid = self._spawn_dummy()
        with open(devlib.PIDFILE, "w") as fh:
            fh.write(str(pid))
        self.proc.kill(); self.proc.wait()
        time.sleep(0.3)
        found = devlib.orphans()
        self.assertFalse(any(o["pid"] == pid for o in found), found)

    def test_stop_server_removes_pidfile_once_process_is_gone(self):
        pid = self._spawn_dummy()
        with open(devlib.PIDFILE, "w") as fh:
            fh.write(str(pid))
        self.proc.kill(); self.proc.wait()
        time.sleep(0.3)
        ok = devlib.stop_server()  # the process is already gone: the real taskkill/tasklist calls are harmless here
        self.assertTrue(ok)
        self.assertFalse(os.path.exists(devlib.PIDFILE))


if __name__ == "__main__":
    unittest.main()
