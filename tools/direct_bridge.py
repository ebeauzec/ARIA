"""Bridge from the direct collection to the same cache tables Active IQ fills.

A site that has no Active IQ (a dark site) still needs what the tables give: the normalised reporting_* tables (plain SQL), the daily system_snapshots that
the trend and "what changed" views are built from, and a cache the dashboards can read at start. This module turns the latest direct read of each source into
records with the same field names the Active IQ harvest produces (serialNumber, osVersion, isHAConfigured, isARPEnabled, snapMirrorCount, efficiencyRatio,
capacityUsedKB, risks, ...) and hands them to the same two writers the harvest uses. Nothing is estimated: a figure the system did not give stays empty.

  records(store)                      -> list of system records (one per ONTAP node, one per array or grid)
  mirror(db, store, capture, populate) -> writes them; `capture` and `populate` are the server's _capture_snapshots and _populate_reporting_tables

A system that Active IQ also lists (same serial under another account) is left to Active IQ, so nothing is counted twice.
"""
import json

ACCOUNT_ID = "direct"
ACCOUNT_LABEL = "Direct collection"
KB_PER_TB = 1024 ** 3
SEV = {"critical": "critical", "high": "high", "medium": "medium", "warning": "medium", "low": "low", "info": "low"}


def _g(d, path, default=None):
    cur = d
    for k in path.split("."):
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


def _category(f):
    t = (str(f.get("id") or "") + " " + str(f.get("title") or "")).lower()
    for cat, words in (("Security", ("snmp", "ssh", "admin", "token", "nfs", "export", "tls", "cert", "kmip", "encrypt", "cve", "advisory", "remote", "password", "ldap", "smb", "banner", "mfa")),
                       ("Capacity", ("capacity", "space", "full", "runway", "threshold")),
                       ("Hardware", ("disk", "drive", "controller", "shelf", "hardware", "fan", "psu", "power", "battery", "node", "failover", "path", "bridge", "switch")),
                       ("Software", ("release", "eol", "end-of", "software", "upgrade", "firmware", "version", "behind", "update")),
                       ("Data protection", ("replica", "snapmirror", "snapshot", "protection", "lag", "backup"))):
        if any(w in t for w in words):
            return cat
    return "Configuration"


def _risks(facts, day):
    out = []
    for i, f in enumerate(facts.get("findings") or []):
        if not isinstance(f, dict):
            continue
        out.append({"riskId": "direct-%s" % (f.get("id") or i), "severity": SEV.get(str(f.get("severity") or "info").lower(), "low"), "category": _category(f),
                    "shortName": str(f.get("title") or f.get("id") or "Finding")[:200], "riskDetail": str(f.get("detail") or "")[:1000], "firstSeen": day, "lastSeen": day})
    return out


def _weighted_ratio(aggs):
    num = den = 0.0
    for a in aggs or []:
        r, u = a.get("efficiency_ratio"), a.get("used_tb")
        if isinstance(r, (int, float)) and r > 0 and isinstance(u, (int, float)) and u > 0:
            num, den = num + r * u, den + u
    return round(num / den, 2) if den else ""


def _kb(tb):
    return int(round(tb * KB_PER_TB)) if isinstance(tb, (int, float)) else None


def _record(base, **kw):
    r = dict(base)
    r.update(kw)
    return r


def records_from_facts(entry):
    """Records for one /api/direct/fleet style entry: {source, collected_at, facts}."""
    src, facts = entry.get("source") or {}, entry.get("facts") or {}
    ident = facts.get("identity") or {}
    product = ident.get("product") or ""
    day = str(entry.get("collected_at") or "")[:10]
    summ = facts.get("summary") or {}
    cap = facts.get("capacity") or {}
    total = cap.get("size_tb") if cap.get("size_tb") is not None else cap.get("capacity_tb") if cap.get("capacity_tb") is not None else cap.get("total_tb")
    used = cap.get("used_tb")
    risks = _risks(facts, day)
    base = {"customerName": src.get("customer") or "Direct systems", "siteName": src.get("site") or "", "risks": risks, "cases": [], "contractActive": None,
            "latestAsupDate": "", "_direct": True, "_source": "direct", "systemState": "", "snapMirrorCount": 0}
    base["platformType"] = {"ONTAP": "ONTAP", "E-Series": "E-SERIES", "StorageGRID": "STORAGEGRID"}.get(product, base.get("platformType", ""))   # Active IQ's own field, which the app trusts over guessing from the model name (a direct E-Series "E2860" read as ONTAP, an "SG6060" controller as a grid node)
    if product == "ONTAP":
        prot = facts.get("protection") or {}
        nodes = facts.get("nodes") or [{"name": ident.get("name"), "serial": (ident.get("serials") or [None])[0], "model": (ident.get("models") or [""])[0], "version": ident.get("os_version")}]
        asup = _g(facts, "extra.autosupport_messages.last_sent") or ""
        out = []
        for i, n in enumerate(nodes):
            first = i == 0   # cluster-level capacity is carried by one node so totals over the tables are not multiplied by the node count
            out.append(_record(base, serialNumber=n.get("serial") or "%s-%d" % (ident.get("uuid") or ident.get("name"), i), systemName=n.get("name") or "%s-%d" % (ident.get("name"), i + 1),
                               clusterName=ident.get("name") or "", platform=n.get("model") or "ONTAP", model=n.get("model") or "", osVersion=n.get("version") or ident.get("os_version") or "",
                               isHAConfigured=(len(nodes) > 1) or None, isARPEnabled=(bool(summ.get("arp_enabled")) if summ.get("arp_enabled") is not None else None),
                               isMetroCluster=bool(prot.get("metrocluster")), snapMirrorCount=len(prot.get("relationships") or []), efficiencyRatio=_weighted_ratio(cap.get("aggregates")),
                               capacityUsedKB=_kb(used) if first else None, capacityAllocatedKB=_kb(total) if first else None,
                               capacityAvailableKB=_kb(total - used) if first and total is not None and used is not None else None, latestAsupDate=asup, systemState=str(n.get("state") or "")))
        return out
    if product == "E-Series":
        return [_record(base, serialNumber=ident.get("serial") or ident.get("name") or "", systemName=ident.get("name") or "", clusterName=ident.get("name") or "", platform=ident.get("model") or "E-Series",
                        model=ident.get("model") or "", osVersion=ident.get("os_version") or "", capacityUsedKB=_kb(used), capacityAllocatedKB=_kb(total))]
    if product == "StorageGRID":
        return [_record(base, serialNumber="SG-" + str(ident.get("name") or ""), systemName=ident.get("name") or "", clusterName=ident.get("name") or "", platform="StorageGRID", model="StorageGRID",
                        osVersion=ident.get("os_version") or "", capacityUsedKB=_kb(used), capacityAllocatedKB=_kb(total))]
    red = cap.get("data_reduction")
    return [_record(base, serialNumber=ident.get("id") or ident.get("name") or "", systemName=ident.get("name") or "", clusterName=ident.get("name") or "", platform=ident.get("model") or product,
                    model=ident.get("model") or "", osVersion=ident.get("os_version") or "", efficiencyRatio=round(red, 2) if isinstance(red, (int, float)) else "",
                    capacityUsedKB=_kb(used), capacityAllocatedKB=_kb(total))]


def fleet(store):
    """The same list GET /api/direct/fleet returns, read straight from the store."""
    out = []
    dup = store.primary_ids()[1] if hasattr(store, "primary_ids") else {}   # the same system added under two addresses is mirrored once
    for s in store.sources():
        if s["id"] in dup:
            continue
        r = store.result(s["id"])
        if not (r and r.get("ok") and r.get("payload")):
            continue
        pl = r["payload"]
        base = {"source": {"customer": s.get("customer"), "site": s.get("site"), "label": s.get("label")}, "collected_at": r["collected_at"]}
        if isinstance(pl.get("systems"), list):
            out.extend(dict(base, facts=f) for f in pl["systems"])
        else:
            out.append(dict(base, facts=pl))
    return out


def records(store):
    recs = []
    for e in fleet(store):
        try:
            recs.extend(r for r in records_from_facts(e) if r.get("serialNumber"))
        except Exception:   # one unreadable system never stops the rest
            continue
    return recs


def mirror(db, store, capture, populate):
    """Write the direct systems into system_snapshots and the reporting_* tables. Returns the number of systems written."""
    recs = records(store)
    if not recs:
        return 0
    try:
        owned = {r[0] for r in db.execute("SELECT DISTINCT serial_number FROM reporting_systems WHERE account_id != ?", (ACCOUNT_ID,))}
    except Exception:
        owned = set()
    recs = [r for r in recs if r["serialNumber"] not in owned]
    if not recs:
        return 0
    result = {"systems": recs}
    capture(db, result)
    populate(db, ACCOUNT_ID, ACCOUNT_LABEL, result)
    return len(recs)
