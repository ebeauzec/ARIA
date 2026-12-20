"""Architecture model of one customer, read from what AutoTAM already stored (daily snapshots, the raw Active IQ cache and the LUN tables).

Nothing here asks Active IQ for more: the schema exposes no peer clusters, no SnapMirror destinations and no initiator groups, so every
link between systems is an INFERENCE and is returned with its evidence and a confidence. Each inference is one record:
    {"claim": ..., "evidence": [...], "method": ..., "confidence": "high|medium|low"}
so a document can show how every statement was reached.

    python tools/architecture_model.py "Customer name or part of it" > model.json

The words used to read a function from a name live in tools/architecture_rules.json (product level, no customer names).
"""
import collections
import datetime
import json
import re
import sqlite3
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import architecture_insight   # noqa: E402
KIB_TB = 2 ** 30
_RULES = None


def rules():
    global _RULES
    if _RULES is None:
        _RULES = json.loads((HERE / "architecture_rules.json").read_text(encoding="utf-8"))
    return _RULES


def _words(text):
    return [w for w in re.split(r"[^a-z0-9]+", str(text or "").lower()) if w]


def _raw(db, serial, field, typename):
    r = db.execute("select data_z from aiq_raw where serial_number=? and typename=? and field=? and is_latest=1", (serial, typename, field)).fetchone()
    if not r:
        return None
    try:
        return json.loads(zlib.decompress(r[0]).decode())
    except Exception:
        return None


def _grid_facts(db, db_path):
    """The grid topologies ARIA built from Active IQ (grid name, and for every site the nodes with host name, serial number, type and model), and the parent grid Active IQ names for
    appliance controllers. They sit in the harvest cache, which is large (hundreds of MB): the small extract is kept in data/arch_grid_facts.json, keyed by the harvest times."""
    try:
        key = [list(r) for r in db.execute("select account_id, harvested_at from harvest_cache_meta order by account_id")]
    except Exception:
        return {"grids": {}, "parent": {}, "retired": [], "mc": {}, "sf": {}, "cb": {}}
    if not key:
        return {"grids": {}, "parent": {}, "retired": [], "mc": {}, "sf": {}, "cb": {}}
    path = Path(db_path).resolve().parent / "data" / "arch_grid_facts.json"
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached.get("key") == key and "active" in cached and "mc" in cached and "sf" in cached:
            return cached
    except Exception:
        pass
    grids, parent, retired, active, mc, sf, cb = {}, {}, set(), set(), {}, {}, {}
    seen_cl = {}
    for (acc,) in db.execute("select account_id from harvest_cache_accounts"):
        blob = db.execute("select result_json from harvest_cache_accounts where account_id=?", (acc,)).fetchone()[0]
        try:
            hv = json.loads(blob)
            systems = hv.get("systems") or []
            active |= {str(x.get("serialNumber")) for x in systems}
            retired |= {str(o.get("serialNumber")) for o in (hv.get("retiredSystems") or []) if o.get("serialNumber")}   # decommissioned, inactive or obsolete in Active IQ: the app lists none of them (unless another account lists it as active)
        except Exception:
            continue
        for sy in systems:
            tp = sy.get("storagegridTopology")
            if tp:
                grids[str(sy.get("serialNumber"))] = {"gridName": tp.get("gridName"), "gridId": tp.get("gridId"), "primaryAdmin": tp.get("primaryAdminNodeName"), "installedNodeCount": tp.get("installedNodeCount"),
                                                       "sites": [{"name": st.get("name"), "nodes": [{"host": n.get("hostName"), "serial": n.get("serialNumber"), "type": n.get("storageNodeType"), "model": n.get("applianceModel") or n.get("applianceType")}
                                                                                                   for n in (st.get("nodes") or [])]} for st in (tp.get("sites") or [])]}
            if sy.get("isMetroCluster") or sy.get("mcDrClusterName"):   # the DR cluster Active IQ names for this node, and the configuration type (four-node / eight-node fabric, IP)
                mc[str(sy.get("serialNumber"))] = {"cluster": sy.get("clusterName"), "dr": sy.get("mcDrClusterName") or "", "type": sy.get("mcConfigType") or ""}
            sf[str(sy.get("serialNumber"))] = architecture_insight.node_facts(sy)   # lifecycle, versions, findings, uptime, shelves, ports (see architecture_insight.py)
            ckey = (acc, str(sy.get("customerName")), str(sy.get("clusterName") or sy.get("serialNumber")).lower())
            blk = architecture_insight.shared_block(sy)   # the nodes of a cluster repeat these fields and not all are as fresh: merged to the best of each
            if blk:
                if ckey in seen_cl:
                    architecture_insight.merge_blocks(cb[seen_cl[ckey]], blk)
                else:
                    cb[str(sy.get("serialNumber"))] = blk; seen_cl[ckey] = str(sy.get("serialNumber"))
            pg = (sy.get("platformExtras") or {}).get("parentGrid")
            if pg:
                parent[str(sy.get("serialNumber"))] = pg
        del systems, blob
    out = {"key": key, "grids": grids, "parent": parent, "retired": sorted(retired - active), "active": sorted(active), "mc": mc, "sf": sf, "cb": cb}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out), encoding="utf-8")
    except Exception:
        pass
    return out


# the platform names Active IQ uses, so a system collected directly is listed like the same system read through Active IQ
_PLATFORM = {"ONTAP": "ONTAP", "ESERIES": "E-SERIES", "SANTRICITY": "E-SERIES", "STORAGEGRID": "STORAGEGRID", "CLOUDVOLUMESONTAP": "Cloud Volumes ONTAP", "ONTAPSELECT": "ONTAP-SELECT"}


def _tiered_tb(db, serial):
    """Data of this node that sits in an object-store tier (FabricPool): Active IQ counts it in the cluster's used capacity, but it is not on the local usable capacity."""
    a = _raw(db, serial, "aggregates", "ONTAPSystem")
    a = a.get("aggregates") if isinstance(a, dict) else a
    return sum((x.get("tieredKB") or 0) for x in (a or []) if isinstance(x, dict)) / KIB_TB


def _norm_volume(name):
    n = str(name or "").lower()
    n = re.sub(r"(^|[_\-])(dr|dst|dest|mirror|vault|copy)([_\-]|$)", r"\1\3", n)
    n = re.sub(r"(_dr|_dst|_mirror|_copy|_vault)$", "", n)
    return re.sub(r"[_\-]+", "_", n).strip("_")


def classify(texts, source):
    """Score the function rules on a list of names. Returns {function id: [evidence strings]}."""
    hits = collections.defaultdict(list)
    for fn in rules()["functions"]:
        ws = set(fn["words"])
        for t in texts:
            found = sorted(set(_words(t)) & ws)
            if found:
                hits[fn["id"]].append(f"{source} '{t}' contains {', '.join(found)}")
    return hits


def build_model(db_path, customer_like, direct=None):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return _build_model(db, db_path, customer_like, direct)
    finally:
        db.close()


def _build_model(db, db_path, customer_like, direct=None):
    if isinstance(customer_like, (list, tuple)):
        names = [str(x) for x in customer_like if x]
        where, args = "customer_name in (%s)" % ",".join("?" * len(names)), names
    else:
        where, args = "customer_name like ?", [f"%{customer_like}%"]
    rows = db.execute("select serial_number, max(snapshot_date), system_name, customer_name, snapshot_json from system_snapshots "
                      "where " + where + " group by serial_number", args).fetchall() if args else []
    wanted = set(customer_like) if isinstance(customer_like, (list, tuple)) else None
    dentries = [e for e in (direct or []) if (e.get("facts") or {}).get("identity") and ((e.get("source") or {}).get("customer") in wanted if wanted is not None else customer_like.lower() in str((e.get("source") or {}).get("customer") or "").lower())]
    if not rows and not dentries:
        return {"error": "no systems for that customer"}
    try:   # systems Active IQ lists as decommissioned, inactive or obsolete are archived by the app and are in no list or total, unless they have returned
        archived = {r_[0] for r_ in db.execute("select serial from wl_archive_systems")} - {r_[0] for r_ in db.execute("select serial from wl_returned")}
    except Exception:
        archived = set()
    facts = _grid_facts(db, db_path)
    archived |= set(facts.get("retired") or [])
    live = set(facts.get("active") or [])   # the systems the current Active IQ harvest lists as active: the app lists no others, and older snapshots of systems that dropped out stay in the store
    sysrec = {}
    for s, d, n, cust, j in rows:
        if s in archived or (live and s not in live):
            continue
        if re.match(r"MFG_TEST", str(n or ""), re.I):   # NetApp's manufacturing test units that Active IQ lists under a customer: left out everywhere in the app (_isMfgTestSystem)
            continue
        snap = json.loads(j)
        cfg = snap.get("cfg") or {}
        sysrec[s] = {"serial": s, "name": n, "customer": cust, "cluster": cfg.get("cluster") or n or s, "model": cfg.get("model"),
                     "platform": snap.get("platform") or cfg.get("platform"), "osVersion": snap.get("osVersion"), "cfg": cfg, "lastSeen": d,
                     "snapMirrorCount": snap.get("snapMirrorCount")}
    if not sysrec and not dentries:
        return {"error": "none of the customer's systems is listed as active by Active IQ (decommissioned, inactive, obsolete or no longer reported), so there is nothing to draw"}
    # an E-Series array is one system per serial number (the app keys it so); Active IQ gives several arrays the same cluster field, so use the system name, made unique by the serial
    es = [x for x in sysrec.values() if str(x["platform"] or "").upper().replace("-", "_") in ("E_SERIES", "ESERIES")]
    names = collections.Counter(str(x["name"] or x["serial"]) for x in es)
    for x in es:
        nm_ = str(x["name"] or x["serial"]); x["cluster"] = nm_ if names[nm_] == 1 else f"{nm_} ({x['serial']})"
    spell = {}   # one cluster, whatever the letter case of its name (the app does the same): the first spelling seen wins
    for x in sysrec.values():
        if str(x["platform"] or "").upper().replace("-", "_") not in ("E_SERIES", "ESERIES") and isinstance(x["cluster"], str):
            x["cluster"] = spell.setdefault(x["cluster"].lower(), x["cluster"])
    # ---- what is not a system of its own. Active IQ files a StorageGRID appliance's storage controller as an E-Series system, and lists grid nodes that report nothing
    # as StorageGRID systems with no name: both belong to a grid (the same rules the app uses: _eseriesRole, _gridManagedSan), so neither is a cluster or an array here.
    topo_node = {}   # serial / lower-case host name of every node in a grid topology -> (grid name, site, node type, model)
    for gs, gf in facts["grids"].items():
        for st in gf["sites"]:
            for n in st["nodes"]:
                v = (gf["gridName"], st["name"], n.get("type"), n.get("model"))
                if n.get("serial"):
                    topo_node[str(n["serial"])] = v
                if n.get("host"):
                    topo_node[str(n["host"]).lower()] = v
    all_serials = set(sysrec)
    gridrecs, shells, appliances = [], [], []
    for s_ in list(sysrec):
        r_ = sysrec[s_]; pl = str(r_["platform"] or "").upper().replace("-", "_"); mdl = str(r_["model"] or ""); nm = str(r_["name"] or "")
        in_topo = s_ in topo_node or nm.lower() in topo_node
        if s_ in facts["parent"]:   # Active IQ's own platformExtras.parentGrid for this node (read by the app the same way, _grid_facts/_eseriesRole): the most reliable signal there is, ahead of whatever the system's own "platform" string says for the day -- that string can be frozen at "StorageGRID" for the rest of the day by the cross-account tie-break in server.py's _capture_snapshots while Active IQ's own parentGrid still names this node's real grid
            appliances.append(r_); del sysrec[s_]
        elif pl == "STORAGEGRID" or (in_topo and pl not in ("E_SERIES", "ESERIES")):   # a grid node's own platform string is not always "StorageGRID" (a services appliance deployed as a VM can report e.g. "SG vSphere"); the grid topology itself, read independently of that string, is the reliable signal
            if s_ in facts["grids"] or _raw(db, s_, "gridSites", "StorageGrid") or _raw(db, s_, "gridCapacity", "StorageGrid"):
                gridrecs.append(s_)
            else:
                shells.append(r_); del sysrec[s_]
                r_["mappedGrid"] = (topo_node.get(str(s_)) or topo_node.get(nm.lower()) or (facts["parent"].get(str(s_)) and (facts["parent"][str(s_)],)) or (None,))[0]   # the grid whose topology lists this record, as the app reads it (_sgGridNameOf)
        elif pl in ("E_SERIES", "ESERIES"):
            pg = _raw(db, s_, "parentGrid", "SantricitySystem")
            if (isinstance(pg, dict) and pg.get("gridName")) or s_ in topo_node or nm.lower() in topo_node or re.match(r"sgf?\d", mdl, re.I) or re.match(r"storagegrid[-_]", nm, re.I) or re.search(r"(^|[-_])sg[-_]", nm, re.I):
                appliances.append(r_); del sysrec[s_]
    # ---- clusters, sites
    clusters = collections.OrderedDict()
    for r in sysrec.values():
        c = clusters.setdefault(r["cluster"], {"name": r["cluster"], "serials": [], "models": set(), "platform": r["platform"], "osVersion": r["osVersion"],
                                               "city": None, "snapMirrorCount": 0, "usableTB": 0.0, "usedTB": 0.0, "tieredTB": 0.0, "nodes": 0})
        c["serials"].append(r["serial"]); c["models"].add(str(r["model"])); c["nodes"] += 1
        c["usableTB"] += r["cfg"].get("usableTB") or 0; c["usedTB"] += r["cfg"].get("usedTB") or 0
        if str(r["platform"]).upper() == "ONTAP":
            c["tieredTB"] += _tiered_tb(db, r["serial"])
        c["snapMirrorCount"] = max(c["snapMirrorCount"], r["snapMirrorCount"] or 0)
        site = _raw(db, r["serial"], "site", "ONTAPSystem") or _raw(db, r["serial"], "site", "SantricitySystem") or _raw(db, r["serial"], "site", "StorageGrid")
        if isinstance(site, dict) and site.get("city") and not c["city"]:
            c["city"] = site.get("city")
    inferences = []
    # name prefix -> city, learned from the clusters that have a city
    pref = collections.defaultdict(collections.Counter)
    for c in clusters.values():
        p = re.match(r"[A-Za-z]+", c["name"])
        if c["city"] and p:
            pref[p.group(0).lower()][c["city"]] += 1
    prefix_city = {}
    for p, cnt in pref.items():
        city, n = cnt.most_common(1)[0]
        if n / sum(cnt.values()) >= rules()["min_site_prefix_confidence"] and sum(cnt.values()) >= 2:
            prefix_city[p] = city
            inferences.append({"claim": f"Cluster names starting '{p.upper()}' are in {city}", "method": "name prefix compared with the city Active IQ gives",
                               "evidence": [f"{n} of {sum(cnt.values())} clusters with that prefix and a city are in {city}"], "confidence": "high" if n >= 5 else "medium"})
    for c in clusters.values():
        c["siteSource"] = "Active IQ site record" if c["city"] else None
        if not c["city"] and not re.search(r"\bcvo|cdvm|cloud volumes", " ".join(map(str, c["models"])) + " " + str(c["platform"]), re.I):   # a cloud system has no site, whatever its name prefix says
            p = re.match(r"[A-Za-z]+", c["name"])
            if p and p.group(0).lower() in prefix_city:
                c["city"] = prefix_city[p.group(0).lower()]; c["siteSource"] = "name prefix"
        c["models"] = sorted(m_ for m_ in c["models"] if m_ and m_.upper() not in ("UNKNOWN", "NONE"))
        if not c["city"] and re.search(r"\bcvo|cdvm|cloud volumes", " ".join(c["models"]) + " " + str(c["platform"]), re.I):
            c["city"] = "Cloud"; c["siteSource"] = "cloud-based system (no site; the region is not reported)"
    # ---- systems collected directly (tools/direct_*.py): the system's own answers, used where Active IQ has none and to confirm what is otherwise inferred
    direct_by_cluster = {}
    direct_appliances = []   # directly collected E-Series systems that are a StorageGRID appliance's storage controller (the app's rules, _eseriesRole): part of a grid, not an array
    for e in dentries:
        f = e["facts"]; ident = f["identity"]; name = ident.get("name")
        if not name:
            continue
        if _PLATFORM.get(str(ident.get("product") or "").upper().replace("-", "").replace("_", "").replace(" ", "")) == "E-SERIES" and (
                re.match(r"sgf?\d", str(ident.get("model") or ""), re.I) or re.match(r"storagegrid[-_]|(^|[-_])sg[-_]", str(name), re.I)):
            cap_ = f.get("capacity") or {}
            direct_appliances.append({"model": ident.get("model"), "cfg": {"usableTB": cap_.get("size_tb") or cap_.get("total_tb") or 0.0}})
            continue
        direct_by_cluster[name] = e
        if name not in clusters:
            cap = f.get("capacity") or {}
            clusters[name] = {"name": name, "serials": [], "models": set(ident.get("models") or [ident.get("model") or ident.get("product") or ""]), "platform": _PLATFORM.get(str(ident.get("product") or "").upper().replace("-", "").replace("_", "").replace(" ", "")) or (str(ident.get("product") or "").upper() or None),
                              "osVersion": ident.get("os_version"), "city": None, "snapMirrorCount": 0, "nodes": len(f.get("nodes") or []) or 1,
                              "usableTB": cap.get("size_tb") or cap.get("total_tb") or 0.0, "usedTB": cap.get("used_tb") or 0.0, "tieredTB": 0.0}
        c = clusters[name]
        cap_ = f.get("capacity") or {}
        if not c["usableTB"] and (cap_.get("size_tb") or cap_.get("total_tb")):
            c["usableTB"] = cap_.get("size_tb") or cap_.get("total_tb"); c["usedTB"] = cap_.get("used_tb") or c["usedTB"]
        if not c["city"] and (e.get("source") or {}).get("site"):
            c["city"] = e["source"]["site"]; c["siteSource"] = "collection source (site entered by the owner)"
    # ---- volumes, LUN counts, protocols, SVMs per cluster
    vols = []
    for r in sysrec.values():
        sv = (_raw(db, r["serial"], "storageVolumes", "ONTAPSystem") or {}).get("volumes") or []
        for v in sv:
            if v.get("isRoot") or str(v.get("name") or "").startswith("vol0"):
                continue
            vs = v.get("vserver"); vs = vs.get("name") if isinstance(vs, dict) else vs
            cap = v.get("capacity") or {}
            vols.append({"cluster": r["cluster"], "svm": vs, "name": v.get("name"), "type": (v.get("provisioning") or {}).get("type"),
                         "sizeTB": (cap.get("sizeKB") or 0) / KIB_TB, "usedTB": (cap.get("usedKB") or 0) / KIB_TB, "protocols": v.get("protocols") or [],
                         "encrypted": bool(v.get("isEncrypted")), "arp": bool(v.get("isARPEnabled")), "snapshots": v.get("snapshotCount") or 0,
                         "state": v.get("state")})
    have_vols = {v["cluster"] for v in vols}
    for name, e in direct_by_cluster.items():
        if name in have_vols:
            continue
        for row in ((e["facts"].get("volumes") or {}).get("names") or []):
            vols.append({"cluster": name, "svm": row[1], "name": row[0], "type": "DP" if str(row[2]).lower() == "dp" else "RW", "sizeTB": (row[3] or 0) / 1024, "usedTB": (row[4] or 0) / 1024,
                         "protocols": [], "encrypted": False, "arp": False, "snapshots": 1, "state": "online", "direct": True})
    luns = collections.defaultdict(lambda: [0, 0.0, 0.0])
    s2c = {s: r["cluster"] for s, r in sysrec.items()}
    for s, u, d in (db.execute("select serial_number, usable_kib, used_kib from lun_latest where serial_number in (%s)" % ",".join("?" * len(s2c)), list(s2c)) if s2c else []):
        c = s2c.get(s)
        if c:
            x = luns[c]; x[0] += 1; x[1] += (u or 0) / KIB_TB; x[2] += (d or 0) / KIB_TB
    per = collections.defaultdict(lambda: {"vols": 0, "sizeTB": 0.0, "usedTB": 0.0, "protocols": collections.Counter(), "svms": collections.Counter(),
                                           "volNames": [], "dp": 0, "offline": 0, "encrypted": 0, "arp": 0, "noSnapshot": 0})
    for v in vols:
        p = per[v["cluster"]]; p["vols"] += 1; p["sizeTB"] += v["sizeTB"]; p["usedTB"] += v["usedTB"]; p["svms"][v["svm"]] += 1; p["volNames"].append(v["name"])
        for x in v["protocols"]:
            p["protocols"][x] += 1
        p["dp"] += v["type"] == "DP"; p["offline"] += str(v["state"] or "online").lower() != "online"
        p["encrypted"] += v["encrypted"]; p["arp"] += v["arp"]; p["noSnapshot"] += v["snapshots"] == 0
    for name, e in direct_by_cluster.items():
        if name in have_vols or name not in per:
            continue
        vi = e["facts"].get("volumes") or {}; p = per[name]
        p["encrypted"] = vi.get("encrypted") or 0; p["arp"] = (vi.get("anti_ransomware") or {}).get("enabled", 0)
        p["offline"] = (vi.get("by_state") or {}).get("offline", 0); p["noSnapshot"] = None   # the collector lists at most 50 volumes without a snapshot policy: not a count
    # ---- function of each cluster, with evidence
    for c in clusters.values():
        p = per.get(c["name"]); texts = []
        hits = collections.defaultdict(list)
        for fid, ev in classify([c["name"]], "cluster name").items():
            hits[fid] += ev
        if p:
            for fid, ev in classify(list(p["svms"]), "SVM").items():
                hits[fid] += ev[:3]
            words = collections.Counter(w for n in p["volNames"] for w in set(_words(n)))
            for fn in rules()["functions"]:
                n = sum(words[w] for w in fn["words"])
                if n >= max(3, 0.05 * p["vols"]):
                    hits[fn["id"]].append(f"{n} volume names contain {', '.join(w for w in fn['words'] if words[w])}")
        conf = {f["id"]: f["confidence"] for f in rules()["functions"]}
        c["functions"] = [{"id": fid, "label": next(f["label"] for f in rules()["functions"] if f["id"] == fid), "evidence": ev[:6],
                           "kinds": len({e.split(" ")[0] for e in ev}), "confidence": ("high" if conf[fid] == "high" or len({e.split(" ")[0] for e in ev}) >= 2 and conf[fid] == "medium" else conf[fid])}
                          for fid, ev in sorted(hits.items(), key=lambda kv: -len(kv[1]))][:5]
        if p:
            c["volumes"] = {k: (dict(v) if isinstance(v, collections.Counter) else v) for k, v in p.items() if k != "volNames"}
            c["volumes"]["sizeTB"] = round(c["volumes"]["sizeTB"], 1); c["volumes"]["usedTB"] = round(c["volumes"]["usedTB"], 1)
            c["volumes"]["svms"] = dict(p["svms"])
        l = luns.get(c["name"])
        c["luns"] = {"count": l[0], "provisionedTB": round(l[1], 1), "usedTB": round(l[2], 1)} if l else None
        c["tieredTB"] = round(c["tieredTB"], 1)
        c["usableTB"] = round(c["usableTB"], 1); c["usedTB"] = round(max(c["usedTB"] - c["tieredTB"], 0.0), 1)   # used on the local capacity; the tiered part is reported apart
    # ---- links between clusters
    links = []
    byname = collections.defaultdict(list)
    for v in vols:
        if v["type"] != "DP":
            byname[_norm_volume(v["name"])].append(v)
    dest = collections.defaultdict(lambda: collections.Counter()); unmatched = collections.Counter(); desttb = collections.Counter()
    for v in vols:
        if v["type"] != "DP":
            continue
        cand = [y for y in byname.get(_norm_volume(v["name"]), []) if y["cluster"] != v["cluster"]]
        if cand:
            y = min(cand, key=lambda y: abs(y["sizeTB"] - v["sizeTB"])); dest[(y["cluster"], v["cluster"])][(y["svm"], v["svm"])] += 1; desttb[(y["cluster"], v["cluster"])] += v["usedTB"]
        else:
            unmatched[(v["cluster"], v["svm"])] += 1
    for (src, dst), cnt in dest.items():
        n = sum(cnt.values())
        links.append({"kind": "snapmirror", "from": src, "to": dst, "volumes": n, "usedTB": round(desttb[(src, dst)], 1), "svmPairs": [f"{a} -> {b} ({k})" for (a, b), k in cnt.most_common(4)],
                      "method": "destination volumes (type DP) matched to a read-write volume of the same name on another cluster",
                      "confidence": "high" if n >= 5 else "medium"})
    for (c, svm), n in unmatched.items():
        links.append({"kind": "snapmirror-source-missing", "to": c, "svm": svm, "volumes": n,
                      "method": "destination volumes (type DP) with no same-name source among the harvested systems",
                      "note": "the source is outside the data Active IQ gives for this customer", "confidence": "medium"})
    # symmetric twins: many read-write volume names present on exactly two clusters
    twin = collections.Counter()
    for names, vs_ in byname.items():
        cl = sorted({y["cluster"] for y in vs_})
        if len(cl) == 2 and not names.startswith(("vol", "root")):
            twin[tuple(cl)] += 1
    for (a, b), n in twin.items():
        if n >= 15:
            links.append({"kind": "twin", "between": [a, b], "volumes": n, "method": "the same read-write volume names exist on both clusters",
                          "note": "mirrored or symmetric builds (for example one cloud zone per city); not proof of replication", "confidence": "medium"})
    # eSIM-style pairs by name: X and X_DR
    names = set(clusters)
    for n in names:
        m = re.match(r"^(.*?)[_\-]DR$", n, re.I)
        if m and m.group(1) in names:
            a, b = clusters[m.group(1)], clusters[n]
            same = abs(a["usableTB"] - b["usableTB"]) < 0.05 * max(a["usableTB"], 1)
            links.append({"kind": "dr-name", "from": m.group(1), "to": n, "method": "cluster names differ only by a DR suffix" + ("; usable capacity equal" if same else ""),
                          "confidence": "high" if same else "medium"})
    # ---- links the systems themselves report (direct collection): they replace the inferred SnapMirror links for the same systems
    confirmed = collections.OrderedDict(); peers_seen = set()
    for name, e in direct_by_cluster.items():
        prot = e["facts"].get("protection") or {}
        pn = [p_.get("name") for p_ in (prot.get("peers") or []) if p_.get("name")]
        for r in prot.get("relationships") or []:
            sc, dc = r.get("source_cluster"), r.get("destination_cluster")
            if not sc and not dc:
                dc = name; sc = pn[0] if len(pn) == 1 else "a peer cluster (name not reported)"
            elif not dc:
                dc = name
            elif not sc:
                sc = name
            x = confirmed.setdefault((sc, dc), {"n": 0, "unhealthy": 0, "policies": collections.Counter(), "lagH": 0})
            x["n"] += 1; x["unhealthy"] += r.get("healthy") is False; x["policies"][str(r.get("policy_type") or r.get("policy") or "")] += 1; x["lagH"] = max(x["lagH"], r.get("lag_hours") or 0)
        for p_ in prot.get("peers") or []:
            k = tuple(sorted((name, p_.get("name") or "")))
            if p_.get("name") and k not in peers_seen:
                peers_seen.add(k); links.append({"kind": "peer", "between": [name, p_["name"]], "method": "cluster peer relationship listed by the system itself", "note": f"state {p_.get('status') or 'unknown'}", "confidence": "confirmed"})
        mcc = prot.get("metrocluster")
        if mcc and mcc.get("remote_cluster"):
            k = ("mcc",) + tuple(sorted((name, mcc["remote_cluster"])))
            if k not in peers_seen:
                peers_seen.add(k); links.append({"kind": "metrocluster", "between": [name, mcc["remote_cluster"]], "method": "MetroCluster configuration listed by the system itself", "note": str(mcc.get("configuration_type") or ""), "confidence": "confirmed"})
    # ---- MetroCluster. Active IQ says only that a node's cluster is a MetroCluster (cfg.metroCluster), not which cluster is its partner: the partner is inferred from the pair of
    # flagged clusters that share the model and node count and whose names differ in one token (a site name), or that are the only two flagged clusters of the customer.
    rec_by_serial = {x["serial"]: x for x in sysrec.values()}
    for c in clusters.values():
        c["metrocluster"] = bool(c.get("metrocluster")) or any(bool((rec_by_serial.get(x_) or {}).get("cfg", {}).get("metroCluster")) for x_ in c["serials"])
        c["metroPartner"] = None
    for dn_, de_ in direct_by_cluster.items():   # a cluster collected directly that reports a MetroCluster configuration
        if dn_ in clusters and ((de_["facts"].get("protection") or {}).get("metrocluster")):
            clusters[dn_]["metrocluster"] = True
    for l in links:
        if l["kind"] == "metrocluster":
            for a_, b_ in (l["between"], l["between"][::-1]):
                if a_ in clusters:
                    clusters[a_]["metrocluster"] = True; clusters[a_]["metroPartner"] = b_
    def _alnum(n):
        return re.sub(r"[^a-z0-9]", "", str(n).lower())
    by_name = {_alnum(c["name"]): c for c in clusters.values()}
    cfg_names = {"FOUR_NODE_FABRIC": "four-node fabric-attached", "EIGHT_NODE_FABRIC": "eight-node fabric-attached", "TWO_NODE_FABRIC": "two-node fabric-attached", "IP": "IP", "FOUR_NODE_IP": "four-node IP", "TWO_NODE_STRETCH": "two-node stretch", "TWO_NODE_BRIDGE_ATTACHED": "two-node bridge-attached", "EIGHT_NODE_IP": "eight-node IP"}
    for c in clusters.values():
        named = collections.Counter((facts["mc"].get(x_) or {}).get("dr") for x_ in c["serials"]); named.pop("", None); named.pop(None, None)
        types = collections.Counter((facts["mc"].get(x_) or {}).get("type") for x_ in c["serials"]); types.pop("", None); types.pop(None, None)
        if types:
            c["metroConfig"] = cfg_names.get(types.most_common(1)[0][0], types.most_common(1)[0][0].replace("_", " ").lower()); c["metrocluster"] = True
        if named:
            c["metroDrNamed"] = named.most_common(1)[0][0]; c["metrocluster"] = True
    for c in clusters.values():   # the DR cluster Active IQ names for the nodes is the partner, where a cluster of that name is among the systems
        t = by_name.get(_alnum(c.get("metroDrNamed"))) if c.get("metroDrNamed") else None
        if t is not None and t is not c and not c["metroPartner"]:
            if t.get("metroPartner") and t["metroPartner"] != c["name"]:
                continue
            c["metroPartner"], t["metroPartner"] = t["name"], c["name"]; t["metrocluster"] = True
            if not any(l["kind"] == "metrocluster" and set(l["between"]) == {c["name"], t["name"]} for l in links):
                links.append({"kind": "metrocluster", "between": [c["name"], t["name"]], "method": "Active IQ names the DR cluster of this cluster's nodes (drCluster)" + (f"; configuration {c['metroConfig']}" if c.get("metroConfig") else ""),
                              "note": "synchronous mirroring between the two sites", "confidence": "confirmed"})
    flagged = [c for c in clusters.values() if c["metrocluster"] and not c["metroPartner"]]
    def _dist(a, b):
        """Number of characters in which two equal-length names differ, when they all lie in one stretch of at most 3 characters (a site name or number); else None."""
        a, b = str(a).lower(), str(b).lower()
        if len(a) != len(b) or a == b:
            return None
        d = [k for k in range(len(a)) if a[k] != b[k]]
        return len(d) if d[-1] - d[0] < 3 else None
    def _named_note(x, y):   # what Active IQ itself says about the DR cluster, when that name matches no cluster of the customer
        nm = [f"{c_['name']}: {c_['metroDrNamed']}" for c_ in (x, y) if c_.get("metroDrNamed")]
        return "; Active IQ names the DR cluster as " + ", ".join(nm) + ", which is not the name of a cluster in these systems" if nm else ""
    mc_unpaired, taken = [], set()
    def _best(a, pool):
        sc = [(_dist(a["name"], b["name"]), b) for b in pool if b is not a and b["name"] not in taken and b["models"] == a["models"] and b["nodes"] == a["nodes"]]
        sc = [(d, b) for d, b in sc if d is not None]
        if not sc:
            return None
        m_ = min(d for d, _ in sc)
        top = [b for d, b in sc if d == m_]
        if len(top) > 1:   # a MetroCluster spans two sites: of equally close names, the one in another place (when Active IQ gives both places) is the partner
            top = [b for b in top if a.get("city") and b.get("city") and a["city"] != b["city"]]
        return top[0] if len(top) == 1 else None
    for a in flagged:
        if a["name"] in taken:
            continue
        pick = _best(a, flagged)
        if pick is not None and _best(pick, flagged) is a:
            conf, why = ("high" if len(flagged) == 2 else "medium"), "the same model and node count, and names that differ only in a short stretch (a site name or number), each the other's closest match"
        else:
            cands = [b for b in flagged if b is not a and b["name"] not in taken and b["models"] == a["models"] and b["nodes"] == a["nodes"]]
            if len(flagged) == 2 and len(cands) == 1:
                pick, conf, why = cands[0], "high", "the same model and node count, and the only two MetroCluster clusters of the customer"
            else:
                mc_unpaired.append(a["name"]); continue
        taken |= {a["name"], pick["name"]}
        a["metroPartner"], pick["metroPartner"] = pick["name"], a["name"]
        links.append({"kind": "metrocluster", "between": [a["name"], pick["name"]], "method": "both clusters are marked MetroCluster in Active IQ; paired by " + why + _named_note(a, pick),
                      "note": "synchronous mirroring between the two sites (partner inferred)", "confidence": conf})
    # second pass: two clusters left that have the same model and node count and are each other's only such candidate (their names differ too much to compare)
    left = [c for c in flagged if c["name"] not in taken]
    for a in left:
        if a["name"] in taken:
            continue
        cands = [b for b in left if b is not a and b["name"] not in taken and b["models"] == a["models"] and b["nodes"] == a["nodes"]]
        if len(cands) == 1 and len([b for b in left if b is not cands[0] and b["name"] not in taken and b["models"] == cands[0]["models"] and b["nodes"] == cands[0]["nodes"]]) == 1:
            pick = cands[0]; taken |= {a["name"], pick["name"]}
            a["metroPartner"], pick["metroPartner"] = pick["name"], a["name"]
            mc_unpaired = [n_ for n_ in mc_unpaired if n_ not in (a["name"], pick["name"])]
            links.append({"kind": "metrocluster", "between": [a["name"], pick["name"]], "method": "both clusters are marked MetroCluster in Active IQ; paired because they have the same model and node count and are each other's only remaining candidate" + _named_note(a, pick),
                          "note": "synchronous mirroring between the two sites (partner inferred)", "confidence": "medium"})
    for (sc, dc), x in confirmed.items():
        links.append({"kind": "snapmirror-confirmed", "from": sc, "to": dc, "volumes": x["n"], "unhealthy": x["unhealthy"], "maxLagHours": x["lagH"],
                      "policies": [f"{k or 'unnamed'} ({v})" for k, v in x["policies"].most_common(3)], "method": "relationships listed by the system itself (collected directly)", "confidence": "confirmed"})
    if confirmed:
        pairs = set(confirmed); dests = {d for _, d in confirmed}
        links = [l for l in links if not (l["kind"] == "snapmirror" and (l["from"], l["to"]) in pairs) and not (l["kind"] == "snapmirror-source-missing" and l["to"] in dests)]
    # ---- grid
    grids = []
    for s in gridrecs:
        r = sysrec[s]
        sites = _raw(db, s, "gridSites", "StorageGrid") or []; cap = _raw(db, s, "gridCapacity", "StorageGrid")
        ten = _raw(db, s, "tenants", "StorageGrid") or []; ilm = _raw(db, s, "ILMDetails", "StorageGrid") or []
        ser = {}
        for st in sites:
            rep = ((st.get("siteCapacity") or {}).get("reportedOn") or "")[:7]
            resv = ((st.get("siteCapacity") or {}).get("configured") or {}).get("reservedMetadataKiB") or 0
            for m in st.get("monthlyCapacity") or []:
                k = (m.get("configured") or {}).get("usedKiB")
                if k:
                    ser.setdefault(m["month"], {"usedTB": 0.0, "projected": bool(rep and m["month"] > rep)})["usedTB"] += (k - resv) / KIB_TB
        cf = (cap or {}).get("configured") or {}; ph = (cap or {}).get("physical") or {}
        gf = facts["grids"].get(s) or {}
        gname = gf.get("gridName") or _raw(db, s, "gridName", "StorageGrid") or (cap or {}).get("gridName") or r["cluster"]
        grid = {"name": gname, "serial": s, "sites": [st.get("name") for st in sites],
                "totalTB": round((ph.get("actualKiB") or 0) / KIB_TB, 1), "usedTB": round((cf.get("usedDataKiB") or 0) / KIB_TB, 1),
                "series": [{"month": k, "usedTB": round(v["usedTB"], 1), "projected": v["projected"]} for k, v in sorted(ser.items())],
                "tenants": len(ten), "buckets": sum(len(t.get("buckets") or []) for t in ten),
                "bucketsVersioned": sum(1 for t in ten for b in (t.get("buckets") or []) if str(b.get("versioning")).upper() == "ENABLED"),
                "bucketsLocked": sum(1 for t in ten for b in (t.get("buckets") or []) if b.get("isS3ObjectLockingEnabled") or b.get("isLegacyComplianceEnabled")),
                "ilmRules": [x.get("ruleName") for d in ilm for x in d.get("rules", [])]}
        grid["nameSource"] = "topology" if gf.get("gridName") else "capacity record" if (_raw(db, s, "gridName", "StorageGrid") or (cap or {}).get("gridName")) else "cluster field"
        if gf:
            by_site = {}
            for st in gf["sites"]:
                for n in st["nodes"]:
                    by_site.setdefault(st["name"], collections.Counter())[str(n.get("type") or "node")] += 1
            grid.update({"gridId": gf.get("gridId"), "primaryAdmin": gf.get("primaryAdmin"), "installedNodeCount": gf.get("installedNodeCount"),
                         "topologyNodes": sum(len(st["nodes"]) for st in gf["sites"]), "nodesBySite": {k: dict(v) for k, v in by_site.items()},
                         "nodesReporting": sum(1 for st in gf["sites"] for n in st["nodes"] if str(n.get("serial")) in all_serials)})
        act = [x for x in grid["series"] if not x["projected"]]
        if len(act) >= 4:
            # Theil-Sen: the median of every pairwise slope. One odd month (a one-off peak or a deleted data set) does not move it.
            sl = sorted((act[j]["usedTB"] - act[i]["usedTB"]) / (j - i) for i in range(len(act)) for j in range(i + 1, len(act)))
            slope = sl[len(sl) // 2] if len(sl) % 2 else (sl[len(sl) // 2 - 1] + sl[len(sl) // 2]) / 2
            grid["growthTBPerMonth"] = round(slope, 1); grid["growthMethod"] = f"median of pairwise slopes over {len(act)} measured months"
            if slope > 0 and grid["totalTB"]:
                now_ = grid["usedTB"] or act[-1]["usedTB"]   # from the grid's current figure; the last measured month can be older
                grid["monthsTo85"] = round((0.85 * grid["totalTB"] - now_) / slope, 1)
                grid["monthsTo100"] = round((grid["totalTB"] - now_) / slope, 1)
        grids.append(grid)
        gc = clusters.get(r["cluster"])
        if gc and grid["totalTB"]:   # the grid's own capacity record, not the daily snapshot's basis, so the group table and the grid section agree
            gc["usableTB"] = grid["totalTB"]; gc["usedTB"] = grid["usedTB"]
    for dn, de in direct_by_cluster.items():   # a StorageGRID collected directly is a grid too (the app: _unitOf), named as the grid names itself; the grid's own metrics give capacity, not a history
        dp = clusters.get(dn) or {}
        if dp.get("platform") != "STORAGEGRID":
            continue
        df = de["facts"]; dcap = df.get("capacity") or {}; dcfg = df.get("config") or {}
        have = next((g_ for g_ in grids if str(g_["name"]).lower() == str(dn).lower()), None)
        if have:
            have["source"] = "Active IQ and direct"
            continue
        grids.append({"name": dn, "serial": None, "sites": [], "tenants": dcfg.get("tenants") or 0, "buckets": 0, "bucketsVersioned": 0, "bucketsLocked": 0, "ilmRules": [],
                      "totalTB": float(dcap.get("total_tb") or dcap.get("size_tb") or 0.0), "usedTB": round(float(dcap.get("used_tb") or 0.0) + float(dcap.get("metadata_tb") or 0.0), 2), "series": [], "growthTBPerMonth": None, "growthMethod": None,
                      "monthsTo85": None, "monthsTo100": None, "nameSource": "direct", "source": "direct", "topologyNodes": len(df.get("nodes") or []),
                      "nodesBySite": {}, "nodesReporting": len(df.get("nodes") or [])})
    grids.sort(key=lambda g_: -g_["totalTB"])
    grid = grids[0] if grids else None
    grid_nodes = {"records": sum(1 for x in shells if not x.get("mappedGrid")), "mappedRecords": sum(1 for x in shells if x.get("mappedGrid")), "models": dict(collections.Counter(str(x["model"] or "unknown") for x in shells if not x.get("mappedGrid"))),
                  "applianceControllers": len(appliances) + len(direct_appliances), "applianceModels": dict(collections.Counter(str(x["model"] or "unknown") for x in appliances + direct_appliances)),
                  "applianceUsableTB": round(sum((x["cfg"].get("usableTB") or 0) for x in appliances + direct_appliances), 1)}
    today = datetime.date.today()
    grid_nodes["lifecycle"] = architecture_insight.node_lifecycle([(x_["serial"], x_.get("name"), x_.get("model")) for x_ in appliances + shells], facts.get("sf", {}), today)   # support dates of the appliance controllers and grid node records
    for c in clusters.values():   # what Active IQ reports about each cluster beyond capacity: lifecycle, versions, growth, findings, availability, platform (architecture_insight.py)
        ns = [facts["sf"][x_] for x_ in c["serials"] if x_ in facts.get("sf", {})]
        if ns and c.get("platform") in ("ONTAP", "E-SERIES"):   # a grid has its own section; the app names it by the grid, the cluster field by an admin node
            c["insight"] = architecture_insight.cluster_insight(ns, [facts["cb"][x_] for x_ in c["serials"] if x_ in facts.get("cb", {})], today)
    # ---- change over the stored daily snapshots (the capacity block exists from 2026-11-20 only), per cluster
    first, last = {}, {}
    for s_, d_, j_ in db.execute("select serial_number, snapshot_date, snapshot_json from system_snapshots where serial_number in (%s) order by snapshot_date" % ",".join("?" * len(sysrec)), list(sysrec)):
        u = (json.loads(j_).get("cfg") or {}).get("usedTB")
        if u:
            first.setdefault(s_, (d_, u)); last[s_] = (d_, u)
    aiq_serials = {r_[0] for r_ in db.execute("select distinct serial_number from aiq_raw where serial_number in (%s)" % ",".join("?" * len(sysrec)), list(sysrec))} if sysrec else set()
    for c in clusters.values():
        ser = [x for x in c["serials"] if x in first]
        c["serials"] = sorted(c["serials"])
        a_, d_ = any(x in aiq_serials for x in c["serials"]), c["name"] in direct_by_cluster
        c["source"] = "Active IQ and direct" if a_ and d_ else "direct" if d_ else "Active IQ"
        if ser and all(first[x][0] == first[ser[0]][0] and last[x][0] == last[ser[0]][0] for x in ser) and first[ser[0]][0] != last[ser[0]][0]:
            c["changeTB"] = round(sum(last[x][1] - first[x][1] for x in ser), 1)
            c["changeDays"] = (__import__("datetime").date.fromisoformat(last[ser[0]][0]) - __import__("datetime").date.fromisoformat(first[ser[0]][0])).days
        else:
            c["changeTB"] = None   # node set or dates differ: not comparable
        wk = [f_ for f_ in c["functions"] if f_["id"] not in ("prod", "test")]   # production and test are the stage of a workload, not a workload: they get their own column
        top = wk[0] if wk else None
        c["stage"] = [f_["id"] for f_ in c["functions"] if f_["id"] in ("prod", "test")]
        c["workloadSource"] = "names" if top else None
        pr_ = set(((c.get("insight") or {}).get("protocols") or {}).get("byProtocol") or {})
        if not top and c.get("platform") == "ONTAP" and (pr_ or (c.get("luns") or {}).get("count")):   # no name carries a workload word: read the role from the protocols the data SVM interfaces carry
            san = bool(pr_ & {"FC", "iSCSI", "NVMe/FC", "NVMe/TCP"}) or bool((c.get("luns") or {}).get("count")); nas = bool(pr_ & {"NFS", "SMB"}); obj = "S3" in pr_
            lab = ("Mixed block and file storage" if san and nas else "Block storage (SAN)" if san else "File services (NAS)" if nas and "SMB" in pr_ else "NFS file storage" if nas else "Object storage (S3 on ONTAP)" if obj else None)
            if lab:
                top = {"id": "protocol", "label": lab, "evidence": ["data SVM interfaces carry " + ", ".join(sorted(pr_)) if pr_ else f"{c['luns']['count']} LUNs"], "kinds": 1, "confidence": "medium"}
                c["functions"].append(top); c["workloadSource"] = "protocols"
        pl = str(c["platform"] or "").upper() + " " + " ".join(c["models"]).upper()
        if "STORAGEGRID" in pl:
            c["group"] = "Object storage (StorageGRID)"
        elif top:
            c["group"] = top["label"]
        elif "E-SERIES" in pl or "ESERIES" in pl:
            c["group"] = "E-Series arrays"
        elif re.search(r"\bcvo|cdvm|cloud volumes", pl, re.I):
            c["group"] = "Cloud Volumes ONTAP"
        elif re.search(r"ontap[- ]select", pl, re.I):
            c["group"] = "ONTAP Select (software-defined)"
        elif c.get("platform") == "ONTAP" and not c.get("volumes") and not (c.get("luns") or {}).get("count") and not pr_ and not c["usableTB"]:
            c["group"] = "No workload data reported"   # Active IQ has no capacity, volume or SVM data for the cluster (AutoSupport off or stale): nothing to classify from
        else:
            c["group"] = "Not classified"
    groups = collections.OrderedDict()
    for c in sorted(clusters.values(), key=lambda c: (str(c["city"]), c["group"], c["name"])):
        g = groups.setdefault((c["city"] or "Unplaced", c["group"]), {"city": c["city"] or "Unplaced", "group": c["group"], "clusters": [], "nodes": 0, "usableTB": 0.0, "usedTB": 0.0, "tieredTB": 0.0, "changeTB": 0.0, "comparable": 0})
        g["clusters"].append(c["name"]); g["nodes"] += c["nodes"]; g["usableTB"] += c["usableTB"]; g["usedTB"] += c["usedTB"]; g["tieredTB"] += c["tieredTB"]
        if c["changeTB"] is not None:
            g["changeTB"] += c["changeTB"]; g["comparable"] += 1
    for g in groups.values():
        g["stage"] = dict(collections.Counter(st_ for n_ in g["clusters"] if n_ in clusters for st_ in clusters[n_].get("stage", [])))
        g["insight"] = architecture_insight.group_insight([clusters[n_] for n_ in g["clusters"] if n_ in clusters])
        g["usableTB"] = round(g["usableTB"], 1); g["usedTB"] = round(g["usedTB"], 1); g["tieredTB"] = round(g["tieredTB"], 1); g["changeTB"] = round(g["changeTB"], 1)
    grp_of = {c["name"]: (c["city"] or "Unplaced", c["group"]) for c in clusters.values()}
    for g in groups.values():   # the storage under a group: models, flash or disk, and the protocols its SVM interfaces and volumes carry
        cs = [clusters[n_] for n_ in g["clusters"] if n_ in clusters]
        fl = [c["insight"]["platform"]["allFlash"] for c in cs if c.get("insight") and c["insight"]["platform"]["allFlash"] is not None]
        pr = set(g["insight"]["protocols"])
        if any((c.get("luns") or {}).get("count") for c in cs):
            pr.add("SAN LUNs")
        g["storage"] = {"models": [m_ for m_, _ in collections.Counter(m_ for c in cs for m_ in c["models"]).most_common(3)],
                        "flash": ("all-flash" if all(fl) else "hybrid or disk" if not any(fl) else "mixed") if fl else None, "protocols": sorted(pr)}
    flows = collections.OrderedDict()   # what moves between workloads: replication, mirroring, by site and inferred function
    def _flow(a_, b_, kind, vols, tb, conf):
        ga, gb = grp_of.get(a_), grp_of.get(b_)
        if not ga or not gb or ga == gb and kind == "SnapMirror":
            return
        f = flows.setdefault((ga, gb, kind), {"from": {"city": ga[0], "group": ga[1]}, "to": {"city": gb[0], "group": gb[1]}, "mechanism": kind, "volumes": 0, "usedTB": 0.0, "pairs": [], "confidence": conf})
        f["volumes"] += vols or 0; f["usedTB"] += tb or 0.0; f["pairs"].append(f"{a_} -> {b_}")
        if conf == "confirmed" or f["confidence"] == "confirmed":
            f["confidence"] = "confirmed"
    for l in links:
        if l["kind"] == "snapmirror":
            _flow(l["from"], l["to"], "SnapMirror", l["volumes"], l.get("usedTB"), l["confidence"])
        elif l["kind"] == "snapmirror-confirmed":
            _flow(l["from"], l["to"], "SnapMirror", l.get("volumes") or l.get("relationships"), None, "confirmed")
        elif l["kind"] == "metrocluster" and len(l["between"]) == 2:
            _flow(l["between"][0], l["between"][1], "MetroCluster (synchronous)", None, None, l["confidence"])
        elif l["kind"] == "dr-name":
            _flow(l["from"], l["to"], "DR pair by name", None, None, l["confidence"])
    for f in flows.values():
        f["usedTB"] = round(f["usedTB"], 1); f["pairs"] = sorted(set(f["pairs"]))[:6]
    tiering = sorted(({"name": c["name"], "city": c["city"], "tieredTB": c["tieredTB"]} for c in clusters.values() if c.get("tieredTB")), key=lambda x: -x["tieredTB"])
    estate = architecture_insight.estate(list(clusters.values()), today)
    estate["flows"] = sorted(flows.values(), key=lambda f: -(f["usedTB"] or 0) - (f["volumes"] or 0) / 1000)
    estate["tiering"] = tiering
    limits = ["Active IQ gives no business-unit, peer-cluster, SnapMirror-destination or initiator-group data, and neither system collection names a business unit: every grouping is inferred, and so is every replication link that is not marked confirmed (a link is confirmed only when a directly collected system lists it).",
              "Capacities are per node record summed per cluster; E-Series arrays have no monthly record."]
    if any(g["group"] == "VMware datastores" for g in groups.values()):
        sers = [x_ for c in clusters.values() for x_ in c["serials"]]
        linked = 0
        for i_ in range(0, len(sers), 400):
            part = sers[i_:i_ + 400]
            for (z_,) in db.execute("select data_z from aiq_raw where typename='ONTAPSystem' and field='vcenters' and is_latest=1 and serial_number in (%s)" % ",".join("?" * len(part)), part):
                try:
                    linked += 1 if json.loads(zlib.decompress(z_).decode()) else 0
                except Exception:
                    pass
        if not linked:
            limits.append("VMware datastores are recognised from names and protocols only: Active IQ lists no vCenter for these systems (its vCenter field is empty), so which datastores belong to which vCenter or cluster is not known.")
    return {"estate": estate, "metroclusterUnpaired": mc_unpaired, "customer": customer_like, "generatedFrom": "Active IQ data stored by AutoTAM and, for systems collected directly, the systems themselves", "clusters": list(clusters.values()), "groups": list(groups.values()), "links": links,
            "inferences": inferences, "grid": grid, "grids": grids, "gridNodes": grid_nodes, "rulesVersion": 1,
            "sources": dict(collections.Counter(c["source"] for c in clusters.values())),
            "limits": limits}


if __name__ == "__main__":
    root = HERE.parent
    m = build_model(str(root / "aiq_cache.db"), " ".join(sys.argv[1:]) or "")
    print(json.dumps(m, indent=1, default=str)[:200000])
