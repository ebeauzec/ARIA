import json, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import app_updater as au  # noqa: E402
import library_updater as lu  # noqa: E402


def g(cwd, *a):
    r = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=ci' + chr(64) + 'invalid', '-c', 'core.autocrlf=false', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=' + os.devnull] + list(a), cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(a) + ': ' + r.stderr)


class UpdateCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.remote, self.work, self.clone = os.path.join(t, 'remote.git'), os.path.join(t, 'work'), os.path.join(t, 'clone')
        g(t, 'init', '--bare', '-b', 'main', self.remote)
        os.makedirs(self.work)
        g(self.work, 'init', '-b', 'main')
        open(os.path.join(self.work, 'a.txt'), 'w').write('1')
        g(self.work, 'add', '.'); g(self.work, 'commit', '-m', 'one'); g(self.work, 'remote', 'add', 'origin', self.remote); g(self.work, 'push', 'origin', 'main')
        g(t, 'clone', self.remote, self.clone)

    def tearDown(self):
        self.tmp.cleanup()

    def _push(self, name='b.txt'):
        open(os.path.join(self.work, name), 'w').write('2')
        g(self.work, 'add', '.'); g(self.work, 'commit', '-m', 'two'); g(self.work, 'push', 'origin', 'main')

    def test_current_then_updated(self):
        self.assertEqual(au.check(self.clone, log=lambda m: None)['state'], 'current')
        self._push()
        st = au.check(self.clone, log=lambda m: None)
        self.assertEqual(st['state'], 'updated')
        self.assertTrue(os.path.exists(os.path.join(self.clone, 'b.txt')))
        self.assertFalse(st['restartNeeded'])

    def test_program_file_change_asks_for_a_restart(self):
        self._push('server.py')
        self.assertTrue(au.check(self.clone, log=lambda m: None)['restartNeeded'])

    def test_check_mode_does_not_pull_and_local_changes_block(self):
        self._push()
        st = au.check(self.clone, mode='check', log=lambda m: None)
        self.assertEqual((st['state'], st['behind']), ('available', 1))
        self.assertFalse(os.path.exists(os.path.join(self.clone, 'b.txt')))
        open(os.path.join(self.clone, 'a.txt'), 'w').write('changed')
        self.assertEqual(au.check(self.clone, log=lambda m: None)['state'], 'blocked')
        self.assertEqual(open(os.path.join(self.clone, 'a.txt')).read(), 'changed')

    def test_a_copy_without_git_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(au.check(d, log=lambda m: None)['state'], 'not-a-checkout')


class EmptyAsOf(unittest.TestCase):
    def test_items_first_seen_before_the_empty_date_are_resolved(self):
        with tempfile.TemporaryDirectory() as d:
            json.dump({'ids': {}, 'signatures': [], 'emptyAsOf': '2026-12-04'}, open(os.path.join(d, lu.RESOLVED_NAME), 'w'))
            q = {'a': {'status': 'open', 'firstSeen': '2026-10-27'}, 'b': {'status': 'open', 'firstSeen': '2026-12-05'}}
            lu.apply_resolved(d, q)
            self.assertEqual((q['a']['status'], q['b']['status']), ('acknowledged', 'open'))


if __name__ == '__main__':
    unittest.main()
