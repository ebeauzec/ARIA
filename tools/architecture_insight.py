"""What the Storage Architecture document reads from the Active IQ harvest besides the daily snapshots: lifecycle dates, versions, capacity history,
efficiency, SVM protocols, platform and network facts, availability and open findings.

Two steps, kept apart so the large harvest is read once:
  node_facts(system) / cluster_block(system)   -- a small extract of one harvest system record (cached by tools/architecture_model.py)
  cluster_insight(nodes, blocks, today)        -- one cluster, from the extracts of its nodes
  group_insight(clusters) / estate_insights()  -- sums for a group and the statements the document opens with

Every figure here is a reading of a field Active IQ reports, or a plain computation on such fields. Nothing is guessed: where a field is missing the figure is None
and the document says so.
"""
import collections
import datetime
import statistics

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "BEST_PRACTICE")
DRIVE_KIND = {"SSD": "SSD", "SOLID STATE DISK": "SSD", "SSD-NVM": "NVMe SSD", "SSD-CAP": "SSD (capacity)", "FSAS": "NL-SAS HDD", "BSAS": "NL-SAS HDD",
              "HARD DISK DRIVE": "HDD", "SAS": "SAS HDD", "VMDISK": "Virtual disk"}
PROTOCOLS = {"NFS": "NFS", "CIFS": "SMB", "FCP": "FC", "ISCSI": "iSCSI", "S3": "S3", "FC_NVME": "NVMe/FC", "NVME_TCP": "NVMe/TCP"}   # FCACHE is FlexCache, NONE is management: not data protocols
EOS_YEARS = 2


def _d(v):
    """A date as YYYY-MM-DD, or None (Active IQ writes 'N/A' for no date)."""
    s = str(v or "")[:10]
    return s if len(s) == 10 and s[4] == "-" and s[7] == "-" else None


def _num(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def node_facts(sy):
    """The compact per-node extract of one harvest system record."""
    eos = sorted(x for x in (_d(sy.get("eosEarliest")), _d(sy.get("hwEndOfSupport"))) if x)   # the app's rule (_eoslRows): the earliest end-of-support date the node carries
    f = {"eos": eos[0] if eos else None, "eoa": _d(sy.get("hwEndOfAvailability")), "age": sy.get("ageInYears"), "refresh": sy.get("techRefreshStatus") or None,
         "contractEnd": _d(sy.get("contractEndDate") or sy.get("contractExpiry")), "contractActive": sy.get("contractActive"),
         "os": sy.get("osVersion"), "osRec": sy.get("recommendedOSVersion"), "swFull": _d(sy.get("swEndOfFullSupport")), "swLimited": _d(sy.get("swEndOfLimitedSupport")),
         "health": sy.get("aiqHealthScore"), "asup": sy.get("asupStatus"), "lastAsup": _d(sy.get("latestAsupDate")),
         "cfg": sy.get("storageConfiguration"), "ha": sy.get("isHAConfigured"), "af": sy.get("isAllFlashOptimized"), "asar2": (sy.get("personality") or "") == "ASAR2",
         "risks": sorted({(str(r.get("riskId")), str(r.get("severity") or "")) for r in (sy.get("risks") or []) if r.get("riskId") is not None})}
    sh = []
    for e in (sy.get("shelvesSummary") or []):
        mod = (e.get("moduleHardwareModel") or {}).get("name") or e.get("shelfModuleName")
        mdl = (e.get("hardwareModel") or {}).get("name")
        if mod or mdl:
            sh.append({"mod": mod, "model": mdl, "n": e.get("count") or 0, "eos": _d((e.get("moduleHardwareModel") or {}).get("endOfHwSupport") or (e.get("hardwareModel") or {}).get("endOfHwSupport"))})
    mc = sy.get("clusterMonthlyCapacity") or []   # Active IQ names these fields 'cluster...' but every node record carries its own values (the owner node's aggregates): a cluster is the SUM of its nodes
    rep = _d(sy.get("clusterCapacityReportedOn"))
    proj = [m for m in mc if m.get("month") and rep and m["month"] > rep[:7] and m.get("utilPct") is not None]   # months after the last report are Active IQ projections
    f["cap"] = {"usable": _num(sy.get("clusterUsableCapacityTB")), "raw": _num(sy.get("clusterRawCapacityTB")), "phys": _num(sy.get("clusterPhysicalUsedTB")), "reported": rep,
                "series": [[m["month"], m.get("usedTB"), m.get("rawTB")] for m in mc if m.get("month") and (not rep or m["month"] <= rep[:7])],
                "projection": [proj[-1]["month"], proj[-1]["utilPct"]] if proj else None}
    f["eff"] = {"reduction": _num(sy.get("dataReductionRatio")), "ratio": _num(sy.get("efficiencyRatio"))}
    ag = sy.get("aggregateDetail") or {}
    f["aggr"] = {k: ag.get(k) for k in ("aggregateCount", "aggregatesFullWithin12Months", "aggregatesOver90Within12Months", "aggregatesWithFabricPool", "offlineVolumes", "snapLockAggregates")} | {"types": ag.get("storageTypes") or {}}
    f["shelves"] = sh
    sp = collections.Counter()
    for p in ((sy.get("networkPorts") or {}).get("networkPorts") or []):
        if p.get("type") == "PHYSICAL" and str(p.get("speedOperationalMbps") or "").isdigit() and str(p.get("link")).upper() == "UP":
            sp[str(p["speedOperationalMbps"])] += 1
    f["ports"] = dict(sp)
    pe = sy.get("platformExtras") or {}
    dr = collections.Counter()
    for d in (pe.get("drives") or []):
        dr[str(d.get("type") or "unknown")] += d.get("count") or 0
    f["drives"] = dict(dr)
    f["powerW"] = (pe.get("energy") or {}).get("avgPowerW")
    f["maxTB"] = (pe.get("hwLimits") or {}).get("maxCapacityTB")
    ups = [u for u in (pe.get("upgradeHistory") or []) if u.get("date")]
    f["lastUpgrade"] = max(u["date"] for u in ups)[:10] if ups else None
    up = (sy.get("monthlyStats") or {}).get("uptime") or []
    rec = [u for u in up if (u.get("totalSeconds") or 0) > 0][:12]   # newest first; months with no seconds recorded are not months of measurement
    f["uptime"] = {"months": len(rec), "unplanned": sum(u.get("unplannedDowntimeSeconds") or 0 for u in rec), "planned": sum(u.get("plannedDowntimeSeconds") or 0 for u in rec),
                   "total": sum(u.get("totalSeconds") or 0 for u in rec), "unplannedMonths": sum(1 for u in rec if (u.get("unplannedDowntimeSeconds") or 0) > 0)} if rec else None
    return f


def shared_block(sy):
    """What a cluster shares across its nodes: the data SVMs with the protocols their interfaces carry, and the switches. None when the record has neither."""
    svms = []
    for v in (sy.get("vservers") or []):
        if v.get("type") != "DATA":
            continue
        pr = set()
        for l in (v.get("logicalInterfaces") or []):
            pr |= {p for p in ((l.get("serviceConfiguration") or {}).get("dataProtocols") or []) if p in PROTOCOLS}
        svms.append({"n": v.get("name"), "sub": v.get("subType"), "p": sorted(pr), "lifs": len(v.get("logicalInterfaces") or [])})
    sw = {str(s.get("serialNumber") or i): [s.get("type"), s.get("model"), s.get("rcfCompliant"), s.get("status")] for i, s in enumerate(sy.get("switches") or [])}
    return {"svms": svms[:300], "switches": sw} if (svms or sw) else None


def merge_blocks(into, other):
    """The longer SVM list (nodes see the same data SVMs, some see fewer) and every switch any node reports."""
    if len(other["svms"]) > len(into["svms"]):
        into["svms"] = other["svms"]
    into["switches"].update(other["switches"])


def _slope(points):
    """Growth per month: the median of the slopes between every pair of points (one odd month does not move it). points = [(month index, value)]."""
    s = [(b[1] - a[1]) / (b[0] - a[0]) for i, a in enumerate(points) for b in points[i + 1:] if b[0] > a[0]]
    return statistics.median(s) if s else None


def _mi(month):
    y, m = str(month).split("-")
    return int(y) * 12 + int(m)


def days_to(date_s, today):
    return None if not date_s else (datetime.date.fromisoformat(date_s) - today).days


def growth(series):
    """Utilisation growth from the measured months only. series = [[month, usedTB, utilPct]]; the basis is Active IQ's own utilisation figure."""
    pts = [(_mi(m), u, p) for m, u, p in series if u and p is not None]
    if len(pts) < 6:
        return None
    ut = _slope([(a, c) for a, b, c in pts]); tb = _slope([(a, b) for a, b, c in pts])
    now = pts[-1][2]
    r = {"months": len(pts), "from": series[0][0], "to": series[-1][0], "utilPct": now, "pctPerMonth": round(ut, 2), "tbPerMonth": round(tb, 2),
         "monthsTo85": None, "monthsTo100": None}
    if ut and ut > 0.05:
        m85, m100 = round(max(85 - now, 0) / ut, 1), round(max(100 - now, 0) / ut, 1)
        r["monthsTo85"] = m85 if m85 <= 60 else None; r["monthsTo100"] = m100 if m100 <= 60 else None   # beyond five years a straight line says nothing
    return r


def cluster_insight(nodes, blocks, today):
    """One cluster: nodes = the node extracts, blocks = the cluster blocks found among its nodes."""
    out = {"nodes": len(nodes)}
    eos = [n["eos"] for n in nodes if n.get("eos")]; eoa = [n["eoa"] for n in nodes if n.get("eoa")]
    ce = [n["contractEnd"] for n in nodes if n.get("contractEnd")]
    out["life"] = {"eos": min(eos) if eos else None, "eosDays": days_to(min(eos), today) if eos else None, "eoa": min(eoa) if eoa else None,
                   "contractEnd": min(ce) if ce else None, "contractDays": days_to(min(ce), today) if ce else None,
                   "contractLapsed": any(n.get("contractActive") is False for n in nodes) or bool(ce and days_to(min(ce), today) < 0),
                   "age": max((n["age"] for n in nodes if n.get("age") is not None), default=None),
                   "refresh": sorted({n["refresh"] for n in nodes if n.get("refresh")}),
                   "os": sorted({n["os"] for n in nodes if n.get("os")}), "osRec": next((n["osRec"] for n in nodes if n.get("osRec")), None),
                   "swFull": min((n["swFull"] for n in nodes if n.get("swFull")), default=None), "swLimited": min((n["swLimited"] for n in nodes if n.get("swLimited")), default=None),
                   "lastUpgrade": max((n["lastUpgrade"] for n in nodes if n.get("lastUpgrade")), default=None)}
    out["life"]["swFullDays"] = days_to(out["life"]["swFull"], today) if out["life"]["swFull"] else None
    rk = {}
    for n in nodes:
        for rid, sev in n.get("risks") or []:
            rk[rid] = sev
    out["findings"] = {s: sum(1 for v in rk.values() if v == s) for s in SEVERITIES}
    hs = [n["health"] for n in nodes if n.get("health") is not None]
    la = [n["lastAsup"] for n in nodes if n.get("lastAsup")]
    out["health"] = {"score": min(hs) if hs else None, "asup": sorted({n["asup"] for n in nodes if n.get("asup")}), "lastAsup": max(la) if la else None,
                     "asupAgeDays": (today - datetime.date.fromisoformat(max(la))).days if la else None}
    up = [n["uptime"] for n in nodes if n.get("uptime")]
    out["uptime"] = ({"months": max(u["months"] for u in up), "unplannedSeconds": sum(u["unplanned"] for u in up), "plannedSeconds": sum(u["planned"] for u in up),
                      "unplannedMonths": max(u["unplannedMonths"] for u in up)} if up else None)
    out["capacity"] = None; out["efficiency"] = None; out["protocols"] = None; out["aggregates"] = None; out["switches"] = []
    caps = [n["cap"] for n in nodes if n.get("cap") and n["cap"].get("usable")]
    if caps:
        rep = sorted(c["reported"] for c in caps if c["reported"])
        newest = rep[-1] if rep else None
        fresh = [c for c in caps if newest and c["reported"] and (datetime.date.fromisoformat(newest) - datetime.date.fromisoformat(c["reported"])).days <= 31]
        stale = [c for c in caps if c["reported"] and c not in fresh]   # a node with no report date (an E-Series array) is not called stale: its age is unknown
        months = collections.defaultdict(lambda: [0.0, 0.0, 0])
        for c in fresh:
            for m, u, r in c["series"]:
                if u is not None and r:
                    x = months[m]; x[0] += u; x[1] += r; x[2] += 1
        full = max((x[2] for x in months.values()), default=0)
        series = [[m, round(v[0], 3), round(100 * v[0] / v[1], 1)] for m, v in sorted(months.items()) if v[2] == full and v[1]]   # only months in which every fresh node has a record
        pr = [c["projection"] for c in fresh if c.get("projection")]
        out["capacity"] = {"usable": round(sum(c["usable"] for c in caps), 1), "physUsed": round(sum(c["phys"] or 0 for c in caps), 1), "reported": newest,
                           "staleNodes": len(stale), "staleUsableTB": round(sum(c["usable"] for c in stale), 1), "staleSince": min((c["reported"] for c in stale if c["reported"]), default=None),
                           "growth": growth(series), "projection": [min(p[0] for p in pr), round(sum(p[1] for p in pr) / len(pr), 1)] if pr else None}
        ef = [(n["eff"]["reduction"], (n.get("cap") or {}).get("phys") or 0) for n in nodes if (n.get("eff") or {}).get("reduction")]
        w = sum(p for r, p in ef)
        out["efficiency"] = {"reduction": round(sum(r * p for r, p in ef) / w, 2) if w else round(statistics.mean(r for r, p in ef), 2)} if ef else None
    ag = [n["aggr"] for n in nodes if n.get("aggr") and n["aggr"].get("aggregateCount")]
    if ag:
        t = collections.Counter()
        for a_ in ag:
            t.update({k: a_.get(k) or 0 for k in ("aggregateCount", "aggregatesFullWithin12Months", "aggregatesOver90Within12Months", "aggregatesWithFabricPool", "offlineVolumes", "snapLockAggregates")})
            t.update({"type:" + k: v for k, v in (a_.get("types") or {}).items()})
        out["aggregates"] = dict(t)
    if blocks:
        svm = {}
        for b in blocks:
            for v in b["svms"]:
                svm.setdefault(v["n"], v)
        pc = collections.Counter(p for v in svm.values() for p in v["p"])
        out["protocols"] = {"svms": len(svm), "byProtocol": {PROTOCOLS[k]: v for k, v in pc.items()}, "svmDrDestinations": sum(1 for v in svm.values() if v["sub"] == "dp-destination"),
                            "metroclusterSvms": sum(1 for v in svm.values() if v["sub"] in ("sync-source", "sync-destination"))} if svm else None
        sw = {}
        for b in blocks:
            sw.update(b["switches"])
        out["switches"] = list(sw.values())
    # shelves hang off the cluster and every node of an HA pair lists the same stacks, so the largest count any node reports is used, not the sum
    shelf = {}
    for n in nodes:
        for e in n.get("shelves") or []:
            key = (e.get("mod"), e.get("model"))
            shelf[key] = max(shelf.get(key, 0), e.get("n") or 0)
    out["shelves"] = [{"module": k[0], "model": k[1], "count": v} for k, v in shelf.items() if v]
    sp = collections.Counter()
    for n in nodes:
        sp.update(n.get("ports") or {})
    out["ports"] = dict(sp)
    dr = collections.Counter()
    for n in nodes:
        for t, c in (n.get("drives") or {}).items():
            dr[DRIVE_KIND.get(str(t).upper(), str(t))] += c
    out["drives"] = dict(dr)
    out["platform"] = {"haPath": sorted({n["cfg"] for n in nodes if n.get("cfg")}), "allFlash": (all(n["af"] for n in nodes if n.get("af") is not None) if any(n.get("af") is not None for n in nodes) else None),
                       "asar2": any(n.get("asar2") for n in nodes), "powerW": round(sum(n["powerW"] for n in nodes if n.get("powerW")), 0) or None}
    return out


def node_lifecycle(nodes, sf, today):
    """Support dates of StorageGRID hardware: [(serial, name, model)] looked up in the per-node facts. Same date rule as the clusters (earliest of
    eosEarliest and hwEndOfSupport), read from the node's own record; a node with no date is counted apart."""
    out = {"nodes": len(nodes), "past": 0, "within12": 0, "within24": 0, "noDate": 0, "earliest": None, "pastModels": {}}
    for ser, name, model in nodes:
        eos = ((sf or {}).get(str(ser)) or {}).get("eos")
        if not eos:
            out["noDate"] += 1
            continue
        try:
            d = datetime.date.fromisoformat(str(eos)[:10])
        except ValueError:
            out["noDate"] += 1
            continue
        days = (d - today).days
        out["earliest"] = min(out["earliest"] or str(eos)[:10], str(eos)[:10])
        if days < 0:
            out["past"] += 1
            out["pastModels"][str(model or "unknown")] = out["pastModels"].get(str(model or "unknown"), 0) + 1
        elif days <= 365:
            out["within12"] += 1
        elif days <= 730:
            out["within24"] += 1
    return out


def group_insight(clusters):
    """Sums over the clusters of a group (each carries 'insight' from cluster_insight)."""
    g = {"eosPast": 0, "eos12": 0, "eos24": 0, "eosNone": 0, "eosNearest": None, "contractLapsed": 0, "osBehind": 0, "findings": {s: 0 for s in SEVERITIES}, "health": [],
         "asupStale": 0, "unplannedClusters": 0, "growthTBPerMonth": 0.0, "growthClusters": 0, "runwayWithin12": [], "logical": 0.0, "physical": 0.0, "protocols": collections.Counter(),
         "svms": 0, "refresh": collections.Counter(), "measured": 0}
    for c in clusters:
        i = c.get("insight")
        if not i:
            continue
        d = i["life"]["eosDays"]
        if d is None:
            g["eosNone"] += 1
        elif d < 0:
            g["eosPast"] += 1
        elif d < 365:
            g["eos12"] += 1
        elif d < 730:
            g["eos24"] += 1
        if i["life"]["eos"] and (g["eosNearest"] is None or i["life"]["eos"] < g["eosNearest"]):
            g["eosNearest"] = i["life"]["eos"]
        g["contractLapsed"] += bool(i["life"]["contractLapsed"])
        for s, n in i["findings"].items():
            g["findings"][s] += n
        if i["health"]["score"] is not None:
            g["health"].append(i["health"]["score"])
        g["asupStale"] += i["health"]["asupAgeDays"] is not None and i["health"]["asupAgeDays"] > 14
        g["unplannedClusters"] += bool(i["uptime"] and i["uptime"]["unplannedSeconds"] > 0)
        cp = i["capacity"]
        if cp and cp["growth"]:
            g["growthTBPerMonth"] += cp["growth"]["tbPerMonth"]; g["growthClusters"] += 1
            if cp["growth"]["monthsTo85"] is not None and cp["growth"]["monthsTo85"] <= 12:
                g["runwayWithin12"].append(c["name"])
        if i["efficiency"] and cp and cp.get("physUsed"):   # the data reduction ratio Active IQ reports, weighted by each cluster's physical used capacity
            g["logical"] += i["efficiency"]["reduction"] * cp["physUsed"]; g["physical"] += cp["physUsed"]
        if i["protocols"]:
            g["svms"] += i["protocols"]["svms"]
            g["protocols"].update({k: 1 for k in i["protocols"]["byProtocol"]})
        for r in i["life"]["refresh"]:
            g["refresh"][r] += 1
    g["healthAvg"] = round(sum(g["health"]) / len(g["health"]), 0) if g["health"] else None
    g["healthMin"] = min(g["health"]) if g["health"] else None
    del g["health"]
    g["reduction"] = round(g["logical"] / g["physical"], 2) if g["physical"] else None
    g["growthTBPerMonth"] = round(g["growthTBPerMonth"], 1); g["logical"] = round(g["logical"], 1); g["physical"] = round(g["physical"], 1)
    g["staleCapacityClusters"] = sum(1 for c in clusters if (c.get("insight") or {}).get("capacity") and c["insight"]["capacity"]["staleNodes"])
    g["protocols"] = dict(g["protocols"]); g["refresh"] = dict(g["refresh"])
    return g


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def estate(clusters, today):
    """The estate-wide picture and the statements the document opens with. clusters = the model's clusters (those with 'insight' count). Each statement carries the names behind it."""
    cl = [c for c in clusters if c.get("insight")]
    ont = [c for c in cl if c.get("platform") == "ONTAP"]
    e = {"clusters": len(cl), "ontapClusters": len(ont)}
    # ---- lifecycle
    past = [c for c in cl if c["insight"]["life"]["eosDays"] is not None and c["insight"]["life"]["eosDays"] < 0]
    y1 = [c for c in cl if c["insight"]["life"]["eosDays"] is not None and 0 <= c["insight"]["life"]["eosDays"] < 365]
    y2 = [c for c in cl if c["insight"]["life"]["eosDays"] is not None and 365 <= c["insight"]["life"]["eosDays"] < 730]
    none = [c for c in cl if c["insight"]["life"]["eosDays"] is None]
    by_year = collections.OrderedDict()
    for c in sorted((c for c in cl if c["insight"]["life"]["eos"]), key=lambda c: c["insight"]["life"]["eos"]):
        y = by_year.setdefault(c["insight"]["life"]["eos"][:4], {"clusters": 0, "usableTB": 0.0, "nodes": 0})
        y["clusters"] += 1; y["usableTB"] += c["usableTB"]; y["nodes"] += c["nodes"]
    for y in by_year.values():
        y["usableTB"] = round(y["usableTB"], 1)
    sw_out = [c for c in ont if c["insight"]["life"]["swFullDays"] is not None and c["insight"]["life"]["swFullDays"] < 0]
    e["lifecycle"] = {"past": len(past), "within12": len(y1), "within24": len(y2), "noDate": len(none), "byYear": by_year,
                      "pastList": [{"name": c["name"], "city": c["city"], "eos": c["insight"]["life"]["eos"], "usableTB": c["usableTB"], "models": c["models"]} for c in sorted(past, key=lambda c: -c["usableTB"])][:25],
                      "soonList": [{"name": c["name"], "city": c["city"], "eos": c["insight"]["life"]["eos"], "usableTB": c["usableTB"], "models": c["models"]} for c in sorted(y1 + y2, key=lambda c: c["insight"]["life"]["eos"])][:25],
                      "contractLapsed": [c["name"] for c in cl if c["insight"]["life"]["contractLapsed"]], "swPastFullSupport": [c["name"] for c in sw_out],
                      "refresh": dict(collections.Counter(r for c in cl for r in c["insight"]["life"]["refresh"]))}
    # ---- capacity
    gr = [c for c in ont if c["insight"]["capacity"] and c["insight"]["capacity"]["growth"]]
    run = sorted((c for c in gr if c["insight"]["capacity"]["growth"]["monthsTo85"] is not None and c["insight"]["capacity"]["growth"]["monthsTo85"] <= 24), key=lambda c: c["insight"]["capacity"]["growth"]["monthsTo85"])
    stale = [c for c in ont if c["insight"]["capacity"] and c["insight"]["capacity"]["staleNodes"]]
    differ = []
    for c in gr:   # the trend Active IQ's own projection disagrees with: both are shown, neither is preferred
        cp = c["insight"]["capacity"]; g = cp["growth"]
        if cp["projection"]:
            mo = _mi(cp["projection"][0]) - _mi(g["to"])
            line = g["utilPct"] + g["pctPerMonth"] * mo
            if abs(line - cp["projection"][1]) >= 10:
                differ.append({"name": c["name"], "trendPct": round(line, 1), "aiqPct": cp["projection"][1], "month": cp["projection"][0]})
    e["capacity"] = {"measured": len(gr), "growthTBPerMonth": round(sum(c["insight"]["capacity"]["growth"]["tbPerMonth"] for c in gr), 1),
                     "runway": [{"name": c["name"], "city": c["city"], "utilPct": c["insight"]["capacity"]["growth"]["utilPct"], "pctPerMonth": c["insight"]["capacity"]["growth"]["pctPerMonth"],
                                 "monthsTo85": c["insight"]["capacity"]["growth"]["monthsTo85"], "monthsTo100": c["insight"]["capacity"]["growth"]["monthsTo100"],
                                 "months": c["insight"]["capacity"]["growth"]["months"], "usableTB": c["usableTB"]} for c in run][:25],
                     "staleClusters": [{"name": c["name"], "nodes": c["insight"]["capacity"]["staleNodes"], "usableTB": c["insight"]["capacity"]["staleUsableTB"], "since": c["insight"]["capacity"]["staleSince"]} for c in stale],
                     "projectionDiffers": differ[:25],
                     "aggregatesFull12": sum((c["insight"]["aggregates"] or {}).get("aggregatesFullWithin12Months") or 0 for c in ont),
                     "aggregatesOver90": sum((c["insight"]["aggregates"] or {}).get("aggregatesOver90Within12Months") or 0 for c in ont)}
    # ---- platform
    models, ha, drives, ports, shelf, sw = (collections.Counter() for _ in range(6))
    for c in cl:
        i = c["insight"]
        for m in c["models"]:
            models[m] += 1
        for h in i["platform"]["haPath"]:
            ha[h] += 1
        for k, v in i["drives"].items():
            if v:
                drives[k] += v
        for k, v in i["ports"].items():
            ports[f"{int(k) // 1000} GbE" if int(k) >= 1000 else f"{k} Mb"] += v
        for s_ in i["shelves"]:
            if s_["module"]:
                shelf[s_["module"]] += s_["count"]
        for t, m, rcf, st in i["switches"]:
            sw[(t, m)] += 1
    flash = [c for c in ont if c["insight"]["platform"]["allFlash"]]; hyb = [c for c in ont if c["insight"]["platform"]["allFlash"] is False]
    e["platform"] = {"models": dict(models.most_common()), "allFlashClusters": len(flash), "hybridClusters": len(hyb), "asar2Clusters": sum(1 for c in ont if c["insight"]["platform"]["asar2"]),
                     "haPath": dict(ha), "drives": dict(drives.most_common()), "ports": dict(sorted(ports.items(), key=lambda kv: -int(kv[0].split()[0]) if kv[1] else 0)),
                     "shelfModules": dict(shelf.most_common()), "switches": [{"type": k[0], "model": k[1], "clusters": v} for k, v in sw.most_common()],
                     "rcfNotCompliant": sorted({c["name"] for c in cl for t, m, rcf, st in c["insight"]["switches"] if rcf is False}),
                     "powerKW": round(sum(c["insight"]["platform"]["powerW"] or 0 for c in cl) / 1000, 1)}
    # ---- protocols
    pr = collections.Counter(); svms = svmdr = mcs = 0
    for c in ont:
        p = c["insight"]["protocols"]
        if p:
            svms += p["svms"]; svmdr += p["svmDrDestinations"]; mcs += p["metroclusterSvms"]
            for k in p["byProtocol"]:
                pr[k] += 1
    e["protocols"] = {"clustersByProtocol": dict(pr.most_common()), "dataSvms": svms, "svmDrDestinationSvms": svmdr, "metroclusterSvms": mcs, "clustersWithSvmData": sum(1 for c in ont if c["insight"]["protocols"])}
    # ---- availability, visibility, findings, efficiency
    meas = [c for c in cl if c["insight"]["uptime"]]; un = [c for c in meas if c["insight"]["uptime"]["unplannedSeconds"] > 0]
    stale_asup = [c for c in cl if c["insight"]["health"]["asupAgeDays"] is not None and c["insight"]["health"]["asupAgeDays"] > 14]
    off = [c for c in cl if "OFF" in c["insight"]["health"]["asup"]]
    fnd = collections.Counter()
    for c in cl:
        fnd.update(c["insight"]["findings"])
    red = [(c["insight"]["efficiency"]["reduction"], c["insight"]["capacity"]["physUsed"]) for c in ont if c["insight"]["efficiency"] and c["insight"]["capacity"] and c["insight"]["capacity"]["physUsed"]]
    e["availability"] = {"measured": len(meas), "unplannedClusters": [{"name": c["name"], "hours": round(c["insight"]["uptime"]["unplannedSeconds"] / 3600, 1), "months": c["insight"]["uptime"]["unplannedMonths"]} for c in sorted(un, key=lambda c: -c["insight"]["uptime"]["unplannedSeconds"])][:25],
                         "unplannedTotal": len(un), "asupStale": [{"name": c["name"], "days": c["insight"]["health"]["asupAgeDays"]} for c in sorted(stale_asup, key=lambda c: -c["insight"]["health"]["asupAgeDays"])][:25], "asupStaleTotal": len(stale_asup),
                         "asupOff": len(off)}
    e["findings"] = {k: fnd.get(k, 0) for k in SEVERITIES}
    e["efficiency"] = {"reduction": round(sum(r * p for r, p in red) / sum(p for r, p in red), 2) if red else None, "clusters": len(red)}
    # ---- the statements the document opens with
    ins = []
    L = e["lifecycle"]
    if L["past"] or L["within12"] or L["within24"]:
        bits = [x for x in (f"{L['past']} past end of hardware support" if L["past"] else "", f"{L['within12']} within 12 months" if L["within12"] else "", f"{L['within24']} in 12 to 24 months" if L["within24"] else "") if x]
        ins.append({"id": "life", "text": f"Hardware lifecycle: of {len(cl)} systems, " + ", ".join(bits) + (f"; {L['noDate']} carry no support date" if L["noDate"] else "") + ".",
                    "names": [x["name"] for x in L["pastList"] + L["soonList"]][:12]})
    if L["contractLapsed"]:
        ins.append({"id": "contract", "text": f"Support contract: {_plural(len(L['contractLapsed']), 'system')} with an expired contract (Active IQ's contract end date or flag).", "names": L["contractLapsed"][:12]})
    C = e["capacity"]
    if C["runway"]:
        r = C["runway"][0]
        ins.append({"id": "runway", "text": f"Capacity: {_plural(len(C['runway']), 'cluster')} {'reaches' if len(C['runway']) == 1 else 'reach'} 85% used within 24 months at their measured trend; the first is {r['name']} in about {r['monthsTo85']:g} months ({r['utilPct']:g}% now, +{r['pctPerMonth']:g} points a month).",
                    "names": [x["name"] for x in C["runway"]][:12]})
    if C["staleClusters"]:
        t = sum(x["usableTB"] for x in C["staleClusters"])
        ins.append({"id": "stale", "text": f"Capacity reporting: {_plural(len(C['staleClusters']), 'cluster')} {'has' if len(C['staleClusters']) == 1 else 'have'} nodes whose capacity was last reported more than a month before the others ({t:,.0f} TB of usable capacity), so their used % is understated or unknown.", "names": [x["name"] for x in C["staleClusters"]][:12]})
    if C["projectionDiffers"]:
        ins.append({"id": "differ", "text": f"Growth: for {_plural(len(C['projectionDiffers']), 'cluster')} Active IQ's own projection differs by 10 points or more from the measured trend; both are shown in What to watch.", "names": [x["name"] for x in C["projectionDiffers"]][:12]})
    A = e["availability"]
    if A["unplannedTotal"]:
        ins.append({"id": "downtime", "text": f"Availability: {A['unplannedTotal']} of {A['measured']} systems with a measured year recorded unplanned downtime.", "names": [x["name"] for x in A["unplannedClusters"]][:12]})
    if A["asupStaleTotal"] or A["asupOff"]:
        ins.append({"id": "visibility", "text": f"Visibility: {A['asupStaleTotal']} systems last sent AutoSupport more than 14 days ago and {A['asupOff']} have AutoSupport switched off, so what Active IQ shows about them is old.", "names": [x["name"] for x in A["asupStale"]][:12]})
    P = e["platform"]; PR = e["protocols"]
    if PR["clustersWithSvmData"]:
        ins.append({"id": "protocols", "text": "Protocols in use (interfaces of the data SVMs): " + ", ".join(f"{k} on {_plural(v, 'cluster')}" for k, v in PR["clustersByProtocol"].items()) + f"; {PR['dataSvms']} data SVMs"
                    + (f", {PR['svmDrDestinationSvms']} of them SVM-DR destinations" if PR["svmDrDestinationSvms"] else "") + (f", {PR['metroclusterSvms']} in MetroCluster mirror relationships" if PR["metroclusterSvms"] else "") + ".", "names": []})
    if P["allFlashClusters"] or P["hybridClusters"]:
        ins.append({"id": "platform", "text": f"Platform: {P['allFlashClusters']} all-flash and {P['hybridClusters']} hybrid or disk ONTAP clusters" + (f", {P['asar2Clusters']} ASA r2" if P["asar2Clusters"] else "") + (f"; {P['powerKW']:g} kW average draw reported" if P["powerKW"] else "") + ".", "names": []})
    e["insights"] = ins
    return e
