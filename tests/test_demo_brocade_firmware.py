"""Demo fleet: a Brocade FC back-end switch must never carry a Cisco NX-OS style version."""
import os, re, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get('ARIA_APP_JS') or os.path.join(ROOT, 'app.js')


class DemoBrocadeFirmware(unittest.TestCase):
    def test_brocade_has_fos_version(self):
        s = open(APP, encoding='utf-8').read()
        i = s.index('model: platform.includes("IP") ? "Cisco Nexus 9336C-FX2" : "Brocade G620 FC"')
        block = s[i:i + 900]
        fw = re.search(r'firmware: ([^\n]*)', block).group(1)
        self.assertIn('_mcIsIp ?', fw, 'firmware must depend on the switch vendor')
        self.assertIn('"9.2.1"', fw)


if __name__ == '__main__':
    unittest.main()
