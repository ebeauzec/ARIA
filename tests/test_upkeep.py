"""tools/upkeep.py: the built-in upkeep job (sweep, procedure approval and verification, weekly link check) and its scheduler. No network."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import upkeep  # noqa: E402


def steps(calls, removed=None):
    def mk(name, note):
        return lambda: calls.append(name) or note
    return {'sweep': mk('sweep', '3 page(s) read'), 'draft': mk('draft', 'nothing to draft'), 'refresh': mk('refresh', 'no drafted procedure has a changed source page'), 'promote': mk('promote', 'no draft to approve'), 'verify': mk('verify', 'all verified'),
            'links': (lambda: calls.append('links') or 'ok') if removed is None else None}


class UpkeepTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(self.d.name, 'data'))

    def tearDown(self):
        self.d.cleanup()

    def test_a_run_records_every_step_and_a_failed_step_does_not_stop_the_rest(self):
        calls = []
        s = steps(calls)
        s['promote'] = lambda: 1 / 0
        st = upkeep.run(self.d.name, steps=s, log=lambda *_a: None)
        self.assertEqual(calls, ['sweep', 'draft', 'refresh', 'verify', 'links'])
        self.assertEqual([x['ok'] for x in st['steps']], [True, True, True, False, True, True])
        self.assertIn('ZeroDivisionError', st['steps'][3]['note'])
        saved = upkeep.status(self.d.name)
        self.assertEqual(len(saved['steps']), 6)
        self.assertTrue(saved['finishedAt'])

    def test_due_is_weekly_and_a_new_installation_is_due(self):
        self.assertTrue(upkeep.due(self.d.name))
        upkeep.run(self.d.name, steps=steps([]), log=lambda *_a: None)
        self.assertFalse(upkeep.due(self.d.name, 168))
        self.assertTrue(upkeep.due(self.d.name, 168, now=datetime.now(timezone.utc) + timedelta(days=8)))

    def test_the_link_check_runs_once_a_week_unless_forced(self):
        import published_links as pl
        calls = []
        real = pl.verify
        pl.verify = lambda log=print, fetch=None, pause=0.25: calls.append(1) or []
        try:
            s = {'sweep': lambda: 'x', 'promote': lambda: 'x', 'verify': lambda: 'x'}
            t0 = datetime(2026, 10, 18, tzinfo=timezone.utc)
            upkeep.run(self.d.name, steps=s, now=t0, log=lambda *_a: None)
            st = upkeep.run(self.d.name, steps=s, now=t0 + timedelta(days=3), log=lambda *_a: None)
            self.assertEqual(len(calls), 1)
            self.assertIn('skipped', st['steps'][-1]['note'])
            upkeep.run(self.d.name, steps=s, now=t0 + timedelta(days=8), log=lambda *_a: None)
            self.assertEqual(len(calls), 2)
            upkeep.run(self.d.name, steps=s, now=t0 + timedelta(days=9), force_links=True, log=lambda *_a: None)
            self.assertEqual(len(calls), 3)
        finally:
            pl.verify = real

    def test_a_link_that_is_no_longer_published_becomes_a_review_item_naming_where_it_is_used(self):
        import published_links as pl
        with open(os.path.join(self.d.name, 'app.js'), 'w', encoding='utf-8') as fh:
            fh.write("x = 'https://example.test/site/gone';\n")
        real = pl.verify
        pl.verify = lambda log=print, fetch=None, pause=0.25: ['https://example.test/site/gone']
        try:
            s = {'sweep': lambda: 'x', 'promote': lambda: 'x', 'verify': lambda: 'x'}
            st = upkeep.run(self.d.name, steps=s, log=lambda *_a: None)
        finally:
            pl.verify = real
        self.assertEqual(st['links']['removed'], ['https://example.test/site/gone'])
        self.assertEqual(st['links']['stillUsedIn'], ['app.js'])
        with open(os.path.join(self.d.name, 'data', 'library_update_queue.json'), encoding='utf-8') as fh:
            items = json.load(fh)['items']
        items = list(items.values()) if isinstance(items, dict) else items
        self.assertEqual([i['kind'] for i in items], ['link-check'])
        self.assertIn('app.js', items[0]['detail'])

    def test_the_scheduler_runs_when_due_and_not_twice_at_once(self):
        calls = []
        sch = upkeep.Scheduler(self.d.name, lambda: {'upkeepEnabled': True}, interval_hours=168, log=lambda *_a: None)
        real = upkeep.run
        upkeep.run = lambda *a, **k: calls.append(1)
        try:
            sch._running = True
            self.assertEqual(sch.run_now(sync=True)['started'], False)
            sch._running = False
            self.assertEqual(sch.run_now(sync=True)['started'], True)
            self.assertEqual(calls, [1])
            self.assertFalse(sch.running())
        finally:
            upkeep.run = real


class RouteTests(unittest.TestCase):
    """The server sends only /api/library/... to its library handlers; any other /api/ path is passed on to Active IQ (it answered 404 to the upkeep calls once)."""

    def test_the_front_end_calls_routes_the_server_handles(self):
        root = os.path.dirname(HERE)
        with open(os.path.join(root, 'server.py'), encoding='utf-8') as fh:
            server = fh.read()
        with open(os.path.join(root, 'app.js'), encoding='utf-8') as fh:
            app = fh.read()
        for route in ('/api/library/upkeep/status', '/api/library/upkeep/run'):
            self.assertIn("route == '" + route + "'", server)
            self.assertIn("'" + route + "'", app)
        self.assertNotIn('/api/upkeep/', server + app)


if __name__ == '__main__':
    unittest.main()
