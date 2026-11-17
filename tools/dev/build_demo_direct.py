"""Build the demo data for direct collection and Pure1: reference/demo/direct_demo.json.

    python tools/dev/build_demo_direct.py [fleet.json]

The demo has no real hardware behind it. Each demo system gets raw answers shaped like the real ones (taken from the simulators in direct_sim.py, then
changed per profile: models, releases, fill levels, faults), and those answers go through the SAME normalisers the real collectors use, so the reports
show what a real read would show. The demo estate has four kinds of system:
  direct only   a Pure array or NetApp system read on its own management address
  Pure1 only    a Pure array that only the Pure1 cloud reports on
  both          a Pure array read directly and also listed in Pure1 (the report shows it once)
  NetApp        the existing demo NetApp clusters, most of them with a direct read beside Active IQ, some not onboarded or failing
The NetApp part needs the list of demo clusters (name, platform, release, serials), dumped from the demo fleet in the page as fleet.json.
All names, addresses and serials are made up (example.com, documentation address ranges).
"""
import json
import os
import random
import re
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)
import direct_sim as sim          # noqa: E402
import direct_pure as dp          # noqa: E402
import direct_pure1 as p1         # noqa: E402
import direct_ontap as do         # noqa: E402
import direct_santricity as ds    # noqa: E402
import direct_storagegrid as dg   # noqa: E402
import pure_library as pl         # noqa: E402

TB = 10 ** 12
NOW_MS = int(datetime.now(timezone.utc).timestamp() * 1000)
DAY = 86400000
EXAMPLE = "example.com"


# ── the further facts (tools/direct_extra.py) ───────────────────────────────────────────────────────────────────────────
def pure_extra_raw(p, seed, payload):
    """What an array of this profile would answer on the optional endpoints. Older releases answer less, so their reports have fewer sections."""
    name, kind, cust, site, model, rel, cap, used_pct, growth, via, f = p
    r = random.Random(seed * 7)
    old = bool(f.get("old_api") or f.get("old_release"))
    fa = kind == "fa"
    raw = {}
    if not old:
        raw["support"] = [{"phone_home_enabled": not f.get("no_phone_home", r.random() < .12), "remote_assist_active": r.random() < .1, "proxy": ""}]
        syslog = r.random() < .65
        raw["syslog"] = [{"name": "syslog0", "uri": "tcp://logs.%s:514" % EXAMPLE}] if syslog else []
        raw["smtp"] = [{"name": "smtp", "relay_host": "mail." + EXAMPLE}] if r.random() < .6 else []
        raw["alert_watchers"] = [{"name": "storage-ops-team", "enabled": True, "minimum_notification_severity": "warning"}] if r.random() < .75 else []
        raw["snmp"] = [{"name": "nms", "host": "nms." + EXAMPLE, "version": "v3"}] if r.random() < .4 else []
        raw["policies"] = [{"name": "snap-hourly", "enabled": True, "rules": [{"every": 3600000, "keep_for": 86400000 * 2}]}, {"name": "snap-daily", "enabled": r.random() < .9, "rules": [{"every": 86400000, "keep_for": 86400000 * 14}]}] if r.random() < .8 else []
        raw["admin_settings"] = [{"min_password_length": r.choice([8, 8, 12, 14]), "lockout_duration": r.choice([0, 900000, 1800000])}]
        if fa:
            raw["kmip"] = [{"name": "kmip0"}] if r.random() < .35 else []
        if not f.get("no_repl"):
            lag = r.choice([2500, 8000, 45000, 600000]) if r.random() > .15 else 7200000
            if fa and f.get("pods"):
                raw["replica_links"] = [{"local_pod": {"name": "pod-prod"}, "remote_pod": {"name": "pod-prod"}, "remotes": [{"name": name.replace("-01", "-02")}], "status": "replicating", "lag": {"msec": lag}}]
            elif not fa:
                raw["replica_links"] = [{"local_file_system": {"name": "fs-data"}, "remote": {"name": name.replace("-01", "-dr")}, "status": "replicating" if r.random() > .2 else "unhealthy", "lag": {"msec": lag}}]
    # the array's own space history: growth by day with a little noise, ending at today's figure
    capb, usedb = cap * 1024 ** 4, cap * 1024 ** 4 * used_pct / 100
    hist = []
    for d in range(90, -1, -1):
        u = max(0.02 * usedb, usedb - growth * 1024 ** 4 * d / 30.0) * (1 + r.uniform(-.003, .003))
        hist.append({"time": ts(d), "capacity": capb, "space": {"total_physical": int(u)}})
    raw["space_history"] = hist
    return raw


def add_pure_extra(payload, p, seed):
    import direct_extra as dx
    fa = p[1] == "fa"
    raw = pure_extra_raw(p, seed, payload)
    ex, more = dx.normalise_pure(raw, fa, payload["capacity"])
    if ex:
        payload["extra"] = ex
    payload["findings"] = payload["findings"] + more


def add_pure_analysis(payload, raw, p, seed):
    """The deeper Pure analysis (tools/direct_pure_analysis.py) from the same simulated answers: host paths, SafeMode, snapshot freshness, space held, settings."""
    import direct_pure_analysis as da
    name, kind, cust, site, model, rel, cap, used_pct, growth, via, f = p
    if f.get("old_api") or f.get("old_release"):
        return
    fa = kind == "fa"
    extra = pure_extra_raw(p, seed, payload)
    if fa:
        for k, ep in (("pg_snapshots", "protection-group-snapshots"), ("pg_members", "protection-groups/volumes"), ("policy_members", "policies/members"), ("subscriptions", "subscriptions"),
                      ("subscription_assets", "subscription-assets"), ("maintenance", "maintenance-windows"), ("vol_perf", "volumes/performance"), ("tls_policies", "policies/tls"),
                      ("password_policy", "policies/password"), ("api_clients", "api-clients")):
            extra[k] = raw.get(ep, [])
    else:
        for k, ep in (("fs_snapshots", "file-system-snapshots"), ("quotas_users", "quotas/users"), ("quotas_groups", "quotas/groups"), ("access_keys", "object-store-access-keys")):
            extra[k] = raw.get(ep, [])
    analysis, more = da.analyse(raw, fa, payload, extra, now_ms=NOW_MS)
    if analysis:
        payload["analysis"] = analysis
    payload["findings"] = payload["findings"] + more


def _up_start(rng):
    """A start time in January to March 2026 (the same two random draws as before); the end time is the same day, so an upgrade never ends before it starts."""
    m, d = rng.randint(1, 8), rng.randint(0, 9)
    _up_start.last = "2026-0%d-1%dT01:00:00Z" % ((m - 1) % 3 + 1, d)
    return _up_start.last


def ontap_extra_raw(cl, nodes, rng):
    ver = nodes[0]["ver"] or "9.15.1"
    prev = re.sub(r"9\.(\d+)", lambda m: "9." + str(max(5, int(m.group(1)) - 2)), ver)
    raw = {"sw_history": [{"from_version": prev, "to_version": ver, "state": "successful", "start_time": _up_start(rng), "end_time": _up_start.last.replace("T01:00:00Z", "T04:10:00Z")}]}
    pols = []
    for i in range(rng.randint(2, 5)):
        wide = rng.random() < .22
        pols.append({"name": "pol%d" % i, "svm": {"name": "svm%d" % (i % 3)}, "rules": [{"index": 1, "clients": [{"match": "0.0.0.0/0" if wide else "192.0.2.%d/32" % (10 + i)}], "ro_rule": ["sys"], "rw_rule": ["any" if wide else "sys"], "superuser": ["none"]}]})
    raw["export_policies"] = pols
    def shelf(i):
        model = rng.choice(["NS224", "DS224C", "DS460C"])
        return {"name": "1.%d" % i, "model": model, "module_type": "nsm100" if model == "NS224" else "iom12", "state": "ok", "serial_number": "SH%03d%d" % (rng.randint(100, 999), i),
                "disk_count": 24, "frus": [{"type": "module", "id": m, "state": "failed" if rng.random() < .04 else "ok", "firmware_version": rng.choice(["0270", "0280", "0240"])} for m in "AB"]
                + [{"type": "psu", "id": p, "state": "ok"} for p in "12"]}
    raw["shelves"] = [shelf(i) for i in range(rng.randint(1, 4))]
    raw["auto_update"] = {"enabled": sum(map(ord, cl)) % 10 < 7}      # from the cluster name, so the random stream of the rest of the demo does not move
    raw["switches"] = [{"name": "cs%d" % (i + 1), "model": rng.choice(["NX3232C", "BES-53248", "SN2100"]), "software_version": rng.choice(["Cisco NX-OS 9.3(5)", "EFOS 3.4.4.6", "Cumulus 5.4"]), "serial_number": "FOC%06d" % rng.randint(1, 999999), "discovered": True} for i in range(2)]
    raw["ssh"] = {"ciphers": ["aes256-ctr", "aes192-ctr"] + (["aes128-cbc"] if rng.random() < .3 else []), "mac_algorithms": ["hmac-sha2-256"]}
    raw["asup_messages"] = [{"index": 5, "destination": "https", "state": "transmission_failed" if rng.random() < .12 else "sent_successful", "generated_on": "2026-10-21T00:00:00Z"}, {"index": 4, "destination": "https", "state": "sent_successful", "generated_on": "2026-10-20T00:00:00Z"}]
    return raw


def add_ontap_extra(payload, cl, nodes, rng):
    import direct_extra as dx
    if rng.random() < .15:       # a read-only role that cannot see these endpoints, or an older release
        return
    ex, more = dx.normalise_ontap(ontap_extra_raw(cl, nodes, rng))
    if ex:
        payload["extra"] = ex
    payload["findings"] = payload["findings"] + more


def grid_extra(payload, rng):
    import direct_extra as dx
    ex, _m = dx.normalise_grid({"ilm_policies": [{"name": "Baseline 2 copies", "state": "active"}, {"name": "Proposed EC", "state": "proposed"}], "ilm_rules": [{"name": "r%d" % i} for i in range(rng.randint(2, 6))],
                                "identity_source": {"type": rng.choice(["ldap", "ad", "ldap"]), "hostname": "dc.%s" % EXAMPLE}})
    if ex:
        payload["extra"] = ex


# ── the Pure estate ─────────────────────────────────────────────────────────────────────────────────────────────────
# name, kind (fa|fb), customer, site, model, release, capacity TB, used %, growth TB / month, via, faults
SITE_TZ = {"Denver": "America/Denver", "Dallas": "America/Chicago", "Amsterdam": "Europe/Amsterdam", "Johannesburg": "Africa/Johannesburg", "Boston": "America/New_York", "New York": "America/New_York",
           "London": "Europe/London", "Sydney": "Australia/Sydney", "Seattle": "America/Los_Angeles", "Dublin": "Europe/Dublin", "Singapore": "Asia/Singapore"}

PURE = [
    ("fa-prod-den-01", "fa", "Harbourview Distribution", "Denver", "FA-XL170R4", "6.7.2", 400, 71, 4.1, "both", {"alerts": 1, "pods": 1}),
    ("fa-prod-den-02", "fa", "Harbourview Distribution", "Denver", "FA-X90R4", "6.6.10", 220, 88, 3.2, "direct", {"alerts": 2, "no_repl": 1}),
    ("fa-dr-ams-01", "fa", "Harbourview Distribution", "Amsterdam", "FA-X50R3", "6.3.15", 100, 52, 0.6, "direct", {"old_api": 1, "cert_expired": 1}),
    ("fa-vdi-bos-01", "fa", "Global Bank Corp", "Boston", "FA-X70R3", "6.5.8", 150, 93, 2.4, "direct", {"alerts": 3, "bad_drive": 1, "capacity_warning": 1}),
    ("fa-core-nyc-01", "fa", "Global Bank Corp", "New York", "FA-XL130R3", "6.7.1", 600, 64, 5.5, "both", {"pods": 1, "mediator_down": 1}),
    ("fa-core-nyc-02", "fa", "Global Bank Corp", "New York", "FA-XL130R3", "6.7.1", 600, 66, 5.8, "both", {"pods": 1}),
    ("fa-trading-ldn-01", "fa", "Global Bank Corp", "London", "FA-X90R4", "6.8.0", 300, 47, 1.9, "pure1", {"alerts": 1}),
    ("fa-cx-syd-01", "fa", "Apex Retail Group", "Sydney", "FA-C60R3", "6.4.10", 500, 78, 6.2, "direct", {"no_pg": 1, "ds_off": 1}),
    ("fa-pos-syd-02", "fa", "Apex Retail Group", "Sydney", "FA-C40R4", "6.6.3", 250, 59, 2.1, "pure1", {}),
    ("fa-edge-lon-01", "fa", "Apex Retail Group", "London", "FA-X20R3", "6.1.18", 40, 61, 0.5, "pure1", {"old_release": 1, "alerts": 2}),
    ("fa-eng-sea-01", "fa", "MediaStream Inc", "Seattle", "FA-X50R4", "6.7.0", 120, 82, 2.0, "both", {"alerts": 1}),
    ("fa-render-dal-01", "fa", "MediaStream Inc", "Dallas", "FA-XL170R4", "6.7.2", 450, 91, 6.9, "direct", {"capacity_warning": 1, "bad_hw": 1}),
    ("fa-ml-dub-01", "fa", "AutoDrive Labs", "Dublin", "FA-XL130R4", "6.8.1", 800, 55, 9.5, "pure1", {}),
    ("fa-sim-sin-01", "fa", "AutoDrive Labs", "Singapore", "FA-X70R4", "6.7.1", 180, 69, 3.3, "both", {"alerts": 1, "no_repl": 1}),
    ("fa-hos-ams-01", "fa", "HealthCare Solutions Inc", "Amsterdam", "FA-X50R3", "6.5.1", 90, 74, 1.1, "direct", {"no_repl": 1, "cert_expired": 1, "tokens": 1}),
    ("fa-pacs-lon-01", "fa", "HealthCare Solutions Inc", "London", "FA-C60R3", "6.6.10", 300, 83, 3.6, "direct", {"alerts": 1}),
    ("fb-arch-bos-01", "fb", "Global Bank Corp", "Boston", "FB-S500", "4.5.6", 1200, 72, 12, "direct", {"alerts": 1}),
    ("fb-data-nyc-01", "fb", "Global Bank Corp", "New York", "FB-E", "4.4.2", 2400, 86, 22, "both", {"bad_blade": 1}),
    ("fb-lake-syd-01", "fb", "Apex Retail Group", "Sydney", "FB-S200", "4.1.9", 800, 94, 15, "direct", {"capacity_warning": 1, "alerts": 2, "old_release": 1}),
    ("fb-ml-dub-01", "fb", "AutoDrive Labs", "Dublin", "FB-S500", "4.5.6", 1800, 58, 30, "pure1", {}),
    ("fb-video-sea-01", "fb", "MediaStream Inc", "Seattle", "FB-E", "4.5.6", 3000, 77, 25, "both", {"alerts": 1}),
    ("fb-rsch-ams-01", "fb", "HealthCare Solutions Inc", "Amsterdam", "FB-S200", "4.3.1", 700, 63, 6, "pure1", {"alerts": 1}),
]
# Pure1 accounts (one source each): name -> customer. Unreached direct sources: label, kind, customer, site, error
PURE1_ACCOUNTS = {"Global Bank Corp": "pure1-global-bank", "Apex Retail Group": "pure1-apex-retail", "MediaStream Inc": "pure1-mediastream",
                  "AutoDrive Labs": "pure1-autodrive", "HealthCare Solutions Inc": "pure1-healthcare", "Harbourview Distribution": "pure1-harbourview"}
PURE_UNREACHED = [("fa-lab-bos-09", "pure", "Global Bank Corp", "Boston", "timeout", "No answer from fa-lab-bos-09.example.com in 30 s"),
                  ("fb-test-ams-03", "pure", "HealthCare Solutions Inc", "Amsterdam", "certificate", "Certificate is not trusted (self-signed)"),
                  ("fa-new-dal-02", "pure", "MediaStream Inc", "Dallas", None, None)]


def ts(days_ago=0):
    return NOW_MS - int(days_ago * DAY)


def fa_raw(p, seed):
    name, kind, cust, site, model, rel, cap, used_pct, growth, via, f = p
    fa = kind == "fa"
    raw = sim._fa_data(seed) if fa else sim._fb_data(seed)
    r = random.Random(seed)
    capb, usedb = int(cap * 1024 ** 4), int(cap * 1024 ** 4 * used_pct / 100)
    a = raw["arrays"][0]
    a.update(name=name, version=rel, model=model, id=("fa-%08d" if fa else "fb-%08d") % seed, capacity=capb)
    if site in SITE_TZ:
        a["time_zone"] = SITE_TZ[site]
    sp = raw["arrays/space"][0]
    sp["capacity"] = capb
    s = sp["space"]
    s.update(total_physical=usedb, unique=int(usedb * .78), total_provisioned=int(usedb * r.uniform(3, 6)), virtual=int(usedb * r.uniform(3.5, 7)), snapshots=int(usedb * r.uniform(.04, .16)),
             data_reduction=round(r.uniform(2.1, 6.8) if fa else r.uniform(1.4, 3.2), 1))
    s["total_reduction"] = round(s["data_reduction"] * r.uniform(1.4, 2.1), 1)
    pf = raw["arrays/performance"][0]
    busy = r.uniform(.2, 1.6)
    pf.update(reads_per_sec=int(14000 * busy), writes_per_sec=int(6000 * busy), usec_per_read_op=int(r.uniform(180, 520) * (1.8 if f.get("capacity_warning") else 1)),
              usec_per_write_op=int(r.uniform(240, 700) * (1.8 if f.get("capacity_warning") else 1)))
    raw["alerts"] = [{"id": 500 + i, "name": n, "severity": sv, "state": "open", "summary": m, "component_name": c, "created": ts(r.randint(0, 20)), "code": 30 + i} for i, (n, sv, m, c) in enumerate(
        ([("array-capacity", "warning", f"Array capacity is at {used_pct}%", "array")] if f.get("capacity_warning") else []) +
        ([("hardware-component-failed", "critical", "Power supply CH0.PWR1 is not present", "CH0.PWR1")] if f.get("bad_hw") else []) +
        ([("replication-lag", "warning", "Replication to the DR array is behind its target", "pg-daily")] if f.get("alerts", 0) >= 2 and fa else []) +
        ([("blade-offline", "critical", "Blade CH1.FB3 is unhealthy", "CH1.FB3")] if f.get("bad_blade") else []) +
        ([("array-connection", "info", "Remote array connection renewed", "array")] * max(0, f.get("alerts", 0) - 1 if f.get("alerts", 0) < 3 else 1))[: f.get("alerts", 0)])]
    if not f.get("alerts") and not f.get("capacity_warning") and not f.get("bad_hw") and not f.get("bad_blade"):
        raw["alerts"] = []
    if fa:
        raw["drives"] = [{"name": f"CH0.BAY{i}", "status": "unhealthy" if (f.get("bad_drive") and i == 3) else "healthy", "capacity": 4 * TB, "type": "SSD"} for i in range(r.choice([10, 20, 24]))]
        _ports = [h for h in raw.get("hardware", []) if str(h.get("type", "")).endswith("_port")]
        raw["hardware"] = [{"name": n, "type": t, "status": "critical" if (f.get("bad_hw") and n == "CH0.PWR1") else "ok", "serial": f"PS{seed}{i:03d}"} for i, (n, t) in enumerate(
            [("CH0.FAN0", "fan"), ("CH0.FAN1", "fan"), ("CH0.PWR0", "power_supply"), ("CH0.PWR1", "power_supply")])] + _ports
        raw["controllers"] = [{"name": "CT0", "mode": "primary", "model": model, "status": "ready", "version": rel}, {"name": "CT1", "mode": "secondary", "model": model, "status": "ready", "version": rel}]
        raw["hosts"] = raw["hosts"][: r.choice([4, 6])] + [{"name": f"db-{i:02d}", "personality": "oracle-vm-server", "iqns": [], "wwns": [f"21:00:00:24:ff:{seed:02x}:00:{i:02x}"], "host_group": None} for i in range(r.randint(2, 9))]
        raw["pods"] = raw["pods"] if f.get("pods") else []
        if f.get("pods") and f.get("mediator_down"):
            raw["pods"][0]["mediator_status"] = "unreachable"
        if f.get("no_repl"):
            raw["array-connections"], raw["protection-groups"] = [], raw["protection-groups"][:1]
        if f.get("no_pg"):
            raw["protection-groups"] = []
        if f.get("ds_off"):
            raw["directory-services"] = [{"name": "management", "enabled": False, "uris": []}]
        else:
            raw["directory-services"] = [{"name": "management", "enabled": True, "uris": ["ldaps://dc01." + EXAMPLE]}]
        raw["array-connections"] = raw["array-connections"] if not f.get("no_repl") else []
    else:
        raw["blades"] = [{"name": f"CH1.FB{i}", "status": "unhealthy" if (f.get("bad_blade") and i == 3) else "healthy", "raw_capacity": 52 * TB, "target": f"CH1.FB{i}"} for i in range(1, r.choice([8, 10, 15]))]
    if f.get("cert_expired"):
        raw["certificates"] = [{"name": "management", "status": "self-signed", "valid_to": ts(40), "common_name": name}]
    else:
        raw["certificates"] = [{"name": "management", "status": "imported" if seed % 2 else "self-signed", "valid_to": ts(-r.randint(90, 600)), "common_name": name + "." + EXAMPLE}]
    if f.get("tokens"):
        raw["admins"] = [{"name": "pureuser", "role": {"name": "array_admin"}, "api_token": {"created_at": ts(900), "expires_at": None}, "is_local": True},
                         {"name": "svc-backup", "role": {"name": "array_admin"}, "api_token": {"created_at": ts(700), "expires_at": None}, "is_local": True}]
    return raw, kind


def history_for(summary_used, summary_cap, growth, days=120, noise=0.004, seed=1):
    """Daily summary rows (oldest first) ending at today, with the array growing by `growth` TB per month."""
    r = random.Random(seed)
    out = []
    for d in range(days, -1, -1):
        used = max(0.1, summary_used - growth * d / 30.0) * (1 + r.uniform(-noise, noise))
        row = {"ago": d, "used_tb": round(used, 2), "capacity_tb": round(summary_cap, 2), "used_pct": round(100 * used / summary_cap, 1)}
        out.append(row)
    return out


def build_pure(libdir):
    src, fleet, results = [], [], []
    nid = [100]

    def next_id():
        nid[0] += 1
        return nid[0]
    direct_ids = {}
    for i, p in enumerate(PURE):
        name, kind, cust, site, model, rel, cap, used_pct, growth, via, f = p
        if via in ("direct", "both"):
            raw, k = fa_raw(p, 10 + i)
            payload = dp.normalise(raw, "flasharray" if k == "fa" else "flashblade", "2.38" if k == "fa" else "2.12", now_ms=NOW_MS)
            if f.get("old_api"):
                payload["identity"]["rest_version"] = "2.4"
            payload.setdefault("endpoint_errors", {})
            if f.get("old_api") or f.get("old_release"):
                payload["endpoint_errors"] = {"hardware": {"kind": "not-supported", "detail": "not in this Purity release"}}
            add_pure_extra(payload, p, 10 + i)
            add_pure_analysis(payload, raw, p, 10 + i)
            pl.enrich(payload, libdir)
            sid = next_id()
            direct_ids[name] = sid
            partial = bool(payload["endpoint_errors"])
            row = {"id": sid, "label": name, "vendor": "pure", "host": f"{name}.{EXAMPLE}", "port": 443, "customer": cust, "site": site, "credential": f"pure-{cust.split()[0].lower()}", "tls": "verify" if i % 3 else "pin",
                   "enabled": 1, "tags": "demo", "notes": "", "ok": 1, "partial": 1 if partial else 0, "api_version": payload["identity"].get("rest_version") or "2.38", "age_min": 5 + (i * 11) % 600}
            src.append(row)
            fleet.append({"source": {k_: row[k_] for k_ in ("id", "label", "vendor", "host", "port", "customer", "site", "credential", "tls", "enabled", "tags", "notes")}, "age_min": row["age_min"], "partial": partial,
                          "api_version": row["api_version"], "facts": payload,
                          "history": history_for(payload["summary"].get("used_tb") or 1, payload["summary"].get("capacity_tb") or cap, growth, seed=i)})
            results.append((sid, payload))
    # Pure1: one source per customer; every array listed under its customer
    for cust, cred in PURE1_ACCOUNTS.items():
        mine = [p for p in PURE if p[2] == cust and p[9] in ("pure1", "both")]
        if not mine:
            continue
        arrays, alerts, hist = [], [], []
        for p in mine:
            name, kind, _c, site, model, rel, cap, used_pct, growth, via, f = p
            aid = f"id-{name}"
            arrays.append({"id": aid, "name": name, "model": model, "os": "Purity//FA" if kind == "fa" else "Purity//FB", "version": rel, "fqdn": f"{name}.{EXAMPLE}" if via == "both" else ""})
            hist.append({"name": "array_total_capacity", "resources": [{"id": aid, "name": name}], "data": [[ts(0.1), cap * 1024 ** 4]]})
            hist.append({"name": "array_total_used", "resources": [{"id": aid, "name": name}], "data": [[ts(0.1), cap * 1024 ** 4 * used_pct / 100]]})
            for n_, sv, m_ in (([("capacity", "warning", f"Capacity is at {used_pct}%")] if f.get("capacity_warning") else []) + ([("hw", "critical", "Hardware component failed")] if f.get("bad_hw") or f.get("bad_blade") else []) +
                               ([("ha", "warning", "A pod mediator is not reachable")] if f.get("mediator_down") else []) + ([("misc", "info", "Phone-home connection renewed")] if f.get("alerts") and not (f.get("capacity_warning") or f.get("bad_hw") or f.get("bad_blade")) else [])):
                alerts.append({"id": len(alerts) + 1, "severity": sv, "state": "open", "summary": m_, "component_name": "array", "created": ts(2), "context": {"id": aid, "name": name}})
        import direct_extra as dx
        contracts, longh = [], []
        for p in mine:
            r_ = random.Random(__import__("zlib").crc32(p[0].encode()))
            days_left = r_.choice([-20, 35, 80, 200, 420, 700])
            contracts.append({"resource": {"id": "id-" + p[0], "name": p[0]}, "start_date": ts(1095 - days_left), "end_date": ts(-days_left), "description": r_.choice(["Evergreen Gold", "Evergreen Silver", "Evergreen Forever"])})
            for nm, val in (("array_total_capacity", p[6]), ("array_total_used", None)):
                data = []
                for d in range(90, -1, -1):
                    u = p[6] * 1024 ** 4 * p[7] / 100 - p[8] * 1024 ** 4 * d / 30.0
                    data.append([ts(d), p[6] * 1024 ** 4 if val else max(0.02 * p[6] * 1024 ** 4, u)])
                longh.append({"name": nm, "resources": [{"id": "id-" + p[0], "name": p[0]}], "data": data})
        payload = p1.normalise(arrays, alerts, hist, ["array_total_capacity", "array_total_used"], extra={"contracts": contracts, "long": longh, "now_ms": NOW_MS})
        pl.enrich(payload, libdir)
        sid = next_id()
        row = {"id": sid, "label": cred, "vendor": "pure1", "host": "api.pure1.purestorage.com", "port": 443, "customer": cust, "site": "Pure1 cloud", "credential": cred, "tls": "verify", "enabled": 1, "tags": "demo",
               "notes": "", "ok": 1, "partial": 0, "api_version": "1.17", "age_min": 17}
        src.append(row)
        for s_ in payload["systems"]:
            nm = (s_.get("identity") or {}).get("name")
            p = next(x for x in PURE if x[0] == nm)
            fleet.append({"source": {k_: row[k_] for k_ in ("id", "vendor", "host", "port", "customer", "site", "credential", "tls", "enabled", "tags", "notes")} | {"label": nm, "via": cred}, "age_min": 17, "partial": False,
                          "api_version": "1.17", "facts": s_, "history": []})
        results.append((sid, payload))
    for label, vend, cust, site, kind, detail in PURE_UNREACHED:
        sid = next_id()
        row = {"id": sid, "label": label, "vendor": vend, "host": f"{label}.{EXAMPLE}", "port": 443, "customer": cust, "site": site, "credential": f"pure-{cust.split()[0].lower()}", "tls": "verify", "enabled": 1,
               "tags": "demo", "notes": "", "ok": 0 if kind else None, "partial": 0, "api_version": "", "age_min": 240 if kind else None, "error_kind": kind, "error_detail": detail}
        src.append(row)
    return src, fleet, results, nid


# ── the NetApp estate: a direct read for the existing demo clusters ─────────────────────────────────────────────────────
def kind_of(plat):
    p = (plat or "").upper()
    if "STORAGEGRID" in p or re.match(r"SG\d", p):
        return "storagegrid"
    if p.startswith("EF") or "E-SERIES" in p or p.startswith("E28") or p.startswith("E57"):
        return "santricity"
    return "ontap"


def ontap_raw(cl, nodes, seed, rng):
    sd = sim._ontap_data(seed)
    n = len(nodes)
    ver = nodes[0]["ver"] or "9.15.1"
    if rng.random() < .2:     # the cluster was upgraded after Active IQ last reported its release
        ver = re.sub(r"P(\d+)$", lambda m: "P" + str(int(m.group(1)) + 3), ver) if re.search(r"P\d+$", ver) else ver + "P2"
    full = "NetApp Release " + ver
    tpl = sd["/api/cluster/nodes"][0]
    node_rows = []
    for i, nd in enumerate(nodes):
        x = json.loads(json.dumps(tpl))
        x.update(name=nd["n"], uuid=f"n{seed}{i}", serial_number=nd.get("sn") or f"72{seed:04d}00{i:03d}", model=re.sub(r"\s*\(.*", "", nd["plat"]).replace(" ", "-").upper())
        x["version"] = {"full": full}
        x["uptime"] = rng.randint(8, 500) * 86400
        x["ha"]["partners"] = [{"name": nodes[i ^ 1]["n"] if (i ^ 1) < n else nodes[0]["n"]}]
        x["ha"]["takeover"]["possible"] = not (rng.random() < .07)
        node_rows.append(x)
    for i, x in enumerate(node_rows):      # each node's own controller state, service processor and storage paths (separate RNG: the rest of the demo stays as it was)
        x.update(sim.ontap_node_fields(x["model"], i, seed))
    sd["/api/cluster/nodes"] = node_rows
    sd.update(sim.ontap_inventory(node_rows, cl, seed))     # ports, logical interfaces (IP and FC) and licences, named after the demo nodes
    old_names = sorted({d["node"]["name"] for d in sd["/api/storage/disks"]})
    new_of = {o: node_rows[i % len(node_rows)]["name"] for i, o in enumerate(old_names)}
    for d in sd["/api/storage/disks"]:
        d["node"] = {"name": new_of.get(d["node"]["name"], node_rows[0]["name"])}
        _old = rng.random() < .04
        d["model"] = "X371_S163A960ATE"      # the drive model of the Active IQ demo records, so both sources name the same drive and firmware
        d["firmware_version"] = "NA49" if _old else "NA51"
    for pt in sd["/api/network/fc/ports"]:
        pt["node"] = {"name": node_rows[0]["name"]}
    if rng.random() < .4:     # a node with all its drives in aggregates and no spare
        for d in sd["/api/storage/disks"]:
            if d["container_type"] == "spare":
                d["container_type"] = "aggregate"
    sd["/api/cluster"].update(name=cl, version={"full": full, "generation": 9, "major": int(re.search(r"9\.(\d+)", ver).group(1)) if re.search(r"9\.(\d+)", ver) else 15, "minor": 1})
    _city = (nodes[0].get("site") or "").split(" - ")[-1]
    if _city:
        sd["/api/cluster"]["location"] = _city
        if _city in SITE_TZ:
            sd["/api/cluster"]["timezone"] = {"name": SITE_TZ[_city]}
    use = nodes[0].get("used") or 0
    use_t = nodes[0].get("usable") or rng.choice([60, 120, 240])
    frac = (use / use_t) if use and use_t else rng.uniform(.4, .93)
    for a in sd["/api/storage/aggregates"]:
        a["space"]["block_storage"]["size"] = int(use_t / 3 * TB) or 20 * TB
        a["space"]["block_storage"]["used"] = int(a["space"]["block_storage"]["size"] * min(.97, max(.2, frac * rng.uniform(.8, 1.15))))
        a["node"] = {"name": node_rows[rng.randrange(n)]["name"]}
        used_b = a["space"]["block_storage"]["used"]
        ratio = float((a["space"].get("efficiency") or {}).get("ratio") or 2.5)
        nosnap = max(1.0, round(ratio * 0.82, 2))
        a["space"]["block_storage"]["physical_used"] = used_b
        a["space"]["block_storage"]["volume_deduplication_space_saved"] = int(used_b * (nosnap - 1) * 0.55)
        a["space"]["block_storage"]["data_compaction_space_saved"] = int(used_b * (nosnap - 1) * 0.30)
        a["space"]["efficiency"] = {"ratio": ratio, "logical_used": int(used_b * ratio), "savings": int(used_b * (ratio - 1))}
        a["space"]["efficiency_without_snapshots"] = {"ratio": nosnap, "logical_used": int(used_b * nosnap)}
    for v in sd["/api/storage/volumes"]:
        if v["name"] != "vol0":
            v["anti_ransomware"] = {"state": "enabled" if rng.random() < .55 else "disabled"}
            v["encryption"] = {"enabled": rng.random() < .7}
            v["snapshot_policy"] = {"name": rng.choice(["default", "default", "hourly-keep24", "none"])}
    soon = rng.random() < .25
    sd["/api/security/certificates"] = [{"name": "server", "type": "server", "svm": {"name": "svm0"}, "expiry_time": ("2026-11-%02dT00:00:00Z" % rng.randint(2, 28)) if soon else ("2028-%02d-15T00:00:00Z" % rng.randint(1, 12))}]
    sd["/api/cluster/metrics"] = [{"iops": {"total": rng.randint(3000, 90000)}, "throughput": {"total": rng.randint(100, 2500) * 10 ** 6}, "latency": {"total": rng.randint(250, 1800)}, "timestamp": "2026-10-22T10:00:00Z"}]
    if rng.random() < .3:
        sd["/api/snapmirror/relationships"] = []
    if rng.random() < .35:
        sd["/api/support/autosupport"] = {"enabled": False}
    if rng.random() < .3:
        sd["/api/security/multi-admin-verify"] = {"enabled": True}
    if rng.random() < .25:
        sd["/api/cluster/ntp/servers"] = []
    if rng.random() < .3:
        sd["/api/support/ems/events"] = []
    return sd


def add_ontap_analysis(payload, sd, raw):
    import direct_ontap_analysis as oa
    an, found = oa.analyse(raw, {"fc_ports": sd["/api/network/fc/ports"], "qos_policies": sd["/api/storage/qos/policies"]}, now=datetime.now(timezone.utc))
    if an:
        payload["analysis"] = an
    payload["findings"] = payload["findings"] + found


def to_raw_ontap(sd):
    raw = {"cluster": sd["/api/cluster"]}
    path_of = {k: p for k, p, _ in do.ENDPOINTS}
    for k, p in path_of.items():
        if k != "cluster":
            raw[k] = sd.get(p, [] if k not in ("metrocluster", "mav", "autosupport") else {})
    return raw


def sg_raw(cl, nodes, seed, rng):
    n = max(3, len(nodes) + 2)
    use_t = (nodes[0].get("usable") or rng.choice([300, 800, 1600])) * 1.0
    frac = rng.uniform(.42, .93)
    hl = [{"id": f"n{i}", "name": f"{cl}-S{i}", "type": "storage" if i > 1 else "admin", "severity": "normal" if rng.random() > .12 else "major", "state": "connected"} for i in range(1, n + 1)]
    vec = lambda f: {"result": [{"metric": {"instance": h["name"]}, "value": [1700000000, str(f(i))]} for i, h in enumerate(hl)]}   # noqa: E731
    per = use_t * 1024 ** 4 / n
    return {"health": hl, "alerts": [{"id": "a1", "name": "Low object data storage", "severity": "major", "status": "active", "triggeredAt": "2026-10-20T00:00:00Z", "nodes": [hl[-1]["name"]]}] if frac > .85 else [],
            "license": {"expiryDate": "2027-11-30"}, "ntp": ["pool.ntp.org"] if rng.random() > .2 else [], "dns": ["192.0.2.53"], "snmp": {"enabled": rng.random() > .5},
            "certificate": {"expiryDate": "2026-12-01" if rng.random() < .25 else "2028-03-01"}, "accounts": [{"id": f"t{i}", "name": f"tenant{i}"} for i in range(rng.randint(1, 6))],
            "watermarks": {"softReadOnly": 90}, "audit": {"enabled": rng.random() > .15}, "version": {"productVersion": "11.8.0.1" if rng.random() > .5 else "11.7.0.3"},
            "metrics": {"used_bytes": vec(lambda i: int(per * frac)), "usable_bytes": vec(lambda i: int(per * (.97 - frac))), "total_bytes": vec(lambda i: int(per)), "cpu_pct": vec(lambda i: round(rng.uniform(8, 60), 1))}}


def es_raw(cl, nodes, seed, rng):
    sd = sim._eseries_data(seed)
    sd["/devmgr/v2/storage-systems/1"].update(name=cl, model=re.sub(r"\s*\(.*", "", nodes[0]["plat"]), chassisSerialNumber=nodes[0].get("sn") or f"SX{seed:06d}")
    _m = re.match(r"(\d+)\.(\d+)", str(nodes[0].get("ver") or ""))
    if _m:
        _fw = "%02d.%s0.00.00" % (int(_m.group(1)) - 3, _m.group(2)[0])
        sd["/devmgr/v2/storage-systems/1"]["fwVersion"] = _fw
        for c_ in sd.get("/devmgr/v2/storage-systems/1/controllers", []):
            c_["appVersion"] = _fw
    raw = {k: sd[p] for k, p in ds.ENDPOINTS}
    return raw


def build_netapp(fleet_rows, nid, libdir):
    rng0 = random.Random(77)
    clusters = {}
    for r in fleet_rows:
        clusters.setdefault((r["c"], r["cl"]), []).append(dict(r, usable=r["usable"], used=r["used"], ver=r["ver"], sn=r.get("sn")))
    src, fleet, results = [], [], []
    for idx, ((cust, cl), nodes) in enumerate(sorted(clusters.items())):
        rng = random.Random(1000 + idx)
        kind = kind_of(nodes[0]["plat"])
        roll = rng0.random()
        if roll < .30:       # not onboarded for direct collection
            continue
        sid = nid[0] = nid[0] + 1
        site = (nodes[0].get("site") or "").split(" - ")[-1]
        host = re.sub(r"[^a-z0-9-]", "-", cl.lower()) + "." + EXAMPLE
        row = {"id": sid, "label": cl, "vendor": kind, "host": host, "port": 443, "customer": cust, "site": site, "credential": f"{kind}-readonly", "tls": "verify" if rng.random() < .6 else "pin", "enabled": 1,
               "tags": "demo", "notes": "", "ok": 1, "partial": 0, "api_version": "", "age_min": 9 + idx * 7 % 900}
        if roll < .38:       # reachable on paper only
            row.update(ok=0, error_kind=rng.choice(["auth", "timeout", "certificate", "forbidden"]), error_detail="demo: the read failed", age_min=180)
            src.append(row)
            continue
        if kind == "ontap":
            sd = ontap_raw(cl, nodes, 40 + idx, rng)
            payload = do.normalise(to_raw_ontap(sd))
            add_ontap_extra(payload, cl, nodes, rng)
            add_ontap_analysis(payload, sd, to_raw_ontap(sd))
            row["api_version"] = payload["identity"].get("os_version") or ""
        elif kind == "storagegrid":
            payload = dg.normalise(sg_raw(cl, nodes, 40 + idx, rng), source={"label": cl, "host": host})
            grid_extra(payload, rng)
            row["api_version"] = "v4"
        else:
            payload = ds.normalise(es_raw(cl, nodes, 40 + idx, rng))
            row["api_version"] = "v2"
        payload.setdefault("endpoint_errors", {})
        if rng.random() < .2:
            payload["endpoint_errors"] = {"raid_options": {"kind": "forbidden", "detail": "the read-only role cannot read this"}} if kind == "ontap" else {"audit": {"kind": "not-supported", "detail": "not in this release"}}
            row["partial"] = 1
        src.append(row)
        sm = payload.get("summary") or {}
        growth = (sm.get("capacity_tb") or sm.get("total_tb") or 100) * rng.uniform(.004, .02)
        fleet.append({"source": {k_: row[k_] for k_ in ("id", "label", "vendor", "host", "port", "customer", "site", "credential", "tls", "enabled", "tags", "notes")}, "age_min": row["age_min"],
                      "partial": bool(row["partial"]), "api_version": row["api_version"], "facts": payload,
                      "history": history_for(sm.get("used_tb") or 1, sm.get("capacity_tb") or sm.get("total_tb") or 50, growth, seed=idx)})
        results.append((sid, payload))
    return src, fleet, results


def main():
    fleet_json = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "demo_fleet.json")
    libdir = tempfile.mkdtemp()
    src, fleet, results, nid = build_pure(libdir)
    ns, nf, nr = build_netapp(json.load(open(fleet_json, encoding="utf-8")), nid, libdir)
    src += ns
    fleet += nf
    out = {"version": 1, "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "note": "Demo data only: nothing here was read from a real system.", "sources": src, "fleet": fleet,
           "credentials": sorted({s["credential"] for s in src}), "library": {"advisories": len(json.load(open(os.path.join(ROOT, "reference", "pure-library", "advisories.json"), encoding="utf-8")).get("items", [])), "releases": 0}}
    dest = os.path.join(ROOT, "reference", "demo")
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "direct_demo.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"), sort_keys=True)
    print(len(src), "sources,", len(fleet), "systems,", os.path.getsize(os.path.join(dest, "direct_demo.json")) // 1024, "KB")


if __name__ == "__main__":
    main()
