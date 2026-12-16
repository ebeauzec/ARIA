"""
test_direct_collection.py - AutoTAM's direct collection from storage systems: the Pure Storage client, the source/credential store, and (as they are added) the
NetApp interfaces and the collector, all against the simulated systems in tools/dev/direct_sim.py.

Everything here is additive: these modules are not loaded by the rest of AutoTAM until a source is configured.

Run via: python tests/run_tests.py  (or directly: python tests/test_direct_collection.py)
"""
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "dev"))
import pure_client as pc  # noqa: E402
import direct_pure as dp  # noqa: E402
import direct_ontap as do  # noqa: E402
import direct_rest as dr  # noqa: E402
import direct_storagegrid as dg  # noqa: E402
import direct_santricity as dsa  # noqa: E402
import direct_api as dapi  # noqa: E402
import direct_store as ds  # noqa: E402
import direct_collect as dcol  # noqa: E402
from direct_sim import Sim  # noqa: E402


def client(sim, **kw):
    kw.setdefault("retries", 2)
    kw.setdefault("sleep", lambda s: None)
    return pc.PureClient("127.0.0.1", kw.pop("token", sim.token), port=sim.port, scheme="http", **kw)


class PureClientTests(unittest.TestCase):
    def test_flasharray_session_and_kind(self):
        s = Sim("fa").start()
        try:
            c = client(s).connect()
            self.assertEqual(c.kind, "flasharray")
            self.assertEqual(c.version, "2.38")
            self.assertTrue(c.session)
            self.assertEqual(c.get("arrays")[0]["os"], "Purity//FA")
            c.logout()
            self.assertIsNone(c.session)
        finally:
            s.stop()

    def test_flashblade_is_found_by_the_login_that_works(self):
        s = Sim("fb").start()
        try:
            c = client(s).connect()
            self.assertEqual(c.kind, "flashblade")
            self.assertEqual(c.version, "2.17")
            self.assertEqual(c.get("arrays")[0]["os"], "Purity//FB")
        finally:
            s.stop()

    def test_wrong_token_is_reported_as_auth(self):
        s = Sim("fa").start()
        try:
            with self.assertRaises(pc.PureError) as cx:
                client(s, token="wrong").connect()
            self.assertEqual(cx.exception.kind, pc.K_AUTH)
        finally:
            s.stop()

    def test_array_without_rest_2_is_api_too_old(self):
        s = Sim("fa", fail={"oldapi": True}).start()
        try:
            with self.assertRaises(pc.PureError) as cx:
                client(s).connect()
            self.assertEqual(cx.exception.kind, pc.K_API_OLD)
        finally:
            s.stop()

    def test_every_page_is_read(self):
        s = Sim("fa", fail={"pages": 5}).start()
        try:
            c = client(s).connect()
            self.assertEqual(len(c.get("volumes")), 25)    # 24 live and one destroyed volume
            self.assertGreaterEqual(sum(1 for m, p in s.log if p.endswith("/volumes")), 5)
        finally:
            s.stop()

    def test_missing_endpoint_is_not_supported_and_does_not_stop_the_rest(self):
        s = Sim("fa", fail={"missing": ["drives"]}).start()
        try:
            c = client(s).connect()
            data, err = c.try_get("drives", default=[])
            self.assertEqual(data, [])
            self.assertEqual(err["kind"], pc.K_NOT_FOUND)
            self.assertEqual(len(c.get("controllers")), 2)
        finally:
            s.stop()

    def test_rate_limit_is_retried(self):
        s = Sim("fa", fail={"ratelimit": 2}).start()
        try:
            c = client(s, retries=3).connect()
            self.assertEqual(c.version, "2.38")
        finally:
            s.stop()

    def test_server_error_is_retried_then_reported(self):
        s = Sim("fa", fail={"server_error": ["alerts"]}).start()
        try:
            c = client(s).connect()
            with self.assertRaises(pc.PureError) as cx:
                c.get("alerts")
            self.assertEqual(cx.exception.kind, pc.K_SERVER)
            self.assertEqual(sum(1 for m, p in s.log if p.endswith("/alerts")), 3)   # the first try and two retries
        finally:
            s.stop()

    def test_an_expired_session_is_renewed(self):
        s = Sim("fa", fail={"expire": 5, "pages": 3}).start()
        try:
            c = client(s).connect()
            self.assertEqual(len(c.get("volumes")), 25)    # 24 live and one destroyed volume
        finally:
            s.stop()

    def test_text_that_is_not_json_is_reported(self):
        s = Sim("fa", fail={"bad_json": ["hosts"]}).start()
        try:
            c = client(s).connect()
            with self.assertRaises(pc.PureError) as cx:
                c.get("hosts")
            self.assertEqual(cx.exception.kind, pc.K_BAD)
        finally:
            s.stop()

    def test_a_closed_port_is_refused(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        c = pc.PureClient("127.0.0.1", "t", port=port, scheme="http", retries=0, sleep=lambda s: None)
        with self.assertRaises(pc.PureError) as cx:
            c.connect()
        self.assertEqual(cx.exception.kind, pc.K_REFUSED)

    def test_a_silent_array_times_out(self):
        s = Sim("fa", fail={"slow": 2}).start()
        try:
            c = pc.PureClient("127.0.0.1", s.token, port=s.port, scheme="http", read_timeout=0.3, retries=0, sleep=lambda x: None)
            with self.assertRaises(pc.PureError) as cx:
                c.connect()
            self.assertEqual(cx.exception.kind, pc.K_TIMEOUT)
        finally:
            s.stop()

    def test_fingerprint_helpers(self):
        fp = pc.fingerprint(b"abc")
        self.assertEqual(len(fp.split(":")), 32)
        self.assertEqual(pc.norm_fingerprint(fp.upper()), pc.norm_fingerprint(fp))
        self.assertEqual(pc.norm_fingerprint("AA:bb cc"), "aabbcc")

    def test_error_classes(self):
        self.assertEqual(pc.classify(socket.gaierror()), pc.K_DNS)
        self.assertEqual(pc.classify(ConnectionRefusedError()), pc.K_REFUSED)
        self.assertEqual(pc.classify(socket.timeout()), pc.K_TIMEOUT)
        self.assertEqual(pc.classify(ConnectionResetError()), pc.K_NETWORK)


class PureCollectTests(unittest.TestCase):
    def src(self, sim):
        return {"host": "127.0.0.1", "port": sim.port, "tls": "verify"}

    def run_collect(self, sim, cred=None, **kw):
        return dp.collect(self.src(sim), {"api_token": sim.token} if cred is None else cred, scheme="http", sleep=lambda s: None, **kw)

    def test_flasharray_facts(self):
        s = Sim("fa", seed=3).start()
        try:
            r = self.run_collect(s)
            self.assertTrue(r["ok"])
            self.assertFalse(r["partial"])
            p = r["payload"]
            self.assertEqual(p["identity"]["product"], "FlashArray")
            self.assertEqual(p["identity"]["name"], "fa-sim-03")
            self.assertGreater(p["capacity"]["capacity_tb"], 10)
            self.assertTrue(0 < p["capacity"]["used_pct"] < 100)
            self.assertGreater(p["capacity"]["data_reduction"], 1)
            self.assertEqual(p["health"]["controllers"][0]["name"], "CT0")
            self.assertEqual(p["inventory"]["volumes"], 24)
            self.assertEqual(p["inventory"]["hosts"], 6)
            self.assertEqual(p["summary"]["alerts_open"], p["alerts"]["open"])
            self.assertTrue(p["security"]["certificates"])
        finally:
            s.stop()

    def test_flashblade_facts(self):
        s = Sim("fb", seed=2).start()
        try:
            r = self.run_collect(s)
            self.assertTrue(r["ok"])
            p = r["payload"]
            self.assertEqual(p["identity"]["product"], "FlashBlade")
            self.assertEqual(p["inventory"]["file_systems"], 12)
            self.assertEqual(p["inventory"]["buckets"], 6)
            self.assertIn("blades_total", p["health"])
            self.assertIn("bucket-versioning-off", [f["id"] for f in p["findings"]])
        finally:
            s.stop()

    def test_one_missing_endpoint_makes_it_partial_not_failed(self):
        s = Sim("fa", fail={"missing": ["drives", "pods"]}).start()
        try:
            r = self.run_collect(s)
            self.assertTrue(r["ok"] and r["partial"])
            self.assertEqual(sorted(r["payload"]["endpoint_errors"]), ["drives", "pods"])
            self.assertEqual(r["payload"]["endpoint_errors"]["drives"]["kind"], "not-supported")
            self.assertEqual(r["payload"]["inventory"]["volumes"], 24)
        finally:
            s.stop()

    def test_unreachable_wrong_token_and_no_credential(self):
        s = Sim("fa").start()
        try:
            r = self.run_collect(s, cred={"api_token": "bad"})
            self.assertFalse(r["ok"])
            self.assertEqual(r["error"]["kind"], "auth")
            r = self.run_collect(s, cred={})
            self.assertFalse(r["ok"])
            self.assertEqual(r["error"]["kind"], "auth")
        finally:
            s.stop()
        r = self.run_collect(s)   # the simulator is stopped now
        self.assertFalse(r["ok"])
        self.assertIn(r["error"]["kind"], ("refused", "network", "timeout"))

    def test_findings_follow_the_facts(self):
        s = Sim("fa", seed=17).start()   # seed 17: a critical hardware component
        try:
            ids = [f["id"] for f in self.run_collect(s)["payload"]["findings"]]
            self.assertIn("hardware-status", ids)
        finally:
            s.stop()
        pl = dp.normalise({"arrays": [{"name": "x", "os": "Purity//FA", "version": "6.5.8"}], "arrays/space": [{"capacity": 100 * dp.TB, "space": {"total_physical": 95 * dp.TB}}],
                           "controllers": [{"name": "CT0", "status": "ready"}, {"name": "CT1", "status": "failed"}], "array-connections": [{"management_address": "192.0.2.1", "status": "disconnected"}]}, "flasharray", "2.38")
        ids = [f["id"] for f in pl["findings"]]
        self.assertIn("capacity-90", ids)
        self.assertIn("controller-state", ids)
        self.assertIn("replication-link", ids)

    def test_an_empty_answer_does_not_break_the_reduction(self):
        pl = dp.normalise({}, "flasharray", "2.0")
        self.assertEqual(pl["identity"]["product"], "FlashArray")
        self.assertIsNone(pl["capacity"]["capacity_tb"])
        self.assertIsNone(pl["capacity"]["used_tb"])
        self.assertEqual(pl["findings"], [])

    def test_diagnose_names_what_was_missing(self):
        s = Sim("fb", fail={"missing": ["blades"]}).start()
        try:
            d = dp.diagnose(self.src(s), {"api_token": s.token}, scheme="http", sleep=lambda x: None)
            self.assertTrue(d["ok"])
            self.assertIn("blades", d["endpoint_errors"])
            self.assertNotIn(s.token, repr(d))
        finally:
            s.stop()


class OntapCollectTests(unittest.TestCase):
    def src(self, sim):
        return {"host": "127.0.0.1", "port": sim.port, "tls": "verify"}

    def go(self, sim, cred=None, **kw):
        return do.collect(self.src(sim), {"username": sim.user, "password": sim.password} if cred is None else cred, scheme="http", sleep=lambda s: None, **kw)

    def test_cluster_facts(self):
        s = Sim("ontap", seed=3).start()
        try:
            r = self.go(s)
            self.assertTrue(r["ok"], r["error"])
            p = r["payload"]
            self.assertEqual(p["identity"]["name"], "ontap-sim-03")
            self.assertIn("9.15.1P7", p["identity"]["os_version"])
            self.assertEqual(p["identity"]["nodes"], 4)
            self.assertEqual(p["volumes"]["data_volumes"], 40)
            self.assertEqual(p["volumes"]["by_state"].get("offline"), 1)
            self.assertEqual(len(p["capacity"]["aggregates"]), 3)
            self.assertEqual(len(p["protection"]["relationships"]), 4)
            self.assertEqual(len(p["protection"]["unhealthy"]), 1)
            self.assertEqual(len(p["protection"]["lagging"]), 1)
            self.assertEqual(p["protection"]["relationships"][1]["lag_hours"], 26.0)
            self.assertEqual(p["performance"]["latency_ms"], 0.65)
        finally:
            s.stop()

    def test_every_page_of_the_volumes_is_read(self):
        s = Sim("ontap", seed=3, fail={"pages": 7}).start()
        try:
            p = self.go(s)["payload"]
            self.assertEqual(p["volumes"]["total"], 41)
            self.assertGreaterEqual(sum(1 for m, q in s.log if q == "/api/storage/volumes"), 6)
        finally:
            s.stop()

    def test_findings_from_the_settings(self):
        s = Sim("ontap", seed=5).start()
        try:
            ids = {f["id"] for f in self.go(s)["payload"]["findings"]}
            for want in ("takeover-not-possible", "volumes-offline", "volumes-90", "cifs-signing-off", "cifs-smb1", "cifs-anonymous", "audit-off", "snapmirror-unhealthy", "snapmirror-lag",
                         "certificate-expiry", "mav-off", "ntp-count", "autosupport-transport", "raid-scrub-enable", "disks-failed", "lifs-down", "lifs-not-home", "nfs-udp"):
                self.assertIn(want, ids)
            for f in self.go(s)["payload"]["findings"]:
                self.assertIn(f["severity"], ("high", "medium", "info"))
        finally:
            s.stop()

    def test_a_role_without_access_or_an_old_ontap_makes_it_partial(self):
        s = Sim("ontap", seed=2, fail={"forbidden": ["/api/security/accounts"], "missing": ["/api/security/multi-admin-verify", "/api/private/cli/storage/raid-options"]}).start()
        try:
            r = self.go(s)
            self.assertTrue(r["ok"] and r["partial"])
            e = r["payload"]["endpoint_errors"]
            self.assertEqual(e["accounts"]["kind"], "forbidden")
            self.assertEqual(e["mav"]["kind"], "not-supported")
            self.assertEqual(r["payload"]["identity"]["nodes"], 2)
        finally:
            s.stop()

    def test_wrong_password_and_not_an_ontap(self):
        s = Sim("ontap").start()
        try:
            r = self.go(s, cred={"username": "readonly", "password": "nope"})
            self.assertEqual((r["ok"], r["error"]["kind"]), (False, "auth"))
            self.assertEqual(self.go(s, cred={})["error"]["kind"], "auth")
        finally:
            s.stop()
        f = Sim("fa").start()
        try:
            r = do.collect(self.src(f), {"username": "a", "password": "b"}, scheme="http", sleep=lambda x: None)
            self.assertFalse(r["ok"])
            self.assertIn(r["error"]["kind"], ("not-supported", "unknown-array", "auth"))
        finally:
            f.stop()

    def test_lag_durations(self):
        self.assertEqual(dr.iso_duration_seconds("PT2H3M"), 7380)
        self.assertEqual(dr.iso_duration_seconds("P1DT30M"), 88200)
        self.assertEqual(dr.iso_duration_seconds("PT45S"), 45)
        self.assertIsNone(dr.iso_duration_seconds("soon"))

    def test_an_empty_cluster_does_not_break_the_reduction(self):
        pl = do.normalise({"cluster": {"name": "x", "version": {"full": "9.9.1"}}})
        self.assertEqual(pl["identity"]["nodes"], 0)
        self.assertEqual(pl["findings"], [])


class GridCollectTests(unittest.TestCase):
    def go(self, sim, cred=None, **kw):
        src = {"host": "127.0.0.1", "port": sim.port, "tls": "verify", "label": "grid-1"}
        return dg.collect(src, {"username": sim.user, "password": sim.password} if cred is None else cred, scheme="http", sleep=lambda s: None, **kw)

    def test_grid_facts(self):
        s = Sim("grid").start()
        try:
            r = self.go(s)
            self.assertTrue(r["ok"], r["error"])
            self.assertEqual(r["api_version"], "v4")
            p = r["payload"]
            self.assertEqual(p["identity"]["nodes"], 5)
            self.assertEqual(p["identity"]["os_version"], "11.8.0.1")
            self.assertAlmostEqual(p["capacity"]["used_tb"] * 2 ** 40 / 10 ** 12, 70.5 + 42 + 91, places=0)
            self.assertEqual(p["capacity"]["per_node"][2]["node"], "DC1-S3")
            self.assertGreater(p["capacity"]["per_node"][2]["used_pct"], 90)
            ids = {f["id"] for f in p["findings"]}
            for want in ("node-health", "alerts-major", "node-capacity-90", "certificate-expiry", "snmp-off"):
                self.assertIn(want, ids)
        finally:
            s.stop()

    def test_wrong_password_old_api_and_missing_pieces(self):
        s = Sim("grid", fail={"missing": ["/api/v4/grid/license", "/api/v4/grid/snmp"]}).start()
        try:
            self.assertEqual(self.go(s, cred={"username": "readonly", "password": "bad"})["error"]["kind"], "auth")
            r = self.go(s)
            self.assertTrue(r["ok"] and r["partial"])
            self.assertEqual(sorted(k for k in r["payload"]["endpoint_errors"]), ["license", "snmp"])
        finally:
            s.stop()

    def test_an_empty_grid_does_not_break_the_reduction(self):
        pt = lambda v: {"result": [{"metric": {"instance": "n1"}, "value": [0, str(v * dg.TB)]}]}
        mm = {"used_bytes": pt(60), "usable_bytes": pt(30), "metadata_bytes": pt(2)}
        self.assertEqual(dg.normalise({"metrics": mm})["capacity"]["metadata_tb"], 2.0)   # object data (used_tb) and object metadata are separate metrics; Active IQ counts both in used
        pl = dg.normalise({})
        self.assertEqual(pl["identity"]["nodes"], 0)
        self.assertEqual(pl["findings"], [])


class SantricityCollectTests(unittest.TestCase):
    def go(self, sim, cred=None, **kw):
        src = {"host": "127.0.0.1", "port": sim.port, "tls": "verify"}
        return dsa.collect(src, {"username": sim.user, "password": sim.password} if cred is None else cred, scheme="http", sleep=lambda s: None, **kw)

    def test_array_facts(self):
        s = Sim("eseries", seed=2).start()
        try:
            r = self.go(s)
            self.assertTrue(r["ok"], r["error"])
            p = r["payload"]
            self.assertEqual(p["identity"]["name"], "eseries-sim-02")
            self.assertEqual(p["identity"]["model"], "2824")
            self.assertEqual(p["health"]["drives"], 24)
            self.assertEqual(len(p["health"]["drives_not_optimal"]), 1)
            self.assertEqual(p["inventory"]["volumes"], 12)
            ids = {f["id"] for f in p["findings"]}
            for want in ("recovery-guru", "drive-status", "controller-status", "pool-90"):
                self.assertIn(want, ids)
        finally:
            s.stop()

    def test_partial_wrong_password_and_empty(self):
        s = Sim("eseries", fail={"missing": ["/devmgr/v2/storage-systems/1/hardware-inventory"]}).start()
        try:
            self.assertEqual(self.go(s, cred={"username": "readonly", "password": "x"})["error"]["kind"], "auth")
            r = self.go(s)
            self.assertTrue(r["ok"] and r["partial"])
            self.assertEqual(list(r["payload"]["endpoint_errors"]), ["hardware"])
        finally:
            s.stop()
        pl = dsa.normalise({})
        self.assertEqual(pl["findings"], [])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.ctx = dapi.Context(self.d)
        self.ctx.adapter_opts = {"scheme": "http", "sleep": lambda s: None, "read_timeout": 2, "retries": 0}
        self.sims = []

    def tearDown(self):
        for s in self.sims:
            s.stop()

    def call(self, method, route, body=None, query=None):
        return dapi.handle(self.ctx, method, route, query or {}, body or {})

    def wait(self):
        import time
        for _ in range(600):
            if not self.ctx.run["running"]:
                return
            time.sleep(0.05)
        self.fail("the run did not finish")

    def test_pure1_source_expands_to_one_entry_per_array(self):
        try:
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.hazmat.primitives import serialization
        except ImportError:
            self.skipTest("cryptography not installed")
        pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()
        sim = Sim("pure1", seed=2).start()
        self.sims.append(sim)
        self.assertEqual(self.call("POST", "/api/direct/credentials", {"name": "p1", "app_id": sim.app_id, "private_key": pem, "key_id": "k"})[0], 200)
        code, r = self.call("GET", "/api/direct/status")
        self.assertEqual([c["kind"] for c in r["credentials"]], ["pure1"])
        self.assertEqual(self.call("POST", "/api/direct/sources", {"source": {"vendor": "pure1", "host": "127.0.0.1", "port": sim.port, "credential": "p1", "customer": "Acme"}})[0], 200)
        self.call("POST", "/api/direct/collect", {"force": True})
        self.wait()
        code, fl = self.call("GET", "/api/direct/fleet")
        names = [x["facts"]["identity"]["name"] for x in fl["systems"]]
        self.assertEqual(names, ["fa-cloud-2", "fb-cloud-2"])
        self.assertTrue(all(x["source"]["customer"] == "Acme" for x in fl["systems"]))
        self.assertNotIn("private_key", json.dumps(self.call("GET", "/api/direct/status")[1]))

    def test_the_whole_flow_without_a_server(self):
        fa, fb, og = Sim("fa", seed=1).start(), Sim("fb", seed=1).start(), Sim("ontap", seed=1).start()
        self.sims += [fa, fb, og]
        self.assertEqual(self.call("POST", "/api/direct/credentials", {"name": "pure-ro", "api_token": "good-token"})[0], 200)
        self.assertEqual(self.call("POST", "/api/direct/credentials", {"name": "ontap-ro", "username": "readonly", "password": "good-pass"})[0], 200)
        code, r = self.call("POST", "/api/direct/sources", {"sources": [
            {"vendor": "pure", "host": "127.0.0.1", "port": fa.port, "customer": "A", "site": "S1", "credential": "pure-ro", "label": "fa"},
            {"vendor": "pure", "host": "127.0.0.1", "port": fb.port, "customer": "A", "site": "S1", "credential": "pure-ro", "label": "fb"},
            {"vendor": "ontap", "host": "127.0.0.1", "port": og.port, "customer": "B", "site": "S2", "credential": "ontap-ro", "label": "cluster"},
            {"vendor": "ontap", "host": "", "label": "bad"}]})
        self.assertEqual((code, r["added"], len(r["errors"])), (207, 3, 1))
        self.assertEqual(self.call("POST", "/api/direct/collect", {})[0], 202)
        self.wait()
        code, st = self.call("GET", "/api/direct/status")
        self.assertEqual((st["counts"]["sources"], st["counts"]["reached"], st["counts"]["failed"]), (3, 3, 0))
        self.assertNotIn("good-token", json.dumps(st))
        self.assertNotIn("good-pass", json.dumps(st))
        self.assertEqual(sorted(c["name"] for c in st["credentials"]), ["ontap-ro", "pure-ro"])
        code, fleet = self.call("GET", "/api/direct/fleet")
        self.assertEqual(len(fleet["systems"]), 3)
        self.assertEqual({x["facts"]["identity"]["product"] for x in fleet["systems"]}, {"FlashArray", "FlashBlade", "ONTAP"})
        self.assertNotIn("good-pass", json.dumps(fleet))
        sid = fleet["systems"][0]["source"]["id"]
        self.assertEqual(self.call("GET", "/api/direct/result", query={"id": [str(sid)]})[0], 200)
        self.assertEqual(self.call("GET", "/api/direct/export")[1][0].split(";")[0], "text/csv")
        code, r = self.call("POST", "/api/direct/test", {"id": sid})
        self.assertTrue(r["result"]["ok"])

    def test_one_run_at_a_time_and_unknown_routes(self):
        s = Sim("fa", fail={"slow": 0.15}).start()
        self.sims.append(s)
        self.call("POST", "/api/direct/credentials", {"name": "c", "api_token": "good-token"})
        self.call("POST", "/api/direct/sources", {"source": {"vendor": "pure", "host": "127.0.0.1", "port": s.port, "credential": "c"}})
        self.ctx.adapter_opts["read_timeout"] = 5
        self.assertEqual(self.call("POST", "/api/direct/collect", {})[0], 202)
        self.assertEqual(self.call("POST", "/api/direct/collect", {})[0], 409)
        self.wait()
        self.assertEqual(self.call("GET", "/api/direct/nothing")[0], 404)

    def test_settings_are_bounded_and_the_scheduler_is_idle_until_enabled(self):
        code, r = self.call("POST", "/api/direct/settings", {"enabled": "true", "interval_hours": 100000, "workers": 0, "per_site": "x"})
        self.assertTrue(r["settings"]["enabled"])
        self.assertEqual(r["settings"]["interval_hours"], 168)
        self.assertEqual(r["settings"]["workers"], 1)
        self.assertEqual(r["settings"]["per_site"], 3)
        ctx2 = dapi.Context(tempfile.mkdtemp())
        self.assertFalse(ctx2.settings()["enabled"])
        sch = dapi.Scheduler(ctx2, poll_seconds=0.05, log=lambda m: None)
        sch.start()
        import time
        time.sleep(0.3)
        self.assertEqual(ctx2.store.last_runs(), [])   # nothing configured: nothing ran
        sch.stop()

    def test_csv_through_the_api(self):
        code, r = self.call("POST", "/api/direct/import", {"csv": "host,vendor,customer\nfa1.example.com,pure,A\nsg1.example.com,storagegrid,B\n,pure,C\n"})
        self.assertEqual(r["added"], 2)
        self.assertEqual(len(r["errors"]), 1)
        code, r = self.call("POST", "/api/direct/import", {"csv": "host,vendor\nfa9.example.com,pure\n", "dry_run": True})
        self.assertTrue(r["dry_run"])
        self.assertEqual(len(self.ctx.store.sources()), 2)


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.st = ds.Store(os.path.join(self.d, "c.db"), os.path.join(self.d, "creds.json"))
        self.sims = []

    def tearDown(self):
        for s in self.sims:
            s.stop()

    def add(self, kind, seed, customer="Customer A", site="S1", token="good-token", fail=None, cred="shared"):
        s = Sim(kind, seed=seed, token=token, fail=fail).start()
        self.sims.append(s)
        _, i = self.st.upsert_source({"vendor": "pure", "host": "127.0.0.1", "port": s.port, "customer": customer, "site": site, "credential": cred, "label": f"{kind}-{seed}"})
        return i

    def test_a_run_reaches_what_it_can_and_says_why_not(self):
        self.st.set_credential("shared", {"api_token": "good-token"})
        good = [self.add("fa", n) for n in range(1, 7)] + [self.add("fb", n) for n in range(1, 4)]
        bad_auth = self.add("fa", 20, token="a-different-token")
        old = self.add("fa", 21, fail={"oldapi": True})
        slow = self.add("fa", 22, fail={"slow": 3})
        gone = self.add("fa", 23)
        self.sims[-1].stop()
        res = dcol.run(self.st, workers=6, per_site=4, scheme="http", sleep=lambda s: None, read_timeout=0.6, retries=0, connect_timeout=1)
        self.assertEqual(res["total"], 13)
        self.assertEqual(res["reached"], 9)
        self.assertEqual(res["failed"], 4)
        by = res["failed_by_kind"]
        self.assertEqual(by.get("auth"), 1)
        self.assertEqual(by.get("api-too-old"), 1)
        self.assertGreaterEqual(by.get("timeout", 0), 1)   # the silent array; a stopped one is refused or, on some systems, also times out
        self.assertEqual(by.get("timeout", 0) + by.get("refused", 0) + by.get("network", 0), 2)
        for i in good:
            self.assertTrue(self.st.result(i)["ok"])
        self.assertEqual(self.st.result(bad_auth)["error_kind"], "auth")
        self.assertEqual(self.st.status()[0]["ok"] is not None, True)
        self.assertEqual(len(self.st.last_runs()), 1)

    def test_only_the_asked_sources_are_collected(self):
        self.st.set_credential("shared", {"api_token": "good-token"})
        a, b = self.add("fa", 1), self.add("fb", 1)
        res = dcol.run(self.st, ids=[b], scheme="http", sleep=lambda s: None)
        self.assertEqual(res["total"], 1)
        self.assertIsNone(self.st.result(a))
        self.assertTrue(self.st.result(b)["ok"])

    def test_disabled_sources_are_left_alone_and_recent_ones_are_skipped(self):
        self.st.set_credential("shared", {"api_token": "good-token"})
        a = self.add("fa", 1)
        s = self.st.source(a)
        self.st.upsert_source(dict(s, enabled=0))
        self.assertEqual(dcol.run(self.st, scheme="http")["total"], 0)
        self.st.upsert_source(dict(s, enabled=1))
        self.assertEqual(dcol.run(self.st, scheme="http", sleep=lambda x: None)["reached"], 1)
        self.assertEqual(dcol.run(self.st, force=False, min_age_minutes=60, scheme="http")["total"], 0)

    def test_a_vendor_without_a_collector_is_reported_not_crashed(self):
        _, i = self.st.upsert_source({"vendor": "santricity", "host": "e1.example.com"})
        real = dcol.ADAPTER_MODULES["santricity"]
        dcol.ADAPTER_MODULES["santricity"] = "no_such_collector"
        try:
            res = dcol.run(self.st, scheme="http")
        finally:
            dcol.ADAPTER_MODULES["santricity"] = real
        self.assertEqual(res["failed"], 1)
        self.assertEqual(self.st.result(i)["error_kind"], "unsupported")

    def test_a_crashing_adapter_does_not_take_the_run_down(self):
        self.st.set_credential("shared", {"api_token": "good-token"})
        a, b = self.add("fa", 1), self.add("fa", 2)
        real = dcol.adapter
        def boom(vendor):
            def fn(source, cred, **kw):
                if source["id"] == a:
                    raise RuntimeError("bug in an adapter")
                return real(vendor)(source, cred, **kw)
            return fn
        dcol.adapter = boom
        try:
            res = dcol.run(self.st, scheme="http", sleep=lambda x: None)
        finally:
            dcol.adapter = real
        self.assertEqual((res["reached"], res["failed"]), (1, 1))
        self.assertEqual(self.st.result(a)["error_kind"], "internal")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.st = ds.Store(os.path.join(self.d, "c.db"), os.path.join(self.d, "creds.json"))

    def test_add_update_delete(self):
        what, i = self.st.upsert_source({"vendor": "pure", "host": "https://fa01.example.com/", "customer": "Customer A", "site": "S1"})
        self.assertEqual(what, "added")
        s = self.st.source(i)
        self.assertEqual((s["host"], s["port"], s["tls"], s["enabled"]), ("fa01.example.com", 443, "verify", 1))
        what, j = self.st.upsert_source({"vendor": "pure", "host": "fa01.example.com", "customer": "Customer B"})
        self.assertEqual((what, j), ("updated", i))
        self.assertEqual(self.st.source(i)["customer"], "Customer B")
        self.assertEqual(self.st.delete_source(i), 1)
        self.assertEqual(self.st.sources(), [])

    def test_bad_rows_are_refused(self):
        for bad in ({"vendor": "x", "host": "a"}, {"vendor": "pure", "host": ""}, {"vendor": "pure", "host": "a b"}, {"vendor": "pure", "host": "a", "port": 70000}, {"vendor": "pure", "host": "a", "tls": "pin", "pin": "12"}):
            with self.assertRaises(ValueError):
                self.st.upsert_source(bad)

    def test_csv_import_reports_bad_rows_and_applies_the_rest(self):
        text = "label,vendor,host,port,customer,site,credential,tls\nA,pure,fa1.example.com,,Cust,S1,shared,verify\nB,pure,,,Cust,S1,,verify\nC,ontap,203.0.113.5,,Cust,S2,,insecure\n"
        r = self.st.import_csv(text)
        self.assertEqual((r["added"], r["updated"], len(r["errors"])), (2, 0, 1))
        self.assertEqual(r["errors"][0][0], 3)
        r = self.st.import_csv(text)
        self.assertEqual((r["added"], r["updated"]), (0, 2))
        out = self.st.export_csv()
        self.assertIn("fa1.example.com", out)
        self.assertEqual(out.splitlines()[0], ",".join(ds.CSV_COLUMNS))

    def test_a_secret_column_in_a_csv_is_refused(self):
        r = self.st.import_csv("host,vendor,api_token\nfa1.example.com,pure,SECRET\n")
        self.assertEqual(r["added"], 1)
        self.assertTrue(any("never goes in a CSV" in e[1] for e in r["errors"]))
        self.assertNotIn("SECRET", self.st.export_csv())

    def test_credentials_are_kept_apart_and_never_listed(self):
        self.st.set_credential("shared", {"api_token": "TOPSECRET"})
        _, i = self.st.upsert_source({"vendor": "pure", "host": "fa1", "credential": "shared"})
        names = self.st.credential_names()
        self.assertEqual(names[0]["name"], "shared")
        self.assertEqual(names[0]["used_by"], 1)
        self.assertNotIn("TOPSECRET", repr(names))
        self.assertNotIn("TOPSECRET", repr(self.st.sources()))
        self.assertEqual(self.st.credential_for(self.st.source(i))["api_token"], "TOPSECRET")
        with open(os.path.join(self.d, "c.db"), "rb") as fh:
            self.assertNotIn(b"TOPSECRET", fh.read())
        self.assertTrue(self.st.delete_credential("shared"))

    def test_results_and_daily_history(self):
        _, i = self.st.upsert_source({"vendor": "pure", "host": "fa1"})
        self.st.save_result(i, True, {"summary": {"used_tb": 10.5, "reduction": 3.1}}, api_version="2.38")
        r = self.st.result(i)
        self.assertTrue(r["ok"])
        self.assertEqual(r["payload"]["summary"]["used_tb"], 10.5)
        self.assertEqual(self.st.history(i)[0]["used_tb"], 10.5)
        self.st.save_result(i, False, None, error={"kind": "refused", "detail": "x"})
        st = self.st.status()[0]
        self.assertEqual((st["ok"], st["error_kind"]), (0, "refused"))

    def test_host_cleaning(self):
        self.assertEqual(ds.clean_host("https://user:pw@fa1.example.com:8443/path"), "fa1.example.com")
        self.assertEqual(ds.clean_host("203.0.113.3"), "203.0.113.3")
        self.assertEqual(ds.clean_host("[fe80::1]"), "[fe80::1]")
        self.assertEqual(ds.clean_host("bad host"), "")


class DemoDataTests(unittest.TestCase):
    """The demo estate shown in demo mode (reference/demo/direct_demo.json) must cover every kind of system, and must not hold anything real."""
    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp()
        st, cls.demo = dapi.handle(dapi.Context(d), "GET", "/api/direct/demo", {}, {})
        assert st == 200, st

    def test_covers_every_kind_of_system(self):
        fl = self.demo["fleet"]
        fam = {"pure": "pure", "pure1": "pure", "ontap": "netapp", "santricity": "netapp", "storagegrid": "netapp"}
        self.assertEqual({fam[f["source"]["vendor"]] for f in fl}, {"pure", "netapp"})
        self.assertEqual({f["source"]["vendor"] for f in fl}, {"pure", "pure1", "ontap", "santricity", "storagegrid"})
        names = {}
        for f in fl:
            names.setdefault(f["facts"]["identity"]["name"], set()).add("pure1" if f["source"].get("via") else "direct")
        kinds = {tuple(sorted(v)) for k, v in names.items() if k.startswith(("fa-", "fb-"))}
        self.assertEqual(kinds, {("direct",), ("pure1",), ("direct", "pure1")})   # direct only, Pure1 only, and both
        self.assertTrue(any(s.get("ok") == 0 for s in self.demo["sources"]))        # unreachable systems
        self.assertTrue(any(s.get("ok") is None for s in self.demo["sources"]))     # one never read

    def test_nothing_real(self):
        blob = json.dumps(self.demo)
        self.assertNotRegex(blob, r"(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?:\.\d+)?")
        self.assertNotIn("BEGIN", blob)


class ExtraFactsTests(unittest.TestCase):
    """The optional facts (tools/direct_extra.py): present when the system answers, absent and silent when it does not, never a partial collection."""
    def go(self, kind, seed=3, **fail):
        import direct_pure as dp_, direct_ontap as do_, direct_storagegrid as dg_, direct_santricity as ds_
        s = Sim(kind, seed=seed, fail=fail).start()
        try:
            src = {"host": "127.0.0.1", "port": s.port, "tls": "verify", "label": "g"}
            mod, cred = {"fa": (dp_, {"api_token": s.token}), "fb": (dp_, {"api_token": s.token}), "ontap": (do_, {"username": s.user, "password": s.password}),
                         "grid": (dg_, {"username": s.user, "password": s.password}), "eseries": (ds_, {"username": s.user, "password": s.password})}[kind]
            r = mod.collect(src, cred, scheme="http", sleep=lambda x: None)
            self.assertTrue(r["ok"], r["error"])
            return r
        finally:
            s.stop()

    def ids(self, r):
        return {f["id"] for f in r["payload"]["findings"]}

    def test_flasharray_extras(self):
        r = self.go("fa")
        p = r["payload"]
        self.assertFalse(r["partial"])
        ex = p["extra"]
        self.assertEqual(ex["support"]["phone_home"], False)
        self.assertEqual(ex["replica_links"][0]["lag_seconds"], 4.2)
        self.assertEqual(ex["policies"][0]["retention"]["keep_for_s"], 604800)
        self.assertGreaterEqual(len(ex["space_history"]), 25)
        self.assertLess(ex["space_history"][0]["used_tb"], ex["space_history"][-1]["used_tb"])    # the array grew
        self.assertTrue({"phone-home-off", "remote-assist-open", "syslog-none", "alert-recipients-none"} <= self.ids(r))

    def test_flashblade_extras(self):
        r = self.go("fb")
        self.assertEqual(r["payload"]["extra"]["notify"]["syslog_servers"], ["tcp://192.0.2.9:514"])
        self.assertIn("replica-link-state", self.ids(r))
        self.assertNotIn("alert-recipients-none", self.ids(r))

    def test_ontap_extras(self):
        r = self.go("ontap")
        ex = r["payload"]["extra"]
        self.assertFalse(r["partial"])
        self.assertEqual(ex["upgrade_history"][0]["to"], "9.15.1P7")
        self.assertEqual(ex["export_policies"]["open_to_all"], [{"policy": "default", "svm": "svm0", "rule": 1}])
        self.assertEqual(ex["shelves"][0]["modules_not_ok"], 1)
        self.assertEqual(ex["switches"][0]["name"], "cs1")
        self.assertEqual(ex["ssh"]["weak"], ["aes128-cbc"])
        self.assertTrue({"nfs-export-open", "shelf-state", "ssh-weak-algorithms", "asup-not-delivered"} <= self.ids(r))
        cmd = next(f for f in r["payload"]["findings"] if f["id"] == "nfs-export-open")["command"]
        self.assertIn("export-policy rule show", cmd)

    def test_grid_and_eseries_extras(self):
        self.assertEqual(self.go("grid")["payload"]["extra"]["ilm"]["rules"], 2)
        ex = self.go("eseries")["payload"]["extra"]
        self.assertEqual(ex["controllers"][0]["nvsram"], "N2824-890834-D01")
        self.assertEqual({(d["firmware"], d["count"]) for d in ex["drive_firmware"]}, {("NA01", 18), ("NA02", 6)})

    def test_a_missing_extra_is_silent(self):
        """An older release without these endpoints: still a complete read, just without the extra sections."""
        miss = ["support", "syslog-servers", "smtp-servers", "alert-watchers", "snmp-managers", "policies", "pod-replica-links", "admins/settings", "kmip"]
        r = self.go("fa", missing=miss)
        self.assertFalse(r["partial"])
        self.assertEqual(r["payload"]["endpoint_errors"], {})
        self.assertNotIn("support", r["payload"].get("extra", {}))
        self.assertNotIn("phone-home-off", self.ids(r))
        o = self.go("ontap", missing=["/api/cluster/software/history", "/api/storage/shelves", "/api/security/ssh"])
        self.assertFalse(o["partial"])
        self.assertNotIn("shelves", o["payload"]["extra"])

    def test_pure1_support_contract_and_history(self):
        try:
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.hazmat.primitives import serialization
        except ImportError:
            self.skipTest("cryptography not installed")
        import direct_pure1 as p1
        pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()
        s = Sim("pure1", seed=4).start()
        try:
            r = p1.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"app_id": s.app_id, "private_key": pem}, scheme="http", sleep=lambda x: None, now_ms=1700000003600)
            fa = r["payload"]["systems"][0]
            self.assertEqual(fa["extra"]["support_contract"]["days_left"], 39)
            self.assertTrue(any(f["id"] == "pure1-support-ending" for f in fa["findings"]))
            self.assertGreaterEqual(len(fa["extra"]["space_history"]), 3)
            self.assertNotIn("extra", r["payload"]["systems"][1])    # the blade has no contract or history in the simulator
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)


class Pure1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.hazmat.primitives import serialization
        except ImportError:
            raise unittest.SkipTest("cryptography not installed")
        k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()

    def go(self, sim, cred=None):
        import direct_pure1 as p1
        c = {"app_id": sim.app_id, "private_key": self.pem} if cred is None else cred
        return p1.collect({"host": "127.0.0.1", "port": sim.port, "tls": "verify"}, c, scheme="http", sleep=lambda s: None, now_ms=1700000003600)

    def test_arrays_and_alerts(self):
        s = Sim("pure1", seed=4).start()
        try:
            r = self.go(s)
            self.assertTrue(r["ok"], r["error"])
            sy = r["payload"]["systems"]
            self.assertEqual([x["identity"]["product"] for x in sy], ["FlashArray", "FlashBlade"])
            self.assertEqual(sy[0]["capacity"]["capacity_tb"], 100.0)
            self.assertEqual(sy[0]["capacity"]["used_pct"], 92.0)
            self.assertTrue(any(f["id"] == "capacity-90" for f in sy[0]["findings"]))
            self.assertEqual(sy[1]["alerts"]["open"], 1)
        finally:
            s.stop()

    def test_wrong_application_and_missing_credential(self):
        s = Sim("pure1").start()
        try:
            r = self.go(s, {"app_id": "other", "private_key": self.pem})
            self.assertEqual(r["error"]["kind"], "auth")
            r = self.go(s, {})
            self.assertEqual(r["error"]["kind"], "auth")
            r = self.go(s, {"app_id": s.app_id, "private_key": "not a key"})
            self.assertEqual(r["error"]["kind"], "auth")
        finally:
            s.stop()

    def test_missing_metrics_is_partial(self):
        s = Sim("pure1", fail={"missing": ["metrics"]}).start()
        try:
            r = self.go(s)
            self.assertTrue(r["ok"] and r["partial"])
            self.assertIn("metrics", r["payload"]["endpoint_errors"])
            self.assertEqual(r["payload"]["systems"][0]["capacity"], {})
        finally:
            s.stop()


class PureLibraryTests(unittest.TestCase):
    NVD = {"totalResults": 2, "vulnerabilities": [
        {"cve": {"id": "CVE-2099-0001", "published": "2099-01-02T00:00:00", "descriptions": [{"lang": "en", "value": "Pure Storage FlashArray products running Purity//FA 6.2.0 - 6.2.3, 6.1.0 - 6.1.12 allow a thing."}],
                 "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL", "version": "3.1"}}]},
                 "configurations": [{"nodes": [{"cpeMatch": [{"criteria": "cpe:2.3:a:purestorage:purity\\/\\/fa:*:*:*:*:*:*:*:*"}]}]}]}},
        {"cve": {"id": "CVE-2099-0002", "descriptions": [{"lang": "en", "value": "Something unrelated to storage."}], "configurations": []}}]}

    def setUp(self):
        import pure_library as pl
        self.pl, self.d = pl, tempfile.mkdtemp()

    def test_ranges_stay_with_their_product(self):
        """A range written for Purity//FA must not match a FlashBlade release, and the other way round."""
        text = "FlashArray products running Purity//FA 6.2.0 - 6.2.3 and FlashBlade products running Purity//FB 3.2.0 - 3.2.4 are vulnerable."
        e = self.pl.parse_cve({"cve": {"id": "CVE-2099-0003", "descriptions": [{"lang": "en", "value": text}], "configurations": []}})
        by = {(r["from"], r["product"]) for r in e["ranges"]}
        self.assertEqual(by, {("6.2.0", "FA"), ("3.2.0", "FB")})
        import os, json
        d = os.path.join(self.d, "pure_library")
        os.makedirs(d)
        json.dump({"items": [dict(e, products=["FA", "FB"])]}, open(os.path.join(d, "advisories.json"), "w"))
        self.assertEqual(len(self.pl.assess(self.d, "FA", "6.2.1")["advisories"]), 1)
        self.assertEqual(len(self.pl.assess(self.d, "FB", "6.2.1")["advisories"]), 0)
        self.assertEqual(len(self.pl.assess(self.d, "FB", "3.2.1")["advisories"]), 1)

    def fetch(self, url):
        return json.dumps(self.NVD), None

    def test_sweep_parses_ranges_and_ignores_other_vendors(self):
        r = self.pl.sweep(self.d, fetch=self.fetch, sleep=lambda s: None)
        self.assertEqual(r["advisories"], 1)
        a = self.pl.assess(self.d, "FA", "6.2.1")["advisories"]
        self.assertEqual([x["id"] for x in a], ["CVE-2099-0001"])
        self.assertEqual(self.pl.assess(self.d, "FA", "6.2.4")["advisories"], [])
        self.assertEqual(self.pl.assess(self.d, "FB", "6.2.1")["advisories"], [])
        f = self.pl.findings_for(self.d, "FA", "6.1.12")
        self.assertEqual(f[0]["severity"], "critical")

    def test_a_failed_sweep_keeps_what_is_held(self):
        self.pl.sweep(self.d, fetch=self.fetch, sleep=lambda s: None)
        r = self.pl.sweep(self.d, fetch=lambda u: (None, "HTTP 503"), sleep=lambda s: None)
        self.assertTrue(r["errors"])
        self.assertEqual(self.pl.status(self.d)["advisories"], 1)

    def test_release_import_and_lifecycle_findings(self):
        csv_text = "\n".join(["product,version,date,type,end_of_life,source_url", "FA,6.4.10,2024-01-01,LLR,2020-01-01,", "FA,6.4.5,2023-01-01,,,", "XX,1.0,,,,", "FA,6.4.9,bad,,,"])
        r = self.pl.import_releases(self.d, csv_text, source="test.csv")
        self.assertEqual((r["added"], len(r["errors"])), (2, 2))
        ids = {x["id"] for x in self.pl.findings_for(self.d, "FA", "6.4.5")}
        self.assertIn("pure-release-eol", ids)
        self.assertIn("pure-release-behind", ids)
        self.assertEqual(self.pl.import_releases(self.d, json.dumps([{"product": "FB", "version": "4.5.1"}]))["added"], 1)

    def test_enrich_is_safe_on_any_payload(self):
        self.pl.sweep(self.d, fetch=self.fetch, sleep=lambda s: None)
        p = {"identity": {"product": "FlashArray", "os_version": "6.2.1"}, "findings": []}
        self.pl.enrich(p, self.d)
        self.assertEqual(p["library"]["advisories"], 1)
        self.pl.enrich({"systems": [{"identity": {"product": "FlashBlade", "os_version": "4.1.0"}}, {}]}, self.d)
        self.pl.enrich({}, self.d)
        self.pl.enrich({"identity": None}, self.d)


class DirectDocsTests(unittest.TestCase):
    """direct_docs.js turns collected facts into Markdown for the Word pipeline; it must cope with any shape, including empty facts."""

    def _run(self, systems):
        import shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        js = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "direct_docs.js")
        code = ("const D=require(process.argv[1]);const s=JSON.parse(process.argv[2]);"
                "console.log(JSON.stringify(D.kinds.map(k=>[k.key,D.build(k.key,s,{scope:'x',unreached:1}).split(String.fromCharCode(10))[0]])))")
        r = subprocess.run([node, "-e", code, js, json.dumps(systems)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_empty_and_sparse_facts(self):
        src = {"id": 1, "label": "a", "customer": "", "site": ""}
        out = self._run([])
        self.assertEqual(len(out), 6)
        out = self._run([{"source": src, "collected_at": "2026-01-01T00:00:00Z", "facts": {}}])
        self.assertTrue(all(t.startswith("# ") for _, t in out))
        out = self._run([{"source": src, "collected_at": None, "facts": {"identity": {"product": "FlashArray"}, "findings": [{"severity": "weird", "title": "t"}], "capacity": {}}}])
        self.assertEqual(len(out), 6)

    def _full(self, systems, kind, opts):
        import shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        js = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "direct_docs.js")
        code = "const D=require(process.argv[1]);console.log(D.build(process.argv[3],JSON.parse(process.argv[2]),JSON.parse(process.argv[4])))"
        r = subprocess.run([node, "-e", code, js, json.dumps(systems), kind, json.dumps(opts)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_vendors_are_kept_apart(self):
        mk = lambda prod, nm: {"source": {"id": 1, "label": nm, "customer": "Acme", "vendor": "pure" if prod.startswith("Flash") else "ontap"}, "collected_at": "2026-01-01T00:00:00Z",
                               "facts": {"identity": {"product": prod, "name": nm}, "capacity": {"capacity_tb": 10, "used_tb": 5, "used_pct": 50}, "findings": []}}
        both = [mk("FlashArray", "fa1"), mk("ONTAP", "cl1")]
        for kind in ("summary", "handover", "risk", "capacity", "security", "protection"):
            t = self._full(both, kind, {})
            self.assertIn("## Part A: Pure Storage", t, kind)
            self.assertIn("## Part B: NetApp", t, kind)
            self.assertIn("## Estate at a glance", t, kind)
            lists = kind in ("handover", "risk", "capacity")   # the reports that name every system
            if lists:
                self.assertLess(t.index("fa1"), t.index("cl1"), kind)
            only = self._full(both, kind, {"vendor": "netapp"})
            self.assertNotIn("Part A", only)
            self.assertNotIn("fa1", only)
            self.assertIn("(NetApp)", only.splitlines()[0])
            self.assertTrue(not lists or "cl1" in only)
            pure = self._full(both, kind, {"vendor": "pure"})
            self.assertIn("(Pure Storage)", pure.splitlines()[0])
            self.assertNotIn("cl1", pure)



class PureAnalysisTests(unittest.TestCase):
    """tools/direct_pure_analysis.py: host paths, SafeMode, snapshot freshness, space held, settings, network, FlashBlade NFS (simulated arrays and synthetic answers)."""

    def collect(self, seed, **fail):
        s = Sim("fa", seed=seed, fail=fail or None).start()
        try:
            r = dp.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"api_token": s.token}, scheme="http", sleep=lambda x: None)
        finally:
            s.stop()
        self.assertTrue(r["ok"])
        return r["payload"]

    def ids(self, p):
        return [f["id"] for f in p["findings"]]

    def test_host_paths_space_and_settings_from_a_simulated_array(self):
        p = self.collect(3)
        a = p["analysis"]
        self.assertEqual(a["host_connectivity"]["total"], 6)
        self.assertEqual([h["name"] for h in a["host_connectivity"]["problems"]], ["esx-02"])
        self.assertIn("host-path-not-redundant", self.ids(p))
        self.assertEqual(a["volumes"]["not_connected"], 2)
        self.assertEqual(a["volumes"]["destroyed"], 1)
        self.assertIn("volumes-not-connected", self.ids(p))
        self.assertIn("destroyed-volumes-space", self.ids(p))
        self.assertIn("ntp-none", self.ids(p))                   # seed 3: no time server
        self.assertIn("safemode-not-enabled", self.ids(p))       # seed 3: no retention-locked group
        self.assertFalse(a["protection"]["safemode"])
        self.assertEqual(a["protection"]["volumes_unprotected"], 4)
        self.assertEqual(a["subscription"]["services"], ["Evergreen//One"])
        self.assertEqual(a["hot_volumes"]["busiest"][0]["name"], "vol-000")
        self.assertIn("tls-minimum-old", self.ids(p))
        self.assertIn("mtu-mismatch", self.ids(p))

    def test_parity_stale_snapshot_and_safemode(self):
        self.assertIn("parity-below-full", self.ids(self.collect(5)))
        p6 = self.collect(6)
        self.assertIn("snapshot-overdue", self.ids(p6))          # even seed: newest snapshot 6 h old, schedule hourly
        self.assertNotIn("parity-below-full", self.ids(p6))
        p8 = self.collect(8)
        self.assertNotIn("safemode-not-enabled", self.ids(p8))   # seed 8: the group is ratcheted
        self.assertTrue(p8["analysis"]["protection"]["safemode"])

    def test_missing_optional_endpoints_leave_the_blocks_out_without_an_error(self):
        p = self.collect(3, missing=["protection-groups/volumes", "policies/members", "protection-group-snapshots", "volumes/performance", "subscriptions", "subscription-assets"])
        self.assertNotIn("volumes_unprotected", p["analysis"]["protection"])
        self.assertNotIn("volumes-unprotected", self.ids(p))
        self.assertNotIn("hot_volumes", p["analysis"])
        self.assertNotIn("subscription", p["analysis"])
        self.assertIn("host_connectivity", p["analysis"])

    def test_synthetic_edge_cases(self):
        import direct_pure_analysis as da
        raw = {"arrays": [{"name": "a", "parity": 1.0}], "arrays/space": [{}],
               "hosts": [{"name": "idle", "connection_count": 0, "port_connectivity": {"details": "None", "status": "healthy"}},
                         {"name": "ok", "connection_count": 2, "port_connectivity": {"details": "Redundant", "status": "healthy"}},
                         {"name": "bad", "connection_count": 2, "port_connectivity": {"details": "Uneven", "status": "critical"}}],
               "volumes": [{"name": "pe", "subtype": "protocol_endpoint", "connection_count": 0, "space": {}}]}
        an, f = da.analyse(raw, True, {}, {})
        self.assertEqual([h["name"] for h in an["host_connectivity"]["problems"]], ["bad"])       # an idle host and a protocol endpoint are not problems
        self.assertEqual([x["severity"] for x in f if x["id"] == "host-path-not-redundant"], ["critical"])
        self.assertNotIn("volumes-not-connected", [x["id"] for x in f])
        # protection groups that name hosts: the unprotected-volume count is not claimed
        raw2 = {"arrays": [{"name": "a"}], "arrays/space": [{}], "volumes": [{"name": "v1", "connection_count": 1, "space": {}}],
                "protection-groups": [{"name": "pg", "host_count": 3, "volume_count": 0, "snapshot_schedule": {"enabled": False}}]}
        an2, f2 = da.analyse(raw2, True, {}, {"pg_members": [], "policy_members": []})
        self.assertIsNone(an2["protection"]["volumes_unprotected"])
        self.assertNotIn("volumes-unprotected", [x["id"] for x in f2])
        # nothing at all: no exception, nothing invented
        an3, f3 = da.analyse({}, True, {}, {})
        self.assertEqual(f3, [])

    def test_flashblade_nfs_rule_open_to_every_client(self):
        import direct_pure_analysis as da
        raw = {"arrays": [{"name": "fb"}], "arrays/space": [{}], "file-systems": [
            {"name": "open", "nfs": {"v3_enabled": True, "rules": "*(rw,no_root_squash)"}}, {"name": "closed", "nfs": {"v3_enabled": True, "rules": "192.0.2.0/24(rw) *(ro)"}},
            {"name": "off", "nfs": {"v3_enabled": False, "v4_1_enabled": False, "rules": "*(rw)"}}]}
        an, f = da.analyse(raw, False, {}, {})
        self.assertEqual([x["name"] for x in an["filesystems"]["nfs_open_to_all"]], ["open"])
        self.assertIn("nfs-open-to-all", [x["id"] for x in f])

    def test_reports_carry_the_new_sections(self):
        import shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        p = self.collect(3)
        sysm = [{"source": {"id": 1, "label": "fa", "customer": "Acme", "vendor": "pure"}, "collected_at": "2026-01-01T00:00:00Z", "facts": p, "history": []}]
        js = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "direct_docs.js")
        code = "const D=require(process.argv[1]);console.log(D.build(process.argv[3],JSON.parse(process.argv[2]),{}))"
        want = {"capacity": ["## Space analysis", "## Busiest volumes at the last reading"], "protection": ["## SafeMode and snapshot protection", "## Protection groups in detail"],
                "security": ["## Array settings", "## Management access"], "handover": ["## Host connectivity", "## Hosts without redundant paths", "## Network interfaces"], "risk": ["## Host connectivity"]}
        for kind, heads in want.items():
            r = subprocess.run([node, "-e", code, js, json.dumps(sysm), kind], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            for h in heads:
                self.assertIn(h, r.stdout, kind)
            self.assertNotIn("undefined", r.stdout, kind)
            self.assertNotIn("NaN", r.stdout, kind)


class OntapAnalysisTests(unittest.TestCase):
    """tools/direct_ontap_analysis.py: licences, spares, inodes, snapshots, ports, Fibre Channel, giveback (simulated clusters and synthetic answers)."""

    def collect(self, seed, **fail):
        s = Sim("ontap", seed=seed, fail=fail or None).start()
        try:
            r = do.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"username": s.user, "password": s.password}, scheme="http", sleep=lambda x: None)
        finally:
            s.stop()
        self.assertTrue(r["ok"], r["error"])
        return r["payload"]

    def ids(self, p):
        return [f["id"] for f in p["findings"]]

    def test_findings_and_blocks_from_a_simulated_cluster(self):
        p = self.collect(5)
        a = p["analysis"]
        self.assertEqual(a["family"], "ontap")
        for k in ("license-expiring", "spares-none", "inodes-80", "mtu-mismatch", "giveback-failed"):
            self.assertIn(k, self.ids(p), k)
        for k in ("snapshots-over-reserve", "efficiency-off", "fc-port-down"):   # data, not findings: neither the system nor Active IQ reports them as faults
            self.assertNotIn(k, self.ids(p), k)
        self.assertEqual(a["volume_analysis"]["inodes_80"][0]["volume"], "svm0:vol_009")
        self.assertEqual(a["volume_analysis"]["no_efficiency_count"], 2)
        self.assertEqual(a["qos_policies"][0]["name"], "gold")
        self.assertEqual(a["drive_firmware_mixed"], ["X371"])
        self.assertEqual(a["fc_ports"][1]["state"], "offline")

    def test_a_failed_optional_read_is_not_taken_as_nothing(self):
        p = self.collect(5, missing=["/api/network/fc/ports", "/api/storage/qos/policies", "/api/storage/disks"])
        self.assertNotIn("fc_ports", p["analysis"])
        self.assertNotIn("qos_policies", p["analysis"])
        self.assertNotIn("spares", p["analysis"])
        self.assertNotIn("fc-port-down", self.ids(p))
        self.assertNotIn("spares-none", self.ids(p))

    def test_expiry_and_partitioned_drives(self):
        import direct_ontap_analysis as oa
        from datetime import datetime, timezone
        now = datetime(2026, 10, 28, tzinfo=timezone.utc)
        an, f = oa.analyse({"licenses": [{"name": "old", "state": "compliant", "licenses": [{"expiry_time": "2026-10-01T00:00:00Z"}]}, {"name": "never", "state": "compliant", "licenses": [{"expiry_time": "2099-01-01T00:00:00Z"}]}],
                            "disks": [{"container_type": "aggregate", "type": "ssd", "node": {"name": "n1"}}, {"container_type": "shared", "type": "ssd", "node": {"name": "n1"}}]}, {}, now=now)
        self.assertEqual([x["id"] for x in f], ["license-expired"])
        self.assertEqual(an["licences"][0]["name"], "old")
        self.assertEqual(oa.analyse({}, {})[0], {})


class FlashBladeDepthTests(unittest.TestCase):
    """FlashBlade snapshots, quotas and object access keys (tools/direct_pure_analysis.py, _fb_depth)."""

    def collect(self, **fail):
        s = Sim("fb", seed=3, fail=fail or None).start()
        try:
            r = dp.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"api_token": s.token}, scheme="http", sleep=lambda x: None)
        finally:
            s.stop()
        self.assertTrue(r["ok"])
        return r["payload"]

    def test_snapshots_quotas_and_keys(self):
        p = self.collect()
        a = p["analysis"]
        ids = [f["id"] for f in p["findings"]]
        self.assertEqual(a["fs_snapshots"]["without_snapshots"], ["fs-00", "fs-05"])
        self.assertEqual(a["quotas"]["near_limit"][0]["name"], "alice")
        self.assertEqual(len(a["access_keys"]["older_than_year"]), 2)
        for k in ("fs-no-snapshot", "quota-near-limit", "access-key-old"):
            self.assertIn(k, ids)

    def test_unread_snapshots_are_not_called_missing(self):
        p = self.collect(missing=["file-system-snapshots", "object-store-access-keys"])
        self.assertNotIn("fs_snapshots", p["analysis"])
        self.assertNotIn("access_keys", p["analysis"])
        self.assertNotIn("fs-no-snapshot", [f["id"] for f in p["findings"]])


class PureConnectorTests(unittest.TestCase):
    def test_hardware_ports_are_joined_to_interfaces(self):
        s = Sim("fa", seed=3).start()
        try:
            r = dp.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"api_token": s.token}, scheme="http", sleep=lambda x: None)
        finally:
            s.stop()
        ports = r["payload"]["analysis"]["hw_ports"]
        self.assertEqual(len(ports), 12)
        eth4 = [p for p in ports if p["name"] == "CT0.ETH4"][0]
        self.assertEqual((eth4["kind"], eth4["speed_gbps"], eth4["address"], eth4["group"]), ("eth", 25.0, "192.0.2.11", "CT0"))
        self.assertEqual([p["status"] for p in ports if p["name"] == "CT1.ETH5"], ["unused"])
