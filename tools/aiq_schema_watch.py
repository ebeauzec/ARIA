"""Regular scan of the published Active IQ GraphQL schema.

    python tools/aiq_schema_watch.py            scan if the last scan is older than 7 days (the session-start routine does this), print the report
    python tools/aiq_schema_watch.py --force    scan now
    python tools/aiq_schema_watch.py --report   print the last report
    python tools/aiq_schema_watch.py --ack      mark the changes in the last report as seen

What it does
  * fetches the public schema (Apollo GraphOS Studio, the same one Apollo Studio / Apollo Desktop shows; no sign-in) and keeps an inventory of every type, field, argument and enum value;
  * compares it with the previous scan: new and removed queries, mutations, types, fields, arguments and enum values;
  * measures how much of the schema AutoTAM's harvest queries use, and which new fields it does not;
  * checks the list of OPPORTUNITIES below (fields that could fill a gap in a report or deliverable): each is "open" while any of its fields is published and not yet read by the harvest;
  * reads what the raw capture (tools/aiq_raw_capture.py) holds and where it fails.
The report goes to data/aiq_schema_report.json; maintenance.py prints it at session start so it is read and answered here.
"""
import datetime
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

try:
    import vendor_path  # noqa: F401  (the graphql-core copy shipped in vendor/)
except ImportError:
    pass

ROOT = Path(__file__).resolve().parents[1]
SCAN_DAYS = 7

# What the newly published fields could change in the reports and deliverables. 'paths' are Type.field; a path counts as taken when AutoTAM's harvest queries already read it.
OPPORTUNITIES = [
    {"id": "tier-size", "title": "Measured FabricPool / object-tier size", "paths": ["Aggregate.tieredKB", "Aggregate.tieringProvider", "Aggregate.tieringBuckets", "ONTAPSystemPhysicalCapacity.usedPerformanceTierKiB", "ONTAPPhysicalCapacity.usedPerformanceTierKiB"],
     "improves": "Capacity charts, documents and decks: replaces the inference that capacity above usable is an object tier with a measured tier figure (the open item in the handoff notes)."},
    {"id": "volume-efficiency", "title": "Volume efficiency detail", "paths": ["VolumeEfficiencySaved.compressedKiB", "VolumeEfficiencySaved.deduplicatedKiB", "VolumeEfficiencySaved.totalSavedKiB", "Volume.enabledEfficiencyFeatures", "Volume.autoSizeMode"],
     "improves": "Capacity & Efficiency deck and the efficiency findings: per-volume savings by technique, which features are on, autosize mode; dark-site parity for dataReductionRatio."},
    {"id": "risk-remediation", "title": "Risk remediation content", "paths": ["Risk.playbook", "Risk.mitigationAction", "Risk.upgradeCheckType", "RiskMetadata.correctiveAction", "RiskMetadata.potentialImpact", "RiskMetadata.cves", "RiskInstance.affectedObjects", "RiskInstance.systemManagerURL", "RiskInstance.umFixitInfo"],
     "improves": "Remediation procedures and findings (owner standing rule: collect as much remediation information as possible): Active IQ's own corrective action, impact, CVE list, the objects a risk affects and the System Manager link."},
    {"id": "drive-wear", "title": "Drive detail", "paths": ["Drive.powerOnHours", "Drive.slot", "Drive.primaryPath", "Drive.secondaryPath", "Drive.capacity", "Drive.serialNumber"],
     "improves": "Cabling & Shelves document and drive findings: drive age by power-on hours, slot, path and spare/capacity detail."},
    {"id": "shelf-ports", "title": "Shelf ports, bays and module type", "paths": ["Shelf.ports", "Shelf.bays", "Shelf.moduleType", "Shelf.devicePath", "ShelfSummary.endOfSupportDate"],
     "improves": "Cabling & Shelves: the shelf side of every cable, bay population, module types; shelf end-of-support dates."},
    {"id": "aggregate-detail", "title": "Aggregate capacity and RAID", "paths": ["Aggregate.capacity", "Aggregate.raidGroups", "Aggregate.volumeSummary", "Aggregate.isInactiveDataReportingEnabled"],
     "improves": "Aggregate findings and the capacity section: RAID group layout, volume summary, inactive-data reporting."},
    {"id": "firmware-insight", "title": "Fleet firmware insight", "paths": ["FirmwareInsight.outdatedSpBMCFirmwareCount", "FirmwareInsight.outdatedMotherBoardFirmwareCount", "FirmwareInsight.outdatedNVSRAMFirmwareCount", "SWRecommendationInsightSummary.affectedSystem"],
     "improves": "Operations & Lifecycle deck: Active IQ's own count of outdated firmware, to cross-check AutoTAM's counts."},
    {"id": "site-capacity", "title": "Site capacity and carbon", "paths": ["Site.capacity", "Site.monthlyCapacity", "Site.carbonEmission", "Summary.monthlyCarbonStatsSummary", "Summary.attributeHistory"],
     "improves": "Sustainability and trend sections: site-level capacity history and carbon emission; monthly summary history for the Time Machine."},
    {"id": "decommissioned", "title": "Decommissioned systems", "paths": ["Query.systems(includeAllStates)"],
     "improves": "Time Machine: tell a decommissioned system from one that stopped reporting (today it can only say 'last seen')."},
    {"id": "svm-s3-apps", "title": "SVMs, S3 buckets and applications per cluster", "paths": ["Cluster.storageVirtualMachines", "Cluster.s3Buckets", "Cluster.applications", "Cluster.CMNotifications", "Cluster.isBlueXpConnected"],
     "improves": "SVM & Network Health and the Technical Account Plan: SVM, S3 and application inventory; BlueXP connection; Cloud Manager notifications."},
    {"id": "luns-namespaces", "title": "LUN and namespace identity", "paths": ["LUN.path", "LUN.svmName", "LUN.iops", "Namespace.name", "Namespace.iops"],
     "improves": "SAN documentation: named LUNs and namespaces with their IOPS."},
    {"id": "volume-performance", "title": "Volume performance, workloads and recommendations", "paths": ["Volume.performanceSummary", "Volume.workloads", "Volume.volumeRecommendations", "Volume.qosPolicyGroup", "Volume.tieringMinimumCoolingDays"],
     "improves": "Workload and performance sections: measured volume performance, workload tags, Active IQ's per-volume recommendations."},
    {"id": "new-platforms", "title": "ASA r2, AFX and unified clusters", "paths": ["ASAR2Cluster.storagePods", "AFXCluster.storagePods", "UnifiedONTAPCluster.namespaces", "ASAR2Cluster.luns"],
     "improves": "Support for the newer ONTAP platforms: storage pods, namespaces, LUNs on ASA r2 and AFX."},
    {"id": "cvo", "title": "Cloud Volumes ONTAP detail", "paths": ["CloudVolumeONTAP.instanceID", "CloudVolumeONTAP.faultDomain", "CloudVolumeONTAP.accountID", "CloudVolumeONTAP.CPUPlatform", "CloudVolumeONTAP.imageID"],
     "improves": "Cloud Volumes ONTAP estate section: instance, account, fault domain and image, which today are blank for most CVO systems."},
    {"id": "storagegrid-nodes", "title": "StorageGRID node record", "paths": ["StorageGridNode.softwareVersion", "StorageGridNode.platformType", "StorageGridNode.recommendedOSVersion", "StorageGrid.storageGridSoftwareVersion", "StorageGrid.contract", "StorageGrid.endOfSupport"],
     "improves": "StorageGRID gaps listed in the handoff notes (sites, licence, contract, end of support); per-node release and recommendation."},
    {"id": "lifecycle", "title": "Lifecycle history", "paths": ["System.lifecycleReviews", "System.lifecycleUserActionHistory", "ONTAPSystem.lifecycleUserActionHistory", "Query.GetProductMilestones", "Query.supportOfferings"],
     "improves": "Lifecycle and renewal sections: what was done about each lifecycle event, product milestones and support offerings."},
]


def _paths(root):
    d = Path(root) / "data"
    return {"data": d, "report": d / "aiq_schema_report.json", "inventory": d / "aiq_schema_inventory.json", "sdl": d / "aiq_schema.graphql"}


def _jload(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def inventory(schema):
    """{kind/name: {field: 'ReturnType(arg,arg)'}} for objects, interfaces, inputs; enums as sorted value lists."""
    from graphql import is_object_type, is_interface_type, is_input_object_type, is_enum_type
    inv = {}
    for name, t in schema.type_map.items():
        if name.startswith("__"):
            continue
        if is_object_type(t) or is_interface_type(t):
            inv[name] = {f: str(fd.type) + "(" + ",".join(sorted(fd.args)) + ")" for f, fd in t.fields.items()}
        elif is_input_object_type(t):
            inv["input " + name] = {f: str(fd.type) for f, fd in t.fields.items()}
        elif is_enum_type(t):
            inv["enum " + name] = sorted(t.values)
    return inv


def diff(old, new):
    out = {"addedTypes": [], "removedTypes": [], "added": [], "removed": [], "changed": []}
    if not old:
        return out
    for t in sorted(set(new) - set(old)):
        out["addedTypes"].append(t)
    for t in sorted(set(old) - set(new)):
        out["removedTypes"].append(t)
    for t in sorted(set(new) & set(old)):
        a, b = old[t], new[t]
        if isinstance(b, list):
            for v in sorted(set(b) - set(a)):
                out["added"].append(f"{t}.{v}")
            for v in sorted(set(a) - set(b)):
                out["removed"].append(f"{t}.{v}")
            continue
        for f in sorted(set(b) - set(a)):
            out["added"].append(f"{t}.{f}")
        for f in sorted(set(a) - set(b)):
            out["removed"].append(f"{t}.{f}")
        for f in sorted(set(a) & set(b)):
            if a[f] != b[f]:
                out["changed"].append(f"{t}.{f}: {a[f]} -> {b[f]}")
    return out


def used_fields(schema, root=ROOT):
    """(used {Type: set(field)}, used query roots) from the queries AutoTAM's harvest sends (api_queries.json through the server's own builders)."""
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(Path(root) / "tools"))
    import io, contextlib
    from graphql import parse, visit, TypeInfo, TypeInfoVisitor, Visitor
    with contextlib.redirect_stdout(io.StringIO()):
        import server as S
    A = S._A
    vals = dict(after=A("after", "x"), scope=A("scope", "W"), product_types=A("product_types", "FILER"), nested_after=A("nested_after", "5"), watchlist_id="W", customer_id="C", nagp_id="N",
                serial="S", versions='["9.1"]', risk_ids='["R1"]', call=A("sustainability_call_scoped", "W"))
    cfg = S._api_cfg()
    frags = cfg.get("fragments") if isinstance(cfg.get("fragments"), dict) else cfg
    lists = [k for k, v in frags.items() if k.isupper() and "_FIELDS" in k and isinstance(v, str) and (v.lstrip().startswith(("hostName", "serialNumber")) or "... on " in v)]
    texts = []
    for name in S._api_cfg()["graphql"]:
        if name == "systems_page":
            texts += [S._Q(name, fields=S._frag(f), **vals) for f in lists]
        else:
            texts.append(S._Q(name, **vals))
    used, roots = {}, set()

    class V(Visitor):
        def __init__(self, ti):
            super().__init__()
            self.ti = ti

        def enter_field(self, node, *a):
            p, fd = self.ti.get_parent_type(), self.ti.get_field_def()
            if p is not None and fd is not None:
                used.setdefault(p.name, set()).add(node.name.value)
                if p.name in ("Query", "Mutation"):
                    roots.add(p.name + "." + node.name.value)
    for t in texts:
        try:
            ti = TypeInfo(schema)
            visit(parse(t), TypeInfoVisitor(ti, V(ti)))
        except Exception:
            pass
    used["__frags"] = set(lists)
    return used, roots


ARG_READ_BY = {"Query.systems(includeAllStates)": "RETIRED_SYSTEMS_FIELDS"}      # the harvest reads decommissioned systems with its states argument in this fragment


def _opportunity_status(op, schema, used):
    open_f, taken, gone = [], [], []
    for p in op["paths"]:
        if "(" in p:                       # an argument, e.g. Query.systems(includeAllStates)
            root, arg = p.split("(")[0], p.split("(")[1].rstrip(")")
            t, f = root.split(".")
            fd = schema.type_map[t].fields.get(f) if t in schema.type_map else None
            if fd and arg in fd.args and ARG_READ_BY.get(p) in used.get("__frags", set()):
                taken.append(p)
            else:
                (open_f if fd and arg in fd.args else gone).append(p)
            continue
        t, f = p.split(".")
        tt = schema.type_map.get(t)
        if tt is None or f not in getattr(tt, "fields", {}):
            gone.append(p)
        elif f in used.get(t, set()) or ((t + "." + f) in used.get("__roots", set())):
            taken.append(p)
        else:
            open_f.append(p)
    return {"id": op["id"], "title": op["title"], "improves": op["improves"], "open": open_f, "taken": taken, "gone": gone, "status": "open" if open_f else "taken"}


def _raw_state(root):
    db_path = Path(root) / "aiq_cache.db"
    if not db_path.exists():
        return None
    try:
        db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
        rows = db.execute("SELECT COUNT(*), COUNT(DISTINCT serial_number), COUNT(DISTINCT field) FROM aiq_raw").fetchone()
        run = db.execute("SELECT started_at, finished_at, status, summary_json FROM aiq_raw_runs ORDER BY run_id DESC LIMIT 1").fetchone()
        db.close()
        sm = json.loads(run[3] or "{}") if run else {}
        return {"rows": rows[0], "systems": rows[1], "fields": rows[2], "lastRun": run[0] if run else None, "status": run[2] if run else None,
                "failed": (sm.get("packsFailed") or []) + (sm.get("rootsFailed") or [])}
    except Exception:
        return None


def populated(root, ops, limit=400000):
    """Once the raw capture holds data: for each open opportunity field, in how many of the first `limit` stored values does the key carry a real (not null) value? {path: count}; {} without data."""
    import re
    import zlib
    db_path = Path(root) / "aiq_cache.db"
    if not db_path.exists():
        return {}
    want = {pth: re.compile(r'"%s":(?!null)' % re.escape(pth.split(".")[-1].split("(")[0])) for o in ops for pth in o["open"] if "(" not in pth}
    if not want:
        return {}
    counts = {k: 0 for k in want}
    try:
        db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        for (z,) in db.execute("SELECT data_z FROM aiq_raw WHERE is_latest=1 LIMIT ?", (limit,)):
            txt = zlib.decompress(z).decode("utf-8", "replace")
            for k, rx in want.items():
                if rx.search(txt):
                    counts[k] += 1
        db.close()
    except Exception:
        return {}
    return counts


def scan(root=ROOT, force=False, now=None):
    """Scan the schema, write the report, return it (or a short dict when the last scan is recent)."""
    p = _paths(root)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    prev_report = _jload(p["report"])
    if not force and prev_report.get("at"):
        try:
            last = datetime.datetime.fromisoformat(prev_report["at"])
            if (now - last).days < SCAN_DAYS:
                prev_report["skipped"] = f"scanned {prev_report['at'][:10]}, next after {SCAN_DAYS} days"
                return prev_report
        except ValueError:
            pass
    sys.path.insert(0, str(Path(root) / "tools"))
    import aiq_raw_capture as rc
    from graphql import build_schema
    try:
        sdl, published = rc._fetch_sdl()
    except Exception as e:
        return {**prev_report, "error": "the schema could not be fetched: " + str(e)[:120], "failedAt": now.isoformat()}
    p["data"].mkdir(parents=True, exist_ok=True)
    p["sdl"].write_text(sdl, encoding="utf-8")
    (p["data"] / "aiq_schema.json").write_text(json.dumps({"publishedAt": published, "fetchedAt": now.isoformat()}), encoding="utf-8")   # the capture reads this copy
    schema = build_schema(sdl)
    inv, old_inv = inventory(schema), _jload(p["inventory"])
    d = diff(old_inv, inv) if old_inv else {"addedTypes": [], "removedTypes": [], "added": [], "removed": [], "changed": []}
    p["inventory"].write_text(json.dumps(inv), encoding="utf-8")
    used, roots = used_fields(schema, root)
    from graphql import is_object_type, is_interface_type
    obj_total = sum(len(t.fields) for n, t in schema.type_map.items() if not n.startswith("__") and (is_object_type(t) or is_interface_type(t)) and n not in ("Query", "Mutation"))
    obj_used = sum(len(v) for k, v in used.items() if k not in ("Query", "Mutation") and not k.startswith("__"))
    qf, mf = schema.type_map["Query"].fields, schema.type_map["Mutation"].fields
    q_used = sum(1 for r in roots if r.startswith("Query."))
    m_used = sum(1 for r in roots if r.startswith("Mutation."))
    used_all = dict(used)
    new_unused = [x for x in d["added"] if "." in x and not x.split(".")[0].startswith(("enum ", "input ")) and x.split(".")[1] not in used.get(x.split(".")[0], set())]
    ops = [_opportunity_status(o, schema, used_all) for o in OPPORTUNITIES]
    pop = populated(root, ops)
    for o in ops:
        o["populated"] = {k: pop[k] for k in o["open"] if k in pop}
    report = {"at": now.isoformat(), "publishedAt": published, "previousPublishedAt": prev_report.get("publishedAt"), "baseline": not old_inv,
              "changes": d, "changed": bool(old_inv and any(d[k] for k in ("addedTypes", "removedTypes", "added", "removed", "changed"))), "acknowledged": False,
              "coverage": {"queryFields": len(qf), "queryFieldsUsed": q_used, "mutationFields": len(mf), "mutationFieldsUsed": m_used, "objectFields": obj_total, "objectFieldsUsed": obj_used},
              "newAndUnused": new_unused[:60], "opportunities": ops, "raw": _raw_state(root)}
    p["report"].write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def summary(r, limit=6):
    """The report as lines of text."""
    if not r or not r.get("at"):
        return ["Active IQ schema: no scan yet (python tools/aiq_schema_watch.py --force)."]
    cv = r.get("coverage", {})
    out = [f"Active IQ schema (published {str(r.get('publishedAt'))[:10]}, scanned {r['at'][:10]}): the harvest reads {cv.get('queryFieldsUsed')} of {cv.get('queryFields')} queries, {cv.get('mutationFieldsUsed')} of {cv.get('mutationFields')} mutations and {cv.get('objectFieldsUsed')} of {cv.get('objectFields')} fields."]
    if r.get("error"):
        out.append("  The last scan failed: " + r["error"])
    ch = r.get("changes") or {}
    if r.get("baseline"):
        out.append("  First scan: this is the baseline, changes are reported from the next scan.")
    elif r.get("changed"):
        out.append(f"  CHANGED since {str(r.get('previousPublishedAt'))[:10]}: {len(ch.get('addedTypes', []))} new types, {len(ch.get('removedTypes', []))} removed, {len(ch.get('added', []))} fields added, {len(ch.get('removed', []))} removed, {len(ch.get('changed', []))} altered."
                   + ("" if not r.get("acknowledged") else " (seen)"))
        for k, lab in (("added", "added"), ("removed", "REMOVED"), ("changed", "altered")):
            if ch.get(k):
                out.append(f"    {lab}: " + "; ".join(ch[k][:limit]) + (f"; and {len(ch[k]) - limit} more" if len(ch[k]) > limit else ""))
    else:
        out.append("  No change in the published schema since the last scan.")
    open_ops = [o for o in r.get("opportunities", []) if o["status"] == "open"]
    gone = [o for o in r.get("opportunities", []) if o["gone"]]
    out.append(f"  Opportunities still open: {len(open_ops)} of {len(r.get('opportunities', []))} (published fields the harvest does not read yet that could fill a gap): " + ", ".join(o["title"] for o in open_ops[:8]) + ".")
    if (r.get("raw") or {}).get("rows") and any(o.get("populated") for o in open_ops):
        out.append("  Already in the raw capture with a real value: " + "; ".join(f"{o['title']} ({sum(1 for v in o['populated'].values() if v)} of {len(o['open'])} fields filled)" for o in open_ops if o.get("populated"))[:600])
    if gone:
        out.append("  Fields an opportunity relied on that are no longer published: " + "; ".join(x for o in gone for x in o["gone"][:2]))
    rw = r.get("raw")
    if rw:
        out.append(f"  Raw capture: {rw['rows']} stored values, {rw['systems']} systems, {rw['fields']} distinct fields; last run {rw['status']}" + (f"; failed: {', '.join(rw['failed'][:5])}" if rw.get("failed") else "") + ".")
    else:
        out.append("  Raw capture: nothing stored yet (it runs after the next harvest).")
    return out


def needs_attention(r):
    return bool(r and (r.get("error") or (r.get("changed") and not r.get("acknowledged"))))


def ack(root=ROOT):
    p = _paths(root)
    r = _jload(p["report"])
    if r:
        r["acknowledged"] = True
        p["report"].write_text(json.dumps(r, indent=1), encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--ack" in args:
        ack()
        print("acknowledged")
    elif "--report" in args:
        _r = _jload(_paths(ROOT)["report"])
        if isinstance(_r, dict):
            _r["raw"] = _raw_state(ROOT) or _r.get("raw")        # the live state, not the one saved with the weekly scan
            _ops = [o for o in _r.get("opportunities", []) if o.get("status") == "open"]
            _pop = populated(ROOT, _ops)              # counted over every stored value, so the figures are current
            for o in _ops:
                o["populated"] = {k: _pop[k] for k in o["open"] if k in _pop}
        print("\n".join(summary(_r)))
    else:
        rep = scan(ROOT, force="--force" in args)
        print("\n".join(summary(rep)))
