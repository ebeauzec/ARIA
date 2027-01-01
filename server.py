"""
AIQ Proxy Server with SQLite Cache Layer
=========================================
Drop-in replacement for server.py. Adds a persistent SQLite cache
(aiq_cache.db) so that subsequent page loads serve cached data instantly
while a background thread re-syncs from the AIQ GraphQL API.

Endpoints:
  GET /api/harvest           — returns cached data if available, triggers background sync
  GET /api/harvest?force=1   — bypasses cache, full re-harvest from API
  GET /api/sync-status       — returns sync metadata (last sync time, counts, is_syncing)
  GET /api/bulletins         — returns dynamic security bulletin DB (data/security_bulletins.json)
  POST /api/bulletins        — add/update bulletin entries (called by daily scan agent)
  POST /api/asup/import      — import an ASUP bundle (multipart or raw bytes + X-Filename header)
  GET /api/asup/imports      — list all ASUP-imported systems
  DELETE /api/asup/imports   — remove an ASUP import by serial number
  GET /api/*                 — proxy to api.activeiq.netapp.com
  POST /api/*                — proxy to api.activeiq.netapp.com
  POST /api/app/update       — git pull
"""

# AUTOTAM_* environment variables are accepted as well as the ARIA_* names every earlier install uses; the old names win when both are set
import os as _os_env
for _k, _v in list(_os_env.environ.items()):
    if _k.startswith('AUTOTAM_'):
        _os_env.environ.setdefault('ARIA_' + _k[8:], _v)

import http.server
import urllib.request
import urllib.error
import sys

# ── Force UTF-8 output so Unicode chars in print() don't crash on Windows
# cp1252 consoles (e.g. when server is run directly without log redirection).
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import json
import gzip
import ssl
import sqlite3
import collections
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import subprocess
import os
import re
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timezone, timedelta
import html
import urllib.parse
try:
    sys.path.insert(0, str(Path(__file__).parent / "tools"))
    import vendor_path   # noqa: F401  (packages shipped in vendor/ become importable: a fresh clone needs no pip install for them)
except Exception:
    pass
import perf_integration
import aria_auth


# ASUP offline import parser (stdlib-only core, py7zr optional)
try:
    import sys
    sys.path.insert(0, str(Path(__file__).parent / "tools"))
    import asup_parser
    _ASUP_AVAILABLE = True
except ImportError:
    _ASUP_AVAILABLE = False
    print("[ASUP] asup_parser.py not found — offline import disabled", flush=True)

PORT = int(os.environ.get("ARIA_PORT") or 8080)
BIND_ADDRESS = os.environ.get("ARIA_BIND") or "127.0.0.1"
SCRIPT_DIR = Path(__file__).parent
# Where the account configuration (Active IQ tokens), the cache database and the user accounts live. By default next to the program;
# in a container set ARIA_DATA_DIR to a persistent volume.
DATA_ROOT = Path(os.environ.get("ARIA_DATA_DIR") or SCRIPT_DIR)
DB_PATH = DATA_ROOT / "aiq_cache.db"
CONFIG_PATH = DATA_ROOT / "aiq_config.json"
aria_auth.apply_cli_flags(DATA_ROOT, sys.argv)     # --sign-in / --no-sign-in


def _app_version():
    try:
        return json.loads((SCRIPT_DIR / "version.json").read_text(encoding="utf-8")).get("version", "")
    except Exception:
        return ""


# A restore staged from the Settings page is applied here, before anything reads the database, the settings or the user accounts.
_RESTORE_RESULT = None
try:
    if str(SCRIPT_DIR / "tools") not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR / "tools"))
    import backup_restore as _bk
    _RESTORE_RESULT = _bk.apply_pending(DATA_ROOT, SCRIPT_DIR, _app_version())
    if _RESTORE_RESULT:
        print("  [RESTORE] " + (f"restored {_RESTORE_RESULT.get('restored')} files from the backup of {_RESTORE_RESULT.get('created')}; the state before it is in {_RESTORE_RESULT.get('safetyBackup')}" if _RESTORE_RESULT.get("ok") else "the staged restore was not applied: " + str(_RESTORE_RESULT.get("error"))), flush=True)
except Exception as _bk_err:
    print(f"  [RESTORE] not checked: {_bk_err}", flush=True)
AUTH = aria_auth.Auth(DATA_ROOT)
BULLETINS_PATH = SCRIPT_DIR / "data" / "security_bulletins.json"
# ---- Active IQ API definitions ---------------------------------------------------------------------------------------
# Every Active IQ endpoint and query lives in api_queries.json (see its "_readme"). Nothing about the API is stored in this
# program: the file is read when the server starts and again whenever it changes on disk, so an endpoint or query can be
# edited or added by hand and used without rebuilding anything. A copy next to the executable overrides the bundled one.
API_QUERIES_NAME = "api_queries.json"
_api_cfg_state = {"path": None, "mtime": None, "cfg": None}


def _api_queries_candidates():
    c = []
    if getattr(sys, "frozen", False):
        c.append(Path(sys.executable).parent / API_QUERIES_NAME)
    c.append(SCRIPT_DIR / API_QUERIES_NAME)
    return c


def _api_cfg():
    for p in _api_queries_candidates():
        if p.exists():
            m = p.stat().st_mtime
            st = _api_cfg_state
            if st["cfg"] is None or st["path"] != str(p) or st["mtime"] != m:
                st["cfg"] = json.loads(p.read_text(encoding="utf-8"))
                st["path"], st["mtime"] = str(p), m
                print(f"  [API] Loaded API definitions from {p}", flush=True)
            return st["cfg"]
    raise RuntimeError(f"{API_QUERIES_NAME} not found. It holds every Active IQ endpoint and query; put it next to the program.")


_PLACEHOLDER = re.compile(r"<<(@?)([A-Za-z0-9_]+)>>")


def _expand(text, params):
    """Fill <<name>> from params and <<@NAME>> from the fragments of api_queries.json; repeated so fragments may use placeholders."""
    cfg = _api_cfg()
    for _ in range(6):
        def sub(m):
            if m.group(1):
                return cfg["fragments"][m.group(2)]
            return str(params.get(m.group(2), ""))
        new = _PLACEHOLDER.sub(sub, text)
        if new == text:
            break
        text = new
    return text


def _Q(name, **params):
    """The text of the named GraphQL query or mutation from api_queries.json, with its placeholders filled."""
    return _expand(_api_cfg()["graphql"][name]["query"], params)


def _frag(name, **params):
    return _expand(_api_cfg()["fragments"][name], params)


def _A(name, value):
    """Optional request argument (cursor, scope...) from "arguments"; empty when value is empty."""
    return _expand(_api_cfg()["arguments"][name], {"value": value}) if value else ""


def _gql_url():
    return _api_cfg()["endpoints"]["graphql"]


def _rest_base():
    return _api_cfg()["endpoints"]["rest_base"]


def _rest_host():
    return urllib.parse.urlparse(_rest_base()).hostname


def __getattr__(name):
    # GQL_URL / REST_BASE are no longer constants: the endpoints come from api_queries.json (the dev tools still import these names)
    if name == "GQL_URL":
        return _gql_url()
    if name == "REST_BASE":
        return _rest_base()
    raise AttributeError(name)


# A personal access token (Digital Advisor > API Services > Generate Token > Personal Access Tokens, up to 90 days, no refresh step) is stored in the same field as a
# refresh token, written "pat:<token>". It needs no REST token exchange: _rest answers the exchange itself, and _gql sends the token as the documented
# `Authorization: <token>` header (no "Bearer ").
PAT_PREFIX = "pat:"


def _is_pat(t):
    return str(t or "").startswith(PAT_PREFIX) and len(str(t)) > len(PAT_PREFIX) + 10


def _pat_raw(t):
    return str(t)[len(PAT_PREFIX):] if _is_pat(t) else t


def _clean_expiry(v):
    """The expiry date the owner typed for a personal access token (YYYY-MM-DD), or "" when it is blank or not a date."""
    v = str(v or "").strip()[:10]
    try:
        datetime.strptime(v, "%Y-%m-%d")
        return v
    except ValueError:
        return ""


def _pat_days_left(expires, now=None):
    """Whole days until the typed expiry date (negative once past), or None when there is no date."""
    v = _clean_expiry(expires)
    if not v:
        return None
    end = datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
    return (end - (now or datetime.now(timezone.utc))).days


def _rest(name, token=None, **params):
    """Call a REST endpoint defined under "rest" in api_queries.json. Returns (status, raw bytes)."""
    if name == "access_token" and _is_pat(params.get("refresh_token")):
        return 200, json.dumps({"access_token": params["refresh_token"]}).encode("utf-8")   # nothing to exchange: the token is the access token
    d = _api_cfg()["rest"][name]

    def once(tok):
        tok = _pat_raw(tok)
        headers = {"Accept": "application/json"}
        body = None
        if d.get("auth") == "authorizationToken":
            headers["authorizationToken"] = tok
        elif d.get("auth") == "bearer":
            headers["Authorization"] = f"Bearer {tok}"
        if d.get("body") is not None:
            headers["Content-Type"] = "application/json"
            body = {k: _expand(v, params) if isinstance(v, str) else v for k, v in d["body"].items()}
        return _http(d.get("method", "GET"), _rest_base() + _expand(d["path"], params), headers, body)

    if not token:
        return once(token)
    use = _auth_token(token)                      # a harvest that has run longer than the access token lives uses the renewed one
    status, raw = once(use)
    if status == 401:
        new = _auth_token(use, force=True)
        if new != use:
            return once(new)
        _auth_refused(use)
    return status, raw


# Global sync state
_sync_lock = threading.Lock()
_is_syncing = False
_resync_pending = False   # a Refresh arrived while a harvest was running: run one more full harvest straight after it, so watchlists and systems added meanwhile are caught


def _request_resync():
    global _resync_pending
    _resync_pending = True
_last_sync_error = None
_harvest_progress = {}   # what the running harvest is doing (account, phase), reported by /api/sync-status so a long first harvest is not a silent wait
_current_token = None  # Last-used access token for debug probes

# ─────────────────────────────────────────────────────────────────────
# Multi-account (multi-customer) support
#
# aiq_config.json historically held exactly one refresh token at the top
# level ("refreshToken"). To support multiple customers each with their own
# separate Active IQ credential, the config now ALSO supports an "accounts"
# array: [{"id", "label", "refreshToken", "watchlistId", "enabled"}, ...].
#
# Backward compatibility: the legacy top-level "refreshToken"/"watchlistId"
# fields are left untouched and still work everywhere they're read directly
# (dozens of call sites across this file) — they're treated as account
# id="default" whenever no "accounts" array is present. Every account's
# harvest is cached separately (see harvest_cache_accounts table) and merged
# at read time in handle_harvest(), so no existing single-account code path
# needs to change to keep working.
# ─────────────────────────────────────────────────────────────────────

def _clean_token(t):
    """A refresh token pasted from a browser or a chat often carries a trailing newline, spaces, quotes or a 'Bearer ' prefix; Active IQ answers all of those with 401."""
    t = str(t or "").strip().strip("\"'`").strip()
    if t.lower().startswith("bearer "):
        t = t[7:].strip()
    return "".join(t.split())   # a personal access token keeps its "pat:" prefix (see PAT_PREFIX)


def _direct_ctx():
    """The direct-collection context, created on first use. Creating it touches nothing: the database and the files are made when a source is first saved."""
    global _direct
    if _direct is None:
        _t = str(SCRIPT_DIR / 'tools')
        if _t not in sys.path:
            sys.path.insert(0, _t)
        import direct_api as _da
        _direct = _da.Context(DATA_ROOT)
        _direct.after_run = _direct_mirror
    return _direct


def _direct_mirror():
    """After a direct collection: write the systems that were read into system_snapshots (daily history, so trends and "what changed" work with no Active IQ) and the
    reporting_* tables, the same way an Active IQ harvest does (tools/direct_bridge.py). Systems Active IQ also lists are left to it."""
    import direct_bridge as _db
    db = _init_db()
    try:
        n = _db.mirror(db, _direct_ctx().store, _capture_snapshots, _populate_reporting_tables)
        print(f"  [DIRECT] mirrored {n} directly read systems into the history and reporting tables", flush=True)
    finally:
        db.close()


def _direct_ensure_scheduler():
    """Start the collection schedule when collection is switched on (and it is not running); it does nothing while no source exists."""
    global _direct_scheduler
    ctx = _direct_ctx()
    if ctx.settings().get('enabled') and (_direct_scheduler is None or not _direct_scheduler.is_alive()):
        import direct_api as _da
        _direct_scheduler = _da.Scheduler(ctx, log=lambda m: print(m, flush=True))
        _direct_scheduler.start()
        print('  [DIRECT] collection schedule started', flush=True)


def _MIRROR_FILES():
    """The owner-edited settings files that are also kept in the database (tools/state_store.py)."""
    # every file that holds the owner's choices or records that cannot be rebuilt from Active IQ: a re-installation or a restore that misses one gets it back from the database.
    # The keys are the file names; the ones under data/ are keyed "data/<name>" (the backup schedule sits under the data root, the local procedures and histories beside the program).
    files = {n: DATA_ROOT / n for n in ('aiq_config.json', 'aria_settings.json', 'aria_users.json', 'direct_credentials.json')}
    files['data/backup_schedule.json'] = DATA_ROOT / 'data' / 'backup_schedule.json'
    for n in ('playbooks_local.json', 'retired_systems.json', 'model_lifecycle.json'):
        files['data/' + n] = SCRIPT_DIR / 'data' / n
    return files


def _load_config():
    """Read aiq_config.json, creating a blank template if it doesn't exist."""
    if not CONFIG_PATH.exists():
        blank = {"accounts": [], "refreshToken": "", "watchlistId": "", "tamName": "", "tamEmail": ""}
        CONFIG_PATH.write_text(json.dumps(blank, indent=2), encoding="utf-8")
        return blank
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _get_accounts(cfg=None):
    """Return the list of enabled accounts to harvest.

    If cfg["accounts"] exists, use it (only entries with enabled != False).
    Otherwise, synthesize a single "default" account from the legacy flat
    refreshToken/watchlistId fields, so existing single-token configs work
    unchanged.
    """
    cfg = cfg if cfg is not None else _load_config()
    accounts = cfg.get("accounts")
    if accounts:
        return [
            {
                "id": a.get("id") or a.get("label") or f"account{i}",
                "label": a.get("label") or a.get("id") or f"Account {i+1}",
                "refreshToken": _clean_token(a.get("refreshToken") or a.get("refresh_token")),
                "watchlistId": a.get("watchlistId", ""),
                "enabled": a.get("enabled", True),
            }
            for i, a in enumerate(accounts)
            if a.get("enabled", True) and (a.get("refreshToken") or a.get("refresh_token"))
        ]
    legacy_token = cfg.get("refreshToken") or cfg.get("refresh_token")
    if legacy_token:
        return [{
            "id": "default",
            "label": cfg.get("tamName") or "Default Account",
            "refreshToken": _clean_token(legacy_token),
            "watchlistId": cfg.get("watchlistId", ""),
            "enabled": True,
        }]
    return []

def _accounts_without_cache():
    """Enabled accounts that have never been harvested (no cached result yet), by label. A fresh cache of the other accounts must not hide them: an account added
    after the last sync would otherwise wait for the next scheduled harvest."""
    try:
        wanted = {a["id"]: a["label"] for a in _get_accounts() if a["id"] != "default"}
        db = _init_db()
        try:
            have = {r[0] for r in db.execute("SELECT account_id FROM harvest_cache_meta")}
        finally:
            db.close()
        return sorted(lab for aid, lab in wanted.items() if aid not in have)
    except Exception:
        return []


# Enrichment scanner state
_enrichment_scheduler = None  # Set during server startup
_library_updater = None       # tools/library_updater.py Scheduler: the weekly library routine, built in
_app_updater = None           # tools/app_updater.py Scheduler: the daily update check of a cloned installation
_upkeep = None                # tools/upkeep.py Scheduler: the weekly upkeep job (full sweep, procedure checks, link check), built in
_harvest_scheduler = None  # Set during server startup -- see HarvestScheduler
_direct = None             # tools/direct_api.py Context: direct collection from Pure Storage and NetApp systems; created on first use, nothing runs until a source is configured
_direct_scheduler = None
# Dark site mode (tools/dark_site.py): while it is on, no connection leaves the local network. Read from dark_site.json in the data folder; off unless switched on.
try:
    _dt = str(SCRIPT_DIR / 'tools')
    if _dt not in sys.path:
        sys.path.insert(0, _dt)
    import dark_site as _dark_site
    _dark_site.install(DATA_ROOT)
    if _dark_site.enabled():
        print('  [DARK SITE] mode is on: connections outside the local network are blocked', flush=True)
except Exception as _e:
    print('  [DARK SITE] not available: ' + repr(_e)[:120], flush=True)
try:
    import reference_pack as _rp_seed
    _seeded, _upd = _rp_seed.seed_refresh(str(SCRIPT_DIR))   # reference data a new installation does not have yet, or older than the pack shipped with this version, comes from that pack
    if _seeded or _upd:
        print('  [REFERENCE] %d reference datasets filled in and %d refreshed from the pack shipped with the program' % (_seeded, _upd), flush=True)
except Exception as _e:
    print('  [REFERENCE] seed not applied: ' + repr(_e)[:120], flush=True)
def _seed_enrich_cache():
    """Load the enrichment shipped in the reference pack (data/enrich_cache_seed.json) into the enrich_cache table. A key that is already there is kept, so what this machine
    fetched itself is never replaced; the scanners refresh a row on their own schedule. Returns the number of rows added."""
    f = SCRIPT_DIR / 'data' / 'enrich_cache_seed.json'
    if not f.exists():
        return 0
    try:
        rows = (json.loads(f.read_text(encoding='utf-8')) or {}).get('rows') or []
    except (OSError, ValueError):
        return 0
    db = _init_db()
    try:
        before = db.total_changes
        db.executemany('INSERT OR IGNORE INTO enrich_cache (cache_key, result_json, fetched_at, source) VALUES (?, ?, ?, ?)',
                       [(r.get('key'), r.get('json'), r.get('fetchedAt') or '', r.get('source') or '') for r in rows if isinstance(r, dict) and r.get('key') and r.get('json')])
        db.commit()
        return db.total_changes - before
    finally:
        db.close()


def _no_auto_harvest():
    """A development server (tools/dev/devlib.py sets ARIA_NO_AUTO_HARVEST=1) shares the data folder, the saved token and the harvest resume files with the real server:
    it must never start a harvest of its own, on the timer or because a page was opened."""
    return str(os.environ.get("ARIA_NO_AUTO_HARVEST", "")).strip().lower() in ("1", "true", "yes", "on")


def _dark_on():
    """True while dark site mode is on: nothing may reach Active IQ or any other address outside the local network."""
    try:
        return bool(_dark_site.enabled())
    except Exception:
        return False
# Guards concurrent read-modify-write access to BULLETINS_PATH — scanners 1-4
# (CISA KEV, PSIRT, NVD, EPSS) all upsert into the same security_bulletins.json
# and now run concurrently via a thread pool, so each must hold this lock for
# its own load→modify→write span to avoid clobbering another scanner's update.
_bulletins_lock = threading.Lock()
KEV_PATH = SCRIPT_DIR / "data" / "cisa_kev.json"
KNOWLEDGE_PATH = SCRIPT_DIR / "data" / "knowledge_base.json"
VERSION_CATALOG_PATH = SCRIPT_DIR / "data" / "version_catalog.json"
DISCOVERED_PRODUCTS_PATH = SCRIPT_DIR / "data" / "discovered_products.json"
EOA_DATABASE_PATH = SCRIPT_DIR / "data" / "eoa_database.json"
PLATFORM_HW_PATH = SCRIPT_DIR / "data" / "platform_hardware.json"


# ─────────────────────────────────────────────────────────────────────
# TLS Certificate Auto-Scraping
# Detects corporate SSL-inspection proxies (Zscaler, BlueCoat, etc.)
# by catching TLS handshake failures, scraping the Windows cert store
# and Firefox NSS database, injecting found CAs, and retrying.
# Requires zero third-party packages — uses certutil.exe (Windows
# built-in) and Firefox's own certutil.exe for NSS databases.
# ─────────────────────────────────────────────────────────────────────

_ssl_ctx_lock = threading.Lock()
_ssl_ctx_cache = None          # shared ssl.SSLContext, rebuilt on demand
_ssl_extra_certs = []          # list of PEM strings injected so far
_ssl_probe_done = False        # True once the startup probe has run

# Known corporate proxy CA patterns (CN/O substrings, case-insensitive)
_CORP_PROXY_HINTS = [
    "zscaler", "bluecoat", "netskope", "symantec web gateway",
    "cisco umbrella", "forcepoint", "palo alto", "checkpoint",
    "mcafee web gateway", "iboss", "menlo security", "contentkeeper",
    "broadcom", "websense"
]


def _scrape_win_certs():
    """Return list of PEM strings from the Windows Root + CA certificate stores.
    Uses ssl.enum_certificates() — built into Python's ssl module on Windows.
    This is the correct stdlib approach: reads the Windows cert store directly
    in DER format and converts each certificate to PEM. No certutil parsing needed."""
    pems = []
    if sys.platform != "win32":
        return pems

    import base64

    stores = ["ROOT", "CA", "AUTHROOT", "MY"]
    for store in stores:
        try:
            for cert_der, encoding, trust in ssl.enum_certificates(store):
                if encoding == "x509_asn":
                    # Convert DER → PEM
                    b64 = base64.encodebytes(cert_der).decode("ascii")
                    pem = f"-----BEGIN CERTIFICATE-----\n{b64}-----END CERTIFICATE-----\n"
                    pems.append(pem)
        except Exception as exc:
            print(f"  [TLS] ssl.enum_certificates store={store}: {exc}", flush=True)

    # Deduplicate by content
    seen = set()
    unique = []
    for p in pems:
        key = p.strip()
        if key not in seen:
            seen.add(key)
            unique.append(key)
    print(f"  [TLS] Windows cert store: found {len(unique)} certificates", flush=True)
    return unique



def _scrape_firefox_certs():
    """Return list of PEM strings from Firefox's NSS certificate database.
    Uses Firefox's bundled certutil.exe (NSS tool) to export from cert9.db.
    Falls back gracefully if Firefox is not installed."""
    pems = []
    if sys.platform != "win32":
        return pems

    # Find Firefox certutil.exe (NSS certutil, not Windows certutil)
    firefox_dirs = [
        r"C:\Program Files\Mozilla Firefox",
        r"C:\Program Files (x86)\Mozilla Firefox",
    ]
    nss_certutil = None
    for d in firefox_dirs:
        candidate = Path(d) / "certutil.exe"
        if candidate.exists():
            nss_certutil = str(candidate)
            break

    if not nss_certutil:
        return pems  # Firefox not installed

    # Find Firefox profile directory (cert9.db)
    appdata = os.environ.get("APPDATA", "")
    ff_profiles_root = Path(appdata) / "Mozilla" / "Firefox" / "Profiles"
    if not ff_profiles_root.exists():
        return pems

    profile_dirs = list(ff_profiles_root.glob("*.default*"))
    if not profile_dirs:
        profile_dirs = [d for d in ff_profiles_root.iterdir() if d.is_dir()]
    if not profile_dirs:
        return pems

    profile = profile_dirs[0]  # Use the first profile found
    print(f"  [TLS] Firefox profile: {profile.name}", flush=True)

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            # List all certs in the Firefox NSS DB
            list_result = subprocess.run(
                [nss_certutil, "-L", "-d", f"sql:{profile}", "-h", "all"],
                capture_output=True, text=True, timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            )
            # Each line: "Nickname                                         Trust Attributes"
            nicknames = []
            for line in list_result.stdout.splitlines():
                # Lines look like: "DigiCert Global Root CA                  CT,C,C"
                if line.strip() and not line.startswith("Certificate") and ',' in line:
                    # Nick is everything before the last whitespace-padded trust field
                    parts = line.rsplit(None, 1)
                    if len(parts) == 2:
                        nicknames.append(parts[0].strip())

            # Export each cert as PEM
            for nick in nicknames[:200]:  # cap at 200 to avoid slowness
                try:
                    exp = subprocess.run(
                        [nss_certutil, "-L", "-d", f"sql:{profile}",
                         "-n", nick, "-a"],
                        capture_output=True, text=True, timeout=10,
                        creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
                    )
                    found = re.findall(
                        r'(-----BEGIN CERTIFICATE-----[\s\S]+?-----END CERTIFICATE-----)',
                        exp.stdout
                    )
                    pems.extend(found)
                except Exception:
                    pass
    except Exception as exc:
        print(f"  [TLS] Firefox NSS export error: {exc}", flush=True)

    print(f"  [TLS] Firefox NSS store: found {len(pems)} certificates", flush=True)
    return pems


def _build_ssl_ctx(extra_pems=None):
    """Build a new ssl.SSLContext loaded with system defaults plus any extra PEM certs."""
    ctx = ssl.create_default_context()
    try:   # the public root certificates browsers trust, shipped with the program: a fresh Windows installation does not hold every root until it meets one
        with open(str(SCRIPT_DIR / "reference" / "cacert.pem"), "r", encoding="ascii", errors="replace") as _fh:   # read here, not opened by OpenSSL: opening it by path blocked for good on a project folder kept on a cloud drive
            ctx.load_verify_locations(cadata=_fh.read())
    except Exception:
        pass
    _bundle = os.environ.get("ARIA_CA_BUNDLE")   # extra trusted CAs (for example a corporate TLS inspection CA) in a container
    if _bundle and os.path.exists(_bundle):
        try:
            ctx.load_verify_locations(cafile=_bundle)
        except Exception as e:
            print(f"  [TLS] Could not load ARIA_CA_BUNDLE {_bundle}: {e}", flush=True)
    if extra_pems:
        for pem in extra_pems:
            try:
                ctx.load_verify_locations(cadata=pem)
            except Exception as e:
                pass  # Malformed cert — skip silently
    return ctx


def _ssl_ctx():
    """Return the current shared SSL context. Thread-safe."""
    global _ssl_ctx_cache
    with _ssl_ctx_lock:
        if _ssl_ctx_cache is None:
            _ssl_ctx_cache = _build_ssl_ctx(_ssl_extra_certs)
    return _ssl_ctx_cache


def _refresh_ssl_ctx():
    """Scrape Windows + Firefox cert stores, inject new CAs, rebuild SSL context.
    Logs a summary of any corporate proxy CAs detected."""
    global _ssl_ctx_cache, _ssl_extra_certs

    print("  [TLS] Scanning certificate stores for proxy/enterprise CAs...", flush=True)
    win_pems = _scrape_win_certs()
    ff_pems  = _scrape_firefox_certs()
    all_pems = win_pems + ff_pems

    # Log any corporate proxy CA hits
    corp_found = []
    for pem in all_pems:
        # Try to find CN/O in the pem text (certutil -store embeds subject info above the PEM block)
        pass  # Detection is done via the probe pattern — PEM itself is binary-encoded

    with _ssl_ctx_lock:
        _ssl_extra_certs = all_pems
        _ssl_ctx_cache = _build_ssl_ctx(all_pems)

    print(f"  [TLS] SSL context rebuilt with {len(all_pems)} extra CA certificates", flush=True)
    return _ssl_ctx_cache


def _tls_probe_and_refresh(host=None, port=443):
    """Probe the target host for TLS errors at startup.
    If the default SSL context fails, auto-scrape cert stores and retry.
    This runs once at server startup and logs the result clearly."""
    global _ssl_probe_done
    if _dark_on():
        return
    if _ssl_probe_done:
        return
    _ssl_probe_done = True
    host = host or _rest_host()

    import socket
    print(f"  [TLS] Startup probe: {host}:{port}", flush=True)

    # Step 1: Try with default SSL context
    default_ok = False
    default_err = None
    try:
        default_ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=10) as sock:
            with default_ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
                issuer = dict(x[0] for x in cert.get('issuer', []))
                subject = dict(x[0] for x in cert.get('subject', []))
                issuer_org = issuer.get('organizationName', '')
                issuer_cn  = issuer.get('commonName', '')
                subject_cn = subject.get('commonName', '')
                print(f"  [TLS] Direct TLS OK — cert issuer: {issuer_cn or issuer_org}", flush=True)

                # Check if issuer looks like a corporate proxy
                issuer_str = (issuer_cn + ' ' + issuer_org).lower()
                for hint in _CORP_PROXY_HINTS:
                    if hint in issuer_str:
                        print(f"  [TLS] WARN Corporate SSL inspection detected: '{issuer_cn}'", flush=True)
                        print(f"  [TLS]   Proxy is intercepting TLS for {host}", flush=True)
                        print(f"  [TLS]   Triggering cert store scrape to ensure full trust chain...", flush=True)
                        _refresh_ssl_ctx()
                        break
                else:
                    # Legitimate cert — still build ctx normally (no corporate proxy detected)
                    _refresh_ssl_ctx()  # builds ctx from stores without forcing it
                default_ok = True
    except ssl.SSLError as e:
        default_err = e
        print(f"  [TLS] Default context FAILED: {e}", flush=True)
    except Exception as e:
        default_err = e
        print(f"  [TLS] Probe connection FAILED: {e}", flush=True)

    if not default_ok:
        # Step 2: TLS failed — scrape stores and try again
        print("  [TLS] Attempting cert store scrape and retry...", flush=True)
        new_ctx = _refresh_ssl_ctx()
        retry_ok = False
        try:
            import socket
            with socket.create_connection((host, port), timeout=10) as sock:
                with new_ctx.wrap_socket(sock, server_hostname=host) as ssock:
                    print(f"  [TLS] OK Retry succeeded after injecting enterprise CAs", flush=True)
                    retry_ok = True
        except Exception as e2:
            print(f"  [TLS] FAIL Retry also failed: {e2}", flush=True)
            print(f"  [TLS]   If on a corporate network, ask IT to add '{host}' to SSL inspection bypass", flush=True)

# ─────────────────────────────────────────────────────────────────────
# SQLite Cache Layer
# ─────────────────────────────────────────────────────────────────────

_db_schema_ready = False
_db_init_lock = threading.Lock()
_last_enrich_purge_at = 0.0
_enrich_purge_lock = threading.Lock()


def _init_db():
    """Open a SQLite connection for this call/thread.

    The one-time schema setup (CREATE TABLE, column migrations, the
    enrich_cache purge, the legacy-harvest-cache migration) used to run on
    EVERY call to this function -- and this function is called on nearly
    every request. Under ThreadingHTTPServer that meant every concurrent
    request re-ran the full setup script and contended for the same
    write lock, which is exactly the ~3s-per-request slowdown observed
    during an active harvest. It only ever needs to run once per process,
    so it's now guarded by a flag + lock (double-checked, so the common
    case after startup is a single cheap boolean check, not a lock
    acquisition on every request).
    """
    global _db_schema_ready
    # timeout / busy_timeout: a request that writes (history annotate, tracker, config) while a harvest is saving its cache
    # waits for the write lock instead of failing after sqlite's default 5 s with "database is locked"
    db = sqlite3.connect(str(DB_PATH), timeout=120, check_same_thread=False)
    db.execute("PRAGMA busy_timeout=120000")
    # WAL is persistent in the file: only switch when it is not already on (re-issuing the pragma on every request needs the lock)
    if str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower() != "wal":
        db.execute("PRAGMA journal_mode=WAL")  # Better concurrent read/write
    db.execute("PRAGMA synchronous=NORMAL")
    if not _db_schema_ready:
        with _db_init_lock:
            if not _db_schema_ready:
                _run_db_schema_setup(db)
                _db_schema_ready = True
    else:
        # aiq_cache.db may live in a cloud-synchronised folder (dark-site
        # dev setup) -- Drive can replace the file out from under this
        # long-running process on a sync conflict (observed live: harvest_cache
        # survived but harvest_cache_accounts and every reporting_* table
        # vanished mid-session, silently breaking every multi-account harvest
        # with "no such table" until the process was restarted). The full
        # schema script is too expensive to re-run on every request (that's
        # the whole reason for the _db_schema_ready flag -- see docstring),
        # but this existence check is a single indexed lookup, cheap enough to
        # run every call. If the file was swapped underneath us, re-run setup
        # once (CREATE TABLE IF NOT EXISTS is idempotent) instead of failing
        # every query against the table until someone notices and restarts.
        _tbl = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harvest_cache_accounts'"
        ).fetchone()
        if not _tbl:
            with _db_init_lock:
                _tbl = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harvest_cache_accounts'"
                ).fetchone()
                if not _tbl:
                    print("  [DB] harvest_cache_accounts missing on a schema-ready connection "
                          "-- aiq_cache.db was likely replaced underneath this process (file "
                          "sync conflict). Re-running schema setup.", flush=True)
                    _run_db_schema_setup(db)
    _maybe_purge_enrich_cache(db)
    return db


def _maybe_purge_enrich_cache(db):
    """Delete stale enrich_cache rows, but at most once per hour -- this
    used to run on every _init_db() call (i.e. nearly every request), which
    was needless write-lock contention. A cache with day-scale TTLs doesn't
    need sub-second purge granularity."""
    global _last_enrich_purge_at
    now = time.time()
    if now - _last_enrich_purge_at < 3600:
        return
    with _enrich_purge_lock:
        if now - _last_enrich_purge_at < 3600:
            return
        try:
            db.execute("""
                DELETE FROM enrich_cache WHERE
                    (source = 'nvd' AND fetched_at < datetime('now', '-1 day')) OR
                    (source != 'nvd' AND fetched_at < datetime('now', '-7 days'))
            """)
            db.commit()
        except sqlite3.OperationalError as _lock_err:   # a purge is best effort: the harvest database is held for minutes by a running harvest, and a server that starts then must not stop here
            print(f"  [CACHE] Enrich cache purge skipped ({_lock_err}); tried again in an hour", flush=True)
            return
        _last_enrich_purge_at = now


def _run_db_schema_setup(db):
    """One-time schema creation + migrations. See _init_db()."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS harvest_cache (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            result_json TEXT NOT NULL,
            harvested_at TEXT NOT NULL,
            duration_ms INTEGER DEFAULT 0,
            system_count INTEGER DEFAULT 0,
            cluster_count INTEGER DEFAULT 0,
            risk_count INTEGER DEFAULT 0,
            case_count INTEGER DEFAULT 0,
            risk_instance_count INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS harvest_cache_accounts (
            account_id TEXT PRIMARY KEY,
            account_label TEXT DEFAULT '',
            result_json TEXT NOT NULL,
            harvested_at TEXT NOT NULL,
            duration_ms INTEGER DEFAULT 0,
            system_count INTEGER DEFAULT 0,
            cluster_count INTEGER DEFAULT 0,
            risk_count INTEGER DEFAULT 0,
            case_count INTEGER DEFAULT 0,
            risk_instance_count INTEGER DEFAULT 0
        );
        -- ── Normalized reporting tables ──────────────────────────────────
        -- The full harvest result is already stored as JSON in
        -- harvest_cache_accounts.result_json (nothing shown in the tool is
        -- browser-only), but a JSON blob is painful to query directly with
        -- SQL. These tables mirror the same data into real columns for
        -- direct reporting -- refreshed (DELETE+INSERT) on every harvest,
        -- so they always reflect current state. For point-in-time history,
        -- use system_snapshots instead (one dated row per system per day).
        CREATE TABLE IF NOT EXISTS reporting_systems (
            serial_number       TEXT NOT NULL,
            account_id          TEXT NOT NULL DEFAULT '',
            account_label       TEXT DEFAULT '',
            system_name         TEXT DEFAULT '',
            cluster_name        TEXT DEFAULT '',
            customer_name       TEXT DEFAULT '',
            site_name           TEXT DEFAULT '',
            site_city           TEXT DEFAULT '',
            site_country        TEXT DEFAULT '',
            platform            TEXT DEFAULT '',
            model               TEXT DEFAULT '',
            os_version          TEXT DEFAULT '',
            recommended_os_version TEXT DEFAULT '',
            system_state        TEXT DEFAULT '',
            is_ha_configured    INTEGER,
            is_arp_enabled      INTEGER,
            is_metrocluster     INTEGER,
            is_fabricpool       INTEGER,
            efficiency_ratio    TEXT DEFAULT '',
            snapmirror_count    INTEGER DEFAULT 0,
            capacity_used_kb    INTEGER,
            capacity_allocated_kb INTEGER,
            capacity_available_kb INTEGER,
            contract_active     INTEGER,
            contract_end_date   TEXT DEFAULT '',
            warranty_end_date   TEXT DEFAULT '',
            service_level       TEXT DEFAULT '',
            latest_asup_date    TEXT DEFAULT '',
            risk_critical       INTEGER DEFAULT 0,
            risk_high           INTEGER DEFAULT 0,
            risk_medium         INTEGER DEFAULT 0,
            risk_low            INTEGER DEFAULT 0,
            open_case_count     INTEGER DEFAULT 0,
            sales_rep_name      TEXT DEFAULT '',
            tam_name            TEXT DEFAULT '',
            sam_name            TEXT DEFAULT '',
            age_in_years        REAL,
            original_ship_date  TEXT DEFAULT '',
            updated_at          TEXT NOT NULL,
            PRIMARY KEY (serial_number, account_id)
        );
        CREATE TABLE IF NOT EXISTS reporting_risks (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            serial_number   TEXT NOT NULL,
            system_name     TEXT DEFAULT '',
            account_id      TEXT DEFAULT '',
            risk_id         TEXT DEFAULT '',
            severity        TEXT DEFAULT '',
            category        TEXT DEFAULT '',
            short_name      TEXT DEFAULT '',
            risk_detail     TEXT DEFAULT '',
            cve_ids         TEXT DEFAULT '',
            acknowledged    INTEGER DEFAULT 0,
            updated_at      TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reporting_risks_serial ON reporting_risks(serial_number);
        CREATE INDEX IF NOT EXISTS idx_reporting_risks_severity ON reporting_risks(severity);
        CREATE TABLE IF NOT EXISTS reporting_cases (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            serial_number   TEXT NOT NULL,
            system_name     TEXT DEFAULT '',
            account_id      TEXT DEFAULT '',
            case_id         TEXT DEFAULT '',
            status          TEXT DEFAULT '',
            priority        TEXT DEFAULT '',
            highest_priority TEXT DEFAULT '',
            created          TEXT DEFAULT '',
            last_updated     TEXT DEFAULT '',
            closed           TEXT DEFAULT '',
            symptom          TEXT DEFAULT '',
            updated_at       TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reporting_cases_serial ON reporting_cases(serial_number);
        CREATE INDEX IF NOT EXISTS idx_reporting_cases_status ON reporting_cases(status);
        -- Every LUN of every harvest: lun_latest holds each LUN's current state (and the date it was last seen), lun_history gets one dated row per LUN
        -- whenever its size or written capacity changed (a LUN that did not change adds nothing). Both in KiB. The series of a LUN is its history
        -- rows carried forward to the last_seen date.
        CREATE TABLE IF NOT EXISTS lun_latest (
            serial_number TEXT NOT NULL, lun_uuid TEXT NOT NULL, account_id TEXT DEFAULT '', svm TEXT DEFAULT '', path TEXT DEFAULT '',
            usable_kib INTEGER, used_kib INTEGER, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
            PRIMARY KEY (serial_number, lun_uuid)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS lun_history (
            serial_number TEXT NOT NULL, lun_uuid TEXT NOT NULL, snapshot_date TEXT NOT NULL, usable_kib INTEGER, used_kib INTEGER,
            PRIMARY KEY (serial_number, lun_uuid, snapshot_date)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS system_snapshots (
            serial_number   TEXT NOT NULL,
            snapshot_date   TEXT NOT NULL,
            customer_name   TEXT DEFAULT '',
            system_name     TEXT DEFAULT '',
            snapshot_json   TEXT NOT NULL,
            captured_at     TEXT NOT NULL,
            PRIMARY KEY (serial_number, snapshot_date)
        );
        CREATE INDEX IF NOT EXISTS idx_snapshots_serial ON system_snapshots(serial_number);
        CREATE INDEX IF NOT EXISTS idx_snapshots_date_cap ON system_snapshots(snapshot_date, captured_at);   -- the trend cache key (count and newest capture of a day) is answered from this index alone, without reading the snapshot rows
        CREATE TABLE IF NOT EXISTS asup_imports (
            serial_number TEXT PRIMARY KEY,
            system_json   TEXT NOT NULL,
            coverage_json TEXT NOT NULL,
            customer_name TEXT DEFAULT '',
            site_name     TEXT DEFAULT '',
            notes         TEXT DEFAULT '',
            filename      TEXT DEFAULT '',
            imported_at   TEXT NOT NULL,
            matched_serial TEXT DEFAULT '',
            match_type     TEXT DEFAULT 'new'
        );
    """)
    db.commit()
    # Migrate existing asup_imports rows that lack the new columns (safe no-op if cols exist)
    for col, default in [("site_name","''"), ("notes","''"), ("matched_serial","''"), ("match_type","'new'")]:
        try:
            db.execute(f"ALTER TABLE asup_imports ADD COLUMN {col} TEXT DEFAULT {default}")
            db.commit()
        except Exception:
            pass  # column already exists
    db.executescript("""
        CREATE TABLE IF NOT EXISTS enrich_cache (
            cache_key   TEXT PRIMARY KEY,
            result_json TEXT NOT NULL,
            fetched_at  TEXT NOT NULL,
            source      TEXT DEFAULT ''
        );
    """)
    # ── Remediation Tracker ──────────────────────────────────────────────
    # Every deliverable/report in this tool regenerates a fresh point-in-time
    # snapshot from the current Active IQ pull -- there was no persistent
    # record of a finding's remediation status that survives a re-harvest.
    # item_key is a stable hash of (source_type, system_serial, finding
    # identity) computed client-side, so re-harvesting the same real finding
    # upserts onto the SAME row (preserving status/owner/due_date) instead of
    # creating a duplicate or losing tracked progress.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tracked_items (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            item_key      TEXT UNIQUE NOT NULL,
            account_id    TEXT DEFAULT '',
            customer_name TEXT DEFAULT '',
            system_serial TEXT DEFAULT '',
            system_name   TEXT DEFAULT '',
            source_type   TEXT DEFAULT '',
            severity      TEXT DEFAULT '',
            title         TEXT NOT NULL,
            detail        TEXT DEFAULT '',
            advisory_url  TEXT DEFAULT '',
            status        TEXT NOT NULL DEFAULT 'open',
            owner         TEXT DEFAULT '',
            due_date      TEXT DEFAULT '',
            notes         TEXT DEFAULT '',
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            last_seen_at  TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_tracked_items_status ON tracked_items(status);
        CREATE INDEX IF NOT EXISTS idx_tracked_items_account ON tracked_items(account_id);
    """)
    # Migrate existing tracked_items rows created before advisory_url existed
    # (safe no-op if the column is already present).
    try:
        db.execute("ALTER TABLE tracked_items ADD COLUMN advisory_url TEXT DEFAULT ''")
        db.commit()
    except Exception:
        pass  # column already exists

    # Local-only progress baselines for Success Plans adopted from a
    # suggestion. Active IQ's real Success Plan object has no progress/
    # percentage field beyond status+health, so "tracked and measured"
    # progress is implemented here: record the real trigger metric's value
    # at adoption time (e.g. "3 critical risks"), and the frontend recomputes
    # the same metric from the live harvest on every view to show the delta.
    # This is purely local bookkeeping about a real Active IQ plan (keyed by
    # its real plan_id) -- it never writes anything back to Active IQ itself.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS success_plan_progress (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_id         TEXT UNIQUE NOT NULL,
            nagp_id         TEXT DEFAULT '',
            template_key    TEXT DEFAULT '',
            metric_label    TEXT DEFAULT '',
            baseline_value  REAL,
            target_direction TEXT DEFAULT 'down',
            created_at      TEXT NOT NULL
        );
    """)
    # Outcome evidence: the systems the plan covered when it was adopted, and the final result recorded when it is closed
    for _col in ("baseline_serials TEXT DEFAULT ''", "closed_at TEXT DEFAULT ''", "final_json TEXT DEFAULT ''", "spec_json TEXT DEFAULT ''"):
        try:
            db.execute("ALTER TABLE success_plan_progress ADD COLUMN " + _col)
        except Exception:
            pass   # already there
    # StoragePerf (Plumb) performance integration -- see perf_integration.py
    perf_integration.init_tables(db)
    # enrich_cache purge now happens in _maybe_purge_enrich_cache(), rate-
    # limited to once/hour rather than on every _init_db() call -- see there.
    # One-time migration: copy the legacy singleton harvest (id=1) into the
    # new per-account table under account_id="default", so existing users
    # keep their cached fleet data after upgrading to multi-account support.
    try:
        has_default = db.execute(
            "SELECT 1 FROM harvest_cache_accounts WHERE account_id = 'default'"
        ).fetchone()
        if not has_default:
            legacy_row = db.execute(
                "SELECT result_json, harvested_at, duration_ms, system_count, cluster_count, "
                "risk_count, case_count, risk_instance_count FROM harvest_cache WHERE id = 1"
            ).fetchone()
            if legacy_row:
                db.execute("""
                    INSERT OR REPLACE INTO harvest_cache_accounts
                    (account_id, account_label, result_json, harvested_at, duration_ms,
                     system_count, cluster_count, risk_count, case_count, risk_instance_count)
                    VALUES ('default', 'Default Account', ?, ?, ?, ?, ?, ?, ?, ?)
                """, legacy_row)
                db.commit()
                print("  [DB] Migrated legacy singleton harvest cache into per-account table (account_id=default)", flush=True)
    except Exception as _mig_err:
        print(f"  [DB] Legacy harvest cache migration skipped: {_mig_err}", flush=True)


def _save_harvest(db, result, duration_ms=0):
    """Write the full harvest result to the cache."""
    now = datetime.now(timezone.utc).isoformat()
    result_json = json.dumps(result, default=str)
    db.execute("""
        INSERT OR REPLACE INTO harvest_cache
        (id, result_json, harvested_at, duration_ms, system_count, cluster_count,
         risk_count, case_count, risk_instance_count)
        VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        result_json,
        now,
        duration_ms,
        result.get("totalSystems", 0),
        result.get("totalClusters", 0),
        result.get("totalRisks", 0),
        result.get("totalCases", 0),
        result.get("totalRiskInstances", result.get("riskInstances", 0)),
    ))
    db.commit()
    print(f"  [CACHE] Saved harvest to DB ({len(result_json)} bytes, {result.get('totalSystems', 0)} systems)", flush=True)


def _load_cached(db):
    """Load the cached harvest result from DB. Returns (result_dict, meta_dict) or (None, None)."""
    row = db.execute(
        "SELECT result_json, harvested_at, duration_ms, system_count, cluster_count, risk_count, case_count, risk_instance_count FROM harvest_cache WHERE id = 1"
    ).fetchone()
    if not row:
        return None, None
    result = json.loads(row[0])
    meta = {
        "harvested_at": row[1],
        "duration_ms": row[2],
        "system_count": row[3],
        "cluster_count": row[4],
        "risk_count": row[5],
        "case_count": row[6],
        "risk_instance_count": row[7],
    }
    return result, meta


def _get_sync_meta(db):
    """Return sync metadata for the /api/sync-status endpoint."""
    row = db.execute(
        "SELECT harvested_at, duration_ms, system_count, cluster_count, risk_count, case_count FROM harvest_cache WHERE id = 1"
    ).fetchone()
    if not row:
        return {
            "lastSync": None,
            "durationMs": 0,
            "systemCount": 0,
            "clusterCount": 0,
            "riskCount": 0,
            "caseCount": 0,
            "isSyncing": _is_syncing or _resync_pending,
            "lastError": _last_sync_error,
        }
    return {
        "lastSync": row[0],
        "durationMs": row[1],
        "systemCount": row[2],
        "clusterCount": row[3],
        "riskCount": row[4],
        "caseCount": row[5],
        "isSyncing": _is_syncing or _resync_pending,
        "lastError": _last_sync_error,
    }


# ─────────────────────────────────────────────────────────────────────
# Multi-account cache layer
# ─────────────────────────────────────────────────────────────────────

_pending_lun_rows = {}   # serial -> [{uuid, svm, path, usableKiB, usedKiB}]: every LUN read by the running harvest, written to the LUN history when the account is saved
_pending_lun_lock = threading.Lock()


LUN_HISTORY_DAILY_DAYS = 180    # history rows newer than this are kept as they are (one per change)
LUN_HISTORY_GONE_DAYS = 400     # a LUN not seen for this long is deleted with its history
_lun_pruned_day = None


def _prune_lun_history(db, today=None):
    """Retention for lun_history / lun_latest, so the tables stay bounded: rows older than LUN_HISTORY_DAILY_DAYS are thinned to the LAST row of each
    month per LUN (the capacity at the end of that month; a series carries a row forward, so the shape is kept), and a LUN last seen more than
    LUN_HISTORY_GONE_DAYS ago is deleted with all of its rows. Returns (rows thinned, LUNs deleted)."""
    from datetime import date, timedelta
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    d0 = date.fromisoformat(today)
    thin_before = (d0 - timedelta(days=LUN_HISTORY_DAILY_DAYS)).isoformat()
    gone_before = (d0 - timedelta(days=LUN_HISTORY_GONE_DAYS)).isoformat()
    gone = db.execute("SELECT COUNT(*) FROM lun_latest WHERE last_seen < ?", (gone_before,)).fetchone()[0]
    if gone:
        db.execute("DELETE FROM lun_history WHERE (serial_number, lun_uuid) IN (SELECT serial_number, lun_uuid FROM lun_latest WHERE last_seen < ?)", (gone_before,))
        db.execute("DELETE FROM lun_latest WHERE last_seen < ?", (gone_before,))
    before = db.execute("SELECT COUNT(*) FROM lun_history").fetchone()[0]
    db.execute("""DELETE FROM lun_history WHERE snapshot_date < ? AND (serial_number, lun_uuid, snapshot_date) NOT IN
                  (SELECT serial_number, lun_uuid, MAX(snapshot_date) FROM lun_history WHERE snapshot_date < ?
                   GROUP BY serial_number, lun_uuid, strftime('%Y-%m', snapshot_date))""", (thin_before, thin_before))
    thinned = before - db.execute("SELECT COUNT(*) FROM lun_history").fetchone()[0]
    return thinned, gone


def _lun_growth(db, days=30):
    """Written-capacity growth of the LUNs that are 80% or more written, from lun_history. For each such LUN: the change in written KiB from the history row
    at (or just before) `days` days ago, or from its first row when it is younger, over the days between that row and the LUN's last_seen. LUNs with no
    earlier row (only one harvest so far) are left out. Returns {"days", "asOf", "g": {serial: {uuid: [deltaUsedKiB, spanDays]}}}."""
    from datetime import date, timedelta
    as_of = (db.execute("SELECT MAX(last_seen) FROM lun_latest").fetchone() or [None])[0]
    out = {"days": days, "asOf": as_of, "g": {}}
    if not as_of:
        return out
    cut = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    for serial, u, used_now, last_seen in db.execute("SELECT serial_number, lun_uuid, used_kib, last_seen FROM lun_latest WHERE usable_kib > 0 AND used_kib * 10 >= usable_kib * 8"):
        r = db.execute("SELECT snapshot_date, used_kib FROM lun_history WHERE serial_number=? AND lun_uuid=? AND snapshot_date <= ? ORDER BY snapshot_date DESC LIMIT 1", (serial, u, cut)).fetchone() \
            or db.execute("SELECT snapshot_date, used_kib FROM lun_history WHERE serial_number=? AND lun_uuid=? ORDER BY snapshot_date ASC LIMIT 1", (serial, u)).fetchone()
        if not r or r[1] is None:
            continue
        span = (date.fromisoformat(last_seen) - date.fromisoformat(r[0])).days
        if span > 0:
            out["g"].setdefault(serial, {})[u] = [used_now - r[1], span]
    return out


def _record_luns(db, account_id, systems, day=None):
    """Write the LUNs of the saved systems to lun_latest / lun_history. History gets a row only when a LUN is new or its size or written capacity changed."""
    day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    serials = {s.get("serialNumber") for s in (systems or []) if s.get("serialNumber")}
    with _pending_lun_lock:
        rows = {k: _pending_lun_rows.pop(k) for k in list(_pending_lun_rows) if k in serials}
    n_new = n_chg = n_all = 0
    for serial, luns in rows.items():
        prev = {r[0]: (r[1], r[2]) for r in db.execute("SELECT lun_uuid, usable_kib, used_kib FROM lun_latest WHERE serial_number = ?", (serial,))}
        for l in luns:
            u = l.get("uuid")
            if not u:
                continue
            n_all += 1
            cur = (l.get("usableKiB"), l.get("usedKiB"))
            if prev.get(u) != cur:
                db.execute("INSERT OR REPLACE INTO lun_history (serial_number, lun_uuid, snapshot_date, usable_kib, used_kib) VALUES (?,?,?,?,?)", (serial, u, day, cur[0], cur[1]))
                n_chg += 1; n_new += u not in prev
            db.execute("""INSERT INTO lun_latest (serial_number, lun_uuid, account_id, svm, path, usable_kib, used_kib, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?)
                          ON CONFLICT(serial_number, lun_uuid) DO UPDATE SET account_id=excluded.account_id, svm=excluded.svm, path=excluded.path, usable_kib=excluded.usable_kib,
                          used_kib=excluded.used_kib, last_seen=excluded.last_seen""", (serial, u, account_id, l.get("svm") or "", l.get("path") or "", cur[0], cur[1], day, day))
    if n_all:
        print(f"  [LUN-HISTORY] {n_all} LUNs recorded for account '{account_id}' ({n_new} new, {n_chg} with a history row)", flush=True)
    global _lun_pruned_day
    if n_all and _lun_pruned_day != day:   # retention runs once a day
        _lun_pruned_day = day
        _th, _gn = _prune_lun_history(db, day)
        if _th or _gn:
            print(f"  [LUN-HISTORY] retention: {_th} old rows thinned to month-end, {_gn} LUNs not seen for {LUN_HISTORY_GONE_DAYS} days removed", flush=True)


def _save_harvest_account(db, account_id, account_label, result, duration_ms=0):
    """Write one account's harvest result to its own cache row. Also mirrors
    the 'default' account into the legacy singleton harvest_cache table so
    every existing single-account code path (dozens of call sites reading
    `WHERE id = 1` directly) keeps working unchanged."""
    now = datetime.now(timezone.utc).isoformat()
    try:
        _record_luns(db, account_id, result.get("systems") or [])
    except Exception as _e:
        print(f"  [LUN-HISTORY] WARNING: not recorded: {_e}", flush=True)
    result_json = json.dumps(result, default=str)
    db.execute("""
        INSERT OR REPLACE INTO harvest_cache_accounts
        (account_id, account_label, result_json, harvested_at, duration_ms,
         system_count, cluster_count, risk_count, case_count, risk_instance_count)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        account_id, account_label, result_json, now, duration_ms,
        result.get("totalSystems", 0), result.get("totalClusters", 0),
        result.get("totalRisks", 0), result.get("totalCases", 0),
        result.get("totalRiskInstances", result.get("riskInstances", 0)),
    ))
    _write_cache_meta(db, account_id, account_label, now, duration_ms, result)
    db.commit()
    print(f"  [CACHE] Saved harvest for account '{account_id}' ({len(result_json)} bytes, {result.get('totalSystems', 0)} systems)", flush=True)
    if account_id == "default":
        _save_harvest(db, result, duration_ms)


# What /api/harvest sends, built once per cache version. The merged fleet is about 180 MB of JSON; it was parsed, merged and serialised again on every
# page load and sent uncompressed. It is now compressed once and reused until a harvest changes the cache.
_HARVEST_RESP = {'key': None, 'gz': b'', 'last_sync': ''}


_SLIM_RISK_FIELDS = ("riskDetail", "systemRiskDetail", "potentialImpact", "correctiveAction", "shortName", "fixedVersions")


def _slim_harvest(d):
    """Repeated bulk inside /api/harvest, sent once. A risk's CVE list (59 MB over 74,000 findings, 0.6 MB distinct) and a system's recommended drive
    firmware table (36 MB, 15 KB distinct) repeat on thousands of records; the browser parsed all of it and ran out of memory on a fleet of 2,300 systems.
    Each repeat becomes {"$ref": n} into d["_shared"]; the page puts the shared copy back after parsing (_expandSlim in app.js)."""
    shared, index = [], {}

    def ref(v, minlen=200):
        try:
            k = json.dumps(v, sort_keys=True, default=str)
        except Exception:
            return v
        if len(k) < minlen:
            return v
        i = index.get(k)
        if i is None:
            i = index[k] = len(shared)
            shared.append(v)
        return {"$ref": i}
    for sysrec in d.get("systems") or []:
        if not isinstance(sysrec, dict):
            continue
        v = sysrec.get("recommendedDriveFirmwares")
        if v:
            sysrec["recommendedDriveFirmwares"] = ref(v)
        for r in sysrec.get("risks") or []:
            if isinstance(r, dict):
                if r.get("cves"):
                    r["cves"] = ref(r["cves"])
                for k in _SLIM_RISK_FIELDS:
                    if r.get(k):
                        r[k] = ref(r[k], 40)
        for k in ("vservers", "shelves"):   # one entry per SVM or shelf: the same SVM layout repeats from system to system
            v = sysrec.get(k)
            if isinstance(v, list) and v:
                sysrec[k] = [ref(x, 150) for x in v]
    d["_shared"] = shared
    return d


def _resync_after_seconds():
    """How old the cache may get before opening the app starts a re-sync. Auto-refresh keeps the cache current on its own timer, so a page load only
    steps in when that timer has not (it is off, or the server was asleep): after the auto-refresh interval, or an hour when auto-refresh is off."""
    try:
        cfg = _load_config()
        if cfg.get('autoHarvestEnabled', True):
            return max(1.0, float(cfg.get('autoHarvestIntervalHours', 4) or 4)) * 3600
    except Exception:
        pass
    return 3600.0


def _cache_age_seconds(last_sync_iso):
    try:
        t = datetime.fromisoformat(str(last_sync_iso).replace('Z', '+00:00'))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds()
    except Exception:
        return float('inf')


def _fw_ver_key(v):
    """Sortable key for a firmware or release string: "13.12" < "13.13", "9.16.1P9" < "9.16.1P11", "19.2" < "19.2P1" (string comparison got these wrong)."""
    s = str(v or '')
    nums = [int(x) for x in re.findall(r'\d+', s.split('P')[0].split('p')[0])]
    pm = re.search(r'[Pp](\d+)', s)
    return (tuple(nums), int(pm.group(1)) if pm else 0)


def _raise_firmware_to_evidence(systems_out):
    """The hand-kept firmware baseline overrides Active IQ's recommended SP/BMC and BIOS versions, and it goes stale: a system running 13.12 was told
    the recommended version is 13.11. Nothing newer than what is already installed somewhere in the monitored fleet can be older than the
    recommendation, so for each model the recommended version is raised to the highest version found installed on that model. A baseline that is
    ahead of the fleet is left alone. Returns the number of systems changed."""
    seen = {}
    for s in systems_out:
        model = str(s.get('model') or s.get('platform') or '')
        for field in ('systemFirmware', 'motherboardFirmware'):
            fw = s.get(field) or {}
            cur = fw.get('currentVersion')
            if model and cur:
                seen.setdefault((model, field, fw.get('type') or ''), {}).setdefault(cur, 0)
                seen[(model, field, fw.get('type') or '')][cur] += 1
    best = {}
    for k, counts in seen.items():
        vs = sorted(counts, key=_fw_ver_key)
        # A version seen on one system only, far above the next one in the same line (15.95P1 against 15.14), is a backup-image reading after a power
        # cycle (NetApp KB CFBMC-2358), not a release: it must not become everyone's recommendation.
        while len(vs) >= 2 and counts[vs[-1]] == 1:
            top, nxt = _fw_ver_key(vs[-1])[0], _fw_ver_key(vs[-2])[0]
            if len(top) >= 2 and len(nxt) >= 2 and top[0] == nxt[0] and top[1] - nxt[1] > 20:
                vs.pop()
            else:
                break
        best[k] = vs[-1]
    changed = 0
    for s in systems_out:
        model = str(s.get('model') or s.get('platform') or '')
        for field in ('systemFirmware', 'motherboardFirmware'):
            fw = s.get(field)
            if not fw or not fw.get('currentVersion'):
                continue
            top = best.get((model, field, fw.get('type') or ''))
            rec = fw.get('recommendedVersion') or ''
            if top and (not rec or _fw_ver_key(top) > _fw_ver_key(rec)):
                fw['recommendedVersion'] = top
                fw['_recommendedSource'] = 'fleet_installed_max'
                changed += 1
    return changed


def _gql_page(token, query_text, tries=4, pause=3.0, sleep=None):
    """One page of a paged GraphQL query. A timeout, a dropped connection, a proxy error page or a 429/5xx answer is retried (pause, then twice
    as long, ...) up to `tries` times before it is reported. Returns (status, response, failed): failed is True when the last answer was still such an
    error and carried no systems. Errors that Active IQ itself reports about the query (a null field on one system, no privilege) are not retried."""
    sleep = sleep or time.sleep
    st, resp = 0, None
    for attempt in range(max(1, tries)):
        st, resp = _gql(token, query_text)
        if not isinstance(resp, dict):
            failed = True
        else:
            got = ((resp.get("data") or {}).get("systems") or {}).get("systems")
            msgs = [str(e.get("message", "")) for e in (resp.get("errors") or []) if isinstance(e, dict)]
            failed = (not got) and (st == 0 or st in (429, 500, 502, 503, 504) or any(m.startswith("Non-JSON response") for m in msgs)
                                    or bool(_error_codes(resp) & {"USER_API_RATE_LIMIT_EXCEEDED", "REQUEST_TIMEOUT"}))
        if not failed:
            return st, resp, False
        if attempt + 1 < tries:
            wait = pause * (2 ** attempt)
            print(f"  [HARVEST] Systems page failed (HTTP {st}); retry {attempt + 1}/{tries - 1} in {wait:.0f}s", flush=True)
            sleep(wait)
    return st, resp, True


def _keep_unseen_systems(systems, previous):
    """A harvest whose systems list ended early (a page kept failing) is a partial one. Returns `systems` plus the systems of the previous harvest
    that it lacks (by serial number), each marked, and how many were added."""
    seen = {x.get("serialNumber") for x in (systems or []) if isinstance(x, dict)}
    kept = []
    for x in previous or []:
        if isinstance(x, dict) and x.get("serialNumber") and x.get("serialNumber") not in seen:
            y = dict(x); y["_keptFromPreviousHarvest"] = True; kept.append(y)
    return list(systems or []) + kept, len(kept)


def _fetch_scope_rows(fetch, expected=None, tries=3, pause=5.0, sleep=None):
    """The systems of one watchlist scope for the LUN and volume inventory. `fetch()` returns (rows, blocked). A gateway error, or a list that stops early
    (Active IQ once answered 100 of a watchlist's 353 systems with no error), is asked again, pausing between tries, until there is a row for every serial in
    `expected` (a set; None skips that check). Rows of a later try only add systems the earlier ones lacked. Returns (rows, blocked, missing): missing is the
    number of expected serials that still have no row. A privilege block is final and is not asked again."""
    sleep = sleep or time.sleep
    have, extra, blocked = {}, [], False
    for attempt in range(max(1, tries)):
        got, blocked = fetch()
        for r in got or []:
            sn = r.get("serialNumber") if isinstance(r, dict) else None
            if sn is None:
                extra.append(r)
            elif sn not in have:
                have[sn] = r
        if blocked or (expected is not None and not expected):
            break
        if have and not (expected and (set(expected) - set(have))):
            break
        if attempt + 1 < tries:
            sleep(pause * (attempt + 1))
    missing = 0 if blocked else (len(set(expected) - set(have)) if expected else 0)   # a blocked scope is not an incomplete list: the harvest moves to the watchlists
    return list(have.values()) + extra, blocked, missing


def _keep_unfetched_lun_data(systems, previous, unfetched):
    """A system whose LUN and volume list did not come back at all (`unfetched`: its serial numbers) keeps the summary of the previous harvest, marked, so a
    gateway error does not blank it in the interface and the reports. Returns how many systems got it."""
    prev = {x.get("serialNumber"): x for x in previous or [] if isinstance(x, dict)}
    n = 0
    for s in systems or []:
        if isinstance(s, dict) and s.get("serialNumber") in unfetched and not s.get("lunVolumeSummary"):
            old = (prev.get(s.get("serialNumber")) or {}).get("lunVolumeSummary")
            if old:
                s["lunVolumeSummary"] = dict(old, keptFromPreviousHarvest=True)
                n += 1
    return n


# Collections the harvest reads late, one query each; a failed query leaves them empty.
_REFERENCE_COLLECTIONS = ("tamRecommendations", "tamSustainability", "tamOfficialHealthScore", "tamCaseSummary", "tamRisksCount", "tamWorkloadSummary", "tamSgForecast",
                          "tamCustomerHealthScores", "tamCustomerRecommendations", "tamSuccessPlans", "tamOsVersions", "tamRenewals", "watchlists")


def _keep_unseen_findings(result, previous, risks=False, cases=False, reference=False):
    """A harvest whose risk or case queries failed for some watchlists (Active IQ answered HTTP 401 once the access token had run out, a rate limit, a dropped
    connection) holds no risks or cases for the systems in them, and saving it as it stands makes every report read as if those systems had no findings. For each
    system that has none in this harvest, the records of the previous harvest for the same serial number are kept (the system is marked), and the collections the
    harvest reads late (recommendations, renewals, health scores, ...) that came back empty are kept the same way. Returns how many were kept."""
    kept = {"risks": 0, "cases": 0, "reference": 0}
    previous = previous or {}
    prev_sys = {x.get("serialNumber"): x for x in previous.get("systems") or [] if isinstance(x, dict) and x.get("serialNumber")}
    risk_ids = {r.get("riskId") for r in result.get("risks") or [] if isinstance(r, dict)}
    prev_defs = {r.get("riskId"): r for r in previous.get("risks") or [] if isinstance(r, dict)}
    case_ids = {c.get("caseId") for c in result.get("cases") or [] if isinstance(c, dict)}
    instances = 0
    for s in result.get("systems") or []:
        p = prev_sys.get(s.get("serialNumber")) if isinstance(s, dict) else None
        if not p:
            continue
        if risks and not s.get("risks") and p.get("risks"):
            s["risks"] = list(p["risks"])
            s["_risksKeptFromPreviousHarvest"] = True
            kept["risks"] += 1
            instances += len(p["risks"])
            for r in p["risks"]:
                rid = r.get("riskId") if isinstance(r, dict) else None
                if rid and rid not in risk_ids:
                    risk_ids.add(rid)
                    result.setdefault("risks", []).append(prev_defs.get(rid) or {k: v for k, v in r.items() if k not in ("systemRiskDetail", "acknowledgement", "riskTriggeredDate", "riskLastTriggeredDate", "fixedVersions")})
        if cases and not s.get("cases") and p.get("cases"):
            s["cases"] = list(p["cases"])
            s["_casesKeptFromPreviousHarvest"] = True
            kept["cases"] += 1
            for c in p["cases"]:
                cid = c.get("caseId") if isinstance(c, dict) else None
                if cid and cid not in case_ids:
                    case_ids.add(cid)
                    result.setdefault("cases", []).append(c)
    if reference:
        for k in _REFERENCE_COLLECTIONS:
            if not result.get(k) and previous.get(k):
                result[k] = previous[k]
                kept["reference"] += 1
    if kept["risks"]:
        result["totalRisks"] = len(result.get("risks") or [])
        result["totalRiskInstances"] = (result.get("totalRiskInstances") or 0) + instances
        result["riskInstances"] = result["totalRiskInstances"]
    if kept["cases"]:
        result["totalCases"] = len(result.get("cases") or [])
    return kept


def _harvest_guard(db, account_id, label, result, prev_result, notes=None):
    """A harvest that comes back much smaller than the one before is almost always a partial one (a failed lookup, a rate limit, a dropped
    connection), not customers that vanished. Customer and site lists are reference data keyed by id, so entries the new harvest lacks are
    kept from the previous one when the drop is 10% or more; every such case, and a large drop in systems, is saved as a warning the UI shows."""
    warnings = [f"{label}: {n}" for n in (notes or [])]
    try:
        old_all = prev_result or {}
        for key, name in (('customers', 'customers'), ('tamSites', 'sites')):
            new, old = result.get(key) or [], old_all.get(key) or []
            if len(old) >= 5 and len(new) <= 0.9 * len(old):
                seen = {x.get('id') for x in new if isinstance(x, dict)}
                keep = [x for x in old if isinstance(x, dict) and x.get('id') not in seen]
                if keep:
                    result[key] = list(new) + keep
                    warnings.append(f"{label}: {name} fell from {len(old)} to {len(new)}; {len(keep)} kept from the previous harvest")
        ns, os_ = len(result.get('systems') or []), len(old_all.get('systems') or [])
        if os_ >= 10 and ns <= 0.8 * os_:
            warnings.append(f"{label}: systems fell from {os_} to {ns}; check the harvest log for errors")
        if warnings:
            db.execute("CREATE TABLE IF NOT EXISTS harvest_warnings (account_id TEXT, created_at TEXT, message TEXT)")
            now = datetime.now(timezone.utc).isoformat()
            for w in warnings:
                db.execute("INSERT INTO harvest_warnings (account_id, created_at, message) VALUES (?, ?, ?)", (account_id, now, w))
                print(f"  [HARVEST] WARNING: {w}", flush=True)
            db.commit()
    except Exception as e:
        print(f"  [HARVEST] guard skipped: {e}", flush=True)


_FAIL_PREFIX = "Harvest failed: "


def _record_account_failure(account_id, label, error):
    """An account whose harvest fails (most often a refresh token Active IQ no longer accepts) used to leave only a line in the log, while the app went on
    showing that account's old data as if it were current. The failure is kept as a warning, shown in Settings, until a harvest of that account succeeds."""
    try:
        err = str(error)
        if "401" in err or "Token exchange" in err:
            msg = f"{label}: {_FAIL_PREFIX}Active IQ rejected the refresh token (HTTP 401). Renew the token in Settings > Connection; the account's data stays as it was at its last good harvest."
        else:
            msg = f"{label}: {_FAIL_PREFIX}{err[:200]}"
        db = _init_db()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS harvest_warnings (account_id TEXT, created_at TEXT, message TEXT)")
            db.execute("DELETE FROM harvest_warnings WHERE account_id = ? AND message LIKE ?", (account_id, f"%{_FAIL_PREFIX}%"))
            db.execute("INSERT INTO harvest_warnings (account_id, created_at, message) VALUES (?, ?, ?)", (account_id, datetime.now(timezone.utc).isoformat(), msg))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        print(f"  [HARVEST] could not record the failure of '{account_id}': {e}", flush=True)


def _clear_account_failure(account_id):
    try:
        db = _init_db()
        try:
            db.execute("CREATE TABLE IF NOT EXISTS harvest_warnings (account_id TEXT, created_at TEXT, message TEXT)")
            db.execute("DELETE FROM harvest_warnings WHERE account_id = ? AND message LIKE ?", (account_id, f"%{_FAIL_PREFIX}%"))
            db.commit()
        finally:
            db.close()
    except Exception:
        pass


def _doctor_run(test_tokens=False):
    """Connection check for the Settings page: each result is {id, status (ok | warn | fail | info), label, detail, hint}. It looks at the things that, in practice,
    stop a new install from getting data: no token, a proxy that answers for Active IQ, a TLS or DNS problem, a wrong clock, a token Active IQ rejects, a harvest that
    failed. Tokens are never read out or logged; a token test reports only the HTTP status."""
    import email.utils, socket
    out = []
    def add(cid, status, label, detail="", hint=""):
        out.append({"id": cid, "status": status, "label": label, "detail": detail, "hint": hint})
    try:
        ver = json.loads((SCRIPT_DIR / "version.json").read_text(encoding="utf-8")).get("version", "?")
    except Exception:
        ver = "?"
    add("version", "info", "AutoTAM version", f"{ver}; Python {sys.version.split()[0]}; {sys.platform}")

    accounts = _get_accounts()
    if not accounts:
        add("accounts", "fail", "Active IQ accounts", "No account with a refresh token is configured.", "Open Settings > Connection and add a refresh token.")
    else:
        for a_ in accounts:
            add("account", "ok", f"Account '{a_.get('label')}'", f"Refresh token present ({len(a_.get('refreshToken') or '')} characters)" + (f"; watchlist {a_.get('watchlistId')}" if a_.get("watchlistId") else "; whole account"))

    # proxy handling
    try:
        px = urllib.request.getproxies()
    except Exception:
        px = {}
    def _mask(u):
        try:
            p = urllib.parse.urlparse(u)
            return f"{p.scheme}://{p.hostname}:{p.port}" if p.port else f"{p.scheme}://{p.hostname}"
        except Exception:
            return "?"
    if os.environ.get("ARIA_NO_PROXY"):
        add("proxy", "info", "Proxy", "ARIA_NO_PROXY is set: every connection is made directly.")
    elif px:
        add("proxy", "info" if not _proxy_bypass else "warn", "Proxy", "System proxy in use: " + ", ".join(f"{k} {_mask(v)}" for k, v in px.items() if k in ("http", "https")) + ("; AutoTAM found that the proxy answered 401/407 and now connects directly." if _proxy_bypass else ""),
            "If Active IQ requests fail with 401 or 407 through this proxy, AutoTAM retries once without it. Set ARIA_NO_PROXY=1 to skip the proxy from the start." if not _proxy_bypass else "")
    else:
        add("proxy", "info", "Proxy", "No system proxy detected.")

    # reachability, TLS and clock
    skew = None
    seen = set()
    for label, url in (("Active IQ REST service", _rest_base()), ("Active IQ GraphQL service", _gql_url())):
        host = urllib.parse.urlparse(url).hostname
        if host in seen:
            continue
        seen.add(host)
        try:
            infos = socket.getaddrinfo(host, 443)
            ips = sorted({i[4][0] for i in infos})[:2]
        except Exception as e:
            add("dns", "fail", f"{label}: name lookup", f"{host}: {e}", "The machine cannot resolve this name. Check the network, VPN and DNS settings.")
            continue
        try:
            req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
            hdrs = None
            try:
                with _get_opener().open(req, timeout=12) as r:
                    code, hdrs = r.status, r.headers
            except urllib.error.HTTPError as e:
                code, hdrs = e.code, e.headers      # any HTTP answer proves the connection and TLS work
            add("net", "ok", f"{label}", f"{host} ({', '.join(ips)}) answered HTTP {code}; TLS verified.")
            if hdrs is not None and hdrs.get("Date") and skew is None:
                try:
                    skew = (datetime.now(timezone.utc) - email.utils.parsedate_to_datetime(hdrs.get("Date"))).total_seconds()
                except Exception:
                    pass
        except ssl.SSLError as e:
            add("tls", "fail", f"{label}: TLS", f"{host}: {e}", "A security gateway on this network may be re-signing HTTPS traffic. Add its root certificate to the system trust store, or set ARIA_CA_BUNDLE to a file with it.")
        except Exception as e:
            add("net", "fail", f"{label}", f"{host}: {e}", "The service could not be reached. Check the network, VPN and proxy settings.")
    if skew is not None:
        st = "ok" if abs(skew) < 120 else ("warn" if abs(skew) < 300 else "fail")
        add("clock", st, "Clock", f"This machine's clock differs from Active IQ's by {skew:+.0f} seconds.", "" if st == "ok" else "Token requests can fail when the clock is wrong. Set the system time automatically.")

    # tokens, on request
    if test_tokens:
        for a_ in accounts:
            try:
                status, raw = _rest("access_token", refresh_token=a_.get("refreshToken"))
            except Exception as e:
                add("token", "fail", f"Token exchange, account '{a_.get('label')}'", str(e)[:160], "")
                continue
            if status == 200 and _is_pat(a_.get("refreshToken")):
                try:
                    _st, _rs = _gql(a_.get("refreshToken"), _Q("pat_tokens"))
                    _tk = [t for t in (((_rs or {}).get("data") or {}).get("myPatTokens") or []) if isinstance(t, dict) and t.get("state") == "ACTIVE"]
                    if _st == 200 and _tk:
                        _dl = min((datetime.fromisoformat(str(t["expiresAt"]).replace("Z", "+00:00")) - datetime.now(timezone.utc)).days for t in _tk if t.get("expiresAt"))
                        add("token", "ok" if _dl > 14 else "warn", f"Personal access token, account '{a_.get('label')}'", f"Active IQ accepted the token; the earliest active token expires in {_dl} days.",
                            "" if _dl > 14 else "Create a new personal access token in Active IQ (API Services > Generate Token) and paste it in Settings > Connection as pat:<token> before it expires.")
                    else:
                        _dl = _pat_days_left(a_.get("patExpires"))
                        if _st == 200 and _dl is not None:
                            add("token", "ok" if _dl > 14 else "warn", f"Personal access token, account '{a_.get('label')}'", f"Active IQ did not list the token's expiry; the date saved in Settings is in {_dl} days.", "" if _dl > 14 else "Create a new personal access token in Active IQ and paste it in Settings > Connection as pat:<token> before it expires.")
                        else:
                            add("token", "ok" if _st == 200 else "fail", f"Personal access token, account '{a_.get('label')}'", "Active IQ answered, but did not list the token's expiry." if _st == 200 else f"Active IQ answered HTTP {_st}.", "")
                except Exception as e:
                    add("token", "warn", f"Personal access token, account '{a_.get('label')}'", f"The expiry could not be read: {str(e)[:120]}", "")
            elif status == 200:
                add("token", "ok", f"Token exchange, account '{a_.get('label')}'", "Active IQ accepted the refresh token.")
            elif status in (401, 403):
                add("token", "fail", f"Token exchange, account '{a_.get('label')}'", f"Active IQ answered HTTP {status}.",
                    "The refresh token is rejected: a refresh token is valid for 7 days and is replaced each time it is used, so one that was not used for 7 days has expired, and the whole chain of refresh tokens ends 90 days after the login that created it (it may also have been revoked or copied with extra characters). Create a new one in Active IQ and paste it in Settings > Connection." + (" A proxy is in use; if every account fails the same way, try ARIA_NO_PROXY=1." if px and not os.environ.get("ARIA_NO_PROXY") else ""))
            elif status == 429:
                add("token", "warn", f"Token exchange, account '{a_.get('label')}'", "Active IQ is rate limiting requests (HTTP 429).", "Wait a few minutes and try again.")
            else:
                add("token", "fail", f"Token exchange, account '{a_.get('label')}'", f"Active IQ answered HTTP {status}.", "")
    else:
        add("token", "info", "Token exchange", "Not tested. Use \"Also test the tokens\" to ask Active IQ to accept each refresh token.")

    # harvest state
    try:
        db = _init_db()
        try:
            metas = _load_all_accounts_meta(db)
            warns = _recent_harvest_warnings(db)
        finally:
            db.close()
        for acct_id, m in metas:
            when = m.get("harvested_at")
            add("harvest", "ok" if m.get("system_count") else "warn", f"Last harvest, '{m.get('accountLabel') or acct_id}'", f"{m.get('system_count', 0)} systems, {when or 'never'}")
        if not metas:
            add("harvest", "warn", "Harvest", "No harvest has completed yet.", "The first harvest of a large fleet takes a long time; the page shows its progress.")
        for w in warns[:5]:
            add("warning", "warn", "Harvest warning", str(w.get("message") if isinstance(w, dict) else w)[:240])
    except Exception as e:
        add("harvest", "warn", "Harvest state", f"Could not read it: {e}")
    if _is_syncing:
        add("sync", "info", "Harvest running now", ", ".join(f"{k}: {v}" for k, v in _harvest_progress.items() if k in ("account", "accountIndex", "accountTotal", "phase")))
    if _last_sync_error:
        add("sync", "warn", "Last harvest error", str(_last_sync_error)[:240])

    # reference data
    ref = SCRIPT_DIR / "data" / "reference_library.js"
    add("reference", "info", "Reference data", "A local reference file is present." if ref.exists() else "No local reference file; the server supplies live reference data (release list, end-of-availability, interoperability, firmware) instead.")
    return {"ok": True, "checks": out, "generatedAt": datetime.now(timezone.utc).isoformat(), "tokensTested": bool(test_tokens)}


# ── Risk acknowledgement (write-back) ──────────────────────────────────────────────────────────────────────────────────────────────
# Done here, not in the browser: the refresh tokens live on the server, each system belongs to one Active IQ account, and a write must use that account's token.
_ACK_JUSTIFICATIONS = ("RESOLUTION_PLANNED", "SYSTEM_DECOMMISSIONED", "RISK_ALLOWED", "WORKAROUND_APPLIED", "OTHER")


def _access_token_for(acct):
    status, raw = _rest("access_token", refresh_token=acct.get("refreshToken"))
    if status in (401, 403):
        raise Exception(f"Active IQ rejected the refresh token of account '{acct.get('label')}' (HTTP {status}); renew it in Settings > Connection")
    if status != 200:
        raise Exception(f"token exchange answered HTTP {status}")
    try:
        d = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        d = {}
    tok = (d.get("access_token") or d.get("accessToken")) if isinstance(d, dict) else None
    if not tok:
        s = raw.decode("utf-8", errors="replace").strip().strip('"')
        tok = s if len(s) > 30 else None
    if not tok:
        raise Exception("no access token in the response")
    return tok


def _ack_log_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS risk_ack_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, who TEXT DEFAULT '', account_id TEXT DEFAULT '', account_label TEXT DEFAULT '',
        risk_id TEXT NOT NULL, risk_title TEXT DEFAULT '', serials_json TEXT DEFAULT '[]', acknowledged INTEGER NOT NULL, justification TEXT DEFAULT '', comments TEXT DEFAULT '',
        expiry TEXT DEFAULT '', status TEXT DEFAULT '', message TEXT DEFAULT '', updated_count INTEGER DEFAULT 0, error TEXT DEFAULT '', dry_run INTEGER DEFAULT 0)""")


def _ack_run(body):
    """Acknowledge (or withdraw the acknowledgement of) one risk on a list of systems. Returns {ok, results:[{account, systems, status, message, updated, error}]}.
    body: {riskId, riskTitle?, serials[], acknowledge (default true), justification, comments, expiry ('YYYY-MM-DD')?, dryRun?}. With dryRun nothing is sent to the risk
    mutation: it only finds the owning account of each system and checks that Active IQ accepts that account's token."""
    risk_id = str(body.get("riskId") or "").strip()
    serials = list(dict.fromkeys(str(s).strip() for s in (body.get("serials") or []) if str(s).strip()))
    flag = body.get("acknowledge", True) is not False
    just = str(body.get("justification") or "OTHER").upper() if flag else "OTHER"
    comments = str(body.get("comments") or "").strip()[:500]
    if not flag and not comments:
        comments = "Acknowledgement withdrawn from AutoTAM"
    dry = bool(body.get("dryRun"))
    if not risk_id or not risk_id.replace("-", "").replace("_", "").isalnum():
        return {"ok": False, "error": "riskId is required"}
    if not serials:
        return {"ok": False, "error": "no systems given"}
    if len(serials) > 500:
        return {"ok": False, "error": "at most 500 systems per request"}
    if just not in _ACK_JUSTIFICATIONS:
        return {"ok": False, "error": "justification must be one of " + ", ".join(_ACK_JUSTIFICATIONS)}
    if flag and just == "OTHER" and not comments:
        return {"ok": False, "error": "a comment is required when the justification is Other"}
    expiry = None
    if flag and body.get("expiry"):
        try:
            d = datetime.strptime(str(body["expiry"])[:10], "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        except Exception:
            return {"ok": False, "error": "expiry must be a date (YYYY-MM-DD)"}
        if d <= datetime.now(timezone.utc):
            return {"ok": False, "error": "the expiry date must be in the future"}
        expiry = d.strftime("%Y-%m-%dT%H:%M:%SZ")
    accounts = {a["id"]: a for a in _get_accounts()}
    cfg = _load_config()
    who = (cfg.get("tamEmail") or cfg.get("tamName") or "AutoTAM").strip() or "AutoTAM"
    db = _init_db()
    try:
        _ack_log_table(db)
        owners, unknown = {}, []
        for i in range(0, len(serials), 400):
            part = serials[i:i + 400]
            rows = db.execute("SELECT serial_number, account_id FROM reporting_systems WHERE serial_number IN (%s)" % ",".join("?" * len(part)), part).fetchall()
            found = {r[0]: r[1] for r in rows}
            for s in part:
                a = found.get(s)
                if a in accounts:
                    owners.setdefault(a, []).append(s)
                else:
                    unknown.append(s)
        results = []
        if unknown:
            results.append({"account": "", "systems": len(unknown), "status": "NOT_SENT", "error": "no configured Active IQ account owns " + str(len(unknown)) + " of these systems", "serials": unknown[:20]})
        for acc_id, ss in owners.items():
            acct = accounts[acc_id]
            res = {"account": acct.get("label") or acc_id, "systems": len(ss), "serials": ss, "status": "", "message": "", "updated": 0, "error": ""}
            try:
                tok = _access_token_for(acct)
                if dry:
                    res["status"] = "DRY_RUN"; res["message"] = "Active IQ accepted the token; nothing was changed"
                else:
                    for i in range(0, len(ss), 100):
                        chunk = ss[i:i + 100]
                        variables = {"riskId": risk_id, "systemKeys": [{"serialNumber": s} for s in chunk], "ackBy": who, "flag": flag, "justification": just, "comments": comments, "expiry": expiry}
                        st, resp = _gql(tok, _Q("AckRisk"), variables)
                        errs = resp.get("errors") if isinstance(resp, dict) else None
                        if errs:
                            raise Exception("; ".join(str(e.get("message")) for e in errs)[:300])
                        out = ((resp.get("data") or {}).get("riskAcknowledge") or {}) if isinstance(resp, dict) else {}
                        res["status"] = str(out.get("status") or st)
                        res["message"] = str(out.get("message") or "")
                        res["updated"] += int(out.get("updatedCount") or 0)
            except Exception as e:
                res["error"] = str(e)[:300]
            results.append(res)
            db.execute("INSERT INTO risk_ack_log (created_at, who, account_id, account_label, risk_id, risk_title, serials_json, acknowledged, justification, comments, expiry, status, message, updated_count, error, dry_run) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (datetime.now(timezone.utc).isoformat(), who, acc_id, res["account"], risk_id, str(body.get("riskTitle") or "")[:200], json.dumps(ss), 1 if flag else 0, just, comments,
                        expiry or "", res["status"], res["message"], res["updated"], res["error"], 1 if dry else 0))
        db.commit()
    finally:
        db.close()
    return {"ok": all(not r.get("error") for r in results), "dryRun": dry, "acknowledge": flag, "results": results}


# ── Success Plan write-back (server side) ───────────────────────────────────────────────────────────────────
# Like the risk acknowledgement above, the write is made here with the refresh token of the Active IQ account that owns the customer: the tokens are kept in
# this server's configuration, so the browser does not need its own copy. Only the six Success Plan operations are accepted, and the query text is the
# one in api_queries.json (never text sent by the browser), so this cannot be used as a general write channel.
_SP_OPS = ("CreateCSP", "CreateCSPMilestone", "CreateCSPAction", "UpdateCSP", "UpdateCSPMilestone", "UpdateCSPAction")


def _sp_account(body):
    accounts = {a["id"]: a for a in _get_accounts()}
    acct = accounts.get(str(body.get("accountId") or ""))
    if not acct and len(accounts) == 1:
        acct = list(accounts.values())[0]
    return acct


def _sp_accounts(body):
    """The Active IQ accounts a plan write may use, best first: the one named (id or label), then the others the browser lists (a customer can sit in more than one account)."""
    allacc = _get_accounts(); byid = {a["id"]: a for a in allacc}; bylab = {str(a.get("label") or "").strip().lower(): a for a in allacc}
    out = []
    for k in [body.get("accountId")] + list(body.get("accountIds") or []):
        k = str(k or "").strip()
        acct = byid.get(k) or bylab.get(k.lower())
        if acct and acct not in out:
            out.append(acct)
    if not out and len(allacc) == 1:
        out = [allacc[0]]
    return out


_SP_DENIED = re.compile(r"access is restricted|not authori[sz]ed|forbidden|permission|access denied", re.I)


def _sp_denied(resp):
    errs = resp.get("errors") if isinstance(resp, dict) else None
    return bool(errs) and all(_SP_DENIED.search(str((e or {}).get("message") or "")) for e in errs)


def _sp_mutate(body):
    """Run one Success Plan operation (or check that it could be run). body: {op, accountId, accountIds, variables}. op 'check' only exchanges the token.
    The accounts are tried in order; the next one is tried only when Active IQ refuses the write for lack of access (nothing was written then)."""
    op = str(body.get("op") or "")
    accts = _sp_accounts(body)
    if not accts:
        return {"ok": False, "code": "NO_ACCOUNT", "error": "no Active IQ account with a saved refresh token owns this customer"}
    if op == "check":
        err = ""
        for acct in accts:
            try:
                _access_token_for(acct)
                return {"ok": True, "account": acct.get("label") or acct.get("id")}
            except Exception as e:
                err = str(e)[:300]
        return {"ok": False, "code": "TOKEN", "error": err}
    if op not in _SP_OPS:
        return {"ok": False, "code": "OP", "error": "operation not allowed"}
    variables = body.get("variables")
    if not isinstance(variables, dict):
        return {"ok": False, "code": "ARGS", "error": "variables are required"}
    last = None; tried = []
    for acct in accts:
        label = acct.get("label") or acct.get("id")
        try:
            tok = _access_token_for(acct)
            st, resp = _gql(tok, _Q(op), variables)
        except Exception as e:
            last = {"ok": False, "code": "TOKEN", "error": str(e)[:300]}; tried.append(label)
            continue
        print(f"  [SUCCESS-PLAN] {op} for account '{label}': HTTP {st}", flush=True)
        tried.append(label)
        last = {"ok": True, "status": st, "response": resp if isinstance(resp, dict) else {}, "account": label, "tried": list(tried)}
        if not _sp_denied(resp):
            return last
    return last


def _purge_account_cache(db, account_ids):
    """An account removed in Settings is a deliberate choice, not a failure: its cached harvest is PARKED (kept for good, never expired) so the interface stops showing its systems
    while the data is still there if the account is added again (_restore_parked_cache). Only its harvest warnings are dropped. If parking fails the cache is left where it is."""
    n = 0
    db.execute("CREATE TABLE IF NOT EXISTS harvest_cache_parked (account_id TEXT, account_label TEXT, result_json TEXT, harvested_at TEXT, duration_ms INTEGER DEFAULT 0, "
               "system_count INTEGER DEFAULT 0, cluster_count INTEGER DEFAULT 0, risk_count INTEGER DEFAULT 0, case_count INTEGER DEFAULT 0, risk_instance_count INTEGER DEFAULT 0, parked_at TEXT)")
    for aid in account_ids:
        try:
            db.execute("DELETE FROM harvest_cache_parked WHERE account_id = ?", (aid,))
            db.execute("INSERT INTO harvest_cache_parked SELECT account_id, account_label, result_json, harvested_at, duration_ms, system_count, cluster_count, risk_count, case_count, "
                       "risk_instance_count, ? FROM harvest_cache_accounts WHERE account_id = ?", (datetime.now(timezone.utc).isoformat(), aid))
            n += db.execute("DELETE FROM harvest_cache_accounts WHERE account_id = ?", (aid,)).rowcount
            db.execute("DELETE FROM harvest_cache_meta WHERE account_id = ?", (aid,))
            db.commit()
        except sqlite3.Error as e:
            db.rollback()
            print(f"  [CONFIG] Could not park the cached data of removed account {aid}: {e}; it stays in the cache", flush=True)
        try:
            db.execute("DELETE FROM harvest_warnings WHERE account_id = ?", (aid,)); db.commit()
        except sqlite3.Error:
            pass
    return n


def _restore_parked_cache(db, accounts):
    """An account added again gets its parked cache back at once (matched by id, else by label), so its systems show before the first new harvest finishes."""
    n = 0
    try:
        db.execute("SELECT 1 FROM harvest_cache_parked LIMIT 1")
    except sqlite3.Error:
        return 0
    for a in accounts:
        aid, lab = a.get("id"), str(a.get("label") or "").strip().lower()
        try:
            if db.execute("SELECT 1 FROM harvest_cache_accounts WHERE account_id = ?", (aid,)).fetchone():
                continue
            row = db.execute("SELECT rowid FROM harvest_cache_parked WHERE account_id = ? ORDER BY parked_at DESC LIMIT 1", (aid,)).fetchone()
            if not row and lab:
                row = db.execute("SELECT rowid FROM harvest_cache_parked WHERE lower(trim(account_label)) = ? ORDER BY parked_at DESC LIMIT 1", (lab,)).fetchone()
            if not row:
                continue
            old_id = db.execute("SELECT account_id FROM harvest_cache_parked WHERE rowid = ?", (row[0],)).fetchone()[0]
            # the harvest carries its account id on every system and the interface matches on it: stamp the id the account has now
            res = "result_json" if old_id == aid else "replace(result_json, ?, ?)"
            args = (aid, row[0]) if old_id == aid else (aid, old_id, aid, row[0])
            db.execute("INSERT OR REPLACE INTO harvest_cache_accounts SELECT ?, account_label, " + res + ", harvested_at, duration_ms, system_count, cluster_count, risk_count, case_count, "
                       "risk_instance_count FROM harvest_cache_parked WHERE rowid = ?", args)
            db.execute("DELETE FROM harvest_cache_parked WHERE rowid = ?", (row[0],))
            db.commit(); n += 1
            print(f"  [CONFIG] Account '{a.get('label') or aid}' added again: its parked cached data is back", flush=True)
        except sqlite3.Error as e:
            db.rollback()
            print(f"  [CONFIG] Could not restore the parked cache of '{a.get('label') or aid}': {e}", flush=True)
    return n


def _restore_parked_for_configured(db):
    """Every enabled account that has no cached harvest but a parked one (matched by id, else by label) gets it back: an account added again, or one that was already in the saved
    settings when the server started, shows its systems before its first new harvest finishes."""
    try:
        accts = [a for a in _get_accounts() if a.get("id") and a.get("id") != "default" and a.get("enabled", True)]
        have = {r[0] for r in db.execute("SELECT account_id FROM harvest_cache_accounts")}
        missing = [a for a in accts if a["id"] not in have]
        return _restore_parked_cache(db, missing) if missing else 0
    except Exception:
        return 0


def _migrate_account_cache(db, moves):
    """Carry the cached harvest, its meta row and the warnings of an account over to its new id ({old id: new id}); used when Settings re-saves the same account under a new id
    (the token was pasted into a fresh row), so the interface keeps showing the cached data instead of going blank until a full pull finishes."""
    n = 0
    for old, new in moves.items():
        for tbl in ("harvest_cache_accounts", "harvest_cache_meta", "harvest_warnings"):
            try:
                n += db.execute(f"UPDATE {tbl} SET account_id = ? WHERE account_id = ?", (new, old)).rowcount
            except sqlite3.Error:
                pass
    db.commit()
    return n


def _recent_harvest_warnings(db, days=14):
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        rows = db.execute("SELECT account_id, created_at, message FROM harvest_warnings WHERE created_at > ? ORDER BY created_at DESC LIMIT 60", (cutoff,)).fetchall()
        ids = {a["id"] for a in _get_accounts()} | {"default"}
        rows = [r for r in rows if r[0] in ids]
        def _t(x):
            try:
                return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
            except Exception:
                return datetime.min.replace(tzinfo=timezone.utc)
        latest = {}   # a warning belongs to one harvest; once a later harvest of the account has run, the older ones are history (the harvest kept the earlier data)
        for r in rows:
            latest[r[0]] = max(latest.get(r[0], datetime.min.replace(tzinfo=timezone.utc)), _t(r[1]) if _t(r[1]).tzinfo else _t(r[1]).replace(tzinfo=timezone.utc))
        rows = [r for r in rows if (_t(r[1]) if _t(r[1]).tzinfo else _t(r[1]).replace(tzinfo=timezone.utc)) >= latest[r[0]] - timedelta(minutes=45)]
        return [{'account': r[0], 'at': r[1], 'message': r[2]} for r in rows][:20]
    except Exception:
        return []


def _load_cached_account(db, account_id):
    """Load one account's cached harvest result. Returns (result, meta) or (None, None)."""
    row = db.execute(
        "SELECT result_json, account_label, harvested_at, duration_ms, system_count, "
        "cluster_count, risk_count, case_count, risk_instance_count "
        "FROM harvest_cache_accounts WHERE account_id = ?", (account_id,)
    ).fetchone()
    if not row:
        return None, None
    result = json.loads(row[0])
    meta = {
        "accountId": account_id, "accountLabel": row[1], "harvested_at": row[2],
        "duration_ms": row[3], "system_count": row[4], "cluster_count": row[5],
        "risk_count": row[6], "case_count": row[7], "risk_instance_count": row[8],
    }
    return result, meta


_META_COLS = "account_id, account_label, harvested_at, duration_ms, system_count, cluster_count, risk_count, case_count, risk_instance_count"


def _ensure_cache_meta_table(db):
    db.execute("CREATE TABLE IF NOT EXISTS harvest_cache_meta (account_id TEXT PRIMARY KEY, account_label TEXT, harvested_at TEXT, duration_ms INTEGER, "
               "system_count INTEGER, cluster_count INTEGER, risk_count INTEGER, case_count INTEGER, risk_instance_count INTEGER)")


def _write_cache_meta(db, account_id, account_label, harvested_at, duration_ms, result):
    """The counts and timestamps of a cached harvest, in a table of their own. In harvest_cache_accounts they sit after the result (140 MB or more), and
    SQLite has to read through the whole result to reach them: every status poll and page load cost about 8 seconds on the single-threaded server."""
    _ensure_cache_meta_table(db)
    db.execute("INSERT OR REPLACE INTO harvest_cache_meta (" + _META_COLS + ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        account_id, account_label, harvested_at, duration_ms, result.get("totalSystems", 0), result.get("totalClusters", 0),
        result.get("totalRisks", 0), result.get("totalCases", 0), result.get("totalRiskInstances", result.get("riskInstances", 0))))


def _load_all_accounts_meta(db):
    """Load every account's harvest METADATA only -- no result_json, no
    JSON parsing. Use this instead of _load_all_accounts_cached() whenever
    the caller only needs counts/timestamps (e.g. /api/sync-status), not
    the actual systems/risks/cases. The full result_json blob can be tens
    of megabytes across two accounts; parsing it just to read
    system_count off the metadata columns (which are already stored
    separately) was the dominant cost of every /api/sync-status poll.
    Returns list of (account_id, meta) -- no result payload.
    """
    _ensure_cache_meta_table(db)
    ids = {r[0] for r in db.execute("SELECT account_id FROM harvest_cache_accounts").fetchall()}   # the first column: cheap
    have = {r[0] for r in db.execute("SELECT account_id FROM harvest_cache_meta").fetchall()}
    if ids - have:
        # first run after this change (or a row written by older code): read the slow way once and keep the answer
        for row in db.execute(
            "SELECT account_id, account_label, harvested_at, duration_ms, system_count, cluster_count, risk_count, case_count, risk_instance_count "
            "FROM harvest_cache_accounts"
        ).fetchall():
            db.execute("INSERT OR REPLACE INTO harvest_cache_meta (" + _META_COLS + ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        db.commit()
    rows = db.execute("SELECT " + _META_COLS + " FROM harvest_cache_meta").fetchall()
    out = []
    for row in rows:
        if row[0] not in ids:
            continue
        meta = {
            "accountId": row[0], "accountLabel": row[1], "harvested_at": row[2],
            "duration_ms": row[3], "system_count": row[4], "cluster_count": row[5],
            "risk_count": row[6], "case_count": row[7], "risk_instance_count": row[8],
        }
        out.append((row[0], meta))
    return out


def _load_all_accounts_cached(db):
    """Load every account's cached harvest. Returns list of (account_id, result, meta)."""
    rows = db.execute(
        "SELECT account_id, account_label, result_json, harvested_at, duration_ms, "
        "system_count, cluster_count, risk_count, case_count, risk_instance_count "
        "FROM harvest_cache_accounts"
    ).fetchall()
    out = []
    for row in rows:
        try:
            result = json.loads(row[2])
        except Exception:
            continue
        meta = {
            "accountId": row[0], "accountLabel": row[1], "harvested_at": row[3],
            "duration_ms": row[4], "system_count": row[5], "cluster_count": row[6],
            "risk_count": row[7], "case_count": row[8], "risk_instance_count": row[9],
        }
        out.append((row[0], result, meta))
    return out


# ─────────────────────────────────────────────────────────────────────
# Historical trend snapshots
# ─────────────────────────────────────────────────────────────────────
# One row per (system, calendar day). Re-syncing multiple times in the same
# UTC day overwrites that day's row rather than accumulating noise — the
# point is week/month/quarter/year-over-year comparison, not intraday
# tracking. The full history is kept (owner rule): nothing is deleted. Rows are small
# (one compact JSON per system per day). _SNAPSHOT_RETENTION_DAYS is only the default
# look-back of the per-system history read, not a deletion limit.
_SNAPSHOT_RETENTION_DAYS = 400


def _snapshot_cfg(s):
    """The state of one system worth comparing with a later day (Time Machine): version and lifecycle, capacity, health, firmware, licences, flags.
    Only fields Active IQ reported; a field it did not report is left out, never guessed. Kept small: one flat dict of scalars."""
    def d10(v):
        v = str(v or "")
        return v[:10] or None
    def first(v):
        return v[0] if isinstance(v, list) and v else v
    sp, mb, dq = first(s.get("systemFirmware")), s.get("motherboardFirmware") or {}, s.get("diskQualificationPackage") or {}
    lic = []
    for x in (s.get("licenses") or []):
        if isinstance(x, dict):
            nm = x.get("name") or x.get("licenseName") or x.get("package") or x.get("feature")
            if nm:
                lic.append(str(nm))
        elif x:
            lic.append(str(x))
    sus = s.get("sustainabilityScores")
    sus = sus[0].get("scorePercentage") if isinstance(sus, list) and sus and isinstance(sus[0], dict) else None
    shelves = s.get("shelves")
    aus = s.get("autoUpdateSettings")
    cfg = {
        "model": s.get("model"), "platform": s.get("platform"), "cluster": s.get("clusterName"),
        "swRec": s.get("swRecMin"), "swEofs": d10(s.get("swEndOfFullSupport")), "swEols": d10(s.get("swEndOfLimitedSupport")), "hwEos": d10(s.get("hwEndOfSupport")),
        "health": s.get("aiqHealthScore"), "asup": s.get("asupStatus"), "asupDate": d10(s.get("latestAsupDate")),
        "autoUpdate": s.get("autoUpdateEnabled"), "autoUpdateSettings": ",".join(f"{k}:{v}" for k, v in sorted(aus.items())) if isinstance(aus, dict) else None,
        "metroCluster": s.get("isMetroCluster"), "fabricPool": s.get("isFabricPool"),
        "usableTB": s.get("clusterUsableCapacityTB"), "rawTB": s.get("clusterRawCapacityTB"), "usedTB": s.get("clusterPhysicalUsedTB"),
        "logicalTB": s.get("clusterLogicalUsedTB"), "dataReduction": s.get("dataReductionRatio"), "utilPct": s.get("clusterCapacityUtilPct"),
        "spCur": sp.get("currentVersion") if isinstance(sp, dict) else None, "spRec": sp.get("recommendedVersion") if isinstance(sp, dict) else None,
        "biosCur": mb.get("currentVersion") if isinstance(mb, dict) else None, "biosRec": mb.get("recommendedVersion") if isinstance(mb, dict) else None,
        "dqpCur": dq.get("currentVersion") if isinstance(dq, dict) else None, "dqpRec": dq.get("recommendedVersion") if isinstance(dq, dict) else None,
        "licenses": sorted(set(lic)) or None, "shelves": len(shelves) if isinstance(shelves, list) else None,
        "sustain": sus, "techRefresh": s.get("techRefreshStatus"), "serviceLevel": s.get("serviceLevel"), "ha": s.get("isHAConfigured"),
    }
    return {k: v for k, v in cfg.items() if v not in (None, "")}


def _raw_capture(db, token, account_id, watchlists, phase=None):
    """After a harvest: keep every field the public Active IQ schema publishes (tools/aiq_raw_capture.py) in the table aiq_raw, for decisions later. Once a day per account,
    never longer than ARIA_RAW_CAPTURE_MINUTES (default 180); ARIA_RAW_CAPTURE=0 turns it off. Never raises."""
    try:
        if str(SCRIPT_DIR / "tools") not in sys.path:
            sys.path.insert(0, str(SCRIPT_DIR / "tools"))
        import aiq_raw_capture as rc
        if not rc.enabled():
            return None
        rc.init_db(db)
        if not rc.due(db, account_id):
            print("  [RAW] The capture for this account is less than a week old; skipped", flush=True)
            return None
        schema, published = rc.load_schema(DATA_ROOT / "data")
        if schema is None:
            print(f"  [RAW] Not captured: {published}", flush=True)
            return None
        if phase:
            phase("Capturing every published Active IQ field...")
        minutes = int(os.environ.get("ARIA_RAW_CAPTURE_MINUTES") or 180)
        cap = rc.Capture(db, account_id, lambda text: _gql_live(token, text), schema, published, watchlists, budget_s=minutes * 60, log=lambda m: print("  [RAW] " + m, flush=True))
        print(f"  [RAW] Capturing every published field (schema of {published}); up to {minutes} minutes", flush=True)
        status, st = cap.run()
        print(f"  [RAW] {status}: {st['calls']} calls, {st['new']} new, {st['changed']} changed, {st['unchanged']} unchanged values; "
              f"{len(st['packsFailed'])} query groups and {len(st['rootsFailed'])} account queries failed" + (f"; {st['stopped']}" if st['stopped'] else ""), flush=True)
        return st
    except Exception as e:
        print(f"  [RAW] Capture failed: {e}", flush=True)
        return None


def _capture_snapshots(db, result):
    """Extract a small per-system metrics record from a completed harvest and
    store it as today's dated snapshot, for later trend comparison (vs last
    week/month/quarter/year). Cheap and best-effort: never raises, since a
    snapshot-capture failure must not take down the harvest it's attached to.
    """
    try:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        now_iso = datetime.now(timezone.utc).isoformat()
        systems = result.get("systems") or []
        wl_of = {}
        for w in (result.get("watchlists") or []):
            wid = str(w.get("watchListId") or w.get("watchlistId") or w.get("id") or "")
            for sn in (w.get("systemSerials") or w.get("system_serials") or []):
                wl_of.setdefault(str(sn), set()).add(wid)
        existing_today_platform = {}   # serial -> platform already captured today, read before this account's rows are written, so a disagreeing account can't blindly overwrite one with no tie-break
        try:
            for _sn, _sj in db.execute("SELECT serial_number, snapshot_json FROM system_snapshots WHERE snapshot_date = ?", (today,)):
                try:
                    existing_today_platform[_sn] = json.loads(_sj).get("platform")
                except Exception:
                    pass
        except Exception:
            pass
        rows = []
        for s in systems:
            serial = s.get("serialNumber")
            if not serial:
                continue
            if serial in existing_today_platform:
                _winner_pl = _platform_tiebreak_storagegrid(existing_today_platform[serial], s.get("platform"))
                if _winner_pl is not None and _winner_pl == existing_today_platform[serial]:
                    continue   # today's already-captured row (StorageGRID) wins the tie-break; this account's disagreeing (non-StorageGRID) report is dropped, not written over it
            risks = s.get("risks") or []
            cases = s.get("cases") or []
            risk_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
            for r in risks:
                sev = str(r.get("severity") or "").lower()
                if sev in risk_counts:
                    risk_counts[sev] += 1
            open_critical_cases = sum(
                1 for c in cases
                if str(c.get("status") or "").upper() not in ("CLOSED", "CANCELLED")
                and str(c.get("highestPriority") or c.get("priority") or "").upper().startswith(("S1", "P1", "S2", "P2", "CRITICAL", "HIGH"))
            )
            _fw = s.get("systemFirmware")
            _fw = _fw[0] if isinstance(_fw, list) and _fw else _fw
            snap = {
                "cfg": _snapshot_cfg(s),
                "riskIds": sorted({str(r.get("riskId")) for r in risks if r.get("riskId") is not None}),
                "watchlists": sorted(wl_of.get(str(serial), set())),
                "spVersion": (_fw or {}).get("currentVersion") if isinstance(_fw, dict) else None,
                "systemName": s.get("systemName", ""),
                "customerName": s.get("customerName", ""),
                "platform": s.get("platform", ""),
                "osVersion": s.get("osVersion", ""),
                "efficiencyRatio": s.get("efficiencyRatio"),
                "fabricPoolTieredTB": (s.get("efficiency") or {}).get("fabricPoolTieredTB") if isinstance(s.get("efficiency"), dict) else None,
                "riskCounts": risk_counts,
                "caseCount": len(cases),
                "openCriticalCases": open_critical_cases,
                "isHAConfigured": s.get("isHAConfigured"),
                "isARPEnabled": s.get("isARPEnabled"),
                "snapMirrorCount": s.get("snapMirrorCount"),
                "contractEndDate": s.get("contractEndDate", ""),
                "contractActive": s.get("contractActive"),
            }
            rows.append((serial, today, s.get("customerName", ""), s.get("systemName", ""), json.dumps(snap), now_iso))
        if not rows:
            return
        db.executemany("""
            INSERT OR REPLACE INTO system_snapshots
            (serial_number, snapshot_date, customer_name, system_name, snapshot_json, captured_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, rows)
        db.commit()
        print(f"  [SNAPSHOT] Captured {len(rows)} system snapshot(s) for {today}", flush=True)
    except Exception as e:
        print(f"  [SNAPSHOT] Capture failed (non-fatal): {e}", flush=True)


def _get_system_history(db, serial_number, days=36500):
    """Return this system's dated snapshots, oldest first, each as
    {date, ...snapshot fields}. Used for week/month/quarter/year trend
    comparisons in the UI and in deliverables."""
    rows = db.execute("""
        SELECT snapshot_date, snapshot_json FROM system_snapshots
        WHERE serial_number = ? AND snapshot_date >= date('now', ?)
        ORDER BY snapshot_date ASC
    """, (serial_number, f"-{days} days")).fetchall()
    out = []
    for date_str, snap_json in rows:
        try:
            rec = json.loads(snap_json)
        except Exception:
            continue
        rec["date"] = date_str
        out.append(rec)
    return out


def _maybe_send_webhook_alert(db, result, account_label):
    """After a harvest completes, compare this account's fleet-wide critical
    risk count and near-term contract expirations against the most recent
    PRIOR day's system_snapshots to see if anything genuinely NEW appeared,
    and POST a summary to a configured webhook URL if so. Everything else in
    this tool is pull-based (open the app, generate a report) -- there was no
    way to be told something changed without checking. Best-effort: never
    raises, since a notification failure must not break the harvest it's
    attached to. Uses only stdlib urllib -- no new dependency.
    """
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
        webhook_url = (cfg.get("webhookUrl") or "").strip()
        if not webhook_url or not cfg.get("webhookEnabled"):
            return

        systems = result.get("systems") or []
        today_critical = sum(1 for s in systems for r in (s.get("risks") or []) if str(r.get("severity") or "").lower() == "critical")
        today_expiring30 = sum(
            1 for s in systems
            if (s.get("contracts") or {}).get("daysRemaining") is not None
            and 0 <= (s.get("contracts") or {}).get("daysRemaining", 999) <= 30
        )

        # Most recent PRIOR distinct date's totals (excludes today, which
        # _capture_snapshots already wrote before this function is called).
        prev_date_row = db.execute("""
            SELECT snapshot_date FROM system_snapshots
            WHERE snapshot_date < date('now') ORDER BY snapshot_date DESC LIMIT 1
        """).fetchone()
        prev_critical, prev_expiring30 = None, None
        if prev_date_row:
            prev_rows = db.execute(
                "SELECT snapshot_json FROM system_snapshots WHERE snapshot_date = ?",
                (prev_date_row[0],)
            ).fetchall()
            prev_critical, prev_expiring30 = 0, 0
            for (snap_json,) in prev_rows:
                try:
                    snap = json.loads(snap_json)
                except Exception:
                    continue
                prev_critical += int((snap.get("riskCounts") or {}).get("critical") or 0)

        critical_delta = (today_critical - prev_critical) if prev_critical is not None else None
        # Only alert on a genuine INCREASE (or the very first harvest ever,
        # where there's nothing to compare against and silence would hide a
        # real critical count from a brand-new deployment) -- a decrease or
        # unchanged count is not something anyone needs pinged about.
        should_alert = (critical_delta is not None and critical_delta > 0) or (prev_critical is None and today_critical > 0)
        if not should_alert:
            return

        lines = [f"AutoTAM Alert: {account_label}"]
        if critical_delta is not None and critical_delta > 0:
            lines.append(f"Critical risks increased by {critical_delta} (was {prev_critical}, now {today_critical}).")
        else:
            lines.append(f"{today_critical} critical risk(s) across {len(systems)} system(s) (first harvest, no prior baseline).")
        if today_expiring30 > 0:
            lines.append(f"{today_expiring30} system(s) with support contracts expiring within 30 days.")
        payload = {
            "text": "\n".join(lines),  # Slack/Teams-compatible top-level "text" field
            "account": account_label,
            "criticalRisks": today_critical,
            "criticalRisksDelta": critical_delta,
            "contractsExpiring30d": today_expiring30,
            "systemCount": len(systems),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10).read()
        print(f"  [WEBHOOK] Alert sent for {account_label}: critical={today_critical} (delta={critical_delta})", flush=True)
    except Exception as e:
        print(f"  [WEBHOOK] Alert failed (non-fatal): {e}", flush=True)


# What the trend needs from each snapshot, kept in memory per day. Reading and parsing every snapshot of 90 days (tens of thousands of rows) took seconds on every
# request; a past day does not change, so it is read once, and the newest day is read again only when its rows changed.
_TREND_KEEP = ("riskCounts", "openCriticalCases", "isARPEnabled", "contractEndDate", "contractActive", "efficiencyRatio")
_trend_cache = {"days": {}, "stamp": {}}


def _trend_cache_clear():
    with _trend_lock:
        _trend_cache.update({"db": None, "days": {}, "stamp": {}})
_trend_lock = threading.Lock()


def _trend_days(db, days):
    """{date: {serial: (customer, compact snapshot)}} for the last `days` days."""
    dates = [r[0] for r in db.execute("SELECT DISTINCT snapshot_date FROM system_snapshots WHERE snapshot_date >= date('now', ?) ORDER BY snapshot_date", (f"-{days} days",)).fetchall()]
    with _trend_lock:
        try:
            where = str(db.execute("PRAGMA database_list").fetchone()[2] or "")
        except Exception:
            where = ""
        if _trend_cache.get("db") != where:   # another database file (or none on disk): nothing kept applies
            _trend_cache.update({"db": where, "days": {}, "stamp": {}})
        cache, stamps = _trend_cache["days"], _trend_cache["stamp"]
        for d in list(cache):
            if d not in dates and d < (dates[0] if dates else d):
                cache.pop(d, None); stamps.pop(d, None)
        for d in dates:
            st = db.execute("SELECT COUNT(*), MAX(captured_at) FROM system_snapshots WHERE snapshot_date = ?", (d,)).fetchone()
            if d in cache and stamps.get(d) == tuple(st):
                continue
            day = {}
            for serial, cust, snap_json in db.execute("SELECT serial_number, customer_name, snapshot_json FROM system_snapshots WHERE snapshot_date = ?", (d,)):
                try:
                    rec = json.loads(snap_json)
                except Exception:
                    continue
                day[str(serial)] = (cust, {k: rec.get(k) for k in _TREND_KEEP})
            cache[d], stamps[d] = day, tuple(st)
        return {d: cache[d] for d in dates if d in cache}


def _get_fleet_trend(db, days=90, customer_name=None, serials=None):
    """One row per snapshot date for the systems in scope: risks by severity, open severity 1 and 2 cases, ransomware protection on and off, lapsed
    contracts, the average efficiency ratio and how many records were counted.

    The rows are comparable from one day to the next. Snapshots are taken from whatever a harvest returned that day, and the harvests of the early weeks
    covered different systems and, on some days, stored no risks at all; adding up what was captured made the totals jump and fall for reasons that have
    nothing to do with the estate. So (1) only the systems of the latest snapshot are counted, on every day, and (2) a day is marked `valid: false` when
    fewer than 70% of those systems were captured, or when far more of them than today have no risks recorded (a harvest that stored none). `coverage` is
    the share of those systems captured that day. Callers draw and compare only the valid days.
    """
    by_date = _trend_by_date(db, days, customer_name, serials)
    if not by_date:
        return []
    dates = sorted(by_date)
    cohort = set(by_date[dates[-1]])
    ref_zero = _zero_share({k: v for k, v in by_date[dates[-1]].items() if k in cohort})
    out = []
    for date_str in dates:
        recs = {k: v for k, v in by_date[date_str].items() if k in cohort}
        coverage = (len(recs) / len(cohort)) if cohort else 0.0
        d = _day_totals(recs, date_str)
        d["coverage"] = round(coverage, 3)
        d["valid"] = bool(recs) and coverage >= 0.7 and _zero_share(recs) <= ref_zero + 0.25
        out.append(d)
    return out


def _trend_by_date(db, days, customer_name=None, serials=None):
    """{date: {serial: compact snapshot + _unit}} for the systems in scope."""
    wanted = set(str(x) for x in serials) if serials is not None else None
    try:
        clusters = dict(db.execute("SELECT serial_number, MAX(cluster_name) FROM reporting_systems GROUP BY serial_number").fetchall())
    except Exception:
        clusters = {}
    by_date = {}
    for date_str, day in _trend_days(db, days).items():
        for serial, (cust, rec0) in day.items():
            if wanted is not None and serial not in wanted:
                continue
            if customer_name and cust != customer_name:
                continue
            rec = dict(rec0)
            rec["_unit"] = f"{cust or ''}|{clusters.get(serial) or serial}"   # one cluster, grid or array: ransomware protection and the contract belong to it, not to each node
            by_date.setdefault(date_str, {})[serial] = rec
    return by_date


def _no_risks(rec):
    rc = rec.get("riskCounts") or {}
    return not any(int(rc.get(k) or 0) for k in ("critical", "high", "medium", "low"))


def _zero_share(recs):
    return (sum(1 for r in recs.values() if _no_risks(r)) / len(recs)) if recs else 1.0


def _day_totals(recs, date_str):
    d = {"date": date_str, "critical": 0, "high": 0, "medium": 0, "low": 0, "openCriticalCases": 0, "systemCount": len(recs),
         "arpEnabled": 0, "arpDisabled": 0, "contractsLapsed": 0}
    eff_sum, eff_n = 0.0, 0
    arp_on, arp_off, lapsed = set(), set(), set()
    for rec in recs.values():
        rc = rec.get("riskCounts") or {}
        d["critical"] += int(rc.get("critical") or 0)
        d["high"] += int(rc.get("high") or 0)
        d["medium"] += int(rc.get("medium") or 0)
        d["low"] += int(rc.get("low") or 0)
        d["openCriticalCases"] += int(rec.get("openCriticalCases") or 0)
        if rec.get("isARPEnabled") is True:
            arp_on.add(rec["_unit"])
        elif rec.get("isARPEnabled") is False:
            arp_off.add(rec["_unit"])
        end = str(rec.get("contractEndDate") or "")[:10]
        if rec.get("contractActive") is False or (end and end < date_str):
            lapsed.add(rec["_unit"])
        try:
            eff = float(rec.get("efficiencyRatio"))
            if eff > 0:
                eff_sum += eff
                eff_n += 1
        except (TypeError, ValueError):
            pass
    d["arpEnabled"], d["arpDisabled"], d["contractsLapsed"] = len(arp_on), len(arp_off - arp_on), len(lapsed)   # per cluster, grid or array
    d["avgEfficiency"] = round(eff_sum / eff_n, 2) if eff_n else None
    return d


def _get_trend_windows(db, windows=(30, 60, 90), customer_name=None, serials=None):
    """The progress table: three consecutive periods, each compared start to end, so a change is counted in the period it happened and a measure that moved
    once and has been steady since reads Unchanged in the later period. Boundaries are the latest day and the days 30, 60 and 90 days before it. Period n is
    the one that ENDS at boundary (n - 30) and STARTS at boundary n: last 30 days, 30 to 60 days ago, 60 to 90 days ago.
    Both ends of a period are totalled over the SAME systems, those recorded on both days: a fleet grows as systems are added, so whole-day totals would
    count systems that did not exist then. A boundary is the first day on or after its target that holds at least 5 systems and 30% of the latest day's;
    a period whose two boundaries are the same day (history too short) is returned with from: None. partial is true when a boundary day is more than 3 days
    after its target."""
    by_date = _trend_by_date(db, max(windows) + 5, customer_name, serials)
    if not by_date:
        return []
    dates = sorted(by_date)
    latest = dates[-1]
    last = by_date[latest]
    lt = datetime.strptime(latest, "%Y-%m-%d")

    def pick(n):
        target = (lt - timedelta(days=int(n))).strftime("%Y-%m-%d")
        for d in dates:
            if d < target or d >= latest:
                continue
            common = set(by_date[d]) & set(last)
            if len(common) < 5 or len(common) / len(last) < 0.3:
                continue
            then = {k: by_date[d][k] for k in common}
            if _zero_share(then) > _zero_share({k: last[k] for k in common}) + 0.25:
                continue
            return d, target
        return None, target

    bounds = [(latest, latest)] + [pick(n) for n in windows]
    out = []
    for k, n in enumerate(windows):
        (end_d, end_t), (start_d, start_t) = bounds[k], bounds[k + 1]
        w = {"n": int(n), "target": start_t, "from": None, "to": end_d}
        if start_d and end_d and start_d < end_d:
            common = set(by_date[start_d]) & set(by_date[end_d])
            if len(common) >= 5:
                w.update({"from": start_d, "partial": (datetime.strptime(start_d, "%Y-%m-%d") - datetime.strptime(start_t, "%Y-%m-%d")).days > 3,
                          "common": len(common), "then": _day_totals({x: by_date[start_d][x] for x in common}, start_d),
                          "now": _day_totals({x: by_date[end_d][x] for x in common}, end_d)})
        out.append(w)
    return out


def _changes_between(db, days=30, customer_name=None, serials=None, from_date=None, to_date=None):
    """Itemised comparison of the latest daily snapshot with the one nearest to `days` days earlier: which systems appeared or went away, and for every system
    that stayed, what moved (OS and SP/BMC version, risk counts, the risks that appeared or went away, cases, contract, ARP / HA / SnapMirror flags).
    The risk lists need risk ids in both snapshots; snapshots from before they were recorded only give counts, and the result says so."""
    wanted = set(str(x) for x in serials) if serials is not None else None
    if wanted is not None and not wanted:
        return {"ok": True, "available": False, "reason": "No systems in scope."}
    dates = [r[0] for r in db.execute("SELECT DISTINCT snapshot_date FROM system_snapshots ORDER BY snapshot_date").fetchall()]
    if len(dates) < 2:
        return {"ok": True, "available": False, "reason": "Fewer than two daily snapshots exist yet.", "snapshotDates": len(dates)}
    explicit = bool(from_date)
    if to_date:   # Time Machine: the snapshot on or before the chosen end date
        to_date = ([d for d in dates if d <= to_date] or dates[-1:])[-1]
    else:
        to_date = dates[-1]
    if explicit:
        days = max(1, (datetime.strptime(to_date, "%Y-%m-%d") - datetime.strptime(from_date, "%Y-%m-%d")).days)
    target = from_date if explicit else (datetime.strptime(to_date, "%Y-%m-%d") - timedelta(days=int(days))).strftime("%Y-%m-%d")
    older = [d for d in dates if d <= target and d < to_date]
    if len(dates) < 2:
        return {"ok": True, "available": False, "reason": "Only one snapshot date exists.", "snapshotDates": len(dates)}

    def load(date):
        out = {}
        for serial, cust, snap in db.execute("SELECT serial_number, customer_name, snapshot_json FROM system_snapshots WHERE snapshot_date = ?", (date,)):
            if wanted is not None and serial not in wanted:
                continue
            if customer_name and cust != customer_name:
                continue
            try:
                out[serial] = json.loads(snap)
            except Exception:
                pass
        return out
    new = load(to_date)

    def _tot0(rec):
        rc = rec.get("riskCounts") or {}
        return sum(int(rc.get(k) or 0) for k in ("critical", "high", "medium", "low"))

    def _comparable(o_):
        cmp_ = [s for s in new if s in o_]
        if not new or not o_ or len(cmp_) / len(new) < 0.85 or abs(len(new) - len(o_)) / len(new) > 0.10:
            return False
        return (sum(1 for s in cmp_ if (_tot0(o_[s]) == 0) != (_tot0(new[s]) == 0)) / len(cmp_)) <= 0.25
    t_ord = datetime.strptime(target, "%Y-%m-%d")
    cands = sorted((d for d in dates if d != to_date), key=lambda d: abs((datetime.strptime(d, "%Y-%m-%d") - t_ord).days))
    from_date, old = None, None
    for d in ([] if explicit else cands[:40]):
        o_ = load(d)
        if _comparable(o_) and abs((datetime.strptime(d, "%Y-%m-%d") - t_ord).days) <= max(5, int(days) // 2):
            from_date, old = d, o_
            break
    if from_date is None:     # nothing comparable near the window: use the nearest earlier snapshot and let the notes say how far it can be trusted
        from_date = older[-1] if older else dates[0]
        if from_date == to_date:
            from_date = dates[0]
        old = load(from_date)
    elif explicit and old is None:   # the snapshot nearest to the chosen day, on or before it (else the first one after it)
        from_date = older[-1] if older else next((d for d in dates if d < to_date), dates[0])
        old = load(from_date)

    def pair(x, y):
        return {"from": x, "to": y} if x != y else None
    changed, added, removed = [], [], []
    totals = {"osChanged": 0, "spChanged": 0, "newRisks": 0, "resolvedRisks": 0, "contractChanged": 0, "arpChanged": 0, "riskNet": {"critical": 0, "high": 0, "medium": 0, "low": 0}}
    for serial, n in new.items():
        o = old.get(serial)
        if o is None:
            added.append({"serial": serial, "name": n.get("systemName"), "customer": n.get("customerName")})
            continue
        row = {"serial": serial, "name": n.get("systemName"), "customer": n.get("customerName")}
        for key, a_, b_ in (("os", "osVersion", "osVersion"), ("sp", "spVersion", "spVersion"), ("cases", "caseCount", "caseCount"), ("openCriticalCases", "openCriticalCases", "openCriticalCases"),
                           ("contractEnd", "contractEndDate", "contractEndDate"), ("contractActive", "contractActive", "contractActive"), ("arp", "isARPEnabled", "isARPEnabled"),
                           ("ha", "isHAConfigured", "isHAConfigured"), ("snapMirror", "snapMirrorCount", "snapMirrorCount")):
            if key == "sp" and (o.get(a_) is None or n.get(b_) is None):
                continue   # older snapshots did not record the SP/BMC version: absence is not a change
            d = pair(o.get(a_), n.get(b_))
            if d:
                row[key] = d
        ocf, ncf = o.get("cfg") or {}, n.get("cfg") or {}
        if ocf and ncf:   # only where both days recorded the state: a field one day lacks is not a change
            cd = {k: {"from": ocf[k], "to": ncf[k]} for k in sorted(set(ocf) & set(ncf)) if ocf[k] != ncf[k]}
            if cd:
                row["cfg"] = cd
        orc, nrc = o.get("riskCounts") or {}, n.get("riskCounts") or {}
        rc = {}
        for sev in ("critical", "high", "medium", "low"):
            x, y = int(orc.get(sev) or 0), int(nrc.get(sev) or 0)
            if x != y:
                rc[sev] = {"from": x, "to": y}
                totals["riskNet"][sev] += y - x
        if rc:
            row["riskCounts"] = rc
        if "riskIds" in o and "riskIds" in n:
            oi, ni = set(o["riskIds"]), set(n["riskIds"])
            if ni - oi:
                row["newRiskIds"] = sorted(ni - oi)
            if oi - ni:
                row["resolvedRiskIds"] = sorted(oi - ni)
            totals["newRisks"] += len(ni - oi)
            totals["resolvedRisks"] += len(oi - ni)
        if "watchlists" in o and "watchlists" in n and set(o["watchlists"]) != set(n["watchlists"]):
            row["watchlists"] = {"from": o["watchlists"], "to": n["watchlists"]}
            totals["scopeChanged"] = totals.get("scopeChanged", 0) + 1
        if len(row) > 3:
            changed.append(row)
            totals["osChanged"] += 1 if "os" in row else 0
            totals["spChanged"] += 1 if "sp" in row else 0
            totals["contractChanged"] += 1 if ("contractEnd" in row or "contractActive" in row) else 0
            totals["arpChanged"] += 1 if "arp" in row else 0
    for serial, o in old.items():
        if serial not in new:
            removed.append({"serial": serial, "name": o.get("systemName"), "customer": o.get("customerName")})
    both_ids = any("riskIds" in v for v in old.values()) and any("riskIds" in v for v in new.values())
    # How far the two snapshots can be compared. Earlier harvests covered different sets of systems, and some stored no risks at all (a harvest that lost its
    # risk list reads as "every risk resolved", the next full one as "every risk new"), so a difference is only reported as a change when the data supports it.
    compared = [s for s in new if s in old]
    overlap = (len(compared) / len(new)) if new else 0.0
    size_gap = abs(len(new) - len(old)) / max(len(new), 1)
    def _tot(rec):
        rc = rec.get("riskCounts") or {}
        return sum(int(rc.get(k) or 0) for k in ("critical", "high", "medium", "low"))
    gap_flips = sum(1 for s in compared if (_tot(old[s]) == 0) != (_tot(new[s]) == 0))
    risk_gap = (gap_flips / len(compared)) > 0.25 if compared else False
    notes = []
    if overlap < 0.85 or size_gap > 0.10:
        notes.append(f"The earlier snapshot ({from_date}) held {len(old)} systems and the latest ({to_date}) holds {len(new)}; {round(overlap * 100)}% of the latest systems are in both. Systems listed as added or removed mostly reflect which accounts and watchlists each harvest covered, not real changes.")
    if risk_gap:
        notes.append("In many systems one of the two snapshots has no risks at all while the other has some, which is what an incomplete harvest looks like. Risk count changes are not reported for this window.")
    if not risk_gap and compared:
        _o = sum(_tot(old[s]) for s in compared); _n = sum(_tot(new[s]) for s in compared)
        if _o and abs(_n - _o) / _o > 0.25:
            notes.append(f"The total number of risks on the systems present in both snapshots moved from {_o} to {_n}. A shift this large usually means new advisories were published, or the watchlists the harvest used changed between the two dates; compare it with the list of newly raised risks before reading it as a change in the systems.")
    if not both_ids:
        notes.append("Risk lists (which risks appeared or went away) are recorded from 12 Oct 2026 onward; older snapshots hold counts only.")
    if risk_gap:
        for r_ in changed:
            r_.pop("riskCounts", None)
        changed[:] = [r_ for r_ in changed if len(r_) > 3]
        totals["riskNet"] = None
    return {"ok": True, "available": True, "coverage": round(overlap, 3), "addedRemovedReliable": not (overlap < 0.85 or size_gap > 0.10), "riskCountsReliable": not risk_gap, "notes": notes, "fromDate": from_date, "toDate": to_date, "requestedDays": int(days),
            "actualDays": (datetime.strptime(to_date, "%Y-%m-%d") - datetime.strptime(from_date, "%Y-%m-%d")).days,
            "partialWindow": not bool(older), "snapshotDates": len(dates), "riskListsAvailable": both_ids,
            "systemsCompared": sum(1 for s in new if s in old), "added": added, "removed": removed, "changed": changed, "totals": totals}


def _snapshot_dates(db):
    """[{date, systems, withCfg}] for the Time Machine date picker: every day a snapshot exists, with how many systems it holds and how many recorded their state."""
    out = []
    for d, n, c in db.execute("SELECT snapshot_date, COUNT(*), SUM(CASE WHEN snapshot_json LIKE '%\"cfg\"%' THEN 1 ELSE 0 END) FROM system_snapshots GROUP BY snapshot_date ORDER BY snapshot_date"):
        out.append({"date": d, "systems": n, "withCfg": int(c or 0)})
    return out


def _system_lifecycle(db, old, new, base):
    """New systems and systems that are gone, between the two days, with when each was first or last seen and what it was.
    A system counts as new or gone for the estate only when its customer has systems on BOTH days; a customer that appears or disappears as a whole is a change
    in which accounts and watchlists are harvested, so it is listed apart (customersAdded, customersRemoved) and its systems are not counted as new or gone.
    "Gone" means no longer in the latest snapshot: AutoTAM cannot tell a decommissioned system from one that stopped reporting, so it says when it was last seen."""
    def cust(rec):
        return str(rec.get("customerName") or "")
    c_old, c_new = {cust(r) for r in old.values()}, {cust(r) for r in new.values()}
    added = [k for k in new if k not in old]
    removed = [k for k in old if k not in new]
    ids = added + removed
    span = {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        q = "SELECT serial_number, MIN(snapshot_date), MAX(snapshot_date), COUNT(*) FROM system_snapshots WHERE serial_number IN (%s) GROUP BY serial_number" % ",".join("?" * len(part))
        for sn, first, last, n in db.execute(q, part):
            span[str(sn)] = (first, last, n)

    def entry(k, rec):
        cfg = rec.get("cfg") or {}
        rc = rec.get("riskCounts") or {}
        sev = {x: int(rc.get(x) or 0) for x in ("critical", "high")}
        first, last, n = span.get(str(k), (None, None, 0))
        return {"serial": k, "name": rec.get("systemName"), "cluster": cfg.get("cluster") or rec.get("systemName"), "customer": cust(rec), "model": cfg.get("model") or rec.get("platform"),
                "platform": rec.get("platform"), "osVersion": rec.get("osVersion"), "usableTB": cfg.get("usableTB"), "usedTB": cfg.get("usedTB"),
                "critical": sev["critical"], "high": sev["high"], "firstSeen": first, "lastSeen": last, "daysSeen": n}
    out = {"added": [], "removed": [], "customersAdded": sorted(c for c in c_new - c_old if c), "customersRemoved": sorted(c for c in c_old - c_new if c)}
    for k in added:
        if cust(new[k]) in c_old:
            out["added"].append(entry(k, new[k]))
    for k in removed:
        if cust(old[k]) in c_new:
            out["removed"].append(entry(k, old[k]))
    return out


def _release_product(platform, model=None):
    """The software a snapshot's release belongs to: a SANtricity OS version is not an ONTAP release, so releases are counted and listed per product.
    Active IQ files the storage controllers of some StorageGRID appliances (E-Series number models such as 2806) under StorageGRID: their release is SANtricity OS."""
    p = str(platform or "").upper()
    if p.startswith("E-SERIES") or "SANTRICITY" in p:
        return "SANtricity OS"
    if p.startswith("STORAGEGRID") or p.startswith("SG "):
        if re.match(r"^(28|29|40|57)\d{2}$", str(model or "").strip()):
            return "SANtricity OS"
        return "StorageGRID"
    if "PURE" in p or "FLASHARRAY" in p or "FLASHBLADE" in p:
        return "Purity"
    return "ONTAP"


def _time_machine(db, from_date, to_date=None, customer_name=None, serials=None):
    """Time Machine: the scope as it is now (or at to_date) against the state on from_date. The itemised comparison (_changes_between) plus measures totalled
    over the systems recorded on BOTH days, so a fleet that grew is not read as a change: risks, open cases, capacity, health, support and lifecycle exposure,
    firmware currency, version spread and licences. Each measure carries which direction is better (good: 1 higher, -1 lower, 0 neither)."""
    base = _changes_between(db, days=30, customer_name=customer_name, serials=serials, from_date=from_date, to_date=to_date)
    if not base.get("available"):
        return base
    wanted = set(str(x) for x in serials) if serials is not None else None

    def load(date):
        out = {}
        for serial, cust, snap in db.execute("SELECT serial_number, customer_name, snapshot_json FROM system_snapshots WHERE snapshot_date = ?", (date,)):
            if wanted is not None and serial not in wanted:
                continue
            if customer_name and cust != customer_name:
                continue
            try:
                out[serial] = json.loads(snap)
            except Exception:
                pass
        return out
    old, new = load(base["fromDate"]), load(base["toDate"])
    common = [k for k in new if k in old]
    base["lifecycle"] = _system_lifecycle(db, old, new, base)
    base["measures"] = []
    if not common:
        return base

    def _unit_key(k):
        # the same cluster identity on both days: snapshots from before the configuration block was recorded carry no cluster name, and would otherwise count every node as a cluster
        for r in (new[k], old[k]):
            cn = (r.get("cfg") or {}).get("cluster")
            if cn:
                return f"{new[k].get('customerName') or ''}|{cn}"
        return f"{new[k].get('customerName') or ''}|{new[k].get('systemName') or k}"
    ukeys = {k: _unit_key(k) for k in common}

    def units(snaps):
        """one record per cluster, grid or array (cluster-level fields repeat on every node)"""
        seen, out = set(), []
        for k in common:
            r = snaps[k]
            cfg = r.get("cfg") or {}
            u = ukeys[k]
            if u in seen:
                continue
            seen.add(u)
            out.append((u, r, cfg))
        return out

    def tot_risk(snaps, sev):
        return sum(int(((snaps[k].get("riskCounts") or {}).get(sev)) or 0) for k in common)

    def stats(snaps, date):
        u = units(snaps)
        have = [c for _, _, c in u if c]
        o = {"critical": tot_risk(snaps, "critical"), "high": tot_risk(snaps, "high"), "medium": tot_risk(snaps, "medium"), "low": tot_risk(snaps, "low"),
             "cases": sum(int(snaps[k].get("openCriticalCases") or 0) for k in common), "clusters": len(u), "withCfg": len(have)}
        o["arpOn"] = sum(1 for k2, r, _c in u if k2 in arp_both and r.get("isARPEnabled") is True)   # only clusters whose protection state is known on BOTH days
        o["arpKnown"] = len(arp_both)
        o["lapsed"] = sum(1 for _, r, _c in u if r.get("contractActive") is False or (str(r.get("contractEndDate") or "")[:10] and str(r.get("contractEndDate"))[:10] < date))
        for key in ("usableTB", "rawTB", "usedTB", "logicalTB"):
            vals = [float(c[key]) for c in have if isinstance(c.get(key), (int, float))]
            o[key] = round(sum(vals), 1) if vals else None
        hs = [float(c["health"]) for c in have if isinstance(c.get("health"), (int, float))]
        o["health"] = round(sum(hs) / len(hs), 1) if hs else None
        o["asupNotOn"] = sum(1 for c in have if c.get("asup") and str(c["asup"]).upper() != "ON") if any("asup" in c for c in have) else None
        o["pastEofs"] = sum(1 for c in have if c.get("swEofs") and c["swEofs"] < date) if any("swEofs" in c for c in have) else None
        o["pastHwEos"] = sum(1 for c in have if c.get("hwEos") and c["hwEos"] < date) if any("hwEos" in c for c in have) else None
        for tag, x, y in (("spBehind", "spCur", "spRec"), ("biosBehind", "biosCur", "biosRec"), ("dqpBehind", "dqpCur", "dqpRec")):
            pairs = [c for c in have if c.get(x) and c.get(y)]
            o[tag] = sum(1 for c in pairs if str(c[x]) != str(c[y])) if pairs else None
        o["autoUpdateOn"] = sum(1 for c in have if c.get("autoUpdate") is True) if any("autoUpdate" in c for c in have) else None
        dist = {}
        for _, r, _c in u:
            v = str(r.get("osVersion") or "")
            if v:
                key = _release_product(r.get("platform"), (_c or {}).get("model")) + "|" + v
                dist[key] = dist.get(key, 0) + 1
        o["osDist"] = dist
        for prod in {k.split("|")[0] for k in dist}:
            o["releases:" + prod] = sum(1 for k in dist if k.startswith(prod + "|"))
        return o
    arp_both = {k2 for k2, r, _c in units(old) if r.get("isARPEnabled") is not None} & {k2 for k2, r, _c in units(new) if r.get("isARPEnabled") is not None}
    a, b = stats(old, base["fromDate"]), stats(new, base["toDate"])
    both_cfg = a["withCfg"] > 0 and b["withCfg"] > 0
    M = base["measures"]

    def add(key, label, good, group, dec=0, of=None, needs_cfg=False):
        x, y = a.get(key), b.get(key)
        if x is None or y is None or (needs_cfg and not both_cfg):
            return
        M.append({"key": key, "label": label, "group": group, "good": good, "dec": dec, "then": x, "now": y, "ofThen": a.get(of) if of else None, "ofNow": b.get(of) if of else None})
    if base.get("riskCountsReliable", True):   # an incomplete harvest on one of the days would read as every risk gained or resolved
        add("critical", "Critical risks (per node record)", -1, "Risks")
        add("high", "High risks (per node record)", -1, "Risks")
        add("medium", "Medium risks (per node record)", -1, "Risks")
        add("low", "Low risks (per node record)", -1, "Risks")
    add("cases", "Open severity 1 and 2 cases", -1, "Support")
    add("health", "Average Active IQ health score", 1, "Health", 1, needs_cfg=True)
    add("asupNotOn", "Clusters with AutoSupport not on", -1, "Health", needs_cfg=True)
    add("arpOn", "Clusters with ransomware protection on", 1, "Security", of="arpKnown")
    add("lapsed", "Clusters with a lapsed contract", -1, "Support")
    add("pastEofs", "Clusters past end of full software support", -1, "Lifecycle", needs_cfg=True)
    add("pastHwEos", "Clusters past hardware end of support", -1, "Lifecycle", needs_cfg=True)
    for prod in sorted({k[len("releases:"):] for k in list(a) + list(b) if k.startswith("releases:")}):
        a.setdefault("releases:" + prod, 0)
        b.setdefault("releases:" + prod, 0)
        add("releases:" + prod, "Different " + prod + " releases in use", 0, "Versions")
    add("spBehind", "Clusters with service processor firmware behind the recommendation", -1, "Firmware", needs_cfg=True)
    add("biosBehind", "Clusters with BIOS behind the recommendation", -1, "Firmware", needs_cfg=True)
    add("dqpBehind", "Clusters with the disk qualification package behind the recommendation", -1, "Firmware", needs_cfg=True)
    add("autoUpdateOn", "Clusters with automatic firmware update on", 1, "Firmware", needs_cfg=True)
    add("usableTB", "Usable capacity (TB)", 0, "Capacity", 1, needs_cfg=True)
    add("usedTB", "Physical capacity used (TB)", 0, "Capacity", 1, needs_cfg=True)
    add("logicalTB", "Logical data stored (TB)", 0, "Capacity", 1, needs_cfg=True)
    if both_cfg and a.get("usableTB") and b.get("usableTB") and a.get("usedTB") is not None and b.get("usedTB") is not None:
        M.append({"key": "utilPct", "label": "Capacity used (% of usable)", "group": "Capacity", "good": -1, "dec": 1,
                  "then": round(100.0 * a["usedTB"] / a["usableTB"], 1), "now": round(100.0 * b["usedTB"] / b["usableTB"], 1)})
    base["versionSpread"] = {"then": a["osDist"], "now": b["osDist"]}
    lic_add, lic_del = {}, {}
    for k in common:
        lo, ln = (old[k].get("cfg") or {}).get("licenses"), (new[k].get("cfg") or {}).get("licenses")
        if lo is None or ln is None:
            continue
        for x in set(ln) - set(lo):
            lic_add[x] = lic_add.get(x, 0) + 1
        for x in set(lo) - set(ln):
            lic_del[x] = lic_del.get(x, 0) + 1
    base["licenses"] = {"added": lic_add, "removed": lic_del}
    base["cfgRecorded"] = {"then": a["withCfg"], "now": b["withCfg"], "clusters": a["clusters"]}
    if not both_cfg:
        base["notes"] = list(base.get("notes") or []) + ["The state of each system (capacity, health, firmware, lifecycle, licenses) has been recorded daily only since AutoTAM began capturing it; the earlier day holds risks, versions, cases and contract data only, so those measures are not compared."]
    return base


def _populate_reporting_tables(db, account_id, account_label, result):
    """Mirror one account's harvest result into the normalized reporting_*
    tables, so the SQLite database can be queried directly with plain SQL
    (SELECT/JOIN/GROUP BY) instead of requiring json_extract() on the
    harvest_cache_accounts blob. This is a mirror, not a second source of
    truth: result_json in harvest_cache_accounts remains authoritative,
    and every column here is copied straight from the same harvest result
    already used to render the live UI -- nothing computed differently.
    Fully replaces this account's rows on every call (DELETE+INSERT), so
    the tables always reflect current state; use system_snapshots for
    point-in-time history instead.
    """
    try:
        systems = result.get("systems") or []
        now_iso = datetime.now(timezone.utc).isoformat()

        sys_rows, risk_rows, case_rows = [], [], []   # built first; the write lock is only taken for delete + insert + commit below
        for s in systems:
            serial = s.get("serialNumber")
            if not serial:
                continue
            risks = s.get("risks") or []
            cases = s.get("cases") or []
            risk_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
            for r in risks:
                sev = str(r.get("severity") or "").lower()
                if sev in risk_counts:
                    risk_counts[sev] += 1
                cve_ids = ",".join(
                    c.get("id", "") for c in (r.get("cves") or []) if isinstance(c, dict) and c.get("id")
                )
                risk_rows.append((
                    serial, s.get("systemName", ""), account_id,
                    r.get("riskId", ""), sev, r.get("category", ""),
                    r.get("shortName", ""), r.get("riskDetail", ""), cve_ids,
                    1 if r.get("acknowledgement") else 0, now_iso,
                ))
            open_cases = 0
            for c in cases:
                status = str(c.get("status") or "")
                if status.upper() not in ("CLOSED", "CANCELLED"):
                    open_cases += 1
                case_rows.append((
                    serial, s.get("systemName", ""), account_id,
                    c.get("caseId", ""), status, str(c.get("priority") or ""),
                    str(c.get("highestPriority") or ""), c.get("created", ""),
                    c.get("lastUpdated", ""), c.get("closed", ""), c.get("symptom", ""),
                    now_iso,
                ))
            sys_rows.append((
                serial, account_id, account_label,
                s.get("systemName", ""), s.get("clusterName", ""), s.get("customerName", ""),
                s.get("siteName", ""), s.get("siteCity", ""), s.get("siteCountry", ""),
                s.get("platform", ""), s.get("model", ""), s.get("osVersion", ""),
                s.get("recommendedOSVersion", ""), s.get("systemState", ""),
                s.get("isHAConfigured"), s.get("isARPEnabled"), s.get("isMetroCluster"),
                s.get("isFabricPool"), s.get("efficiencyRatio", ""), s.get("snapMirrorCount", 0),
                s.get("capacityUsedKB"), s.get("capacityAllocatedKB"), s.get("capacityAvailableKB"),
                s.get("contractActive"), s.get("contractEndDate", ""), s.get("warrantyEndDate", ""),
                s.get("serviceLevel", ""), s.get("latestAsupDate", ""),
                risk_counts["critical"], risk_counts["high"], risk_counts["medium"], risk_counts["low"],
                open_cases, s.get("salesRepName", ""), s.get("csmName", ""), s.get("samName", ""),
                (s.get("ageInYears") if isinstance(s.get("ageInYears"), (int, float)) and 0 <= s.get("ageInYears") <= 30 else None), s.get("originalShipDate", ""), now_iso,   # a recorded age outside 0-30 years is a bad ship date, not an age
            ))

        # A system that two accounts both report (a watchlist that overlaps another) is mirrored once, under the account that stored it first;
        # otherwise every total over these tables counts it twice.
        _other = {r[0] for r in db.execute("SELECT DISTINCT serial_number FROM reporting_systems WHERE account_id != ?", (account_id,))}
        if _other:
            sys_rows = [r for r in sys_rows if r[0] not in _other]
            risk_rows = [r for r in risk_rows if r[0] not in _other]
            case_rows = [r for r in case_rows if r[0] not in _other]
        if sys_rows:
            db.execute("DELETE FROM reporting_systems WHERE account_id = ?", (account_id,))
            db.execute("DELETE FROM reporting_risks WHERE account_id = ?", (account_id,))
            db.execute("DELETE FROM reporting_cases WHERE account_id = ?", (account_id,))
            db.executemany("""
                INSERT INTO reporting_systems (
                    serial_number, account_id, account_label, system_name, cluster_name, customer_name,
                    site_name, site_city, site_country, platform, model, os_version, recommended_os_version,
                    system_state, is_ha_configured, is_arp_enabled, is_metrocluster, is_fabricpool,
                    efficiency_ratio, snapmirror_count, capacity_used_kb, capacity_allocated_kb,
                    capacity_available_kb, contract_active, contract_end_date, warranty_end_date,
                    service_level, latest_asup_date, risk_critical, risk_high, risk_medium, risk_low,
                    open_case_count, sales_rep_name, tam_name, sam_name, age_in_years, original_ship_date,
                    updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, sys_rows)
        if risk_rows:
            db.executemany("""
                INSERT INTO reporting_risks (
                    serial_number, system_name, account_id, risk_id, severity, category,
                    short_name, risk_detail, cve_ids, acknowledged, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, risk_rows)
        if case_rows:
            db.executemany("""
                INSERT INTO reporting_cases (
                    serial_number, system_name, account_id, case_id, status, priority,
                    highest_priority, created, last_updated, closed, symptom, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, case_rows)
        db.commit()
        print(f"  [REPORTING] Mirrored {len(sys_rows)} systems, {len(risk_rows)} risks, {len(case_rows)} cases into reporting_* tables for account '{account_id}'", flush=True)
    except Exception as e:
        print(f"  [REPORTING] Mirror failed (non-fatal): {e}", flush=True)


# List-valued fields concatenated across accounts when merging harvests.
# NOTE: "riskInstances" is deliberately excluded — despite the name, the
# harvest result stores it as an integer count (len(all_risk_instances)),
# not the actual list; the real per-risk-instance data lives inside each
# entry of "risks".
# the field that identifies a record across accounts, where it is not serialNumber or id
_MERGE_KEY = {"cases": "caseId", "risks": "riskId"}
_MERGE_LIST_FIELDS = [
    "systems", "clusters", "risks", "cases",
    "tamSites", "tamRenewals", "otherProductSystems", "retiredSystems", "acknowledgedRisksNowExploited",
    # tamRecommendations was previously left out of this list and treated as
    # a "scalar/summary" field taken only from the largest account -- but
    # recommendations are per-account TAM insights, not account-agnostic
    # reference data (unlike firmwareBaselines/tamOsVersions). That meant a
    # 2nd/3rd configured account's real recommendations were silently
    # discarded whenever it wasn't the single largest account by system
    # count, even though it had genuine (non-empty) recommendation data.
    "tamRecommendations",
    # Same bug class as tamRecommendations above, found in the same audit:
    # tamSustainability is one score PER ACCOUNT (Active IQ has no per-customer
    # sustainability query -- see sustainabilityScorePercentage on the systems
    # query for the one field that actually is per-customer), so leaving it
    # out of this list meant a 2nd/3rd configured account's real sustainability
    # score was silently discarded whenever it wasn't the largest account.
    "tamSustainability",
    # Real per-customer Success Plan records -- same reasoning as tamRecommendations.
    "tamSuccessPlans",
    # Active IQ's own official Health Score is one score PER ACCOUNT/scope
    # (queried via `summary(watchlistId: ...) { healthScore }`, same shape as
    # tamSustainability above) -- must be merged per-account, not overwritten.
    "tamOfficialHealthScore",
    "tamCaseSummary", "tamRisksCount", "tamWorkloadSummary", "tamSgForecast",
    # Per-customer health scores (one entry per real nagpId) -- same
    # per-account merge reasoning as tamOfficialHealthScore above.
    "tamCustomerHealthScores",
    # Per-customer TAM recommendations (one entry per real customerId) --
    # same per-account merge reasoning as tamRecommendations above.
    "tamCustomerRecommendations",
]


def _platform_tiebreak_storagegrid(existing_pl, new_pl):
    """Two accounts (or two harvests of the same account) can disagree about one node's platform -- seen live on an
    SG5760 StorageGRID appliance's storage controller (a real customer's appliance, found live), reported as
    E-Series by one linked account and StorageGRID by the other, flipping day to day because whichever harvest
    wrote last for that day won with no tie-break at all. Owner decision (2026-12-18): when the two values genuinely
    disagree and one of them is StorageGRID, StorageGRID wins, so the node stays part of its grid instead of
    becoming its own appliance -- applied identically here and in _capture_snapshots so the live app and the
    architecture document always agree. Returns the platform to keep, or None when this rule does not apply
    (the values agree, or neither/both are StorageGRID) -- leave the existing behaviour alone in that case."""
    e, n = str(existing_pl or "").upper(), str(new_pl or "").upper()
    if e == n:
        return None
    e_sg, n_sg = "STORAGEGRID" in e, "STORAGEGRID" in n
    if e_sg and not n_sg:
        return existing_pl
    if n_sg and not e_sg:
        return new_pl
    return None


def _merge_account_results(account_results):
    """Combine multiple accounts' harvest results into one unified fleet view.

    Each account's systems/clusters/risks/etc. are already tagged with
    accountId/accountLabel (see _do_full_harvest). List-valued fields are
    concatenated; scalar/summary fields (firmwareBaselines, tamOsVersions,
    etc.) are taken from the account with the most systems, since those are
    account-agnostic reference data, not per-customer telemetry.
    """
    if not account_results:
        return None
    if len(account_results) == 1:
        return account_results[0][1]

    account_results = sorted(account_results, key=lambda ar: len(ar[1].get("systems") or []), reverse=True)
    merged = dict(account_results[0][1])  # start from the largest account's result as the base

    for field in _MERGE_LIST_FIELDS:
        combined = []
        seen_keys = set()
        seen_items = {}
        for _acct_id, result, _meta in account_results:
            for item in (result.get(field) or []):
                if not isinstance(item, dict):
                    combined.append(item)
                    continue
                if field == "tamRecommendations":
                    # Recommendation items carry no serialNumber/id -- they're
                    # identified by their content (recommendation/category/
                    # subCategory/rank/score). When two configured accounts
                    # point at overlapping Active IQ orgs, the same generic
                    # recommendation comes back verbatim from both, which
                    # showed up as literal duplicate cards in the Action
                    # Planner (e.g. "ACTIVE_SUPPORT_CONTRACTS" listed twice
                    # with identical scores). Dedupe by content instead of
                    # by account, since a true content match means it's the
                    # same underlying advisory, not two distinct issues.
                    dedupe_key = (
                        item.get("recommendation"), item.get("category"),
                        item.get("subCategory"), item.get("rank"), item.get("score"),
                    )
                else:
                    # The same system, cluster, case or risk type can come back from two accounts that can both see the same customer. NetApp serials, cluster
                    # ids, case numbers and risk ids are global, so the key carries no account: the first account (the largest) keeps it, and the record
                    # says which other accounts also report it. A field with no such key is kept as it comes.
                    key = item.get(_MERGE_KEY.get(field, "id")) or item.get("serialNumber") or item.get("id")
                    dedupe_key = (field, key) if key else None
                if dedupe_key and dedupe_key in seen_keys:
                    first, first_idx = seen_items.get(dedupe_key, (None, None))
                    lab = item.get("accountId") or item.get("accountLabel")   # the account's id (the interface matches on it); the label only when no id was stamped
                    if field != "tamRecommendations" and isinstance(first, dict) and lab and lab != (first.get("accountId") or first.get("accountLabel")) and lab not in (first.get("alsoInAccounts") or []):
                        first["alsoInAccounts"] = list(first.get("alsoInAccounts") or []) + [lab]
                    if field == "systems" and isinstance(first, dict):
                        _winner_pl = _platform_tiebreak_storagegrid(first.get("platform"), item.get("platform"))
                        if _winner_pl is not None and _winner_pl == item.get("platform"):   # the StorageGRID-reporting account's version wins; swap it in, keeping the "also reported by" bookkeeping
                            _first_lab = first.get("accountId") or first.get("accountLabel")
                            _also = list(first.get("alsoInAccounts") or [])
                            if _first_lab and _first_lab not in _also:
                                _also.append(_first_lab)
                            item["alsoInAccounts"] = _also
                            if first_idx is not None:
                                combined[first_idx] = item
                            seen_items[dedupe_key] = (item, first_idx)
                        # the platform already agrees (e.g. both StorageGRID), so neither side of the tie-break above ran -- but one account's copy of
                        # the same serial can still carry platformExtras.parentGrid while the other doesn't (seen live, an SG5760 appliance controller
                        # reported with no parentGrid by one account and with it by another): back it in so the kept record is never worse than either
                        # account's own report, which is what _eseriesRole/_sgGridNameOf need to fold this node into its grid instead of leaving it an orphan.
                        elif not ((first.get("platformExtras") or {}).get("parentGrid")) and (item.get("platformExtras") or {}).get("parentGrid"):
                            first["platformExtras"] = dict(first.get("platformExtras") or {}, parentGrid=item["platformExtras"]["parentGrid"])
                    continue
                if dedupe_key:
                    seen_keys.add(dedupe_key)
                    seen_items[dedupe_key] = (item, len(combined))
                combined.append(item)
        merged[field] = combined

    merged["totalSystems"] = len(merged.get("systems") or [])
    merged["totalClusters"] = len(merged.get("clusters") or [])
    merged["totalRisks"] = len(merged.get("risks") or [])
    merged["totalCases"] = len(merged.get("cases") or [])
    merged["totalRiskInstances"] = sum((result.get("totalRiskInstances") or 0) for _acct_id, result, _meta in account_results)
    merged["riskInstances"] = merged["totalRiskInstances"]
    merged["accounts"] = [
        {"id": acct_id, "label": (result.get("accountLabel") or acct_id),
         "systemCount": len(result.get("systems") or [])}
        for acct_id, result, _meta in account_results
    ]
    return merged


# ─────────────────────────────────────────────────────────────────────
# API Harvest Logic (extracted from original handle_harvest)
# ─────────────────────────────────────────────────────────────────────

# ── Proxy-aware opener cache ──────────────────────────────────────────
# Built once per SSL context generation so we pick up both OS proxy
# settings (Zscaler/WPAD inside corp) and direct routing (outside corp).
_opener_lock  = threading.Lock()
_opener_cache = None
_opener_ssl_ctx_id = None  # tracks which ssl ctx the opener was built for

def _build_opener(ctx, direct=False):
    """Build a urllib opener that honours OS/env proxy settings + the given SSL ctx.
    direct=True (or ARIA_NO_PROXY=1) ignores every proxy."""
    proxies = {} if (direct or os.environ.get("ARIA_NO_PROXY")) else urllib.request.getproxies()  # reads env vars + Windows registry / macOS network settings
    handlers = [urllib.request.HTTPSHandler(context=ctx)]
    if proxies:
        # ProxyHandler must come before HTTPSHandler
        handlers.insert(0, urllib.request.ProxyHandler(proxies))
        proxy_str = ", ".join(f"{k}={v}" for k, v in proxies.items() if k in ("http", "https"))
        if proxy_str:
            print(f"  [HTTP] Proxy detected: {proxy_str}", flush=True)
    else:
        # Explicit no-proxy handler — avoids urllib falling back to system defaults
        # that might inject an unwanted proxy when env vars are cleared outside corp.
        handlers.insert(0, urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _get_opener():
    """Return the cached opener, rebuilding if the SSL context changed."""
    global _opener_cache, _opener_ssl_ctx_id
    ctx = _ssl_ctx()
    ctx_id = id(ctx)
    with _opener_lock:
        if _opener_cache is None or _opener_ssl_ctx_id != ctx_id:
            _opener_cache = _build_opener(ctx)
            _opener_ssl_ctx_id = ctx_id
    return _opener_cache


_proxy_bypass = False   # set once a request that failed through the system proxy succeeds when sent direct


def _send_direct(req):
    """Send req without any proxy. Returns (status, raw), or None if the direct attempt itself failed to connect."""
    # urllib rewrites a request it sends through a proxy to point at the proxy, so start from a fresh copy
    req = urllib.request.Request(req.full_url, data=req.data, headers=dict(req.header_items()), method=req.get_method())
    try:
        with _build_opener(_ssl_ctx(), direct=True).open(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:
        return None


def _http(method, url, headers=None, body=None, _retry=True, _attempt=0):
    """Make an HTTP/HTTPS request using the shared SSL context.

    Works transparently inside and outside the corporate network:
    - Inside (Zscaler/proxy): urllib.request.getproxies() reads the OS proxy
      settings (env vars, Windows registry, WPAD) and routes via the proxy.
    - Outside (direct): getproxies() returns {} and requests go direct.
    - TLS: uses the shared ssl.SSLContext with corporate CA certs injected;
      on any TLS failure auto-scrapes cert stores and retries once.
    """
    global _opener_cache
    hdrs = headers or {}
    data = None
    if body is not None:
        if isinstance(body, dict):
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode("utf-8")
    global _proxy_bypass
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    if _proxy_bypass:
        res = _send_direct(req)
        if res is not None:
            return res
        _proxy_bypass = False     # direct no longer works (network changed): go back to the system proxy
    opener = _get_opener()
    try:
        with opener.open(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        # A system proxy that wants a login Python cannot give (macOS VPN / security gateways) answers 401/407 itself.
        # Try once without the proxy; keep going direct only if that gets a real answer.
        if e.code in (401, 407) and urllib.request.getproxies() and not os.environ.get("ARIA_NO_PROXY"):
            res = _send_direct(req)
            if res is not None and res[0] not in (401, 407):
                print(f"  [HTTP] {e.code} through the system proxy; direct connection works, using it from now on", flush=True)
                _proxy_bypass = True
                return res
        # Rate limited or briefly unavailable: wait (Retry-After if given, else 2/4/8 s) and try again, at most three times.
        if e.code in (429, 503) and _attempt < 3:
            try: wait = float(e.headers.get('Retry-After', ''))
            except Exception: wait = 2 ** (_attempt + 1)
            wait = max(1.0, min(wait, 60.0))
            print(f"  [HTTP] {e.code} from {url.split('?')[0]}; waiting {wait:.0f}s before retry {_attempt + 1}/3", flush=True)
            time.sleep(wait)
            return _http(method, url, headers=headers, body=body, _retry=_retry, _attempt=_attempt + 1)
        return e.code, e.read()
    except ssl.SSLError as e:
        print(f"  [TLS] SSL error on {url}: {e}", flush=True)
        if _retry:
            print("  [TLS] Attempting cert store refresh and retry...", flush=True)
            _refresh_ssl_ctx()
            _opener_cache = None  # force rebuild
            return _http(method, url, headers=headers, body=body, _retry=False, _attempt=_attempt)
        return 0, f"SSL error: {e}".encode("utf-8")
    except Exception as e:
        err_str = str(e)
        if _retry and any(k in err_str for k in (
            'SSL', 'CERTIFICATE', 'certificate verify failed',
            'UNABLE_TO_VERIFY', 'DEPTH_ZERO', 'CERT_UNTRUSTED'
        )):
            print(f"  [TLS] TLS-related error on {url}: {e}", flush=True)
            print("  [TLS] Attempting cert store refresh and retry...", flush=True)
            _refresh_ssl_ctx()
            _opener_cache = None  # force rebuild
            return _http(method, url, headers=headers, body=body, _retry=False, _attempt=_attempt)
        return 0, str(e).encode("utf-8")


# Workloads that are not production for the findings that matter only there (a missing snapshot on a test or backup volume is not a gap). Untagged volumes are not assumed to be production.
_NON_PRODUCTION_WORKLOADS = {"TEST", "BACKUP", "ARCHIVE", "OTHERS", "NAS", "SAN", "NVME", "OS_BOOT"}


def _workload_summary(vols):
    """One system's volume list (the rich LUN_VOLUME_FIELDS_WL fields) reduced to what the workload analysis needs. Names are listed in full; the volume's first workload is its
    primary one, so capacity adds up. Production = a tagged workload that is not in _NON_PRODUCTION_WORKLOADS, on a read-write volume that is not a root volume."""
    out = {"wlFetched": True, "vols": 0, "tagged": 0, "usedKiB": 0, "sizeKiB": 0, "inactiveKiB": 0, "byWorkload": {}, "svm": {},
           "coldUntiered": {"vols": 0, "kiB": 0}, "prodVols": 0, "prodNoSnapshots": [], "prodArpOff": [],
           "thick": 0, "offline": 0, "over90": [], "inode90": [], "cloud": {}, "cloudVols": 0, "cloudReadyVols": 0, "tieredKiB": 0, "aggs": 0, "aggsInactiveReporting": 0,
           "effReported": 0, "noEfficiency": [], "over90AutosizeOff": [], "tierProviders": {}}
    seen_aggs = {}
    for v in vols or []:
        if v.get("isRoot"):
            continue
        cap = v.get("capacity") or {}
        used, size, inact = cap.get("usedKB") or 0, cap.get("sizeKB") or 0, cap.get("inactiveKB") or 0
        names = [w.get("name") for w in (v.get("workloads") or []) if isinstance(w, dict) and w.get("name")]
        primary = names[0] if names else "(untagged)"
        prov = v.get("provisioning") or {}
        rw = str(prov.get("type") or "").upper() == "RW"
        out["vols"] += 1
        out["tagged"] += 1 if names else 0
        out["usedKiB"] += used; out["sizeKiB"] += size; out["inactiveKiB"] += inact
        w = out["byWorkload"].setdefault(primary, {"vols": 0, "usedKiB": 0, "coldUntieredKiB": 0})
        w["vols"] += 1; w["usedKiB"] += used
        sv = out["svm"].setdefault(str((v.get("vserver") or {}).get("name") or ""), {"vols": 0, "usedKiB": 0})
        sv["vols"] += 1; sv["usedKiB"] += used
        nm = v.get("name") or ""
        feats = v.get("enabledEfficiencyFeatures")     # the list of storage efficiency features Active IQ reports as on for the volume; None when the field was not asked for
        if isinstance(feats, list):
            out["effReported"] += 1
            if rw and not feats and str(v.get("state") or "online").lower() == "online":
                out["noEfficiency"].append(nm)
        if used > 0 and inact / used > 0.5 and str(v.get("tieringPolicy") or "NONE").upper() == "NONE":
            out["coldUntiered"]["vols"] += 1; out["coldUntiered"]["kiB"] += inact; w["coldUntieredKiB"] += inact
        production = rw and bool(names) and primary not in _NON_PRODUCTION_WORKLOADS
        if production:
            out["prodVols"] += 1
            if v.get("snapshotCount") == 0:
                out["prodNoSnapshots"].append(nm)
            if v.get("isARPEnabled") is False:
                out["prodArpOff"].append(nm)
        if rw and prov.get("isThinProvisioned") is False:
            out["thick"] += 1
        if str(v.get("state") or "online").lower() != "online":
            out["offline"] += 1
        if (v.get("usedCapacityPercentage") or 0) >= 90:
            out["over90"].append(nm)
            if v.get("isAutoSizeEnabled") is False:
                out["over90AutosizeOff"].append(nm)
        f = v.get("files") or {}
        if f.get("total") and (f.get("used") or 0) / f["total"] > 0.9:
            out["inode90"].append(nm)
        recs = v.get("volumeRecommendations") or []
        if recs:
            out["cloudVols"] += 1
            if any(r.get("isCloudReady") for r in recs):
                out["cloudReadyVols"] += 1
            for r in recs:
                d = str(r.get("destination") or "")
                out["cloud"][d] = out["cloud"].get(d, 0) + 1
        a = v.get("aggregate") or {}
        if a.get("name") and a["name"] not in seen_aggs:
            seen_aggs[a["name"]] = a
    for a in seen_aggs.values():
        out["aggs"] += 1
        out["tieredKiB"] += a.get("tieredKB") or 0
        out["aggsInactiveReporting"] += 1 if a.get("isInactiveDataReportingEnabled") else 0
        if a.get("tieringProvider"):
            t = out["tierProviders"].setdefault(str(a["tieringProvider"]), {"aggs": 0, "tieredKiB": 0})
            t["aggs"] += 1; t["tieredKiB"] += a.get("tieredKB") or 0
    return out


def _tiered_measured_tb(lv):
    """The size of the data Active IQ reports as tiered to an object store (Aggregate.tieredKB, summed over the aggregates behind the system's volumes), in TB; None when the volume read gave no such figure.
    It is a measured figure, unlike clusterOutsidePerfTierTB, which is worked out as used capacity minus the performance tier."""
    w = (lv or {}).get("workload") if isinstance(lv, dict) else None
    kib = (w or {}).get("tieredKiB") if isinstance(w, dict) else None
    return round(kib / (1024 ** 3), 3) if isinstance(kib, (int, float)) and kib > 0 else None


def _ship_date_of(s):
    """Original ship date: the field the system list carries, else Active IQ's own shipment date from the platform extras (every ONTAP system has one; the list field is empty)."""
    d = (s.get("originalShipDate") or "")
    if d:
        return d
    return str(((s.get("pExtras") or {}).get("shipDate")) or "")


def _age_of(s):
    """Age in years as Active IQ reports it when that is plausible (0-30), else counted from the shipment date (some systems have no age and a few carry impossible ones)."""
    a = s.get("ageInYears")
    if isinstance(a, (int, float)) and 0 <= a <= 30:
        return a
    d = _ship_date_of(s)
    try:
        t = datetime.strptime(d[:10], "%Y-%m-%d")
        y = (datetime.now() - t).days / 365.25
        return round(y) if 0 <= y <= 40 else None
    except Exception:
        return None


def _build_platform_extras(r):
    """Compact per-system extras from the ESERIES_CAP_FIELDS merge row (ONTAP / E-Series / StorageGRID)."""
    if not isinstance(r, dict):
        return None
    out = {}
    if r.get("supportAddOns"):
        out["supportAddOns"] = r["supportAddOns"]
    for k_in, k_out in (("systemShipmentDate", "shipDate"), ("utcOffset", "utcOffset"), ("latestSalesOrder", "salesOrder"),
                        ("isFlexPod", "isFlexPod"), ("isNodar", "isNodar")):
        if r.get(k_in) not in (None, "", False):
            out[k_out] = r[k_in]
    hw = r.get("hardwareCapabilities")
    if hw:
        out["hwLimits"] = {
            "maxCapacityTB": round((hw.get("maxSupportedCapacityKiB") or 0) / (1024 ** 3), 1),
            "driveLimits": [{"class": d.get("class"), "max": d.get("maxSupportedDrives")} for d in (hw.get("driveClassLimits") or [])],
            "shelfLimits": [{"model": d.get("model"), "max": d.get("maxSupportedShelves")} for d in (hw.get("shelfModelLimits") or [])],
        }
    en = r.get("energyConsumptionMetrics")
    if en:
        acts = [a for a in (en.get("actualEnergyConsumptions") or []) if a]
        acts.sort(key=lambda a: a.get("generatedDate") or "", reverse=True)
        proj = en.get("projectedEnergyConsumption") or {}
        pub = en.get("publishedPowerConsumption") or {}
        pw = [a.get("powerW") for a in acts if a.get("powerW")]
        out["energy"] = {
            "latest": ({"powerW": acts[0].get("powerW"), "heatBTU": acts[0].get("heatBTU"), "effWTB": acts[0].get("powerEfficiencyWTB"),
                        "ambientC": acts[0].get("ambientTemperatureCelsius"), "date": (acts[0].get("generatedDate") or "")[:10]} if acts else None),
            "avgPowerW": round(sum(pw) / len(pw), 1) if pw else None,
            "samples": len(acts),
            "projectedPowerW": proj.get("powerW"), "projectedHeatBTU": proj.get("heatBTU"),
            "typicalPowerW": pub.get("typicalPowerW"), "worstPowerW": pub.get("worstPowerW"),
        }
    drs = r.get("drivesSummary")
    if drs:
        out["drives"] = [{
            "model": d.get("driveModel"), "type": d.get("driveType"), "count": d.get("count") or 0,
            "capGB": round((d.get("driveCapacityKiB") or 0) * 1024 / 1e9, 0) if d.get("driveCapacityKiB") else None,
            "rpm": d.get("revolutionsPerMinute"), "eos": (d.get("endOfSupportDate") or "")[:10] or None,
            "fwCur": (d.get("firmware") or {}).get("currentVersion"), "fwRec": (d.get("firmware") or {}).get("recommendedVersion"),
        } for d in drs if d]
    hist = r.get("osUpgradeHistory")
    if hist:
        out["upgradeHistory"] = [{"from": h.get("fromVersion"), "to": h.get("toVersion"), "date": (h.get("postUpgradeAsupGenDate") or "")[:10]} for h in hist if h]
    for k_in, k_out in (("securityFiles", "securityFiles"), ("systemFiles", "systemFiles")):
        if r.get(k_in):
            out[k_out] = [{"type": f.get("type"), "cur": f.get("currentVersion"), "rec": f.get("recommendedVersion"), "auto": f.get("autoUpdateEligible")} for f in r[k_in] if f]
    if r.get("nvsRAM"):
        out["nvsram"] = {"cur": r["nvsRAM"].get("currentVersion"), "rec": r["nvsRAM"].get("recommendedVersion")}
    if (r.get("parentGrid") or {}).get("gridName"):
        out["parentGrid"] = r["parentGrid"]["gridName"]
    sc = []
    for site in (r.get("gridSites") or []):
        cap = site.get("siteCapacity") or {}
        cf, ph = cap.get("configured") or {}, cap.get("physical") or {}
        tb = lambda k: round((k or 0) / (1024 ** 3), 2)
        total = ph.get("actualKiB") or ph.get("rawMarketingKiB") or 0
        # usedDataKiB already holds the metadata; usedKiB (the monthly figure) is usedData + the metadata reserve.
        used = cf.get("usedDataKiB") or 0
        resv = cf.get("reservedMetadataKiB") or 0
        rep_month = (cap.get("reportedOn") or "")[:7]
        monthly = []
        for m in (site.get("monthlyCapacity") or []):
            if not m:
                continue
            mc = m.get("configured") or {}
            mk = mc.get("usedDataKiB") or (((mc.get("usedKiB") or 0) - resv) if mc.get("usedKiB") else 0)
            mo = m.get("month")
            # Active IQ fills months after the latest AutoSupport with its own projection; flag them so no chart treats them as measured.
            monthly.append({"month": mo, "totalTB": tb((m.get("physical") or {}).get("actualKiB")), "usedTB": tb(mk),
                            "projected": bool(rep_month and mo and mo > rep_month)})
        sc.append({"site": site.get("name"), "totalTB": tb(total), "usedTB": tb(used), "usableLeftTB": tb(cf.get("usableKiB")),
                   "usedPct": round(used / total * 100, 1) if total else None, "reportedOn": (cap.get("reportedOn") or "")[:10],
                   "monthly": monthly})
    if sc:
        out["siteCapacity"] = sc
    return out or None


def _build_cabling(r):
    """Compact cabling facts for one ONTAP system from the CABLING_FIELDS pass: controller ports, and per shelf the module ports that are connected
    plus the distinct controller paths (adapter + shelf module) its drives use. Nothing is inferred beyond what Active IQ reports."""
    if not isinstance(r, dict):
        return None
    out = {}
    pi = r.get("portInterface") or {}
    ports = []
    for p in (pi.get("onboardPorts") or []):
        if p and p.get("portAddress"):
            ports.append({"n": p.get("portAddress"), "slot": p.get("slotNumber"), "st": p.get("portStatus"), "gbps": p.get("operationalSpeedGbps"),
                          "plug": p.get("plugType"), "cable": p.get("cableType"), "proto": p.get("configuredProtocol")})
    for c in (pi.get("adapterCards") or []):
        for p in ((c or {}).get("ports") or []):
            if p and p.get("portAddress"):
                ports.append({"n": p.get("portAddress"), "slot": c.get("slotNumber"), "card": c.get("adapterName"), "st": p.get("portStatus"), "gbps": p.get("operationalSpeedGbps"),
                              "plug": p.get("plugType"), "cable": p.get("cableType"), "proto": p.get("configuredProtocol")})
    if ports:
        out["ports"] = ports
    shelves = []
    for sh in (r.get("shelves") or []):
        if not sh:
            continue
        mods = {}
        for p in ((sh.get("ports") or {}).get("ports") or []):
            if not p or p.get("isInternal"):
                continue
            m = str(p.get("moduleId") or "?")
            e = mods.setdefault(m, {"ext": 0, "conn": 0, "cable": ""})
            e["ext"] += 1
            if (p.get("connector") or {}).get("state") == "CONNECTED" or (p.get("cable") or {}).get("isConnected"):
                e["conn"] += 1
                tech = (p.get("cable") or {}).get("technology")
                if tech and not e["cable"]:
                    e["cable"] = tech
        paths, drives, nosec, bad, spares, slots = {}, 0, 0, [], 0, []
        for dv in (((sh.get("drives") or {}).get("drives")) or []):
            if not dv:
                continue
            drives += 1
            if dv.get("slot") is not None:
                slots.append(int(dv.get("slot")))
            _mode = str(dv.get("mode") or "").upper()
            if _mode in ("BROKEN", "MAINTENANCE", "ORPHAN", "PENDING", "UNKNOWN") and dv.get("slot") is not None:
                bad.append({"slot": int(dv.get("slot")), "mode": _mode})
            elif _mode == "SPARE":
                spares += 1
            pp = str(dv.get("primaryPath") or "").split(".")[0]
            sp = str(dv.get("secondaryPath") or "").split(".")[0]
            if not sp:
                nosec += 1
            k = (pp, str(dv.get("primaryPort") or ""), sp, str(dv.get("secondaryPort") or ""))
            paths[k] = paths.get(k, 0) + 1
        shelves.append({"id": str(sh.get("shelfId")), "dev": sh.get("devicePath"), "internal": bool(sh.get("isInternal")),
                        "model": (sh.get("hardwareModel") or {}).get("name"), "iom": (sh.get("moduleHardwareModel") or {}).get("name"),
                        "mods": mods, "drives": drives, "noSecondary": nosec, "bad": bad, "spares": spares, "slots": sorted(set(slots)),
                        "bays": {"total": int((sh.get("bays") or {}).get("totalCount") or 0), "empty": int((sh.get("bays") or {}).get("emptyCount") or 0)},
                        "paths": [{"p": k[0], "pm": k[1], "s": k[2], "sm": k[3], "n": n} for k, n in sorted(paths.items())]})
    if shelves:
        out["shelves"] = shelves
    return out or None


def _shelf_detail(r):
    """{shelf serial: {moduleType, logicalIdentifier, productIdentification}} from one system record, None when no shelf reports any."""
    out = {}
    for sh in (r.get("shelves") or []):
        if isinstance(sh, dict) and sh.get("serialNumber"):
            d = {k: sh[k] for k in ("moduleType", "logicalIdentifier", "productIdentification") if sh.get(k)}
            if d:
                out[sh["serialNumber"]] = d
    return out or None


def _lif_failover_summary(r):
    """How many logical interfaces the cluster has, which have automatic revert to the home port switched off (named svm/lif, all of them), and the failover groups in use."""
    n, off, groups = 0, [], set()
    for v in (((r.get("cluster") or {}).get("vservers")) or []):
        for lif in ((v or {}).get("logicalInterfaces") or []):
            fc = (lif or {}).get("failoverConfiguration") or {}
            n += 1
            if fc.get("isAutoRevertToHomeEnabled") is False:
                off.append("%s/%s" % ((v or {}).get("name"), lif.get("name")))
            if fc.get("groupName"):
                groups.add(fc["groupName"])
    return {"lifs": n, "autoRevertOff": sorted(off), "groups": sorted(groups)} if n else None


def _perf_history(r):
    """The cluster's monthly capacity series on the performance tier: [{month, usableKiB, perfUsedKiB}] oldest first; None when no month reports the performance-tier figure."""
    rows = [{"month": m.get("month"), "usableKiB": (m.get("configured") or {}).get("usableKiB"), "perfUsedKiB": (m.get("physical") or {}).get("usedPerformanceTierKiB")}
            for m in (((r.get("cluster") or {}).get("monthlyCapacity")) or []) if isinstance(m, dict) and m.get("month")]
    rows = [x for x in rows if x["perfUsedKiB"] is not None]
    return sorted(rows, key=lambda x: str(x["month"])) or None


def _site_carbon(r):
    c = ((r.get("site") or {}).get("carbonEmission")) or {}
    if c.get("emissionFactorPerKwh") is None and not c.get("carbonMitigation"):
        return None
    m = c.get("carbonMitigation") or {}
    return {"emissionFactorPerKwh": c.get("emissionFactorPerKwh"), "mitigationPercentage": m.get("mitigationPercentage"), "userModified": m.get("userModified")}


def _drive_detail_summary(shelves):
    """Per-shelf drive summary of one system record, so a cluster's drives can be counted once however many nodes list its shelves: [{serial, internal, drives, modes, firmware, models,
    noSecondPath, hoursN, hoursSum, maxHours, over5}] where `internal` is the shelf's own isInternal (None when not reported) and the drive's role is its `mode`. None when no shelf lists a drive."""
    out = []
    for sh in (shelves or []):
        if not isinstance(sh, dict):
            continue
        drives = [d for d in (((sh.get("drives") or {}).get("drives")) or []) if isinstance(d, dict)]
        if not drives:
            continue
        hrs = [d["powerOnHours"] for d in drives if isinstance(d.get("powerOnHours"), (int, float))]
        count = lambda key: {k: n for k, n in sorted(collections.Counter(str(key(d)) for d in drives if key(d)).items(), key=lambda kv: -kv[1])}
        out.append({"serial": sh.get("serialNumber"), "internal": sh.get("isInternal"), "drives": len(drives), "modes": count(lambda d: d.get("mode")),
                    "firmware": count(lambda d: d.get("firmwareRevision")), "models": count(lambda d: (d.get("hardwareModel") or {}).get("name")),
                    "noSecondPath": sum(1 for d in drives if not d.get("secondaryPath")), "hoursN": len(hrs), "hoursSum": sum(hrs), "maxHours": max(hrs) if hrs else None,
                    "over5": sum(1 for h in hrs if h / 8766.0 > 5)})
    return {"shelves": out} if out else None


def _sp_adapter_firmware(r):
    """{type: 'SP' | 'BMC', version} from the service processor or BMC adapter of one system record, None when it reports none."""
    for slot in ((r.get("adapterInterface") or {}).get("slots") or []):
        for a in (slot.get("adapters") or []):
            t = (a or {}).get("__typename")
            v = str((a or {}).get("firmwareRevision") or "").strip()
            if t in ("ServiceProcessorAdapter", "BaseboardManagementControllerAdapter") and v and v.strip("() ").lower() not in ("null", "none", "n/a", "unknown", "-", ""):
                return {"type": "SP" if t == "ServiceProcessorAdapter" else "BMC", "version": v}
    return None


def _build_ontap_extras2(r):
    """Adapter/FC inventory, Cloud Insights hosts/tenants and Active IQ talking points for one ONTAP system."""
    if not isinstance(r, dict):
        return None
    out = {}
    ads = []
    for slot in ((r.get("adapterInterface") or {}).get("slots") or []):
        for a in (slot.get("adapters") or []):
            if not a:
                continue
            ifs = a.get("interfaces") or []
            ent = {"slot": slot.get("slotNumber"), "name": a.get("name"), "type": a.get("type"), "pn": a.get("marketingPartNumber"),
                   "serial": a.get("serialNumber"), "fw": a.get("firmwareRevision"), "ports": len(ifs)}
            if a.get("__typename") == "FibreChannelAdapter":
                ent["fc"] = [{"name": i.get("name"), "state": i.get("state"), "wwnn": i.get("fcNodeName"), "addr": i.get("portAddress")} for i in ifs]
            ads.append(ent)
    if ads:
        out["adapters"] = ads
    hosts = r.get("cloudInsightsHosts") or []
    if hosts:
        out["ciHosts"] = [{"name": h.get("name"), "os": h.get("operatingSystem"), "hypervisor": bool(h.get("isHypervisor")),
                           "active": bool(h.get("isActive")), "vms": len(h.get("virtualMachines") or [])} for h in hosts if h]
    tens = r.get("cloudInsightsTenants") or []
    if tens:
        out["ciTenants"] = [{"app": (t.get("application") or {}).get("name"), "version": (t.get("application") or {}).get("version"),
                             "status": (t.get("application") or {}).get("status")} for t in tens if t]
    if r.get("propensityTalkingPoints"):
        out["talkingPoints"] = [str(x) for x in r["propensityTalkingPoints"]]
    if r.get("nextBestActionTalkingPoints"):
        out["nextBestActions"] = [str(x) for x in r["nextBestActionTalkingPoints"]]
    return out or None


def _aggregate_forecast(name, trend):
    """Summarise Active IQ's capacity forecast for one aggregate. Each trend point has year, month, tense (PAST, REFERENCE or FUTURE) and
    usedAsPercentageOfAllocatedKB (a fraction: 0.8 = 80%). Returns the current %, the months until the projection reaches 90% and 100%, and the end %."""
    pts = [t for t in (trend or []) if t.get("usedAsPercentageOfAllocatedKB") is not None]
    if not pts:
        return None
    now = datetime.now(timezone.utc)
    cur = None
    for t in pts:
        if t.get("tense") != "FUTURE":
            cur = t
    if cur is None:
        cur = pts[0]
    fut = [t for t in pts if t.get("tense") == "FUTURE"]
    def months_from_now(t):
        return (int(t["year"]) - now.year) * 12 + (int(t["month"]) - now.month)
    def first_at(limit):
        for t in fut:
            if t["usedAsPercentageOfAllocatedKB"] >= limit:
                return max(0, months_from_now(t))
        return None
    return {"name": name, "currentPct": round(cur["usedAsPercentageOfAllocatedKB"] * 100, 1),
            "monthsTo90": first_at(0.9), "monthsTo100": first_at(1.0),
            "endPct": round(pts[-1]["usedAsPercentageOfAllocatedKB"] * 100, 1), "endMonth": f'{pts[-1]["year"]}-{int(pts[-1]["month"]):02d}'}


def _normalize_lifecycle_events(events):
    """daysToEvent is deprecated in Active IQ (use eventDate). Compute it from eventDate when the event has one; otherwise keep the value Active IQ sent.
    Active IQ reports 0 for an event that is imminent or already under way, so the computed value is never negative."""
    out = []
    now = datetime.now(timezone.utc)
    for e in (events or []):
        e = dict(e)
        ed = e.get("eventDate")
        if ed:
            try:
                when = datetime.fromisoformat(str(ed).replace("Z", "+00:00"))
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                e["daysToEvent"] = max(0, int(-(-(when - now).total_seconds() // 86400)))
            except Exception:
                pass
        out.append(e)
    return out


# ── Resumable harvest ────────────────────────────────────────────────────────
# A full harvest is many thousands of Active IQ calls and takes about an hour; it keeps everything in memory and saves once at the end, so a
# restart or a crash used to throw all of it away. Every completed read-only GraphQL call is therefore written to a small local file while the
# harvest runs, and a harvest that finds the files of an interrupted run (same account, not older than _RESUME_MAX_AGE_S) replays those answers
# instead of asking Active IQ again. A harvest that finishes clears them, so the next Refresh is always a fresh read. The files sit in the system
# temp folder (override with ARIA_RESUME_DIR), not in the synchronised project folder. ARIA_HARVEST_RESUME=0 switches the feature off.
_RESUME_MAX_AGE_S = 6 * 3600
_resume = {"dir": None, "thread": None, "hits": 0, "misses": 0, "stored": 0}


def _resume_root():
    return Path(os.environ.get("ARIA_RESUME_DIR") or (Path(tempfile.gettempdir()) / "aria_harvest_resume"))


def _resume_key(query):
    import hashlib
    return hashlib.sha1(query.encode("utf-8")).hexdigest()


def _resume_begin(account_id):
    """Start the resume cache for the harvest running on this thread. Returns the number of answers kept from an interrupted run (0 = fresh start)."""
    _resume.update({"dir": None, "thread": None, "hits": 0, "misses": 0, "stored": 0})
    if str(os.environ.get("ARIA_HARVEST_RESUME", "1")).strip().lower() in ("0", "false", "no", "off"):
        return 0
    try:
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(account_id or "default"))[:80]
        d = _resume_root() / safe
        kept = 0
        if d.is_dir():
            files = list(d.glob("*.json.gz"))
            newest = max((f.stat().st_mtime for f in files), default=0)
            if files and time.time() - newest <= _RESUME_MAX_AGE_S:
                kept = len(files)
            else:
                for f in d.glob("*"):
                    try:
                        f.unlink()
                    except OSError:
                        pass
        d.mkdir(parents=True, exist_ok=True)
        _resume.update({"dir": d, "thread": threading.get_ident()})
        return kept
    except Exception as e:
        print(f"  [HARVEST] Resume cache unavailable (full harvest): {e}", flush=True)
        _resume.update({"dir": None, "thread": None})
        return 0


def _resume_usable(query, variables):
    return (_resume.get("dir") is not None and _resume.get("thread") == threading.get_ident() and not variables
            and not str(query).lstrip().lower().startswith("mutation"))


def _resume_lookup(query):
    try:
        p = _resume["dir"] / (_resume_key(query) + ".json.gz")
        if p.is_file():
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                rec = json.load(fh)
            if rec.get("q") == query:
                _resume["hits"] += 1
                return rec.get("status") or 200, rec.get("resp")
    except Exception:
        pass
    return None


def _resume_store(query, status, resp):
    """Keep an answer that carries data (a page with a null field on one system still counts; a privilege or proxy error does not)."""
    try:
        data = resp.get("data") if isinstance(resp, dict) else None
        if status != 200 or not isinstance(data, dict) or not any(v is not None for v in data.values()):
            return
        p = _resume["dir"] / (_resume_key(query) + ".json.gz")
        tmp = p.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=3) as fh:
            json.dump({"q": query, "status": status, "resp": resp}, fh)
        os.replace(tmp, p)
        _resume["stored"] += 1
    except Exception:
        pass


def _resume_finish(success):
    """A finished harvest removes its answers (the next one reads fresh); an interrupted one leaves them for the next start."""
    d = _resume.get("dir")
    summary = (_resume["hits"], _resume["misses"])
    if d is not None and success:
        for f in d.glob("*"):
            try:
                f.unlink()
            except OSError:
                pass
    _resume.update({"dir": None, "thread": None})
    return summary


# ── The access token of a running harvest ────────────────────────────────────
# Active IQ's access token is short-lived (about an hour). A full harvest of a large fleet takes longer than that (about 75 minutes), and every call made after the
# token ran out came back as HTTP 401 ("Unable to fetch watchlist details: Request failed with status code 401"): whole watchlists lost their risks and cases, and
# the harvest still saved, so reports read as if those systems had no findings. The harvest therefore registers its refresh token here. Every call it makes on its
# call swaps in the current access token, the token is renewed when it is older than _TOKEN_RENEW_AFTER_S, and a call that is still refused (HTTP 401, or a
# GraphQL error that says 401) renews it once and is repeated. The state is found by the token a call carries, so the worker threads the harvest starts (aggregates,
# per-customer health score and recommendations, which run last) are covered too; a call with any other token passes through unchanged. A personal access token is
# the access token itself and is never renewed.
_TOKEN_RENEW_AFTER_S = 40 * 60
_TOKEN_RETRY_GAP_S = 60       # a refusal is answered with a new token at most once a minute: a refusal that a new token does not cure is not the token's fault
_auth = {}          # an access token the harvest was issued (the first one and every renewal) -> the state of that harvest
_auth_thread = {}   # thread id of the harvest -> its state, for the figures at the end
_AUTH_FAILURE = re.compile(r"status code 401|unauthori[sz]ed|token (?:is )?(?:expired|invalid)|jwt expired|invalid (?:access )?token", re.I)


def _auth_begin(refresh_token, token):
    """Register the access token of the harvest that runs on this thread. The worker threads it starts carry the same token and are covered through it."""
    _auth_end()                                       # a state an earlier harvest on this thread left behind
    if _is_pat(refresh_token) or not refresh_token or not token:
        return
    st = {"refresh": refresh_token, "token": token, "issued": time.time(), "known": {token}, "lock": threading.Lock(), "renewals": 0, "refused": 0, "tried": 0.0}
    _auth[token] = st
    _auth_thread[threading.get_ident()] = st


def _auth_end():
    """Forget the harvest's tokens; returns (renewals, refused calls)."""
    st = _auth_thread.pop(threading.get_ident(), None) or {}
    for t in st.get("known", ()):
        _auth.pop(t, None)
    return st.get("renewals", 0), st.get("refused", 0)


def _auth_stats():
    st = _auth_thread.get(threading.get_ident()) or {}
    return {"renewals": st.get("renewals", 0), "refused": st.get("refused", 0)}


def _auth_refused(token=None):
    st = _auth.get(token) or _auth_thread.get(threading.get_ident())
    if st:
        st["refused"] += 1


def _error_codes(resp):
    """The error codes Active IQ documents (extensions.code: UNAUTHENTICATED, FORBIDDEN, BAD_USER_INPUT, NOT_FOUND_ERROR, USER_API_RATE_LIMIT_EXCEEDED, REQUEST_TIMEOUT) in a response."""
    out = set()
    if isinstance(resp, dict):
        for e in resp.get("errors") or []:
            if isinstance(e, dict):
                c = (e.get("extensions") or {}).get("code") if isinstance(e.get("extensions"), dict) else None
                if c:
                    out.add(str(c))
    return out


def _is_auth_failure(status, resp):
    """True when Active IQ refused the access token: HTTP 401, the documented UNAUTHENTICATED code, or a GraphQL error whose message says so (FORBIDDEN is a missing role: a new token does not help)."""
    if status == 401 or "UNAUTHENTICATED" in _error_codes(resp):
        return True
    if isinstance(resp, dict):
        for e in resp.get("errors") or []:
            if _AUTH_FAILURE.search(str(e.get("message", "") if isinstance(e, dict) else e)):
                return True
    return False


def _auth_token(token, force=False):
    """The access token to send for a call that was given `token`: the harvest's current one when `token` is one this harvest was issued, renewed first when it
    has aged out (or when `force` says the one in use was refused), whichever thread makes the call. Any other token is returned unchanged."""
    global _current_token
    st = _auth.get(token)
    if not st:
        return token
    with st["lock"]:
        if force and token != st["token"]:
            return st["token"]                              # already renewed since this call was made
        due = time.time() - st["issued"] > _TOKEN_RENEW_AFTER_S
        if force and time.time() - st["tried"] < _TOKEN_RETRY_GAP_S:
            force = due = False                             # asked for a new token a moment ago: do not hammer the token endpoint
        if force or due:
            st["tried"] = time.time()
            new = None
            try:
                status, raw = _rest("access_token", refresh_token=st["refresh"])
                if status == 200:
                    text = raw.decode("utf-8", errors="replace")
                    try:
                        data = json.loads(text)
                    except ValueError:
                        data = None
                    new = data.get("access_token") if isinstance(data, dict) else None
                    if not new:
                        bare = text.strip().strip('"')
                        new = bare if len(bare) > 30 else None
                else:
                    print(f"  [HARVEST] Access token renewal rejected: HTTP {status}", flush=True)
            except Exception as e:
                print(f"  [HARVEST] Access token renewal failed: {e}", flush=True)
            if new:
                st["known"].add(new)
                _auth[new] = st
                st["token"] = new
                st["issued"] = time.time()
                st["renewals"] += 1
                _current_token = new
                print(f"  [HARVEST] Access token renewed (renewal {st['renewals']})", flush=True)
            else:
                st["issued"] = time.time() - _TOKEN_RENEW_AFTER_S + 60      # try again in a minute, not on every call
        return st["token"]


def _gql(token, query, variables=None):
    if _resume_usable(query, variables):
        got = _resume_lookup(query)
        if got is not None:
            return got
        status, resp = _gql_live(token, query, variables)
        _resume["misses"] += 1
        _resume_store(query, status, resp)
        return status, resp
    return _gql_live(token, query, variables)


def _gql_live(token, query, variables=None):
    token = _auth_token(token)
    status, parsed = _gql_once(token, query, variables)
    if _is_auth_failure(status, parsed):
        new = _auth_token(token, force=True)
        if new != token:
            print("  [GQL] Active IQ refused the access token (HTTP 401); a new one was obtained and the call is repeated", flush=True)
            status, parsed = _gql_once(new, query, variables)
        if _is_auth_failure(status, parsed):
            _auth_refused(token)
    return status, parsed


_GQL_NOISE = {}


class _AiqBudget:
    """NetApp publishes the Active IQ limit: 300 requests in any five-minute period per originating IP address; past it every call answers HTTP 429 until the window moves on.
    The harvest (several threads) and the raw capture share this address, so every call passes here first: when 290 calls were made in the last 300 seconds the next one waits until
    the oldest leaves the window. Below that it never waits. ARIA_GQL_BUDGET=0 switches it off, another number changes the 290."""

    def __init__(self, limit=290, window=300.0, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.window, self.clock, self.sleep = limit, window, clock, sleep
        self.calls = collections.deque()
        self.lock = threading.Lock()
        self.waited = 0.0

    def wait(self):
        if self.limit <= 0:
            return 0.0
        total = 0.0
        while True:
            with self.lock:
                now = self.clock()
                while self.calls and now - self.calls[0] >= self.window:
                    self.calls.popleft()
                if len(self.calls) < self.limit:
                    self.calls.append(now)
                    self.waited += total
                    return total
                pause = self.window - (now - self.calls[0]) + 0.05
            self.sleep(pause)
            total += pause


try:
    _AIQ_BUDGET = _AiqBudget(limit=int(os.environ.get("ARIA_GQL_BUDGET", "290")))
except ValueError:
    _AIQ_BUDGET = _AiqBudget()

# The request-rate budget above caps total calls per 5 minutes but never capped how many
# could be IN FLIGHT AT ONCE. Before the harvest was parallelized (5.6.1042), calls were
# made one at a time anyway, so this never mattered. Once several ThreadPoolExecutor
# sections run concurrently (watchlist systems, clusters/risks/cases, the ten TAM-scoped
# queries, aggregates, health-score, cust-recs), a restricted, watchlist-heavy account
# could have 20-30+ requests truly simultaneous -- confirmed live: Active IQ silently
# returned 0 systems for the large majority of a 50-watchlist account's watchlist-serial
# resolution (step 14c, unchanged, still sequential, 4 retries) even though every one of
# those watchlists has real members when queried in isolation via /api/resolve-watchlist
# moments later. That step runs last and has the weakest retry budget, so it took the
# brunt of whatever the earlier burst of concurrency did to Active IQ's backend (likely a
# concurrent-connection limit distinct from the published per-5-minute request count).
# This semaphore caps true simultaneous in-flight calls across every pool, independent of
# how many separate ThreadPoolExecutors exist; ARIA_GQL_CONCURRENCY overrides the default.
try:
    _AIQ_CONCURRENCY = threading.Semaphore(max(1, int(os.environ.get("ARIA_GQL_CONCURRENCY", "6"))))
except ValueError:
    _AIQ_CONCURRENCY = threading.Semaphore(6)


def _gql_once(token, query, variables=None):
    _AIQ_BUDGET.wait()
    _AIQ_CONCURRENCY.acquire()
    try:
        return _gql_once_throttled(token, query, variables)
    finally:
        _AIQ_CONCURRENCY.release()


def _gql_once_throttled(token, query, variables=None):
    body = {"query": query}
    if variables:
        body["variables"] = variables
    status, raw = _http("POST", _gql_url(), {
        "Authorization": _pat_raw(token) if _is_pat(token) else f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }, body)
    raw_text = raw.decode("utf-8", errors="replace")
    # ActiveIQ's GraphQL API occasionally returns literal NaN or Infinity in
    # Float fields (e.g. qoqUtilizationPercentage, yoyUtilizationPercentage).
    # These are valid JavaScript but invalid JSON — json.loads will raise
    # JSONDecodeError. Sanitize before parsing.
    raw_text = re.sub(r'\bNaN\b', 'null', raw_text)
    raw_text = re.sub(r'\b-?Infinity\b', 'null', raw_text)
    try:
        parsed = json.loads(raw_text)
        # json.loads("null") returns None — treat as empty response
        if parsed is None:
            parsed = {}
        return status, parsed
    except json.JSONDecodeError:
        # Non-JSON body (e.g. HTML error page from proxy/Zscaler)
        snippet = raw_text[:300].strip()
        _m = re.search(r"<title>(.*?)</title>", raw_text, re.I | re.S)
        if _m:                                              # an error page from the gateway: say so in one line, and not on every repeat
            snippet = re.sub(r"\s+", " ", _m.group(1)).strip()[:120]
        _k = (status, snippet)
        _n = _GQL_NOISE.get(_k, [0, 0.0])
        _n[0] += 1
        if time.time() - _n[1] > 60:
            print(f"  [GQL] Non-JSON response (HTTP {status}): {snippet}" + (f" (x{_n[0]} since the last line)" if _n[0] > 1 else ""), flush=True)
            _n[0], _n[1] = 0, time.time()
        _GQL_NOISE[_k] = _n
        return status, {"errors": [{"message": f"Non-JSON response (HTTP {status}): {snippet}"}]}


def _check_acknowledged_risks_vs_kev(risks_by_serial):
    """Cross-reference every acknowledged risk's CVE(s) against the CISA KEV
    (Known Exploited Vulnerabilities) catalog. Returns a list of
    {serialNumber, riskId, riskTitle, cveId, acknowledgedBy, acknowledgementDate,
     justification, kevDateAdded, kevDueDate, kevRequiredAction} for every match
    — i.e. every case where a TAM accepted/deferred a risk that has since been
    confirmed under active real-world exploitation. Returns [] if the KEV
    catalog hasn't been fetched yet or contains no entries."""
    flagged = []
    try:
        if not KEV_PATH.exists():
            return flagged
        kev_data = json.loads(KEV_PATH.read_text(encoding='utf-8'))
        kev_by_cve = {v.get('cveID'): v for v in kev_data.get('vulnerabilities', []) if v.get('cveID')}
        if not kev_by_cve:
            return flagged

        for serial, risks in risks_by_serial.items():
            for r in risks:
                ack = r.get('acknowledgement')
                if not ack:
                    continue
                for cve in (r.get('cves') or []):
                    cve_id = cve.get('id') if isinstance(cve, dict) else None
                    if cve_id and cve_id in kev_by_cve:
                        kev_entry = kev_by_cve[cve_id]
                        flagged.append({
                            'serialNumber': serial,
                            'riskId': r.get('riskId', ''),
                            'riskTitle': r.get('shortName') or r.get('riskDetail', ''),
                            'cveId': cve_id,
                            'acknowledgedBy': ack.get('acknowledgedBy', ''),
                            'acknowledgementDate': ack.get('acknowledgementDate', ''),
                            'justification': ack.get('justification', ''),
                            'kevDateAdded': kev_entry.get('dateAdded', ''),
                            'kevDueDate': kev_entry.get('dueDate', ''),
                            'kevRequiredAction': kev_entry.get('requiredAction', ''),
                        })
    except Exception as e:
        print(f'  [KEV-ACK] Cross-reference failed: {e}', flush=True)
    return flagged


def _do_full_harvest(watchlist_ids=None, account=None):
    """Execute the full AIQ GraphQL harvest. Returns the result dict.
    This is the core logic extracted from handle_harvest, now reusable
    for both synchronous and background calls.

    If watchlist_ids is provided (list of ID strings), only systems in those
    watchlists are fetched and merged (deduplicated by serialNumber).
    For backward compatibility, a bare string is also accepted.

    If `account` is provided (dict with id/label/refreshToken/watchlistId —
    see _get_accounts()), that account's credential is used instead of the
    top-level aiq_config.json fields, its watchlistId is merged into
    watchlist_ids, and every system/cluster/risk/case in the result is
    tagged with accountId/accountLabel before being cached under that
    account's own cache row (see _sync_all_accounts).
    """
    global _is_syncing, _last_sync_error

    with _sync_lock:
        if _is_syncing:
            raise Exception("Sync already in progress")
        _is_syncing = True
        _last_sync_error = None

    # Normalise: accept a bare string or a list of strings
    if isinstance(watchlist_ids, str):
        watchlist_ids = [w.strip() for w in watchlist_ids.split(",") if w.strip()]
    watchlist_ids = list(watchlist_ids or [])  # empty list == no filter (all systems)
    if account and account.get("watchlistId"):
        for _wl in str(account["watchlistId"]).split(","):
            _wl = _wl.strip()
            if _wl and _wl not in watchlist_ids:
                watchlist_ids.append(_wl)

    start_time = time.time()

    _phases, _ph = [], [time.time(), 'start']

    def _phase(label):

        """Closes the previous phase of this harvest and starts the next: the seconds per phase end up in the log and in the result, so a slow harvest can be explained."""

        _now = time.time(); _phases.append([_ph[1], round(_now - _ph[0], 1)]); _ph[0] = _now; _ph[1] = str(label)[:60]
        _harvest_progress.update({"phase": _ph[1], "phaseStartedAt": _now})
    try:
        _kept = _resume_begin((account.get("id") if account else None) or "default")
        if _kept:
            print(f"  [HARVEST] Resuming an interrupted harvest: {_kept} completed Active IQ calls are replayed from the local resume cache instead of being asked again", flush=True)
        # 1. Read refresh token — from the account override if given, else the
        # legacy top-level aiq_config.json fields (unchanged single-account path).
        if account:
            refresh_token = _clean_token(account.get("refreshToken"))
            if not refresh_token:
                raise Exception(f"setup_required: Account '{account.get('id')}' has no refresh token configured")
        else:
            if not CONFIG_PATH.exists():
                # Auto-create a blank template so the user can fill it in via Settings
                blank = {"refreshToken": "", "watchlistId": "", "tamName": "", "tamEmail": ""}
                CONFIG_PATH.write_text(json.dumps(blank, indent=2), encoding="utf-8")
                print("  [HARVEST] Created blank aiq_config.json template", flush=True)
                raise Exception("setup_required: No Active IQ credentials configured")
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            refresh_token = _clean_token(cfg.get("refreshToken") or cfg.get("refresh_token"))
            if not refresh_token:
                raise Exception("setup_required: No refresh token configured — open Settings & Config to add your Active IQ refresh token")

        print("  [HARVEST] Getting access token...", flush=True)

        # 2. Get access token
        status, raw = _rest("access_token", refresh_token=refresh_token)
        if status != 200:
            _why = raw.decode("utf-8", errors="replace").strip()[:160].replace(refresh_token, "<token>")
            print(f"  [HARVEST] Token exchange rejected: HTTP {status} from {_rest_host()}; token length {len(refresh_token)}; response: {_why or '(empty)'}", flush=True)
            raise Exception(f"Token exchange failed: HTTP {status}")
        token_data = json.loads(raw.decode("utf-8", errors="replace"))
        token = token_data.get("access_token")
        if not token:
            raw_s = raw.decode("utf-8", errors="replace").strip().strip('"')
            token = raw_s if len(raw_s) > 30 else None
        if not token:
            raise Exception("No access token in response")
        global _current_token
        _current_token = token
        _auth_begin(refresh_token, token)
        print("  [HARVEST] Authenticated OK", flush=True)

        # 3. Fetch summary (best-effort — accounts without unfiltered_system_access
        #    privilege will get a GQL error here; we just skip it gracefully since
        #    these counts are only used for logging, not for downstream logic).
        total_sys = total_cl = total_sites = 0
        summary = {}  # initialise here so it's always defined even if summary query is skipped
        try:
            print("  [HARVEST] Fetching summary...", flush=True)
            _phase("Fetching summary...")
            # Use watchlist-scoped summary when watchlists are configured
            # (use only the first ID for the summary count — it's informational only)
            sum_query = _Q("summary_watchlist", watchlist_id=watchlist_ids[0]) if watchlist_ids else _Q("summary")
            sum_status, summary_resp = _gql(token, sum_query)
            if isinstance(summary_resp, dict) and not summary_resp.get("errors") and sum_status in (200, 201):
                summary = (summary_resp.get("data") or {}).get("summary") or {}
                total_sys   = summary.get("system", 0)
                total_cl    = summary.get("cluster", 0)
                total_sites = summary.get("site", 0)
                print(f"  [HARVEST] Fleet: {total_sys} systems, {total_cl} clusters, {total_sites} sites", flush=True)
            else:
                err = (summary_resp.get("errors") or [{}])[0].get("message", "unknown") if isinstance(summary_resp, dict) else "non-dict response"
                print(f"  [HARVEST] Summary skipped (will count from fetched data): {err}", flush=True)
        except Exception as sum_err:
            print(f"  [HARVEST] Summary query failed (non-fatal): {sum_err}", flush=True)

        # 4. Fetch ALL systems with full details (pagination)
        #    Strategy: try the expanded TAM query first; if GraphQL rejects any
        #    field the whole response comes back with 0 systems.  In that case
        #    fall back to the proven minimal query.
        #
        #    IMPORTANT: Do NOT add "... on ESeriesSystem" inline fragments.
        #    The GQL schema does not support the ESeriesSystem type — including
        #    it causes a GRAPHQL_VALIDATION_FAILED error that silently fails the
        #    entire query, causing the harvest to fall through to MINIMAL tier
        #    (which has no capacity/efficiency data). See commit e106562.
        print("  [HARVEST] Fetching systems (full details)...", flush=True)
        _phase("Fetching systems (full details)...")


        # ── ORIGINAL (proven, from git commit b318118) ──
        SYSTEMS_FIELDS_MINIMAL = _frag("SYSTEMS_FIELDS_MINIMAL")

        # ── Extended: original + safe additional fields ──
        SYSTEMS_FIELDS_TAM = _frag("SYSTEMS_FIELDS_TAM")

        # ── Medium: efficiency data without problematic Float fields ──────────
        # The TAM query above fails outside corp with "Float cannot represent
        # non numeric value: null" for utilization percentages.  This query
        # strips the percentage fields and monthlyCapacity but keeps the
        # efficiency ratio/saved block — giving us dataReductionRatio and
        # deDuplicationSavedKiB for accurate donut chart savings.
        SYSTEMS_FIELDS_EFFICIENCY = _frag("SYSTEMS_FIELDS_EFFICIENCY")

        # E-Series (SANtricity) and StorageGRID capacity are fetched with one tiny query and merged
        # by serial: adding it to the TAM/Efficiency field sets pushed them over Active
        # IQ's "Maximum height (field count)" limit and forced whole watchlists down a tier.
        # Platform extras (confirmed live, populated on real ONTAP / E-Series / StorageGRID systems):
        # power & heat (energyConsumptionMetrics), hardware expansion limits, drive inventory with
        # firmware currency and end-of-support, ONTAP upgrade history, E-Series NVSRAM, per-site grid
        # capacity. energyConsumptionMetrics/hardwareCapabilities live on each concrete type, not on the
        # System interface, so the common block is repeated per type.
        ESERIES_CAP_FIELDS = _frag("ESERIES_CAP_FIELDS")

        ONTAP_EXTRA2_FIELDS = _frag("ONTAP_EXTRA2_FIELDS")
        ONTAP_DRIVE_DETAIL_FIELDS = _frag("ONTAP_DRIVE_DETAIL_FIELDS")      # per drive: mode (spare, data, partner...), power-on hours, firmware, model, second path: read apart from the shelf list (field-count limit)
        ONTAP_SHELF_DETAIL_FIELDS = _frag("ONTAP_SHELF_DETAIL_FIELDS")
        ONTAP_LIF_FAILOVER_FIELDS = _frag("ONTAP_LIF_FAILOVER_FIELDS")
        ONTAP_PERF_HISTORY_FIELDS = _frag("ONTAP_PERF_HISTORY_FIELDS")
        SITE_CARBON_FIELDS = _frag("SITE_CARBON_FIELDS")
        ONTAP_SPFW_FIELDS = _frag("ONTAP_SPFW_FIELDS")      # the firmware revision of the service processor / BMC adapters, read apart from the adapter inventory (field-count limit)

        # LUN and NAS volume inventory summary — requested by the user for SAN/NAS
        # capacity reporting and best-practice alignment. Confirmed live via schema
        # introspection: igroups, initiator groups and multipathing do NOT exist
        # anywhere in Active IQ's GraphQL schema, so this covers capacity/provisioning
        # only, not LUN-to-host mapping. Volume.capacity.sizeKB/availableKB are treated
        # as KiB (1024-based, matching every other *KiB field in this schema) though
        # NetApp's own field naming has already proven unreliable once (LUN's
        # usableKiB turned out to be bytes, confirmed by cross-checking against a
        # known-good cluster usable capacity) -- there was no equivalent cross-check
        # available for volumes, so this is a best-effort convention match, not a
        # confirmed fact the way the LUN bytes-vs-KiB finding was.
        # pageSize: 50 per system -- bounds a single system's cost but under-counts
        # (and under-sums capacity for) any system with more than 50 LUNs or volumes;
        # totalCount is still exact, so the summary flags when it fetched a partial set.
        # snapshotCount / snapshotReserveUsedPercentage confirmed live on Volume (not
        # in the earlier LUN/volume capacity introspection pass -- found on a second,
        # fuller field dump). There is NO per-snapshot object anywhere in the schema
        # (no name, creation date, or lock state per snapshot) -- only these two
        # volume-level aggregates, so age-based "stale snapshot" detection is not
        # possible from this API, only reserve-overflow/footprint signals.
        # snapshotReserveUsedPercentage can exceed 100 -- confirmed live (299% on a
        # real volume) -- meaning snapshots have overflowed the reserved space and are
        # now consuming active/user data capacity, a real and urgent condition.
        LUN_VOLUME_FIELDS = _frag("LUN_VOLUME_FIELDS")
        LUN_VOLUME_FIELDS_WL = _frag("LUN_VOLUME_FIELDS_WL")
        LUN_VOLUME_FIELDS_WL2 = _frag("LUN_VOLUME_FIELDS_WL2")    # the workload fields plus each volume's efficiency features and each aggregate's object-store provider

        # Shelf module firmware currency (currentVersion/recommendedVersion) lives on a
        # field the main TAM/Efficiency systems query never requested (shelves { } has no
        # firmware field at all -- confirmed via live GraphQL schema introspection: Shelf,
        # ShelfModuleHardwareModel and Bays all lack one). The field that DOES carry it,
        # shelvesSummary { firmware { currentVersion recommendedVersion } }, was tried
        # inline in the main query first and broke it ("Maximum height (field count) limit
        # exceeded"), degrading the whole harvest to Minimal tier and losing systemFirmware/
        # motherboardFirmware/DQP/shelves for every system. Fetched as its own small pass
        # instead, the same way E-Series/StorageGRID capacity above is.
        SHELVES_SUMMARY_FIELDS = _frag("SHELVES_SUMMARY_FIELDS")
        SHELF_DATES_FIELDS = _frag("SHELF_DATES_FIELDS")
        REPLACEMENT_FIELDS = _frag("REPLACEMENT_FIELDS")
        MONTHLY_STATS_FIELDS = _frag("MONTHLY_STATS_FIELDS")
        SG_HEALTH_FIELDS = _frag("SG_HEALTH_FIELDS")
        DR_PARTNER_FIELDS = _frag("DR_PARTNER_FIELDS")

        # ── Early watchlist auto-discovery ──────────────────────────────────────
        # Fetch watchlists from REST *before* the systems query so we can use them
        # as a fallback scope when configured watchlists are stale or the account
        # lacks unfiltered_system_access.
        # Always runs — even when watchlist_ids is configured (they may be stale).
        #
        # The real, documented endpoint (confirmed live via NetApp's internal API
        # catalog, aiq.netapp.com/catalog/.../watchlist-v2) is GET /v2/watchlist/list,
        # authenticated with a header literally named `authorizationToken` (the raw
        # access token, NO "Bearer " prefix) -- not the standard `Authorization:
        # Bearer <token>` every other REST/GraphQL call in this file uses. That
        # mismatch is why every previously-tried path/header combination here
        # returned 404 ("Unsupported endpoint") or 401 -- the 401s (on paths that DO
        # exist, e.g. /v2/watchlist/action) were this exact auth-header problem, not
        # a wrong path. Response shape is nested at results.watchlist[], with
        # snake_case fields (watchlist_id/watchlist_name), not the camelCase guessed
        # here before.
        _early_watchlists = []  # list of watchlist id strings
        _harvest_notes = []     # problems this harvest ran into; saved as warnings so a partial result is never silent
        _paging_failures = []   # systems pages that kept failing after retries: the systems list ended early
        _scope_serials = {}     # watchlist -> serial numbers the systems query returned for it (what the LUN and volume list must also cover)
        _lv_unfetched = set()   # systems that have no row in the LUN and volume list (the list did not come back for them)
        _risk_err, _case_err = {}, {}   # watchlist -> True when the last risk-instance / case query for it failed
        # One failed call here used to be logged and forgotten, and a watchlist-scoped account then fetched its customers with the wrong scope
        # (fewer customers, no error). Try three times before giving up, and record it if it never worked.
        _wl_problem = ''
        for _wl_try in range(3):
            try:
                wl_st, wl_raw = _rest("watchlist_list", token=token)
                if wl_st == 200:
                    wl_data = json.loads(wl_raw.decode("utf-8", errors="replace"))
                    wl_list = ((wl_data.get("results") or {}).get("watchlist")) or []
                    for wl in wl_list:
                        if isinstance(wl, dict):
                            wid = wl.get("watchlist_id") or ""
                            if wid:
                                _early_watchlists.append(wid)
                    if _early_watchlists:
                        print(f"  [HARVEST] Auto-discovered {len(_early_watchlists)} watchlist(s) via REST (GET /v2/watchlist/list)", flush=True)
                    _wl_problem = ''
                    break
                _wl_problem = f"HTTP {wl_st}"
                print(f"  [HARVEST] Watchlist REST pre-discovery: GET /v2/watchlist/list returned HTTP {wl_st} (attempt {_wl_try + 1} of 3)", flush=True)
            except Exception as _wl_disc_err:
                _wl_problem = str(_wl_disc_err)[:120]
                print(f"  [HARVEST] Watchlist REST pre-discovery failed (attempt {_wl_try + 1} of 3): {_wl_disc_err}", flush=True)
            if _wl_try < 2:
                time.sleep(2 + 3 * _wl_try)
        if _wl_problem:
            _harvest_notes.append(f"watchlist lookup failed after 3 attempts ({_wl_problem}); customers and sites may be incomplete")

        # 2. Fallback: try GraphQL watchlists query
        # NOTE: verified via live schema introspection (2026-08-10) that "watchlists"
        # does not exist as a Query field in the current GraphQL schema — this call
        # always returns a GRAPHQL_VALIDATION_FAILED error and falls through to the
        # except block below. Left in place (harmless, caught) in case NetApp adds
        # this field in a future API version; REST discovery above is the only
        # channel that has ever actually worked.
        if not _early_watchlists:
            try:
                _, wl_gql_resp = _gql(token, _Q("watchlists"))
                wl_gql_list = ((wl_gql_resp.get("data") or {}).get("watchlists") or []) if isinstance(wl_gql_resp, dict) else []
                for wl in wl_gql_list:
                    if isinstance(wl, dict):
                        wid = wl.get("id", "")
                        if wid:
                            _early_watchlists.append(wid)
                if _early_watchlists:
                    print(f"  [HARVEST] Auto-discovered {len(_early_watchlists)} watchlist(s) via GraphQL", flush=True)
                else:
                    print("  [HARVEST] No watchlists found via REST or GraphQL — account may need a watchlist configured", flush=True)
            except Exception as _wl_gql_err:
                print(f"  [HARVEST] Watchlist GQL pre-discovery skipped: {_wl_gql_err}", flush=True)

        _PRIVILEGE_PHRASES = ("unfiltered_system_access", "mandatory argument", "privilege")

        def _fetch_systems_for_scope(fields, scope_wl_id=None, product_types=None, states=None):
            """Fetch all systems pages for a given fields set and optional watchlist scope."""
            systems = []
            cursor = None
            page = 0
            privilege_blocked = False
            while True:
                page += 1
                query_text = _Q("systems_page", after=_A("after", cursor), scope=_A("scope", scope_wl_id) + _A("product_types", product_types) + _A("system_states", states), fields=fields)
                if page == 1:
                    scope_label = scope_wl_id or "unfiltered"
                    print(f"  [HARVEST] Systems query (scope={scope_label}) attempt...", flush=True)
                _st, sys_resp, _page_failed = _gql_page(token, query_text)
                if _page_failed and page > 1:
                    # a later page that keeps failing used to end the list quietly and the partial fleet was saved as if complete
                    _paging_failures.append(f"{scope_wl_id or 'unfiltered'} page {page}: HTTP {_st}")
                    print(f"  [HARVEST] Systems page {page} kept failing (HTTP {_st}); the list ends here with {len(systems)} systems", flush=True)
                    break
                # Guard: _gql may return None on network failure
                if not isinstance(sys_resp, dict):
                    print(f"  [HARVEST] Systems GQL: non-dict response (network error?), stopping pagination", flush=True)
                    break
                # Detect privilege block or watchlist-not-found errors
                if sys_resp.get("errors"):
                    err_msg = sys_resp["errors"][0].get("message", "")
                    if any(p in err_msg.lower() for p in _PRIVILEGE_PHRASES):
                        print(f"  [HARVEST] Privilege block detected: {err_msg[:120]}", flush=True)
                        privilege_blocked = True
                        break
                    elif "does not exist" in err_msg.lower() or "not found" in err_msg.lower():
                        print(f"  [HARVEST] Watchlist not found (stale ID?): {err_msg[:200]}", flush=True)
                        break
                    elif page == 1:
                        # Active IQ returns HTTP 200 with BOTH data and an errors
                        # array when a few systems have a null/NaN numeric field
                        # ("Float cannot represent non numeric value") or a
                        # sub-resolver times out: the affected field/object is
                        # nulled for that system only, the rest is intact.
                        # Treating any error as fatal discarded ~100 valid
                        # systems and dropped the whole fleet to a thinner
                        # tier, losing monthlyCapacity + utilization % for
                        # every system over one or two bad ones. Only give up
                        # when no systems came back at all.
                        _n_err = len(sys_resp["errors"])
                        _got = ((sys_resp.get("data") or {}).get("systems") or {}).get("systems")
                        if not _got:
                            print(f"  [HARVEST] GraphQL errors: {err_msg[:200]}", flush=True)
                            break
                        print(f"  [HARVEST] Partial GraphQL errors ({_n_err}, e.g. \"{err_msg[:80]}\") "
                              f"-- keeping the {len(_got)} systems returned; affected fields are null "
                              f"for those systems only", flush=True)
                sys_data = (sys_resp.get("data") or {}).get("systems") or {}
                if not isinstance(sys_data, dict):
                    break
                page_systems = sys_data.get("systems") or []
                systems.extend(page_systems)
                new_cursor = sys_data.get("cursor")
                print(f"  [HARVEST] Page {page}: {len(page_systems)} systems (total so far: {len(systems)})", flush=True)
                if not page_systems or not new_cursor or new_cursor == cursor:
                    break
                cursor = new_cursor
            return systems, privilege_blocked

        # Try expanded first, fall back to efficiency-only, then minimal.
        # IMPORTANT: this fallback is applied PER WATCHLIST, not just once for
        # the whole account. A single watchlist can fail a richer tier (e.g.
        # Active IQ's "Float cannot represent non numeric value: null" when
        # one system in that specific watchlist has a null numeric field the
        # TAM-tier query expects) while sibling watchlists in the same account
        # succeed fine at that tier. The old code treated a tier as "succeeded"
        # once the ACCOUNT-WIDE total across all watchlists was non-zero, so a
        # failing watchlist's systems were silently dropped forever -- the
        # other watchlists' non-zero total masked it, and there was no retry
        # at a smaller field set for just that one watchlist. Confirmed live:
        # a real account's 4th watchlist returned 0 systems this way every
        # harvest while the other 3 succeeded, with only a log line to show
        # for it -- the watchlist's own membership list (shown in the sidebar)
        # was correct the whole time, but none of its systems ever made it
        # into the harvested fleet.
        all_systems = []
        used_tam_query = False
        _QUERY_NAMES = ["TAM (full)", "Efficiency (medium)", "Minimal (bare)"]
        _tiers = [SYSTEMS_FIELDS_TAM, SYSTEMS_FIELDS_EFFICIENCY, SYSTEMS_FIELDS_MINIMAL]

        if watchlist_ids:
            print(f"  [HARVEST] Fetching systems across {len(watchlist_ids)} configured watchlist(s)...", flush=True)
            _phase(f"Fetching systems across {len(watchlist_ids)} configured watchlist(s)...")

            def _fetch_one_watchlist_systems(wl_id_cfg):
                """One watchlist's tiered systems fetch -- every watchlist is independent of every other (no shared
                state, no give-up-after-N-empty heuristic here unlike _fetch_rows_all_scopes below), so this is safe
                to run concurrently. Returns (wl_id_cfg, wl_systems, wl_blocked, attempt_used)."""
                wl_systems, wl_blocked, attempt_used = [], False, None
                for attempt, fields in enumerate(_tiers):
                    wl_systems, wl_blocked = _fetch_systems_for_scope(fields, wl_id_cfg)
                    if wl_systems:
                        attempt_used = attempt
                        break  # this watchlist succeeded at this tier -- stop retrying it
                    if wl_blocked:
                        # A privilege block isn't fixed by asking for fewer fields --
                        # no point retrying this watchlist at a smaller tier.
                        break
                    if attempt < len(_tiers) - 1:
                        print(f"  [HARVEST] Watchlist {wl_id_cfg} returned 0 systems at "
                              f"{_QUERY_NAMES[attempt]} tier -- retrying that watchlist at "
                              f"{_QUERY_NAMES[attempt + 1]} tier...", flush=True)
                return wl_id_cfg, wl_systems, wl_blocked, attempt_used

            seen_serials = set()
            _min_attempt_used = None
            # ThreadPoolExecutor.map returns results in the SAME order as the input iterable
            # regardless of which call finishes first (it blocks on each in turn as needed) --
            # this preserves the old sequential loop's "first watchlist in the list wins a
            # duplicate serial" merge semantics exactly, while every watchlist's Active IQ
            # calls actually run concurrently (throttled only by the shared _AIQ_BUDGET, the
            # same gate the existing aggregates/health-score/cust-recs thread pools already
            # rely on -- see server.py's _AiqBudget). Large accounts with many watchlists
            # (e.g. NetApp's own) see the biggest wall-clock win here.
            _wl_workers = max(1, min(10, len(watchlist_ids)))
            with ThreadPoolExecutor(max_workers=_wl_workers, thread_name_prefix='wl-systems') as _wl_pool:
                for wl_id_cfg, wl_systems, wl_blocked, attempt_used in _wl_pool.map(_fetch_one_watchlist_systems, watchlist_ids):
                    if attempt_used is not None and (_min_attempt_used is None or attempt_used < _min_attempt_used):
                        _min_attempt_used = attempt_used
                    _scope_serials[wl_id_cfg] = {x.get("serialNumber") for x in wl_systems if x.get("serialNumber")}
                    for s in wl_systems:
                        sn = s.get("serialNumber", "")
                        if sn not in seen_serials:
                            seen_serials.add(sn)
                            all_systems.append(s)
                    if wl_blocked:
                        print(f"  [HARVEST] Privilege block on watchlist {wl_id_cfg} (skipping)", flush=True)
                    elif not wl_systems:
                        print(f"  [HARVEST] Watchlist {wl_id_cfg} returned 0 systems at every tier", flush=True)
            blocked = len(all_systems) == 0
            used_tam_query = _min_attempt_used is not None and _min_attempt_used <= 1
        else:
            for attempt, fields in enumerate(_tiers):
                fetched, blocked = _fetch_systems_for_scope(fields, None)
                if fetched:
                    all_systems = list(fetched)
                    used_tam_query = attempt <= 1
                    print(f"  [HARVEST] {_QUERY_NAMES[attempt]} query succeeded: {len(all_systems)} systems", flush=True)
                    break
                print(f"  [HARVEST] WARNING: {_QUERY_NAMES[attempt]} query returned 0 systems — trying next tier...", flush=True)

        # If blocked by privilege OR returned 0 systems (outside corp network the API
        # returns success+empty instead of a privilege error), retry with auto-discovered watchlists.
        # Also retry if configured watchlist_ids produced 0 (they may be stale/invalid).
        if watchlist_ids and _early_watchlists:   # an account limited to chosen watchlists keeps its scope, but a watchlist added in Active IQ is reported
                _unlisted = [w for w in _early_watchlists if w not in set(watchlist_ids)]
                if _unlisted:
                    _harvest_notes.append(f"{len(_unlisted)} watchlist(s) exist in Active IQ that this account's configured watchlist list does not include; their systems are not harvested (clear the watchlist field in Settings to include everything)")
        if (blocked or len(all_systems) == 0) and _early_watchlists:
            already_tried = set(watchlist_ids or [])
            new_wls = [w for w in _early_watchlists if w not in already_tried]
            if new_wls:
                print(f"  [HARVEST] Retrying with {len(new_wls)} auto-scoped watchlist(s) (reason: {'privilege block' if blocked else '0 systems from unfiltered/configured query'})...", flush=True)

                def _fetch_one_auto_watchlist_systems(wl_id_auto):
                    wl_systems, _ = _fetch_systems_for_scope(SYSTEMS_FIELDS_TAM, wl_id_auto)
                    if not wl_systems:
                        wl_systems, _ = _fetch_systems_for_scope(SYSTEMS_FIELDS_EFFICIENCY, wl_id_auto)
                    if not wl_systems:
                        wl_systems, _ = _fetch_systems_for_scope(SYSTEMS_FIELDS_MINIMAL, wl_id_auto)
                    return wl_id_auto, wl_systems

                # This is the retry path accounts WITHOUT a configured watchlistId actually take (e.g.
                # the NetApp account itself, verified live: 50 auto-discovered watchlists, all hit here)
                # -- it used to be the single biggest sequential stretch of a large account's harvest.
                # Same ordered-parallel pattern as the configured-watchlist loop above: .map() preserves
                # new_wls order for the merge regardless of completion order, throttled only by _AIQ_BUDGET.
                seen_serials = {s.get('serialNumber', '') for s in all_systems}
                _auto_wl_workers = max(1, min(10, len(new_wls)))
                with ThreadPoolExecutor(max_workers=_auto_wl_workers, thread_name_prefix='wl-auto-systems') as _auto_pool:
                    for wl_id_auto, wl_systems in _auto_pool.map(_fetch_one_auto_watchlist_systems, new_wls):
                        _scope_serials[wl_id_auto] = {x.get("serialNumber") for x in wl_systems if x.get("serialNumber")}
                        for s in wl_systems:
                            sn = s.get("serialNumber", "")
                            if sn not in seen_serials:
                                seen_serials.add(sn)
                                all_systems.append(s)
                print(f"  [HARVEST] Combined from watchlists: {len(all_systems)} unique systems", flush=True)

        # Final fallback: try unfiltered query (no watchlist scope) when all
        # configured + auto-discovered watchlists returned 0 systems.
        if len(all_systems) == 0 and watchlist_ids:
            print("  [HARVEST] All watchlists returned 0 — trying unfiltered query...", flush=True)
            for attempt, fields in enumerate(_tiers):
                unfiltered, _uf_blocked = _fetch_systems_for_scope(fields, None)
                if unfiltered and not _uf_blocked:
                    all_systems = list(unfiltered)
                    used_tam_query = attempt <= 1
                    print(f"  [HARVEST] Unfiltered {_QUERY_NAMES[attempt]} query succeeded: {len(all_systems)} systems", flush=True)
                    break

        def _fetch_rows_all_scopes(fields, product_types=None, give_up_after=None, states=None):
            """Rows for `fields` across every scope that works for this account. Configured watchlists first; if none are
            configured, try unfiltered, and on a privilege block (or zero rows) fall back to the auto-discovered watchlists --
            the same fallback the main systems query uses. Without this the extras merges silently returned nothing for
            accounts lacking unfiltered_system_access (restricted accounts), so their StorageGRID topology, power, drives
            etc. were never harvested."""
            rows, seen = [], set()
            def _take(batch):
                for r in batch:
                    k = r.get("serialNumber")
                    if k in seen:
                        continue
                    seen.add(k)
                    rows.append(r)
            if watchlist_ids:
                _empty = 0
                for wl in list(watchlist_ids):
                    _got = _fetch_systems_for_scope(fields, wl, product_types, states)[0]
                    _take(_got)
                    _empty = 0 if _got else _empty + 1
                    if give_up_after and not rows and _empty >= give_up_after:   # an optional pass that fails everywhere (Active IQ error on a field) is dropped, not repeated for every watchlist
                        print(f"  [HARVEST] Optional field set returned nothing for {_empty} watchlists in a row -- skipped for this harvest", flush=True)
                        break
                return rows
            batch, blocked = _fetch_systems_for_scope(fields, None, product_types, states)
            _take(batch)
            if (blocked or not batch) and _early_watchlists:
                # This fallback (an account with no configured watchlistId and no
                # unfiltered_system_access -- confirmed live as the NetApp account's own
                # path, 50 auto-discovered watchlists) has no give_up_after/cross-iteration
                # state at all -- give_up_after is only consulted in the `if watchlist_ids:`
                # branch above -- so every watchlist here is safe to fetch concurrently.
                # This was, live, the single largest sequential cost in a large restricted
                # account's harvest: this one extras pass alone repeats for every one of the
                # ~20 _fetch_rows_all_scopes call sites below (E-Series capacity, ONTAP
                # extras, drive/shelf detail, etc.), each a full sequential sweep of every
                # watchlist. _take() is called only after pool.map has returned every
                # watchlist's rows (in list order), so the single `seen` set it mutates is
                # never touched by more than one thread at a time.
                _wl_workers = max(1, min(10, len(_early_watchlists)))
                with ThreadPoolExecutor(max_workers=_wl_workers, thread_name_prefix='wl-extras') as _extras_pool:
                    for _rows in _extras_pool.map(lambda wl: _fetch_systems_for_scope(fields, wl, product_types, states)[0], _early_watchlists):
                        _take(_rows)
            return rows

        # ── Retired systems (decommissioned, inactive, obsolete): kept as history only. They are NOT in `systems`, so no count, total or document counts them. ──
        retired_systems = []
        try:
            _active_serials = {x.get("serialNumber") for x in all_systems if x.get("serialNumber")}
            _acct_rt = (account.get("id") if account else None) or "default"
            _rt_rows = [r for r in _fetch_rows_all_scopes(_frag("RETIRED_SYSTEMS_FIELDS"), states="DECOMMISSIONED, INACTIVE, OBSOLETE") if r.get("serialNumber") not in _active_serials]
            for _r in _rt_rows:
                _r["accountId"] = _acct_rt
            import derived_reference as _dr_rt
            retired_systems = _dr_rt.write_retired_systems(str(SCRIPT_DIR / "data"), _rt_rows, _acct_rt)
            print(f"  [HARVEST] Retired systems (history only): {len(_rt_rows)} reported now, {len(retired_systems)} kept in the history", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: retired systems not read ({str(_e)[:120]}); the history keeps what it had", flush=True)
            try:
                import derived_reference as _dr_rt2
                retired_systems = _dr_rt2.read_retired_systems(str(SCRIPT_DIR / "data"))
            except Exception:
                retired_systems = []

        # ── Other Active IQ records ──
        # `systems` defaults to productTypes [FILER, SWApp]; Active IQ also tracks NON_FILER, SWITCH, UNKNOWN and AIDE_DCN records
        # (found live: 39 more on one account -- 37 SnapMirror-licence "OTHERS" entries and 2 Brocade storage switches). They are not
        # storage controllers, so they are kept in their own list (otherProductSystems) rather than mixed into the controller fleet.
        other_product_systems = []
        try:
            _OTHER_FIELDS = _frag("OTHER_PRODUCT_FIELDS")
            for _orow in _fetch_rows_all_scopes(_OTHER_FIELDS, "NON_FILER, UNKNOWN, SWITCH, AIDE_DCN"):
                _orow["accountId"] = (account.get("id") if account else None) or "default"
                other_product_systems.append(_orow)
            print(f"  [HARVEST] Other Active IQ records (non-controller product types): {len(other_product_systems)}", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: other product types fetch failed: {_e}", flush=True)

        # ── E-Series capacity merge (see ESERIES_CAP_FIELDS) ──
        try:
            _ecap_by_serial = {}
            _gcap_by_serial = {}
            _gtopo_by_serial = {}
            _pextra_by_serial = {}
            for _ecap_scope in [None]:
                _ecap_rows = _fetch_rows_all_scopes(ESERIES_CAP_FIELDS)
                for _r in _ecap_rows:
                    if _r.get("eCapacity"):
                        _ecap_by_serial[_r.get("serialNumber")] = _r["eCapacity"]
                    _pe = _build_platform_extras(_r)
                    if _pe:
                        _pextra_by_serial[_r.get("serialNumber")] = _pe
                    if _r.get("gridId") or _r.get("gridSites") or _r.get("tenants") or _r.get("ILMDetails"):
                        # StorageGRID topology / tenants / buckets / ILM (confirmed live:
                        # StorageGrid.gridSites, .tenants, .ILMDetails). Carried by the grid's
                        # own system object (admin-node serial), same as capacity.
                        _ilm_rules = []
                        for _ild in (_r.get("ILMDetails") or []):
                            _ilm_rules.extend((_ild or {}).get("rules") or [])
                        _gtopo_by_serial[_r.get("serialNumber")] = {
                            "gridId": _r.get("gridId"), "gridName": _r.get("gridName"),
                            "primaryAdminNodeName": _r.get("primaryAdminNodeName"),
                            "primaryAdminNodeSiteName": _r.get("primaryAdminNodeSiteName"),
                            "licenseType": _r.get("licenseType"), "licenseCapacity": _r.get("licenseCapacity"),
                            "softwareSupportTermEndDate": _r.get("softwareSupportTermEndDate"),
                            "installedNodeCount": _r.get("installedNodeCount"),
                            "sites": _r.get("gridSites") or [],
                            "tenants": _r.get("tenants") or [],
                            "ilmRules": _ilm_rules,
                        }
                    if _r.get("gridCapacity"):
                        _gcap_by_serial[_r.get("serialNumber")] = {
                            "gridId": _r.get("gridId"), "gridName": _r.get("gridName"),
                            "installedNodeCount": _r.get("installedNodeCount"),
                            "licenseCapacity": _r.get("licenseCapacity"),
                            **_r["gridCapacity"],
                        }
            _ecap_hits = _gcap_hits = 0
            for _s in all_systems:
                _ec = _ecap_by_serial.get(_s.get("serialNumber"))
                if _ec:
                    _s["eCapacity"] = _ec
                    _ecap_hits += 1
                _px = _pextra_by_serial.get(_s.get("serialNumber"))
                if _px:
                    _s["pExtras"] = _px
                _gt = _gtopo_by_serial.get(_s.get("serialNumber"))
                if _gt:
                    _s["gTopology"] = _gt
                _gc = _gcap_by_serial.get(_s.get("serialNumber"))
                if _gc:
                    _s["gCapacity"] = _gc
                    _gcap_hits += 1
            print(f"  [HARVEST] E-Series capacity merged for {_ecap_hits} systems, StorageGRID grid capacity for {_gcap_hits}", flush=True)
            # Second, ONTAP-only pass (kept separate: combined with the first it exceeds Active IQ's
            # field-count limit -- confirmed live): adapter/FC inventory, Cloud Insights, talking points.
            try:
                for _ecap_scope in [None]:
                    _o2_rows = _fetch_rows_all_scopes(ONTAP_EXTRA2_FIELDS)
                    for _r in _o2_rows:
                        _o2 = _build_ontap_extras2(_r)
                        if _o2:
                            _pextra_by_serial.setdefault(_r.get("serialNumber"), {}).update(_o2)
                try:                                    # installed SP / BMC firmware as the system reports it (used where Active IQ gives no system firmware figure)
                    _spn, _spx = 0, []
                    for _r in _fetch_rows_all_scopes(ONTAP_SPFW_FIELDS, give_up_after=3):
                        _sp = _sp_adapter_firmware(_r)
                        if _sp:
                            _pextra_by_serial.setdefault(_r.get("serialNumber"), {})["spFirmware"] = _sp
                            _spn += 1
                            if len(_spx) < 3:
                                _spx.append(f"{_sp['type']} {_sp['version']}")
                    print(f"  [HARVEST] Service processor / BMC firmware read from the adapters of {_spn} ONTAP system(s)" + (f" (for example {', '.join(_spx)})" if _spx else ""), flush=True)
                except Exception as _e3:
                    print(f"  [HARVEST] Service processor / BMC adapter firmware not read: {_e3}", flush=True)
                try:                                    # per-drive detail of every ONTAP system: kept as a compact summary per system (see _drive_detail_summary)
                    _ddn, _dd_by = 0, {}
                    for _r in _fetch_rows_all_scopes(ONTAP_DRIVE_DETAIL_FIELDS, give_up_after=3):
                        _dd = _drive_detail_summary(_r.get("shelves"))
                        if _dd:
                            _dd_by[_r.get("serialNumber")] = _dd
                            _ddn += 1
                    for _s in all_systems:
                        if _s.get("serialNumber") in _dd_by:
                            _s["driveDetail"] = _dd_by[_s["serialNumber"]]
                    print(f"  [HARVEST] Drive detail (power-on hours, roles, firmware) read for {_ddn} ONTAP system(s)", flush=True)
                except Exception as _e4:
                    print(f"  [HARVEST] Drive detail not read: {_e4}", flush=True)
                # more per-system detail, each in its own small query so one refusal never costs the rest: shelf module type, LIF failover settings, the performance-tier capacity history, the site's carbon factor
                for _key, _flds, _reduce, _label in (("shelfDetail", ONTAP_SHELF_DETAIL_FIELDS, _shelf_detail, "Shelf module type and identifiers"),
                                                     ("lifFailover", ONTAP_LIF_FAILOVER_FIELDS, _lif_failover_summary, "LIF failover settings"),
                                                     ("perfTierHistory", ONTAP_PERF_HISTORY_FIELDS, _perf_history, "Performance-tier capacity history"),
                                                     ("siteCarbon", SITE_CARBON_FIELDS, _site_carbon, "Site carbon factor")):
                    try:
                        _by, _n, _rows_n, _site_n = {}, 0, 0, 0
                        for _r in _fetch_rows_all_scopes(_flds, give_up_after=3):
                            _rows_n += 1
                            if isinstance(_r.get("site"), dict):
                                _site_n += 1
                            _v = _reduce(_r)
                            if _v:
                                _by[_r.get("serialNumber")] = _v
                                _n += 1
                        for _s in all_systems:
                            if _s.get("serialNumber") in _by:
                                _s[_key] = _by[_s["serialNumber"]]
                        print(f"  [HARVEST] {_label} read for {_n} ONTAP system(s)" + (f" (Active IQ answered {_rows_n} records, {_site_n} with a site object, none with the values)" if _rows_n and not _n and _key == "siteCarbon" else ""), flush=True)
                    except Exception as _e5:
                        print(f"  [HARVEST] {_label} not read: {_e5}", flush=True)
                # The site's carbon factor: where the pass above returned nothing, use what the raw capture last stored for the system's site (the capture asks for the whole site object).
                try:
                    _missing = {_s.get("serialNumber") for _s in all_systems if not _s.get("siteCarbon") and _s.get("serialNumber")}
                    if _missing:
                        import zlib
                        _cdb = _init_db(); _cn = 0
                        try:
                            for _ser, _z in _cdb.execute("SELECT serial_number, data_z FROM aiq_raw WHERE field='site' AND is_latest=1"):
                                if _ser in _missing:
                                    _sc = _site_carbon({"site": json.loads(zlib.decompress(_z).decode("utf-8"))})
                                    if _sc:
                                        _missing.discard(_ser)
                                        for _s in all_systems:
                                            if _s.get("serialNumber") == _ser and not _s.get("siteCarbon"):
                                                _s["siteCarbon"] = _sc; _cn += 1
                        finally:
                            _cdb.close()
                        if _cn:
                            print(f"  [HARVEST] Site carbon factor taken from the raw capture for {_cn} system(s)", flush=True)
                except Exception as _e6:
                    print(f"  [HARVEST] Site carbon factor from the raw capture not read: {_e6}", flush=True)
                for _s in all_systems:
                    _px2 = _pextra_by_serial.get(_s.get("serialNumber"))
                    if _px2:
                        _s["pExtras"] = _px2
            except Exception as _e2:
                print(f"  [HARVEST] WARNING: ONTAP adapter/Cloud Insights fetch failed: {_e2}", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: E-Series capacity fetch failed: {_e}", flush=True)

        # ── Replacement fields (retentionSpecialist/solutionEngineerSpecialist replace the deprecated csm; eventDate replaces daysToEvent) ──
        # A separate small pass: adding them to the main field lists exceeds Active IQ's field-count limit. Systems where it returns nothing
        # keep the deprecated csm / daysToEvent already fetched by the main query.
        try:
            _repl_n = 0
            _repl_by_serial = {}
            for _r in _fetch_rows_all_scopes(REPLACEMENT_FIELDS):
                _repl_by_serial[_r.get("serialNumber")] = _r
            for _s in all_systems:
                _rr = _repl_by_serial.get(_s.get("serialNumber"))
                if not _rr:
                    continue
                for _k in ("retentionSpecialist", "solutionEngineerSpecialist"):
                    if _rr.get(_k):
                        _s[_k] = _rr[_k]
                _dates = {}
                for _ev in (_rr.get("lifecycleEvents") or []):
                    _dates.setdefault(_ev.get("typeCode"), []).append(_ev.get("eventDate"))
                for _ev in (_s.get("lifecycleEvents") or []):
                    _lst = _dates.get(_ev.get("typeCode"))
                    if _lst:
                        _ev["eventDate"] = _lst.pop(0)
                _repl_n += 1
            print(f"  [HARVEST] Replacement contact-role / eventDate fields merged for {_repl_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: replacement-fields fetch failed (the deprecated fields are used): {_e}", flush=True)

        # ── Real DR partner (MetroCluster) and HA partner node -- confirmed unused fields (drPartner, partner) found by a live
        # schema-gap check on 2026-11-09. Lets the DR-partner cluster be the real node Active IQ names instead of a name-based guess.
        # A separate small pass: the field-count limit forces every optional extra onto its own query, same as the passes above.
        try:
            _drp_n = 0
            _drp_by_serial = {}
            for _r in _fetch_rows_all_scopes(DR_PARTNER_FIELDS):
                _drp_by_serial[_r.get("serialNumber")] = _r
            for _s in all_systems:
                _rr = _drp_by_serial.get(_s.get("serialNumber"))
                if not _rr:
                    continue
                if _rr.get("partner"):
                    _s["haPartner"] = _rr["partner"]
                # Active IQ's drPartner is the HA partner: checked on the live data, it is the same node as `partner` for every one of the 999 systems that report it (92 MetroCluster, 907 not),
                # and for a MetroCluster node it sits in the node's own cluster. It is kept only when it names a different node; the real DR cluster is `drCluster` (mcDrClusterName).
                if _rr.get("drPartner") and (_rr["drPartner"].get("serialNumber") != (_rr.get("partner") or {}).get("serialNumber")):
                    _s["drPartner"] = _rr["drPartner"]
                if _rr.get("derivedMetroClusterConfigType"):
                    _s["mcConfigType"] = _rr["derivedMetroClusterConfigType"]
                _drp_n += 1
            print(f"  [HARVEST] Real DR/HA partner fields merged for {_drp_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: DR/HA partner fields fetch failed (name-based inference is used instead): {_e}", flush=True)

        # ── Cabling: controller ports, shelf module ports and the controller path of every drive (Action Planner > Cabling) ──
        # A separate pass: it does not fit the main lists (field-count limit). A failure leaves the cabling section empty; nothing else depends on it.
        try:
            _cab_n = 0
            _cab_by_serial = {}
            for _r in _fetch_rows_all_scopes(_frag("CABLING_FIELDS"), give_up_after=2):
                _cb = _build_cabling(_r)
                if _cb:
                    _cab_by_serial[_r.get("serialNumber")] = _cb
            for _s in all_systems:
                _cb = _cab_by_serial.get(_s.get("serialNumber"))
                if _cb:
                    _s["cabling"] = _cb
                    _cab_n += 1
            print(f"  [HARVEST] Cabling (controller ports, shelf module ports, drive paths) merged for {_cab_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: cabling fields fetch failed (the Cabling section is empty): {_e}", flush=True)

        # ── Capacity split (NAS / SAN / snapshots) and Active IQ's energy forecast ──
        # A separate small pass: the fields do not fit in the main lists (field-count limit).
        try:
            _ce_n = 0
            _ce_by_serial = {}
            for _r in _fetch_rows_all_scopes(_frag("CAPACITY_ENERGY_FIELDS")):
                _ce_by_serial[_r.get("serialNumber")] = _r
            for _s in all_systems:
                _rr = _ce_by_serial.get(_s.get("serialNumber"))
                if not _rr:
                    continue
                _cap = _rr.get("capacity") or {}
                if _cap.get("physical") or _cap.get("logical"):
                    _s["capacitySplit"] = {"physical": _cap.get("physical") or {}, "logical": _cap.get("logical") or {}}
                _ce_n += 1
            print(f"  [HARVEST] Capacity split merged for {_ce_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: capacity split fetch failed: {_e}", flush=True)
        # The energy forecast is its own pass: Active IQ fails a whole watchlist's list when one system has no forecast (EnergyConsumptionMetrics.forecastedEnergyConsumptions
        # is non-nullable on its side), and that must not cost the capacity split above. It is optional and gives up after three empty watchlists in a row.
        try:
            _ef_n = 0
            _ef_by_serial = {}
            for _r in _fetch_rows_all_scopes(_frag("ENERGY_FORECAST_FIELDS"), give_up_after=3):
                _ef_by_serial[_r.get("serialNumber")] = _r
            for _s in all_systems:
                _rr = _ef_by_serial.get(_s.get("serialNumber"))
                _fc = ((_rr or {}).get("energyConsumptionMetrics") or {}).get("forecastedEnergyConsumptions") or []
                if _fc:
                    _s["energyForecast"] = sorted([f for f in _fc if isinstance(f, dict)], key=lambda f: f.get("forecastDate") or "")
                    _ef_n += 1
            print(f"  [HARVEST] Energy forecast merged for {_ef_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: energy forecast fetch failed: {_e}", flush=True)

        # ── Storage-efficiency ratio breakdown (compaction, snapshots and clones, NAS, SAN, other) ──
        # Its own optional pass: a failure leaves the figures out and costs nothing else (validated against the live API on 2026-11-08).
        try:
            _ee_n = 0
            _ee_by_serial = {}
            for _r in _fetch_rows_all_scopes(_frag("EFFICIENCY_EXTRA_FIELDS"), give_up_after=3):
                _ee_by_serial[_r.get("serialNumber")] = _r
            for _s in all_systems:
                _ratio = ((((_ee_by_serial.get(_s.get("serialNumber")) or {}).get("capacity") or {}).get("efficiency") or {}).get("ratio")) or {}
                if any(v is not None for v in _ratio.values()):
                    _s["efficiencyExtra"] = _ratio
                    _ee_n += 1
            print(f"  [HARVEST] Efficiency ratio breakdown merged for {_ee_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: efficiency ratio breakdown fetch failed: {_e}", flush=True)

        # ── Automatic-update status per system (service processor, drive and shelf firmware) ──
        # Optional: one query per watchlist; a failing watchlist is skipped and nothing else depends on it.
        try:
            _au_n = 0
            _au_by_serial = {}
            for _wl in (list(watchlist_ids) or list(_early_watchlists)):
                try:
                    _st, _resp = _gql(token, _Q("system_auto_updates_page", watchlist_id=_wl))
                except Exception:
                    continue
                _rows = (((_resp or {}).get("data") or {}).get("systemAutoUpdates")) if isinstance(_resp, dict) else None
                for _row in (_rows or []):
                    _sn = ((_row or {}).get("system") or {}).get("serialNumber")
                    if _sn:
                        _au_by_serial[_sn] = {"systemFirmware": _row.get("systemFirmware"), "driveFirmwares": _row.get("driveFirmwares") or [], "shelfFirmwares": _row.get("shelfFirmwares") or []}
            for _s in all_systems:
                _au = _au_by_serial.get(_s.get("serialNumber"))
                if _au:
                    _s["autoUpdates"] = _au
                    _au_n += 1
            print(f"  [HARVEST] Automatic-update status merged for {_au_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: automatic-update status fetch failed: {_e}", flush=True)

        # ── StorageGRID grids and the E-Series controllers of StorageGRID appliances: health score with its parts, downtime, lifecycle events,
        # monthly uptime, auto-resolved cases, AutoSupport set-up and the hardware model's support dates (Active IQ publishes them for these types too) ──
        try:
            _sgh_n = 0
            _sgh_by_serial = {}
            for _r in _fetch_rows_all_scopes(SG_HEALTH_FIELDS):
                _sgh_by_serial[_r.get("serialNumber")] = _r
            for _s in all_systems:
                _rr = _sgh_by_serial.get(_s.get("serialNumber"))
                if not _rr:
                    continue
                _h = {k: _rr.get(k) for k in ("healthScore", "downtimeEvents", "lifecycleEvents", "autoSupportConfig", "latestAsup", "hardwareModel") if _rr.get(k)}
                for _k, _v in (("uptime", "monthlyUptimeStats"), ("risks", "monthlyResolvedRisksStats"), ("cases", "monthlyAutoResolvedCases")):
                    _rows = [dict(m, month=str(m.get("month") or "")[:7]) for m in (_rr.get(_v) or [])]
                    if _rows:
                        _h.setdefault("monthly", {})[_k] = _rows
                if _h:
                    _s["sgHealth"] = _h
                    _sgh_n += 1
            print(f"  [HARVEST] StorageGRID and appliance health (score, downtime, lifecycle, uptime) merged for {_sgh_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: StorageGRID health fetch failed: {_e}", flush=True)

        # ── Monthly history per system (uptime, ARP coverage, risks found/resolved, carbon, auto-resolved cases) ──
        try:
            _mon_n = 0
            _mon_by_serial = {}
            for _r in _fetch_rows_all_scopes(MONTHLY_STATS_FIELDS):
                _mon_by_serial[_r.get("serialNumber")] = _r
            _mon_keys = {"uptime": "monthlyUptimeStats", "arp": "monthlyArpStats", "risks": "monthlyResolvedRisksStats",
                         "carbon": "monthlyCarbonStats", "cases": "monthlyAutoResolvedCases"}
            for _s in all_systems:
                _rr = _mon_by_serial.get(_s.get("serialNumber"))
                if not _rr:
                    continue
                _ms = {k: [dict(m, month=str(m.get("month") or "")[:7]) for m in (_rr.get(v) or [])] for k, v in _mon_keys.items()}
                if any(_ms.values()):
                    _s["monthlyStats"] = _ms
                    _mon_n += 1
            print(f"  [HARVEST] Monthly history (uptime, ARP, risks, carbon, cases) merged for {_mon_n} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: monthly history fetch failed: {_e}", flush=True)

        # ── ASA r2 capacity merge (LUN/namespace provisioned size) ──
        # ASA r2 systems (ontapPersonality "ASAR2" — confirmed live, distinct casing
        # from the enum's declared "ASAR2" name) return `capacity { physical {...} }`
        # as null: they're disaggregated and don't report through the aggregate/
        # cluster capacity path every other ONTAP system uses. Confirmed live: what
        # they DO report is per-LUN/namespace capacity via `luns`/`namespaces`, whose
        # `capacity.usableKiB` field is mislabeled — comparing its sum against a
        # working (non-r2) ASA system's known-good clusterUsableCapacityTB shows the
        # field is actually BYTES, not KiB (dividing by 1024**4, not 1024**3, lands
        # in the right order of magnitude; the KiB interpretation was 1000x too high
        # — implausible thin-provisioning ratios like 150 PB of LUNs on a 2-node
        # ASA-A70). This is a genuine capacity source Active IQ has for these systems
        # (an ASA r2 TAM checking the portal sees it as LUN/namespace sizes) that the
        # main systems query never fetched — only `luns { totalCount }`, no capacity.
        # Scoped to ontapPersonalities: [ASAR2] so this never touches the ~2,890
        # non-r2 systems in a real fleet (only ~8 systems, confirmed live) and can't
        # push the main query over Active IQ's field-count limit like inlining it
        # into SYSTEMS_FIELDS_TAM would.
        try:
            _asar2_by_serial = {}

            def _asar2_fetch_scope(_wl, _nest_after=None):
                """One watchlist (or None for unfiltered), paginated. Returns (rows, privilege_blocked). _nest_after pages the nested LUN/namespace lists."""
                _rows, _cursor, _blocked = [], None, False
                while True:
                    _q = _Q("asar2_systems_page", scope=_A("scope", _wl), after=_A("after", _cursor), nested_after=_A("nested_after", _nest_after))
                    _, _resp = _gql(token, _q)
                    if isinstance(_resp, dict) and _resp.get("errors"):
                        _err = _resp["errors"][0].get("message", "")
                        if any(p in _err.lower() for p in _PRIVILEGE_PHRASES):
                            _blocked = True
                        break
                    _data = ((_resp or {}).get("data") or {}).get("systems") or {}
                    _page = _data.get("systems") or []
                    _rows.extend(_page)
                    _new_cursor = _data.get("cursor")
                    if not _page or not _new_cursor or _new_cursor == _cursor:
                        break
                    _cursor = _new_cursor
                return _rows, _blocked

            # Try unfiltered first (cheap, one scope) -- works for any account with
            # unfiltered_system_access. Only fall back to per-watchlist scoping
            # (auto-discovered _early_watchlists) on a genuine privilege block,
            # confirmed live on a real second account in this fleet ("At least one
            # mandatory argument is required for users without the
            # unfiltered_system_access privilege"). Falling back whenever
            # watchlist_ids was merely empty (rather than only on a real privilege
            # block) was tried and made things WORSE for the account that DOES have
            # the privilege -- _early_watchlists is auto-discovered from a different,
            # incomplete source than what that account's unfiltered query covers.
            _a2_scopes = [None]
            if watchlist_ids:
                _a2_scopes = list(watchlist_ids)
                _asar2_page = []
                for _wl in list(watchlist_ids):
                    _rows, _ = _asar2_fetch_scope(_wl)
                    _asar2_page.extend(_rows)
            else:
                _asar2_page, _asar2_blocked = _asar2_fetch_scope(None)
                if _asar2_blocked:
                    _asar2_page = []
                    _a2_scopes = list(_early_watchlists or [])
                    for _wl in (_early_watchlists or []):
                        _rows, _ = _asar2_fetch_scope(_wl)
                        _asar2_page.extend(_rows)
            _a2_off, _a2_pass = 100000, 0
            def _a2_incomplete(_r):
                _l = _r.get("luns") or {}; _n = _r.get("namespaces") or {}
                return len(_l.get("luns") or []) < (_l.get("totalCount") or 0) or len(_n.get("namespaces") or []) < (_n.get("totalCount") or 0)
            while _a2_pass < 100 and any(_a2_incomplete(_r) for _r in _asar2_page):
                _a2_pass += 1
                _a2_added = 0
                for _sc in _a2_scopes:
                    _more, _ = _asar2_fetch_scope(_sc, _a2_off)
                    for _m in _more:
                        for _t in [x for x in _asar2_page if x.get("serialNumber") == _m.get("serialNumber")]:
                            _ml = (_m.get("luns") or {}).get("luns") or []; _mn = (_m.get("namespaces") or {}).get("namespaces") or []
                            if _ml and len((_t.get("luns") or {}).get("luns") or []) < ((_t.get("luns") or {}).get("totalCount") or 0):
                                _t["luns"]["luns"].extend(_ml); _a2_added += len(_ml)
                            if _mn and len((_t.get("namespaces") or {}).get("namespaces") or []) < ((_t.get("namespaces") or {}).get("totalCount") or 0):
                                _t["namespaces"]["namespaces"].extend(_mn); _a2_added += len(_mn)
                if not _a2_added:
                    break
                _a2_off += 100000
            for _r in _asar2_page:
                _luns = (_r.get("luns") or {}).get("luns") or []
                _nss  = (_r.get("namespaces") or {}).get("namespaces") or []
                _lun_bytes = sum((l.get("capacity") or {}).get("usableKiB") or 0 for l in _luns)
                _ns_bytes  = sum((n.get("capacity") or {}).get("usableKiB") or 0 for n in _nss)
                _asar2_by_serial[_r.get("serialNumber")] = {
                    "ontapPersonality": _r.get("ontapPersonality") or "",
                    "lunCount": (_r.get("luns") or {}).get("totalCount") or 0,
                    "namespaceCount": (_r.get("namespaces") or {}).get("totalCount") or 0,
                    # usableKiB is mislabeled (actually bytes) -- convert straight to KiB here
                    # so downstream code can treat it like every other *KiB capacity field.
                    "usableKiB": round((_lun_bytes + _ns_bytes) / 1024),
                }
            _asar2_hits = 0
            for _s in all_systems:
                _ac = _asar2_by_serial.get(_s.get("serialNumber"))
                if _ac:
                    _s["asaR2Capacity"] = _ac
                    _asar2_hits += 1
            print(f"  [HARVEST] ASA r2 LUN/namespace capacity merged for {_asar2_hits} systems ({len(_asar2_by_serial)} ASA r2 systems found)", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: ASA r2 capacity fetch failed: {_e}", flush=True)

        # ── LUN / NAS volume inventory summary merge (see LUN_VOLUME_FIELDS) ──
        try:
            _lv_by_serial = {}
            # Try unfiltered first (cheap, one query) -- works fine for any account
            # that has unfiltered_system_access. Only fall back to per-watchlist
            # scoping (auto-discovered _early_watchlists) when that's genuinely
            # blocked by privilege, confirmed live on a real second account in this
            # fleet ("At least one mandatory argument is required for users without
            # the unfiltered_system_access privilege"). Preferring _early_watchlists
            # whenever watchlist_ids was merely empty (instead of only on an actual
            # privilege block) was tried and made things WORSE for the account that
            # DOES have the privilege: _early_watchlists is auto-discovered from a
            # different, incomplete source (4 watchlists / 27 systems here) than
            # what the main harvest's own unfiltered path actually covers (165).
            _lv_scopes = list(watchlist_ids) if watchlist_ids else [None]
            _lv_rich = [2]     # 2 = workload fields plus efficiency features and tiering provider, 1 = workload fields, 0 = plain; one refusal (field count) steps every later call down one level

            def _lv_fetch(_scope):
                # A gateway error (HTTP 502) or a list that ends early is asked again at the same field level; only an answer that stays empty
                # (the fields are refused) steps the field set down for the rest of the harvest.
                _exp = _scope_serials.get(_scope) if _scope else {x.get("serialNumber") for x in all_systems if x.get("serialNumber")}
                while _lv_rich[0]:
                    _flds = LUN_VOLUME_FIELDS_WL2 if _lv_rich[0] == 2 else LUN_VOLUME_FIELDS_WL
                    _rr, _bb, _miss = _fetch_scope_rows(lambda: _fetch_systems_for_scope(_flds, _scope), _exp)
                    if _miss:
                        print(f"  [HARVEST] LUN/volume list of scope {_scope or 'unfiltered'}: {_miss} of {len(_exp)} systems still without a row after retries", flush=True)
                        _harvest_notes.append(f"the LUN and volume list of one watchlist stopped early ({_miss} of {len(_exp)} systems have none)")
                    if _rr or _bb:
                        return _rr, _bb
                    _lv_rich[0] -= 1
                    print("  [HARVEST] Volume list: the %s fields were refused or came back empty; asking for %s" % ("efficiency and tiering" if _lv_rich[0] == 1 else "workload", "the workload fields" if _lv_rich[0] == 1 else "the plain fields"), flush=True)
                return _fetch_systems_for_scope(LUN_VOLUME_FIELDS, _scope)
            if watchlist_ids:
                _lv_all_rows = []
                for _lv_scope in list(watchlist_ids):
                    _rows, _ = _lv_fetch(_lv_scope)
                    _lv_all_rows.extend(_rows)
            else:
                _lv_all_rows, _lv_blocked = _lv_fetch(None)
                if _lv_blocked or not _lv_all_rows:
                    _lv_all_rows = []
                    _lv_scopes = list(_early_watchlists or [])
                    for _lv_scope in _lv_scopes:
                        _rows, _ = _lv_fetch(_lv_scope)
                        _lv_all_rows.extend(_rows)
            # A system can have thousands of LUNs (one had 2,671); the nested page size is honoured, so the first page
            # is not the whole list. Fetch further pages (nested `after` is an offset) until every list is complete,
            # otherwise LUN capacity is summed from only the first page.
            _lv_rows_by_serial = {}
            for _r in _lv_all_rows:
                _lv_rows_by_serial.setdefault(_r.get("serialNumber"), []).append(_r)
            def _lv_incomplete(_r):
                _l = _r.get("luns") or {}; _v = _r.get("storageVolumes") or {}
                return (len(_l.get("luns") or []) < (_l.get("totalCount") or 0)) or (len(_v.get("volumes") or []) < (_v.get("totalCount") or 0))
            _lv_offset, _lv_pass = 100000, 0   # follow-up pages (only reached by a system with more than 100,000 of either)
            while _lv_pass < 100 and any(_lv_incomplete(_r) for _r in _lv_all_rows):
                _lv_pass += 1
                _lv_page_fields = _frag({2: "LUN_VOLUME_FIELDS_WL2", 1: "LUN_VOLUME_FIELDS_WL"}.get(_lv_rich[0], "LUN_VOLUME_FIELDS"), nested_after=_A("nested_after", _lv_offset))
                _added = 0
                for _sc in _lv_scopes:
                    _more, _ = _fetch_systems_for_scope(_lv_page_fields, _sc)
                    for _m in _more:
                        _targets = _lv_rows_by_serial.get(_m.get("serialNumber")) or []
                        _ml = ((_m.get("luns") or {}).get("luns")) or []; _mv = ((_m.get("storageVolumes") or {}).get("volumes")) or []
                        if not (_ml or _mv):
                            continue
                        for _t in _targets:
                            if _ml and _lv_incomplete(_t):
                                _t.setdefault("luns", {}).setdefault("luns", []).extend(_ml)
                            _tv = _t.get("storageVolumes") or {}
                            if _mv and len(_tv.get("volumes") or []) < (_tv.get("totalCount") or 0):   # never re-add volumes the first pass already returned
                                _t.setdefault("storageVolumes", {}).setdefault("volumes", []).extend(_mv)
                                _added += len(_mv)
                        _added += len(_ml)
                if not _added:
                    break
                _lv_offset += 100000
            if _lv_pass:
                print(f"  [HARVEST] LUN/volume lists completed with {_lv_pass} extra page pass(es)", flush=True)
            for _r in _lv_all_rows:
                    _luns = (_r.get("luns") or {}).get("luns") or []
                    _lun_total = (_r.get("luns") or {}).get("totalCount") or 0
                    _lun_kib = round(sum((l.get("capacity") or {}).get("usableKiB") or 0 for l in _luns) / 1024)
                    # Per-LUN used/usable (both are bytes under a KiB label). Kept: totals, how many LUNs are 80%/90% written, and the fullest ones.
                    _lun_used_kib, _lun80, _lun90, _lun_rows = 0, 0, 0, []
                    for _l in _luns:
                        _lc = _l.get("capacity") or {}
                        _lu, _ld = _lc.get("usableKiB") or 0, _lc.get("usedKiB")
                        if _ld is None or _lu <= 0:
                            continue
                        _lun_used_kib += _ld
                        _lp = _ld / _lu * 100
                        if _lp >= 80:
                            _lun80 += 1
                            if _lp >= 90:
                                _lun90 += 1
                            _lun_rows.append((_lp, _lu, _ld, _l))
                    _lun_rows.sort(key=lambda x: (-x[0], -x[1]))
                    _all_lun_rows = []
                    for _l in _luns:
                        _lc = _l.get("capacity") or {}
                        if _l.get("uuid") and _lc.get("usedKiB") is not None:
                            _all_lun_rows.append({"uuid": _l["uuid"], "svm": _l.get("svmName") or "", "path": _l.get("path") or "",
                                                  "usableKiB": round((_lc.get("usableKiB") or 0) / 1024), "usedKiB": round((_lc.get("usedKiB") or 0) / 1024)})
                    if _all_lun_rows:
                        with _pending_lun_lock:
                            _pending_lun_rows[_r.get("serialNumber")] = _all_lun_rows
                    _lun_top = []
                    for _lp, _lu, _ld, _l in _lun_rows[:25]:
                        _parts = str(_l.get("path") or "").split("/")
                        _lun_top.append({"uuid": _l.get("uuid") or "", "name": (_parts[-1] if _parts and _parts[-1] else _l.get("name") or ""), "volume": (_parts[2] if len(_parts) > 3 and _parts[1] == "vol" else ""), "svm": _l.get("svmName") or "",
                                         "usableKiB": round(_lu / 1024), "usedKiB": round(_ld / 1024)})
                    _vols = (_r.get("storageVolumes") or {}).get("volumes") or []
                    _vol_total = (_r.get("storageVolumes") or {}).get("totalCount") or 0
                    _vol_size_kib = 0
                    _vol_thin = 0; _vol_data = 0; _vol_data_thin = 0
                    _vol_no_efficiency = 0
                    _vol_high_snap = 0
                    _vol_snap_overflow = 0
                    _vol_snapshot_count_total = 0
                    _protocols = set()
                    _vp_arp_off = _vp_unenc = _vp_not_online = _vp_autosize_off = _vp_snaplock = _vp_full = 0
                    _vp_arp_off_names = []
                    for _v in _vols:
                        _cap = _v.get("capacity") or {}
                        # sizeKB/availableKB/usedSnapshotsKiB are mislabeled -- actually bytes,
                        # not KB/KiB, same units bug confirmed on LUN.capacity.usableKiB (cross-
                        # checked live: a single volume's raw sizeKB implied a 420 TiB volume on
                        # an ASA-A70 whose whole cluster is 2.4 PB raw -- as bytes, that volume is
                        # a plausible ~420 GiB, and the system's total volume footprint drops from
                        # 72x its raw cluster capacity to a sane ~7%). Divide by 1024 to store as
                        # real KiB, matching every other *KiB field in this codebase.
                        # Volume sizes ARE in KiB, as the field names say. (An earlier version treated them as bytes and divided by 1024, which
                        # made every volume size 1,024x too small: a system's logical used data came out at a median 458x its total volume size.
                        # Verified on the live fleet: with the values as-is, logical used / volume size has a median 0.45 and LUN size / volume size
                        # a median 0.89. LUN usableKiB is different: it really is bytes, and keeps its conversion above.)
                        _size = (_cap.get("sizeKB") or 0)
                        _avail = (_cap.get("availableKB") or 0)
                        _snap = ((_cap.get("logical") or {}).get("usedSnapshotsKiB") or 0)
                        _vol_size_kib += _size
                        if (_v.get("provisioning") or {}).get("isThinProvisioned"):
                            _vol_thin += 1
                        if not _v.get("isRoot"):
                            _vol_data += 1
                            if (_v.get("provisioning") or {}).get("isThinProvisioned"):
                                _vol_data_thin += 1
                        _saved_pct = ((_cap.get("efficiency") or {}).get("saved") or {}).get("totalSavedPercentage")
                        if not _v.get("isRoot") and (_saved_pct or 0) == 0:
                            _vol_no_efficiency += 1
                        _used = max(0, _size - _avail)
                        if _used > 0 and _snap / _used > 0.3:
                            _vol_high_snap += 1
                        _reserve_pct = _v.get("snapshotReserveUsedPercentage")
                        if (_reserve_pct or 0) > 100:
                            _vol_snap_overflow += 1
                        _vol_snapshot_count_total += _v.get("snapshotCount") or 0
                        for _p in (_v.get("protocols") or []):
                            _protocols.add(_p)
                        if not _v.get("isRoot"):
                            if _v.get("isARPEnabled") is False:
                                _vp_arp_off += 1
                                if len(_vp_arp_off_names) < 100:
                                    _vp_arp_off_names.append(_v.get("name") or "")
                            if _v.get("isEncrypted") is False:
                                _vp_unenc += 1
                            if (_v.get("state") or "online") != "online":
                                _vp_not_online += 1
                            if _v.get("isAutoSizeEnabled") is False:
                                _vp_autosize_off += 1
                            if (_v.get("snapLockMode") or "NON_SNAPLOCK") != "NON_SNAPLOCK":
                                _vp_snaplock += 1
                            if (_v.get("usedCapacityPercentage") or 0) >= 90:
                                _vp_full += 1
                    _lv_by_serial[_r.get("serialNumber")] = {
                        "lunCount": _lun_total, "lunUsableKiB": _lun_kib, "lunFetchTruncated": _lun_total > len(_luns),
                        "lunUsedKiB": round(_lun_used_kib / 1024), "lunOver80PctCount": _lun80, "lunOver90PctCount": _lun90, "lunTop": _lun_top, "lunUsageFetched": True,
                        "volumeCount": _vol_total, "volumeSizeKiB": round(_vol_size_kib), "volumeSizeUnitsFixed": True,   # marks data written with the corrected unit
                        "volumeThinProvisionedCount": _vol_thin, "volumeDataCount": _vol_data, "volumeDataThinCount": _vol_data_thin, "volumeNoEfficiencyCount": _vol_no_efficiency,
                        "volumeHighSnapshotCount": _vol_high_snap,
                        "volumeSnapshotReserveOverflowCount": _vol_snap_overflow,
                        "volumeSnapshotCountTotal": _vol_snapshot_count_total,
                        "volumeProtocols": sorted(_protocols),
                        "volumeArpDisabledCount": _vp_arp_off, "volumeArpDisabledNames": _vp_arp_off_names,
                        "volumeUnencryptedCount": _vp_unenc, "volumeNotOnlineCount": _vp_not_online, "volumeAutosizeOffCount": _vp_autosize_off,
                        "volumeSnapLockCount": _vp_snaplock, "volumeOver90PctFullCount": _vp_full, "volumeProtectionFetched": True,
                        "volumeFetchTruncated": _vol_total > len(_vols),
                    }
                    if _lv_rich[0]:
                        _lv_by_serial[_r.get("serialNumber")]["workload"] = _workload_summary(_vols)
            _lv_have = {_x.get("serialNumber") for _x in _lv_all_rows}
            _lv_unfetched = {_x.get("serialNumber") for _x in all_systems if _x.get("serialNumber") and _x.get("serialNumber") not in _lv_have}
            _lv_hits = 0
            for _s in all_systems:
                _lv = _lv_by_serial.get(_s.get("serialNumber"))
                if _lv and (_lv["lunCount"] or _lv["volumeCount"]):
                    _s["lunVolumeSummary"] = _lv
                    _lv_hits += 1
            print(f"  [HARVEST] LUN/volume inventory merged for {_lv_hits} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: LUN/volume inventory fetch failed: {_e}", flush=True)
            _lv_unfetched = {_x.get("serialNumber") for _x in all_systems if _x.get("serialNumber")}

        # ── Shelf module firmware currency merge (see SHELVES_SUMMARY_FIELDS) ──
        try:
            _shsum_by_serial = {}
            for _shsum_scope in [None]:
                # same scoping fix as the StorageGRID/extras merges: accounts without unfiltered_system_access
                # (watchlist-scoped only) returned nothing here, leaving shelf firmware "unknown" for most systems
                _shsum_rows = _fetch_rows_all_scopes(SHELVES_SUMMARY_FIELDS)
                for _r in _shsum_rows:
                    _ss = _r.get("shelvesSummary")
                    if _ss:
                        _shsum_by_serial[_r.get("serialNumber")] = _ss
            _shsum_hits = 0
            for _s in all_systems:
                _ss = _shsum_by_serial.get(_s.get("serialNumber"))
                if _ss:
                    # shelfModuleName is an enum (ShelfModuleType) in Active IQ that fails to serialise for some modules ("" or a module name it does not list), which put a
                    # partial error on every page that held one; it is not requested any more and the name comes from moduleHardwareModel.name, the same text
                    for _x in _ss:
                        if isinstance(_x, dict) and not _x.get("shelfModuleName"):
                            _x["shelfModuleName"] = (_x.get("moduleHardwareModel") or {}).get("name") or ""
                    _s["shelvesSummary"] = _ss
                    _shsum_hits += 1
            print(f"  [HARVEST] Shelf firmware summary merged for {_shsum_hits} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: Shelf firmware summary fetch failed: {_e}", flush=True)

        # ── Shelf model and module end-of-availability / end-of-support dates (its own small pass: if Active IQ refuses it, only these dates are missing) ──
        try:
            _shd_by_serial = {}
            for _r in _fetch_rows_all_scopes(SHELF_DATES_FIELDS):
                if _r.get("shelvesSummary"):
                    _shd_by_serial[_r.get("serialNumber")] = _r["shelvesSummary"]
            _shd_hits = 0
            for _s in all_systems:
                _dd = _shd_by_serial.get(_s.get("serialNumber"))
                if not _dd:
                    continue
                _have = _s.get("shelvesSummary") or []
                _key = lambda e: ((e.get("moduleHardwareModel") or {}).get("name") or "", (e.get("hardwareModel") or {}).get("name") or "")
                _idx = {_key(e): e for e in _have if isinstance(e, dict)}
                for _e in _dd:
                    if not isinstance(_e, dict):
                        continue
                    _t = _idx.get(_key(_e))
                    if _t is not None:
                        _t["hardwareModel"] = _e.get("hardwareModel")
                        _t["moduleHardwareModel"] = {**(_t.get("moduleHardwareModel") or {}), **(_e.get("moduleHardwareModel") or {})}
                        _t["endOfSupportDate"] = _e.get("endOfSupportDate")
                    else:
                        _have.append(_e)
                _s["shelvesSummary"] = _have
                _shd_hits += 1
            print(f"  [HARVEST] Shelf model dates read for {_shd_hits} systems", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: Shelf model dates not read ({str(_e)[:120]}); the shelf finding uses the dates on the shelves", flush=True)

        print(f"  [HARVEST] Systems fetch complete: {len(all_systems)} total systems"
              f"{' (TAM/Efficiency tier)' if used_tam_query else ' (Minimal tier)'}", flush=True)




        # 5. Fetch clusters, 6. risk instances, 7. support cases -- three independent
        # sections (none reads another's result before the account-scoped group
        # further below, which only needs _restricted_scope once both of the last
        # two have finished) run concurrently on a small pool; each body is otherwise
        # unchanged from the sequential version, just moved inside a function so it
        # can be scheduled. Every Active IQ call inside still goes through the same
        # shared _AIQ_BUDGET gate the aggregates/health-score/cust-recs pools already
        # use, so this cannot exceed NetApp's published rate limit.
        _phase("Fetching clusters, risk instances and support cases (parallel)...")

        def _do_clusters_section():
            print("  [HARVEST] Fetching clusters...", flush=True)
            all_clusters = []
            cursor = None
            while True:
                _, cl_resp = _gql(token, _Q("clusters_page", after=_A("after", cursor)))
                # Guard: privilege error or proxy block returns errors/null data
                if not isinstance(cl_resp, dict):
                    print(f"  [HARVEST] Clusters: non-dict response, skipping", flush=True)
                    break
                if cl_resp.get("errors"):
                    err_msg = cl_resp["errors"][0].get("message", "")[:150]
                    print(f"  [HARVEST] Clusters GQL error (skipping): {err_msg}", flush=True)
                    break
                cl_data = (cl_resp.get("data") or {}).get("clusters") or {}
                clusters_page = cl_data.get("clusters") or [] if isinstance(cl_data, dict) else []
                all_clusters.extend(clusters_page)
                new_cursor = cl_data.get("cursor") if isinstance(cl_data, dict) else None
                if not clusters_page or not new_cursor or new_cursor == cursor:
                    break
                cursor = new_cursor

            print(f"  [HARVEST] Clusters: {len(all_clusters)}", flush=True)
            return _do_clusters_watchlist_scoping(all_clusters)

        def _do_clusters_watchlist_scoping(all_clusters):
            # RC-3 Fix, broadened: the unscoped clusters() call above only sees whatever
            # default privilege scope the token has -- it takes no watchlist argument at
            # all, unlike systems() which is explicitly queried per watchlist. Originally
            # this retry only fired when the unscoped call returned exactly 0 clusters
            # (a fully privilege-restricted account), on the assumption that any non-zero
            # count meant the unscoped call saw everything. Confirmed live that's false:
            # after watchlist auto-discovery started finding a real account's full set
            # (v5.6.142), the unscoped call kept returning a small, real, non-zero but
            # badly incomplete count (109 clusters for 2900+ systems -- ~27 systems per
            # cluster, implausible for real ONTAP HA pairs) because it can't see clusters
            # only reachable via the newly-discovered watchlists. Systems from those
            # watchlists still harvested fine (systems() is per-watchlist), but their
            # cluster-level merge data -- vservers/SVMs, capacity, HA status -- silently
            # stayed empty since their cluster never appeared in the unscoped result, with
            # no fallback ever running to recover it. Now always runs when any watchlists
            # are known, merging by cluster id instead of only replacing an empty list.
            _wl_ids_for_cl = list(watchlist_ids or [])
            for _w in _early_watchlists:
                if _w not in set(_wl_ids_for_cl):
                    _wl_ids_for_cl.append(_w)
            if _wl_ids_for_cl:
                print(f"  [HARVEST] Clusters: {len(all_clusters)} from unscoped call -- also scoping to {len(_wl_ids_for_cl)} watchlist(s) to recover any clusters outside the token's default visibility...", flush=True)
                _seen_cl_ids: set = {(_cl.get("id") or _cl.get("name")) for _cl in all_clusters if (_cl.get("id") or _cl.get("name"))}
                for _wl_cl_id in _wl_ids_for_cl:  # every watchlist (no cap)
                    _cl_wl_cursor = None
                    while True:
                        _cl_wl_query = _Q("clusters_page_watchlist", watchlist_id=_wl_cl_id, after=_A("after", _cl_wl_cursor))
                        _, _cl_r = _gql(token, _cl_wl_query)
                        if not isinstance(_cl_r, dict):
                            break
                        if _cl_r.get("errors"):
                            _cl_err = _cl_r["errors"][0].get("message", "")[:150]
                            print(f"  [HARVEST] Clusters watchlist retry error (skipping): {_cl_err}", flush=True)
                            break
                        _cl_wl_data = (_cl_r.get("data") or {}).get("clusters") or {}
                        _cl_wl_page = _cl_wl_data.get("clusters") or [] if isinstance(_cl_wl_data, dict) else []
                        for _cl in _cl_wl_page:
                            _cl_uid = _cl.get("id") or _cl.get("name")
                            if _cl_uid and _cl_uid not in _seen_cl_ids:
                                _seen_cl_ids.add(_cl_uid)
                                all_clusters.append(_cl)
                        _cl_new_cur = _cl_wl_data.get("cursor") if isinstance(_cl_wl_data, dict) else None
                        if not _cl_wl_page or not _cl_new_cur or _cl_new_cur == _cl_wl_cursor:
                            break
                        _cl_wl_cursor = _cl_new_cur
                print(f"  [HARVEST] Clusters (after watchlist scoping): {len(all_clusters)}", flush=True)
                # Management software per cluster (Unified Manager, Console agent, Cloud Insights unit), VMware use and Console connection: one small query per watchlist, merged by cluster id.
                # Any refusal ends this step quietly; the cluster read above does not depend on it.
                _apps_by_id, _apps_n = {}, 0
                for _wl_ap_id in _wl_ids_for_cl:
                    _ap_cursor, _ap_stop = None, False
                    while True:
                        try:
                            _, _ap_r = _gql(token, _Q("clusters_apps_watchlist", watchlist_id=_wl_ap_id, after=_A("after", _ap_cursor)))
                        except Exception:
                            _ap_stop = True
                            break
                        if not isinstance(_ap_r, dict) or _ap_r.get("errors"):
                            if isinstance(_ap_r, dict) and _ap_r.get("errors"):
                                print("  [HARVEST] Cluster management software: Active IQ refused the extra fields (" + str(_ap_r["errors"][0].get("message", ""))[:100] + "); skipped", flush=True)
                            _ap_stop = True
                            break
                        _ap_d = (_ap_r.get("data") or {}).get("clusters") or {}
                        _ap_page = _ap_d.get("clusters") or [] if isinstance(_ap_d, dict) else []
                        for _c in _ap_page:
                            if _c.get("id"):
                                _apps_by_id[_c["id"]] = _c
                                _apps_n += 1
                        _ap_new = _ap_d.get("cursor") if isinstance(_ap_d, dict) else None
                        if not _ap_page or not _ap_new or _ap_new == _ap_cursor:
                            break
                        _ap_cursor = _ap_new
                    if _ap_stop:
                        break
                for _cl in all_clusters:
                    _x = _apps_by_id.get(_cl.get("id"))
                    if _x:
                        _cl["applications"] = _x.get("applications") or []
                        _cl["vmwareFlag"] = _x.get("vmwareFlag")
                        _cl["isBlueXpConnected"] = _x.get("isBlueXpConnected")
                if _apps_n:
                    print(f"  [HARVEST] Cluster management software read for {_apps_n} cluster record(s)", flush=True)
            return all_clusters

        # 6. Fetch risk instances (paginated, 500 per page)
        # Accounts without the `unfiltered_system_access` privilege (the same
        # accounts that require a watchlistId to fetch `systems` at all -- see
        # the systems fetch above) get "At least one input parameter is
        # required" from an unscoped riskInstances query. Previously this was
        # queried unconditionally unscoped, so those accounts silently got 0
        # risk instances on every harvest despite systems fetching fine via
        # their watchlist -- confirmed live against a real account (186
        # systems, 0 risks) that only succeeds when watchlistId is passed.
        # Scope per configured watchlist when present, same as systems/clusters.
        def _do_risk_instances_section():
            print("  [HARVEST] Fetching risk instances...", flush=True)

            _risk_rich = [True]        # also ask for the affected objects, the System Manager link and the playbook name; one refusal turns it off for the rest of this harvest

            def _fetch_risk_instances_for_scope(scope_wl_id=None):
                items = []
                cursor = None
                page = 0
                while True:
                    page += 1
                    _, ri_resp = _gql(token, _Q("risk_instances_page" if _risk_rich[0] else "risk_instances_page_lite", after=_A("after", cursor), scope=_A("scope", scope_wl_id)))
                    if _risk_rich[0] and (not isinstance(ri_resp, dict) or ri_resp.get("errors")) and not ((ri_resp or {}).get("data") if isinstance(ri_resp, dict) else None):
                        _risk_rich[0] = False
                        print("  [HARVEST] Risk instances: the extra fields were refused; asking without them", flush=True)
                        page -= 1
                        continue
                    if not isinstance(ri_resp, dict) or ri_resp.get("errors"):
                        err_msg = (ri_resp["errors"][0].get("message", "")[:120] if isinstance(ri_resp, dict) else "non-dict response")
                        scope_label = scope_wl_id or "unfiltered"
                        print(f"  [HARVEST] Risk instances GQL error (scope={scope_label}, skipping): {err_msg}", flush=True)
                        _risk_err[scope_label] = True
                        break
                    ri_data = (ri_resp.get("data") or {}).get("riskInstances") or {}
                    ri_page_items = ri_data.get("riskInstances") or [] if isinstance(ri_data, dict) else []
                    items.extend(ri_page_items)
                    new_cursor = ri_data.get("cursor") if isinstance(ri_data, dict) else None
                    if not ri_page_items or not new_cursor or new_cursor == cursor:
                        break
                    cursor = new_cursor
                _risk_err.setdefault(scope_wl_id or "unfiltered", False)
                return items

            all_risk_instances = []
            _restricted_scope_local = False
            if watchlist_ids:
                _ri_seen = set()
                for _wl_id in watchlist_ids:
                    _wl_items = _fetch_risk_instances_for_scope(_wl_id)
                    print(f"  [HARVEST] Risk instances (watchlist={_wl_id}): {len(_wl_items)}", flush=True)
                    for _ri in _wl_items:
                        _sys = _ri.get("system") or {}
                        _key = (_sys.get("serialNumber"), (_ri.get("risk") or {}).get("riskId"))
                        if _key not in _ri_seen:
                            _ri_seen.add(_key)
                            all_risk_instances.append(_ri)
            else:
                all_risk_instances = _fetch_risk_instances_for_scope(None)
                if not all_risk_instances and _early_watchlists:
                    # account without unfiltered_system_access: scope per discovered watchlist
                    _restricted_scope_local = True
                    _ri_seen = set()
                    for _n_wl, _wl_id in enumerate(_early_watchlists, 1):
                        for _ri in _fetch_risk_instances_for_scope(_wl_id):
                            _key = ((_ri.get("system") or {}).get("serialNumber"), (_ri.get("risk") or {}).get("riskId"))
                            if _key not in _ri_seen:
                                _ri_seen.add(_key)
                                all_risk_instances.append(_ri)
                        if _n_wl % 5 == 0 or _n_wl == len(_early_watchlists):
                            print(f"  [HARVEST] Risk instances: watchlist {_n_wl}/{len(_early_watchlists)} done ({len(all_risk_instances)} so far)", flush=True)
                    print(f"  [HARVEST] Risk instances via {len(_early_watchlists)} discovered watchlist(s): {len(all_risk_instances)}", flush=True)
                    if all_risk_instances:
                        _risk_err.pop("unfiltered", None)      # the refusal of the unfiltered query is why the watchlists were used: it is not a failed query
            print(f"  [HARVEST] Total risk instances: {len(all_risk_instances)}", flush=True)
            return all_risk_instances, _restricted_scope_local

        # 7. Fetch all support cases — paginated + fallback without productTypes if the
        #    corp-network GQL proxy rejects the enum value.
        def _do_cases_section():
            print("  [HARVEST] Fetching support cases...", flush=True)
            all_cases = []
            _restricted_scope_local = False

            def _fetch_cases_pages(with_product_types=True, scope_wl_id=None):
                """Paginate all cases. Returns list of case dicts, or None on GQL error."""
                cases_out = []
                c_cursor = None
                c_page = 0
                while True:
                    c_page += 1
                    _, cr = _gql(token, _Q("cases_page", after=_A("after", c_cursor), product_types=_A("all_product_types", with_product_types), scope=_A("scope", scope_wl_id)))
                    if not isinstance(cr, dict):
                        print(f"  [HARVEST] Cases GQL: non-dict response (network/proxy error)", flush=True)
                        _case_err[scope_wl_id or "unfiltered"] = True
                        break
                    if cr.get("errors"):
                        err_msg = cr["errors"][0].get("message", "")[:200]
                        print(f"  [HARVEST] Cases GQL error: {err_msg}", flush=True)
                        _case_err[scope_wl_id or "unfiltered"] = True
                        return None  # caller will retry without productTypes
                    c_data  = (cr.get("data") or {}).get("cases") or {}
                    c_items = c_data.get("cases") or [] if isinstance(c_data, dict) else []
                    cases_out.extend(c_items)
                    new_cur = c_data.get("cursor") if isinstance(c_data, dict) else None
                    print(f"  [HARVEST] Cases page {c_page}: {len(c_items)} "
                          f"(total so far: {len(cases_out)}, totalCount={c_data.get('totalCount','?')})",
                          flush=True)
                    if not c_items or not new_cur or new_cur == c_cursor:
                        break
                    c_cursor = new_cur
                _case_err[scope_wl_id or "unfiltered"] = False        # a clean answer (the retry without productTypes included) clears an earlier failure
                return cases_out

            # Accounts without `unfiltered_system_access` (the same accounts that
            # require a watchlistId for `systems`) get "At least one mandatory
            # argument is required..." from an unscoped cases query -- confirmed
            # live against a real account (186 systems via watchlist, 0 cases
            # from the unscoped query, 149 cases when scoped to the same
            # watchlist). Scope per configured watchlist when present, same
            # pattern as the risk instances and systems fetches.
            if watchlist_ids:
                all_cases = []
                _case_seen = set()
                for _wl_id in watchlist_ids:
                    _wl_cases = _fetch_cases_pages(with_product_types=True, scope_wl_id=_wl_id)
                    if _wl_cases is None:
                        _wl_cases = _fetch_cases_pages(with_product_types=False, scope_wl_id=_wl_id) or []
                    print(f"  [HARVEST] Cases (watchlist={_wl_id}): {len(_wl_cases)}", flush=True)
                    for _c in _wl_cases:
                        _cid = _c.get("caseId")
                        if _cid and _cid not in _case_seen:
                            _case_seen.add(_cid)
                            all_cases.append(_c)
            else:
                # First attempt with productTypes filter; if corp proxy rejects enum, retry without
                _cases_result = _fetch_cases_pages(with_product_types=True)
                if _cases_result is None:
                    print("  [HARVEST] Cases: retrying without productTypes filter...", flush=True)
                    _cases_result = _fetch_cases_pages(with_product_types=False) or []
                all_cases = _cases_result or []
                if not all_cases and _early_watchlists:
                    _restricted_scope_local = True
                    _case_seen = set()
                    for _wl_id in _early_watchlists:
                        _wl_cases = _fetch_cases_pages(with_product_types=True, scope_wl_id=_wl_id)
                        if _wl_cases is None:
                            _wl_cases = _fetch_cases_pages(with_product_types=False, scope_wl_id=_wl_id) or []
                        for _c in _wl_cases:
                            _cid = _c.get("caseId")
                            if _cid and _cid not in _case_seen:
                                _case_seen.add(_cid)
                                all_cases.append(_c)
                    print(f"  [HARVEST] Cases via {len(_early_watchlists)} discovered watchlist(s): {len(all_cases)}", flush=True)
                    if all_cases:
                        _case_err.pop("unfiltered", None)      # same: the privilege refusal that led to the per-watchlist queries is not a failure
            print(f"  [HARVEST] Cases total: {len(all_cases)}", flush=True)
            return all_cases, _restricted_scope_local

        # Run the three independent sections concurrently -- see the comment above
        # _do_clusters_section for why this is safe. _restricted_scope is the OR of
        # whatever either of the last two found (only one of them can discover it in
        # practice -- an account is either unfiltered-privileged or not -- but OR is
        # correct either way and avoids relying on which one happens to finish first).
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix='aiq-section') as _sec_pool:
            _fut_clusters = _sec_pool.submit(_do_clusters_section)
            _fut_risk = _sec_pool.submit(_do_risk_instances_section)
            _fut_cases = _sec_pool.submit(_do_cases_section)
            all_clusters = _fut_clusters.result()
            all_risk_instances, _restricted_scope_from_risk = _fut_risk.result()
            all_cases, _restricted_scope_from_cases = _fut_cases.result()
        _restricted_scope = _restricted_scope_from_risk or _restricted_scope_from_cases

        # Accounts without `unfiltered_system_access` need a watchlistId on
        # every account-scoped query below (customers/sites/sustainability/
        # recommendations/contract renewals), same privilege restriction as
        # systems/riskInstances/cases above -- confirmed live against a real
        # such account: every one of these returned "At least one
        # [mandatory argument/input parameter] is required..." when unscoped,
        # and returned real data once watchlistId was added. Use the first
        # configured watchlist (these are account-wide reference/summary
        # data, not deeply per-watchlist like systems/risks/cases -- same
        # "informational, first ID is enough" reasoning already used for the
        # `summary` query above).
        _scope_wl0 = watchlist_ids[0] if watchlist_ids else (_early_watchlists[0] if (_restricted_scope and _early_watchlists) else None)
        _wl_scope_arg = _A("scope", _scope_wl0)
        # Restricted (watchlist-scoped-only) account: these reference queries are per-watchlist, so a single
        # watchlist undercounts (e.g. 1 site / 1 renewal for a 1,181-system account). Query every discovered
        # watchlist and merge; configured/unrestricted accounts keep their single scope.
        _all_scopes = list(_early_watchlists) if (_restricted_scope and _early_watchlists and not watchlist_ids) else [_scope_wl0]
        def _scope_arg(_w): return _A("scope", _w)

        # 8. Fetch customers, recommendations, sites, sustainability, official health
        # score, case/risks/workload summary, StorageGRID capacity forecast, success
        # plans, OS version catalog and contract renewals -- ten independent
        # account-scoped queries, none reading another's output, each already wrapped
        # in its own try/except (a failure here stays isolated exactly as it was
        # sequentially). Run concurrently on one pool; same _AIQ_BUDGET-gated safety
        # as the sections above. _phase() is called once for the whole group instead
        # of once per task to avoid several threads racing to mutate the single
        # shared harvest-progress/phase-timing state at once.
        _phase("Fetching customers, recommendations, sites and other account-scoped data (parallel)...")

        def _do_customers():
            customers, _cust_seen = [], set()
            for _w in _all_scopes:
                _after, _guard = "", 0
                while _guard < 100:   # page with the `after` cursor; a full page of 100 may not be the last
                    _guard += 1
                    _, cust_resp = _gql(token, _Q("customers_page", after=_A("after", _after), scope=_scope_arg(_w)))
                    _cc = (((cust_resp.get("data") or {}).get("customers")) or {}) if isinstance(cust_resp, dict) else {}
                    _pg = _cc.get("customers") or []
                    for _c in _pg:
                        if _c.get("id") not in _cust_seen:
                            _cust_seen.add(_c.get("id")); customers.append(_c)
                    _cur = _cc.get("cursor") or ""
                    if len(_pg) < 100 or not _cur or _cur == _after:
                        break
                    _after = _cur
            return customers

        def _do_recommendations():
            # ── TAM: Recommendations ──
            tam_recommendations = []
            try:
                print("  [HARVEST] Fetching TAM recommendations...", flush=True)
                _rec_seen = set()
                for _w in _all_scopes:
                    _, rec_resp = _gql(token, _Q("recommendations", scope=_scope_arg(_w)))
                    for _r in ((rec_resp.get("data") or {}).get("recommendations") or [] if isinstance(rec_resp, dict) else []):
                        _k = (_r.get("recommendation"), _r.get("category"))
                        if _k not in _rec_seen:
                            _rec_seen.add(_k); tam_recommendations.append(_r)
                print(f"  [HARVEST] Recommendations: {len(tam_recommendations)}", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: Recommendations failed: {e}", flush=True)
            return tam_recommendations

        def _do_sites():
            # ── TAM: Sites ──
            tam_sites = []
            try:
                print("  [HARVEST] Fetching TAM sites...", flush=True)
                _site_seen = set()
                for _w in _all_scopes:
                    _after, _guard = "", 0
                    while _guard < 100:   # page with the `after` cursor; a full page of 100 may not be the last
                        _guard += 1
                        _, sites_resp = _gql(token, _Q("sites_page", after=_A("after", _after), scope=_scope_arg(_w)))
                        _sc = (((sites_resp.get("data") or {}).get("sites")) or {}) if isinstance(sites_resp, dict) else {}
                        _pg = _sc.get("sites") or []
                        for _st in _pg:
                            if _st.get("id") not in _site_seen:
                                _site_seen.add(_st.get("id")); tam_sites.append(_st)
                        _cur = _sc.get("cursor") or ""
                        if len(_pg) < 100 or not _cur or _cur == _after:
                            break
                        _after = _cur
                print(f"  [HARVEST] Sites: {len(tam_sites)}", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: Sites failed: {e}", flush=True)
            return tam_sites

        def _do_sustainability():
            # ── TAM: Sustainability Score ──
            tam_sustainability = []
            try:
                print("  [HARVEST] Fetching sustainability score...", flush=True)
                # a score is per scope, not additive: use the first watchlist that reports one
                for _w in _all_scopes:
                    _, sust_resp = _gql(token, _Q("sustainability_score", call=(_A("sustainability_call_scoped", _w) if _w else _A("sustainability_call", True))))
                    tam_sustainability = (((sust_resp.get("data") or {}).get("sustainabilityScore") or {}).get("sustainabilityScores")) or [] if isinstance(sust_resp, dict) else []
                    if tam_sustainability:
                        break
                print(f"  [HARVEST] Sustainability scores: {len(tam_sustainability)}", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: Sustainability failed: {e}", flush=True)
            return tam_sustainability

        def _do_official_health_score():
            # ── TAM: Official Active IQ Health Score ──────────────────────────
            # Active IQ's own authoritative 0-100 health score for this account/
            # scope (distinct from this tool's own risk-based scoring), confirmed
            # live via GraphQL introspection (2026-09-17) as `summary { healthScore
            # { overallHealthScore kpis { ... } } }`. Returned as a single object
            # per watchlist scope -- stored as a one-element list (matching the
            # tamSustainability shape) so the existing per-account merge logic
            # (_MERGE_LIST_FIELDS) applies unchanged.
            tam_official_health_score = []
            try:
                print("  [HARVEST] Fetching official Active IQ health score...", flush=True)
                _hs = None
                for _w in _all_scopes:
                  _, hs_resp = _gql(token, _Q("health_score_scope", scope=_scope_arg(_w)))
                  _hs = (((hs_resp.get("data") or {}).get("summary") or {}).get("healthScore")) if isinstance(hs_resp, dict) else None
                  if _hs and _hs.get("overallHealthScore") is not None:
                      break
                if _hs and _hs.get("overallHealthScore") is not None:
                    tam_official_health_score = [_hs]
                    print(f"  [HARVEST] Official health score: {_hs.get('overallHealthScore')}/100", flush=True)
                else:
                    print("  [HARVEST] Official health score: not reported for this scope", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: Official health score failed: {e}", flush=True)
            return tam_official_health_score

        def _do_case_risk_workload_summary():
            # Active IQ's own support-case summary (counts and trend) and risk counts (by severity and impact area) for the account/scope,
            # stored as a one-element list per account like the health score above.
            tam_case_summary, tam_risks_count, tam_workload_summary = [], [], []
            for _name, _key, _out in (("case_summary", "caseSummary", tam_case_summary), ("risks_count", "risksCount", tam_risks_count),
                                      ("workload_summary", "workloadSummary", tam_workload_summary)):
                try:
                    for _w in _all_scopes:
                        _, _r = _gql(token, _Q(_name, scope=_scope_arg(_w)))
                        _o = ((_r.get("data") or {}).get(_key)) if isinstance(_r, dict) else None
                        if _o:
                            _out.append(_o)
                            break
                    print(f"  [HARVEST] Active IQ {_key}: {'received' if _out else 'not reported for this scope'}", flush=True)
                except Exception as e:
                    print(f"  [HARVEST] WARNING: {_key} failed: {e}", flush=True)
            return tam_case_summary, tam_risks_count, tam_workload_summary

        def _do_sg_forecast():
            # Active IQ's StorageGRID capacity forecast (sites passing 80% within 3, 6 and 12 months): a list of intervals.
            tam_sg_forecast = []
            try:
                for _w in _all_scopes:
                    _, _r = _gql(token, _Q("sg_capacity_forecast", scope=_scope_arg(_w)))
                    _o = ((_r.get("data") or {}).get("StorageGridCapacityExceededForecast")) if isinstance(_r, dict) else None
                    if _o:
                        tam_sg_forecast = [x for x in _o if isinstance(x, dict)]
                        break
                print(f"  [HARVEST] StorageGRID capacity forecast: {len(tam_sg_forecast)} interval(s)", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: StorageGRID capacity forecast failed: {e}", flush=True)
            return tam_sg_forecast

        def _do_success_plans():
            # ── TAM: Success Plans (real Active IQ CSP data) ──────────────────────
            # Digital Advisor's own Success Plans feature -- confirmed live via
            # GraphQL schema introspection (2026-09-16) that this is a real,
            # queryable AND writable API (successPlan query, createSuccessPlan/
            # updateSuccessPlan mutations), not a workflow-only concept as first
            # assumed when this tab was built. Returned grouped by nagpId/nagpName
            # (NetApp Account Group Profile -- the same per-customer grouping key
            # already harvested onto every system as s.nagpId/nagpName); flattened
            # here into one row per real CustomerSuccessPlan, tagged with its
            # nagpId/nagpName so the UI can show which customer it belongs to
            # even though Active IQ's own scope object may reference a narrower
            # site/cluster. Mutations (create/update) are called directly from the
            # browser via _callAIQMutation, same as risk acknowledgement -- there
            # is no dedicated server-side write endpoint for this.
            tam_success_plans = []
            try:
                print("  [HARVEST] Fetching Success Plans (real Active IQ CSP data)...", flush=True)
                _sp_details, _sp_after, _sp_guard = [], "", 0
                while _sp_guard < 100:   # page with the cursor; was a single page of 200 customers
                    _sp_guard += 1
                    _, sp_resp = _gql(token, _Q("success_plans_page", after=_A("after", _sp_after)))
                    _spd = ((sp_resp.get("data") or {}).get("successPlan") or {}) if isinstance(sp_resp, dict) else {}
                    _sp_pg = _spd.get("details") or []
                    _sp_details.extend(_sp_pg)
                    _spc = _spd.get("cursor") or ""
                    if not _sp_pg or not _spc or _spc == _sp_after:
                        break
                    _sp_after = _spc
                for _grp in _sp_details:
                    for _plan in (_grp.get("successPlans") or []):
                        # Older code/UI read a single `tamNotes` string; the API's real field is `notes`
                        # (a list of {name,email,date,message}). Keep both so nothing downstream breaks.
                        _plan["tamNotes"] = "\n".join(n.get("message") or "" for n in (_plan.get("notes") or []) if n)
                        _plan["nagpId"] = _grp.get("nagpId", "")
                        _plan["nagpName"] = _grp.get("nagpName", "")
                        tam_success_plans.append(_plan)
                print(f"  [HARVEST] Success Plans: {len(tam_success_plans)} across {len(_sp_details)} customer(s)", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: Success Plans failed: {e}", flush=True)
            return tam_success_plans

        def _do_os_versions():
            # ── TAM: OS Version Catalog ──
            tam_os_versions = []
            try:
                print("  [HARVEST] Fetching OS version catalog...", flush=True)
                tam_os_versions, _osv_after, _osv_guard = [], "", 0
                while _osv_guard < 100:   # page with the cursor; was one page of 500
                    _osv_guard += 1
                    _, osv_resp = _gql(token, _Q("os_versions_page", after=_A("after", _osv_after)))
                    _osvd = ((osv_resp.get("data") or {}).get("osVersions") or {}) if isinstance(osv_resp, dict) else {}
                    _osv_pg = _osvd.get("osVersions") or []
                    tam_os_versions.extend(_osv_pg)
                    _osvc = _osvd.get("cursor") or ""
                    if len(_osv_pg) < 500 or not _osvc or _osvc == _osv_after:
                        break
                    _osv_after = _osvc
                print(f"  [HARVEST] OS versions: {len(tam_os_versions)}", flush=True)

                # ── Fill gaps: query specifically for fleet OS versions not in first page ──
                _cached_versions = set(v.get("osVersion", "") for v in tam_os_versions)
                _fleet_versions = set()
                for _s in all_systems:
                    _osv_str = _s.get("osVersion") or ""
                    if _osv_str:
                        _fleet_versions.add(_osv_str)
                _missing = sorted(_fleet_versions - _cached_versions)
                if _missing:
                    # Query in batches of 50
                    _extra_count = 0
                    for _i in range(0, len(_missing), 50):
                        _batch = _missing[_i:_i+50]
                        _ver_list = json.dumps(_batch)
                        _, _extra_resp = _gql(token, _Q("os_versions_by_name", versions=_ver_list))
                        _extra_versions = ((_extra_resp.get("data") or {}).get("osVersions", {}).get("osVersions")) or [] if isinstance(_extra_resp, dict) else []
                        tam_os_versions.extend(_extra_versions)
                        _extra_count += len(_extra_versions)
                    if _extra_count:
                        print(f"  [HARVEST] OS versions (fleet-targeted): +{_extra_count} for {len(_missing)} fleet versions", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: OS versions failed: {e}", flush=True)
            return tam_os_versions

        def _do_renewals():
            # ── TAM: Contract Renewals with Lifecycle Events ──
            tam_renewals = []
            try:
                print("  [HARVEST] Fetching contract renewals...", flush=True)
                _ren_seen = set()
                for _w in _all_scopes:
                  # page through the whole result (the query returns a totalCount and an `after` cursor); it used to stop at the first 200
                  _after, _got, _guard = "", 0, 0
                  while _guard < 200:
                    _guard += 1
                    _, ren_resp = _gql(token, _Q("contract_renewals_page", after=_A("after", _after), scope=_scope_arg(_w)))
                    _rc = (((ren_resp.get("data") or {}).get("systemContractRenewals")) or {}) if isinstance(ren_resp, dict) else {}
                    _page = _rc.get("systems") or []
                    for _rs in _page:
                      if _rs.get("serialNumber") not in _ren_seen:
                        _ren_seen.add(_rs.get("serialNumber")); tam_renewals.append(_rs)
                    _got += len(_page)
                    _cur = _rc.get("cursor") or ""
                    if not _page or not _cur or _cur == _after or _got >= int(_rc.get("totalCount") or 0):
                      break
                    _after = _cur
                # .get("systemContractRenewals", {}) only applies its default when the key
                # is MISSING — GraphQL can return {"data": {"systemContractRenewals": null}}
                # (e.g. no privilege/no systems in scope), where the key exists with value
                # None, crashing the chained .get("systems") call. Use "or {}" instead.
                print(f"  [HARVEST] Renewals with lifecycle events: {len(tam_renewals)}", flush=True)
            except Exception as e:
                print(f"  [HARVEST] WARNING: Contract renewals failed: {e}", flush=True)
            return tam_renewals

        with ThreadPoolExecutor(max_workers=10, thread_name_prefix='aiq-tam') as _tam_pool:
            _fut_customers = _tam_pool.submit(_do_customers)
            _fut_recs = _tam_pool.submit(_do_recommendations)
            _fut_sites = _tam_pool.submit(_do_sites)
            _fut_sust = _tam_pool.submit(_do_sustainability)
            _fut_hs = _tam_pool.submit(_do_official_health_score)
            _fut_crw = _tam_pool.submit(_do_case_risk_workload_summary)
            _fut_sgf = _tam_pool.submit(_do_sg_forecast)
            _fut_sp = _tam_pool.submit(_do_success_plans)
            _fut_osv = _tam_pool.submit(_do_os_versions)
            _fut_ren = _tam_pool.submit(_do_renewals)
            customers = _fut_customers.result()
            tam_recommendations = _fut_recs.result()
            tam_sites = _fut_sites.result()
            tam_sustainability = _fut_sust.result()
            tam_official_health_score = _fut_hs.result()
            tam_case_summary, tam_risks_count, tam_workload_summary = _fut_crw.result()
            tam_sg_forecast = _fut_sgf.result()
            tam_success_plans = _fut_sp.result()
            tam_os_versions = _fut_osv.result()
            tam_renewals = _fut_ren.result()

        # 9. Build risksBySerial lookup from riskInstances
        risks_by_serial = {}
        for ri in all_risk_instances:
            ri_sys = ri.get("system") or {}
            serial = ri_sys.get("serialNumber")
            if serial:
                risk_entry = dict(ri.get("risk") or {})
                risk_entry["systemRiskDetail"] = ri.get("systemRiskDetail", "")
                risk_entry["acknowledgement"] = ri.get("riskAcknowledgementInfo")
                risk_entry["riskTriggeredDate"] = ri.get("riskTriggeredDate") or ""        # when Active IQ first raised this risk on the system
                risk_entry["riskLastTriggeredDate"] = ri.get("riskLastTriggeredDate") or ""
                risk_entry["fixedVersions"] = ri.get("fixedVersions") or []
                risk_entry["affectedObjects"] = [str(o.get("name")) for o in (ri.get("affectedObjects") or []) if isinstance(o, dict) and o.get("name")][:200]   # run-time, the customer's own objects
                risk_entry["systemManagerURL"] = ri.get("systemManagerURL") or ""
                risks_by_serial.setdefault(serial, []).append(risk_entry)

        # 9b. Cross-reference acknowledged risks against the CISA KEV catalog —
        # flags cases where a TAM acknowledged (accepted/deferred) a risk that
        # has since been added to CISA's Known Exploited Vulnerabilities list,
        # meaning it's now under active real-world exploitation. This is a
        # meaningful escalation signal no other view in the tool surfaces.
        acknowledged_risks_now_exploited = _check_acknowledged_risks_vs_kev(risks_by_serial)

        # 10. Build casesBySerial lookup from cases
        cases_by_serial = {}
        _cases_no_serial = 0
        for c in all_cases:
            c_sys = c.get("system") or {}
            serial = c_sys.get("serialNumber")
            if serial:
                cases_by_serial.setdefault(serial, []).append(c)
            else:
                _cases_no_serial += 1
        _cases_matched = sum(len(v) for v in cases_by_serial.values())
        print(f"  [HARVEST] Cases by serial: {len(cases_by_serial)} unique serials, "
              f"{_cases_matched} matched, {_cases_no_serial} without serial", flush=True)
        if cases_by_serial:
            _sample = list(cases_by_serial.items())[:3]
            for _sk, _sv in _sample:
                print(f"    Serial {_sk}: {len(_sv)} case(s)", flush=True)

        # 11. Build unique risks list (deduplicated by riskId)
        unique_risks = {}
        for ri in all_risk_instances:
            r = ri.get("risk") or {}
            rid = r.get("riskId")
            if rid and rid not in unique_risks:
                unique_risks[rid] = r
        # Risk metadata (what kind of change fixes each risk, and whether it is disruptive) merged onto the unique risks
        try:
            _rids = sorted(unique_risks)
            _meta_n = 0
            for _i in range(0, len(_rids), 100):
                _, _mr = _gql(token, _Q("risk_metadata_page", risk_ids=json.dumps(_rids[_i:_i + 100])))
                for _m in ((((_mr.get("data") or {}).get("riskMeta") or {}).get("riskMetadata")) or []) if isinstance(_mr, dict) else []:
                    _r = unique_risks.get(_m.get("riskId"))
                    if _r is not None:
                        _r["fixAction"] = _m.get("mitigationAction")
                        _r["fixActionSub"] = _m.get("mitigationActionSub")
                        _r["fixCategory"] = _m.get("mitigationCategory")
                        _r["isPublic"] = _m.get("isPublic")
                        _r["playbook"] = _m.get("playbook")
                        _r["hasFixit"] = bool(_m.get("hasUMFixit") or _m.get("hasCloudManagerFixit"))
                        _r["burtReferences"] = _m.get("burtReferences") or []
                        _meta_n += 1
            for _lst in risks_by_serial.values():
                for _e in _lst:
                    _src = unique_risks.get(_e.get("riskId")) or {}
                    if _src.get("fixAction"):
                        for _k in ("fixAction", "fixActionSub", "fixCategory", "isPublic", "playbook", "hasFixit", "burtReferences"):
                            _e[_k] = _src.get(_k)
            print(f"  [HARVEST] Risk metadata merged for {_meta_n} of {len(_rids)} unique risks", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: risk metadata fetch failed: {_e}", flush=True)
        all_risks = list(unique_risks.values())

        # 12. Build cluster lookup + serial→cluster reverse map
        cluster_map = {}
        serial_to_cluster = {}
        serial_to_cluster_cap = {}
        serial_to_cluster_sm = {}   # serial → snapMirror relationship count
        serial_to_cluster_ha = {}   # serial → HA configured flag
        serial_to_cluster_mgmt = {}  # serial → {apps, vmware, blueXp} from the cluster
        serial_to_cluster_switches = {}  # serial → switches list from cluster
        serial_to_cluster_bridges = {}   # serial → FC-to-SAS bridges list from cluster (MetroCluster FC / SAS shelves)
        serial_to_cluster_shelves = {}   # serial → shelves list from cluster
        serial_to_cluster_vservers = {}  # serial → vservers list from cluster
        for cl in all_clusters:
            cl_id = cl.get("id") or cl.get("name")
            cl_name = cl.get("name", "")
            if cl_id:
                cluster_map[cl_id] = cl
            cl_systems = cl.get("systems") or []
            cap = cl.get("capacity") or {}
            phys = cap.get("physical") or {}
            logical = cap.get("logical") or {}
            # Note: ClusterCapacity GQL type does NOT support efficiency sub-fields.
            # Efficiency data is only available from the system-level ONTAP inline fragment.
            # Divide capacity by node count to produce per-node fallback values.
            _n_nodes = max(len(cl_systems), 1)
            cap_data = {
                "physicalUsedTB": round((phys.get("usedKiB") or 0) / (1024**3) / _n_nodes, 2),
                "rawCapacityTB": round((phys.get("rawMarketingKiB") or 0) / (1024**3) / _n_nodes, 2),
                "logicalUsedTB": round((logical.get("usedKiB") or 0) / (1024**3) / _n_nodes, 2),
                "physicalUsedNoSnapsTB": round((phys.get("usedWithoutSnapshotsKiB") or 0) / (1024**3) / _n_nodes, 2),
                "logicalUsedNoSnapsTB": round((logical.get("usedWithoutSnapshotsClonesKiB") or 0) / (1024**3) / _n_nodes, 2),
                "usableCapacityTB": round((phys.get("usablePerformanceTierKiB") or phys.get("rawMarketingKiB") or 0) / (1024**3) / _n_nodes, 2),
                "qoqUtilizationPct": phys.get("qoqUtilizationPercentage") or 0,
                "yoyUtilizationPct": phys.get("yoyUtilizationPercentage") or 0,
                "capacityReportedOn": (cap.get("reportedOn") or "")[:10],
                # Monthly history for chart: list of {month, usedKiB, rawKiB}
                "monthlyCapacity": [
                    {
                        "month": m.get("month", ""),
                        "usedTB": round(((m.get("physical") or {}).get("usedKiB") or 0) / (1024**3) / _n_nodes, 3),
                        "rawTB": round(((m.get("physical") or {}).get("rawMarketingKiB") or 0) / (1024**3) / _n_nodes, 2),
                        "qoqPct": (m.get("physical") or {}).get("qoqUtilizationPercentage") or None,
                    }
                    for m in (cl.get("monthlyCapacity") or [])
                ],
            }
            sm_count = ((cl.get("snapMirrorRelationships") or {}).get("totalCount")) or 0
            # isHAConfigured from the API is unreliable — it can return null/false
            # even for multi-node clusters. Any ONTAP cluster with 2+ nodes is
            # inherently an HA pair, so infer HA from node count as a fallback.
            is_ha = cl.get("isHAConfigured")
            if not is_ha and len(cl_systems) >= 2:
                is_ha = True
            cl_os = cl.get("osVersion", "")
            cl_rec = ((cl.get("osRecommendation") or {}).get("recommendedVersion")) or ""
            cl_switches = cl.get("switches") or []
            cl_bridges = cl.get("bridges") or []
            cl_shelves = cl.get("shelves") or []
            cl_vservers = cl.get("vservers") or []
            # Compute SVM counts from vservers type field
            _data_svm_count = sum(1 for v in cl_vservers if (v.get("type") or "").upper() == "DATA")
            _node_svm_count = sum(1 for v in cl_vservers if (v.get("type") or "").upper() == "NODE")
            for cs in cl_systems:
                cs_serial = cs.get("serialNumber")
                if cs_serial:
                    serial_to_cluster[cs_serial] = cl_name
                    serial_to_cluster_cap[cs_serial] = cap_data
                    serial_to_cluster_sm[cs_serial] = sm_count
                    serial_to_cluster_ha[cs_serial] = is_ha
                    if cl.get("applications") is not None or cl.get("vmwareFlag") is not None or cl.get("isBlueXpConnected") is not None:
                        serial_to_cluster_mgmt[cs_serial] = {
                            "apps": [{"name": a.get("name"), "version": a.get("version"), "url": a.get("url"), "lastCheckin": (a.get("lastCheckin") or "")[:10], "added": (a.get("dateAdded") or "")[:10]}
                                     for a in (cl.get("applications") or []) if isinstance(a, dict)],
                            "vmware": cl.get("vmwareFlag"), "blueXp": cl.get("isBlueXpConnected")}
                    serial_to_cluster_switches[cs_serial] = cl_switches
                    serial_to_cluster_bridges[cs_serial] = cl_bridges
                    serial_to_cluster_shelves[cs_serial] = cl_shelves
                    serial_to_cluster_vservers[cs_serial] = cl_vservers
                    serial_to_cluster_cap[cs_serial]["dataSvmCount"] = _data_svm_count
                    serial_to_cluster_cap[cs_serial]["nodeSvmCount"] = _node_svm_count
        
        total_sw = sum(len(v) for v in serial_to_cluster_switches.values())
        print(f"  [HARVEST] Switch instances mapped: {total_sw // max(len(serial_to_cluster_switches), 1)} unique across clusters", flush=True)

        # ── ASA r2: real physical/logical/used capacity via the root ONTAPSystemCapacity query --
        # confirmed unused via a live schema-gap check on 2026-11-09. Its own description names "ASA
        # R2 or AFX" explicitly as personas it aggregates capacity for, unlike the embedded
        # systems{}.capacity{physical{...}} field, which is confirmed to come back null for these
        # systems. Without it, ASA r2 systems only ever got the LUN/namespace provisioned-size proxy
        # above, which has no real "used" figure at all. Fetched ONCE PER CLUSTER (not per node,
        # needs serial_to_cluster, which is why this runs here and not with the rest of the ASA r2
        # merge above) and divided by the cluster's own ASA r2 node count, the same way the ONTAP
        # cluster capacity above is divided by _n_nodes: app.js's cluster-row build (_dfRawFromNodes)
        # sums every member node's figure back together, so a per-node call that happens to return
        # the whole cluster's total (plausible: ASA platforms have no per-node-owned aggregates the
        # way classic FAS/AFF do) would double-count a multi-node cluster's capacity -- divide here
        # rather than guess whether the API already partitions it per node.
        try:
            _a2_clusters = {}
            for _a2_serial in _asar2_by_serial:
                _a2_cl = serial_to_cluster.get(_a2_serial)
                if _a2_cl:
                    _a2_clusters.setdefault(_a2_cl, []).append(_a2_serial)
            _sid_by_serial = {_su.get("serialNumber"): _su.get("systemId") for _su in all_systems}
            _a2_cap_n = 0
            for _a2_members in _a2_clusters.values():
                _a2_rep = _a2_members[0]
                _a2_sid = _sid_by_serial.get(_a2_rep)
                if not _a2_sid:
                    continue
                _, _a2c_resp = _gql(token, _Q("asar2_capacity_by_system", serial=_a2_rep, system_id=_a2_sid))
                _a2c = (((_a2c_resp or {}).get("data") or {}).get("ONTAPSystemCapacity") or {})
                _a2c_phys = _a2c.get("physical") or {}
                if not (_a2c_phys.get("rawMarketingKiB") or _a2c_phys.get("usablePerformanceTierKiB") or _a2c_phys.get("usedKiB")):
                    continue
                _a2_n = max(len(_a2_members), 1)
                _a2_per_node = {
                    "usedKiB": (_a2c_phys.get("usedKiB") or 0) / _a2_n,
                    "rawKiB": (_a2c_phys.get("rawMarketingKiB") or 0) / _a2_n,
                    "usableKiB": (_a2c_phys.get("usablePerformanceTierKiB") or _a2c_phys.get("rawMarketingKiB") or 0) / _a2_n,
                    "logicalUsedKiB": ((_a2c.get("logical") or {}).get("usedKiB") or 0) / _a2_n,
                }
                for _a2_m in _a2_members:
                    _asar2_by_serial[_a2_m]["realCapacity"] = _a2_per_node   # same dict object all_systems rows already hold a reference to
                    _a2_cap_n += 1
            if _a2_cap_n:
                print(f"  [HARVEST] ASA r2 real physical capacity (ONTAPSystemCapacity) merged for {_a2_cap_n} systems across {len(_a2_clusters)} cluster(s)", flush=True)
        except Exception as _e:
            print(f"  [HARVEST] WARNING: ASA r2 ONTAPSystemCapacity fetch failed (LUN/namespace-size fallback is used): {_e}", flush=True)

        # ── Load external ground-truth firmware baselines ──
        _baselines_path = os.path.join(os.path.dirname(__file__), "data", "firmware_baselines.json")
        _ext_baselines = {}
        try:
            with open(_baselines_path, "r", encoding="utf-8") as _bl_f:
                _ext_baselines = json.load(_bl_f)
            print(f"  [HARVEST] Loaded firmware baselines from {os.path.basename(_baselines_path)} (updated: {_ext_baselines.get('_lastUpdated', '?')})", flush=True)
        except Exception as _bl_err:
            print(f"  [HARVEST] WARNING: Could not load firmware_baselines.json: {_bl_err}", flush=True)

        # ── Build firmware lookup from osVersions bundled firmware catalog ──
        # Maps (osVersion, modelPrefix) → {spVersion, biosVersion, dqpVersion}
        # Used to derive firmware currency when per-system GQL returns null.
        _fw_by_os_model = {}  # key: (osVersion, model) → {type, version, biosVersion}
        _latest_fw_by_model = {}  # key: model → {type, version, biosVersion} from latest ONTAP
        _dqp_by_os = {}  # key: osVersion → {currentVersion from bundled DQP}
        _drive_fw_by_os = {}  # key: osVersion → {driveModel: version}
        _latest_drive_fw = {}  # key: driveModel → latest recommended version
        _shelf_fw_by_os_module = {}  # key: (osVersion, shelfModuleName) → sysShelfModuleFirmwareVersion
        _latest_shelf_fw_by_module = {}  # key: shelfModuleName → latest recommended version
        for _osv in tam_os_versions:
            _os_ver = _osv.get("osVersion", "")
            if not _os_ver:
                continue
            for _bsf in (_osv.get("bundledSystemFirmwares") or []):
                _sys_model = _bsf.get("systemModel", "")
                _fw_type = _bsf.get("type", "SP")  # SP or BMC
                _fw_ver = _bsf.get("version", "")
                _bios_ver = _bsf.get("biosVersion", "")
                if _sys_model and _fw_ver:
                    _fw_by_os_model[(_os_ver, _sys_model)] = {
                        "type": _fw_type, "version": _fw_ver, "biosVersion": _bios_ver
                    }
                    # Track the latest (last entry wins since osVersions is typically sorted)
                    _latest_fw_by_model[_sys_model] = {
                        "type": _fw_type, "version": _fw_ver, "biosVersion": _bios_ver,
                        "osVersion": _os_ver,
                    }
            # Build bundled drive firmware lookup
            _bdf = _osv.get("bundledDriveFirmwares") or []
            if _bdf:
                _os_drives = {}
                for _d in _bdf:
                    _dm = _d.get("driveModel", "")
                    _dv = _d.get("version", "")
                    if _dm and _dv:
                        _os_drives[_dm] = _dv
                        _latest_drive_fw[_dm] = _dv  # last wins
                if _os_drives:
                    _drive_fw_by_os[_os_ver] = _os_drives
            # Build bundled shelf firmware lookup
            for _bshf in (_osv.get("bundledShelfFirmwares") or []):
                _smod = _bshf.get("shelfModuleName", "")
                _sver = _bshf.get("sysShelfModuleFirmwareVersion", "")
                if _smod and _sver:
                    _shelf_fw_by_os_module[(_os_ver, _smod)] = _sver
                    _latest_shelf_fw_by_module[_smod] = _sver  # last wins
        _fw_derived = 0
        _fw_cmp = {"both": 0, "differ": 0, "ex": []}

        # ── Override firmware baselines with external ground-truth ──
        # The GQL catalog only knows firmware bundled with ONTAP releases.
        # External baselines from firmware_baselines.json represent the actual
        # latest published firmware from NetApp support site / KBs.
        _ext_sp_families = ((_ext_baselines.get("spBmc") or {}).get("families") or [])
        _ext_sp_by_model = ((_ext_baselines.get("spBmc") or {}).get("byModel") or {})
        _ext_shelf_modules = _ext_baselines.get("shelfModules") or {}
        _ext_ontap = _ext_baselines.get("ontap") or {}
        _ext_ontap_by_branch = _ext_ontap.get("latestByBranch") or {}
        _ext_santricity = _ext_baselines.get("santricity") or {}

        def _resolve_ext_sp_bmc(model_name):
            """Resolve SP/BMC version from external baselines using keyword matching."""
            if not model_name:
                return None, None
            model_upper = model_name.upper().replace("-", "").replace(" ", "")
            # Direct lookup by model keyword
            for kw, ver in _ext_sp_by_model.items():
                if kw.startswith("_"):  # skip _comment keys
                    continue
                kw_norm = kw.upper().replace("-", "").replace(" ", "")
                if kw_norm in model_upper or model_upper.startswith(kw_norm):
                    return ver, "external_baseline"
            # Family keyword fallback
            for fam in _ext_sp_families:
                for kw in fam.get("modelKeywords", []):
                    kw_norm = kw.upper().replace("-", "").replace(" ", "")
                    if kw_norm in model_upper:
                        return fam.get("latestKnown", ""), "external_baseline_family"
            return None, None

        def _resolve_ext_ontap_branch(os_version):
            """Find the latest P-release for this system's ONTAP branch."""
            if not os_version or not _ext_ontap_by_branch:
                return None
            import re as _re_br
            # Extract branch: "9.16.1P11" → "9.16.1", "9.8P20" → "9.8"
            m = _re_br.match(r'(\d+\.\d+(?:\.\d+)?)', os_version)
            if m:
                branch = m.group(1)
                return _ext_ontap_by_branch.get(branch)
            return None

        # Override _latest_fw_by_model with external baselines
        _ext_override_count = 0
        for _model_key in list(_latest_fw_by_model.keys()):
            _ext_ver, _ext_src = _resolve_ext_sp_bmc(_model_key)
            if _ext_ver:
                _latest_fw_by_model[_model_key]["version"] = _ext_ver
                _latest_fw_by_model[_model_key]["_source"] = _ext_src
                _ext_override_count += 1
        # Also override shelf module baselines
        for _mod_name, _mod_data in _ext_shelf_modules.items():
            if not isinstance(_mod_data, dict):
                continue
            _rec = _mod_data.get("recommended", "")
            if _rec and _rec != "current":
                _latest_shelf_fw_by_module[_mod_name] = _rec
        if _ext_override_count > 0 or _ext_shelf_modules:
            print(f"  [HARVEST] Applied external baselines: {_ext_override_count} SP/BMC overrides, {len(_ext_shelf_modules)} shelf module baselines", flush=True)

        # Also override drive firmware baselines from external baselines JSON
        _ext_disk_fw = (_ext_baselines.get("diskFirmware") or {}).get("byModel") or {}
        _ext_drive_fw_count = 0
        for _dm, _dv in _ext_disk_fw.items():
            if _dm.startswith("_"):  # skip _comment keys
                continue
            if isinstance(_dv, str) and _dv:
                _latest_drive_fw[_dm] = _dv
                _ext_drive_fw_count += 1
        if _ext_drive_fw_count > 0:
            print(f"  [HARVEST] Applied external drive firmware baselines: {_ext_drive_fw_count} drive models", flush=True)

        # ── Override drive firmware baselines with DQP data (if available) ──
        # The DQP (Disk Qualification Package) contains per-drive-model qualified
        # firmware revisions. When qual_devices_v3.zip or qual_devices.xml is present
        # in the data/ directory, its data overrides the GQL-derived _latest_drive_fw.
        _dqp_override_count = 0
        try:
            import sys as _sys_mod
            _tools_dir = os.path.join(os.path.dirname(__file__), "tools")
            if _tools_dir not in _sys_mod.path:
                _sys_mod.path.insert(0, _tools_dir)
            from dqp_parser import load_dqp_drive_baselines
            _dqp_baselines = load_dqp_drive_baselines(
                data_dir=os.path.join(os.path.dirname(__file__), "data")
            )
            if _dqp_baselines:
                for _dm, _dv in _dqp_baselines.items():
                    _latest_drive_fw[_dm] = _dv
                    _dqp_override_count += 1
                print(f"  [HARVEST] Applied DQP drive firmware baselines: {_dqp_override_count} drive models", flush=True)
        except ImportError:
            pass  # dqp_parser not available — skip silently
        except Exception as _dqp_err:
            print(f"  [HARVEST] DQP load warning: {_dqp_err}", flush=True)

        # ── Auto-discover drive firmware baselines from the fleet itself ──
        # For any drive model not yet in _latest_drive_fw, use the highest firmware
        # version seen across the fleet as a best-effort recommendation.
        _fleet_drive_models = {}  # model → {fw_version: count}
        for s in all_systems:
            for _shelf in (s.get("shelves") or []):
                for _drv in ((_shelf.get("drives") or {}).get("drives") or []):
                    _dm = ((_drv.get("hardwareModel") or {}).get("name") or "").strip()
                    _dfw = (_drv.get("firmwareRevision") or "").strip()
                    if _dm and _dfw and _dfw != "Unknown":
                        if _dm not in _fleet_drive_models:
                            _fleet_drive_models[_dm] = {}
                        _fleet_drive_models[_dm][_dfw] = _fleet_drive_models[_dm].get(_dfw, 0) + 1
        _auto_discovered = 0
        for _dm, _fw_counts in _fleet_drive_models.items():
            if _dm not in _latest_drive_fw:
                # Use the most common firmware version (or highest if tied) as baseline
                _best_fw = max(_fw_counts.keys(), key=lambda v: (_fw_counts[v], v))
                _latest_drive_fw[_dm] = _best_fw
                _auto_discovered += 1
        if _auto_discovered > 0:
            print(f"  [HARVEST] Auto-discovered drive firmware baselines from fleet: {_auto_discovered} models", flush=True)

        # 13. Build final systems output (with full TAM enrichment)
        systems_out = []
        for s in all_systems:
            cust = s.get("customer") or {}
            site = s.get("site") or {}
            hw = s.get("hardwareModel") or {}
            contact = s.get("contactPerson") or {}
            contract = s.get("contract") or {}
            asup = s.get("latestAsup") or {}
            # Active IQ's `latestAsup` frequently has subject/type/isManual as null even
            # when receivedDate/asupId are populated — the same data (correctly filled in)
            # is present in the `autoSupports` history list. Fall back to the most recent
            # history entry (matched by asupId when possible) for those specific fields.
            if not asup.get("subject") or not asup.get("type") or asup.get("isManual") is None:
                _asup_hist = s.get("autoSupports") or []
                _asup_match = next((a for a in _asup_hist if a.get("asupId") == asup.get("asupId")), None) \
                    or (_asup_hist[0] if _asup_hist else None)
                if _asup_match:
                    asup = dict(asup)
                    for _k in ("subject", "type", "isManual"):
                        if asup.get(_k) is None or asup.get(_k) == "":
                            asup[_k] = _asup_match.get(_k)
            # Active IQ's `latestAsup` is not always the newest AutoSupport the system sent: it often points to a regular (weekly) one while newer
            # management-log, performance, user-triggered or E-Series messages have arrived since (median 9 days newer on a real fleet). A system that
            # sends any AutoSupport is sending, so the newest message of any type is what counts; the regular one is kept as latestRegularAsupDate.
            _asup_regular_date = asup.get("receivedDate") or asup.get("generatedDate") or ""
            _asup_all = [a for a in ([asup] + list(s.get("latestAsupOfEachType") or []) + list(s.get("autoSupports") or []))
                         if isinstance(a, dict) and (a.get("receivedDate") or a.get("generatedDate"))]
            if _asup_all:
                asup = max(_asup_all, key=lambda a: a.get("receivedDate") or a.get("generatedDate") or "")
            nagp = s.get("nagp") or {}
            sr = s.get("salesRepresentative") or {}
            # Contact roles: Active IQ deprecated `csm` in favour of retentionSpecialist and solutionEngineerSpecialist.
            # The new roles are preferred; csm stays as the fallback (still requested), so csmName/csmEmail keep working.
            re_d = s.get("retentionSpecialist") or {}
            se_d = s.get("solutionEngineerSpecialist") or {}
            csm_d = se_d if se_d.get("name") else (re_d if re_d.get("name") else (s.get("csm") or {}))
            sam_d = s.get("sam") or {}
            gard = s.get("gard") or {}
            asp = s.get("authorizedSupportPartner") or {}
            dp = s.get("domesticParent") or {}
            asup_cfg = s.get("autoSupportConfig") or {}
            sv = s.get("softwareVersion") or {}
            evd = sv.get("endOfVersionDetails") or {}
            eos = s.get("endOfSupport") or {}
            srd = s.get("swRecommendationDetails") or {}
            cap = s.get("capacity") or {}
            cap_phys = cap.get("physical") or {}
            cap_eff = cap.get("efficiency") or {}
            serial = s.get("serialNumber", "")

            cl_name = serial_to_cluster.get(serial, "")
            # Fallback: derive cluster name from hostname by stripping node suffix
            # e.g. "EXAMPLE-CLUSTER" → "EXAMPLE-CLUSTER", "FAS8300-node2" → "FAS8300"
            if not cl_name:
                _hn = s.get("hostName", "") or ""
                cl_name = re.sub(r'[-_](?:0[1-9]|node\d+|n\d+)$', '', _hn, flags=re.IGNORECASE)
            cl_cap = serial_to_cluster_cap.get(serial, {})

            # Extract switches from port connectivity (device names + port types)
            # _sys_is_mcc: real harvested isMetroCluster flag for the parent system —
            # used to flag which of this system's switches sit on a MetroCluster ISL
            # so the Switch Validation UI can apply MC-specific ISL requirement
            # context (TR-published distance/packet-loss/jitter/MTU limits) instead
            # of generic cluster-interconnect validation. This is NOT derived from a
            # guessed switch "role" enum value (unconfirmed against live Active IQ
            # data) — it only uses the confirmed-real per-system isMetroCluster field.
            _sys_is_mcc = bool(s.get("isMetroCluster"))
            # Port-interface-derived connectivity (which local port this system's node
            # cables into, at what speed/state) and cluster.switches (CSHM-monitored
            # model/firmware/RCF/support-contract data) describe the SAME physical
            # switches from two different Active IQ fields, keyed by device name only
            # loosely -- cluster.switches' deviceName can carry a parenthetical serial
            # suffix ("LEAF-1001(FDO22452V0T)") the port-interface's connectedDevice
            # never has. Normalize both for matching so a switch reported by both
            # sources becomes ONE row carrying both port-cabling detail and CSHM
            # model/firmware/status, instead of two rows in the same list -- one
            # "thin" (no model/firmware/status at all) and one "rich" -- which is what
            # was actually happening (no cross-source dedup existed) and is almost
            # certainly the "flaky/thin reporting" a user sees in the switch table.
            def _sw_norm(name):
                return re.sub(r'\s*\([^)]*\)\s*$', '', str(name or '')).strip().lower()

            switches = []
            seen_devs = set()
            conn_by_dev = {}  # normalized device name -> connectivity dict
            pi = s.get("portInterface") or {}
            all_ports = list(pi.get("onboardPorts") or [])
            for card in (pi.get("adapterCards") or []):
                all_ports.extend(card.get("ports") or [])
            for p in all_ports:
                dev = p.get("connectedDevice", "")
                if dev and dev not in seen_devs:
                    seen_devs.add(dev)
                    pt = (p.get("portType") or "").lower()
                    sw_type = "Data"
                    if "cluster" in pt: sw_type = "Cluster Interconnect"
                    elif "intercluster" in pt: sw_type = "Intercluster"
                    conn_by_dev[_sw_norm(dev)] = {
                        "deviceName": dev, "type": sw_type,
                        "connectedPort": p.get("connectedPort", ""),
                        "portSpeed": p.get("portSpeed", ""),
                        "portState": p.get("portState", ""),
                        "sourcePort": p.get("portName", ""),
                        "mcContext": _sys_is_mcc,
                    }
            matched_conn_devs = set()

            # Merge cluster-level switches (with model, firmware, validation data)
            #
            # Active IQ's own cluster.switches field can report the SAME physical
            # switch twice under two different device-name suffixes from two
            # different discovery paths -- e.g. "SA-OOB-...corp (d4:2c:44:af:0e:53)"
            # (MAC-suffixed) and "SA-OOB-...corp(FOC2039R176)" (serial-suffixed),
            # each with its own IP and firmware-string phrasing. This is NOT a
            # cross-source (portInterface vs cluster.switches) issue -- it happens
            # within cluster.switches alone, and was very likely the dominant cause
            # of "flaky/thin" duplicate-looking switch rows (confirmed live: 14
            # such pairs in one account's harvest). Dedup by normalized device name,
            # keeping whichever duplicate Active IQ actually monitors (isMonitored
            # =True beats False; a real model beats "OTHER"/blank; a non-empty
            # firmware string beats an empty one) rather than showing both.
            cl_switches_raw = serial_to_cluster_switches.get(serial, [])
            _by_norm = {}
            for _csw in cl_switches_raw:
                _key = _sw_norm(_csw.get("deviceName") or "")
                if not _key:
                    continue
                _prev = _by_norm.get(_key)
                if _prev is None:
                    _by_norm[_key] = _csw
                    continue
                _prev_mon, _cur_mon = _prev.get("isMonitored", False), _csw.get("isMonitored", False)
                if _cur_mon and not _prev_mon:
                    _by_norm[_key] = _csw
                elif _cur_mon == _prev_mon:
                    _prev_model = (_prev.get("model") or "").upper()
                    _cur_model = (_csw.get("model") or "").upper()
                    _prev_has_model = _prev_model not in ("", "OTHER")
                    _cur_has_model = _cur_model not in ("", "OTHER")
                    if _cur_has_model and not _prev_has_model:
                        _by_norm[_key] = _csw
                    elif _cur_has_model == _prev_has_model:
                        _prev_fw = ((_prev.get("versionInfo") or {}).get("fwVersion") or "")
                        _cur_fw = ((_csw.get("versionInfo") or {}).get("fwVersion") or "")
                        if len(_cur_fw) > len(_prev_fw):
                            _by_norm[_key] = _csw
            cl_switches = list(_by_norm.values())
            for csw in cl_switches:
                sw_serial = csw.get("switchSerialNumber", "") or ""
                vi = csw.get("versionInfo") or {}
                fw = vi.get("fwVersion", "") or ""
                rcf = vi.get("rcfVersion", "") or ""
                is_monitored  = csw.get("isMonitored", False)
                is_discovered = csw.get("isDiscovered", False)
                sw_model  = csw.get("model")  or ""
                sw_vendor = csw.get("vendor") or ""
                sw_name   = csw.get("deviceName") or ""
                sw_ip     = csw.get("ipAddress") or ""
                # `network` is a real enum (CLUSTER_NETWORK/MANAGEMENT_NETWORK/
                # STORAGE_NETWORK/OTHER) -- more reliable than the free-text `role`
                # field, which is nullable and vendor-supplied. Prefer it; fall back
                # to `role`, then the same default as before.
                _NETWORK_LABELS = {"CLUSTER_NETWORK": "Cluster Interconnect", "MANAGEMENT_NETWORK": "Management",
                                    "STORAGE_NETWORK": "Storage/Data", "OTHER": ""}
                sw_role = _NETWORK_LABELS.get(csw.get("network") or "", "") or csw.get("role") or "Cluster Interconnect"

                # Support contract (start/end date, offer description) -- fetched but
                # never surfaced before; feeds EOS/warranty tracking the same as every
                # other hardware component's contract data.
                _contracts = csw.get("supportContract") or []
                _active_contract = None
                for _c in _contracts:
                    _end = _c.get("endDate")
                    if _end and (not _active_contract or _end > (_active_contract.get("endDate") or "")):
                        _active_contract = _c
                sw_contract_end = (_active_contract or {}).get("endDate") or ""
                sw_contract_start = (_active_contract or {}).get("startDate") or ""
                sw_contract_desc = (_active_contract or {}).get("offerDescription") or ""

                # Merge in this switch's local port-cabling detail (which of this
                # system's node ports it's connected to, at what speed) if the same
                # physical switch was also seen via portInterface connectivity --
                # see conn_by_dev / _sw_norm above. Without this, the switch would
                # appear TWICE: once here with no port info, once from conn_by_dev
                # with no model/firmware/status.
                _conn = conn_by_dev.get(_sw_norm(sw_name))
                if _conn:
                    matched_conn_devs.add(_sw_norm(sw_name))

                # ── Infer model from device name, then firmware string, when AIQ
                # returns OTHER / blank ── Typical names: "zaDEL-DC1-LEAF-1001
                # (FDO22452V0T)", "Nexus3132Q-V". A hostname often gives no hint at
                # all (e.g. "SA-OOB-EXAMPLE-SYSTEM") while the firmware STRING nearly
                # always names the real platform ("Cisco NX-OS(tm) n6000, Software
                # (n6000-uk9)...") -- checked second, only when the device name
                # itself matched nothing, so a confident name-based match still wins.
                if not sw_model or sw_model.upper() == "OTHER":
                    dn_lower = sw_name.lower()
                    fw_lower = fw.lower()
                    if any(x in dn_lower for x in ("nexus 9", "nexus9", "n9k", "93", "9336", "9364", "9332")):
                        sw_model = "Cisco Nexus 9k"
                    elif any(x in dn_lower for x in ("nexus 3", "nexus3", "n3k", "3132", "3064", "3548")):
                        sw_model = "Cisco Nexus 3k"
                    elif any(x in dn_lower for x in ("mds", "cisco mds")):
                        sw_model = "Cisco MDS"
                    elif any(x in dn_lower for x in ("sn2100", "nvidia", "cumulus")):
                        sw_model = "NVIDIA SN2100"
                    elif any(x in dn_lower for x in ("bes-53248", "bes53248", "efos", "broadcom")):
                        sw_model = "Broadcom BES-53248"
                    elif any(x in dn_lower for x in ("g620", "g630", "g720", "brocade", "fos")):
                        sw_model = "Brocade FC Switch"
                    elif any(x in fw_lower for x in ("n9k", "nexus 9", " n9000")):
                        sw_model = "Cisco Nexus 9k"
                    elif any(x in fw_lower for x in ("n6000", "nexus 6")):
                        sw_model = "Cisco Nexus 6k"
                    elif any(x in fw_lower for x in ("n5000", "nexus 5")):
                        sw_model = "Cisco Nexus 5k"
                    elif any(x in fw_lower for x in ("n3k", "nexus 3", " n3000")):
                        sw_model = "Cisco Nexus 3k"
                    elif "mds" in fw_lower:
                        sw_model = "Cisco MDS"
                    elif "cumulus" in fw_lower:
                        sw_model = "NVIDIA SN2100"
                    elif "fabric os" in fw_lower or "fos" in fw_lower:
                        sw_model = "Brocade FC Switch"
                    elif "cisco" in fw_lower:
                        sw_model = "Cisco (model not identified)"
                    elif "huawei" in fw_lower:
                        # e.g. "Huawei Switch\nHuawei YunShan OS\nVersion 1.22.1.1 (S5700 V600R022C10SPC500)"
                        _m = re.search(r'\b(S\d{3,5}|CE\d{3,5}|AR\d{3,5})\b', fw)
                        sw_model = "Huawei " + _m.group(1) if _m else "Huawei Switch"
                    elif "aruba" in fw_lower:
                        # e.g. "Aruba JL256A 2930F-48G-PoE+-4SFP+ Switch, revision ..."
                        _m = re.search(r'\b(JL\d{3,5}A)\b', fw)
                        sw_model = "Aruba " + _m.group(1) if _m else "Aruba Switch"
                    elif fw_lower.startswith("hp ") or " hp " in fw_lower or fw_lower.startswith("hpe "):
                        # e.g. "HP J9146A 2910al-24G-PoE Switch, revision ...", "HP J9850A Switch 5406Rzl2, ..."
                        _m = re.search(r'\b(J\d{3,5}[A-Z]?)\b', fw)
                        sw_model = "HP " + _m.group(1) if _m else "HP Switch"
                    elif fw_lower.startswith("usw-") or "unifi" in fw_lower:
                        # e.g. "USW-Pro-48-PoE, 7.5.15.17146, Linux 3.6.5"
                        sw_model = "Ubiquiti " + fw.split(",")[0].strip()
                    elif sw_vendor:
                        sw_model = sw_vendor
                    # Still nothing — use the device name (already the most descriptive thing we have)
                    if not sw_model:
                        sw_model = sw_name or "Unknown Switch"

                # ── Status / validation ──────────────────────────────────────────
                status = "Optimal"
                if not is_monitored and not is_discovered:
                    status = "Unknown"
                    validation = (f"Switch '{sw_name}' (IP: {sw_ip}) was not discovered or monitored by Active IQ. "
                                  f"Verify CSHM is configured and the switch is reachable.")
                elif not is_monitored:
                    status = "Warning"
                    validation = (f"Switch '{sw_name}' is discovered but not actively monitored by CSHM. "
                                  f"Enable CSHM health monitoring for proactive alerting and firmware recommendations.")
                elif csw.get("model", "").upper() in ("OTHER", "") or not csw.get("model"):
                    status = "Warning"
                    validation = (f"Switch '{sw_name}' (IP: {sw_ip}) is monitored but its model is not recognized "
                                  f"by Active IQ. Verify IMT compatibility and confirm CSHM switch-type mapping.")
                else:
                    validation = f"Switch '{sw_name}' firmware validated by Active IQ CSHM."

                # Active IQ's rcfVersion field is sometimes a literal placeholder
                # sentence -- "No RCF version found." -- instead of null/empty when
                # it has no published reference config for a switch (confirmed live
                # on Cumulus Linux/NVIDIA MetroCluster ISL switches). Treated as a
                # real version string, this produced "Target: No RCF version found."
                # and a false "RCF Mismatch" warning on switches Active IQ never
                # actually assessed. Normalize any such placeholder to "no data",
                # same as a genuinely blank field.
                if rcf and ("no rcf" in rcf.lower() or "not found" in rcf.lower() or "n/a" == rcf.strip().lower()):
                    rcf = ""

                # ── targetFirmware: only use RCF if it differs from current fw ──
                # When rcf == fw (or rcf is blank) the API has no upgrade recommendation
                target_fw = rcf if (rcf and rcf != fw) else ""

                # ── RCF (Reference Configuration File) compliance ──────────────
                # rcfVersion is harvested and already used to compute target_fw
                # above, but was never surfaced as its own explicit signal — a
                # switch running the wrong RCF is a real compliance gap distinct
                # from "firmware is outdated". True = current fw matches the RCF
                # NetApp has on file; False = a mismatch was detected; None =
                # Active IQ hasn't reported an RCF version for this switch at all
                # (can't assess compliance, not the same as "non-compliant").
                if not rcf:
                    rcf_compliant = None
                else:
                    rcf_compliant = (rcf == fw)

                switches.append({
                    "type":              sw_role,
                    "model":             sw_model,
                    "serialNumber":      sw_serial if sw_serial else "Not available",
                    "firmware":          fw  if fw  else "Not reported",
                    "targetFirmware":    target_fw,   # "" → UI shows "N/A"
                    "rcfVersion":        rcf if rcf else "",
                    "rcfCompliant":      rcf_compliant,
                    "status":            status,
                    "ipAddress":         sw_ip,
                    "validationDetails": validation,
                    "deviceName":        sw_name,
                    "vendor":            sw_vendor,
                    "isMonitored":       is_monitored,
                    "isDiscovered":      is_discovered,
                    "mcContext":         _sys_is_mcc,
                    "supportContractEnd":   sw_contract_end,
                    "supportContractStart": sw_contract_start,
                    "supportContractDesc":  sw_contract_desc,
                    "snmpVersion":       (csw.get("snmpConfiguration") or {}).get("version") or "",   # SNMPV1 / SNMPV2C / SNMPV3
                    "connectedPort":     (_conn or {}).get("connectedPort", ""),
                    "portSpeed":         (_conn or {}).get("portSpeed", ""),
                    "portState":         (_conn or {}).get("portState", ""),
                    "sourcePort":        (_conn or {}).get("sourcePort", ""),
                })

            # Any switch seen via port connectivity but never reported by
            # cluster.switches at all (not a merge -- genuinely no CSHM data for it)
            # is still surfaced, clearly as a thin/connectivity-only row rather than
            # silently dropped -- but only ONE such row per device now, not one from
            # every code path that happens to see it.
            for _norm, _conn in conn_by_dev.items():
                if _norm in matched_conn_devs:
                    continue
                switches.append({
                    "type": _conn["type"], "model": "", "serialNumber": "Not available",
                    "firmware": "Not reported", "targetFirmware": "", "rcfVersion": "", "rcfCompliant": None,
                    "status": "Unknown",
                    "validationDetails": f"Switch '{_conn['deviceName']}' was seen only via local port connectivity, "
                                          f"not in Active IQ's CSHM-monitored switch inventory -- no model, firmware, "
                                          f"or health data is available for it.",
                    "ipAddress": "", "deviceName": _conn["deviceName"], "vendor": "",
                    "isMonitored": False, "isDiscovered": False, "mcContext": _sys_is_mcc,
                    "supportContractEnd": "", "supportContractStart": "", "supportContractDesc": "", "snmpVersion": "",
                    "connectedPort": _conn.get("connectedPort", ""), "portSpeed": _conn.get("portSpeed", ""),
                    "portState": _conn.get("portState", ""), "sourcePort": _conn.get("sourcePort", ""),
                })

            # Merge cluster-level shelves
            cl_shelves = serial_to_cluster_shelves.get(serial, [])
            shelves_out = s.get("shelves") or []
            seen_shelf_sns = {sh.get("serialNumber") for sh in shelves_out if sh.get("serialNumber")}
            for csh in cl_shelves:
                csh_sn = csh.get("serialNumber", "")
                if csh_sn in seen_shelf_sns:
                    continue  # don't duplicate per-system shelves
                seen_shelf_sns.add(csh_sn)
                hm = csh.get("hardwareModel") or {}
                mmhm = csh.get("moduleHardwareModel") or {}
                drives_raw = csh.get("drives") or {}
                shelves_out.append({
                    "serialNumber": csh_sn,
                    "shelfId": csh.get("shelfId", ""),
                    "model": hm.get("name", ""),
                    "hardwareModel": {"name": hm.get("name", ""), "endOfAvailability": hm.get("endOfAvailability", ""), "endOfHwSupport": hm.get("endOfHwSupport", "")},
                    "endOfAvailability": hm.get("endOfAvailability", ""),
                    "endOfHwSupport": hm.get("endOfHwSupport", ""),
                    "moduleHardwareModel": {"name": mmhm.get("name", "")},
                    "drives": drives_raw,
                })

            # FC-to-SAS bridges (ATTO FibreBridge) -- only ever reported at cluster level, same as shelves and
            # switches above. MetroCluster FC configurations and SAS-attached shelf stacks depend on these.
            bridges_out = serial_to_cluster_bridges.get(serial, [])

            # ── Pre-compute capacity from system-level ONTAPSystemPhysicalCapacity ──
            # System-level is preferred; cluster-level used as fallback for systems without cluster data.
            _sys_phys = cap_phys
            _sys_log  = (cap.get("logical") or {})
            _sys_eff  = (cap.get("efficiency") or {})
            _sys_eff_ratio = (_sys_eff.get("ratio") or {})
            _sys_eff_saved = (_sys_eff.get("saved") or {})
            # ── Efficiency ratio fields (ONTAPSystemEfficiency.ratio) ──
            _eff_ratio     = _sys_eff_ratio.get("efficiencyRatio")       # includes snapshots
            _data_red      = _sys_eff_ratio.get("dataReductionRatio")    # dedupe+compression only ← preferred
            _snap_ratio    = _sys_eff_ratio.get("withSnapshotRatio")     # with-snapshot ratio (reference)
            # ── Space saved KiB fields (ONTAPSystemEfficiency.saved) ──
            _saved_kib     = _sys_eff_saved.get("savedKiB")              # total (includes snapshot savings)
            _dedup_kib     = _sys_eff_saved.get("deDuplicationSavedKiB") # pure dedup savings
            _compact_kib   = _sys_eff_saved.get("compactionSavedKiB")    # compaction savings

            _sys_monthly = []
            for m in (s.get("monthlyCapacity") or []):
                mp  = m.get("physical") or {}
                ml  = m.get("logical") or {}
                mep = (m.get("efficiency") or {}).get("ratio") or {}
                mraw = mp.get("rawMarketingKiB") or 0
                mused = mp.get("usedKiB") or 0
                mutil = mp.get("utilizationPercentage") or 0
                # If usedKiB is 0 but utilizationPercentage is set, derive used
                if mused == 0 and mraw > 0 and mutil > 0:
                    mused = mraw * mutil / 100.0
                _sys_monthly.append({
                    "month":   m.get("month", ""),
                    "usedTB":  round(mused / (1024**3), 3),
                    "rawTB":   round(mraw  / (1024**3), 2),
                    "utilPct": round(mutil, 1) if mutil else None,
                    "qoqPct":  mp.get("qoqUtilizationPercentage"),
                    "effRatio": mep.get("efficiencyRatio"),
                    "logUsedTB": round((ml.get("usedKiB") or 0) / (1024**3), 3),
                })
            # Per-month fallback: the API can populate rawMarketingKiB for a month
            # while leaving that month's usedKiB (and utilizationPercentage) null at
            # the system level even though the cluster-level monthlyCapacity has a
            # real usedTB for the same month — merge it in rather than showing "—".
            _cl_monthly_by_month = {m.get("month"): m for m in (cl_cap.get("monthlyCapacity") or []) if m.get("month")}
            for _sm in _sys_monthly:
                if not _sm.get("usedTB"):
                    _cl_m = _cl_monthly_by_month.get(_sm.get("month"))
                    if _cl_m and _cl_m.get("usedTB"):
                        _sm["usedTB"] = _cl_m["usedTB"]
            _raw_kib  = _sys_phys.get("rawMarketingKiB") or 0
            _used_kib = _sys_phys.get("usedKiB") or 0
            _used_no_snap_kib = _sys_phys.get("usedWithoutSnapshotsKiB") or 0
            _log_kib  = _sys_log.get("usedKiB") or 0
            _log_no_snap_kib = _sys_log.get("usedWithoutSnapshotsClonesKiB") or 0
            _usbl_kib = _sys_phys.get("usablePerformanceTierKiB") or 0
            _qoq      = _sys_phys.get("qoqUtilizationPercentage") or 0
            _yoy      = _sys_phys.get("yoyUtilizationPercentage") or 0
            _util_pct = _sys_phys.get("utilizationPercentage") or 0
            # Performance-tier use: usable capacity x utilisation (checked on 46 watchlists against Active IQ's usedPerformanceTierKiB: median ratio 1.00). The field itself is NOT requested (5.6.707): adding it exceeded Active IQ's field-count limit.
            # physical.usedKiB can run far above usable capacity (all tiers, or a different base), so utilisation and headroom are judged on this one.
            _perf_used_kib = _sys_phys.get("usedPerformanceTierKiB") or 0
            if not _perf_used_kib and _usbl_kib and _util_pct and 0 < _util_pct <= 100:
                _perf_used_kib = _usbl_kib * _util_pct / 100.0
            # Fix API gap: if usedKiB is 0 but utilizationPercentage is set, derive it
            if _used_kib == 0 and _raw_kib > 0 and _util_pct > 0:
                _used_kib = _raw_kib * _util_pct / 100.0
            # Fall back to cluster-level if system-level raw is also zero
            if _raw_kib == 0:
                _raw_kib  = cl_cap.get("rawCapacityTB", 0) * (1024**3)
                _used_kib = cl_cap.get("physicalUsedTB", 0) * (1024**3)
                _log_kib  = cl_cap.get("logicalUsedTB", 0) * (1024**3)
                _used_no_snap_kib = cl_cap.get("physicalUsedNoSnapsTB", 0) * (1024**3)
                _log_no_snap_kib  = cl_cap.get("logicalUsedNoSnapsTB", 0) * (1024**3)
                _usbl_kib = cl_cap.get("usableCapacityTB", 0) * (1024**3)
                _qoq      = cl_cap.get("qoqUtilizationPct", 0)
                _yoy      = cl_cap.get("yoyUtilizationPct", 0)
            # Independent per-field fallback: the API can populate rawMarketingKiB/
            # usablePerformanceTierKiB at the system level while leaving usedKiB (and
            # logical usedKiB) null — the block above only fires when _raw_kib is ALSO
            # zero, so this case (raw/usable present, used genuinely missing) fell
            # through with a permanently-0.00 TB "Physical Used"/"Logical" display.
            if _used_kib == 0:
                _cl_used = cl_cap.get("physicalUsedTB", 0) * (1024**3)
                if _cl_used > 0:
                    _used_kib = _cl_used
            if _log_kib == 0:
                _cl_log = cl_cap.get("logicalUsedTB", 0) * (1024**3)
                if _cl_log > 0:
                    _log_kib = _cl_log

            # ── E-Series (SANtricity): capacity lives on SantricitySystem.capacity, not
            # in the ONTAP capacity block above (which is empty for these systems) ──
            # totalKiB = raw capacity across ALL data drives, confirmed by the GraphQL schema's own field
            # description ("Total capacity available across all data drives") and labelled "raw total" in the
            # per-system E-Series panel; configured.allocatedKiB/freeKiB are pool-level ("Volume Group or Disk
            # Pool") figures, i.e. already net of RAID/DDP redundancy; unconfiguredKiB is raw, unassigned-drive
            # capacity not yet in any pool. "Usable" (clusterUsableCapacityTB, used fleet-wide for utilization%
            # and runway) must be the pools' own usable capacity (allocatedKiB + freeKiB), not totalKiB -- using
            # the raw drive total there silently divided RAID/DDP-reduced "used" by a pre-redundancy "usable",
            # understating utilization and overstating runway by the pools' RAID/DDP overhead on every E-Series
            # system (confirmed from the schema's field descriptions; not something a live harvest was needed to
            # see). allocatedKiB is still "space allocated to volume groups/disk pools (NOT data written -- E-
            # Series has no data reduction to report)", unchanged.
            _e_cap = s.get("eCapacity") or {}
            _e_cfg = _e_cap.get("configured") or {}
            _eseries_capacity = None
            if _e_cap.get("totalKiB") is not None:
                _e_total = _e_cap.get("totalKiB") or 0
                _e_alloc = _e_cfg.get("allocatedKiB") or 0
                _e_free  = _e_cfg.get("freeKiB") or 0
                _e_unconf = _e_cap.get("unconfiguredKiB") or 0
                _e_usable = _e_alloc + _e_free   # the configured pools' own (post-RAID/DDP) usable capacity
                _eseries_capacity = {
                    "totalTB": round(_e_total / (1024**3), 3),
                    "allocatedTB": round(_e_alloc / (1024**3), 3),
                    "freeTB": round(_e_free / (1024**3), 3),
                    "unconfiguredTB": round(_e_unconf / (1024**3), 3),
                    "usableTB": round(_e_usable / (1024**3), 3),
                    "updatedOn": _e_cap.get("updatedOn"),
                }
                if _raw_kib == 0 and _e_total > 0:
                    _raw_kib = _e_total
                    _used_kib = _e_alloc
                    _usbl_kib = _e_usable if _e_usable > 0 else _e_total

            # ── StorageGRID: capacity is per GRID (StorageGrid.gridCapacity), carried by
            # the grid's own system object. usableKiB is the REMAINING usable space
            # (verified on two AutoSupports of one grid: usable + usedData + reservedMetadata == actual, exactly; usedMetadata is a
            # part of usedData, not an addition to it), so used = usedData and total = actual. Active IQ's own usedKiB is
            # usedData + reservedMetadata. Adding usedMetadata double counted it (about 0.2% of a 25 PB grid). ──
            _g_cap = s.get("gCapacity") or {}
            _storagegrid_capacity = None
            if _g_cap:
                _g_cf = _g_cap.get("configured") or {}
                _g_ph = _g_cap.get("physical") or {}
                _g_total = _g_ph.get("actualKiB") or _g_ph.get("rawMarketingKiB") or 0
                _g_used_d = _g_cf.get("usedDataKiB") or 0
                _g_used_m = _g_cf.get("usedMetadataKiB") or 0
                _g_free = _g_cf.get("usableKiB") or 0
                _g_resv = _g_cf.get("reservedMetadataKiB") or 0
                if _g_total > 0:
                    _tb = lambda k: round(k / (1024**3), 3)
                    _storagegrid_capacity = {
                        "gridId": _g_cap.get("gridId"), "gridName": _g_cap.get("gridName"),
                        "installedNodeCount": _g_cap.get("installedNodeCount"),
                        "licenseCapacity": _g_cap.get("licenseCapacity"),
                        "totalTB": _tb(_g_total), "usedDataTB": _tb(_g_used_d),
                        "usedMetadataTB": _tb(_g_used_m), "reservedMetadataTB": _tb(_g_resv),
                        "remainingTB": _tb(_g_free),
                        "usedPct": round(_g_used_d / _g_total * 100, 1),
                        "qoqPct": _g_ph.get("qoqUtilizationPercentage"),
                        "yoyPct": _g_ph.get("yoyUtilizationPercentage"),
                        "reportedOn": _g_cap.get("reportedOn"),
                    }
                    if _raw_kib == 0:
                        _raw_kib = _g_total
                        _used_kib = _g_used_d
                        _usbl_kib = _g_total

            # ── ASA r2: real physical/logical/used capacity (ONTAPSystemCapacity, merged above by serial) ──
            # when the harvest got it; otherwise the LUN/namespace provisioned-size proxy (asaLunUsableKiB
            # below) is all app.js has to fall back on, which carries no real "used" figure at all.
            _a2_real = (s.get("asaR2Capacity") or {}).get("realCapacity") or {}
            _a2_raw_kib, _a2_used_kib, _a2_usable_kib = _a2_real.get("rawKiB") or 0, _a2_real.get("usedKiB") or 0, _a2_real.get("usableKiB") or 0
            _a2_log_kib = _a2_real.get("logicalUsedKiB") or 0

            # ── Derive firmware from osVersions catalog if per-system GQL returned null ──
            _raw_sfw = s.get("systemFirmware") or {}
            _raw_mbfw = s.get("motherboardFirmware") or {}
            _raw_dqp = s.get("diskQualificationPackage") or {}
            _sys_model = (hw.get("name") or "")
            _sys_os = s.get("osVersion", "") or ""
            _sys_platform = s.get("platformType", "") or s.get("_source_platform", "") or ""
            _sys_type_lower = (s.get("type") or "").lower()

            # ── E-Series: SANtricity OS version IS the firmware ──
            _is_eseries = (_sys_platform.upper() == "E-SERIES"
                           or _sys_type_lower == "efiler"
                           or _sys_type_lower == "e-series"
                           or (s.get("productType") or "").upper() in ("EFILER", "E-SERIES")
                           or (_sys_model[:2] in ("28", "48") and _sys_model[:4].isdigit()))
            if _is_eseries:
                _rec_os = s.get("recommendedOSVersion", "") or ""
                if _sys_os:
                    _raw_sfw = {
                        "type": "SANtricity",
                        "currentVersion": _sys_os,
                        "recommendedVersion": _rec_os or _sys_os,
                        "_derived": True,
                    }
                    # E-Series doesn't have separate MB firmware
                    _raw_mbfw = {}
                    _raw_dqp = {}
                    _fw_derived += 1
            elif (not _raw_sfw.get("currentVersion")) and (s.get("pExtras") or {}).get("spFirmware") and re.match(r"^\d+(\.\d+)*[A-Za-z0-9]*$", (s.get("pExtras") or {})["spFirmware"]["version"]):
                _spf = s["pExtras"]["spFirmware"]            # Active IQ gave no system firmware: the version the adapter itself reports is the installed one (the release's bundled version is only what shipped with it)
                _bnd0 = _latest_fw_by_model.get(_sys_model) or {}
                _raw_sfw = {"type": _spf["type"], "currentVersion": _spf["version"], "recommendedVersion": _bnd0.get("version") or _spf["version"], "_source": "adapter"}
            elif (not _raw_sfw.get("currentVersion")) and _sys_model and _sys_os:
                # Try exact match first
                _bundled = _fw_by_os_model.get((_sys_os, _sys_model))
                if not _bundled:
                    # Progressive prefix fallback: 9.16.1P11 → 9.16.1P → 9.16.1 → 9.16 → 9.
                    import re as _re_fw
                    _prefixes = []
                    _m = _re_fw.match(r'(\d+\.\d+(?:\.\d+)?(?:P)?)(\d*)', _sys_os)
                    if _m:
                        _prefixes.append(_m.group(1))          # e.g. "9.16.1P"
                    _m2 = _re_fw.match(r'(\d+\.\d+\.\d+)', _sys_os)
                    if _m2:
                        _prefixes.append(_m2.group(1))         # e.g. "9.16.1"
                    _m3 = _re_fw.match(r'(\d+\.\d+)', _sys_os)
                    if _m3:
                        _prefixes.append(_m3.group(1))         # e.g. "9.16"
                    # De-duplicate while preserving order
                    _seen_pfx = set()
                    for _pfx in _prefixes:
                        if _pfx in _seen_pfx:
                            continue
                        _seen_pfx.add(_pfx)
                        _candidates = [(k[0], v) for k, v in _fw_by_os_model.items()
                                       if k[1] == _sys_model and k[0].startswith(_pfx)]
                        if _candidates:
                            _candidates.sort(key=lambda x: _fw_ver_key(x[0]))   # numeric order: as text, 9.16.1P9 sorted above 9.16.1P11
                            _bundled = _candidates[-1][1]
                            break
                # Final fallback: use the latest known firmware for this model from ANY version
                if not _bundled:
                    _bundled = _latest_fw_by_model.get(_sys_model)
                _latest = _latest_fw_by_model.get(_sys_model)
                if _bundled:
                    _raw_sfw = {
                        "type": _bundled["type"],
                        "currentVersion": _bundled["version"],
                        "recommendedVersion": _latest["version"] if _latest else _bundled["version"],
                        "_derived": True,
                    }
                    _raw_mbfw = {
                        "currentVersion": _bundled.get("biosVersion", ""),
                        "recommendedVersion": _latest.get("biosVersion") if _latest else _bundled.get("biosVersion", ""),
                        "_derived": True,
                    }
                    _fw_derived += 1

            # ── Check Active IQ's system firmware against what the adapter itself reports ──
            # Two independent readings of the installed service processor / BMC version. They are only compared here (the adapter version is shown beside Active IQ's, nothing is replaced),
            # and every disagreement is counted and listed in the console so the first harvests show whether either source lags.
            _adp = (s.get("pExtras") or {}).get("spFirmware")
            if _adp and _raw_sfw.get("currentVersion") and _raw_sfw.get("_source") != "adapter" and not _raw_sfw.get("_derived"):
                _fw_cmp["both"] += 1
                if str(_adp["version"]).strip().lower() != str(_raw_sfw["currentVersion"]).strip().lower():
                    _raw_sfw["adapterVersion"] = _adp["version"]
                    _fw_cmp["differ"] += 1
                    if len(_fw_cmp["ex"]) < 5:
                        _fw_cmp["ex"].append(f"{_adp['type']} adapter {_adp['version']} vs Active IQ {_raw_sfw['currentVersion']}")

            # ── Override SP/BMC recommendedVersion with external ground-truth ──
            if not _is_eseries:
                _ext_sp_ver, _ext_sp_src = _resolve_ext_sp_bmc(_sys_model)
                if _ext_sp_ver and _raw_sfw.get("currentVersion"):
                    _raw_sfw["recommendedVersion"] = _ext_sp_ver
                    _raw_sfw["_recommendedSource"] = _ext_sp_src

            # ── Derive DQP from bundled drive firmware catalog ──
            # DQP version = the ONTAP version that bundles the drive qualification package.
            # If a system's ONTAP version has bundled drive firmware entries, it ships with that DQP.
            # The "latest" recommended DQP is the one from the latest ONTAP P-release for same major.
            if (not _raw_dqp.get("currentVersion")) and _sys_os and not _is_eseries:
                # Current DQP = whatever ships with the system's current ONTAP version
                _cur_dqp = _drive_fw_by_os.get(_sys_os)
                if _cur_dqp:
                    # Find the recommended (latest) version for same major branch
                    import re as _re_dqp
                    _major_match = _re_dqp.match(r'(\d+\.\d+\.\d+)', _sys_os)
                    _rec_dqp_ver = _sys_os  # default: current version IS recommended
                    if _major_match:
                        _major = _major_match.group(1)
                        _branch_versions = sorted([v for v in _drive_fw_by_os.keys() if v.startswith(_major)], key=_fw_ver_key)
                        if _branch_versions:
                            _rec_dqp_ver = _branch_versions[-1]
                    _raw_dqp = {
                        "currentVersion": _sys_os,
                        "recommendedVersion": _rec_dqp_ver,
                        "_derived": True,
                    }

            # ── Override ONTAP recommendedOSVersion with external branch baseline ──
            if not _is_eseries:
                _ext_branch_latest = _resolve_ext_ontap_branch(_sys_os)
                if _ext_branch_latest:
                    _existing_rec_os = s.get("recommendedOSVersion", "") or ""
                    # Use the external baseline if it's newer or if AIQ didn't provide one
                    if not _existing_rec_os or _fw_ver_key(_ext_branch_latest) > _fw_ver_key(_existing_rec_os):
                        s["recommendedOSVersion"] = _ext_branch_latest
                        s["_recommendedOSSource"] = "external_baseline"

            systems_out.append({
                # ── Core identity ──
                "serialNumber": serial,
                "systemName": s.get("hostName", ""),
                "clusterName": cl_name,
                "customerName": cust.get("name", ""),
                "customerId": cust.get("id", ""),
                "siteName": site.get("name", ""),
                "siteId": site.get("id", ""),
                "siteCity": site.get("city", ""),
                "siteCountry": site.get("countryCode", ""),
                "siteState": site.get("state", ""),
                "nagpId": nagp.get("id", ""),
                "nagpName": nagp.get("name", ""),
                "model": (hw.get("name") or ""),
                "modelRevision": hw.get("modelRevision", ""),
                "osVersion": s.get("osVersion", ""),
                "platform": s.get("platformType", ""),
                "systemType": s.get("type", ""),
                "productType": s.get("productType", ""),
                "systemState": s.get("systemState", ""),
                "systemId": s.get("systemId", ""),
                "ageInYears": _age_of(s),
                "serviceTier": s.get("serviceTier", ""),
                "recommendedOSVersion": s.get("recommendedOSVersion", ""),
                "resellerCompany": s.get("incumbentResellerCompany", ""),
                "techRefreshStatus": s.get("techRefreshStatus", ""),
                "lastRebootTime": s.get("lastRebootTime", ""),
                "originalShipDate": _ship_date_of(s),
                "marketingType": s.get("marketingType", ""),
                "storageConfiguration": s.get("storageConfiguration", ""),
                "isFabricPool": s.get("isFabricPool"),
                "hasPvr": s.get("hasPvr"),
                # ── Platform personality (ASA r2 / AFX) ──
                # ontapPersonality is a real GQL field ("Unified"/"ASAR2"/"AFX", confirmed
                # live -- casing is inconsistent between the enum's declared name and the
                # value actually returned, so app.js compares case-insensitively). Only
                # populated when the ASA r2 capacity merge below found this system;
                # falls back to the model-name guess otherwise.
                "personality": (s.get("asaR2Capacity") or {}).get("ontapPersonality") or "",
                "isDisaggregated": bool(s.get("asaR2Capacity")),
                "isAsaR2": bool(s.get("asaR2Capacity")) or (hw.get("name") or "").upper().startswith("ASA A"),
                "isAfx": "EF50" in (hw.get("name") or "").upper() or "EF80" in (hw.get("name") or "").upper() or "AFX" in (hw.get("name") or "").upper(),
                "consistencyGroupCount": 0,
                "storageUnitCount": ((s.get("asaR2Capacity") or {}).get("lunCount") or 0) + ((s.get("asaR2Capacity") or {}).get("namespaceCount") or 0),
                # LUN/namespace-derived usable capacity for ASA r2 (see above) -- kept
                # separate from the saz* fields since it's a different, confirmed-real
                # data source, not the (unconfirmed) Storage Availability Zone API.
                "asaLunUsableKiB": (s.get("asaR2Capacity") or {}).get("usableKiB") or 0,
                # LUN (SAN) and NAS volume inventory summary (see the "LUN / NAS volume
                # inventory summary merge" pass above) -- capacity, thin-provisioning and
                # efficiency signals for SAN/NAS best-practice reporting. None of this
                # covers igroup mapping or multipathing (confirmed not in the API schema).
                "lunVolumeSummary": s.get("lunVolumeSummary") or None,
                "monthlyStats": s.get("monthlyStats") or None,
                # ── Contacts & personnel ──
                "contactFirstName": contact.get("firstName", ""),
                "contactLastName": contact.get("lastName", ""),
                "contactPhone": contact.get("phone", ""),
                "contactEmail": contact.get("email", ""),
                "salesRepName": sr.get("name", ""),
                "salesRepEmail": sr.get("emailAddress", ""),
                "csmName": csm_d.get("name", ""),
                "csmEmail": csm_d.get("emailAddress", ""),
                "retentionSpecialistName": re_d.get("name", ""),
                "retentionSpecialistEmail": re_d.get("emailAddress", ""),
                "solutionEngineerName": se_d.get("name", ""),
                "solutionEngineerEmail": se_d.get("emailAddress", ""),
                "samName": sam_d.get("name", ""),
                "samEmail": sam_d.get("emailAddress", ""),
                "gard": gard,
                "aspName": asp.get("name", ""),
                "aspEndDate": asp.get("endDate") or "",
                "domesticParentName": dp.get("name", ""),
                # ── Contract ──
                "contractActive": contract.get("isContractActive"),
                "contractEndDate": contract.get("overallContractEndDate") or "",
                "contractHWEndDate": contract.get("hardwareContractEndDate") or "",
                "contractSWEndDate": contract.get("softwareContractEndDate") or "",
                "contractNRDEndDate": contract.get("nrdContractEndDate") or "",
                "contractExpiry": contract.get("expiryDate") or "",
                "warrantyEndDate": contract.get("hardwareWarrantyEndDate") or "",
                "warrantyStartDate": contract.get("hardwareWarrantyStartDate") or "",
                "serviceLevel": contract.get("hardwareServiceLevel", ""),
                "contractSWId": contract.get("softwareContractId", ""),
                "contractHWId": contract.get("hardwareContractId", ""),
                # ── Hardware lifecycle ──
                "hwEndOfAvailability": hw.get("endOfAvailability", ""),
                "hwEndOfSupport": hw.get("endOfSupport", ""),
                "eosEarliest": eos.get("earliestEndOfSupportDate") or "",
                "eosShelf": eos.get("earliestShelfEndOfSupportDate") or "",
                "eosDisk": eos.get("earliestDiskEndOfSupportDate") or "",
                "eosPVR": eos.get("latestPVRDate") or "",
                "eosLatest": eos.get("latestEndOfSupportDate") or "",
                # ── Software version details ──
                "softwareVersionFull": sv.get("fullVersionString", ""),
                "swReleaseDate": evd.get("releaseDate") or "",
                "swEndOfFullSupport": evd.get("endOfVersionFullSupport", ""),
                "swEndOfLimitedSupport": evd.get("endOfVersionLimitedSupport", ""),
                "swEndOfSelfService": evd.get("endOfSelfServiceSupport", ""),
                "swRecMin": srd.get("minRecommendedVersion", ""),
                "swRecLatest": srd.get("latestRecommendedVersion", ""),
                "swCQV": (srd.get("cqvDetails") or {}).get("qualifiedVersion", ""),
                # ── ONTAP flags ──
                "isMetroCluster": s.get("isMetroCluster"),
                # Real MetroCluster DR partner CLUSTER, straight from Active IQ
                # (ONTAPSystem.drCluster) -- confirmed live via GraphQL schema
                # introspection + a real fleet query (reciprocal: cluster A's
                # drCluster is cluster B and vice versa). Not previously
                # queried; the app used to only guess the partner from cluster
                # naming conventions, which fails for fleets that don't follow
                # a site-prefix naming pattern (confirmed live: a real 4-cluster
                # MetroCluster fleet named EXAMPLE-SYSTEM-04 showed as 4 unpaired
                # clusters under the old name-inference heuristic).
                "mcDrClusterName": ((s.get("drCluster") or {}).get("name") or ""),
                "mcDrClusterId": ((s.get("drCluster") or {}).get("id") or ""),
                "mcConfigType": s.get("mcConfigType") or "",             # Active IQ's own MetroCluster configuration type (FOUR_NODE_FABRIC, TWO_NODE_STRETCH_ATTO, ...)
                # Real per-NODE MetroCluster DR partner and HA partner (ONTAPSystem.drPartner / .partner --
                # confirmed unused via a live schema-gap check on 2026-11-09, fetched by the DR_PARTNER_FIELDS
                # pass above). drCluster above already names the real partner CLUSTER; this is the specific
                # partner NODE within it, which nothing previously reported at all (node pairing was never
                # inferred, let alone confirmed).
                "drPartner": s.get("drPartner") or None,
                "haPartner": s.get("haPartner") or None,
                "driveDetail": s.get("driveDetail") or None,
                "shelfDetail": s.get("shelfDetail") or None, "lifFailover": s.get("lifFailover") or None, "perfTierHistory": s.get("perfTierHistory") or None, "siteCarbon": s.get("siteCarbon") or None,
                # Real per-system Active IQ Health Score (ONTAPSystem.healthScore --
                # confirmed live: same 0-100 scoring already used fleet-wide/per-
                # customer via summary(nagpId).healthScore (see tam_official_health_score/
                # tam_customer_health_scores below), just at system granularity, which
                # neither of those can give you (which SPECIFIC system is dragging a
                # customer's score down). KPI breakdown (asup/firmware/security/etc.,
                # same shape as the fleet-wide query) was tried and confirmed LIVE to
                # push this query over Active IQ's "Maximum height (field count)" limit
                # on the TAM tier -- kept to just the overall score to stay safe; the
                # KPI detail is still available fleet-wide/per-customer.
                "aiqHealthScore": (s.get("healthScore") or {}).get("overallHealthScore"),
                "aiqHealthScoreDate": (s.get("healthScore") or {}).get("calculatedAt") or "",
                "isAllFlashOptimized": s.get("isAllFlashOptimized"),
                "isARPEnabled": s.get("isARPEnabled"),
                "operatingMode": s.get("operatingMode", ""),
                "propensityCategory": s.get("propensityCategory", ""),
                "nextBestAction": s.get("nextBestAction", ""),
                "serviceProcessorIP": s.get("serviceProcessorIPAddress", ""),
                "autoUpdateEnabled": s.get("autoUpdateEnabled"),
                # ASA r2: real physical/logical/used capacity from the root ONTAPSystemCapacity query (see
                # above) when the harvest got it for this system; 0 otherwise, which app.js's existing
                # fallback chain already treats as "nothing real here, try the LUN/namespace proxy next".
                "sazTotalRawKiB": _a2_raw_kib,
                "sazUsedKiB": _a2_used_kib,
                "sazAvailableKiB": max(0, _a2_usable_kib - _a2_used_kib),
                "sazProvisionedKiB": 0,
                "sazEffectiveCapacityKiB": _a2_usable_kib,
                "sazDataReductionRatio": round(_a2_log_kib / _a2_used_kib, 2) if _a2_used_kib else None,
                # ── AutoSupport ──
                "latestAsupDate": asup.get("receivedDate") or asup.get("generatedDate") or "",
                "latestAsupSubject": asup.get("subject", ""),
                "latestAsupType": asup.get("type", ""),
                "latestAsupIsManual": asup.get("isManual"),
                "latestAsupId": asup.get("asupId", ""),
                "latestRegularAsupDate": _asup_regular_date,
                "asupStatus": asup_cfg.get("autoSupportStatus", ""),
                "asupTransport": asup_cfg.get("autoSupportTransport", ""),
                "asupOnDemand": asup_cfg.get("isAutoSupportOnDemandEnabled"),
                "asupDomain": asup_cfg.get("systemDomain", ""),
                "asupHistory": s.get("autoSupports") or [],
                "asupByType": s.get("latestAsupOfEachType") or [],
                # ── Firmware ──
                "systemFirmware": _raw_sfw,
                "motherboardFirmware": _raw_mbfw,
                "diskQualificationPackage": _raw_dqp,
                # Note: "shelves" is set further down using shelves_out (merged per-system + cluster shelves)
                "autoUpdateSettings": s.get("autoUpdateSettings") or {},
                # ── Lifecycle & TAM intelligence ──
                "lifecycleEvents": _normalize_lifecycle_events(s.get("lifecycleEvents")),
                "licenses": s.get("licenses") or [],
                "pvrs": s.get("pvrs") or [],
                # ── Downtime & monthly stats ──
                "downtimeEvents": s.get("downtimeEvents") or {},
                "monthlyUptimeStats": s.get("monthlyUptimeStats") or [],
                "monthlyCarbonStats": s.get("monthlyCarbonStats") or [],
                "monthlyResolvedRisksStats": s.get("monthlyResolvedRisksStats") or [],
                "monthlyArpStats": s.get("monthlyArpStats") or [],
                "monthlyAutoResolvedCases": s.get("monthlyAutoResolvedCases") or [],
                "sustainabilityScores": s.get("sustainabilityScores") or [],
                # ── Capacity ──
                "eseriesCapacity": _eseries_capacity,
                "storagegridCapacity": _storagegrid_capacity,
                "storagegridTopology": s.get("gTopology") or None,
                "sgHealth": s.get("sgHealth") or None,
                "platformExtras": s.get("pExtras") or None,
                "capacityAllocatedKB": 0,
                "capacityUsedKB": round(_used_kib),
                "capacityAvailableKB": round(max(0, _usbl_kib - _used_kib)),
                # TB-scale aliases that app.js enrichSystemTelemetry reads directly
                "clusterPhysicalUsedTB": round(_used_kib / (1024**3), 3) if _used_kib else 0,
                "clusterRawCapacityTB":  round(_raw_kib  / (1024**3), 3) if _raw_kib  else 0,
                "clusterUsableCapacityTB": round(_usbl_kib / (1024**3), 3) if _usbl_kib else 0,
                "clusterLogicalUsedTB": round(_log_kib / (1024**3), 3) if _log_kib else 0,
                "physicalUsedNoSnapsTB": round(_used_no_snap_kib / (1024**3), 3) if _used_no_snap_kib else 0,
                "logicalUsedNoSnapsTB": round(_log_no_snap_kib / (1024**3), 3) if _log_no_snap_kib else 0,
                "dataReductionRatio": _data_red or cap_eff.get("dataReductionRatio"),
                "clusterQoQUtilPct": _qoq,
                "clusterYoYUtilPct": _yoy,
                "clusterCapacityUtilPct": _util_pct,
                "clusterPerfTierUsedTB": round(_perf_used_kib / (1024**3), 3) if _perf_used_kib else 0,
                "clusterOutsidePerfTierTB": round((_used_kib - _perf_used_kib) / (1024**3), 3) if _perf_used_kib and _used_kib > _perf_used_kib * 1.02 else 0,
                "clusterTieredMeasuredTB": _tiered_measured_tb(s.get("lunVolumeSummary")),
                "clusterCapacityReportedOn": (cap.get("reportedOn") or cl_cap.get("capacityReportedOn", "") or "")[:10],
                "clusterMonthlyCapacity": _sys_monthly if _sys_monthly else cl_cap.get("monthlyCapacity", []),
                # ── Efficiency (from system-level GQL) ──
                "efficiencyRatio": _eff_ratio,
                "dataReductionRatioSys": _data_red,
                "withSnapshotRatio": _snap_ratio,
                "savedKiB": _saved_kib,
                "dedupSavedKiB": _dedup_kib,
                "compactionSavedKiB": _compact_kib,
                # Both default to None (not 0/False) when this serial isn't
                # part of any cluster Active IQ returned -- e.g. StorageGRID/
                # E-Series systems, or a real ONTAP system with no cluster
                # object in this harvest. A hardcoded 0/False default made
                # "Active IQ never reported this" indistinguishable from a
                # genuine "0 SnapMirror relationships" / "HA not configured"
                # on a real ONTAP cluster -- confirmed live: systems with
                # zero cluster data were rendering a hard "confirmed
                # disabled" in the Feature Matrix instead of "not reported".
                "snapMirrorCount": serial_to_cluster_sm.get(serial),
                "isHAConfigured": serial_to_cluster_ha.get(serial),
                "clusterMgmt": serial_to_cluster_mgmt.get(serial),
                # ── Aggregate / Volume / SVM topology counts ──
                "localTierCount": (s.get("storageAggregates") or {}).get("totalCount", 0) or 0,
                "volumeCount": (s.get("storageVolumes") or {}).get("totalCount", 0) or 0,
                "lunCount": (s.get("luns") or {}).get("totalCount", 0) or 0,
                "dataSvmCount": sum(1 for v in serial_to_cluster_vservers.get(serial, []) if (v.get("type") or "").lower() == "data"),
                "nodeSvmCount": sum(1 for v in serial_to_cluster_vservers.get(serial, []) if (v.get("type") or "").lower() == "node"),
                # ── Shelves, drives, ports, switches ──
                "shelves": shelves_out,
                # Active IQ's `shelves { ... }` list has no per-shelf installed-firmware
                # field at all (confirmed via live GraphQL schema introspection: Shelf,
                # ShelfModuleHardwareModel and Bays all lack one). The currently-installed
                # version only exists on the separate `shelvesSummary { firmware {
                # currentVersion recommendedVersion } } }` field, grouped by module type
                # rather than per physical shelf -- that's what the UI's Firmware Currency
                # panel now reads for "Current".
                "shelvesSummary": s.get("shelvesSummary") or [],
                "recommendedDriveFirmwares": _latest_drive_fw if _latest_drive_fw else (_drive_fw_by_os.get(_sys_os) or _drive_fw_by_os.get(s.get("recommendedOSVersion", "")) or {}),
                # Filter shelf firmware to only modules actually installed on this system
                "recommendedShelfFirmwares": {mod: _shelf_fw_by_os_module.get((_sys_os, mod)) or _latest_shelf_fw_by_module.get(mod, "") for mod in _latest_shelf_fw_by_module if mod in {(_sh.get("moduleHardwareModel") or {}).get("name", "") for _sh in shelves_out if (_sh.get("moduleHardwareModel") or {}).get("name", "")}} if not _is_eseries else {},
                "portInterface": s.get("portInterface") or {},
                "networkPorts": s.get("networkPorts") or {},
                "switches": switches,
                "bridges": bridges_out,
                "vservers": serial_to_cluster_vservers.get(serial, []),
                "vcenters": s.get("vcenters") or [],
                # ── Risks & cases ──
                "risks": risks_by_serial.get(serial, []),
                "cabling": s.get("cabling") or None,
                "capacitySplit": s.get("capacitySplit") or {},
                "energyForecast": s.get("energyForecast") or [], "efficiencyExtra": s.get("efficiencyExtra") or {}, "autoUpdates": s.get("autoUpdates") or {},
                "cases": cases_by_serial.get(serial, []),
                "_source": "graphql",
            })

        if _fw_cmp["both"]:
            print(f"  [HARVEST] Firmware check: the adapter and Active IQ both report the service processor / BMC version of {_fw_cmp['both']} system(s); {_fw_cmp['differ']} differ" + (f" (for example {'; '.join(_fw_cmp['ex'])})" if _fw_cmp["ex"] else ""), flush=True)
        if _fw_derived:
            print(f"  [HARVEST] Firmware derived from osVersions catalog for {_fw_derived}/{len(systems_out)} systems", flush=True)

        # Checkpoint: an account with no cached harvest yet (first run, or the cache was lost) would otherwise show a blank dashboard until the whole
        # harvest ends, and the per-aggregate pass below makes one call per system. The systems, clusters, risks and cases are complete here, so they are
        # saved now; the final save at the end of the harvest replaces this row. An account that already has a cache keeps it until then.
        try:
            _cp_id = (account.get("id") if account else None) or "default"
            _cp_label = ((account.get("label") or account.get("id")) if account else None) or "Default Account"
            _cp_db = _init_db()
            try:
                _cp_prev, _ = _load_cached_account(_cp_db, _cp_id) if account else _load_cached(_cp_db)
                if systems_out and not (_cp_prev and (_cp_prev.get("systems") or [])):
                    _cp = {
                        "status": "success", "provisional": True, "phaseSeconds": list(_phases),
                        "systems": systems_out, "clusters": all_clusters, "risks": all_risks, "cases": all_cases,
                        "riskInstances": len(all_risk_instances), "customers": customers, "watchlists": [],
                        "totalSystems": len(systems_out), "totalClusters": len(all_clusters), "totalRisks": len(all_risks),
                        "totalCases": len(all_cases), "totalRiskInstances": len(all_risk_instances), "summary": summary,
                        "tamRecommendations": tam_recommendations, "tamSites": tam_sites, "tamSustainability": tam_sustainability,
                        "tamOfficialHealthScore": tam_official_health_score, "tamCaseSummary": tam_case_summary,
                        "tamRisksCount": tam_risks_count, "tamWorkloadSummary": tam_workload_summary, "tamSgForecast": tam_sg_forecast,
                        "tamCustomerHealthScores": [], "tamCustomerRecommendations": [],
                        "tamSuccessPlans": tam_success_plans, "tamOsVersions": tam_os_versions, "tamRenewals": tam_renewals,
                        "otherProductSystems": other_product_systems, "retiredSystems": retired_systems, "acknowledgedRisksNowExploited": acknowledged_risks_now_exploited,
                        "firmwareBaselines": _ext_baselines, "accountId": _cp_id, "accountLabel": _cp_label,
                    }
                    for _f in ("systems", "clusters", "risks", "cases", "tamSites", "tamRenewals", "otherProductSystems"):
                        for _it in (_cp.get(_f) or []):
                            if isinstance(_it, dict):
                                _it.setdefault("accountId", _cp_id); _it.setdefault("accountLabel", _cp_label)
                    _save_harvest_account(_cp_db, _cp_id, _cp_label, _cp, int((time.time() - start_time) * 1000))
                    print(f"  [HARVEST] Checkpoint saved: {len(systems_out)} systems are visible while the remaining passes run", flush=True)
            finally:
                _cp_db.close()
        except Exception as _cp_err:
            print(f"  [HARVEST] Checkpoint not saved: {_cp_err}", flush=True)

        # ── Per-aggregate efficiency/FabricPool detail ─────────────────────
        # Confirmed live via GraphQL introspection (2026-09-17) that the
        # `aggregates(systemSerialNumber: ...)` query returns real, populated
        # per-aggregate data (efficiency ratio, FabricPool tiering status,
        # SIS-disabled volume counts) that isn't visible in the system-level
        # rollup already harvested above (`localTierCount` is just a count).
        # There is no account/watchlist-level scope for this query -- only
        # per-system -- so it's fetched with a bounded thread pool, ONTAP-only
        # (E-Series/StorageGRID have no WAFL aggregates), and reduced to a
        # compact per-system summary rather than storing every raw aggregate
        # (keeps the harvest payload and per-account API load reasonable
        # across a fleet this size).
        _agg_targets = [s for s in systems_out if "ONTAP" in (s.get("platform") or "").upper() and s.get("serialNumber")]
        if _agg_targets:
            print(f"  [HARVEST] Fetching per-aggregate detail for {len(_agg_targets)} ONTAP system(s)...", flush=True)
            _phase(f"Fetching per-aggregate detail for {len(_agg_targets)} ONTAP system(s)...")
            _agg_ok = 0

            def _fetch_aggregates(_sys):
                _serial = _sys.get("serialNumber")
                try:
                    _aggs, _ag_after, _ag_guard = [], "", 0
                    while _ag_guard < 200:
                        _ag_guard += 1
                        _, _resp = _gql(token, _Q("aggregates_page", after=_A("after", _ag_after), serial=_serial))
                        _agd = ((_resp.get("data") or {}).get("aggregates") or {}) if isinstance(_resp, dict) else {}
                        _pg = _agd.get("aggregates") or []
                        _aggs.extend(_pg)
                        _agc = _agd.get("cursor") or ""
                        if len(_pg) < 200 or not _agc or _agc == _ag_after:
                            break
                        _ag_after = _agc
                    _data_aggs = [a for a in _aggs if not a.get("isRoot")]
                    if not _data_aggs:
                        return _serial, None
                    _ratios = [a["storageEfficiencyRatio"]["withoutSnapshot"] for a in _data_aggs
                               if (a.get("storageEfficiencyRatio") or {}).get("withoutSnapshot") is not None]
                    _fc = [x for x in (_aggregate_forecast(a.get("name") or "", (a.get("capacityForecast") or {}).get("trend")) for a in _data_aggs) if x]
                    return _serial, {
                        "forecasts": _fc,
                        "aggregatesFullWithin12Months": sum(1 for x in _fc if x["monthsTo100"] is not None and x["monthsTo100"] <= 12),
                        "aggregatesOver90Within12Months": sum(1 for x in _fc if x["monthsTo90"] is not None and x["monthsTo90"] <= 12),
                        "aggregateCount": len(_data_aggs),
                        "aggregatesWithoutFabricPool": sum(1 for a in _data_aggs if a.get("isFabricPoolEnabled") is False),
                        "aggregatesWithFabricPool": sum(1 for a in _data_aggs if a.get("isFabricPoolEnabled") is True),
                        "aggregatesWithSisDisabledVolumes": sum(1 for a in _data_aggs if (a.get("sisDisabledVolumesCount") or 0) > 0),
                        "avgEfficiencyRatioWithoutSnapshot": round(sum(_ratios) / len(_ratios), 2) if _ratios else None,
                        "raidTypes": {t: sum(1 for a in _data_aggs if a.get("raidType") == t) for t in sorted({a.get("raidType") for a in _data_aggs if a.get("raidType")})},
                        "storageTypes": {t: sum(1 for a in _data_aggs if a.get("storageType") == t) for t in sorted({a.get("storageType") for a in _data_aggs if a.get("storageType")})},
                        "offlineVolumes": sum((a.get("offlineVolumesCount") or 0) for a in _data_aggs),
                        "aggregatesWithOfflineVolumes": sum(1 for a in _data_aggs if (a.get("offlineVolumesCount") or 0) > 0),
                        "snapLockAggregates": sum(1 for a in _data_aggs if a.get("snapLockMode") and str(a.get("snapLockMode")).upper() not in ("NONE", "NOT_SNAPLOCK", "NOT_ENABLED")),
                    }
                except Exception:
                    return _serial, None

            with ThreadPoolExecutor(max_workers=10, thread_name_prefix='aggregates') as _pool:
                for _agg_i, (_serial, _summary) in enumerate(_pool.map(_fetch_aggregates, _agg_targets), 1):
                    if _agg_i % 100 == 0 or _agg_i == len(_agg_targets):
                        print(f"  [HARVEST] Per-aggregate detail: {_agg_i}/{len(_agg_targets)} systems read", flush=True)
                        _phase(f"Fetching per-aggregate detail: {_agg_i} of {len(_agg_targets)} systems")
                    if _summary:
                        _agg_ok += 1
                        for _s in systems_out:
                            if _s.get("serialNumber") == _serial:
                                _s["aggregateDetail"] = _summary
                                break
            print(f"  [HARVEST] Per-aggregate detail: {_agg_ok}/{len(_agg_targets)} systems reported aggregate data", flush=True)

        # ── Per-customer official Active IQ Health Score ───────────────────
        # The account-wide tam_official_health_score fetched earlier is ONE
        # score for the whole watchlist/account scope -- it never changes
        # when a TAM filters the UI down to a single customer, which reads
        # as a broken/stuck KPI (found live: the Overview tile showed the
        # same 68/100 regardless of which customer was selected). `summary`
        # also accepts a real `nagpId` filter, so fetch one score per real
        # customer (same bounded thread-pool pattern as aggregates, but
        # scoped to the much smaller set of distinct customers, not systems).
        _customer_nagps = {}
        for _s in systems_out:
            _nid = _s.get("nagpId")
            if _nid and _nid not in _customer_nagps:
                _customer_nagps[_nid] = _s.get("nagpName", "")
        tam_customer_health_scores = []
        if _customer_nagps:
            print(f"  [HARVEST] Fetching per-customer health score for {len(_customer_nagps)} customer(s)...", flush=True)
            _phase(f"Fetching per-customer health score for {len(_customer_nagps)} customer(s)...")
            _hs_ok = 0

            def _fetch_customer_health_score(_item):
                _nid, _nname = _item
                try:
                    _, _resp = _gql(token, _Q("health_score_customer", nagp_id=_nid))
                    _hs = (((_resp.get("data") or {}).get("summary") or {}).get("healthScore")) if isinstance(_resp, dict) else None
                    if _hs and _hs.get("overallHealthScore") is not None:
                        return {"nagpId": _nid, "nagpName": _nname, "overallHealthScore": _hs.get("overallHealthScore"), "calculatedAt": _hs.get("calculatedAt", "")}
                except Exception:
                    pass
                return None

            with ThreadPoolExecutor(max_workers=10, thread_name_prefix='health-score') as _pool:
                for _result in _pool.map(_fetch_customer_health_score, _customer_nagps.items()):
                    if _result:
                        _hs_ok += 1
                        tam_customer_health_scores.append(_result)
            print(f"  [HARVEST] Per-customer health score: {_hs_ok}/{len(_customer_nagps)} customers reported", flush=True)

        # ── Per-customer TAM Recommendations ────────────────────────────────
        # `recommendations` (the account-wide tam_recommendations fetched
        # earlier) accepts a real `customerId` filter -- confirmed live
        # (2026-09-17) that scoping by customerId returns genuinely different
        # Score % values per customer (e.g. one real customer's MIN_VERSION
        # check scored 8%, another's scored 0%, the unscoped account-wide
        # figure was 44% -- none of the three match). The UI previously had
        # to show an honest "this percentage is account-wide, not just this
        # customer" disclaimer because no per-customer source existed; this
        # fetches the real thing instead, one call per real customerId
        # (same bounded thread-pool pattern as the health score fetch above).
        _customer_ids = {}
        for _s in systems_out:
            _cid = _s.get("customerId")
            if _cid and _cid not in _customer_ids:
                _customer_ids[_cid] = _s.get("customerName", "")
        tam_customer_recommendations = []
        if _customer_ids:
            print(f"  [HARVEST] Fetching per-customer recommendations for {len(_customer_ids)} customer(s)...", flush=True)
            _phase(f"Fetching per-customer recommendations for {len(_customer_ids)} customer(s)...")
            _rec_ok = 0

            def _fetch_customer_recommendations(_item):
                _cid, _cname = _item
                try:
                    _, _resp = _gql(token, _Q("recommendations_customer", customer_id=_cid))
                    _recs = (_resp.get("data") or {}).get("recommendations") if isinstance(_resp, dict) else None
                    if _recs:
                        return {"customerId": _cid, "customerName": _cname, "recommendations": _recs}
                except Exception:
                    pass
                return None

            with ThreadPoolExecutor(max_workers=10, thread_name_prefix='cust-recs') as _pool:
                for _result in _pool.map(_fetch_customer_recommendations, _customer_ids.items()):
                    if _result:
                        _rec_ok += 1
                        tam_customer_recommendations.append(_result)
            print(f"  [HARVEST] Per-customer recommendations: {_rec_ok}/{len(_customer_ids)} customers reported", flush=True)

        # 14. Fetch watchlists from REST API -- GET /v2/watchlist/list, header
        # `authorizationToken: <token>` (no "Bearer " prefix), results nested at
        # results.watchlist[] with snake_case fields. See the early-discovery block
        # above for how this was found (NetApp's internal API catalog).
        watchlists_out = []
        try:
            wl_status, wl_raw = _rest("watchlist_list", token=token)
            if wl_status == 200:
                wl_data = json.loads(wl_raw.decode("utf-8", errors="replace"))
                wl_list = ((wl_data.get("results") or {}).get("watchlist")) or []
                for wl in wl_list:
                    if isinstance(wl, dict):
                        wid = wl.get("watchlist_id") or ""
                        wname = wl.get("watchlist_name") or "Watchlist"
                        if wid:
                            watchlists_out.append({"id": wid, "name": wname, "systemSerials": [],
                                                    "level": wl.get("wl_level", ""), "category": wl.get("wl_category", "")})
                if watchlists_out:
                    print(f"  [HARVEST] Watchlists: {len(watchlists_out)} from GET /v2/watchlist/list", flush=True)
                    # Persist resolved names so fallback runs keep real names
                    try:
                        _cfg_w = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                        _cfg_w.setdefault("watchlistNames", {}).update({w["id"]: w["name"] for w in watchlists_out})   # merge: another account's names must survive
                        CONFIG_PATH.write_text(json.dumps(_cfg_w, indent=2), encoding="utf-8")
                    except Exception:
                        pass
            else:
                print(f"  [HARVEST] Watchlists: GET /v2/watchlist/list returned HTTP {wl_status}", flush=True)
        except Exception as e:
            print(f"  [HARVEST] Watchlist fetch skipped: {e}", flush=True)

        # 14a. Fallback: try GQL watchlists query if REST returned nothing
        # (see the matching NOTE above — this field does not exist in the current
        # schema, confirmed via live introspection; kept for forward-compatibility)
        if not watchlists_out:
            try:
                _, wl_gql_resp = _gql(token, _Q("watchlists"))
                wl_gql_list = ((wl_gql_resp.get("data") or {}).get("watchlists") or []) if isinstance(wl_gql_resp, dict) else []
                for wl in wl_gql_list:
                    if isinstance(wl, dict):
                        wid = wl.get("id") or wl.get("watchListId") or wl.get("watchlistId") or ""
                        wname = wl.get("name") or wl.get("watchListName") or wl.get("watchlistName") or "Watchlist"
                        if wid:
                            watchlists_out.append({"id": wid, "name": wname, "systemSerials": []})
                if watchlists_out:
                    print(f"  [HARVEST] Watchlists: {len(watchlists_out)} from GQL", flush=True)
                    # Persist GQL-resolved names so fallback uses real names
                    try:
                        _cfg_w = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                        _cfg_w.setdefault("watchlistNames", {}).update({w["id"]: w["name"] for w in watchlists_out})   # merge: another account's names must survive
                        CONFIG_PATH.write_text(json.dumps(_cfg_w, indent=2), encoding="utf-8")
                    except Exception:
                        pass
            except Exception as _wl_gql_e:
                print(f"  [HARVEST] GQL watchlist discovery skipped: {_wl_gql_e}", flush=True)

        # 14b. Final fallback: use watchlist_ids from config — still re-resolve serials
        #      so membership changes in AIQ are always reflected, even outside network.
        if not watchlists_out and watchlist_ids:
            _cfg_names = {}
            try:
                _cfg_tmp = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                _cfg_names = _cfg_tmp.get("watchlistNames", {})
            except Exception:
                pass
            for wid in watchlist_ids:
                _placeholder_name = f"Watchlist {wid[:8]}"
                _resolved_name = _cfg_names.get(wid, _placeholder_name)
                watchlists_out.append({
                    "id": wid,
                    "name": _resolved_name,
                    # Only a name we synthesized ourselves (no real name from
                    # GQL/config) is safe to overwrite with a customer name
                    # once serials resolve below -- a real, human-chosen
                    # watchlist name (e.g. "APAC Region") must never be
                    # silently replaced.
                    "_isPlaceholderName": _resolved_name == _placeholder_name,
                    "systemSerials": []
                })
            print(f"  [HARVEST] Watchlists: {len(watchlists_out)} from config (fallback)", flush=True)

        # 14c. Resolve system serial numbers for each watchlist via GraphQL
        if watchlists_out:
            print(f"  [HARVEST] Resolving system serials for {len(watchlists_out)} watchlist(s)...", flush=True)
            # Serial -> real customer name, from the systems already harvested
            # above (step 13) -- used below to replace a synthesized
            # "Watchlist <id prefix>" placeholder with the actual customer
            # name once we know which systems are in that watchlist. MSP/TAM
            # watchlists are typically scoped one-per-customer, so the
            # customer name is a far more useful label than a random ID
            # fragment.
            _serial_to_customer = {s.get("serialNumber"): s.get("customerName") for s in systems_out if s.get("serialNumber")}
            # No cap here (previously [:20] -- found live, once auto-discovery started
            # finding a real account's full set, that a 23-watchlist account silently
            # lost systemSerials resolution for its last 3 watchlists, same class of
            # bug as the clusters() scoping gap above: risks/cases loops elsewhere in
            # this function already iterate every configured watchlist with no cap,
            # so there was no real reason for this one to differ).
            for wl in watchlists_out:
                wl_id = wl.get("id", "")
                if not wl_id:
                    continue
                try:
                    serials = []
                    wl_cursor = None
                    for wl_page in range(50):  # Max 5000 systems per watchlist
                        # Active IQ answers `systems: null` (with an error) when it times out or throttles; that used to end in
                        # "'NoneType' object has no attribute 'get'" for every watchlist after the first failure. _gql_page retries
                        # transient answers, and a page that still has no systems block is reported with Active IQ's own message.
                        # This step runs last and sequentially (by design -- see _AIQ_CONCURRENCY above), after every other harvest
                        # phase has already run, so it is the one most exposed to any lingering backend pressure from earlier
                        # concurrent phases. Extra tries and a longer backoff here cost little (once per account) and are worth
                        # it: confirmed live that Active IQ silently returned 0 systems for most of a 50-watchlist account here
                        # with the default tries=4/pause=3.0, even though every one of those watchlists has real members.
                        _, wl_sys_resp, _wl_failed = _gql_page(token, _Q("watchlist_system_serials_page", watchlist_id=wl_id, after=_A("after", wl_cursor)), tries=7, pause=4.0)
                        wl_sys_data = ((wl_sys_resp.get("data") or {}).get("systems") or {}) if isinstance(wl_sys_resp, dict) else {}
                        if not wl_sys_data and isinstance(wl_sys_resp, dict) and wl_sys_resp.get("errors"):
                            raise RuntimeError("Active IQ returned no systems block: " + str((wl_sys_resp["errors"][0] or {}).get("message", ""))[:160])
                        wl_systems = [x for x in (wl_sys_data.get("systems") or []) if isinstance(x, dict)]
                        for ws in wl_systems:
                            sn = ws.get("serialNumber") or ""
                            if sn:
                                serials.append(sn)
                        new_cursor = wl_sys_data.get("cursor")
                        if not wl_systems or not new_cursor or new_cursor == wl_cursor:
                            break
                        wl_cursor = new_cursor
                    wl["systemSerials"] = serials
                    # Replace a synthesized placeholder name with the real
                    # customer name once we know the watchlist's membership.
                    # Originally required unanimous agreement across every
                    # resolved system, but confirmed live that's too strict:
                    # a real watchlist (186 systems) was 171 "Customer A" and 15 "Customer A (variant spelling)" -- the same
                    # customer with an inconsistent name on a handful of
                    # systems in Active IQ's own records, not a genuinely
                    # mixed-customer watchlist. Use majority vote instead:
                    # the dominant customer name is used once it covers at
                    # least 75% of resolved systems: high enough that a
                    # real mixed-customer watchlist (roughly even split)
                    # still correctly keeps its generic label, low enough
                    # to absorb this kind of minority data-quality noise.
                    if wl.pop("_isPlaceholderName", False) and serials:
                        from collections import Counter
                        _cust_counts = Counter(_serial_to_customer.get(sn) for sn in serials if _serial_to_customer.get(sn))
                        if _cust_counts:
                            _top_name, _top_count = _cust_counts.most_common(1)[0]
                            if _top_count / sum(_cust_counts.values()) >= 0.75:
                                wl["name"] = _top_name
                    print(f"    Watchlist '{wl['name']}': {len(serials)} systems", flush=True)
                except Exception as wl_err:
                    wl.pop("_isPlaceholderName", None)
                    print(f"    Watchlist '{wl.get('name', wl_id)}' serial resolve failed: {wl_err}", flush=True)
            # Belt-and-suspenders: any watchlist whose loop iteration above raised
            # before reaching the try's own pop() would leak this internal marker
            # into the JSON response -- strip it from all of them here regardless.
            for wl in watchlists_out:
                wl.pop("_isPlaceholderName", None)
            # Persist any newly-resolved customer names so the next harvest's
            # config-fallback path (14b above) reuses them instead of
            # re-synthesizing "Watchlist <id prefix>" every time.
            try:
                _cfg_w2 = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                _names_now = _cfg_w2.get("watchlistNames", {})
                _names_now.update({w["id"]: w["name"] for w in watchlists_out if w.get("id") and w.get("name")})
                _cfg_w2["watchlistNames"] = _names_now
                CONFIG_PATH.write_text(json.dumps(_cfg_w2, indent=2), encoding="utf-8")
            except Exception:
                pass

        duration_ms = int((time.time() - start_time) * 1000)
        _phase('end')
        _slow = sorted((x for x in _phases if x[1] >= 1), key=lambda x: -x[1])
        print("  [HARVEST] Time per phase (seconds): " + "; ".join(f"{n.strip()[:38]} {s:.0f}" for n, s in _slow[:12]), flush=True)

        try:
            import sys as _sys_de
            _tools_de = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools')
            if _tools_de not in _sys_de.path:
                _sys_de.path.insert(0, _tools_de)
            import derived_reference as _dr
            _dr.write_fleet_evidence(str(SCRIPT_DIR / 'data'), systems_out)
            _ml = _dr.write_model_lifecycle(str(SCRIPT_DIR / 'data'), systems_out)
            print(f"  [HARVEST] Hardware lifecycle dates kept for direct collections: {_ml['platforms']} platform model(s), {_ml['shelves']} shelf model(s)", flush=True)
        except Exception as _fe_err:
            print(f"  [HARVEST] Fleet evidence not saved: {_fe_err}", flush=True)
        try:
            _fw_raised = _raise_firmware_to_evidence(systems_out)
            if _fw_raised:
                print(f"  [HARVEST] Firmware: raised {_fw_raised} recommended SP/BMC/BIOS version(s) to the highest version installed on that model in this fleet", flush=True)
        except Exception as _fw_ev_err:
            print(f"  [HARVEST] Firmware evidence pass skipped: {_fw_ev_err}", flush=True)

        result = {
            "status": "success",
            "phaseSeconds": _phases,
            "systems": systems_out,
            "clusters": all_clusters,
            "risks": all_risks,
            "cases": all_cases,
            "riskInstances": len(all_risk_instances),
            "customers": customers,
            "watchlists": watchlists_out,
            "totalSystems": len(systems_out),
            "totalClusters": len(all_clusters),
            "totalRisks": len(all_risks),
            "totalCases": len(all_cases),
            "totalRiskInstances": len(all_risk_instances),
            "summary": summary,
            # ── TAM data ──
            "tamRecommendations": tam_recommendations,
            "tamSites": tam_sites,
            "tamSustainability": tam_sustainability,
            "tamOfficialHealthScore": tam_official_health_score,
            "tamCaseSummary": tam_case_summary,
            "tamRisksCount": tam_risks_count,
            "tamWorkloadSummary": tam_workload_summary,
            "tamSgForecast": tam_sg_forecast,
            "tamCustomerHealthScores": tam_customer_health_scores,
            "tamCustomerRecommendations": tam_customer_recommendations,
            "tamSuccessPlans": tam_success_plans,
            "tamOsVersions": tam_os_versions,
            "acknowledgedRisksNowExploited": acknowledged_risks_now_exploited,
            "tamRenewals": tam_renewals,
            "otherProductSystems": other_product_systems,
            "retiredSystems": retired_systems,
            # ── External firmware baselines (ground-truth) ──
            "firmwareBaselines": _ext_baselines,
        }

        # Tag every per-system/cluster/risk/case record with which account it
        # came from, so a merged multi-account view can still tell customers
        # apart (used by the sidebar Account filter and by _merge_account_results).
        if account:
            _acct_id = account.get("id") or "default"
            _acct_label = account.get("label") or _acct_id
            result["accountId"] = _acct_id
            result["accountLabel"] = _acct_label
            for _field in ("systems", "clusters", "risks", "cases", "tamSites", "tamRenewals", "otherProductSystems", "tamRecommendations", "tamSustainability", "tamOfficialHealthScore", "tamCaseSummary", "tamRisksCount", "tamWorkloadSummary", "tamSgForecast", "tamCustomerHealthScores", "tamCustomerRecommendations", "tamSuccessPlans"):
                for _item in (result.get(_field) or []):
                    if isinstance(_item, dict):
                        _item.setdefault("accountId", _acct_id)
                        _item.setdefault("accountLabel", _acct_label)

        # Keep the local list of your own names and serials (used to stop them reaching git) current after every sync
        try:
            import guard_sensitive
            guard_sensitive.refresh(DB_PATH, CONFIG_PATH, quiet=True)
        except Exception:
            pass
        print(f"  [HARVEST] Done in {duration_ms}ms: {len(systems_out)} systems, {len(all_clusters)} clusters, {len(all_risks)} unique risks, {len(all_risk_instances)} risk instances, {len(all_cases)} cases", flush=True)

        # ── Merge-back guard: preserve previous data on transient API failures ──
        # When the API times out, systems or clusters may return 0 even though the
        # data exists.  Rather than overwriting good cached data with empty arrays,
        # merge the previous harvest's systems/clusters back into the result.
        db = _init_db()
        try:
            if account:
                prev_result, _ = _load_cached_account(db, account.get("id") or "default")
            else:
                prev_result, _ = _load_cached(db)
            if prev_result:
                if len(systems_out) == 0 and len(prev_result.get("systems") or []) > 0:
                    prev_sys = prev_result["systems"]
                    print(f"  [HARVEST] Merge-back: keeping {len(prev_sys)} systems from previous harvest (current returned 0)", flush=True)
                    result["systems"] = prev_sys
                    result["totalSystems"] = len(prev_sys)
                if len(all_clusters) == 0 and len(prev_result.get("clusters") or []) > 0:
                    prev_cl = prev_result["clusters"]
                    print(f"  [HARVEST] Merge-back: keeping {len(prev_cl)} clusters from previous harvest (current returned 0)", flush=True)
                    result["clusters"] = prev_cl
                    result["totalClusters"] = len(prev_cl)

            _acct_id = account.get("id") if account else "default"
            _acct_label = (account.get("label") or account.get("id")) if account else "Default Account"
            if _paging_failures:
                _kept_n = 0
                if prev_result:
                    result["systems"], _kept_n = _keep_unseen_systems(result.get("systems"), prev_result.get("systems"))
                    result["totalSystems"] = len(result["systems"])
                _harvest_notes.append(f"the systems list ended early ({'; '.join(_paging_failures[:3])}), so the harvest is incomplete; "
                                      + (f"{_kept_n} systems of the previous harvest that this one lacks were kept" if _kept_n else "the previous harvest had nothing further to keep"))
            if _lv_unfetched:
                _lv_kept = _keep_unfetched_lun_data(result.get("systems"), prev_result.get("systems") if prev_result else None, _lv_unfetched)
                print(f"  [HARVEST] LUN/volume list missing for {len(_lv_unfetched)} systems; {_lv_kept} kept from the previous harvest", flush=True)
                _harvest_notes.append(f"the LUN and volume list did not come back for {len(_lv_unfetched)} systems; {_lv_kept} of them kept the previous harvest's summary")
            _risk_bad, _case_bad, _au = sorted(k for k, bad in _risk_err.items() if bad), sorted(k for k, bad in _case_err.items() if bad), _auth_stats()
            if _risk_bad or _case_bad or _au["refused"]:
                _why = []
                if _risk_bad:
                    _why.append(f"the risk query failed for {len(_risk_bad)} of {len(_risk_err)} watchlists")
                if _case_bad:
                    _why.append(f"the case query failed for {len(_case_bad)} of {len(_case_err)} watchlists")
                if _au["refused"]:
                    _why.append(f"Active IQ refused the access token on {_au['refused']} calls even after it was renewed")
                _kept_f = _keep_unseen_findings(result, prev_result, risks=bool(_risk_bad), cases=bool(_case_bad), reference=True) if prev_result else {"risks": 0, "cases": 0, "reference": 0}
                _harvest_notes.append("; ".join(_why) + f", so this harvest is incomplete; kept from the previous harvest: risks of {_kept_f['risks']} systems, cases of {_kept_f['cases']} systems, {_kept_f['reference']} lists")
            _harvest_guard(db, _acct_id or "default", _acct_label or "default", result, prev_result, _harvest_notes)
            if account:
                _save_harvest_account(db, _acct_id or "default", _acct_label or "default", result, duration_ms)
            else:
                _save_harvest(db, result, duration_ms)
            try:   # watchlists retired in Active IQ and systems it no longer reports are kept (register + archive), never deleted
                import watchlist_archive as _wla
                _wr = _wla.update(db, _acct_id or "default", prev_result, result)
                db.commit()
                _wr['fromHistory'] = 0   # reporting_systems still holds the previous state here, so the history check runs after it is rewritten (below)
                if _wr.get("retiredWatchlists") or _wr.get("archived") or _wr.get("restored") or _wr.get("skipped") or _wr.get("error"):
                    print(f"  [HARVEST] Watchlist archive: {_wr.get('retiredWatchlists', 0)} watchlist(s) retired, {_wr.get('archived', 0)} system(s) archived, {_wr.get('restored', 0)} returned" + (f"; {_wr['skipped']}" if _wr.get("skipped") else "") + (f"; ERROR {_wr['error']}" if _wr.get("error") else ""), flush=True)
            except Exception as _e:
                print(f"  [HARVEST] WARNING: watchlist archive not updated ({str(_e)[:120]})", flush=True)
            _capture_snapshots(db, result)
            _populate_reporting_tables(db, _acct_id or "default", _acct_label or "default", result)
            try:   # every system ever harvested stays in ARIA: anything with daily history that no account reports now is archived
                import watchlist_archive as _wla2
                _nb = _wla2.backfill_from_snapshots(db); db.commit()
                if _nb:
                    print(f"  [HARVEST] Watchlist archive: {_nb} system(s) with daily history added from the history", flush=True)
            except Exception as _e:
                print(f"  [HARVEST] WARNING: archive history check failed ({str(_e)[:120]})", flush=True)
            _maybe_send_webhook_alert(db, result, _acct_label or "default")
            if _raw_defer is not None:   # several accounts in one sync: the capture (up to three hours) waits until every account has been harvested
                _raw_defer.append((account, list(watchlist_ids or _early_watchlists or [])))
            else:
                _raw_capture(db, token, _acct_id or "default", list(watchlist_ids or _early_watchlists or []), _phase)
        finally:
            db.close()

        # Trigger background enrichment for all versions found in this harvest
        # Non-blocking: runs in a separate daemon thread so it never delays the response
        try:
            t = threading.Thread(
                target=_enrich_all_versions,
                args=(result,),
                daemon=True
            )
            t.start()
            print("  [ENRICH] Post-harvest enrichment thread started.", flush=True)
        except Exception as _te:
            print(f"  [ENRICH] Could not start enrichment thread: {_te}", flush=True)

        _rh, _rm = _resume_finish(True)
        if _rh:
            print(f"  [HARVEST] Resume cache: {_rh} calls replayed, {_rm} fetched from Active IQ", flush=True)
        _renewed, _refused = _auth_end()
        if _renewed or _refused:
            print(f"  [HARVEST] Access token renewed {_renewed} time(s); {_refused} call(s) were still refused", flush=True)
        return result

    except Exception as e:
        _last_sync_error = str(e)
        _rh, _rm = _resume_finish(False)
        print(f"  [HARVEST] Harvest interrupted; {_resume['stored']} answers kept so the next run resumes from here", flush=True)
        raise
    finally:
        _resume.update({"dir": None, "thread": None})
        _auth_end()
        with _sync_lock:
            _is_syncing = False


_sync_all_guard = threading.Lock()


def _sync_all_accounts(extra_watchlist_ids=None, only_labels=None):
    """Harvest every configured account, one at a time.

    Sequential (not parallel/threaded) on purpose: each account is a separate
    Active IQ credential/token exchange, and hammering NetApp's API with N
    concurrent OAuth exchanges + GraphQL queries is both impolite and more
    likely to trip rate limiting than doing them one after another. A failure
    on one account is logged and does not stop the remaining accounts from
    syncing — one customer's expired token shouldn't block everyone else's data.

    Returns {"succeeded": [account_id, ...], "failed": {account_id: error_str}}.
    """
    # One loop at a time. A second loop used to start while the first was between accounts, wipe the progress display and fail every account at once with
    # "Sync already in progress" (the screen then named the wrong account); it now steps aside without touching anything.
    if not _sync_all_guard.acquire(blocking=False):
        print("  [MULTI-ACCOUNT] A sync of all accounts is already running: nothing started", flush=True)
        return {"succeeded": [], "failed": {}}
    try:
        return _sync_all_accounts_run(extra_watchlist_ids, only_labels)
    finally:
        _sync_all_guard.release()


_raw_defer = None   # list while a multi-account sync runs: the accounts whose raw capture is left until all are harvested


def _deferred_raw_captures(items):
    """Run the raw capture for accounts whose harvest has finished (a fresh access token each: the first harvest may have taken most of an hour). Never raises."""
    db = _init_db()
    try:
        for acct, wls in items:
            try:
                rt = _clean_token((acct or {}).get("refreshToken"))
                if not rt:
                    continue
                st, raw = _rest("access_token", refresh_token=rt)
                tok = json.loads(raw.decode("utf-8", errors="replace")).get("access_token") if st == 200 else None
                if not tok:
                    print(f"  [RAW] Token exchange failed for '{acct.get('label') or acct.get('id')}'; capture skipped", flush=True)
                    continue
                _auth_begin(rt, tok)
                _harvest_progress.clear()
                _harvest_progress.update({"account": acct.get("label") or acct.get("id"), "accountIndex": 1, "accountTotal": 1, "accountStartedAt": time.time()})
                _raw_capture(db, tok, acct.get("id") or "default", wls, lambda label: _harvest_progress.update({"phase": str(label)[:60], "phaseStartedAt": time.time()}))
            except Exception as e:
                print(f"  [RAW] Deferred capture failed: {e}", flush=True)
            finally:
                try:
                    _auth_end()
                except Exception:
                    pass
    finally:
        db.close()


def _sync_all_accounts_run(extra_watchlist_ids=None, only_labels=None):
    global _raw_defer
    accounts = _get_accounts()
    if only_labels:   # an account added after the last sync: the accounts with a fresh cache are not harvested again
        accounts = [a for a in accounts if (a.get("label") or a.get("id")) in only_labels or a.get("id") in only_labels] or accounts
    if not accounts:
        raise Exception("setup_required: No Active IQ accounts configured — open Settings & Config to add at least one")

    succeeded, failed = [], {}
    _raw_defer = [] if len(accounts) > 1 else None
    for _i, acct in enumerate(accounts):
        acct_label = acct.get("label") or acct.get("id")
        _harvest_progress.clear()
        _harvest_progress.update({"account": acct_label, "accountIndex": _i + 1, "accountTotal": len(accounts), "accountStartedAt": time.time()})
        print(f"  [MULTI-ACCOUNT] Syncing account '{acct_label}' ({acct.get('id')})...", flush=True)
        try:
            _do_full_harvest(watchlist_ids=extra_watchlist_ids, account=acct)
            succeeded.append(acct.get("id"))
            _clear_account_failure(acct.get("id"))
        except Exception as e:
            print(f"  [MULTI-ACCOUNT] Account '{acct_label}' failed: {e}", flush=True)
            if "Sync already in progress" not in str(e):   # an overlapping run says nothing about the connection
                _record_account_failure(acct.get("id"), acct_label, e)
            import traceback as _tb; _tb.print_exc()
            failed[acct.get("id")] = str(e)
    _pending, _raw_defer = (_raw_defer or []), None
    print(f"  [MULTI-ACCOUNT] Done: {len(succeeded)} succeeded, {len(failed)} failed", flush=True)
    if _pending:
        _deferred_raw_captures(_pending)
    return {"succeeded": succeeded, "failed": failed}


def _raw_only_sync(max_age_hours=4):
    """Start-up shortcut. A server restart used to start a full harvest (about half an hour) before anything else. When every account's cached harvest is younger than
    max_age_hours there is nothing to scan again: only the full capture of published fields is run for the accounts that are due for it, and the harvest waits for its
    normal interval. Returns True when it handled the start (nothing else to do now), False when a full harvest is needed (no cache, an old cache, no token...)."""
    global _is_syncing
    if _dark_on() or _no_auto_harvest():
        return False
    try:
        accounts = _get_accounts()
    except Exception:
        return False
    if not accounts:
        return False
    db = _init_db()
    try:
        for acct in accounts:
            row = None
            try:
                row = db.execute("SELECT harvested_at FROM harvest_cache_meta WHERE account_id = ?", (acct.get("id"),)).fetchone()
            except Exception:
                pass
            if not row or not row[0]:
                return False
            try:
                when = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
            except Exception:
                return False
            if datetime.now(timezone.utc) - when > timedelta(hours=max_age_hours):
                return False
        if str(SCRIPT_DIR / "tools") not in sys.path:
            sys.path.insert(0, str(SCRIPT_DIR / "tools"))
        import aiq_raw_capture as rc
        rc.init_db(db)
        due = [a for a in accounts if rc.enabled() and rc.due(db, a.get("id") or "default")]
        print(f"  [BACKGROUND] Every cached harvest is under {max_age_hours} hours old: no new harvest at start-up"
              + (f"; capturing the published fields for {len(due)} account(s)" if due else ""), flush=True)
        for acct in due:
            with _sync_lock:
                if _is_syncing:
                    return True
                _is_syncing = True
            try:
                rt = _clean_token(acct.get("refreshToken"))
                if not rt:
                    print(f"  [RAW] Account '{acct.get('label') or acct.get('id')}' has no refresh token; capture skipped", flush=True)
                    continue
                _harvest_progress.clear()
                _harvest_progress.update({"account": acct.get("label") or acct.get("id"), "accountIndex": 1, "accountTotal": 1, "accountStartedAt": time.time()})
                st, raw = _rest("access_token", refresh_token=rt)
                if st != 200:
                    print(f"  [RAW] Token exchange rejected (HTTP {st}); capture skipped", flush=True)
                    continue
                tok = json.loads(raw.decode("utf-8", errors="replace")).get("access_token")
                if not tok:
                    print("  [RAW] The token exchange returned no access token; capture skipped", flush=True)
                    continue
                _auth_begin(rt, tok)
                wls = [w.strip() for w in str(acct.get("watchlistId") or "").split(",") if w.strip()]
                if not wls:
                    wst, wraw = _rest("watchlist_list", token=tok)
                    if wst == 200:
                        wls = [w.get("watchlist_id") for w in ((json.loads(wraw.decode("utf-8", errors="replace")).get("results") or {}).get("watchlist") or []) if isinstance(w, dict) and w.get("watchlist_id")]
                _raw_capture(db, tok, acct.get("id") or "default", wls, lambda label: _harvest_progress.update({"phase": str(label)[:60], "phaseStartedAt": time.time()}))
            finally:
                try:
                    _auth_end()
                except Exception:
                    pass
                with _sync_lock:
                    _is_syncing = False
                _harvest_progress.clear()
        return True
    finally:
        db.close()


def _estate_checked(result):
    """Run the estate rules (tools/estate_check.py) over the systems of a cached harvest: safe corrections in place, the rest listed under `estateCheck`. Never stops a read."""
    try:
        if isinstance(result, dict) and isinstance(result.get("systems"), list):
            import estate_check
            result["estateCheck"] = estate_check.normalise(result["systems"])
    except Exception as e:
        print(f"  [ESTATE] check skipped: {e}", flush=True)
    return result


def _get_merged_harvest(db, account_id=None):
    """Read cached harvest data for the dashboard. With no account_id, merges
    every currently-configured account's cached result into one unified fleet
    view (this is the default — the whole point of multi-account support is
    not having to pick one). Pass account_id to scope to a single account
    instead.

    Cache rows are filtered down to accounts still present in aiq_config.json
    ("default" is always allowed, for the legacy single-token path) — an
    account removed from config stops appearing in the merged view instead of
    haunting it forever as an orphaned cache row that can never be refreshed
    or explained.
    """
    if account_id:
        result, meta = _load_cached_account(db, account_id)
        return _estate_checked(result), [meta] if meta else []
    all_cached = _load_all_accounts_cached(db)
    configured_ids = {a["id"] for a in _get_accounts()} | {"default"}
    all_cached = [(acct_id, result, meta) for acct_id, result, meta in all_cached if acct_id in configured_ids]
    if not all_cached:
        # No per-account cache yet (fresh install, never synced) — fall back
        # to the legacy singleton table in case it has pre-migration data.
        result, meta = _load_cached(db)
        return result, [meta] if meta else []
    merged = _merge_account_results([(acct_id, result, meta) for acct_id, result, meta in all_cached])
    metas = [meta for _acct_id, _result, meta in all_cached]
    return _estate_checked(merged), metas


def _enrich_all_versions(harvest_result):
    """
    Post-harvest enrichment pass.
    Extracts every unique software version string from the harvested systems
    and enriches it via the existing fetchers, writing results to enrich_cache.
    Skips any version that was already enriched within the last 6 days.
    Rate-limited to 1 request/second to be polite to public servers.
    """
    systems = harvest_result.get('systems', [])
    if not systems:
        return

    # Collect unique (version, platform_family) pairs
    to_enrich = {}  # key → (enrich_type, version_string)

    # ── Shared StorageGRID platform detector ──────────────────────────────────
    # Active IQ API returns platformType as raw codes (e.g. 'SG6160', 'SG5712',
    # 'SGF6112', 'SG100', 'SG1000') — NOT the human-readable prefix 'StorageGRID'.
    # We must test every known SG family prefix to avoid misclassifying these nodes
    # as ONTAP (which causes wrong enrichment type, wrong security bulletins, and
    # wrong version catalogue lookups — the corporate-network specific bug).
    def _is_storagegrid_platform(platform_str, system_type='', product_type=''):
        p = platform_str.lower()
        st = system_type.lower()
        pt = product_type.lower()
        return (
            'storagegrid' in p or 'webscale' in p or
            # SG6xxx family: SG6060, SG6160, SG6112, SG6024, SG6000-CN…
            'sg60' in p or 'sg61' in p or 'sg62' in p or 'sg6' in p or
            # SG5xxx family: SG5712, SG5760, SG5612…
            'sg5' in p or
            # SGF6xxx family: SGF6112, SGF6024, SGF6112-C…
            'sgf' in p or
            # SG100 / SG1000 admin nodes
            'sg100' in p or 'sg1000' in p or
            # Catch-all: any 'sg' prefix followed by digits (future SG families)
            (p.startswith('sg') and any(c.isdigit() for c in p[2:4])) or
            # systemType / productType fields
            st == 'storagegrid' or
            'storagegrid' in pt or 'object' in pt
        )

    for sys in systems:
        ver = sys.get('osVersion') or sys.get('ontapVersion') or sys.get('softwareVersion') or ''
        if not ver or len(ver) < 4:
            continue
        platform = sys.get('platform') or sys.get('platformModel') or sys.get('platformType') or ''
        sys_type = sys.get('systemType') or ''
        prod_type = sys.get('productType') or ''
        # Active IQ files some StorageGRID appliance storage controllers (E-Series number models such as 2806) under StorageGRID: their version is SANtricity OS
        _ctl = bool(re.match(r'^(28|29|40|57)\d{2}$', str(sys.get('model') or '').strip()))
        if _is_storagegrid_platform(platform, sys_type, prod_type) and not _ctl:
            etype = 'sg-version'
        elif (_ctl or any(k in platform.lower() for k in ('e-series', 'ef6', 'ef3', 'e5700', 'e2800', 'ef50', 'ef80', 'e4000'))
              or sys_type.lower() in ('eseries', 'e-series', 'e_series')
              or prod_type.lower() in ('eseries', 'e-series', 'e_series', 'santricity')):
            etype = 'santricity-version'
        else:
            etype = 'ontap-version'
        cache_key = f'{etype}:{ver}'
        to_enrich[cache_key] = (etype, ver)

    if not to_enrich:
        return

    print(f"  [ENRICH] Post-harvest: checking {len(to_enrich)} unique version(s)...", flush=True)
    db = _init_db()
    try:
        enriched_count = 0
        skipped_count = 0
        for cache_key, (etype, ver) in to_enrich.items():
            try:
                # Check if already cached and fresh (within 6 days)
                row = db.execute(
                    "SELECT fetched_at FROM enrich_cache WHERE cache_key = ?",
                    (cache_key,)
                ).fetchone()
                if row:
                    # Already cached — skip unless stale (> 6 days handled by purge on init)
                    skipped_count += 1
                    continue

                # Fetch from public source
                data = None
                if etype == 'ontap-version':
                    data = fetch_ontap_version_info(ver)
                elif etype == 'sg-version':
                    data = fetch_sg_version_info(ver)
                elif etype == 'santricity-version':
                    data = fetch_santricity_version_info(ver)

                if data:
                    fetched_at = datetime.now(timezone.utc).isoformat()
                    db.execute(
                        'INSERT OR REPLACE INTO enrich_cache (cache_key, result_json, fetched_at, source) VALUES (?, ?, ?, ?)',
                        (cache_key, json.dumps(data), fetched_at, 'docs.netapp.com')
                    )
                    db.commit()
                    enriched_count += 1
                    print(f"  [ENRICH] {cache_key} — OK", flush=True)

                # Rate limit: 1 req/sec to be polite
                time.sleep(1.0)

            except Exception as _e:
                print(f"  [ENRICH] {cache_key} failed: {_e}", flush=True)
                continue
        print(f"  [ENRICH] Post-harvest complete: {enriched_count} enriched, {skipped_count} already cached.", flush=True)

        print("  [ENRICH] Refreshing version catalog...", flush=True)
        try:
            catalog = fetch_latest_version_catalog()
            if catalog:
                db.execute(
                    'INSERT OR REPLACE INTO enrich_cache (cache_key, fetched_at, result_json, source) VALUES (?, ?, ?, ?)',
                    ('_catalog:versions', datetime.now(timezone.utc).isoformat(), json.dumps(catalog), 'docs.netapp.com')
                )
                db.commit()
        except Exception as e:
            print(f"  [ENRICH] Failed to refresh version catalog: {e}", flush=True)

    finally:
        db.close()


def _background_sync(only_labels=None):
    """Run a full harvest in the background. Errors are logged, not raised."""
    if _dark_on():
        return          # dark site mode: Active IQ is not used
    if _no_auto_harvest():
        print("  [BACKGROUND] Development server: no harvest is started (ARIA_NO_AUTO_HARVEST)", flush=True)
        return
    try:
        # Read all watchlist IDs from config for background sync.
        # These are the LEGACY top-level fields (see _get_accounts()'s docstring:
        # "treated as account id=default whenever no accounts array is present").
        # Only meaningful in single-account mode -- once an "accounts" array is
        # configured, applying this as extra_watchlist_ids would scope EVERY
        # account's harvest to whichever watchlist happens to be sitting in the
        # stale top-level field (a leftover from before multi-account was set
        # up), not just the account it actually belongs to. Confirmed live:
        # this cross-contaminated a second account's risks/cases queries with
        # the first account's watchlist ID, silently zeroing them out via a
        # privilege error caught deep in the scoped-fetch retry logic.
        wl_ids = []
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
            if not cfg.get("accounts"):
                # Support both new watchlistIds (comma-sep) and legacy watchlistId (single).
                # Only use watchlistId (legacy) if watchlistIds is empty; ignore placeholder 'wl_prod'.
                ids_str = cfg.get("watchlistIds") or cfg.get("watchlist_id") or ""
                if not ids_str:
                    legacy = cfg.get("watchlistId") or ""
                    if legacy and legacy != "wl_prod" and not legacy.startswith("wl_"):
                        ids_str = legacy
                wl_ids = [w.strip() for w in ids_str.split(",") if w.strip()]
        except Exception:
            pass
        scope_msg = f" ({len(wl_ids)} watchlist(s))" if wl_ids else " (all systems)"
        accounts = _get_accounts()
        print(f"  [BACKGROUND] Starting background re-sync{scope_msg} across {len(accounts)} account(s)...", flush=True)
        _sync_all_accounts(extra_watchlist_ids=wl_ids, only_labels=only_labels)
        global _resync_pending
        _again = 0
        while _resync_pending and _again < 2:   # a Refresh was pressed during this run: scan again so nothing added meanwhile is missed
            _resync_pending = False
            _again += 1
            print("  [BACKGROUND] A refresh was requested during the run: scanning Active IQ again...", flush=True)
            _sync_all_accounts(extra_watchlist_ids=wl_ids)
        _resync_pending = False
        print("  [BACKGROUND] Background re-sync complete.", flush=True)
        # Trigger enrichment scan after harvest — both groups. The fast group
        # (CVE/KEV/PSIRT/EPSS + OS version catalog) already ran on every
        # harvest; the slow-crawl group (firmware baselines, EOA/IMT, switch
        # firmware, and new-platform/hardware discovery) previously ONLY ran
        # on its own independent 7-day timer, so a fleet could go a full week
        # without a harvest ever refreshing platform/switch/firmware/drive/
        # card data even if the user was syncing constantly. Both calls are
        # cheap to make often: each sub-scanner inside _do_kb_scan checks its
        # own file's staleness first and no-ops in milliseconds if nothing is
        # actually due, so this does not mean re-hitting docs.netapp.com/
        # GitHub/PyPI on every single harvest — only when data has genuinely
        # gone stale.
        global _enrichment_scheduler
        if _enrichment_scheduler:
            if not _enrichment_scheduler._running:
                print('  [BACKGROUND] Triggering post-harvest fast enrichment scan...', flush=True)
                _enrichment_scheduler.run_now()
            if not _enrichment_scheduler._kb_running:
                print('  [BACKGROUND] Checking platform/switch/firmware/hardware freshness (staleness-gated)...', flush=True)
                _enrichment_scheduler.run_kb_now()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"  [BACKGROUND] Sync failed: {e}", flush=True)



# ─────────────────────────────────────────────────────────────────────
# Enrichment Engine — public-source data fetchers
# ─────────────────────────────────────────────────────────────────────

import re as _re
import html as _html
from html.parser import HTMLParser

_ENRICH_UA = 'AIQ-Advisor/1.0 (enrichment; public data only)'


def _enrich_fetch(url, timeout=12, extra_headers=None):
    """Fetch URL, return (text, error). Uses the shared proxy-aware opener so that
    on corporate networks (Zscaler/WPAD) the request is correctly routed through
    the system HTTP proxy — docs.netapp.com, nvd.nist.gov, security.netapp.com
    are all proxied on corporate networks and fail silently without this.
    Falls back to a cert-store refresh + opener rebuild on any TLS error.
    extra_headers: optional dict merged into the request (e.g. NVD's apiKey,
    which NVD API 2.0 only accepts as a header — passing it as a query string
    parameter silently 404s regardless of whether the key is valid)."""
    global _opener_cache
    headers = {'User-Agent': _ENRICH_UA}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    try:
        with _get_opener().open(req, timeout=timeout) as r:
            return r.read().decode('utf-8', errors='replace'), None
    except ssl.SSLError as e:
        # Auto-refresh cert store, rebuild opener, and retry once
        _refresh_ssl_ctx()
        _opener_cache = None  # force rebuild with refreshed SSL context
        try:
            with _get_opener().open(req, timeout=timeout) as r:
                return r.read().decode('utf-8', errors='replace'), None
        except Exception as e2:
            return None, str(e2)
    except Exception as e:
        err_str = str(e)
        # Also catch TLS errors wrapped inside urllib exceptions (e.g. from proxy)
        if any(k in err_str for k in ('SSL', 'CERTIFICATE', 'certificate verify failed',
                                       'UNABLE_TO_VERIFY', 'DEPTH_ZERO', 'CERT_UNTRUSTED')):
            _refresh_ssl_ctx()
            _opener_cache = None
            try:
                with _get_opener().open(req, timeout=timeout) as r:
                    return r.read().decode('utf-8', errors='replace'), None
            except Exception as e2:
                return None, str(e2)
        return None, err_str


def _strip_html_tags(text):
    """Remove HTML tags, decode entities, collapse whitespace. Skips <script>/<style> content."""
    class Stripper(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []
            self._skip = False
        def handle_starttag(self, tag, attrs):
            if tag.lower() in ('script', 'style', 'noscript', 'svg'):
                self._skip = True
        def handle_endtag(self, tag):
            if tag.lower() in ('script', 'style', 'noscript', 'svg'):
                self._skip = False
        def handle_data(self, data):
            if not self._skip:
                self.parts.append(data)
    s = Stripper()
    s.feed(text)
    cleaned = ' '.join(s.parts)
    cleaned = _re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


def fetch_cve_nvd(cve_id, api_key=None):
    """
    Query NIST NVD API v2 for a CVE.
    Returns dict: {id, description, cvss, severity, publishedDate, references, affectedVersions}
    or None on failure.

    Rate-limited to respect NVD's 5 requests / 30 seconds (no API key) or
    50 requests / 30 seconds (with API key).
    """
    # ── Rate limiter: token bucket ─────────────────────────────────────────────
    if not hasattr(fetch_cve_nvd, '_timestamps'):
        fetch_cve_nvd._timestamps = []
    window = 30  # seconds
    max_calls = 50 if api_key else 5
    now = time.time()
    fetch_cve_nvd._timestamps = [t for t in fetch_cve_nvd._timestamps if now - t < window]
    if len(fetch_cve_nvd._timestamps) >= max_calls:
        sleep_time = window - (now - fetch_cve_nvd._timestamps[0]) + 0.5
        if sleep_time > 0:
            time.sleep(sleep_time)
        fetch_cve_nvd._timestamps = [t for t in fetch_cve_nvd._timestamps if time.time() - t < window]
    fetch_cve_nvd._timestamps.append(time.time())

    url = f'https://services.nvd.nist.gov/rest/json/cves/2.0?cveId={urllib.parse.quote(cve_id)}'
    # NVD API 2.0 only accepts apiKey as an HTTP header — passing it as a query
    # string parameter silently 404s regardless of whether the key is valid.
    text, err = _enrich_fetch(url, extra_headers={'apiKey': api_key} if api_key else None)
    if err or not text:
        return None
    try:
        data = json.loads(text)
        items = data.get('vulnerabilities', [])
        if not items:
            return {'id': cve_id, 'status': 'not_found'}
        vuln = items[0].get('cve', {})
        # Description
        descs = vuln.get('descriptions', [])
        desc = next((d['value'] for d in descs if d.get('lang') == 'en'), '')
        # CVSS — prefer v3.1, fallback v3.0, v2
        metrics = vuln.get('metrics', {})
        cvss_score = None
        severity = None
        for key in ('cvssMetricV31', 'cvssMetricV30', 'cvssMetricV2'):
            if key in metrics and metrics[key]:
                m = metrics[key][0].get('cvssData', {})
                cvss_score = m.get('baseScore') or metrics[key][0].get('impactScore')
                severity = m.get('baseSeverity') or metrics[key][0].get('baseSeverity', '')
                break
        # Published date
        published = vuln.get('published', '')[:10]
        # References
        refs = [r.get('url', '') for r in vuln.get('references', [])[:5]]
        # Affected versions from CPE
        affected = []
        for cfg in vuln.get('configurations', []):
            for node in cfg.get('nodes', []):
                for cpe in node.get('cpeMatch', []):
                    if cpe.get('vulnerable'):
                        vi = cpe.get('versionStartIncluding', '')
                        ve = cpe.get('versionEndExcluding', '')
                        ve2 = cpe.get('versionEndIncluding', '')
                        if vi or ve or ve2:
                            affected.append(f">={vi}" if vi else '' + (f' <{ve}' if ve else '') + (f' <={ve2}' if ve2 else ''))
        return {
            'id': cve_id,
            'description': desc,
            'cvss': cvss_score,
            'severity': (severity or 'UNKNOWN').upper(),
            'publishedDate': published,
            'references': refs,
            'affectedVersions': '; '.join(affected[:3]) if affected else 'See NVD for affected versions'
        }
    except Exception as e:
        return {'id': cve_id, 'error': str(e)}


def fetch_netapp_psirt(advisory_id):
    """
    Fetch a single NetApp PSIRT advisory from NetApp's own JSON API.
    Returns dict: {id, title, description, severity, affectedProducts, publishedDate, link}

    security.netapp.com is a client-rendered SPA (Create React App) -- the raw
    HTML for any page there is just a `<div id="root">` shell with no advisory
    content, so scraping it with regex (the old approach) always found nothing.
    The SPA itself calls a plain JSON API to render; this hits that same API
    directly. Discovered via the browser's network panel while the SPA loaded
    a real advisory page: GET /adv_api/advisory/{adv_id}/ -> {"status":
    "success", "advisory": {...}}.
    """
    url = f'https://security.netapp.com/adv_api/advisory/{urllib.parse.quote(advisory_id)}/'
    text, err = _enrich_fetch(url)
    if err and '404' in str(err):
        return {'id': advisory_id, 'error': 'not found'}   # NetApp publishes no advisory with this ID
    if err or not text:
        return None
    try:
        data = json.loads(text)
        adv = data.get('advisory') or {}
        if not adv:
            return {'id': advisory_id, 'error': 'not found'}
        severity = 'UNKNOWN'
        scoring_calc = adv.get('kb_scoring_calc') or []
        if scoring_calc:
            severity = (scoring_calc[0].get('range') or 'UNKNOWN').upper()
        return {
            'id': advisory_id,
            'title': adv.get('kb_title') or advisory_id,
            'description': (adv.get('kb_summary') or '')[:800],
            'severity': severity,
            'cve': adv.get('kb_cve') or [],
            'published': (adv.get('published_date') or '')[:10],
            'link': f'https://security.netapp.com/advisory/{advisory_id}/',
            '_raw': adv,
        }
    except Exception as e:
        return {'id': advisory_id, 'error': str(e)}



# ── Advisory resolutions ─────────────────────────────────────────────────────
# For every NetApp advisory a finding refers to, keep what an engineer needs to fix it: the products it affects, the
# published workaround and the fixed releases per product. Filled in the background from NetApp's advisory JSON API,
# cached on disk, and read by the browser (GET /api/advisory-resolutions) so each finding can say "upgrade to at least X",
# "do Y" or "this advisory does not apply to this system" without a manual lookup.
ADV_RES_PATH = SCRIPT_DIR / "data" / "advisory_resolutions.json"
_ADV_RES = None
_ADV_RES_LOCK = threading.Lock()
_ADV_RES_INFLIGHT = set()
_ADV_RES_POOL = ThreadPoolExecutor(max_workers=4)


def _adv_plain(t, limit=1500):
    """HTML fragment from an advisory -> plain text (line breaks kept, tags and entities removed)."""
    t = str(t or '')
    t = re.sub(r'(?i)<\s*(br|/p|/li|/div|/tr)\s*/?>', '\n', t)
    t = re.sub(r'(?i)<\s*li[^>]*>', '- ', t)
    t = re.sub(r'<[^>]+>', '', t)
    t = html.unescape(t)
    t = re.sub(r'[ \t\r\f\v]+', ' ', t)
    t = re.sub(r'\n\s*\n+', '\n', t).strip()
    return t[:limit]


def _adv_compact(adv_id, adv):
    fixes = []
    for fx in (adv.get('kb_fixes') or []):
        vers, links = [], []
        for f in (fx.get('fixes') or []):
            lk = f.get('link') or ''
            if not lk:
                continue
            links.append(lk)
            tail = lk.rstrip('/').rsplit('/', 1)[-1]
            if re.match(r'^\d', tail) and tail not in vers:
                vers.append(tail)
        fixes.append({'product': fx.get('product') or '', 'versions': vers, 'links': links[:3],
                      'wontfix': bool(fx.get('wontfix')), 'instructions': _adv_plain(fx.get('instructions'), 500),
                      'eos': fx.get('eos_link') or ''})
    sc = (adv.get('kb_scoring_calc') or [{}])[0] or {}
    return {'id': adv_id, 'cve': adv.get('kb_cve') or [], 'title': adv.get('kb_title') or adv_id,
            'score': sc.get('score'), 'severity': str(sc.get('range') or '').lower(),
            'modified': str(adv.get('modified_date') or adv.get('updated_date') or '')[:19],
            'published': (adv.get('published_date') or '')[:10],
            'workaround': _adv_plain(adv.get('kb_workarounds')), 'fixes': fixes,
            'affected': list(adv.get('kb_affected_list') or []),
            'unaffected': list(adv.get('kb_unaffected_list') or []),
            'investigating': list(adv.get('kb_investigating_list') or []),
            'fetched': datetime.now(timezone.utc).isoformat()[:19]}


def _resolution_rules():
    """resolution_rules.json (a copy in data/ overrides it): how findings are matched to advisory products and worded. Read on every
    request so an edit takes effect on the next page load, with no restart."""
    for path in (SCRIPT_DIR / "data" / "resolution_rules.json", SCRIPT_DIR / "resolution_rules.json"):
        try:
            if path.exists():
                return json.loads(path.read_text(encoding='utf-8'))
        except Exception as e:
            print(f'  [ADVISORY] could not read {path.name}: {e}', flush=True)
    return {}


ADV_INDEX_PATH = SCRIPT_DIR / "data" / "advisory_index.json"
_ADV_INDEX = None            # {'fetched': iso, 'byCve': {CVE: [advisory ids]}, 'count': n}
_ADV_INDEX_BUILDING = False


def _adv_index_build():
    """Download NetApp's complete advisory list once (it is one large response) and keep only the CVE -> advisory id map."""
    global _ADV_INDEX, _ADV_INDEX_BUILDING
    try:
        text, err = _enrich_fetch('https://security.netapp.com/adv_api/advisory/?limit=10000', timeout=240)
        if err or not text:
            print(f'  [ADVISORY] index download failed: {err}', flush=True)
            return
        items = (json.loads(text).get('advisories')) or []
        by, mod = {}, {}
        for a in items:
            aid = str(a.get('ntap_advisory_id') or a.get('adv_id') or '').lower()
            mod[aid] = str(a.get('modified_date') or a.get('updated_date') or '')[:19]
            for c in a.get('kb_cve') or []:
                by.setdefault(str(c).upper(), []).append(aid)
        idx = {'fetched': datetime.now(timezone.utc).isoformat()[:19], 'count': len(items), 'byCve': by, 'mod': mod}
        ADV_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = ADV_INDEX_PATH.with_suffix('.tmp'); tmp.write_text(json.dumps(idx), encoding='utf-8'); tmp.replace(ADV_INDEX_PATH)
        with _ADV_RES_LOCK:
            _ADV_INDEX = idx
        print(f'  [ADVISORY] index built: {len(items)} advisories, {len(by)} CVEs', flush=True)
    except Exception as e:
        print(f'  [ADVISORY] index build error: {e}', flush=True)
    finally:
        _ADV_INDEX_BUILDING = False


def _adv_index_get():
    """The CVE index when it is on disk and under a day old; otherwise start a background rebuild (and use the old copy meanwhile)."""
    global _ADV_INDEX, _ADV_INDEX_BUILDING
    with _ADV_RES_LOCK:
        if _ADV_INDEX is None and ADV_INDEX_PATH.exists():
            for _try in range(4):   # a read that fails right after the file was rewritten (a synchronised drive holds it for a moment) is retried before the index counts as missing
                try:
                    _ADV_INDEX = json.loads(ADV_INDEX_PATH.read_text(encoding='utf-8'))
                    break
                except OSError:
                    _ADV_INDEX = None
                    time.sleep(0.4)
                except Exception:
                    _ADV_INDEX = None
                    break
        idx = _ADV_INDEX
        stale = True
        if idx:
            try:
                stale = datetime.now(timezone.utc) - datetime.fromisoformat(idx['fetched']).replace(tzinfo=timezone.utc) > timedelta(hours=24)
            except Exception:
                stale = True
        if stale and not _ADV_INDEX_BUILDING:
            _ADV_INDEX_BUILDING = True
            threading.Thread(target=_adv_index_build, daemon=True).start()
    return idx


def _adv_res_load():
    """The cached advisory resolutions. A read that fails (the data folder is on a synchronised drive, whose client can hold a file for a moment right after it was
    rewritten) is retried and is never cached as an empty store: an empty store would hide every resolution from the page and the next save would write it over the real file.
    A file that is read but is not valid JSON is kept as a .bad copy and replaced by an empty store."""
    global _ADV_RES
    with _ADV_RES_LOCK:
        if _ADV_RES is None:
            if not ADV_RES_PATH.exists():
                _ADV_RES = {}
                return _ADV_RES
            last = None
            for _try in range(6):
                try:
                    txt = ADV_RES_PATH.read_text(encoding='utf-8')
                except OSError as e:
                    last = e
                    time.sleep(0.5)
                    continue
                try:
                    _ADV_RES = json.loads(txt)
                except ValueError as e:
                    try:
                        ADV_RES_PATH.replace(ADV_RES_PATH.with_suffix('.bad'))
                    except OSError:
                        pass
                    print(f'  [ADVISORY] {ADV_RES_PATH.name} is not valid JSON ({e}); kept as .bad, starting empty', flush=True)
                    _ADV_RES = {}
                return _ADV_RES
            print(f'  [ADVISORY] could not read {ADV_RES_PATH.name}: {last}; the resolutions are not cached and nothing is saved over the file', flush=True)
            return {}
        return _ADV_RES


def _adv_res_save():
    with _ADV_RES_LOCK:
        if _ADV_RES is None:   # the file could not be read: never write an empty store over it
            return
        try:
            ADV_RES_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = ADV_RES_PATH.with_suffix('.tmp')
            tmp.write_text(json.dumps(_ADV_RES or {}, ensure_ascii=False), encoding='utf-8')
            tmp.replace(ADV_RES_PATH)
        except Exception as e:
            print(f'  [ADVISORY] could not save resolutions: {e}', flush=True)


def _adv_res_worker(adv_id):
    try:
        res = fetch_netapp_psirt(adv_id)
        store = _adv_res_load()
        if res and res.get('_raw'):
            rec = _adv_compact(adv_id, res['_raw'])
        else:   # not found or unreachable: remember (an ID NetApp does not publish is retried after a week, an unreachable one after a day)
            rec = {'id': adv_id, 'error': (res or {}).get('error') or 'unreachable', 'fetched': datetime.now(timezone.utc).isoformat()[:19]}
        with _ADV_RES_LOCK:
            old = store.get(adv_id)
            if rec.get('error') and old and not old.get('error'):
                pass       # the live fetch failed: keep the record already held (a dark site keeps the seed)
            else:
                store[adv_id] = rec
    finally:
        with _ADV_RES_LOCK:
            _ADV_RES_INFLIGHT.discard(adv_id)
            left = len(_ADV_RES_INFLIGHT)
        if left % 25 == 0:
            _adv_res_save()


ADV_SEED_PATH = SCRIPT_DIR / "data" / "advisory_seed.json"
_ADV_SEED = None


def _adv_seed_get(adv_id):
    """The seed record of an advisory (tools/advisory_seed.py: the fix lists of every advisory in NetApp's feed, shipped in the reference pack), or None.
    Used when the live fetch has not happened or cannot happen (a dark site)."""
    global _ADV_SEED
    if _ADV_SEED is None:
        try:
            _ADV_SEED = (json.loads(ADV_SEED_PATH.read_text(encoding='utf-8')).get('advisories') or {}) if ADV_SEED_PATH.exists() else {}
        except Exception:
            _ADV_SEED = {}
    rec = _ADV_SEED.get(adv_id)
    if not rec:
        return None
    rec = dict(rec)
    if len(str(rec.get('modified') or '')) == 10:
        rec['modified'] = rec['modified'] + 'T00:00:00'       # the feed's own form, so the index comparison below sees it as current
    return rec


def adv_res_request(ids):
    """Queue advisories not yet resolved (or failed more than a day ago). Returns the number still pending."""
    store = _adv_res_load()
    now = datetime.now(timezone.utc)
    for raw in ids or []:
        adv_id = str(raw or '').strip().lower()
        if not re.match(r'^ntap-\d{8}-\d{4}$', adv_id):
            continue
        with _ADV_RES_LOCK:
            rec = store.get(adv_id)
            if adv_id in _ADV_RES_INFLIGHT:
                continue
            if not rec or rec.get('error'):
                _sd = _adv_seed_get(adv_id)
                if _sd:
                    store[adv_id] = rec = _sd
            if rec and not rec.get('error') and 'score' in rec and 'modified' in rec:
                _m = ((_ADV_INDEX or {}).get('mod') or {}).get(adv_id)
                if not _m or _m == rec.get('modified'):
                    continue   # unchanged at NetApp since it was stored
            if rec and rec.get('error'):
                try:
                    if now - datetime.fromisoformat(rec.get('fetched', '2000-01-01T00:00:00')).replace(tzinfo=timezone.utc) < timedelta(days=7 if rec.get('error') == 'not found' else 1):
                        continue
                except Exception:
                    pass
            _ADV_RES_INFLIGHT.add(adv_id)
        _ADV_RES_POOL.submit(_adv_res_worker, adv_id)
    with _ADV_RES_LOCK:
        return len(_ADV_RES_INFLIGHT)

def scan_and_persist_advisories(nvd_api_key=None):
    """
    Full advisory scan pipeline:
    1. Fetch the NTAP advisory index from NetApp's own JSON API (security.netapp.com/adv_api/advisory/)
    2. Collect all advisory records for tracked products (ONTAP, StorageGRID, SnapCenter, Trident, Active IQ)
    3. Load existing IDs from data/security_bulletins.json
    4. For each NEW advisory: build the bulletin entry directly from the API record (CVSS/severity/fixes all included -- no second fetch)
    5. Upsert into data/security_bulletins.json (atomic write)
    Returns dict: {added, updated, total, scanned, errors, newIds}

    nvd_api_key: unused now that CVSS comes from NetApp's own kb_scoring_calc
    (more authoritative than a generic NVD lookup for a NetApp-specific
    advisory anyway). Kept as a parameter for call-site compatibility.
    """
    import time
    added = updated = errors = 0
    new_ids = []

    # ── 1. Fetch PSIRT advisory index ──────────────────────────────────────────
    # security.netapp.com/advisory/ is a client-rendered SPA (Create React
    # App) -- the raw HTML is just a `<div id="root">` shell with no advisory
    # links in it, so the old regex-over-HTML approach always found 0 results
    # (confirmed live: 44 days of silent no-op scans before this was caught).
    # The SPA renders from a plain JSON API; this calls that API directly.
    # Discovered via the browser's network panel: GET /adv_api/advisory/?limit=
    # &skip=&order=desc&sort_by=updated_date -> {"advisories":[...full records...]}.
    # Each list entry already contains the complete advisory (kb_affected_list,
    # kb_cve, kb_scoring_calc, kb_summary, etc.) -- no separate detail fetch
    # needed for entries found here.
    print('  [SCAN] Fetching NetApp PSIRT advisory index (JSON API)...', flush=True)
    index_entries = []  # list of {id, link, raw}
    products = ['ONTAP', 'StorageGRID', 'SnapCenter', 'Trident', 'Active IQ']
    seen_ids = set()
    page_limit = 50
    # Two passes. NEW advisories come from the list ordered by PUBLICATION date: on 7 October 2026 NetApp re-dated thousands of old advisories as
    # "updated", so the 400 most recently updated were all old ones and every advisory published after that day was missed for good.
    # CHANGES to known advisories (new fixed releases, status) come from the list ordered by update date, as before.
    for sort_by, max_pages in (('published_date', 8), ('updated_date', 8)):
        for page in range(max_pages):
            skip = page * page_limit
            url = (f'https://security.netapp.com/adv_api/advisory/'
                   f'?limit={page_limit}&skip={skip}&order=desc&sort_by={sort_by}')
            text, err = _enrich_fetch(url, timeout=20)
            if err or not text:
                print(f'  [SCAN] Index page {page} ({sort_by}) fetch failed: {err}', flush=True)
                break
            try:
                page_data = json.loads(text)
            except Exception as ex:
                print(f'  [SCAN] Index page {page} ({sort_by}) JSON parse failed: {ex}', flush=True)
                break
            advisories = page_data.get('advisories') or []
            if not advisories:
                break
            for adv in advisories:
                adv_id = (adv.get('adv_id') or '').lower()
                if not adv_id or adv_id in seen_ids:
                    continue
                haystack = ' '.join(
                    (adv.get('kb_affected_list') or []) + (adv.get('kb_investigating_list') or [])
                ).lower()
                if not any(p.lower() in haystack for p in products):
                    continue
                seen_ids.add(adv_id)
                index_entries.append({
                    'id': adv_id,
                    'link': f'https://security.netapp.com/advisory/{adv_id}/',
                    'raw': adv,
                })
            time.sleep(0.3)  # be polite
            if len(advisories) < page_limit:
                break  # reached the end of the index

    print(f'  [SCAN] Found {len(index_entries)} relevant advisories (published-date and updated-date passes)', flush=True)

    # ── 2. Load existing DB ────────────────────────────────────────────────────
    if BULLETINS_PATH.exists():
        try:
            existing_data = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
            bulletins = existing_data.get('bulletins', [])
        except Exception:
            bulletins = []
    else:
        bulletins = []

    id_to_idx = {b['id']: i for i, b in enumerate(bulletins) if b.get('id')}
    today = datetime.now(timezone.utc).isoformat()[:10]

    # ── 3. Build bulletin entries for new advisories ────────────────────────────
    # The index fetch above already pulled the complete advisory record from
    # NetApp's own API (kb_scoring_calc has NetApp's own CVSS score/severity,
    # kb_affected_list has the real affected-product list) -- no second
    # per-advisory fetch or NVD lookup needed, unlike the old two-step flow.
    for entry in index_entries:
        adv_id = entry['id']
        is_new = adv_id not in id_to_idx
        if not is_new:
            continue  # already in DB, nothing to do

        try:
            adv = entry['raw']
            cves = adv.get('kb_cve') or []
            cvss_score = None
            severity = 'UNKNOWN'
            scoring_calc = adv.get('kb_scoring_calc') or []
            if scoring_calc:
                cvss_score = scoring_calc[0].get('score')
                severity = (scoring_calc[0].get('range') or 'UNKNOWN').upper()
            # kb_affected_list is NetApp's own structured "Affected Products"
            # list -- authoritative when present. Some advisories (usually
            # ones still "Under Investigation") ship it empty; only then
            # fall back to guessing from the title text.
            affected_text = ' '.join(adv.get('kb_affected_list') or []) or (adv.get('kb_title') or '')
            fixes = adv.get('kb_fixes') or []
            fixed_versions = {}
            for fx in fixes:
                prod = fx.get('product')
                links = [f.get('link') for f in (fx.get('fixes') or []) if f.get('link')]
                if prod and links:
                    fixed_versions[prod] = links

            # ── Build bulletin entry ────────────────────────────────────────────
            bulletin = {
                'id':               adv_id,
                'cve':              cves,
                'cvss':             cvss_score,
                'severity':         severity.lower() if severity != 'UNKNOWN' else 'medium',
                'category':         'PSIRT',
                'title':            adv.get('kb_title') or adv_id,
                'description':      (adv.get('kb_summary') or '')[:800],
                'affectedProducts': _infer_affected_products(adv_id, affected_text),
                'affectedVersions': {},
                'fixedVersions':    fixed_versions,
                'mitigation':       adv.get('kb_workarounds') or 'Refer to the NetApp advisory for mitigation guidance.',
                'published':        (adv.get('published_date') or today)[:10],
                'link':             entry['link'],
                '_addedAt':         today,
                '_source':          'scan'
            }

            bulletins.append(bulletin)
            id_to_idx[adv_id] = len(bulletins) - 1
            added += 1
            new_ids.append(adv_id)

        except Exception as ex:
            print(f'  [SCAN] Error processing {adv_id}: {ex}', flush=True)
            errors += 1

    # ── 4. Persist atomically ──────────────────────────────────────────────────
    if added > 0:
        out = {
            'version': 1,
            'lastUpdated': today,
            'lastScanned': today,
            'source': 'dynamic — authoritative store, updated by scan',
            'bulletinCount': len(bulletins),
            'bulletins': bulletins
        }
        payload = json.dumps(out, indent=2, ensure_ascii=False)
        tmp_path = BULLETINS_PATH.with_suffix('.tmp')
        bak_path = BULLETINS_PATH.with_suffix('.bak')
        tmp_path.write_text(payload, encoding='utf-8')
        if BULLETINS_PATH.exists():
            import shutil
            shutil.copy2(str(BULLETINS_PATH), str(bak_path))
        tmp_path.replace(BULLETINS_PATH)
        print(f'  [SCAN] Wrote {len(bulletins)} advisories to database (+{added} new)', flush=True)
    else:
        print(f'  [SCAN] No new advisories found (DB already has {len(bulletins)} entries)', flush=True)

    return {
        'added':   added,
        'updated': updated,
        'total':   len(bulletins),
        'scanned': len(index_entries),
        'errors':  errors,
        'newIds':  new_ids
    }

# ─────────────────────────────────────────────────────────────────────
# Harvest Scheduler — Scheduled Background Auto-Refresh of Live Fleet Data
# The EnrichmentScheduler below (and the standalone 48h firmware-baseline
# loop, and the one-shot startup advisory scan) already keep REFERENCE data
# fresh -- CVE/PSIRT bulletins, ONTAP/StorageGRID/SANtricity version
# catalogs, firmware baselines, EOA/EOS, IMT interop -- purely on their own
# wall-clock timers, independent of any browser/API traffic.
#
# What none of that touches is the actual per-customer Active IQ harvest
# itself (systems, clusters, risks, cases, TAM data, and every real
# per-system configuration field -- ARP/FabricPool/HA status, contract
# state, firmware versions, aggregate detail, etc.). That only ever
# refreshed as a side effect of an incoming /api/harvest request (see
# handle_harvest's background re-sync trigger) -- if the app is left
# running with no browser tab open, this data goes stale indefinitely.
# HarvestScheduler closes that gap: a real, independent timer that calls
# the exact same _background_sync() used by a manual force-sync, so the
# cached data /api/harvest serves is always recently refreshed even with
# zero UI traffic.
# ─────────────────────────────────────────────────────────────────────

class HarvestScheduler:
    """Background scheduler that periodically re-syncs live Active IQ
    harvest data (systems/risks/cases/config), independent of any browser
    or API traffic, on a configurable interval."""

    def __init__(self, interval_hours=4):
        self._interval = max(1, interval_hours) * 3600
        self._timer = None
        self._running = False
        self._last_sync = None
        self._last_error = None

    def start(self):
        # First run 3 minutes after startup -- long enough that a manual
        # sync the user kicks off right after launching isn't immediately
        # duplicated by this timer.
        self._timer = threading.Timer(180, self._do_sync, kwargs={"startup": True})
        self._timer.daemon = True
        self._timer.start()
        print(f'  [AUTO-HARVEST] Scheduler started (interval: {self._interval // 3600}h)', flush=True)

    def stop(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def update_config(self, interval_hours=None):
        if interval_hours is not None:
            new_interval = max(1, interval_hours) * 3600
            if new_interval != self._interval:
                self._interval = new_interval
                if self._timer:
                    self._timer.cancel()
                self._schedule_next()
                print(f'  [AUTO-HARVEST] Interval updated to {interval_hours}h', flush=True)

    def run_now(self):
        """Manual trigger (from /api/auto-harvest/run POST)."""
        if self._running:
            return {'status': 'already_running'}
        threading.Thread(target=self._do_sync, daemon=True, name='auto-harvest-manual').start()
        return {'status': 'started'}

    def status(self):
        return {
            'enabled': True,
            'intervalHours': self._interval // 3600,
            'lastSync': self._last_sync,
            'lastError': self._last_error,
            'isRunning': self._running,
        }

    def _schedule_next(self):
        self._timer = threading.Timer(self._interval, self._do_sync)
        self._timer.daemon = True
        self._timer.start()

    def _do_sync(self, startup=False):
        self._running = True
        try:
            if startup and _raw_only_sync(self._interval // 3600):   # restarted with a fresh cache: no full harvest, only the capture that is due
                self._last_sync = datetime.now(timezone.utc).isoformat()
                self._last_error = None
                return
            # _background_sync() catches its own exceptions and no-ops
            # harmlessly (logs "Sync already in progress") if a manual sync
            # is already running -- safe to call unconditionally here.
            print('  [AUTO-HARVEST] Scheduled auto-refresh starting...', flush=True)
            _background_sync()
            self._last_sync = datetime.now(timezone.utc).isoformat()
            self._last_error = None
        except Exception as e:
            self._last_error = str(e)
            print(f'  [AUTO-HARVEST] Scheduled auto-refresh failed: {e}', flush=True)
        finally:
            self._running = False
            self._schedule_next()


# ─────────────────────────────────────────────────────────────────────
# Enrichment Scanner — Scheduled Background Auto-Enrichment
# Scans 6 free public sources on a configurable interval:
#   1. CISA KEV (Known Exploited Vulnerabilities catalog)
#   2. NetApp PSIRT (security.netapp.com advisories)
#   3. NVD API 2.0 (NetApp CVEs with CVSS scores)
#   4. EPSS (Exploit Prediction Scoring System)
#   5. docs.netapp.com (version catalog + EOA platforms)
#   6. KB / Best Practices / Integration Docs
# ─────────────────────────────────────────────────────────────────────

class EnrichmentScheduler:
    """Background scheduler that periodically scans external sources for enrichment data."""

    # Files scanner 6 (KB crawl) reads/writes — kept separate from the main
    # bulletins.json/version_catalog.json group so its own staleness check
    # doesn't accidentally gate the fast scanners.
    _KB_STALENESS_FILE = KNOWLEDGE_PATH

    def __init__(self, interval_hours=6, nvd_api_key=None, kb_interval_hours=168):
        self._interval = max(1, interval_hours) * 3600
        # Scanner 6 (KB/doc crawl) is the long pole of the old 7-scanner cycle —
        # potentially 80-150+ sequential HTTP requests. Running it on the same
        # cadence as the fast security scanners means a closed desktop app can
        # lose an entire cycle's results for every scanner queued after it, and
        # forces the fast scanners to wait behind it needlessly. It now runs on
        # its own, much longer timer (default 7 days) — configurable separately.
        self._kb_interval = max(1, kb_interval_hours) * 3600
        self._nvd_api_key = nvd_api_key
        self._timer = None
        self._kb_timer = None
        self._running = False
        self._kb_running = False
        self._last_scan = None
        self._last_kb_scan = None
        self._last_results = {}
        self._last_kb_results = {}
        self._lock = threading.Lock()
        self._kb_lock = threading.Lock()

    def start(self):
        """Start both recurring timers. First scan of each after a short delay
        (staggered so they don't both hit the network in the same instant)."""
        self._timer = threading.Timer(60, self._do_scan)
        self._timer.daemon = True
        self._timer.start()
        self._kb_timer = threading.Timer(90, self._do_kb_scan)
        self._kb_timer.daemon = True
        self._kb_timer.start()
        print(f'  [ENRICH] Scheduler started (fast scanners: {self._interval // 3600}h, '
              f'KB crawl: {self._kb_interval // 3600}h)', flush=True)

    def stop(self):
        """Cancel pending timers."""
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if self._kb_timer:
            self._kb_timer.cancel()
            self._kb_timer = None

    def update_config(self, interval_hours=None, nvd_api_key=None, kb_interval_hours=None):
        """Update scheduler configuration. Restarts the relevant timer if its interval changed."""
        if nvd_api_key is not None:
            self._nvd_api_key = nvd_api_key
        if interval_hours is not None:
            new_interval = max(1, interval_hours) * 3600
            if new_interval != self._interval:
                self._interval = new_interval
                if self._timer:
                    self._timer.cancel()
                self._schedule_next()
                print(f'  [ENRICH] Fast-scanner interval updated to {interval_hours}h', flush=True)
        if kb_interval_hours is not None:
            new_kb_interval = max(1, kb_interval_hours) * 3600
            if new_kb_interval != self._kb_interval:
                self._kb_interval = new_kb_interval
                if self._kb_timer:
                    self._kb_timer.cancel()
                self._schedule_next_kb()
                print(f'  [ENRICH] KB-crawl interval updated to {kb_interval_hours}h', flush=True)

    def run_now(self):
        """Manual trigger (from /api/enrich/scan POST) — runs the fast scanner group only."""
        if self._running:
            return {'status': 'already_running'}
        threading.Thread(target=self._do_scan, daemon=True, name='enrich-manual').start()
        return {'status': 'started'}

    def run_kb_now(self, force=False):
        """Manual trigger for the slow KB crawl specifically. force=True ignores the 'file is still fresh' skips."""
        if self._kb_running:
            return {'status': 'already_running'}
        self._force_kb = bool(force)
        threading.Thread(target=self._do_kb_scan, daemon=True, name='enrich-kb-manual').start()
        return {'status': 'started'}

    def status(self):
        """Return current scheduler status for both timers."""
        return {
            'enabled': True,
            'intervalHours': self._interval // 3600,
            'lastScan': self._last_scan,
            'isRunning': self._running,
            'results': self._last_results,
            'hasNvdKey': bool(self._nvd_api_key),
            'kbIntervalHours': self._kb_interval // 3600,
            'lastKbScan': self._last_kb_scan,
            'isKbRunning': self._kb_running,
            'kbResults': self._last_kb_results,
        }

    def _schedule_next(self):
        self._timer = threading.Timer(self._interval, self._do_scan)
        self._timer.daemon = True
        self._timer.start()

    # Sitemap discovery is one sitemap fetch plus a diff (cheap), unlike the KB
    # crawl / reference library which are 80-150+ requests each. It gets its own
    # much shorter cadence: the slow-cycle timer ticks at this rate and each
    # sub-scanner independently skips itself if its own file is still fresh, so
    # ticking more often costs nothing for the heavy ones.
    DISCOVERY_TICK_HOURS = 24

    def _schedule_next_kb(self):
        tick = min(self._kb_interval, self.DISCOVERY_TICK_HOURS * 3600)
        self._kb_timer = threading.Timer(tick, self._do_kb_scan)
        self._kb_timer.daemon = True
        self._kb_timer.start()

    @staticmethod
    def _file_age_hours(path):
        """Return hours since path's lastUpdated field (or mtime as fallback),
        or None if the file doesn't exist / can't be read."""
        try:
            if not path.exists():
                return None
            mtime = path.stat().st_mtime
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
                last_updated = data.get('lastUpdated') or data.get('_lastUpdated')
                if last_updated:
                    parsed = datetime.fromisoformat(last_updated.replace('Z', '+00:00'))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    return (datetime.now(timezone.utc) - parsed).total_seconds() / 3600
            except Exception:
                pass
            return (time.time() - mtime) / 3600
        except Exception:
            return None

    def _do_scan(self):
        """Run the fast scanner group (1-4). Each scanner is skipped if its
        target file was already refreshed more recently than the configured
        interval — avoids redundant re-scanning when the desktop app is
        opened/closed frequently within a single interval window.
        Scanner 5 (version catalog, writes only version_catalog.json) runs
        concurrently with the bulletins.json-writing group (1,2,3,4) since
        they touch disjoint files. Scanner 7 (reference library) turned out to
        be its own multi-minute crawl (docs.netapp.com/GitHub/PyPI harvesting
        inside reference_harvester.py) — moved to run alongside scanner 6 on
        the long KB-crawl timer instead of blocking this fast group.
        Each bulletin-touching scanner call is wrapped in _bulletins_lock so
        it can't race with scanner 7 running concurrently on the other timer."""
        with self._lock:
            if self._running:
                return
            self._running = True

        scan_start = time.time()
        print(f'  [ENRICH] ══════════════════════════════════════════════════════', flush=True)
        print(f'  [ENRICH] Starting scheduled enrichment scan (fast group)...', flush=True)
        results = {}
        try:
            interval_h = self._interval / 3600

            def _bulletins_group():
                out = {}
                age = self._file_age_hours(BULLETINS_PATH)
                if age is not None and age < interval_h:
                    print(f'  [ENRICH] [1-4] security_bulletins.json is {age:.1f}h old '
                          f'(< {interval_h:.0f}h interval) — skipping bulletin scanners', flush=True)
                    out['cisa_kev'] = {'skipped': 'fresh'}
                    out['netapp_psirt'] = {'skipped': 'fresh'}
                    out['nvd_netapp'] = {'skipped': 'fresh'}
                    out['epss'] = {'skipped': 'fresh'}
                    return out
                with _bulletins_lock:
                    out['cisa_kev'] = self._scan_cisa_kev()
                    out['netapp_psirt'] = self._scan_netapp_psirt()
                    out['nvd_netapp'] = self._scan_nvd_netapp()
                    out['epss'] = self._scan_epss()
                return out

            def _version_catalog_group():
                age = self._file_age_hours(VERSION_CATALOG_PATH)
                if age is not None and age < interval_h:
                    print(f'  [ENRICH] [5] version_catalog.json is {age:.1f}h old '
                          f'(< {interval_h:.0f}h interval) — skipping', flush=True)
                    return {'skipped': 'fresh'}
                return self._scan_version_catalog()

            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='enrich-fast') as pool:
                fut_bulletins = pool.submit(_bulletins_group)
                fut_version = pool.submit(_version_catalog_group)
                bulletins_results = fut_bulletins.result()
                results['version_catalog'] = fut_version.result()
            results.update(bulletins_results)

            elapsed = round(time.time() - scan_start, 1)
            results['_elapsed'] = elapsed
            self._last_scan = datetime.now(timezone.utc).isoformat()[:19] + 'Z'
            self._last_results = results
            print(f'  [ENRICH] Fast scan complete in {elapsed}s', flush=True)
            print(f'  [ENRICH] ══════════════════════════════════════════════════════', flush=True)
        except Exception as e:
            import traceback
            traceback.print_exc()
            results['_error'] = str(e)
            self._last_results = results
            print(f'  [ENRICH] Fast scan failed: {e}', flush=True)
        finally:
            self._running = False
            self._schedule_next()
            # Every fast-scan completion also checks whether the slow-crawl
            # group (platform/switch/firmware/drive/card/new-hardware data —
            # scanners 6-8) has gone stale, instead of that only ever being
            # driven by its own independent 7-day timer. _do_kb_scan's own
            # per-sub-scanner staleness checks make this cheap to call often —
            # it no-ops in milliseconds when nothing is actually due.
            if not self._kb_running:
                threading.Thread(target=self._do_kb_scan, daemon=True, name='enrich-kb-after-fast').start()

    def _do_kb_scan(self):
        """Run the two slow, long-running crawls (scanner 6: KB/doc crawl, and
        scanner 7: reference library — EOA/IMT/firmware, also touches
        security_bulletins.json) on their own long interval, independent of
        the fast scanner group above. Each is independently skipped if its
        own target file is already fresher than the configured interval.
        Scanner 7's bulletins.json access is wrapped in _bulletins_lock since
        the fast group can run concurrently on its own (much shorter) timer."""
        with self._kb_lock:
            if self._kb_running:
                return
            self._kb_running = True

        scan_start = time.time()
        results = {}
        try:
            self._forced_now = bool(getattr(self, '_force_kb', False))
            interval_h = 0 if self._forced_now else self._kb_interval / 3600
            self._force_kb = False

            kb_age = self._file_age_hours(self._KB_STALENESS_FILE)
            if kb_age is not None and kb_age < interval_h:
                print(f'  [ENRICH] [KB] knowledge_base.json is {kb_age:.1f}h old '
                      f'(< {interval_h:.0f}h interval) — skipping crawl', flush=True)
                results['knowledge_base'] = {'skipped': 'fresh'}
            else:
                print('  [ENRICH] Starting knowledge-base crawl (long-running)...', flush=True)
                results['knowledge_base'] = self._scan_knowledge_base()

            # Gated on eoa_database.json's own age -- this scanner's actual
            # output file. Previously gated on BULLETINS_PATH's age by
            # mistake, so once the (unrelated) bulletins scanner kept that
            # file fresh, this scanner concluded it had nothing to do and
            # skipped indefinitely, leaving EOA/IMT/firmware reference data
            # stale for weeks with no error or symptom other than the date.
            ref_age = self._file_age_hours(EOA_DATABASE_PATH)
            if ref_age is not None and ref_age < interval_h:
                print(f'  [ENRICH] [7] eoa_database.json is {ref_age:.1f}h old '
                      f'(< {interval_h:.0f}h interval) — skipping reference library scan', flush=True)
                results['reference_library'] = {'skipped': 'fresh'}
            else:
                print('  [ENRICH] Starting reference library scan (long-running)...', flush=True)
                with _bulletins_lock:
                    results['reference_library'] = self._scan_reference_library()

            # lastUpdated is stored date-only, so "age" is really hours since
            # 00:00 UTC of that date. A flat hours threshold would skip any
            # tick landing early in the day; gate on "already ran today (UTC)".
            _now_utc = datetime.now(timezone.utc)
            _since_midnight_h = _now_utc.hour + _now_utc.minute / 60 + _now_utc.second / 3600
            discovery_gate_h = min(interval_h, _since_midnight_h + 0.01)
            discovery_age = self._file_age_hours(DISCOVERED_PRODUCTS_PATH)
            if discovery_age is not None and discovery_age < discovery_gate_h:
                print(f'  [ENRICH] [8] discovered_products.json already refreshed today (UTC) '
                      f'({discovery_age:.1f}h since its stamp) — skipping sitemap discovery', flush=True)
                results['sitemap_discovery'] = {'skipped': 'fresh'}
            else:
                results['sitemap_discovery'] = self._scan_sitemap_discovery()

            # Scanner 9: current hardware configuration, slot and port assignments from NetApp's official
            # documentation (hw_docs_harvester.py -> data/platform_hardware.json). Gated on its own file's age.
            hw_age = self._file_age_hours(PLATFORM_HW_PATH)
            if hw_age is not None and hw_age < interval_h:
                print(f'  [ENRICH] [9] platform_hardware.json is {hw_age:.1f}h old (< {interval_h:.0f}h interval) - skipping hardware docs harvest', flush=True)
                results['hardware_docs'] = {'skipped': 'fresh'}
            else:
                results['hardware_docs'] = self._scan_hardware_docs()

            elapsed = round(time.time() - scan_start, 1)
            results['_elapsed'] = elapsed
            self._last_kb_results = results
            print(f'  [ENRICH] Slow-crawl cycle complete in {elapsed}s', flush=True)
            self._last_kb_scan = datetime.now(timezone.utc).isoformat()[:19] + 'Z'
        except Exception as e:
            import traceback
            traceback.print_exc()
            results['_error'] = str(e)
            self._last_kb_results = results
            print(f'  [ENRICH] Slow-crawl cycle failed: {e}', flush=True)
        finally:
            self._kb_running = False
            self._schedule_next_kb()

    # ── Scanner 9: hardware configuration / slot / port assignments from NetApp's documentation ──
    def _scan_hardware_docs(self):
        """Refresh data/platform_hardware.json from NetApp's official platform documentation (the same pages as
        docs.netapp.com/us-en/ontap-systems/<platform>/install-cable.html). Facts only, offline-safe: any failure
        leaves the previous file in place and the Technical Audit falls back to its built-in layouts."""
        print('  [ENRICH] [9] Hardware documentation (slots, ports, modules) harvest...', flush=True)
        try:
            import hw_docs_harvester as _hw
            return _hw.refresh(log=lambda m: print(m, flush=True))
        except Exception as e:
            print(f'  [ENRICH]   Hardware docs harvest failed: {e}', flush=True)
            return {'updated': False, 'error': str(e)}

    # ── Scanner 8: Sitemap-Based Product/Integration Auto-Discovery ──────────
    def _scan_sitemap_discovery(self):
        """Intelligent extensibility: automatically discover NEW NetApp products,
        integrations, and documentation sections as NetApp adds them — rather
        than relying solely on the hardcoded seed URL lists in _scan_knowledge_base
        and reference_harvester.py, which only cover what was known at the time
        this tool was written.

        Uses docs.netapp.com/sitemap.xml — a real, sanctioned sitemap index
        (confirmed present in robots.txt, not disallowed for crawling) that
        enumerates every top-level product/documentation section NetApp
        publishes. Each run:
          1. Fetches the sitemap index, extracts en-US top-level section slugs
             (skips other locales per robots.txt guidance).
          2. Diffs against the persisted set of previously-seen slugs.
          3. For any genuinely NEW section (bounded to 10 per run to stay
             polite and keep each cycle fast), fetches that section's own
             sitemap and adds a sample of its pages to knowledge_base.json,
             tagged with source 'sitemap-discovery' and the new section name
             as category — so a newly-acquired product (e.g. NetApp's real
             August 2026 JetStream Software acquisition) gets picked up
             automatically on the next scheduled run once NetApp publishes
             its docs, with zero code changes required here.
        """
        print('  [ENRICH] [8] Sitemap-based product/integration discovery...', flush=True)
        try:
            text, err = _enrich_fetch('https://docs.netapp.com/sitemap.xml', timeout=20)
            if err or not text:
                print(f'  [ENRICH]   Sitemap discovery: index fetch failed: {err}', flush=True)
                return {'error': str(err), 'newSections': 0}

            # Extract en-US top-level section sitemap URLs, e.g.
            # https://docs.netapp.com/us-en/<slug>/sitemap.xml
            section_urls = sorted(set(_re.findall(
                r'https://docs\.netapp\.com/us-en/([a-z0-9][a-z0-9_-]*)/sitemap\.xml', text)))
            print(f'  [ENRICH]   Sitemap index: {len(section_urls)} us-en product sections found', flush=True)

            # Load previously-seen sections
            if DISCOVERED_PRODUCTS_PATH.exists():
                try:
                    known = json.loads(DISCOVERED_PRODUCTS_PATH.read_text(encoding='utf-8'))
                    known_slugs = set(known.get('knownSlugs', []))
                except Exception:
                    known_slugs = set()
            else:
                known_slugs = set()

            new_slugs = [s for s in section_urls if s not in known_slugs]
            print(f'  [ENRICH]   {len(new_slugs)} newly-discovered section(s) since last run', flush=True)

            # Bound how many new sections we deep-crawl per run — stay polite,
            # keep each enrichment cycle fast. Remaining new slugs are still
            # marked "known" (so we don't refetch the index-match every run)
            # but their content isn't crawled until a future run if the cap
            # is hit — logged, not silently dropped, per the "no silent caps"
            # principle.
            MAX_NEW_PER_RUN = 10
            to_crawl = new_slugs[:MAX_NEW_PER_RUN]
            if len(new_slugs) > MAX_NEW_PER_RUN:
                print(f'  [ENRICH]   Capping deep-crawl to {MAX_NEW_PER_RUN} of {len(new_slugs)} new sections this run '
                      f'(remaining {len(new_slugs) - MAX_NEW_PER_RUN} will be crawled in a future cycle)', flush=True)

            new_articles = []
            if KNOWLEDGE_PATH.exists():
                try:
                    kb_data = json.loads(KNOWLEDGE_PATH.read_text(encoding='utf-8'))
                except Exception:
                    kb_data = {'version': 1, 'articles': []}
            else:
                kb_data = {'version': 1, 'articles': []}
            existing_urls = {a.get('url') for a in kb_data.get('articles', [])}

            for slug in to_crawl:
                try:
                    sec_url = f'https://docs.netapp.com/us-en/{slug}/sitemap.xml'
                    sec_text, sec_err = _enrich_fetch(sec_url, timeout=15)
                    if sec_err or not sec_text:
                        continue
                    page_urls = _re.findall(r'<loc>(https://docs\.netapp\.com/us-en/[^<]+)</loc>', sec_text)
                    # Sample the first 15 pages of a newly-discovered section —
                    # enough to seed useful KB coverage without over-fetching an
                    # entire product's doc tree in one enrichment cycle.
                    for page_url in page_urls[:15]:
                        if page_url in existing_urls:
                            continue
                        title = page_url.rstrip('/').split('/')[-1].replace('-', ' ').replace('.html', '').title() or slug.replace('-', ' ').title()
                        new_articles.append({
                            'url': page_url,
                            'title': title,
                            'source': 'sitemap-discovery',
                            'category': slug,
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                        })
                        existing_urls.add(page_url)
                    print(f'  [ENRICH]     New section "{slug}": +{min(len(page_urls), 15)} pages seeded', flush=True)
                    time.sleep(0.5)  # be polite between section sitemap fetches
                except Exception as sec_ex:
                    print(f'  [ENRICH]     Section "{slug}" crawl failed: {sec_ex}', flush=True)

            if new_articles:
                kb_data['articles'] = kb_data.get('articles', []) + new_articles
                kb_data['lastUpdated'] = datetime.now(timezone.utc).isoformat()[:10]
                payload = json.dumps(kb_data, indent=2, ensure_ascii=False)
                tmp_path = KNOWLEDGE_PATH.with_suffix('.tmp')
                tmp_path.write_text(payload, encoding='utf-8')
                tmp_path.replace(KNOWLEDGE_PATH)

            # Persist ALL section slugs seen (not just the crawled ones) so next
            # run's diff is accurate even for sections we didn't have budget to
            # deep-crawl this time.
            DISCOVERED_PRODUCTS_PATH.parent.mkdir(parents=True, exist_ok=True)
            all_known = sorted(set(section_urls) | known_slugs)
            DISCOVERED_PRODUCTS_PATH.write_text(json.dumps({
                'lastUpdated': datetime.now(timezone.utc).isoformat()[:10],
                'knownSlugs': all_known,
                'lastNewSlugs': new_slugs,
            }, indent=2), encoding='utf-8')

            print(f'  [ENRICH]   Sitemap discovery: {len(new_articles)} new KB article(s) from {len(to_crawl)} newly-discovered section(s)', flush=True)
            return {'totalSections': len(section_urls), 'newSections': len(new_slugs), 'crawledSections': to_crawl, 'newArticles': len(new_articles)}
        except Exception as e:
            print(f'  [ENRICH]   Sitemap discovery failed: {e}', flush=True)
            return {'error': str(e)}

    # ── Scanner 1: CISA KEV ──────────────────────────────────────────
    def _scan_cisa_kev(self):
        """Download CISA Known Exploited Vulnerabilities catalog and cross-reference."""
        print('  [ENRICH] [1/7] Scanning CISA KEV catalog...', flush=True)
        url = 'https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json'
        text, err = _enrich_fetch(url, timeout=30)
        if err or not text:
            print(f'  [ENRICH]   CISA KEV fetch failed: {err}', flush=True)
            return {'error': str(err), 'matched': 0}

        try:
            kev_data = json.loads(text)
            kev_cves = {v.get('cveID'): v for v in kev_data.get('vulnerabilities', [])}
            print(f'  [ENRICH]   CISA KEV catalog: {len(kev_cves)} entries', flush=True)

            # Cross-reference with existing bulletins
            matched = 0
            updated_bulletins = False
            if BULLETINS_PATH.exists():
                bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
                bulletins = bdata.get('bulletins', [])
                for b in bulletins:
                    for cve_id in (b.get('cve') or []):
                        if cve_id in kev_cves:
                            kev_entry = kev_cves[cve_id]
                            if not b.get('cisaKev'):
                                b['cisaKev'] = True
                                b['cisaKevDateAdded'] = kev_entry.get('dateAdded', '')
                                b['cisaKevDueDate'] = kev_entry.get('dueDate', '')
                                b['cisaKevAction'] = kev_entry.get('requiredAction', '')
                                updated_bulletins = True
                            matched += 1
                if updated_bulletins:
                    bdata['lastUpdated'] = datetime.now(timezone.utc).isoformat()[:10]
                    payload = json.dumps(bdata, indent=2, ensure_ascii=False)
                    tmp_path = BULLETINS_PATH.with_suffix('.tmp')
                    bak_path = BULLETINS_PATH.with_suffix('.bak')
                    tmp_path.write_text(payload, encoding='utf-8')
                    if BULLETINS_PATH.exists():
                        import shutil
                        shutil.copy2(str(BULLETINS_PATH), str(bak_path))
                    tmp_path.replace(BULLETINS_PATH)
                    print(f'  [ENRICH]   Updated bulletins with {matched} KEV cross-references', flush=True)

            # Save full KEV catalog for local reference and offline access
            kev_out = {
                'version': 1,
                'lastUpdated': datetime.now(timezone.utc).isoformat()[:10],
                'catalogVersion': kev_data.get('catalogVersion', ''),
                'totalKevEntries': len(kev_cves),
                'matchedToFleet': matched,
                'vulnerabilities': [{k: v for k, v in entry.items()
                                     if k in ('cveID', 'vendorProject', 'product',
                                              'dateAdded', 'dueDate', 'requiredAction',
                                              'knownRansomwareCampaignUse', 'vulnerabilityName')}
                                    for entry in kev_cves.values()],
            }
            KEV_PATH.parent.mkdir(parents=True, exist_ok=True)
            KEV_PATH.write_text(json.dumps(kev_out, indent=2), encoding='utf-8')
            print(f'  [ENRICH]   CISA KEV: {matched} matched to fleet advisories', flush=True)
            return {'total': len(kev_cves), 'matched': matched}
        except Exception as e:
            print(f'  [ENRICH]   CISA KEV parse error: {e}', flush=True)
            return {'error': str(e), 'matched': 0}

    # ── Scanner 2: NetApp PSIRT ──────────────────────────────────────
    def _scan_netapp_psirt(self):
        """Run the existing NetApp PSIRT advisory scanner."""
        print('  [ENRICH] [2/7] Scanning NetApp PSIRT advisories...', flush=True)
        try:
            result = scan_and_persist_advisories(nvd_api_key=self._nvd_api_key)
            print(f'  [ENRICH]   PSIRT: +{result.get("added", 0)} new, {result.get("total", 0)} total', flush=True)
            return result
        except Exception as e:
            print(f'  [ENRICH]   PSIRT scan failed: {e}', flush=True)
            return {'error': str(e), 'added': 0}

    # ── Scanner 3: NVD API (NetApp CVEs) ─────────────────────────────
    def _scan_nvd_netapp(self):
        """Query NVD API 2.0 for new NetApp-related CVEs."""
        print('  [ENRICH] [3/7] Scanning NVD for NetApp CVEs...', flush=True)
        base_url = 'https://services.nvd.nist.gov/rest/json/cves/2.0'

        # Get CVEs published in the last 30 days for NetApp
        from_date = (datetime.now(timezone.utc) - timedelta(days=30)).strftime('%Y-%m-%dT00:00:00.000')
        to_date = datetime.now(timezone.utc).strftime('%Y-%m-%dT23:59:59.999')
        url = f'{base_url}?keywordSearch=netapp&pubStartDate={from_date}&pubEndDate={to_date}'

        # NVD API 2.0 only accepts apiKey as an HTTP header — passing it as a
        # query string parameter silently 404s regardless of whether the key
        # is valid, which was previously breaking every scan when a key was
        # configured (silently falling back to no results, not to the slower
        # unauthenticated tier).
        extra_headers = {'apiKey': self._nvd_api_key} if self._nvd_api_key else None
        text, err = _enrich_fetch(url, timeout=30, extra_headers=extra_headers)
        if err or not text:
            print(f'  [ENRICH]   NVD fetch failed: {err}', flush=True)
            return {'error': str(err), 'new': 0}

        try:
            nvd_data = json.loads(text)
            cves = nvd_data.get('vulnerabilities', [])
            print(f'  [ENRICH]   NVD returned {len(cves)} CVEs (last 30 days)', flush=True)

            # Load existing bulletin IDs for dedup
            existing_cves = set()
            if BULLETINS_PATH.exists():
                bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
                for b in bdata.get('bulletins', []):
                    for c in (b.get('cve') or []):
                        existing_cves.add(c)

            new_cves = []
            for vuln in cves:
                cve_item = vuln.get('cve', {})
                cve_id = cve_item.get('id', '')
                if cve_id in existing_cves:
                    continue

                # Extract CVSS score
                metrics = cve_item.get('metrics', {})
                cvss_score = 0.0
                severity = 'medium'
                for metric_key in ['cvssMetricV31', 'cvssMetricV30', 'cvssMetricV2']:
                    metric_list = metrics.get(metric_key, [])
                    if metric_list:
                        cvss_data = metric_list[0].get('cvssData', {})
                        cvss_score = cvss_data.get('baseScore', 0.0)
                        severity = cvss_data.get('baseSeverity', 'MEDIUM').lower()
                        break

                # Extract description
                descriptions = cve_item.get('descriptions', [])
                desc = ''
                for d in descriptions:
                    if d.get('lang') == 'en':
                        desc = d.get('value', '')
                        break

                # Only include if it seems NetApp-related based on description
                desc_lower = desc.lower()
                if not any(kw in desc_lower for kw in ['netapp', 'ontap', 'storagegrid', 'snapcenter', 'trident', 'active iq', 'santricity']):
                    continue

                new_cves.append({
                    'id': f'NVD-{cve_id}',
                    'cve': [cve_id],
                    'cvss': cvss_score,
                    'severity': severity,
                    'title': f'{cve_id}: {desc[:120]}...' if len(desc) > 120 else f'{cve_id}: {desc}',
                    'description': desc,
                    'affectedProducts': _infer_affected_products(cve_id, desc),
                    'mitigation': 'Review NVD advisory and apply vendor patches.',
                    'published': cve_item.get('published', '')[:10],
                    'link': f'https://nvd.nist.gov/vuln/detail/{cve_id}',
                    '_source': 'nvd_auto_scan',
                    '_addedAt': datetime.now(timezone.utc).isoformat()[:10],
                })

            if new_cves:
                # POST to existing bulletin pipeline
                if BULLETINS_PATH.exists():
                    bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
                    bulletins = bdata.get('bulletins', [])
                else:
                    bulletins = []
                    bdata = {'version': 1, 'source': 'dynamic', 'bulletins': []}

                id_set = {b.get('id') for b in bulletins}
                added = 0
                for entry in new_cves:
                    if entry['id'] not in id_set:
                        bulletins.append(entry)
                        id_set.add(entry['id'])
                        added += 1

                if added > 0:
                    bdata['lastUpdated'] = datetime.now(timezone.utc).isoformat()[:10]
                    bdata['bulletinCount'] = len(bulletins)
                    bdata['bulletins'] = bulletins
                    payload = json.dumps(bdata, indent=2, ensure_ascii=False)
                    tmp_path = BULLETINS_PATH.with_suffix('.tmp')
                    bak_path = BULLETINS_PATH.with_suffix('.bak')
                    tmp_path.write_text(payload, encoding='utf-8')
                    if BULLETINS_PATH.exists():
                        import shutil
                        shutil.copy2(str(BULLETINS_PATH), str(bak_path))
                    tmp_path.replace(BULLETINS_PATH)
                    print(f'  [ENRICH]   NVD: Added {added} new CVEs to bulletin DB', flush=True)

            print(f'  [ENRICH]   NVD: {len(new_cves)} new NetApp CVEs found', flush=True)
            return {'scanned': len(cves), 'new': len(new_cves)}
        except Exception as e:
            print(f'  [ENRICH]   NVD parse error: {e}', flush=True)
            return {'error': str(e), 'new': 0}

    # ── Scanner 4: EPSS Scores ───────────────────────────────────────
    def _scan_epss(self):
        """Enrich existing CVEs with EPSS exploit prediction scores."""
        print('  [ENRICH] [4/7] Enriching CVEs with EPSS scores...', flush=True)
        if not BULLETINS_PATH.exists():
            return {'enriched': 0}

        try:
            bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
            bulletins = bdata.get('bulletins', [])

            # Collect all CVE IDs that don't yet have EPSS scores
            cves_needing_epss = []
            for b in bulletins:
                if b.get('epssScore') is not None:
                    continue
                for cve_id in (b.get('cve') or []):
                    if cve_id.startswith('CVE-'):
                        cves_needing_epss.append((cve_id, b))

            if not cves_needing_epss:
                print('  [ENRICH]   EPSS: All CVEs already have scores', flush=True)
                return {'enriched': 0, 'total': len(bulletins)}

            # Batch query EPSS (up to 100 CVEs per request)
            enriched = 0
            batch_size = 30
            for i in range(0, len(cves_needing_epss), batch_size):
                batch = cves_needing_epss[i:i + batch_size]
                cve_ids = ','.join(c[0] for c in batch)
                url = f'https://api.first.org/data/v1/epss?cve={cve_ids}'
                text, err = _enrich_fetch(url, timeout=15)
                if err or not text:
                    continue

                try:
                    epss_data = json.loads(text)
                    epss_map = {d['cve']: d for d in epss_data.get('data', [])}
                    for cve_id, bulletin in batch:
                        if cve_id in epss_map:
                            bulletin['epssScore'] = float(epss_map[cve_id].get('epss', 0))
                            bulletin['epssPercentile'] = float(epss_map[cve_id].get('percentile', 0))
                            enriched += 1
                except Exception:
                    pass

                # Rate limiting: small pause between batches
                time.sleep(1)

            if enriched > 0:
                bdata['lastUpdated'] = datetime.now(timezone.utc).isoformat()[:10]
                payload = json.dumps(bdata, indent=2, ensure_ascii=False)
                tmp_path = BULLETINS_PATH.with_suffix('.tmp')
                bak_path = BULLETINS_PATH.with_suffix('.bak')
                tmp_path.write_text(payload, encoding='utf-8')
                if BULLETINS_PATH.exists():
                    import shutil
                    shutil.copy2(str(BULLETINS_PATH), str(bak_path))
                tmp_path.replace(BULLETINS_PATH)

            print(f'  [ENRICH]   EPSS: Enriched {enriched}/{len(cves_needing_epss)} CVEs', flush=True)
            return {'enriched': enriched, 'total': len(bulletins)}
        except Exception as e:
            print(f'  [ENRICH]   EPSS error: {e}', flush=True)
            return {'error': str(e), 'enriched': 0}

    # ── Scanner 5: Version Catalog + EOA ─────────────────────────────
    def _scan_version_catalog(self):
        """Refresh ONTAP/StorageGRID/SANtricity version catalog from docs.netapp.com."""
        print('  [ENRICH] [5/7] Refreshing version catalog from docs.netapp.com...', flush=True)
        try:
            catalog = fetch_latest_version_catalog()
            total = sum(len(v) for v in catalog.values() if isinstance(v, list))
            # Persist version catalog to local file
            catalog['_lastUpdated'] = datetime.now(timezone.utc).isoformat()[:10]
            VERSION_CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = VERSION_CATALOG_PATH.with_suffix('.tmp')
            tmp_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding='utf-8')
            tmp_path.replace(VERSION_CATALOG_PATH)
            print(f'  [ENRICH]   Version catalog: {total} versions across {len(catalog)} products', flush=True)
            return {'products': list(catalog.keys()), 'totalVersions': total}
        except Exception as e:
            print(f'  [ENRICH]   Version catalog error: {e}', flush=True)
            return {'error': str(e)}

    # ── Scanner 6: KB / Best Practices / Integration Docs ────────────
    def _scan_knowledge_base(self):
        """Scan NetApp KB, docs.netapp.com, and integration sources for new articles."""
        print('  [ENRICH] [6/7] Scanning knowledge base sources...', flush=True)

        # Load existing knowledge base
        if KNOWLEDGE_PATH.exists():
            try:
                kb_data = json.loads(KNOWLEDGE_PATH.read_text(encoding='utf-8'))
            except Exception:
                kb_data = {'version': 1, 'articles': []}
        else:
            kb_data = {'version': 1, 'articles': []}

        existing_urls = {a.get('url') for a in kb_data.get('articles', [])}
        new_articles = []

        # ── 6a. NetApp KB articles (best practices, troubleshooting) ──
        import json as _json_mod

        def _fetch_kb_jsonld(url):
            found_urls = []
            try:
                text, err = _enrich_fetch(url, timeout=15)
                if err or not text:
                    return found_urls
                ld_blocks = _re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', text, _re.DOTALL)
                for block in ld_blocks:
                    try:
                        data = _json_mod.loads(block)
                        if 'mainEntity' in data:
                            for item in data['mainEntity'].get('itemListElement', []):
                                name = item.get('name', '')
                                iurl = item.get('url', '')
                                if iurl:
                                    found_urls.append((iurl, name))
                    except: pass
                time.sleep(1)
            except: pass
            return found_urls

        kb_root_urls = _fetch_kb_jsonld('https://kb.netapp.com/')
        kb_level1 = []
        for curl, cname in kb_root_urls:
            kb_level1.extend(_fetch_kb_jsonld(curl))
            
        ontap_urls = [u for u in kb_level1 if 'ontap' in u[0].lower()]
        kb_level2 = []
        for curl, cname in ontap_urls:
            kb_level2.extend(_fetch_kb_jsonld(curl))

        for curl, cname in kb_root_urls + kb_level1 + kb_level2:
            if curl not in existing_urls:
                cat = 'knowledge_base'
                lower_url = curl.lower()
                if 'troubleshoot' in lower_url: cat = 'troubleshooting'
                elif 'best-practice' in lower_url: cat = 'best_practices'
                elif 'security' in lower_url: cat = 'security'
                
                new_articles.append({
                    'url': curl,
                    'title': html.unescape(cname).strip() if cname else curl.split('/')[-1].replace('-', ' ').title(),
                    'source': 'kb.netapp.com',
                    'category': cat,
                    'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                })
                existing_urls.add(curl)

        # ── 6b. Technical Reports (TRs) from docs.netapp.com ──
        docs_indexes = [
            'https://docs.netapp.com/us-en/ontap/',
            'https://docs.netapp.com/us-en/ontap-systems/',
            'https://docs.netapp.com/us-en/ontap/nas-management/index.html',
            'https://docs.netapp.com/us-en/ontap/san-management/index.html',
            'https://docs.netapp.com/us-en/ontap/upgrade/index.html',
        ]
        for url in docs_indexes:
            try:
                text, err = _enrich_fetch(url, timeout=15)
                if not err and text:
                    links = _re.findall(r'href="([^"]+)"[^>]*>([^<]{5,})</a>', text)
                    for href, title in links:
                        if href.startswith('http') and not href.startswith('https://docs.netapp.com/'):
                            continue
                        if href.startswith('#') or href.startswith('javascript:'):
                            continue
                        full_url = href if href.startswith('http') else urllib.parse.urljoin(url, href)
                        if full_url in existing_urls:
                            continue
                        title_clean = html.unescape(title).strip()
                        lower_url = full_url.lower()
                        cat = 'reference'
                        if '/security/' in lower_url: cat = 'security'
                        elif '/upgrade/' in lower_url: cat = 'upgrade'
                        elif '/performance/' in lower_url: cat = 'performance'
                        elif '/san' in lower_url: cat = 'operations'
                        elif '/nas' in lower_url: cat = 'operations'
                        elif '/fabricpool/' in lower_url: cat = 'configuration'
                        
                        new_articles.append({
                            'url': full_url,
                            'title': title_clean,
                            'source': 'docs.netapp.com',
                            'category': cat,
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                        })
                        existing_urls.add(full_url)
                time.sleep(2)
            except Exception:
                pass

        # ── 6c. 3rd-party integration docs — DYNAMIC DISCOVERY ──
        integration_seeds = [
            ('https://docs.netapp.com/us-en/ontap/release-notes/index.html', 'reference', 'Release Notes'),
            ('https://docs.netapp.com/us-en/ontap/quick-start.html', 'reference', 'Quick Start'),
            ('https://docs.netapp.com/us-en/ontap/software_setup/workflow-summary.html', 'reference', 'Software Setup Workflow'),
            ('https://docs.netapp.com/us-en/ontap-cli/index.html', 'automation', 'ONTAP CLI Reference'),
            ('https://docs.netapp.com/us-en/ontap/setup-upgrade/index.html', 'upgrade', 'Setup and Upgrade'),
            ('https://docs.netapp.com/us-en/ontap/disks-aggregates/index.html', 'operations', 'Disks and Aggregates Management'),
            ('https://docs.netapp.com/us-en/ontap/fabricpool/index.html', 'configuration', 'FabricPool Configuration'),
            ('https://docs.netapp.com/us-en/ontap/flexgroup/index.html', 'operations', 'FlexGroup Volumes'),
            ('https://docs.netapp.com/us-en/ontap/flexcache/index.html', 'operations', 'FlexCache Volumes'),
            ('https://docs.netapp.com/us-en/ontap/nfs-config/index.html', 'configuration', 'NFS Configuration'),
            ('https://docs.netapp.com/us-en/ontap/nfs-admin/index.html', 'operations', 'NFS Administration'),
            ('https://docs.netapp.com/us-en/ontap/smb-config/index.html', 'configuration', 'SMB Configuration'),
            ('https://docs.netapp.com/us-en/ontap/smb-admin/index.html', 'operations', 'SMB Administration'),
            ('https://docs.netapp.com/us-en/ontap/smb-hyper-v-sql/index.html', 'integration', 'SMB for Hyper-V and SQL Server'),
            ('https://docs.netapp.com/us-en/ontap/san-admin/index.html', 'operations', 'SAN Administration'),
            ('https://docs.netapp.com/us-en/ontap/san-config/index.html', 'configuration', 'SAN Configuration'),
            ('https://docs.netapp.com/us-en/ontap-sanhost/', 'integration', 'SAN Host Utilities'),
            ('https://docs.netapp.com/us-en/ontap/s3-config/workflow-concept.html', 'configuration', 'S3 Configuration Workflow'),
            ('https://docs.netapp.com/us-en/ontap/s3-snapmirror/index.html', 'data_protection', 'S3 SnapMirror'),
            ('https://docs.netapp.com/us-en/ontap/authentication/workflow-concept.html', 'security', 'Authentication and RBAC Workflow'),
            ('https://docs.netapp.com/us-en/ontap/multi-admin-verify/index.html', 'security', 'Multi-Admin Verification'),
            ('https://docs.netapp.com/us-en/ontap/authentication/overview-oauth2.html', 'security', 'OAuth2 Authentication'),
            ('https://docs.netapp.com/us-en/ontap/nas-audit/index.html', 'security', 'NAS Auditing'),
            ('https://docs.netapp.com/us-en/ontap/antivirus/index.html', 'security', 'Antivirus Configuration'),
            ('https://docs.netapp.com/us-en/ontap/snaplock/index.html', 'compliance', 'SnapLock Compliance'),
            ('https://docs.netapp.com/us-en/ontap/snapmirror-active-sync/index.html', 'data_protection', 'SnapMirror Active Sync'),
            ('https://docs.netapp.com/us-en/ontap/tape-backup/index.html', 'integration', 'Tape Backup Integration'),
            ('https://docs.netapp.com/us-en/ontap/ndmp/index.html', 'integration', 'NDMP Backup Integration'),
            ('https://docs.netapp.com/us-en/ontap/performance-config/index.html', 'performance', 'Performance Configuration'),
            ('https://docs.netapp.com/us-en/ontap/performance-admin/index.html', 'performance', 'Performance Administration'),
            ('https://docs.netapp.com/us-en/ontap/concept_nas_file_system_analytics_overview.html', 'performance', 'File System Analytics'),
            ('https://docs.netapp.com/us-en/ontap/error-messages/index.html', 'troubleshooting', 'EMS Error Messages'),
            ('https://docs.netapp.com/us-en/ai-data-engine/index.html', 'integration', 'AI Data Engine'),
            ('https://docs.netapp.com/us-en/ontap-technical-reports/ransomware-solutions/ransomware-overview.html', 'security', 'Ransomware Solutions Overview'),
            ('https://docs.netapp.com/us-en/ontap-7mode-transition/index.html', 'migration', '7-Mode to ONTAP Transition'),
            ('https://docs.netapp.com/us-en/ontap-fli/', 'migration', 'Foreign LUN Import'),
            ('https://docs.netapp.com/us-en/ontap-select/', 'integration', 'ONTAP Select'),
            
            # VMware Integration
            ('https://docs.netapp.com/us-en/ontap-tools-vmware-vsphere-10/index.html', 'integration', 'ONTAP tools for VMware vSphere'),
            ('https://docs.netapp.com/us-en/sc-plugin-vmware-vsphere/index.html', 'integration', 'SnapCenter Plug-in for VMware'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-vsphere-overview.html', 'integration', 'ONTAP for VMware vSphere Administrators'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-otv-hardening-overview.html', 'best_practices', 'VMware vSphere with ONTAP Best Practices'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-srm-overview.html', 'integration', 'VMware SRM with ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-vvols-overview.html', 'integration', 'VMware vVols with ONTAP'),
            ('https://docs.netapp.com/us-en/netapp-solutions-cloud/vmware/vmw-azure-avs-dr-jetstream.html', 'data_protection', 'JetStream DR for VMware on Azure NetApp Files (NetApp acquisition, Aug 2026)'),

            # Kubernetes/Containers
            ('https://docs.netapp.com/us-en/trident/index.html', 'integration', 'Astra Trident (Kubernetes CSI)'),
            ('https://docs.netapp.com/us-en/astra-control-center/index.html', 'integration', 'Astra Control Center'),

            # Database Integration
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/oracle/oracle-overview.html', 'integration', 'Oracle on ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/mssql/mssql-overview.html', 'integration', 'Microsoft SQL Server on ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/sap-hana/sap-hana-overview.html', 'integration', 'SAP HANA on ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/postgres/postgres-overview.html', 'integration', 'PostgreSQL on ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/mysql/mysql-overview.html', 'integration', 'MySQL on ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/mongodb/mongodb-overview.html', 'integration', 'MongoDB on ONTAP'),
            ('https://docs.netapp.com/us-en/ontap-apps-dbs/epic/epic-overview.html', 'integration', 'Epic EHR on ONTAP'),

            # Automation/DevOps
            ('https://docs.netapp.com/us-en/ontap-automation/index.html', 'automation', 'ONTAP REST API'),
            ('https://docs.netapp.com/us-en/ontap/task_configure_ontap.html', 'automation', 'Ansible Automation'),
            ('https://netapp.github.io/harvest/', 'automation', 'NetApp Harvest (Prometheus/Grafana)'),

            # Backup & Recovery
            ('https://docs.netapp.com/us-en/snapcenter/index.html', 'data_protection', 'SnapCenter Software'),
            ('https://docs.netapp.com/us-en/bluexp-backup-recovery/index.html', 'data_protection', 'BlueXP Backup and Recovery'),
            ('https://docs.netapp.com/us-en/bluexp-backup-recovery/concept-backup-to-cloud.html', 'cloud', 'Cloud Backup'),

            # Cloud Integration
            ('https://docs.netapp.com/us-en/bluexp-cloud-volumes-ontap/index.html', 'cloud', 'Cloud Volumes ONTAP'),
            ('https://docs.netapp.com/us-en/bluexp-fsx-ontap/index.html', 'cloud', 'Amazon FSx for ONTAP'),
            ('https://docs.netapp.com/us-en/bluexp-azure-netapp-files/index.html', 'cloud', 'Azure NetApp Files'),
            ('https://docs.netapp.com/us-en/bluexp-google-cloud-netapp-volumes/index.html', 'cloud', 'Google Cloud NetApp Volumes'),
            ('https://docs.netapp.com/us-en/bluexp-tiering/index.html', 'cloud', 'FabricPool Cloud Tiering'),
            ('https://docs.netapp.com/us-en/bluexp-classification/index.html', 'compliance', 'BlueXP Classification (Data Sense)'),

            # Monitoring & Observability
            ('https://docs.netapp.com/us-en/active-iq-unified-manager/index.html', 'monitoring', 'Active IQ Unified Manager'),
            ('https://docs.netapp.com/us-en/active-iq/index.html', 'monitoring', 'Active IQ Digital Advisor'),
            ('https://docs.netapp.com/us-en/bluexp-digital-wallet/index.html', 'monitoring', 'BlueXP Digital Wallet'),
            ('https://docs.netapp.com/us-en/storagegrid-enable/technical-reports/monitor-storagegrid-app-splunk.html', 'monitoring', 'Splunk Add-on for StorageGRID'),
            ('https://docs.netapp.com/us-en/netapp-solutions-ai/data-analytics/stgr-splunkss-introduction.html', 'monitoring', 'Splunk SmartStore on StorageGRID S3'),
            ('https://docs.netapp.com/us-en/storagegrid-enable/tools-apps-guides/use-datadog-snmp.html', 'monitoring', 'Datadog SNMP Monitoring for StorageGRID'),
            ('https://docs.netapp.com/us-en/data-infrastructure-insights/task_dc_na_cdot.html', 'monitoring', 'Data Infrastructure Insights ONTAP Collector'),

            # ITSM / SIEM / SOAR Integration
            ('https://docs.netapp.com/us-en/data-services-ransomware-resilience/reference-soar.html', 'security', 'Ransomware Resilience SOAR Integration (Sentinel/Splunk)'),
            ('https://docs.netapp.com/us-en/oncommand-insight/howto/servicenow-integration-set-up-user.html', 'automation', 'ServiceNow CMDB Integration for OnCommand Insight'),
            ('https://docs.netapp.com/us-en/oncommand-insight/howto/servicenow-integration-install-update-set.html', 'automation', 'ServiceNow Update Set Installation'),

            # Container Platforms — Red Hat OpenShift
            ('https://docs.netapp.com/us-en/netapp-solutions/containers/rh-os-n_solution_overview.html', 'integration', 'Red Hat OpenShift on NetApp (NVA-1160)'),
            ('https://docs.netapp.com/us-en/netapp-solutions-virtualization/openshift/osv-vm-dr-using-tp.html', 'data_protection', 'OpenShift Virtualization DR with Trident Protect'),
            ('https://docs.netapp.com/us-en/netapp-solutions/rhhc/rhhc-op-data-protection.html', 'data_protection', 'OpenShift Container Data Protection (Astra/Trident Protect)'),

            # Additional Database Integration
            ('https://docs.netapp.com/us-en/snapcenter/protect-db2/snapcenter-plug-in-for-ibm-db2-overview.html', 'integration', 'SnapCenter Plug-in for IBM Db2'),
            ('https://docs.netapp.com/us-en/netapp-solutions-sap/backup/snapcenter-ibm-db2.html', 'integration', 'SnapCenter for IBM Db2 on SAP'),

            # Security & Compliance
            ('https://docs.netapp.com/us-en/ontap/security/index.html', 'security', 'ONTAP Security Hardening Guide'),
            ('https://docs.netapp.com/us-en/ontap/anti-ransomware/index.html', 'security', 'Autonomous Ransomware Protection'),
            ('https://docs.netapp.com/us-en/ontap/encryption-at-rest/index.html', 'security', 'ONTAP Encryption at Rest (NVE/NAE)'),
            ('https://docs.netapp.com/us-en/ontap/zero-trust/zero-trust-overview.html', 'security', 'Zero Trust with ONTAP'),

            # Data Protection & DR
            ('https://docs.netapp.com/us-en/ontap-metrocluster/index.html', 'data_protection', 'MetroCluster Configuration'),
            ('https://docs.netapp.com/us-en/ontap/mediator/index.html', 'data_protection', 'ONTAP Mediator'),
            ('https://docs.netapp.com/us-en/ontap/volumes/flexclone-efficient-copies-concept.html', 'data_protection', 'FlexClone'),

            # Storage Efficiency
            ('https://docs.netapp.com/us-en/ontap/volumes/deduplication-data-compression-efficiency-concept.html', 'performance', 'Storage Efficiency Overview'),
        ]
        for doc_url, category, title in integration_seeds:
            if doc_url not in existing_urls:
                new_articles.append({
                    'url': doc_url,
                    'title': title,
                    'source': 'docs.netapp.com',
                    'category': category,
                    'relevance': f'Fleet-relevant {category} documentation',
                    'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                })
                existing_urls.add(doc_url)

        # ── 6c-auto. Dynamic discovery: crawl docs.netapp.com product index ──
        _discovery_urls = [
            'https://docs.netapp.com/us-en/',
            'https://docs.netapp.com/us-en/netapp-solutions/',
        ]
        for catalog_url in _discovery_urls:
            try:
                text, err = _enrich_fetch(catalog_url, timeout=20)
                if err or not text:
                    continue
                links = _re.findall(
                    r'href="((?:https://docs\.netapp\.com)?/us-en/([a-z0-9][a-z0-9_-]{3,60})(?:/[^"]{0,80})?\.html)"[^>]*>([^<]{5,120})</a>',
                    text, _re.IGNORECASE
                )
                for href, repo_slug, link_title in links:
                    full_url = href if href.startswith('http') else f'https://docs.netapp.com{href}'
                    if full_url in existing_urls:
                        continue
                    if any(x in full_url for x in ['#', '.png', '.jpg', '.svg', 'mailto:', 'javascript:']):
                        continue
                    title_clean = html.unescape(link_title).strip()
                    if len(title_clean) < 8 or title_clean.lower() in ('index', 'home', 'back', 'next', 'previous'):
                        continue
                    slug_lower = repo_slug.lower()
                    title_lower = title_clean.lower()
                    cat = 'reference'
                    if any(k in slug_lower or k in title_lower for k in ['vmware', 'vsphere', 'vcenter', 'vvol']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['trident', 'kubernetes', 'k8s', 'astra', 'openshift', 'container', 'docker', 'rancher']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['oracle', 'sql', 'sap', 'hana', 'db2', 'mysql', 'postgres', 'mongo', 'database', 'epic']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['ansible', 'terraform', 'automation', 'rest-api', 'powershell']):
                        cat = 'automation'
                    elif any(k in slug_lower or k in title_lower for k in ['aws', 'azure', 'gcp', 'cloud', 'fsx', 'bluexp', 'occm']):
                        cat = 'cloud'
                    elif any(k in slug_lower or k in title_lower for k in ['backup', 'commvault', 'veeam', 'veritas', 'ndmp', 'snapcenter']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['splunk', 'kafka', 'spark', 'hadoop', 'analytics', 'ai', 'gpu', 'nvidia', 'ml']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['migrate', 'transition', 'import', 'xcp']):
                        cat = 'migration'
                    elif any(k in slug_lower or k in title_lower for k in ['security', 'ransomware', 'encrypt', 'zero-trust']):
                        cat = 'security'
                    elif any(k in slug_lower or k in title_lower for k in ['san', 'nvme', 'iscsi', 'fc', 'host']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['storagegrid', 's3', 'object']):
                        cat = 'integration'
                    elif any(k in slug_lower or k in title_lower for k in ['solution', 'best-practice', 'validated', 'design']):
                        cat = 'best_practices'

                    new_articles.append({
                        'url': full_url,
                        'title': title_clean,
                        'source': 'docs.netapp.com',
                        'category': cat,
                        'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                        '_autoDiscovered': True,
                    })
                    existing_urls.add(full_url)
                time.sleep(2)
            except Exception:
                pass

        # ── 6d. Scan for new EOA announcements ──
        try:
            eoa_url = 'https://docs.netapp.com/us-en/ontap-systems/endofavail/'
            text, err = _enrich_fetch(eoa_url, timeout=15)
            if text and not err:
                eoa_links = _re.findall(r'href="([^"]*end-of-avail[^"]*\.html)"', text)
                for link in eoa_links:
                    full_url = f'https://docs.netapp.com/us-en/ontap-systems/endofavail/{link}' if not link.startswith('http') else link
                    if full_url not in existing_urls:
                        new_articles.append({
                            'url': full_url,
                            'title': f'EOA Notice: {link.replace(".html", "").replace("-", " ").title()}',
                            'source': 'docs.netapp.com',
                            'category': 'lifecycle',
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                        })
                        existing_urls.add(full_url)
        except Exception:
            pass

        # ── 6e. Fleet-aware operational / troubleshooting / remediation docs ──
        fleet_articles_added = 0
        try:
            db = _init_db()
            cached_result, _ = _get_merged_harvest(db)
            db.close()
        except Exception:
            cached_result = None

        if cached_result:
            fleet_systems = cached_result.get('systems', [])
            fleet_versions = set()
            fleet_major_versions = set()
            fleet_platforms = set()
            fleet_products = set()
            fleet_models = set()
            for sys in fleet_systems:
                ver = sys.get('osVersion') or ''
                if ver:
                    fleet_versions.add(ver)
                    m = _re.match(r'(\d+\.\d+)', ver)
                    if m:
                        fleet_major_versions.add(m.group(1))
                plat = (sys.get('platform') or sys.get('platformType') or '').lower()
                if plat:
                    fleet_platforms.add(plat)
                prod = (sys.get('productType') or sys.get('systemType') or '').lower()
                if prod:
                    fleet_products.add(prod)
                model = (sys.get('model') or '').upper()
                if model:
                    model_family = _re.sub(r'\s+', '-', model.strip())
                    fleet_models.add(model_family)

            print(f'  [ENRICH]   Fleet profile: {len(fleet_systems)} systems, '
                  f'{len(fleet_major_versions)} ONTAP versions, '
                  f'{len(fleet_models)} model families', flush=True)

            # ── 6e-i. Version-specific ONTAP documentation ──
            for major_ver in sorted(fleet_major_versions):
                ver_docs = [
                    ('https://docs.netapp.com/us-en/ontap/release-notes/index.html', 'operations', f'ONTAP Release Notes'),
                    ('https://docs.netapp.com/us-en/ontap/upgrade/index.html', 'upgrade', f'ONTAP Upgrade Guide'),
                    ('https://docs.netapp.com/us-en/ontap/revert/index.html', 'operations', f'ONTAP Revert Procedures'),
                    ('https://docs.netapp.com/us-en/ontap/system-admin/index.html', 'operations', f'ONTAP System Administration'),
                    ('https://docs.netapp.com/us-en/ontap-cli/index.html', 'operations', f'ONTAP CLI Reference'),
                    ('https://docs.netapp.com/us-en/ontap/networking/index.html', 'operations', f'ONTAP Network Management'),
                    ('https://docs.netapp.com/us-en/ontap/security/index.html', 'security', f'ONTAP Security Hardening'),
                    ('https://docs.netapp.com/us-en/ontap/anti-ransomware/index.html', 'security', f'ONTAP Anti-Ransomware'),
                    ('https://docs.netapp.com/us-en/ontap/data-protection/index.html', 'data_protection', f'ONTAP Data Protection'),
                    ('https://docs.netapp.com/us-en/ontap/performance-admin/index.html', 'performance', f'ONTAP Performance Monitoring'),
                    ('https://docs.netapp.com/us-en/ontap/error-messages/index.html', 'troubleshooting', f'ONTAP Error Messages & Remediation'),
                    ('https://docs.netapp.com/us-en/ontap/volumes/index.html', 'operations', f'ONTAP Volume Management'),
                    ('https://docs.netapp.com/us-en/ontap/san-admin/index.html', 'operations', f'ONTAP SAN Administration'),
                    ('https://docs.netapp.com/us-en/ontap/nas-audit/index.html', 'operations', f'ONTAP NAS Audit & Tracking'),
                    ('https://docs.netapp.com/us-en/ontap/fabricpool/index.html', 'configuration', f'ONTAP FabricPool Configuration'),
                    ('https://docs.netapp.com/us-en/ontap/peering/index.html', 'data_protection', f'ONTAP Cluster Peering'),
                    ('https://docs.netapp.com/us-en/ontap/mediator/index.html', 'data_protection', f'ONTAP Mediator for MetroCluster/SMBC'),
                    ('https://docs.netapp.com/us-en/ontap/encryption-at-rest/index.html', 'security', f'ONTAP Encryption at Rest'),
                ]
                
                for doc_url, category, title in ver_docs:
                    if doc_url not in existing_urls:
                        new_articles.append({
                            'url': doc_url,
                            'title': title,
                            'source': 'docs.netapp.com',
                            'category': category,
                            'relevance': f'ONTAP {major_ver} deployed in fleet',
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                            '_fleetRelevant': True,
                        })
                        existing_urls.add(doc_url)
                        fleet_articles_added += 1

            # ── 6e-ii. Platform-specific hardware & maintenance docs ──
            platform_doc_map = {
                'aff': [
                    ('https://docs.netapp.com/us-en/ontap-systems/index.html', 'operations', 'AFF/FAS Hardware Installation & Maintenance'),
                    ('https://docs.netapp.com/us-en/ontap-systems/aff-aseries/index.html', 'operations', 'AFF A-Series Systems Installation'),
                    ('https://docs.netapp.com/us-en/ontap-systems/aff-cseries/index.html', 'operations', 'AFF C-Series Systems Installation'),
                ],
                'fas': [
                    ('https://docs.netapp.com/us-en/ontap-systems/index.html', 'operations', 'AFF/FAS Hardware Installation & Maintenance'),
                    ('https://docs.netapp.com/us-en/ontap-systems/fas/index.html', 'operations', 'FAS Systems Installation'),
                ],
                'asa': [
                    ('https://docs.netapp.com/us-en/ontap-systems/index.html', 'operations', 'AFF/FAS Hardware Installation & Maintenance'),
                    ('https://docs.netapp.com/us-en/ontap/san-admin/index.html', 'operations', 'ASA — SAN Administration (Block-Optimised)'),
                    ('https://docs.netapp.com/us-en/ontap-systems/allsan-landing/index.html', 'operations', 'ASA Systems Documentation'),
                    ('https://docs.netapp.com/us-en/asa-r2/index.html', 'operations', 'ASA r2 Systems Documentation'),
                ],
                'afx': [
                    ('https://docs.netapp.com/us-en/ontap-systems/afx/index.html', 'operations', 'AFX Systems Documentation'),
                ],
                'shelves': [
                    ('https://docs.netapp.com/us-en/ontap-systems/drive-shelves/index.html', 'operations', 'Drive Shelves Installation'),
                ],
                'switches': [
                    ('https://docs.netapp.com/us-en/ontap-systems-switches/index.html', 'operations', 'Switches Documentation'),
                ]
            }
            
            detected_families = set()
            for plat in fleet_platforms:
                for family_key in platform_doc_map:
                    if family_key in plat: detected_families.add(family_key)
            for prod in fleet_products:
                for family_key in platform_doc_map:
                    if family_key in prod: detected_families.add(family_key)
            for model in fleet_models:
                model_l = model.lower()
                if 'aff' in model_l or model_l.startswith('a'): detected_families.add('aff')
                if 'fas' in model_l: detected_families.add('fas')
                if 'asa' in model_l: detected_families.add('asa')
                if 'afx' in model_l: detected_families.add('afx')

            if not detected_families:
                detected_families = {'aff', 'fas'}

            detected_families.add('shelves')
            detected_families.add('switches')

            for family in detected_families:
                docs = platform_doc_map.get(family, [])
                for doc_url, category, title in docs:
                    if doc_url not in existing_urls:
                        new_articles.append({
                            'url': doc_url,
                            'title': title,
                            'source': 'docs.netapp.com',
                            'category': category,
                            'relevance': f'{family.upper()} platform in fleet',
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                            '_fleetRelevant': True,
                        })
                        existing_urls.add(doc_url)
                        fleet_articles_added += 1

            # ── 6e-iii. Model-specific hardware procedures ──
            for model in sorted(fleet_models):
                model_slug = model.lower().replace(' ', '-')
                hw_docs = [
                    (f'https://docs.netapp.com/us-en/ontap-systems/{model_slug}/install-setup.html',
                     'operations', f'{model} — Installation & Setup'),
                    (f'https://docs.netapp.com/us-en/ontap-systems/{model_slug}/maintain-overview.html',
                     'operations', f'{model} — Hardware Maintenance'),
                ]
                for doc_url, category, title in hw_docs:
                    if doc_url not in existing_urls:
                        new_articles.append({
                            'url': doc_url,
                            'title': title,
                            'source': 'docs.netapp.com',
                            'category': category,
                            'relevance': f'{model} deployed in fleet',
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                            '_fleetRelevant': True,
                        })
                        existing_urls.add(doc_url)
                        fleet_articles_added += 1

            # ── 6e-iv. Fleet KB searches (JSON-LD category crawling) ──
            fleet_kb_urls = [
                'https://kb.netapp.com/on-prem/ontap/da',
                'https://kb.netapp.com/on-prem/ontap/DP',
                'https://kb.netapp.com/on-prem/ontap/DM',
                'https://kb.netapp.com/on-prem/ontap/mc',
                'https://kb.netapp.com/on-prem/ontap/DP/SnapMirror',
                'https://kb.netapp.com/on-prem/ontap/DP/SnapLock',
                'https://kb.netapp.com/on-prem/ontap/da/NAS',
                'https://kb.netapp.com/on-prem/ontap/da/SAN',
            ]
            
            for base_url in fleet_kb_urls:
                try:
                    text, err = _enrich_fetch(base_url, timeout=15)
                    if not err and text:
                        ld_blocks = _re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', text, _re.DOTALL)
                        for block in ld_blocks:
                            try:
                                data = _json_mod.loads(block)
                                if 'mainEntity' in data:
                                    for item in data['mainEntity'].get('itemListElement', []):
                                        url = item.get('url', '')
                                        name = item.get('name', '')
                                        if url and url.startswith('https://kb.netapp.com/'):
                                            if url not in existing_urls:
                                                new_articles.append({
                                                    'url': url,
                                                    'title': html.unescape(name).strip() if name else url.split('/')[-1].replace('-', ' ').title(),
                                                    'source': 'kb.netapp.com',
                                                    'category': 'troubleshooting',
                                                    'relevance': 'fleet-specific',
                                                    'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                                                    '_fleetRelevant': True,
                                                })
                                                existing_urls.add(url)
                                                fleet_articles_added += 1
                            except: pass
                    time.sleep(2)
                except Exception:
                    pass

            # ── 6e-v. Remediation docs for active risks/advisories ──
            if BULLETINS_PATH.exists():
                try:
                    bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
                    bulletins = bdata.get('bulletins', [])
                    critical_bulletins = [
                        b for b in bulletins
                        if b.get('severity', '').lower() in ('critical', 'high')
                    ]
                    
                    remediation_docs = [
                        ('https://docs.netapp.com/us-en/ontap/antivirus/index.html', 'Antivirus Configuration'),
                        ('https://docs.netapp.com/us-en/ontap/anti-ransomware/index.html', 'Anti-Ransomware Configuration'),
                        ('https://docs.netapp.com/us-en/ontap/nas-audit/index.html', 'NAS Audit Configuration'),
                        ('https://docs.netapp.com/us-en/ontap/multi-admin-verify/index.html', 'Multi-Admin Verify'),
                        ('https://docs.netapp.com/us-en/ontap/snaplock/index.html', 'SnapLock Configuration'),
                        ('https://docs.netapp.com/us-en/ontap/authentication/workflow-concept.html', 'Authentication Workflow'),
                        ('https://docs.netapp.com/us-en/ontap-technical-reports/ransomware-solutions/ransomware-overview.html', 'Ransomware Solutions Overview'),
                    ]
                    
                    for b in critical_bulletins[:20]:
                        adv_url = b.get('url')
                        if adv_url and adv_url.startswith('https://security.netapp.com/') and adv_url not in existing_urls:
                            new_articles.append({
                                'url': adv_url,
                                'title': f"Advisory Remediation: {b.get('title', 'Security Bulletin')}",
                                'source': 'security.netapp.com',
                                'category': 'remediation',
                                'relevance': 'Active critical advisory',
                                'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                                '_fleetRelevant': True,
                            })
                            existing_urls.add(adv_url)
                            fleet_articles_added += 1
                            
                    for r_url, r_title in remediation_docs:
                        if r_url not in existing_urls:
                            new_articles.append({
                                'url': r_url,
                                'title': r_title,
                                'source': 'docs.netapp.com',
                                'category': 'remediation',
                                'relevance': 'Security Remediation Guide',
                                'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                                '_fleetRelevant': True,
                            })
                            existing_urls.add(r_url)
                            fleet_articles_added += 1
                            
                except Exception:
                    pass

            print(f'  [ENRICH]   Fleet-aware docs: +{fleet_articles_added} articles '
                  f'for {len(fleet_major_versions)} ONTAP versions, '
                  f'{len(detected_families)} platform families', flush=True)

            # ── 6f. 3rd Party Vendor Documentation & Best Practice Alignment ──
            # Comprehensive vendor guideline enrichment: detects which 3rd party
            # integrations are in use (or likely in use) based on fleet telemetry,
            # then pulls relevant vendor documentation, NetApp configuration
            # guidelines, and best practice alignment notes.
            vendor_articles_added = 0

            # ── Fleet Integration Detection Heuristics ──
            # Scan fleet telemetry for signals that indicate which 3rd party
            # platforms/tools are in use or relevant.
            fleet_signals = {
                'vmware':    False, 'hyperv':     False, 'kvm_linux':  False,
                'proxmox':   False, 'nutanix':    False, 'kubernetes': False,
                'cisco_san': False, 'brocade_fc': False, 'broadcom_eth': False,
                'oracle_db': False, 'mssql':      False, 'sap_hana':   False,
                'veeam':     False, 'commvault':  False, 'rubrik':     False,
                'cohesity':  False, 'hycu':       False, 'veritas':    False,
                'snapcenter': False, 'fabricpool': False, 'metrocluster': False,
                'snapmirror': False, 'arp':        False, 'fpolicy':    False,
                'eseries':   False, 'storagegrid': False, 'asa_r2':     False,
                'afx':       False, 'nvme':       False, 'iscsi':      False,
                'fc_san':    False, 'nfs':        False, 'smb_cifs':   False,
                'ai_ml':     False, 'splunk':     False, 'crowdstrike': False,
                'paloalto':  False, 'varonis':    False, 'cyberark':   False,
                'flexpod':   False,
            }

            for sys_item in fleet_systems:
                plat_str = (sys_item.get('platform') or sys_item.get('platformType') or '').lower()
                model_str = (sys_item.get('model') or '').lower()
                prod_str = (sys_item.get('productType') or sys_item.get('systemType') or '').lower()
                ver_str = sys_item.get('osVersion') or ''
                all_text = f'{plat_str} {model_str} {prod_str}'.lower()

                # Platform type detection
                if 'storagegrid' in all_text: fleet_signals['storagegrid'] = True
                if 'e-series' in all_text or 'ef6' in all_text or 'ef3' in all_text or 'ef50' in all_text or 'ef80' in all_text or 'e2800' in all_text or 'e5700' in all_text:
                    fleet_signals['eseries'] = True
                # the storage controllers of StorageGRID appliances (E-Series number models such as 2806) run SANtricity OS even when Active IQ files them under StorageGRID
                if _re.match(r'^(28|29|40|57)\d{2}$', model_str.strip()): fleet_signals['eseries'] = True
                if 'asa' in all_text and ('r2' in all_text or 'a20' in model_str or 'a30' in model_str or 'a50' in model_str or 'a70' in model_str or 'a90' in model_str):
                    fleet_signals['asa_r2'] = True
                if 'afx' in all_text: fleet_signals['afx'] = True
                if 'flexpod' in all_text or 'ucs' in all_text: fleet_signals['flexpod'] = True
                if 'nutanix' in all_text: fleet_signals['nutanix'] = True

                # Feature/protocol detection from system properties
                if sys_item.get('isARPEnabled'): fleet_signals['arp'] = True
                if sys_item.get('isFabricPoolEnabled') or (sys_item.get('efficiency') or {}).get('fabricPoolTieredTB', 0) > 0:
                    fleet_signals['fabricpool'] = True
                if sys_item.get('snapmirror') and sys_item.get('snapmirror', {}).get('enabled'):
                    fleet_signals['snapmirror'] = True
                # Fixed field-name mismatch: the harvested field is "isMetroCluster"
                # (server.py systems_out), not "isMetroClusterConfigured" -- the old
                # key was never set anywhere, so this signal was permanently False
                # even for genuine MetroCluster fleets, silently suppressing the
                # MetroCluster vendor-guidelines articles from ever being recommended.
                if sys_item.get('isMetroCluster'):
                    fleet_signals['metrocluster'] = True

                # Switch detection from switch data
                switches = sys_item.get('switches') or sys_item.get('clusterSwitches') or []
                if isinstance(switches, list):
                    for sw in switches:
                        sw_model = (sw.get('model') or sw.get('switchModel') or '').lower()
                        sw_vendor = (sw.get('vendor') or '').lower()
                        if 'cisco' in sw_model or 'cisco' in sw_vendor or 'nexus' in sw_model or 'mds' in sw_model:
                            fleet_signals['cisco_san'] = True
                        if 'brocade' in sw_model or 'brocade' in sw_vendor:
                            fleet_signals['brocade_fc'] = True
                        if 'broadcom' in sw_model or 'bes-53248' in sw_model:
                            fleet_signals['broadcom_eth'] = True

                # Host/hypervisor detection from connected hosts
                hosts = sys_item.get('hosts') or sys_item.get('connectedHosts') or []
                if isinstance(hosts, list):
                    for host in hosts:
                        host_os = (host.get('os') or host.get('osType') or host.get('type') or '').lower()
                        if 'vmware' in host_os or 'esxi' in host_os or 'vsphere' in host_os:
                            fleet_signals['vmware'] = True
                        if 'hyper-v' in host_os or 'hyperv' in host_os or 'windows' in host_os:
                            fleet_signals['hyperv'] = True
                        if 'linux' in host_os or 'rhel' in host_os or 'suse' in host_os or 'ubuntu' in host_os or 'centos' in host_os:
                            fleet_signals['kvm_linux'] = True

                # Protocol detection from LIF/interface data
                lifs = sys_item.get('lifs') or sys_item.get('interfaces') or []
                if isinstance(lifs, list):
                    for lif in lifs:
                        proto = (lif.get('dataProtocol') or lif.get('protocol') or '').lower()
                        if 'nfs' in proto: fleet_signals['nfs'] = True
                        if 'cifs' in proto or 'smb' in proto: fleet_signals['smb_cifs'] = True
                        if 'iscsi' in proto: fleet_signals['iscsi'] = True
                        if 'fc' in proto or 'fcp' in proto: fleet_signals['fc_san'] = True
                        if 'nvme' in proto: fleet_signals['nvme'] = True

                # Risk-based detection (risks mentioning 3rd party tools)
                risks = sys_item.get('risks') or []
                if isinstance(risks, list):
                    for risk in risks:
                        risk_text = (risk.get('description') or risk.get('name') or '').lower()
                        if 'snapcenter' in risk_text: fleet_signals['snapcenter'] = True
                        if 'fpolicy' in risk_text: fleet_signals['fpolicy'] = True
                        if 'veeam' in risk_text: fleet_signals['veeam'] = True
                        if 'commvault' in risk_text or 'intellisnap' in risk_text: fleet_signals['commvault'] = True
                        if 'flexPod' in risk_text or 'flexpod' in risk_text or 'ucs' in risk_text: fleet_signals['flexpod'] = True
                        if 'nutanix' in risk_text or 'ahv' in risk_text: fleet_signals['nutanix'] = True
                        # Backup vendors
                        if 'rubrik' in risk_text: fleet_signals['rubrik'] = True
                        if 'cohesity' in risk_text: fleet_signals['cohesity'] = True
                        if 'hycu' in risk_text: fleet_signals['hycu'] = True
                        if 'veritas' in risk_text or 'netbackup' in risk_text or 'backup exec' in risk_text: fleet_signals['veritas'] = True
                        # Databases
                        if 'oracle' in risk_text or 'dnfs' in risk_text or 'asm' in risk_text: fleet_signals['oracle_db'] = True
                        if 'sql server' in risk_text or 'mssql' in risk_text or 'always on' in risk_text: fleet_signals['mssql'] = True
                        if 'sap hana' in risk_text or 'sap' in risk_text: fleet_signals['sap_hana'] = True
                        # Security & observability
                        if 'crowdstrike' in risk_text or 'falcon' in risk_text: fleet_signals['crowdstrike'] = True
                        if 'palo alto' in risk_text or 'prisma' in risk_text or 'cortex' in risk_text: fleet_signals['paloalto'] = True
                        if 'varonis' in risk_text: fleet_signals['varonis'] = True
                        if 'cyberark' in risk_text: fleet_signals['cyberark'] = True
                        if 'splunk' in risk_text: fleet_signals['splunk'] = True
                        # Kubernetes / containers
                        if 'kubernetes' in risk_text or 'trident' in risk_text or 'openshift' in risk_text: fleet_signals['kubernetes'] = True
                        # AI/ML workloads
                        if 'gpu' in risk_text or 'dgx' in risk_text or 'nvidia' in risk_text or 'ai ' in risk_text or 'machine learning' in risk_text: fleet_signals['ai_ml'] = True

                # Host-based extended detection (Proxmox, Nutanix, Kubernetes)
                if isinstance(hosts, list):
                    for host in hosts:
                        host_os = (host.get('os') or host.get('osType') or host.get('type') or '').lower()
                        if 'proxmox' in host_os or 'pve' in host_os: fleet_signals['proxmox'] = True
                        if 'nutanix' in host_os or 'ahv' in host_os: fleet_signals['nutanix'] = True

            # Count detected integrations
            detected_count = sum(1 for v in fleet_signals.values() if v)
            print(f'  [ENRICH]   Fleet integration signals: {detected_count} detected '
                  f'({", ".join(k for k, v in fleet_signals.items() if v) or "none"})', flush=True)

            # ── Vendor Documentation Source Registry ──
            # Maps vendor documentation URLs to categories, with fleet signal
            # conditions for relevance-aware enrichment. URLs with condition=None
            # are always fetched (core NetApp best practices). URLs with a
            # condition are only fetched when that fleet signal is detected.
            VENDOR_GUIDELINE_SOURCES = [
                # ═══════════════════════════════════════════════════════════════
                # CORE NETAPP BEST PRACTICES (always fetched)
                # ═══════════════════════════════════════════════════════════════
                # Security hardening & zero trust
                {'url': 'https://docs.netapp.com/us-en/ontap/security/index.html',
                 'title': 'ONTAP Security Hardening Guide', 'category': 'best_practices',
                 'alignment': 'TLS 1.2+ minimum, disable HTTP, MFA, MAV for destructive ops',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/zero-trust/zero-trust-overview.html',
                 'title': 'Zero Trust Architecture with ONTAP', 'category': 'best_practices',
                 'alignment': 'Zero-trust microsegmentation, least-privilege SVM isolation',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/anti-ransomware/index.html',
                 'title': 'Autonomous Ransomware Protection (ARP) Configuration',
                 'category': 'best_practices',
                 'alignment': 'ARP/AI (9.16.1+) zero-learning ML detection, 99% precision',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/encryption-at-rest/index.html',
                 'title': 'ONTAP Encryption at Rest (NVE/NAE)', 'category': 'best_practices',
                 'alignment': 'Data-at-rest encryption, key management, FIPS 140-2 compliance',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/multi-admin-verify/index.html',
                 'title': 'Multi-Admin Verification (MAV)', 'category': 'best_practices',
                 'alignment': 'MAV prevents single-admin destructive operations (9.11.1+)',
                 'condition': None},
                # Data protection & DR
                {'url': 'https://docs.netapp.com/us-en/ontap/data-protection/index.html',
                 'title': 'ONTAP Data Protection Overview', 'category': 'best_practices',
                 'alignment': 'SnapMirror, SnapVault, snapshot policies, consistency groups',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/snapmirror-active-sync/index.html',
                 'title': 'SnapMirror Active Sync (zero RPO/RTO)', 'category': 'best_practices',
                 'alignment': 'Transparent app failover <15s, requires Mediator + AFF/ASA',
                 'condition': None},
                # Performance & efficiency
                {'url': 'https://docs.netapp.com/us-en/ontap/performance-admin/index.html',
                 'title': 'ONTAP Performance Monitoring & QoS', 'category': 'best_practices',
                 'alignment': 'Adaptive QoS policies, workload balancing, latency monitoring',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/volumes/deduplication-data-compression-efficiency-concept.html',
                 'title': 'Storage Efficiency (Dedup/Compression)', 'category': 'best_practices',
                 'alignment': 'Inline dedup+compression, post-process dedup scheduling',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # VIRTUALIZATION — VMware vSphere
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-tools-vmware-vsphere-10/index.html',
                 'title': 'ONTAP Tools for VMware vSphere 10.x', 'category': 'vendor_guidelines',
                 'alignment': 'OTV 10.x for VAAI, VASA 3.0, vVols provisioning',
                 'condition': 'vmware'},
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-vsphere-overview.html',
                 'title': 'VMware vSphere with ONTAP Best Practices', 'category': 'vendor_guidelines',
                 'alignment': 'NFS/iSCSI/FC datastore config, ESXi host settings, VAAI',
                 'condition': 'vmware'},
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-otv-hardening-overview.html',
                 'title': 'VMware OTV Security Hardening', 'category': 'vendor_guidelines',
                 'alignment': 'OTV appliance hardening, certificate management',
                 'condition': 'vmware'},
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-srm-overview.html',
                 'title': 'VMware SRM with ONTAP (DR Automation)', 'category': 'vendor_guidelines',
                 'alignment': 'SRA configuration, SnapMirror-based DR failover for VMs',
                 'condition': 'vmware'},
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/vmware/vmware-vvols-overview.html',
                 'title': 'VMware vVols with ONTAP', 'category': 'vendor_guidelines',
                 'alignment': 'Per-VM storage policy, VASA Provider, FlexVol-backed vVols',
                 'condition': 'vmware'},
                {'url': 'https://docs.netapp.com/us-en/sc-plugin-vmware-vsphere/index.html',
                 'title': 'SnapCenter Plugin for VMware vSphere', 'category': 'vendor_guidelines',
                 'alignment': 'Application-consistent VM snapshots, backup scheduling',
                 'condition': 'vmware'},
                # VMware 3rd party docs
                {'url': 'https://docs.vmware.com/en/VMware-vSphere/index.html',
                 'title': 'VMware vSphere Documentation Portal', 'category': 'vendor_guidelines',
                 'alignment': 'Official VMware vSphere release docs and compatibility',
                 'condition': 'vmware'},
                {'url': 'https://knowledge.broadcom.com/external/article?articleNumber=315039',
                 'title': 'VMware NFS Best Practices (Broadcom KB)', 'category': 'vendor_guidelines',
                 'alignment': 'ESXi NFS mount options, timeout settings, multipath',
                 'condition': 'vmware'},

                # ═══════════════════════════════════════════════════════════════
                # VIRTUALIZATION — Microsoft Hyper-V
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap/smb-hyper-v-sql/index.html',
                 'title': 'ONTAP SMB for Hyper-V and SQL Server', 'category': 'vendor_guidelines',
                 'alignment': 'SMB 3.0 ODX, CSV with iSCSI, Hyper-V over SMB best practices',
                 'condition': 'hyperv'},
                {'url': 'https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/best-practices-analyzer/best-practices-analyzer-for-hyper-v',
                 'title': 'Microsoft Hyper-V Best Practices Analyzer', 'category': 'vendor_guidelines',
                 'alignment': 'Microsoft-recommended Hyper-V configuration guidelines',
                 'condition': 'hyperv'},
                {'url': 'https://docs.netapp.com/us-en/ontap-sanhost/hu_wuhu_72.html',
                 'title': 'Windows Unified Host Utilities 7.2', 'category': 'vendor_guidelines',
                 'alignment': 'MPIO configuration, disk timeout settings, iSCSI initiator',
                 'condition': 'hyperv'},

                # ═══════════════════════════════════════════════════════════════
                # VIRTUALIZATION — KVM/Linux
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-sanhost/hu_luhu_71.html',
                 'title': 'Linux Host Utilities 7.1 Configuration', 'category': 'vendor_guidelines',
                 'alignment': 'dm-multipath, iSCSI initiator, NFS mount options for Linux',
                 'condition': 'kvm_linux'},
                {'url': 'https://docs.netapp.com/us-en/ontap/nfs-config/index.html',
                 'title': 'ONTAP NFS Configuration for Linux Hosts', 'category': 'vendor_guidelines',
                 'alignment': 'NFSv4.1 export policies, Kerberos, pNFS for FlexGroup',
                 'condition': 'kvm_linux'},

                # ═══════════════════════════════════════════════════════════════
                # CONTAINERS — Kubernetes / OpenShift
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/trident/index.html',
                 'title': 'Astra Trident CSI Driver Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'Trident 26.02.1 GA, StorageClass config, backend setup',
                 'condition': 'kubernetes'},
                {'url': 'https://docs.netapp.com/us-en/astra-control-center/index.html',
                 'title': 'Astra Control Center (K8s App Data Management)',
                 'category': 'vendor_guidelines',
                 'alignment': 'Application-aware backup/restore/clone for Kubernetes',
                 'condition': 'kubernetes'},

                # ═══════════════════════════════════════════════════════════════
                # SAN SWITCHING — Cisco
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-systems-switches/index.html',
                 'title': 'NetApp Switch Documentation Portal', 'category': 'vendor_guidelines',
                 'alignment': 'Cluster/MetroCluster switch install, firmware upgrade procedures',
                 'condition': 'cisco_san'},
                {'url': 'https://www.cisco.com/c/en/us/support/switches/nexus-9000-series-switches/series.html',
                 'title': 'Cisco Nexus 9000 Series Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'NX-OS 10.4.2 recommended for AFX, 9.3(12) for legacy 9336C-FX2',
                 'condition': 'cisco_san'},
                {'url': 'https://www.cisco.com/c/en/us/support/switches/mds-9000-series-multilayer-switches/series.html',
                 'title': 'Cisco MDS 9000 FC SAN Switch Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'MDS firmware 9.2(2) recommended, FC zone configuration',
                 'condition': 'cisco_san'},

                # ═══════════════════════════════════════════════════════════════
                # SAN SWITCHING — Broadcom/Brocade
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.broadcom.com/docs/FOS-92x-Admin',
                 'title': 'Brocade Fabric OS 9.2.x Administration Guide',
                 'category': 'vendor_guidelines',
                 'alignment': 'FOS 9.2.1 recommended, TruFOS certificate requirements',
                 'condition': 'brocade_fc'},
                {'url': 'https://techdocs.broadcom.com/us/en/fibre-channel-networking/fabric-os/fabric-os-administration/9-2-x.html',
                 'title': 'Broadcom Fabric OS Administration (9.2.x)',
                 'category': 'vendor_guidelines',
                 'alignment': 'Zone configuration, ISL trunking, firmware management',
                 'condition': 'brocade_fc'},

                # ═══════════════════════════════════════════════════════════════
                # BACKUP & DATA PROTECTION — Veeam
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://helpcenter.veeam.com/docs/backup/plugins/netapp_ontap_plugin.html',
                 'title': 'Veeam NetApp ONTAP Plugin Guide', 'category': 'vendor_guidelines',
                 'alignment': 'NetApp Plugin v2 for VBR 12.3+, snapshot orchestration',
                 'condition': 'veeam'},
                {'url': 'https://helpcenter.veeam.com/docs/backup/plugins/netapp_ontap_snapdiff.html',
                 'title': 'Veeam SnapDiff CFT Configuration', 'category': 'vendor_guidelines',
                 'alignment': 'Changed File Tracking via ONTAP SnapDiff API, NOT on 9.10.1-P10',
                 'condition': 'veeam'},
                {'url': 'https://www.veeam.com/kb4516',
                 'title': 'Veeam NetApp ONTAP Integration Requirements', 'category': 'vendor_guidelines',
                 'alignment': 'Storage integration compatibility matrix, plugin versions',
                 'condition': 'veeam'},

                # ═══════════════════════════════════════════════════════════════
                # BACKUP & DATA PROTECTION — Commvault
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://documentation.commvault.com/2024e/essential/snap_backup_netapp.html',
                 'title': 'Commvault IntelliSnap for NetApp ONTAP', 'category': 'vendor_guidelines',
                 'alignment': 'IntelliSnap snapshot orchestration, SnapVault integration',
                 'condition': 'commvault'},

                # ═══════════════════════════════════════════════════════════════
                # BACKUP & DATA PROTECTION — Rubrik
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://www.rubrik.com/solutions/netapp',
                 'title': 'Rubrik for NetApp ONTAP Integration', 'category': 'vendor_guidelines',
                 'alignment': 'NAS Cloud Direct, NDMP backup, Security Cloud DSPM',
                 'condition': 'rubrik'},

                # ═══════════════════════════════════════════════════════════════
                # BACKUP & DATA PROTECTION — Cohesity
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.cohesity.com/',
                 'title': 'Cohesity DataProtect Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'NDMP/NFS registration, DataHawk threat scanning',
                 'condition': 'cohesity'},

                # ═══════════════════════════════════════════════════════════════
                # BACKUP & DATA PROTECTION — HYCU
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://support.hycu.com/hc/en-us/categories/360001985619-HYCU-for-NetApp',
                 'title': 'HYCU for NetApp ONTAP Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'Agentless REST API integration, R-Shield YARA scanning',
                 'condition': 'hycu'},

                # ═══════════════════════════════════════════════════════════════
                # BACKUP & DATA PROTECTION — SnapCenter (always if ONTAP)
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/snapcenter/index.html',
                 'title': 'SnapCenter Software Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'Application-consistent backups for Oracle, SQL, VMware, SAP',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # DATABASES — Oracle
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/oracle/oracle-overview.html',
                 'title': 'Oracle Database on ONTAP Best Practices', 'category': 'vendor_guidelines',
                 'alignment': 'dNFS config, ASM on iSCSI/FC, RMAN to NFS, SnapCenter Oracle',
                 'condition': 'oracle_db'},
                {'url': 'https://docs.oracle.com/en/database/oracle/oracle-database/23/ntdbi/',
                 'title': 'Oracle Database NFS Direct (dNFS) Guide', 'category': 'vendor_guidelines',
                 'alignment': 'Oracle-side dNFS setup, oranfstab, multipath dispatchers',
                 'condition': 'oracle_db'},

                # ═══════════════════════════════════════════════════════════════
                # DATABASES — Microsoft SQL Server
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/mssql/mssql-overview.html',
                 'title': 'Microsoft SQL Server on ONTAP Best Practices', 'category': 'vendor_guidelines',
                 'alignment': 'SMB 3.0 for .mdf/.ldf, iSCSI MPIO, tempdb on NVMe/TCP',
                 'condition': 'mssql'},
                {'url': 'https://learn.microsoft.com/en-us/sql/sql-server/install/hardware-and-software-requirements-for-installing-sql-server',
                 'title': 'SQL Server Hardware & Software Requirements', 'category': 'vendor_guidelines',
                 'alignment': 'Microsoft storage requirements for SQL Server deployments',
                 'condition': 'mssql'},

                # ═══════════════════════════════════════════════════════════════
                # DATABASES — SAP HANA
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/sap-hana/sap-hana-overview.html',
                 'title': 'SAP HANA on ONTAP Best Practices', 'category': 'vendor_guidelines',
                 'alignment': 'SAP HANA TDI certification, NFS data/log volume layout',
                 'condition': 'sap_hana'},

                # ═══════════════════════════════════════════════════════════════
                # SAN HOST UTILITIES & MULTIPATH
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-sanhost/',
                 'title': 'NetApp SAN Host Configuration Guide', 'category': 'vendor_guidelines',
                 'alignment': 'OS-specific SAN host settings, multipath, HBA drivers',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap-sanhost/hu_vsphere_8.html',
                 'title': 'VMware ESXi 8.x SAN Host Settings', 'category': 'vendor_guidelines',
                 'alignment': 'ESXi multipath PSP, disk timeout, NFS VAAI plugin',
                 'condition': 'vmware'},

                # ═══════════════════════════════════════════════════════════════
                # PROTOCOLS — NVMe, iSCSI, FC, NFS, SMB
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap/san-admin/index.html',
                 'title': 'ONTAP SAN Administration (iSCSI/FC/NVMe)', 'category': 'best_practices',
                 'alignment': 'LUN provisioning, igroup config, ALUA, port sets',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap/nvme/index.html',
                 'title': 'ONTAP NVMe-oF Configuration', 'category': 'vendor_guidelines',
                 'alignment': 'NVMe/FC and NVMe/TCP setup, namespace management (9.14.1+)',
                 'condition': 'nvme'},

                # ═══════════════════════════════════════════════════════════════
                # CLOUD TIERING — FabricPool
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap/fabricpool/index.html',
                 'title': 'FabricPool Cloud Tiering Configuration', 'category': 'best_practices',
                 'alignment': 'Cold data tiering to S3/Azure/GCS, auto/snapshot-only policies',
                 'condition': 'fabricpool'},

                # ═══════════════════════════════════════════════════════════════
                # METROCLUSTER & HA
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-metrocluster/index.html',
                 'title': 'MetroCluster Configuration & Management', 'category': 'vendor_guidelines',
                 'alignment': 'FC/IP MetroCluster, ISL requirements, switchover/switchback',
                 'condition': 'metrocluster'},
                {'url': 'https://docs.netapp.com/us-en/ontap/mediator/index.html',
                 'title': 'ONTAP Mediator for MetroCluster/SMBC', 'category': 'vendor_guidelines',
                 'alignment': 'Mediator deployment for automatic unplanned switchover (AUSO)',
                 'condition': 'metrocluster'},

                # ═══════════════════════════════════════════════════════════════
                # SECURITY & CYBER VENDORS
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap/nas-audit/index.html',
                 'title': 'ONTAP NAS Auditing & FPolicy', 'category': 'vendor_guidelines',
                 'alignment': 'FPolicy for 3rd party security (Varonis, Netwrix, Superna)',
                 'condition': 'fpolicy'},
                {'url': 'https://docs.netapp.com/us-en/ontap/antivirus/index.html',
                 'title': 'ONTAP Antivirus (Vscan) Configuration', 'category': 'best_practices',
                 'alignment': 'Vscan integration with CrowdStrike, Sophos, Symantec, McAfee',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # AI / ML WORKLOADS
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/netapp-dataops-toolkit/',
                 'title': 'NetApp DataOps Toolkit (AI/ML)', 'category': 'vendor_guidelines',
                 'alignment': 'Python library for data scientists, NearClone, Jupyter',
                 'condition': 'ai_ml'},

                # ═══════════════════════════════════════════════════════════════
                # MONITORING & OBSERVABILITY
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://netapp.github.io/harvest/',
                 'title': 'NetApp Harvest 2.0 (Prometheus/Grafana)', 'category': 'vendor_guidelines',
                 'alignment': 'Open-source ONTAP metrics, pre-built Grafana dashboards',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/active-iq-unified-manager/index.html',
                 'title': 'Active IQ Unified Manager', 'category': 'vendor_guidelines',
                 'alignment': 'Fleet-wide ONTAP monitoring, health scoring, event management',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # E-SERIES / STORAGEGRID
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/e-series-santricity/index.html',
                 'title': 'SANtricity System Manager Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'E-Series block array management, firmware updates',
                 'condition': 'eseries'},
                {'url': 'https://docs.netapp.com/us-en/storagegrid/index.html',
                 'title': 'StorageGRID Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'Object storage grid management, ILM policies, S3 API',
                 'condition': 'storagegrid'},

                # ═══════════════════════════════════════════════════════════════
                # ASA r2 / AFX
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/asa-r2/index.html',
                 'title': 'ASA r2 Systems Documentation', 'category': 'vendor_guidelines',
                 'alignment': 'Storage units, SAN-optimized provisioning, SAZ topology',
                 'condition': 'asa_r2'},
                {'url': 'https://docs.netapp.com/us-en/ontap-systems/afx/index.html',
                 'title': 'AFX Disaggregated ONTAP Systems', 'category': 'vendor_guidelines',
                 'alignment': 'AFX 1K/2K hardware, NSM140 shelves, REST-only API',
                 'condition': 'afx'},

                # ═══════════════════════════════════════════════════════════════
                # AUTOMATION & DEVOPS
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-automation/index.html',
                 'title': 'ONTAP REST API Automation', 'category': 'best_practices',
                 'alignment': 'REST API for all ONTAP operations, Ansible modules',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # CLOUD INTEGRATIONS
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/bluexp-cloud-volumes-ontap/index.html',
                 'title': 'Cloud Volumes ONTAP (CVO)', 'category': 'vendor_guidelines',
                 'alignment': 'CVO 9.18.1 across AWS/Azure/GCP, same Trident/SnapCenter surface',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/bluexp-fsx-ontap/index.html',
                 'title': 'Amazon FSx for ONTAP', 'category': 'vendor_guidelines',
                 'alignment': 'Fully managed ONTAP on AWS, sub-ms SSD latency',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/bluexp-azure-netapp-files/index.html',
                 'title': 'Azure NetApp Files (ANF)', 'category': 'vendor_guidelines',
                 'alignment': 'Azure-native file storage, migration assistant, cache volumes',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/bluexp-google-cloud-netapp-volumes/index.html',
                 'title': 'Google Cloud NetApp Volumes (GCNV)', 'category': 'vendor_guidelines',
                 'alignment': 'GCNV Flex Unified service level, backup/replication GA',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # MIGRATION
                # ═══════════════════════════════════════════════════════════════
                {'url': 'https://docs.netapp.com/us-en/ontap-fli/',
                 'title': 'Foreign LUN Import (FLI)', 'category': 'vendor_guidelines',
                 'alignment': 'Non-disruptive LUN migration from 3rd party arrays to ONTAP',
                 'condition': None},

                # ═══════════════════════════════════════════════════════════════
                # CERTIFIED REFERENCE ARCHITECTURES & VALIDATED DESIGNS (NVA/CVD)
                # ═══════════════════════════════════════════════════════════════
                # FlexPod (Cisco + NetApp converged infrastructure)
                {'url': 'https://www.cisco.com/c/en/us/solutions/design-zone/data-center-design-guides/flexpod-design-guides.html',
                 'title': 'FlexPod Design Zone — Cisco Validated Designs (CVDs)',
                 'category': 'reference_architecture',
                 'alignment': 'Cisco UCS + NetApp ONTAP converged infrastructure — validated end-to-end designs for enterprise workloads',
                 'condition': None},
                {'url': 'https://www.netapp.com/flexpod/',
                 'title': 'FlexPod Solutions Portal',
                 'category': 'reference_architecture',
                 'alignment': 'NetApp + Cisco joint solution: compute, network, storage — pre-validated reference architectures',
                 'condition': 'flexpod'},
                {'url': 'https://docs.netapp.com/us-en/flexpod/',
                 'title': 'FlexPod Documentation Center',
                 'category': 'reference_architecture',
                 'alignment': 'FlexPod deployment guides, upgrade procedures, and architecture updates',
                 'condition': 'flexpod'},

                # NetApp Verified Architectures (NVA) — workload-specific validated designs
                {'url': 'https://www.netapp.com/data-management/resources/?type=verified-architecture',
                 'title': 'NetApp Verified Architectures (NVA) Library',
                 'category': 'reference_architecture',
                 'alignment': 'Workload-specific validated architectures: databases, VDI, AI/ML, healthcare, SAP, analytics',
                 'condition': None},

                # Technical Reports (TRs) — deep-dive reference documents
                {'url': 'https://www.netapp.com/media/10674-tr4569.pdf',
                 'title': 'TR-4569: ONTAP 9 Security Hardening Guide',
                 'category': 'reference_architecture',
                 'alignment': 'NetApp-certified security hardening procedures, CIS benchmarks, STIG compliance, zero-trust',
                 'condition': None},
                {'url': 'https://www.netapp.com/media/10720-tr4067.pdf',
                 'title': 'TR-4067: NFS on ONTAP Best Practices',
                 'category': 'reference_architecture',
                 'alignment': 'NFS v3/v4.1 tuning, mount options, pNFS, VMware NFS datastores',
                 'condition': 'nfs'},
                {'url': 'https://www.netapp.com/media/16423-tr-4515.pdf',
                 'title': 'TR-4515: ONTAP AFF All-SAN Array Systems',
                 'category': 'reference_architecture',
                 'alignment': 'AFF/ASA SAN design: FC, iSCSI, NVMe/FC, multipathing, ALUA',
                 'condition': 'fc_san'},
                {'url': 'https://www.netapp.com/media/85481-tr-4929.pdf',
                 'title': 'TR-4929: FlexPod Datacenter with Cisco UCS',
                 'category': 'reference_architecture',
                 'alignment': 'FlexPod DC reference architecture: Cisco UCS X-Series + AFF A-Series + Nexus 9000',
                 'condition': 'flexpod'},
                {'url': 'https://www.netapp.com/media/21702-tr-4616.pdf',
                 'title': 'TR-4616: NFS Kerberos in ONTAP',
                 'category': 'reference_architecture',
                 'alignment': 'NFS Kerberos krb5p in-flight encryption, Microsoft AD integration, mutual authentication',
                 'condition': None},
                {'url': 'https://www.netapp.com/media/17229-tr4571.pdf',
                 'title': 'TR-4571: FlexPod Solution Architecture',
                 'category': 'reference_architecture',
                 'alignment': 'End-to-end FlexPod architectural deep-dive: compute, network, storage tiers',
                 'condition': 'flexpod'},
                {'url': 'https://www.netapp.com/media/7334-tr4613.pdf',
                 'title': 'TR-4613: NVMe/FC SAN Host Configuration',
                 'category': 'reference_architecture',
                 'alignment': 'NVMe/FC host setup for Linux, Windows, ESXi — multipath, queues, tuning',
                 'condition': 'nvme'},
                {'url': 'https://www.netapp.com/media/17068-tr4733.pdf',
                 'title': 'TR-4733: SnapMirror Business Continuity',
                 'category': 'reference_architecture',
                 'alignment': 'SM-BC/Active Sync zero-RPO design, Mediator deployment, application failover',
                 'condition': 'snapmirror'},
                {'url': 'https://docs.netapp.com/us-en/ontap/san-admin/san-host-reporting-concept.html',
                 'title': 'ONTAP SAN Host Reporting & Alignment Guide',
                 'category': 'reference_architecture',
                 'alignment': 'SAN host configuration verification, LUN alignment, SCSI timeout tuning',
                 'condition': 'fc_san'},
                {'url': 'https://www.netapp.com/media/10680-tr4614.pdf',
                 'title': 'TR-4614: SAP HANA Backup & Recovery with SnapCenter',
                 'category': 'reference_architecture',
                 'alignment': 'SAP HANA SnapCenter backup, HANA Studio integration, file-based and snapshot-based backup',
                 'condition': None},
                {'url': 'https://www.netapp.com/media/17009-tr4668.pdf',
                 'title': 'TR-4668: Oracle Database Deployment on ONTAP',
                 'category': 'reference_architecture',
                 'alignment': 'Oracle NVA: dNFS, ASM, RAC, RMAN, SnapCenter — validated architecture',
                 'condition': None},
                {'url': 'https://www.netapp.com/media/8585-tr4590.pdf',
                 'title': 'TR-4590: Microsoft SQL Server on ONTAP',
                 'category': 'reference_architecture',
                 'alignment': 'SQL Server NVA: iSCSI/SMB, Always On AG, SnapCenter, tempdb tuning',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/ontap-apps-dbs/sap-hana/sap-hana-overview.html',
                 'title': 'SAP HANA on ONTAP Best Practices (NVA)',
                 'category': 'reference_architecture',
                 'alignment': 'SAP HANA TDI certified, NFS/FC, data tiering, backup with SnapCenter',
                 'condition': None},

                # AI/ML/DL Reference Architectures
                {'url': 'https://www.netapp.com/artificial-intelligence/',
                 'title': 'NetApp AI Solutions — NVIDIA DGX + ONTAP',
                 'category': 'reference_architecture',
                 'alignment': 'NVIDIA DGX SuperPOD + AFF A900/A90/A1K, BeeGFS on E-Series, AI/ML data pipelines',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/netapp-solutions/ai/index.html',
                 'title': 'NetApp AI Solutions Documentation',
                 'category': 'reference_architecture',
                 'alignment': 'NVA for AI/ML: NVIDIA DGX, MLOps, data lakehouse, Domino Data Lab',
                 'condition': None},

                # Industry-Specific Validated Designs
                {'url': 'https://www.netapp.com/solutions/healthcare/',
                 'title': 'NetApp Healthcare Solutions (Epic, Cerner, Imaging)',
                 'category': 'reference_architecture',
                 'alignment': 'Healthcare NVA: Epic EHR, medical imaging (DICOM), HIPAA compliance, FlexPod for Healthcare',
                 'condition': None},
                {'url': 'https://www.netapp.com/solutions/financial-services/',
                 'title': 'NetApp Financial Services Solutions',
                 'category': 'reference_architecture',
                 'alignment': 'Low-latency trading, regulatory compliance (SEC 17a-4), SnapLock WORM',
                 'condition': None},

                # Automation & Infrastructure-as-Code
                {'url': 'https://docs.netapp.com/us-en/ontap-automation/migrate/mapping.html',
                 'title': 'ONTAP Automation Toolkit — Ansible, Terraform, PowerShell',
                 'category': 'reference_architecture',
                 'alignment': 'NetApp-certified Ansible modules (na_ontap_*), Terraform provider, PowerShell Toolkit 9.x',
                 'condition': None},
                {'url': 'https://galaxy.ansible.com/netapp/ontap',
                 'title': 'NetApp ONTAP Ansible Collection (Ansible Galaxy)',
                 'category': 'reference_architecture',
                 'alignment': 'Certified Ansible modules for ONTAP provisioning, SVM, LIF, volume, snapshot automation',
                 'condition': None},
                {'url': 'https://registry.terraform.io/providers/NetApp/netapp-ontap/latest/docs',
                 'title': 'NetApp ONTAP Terraform Provider',
                 'category': 'reference_architecture',
                 'alignment': 'Infrastructure-as-code: declarative ONTAP resource management via Terraform',
                 'condition': None},

                # BlueXP Services (SaaS management layer)
                {'url': 'https://docs.netapp.com/us-en/bluexp-ransomware-protection/index.html',
                 'title': 'BlueXP Ransomware Protection',
                 'category': 'reference_architecture',
                 'alignment': 'SaaS-based ransomware dashboard: ARP status, backup readiness, workload risk scoring',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/bluexp-classification/index.html',
                 'title': 'BlueXP Classification (Data Sense)',
                 'category': 'reference_architecture',
                 'alignment': 'AI-driven data discovery, PII/PHI scanning, GDPR/HIPAA compliance automation',
                 'condition': None},
                {'url': 'https://docs.netapp.com/us-en/bluexp-tiering/index.html',
                 'title': 'BlueXP Tiering (FabricPool Management)',
                 'category': 'reference_architecture',
                 'alignment': 'Policy-driven cold data tiering to S3/Azure Blob/GCS, capacity savings dashboard',
                 'condition': 'fabricpool'},
                {'url': 'https://docs.netapp.com/us-en/bluexp-disaster-recovery/index.html',
                 'title': 'BlueXP Disaster Recovery',
                 'category': 'reference_architecture',
                 'alignment': 'VMware DR orchestration via SnapMirror, automated failover/failback runbooks',
                 'condition': 'vmware'},
                {'url': 'https://docs.netapp.com/us-en/bluexp-backup-recovery/index.html',
                 'title': 'BlueXP Backup & Recovery',
                 'category': 'reference_architecture',
                 'alignment': 'Policy-based cloud backup for ONTAP volumes, 3-2-1 rule automation',
                 'condition': None},

                # Keystone STaaS
                {'url': 'https://docs.netapp.com/us-en/keystone/',
                 'title': 'NetApp Keystone STaaS — Subscription Storage',
                 'category': 'reference_architecture',
                 'alignment': 'Subscription-based opex storage: AFF/FAS/ASA/AFX/CVO, usage-based billing, SLA-guaranteed',
                 'condition': None},

                # Nutanix AHV (Early Access)
                {'url': 'https://docs.netapp.com/us-en/ontap/san-admin/index.html',
                 'title': 'Nutanix AHV with ONTAP (Early Access — Q3 2026 GA target)',
                 'category': 'reference_architecture',
                 'alignment': 'Nutanix AHV + AFF all-flash A-series: iSCSI SAN integration (Early Access, GA targeted Q3 2026)',
                 'condition': 'nutanix'},
            ]

            # ── Fetch and persist vendor guideline articles ──
            for source in VENDOR_GUIDELINE_SOURCES:
                doc_url = source['url']
                if doc_url in existing_urls:
                    continue

                # Conditional fetch: only pull if fleet signal is detected (or unconditional)
                condition = source.get('condition')
                if condition and not fleet_signals.get(condition, False):
                    continue

                # Build article entry — lightweight: we store the URL and metadata,
                # not the full page content (same pattern as existing KB articles)
                new_articles.append({
                    'url': doc_url,
                    'title': source['title'],
                    'source': 'vendor-docs' if condition else 'docs.netapp.com',
                    'category': source['category'],
                    'alignment': source.get('alignment', ''),
                    'relevance': f'Fleet integration: {condition}' if condition else 'Core NetApp best practice',
                    'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                    '_vendorGuideline': True,
                    '_fleetRelevant': bool(condition),
                    '_integrationKey': condition or 'core',
                })
                existing_urls.add(doc_url)
                vendor_articles_added += 1

            # ── Vendor page title enrichment (scrape titles for new articles) ──
            # For articles that were just added, attempt to fetch actual page
            # titles from the vendor sites to improve KB display quality.
            vendor_scrape_count = 0
            vendor_scrape_errors = 0
            for article in new_articles:
                if not article.get('_vendorGuideline'):
                    continue
                if vendor_scrape_count >= 40:  # rate limit: max 40 vendor fetches per scan cycle
                    break
                try:
                    text, err = _enrich_fetch(article['url'], timeout=10)
                    vendor_scrape_count += 1
                    if text and not err:
                        # Extract <title> tag
                        title_match = _re.search(r'<title[^>]*>([^<]{5,200})</title>', text, _re.IGNORECASE)
                        if title_match:
                            scraped_title = html.unescape(title_match.group(1)).strip()
                            # Clean up common suffixes
                            for suffix in [' — NetApp', ' | NetApp', ' - NetApp', ' — Cisco', ' | Cisco',
                                           ' - Broadcom', ' | Broadcom', ' - VMware', ' | VMware',
                                           ' - Veeam', ' | Veeam', ' — docs.netapp.com',
                                           ' — Oracle', ' - Oracle', ' | Oracle',
                                           ' | Microsoft Learn', ' - Microsoft Learn',
                                           ' :: NetApp', ' — HYCU', ' | Rubrik']:
                                if scraped_title.endswith(suffix):
                                    scraped_title = scraped_title[:-len(suffix)].strip()
                            if len(scraped_title) > 10:
                                article['_scrapedTitle'] = scraped_title

                        # Extract key configuration directives/version numbers
                        # Look for version patterns, CLI commands, requirements
                        config_hints = []
                        ver_matches = _re.findall(
                            r'(?:version|requires?|minimum|recommended|supported)[:\s]+([0-9]+\.[0-9]+(?:\.[0-9]+)?(?:P[0-9]+)?)',
                            text, _re.IGNORECASE
                        )
                        if ver_matches:
                            config_hints.extend([f'Version: {v}' for v in set(ver_matches[:5])])

                        cmd_matches = _re.findall(
                            r'(?:run|execute|configure|command)[:\s]*[`"]([a-z][a-z0-9 \-_]{10,80})[`"]',
                            text, _re.IGNORECASE
                        )
                        if cmd_matches:
                            config_hints.extend([f'CLI: {c.strip()}' for c in cmd_matches[:3]])

                        if config_hints:
                            article['_configHints'] = config_hints[:5]

                    else:
                        vendor_scrape_errors += 1
                    time.sleep(1.5)  # polite rate limit for vendor sites
                except Exception:
                    vendor_scrape_errors += 1

            # ── Gap Analysis: detect uncovered integrations ──
            # Identify integrations that are likely in use but have no
            # corresponding vendor documentation or NetApp best practice guide.
            gap_signals = []
            # Common backup vendors not explicitly detected but likely present
            backup_signals = ['veeam', 'commvault', 'rubrik', 'cohesity', 'hycu', 'veritas']
            if fleet_signals.get('snapmirror') and not any(fleet_signals.get(b) for b in backup_signals):
                gap_signals.append({
                    'type': 'backup_gap',
                    'message': 'SnapMirror active but no 3rd party backup vendor detected — verify backup strategy covers application-consistent protection',
                    'recommendation': 'Consider SnapCenter for application-consistent snapshots, or integrate Veeam/Commvault/Rubrik for comprehensive backup'
                })

            if fleet_signals.get('smb_cifs') and not fleet_signals.get('hyperv'):
                gap_signals.append({
                    'type': 'smb_gap',
                    'message': 'SMB/CIFS protocol in use — verify Windows host configuration aligns with ONTAP SMB best practices',
                    'recommendation': 'Review ODX offload settings, SMB 3.0 encryption, and Kerberos AES compliance'
                })

            if fleet_signals.get('fc_san') and not fleet_signals.get('cisco_san') and not fleet_signals.get('brocade_fc'):
                gap_signals.append({
                    'type': 'fc_switch_gap',
                    'message': 'FC SAN protocol detected but no switch vendor identified — verify switch firmware alignment with NetApp IMT',
                    'recommendation': 'Cross-reference switch firmware against REFERENCE_LIBRARY_FIRMWARE_BASELINES'
                })

            if fleet_signals.get('nfs') and not fleet_signals.get('vmware') and not fleet_signals.get('kvm_linux'):
                gap_signals.append({
                    'type': 'nfs_host_gap',
                    'message': 'NFS protocol active but host platform not detected — verify NFS mount options and host utility versions',
                    'recommendation': 'Install NetApp Host Utilities, configure recommended mount options (rsize/wsize=1048576, hard,nointr)'
                })

            if not fleet_signals.get('arp') and any(fleet_signals.get(p) for p in ['nfs', 'smb_cifs']):
                gap_signals.append({
                    'type': 'security_gap',
                    'message': 'NAS protocols active but ARP (Anti-Ransomware Protection) not detected — security gap',
                    'recommendation': 'Enable ARP on NAS volumes (9.10.1+ FlexVol, 9.13.1+ FlexGroup, 9.16.1+ ARP/AI)'
                })

            # ── Integration version alignment gaps ──
            # Check if fleet ONTAP versions meet minimum requirements for detected integrations
            integration_version_reqs = {
                'vmware':     {'tool': 'ONTAP Tools for VMware (OTV)', 'minOntap': '9.12', 'recommended': '10.3'},
                'kubernetes': {'tool': 'Astra Trident', 'minOntap': '9.8', 'recommended': '26.06'},
                'snapcenter': {'tool': 'SnapCenter', 'minOntap': '9.12', 'recommended': '6.2.2'},
                'veeam':      {'tool': 'Veeam VBR + NetApp Plugin', 'minOntap': '9.8', 'recommended': '12.3'},
                'commvault':  {'tool': 'Commvault IntelliSnap', 'minOntap': '9.10', 'recommended': '2024'},
                'oracle_db':  {'tool': 'SnapCenter for Oracle', 'minOntap': '9.12', 'recommended': '6.2'},
                'mssql':      {'tool': 'SnapCenter for SQL Server', 'minOntap': '9.12', 'recommended': '6.2'},
                'sap_hana':   {'tool': 'SnapCenter for SAP HANA', 'minOntap': '9.12', 'recommended': '6.2'},
                'cisco_san':  {'tool': 'Cisco NX-OS (cluster/SAN switch)', 'minOntap': '9.8', 'recommended': 'NX-OS 10.4.2'},
                'brocade_fc': {'tool': 'Brocade Fabric OS (FC switch)', 'minOntap': '9.8', 'recommended': 'FOS 9.2.1'},
                'rubrik':     {'tool': 'Rubrik NAS Direct Archive', 'minOntap': '9.5', 'recommended': 'latest'},
                'cohesity':   {'tool': 'Cohesity DataProtect', 'minOntap': '9.5', 'recommended': 'latest'},
                'hycu':       {'tool': 'HYCU for ONTAP', 'minOntap': '9.8', 'recommended': 'latest'},
            }

            for signal_key, req in integration_version_reqs.items():
                if not fleet_signals.get(signal_key):
                    continue
                req_major = float(req['minOntap'])
                fleet_below = False
                below_system = ''
                below_ver = ''
                for sys_item in fleet_systems:
                    os_ver = sys_item.get('osVersion', '')
                    if not os_ver:
                        continue
                    ver_match = _re.match(r'(\d+\.\d+)', os_ver)
                    if not ver_match:
                        continue
                    ver_num = float(ver_match.group(1))
                    if ver_num < req_major:
                        fleet_below = True
                        below_system = sys_item.get('hostname') or sys_item.get('serialNumber') or 'unknown'
                        below_ver = os_ver
                        break
                if fleet_below:
                    gap_signals.append({
                        'type': f'imt_version_gap_{signal_key}',
                        'message': f'{req["tool"]} v{req["recommended"]} requires minimum ONTAP {req["minOntap"]} — system {below_system} is running ONTAP {below_ver}',
                        'recommendation': f'Upgrade ONTAP to {req["minOntap"]}+ or verify compatibility of an older {req["tool"]} version in the NetApp IMT (imt.netapp.com)',
                    })

            if gap_signals:
                for gap in gap_signals:
                    new_articles.append({
                        'url': 'https://imt.netapp.com/matrix/',   # the real Interoperability Matrix Tool (a page of this name under docs.netapp.com does not exist)
                        'title': f'⚠ Gap Detected: {gap["message"][:80]}',
                        'source': 'gap-analysis',
                        'category': 'gap_analysis',
                        'alignment': gap['recommendation'],
                        'relevance': 'Fleet gap analysis',
                        'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                        '_vendorGuideline': True,
                        '_gapAnalysis': True,
                        '_fleetRelevant': True,
                        '_integrationKey': gap['type'],
                    })

            # ── Version-specific NetApp feature mapping ──
            # Map detected ONTAP versions to key features, enhancements, and
            # configuration changes introduced in each release.
            ontap_feature_map = {
                '9.19': [
                    ('SnapMirror active sync transparent failover for AIX', 'data_protection', 'Requires ONTAP Mediator 1.12: mediator show'),
                    ('Tamperproof snapshot locking for SnapMirror Synchronous', 'data_protection', 'Enable: snapmirror modify -destination-path <path> -is-lock-enabled true'),
                    ('ASA r2 direct-attach FC (switchless)', 'configuration', 'No FC switch required for 2-node ASA r2 HA pairs — verify cabling with Hardware Universe'),
                    ('ARP/AI within SnapMirror active sync relationships', 'security', 'Verify ARP/AI status on both source and destination: security anti-ransomware volume show'),
                    ('AFX global deduplication across SAZ', 'configuration', 'Enabled by default on AFX — verify: storage aggregate show -fields dedupe-enabled'),
                    ('S3 idle connection timeout reduced 20min to 5min', 'configuration', 'Update S3 client timeout settings if applications rely on long-lived idle connections'),
                ],
                '9.18': [
                    ('SnapMirror cloud for MetroCluster FlexGroup volumes', 'data_protection', 'Enable: snapmirror create -type XDP -source-path <svm:vol> -destination-path <cloud-target>'),
                    ('100Gbps ISL minimum for high-speed MC-IP platforms', 'configuration', 'Verify ISL bandwidth: metrocluster interconnect show — must be 100Gbps for A70/A90/A1K'),
                    ('AFX ATM performance-aware balancing', 'configuration', 'ATM now balances by node load, not just volume count — monitor: storage aggregate show -fields atm-status'),
                    ('FlexCache/SnapMirror interop between AFX and Unified ONTAP', 'configuration', 'Unified ONTAP side must be 9.16.1+ for FlexCache/SnapMirror with AFX nodes'),
                    ('Controller replace combos for MC-IP (A70→A90, FAS70→FAS90)', 'operations', 'Use: system controller replace start — NDU controller upgrade in MetroCluster IP'),
                ],
                '9.17': [
                    ('AFX platform GA — minimum ONTAP for AFX 1K and AFX 2K', 'configuration', 'AFX requires 9.17.1+, REST-only API (no ZAPI), NX224 shelves with NSM140 only'),
                    ('Zero Copy Volume Move (ZCVM) for AFX', 'operations', 'Metadata-only volume relocation — triggered on failover/node events: volume move show'),
                    ('JIT privilege elevation for RBAC', 'security', 'Just-in-time admin access: security login role create -role <name> -cmddirname <cmd> -access all -query -jit-elevation true'),
                    ('MetroCluster IP E2E encryption extended to full lineup', 'security', 'Enable: metrocluster modify -is-encryption-enabled true — covers A20/A30/C30/A50/C60/A70/A90/A1K/C80, FAS50/70/90'),
                ],
                '9.16': [
                    ('ARP/AI zero-learning ML ransomware detection', 'security', 'Enable on all NAS volumes: security anti-ransomware volume enable -vserver <svm> -volume <vol> -state active'),
                    ('TLS 1.3 for S3, SnapMirror, FabricPool', 'security', 'SSLv3/TLS 1.0/1.1 disabled — verify client compatibility: security ssl show'),
                    ('NVMe/TCP UNMAP/TRIM default enabled', 'configuration', 'Verify host HBA UNMAP/TRIM support before upgrading SAN hosts: lun show -fields space-allocation'),
                    ('MAV expanded to Consistency Groups, VScan, ARP, LUN delete, NVMe', 'security', 'Review MAV rule coverage: security multi-admin-verify rule show'),
                    ('IPsec hardware offload', 'security', 'Enable: security ipsec config modify -is-enabled true — hardware offload automatic on supported platforms'),
                    ('WebAuthn MFA for System Manager', 'security', 'Register FIDO2 keys: security webauthn credentials create -username <admin>'),
                    ('OAuth 2.0 Entra ID integration', 'security', 'Configure: security oauth2 client create -name <name> -issuer-uri <entra-endpoint>'),
                ],
                '9.15': [
                    ('SnapMirror active sync symmetric active/active for all-SAN', 'data_protection', 'Requires ASA or AFF SAN-only volumes — transparent failover <15s: snapmirror show -fields active-sync-status'),
                    ('NFS over TLS GA', 'security', 'Enable: vserver nfs tls interface enable -vserver <svm> -lif <lif> -certificate-name <cert>'),
                    ('MetroCluster E2E backend encryption', 'security', 'Validate switch firmware compatibility before enabling: metrocluster check run'),
                    ('3-node ROBO cluster support', 'configuration', 'Reduced node count for remote office/branch office — cluster show'),
                    ('ARP FlexGroup support', 'security', 'Extend ARP to FlexGroup: security anti-ransomware volume enable (all nodes must be 9.13.1+)'),
                ],
                '9.14': [
                    ('NVMe/TCP GA for SAN workloads', 'configuration', 'Requires NVMe-oF host driver — configure: vserver nvme subsystem create'),
                    ('CLI support for consistency groups', 'data_protection', 'Create: consistency-group create -vserver <svm> -consistency-group <name> -volume <vol1,vol2>'),
                    ('FPolicy persistent stores', 'security', 'Enable persistent store: vserver fpolicy persistent-store create -vserver <svm> -persistent-store <name> -volume <vol>'),
                    ('TSSE physical-used semantics changed', 'configuration', 'Capacity dashboards may show different values — not a data issue. Recalibrate alert thresholds.'),
                    ('Cisco Duo 2FA for SSH', 'security', 'Enable MFA: security login create -user-or-group-name <admin> -authentication-method duosecurity'),
                ],
                '9.13': [
                    ('ARP for FlexGroup volumes', 'security', 'Enable: security anti-ransomware volume enable — all cluster nodes must be 9.13.1+'),
                    ('AES Kerberos encryption DEFAULT-ON for new CIFS SVMs', 'security', 'Critical for KB5073381/CVE-2026-20833: vserver cifs security show -fields kerberos-encryption-types'),
                    ('FPolicy v2 persistent store mode', 'security', 'Buffers FPolicy events locally — prevents event loss: vserver fpolicy show -fields is-persistent-store-enabled'),
                    ('S3 object versioning', 'configuration', 'Required for Veeam immutable backup: vserver object-store-server bucket modify -bucket <name> -versioning-state enabled'),
                    ('NVMe/FC 4-node cluster support', 'configuration', 'Expanded from 2-node: vserver nvme show'),
                ],
                '9.12': [
                    ('TSSE default-on for AFF C-Series', 'configuration', 'Changes efficiency ratio reporting — verify capacity dashboards: storage aggregate show -fields efficiency-data-reduction'),
                    ('Tamper-proof audit logging default-on', 'security', 'Immutable audit log — vserver audit show -fields log-format,guaranteed-purge'),
                    ('REST API parity with ZAPI', 'automation', 'Begin migration from ZAPI to REST API: curl -X GET https://<cluster>/api/cluster'),
                    ('NVMe/FC in MetroCluster IP', 'configuration', 'Enable NVMe/FC on MC-IP: vserver nvme create -vserver <svm>'),
                ],
                '9.11': [
                    ('Multi-Admin Verification (MAV) introduced', 'security', 'Enable: security multi-admin-verify modify -approval-groups <group> -enabled true'),
                    ('Consistency groups GA in System Manager', 'data_protection', 'System Manager: Storage > Consistency Groups — create, snapshot, replicate'),
                    ('SnapMirror active sync expanded platform support', 'data_protection', 'Requires ONTAP Mediator: snapmirror mediator show'),
                ],
                '9.10': [
                    ('ARP for FlexVol NAS (30-day learning)', 'security', 'Enable per volume: security anti-ransomware volume enable -vserver <svm> -volume <vol>'),
                    ('Firewall policies DEPRECATED to LIF service policies', 'configuration', 'BREAKING: migrate before upgrade — network interface service-policy show'),
                    ('NVMe/TCP introduced', 'configuration', 'New SAN protocol: vserver nvme subsystem show'),
                    ('SnapLock+non-SnapLock coexistence on same aggregate', 'configuration', 'Mixed SnapLock: storage aggregate show -fields snaplock-type'),
                ],
                '9.9': [
                    ('SnapMirror active sync (SM-BC) GA', 'data_protection', 'Configure: snapmirror create -source-path <src> -destination-path <dst> -type automatedfailover'),
                    ('MetroCluster IP 8-node support', 'configuration', 'Expanded from 4-node: metrocluster show -fields cluster-type,node-count'),
                    ('L3 IP-routed MetroCluster backend', 'configuration', 'IP routing for MC backend: metrocluster configuration-settings network show'),
                ],
                '9.8': [
                    ('ONTAP REST API parity begins (ZAPI deprecated)', 'automation', 'Migrate scripts from ZAPI to REST: https://<cluster>/api — ZAPI removed entirely from AFX'),
                    ('SnapDiff v3 for backup integrations', 'data_protection', 'Veeam/Rubrik CFT: volume snapshot diff start -vserver <svm> -volume <vol>'),
                ],
                '9.7': [
                    ('FabricPool for all platforms', 'configuration', 'Enable cold data tiering: storage aggregate object-store config create -object-store-name <name>'),
                    ('WAFL metadata format upgrade', 'operations', 'Ensure aggregates have >15% free capacity: storage aggregate show -fields percent-used'),
                    ('TLS 1.0/1.1 disabled for management APIs', 'security', 'Verify client TLS version support: security ssl show -fields minimum-protocol'),
                ],
            }

            # ── StorageGRID version-specific feature mapping ──
            storagegrid_feature_map = {
                '12.1': [
                    ('12 TB/s aggregate throughput (400% vs 12.0)', 'performance', 'Validate network bandwidth for upgraded throughput: grid topology show'),
                    ('Global Federated Namespace up to 10EB', 'configuration', 'Cross-grid bucket federation — configure via Grid Manager: CONFIGURATION > Cross-grid federation'),
                    ('Batch operations on billions of objects', 'operations', 'S3 batch ops for lifecycle, tagging, copy — configure via Grid Manager'),
                    ('Multi-Admin Verification for StorageGRID', 'security', 'Requires approval for destructive admin operations: Grid Manager > CONFIGURATION > Access control'),
                    ('AI-agent change tracking on buckets', 'automation', 'Bucket-level change feed for AI/ML data pipelines — enable via bucket settings'),
                ],
                '12.0': [
                    ('StorageGRID 12.0 GA architecture refresh', 'operations', 'Major version upgrade — backup Grid Manager configuration before upgrading'),
                    ('Enhanced ILM rule engine', 'configuration', 'Information Lifecycle Management v2 rules — review existing policies for compatibility'),
                ],
                '11.9': [
                    ('S3 Select support for Parquet', 'configuration', 'Query objects server-side without full download — configure via bucket policy'),
                    ('Improved erasure coding profiles', 'data_protection', 'New EC 6+3 profile for improved storage efficiency with fault tolerance'),
                ],
            }

            # ── SANtricity version-specific feature mapping ──
            santricity_feature_map = {
                '12.0': [
                    ('SANtricity 12.0 GA for EF50/EF80 NVMe arrays', 'operations', 'Required for new-gen NVMe: 110+ GB/s read, 1.5PB capacity, AI/ML scratch workloads'),
                    ('NVMe-oF support expanded (NVMe/TCP, NVMe/FC, NVMe/RoCE)', 'configuration', 'Configure host-side NVMe-oF initiators: eseries cli host-port identify'),
                ],
                '11.90': [
                    ('Enhanced volume snapshots for E-Series', 'data_protection', 'Point-in-time copies: SANtricity System Manager > Storage > Snapshots'),
                    ('Improved SSD wear-leveling algorithms', 'operations', 'Monitor drive wear: SANtricity System Manager > Hardware > Drives > SSD statistics'),
                ],
                '11.80': [
                    ('E-Series REST API GA', 'automation', 'Migrate from Symbol/SMcli to REST: https://<controller>/devmgr/v2'),
                    ('Dynamic Disk Pool rebalancing', 'operations', 'Automatic capacity optimization across pool: Storage > Pools > Rebalance'),
                ],
            }

            # ── SnapCenter version-specific feature mapping ──
            snapcenter_feature_map = {
                '6.2': [
                    ('SnapCenter 6.2 with ONTAP 9.16.1+ validation', 'operations', 'Verify SnapCenter-ONTAP compatibility: Get-SmStorageConnection | Select Version'),
                    ('Enhanced Oracle RAC backup coordination', 'data_protection', 'Multi-node RAC snapshot orchestration: New-SmBackup -Resources <rac-db>'),
                    ('SQL Server Always On AG log backup improvements', 'data_protection', 'Cross-replica log coordination: New-SmBackup -Resources <ag-name> -BackupType Log'),
                ],
                '6.0': [
                    ('Linux Server support (RHEL/Oracle Linux/SLES)', 'operations', 'Install SnapCenter Server on Linux: ./InstallSnapCenter -AcceptEULA'),
                    ('Plug-in for VMware vSphere 6.x with NVMe/TCP VMFS', 'configuration', 'Deploy SnapCenter Plug-in for VMware: register-vsc -vcenter <vcenter-ip>'),
                ],
                '5.0': [
                    ('SnapCenter 5.0 — cloud-native plugin architecture', 'operations', 'Modernized plug-in framework: Get-SmHost | Select PluginVersion'),
                ],
            }

            # ── Trident version-specific feature mapping ──
            trident_feature_map = {
                '26.06': [
                    ('Trident 26.06 GA with Kubernetes 1.36 support', 'configuration', 'Upgrade: tridentctl upgrade --to 26.06 — verify: tridentctl version'),
                    ('AFX FlexGroup driver support (ontap-nas-flexgroup on AFX)', 'configuration', 'Configure AFX backend: tridentctl create backend -f afx-flexgroup-backend.json'),
                    ('GCNV NAS+SAN AutoGrow GA', 'configuration', 'Enable auto-expand for GCNV PVCs: storageClass.parameters.autoGrow=true'),
                    ('Read-only root filesystems support', 'security', 'Pod security: securityContext.readOnlyRootFilesystem: true — Trident handles mount setup'),
                ],
                '26.02': [
                    ('CVE-2026-24051 fix (PATH hijacking in OpenTelemetry-Go)', 'security', 'CRITICAL: upgrade from any version below 26.02 — tridentctl upgrade'),
                    ('Concurrency GA for Economy/SolidFire backends', 'performance', 'Parallel provisioning: tridentctl get backends -o json | grep concurrency'),
                ],
                '25.10': [
                    ('Trident Operator improvements', 'operations', 'Helm chart v25.10: helm upgrade trident netapp-trident/trident-operator'),
                ],
            }

            for major_ver in sorted(fleet_major_versions):
                features = ontap_feature_map.get(major_ver, [])
                for feat_name, feat_cat, feat_guidance in features:
                    feat_url = f'https://docs.netapp.com/us-en/ontap/release-notes/ontap-{major_ver}-features'
                    _fp_text, _fp_err = _enrich_fetch(feat_url, timeout=15) if feat_url not in existing_urls else (None, 'known')
                    if feat_url not in existing_urls and not _fp_err:   # the page exists (the address was guessed from the version number)
                        new_articles.append({
                            'url': feat_url,
                            'title': f'ONTAP {major_ver}: {feat_name}',
                            'source': 'version-features',
                            'category': feat_cat,
                            'alignment': feat_guidance,
                            'relevance': f'ONTAP {major_ver} deployed in fleet',
                            'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                            '_vendorGuideline': True,
                            '_versionFeature': True,
                            '_fleetRelevant': True,
                            '_integrationKey': f'ontap-{major_ver}',
                        })
                        existing_urls.add(feat_url)
                        vendor_articles_added += 1

            # ── Multi-platform version feature enrichment ──
            # StorageGRID, SANtricity, SnapCenter, and Trident version features
            platform_feature_maps = [
                (storagegrid_feature_map, 'storagegrid', fleet_signals.get('storagegrid', False),
                 'https://docs.netapp.com/us-en/storagegrid/release-notes/',
                 'StorageGRID'),
                (santricity_feature_map, 'eseries', fleet_signals.get('eseries', False),
                 'https://docs.netapp.com/us-en/e-series/getting-started/',
                 'SANtricity'),
                (snapcenter_feature_map, 'snapcenter', fleet_signals.get('snapcenter', False),
                 'https://docs.netapp.com/us-en/snapcenter/release-notes/',
                 'SnapCenter'),
                (trident_feature_map, 'kubernetes', fleet_signals.get('kubernetes', False),
                 'https://docs.netapp.com/us-en/trident/trident-rn.html',
                 'Trident'),
            ]

            for feat_map, signal_key, is_detected, base_url, product_name in platform_feature_maps:
                if not is_detected:
                    continue
                for ver, features in feat_map.items():
                    for feat_name, feat_cat, feat_guidance in features:
                        feat_url = f'{base_url}#{product_name.lower()}-{ver}-features'
                        if feat_url not in existing_urls:
                            new_articles.append({
                                'url': feat_url,
                                'title': f'{product_name} {ver}: {feat_name}',
                                'source': 'version-features',
                                'category': feat_cat,
                                'alignment': feat_guidance,
                                'relevance': f'{product_name} detected in fleet',
                                'discoveredAt': datetime.now(timezone.utc).isoformat()[:10],
                                '_vendorGuideline': True,
                                '_versionFeature': True,
                                '_fleetRelevant': True,
                                '_integrationKey': f'{signal_key}-{ver}',
                            })
                            existing_urls.add(feat_url)
                            vendor_articles_added += 1

            print(f'  [ENRICH]   Vendor guidelines: +{vendor_articles_added} articles '
                  f'(scraped {vendor_scrape_count}, errors {vendor_scrape_errors})', flush=True)
            if gap_signals:
                print(f'  [ENRICH]   Gap analysis: {len(gap_signals)} coverage gaps detected', flush=True)

        else:
            print('  [ENRICH]   Fleet-aware docs: skipped (no cached fleet data)', flush=True)


        # Persist
        if new_articles:
            all_articles = kb_data.get('articles', []) + new_articles
            kb_out = {
                'version': 1,
                'lastUpdated': datetime.now(timezone.utc).isoformat()[:10],
                'articleCount': len(all_articles),
                'articles': all_articles,
            }
            KNOWLEDGE_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = KNOWLEDGE_PATH.with_suffix('.tmp')
            tmp_path.write_text(json.dumps(kb_out, indent=2, ensure_ascii=False), encoding='utf-8')
            tmp_path.replace(KNOWLEDGE_PATH)
            print(f'  [ENRICH]   Knowledge base: +{len(new_articles)} new articles ({len(all_articles)} total)', flush=True)

        return {'new': len(new_articles), 'total': len(kb_data.get('articles', [])) + len(new_articles)}

    # ── Scanner 7: Reference Library Auto-Update (EOA, IMT, Firmware) ──
    def _scan_reference_library(self):
        """Automated reference data refresh: firmware baselines, EOA database,
        IMT interop matrix, and integration version discovery.
        Uses fuzzy-matching against GitHub, PyPI, vendor docs, and endoflife.date."""
        print('  [ENRICH] [7/7] Scanning reference library (firmware + EOA + IMT)...', flush=True)
        _data_dir = os.path.join(os.path.dirname(__file__), 'data')
        changes = {}
        # ── 7a. Firmware baselines harvester ──
        try:
            import sys as _sys7
            _tools_dir = os.path.join(os.path.dirname(__file__), 'tools')
            if _tools_dir not in _sys7.path:
                _sys7.path.insert(0, _tools_dir)
            from firmware_harvester import scheduled_harvest as _fw_harvest
            fw_changes = _fw_harvest(_data_dir)
            if fw_changes:
                changes['firmware_baselines'] = fw_changes
                print(f'  [ENRICH]   Firmware baselines: {len(fw_changes)} updates', flush=True)
                for k, v in fw_changes.items():
                    print(f'    {k}: {v.get("old","")} -> {v.get("new","")}', flush=True)
            else:
                print('  [ENRICH]   Firmware baselines: up to date', flush=True)
        except Exception as _fw_err:
            print(f'  [ENRICH]   Firmware baselines harvest failed: {_fw_err}', flush=True)

        # ── 7b. Reference library harvester (EOA, IMT, advisories) ──
        try:
            from reference_harvester import scheduled_reference_harvest as _ref_harvest
            # Pass GitHub PAT from config if available
            _gh_token = ""
            try:
                _cfg_for_gh = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                _gh_token = _cfg_for_gh.get("githubToken", "") or ""
            except Exception:
                pass
            ref_changes = _ref_harvest(_data_dir, github_token=_gh_token)
            if ref_changes:
                changes['reference_library'] = ref_changes
                _ref_summary = []
                if ref_changes.get('eoa'):
                    _ref_summary.append(f"EOA: {len(ref_changes['eoa'])} changes")
                if ref_changes.get('imt'):
                    _ref_summary.append(f"IMT: {len(ref_changes['imt'])} updates")
                if ref_changes.get('advisories'):
                    _ref_summary.append(f"Advisories: {len(ref_changes['advisories'])} new")
                if ref_changes.get('docs_discovered'):
                    _ref_summary.append(f"Docs: {ref_changes['docs_discovered']} discovered")
                print(f'  [ENRICH]   Reference library: {", ".join(_ref_summary) if _ref_summary else "up to date"}', flush=True)
            else:
                print('  [ENRICH]   Reference library: up to date', flush=True)
        except Exception as _ref_err:
            print(f'  [ENRICH]   Reference library harvest failed: {_ref_err}', flush=True)

        # ── 7c. ONTAP release highlights, read straight from docs.netapp.com "What's new" pages (no AI, no hand-kept table) ──
        try:
            import sys as _sys7c
            _tools7c = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools')
            if _tools7c not in _sys7c.path:
                _sys7c.path.insert(0, _tools7c)
            import ontap_release_notes as _orn
            try:
                _rels = list((json.loads((SCRIPT_DIR / 'data' / 'version_catalog.json').read_text(encoding='utf-8')) or {}).get('ontap') or [])
            except Exception:
                _rels = []
            _orn_res = _orn.harvest(_data_dir, _rels, lambda u: _enrich_fetch(u, timeout=30), force=bool(getattr(self, '_forced_now', False)))
            if _orn_res.get('added') or _orn_res.get('updated'):
                changes['ontap_release_notes'] = _orn_res
            print(f'  [ENRICH]   ONTAP release notes: {_orn_res}', flush=True)
        except Exception as _orn_err:
            print(f'  [ENRICH]   ONTAP release notes harvest failed: {_orn_err}', flush=True)

        # ── 7d. End-of-availability platform list, read from docs.netapp.com (names only; dates come from Active IQ per system) ──
        try:
            import eoa_list as _eoa
            _eoa_res = _eoa.harvest(_data_dir, lambda u: _enrich_fetch(u, timeout=30))
            if _eoa_res.get('added') or _eoa_res.get('switchesAdded'):
                changes['eoa_list'] = _eoa_res
            print(f'  [ENRICH]   EOA platform list: {_eoa_res}', flush=True)
        except Exception as _eoa_err:
            print(f'  [ENRICH]   EOA platform list harvest failed: {_eoa_err}', flush=True)

        # ── 7e. Newest released versions of NetApp-owned integrations (Host Utilities, SnapCenter), from docs.netapp.com release notes ──
        try:
            import netapp_docs_versions as _ndv
            _ndv_res = _ndv.harvest(_data_dir, lambda u: _enrich_fetch(u, timeout=30))
            if _ndv_res.get('changed'):
                changes['integration_versions'] = _ndv_res['changed']
            print(f'  [ENRICH]   Integration versions: {_ndv_res}', flush=True)
        except Exception as _ndv_err:
            print(f'  [ENRICH]   Integration version harvest failed: {_ndv_err}', flush=True)

        # ── 7f. Reference tables that were kept by hand, derived from the data above (see tools/derived_reference.py) ──
        try:
            import derived_reference as _dr2
            _dr_res = _dr2.build(_data_dir)
            changes['derived_reference'] = _dr_res
            print(f'  [ENRICH]   Derived reference tables: {_dr_res}', flush=True)
        except Exception as _dr_err:
            print(f'  [ENRICH]   Derived reference tables failed: {_dr_err}', flush=True)

        return changes


def _reference_overlay_js():
    """The reference tables AutoTAM keeps current itself, as a script that runs AFTER data/reference_library.js and wins over it.
    A machine with no hand-compiled file (a fresh install) therefore still gets the release list, end-of-availability dates, interoperability
    versions, switch firmware baselines and ONTAP release highlights from AutoTAM's own scanners, and a stale hand-compiled value is
    replaced by the live one. Curated tables AutoTAM cannot derive (platform replacements, upgrade caveats, best practices) stay in the file."""
    d = SCRIPT_DIR / 'data'
    def load(name):
        try:
            return json.loads((d / name).read_text(encoding='utf-8'))
        except Exception:
            return None
    live = {}
    vc = load('version_catalog.json') or {}
    live['versions'] = {k: v for k, v in vc.items() if k in ('ontap', 'storagegrid', 'santricity') and isinstance(v, list) and v}
    eoa = load('eoa_database.json') or {}
    live['eoa'] = {'platforms': eoa.get('platforms') or [], 'dates': eoa.get('dates') or {}, 'switches': eoa.get('switches') or []}
    imt = load('imt_interop.json') or {}
    live['imt'] = {k: v for k, v in imt.items() if not k.startswith('_') and isinstance(v, dict)}
    fw = load('firmware_baselines.json') or {}
    live['fwSwitches'] = {k: v for k, v in (fw.get('switches') or {}).items() if not str(k).startswith('_') and isinstance(v, dict)}
    _fwl = str(((fw.get('ontap') or {}).get('latestGA')) or '')   # a release the docs scraper has not listed yet but the currency scan verified (tools/currency_scan.py)
    if re.match(r'^9\.\d+\.\d+$', _fwl) and _fwl not in (live['versions'].get('ontap') or []):
        live['versions']['ontap'] = list(live['versions'].get('ontap') or []) + [_fwl]
    notes = load('ontap_release_notes.json') or {}
    live['highlights'] = {k: v.get('summary') for k, v in (notes.get('releases') or {}).items() if isinstance(v, dict) and v.get('summary')}
    live['derived'] = load('derived_reference.json') or {}
    live['eoaNames'] = eoa.get('platforms') or []
    return (";(function(){var R=(window.ARIA_REF=window.ARIA_REF||{});var L=" + json.dumps(live).replace('</', '<\\/') + ";"
            "function vk(v){return String(v).split('.').map(function(p){return parseInt(p)||0;});}"
            "function vc(a,b){var x=vk(a),y=vk(b);for(var i=0;i<Math.max(x.length,y.length);i++){var q=(x[i]||0)-(y[i]||0);if(q)return q;}return 0;}"
            "var S=(R.SOFTWARE_VERSION_DATABASES=R.SOFTWARE_VERSION_DATABASES||{});"
            "Object.keys(L.versions).forEach(function(k){var c=(S[k]=S[k]||[]);L.versions[k].forEach(function(v){if(c.indexOf(v)<0)c.push(v);});c.sort(vc);});"
            "var P=(R.REFERENCE_LIBRARY_EOA_PLATFORMS=R.REFERENCE_LIBRARY_EOA_PLATFORMS||[]);L.eoa.platforms.forEach(function(p){if(P.indexOf(p)<0)P.push(p);});"
            "var D=(R.REFERENCE_LIBRARY_EOA_DATES=R.REFERENCE_LIBRARY_EOA_DATES||{});Object.keys(L.eoa.dates).forEach(function(k){D[k]=Object.assign({},D[k],L.eoa.dates[k]);});"
            "var W=(R.REFERENCE_LIBRARY_EOA_SWITCHES=R.REFERENCE_LIBRARY_EOA_SWITCHES||[]);L.eoa.switches.forEach(function(s){var i=W.findIndex(function(x){return x.model===s.model;});if(i<0)W.push(s);else W[i]=Object.assign({},W[i],s);});"
            "var M=(R.IMT_INTEROP_MATRIX=R.IMT_INTEROP_MATRIX||{});Object.keys(L.imt).forEach(function(k){M[k]=Object.assign({},M[k],L.imt[k]);});"
            "var F=(R.REFERENCE_LIBRARY_FIRMWARE_BASELINES=R.REFERENCE_LIBRARY_FIRMWARE_BASELINES||{});Object.keys(L.fwSwitches).forEach(function(k){F[k]=Object.assign({},F[k],L.fwSwitches[k]);});"
            "var H=(R.REFERENCE_LIBRARY_ONTAP_HIGHLIGHTS=R.REFERENCE_LIBRARY_ONTAP_HIGHLIGHTS||{});Object.keys(L.highlights).forEach(function(k){H[k]=L.highlights[k];});"
            "var X=L.derived||{};"
            # minimum safe release per line: the higher of the derived and the hand-kept value; both reasons are kept
            "var PM=(R.REFERENCE_LIBRARY_PRELEASE_MINIMUMS=R.REFERENCE_LIBRARY_PRELEASE_MINIMUMS||{});Object.keys(X.prereleaseMinimums||{}).forEach(function(k){var d=X.prereleaseMinimums[k],c=PM[k];if(!c){PM[k]=d;return;}var hi=vc(String(d.minSafe).replace(/[Pp]/,'.'),String(c.minSafe).replace(/[Pp]/,'.'))>=0?d.minSafe:c.minSafe;PM[k]={minSafe:hi,reason:d.reason+(c.minSafe!==d.minSafe?' Hand-kept note for this line ('+c.minSafe+'): '+c.reason:''),derived:true};});"
            # upgrade caveats: the hand-kept ones first, then the release-note entries not already there
            "var UC=(R.REFERENCE_LIBRARY_UPGRADE_CAVEATS=R.REFERENCE_LIBRARY_UPGRADE_CAVEATS||{});Object.keys(X.upgradeCaveats||{}).forEach(function(k){var cur=(UC[k]=UC[k]||[]);X.upgradeCaveats[k].forEach(function(l){if(cur.indexOf(l)<0)cur.push(l);});});"
            # MetroCluster feature versions
            "var MC=(R.REFERENCE_LIBRARY_MC_REQUIREMENTS=R.REFERENCE_LIBRARY_MC_REQUIREMENTS||{});MC.featureVersions=MC.featureVersions||{};Object.keys(X.mcFeatureVersions||{}).forEach(function(k){if(!(k in MC.featureVersions))MC.featureVersions[k]=X.mcFeatureVersions[k];});"
            # current platforms: derived + hand-kept, minus anything on the end-of-availability list
            "var CP=(R.REFERENCE_LIBRARY_CURRENT_PLATFORMS=R.REFERENCE_LIBRARY_CURRENT_PLATFORMS||{});var EO=(L.eoaNames||[]).map(function(n){return String(n).toUpperCase().replace('AFF ','').replace(/-/g,' ').trim();});"
            "Object.keys(X.currentPlatforms||{}).forEach(function(g){var u=(CP[g]||[]).slice();X.currentPlatforms[g].forEach(function(m){if(u.indexOf(m)<0)u.push(m);});CP[g]=u;});"
            "Object.keys(CP).forEach(function(g){CP[g]=CP[g].filter(function(m){var t=String(m).toUpperCase().replace('AFF ','').replace(/-/g,' ').trim();return EO.indexOf(t)<0&&EO.indexOf(t.replace('ASA ',''))<0;});});"
            # Trident: the note named a version that was current weeks ago
            "var IN=R.REFERENCE_LIBRARY_INTEGRATION_NOTES;if(IN&&IN.trident&&X.tridentGA){IN.trident.currentGA=X.tridentGA;IN.trident.githubTagged='Newest release read from the Trident release feed: '+X.tridentGA+'.';}"
            "})();")


def _infer_affected_products(adv_id, title):
    """Classify which products an advisory affects from NetApp's own text
    (ideally the structured kb_affected_list joined into a string -- see the
    two call sites -- falling back to the advisory title when that's empty).

    Previously defaulted unmatched advisories to ['ONTAP'], on the theory
    that ONTAP was the "safe" guess. Live-verified this was badly wrong:
    of the 341 bulletins in data/security_bulletins.json, 185 (54%) had
    been silently defaulted to ONTAP -- confirmed via NetApp's own API that
    their real kb_affected_list was things like 'Management Services for
    Element Software and NetApp HCI', 'NetApp Data Classification', 'NetApp
    HCI Baseboard Management Controller (BMC) - H610S', or 'Active IQ
    Unified Manager for Microsoft Windows' -- none of which are ONTAP, none
    of which run on a customer's storage array. That default meant every
    such advisory was misapplied as a CVE against every ONTAP system in
    every fleet, inflating CVE Exposure / Cost of Inaction / risk scores
    fleet-wide with false positives. Also fixed: 'ONTAP tools for VMware
    vSphere' (a vCenter plugin) was matching the bare 'ontap' substring as
    if it were the storage OS itself -- now checked and excluded first.
    New default is 'Unknown' -- which getApplicableSecurityBulletins() in
    app.js does not match against any system type, so an advisory we can't
    confidently classify is excluded from every system's CVE list instead
    of being force-fit onto ONTAP. Under-counting an unclassifiable
    advisory is honest; over-counting it as a false ONTAP finding is not."""
    text_l = (title or '').lower()
    products = []
    if 'ontap tools for vmware' in text_l or 'ontap tools 10' in text_l:
        products.append('ONTAP Tools for VMware vSphere')
    elif 'ontap' in text_l:
        products.append('ONTAP')
    if 'storagegrid' in text_l or 'storage grid' in text_l:
        products.append('StorageGRID')
    if 'snapcenter' in text_l or 'snap center' in text_l:
        products.append('SnapCenter')
    if 'trident' in text_l:
        products.append('Astra Trident')
    if 'active iq' in text_l or 'activeiq' in text_l or 'oncommand unified manager' in text_l:
        products.append('Active IQ Unified Manager')
    if 'sanhost' in text_l or 'san host' in text_l:
        products.append('SAN Host Utilities')
    if 'santricity' in text_l or 'e-series' in text_l or 'eseries' in text_l:
        products.append('SANtricity/E-Series')
    if ('element software' in text_l or 'solidfire' in text_l) and 'netapp hci' in text_l:
        products.append('Element Software / NetApp HCI')
    elif 'element software' in text_l or 'solidfire' in text_l:
        products.append('Element Software')
    if 'netapp hci' in text_l and 'element software' not in text_l:
        products.append('NetApp HCI')
    if 'baseboard management controller' in text_l or re.search(r'\bbmc\b', text_l):
        products.append('Hardware BMC/Firmware')
    if 'data classification' in text_l:
        products.append('NetApp Data Classification')
    if 'sannav' in text_l or 'san navigator' in text_l:
        products.append('Brocade SAN Navigator')
    if 'bluexp' in text_l or 'cloud manager' in text_l:
        products.append('BlueXP / Cloud Manager')
    if 'astra control' in text_l:
        products.append('Astra Control')
    if 'cloud insights' in text_l or 'data infrastructure insights' in text_l:
        products.append('Data Infrastructure Insights')
    if 'harvest' in text_l:
        products.append('NetApp Harvest')
    return products or ['Unknown']  # honest "can't classify" -- excluded from every system, not force-fit onto ONTAP



def _parse_netapp_release_notes(text, version, platform):
    """
    Extract known issues, fixed issues, and what's-new blurbs from
    NetApp docs HTML for a given version/platform.
    Uses section-aware parsing: looks for headings like 'Known Issues',
    'Fixed Issues', "What's New", then reads the <li> items under each.
    Returns dict: {knownIssues, fixedIssues, whatsNew, upgradeMotivation}
    """
    known = []
    fixed = []
    whatsnew = []

    # Pre-strip <script>, <style>, <noscript>, <svg> blocks to prevent
    # raw JavaScript/CSS from leaking into extracted release notes.
    text = _re.sub(r'<(script|style|noscript|svg)[^>]*>.*?</\1>', '', text, flags=_re.DOTALL | _re.IGNORECASE)
    # ── Section-aware extraction ──────────────────────────────────────────────
    # Split HTML into segments by heading text so we pull issues from the right
    # section rather than from any random <li> on the page.
    def _items_under_heading(html, *heading_patterns):
        """Find text of <li> items in the section immediately after a heading."""
        pat = '|'.join(heading_patterns)
        m = _re.search(
            rf'<h[2-4][^>]*>(?:[^<]*<[^>]+>)*[^<]*(?:{pat})[^<]*(?:<[^>]+>[^<]*)*</h[2-4]>',
            html, _re.IGNORECASE
        )
        if not m:
            return []
        segment = html[m.end():m.end() + 8000]
        # Stop at next heading
        next_h = _re.search(r'<h[2-4][\s>]', segment)
        if next_h:
            segment = segment[:next_h.start()]
        items = _re.findall(r'<li[^>]*>(.*?)</li>', segment, _re.DOTALL)
        return [_strip_html_tags(i)[:300].strip() for i in items if len(_strip_html_tags(i).strip()) > 20]

    # Known issues
    known = _items_under_heading(text, r'known\s+issue', r'known\s+problem', r'known\s+limitation')[:8]
    # Fixed bugs / resolved issues
    fixed = _items_under_heading(text, r'fixed\s+bug', r'resolved\s+issue', r'bug\s+fix', r'fixed\s+issue')[:8]
    # What's new / new features
    whatsnew = _items_under_heading(text, r"what.{0,4}s\s+new", r'new\s+feature', r'enhancements?')[:5]

    # ── Fallback: scan all <li> by keyword if sections not found ─────────────
    if not known and not whatsnew:
        all_li = _re.findall(r'<li[^>]*>(.*?)</li>', text, _re.DOTALL)
        issue_kw  = ['issue', 'problem', 'bug', 'fail', 'error', 'crash', 'panic', 'incorrect', 'missing', 'not work', 'defect', 'caveat']
        feature_kw = ['support', 'introduc', 'enabl', 'improve', 'new', 'add', 'enhanc', 'increas', 'extend']
        for item in all_li[:100]:
            clean = _strip_html_tags(item)[:250].strip()
            if len(clean) < 25:
                continue
            cl = clean.lower()
            if any(k in cl for k in issue_kw) and len(known) < 6:
                known.append(clean)
            elif any(k in cl for k in feature_kw) and len(whatsnew) < 4:
                whatsnew.append(clean)

    motivation_parts = []
    if known:
        motivation_parts.append(f"{len(known)} known issue(s) documented for {version}")
    if fixed:
        motivation_parts.append(f"{len(fixed)} issue(s) fixed in this release")
    if whatsnew:
        motivation_parts.append(f"new in {version}: {whatsnew[0][:80]}")
    motivation = '. '.join(motivation_parts) or 'Check docs.netapp.com for current release status.'

    return {
        'knownIssues': known[:8],
        'fixedIssues': fixed[:8],
        'whatsNew':    whatsnew[:5],
        'upgradeMotivation': motivation
    }


def _search_netapp_psirt_for_version(version, product_keyword):
    """
    Search the NetApp PSIRT advisory list for advisories that mention
    a given software version. Scrapes security.netapp.com/advisory/ index.
    Returns list of {id, title, severity, link} dicts.
    """
    results = []
    try:
        # PSIRT search page — queries by product keyword
        search_url = f'https://security.netapp.com/advisory/?q={urllib.parse.quote(product_keyword)}'
        text, err = _enrich_fetch(search_url, timeout=15)
        if err or not text:
            return results
        # Extract advisory links + titles from the listing
        adv_matches = _re.findall(
            r'href="(/advisory/ntap-[^"]+)"[^>]*>.*?<[^>]+>([^<]{10,120})',
            text, _re.DOTALL
        )
        for path, raw_title in adv_matches[:20]:
            title = _strip_html_tags(raw_title).strip()
            # Only include if the version string or major.minor appears in the listing
            major_minor = _re.match(r'^(\d+\.\d+)', version)
            ver_str = major_minor.group(1) if major_minor else version[:5]
            if ver_str not in text:
                continue
            adv_id = path.strip('/').split('/')[-1]
            results.append({
                'id': adv_id,
                'title': title[:200],
                'link': f'https://security.netapp.com{path}',
                'severity': 'UNKNOWN'
            })
    except Exception:
        pass
    return results[:5]


# Real NVD CPE Dictionary product names for NetApp platforms — verified via a
# live query against services.nvd.nist.gov/rest/json/cpes/2.0 (2026-08-10), not
# guessed. Wrong names here would silently return zero CPE-matched results:
#   ONTAP        -> clustered_data_ontap (modern cluster-mode, matches 9.x)
#   StorageGRID  -> storagegrid
#   SANtricity   -> e-series_santricity_os_controller (232 CVEs confirmed live)
_NVD_CPE_PRODUCT = {
    'ONTAP': 'clustered_data_ontap',
    'StorageGRID': 'storagegrid',
    'SANtricity': 'e-series_santricity_os_controller',
}


def _parse_nvd_vulnerabilities(vulnerabilities):
    """Shared parser: NVD vulnerabilities[] -> [{id, description, cvss, severity, publishedDate}]."""
    parsed = []
    for item in vulnerabilities:
        vuln = item.get('cve', {})
        cve_id = vuln.get('id', '')
        if not cve_id:
            continue
        descs = vuln.get('descriptions', [])
        desc = next((d['value'] for d in descs if d.get('lang') == 'en'), '')
        metrics = vuln.get('metrics', {})
        cvss_score = None
        severity = 'UNKNOWN'
        for key in ('cvssMetricV31', 'cvssMetricV30', 'cvssMetricV2'):
            if key in metrics and metrics[key]:
                m = metrics[key][0].get('cvssData', {})
                cvss_score = m.get('baseScore')
                severity = (m.get('baseSeverity') or 'UNKNOWN').upper()
                break
        parsed.append({
            'id': cve_id,
            'description': desc[:400],
            'cvss': cvss_score,
            'severity': severity,
            'publishedDate': vuln.get('published', '')[:10],
        })
    return parsed


def _search_nvd_for_version(version, cpe_product_keyword, nvd_api_key=None):
    """
    Find CVEs affecting this platform/version. Tries a precise CPE
    (Common Platform Enumeration) match first — using NetApp's real, verified
    NVD Dictionary product names — since keywordSearch alone is a blunt
    instrument that also surfaces loosely-related historical CVEs matching
    the product name in unrelated contexts. Falls back to / supplements with
    keyword search for broader recall, deduplicated by CVE ID.
    Returns list of {id, description, cvss, severity, publishedDate} dicts.

    nvd_api_key: if not passed explicitly, read directly from aiq_config.json
    (same pattern as scan_and_persist_advisories) so existing callers benefit
    from the configured key without needing to thread it through.
    """
    if nvd_api_key is None:
        try:
            if CONFIG_PATH.exists():
                nvd_api_key = json.loads(CONFIG_PATH.read_text(encoding='utf-8')).get('nvdApiKey') or None
        except Exception:
            nvd_api_key = None
    headers = {'apiKey': nvd_api_key} if nvd_api_key else None
    by_id = {}

    # ── 1. Precise CPE match (versionless prefix — catches all versions of
    #      this product; NVD's virtualMatchString does prefix matching) ──────
    cpe_product = _NVD_CPE_PRODUCT.get(cpe_product_keyword)
    if cpe_product:
        try:
            cpe_str = urllib.parse.quote(f'cpe:2.3:*:netapp:{cpe_product}:*', safe=':*')
            url = f'https://services.nvd.nist.gov/rest/json/cves/2.0?virtualMatchString={cpe_str}&resultsPerPage=10'
            text, err = _enrich_fetch(url, timeout=20, extra_headers=headers)
            if not err and text:
                data = json.loads(text)
                for r in _parse_nvd_vulnerabilities(data.get('vulnerabilities', [])):
                    by_id[r['id']] = r
        except Exception:
            pass

    # ── 2. Keyword search (product + version) — supplements CPE match with
    #      version-specific text hits the CPE prefix match wouldn't isolate ──
    try:
        q = urllib.parse.quote(f'{cpe_product_keyword} {version}')
        url = f'https://services.nvd.nist.gov/rest/json/cves/2.0?keywordSearch={q}&resultsPerPage=10'
        text, err = _enrich_fetch(url, timeout=20, extra_headers=headers)
        if not err and text:
            data = json.loads(text)
            for r in _parse_nvd_vulnerabilities(data.get('vulnerabilities', [])):
                by_id.setdefault(r['id'], r)
    except Exception:
        pass

    return list(by_id.values())[:8]


def _search_netapp_bugs_online(version, product_keyword):
    """Not used: AutoTAM does not query that bug search."""
    return []


def fetch_ontap_version_info(version):
    """
    Multi-source enrichment for an ONTAP version:
      1. docs.netapp.com release notes (version-specific URL)
      2. NetApp PSIRT advisories mentioning this ONTAP version
      3. NVD CVE search for ONTAP + version
      4. NetApp Bugs Online public search
    All sources are merged; any missing source fails silently.
    """
    ver_m = _re.match(r'^(\d+)\.(\d+)(?:\.(\d+))?', version)
    if not ver_m:
        return None
    major, minor = ver_m.group(1), ver_m.group(2)
    ver_slug = f'{major}-{minor}'

    result = {
        'version': version,
        'platform': 'ONTAP',
        'knownIssues': [],
        'fixedIssues': [],
        'whatsNew': [],
        'kbArticles': [],
        'upgradePath': {},
        'bestPractices': [],
        'upgradeMotivation': '',
        'relatedCVEs': [],
        'relatedAdvisories': [],
        'relatedBugs': [],
        'sources': [],
        'source_url': ''
    }

    # ── Source 1: docs.netapp.com release notes ───────────────────────────────
    doc_urls = [
        f'https://docs.netapp.com/us-en/ontap/release-notes/ontap-{ver_slug}-release-notes.html',
        f'https://docs.netapp.com/us-en/ontap/{major}-{minor}/release-notes/index.html',
    ]
    for url in doc_urls:
        text, err = _enrich_fetch(url)
        if text and not err and '<html' in text.lower():
            parsed = _parse_netapp_release_notes(text, version, 'ontap')
            result['knownIssues']  = parsed['knownIssues']
            result['fixedIssues']  = parsed['fixedIssues']
            result['whatsNew']     = parsed['whatsNew']
            result['source_url']   = url
            result['sources'].append('docs.netapp.com')
            print(f'  [ENRICH] ONTAP {version} docs: {len(parsed["knownIssues"])} issues, {len(parsed["whatsNew"])} new features', flush=True)
            break

    # ── Source 2: NetApp PSIRT advisories ────────────────────────────────────
    try:
        advisories = _search_netapp_psirt_for_version(version, 'ONTAP')
        if advisories:
            result['relatedAdvisories'] = advisories
            result['sources'].append('security.netapp.com')
            print(f'  [ENRICH] ONTAP {version} PSIRT: {len(advisories)} advisory/advisories', flush=True)
    except Exception:
        pass

    # ── Source 3: NVD CVE search ──────────────────────────────────────────────
    try:
        cves = _search_nvd_for_version(version, 'ONTAP')
        if cves:
            result['relatedCVEs'] = cves
            result['sources'].append('nvd.nist.gov')
            print(f'  [ENRICH] ONTAP {version} NVD: {len(cves)} CVE(s)', flush=True)
    except Exception:
        pass

    # ── Source 4: NetApp Bugs Online ──────────────────────────────────────────
    try:
        bugs = _search_netapp_bugs_online(version, 'ONTAP')
        if bugs:
            result['relatedBugs'] = bugs
            print(f'  [ENRICH] ONTAP {version} Bugs Online: {len(bugs)} bug(s)', flush=True)
    except Exception:
        pass

    try:
        kbs = fetch_kb_articles(version, 'ONTAP')
        if kbs:
            result['kbArticles'] = kbs
            result['sources'].append('kb.netapp.com')
    except Exception:
        pass

    try:
        up = fetch_upgrade_path_info(version, 'ONTAP')
        if up and up.get('recommendedTarget'):
            result['upgradePath'] = up
            result['sources'].append('docs.netapp.com (upgrade)')
    except Exception:
        pass

    try:
        bps = fetch_best_practice_guides(version, 'ONTAP')
        if bps:
            result['bestPractices'] = bps
            result['sources'].append('docs.netapp.com (TRs)')
    except Exception:
        pass

    # ── Upgrade motivation: synthesise from all sources ───────────────────────
    parts = []
    if result['knownIssues']:
        parts.append(f"{len(result['knownIssues'])} known issue(s) in release notes")
    if result['relatedCVEs']:
        high = [c for c in result['relatedCVEs'] if (c.get('cvss') or 0) >= 7]
        parts.append(f"{len(result['relatedCVEs'])} CVE(s) found ({len(high)} high/critical)")
    if result['relatedAdvisories']:
        parts.append(f"{len(result['relatedAdvisories'])} PSIRT advisory/advisories")
    if result['relatedBugs']:
        parts.append(f"{len(result['relatedBugs'])} tracked bug(s)")
    if result['fixedIssues']:
        parts.append(f"{len(result['fixedIssues'])} issue(s) fixed in this release")
    if result.get('kbArticles'):
        parts.append(f"{len(result['kbArticles'])} KB article(s)")
    if result.get('upgradePath') and result['upgradePath'].get('recommendedTarget'):
        parts.append(f"Upgrade path available")
    if result.get('bestPractices'):
        parts.append(f"{len(result['bestPractices'])} best practice guide(s)")
        
    result['upgradeMotivation'] = '. '.join(parts) if parts else 'No major issues found in public sources for this version.'

    return result if result['sources'] else None


def fetch_sg_version_info(version):
    """
    Multi-source enrichment for a StorageGRID version:
      1. docs.netapp.com StorageGRID release notes
      2. NetApp PSIRT advisories mentioning StorageGRID + version
      3. NVD CVE search for StorageGRID + version
    """
    ver_m = _re.match(r'^(\d+)\.(\d+)', version)
    if not ver_m:
        return None
    major, minor = ver_m.group(1), ver_m.group(2)
    ver_slug = f'{major}{minor}'   # e.g. '119' for 11.9

    result = {
        'version': version,
        'platform': 'StorageGRID',
        'knownIssues': [],
        'fixedIssues': [],
        'whatsNew': [],
        'kbArticles': [],
        'upgradePath': {},
        'bestPractices': [],
        'upgradeMotivation': '',
        'relatedCVEs': [],
        'relatedAdvisories': [],
        'relatedBugs': [],
        'sources': [],
        'source_url': ''
    }

    # ── Source 1: docs.netapp.com ─────────────────────────────────────────────
    doc_urls = [
        f'https://docs.netapp.com/us-en/storagegrid-{ver_slug}/release-notes/index.html',
        f'https://docs.netapp.com/us-en/storagegrid-{major}-{minor}/release-notes/index.html',
    ]
    for url in doc_urls:
        text, err = _enrich_fetch(url)
        if text and not err and '<html' in text.lower():
            parsed = _parse_netapp_release_notes(text, version, 'storagegrid')
            result['knownIssues'] = parsed['knownIssues']
            result['fixedIssues'] = parsed['fixedIssues']
            result['whatsNew']    = parsed['whatsNew']
            result['source_url']  = url
            result['sources'].append('docs.netapp.com')
            print(f'  [ENRICH] StorageGRID {version} docs: {len(parsed["knownIssues"])} issues', flush=True)
            break

    # ── Source 2: PSIRT ───────────────────────────────────────────────────────
    try:
        advisories = _search_netapp_psirt_for_version(version, 'StorageGRID')
        if advisories:
            result['relatedAdvisories'] = advisories
            result['sources'].append('security.netapp.com')
    except Exception:
        pass

    # ── Source 3: NVD ────────────────────────────────────────────────────────
    try:
        cves = _search_nvd_for_version(version, 'StorageGRID')
        if cves:
            result['relatedCVEs'] = cves
            result['sources'].append('nvd.nist.gov')
    except Exception:
        pass

    try:
        kbs = fetch_kb_articles(version, 'StorageGRID')
        if kbs:
            result['kbArticles'] = kbs
            result['sources'].append('kb.netapp.com')
    except Exception:
        pass

    try:
        up = fetch_upgrade_path_info(version, 'StorageGRID')
        if up and up.get('recommendedTarget'):
            result['upgradePath'] = up
            result['sources'].append('docs.netapp.com (upgrade)')
    except Exception:
        pass

    try:
        bps = fetch_best_practice_guides(version, 'StorageGRID')
        if bps:
            result['bestPractices'] = bps
            result['sources'].append('docs.netapp.com (TRs)')
    except Exception:
        pass

    # ── Motivation ────────────────────────────────────────────────────────────
    parts = []
    if result['knownIssues']:
        parts.append(f"{len(result['knownIssues'])} known issue(s)")
    if result['relatedCVEs']:
        parts.append(f"{len(result['relatedCVEs'])} CVE(s) found via NVD")
    if result['relatedAdvisories']:
        parts.append(f"{len(result['relatedAdvisories'])} PSIRT advisory/advisories")
    if result.get('kbArticles'):
        parts.append(f"{len(result['kbArticles'])} KB article(s)")
    if result.get('upgradePath') and result['upgradePath'].get('recommendedTarget'):
        parts.append(f"Upgrade path available")
    if result.get('bestPractices'):
        parts.append(f"{len(result['bestPractices'])} best practice guide(s)")
        
    result['upgradeMotivation'] = '. '.join(parts) if parts else 'No major issues found in public sources for this version.'

    return result if result['sources'] else None


def fetch_santricity_version_info(version):
    """
    Multi-source enrichment for a SANtricity / E-Series version:
      1. docs.netapp.com SANtricity what's-new page (no per-version URL)
      2. NetApp PSIRT advisories mentioning SANtricity + version
      3. NVD CVE search for SANtricity + version
    """
    ver_m = _re.match(r'^(\d+)\.(\d+)', version)
    if not ver_m:
        return None

    result = {
        'version': version,
        'platform': 'SANtricity',
        'knownIssues': [],
        'fixedIssues': [],
        'whatsNew': [],
        'kbArticles': [],
        'upgradePath': {},
        'bestPractices': [],
        'upgradeMotivation': '',
        'relatedCVEs': [],
        'relatedAdvisories': [],
        'relatedBugs': [],
        'sources': [],
        'source_url': ''
    }

    # ── Source 1: docs.netapp.com (SANtricity what's-new is a single page) ────
    url = 'https://docs.netapp.com/us-en/e-series-santricity/whats-new.html'
    text, err = _enrich_fetch(url)
    if text and not err and '<html' in text.lower():
        # Filter the page to the section that matches our version
        ver_section_m = _re.search(
            rf'(?:<h[2-4][^>]*>[^<]*{_re.escape(version[:5])}[^<]*</h[2-4]>)(.*?)(?=<h[2-4]|\Z)',
            text, _re.DOTALL | _re.IGNORECASE
        )
        segment = ver_section_m.group(1) if ver_section_m else text
        parsed = _parse_netapp_release_notes(segment, version, 'santricity')
        result['knownIssues'] = parsed['knownIssues']
        result['fixedIssues'] = parsed['fixedIssues']
        result['whatsNew']    = parsed['whatsNew']
        result['source_url']  = url
        result['sources'].append('docs.netapp.com')
        print(f'  [ENRICH] SANtricity {version} docs: {len(parsed["knownIssues"])} issues', flush=True)

    # ── Source 2: PSIRT ───────────────────────────────────────────────────────
    try:
        advisories = _search_netapp_psirt_for_version(version, 'SANtricity')
        if advisories:
            result['relatedAdvisories'] = advisories
            result['sources'].append('security.netapp.com')
    except Exception:
        pass

    # ── Source 3: NVD ────────────────────────────────────────────────────────
    try:
        cves = _search_nvd_for_version(version, 'SANtricity')
        if cves:
            result['relatedCVEs'] = cves
            result['sources'].append('nvd.nist.gov')
    except Exception:
        pass

    try:
        kbs = fetch_kb_articles(version, 'SANtricity')
        if kbs:
            result['kbArticles'] = kbs
            result['sources'].append('kb.netapp.com')
    except Exception:
        pass

    try:
        up = fetch_upgrade_path_info(version, 'SANtricity')
        if up and up.get('recommendedTarget'):
            result['upgradePath'] = up
            result['sources'].append('docs.netapp.com (upgrade)')
    except Exception:
        pass

    try:
        bps = fetch_best_practice_guides(version, 'SANtricity')
        if bps:
            result['bestPractices'] = bps
            result['sources'].append('docs.netapp.com (TRs)')
    except Exception:
        pass

    # ── Motivation ────────────────────────────────────────────────────────────
    parts = []
    if result['knownIssues']:
        parts.append(f"{len(result['knownIssues'])} known issue(s)")
    if result['relatedCVEs']:
        parts.append(f"{len(result['relatedCVEs'])} CVE(s) found via NVD")
    if result['relatedAdvisories']:
        parts.append(f"{len(result['relatedAdvisories'])} PSIRT advisory/advisories")
    if result.get('kbArticles'):
        parts.append(f"{len(result['kbArticles'])} KB article(s)")
    if result.get('upgradePath') and result['upgradePath'].get('recommendedTarget'):
        parts.append(f"Upgrade path available")
    if result.get('bestPractices'):
        parts.append(f"{len(result['bestPractices'])} best practice guide(s)")
        
    result['upgradeMotivation'] = '. '.join(parts) if parts else 'No major issues found in public sources for this version.'

    return result if result['sources'] else None

def fetch_kb_articles(version, platform='ONTAP'):
    articles = []
    try:
        urls = []
        if platform == 'StorageGRID':
            urls.append('https://kb.netapp.com/hybrid_cloud_infrastructure/StorageGRID/')
        else:
            urls.append(f'https://kb.netapp.com/onprem/ontap/da/NAS/ONTAP_{version}_troubleshooting')
            urls.append(f'https://kb.netapp.com/?q=ONTAP+{version}+issue')
            ver_m = _re.match(r'^(\d+)\.(\d+)', version)
            if ver_m:
                urls.append(f'https://kb.netapp.com/on-prem/ontap/os/ONTAP_{ver_m.group(1)}_{ver_m.group(2)}')

        for url in urls:
            time.sleep(1.0)
            text, err = _enrich_fetch(url)
            if not text or err:
                continue
            
            matches = _re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(?:<[^>]+>)*([^<]+)(?:<[^>]+>)*</a>', text)
            for href, title in matches:
                title = title.strip()
                if not title or len(title) < 5 or title.lower() in ('home', 'login', 'search'): continue
                if href.startswith('/'):
                    href = 'https://kb.netapp.com' + href
                articles.append({
                    'id': f"kb-{len(articles)}",
                    'title': title,
                    'summary': 'Found matching KB article',
                    'remediation': 'See article for details.',
                    'url': href,
                    'category': 'Troubleshooting'
                })
                if len(articles) >= 8:
                    break
            if len(articles) >= 8:
                break
    except Exception:
        pass
    print(f"  [ENRICH] KB Articles for {platform} {version}: {len(articles)} found", flush=True)
    return articles[:8]

def fetch_upgrade_path_info(current_version, platform='ONTAP'):
    res = {
        'currentVersion': current_version,
        'recommendedTarget': '',
        'directUpgradeSupported': False,
        'prerequisites': [],
        'notes': [],
        'upgradeGuideUrl': ''
    }
    try:
        if platform == 'StorageGRID':
            url = 'https://docs.netapp.com/us-en/storagegrid/upgrade/index.html'
            ver_regex = r'1[12]\.\d+\.\d+'
        elif platform == 'SANtricity':
            url = 'https://docs.netapp.com/us-en/e-series-santricity/whats-new.html'
            ver_regex = r'1[12]\.\d+(?:\.\d+)?'
        else:
            url = 'https://docs.netapp.com/us-en/ontap/upgrade/concept_upgrade_paths.html'
            ver_regex = r'9\.\d+\.\d+'
            
        time.sleep(1.0)
        text, err = _enrich_fetch(url)
        res['upgradeGuideUrl'] = url
        if text and not err:
            ver_m = _re.match(r'^(\d+)\.(\d+)', current_version)
            if ver_m:
                maj_min = f"{ver_m.group(1)}.{ver_m.group(2)}"
                if maj_min in text:
                    res['notes'].append(f"Found upgrade path details for {maj_min}")
                    res['directUpgradeSupported'] = True
            
            versions = _re.findall(ver_regex, text)
            if versions:
                def _vkey(v):
                    p = v.split('.')
                    return tuple(int(x) if x.isdigit() else 0 for x in p)
                versions.sort(key=_vkey, reverse=True)
                # Don't recommend the current version as the target
                target = versions[0]
                cur_m = _re.match(r'^(\d+\.\d+)', current_version)
                tgt_m = _re.match(r'^(\d+\.\d+)', target)
                if cur_m and tgt_m and cur_m.group(1) != tgt_m.group(1):
                    res['recommendedTarget'] = target
                elif len(versions) > 1:
                    res['recommendedTarget'] = target
                else:
                    res['recommendedTarget'] = target
    except Exception:
        pass
    print(f"  [ENRICH] Upgrade path info for {platform} {current_version}: {'Found' if res['recommendedTarget'] else 'Not found'}", flush=True)
    return res

def fetch_best_practice_guides(version, platform='ONTAP'):
    guides = []
    try:
        urls = [
            'https://docs.netapp.com/us-en/ontap/concepts/index.html',
            'https://docs.netapp.com/us-en/ontap/security/index.html',
            'https://docs.netapp.com/us-en/ontap/performance/index.html'
        ]
        
        time.sleep(1.0)
        tr_text, err = _enrich_fetch('https://www.netapp.com/media/10720-tr4569.pdf', timeout=5)
        if not err:
            guides.append({
                'trNumber': 'TR-4569',
                'title': 'Security Hardening Guide for ONTAP 9',
                'summary': 'Best practices for securing ONTAP systems',
                'url': 'https://www.netapp.com/media/10720-tr4569.pdf',
                'relevantFeatures': ['Security', 'Hardening']
            })

        for url in urls:
            if len(guides) >= 6: break
            time.sleep(1.0)
            text, err = _enrich_fetch(url)
            if not text or err:
                continue
                
            matches = _re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(?:<[^>]+>)*([^<]+)(?:<[^>]+>)*</a>', text)
            for href, title in matches:
                title = title.strip()
                if 'best practice' in title.lower() or 'technical report' in title.lower() or ' TR' in title:
                    if href.startswith('/'):
                        href = 'https://docs.netapp.com' + href
                    guides.append({
                        'trNumber': 'TR-Unknown',
                        'title': title,
                        'summary': f"Best practice guide found on {url.split('/')[-2]}",
                        'url': href,
                        'relevantFeatures': [url.split('/')[-2].capitalize()]
                    })
                    if len(guides) >= 6:
                        break
    except Exception:
        pass
    print(f"  [ENRICH] Best practice guides for {platform} {version}: {len(guides)} found", flush=True)
    return guides[:6]

def fetch_latest_version_catalog():
    catalog = {
        'ontap': [],
        'storagegrid': [],
        'santricity': [],
        'fetchedAt': datetime.now(timezone.utc).isoformat()
    }
    def _vkey(v):
        p = v.split('.')
        return tuple(int(x) if x.isdigit() else 0 for x in p)

    # ── ONTAP: Try endoflife.date API first (structured JSON, no WAF) ──
    ontap_found = False
    try:
        time.sleep(0.5)
        eol_raw, _ = _enrich_fetch('https://endoflife.date/api/netapp-ontap.json')
        if eol_raw:
            eol_data = json.loads(eol_raw)
            if isinstance(eol_data, list) and eol_data:
                ontap_versions = []
                for entry in eol_data:
                    cycle = entry.get('cycle', '')
                    if _re.match(r'^9\.\d{1,2}\.\d+', cycle):
                        ontap_versions.append(cycle)
                if ontap_versions:
                    ontap_versions = sorted(set(ontap_versions), key=_vkey, reverse=True)
                    catalog['ontap'] = ontap_versions[:20]
                    ontap_found = True
    except Exception:
        pass

    # ── ONTAP fallback: PyPI netapp-ontap SDK releases ──
    if not ontap_found:
        try:
            time.sleep(0.5)
            pypi_raw, _ = _enrich_fetch('https://pypi.org/pypi/netapp-ontap/json')
            if pypi_raw:
                pypi_data = json.loads(pypi_raw)
                releases = pypi_data.get('releases', {})
                ontap_versions = []
                for ver in releases.keys():
                    m = _re.match(r'^(9\.\d{1,2}\.\d+)', ver)
                    if m:
                        ontap_versions.append(m.group(1))
                if ontap_versions:
                    ontap_versions = sorted(set(ontap_versions), key=_vkey, reverse=True)
                    catalog['ontap'] = ontap_versions[:20]
                    ontap_found = True
        except Exception:
            pass

    # ── ONTAP fallback: docs.netapp.com (may 403) ──
    if not ontap_found:
        try:
            time.sleep(1.0)
            ontap_text, _ = _enrich_fetch('https://docs.netapp.com/us-en/ontap/release-notes/index.html')
            if ontap_text:
                ontap_raw = _re.findall(r'\b(9\.(?:[3-9]|1[0-9])\.\d{1})\b', ontap_text)
                ontap_versions = sorted(set(ontap_raw), key=_vkey, reverse=True)
                catalog['ontap'] = ontap_versions[:20]
        except Exception:
            pass

    # ── StorageGRID: docs.netapp.com (no alternative API available) ──
    try:
        time.sleep(1.0)
        sg_text, _ = _enrich_fetch('https://docs.netapp.com/us-en/storagegrid/release-notes/index.html')
        if sg_text:
            sg_raw = _re.findall(r'\b(1[12]\.\d{1,2}(?:\.\d{1,2})?)\b', sg_text)
            sg_versions = sorted(set(v for v in sg_raw if _vkey(v)[1] < 20), key=_vkey, reverse=True)
            catalog['storagegrid'] = sg_versions[:20]
    except Exception:
        pass

    # ── SANtricity: docs.netapp.com ──
    try:
        time.sleep(1.0)
        san_text, _ = _enrich_fetch('https://docs.netapp.com/us-en/e-series-santricity/whats-new.html')
        if san_text:
            san_raw = _re.findall(r'\b(1[12]\.\d{1,2}(?:\.\d{1,2})?)\b', san_text)
            san_versions = sorted(set(v for v in san_raw if _vkey(v)[1] < 100), key=_vkey, reverse=True)
            catalog['santricity'] = san_versions[:20]
    except Exception:
        pass

    print(f"  [ENRICH] Version Catalog refreshed. ONTAP: {len(catalog['ontap'])}, SG: {len(catalog['storagegrid'])}, SAN: {len(catalog['santricity'])}", flush=True)
    return catalog



# Version types that are ALWAYS fetched in background — never block the server thread
_VERSION_ENRICH_TYPES = {'ontap-version', 'sg-version', 'santricity-version'}


def handle_enrich_request(params, db):
    """
    Main dispatcher for /api/enrich. Returns a JSON-serializable dict.

    Version enrichment (ontap-version, sg-version, santricity-version):
      Cache-only. Returns {status:'pending'} on miss — the background thread
      (_enrich_all_versions) does the actual fetching after every harvest.
      This keeps the server non-blocking (it is single-threaded).

    CVE / advisory enrichment:
      Fetches live — these are targeted NVD/PSIRT JSON calls, fast, user-initiated.

    params: dict from parse_qs (values are lists)
    db: sqlite3 connection
    """
    enrich_type = (params.get('type', [''])[0] or '').strip()
    item_id = (params.get('id', params.get('ver', ['']))[0] or '').strip()
    nvd_key = (params.get('apiKey', [''])[0] or '').strip() or None

    if not enrich_type or not item_id:
        return {'status': 'error', 'error': 'Missing type or id parameter'}

    # Sanitize: only allow safe characters in identifiers
    if not _re.match(r'^[A-Za-z0-9.:\-_/ ]+$', item_id):
        return {'status': 'error', 'error': 'Invalid id format'}

    cache_key = f'{enrich_type}:{item_id}'

    # ── Always check cache first (applies to all types) ──────────────────────
    row = db.execute(
        'SELECT result_json, fetched_at, source FROM enrich_cache WHERE cache_key = ?',
        (cache_key,)
    ).fetchone()
    if row:
        try:
            data = json.loads(row[0])
            return {'status': 'ok', 'source': row[2], 'cached': True, 'fetched_at': row[1], 'data': data}
        except Exception:
            pass  # corrupt entry — fall through

    if enrich_type in _VERSION_ENRICH_TYPES:
        # Cache miss — try a synchronous fetch as fallback so the first
        # request returns data instead of always saying 'pending'.
        # This blocks the single-threaded server for up to ~15s but only
        # happens once per version (result is cached for subsequent calls).
        data = None
        try:
            if enrich_type == 'ontap-version':
                data = fetch_ontap_version_info(item_id)
            elif enrich_type == 'sg-version':
                data = fetch_sg_version_info(item_id)
            elif enrich_type == 'santricity-version':
                data = fetch_santricity_version_info(item_id)
        except Exception as _fe:
            print(f"  [ENRICH] Sync fallback for {cache_key} failed: {_fe}", flush=True)

        if data:
            fetched_at = datetime.now(timezone.utc).isoformat()
            try:
                db.execute(
                    'INSERT OR REPLACE INTO enrich_cache (cache_key, result_json, fetched_at, source) VALUES (?, ?, ?, ?)',
                    (cache_key, json.dumps(data), fetched_at, 'docs.netapp.com')
                )
                db.commit()
            except Exception:
                pass
            return {'status': 'ok', 'source': 'docs.netapp.com', 'cached': False, 'fetched_at': fetched_at, 'data': data}

        # Fetch failed — fall back to 'pending' (background thread will retry)
        return {
            'status': 'pending',
            'message': 'Version enrichment fetch attempted but returned no data. '
                       'Background sync thread will retry.',
            'cache_key': cache_key
        }

    # ── CVE / advisory: fetch live (fast, targeted JSON endpoints) ────────────
    fetched_at = datetime.now(timezone.utc).isoformat()
    data = None
    source = 'unknown'

    if enrich_type == 'cve':
        source = 'nvd'
        data = fetch_cve_nvd(item_id, api_key=nvd_key)
    elif enrich_type == 'ntap-advisory':
        source = 'netapp-psirt'
        data = fetch_netapp_psirt(item_id)
    else:
        return {'status': 'error', 'error': f'Unknown enrich type: {enrich_type}'}

    if data is None:
        return {'status': 'error', 'source': source, 'cached': False, 'error': 'Fetch failed or no data returned'}

    # Store in cache
    try:
        db.execute(
            'INSERT OR REPLACE INTO enrich_cache (cache_key, result_json, fetched_at, source) VALUES (?, ?, ?, ?)',
            (cache_key, json.dumps(data), fetched_at, source)
        )
        db.commit()
    except Exception:
        pass

    return {'status': 'ok', 'source': source, 'cached': False, 'fetched_at': fetched_at, 'data': data}


# ─────────────────────────────────────────────────────────────────────
# HTTP Request Handler
# ─────────────────────────────────────────────────────────────────────


# ---- Local-only access control -------------------------------------------------------------------------------------
# The dashboard server listens on 127.0.0.1, but a web page open in the user's browser can still send requests to it. These checks keep
# other sites (cross-origin requests, DNS rebinding) away from the API and from files such as aiq_config.json (refresh tokens) and the cache.
_LOCAL_HOSTS = ('127.0.0.1', 'localhost', '[::1]')
_STATIC_FILES = ('/index.html', '/index_src.html', '/app.js', '/styles.css', '/chart.js', '/pptxgen.bundle.js', '/decks.js', '/direct.js', '/direct_docs.js', '/direct_adapter.js', '/direct_view.js', '/version.json', '/favicon.ico')

_ALLOWED_HOSTS = {h.strip().lower() for h in (os.environ.get("ARIA_ALLOWED_HOSTS") or "").split(",") if h.strip()}

def _host_name(host):
    host = (host or '').strip().lower()
    return host.split(']')[0] + ']' if host.startswith('[') else host.rsplit(':', 1)[0] if ':' in host else host

def _host_allowed(host):
    name = _host_name(host)
    return name in _LOCAL_HOSTS or name in _ALLOWED_HOSTS or '*' in _ALLOWED_HOSTS

def _request_is_local(headers):
    """The request is for a host name AutoTAM serves (this machine, or the names in ARIA_ALLOWED_HOSTS) and, when it carries an
    Origin, the page that sent it came from that same host. Keeps other web sites (cross-origin requests, DNS rebinding) out."""
    host = (headers.get('Host') or '').strip().lower()
    if not _host_allowed(host):
        return False
    origin = headers.get('Origin')
    if origin is not None:
        o = origin.split('://', 1)[-1].strip().lower()
        if o != host and _host_name(o) not in _ALLOWED_HOSTS:
            return False   # a request made by a page from another origin (including a null origin)
    return True

def _static_path_allowed(raw_path):
    p = urllib.parse.unquote(raw_path.split('?', 1)[0].split('#', 1)[0])
    if '..' in p or '\\' in p or '\x00' in p:
        return False
    if p in ('', '/') or p in _STATIC_FILES or p.startswith('/docs/images/'):
        return True
    # reference data files only: never the account configuration or the cache
    return p.startswith('/data/') and (p.endswith('.json') or p == '/data/reference_library.js') and p.count('/') == 2 and 'config' not in p.lower()

class ProxyHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    # Fixed content types. Python takes them from the Windows registry, where another program may have registered .js or .css as text/plain;
    # with the X-Content-Type-Options: nosniff header the browser then refuses to run the script or apply the style and the page stays blank.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SCRIPT_DIR), **kwargs)

    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css',
                      '.json': 'application/json', '.html': 'text/html', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.map': 'application/json'}

    def guess_type(self, path):
        """Override to force UTF-8 charset on all text and JavaScript responses.

        Python's SimpleHTTPRequestHandler serves static files without a charset
        declaration by default.  Corporate-network browsers (and DLP/security
        proxies) may then interpret the file as ISO-8859-1, which corrupts the
        12,000+ non-ASCII Unicode characters (emoji, box-drawing dividers, etc.)
        embedded in app.js.  The resulting decode error is a SyntaxError at the
        very start of script execution — before any function definition is
        hoisted — which is why the browser reports "switchTab is not defined"
        with a blank Source field (no filename, because the script never parsed).

        Adding '; charset=utf-8' here fixes the corporate-network instance
        without touching any application logic.
        """
        ctype = super().guess_type(path)
        if not ctype:
            return ctype
        # text/* types (text/html, text/css, text/plain …)
        if ctype.startswith('text/') and 'charset' not in ctype:
            return ctype + '; charset=utf-8'
        # JavaScript — may be reported as application/javascript or text/javascript
        if ctype in ('application/javascript', 'text/javascript'):
            return ctype + '; charset=utf-8'
        return ctype

    def do_OPTIONS(self):
        # No cross-origin access is offered: a preflight gets an empty answer without any CORS allowance.
        self.send_response(204)
        self.end_headers()

    # ---- sign-in and access control (see aria_auth.py) ---------------------------------------------------------------------
    def _send_bytes(self, code, body, ctype='text/plain; charset=utf-8', extra=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _send_json(self, code, obj, extra=None):
        self._send_bytes(code, json.dumps(obj).encode('utf-8'), 'application/json', extra)

    def _is_https(self):
        return (self.headers.get('X-Forwarded-Proto') or '').lower() == 'https' or isinstance(self.connection, ssl.SSLSocket)

    def _read_form(self):
        n = min(int(self.headers.get('Content-Length') or 0), 8192)
        raw = self.rfile.read(n).decode('utf-8', errors='replace') if n else ''
        if 'json' in (self.headers.get('Content-Type') or ''):
            try:
                d = json.loads(raw or '{}')
                return d if isinstance(d, dict) else {}
            except Exception:
                return {}
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

    def _handle_auth_mode(self, method, user):
        """GET /api/auth/mode: whether sign-in is on, and whether the choice can be changed here. POST {"mode": "local"|"none"} stores the choice for
        the next start (the program has to be restarted to apply it). It cannot be changed here when ARIA_AUTH is set in the environment."""
        info = {'mode': AUTH.mode, 'source': AUTH.mode_source, 'stored': AUTH.saved_mode,
                'restart_needed': AUTH.mode in ('none', 'local') and AUTH.saved_mode != AUTH.mode and AUTH.mode_source != 'environment',
                'can_change': AUTH.mode_source != 'environment' and AUTH.mode != 'header'}
        if method == 'GET':
            self._send_json(200, info)
            return
        if method != 'POST':
            self._send_json(405, {'error': 'Method not allowed'})
            return
        if AUTH.mode != 'none' and user['role'] != 'admin':
            self._send_json(403, {'error': 'Administrator only'})
            return
        if not info['can_change']:
            self._send_json(409, {'error': 'Sign-in is set by the ARIA_AUTH setting of the environment (or by your single sign-on proxy); change it there.'})
            return
        new = str(self._read_form().get('mode') or '')
        if new not in ('local', 'none'):
            self._send_json(400, {'error': 'mode must be local or none'})
            return
        if new == 'none' and BIND_ADDRESS not in ('127.0.0.1', 'localhost', '::1') and os.environ.get('ARIA_INSECURE_NO_AUTH') != '1':
            self._send_json(409, {'error': 'Sign-in cannot be switched off while AutoTAM listens on a network address.'})
            return
        aria_auth.save_auth_setting(DATA_ROOT, new)
        print(f"  [AUTH] sign-in {'switched on' if new == 'local' else 'switched off'} for the next start by {user['name']}", flush=True)
        AUTH.saved_mode = new
        info['stored'] = new
        info['restart_needed'] = new != AUTH.mode
        self._send_json(200, info)

    def _serve_index(self):
        """The page, with ?v=<modification time> on each of the program's own files, so a browser fetches a file again as soon as it changes."""
        try:
            html = (SCRIPT_DIR / 'index_src.html').read_text(encoding='utf-8')
        except Exception:
            self.send_error(404, 'Not Found')
            return
        def stamp(m):
            f = SCRIPT_DIR / m.group(2)
            try:
                v = str(int(f.stat().st_mtime))
            except OSError:
                v = m.group(3)
            return f'{m.group(1)}="{m.group(2)}?v={v}"'
        html = re.sub(r'((?:src|href))="([^"?]+)\?v=([^"]*)"', stamp, html)
        self._send_bytes(200, html.encode('utf-8'), 'text/html; charset=utf-8')

    def _gate(self, method):
        """Host check, health probe, sign-in and role check. Returns True when the request may go on to its handler."""
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path == '/healthz':
            self._send_bytes(200, b'ok')
            return False
        if not _request_is_local(self.headers):
            self.send_error(403, 'Host not allowed')
            return False
        self._user = {'name': 'local', 'role': 'admin'}
        if AUTH.mode == 'none':
            if path == '/api/auth/me':
                self._send_json(200, {'user': 'local', 'role': 'admin', 'mode': 'none'})
                return False
            if path == '/api/auth/mode':
                self._handle_auth_mode(method, self._user)
                return False
            return True
        ip = self.client_address[0]
        if AUTH.mode == 'local' and path == '/login':
            if method == 'POST':
                f = self._read_form()
                user, err = AUTH.login(ip, str(f.get('username') or ''), str(f.get('password') or ''))
                wants_json = 'json' in (self.headers.get('Content-Type') or '') or 'application/json' in (self.headers.get('Accept') or '')
                if user:
                    print(f"  [AUTH] sign-in: {user['name']} ({user['role']}) from {ip}", flush=True)
                    cookie = AUTH.cookie_header(AUTH.make_cookie_value(user), self._is_https())
                    if wants_json:
                        self._send_json(200, {'user': user['name'], 'role': user['role'], 'must_change': bool(user.get('must_change'))}, [('Set-Cookie', cookie)])
                    else:
                        self._send_bytes(303, b'', extra=[('Set-Cookie', cookie), ('Location', '/change-password' if user.get('must_change') else aria_auth.safe_next(f.get('next')))])
                else:
                    print(f"  [AUTH] failed sign-in for '{str(f.get('username') or '')[:40]}' from {ip}", flush=True)
                    if wants_json:
                        self._send_json(401, {'error': err})
                    else:
                        self._send_bytes(401, aria_auth.login_page(aria_auth.safe_next(f.get('next')), err), 'text/html; charset=utf-8')
                return False
            q = urllib.parse.parse_qs(parsed.query)
            self._send_bytes(200, aria_auth.login_page(aria_auth.safe_next((q.get('next') or ['/'])[0])), 'text/html; charset=utf-8')
            return False
        if AUTH.mode == 'local' and path == '/logout' and method == 'POST':
            self._send_bytes(303, b'', extra=[('Set-Cookie', AUTH.clear_cookie_header()), ('Location', '/login')])
            return False
        user = AUTH.identify(self.headers, ip)
        if not user:
            html_nav = method == 'GET' and not path.startswith('/api/') and path not in ('/aria-api.js',) and 'text/html' in (self.headers.get('Accept') or '')
            if html_nav and AUTH.mode == 'local':
                self._send_bytes(303, b'', extra=[('Location', '/login?next=' + urllib.parse.quote(self.path, safe=''))])
            elif html_nav:
                self._send_bytes(403, b'Not signed in. Open AutoTAM through the single sign-on address.')
            else:
                self._send_json(401, {'error': 'Not signed in'})
            return False
        if user.get('must_change') and path not in ('/api/auth/me', '/api/auth/password', '/logout', '/change-password', '/healthz'):
            if method == 'GET' and not path.startswith('/api/') and 'text/html' in (self.headers.get('Accept') or ''):
                self._send_bytes(303, b'', extra=[('Location', '/change-password')])
            else:
                self._send_json(403, {'error': 'password_change_required', 'message': 'Choose a new password first'})
            return False
        self._user = user
        if path == '/api/auth/me':
            self._send_json(200, {'user': user['name'], 'role': user['role'], 'mode': AUTH.mode, 'must_change': bool(user.get('must_change'))})
            return False
        if path == '/api/auth/mode':
            self._handle_auth_mode(method, user)
            return False
        if AUTH.mode == 'local' and path == '/change-password' and method == 'GET':
            self._send_bytes(200, aria_auth.change_page(user['name']), 'text/html; charset=utf-8')
            return False
        if AUTH.mode == 'local' and path == '/api/auth/password' and method == 'POST':
            f = self._read_form()
            try:
                rec = AUTH.change_password(user['name'], str(f.get('old') or ''), str(f.get('new') or ''))
                print(f"  [AUTH] {user['name']} changed their password", flush=True)
                cookie = AUTH.cookie_header(AUTH.make_cookie_value(rec), self._is_https())
                self._send_json(200, {'ok': True}, [('Set-Cookie', cookie)])
            except PermissionError as e:
                print(f"  [AUTH] password change refused for {user['name']} (wrong current password) from {ip}", flush=True)
                self._send_json(403, {'error': str(e)})
            except ValueError as e:
                self._send_json(400, {'error': str(e)})
            return False
        if path.startswith('/api/auth/users'):
            if user['role'] != 'admin' or AUTH.mode != 'local':
                self._send_json(403, {'error': 'Administrator only'})
                return False
            try:
                if method == 'GET':
                    self._send_json(200, {'users': AUTH.list_users()})
                elif method == 'POST':
                    f = self._read_form()
                    nm = str(f.get('name') or '')
                    pw = f.get('password') or None
                    role = f.get('role') or None
                    mc = f.get('must_change')
                    mc = None if mc is None else (str(mc).lower() in ('1', 'true', 'yes'))
                    if pw and AUTH.get_user(nm) is None and mc is None:
                        mc = True        # a new account starts with a temporary password
                    if pw and mc is None:
                        mc = True        # an administrator-set password is temporary
                    AUTH.set_user(nm, pw, role, mc)
                    print(f"  [AUTH] {user['name']} {'set the password of' if pw else 'updated'} user {nm}{' (role ' + role + ')' if role else ''}", flush=True)
                    self._send_json(200, {'ok': True})
                elif method == 'DELETE':
                    name = (urllib.parse.parse_qs(parsed.query).get('name') or [''])[0]
                    ok = AUTH.remove_user(name)
                    print(f"  [AUTH] {user['name']} removed user {name}", flush=True)
                    self._send_json(200 if ok else 404, {'ok': ok})
                else:
                    self._send_json(405, {'error': 'Method not allowed'})
            except ValueError as e:
                self._send_json(400, {'error': str(e)})
            return False
        if not AUTH.allowed(user['role'], method, path, parsed.query):
            print(f"  [AUTH] denied {method} {path} for {user['name']} ({user['role']})", flush=True)
            self._send_json(403, {'error': 'Your role does not allow this'})
            return False
        if method != 'GET' and path.startswith('/api/') and user['role'] == 'admin':
            print(f"  [AUDIT] {user['name']} {method} {path}", flush=True)
        return True

    def end_headers(self):
        # (This method was defined twice; the first copy, which gave every API response no-store, was silently replaced by this one, so API
        # answers carried no cache header at all. One method now does both.)
        has_cc = any(b.lower().startswith(b'cache-control') for b in getattr(self, '_headers_buffer', []))
        if self.path.startswith('/api/'):
            # Data answers (configuration, harvest results, sign-in state) are never kept by a browser or a proxy.
            if not has_cc:
                self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0')
                self.send_header('Pragma', 'no-cache')
                self.send_header('Expires', '0')
        elif not has_cc:
            # Files of the program itself are re-checked on every load (a cheap 304 when unchanged), so a browser never keeps showing an old
            # style sheet or script after AutoTAM has been updated.
            self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'SAMEORIGIN')
        self.send_header('Referrer-Policy', 'same-origin')   # (no-referrer would make browsers send 'Origin: null' on form posts)
        super().end_headers()

    def do_HEAD(self):
        if self._gate('HEAD'):
            super().do_HEAD()

    def do_GET(self):
        if not self._gate('GET'):
            return
        # Serve the development HTML (external app.js) instead of the
        # compiled single-file index.html, so code changes take effect
        # without recompiling.
        if self.path in ('/', '/index.html', '/index.html?'):
            self._serve_index()
            return
        if self.path.split('?', 1)[0] == '/aria-api.js':
            # the browser reads the same api_queries.json (mutations, endpoints, diagnostics) so nothing about the API is stored in app.js
            try:
                body = ('window.ARIA_API = ' + json.dumps(_api_cfg()) + ';').encode('utf-8')
                self.send_response(200)
            except Exception as e:
                body = ('window.ARIA_API = null; console.error(' + json.dumps(str(e)) + ');').encode('utf-8')
                self.send_response(500)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith('/api/dark-site-status'):      # the screens need to know that Active IQ is not used
            self._send_json(200, {'enabled': _dark_on()})
        elif self.path.startswith('/api/harvest'):
            self.handle_harvest()
        elif self.path.startswith('/api/sync-status'):
            self.handle_sync_status()
        elif self.path.startswith('/api/lun-history'):
            self.handle_lun_history()
        elif self.path.startswith('/api/lun-growth'):
            self.handle_lun_growth()
        elif self.path.startswith('/api/resolve-watchlist'):
            self.handle_resolve_watchlist()
        elif self.path == '/api/backup/status':
            self.handle_backup_status()
        elif self.path == '/api/backup/schedule':
            self.handle_backup_schedule_get()
        elif self.path.startswith('/api/backup/download'):
            self.handle_backup_download()
        elif self.path == '/api/kv':
            self.handle_kv_get()
        elif self.path == '/api/raw/status':
            self.handle_raw_status()
        elif self.path.startswith('/api/raw/'):
            self.handle_raw_browse()
        elif self.path == '/api/history/dates':
            self.handle_history_dates()
        elif self.path.split('?')[0] == '/api/architecture':
            self.handle_architecture()
        elif self.path.startswith('/api/config'):
            self.handle_config_get()
        elif self.path.startswith('/api/watchlists'):
            self.handle_watchlists()
        elif self.path.startswith('/api/library/') or self.path.split('?')[0] == '/api/app/update-status':   # the app updater's routes live in handle_library
            self.handle_library('GET')
        elif self.path == '/api/eoa-database':
            self.handle_eoa_database_get()
        elif self.path == '/api/imt-interop':
            self.handle_imt_interop_get()
        elif self.path == '/api/ems-events':
            self.handle_ems_events_get()
        elif self.path == '/api/page-links':
            self.handle_page_links_get()
        elif self.path == '/api/upgrade-checks':
            self.handle_upgrade_checks_get()
        elif self.path == '/api/reference-library/status':
            self.handle_reference_status_get()
        elif self.path == '/api/knowledge-base':
            self.handle_knowledge_base_get()
        elif self.path == '/api/advisory-resolutions':
            self.handle_advisory_resolutions()
        elif self.path == '/api/enrich/status':
            self.handle_enrich_status()
        elif self.path.startswith('/api/enrich'):
            self.handle_enrich()
        elif self.path == '/api/auto-harvest/status':
            self.handle_auto_harvest_status()
        elif self.path.startswith('/api/bulletins/scan'):
            self.handle_bulletins_scan()
        elif self.path.startswith('/api/bulletins'):
            self.handle_bulletins_get()
        elif self.path.startswith('/api/risk/ack-log'):
            self.handle_risk_ack_log()
        elif self.path.startswith('/api/doctor'):
            self.handle_doctor()
        elif self.path.startswith('/api/history/changes'):
            self.handle_changes()
        elif self.path.startswith('/api/history/trend'):
            self.handle_fleet_trend()
        elif self.path.startswith('/api/history/'):
            self.handle_system_history()
        elif self.path.startswith('/api/asup/imports'):
            self.handle_asup_list()
        elif self.path == '/api/asup/import':
            self.handle_asup_import()
        elif self.path == '/api/asup/customers':
            self.handle_asup_customers()
        elif self.path.startswith('/api/firmware-probe'):
            self.handle_firmware_probe()
        elif self.path.startswith('/api/tracker'):
            self.handle_tracker_list()
        elif self.path.startswith('/api/plan-progress'):
            self.handle_plan_progress_list()
        elif self.path.startswith('/api/direct'):
            self.handle_direct('GET')
        elif self.path.startswith('/api/perf/'):
            self.handle_perf('GET')
        elif self.path.split('?')[0].rstrip('/').startswith('/api/aiqperf'):
            self.handle_aiqperf('GET')
        elif self.path.startswith('/api/'):
            self.handle_proxy('GET')
        elif self.path.split('?', 1)[0] == '/data/reference_library.js':
            # The hand-compiled file is built on one machine and is not part of the repository; AutoTAM's own scanner data is applied over it
            # (or over an empty table on a fresh install), so no machine depends on that file for what the scanners already keep current.
            _f = SCRIPT_DIR / 'data' / 'reference_library.js'
            try:
                base = _f.read_text(encoding='utf-8') if _f.exists() else 'window.ARIA_REF = {};'
            except Exception:
                base = 'window.ARIA_REF = {};'
            try:
                body = (base + '\n' + _reference_overlay_js()).encode('utf-8')
            except Exception as _ov_err:
                print(f'  [REF] overlay failed: {_ov_err}', flush=True)
                body = base.encode('utf-8')
            self.send_response(200)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif not _static_path_allowed(self.path):
            self.send_error(404, 'Not Found')
        else:
            super().do_GET()

    def handle_resolve_watchlist(self):
        """GET /api/resolve-watchlist?watchlistId=xxx — resolve system serials for a watchlist via GQL."""
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        watchlist_id = params.get("watchlistId", [None])[0]

        if not watchlist_id:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "watchlistId parameter required"}).encode("utf-8"))
            return

        try:
            # Try every configured account's token, not just the legacy
            # top-level one -- in a multi-account setup a watchlist ID
            # typically belongs to exactly one account's Active IQ org, and
            # using the wrong account's token either 400s ("watchlist does
            # not exist") or, for accounts whose org happens to reuse the
            # numeric ID for something else, silently returns the wrong
            # systems. Confirmed live: resolving a real watchlist against the
            # wrong account's token failed with a GraphQL error whose
            # resulting `data.systems` is null, which the old single-token
            # version then crashed on ('NoneType' object has no attribute
            # 'get') instead of reporting the real error.
            accounts = _get_accounts()
            if not accounts:
                raise Exception("No Active IQ accounts configured")

            last_err = "No accounts could resolve this watchlist"
            for acct in accounts:
                refresh_token = acct.get("refreshToken")
                if not refresh_token:
                    continue
                try:
                    status, raw = _rest("access_token", refresh_token=refresh_token)
                    if status != 200:
                        last_err = f"[{acct.get('label')}] Token exchange failed: HTTP {status}"
                        continue
                    token_data = json.loads(raw.decode("utf-8", errors="replace"))
                    token = token_data.get("access_token") if isinstance(token_data, dict) else None
                    if not token:
                        last_err = f"[{acct.get('label')}] No access token"
                        continue

                    serials = []
                    cursor = None
                    total = 0
                    gql_err = None
                    for page in range(50):  # Max 5000 systems per watchlist
                        _, sys_resp = _gql(token, _Q("watchlist_system_serials_page", watchlist_id=watchlist_id, after=_A("after", cursor)))
                        if not isinstance(sys_resp, dict) or sys_resp.get("errors"):
                            gql_err = (sys_resp["errors"][0].get("message", "") if isinstance(sys_resp, dict) and sys_resp.get("errors") else "non-dict response")
                            break
                        sys_data = (sys_resp.get("data") or {}).get("systems") or {}
                        systems_page = sys_data.get("systems") or [] if isinstance(sys_data, dict) else []
                        for s in systems_page:
                            sn = s.get("serialNumber") or ""
                            if sn:
                                serials.append(sn)
                        new_cursor = sys_data.get("cursor") if isinstance(sys_data, dict) else None
                        total = sys_data.get("totalCount", 0) if isinstance(sys_data, dict) else 0
                        if not systems_page or not new_cursor or new_cursor == cursor:
                            break
                        cursor = new_cursor

                    if gql_err:
                        last_err = f"[{acct.get('label')}] {gql_err}"
                        continue

                    print(f"  [RESOLVE] Watchlist {watchlist_id}: {len(serials)} systems via account '{acct.get('label')}' (totalCount: {total})", flush=True)
                    res_bytes = json.dumps({
                        "watchlistId": watchlist_id, "systemSerials": serials, "totalCount": total,
                        "accountId": acct.get("id"), "accountLabel": acct.get("label"),
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(res_bytes)
                    return
                except Exception as _acct_err:
                    last_err = f"[{acct.get('label')}] {_acct_err}"
                    continue

            raise Exception(last_err)
        except Exception as e:
            print(f"  [RESOLVE] Error: {e}", flush=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e), "systemSerials": []}).encode("utf-8"))

    def handle_lun_growth(self):
        """GET /api/lun-growth?days=30: written-capacity growth of the LUNs that are 80%+ written (see _lun_growth)."""
        from urllib.parse import urlparse, parse_qs
        try:
            days = max(1, min(365, int((parse_qs(urlparse(self.path).query).get("days") or ["30"])[0])))
        except ValueError:
            days = 30
        db = _init_db()
        try:
            self._send_json(200, _lun_growth(db, days))
        finally:
            db.close()

    def handle_lun_history(self):
        """GET /api/lun-history?serial=S           the LUNs of that system as of the last harvest (lun_latest);
           GET /api/lun-history?serial=S&uuid=U    the capacity series of one LUN (history rows carried forward to the day it was last seen).
           Sizes are KiB; each row has day, usableKiB, usedKiB."""
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(self.path).query)
        serial, uuid = (q.get("serial") or [""])[0], (q.get("uuid") or [""])[0]
        if not serial:
            self._send_json(400, {"error": "serial is required"}); return
        db = _init_db()
        try:
            if uuid:
                head = db.execute("SELECT svm, path, first_seen, last_seen FROM lun_latest WHERE serial_number=? AND lun_uuid=?", (serial, uuid)).fetchone()
                rows = db.execute("SELECT snapshot_date, usable_kib, used_kib FROM lun_history WHERE serial_number=? AND lun_uuid=? ORDER BY snapshot_date", (serial, uuid)).fetchall()
                self._send_json(200, {"serial": serial, "uuid": uuid, "svm": head[0] if head else "", "path": head[1] if head else "", "firstSeen": head[2] if head else None,
                                      "lastSeen": head[3] if head else None, "series": [{"day": r[0], "usableKiB": r[1], "usedKiB": r[2]} for r in rows]})
            else:
                rows = db.execute("SELECT lun_uuid, svm, path, usable_kib, used_kib, first_seen, last_seen FROM lun_latest WHERE serial_number=? ORDER BY path", (serial,)).fetchall()
                self._send_json(200, {"serial": serial, "luns": [{"uuid": r[0], "svm": r[1], "path": r[2], "usableKiB": r[3], "usedKiB": r[4], "firstSeen": r[5], "lastSeen": r[6]} for r in rows]})
        finally:
            db.close()

    def handle_sync_status(self):
        """Return sync metadata as JSON — aggregated across all configured
        accounts, plus a per-account breakdown for the Settings/Account UI."""
        db = _init_db()
        try:
            meta = _get_sync_meta(db)
            meta["progress"] = dict(_harvest_progress) if _is_syncing else {}
            try:   # accounts whose last harvest failed (token rejected, no connection): the page shows a red/orange notice and keeps working from the cache
                _cfg_ids = {a["id"] for a in _get_accounts()}
                meta["connectivity"] = [{"accountId": r[0], "at": r[1], "message": r[2], "auth": ("401" in r[2] or "refresh token" in r[2].lower())}
                                        for r in db.execute("SELECT account_id, created_at, message FROM harvest_warnings WHERE message LIKE ?", (f"%{_FAIL_PREFIX}%",)).fetchall()
                                        if (r[0] in _cfg_ids or r[0] == "default") and "Sync already in progress" not in r[2]]
            except Exception:
                meta["connectivity"] = []
            try:
                all_cached = _load_all_accounts_meta(db)
                configured_ids = {a["id"] for a in _get_accounts()} | {"default"}
                all_cached = [(acct_id, m) for acct_id, m in all_cached if acct_id in configured_ids]
                meta["accounts"] = [
                    {
                        "id": acct_id,
                        "label": m.get("accountLabel"),
                        "lastSync": m.get("harvested_at"),
                        "systemCount": m.get("system_count", 0),
                        "clusterCount": m.get("cluster_count", 0),
                        "riskCount": m.get("risk_count", 0),
                        "caseCount": m.get("case_count", 0),
                    }
                    for acct_id, m in all_cached
                ]
                if all_cached:
                    meta["systemCount"] = sum(a["systemCount"] for a in meta["accounts"])
                    meta["clusterCount"] = sum(a["clusterCount"] for a in meta["accounts"])
                    meta["riskCount"] = sum(a["riskCount"] for a in meta["accounts"])
                    meta["caseCount"] = sum(a["caseCount"] for a in meta["accounts"])
                    meta["lastSync"] = max((a["lastSync"] or "" for a in meta["accounts"]), default=meta.get("lastSync")) or meta.get("lastSync")
            except Exception as _acct_meta_err:
                print(f"  [SYNC-STATUS] Per-account breakdown skipped: {_acct_meta_err}", flush=True)
        finally:
            db.close()
        res_bytes = json.dumps(meta, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(res_bytes)

    def handle_harvest(self):
        if _dark_on():
            self._send_json(503, {'error': 'Dark site mode is on: Active IQ is not used', 'darkSite': True}); return
        """Server-side harvest with SQLite cache layer.
        
        Default: serve cached data instantly, trigger background re-sync.
        With ?force=1: bypass cache, do full harvest synchronously.
        """
        # Parse query params
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        force = params.get("force", ["0"])[0] == "1"
        # Optional ?account=<id> scopes the response to one configured account
        # instead of the default merged cross-customer fleet view.
        account_id_param = params.get("account", [None])[0]
        # Support legacy single-ID query param or read all IDs from config
        param_id = params.get("watchlistId", [None])[0]
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
            ids_str = cfg.get("watchlistIds") or cfg.get("watchlist_id") or ""
            if not ids_str:
                legacy = cfg.get("watchlistId") or ""
                if legacy and legacy != "wl_prod" and not legacy.startswith("wl_"):
                    ids_str = legacy
            wl_ids = [w.strip() for w in ids_str.split(",") if w.strip()]

        except Exception:
            wl_ids = []
        # Query param overrides config (for manual/test requests)
        if param_id and param_id not in wl_ids:
            wl_ids = [param_id]

        try:
            if force:
                # Fire harvest in a background thread and return 202 immediately.
                # NEVER run _do_full_harvest() synchronously in the request handler
                # thread -- it takes ~2 min, clients time out, the resulting
                # BrokenPipeError kills the handler and crashes the server.
                scope_msg = f" ({len(wl_ids)} watchlist(s))" if wl_ids else " (all systems)"
                print(f"  [HARVEST] Force sync requested{scope_msg} -- firing background thread", flush=True)
                if not _is_syncing:
                    t = threading.Thread(target=_background_sync, daemon=True)
                    t.start()
                    print("  [HARVEST] Background harvest thread started", flush=True)
                else:
                    _request_resync()
                    print("  [HARVEST] Sync already in progress -- a full scan will run again straight after it", flush=True)
                # Return 202 immediately; client polls /api/sync-status for progress
                self.send_response(202)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({
                    "status": "started",
                    "message": "Harvest running in background. Poll /api/sync-status for progress.",
                    "isSyncing": True,
                }).encode("utf-8"))
                return

            # Check cache first — merges every configured account by default;
            # ?account=<id> scopes to just one.
            db = _init_db()
            try:
                _restore_parked_for_configured(db)
                _mk = tuple(sorted((str(aid), str(m.get("harvested_at"))) for aid, m in _load_all_accounts_meta(db))) + (account_id_param,)
                memo = _HARVEST_RESP if (_HARVEST_RESP.get("key") == _mk and _HARVEST_RESP.get("gz")) else None
                cached_result, metas = (None, None) if memo else _get_merged_harvest(db, account_id_param)
            finally:
                db.close()

            if memo or cached_result:
                if memo:
                    last_sync = memo["last_sync"]
                    gz_bytes = memo["gz"]
                else:
                    # Serve cached data immediately
                    last_sync = max((m.get("harvested_at") or "" for m in metas), default="unknown") or "unknown"
                    sys_count = sum(m.get("system_count", 0) for m in metas)
                    print(f"  [CACHE] Serving cached data ({sys_count} systems across {len(metas)} account(s), synced: {last_sync})", flush=True)

                    # Inject cache metadata into response
                    cached_result["_cache"] = {
                        "hit": True,
                        "lastSync": last_sync,
                        "durationMs": sum(m.get("duration_ms", 0) for m in metas),
                        "accounts": [{"id": m.get("accountId"), "label": m.get("accountLabel"),
                                      "lastSync": m.get("harvested_at"), "systemCount": m.get("system_count", 0)} for m in metas],
                    }
                    res_bytes = json.dumps(cached_result, default=str).encode("utf-8")
                    gz_bytes = gzip.compress(res_bytes, 3)
                    del res_bytes
                    _HARVEST_RESP.update({"key": _mk, "gz": gz_bytes, "last_sync": last_sync})
                    print(f"  [CACHE] Response compressed once for this cache version ({len(gz_bytes) / 1e6:.1f} MB)", flush=True)

                if "slim=1" in self.path:
                    if _HARVEST_RESP.get("slim_key") != _HARVEST_RESP.get("key") or not _HARVEST_RESP.get("slim_gz"):
                        _sl = _slim_harvest(json.loads(gzip.decompress(gz_bytes)))
                        _HARVEST_RESP["slim_gz"] = gzip.compress(json.dumps(_sl, default=str).encode("utf-8"), 3)
                        _HARVEST_RESP["slim_key"] = _HARVEST_RESP.get("key")
                        del _sl
                    gz_bytes = _HARVEST_RESP["slim_gz"]
                accepts_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
                body = gz_bytes if accepts_gzip else gzip.decompress(gz_bytes)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                if accepts_gzip:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Cache", "HIT")
                self.send_header("X-Last-Sync", last_sync)
                self.end_headers()
                self.wfile.write(body)

                # Re-sync in the background only when the cache is older than the auto-refresh interval. Every page load used to start a full harvest
                # (about 19 minutes and 140 MB per account), so opening or reloading the app kept the server harvesting.
                age = _cache_age_seconds(last_sync)
                _new_accts = _accounts_without_cache()
                if age <= _resync_after_seconds() and not _new_accts:
                    print(f"  [CACHE] Cache is {age / 60:.0f} min old: no re-sync needed", flush=True)
                elif not _is_syncing:
                    t = threading.Thread(target=_background_sync, kwargs={"only_labels": (_new_accts if age <= _resync_after_seconds() else None)}, daemon=True)
                    t.start()
                    print(f"  [CACHE] " + (f"No harvest yet for account(s) {', '.join(_new_accts)}" if _new_accts and age <= _resync_after_seconds() else f"Cache is {age / 3600:.1f} h old") + ": background re-sync thread started", flush=True)
                else:
                    print("  [CACHE] Sync already in progress, skipping background sync", flush=True)

                # Version enrichment for cached systems (only when the cache has just been loaded; a memoised answer has no parsed copy)
                if cached_result:
                    try:
                        t2 = threading.Thread(
                            target=_enrich_all_versions,
                            args=(cached_result,),
                            daemon=True
                        )
                        t2.start()
                        print("  [CACHE] Version enrichment thread started for cached data", flush=True)
                    except Exception:
                        pass
                return

            # No cache -- fire background harvest and return 202
            scope_msg = f" ({len(wl_ids)} watchlist(s))" if wl_ids else " (all systems)"
            print(f"  [CACHE] No cached data -- starting background harvest{scope_msg}", flush=True)
            if not _is_syncing:
                t = threading.Thread(target=_background_sync, daemon=True)
                t.start()
            self.send_response(202)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "status": "started",
                "message": "Initial harvest running in background. Poll /api/sync-status for progress.",
                "isSyncing": True,
                "systems": [],
                "watchlists": [],
            }).encode("utf-8"))

        except Exception as e:
            err_str = str(e)
            is_setup_error = err_str.startswith("setup_required:")
            if is_setup_error:
                # Expected first-run condition — no traceback needed
                print(f"  [HARVEST] Setup required: {err_str}", flush=True)
            else:
                import traceback
                traceback.print_exc()
                print(f"  [HARVEST] FAILED: {err_str}", flush=True)

            # On failure, try to serve stale cache if available (skip for setup errors — no cache yet)
            if not is_setup_error:
                try:
                    db = _init_db()
                    try:
                        cached_result, meta = _load_cached(db)
                    finally:
                        db.close()

                    if cached_result:
                        last_sync = meta.get("harvested_at", "unknown")
                        print(f"  [CACHE] Serving stale cache after error (last sync: {last_sync})", flush=True)
                        cached_result["_cache"] = {
                            "hit": True,
                            "stale": True,
                            "lastSync": last_sync,
                            "error": err_str,
                        }
                        res_bytes = json.dumps(cached_result, default=str).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("X-Cache", "STALE")
                        self.send_header("X-Last-Sync", last_sync)
                        self.end_headers()
                        self.wfile.write(res_bytes)
                        return
                except Exception:
                    pass

            # Return structured error — needsSetup flag triggers the UI setup banner
            human_msg = err_str.replace("setup_required: ", "") if is_setup_error else err_str
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "status": "error",
                "message": human_msg,
                "needsSetup": is_setup_error,
                "systems": [],
                "watchlists": []
            }).encode("utf-8"))

    def do_POST(self):
        if not self._gate('POST'):
            return
        if self.path == '/api/app/update':
            self.handle_app_update()
        elif self.path.startswith('/api/harvest'):
            # POST /api/harvest and POST /api/harvest?force=1 both trigger harvest
            self.handle_harvest()
        elif self.path == '/api/backup/create':
            self.handle_backup_create()
        elif self.path.startswith('/api/backup/restore'):
            self.handle_backup_restore()
        elif self.path == '/api/backup/cancel':
            self.handle_backup_cancel()
        elif self.path == '/api/backup/schedule':
            self.handle_backup_schedule_set()
        elif self.path == '/api/backup/delete':
            self.handle_backup_delete()
        elif self.path == '/api/kv':
            self.handle_kv_post()
        elif self.path == '/api/history/timemachine':
            self.handle_time_machine()
        elif self.path == '/api/config':
            self.handle_config_post()
        elif self.path == '/api/advisory-resolutions':
            self.handle_advisory_resolutions(post=True)
        elif self.path.startswith('/api/bulletins'):
            self.handle_bulletins_post()
        elif self.path == '/api/enrich/scan':
            self.handle_enrich_scan()
        elif self.path.startswith('/api/library/') or self.path.split('?')[0] == '/api/app/update-check':
            self.handle_library('POST')
        elif self.path == '/api/auto-harvest/run':
            self.handle_auto_harvest_run()
        elif self.path == '/api/asup/import':
            self.handle_asup_import()
        elif self.path == '/api/asup/associate':
            self.handle_asup_associate()
        elif self.path == '/api/history/trend':
            self.handle_fleet_trend_post()
        elif self.path == '/api/history/changes':
            self.handle_changes()
        elif self.path == '/api/risk/ack':
            self.handle_risk_ack()
        elif self.path == '/api/success-plan/mutate':
            self.handle_success_plan_write()
        elif self.path == '/api/history/annotate':
            self.handle_history_annotate()
        elif self.path == '/api/webhook/test':
            self.handle_webhook_test()
        elif self.path == '/api/tracker/update':
            self.handle_tracker_update()
        elif self.path == '/api/tracker':
            self.handle_tracker_upsert()
        elif self.path == '/api/plan-progress':
            self.handle_plan_progress_create()
        elif self.path.startswith('/api/direct'):
            self.handle_direct('POST')
        elif self.path.startswith('/api/perf/'):
            self.handle_perf('POST')
        elif self.path.split('?')[0].rstrip('/').startswith('/api/aiqperf'):
            self.handle_aiqperf('POST')
        elif self.path.startswith('/api/') or self.path in ('/graphql', '/api/graphql'):
            self.handle_proxy('POST')
        else:
            self.send_error(404, "Not Found")

    def do_DELETE(self):
        if not self._gate('DELETE'):
            return
        if self.path.startswith('/api/asup/imports'):
            self.handle_asup_delete()
        elif self.path.startswith('/api/tracker'):
            self.handle_tracker_delete()
        elif self.path.startswith('/api/plan-progress'):
            self.handle_plan_progress_delete()
        elif self.path.startswith('/api/perf/'):
            self.handle_perf('DELETE')
        elif self.path.split('?')[0].rstrip('/').startswith('/api/aiqperf'):
            self.handle_aiqperf('DELETE')
        else:
            self.send_error(404, "Not Found")

    def do_PUT(self):
        if not self._gate('PUT'):
            return
        if self.path.startswith('/api/'):
            self.handle_proxy('PUT')
        else:
            self.send_error(404, "Not Found")

    # ─────────────────────────────────────────────────────────────────────
    # ASUP Offline Import Handlers
    # ─────────────────────────────────────────────────────────────────────

    def _json_response(self, code, payload):
        """Helper: send JSON response."""
        body = json.dumps(payload, default=str).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            # the browser closed the connection (a reload or a navigation) before the answer was written: nothing to send it to, and not an error of the request
            self.close_connection = True

    def handle_asup_import(self):
        """POST /api/asup/import
        Accepts the ASUP bundle as the raw POST body.
        Headers: X-Filename, X-Customer-Name (optional)
        Returns: { ok, system, coverage, warnings, error, matchInfo }
          matchInfo: { type: 'api_synced'|'asup_import'|'new',
                       existingSystem: {...}|null,
                       existingCustomer: str, existingSite: str }
        """
        if not _ASUP_AVAILABLE:
            self._json_response(503, {"ok": False, "error": "asup_parser.py not found on server"})
            return

        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._json_response(400, {"ok": False, "error": "Empty request body"})
                return
            if content_length > 600 * 1024 * 1024:
                self._json_response(413, {"ok": False, "error": "Bundle too large (600 MB limit)"})
                return

            data_bytes    = self.rfile.read(content_length)
            filename      = self.headers.get("X-Filename", "bundle.7z")
            customer_name = self.headers.get("X-Customer-Name", "").strip()

            print(f"  [ASUP] Import request: {filename} ({len(data_bytes):,} bytes) customer='{customer_name}'", flush=True)

            result = asup_parser.parse_bundle(filename, data_bytes, customer_name)

            match_info = {"type": "new", "existingSystem": None,
                          "existingCustomer": "", "existingSite": "", "existingNotes": ""}

            if result["ok"] and result.get("system"):
                system = result["system"]
                serial = system.get("serialNumber", f"ASUP-{datetime.now(timezone.utc).isoformat()[:10]}")
                now_str = datetime.now(timezone.utc).isoformat()

                db = _init_db()
                try:
                    # ── 1. Check harvest_cache (AIQ-synced systems) ──────────────────
                    cached_row = db.execute(
                        "SELECT result_json FROM harvest_cache WHERE id = 1"
                    ).fetchone()
                    if cached_row:
                        try:
                            cached = json.loads(cached_row[0])
                            for s in cached.get("systems", []):
                                if s.get("serialNumber") == serial:
                                    match_info["type"] = "api_synced"
                                    match_info["existingSystem"] = {
                                        "serialNumber":  s.get("serialNumber"),
                                        "systemName":    s.get("systemName") or s.get("clusterName"),
                                        "customerName":  s.get("customerName"),
                                        "platform":      s.get("platform"),
                                        "osVersion":     s.get("osVersion"),
                                        "clusterRawCapacityTB": s.get("clusterRawCapacityTB"),
                                    }
                                    match_info["existingCustomer"] = s.get("customerName") or ""
                                    print(f"  [ASUP] Matched serial {serial} -> AIQ system '{s.get('systemName')}'", flush=True)
                                    break
                        except Exception as me:
                            print(f"  [ASUP] harvest_cache search error: {me}", flush=True)

                    # ── 2. Check asup_imports (previous offline imports) ─────────────
                    if match_info["type"] == "new":
                        prev_row = db.execute(
                            "SELECT customer_name, site_name, notes FROM asup_imports WHERE serial_number = ?",
                            (serial,)
                        ).fetchone()
                        if prev_row:
                            match_info["type"] = "asup_import"
                            match_info["existingCustomer"] = prev_row[0] or ""
                            match_info["existingSite"]     = prev_row[1] or ""
                            match_info["existingNotes"]    = prev_row[2] or ""
                            print(f"  [ASUP] Matched serial {serial} -> previous ASUP import", flush=True)

                    # ── 3. Persist / update asup_imports ────────────────────────────
                    # Preserve existing customer/site/notes if not overriding
                    existing_assoc = db.execute(
                        "SELECT customer_name, site_name, notes FROM asup_imports WHERE serial_number = ?",
                        (serial,)
                    ).fetchone()
                    resolved_customer = (customer_name or
                                         (existing_assoc[0] if existing_assoc else None) or
                                         match_info["existingCustomer"] or
                                         system.get("customerName") or "")

                    db.execute("""
                        INSERT INTO asup_imports
                          (serial_number, system_json, coverage_json, customer_name,
                           site_name, notes, filename, imported_at, matched_serial, match_type)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(serial_number) DO UPDATE SET
                          system_json   = excluded.system_json,
                          coverage_json = excluded.coverage_json,
                          filename      = excluded.filename,
                          imported_at   = excluded.imported_at,
                          matched_serial = excluded.matched_serial,
                          match_type    = excluded.match_type
                    """, (
                        serial,
                        json.dumps(system, default=str),
                        json.dumps(result.get("coverage", {}), default=str),
                        resolved_customer,
                        existing_assoc[1] if existing_assoc else "",
                        existing_assoc[2] if existing_assoc else "",
                        filename,
                        now_str,
                        serial if match_info["type"] == "api_synced" else "",
                        match_info["type"],
                    ))
                    db.commit()
                    system["customerName"] = resolved_customer
                    print(f"  [ASUP] Persisted: serial={serial}, match={match_info['type']}, customer={resolved_customer}", flush=True)

                finally:
                    db.close()

            result["matchInfo"] = match_info
            self._json_response(200 if result["ok"] else 422, result)

        except Exception as e:
            print(f"  [ASUP] Import error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e), "system": None,
                                      "coverage": {}, "warnings": [], "matchInfo": {}})

    def handle_system_history(self):
        """GET /api/history/<serialNumber>[?days=400] — dated trend snapshots
        for one system (week/month/quarter/year-over-year comparison)."""
        try:
            from urllib.parse import urlparse, parse_qs, unquote
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            serial = unquote(parsed.path[len('/api/history/'):].strip('/'))
            days = int((params.get('days') or ['36500'])[0])
            if not serial:
                self._json_response(400, {"ok": False, "error": "serial number required"})
                return
            db = _init_db()
            try:
                history = _get_system_history(db, serial, days=days)
            finally:
                db.close()
            self._json_response(200, {"ok": True, "serialNumber": serial, "history": history, "count": len(history)})
        except Exception as e:
            print(f"  [HISTORY] Error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e), "history": []})

    def handle_raw_browse(self):
        """GET /api/raw/systems?q=&limit=&offset=   the systems (and the account-level entry) in the raw capture
           GET /api/raw/system?serial=              the fields of one system with their latest values ('' for the account-level queries)
           GET /api/raw/history?serial=&field=      every stored version of one field
           GET /api/raw/export?serial=              one system's latest values as a JSON file. Administrators only: the capture holds everything Active IQ publishes."""
        try:
            if (getattr(self, '_user', None) or {}).get('role') == 'viewer':
                self._json_response(403, {"ok": False, "error": "Only an administrator can browse the raw capture"})
                return
            from urllib.parse import urlparse, parse_qs
            import zlib
            if str(SCRIPT_DIR / "tools") not in sys.path:
                sys.path.insert(0, str(SCRIPT_DIR / "tools"))
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
            what = u.path.rsplit('/', 1)[-1]
            db = _init_db()
            try:
                import aiq_raw_capture as _rc
                _rc.init_db(db)

                def unz(b):
                    return json.loads(zlib.decompress(b).decode('utf-8'))
                if what == 'systems':
                    limit = max(1, min(500, int(q.get('limit') or 100)))
                    offset = max(0, int(q.get('offset') or 0))
                    needle = (q.get('q') or '').strip().lower()
                    rows = db.execute("SELECT serial_number, MAX(typename), COUNT(*), MAX(last_seen), SUM(LENGTH(data_z)) FROM aiq_raw WHERE is_latest=1 GROUP BY serial_number ORDER BY serial_number").fetchall()
                    names = {}
                    for sn, z in db.execute("SELECT serial_number, data_z FROM aiq_raw WHERE is_latest=1 AND (field='_scalars' OR field LIKE '_scalars.%')"):
                        try:
                            d = unz(z)
                        except Exception:
                            continue
                        _nm = str(d.get('hostName') or d.get('gridName') or d.get('name') or d.get('systemName') or '')
                        if _nm or sn not in names:
                            names[sn] = (_nm, '')
                    found = set()
                    if needle:      # any stored value: scan the latest values (a few seconds on a large capture)
                        nb = needle.encode('utf-8')
                        for sn, z in db.execute("SELECT serial_number, data_z FROM aiq_raw WHERE is_latest=1"):
                            if sn not in found and nb in zlib.decompress(z).lower():
                                found.add(sn)
                    out = []
                    for sn, tn, n, last, size in rows:
                        nm, blob = names.get(sn, ('', ''))
                        if needle and needle not in sn.lower() and needle not in (tn or '').lower() and needle not in nm.lower() and sn not in found:
                            continue
                        out.append({"serial": sn, "type": tn or ("account-level queries" if sn == '' else ''), "name": nm, "fields": n, "lastSeen": last, "bytes": size})
                    self._json_response(200, {"ok": True, "total": len(out), "systems": out[offset:offset + limit]})
                elif what == 'system':
                    sn = q.get('serial', '')
                    fields = []
                    for f, tn, z, first, last, vers in db.execute(
                            "SELECT a.field, a.typename, a.data_z, a.first_seen, a.last_seen, (SELECT COUNT(*) FROM aiq_raw b WHERE b.account_id=a.account_id AND b.serial_number=a.serial_number AND b.field=a.field) "
                            "FROM aiq_raw a WHERE a.serial_number=? AND a.is_latest=1 ORDER BY a.field", (sn,)).fetchall():
                        raw = zlib.decompress(z)
                        big = len(raw) > 400000
                        fields.append({"field": f, "type": tn, "bytes": len(raw), "versions": vers, "firstSeen": first, "lastSeen": last, "data": None if big else json.loads(raw.decode('utf-8')), "tooBig": big})
                    self._json_response(200, {"ok": True, "serial": sn, "fields": fields})
                elif what == 'history':
                    rows = db.execute("SELECT content_hash, first_seen, last_seen, is_latest, data_z FROM aiq_raw WHERE serial_number=? AND field=? ORDER BY first_seen DESC, last_seen DESC", (q.get('serial', ''), q.get('field', ''))).fetchall()
                    self._json_response(200, {"ok": True, "versions": [{"hash": h[:10], "firstSeen": a, "lastSeen": b, "latest": bool(c), "data": unz(z)} for h, a, b, c, z in rows[:50]]})
                elif what == 'export':
                    sn = q.get('serial', '')
                    doc = {f: unz(z) for f, z in db.execute("SELECT field, data_z FROM aiq_raw WHERE serial_number=? AND is_latest=1 ORDER BY field", (sn,))}
                    body = json.dumps({"serial": sn, "exported": datetime.now(timezone.utc).isoformat(), "fields": doc}, indent=1).encode('utf-8')
                    name = re.sub(r'[^A-Za-z0-9._-]', '_', sn or 'account-level') + '.json'
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.send_header('Content-Disposition', f'attachment; filename="raw-{name}"')
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self._json_response(404, {"ok": False, "error": "Unknown request"})
            finally:
                db.close()
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_raw_status(self):
        """GET /api/raw/status: what the raw capture of published Active IQ fields holds (rows, systems, size, the last runs)."""
        try:
            if str(SCRIPT_DIR / "tools") not in sys.path:
                sys.path.insert(0, str(SCRIPT_DIR / "tools"))
            import aiq_raw_capture as rc
            db = _init_db()
            try:
                try:
                    import aiq_schema_watch as _sw
                    _rep = json.loads((DATA_ROOT / "data" / "aiq_schema_report.json").read_text(encoding="utf-8")) if (DATA_ROOT / "data" / "aiq_schema_report.json").exists() else {}
                    _schema = {"lines": _sw.summary(_rep), "opportunities": [{"title": o["title"], "improves": o["improves"], "status": o["status"], "open": o["open"]} for o in _rep.get("opportunities", [])]} if _rep else None
                except Exception:
                    _schema = None
                self._json_response(200, {"ok": True, "enabled": rc.enabled(), "schema": _schema, **rc.status(db)})
            finally:
                db.close()
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_architecture(self):
        """GET /api/architecture?customer=<exact account name>[&customer=...]: the architecture model of one customer (tools/architecture_model.py),
        read from the stored snapshots and raw cache. Every link and grouping carries its evidence; nothing is asked from Active IQ."""
        try:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            names = [n for n in qs.get("customer", []) if n.strip()]
            if not names:
                return self._json_response(400, {"ok": False, "error": "customer is required"})
            import architecture_model
            entries = []
            try:   # systems collected directly give the system's own answers (SnapMirror relationships, peers, volume names); none configured is normal
                import direct_bridge
                entries = direct_bridge.fleet(_direct_ctx().store)
            except Exception as _de:
                print(f"  [ARCH] direct data not used: {_de}", flush=True)
            model = architecture_model.build_model(str(DB_PATH), names, entries)
            if model.get("error"):
                return self._json_response(404, {"ok": False, "error": model["error"]})
            self._json_response(200, {"ok": True, "model": model})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_history_dates(self):
        """GET /api/history/dates: the days a snapshot exists (Time Machine date picker)."""
        try:
            db = _init_db()
            try:
                dates = _snapshot_dates(db)
            finally:
                db.close()
            self._json_response(200, {"ok": True, "dates": dates})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e), "dates": []})

    def handle_time_machine(self):
        """POST /api/history/timemachine {from: 'YYYY-MM-DD', to?: 'YYYY-MM-DD', serials: [...]}: the scope now against the state on an earlier day (_time_machine)."""
        try:
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
            frm = str(body.get('from') or '')
            if not re.match(r'^\d{4}-\d{2}-\d{2}$', frm):
                self._json_response(400, {"ok": False, "error": "from must be a date, YYYY-MM-DD"})
                return
            to = str(body.get('to') or '') or None
            if to and not re.match(r'^\d{4}-\d{2}-\d{2}$', to):
                self._json_response(400, {"ok": False, "error": "to must be a date, YYYY-MM-DD"})
                return
            db = _init_db()
            try:
                res = _time_machine(db, frm, to, serials=body.get('serials') or [])
            finally:
                db.close()
            self._json_response(200, res)
        except Exception as e:
            print(f"  [HISTORY] Time Machine error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def _backup_admin_only(self):
        if (getattr(self, '_user', None) or {}).get('role') == 'viewer':
            self._json_response(403, {"ok": False, "error": "Only an administrator can make or restore backups"})
            return False
        return True

    def handle_backup_status(self):
        """GET /api/backup/status: the backups kept on this machine, what a new one would hold, and a restore waiting for the next start."""
        try:
            if not self._backup_admin_only():
                return
            self._json_response(200, {"ok": True, "version": _app_version(), "backups": _bk.list_backups(DATA_ROOT), "estimate": _bk.estimate(DATA_ROOT, SCRIPT_DIR),
                                      "pending": _bk.pending(DATA_ROOT), "lastRestore": _RESTORE_RESULT, "schedule": _bk.schedule_load(DATA_ROOT), "passphraseEnv": _bk.PASSPHRASE_ENV, "passphraseEnvSet": bool(os.environ.get(_bk.PASSPHRASE_ENV)), "folder": str(DATA_ROOT / _bk.BACKUP_DIR)})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_backup_create(self):
        """POST /api/backup/create: write a full backup to the backups folder; the page then downloads it."""
        try:
            if not self._backup_admin_only():
                return
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length).decode('utf-8') or '{}') if length else {}
            res = _bk.create(DATA_ROOT, SCRIPT_DIR, app_version=_app_version(), passphrase=str(body.get('passphrase') or ''))
            self._json_response(200, {"ok": True, **res})
        except Exception as e:
            print(f"  [BACKUP] failed: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_backup_download(self):
        """GET /api/backup/download?name=autotam-backup-....zip: a backup from the backups folder."""
        try:
            if not self._backup_admin_only():
                return
            from urllib.parse import urlparse, parse_qs
            name = (parse_qs(urlparse(self.path).query).get('name') or [''])[0]
            p = DATA_ROOT / _bk.BACKUP_DIR / name
            if not re.match(r'^[A-Za-z0-9._-]+\.zip(\.enc)?$', name) or not p.is_file():
                self._json_response(404, {"ok": False, "error": "No such backup"})
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream' if name.endswith('.enc') else 'application/zip')
            self.send_header('Content-Length', str(p.stat().st_size))
            self.send_header('Content-Disposition', f'attachment; filename="{name}"')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            with open(p, 'rb') as fh:
                shutil.copyfileobj(fh, self.wfile, 1 << 20)
        except Exception as e:
            print(f"  [BACKUP] download failed: {e}", flush=True)

    def handle_backup_restore(self):
        """POST /api/backup/restore[?force=1]: the body is a backup file. It is checked and staged; it is applied at the next start of AutoTAM."""
        tmp = None
        try:
            if not self._backup_admin_only():
                return
            length = int(self.headers.get('Content-Length') or 0)
            if length <= 0 or length > 8 * 1024 ** 3:
                self._json_response(400, {"ok": False, "error": "No backup file was sent"})
                return
            force = 'force=1' in self.path
            fd, tmp = tempfile.mkstemp(prefix='autotam-upload-', suffix='.zip', dir=str(DATA_ROOT))
            with os.fdopen(fd, 'wb') as out:
                left = length
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    out.write(chunk)
                    left -= len(chunk)
            if left:
                raise _bk.RestoreError("The upload was cut short.")
            info = _bk.stage(tmp, DATA_ROOT, _app_version(), force, passphrase=self.headers.get('X-Backup-Passphrase') or '')
            tmp = None
            self._json_response(200, {"ok": True, "info": info, "restartNeeded": True})
        except _bk.RestoreError as e:
            self._json_response(400, {"ok": False, "error": str(e)})
        except Exception as e:
            print(f"  [BACKUP] restore staging failed: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def handle_backup_schedule_get(self):
        """GET /api/backup/schedule: the schedule (on or off, every N days, how many to keep, encrypted or not) and what the last run did."""
        if not self._backup_admin_only():
            return
        self._json_response(200, {"ok": True, "schedule": _bk.schedule_load(DATA_ROOT), "passphraseEnv": _bk.PASSPHRASE_ENV, "passphraseEnvSet": bool(os.environ.get(_bk.PASSPHRASE_ENV))})

    def handle_backup_schedule_set(self):
        """POST /api/backup/schedule {enabled, everyDays, keep, encrypt, runNow}: save the schedule; runNow makes one scheduled backup at once."""
        try:
            if not self._backup_admin_only():
                return
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length).decode('utf-8') or '{}') if length else {}
            cfg = _bk.schedule_save(DATA_ROOT, body)
            if body.get('runNow'):
                _bk.run_if_due(DATA_ROOT, SCRIPT_DIR, _app_version(), force=True)
                cfg = _bk.schedule_load(DATA_ROOT)
            self._json_response(200, {"ok": True, "schedule": cfg})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_backup_cancel(self):
        """POST /api/backup/cancel: drop a staged restore."""
        if not self._backup_admin_only():
            return
        _bk.cancel_pending(DATA_ROOT)
        self._json_response(200, {"ok": True})

    def handle_backup_delete(self):
        """POST /api/backup/delete {name}: remove one backup from the backups folder."""
        try:
            if not self._backup_admin_only():
                return
            length = int(self.headers.get('Content-Length') or 0)
            name = str((json.loads(self.rfile.read(length).decode('utf-8') or '{}')).get('name') or '')
            p = DATA_ROOT / _bk.BACKUP_DIR / name
            if not re.match(r'^[A-Za-z0-9._-]+\.zip(\.enc)?$', name) or not p.is_file():
                self._json_response(404, {"ok": False, "error": "No such backup"})
                return
            p.unlink()
            self._json_response(200, {"ok": True})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_kv_get(self):
        """GET /api/kv: the browser state kept in the database (custom subgroups, saved filters, ...)."""
        try:
            import state_store as _ss
            db = _init_db()
            try:
                items = _ss.kv_all(db)
            finally:
                db.close()
            self._json_response(200, {"ok": True, "items": items})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e), "items": {}})

    def handle_kv_post(self):
        """POST /api/kv {key, value} or {items: {key: value}}: store browser state in the database. An empty value deletes the key."""
        try:
            import state_store as _ss
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
            items = body.get('items') if isinstance(body.get('items'), dict) else ({body['key']: body.get('value', '')} if 'key' in body else {})
            db = _init_db()
            try:
                stored = [k for k, v in items.items() if _ss.kv_set(db, k, v)]
            finally:
                db.close()
            self._json_response(200, {"ok": True, "stored": stored, "refused": [k for k in items if k not in stored]})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_fleet_trend_post(self):
        """POST /api/history/trend {days, serials:[...]} -- trend for an arbitrary
        set of systems (a watchlist or custom group), which have no snapshot column."""
        try:
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
            days = int(body.get('days') or 90)
            serials = body.get('serials') or []
            db = _init_db()
            try:
                trend = _get_fleet_trend(db, days=days, serials=serials)
                windows = _get_trend_windows(db, serials=serials)
            finally:
                db.close()
            self._json_response(200, {"ok": True, "trend": trend, "windows": windows, "count": len(trend)})
        except Exception as e:
            print(f"  [HISTORY] Trend (scoped) error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e), "trend": []})

    def handle_risk_ack(self):
        """POST /api/risk/ack: acknowledge or withdraw a risk on a list of systems (see _ack_run). Administrators only (not in the viewer allow-list)."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            res = _ack_run(body)
            self._json_response(200 if res.get("ok") or res.get("results") else 400, res)
        except Exception as e:
            print(f"  [ACK] error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_success_plan_write(self):
        """POST /api/success-plan/mutate: a Success Plan write made with the owning account's saved token (see _sp_mutate). Administrators only."""
        try:
            if (getattr(self, '_user', None) or {}).get('role') == 'viewer':
                self._json_response(403, {"ok": False, "error": "Viewers cannot write to Active IQ"}); return
            length = int(self.headers.get("Content-Length") or 0)
            if length > 2_000_000:
                self._json_response(413, {"ok": False, "error": "request too large"}); return
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            self._json_response(200, _sp_mutate(body))
        except Exception as e:
            print(f"  [SUCCESS-PLAN] error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_risk_ack_log(self):
        """GET /api/risk/ack-log: what has been acknowledged or withdrawn from AutoTAM, newest first."""
        try:
            db = _init_db()
            try:
                _ack_log_table(db)
                rows = db.execute("SELECT id, created_at, who, account_label, risk_id, risk_title, serials_json, acknowledged, justification, comments, expiry, status, message, updated_count, error, dry_run "
                                  "FROM risk_ack_log WHERE dry_run = 0 ORDER BY id DESC LIMIT 100").fetchall()
            finally:
                db.close()
            cols = ["id", "createdAt", "who", "account", "riskId", "riskTitle", "serials", "acknowledged", "justification", "comments", "expiry", "status", "message", "updated", "error", "dryRun"]
            items = []
            for r in rows:
                it = dict(zip(cols, r)); it["serials"] = json.loads(it["serials"] or "[]"); it["acknowledged"] = bool(it["acknowledged"]); items.append(it)
            self._json_response(200, {"ok": True, "items": items})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_doctor(self):
        """GET /api/doctor[?exchange=1]: the connection check (see _doctor_run). Administrators only (it is not in the viewer allow-list)."""
        try:
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            self._json_response(200, _doctor_run(test_tokens=(q.get("exchange") or ["0"])[0] == "1"))
        except Exception as e:
            print(f"  [DOCTOR] error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_changes(self):
        """GET /api/history/changes?days=30[&customer=Name] and POST {days, serials:[...]}: the itemised comparison from _changes_between()."""
        try:
            if self.command == 'POST':
                length = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
                days, customer, serials = int(body.get('days') or 30), None, body.get('serials') or []
            else:
                from urllib.parse import urlparse, parse_qs
                params = parse_qs(urlparse(self.path).query)
                days, customer, serials = int((params.get('days') or ['30'])[0]), (params.get('customer') or [None])[0], None
            db = _init_db()
            try:
                res = _changes_between(db, days=days, customer_name=customer, serials=serials)
            finally:
                db.close()
            self._json_response(200, res)
        except Exception as e:
            print(f"  [HISTORY] Changes error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_fleet_trend(self):
        """GET /api/history/trend?days=90[&customer=Name] — fleet-wide or
        one-customer daily trend (total critical/high risks, open critical
        cases, systems captured) built from the same system_snapshots data
        already captured on every harvest."""
        try:
            from urllib.parse import urlparse, parse_qs
            params = parse_qs(urlparse(self.path).query)
            days = int((params.get('days') or ['90'])[0])
            customer = (params.get('customer') or [None])[0]
            db = _init_db()
            try:
                trend = _get_fleet_trend(db, days=days, customer_name=customer)
                windows = _get_trend_windows(db, customer_name=customer)
            finally:
                db.close()
            self._json_response(200, {"ok": True, "trend": trend, "windows": windows, "count": len(trend)})
        except Exception as e:
            print(f"  [HISTORY] Trend error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e), "trend": []})

    def handle_history_annotate(self):
        """POST /api/history/annotate
        Body: { entries: [{ serialNumber, adoptionScorePct }, ...] }

        Adoption score is a derived value computed by a checklist formula
        that lives client-side (computeFeatureAdoptionScore() in app.js) --
        deliberately NOT duplicated in Python, since this codebase already
        had a real bug once (three different health-grade formulas giving
        the same account different letter grades depending on which
        deliverable was opened). Rather than re-derive the score here from
        raw fields and risk a second divergent formula, the client computes
        it once and annotates it onto TODAY's already-captured snapshot row.
        Only updates a row that already exists (created by the day's
        harvest) -- never creates a new snapshot from this endpoint, so a
        client bug here can't fabricate history that didn't happen.
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            entries = body.get("entries") or []
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            db = _init_db()
            updated = 0
            try:
                for e in entries:
                    serial = (e.get("serialNumber") or "").strip()
                    pct = e.get("adoptionScorePct")
                    if not serial or pct is None:
                        continue
                    row = db.execute(
                        "SELECT snapshot_json FROM system_snapshots WHERE serial_number = ? AND snapshot_date = ?",
                        (serial, today)
                    ).fetchone()
                    if not row:
                        continue
                    try:
                        snap = json.loads(row[0])
                    except Exception:
                        continue
                    snap["adoptionScorePct"] = pct
                    db.execute(
                        "UPDATE system_snapshots SET snapshot_json = ? WHERE serial_number = ? AND snapshot_date = ?",
                        (json.dumps(snap), serial, today)
                    )
                    updated += 1
                db.commit()
            finally:
                db.close()
            self._json_response(200, {"ok": True, "updated": updated})
        except Exception as e:
            print(f"  [HISTORY] Annotate error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_asup_list(self):
        """GET /api/asup/imports — return list of all imported ASUP systems."""
        try:
            db = _init_db()
            try:
                rows = db.execute(
                    "SELECT serial_number, system_json, coverage_json, customer_name, site_name, notes, filename, imported_at, matched_serial, match_type FROM asup_imports ORDER BY imported_at DESC"
                ).fetchall()
            finally:
                db.close()

            imports = []
            for row in rows:
                try:
                    system   = json.loads(row[1])
                    coverage = json.loads(row[2])
                    imports.append({
                        "serialNumber":  row[0],
                        "customerName":  row[3],
                        "siteName":      row[4] or "",
                        "notes":         row[5] or "",
                        "filename":      row[6],
                        "importedAt":    row[7],
                        "matchedSerial": row[8] or "",
                        "matchType":     row[9] or "new",
                        "system":        system,
                        "coverage":      coverage,
                    })
                except Exception:
                    pass

            self._json_response(200, {"ok": True, "imports": imports, "count": len(imports)})

        except Exception as e:
            print(f"  [ASUP] List error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e), "imports": []})

    def handle_asup_associate(self):
        """POST /api/asup/associate
        Body: { serial, customerName, siteName, notes }
        Updates asup_imports with the association details.
        If the serial matches an AIQ-synced system (match_type='api_synced'),
        also patches the harvest_cache result_json to update that system's
        customerName, siteName, and notes fields.
        Returns: { ok, serial, matchType, merged }
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            serial        = (body.get("serial") or "").strip()
            customer_name = (body.get("customerName") or "").strip()
            site_name     = (body.get("siteName") or "").strip()
            notes         = (body.get("notes") or "").strip()

            if not serial:
                self._json_response(400, {"ok": False, "error": "serial required"})
                return

            db = _init_db()
            merged_into_harvest = False
            try:
                # Update asup_imports association
                db.execute("""
                    UPDATE asup_imports
                    SET customer_name = ?, site_name = ?, notes = ?
                    WHERE serial_number = ?
                """, (customer_name, site_name, notes, serial))

                # Also update the system_json inside asup_imports to reflect the new customer
                row = db.execute(
                    "SELECT system_json, match_type FROM asup_imports WHERE serial_number = ?", (serial,)
                ).fetchone()
                if row:
                    try:
                        sys_dict = json.loads(row[0])
                        sys_dict["customerName"] = customer_name
                        sys_dict["_siteName"]    = site_name
                        sys_dict["_notes"]       = notes
                        db.execute(
                            "UPDATE asup_imports SET system_json = ? WHERE serial_number = ?",
                            (json.dumps(sys_dict, default=str), serial)
                        )
                    except Exception:
                        pass
                    match_type = row[1] or "new"

                    # If this serial is matched to an AIQ-synced system, patch harvest_cache too
                    if match_type == "api_synced":
                        cached_row = db.execute(
                            "SELECT result_json FROM harvest_cache WHERE id = 1"
                        ).fetchone()
                        if cached_row:
                            try:
                                cached = json.loads(cached_row[0])
                                changed = False
                                for s in cached.get("systems", []):
                                    if s.get("serialNumber") == serial:
                                        # Patch with ASUP-provided data — fill nulls only for critical fields
                                        asup_sys = sys_dict
                                        for field in ["osVersion", "platform", "nodeCount",
                                                       "clusterRawCapacityTB", "clusterUsableCapacityTB",
                                                       "clusterPhysicalUsedTB", "isHAConfigured",
                                                       "snapMirrorCount", "asupStatus", "asupTransport"]:
                                            if (s.get(field) is None or s.get(field) == "") and asup_sys.get(field) is not None:
                                                s[field] = asup_sys[field]
                                        # Always update customer/site from association
                                        if customer_name:
                                            s["customerName"] = customer_name
                                        s["_asupImported"]  = True
                                        s["_asupFilename"]  = asup_sys.get("_asupFilename", "")
                                        s["_asupImportedAt"]= asup_sys.get("_importedAt", "")
                                        s["_siteName"]      = site_name
                                        s["_notes"]         = notes
                                        changed = True
                                        break
                                if changed:
                                    db.execute(
                                        "UPDATE harvest_cache SET result_json = ? WHERE id = 1",
                                        (json.dumps(cached, default=str),)
                                    )
                                    merged_into_harvest = True
                                    print(f"  [ASUP] Merged serial {serial} into harvest_cache", flush=True)
                            except Exception as me:
                                print(f"  [ASUP] harvest_cache merge error: {me}", flush=True)

                db.commit()
                print(f"  [ASUP] Association saved: serial={serial}, customer={customer_name}, site={site_name}", flush=True)

            finally:
                db.close()

            self._json_response(200, {
                "ok": True, "serial": serial,
                "customerName": customer_name, "siteName": site_name,
                "merged": merged_into_harvest,
            })

        except Exception as e:
            print(f"  [ASUP] Associate error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_asup_customers(self):
        """GET /api/asup/customers — return unique customer names and sites for dropdowns."""
        try:
            customers = set()
            sites     = set()
            db = _init_db()
            try:
                # From harvest_cache
                cached_row = db.execute("SELECT result_json FROM harvest_cache WHERE id = 1").fetchone()
                if cached_row:
                    try:
                        for s in json.loads(cached_row[0]).get("systems", []):
                            c = s.get("customerName") or ""
                            if c: customers.add(c)
                    except Exception:
                        pass
                # From asup_imports
                for row in db.execute("SELECT customer_name, site_name FROM asup_imports").fetchall():
                    if row[0]: customers.add(row[0])
                    if row[1]: sites.add(row[1])
            finally:
                db.close()

            self._json_response(200, {
                "ok": True,
                "customers": sorted(customers),
                "sites":     sorted(sites),
            })
        except Exception as e:
            self._json_response(500, {"ok": False, "error": str(e), "customers": [], "sites": []})

    def handle_advisory_resolutions(self, post=False):
        """GET /api/advisory-resolutions  -> every cached advisory resolution + how many are still being fetched.
        POST /api/advisory-resolutions {ids:[...]} queues the advisories not yet cached, then returns the same."""
        idx = None
        cves = []
        if post:
            try:
                n = min(int(self.headers.get('Content-Length') or 0), 900000)
                body = json.loads(self.rfile.read(n).decode('utf-8', errors='replace') or '{}') if n else {}
            except Exception:
                body = {}
            ids = list(body.get('ids') or [])
            cves = [str(c).upper() for c in (body.get('cves') or [])][:5000]
            idx = _adv_index_get()
            if idx:
                for c in cves:
                    ids.extend(idx['byCve'].get(c, [])[-3:])
            pending = adv_res_request(ids)
        else:
            with _ADV_RES_LOCK:
                pending = len(_ADV_RES_INFLIGHT)
        store = _adv_res_load()
        with _ADV_RES_LOCK:
            out = {k: v for k, v in store.items() if not v.get('error')}
            missing = sorted(k for k, v in store.items() if v.get('error') == 'not found')
        if post and pending == 0:
            _adv_res_save()
        by_cve, no_adv = {}, []
        if post and idx:
            for c in cves:
                if c in idx['byCve']: by_cve[c] = idx['byCve'][c]
                else: no_adv.append(c)
        self._send_json(200, {'resolutions': out, 'pending': pending, 'notFound': missing, 'rules': _resolution_rules(),
                              'byCve': by_cve, 'cveNotAtNetApp': no_adv, 'indexReady': bool(idx) if post else None})

    def handle_knowledge_base_get(self):
        """GET /api/knowledge-base — Return the full knowledge base for enrichment mapping."""
        global _enrichment_scheduler
        kb = {'version': 1, 'articles': [], 'lastUpdated': None, 'articleCount': 0}
        if KNOWLEDGE_PATH.exists():
            try:
                kb = json.loads(KNOWLEDGE_PATH.read_text(encoding='utf-8'))
            except Exception:
                pass
        # Also include CISA KEV data if available
        kev_cve_set = set()
        if KEV_PATH.exists():
            try:
                kev_data = json.loads(KEV_PATH.read_text(encoding='utf-8'))
                for v in kev_data.get('vulnerabilities', []):
                    cve_id = (v.get('cveID') or '').upper()
                    if cve_id:
                        kev_cve_set.add(cve_id)
            except Exception:
                pass
        # Include bulletin summary counts by category
        bulletin_summary = {}
        psirt_cve_set = set()
        if BULLETINS_PATH.exists():
            try:
                bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
                for b in bdata.get('bulletins', []):
                    # One odd row (a known-bug entry with "cve": null, a missing severity) used to raise here and end the loop after the first
                    # few rows, so the KEV count and the severity summary came out empty with no error. Each row is handled on its own.
                    try:
                        cat = str(b.get('severity') or 'unknown').lower()
                        bulletin_summary[cat] = bulletin_summary.get(cat, 0) + 1
                        # Collect all CVE IDs from PSIRT bulletins
                        for cve_id in (b.get('cve') or []):
                            if isinstance(cve_id, str) and cve_id:
                                psirt_cve_set.add(cve_id.upper())
                    except Exception:
                        continue
            except Exception:
                pass
        # kevCount = only PSIRT CVEs that appear in the CISA KEV catalog
        # (i.e. NetApp advisories for actively exploited vulnerabilities)
        kev_overlap = psirt_cve_set & kev_cve_set
        response = {
            'articles': kb.get('articles', []),
            'articleCount': kb.get('articleCount', len(kb.get('articles', []))),
            'lastUpdated': kb.get('lastUpdated'),
            'kevCount': len(kev_overlap),
            'kevCatalogSize': len(kev_cve_set),
            'bulletinSummary': bulletin_summary,
        }
        body = json.dumps(response, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_eoa_database_get(self):
        """GET /api/eoa-database — Return the EOA platform database."""
        eoa_path = os.path.join(os.path.dirname(__file__), 'data', 'eoa_database.json')
        try:
            with open(eoa_path, 'r', encoding='utf-8') as f:
                data = f.read()
            try:   # dates Active IQ reported per model at harvest (data/model_lifecycle.json, local): reference for directly collected systems
                _d = json.loads(data)
                _ml = json.load(open(os.path.join(os.path.dirname(__file__), 'data', 'model_lifecycle.json'), 'r', encoding='utf-8'))
                _dates = _d.setdefault('dates', {})
                for _k, _v in (_ml.get('platforms') or {}).items():
                    if _k not in _dates:
                        _dates[_k] = {'eoaDate': _v.get('eoa', ''), 'eosDate': _v.get('eos', ''), 'replacement': '', 'learned': True}
                _d['shelfDates'] = _ml.get('shelves') or {}
                data = json.dumps(_d)
            except Exception:
                pass
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(data.encode('utf-8'))
        except FileNotFoundError:
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(b'{"platforms":[],"dates":{},"switches":[]}')
        except Exception as e:
            self.send_response(500)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(json.dumps({'error': str(e)}).encode('utf-8'))

    def handle_upgrade_checks_get(self):
        """GET /api/upgrade-checks: release-bound pre- and post-upgrade checks written from the public ONTAP upgrade pages (data/upgrade_checks.json)."""
        path = os.path.join(os.path.dirname(__file__), 'data', 'upgrade_checks.json')
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = f.read()
        except OSError:
            data = '{"checks":[]}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(data.encode('utf-8'))

    def handle_page_links_get(self):
        """GET /api/page-links: exact-id links (knowledge-base and technical-report ids) to the public NetApp page that carries the id, built by tools/page_links.py."""
        path = os.path.join(os.path.dirname(__file__), 'data', 'page_links.json')
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = f.read()
        except OSError:
            data = '{"kb":{},"tr":{}}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(data.encode('utf-8'))

    def handle_ems_events_get(self):
        """GET /api/ems-events — the ONTAP EMS event table (severity, commands named, documenting page) built from the public EMS reference by tools/ems_reference.py."""
        path = os.path.join(os.path.dirname(__file__), 'data', 'ems_events.json')
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = f.read()
        except OSError:
            data = '{"events":{}}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(data.encode('utf-8'))

    def handle_imt_interop_get(self):
        """GET /api/imt-interop — Return the IMT interoperability matrix."""
        imt_path = os.path.join(os.path.dirname(__file__), 'data', 'imt_interop.json')
        try:
            with open(imt_path, 'r', encoding='utf-8') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(data.encode('utf-8'))
        except FileNotFoundError:
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(b'{}')
        except Exception as e:
            self.send_response(500)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(json.dumps({'error': str(e)}).encode('utf-8'))

    def handle_reference_status_get(self):
        """GET /api/reference-library/status — Return freshness of all reference data files."""
        data_dir = os.path.join(os.path.dirname(__file__), 'data')
        status = {}
        for fname in ['firmware_baselines.json', 'security_bulletins.json', 'knowledge_base.json',
                      'eoa_database.json', 'imt_interop.json', 'cisa_kev.json']:
            fpath = os.path.join(data_dir, fname)
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    fdata = json.load(f)
                last_updated = fdata.get('_lastUpdated') or fdata.get('lastUpdated') or 'unknown'
                status[fname] = {'lastUpdated': last_updated, 'exists': True}
            except FileNotFoundError:
                status[fname] = {'lastUpdated': None, 'exists': False}
            except Exception:
                status[fname] = {'lastUpdated': 'error', 'exists': True}
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        pass  # same-origin only
        self.end_headers()
        self.wfile.write(json.dumps(status, indent=2).encode('utf-8'))

    def handle_enrich_status(self):
        """GET /api/enrich/status — Return enrichment scanner status."""
        global _enrichment_scheduler
        if _enrichment_scheduler:
            status = _enrichment_scheduler.status()
        else:
            status = {'enabled': False, 'lastScan': None, 'isRunning': False}
        res = json.dumps(status).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(res)

    def handle_direct(self, method):
        """Direct collection (Pure Storage arrays; NetApp ONTAP, E-Series and StorageGRID read through their own APIs). Administrators only: the role check
        refuses viewers for every path it does not list. All logic is in tools/direct_api.py. Secrets go in and never come out."""
        if (getattr(self, '_user', None) or {}).get('role') != 'admin':
            self._send_json(403, {'error': 'Administrators only'}); return
        parsed = urllib.parse.urlsplit(self.path)
        body = {}
        if method == 'POST':
            n = int(self.headers.get('Content-Length') or 0)
            if n > 4 * 1024 * 1024:
                self._send_json(413, {'error': 'The request is larger than 4 MB'}); return
            try:
                body = json.loads(self.rfile.read(n) or b'{}') if n else {}
            except ValueError:
                self._send_json(400, {'error': 'The request is not JSON'}); return
        try:
            import direct_api as _da
            code, out = _da.handle(_direct_ctx(), method, parsed.path, urllib.parse.parse_qs(parsed.query), body)
            if parsed.path.rstrip('/') == '/api/direct/settings' and code == 200:
                _direct_ensure_scheduler()
        except Exception as e:
            print(f"  [DIRECT] {parsed.path} failed: {e!r}", flush=True)   # the answer carries the text too, but only the log shows it later (a busy database during a harvest is the likely cause)
            self._send_json(500, {'ok': False, 'error': 'internal error: ' + repr(e)[:200]}); return
        if isinstance(out, tuple):
            self._send_bytes(code, out[1].encode('utf-8'), out[0], [('Content-Disposition', 'attachment; filename="aria-direct-sources.csv"')])
        else:
            self._send_json(code, out)

    def handle_library(self, method):
        """NetApp Reference Library + reference-data freshness (no AI, no network: reads files only).
        GET  /api/library/status           library freshness + age of every reference data file
        GET  /api/library/search?q=&limit= keyword search over the library's markdown
        GET  /api/library/doc?path=        one library document (markdown text)
        POST /api/library/config           {libraryPath} -- save the folder (empty = auto-detect)
        POST /api/library/refresh          run every built-in reference scanner now
        GET  /api/library/update/status    the reference updater: last sweep, tables, review queue
        POST /api/library/update/run       sweep now (administrators)
        POST /api/library/update/ack       {ids, note} -- close review items (administrators)
        GET  /api/library/playbooks        the approved remediation playbooks (tools/playbooks.json + data/playbooks_local.json)
        GET  /api/library/playbooks/status procedure coverage, the findings with no procedure, drafts waiting for approval
        POST /api/library/playbooks/gaps   {total, covered, gaps[]} -- the front end reports what it could not cover"""
        _tools = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools')
        if _tools not in sys.path:
            sys.path.insert(0, _tools)
        import library_manager as _lm
        def _ndv_newer():
            try:
                import netapp_docs_versions as _ndv
                return _ndv.newer_than_table(str(SCRIPT_DIR / 'data'))
            except Exception:
                return []
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path.rstrip('/')
        q = urllib.parse.parse_qs(parsed.query)
        cfg = _load_config()
        try:
            if method == 'GET' and route == '/api/library/status':
                found = _lm.find_library(cfg)
                lib = _lm.library_status(found['path'], str(SCRIPT_DIR / 'data')) if found.get('path') else {'found': False}
                lib['source'] = found.get('source'); lib['configured'] = (cfg.get('libraryPath') or '').strip()
                sch = _enrichment_scheduler.status() if _enrichment_scheduler else {}
                _wdb = _init_db()
                try:
                    _warns = _recent_harvest_warnings(_wdb)
                finally:
                    _wdb.close()
                _data_rows = _lm.data_freshness(str(SCRIPT_DIR / 'data'))
                try:   # the curated tables are kept by scanners, partly or by hand; the updater says which hand-kept ones have a changed source
                    import library_updater as _lu
                    _ust = _lu.status(str(SCRIPT_DIR))
                    _tb = _ust.get('tables') or []
                    _rev = [t for t in _tb if t['status'] in ('review', 'stale')]
                    for _r in _data_rows:
                        if _r.get('file') == 'reference_library.js' and _tb:
                            _r['refreshedBy'] = f"{sum(1 for t in _tb if t['mode'] == 'scanner')} tables by scanner, {sum(1 for t in _tb if t['mode'] == 'partial')} partly, {sum(1 for t in _tb if t['mode'] == 'manual')} by hand"
                            _r['static'] = False; _r['stale'] = bool(_rev)
                            _r['note'] = (f"{len(_rev)} table(s) have an official source page that changed since the file was compiled: see the reference updater below." if _rev else _r['refreshedBy'] + '; no source change seen since it was compiled.')
                    lib['updater'] = {'lastRun': _ust.get('lastRun', ''), 'checked': _ust.get('checked', 0), 'pagesKnown': _ust.get('pagesKnown', 0), 'openItems': _ust.get('openItems', 0)}
                except Exception:
                    pass
                self._send_json(200, {'harvestWarnings': _warns, 'imtNewer': _ndv_newer(), 'library': lib, 'data': _data_rows,
                                      'scanner': {'running': bool(sch.get('isRunning') or sch.get('isKbRunning')), 'lastScan': sch.get('lastScan'), 'lastKbScan': sch.get('lastKbScan')}})
            elif method == 'GET' and route == '/api/library/search':
                root = _lm.find_library(cfg).get('path')
                _cache = str(SCRIPT_DIR / 'data' / 'library_refreshed')
                if not root and not os.path.isdir(_cache):
                    self._send_json(404, {'error': 'Library folder not found. Set its path in Settings > Sync.'})
                else:
                    self._send_json(200, _lm.search(root, (q.get('q') or [''])[0], min(int((q.get('limit') or ['25'])[0]), 100), extra=_cache))
            elif method == 'GET' and route == '/api/library/doc':
                root = _lm.find_library(cfg).get('path')
                _dpath = (q.get('path') or [''])[0]
                if _dpath.startswith('refreshed/'):   # a copy AutoTAM's reference updater made itself
                    text = _lm.read_doc(str(SCRIPT_DIR / 'data' / 'library_refreshed'), _dpath[len('refreshed/'):])
                else:
                    text = _lm.read_doc(root, _dpath) if root else None
                if text is None:
                    self._send_json(404, {'error': 'Document not found'})
                else:
                    self._send_json(200, {'path': (q.get('path') or [''])[0], 'text': text})
            elif method == 'POST' and route == '/api/library/config':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                path = str(body.get('libraryPath') or '').strip()
                if path and not os.path.isfile(os.path.join(os.path.expanduser(path), 'INDEX.md')):
                    self._send_json(400, {'error': 'That folder has no INDEX.md, so it does not look like the NetApp Reference Library.'}); return
                cfg['libraryPath'] = path
                CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
                self._send_json(200, {'ok': True})
            elif method == 'GET' and route == '/api/library/playbooks':
                import playbooks as _pb
                ld = _pb.load(str(SCRIPT_DIR / 'data'))
                try:
                    import playbook_verify as _pv
                    rec = _pv.load_record(str(SCRIPT_DIR / 'data')).get('entries') or {}
                except Exception:
                    rec = {}
                try:
                    import command_matrix as _cm
                    _mx = _cm.load_matrix(str(SCRIPT_DIR / 'data'))
                except Exception:
                    _cm, _mx = None, None
                for e in ld['playbooks']:
                    v = rec.get(e['id'])
                    if v:
                        e['_verified'] = {'ok': bool(v.get('ok')), 'at': v.get('at'), 'counts': v.get('counts')}
                    if _mx and e.get('family') in (None, 'ontap', 'any'):
                        try:
                            g = _cm.reviewed_gates(e, _mx, _cm.load_reviewed(str(SCRIPT_DIR)))
                            if g:
                                e['_notOn'] = g        # only steps approved by hand in tools/command_gates_reviewed.json, for the releases approved
                        except Exception:
                            pass
                self._send_json(200, {'playbooks': ld['playbooks'], 'counts': ld['counts']})
            elif method == 'GET' and route == '/api/library/playbooks/status':
                import playbooks as _pb
                self._send_json(200, _pb.status(str(SCRIPT_DIR / 'data')))
            elif method == 'POST' and route == '/api/library/playbooks/gaps':
                if (getattr(self, '_user', None) or {}).get('role') == 'viewer':
                    self._send_json(403, {'error': 'Viewers cannot record procedure gaps'}); return
                import playbooks as _pb
                n = int(self.headers.get('Content-Length') or 0)
                if n > 2_000_000:
                    self._send_json(413, {'error': 'Report too large'}); return
                body = json.loads(self.rfile.read(n) or b'{}')
                self._send_json(200, dict(_pb.record_gaps(str(SCRIPT_DIR / 'data'), body), ok=True))
            elif method == 'GET' and route == '/api/library/update/status':
                import library_updater as _lu
                st = _lu.status(str(SCRIPT_DIR))
                st['running'] = bool(_library_updater and _library_updater.running())
                st['enabled'] = bool(_library_updater)
                self._send_json(200, st)
            elif method == 'GET' and route == '/api/library/archive':
                import watchlist_archive as _wla
                _adb = _init_db()
                try:
                    self._send_json(200, _wla.summary(_adb))
                finally:
                    _adb.close()
            elif method == 'GET' and route == '/api/library/archive/system':
                import watchlist_archive as _wla
                _adb = _init_db()
                try:
                    _rec = _wla.record(_adb, (q.get('serial') or [''])[0])
                finally:
                    _adb.close()
                self._send_json(200 if _rec else 404, _rec or {'error': 'Not in the archive'})
            elif method == 'GET' and route == '/api/library/archive/records':
                import watchlist_archive as _wla
                _adb = _init_db()
                try:
                    _cq = (self.path.split('?', 1)[1] if '?' in self.path else '')
                    _cust = None
                    if 'customers=' in _cq:
                        import urllib.parse as _up
                        _cust = [c for c in (_up.parse_qs(_cq).get('customers') or [''])[0].split(chr(10)) if c]
                    self._send_json(200, {'systems': _wla.all_records(_adb, _cust)})
                finally:
                    _adb.close()
            elif method == 'GET' and route == '/api/app/update-status':
                import app_updater as _au
                st = _au.load_state(str(SCRIPT_DIR)); st['running'] = bool(_app_updater and _app_updater.running()); st['scheduled'] = bool(_app_updater)
                self._send_json(200, st)
            elif method == 'POST' and route == '/api/app/update-check':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                if not _app_updater:
                    self._send_json(503, {'error': 'The update check is switched off (appUpdateMode in aiq_config.json)'}); return
                self._send_json(202, _app_updater.run_now())
            elif method == 'POST' and route == '/api/library/update/run':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                if not _library_updater:
                    self._send_json(503, {'error': 'The reference updater is switched off (libraryUpdateEnabled in aiq_config.json)'}); return
                self._send_json(202, _library_updater.run_now())
            elif method == 'GET' and route == '/api/library/upkeep/status':
                import upkeep as _uk
                st = _uk.status(str(SCRIPT_DIR))
                st['running'] = bool(_upkeep and _upkeep.running())
                st['enabled'] = bool(_upkeep)
                self._send_json(200, st)
            elif method == 'POST' and route == '/api/library/upkeep/run':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                if not _upkeep:
                    self._send_json(503, {'error': 'The upkeep job is switched off (upkeepEnabled in aiq_config.json)'}); return
                self._send_json(202, _upkeep.run_now(force_links=True))
            elif method == 'POST' and route == '/api/library/update/ack':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                import library_updater as _lu
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                self._send_json(200, {'ok': True, 'closed': _lu.ack(str(SCRIPT_DIR / 'data'), [str(i) for i in (body.get('ids') or [])], str(body.get('note') or '')[:200])})
            elif method == 'GET' and route == '/api/library/pack/export':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                import reference_pack as _rp
                try:
                    data = _rp.build(str(SCRIPT_DIR))
                except _rp.PackError as e:
                    self._send_json(409, {'error': str(e)}); return
                self._send_bytes(200, data, 'application/zip', [('Content-Disposition', 'attachment; filename="AutoTAM-reference-update-%s.zip"' % time.strftime('%Y-%m-%d'))])
            elif method == 'POST' and route == '/api/library/pack/import':
                if (getattr(self, '_user', None) or {}).get('role') != 'admin':
                    self._send_json(403, {'error': 'Administrators only'}); return
                import reference_pack as _rp
                n = int(self.headers.get('Content-Length') or 0)
                if n <= 0 or n > 300 * 1024 * 1024:
                    self._send_json(413, {'error': 'The file is empty or larger than 300 MB'}); return
                raw = self.rfile.read(n)
                try:
                    if (q.get('dryRun') or ['0'])[0] == '1':
                        self._send_json(200, dict(_rp.inspect(str(SCRIPT_DIR), raw), ok=True, dryRun=True))
                    else:
                        self._send_json(200, dict(_rp.apply(str(SCRIPT_DIR), raw, force=(q.get('force') or ['0'])[0] == '1'), ok=True))
                except _rp.PackError as e:
                    self._send_json(400, {'ok': False, 'error': str(e)})
            elif method == 'GET' and route == '/api/library/pack/status':
                import reference_pack as _rp
                self._send_json(200, {'ok': True, 'last': _rp._last_import(str(SCRIPT_DIR)), 'shipped': _rp.seed_status(str(SCRIPT_DIR)), 'canExport': bool(os.path.exists(str(SCRIPT_DIR / 'tools' / 'guard_sensitive.py')))})
            elif method == 'POST' and route == '/api/library/refresh':
                if not _enrichment_scheduler:
                    self._send_json(503, {'error': 'Scanner is not running'}); return
                self._send_json(202, {'fast': _enrichment_scheduler.run_now(), 'slow': _enrichment_scheduler.run_kb_now(force=True)})
            else:
                self._send_json(404, {'error': 'Unknown library route'})
        except Exception as e:
            self._send_json(500, {'error': str(e)})

    def handle_enrich_scan(self):
        """POST /api/enrich/scan — Manually trigger an enrichment scan."""
        global _enrichment_scheduler
        if not _enrichment_scheduler:
            self.send_response(503)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'error': 'Enrichment scheduler not running'}).encode('utf-8'))
            return
        result = _enrichment_scheduler.run_now()
        self.send_response(202)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(result).encode('utf-8'))

    def handle_auto_harvest_status(self):
        """GET /api/auto-harvest/status — Return the harvest scheduler's status."""
        global _harvest_scheduler
        if _harvest_scheduler:
            status = _harvest_scheduler.status()
        else:
            status = {'enabled': False, 'lastSync': None, 'isRunning': False}
        res = json.dumps(status).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(res)

    def handle_auto_harvest_run(self):
        """POST /api/auto-harvest/run — Manually trigger a scheduled-style auto-refresh."""
        global _harvest_scheduler
        if not _harvest_scheduler:
            self.send_response(503)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'error': 'Harvest scheduler not running'}).encode('utf-8'))
            return
        result = _harvest_scheduler.run_now()
        self.send_response(202)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(result).encode('utf-8'))

    def handle_asup_delete(self):
        """DELETE /api/asup/imports?serial=XXX — remove an ASUP import."""
        try:
            from urllib.parse import urlparse, parse_qs
            params = parse_qs(urlparse(self.path).query)
            serial = params.get("serial", [None])[0]
            if not serial:
                self._json_response(400, {"ok": False, "error": "serial parameter required"})
                return
            db = _init_db()
            try:
                db.execute("DELETE FROM asup_imports WHERE serial_number = ?", (serial,))
                db.commit()
            finally:
                db.close()
            print(f"  [ASUP] Deleted import: serial={serial}", flush=True)
            self._json_response(200, {"ok": True, "deleted": serial})
        except Exception as e:
            print(f"  [ASUP] Delete error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    # ─────────────────────────────────────────────────────────────────────
    # Remediation Tracker Handlers
    # ─────────────────────────────────────────────────────────────────────

    def handle_webhook_test(self):
        """POST /api/webhook/test
        Body: { webhookUrl? } -- tests the given URL if provided (so a TAM
        can verify connectivity before saving), otherwise the currently
        saved one. Sends a clearly-labeled test payload, not a real alert.
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8")) if content_length else {}
            url = (body.get("webhookUrl") or "").strip()
            if not url:
                cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                url = (cfg.get("webhookUrl") or "").strip()
            if not url:
                self._json_response(400, {"ok": False, "error": "No webhook URL configured or provided"})
                return
            payload = {
                "text": "AutoTAM test notification -- if you're seeing this, your webhook is configured correctly.",
                "test": True,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            req = urllib.request.Request(
                url, data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            resp = urllib.request.urlopen(req, timeout=10)
            self._json_response(200, {"ok": True, "statusCode": resp.status})
        except urllib.error.HTTPError as e:
            self._json_response(200, {"ok": False, "error": f"Webhook endpoint returned HTTP {e.code}"})
        except Exception as e:
            self._json_response(200, {"ok": False, "error": str(e)})

    def handle_tracker_list(self):
        """GET /api/tracker — return every tracked remediation item."""
        try:
            db = _init_db()
            try:
                rows = db.execute("""
                    SELECT id, item_key, account_id, customer_name, system_serial, system_name,
                           source_type, severity, title, detail, advisory_url, status, owner, due_date, notes,
                           created_at, updated_at, last_seen_at
                    FROM tracked_items ORDER BY updated_at DESC
                """).fetchall()
            finally:
                db.close()
            cols = ["id", "itemKey", "accountId", "customerName", "systemSerial", "systemName",
                    "sourceType", "severity", "title", "detail", "advisoryUrl", "status", "owner", "dueDate", "notes",
                    "createdAt", "updatedAt", "lastSeenAt"]
            items = [dict(zip(cols, r)) for r in rows]
            self._json_response(200, {"ok": True, "items": items})
        except Exception as e:
            print(f"  [TRACKER] List error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_tracker_upsert(self):
        """POST /api/tracker
        Body: { items: [{ itemKey, accountId, customerName, systemSerial,
                           systemName, sourceType, severity, title, detail }, ...] }

        Upserts by item_key (a stable hash computed client-side from the
        finding's identity, e.g. source_type + serial + risk description).
        A finding that already exists gets its title/detail/last_seen_at
        refreshed (so stale text doesn't linger if the underlying finding's
        wording changes upstream) but its status/owner/due_date/notes are
        left untouched -- re-harvesting the same real finding must never
        silently reset a TAM's tracked progress on it back to "open".
        New findings are inserted with status='open'.
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            items = body.get("items") or []
            now = datetime.now(timezone.utc).isoformat()
            db = _init_db()
            inserted, refreshed = 0, 0
            try:
                for it in items:
                    key = (it.get("itemKey") or "").strip()
                    title = (it.get("title") or "").strip()
                    if not key or not title:
                        continue
                    existing = db.execute("SELECT id FROM tracked_items WHERE item_key = ?", (key,)).fetchone()
                    if existing:
                        db.execute("""
                            UPDATE tracked_items SET title = ?, detail = ?, advisory_url = ?, severity = ?, last_seen_at = ?
                            WHERE item_key = ?
                        """, (title, it.get("detail", ""), it.get("advisoryUrl", ""), it.get("severity", ""), now, key))
                        refreshed += 1
                    else:
                        db.execute("""
                            INSERT INTO tracked_items
                                (item_key, account_id, customer_name, system_serial, system_name,
                                 source_type, severity, title, detail, advisory_url, status, owner, due_date, notes,
                                 created_at, updated_at, last_seen_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', '', '', '', ?, ?, ?)
                        """, (key, it.get("accountId", ""), it.get("customerName", ""),
                              it.get("systemSerial", ""), it.get("systemName", ""),
                              it.get("sourceType", ""), it.get("severity", ""), title,
                              it.get("detail", ""), it.get("advisoryUrl", ""), now, now, now))
                        inserted += 1
                db.commit()
            finally:
                db.close()
            self._json_response(200, {"ok": True, "inserted": inserted, "refreshed": refreshed})
        except Exception as e:
            print(f"  [TRACKER] Upsert error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_tracker_update(self):
        """POST /api/tracker/update
        Body: { id, status?, owner?, dueDate?, notes? } — updates only the
        fields present in the body, leaving the rest of the row untouched.
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            item_id = body.get("id")
            if not item_id:
                self._json_response(400, {"ok": False, "error": "id is required"})
                return
            valid_statuses = {"open", "in_progress", "resolved", "deferred", "accepted"}
            fields, params = [], []
            if "status" in body:
                if body["status"] not in valid_statuses:
                    self._json_response(400, {"ok": False, "error": f"invalid status, must be one of {sorted(valid_statuses)}"})
                    return
                fields.append("status = ?"); params.append(body["status"])
            if "owner" in body:
                fields.append("owner = ?"); params.append(body["owner"] or "")
            if "dueDate" in body:
                fields.append("due_date = ?"); params.append(body["dueDate"] or "")
            if "notes" in body:
                fields.append("notes = ?"); params.append(body["notes"] or "")
            if not fields:
                self._json_response(400, {"ok": False, "error": "no updatable fields provided"})
                return
            fields.append("updated_at = ?"); params.append(datetime.now(timezone.utc).isoformat())
            params.append(item_id)
            db = _init_db()
            try:
                db.execute(f"UPDATE tracked_items SET {', '.join(fields)} WHERE id = ?", params)
                db.commit()
            finally:
                db.close()
            self._json_response(200, {"ok": True})
        except Exception as e:
            print(f"  [TRACKER] Update error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_tracker_delete(self):
        """DELETE /api/tracker?id=NNN — permanently remove a tracked item."""
        try:
            from urllib.parse import urlparse, parse_qs
            params = parse_qs(urlparse(self.path).query)
            item_id = params.get("id", [None])[0]
            if not item_id:
                self._json_response(400, {"ok": False, "error": "id parameter required"})
                return
            db = _init_db()
            try:
                db.execute("DELETE FROM tracked_items WHERE id = ?", (item_id,))
                db.commit()
            finally:
                db.close()
            self._json_response(200, {"ok": True, "deleted": item_id})
        except Exception as e:
            print(f"  [TRACKER] Delete error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_plan_progress_list(self):
        """GET /api/plan-progress — local baselines for adopted Success Plan
        suggestions (see success_plan_progress table comment). Purely local
        bookkeeping about a real Active IQ plan id; never touches Active IQ."""
        try:
            db = _init_db()
            try:
                rows = db.execute("""
                    SELECT plan_id, nagp_id, template_key, metric_label, baseline_value, target_direction, created_at, baseline_serials, closed_at, final_json, spec_json
                    FROM success_plan_progress
                """).fetchall()
            finally:
                db.close()
            cols = ["planId", "nagpId", "templateKey", "metricLabel", "baselineValue", "targetDirection", "createdAt", "baselineSerials", "closedAt", "finalJson", "specJson"]
            items = [dict(zip(cols, r)) for r in rows]
            for it in items:
                try:
                    it["baselineSerials"] = json.loads(it["baselineSerials"]) if it.get("baselineSerials") else None
                except Exception:
                    it["baselineSerials"] = None
                try:
                    it["final"] = json.loads(it.pop("finalJson")) if it.get("finalJson") else None
                except Exception:
                    it["final"] = None
                try:   # the plan's milestones, their ids and the rule that completes each (see _spSpecRecord in app.js)
                    it["spec"] = json.loads(it.pop("specJson")) if it.get("specJson") else None
                except Exception:
                    it["spec"] = None
            self._json_response(200, {"ok": True, "items": items})
        except Exception as e:
            print(f"  [PLAN-PROGRESS] List error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_plan_progress_create(self):
        """POST /api/plan-progress
        Body: { planId, nagpId, templateKey, metricLabel, baselineValue, targetDirection }
        Records the real trigger metric's value at the moment a suggested
        Success Plan was adopted, so progress can be shown as a delta against
        the same metric recomputed from the live harvest later."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            plan_id = (body.get("planId") or "").strip()
            if not plan_id:
                self._json_response(400, {"ok": False, "error": "planId required"})
                return
            now = datetime.now(timezone.utc).isoformat()
            db = _init_db()
            try:
                serials = body.get("affectedSerials")
                _prev = db.execute("SELECT spec_json FROM success_plan_progress WHERE plan_id = ?", (plan_id,)).fetchone()
                _spec = json.dumps(body["spec"]) if isinstance(body.get("spec"), dict) else (_prev[0] if _prev and _prev[0] else "")   # a re-post without the spec (closing, evidence) keeps the stored one
                db.execute("""
                    INSERT OR REPLACE INTO success_plan_progress
                        (plan_id, nagp_id, template_key, metric_label, baseline_value, target_direction, created_at, baseline_serials, closed_at, final_json, spec_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (plan_id, body.get("nagpId", ""), body.get("templateKey", ""),
                      body.get("metricLabel", ""), body.get("baselineValue"),
                      body.get("targetDirection", "down"), body.get("createdAt") or now,
                      json.dumps([str(x) for x in serials]) if isinstance(serials, list) else "",
                      body.get("closedAt") or "", json.dumps(body["final"]) if isinstance(body.get("final"), dict) else "",
                      _spec))
                db.commit()
            finally:
                db.close()
            self._json_response(200, {"ok": True})
        except Exception as e:
            print(f"  [PLAN-PROGRESS] Create error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_plan_progress_delete(self):
        """DELETE /api/plan-progress?planId=NNN — remove a local baseline
        (e.g. when its Success Plan is closed)."""
        try:
            from urllib.parse import urlparse, parse_qs
            params = parse_qs(urlparse(self.path).query)
            plan_id = params.get("planId", [None])[0]
            if not plan_id:
                self._json_response(400, {"ok": False, "error": "planId parameter required"})
                return
            db = _init_db()
            try:
                db.execute("DELETE FROM success_plan_progress WHERE plan_id = ?", (plan_id,))
                db.commit()
            finally:
                db.close()
            self._json_response(200, {"ok": True, "deleted": plan_id})
        except Exception as e:
            print(f"  [PLAN-PROGRESS] Delete error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_aiqperf(self, method):
        """Active IQ performance report (CSV from the reporting section: IOPS and MB/s in and out per cluster and hour). See tools/aiq_perf.py.
        GET    /api/aiqperf                      one summary per cluster and the list of imports
        GET    /api/aiqperf/series?cluster=NAME  the hourly points of one cluster
        POST   /api/aiqperf/import               {filename, csv}
        DELETE /api/aiqperf?cluster=NAME | ?all=1"""
        from urllib.parse import urlparse, parse_qs
        _tools = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools')
        if _tools not in sys.path:
            sys.path.insert(0, _tools)
        import aiq_perf
        try:
            parsed = urlparse(self.path)
            route = parsed.path[len('/api/aiqperf'):].strip('/')
            params = parse_qs(parsed.query)
            data_dir = str(SCRIPT_DIR / 'data')
            if method in ('POST', 'DELETE') and (getattr(self, '_user', None) or {}).get('role') == 'viewer':
                self._json_response(403, {"ok": False, "error": "Viewers cannot change the performance data."})
                return
            if method == 'GET' and route == '':
                self._json_response(200, aiq_perf.overview(data_dir, (params.get('series') or [''])[0] == '1'))
            elif method == 'GET' and route == 'series':
                name = str((params.get('cluster') or [''])[0]).lower()
                c = aiq_perf.load(data_dir)['clusters'].get(name)
                if not c:
                    self._json_response(404, {"ok": False, "error": "No performance data for that cluster."})
                else:
                    self._json_response(200, {"ok": True, "cluster": c['cluster'], "customer": c.get('customer') or '', "columns": ["time", "iops", "inMBs", "outMBs", "latMs"], "rows": aiq_perf.series(c)})
            elif method == 'POST' and route == 'import':
                length = int(self.headers.get("Content-Length", 0))
                if length > aiq_perf.MAX_CSV_BYTES + 65536:
                    self._json_response(413, {"ok": False, "error": "That file is too large to import."})
                    return
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                r = aiq_perf.import_csv(data_dir, body.get('filename'), str(body.get('csv') or ''))
                self._json_response(200 if r.get('ok') else 400, r)
            elif method == 'DELETE':
                if (params.get('all') or [''])[0] == '1':
                    self._json_response(200, {"ok": True, "deleted": aiq_perf.delete(data_dir)})
                elif params.get('cluster'):
                    self._json_response(200, {"ok": True, "deleted": aiq_perf.delete(data_dir, params['cluster'][0])})
                else:
                    self._json_response(400, {"ok": False, "error": "Give a cluster or all=1."})
            else:
                self._json_response(404, {"ok": False, "error": "Unsupported endpoint"})
        except Exception as e:
            self._json_response(500, {"ok": False, "error": "Could not handle the performance data: " + str(e)[:200]})

    def handle_perf(self, method):
        """StoragePerf (Plumb) integration -- sources, pull, file import, snapshots.
        GET    /api/perf/sources | /api/perf/latest | /api/perf/snapshots[?customer=]
        POST   /api/perf/sources | /api/perf/test | /api/perf/pull | /api/perf/import
        DELETE /api/perf/sources?id= | /api/perf/snapshots?id=
        Read-only towards StoragePerf and Active IQ; only AutoTAM's own SQLite tables are written."""
        from urllib.parse import urlparse, parse_qs
        try:
            parsed = urlparse(self.path)
            route = parsed.path[len('/api/perf/'):].strip('/')
            params = parse_qs(parsed.query)
            body = {}
            if method == 'POST':
                length = int(self.headers.get("Content-Length", 0))
                if length > perf_integration.MAX_PAYLOAD_BYTES + 65536:
                    self._json_response(413, {"ok": False, "error": "That file is too large to import."})
                    return
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            db = _init_db()
            try:
                if method == 'GET' and route == 'sources':
                    self._json_response(200, {"ok": True, "sources": perf_integration.list_sources(db)})
                elif method == 'GET' and route == 'latest':
                    self._json_response(200, {"ok": True, "snapshots": perf_integration.latest_snapshots(db)})
                elif method == 'GET' and route == 'snapshots':
                    self._json_response(200, {"ok": True, "snapshots": perf_integration.list_snapshots(
                        db, (params.get("customer") or [None])[0])})
                elif method == 'POST' and route == 'sources':
                    sid = perf_integration.upsert_source(db, body)
                    self._json_response(200, {"ok": True, "id": sid})
                elif method == 'POST' and route == 'test':
                    src = perf_integration.get_source(db, body["id"]) if body.get("id") else None
                    token = body.get("token") or (src or {}).get("token", "")
                    verify = body.get("verifyTls", (src or {}).get("verifyTls", True))
                    self._json_response(200, perf_integration.test_source(body.get("baseUrl") or (src or {}).get("baseUrl", ""), token, verify))
                elif method == 'POST' and route == 'pull':
                    src = perf_integration.get_source(db, body.get("id"))
                    if not src:
                        self._json_response(404, {"ok": False, "error": "Unknown source."})
                    else:
                        try:
                            snap_id = perf_integration.pull_source(db, src)
                            self._json_response(200, {"ok": True, "snapshotId": snap_id})
                        except ValueError as exc:
                            self._json_response(200, {"ok": False, "error": str(exc)})
                elif method == 'POST' and route == 'import':
                    try:
                        snap_id = perf_integration.store_snapshot(
                            db, body.get("payload"), body.get("customerName"), "import", filename=(body.get("filename") or "")[:200])
                        self._json_response(200, {"ok": True, "snapshotId": snap_id})
                    except ValueError as exc:
                        self._json_response(200, {"ok": False, "error": str(exc)})
                elif method == 'DELETE' and route == 'sources':
                    perf_integration.delete_source(db, int((params.get("id") or ["0"])[0]))
                    self._json_response(200, {"ok": True})
                elif method == 'DELETE' and route == 'snapshots':
                    perf_integration.delete_snapshot(db, int((params.get("id") or ["0"])[0]))
                    self._json_response(200, {"ok": True})
                else:
                    self._json_response(404, {"ok": False, "error": "Unknown perf endpoint"})
            finally:
                db.close()
        except ValueError as e:
            self._json_response(200, {"ok": False, "error": str(e)})
        except Exception as e:
            print(f"  [PERF] Handler error: {e}", flush=True)
            self._json_response(500, {"ok": False, "error": str(e)})

    def handle_config_get(self):
        """GET /api/config — return current config (without sensitive tokens)."""
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
            # Return only non-sensitive fields
            safe_cfg = {
                "watchlistId": cfg.get("watchlistId") or cfg.get("watchlist_id") or "",
                "watchlistIds": cfg.get("watchlistIds") or cfg.get("watchlistId") or cfg.get("watchlist_id") or "",
                "watchlistName": cfg.get("watchlistName", ""),
                "hasToken": bool(cfg.get("refreshToken") or cfg.get("refresh_token")),
                "isPat": _is_pat(cfg.get("refreshToken")),
                "patExpires": _clean_expiry(cfg.get("patExpires")),
                "enrichEnabled": cfg.get("enrichEnabled", True),
                "enrichIntervalHours": cfg.get("enrichIntervalHours", 6),
                "autoHarvestEnabled": cfg.get("autoHarvestEnabled", True),
                "autoHarvestIntervalHours": cfg.get("autoHarvestIntervalHours", 4),
                "kb_interval_hours": cfg.get("kb_interval_hours", 168),
                "hasNvdKey": bool(cfg.get("nvdApiKey", "")),
                "hasGithubToken": bool(cfg.get("githubToken", "")),
                # Remediation SLA policy: days-to-remediate by severity, used by
                # the Remediation Tracker to compute an SLA due date for items
                # with no manually-set due date. Defaults match common
                # practice (critical=7d, high=30d, medium=90d, low=180d) but
                # are editable in Settings since every org's policy differs.
                "slaDays": cfg.get("slaDays") or {"critical": 7, "high": 30, "medium": 90, "low": 180},
                # Notification webhook: POSTs a summary after a harvest finds new
                # critical risks or contracts newly expiring within 30 days. The
                # URL itself may embed a token (Slack/Teams incoming webhooks
                # commonly do), so treat it like refreshToken -- never return the
                # raw value, only whether one is set.
                "webhookEnabled": bool(cfg.get("webhookEnabled", False)),
                "hasWebhookUrl": bool(cfg.get("webhookUrl", "")),
                # Multi-account (multi-customer) support — never return raw tokens,
                # only enough for the Settings UI to list/edit accounts safely.
                "accounts": [
                    {
                        "id": a.get("id", ""),
                        "label": a.get("label", ""),
                        "watchlistId": a.get("watchlistId", ""),
                        "enabled": a.get("enabled", True),
                        "hasToken": bool(a.get("refreshToken") or a.get("refresh_token")),
                        "isPat": _is_pat(a.get("refreshToken")),
                        "patExpires": _clean_expiry(a.get("patExpires")),
                    }
                    for a in (cfg.get("accounts") or [])
                ],
            }
            res_bytes = json.dumps(safe_cfg).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(res_bytes)
        except Exception as e:
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))

    def handle_config_post(self):
        """POST /api/config — update config fields (merges with existing)."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            # Read existing config
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
            # Merge allowed fields
            # Support both new watchlistIds (comma-sep) and legacy watchlistId (single)
            if "watchlistIds" in body:
                cfg["watchlistIds"] = body["watchlistIds"] or ""
                # Also backfill legacy key with first ID for older code paths
                first_id = (body["watchlistIds"] or "").split(",")[0].strip()
                if first_id:
                    cfg["watchlistId"] = first_id
            elif "watchlistId" in body:
                cfg["watchlistId"] = body["watchlistId"] or ""
                if not cfg.get("watchlistIds"):
                    cfg["watchlistIds"] = cfg["watchlistId"]
            if "watchlistName" in body:
                cfg["watchlistName"] = body["watchlistName"] or ""
            if "refreshToken" in body and body["refreshToken"].strip():
                cfg["refreshToken"] = body["refreshToken"].strip()
                print(f"  [CONFIG] Refresh token updated ({len(cfg['refreshToken'])} chars)", flush=True)
            if "patExpires" in body:
                cfg["patExpires"] = _clean_expiry(body["patExpires"])
            if "tamName" in body:
                cfg["tamName"] = body["tamName"] or ""
            if "tamEmail" in body:
                cfg["tamEmail"] = body["tamEmail"] or ""
            if "enrichEnabled" in body:
                cfg["enrichEnabled"] = bool(body["enrichEnabled"])
            if "enrichIntervalHours" in body:
                cfg["enrichIntervalHours"] = int(body["enrichIntervalHours"])
            if "kb_interval_hours" in body:
                cfg["kb_interval_hours"] = max(1, int(body["kb_interval_hours"]))
            if "autoHarvestEnabled" in body:
                cfg["autoHarvestEnabled"] = bool(body["autoHarvestEnabled"])
            if "autoHarvestIntervalHours" in body:
                cfg["autoHarvestIntervalHours"] = max(1, int(body["autoHarvestIntervalHours"]))
            if "webhookEnabled" in body:
                cfg["webhookEnabled"] = bool(body["webhookEnabled"])
            if "webhookUrl" in body and body["webhookUrl"].strip():
                cfg["webhookUrl"] = body["webhookUrl"].strip()
            if "slaDays" in body and isinstance(body["slaDays"], dict):
                sla = {}
                for sev in ("critical", "high", "medium", "low"):
                    try:
                        sla[sev] = max(1, int(body["slaDays"].get(sev, cfg.get("slaDays", {}).get(sev, 30))))
                    except (TypeError, ValueError):
                        sla[sev] = cfg.get("slaDays", {}).get(sev, 30)
                cfg["slaDays"] = sla
            if "nvdApiKey" in body and body["nvdApiKey"].strip():
                cfg["nvdApiKey"] = body["nvdApiKey"].strip()
            if "githubToken" in body and body["githubToken"].strip():
                val = body["githubToken"].strip()
                cfg["githubToken"] = val
                print(f"  [CONFIG] GitHub token updated ({len(val)} chars)", flush=True)
            # an explicit request to forget a stored secret (a blank field alone never clears one)
            for _k in (body.get("clear") or []):
                if _k in ("nvdApiKey", "githubToken", "webhookUrl") and _k in cfg:
                    cfg.pop(_k, None)
                    print(f"  [CONFIG] {_k} removed", flush=True)
            # Multi-account (multi-customer) management — the client resends the
            # full desired accounts list each time (add/edit/remove/reorder all
            # look the same: "here is the list now"). GET /api/config never
            # returns raw tokens, so an account entry with no refreshToken in
            # the POST body means "keep whatever token is already stored for
            # this id" rather than "clear the token" — only an explicit empty
            # string with the id ALSO absent from cfg would ever drop a token,
            # which can't happen via this merge path.
            _token_renewed = False
            if "accounts" in body and isinstance(body["accounts"], list):
                existing_by_id = {a.get("id"): a for a in (cfg.get("accounts") or []) if a.get("id")}
                new_accounts = []
                for i, acct in enumerate(body["accounts"]):
                    acct_id = (acct.get("id") or "").strip() or f"account{i}_{int(time.time())}"
                    prior = existing_by_id.get(acct_id, {})
                    token = (acct.get("refreshToken") or "").strip() or prior.get("refreshToken", "")
                    if prior and token and token != prior.get("refreshToken"):
                        _clear_account_failure(acct_id)   # the token was renewed in place: the old failure notice no longer applies
                        _token_renewed = True
                    new_accounts.append({
                        "id": acct_id,
                        "label": (acct.get("label") or "").strip() or acct_id,
                        "refreshToken": token,
                        "watchlistId": (acct.get("watchlistId") or "").strip(),
                        "enabled": acct.get("enabled", True),
                        "patExpires": _clean_expiry(acct["patExpires"]) if "patExpires" in acct else _clean_expiry(prior.get("patExpires")),
                    })
                cfg["accounts"] = new_accounts
                _gone = [i for i in existing_by_id if i not in {a["id"] for a in new_accounts}]
                if _gone:
                    # an account saved again under a new id (same label, or the only account before and after) is the same account: its cache moves, it is not dropped
                    _fresh = [a for a in new_accounts if a["id"] not in existing_by_id]
                    _moves = {}
                    for _old in list(_gone):
                        _lab = str((existing_by_id.get(_old) or {}).get("label") or "").strip().lower()
                        _cand = [a for a in _fresh if a["id"] not in _moves.values() and str(a.get("label") or "").strip().lower() == _lab]
                        if not _cand and len(_gone) == 1 and len(_fresh) == 1:
                            _cand = _fresh
                        if _cand:
                            _moves[_old] = _cand[0]["id"]
                    _gone = [i for i in _gone if i not in _moves]
                    _pdb = _init_db()
                    try:
                        if _moves:
                            _migrate_account_cache(_pdb, _moves)
                            _token_renewed = True
                            for _new in _moves.values():
                                _clear_account_failure(_new)   # a new token: the old failure notice no longer applies
                            print(f"  [CONFIG] Account re-saved under a new id ({len(_moves)}): cached data kept", flush=True)
                        if _gone:
                            _purge_account_cache(_pdb, _gone)
                    finally:
                        _pdb.close()
                    if _gone:
                        print(f"  [CONFIG] Removed account(s) {len(_gone)}: cached data parked (kept), warnings dropped", flush=True)
                _added = [a for a in new_accounts if a["id"] not in existing_by_id]
                if _added:
                    _rdb = _init_db()
                    try:
                        _restore_parked_cache(_rdb, _added)
                    finally:
                        _rdb.close()
                print(f"  [CONFIG] Accounts updated: {len(new_accounts)} account(s) ({sum(1 for a in new_accounts if a['enabled'])} enabled)", flush=True)
                if _token_renewed and not _dark_on() and not _is_syncing:   # a renewed token is tried at once instead of at the next scheduled harvest
                    print("  [CONFIG] Token renewed: starting a sync now", flush=True)
                    threading.Thread(target=_background_sync, daemon=True).start()
            # Update enrichment scheduler if running
            global _enrichment_scheduler
            if _enrichment_scheduler:
                _enrichment_scheduler.update_config(
                    interval_hours=cfg.get('enrichIntervalHours', 6),
                    nvd_api_key=cfg.get('nvdApiKey') or None,
                    kb_interval_hours=cfg.get('kb_interval_hours', 168)
                )
            # Update (or start/stop) the harvest scheduler if its config changed
            global _harvest_scheduler
            _auto_harvest_enabled = cfg.get('autoHarvestEnabled', True)
            if _auto_harvest_enabled and not _harvest_scheduler:
                _harvest_scheduler = HarvestScheduler(interval_hours=cfg.get('autoHarvestIntervalHours', 4))
                _harvest_scheduler.start()
                print('  [AUTO-HARVEST] Scheduler enabled via Settings', flush=True)
            elif not _auto_harvest_enabled and _harvest_scheduler:
                _harvest_scheduler.stop()
                _harvest_scheduler = None
                print('  [AUTO-HARVEST] Scheduler disabled via Settings', flush=True)
            elif _harvest_scheduler:
                _harvest_scheduler.update_config(interval_hours=cfg.get('autoHarvestIntervalHours', 4))
            # Write back
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            has_token = bool(cfg.get("refreshToken") or cfg.get("refresh_token"))
            wl_ids_saved = cfg.get("watchlistIds") or cfg.get("watchlistId", "")
            print(f"  [CONFIG] Saved: watchlistIds={wl_ids_saved}, hasToken={has_token}", flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "hasToken": has_token}).encode("utf-8"))
        except Exception as e:
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))

    def handle_bulletins_get(self):
        """GET /api/bulletins — Return the full security advisory database.

        Reads data/security_bulletins.json — the single authoritative store for all
        advisory data. On first run (file absent), returns an empty bulletin list.
        The app populates NETAPP_SECURITY_BULLETIN_DB entirely from this response;
        there is no hardcoded fallback in app.js.
        """
        try:
            if BULLETINS_PATH.exists():
                data = json.loads(BULLETINS_PATH.read_text(encoding="utf-8"))
            else:
                # First run — no dynamic bulletins yet; app.js hardcoded DB is the full set
                data = {
                    "version": 1,
                    "lastUpdated": None,
                    "source": "dynamic",
                    "bulletinCount": 0,
                    "bulletins": []
                }
            res = json.dumps(data, default=str).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(res)
        except Exception as e:
            print(f"  [BULLETINS] GET error: {e}", flush=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e), "bulletins": []}).encode("utf-8"))

    def handle_bulletins_scan(self):
        """GET /api/bulletins/scan — Trigger a live pull from NetApp PSIRT + NVD.

        Scrapes security.netapp.com for all NTAP advisory IDs, compares against
        the current data/security_bulletins.json, fetches detail+CVSS for any new ones,
        and persists them atomically. Returns a JSON summary of the results.
        This is a synchronous call — the client should expect a response in ~30-60s
        depending on how many new advisories are found.
        """
        try:
            print("  [BULLETINS] Scan triggered via UI button", flush=True)
            result = scan_and_persist_advisories()
            res = json.dumps(result).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(res)
        except Exception as e:
            print(f"  [BULLETINS] Scan error: {e}", flush=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e), "added": 0, "total": 0}).encode("utf-8"))

    def handle_bulletins_post(self):

        """POST /api/bulletins — Upsert bulletin entries into the persistent database.

        Body: { "bulletins": [{id, cve, cvss, severity, title, description,
                               affectedProducts, affectedVersions, fixedVersions,
                               mitigation, published, link}, ...] }

        Persistence guarantees:
        - All EXISTING entries in data/security_bulletins.json are preserved.
        - Incoming entries are merged by 'id' (update if exists, append if new).
        - Write is ATOMIC: written to a .tmp file then renamed, so a crash or
          disk error cannot leave the database in a corrupted state.
        - The previous file is kept as security_bulletins.bak for recovery.
        - Each entry receives a _addedAt date stamp (YYYY-MM-DD) when upserted.
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            new_entries = body.get("bulletins", [])
            if not isinstance(new_entries, list):
                raise ValueError("'bulletins' must be a list")

            # Load ALL existing bulletins — every one is preserved
            if BULLETINS_PATH.exists():
                existing_data = json.loads(BULLETINS_PATH.read_text(encoding="utf-8"))
                bulletins = existing_data.get("bulletins", [])
            else:
                bulletins = []

            # Upsert by ID: existing entries survive; new ones are appended
            id_to_idx = {b["id"]: i for i, b in enumerate(bulletins) if b.get("id")}
            added = updated = 0
            today = datetime.now(timezone.utc).isoformat()[:10]
            for entry in new_entries:
                entry_id = entry.get("id")
                if not entry_id:
                    continue
                entry["_addedAt"] = today
                if entry_id in id_to_idx:
                    bulletins[id_to_idx[entry_id]] = entry
                    updated += 1
                else:
                    id_to_idx[entry_id] = len(bulletins)
                    bulletins.append(entry)
                    added += 1

            # Build output document
            out = {
                "version": 1,
                "lastUpdated": today,
                "source": "dynamic — authoritative store, updated by daily advisory scan",
                "bulletinCount": len(bulletins),
                "bulletins": bulletins
            }
            payload = json.dumps(out, indent=2, ensure_ascii=False)

            # Atomic write: .tmp → .bak rotation → rename
            tmp_path = BULLETINS_PATH.with_suffix(".tmp")
            bak_path = BULLETINS_PATH.with_suffix(".bak")
            tmp_path.write_text(payload, encoding="utf-8")
            if BULLETINS_PATH.exists():
                import shutil
                shutil.copy2(str(BULLETINS_PATH), str(bak_path))  # snapshot previous state
            tmp_path.replace(BULLETINS_PATH)                       # atomic rename

            print(f"  [BULLETINS] POST: +{added} new, {updated} updated, {len(bulletins)} total", flush=True)

            res = json.dumps({"added": added, "updated": updated, "total": len(bulletins)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(res)
        except Exception as e:
            print(f"  [BULLETINS] POST error: {e}", flush=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))

    def handle_enrich(self):

        """GET /api/enrich?type=TYPE&id=ID  — per-item enrichment.
        GET /api/enrich/dump               — return all cached enrichment as one JSON blob.
        """
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(self.path)
        path_clean = parsed.path.rstrip('/')

        if path_clean == '/api/enrich/versions':
            db = _init_db()
            try:
                row = db.execute("SELECT result_json FROM enrich_cache WHERE cache_key = '_catalog:versions'").fetchone()
                catalog = json.loads(row[0]) if row else None
                # The scanner keeps data/version_catalog.json current; the cache row never expired, so the browser kept an old release list
                # (no 9.19.1) for weeks. Use whichever of the two is newer.
                try:
                    _f = json.loads((SCRIPT_DIR / 'data' / 'version_catalog.json').read_text(encoding='utf-8'))
                    if _f and (not catalog or str(_f.get('fetchedAt') or '') > str(catalog.get('fetchedAt') or '')):
                        catalog = {k: v for k, v in _f.items() if not k.startswith('_')}
                except Exception:
                    pass
                if catalog:
                    pass
                else:
                    catalog = fetch_latest_version_catalog()
                    if catalog:
                        db.execute(
                            'INSERT OR REPLACE INTO enrich_cache (cache_key, fetched_at, result_json, source) VALUES (?, ?, ?, ?)',
                            ('_catalog:versions', datetime.now(timezone.utc).isoformat(), json.dumps(catalog), 'docs.netapp.com')
                        )
                        db.commit()
            except Exception as e:
                catalog = {'error': str(e)}
            finally:
                db.close()
            body = json.dumps({'status': 'ok', 'catalog': catalog}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path_clean == '/api/enrich/dump':
            # Return every cached enrichment entry as a map: {cache_key: data}
            db = _init_db()
            try:
                rows = db.execute(
                    'SELECT cache_key, result_json, fetched_at, source FROM enrich_cache ORDER BY fetched_at DESC'
                ).fetchall()
            finally:
                db.close()
            dump = {}
            for row in rows:
                try:
                    dump[row[0]] = {
                        'data': json.loads(row[1]),
                        'fetched_at': row[2],
                        'source': row[3]
                    }
                except Exception:
                    pass
            body = json.dumps({'status': 'ok', 'count': len(dump), 'entries': dump}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # Default: single-item enrichment
        params = parse_qs(parsed.query)
        db = _init_db()
        try:
            result = handle_enrich_request(params, db)
        finally:
            db.close()
        body = json.dumps(result).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_watchlists(self):
        """GET /api/watchlists — fetch available watchlists from AIQ REST API."""
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
            refresh_token = cfg.get("refreshToken") or cfg.get("refresh_token")
            if not refresh_token:
                raise Exception("No refresh token configured")

            # Get access token
            status, raw = _rest("access_token", refresh_token=refresh_token)
            if status != 200:
                raise Exception(f"Token exchange failed: HTTP {status}")
            token_data = json.loads(raw.decode("utf-8", errors="replace"))
            token = token_data.get("access_token")
            if not token:
                raw_s = raw.decode("utf-8", errors="replace").strip().strip('"')
                token = raw_s if len(raw_s) > 30 else None
            if not token:
                raise Exception("No access token")

            # Fetch watchlists -- GET /v2/watchlist/list, header `authorizationToken`
            # (raw token, no "Bearer " prefix). See the harvest-side comment for how
            # this was found.
            watchlists = []
            wl_status, wl_raw = _rest("watchlist_list", token=token)
            if wl_status == 200:
                wl_data = json.loads(wl_raw.decode("utf-8", errors="replace"))
                wl_list = ((wl_data.get("results") or {}).get("watchlist")) or []
                for wl in wl_list:
                    if isinstance(wl, dict):
                        wid = wl.get("watchlist_id") or ""
                        if wid:
                            watchlists.append({
                                "id": wid,
                                "name": wl.get("watchlist_name") or "Watchlist",
                                "level": wl.get("wl_level", ""),
                                "category": wl.get("wl_category", ""),
                                "createdDate": wl.get("created_date", ""),
                            })

            res_bytes = json.dumps({"watchlists": watchlists}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(res_bytes)
        except Exception as e:
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e), "watchlists": []}).encode("utf-8"))

    def handle_app_update(self):
        import subprocess
        try:
            res = subprocess.run(["git", "pull"], capture_output=True, text=True, timeout=15)
            if res.returncode == 0:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                pass  # same-origin only
                self.end_headers()
                res_json = {"status": "success", "message": "Application code updated from Git repository successfully!"}
                self.wfile.write(json.dumps(res_json).encode('utf-8'))
            else:
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                pass  # same-origin only
                self.end_headers()
                err_msg = res.stderr or res.stdout or "Git pull command failed."
                res_json = {"status": "error", "message": f"Git update failed: {err_msg.strip()}"}
                self.wfile.write(json.dumps(res_json).encode('utf-8'))
        except Exception as e:
            self.send_response(500)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            res_json = {"status": "error", "message": f"Server error: {str(e)}"}
            self.wfile.write(json.dumps(res_json).encode('utf-8'))

    def handle_firmware_probe(self):
        """Live probe: query per-system firmware + top-level firmware endpoints and return raw results."""
        global _current_token
        token = _current_token
        if not token:
            # Try to get a fresh token from config
            try:
                cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
                refresh_token = cfg.get("refreshToken") or cfg.get("refresh_token")
                if refresh_token:
                    status, raw = _rest("access_token", refresh_token=refresh_token)
                    if status == 200:
                        token_data = json.loads(raw.decode("utf-8", errors="replace"))
                        token = token_data.get("access_token")
                        if token:
                            _current_token = token
            except Exception:
                pass
        if not token:
            self.send_response(401)
            self.send_header('Content-Type', 'application/json')
            pass  # same-origin only
            self.end_headers()
            self.wfile.write(json.dumps({"error": "No token. Harvest first."}).encode())
            return

        results = {}

        # 1. Per-system firmware (first 2 systems)
        _, sys_resp = _gql(token, _Q("probe_per_system_firmware"))
        results["per_system"] = sys_resp

        # 2. Top-level systemFirmwares
        _, sf_resp = _gql(token, _Q("probe_system_firmwares"))
        results["systemFirmwares"] = sf_resp

        # 3. Top-level driveFirmwares
        _, df_resp = _gql(token, _Q("probe_drive_firmwares"))
        results["driveFirmwares"] = df_resp

        # 4. Top-level shelfFirmwares
        _, shf_resp = _gql(token, _Q("probe_shelf_firmwares"))
        results["shelfFirmwares"] = shf_resp

        # 5. Top-level diskQualificationPackages
        _, dqp_resp = _gql(token, _Q("probe_disk_qualification_packages"))
        results["diskQualificationPackages"] = dqp_resp

        # 6. Also check what we have in cached harvest data
        _probe_db = _init_db()
        try:
            cached_data, _ = _load_cached(_probe_db)
        finally:
            _probe_db.close()
        cached_sys = (cached_data or {}).get("systems") or []
        cached_fw_samples = []
        for s in cached_sys[:3]:
            cached_fw_samples.append({
                "serialNumber": s.get("serialNumber"),
                "systemName": s.get("systemName"),
                "systemFirmware": s.get("systemFirmware"),
                "motherboardFirmware": s.get("motherboardFirmware"),
                "diskQualificationPackage": s.get("diskQualificationPackage"),
                "shelves_count": len(s.get("shelves") or []),
                "first_shelf": (s.get("shelves") or [{}])[0] if s.get("shelves") else None,
            })
        results["cached_harvest_samples"] = cached_fw_samples

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        pass  # same-origin only
        self.end_headers()
        self.wfile.write(json.dumps(results, indent=2, default=str).encode())

    def handle_proxy(self, method):
        _proxy_cfg = _api_cfg()["proxy"]
        if self.path in _proxy_cfg["graphql_paths"]:
            # GQL lives on a different host from the REST API
            target_url = _gql_url()
        else:
            # Strip /api prefix, leaving e.g. /watchlist/all or /v2/watchlist/action
            endpoint = self.path[4:]  # removes leading /api

            # If the endpoint already carries an explicit version (/v2/...), use it
            # as-is on the base domain. Otherwise, default to /v1.
            if re.match(r'^/v\d+/', endpoint):
                target_url = f"{_rest_base()}{endpoint}"
            else:
                target_url = f"{_rest_base()}{_proxy_cfg['default_rest_version']}{endpoint}"

        # Read request body data for POST
        content_length = int(self.headers.get('Content-Length', 0))
        req_data = self.rfile.read(content_length) if content_length > 0 else None

        # Clone headers (skipping host and connection to prevent conflicts)
        headers = {}
        for key, val in self.headers.items():
            if key.lower() not in ['host', 'connection', 'content-length', 'accept-encoding']:
                headers[key] = val

        if method == 'POST' and 'Content-Type' not in headers:
            headers['Content-Type'] = 'application/json'

        def _do_proxy_request(ctx):
            """Inner helper: make the proxied request with the given SSL context."""
            req = urllib.request.Request(target_url, data=req_data, headers=headers, method=method)
            with urllib.request.urlopen(req, context=ctx) as response:
                res_data = response.read()
                print(f"  \u2190 {response.status} ({len(res_data)} bytes)", flush=True)
                self.send_response(response.status)
                for key, val in response.getheaders():
                    if key.lower() not in ['transfer-encoding', 'content-encoding', 'access-control-allow-origin']:
                        self.send_header(key, val)
                self.end_headers()
                self.wfile.write(res_data)

        # Query NetApp API using the shared (enterprise-CA-aware) SSL context
        print(f"  >> PROXY {method} {target_url}", flush=True)
        try:
            _do_proxy_request(_ssl_ctx())
        except urllib.error.HTTPError as e:
            res_data = e.read()
            body_preview = res_data[:200].decode('utf-8', errors='replace')
            print(f"  << HTTP {e.code} ERROR: {body_preview}", flush=True)
            # Detect if Zscaler/proxy is blocking at app layer (TLS succeeded but request rejected)
            if e.code in (404, 403, 407) and 'Unsupported endpoint' in body_preview:
                print(f"  [TLS] WARN Corporate proxy blocking this endpoint at application layer.", flush=True)
                print(f"  [TLS]   TLS handshake succeeded but the proxy is filtering the request content.", flush=True)
                print(f"  [TLS]   Ask IT to add '{_rest_host()}' to the SSL inspection bypass list.", flush=True)
            self.send_response(e.code)
            for key, val in e.headers.items():
                if key.lower() not in ['transfer-encoding', 'content-encoding', 'access-control-allow-origin']:
                    self.send_header(key, val)
            self.end_headers()
            self.wfile.write(res_data)
        except ssl.SSLError as e:
            # TLS handshake failed — refresh cert store and retry once
            print(f"  [TLS] SSL error in proxy: {e} — refreshing cert store and retrying...", flush=True)
            _refresh_ssl_ctx()
            try:
                _do_proxy_request(_ssl_ctx())
            except Exception as e2:
                print(f"  << PROXY RETRY FAILED: {e2}", flush=True)
                self.send_response(502)
                self.end_headers()
                self.wfile.write(f"TLS error after cert refresh: {e2}".encode('utf-8'))
        except Exception as e:
            err_str = str(e)
            # Check for TLS-related errors wrapped in urllib exceptions
            if any(k in err_str for k in ('SSL', 'CERTIFICATE', 'certificate verify failed',
                                           'UNABLE_TO_VERIFY', 'DEPTH_ZERO', 'CERT_UNTRUSTED')):
                print(f"  [TLS] TLS-related proxy error: {e} — refreshing cert store and retrying...", flush=True)
                _refresh_ssl_ctx()
                try:
                    _do_proxy_request(_ssl_ctx())
                    return
                except Exception as e2:
                    err_str = str(e2)
            print(f"  << PROXY EXCEPTION: {err_str}", flush=True)
            self.send_response(500)
            self.end_headers()
            self.wfile.write(err_str.encode('utf-8'))


def _backup_command(argv):
    """python server.py --backup [FILE]   write a full backup (default: the backups folder)
       python server.py --restore FILE [--force]   restore a backup on a stopped AutoTAM: use it on a new install to continue where the old one left off"""
    import argparse
    ap = argparse.ArgumentParser(prog="server.py")
    ap.add_argument("--backup", nargs="?", const="", default=None); ap.add_argument("--restore"); ap.add_argument("--force", action="store_true")
    a, _ = ap.parse_known_args(argv)
    if a.backup is None and not a.restore:
        return False
    if a.restore:
        try:
            res = _bk.apply(a.restore, DATA_ROOT, SCRIPT_DIR, _app_version(), a.force, passphrase=os.environ.get(_bk.PASSPHRASE_ENV, ""))
        except _bk.RestoreError as e:
            raise SystemExit("Restore stopped: " + str(e))
        print(f"Restored {res['restored']} files from the backup made {res.get('created')} by version {res.get('appVersion')}.")
        if res.get("safetyBackup"):
            print("The state before the restore was saved in " + str(res["safetyBackup"]))
        print("Start AutoTAM to continue.")
        return True
    res = _bk.create(DATA_ROOT, SCRIPT_DIR, a.backup or None, _app_version(), passphrase=os.environ.get(_bk.PASSPHRASE_ENV, ""))
    print(f"Backup written: {res['path']} ({res['files']} files, {res['bytes'] // 1024 // 1024} MB)")
    return True


def _user_command(argv):
    """python server.py --add-user NAME [--role admin|viewer] | --set-password NAME | --remove-user NAME | --list-users
    The password is read from ARIA_NEW_PASSWORD or prompted for."""
    import argparse, getpass
    ap = argparse.ArgumentParser(prog="server.py")
    ap.add_argument("--add-user"); ap.add_argument("--set-password"); ap.add_argument("--remove-user")
    ap.add_argument("--list-users", action="store_true"); ap.add_argument("--role", default=None, choices=aria_auth.ROLES)
    a, _ = ap.parse_known_args(argv)
    if not (a.add_user or a.set_password or a.remove_user or a.list_users):
        return False
    if AUTH.mode != "local":
        raise SystemExit("User accounts are used when ARIA_AUTH=local.")
    if a.list_users:
        for u in AUTH.list_users():
            print(f"{u['name']:30s} {u['role']:8s} {u.get('created') or ''}")
        return True
    if a.remove_user:
        print("removed" if AUTH.remove_user(a.remove_user) else "no such user")
        return True
    name = a.add_user or a.set_password
    pw = os.environ.get("ARIA_NEW_PASSWORD") or getpass.getpass(f"Password for {name}: ")
    existing = {u["name"].lower(): u for u in AUTH.list_users()}
    role = a.role or (existing.get(name.lower()) or {}).get("role") or "viewer"
    AUTH.set_user(name, pw, role)
    print(f"{'updated' if name.lower() in existing else 'created'} {name} ({role})")
    return True


def main(block=True, port=None):
    """Start AutoTAM. block=False (used by the desktop program) starts serving in a thread and returns the server."""
    global PORT, _enrichment_scheduler, _harvest_scheduler   # module-level: as locals here, every handler and the Settings page saw "no scheduler"
    if port:
        PORT = int(port)
    if _backup_command(sys.argv[1:]):
        sys.exit(0)
    if _user_command(sys.argv[1:]):
        sys.exit(0)
    if BIND_ADDRESS not in ("127.0.0.1", "localhost", "::1") and AUTH.mode == "none" and os.environ.get("ARIA_INSECURE_NO_AUTH") != "1":
        raise SystemExit("Refusing to listen on " + BIND_ADDRESS + " without sign-in. Set ARIA_AUTH=local (or header), or ARIA_INSECURE_NO_AUTH=1 on a trusted private network.")
    # Initialize the cache DB on startup
    db = _init_db()
    # owner settings files are kept in the database too: restore a missing or blank one (a re-installation), save a manually edited one
    try:
        import state_store as _ss
        _mirror_res = _ss.mirror_files(db, _MIRROR_FILES())
        if any(v in ('saved', 'restored') for v in _mirror_res.values()):
            print('  [MIRROR] ' + ', '.join(f'{k}: {v}' for k, v in _mirror_res.items() if v in ('saved', 'restored')), flush=True)
        _ss.watch(_init_db, _MIRROR_FILES(), log=lambda m: print(m, flush=True))
    except Exception as _mir_err:
        print(f'  [MIRROR] not started: {_mir_err}', flush=True)
    cached, meta = _load_cached(db)
    db.close()

    # TLS probe: detect corporate SSL inspection proxies and auto-import CAs
    # This runs in a background thread so it doesn't block server startup
    threading.Thread(
        target=_tls_probe_and_refresh,
        args=(_rest_host(), 443),
        daemon=True,
        name="tls-probe"
    ).start()

    # Advisory scan: run in background if bulletins DB is absent or stale (>12 h old).
    # This ensures the security bulletin database is always fresh without blocking startup.
    def _startup_advisory_scan():
        import time as _time
        _time.sleep(45)  # wait for TLS probe + cert-store rebuild to complete first
        try:
            should_scan = not BULLETINS_PATH.exists()
            if not should_scan:
                try:
                    _bdata = json.loads(BULLETINS_PATH.read_text(encoding='utf-8'))
                    _last = _bdata.get('lastUpdated') or _bdata.get('lastScanned', '')
                    if _last:
                        _last_dt = datetime.fromisoformat(_last.replace('Z', '+00:00'))
                        _age_h = (datetime.now(timezone.utc) - _last_dt).total_seconds() / 3600
                        should_scan = _age_h > 12
                    else:
                        should_scan = True
                except Exception:
                    should_scan = True
            if should_scan:
                print("  [STARTUP] Bulletins DB absent or stale — running background advisory scan...", flush=True)
                scan_and_persist_advisories()
                print("  [STARTUP] Background advisory scan complete.", flush=True)
            else:
                print("  [STARTUP] Bulletins DB is fresh — skipping advisory scan.", flush=True)
        except Exception as _scan_err:
            print(f"  [STARTUP] Advisory scan failed: {_scan_err}", flush=True)

    threading.Thread(target=_startup_advisory_scan, daemon=True, name="startup-advisory-scan").start()

    # StoragePerf (Plumb) integration: pull whichever customer sources are due
    perf_integration.PerfPuller(_init_db).start()

    # Start enrichment scheduler
    try:
        _cfg = json.loads(CONFIG_PATH.read_text(encoding='utf-8')) if CONFIG_PATH.exists() else {}
        if _cfg.get('enrichEnabled', True) and not _dark_on() and not _no_auto_harvest():
            _enrich_interval = int(_cfg.get('enrichIntervalHours', 6))
            _nvd_key = _cfg.get('nvdApiKey') or None
            _kb_interval = int(_cfg.get('kb_interval_hours', 168))
            _enrichment_scheduler = EnrichmentScheduler(interval_hours=_enrich_interval, nvd_api_key=_nvd_key, kb_interval_hours=_kb_interval)
            _enrichment_scheduler.start()
    except Exception as _sched_err:
        print(f'  [STARTUP] Enrichment scheduler failed to start: {_sched_err}', flush=True)

    # Reference updater: sweeps the pages the NetApp Reference Library is built from, compares them with the last read, checks what is new against
    # AutoTAM's own data and keeps the review queue (what the weekly library routine did by hand). Public pages only; no AI.
    try:
        global _library_updater
        _cfg_lu = json.loads(CONFIG_PATH.read_text(encoding='utf-8')) if CONFIG_PATH.exists() else {}
        if _cfg_lu.get('libraryUpdateEnabled', True) and not _dark_on() and not _no_auto_harvest():   # a development server (ARIA_NO_AUTO_HARVEST) must not start the library routine: every audit or test server doing so read the NetApp pages again, each on its own
            _t = str(SCRIPT_DIR / 'tools')
            if _t not in sys.path:
                sys.path.insert(0, _t)
            import library_updater as _lu
            import library_manager as _lm0
            _library_updater = _lu.Scheduler(str(SCRIPT_DIR), _load_config, interval_hours=int(_cfg_lu.get('libraryUpdateIntervalHours', 24)), budget=int(_cfg_lu.get('libraryUpdateBudget', 30)),
                                             on_relevant=lambda: _enrichment_scheduler and _enrichment_scheduler.run_now(), library_manager=_lm0,
                                             log=lambda m: print(m, flush=True), fetch=_lu.make_fetch(_ssl_ctx))
            _library_updater.start(delay=240)
            print('  [LIBRARY] Reference updater scheduled (first sweep in 4 minutes, then every ' + str(int(_cfg_lu.get('libraryUpdateIntervalHours', 24))) + ' h)', flush=True)
    except Exception as _lu_err:
        print(f'  [STARTUP] Reference updater failed to start: {_lu_err}', flush=True)

    # Update check: an installation cloned from the repository fetches (and, in the default mode, fast-forwards) once a day, so it receives the reference data and
    # procedures written on the maintainer machine. Config appUpdateMode: apply (default) | check | off.
    try:
        global _app_updater
        _cfg_au = json.loads(CONFIG_PATH.read_text(encoding='utf-8')) if CONFIG_PATH.exists() else {}
        if str(_cfg_au.get('appUpdateMode') or 'apply') != 'off' and not _dark_on():
            _t = str(SCRIPT_DIR / 'tools')
            if _t not in sys.path:
                sys.path.insert(0, _t)
            import app_updater as _au
            _app_updater = _au.Scheduler(str(SCRIPT_DIR), _load_config, interval_hours=int(_cfg_au.get('appUpdateIntervalHours', 24)), log=lambda m: print(m, flush=True))
            _app_updater.start(delay=180)
            print('  [UPDATE] Update check scheduled (first check in 3 minutes, then every ' + str(int(_cfg_au.get('appUpdateIntervalHours', 24))) + ' h; mode ' + str(_cfg_au.get('appUpdateMode') or 'apply') + ')', flush=True)
    except Exception as _au_err:
        print(f'  [STARTUP] Update check failed to start: {_au_err}', flush=True)

    # Direct collection: the schedule starts only if it was switched on in its own settings (default off); with no source configured it does nothing.
    try:
        _direct_ensure_scheduler()
    except Exception as _d_err:
        print(f'  [STARTUP] Direct collection schedule failed to start: {_d_err}', flush=True)

    # Upkeep: the weekly job that tools/dev/maintenance.py sweep and the link check did by hand (full sweep of the reference sources, approval and
    # verification of procedures, check of the verified links). Public pages only; no AI.
    try:
        global _upkeep
        _cfg_uk = json.loads(CONFIG_PATH.read_text(encoding='utf-8')) if CONFIG_PATH.exists() else {}
        if _cfg_uk.get('upkeepEnabled', True) and not _dark_on():
            _t = str(SCRIPT_DIR / 'tools')
            if _t not in sys.path:
                sys.path.insert(0, _t)
            import upkeep as _uk
            import library_updater as _lu2
            _upkeep = _uk.Scheduler(str(SCRIPT_DIR), _load_config, interval_hours=int(_cfg_uk.get('upkeepIntervalHours', 168)), fetch=_lu2.make_fetch(_ssl_ctx),
                                    busy=lambda: bool(_library_updater and _library_updater.running()), log=lambda m: print(m, flush=True))
            _upkeep.start(delay=900)
            print('  [UPKEEP] Upkeep scheduled (checked every 6 hours, runs weekly)', flush=True)
    except Exception as _uk_err:
        print(f'  [STARTUP] Upkeep failed to start: {_uk_err}', flush=True)

    # Start harvest scheduler -- keeps live Active IQ fleet data (systems,
    # risks, cases, config) fresh on its own timer, independent of whether
    # anyone has the app open. Defaults on: this is the gap the reference-
    # data schedulers above don't cover.
    try:
        _cfg2 = json.loads(CONFIG_PATH.read_text(encoding='utf-8')) if CONFIG_PATH.exists() else {}
        if _cfg2.get('autoHarvestEnabled', True) and not _dark_on() and not _no_auto_harvest():
            _auto_harvest_interval = int(_cfg2.get('autoHarvestIntervalHours', 4))
            _harvest_scheduler = HarvestScheduler(interval_hours=_auto_harvest_interval)
            _harvest_scheduler.start()
    except Exception as _hsched_err:
        print(f'  [STARTUP] Harvest scheduler failed to start: {_hsched_err}', flush=True)

    # Start firmware baselines harvester (runs every 48h in background as fallback)
    def _firmware_harvest_loop():
        """Periodic firmware baseline harvester — checks NetApp docs for newer versions."""
        import time as _fh_time
        _fh_interval = 48 * 3600  # 48 hours
        _fh_data_dir = os.path.join(os.path.dirname(__file__), "data")
        # Wait 5 minutes after startup before first harvest
        _fh_time.sleep(300)
        while True:
            try:
                import sys as _fh_sys
                _tools_dir = os.path.join(os.path.dirname(__file__), "tools")
                if _tools_dir not in _fh_sys.path:
                    _fh_sys.path.insert(0, _tools_dir)
                from firmware_harvester import scheduled_harvest
                print("  [FW-HARVEST] Starting scheduled firmware baseline harvest...", flush=True)
                changes = scheduled_harvest(_fh_data_dir)
                if changes:
                    print(f"  [FW-HARVEST] Baselines updated: {len(changes)} changes", flush=True)
                    for k, v in changes.items():
                        print(f"    {k}: {v.get('old','')} → {v.get('new','')}", flush=True)
                else:
                    print("  [FW-HARVEST] No newer versions found.", flush=True)
            except Exception as _fh_err:
                print(f"  [FW-HARVEST] Harvest failed: {_fh_err}", flush=True)
            _fh_time.sleep(_fh_interval)

    try:
        if _dark_on():
            print('  [DARK SITE] background reference updates and Active IQ syncs are not started; restart AutoTAM after switching dark site mode off', flush=True)
        else:
            threading.Thread(target=_firmware_harvest_loop, daemon=True, name="fw-baseline-harvester").start()
            print("  [STARTUP] Firmware baseline harvester scheduled (48h interval, first run in 5min)", flush=True)
    except Exception as _fh_start_err:
        print(f"  [STARTUP] Firmware harvester failed to start: {_fh_start_err}", flush=True)

    # ── Print reference data freshness banner ──
    _data_dir = os.path.join(os.path.dirname(__file__), 'data')
    print('  [STARTUP] Reference Data Status:', flush=True)
    for _ref_file in ['firmware_baselines.json', 'security_bulletins.json', 'knowledge_base.json',
                       'eoa_database.json', 'imt_interop.json']:
        _ref_path = os.path.join(_data_dir, _ref_file)
        try:
            with open(_ref_path, 'r', encoding='utf-8') as _rf:
                _rdata = json.load(_rf)
            _last = _rdata.get('_lastUpdated') or _rdata.get('lastUpdated') or '?'
            _age = ''
            try:
                from datetime import date as _date_cls
                _d = _date_cls.fromisoformat(_last)
                _days = (_date_cls.today() - _d).days
                _age = f' ({_days}d old)'
            except: pass
            print(f'    {_ref_file:35s}: {_last}{_age}', flush=True)
        except FileNotFoundError:
            print(f'    {_ref_file:35s}: [NOT FOUND]', flush=True)
        except Exception as _ref_err:
            print(f'    {_ref_file:35s}: [ERROR: {_ref_err}]', flush=True)

    try:
        _n_seed = _seed_enrich_cache()
        if _n_seed:
            print(f"  [REFERENCE] {_n_seed} enrichment entries loaded from the pack shipped with the program", flush=True)
    except Exception as _se:
        print(f"  [REFERENCE] enrichment seed not loaded: {_se}", flush=True)
    print(f"Starting CORS Proxy Web Server on port {PORT}...")
    if cached:
        print(f"  [CACHE] Found cached data: {meta['system_count']} systems (last sync: {meta['harvested_at']})")
    else:
        print(f"  [CACHE] No cached data — first harvest will be from API")
    print(f"Access the dashboard at http://localhost:{PORT}  (listening on {BIND_ADDRESS}:{PORT}, sign-in: {AUTH.mode})")

    # ThreadingHTTPServer instead of plain HTTPServer: the single-threaded
    # server could only handle one request at a time, so a slow request
    # (an external enrichment fetch, a large deliverable render, a
    # long-running report query) blocked every other client -- including
    # /api/sync-status polls -- until it finished. Request handlers already
    # open/close their own short-lived SQLite connection per call (see
    # _init_db()) rather than sharing one across requests, and the module's
    # few pieces of shared mutable state (_is_syncing, the enrichment
    # scheduler's _running/_kb_running flags) are already guarded by
    # threading.Lock, so this is a safe drop-in swap, not a rewrite.
    # daemon_threads=True so in-flight request threads don't block process
    # shutdown on Ctrl+C.
    def _backup_scheduler():   # a scheduled backup is checked every hour; the schedule is the owner's setting (Settings > Backup)
        while True:
            try:
                res = _bk.run_if_due(DATA_ROOT, SCRIPT_DIR, _app_version())
                if res:
                    print(f"  [BACKUP] scheduled backup {res}", flush=True)
            except Exception as _be:
                print(f"  [BACKUP] scheduled backup failed: {_be}", flush=True)
            time.sleep(3600)
    threading.Thread(target=_backup_scheduler, daemon=True, name="autotam-backup").start()
    # The default listen queue holds 5 waiting connections. A tab coming back after a long absence opens many connections at once (page,
    # scripts, status polls, retries); with a short queue Windows refuses the overflow and the browser shows "cannot connect" while the server is up.
    http.server.ThreadingHTTPServer.request_queue_size = 128
    server = http.server.ThreadingHTTPServer((BIND_ADDRESS, PORT), ProxyHTTPRequestHandler)
    server.daemon_threads = True
    if not block:
        threading.Thread(target=server.serve_forever, daemon=True, name="aria-http").start()
        return server
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
        server.server_close()


# ── Console colours ──────────────────────────────────────────────────────────
# The server window colours each line by what it is, and the same text is written without colour to data/server_console.log (replaced at each
# start) so a session or a support person can read it. Colour is used only on a real console; NO_COLOR or ARIA_COLOR=0 switches it off.
_C_RESET = "\x1b[0m"
_C_RULES = (   # first match wins: (test on the line, colour)
    (re.compile(r"Resuming an interrupted harvest"), "[32m"),                                                          # green: resuming, nothing is lost
    (re.compile(r"Traceback|Error|ERROR|FATAL|failed:|serial resolve failed|\b5\d\d -"), "\x1b[1;31m"),                        # bold red: something broke
    (re.compile(r"WARNING|warning|skipping|failed|Privilege block|\b4\d\d -|not saved|interrupted"), "\x1b[33m"),               # yellow: worth a look
    (re.compile(r"^\s*\d+\.\d+\.\d+\.\d+ - - \["), "\x1b[90m"),                                                               # grey: web requests
    (re.compile(r"\[AUDIT\]|\[HTTP\]|\[SYNC-STATUS\]"), "\x1b[90m"),
    (re.compile(r"Resuming|Done in|Saved harvest|\[SNAPSHOT\]|\[REPORTING\]|\[CACHE\]|Authenticated OK|complete"), "\x1b[32m"),   # green: finished or saved
    (re.compile(r"\[HARVEST\]|\[MULTI-ACCOUNT\]|\[BACKGROUND\]|\[AUTO-HARVEST\]"), "\x1b[36m"),                               # cyan: the Active IQ harvest
    (re.compile(r"\[ENRICH\]|\[SCAN\]|\[LIBRARY\]|\[UPKEEP\]|\[FW-HARVEST\]|\[BULLETINS\]|\[REFERENCE\]|\[ASUP\]"), "\x1b[35m"),  # magenta: reference data
    (re.compile(r"\[DIRECT\]|\[PERF\]"), "\x1b[34m"),                                                                         # blue: direct collection
)


class _ConsoleTee:
    """Wraps stdout/stderr: complete lines are coloured on the console and copied without colour to the log file."""

    def __init__(self, stream, logfile, lock, colour):
        self._s, self._log, self._lock, self._colour, self._buf = stream, logfile, lock, colour, ""

    def _line(self, line):
        out = line
        if self._colour:
            for rx, col in _C_RULES:
                if rx.search(line):
                    out = col + line + _C_RESET
                    break
        try:
            self._s.write(out + "\n")
            if self._log:
                self._log.write(line + "\n")
        except Exception:
            pass

    def write(self, text):
        with self._lock:
            self._buf += str(text)
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                self._line(line.rstrip("\r"))
        return len(text)

    def flush(self):
        with self._lock:
            try:
                self._s.flush()
                if self._log:
                    self._log.flush()
            except Exception:
                pass

    def __getattr__(self, name):
        return getattr(self._s, name)


def _install_console():
    """Colour the server window and keep data/server_console.log. Only on a real console (or with ARIA_CONSOLE_LOG=1)."""
    try:
        tty = bool(sys.stdout and sys.stdout.isatty())
        if not (tty or os.environ.get("ARIA_CONSOLE_LOG") == "1"):
            return
        colour = tty and not os.environ.get("NO_COLOR") and os.environ.get("ARIA_COLOR", "1") != "0"
        if colour and os.name == "nt":
            os.system("")   # switches the Windows console to understand colour codes
        folder = DATA_ROOT / "data"
        try:
            _log_path = (folder if folder.is_dir() else DATA_ROOT) / "server_console.log"
            # Appended across restarts (not truncated) so the last lines of a crash are still there to read at the next
            # start -- truncating on every start was destroying the one trace of why the previous run stopped.
            # Still capped so the file doesn't grow without bound over months of normal restarts.
            _mode = "w" if (_log_path.exists() and _log_path.stat().st_size > 5 * 1024 * 1024) else "a"
            log = open(_log_path, _mode, encoding="utf-8", errors="replace")
            log.write("\n" + "=" * 70 + f"\n[START] {datetime.now().isoformat(timespec='seconds')}  pid={os.getpid()}\n" + "=" * 70 + "\n")
            log.flush()
        except OSError:
            log = None
        lock = threading.Lock()
        sys.stdout = _ConsoleTee(sys.__stdout__, log, lock, colour)
        sys.stderr = _ConsoleTee(sys.__stderr__, log, lock, colour)
        if colour:
            print("  Console colours: red = error, yellow = warning, green = done or saved, cyan = Active IQ harvest, magenta = reference data, blue = direct collection, grey = web requests", flush=True)
    except Exception:
        pass


if __name__ == '__main__':
    _install_console()
    try:
        main()
    except KeyboardInterrupt:
        # Ctrl+C during startup (before serve_forever installs its own handler) is still a deliberate stop, not a crash.
        print("\nStopping server.", flush=True)
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        print("[FATAL] server exiting after an unhandled error (see traceback above)", flush=True)
        sys.exit(1)   # non-zero exit tells start_dashboard.bat this was a crash, not a deliberate stop, so it restarts
