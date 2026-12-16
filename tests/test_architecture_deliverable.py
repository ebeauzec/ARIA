"""Architecture Document: the model reads sites, functions and SnapMirror links from stored data with their evidence, and the deliverable is part of the Action Planner
and of Download All. Demo data only. The JS part needs Playwright."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8139")
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "dev"))
import architecture_model as A  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None


def _z(o):
    return zlib.compress(json.dumps(o).encode())


def _vol(name, svm, typ, size=10):
    return {"name": name, "vserver": svm, "provisioning": {"type": typ}, "capacity": {"sizeKB": size * 2 ** 30, "usedKB": 2 ** 30}, "protocols": ["NFS"],
            "isEncrypted": True, "snapshotCount": 0, "state": "online"}


def _db():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    db = sqlite3.connect(f.name)
    db.execute("create table system_snapshots(serial_number, snapshot_date, customer_name, system_name, snapshot_json)")
    db.execute("create table aiq_raw(serial_number, typename, field, data_z, is_latest)")
    db.execute("create table lun_latest(serial_number, usable_kib, used_kib)")
    for ser, name, city, vols in (("A1", "XDC1_PROD_SH", "Alpha", [_vol("db_ora_01", "SAN_A", "RW"), _vol("trident_pvc_1", "K8S", "RW")]),
                                  ("B1", "YDC1_DR_SH", "Beta", [_vol("db_ora_01", "SAN_DR", "DP")])):
        cfg = {"cluster": name, "model": "AFF-A400", "usableTB": 100, "usedTB": 40}
        for d, u in (("2026-12-01", 40), ("2026-12-10", 44)):
            db.execute("insert into system_snapshots values(?,?,?,?,?)", (ser, d, "Demo", name, json.dumps({"cfg": dict(cfg, usedTB=u), "platform": "ONTAP"})))
        db.execute("insert into aiq_raw values(?,?,?,?,1)", (ser, "ONTAPSystem", "site", _z({"city": city}), ))
        db.execute("insert into aiq_raw values(?,?,?,?,1)", (ser, "ONTAPSystem", "storageVolumes", _z({"volumes": vols}), ))
    db.commit(); db.close()
    return f.name


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = _db(); cls.m = A.build_model(cls.path, ["Demo"])

    def test_snapmirror_source_is_read_from_the_destination_volume_name(self):
        l = [x for x in self.m["links"] if x["kind"] == "snapmirror"]
        self.assertEqual([(x["from"], x["to"], x["volumes"]) for x in l], [("XDC1_PROD_SH", "YDC1_DR_SH", 1)])

    def test_function_comes_with_evidence(self):
        c = {x["name"]: x for x in self.m["clusters"]}["XDC1_PROD_SH"]
        ids = {f["id"]: f for f in c["functions"]}
        self.assertIn("kubernetes", ids); self.assertTrue(ids["kubernetes"]["evidence"])

    def test_change_over_the_snapshots_is_the_difference_of_first_and_last(self):
        c = {x["name"]: x for x in self.m["clusters"]}["XDC1_PROD_SH"]
        self.assertEqual((c["changeTB"], c["changeDays"]), (4.0, 9))

    def test_unknown_customer_gives_an_error_not_a_crash(self):
        self.assertIn("error", A.build_model(self.path, ["Nobody"]))


def _direct_entry(cluster, relationships=None, names=None, peers=None, site="Gamma"):
    return {"source": {"customer": "Demo", "site": site, "label": cluster}, "collected_at": "2026-12-12T00:00:00Z",
            "facts": {"identity": {"product": "ONTAP", "name": cluster, "models": ["AFF-A250"]}, "nodes": [{"name": cluster + "-01"}, {"name": cluster + "-02"}],
                      "capacity": {"size_tb": 50.0, "used_tb": 20.0}, "volumes": {"names": names or [], "encrypted": 3, "anti_ransomware": {"enabled": 1}, "by_state": {"online": 3}},
                      "protection": {"relationships": relationships or [], "peers": peers or [], "metrocluster": None}}}


class ConsistencyRuleTests(unittest.TestCase):
    def test_the_same_finding_title_on_other_systems_is_not_a_duplicate_of_the_upgrade_step(self):
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        i = src.index("'plan-finding-listed-twice'"); seg = src[i - 900:i]
        self.assertIn("!_planShare(u, p)", seg)
        self.assertIn("const _planShare = (a, b) =>", src)


class DirectCollectionTests(unittest.TestCase):
    """Systems collected directly are read from the system itself: relationships and peers are confirmed, not inferred."""

    @classmethod
    def setUpClass(cls):
        cls.path = _db()
        rel = [{"source": "SAN_A:db_ora_01", "destination": "SAN_DR:db_ora_01", "source_cluster": "XDC1_PROD_SH", "destination_cluster": "YDC1_DR_SH", "policy_type": "async_mirror", "healthy": True, "lag_hours": 1.0},
               {"source": "SAN_A:db_ora_02", "destination": "SAN_DR:db_ora_02", "source_cluster": "XDC1_PROD_SH", "destination_cluster": "YDC1_DR_SH", "policy_type": "async_mirror", "healthy": False, "lag_hours": 30.0}]
        cls.m = A.build_model(cls.path, ["Demo"], [_direct_entry("YDC1_DR_SH", rel, peers=[{"name": "XDC1_PROD_SH", "status": "available"}]),
                                                   _direct_entry("ZDC9_NEW", names=[["trident_pvc_9", "K8S", "rw", 10, 1], ["trident_pvc_10", "K8S", "rw", 10, 1], ["trident_pvc_11", "K8S", "rw", 10, 1]])])

    def test_confirmed_link_replaces_the_inferred_one(self):
        kinds = [(l["kind"], l.get("from"), l.get("to"), l.get("volumes")) for l in self.m["links"] if l["kind"].startswith("snapmirror")]
        self.assertEqual(kinds, [("snapmirror-confirmed", "XDC1_PROD_SH", "YDC1_DR_SH", 2)])

    def test_confirmed_link_reports_health_and_lag(self):
        l = [x for x in self.m["links"] if x["kind"] == "snapmirror-confirmed"][0]
        self.assertEqual((l["unhealthy"], l["maxLagHours"], l["confidence"]), (1, 30.0, "confirmed"))

    def test_peers_are_confirmed_links(self):
        self.assertTrue([x for x in self.m["links"] if x["kind"] == "peer" and set(x["between"]) == {"XDC1_PROD_SH", "YDC1_DR_SH"}])

    def test_a_directly_collected_cluster_missing_from_the_history_is_still_described(self):
        c = {x["name"]: x for x in self.m["clusters"]}["ZDC9_NEW"]
        self.assertEqual((c["source"], c["city"], c["usableTB"], c["nodes"]), ("direct", "Gamma", 50.0, 2))
        self.assertIn("kubernetes", [f["id"] for f in c["functions"]])        # read from the volume names the collector kept
        self.assertEqual(c["volumes"]["encrypted"], 3)
        self.assertIsNone(c["volumes"]["noSnapshot"])                           # the collector lists at most 50 volumes: not a count

    def test_sources_are_counted(self):
        self.assertEqual(self.m["sources"], {"Active IQ": 1, "Active IQ and direct": 1, "direct": 1})

    def test_collector_keeps_cluster_names_and_volume_names(self):
        src = (ROOT / "tools" / "direct_ontap.py").read_text(encoding="utf-8")
        self.assertIn('"source_cluster": g(r, "source.cluster.name")', src)
        self.assertIn('"names": [[v.get("name")', src)


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class DeliverableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5 && !!window.compileArchitectureMd", timeout=420000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close(); cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_it_is_in_the_planner_and_in_download_all(self):
        r = self.page.evaluate("() => ({ cat: _DELIVERABLE_CATEGORIES.TAM.includes('ARCHITECTURE'), jobs: _allDeliverableJobs().some(j => j.label === 'ARCHITECTURE'), reader: _renderDocumentsByReader().indexOf('ARCHITECTURE') > 0 })")
        self.assertTrue(r["cat"] and r["jobs"] and r["reader"], r)

    def test_document_and_diagram_are_built_from_a_model(self):
        r = self.page.evaluate("""() => { const m = %s; return { md: compileArchitectureMd(m, 'Customer: Demo'), svg: _archDiagramSvg(m) }; }""" % json.dumps({
            "clusters": [{"name": "C1", "city": "Alpha", "nodes": 2, "usableTB": 100, "usedTB": 40, "models": ["AFF-A400"], "functions": [{"label": "VMware datastores", "kinds": 2, "confidence": "high", "evidence": ["cluster name 'C1_ESX' contains esx"]}], "group": "VMware datastores", "volumes": {"vols": 10, "encrypted": 10, "noSnapshot": 5, "offline": 0, "arp": 0}}],
            "groups": [{"city": "Alpha", "group": "VMware datastores", "clusters": ["C1"], "nodes": 2, "usableTB": 100, "usedTB": 40, "changeTB": 4, "comparable": 1}],
            "links": [{"kind": "snapmirror", "from": "C1", "to": "C2", "volumes": 3, "method": "destination volumes matched to same-name sources", "confidence": "high"}],
            "inferences": [], "grid": None, "limits": ["Active IQ gives no peer data."]}))
        for w in ("Storage Architecture", "1. Summary", "How the groups were inferred".title().replace("The", "the"), "Links between systems", "contains esx", "Active IQ gives no peer data"):
            self.assertIn(w.lower(), r["md"].lower(), w)
        self.assertIn("Alpha", r["svg"]); self.assertIn("VMware datastores", r["svg"])


if __name__ == "__main__":
    unittest.main()
