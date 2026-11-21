"""How the harvest answers the errors NetApp documents for the Active IQ GraphQL API (docs.netapp.com digital-advisor-automation, error handling and rate limits)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402


def err(code, msg="x"):
    return {"errors": [{"message": msg, "extensions": {"code": code}}]}


OK = {"data": {"systems": {"systems": [{"serialNumber": "S1"}], "cursor": None}}}


class ErrorHandlingTests(unittest.TestCase):
    def test_documented_codes_are_read(self):
        r = {"errors": [{"extensions": {"code": "FORBIDDEN"}}, {"message": "m"}, "text"]}
        self.assertEqual(server._error_codes(r), {"FORBIDDEN"})
        self.assertEqual(server._error_codes(None), set())

    def test_unauthenticated_gets_a_new_token_but_forbidden_does_not(self):
        self.assertTrue(server._is_auth_failure(200, err("UNAUTHENTICATED", "no token")))
        self.assertTrue(server._is_auth_failure(401, {}))
        self.assertFalse(server._is_auth_failure(200, err("FORBIDDEN", "role missing")))
        self.assertFalse(server._is_auth_failure(200, err("BAD_USER_INPUT", "bad")))

    def _page(self, answers):
        slept = []
        with mock.patch.object(server, "_gql", side_effect=list(answers)) as g:
            out = server._gql_page("t", "q", tries=4, pause=1.0, sleep=slept.append)
        return out, g.call_count, slept

    def test_http_429_is_retried_with_growing_pauses(self):
        (st, resp, failed), calls, slept = self._page([(429, err("USER_API_RATE_LIMIT_EXCEEDED")), (429, err("USER_API_RATE_LIMIT_EXCEEDED")), (200, OK)])
        self.assertFalse(failed)
        self.assertEqual(calls, 3)
        self.assertEqual(slept, [1.0, 2.0])

    def test_a_rate_limit_or_timeout_code_in_a_200_answer_is_retried_too(self):
        for code in ("USER_API_RATE_LIMIT_EXCEEDED", "REQUEST_TIMEOUT"):
            (st, resp, failed), calls, slept = self._page([(200, err(code)), (200, OK)])
            self.assertFalse(failed, code)
            self.assertEqual(calls, 2, code)

    def test_http_504_timeout_gives_up_after_the_tries_and_says_failed(self):
        (st, resp, failed), calls, slept = self._page([(504, err("REQUEST_TIMEOUT"))] * 4)
        self.assertTrue(failed)
        self.assertEqual(calls, 4)

    def test_an_error_about_the_query_is_not_retried(self):
        for code in ("BAD_USER_INPUT", "FORBIDDEN", "NOT_FOUND_ERROR"):
            (st, resp, failed), calls, slept = self._page([(200, err(code))])
            self.assertFalse(failed, code)
            self.assertEqual(calls, 1, code)


if __name__ == "__main__":
    unittest.main()


class AdapterFirmwareTests(unittest.TestCase):
    def test_the_sp_or_bmc_adapter_firmware_is_read(self):
        r = {"adapterInterface": {"slots": [{"adapters": [{"__typename": "EthernetAdapter", "firmwareRevision": "1.0"},
                                                         {"__typename": "BaseboardManagementControllerAdapter", "firmwareRevision": " 13.8 "}]}]}}
        self.assertEqual(server._sp_adapter_firmware(r), {"type": "BMC", "version": "13.8"})
        self.assertEqual(server._sp_adapter_firmware({"adapterInterface": {"slots": [{"adapters": [{"__typename": "ServiceProcessorAdapter", "firmwareRevision": "5.11P3"}]}]}}),
                         {"type": "SP", "version": "5.11P3"})
        self.assertIsNone(server._sp_adapter_firmware({"adapterInterface": {"slots": [{"adapters": [{"__typename": "ServiceProcessorAdapter", "firmwareRevision": None}]}]}}))
        self.assertIsNone(server._sp_adapter_firmware({}))

    def test_the_query_fragment_exists_and_is_small(self):
        import json
        frag = json.loads((Path(__file__).resolve().parent.parent / "api_queries.json").read_text(encoding="utf-8"))["fragments"]["ONTAP_SPFW_FIELDS"]
        self.assertIn("ServiceProcessorAdapter { firmwareRevision }", frag)
        self.assertLess(len(frag), 600)
