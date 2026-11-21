import os, sys, sqlite3, json, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import vendor_path  # noqa: F401
try:
    from graphql import build_schema, parse, validate
    HAVE = True
except Exception:
    HAVE = False
import aiq_raw_capture as R

SDL = """
interface System { serialNumber: String systemId: String osVersion: String partner: System }
type Contract { endDate: String active: Boolean }
type Port { name: String speed: Int }
type Ports { totalCount: Int ports: [Port] }
type ONTAPSystem implements System { serialNumber: String systemId: String osVersion: String partner: System
  contract: Contract ageInYears: Int licenses: [String] networkPorts(pageSize: Int): Ports needsArg(id: String!): String }
type StorageGrid implements System { serialNumber: String systemId: String osVersion: String partner: System gridName: String licenses: [Int] }
type Systems { totalCount: Int cursor: String systems: [System] }
type Count { n: Int }
type User { name: String }
enum Mode { A B }
enum ProductType { FILER SWApp NON_FILER UNKNOWN SWITCH AIDE_DCN SOFTWARE_SERVICES }
type Query {
  systems(pageSize: Int, after: String, watchlistId: String, productTypes: [ProductType!], includeStorageGridNodes: Boolean, includeAllStates: Boolean): Systems
  summary(mode: Mode!): Count
  users: [User]
  caseSummary(maxDaysSinceCreated: Int, watchlistId: String): Count
  forecast(watchlistId: String, months: [Int]): Count
  cases(pageSize: Int, after: String, includeAllStates: Boolean!): Count
}
type Mutation { doIt: Boolean }
"""


@unittest.skipUnless(HAVE, "graphql-core not installed")
class RawCaptureTests(unittest.TestCase):
    def setUp(self):
        self.schema = build_schema(SDL)
        self._harvest_roots = R.HARVEST_ROOTS
        R.HARVEST_ROOTS = set()                        # the test schema reuses names the harvest covers
        self.addCleanup(setattr, R, "HARVEST_ROOTS", self._harvest_roots)

    def test_a_run_left_running_by_a_stopped_server_is_marked_interrupted(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        db.execute("INSERT INTO aiq_raw_runs (account_id, started_at, status, schema_published) VALUES ('a','2026-01-01T00:00:00Z','running','x')")
        db.commit()
        c = R.Capture(db, "a", lambda text: (200, {"data": {}}), self.schema, "pub", [], sleep=lambda s: None, log=lambda m: None)
        c.run()
        self.assertEqual(db.execute("SELECT status FROM aiq_raw_runs WHERE run_id=1").fetchone()[0], "interrupted")

    def test_a_field_active_iq_cannot_answer_is_left_out_and_remembered(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        asked = []

        def gql(text):
            asked.append(text)
            if "forecast" in text and "months" in text:
                return 200, {"data": {"x": None}, "errors": [{"message": "Cannot return null for non-nullable field Forecast.months."}]}
            return 200, {"data": {"x": {"ok": 1}}}
        before = set(R.BROKEN_FIELDS)
        try:
            c = R.Capture(db, "a", gql, self.schema, "pub", [], sleep=lambda s: None, log=lambda m: None)
            st, resp = c._call("{ forecast { months count } }")
            self.assertEqual(len(asked), 2)
            self.assertNotIn("months", asked[1])
            self.assertIn("count", asked[1])
            self.assertIn("Forecast.months", R.BROKEN_FIELDS)
            self.assertIn("Forecast.months", db.execute("SELECT v FROM aiq_raw_state WHERE k='broken_fields'").fetchone()[0])
        finally:
            R.BROKEN_FIELDS.clear(); R.BROKEN_FIELDS.update(before)

    def test_queries_the_harvest_already_asks_for_are_not_captured(self):
        R.HARVEST_ROOTS = {"summary"}
        names = {g["name"] for g in R.root_groups(self.schema)}
        self.assertNotIn("summary", names)
        self.assertIn("forecast", names)
        self.assertEqual(R.due.__defaults__[0], 168)       # discovery, not a daily job: due once a week

    def test_packs_cover_every_askable_field_and_validate(self):
        packs = R.build_packs(self.schema)
        text = " ".join(p["text"] for p in packs)
        for want in ("ONTAPSystem__contract: contract", "ONTAPSystem__ageInYears: ageInYears", "StorageGrid__gridName: gridName", "networkPorts(pageSize: 200)"):
            self.assertIn(want, text)
        self.assertNotIn("needsArg", text)             # a required argument
        self.assertNotIn("partner", text)              # a link to another system
        for sw in R.sweeps(packs):
            self.assertEqual([e.message for e in validate(self.schema, parse(R.sweep_query(sw, 50, 'abc', 'W')))], [])

    def test_roots_fill_required_arguments_and_skip_users(self):
        roots = R.root_groups(self.schema)
        labels = [g["label"] for g in roots]
        self.assertIn("summary:A", labels)
        self.assertIn("summary:B", labels)
        self.assertIn("cases", labels)
        self.assertNotIn("users", labels)
        self.assertNotIn("aggregates", labels)           # the sweeps capture aggregates per system; the account-level call always times out
        for g in roots:
            self.assertEqual([e.message for e in validate(self.schema, parse(R.root_query(g, 100, 'x', 'W')))], [])

    def _fake(self, osv, ports=2):
        def gql(text):
            if text.startswith("{ systems("):
                row = {"serialNumber": "S1", "systemId": "id1", "__typename": "ONTAPSystem", "ONTAPSystem__osVersion": osv, "ONTAPSystem__ageInYears": 3, "ONTAPSystem__licenses": ["a"],
                       "ONTAPSystem__contract": {"endDate": "2030-01-01", "active": True}, "ONTAPSystem__networkPorts": {"totalCount": ports, "ports": []}}
                return 200, {"data": {"systems": {"totalCount": 1, "cursor": None, "systems": [row]}}}
            return 200, {"data": {"summary": {"n": 1}, "cases": {"n": 2}}}
        return gql

    def test_capture_keeps_values_once_and_history_of_changes(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        c = R.Capture(db, "acct", self._fake("9.14"), self.schema, "pub", ["W"], sleep=lambda s: None)
        c.run()
        got = R.read_latest(db, "S1")
        self.assertEqual(got["_scalars"]["osVersion"], "9.14")
        self.assertEqual(got["contract"]["endDate"], "2030-01-01")
        n1 = db.execute("SELECT COUNT(*) FROM aiq_raw").fetchone()[0]
        c2 = R.Capture(db, "acct", self._fake("9.14"), self.schema, "pub", ["W"], sleep=lambda s: None)
        c2.run()
        self.assertEqual(db.execute("SELECT COUNT(*) FROM aiq_raw").fetchone()[0], n1)      # nothing changed, nothing stored again
        self.assertEqual(c2.store.changed, 0)
        c3 = R.Capture(db, "acct", self._fake("9.16"), self.schema, "pub", ["W"], sleep=lambda s: None)
        c3.run()
        self.assertEqual(R.read_latest(db, "S1")["_scalars"]["osVersion"], "9.16")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM aiq_raw WHERE serial_number='S1' AND field='_scalars'").fetchone()[0], 2)   # the old value is kept as history
        self.assertEqual(db.execute("SELECT COUNT(*) FROM aiq_raw WHERE serial_number='S1' AND field='_scalars' AND is_latest=1").fetchone()[0], 1)
        self.assertFalse(R.due(db, "acct"))
        self.assertTrue(R.due(db, "other"))

    def test_a_timeout_halves_the_page_size(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        seen = []

        def gql(text):
            n = int(text.split("pageSize: ")[1].split(",")[0]) if text.startswith("{ systems(") else 0
            seen.append(n)
            if n > 30:
                return 504, {"errors": [{"message": "Non-JSON response (HTTP 504): timeout"}]}
            return 200, {"data": {"systems": {"totalCount": 0, "cursor": None, "systems": []}}}
        c = R.Capture(db, "a", gql, self.schema, None, [], sleep=lambda s: None)
        c.learn_alias_cap = lambda packs: None
        c.run_sweeps(R.build_packs(self.schema)[:1])
        self.assertTrue(any(n <= 30 for n in seen) and seen[0] > 30)

    def test_a_403_stops_the_capture_at_once(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        calls = []

        def gql(text):
            calls.append(1)
            return 403, {"errors": [{"message": "Non-JSON response (HTTP 403): ERROR: The request could not be satisfied"}]}
        c = R.Capture(db, "a", gql, self.schema, None, [], sleep=lambda s: None)
        status, st = c.run()
        self.assertEqual(status, "blocked")
        self.assertEqual(len(calls), 3)                 # three refusals, then stop: not one call for every query group
        self.assertFalse(R.due(db, "a"))                # and not again straight away


    def test_failures_are_printed_not_swallowed(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []

        def gql(text):
            return 200, {"errors": [{"message": "Cannot query field x on type Y"}], "data": None}
        c = R.Capture(db, "a", gql, self.schema, None, [], sleep=lambda s: None, log=lines.append)
        c.run_sweeps(R.build_packs(self.schema)[:1])
        self.assertTrue(any("call failed" in l and "Cannot query field x" in l for l in lines), lines)
        c2 = R.Capture(db, "a", lambda text: (500, {"errors": [{"message": "boom"}]}), self.schema, None, [], sleep=lambda s: None, log=lines.append)
        c2.run_roots(R.root_groups(self.schema)[:1])
        self.assertTrue(any("ACCOUNT QUERY FAILED" in l for l in lines), lines)

    def test_the_arguments_are_the_harvests_and_an_empty_answer_stops_the_run(self):
        sw = R.sweeps(R.build_packs(self.schema))[0]
        q = R.sweep_query(sw, 100, None, "W")
        self.assertNotIn("includeAllStates", q)
        self.assertNotIn("productTypes", q)
        self.assertIn("productTypes: [NON_FILER", R.sweep_query(sw, 100, None, "W", R.OTHER_PRODUCT_TYPES))
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []
        empty = lambda text: (200, {"data": {"systems": {"totalCount": 0, "cursor": None, "systems": []}}})
        c = R.Capture(db, "a", empty, self.schema, None, ["W%d" % i for i in range(20)], sleep=lambda s: None, log=lines.append)
        status, st = c.run()
        self.assertEqual(status, "error")
        self.assertLessEqual(st["calls"], 140)              # the account queries, the 42 count calls and the eight empty sweeps, not the whole plan
        self.assertTrue(any("without returning one system" in l for l in lines), lines)

    def test_the_alias_limit_is_learned_and_the_scalars_are_kept_whole(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []
        limit = 3

        def gql(text):
            if R.alias_count(text) > limit:
                return 400, {"errors": [{"message": "Maximum aliases limit exceeded in this operation"}]}
            row = {"serialNumber": "S1", "systemId": "id1", "__typename": "ONTAPSystem"}
            for k in ("osVersion", "ageInYears", "licenses"):
                if "ONTAPSystem__%s:" % k in text:
                    row["ONTAPSystem__" + k] = {"osVersion": "9.14", "ageInYears": 3, "licenses": ["a"]}[k]
            return 200, {"data": {"systems": {"totalCount": 1, "cursor": None, "systems": [row]}}}
        c = R.Capture(db, "a", gql, self.schema, None, ["W"], sleep=lambda s: None, log=lines.append)
        status, st = c.run()
        self.assertIsNotNone(c.alias_cap)
        self.assertLessEqual(c.alias_cap, limit)
        got = R.read_latest(db, "S1")
        self.assertEqual(got["_scalars"]["osVersion"], "9.14")           # chunks of the scalars come back as one set
        self.assertEqual(got["_scalars"]["ageInYears"], 3)
        self.assertTrue(any("alias limit" in l for l in lines), lines)

    def test_a_sweep_refused_for_its_field_count_is_read_in_parts(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []

        def gql(text):
            if R.alias_count(text) > 5:
                return 400, {"errors": [{"message": "Maximum height (field count) limit exceeded in this operation"}]}
            return 200, {"data": {"systems": {"totalCount": 1, "cursor": None, "systems": [{"serialNumber": "S1", "systemId": "id1", "__typename": "ONTAPSystem"}]}}}
        c = R.Capture(db, "a", gql, self.schema, None, ["W"], sleep=lambda s: None, log=lines.append)
        c.learn_alias_cap = lambda packs: None
        c.run_sweeps(R.build_packs(self.schema))
        self.assertTrue(any("one at a time" in l for l in lines), lines[:5])
        self.assertGreater(c.stats["packsDone"], 0)
        self.assertFalse(any("SWEEP FAILED" in l and "part" not in l and "#" in l and "height" in l for l in lines))

    def test_a_refused_sweep_is_a_failed_sweep_and_is_printed(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []
        c = R.Capture(db, "a", lambda text: (400, {"errors": [{"message": "Syntax Error: nope"}]}), self.schema, None, ["W"], sleep=lambda s: None, log=lines.append)
        c.learn_alias_cap = lambda packs: None
        c.run_sweeps(R.build_packs(self.schema))
        self.assertTrue(any("SWEEP FAILED" in l for l in lines), lines)
        self.assertTrue(any("Syntax Error: nope" in l for l in lines), lines)

    def _fake_wl(self, calls):
        def gql(text):
            calls.append(text)
            if text.startswith("{ systems("):
                row = {"serialNumber": "S1", "systemId": "id1", "__typename": "ONTAPSystem"}
                for k, v in (("osVersion", "9.14"), ("ageInYears", 3), ("licenses", ["a"])):
                    if "ONTAPSystem__%s:" % k in text:
                        row["ONTAPSystem__" + k] = v
                return 200, {"data": {"systems": {"totalCount": 1, "cursor": None, "systems": [row]}}}
            return 200, {"data": {"summary": {"n": 1}, "cases": {"n": 2}}}
        return gql

    def test_a_run_stopped_by_the_time_budget_carries_on_where_it_stopped(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        wls = ["W1", "W2", "W3"]
        calls = []
        full_calls = []
        fdb = sqlite3.connect(":memory:")
        R.init_db(fdb)
        full = R.Capture(fdb, "a", self._fake_wl(full_calls), self.schema, "pub", wls, sleep=lambda s: None, log=lambda m: None)
        self.assertEqual(full.run()[0], "ok")

        first = R.Capture(db, "a", self._fake_wl(calls), self.schema, "pub", wls, sleep=lambda s: None, log=lambda m: None)
        inner = first.gql

        def stop_after_a_few(text):
            if len(calls) > 20:
                first.deadline = 0                       # the time budget ends here
            return inner(text)
        first.gql = stop_after_a_few
        status, st = first.run()
        self.assertEqual(status, "partial")
        n_first = len(calls)
        self.assertGreater(db.execute("SELECT COUNT(*) FROM aiq_raw_progress").fetchone()[0], 0)
        self.assertTrue(R.due.__call__(db, "a") is False)                       # a partial run is not due at once
        calls2, lines = [], []
        second = R.Capture(db, "a", self._fake_wl(calls2), self.schema, "pub", wls, sleep=lambda s: None, log=lines.append)
        status2, st2 = second.run()
        self.assertEqual(status2, "ok")
        self.assertTrue(any("resuming" in l for l in lines), lines)
        self.assertLess(len(calls2), len(full_calls))                          # it did not start over
        self.assertEqual(db.execute("SELECT COUNT(*) FROM aiq_raw_progress").fetchone()[0], 0)   # the cycle is finished: progress cleared
        self.assertEqual(R.read_latest(db, "S1")["_scalars"]["osVersion"], "9.14")

    def test_the_alias_limit_is_searched_once_and_remembered(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        limit = 4
        calls = []

        def gql(text):
            calls.append(R.alias_count(text))
            if R.alias_count(text) > limit:
                return 400, {"errors": [{"message": "Maximum aliases limit exceeded in this operation"}]}
            return 200, {"data": {"systems": {"totalCount": 0, "cursor": None, "systems": []}}}
        c = R.Capture(db, "a", gql, self.schema, "pub", ["W"], sleep=lambda s: None, log=lambda m: None)
        cap = c.learn_alias_cap(R.build_packs(self.schema))
        self.assertIsNotNone(cap)
        self.assertLessEqual(cap, limit)
        self.assertGreaterEqual(cap, limit - 2)                                 # the largest query it accepts, found by bisection
        before = len(calls)
        c2 = R.Capture(db, "a", gql, self.schema, "pub", ["W"], sleep=lambda s: None, log=lambda m: None)
        self.assertEqual(c2.learn_alias_cap(R.build_packs(self.schema)), cap)
        self.assertLessEqual(len(calls) - before, 2)                            # remembered: one call to confirm

    def test_an_argument_the_service_calls_required_is_added_and_remembered(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines, seen = [], []

        def gql(text):
            seen.append(text)
            if text.startswith("{ caseSummary") and "maxDaysSinceCreated" not in text:
                return 200, {"errors": [{"message": "maxDaysSinceCreated is a required argument."}], "data": None}
            if text.startswith("{ caseSummary"):
                return 200, {"data": {"caseSummary": {"n": 7}}}
            return 200, {"data": {}}
        c = R.Capture(db, "a", gql, self.schema, None, ["W1", "W2", "W3"], sleep=lambda s: None, log=lines.append)
        c.run_roots([g for g in R.root_groups(self.schema) if g["name"] == "caseSummary"])
        self.assertTrue(any("needs the argument maxDaysSinceCreated" in l for l in lines), lines)
        self.assertEqual(c.stats["rootsFailed"], [])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM aiq_raw WHERE field LIKE 'root:caseSummary%'").fetchone()[0], 3)   # one answer per watchlist
        c2 = R.Capture(db, "a", gql, self.schema, None, ["W1"], sleep=lambda s: None, log=lambda m: None)
        before = len(seen)
        c2.run_roots([g for g in R.root_groups(self.schema) if g["name"] == "caseSummary"])
        self.assertEqual(len(seen) - before, 1)                                  # the learned argument is used from the first call

    def test_the_write_lock_is_not_held_while_waiting_for_the_next_call(self):
        """Another connection (a web request) must be able to write between two calls of the capture: a lock held across a slow call fails the dashboard with 'database is locked'."""
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "lock.db")
        db = sqlite3.connect(path, timeout=0.2)
        db.execute("PRAGMA journal_mode=WAL")
        R.init_db(db)
        other = sqlite3.connect(path, timeout=0.2)
        other.execute("CREATE TABLE IF NOT EXISTS probe (x)")
        other.commit()
        errors = []

        def gql(text):
            try:
                other.execute("INSERT INTO probe VALUES (1)")
                other.commit()
            except sqlite3.OperationalError as e:
                errors.append(str(e))
            if text.startswith("{ caseSummary"):
                return 200, {"data": {"caseSummary": {"n": 7}}}
            return 200, {"data": {}}
        c = R.Capture(db, "a", gql, self.schema, None, ["W1", "W2", "W3"], sleep=lambda s: None, log=lambda m: None)
        c.run_roots([g for g in R.root_groups(self.schema) if g["name"] == "caseSummary"])
        self.assertEqual(errors, [])
        db.close()
        other.close()

    def test_every_finished_account_query_prints_its_progress(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []

        def gql(text):
            return (200, {"data": {"caseSummary": {"n": 1}}}) if text.startswith("{ caseSummary") else (200, {"data": {}})
        c = R.Capture(db, "a", gql, self.schema, None, ["W1", "W2"], sleep=lambda s: None, log=lines.append)
        roots = [g for g in R.root_groups(self.schema) if g["name"] == "caseSummary"]
        c.run_roots(roots)
        msg = [l for l in lines if "account query caseSummary finished" in l]
        self.assertEqual(len(msg), 1, lines)
        self.assertIn("(1 of 1)", msg[0])
        self.assertIn("2 of 2 watchlists gave data", msg[0])
        self.assertIn("2 pages stored", msg[0])

    def test_a_finished_account_query_is_not_asked_again_after_a_restart(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        roots = [g for g in R.root_groups(self.schema) if g["name"] in ("caseSummary", "forecast", "cases")]
        self.assertEqual(len(roots), 3)
        asked1, asked2, lines = [], [], []

        def gql1(text):
            asked1.append(text.split("(")[0].split("{")[1].strip())
            if len({a for a in asked1}) > 1:
                c1.deadline = 0                          # the run is stopped while the second query is running
            return 200, {"data": {"caseSummary": {"n": 1}, "forecast": {"n": 1}, "cases": {"n": 1, "cursor": None}}}
        c1 = R.Capture(db, "a", gql1, self.schema, None, ["W1", "W2"], sleep=lambda s: None, log=lambda m: None)
        c1.run_roots(roots, "roots|p")
        first = db.execute("SELECT COUNT(*) FROM aiq_raw_progress WHERE plan='roots|p'").fetchone()[0]
        self.assertGreaterEqual(first, 1)
        self.assertLess(first, 3)                        # the query that was cut short is not recorded

        def gql2(text):
            asked2.append(text.split("(")[0].split("{")[1].strip())
            return 200, {"data": {"caseSummary": {"n": 1}, "forecast": {"n": 1}, "cases": {"n": 1, "cursor": None}}}
        c2 = R.Capture(db, "a", gql2, self.schema, None, ["W1", "W2"], sleep=lambda s: None, log=lines.append)
        c2.run_roots(roots, "roots|p")
        self.assertTrue(any("were finished by an earlier run" in l for l in lines), lines)
        done_first = {r[0] for r in db.execute("SELECT unit FROM aiq_raw_progress WHERE plan='roots|p'")}
        self.assertEqual(len(done_first), 3)
        self.assertLess(len(asked2), 6)                  # not all three queries for both watchlists again

    def test_a_refused_account_query_is_not_repeated_for_every_watchlist(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        calls, lines = [], []

        def gql(text):
            calls.append(text)
            return 200, {"errors": [{"message": "interval should be in the range 0 to 6"}], "data": None}
        c = R.Capture(db, "a", gql, self.schema, None, ["W%d" % i for i in range(30)], sleep=lambda s: None, log=lines.append)
        c.run_roots([g for g in R.root_groups(self.schema) if g["name"] == "forecast"])
        self.assertLessEqual(len(calls), 2)
        self.assertEqual(c.stats["rootsFailed"], ["forecast"])


class FocusedCaptureTests(unittest.TestCase):
    """The first capture asks for every published field; later ones only for the fields that gave a value, plus fields the schema has gained or changed."""

    def setUp(self):
        self._harvest_roots = R.HARVEST_ROOTS
        R.HARVEST_ROOTS = set()
        self.addCleanup(setattr, R, "HARVEST_ROOTS", self._harvest_roots)

    def _gql(self, seen):
        def gql(text):
            seen.append(text)
            if text.startswith("{ systems("):
                row = {"serialNumber": "S1", "systemId": "id1", "__typename": "ONTAPSystem", "ONTAPSystem__osVersion": "9.14", "ONTAPSystem__ageInYears": 3,
                       "ONTAPSystem__licenses": None}
                if "ONTAPSystem__newThing:" in text:
                    row["ONTAPSystem__newThing"] = "yes"
                return 200, {"data": {"systems": {"totalCount": 1, "cursor": None, "systems": [row]}}}
            return 200, {"data": {"summary": {"n": 1}, "cases": None}}
        return gql

    def _run(self, db, sdl, seen):
        c = R.Capture(db, "a", self._gql(seen), build_schema(sdl), "pub", ["W"], sleep=lambda s: None, log=lambda m: None)
        c.learn_alias_cap = lambda packs: None
        status, st = c.run()
        return st

    def test_the_second_capture_asks_only_for_fields_that_gave_values_and_for_new_ones(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        first, second, third = [], [], []
        st1 = self._run(db, SDL, first)
        self.assertEqual(st1["mode"], "full")
        self.assertTrue(any("ONTAPSystem__licenses:" in q for q in first))
        st2 = self._run(db, SDL, second)
        self.assertEqual(st2["mode"], "focused")
        sys_q = [q for q in second if q.startswith("{ systems(")]
        self.assertTrue(sys_q and all("ONTAPSystem__osVersion:" in q for q in sys_q[:1]))
        self.assertFalse(any("ONTAPSystem__licenses:" in q or "StorageGrid__" in q for q in sys_q), "fields that gave nothing are not asked again")
        grown = SDL.replace("ageInYears: Int", "ageInYears: Int newThing: String", 1)
        st3 = self._run(db, grown, third)
        self.assertEqual(st3["mode"], "focused")
        self.assertIn("ONTAPSystem.newThing", st3["newOrChangedFields"])
        self.assertTrue(any("ONTAPSystem__newThing:" in q for q in third))
        self.assertIn("ONTAPSystem.newThing", st3["newFieldsWithValues"])

    def test_a_full_capture_is_repeated_after_the_set_number_of_days(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        self._run(db, SDL, [])
        R._state_set(db, "a", "full_at", "2020-01-01T00:00:00Z")
        self.assertEqual(self._run(db, SDL, [])["mode"], "full")

    def test_an_older_full_capture_without_a_list_is_taken_from_its_stored_values(self):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        self._run(db, SDL, [])
        for k in ("useful", "known", "full_at"):
            db.execute("DELETE FROM aiq_raw_state WHERE k=?", (k,))
        db.commit()
        self.assertEqual(self._run(db, SDL, [])["mode"], "focused")


class ScopeTests(unittest.TestCase):
    """Per watchlist is a call for every watchlist; the account-wide read is used only when a count check shows it holds what the watchlists hold."""

    def setUp(self):
        self._harvest_roots = R.HARVEST_ROOTS
        R.HARVEST_ROOTS = set()
        self.addCleanup(setattr, R, "HARVEST_ROOTS", self._harvest_roots)

    def _gql(self, calls, account_wide=True, other_in=()):
        def gql(text):
            calls.append(text)
            wl = text.split('watchlistId: "')[1].split('"')[0] if 'watchlistId: "' in text else None
            other = "productTypes" in text
            n = (1 if (not other or wl in other_in) else 0) if wl else ((3 if not other else len(other_in)) if account_wide else 0)
            if "{ totalCount } }" in text:
                return 200, {"data": {"systems": {"totalCount": n}}}
            rows = [{"serialNumber": "S%s" % (wl or "X"), "systemId": "i", "__typename": "ONTAPSystem"}] if n else []
            return 200, {"data": {"systems": {"totalCount": n, "cursor": None, "systems": rows}}}
        return gql

    def _run(self, calls, **kw):
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        lines = []
        c = R.Capture(db, "a", self._gql(calls, **kw), build_schema(SDL), None, ["W1", "W2", "W3"], sleep=lambda s: None, log=lines.append)
        c.learn_alias_cap = lambda packs: None
        c.run_sweeps(R.build_packs(c.schema))
        return c, lines

    def test_the_account_wide_read_is_used_when_it_holds_what_the_watchlists_hold(self):
        calls = []
        c, lines = self._run(calls, other_in=())
        sweeps = [q for q in calls if "{ totalCount } }" not in q]
        self.assertTrue(sweeps and not any("watchlistId" in q for q in sweeps), "no sweep names a watchlist")
        self.assertEqual(c.stats["scope"]["A"], "account")
        self.assertTrue(any("account-wide" in l for l in lines), lines)
        self.assertFalse(any("productTypes" in q for q in sweeps), "the second pass has nothing to read")

    def test_an_account_wide_answer_that_is_empty_is_not_trusted(self):
        calls = []
        c, lines = self._run(calls, account_wide=False)
        sweeps = [q for q in calls if "{ totalCount } }" not in q and "productTypes" not in q]
        self.assertTrue(sweeps and all("watchlistId" in q for q in sweeps))
        self.assertEqual(c.stats["scope"]["A"], "3 watchlists")

    def test_the_second_pass_reads_only_the_watchlists_that_have_such_systems(self):
        calls = []
        c, lines = self._run(calls, account_wide=False, other_in=("W2",))
        b = [q for q in calls if "productTypes" in q and "{ totalCount } }" not in q]
        self.assertTrue(b and all('watchlistId: "W2"' in q for q in b))
        self.assertEqual(c.stats["scope"]["B"], "1 watchlists")


class SampleTests(unittest.TestCase):
    """A discovery (full) capture reads a sample of the systems: enough to learn which fields hold values."""

    def setUp(self):
        self._harvest_roots = R.HARVEST_ROOTS
        R.HARVEST_ROOTS = set()
        self.addCleanup(setattr, R, "HARVEST_ROOTS", self._harvest_roots)

    def _gql(self, calls, **kw):
        def gql(text):
            calls.append(text)
            if "{ totalCount } }" in text:
                return 200, {"data": {"systems": {"totalCount": 1000 if 'watchlistId' not in text else 10}}}
            rows = [{"serialNumber": "S%d" % i, "systemId": "i", "__typename": "ONTAPSystem"} for i in range(100)]
            return 200, {"data": {"systems": {"totalCount": 1000, "cursor": "more", "systems": rows}}}
        return gql

    def test_the_account_wide_discovery_stops_after_the_sample(self):
        calls = []
        db = sqlite3.connect(":memory:")
        R.init_db(db)
        c = R.Capture(db, "a", self._gql(calls), build_schema(SDL), None, ["W1", "W2"], sleep=lambda s: None, log=lambda m: None)
        c.learn_alias_cap = lambda packs: None
        c.stats["mode"] = "full"
        c.run_sweeps(R.build_packs(c.schema))
        sweeps = [q for q in calls if "{ totalCount } }" not in q and "productTypes" not in q]
        n_sweeps = len(R.sweeps(R.build_packs(c.schema)))
        self.assertLessEqual(len(sweeps), n_sweeps * 3 + 3 * 3)         # three pages of 100 per sweep part, not ten
        self.assertTrue(c.sample)


class SampledSecondPassTests(unittest.TestCase):
    """The second pass (other product types) is sampled too: a few watchlists, not all of them."""

    def test_only_a_spread_of_watchlists_holding_about_the_sample_is_read(self):
        wls = ["W%d" % i for i in range(40)]
        db = sqlite3.connect(":memory:")
        R.init_db(db)

        def gql(text):
            if "{ totalCount } }" in text:
                return 200, {"data": {"systems": {"totalCount": 20}}}
            return 200, {"data": {"systems": {"totalCount": 0, "systems": []}}}
        logs = []
        c = R.Capture(db, "a", gql, build_schema(SDL), None, wls, sleep=lambda s: None, log=logs.append)
        c.stats["mode"] = "full"
        scope = c.plan_scope()
        self.assertTrue(c.sample)
        self.assertLess(len(scope[R.OTHER_PRODUCT_TYPES]), len(wls))
        self.assertGreaterEqual(sum(20 for _ in scope[R.OTHER_PRODUCT_TYPES]), R.SAMPLE_SYSTEMS)
        self.assertTrue(any("other product types" in m for m in logs))


class HeavyFieldSplitTests(unittest.TestCase):
    """A field Active IQ refuses even alone is read as child pieces, so nothing inside it is lost."""
    SDL2 = """
        interface System { serialNumber: String systemId: String }
        type Dev { name: String firmwareRevision: String }
        type Raid { name: String devices: [Dev!]! }
        type Cap { used: Float free: Float }
        type Aggr { name: String capacity: Cap raidGroups: [Raid!]! }
        type Sys implements System { serialNumber: String systemId: String aggregates: [Aggr!]! }
        type Query { systems(pageSize: Int, includeStorageGridNodes: Boolean, after: String, watchlistId: String, productTypes: [String]): SystemPage }
        type SystemPage { totalCount: Int cursor: String systems: [System!]! }
    """

    def test_pieces_keep_the_whole_path_and_are_stored_under_it(self):
        sc = build_schema(self.SDL2)
        pk = [p for p in R.build_packs(sc, None) if p["fields"] == ["aggregates"]][0]
        kids = R.child_packs(sc, pk)
        keys = sorted(k["fields"][0] for k in kids)
        self.assertEqual(keys, ["aggregates._leaves", "aggregates.capacity", "aggregates.raidGroups"])
        self.assertTrue(any("firmwareRevision" in k["text"] for k in kids))
        self.assertEqual(R.child_packs(sc, {"type": "Sys", "fields": ["_scalars"], "items": []}), [])


class InterfaceDepthTests(unittest.TestCase):
    def test_fields_only_an_implementing_type_has_are_asked_for_deep_in_the_tree(self):
        sc = build_schema("""
            interface Adapter { name: String }
            type Bmc implements Adapter { name: String firmwareRevision: String }
            type Slot { adapters: [Adapter!]! }
            type Iface { slots: [Slot!]! }
            type Sys { adapterInterface: Iface }
            type Query { s: Sys }
        """)
        txt = R.field_text(sc, "adapterInterface", sc.type_map["Sys"].fields["adapterInterface"], 0, ("Sys",))
        self.assertIn("... on Bmc { firmwareRevision }", txt)


class WithoutFieldsTests(unittest.TestCase):
    """5.6.709 left the selection set of a removed object field behind, which Active IQ refused (HTTP 400 'must not have a selection') for every later sweep."""

    def test_an_object_field_goes_with_its_whole_selection(self):
        q = "{ a__x: ONTAPSystem { Customer__name: name Customer__quarterlyStats: quarterlyStats { calculatedAt quarter } Customer__id: id } }"
        out = R._without_fields(q, ["quarterlyStats"])
        self.assertEqual(out, "{ a__x: ONTAPSystem { Customer__name: name Customer__id: id } }")

    def test_scalar_with_arguments_and_emptied_parent(self):
        q = "{ a__x: ONTAPSystem { b__y: parent { c__z: only(first: 2) } d__k: keep } }"
        out = R._without_fields(q, ["only"])
        self.assertNotIn("only", out)
        self.assertNotIn("parent", out)         # nothing left to select inside it
        self.assertIn("keep", out)
        self.assertEqual(out.count("{"), out.count("}"))


if __name__ == "__main__":
    unittest.main()
