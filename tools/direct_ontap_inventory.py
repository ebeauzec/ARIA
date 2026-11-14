"""The inventory an ONTAP cluster reports about itself: network ports, logical interfaces (IP and FC), licences, SVMs, aggregate detail, node hardware state.

Read-only reduction of the raw REST answers (collected by direct_ontap.ENDPOINTS) to plain rows. Nothing is derived from a table here: every value is what the
cluster says, or a count of what it says. direct_adapter.js turns these rows into the same shapes Active IQ gives for the same things, so one screen and one report
serves both sources.

Field names are the ones NetApp's public ONTAP REST reference lists (docs.netapp.com/us-en/ontap-restapi); every key is read defensively, so a release that
lacks a property leaves that value empty instead of failing the read.
"""
from direct_pure import g, num

# ONTAP service-policy services (REST spells them with underscores, the CLI with hyphens) -> the data protocol Active IQ names on a logical interface.
_SERVICE_PROTOCOL = {"data_nfs": "NFS", "data_cifs": "CIFS", "data_iscsi": "ISCSI", "data_nvme_tcp": "NVME", "data_s3_server": "S3", "data_fcp": "FCP"}
# The built-in policies ONTAP documents (docs.netapp.com, "LIFs and service policies in ONTAP 9.6 and later"): what a LIF on them serves.
_POLICY_PROTOCOLS = {"default-data-files": ["NFS", "CIFS"], "default-data-blocks": ["ISCSI"], "default-data-iscsi": ["ISCSI"], "default-data-nvme-tcp": ["NVME"]}


def _names(items, key="name"):
    return [x.get(key) for x in (items or []) if isinstance(x, dict) and x.get(key)]


def ports(raw):
    """Every Ethernet port: node, name, type, state, speed, MTU, MAC, broadcast domain, IPspace and, for an interface group, its member ports."""
    out = []
    for p in raw.get("ports") or []:
        if not isinstance(p, dict):
            continue
        out.append({"node": g(p, "node.name"), "name": p.get("name"), "type": p.get("type"), "state": p.get("state"), "enabled": p.get("enabled"),
                    "speed": p.get("speed"), "mtu": p.get("mtu"), "mac": p.get("mac_address"), "broadcast_domain": g(p, "broadcast_domain.name"),
                    "ipspace": g(p, "ipspace.name"), "lag_members": [(g(m, "node.name"), m.get("name")) for m in (g(p, "lag.member_ports") or []) if isinstance(m, dict)]})
    return out


def _protocols(lif):
    svc = [s.replace("-", "_") for s in (lif.get("services") or []) if isinstance(s, str)]
    if svc:
        got = sorted({_SERVICE_PROTOCOL[s] for s in svc if s in _SERVICE_PROTOCOL})
        return got
    return list(_POLICY_PROTOCOLS.get(str(g(lif, "service_policy.name") or ""), []))


def lifs(raw):
    """Every IP logical interface with its home and current location and the data protocols its service policy serves."""
    out = []
    for l in raw.get("interfaces") or []:
        if not isinstance(l, dict):
            continue
        out.append({"name": l.get("name"), "svm": g(l, "svm.name"), "kind": "ip", "state": l.get("state"), "enabled": l.get("enabled"), "address": g(l, "ip.address"),
                    "service_policy": g(l, "service_policy.name"), "protocols": _protocols(l),
                    "home_node": g(l, "location.home_node.name"), "home_port": g(l, "location.home_port.name"), "node": g(l, "location.node.name"), "port": g(l, "location.port.name"),
                    "is_home": g(l, "location.is_home"), "failover": g(l, "location.failover")})
    for l in raw.get("fc_interfaces") or []:
        if not isinstance(l, dict):
            continue
        proto = str(l.get("data_protocol") or "").lower()
        out.append({"name": l.get("name"), "svm": g(l, "svm.name"), "kind": "fc", "state": l.get("state"), "enabled": l.get("enabled"), "address": None, "wwpn": l.get("wwpn"),
                    "service_policy": None, "protocols": ["NVME"] if proto == "fc_nvme" else (["FCP"] if proto else []),
                    "home_node": g(l, "location.home_node.name"), "home_port": g(l, "location.home_port.name"), "node": g(l, "location.node.name"), "port": g(l, "location.port.name"),
                    "is_home": g(l, "location.is_home"), "failover": None})
    return out


def licenses(raw):
    """One row per installed licence key: package, owner, serial number, whether it is an evaluation key, its state and expiry."""
    out = []
    for lic in raw.get("licenses") or []:
        if not isinstance(lic, dict) or str(lic.get("state") or "").lower() == "unlicensed":     # a package that is not installed is not a licence
            continue
        keys = lic.get("licenses")
        keys = keys if isinstance(keys, list) and keys else [{}]
        for k in keys:
            k = k if isinstance(k, dict) else {}
            out.append({"package": lic.get("name"), "state": lic.get("state"), "scope": lic.get("scope"), "owner": k.get("owner"), "serial": k.get("serial_number"),
                        "evaluation": k.get("evaluation"), "active": k.get("active"), "expires": k.get("expiry_time")})
    return out


def svms(raw, cluster_name, node_names):
    """The SVMs the cluster lists, plus the system SVMs that only appear on logical interfaces (cluster, node and admin SVM), each with its identifier and kind."""
    rows, seen = [], set()
    for s in raw.get("svms") or []:
        if not isinstance(s, dict):
            continue
        sub = str(s.get("subtype") or "default")
        rows.append({"id": s.get("uuid"), "name": s.get("name"), "type": "DATA", "subtype": sub.replace("_", "-")})
        seen.add(s.get("name"))
    for n in sorted({g(l, "svm.name") for l in (raw.get("interfaces") or []) if isinstance(l, dict)} - seen - {None}):
        kind = "SYSTEM" if n == "Cluster" else "ADMIN" if n == cluster_name else "NODE" if n in node_names else "DATA"
        rows.append({"id": None, "name": n, "type": kind, "subtype": "default"})
    return rows


def aggregate_detail(raw, aggregates):
    """What the cluster says per aggregate: the aggregates that have a FabricPool object store attached, and each one's efficiency ratio without snapshots."""
    cl = raw.get("aggr_cloud")
    known = isinstance(cl, list) and bool(cl)
    tiered = [a.get("name") for a in (cl or []) if isinstance(a, dict) and g(a, "cloud_storage.stores")]
    ratios = {}
    for a in (raw.get("aggr_eff") if isinstance(raw.get("aggr_eff"), list) and raw.get("aggr_eff") else raw.get("aggregates")) or []:
        r = num(g(a, "space.efficiency_without_snapshots.ratio"))
        if isinstance(a, dict) and a.get("name") and r > 0:
            ratios[a["name"]] = round(r, 2)
    return {"aggregates": len(aggregates), "fabricpool_known": known, "tiered": tiered, "ratios": ratios}


def efficiency(raw):
    """Per aggregate, what the cluster says about storage efficiency (bytes): the ratio with and without snapshot savings, the logical space used, and the space that
    deduplication and compaction saved. The separate read of exactly these properties is used when it answered, else the aggregate read that asked for all of `space`."""
    src = raw.get("aggr_eff")
    if not isinstance(src, list) or not src:
        src = raw.get("aggregates") or []
    rows = []
    for a in src:
        if not isinstance(a, dict) or not a.get("name"):
            continue
        row = {"name": a.get("name"), "node": g(a, "node.name"),
               "ratio": g(a, "space.efficiency.ratio"), "logical_used": g(a, "space.efficiency.logical_used"), "savings": g(a, "space.efficiency.savings"),
               "ratio_nosnap": g(a, "space.efficiency_without_snapshots.ratio"), "logical_nosnap": g(a, "space.efficiency_without_snapshots.logical_used"),
               "physical_used": g(a, "space.block_storage.physical_used"), "dedup_saved": g(a, "space.block_storage.volume_deduplication_space_saved"),
               "compaction_saved": g(a, "space.block_storage.data_compaction_space_saved")}
        if any(v is not None for k, v in row.items() if k not in ("name", "node")):
            rows.append(row)
    return rows


def efficiency_off(raw):
    """The aggregates that hold at least one data volume whose storage efficiency is disabled (the volume's own efficiency state, ONTAP 9.9 and later); None when the
    cluster did not state it for any volume. The root volume and the metadata volumes are not data volumes."""
    stated = [v for v in raw.get("volumes") or [] if isinstance(v, dict) and g(v, "efficiency.state") and v.get("name") != "vol0" and not str(v.get("name") or "").startswith("MDV_")]
    if not stated:
        return None
    off = set()
    for v in stated:
        if str(g(v, "efficiency.state")).lower() == "disabled":
            for a in g(v, "aggregates") or []:
                if isinstance(a, dict) and a.get("name"):
                    off.add(a["name"])
    return sorted(off)


def drives(raw):
    """The drive inventory the cluster reports, one row per model, type and firmware revision: how many drives, the usable size of one (bytes) and its rotational speed."""
    by = {}
    for d in raw.get("disks") or []:
        if not isinstance(d, dict) or not d.get("model"):
            continue
        key = (str(d.get("model")), str(d.get("type") or ""), str(d.get("firmware_version") or ""))
        row = by.setdefault(key, {"model": key[0], "type": key[1], "firmware": key[2], "count": 0, "usable_bytes": None, "rpm": None})
        row["count"] += 1
        if row["usable_bytes"] is None and d.get("usable_size"):
            row["usable_bytes"] = d.get("usable_size")
        if row["rpm"] is None and d.get("rpm"):
            row["rpm"] = d.get("rpm")
    return sorted(by.values(), key=lambda r: (r["model"], r["firmware"]))


def node_hardware(raw):
    """Per node: the storage path configuration, hardware-assisted takeover, NVRAM battery, spares-low flag and failed-fan and power-supply counts the node reports."""
    out = {}
    for n in raw.get("node_hw") or []:
        if not isinstance(n, dict) or not n.get("name"):
            continue
        out[n["name"]] = {"storage_configuration": n.get("storage_configuration"), "hw_assist": g(n, "hw_assist.status.enabled"), "nvram_battery": g(n, "nvram.battery_state"),
                          "spares_low": n.get("is_spares_low"), "machine_type": n.get("system_machine_type"),
                          "failed_fans": g(n, "controller.failed_fan.count"), "failed_power_supplies": g(n, "controller.failed_power_supply.count"),
                          "over_temperature": g(n, "controller.over_temperature")}
    return out


def inventory(raw, ident, aggregates):
    """Everything above in one dictionary; each part fails on its own so one odd answer never costs the rest."""
    out = {}
    nodes = [n.get("name") for n in (raw.get("nodes") or []) if isinstance(n, dict) and n.get("name")]
    for key, fn in (("ports", lambda: ports(raw)), ("lifs", lambda: lifs(raw)), ("licenses", lambda: licenses(raw)),
                    ("svms", lambda: svms(raw, ident.get("name"), nodes)), ("aggregate_detail", lambda: aggregate_detail(raw, aggregates)),
                    ("node_hw", lambda: node_hardware(raw)), ("efficiency", lambda: efficiency(raw)), ("efficiency_off", lambda: efficiency_off(raw)),
                    ("drives", lambda: drives(raw))):
        try:
            out[key] = fn()
        except Exception:
            out[key] = None
    return out
