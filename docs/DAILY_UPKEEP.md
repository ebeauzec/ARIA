# Daily upkeep (standing rule)

The development PC runs `python tools/dev/daily_upkeep.py` every night at 02:00 (Windows scheduled task **AutoTAM Daily Upkeep**; wakes the PC, runs when missed, 10 h limit, one instance at a time).

Steps: git fast-forward, documentation crawl (2 readers, 1 request/s, stops on 403/429 and waits 90 min), Active IQ API pages from the Apollo schema, maintenance sweep, procedure drafting/refresh/approval (`tools/upkeep.py`), discovery of new sections/pages/queue items/schema changes (new sitemap sections join the crawl by themselves), then a **data-only release**.

The release happens only when: the only tracked changes are the reference files the job owns (`tools/playbooks.json`, `tools/library_sources.json`, `reference/`), the seed pack was rebuilt, `node --check app.js`, the full test suite and the sensitive-data guard pass. Then `release.py` (generic wording), commit without any assistant credit, push without force. Otherwise nothing is committed; the report says why and the next run tries again.

Report: `data/daily_upkeep_report.json` (shown in the session-start report). Run by hand: `python tools/dev/daily_upkeep.py [--no-release]`. Stop: `Disable-ScheduledTask 'AutoTAM Daily Upkeep'`. Only this PC crawls; other installs get the derived content through the seed pack.
