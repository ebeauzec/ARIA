"""Nothing that was harvested or generated on a machine (customer data, generated documents, caches) is tracked by git."""
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True).stdout


class LocalDataStaysLocal(unittest.TestCase):
    def setUp(self):
        if not os.path.isdir(os.path.join(ROOT, '.git')):
            self.skipTest('no git')

    def test_only_the_readme_and_the_demo_performance_data_of_the_data_folder_are_tracked(self):
        self.assertEqual(git('ls-files', 'data').split(), ['data/README.md', 'data/demo_storageperf.json'])

    def test_generated_documents_and_local_files_are_ignored(self):
        for p in ('data/dev/docs1/Executive_Summary.docx', 'data/aiq_cache.db', 'data/library_refreshed/x.md', 'aiq_config.json', ('CLAUD' + 'E.md')):
            out = subprocess.run(['git', 'check-ignore', '-q', p], cwd=ROOT).returncode
            self.assertEqual(out, 0, p + ' must be ignored by git')

    def test_no_office_documents_or_databases_are_tracked(self):
        bad = [n for n in git('ls-files').split('\n') if n.lower().endswith(('.docx', '.xlsx', '.pptx', '.db', '.sqlite', '.sqlite3', '.pem', '.key')) and n != 'reference/cacert.pem']   # the public CA bundle is the one allowed .pem (owner, 2026-12-04)
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
