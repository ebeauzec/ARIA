"""Simulated systems for testing AutoTAM's direct collection without real hardware: a FlashArray, a FlashBlade, (and the NetApp interfaces, added as they are built).

    python tools/dev/direct_sim.py fa  [port]       run one on 127.0.0.1 until stopped
    from direct_sim import Sim; s = Sim('fa', token='t', fail={...}); s.start(); ... s.url ... s.stop()

Plain HTTP on a free port (the client has a test mode for it). The data is generated from a seed, so every run is the same. `fail` switches on the faults a
real estate has, so the collector's handling of each can be tested:
    auth        every login is refused (401)            slow         seconds to wait before every answer          flaky     fraction of requests that answer 500
    ratelimit   the first N requests answer 429         missing      endpoint names that answer 404 (an older Purity)  server_error   endpoints that answer 500
    oldapi      offer only REST 1.x                      expire       the session ends after N requests (401, then a new login works)
    bad_json    endpoints that answer text that is not JSON         pages    items per page (tests the continuation token)
The shapes follow Pure's published REST 2.x documentation as far as it could be read; fields not confirmed there are marked in the collector.
"""
import datetime as _dt
import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

TB = 10 ** 12


def _fa_data(seed):
    r = random.Random(seed)
    cap = r.choice([50, 100, 200, 400]) * TB
    used = int(cap * r.uniform(0.35, 0.82))
    reduction = round(r.uniform(2.2, 6.4), 1)
    vols = [{"name": f"vol-{i:03d}", "id": f"v{i}", "provisioned": r.choice([1, 2, 5, 10]) * TB, "space": {"data_reduction": round(r.uniform(1.5, 9), 1), "total_physical": r.randint(1, 900) * 10 ** 9,
             "snapshots": r.randint(0, 50) * 10 ** 9}, "pod": {"name": "pod1"} if i % 4 == 0 else None, "destroyed": False, "subtype": "regular", "connection_count": 0 if i in (21, 22) else 1,
             "time_remaining": None} for i in range(24)]
    vols += [{"name": "vol-old-001", "id": "vd1", "provisioned": 2 * TB, "space": {"data_reduction": 3.0, "total_physical": 400 * 10 ** 9, "snapshots": 0}, "destroyed": True, "subtype": "regular",
              "connection_count": 0, "time_remaining": 3 * 86400000}]
    return {
        "arrays": [{"id": f"3b2e91c4-0000-4000-8000-{seed:012d}", "name": f"fa-sim-{seed:02d}", "os": "Purity//FA", "version": r.choice(["6.3.15", "6.5.8", "6.6.3", "6.7.1"]),
                    "capacity": cap, "parity": 0.97 if seed % 5 == 0 else 1.0, "model": r.choice(["FA-X50R3", "FA-X70R3", "FA-XL130", "FA-C60"]), "eradication_config": {"eradication_delay": 86400000, "manual_eradication": "enabled"},
                    "ntp_servers": [] if seed % 3 == 0 else ["192.0.2.3"], "time_zone": "Europe/London", "idle_timeout": 0 if seed % 3 == 0 else 1800000, "console_lock_enabled": False,
                    "encryption": {"data_at_rest": {"enabled": True, "algorithm": "AES-256-XTS"}}}],
        "arrays/space": [{"capacity": cap, "parity": 1.0, "space": {"data_reduction": reduction, "total_reduction": round(reduction * 1.8, 1), "shared": int(used * .1), "snapshots": int(used * .08), "system": int(used * .02),
                          "unique": int(used * .8), "total_physical": used, "total_provisioned": used * 4, "virtual": used * 3}}],
        "arrays/performance": [{"reads_per_sec": r.randint(500, 40000), "writes_per_sec": r.randint(200, 20000), "read_bytes_per_sec": r.randint(10, 900) * 10 ** 6, "write_bytes_per_sec": r.randint(5, 500) * 10 ** 6,
                                "usec_per_read_op": r.randint(150, 900), "usec_per_write_op": r.randint(200, 1200), "time": 1700000000000}],
        "controllers": [{"name": "CT0", "mode": "primary", "model": "FA-X70R3", "status": "ready", "version": "6.6.3"}, {"name": "CT1", "mode": "secondary", "model": "FA-X70R3", "status": "ready", "version": "6.6.3"}],
        "hardware": [{"name": f"CH0.{t}", "type": t.rstrip("0123456789").lower(), "status": "ok" if (seed + i) % 17 else "critical", "serial": f"PS{seed}{i:03d}"} for i, t in enumerate(["FAN0", "FAN1", "PWR0", "PWR1", "BAY0", "BAY1"])]
        + [{"name": f"CT{c}.{nm}", "type": ty, "status": "ok" if (nm, c) != ("ETH5", 1) else "unused", "speed": sp, "identity": f"52:4a:93:7{seed % 10}:00:0{c}:0{j}"}
           for c in (0, 1) for j, (nm, ty, sp) in enumerate([("ETH0", "eth_port", 1000000000), ("ETH1", "eth_port", 1000000000), ("ETH4", "eth_port", 25000000000), ("ETH5", "eth_port", 25000000000),
                                                              ("FC0", "fc_port", 32000000000), ("FC1", "fc_port", 32000000000)])],
        "drives": [{"name": f"CH0.BAY{i}", "status": "healthy" if i != 7 else "unhealthy", "capacity": 4 * TB, "type": "SSD"} for i in range(10)],
        "alerts": [{"id": 100 + i, "name": n, "severity": s, "state": "open", "summary": m, "component_name": c, "created": 1700000000000 + i, "code": 10 + i}
                   for i, (n, s, m, c) in enumerate([("array-capacity", "warning", "Array capacity above 80%", "array"), ("fan-fail", "critical", "Fan CH0.FAN1 failed", "CH0.FAN1")][: (seed % 3)])],
        "volumes": vols, "volumes/space": [{"name": v["name"], "space": v["space"]} for v in vols],
        "hosts": [{"name": f"esx-{i:02d}", "personality": "esxi", "iqns": [f"iqn.1998-01.com.vmware:esx-{i:02d}"], "wwns": [], "host_group": {"name": "cluster-a"}, "connection_count": 4,
                   "port_connectivity": {"details": "Single Controller" if (i == 2 and seed % 2) else "Redundant", "status": "unhealthy" if (i == 2 and seed % 2) else "healthy"}} for i in range(6)],
        "host-groups": [{"name": "cluster-a", "host_count": 6}],
        "connections": [{"host": {"name": f"esx-{i % 6:02d}"}, "volume": {"name": f"vol-{i:03d}"}, "lun": i + 1} for i in range(24)],
        "pods": [{"name": "pod1", "arrays": [{"name": f"fa-sim-{seed:02d}", "status": "online"}, {"name": f"fa-sim-{seed + 1:02d}", "status": "online"}], "mediator": "purestorage", "mediator_status": "online", "promotion_status": "promoted"}],
        "protection-groups": [{"name": "pg-daily", "snapshots": {"count": 12}, "source": {"name": f"fa-sim-{seed:02d}"}, "target_count": 1, "host_count": 0, "volume_count": 20, "is_local": True, "destroyed": False,
                              "retention_lock": "ratcheted" if seed % 4 == 0 else "unlocked", "snapshot_schedule": {"enabled": True, "frequency": 3600000}, "replication_schedule": {"enabled": True, "frequency": 14400000},
                              "source_retention": {"all_for_sec": 86400, "days": 7}}],
        "protection-group-snapshots": [{"name": "pg-daily.%d" % k, "created": int(time.time() * 1000) - (k * 3600000 if seed % 2 else (5 + k) * 3600000), "source": {"name": "pg-daily"}, "destroyed": False} for k in range(1, 4)],
        "protection-groups/volumes": [{"group": {"name": "pg-daily"}, "member": {"name": f"vol-{i:03d}"}} for i in range(20)], "policies/members": [],
        "subscriptions": [{"id": "s1", "service": {"name": "Evergreen//One"}}], "subscription-assets": [{"name": "asset-1"}], "maintenance-windows": [],
        "volumes/performance": [{"name": f"vol-{i:03d}", "reads_per_sec": 900 - 30 * i, "writes_per_sec": 300, "usec_per_read_op": 200 + 25 * i, "usec_per_write_op": 400, "read_bytes_per_sec": 5e6, "write_bytes_per_sec": 2e6} for i in range(24)],
        "policies/tls": [{"name": "default", "enabled": True, "min_tls_version": "TLSv1.1" if seed % 2 else "TLSv1.2"}], "policies/password": [{"name": "default", "enabled": True, "min_password_length": 8}],
        "api-clients": [{"name": "svc", "enabled": True, "max_role": {"name": "readonly"}}],
        "array-connections": [{"id": "c1", "management_address": "192.0.2.5", "status": "connected", "type": "async-replication", "remote": {"name": "fa-dr-01"}}],
        "network-interfaces": [{"name": "ct0.eth4", "enabled": True, "eth": {"address": "192.0.2.11", "speed": 25000000000, "mtu": 9000}, "services": ["iscsi"]},
                               {"name": "ct1.eth4", "enabled": True, "eth": {"address": "192.0.2.12", "speed": 25000000000, "mtu": 1500 if seed % 2 else 9000}, "services": ["iscsi"]}],
        "ports": [{"name": "CT0.FC0", "wwn": "52:4A:93:70:00:00:00:01", "iqn": None, "nqn": None}],
        "certificates": [{"name": "management", "status": "self-signed", "valid_to": 1900000000000, "common_name": f"fa-sim-{seed:02d}"}],
        "admins": [{"name": "pureuser", "role": {"name": "array_admin"}, "api_token": {"created_at": 1600000000000, "expires_at": None}, "is_local": True}],
        "directory-services": [{"name": "management", "enabled": False, "uris": []}],
        "dns": [{"name": "management", "domain": "example.com", "nameservers": ["192.0.2.2"]}],
        "support": [{"phone_home_enabled": False, "remote_assist_active": True, "proxy": ""}],
        "syslog-servers": [], "smtp-servers": [], "alert-watchers": [], "snmp-managers": [],
        "policies": [{"name": "daily", "enabled": True, "rules": [{"every": 86400000, "keep_for": 604800000}]}],
        "pod-replica-links": [{"local_pod": {"name": "pod1"}, "remote_pod": {"name": "pod1"}, "remotes": [{"name": "fa-dr-01"}], "status": "replicating", "lag": {"msec": 4200}}],
        "admins/settings": [{"min_password_length": 8, "lockout_duration": 900000}], "kmip": [],
    }


def _fb_data(seed):
    r = random.Random(seed + 1000)
    cap = r.choice([500, 1000, 2000]) * TB
    used = int(cap * r.uniform(0.3, 0.85))
    fs = [{"name": f"fs-{i:02d}", "provisioned": r.choice([10, 50, 100]) * TB, "space": {"virtual": r.randint(1, 90) * TB // 10, "data_reduction": round(r.uniform(1.2, 4), 1), "snapshots": r.randint(0, 5) * TB // 10, "total_physical": r.randint(1, 60) * TB // 10},
           "nfs": {"enabled": True, "v3_enabled": True, "v4_1_enabled": i % 2 == 0}, "smb": {"enabled": i % 3 == 0}, "destroyed": False} for i in range(12)]
    bk = [{"name": f"bucket-{i:02d}", "object_count": r.randint(0, 10 ** 6), "space": {"virtual": r.randint(1, 90) * TB // 10, "total_physical": r.randint(1, 60) * TB // 10, "data_reduction": 1.8}, "versioning": "enabled" if i % 2 else "none", "destroyed": False} for i in range(6)]
    return {
        "arrays": [{"id": f"fb-{seed:08d}", "name": f"fb-sim-{seed:02d}", "os": "Purity//FB", "version": r.choice(["4.1.9", "4.4.2", "4.5.6"]), "revision": "r1", "time_zone": "UTC", "ntp_servers": ["pool.ntp.org"]}],
        "arrays/space": [{"capacity": cap, "space": {"total_physical": used, "unique": int(used * .9), "virtual": used * 2, "data_reduction": 2.1, "snapshots": int(used * .05), "total_provisioned": cap}}],
        "arrays/performance": [{"reads_per_sec": r.randint(100, 9000), "writes_per_sec": r.randint(100, 5000), "read_bytes_per_sec": r.randint(100, 9000) * 10 ** 6, "write_bytes_per_sec": r.randint(100, 4000) * 10 ** 6, "usec_per_read_op": r.randint(900, 4000), "usec_per_write_op": r.randint(900, 4000), "time": 1700000000000}],
        "blades": [{"name": f"CH1.FB{i}", "status": "healthy" if i != 3 or seed % 2 else "unhealthy", "raw_capacity": 52 * TB, "target": f"CH1.FB{i}"} for i in range(1, 8)],
        "hardware": [{"name": f"CH1.{t}", "type": t.rstrip("0123456789").lower(), "status": "ok"} for t in ["FM1", "FM2", "PWR1", "PWR2", "FAN1"]],
        "file-systems": fs, "buckets": bk, "object-store-accounts": [{"name": "acct1", "object_count": 12345, "space": {"virtual": 10 ** 12}}],
        "alerts": [{"id": 7, "name": "blade-offline", "severity": "critical", "state": "open", "summary": "Blade CH1.FB3 is unhealthy", "component_name": "CH1.FB3", "created": 1700000000000}] if seed % 2 == 0 else [],
        "network-interfaces": [{"name": "vip0", "address": "198.51.100.10", "type": "vip", "services": ["data"], "enabled": True}],
        "array-connections": [], "certificates": [{"name": "management", "status": "self-signed", "valid_to": 1850000000000}],
        "admins": [{"name": "pureuser", "role": {"name": "array_admin"}, "api_token": {"created_at": 1600000000000, "expires_at": None}}],
        "directory-services": [{"name": "management", "enabled": True, "uris": ["ldaps://dc.example.com"]}], "dns": [{"name": "management", "domain": "example.com", "nameservers": ["192.0.2.2"]}],
        "support": [{"phone_home_enabled": True, "remote_assist_active": False}],
        "syslog-servers": [{"name": "syslog0", "uri": "tcp://192.0.2.9:514"}], "smtp-servers": [{"name": "smtp", "relay_host": "mail.example.com"}], "alert-watchers": [{"name": "ops@example.com", "enabled": True, "minimum_notification_severity": "warning"}],
        "snmp-managers": [{"name": "nms", "host": "192.0.2.20", "version": "v3"}], "policies": [],
        "file-system-replica-links": [{"local_file_system": {"name": "fs-00"}, "remote": {"name": "fb-dr"}, "status": "unhealthy", "lag": {"msec": 9000}}],
        "admins/settings": [{"min_password_length": 14}],
        "file-system-snapshots": [{"name": f"fs-{i:02d}.daily-{j}", "source": {"name": f"fs-{i:02d}"}, "created": 1700000000000 - j * 86400000 - i * 3600000, "destroyed": False} for i in range(1, 12) for j in range(3) if i != 5],
        "quotas/users": [{"file_system": {"name": "fs-01"}, "user": {"name": "alice"}, "quota": 100 * 10 ** 9, "usage": 95 * 10 ** 9}, {"file_system": {"name": "fs-02"}, "user": {"name": "bob"}, "quota": 100 * 10 ** 9, "usage": 10 * 10 ** 9}],
        "quotas/groups": [],
        "object-store-access-keys": [{"name": "PSFBSAZ1", "created": 1600000000000, "enabled": True, "user": {"name": "acct1/svc"}}, {"name": "PSFBSAZ2", "created": 1699000000000, "enabled": True, "user": {"name": "acct1/app"}}],
    }


def _ontap_data(seed):
    """The simulated cluster as ONTAP REST answers it: the base data plus the inventory (ports, logical interfaces, licences) and each node's controller state."""
    sd = _ontap_data_base(seed)
    cluster = sd["/api/cluster"]["name"]
    for i, nd in enumerate(sd["/api/cluster/nodes"]):
        nd.update(ontap_node_fields(nd.get("model") or "AFF-A400", i, seed))
    sd.update(ontap_inventory(sd["/api/cluster/nodes"], cluster, seed))
    return sd


_BASELINE_SP = None


def _sp_baseline(model):
    """The recommended service processor / BMC release NetApp lists for a model, from the table that ships with AutoTAM (data/firmware_baselines.json)."""
    global _BASELINE_SP
    if _BASELINE_SP is None:
        import json as _json
        import os as _os
        try:
            with open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "data", "firmware_baselines.json"), encoding="utf-8") as fh:
                _BASELINE_SP = {k: v for k, v in (_json.load(fh).get("spBmc", {}).get("byModel", {})).items() if not k.startswith("_")}
        except Exception:
            _BASELINE_SP = {}
    m = str(model or "").upper()
    keys = [k for k in _BASELINE_SP if __import__("re").search(r"(?<![A-Z0-9])" + __import__("re").escape(k.upper()) + r"(?![0-9])", m)]
    return _BASELINE_SP[max(keys, key=len)] if keys else ""


def ontap_node_fields(model, i, seed):
    """What one node reports besides its identity: the service processor or BMC, the storage path configuration, hardware-assisted takeover, NVRAM battery and fan/PSU state."""
    r = random.Random(seed * 31 + i)
    rec = _sp_baseline(model)
    older = r.random() < .35 and rec
    fw = rec
    if older:
        head, _, tail = rec.partition(".")
        fw = (str(max(1, int(head) - 1)) + "." + tail) if head.isdigit() else rec
    bmc = not any(t in str(model).upper() for t in ("A700", "A300", "A220", "FAS8200", "A200", "FAS26"))
    sp = {"state": "online", "type": "bmc" if bmc else "sp", "link_status": "up", "is_ip_configured": True, "autoupdate_enabled": r.random() < .6,
          "ipv4_interface": {"address": "192.0.2.%d" % (100 + (seed * 3 + i) % 100)}}
    if fw:
        sp.update(firmware_version=fw, primary={"version": fw}, backup={"version": fw, "is_current": False})
    return {"service_processor": sp, "storage_configuration": r.choice(["multi_path_ha", "multi_path_ha", "multi_path_ha", "quad_path_ha", "single_path_ha"]),
            "hw_assist": {"status": {"enabled": r.random() < .85}}, "nvram": {"battery_state": "battery_ok" if r.random() < .96 else "battery_low"}, "is_spares_low": r.random() < .06,
            "controller": {"failed_fan": {"count": 0 if r.random() < .96 else 1}, "failed_power_supply": {"count": 0 if r.random() < .97 else 1}, "over_temperature": "normal"}}


def ontap_inventory(nodes, cluster, seed):
    """Ports, logical interfaces (IP and FC), FC logical interfaces and licences of a simulated cluster, in the shapes ONTAP REST answers them. Node names come from `nodes`."""
    r = random.Random(seed + 5000)
    ports, ifs, fcifs = [], [], []
    names = [n["name"] for n in nodes]
    for ni, nd in enumerate(names):
        mac = lambda k: "02:a0:98:%02x:%02x:%02x" % (seed % 256, ni, k)   # noqa: E731
        spec = [("e0M", "physical", "Default", "Mgmt", 1000, True, None), ("e3a", "physical", "Cluster", "Cluster", 100000, True, None), ("e3b", "physical", "Cluster", "Cluster", 100000, True, None),
                ("e4a", "physical", None, None, 25000, True, None), ("e4b", "physical", None, None, 25000, r.random() > .08, None), ("a0a", "lag", "Default", "Data", 50000, True, [(nd, "e4a"), (nd, "e4b")]),
                ("a0a-100", "vlan", "Default", "Data", 50000, True, None)]
        for k, (name, typ, ips, bd, spd, up, lag) in enumerate(spec):
            ports.append({"name": name, "node": {"name": nd}, "state": "up" if up else "down", "enabled": True, "type": typ, "speed": spd if up else 0, "mtu": 1500 if (bd not in ("Cluster", "Data") or (name == "a0a-100" and ni == 0 and seed % 2)) else 9000,
                          "mac_address": mac(k), "broadcast_domain": {"name": bd} if bd else None, "ipspace": {"name": ips} if ips else None,
                          "lag": {"member_ports": [{"name": m[1], "node": {"name": m[0]}} for m in lag]} if lag else None})
        for k, port in enumerate(("e3a", "e3b")):
            ifs.append({"name": "%s_clus%d" % (nd, k + 1), "svm": {"name": "Cluster"}, "state": "up", "enabled": True, "ip": {"address": "169.254.%d.%d" % (10 + ni, 20 + k)}, "service_policy": {"name": "default-cluster"},
                        "services": ["cluster_core"], "location": {"home_node": {"name": nd}, "home_port": {"name": port}, "node": {"name": nd}, "port": {"name": port}, "is_home": True, "failover": "home_port_only"}})
        ifs.append({"name": "%s_mgmt1" % nd, "svm": {"name": cluster}, "state": "up", "enabled": True, "ip": {"address": "192.0.2.%d" % (10 + ni)}, "service_policy": {"name": "default-management"},
                    "services": ["management_core", "management_ssh", "management_https"], "location": {"home_node": {"name": nd}, "home_port": {"name": "e0M"}, "node": {"name": nd}, "port": {"name": "e0M"}, "is_home": True, "failover": "home_node_only"}})
        ifs.append({"name": "%s_icl1" % nd, "svm": {"name": cluster}, "state": "up", "enabled": True, "ip": {"address": "198.51.100.%d" % (10 + ni)}, "service_policy": {"name": "default-intercluster"},
                    "services": ["intercluster_core"], "location": {"home_node": {"name": nd}, "home_port": {"name": "a0a-100"}, "node": {"name": nd}, "port": {"name": "a0a-100"}, "is_home": True, "failover": "home_node_only"}})
        for si, svm in enumerate(("svm0", "svm1", "svm2")):
            away = (ni == 0 and si == 0)
            ifs.append({"name": "%s_data%d" % (svm, ni + 1), "svm": {"name": svm}, "state": "up" if not (ni == 0 and si == 1) else "down", "enabled": True,
                        "ip": {"address": "203.0.113.%d" % (10 + si * 10 + ni)}, "service_policy": {"name": "default-data-files" if si != 2 else "default-data-blocks"},
                        "services": ["data_core", "data_nfs", "data_cifs"] if si != 2 else ["data_core", "data_iscsi"],
                        "location": {"home_node": {"name": nd}, "home_port": {"name": "a0a-100"}, "node": {"name": names[(ni + 1) % len(names)] if away and len(names) > 1 else nd}, "port": {"name": "a0a-100"}, "is_home": not away, "failover": "default"}})
        fcifs.append({"name": "svm2_fc%d" % (ni + 1), "svm": {"name": "svm2"}, "wwpn": "20:00:00:a0:98:%02x:%02x:01" % (seed % 256, ni), "wwnn": "20:00:00:a0:98:%02x:%02x:00" % (seed % 256, ni), "data_protocol": "fcp",
                      "enabled": True, "state": "up", "location": {"home_node": {"name": nd}, "home_port": {"name": "1a"}, "node": {"name": nd}, "port": {"name": "1a"}, "is_home": True}})
    ifs.append({"name": "cluster_mgmt", "svm": {"name": cluster}, "state": "up", "enabled": True, "ip": {"address": "192.0.2.5"}, "service_policy": {"name": "default-management"}, "services": ["management_core"],
                "location": {"home_node": {"name": names[0]}, "home_port": {"name": "e0M"}, "node": {"name": names[0]}, "port": {"name": "e0M"}, "is_home": True, "failover": "broadcast_domain_wide"}})
    serial = "1-81-0000000000000000%03d" % seed
    pk = ["nfs", "cifs", "iscsi", "fcp", "snapmirror", "snaprestore", "flexclone", "snaplock", "ve"]
    soon = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=20 if seed % 2 else 400)).strftime("%Y-%m-%dT00:00:00Z")
    lic = [{"name": n, "state": "noncompliant" if (n == "flexclone" and seed % 3 == 0) else "compliant", "scope": "cluster",
            "licenses": [{"owner": cluster, "serial_number": serial, "evaluation": n == "snaplock" and seed % 3 == 0, "active": True, "expiry_time": soon if n == "snapmirror" else "2099-01-01T00:00:00Z"}]} for n in pk]
    return {"/api/network/ethernet/ports": ports, "/api/network/ip/interfaces": ifs, "/api/network/fc/interfaces": fcifs, "/api/cluster/licensing/licenses": lic}


def _ontap_data_base(seed):
    r = random.Random(seed + 2000)
    n = 2 + 2 * (seed % 2)
    nodes = [{"name": f"ontap-sim-{seed:02d}-{i + 1:02d}", "uuid": f"n{seed}{i}", "model": "AFF-A400", "serial_number": f"72{seed:04d}00{i:03d}", "version": {"full": "NetApp Release 9.15.1P7"}, "state": "up",
              "uptime": r.randint(10, 400) * 86400, "ha": {"enabled": True, "takeover": {"possible": not (seed == 5 and i == 0)}, "giveback": {"state": "failed" if (seed == 5 and i == 1) else "nothing_to_giveback"}, "partners": [{"name": f"ontap-sim-{seed:02d}-{(i ^ 1) + 1:02d}"}]},
              "membership": "available", "location": "dc1"} for i in range(n)]
    aggs = [{"name": f"aggr{i}", "state": "online", "node": {"name": nodes[i % n]["name"]}, "space": {"block_storage": {"size": 100 * TB, "used": int(100 * TB * (0.55 + 0.4 * (i == seed % 3))), "full_threshold_percent": 98},
            "efficiency": {"ratio": round(r.uniform(2, 6), 1)}}, "data_encryption": {"software_encryption_enabled": False}} for i in range(3)]
    vols = []
    for i in range(40):
        size = r.choice([1, 2, 5, 10]) * TB // 10
        used = int(size * (0.95 if i == 7 else r.uniform(0.1, 0.8)))
        vols.append({"name": f"vol_{i:03d}", "uuid": f"v{i}", "state": "offline" if i == 11 else "online", "type": "rw", "style": "flexvol", "svm": {"name": f"svm{i % 3}"}, "space": {"size": size, "used": used},
                     "nas": {"path": f"/vol_{i:03d}"}, "encryption": {"enabled": i % 2 == 0}, "anti_ransomware": {"state": "enabled" if i % 3 == 0 else "disabled"}, "snapshot_policy": {"name": "none" if i == 4 else "default"},
                     "tiering": {"policy": "auto" if i % 5 == 0 else "none"},
                     "files": {"used": int(0.86 * 2000000) if i == 9 else 5000, "maximum": 2000000}, "snaplock": {"type": "enterprise" if i == 14 else "non_snaplock"},
                     "efficiency": {"compression": "none" if i in (3, 8) else "background", "dedupe": "none" if i in (3, 8) else "background", "state": "disabled" if i in (3, 8) else "enabled"},
                     "aggregates": [{"name": f"aggr{i % 3}"}],
                     "qos": {"policy": {"name": "gold"}} if i % 4 == 0 else {}})
        vols[-1]["space"]["snapshot"] = {"used": int(size * 0.2) if i == 6 else int(size * 0.01), "reserve_percent": 5}
    vols.append({"name": "vol0", "uuid": "root", "state": "online", "type": "rw", "style": "flexvol", "svm": {"name": nodes[0]["name"]}, "space": {"size": 100 * 10 ** 9, "used": 8 * 10 ** 9}})
    svms = [{"name": f"svm{i}", "state": "running", "subtype": "default", "nfs": {"enabled": i != 2}, "cifs": {"enabled": i != 1}, "iscsi": {"enabled": False}} for i in range(3)]
    cifs = [{"svm": {"name": "svm0"}, "name": "CIFS0", "enabled": True, "security": {"smb_signing": False, "smb_encryption": False, "restrict_anonymous": "no_restriction", "lm_compatibility_level": "ntlm_ntlmv2_krb"}, "options": {"smb1_enabled": True}},
            {"svm": {"name": "svm2"}, "name": "CIFS2", "enabled": True, "security": {"smb_signing": True, "restrict_anonymous": "no_enumeration"}, "options": {"smb1_enabled": False}}]
    nfs = [{"svm": {"name": "svm0"}, "enabled": True, "protocol": {"v3_enabled": True, "v40_enabled": False, "v41_enabled": True}, "transport": {"udp_enabled": True}},
           {"svm": {"name": "svm1"}, "enabled": True, "protocol": {"v3_enabled": True}, "transport": {"udp_enabled": False}}]
    sm = [{"uuid": f"sm{i}", "source": {"path": f"svm{i % 3}:vol_{i:03d}"}, "destination": {"path": f"dr_svm:vol_{i:03d}_dst"}, "state": "snapmirrored", "healthy": i != 2, "lag_time": "PT26H" if i == 1 else "PT30M",
           "policy": {"name": "MirrorAllSnapshots", "type": "async"}, "unhealthy_reason": [{"message": "Transfer failed."}] if i == 2 else []} for i in range(4)]
    return {
        "/api/cluster": {"name": f"ontap-sim-{seed:02d}", "uuid": f"c-{seed}", "version": {"full": "NetApp Release 9.15.1P7", "generation": 9, "major": 15, "minor": 1}, "location": "Johannesburg", "timezone": {"name": "Africa/Johannesburg"}},
        "/api/cluster/nodes": nodes, "/api/cluster/peers": [{"name": "dr-cluster", "status": {"state": "available"}, "encryption": {"state": "tls_psk"}}],
        "/api/cluster/licensing/licenses": [{"name": "nfs", "state": "compliant", "licenses": [{"expiry_time": "2099-01-01T00:00:00Z"}]},
                                            {"name": "snapmirror", "state": "compliant", "licenses": [{"expiry_time": (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=20 if seed % 2 else 400)).strftime("%Y-%m-%dT00:00:00Z")}]},
                                            {"name": "flexclone", "state": "noncompliant" if seed % 3 == 0 else "compliant"}], "/api/cluster/ntp/servers": [{"server": "ntp1.example.com"}, {"server": "ntp2.example.com"}],
        "/api/cluster/metrocluster": {}, "/api/cluster/metrocluster/diagnostics": {}, "/api/cluster/metrocluster/dr-groups": [], "/api/cluster/mediators": [],
        "/api/storage/bridges": [], "/api/storage/aggregates": aggs, "/api/storage/volumes": vols,
        "/api/storage/disks": [{"name": f"{nd}.0.{i}", "state": "present" if i != 3 else "broken", "container_type": "aggregate" if i < 10 else ("spare" if nd == 0 else "aggregate"), "model": "X371", "firmware_version": "NA05" if (i % 7 == 0 and nd == 0) else "NA06",
                                  "type": "ssd", "usable_size": 959000000000, "node": {"name": nodes[nd]["name"]}} for nd in range(n) for i in range(12)],
        "/api/svm/svms": svms, "/api/protocols/cifs/services": cifs, "/api/protocols/nfs/services": nfs,
        "/api/protocols/audit": [{"svm": {"name": "svm0"}, "enabled": False}, {"svm": {"name": "svm1"}, "enabled": True}],
        "/api/protocols/san/igroups": [{"name": "esx", "svm": {"name": "svm2"}, "os_type": "vmware", "protocol": "mixed", "initiators": [{"name": "iqn.1998-01.com.vmware:esx1"}]}],
        "/api/security/certificates": [{"name": "server", "type": "server", "svm": {"name": "svm0"}, "expiry_time": "2000-01-01T00:00:00Z"}, {"name": "ok", "type": "server", "expiry_time": "2099-01-01T00:00:00Z"}],
        "/api/security/key-managers": [{"onboard": {"enabled": True}}], "/api/security/multi-admin-verify": {"enabled": False},
        "/api/security/accounts": [{"name": "admin", "role": {"name": "admin"}, "locked": False}, {"name": "old", "role": {"name": "readonly"}, "locked": True}],
        "/api/snapmirror/relationships": sm, "/api/support/autosupport": {"enabled": True, "transport": "smtp"},
        "/api/support/ems/events": [{"node": {"name": nodes[0]["name"]}, "message": {"severity": "alert", "name": "disk.failed"}, "log_message": "Disk 1.0.3 failed", "time": "2026-10-20T01:00:00Z"}],
        "/api/network/ip/interfaces": [{"name": "lif1", "svm": {"name": "svm0"}, "state": "up", "enabled": True, "location": {"is_home": False}}, {"name": "lif2", "svm": {"name": "svm1"}, "state": "down", "enabled": True, "location": {"is_home": True}}],
        "/api/network/ethernet/ports": [{"name": "e0c", "node": {"name": nodes[0]["name"]}, "state": "down", "enabled": True, "type": "physical", "mtu": 1500, "broadcast_domain": {"name": "Default"}},
                                        {"name": "e0d", "node": {"name": nodes[0]["name"]}, "state": "up", "enabled": True, "type": "physical", "mtu": 9000 if seed % 2 else 1500, "broadcast_domain": {"name": "Default"}}],
        "/api/network/fc/ports": [{"name": "1a", "node": {"name": nodes[0]["name"]}, "state": "online", "enabled": True, "wwpn": "50:0a:09:81:00:00:00:%02x" % seed, "speed": {"configured": "auto"}},
                                  {"name": "1b", "node": {"name": nodes[0]["name"]}, "state": "offline" if seed % 2 else "online", "enabled": True, "wwpn": "50:0a:09:82:00:00:00:%02x" % seed, "speed": {"configured": "auto"}}],
        "/api/storage/qos/policies": [{"name": "gold", "svm": {"name": "svm0"}, "fixed": {"max_throughput_iops": 10000, "min_throughput_iops": 1000}, "object_count": 10},
                                      {"name": "adaptive-std", "svm": {"name": "svm1"}, "adaptive": {"peak_iops": 512, "expected_iops": 128}, "object_count": 3}],
        "/api/cluster/metrics": [{"iops": {"total": 12000}, "throughput": {"total": 400000000}, "latency": {"total": 650}, "timestamp": "2026-10-22T10:00:00Z"}],
        "/api/cluster/software/history": [{"from_version": "9.13.1P4", "to_version": "9.15.1P7", "state": "successful", "start_time": "2026-03-02T01:00:00Z", "end_time": "2026-03-02T04:10:00Z"}],
        "/api/protocols/nfs/export-policies": [{"name": "default", "svm": {"name": "svm0"}, "rules": [{"index": 1, "clients": [{"match": "0.0.0.0/0"}], "ro_rule": ["sys"], "rw_rule": ["any"], "superuser": ["none"]}]},
                                               {"name": "tight", "svm": {"name": "svm1"}, "rules": [{"index": 1, "clients": [{"match": "192.0.2.0/24"}], "rw_rule": ["sys"], "superuser": ["none"]}]}],
        "/api/storage/shelves": [{"name": "1.0", "model": "NS224", "state": "ok", "serial_number": "SH001", "module_type": "nsm100", "frus": [{"id": "A", "type": "module", "state": "ok", "firmware_version": "0270"}, {"id": "B", "type": "module", "state": "failed", "firmware_version": "0270"}]}],
        "/api/network/ethernet/switches": [{"name": "cs1", "model": "NX3232C", "version": "Cisco NX-OS 9.3(5)", "serial_number": "FOC123", "discovered": True, "role": "cluster", "network": "cluster",
                                            "rcf_version": "RCF NX3232C v1.8", "snmp": {"version": "snmpv3"}, "monitoring": {"enabled": True, "monitored": True}, "address": "192.0.2.50"}],
        "/api/security/ssh": {"ciphers": ["aes256-ctr", "aes128-cbc"], "mac_algorithms": ["hmac-sha2-256"]},
        "/api/support/autosupport/messages": [{"index": 3, "destination": "smtp", "state": "transmission_failed", "generated_on": "2026-10-21T00:00:00Z"}, {"index": 2, "destination": "smtp", "state": "sent_successful", "generated_on": "2026-10-20T00:00:00Z"}],
        "/api/private/cli/storage/raid-options": [{"name": "raid.scrub.enable", "value": "off" if seed % 2 else "on", "node": nodes[0]["name"]}, {"name": "raid.media_scrub.enable", "value": "on", "node": nodes[0]["name"]}],
    }


def _grid_data(seed):
    return {
        "/api/v4/grid/node-health": [{"id": f"n{i}", "name": f"DC1-S{i}", "type": "storage", "severity": "normal" if i != 3 else "major", "state": "connected"} for i in range(1, 6)],
        "/api/v4/grid/alerts": [{"id": "a1", "name": "Low object data storage", "severity": "major", "status": "active", "triggeredAt": "2026-10-21T00:00:00Z", "nodes": ["DC1-S3"]}],
        "/api/v4/grid/license": {"expiryDate": "2099-01-01", "storageCapacityTB": 500, "licenseSerialNumber": "LS-1001"},
        "/api/v4/grid/ntp-servers": ["pool.ntp.org"], "/api/v4/grid/dns-servers": ["192.0.2.2"], "/api/v4/grid/snmp": {"enabled": False},
        "/api/v4/grid/server-certificate": {"expiryDate": "2000-01-01"}, "/api/v4/grid/accounts": [{"id": "t1", "name": "tenant1", "capabilities": ["s3"]}],
        "/api/v4/grid/metric-query": {"resultType": "vector", "result": [{"metric": {"instance": "DC1-S1"}, "value": [1700000000, "70.5"]}]},
        "/api/v4/grid/storage-watermarks": {"softReadOnly": 90}, "/api/v4/grid/audit": {"enabled": True},
        "/api/v4/grid/ilm-policies": [{"name": "Baseline", "state": "active"}], "/api/v4/grid/ilm-rules": [{"name": "2 copies"}, {"name": "EC 2+1"}],
        "/api/v4/grid/identity-source": {"type": "ldap", "hostname": "dc.example.com"},
        "/api/v4/grid/config/product-version": {"productVersion": "11.8.0.1"},
        "/api/v4/grid/health/topology": {"id": "g1", "name": "Demo Grid", "type": "Grid"},
    }


def _eseries_data(seed):
    r = random.Random(seed + 3000)
    pools = [{"label": f"Pool_{i}", "raidLevel": "raidDiskPool", "totalRaidedSpace": str(100 * TB), "freeSpace": str(int(100 * TB * (0.08 if i == seed % 2 else 0.4))),
              "usedSpace": str(int(100 * TB * (0.92 if i == seed % 2 else 0.6))), "state": "complete"} for i in range(2)]
    drives = [{"driveRef": f"d{i}", "status": "optimal" if i != 5 else "failed", "driveMediaType": "ssd", "productID": "X371", "firmwareVersion": "NA01" if i % 4 else "NA02", "physicalLocation": {"slot": i, "trayRef": "t1"}} for i in range(24)]
    return {
        "/devmgr/v2/storage-systems/1": {"id": "1", "name": f"eseries-sim-{seed:02d}", "status": "optimal", "model": "2824", "fwVersion": "08.90.00.00", "nvsramVersion": "N2824-890834-D01", "bootTime": "2026-10-01T06:30:00.000Z", "unconfiguredSpace": str(2 * TB), "chassisSerialNumber": f"SX{seed:06d}"},
        "/devmgr/v2/storage-systems/1/controllers": [{"controllerRef": "c1", "label": "A", "status": "optimal", "modelName": "2824", "appVersion": "08.90.00.00", "bootVersion": "08.90.00.10", "nvsramVersion": "N2824-890834-D01"},
                                                      {"controllerRef": "c2", "label": "B", "status": "optimal" if seed % 2 else "offline", "modelName": "2824"}],
        "/devmgr/v2/storage-systems/1/drives": drives, "/devmgr/v2/storage-systems/1/storage-pools": pools,
        "/devmgr/v2/storage-systems/1/volumes": [{"label": f"vol{i}", "capacity": str(r.randint(1, 20) * TB // 10)} for i in range(12)],
        "/devmgr/v2/storage-systems/1/hosts": [{"label": f"host{i}"} for i in range(4)],
        "/devmgr/v2/storage-systems/1/failures": [{"failureType": "failedDrive", "objectType": "drive", "failureText": "Drive in slot 5 failed"}],
        "/devmgr/v2/storage-systems/1/hardware-inventory": {"trays": [{"trayRef": "t1"}]},
        "/devmgr/v2/device-asup": {"asupCapable": True, "asupEnabled": True, "onDemandEnabled": True, "remoteDiagsEnabled": False, "destinationAddress": "https://support.example.invalid"},
    }


def _pure1_data(seed):
    arrays = [{"id": f"id-fa-{seed}", "name": f"fa-cloud-{seed}", "model": "FA-X70R3", "os": "Purity//FA", "version": "6.5.10", "fqdn": f"fa-cloud-{seed}.example.com"},
              {"id": f"id-fb-{seed}", "name": f"fb-cloud-{seed}", "model": "FB-S500", "os": "Purity//FB", "version": "4.4.2", "fqdn": ""}]
    t = 1700000000000
    tb = 1024 ** 4
    day = 86400000
    hist = [{"name": "array_total_capacity", "resources": [{"id": arrays[0]["id"], "name": arrays[0]["name"]}], "data": [[t - 2 * day, 100 * tb], [t - day, 100 * tb], [t, 100 * tb], [t + 3600000, 100 * tb]]},
            {"name": "array_total_used", "resources": [{"id": arrays[0]["id"], "name": arrays[0]["name"]}], "data": [[t - 2 * day, 88 * tb], [t - day, 89 * tb], [t, 90 * tb], [t + 3600000, 92 * tb]]},
            {"name": "array_total_capacity", "resources": [{"id": arrays[1]["id"], "name": arrays[1]["name"]}], "data": [[t, 500 * tb]]}]
    alerts = [{"id": 1, "severity": "critical", "state": "open", "summary": "Fan failed", "component_name": "CH0.FAN1", "created": t, "context": {"id": arrays[0]["id"], "name": arrays[0]["name"]}},
              {"id": 2, "severity": "warning", "state": "open", "summary": "Capacity above 80%", "component_name": "array", "created": t, "context": {"id": arrays[1]["id"], "name": arrays[1]["name"]}}]
    contracts = [{"resource": {"id": arrays[0]["id"], "name": arrays[0]["name"]}, "start_date": t - 700 * day, "end_date": t + 40 * day, "description": "Evergreen Gold"}]
    return {"arrays": arrays, "alerts": alerts, "metrics": [{"name": "array_total_capacity"}, {"name": "array_total_used"}], "metrics/history": hist, "arrays/support-contracts": contracts}


class Sim:
    def __init__(self, kind="fa", token="good-token", seed=1, fail=None, versions=None):
        self.kind, self.token, self.seed, self.fail = kind, token, seed, dict(fail or {})
        self.data = {"fa": _fa_data, "fb": _fb_data, "ontap": _ontap_data, "grid": _grid_data, "eseries": _eseries_data, "pure1": _pure1_data}[kind](seed)
        self.app_id = "pure1:apikey:demo"
        self.user, self.password = "readonly", "good-pass"   # ONTAP and StorageGRID sign in with these
        self.versions = versions or (["1.0", "1.17", "2.0", "2.4", "2.38"] if kind == "fa" else ["1.0", "1.12", "2.0", "2.9", "2.17"])
        if self.fail.get("oldapi"):
            self.versions = ["1.0", "1.9", "1.17"]
        self.sessions, self.requests, self.log = set(), 0, []
        self._count = {}
        self.httpd = self.thread = None
        self._last_body = None
        self.lock = threading.Lock()

    @property
    def port(self):
        return self.httpd.server_address[1]

    def start(self):
        sim = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, status, body=None, headers=None, raw=None):
                data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def _handle(self, method):
                u = urlsplit(self.path)
                path, q = u.path, parse_qs(u.query)
                with sim.lock:
                    sim.requests += 1
                    n = sim.requests
                    sim.log.append((method, path))
                if sim.fail.get("slow"):
                    time.sleep(float(sim.fail["slow"]))
                if sim.fail.get("ratelimit") and n <= int(sim.fail["ratelimit"]):
                    return self._send(429, {"errors": [{"message": "slow down"}]}, {"Retry-After": "0"})
                if sim.fail.get("flaky") and random.random() < float(sim.fail["flaky"]):
                    return self._send(500, {"errors": [{"message": "internal error"}]})
                if sim.kind in ("ontap", "eseries"):
                    return self._ontap(method, path, q)
                if sim.kind == "grid":
                    return self._grid(method, path, q)
                if sim.kind == "pure1":
                    return self._pure1(method, path, q)
                if path == "/api/api_version":
                    return self._send(200, {"version": sim.versions} if sim.kind == "fa" else {"versions": sim.versions})
                login_ok = (sim.kind == "fa" and path.startswith("/api/2.") and path.endswith("/login")) or (sim.kind == "fb" and path == "/api/login")
                if method == "POST" and path.endswith("/login") and not login_ok:
                    return self._send(404, {"errors": [{"message": "not found"}]})
                if method == "POST" and login_ok:
                    if sim.fail.get("auth") or self.headers.get("api-token") != sim.token:
                        return self._send(401, {"errors": [{"message": "invalid token"}]})
                    s = f"S-{random.randrange(10 ** 9)}"
                    with sim.lock:
                        sim.sessions.add(s)
                        sim._count[s] = 0
                    return self._send(200, {"items": [{"username": "readonly"}]}, {"x-auth-token": s})
                if method == "POST" and path.endswith("/logout"):
                    sim.sessions.discard(self.headers.get("x-auth-token"))
                    return self._send(200, {})
                tok = self.headers.get("x-auth-token")
                if tok not in sim.sessions:
                    return self._send(401, {"errors": [{"message": "session expired"}]})
                if sim.fail.get("expire"):
                    with sim.lock:
                        sim._count[tok] = sim._count.get(tok, 0) + 1
                        if sim._count[tok] > int(sim.fail["expire"]):
                            sim.sessions.discard(tok)
                            return self._send(401, {"errors": [{"message": "session expired"}]})
                prefix = "/api/" + (sim.versions[-1] if sim.versions else "2.0") + "/"
                if not path.startswith("/api/2."):
                    return self._send(404, {"errors": [{"message": "no such version"}]})
                ep = path.split("/", 3)[3] if path.count("/") >= 3 else ""
                if ep in sim.fail.get("missing", ()):
                    return self._send(404, {"errors": [{"message": "no such endpoint"}]})
                if ep in sim.fail.get("server_error", ()):
                    return self._send(500, {"errors": [{"message": "internal error"}]})
                if ep in sim.fail.get("bad_json", ()):
                    return self._send(200, raw=b"<html>not json</html>")
                if ep not in sim.data:
                    return self._send(404, {"errors": [{"message": "no such endpoint"}]})
                items = sim.data[ep]
                if ep == "arrays/space" and q.get("resolution"):    # a daily history: the same array, growing
                    base, now_ = items[0], int(time.time() * 1000)
                    items = [dict(base, time=now_ - (29 - d) * 86400000, space=dict(base["space"], total_physical=int(base["space"]["total_physical"] * (1 - 0.004 * (29 - d))))) for d in range(30)]
                lim = int(q.get("limit", [len(items) or 1])[0])
                per = int(sim.fail.get("pages") or lim)
                per = max(1, min(per, lim))
                start = int(q.get("continuation_token", ["0"])[0] or 0)
                chunk = items[start:start + per]
                more = start + per < len(items)
                body = {"items": chunk, "total_item_count": len(items), "more_items_remaining": more}
                if more:
                    body["continuation_token"] = str(start + per)
                return self._send(200, body)

            def _basic_ok(self):
                import base64
                h = self.headers.get("Authorization", "")
                return h == "Basic " + base64.b64encode(f"{sim.user}:{sim.password}".encode()).decode()

            def _ontap(self, method, path, q):
                if sim.fail.get("auth") or not self._basic_ok():
                    return self._send(401, {"error": {"message": "Authentication failed", "code": "6"}})
                key = path
                if key in sim.fail.get("forbidden", ()):
                    return self._send(403, {"error": {"message": "not authorized for that command", "code": "6691623"}})
                if key in sim.fail.get("missing", ()) or key not in sim.data:
                    return self._send(404, {"error": {"message": "entry doesn't exist", "code": "4"}})
                if key in sim.fail.get("server_error", ()):
                    return self._send(500, {"error": {"message": "internal error"}})
                d = sim.data[key]
                if not isinstance(d, list) or sim.kind == "eseries":   # SANtricity answers plain JSON arrays, ONTAP answers {"records": [...]}
                    return self._send(200, d)
                per = int(sim.fail.get("pages") or q.get("max_records", [len(d) or 1])[0])
                start = int(q.get("start", ["0"])[0])
                chunk = d[start:start + per]
                body = {"records": chunk, "num_records": len(chunk)}
                if start + per < len(d):
                    body["_links"] = {"next": {"href": f"{path}?max_records={per}&start={start + per}"}}
                return self._send(200, body)

            def _pure1(self, method, path, q):
                import base64 as _b
                if method == "POST" and path == "/oauth2/1.0/token":
                    form = parse_qs((sim._last_raw or b"").decode())
                    try:
                        p = form["subject_token"][0].split(".")
                        pay = json.loads(_b.urlsafe_b64decode(p[1] + "=" * (-len(p[1]) % 4)))
                        ok = len(p) == 3 and pay.get("iss") == sim.app_id and form.get("grant_type", [""])[0].endswith("token-exchange")
                    except Exception:
                        ok = False
                    if sim.fail.get("auth") or not ok:
                        return self._send(400, {"error": "invalid_request"})
                    tok = f"P1-{random.randrange(10 ** 9)}"
                    sim.sessions.add(tok)
                    return self._send(200, {"access_token": tok, "token_type": "Bearer", "expires_in": 3600})
                if self.headers.get("Authorization", "")[7:] not in sim.sessions:
                    return self._send(401, {"message": "unauthorized"})
                ep = path[len("/api/1.latest/"):] if path.startswith("/api/1.latest/") else None
                if ep is None or ep in sim.fail.get("missing", ()) or ep not in sim.data:
                    return self._send(404, {"message": "not found"})
                if ep in sim.fail.get("server_error", ()):
                    return self._send(500, {"message": "error"})
                items = sim.data[ep]
                per = int(sim.fail.get("pages") or (len(items) or 1))
                start = int(q.get("continuation_token", ["0"])[0] or 0)
                body = {"items": items[start:start + per], "total_item_count": len(items), "continuation_token": str(start + per) if start + per < len(items) else None}
                return self._send(200, body)

            def _grid(self, method, path, q):
                if method == "POST" and path.endswith("/authorize"):
                    import json as _j
                    n = int(self.headers.get("Content-Length") or 0)
                    # the body was already consumed by do_POST; credentials are checked against the stored values
                    ok = sim._last_body and sim._last_body.get("username") == sim.user and sim._last_body.get("password") == sim.password
                    if sim.fail.get("auth") or not ok:
                        return self._send(401, {"status": "error", "message": {"text": "Invalid credentials"}})
                    if path.startswith("/api/v4/") and sim.fail.get("only_v3"):
                        return self._send(404, {"status": "error"})
                    tok = f"G-{random.randrange(10 ** 9)}"
                    sim.sessions.add(tok)
                    return self._send(200, {"status": "success", "apiVersion": "4.0", "data": tok})
                if self.headers.get("Authorization", "")[7:] not in sim.sessions:
                    return self._send(401, {"status": "error", "message": {"text": "unauthorized"}})
                path = path.replace("/api/v3/", "/api/v4/", 1)
                if path == "/api/v4/grid/metric-query":
                    qn = (q.get("query") or [""])[0]
                    vals = {"storagegrid_storage_utilization_data_bytes": [70.5, 42.0, 91.0], "storagegrid_storage_utilization_usable_space_bytes": [20.0, 28.0, 4.0],
                            "storagegrid_storage_utilization_total_space_bytes": [100.0, 80.0, 100.0], "storagegrid_storage_utilization_metadata_bytes": [0.5, 0.4, 0.6], "storagegrid_node_cpu_utilization_percentage": [20, 30, 85]}.get(qn)
                    if vals is None:
                        return self._send(404, {"status": "error"})
                    res = [{"metric": {"instance": f"DC1-S{i + 1}"}, "value": [1700000000, str(v * 10 ** 12 if "bytes" in qn else v)]} for i, v in enumerate(vals)]
                    return self._send(200, {"status": "success", "data": {"resultType": "vector", "result": res}})
                if path in sim.fail.get("missing", ()) or path not in sim.data:
                    return self._send(404, {"status": "error", "message": {"text": "not found"}})
                if path in sim.fail.get("server_error", ()):
                    return self._send(500, {"status": "error"})
                return self._send(200, {"status": "success", "apiVersion": "4.0", "data": sim.data[path]})

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                sim._last_body = None
                sim._last_raw = b""
                if n:
                    raw = self.rfile.read(n)
                    sim._last_raw = raw
                    try:
                        sim._last_body = json.loads(raw.decode("utf-8"))
                    except ValueError:
                        sim._last_body = None
                self._handle("POST")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()


if __name__ == "__main__":
    s = Sim(sys.argv[1] if len(sys.argv) > 1 else "fa")
    s.start()
    print("simulated", s.kind, "on", s.url, "token", s.token)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        s.stop()
