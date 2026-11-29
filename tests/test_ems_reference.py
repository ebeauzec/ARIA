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


if __name__ == '__main__':
    unittest.main()
