"""Collect one NetApp ONTAP cluster through its REST API and reduce it to the facts AutoTAM uses beside what Active IQ reports.

What Active IQ lacks and this reads: the configuration of each SVM (CIFS and NFS security settings, audit), encryption and anti-ransomware state per volume,
SnapMirror relationships (destination, lag, health), volume-level space, certificates, multi-admin verification, key managers, current EMS alerts, performance,
and settings that Active IQ cannot see (RAID scrub options, LIF and port state). It supplements Active IQ, it does not replace it.

Read-only (GET only), fail-soft per endpoint (an older ONTAP, or a role without access, is recorded and the rest is still collected), and every field is read
defensively. The account needs only a read-only REST role; see docs/DIRECT_COLLECTION.md for the role to create.
"""
import time
from datetime import datetime, timezone

import direct_rest as dr
import direct_ontap_inventory as inv
import pure_client as pc
from direct_pure import g, num, first   # same small helpers

TB = float(1024 ** 4)
GB = float(1024 ** 3)

# (key, path, params). A path missing on an older ONTAP, or refused by the role, is recorded in endpoint_errors.
ENDPOINTS = [
    ("cluster", "/api/cluster", {"fields": "name,uuid,version,location,contact,management_interfaces,dns_domains,name_servers,timezone,san_optimized,disaggregated"}),
    ("nodes", "/api/cluster/nodes", {"fields": "name,uuid,model,serial_number,version,state,uptime,ha,location,membership,system_id,controller,service_processor,date"}),
    ("peers", "/api/cluster/peers", {"fields": "name,status,remote,encryption"}),
    ("licenses", "/api/cluster/licensing/licenses", {"fields": "name,state,scope,licenses"}),
    ("ntp", "/api/cluster/ntp/servers", {"fields": "server,version,authentication_enabled"}),
    ("metrocluster", "/api/cluster/metrocluster", {"fields": "configuration_type,encryption_enabled,"
                                                             "local.cluster.name,local.cluster.uuid,local.configuration_state,local.mode,local.automatic_uso_failure_domain,local.partner_cluster_reachable,local.periodic_check_enabled,"
                                                             "remote.cluster.name,remote.cluster.uuid,remote.configuration_state,remote.mode,remote.automatic_uso_failure_domain,remote.periodic_check_enabled"}),
    # The ONTAP REST field names and the component list (aggregate, cluster, config-replication, connection, interface, node, volume) are confirmed
    # against docs.netapp.com/us-en/ontap-restapi/get-cluster-metrocluster-diagnostics.html (9.8+); only state/summary is read, not the heavier
    # per-component .details arrays. Returns the result of the last completed "metrocluster check run", i.e. ONTAP's own live health check.
    ("mcc_diagnostics", "/api/cluster/metrocluster/diagnostics", {"fields": "aggregate.state,aggregate.summary,cluster.state,cluster.summary,"
                                                                            "config-replication.state,config-replication.summary,connection.state,connection.summary,"
                                                                            "interface.state,interface.summary,node.state,node.summary,volume.state,volume.summary"}),
    # MetroCluster-over-IP only (docs.netapp.com/us-en/ontap-restapi/get-cluster-metrocluster-dr-groups.html); empty/error on MetroCluster FC, fail-soft.
    ("mcc_dr_groups", "/api/cluster/metrocluster/dr-groups", {"fields": "id,partner_cluster.name,partner_cluster.uuid,dr_pairs.node.name,dr_pairs.node.uuid,dr_pairs.partner.name,dr_pairs.partner.uuid"}),
    ("mediators", "/api/cluster/mediators", {"fields": "ip_address,port,peer_cluster,reachable"}),
    ("aggregates", "/api/storage/aggregates", {"fields": "name,state,node,home_node,space,space.cloud_storage.used,data_encryption,block_storage.primary.disk_type,block_storage.mirror.enabled,block_storage.mirror.state"}),
    ("volumes", "/api/storage/volumes", {"fields": "name,state,type,style,svm,space,nas.path,encryption.enabled,anti_ransomware.state,snaplock.type,tiering.policy,snapshot_policy.name,"
                                                    "snapmirror.is_protected,efficiency.compression,efficiency.dedupe,efficiency.state,aggregates.name,qos.policy.name,files"}),
    ("disks", "/api/storage/disks", {"fields": "name,state,container_type,model,firmware_version,type,node.name,usable_size,rpm,stats.power_on_hours,paths,shelf.uid"}),
    ("svms", "/api/svm/svms", {"fields": "name,uuid,state,subtype,language,nfs.enabled,cifs.enabled,iscsi.enabled,fcp.enabled,nvme.enabled,s3.enabled"}),
    ("cifs", "/api/protocols/cifs/services", {"fields": "svm.name,name,enabled,security,options"}),
    ("nfs", "/api/protocols/nfs/services", {"fields": "svm.name,enabled,protocol,transport,security"}),
    ("audit", "/api/protocols/audit", {"fields": "svm.name,enabled,log.format,log.retention,log.rotation"}),
    ("igroups", "/api/protocols/san/igroups", {"fields": "name,svm.name,os_type,protocol,initiators"}),
    ("certificates", "/api/security/certificates", {"fields": "name,type,svm.name,common_name,expiry_time,scope"}),
    ("key_managers", "/api/security/key-managers", {"fields": "svm.name,external,onboard,volume_encryption"}),
    ("mav", "/api/security/multi-admin-verify", {}),
    ("accounts", "/api/security/accounts", {"fields": "name,owner.name,role.name,locked,applications,scope"}),
    ("snapmirror", "/api/snapmirror/relationships", {"fields": "uuid,source,destination,state,healthy,lag_time,policy,unhealthy_reason,transfer"}),
    ("autosupport", "/api/support/autosupport", {"fields": "enabled,transport,is_minimal,from,to"}),
    ("ems", "/api/support/ems/events", {"fields": "node.name,index,message,log_message,time", "message.severity": "emergency|alert|error", "order_by": "time desc", "max_records": "100"}),
    ("interfaces", "/api/network/ip/interfaces", {"fields": "name,svm.name,state,ip.address,location,service_policy.name,services,enabled"}),
    ("ports", "/api/network/ethernet/ports", {"fields": "name,node.name,state,type,speed,mtu,mac_address,enabled,broadcast_domain.name,ipspace.name,lag.member_ports"}),
    ("metrics", "/api/cluster/metrics", {"interval": "1h", "fields": "iops,throughput,latency,timestamp,status"}),
    ("raid_options", "/api/private/cli/storage/raid-options", {"fields": "name,value,node"}),
    # Read apart from the endpoints above so a release that lacks one of these properties costs only its own part (docs.netapp.com/us-en/ontap-restapi):
    # FC logical interfaces, FabricPool object stores per aggregate (cloud_storage.stores), and per-node hardware state (storage_configuration 9.9+, hw_assist 9.11+, nvram 9.9+).
    ("fc_interfaces", "/api/network/fc/interfaces", {"fields": "name,svm.name,wwpn,wwnn,data_protocol,enabled,state,location"}),
    ("aggr_cloud", "/api/storage/aggregates", {"fields": "name,cloud_storage.stores"}),
    # Storage efficiency per aggregate, with and without snapshot savings, and the space deduplication and compaction saved (docs.netapp.com/us-en/ontap-restapi/get-storage-aggregates.html)
    ("aggr_eff", "/api/storage/aggregates", {"fields": "name,node.name,space.efficiency.ratio,space.efficiency.logical_used,space.efficiency.savings,space.efficiency_without_snapshots.ratio,"
                                                       "space.efficiency_without_snapshots.logical_used,space.block_storage.physical_used,space.block_storage.volume_deduplication_space_saved,"
                                                       "space.block_storage.data_compaction_space_saved"}),
    ("node_hw", "/api/cluster/nodes", {"fields": "name,storage_configuration,hw_assist,nvram,is_spares_low,system_machine_type,controller.failed_fan,controller.failed_power_supply,controller.over_temperature"}),
]


def _drop_named(params, detail):
    """An ONTAP release that lacks a property answers 400 and names it. Returns params without the fields the message names (and the names), or (None, []) when it names none."""
    fields = [f for f in str((params or {}).get("fields") or "").split(",") if f]
    text = str(detail or "")
    bad = [f for f in fields if f and (f in text or f.split(".")[0] in text.replace('"', ' ').split())]
    if not bad:
        return None, []
    keep = [f for f in fields if f not in bad]
    if not keep:
        return None, []
    return dict(params, fields=",".join(keep)), bad


def _read_adaptive(read, path, params, tries=4):
    """read(path, params) -> (data, error). A 400 that names unknown fields is retried without them (a release older than the field), so one property
    missing on an old ONTAP costs that property only, not the endpoint. Returns (data, error, dropped fields)."""
    dropped = []
    data, err = read(path, params)
    while err and err.get("kind") == pc.K_BAD and tries > 0:
        tries -= 1
        p2, bad = _drop_named(params, err.get("detail"))
        if not p2:
            break
        dropped += bad
        params = p2
        data, err = read(path, params)
    return data, err, dropped


def collect(source, credential, connect_timeout=8, read_timeout=45, deadline=300, retries=2, scheme="https", sleep=time.sleep, endpoints=None, max_volume_pages=40):
    started = time.time()
    out = {"ok": False, "partial": False, "error": None, "payload": None, "api_version": "", "seen_fingerprint": "", "duration_ms": 0, "kind": "ontap"}
    cred = credential or {}
    if not cred.get("username") or not cred.get("password"):
        out["error"] = {"kind": "auth", "message": "no credential with a user name and password is set for this source", "detail": "", "status": None, "path": ""}
        return out
    c = dr.BasicRest(source["host"], cred["username"], cred["password"], port=source.get("port") or 443, tls=source.get("tls") or "verify", ca_file=source.get("ca_file") or None,
                     pin=source.get("pin") or None, connect_timeout=connect_timeout, read_timeout=read_timeout, deadline=deadline, retries=retries, scheme=scheme, sleep=sleep)
    try:
        cl = c.connect("/api/cluster", {"fields": "name,uuid,version"}, kind="ontap")
        if not isinstance(cl, dict) or "version" not in cl:
            raise pc.PureError(pc.K_UNKNOWN_ARRAY, "no ONTAP cluster in the answer", path="/api/cluster")
    except pc.PureError as e:
        out["error"] = e.as_dict()
        if e.kind in (pc.K_FORBIDDEN, pc.K_BAD, pc.K_NOT_FOUND, pc.K_UNKNOWN_ARRAY, pc.K_AUTH):   # an SVM management address answers for its own SVM only
            try:
                svms = c.jget("/api/svm/svms", {"fields": "name,subtype", "max_records": "5"})
                recs = svms.get("records") if isinstance(svms, dict) else None
                if recs and not any(r.get("subtype") == "admin" for r in recs if isinstance(r, dict)):
                    out["error"] = {"kind": "svm-scope", "message": "this is an SVM management address (SVM " + str(recs[0].get("name")) + ")", "detail": "use the cluster management address or a node management address", "status": e.status, "path": "/api/cluster"}
            except pc.PureError:
                pass
        out["seen_fingerprint"] = c.seen_fingerprint or ""
        out["duration_ms"] = int((time.time() - started) * 1000)
        c.close()
        return out
    out["seen_fingerprint"] = c.seen_fingerprint or ""
    out["api_version"] = str(g(cl, "version.full") or "")
    raw, errs = {"cluster": cl}, {}
    for key, path, params in (endpoints and [e for e in ENDPOINTS if e[0] in endpoints] or ENDPOINTS):
        if key == "cluster":
            data, err, dropped = _read_adaptive(c.try_jget, path, params)
            if err:   # the cluster answered the first read, so a failing extended read must not fail the system: keep what that read gave
                data, err = cl, None
        elif key in ("metrocluster", "mcc_diagnostics", "mav", "autosupport"):
            data, err, dropped = _read_adaptive(lambda pa, pr: c.try_jget(pa, pr, default={}), path, params)
        else:
            mp = max_volume_pages if key == "volumes" else 20
            if key in ("volumes", "snapmirror", "disks") and "max_records" not in params:
                params = dict(params, max_records="250")   # heavy field lists: smaller pages, so one page answers inside the read time limit
            data, err, dropped = _read_adaptive(lambda pa, pr: c.try_records(pa, pr, max_pages=mp), path, params)
        if dropped:
            errs.setdefault("_fields_not_in_release", {"kind": "info", "detail": ""})["detail"] += key + ": " + ", ".join(dropped) + "; "
        raw[key] = data
        if err:
            errs[key] = err
    extra_raw, extra_missing = {}, []
    if endpoints is None and "cluster" not in errs:   # optional extras: upgrade history, shelves, switches, export policies, SSH, AutoSupport delivery
        try:
            import direct_extra as dx
            extra_raw, extra_missing = dx.collect_ontap(c)
        except Exception:
            extra_raw = {}
    c.close()
    if "cluster" in errs:
        out["error"] = errs["cluster"]
        out["duration_ms"] = int((time.time() - started) * 1000)
        return out
    payload = normalise(raw)
    if extra_raw:
        try:
            import direct_extra as dx
            ex, more = dx.normalise_ontap(extra_raw)
            if ex:
                payload["extra"] = ex
            payload["findings"] = payload["findings"] + more
            payload["extra_missing"] = extra_missing
        except Exception:
            pass
    try:   # cabling findings: NetApp's documented SAS cabling rules judged across each HA pair (the dark-site counterpart of Active IQ's cabling risks)
        import direct_cabling as dcab
        cab = ((payload.get("extra") or {}).get("cabling") or {}).get("byNode") or {}
        payload["findings"] = payload["findings"] + dcab.findings(cab, payload.get("nodes") or [])
    except Exception:
        pass
    try:
        import direct_ontap_analysis as oa
        an, an_findings = oa.analyse({k: (None if k in errs else v) for k, v in raw.items()}, extra_raw)
        if an:
            payload["analysis"] = an
        payload["findings"] = payload["findings"] + an_findings
    except Exception:
        pass
    payload["endpoint_errors"] = {k: {"kind": v["kind"], "detail": v["detail"]} for k, v in errs.items()}
    out.update(ok=True, partial=bool(errs), payload=payload, duration_ms=int((time.time() - started) * 1000))
    return out


def _days_to(ts, now):
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return int((t - now).total_seconds() // 86400)
    except (TypeError, ValueError):
        return None


def _drive_detail(disks):
    """Same shape as the harvest's driveDetail (server._drive_detail_summary): one record per shelf, keyed here by the shelf uid each disk reports (`uid`; the adapter swaps it for the shelf
    serial and adds `internal` from the shelf list). A drive's role is its container type (aggregate, spare, shared, broken...): ONTAP REST has no separate drive mode. None when no drive was read."""
    by = {}
    for d in (disks or []):
        if isinstance(d, dict):
            by.setdefault(str((d.get("shelf") or {}).get("uid") or ""), []).append(d)
    out = []
    for uid, ds in sorted(by.items()):
        hrs = [x["stats"]["power_on_hours"] for x in ds if isinstance(x.get("stats"), dict) and isinstance(x["stats"].get("power_on_hours"), (int, float))]
        def count(key, upper=False):
            c = {}
            for x in ds:
                v = key(x)
                if v:
                    v = str(v).upper() if upper else str(v)
                    c[v] = c.get(v, 0) + 1
            return dict(sorted(c.items(), key=lambda kv: -kv[1]))
        out.append({"uid": uid or None, "drives": len(ds), "modes": count(_role, True), "firmware": count(lambda x: x.get("firmware_version")), "models": count(lambda x: x.get("model")),
                    "noSecondPath": sum(1 for x in ds if isinstance(x.get("paths"), list) and len(x["paths"]) < 2), "hoursN": len(hrs), "hoursSum": sum(hrs), "maxHours": max(hrs) if hrs else None,
                    "over5": sum(1 for h in hrs if h / 8766.0 > 5)})
    return {"shelves": out} if out else None


def _role(d):
    return d.get("container_type")


def normalise(raw, now=None):
    now = now or datetime.now(timezone.utc)
    cl = raw.get("cluster") or {}
    nodes = raw.get("nodes") or []
    ident = {"vendor": "NetApp", "product": "ONTAP", "name": cl.get("name") or "", "uuid": cl.get("uuid") or "", "os_version": g(cl, "version.full") or "", "location": cl.get("location") or "",
             "nodes": len(nodes), "models": sorted({n.get("model") for n in nodes if n.get("model")}), "serials": [n.get("serial_number") for n in nodes if n.get("serial_number")],
             "kind": "ontap", "timezone": g(cl, "timezone.name"), "san_optimized": cl.get("san_optimized"), "disaggregated": cl.get("disaggregated"),
             "mgmt_addresses": [a for a in (g(m, "ip.address") for m in (cl.get("management_interfaces") or []) if isinstance(m, dict)) if a]}
    node_rows = [{"name": n.get("name"), "model": n.get("model"), "serial": n.get("serial_number"), "state": n.get("state"), "version": g(n, "version.full"), "uptime_days": round(num(n.get("uptime")) / 86400, 1) if n.get("uptime") is not None else None,
                  "ha_enabled": g(n, "ha.enabled"), "takeover_possible": g(n, "ha.takeover.possible"), "giveback_state": g(n, "ha.giveback.state"), "partners": [p.get("name") for p in (g(n, "ha.partners") or [])],
                  # Service processor / BMC: firmware and state are readable only from the cluster itself (Active IQ lists the firmware, not the live state)
                  "sp_firmware": g(n, "service_processor.firmware_version"), "sp_state": g(n, "service_processor.state"), "sp_ip": g(n, "service_processor.ipv4_interface.address"),
                  "sp_link": g(n, "service_processor.link_status"), "sp_type": g(n, "service_processor.type"), "sp_auto_update": g(n, "service_processor.autoupdate_enabled"),
                  "sp_primary": g(n, "service_processor.primary.version"), "sp_backup": g(n, "service_processor.backup.version"), "sp_backup_current": g(n, "service_processor.backup.is_current"),
                  "sp_last_update": g(n, "service_processor.last_update_state"), "sp_configured": g(n, "service_processor.is_ip_configured"),
                  # Controller firmware the cluster itself reports (there is no BIOS field in the REST API): CPU firmware release and Flash Cache module firmware
                  "cpu_firmware": g(n, "controller.cpu.firmware_release"), "board": g(n, "controller.board"),
                  "flash_cache": [{"model": fc.get("model"), "firmware": fc.get("firmware_version"), "state": fc.get("state")} for fc in (g(n, "controller.flash_cache") or []) if isinstance(fc, dict)]} for n in nodes]

    aggs = raw.get("aggregates") or []
    agg_rows, size_t, used_t = [], 0.0, 0.0
    for a in aggs:
        bs = g(a, "space.block_storage") or {}
        sz, us = num(bs.get("size")), num(bs.get("used"))
        size_t, used_t = size_t + sz, used_t + us
        agg_rows.append({"name": a.get("name"), "state": a.get("state"), "node": g(a, "node.name"), "size_tb": round(sz / TB, 2), "used_tb": round(us / TB, 2), "used_pct": round(100 * us / sz, 1) if sz else None,
                         "cloud_used_tb": round(num(g(a, "space.cloud_storage.used")) / TB, 2),   # FabricPool data on the capacity tier (space.cloud_storage.used); the used figure above is local only
                         "full_threshold": bs.get("full_threshold_percent"), "efficiency_ratio": g(a, "space.efficiency.ratio"), "encrypted": g(a, "data_encryption.software_encryption_enabled"),
                         # block_storage.mirror.enabled/.state (confirmed on docs.netapp.com/us-en/ontap-restapi/get-storage-aggregates.html) is the real,
                         # authoritative signal for a SyncMirror/MetroCluster-mirrored aggregate -- Active IQ has no equivalent field anywhere.
                         "mirrored": g(a, "block_storage.mirror.enabled"), "mirror_state": g(a, "block_storage.mirror.state")})
    vols = [v for v in (raw.get("volumes") or []) if g(v, "type") != "dp" or True]
    data_vols = [v for v in vols if str(v.get("style", "")).startswith("flex") and not str(g(v, "name") or "").startswith("MDV_") and v.get("name") != "vol0" and str(v.get("type")) in ("rw", "dp", "ls", "None", "")]
    states = {}
    for v in vols:
        states[str(v.get("state"))] = states.get(str(v.get("state")), 0) + 1
    arp = {}
    for v in data_vols:
        s = str(g(v, "anti_ransomware.state") or "unknown")
        arp[s] = arp.get(s, 0) + 1
    enc = sum(1 for v in data_vols if g(v, "encryption.enabled"))
    top = sorted(data_vols, key=lambda v: -num(g(v, "space.used")))[:10]
    snap_none = [v for v in data_vols if str(v.get("type")) == "rw" and str(g(v, "snapshot_policy.name") or "").lower() in ("none", "")][:50]
    vol_inv = {"total": len(vols), "data_volumes": len(data_vols), "by_state": states, "offline": [{"name": v.get("name"), "svm": g(v, "svm.name")} for v in vols if str(v.get("state")) == "offline"][:50],
               # every data volume name with its SVM and type (dp = a SnapMirror destination), kept so the architecture view can read functions and links from them; compact rows, capped
               "names": [[v.get("name"), g(v, "svm.name"), str(v.get("type") or ""), round(num(g(v, "space.size")) / GB, 1), round(num(g(v, "space.used")) / GB, 1)] for v in data_vols][:4000],
               "anti_ransomware": arp, "encrypted": enc, "largest": [{"name": v.get("name"), "svm": g(v, "svm.name"), "used_gb": round(num(g(v, "space.used")) / GB, 1), "size_gb": round(num(g(v, "space.size")) / GB, 1),
                                                                      "used_pct": round(100 * num(g(v, "space.used")) / num(g(v, "space.size")), 1) if num(g(v, "space.size")) else None} for v in top],
               "no_snapshot_policy": [{"name": v.get("name"), "svm": g(v, "svm.name")} for v in snap_none],
               "full": [{"name": v.get("name"), "svm": g(v, "svm.name"), "used_pct": round(100 * num(g(v, "space.used")) / num(g(v, "space.size")), 1)} for v in data_vols
                        if num(g(v, "space.size")) and num(g(v, "space.used")) / num(g(v, "space.size")) >= 0.9][:50]}
    cap = {"aggregates": agg_rows, "cloud_tier_tb": round(sum(r["cloud_used_tb"] for r in agg_rows), 2), "size_tb": round(size_t / TB, 2), "used_tb": round(used_t / TB, 2), "used_pct": round(100 * used_t / size_t, 1) if size_t else None,
           "sync_mirrored_aggregates": [a["name"] for a in agg_rows if a.get("mirrored")]}

    svm_rows = []
    cifs = {g(c, "svm.name"): c for c in (raw.get("cifs") or [])}
    nfs = {g(n, "svm.name"): n for n in (raw.get("nfs") or [])}
    audit = {g(a, "svm.name"): a for a in (raw.get("audit") or [])}
    for s in raw.get("svms") or []:
        n_ = s.get("name")
        c_, f_ = cifs.get(n_), nfs.get(n_)
        svm_rows.append({"name": n_, "state": s.get("state"), "subtype": s.get("subtype"),
                         "protocols": [p for p in ("nfs", "cifs", "iscsi", "fcp", "nvme", "s3") if g(s, p + ".enabled")],
                         "cifs": {"enabled": g(c_, "enabled"), "smb_signing": g(c_, "security.smb_signing"), "smb_encryption": g(c_, "security.smb_encryption"), "kdc_encryption": g(c_, "security.kdc_encryption"),
                                  "restrict_anonymous": g(c_, "security.restrict_anonymous"), "lm_compatibility_level": g(c_, "security.lm_compatibility_level"), "use_ldaps": g(c_, "security.use_ldaps"),
                                  "smb1": g(c_, "options.smb1_enabled"), "aes_netlogon": g(c_, "security.aes_netlogon_enabled")} if c_ else None,
                         "nfs": {"enabled": g(f_, "enabled"), "v3": g(f_, "protocol.v3_enabled"), "v40": g(f_, "protocol.v40_enabled"), "v41": g(f_, "protocol.v41_enabled"), "udp": g(f_, "transport.udp_enabled")} if f_ else None,
                         "audit_enabled": g(audit.get(n_), "enabled")})

    sm = raw.get("snapmirror") or []
    sm_rows, now_s = [], now.timestamp()
    for r in sm:
        lag = dr.iso_duration_seconds(r.get("lag_time"))
        sm_rows.append({"source": g(r, "source.path"), "destination": g(r, "destination.path"), "source_cluster": g(r, "source.cluster.name"), "destination_cluster": g(r, "destination.cluster.name"), "policy": g(r, "policy.name"), "policy_type": g(r, "policy.type"), "state": r.get("state"), "healthy": r.get("healthy"),
                        "lag_hours": round(lag / 3600, 1) if lag is not None else None, "reason": [u.get("message") for u in (r.get("unhealthy_reason") or []) if isinstance(u, dict)][:2]})
    # Real MetroCluster status, straight from the cluster's own /api/cluster/metrocluster -- local/remote cluster name, configuration
    # state, operating mode, the real automatic-switchover (AUSO) setting and whether the partner cluster is reachable. Field names
    # confirmed against docs.netapp.com/us-en/ontap-restapi/get-cluster-metrocluster.html; empty ({}) when MetroCluster isn't configured.
    mcc_raw = raw.get("metrocluster") if isinstance(raw.get("metrocluster"), dict) else {}
    loc, rem = (mcc_raw.get("local") or {}), (mcc_raw.get("remote") or {})
    mcc = None
    if mcc_raw and (loc or rem or mcc_raw.get("configuration_type")):
        mcc = {"configuration_type": mcc_raw.get("configuration_type"), "encryption_enabled": mcc_raw.get("encryption_enabled"),
               "local_cluster": g(loc, "cluster.name"), "local_state": loc.get("configuration_state"), "local_mode": loc.get("mode"),
               "automatic_switchover": loc.get("automatic_uso_failure_domain"), "partner_reachable": loc.get("partner_cluster_reachable"),
               "periodic_check_enabled": loc.get("periodic_check_enabled"),
               "remote_cluster": g(rem, "cluster.name"), "remote_state": rem.get("configuration_state"), "remote_mode": rem.get("mode")}
    # The result of ONTAP's own last "metrocluster check run" (/api/cluster/metrocluster/diagnostics): a real per-component health
    # verdict (aggregate, cluster, config-replication, connection, interface, node, volume), not inferred from Active IQ risk text.
    diag_raw = raw.get("mcc_diagnostics") if isinstance(raw.get("mcc_diagnostics"), dict) else {}
    diagnostics = {}
    for comp in ("aggregate", "cluster", "config-replication", "connection", "interface", "node", "volume"):
        c_ = diag_raw.get(comp)
        if isinstance(c_, dict) and c_.get("state") is not None:
            diagnostics[comp] = {"state": c_.get("state"), "summary": g(c_, "summary.message"), "timestamp": c_.get("timestamp")}
    # MetroCluster-over-IP DR groups (node <-> partner node pairing); empty on MetroCluster FC, which has no dr-groups endpoint.
    dr_groups = [{"id": d.get("id"), "partner_cluster": g(d, "partner_cluster.name"),
                  "pairs": [{"node": g(p, "node.name"), "partner": g(p, "partner.name")} for p in (d.get("dr_pairs") or [])]}
                 for d in (raw.get("mcc_dr_groups") or []) if isinstance(d, dict)]
    prot = {"relationships": sm_rows, "unhealthy": [r for r in sm_rows if r["healthy"] is False], "lagging": [r for r in sm_rows if (r["lag_hours"] or 0) > 24],
            "peers": [{"name": p.get("name"), "status": g(p, "status.state"), "encryption": g(p, "encryption.state")} for p in (raw.get("peers") or [])],
            "mediators": [{"ip": m.get("ip_address"), "reachable": m.get("reachable")} for m in (raw.get("mediators") or [])],
            "metrocluster": mcc, "mcc_diagnostics": diagnostics, "dr_groups": dr_groups,
            # Real SyncMirror signal (see block_storage.mirror.enabled on the aggregates above). Active IQ has no equivalent field at
            # all for classic SyncMirror, so this is confirmed real only when direct collection ran -- callers must treat it as
            # "not reported" rather than "false" wherever this payload did not come from a direct read.
            "sync_mirror": bool(cap.get("sync_mirrored_aggregates"))}

    certs = [{"name": c_.get("name"), "type": c_.get("type"), "svm": g(c_, "svm.name"), "days_left": _days_to(c_.get("expiry_time"), now)} for c_ in (raw.get("certificates") or [])]
    mav = raw.get("mav") if isinstance(raw.get("mav"), dict) else {}
    km = raw.get("key_managers") or []
    accounts = raw.get("accounts") or []
    sec = {"certificates": certs, "mav_enabled": mav.get("enabled"), "key_managers": len(km), "onboard_key_manager": any(g(k, "onboard.enabled") for k in km) if km else None,
           "external_key_manager": any(g(k, "external.servers") for k in km) if km else None,
           "accounts": len(accounts), "locked_accounts": [a.get("name") for a in accounts if a.get("locked")][:30],
           "accounts_without_mfa_hint": None}

    ems = [{"severity": g(e, "message.severity") or e.get("severity"), "name": g(e, "message.name"), "node": g(e, "node.name"), "time": e.get("time"), "text": str(e.get("log_message") or "")[:200]} for e in (raw.get("ems") or [])]
    asup = raw.get("autosupport") if isinstance(raw.get("autosupport"), dict) else {}
    disks = raw.get("disks") or []
    d_states = {}
    for d in disks:
        d_states[str(d.get("state"))] = d_states.get(str(d.get("state")), 0) + 1
    ports_down = [{"node": g(p, "node.name"), "name": p.get("name"), "type": p.get("type")} for p in (raw.get("ports") or []) if str(p.get("state")) == "down" and p.get("enabled", True)]
    lifs = raw.get("interfaces") or []
    lif_not_home = [{"name": l.get("name"), "svm": g(l, "svm.name")} for l in lifs if g(l, "location.is_home") is False]
    lif_down = [{"name": l.get("name"), "svm": g(l, "svm.name")} for l in lifs if str(l.get("state")) == "down" and l.get("enabled", True)]
    drive_detail = _drive_detail(disks)
    ro = {}
    for r in raw.get("raid_options") or []:
        ro.setdefault(str(r.get("name")), []).append({"node": r.get("node"), "value": r.get("value")})
    ntp_n = len(raw.get("ntp") or []) if "ntp" in raw and "ntp" not in (raw.get("_errors") or {}) else None
    health = {"nodes_not_healthy": [n["name"] for n in node_rows if str(n.get("state")) not in ("up", "None") and n.get("state")], "takeover_not_possible": [n["name"] for n in node_rows if n.get("takeover_possible") is False],
              "disk_states": d_states, "drive_detail": drive_detail, "disks_failed": [d.get("name") for d in disks if str(d.get("state")) in ("broken", "failed")][:50], "ems_events": ems[:100],
              "autosupport_enabled": asup.get("enabled"), "autosupport_transport": asup.get("transport"), "ports_down": ports_down[:50], "lifs_not_home": lif_not_home[:50], "lifs_down": lif_down[:50],
              "ntp_servers": ntp_n, "ntp_known": "ntp" in raw and bool(raw.get("ntp")), "raid_options": ro}
    mt = (raw.get("metrics") or [])
    last = mt[0] if mt else {}
    perf = {"iops_total": g(last, "iops.total"), "throughput_mbps": round(num(g(last, "throughput.total")) / 1e6, 1) if g(last, "throughput.total") is not None else None,
            "latency_ms": round(num(g(last, "latency.total")) / 1000, 2) if g(last, "latency.total") is not None else None}

    try:
        inventory = inv.inventory(raw, ident, agg_rows)
    except Exception:
        inventory = None
    findings = derive_findings(ident, node_rows, cap, vol_inv, svm_rows, prot, sec, health)
    summary = {"used_tb": cap["used_tb"], "capacity_tb": cap["size_tb"], "used_pct": cap["used_pct"], "volumes": vol_inv["data_volumes"], "snapmirror_unhealthy": len(prot["unhealthy"]),
               "ems_critical": sum(1 for e in ems if str(e["severity"]).lower() in ("emergency", "alert")), "arp_enabled": arp.get("enabled", 0), "iops": perf["iops_total"], "latency_ms": perf["latency_ms"]}
    return {"identity": ident, "nodes": node_rows, "capacity": cap, "volumes": vol_inv, "svms": svm_rows, "protection": prot, "security": sec, "health": health, "performance": perf,
            "findings": findings, "summary": summary, "inventory": inventory, "collected": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def derive_findings(ident, nodes, cap, vols, svms, prot, sec, health):
    """What follows directly from the settings read from the cluster. Each carries the evidence and the command that shows it, so a ticket can quote it."""
    f = []

    def add(fid, sev, title, detail, cmd="", evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "command": cmd, "evidence": evidence or {}})
    if health["takeover_not_possible"]:
        add("takeover-not-possible", "high", "Takeover is not possible on a node", ", ".join(health["takeover_not_possible"]), "storage failover show", {"nodes": health["takeover_not_possible"]})
    if health["nodes_not_healthy"]:
        add("node-state", "high", "A node is not up", ", ".join(health["nodes_not_healthy"]), "cluster show", {"nodes": health["nodes_not_healthy"]})
    # Service processor / BMC: state that only the cluster itself reports
    sp_down = [n_["name"] for n_ in nodes if str(n_.get("sp_state") or "").lower() in ("offline", "sp-daemon-offline", "degraded")]   # status values per "system service-processor show"; rebooting and updating are transient
    if sp_down:
        add("sp-not-online", "high", "A service processor is not online", ", ".join(str(x) for x in sp_down), "system service-processor show", {"nodes": sp_down})
    sp_unc = [n_["name"] for n_ in nodes if n_.get("sp_configured") is False]
    if sp_unc:
        add("sp-not-configured", "medium", "A service processor has no IP address configured", ", ".join(str(x) for x in sp_unc), "system service-processor network show", {"nodes": sp_unc})
    sp_upd = [n_["name"] for n_ in nodes if n_.get("sp_last_update") and str(n_["sp_last_update"]).lower() in ("failed", "failure")]
    if sp_upd:
        add("sp-update-failed", "medium", "The last service processor firmware update failed", ", ".join(str(x) for x in sp_upd), "system service-processor image update-progress show", {"nodes": sp_upd})
    sp_ver = {str(n_.get("sp_firmware")) for n_ in nodes if n_.get("sp_firmware")}
    if len(sp_ver) > 1:
        add("sp-versions-differ", "info", "Nodes of the cluster run different service processor firmware", ", ".join(sorted(sp_ver)), "system service-processor show", {"versions": sorted(sp_ver)})
    if vols["offline"]:
        add("volumes-offline", "medium", f"{len(vols['offline'])} volume(s) offline", ", ".join(f"{v['svm']}:{v['name']}" for v in vols["offline"][:8]), "volume show -state offline", {"volumes": vols["offline"][:30]})
    if vols["full"]:
        add("volumes-90", "medium", f"{len(vols['full'])} volume(s) above 90% full", ", ".join(f"{v['svm']}:{v['name']} ({v['used_pct']}%)" for v in vols["full"][:8]), "volume show -percent-used >90", {"volumes": vols["full"][:30]})
    for a in cap["aggregates"]:
        if a["used_pct"] is not None and a["used_pct"] >= 90:
            add("aggregate-90", "high", "An aggregate is above 90% full", f"{a['name']}: {a['used_pct']}%", "storage aggregate show -fields percent-used", a)
    arp = vols["anti_ransomware"]
    if vols["data_volumes"] and not arp.get("enabled") and not arp.get("dry_run"):
        add("arp-none", "medium", "Anti-ransomware protection is not enabled on any data volume", f"{vols['data_volumes']} data volumes", "security anti-ransomware volume show", arp)
    elif arp.get("disabled"):
        add("arp-partial", "info", f"Anti-ransomware protection is off on {arp['disabled']} data volume(s)", "", "security anti-ransomware volume show", arp)
    for s in svms:
        c_ = s.get("cifs")
        if c_ and c_.get("enabled"):
            if c_.get("smb_signing") is False:
                add("cifs-signing-off", "medium", "SMB signing is not required", s["name"], f"vserver cifs security show -vserver {s['name']} -fields is-signing-required", s)
            if c_.get("smb1"):
                add("cifs-smb1", "high", "SMB1 is enabled", s["name"], f"vserver cifs options show -vserver {s['name']} -fields smb1-enabled", s)
            if str(c_.get("restrict_anonymous")) == "no_restriction":
                add("cifs-anonymous", "medium", "Anonymous access to shares is not restricted", s["name"], f"vserver cifs security show -vserver {s['name']} -fields restrict-anonymous", s)
        n_ = s.get("nfs")
        if n_ and n_.get("enabled") and n_.get("udp"):
            add("nfs-udp", "info", "NFS over UDP is enabled", s["name"], f"vserver nfs show -vserver {s['name']} -fields udp", s)
        if s.get("audit_enabled") is False and s.get("protocols"):
            add("audit-off", "info", "Auditing is not enabled on an SVM", s["name"], f"vserver audit show -vserver {s['name']}", {"svm": s["name"]})
    if prot["unhealthy"]:
        add("snapmirror-unhealthy", "high", f"{len(prot['unhealthy'])} SnapMirror relationship(s) not healthy", "; ".join(f"{r['destination']}: {', '.join(r['reason'] or ['unhealthy'])}" for r in prot["unhealthy"][:5]), "snapmirror show -healthy false", {"relationships": prot["unhealthy"][:30]})
    if prot["lagging"]:
        add("snapmirror-lag", "medium", f"{len(prot['lagging'])} SnapMirror relationship(s) more than 24 hours behind", "; ".join(f"{r['destination']} ({r['lag_hours']} h)" for r in prot["lagging"][:5]), "snapmirror show -fields lag-time", {"relationships": prot["lagging"][:30]})
    for p in prot["peers"]:
        if p["status"] and str(p["status"]).lower() not in ("available", "ok"):
            add("cluster-peer", "high", "A cluster peer is not available", f"{p['name']}: {p['status']}", "cluster peer show", p)
    for m in prot["mediators"]:
        if m.get("reachable") is False:
            add("mediator-unreachable", "high", "The ONTAP Mediator is not reachable", str(m.get("ip")), "metrocluster configuration-settings mediator show", m)
    mcc = prot.get("metrocluster")
    if mcc and mcc.get("partner_reachable") is False:
        add("metrocluster-partner-unreachable", "high", "The MetroCluster partner cluster is not reachable", mcc.get("remote_cluster") or "", "metrocluster show", mcc)
    for comp, d in (prot.get("mcc_diagnostics") or {}).items():
        st = str(d.get("state") or "").lower()
        if st and st not in ("ok", "not-run", "not_run"):
            # Title matches the existing, NetApp-doc-verified ontap.metrocluster-check-not-ok playbook's `match`
            # regex ("MetroCluster check has found an issue") so this real diagnostics finding reuses that
            # procedure instead of falling back to the generic "Review on the system" text.
            add("metrocluster-diag-" + comp, "high" if st == "not-ok" else "medium", f"MetroCluster check has found an issue in the '{comp}' component ({d.get('state')})", d.get("summary") or "", "metrocluster check run; metrocluster check show", d)
    for c_ in sec["certificates"]:
        if c_["days_left"] is not None and c_["days_left"] < 30:
            add("certificate-expiry", "medium" if c_["days_left"] >= 0 else "high", "A certificate expires within 30 days" if c_["days_left"] >= 0 else "A certificate has expired", f"{c_['name']} ({c_['svm'] or 'cluster'}): {c_['days_left']} days", "security certificate show", c_)
    if sec["mav_enabled"] is False:
        add("mav-off", "info", "Multi-admin verification is not enabled", "", "security multi-admin-verify show", {})
    if health["ntp_servers"] is not None and health["ntp_servers"] < 3 and health.get("ntp_known"):
        add("ntp-count", "info", f"{health['ntp_servers']} NTP server(s) configured", "NetApp's reference calls for three", "cluster time-service ntp server show", {"count": health["ntp_servers"]})
    if health["autosupport_enabled"] is False:
        add("autosupport-off", "high", "AutoSupport is disabled", "", "system node autosupport show", {})
    elif health["autosupport_transport"] and str(health["autosupport_transport"]).lower() != "https":
        add("autosupport-transport", "info", "AutoSupport does not use HTTPS", str(health["autosupport_transport"]), "system node autosupport show -fields transport", {})
    for name, rows in health["raid_options"].items():
        if name in ("raid.scrub.enable", "raid.media_scrub.enable", "raid.media_scrub.spares.enable"):
            off = [r["node"] for r in rows if str(r["value"]).lower() == "off"]
            if off:
                add("raid-" + name.replace("raid.", "").replace(".", "-"), "medium", f"{name} is off", ", ".join(str(n) for n in off), f"storage raid-options show -name {name}", {"nodes": off})
    if health["disks_failed"]:
        add("disks-failed", "high", f"{len(health['disks_failed'])} failed drive(s)", ", ".join(health["disks_failed"][:8]), "storage disk show -broken", {"disks": health["disks_failed"][:30]})
    if health["lifs_down"]:
        add("lifs-down", "medium", f"{len(health['lifs_down'])} LIF(s) down", ", ".join(f"{l['svm']}:{l['name']}" for l in health["lifs_down"][:8]), "network interface show -status-oper down", {"lifs": health["lifs_down"][:30]})
    if health["lifs_not_home"]:
        add("lifs-not-home", "info", f"{len(health['lifs_not_home'])} LIF(s) not on their home port", ", ".join(f"{l['svm']}:{l['name']}" for l in health["lifs_not_home"][:8]), "network interface show -is-home false", {"lifs": health["lifs_not_home"][:30]})
    return f
