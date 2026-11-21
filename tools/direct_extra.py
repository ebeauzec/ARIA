"""Further facts read from the systems themselves, beyond the core set: how the system is supported and who is told about trouble, software upgrade history,
shelves and switches, replication lag, administrator and SSH settings, firmware, and the array's own space history (so a growth trend exists on the first read).

Every endpoint here is OPTIONAL. A system or release that does not have one simply has no such section: it never makes a collection "partial", never raises, and
the names of the endpoints that did not answer are only listed in payload["extra_missing"]. The field names follow the vendors' published REST references as far
as they could be read; where a place is not confirmed the code reads several names and takes the first that is there. The result goes in payload["extra"] and
the findings it supports are added to payload["findings"]; nothing in the core payload changes.
"""
import time
from datetime import datetime, timezone

from direct_pure import g, num, tb

DAY_MS = 86400000

# (key, endpoint, params): Pure REST 2.x, the same paths on FlashArray and FlashBlade unless noted
PURE_COMMON = [("support", "support", {}), ("syslog", "syslog-servers", {}), ("smtp", "smtp-servers", {}), ("alert_watchers", "alert-watchers", {}), ("snmp", "snmp-managers", {}),
               ("policies", "policies", {}), ("admin_settings", "admins/settings", {})]
PURE_FA = PURE_COMMON + [("replica_links", "pod-replica-links", {}), ("kmip", "kmip", {}),
                         # read for the deeper analysis (tools/direct_pure_analysis.py); "_one_page" reads only the first page (the newest items)
                         ("pg_snapshots", "protection-group-snapshots", {"sort": "created-", "limit": "500", "_one_page": True}), ("pg_members", "protection-groups/volumes", {}),
                         ("policy_members", "policies/members", {}), ("subscriptions", "subscriptions", {}), ("subscription_assets", "subscription-assets", {}),
                         ("maintenance", "maintenance-windows", {}), ("offloads", "offloads", {}), ("vol_perf", "volumes/performance", {}), ("tls_policies", "policies/tls", {}),
                         ("password_policy", "policies/password", {}), ("api_clients", "api-clients", {})]
PURE_FB = PURE_COMMON + [("replica_links", "file-system-replica-links", {}),
                         # read for the deeper analysis (tools/direct_pure_analysis.py)
                         ("fs_snapshots", "file-system-snapshots", {"sort": "created-", "limit": "500", "_one_page": True}), ("quotas_users", "quotas/users", {}),
                         ("quotas_groups", "quotas/groups", {}), ("access_keys", "object-store-access-keys", {})]

# ONTAP REST: (key, path, params, kind) with kind "records" (a list) or "object"
ONTAP = [("sw_history", "/api/cluster/software/history", {"fields": "start_time,end_time,from_version,to_version,state"}, "records"),
         ("export_policies", "/api/protocols/nfs/export-policies", {"fields": "name,svm.name,rules"}, "records"),
         ("shelves", "/api/storage/shelves", {"fields": "name,uid,model,module_type,state,serial_number,connection_type,disk_count,internal,frus"}, "records"),
         # "version" (not "software_version", which this endpoint does not have -- confirmed on docs.netapp.com/us-en/ontap-restapi/
         # get-network-ethernet-switches.html) is the switch's software version; requesting the wrong name meant it was silently
         # never fetched. monitoring/role/network/rcf_version/snmp added for the same reason bridges below carry more than identity.
         ("switches", "/api/network/ethernet/switches", {"fields": "name,model,version,serial_number,discovered,monitoring.enabled,monitoring.monitored,monitoring.reason,role,network,rcf_version,snmp.version,address"}, "records"),
         # FC-to-SAS bridges (ATTO FibreBridge): fields confirmed on docs.netapp.com/us-en/ontap-restapi/get-storage-bridges.html.
         ("bridges", "/api/storage/bridges", {"fields": "name,model,vendor,serial_number,state,firmware_version,ip_address,monitoring_enabled"}, "records"),
         # Shelf cabling (tools/direct_cabling.py): what is at the other end of every shelf port, and the controller's own storage ports
         ("shelf_ports", "/api/storage/shelves", {"fields": "name,serial_number,model,ports.id,ports.module_id,ports.internal,ports.state,ports.wwn,ports.remote.wwn,ports.remote.phy,ports.cable.length,ports.cable.identifier"}, "records"),
         ("storage_ports", "/api/storage/ports", {"fields": "name,node.name,wwn,state,type,speed"}, "records"),
         # MetroCluster interconnect adapters per node (fields confirmed on docs.netapp.com/us-en/ontap-restapi/get-cluster-metrocluster-interconnects.html) and DR pairs
         ("mcc_links", "/api/cluster/metrocluster/interconnects", {"fields": "node.name,adapter,type,partner_type,state,interfaces.address,mirror.enabled,mirror.state,multipath_policy,vlan_id"}, "records"),
         ("mcc_groups", "/api/cluster/metrocluster/dr-groups", {"fields": "id,partner_cluster.name,dr_pairs.node.name,dr_pairs.partner.name"}, "records"),
         ("ssh", "/api/security/ssh", {}, "object"),
         ("asup_messages", "/api/support/autosupport/messages", {"max_records": "20", "order_by": "generated_on desc"}, "records"),
         ("fc_ports", "/api/network/fc/ports", {"fields": "name,node.name,state,enabled,wwpn,speed,description"}, "records"),
         ("qos_policies", "/api/storage/qos/policies", {"fields": "name,svm.name,fixed,adaptive,object_count"}, "records"),
         # Only the cluster itself can say whether automatic updates are on and what it will install (Active IQ has the setting, not the live state).
         ("auto_update", "/api/support/auto-update", {}, "object"),
         ("snmp", "/api/support/snmp", {}, "object"),
         ("snmp_users", "/api/support/snmp/users", {"fields": "name,authentication_method,scope,owner.name"}, "records"),
         ("auto_update_cfg", "/api/support/auto-update/configurations", {"fields": "category,action"}, "records"),
         ("security_config", "/api/security", {}, "object"),
         ("login_banner", "/api/security/login/messages", {"fields": "banner,message,scope,svm.name"}, "records")]

GRID = [("ilm_policies", "grid/ilm-policies", {}), ("ilm_rules", "grid/ilm-rules", {}), ("identity_source", "grid/identity-source", {})]


def _list(x):
    return x if isinstance(x, list) else ([] if x in (None, "") else [x])


def _day(ms):
    try:
        return datetime.fromtimestamp(float(ms) / 1000.0, timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _iso_day(s):
    return str(s)[:10] if s else None


def _days_left_ms(ms, now_ms):
    try:
        return int((float(ms) - now_ms) // DAY_MS)
    except (TypeError, ValueError):
        return None


# ── Pure Storage (FlashArray, FlashBlade) ───────────────────────────────────────────────────────────────
def collect_pure(client, fa, now_ms=None, days=90):
    """Read the optional endpoints with an open PureClient. Returns (raw, missing)."""
    now_ms = int(now_ms or time.time() * 1000)
    raw, missing = {}, []
    for key, ep, params in (PURE_FA if fa else PURE_FB):
        params = dict(params)
        one_page = params.pop("_one_page", False)
        data, err = client.try_get(ep, params, paginate=not one_page, default=[])
        raw[key] = None if err else data    # None = not read; an empty list = read, and there was nothing
        if err:
            missing.append(key)
    data, err = client.try_get("arrays/space", {"start_time": now_ms - days * DAY_MS, "end_time": now_ms, "resolution": DAY_MS}, default=[])
    raw["space_history"] = data
    if err:
        missing.append("space_history")
    return raw, missing


def normalise_pure(raw, fa, cap, now_ms=None):
    """-> (extra dict, findings). `cap` is the core capacity block (to size the history when a point lacks its own capacity)."""
    now_ms = now_ms or time.time() * 1000
    ex, f = {}, []

    def add(fid, sev, title, detail, evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "evidence": evidence or {}})
    sup = (_list(raw.get("support")) or [{}])[0] if raw.get("support") else {}
    if isinstance(sup, dict) and sup:
        ph = sup.get("phone_home_enabled", sup.get("phonehome_enabled"))
        ra = sup.get("remote_assist_active", sup.get("remote_assist_enabled"))
        ex["support"] = {"phone_home": ph, "remote_assist": ra, "remote_assist_status": sup.get("remote_assist_status"), "proxy": bool(sup.get("proxy")), "phone_home_status": sup.get("phone_home_status")}
        if ph is False:
            add("phone-home-off", "warning", "Phone home is disabled", "The array does not send its health and capacity data to Pure Storage, so support cannot see problems before they are reported.")
        if ra is True:
            add("remote-assist-open", "info", "A Remote Assist session is open", "Remote access for support is switched on.")
    syslog = [s_.get("uri") or s_.get("name") for s_ in _list(raw.get("syslog")) if isinstance(s_, dict)]
    smtp = [s_.get("relay_host") or s_.get("name") for s_ in _list(raw.get("smtp")) if isinstance(s_, dict)]
    watchers = [{"name": w.get("name"), "enabled": w.get("enabled"), "minimum_severity": w.get("minimum_notification_severity")} for w in _list(raw.get("alert_watchers")) if isinstance(w, dict)]
    snmp = [{"name": m.get("name"), "host": m.get("host"), "version": m.get("version")} for m in _list(raw.get("snmp")) if isinstance(m, dict)]
    asked = any(raw.get(k) is not None and k in raw for k in ("syslog", "smtp", "alert_watchers", "snmp"))
    if asked and (raw.get("syslog") is not None):
        ex["notify"] = {"syslog_servers": syslog, "smtp_relays": smtp, "alert_watchers": watchers, "snmp_managers": snmp}
        if not syslog:
            add("syslog-none", "info", "No syslog server is configured", "Array events are not forwarded to a log collector.")
        if not [w for w in watchers if w.get("enabled") is not False] and not snmp and not smtp:
            add("alert-recipients-none", "warning", "No one is set to be told about alerts", "No alert recipient, SNMP manager or mail relay is configured on the array.")
    pol = [p for p in _list(raw.get("policies")) if isinstance(p, dict)]
    if pol:
        ex["policies"] = [{"name": p.get("name"), "enabled": p.get("enabled"), "rules": len(_list(p.get("rules"))), "retention": _retention(p)} for p in pol[:100]]
    links = []
    for l in _list(raw.get("replica_links")):
        if not isinstance(l, dict):
            continue
        lag = g(l, "lag.msec", None)
        lag = lag if lag is not None else l.get("lag") if isinstance(l.get("lag"), (int, float)) else None
        links.append({"local": g(l, "local_pod.name") or g(l, "local_file_system.name") or g(l, "local.name"), "remote": g(l, "remote_pod.name") or g(l, "remote_file_system.name") or g(l, "remote.name"),
                      "remote_array": g(l, "remotes.0.name") or g(l, "remote.name"), "status": l.get("status"), "lag_seconds": round(num(lag) / 1000, 1) if lag is not None else None})
    if links:
        ex["replica_links"] = links
        for l in links:
            if l["status"] and str(l["status"]).lower() not in ("replicating", "baselining", "idle", "ok", "connected"):
                add("replica-link-state", "warning", "A replica link is not replicating", "%s: %s" % (l.get("local") or "link", l["status"]), l)
    adm = [a for a in _list(raw.get("admin_settings")) if isinstance(a, dict)]
    if adm:
        a0 = adm[0]
        ex["admin_settings"] = {"min_password_length": a0.get("min_password_length"), "lockout_duration_s": (a0.get("lockout_duration") or 0) / 1000 if isinstance(a0.get("lockout_duration"), (int, float)) else None,
                                "single_sign_on": a0.get("single_sign_on_enabled")}
    if fa and raw.get("kmip") is not None and "kmip" in raw:
        ex["key_management"] = {"servers": len(_list(raw.get("kmip")))}
    hist = []
    for it in _list(raw.get("space_history")):
        if not isinstance(it, dict):
            continue
        used = g(it, "space.total_physical")
        total = it.get("capacity") if it.get("capacity") else (cap or {}).get("capacity_tb") and (cap["capacity_tb"] * (1024 ** 4))
        d = _day(it.get("time"))
        if d and used is not None and total:
            hist.append({"day": d, "used_tb": tb(used), "capacity_tb": tb(total)})
    if len(hist) >= 2:
        ex["space_history"] = sorted({h["day"]: h for h in hist}.values(), key=lambda h: h["day"])
    return ex, f


def _retention(p):
    for r in _list(p.get("rules")):
        if isinstance(r, dict) and (r.get("keep_for") or r.get("every")):
            return {"every_s": round(num(r.get("every")) / 1000), "keep_for_s": round(num(r.get("keep_for")) / 1000)}
    return None


# ── Pure1: support contracts and a longer capacity history, per array ───────────────────────────────────
def pure1_extra(arrays, contracts, long_hist, now_ms=None):
    """{array id: (extra, findings)}. `contracts` = items of /arrays/support-contracts; `long_hist` = metrics/history items at a daily resolution."""
    now_ms = now_ms or time.time() * 1000
    by = {}
    for c in contracts or []:
        if not isinstance(c, dict):
            continue
        rid = str(g(c, "resource.id") or g(c, "array.id") or "")
        end = c.get("end_date", c.get("expiration_date"))
        cur = by.setdefault(rid, [])
        cur.append({"description": c.get("description") or c.get("name"), "start": _day(c.get("start_date")), "end": _day(end), "days_left": _days_left_ms(end, now_ms)})
    series = {}
    for m in long_hist or []:
        if not isinstance(m, dict):
            continue
        for r in m.get("resources") or []:
            d = series.setdefault(str(r.get("id")), {})
            for p in m.get("data") or []:
                try:
                    day = _day(p[0])
                    if day and p[1] is not None:
                        d.setdefault(day, {})[str(m.get("name"))] = float(p[1])
                except (TypeError, ValueError, IndexError):
                    continue
    out = {}
    for a in arrays or []:
        aid = str(a.get("id") or "")
        ex, f = {}, []
        cs = sorted(by.get(aid, []), key=lambda c: c["end"] or "")
        if cs:
            cur = cs[-1]
            ex["support_contract"] = {"contracts": cs, "ends": cur["end"], "days_left": cur["days_left"], "description": cur["description"]}
            if cur["days_left"] is not None and cur["days_left"] < 0:
                f.append({"id": "pure1-support-expired", "severity": "critical", "title": "The support contract has expired", "detail": "Ended %s." % cur["end"], "evidence": cur})
            elif cur["days_left"] is not None and cur["days_left"] < 90:
                f.append({"id": "pure1-support-ending", "severity": "warning", "title": "The support contract ends within 90 days", "detail": "Ends %s (%d days)." % (cur["end"], cur["days_left"]), "evidence": cur})
        rows = []
        for day, v in sorted(series.get(aid, {}).items()):
            u = v.get("array_total_used", v.get("array_total_physical"))
            t = v.get("array_total_capacity")
            if u is not None and t:
                rows.append({"day": day, "used_tb": tb(u), "capacity_tb": tb(t)})
        if len(rows) >= 2:
            ex["space_history"] = rows
        out[aid] = (ex, f)
    return out


# ── ONTAP ───────────────────────────────────────────────────────────────────────────────────────────────
def collect_ontap(client, max_pages=10):
    raw, missing = {}, []
    for key, path, params, kind in ONTAP:
        if kind == "records":
            data, err = client.try_records(path, params, max_pages=max_pages)
        else:
            data, err = client.try_jget(path, params, default={})
        raw[key] = None if err else data   # a read that failed is "not read", not an empty list
        if err:
            missing.append(key)
    return raw, missing


def normalise_ontap(raw):
    ex, f = {}, []

    def add(fid, sev, title, detail, cmd="", evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "command": cmd, "evidence": evidence or {}})
    hist = [h for h in _list(raw.get("sw_history")) if isinstance(h, dict)]
    if hist:
        rows = [{"from": h.get("from_version"), "to": h.get("to_version"), "state": h.get("state"), "start": _iso_day(h.get("start_time")), "end": _iso_day(h.get("end_time"))} for h in hist]
        ex["upgrade_history"] = sorted(rows, key=lambda r: r["start"] or "", reverse=True)[:12]
    pols, open_rules = [], []
    for p in _list(raw.get("export_policies")):
        if not isinstance(p, dict):
            continue
        pols.append(p.get("name"))
        for i, r in enumerate(_list(p.get("rules"))):
            if not isinstance(r, dict):
                continue
            everyone = any(str(c.get("match") if isinstance(c, dict) else c) in ("0.0.0.0/0", "0.0.0.0", "::/0") for c in _list(r.get("clients")) + _list(r.get("clientmatch")))
            wide = any("any" == str(x).lower() for x in _list(r.get("rw_rule")) + _list(r.get("superuser")))
            if everyone and wide:
                open_rules.append({"policy": p.get("name"), "svm": g(p, "svm.name"), "rule": r.get("index", i + 1)})
    if pols:
        ex["export_policies"] = {"policies": len(pols), "open_to_all": open_rules[:50]}
        if open_rules:
            add("nfs-export-open", "medium", "An NFS export rule gives read-write or root access to every client", "; ".join("%s:%s rule %s" % (r["svm"], r["policy"], r["rule"]) for r in open_rules[:6]),
                "vserver export-policy rule show -clientmatch 0.0.0.0/0", {"rules": open_rules[:30]})
    sh = []
    for s in _list(raw.get("shelves")):
        if not isinstance(s, dict):
            continue
        frus = [m for m in _list(s.get("frus")) if isinstance(m, dict)]
        mods = [m for m in frus if str(m.get("type") or "").lower() in ("module", "iom", "sas_module")] or [m for m in frus if m.get("firmware_version") and str(m.get("type") or "").lower() not in ("psu", "fan")]
        bad = [m for m in frus if m.get("state") and str(m.get("state")).lower() not in ("ok", "normal", "operational", "online")]
        sh.append({"uid": s.get("uid"), "internal": s.get("internal"), "name": s.get("name"), "model": s.get("model"), "module_type": s.get("module_type"), "state": s.get("state"), "serial": s.get("serial_number"), "disks": s.get("disk_count"),
                   "modules": len(mods), "modules_not_ok": len(bad), "firmware": sorted({str(m.get("firmware_version")) for m in mods if m.get("firmware_version")})})
    if sh:
        ex["shelves"] = sh[:100]
        bad = [s for s in sh if s["modules_not_ok"] or (s["state"] and str(s["state"]).lower() not in ("ok", "normal", "operational", "online"))]
        if bad:
            add("shelf-state", "medium", "%d shelf(s) report a module or state that is not normal" % len(bad), ", ".join(str(s["name"]) for s in bad[:8]), "storage shelf show", {"shelves": bad[:20]})
        by_type = {}
        for s in sh:
            for fw in s["firmware"]:
                by_type.setdefault(str(s.get("module_type") or "unknown"), set()).add(fw)
        mixed = {k: sorted(v) for k, v in by_type.items() if len(v) > 1}
        if mixed:
            add("shelf-firmware-mixed", "medium", "Shelf modules of the same type run different firmware", "; ".join("%s: %s" % (k, ", ".join(v)) for k, v in sorted(mixed.items())[:5]),
                "storage shelf show -fields module-type,firmware-version", {"module_types": mixed})
    try:
        import direct_cabling as dcab
        cab = dcab.build(raw.get("shelf_ports"), raw.get("storage_ports"), raw.get("mcc_links"), raw.get("mcc_groups"))
        if cab:
            ex["cabling"] = {"byNode": cab}
    except Exception:
        pass
    sw = [{"name": s.get("name"), "model": s.get("model"), "version": s.get("version"), "serial": s.get("serial_number"), "discovered": s.get("discovered"),
           "role": s.get("role"), "network": s.get("network"), "rcf_version": s.get("rcf_version"), "snmp_version": g(s, "snmp.version"), "ip": s.get("address"),
           "monitored": g(s, "monitoring.monitored"), "monitoring_reason": g(s, "monitoring.reason")} for s in _list(raw.get("switches")) if isinstance(s, dict)]
    if sw:
        ex["switches"] = sw[:100]
        not_mon = [s for s in sw if s["monitored"] is False]
        if not_mon:
            add("switch-not-monitored", "info", "%d switch(es) are not health-monitored by ONTAP" % len(not_mon), "; ".join("%s: %s" % (s["name"], s["monitoring_reason"] or "no reason reported") for s in not_mon[:6]),
                "system switch ethernet show -is-monitoring-enabled-operational false", {"switches": not_mon[:20]})
    br = [{"name": b.get("name"), "model": b.get("model"), "vendor": b.get("vendor"), "serial": b.get("serial_number"), "state": b.get("state"),
           "firmware": b.get("firmware_version"), "ip": b.get("ip_address"), "monitoring_enabled": b.get("monitoring_enabled")} for b in _list(raw.get("bridges")) if isinstance(b, dict)]
    if br:
        ex["bridges"] = br[:100]
        bad = [b for b in br if b["state"] and str(b["state"]).lower() not in ("ok", "normal", "operational")]
        if bad:
            add("bridge-state", "high", "%d FC-to-SAS bridge(s) report a state that is not normal" % len(bad), "; ".join("%s: %s" % (b["name"], b["state"]) for b in bad[:6]), "storage bridge show", {"bridges": bad[:20]})
    ssh = raw.get("ssh") if isinstance(raw.get("ssh"), dict) else {}
    if ssh:
        ciphers = [str(c) for c in _list(ssh.get("ciphers"))]
        macs = [str(c) for c in _list(ssh.get("mac_algorithms"))]
        weak = [c for c in ciphers if any(w in c.lower() for w in ("cbc", "3des", "arcfour", "blowfish"))] + [m for m in macs if any(w in m.lower() for w in ("md5", "sha1"))]
        ex["ssh"] = {"ciphers": ciphers, "mac_algorithms": macs, "weak": weak}
        if weak:
            add("ssh-weak-algorithms", "info", "SSH allows older algorithms", ", ".join(weak[:6]), "security ssh show", {"weak": weak})
    au = raw.get("auto_update") if isinstance(raw.get("auto_update"), dict) else {}
    if au:
        cfg = [c for c in _list(raw.get("auto_update_cfg")) if isinstance(c, dict)]
        ex["auto_update"] = {"enabled": au.get("enabled"), "categories": [{"category": c.get("category"), "action": c.get("action")} for c in cfg][:12]}
        if au.get("enabled") is False:
            add("auto-update-off", "info", "Automatic updates are switched off on the cluster", "Firmware and security packages (disk qualification, ARP/AI, system and shelf firmware) are not fetched by the cluster itself, so they stay at the release installed at setup until someone installs them.",
                "System Manager: Cluster > Settings > Software updates > Automatic update settings", {"enabled": False})
    sn = raw.get("snmp") if isinstance(raw.get("snmp"), dict) else {}
    comms = [c for c in _list(raw.get("snmp_users")) if isinstance(c, dict) and str(c.get("authentication_method") or "").lower() == "community"]   # a community is an SNMP "user" with the community method
    if sn or raw.get("snmp_users") is not None:
        names = [str(c.get("name") or "") for c in comms]
        default = [n for n in names if n.lower() in ("public", "private")]
        ex["snmp"] = {"enabled": sn.get("enabled"), "traps_enabled": sn.get("traps_enabled"), "communities": len(names), "default_community": bool(default)}
        if default:
            add("snmp-default-community", "medium", "An SNMP community uses a well-known default name", "Community name(s) in use: %s. SNMPv1/v2c sends the community name in clear text, and the default names are the first thing a scanner tries." % ", ".join(default),
                "system snmp community show ; security snmpusers (use SNMPv3 with authentication and privacy instead)", {"communities": default})
    sc = raw.get("security_config") if isinstance(raw.get("security_config"), dict) else {}
    if sc:
        tls = [str(v) for v in _list(g(sc, "tls.protocol_versions"))]
        ex["security_config"] = {"tls_versions": tls, "cipher_suites": len(_list(g(sc, "tls.cipher_suites")))}
        old = [v for v in tls if v.lower().replace(" ", "") in ("tlsv1", "tlsv1.1", "tls1", "tls1.1")]
        if old:
            add("tls-old-versions", "medium", "The cluster still accepts TLS 1.0 or 1.1", "Protocol versions allowed: %s." % ", ".join(tls), "security config show -interface SSL", {"tls": tls})
    bn = [b for b in _list(raw.get("login_banner")) if isinstance(b, dict)]
    if raw.get("login_banner") is not None and "login_banner" in raw:
        has = any((b.get("banner") or b.get("message")) for b in bn)
        ex["login_banner"] = {"set": has}
        if not has:
            add("login-banner-none", "info", "No login banner is configured", "A legal or authorised-use banner is a common audit requirement for management access.", "security login banner modify -message <text>", {})
    msgs = [m for m in _list(raw.get("asup_messages")) if isinstance(m, dict)]
    if msgs:
        failed = [m for m in msgs if str(m.get("state") or "").lower() not in ("sent_successful", "successful", "ignore", "re_queued", "transmitting", "queued", "")]
        ex["autosupport_messages"] = {"recent": len(msgs), "not_delivered": len(failed), "last_state": msgs[0].get("state"), "last_sent": _iso_day(msgs[0].get("generated_on"))}
        if failed and str(msgs[0].get("state") or "").lower() not in ("sent_successful", "successful"):
            add("asup-not-delivered", "medium", "Recent AutoSupport messages were not delivered", "%d of the last %d: %s" % (len(failed), len(msgs), failed[0].get("state")), "system node autosupport history show", {"states": sorted({str(m.get("state")) for m in failed})})
    return ex, f


# ── StorageGRID and E-Series ───────────────────────────────────────────────────────────────────────────
def collect_grid(client):
    raw, missing = {}, []
    for key, ep, params in GRID:
        data, err = client.try_data(ep, params)
        raw[key] = data
        if err:
            missing.append(key)
    return raw, missing


def normalise_grid(raw):
    ex = {}
    pol = [p for p in _list(raw.get("ilm_policies")) if isinstance(p, dict)]
    rules = [r for r in _list(raw.get("ilm_rules")) if isinstance(r, dict)]
    if pol or rules:
        ex["ilm"] = {"policies": [{"name": p.get("name"), "state": p.get("state") or ("active" if p.get("active") else None)} for p in pol[:20]], "rules": len(rules)}
    ids = raw.get("identity_source")
    if isinstance(ids, dict) and ids:
        ex["identity_source"] = {"type": ids.get("type") or ids.get("sourceType"), "host": ids.get("hostname") or ids.get("host")}
    return ex, []


def normalise_eseries(raw):
    """Firmware read from what the system already answered (controllers, drives): nothing extra is requested."""
    ex = {}
    ctl = []
    sysd = raw.get("system") if isinstance(raw.get("system"), dict) else {}
    for c in _list(raw.get("controllers")):
        if isinstance(c, dict):
            # the controller record (SANtricity Controller type) has appVersion, bootVersion, modelName and status; NVSRAM is a property of the array (storage system nvsramVersion)
            ctl.append({"label": g(c, "physicalLocation.label") or c.get("label") or c.get("controllerRef"), "model": c.get("modelName"), "firmware": c.get("appVersion") or c.get("firmwareVersion"),
                        "boot": c.get("bootVersion"), "nvsram": c.get("nvsramVersion") or sysd.get("nvsramVersion"), "status": c.get("status")})
    if ctl:
        ex["controllers"] = ctl
    fw = {}
    for d in _list(raw.get("drives")):
        if isinstance(d, dict) and (d.get("firmwareVersion") or d.get("productID")):
            k = (str(d.get("productID") or d.get("driveMediaType") or "").strip(), str(d.get("firmwareVersion") or ""))
            fw[k] = fw.get(k, 0) + 1
    if fw:
        ex["drive_firmware"] = [{"product": k[0], "firmware": k[1], "count": n} for k, n in sorted(fw.items())]
    return ex, []
