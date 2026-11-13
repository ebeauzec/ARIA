"""A harvest runs longer than Active IQ's access token lives: the token is renewed during the run, a call Active IQ refuses is repeated with a new token, and a harvest
whose queries failed does not blank what the previous harvest held (server._auth_*, _gql_live, _rest, _keep_unseen_findings)."""
import json
import os
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import server as S

OK_PAGE = {"data": {"riskInstances": {"riskInstances": [{"system": {"serialNumber": "S1"}}], "cursor": None}}}
REFUSED = {"data": {"riskInstances": None}, "errors": [{"message": "Unable to fetch watchlist details: Request failed with status code 401"}]}


class Net:
    """Stands in for the network: the token exchange hands out t2, t3, ...; a GraphQL call is refused unless it carries the newest token."""

    def __init__(self, accept_only=None):
        self.minted = 1
        self.calls = []
        self.accept_only = accept_only          # None: accept every token; else the only token that works

    def http(self, method, url, headers=None, body=None, **kw):
        headers = headers or {}
        if url.endswith("/v1/tokens/accessToken"):
            self.minted += 1
            self.calls.append(("exchange", None))
            return 200, json.dumps({"access_token": "t%d" % self.minted}).encode()
        tok = (headers.get("Authorization") or headers.get("authorizationToken") or "").replace("Bearer ", "")
        self.calls.append(("call", tok))
        if self.accept_only and tok != self.accept_only(self):
            return (401, b"{}") if "graphql" not in url else (200, json.dumps(REFUSED).encode())
        return 200, json.dumps(OK_PAGE).encode()


class Tokens(unittest.TestCase):
    def setUp(self):
        self.net = Net()
        self._http = S._http
        S._http = self.net.http
        S._auth.clear()
        S._auth_thread.clear()
        self.addCleanup(self._restore)

    def _restore(self):
        S._http = self._http
        S._auth.clear()
        S._auth_thread.clear()

    def on_worker(self, fn):
        """Run fn on another thread, as the harvest's worker pools do (aggregates, per-customer health score and recommendations), and return its result."""
        out = []
        t = threading.Thread(target=lambda: out.append(fn()))
        t.start()
        t.join()
        return out[0]

    def test_a_token_that_has_aged_out_is_renewed_before_the_call(self):
        S._auth_begin("refresh-secret", "t1")
        S._auth["t1"]["issued"] = time.time() - S._TOKEN_RENEW_AFTER_S - 5
        self.assertEqual(S._auth_token("t1"), "t2")
        self.assertEqual(S._auth_token("t1"), "t2")                       # the old token keeps mapping to the current one, no second exchange
        self.assertEqual([c for c in self.net.calls if c[0] == "exchange"], [("exchange", None)])
        self.assertEqual(S._auth_stats(), {"renewals": 1, "refused": 0})

    def test_a_young_token_is_left_alone(self):
        S._auth_begin("refresh-secret", "t1")
        self.assertEqual(S._auth_token("t1"), "t1")
        self.assertEqual(self.net.calls, [])

    def test_someone_elses_token_is_untouched(self):
        S._auth_begin("refresh-secret", "t1")
        S._auth["t1"]["issued"] = time.time() - 10 * S._TOKEN_RENEW_AFTER_S
        self.assertEqual(S._auth_token("someone-elses-token"), "someone-elses-token")
        self.assertEqual(self.on_worker(lambda: S._auth_token("someone-elses-token")), "someone-elses-token")
        self.assertEqual(self.net.calls, [])                              # a call that carries another token is sent as it came

    def test_a_worker_thread_of_the_harvest_gets_the_current_token(self):
        S._auth_begin("refresh-secret", "t1")
        S._auth["t1"]["issued"] = time.time() - S._TOKEN_RENEW_AFTER_S - 5
        self.assertEqual(self.on_worker(lambda: S._auth_token("t1")), "t2")            # the pools that run last carry the first token and must not send it
        self.assertEqual(S._auth_token("t1"), "t2")                       # the harvest's own thread sees the same renewal: one exchange, not two
        self.assertEqual([c for c in self.net.calls if c[0] == "exchange"], [("exchange", None)])
        self.assertEqual(S._auth_stats(), {"renewals": 1, "refused": 0})

    def test_a_graphql_call_on_a_worker_thread_is_repeated_after_a_refusal(self):
        self.net.accept_only = lambda n: "t2"
        S._auth_begin("refresh-secret", "t1")
        st, resp = self.on_worker(lambda: S._gql_live("t1", "query { aggregates { x } }"))
        self.assertEqual(resp, OK_PAGE)
        self.assertEqual([c for c in self.net.calls if c[0] == "call"], [("call", "t1"), ("call", "t2")])

    def test_a_refusal_on_a_worker_thread_is_counted_for_the_harvest(self):
        self.net.accept_only = lambda n: "never"
        S._auth_begin("refresh-secret", "t1")
        self.on_worker(lambda: S._gql_live("t1", "query { aggregates { x } }"))
        self.assertEqual(S._auth_stats()["refused"], 1)

    def test_the_tokens_are_forgotten_when_the_harvest_ends(self):
        S._auth_begin("refresh-secret", "t1")
        S._auth["t1"]["issued"] = time.time() - S._TOKEN_RENEW_AFTER_S - 5
        S._auth_token("t1")
        self.assertEqual(sorted(S._auth), ["t1", "t2"])
        self.assertEqual(S._auth_end(), (1, 0))
        self.assertEqual((S._auth, S._auth_thread), ({}, {}))
        self.assertEqual(S._auth_token("t1"), "t1")

    def test_a_personal_access_token_is_never_renewed(self):
        S._auth_begin("pat:" + "x" * 40, "pat:" + "x" * 40)
        self.assertEqual((S._auth, S._auth_thread), ({}, {}))

    def test_a_graphql_call_refused_with_401_is_repeated_with_a_new_token(self):
        self.net.accept_only = lambda n: "t2"                             # t1 has run out
        S._auth_begin("refresh-secret", "t1")
        st, resp = S._gql_live("t1", "query { riskInstances { x } }")
        self.assertEqual(resp, OK_PAGE)
        self.assertEqual([c for c in self.net.calls if c[0] == "call"], [("call", "t1"), ("call", "t2")])
        self.assertEqual(S._auth_stats(), {"renewals": 1, "refused": 0})
        self.net.calls.clear()
        S._gql_live("t1", "query { next }")                                # later calls go straight out with the new token
        self.assertEqual(self.net.calls, [("call", "t2")])

    def test_a_refusal_that_a_new_token_does_not_cure_is_counted_not_looped(self):
        self.net.accept_only = lambda n: "never"
        S._auth_begin("refresh-secret", "t1")
        st, resp = S._gql_live("t1", "query { riskInstances { x } }")
        self.assertIn("errors", resp)
        self.assertEqual(len([c for c in self.net.calls if c[0] == "call"]), 2)     # once, then once more with the renewed token
        self.assertEqual(S._auth_stats()["refused"], 1)

    def test_a_refusal_that_keeps_coming_does_not_hammer_the_token_endpoint(self):
        self.net.accept_only = lambda n: "never"
        S._auth_begin("refresh-secret", "t1")
        for _ in range(5):
            S._gql_live("t1", "query { riskInstances { x } }")
        self.assertEqual(len([c for c in self.net.calls if c[0] == "exchange"]), 1)     # one renewal, not one per refused call
        self.assertEqual(S._auth_stats()["refused"], 5)

    def test_without_a_registered_harvest_nothing_changes(self):
        self.net.accept_only = lambda n: "never"
        st, resp = S._gql_live("t1", "query { a }")
        self.assertIn("errors", resp)
        self.assertEqual(len(self.net.calls), 1)                          # no exchange, no repeat

    def test_the_watchlist_list_is_repeated_after_http_401(self):
        self.net.accept_only = lambda n: "t2"
        S._auth_begin("refresh-secret", "t1")
        st, raw = S._rest("watchlist_list", token="t1")
        self.assertEqual(st, 200)
        self.assertEqual([c for c in self.net.calls if c[0] == "call"], [("call", "t1"), ("call", "t2")])

    def test_the_exchange_itself_is_not_wrapped(self):
        S._auth_begin("refresh-secret", "t1")
        st, raw = S._rest("access_token", refresh_token="refresh-secret")
        self.assertEqual((st, json.loads(raw)["access_token"]), (200, "t2"))
        self.assertEqual(S._auth_stats()["renewals"], 0)                   # only a renewal made by the harvest counts


def sysrec(serial, risks=(), cases=()):
    return {"serialNumber": serial, "risks": [dict(r) for r in risks], "cases": [dict(c) for c in cases]}


class KeepWhatFailedQueriesLeftEmpty(unittest.TestCase):
    def setUp(self):
        self.r1 = {"riskId": "10871", "severity": "CRITICAL", "cves": [{"id": "CVE-2026-1"}], "systemRiskDetail": "x"}
        self.r2 = {"riskId": "4578", "severity": "HIGH"}
        self.c1 = {"caseId": "C1", "system": {"serialNumber": "A"}}
        self.prev = {"systems": [sysrec("A", [self.r1, self.r2], [self.c1]), sysrec("B", [self.r2]), sysrec("C")], "risks": [{"riskId": "10871"}, {"riskId": "4578"}],
                     "cases": [self.c1], "tamRenewals": [{"id": 1}], "tamOsVersions": {"x": 1}, "watchlists": [{"id": "w"}]}

    def new(self, **over):
        res = {"systems": [sysrec("A"), sysrec("B", [self.r2]), sysrec("C"), sysrec("D")], "risks": [{"riskId": "4578"}], "cases": [], "tamRenewals": [], "tamOsVersions": {},
               "watchlists": [], "totalRisks": 1, "totalCases": 0, "totalRiskInstances": 1, "riskInstances": 1}
        res.update(over)
        return res

    def test_risks_and_cases_of_systems_that_came_back_empty_are_kept(self):
        res = self.new()
        kept = S._keep_unseen_findings(res, self.prev, risks=True, cases=True)
        a = res["systems"][0]
        self.assertEqual([r["riskId"] for r in a["risks"]], ["10871", "4578"])
        self.assertTrue(a["_risksKeptFromPreviousHarvest"] and a["_casesKeptFromPreviousHarvest"])
        self.assertEqual(kept, {"risks": 1, "cases": 1, "reference": 0})
        self.assertEqual([r["riskId"] for r in res["systems"][1]["risks"]], ["4578"])      # B already has its own: untouched
        self.assertNotIn("_risksKeptFromPreviousHarvest", res["systems"][1])
        self.assertEqual(res["systems"][2]["risks"], [])                                   # C had none before either
        self.assertEqual(res["systems"][3]["risks"], [])                                   # D is new
        self.assertEqual(sorted(r["riskId"] for r in res["risks"]), ["10871", "4578"])     # the risk definition comes back too
        self.assertEqual((res["totalRisks"], res["totalRiskInstances"], res["riskInstances"], res["totalCases"]), (2, 3, 3, 1))
        self.assertEqual([c["caseId"] for c in res["cases"]], ["C1"])

    def test_only_what_failed_is_kept(self):
        res = self.new()
        S._keep_unseen_findings(res, self.prev, risks=False, cases=True)
        self.assertEqual(res["systems"][0]["risks"], [])                                   # the risk query did not fail: no risks is the answer
        self.assertEqual(len(res["systems"][0]["cases"]), 1)

    def test_empty_reference_lists_are_kept_only_when_asked(self):
        res = self.new()
        S._keep_unseen_findings(res, self.prev)
        self.assertEqual(res["tamRenewals"], [])
        kept = S._keep_unseen_findings(res, self.prev, reference=True)
        self.assertEqual((res["tamRenewals"], res["tamOsVersions"], res["watchlists"]), ([{"id": 1}], {"x": 1}, [{"id": "w"}]))
        self.assertEqual(kept["reference"], 3)
        res2 = self.new(tamRenewals=[{"id": 9}])
        S._keep_unseen_findings(res2, self.prev, reference=True)
        self.assertEqual(res2["tamRenewals"], [{"id": 9}])                                 # a list that has content is the new answer

    def test_no_previous_harvest_is_no_harm(self):
        res = self.new()
        self.assertEqual(S._keep_unseen_findings(res, None, risks=True, cases=True, reference=True), {"risks": 0, "cases": 0, "reference": 0})


if __name__ == "__main__":
    unittest.main()
