"""Dark site mode: with it on, no connection leaves the local network; with it off nothing changes."""
import os
import socket
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import dark_site as ds  # noqa: E402


class DarkSiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        ds.install(self.tmp)
        ds.configure(False, [])

    def tearDown(self):
        ds.configure(False, [])

    def test_off_by_default_and_nothing_is_refused(self):
        self.assertFalse(ds.enabled())
        ds._guard(("8.8.8.8", 443))          # no error

    def test_public_address_is_refused_when_on(self):
        ds.configure(True)
        for host in ("8.8.8.8", "93.184.216.34", "2606:4700:4700::1111", "example.com"):
            with self.assertRaises(ds.DarkSiteError):
                ds._guard((host, 443))

    def test_local_network_is_allowed_when_on(self):
        ds.configure(True)
        for host in ("127.0.0.1", "10.1.2.3", "172.16.5.5", "192.168.0.9", "169.254.1.1", "::1", "localhost"):
            ds._guard((host, 443))

    def test_allow_list(self):
        ds.configure(True, ["198.0.113.7"])
        ds._guard(("198.0.113.7", 443))
        with self.assertRaises(ds.DarkSiteError):
            ds._guard(("198.0.113.8", 443))

    def test_the_real_socket_is_guarded(self):
        ds.configure(True)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with self.assertRaises(OSError):
                s.connect(("8.8.8.8", 53))
            self.assertNotEqual(s.connect_ex(("8.8.8.8", 53)), 0)
        finally:
            s.close()

    def test_a_local_server_still_answers_when_on(self):
        ds.configure(True)
        srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
        try:
            c = socket.create_connection(("127.0.0.1", srv.getsockname()[1]), timeout=3)
            c.close()
        finally:
            srv.close()

    def test_setting_is_kept_in_the_data_folder(self):
        ds.configure(True, ["a.example"])
        ds._STATE["enabled"] = False
        ds.install(self.tmp)
        self.assertTrue(ds.enabled())
        self.assertEqual(ds.settings()["allow"], ["a.example"])


if __name__ == "__main__":
    unittest.main()
