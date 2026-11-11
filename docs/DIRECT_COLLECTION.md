# Direct collection

AutoTAM can read storage systems directly through their own management APIs, beside what Active IQ reports. It is **off until a system is added**, read-only, and
changes nothing that AutoTAM already does. It works where there is no Active IQ and no internet.

| Type | Interface | Port | What is read |
|---|---|---|---|
| Pure Storage FlashArray / FlashBlade | REST 2.x (Purity//FA, Purity//FB) | 443 | array, space and data reduction, performance, controllers or blades, hardware, drives, alerts, volumes or file systems and buckets, hosts, pods, protection groups, replication, certificates, administrators, directory service, DNS |
| Pure1 (Pure Storage cloud) | REST 1.x, OAuth 2.0 token exchange | 443 (api.pure1.purestorage.com) | every array the account manages: model, version, open alerts, capacity from the metrics history. One source is the account; each array is a system in the reports |
| NetApp ONTAP | REST API | 443 | cluster, nodes and HA, aggregates and volumes (space, state, encryption, anti-ransomware), SVMs, CIFS and NFS security settings, audit, igroups, certificates, key managers, multi-admin verification, accounts, SnapMirror (destination, lag, health), cluster peers, mediator, AutoSupport, current EMS events, LIFs and ports, cluster metrics, RAID options |
| NetApp E-Series | SANtricity Web Services (embedded in the controllers) | 8443 | system, controllers, drives, storage pools, volumes, hosts, Recovery Guru failures |
| NetApp StorageGRID | Grid Management API (Admin Node) | 443 | node health, active alerts, capacity from the grid's own metrics, license, certificate, NTP, DNS, SNMP, audit, tenants |

It supplements Active IQ. Active IQ stays the source for history, advisories, contracts and the fleet-wide view. Direct collection fills what Active IQ does not
report (see the list in the private handoff notes / the changelog: per-SVM protocol and security settings, encryption state, SnapMirror detail, volume-level space,
E-Series and StorageGRID capacity and health, performance) and lets a finding be confirmed on the system itself.

## Setting it up

Settings → **Direct collection** (administrators only).

1. **Credentials.** One credential can be shared by many systems (a read-only account per customer or site), or each system can have its own. A Pure Storage
   credential is an API token; the NetApp types use a user name and password. Secrets are kept on the AutoTAM server (`direct_credentials.json`, git-ignored,
   owner-only where the system allows it), never in the browser, never in the database, never in a CSV, and they are not shown again after saving.
2. **Systems.** Add them one by one, or import a CSV with the columns `label, vendor, host, port, customer, site, credential, tls, pin, ca_file, enabled, tags, notes`
   (`vendor` is `pure`, `ontap`, `santricity` or `storagegrid`; only `host` and `vendor` are required). A bad row is reported and skipped, the rest are applied.
   Export gives the same CSV, so the list can be kept in a spreadsheet.
3. **Certificate.** Arrays often have a self-signed certificate. Choose **Verify** (the system trust store, or a CA file on the server), **Pin** (accept only the
   certificate with this SHA-256 fingerprint; leave it empty and press *Test* to learn it on the first connection) or **Do not check** (marked in the table).
4. **Test, then Collect now.** The table says, per system, when it was last read and the result, and why when it was not: name does not resolve, connection refused,
   no answer in time, certificate not trusted, login refused, not allowed, API too old, not supported here (an older release without that endpoint).
   A system read with some endpoints missing is shown as *Read, some data missing*, with the list in its details.
5. **Schedule.** *Schedule and limits* turns on automatic collection (default off), sets the interval, how many systems are read at once and how many per site.

### Read-only accounts

- **ONTAP.** Create a REST role with read-only access and a login that uses it, for example (check the options for your release in NetApp's command
  reference: [security login rest-role create](https://docs.netapp.com/us-en/ontap-cli/security-login-rest-role-create.html),
  [security login create](https://docs.netapp.com/us-en/ontap-cli/security-login-create.html)):
  `security login rest-role create -vserver <cluster> -role aria_readonly -api /api -access readonly`, then
  `security login create -vserver <cluster> -user-or-group-name aria_ro -application http -authentication-method password -role aria_readonly`.
  RAID options are read through the CLI passthrough (`/api/private/cli`), which needs its own readonly entry in the role; without it that one item is reported as
  "not available" and everything else is still collected.
- **Pure Storage.** An API token of a user that has only the read-only role.
- **StorageGRID.** A local user in a group with view permissions only (single sign-on cannot be used from a script).
- **E-Series.** A monitor account.

## What is assumed, and how the first run on a real system corrects it

The field names follow each vendor's published documentation as far as it could be read, and the collectors read every field defensively. A field that is missing,
or an endpoint that a release does not have, is recorded and left empty; it never fails the whole system. The first run on a real system therefore shows what to correct:
open the system in the table to see *Not available from this system*, and `tools/direct_pure.py diagnose()` returns the same report (names only, no values).
The collectors are tested against simulated systems (`tools/dev/direct_sim.py`), so the behaviour (pagination, retries, session renewal, rate limits, partial answers,
timeouts, wrong credentials) is tested; the exact field names are not tested against real hardware until the first real run.

Pure1 needs the `cryptography` package (it signs the JWT with RS256; the Docker image and the desktop build include it) and an API application in Pure1 (Administration, API Registration): its application id, an unencrypted RSA private key in PEM form and optionally its key id are the credential. Pure1 is read from where AutoTAM runs, so it needs internet access; on-prem arrays do not. The Pure1 metric names are from Pure's reference and unverified on a real account: a metric that is not offered is left out and listed under *Not available*. Daily history (runway) is kept per source, so Pure1 arrays have none until per-array history is added.

Not covered: OAuth for on-prem Pure Storage, StorageGRID single sign-on, the SANtricity Web Services *Proxy* (many arrays behind one address).

## Pure reference library

`tools/pure_library.py` is the Pure counterpart of the NetApp Reference Library, kept in `<data dir>/pure_library/` (advisories.json, releases.json, state.json).

- **Vulnerabilities** come from the public National Vulnerability Database: every CVE whose CPE vendor is purestorage (about two dozen today). The affected Purity versions are read from the CVE's own text and CPE ranges; a CVE with no readable range is held but never reported as a finding. Update from Settings > Direct collection > Pure reference library, or `pure_library.sweep(data_dir)`.
- **Releases and lifecycle** (release dates, Long Life Release or feature release, end of life) are on Pure's release centre, end-of-life schedule and security bulletins, which need a Pure sign-in and are not read by AutoTAM. Someone with access exports the table and imports it (JSON or CSV with `product` FA or FB, `version`, `date`, `type`, `end_of_life`, `source_url`, `note`). It is stored as given with the import date and file name; nothing about releases is invented.
- **Use.** At every collection of a Pure array (or a Pure1 account) the Purity release is checked against both: a CVE that covers the release, a line past or within six months of its end of life, and a newer release in the same line become findings (ids `pure-advisory-<CVE>`, `pure-release-eol`, `pure-release-eol-soon`, `pure-release-behind`) in the system's details and in the reports. A CVE finding is a pointer to check against Pure's own bulletin, not a verdict.
- Not yet built (needs Pure's gated material): best-practice tables, procedures (playbooks) and firmware baselines for Pure. Playbooks must come from Pure's public documentation only, like the NetApp ones, so they wait for a source that can be read without a sign-in.

## The further facts, and where they appear

Besides the core read (inventory, capacity, health, alerts, software), each collector reads a set of optional endpoints (`tools/direct_extra.py`). A refused or missing endpoint
is recorded in `extra_missing` and never makes the read partial. Nothing below appears for a system that did not give it, and with no direct data every document and screen is as it was.

| Product | Read | Appears in |
|---|---|---|
| Pure FlashArray / FlashBlade | Phone home and Remote Assist; syslog, mail relay, alert recipients, SNMP managers; admin password and lockout settings; key management; snapshot and replication policies; replica links with lag; the array's own space history (90 days) | Handover Brief (support and notification set-up), Security Brief (remote support, administrator settings), Risk and Remediation Brief (findings), protection chapters (replica links and lag, policies), capacity runway (from the first reading) |
| Pure1 | Support contract plan and end date; 90-day daily capacity history per array | Handover Brief (support contract), findings for lapsed or expiring contracts, runway and trend |
| ONTAP | Software upgrade history; export policies (rules open to every client); shelves and modules; cluster and storage switches; SSH algorithms; AutoSupport delivery state | Handover Brief (upgrade history, shelves, switches, AutoSupport delivery), Security Brief (open NFS exports, SSH), findings |
| E-Series (SANtricity) | Controller firmware, boot and NVSRAM; drive firmware by product | Handover Brief (controller and drive firmware) |
| StorageGRID | ILM policies and rules; administrator identity source | Handover Brief (ILM), Security Brief (identity source) |

### Pure Storage analysis (`tools/direct_pure_analysis.py`)

Beyond the core read, each FlashArray is analysed from its own answers (field names follow Pure's public REST 2.x model definitions, the published py-pure-client SDK; none of it has been checked on real hardware yet, so the first real run shows what to correct). The result is `payload["analysis"]`; a block exists only when the array gave the facts, and the optional reads (`protection-group-snapshots`, `protection-groups/volumes`, `policies/members`, `volumes/performance`, `subscriptions`, `policies/tls`, `policies/password`, `api-clients`, `maintenance-windows`, `offloads`) are recorded in `extra_missing`, never as an error. A read that failed is "not read", never "empty": nothing is claimed from it.

| Check | What it rests on | Finding |
|---|---|---|
| Host paths | each host's `port_connectivity` (Redundant, Uneven, Single Controller, Unused Port, None), which the array works out itself; an idle host and a protocol endpoint are not flagged | `host-path-not-redundant` (critical when the array calls the host critical) |
| Redundancy rebuild | array `parity` below 1.0 | `parity-below-full` |
| SafeMode | a protection group with `retention_lock` ratcheted, or the array's manual-eradication state | `safemode-not-enabled` |
| Snapshot freshness | the newest snapshot of a group against its own enabled schedule (older than twice the interval) | `snapshot-overdue`, `snapshot-never` (only when the snapshot list is complete) |
| Volumes in no group or snapshot policy | group and policy members; not worked out when a group protects hosts or host groups | `volumes-unprotected` |
| Space held | volumes connected to no host, destroyed volumes waiting for eradication, larger volumes that reduce least, installed against entitled capacity | `volumes-not-connected`, `destroyed-volumes-space` |
| Settings | time servers, time zone, idle timeout, encryption at rest, eradication delay, minimum TLS version, password policy, API clients | `ntp-none`, `encryption-at-rest-off`, `tls-minimum-old` |
| Network | interface state, speed and MTU; a mix of MTU sizes on one service | `interface-disabled`, `mtu-mismatch` |
| Performance | per-volume busiest and slowest at the last reading; cache hit, queue depth, SAN and queue latency of the array | none (shown as tables) |
| Other | Evergreen subscription, maintenance windows, offload targets | `maintenance-window-open`, `offload-not-connected` |
| FlashBlade | NFS rules that let every client write; file-system snapshots (file systems with none, newest snapshot age); user and group quotas at 90% or more; object access keys older than a year; buckets without versioning | `nfs-open-to-all`, `fs-no-snapshot`, `quota-near-limit`, `access-key-old` |

They appear in the Capacity report (space, busiest and slowest volumes, performance detail), the Data Protection report (SafeMode, groups in detail, volumes in no group, protection findings), the Security Brief (array settings, management access, subscription), the Handover Brief and the Risk brief (host connectivity, network), and as blocks per array in the Systems Direct tab. No Pure procedures (playbooks) exist: Pure's procedures are not public, and AutoTAM writes procedures from public documentation only.

### NetApp ONTAP analysis (`tools/direct_ontap_analysis.py`)

Same pattern as Pure: `payload["analysis"]` (marked `family: "ontap"`) from the answers the collector already holds plus two optional reads (`/api/network/fc/ports`, `/api/storage/qos/policies`, in `direct_extra.ONTAP`); a failed read is "not read" and nothing is claimed from it. Field names follow NetApp's published REST API and have not been checked on real hardware.

| Check | What it rests on | Finding |
|---|---|---|
| Licences | expiry date of each installed licence, `noncompliant` state | `license-expired`, `license-expiring` (60 days), `license-noncompliant` |
| Spare drives | drives per node and type by container (aggregate, spare, shared, broken, unassigned); partitioned (shared) drives are not judged | `spares-none` |
| Drive firmware | drives grouped by model and firmware, models with more than one version | none (table) |
| Volumes | inode use (`files`), snapshot data against the snapshot reserve, volumes with neither compression nor dedupe, tiering policy, SnapLock type, QoS policy | `inodes-80`, `snapshots-over-reserve`, `efficiency-off` |
| Ports | a mix of MTU sizes in one broadcast domain | `mtu-mismatch` |
| Fibre Channel | ports enabled and not online | `fc-port-down` |
| HA | a giveback in state failed | `giveback-failed` |
| QoS and events | policies with limits and object counts; recent error events grouped by message | none (tables) |

They appear in the Handover Brief (licences, spares, drive firmware, Fibre Channel, QoS, events), the Capacity report (volume analysis, inodes, snapshots), the Security Brief (licences), the Risk brief and the Data Protection report (findings), and as blocks per cluster in the Systems Direct tab.

In the program: the Systems Direct tab (hidden until a source or result exists) shows the estate with a capacity trend and, per system, blocks for these facts, and a comparison with Active IQ
per cluster (both agree, releases differ, Active IQ only, direct only). The appendices in the Word reports are added only when a customer has direct data.
Demo mode carries a simulated estate (`reference/demo/direct_demo.json`, built by `tools/dev/build_demo_direct.py`).

## Address only: the system names itself

Add a system with the type "Detect automatically" and enter only its address (an IP or a host name), the port if it is not the usual one, and the sign-in. Nothing else is needed.

* **Type.** `tools/direct_identify.py` probes the address with read-only requests: Pure (`/api/api_version`, no sign-in), ONTAP (`/api/cluster`), StorageGRID (the public API version list, else the sign-in) and E-Series (SANtricity Web Services on 8443, then 443). The first that answers fixes the type and port; a wrong password on an address that is recognisably ONTAP or E-Series is reported as a sign-in error, not as an unknown system.
* **Names.** After every successful read the system's own name replaces a label the owner did not type: the ONTAP cluster name, the E-Series array name, the Pure array name, the StorageGRID grid name (from the topology call, else the license call; if neither answers, the typed label or address is used). A label the owner typed is never replaced. Customer and site stay as typed.
* **Same system, other address.** Every system has an identity key (ONTAP cluster UUID, E-Series chassis serial or WWN, StorageGRID license serial or grid name, Pure array id). Two sources with the same key (cluster address and a node address, a name and an IP, either controller of an array) are one system: the Status page marks the second "Same system as ...", and the fleet, the history and every report count it once.
* **Failover.** Management addresses a system reports (ONTAP cluster management interfaces, E-Series controller addresses) are remembered; when the typed address does not answer (DNS, refused, timeout, network) the others are tried and the system is marked `answered_by`.
* **SVM addresses.** An address that belongs to one SVM answers for that SVM only; it is reported as "SVM address, use the cluster address" rather than as a failure of the account.

## Dark site mode and direct-only mode

**Dark site mode** (Settings > Direct collection, top card; `tools/dark_site.py`, setting kept in `dark_site.json` in the data folder). While on, no connection leaves the local network: the guard sits on the socket, so the Active IQ harvest, token refresh, the reference updater, Pure1 and the vulnerability feed are all refused, whatever asked. Loopback, private and link-local addresses stay open; a system on a public address must be listed in the card. DNS look-ups are not blocked (only connections are).

**Direct-only mode** (`direct_adapter.js`). When Active IQ has no system of its own (never connected, or dark site mode), each system read directly becomes the same kind of record Active IQ systems are (one per ONTAP node, one per E-Series array, StorageGRID grid or Pure Storage array), so the Overview, every tab, the documents and the decks run on direct data. The records are marked `_direct` and `_source: 'direct'` (the Active IQ code then makes up no placeholder values), carry the findings as risks, are never saved with the Active IQ cache and are rebuilt whenever the direct reads change. With Active IQ systems present (dark site mode off), only direct systems that Active IQ does not list (by serial number, or customer and cluster name) are added beside them; Active IQ's own records are never replaced. Not available from a direct read, and left empty ("N/A") rather than estimated: support contract of a NetApp system, peer comparison and Active IQ's own risk catalogue and scores. The advisories and end-of-life checks come from the shipped libraries. Not yet done: a mixed estate (Active IQ for some customers and direct reads for others).

## Scale

Dozens to hundreds of systems: collection is parallel but bounded (`systems at once`, `per site`), every system has its own time budget, a dead or slow system never holds
up the others, a result is saved per system whatever happened, and a daily summary of each system is kept so trends exist without any other history.

## Safety

Every data call is a GET; the only POSTs are the sign-ins (StorageGRID authorize, Pure login, Pure1 token exchange). The web API is for administrators only; viewers are refused. No route returns a secret.
The collection code is in separate modules that nothing else loads until a system is added; with no system configured the rest of AutoTAM is exactly as it was.

## Files

`tools/pure_client.py` (request loop, errors, TLS modes), `tools/direct_rest.py` (basic and bearer clients), `tools/direct_pure.py`, `tools/direct_ontap.py`,
`tools/direct_santricity.py`, `tools/direct_storagegrid.py` (collectors), `tools/direct_collect.py` (parallel runner), `tools/direct_store.py` (sources, credentials, results),
`tools/direct_api.py` (the API and the schedule), `direct.js` (the Settings pane), `tests/test_direct_collection.py`, `tools/dev/direct_sim.py` (simulated systems),
`tools/dev/baseline.py` (regression baseline of every deliverable).

## What stands in for Active IQ in direct-only and dark site mode

`direct_adapter.js` builds one system record per ONTAP node (one per array or grid for the others) from the direct reads. Anything a direct read cannot give stays empty and shows N/A; nothing is estimated.

| Screen / document content | Active IQ gives | Direct-only mode builds it from | Limit |
|---|---|---|---|
| System list, names, models, serials | Systems inventory | Identity and node list read from the system | Same fields; no Active IQ customer or site hierarchy, so customer and site come from the source settings |
| Software release | System version record | OS version read from the system | Same |
| Capacity, used, trend | Capacity history | Aggregate, array or grid capacity read from the system; trend from the stored direct read history (`history`) | Trend starts at the first read, not months back |
| Risks and findings | Active IQ risk catalogue | Findings the collector derives from the read (settings, health, thresholds) | Smaller catalogue than Active IQ |
| Vulnerabilities (CVE) | Active IQ advisory match | The shipped advisory and CVE data (`seed_pack.zip`) matched to the release read from the system | Only as current as the last reference pack |
| End of life, upgrade targets | Release and lifecycle records | The shipped release, lifecycle and firmware tables matched to the release read | Same |
| Corrective steps, KB, playbooks | Fix link on each risk | Shipped playbooks, knowledge base and library, matched by finding and release | No Active IQ fix link |
| Hardware end of availability and support | Hardware model record | The shipped end-of-availability table (`eoa_database.json`) matched on the model | Table dates, not per serial number; the finding says so |
| Service processor firmware | System firmware record | Read from the node (version, state, images, last update) and compared with the shipped per-model table | Table is as current as the last reference pack |
| Shelf and drive firmware | Shelf summary and drive records | Shelf module type and firmware, and drive model and firmware, read from the cluster; drives compared with the shipped baselines | No shelf module baseline (Active IQ's own figure is the only trusted one), so shelf firmware shows installed, not recommended |
| BIOS (motherboard) firmware | Motherboard firmware record | Not readable from ONTAP. Taken to be the system firmware bundled in the installed ONTAP image, which is flashed during an ONTAP upgrade (owner's assumption, 2026-11-09): current when the release is the newest on its line, behind otherwise | A BIOS that was not flashed during the upgrade is not detected |
| Support contract, renewals | Contract records | Not available | N/A |
| Support cases, field actions, AutoSupport history | Case and AutoSupport records | Not available | N/A |
| Health score, peer comparison, fleet risk history | Active IQ score and benchmarks | Not available | N/A |
| Success Plans | Success Plan service | Not available | Greyed out |

## API reference audit (2026-11-09)

`python tools/dev/apiaudit_ontap.py` reads NetApp's public ONTAP REST reference page for every endpoint the ONTAP collectors request (42) and checks each requested field. Result: all
endpoints and fields exist except what was corrected in 5.6.573: SNMP communities are read from `/api/support/snmp/users` (a community is a user with the `community` method; there is no
`communities` endpoint), the cluster security object has `tls.protocol_versions` but no FIPS field, and the SP image `is_current` flag only says which partition booted, so it is not a finding.
Service processor status values come from `system service-processor show`; the REST reference does not list them. The `/api/private/cli/...` path is not in the public reference (it passes a CLI command through).
E-Series: every path under `/devmgr/v2/storage-systems/{id}` was confirmed in the SANtricity Python client generated from the Web Services API, and the drive, volume, pool and controller fields against its models; the
failure text field the collector read does not exist (failures carry type, object reference and extra data), and NVSRAM belongs to the array record. StorageGRID: every Grid Management API section the collector uses is in
NetApp's public section list (the in-product Swagger is the only field-level reference, so field names there are not independently verified).

## API reference audit, Pure, E-Series, StorageGRID (2026-11-10)

* **Pure** (`data/dev/apiaudit_pure.py`): every FlashArray and FlashBlade path read (the base list, the extra list and Pure1: arrays, alerts, metrics, metrics/history, arrays/support-contracts, the OAuth token exchange) exists as a GET in Pure's published Python client (py-pure-client 1.98, REST 2.x and Pure1 1.x), and every field name read exists in its models. No change needed.
* **E-Series** (`data/dev/apiaudit_eseries.py`, against NetApp's generated SANtricity client, `pip download netapp.santricity`): all 8 paths and every field name exist, including `netInterfaces` and the nested `ipv4Address` (EthernetInterface) used for controller addresses. One fix: the Recovery Guru failure record has `failureType`, `objectType`, `objectRef`, `objectData`, `extraData` and no text field, so `failureText` is no longer read.
* **StorageGRID** (public section list at docs.netapp.com/us-en/storagegrid-118/admin/grid-management-api-operations.html, plus the paths in NetApp's own Ansible collection): sections accounts, alerts, audit, dns-servers, license, metrics, node-health, ntp-servers, server-certificate, snmp, storage-watermarks, config, identity-source and ilm confirmed; `grid/health/topology` and `grid/metric-query` confirmed by the collection. The collection names the Grid Manager certificate `grid/management-certificate`, and that call returns the certificate (PEM) rather than a date, so the expiry is now read from the PEM (fallback: `grid/server-certificate`). The public pages do not list response field names for StorageGRID; license serial and grid name are read best-effort and the identity key falls back to the set of node names.
* Still unproven: all of the above against a live system. The audit proves that names exist in NetApp's and Pure's own published definitions, not how a given release answers.

