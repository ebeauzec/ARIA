# Dark site and Active IQ: what matches and what cannot

Rule (owner, 2026-11-13): a figure is shown only where Active IQ reports it or the system itself shows it. A value that is worked out from the system's own data is labelled derived. Nothing is guessed, and a value with no basis stays blank.

## When both are connected (`DA.merge`, `direct_adapter.js`)

- A system Active IQ lists keeps Active IQ's record. A direct read of the same system (same serial, or same customer and cluster) adds only what Active IQ leaves empty. It never replaces a value Active IQ gives.
- Fields taken from the direct read are named in `_directFilled` (field -> read time). `_directMatched` is true.
- Findings the system itself shows (`direct-` rules) are added to the system's risks with `source: 'direct'`, unless Active IQ already raises the same thing (word overlap of the description).
- Systems only the direct read has are added as before.

## Field by field

| Active IQ value | Direct read | How it is matched |
|---|---|---|
| Release, last reboot, ARP, SnapMirror count, AutoSupport state and last sent | Read from the cluster | Same field; fills Active IQ's gap |
| Capacity used and total, monthly capacity history, growth and runway | Read from the cluster; history from successive reads | Same field and the same runway calculation |
| Service processor / BMC firmware and recommended release | Read from the node; recommended from the shipped baselines | Same field; recommended is a reference table, labelled |
| Shelves, shelf module firmware, drive firmware | Read from the cluster | Same fields (recommended drive firmware from the shipped baselines) |
| Platform and shelf end-of-availability / end-of-support dates (shelf finding 508) | Active IQ model dates | Dates Active IQ reported for each model at earlier harvests on the same machine (`data/model_lifecycle.json`, written by `derived_reference.write_model_lifecycle`, served through `/api/eoa-database`); a machine that never harvested has only the platform reference table and no shelf dates. Local runtime data, never shipped |
| AutoSupport message types (finding 509: performance or management log stopped while the regular message arrives) | Active IQ's latest message of each type (`asupByType`) | Active IQ only: a direct read has no AutoSupport history of each type. Not covered on purpose |
| Retired systems (decommissioned, inactive, obsolete) in the Time Machine tab and report | Active IQ systems query with `systemStates`, kept in `data/retired_systems.json` | Active IQ only: a system removed from the direct sources is simply gone. History only, never counted |
| Backups: scheduled, encrypted | Same on every install | `backup_schedule.json` in the data folder, hourly check by the server; encryption is AES-256-GCM with the passphrase from the environment variable `AUTOTAM_BACKUP_PASSPHRASE` for scheduled runs |
| System type, product type, operating mode, storage path, all-flash optimised | Read from the cluster (model name, each node's `storage_configuration`) | Same fields. System type is the product family in NetApp's model name (AFF, ASA, AFX; FAS is a filer); the storage path is the documented value of the node |
| Network ports and their role | Read from the cluster (ports, interfaces) | Same shape. The role (cluster, intercluster, node or cluster management, data) is worked out from the interfaces configured on the port and the port name e0M |
| SVMs, logical interfaces (IP and FC), home node, failover policy, protocols | Read from the cluster | Same shape; the Cluster, admin and node SVMs are listed as Active IQ lists them |
| Licences | Read from the cluster | Same shape; a package that is not licensed is not listed; an evaluation key is marked |
| Aggregate count, FabricPool aggregates, efficiency ratio | Read from the cluster | Same fields |
| Data reduction ratio (top-level and per system), logical and physical used space, deduplication and compaction saved | Read per aggregate from the cluster | Same fields; the physical figure is the logical used space divided by the ratio the cluster gives |
| E-Series array record (system type, state, HA, capacity, NVSRAM, drive firmware) | Read from the array (identity, disk pools, controllers, drive firmware) | Same fields. Allocated, free and total come from the disk pools; drives outside a pool are not read, so no unconfigured figure is given. No recommended NVSRAM or drive firmware, and no controller cache or battery state (not read) |
| StorageGRID grid record (product type, capacity, grid name, node count, primary admin node) | Read from the grid (identity, capacity, nodes) | Same fields. Tenants, buckets, ILM rules, sites and the licence are not read as lists, so those views show nothing rather than a made-up list |
| Drive detail (roles, power-on age, firmware, drives with one path) | Read per drive from the cluster (`/api/storage/disks`: container type, `stats.power_on_hours`, firmware, paths), reduced to the same shape (`driveDetail`) | Same fields. The role is the container type (REST has no separate drive mode), so role names can differ from Active IQ's `mode`. Drives are kept per shelf: Active IQ's `Shelf.isInternal` and ONTAP's `storage/shelves` `internal` separate the controller's own bay from external shelves; a disk's `shelf.uid` is matched to the shelf list. Counts are made once per cluster by shelf serial, and "one path only" counts external drives only |
| Disaster recovery partner | The MetroCluster partner cluster name read from the cluster | Active IQ's `drPartner` equals the HA partner on every system; the DR side is the MetroCluster partner cluster (`mcDrClusterName`), whose hardware is found by that name when the cluster is in scope |
| Cabling, switches, bridges, MetroCluster | Read from the cluster | Same fields; richer than Active IQ for these |
| Shelf module type and identifiers | Read from the cluster (`module_type`, uid, serial) | Same fields |
| LIF failover settings (failover group, auto-revert) | Not read yet | Gap: Active IQ only until wired |
| Performance-tier capacity history (monthly) | Not readable (no history on the system); the local daily snapshots give a trend after a few weeks | Gap: runway from history is Active IQ only; direct uses the daily snapshots |
| Site carbon factor | Not readable | Not available (Active IQ only) |
| Capacity units | Bytes divided by 1,024^4 (labelled TB, binary) | Same unit as Active IQ's KiB fields |
| Risk burn-down (open risks, pace, ordered fixes) | Open risks and the order of the fixes come from the findings the direct read raises; there is no monthly found and resolved history | Order and counts match; the pace and the projected clear date are Active IQ only |
| Release lifecycle (end of limited support, recommended release) | Shipped reference: NetApp's published support dates by release line; newest release on the system's own line | Same fields, labelled reference; Active IQ's value stays when it lists the system. End of full support is not in the shipped table, so it stays empty |
| Hardware end of availability and support | Shipped reference table by model | Same fields, labelled reference table |
| Findings | `direct-` documented-rule findings | Same finding shape; source `direct` |
| Security advisories | Version-range table, installed release against NetApp's published ranges | Same advisory shape; the configuration is not checked. One rule for every system: the same table and the same match run for a system Active IQ lists and for one read directly (not E-Series or Element, whose release lines the table does not cover), and Active IQ's own list for the system is shown with it |
| Contract and support level | Pure1 support contract (Pure only) | ONTAP, E-Series, StorageGRID: not readable |
| Capacity in use (performance tier) | Usable capacity (`usablePerformanceTierKiB`) x reported utilisation, which equals Active IQ's `usedPerformanceTierKiB` on a live capture (5.6.706; the field itself is not requested: it pushed the systems query over Active IQ's field-count limit). `physical.usedKiB` can run far above usable capacity and is kept as "reported", the excess named | Aggregate `block_storage.used` against `block_storage.size`: the local tier on the same basis. Data on the capacity tier (`cloud_storage.used`) is shown outside it. Same fields (`clusterPerfTierUsedTB`, `clusterOutsidePerfTierTB`) |
| Original ship date and age | Active IQ shipment date; the age is counted from it when Active IQ gives none or an impossible one | Not readable: the ONTAP REST API has no ship date, and no age is invented |
| Health score | Not readable | Active IQ computes it. Not reproduced, so the tile is omitted |
| Support cases | Not readable | Not available |
| AutoSupport history, downtime events | Not readable (last sent time only) | Not available; shown as "none listed", never as proof |
| Peer comparison, sustainability, energy forecast | Not readable | Not available |
| Official fix links, success plans | Not readable | Not available (Active IQ only) |

## Marks

A dagger marks a system Active IQ does not list, a double dagger a value filled from a direct read. A document's own footnotes use the superscript digits one and two, so a mark in a document has one meaning.

## Measuring the gap

`python tools/dev/parityaudit.py [out dir]` opens the Action Planner, every planner tab, the main tabs, the 13 deliverables and the 5 decks on the demo estate, counts which system fields the page reads, and compares, per platform family, how many Active IQ systems and how many directly read systems carry a value for each. The table it prints is the progress meter for this document. Each field is in one of three classes:

- **read**: the system itself can answer; the gap is in a collector or in the adapter and is closed by reading it.
- **reference**: worked out by the page from reference tables that ship with AutoTAM (recommended releases, end-of-support dates, hardware limits) once the system's own values are known.
- **aiq-only**: NetApp holds the value (contracts, contacts, cases, scores, peers, outage events, AutoSupport as received); nothing on the system reproduces it, so it stays blank and is labelled.

## Not closed on purpose

| Workload analysis (TAM planner tab) | Volume list per ONTAP system: workload tags, used and inactive capacity, tiering policy, snapshots, ARP, IOPS, QoS, inodes, cloud recommendations (`lunVolumeSummary.workload`, 5.6.710) | Not covered: workload tags and cloud recommendations are Active IQ analytics. Capacity, tiering policy, snapshots, ARP, state, inodes and QoS can be read from the cluster; a name-based workload guess would be labelled ARIA-side and is not built |
| Management software (Unified Manager, Console agent, Cloud Insights unit; Action Planner > Management Software, 5.6.711) | Registrations each cluster reports to Active IQ: product, version, address, last check-in, VMware flag, Console connection (`clusterMgmt`) | Not covered: it is what Active IQ knows about registrations, not something the cluster exposes. A directly read cluster does not list the managers that registered it |
A value Active IQ computes from data the system does not expose (health score, peer comparison, case history, outage events) is not reproduced. A made-up equivalent would break the rule.

## Unproven on real hardware

Field names for E-Series controller addresses, StorageGRID license and name fields, HA interconnect state and the node-to-switch port map. See `docs/DIRECT_COLLECTION.md`.
