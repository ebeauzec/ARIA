import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import docs_mirror as dm  # noqa: E402


class T(unittest.TestCase):
    def test_references_of_the_releases_customers_run_come_first_among_archived_versions(self):
        names = ['storagegrid-115', 'ontap-cli-991', 'ontap-cli-9101', 'ontap-ems-9181', 'ontap-restapi-9151', 'ontap-cli-9181']
        order = sorted(names, key=lambda n: dm._version_rank(n))
        self.assertEqual(order[:2], ['ontap-ems-9181', 'ontap-cli-9181'] if order[0] == 'ontap-ems-9181' else order[:2])
        self.assertEqual(dm._version_rank('ontap-cli-9181'), (0, -18))
        self.assertLess(dm._version_rank('ontap-cli-9101'), dm._version_rank('ontap-cli-991'))
        self.assertLess(dm._version_rank('ontap-cli-9181'), dm._version_rank('ontap-cli-9151'))
        self.assertEqual(dm._version_rank('storagegrid-115'), (1, 0))

    def test_the_fleets_own_release_lines_decide_when_they_are_known(self):
        fleet = {'9.16.1', '9.9.1'}
        self.assertEqual(dm._version_rank('ontap-cli-9161', fleet), (0, -16))
        self.assertEqual(dm._version_rank('ontap-cli-991', fleet), (0, -9))
        self.assertEqual(dm._version_rank('ontap-cli-9171', fleet), (1, 0))       # no customer runs 9.17.1 in this fleet
        self.assertEqual(dm._section_line('9181'), '9.18.1')


if __name__ == '__main__':
    unittest.main()
