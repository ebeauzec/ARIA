"""The server keeps the public Active IQ schema and reads the schema report in DATA_ROOT/data, where the tools look for them (also with ARIA_DATA_DIR set)."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("ARIA_DATA_DIR", tempfile.mkdtemp(prefix="autotam_schema_dir_"))
ROOT = os.path.join(os.path.dirname(__file__), '..')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import server
import aiq_raw_capture as rc
import aiq_schema_watch as watch

try:
    import graphql  # noqa: F401
    HAVE = True
except Exception:
    HAVE = False


class SchemaDirTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)        # a new data volume: no data/ folder yet

    @unittest.skipUnless(HAVE, "graphql-core not installed")
    def test_the_capture_keeps_the_schema_in_the_data_folder(self):
        done = ("done", {"calls": 0, "new": 0, "changed": 0, "unchanged": 0, "packsFailed": [], "rootsFailed": [], "stopped": ""})
        with mock.patch.object(server, "DATA_ROOT", self.root), mock.patch.object(rc, "enabled", return_value=True), mock.patch.object(rc, "due", return_value=True), \
                mock.patch.object(rc, "_fetch_sdl", return_value=("type Query { a: Int }", "2026-01-01")), mock.patch.object(rc, "Capture") as cap:
            cap.return_value.run.return_value = done
            self.assertEqual(server._raw_capture(sqlite3.connect(":memory:"), "t", "a1", []), done[1])
        paths = watch._paths(self.root)
        self.assertTrue(paths["sdl"].is_file())
        self.assertTrue((paths["data"] / "aiq_schema.json").is_file())
        self.assertEqual([p.name for p in self.root.iterdir()], ["data"])

    def test_the_status_reads_the_report_the_watch_writes(self):
        paths = watch._paths(self.root)
        paths["data"].mkdir()
        paths["report"].write_text(json.dumps({"at": "2026-01-01T00:00:00+00:00", "opportunities": [{"title": "T", "improves": "I", "status": "open", "open": ["A.b"]}]}), encoding="utf-8")
        handler = mock.Mock()
        with mock.patch.object(server, "DATA_ROOT", self.root), mock.patch.object(server, "_init_db", return_value=sqlite3.connect(":memory:")), \
                mock.patch.object(watch, "summary", return_value=["line"]):
            server.ProxyHTTPRequestHandler.handle_raw_status(handler)
        code, body = handler._json_response.call_args[0]
        self.assertEqual(code, 200)
        self.assertEqual([o["title"] for o in (body["schema"] or {}).get("opportunities", [])], ["T"])


if __name__ == "__main__":
    unittest.main()
