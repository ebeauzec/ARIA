"""The monthly call decks (decks.js).

  * rule tests: deckLint() reports a slide with a known defect and passes a clean one (fast; needs node, skipped without it);
  * the full check: both decks are built through the browser code for a demo customer, linted and rendered to .pptx, and the files are checked as valid
    PowerPoint packages. It needs Playwright, so it runs only when ARIA_WORD_TESTS=1, with the Word layout check.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const ctx = { console, window: {} }; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8') + '\nthis.__lint = deckLint;', ctx);
const spec = JSON.parse(process.argv[3]);
console.log(JSON.stringify(ctx.__lint(spec)));
"""


def _lint(spec):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "decks.js"), json.dumps(spec)], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


def _slide(**kw):
    s = {"type": "kpis", "title": "A title", "notes": "n", "source": "Source: x", "tiles": [{"label": "a", "value": "1", "sub": "s", "tone": "good"}, {"label": "b", "value": "2", "sub": "s", "tone": "good"}]}
    s.update(kw)
    return s


def _deck(*slides):
    return {"kind": "x", "title": "T", "customer": "C", "date": "D", "slides": list(slides)}


@unittest.skipIf(NODE is None, "node is not installed")
class RuleTests(unittest.TestCase):
    def test_clean_slide_passes(self):
        self.assertEqual(_lint(_deck(_slide())), [])

    def test_empty_deck(self):
        self.assertTrue(any("no slides" in m for m in _lint(_deck())))

    def test_missing_notes_and_source(self):
        m = _lint(_deck(_slide(notes="", source="")))
        self.assertTrue(any("speaker notes" in x for x in m) and any("source line" in x for x in m))

    def test_title_too_long(self):
        self.assertTrue(any("title" in m for m in _lint(_deck(_slide(title="x" * 81)))))

    def test_tile_count(self):
        one = _slide(tiles=[{"label": "a", "value": "1", "sub": "s", "tone": "good"}])
        self.assertTrue(any("tiles" in m for m in _lint(_deck(one))))

    def test_tile_value_too_long(self):
        t = [{"label": "a", "value": "123456789", "sub": "s", "tone": "good"}, {"label": "b", "value": "2", "sub": "s", "tone": "good"}]
        self.assertTrue(any("too long" in m for m in _lint(_deck(_slide(tiles=t)))))

    def test_leaked_text(self):
        for bad in ("undefined", "the next harvest", "[object Object]", "${x}"):
            self.assertTrue(any("should not appear" in m for m in _lint(_deck(_slide(lead=bad)))), bad)

    def test_plural_after_one(self):
        self.assertTrue(any("plural" in m for m in _lint(_deck(_slide(lead="1 systems are open")))))

    def test_too_many_rows(self):
        items = [{"what": "w", "who": "o", "when": "d"}] * 7
        self.assertTrue(any("more than 6" in m for m in _lint(_deck(_slide(type="decisions", items=items, tiles=None)))))

    def test_owner_too_long(self):
        items = [{"what": "w", "who": "x" * 33, "when": "d"}]
        self.assertTrue(any("owner" in m for m in _lint(_deck(_slide(type="decisions", items=items, tiles=None)))))

    def test_scorecard_area_count(self):
        d = [{"name": "A", "tone": "good", "status": "Good", "line": "fine"}]
        self.assertTrue(any("3 to 6 areas" in m for m in _lint(_deck(_slide(type="scorecard", domains=d, tiles=None, verdict="v")))))

    def test_timeline_action_too_long(self):
        cols = [{"head": "30", "items": ["x" * 79]}, {"head": "60", "items": []}, {"head": "90", "items": []}]
        self.assertTrue(any("78 characters" in m for m in _lint(_deck(_slide(type="timeline", cols=cols, tiles=None)))))

    def test_chart_without_data(self):
        c = _slide(type="chart", series=[{"name": "a", "values": [0, 0]}], tiles=None)
        self.assertTrue(any("no data" in m for m in _lint(_deck(c))))

    def test_same_title_twice(self):
        self.assertTrue(any("same title" in m for m in _lint(_deck(_slide(), _slide()))))


@unittest.skipUnless(os.environ.get("ARIA_WORD_TESTS") == "1", "set ARIA_WORD_TESTS=1 to build the decks in the browser")
class FullTests(unittest.TestCase):
    def test_decks_build_and_lint(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "dev" / "deckcheck.py"), "Harbourview", d], capture_output=True, text=True, timeout=600, cwd=str(ROOT))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("lint problems: 0", r.stdout)
            for kind in ("summary", "exec", "ops", "security", "capacity", "progress"):
                f = Path(d) / (kind + ".pptx")
                self.assertTrue(f.exists(), kind)
                with zipfile.ZipFile(f) as z:
                    self.assertIsNone(z.testzip())
                    names = z.namelist()
                    self.assertGreaterEqual(len([n for n in names if n.startswith("ppt/slides/slide")]), 3)
                    self.assertTrue(any(n.startswith("ppt/notesSlides/") for n in names), "speaker notes")
                    self.assertIn('<p:notesSz cx="6858000" cy="9144000"/>', z.read("ppt/presentation.xml").decode("utf-8"), "notes page size")


if __name__ == "__main__":
    unittest.main()
