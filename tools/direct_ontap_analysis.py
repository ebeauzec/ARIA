"""Deeper analysis of an ONTAP cluster read through its REST API.

analyse(raw, extra_raw) -> (analysis dict, findings list). It uses what direct_ontap.collect() already holds (licences, drives, volumes, ports, nodes, EMS events)
and two optional reads (QoS policies, Fibre Channel ports). Every field is read defensively; a block exists only when the cluster gave the facts for it, and a
read that failed (None) is never taken as "nothing there". Field names follow NetApp's published REST API; none of it has been checked on real hardware yet.

The checks:
  * licences                  expired, expiring within 60 days, not compliant
  * spare drives              a node with drives of one type in aggregates and no spare of that type (partitioned drives are not judged)
  * drive firmware            drives grouped by model and firmware version
  * EMS events                recent error, alert and emergency events grouped by message
  * volumes                   inode use at 80% or more, snapshots above their reserve, volumes with no storage efficiency, tiering policy, SnapLock, QoS
  * ports                     a mix of MTU sizes within one broadcast domain
  * Fibre Channel ports       enabled but not online
  * HA                        a giveback that failed
  * QoS policies              what limits exist and how many objects they cover
"""
from datetime import datetime, timezone

TB = float(1024 ** 4)
GB = float(1024 ** 3)


def num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def g(d, path, default=None):
    cur = d
    for k in path.split("."):
        if isinstance(cur, dict) and k in cur and cur[k] is not None:
            cur = cur[k]
        else:
            return default
    return cur


def _l(x):
    return x if isinstance(x, list) else []


def _days_to(ts, now):
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if t.year >= 2090:    # a licence that does not expire is given a date far away
            return None
        return int((t - now).total_seconds() // 86400)
    except (TypeError, ValueError):
        return None


def analyse(raw, extra_raw=None, now=None):
    now = now or datetime.now(timezone.utc)
    extra_raw = extra_raw or {}
    out, f = {"family": "ontap"}, []

    def add(fid, sev, title, detail, cmd="", evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "command": cmd, "evidence": evidence or {}})
    _licences(raw, now, out, add)
    _drives(raw, out, add)
    _ems(raw, out)
    _volumes(raw, out, add)
    _ports(raw, out, add)
    _fc(extra_raw, out, add)
    _ha(raw, out, add)
    _qos(raw, extra_raw, out)
    return (out if len(out) > 1 else {}), f


def _licences(raw, now, out, add):
    rows = []
    for lic in _l(raw.get("licenses")):
        if not isinstance(lic, dict):
            continue
        days = [d for d in (_days_to(x.get("expiry_time"), now) for x in _l(lic.get("licenses")) if isinstance(x, dict)) if d is not None]
        rows.append({"name": lic.get("name"), "state": lic.get("state"), "scope": lic.get("scope"), "days_left": min(days) if days else None, "installed": len(_l(lic.get("licenses")))})
    if not rows:
        return
    out["licences"] = sorted(rows, key=lambda r: (r["days_left"] is None, r["days_left"] if r["days_left"] is not None else 0, str(r["name"])))[:80]
    expired = [r for r in rows if r["days_left"] is not None and r["days_left"] < 0]
    soon = [r for r in rows if r["days_left"] is not None and 0 <= r["days_left"] <= 60]
    bad = [r for r in rows if str(r.get("state") or "").lower() == "noncompliant"]
    if expired:
        add("license-expired", "high", "%d licence(s) have expired" % len(expired), ", ".join("%s (%d days ago)" % (r["name"], -r["days_left"]) for r in expired[:8]), "system license show", {"licences": expired[:20]})
    if soon:
        add("license-expiring", "medium", "%d licence(s) expire within 60 days" % len(soon), ", ".join("%s (%d days)" % (r["name"], r["days_left"]) for r in soon[:8]), "system license show", {"licences": soon[:20]})
    if bad:
        add("license-noncompliant", "medium", "%d licence(s) are not compliant" % len(bad), ", ".join(str(r["name"]) for r in bad[:8]), "system license show", {"licences": bad[:20]})


def _drives(raw, out, add):
    disks = [d for d in _l(raw.get("disks")) if isinstance(d, dict)]
    if raw.get("disks") is None or not disks:
        return
    by = {}
    for d in disks:
        key = (g(d, "node.name") or "", str(d.get("type") or d.get("model") or ""))
        row = by.setdefault(key, {"node": key[0], "type": key[1], "aggregate": 0, "spare": 0, "shared": 0, "unassigned": 0, "broken": 0, "other": 0})
        ct = str(d.get("container_type") or "").lower()
        row[ct if ct in ("aggregate", "spare", "shared", "unassigned", "broken") else "other"] += 1
    rows = sorted(by.values(), key=lambda r: (r["node"], r["type"]))
    out["spares"] = rows[:60]
    nospare = [r for r in rows if r["node"] and r["aggregate"] > 0 and r["spare"] == 0 and r["shared"] == 0]
    if nospare:
        add("spares-none", "medium", "%d node and drive-type combination(s) have no spare drive" % len(nospare),
            "; ".join("%s (%s)" % (r["node"], r["type"] or "unknown type") for r in nospare[:6]), "storage aggregate show-spare-disks", {"nodes": nospare[:20]})
    by_shelf = {}
    for d in disks:
        nm = str(d.get("name") or "")
        if nm.count(".") >= 2 and d.get("firmware_version"):
            kk = (nm.rsplit(".", 1)[0], str(d.get("model") or ""), str(d.get("firmware_version")))
            by_shelf[kk] = by_shelf.get(kk, 0) + 1
    if by_shelf:
        out["drive_by_shelf"] = [{"shelf": k[0], "model": k[1], "firmware": k[2], "drives": n} for k, n in sorted(by_shelf.items())][:400]
    fw = {}
    for d in disks:
        k = (str(d.get("model") or ""), str(d.get("firmware_version") or ""))
        if k[1]:
            fw[k] = fw.get(k, 0) + 1
    if fw:
        out["drive_firmware"] = [{"model": k[0], "firmware": k[1], "drives": n} for k, n in sorted(fw.items(), key=lambda kv: (kv[0][0], -kv[1]))][:60]
        multi = {}
        for (m, v), n in fw.items():
            multi.setdefault(m, []).append(v)
        mixed = sorted(m for m, vs in multi.items() if len(vs) > 1)
        if mixed:
            out["drive_firmware_mixed"] = mixed[:30]


def _ems(raw, out):
    ev = [e for e in _l(raw.get("ems")) if isinstance(e, dict)]
    if not ev:
        return
    by = {}
    for e in ev:
        name = g(e, "message.name") or "unnamed"
        row = by.setdefault(name, {"name": name, "severity": g(e, "message.severity") or e.get("severity"), "count": 0, "newest": "", "node": g(e, "node.name"), "text": str(e.get("log_message") or "")[:160]})
        row["count"] += 1
        t = str(e.get("time") or "")
        if t > row["newest"]:
            row["newest"], row["text"] = t, str(e.get("log_message") or "")[:160]
    out["ems_by_message"] = sorted(by.values(), key=lambda r: (-r["count"], r["name"]))[:25]


def _volumes(raw, out, add):
    vols = [v for v in _l(raw.get("volumes")) if isinstance(v, dict)]
    data = [v for v in vols if str(v.get("style", "")).startswith("flex") and not str(v.get("name") or "").startswith("MDV_") and v.get("name") != "vol0"
            and str(v.get("type")) in ("rw", "None", "")]
    if not data:
        return
    inode, over, noeff = [], [], []
    tier, snaplock = {}, {}
    qos = 0
    for v in data:
        ref = "%s:%s" % (g(v, "svm.name") or "", v.get("name"))
        fm, fu = num(g(v, "files.maximum")), num(g(v, "files.used"))
        if fm and fu / fm >= 0.8:
            inode.append({"volume": ref, "used_pct": round(100 * fu / fm, 1), "files_used": int(fu), "files_max": int(fm)})
        size, snap_used = num(g(v, "space.size")), num(g(v, "space.snapshot.used"))
        rp = g(v, "space.snapshot.reserve_percent")
        if rp is not None and size and snap_used > size * num(rp) / 100.0 and snap_used > GB:
            over.append({"volume": ref, "snapshot_gb": round(snap_used / GB, 1), "reserve_gb": round(size * num(rp) / 100.0 / GB, 1)})
        comp, ded = str(g(v, "efficiency.compression") or "").lower(), str(g(v, "efficiency.dedupe") or "").lower()
        if comp and ded and comp == "none" and ded == "none":
            noeff.append({"volume": ref, "used_gb": round(num(g(v, "space.used")) / GB, 1)})
        tp = str(g(v, "tiering.policy") or "")
        if tp:
            tier[tp] = tier.get(tp, 0) + 1
        sl = str(g(v, "snaplock.type") or "")
        if sl and sl != "non_snaplock":
            snaplock[sl] = snaplock.get(sl, 0) + 1
        if g(v, "qos.policy.name"):
            qos += 1
    out["volume_analysis"] = {k: v for k, v in {
        "data_volumes": len(data), "inodes_80": sorted(inode, key=lambda r: -r["used_pct"])[:30], "snapshots_over_reserve": sorted(over, key=lambda r: -r["snapshot_gb"])[:30],
        "no_efficiency": sorted(noeff, key=lambda r: -r["used_gb"])[:30], "no_efficiency_count": len(noeff), "tiering_policy": tier or None, "snaplock": snaplock or None, "with_qos_policy": qos}.items() if v is not None}
    if inode:
        add("inodes-80", "medium", "%d volume(s) have used 80%% or more of their inodes" % len(inode), ", ".join("%s (%s%%)" % (r["volume"], r["used_pct"]) for r in inode[:6]),
            "volume show -files-used > ... -fields files,files-used", {"volumes": inode[:20]})
    if over:
        add("snapshots-over-reserve", "info", "%d volume(s) hold more snapshot data than their snapshot reserve" % len(over), ", ".join("%s (%s GB of %s GB)" % (r["volume"], r["snapshot_gb"], r["reserve_gb"]) for r in over[:5]),
            "volume show -fields snapshot-reserve-available,percent-snapshot-space", {"volumes": over[:20]})
    if noeff:
        add("efficiency-off", "info", "%d volume(s) have neither compression nor deduplication" % len(noeff), ", ".join(r["volume"] for r in noeff[:6]), "volume efficiency show", {"volumes": noeff[:20]})


def _ports(raw, out, add):
    ports = [p for p in _l(raw.get("ports")) if isinstance(p, dict)]
    if not ports:
        return
    bd = {}
    for p in ports:
        d = g(p, "broadcast_domain.name")
        if d and p.get("mtu"):
            bd.setdefault(d, set()).add(int(num(p.get("mtu"))))
    mixed = {d: sorted(m) for d, m in bd.items() if len(m) > 1}
    rows = [{"node": g(p, "node.name"), "name": p.get("name"), "state": p.get("state"), "speed": p.get("speed"), "mtu": p.get("mtu"), "domain": g(p, "broadcast_domain.name")} for p in ports]
    out["ports"] = {"total": len(ports), "mixed_mtu": mixed or None, "rows": rows[:200]}
    out["ports"] = {k: v for k, v in out["ports"].items() if v is not None}
    _cluster_ports(ports, _l(raw.get("nodes")), add)
    for d, m in sorted(mixed.items())[:10]:
        add("mtu-mismatch", "medium", "Ports in broadcast domain %s use different MTU sizes" % d, "MTU values: %s. Ports in one broadcast domain are meant to share one MTU." % ", ".join(str(x) for x in m),
            "network port show -fields mtu,broadcast-domain", {"domain": d, "mtu": m})


def _cluster_ports(ports, nodes, add):
    """Cluster network cabling, by NetApp's documented rules (docs.netapp.com, "Network cabling guidelines"): there should always be two or more cluster connections to each node.
    Judged only for a cluster of two or more nodes: a single-node cluster has no cluster network, and a two-node switchless cluster connects the cluster ports node to node (no switch
    is expected, so none is asserted). The cluster ports are the physical ports of the Cluster broadcast domain / IPspace."""
    if len(nodes) < 2:
        return
    cl = [p for p in ports if (g(p, "broadcast_domain.name") == "Cluster" or g(p, "ipspace.name") == "Cluster") and str(p.get("type") or "physical").lower() == "physical"]
    if not cl:
        return
    per = {}
    for p in cl:
        per.setdefault(g(p, "node.name") or "", []).append(p)
    few = sorted(n for n in (x.get("name") for x in nodes if isinstance(x, dict)) if n and len(per.get(n, [])) < 2)
    if few:
        add("cab-cluster-ports-few", "medium", "Node has fewer than two cluster network ports", "Nodes with fewer than two cluster ports: %s. NetApp's cabling guidelines call for two or more cluster connections to each node." % ", ".join(few[:6]),
            "network port show -ipspace Cluster", {"nodes": few})
    off = [p for p in cl if p.get("enabled", True) and str(p.get("state") or "").lower() not in ("up", "")]
    if off:
        add("cab-cluster-port-down", "medium", "One or more cluster network ports are currently offline", ", ".join("%s:%s (%s)" % (g(p, "node.name"), p.get("name"), p.get("state")) for p in off[:6]) + ".",
            "network port show -ipspace Cluster", {"ports": [{"node": g(p, "node.name"), "name": p.get("name")} for p in off[:20]]})


def _fc(extra_raw, out, add):
    fc = extra_raw.get("fc_ports")
    if fc is None:
        return
    rows = []
    for p in _l(fc):
        if not isinstance(p, dict):
            continue
        sp = p.get("speed")
        rows.append({"node": g(p, "node.name"), "name": p.get("name"), "state": p.get("state"), "enabled": p.get("enabled"), "wwpn": p.get("wwpn"),
                     "speed": g(sp, "configured") if isinstance(sp, dict) else sp, "description": p.get("description")})
    if not rows:
        return
    out["fc_ports"] = rows[:100]
    down = [r for r in rows if r.get("enabled") is not False and str(r.get("state") or "").lower() not in ("online", "")]
    if down:
        # a port with no LIF or no cable is enabled and offline by design, and the data read does not say which: an observation, not a fault
        add("fc-port-down", "info", "%d Fibre Channel port(s) are enabled but not online" % len(down), ", ".join("%s:%s (%s)" % (r["node"], r["name"], r["state"]) for r in down[:6]) + ". Expected for ports that are not cabled or have no LIF; confirm against the intended design.",
            "network fcp adapter show", {"ports": down[:20]})


def _ha(raw, out, add):
    bad = []
    for n in _l(raw.get("nodes")):
        if isinstance(n, dict) and str(g(n, "ha.giveback.state") or "").lower() == "failed":
            bad.append(n.get("name"))
    if bad:
        add("giveback-failed", "high", "A giveback has failed", ", ".join(str(b) for b in bad), "storage failover show", {"nodes": bad})


def _qos(raw, extra_raw, out):
    pol = extra_raw.get("qos_policies")
    if pol is None:
        return
    rows = []
    for p in _l(pol):
        if not isinstance(p, dict):
            continue
        fx, ad = p.get("fixed") or {}, p.get("adaptive") or {}
        rows.append({"name": p.get("name"), "svm": g(p, "svm.name"), "kind": "adaptive" if ad else "fixed" if fx else None, "max_iops": fx.get("max_throughput_iops"), "max_mbps": fx.get("max_throughput_mbps"),
                     "min_iops": fx.get("min_throughput_iops"), "peak_iops": ad.get("peak_iops"), "expected_iops": ad.get("expected_iops"), "objects": p.get("object_count")})
    if rows:
        out["qos_policies"] = sorted(rows, key=lambda r: -(num(r.get("objects"))))[:60]
