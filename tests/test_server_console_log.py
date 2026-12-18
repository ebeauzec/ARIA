"""server.py's console log (data/server_console.log) is what tells a session why the server stopped. It must not be
truncated on every start: that was destroying the only trace of a crash the moment the server restarted. Real
incident: the server exited, server_console.log showed nothing because the next start had already wiped it.
Real fix: append across restarts (each with a [START] marker), still capping growth so it isn't unbounded forever."""
import importlib
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class ServerConsoleLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["ARIA_DATA_DIR"] = self.tmp
        os.environ["ARIA_CONSOLE_LOG"] = "1"
        os.environ["ARIA_NO_AUTO_HARVEST"] = "1"
        self._stdout, self._stderr = sys.stdout, sys.stderr
        global S
        if "server" in sys.modules:
            del sys.modules["server"]
        import server as S  # noqa: F401,E402

    def tearDown(self):
        sys.stdout, sys.stderr = self._stdout, self._stderr
        for k in ("ARIA_DATA_DIR", "ARIA_CONSOLE_LOG", "ARIA_NO_AUTO_HARVEST"):
            os.environ.pop(k, None)

    def _log_path(self):
        return os.path.join(self.tmp, "data", "server_console.log")

    def test_a_restart_appends_instead_of_wiping_the_previous_run(self):
        os.makedirs(os.path.join(self.tmp, "data"), exist_ok=True)
        S._install_console()
        print("Traceback (most recent call last): something broke in the first run", flush=True)
        sys.stdout, sys.stderr = self._stdout, self._stderr  # undo this run's tee before simulating the next start

        S._install_console()
        print("second run started fine", flush=True)
        sys.stdout, sys.stderr = self._stdout, self._stderr

        content = open(self._log_path(), encoding="utf-8").read()
        self.assertIn("something broke in the first run", content)
        self.assertIn("second run started fine", content)
        self.assertEqual(content.count("[START]"), 2)

    def test_an_oversized_log_is_reset_instead_of_growing_forever(self):
        os.makedirs(os.path.join(self.tmp, "data"), exist_ok=True)
        with open(self._log_path(), "w", encoding="utf-8") as f:
            f.write("x" * (6 * 1024 * 1024))
        S._install_console()
        print("after reset", flush=True)
        sys.stdout, sys.stderr = self._stdout, self._stderr

        content = open(self._log_path(), encoding="utf-8").read()
        self.assertNotIn("xxxxxxxxxx", content)
        self.assertIn("after reset", content)


if __name__ == "__main__":
    unittest.main()
