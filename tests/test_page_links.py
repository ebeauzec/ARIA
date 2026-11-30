"""Exact-id links from a finding to the public NetApp page that carries the id (tools/page_links.py and _pageLinkSteps in app.js)."""
import json
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import page_links as pl  # noqa: E402


class T(unittest.TestCase):
    def test_the_id_is_read_from_the_title_or_the_address_and_nothing_else(self):
        self.assertEqual(pl.kb_key('CONTAP-399814: Restrict fsxadmin Permissions', 'https://kb.netapp.com/x'), 'CONTAP-399814')
        self.assertEqual(pl.kb_key('Restrict fsxadmin Permissions', 'https://kb.netapp.com/Cloud/CONTAP_399814__Restrict_fsxadmin'), 'CONTAP-399814')
        self.assertEqual(pl.kb_key('How to restrict permissions', 'https://kb.netapp.com/Cloud/How_to_restrict_permissions'), '')      # similar words are not an id
        self.assertEqual(pl.kb_key('CVE-2026-48710 Vulnerability on NetApp Console Agent Container', 'https://kb.netapp.com/x'), 'CVE-2026-48710')   # a CVE is keyed whole, never as 'CVE-2026'
        self.assertEqual(pl.kb_key('Detected on Connector', 'https://kb.netapp.com/Cloud/CVE-2000-0649_detected_on_Connector'), 'CVE-2000-0649')
        self.assertEqual(pl.tr_key('TR4733: SnapMirror synchronous configuration and best practices'), 'TR-4733')
        self.assertEqual(pl.tr_key('Bring your VMware estate to AWS'), '')

    def test_a_finding_gets_a_pointer_only_for_an_id_in_the_table(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node not installed')
        src = open(os.path.join(ROOT, 'app.js'), encoding='utf-8').read()
        a = src.index('function _pageLinkSteps(risk, nextNo)')
        b = src.index('// The EMS table holds the current release')
        links = {'kb': {'CFBMC-10251': {'t': 'Example article', 'u': 'https://kb.netapp.com/x/CFBMC_10251'}}, 'tr': {'TR-4733': {'t': 'TR4733: Example', 'u': 'https://www.netapp.com/pdf.html?item=/media/17174-tr4733.pdf'}}}
        js = ('var state = ' + json.dumps({'page_links': links}) + ';\n' + src[a:b] +
              'console.log(JSON.stringify([_pageLinkSteps({description: "Bug CFBMC-10251 seen; see TR-4733", riskDetail: "SG 6060 and CONTAP-999999"}, 3),'
              ' _pageLinkSteps({description: "No ids here"}, 1), _pageLinkSteps({description: "CFBMC-10251"}, 0)]));')
        out = subprocess.run([node, '-e', js], capture_output=True, text=True, timeout=30).stdout
        r = json.loads(out)
        self.assertEqual(len(r[0]), 2)
        self.assertTrue(r[0][0].startswith('3. NetApp knowledge-base article CFBMC-10251, "Example article": https://kb.netapp.com/'))
        self.assertTrue(r[0][1].startswith('4. NetApp technical report TR-4733'))
        self.assertNotIn('CONTAP-999999', ' '.join(r[0]))              # an id the table does not hold is not linked
        # a CVE id is not cut into 'CVE-2026': only the whole id can link, and only when the table holds it
        js2 = ('var state = ' + json.dumps({'page_links': {'kb': {'CVE-2026': {'t': 'Other CVE', 'u': 'https://kb.netapp.com/x/other'}, 'CVE-2026-98432': {'t': 'This CVE', 'u': 'https://kb.netapp.com/x/this'}}, 'tr': {}}}) + ';' + chr(10) + src[a:b] +
               'console.log(JSON.stringify([_pageLinkSteps({description: "CVE-2026-11111 Linux Kernel"}, 0), _pageLinkSteps({description: "CVE-2026-98432 Linux Kernel"}, 0)]));')
        c = json.loads(subprocess.run([node, '-e', js2], capture_output=True, text=True, timeout=30).stdout)
        self.assertEqual(c[0], [])
        self.assertEqual(len(c[1]), 1)
        self.assertIn('CVE-2026-98432', c[1][0])
        self.assertEqual(r[1], [])
        self.assertFalse(r[2][0][0].isdigit())                          # nextNo 0: plain lines for the general plan, which numbers them itself


if __name__ == '__main__':
    unittest.main()
