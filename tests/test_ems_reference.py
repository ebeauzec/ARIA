import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import ems_reference as er  # noqa: E402

PAGE = """# x events

## callhome.nvram.cecc

Severity

ERROR

Description

Something happens here.

Corrective Action

Use the "system environment sensors show -hidden true" cluster shell command to view the count. Contact NetApp technical support for further assistance.

Syslog Message

Call home for %s.

## nvram.battery.chargeFET.off

Severity

ERROR

Description

The charge FET is off.

Corrective Action

None.

Syslog Message

Off.
"""


class T(unittest.TestCase):
    def test_events_severity_and_action_are_read_per_event(self):
        ev = er.parse_page(PAGE)
        self.assertEqual([e[0] for e in ev], ['callhome.nvram.cecc', 'nvram.battery.chargeFET.off'])
        self.assertEqual(ev[0][1], 'ERROR')
        self.assertIn('Contact NetApp technical support', ev[0][2])
        self.assertNotIn('Description', ev[0][2])

    def test_the_record_holds_facts_and_none_of_netapps_wording(self):
        n, s, a = er.parse_page(PAGE)[0]
        r = er.record(n, s, a, 'https://docs.netapp.com/us-en/ontap-ems/x.html')
        self.assertEqual(r['commands'], ['system environment sensors show -hidden true'])
        self.assertTrue(r['contactSupport'])
        self.assertNotIn('Something happens', str(r))
        self.assertNotIn('view the count', str(r))

    def test_no_action_is_recorded(self):
        n, s, a = er.parse_page(PAGE)[1]
        self.assertTrue(er.record(n, s, a, 'u').get('noAction'))

    def test_an_older_release_is_stored_as_what_it_changes(self):
        latest = {'a.b': {'severity': 'ERROR', 'url': 'u/a', 'commands': ['x show']}, 'c.d': {'severity': 'NOTICE', 'url': 'u/c'}, 'e.f': {'severity': 'ALERT', 'url': 'u/e'}}
        old = {'a.b': {'severity': 'ERROR', 'url': 'v/a', 'commands': ['x show']},               # same fact, other page address: not a change
               'c.d': {'severity': 'ERROR', 'url': 'v/c'},                                       # severity differs
               'g.h': {'severity': 'INFORMATIONAL', 'url': 'v/g'}}                               # only in the old release
        c = er.compress(latest, old)
        self.assertEqual(sorted(c['changed']), ['c.d', 'g.h'])
        self.assertNotIn('url', c['changed']['c.d'])
        self.assertEqual(c['absent'], ['e.f'])

    def test_steps_use_the_release_the_system_runs(self):
        import shutil, subprocess, json, re
        node = shutil.which('node')
        if not node:
            self.skipTest('node not installed')
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app.js'), encoding='utf-8').read()
        a = src.index('function _emsFor(sys)')
        b = src.index('function _specificFallback(risk, sys)')
        table = {'docVersion': '9.19.1', 'events': {'a.b': {'severity': 'ERROR', 'url': 'https://x/us-en/ontap-ems/a.html', 'commands': ['storage show']}, 'e.f': {'severity': 'ALERT', 'url': 'https://x/us-en/ontap-ems/e.html'}},
                 'releases': {'9.16.1': {'urlBase': 'ontap-ems-9161', 'changed': {'a.b': {'severity': 'NOTICE'}}, 'absent': ['e.f']}}}
        js = ('var state = ' + json.dumps({'ems_events': table['events'], 'ems_docVersion': table['docVersion'], 'ems_releases': table['releases']}) + ';\n' + src[a:b] +
              'const t = "a.b e.f";\nconsole.log(JSON.stringify(["9.19.1P2", "9.16.1P4", "9.17.1", "9.14.1P3", ""].map(v => _emsNotes(t, {ontapVersion: v}))));')
        out = subprocess.run([node, '-e', js], capture_output=True, text=True, timeout=30).stdout
        r = json.loads(out)
        self.assertEqual(len(r[0]), 2)                                           # the table's own release: both events
        self.assertEqual(len(r[1]), 1)                                           # 9.16.1: e.f is not documented there
        self.assertIn('severity notice', r[1][0])
        self.assertIn('ontap-ems-9161/a.html', r[1][0])
        self.assertNotIn('storage show', r[1][0])                                # the command comes from the latest page only
        self.assertEqual(r[2], [])                                               # 9.17.1 is not in the table: no step
        self.assertEqual(r[3], [])
        self.assertEqual(r[4], [])


if __name__ == '__main__':
    unittest.main()
