import os, ssl, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import library_updater as lu  # noqa: E402


class TlsBundle(unittest.TestCase):
    def test_the_shipped_public_roots_are_loaded_by_default(self):
        self.assertTrue(os.path.exists(os.path.join(ROOT, 'reference', 'cacert.pem')))
        self.assertGreater(len(lu.default_ctx().get_ca_certs()), len(ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).get_ca_certs()) + 50)

    def test_the_bundle_is_read_by_python_not_opened_by_openssl_by_path(self):
        # OpenSSL opening reference/cacert.pem by path blocked for good on a project folder kept on a cloud drive: every fetch of the library sweep hung
        calls = []
        real = ssl.SSLContext.load_verify_locations

        def spy(self, *a, **k):
            calls.append(k)
            return real(self, *a, **k)
        ssl.SSLContext.load_verify_locations = spy
        try:
            ctx = lu.default_ctx()
        finally:
            ssl.SSLContext.load_verify_locations = real
        self.assertTrue(calls)
        self.assertTrue(all('cafile' not in k for k in calls), calls)
        self.assertGreater(len(ctx.get_ca_certs()), 100)

    def test_the_server_and_the_diagnostic_do_not_open_the_bundle_by_path_either(self):
        for rel in ('server.py', os.path.join('tools', 'tls_diag.py')):
            src = open(os.path.join(ROOT, rel), encoding='utf-8').read()
            self.assertNotIn('load_verify_locations(cafile=str(SCRIPT_DIR', src, rel)
            self.assertNotIn('load_verify_locations(cafile=BUNDLE)', src, rel)

    def test_an_untrusted_certificate_is_explained(self):
        class E(Exception):
            reason = '[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate'
        import urllib.request
        real = urllib.request.urlopen
        urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(E('[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed'))
        try:
            _, err = lu.http_get('https://docs.netapp.com/x')
        finally:
            urllib.request.urlopen = real
        self.assertIn('tls_diag', err)


if __name__ == '__main__':
    unittest.main()
