# What the raw capture showed (2026-11-21)

Compared per system with the harvest cache on the first full capture (about 210 clusters read, one sampled pass over the second product types). No customer names or serials are listed here.

## Agreement with the harvest

| Measure | Compared | Equal | Notes |
|---|---|---|---|
| Volume count | 210 | 210 | |
| Network ports | 212 | 212 | |
| Shelves | 210 | 203 | 7 differ by one shelf: a node-level versus cluster-level listing |
| Drives on cluster shelves | 210 | 172 | the capture lists no drives on the cluster shelf list for internal shelves; the harvest's node-level read has them |
| SVMs | 210 | 204 | the capture is newer: one SVM created after the harvest |
| Licences, sustainability scores, monthly capacity months | 1,307 / 1,307 / 210 | 1,295 / 1,272 / 173 | one-month timing differences between the two reads |
| Aggregates | 189 | 0 | by design: the harvest counts data aggregates only; the capture includes each root aggregate |

No correction to the harvest was needed from these comparisons.

## Findings that change what is reported

1. **Measured object-tier size.** `Aggregate.tieredKB` arrives populated (82 of 212 sampled clusters have a tier). The harvest already read the same figure (`lunVolumeSummary.workload.tieredKiB`, identical values) but nothing used it. 5.6.727 exposes it as `clusterTieredMeasuredTB` and shows it beside the runway. It differs from the figure the harvest worked out as used capacity minus the performance tier (`clusterOutsidePerfTierTB`), by a factor that is not constant: the measured figure is Active IQ's own and is the one to quote.
2. **Active IQ's own upgrade list.** `osRecommendation.customUpgradeVersionStates` lists, per system, every version with a support state (RECOMMENDED for releases on the system's own line, STANDARD for later lines). All 146 systems with a plan target on their own line have a target that Active IQ lists as RECOMMENDED. This confirms the same-line P-release rule. `python tools/dev/aiqtargets.py` repeats the check.
3. **Capacity history on the performance tier.** `monthlyCapacity.physical.usedPerformanceTierKiB` and `configured.usableKB` exist for every month. The harvest reads `physical.usedKiB`, which runs above usable on tiered clusters. Not wired: asking for the extra field in the systems query exceeded Active IQ's field-count limit before (5.6.706).

## New fields found, not read by the harvest yet

Volumes: enabled efficiency features, provisioning style and extended style, auto-size mode, minimum cooling days, volume instance id, language. Aggregates: tiering provider, capacity forecast trend (raw and allocated), plex. Shelves: module type, logical identifier, product identification, drive uuid. SVMs: LIF failover group and auto-revert setting. Ports: administrative speed, port role. Sites: emission factor per kWh, carbon mitigation percentage. Account team: geography team, area and region. Licences (Cloud Volumes ONTAP): provider and model type. Systems: lifecycle reviews and user action history.

Each needs its own harvest pass (the pattern of the drive detail pass) and a test against the live field-count limit before it is relied on. Proposed order: shelf module type (Cabling and Shelves tables), LIF auto-revert (configuration review, only with a documented NetApp rule), volume efficiency features (Workload Analysis), carbon emission factor (Sustainability).
