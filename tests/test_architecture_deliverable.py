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
    db.execute("create table wl_archive_systems(serial)")
    db.execute("create table wl_returned(serial)")
    for ser, name, city, vols in (("A1", "XDC1_PROD_SH", "Alpha", [_vol("db_ora_01", "SAN_A", "RW"), _vol("trident_pvc_1", "K8S", "RW")]),
                                  ("B1", "YDC1_DR_SH", "Beta", [_vol("db_ora_01", "SAN_DR", "DP")])):
        cfg = {"cluster": name, "model": "AFF-A400", "usableTB": 100, "usedTB": 40}
        for d, u in (("2026-12-01", 40), ("2026-12-10", 44)):
            db.execute("insert into system_snapshots values(?,?,?,?,?)", (ser, d, "Demo", name, json.dumps({"cfg": dict(cfg, usedTB=u), "platform": "ONTAP"})))
        db.execute("insert into aiq_raw values(?,?,?,?,1)", (ser, "ONTAPSystem", "site", _z({"city": city}), ))
        db.execute("insert into aiq_raw values(?,?,?,?,1)", (ser, "ONTAPSystem", "storageVolumes", _z({"volumes": vols}), ))
    # a grid record, an empty grid node record, and an appliance storage controller that Active IQ files as E-Series
    for ser, name, plat, model, raw in (("G1", "GridOne", "STORAGEGRID", "StorageGRID", {"gridSites": [{"name": "S1", "siteCapacity": {"reportedOn": "2026-12-05T00:00:00Z", "configured": {"reservedMetadataKiB": 0}},
                                                                                                         "monthlyCapacity": [{"month": "2026-%02d" % m, "configured": {"usedKiB": (100 + 10 * m) * 2 ** 30}} for m in range(1, 9)]}],
                                                                                         "gridName": "GridOne", "gridCapacity": {"configured": {"usedDataKiB": 180 * 2 ** 30}, "physical": {"actualKiB": 400 * 2 ** 30}}}),
                                        ("N1", None, "STORAGEGRID", "SG1000", {}), ("E1", "StorageGRID-n1", "E-SERIES", "2806", {})):
        db.execute("insert into system_snapshots values(?,?,?,?,?)", (ser, "2026-12-10", "Demo", name, json.dumps({"cfg": {"cluster": name, "model": model, "usableTB": 30, "usedTB": 29}, "platform": plat})))
        for f_, v_ in raw.items():
            db.execute("insert into aiq_raw values(?,?,?,?,1)", (ser, "StorageGrid", f_, _z(v_)))
    # systems the app leaves out: a NetApp manufacturing test unit, an archived system; two E-Series arrays that share the cluster field; one cluster spelled in two letter cases
    for ser, name, cl, plat in (("ZM1", "MFG_TEST_01_x", "MFG_TEST_01_x", "ONTAP"), ("ZA1", "OLDSYS-01", "OldSys", "ONTAP"), ("ZE2", "ARR_A", "SHARED", "E-SERIES"), ("ZE3", "ARR_B", "SHARED", "E-SERIES"),
                                ("ZC1", "Casey-01", "CaseyCl", "ONTAP"), ("ZC2", "casey-02", "CASEYCL", "ONTAP")):
        db.execute("insert into system_snapshots values(?,?,?,?,?)", (ser, "2026-12-10", "Demo", name, json.dumps({"cfg": {"cluster": cl, "model": "AFF-A400" if plat == "ONTAP" else "EF600", "usableTB": 10, "usedTB": 2}, "platform": plat})))
    db.execute("insert into wl_archive_systems values('ZA1')")
    # MetroCluster: two flagged clusters of the same model that differ in a site name (a pair), and one flagged cluster with no partner
    for ser, name, mc in (("ZMA", "MCX-SITEA-01", True), ("ZMB", "MCX-SITEB-01", True), ("ZMC", "LONELY-MC-01", True), ("ZMD", "ALPHA-ONE", "FAS8300"), ("ZME", "OMEGA-9", "FAS8300"), ("ZMF", "GAMMA-X", "FAS9500"), ("ZMG", "DELTA-Y", "FAS9500")):
        db.execute("insert into system_snapshots values(?,?,?,?,?)", (ser, "2026-12-10", "Demo", name + "-N1", json.dumps({"cfg": {"cluster": name, "model": "AFF-C30" if mc is True else mc, "metroCluster": True, "usableTB": 10, "usedTB": 2}, "platform": "ONTAP"})))
    # a cluster whose used capacity includes 25 TB tiered to an object store
    db.execute("insert into system_snapshots values(?,?,?,?,?)", ("T1", "2026-12-10", "Demo", "TDC1_SH", json.dumps({"cfg": {"cluster": "TDC1_SH", "model": "AFF-A400", "usableTB": 20, "usedTB": 30}, "platform": "ONTAP"})))
    db.execute("insert into aiq_raw values(?,?,?,?,1)", ("T1", "ONTAPSystem", "aggregates", _z({"aggregates": [{"tieredKB": 25 * 2 ** 30}]})))
    db.commit(); db.close()
    return f.name


_MC_FACTS = {"ZMD": {"cluster": "ALPHA-ONE", "dr": "OMEGA_9", "type": "FOUR_NODE_FABRIC"}, "ZME": {"cluster": "OMEGA-9", "dr": "ALPHA_ONE", "type": "FOUR_NODE_FABRIC"}}   # what Active IQ reports per node: the DR cluster and the configuration type


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = _db()
        real = A._grid_facts
        A._grid_facts = lambda db, p: dict(real(db, p), mc=_MC_FACTS)   # the harvest is not part of the fixture: hand the model what it would read from it
        try:
            cls.m = A.build_model(cls.path, ["Demo"])
        finally:
            A._grid_facts = real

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

    def test_grid_node_records_and_appliance_controllers_are_not_systems_of_their_own(self):
        names = {c["name"] for c in self.m["clusters"]}
        self.assertEqual(names & {"StorageGRID-n1", None}, set())
        self.assertEqual((self.m["gridNodes"]["records"], self.m["gridNodes"]["applianceControllers"]), (1, 1))

    def test_every_grid_is_listed_with_its_own_name_and_growth(self):
        g = self.m["grids"][0]
        self.assertEqual((g["name"], len(self.m["grids"]), g["growthTBPerMonth"]), ("GridOne", 1, 10.0))
        self.assertEqual((g["monthsTo85"], g["monthsTo100"]), (16.0, 22.0))              # (0.85 x 400 - 180) / 10 and (400 - 180) / 10, from the current figure
        c = {x["name"]: x for x in self.m["clusters"]}["GridOne"]
        self.assertEqual((c["usedTB"], c["usableTB"]), (g["usedTB"], g["totalTB"]))      # the group table reads the grid's own capacity record

    def test_tiered_data_is_reported_apart_from_local_used_capacity(self):
        c = {x["name"]: x for x in self.m["clusters"]}["TDC1_SH"]
        self.assertEqual((c["tieredTB"], c["usedTB"], c["usableTB"]), (25.0, 5.0, 20.0))

    def test_systems_the_app_leaves_out_are_not_counted(self):
        names = {c["name"] for c in self.m["clusters"]}
        self.assertEqual(names & {"MFG_TEST_01_x", "OldSys"}, set())

    def test_every_e_series_array_is_one_system_even_when_the_cluster_field_is_shared(self):
        self.assertEqual({c["name"] for c in self.m["clusters"] if c["platform"] == "E-SERIES" and c["name"].startswith("ARR_")}, {"ARR_A", "ARR_B"})

    def test_a_cluster_is_one_cluster_whatever_the_letter_case_of_its_name(self):
        cs = [c for c in self.m["clusters"] if c["name"].lower() == "caseycl"]
        self.assertEqual((len(cs), cs[0]["nodes"]), (1, 2))

    def test_metrocluster_clusters_are_marked_and_the_partner_is_paired_with_its_evidence(self):
        c = {x["name"]: x for x in self.m["clusters"]}
        self.assertEqual((c["MCX-SITEA-01"]["metrocluster"], c["MCX-SITEA-01"]["metroPartner"], c["MCX-SITEB-01"]["metroPartner"]), (True, "MCX-SITEB-01", "MCX-SITEA-01"))
        l = [x for x in self.m["links"] if x["kind"] == "metrocluster"]
        self.assertEqual(sorted((sorted(x["between"]), x["confidence"]) for x in l), sorted([(["MCX-SITEA-01", "MCX-SITEB-01"], "medium"), (["ALPHA-ONE", "OMEGA-9"], "confirmed"), (["DELTA-Y", "GAMMA-X"], "medium")]))

    def test_the_dr_cluster_active_iq_names_is_the_partner_and_the_configuration_type_is_kept(self):
        c = {x["name"]: x for x in self.m["clusters"]}
        l = [x for x in self.m["links"] if x["kind"] == "metrocluster" and "ALPHA-ONE" in x["between"]]
        self.assertEqual((c["ALPHA-ONE"]["metroPartner"], c["ALPHA-ONE"]["metroConfig"], "names the DR cluster" in l[0]["method"]), ("OMEGA-9", "four-node fabric-attached", True))   # OMEGA_9 matches OMEGA-9 ignoring punctuation

    def test_two_flagged_clusters_that_are_each_others_only_candidate_are_paired_with_their_evidence(self):
        l = [x for x in self.m["links"] if x["kind"] == "metrocluster" and "GAMMA-X" in x["between"]]
        self.assertEqual((len(l), "only remaining candidate" in l[0]["method"]), (1, True))

    def test_a_metrocluster_with_no_identifiable_partner_is_listed_not_guessed(self):
        c = {x["name"]: x for x in self.m["clusters"]}
        self.assertEqual((c["LONELY-MC-01"]["metrocluster"], c["LONELY-MC-01"]["metroPartner"], self.m["metroclusterUnpaired"]), (True, None, ["LONELY-MC-01"]))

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
        self.assertEqual(self.m["sources"], {"Active IQ": 13, "Active IQ and direct": 1, "direct": 1})

    def test_collector_keeps_cluster_names_and_volume_names(self):
        src = (ROOT / "tools" / "direct_ontap.py").read_text(encoding="utf-8")
        self.assertIn('"source_cluster": g(r, "source.cluster.name")', src)
        self.assertIn('"names": [[v.get("name")', src)


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
def _direct_platform_entry(name, product, cap=None, nodes=2, site="Delta"):
    return {"source": {"customer": "Demo", "site": site, "label": name}, "collected_at": "2026-12-16T00:00:00Z",
            "facts": {"identity": {"name": name, "product": product, "os_version": "x"}, "capacity": cap or {"total_tb": 100.0, "used_tb": 40.0}, "nodes": [{"name": "%s-%d" % (name, i)} for i in range(nodes)]}}


class DirectPlatformTests(unittest.TestCase):
    """Systems collected directly are listed like the same systems read through Active IQ (same platform names, a StorageGRID is a grid)."""
    @classmethod
    def setUpClass(cls):
        cls.path = _db()
        cls.m = A.build_model(cls.path, ["Demo"], [_direct_platform_entry("SGDIRECT1", "StorageGRID", {"total_tb": 100.0, "used_tb": 40.0, "metadata_tb": 1.0}, nodes=4), _direct_platform_entry("EDIRECT1", "E-Series"), _direct_platform_entry("ONDIRECT1", "ONTAP"),
                                                         _direct_platform_entry("StorageGRID-site1-sn01", "E-Series", {"size_tb": 50.0}), _direct_platform_entry("site2-st02", "E-Series", {"size_tb": 25.0})])

    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.path)

    def test_platform_names_are_those_of_active_iq(self):
        p = {c["name"]: c["platform"] for c in self.m["clusters"] if c["name"].endswith("DIRECT1")}
        self.assertEqual(p, {"SGDIRECT1": "STORAGEGRID", "EDIRECT1": "E-SERIES", "ONDIRECT1": "ONTAP"})

    def test_a_storagegrid_appliance_controller_collected_directly_belongs_to_a_grid(self):
        names = {c["name"] for c in self.m["clusters"]}
        self.assertEqual(("StorageGRID-site1-sn01" in names, "EDIRECT1" in names, self.m["gridNodes"]["applianceControllers"]), (False, True, 2))   # the one Active IQ lists plus this one

    def test_a_storagegrid_collected_directly_is_a_grid_with_its_own_capacity(self):
        g = {x["name"]: x for x in self.m["grids"]}["SGDIRECT1"]
        self.assertEqual((g["totalTB"], g["usedTB"], g["topologyNodes"], g["source"], g["series"]), (100.0, 41.0, 4, "direct", []))   # object data plus metadata, as Active IQ counts used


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
