# Daily upkeep (standing rule)

The development PC runs `python tools/dev/daily_upkeep.py` every night at 02:00 (Windows scheduled task **AutoTAM Daily Upkeep**; wakes the PC, runs when missed, 10 h limit, one instance at a time).

Steps: git fast-forward, documentation crawl (2 readers, 1 request/s, stops on 403/429 and waits 90 min), Active IQ API pages from the Apollo schema, maintenance sweep, procedure drafting/refresh/approval (`tools/upkeep.py`), discovery of new sections/pages/queue items/schema changes (new sitemap sections join the crawl by themselves), then a **data-only release**.

The release happens only when: the only tracked changes are the reference files the job owns (`tools/playbooks.json`, `tools/library_sources.json`, `reference/`), the seed pack was rebuilt, `node --check app.js`, the full test suite and the sensitive-data guard pass. Then `release.py` (generic wording), commit without any assistant credit, push without force. Otherwise nothing is committed; the report says why and the next run tries again.

Report: `data/daily_upkeep_report.json` (shown in the session-start report). Run by hand: `python tools/dev/daily_upkeep.py [--no-release]`. Stop: `Disable-ScheduledTask 'AutoTAM Daily Upkeep'`. Only this PC crawls; other installs get the derived content through the seed pack.

## What the crawl mirrors (data/docs_mirror.db, private, git-ignored, never quoted in a deliverable)

- docs.netapp.com: every current section, then the archived versions of the sections (ONTAP CLI/EMS per release, older StorageGRID, SnapCenter and others), read after all current pages.
- kb.netapp.com: every article listed in the site's own sitemaps (about 50,000), after the documentation. An article the site shows in full is kept in full; for an article the site shows only in part, the part shown to anyone (applies to, description, dates) is kept as a summary. Only what the site shows to anyone is read.
- The Active IQ GraphQL API reference from the Apollo schema (read offline).
- Security advisories (about 4,800) from the advisory feed the site's own page uses (the page itself has no text in its HTML); internal notes and support-portal links of the feed are left out.
- Further published documentation sections found through the master sitemap, and the technical reports, guides and white papers listed in the site's PDF sitemap (text extracted from the PDF; the site's two-second crawl delay is kept).
- Not mirrored: the support portal, the Interoperability Matrix and Hardware Universe (interactive or script driven).
Pace: four readers, one request a second per host (two seconds on the PDF host), a stop on any 403 or 429 and a 90-minute wait. At that pace the whole scope takes several days of crawling; the daily job and the long-running crawl share one lock, so only one runs at a time.
