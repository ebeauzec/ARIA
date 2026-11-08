"""Every document download carries an "About this document" paragraph on its first page: each named deliverable has an entry in _DF_ABOUT, each deck an entry in _DK_ABOUT."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
DECKS = open(os.path.join(ROOT, "decks.js"), encoding="utf-8").read()
DIRECT = open(os.path.join(ROOT, "direct_docs.js"), encoding="utf-8").read()


class DocumentAbout(unittest.TestCase):
    def test_every_named_document_has_an_entry(self):
        block = APP[APP.index("const _DF_ABOUT = {"):APP.index("function _dfAboutPara(")]
        keys = set(re.findall(r"^  '([^']+)':", block, re.M))
        titles = set(re.findall(r"triggerFileDownload\(_dlFilename\('([^']+)'", APP)) - {"Systems Audit"}
        titles |= set(re.findall(r"\['([A-Z][A-Za-z &,]+)', (?:compile\w+|summary|handover|risk|capacity|security|protection)", APP + DIRECT))
        titles |= set(re.findall(r"KINDS = \{[^}]*", DIRECT) and re.findall(r"\w+: \['([^']+)', \w+\]", DIRECT))
        missing = sorted(t for t in titles if t not in keys)
        self.assertEqual(missing, [])

    def test_every_deck_has_an_entry(self):
        kinds = set(re.findall(r"^\s+(\w+): \{ build: deckBuild_", DECKS, re.M)) | set(re.findall(r"(\w+): \{ build: deckBuild_", DECKS))
        block = DECKS[DECKS.index("const _DK_ABOUT = {"):]
        block = block[:block.index("};")]
        for k in kinds:
            self.assertIn("  " + k + ":", block)

    def test_inserted_at_download(self):
        self.assertIn("_dfWithAbout(_dfWithReadingGuide(text), m[1])", APP)


if __name__ == "__main__":
    unittest.main()
