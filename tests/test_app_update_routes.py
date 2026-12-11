"""The app updater's status route answers (it used to fall through to a NetApp proxy path and return 404 on every page load). Starts a private server on an empty data folder."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8797
class AppUpdateRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='upd_'); os.makedirs(os.path.join(cls.tmp, 'data'))
        env = dict(os.environ, ARIA_AUTH='none', ARIA_PORT=str(PORT), ARIA_NO_AUTO_HARVEST='1', ARIA_DATA_DIR=cls.tmp)
        cls.p = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        for _ in range(90):
            try: urllib.request.urlopen('http://127.0.0.1:%d/api/sync-status' % PORT, timeout=2).read(1); break
            except Exception: time.sleep(1)
    @classmethod
    def tearDownClass(cls):
        cls.p.terminate(); time.sleep(1); shutil.rmtree(cls.tmp, ignore_errors=True)
    def test_update_status_answers_with_json(self):
        r = urllib.request.urlopen('http://127.0.0.1:%d/api/app/update-status' % PORT, timeout=20)
        self.assertEqual(r.status, 200)
        d = json.loads(r.read().decode('utf-8'))
        self.assertIn('scheduled', d); self.assertIn('running', d)
if __name__ == '__main__':
    unittest.main()
