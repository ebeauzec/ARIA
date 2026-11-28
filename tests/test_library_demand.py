"""Library demand report: what the fleet runs that the reference library lacks."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import library_demand as ld  # noqa: E402


class Demand(unittest.TestCase):
    def test_flags_new_lines_and_releases_but_not_hotfixes_or_old_lines(self):
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, 'data'))
            json.dump({'latestByBranch': {'9.15.1': '9.15.1P20', '9.16.1': '9.16.1P16'}}, open(os.path.join(d, 'data', 'derived_reference.json'), 'w'))
            json.dump({'santricity': ['12.10', '12.00', '11.90', '11.9'], 'storagegrid': ['12.1', '11.9']}, open(os.path.join(d, 'data', 'version_catalog.json'), 'w'))
            con = sqlite3.connect(os.path.join(d, 'aiq_cache.db'))
            con.execute('create table reporting_systems (platform text, os_version text)')
            con.executemany('insert into reporting_systems values (?,?)', [('ONTAP', '9.16.1P16HF2'), ('ONTAP', '9.17.1P2'), ('ONTAP', '9.15.1P21'), ('ONTAP', '9.8P21'),
                                                                        ('E-SERIES', '11.90R6'), ('E-SERIES', '12.00.1'), ('STORAGEGRID', '11.90R6'), ('STORAGEGRID', '11.9.0.5')])
            con.commit()
            con.close()
            rows = {r['what']: r for r in ld.report(d)['rows']}
            self.assertIn('ONTAP 9.17.1', rows)                                   # a line the reference has no row for
            self.assertIn('ONTAP 9.15.1P21 (reference stops at 9.15.1P20)', rows)   # a patch above the reference
            self.assertNotIn('ONTAP 9.16.1P16HF2 (reference stops at 9.16.1P16)', rows)   # a hot fix on the newest patch is not a new patch
            self.assertFalse([w for w in rows if w.startswith(('ONTAP 9.8', 'SANtricity', 'StorageGRID'))])   # old lines, 11.90 under StorageGRID is a SANtricity controller
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
