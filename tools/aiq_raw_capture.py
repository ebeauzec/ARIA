"""Raw capture of everything Active IQ publishes.

The normal harvest asks for the fields AutoTAM uses today. This module asks, once a week after the harvest, for EVERY field the public Active IQ GraphQL schema
offers on the systems and on the account-level queries, and keeps the answers in the database (table `aiq_raw`) exactly as received, so that what to do with them
can be decided later without another harvest. Nothing here feeds the screens or the documents.

How it works
  * The schema is the public one (Apollo GraphOS Studio, no sign-in), kept in data/aiq_schema.graphql and refreshed weekly; offline it uses the kept copy.
  * For every system type (ONTAPSystem, SantricitySystem, StorageGrid, ...) the field selection is generated from the schema: every scalar and enum, and every object
    down to MAX_DEPTH levels, skipping a field that needs a required argument and a type that would loop back on itself. The fields are packed into queries of
    limited size; a field that is big or paged gets a query of its own.
  * One sweep over the systems (all product types, all states, StorageGRID nodes) per query pack, with a page size that halves after a timeout.
  * The account-level queries (customers, sites, clusters, cases, summaries, firmware lists, ...) are captured the same way, paged up to a cap.
  * A value is stored again only when it changed: each row has a content hash, `first_seen` and `last_seen`, so the table is a history of changes.
  * Never captured: user, role and token administration (personal data and credentials), and every mutation.

Needs graphql-core (pure Python). Without it, or without a schema, the capture does nothing and says so.
"""
import datetime
import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.request
import zlib
from pathlib import Path

try:
    import vendor_path  # noqa: F401  (the graphql-core copy shipped in vendor/)
except ImportError:
    pass

SCHEMA_GRAPH, SCHEMA_VARIANT = "ActiveIQ-Graph-Prd-API", "current"
MAX_DEPTH = 4
PACK_CHARS = 1800          # a pack of light fields stays under this many characters of selection
PACK_FIELDS = 6
SKIP_ROOTS = {"aggregates", "users", "roles", "userPreferences", "user", "userInfo", "patTokens", "myPatTokens"}
# Account-level queries the normal harvest already asks for (api_queries.json). The capture is for discovery, so it does not repeat them: cases, clusters and customers
# alone were 9,400 of 9,700 calls in one run. Their fields are compared with the harvest's own selections later; per-system fields are still captured by the sweeps.
HARVEST_ROOTS = {"ONTAPSystemCapacity", "StorageGridCapacityExceededForecast", "caseSummary", "cases", "clusters", "customers", "diskQualificationPackages", "driveFirmwares",
                 "energyConsumptionMetrics", "osVersions", "recommendations", "riskInstances", "riskMeta", "risks", "risksCount", "securityFiles", "shelfFirmwares", "sites",
                 "successPlan", "summary", "sustainabilityScore", "systemAutoUpdates", "systemContractRenewals", "systemFiles", "systemFirmwares", "volumes", "workloadSummary"}
# "aggregates" at the account level asks for the whole fleet in one call and always times out (HTTP 504); the per-system sweeps already capture it (ONTAPSystem, CloudVolumeONTAP)
# Fields Active IQ declares non-nullable and then answers with null: one such field empties the whole object that holds it (workloads came back with nothing because of
# Aggregate.snapLockMode). Written as Type.field; more are learned during a run (aiq_raw_state "broken_fields") and kept for the next one.
BROKEN_FIELDS = {"Aggregate.snapLockMode"}
SKIP_FIELDS = {"risks"}    # per-system risk lists: the harvest has its own, much more careful risk queries
ROOT_PAGES = 40            # pages of 100 kept from one account-level list
MIN_INTERVAL = 1.1         # seconds between calls: about 270 per 5 minutes, just under NetApp's 300 (the harvest shares that allowance: do not run both at once)
ALL_PRODUCT_TYPES = "FILER, SWApp, NON_FILER, UNKNOWN, SWITCH, AIDE_DCN, SOFTWARE_SERVICES"

SAMPLE_SYSTEMS = int(os.environ.get("ARIA_RAW_SAMPLE", "300") or 0)    # a discovery (full) capture reads about this many systems per sweep: to learn which fields hold values, not every system is needed (0: every system)
FULL_EVERY_DAYS = 28       # a full capture (every published field) this often; between, only the fields that gave values and the fields that are new or changed
SCHEMA = None
SYSTEM_TYPES = {"CloudVolumeONTAP", "DCNSystem", "ONTAPSystem", "SantricitySystem", "StorageGrid", "StorageGridChildNode", "StorageGridNode"}


# ── schema ──────────────────────────────────────────────────────────────────────────────────
def _fetch_sdl(timeout=60):
    q = 'query { graph(id:"%s") { variant(name:"%s") { latestPublication { publishedAt schema { document } } } } }' % (SCHEMA_GRAPH, SCHEMA_VARIANT)
    req = urllib.request.Request("https://graphql.api.apollographql.com/api/graphql", json.dumps({"query": q}).encode(),
                                 {"content-type": "application/json", "origin": "https://studio.apollographql.com"})
    pub = json.load(urllib.request.urlopen(req, timeout=timeout))["data"]["graph"]["variant"]["latestPublication"]
    return pub["schema"]["document"], pub["publishedAt"]


def load_schema(data_dir, max_age_days=7, fetch=True):
    """The public schema as a graphql-core schema, from the kept copy when it is recent, else fetched; the kept copy is used when the fetch fails. None when neither works."""
    try:
        from graphql import build_schema
    except Exception:
        return None, "graphql-core is not installed"
    path = Path(data_dir) / "aiq_schema.graphql"
    meta = Path(data_dir) / "aiq_schema.json"
    fresh = path.exists() and (time.time() - path.stat().st_mtime) < max_age_days * 86400
    sdl, published = None, None
    if fetch and not fresh:
        try:
            sdl, published = _fetch_sdl()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(sdl, encoding="utf-8")
            meta.write_text(json.dumps({"publishedAt": published, "fetchedAt": _utcnow().isoformat() + "Z"}), encoding="utf-8")
        except Exception as e:
            sdl = None
            note = f"the schema could not be fetched ({str(e)[:80]})"
    if sdl is None and path.exists():
        sdl = path.read_text(encoding="utf-8")
        try:
            published = json.loads(meta.read_text(encoding="utf-8")).get("publishedAt")
        except Exception:
            published = None
    if sdl is None:
        return None, "no schema available (offline and none kept)"
    try:
        return build_schema(sdl), published
    except Exception as e:
        return None, "the schema could not be read: " + str(e)[:80]


# ── selection generator ─────────────────────────────────────────────────────────────────────
def _named(t):
    while hasattr(t, "of_type"):
        t = t.of_type
    return t


def _is_list(t):
    while hasattr(t, "of_type"):
        if t.__class__.__name__ == "GraphQLList":
            return True
        t = t.of_type
    return False


def _kind(t):
    from graphql import is_leaf_type, is_object_type, is_interface_type, is_union_type
    if is_leaf_type(t):
        return "leaf"
    if is_object_type(t) or is_interface_type(t):
        return "obj"
    if is_union_type(t):
        return "union"
    return "other"


def selection(schema, gtype, depth=0, path=(), skip=()):
    """The selection set (without braces) for every field of `gtype` that can be asked for without arguments. '' when there is nothing to ask."""
    from graphql import is_object_type, is_interface_type, is_union_type
    parts = []
    if is_union_type(gtype):
        for pt in sorted(gtype.types, key=lambda x: x.name):
            inner = selection(schema, pt, depth, path, skip)
            if inner:
                parts.append("... on %s { %s }" % (pt.name, inner))
        return "__typename " + " ".join(parts) if parts else ""
    for name in sorted(gtype.fields):
        if name in skip or name.startswith("__") or (gtype.name + "." + name) in BROKEN_FIELDS:
            continue
        f = gtype.fields[name]
        txt = field_text(schema, name, f, depth, path + (gtype.name,))
        if txt:
            parts.append(txt)
    if is_interface_type(gtype) and depth < MAX_DEPTH:   # what the implementing types add to the interface (at every depth the query reaches: the adapters of a system sit three levels down, and their firmware revision is on the implementing type only)
        base = set(gtype.fields)
        for pt in sorted(schema.get_possible_types(gtype), key=lambda x: x.name):
            extra = []
            for name in sorted(set(pt.fields) - base):
                if (pt.name + "." + name) in BROKEN_FIELDS:
                    continue
                txt = field_text(schema, name, pt.fields[name], depth, path + (gtype.name, pt.name))
                if txt:
                    extra.append(txt)
            if extra:
                parts.append("... on %s { %s }" % (pt.name, " ".join(extra)))
    return " ".join(parts)


def field_text(schema, name, f, depth, path):
    """One field as query text: scalars by name, objects with their own selection (limited depth, no loops), paged fields with a page size."""
    from graphql import Undefined
    for a in f.args.values():
        if a.type.__class__.__name__ == "GraphQLNonNull" and a.default_value is Undefined:
            return ""
    nt = _named(f.type)
    kind = _kind(nt)
    if kind == "obj" and (nt.name == "System" or nt.name in SYSTEM_TYPES) and path and path[0] in SYSTEM_TYPES:
        return ""    # a link to another system (partner, DR partner, a cluster's systems): that system is captured on its own
    args = ""
    if "pageSize" in f.args:
        args = "(pageSize: 200)"
    if kind == "leaf":
        return name + args
    if kind == "other" or depth + 1 >= MAX_DEPTH or nt.name in path:
        return ""
    inner = selection(schema, nt, depth + 1, path, ())
    return "%s%s { %s }" % (name, args, inner) if inner else ""


# ── packs ───────────────────────────────────────────────────────────────────────────────────
def system_types(schema):
    return sorted((t.name for t in schema.get_possible_types(schema.type_map["System"])))


def type_fields(schema, tname, only=None):
    """(scalars_text, [(field, text)...]) for one system type; the objects are the fields with a selection of their own."""
    t = schema.type_map[tname]
    scalars, objs = [], []
    for name in sorted(t.fields):
        if name in SKIP_FIELDS or name.startswith("__") or (tname + "." + name) in BROKEN_FIELDS:
            continue
        if only is not None and (tname + "." + name) not in only:
            continue
        txt = field_text(schema, name, t.fields[name], 0, (tname,))
        if not txt:
            continue
        txt = "%s__%s: %s" % (tname, name, txt)      # an alias per type: two types may give one field name different types
        (scalars if _kind(_named(t.fields[name].type)) == "leaf" else objs).append((name, txt))
    return scalars, objs


def build_packs(schema, only=None):
    """Packs of fields per system type: [{type, fields:[names], text, heavy}]. The scalars of a type are one pack; light objects are packed together, a big or paged one is alone."""
    packs = []
    for tname in system_types(schema):
        scalars, objs = type_fields(schema, tname, only)
        if scalars:
            packs.append({"type": tname, "fields": ["_scalars"], "names": [n for n, _ in scalars], "text": " ".join(t for _, t in scalars), "heavy": False, "items": list(scalars), "chunk": 0})
        cur, size = [], 0
        for name, txt in sorted(objs, key=lambda x: len(x[1])):
            heavy = len(txt) > 700 or "pageSize" in txt
            if heavy:
                packs.append({"type": tname, "fields": [name], "names": [name], "text": txt, "heavy": True, "items": [(name, txt)], "chunk": 0})
                continue
            if cur and (size + len(txt) > PACK_CHARS or len(cur) >= PACK_FIELDS):
                packs.append({"type": tname, "fields": [n for n, _ in cur], "names": [n for n, _ in cur], "text": " ".join(t for _, t in cur), "heavy": False, "items": list(cur), "chunk": 0})
                cur, size = [], 0
            cur.append((name, txt))
            size += len(txt)
        if cur:
            packs.append({"type": tname, "fields": [n for n, _ in cur], "names": [n for n, _ in cur], "text": " ".join(t for _, t in cur), "heavy": False, "items": list(cur), "chunk": 0})
    return packs


# Gateway limit: requests whose body is over about 8 KB are refused with an HTTP 403 page (the first live capture sent up to 9 KB and not one call succeeded),
# so a sweep stays well below it (the JSON body is a little larger than the query text).
SWEEP_CHARS = 5500


def inventory(schema):
    """{ "Type.field": type } for every field of the system types and every account-level query: what 'new or changed field' is measured against."""
    inv = {}
    for tname in system_types(schema):
        for name, f in schema.type_map[tname].fields.items():
            inv[tname + "." + name] = str(f.type)
    for name, f in schema.type_map["Query"].fields.items():
        inv["Query." + name] = str(f.type)
    return inv


def _has_value(v):
    """True when a captured value holds something: not null, not an empty text, list or object (0 and false are values)."""
    if v is None or v == "" or v == [] or v == {}:
        return False
    if isinstance(v, dict):
        return any(_has_value(x) for x in v.values())
    if isinstance(v, list):
        return any(_has_value(x) for x in v)
    return True


def useful_from_db(db, acct):
    """What the stored values say gave something: ({ 'Type.field' }, { account query labels }) from the latest rows."""
    fields, roots = set(), set()
    for tn, f, z in db.execute("SELECT typename, field, data_z FROM aiq_raw WHERE account_id=? AND is_latest=1", (acct,)):
        try:
            v = json.loads(zlib.decompress(z).decode("utf-8"))
        except Exception:
            continue
        if f.startswith("root:"):
            if _has_value(v):
                roots.add(f[5:].rsplit(":", 2)[0])
            continue
        if f == "_scalars" or f.startswith("_scalars."):
            for k, x in (v or {}).items():
                if _has_value(x):
                    fields.add("%s.%s" % (tn, re.sub(r"^%s__" % re.escape(tn), "", k)))
        elif _has_value(v):
            fields.add("%s.%s" % (tn, f))
    return fields, roots


def alias_count(text):
    """Aliases in a piece of query text (the capture names every field Type__field)."""
    return len(re.findall(r"\b\w+__\w+:", text))


def child_packs(schema, pk):
    """A pack of ONE object field that Active IQ refuses even alone (field count): the same field read as separate pieces, one per child object and one for the scalar children together.
    Every piece keeps the whole path to its own values, so nothing is dropped; an empty list when the pack is not one object field or has no children to split by."""
    if len(pk.get("items") or []) != 1 or pk["fields"] == ["_scalars"]:
        return []
    fname = pk["fields"][0]
    gt = schema.type_map.get(pk["type"])
    f = gt.fields.get(fname) if gt else None
    if f is None:
        return []
    nt = _named(f.type)
    if _kind(nt) != "obj":
        return []
    args = "(pageSize: 200)" if "pageSize" in f.args else ""
    leaves, objs = [], []
    for cname in sorted(nt.fields):
        if cname.startswith("__") or (nt.name + "." + cname) in BROKEN_FIELDS:
            continue
        txt = field_text(schema, cname, nt.fields[cname], 0, (pk["type"], nt.name))      # a fresh depth budget: each piece is its own query, so the disks and shelves inside it are reached
        if not txt:
            continue
        (leaves if _kind(_named(nt.fields[cname].type)) == "leaf" else objs).append((cname, txt))
    out = []
    pieces = ([("_leaves", " ".join(t for _, t in leaves))] if leaves else []) + objs
    if len(pieces) < 2:
        return []
    for cname, txt in pieces:
        key = "%s.%s" % (fname, cname)
        out.append({"type": pk["type"], "fields": [key], "names": [key], "heavy": True, "chunk": 0, "items": [(key, txt)],
                    "text": "%s__%s__%s: %s%s { %s }" % (pk["type"], fname, cname, fname, args, txt)})
    return out


def split_pack(p, cap):
    """A pack with more aliases than the service accepts in one query becomes several packs (scalars: chunks of the same _scalars set, stored as _scalars, _scalars.2 ...)."""
    if not cap or alias_count(p["text"]) <= cap or len(p.get("items") or []) < 2:
        return [p]
    groups, cur, n = [], [], 0
    for name, txt in p["items"]:
        a = alias_count(txt)
        if cur and n + a > cap:
            groups.append(cur)
            cur, n = [], 0
        cur.append((name, txt))
        n += a
    if cur:
        groups.append(cur)
    scal = p["fields"] == ["_scalars"]
    return [dict(p, items=c, names=[x for x, _ in c], fields=(["_scalars"] if scal else [x for x, _ in c]), text=" ".join(y for _, y in c), chunk=(i if scal else 0))
            for i, c in enumerate(groups)]


def sweeps(packs, alias_cap=None):
    """Query sweeps: one pass over the systems serves the packs of several system types. Packs are taken in turn per type (light first) and added to a sweep while it stays under
    SWEEP_CHARS (and alias_cap aliases, when the service has shown a limit) and holds no pack of the same type twice."""
    packs = [q for p in packs for q in split_pack(p, alias_cap)]
    by_type = {}
    for p in packs:
        by_type.setdefault(p["type"], []).append(p)
    for lst in by_type.values():
        lst.sort(key=lambda p: (p["heavy"], len(p["text"])))
    todo = [p for k in range(max((len(v) for v in by_type.values()), default=0)) for v in by_type.values() for p in v[k:k + 1]]
    out = []
    while todo:
        cur, size, types, rest, al = [], 0, set(), [], 0
        for p in todo:
            n = len(p["text"]) + 40
            a = alias_count(p["text"])
            if p["type"] in types or (cur and size + n > SWEEP_CHARS) or (alias_cap and cur and al + a > alias_cap):
                rest.append(p)
                continue
            cur.append(p)
            size += n
            al += a
            types.add(p["type"])
        out.append(cur)
        todo = rest
    return out


# The harvest's own systems query asks for pageSize, includeStorageGridNodes and the watchlist, and reads the other product types in a second pass with
# productTypes. The first capture asked for all of them at once with includeAllStates: Active IQ answered every call with an empty list and no error.
OTHER_PRODUCT_TYPES = "NON_FILER, UNKNOWN, SWITCH, AIDE_DCN"


def sweep_query(sweep, page_size, cursor=None, watchlist=None, product_types=None):
    frags = " ".join("... on %s { %s }" % (p["type"], p["text"]) for p in sweep)
    args = "pageSize: %d, includeStorageGridNodes: true" % page_size
    if product_types:
        args += ", productTypes: [%s]" % product_types
    if cursor:
        args += ', after: "%s"' % cursor
    if watchlist:
        args += ', watchlistId: "%s"' % watchlist
    return "{ systems(%s) { totalCount cursor systems { serialNumber systemId __typename %s } } }" % (args, frags)


_INTS = {"limit": "100", "thresholdCapacityPercentage": "80", "maxDaysSinceCreated": "365"}
_INT_LISTS = {"capacityForecastIntervalMonth": "[3, 6]"}      # the service accepts 0 to 6
_BOOLS = {"distinctMajorOSVersions": "false"}


def _required_args(schema, f):
    """Text for each required argument, or None when one cannot be filled; an enum argument gives one variant per value: [(label, 'arg: value, ...')]."""
    from graphql import Undefined, is_enum_type, is_list_type, is_non_null_type
    fixed, variants = [], []
    for an, a in f.args.items():
        if not (a.type.__class__.__name__ == "GraphQLNonNull" and a.default_value is Undefined):
            continue
        t = a.type.of_type
        listy = t.__class__.__name__ == "GraphQLList"
        nt = _named(a.type)
        if is_enum_type(nt):
            vals = list(nt.values)
            if listy:
                fixed.append("%s: [%s]" % (an, ", ".join(vals)))
            else:
                variants.append((an, vals))
        elif nt.name == "Boolean":
            fixed.append("%s: %s" % (an, _BOOLS.get(an, "true")))
        elif nt.name == "Int" and listy and an in _INT_LISTS:
            fixed.append("%s: %s" % (an, _INT_LISTS[an]))
        elif nt.name == "Int" and not listy and an in _INTS:
            fixed.append("%s: %s" % (an, _INTS[an]))
        else:
            return None
    out = [("", ", ".join(fixed))]
    for an, vals in variants:
        out = [(lab + ("," if lab else "") + v, (base + ", " if base else "") + "%s: %s" % (an, v)) for lab, base in out for v in vals]
    return out


def root_groups(schema):
    """The account-level queries worth capturing: [{name, label, fixed, paged, scoped, text}]; required arguments are filled (all product types and states, ...)."""
    out = []
    q = schema.type_map["Query"]
    for name in sorted(q.fields):
        if name in SKIP_ROOTS or name in HARVEST_ROOTS or name == "systems":
            continue
        f = q.fields[name]
        nt = _named(f.type)
        if _kind(nt) == "leaf":
            continue
        variants = _required_args(schema, f)
        if variants is None:
            continue
        inner = selection(schema, nt, 1, ("Query",), ())
        if not inner:
            continue
        argdefs = {}
        for an, a in f.args.items():
            an_t = _named(a.type)
            argdefs[an] = (an_t.name, a.type.__class__.__name__ == "GraphQLList" or getattr(a.type, "of_type", None).__class__.__name__ == "GraphQLList",
                           list(an_t.values) if hasattr(an_t, "values") and an_t.__class__.__name__ == "GraphQLEnumType" else [])
        for lab, fixed in variants:
            out.append({"name": name, "label": name + (":" + lab if lab else ""), "fixed": fixed, "paged": "after" in f.args and "pageSize" in f.args,
                        "scoped": "watchlistId" in f.args, "text": inner, "args": argdefs})
    return out


def fill_argument(defn, name):
    """'name: value' for an argument the service says is required although the schema does not (maxDaysSinceCreated), or None when no sensible value exists."""
    tname, listy, enums = defn
    if enums:
        v = enums[0]
    elif tname == "Boolean":
        v = "true"
    elif tname == "Int":
        v = _INTS.get(name) or ("365" if "day" in name.lower() else "6" if "month" in name.lower() else "100")
    elif tname == "Float":
        v = "1"
    else:
        return None
    return "%s: %s" % (name, "[%s]" % v if listy else v)


def root_query(g, page_size=100, cursor=None, watchlist=None):
    args = [g["fixed"]] if g.get("fixed") else []
    if g["paged"]:
        args.append("pageSize: %d" % page_size)
        if cursor:
            args.append('after: "%s"' % cursor)
    if watchlist and g["scoped"]:
        args.append('watchlistId: "%s"' % watchlist)
    return "{ %s%s { %s } }" % (g["name"], "(%s)" % ", ".join(args) if args else "", g["text"])


# ── database ────────────────────────────────────────────────────────────────────────────────
def init_db(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS aiq_raw (
            account_id   TEXT NOT NULL,
            serial_number TEXT NOT NULL,
            typename     TEXT DEFAULT '',
            field        TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            data_z       BLOB NOT NULL,
            first_seen   TEXT NOT NULL,
            last_seen    TEXT NOT NULL,
            is_latest    INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (account_id, serial_number, field, content_hash)
        );
        CREATE INDEX IF NOT EXISTS idx_aiq_raw_latest ON aiq_raw(account_id, is_latest);
        CREATE INDEX IF NOT EXISTS idx_aiq_raw_serial ON aiq_raw(serial_number);
        CREATE TABLE IF NOT EXISTS aiq_raw_runs (
            run_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id   TEXT NOT NULL,
            started_at   TEXT NOT NULL,
            finished_at  TEXT,
            status       TEXT,
            schema_published TEXT,
            summary_json TEXT
        );
        CREATE TABLE IF NOT EXISTS aiq_raw_progress (
            account_id TEXT NOT NULL,
            plan       TEXT NOT NULL,
            unit       TEXT NOT NULL,
            done_at    TEXT,
            PRIMARY KEY (account_id, plan, unit)
        );
        CREATE TABLE IF NOT EXISTS aiq_raw_state (
            account_id TEXT NOT NULL,
            k          TEXT NOT NULL,
            v          TEXT,
            PRIMARY KEY (account_id, k)
        );
    """)


def _state_get(db, acct, k):
    r = db.execute("SELECT v FROM aiq_raw_state WHERE account_id=? AND k=?", (acct, k)).fetchone()
    return r[0] if r else None


def _state_set(db, acct, k, v):
    db.execute("INSERT OR REPLACE INTO aiq_raw_state (account_id, k, v) VALUES (?,?,?)", (acct, k, v))
    db.commit()


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class Store:
    """Writes captured values, keeping a row only when the value changed since the last capture."""

    def __init__(self, db, account_id, today=None):
        self.db, self.acct = db, account_id
        self.today = today or datetime.date.today().isoformat()
        self.latest = {(r[0], r[1]): r[2] for r in db.execute("SELECT serial_number, field, content_hash FROM aiq_raw WHERE account_id=? AND is_latest=1", (account_id,))}
        self.new = self.changed = self.same = 0

    def put(self, serial, typename, field, obj):
        if obj is None:
            return
        blob = _canon(obj)
        h = hashlib.sha1(blob.encode("utf-8")).hexdigest()
        key = (serial, field)
        old = self.latest.get(key)
        if old == h:
            self.db.execute("UPDATE aiq_raw SET last_seen=? WHERE account_id=? AND serial_number=? AND field=? AND content_hash=?", (self.today, self.acct, serial, field, h))
            self.same += 1
            return
        if old is not None:
            self.db.execute("UPDATE aiq_raw SET is_latest=0 WHERE account_id=? AND serial_number=? AND field=? AND content_hash=?", (self.acct, serial, field, old))
            self.changed += 1
        else:
            self.new += 1
        self.db.execute("INSERT OR REPLACE INTO aiq_raw VALUES (?,?,?,?,?,?,?,?,1)", (self.acct, serial, typename or "", field, h, zlib.compress(blob.encode("utf-8"), 6), self.today, self.today))
        self.latest[key] = h


def read_latest(db, serial, field=None):
    """The latest captured values for a system: {field: object}."""
    q = "SELECT field, data_z FROM aiq_raw WHERE serial_number=? AND is_latest=1" + (" AND (field=? OR field LIKE ?)" if field else "")
    args = (serial, field, field + ".%") if field else (serial,)
    out = {}
    for f, z in db.execute(q, args):
        v = json.loads(zlib.decompress(z).decode("utf-8"))
        if f.startswith("_scalars."):          # one more chunk of the scalars (the service limits the aliases in a query)
            out.setdefault("_scalars", {}).update(v)
        elif f == "_scalars":
            out["_scalars"] = dict(v, **out.get("_scalars", {}))
        else:
            out[f] = v
    return out


# ── the capture ─────────────────────────────────────────────────────────────────────────────
class NothingReturned(Exception):
    """Calls succeed but no system comes back: stop instead of spending the whole budget."""


_NON_NULL_RX = re.compile(r"non-nullable field ([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)")


def _non_nullable(resp):
    """Type.field names Active IQ reported as 'Cannot return null for non-nullable field Type.field'."""
    out = []
    for e in (resp.get("errors") or []) if isinstance(resp, dict) else []:
        for m in _NON_NULL_RX.finditer(str((e or {}).get("message") or "")):
            b = m.group(1) + "." + m.group(2)
            if b not in out:
                out.append(b)
    return out


def _drop_block(text, start):
    """text with the selection set that begins at the first '{' at or after `start` removed (balanced braces); text unchanged when there is none."""
    i = text.find("{", start)
    if i < 0:
        return text
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[:start] + text[j + 1:]
    return text


def _without_fields(text, names):
    """The query text without these fields: the name, its arguments and, when it is an object, its whole selection set (a selection left behind would attach to the field before it and
    Active IQ answers HTTP 400 'must not have a selection'). An alias left with nothing after it, and an object left with an empty selection, go too."""
    for n in names:
        rx = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])")
        while True:
            m = rx.search(text)
            if not m:
                break
            end = m.end()
            k = end
            while k < len(text) and text[k] in " \t\r\n":
                k += 1
            if k < len(text) and text[k] == "(":
                depth, j = 0, k
                while j < len(text):
                    if text[j] == "(":
                        depth += 1
                    elif text[j] == ")":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                k = j + 1
                while k < len(text) and text[k] in " \t\r\n":
                    k += 1
            if k < len(text) and text[k] == "{":
                text = _drop_block(text, m.start())
            else:
                text = text[:m.start()] + text[k:]
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"[A-Za-z0-9]+__[A-Za-z0-9_]+:\s*(?=[A-Za-z0-9]+__[A-Za-z0-9_]+:|\}|$)", "", text)      # an alias left with nothing after it
        text = re.sub(r"(?:[A-Za-z0-9]+__[A-Za-z0-9_]+:\s*)?[A-Za-z0-9_]+\s*(?:\([^()]*\))?\s*\{\s*\}", "", text)   # an object left with an empty selection
    return text


class Blocked(Exception):
    """The service (or a proxy in front of it) refuses the calls: stop at once instead of sending the rest of them."""


class Capture:
    """gql(query_text) -> (status, response dict); injected so the harvest's own authenticated, retrying call is used (and tests can replace it)."""

    def __init__(self, db, account_id, gql, schema, schema_published=None, watchlists=None, budget_s=5400, log=print, sleep=time.sleep):
        self.db, self.acct, self.gql, self.schema, self.pub = db, account_id, gql, schema, schema_published
        self.wls = [w for w in (watchlists or []) if w] or [None]
        self.deadline = time.time() + budget_s
        self.log, self.sleep, self.last_call, self.blocks = log, sleep, 0.0, 0
        self.ctx, self._seen, self.got, self.ptypes, self.rows_total, self.alias_cap, self.resumed, self.incomplete, self.learned = "", {}, 0, None, 0, None, False, False, {}
        self.height_hit, self.too_big, self.split_sigs, self.split_heavy, self._announced = False, set(), set(), set(), set()
        self.sample = False
        self.empty_said = set()
        try:
            BROKEN_FIELDS.update(x for x in (_state_get(db, account_id, "broken_fields") or "").split(",") if x)
        except Exception:
            pass
        self.stats = {"calls": 0, "failedCalls": 0, "packsDone": 0, "packsFailed": [], "rootsDone": 0, "rootsFailed": [], "truncated": [], "stopped": ""}
        self.store = Store(db, account_id)

    def _call(self, text):
        wait = MIN_INTERVAL - (time.time() - self.last_call)
        if wait > 0:
            self.sleep(wait)
        self.last_call = time.time()
        self.stats["calls"] += 1
        st, resp = self.gql(text)
        for _ in range(4):                                  # a field Active IQ cannot answer: leave it out of this call, remember it for the next
            bad = _non_nullable(resp) if st == 200 else []
            if not bad:
                break
            for b in bad:
                if b not in BROKEN_FIELDS:
                    BROKEN_FIELDS.add(b)
                    self.log("Active IQ cannot answer %s (declared non-nullable, returns null): left out from now on" % b)
            try:
                _state_set(self.db, self.acct, "broken_fields", ",".join(sorted(BROKEN_FIELDS)))
            except Exception:
                pass
            shorter = _without_fields(text, [b.split(".", 1)[1] for b in bad])
            if shorter == text:
                break
            text = shorter
            self.stats["calls"] += 1
            st, resp = self.gql(text)
        self._report(st, resp)
        if st == 403 or (st == 429 and self.blocks):          # CloudFront / the rate limit saying no: more calls only make it last longer
            self.blocks += 1
            if self.blocks >= 3:
                raise Blocked("Active IQ refused the calls (HTTP %d) three times in a row; capture stopped, next try after the cool-down" % st)
            self.log("Active IQ refused a call (HTTP %d); waiting 5 minutes before the next one" % st)
            self.sleep(300)
        elif st == 200:
            self.blocks = 0
        return st, resp

    def _report(self, st, resp):
        """Nothing fails quietly: every failed call, and every GraphQL error that came back with a 200, is printed (the same message again only every 25th time, with its count)."""
        msgs = []
        if isinstance(resp, dict):
            msgs = [str(e.get("message", e))[:240] for e in (resp.get("errors") or []) if isinstance(e, dict)][:2]
        elif resp is not None:
            msgs = [str(resp)[:240]]
        if st == 200 and not msgs:
            return
        what = "; ".join(msgs) or "no error message"
        key = (st, what[:100])
        n = self._seen[key] = self._seen.get(key, 0) + 1
        if n == 1 or n % 25 == 0:
            self.log("call failed in %s: HTTP %s: %s%s" % (self.ctx or "-", st, what, " (x%d)" % n if n > 1 else ""))

    @staticmethod
    def _failed(status, resp, has):
        if has:
            return False
        if status in (0, 429, 500, 502, 503, 504):
            return True
        msgs = [str(e.get("message", "")) for e in (resp or {}).get("errors") or [] if isinstance(e, dict)] if isinstance(resp, dict) else []
        return any(m.startswith("Non-JSON") or "timeout" in m.lower() for m in msgs)

    @staticmethod
    def _height_error(resp):
        return isinstance(resp, dict) and any("maximum height" in str(e.get("message", "")).lower() for e in (resp.get("errors") or []) if isinstance(e, dict))

    @staticmethod
    def _alias_error(resp):
        return isinstance(resp, dict) and any("aliases limit" in str(e.get("message", "")).lower() for e in (resp.get("errors") or []) if isinstance(e, dict))

    def learn_alias_cap(self, packs):
        """The service refuses a query with too many aliases (HTTP 400 "Maximum aliases limit exceeded"). Find the largest query it accepts by bisection (a probe is one call with a
        page of one system), and keep the answer: a later run asks once to confirm it, and searches again only if it no longer holds."""
        stored = _state_get(self.db, self.acct, "alias_cap")
        cap = int(stored) if stored and stored.isdigit() else None
        lo, hi, last = 0, None, None
        for _ in range(14):
            plan = sweeps(packs, cap)
            big = max(plan, key=lambda s: sum(alias_count(p["text"]) for p in s))
            n = sum(alias_count(p["text"]) for p in big)
            if n == last:
                break
            last = n
            self.ctx = "probe of the alias limit (%d aliases)" % n
            st, resp = self._call(sweep_query(big, 1, None, self.wls[0], None))
            if self._alias_error(resp):
                hi = n if hi is None else min(hi, n)
                nxt = (lo + hi) // 2 if lo else hi // 2
                self.log("Active IQ accepts fewer than %d aliases in one query" % n)
            else:
                lo = max(lo, n)
                if hi is None or hi - lo <= 2:
                    break
                nxt = (lo + hi) // 2
            nxt = max(1, nxt)
            if lo and nxt <= lo:
                break
            cap = nxt
        if hi is not None:
            cap = lo or max(1, (hi - 1) // 2)
        self.alias_cap = cap
        _state_set(self.db, self.acct, "alias_cap", str(cap) if cap else "none")
        self.log("alias limit: " + ("at most %d aliases in a query" % cap if cap else "the largest sweep was accepted"))
        return cap

    def _done_units(self, plan):
        return {r[0] for r in self.db.execute("SELECT unit FROM aiq_raw_progress WHERE account_id=? AND plan=?", (self.acct, plan))}

    def _mark_done(self, plan, unit):
        self.db.execute("INSERT OR IGNORE INTO aiq_raw_progress (account_id, plan, unit, done_at) VALUES (?,?,?,?)", (self.acct, plan, unit, _utcnow().isoformat() + "Z"))

    def _count(self, wl, ptypes):
        """How many systems a scope holds (one call, no data): totalCount of the systems query for this watchlist (None: no watchlist) and product types. None when it cannot be told."""
        args = "pageSize: 1, includeStorageGridNodes: true" + (", productTypes: [%s]" % ptypes if ptypes else "") + (', watchlistId: "%s"' % wl if wl else "")
        self.ctx = "count of systems in %s" % (("watchlist " + wl) if wl else "the whole account")
        st, resp = self._call("{ systems(%s) { totalCount } }" % args)
        data = ((resp or {}).get("data") or {}).get("systems") if isinstance(resp, dict) else None
        n = (data or {}).get("totalCount") if st == 200 else None
        return n if isinstance(n, int) else None

    def plan_scope(self):
        """Where each pass reads its systems. Per watchlist is 88 calls for every part of every sweep; one account-wide read is a few pages. The account-wide read is used only when a
        check shows it holds at least 95% of what the watchlists hold (the first capture once got an empty answer from an unscoped call), and the second pass (the other product types)
        reads only where systems exist at all. Returns {None: [watchlists or None], OTHER_PRODUCT_TYPES: [...]} (an empty list: nothing to read)."""
        scope = {None: list(self.wls), OTHER_PRODUCT_TYPES: list(self.wls)}
        real = [w for w in self.wls if w]
        if not real:
            return scope
        try:
            cached = json.loads(_state_get(self.db, self.acct, "scope") or "null")
        except Exception:
            cached = None
        if cached and cached.get("n") == len(real) and time.time() - cached.get("t", 0) < 12 * 3600:
            counts = cached
        else:
            counts = {"n": len(real), "t": time.time(), "A": {w: self._count(w, None) for w in real}, "B": {w: self._count(w, OTHER_PRODUCT_TYPES) for w in real},
                      "unA": self._count(None, None), "unB": self._count(None, OTHER_PRODUCT_TYPES)}
            _state_set(self.db, self.acct, "scope", json.dumps(counts))
        unscoped_ok = os.environ.get("ARIA_RAW_UNSCOPED", "1") != "0"
        for key, ptypes, un in (("A", None, "unA"), ("B", OTHER_PRODUCT_TYPES, "unB")):
            per = counts[key]
            known = all(v is not None for v in per.values())
            total = sum(v for v in per.values() if v)
            whole = counts.get(un)
            if unscoped_ok and known and whole is not None and whole >= 0.95 * total and (whole > 0 or (total == 0 and key == "B")):
                scope[ptypes] = [None] if whole > 0 else []
                self.log("pass %s: %d systems read account-wide in a few pages (%d across the %d watchlists)" % (key, whole, total, len(real)) if whole else "pass %s: no systems of these product types" % key)
            elif key == "B":
                scope[ptypes] = [w for w in real if per.get(w) is None or per.get(w) > 0]
                self.log("pass B: systems of the other product types are in %d of %d watchlists" % (len(scope[ptypes]), len(real)))
            else:
                self.log("pass A: read per watchlist (account-wide read gave %s systems against %d in the watchlists)" % (whole, total))
        self.sample = bool(SAMPLE_SYSTEMS) and self.stats.get("mode") == "full"
        if self.sample and scope[None] != [None] and len(scope[None]) > 1:        # per watchlist: a spread of watchlists (large and small) that holds about the sample
            per = counts["A"]
            ordered = sorted([w for w in scope[None] if w], key=lambda w: -(per.get(w) or 0))
            pick, tot, step = [], 0, max(1, len(ordered) // 12)
            for i in range(0, len(ordered), 1):
                if tot >= SAMPLE_SYSTEMS:
                    break
                w = ordered[(i * step) % len(ordered)] if i * step < len(ordered) else ordered[i]
                if w not in pick:
                    pick.append(w)
                    tot += per.get(w) or 0
            scope[None] = pick or scope[None]
            self.log("discovery sample: %d watchlists holding about %d systems" % (len(scope[None]), tot))
        elif self.sample and scope[None] == [None]:
            self.log("discovery sample: about %d systems per sweep (every system is read by the weekly sweeps)" % SAMPLE_SYSTEMS)
        if self.sample and scope[OTHER_PRODUCT_TYPES] != [None] and len(scope[OTHER_PRODUCT_TYPES]) > 1:     # the second pass too: a spread of watchlists holding about the sample, not all of them
            perb = counts["B"]
            ordb = sorted([w for w in scope[OTHER_PRODUCT_TYPES] if w], key=lambda w: -(perb.get(w) or 0))
            pickb, totb, stepb = [], 0, max(1, len(ordb) // 12)
            for i in range(len(ordb)):
                if totb >= SAMPLE_SYSTEMS:
                    break
                w = ordb[(i * stepb) % len(ordb)] if i * stepb < len(ordb) else ordb[i]
                if w not in pickb:
                    pickb.append(w)
                    totb += perb.get(w) or 0
            scope[OTHER_PRODUCT_TYPES] = pickb or scope[OTHER_PRODUCT_TYPES]
            self.log("discovery sample, other product types: %d watchlists holding about %d systems" % (len(scope[OTHER_PRODUCT_TYPES]), totb))
        self.stats["scope"] = {"A": "account" if scope[None] == [None] else "%d watchlists" % len(scope[None]), "B": "account" if scope[OTHER_PRODUCT_TYPES] == [None] else "%d watchlists" % len(scope[OTHER_PRODUCT_TYPES])}
        return scope

    def run_sweeps(self, packs):
        pairs = 0
        cap = self.learn_alias_cap(packs)
        scope = self.plan_scope()
        plan_sweeps = sweeps(packs, cap)
        plan = hashlib.sha1(json.dumps([[[p["type"], p["fields"], p.get("chunk", 0)] for p in s] for s in plan_sweeps] + [cap, self.pub]).encode()).hexdigest()[:16]
        self.db.execute("DELETE FROM aiq_raw_progress WHERE account_id=? AND plan<>? AND plan NOT LIKE 'roots|%'", (self.acct, plan))   # another plan (new schema or alias limit): start over
        done = self._done_units(plan)
        total = len(plan_sweeps) * (len(scope[None]) + len(scope[OTHER_PRODUCT_TYPES]))
        if done:
            self.log("resuming: %d of %d steps were finished by an earlier run" % (len(done), total))
        self.resumed = bool(done)
        for ptypes in (None, OTHER_PRODUCT_TYPES):          # the harvest's own two passes: the default product types, then the others
            for k, sweep in enumerate(plan_sweeps):
                if time.time() > self.deadline:
                    self.stats["stopped"] = "time budget reached before sweep %d" % (k + 1)
                    return
                label = "+".join(sorted({p["type"] for p in sweep}))[:60] + " #%d" % (k + 1) + (" (other product types)" if ptypes else "")
                for wl in scope[ptypes]:
                    unit = "%s|%d|%s" % ("B" if ptypes else "A", k, wl or "-")
                    if unit in done:
                        continue
                    if wl is None and self.wls != [None] and all("%s|%d|%s" % ("B" if ptypes else "A", k, w) in done for w in self.wls if w):
                        continue                    # this sweep was finished watchlist by watchlist before the account-wide read was used
                    self.ctx, self.got = label + (" [watchlist %s]" % wl if wl else ""), 0
                    self.ptypes = ptypes
                    sig = hashlib.sha1(json.dumps([[p["type"], p["fields"], p.get("chunk", 0)] for p in sweep]).encode()).hexdigest()[:10]
                    if sig in self.split_heavy:
                        if not self._split_heavy(sweep[0], wl, label, done, plan, unit):
                            self.stats["packsFailed"].append(label)
                        self.db.commit()
                        continue
                    if sig in self.too_big:
                        continue
                    if sig in self.split_sigs and len(sweep) > 1:
                        ok = self._split_sweep(sweep, wl, label, done, plan, unit)
                        pairs += 1
                        if not ok:
                            self.stats["packsFailed"].append(label)
                        self.db.commit()
                        continue
                    _pg = (25 if wl else 50) if any(p["heavy"] for p in sweep) else 100
                    ok = self._sweep(sweep, wl, _pg, label, max(1, -(-SAMPLE_SYSTEMS // _pg)) if (self.sample and wl is None) else None)
                    if not ok and self.height_hit:
                        if len(sweep) > 1:
                            self.split_sigs.add(sig)       # too many fields for one operation (HTTP 400 "Maximum height"): its packs are read one query each from now on
                            self.log("Active IQ refuses the sweep %s as too large (field count): its %d parts are read one at a time" % (label, len(sweep)))
                            ok = self._split_sweep(sweep, wl, label, done, plan, unit)
                            pairs += 1
                            if not ok:
                                self.stats["packsFailed"].append(label)
                            self.db.commit()
                            continue
                        if child_packs(self.schema, sweep[0]):
                            self.split_heavy.add(sig)       # the whole field is not asked again; its pieces are (and resume) by themselves
                            if not self._split_heavy(sweep[0], wl, label, done, plan, unit):
                                self.stats["packsFailed"].append(label)
                            self.db.commit()
                            continue
                        self.too_big.add(sig)
                        self.log("Active IQ refuses %s even on its own (field count too high): left out, listed in the run record" % label)
                    if ok:
                        if not self.stats["stopped"] and not self.incomplete:
                            self._mark_done(plan, unit)
                        self.stats["packsDone"] += 1
                        self.log("sweep %s done: %d systems" % (self.ctx, self.got))
                    else:
                        self.stats["packsFailed"].append(label)
                        self.log("SWEEP FAILED %s: %d systems read before it gave up" % (self.ctx, self.got))
                    self.db.commit()
                    pairs += 1
                    self.rows_total += self.got
                    if ptypes is None and pairs == 8 and self.rows_total == 0 and not self.resumed:      # eight watchlists in a row and not one system: the arguments are wrong, do not spend the budget on it
                        raise NothingReturned("Active IQ answered %d sweeps without returning one system; the query arguments are probably wrong (see the first query in the console)" % pairs)

    def _split_heavy(self, pk, wl, label, done, plan, unit):
        """A single object field refused even alone: read it as child pieces (child_packs). Each piece is its own resumable step; a piece refused alone is left out and listed."""
        kids = child_packs(self.schema, pk)
        if not kids:
            return None
        if pk["fields"][0] + pk["type"] not in self._announced:
            self._announced.add(pk["fields"][0] + pk["type"])
            self.log("Active IQ refuses %s even on its own: its %d child pieces are read one at a time" % (label, len(kids)))
        all_ok = True
        for j, kp in enumerate(kids):
            sub = "%s.c%d" % (unit, j)
            if sub in done:
                continue
            sig = hashlib.sha1(json.dumps([[kp["type"], kp["fields"], 0]]).encode()).hexdigest()[:10]
            if sig in self.too_big:
                all_ok = False
                continue
            self.ctx, self.got = "%s piece %s [watchlist %s]" % (label, kp["fields"][0], wl), 0
            _pg = 25 if wl else 50
            if self._sweep([kp], wl, _pg, label, max(1, -(-SAMPLE_SYSTEMS // _pg)) if (self.sample and wl is None) else None):
                if not self.stats["stopped"] and not self.incomplete:
                    self._mark_done(plan, sub)
                self.stats["packsDone"] += 1
                self.log("sweep %s done: %d systems" % (self.ctx, self.got))
                self.rows_total += self.got
            else:
                all_ok = False
                if self.height_hit:
                    self.too_big.add(sig)
                    self.log("Active IQ refuses %s even on its own (field count too high): left out" % self.ctx)
                else:
                    self.log("SWEEP FAILED %s: %d systems read before it gave up" % (self.ctx, self.got))
        if all_ok:
            self._mark_done(plan, unit)
        return all_ok

    def _split_sweep(self, sweep, wl, label, done, plan, unit):
        """A sweep Active IQ refused as too large, read as one query per pack. Each part is its own resumable step; a pack that is refused alone is left out for the rest of the run."""
        all_ok = True
        for i, pk in enumerate(sweep):
            sub = unit + "." + str(i)
            if sub in done:
                continue
            sig = hashlib.sha1(json.dumps([[pk["type"], pk["fields"], pk.get("chunk", 0)]]).encode()).hexdigest()[:10]
            if sig in self.split_heavy:
                if not self._split_heavy(pk, wl, label, done, plan, sub):
                    all_ok = False
                continue
            if sig in self.too_big:
                continue
            self.ctx, self.got = "%s part %d [watchlist %s]" % (label, i + 1, wl), 0
            _pg = (25 if wl else 50) if pk["heavy"] else 100
            if self._sweep([pk], wl, _pg, label, max(1, -(-SAMPLE_SYSTEMS // _pg)) if (self.sample and wl is None) else None):
                if not self.stats["stopped"] and not self.incomplete:
                    self._mark_done(plan, sub)
                self.stats["packsDone"] += 1
                self.log("sweep %s done: %d systems" % (self.ctx, self.got))
                self.rows_total += self.got
            elif self.height_hit and child_packs(self.schema, pk):
                self.split_heavy.add(sig)
                if not self._split_heavy(pk, wl, label, done, plan, sub):
                    all_ok = False
            else:
                all_ok = False
                if self.height_hit:
                    self.too_big.add(sig)
                    self.log("Active IQ refuses %s even on its own (field count too high): left out" % self.ctx)
                else:
                    self.log("SWEEP FAILED %s: %d systems read before it gave up" % (self.ctx, self.got))
        if all_ok:
            self._mark_done(plan, unit)
        return all_ok

    def _sweep(self, sweep, wl, page, label, max_pages=None):
        cursor, got, pages = None, 0, 0
        self.incomplete = False
        self.height_hit = False
        while True:
            if time.time() > self.deadline:
                self.stats["stopped"] = "time budget reached in " + label
                return got > 0
            for attempt in range(5):
                st, resp = self._call(sweep_query(sweep, page, cursor, wl, self.ptypes))
                data = ((resp or {}).get("data") or {}).get("systems") if isinstance(resp, dict) else None
                rows = (data or {}).get("systems") or []
                if st >= 400 and st not in (429, 500, 502, 503, 504):        # the service understood and said no (the reason is printed): trying again cannot help
                    self.stats["failedCalls"] += 1
                    self.height_hit = self._height_error(resp)
                    return False
                if isinstance(resp, dict) and resp.get("errors") and not rows and data is None and not self._failed(st, resp, False):
                    self.stats["failedCalls"] += 1
                    return False
                if not self._failed(st, resp, bool(rows)):
                    break
                self.stats["failedCalls"] += 1
                page = max(5, page // 2)
                self.sleep(min(10, 0.5 * 2 ** attempt))
            else:
                self.incomplete = True              # it kept failing: what was read is kept, but the step is not finished
                return got > 0
            if not rows:
                return True
            for r in rows:
                self._keep_system(sweep, r)
            self.db.commit()                    # one page at a time: the write lock is not held while the next call waits for Active IQ (the web pages need this database too)
            got += len(rows)
            self.got = got
            pages += 1
            if max_pages and pages >= max_pages:
                return True                         # a sample is enough to learn which fields hold values
            cursor = (data or {}).get("cursor")
            if not cursor:
                return True

    def _keep_system(self, sweep, r):
        sn = r.get("serialNumber") or r.get("systemId") or ""
        tn = r.get("__typename") or ""
        if not sn:
            return
        for p in sweep:
            if p["type"] != tn:
                continue
            pre = tn + "__"
            if p["fields"] == ["_scalars"]:
                self.store.put(sn, tn, "_scalars" if not p.get("chunk") else "_scalars.%d" % (p["chunk"] + 1), {k: r.get(pre + k) for k in p["names"] if pre + k in r})
            else:
                for f in p["fields"]:
                    al = pre + f.replace(".", "__")
                    if al in r:
                        self.store.put(sn, tn, f, r[al])

    def _learn_required(self, g, resp):
        """A 200 answer that says 'x is a required argument': add x (a value from its type) to the query and say so; True when the query changed."""
        msgs = [str(e.get("message", "")) for e in (resp.get("errors") or []) if isinstance(e, dict)] if isinstance(resp, dict) else []
        for m in msgs:
            mm = re.search(r"\b(\w+) is a required argument", m)
            if not mm or mm.group(1) not in (g.get("args") or {}) or (mm.group(1) + ":") in (g.get("fixed") or ""):
                continue
            add = fill_argument(g["args"][mm.group(1)], mm.group(1))
            if add:
                g["fixed"] = (g["fixed"] + ", " if g.get("fixed") else "") + add
                self.log("account query %s needs the argument %s: added (%s)" % (g["label"], mm.group(1), add))
                self.learned[g["label"]] = g["fixed"]
                _state_set(self.db, self.acct, "root_fixed", json.dumps(self.learned))
                return True
        return False

    def run_roots(self, roots, plan=None):
        """Each account query that finished is recorded under `plan` (when given): a run that is stopped or restarted carries on with the next one instead of asking them all again."""
        done = self._done_units(plan) if plan else set()
        if done:
            self.log("account queries: %d of %d were finished by an earlier run" % (len([g for g in roots if "Q|" + g["label"] in done]), len(roots)))
        try:
            self.learned = json.loads(_state_get(self.db, self.acct, "root_fixed") or "{}")
        except Exception:
            self.learned = {}
        for g in roots:
            if "Q|" + g["label"] in done:
                continue
            if g["label"] in self.learned:
                g["fixed"] = self.learned[g["label"]]
            self.ctx = "account query " + str(g.get("label"))
            if time.time() > self.deadline:
                self.stats["stopped"] = "time budget reached before " + g["name"]
                return
            ok = False
            hard = False
            n_calls0, pages, answered = self.stats["calls"], 0, 0
            for wl in (self.wls if g["scoped"] else [None]):
                if hard:
                    break                  # the answer is the same for every watchlist (a refused argument): do not ask 88 times
                scope = wl or "all"
                cursor, page_no, size = None, 0, 25 if g["paged"] else 100
                while page_no < ROOT_PAGES and time.time() <= self.deadline:
                    st, resp, data = 0, None, None
                    for attempt in range(6):
                        st, resp = self._call(root_query(g, size, cursor, wl))
                        data = ((resp or {}).get("data") or {}).get(g["name"]) if isinstance(resp, dict) else None
                        if data is None and self._learn_required(g, resp):
                            continue       # the argument was added: ask again
                        if not self._failed(st, resp, data is not None):
                            break
                        self.stats["failedCalls"] += 1
                        size = max(5, size // 2)
                        self.sleep(min(10, 0.5 * 2 ** attempt))
                    else:
                        data = None
                    if data is None:
                        if st == 200 and isinstance(resp, dict) and not resp.get("errors"):
                            # a clean answer with nothing in it (null, no error): the account has none of this; say so instead of calling it a failure
                            if g["label"] not in self.empty_said:
                                self.empty_said.add(g["label"])
                                self.log("account query %s: Active IQ answered with no data (%s); asking the other watchlists too" % (g["label"], json.dumps(resp)[:160]))
                            ok = True
                            break
                        hard = not self._failed(st, resp, False)      # the service understood and refused: asking again changes nothing
                        break
                    ok = True
                    self.store.put("", "Query", "root:%s:%s:%d" % (g["label"], scope, page_no), data)
                    self.db.commit()              # not held across the next (slow) call: a request for the dashboard would otherwise wait for it and fail with "database is locked"
                    page_no += 1
                    pages += 1
                    if page_no == 1:
                        answered += 1
                    cursor = data.get("cursor") if isinstance(data, dict) and g["paged"] else None
                    if not cursor:
                        break
                else:
                    if cursor:
                        self.stats["truncated"].append(g["label"])
            self.db.commit()
            self.log("account query %s finished (%d of %d): %d of %d watchlists gave data, %d pages stored, %d calls" % (
                g["label"], roots.index(g) + 1, len(roots), answered, len(self.wls) if g["scoped"] else 1, pages, self.stats["calls"] - n_calls0))
            if ok:
                self.stats["rootsDone"] += 1
                if plan and time.time() <= self.deadline and not self.stats["stopped"] and g["label"] not in self.stats["truncated"]:
                    self._mark_done(plan, "Q|" + g["label"])          # the whole query ran to the end: not asked again by a restart
                    self.db.commit()
            else:
                self.stats["rootsFailed"].append(g["label"])
                self.log("ACCOUNT QUERY FAILED %s" % g["label"])

    def plan_focus(self):
        """Full or focused? Focused (every week after a full capture) asks only for the fields that gave a value in the last full capture, plus the fields the schema has now and
        did not have then (or whose type changed): those are tried once and kept when they give a value. A full capture again every FULL_EVERY_DAYS, so a field that was empty
        and has since filled is found. Returns (only_fields or None, only_roots or None, new_fields)."""
        inv = inventory(self.schema)
        try:
            useful = json.loads(_state_get(self.db, self.acct, "useful") or "null")
            known = json.loads(_state_get(self.db, self.acct, "known") or "null")
        except Exception:
            useful = known = None
        if not useful:
            r0 = self.db.execute("SELECT finished_at FROM aiq_raw_runs WHERE account_id=? AND status='ok' AND finished_at IS NOT NULL ORDER BY run_id DESC LIMIT 1", (self.acct,)).fetchone()
            lr = {"status": "ok", "finishedAt": r0[0]} if r0 else None
            left = self.db.execute("SELECT COUNT(*) FROM aiq_raw_progress WHERE account_id=?", (self.acct,)).fetchone()[0]
            if lr and lr["status"] == "ok" and lr["finishedAt"] and not left:      # a full cycle ended under the older code, which kept no list: take it from what it stored
                f, r = useful_from_db(self.db, self.acct)
                if f:
                    useful, known = {"fields": sorted(f), "roots": sorted(r)}, dict(inv)
                    _state_set(self.db, self.acct, "useful", json.dumps(useful))
                    _state_set(self.db, self.acct, "known", json.dumps(known))
                    _state_set(self.db, self.acct, "full_at", lr["finishedAt"])
                    self.log("the earlier full capture gave %d fields with values: a focused capture will use that list" % len(f))
        full_at = _state_get(self.db, self.acct, "full_at")
        age = None
        if full_at:
            try:
                age = (_utcnow() - datetime.datetime.strptime(full_at[:19], "%Y-%m-%dT%H:%M:%S")).days
            except ValueError:
                age = None
        resuming = bool(self._done_units("roots|%s" % self.pub))            # a full cycle begun and not finished carries on as a full one
        if not useful or not known or age is None or age >= FULL_EVERY_DAYS or resuming and _state_get(self.db, self.acct, "cycle") == "full":
            return None, None, [], inv
        new = sorted(k for k, t in inv.items() if known.get(k) != t)
        only = set(useful.get("fields", [])) | {k for k in new if not k.startswith("Query.")}
        roots = set(useful.get("roots", []))
        new_roots = {k[6:] for k in new if k.startswith("Query.")}
        return only, (roots, new_roots), new, inv

    def _finish_cycle(self, mode, inv, new):
        """After a cycle that ran to the end: what gave a value becomes the list for the focused runs, the schema as it is becomes the baseline for 'new or changed'."""
        fields, roots = useful_from_db(self.db, self.acct)
        if mode == "focused":
            try:
                old = json.loads(_state_get(self.db, self.acct, "useful") or "{}")
            except Exception:
                old = {}
            fields |= set(old.get("fields", []))
            roots |= set(old.get("roots", []))
            self.stats["newFieldsWithValues"] = sorted(f for f in fields if f in set(new))[:60]
        else:
            _state_set(self.db, self.acct, "full_at", _utcnow().isoformat() + "Z")
        _state_set(self.db, self.acct, "useful", json.dumps({"fields": sorted(fields), "roots": sorted(roots)}))
        _state_set(self.db, self.acct, "known", json.dumps(inv))
        _state_set(self.db, self.acct, "cycle", "")
        self.stats["usefulFields"] = len(fields)

    def run(self):
        started = _utcnow().isoformat() + "Z"
        # a run that was still "running" when the server stopped never finished: say so, so the list does not show it running for ever
        self.db.execute("UPDATE aiq_raw_runs SET status='interrupted', finished_at=started_at WHERE account_id=? AND status='running' AND finished_at IS NULL", (self.acct,))
        cur = self.db.execute("INSERT INTO aiq_raw_runs (account_id, started_at, status, schema_published) VALUES (?,?,?,?)", (self.acct, started, "running", self.pub))
        run_id = cur.lastrowid
        self.db.commit()
        status = "ok"
        try:
            rootplan = "roots|%s" % self.pub
            only, only_roots, new, inv = self.plan_focus()
            mode = "focused" if only is not None else "full"
            self.stats["mode"] = mode
            if mode == "full":
                _state_set(self.db, self.acct, "cycle", "full")
                self.log("full capture (every published field, every %d days)" % FULL_EVERY_DAYS)
            else:
                self.stats["newOrChangedFields"] = new[:80]
                self.log("weekly discovery sweep: %d fields that gave values before, %d new or changed in the schema (%s)" % (len(only) - len([k for k in new if not k.startswith("Query.")]), len(new), ", ".join(new[:6]) + (" ..." if len(new) > 6 else "")))
            roots_all = root_groups(self.schema)
            if only_roots is not None:
                roots_all = [g for g in roots_all if g["label"] in only_roots[0] or g["name"] in only_roots[1]]
            if "ROOTS" in self._done_units(rootplan):
                self.log("account queries: finished by an earlier run")
            else:
                self.run_roots(roots_all, rootplan)
                if not self.stats["stopped"] and not self.stats["rootsFailed"]:
                    self._mark_done(rootplan, "ROOTS")
                    self.db.commit()
            if not self.stats["stopped"]:
                self.run_sweeps(build_packs(self.schema, only))
            if self.stats["stopped"]:
                status = "partial"
            else:
                self.db.execute("DELETE FROM aiq_raw_progress WHERE account_id=?", (self.acct,))      # a whole cycle is finished: the next one starts from the beginning
                self.db.commit()
                self._finish_cycle(mode, inv, new)
        except NothingReturned as e:
            self.log("CAPTURE STOPPED: %s" % e)
            status = "error"
            self.stats["error"] = str(e)[:200]
        except Blocked as e:
            self.log("CAPTURE STOPPED: %s" % e)
            status = "blocked"
            self.stats["stopped"] = str(e)
        except Exception as e:
            self.log("CAPTURE STOPPED BY AN ERROR in %s: %s" % (self.ctx or "-", e))
            status = "error"
            self.stats["error"] = str(e)[:200]
        self.stats.update({"new": self.store.new, "changed": self.store.changed, "unchanged": self.store.same})
        self.db.execute("UPDATE aiq_raw_runs SET finished_at=?, status=?, summary_json=? WHERE run_id=?", (_utcnow().isoformat() + "Z", status, json.dumps(self.stats), run_id))
        self.db.commit()
        return status, self.stats


def last_run(db, account_id):
    r = db.execute("SELECT started_at, finished_at, status, summary_json FROM aiq_raw_runs WHERE account_id=? ORDER BY run_id DESC LIMIT 1", (account_id,)).fetchone()
    return {"startedAt": r[0], "finishedAt": r[1], "status": r[2], "summary": json.loads(r[3] or "{}")} if r else None


def due(db, account_id, hours=168):
    """False when a capture for this account finished (fully or partly) within `hours` (a week: the capture is for discovery, not a daily job)."""
    r = last_run(db, account_id)
    if not r or not r["finishedAt"] or r["status"] not in ("ok", "partial", "blocked"):
        return True
    if r["status"] == "blocked":
        hours = 6                                    # cool-down after a refusal
    elif r["status"] == "partial":
        hours = min(hours, 1)                        # the time budget ended it: carry on soon, from where it stopped
    t = datetime.datetime.strptime(r["finishedAt"][:19], "%Y-%m-%dT%H:%M:%S")
    return (_utcnow() - t).total_seconds() > hours * 3600


def status(db):
    try:
        rows = db.execute("SELECT COUNT(*), COUNT(DISTINCT serial_number), COALESCE(SUM(LENGTH(data_z)),0), MIN(first_seen), MAX(last_seen) FROM aiq_raw").fetchone()
        runs = [{"account": r[0], "startedAt": r[1], "finishedAt": r[2], "status": r[3], "summary": json.loads(r[4] or "{}")} for r in db.execute(
            "SELECT account_id, started_at, finished_at, status, summary_json FROM aiq_raw_runs ORDER BY run_id DESC LIMIT 5")]
        return {"rows": rows[0], "systems": rows[1], "bytes": rows[2], "first": rows[3], "last": rows[4], "runs": runs}
    except sqlite3.OperationalError:
        return {"rows": 0, "systems": 0, "bytes": 0, "runs": []}


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def enabled():
    return os.environ.get("ARIA_RAW_CAPTURE", "1") != "0"
