"""Active IQ API pages from the Apollo schema: types, fields, arguments and enum values become searchable mirror pages. A small schema stands in for the real one."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import docs_mirror as dm  # noqa: E402
import schema_docs as sd  # noqa: E402

SDL = '''
type Query { """Systems the user can see.""" systems(pageSize: Int): [ONTAPSystem] }
"""An ONTAP system."""
type ONTAPSystem { """OS version of the system.""" osVersion: String  oldField: String @deprecated(reason: "use osVersion") }
enum SystemState { """Active and reporting.""" ACTIVE INACTIVE }
'''


class Docs(unittest.TestCase):
    def test_pages_are_written_and_searchable_and_kept_out_of_the_page_count(self):
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, 'data'))
            open(os.path.join(d, 'data', 'aiq_schema.graphql'), 'w', encoding='utf-8').write(SDL)
            self.assertEqual(sd.build(d), 3)
            con = dm.connect(d)
            hits = [r[0] for r in con.execute("select url from pages_fts where pages_fts match 'osVersion' and section = 'aiq-graphql'")]
            self.assertTrue(any(h.endswith('/ONTAPSystem') for h in hits))
            text = dm.text_of(d, sd.STUDIO + '/ONTAPSystem')
            self.assertIn('OS version of the system.', text)
            self.assertIn('[deprecated: use osVersion]', text)
            self.assertIn('Active and reporting.', dm.text_of(d, sd.STUDIO + '/SystemState'))
            con.close()
            self.assertEqual(sd.build(d), 3)   # rebuilding replaces, not duplicates
            self.assertEqual(dm.status(d)['activeIqApiPages'], 3)
            self.assertEqual(dm.status(d)['mirrored'], 0)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
