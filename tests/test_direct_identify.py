"""A direct source typed with an address only: the type is found, the system's own name replaces the label, and the same system under two addresses is one."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "dev"))
import direct_collect as dcol  # noqa: E402
import direct_identify as di  # noqa: E402
import direct_store as ds  # noqa: E402
from direct_sim import Sim  # noqa: E402

OPTS = {"scheme": "http", "sleep": lambda s: None, "read_timeout": 3, "retries": 0}


class AutoSource(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.store = ds.Store(os.path.join(self.d, "a.db"), os.path.join(self.d, "c.json"))
        self.sims = []

    def tearDown(self):
        for s in self.sims:
            s.stop()

    def sim(self, kind, **kw):
        s = Sim(kind, **kw).start()
        self.sims.append(s)
        return s

    def add(self, sim, host="127.0.0.1", label=""):
        fields = {"api_token": sim.token} if sim.kind in ("fa", "fb") else {"username": sim.user, "password": sim.password}
        self.store.set_credential("c-" + sim.kind, fields)
        _, sid = self.store.upsert_source({"vendor": "auto", "host": host, "port": sim.port, "credential": "c-" + sim.kind, "label": label, "tls": "insecure"})
        return self.store.source(sid)

    def test_each_type_is_found_from_the_address(self):
        for kind, vendor in (("fa", "pure"), ("ontap", "ontap"), ("grid", "storagegrid"), ("eseries", "santricity")):
            src = self.add(self.sim(kind))
            r = dcol.collect_one(self.store, src, **OPTS)
            row = self.store.source(src["id"])
            self.assertTrue(r["ok"], (kind, r))
            self.assertEqual(row["vendor"], vendor, kind)
            self.assertTrue(row["identity_key"].startswith(("pure:", "ontap:", "storagegrid:", "eseries:")) or kind == "grid", (kind, row["identity_key"]))
            self.assertNotEqual(row["label"], "127.0.0.1", kind)   # the system's own name, not the typed address

    def test_a_typed_label_is_kept(self):
        src = self.add(self.sim("ontap"), label="Our cluster")
        dcol.collect_one(self.store, src, **OPTS)
        self.assertEqual(self.store.source(src["id"])["label"], "Our cluster")

    def test_wrong_password_is_reported_after_the_type_is_known(self):
        sim = self.sim("ontap")
        self.store.set_credential("bad", {"username": "x", "password": "y"})
        _, sid = self.store.upsert_source({"vendor": "auto", "host": "127.0.0.1", "port": sim.port, "credential": "bad", "tls": "insecure"})
        r = dcol.collect_one(self.store, self.store.source(sid), **OPTS)
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"]["kind"], "auth")
        self.assertEqual(self.store.source(sid)["vendor"], "ontap")

    def test_not_a_known_system_and_nothing_listening(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
            do_POST = do_GET
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            res = di.identify({"host": "127.0.0.1", "port": srv.server_address[1], "tls": "insecure"}, {"username": "u", "password": "p"}, **OPTS)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"]["kind"], "unknown-array")
        res = di.identify({"host": "127.0.0.1", "port": 1, "tls": "insecure"}, {}, **OPTS)
        self.assertFalse(res["ok"])
        self.assertIn(res["error"]["kind"], ("refused", "timeout", "network"))

    def test_the_same_system_under_two_addresses_is_one(self):
        sim = self.sim("ontap")
        a = self.add(sim, host="127.0.0.1")
        b = self.add(sim, host="localhost")
        self.assertNotEqual(a["id"], b["id"])
        dcol.collect_one(self.store, a, **OPTS)
        dcol.collect_one(self.store, self.store.source(b["id"]), **OPTS)
        keep, dup = self.store.primary_ids()
        self.assertEqual(len(keep), 1)
        self.assertEqual(len(dup), 1)

    def test_a_known_type_still_works_and_adopts_an_automatic_row(self):
        sim = self.sim("ontap")
        src = self.add(sim)
        self.assertEqual(self.store.upsert_source({"vendor": "ontap", "host": "127.0.0.1", "port": sim.port, "credential": "c-ontap"})[1], src["id"])
        self.assertEqual(self.store.source(src["id"])["vendor"], "ontap")

    def test_old_database_gets_the_new_columns(self):
        import sqlite3
        p = os.path.join(self.d, "old.db")
        db = sqlite3.connect(p)
        db.execute("CREATE TABLE direct_sources (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT, vendor TEXT, host TEXT, port INTEGER, customer TEXT, site TEXT, credential TEXT, tls TEXT, pin TEXT, ca_file TEXT, enabled INTEGER, tags TEXT, notes TEXT, added_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (vendor, host, port))")
        db.commit()
        db.close()
        st = ds.Store(p, os.path.join(self.d, "c2.json"))
        self.assertEqual(st.upsert_source({"vendor": "auto", "host": "h1"})[0], "added")


class Details(unittest.TestCase):
    def test_grid_key_falls_back_to_node_names(self):
        pl = {"identity": {"product": "StorageGRID", "name": "x"}, "nodes": [{"name": "grid-node-a"}, {"name": "grid-node-b"}]}
        a = di.resolved_from_payload("storagegrid", pl, {"host": "192.0.2.1"})
        b = di.resolved_from_payload("storagegrid", pl, {"host": "192.0.2.9"})
        self.assertTrue(a["key"].startswith("storagegrid:") and a["key"] == b["key"])

    def test_certificate_expiry_is_read_from_the_pem(self):
        import direct_storagegrid as dg
        try:
            from cryptography import x509
            from cryptography.x509.oid import NameOID
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ImportError:
            self.skipTest("cryptography not installed")
        import datetime as d
        k = rsa.generate_private_key(65537, 2048)
        n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "t")])
        c = x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(1).not_valid_before(d.datetime(2024, 1, 1)).not_valid_after(d.datetime(2031, 5, 6)).sign(k, hashes.SHA256())
        one_line = c.public_bytes(serialization.Encoding.PEM).decode().replace(chr(10), "")
        self.assertTrue(dg._pem_expiry({"serverCertificateEncoded": one_line}).startswith("2031-05-06"))
        self.assertIsNone(dg._pem_expiry({}))


if __name__ == "__main__":
    unittest.main()
