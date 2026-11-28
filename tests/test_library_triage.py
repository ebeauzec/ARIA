"""Automatic triage in the reference updater: a change that is only dates or numbers is closed by the updater, a real change is classed, a non-public KB body is recorded."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import library_updater as lu  # noqa: E402


class Triage(unittest.TestCase):
    def test_classes(self):
        c = lu.classify_change
        self.assertEqual(c(['Updated 12 November 2026'], ['Updated 3 October 2026']), 'trivial')
        self.assertEqual(c(['Release 9.16.1P12 (14 Nov 2026)'], ['Release 9.16.1P11 (3 Oct 2026)']), 'trivial')
        self.assertEqual(c(['Run storage aggregate modify -aggregate x -node y'], ['Run storage aggregate show']), 'command')
        self.assertEqual(c(['Caution: you must not reboot both nodes'], []), 'warning')
        self.assertEqual(c(['New regions are available in Azure'], []), 'text')

    def test_kb_body_not_public_is_recorded_and_closed(self):
        d = tempfile.mkdtemp()
        try:
            item = {'id': 'x', 'status': 'open', 'stubs': [{'id': 'CFBMC-9999', 'url': 'https://kb.example/CFBMC-9999'}]}
            ok = lu._auto_kb(d, item, lambda u: (None, 'HTTP 404'), lambda s: None, '2026-11-28', lambda *a: None)
            self.assertTrue(ok)
            self.assertEqual(item['status'], 'acknowledged')
            self.assertTrue(item['auto'])
            kb = json.load(open(os.path.join(d, 'kb_reviewed.json'), encoding='utf-8'))
            self.assertEqual(kb['reviewed'][0]['id'], 'CFBMC-9999')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_readable_article_or_unknown_prefix_stays_open(self):
        d = tempfile.mkdtemp()
        try:
            body = '<html><body><main>' + '<p>Symptom and cause of the issue are described here in detail. </p>' * 30 + '</main></body></html>'
            a = {'status': 'open', 'stubs': [{'id': 'CFBMC-1', 'url': 'u'}]}
            self.assertFalse(lu._auto_kb(d, a, lambda u: (body, None), lambda s: None, 't', lambda *x: None))
            self.assertEqual(a['status'], 'open')
            b = {'status': 'open', 'stubs': [{'id': 'CONTAP-1', 'url': 'u'}]}
            self.assertFalse(lu._auto_kb(d, b, lambda u: (None, 'HTTP 404'), lambda s: None, 't', lambda *x: None))
            self.assertEqual(b['status'], 'open')
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
