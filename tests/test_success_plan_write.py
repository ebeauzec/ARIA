"""
test_success_plan_write.py - the server-side Success Plan write (server._sp_mutate).

The write is made with the refresh token of the Active IQ account that owns the customer, kept in the server's configuration. These tests pin what the
endpoint accepts: only the six Success Plan operations, the query text from api_queries.json, an account that exists, and no token ever in a response.
Stdlib only; the token exchange and the GraphQL call are replaced, so nothing leaves the machine.

Run via: python tests/run_tests.py  (or directly: python tests/test_success_plan_write.py)
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import server

ACCOUNTS = [{"id": "a1", "label": "Account One", "refreshToken": "SECRET-ONE", "enabled": True},
            {"id": "a2", "label": "Account Two", "refreshToken": "SECRET-TWO", "enabled": True}]


class SuccessPlanWriteTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.tok = mock.patch.object(server, "_access_token_for", side_effect=lambda a: "ACCESS-" + a["id"])
        self.gql = mock.patch.object(server, "_gql", side_effect=lambda tok, q, v=None: (self.calls.append((tok, q, v)) or (200, {"data": {"createSuccessPlan": {"success": True, "id": "p1"}}})))
        self.acc = mock.patch.object(server, "_get_accounts", return_value=ACCOUNTS)
        for p in (self.tok, self.gql, self.acc):
            p.start()
            self.addCleanup(p.stop)

    def test_create_uses_the_owning_accounts_token_and_the_stored_query(self):
        r = server._sp_mutate({"op": "CreateCSP", "accountId": "a2", "variables": {"accountPlan": {"nagpId": "N1"}}})
        self.assertTrue(r["ok"])
        tok, q, v = self.calls[0]
        self.assertEqual(tok, "ACCESS-a2")
        self.assertIn("mutation CreateCSP", q)
        self.assertEqual(v, {"accountPlan": {"nagpId": "N1"}})
        self.assertEqual(r["response"]["data"]["createSuccessPlan"]["id"], "p1")

    def test_no_token_in_any_response(self):
        for body in ({"op": "check", "accountId": "a1"}, {"op": "CreateCSP", "accountId": "a1", "variables": {}}):
            txt = repr(server._sp_mutate(body))
            self.assertNotIn("SECRET", txt)
            self.assertNotIn("ACCESS-", txt)

    def test_only_success_plan_operations_are_accepted(self):
        for op in ("AckRisk", "DeleteEverything", "", "createcsp"):
            r = server._sp_mutate({"op": op, "accountId": "a1", "variables": {}})
            self.assertFalse(r["ok"], op)
            self.assertEqual(r["code"], "OP")
        self.assertEqual(self.calls, [])

    def test_the_browser_cannot_send_its_own_query_text(self):
        server._sp_mutate({"op": "CreateCSP", "accountId": "a1", "variables": {"accountPlan": {}}, "query": "mutation Evil { x }"})
        self.assertNotIn("Evil", self.calls[0][1])

    def test_unknown_account_with_several_configured_is_refused(self):
        r = server._sp_mutate({"op": "CreateCSP", "accountId": "nope", "variables": {}})
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "NO_ACCOUNT")
        self.assertEqual(self.calls, [])

    def test_a_single_account_is_used_when_none_is_named(self):
        with mock.patch.object(server, "_get_accounts", return_value=ACCOUNTS[:1]):
            r = server._sp_mutate({"op": "CreateCSP", "variables": {}})
        self.assertTrue(r["ok"])
        self.assertEqual(self.calls[0][0], "ACCESS-a1")

    def test_check_only_exchanges_the_token(self):
        r = server._sp_mutate({"op": "check", "accountId": "a1"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["account"], "Account One")
        self.assertEqual(self.calls, [])

    def test_a_rejected_token_is_reported_not_raised(self):
        with mock.patch.object(server, "_access_token_for", side_effect=Exception("Active IQ rejected the refresh token (HTTP 401)")):
            r = server._sp_mutate({"op": "CreateCSP", "accountId": "a1", "variables": {}})
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "TOKEN")
        self.assertIn("401", r["error"])

    def test_variables_must_be_an_object(self):
        r = server._sp_mutate({"op": "CreateCSP", "accountId": "a1", "variables": "x"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "ARGS")

    def test_a_write_refused_for_lack_of_access_is_tried_with_the_next_account(self):
        answers = iter([(200, {"errors": [{"message": "Access is restricted"}]}), (200, {"data": {"createSuccessPlan": {"success": True, "id": "p2"}}})])
        with mock.patch.object(server, "_gql", side_effect=lambda tok, q, v=None: (self.calls.append((tok, q, v)) or next(answers))):
            r = server._sp_mutate({"op": "CreateCSP", "accountId": "a1", "accountIds": ["a1", "Account Two"], "variables": {"accountPlan": {}}})
        self.assertEqual([c[0] for c in self.calls], ["ACCESS-a1", "ACCESS-a2"])
        self.assertEqual(r["response"]["data"]["createSuccessPlan"]["id"], "p2")
        self.assertEqual(r["account"], "Account Two")
        self.assertEqual(r["tried"], ["Account One", "Account Two"])

    def test_every_account_refused_returns_the_refusal_and_names_the_accounts_tried(self):
        with mock.patch.object(server, "_gql", side_effect=lambda tok, q, v=None: (200, {"errors": [{"message": "Access is restricted"}]})):
            r = server._sp_mutate({"op": "CreateCSP", "accountId": "a2", "accountIds": ["a1"], "variables": {}})
        self.assertEqual(r["response"]["errors"][0]["message"], "Access is restricted")
        self.assertEqual(r["tried"], ["Account Two", "Account One"])

    def test_another_kind_of_error_is_not_retried_with_a_different_account(self):
        with mock.patch.object(server, "_gql", side_effect=lambda tok, q, v=None: (self.calls.append(tok) or (200, {"errors": [{"message": "Variable nagpId is invalid"}]}))):
            r = server._sp_mutate({"op": "CreateCSP", "accountId": "a1", "accountIds": ["a2"], "variables": {}})
        self.assertEqual(self.calls, ["ACCESS-a1"])
        self.assertEqual(r["tried"], ["Account One"])


if __name__ == "__main__":
    unittest.main()
