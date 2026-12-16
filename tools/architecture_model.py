"""Architecture model of one customer, read from what AutoTAM already stored (daily snapshots, the raw Active IQ cache and the LUN tables).

Nothing here asks Active IQ for more: the schema exposes no peer clusters, no SnapMirror destinations and no initiator groups, so every
link between systems is an INFERENCE and is returned with its evidence and a confidence. Each inference is one record:
    {"claim": ..., "evidence": [...], "method": ..., "confidence": "high|medium|low"}
so a document can show how every statement was reached.

    python tools/architecture_model.py "Customer name or part of it" > model.json

The words used to read a function from a name live in tools/architecture_rules.json (product level, no customer names).
"""
import collections
import json
import re
import sqlite3
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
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


def build_model(db_path, customer_like):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    like = f"%{customer_like}%"
    rows = db.execute("select serial_number, max(snapshot_date), system_name, customer_name, snapshot_json from system_snapshots "
                      "where customer_name like ? group by serial_number", (like,)).fetchall()
    if not rows:
        return {"error": "no systems for that customer"}
    sysrec = {}
    for s, d, n, cust, j in rows:
        snap = json.loads(j)
        cfg = snap.get("cfg") or {}
        sysrec[s] = {"serial": s, "name": n, "customer": cust, "cluster": cfg.get("cluster") or n or s, "model": cfg.get("model"),
                     "platform": snap.get("platform") or cfg.get("platform"), "osVersion": snap.get("osVersion"), "cfg": cfg, "lastSeen": d,
                     "snapMirrorCount": snap.get("snapMirrorCount")}
    # ---- clusters, sites
    clusters = collections.OrderedDict()
    for r in sysrec.values():
        c = clusters.setdefault(r["cluster"], {"name": r["cluster"], "serials": [], "models": set(), "platform": r["platform"], "osVersion": r["osVersion"],
                                               "city": None, "snapMirrorCount": 0, "usableTB": 0.0, "usedTB": 0.0, "nodes": 0})
        c["serials"].append(r["serial"]); c["models"].add(str(r["model"])); c["nodes"] += 1
        c["usableTB"] += r["cfg"].get("usableTB") or 0; c["usedTB"] += r["cfg"].get("usedTB") or 0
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
        if not c["city"]:
            p = re.match(r"[A-Za-z]+", c["name"])
            if p and p.group(0).lower() in prefix_city:
                c["city"] = prefix_city[p.group(0).lower()]; c["siteSource"] = "name prefix"
        c["models"] = sorted(c["models"])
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
    luns = collections.defaultdict(lambda: [0, 0.0, 0.0])
    s2c = {s: r["cluster"] for s, r in sysrec.items()}
    for s, u, d in db.execute("select serial_number, usable_kib, used_kib from lun_latest"):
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
        c["usableTB"] = round(c["usableTB"], 1); c["usedTB"] = round(c["usedTB"], 1)
    # ---- links between clusters
    links = []
    byname = collections.defaultdict(list)
    for v in vols:
        if v["type"] != "DP":
            byname[_norm_volume(v["name"])].append(v)
    dest = collections.defaultdict(lambda: collections.Counter()); unmatched = collections.Counter()
    for v in vols:
        if v["type"] != "DP":
            continue
        cand = [y for y in byname.get(_norm_volume(v["name"]), []) if y["cluster"] != v["cluster"]]
        if cand:
            y = min(cand, key=lambda y: abs(y["sizeTB"] - v["sizeTB"])); dest[(y["cluster"], v["cluster"])][(y["svm"], v["svm"])] += 1
        else:
            unmatched[(v["cluster"], v["svm"])] += 1
    for (src, dst), cnt in dest.items():
        n = sum(cnt.values())
        links.append({"kind": "snapmirror", "from": src, "to": dst, "volumes": n, "svmPairs": [f"{a} -> {b} ({k})" for (a, b), k in cnt.most_common(4)],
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
    # ---- grid
    grid = None
    for s, r in sysrec.items():
        if str(r["platform"]).upper() == "STORAGEGRID" or str(r["model"]).upper() == "STORAGEGRID":
            sites = _raw(db, s, "gridSites", "StorageGrid"); cap = _raw(db, s, "gridCapacity", "StorageGrid")
            ten = _raw(db, s, "tenants", "StorageGrid") or []; ilm = _raw(db, s, "ILMDetails", "StorageGrid") or []
            if not sites:
                continue
            ser = {}
            for st in sites:
                rep = ((st.get("siteCapacity") or {}).get("reportedOn") or "")[:7]
                resv = ((st.get("siteCapacity") or {}).get("configured") or {}).get("reservedMetadataKiB") or 0
                for m in st.get("monthlyCapacity") or []:
                    k = (m.get("configured") or {}).get("usedKiB")
                    if k:
                        ser.setdefault(m["month"], {"usedTB": 0.0, "projected": bool(rep and m["month"] > rep)})["usedTB"] += (k - resv) / KIB_TB
            cf = (cap or {}).get("configured") or {}; ph = (cap or {}).get("physical") or {}
            grid = {"name": (cap or {}).get("gridName") or r["cluster"], "serial": s, "sites": [st.get("name") for st in sites],
                    "totalTB": round((ph.get("actualKiB") or 0) / KIB_TB, 1), "usedTB": round((cf.get("usedDataKiB") or 0) / KIB_TB, 1),
                    "series": [{"month": k, "usedTB": round(v["usedTB"], 1), "projected": v["projected"]} for k, v in sorted(ser.items())],
                    "tenants": len(ten), "buckets": sum(len(t.get("buckets") or []) for t in ten),
                    "bucketsVersioned": sum(1 for t in ten for b in (t.get("buckets") or []) if str(b.get("versioning")).upper() == "ENABLED"),
                    "bucketsLocked": sum(1 for t in ten for b in (t.get("buckets") or []) if b.get("isS3ObjectLockingEnabled") or b.get("isLegacyComplianceEnabled")),
                    "ilmRules": [x.get("ruleName") for d in ilm for x in d.get("rules", [])]}
            act = [x for x in grid["series"] if not x["projected"]]
            if len(act) >= 4:
                # Theil-Sen: the median of every pairwise slope. One odd month (a one-off peak or a deleted data set) does not move it.
                sl = sorted((act[j]["usedTB"] - act[i]["usedTB"]) / (j - i) for i in range(len(act)) for j in range(i + 1, len(act)))
                slope = sl[len(sl) // 2] if len(sl) % 2 else (sl[len(sl) // 2 - 1] + sl[len(sl) // 2]) / 2
                grid["growthTBPerMonth"] = round(slope, 1); grid["growthMethod"] = f"median of pairwise slopes over {len(act)} measured months"
                if slope > 0 and grid["totalTB"]:
                    grid["monthsTo85"] = round((0.85 * grid["totalTB"] - act[-1]["usedTB"]) / slope, 1)
                    grid["monthsTo100"] = round((grid["totalTB"] - act[-1]["usedTB"]) / slope, 1)
            break
    for c in clusters.values():
        c["serials"] = sorted(c["serials"])
    return {"customer": customer_like, "generatedFrom": "AutoTAM stored Active IQ data", "clusters": list(clusters.values()), "links": links,
            "inferences": inferences, "grid": grid, "rulesVersion": 1,
            "limits": ["Active IQ gives no business-unit, peer-cluster, SnapMirror-destination or initiator-group data: every grouping and link here is inferred.",
                       "Capacities are per node record summed per cluster; E-Series arrays have no monthly record."]}


if __name__ == "__main__":
    root = HERE.parent
    m = build_model(str(root / "aiq_cache.db"), " ".join(sys.argv[1:]) or "")
    print(json.dumps(m, indent=1, default=str)[:200000])
