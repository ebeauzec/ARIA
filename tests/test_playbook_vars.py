"""The patterns a procedure uses to read a list of objects out of a finding must not end on the last dot of an ellipsis (Active IQ shortens a long list with "...")."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [ROOT / "tools" / "playbooks.json", ROOT / "data" / "playbooks_local.json"]


class PlaybookVarsTests(unittest.TestCase):
    SAMPLES = ["volumes: vs1:v1, vs1:v2, ... Next sentence. After", "configured: vs1:v1, vs1:v2, ... Next sentence. After"]

    def test_no_pattern_ends_a_list_at_the_last_dot_of_an_ellipsis(self):
        tested = 0
        for f in FILES:
            if not f.exists():
                continue
            data = json.loads(f.read_text(encoding="utf-8"))
            entries = data if isinstance(data, list) else data.get("playbooks", data.get("procedures", []))
            for e in entries:
                for name, rx in (e.get("vars") or {}).items():
                    if r"\.\s" not in rx:   # only the patterns that end a list at a full stop
                        continue
                    for sample in self.SAMPLES:
                        m = re.search(rx, sample)
                        if m:
                            tested += 1
                            self.assertNotRegex(m.group(1), r"(?<!\.)\.\.$", (f.name, e.get("id"), name, m.group(1)))   # "..": the ellipsis cut one dot short
        self.assertGreater(tested, 0)


if __name__ == "__main__":
    unittest.main()
