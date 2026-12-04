import os, ssl, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import library_updater as lu  # noqa: E402


class TlsBundle(unittest.TestCase):
    def test_the_shipped_public_roots_are_loaded_by_default(self):
        self.assertTrue(os.path.exists(os.path.join(ROOT, 'reference', 'cacert.pem')))
        self.assertGreater(len(lu.default_ctx().get_ca_certs()), len(ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).get_ca_certs()) + 50)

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
