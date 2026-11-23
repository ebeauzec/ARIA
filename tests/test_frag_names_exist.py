"""Every _frag("NAME") the server asks for must exist under "fragments" in api_queries.json (a missing one aborted a whole harvest)."""
import json, os, re, unittest
ROOT = os.path.join(os.path.dirname(__file__), '..')


class FragNames(unittest.TestCase):
    def test_all_fragments_defined(self):
        frags = json.load(open(os.path.join(ROOT, 'api_queries.json'), encoding='utf-8'))['fragments']
        src = open(os.path.join(ROOT, 'server.py'), encoding='utf-8').read()
        missing = sorted({n for n in re.findall(r'_frag\("([A-Za-z0-9_]+)"\)', src) if n not in frags})
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main()
