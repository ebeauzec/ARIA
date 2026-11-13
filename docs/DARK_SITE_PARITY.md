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
| Cabling, switches, bridges, MetroCluster | Read from the cluster | Same fields; richer than Active IQ for these |
| Hardware end of availability and support | Shipped reference table by model | Same fields, labelled reference table |
| Findings | `direct-` documented-rule findings | Same finding shape; source `direct` |
| Security advisories | Version-range table, installed release against NetApp's published ranges | Same advisory shape; the configuration is not checked |
| Contract and support level | Pure1 support contract (Pure only) | ONTAP, E-Series, StorageGRID: not readable |
| Health score | Not readable | Active IQ computes it. Not reproduced, so the tile is omitted |
| Support cases | Not readable | Not available |
| AutoSupport history, downtime events | Not readable (last sent time only) | Not available; shown as "none listed", never as proof |
| Peer comparison, sustainability, energy forecast | Not readable | Not available |
| Official fix links, success plans | Not readable | Not available (Active IQ only) |

## Not closed on purpose

A value Active IQ computes from data the system does not expose (health score, peer comparison, case history, outage events) is not reproduced. A made-up equivalent would break the rule.

## Unproven on real hardware

Field names for E-Series controller addresses, StorageGRID license and name fields, HA interconnect state and the node-to-switch port map. See `docs/DIRECT_COLLECTION.md`.
