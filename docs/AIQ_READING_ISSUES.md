# Reading Active IQ fields: issues found and their status

Found while building an architecture view of one large estate (December 2026). Numbers are generic; no customer data is kept here.

| # | Field and issue | Effect | Status |
|---|---|---|---|
| 1 | StorageGRID `gridSites.monthlyCapacity`: the used figure is in `configured.usedKiB`; `usedDataKiB` is empty in monthly records | Every site and month read 0; the 13-month history was never used | Fixed (`server.py`, `_build_platform_extras`) |
| 2 | StorageGRID used capacity: `usedMetadataKiB` is a part of `usedDataKiB`. Verified identity: usable + usedData + reservedMetadata = actual | Used and percentage about 0.2% too high; the capacity bar exceeded the total | Fixed (`server.py` grid capacity block, `app.js` capacity card) |
| 3 | Active IQ's monthly `usedKiB` = usedData + reservedMetadata (the reserve is large: about 136 TB per site on a 25 PB grid) | A series built from it does not match the current figure | Fixed: the reserve is taken off |
| 4 | Months after the last AutoSupport are Active IQ projections inside the same list | A chart or growth rate over all months includes forecast values | StorageGRID: months flagged `projected`. ONTAP `clusterMonthlyCapacity`: the architecture document cuts it at `clusterCapacityReportedOn` (`tools/architecture_insight.py`); other readers: open |
| 5 | ONTAP `clusterMonthlyCapacity` repeats and runs to mid-2027 (usedTB 0 after the last report; `utilPct` is Active IQ's projection) | Growth read from the end of the list is wrong | Fixed in the architecture document (cut at the last report); other readers open |
| 6 | `clusterQoQUtilPct` / `YoYUtilPct`: a null becomes 0 (`or 0`) | "0% growth" shown where Active IQ gave nothing | Open |
| 7 | No growth rate or runway for StorageGRID although 13 months exist | No capacity planning for the largest system | Computed in `tools/architecture_model.py` (median of pairwise slopes, months to 85% and 100%) |
| 8 | Node `capacity` is per node; `cluster.capacity` is empty | Reading one node as the cluster understates a multi-node cluster | ARIA sums nodes; keep it that way |
| 9 | Raw `luns` holds only the first page (200); `lun_latest` has the full list | A script on the raw field sees too few LUNs | Use `lun_latest` |
| 10 | LUN capacity fields named KiB hold bytes | Wrong size by 1024 | ARIA converts; document only |
| 11 | Volume records name the SVM in `vserver` (not `svmName`) | An analysis finds no SVM | Documented |
| 12 | `siteName` is often the installing partner; a grid admin node can carry a different city than the grid topology | Sites cannot be read from the site name | Model uses `site.city`, then the cluster-name prefix |
| 13 | Active IQ gives only a count of SnapMirror relationships: no destination, peer or initiator group | DR links and host mapping cannot be harvested | Inferred from destination volumes (type DP) and names; no harvest can add it |
| 14 | Snapshot `cfg` capacity exists only from 2026-11-20 | History from snapshots is shorter than the table | Use the monthly record for the long view |
| 15 | StorageGRID topology lists more nodes than `installedNodeCount` | Unexplained gap | Open |

Effect on stored history: the StorageGRID used figure in daily snapshots steps down once (the metadata is no longer counted twice, about 0.2%); read a drop of that size on the first day after this release as a basis change, not a deletion.

| 16 | ONTAP `cluster*` fields (`clusterUsableCapacityTB`, `clusterMonthlyCapacity`, `clusterPhysicalUsedTB`, ...) are per node, not per cluster; nodes of one cluster can report on different dates | Reading one node as the cluster; a node last reported a year ago hides half the capacity | The architecture document sums nodes, trends only nodes that reported in the latest month and flags the rest |
| 17 | `clusterMonthlyCapacity.utilPct` is used divided by `rawTB`, not by usable capacity | A trend in utilisation points is not the same basis as used/usable | The document states the basis; `perfTierHistory` units look inconsistent (not used) |
| 18 | Efficiency fields: `efficiencyRatio` can be extreme (150:1 and more, snapshot and clone effects); `dataReductionRatio` is stable | A ratio on a slide that no one believes | The document uses `dataReductionRatio`, weighted by physical used |
| 19 | LIF `serviceConfiguration.dataProtocols` and SVM `subType` (`dp-destination`, `sync-source`, `sync-destination`) are reported per interface and per SVM | Protocols and SVM-DR / MetroCluster mirroring can be read without guessing | Used for the workload fallback and the protocols line |
| 20 | `vcenters` is empty on every latest ONTAP system record held here (2,356 checked, 2026-12-17) | VMware datastores cannot be tied to a vCenter | The architecture document places VMware workloads by name and protocol and says so in its limits |
| 21 | StorageGRID appliance controllers (E-Series records) carry no end-of-support date | The grid's hardware support cannot be read from Active IQ | The document says so in What to watch instead of showing nothing |
