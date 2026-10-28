"""Deeper analysis of a Pure Storage array read through its REST 2.x API (FlashArray and FlashBlade).

analyse(raw, fa, payload, extra_raw) -> (analysis dict, findings list). It only reads what direct_pure.collect() and direct_extra.collect_pure() already fetched:
the core answers (arrays, hosts, volumes, protection groups, network interfaces, drives, hardware) and a few optional ones (protection group snapshots, group and
policy members, per-volume performance, subscriptions). Every field is read defensively; a block exists only when the array gave the facts for it, and nothing
is estimated. Field names follow Pure's public REST 2.x model definitions (the published py-pure-client SDK); the first run on a real array shows any that differ
(see direct_pure.diagnose()).

The checks (what each one rests on is in its finding text):
  * parity below 1.0                      array "parity": data is being rebuilt
  * host connectivity                      each host's "port_connectivity" (Redundant, Uneven, Single Controller, Unused Port, None)
  * SafeMode                               protection groups with retention_lock "ratcheted", and the array's manual-eradication state
  * snapshot freshness                     the newest snapshot of a group against its own enabled schedule
  * volumes in no group or snapshot policy only when the groups name volumes (not hosts or host groups)
  * space held by volumes that no host uses, and by destroyed volumes waiting to be eradicated
  * time source, console and session settings, encryption at rest
  * network interface MTU and enabled state
  * FlashBlade: file systems whose NFS rules let every client write
"""
import time

TB = float(1024 ** 4)
GB = float(1024 ** 3)
DAY_MS = 86400000.0

# host connectivity states Pure documents for a host (HostPortConnectivity.details): these are fine, the others are a path problem
_HOST_OK = {"redundant", "redundant-failover", "n/a", ""}


def num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def tb(b):
    return round(num(b) / TB, 3) if b is not None else None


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


def _name_of(ref):
    return ref.get("name") if isinstance(ref, dict) else (ref if isinstance(ref, str) else None)


def _days(ms):
    return round(num(ms) / DAY_MS, 1) if ms is not None else None


def analyse(raw, fa, payload, extra_raw=None, now_ms=None):
    now_ms = now_ms or time.time() * 1000
    extra_raw = extra_raw or {}
    out, f = {}, []

    def add(fid, sev, title, detail, evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "evidence": evidence or {}})
    arr = (raw.get("arrays") or [{}])[0] if isinstance((raw.get("arrays") or [None])[0], dict) else {}
    sp0 = (raw.get("arrays/space") or [{}])[0] if isinstance((raw.get("arrays/space") or [None])[0], dict) else {}
    if fa:
        _fa(raw, arr, sp0, payload, extra_raw, now_ms, out, add)
    else:
        _fb(raw, arr, sp0, payload, extra_raw, now_ms, out, add)
    _network(raw, out, add)
    _hw_ports(raw, out)
    _performance(raw, extra_raw, out)
    sub = _subscription(extra_raw)
    if sub:
        out["subscription"] = sub
    return out, f


# ── FlashArray ──────────────────────────────────────────────────────────────────────────────────────
def _fa(raw, arr, sp0, payload, extra_raw, now_ms, out, add):
    # array-level settings
    ec = arr.get("eradication_config") if isinstance(arr.get("eradication_config"), dict) else {}
    enc = arr.get("encryption") if isinstance(arr.get("encryption"), dict) else {}
    dare = enc.get("data_at_rest") if isinstance(enc.get("data_at_rest"), dict) else {}
    parity = arr.get("parity") if arr.get("parity") is not None else sp0.get("parity")
    ntp = [n for n in _l(arr.get("ntp_servers")) if n]
    idle = arr.get("idle_timeout")
    delay = ec.get("eradication_delay") if ec.get("eradication_delay") is not None else ec.get("enabled_delay")
    out["settings"] = {"parity": parity, "time_zone": arr.get("time_zone"), "ntp_servers": ntp,
                       "idle_timeout_min": round(num(idle) / 60000, 1) if idle is not None else None, "console_lock": arr.get("console_lock_enabled"),
                       "banner_set": bool(arr.get("banner")) if "banner" in arr else None, "scsi_timeout_s": round(num(arr.get("scsi_timeout")) / 1000, 1) if arr.get("scsi_timeout") is not None else None,
                       "eradication_delay_days": _days(delay), "manual_eradication": ec.get("manual_eradication"),
                       "encryption_at_rest": dare.get("enabled") if dare else None, "encryption_algorithm": dare.get("algorithm") if dare else None}
    out["settings"] = {k: v for k, v in out["settings"].items() if v is not None}
    if parity is not None and num(parity, 1.0) < 1.0:
        add("parity-below-full", "warning", "The array is rebuilding data redundancy",
            "Parity is %.1f%%. Purity rebuilds redundancy by itself whenever parity is below 100%%; check for a failed drive or module." % (num(parity) * 100), {"parity": parity})
    if arr and "ntp_servers" in arr and not ntp:
        add("ntp-none", "warning", "No NTP server is configured", "The array clock is not synchronised, so alert, snapshot and log times can drift from the rest of the site.", {})
    if dare and dare.get("enabled") is False:
        add("encryption-at-rest-off", "warning", "Encryption at rest is not enabled", "The array reports data-at-rest encryption as disabled.", {})
    inst, ent = sp0.get("capacity_installed"), sp0.get("capacity") or arr.get("capacity")
    if inst and ent:
        out["capacity_entitlement"] = {"installed_tb": tb(inst), "usable_tb": tb(ent), "locked_tb": round(max(0.0, tb(inst) - tb(ent)), 3)}

    # hosts: the array's own view of how each host reaches it
    hosts = [h for h in _l(raw.get("hosts")) if isinstance(h, dict) and not h.get("destroyed")]
    by_state, bad = {}, []
    for h in hosts:
        pc = h.get("port_connectivity") if isinstance(h.get("port_connectivity"), dict) else {}
        det = str(pc.get("details") or "").strip()
        st = str(pc.get("status") or "").strip().lower()
        if det or st:
            by_state[det or "unknown"] = by_state.get(det or "unknown", 0) + 1
        none_ok = det.lower() == "none" and num(h.get("connection_count"), 0) == 0    # a host with no volume has nothing to be redundant about
        if det and det.lower() not in _HOST_OK and not none_ok:
            bad.append({"name": h.get("name"), "state": det, "health": st or None, "personality": h.get("personality"), "host_group": g(h, "host_group.name"),
                        "volumes": h.get("connection_count")})
    if any(h.get("port_connectivity") for h in hosts):
        out["host_connectivity"] = {"total": len(hosts), "by_state": by_state, "problems": bad[:100]}
    if bad:
        crit = any(b["health"] == "critical" for b in bad)
        add("host-path-not-redundant", "critical" if crit else "warning", "%d host(s) do not have redundant paths to the array" % len(bad),
            "; ".join("%s (%s)" % (b["name"], b["state"]) for b in bad[:8]) + (" ..." if len(bad) > 8 else "") +
            ". The array reports these states itself: a host seen by one controller only, or unevenly, loses access when that controller restarts during an upgrade.", {"hosts": bad[:30]})

    # volumes
    vols = [v for v in _l(raw.get("volumes")) if isinstance(v, dict)]
    live = [v for v in vols if not v.get("destroyed")]
    dead = [v for v in vols if v.get("destroyed")]
    regular = [v for v in live if str(v.get("subtype") or "regular").lower() in ("regular", "")]
    unconn = [v for v in regular if "connection_count" in v and num(v.get("connection_count")) == 0]
    dead_b = sum(num(g(v, "space.total_physical")) for v in dead)
    unconn_b = sum(num(g(v, "space.total_physical")) for v in unconn)
    sizable = sorted(regular, key=lambda v: -num(g(v, "space.total_physical")))[:25]
    least = sorted([v for v in sizable if num(g(v, "space.data_reduction")) > 0], key=lambda v: num(g(v, "space.data_reduction")))[:5]
    out["volumes"] = {"live": len(live), "destroyed": len(dead), "destroyed_physical_tb": tb(dead_b),
                      "destroyed_wait_days_max": _days(max([num(v.get("time_remaining")) for v in dead] or [0])) if dead else None,
                      "not_connected": len(unconn) if any("connection_count" in v for v in regular) else None, "not_connected_physical_tb": tb(unconn_b),
                      "not_connected_examples": [{"name": v.get("name"), "physical_tb": tb(g(v, "space.total_physical")), "provisioned_tb": tb(v.get("provisioned"))} for v in sorted(unconn, key=lambda v: -num(g(v, "space.total_physical")))[:10]],
                      "least_reduced": [{"name": v.get("name"), "physical_tb": tb(g(v, "space.total_physical")), "reduction": round(num(g(v, "space.data_reduction")), 2)} for v in least]}
    out["volumes"] = {k: v for k, v in out["volumes"].items() if v is not None}
    if unconn and unconn_b > 0:
        add("volumes-not-connected", "info", "%d volume(s) are connected to no host" % len(unconn),
            "They hold %.2f TB of physical space. Check whether they are still needed." % tb(unconn_b), {"volumes": out["volumes"]["not_connected_examples"]})
    if dead and dead_b > 0:
        add("destroyed-volumes-space", "info", "%d destroyed volume(s) still hold %.2f TB" % (len(dead), tb(dead_b)),
            "The space returns when they are eradicated%s." % (" (the array waits %s days first)" % out["settings"]["eradication_delay_days"] if out["settings"].get("eradication_delay_days") else ""), {})

    # protection: groups, SafeMode, snapshot freshness
    pgs = [p for p in _l(raw.get("protection-groups")) if isinstance(p, dict) and not p.get("destroyed") and p.get("is_local") is not False]
    snaps = [s for s in _l(extra_raw.get("pg_snapshots")) if isinstance(s, dict) and not s.get("destroyed")]
    snaps_complete = bool(extra_raw.get("pg_snapshots") is not None) and len(snaps) < 500
    newest = {}
    for s in snaps:
        nm = s.get("name") or ""
        pg = _name_of(s.get("source")) or (nm.rsplit(".", 1)[0] if "." in nm else nm)
        t = num(s.get("created"))
        if t and t > newest.get(pg, 0):
            newest[pg] = t
    rows, stale, never = [], [], []
    for p in pgs:
        sch = p.get("snapshot_schedule") if isinstance(p.get("snapshot_schedule"), dict) else {}
        rsch = p.get("replication_schedule") if isinstance(p.get("replication_schedule"), dict) else {}
        keep = p.get("source_retention") if isinstance(p.get("source_retention"), dict) else {}
        freq, en = num(sch.get("frequency")), sch.get("enabled")
        last = newest.get(p.get("name"))
        age = (now_ms - last) / 1000.0 if last else None
        row = {"name": p.get("name"), "volumes": p.get("volume_count"), "hosts": (num(p.get("host_count")) + num(p.get("host_group_count"))) or None, "targets": p.get("target_count"),
               "snapshot_every_s": round(freq / 1000) if freq else None, "snapshots_enabled": en, "replication_enabled": rsch.get("enabled") if rsch else None,
               "keep_all_s": round(num(keep.get("all_for_sec"))) or None, "keep_days": keep.get("days"), "retention_lock": p.get("retention_lock"),
               "last_snapshot_age_s": round(age) if age is not None else None}
        rows.append({k: v for k, v in row.items() if v is not None})
        if en and freq and num(p.get("volume_count")) + num(p.get("host_count")) + num(p.get("host_group_count")) > 0:
            if age is not None and age > 2 * freq / 1000.0:
                stale.append({"name": p.get("name"), "age_h": round(age / 3600, 1), "every_h": round(freq / 3600000, 2)})
            elif age is None and snaps_complete:
                never.append(p.get("name"))
    locked = [p for p in pgs if str(p.get("retention_lock") or "").lower() == "ratcheted"]
    manual = ec.get("manual_eradication")
    out["protection"] = {"groups": rows[:200], "groups_total": len(pgs), "retention_locked": len(locked), "manual_eradication": manual,
                         "snapshots_listed": len(snaps) if extra_raw.get("pg_snapshots") is not None else None}
    out["protection"] = {k: v for k, v in out["protection"].items() if v is not None}
    if pgs or live:
        safemode = bool(locked) or str(manual or "").lower() in ("all-disabled", "partially-disabled")
        out["protection"]["safemode"] = safemode
        if not safemode:
            add("safemode-not-enabled", "warning", "SafeMode is not enabled on any protection group",
                "No protection group has its retention lock set to ratcheted, so snapshots can be eradicated by anyone who holds administrator rights, including a ransomware attacker who has taken them over.",
                {"groups": len(pgs)})
    for s in stale[:50]:
        add("snapshot-overdue", "warning", "Protection group %s has no recent snapshot" % s["name"],
            "The newest snapshot is %.1f hours old; the group is set to take one every %.2f hours." % (s["age_h"], s["every_h"]), s)
    if never:
        add("snapshot-never", "warning", "%d protection group(s) have a snapshot schedule but no snapshot" % len(never), ", ".join(never[:8]), {"groups": never[:30]})

    # volumes in no protection group or snapshot policy (only when groups name volumes)
    if extra_raw.get("pg_members") is not None and extra_raw.get("policy_members") is not None and live:
        if any(num(p.get("host_count")) + num(p.get("host_group_count")) > 0 for p in pgs):
            out["protection"]["volumes_unprotected"] = None
            out["protection"]["unprotected_note"] = "Not worked out: some protection groups protect hosts or host groups, whose volumes the array does not list per group."
        else:
            snap_pols = {p.get("name") for p in _l(extra_raw.get("policies")) if isinstance(p, dict) and any(isinstance(r, dict) and "every" in r for r in _l(p.get("rules")))}
            covered = {_name_of(m.get("member")) for m in _l(extra_raw.get("pg_members")) if isinstance(m, dict)}
            covered |= {_name_of(m.get("member")) for m in _l(extra_raw.get("policy_members")) if isinstance(m, dict) and (not snap_pols or _name_of(m.get("policy")) in snap_pols)}
            miss = [v for v in regular if v.get("name") not in covered]
            out["protection"]["volumes_unprotected"] = len(miss)
            out["protection"]["unprotected_examples"] = [{"name": v.get("name"), "physical_tb": tb(g(v, "space.total_physical"))} for v in sorted(miss, key=lambda v: -num(g(v, "space.total_physical")))[:15]]
            if miss:
                add("volumes-unprotected", "info", "%d volume(s) are in no protection group or snapshot policy" % len(miss),
                    "Largest: " + ", ".join(v.get("name") for v in sorted(miss, key=lambda v: -num(g(v, "space.total_physical")))[:5]) + ". Local snapshots do not cover them.", {"count": len(miss)})

    # hardware
    hw = [h for h in _l(raw.get("hardware")) if isinstance(h, dict)]
    temps = [num(h.get("temperature")) for h in hw if h.get("temperature") is not None]
    drives = [d for d in _l(raw.get("drives")) if isinstance(d, dict)]
    if hw or drives:
        out["hardware"] = {k: v for k, v in {"components": len(hw), "hottest_c": max(temps) if temps else None, "drives": len(drives),
                                             "drive_raw_tb": round(sum(num(d.get("capacity")) for d in drives) / TB, 2) if drives else None,
                                             "drive_types": sorted({str(d.get("type")) for d in drives if d.get("type")}) or None}.items() if v is not None}

    # access settings read from the extras
    tls = [p for p in _l(extra_raw.get("tls_policies")) if isinstance(p, dict)]
    if tls:
        out["tls"] = [{"name": p.get("name"), "enabled": p.get("enabled"), "min_tls_version": p.get("min_tls_version")} for p in tls[:10]]
        old = [p for p in tls if p.get("enabled") and str(p.get("min_tls_version") or "").replace("TLSv", "").replace("tls", "").strip() in ("1.0", "1.1", "1")]
        if old:
            add("tls-minimum-old", "warning", "The management interface still accepts old TLS versions", ", ".join("%s (minimum %s)" % (p.get("name"), p.get("min_tls_version")) for p in old), {})
    pw = [p for p in _l(extra_raw.get("password_policy")) if isinstance(p, dict)]
    if pw:
        p = pw[0]
        out["password_policy"] = {k: p.get(k) for k in ("enabled", "min_password_length", "max_login_attempts", "lockout_duration", "max_password_age", "password_history", "enforce_dictionary_check") if p.get(k) is not None}
    api = _l(extra_raw.get("api_clients"))
    if api:
        out["api_clients"] = {"count": len(api), "enabled": len([a for a in api if isinstance(a, dict) and a.get("enabled") is not False]), "max_role": sorted({str(g(a, "max_role.name") or a.get("max_role") or "") for a in api if isinstance(a, dict)} - {""})}
    mw = _l(extra_raw.get("maintenance"))
    if mw:
        out["maintenance_windows"] = [{"name": m.get("name"), "expires_in_h": round((num(m.get("expires")) - now_ms) / 3600000, 1)} for m in mw if isinstance(m, dict)]
        add("maintenance-window-open", "info", "A maintenance window is open", "Alerts are held while it is open: " + ", ".join(str(m.get("name")) for m in mw if isinstance(m, dict))[:200], {})
    offl = [o for o in _l(extra_raw.get("offloads")) if isinstance(o, dict)]
    if offl:
        out["offloads"] = [{"name": o.get("name"), "protocol": o.get("protocol"), "status": o.get("status")} for o in offl[:20]]
        badoff = [o for o in offl if str(o.get("status") or "").lower() not in ("connected", "ok", "")]
        if badoff:
            add("offload-not-connected", "warning", "An offload target is not connected", ", ".join("%s (%s)" % (o.get("name"), o.get("status")) for o in badoff[:6]), {})


# ── FlashBlade ──────────────────────────────────────────────────────────────────────────────────────
def _fb(raw, arr, sp0, payload, extra_raw, now_ms, out, add):
    fs = [x for x in _l(raw.get("file-systems")) if isinstance(x, dict) and not x.get("destroyed")]
    open_nfs = []
    for x in fs:
        nfs = x.get("nfs") if isinstance(x.get("nfs"), dict) else {}
        rules = str(nfs.get("rules") or "")
        if nfs.get("v3_enabled") is False and nfs.get("v4_1_enabled") is False:
            continue
        for tok in rules.split():
            client, _, opts = tok.partition("(")
            o = [w.strip() for w in opts.rstrip(")").split(",")]
            if client == "*" and "rw" in o:
                open_nfs.append({"name": x.get("name"), "rules": rules[:120]})
                break
    blades = _l(raw.get("blades"))
    out["filesystems"] = {"count": len(fs), "nfs_open_to_all": open_nfs[:50],
                          "without_snapshot_dir": len([x for x in fs if x.get("snapshot_directory_enabled") is False]) or None,
                          "hard_limit": len([x for x in fs if x.get("hard_limit_enabled")]) or None}
    out["filesystems"] = {k: v for k, v in out["filesystems"].items() if v is not None}
    if blades:
        out["hardware"] = {"blades": len(blades), "blade_raw_tb": round(sum(num(b.get("raw_capacity")) for b in blades if isinstance(b, dict)) / TB, 2) or None}
        out["hardware"] = {k: v for k, v in out["hardware"].items() if v is not None}
    _fb_depth(raw, extra_raw, fs, now_ms, out, add)
    if open_nfs:
        add("nfs-open-to-all", "warning", "%d file system(s) let every client write over NFS" % len(open_nfs), ", ".join(x["name"] for x in open_nfs[:8]), {"file_systems": open_nfs[:30]})


def _fb_depth(raw, extra_raw, fs, now_ms, out, add):
    """File-system snapshots and their age, user and group quotas near their limit, object access key age, buckets without versioning."""
    snaps = extra_raw.get("fs_snapshots")
    if snaps is not None and fs:
        live = [s for s in _l(snaps) if isinstance(s, dict) and not s.get("destroyed")]
        newest = {}
        for s in live:
            src = g(s, "source.name") or str(s.get("name") or "").split(".")[0]
            t = num(s.get("created"))
            if src and t > newest.get(src, 0):
                newest[src] = t
        rows = [{"name": x.get("name"), "snapshots": len([1 for s in live if (g(s, "source.name") or str(s.get("name") or "").split(".")[0]) == x.get("name")]),
                 "newest_age_s": round((now_ms - newest[x.get("name")]) / 1000) if x.get("name") in newest else None} for x in fs]
        out["fs_snapshots"] = {"total": len(live), "file_systems": rows[:150]}
        complete = len(_l(snaps)) < 500
        none = [r["name"] for r in rows if r["newest_age_s"] is None]
        if complete and none:
            out["fs_snapshots"]["without_snapshots"] = none[:50]
            add("fs-no-snapshot", "info", "%d file system(s) have no snapshot" % len(none), ", ".join(none[:8]), {"file_systems": none[:30]})
    quotas = []
    for kind, key in (("user", "quotas_users"), ("group", "quotas_groups")):
        for q in _l(extra_raw.get(key)):
            if isinstance(q, dict) and num(q.get("quota")) > 0:
                use = num(q.get("usage")) / num(q.get("quota"))
                who = g(q, "user.name") or g(q, "group.name") or q.get("name")
                quotas.append({"kind": kind, "file_system": g(q, "file_system.name"), "name": who, "used_pct": round(100 * use, 1), "quota_gb": round(num(q.get("quota")) / GB, 1)})
    if extra_raw.get("quotas_users") is not None or extra_raw.get("quotas_groups") is not None:
        near = sorted([q for q in quotas if q["used_pct"] >= 90], key=lambda q: -q["used_pct"])
        out["quotas"] = {"total": len(quotas), "near_limit": near[:40]}
        if near:
            add("quota-near-limit", "info", "%d quota(s) are 90%% used or more" % len(near), ", ".join("%s on %s (%s%%)" % (q["name"], q["file_system"], q["used_pct"]) for q in near[:5]), {"quotas": near[:20]})
    keys = extra_raw.get("access_keys")
    if keys is not None:
        ks = [k for k in _l(keys) if isinstance(k, dict)]
        old = [{"name": k.get("name"), "user": g(k, "user.name"), "age_days": int((now_ms - num(k.get("created"))) / 86400000)} for k in ks if k.get("created") and k.get("enabled") is not False and (now_ms - num(k.get("created"))) > 365 * 86400000]
        out["access_keys"] = {"total": len(ks), "disabled": len([k for k in ks if k.get("enabled") is False]), "older_than_year": sorted(old, key=lambda k: -k["age_days"])[:30]}
        if old:
            add("access-key-old", "info", "%d object access key(s) are older than a year" % len(old), ", ".join("%s (%s d)" % (k["user"] or k["name"], k["age_days"]) for k in old[:5]), {"keys": old[:20]})
    bk = [b for b in _l(raw.get("buckets")) if isinstance(b, dict) and not b.get("destroyed")]
    if bk:
        out["buckets"] = {"total": len(bk), "versioning_off": len([b for b in bk if str(b.get("versioning") or "").lower() in ("none", "")]) or 0}


def _hw_ports(raw, out):
    """Connectors the array reports as hardware (type eth_port, fc_port, sas_port ...), joined by name to its network interfaces. Used to draw the rear panel."""
    hw = [h for h in _l(raw.get("hardware")) if isinstance(h, dict) and str(h.get("type") or "").lower().endswith("_port")]
    if not hw:
        return
    ifs = {}
    for n in _l(raw.get("network-interfaces")):
        if isinstance(n, dict) and n.get("name"):
            eth = n.get("eth") if isinstance(n.get("eth"), dict) else {}
            ifs[str(n["name"]).lower()] = {"address": eth.get("address") or n.get("address"), "services": ", ".join(n.get("services") or []) or None, "mtu": eth.get("mtu"), "enabled": n.get("enabled")}
    rows = []
    for h in hw:
        nm = str(h.get("name") or "")
        kind = str(h.get("type")).lower().replace("_port", "")
        sp = num(h.get("speed"))
        r = {"name": nm, "kind": kind, "status": h.get("status"), "speed_gbps": round(sp / 1e9, 1) if sp else None, "id": h.get("identity") or h.get("serial") or None, "group": nm.rsplit(".", 1)[0] if "." in nm else ""}
        r.update({k: v for k, v in ifs.get(nm.lower(), {}).items() if v is not None})
        rows.append({k: v for k, v in r.items() if v is not None})
    out["hw_ports"] = sorted(rows, key=lambda r: (r.get("group", ""), r["name"]))[:160]


# ── both ────────────────────────────────────────────────────────────────────────────────────────────
def _network(raw, out, add):
    nics = [n for n in _l(raw.get("network-interfaces")) if isinstance(n, dict)]
    if not nics:
        return
    rows = []
    for n in nics:
        eth = n.get("eth") if isinstance(n.get("eth"), dict) else {}
        rows.append({k: v for k, v in {"name": n.get("name"), "type": n.get("interface_type"), "enabled": n.get("enabled"), "services": ", ".join(n.get("services") or []) or None,
                                       "speed_gbps": round(num(n.get("speed") or eth.get("speed")) / 1e9, 1) or None, "mtu": eth.get("mtu"), "address": eth.get("address"), "vlan": eth.get("vlan")}.items() if v is not None})
    out["network"] = {"interfaces": rows[:100], "total": len(nics)}
    off = [r for r in rows if r.get("enabled") is False and r.get("services")]
    if off:
        add("interface-disabled", "info", "%d network interface(s) with a service are disabled" % len(off), ", ".join(r["name"] for r in off[:8]), {"interfaces": off[:20]})
    for svc in ("iscsi", "replication", "nvme-tcp", "nvme-roce"):
        m = sorted({r["mtu"] for r in rows if r.get("mtu") and svc in (r.get("services") or "") and r.get("enabled") is not False})
        if len(m) > 1:
            add("mtu-mismatch", "warning", "Interfaces for %s use different MTU sizes" % svc, "MTU values: %s. A mix of sizes on one service can cause dropped or fragmented traffic." % ", ".join(str(x) for x in m), {"service": svc, "mtu": m})


def _performance(raw, extra_raw, out):
    pf = (raw.get("arrays/performance") or [{}])[0] if isinstance((raw.get("arrays/performance") or [None])[0], dict) else {}
    if pf:
        d = {"read_cache_hit_pct": round(num(pf.get("read_cache_hit_ratio")) * 100, 1) if pf.get("read_cache_hit_ratio") is not None else None,
             "queue_depth": pf.get("queue_depth"), "san_read_us": pf.get("san_usec_per_read_op"), "san_write_us": pf.get("san_usec_per_write_op"),
             "queue_read_us": pf.get("queue_usec_per_read_op"), "queue_write_us": pf.get("queue_usec_per_write_op"),
             "mirrored_write_us": pf.get("usec_per_mirrored_write_op"), "avg_read_kb": round(num(pf.get("bytes_per_read")) / 1024, 1) if pf.get("bytes_per_read") is not None else None,
             "avg_write_kb": round(num(pf.get("bytes_per_write")) / 1024, 1) if pf.get("bytes_per_write") is not None else None}
        d = {k: v for k, v in d.items() if v is not None}
        if d:
            out["performance_detail"] = d
    vp = [v for v in _l(extra_raw.get("vol_perf")) if isinstance(v, dict)]
    if vp:
        def iops(v):
            return num(v.get("reads_per_sec")) + num(v.get("writes_per_sec"))

        def lat(v):
            return max(num(v.get("usec_per_read_op")), num(v.get("usec_per_write_op")))
        busy = sorted([v for v in vp if iops(v) > 0], key=lambda v: -iops(v))[:8]
        slow = sorted([v for v in vp if iops(v) >= 10], key=lambda v: -lat(v))[:8]
        row = lambda v: {"name": v.get("name"), "iops": round(iops(v)), "mbps": round((num(v.get("read_bytes_per_sec")) + num(v.get("write_bytes_per_sec"))) / 1e6, 1),
                         "read_ms": round(num(v.get("usec_per_read_op")) / 1000, 2), "write_ms": round(num(v.get("usec_per_write_op")) / 1000, 2)}
        out["hot_volumes"] = {"busiest": [row(v) for v in busy], "slowest": [row(v) for v in slow], "volumes_read": len(vp)}


def _subscription(extra_raw):
    subs = [s for s in _l(extra_raw.get("subscriptions")) if isinstance(s, dict)]
    assets = [a for a in _l(extra_raw.get("subscription_assets")) if isinstance(a, dict)]
    if not subs and not assets:
        return None
    return {"services": sorted({str(g(s, "service.name") or s.get("service") or s.get("name") or "") for s in subs} - {""}), "subscriptions": len(subs), "assets": len(assets)}
