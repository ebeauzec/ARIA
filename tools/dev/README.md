# tools/dev: the development helpers

Scripts for working on AutoTAM, not part of AutoTAM. They live in the repository so a second workstation (or a new session) has the same tools as the first. They
contain no customer names, tokens or machine paths: customers are command-line arguments, paths come from the repository root, and everything they write goes to
`data/dev/` (git-ignored).

| Script | What for |
|---|---|
| `bootstrap.py` | Run first on a workstation: tools present, git hooks path, stale lock, uncommitted work, unpushed commits. `--fix` sets the hooks path. |
| `maintenance.py` | The automatic upkeep: starts the full reference sweep at every assistant session start (hook in the hook settings file), prints the queue and the standing instruction. `report`, `sweep`, `check`. The sweep, the approval and verification of procedures and the link check also run inside AutoTAM every week (`tools/upkeep.py`). |
| `verify_portal_links.py` | Re-checks the list of verified NetApp addresses (`tools/public_portal_links.json`) against NetApp's public pages; `--discover` adds new ones. AutoTAM runs the same check by itself every week (`tools/upkeep.py`). |
| `release.py` | Version bump in all five places (`version.json`, `app.js` APP_VERSION + APP_CHANGELOG, `CHANGELOG.md`, `index_src.html` stamps, README badge). Runs `consistency_check.py` on the live cache first and refuses to release on any contradiction (`--skip-consistency` to bypass). Does not commit or push. |
| `wordcheck.py` | Generates every deliverable and Action Planner section as Word, seeds one adopted Success Plan, checks that each .docx opens, has its headings and the document control table on the title page, and runs `wordlint.py` over it; exits 1 on any finding. Run it (and `ARIA_WORD_TESTS=1 python tests/run_tests.py`) before a release that touches the document code in app.js. |
| `matchscan.py` | Tests every approved procedure's `match` against the risk catalogue in the local cache the way the page matches (title, then title plus detail). Lists procedures set to `matchOn: description` whose pattern occurs only in the detail text (they never fire) and procedures that match nothing in this fleet. Run it after adding or editing a procedure. |
| `deckcheck.py` | Builds the monthly call decks for one customer through the browser code, lints the specs, saves the .pptx files and, with `png` on Windows with PowerPoint, exports every slide to an image. Run it before a release that touches `decks.js`. |
| `wordlint.py` | The layout rules for a .docx: titles left as plain capitals, labels that are not a table, leaked markup, chapter numbers out of sequence or unnumbered, a skipped heading level, an empty chapter, headings that are sentences, double spaces, plural after 1, long keep-with-next runs. `python tools/dev/wordlint.py <folder>`. |
| `patchlib.py` | `edit()` / `replace_once()` for patch scripts: keeps each file's line endings, fails if an anchor is not found exactly once. |
| `coverage.py` | `summary`, `engine`, `example ID`, `record`: how much of the fleet has a procedure for its own system (needs Playwright and the harvested fleet). |
| `baseline.py` | Capture every deliverable and planner section from the demo data (`capture <tag>`), then `compare <tag>` after a change: any document that differs is listed with the first changed lines. Used to prove a change leaves existing output as it was. |
| `direct_sim.py` | Simulated Pure FlashArray and FlashBlade, ONTAP, StorageGRID and E-Series systems (with injectable faults) for testing direct collection without hardware. |
| `docscan.py` | Generate the deliverables for one customer and scan them for product-name mentions, unrenamed model codes and template leaks (needs Playwright). |
| `devlib.py` | Shared: start/stop the test server on port 8091 by PID, open the fleet in a browser. |

Conventions that are easy to get wrong:

* Write patch scripts to a file with the Write tool, not a shell heredoc (backslashes and quotes get mangled), and use `patchlib`.
* The test server is port 8091, one at a time, stopped by PID. Never stop `server.py` by name: that has stopped the owner's own server and harvest before.
* Do not put real customer names, hostnames or serials in a script, a test or a note; the guard will refuse the commit.
* `python tests/run_tests.py` is the suite; the tests that need node skip without it.
| `pagecheck.py` | Opens each .docx of a folder in Word (COM) and reports page-break defects: a table header row on another page than the row after it, a heading apart from its next paragraph or table, a short table row spanning pages. Tables over 60 rows are checked at the header only. `python tools/dev/pagecheck.py <dir> [file fragment]`; run the large documents one at a time. |
- `daily_upkeep.py` — nightly crawl/library/procedures/seed pack job and data-only release (docs/DAILY_UPKEEP.md)
