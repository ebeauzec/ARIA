# Plumb (StoragePerf) integration: where it stands and what comes next

Design note. The integration already exists and runs (see "What is built"); this note says how far it goes today, what the data could add to the reports, and in what order to build it. Phase 1 items 1, 2 and 4 are built (see its status line); Phases 2 to 4 are not.

## Principle: two databases, one contract

* **Plumb owns the time series.** Its VictoriaMetrics (inside Plumb) holds the raw and rolled-up metrics. AutoTAM never connects to it, never copies it and never queries it directly.
* **AutoTAM keeps only snapshots.** What crosses the boundary is the versioned JSON export (`plumb.aria-export/N`). AutoTAM stores each export in its own SQLite tables (`perf_integration.py`, one row per pull or import, 60 kept per customer) and computes everything else in the browser from those.
* **Read-only both ways.** AutoTAM does not write to Plumb or to Active IQ. Plumb demo data (`mock_data: true`) is refused.
* If a richer view is needed (a chart for a period the snapshot does not hold), AutoTAM asks **Plumb's own API** for it. The answer is a small JSON document, not a database connection.

## What is built (5.6.x)

* **Delivery.** Direct pull from a customer's Plumb (`GET /api/aria/export`, optional token, scheduled by `PerfPuller`) or file import for dark sites; Settings > StoragePerf. Both end in the same table.
* **Matching.** Array to Active IQ system by node serial number, then cluster name, then array name; unmatched arrays are listed, not dropped (`getSystemPerf`, `getScopePerf` in app.js).
* **Where it shows.** Action Planner "Performance" section, the performance card on the CSM view, and `compilePerformanceText` inside three documents (Value and ROI text, QBR and service report text, success plan text). Customers with no snapshot get nothing.
* **Content used.** Health per array, front-end or back-end finding with investigate and remediate steps, per-metric average / p95 / max / trend, days to a capacity threshold, EMS events, stale-snapshot warning.
* **Tests.** `tests/test_perf_integration.py`.

## Gaps against what the data could do

| Report area | Today | What measured data adds |
|---|---|---|
| Capacity runway | Active IQ's last-AutoSupport figures; the performance section shows Plumb's own days-to-threshold beside them | One runway per system, taken from the measured growth rate when a recent snapshot exists, labelled with its source and period; Active IQ's figure kept as the fallback |
| Health score | Risks, contracts, capacity, support | A performance-headroom component, only for systems with a fresh snapshot, so a system without Plumb is not penalised |
| Prioritising findings | Severity and advisory data only | Mark findings whose system or volumes are busy (the same CVE matters more on a controller at 80 percent CPU); needs per-volume or per-node load in the export |
| Platform replacement | End-of-availability dates and a generic replacement list | Peak and sustained IOPS, throughput, latency percentiles and capacity growth as the sizing input for the Technical Solution Proposal and refresh plan |
| Upgrade planning | Waves and order | Quietest windows per cluster (hour-of-week load), so the runbook proposes a window |
| Upgrade proof | None | Before and after p95 latency for each system around its upgrade date |
| Support cases | Listed | A latency or EMS-event overlay on the case timeline in the QBR |
| Decks | No performance chart | Capacity and Operations decks get trend charts and a "top consumers" slide |

## Phases

**Phase 1: use what the export already carries (no Plumb change).**
1. Measured runway replaces Active IQ's in the capacity cards, decks and documents when the snapshot is fresh; the source and the date are printed. One helper (`_perfRunway(sys)`) used by every reader so documents agree.
2. Performance-headroom component in the health score (weight small, absent without data).
3. Capacity and Operations decks: latency and capacity trend charts from `sparkline`; Word documents: the existing section gets the same chart as an image.
4. Check that every document that prints a runway prints the same number (the rule behind the recent upgrade-target consistency work).

*Status:* items 1, 2 and 4 are built (5.6.508): `_perfRunway` / `_applyPerfRunway` put the measured runway on each matched system's projection (Active IQ's figure kept in `_aiq`, source printed as "Measured"), `_perfHealthFactor` adds the headroom component to the health score, and `tools/dev/perfcheck.py` checks fresh, stale, missing and unmatched cases. Item 3 is built (5.6.509): `_pfSeries` buckets a sparkline, the Word documents draw a latency and a capacity line for the two worst arrays, and the Operations and Capacity decks get a line slide (`_dkPerfSlide`).

**Phase 2: schema v2, additive only (agree with Plumb).** New optional fields, so v1 readers keep working:
* `workload`: peak and average IOPS, throughput, read/write mix, per array and per node.
* `top_consumers`: top volumes or SVMs by IOPS, throughput and latency (names are customer data: AutoTAM shows them in the customer's own documents only, never in logs or the repository).
* `load_profile`: 168 buckets (hour of week) of average utilisation, from which `quiet_windows` are derived.
* `period_compare`: the same period one cycle earlier, for before/after.
Plumb computes these from its VictoriaMetrics; AutoTAM stores them in the snapshot JSON as it does today.

**Phase 3: correlation.**
* Before/after around each upgrade date from the plan tracking data.
* Overlay of support cases and EMS events on the latency trend.
* Findings ranked by load.

**Phase 4: on-prem deployment.**
* When AutoTAM runs on the customer's site, the Plumb URL is a local address; setup offers "add the Plumb on this network" (a source with a generated token) instead of asking for a customer, address and token by hand.
* Plumb and AutoTAM stay separate processes with separate data folders; the Docker and desktop packaging only share a network.
* The pull interval and snapshot retention are Settings values; retention is by count and by age, not by size.

## Rules that carry over

* No customer names, array names, volume names or hostnames in the repository, tests, examples or release notes; demo data only (`tools/build_demo_storageperf.py`).
* Compliance rules apply to anything Plumb publishes (public NetApp sources only).
* A snapshot older than the stale limit is shown as old and never used for a runway or health figure.
* Matching failures are shown to the user (unmatched list); no system is guessed from a partial name.
* Every new reader gets a test with a stale, a missing and a mock snapshot.

## Open points

* Which of Plumb's metrics exist per volume and per node for NetApp (the export is per array today).
* Whether the export can carry the 168-bucket profile without passing the 30 MB import limit with many arrays (it should: roughly 170 numbers per array).
* Where ARIA's own direct collection overlaps Plumb (capacity and basic health): Plumb is the source for time series, direct collection for configuration and inventory; the reports prefer Plumb only for the series.
* Pure systems: Plumb collects them, ARIA's Pure data is separate; matching by array name needs a rule once Pure arrays are added.
