"""Release gate: the Storage Architecture document counts the same units as the rest of the app, for EVERY customer.

Phase 1 reads the app's own counts per customer (_unitOf: cluster, grid, node, array, appliance controller) in one browser session.
Phase 2 builds the document model for every customer in parallel (one worker per core, on a local copy of the database, which is much faster than the
synced folder) and compares the counts. Every difference is printed as soon as it is found; exit code 1 when any remains.

    python tools/dev/architecture_check.py [--customer "<part of a name>" ...] [--workers 14]

Also checks per customer: no cluster or array named after a StorageGRID node, no grid named after its admin node, no ONTAP cluster above its usable
capacity without tiered data to explain it. Customer names stay on the console: nothing is written to a tracked file.
"""
import argparse
import concurrent.futures as cf
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

JS = """() => { const by = {};
  state.systems.forEach(s => { if (!s.customerName || s._direct) return; const e = by[s.customerName] = by[s.customerName] || { cluster: new Set(), grid: new Set(), node: new Set(), array: new Set(), appliance: new Set(), mc: new Set() };
    const u = _unitOf(s); if (u.kind === 'cluster' && s.isMetroCluster) e.mc.add(u.key); if (u.kind === 'cluster') e.cluster.add(u.key); else if (u.kind === 'grid') e.grid.add(u.key); else if (u.kind === 'node') e.node.add(u.key);
    else if (u.kind === 'array') (u.appliance ? e.appliance : e.array).add(u.key);
    // Active IQ's own parentGrid tag (platformExtras.parentGrid) is what architecture_model.py's gridNodes.applianceControllers counts for a StorageGRID-family record
    // folded into its grid (its facts["parent"] branch) -- a plain grid-topology-member node with no parentGrid of its own lands in the document's gridrecs/shells
    // instead, a different metric, so it must not be added here. kind 'array' (eseries family) already goes through parentGrid via _eseriesRole/the branch above.
    if (u.kind === 'grid' && (s.platformExtras || {}).parentGrid) e.appliance.add('ctrl:' + s.serialNumber); });
  const live = state.systems.filter(s => s.customerName && !s._direct), eos = {}, fnd = {};   // the app's own End of Support view and its cluster list, which the document must agree with
  _eoslRows(live).forEach(r => { (eos[r.customer] = eos[r.customer] || {})[String(r.name).toLowerCase()] = r.eos == null ? null : new Date(r.eos).toISOString().slice(0, 10); });
  getClusters(live).forEach(c => { (fnd[c.customer] = fnd[c.customer] || []).push(String(c.name).toLowerCase()); });
  return Object.entries(by).map(([n, e]) => ({ name: n, eos: eos[n] || {}, fnd: fnd[n] || [], cluster: e.cluster.size, grid: e.grid.size, node: e.node.size, array: e.array.size, appliance: e.appliance.size, mc: e.mc.size })); }"""

ESER = ("E_SERIES", "ESERIES")

# systems collected directly: one of each kind the collectors produce, read by the app exactly as it reads them (direct_bridge.records_from_facts)
GATE = "Gate Demo (direct)"
JS_DIRECT = """(recs) => { state.systems = recs; _unitMemo = new WeakMap(); _sgMap = null; _sgMapN = -1;
  const e = { cluster: new Set(), grid: new Set(), node: new Set(), array: new Set(), appliance: new Set() };
  recs.forEach(s => { const u = _unitOf(s); if (u.kind === 'cluster') e.cluster.add(u.key); else if (u.kind === 'grid') e.grid.add(u.key); else if (u.kind === 'node') e.node.add(u.key);
    else if (u.kind === 'array') (u.appliance ? e.appliance : e.array).add(u.key);
    if (u.kind === 'grid' && (s.platformExtras || {}).parentGrid) e.appliance.add('ctrl:' + s.serialNumber); });
  return { cluster: e.cluster.size, grid: e.grid.size, node: e.node.size, array: e.array.size, appliance: e.appliance.size }; }"""


def direct_entries():
    def ent(name, product, model="", nodes=1, cap=None, serial=None):
        ident = {"name": name, "product": product, "model": model, "os_version": "x"}
        if serial:
            ident["serial"] = serial
        if product == "ONTAP":
            ident["models"] = [model or "AFF A400"]; ident["serials"] = ["%s-%d" % (serial or name, i) for i in range(nodes)]
        return {"source": {"customer": GATE, "site": "Site A", "label": name}, "collected_at": "2026-12-16T00:00:00Z",
                "facts": {"identity": ident, "capacity": cap or {"size_tb": 100.0, "used_tb": 40.0, "total_tb": 100.0},
                          "nodes": [{"name": "%s-%02d" % (name, i + 1), "serial": "%s-%d" % (serial or name, i), "model": model or "AFF A400"} for i in range(nodes)]}}
    return [ent("clu-a", "ONTAP", nodes=2, serial="1001"), ent("clu-b", "ONTAP", nodes=4, serial="1002"), ent("grid-main", "StorageGRID", nodes=6),
            ent("arr-standalone-01", "E-Series", model="EF600", serial="2001"), ent("arr-standalone-02", "E-Series", model="E2860", serial="2002"),
            ent("StorageGRID-site1-sn01", "E-Series", model="2806", serial="3001"), ent("site2-sg-st02", "E-Series", model="SG6060", serial="3002")]


def _norm(p):
    return str(p).upper().replace("-", "_")


def check_one(args):
    db, x = args
    import architecture_model as A
    m = A.build_model(db, [x["name"]])
    if m.get("error"):
        return x["name"], None, []
    cl = m["clusters"]
    mod = {"grid": len({g["name"] for g in m["grids"]}), "array": sum(1 for c in cl if _norm(c["platform"]) in ESER), "appliance": m["gridNodes"]["applianceControllers"],
           "node": m["gridNodes"]["records"], "cluster": sum(1 for c in cl if _norm(c["platform"]) not in ESER + ("STORAGEGRID",))}
    mod["mc"] = sum(1 for c in cl if c.get("metrocluster"))   # clusters with a MetroCluster configuration, as the app counts them (isMetroCluster)
    diff = {k: (x[k], mod[k]) for k in mod if x[k] != mod[k]}
    eosm, fnd = x.get("eos") or {}, set(x.get("fnd") or [])
    ins = [c for c in cl if c.get("insight")]
    base = lambda n: re.sub(r" \(\w+\)$", "", n.lower())   # the app names several arrays with no name of their own alike; the document adds the serial number
    eosm = {**{base(k): v for k, v in eosm.items()}, **eosm}
    fnd = fnd | {base(k) for k in fnd}
    probs = [f"{c['name']}: end of hardware support {c['insight']['life']['eos']} in the document, {eosm.get(c['name'].lower(), 'missing')} in the app's End of Support view" for c in ins
             if c["name"].lower() in eosm and eosm[c["name"].lower()] != c["insight"]["life"]["eos"] and base(c["name"]) == c["name"].lower()]
    probs += [f"{c['name']}: not in the app's End of Support view" for c in ins if c["name"].lower() not in eosm and base(c["name"]) not in eosm]
    probs += [f"{c['name']}: not in the app's cluster list, so the document cannot show its findings" for c in ins if c["name"].lower() not in fnd and base(c["name"]) not in fnd]
    probs += [f"{c['name']}: capacity from the harvest ({c['insight']['capacity']['usable']} TB usable) differs from the snapshot capacity ({c['usableTB']} TB)" for c in ins
              if c.get("platform") == "ONTAP" and c["insight"].get("capacity") and c["usableTB"] and abs(c["insight"]["capacity"]["usable"] - c["usableTB"]) > max(1.0, 0.02 * c["usableTB"])]
    probs += [f"groups hold {sum(len(g['clusters']) for g in m['groups'])} clusters, the document lists {len(cl)}" for _ in [0] if sum(len(g["clusters"]) for g in m["groups"]) != len(cl)]
    probs += [f"cluster named after a StorageGRID node: {c['name']}" for c in cl if re.match(r"storagegrid[-_]", str(c["name"]), re.I) and _norm(c["platform"]) != "STORAGEGRID"]
    probs += [f"MetroCluster cluster {c['name']} names a partner that is not in the document: {c['metroPartner']}" for c in cl if c.get("metroPartner") and c["metroPartner"] not in {d["name"] for d in cl}]
    probs += [f"MetroCluster cluster {c['name']} is paired with {c['metroPartner']} but that cluster does not name it back" for c in cl if c.get("metroPartner") and {d["name"]: d.get("metroPartner") for d in cl}.get(c["metroPartner"]) != c["name"]]
    alnum = lambda n: re.sub(r"[^a-z0-9]", "", str(n).lower())
    names = {alnum(d["name"]): d for d in cl}
    probs += [f"MetroCluster cluster {c['name']}: Active IQ names the DR cluster {c['metroDrNamed']}, which is a cluster here, but the partner shown is {c.get('metroPartner')}" for c in cl
              if c.get("metroDrNamed") and alnum(c["metroDrNamed"]) in names and names[alnum(c["metroDrNamed"])]["name"] != c["name"] and c.get("metroPartner") != names[alnum(c["metroDrNamed"])]["name"]]
    probs += [f"grid has no name of its own in Active IQ, so it is named after a node or cluster field: {g['name']}" for g in m["grids"] if g.get("nameSource") == "cluster field"]
    probs += capacity_probs(ins)
    return x["name"], diff, probs


def capacity_probs(ins):
    """usedTB is logical (pre-efficiency); usableTB is physical raw capacity -- a good dedup/compression ratio lets logical used legitimately
    exceed physical usable (architecture_insight.py:278 already treats logical = reduction x physUsed the same way). Compare physical used, when
    the insight has it, instead of the raw logical number, so an efficient system is not flagged for nothing."""
    return [f"{c['name']}: physical used {c['insight']['capacity']['physUsed']} TB above usable {c['usableTB']} TB with no tiered data" for c in ins
            if _norm(c["platform"]) == "ONTAP" and c["usableTB"] > 0 and c["insight"].get("capacity") and c["insight"]["capacity"].get("physUsed")
            and c["insight"]["capacity"]["physUsed"] > c["usableTB"] * 1.02 and not c["tieredTB"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--customer", action="append", default=[])
    ap.add_argument("--workers", type=int, default=14)
    a = ap.parse_args()
    import devlib
    from playwright.sync_api import sync_playwright
    devlib.start_server()
    try:
        with sync_playwright() as p:
            b, pg = devlib.open_fleet(p)
            apps = pg.evaluate(JS)
            import direct_bridge
            recs = [r for e in direct_entries() for r in direct_bridge.records_from_facts(e)]
            direct_app = pg.evaluate(JS_DIRECT, recs)
            b.close()
    finally:
        devlib.stop_server()
    if a.customer and not any("direct" in c.lower() for c in a.customer):
        direct_app = None
    if a.customer:
        apps = [x for x in apps if any(c.lower() in x["name"].lower() for c in a.customer)]
    print(f"app counts read for {len(apps)} customers; copying the database to a local folder ...", flush=True)
    tmp = tempfile.mkdtemp(prefix="arch_check_")
    try:
        shutil.copy2(os.path.join(ROOT, "aiq_cache.db"), os.path.join(tmp, "aiq_cache.db"))
        os.makedirs(os.path.join(tmp, "data"))
        facts = os.path.join(ROOT, "data", "arch_grid_facts.json")
        if not os.path.exists(facts):   # build it once here, so the workers do not each parse the harvest cache
            import architecture_model as A
            A.build_model(os.path.join(ROOT, "aiq_cache.db"), [apps[0]["name"]])
        shutil.copy2(facts, os.path.join(tmp, "data", "arch_grid_facts.json"))
        dbp = os.path.join(tmp, "aiq_cache.db")
        bad = done = 0
        big_first = sorted(apps, key=lambda x: -(x["cluster"] + x["grid"] + x["node"] + x["array"] + x["appliance"]))
        with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
            for name, diff, probs in ex.map(check_one, [(dbp, x) for x in big_first], chunksize=2):
                done += 1
                if diff or probs:
                    bad += 1
                    print(f"{name}: app vs document {diff}" if diff else name, flush=True)
                    for q in probs[:6]:
                        print("   ", q, flush=True)
                if done % 50 == 0:
                    print(f"  ... {done}/{len(apps)} checked, {bad} with differences", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if direct_app is not None:   # the systems collected directly, through the same model with the direct entries
        import architecture_model as A
        m = A.build_model(os.path.join(ROOT, "aiq_cache.db"), [GATE], direct_entries())
        cl = m["clusters"]
        mod = {"grid": len({g["name"] for g in m["grids"]}), "array": sum(1 for c in cl if _norm(c["platform"]) in ESER), "appliance": m["gridNodes"]["applianceControllers"],
               "node": m["gridNodes"]["records"], "cluster": sum(1 for c in cl if _norm(c["platform"]) not in ESER + ("STORAGEGRID",))}
        diff = {k: (direct_app[k], mod[k]) for k in mod if direct_app[k] != mod[k]}
        if diff:
            bad += 1
            print(f"systems collected directly: app vs document {diff}", flush=True)
        print("systems collected directly: " + ("DIFFERENT" if diff else "app and document agree") + f" {direct_app}")
    print(f"{len(apps)} customers checked, {bad} with differences")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
