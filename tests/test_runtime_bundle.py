"""The Windows runtime that ships in runtime/win-x64 (tools/dev/build_runtime.py) and the launcher that uses it."""
import os
import re
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PYDIR = os.path.join(ROOT, 'runtime', 'win-x64', 'python')


class RuntimeBundle(unittest.TestCase):
    def test_interpreter_and_packages_are_present(self):
        self.assertTrue(os.path.exists(os.path.join(PYDIR, 'python.exe')))
        site = os.path.join(PYDIR, 'Lib', 'site-packages')
        names = ' '.join(os.listdir(site)).lower()
        for pkg in ('cryptography', 'py7zr'):     # the compiled optional packages named in requirements.txt
            self.assertIn(pkg, names)

    def test_search_path_reaches_the_packages_and_the_app_folder(self):
        pth = [f for f in os.listdir(PYDIR) if f.endswith('._pth')]
        self.assertEqual(len(pth), 1)
        text = open(os.path.join(PYDIR, pth[0]), encoding='utf-8').read().split()
        self.assertIn('Lib\site-packages', text)
        self.assertIn('..\..\..', text)           # without it the embeddable interpreter cannot import server.py's sibling modules
        self.assertIn('import', ' '.join(text))

    def test_launcher_prefers_the_bundled_python_and_has_fallbacks(self):
        bat = open(os.path.join(ROOT, 'start_dashboard.bat'), encoding='utf-8').read()
        self.assertIn('runtime\win-x64\python\python.exe', bat)
        self.assertIn('winget install', bat)
        self.assertIn('.venv', bat)
        self.assertIsNone(re.search(r'\n\s*python server\.py', bat), 'the launcher must start server.py with the chosen interpreter')


if __name__ == '__main__':
    unittest.main()
