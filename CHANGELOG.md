# Changelog

## 5.6.1046 (2027-01-02)

### Added
- Library review queue cleared: new procedure coverage, firmware-baseline and review-note updates from the weekly sweep

## 5.6.1045 (2027-01-02)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1044 (2027-01-01)

### Fixed
- Fixed a harvest concurrency bug that could silently drop watchlist membership on large, watchlist-heavy accounts

## 5.6.1043 (2027-01-01)

### Fixed
- Quarantined stale historical sections in CONTEXT.md and added README's missing Service History row
- Fixed remaining internal codename leaks into customer-facing text
- Fixed a cross-product wording bug where a StorageGRID/E-Series advisory explanation and a security bulletin named ONTAP specifically

## 5.6.1042 (2026-12-31)

### Added
- Parallelized Active IQ harvest fetch phases for faster syncs on large accounts

## 5.6.1041 (2026-12-31)

### Fixed
- A dev-server process the audit tooling could not confirm stopped is now reported at session start instead of silently losing track of it (it is never killed automatically).
- Parallel audit workers each use their own copy of the harvest cache, removing a shared-lock contention source that could time out a worker under heavy load.
- The release gate's three cross-checks (consistency, cross-product text, architecture document) now run together instead of one after another.
- Added a consistency check: a finding's category and its own system's platform classification must agree, with the one known exception (a StorageGRID appliance's storage controller).

## 5.6.1040 (2026-12-31)

### Fixed
- Procedure verification coverage improved against cited pages
- Verification tool accuracy fix

## 5.6.1039 (2026-12-31)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1038 (2026-12-30)

### Fixed
- The architecture consistency check's appliance count now matches the document model's definition for StorageGRID appliance controllers folded into their grid.

## 5.6.1037 (2026-12-30)

### Fixed
- Fact check now reads support case text too, so a real value quoted only there is no longer flagged.
- Tracker auto-sync tests made reliable under heavy parallel load.
- A merge gap that could drop a StorageGRID appliance's parent grid tag when two linked accounts disagreed on one field is fixed.
- Architecture notes refreshed.

## 5.6.1036 (2026-12-30)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1035 (2026-12-29)

### Fixed
- Library copy refreshed; content checks.

## 5.6.1034 (2026-12-29)

### Fixed
- Housekeeping: working files are kept in the data folder.

## 5.6.1033 (2026-12-29)

### Fixed
- Library copy refreshed; new content checks.

## 5.6.1032 (2026-12-29)

### Added
- Upgrade plans for MetroCluster systems carry two further release-specific checks.
- A security procedure gained a follow-up check.
- Library copy refreshed.
- Content checks on platform reference data.

## 5.6.1031 (2026-12-27)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1030 (2026-12-26)

### Fixed
- Fixed several native-finding content checks reading the wrong field names (findings text, grouping, and a cluster/grid finding rollup).

## 5.6.1029 (2026-12-26)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1028 (2026-12-23)

### Fixed
- README.md's Action Planner section tables no longer show stale decorative icons next to tab names that the app itself dropped a while ago; the real tri-state check/cross marks used elsewhere in the same document (feature matrix) are unaffected

## 5.6.1027 (2026-12-22)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1026 (2026-12-21)

### Fixed
- A cluster on an out-of-support release line whose hardware stops it below the recommended release is now planned on the newest line its hardware supports
- Plan check counts hardware-held systems separately

## 5.6.1025 (2026-12-21)

### Added
- Content checks
- Three new procedures written from NetApp documentation
- Nightly check step given more time

## 5.6.1024 (2026-12-21)

### Added
- Library copy refreshed
- Link check
- New procedure for a cluster without an ONTAP Mediator, written from NetApp documentation

## 5.6.1023 (2026-12-21)

### Added
- Reference updater: daily content update (procedures, reference data and library checks).

## 5.6.1022 (2026-12-20)

### Fixed
- A "Hardware limit" card's switch evidence now shows the device's real serial number (the field name used to read it from harvested data was wrong, so it was silently dropped); a switch with no serial on file no longer shows a placeholder as if it were one
- The architecture document now counts a StorageGRID appliance's storage controller correctly even on a day its cached platform classification is pinned to "StorageGRID" for cross-account consistency; it used to be miscounted as not being an appliance in that case

## 5.6.1021 (2026-12-20)

### Fixed
- A "Hardware limit" card naming a cluster switch model (e.g. Cisco Nexus 5596) now names the actual switch device and whether Active IQ's switch health monitor confirms it, so the claim can be checked against the Cabling & Shelves switch roster

## 5.6.1020 (2026-12-20)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1019 (2026-12-19)

### Fixed
- Recommended/target release columns (E-Series and ONTAP cluster tables in the Management Summary, E-Series Assessment Report and other deliverables) no longer show "current" for a system whose running release was never reported; they now say "not reported" instead

## 5.6.1018 (2026-12-19)

### Fixed
- Risk & Remediation Brief and other Action Planner documents: the SVM/LIF health table and the E-Series array status table now list only the systems or arrays with a real issue, with a note on how many healthy ones were left out, to keep the documents shorter

## 5.6.1017 (2026-12-18)

### Fixed
- Fixed a customer whose two linked accounts disagreed about one appliance's platform, which made the fleet document and the live view count it differently

## 5.6.1016 (2026-12-18)

### Fixed
- The server's own console log no longer gets wiped on every restart, so a crash's last lines are still there to read afterward
- The launcher now restarts the server automatically after a crash instead of leaving the window sitting stopped

## 5.6.1015 (2026-12-18)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1014 (2026-12-17)

### Fixed
- Pinned app.js/decks.js to LF line endings so a plain file revert cannot silently corrupt them
- Sensitive-data guard now allows a generic placeholder node name to be exempted the same way a fictional serial number already is
- A StorageGRID node reported under an unusual platform label is now correctly shown as part of its grid instead of as its own cluster

## 5.6.1013 (2026-12-17)

### Added
- Architecture diagram shows every running workload for a site, not a capped top few
- SnapMirror arrows in the diagram take the colour of the workload they leave, so distinct sources are easy to tell apart

## 5.6.1012 (2026-12-17)

### Fixed
- Architecture diagram: readable flow labels (no overlapping text or lines crossing letters), same-site flows routed beside their own column
- Reference updater: KB article stub addresses fixed, five hardware KB items reviewed and closed, two playbooks corrected against their source pages
- Architecture document: a vCenter and StorageGRID hardware-support limitation is stated when it applies

## 5.6.1011 (2026-12-17)

### Fixed
- Architecture diagram: readable flow labels (no overlapping text or lines crossing letters), same-site flows routed beside their own column
- Reference updater: KB article stub addresses fixed, five hardware KB items reviewed and closed, two playbooks corrected against their source pages
- Architecture document: a vCenter and StorageGRID hardware-support limitation is stated when it applies

## 5.6.1010 (2026-12-17)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1009 (2026-12-16)

### Added
- Architecture document: workloads by site with the storage under them, production and test as a stage, workload read from SVM protocols where no name says, cloud and empty systems named for what they are
- Architecture document: flows between workloads drawn as arrows, and a short What to watch table (support dates, capacity runway, reporting gaps, availability)
- Architecture diagram labels are measured and fitted so none runs outside its box
- Release check compares support dates, findings coverage and capacity with the app

## 5.6.1008 (2026-12-16)

### Added
- Architecture document is MetroCluster aware: the DR cluster and configuration type Active IQ reports are used for the pairs, with inferred pairs marked
- Architecture document gives a clear message for a customer with no active systems
- Release check compares MetroCluster clusters with the app

## 5.6.1007 (2026-12-16)

### Fixed
- Systems collected directly: platform type is set so E-Series and StorageGRID appliance controllers are read correctly
- Architecture document: appliance controllers and capacity basis of directly collected grids
- Release check also covers systems collected directly

## 5.6.1006 (2026-12-16)

### Fixed
- Architecture document: systems collected directly are listed like the same systems from Active IQ, and a StorageGRID collected directly is shown as a grid
- Database connection of the architecture document is closed after each build

## 5.6.1005 (2026-12-16)

### Fixed
- Architecture document: grid names, grid nodes and system counts match the rest of the app
- Cross-check of the architecture document against the app for every customer before each release

## 5.6.1004 (2026-12-16)

### Fixed
- Architecture document counts StorageGRID grids, node records and appliance controllers correctly
- Tiered data and capacity basis shown apart in the architecture document

## 5.6.1003 (2026-12-16)

### Added
- Storage Architecture document in the Action Planner and Download All
- Direct collection keeps relationship cluster names and volume names
- Architecture view reads directly collected systems

## 5.6.1002 (2026-12-16)

### Fixed
- StorageGRID capacity reading and growth history
- Architecture model (tools) with generic naming rules
- Reading notes for Active IQ fields

## 5.6.1001 (2026-12-16)

### Added
- Reference updater: daily content update (reference data and library checks).

## 5.6.1000 (2026-12-15)

### Fixed
- The official fix pointer is written once in a procedure
- Guidance entries that only repeat step text are not listed again
- Names such as MC-CORE and MC-STOR keep their capitals in headings

## 5.6.999 (2026-12-15)

### Fixed
- A finding on the NVRAM battery no longer gets the cable and path plan
- The official NetApp fix pointer is written in full, not as an empty step
- Device names are not turned into links in Word documents
- Command text is set the same way in every table cell
- Clipped action text ends at a word
- Drive table header no longer breaks inside a word

## 5.6.998 (2026-12-15)

### Fixed
- A source page is listed once in a procedure and not again after its Reference line
- Change tickets no longer repeat the procedure Reference
- StorageGRID nodes known only by serial number are labelled in the sustainability table
- Switch names break before the bracket, keeping the serial number whole

## 5.6.997 (2026-12-15)

### Fixed
- Guidance links in procedures continue the step numbers
- The service processor firmware procedure numbers its steps once
- Every procedure is checked for sequential step numbers

## 5.6.996 (2026-12-15)

### Fixed
- Advisory email: every action uses one shape; operational actions are tagged
- Configuration Review: coverage lines are separate paragraphs
- Long headings break at a sentence, not with an ellipsis
- Repeated closing blocks in a document are kept once
- The new-risk table reads best practice, not best_practice
- Contract tier breakdown is a bullet list

## 5.6.995 (2026-12-15)

### Fixed
- Card category tags keep their capitals (SAN/NAS, ONTAP)
- Finding detail in a procedure is no longer cut mid-word

## 5.6.994 (2026-12-15)

### Fixed
- Success Plan: single findings use the same item layout as grouped ones
- Card titles are no longer cut inside a quotation

## 5.6.993 (2026-12-15)

### Fixed
- Technical Solution Proposal: every numbered item now uses the same card layout
- New test for the proposal layout

## 5.6.992 (2026-12-15)

### Fixed
- The MetroCluster health line and cards leave out the Mediator for fabric-attached configurations; it stays for MetroCluster IP and when a Mediator finding exists

## 5.6.991 (2026-12-15)

### Fixed
- Technical Audit shows the MetroCluster card when all systems are in scope, even when the first node in the list is not a MetroCluster node

## 5.6.990 (2026-12-15)

### Fixed
- MetroCluster health line in the Success Plan, MSP Report and other documents now counts the open MetroCluster findings, so it no longer reads as healthy while findings exist

## 5.6.989 (2026-12-15)

### Fixed
- Reference library copy refreshed

## 5.6.988 (2026-12-15)

### Fixed
- Nightly update job reads the first changed file name correctly, so its release is no longer refused

## 5.6.987 (2026-12-15)

### Fixed
- Nightly update job: every step has a time limit, and a step that does not finish no longer stops the run
- Page downloads give up after a total time limit, not only per read

## 5.6.986 (2026-12-15)

### Fixed
- Change Plan and runbook paragraphs shortened and made consistent where the hardware limits a release
- One procedure now matches its finding
- One procedure source link removed

## 5.6.985 (2026-12-14)

### Fixed
- Change Plan words the hardware limit for each cluster it applies to

## 5.6.984 (2026-12-14)

### Fixed
- The Security Fix Floor box on an upgrade card no longer appears when no critical or high security finding drives it (it read "0 critical/high CVEs need at least ...").
- A cluster that already runs past its hardware limit keeps patches of its own line: its roadmap and Latest Supported line say so instead of naming an older release.
- A MetroCluster IP FAS2750, FAS500f, AFF A220 or A250 on ONTAP 9.8 gets the NetApp rule to upgrade to 9.9.1 first before any release from 9.10.1.

## 5.6.983 (2026-12-14)

### Fixed
- Upgrade roadmaps, the upgrade card, the summary table and the finding steps no longer name a release that the hardware of the system cannot run; the card and the documents show the hardware limit and stop at the newest release the system supports.

## 5.6.982 (2026-12-14)

### Fixed
- The consistency audit now flags any target release at or above the first ONTAP release that NetApp no longer supports on a part of the cluster (controller, shelf module, cluster switch), so a recommendation that ignores a hardware limit blocks a release.

## 5.6.981 (2026-12-14)

### Fixed
- ONTAP upgrade paths now follow NetApp's published supported upgrade paths: one image reaches the release up to four releases later (for example 9.12.1 to 9.16.1 or 9.15.1 to 9.19.1 in one step), and a farther target is a multi-stage upgrade. The old rule added an intermediate stage for every two releases; every pair of the published tables is now checked by a test.
- Upgrade plans add checks that depend on the configuration read from the system: MetroCluster requirements, SnapMirror release compatibility, conversion of DP-type relationships before 9.12.1 or later, and the mixed-version rules of a multi-stage upgrade, each written from NetApp's public pages.

## 5.6.980 (2026-12-14)

### Fixed
- Upgrade targets now respect the hardware of the cluster: the controller model, the shelf module and the cluster switch each have a first ONTAP release NetApp no longer supports (NetApp's public list of hardware no longer supported), and a cluster is held below the lowest of them. One computation feeds the decision record, the upgrade waves, the action plan, the runbook and the recommended-release note.
- A release that Active IQ recommends above that limit is no longer offered to the cluster; the documents say so and name the part that limits it. A cluster that already runs an unsupported combination takes only the patches of its own release line and gets a hardware-replacement step.

## 5.6.979 (2026-12-14)

### Fixed
- Systems with IOM6 shelf modules are now recognised from their shelf inventory, so a system below ONTAP 9.16.1 is no longer sent to 9.16.1 or newer; Active IQ raises its finding only after the upgrade.
- The action plan adds a step for clusters that already run ONTAP 9.16.1 or newer with IOM6 shelves, and the module-swap wording is replaced by NetApp's documented route: move the data to shelves with supported modules.

## 5.6.978 (2026-12-14)

### Fixed
- The idle volumes tile and the idle and busy volumes view are removed from the Workload Analysis tab, and the harvest no longer asks Active IQ for volume IOPS and QoS: those readings cover only part of the volumes.

## 5.6.977 (2026-12-14)

### Fixed
- The volume IOPS and latency section, the cluster roll-up of volume IOPS, the As-Built Performance sheet and the extra performance fields in the harvest are removed: the volume figures cover only part of the volumes and do not match the cluster IOPS of Active IQ's performance report.
- Performance now comes from the imported Active IQ performance report only (IOPS and MB/s in and out per cluster and hour).

## 5.6.976 (2026-12-14)

### Added
- The performance section adds the systems of each cluster together and sets the volume IOPS beside the peak IOPS of an imported Active IQ performance report.
- The performance section explains why measured volume IOPS is far below the cluster IOPS of Active IQ's performance graphs.

## 5.6.975 (2026-12-14)

### Added
- Active IQ performance report import: download the CSV from the Active IQ reporting section and import it in the Workload Analysis tab to see peak IOPS, throughput in and out, I/O size and hourly charts for each cluster.
- The As-Built section and workbook carry the imported performance report for the clusters in scope (summary and hourly sheets).
- The As-Built workbook has a Performance sheet with the volume IOPS and latency Active IQ reports.

## 5.6.974 (2026-12-14)

### Added
- The Action Planner workload view shows the performance Active IQ reports: volume IOPS and average latency, LUN IOPS, the busiest and slowest volumes.
- The harvest asks for each volume's average latency and each LUN's IOPS.
- The procedure coverage record waits for the staged advisory pass, so it no longer lists findings that the pass removes.
- A server that starts while the harvest database is held by a running harvest skips its cache purge instead of stopping.

## 5.6.973 (2026-12-14)

### Fixed
- The SnapMirror out-of-sync procedure uses placeholders instead of the example names of NetApp's page.
- The shipped certificate file is read by the program and no longer opened by path, which blocked the library sweep and the page fetches on a project folder kept on a cloud drive.
- The procedure page check matches a figure the page spells out or abbreviates, and only as a whole figure.
- A server that starts while the harvest database is held by a running harvest skips its cache purge instead of stopping.

## 5.6.972 (2026-12-14)

### Fixed
- Four procedures added for findings that had none: management interface in the same subnet as a data interface, ACP not enabled, drives in prefail, and volume clone controller disruption. Each is written from NetApp's public documentation.
- Development and test servers no longer start the library routine or the enrichment scheduler.
- The end-of-availability list keeps its dates and known platforms and is never replaced when the saved copy cannot be read.
- The currency scan in the maintenance sweep has time to read the notes of a new release.

## 5.6.971 (2026-12-14)

### Fixed
- Procedures checked against NetApp's public documentation: the steps and sources of eight procedures were corrected where a page did not state them (the upgrade confirm step, the foreign aggregate, SnapMirror update failure, AutoSupport truncation, Vscan timeouts, cluster switch health and service processor procedures), and 149 command reference pages were added as sources.
- Upgrade plan check: reads the release every document names and waits for the advisory data, so it no longer reports plans that the documents do not use.

## 5.6.970 (2026-12-13)

### Fixed
- Procedures in the Risk & Remediation Brief, the Handover Brief and the Security Brief: the list of systems now follows the 'Applies to' text directly, then 'Why it matters', then the steps.
- Procedures: an upgrade procedure always states why it matters instead of leaving the line empty, and step 1 no longer points to a list 'below'.

## 5.6.969 (2026-12-12)

### Fixed
- Upgrade reason: when a release is recommended for release currency only, the reason now says what the open findings do need (configuration changes, hardware action, an interim workaround, or no fix at this release) instead of only that the upgrade clears none of them.

## 5.6.968 (2026-12-12)

### Added
- Upgrade reason: the block and file storage (ONTAP) and E-Series tables of the management summary and the Excel systems sheet state why a release is recommended (the findings it clears, a release out of support, or that it is Active IQ's recommended release and clears none of the open findings).
- Version colours: a release behind only for release currency is amber, not red; red is kept for a release whose upgrade clears findings or whose release is out of support.
- Change tickets: an upgrade with no published fixed release no longer reads 'closes 0 findings'.
- Firmware wellness text: the count of systems with drive firmware behind is a count of systems, not of drives.
- Audit tooling: text checks for a change that clears nothing, a doubled note or phrase, and a part larger than its whole.

## 5.6.967 (2026-12-12)

### Fixed
- Ranked cluster table: the change that helps now counts the firmware that is flashed with an upgrade, and an upgrade that clears nothing is no longer shown as helping (it is named as the planned release, with what it does not do).
- Change plan: a firmware step flashed with the upgrade is named once, not twice.

## 5.6.966 (2026-12-12)

### Fixed
- Version colours: in the large tables of the Word documents, the deck upgrade plan and the Excel export, a version at or above its recommended or target version is green and one below it is red (switch firmware and RCF, drive firmware, SANtricity OS, ONTAP).
- Cabling diagrams: a shelf port that reports up is no longer drawn or reported as down; adapter boxes fit their text; a single-module stack no longer runs a line through the shelf label; long node and switch names are shortened to fit.

## 5.6.965 (2026-12-12)

### Fixed
- StorageGRID appliance storage controllers keep their SANtricity OS and NVSRAM findings: they count in totals and appear in the plan, with NetApp's separate Grid Manager procedure and its order against a StorageGRID upgrade or hotfix.
- Astra and Cloud Volumes Service are no longer described as ONTAP, and no text claims who manages or upgrades them.
- Upgrade items for Cloud Volumes ONTAP say it is upgraded from the NetApp Console only.
- Advisory data: a failed read of the saved advisory files is retried and never replaces the saved data with an empty copy.

## 5.6.964 (2026-12-12)

### Fixed
- Astra and Cloud Volumes Service are treated as NetApp-managed services, so ONTAP steps and wording no longer apply to them.
- Upgrade items for Cloud Volumes ONTAP say it is upgraded from the NetApp Console only.
- The SANtricity OS upgrade of a StorageGRID appliance controller is described as its own Grid Manager procedure, with its order against a StorageGRID upgrade or hotfix.
- Cross-product and capacity checks skip text an Active IQ finding carries on purpose.

## 5.6.963 (2026-12-12)

### Fixed
- An OS upgrade that fixes findings is planned first: the findings it fixes, and the firmware that ships with it, are named in the upgrade step instead of a separate remediation step, and the upgrade takes the earlier date.
- Change plans and corrective actions list firmware with the OS upgrade when one is planned; a firmware-only issue stays its own step and raises no OS upgrade.
- Phase lists, checklists and next-period objectives in the documents start with the upgrade and count the other work from what it does not fix.
- ONTAP clusters with high findings that an upgrade fixes join the first upgrade wave.
- Findings an upgrade fixes, and the arrays an E-Series action covers, are listed one per line so paragraphs stay short.
- A new consistency check keeps a finding from being listed in both the upgrade and a separate remediation step.
- A scope the harvest is not allowed to read no longer raises a false warning.

## 5.6.962 (2026-12-12)

### Fixed
- The LUN and volume list of a watchlist is asked again when Active IQ answers with an error or a short list, so a system's LUN and volume data is no longer lost.
- A system whose LUN and volume list does not come back keeps the summary of the previous harvest, marked as kept.
- A temporary gateway error no longer switches the harvest to a smaller set of volume fields.

## 5.6.961 (2026-12-11)

### Fixed
- The upgrade list shows a StorageGRID node's own release instead of an empty value.
- Nodes that Active IQ reports under its placeholder cluster name are no longer merged into one cluster.
- A placeholder warranty start date is no longer printed in the system detail.
- The application update status answers on every page load instead of returning an error.

## 5.6.960 (2026-12-11)

### Added
- LUN history: the harvest keeps every LUN with its uuid, SVM, path, size and written capacity, and records the changes over time (a row only when a LUN is new or changed). Old rows are thinned to one per month after 180 days and a LUN not seen for 400 days is removed, so the tables stay bounded.
- The customer report adds a LUN capacity block: written totals, the LUNs 80% and 90% or more written, and a table of the fullest LUNs. The SAN and NAS Storage table and the report show each LUN's change in written capacity over 30 days once the history has it.
- New endpoints: LUN list and series per system, and 30-day growth of the fullest LUNs. README updated.

## 5.6.959 (2026-12-11)

### Added
- LUN capacity view: the SAN/NAS storage section shows how much of each LUN is written, the number of LUNs with 80% and 90% or more written, and a table of the fullest LUNs (LUN, volume, system, size, written). The customer report adds one line with the totals. It is information, not a finding: written blocks are a high-water mark, and many LUNs sit near 100% in normal use.
- The harvest reads each LUN's name, path, SVM, size and written capacity and keeps the totals and the 25 fullest LUNs per system; they appear after the next sync.

## 5.6.958 (2026-12-11)

### Fixed
- Start here list: a cluster named by a long unbroken id no longer runs into the status column; the name wraps inside its column and a long hexadecimal id is shortened to its first and last characters with the whole id as the tooltip. The same fix is applied to the system name in the Technical Audit risk rows.
- Decks: system, cluster and aggregate names are shortened in the middle, so names that differ only at the end (for example two aggregates of one cluster) stay different on the capacity, upgrade and lifecycle slides.
- Switch interoperability links name an ONTAP release only when one is known; the field action list says 'Not reported' when no status is given instead of 'Active'.

## 5.6.957 (2026-12-11)

### Fixed
- MetroCluster card: the steps of each finding now appear even when the card is opened before the procedures have loaded (it draws again once they arrive), and the first tile says when a DR partner is named by Active IQ but is not in scope.
- MetroCluster findings in the documents are a bold lead-in under Data Protection instead of a section-sized heading.

## 5.6.956 (2026-12-11)

### Fixed
- MetroCluster: the Mediator and automatic-switchover signals are now read from every node of a MetroCluster, not one node per cluster, so the health line lists every affected cluster. The node count in the summary is the real node count.
- MetroCluster: a MetroCluster IP is no longer labelled fabric-attached when its findings show it is IP, and a DR partner that Active IQ names but that is not among the systems in scope is shown by name instead of as unidentifiable.
- MetroCluster: each finding in the Technical Audit document and on the MetroCluster card now shows what is reported for each cluster, why it matters and the first steps of its procedure, and the pair table lists the open findings per cluster.
- Procedures: a finding that automatic switchover is not enabled on a node of a MetroCluster IP now has its own procedure written from NetApp's public pages; it no longer gets the ONTAP upgrade procedure.
- Procedures: the severity shown in a finding's plan reads 'Best practice' instead of 'Best_practice'.

## 5.6.955 (2026-12-10)

### Fixed
- Demo fleet: capacity split, energy forecast, drive and shelf detail, LIF failover, aggregate forecasts, risk fix metadata, health scores, end-of-support dates and MetroCluster pairing

## 5.6.954 (2026-12-10)

### Fixed
- Demo fleet: volume and LUN inventory, management software, monthly history, cabling, Time Machine and plan tracking now carry data
- Demo contract dates follow the clock

## 5.6.953 (2026-12-10)

### Fixed
- Demo fleet: Fabric OS firmware on the demo FC switches
- Documentation refresh

## 5.6.952 (2026-12-10)

### Fixed
- The Latest Supported line on a switch card now names the product and the release kept for that model (Broadcom EFOS, NVIDIA Cumulus and Cisco Nexus included), and says none is tracked for a model without one

## 5.6.951 (2026-12-10)

### Fixed
- A switch card no longer shows a fixed Latest Supported release (NX-OS 9.3(12), Fabric OS 9.2.1): it shows the release kept for that model, or says none is tracked
- Switch remediation text no longer names a built-in fallback release when no baseline is kept
- An ONTAP system that reports no version no longer shows a made-up release

## 5.6.950 (2026-12-10)

### Fixed
- The Dismiss and Open Settings buttons of the no-systems notice no longer raise a script error on a fresh install

## 5.6.949 (2026-12-10)

### Fixed
- Storage Capacity by System: the nodes of one cluster are shown side by side, and the chart shows whole clusters

## 5.6.948 (2026-12-10)

### Fixed
- Accounts that are in the saved settings but have no cached data get their kept data back when the server loads it, with the new account id

## 5.6.947 (2026-12-10)

### Fixed
- Removing an account keeps its cached data (parked, never deleted) and brings it back if the account is added again

## 5.6.946 (2026-12-09)

### Fixed
- Upgrade targets: the nodes of one cluster get one release even when the cluster name differs in letter case between nodes

## 5.6.945 (2026-12-09)

### Fixed
- Long lists of cluster network findings now read one line per entry in the documents

## 5.6.944 (2026-12-09)

### Fixed
- Documents: the note on when risk lists are recorded uses the abbreviated month, like every other date

## 5.6.943 (2026-12-09)

### Fixed
- Common steps table in the success plan: each milestone shown once, a note that M2 is listed with each objective, recurring steps marked Monthly, and the report-and-close step merged into one
- Every date in documents and file names uses the abbreviated month, for example 24 Feb 2027

## 5.6.942 (2026-12-09)

### Fixed
- Plan wording clean-up: no doubled full stops in plan position lines, and the sales summary lists ONTAP-only items only for scopes that have an ONTAP system

## 5.6.941 (2026-12-08)

### Fixed
- Overview risk trend loads in about a second instead of a minute or more: the trend cache key is read from an index, so the chart no longer goes missing while it loads

## 5.6.940 (2026-12-08)

### Fixed
- Onboarding plan states its outcome (every new system taken through the checklist) instead of a count held at today's value

## 5.6.939 (2026-12-08)

### Fixed
- Documents: the doubled Active IQ in the verify step is gone
- Technical refresh plan states its outcome (an approved replacement plan) instead of a count held at today's value; licensed feature plan with one or two systems targets none

## 5.6.938 (2026-12-08)

### Fixed
- Contract co-termination plan: clearer wording and an outcome-based target instead of a count held at today's value

## 5.6.937 (2026-12-08)

### Fixed
- Plan documents: every objective gets its own section, not only the first six

## 5.6.936 (2026-12-08)

### Added
- New success plans: security control baseline, SnapMirror replication health, drive and shelf firmware currency, sustainability score
- Hardening scorecard scores five more controls from Active IQ findings

## 5.6.935 (2026-12-08)

### Fixed
- Change tickets and implementation plans now write a planned release move even when no listed finding needs it, name Active IQ's recommended release when it is above the plan target, and list findings about the upgrade itself.
- Security advisory procedures state the advisory rating; site lines cleaned; one plural corrected.

## 5.6.934 (2026-12-08)

### Fixed
- Wording: singular and plural in two counts
- Ticket site line cleaned

## 5.6.933 (2026-12-08)

### Fixed
- Document wording and logic clean-up: counts that mixed systems with nodes now say which they are, capacity and critical counts are per cluster, grid or array, and the capacity zones are named by days to the limit.
- Firmware currency leaves out a part nothing reports on instead of counting it as 0%, and shows 'not reported' for it.
- Site text, contacts and addresses are cleaned and merged; runway figures, dates and drive sizes that were not real values are shown in plain words.
- E-Series contracts that ended are reported as lapsed, and the AutoSupport finding no longer carries an empty reason.
- Heading casing, grammar and clipped guidance titles corrected in several documents.

## 5.6.932 (2026-12-07)

### Fixed
- Wording and logic clean-up across the documents: a placeholder account-team name (N/A) is no longer printed as a person, the scope's kind word is no longer left in front of a customer name, a guidance title no longer starts with a stray colon or impact tag, a system name used as a heading keeps its capitals, and an action no longer starts a sentence with a lowercase reason.
- A release is no longer said both to clear a system's findings and not to clear them; the configuration-findings line no longer says to fix findings that are none.
- StorageGRID appliance controllers without a name are written as serial N in findings; StorageGRID appliance storage controllers appear once in the Change Plan.

## 5.6.931 (2026-12-07)

### Fixed
- The Change Plan writes a planned move to a newer release as its own step, even when no listed finding needs it, and says why; it no longer says no change moves the release while naming a planned release.
- The Change Plan shows the release Active IQ recommends when it is above the plan target, with the findings it would clear.
- Wording of the option line of the Change Plan.

## 5.6.930 (2026-12-07)

### Fixed
- A StorageGRID grid shows the installed node count its own system reports, with a note when the topology lists more entries.
- The server accepts more waiting connections at once, so a page returning after a long absence reaches it.

## 5.6.929 (2026-12-06)

### Fixed
- Word documents keep an all-capitals system name with a tag as a list item, not a heading.
- A site written with a space before the comma is written cleanly.
- The Overview says when a system replaces an earlier system of the same name.
- Reference data pack refreshed with the latest reference entries.

## 5.6.928 (2026-12-06)

### Fixed
- Release checks compare the figures decks state (critical and high findings, cluster counts, end-of-support counts) with the records and with each other.
- A configuration review whose findings are all command-only no longer leaves a table header with no rows.
- A management summary trend with no period rows no longer leaves a table header with no rows.
- Trend notes read correctly when the history is short, and singular counts read correctly.
- Capacity deck decision rows stay short for archived systems.
- Nightly upkeep runs a smaller reference sweep so it finishes inside its time limit.
- Reference data pack refreshed with the latest reference entries.

## 5.6.927 (2026-12-06)

### Fixed
- StorageGRID summary line says how the node count splits between storage nodes and admin, gateway or other nodes.
- Reference data pack refreshed with the latest reference entries.

## 5.6.926 (2026-12-06)

### Fixed
- Overview: a StorageGRID appliance controller is labelled StorageGRID node and no longer shows E-Series under its model.
- Reference data pack refreshed with the latest reference entries.

## 5.6.925 (2026-12-06)

### Fixed
- StorageGRID appliance controllers show the StorageGRID release of their grid, not their SANtricity OS, in the risk list and the cluster list.
- The latest supported release is chosen by the system, so a model code shared by StorageGRID and E-Series no longer falls back to ONTAP.
- The switch inventory lists every switch.
- Release checks can include archived customers.
- Reference data pack refreshed with the latest reference entries.

## 5.6.924 (2026-12-06)

### Fixed
- Counts: a cluster whose nodes are read through two accounts is counted once, and end-of-support figures are counted per cluster in every deck and document.
- Decks: a chart whose critical and high bars do not change is left out.
- Runbook pre-flight line names other products only when they are in scope.
- Content checks compare cluster and end-of-support counts with the raw records.
- Reference data pack refreshed with the latest reference entries.

## 5.6.923 (2026-12-06)

### Fixed
- Wording check: a document names only the products that are in its scope, with each product's own console and release.
- Plans, notes and tickets no longer take a word of the finding text for the name of an object.
- Counts, plurals and lists of addresses are written correctly.
- Release checks now compare wording and counts across products on every release.
- Reference data pack refreshed with the latest reference entries.

## 5.6.922 (2026-12-06)

### Fixed
- Content check: a software version written as a version (after <, >, ~, v, version or release, or with a build suffix) is no longer read as an address; real addresses are still flagged.
- Reference data pack refreshed with the latest reference entries.

## 5.6.921 (2026-12-05)

### Fixed
- StorageGRID assessment: appliance controllers that no grid node points to are listed in the assessment itself (also for a scope with no grid), so every controller appears in a document.
- Change Plan: the version-parity note counts only clusters of the same product, and the 'stays open' reason names the cluster's own product instead of ONTAP.
- Left-out advisory notes in the Security Posture brief are split into separate paragraphs.

## 5.6.920 (2026-12-05)

### Fixed
- Time Machine: risk measures read in order of criticality (critical, high, medium, low), on screen and in the Word document.
- Array tables: the note on StorageGRID appliance controllers says they are listed with their grid in the StorageGRID assessment, not in the document at hand. Appliance controllers that no grid node points to are now listed in the StorageGRID assessment, so none is missing from every document.
- Left-out advisory notes are split into separate lines in the security and risk summaries.

## 5.6.919 (2026-12-05)

### Fixed
- StorageGRID: when a grid lists fewer than 3 storage nodes and Active IQ attributes further storage appliances to it that report no AutoSupport, the finding now names them as possibly missing nodes, with their serials and AutoSupport status, and says to confirm the node count in Grid Manager.
- Array tables: StorageGRID appliance controllers are no longer listed as E-Series arrays; a note states how many are covered in the StorageGRID section. The table is left out when no true array is in scope.
- Planning horizon and release lists: each group keeps its event in the heading, and appliance controllers are left to the StorageGRID upgrade.
- Change Plan: a finding whose fix is published above the plan release is listed with the release that would clear it, and a note on the option and version parity.
- Advisories: a mitigation written for one product is no longer shown as advice for a system of another product when the advisory publishes no fix for that product.
- Fact check accepts releases from a system's upgrade history. Long left-out notes are split into short paragraphs.

## 5.6.918 (2026-12-05)

### Fixed
- Recommended release: where other clusters already run a newer release line, the tables say the recommended release is the lowest release that clears the findings, not a ceiling, and that moving to the newer release for version parity is an option to confirm against NetApp's upgrade documentation.
- Array tables: a StorageGRID appliance controller shows that its SANtricity OS is upgraded with the StorageGRID upgrade, with a note, and is not counted as behind on its own.

## 5.6.917 (2026-12-05)

### Added
- Reader packs: six Word documents, one per reader, replace the long list of single documents in Download All. Each has a cover, a guide and labelled parts; the single documents stay on the Documents page.
- Large estates: the Remediation and Engineer packs split into files by severity, most serious first, with whole clusters in each file.
- Severity setting: the Action Planner header (and the Documents page) chooses the levels the packs plan in detail; Critical and High are the default, lower levels are listed in one table at the end.
- Systems with no findings are not documented; the cover names them in one line.
- Document clean-up: plural wording, name lists, heading levels, empty sections and release checks.

## 5.6.916 (2026-12-05)

### Fixed
- Page load: a dropped connection to the server is retried, and the header explains it in plain words

## 5.6.915 (2026-12-05)

### Added
- Reference update: two new procedures and a drive firmware revision
- Content checks

## 5.6.914 (2026-12-05)

### Fixed
- Each Active IQ account lists every customer it reads, including systems that two accounts both report. A system read by both a reseller account and a NetApp watchlist now counts for both accounts, so the customer is listed under each and each view shows that account's systems.

## 5.6.913 (2026-12-05)

### Fixed
- With several Active IQ accounts, a customer that a smaller account also reads is listed under that account only, not under the broad account that picks it up through its watchlists, and its view shows all of its systems. Customers read directly have their own section.

## 5.6.912 (2026-12-05)

### Fixed
- The sidebar does less work while the page loads: the risk and case totals it checks every few seconds are kept between checks, and customers, accounts and watchlists are looked up from one index instead of searching the whole system list each time.

## 5.6.911 (2026-12-05)

### Added
- Documents say when systems are historical or were not reported for a period (Data basis line). A live customer with earlier archived systems shows a +N earlier chip in the sidebar that loads them. Archive guide added to the docs.

## 5.6.910 (2026-12-05)

### Added
- A system that returns after being archived keeps the record it had before the gap, and its daily history runs on unbroken from the first day it was monitored. The Archive page lists these systems with their first-monitored date, the gap and a link to the earlier record.

## 5.6.909 (2026-12-05)

### Added
- Historical customers are loaded one at a time: the sidebar lists them without loading them, a click loads that customer, and the Archive page has a tick box per customer with Load ticked customers and Unload all. The whole-archive switch stays for those who want it.

## 5.6.908 (2026-12-05)

### Fixed
- If the browser tab runs out of memory while archived systems are loaded, the archive switch turns itself off on the next open and the Archive pane says why. Adding ?archive=off to the page address does the same by hand.

## 5.6.907 (2026-12-04)

### Added
- Sidebar sections can be collapsed and expanded: watchlists, each account, customers, historical customers, subgroups and starred filters. The choice is remembered in this browser.

## 5.6.906 (2026-12-04)

### Fixed
- The archive switch is only in Settings > Archive (on or off); the on-screen notice at the bottom of the page is gone.

## 5.6.905 (2026-12-04)

### Added
- With more than one Active IQ account, the sidebar lists customers in one section per account. A customer in two accounts appears under each, and opening it from one account shows only that account's systems, in the views and in the documents (the scope title names the account).

## 5.6.904 (2026-12-04)

### Fixed
- The Archive tab opens reliably after an update: the page files carry a new version stamp so a browser no longer keeps the older script.

## 5.6.903 (2026-12-04)

### Added
- Watchlists you retire in Active IQ, and systems it no longer reports, are kept in an archive with their last known data (Settings > Archive). They stay out of totals and documents unless you switch them on; open tracker items on them get a note.
- Recurring Issues shows how sure each pattern is (Observed, Indicative, Weak signal), lists the limits of each, sets aside patterns made by one customer, and flags platform and release that cannot be told apart.

## 5.6.902 (2026-12-04)

### Added
- Remediation Tracker also closes End of Support, StorageGRID, platform and DR-test items by itself when the condition is gone, and reopens them if it returns.

## 5.6.901 (2026-12-04)

### Added
- Remediation Tracker closes an item by itself when Active IQ no longer reports the finding (or the support contract is renewed), keeping owner, due date and notes, and reopens it if the finding returns.

## 5.6.900 (2026-12-04)

### Added
- Recurring Issues is part of Download All and the Documents list (managed service and TAM readers).

## 5.6.899 (2026-12-04)

### Added
- Five procedures: SVM DR configuration replication failures, FlexGroup resize failures, WAFL inconsistent blocks, StorageGRID Cassandra repair alerts, and StorageGRID erasure-coded groups repair health.

## 5.6.898 (2026-12-04)

### Added
- Recurring Issues: a Planner section, a Word document and a block on the Technical Audit tab showing which kinds of support case come back on one cluster and which are common on a platform model, release line or drive model, with what to check and whether ARIA reports anything of that kind.

## 5.6.897 (2026-12-04)

### Added
- Two procedures: StorageGRID low metadata storage alert, and slow SMB access.

## 5.6.896 (2026-12-04)

### Fixed
- Reference pages are read with the public root certificates shipped in the program, so a fresh Windows installation no longer fails to read pages for a missing certificate root; python tools/tls_diag.py shows why a page cannot be read on a machine.

## 5.6.895 (2026-12-04)

### Added
- Daily update check for installations cloned from the repository: fetches, fast-forwards when there are no local changes, takes in the new reference data and says when a restart is needed (Settings shows the result; appUpdateMode check or off in the configuration).
- A new installation starts with the review queue worked to the maintainer date.

## 5.6.894 (2026-12-04)

### Added
- New installations start with the review queue state and the procedures of the maintainer machine: resolved items ship with the reference data, and approved local procedures are carried into the shipped set.

## 5.6.893 (2026-12-04)

### Added
- Two procedures for Unified Manager version findings (end of version support upgrade path, ONTAP release not supported by the detected Unified Manager).

## 5.6.892 (2026-12-04)

### Added
- Reference data and library update: platform list, SANtricity OS upgrade procedure for security advisories, library copy refreshed.

## 5.6.891 (2026-12-03)

### Fixed
- Success Plan saves for a customer held in more than one Active IQ account use the account in scope first and fall back to the other when access is refused.

## 5.6.890 (2026-12-03)

### Fixed
- Faster start with thousands of systems: the harvest is read in short slices so the page keeps responding.

## 5.6.889 (2026-12-03)

### Fixed
- Faster loading with thousands of systems: findings, release targets and procedures are prepared in slices, and the presentation library loads only when a deck is made.

## 5.6.888 (2026-12-03)

### Added
- Reference data update.

## 5.6.887 (2026-12-02)

### Added
- Content checks

## 5.6.886 (2026-12-02)

### Added
- Content checks
- Reference data update

## 5.6.885 (2026-12-01)

### Added
- Upgrade path wording
- Content checks

## 5.6.884 (2026-12-01)

### Added
- Procedure review
- Content checks

## 5.6.883 (2026-12-01)

### Added
- Reference crawl finished
- Content checks

## 5.6.882 (2026-12-01)

### Added
- Decision and upgrade path wording
- Content checks

## 5.6.881 (2026-12-01)

### Added
- Decision table wording
- Content checks

## 5.6.880 (2026-12-01)

### Added
- Reference crawl speed
- Content checks

## 5.6.879 (2026-12-01)

### Added
- StorageGRID appliance controllers keep hardware faults
- Content checks

## 5.6.878 (2026-12-01)

### Added
- StorageGRID appliance controllers carry no findings of their own
- Content checks

## 5.6.877 (2026-12-01)

### Added
- No NVSRAM procedure for StorageGRID appliance controllers
- Content checks

## 5.6.876 (2026-12-01)

### Added
- Download scope follows the sidebar on the planner tab
- Content checks

## 5.6.875 (2026-12-01)

### Added
- StorageGRID appliance controllers are upgraded with the grid
- Content checks

## 5.6.874 (2026-12-01)

### Added
- Decision table reason lists each finding once
- Content checks

## 5.6.873 (2026-12-01)

### Added
- StorageGRID upgrade targets follow the decision record
- Content checks

## 5.6.872 (2026-12-01)

### Added
- E-Series upgrade targets follow the decision record
- Content checks

## 5.6.871 (2026-12-01)

### Added
- Change tickets and runbook trimmed to what is specific to each finding
- Content checks

## 5.6.870 (2026-12-01)

### Added
- Generic filler removed from documents and procedures
- Content checks

## 5.6.869 (2026-11-30)

### Fixed
- Advisory workaround text is shown only for the product the system runs, as plain text
- Knowledge-base pointers match whole ids
- Source pages are listed only for the product a system runs
- Content checks

## 5.6.868 (2026-11-30)

### Fixed
- Procedure sources and wording checks
- Content checks

## 5.6.867 (2026-11-30)

### Added
- Procedures: six new runbook procedures (TPM not active, SnapMirror out of sync alert, BES-53248 EFOS memory leak, drive stuck in maintenance testing, scheduled snapshots failing with an offline volume, no kernel core saved).

## 5.6.866 (2026-11-30)

### Fixed
- Consistency audit: a check of the statements made about each system against their evidence and against each other, run on the live fleet before release.
- The nodes of one cluster now name the same release in every view.
- Rollback text: the configuration recovery command names its backup option, and a sentence is no longer cut in two.

## 5.6.865 (2026-11-30)

### Fixed
- Capacity: a FabricPool tier is shown from the measured tier size Active IQ reports, and an aggregate counts as FabricPool only when Active IQ says so.
- Change Plan: a pre-release (release candidate) finding is cleared by the upgrade, and the reason for findings with no published fix reads consistently with Active IQ's action.
- Reference updater: index-only page changes close automatically.

## 5.6.864 (2026-11-30)

### Fixed
- Reference tables: event and command tables rebuilt from the latest reference pages, now covering every release line from 9.9.1.

## 5.6.863 (2026-11-29)

### Fixed
- Content checks: the page check also reads linked knowledge-base articles and finds them under their current address; one procedure step reworded after re-reading its source.

## 5.6.862 (2026-11-29)

### Fixed
- Change Plan: the explanation of a move to a newer release line is a short paragraph, the interim release, and a table of the findings it leaves open sorted by severity, instead of one run-on paragraph.

## 5.6.861 (2026-11-29)

### Fixed
- Change Plan: the reason a finding stays open is the one its own resolution gives (an advisory with no fixed release for the product, NetApp guidance, a finding raised by AutoTAM) and notes when a runbook procedure exists, instead of one sentence for all.

## 5.6.860 (2026-11-29)

### Fixed
- Fixed releases an advisory writes with a GA suffix (11.70.1.GA, 11.80GA) are read as that release, so E-Series findings with such a fix now show the upgrade that clears them instead of staying open with no specific change.

## 5.6.859 (2026-11-29)

### Fixed
- Out of support follows the date: a release line counts as out of support only when its end of limited support has passed (Active IQ date, else the published date for the line), so Start Here, the decision record and the decks agree. Cloud Volumes ONTAP keeps its own boundary.

## 5.6.858 (2026-11-29)

### Fixed
- One release per system, on the line that clears every finding: when a high or critical finding is fixed only on a newer release line, the system is told to move to the release on that line that clears everything, with the reason; the best release on the current line is shown as the interim, with the findings it leaves open. Start Here, the Change Plan, the Technical Audit, decks and procedure headings now read the same release (deck waves and procedure headings no longer name a different release than the steps).

## 5.6.857 (2026-11-29)

### Fixed
- Procedure review, second pass: steps were corrected against the pages they cite (wording that the pages do not give was removed or restated as the pages state it, a cluster-wide command that was not part of the fix was dropped, platform conditions were added, and a node-shell command the pages do not list was taken out).

## 5.6.856 (2026-11-29)

### Fixed
- Procedure review: three steps were corrected against the pages they cite (a certificate check no longer states a figure the page does not give, one option note and one polling interval are worded as the pages word them). The page check reads "5 percent" and "5%" as the same figure.

## 5.6.855 (2026-11-29)

### Fixed
- Upgrade plan checks are listed in order: release-specific checks to make before the upgrade come before the upgrade steps and those to make after it come after the verify step; a multi-hop note no longer repeats a step number. The NFSv4.2 check names the command as the command reference gives it, a SnapMirror S3 line is worded as the page words it, and the derived release-notes lines are no longer added to plans. Command parameter names with a dot are read whole.
- Procedure steps are left out for a release only when a person has read and approved that step; the automatic rule that left out a step for one option it names is off, so every step shows again.

## 5.6.854 (2026-11-29)

### Added
- Upgrade plans list the checks that apply to the system's own upgrade: release-specific checks written from the public upgrade pages (ARP warnings, SnapMirror S3 licences, NFSv4.2 extended attributes, long-term retention snapshots on cascades, SSH host keys, Service Processor roles, EMS LIFs, key restore time) and the behaviour changes of every release passed on the way. The version caveat lookup now matches a patch release target such as 9.15.1P21 to its release.

## 5.6.853 (2026-11-29)

### Added
- The capacity chart shows a system whose used capacity is more than ten times the usable capacity Active IQ lists as its own slice, named in the tooltip, instead of as use above usable capacity.

## 5.6.852 (2026-11-29)

### Fixed
- The capacity chart tooltip wraps a long list of system names over several lines instead of cutting it off.

## 5.6.851 (2026-11-29)

### Added
- Procedure steps are checked against the command reference of each ONTAP release: a step that names a command or option the release does not have is left out for systems on that release, and the remaining steps are renumbered.

## 5.6.850 (2026-11-29)

### Fixed
- A newly added account is harvested at the next page load or sync instead of waiting for the next scheduled harvest: a fresh cache of the other accounts no longer hides an account that has never been harvested.

## 5.6.849 (2026-11-29)

### Added
- Event messages: the table now covers every ONTAP release whose reference was read in full (9.16.1 to 9.19.1), so a finding that names an event gets steps for the release the system runs; a release only partly read gives none.
- Findings that name a knowledge-base article or technical report by its id now point to that page.
- Accounts that can see the same customer no longer list its systems, cases and risk types twice; the record names the other account.

## 5.6.848 (2026-11-29)

### Added
- Windows start-up: the Python interpreter and the compiled packages now ship in the folder runtime/win-x64, so a fresh copy runs with nothing installed; the launcher falls back to a Python on the PC (installed with winget when missing) and a private .venv.
- The desktop build script no longer removes its own folder; the desktop executable was rebuilt.

## 5.6.847 (2026-11-29)

### Added
- Settings: card layout flows into balanced columns.

## 5.6.846 (2026-11-29)

### Added
- Reference updater: reading order follows the releases in use.

## 5.6.845 (2026-11-29)

### Added
- Reference data: advisory fix lists added; event table limited to the release it covers.

## 5.6.844 (2026-11-29)

### Added
- Reference data: ONTAP event table added.

## 5.6.843 (2026-11-29)

### Added
- Reference updater: review queue cleared; mirror can skip one source.

## 5.6.842 (2026-11-29)

### Added
- Reference updater: advisory check and wording clean-up.

## 5.6.841 (2026-11-28)

### Added
- Reference updater: faster storing of mirrored pages.

## 5.6.840 (2026-11-28)

### Added
- Reference updater: documentation mirror also reads the advisory feed, further published sections and technical-report documents, with four readers.

## 5.6.839 (2026-11-28)

### Added
- Reference updater: documentation mirror also covers archived versions and the public part of knowledge base articles.

## 5.6.838 (2026-11-28)

### Added
- Procedures: checked against their cited pages; object names from a finding are filled in only when the finding names one.

## 5.6.837 (2026-11-28)

### Added
- Procedures: five procedures re-read against their public source pages and amended.

## 5.6.836 (2026-11-28)

### Added
- Reference updater: daily content update job and a guard against two crawls at once.

## 5.6.835 (2026-11-28)

### Added
- Reference updater: the documentation crawl reuses one connection per reader and keeps to about one request a second, which the site accepts; readers can be added gradually with a ceiling (content checks).

## 5.6.834 (2026-11-28)

### Added
- Reference data: the Active IQ API reference from Apollo GraphOS Studio (every type, field, argument and enum value with its description) is rebuilt into the searchable documentation mirror from the schema already kept on the machine (content checks).

## 5.6.833 (2026-11-28)

### Added
- Reference updater: the documentation crawl stops at once when the site refuses it (403 or 429) and waits 90 minutes before trying again; it reads at a gentler pace by default (content checks).

## 5.6.832 (2026-11-28)

### Added
- Reference updater: documentation pages are read as procedures (steps, commands, cautions); the finder ranks pages by title and text from the local mirror; a procedure drafted from a public task page is rewritten when that page changes its steps (content checks).

## 5.6.831 (2026-11-28)

### Added
- Reference updater: a local mirror of the current public documentation pages is built politely in the background and kept current from the sitemap dates, so searching and parsing can work offline (content checks).

## 5.6.830 (2026-11-28)

### Added
- Reference updater: gaps that cannot be drafted from an event page now list verified public documentation pages as starting points on their review item (content checks).
- Reference data: a demand report lists the release lines and patches the fleet runs that the library does not cover; it runs with the daily maintenance and shows at session start (content checks).

## 5.6.829 (2026-11-28)

### Added
- Reference updater: a page finder ranks public documentation pages for a finding from the section sitemaps and refuses a page that is not about the finding or has no steps (content checks).

## 5.6.828 (2026-11-28)

### Added
- Reference updater: a page change that is only dates or numbers is closed automatically, other changes are classed (command, warning, text) so the review starts with the ones that can change a step; a known-issue article whose body is not public is recorded as a title and closed automatically (library, content checks).

## 5.6.827 (2026-11-28)

### Added
- Load: with a customer, group or watchlist chosen, the customers on screen are prepared first and the rest follow in idle slices, so the page responds at once; documents and scope changes finish the rest first.
- Reference data: compatibility ranges for newer releases are read from the vendor's own pages and added with their source (ONTAP tools 10.6, Veeam 13.1); releases whose vendor publishes no range stay on the previous recommendation and are listed quietly.

## 5.6.826 (2026-11-28)

### Added
- Faster load: release strings are parsed once and reused, which cuts the busy time after load by about a third and the memory by about 40 percent on a sample of 400 systems.
- Settings: old harvest warnings drop away once a later harvest has run; newer integration releases without a published range are listed quietly in the reference table instead of the warning box.
- Reference data: five new public knowledge base articles recorded. Colour clean-up of the remaining purple tints and square corners for boxes set inline.

## 5.6.825 (2026-11-28)

### Added
- Direct (dark-site) reads: E-Series arrays now report AutoSupport state, last reboot, controller, battery and NVSRAM detail and unconfigured capacity; ONTAP systems report adapters per node and automatic update settings.
- Reference library: the StorageGRID, E-Series and ONTAP interface pages are now watched and the facts are kept in docs/STORAGE_API_FACTS.md.

## 5.6.824 (2026-11-28)

### Added
- Decorative tinted card backgrounds and leftover orange and purple accents now use the common colours; orange stays only for warnings.

## 5.6.823 (2026-11-28)

### Added
- The Technical Audit page heading matches the sidebar name.
- Action plan: a finding that affects every system in an action is marked 'all N' instead of repeating the names.

## 5.6.822 (2026-11-28)

### Added
- Top bar: while a refresh runs, the status line no longer spills over the page below; the bar grows to fit and stays opaque.
- Page titles match the sidebar (Support & Ops, Value & ROI, Action Planner, Settings & Config); the planner button reads Build Plan; the duplicate Refresh on the Settings page is gone.
- Support & Ops: the Site Logistics card lists the sites and shows manager names in normal type; Success Plans shows one line instead of four zero tiles when there are no plans.

## 5.6.821 (2026-11-28)

### Added
- Interface second pass: folded cards on the Overview have the arrow beside the title; the violet and pink accents are steel blue; the Customer Deliverables group, Settings cards, icons and save buttons use the same blue as the rest.
- Recommended OS Upgrades: the badge that repeated on every row is gone, 'direct' now reads 'one step' (or the number of steps), the latest release is no longer shown in green.
- Support & Ops: the contract count is no longer red when most contracts are fine; Value & ROI: long system lists sit behind 'Show the systems behind this figure'; Remediation Tracker: SLA compliance shows a dash when nothing is tracked.

## 5.6.820 (2026-11-27)

### Added
- Interface: the emoji icons are gone from headings, buttons, dialogs and tab labels; the shape, colour and lettering are the same everywhere, dialogs included.
- The Action Planner opens on the whole selected scope instead of one leftover system; the SVM audit card is no longer shown in the Technical Audit (it described one system among many).
- SnapMirror relationships are listed once per cluster instead of once per node; zero counts in the Remediation Tracker are neutral instead of red or amber.

## 5.6.819 (2026-11-27)

### Added
- Word documents: table header rows are a light blue-grey with dark text, so a step or column header no longer looks like the system-name heading band above it.
- One palette across the whole interface, dialogs included: the older teal, indigo and violet accents now use the same blue as the rest, square corners and hairline rules in dialogs; red stays for conditions.

## 5.6.818 (2026-11-27)

### Added
- Change Plan: a finding about the installed release itself (for example a release below the minimum recommended version) is now cleared by the upgrade instead of being listed as staying open; findings with a CVE and no published fix still stay open. The same rule applies to the cleared counts in the decks and the change tickets.
- Change Plan: a cluster that has no upgrade step no longer states a target release as if the plan moved to it.
- New colour scheme in both themes: NetApp-style blue on navy (dark) and cool white (light). Red is kept for conditions only.

## 5.6.817 (2026-11-27)

### Added
- Technical Audit now opens with a short explanation, the three figures that matter (critical risks, high risks, clusters hit by a known exploited vulnerability), the five clusters to look at first and the upgrade release per line; the port topology moved to the bottom of the page.
- Every download scope now follows the sidebar selection outside the Action Planner: the planner's own picker, left over from an earlier visit, no longer decides which customer a document is made for.
- Documents made from the on-screen planner are refused, with a message, when the planner was generated for a different selection.

## 5.6.816 (2026-11-27)

### Added
- Change Plan and the other documents opened from the home page or any tab outside the planner now always use the customer selected in the sidebar; a customer left in the planner's own picker can no longer decide which one is downloaded.
- Choosing or clearing a sidebar filter resets the planner's scope picker to follow it.

## 5.6.815 (2026-11-27)

### Added
- New look for the whole interface: sidebar, top bar, cards, figures, tables, buttons and forms now share one style (square lines, condensed lettering, monospace labels, one signal colour) in the dark and the light theme.
- The top bar keeps its height and wraps its status chips on narrower screens.

## 5.6.814 (2026-11-27)

### Added
- The page now fits narrow screens: below 900 px the sidebar becomes a menu drawer opened from the top bar, and the top bar, cards and tables wrap instead of squeezing.
- The scope box on Support and Ops and Value and ROI is one line with a Show list control instead of printing every system.

## 5.6.813 (2026-11-27)

### Added
- New home page opening: Start here ranks every cluster as act now, soon or plan, explains each tier and shows the one release per line.
- New Documents page in the Action Planner: every document and deck listed by who reads it (leadership, customer, operations, managed service), with the suggested order.
- A new ledger look for these pages: square lines, a numbered index, one signal colour, condensed lettering; it adjusts to narrow screens and to the light theme.

## 5.6.812 (2026-11-27)

### Fixed
- The page opens large fleets much faster: the fixed-release lookup for a finding is worked out once per CVE instead of scanning the whole bulletin database for every finding (300 systems: 67 s to 18 s).
- Finding text names the system's one plan release when it is above the finding's own minimum, on any release line.
- Grouped change tickets and runbooks are headed GROUP n and list the nodes (a group holds clusters, each with one or more nodes).
- More repeated data is sent once to the page.

## 5.6.811 (2026-11-27)

### Fixed
- One release per customer and release line: every system that moves to a line goes to the highest release any of them needs, in the plan, the procedures, the change tickets and the finding text (no more 'upgrade to P20, then to P21').
- The plan release of a system is the one the decision record names, not Active IQ's lower recommendation when the fixes are published only on a newer line.
- Faster page load on large fleets: repeated bulk values are sent once.

## 5.6.810 (2026-11-27)

### Fixed
- Implementation Plans: every action is titled as an action (move to a newer release line, confirm and acknowledge, correct the issue), findings that need no change are one action, and findings with no published fix are listed as expected to be addressed by the same upgrade

## 5.6.809 (2026-11-27)

### Added
- Implementation Plans: findings are listed first, then the actions that resolve them, each action once with the findings it resolves and its steps (a finding is no longer its own action)
- Estate Intelligence report: what to do first and why, version parity, planning horizon, value delivered since an earlier date, customers side by side (Download Estate Intelligence in the OS upgrade roadmap section, and in Download All)
- A system target release no longer sits below a release one of its own findings names

## 5.6.808 (2026-11-27)

### Added
- Change Plan: the findings turned into the few changes that clear them, in order, with the release each cluster moves to, shared change windows and what stays open (Download Change Plan in the OS upgrade roadmap section, and in Download All)
- Procedures: systems of one product on one release line share one upgrade release and one procedure, with a note that it is at or above each system minimum

## 5.6.807 (2026-11-27)

### Added
- Change Plan: the findings turned into the few changes that clear them, in order, with the release each cluster moves to, shared change windows and what stays open (Download Change Plan in the OS upgrade roadmap section, and in Download All)

## 5.6.806 (2026-11-27)

### Added
- Fact check: a release, CVE or advisory id in a document that is not in Active IQ data, NetApp advisories or the procedure library is flagged before the document is sent

## 5.6.805 (2026-11-27)

### Added
- One decision record per system holds the upgrade release every finding names, with a built-in consistency audit

## 5.6.804 (2026-11-27)

### Added
- Upgrade lists carry a plain note on each system minimum release and one common release for the whole environment

## 5.6.803 (2026-11-27)

### Fixed
- Every finding of a system now names the same upgrade release in its steps and plan

## 5.6.802 (2026-11-27)

### Fixed
- A system on a release line that is out of support is moved in one upgrade: every action in its plan now names the same release, instead of each advisory naming its own fix release

## 5.6.801 (2026-11-27)

### Added
- The customer advisory email is now written and saved as an email: a subject line and body ready to paste into a mail client, a short guide outside the copy area, a bare Word file, and Copy email buttons for rich text and plain text

## 5.6.800 (2026-11-27)

### Fixed
- Procedure match rule corrected

## 5.6.799 (2026-11-27)

### Added
- Procedures added and widened for findings that had none

## 5.6.798 (2026-11-27)

### Added
- Reference data update

## 5.6.797 (2026-11-27)

### Fixed
- Findings listed once

## 5.6.796 (2026-11-26)

### Added
- Platform reference wording

## 5.6.795 (2026-11-26)

### Added
- New procedures shipped with the reference data

## 5.6.794 (2026-11-26)

### Added
- Library copy refreshed
- Procedures for the eMudhra certificate advisory, StorageGRID AutoSupport and health score, appliance NVSRAM, FlexCache origin space and MetroCluster disk paths

## 5.6.793 (2026-11-26)

### Added
- Commands to type in remediation and troubleshooting steps are set in bold console type in every Word document

## 5.6.792 (2026-11-26)

### Fixed
- Security brief lists each firmware currency figure on its own labelled line

## 5.6.791 (2026-11-25)

### Fixed
- Decks show a finding once, at its most serious rating, instead of once per rating

## 5.6.790 (2026-11-25)

### Fixed
- Shelf end-of-availability finding names the shelf module whose dates it uses and rates each module separately

## 5.6.789 (2026-11-25)

### Fixed
- Document enrichment detects E-Series from the storage controllers of StorageGRID appliances

## 5.6.788 (2026-11-25)

### Fixed
- Version enrichment treats a storage controller of a StorageGRID appliance as SANtricity OS

## 5.6.787 (2026-11-25)

### Fixed
- Time Machine counts a storage controller of a StorageGRID appliance under SANtricity OS, not under StorageGRID releases

## 5.6.786 (2026-11-24)

### Fixed
- Numbered actions that carry long lists keep their bold lead, consistent with the other numbered actions

## 5.6.785 (2026-11-24)

### Fixed
- Action lists in tables: the action stays in its row and is the heading of its list, followed by its description and then only the systems
- Numbered priority actions that carry long finding lists are laid out as bullets and grids

## 5.6.784 (2026-11-24)

### Fixed
- Long lists inside sentences, cards and numbered items are laid out as grids or short lines, every name kept
- Lists no longer end with "and N more" in the grid report
- Singular wording for one cluster, grid, array or system in summaries
- Decks: no empty charts, and an empty deck says there is nothing to show

## 5.6.783 (2026-11-24)

### Fixed
- Deck capacity tiles stay within their length limit
- Deck wording: singular finding count and a shorter cabling slide lead

## 5.6.782 (2026-11-24)

### Fixed
- Volume lists in the Workload Analysis say "1 volume" and "1 system" in the singular

## 5.6.781 (2026-11-24)

### Fixed
- StorageGRID appliance controllers (filed by Active IQ as E-Series) are now counted, labelled and planned apart from true E-Series arrays in every document, plan item and count
- Priority actions and the SANtricity release item are split into true E-Series arrays and StorageGRID appliance controllers
- Active IQ's platform type now decides whether a record is an E-Series array or a StorageGRID node (the model name SG6060 appears on both)
- Long lists of names in Word documents are laid out as grids instead of one run-on line or cell, every name kept
- Platform lists, unowned-drive and volume tables are shorter and easier to read

## 5.6.780 (2026-11-24)

### Fixed
- Priority actions: a finding on several E-Series arrays or grids is listed once with its systems named
- StorageGRID appliance controllers no longer get a standalone allocated-capacity finding (the grid owns that capacity)

## 5.6.779 (2026-11-24)

### Added
- Session-start report checks that every procedure can match its finding

## 5.6.778 (2026-11-24)

### Fixed
- Procedures: two more procedures that could not match their finding now do (SSH weak MAC, E-Series Data Assurance with iSCSI)
- Developer tool that tests every procedure match against the real finding catalogue

## 5.6.777 (2026-11-24)

### Fixed
- Table headers: long, numbered and numeric-led column names are styled as headers
- Procedures: version mismatch finding matched, new procedure for higher failure rate drives in a RAID group, cloud backup note
- Reference sweep and review queue worked

## 5.6.776 (2026-11-24)

### Added
- Download All and the tab downloads show a progress panel: the file being made, files done, elapsed time and a bar

## 5.6.775 (2026-11-24)

### Added
- Priority actions: StorageGRID and E-Series findings and releases now reach the plan
- E-Series: array view, assessment report and a Download All entry
- Mixed scopes: Management Summary sections, Configuration Review groups and Operational Guidelines steps for ONTAP, StorageGRID and E-Series
- Documents: an E-Series block beside every StorageGRID block

## 5.6.774 (2026-11-24)

### Added
- Management Summary: object storage section for scopes with grids
- Operational Guidelines: no ONTAP steps in a scope without ONTAP systems

## 5.6.773 (2026-11-23)

### Fixed
- Table layout: every record of a table stays in its table in the Word documents
- Regression test for table records
- Health measures for grid systems

## 5.6.772 (2026-11-23)

### Added
- Download All leaves out documents that do not apply to the platforms in scope and lists them in the zip contents note.

## 5.6.771 (2026-11-23)

### Added
- Backup schedule, direct credentials, local procedures and histories are also kept in the database
- Connection, price and pace settings are kept in the database

## 5.6.770 (2026-11-23)

### Added
- Subgroup picker: platform check boxes and a taller list

## 5.6.769 (2026-11-23)

### Added
- Direct ONTAP reads tolerate releases that lack a property and use smaller pages for heavy lists

## 5.6.768 (2026-11-23)

### Added
- Capacity above usable is split by cause: partner-site and decommissioned-node aggregates

## 5.6.767 (2026-11-23)

### Added
- Table rows no longer fall out of a table when a wording clean-up shortens a cell

## 5.6.766 (2026-11-23)

### Added
- Harvest no longer stops on the shelf dates query

## 5.6.765 (2026-11-23)

### Added
- Backup schedule message names an outdated server

## 5.6.764 (2026-11-23)

### Added
- Download All shows a Save panel so the zip saves on every browser
- Backup schedule save reports why it failed
- Saved subgroups are no longer cleared by saving settings

## 5.6.763 (2026-11-23)

### Added
- Decommissioned, inactive and obsolete systems are kept as history and listed in the Time Machine tab and report, never counted in totals
- Content checks

## 5.6.762 (2026-11-23)

### Added
- Scheduled and encrypted backups
- Shelf model and module end-of-availability dates read from Active IQ in their own harvest pass
- AutoSupport message types that stopped are reported as a finding with a procedure

## 5.6.761 (2026-11-23)

### Added
- Download All saves every document and deck as one zip with a contents list, so no file is lost to browser download limits
- Workload Analysis and Management Software documents added to Download All

## 5.6.760 (2026-11-23)

### Added
- Shelf lifecycle finding raised once per cluster, classed as data-safe, with its own resolution line and hot-remove pages
- Content checks

## 5.6.759 (2026-11-23)

### Added
- Hardware end-of-availability dates reported by Active IQ are kept as reference for directly read systems
- Content checks

## 5.6.758 (2026-11-23)

### Added
- Disk shelves past end of availability are reported as a lifecycle finding with a procedure
- Content checks

## 5.6.757 (2026-11-22)

### Added
- Table rows keep their columns when model codes are renamed
- Cabling figure caption worded to the adapters and shelves actually flagged

## 5.6.756 (2026-11-22)

### Fixed
- Remediation procedures: the 282 approved procedures, including every one written locally since October, now ship in the reference data.

## 5.6.755 (2026-11-22)

### Fixed
- Per-system sustainability table sized to its longest name so no row falls outside it; the folded findings table lists critical findings first.

## 5.6.754 (2026-11-22)

### Fixed
- Service processor and BMC adapter firmware text such as (null) is ignored.

## 5.6.753 (2026-11-22)

### Fixed
- Cluster network drawing: the node is named, each link shows its node port, switch port and state, and a legend explains the colours.

## 5.6.752 (2026-11-22)

### Fixed
- Burn-down chart now has axes, clusters-changed scale, milestones and per-fix tooltips; decision system lists sit on their own smaller line instead of inside the paragraph.

## 5.6.751 (2026-11-22)

### Fixed
- Risk burn-down: security advisory fixes are named by their advisory id instead of the words before the colon.

## 5.6.750 (2026-11-22)

### Fixed
- One look for every field and drop-down; flat graphite surfaces, squarer corners, an accent bar on the active item and uppercase card labels.

## 5.6.749 (2026-11-22)

### Fixed
- Download buttons on the Estate Insights and Risk Burn-Down Plan tabs now produce the document.

## 5.6.748 (2026-11-22)

### Added
- Data confidence: each family of figures is rated High, Medium or Low from coverage and source, as a line under the data basis of every document and a table in Estate Insights.

## 5.6.747 (2026-11-22)

### Added
- Risk Burn-Down tab and document: open risks, the pace at which Active IQ has seen them close, and every fix in order with what is still open after it and a date from the clusters you can change per month

## 5.6.746 (2026-11-22)

### Fixed
- Parity table lists the new per-system detail and where a direct read cannot match

## 5.6.745 (2026-11-22)

### Fixed
- Estate Insights data basis states the capacity unit

## 5.6.744 (2026-11-22)

### Fixed
- Reference data refreshed by the library sweep

## 5.6.743 (2026-11-22)

### Fixed
- Contract sections name the directly read systems that have no contract data

## 5.6.742 (2026-11-22)

### Fixed
- Site carbon factor: the harvest also asks for the site id and country, and falls back to the stored full read of the site

## 5.6.741 (2026-11-22)

### Fixed
- Headings no longer stranded at a page foot above a chart and table
- The estate rules also run on the server
- Content checks

## 5.6.740 (2026-11-21)

### Fixed
- Contents lists run tighter and a long contents list no longer leaves a nearly empty page

## 5.6.739 (2026-11-21)

### Fixed
- Change ticket titles for several clusters stay short; the cluster names move to a line under the title

## 5.6.738 (2026-11-21)

### Fixed
- Systems with the same adapters now share one table block

## 5.6.737 (2026-11-21)

### Fixed
- Executive security brief shortened: procedures named with a pointer, known exploited CVEs grouped by identical systems
- Lapsed contracts, feature gaps and platform ages shown as tables; long runs of one-line name bullets become one paragraph
- Time Machine wording and cabling summary fixed, blank page after a full contents page avoided

## 5.6.736 (2026-11-21)

### Fixed
- Empty table columns left out, decision scope for critical risks, fold of findings per list, service level wording

## 5.6.735 (2026-11-21)

### Fixed
- Decisions table names the system in Scope when it is one, and counts them otherwise

## 5.6.734 (2026-11-21)

### Fixed
- Sales proposal: refresh status shown as a table with a chart and no long name lists, duplicate grid findings removed

## 5.6.733 (2026-11-21)

### Fixed
- Findings no longer folded into another list's table, rules no longer glued to table rows, empty sub-headings removed

## 5.6.732 (2026-11-21)

### Fixed
- Empty sections no longer leave a stray heading in documents that do not start with a title

## 5.6.731 (2026-11-21)

### Fixed
- Security brief shows one line for known exploited CVEs not counted; the full list stays in the technical risks document
- Network health lists down LIFs in a table, once per cluster
- Source labels shortened, more space after tables

## 5.6.730 (2026-11-21)

### Fixed
- Dates in the estate tables shortened (23 Nov 2031) and table columns no longer cut a word in two

## 5.6.729 (2026-11-21)

### Added
- Drives counted once per cluster, with internal bays and external shelves shown apart
- Extra per-system detail read in the harvest and shown in the estate views
- Estate checks applied to every source

## 5.6.728 (2026-11-21)

### Added
- Measured object-tier size shown beside the capacity runway
- Capture comparison with the harvest written up and Active IQ upgrade lists checked against plan targets
- Schema watch counts populated fields over every stored value

## 5.6.727 (2026-11-21)

### Added
- Estate Insights is a standard deliverable: card N on the TAM tab, in Download All, and a Download button on its planner tab
- Every system, whichever source supplied it, passes one set of data checks before any view or document reads it; corrections and anything outside the rules are listed in Estate Insights
- Directly read systems are shown in the same tables as Active IQ systems, with the measures only Active IQ reports named per system; the separate vendor chapters are no longer appended to documents

## 5.6.726 (2026-11-21)

### Added
- Estate Insights tab: where each figure comes from, capacity runway with dates, what capacity is worth in money from your own price, hardware refresh by site, sustainability, and one view across Active IQ and directly read systems
- The same views are added to the Management Summary document

## 5.6.725 (2026-11-21)

### Added
- Drive estate table in the Cabling and Shelves document
- Directly read ONTAP systems give the same drive detail (roles, age, firmware, single-path drives)

## 5.6.724 (2026-11-21)

### Added
- Drive detail pass: roles, power-on age and firmware per drive are kept for each ONTAP system and shown in the system hardware section
- Disaster recovery partner is read as the MetroCluster partner cluster, not the HA partner
- Firmware read from the adapters is compared with Active IQ and logged
- Query file check test

## 5.6.723 (2026-11-21)

### Added
- Capture reads a refused field as child pieces, so component firmware (disks, shelves, bridges, switches) is captured

## 5.6.722 (2026-11-21)

### Added
- Discovery capture samples the second pass too, so a full discovery finishes in minutes

## 5.6.721 (2026-11-21)

### Added
- Progress lines while the per-system detail is read

## 5.6.720 (2026-11-21)

### Added
- Volume encryption text uses the counts Active IQ reports
- MetroCluster configuration type taken from Active IQ and shown beside each pair

## 5.6.719 (2026-11-21)

### Added
- Capture asks for the fields that only one implementing type of an interface has, at every depth
- Service processor and BMC firmware read from the system's own adapters where Active IQ gives no system firmware figure

## 5.6.718 (2026-11-21)

### Added
- Discovery capture reads a sample of the systems to learn which fields hold values; the weekly sweeps read every system for those fields

## 5.6.717 (2026-11-21)

### Added
- Capture reads the account in a few pages when a count check shows it holds what the watchlists hold
- Second pass reads only where systems of the other product types exist

## 5.6.716 (2026-11-21)

### Added
- Weekly discovery sweep: asks only for fields that gave values and for new or changed fields; full capture every 28 days

## 5.6.715 (2026-11-21)

### Added
- Risk documents carry Active IQ's own definition of each severity
- Documented error codes handled: retry on rate limit and timeout, new token on unauthenticated

## 5.6.714 (2026-11-21)

### Added
- Documentation check covers the prose pages: names, figures across pages, every example query
- Token card states the 90 day limit of a refresh chain

## 5.6.713 (2026-11-21)

### Added
- Content checks: findings and plans name the systems, releases and objects concerned
- Call pacing within the published request limit
- Documentation check that runs after every reference sweep
- Capture splits a request Active IQ refuses as too large

## 5.6.712 (2026-11-21)

### Fixed
- The raw capture removes an object field that Active IQ answers with null together with its whole selection, so the later sweeps are no longer refused (a leftover selection made every sweep after the first removal fail)

## 5.6.711 (2026-11-21)

### Added
- Reference updater reads the documentation sitemaps (new and changed pages found without reading every page, changed pages read first) and watches the Active IQ interface documentation
- Management Software tab in the Action Planner (TAM view): Unified Manager, Console agent and Data Infrastructure Insights registrations per cluster with versions and check-ins
- Active IQ interface facts (limits, tokens, errors, paging) written up and the token and acknowledgement screens state them
- Capacity notes rewritten with the measured explanation

## 5.6.710 (2026-11-21)

### Added
- Workload Analysis tab in the Action Planner (TAM view): what the storage is used for, cold data with no tiering, production volumes without snapshots or ARP, idle and busy volumes, cloud readiness and housekeeping, from the volume list the harvest already reads

## 5.6.709 (2026-11-21)

### Fixed
- The raw capture leaves out a field Active IQ declares non-nullable but answers with null (one such field emptied the whole workloads query), remembers it for later runs, and retries the call without it

## 5.6.708 (2026-11-21)

### Added
- Findings name the affected objects and link the related System Manager page when Active IQ gives them (run time only; the earlier risk query is used if the extra fields are refused)

## 5.6.707 (2026-11-21)

### Fixed
- Systems query back to its earlier field list: the added capacity field exceeded Active IQ field-count limit and made the harvest fall back to thinner tiers

## 5.6.706 (2026-11-21)

### Fixed
- Capacity in use is judged on the performance tier (Active IQ's own figure, usable capacity against use) in the harvest and in the direct read, so use no longer runs above usable capacity; the figure above it is shown as reported outside that tier
- Original ship date and age fall back to Active IQ's shipment date when the list field is empty or the age is missing or impossible
- A capture run left running by a stopped server is marked interrupted; the schema report prints the live capture state

## 5.6.705 (2026-11-21)

### Fixed
- The raw capture asks only for account queries the harvest does not already use and runs weekly, so the time goes to the per-system sweeps

## 5.6.704 (2026-11-21)

### Added
- The full capture records each finished account query, so a stopped or restarted run carries on with the next query instead of asking them all again

## 5.6.703 (2026-11-21)

### Added
- Each finished account query of the full capture prints a progress line (queries finished, watchlists with data, pages, calls), and the session-start report reads the capture state live instead of the weekly saved scan

## 5.6.702 (2026-11-21)

### Fixed
- The full capture no longer holds the database write lock while it waits for Active IQ: every stored page is committed at once, so dashboard requests no longer fail with a locked database

## 5.6.701 (2026-11-20)

### Fixed
- The warning that a harvest is incomplete no longer fires for the refused unfiltered query of accounts that are read per watchlist; only real watchlist failures count

## 5.6.700 (2026-11-20)

### Fixed
- Release checks no longer trip over reference files a running server is still writing

## 5.6.699 (2026-11-20)

### Fixed
- The account-level aggregates query, which always timed out, is skipped: the per-system sweeps already capture aggregates

## 5.6.698 (2026-11-20)

### Fixed
- An account-level query that Active IQ answers with no data is reported as such in the console and counted as answered, not as a failure

## 5.6.697 (2026-11-20)

### Fixed
- Account-level queries of the full capture: a value outside the accepted range is corrected, an argument the service insists on is added and remembered, a refused query is no longer repeated for every watchlist, and paged queries start with smaller pages

## 5.6.696 (2026-11-20)

### Added
- The full capture of published fields resumes where an earlier run stopped (finished steps are recorded), a run cut off by its time budget carries on after an hour, and the alias limit is searched by bisection and remembered

## 5.6.695 (2026-11-20)

### Fixed
- The full capture of published fields finds out how many aliases Active IQ accepts in one query and splits its requests to fit; a refused request counts as a failed sweep and is printed

## 5.6.694 (2026-11-20)

### Fixed
- The full capture of published fields now uses the same request arguments as the harvest (the first version got empty answers), reads the other product types in a second pass, stops early when nothing comes back, and may run up to three hours

## 5.6.693 (2026-11-20)

### Fixed
- The full capture of published fields prints every failed call, failed sweep and failed account query to the console, with the reason and a count of repeats, and every skip at start-up says why

## 5.6.692 (2026-11-20)

### Fixed
- Library copy refreshed; weekly library entry absorbed with no procedure change
- Documentation of the capture, the start-up behaviour and the packaging

## 5.6.691 (2026-11-20)

### Fixed
- Review queue closed after the weekly sweep

## 5.6.690 (2026-11-20)

### Added
- A restart with a recent harvest no longer starts a new full harvest: only the capture of published fields that is due is run, and the harvest waits for its normal interval

## 5.6.689 (2026-11-20)

### Fixed
- Packages the program needs now ship in the repository (vendor folder, pinned requirements file, macOS and Linux start script), so a fresh download runs without installing them
- The full capture of published fields sends smaller requests, waits longer between them and stops when the service refuses calls, with a cool-down before the next try
- Error pages from the service are logged as one short line
- New approved procedure for drive partitions owned by nodes of different clusters; review queue closed

## 5.6.688 (2026-11-20)

### Added
- Weekly scan of the published Active IQ schema: what changed, what the harvest does not read yet, and which gaps in the reports and deliverables the unread fields could fill; shown in Settings > Raw Capture and at the start of each development session

## 5.6.687 (2026-11-20)

### Added
- Settings > Raw Capture: browse everything captured from the Active IQ schema: a searchable, sortable list of systems and account-level queries, every stored field as an expandable tree, the history of each field's changes, and a JSON download per system (administrators only)

## 5.6.686 (2026-11-20)

### Added
- Documents show a rise or a fall in a number (+5, -4) with an up or down arrow and no colour, so a drop is no longer shown in red as if it were a problem; Better and Worse verdicts keep their colour
- Time Machine tables show the same arrows in the change columns
- Full capture of every field Active IQ publishes: after the harvest, once a day, AutoTAM keeps every field of the public Active IQ schema for systems and account-level queries in the database, changes only, for later decisions (docs/ACTIVEIQ_RAW_CAPTURE.md)

## 5.6.685 (2026-11-20)

### Fixed
- The console window title of the start script no longer shows garbled characters

## 5.6.684 (2026-11-20)

### Fixed
- Time Machine: clusters are counted the same way on both days, so the release table and the cluster measures add up (older snapshots without a cluster name counted every node as a cluster)

## 5.6.683 (2026-11-20)

### Fixed
- Time Machine: opening the tab shows the last 30 days at once instead of an empty page; a result left over from another scope is no longer shown

## 5.6.682 (2026-11-20)

### Fixed
- Time Machine: software releases are listed and counted per product (ONTAP, SANtricity OS, StorageGRID), not as one mixed list
- Time Machine: sorting by severity follows critical, high, medium, low, then best practice

## 5.6.681 (2026-11-20)

### Fixed
- Time Machine: measure tables share fixed column widths, show the worst changes first and can be limited to what changed; every table sorts by clicking a column heading (severity, name, date, numbers)
- Time Machine: the quick choices (30, 60, 90 days, 6 months, a year) set the start date and the headings follow it; a day with no snapshot says which earlier day is used
- Time Machine report download works from the Action Planner

## 5.6.680 (2026-11-20)

### Added
- Time Machine slide in the Management Summary, Executive Review and Success Plan Progress decks: the measures that moved since 90 days ago, worst first, with the count of new and no longer reporting clusters
- Time Machine ransomware-protection count compares only the clusters whose state is known on both days

## 5.6.679 (2026-11-20)

### Added
- Settings > Backup & Restore: back up the whole installation (database, accounts and settings, users, data folder) to one compressed file and restore it on a new install; also python server.py --backup and --restore
- Time Machine tells you to restart the server when it does not have the new routes

## 5.6.678 (2026-11-20)

### Added
- Time Machine reports new systems (with the day each was first seen) and systems that are gone (with the day each was last seen), and lists customers that came into or left the data separately

## 5.6.677 (2026-11-20)

### Fixed
- Security Posture Executive Brief: a footnote under the priority table is written once, not after every row

## 5.6.676 (2026-11-20)

### Added
- Time Machine in the Action Planner: compare a customer, subgroup or fleet with its state on an earlier day (risks, capacity, health, versions, lifecycle, firmware, licenses, per-cluster changes) with a Word report
- Each daily snapshot now also records the state of the system (capacity, health, firmware, lifecycle, licenses)

## 5.6.675 (2026-11-20)

### Fixed
- Progress table: three consecutive periods (last 30 days, 30 to 60, 60 to 90), each compared start to end over the same systems, so a change counts once
- Subgroups and saved filters are kept in the database; the settings files are mirrored to it and restored after a re-installation
- Fleet and watchlist scopes compare like for like

## 5.6.674 (2026-11-20)

### Fixed
- Progress table: a period the recorded history does not reach shows 'history too short' instead of repeating the oldest day
- Full snapshot history is kept: nothing is deleted
- Technical Risks and Security Advisories open with a What Needs Attention table
- Downloaded files name their use: Management, Working, Presentation or Data

## 5.6.673 (2026-11-20)

### Added
- Data protection wording: replication that Active IQ does not report is shown as not reported, not as zero in use, and zero-value lines are left out.
- Content checks and reference pack refresh.

## 5.6.672 (2026-11-20)

### Added
- Data protection wording: a cluster without replication is shown as information, not as a gap, risk or action; replication that is unhealthy is still reported.
- Decks: a Progress over 30, 60 and 90 days slide in the Management Summary, Executive Review and Success Plan Progress decks.
- Content checks and reference pack refresh.

## 5.6.671 (2026-11-20)

### Added
- Reference review: one procedure amended and one new procedure added from public documentation.
- Reference data pack rebuilt with this version.

## 5.6.670 (2026-11-20)

### Added
- Reference data now ships pre-updated with every version: the release routine rebuilds the bundled reference pack automatically when its contents changed.
- Settings > Data & Sync shows which reference data came with this version and when it was taken in.
- Content checks: the bundled pack is tested against the reference data on the development machine.

## 5.6.669 (2026-11-19)

### Fixed
- Reference refresh: latest drive firmware recorded for the WVAX and SCBPE models; review queue read and closed.

## 5.6.668 (2026-11-19)

### Fixed
- Overview capacity donut: the legend sits to the right of the ring, the centre text is centred on the ring and the legend labels are shorter, with the detail in the tooltips.

## 5.6.667 (2026-11-18)

### Fixed
- Documents: support case titles are one clean line with repeated list items shown once; Recent Activity in the handover brief is three tables (cases, upgrades grouped by release, field actions); a network speed such as 40/100G is no longer coloured as a score; wide tables keep every column at least as wide as its longest word, and the cluster switch table has seven columns.

## 5.6.666 (2026-11-18)

### Fixed
- Capacity: a node with no AutoSupport for over 90 days while the rest of its cluster reports (a replaced or removed node) is left out of the capacity totals and named under the Overview charts and in the capacity text of the documents; direct-collected systems are never left out.

## 5.6.665 (2026-11-18)

### Added
- Capacity check: systems that report no capacity (for example a Cloud Volumes ONTAP instance with no AutoSupport) and capacity readings older than 30 days are listed, in full, under the Overview charts and in the capacity text of the documents.

## 5.6.664 (2026-11-18)

### Added
- Capacity check: the Overview, the fleet summary and the documents reconcile the capacity Active IQ reports (used against raw and usable, logical against physical plus saved) and confirm the totals tally; systems whose own figures do not add up are named; the chart labels say what the over-usable segments are.
- Review queue: two public KB articles read, no rule written.

## 5.6.663 (2026-11-18)

### Fixed
- Capacity: nodes that report the same usable figure are no longer merged (that invented use above usable capacity); a cluster whose nodes each repeat the cluster's used figure is counted once; the capacity lines in the documents and decks say how much of the use above usable capacity is on FabricPool capacity tiers.

## 5.6.662 (2026-11-18)

### Fixed
- Capacity chart: the Overview donut and bar name the FabricPool capacity tier apart from other reported use above usable capacity; the data-reduction savings moved from the donut ring to its centre; the direct ONTAP read adds the capacity-tier size per cluster and the capacity document lists it.

## 5.6.661 (2026-11-18)

### Fixed
- Capacity figures: HA partners that report one shared capacity figure are counted once in the fleet total, the Overview chart and the per-customer free space; the Overview chart notes how much of the use above usable capacity sits on systems with FabricPool.

## 5.6.660 (2026-11-18)

### Fixed
- Capacity figures: the fleet total, the Overview chart, the capacity deck and the documents now count local use (usable capacity times Active IQ utilisation) and show the reported use above usable capacity apart; efficiency savings still use the reported physical figure.

## 5.6.659 (2026-11-18)

### Fixed
- Handover Brief: the direct-collection chapter is a brief (identity, support set-up, licences); the operational detail stays in the documents made for it.
- Executive Summary is the page or two it says it is: position, estate, decisions and a risk table; the Executive Review deck no longer repeats the value slide of the Management Summary.
- Overview capacity charts: used capacity above the usable capacity is shown as its own segment instead of leaving free space at zero.
- Procedure update: supported upgrade paths for mixed version clusters.

## 5.6.658 (2026-11-18)

### Added
- Procedure update: multi-admin verification now covers Cloud Volumes ONTAP roles.

## 5.6.657 (2026-11-18)

### Added
- Findings that do not apply are no longer mentioned: lines that only say nothing was found, sections with nothing under them and generic check lists are left out, and the chapters are numbered again.
- In a one-cluster scope every finding names the nodes it affects.
- Less repetition: the handover, service delivery, account plan and security posture documents list findings in a table and point to the document that holds the detail.
- A subgroup or watchlist now also scopes the Tracker tab.

## 5.6.656 (2026-11-18)

### Added
- Subgroups: paste serial numbers, system names, host names or cluster names into the subgroup editor; names that are not found stay in the box.
- System picker: customers, then clusters, then nodes, each level selectable on its own, with search, in the subgroup editor and the Technical Audit selector.
- A selected subgroup or watchlist now scopes the Action Planner, deliverables, decks, the overview health tile and the Systems Direct page.

## 5.6.655 (2026-11-17)

### Fixed
- Word documents: no blank page after the contents, headings stay with the line after them (including the back-to-contents link), and a section with a table no longer says it has nothing to report.

## 5.6.654 (2026-11-17)

### Fixed
- Decks: long runs of findings are set eight to a slide, continuation slides have even length, and hardening controls are shown whole.

## 5.6.653 (2026-11-17)

### Fixed
- Scorecard commands and advisory workarounds are shown whole, never cut with an ellipsis.
- Advisory system lists in plans use the Systems row; advisory, CVE and system lists are sorted.

## 5.6.652 (2026-11-17)

### Fixed
- Decks: slides carry every row; long lists continue on following slides instead of ending in 'and N more'.
- Documents and views list every system, cluster and node where lists were still capped.
- Capacity trend, AutoSupport issues and runway charts are laid out as sorted tables and lists; a total row always comes last.

## 5.6.651 (2026-11-17)

### Fixed
- System lists are written in full: planner selection lines, release-parity driver lists, hardening gaps and lapsed-contract lists no longer end in 'and N more'.
- Configuration findings name the nodes they affect, in the row and in the clusters table.
- Card headings that were cut with an ellipsis now show the whole title.
- Contract and lifecycle rows list lapsed systems first in red, then those ending within 90 days in amber, each tagged.

## 5.6.650 (2026-11-17)

### Added
- Operational Guidelines have a section on stopping or undoing a change: pausing and resuming an automated update, and the revert steps and limits from NetApp upgrade and revert pages.
- Change tickets name the pause, resume and cancel commands and the revert warning.

## 5.6.649 (2026-11-17)

### Added
- Systems read directly carry the end of limited support and the newest release on their own line, from the shipped reference.
- Demo data: consistent site, time zone, drive, controller firmware and upgrade dates; grids have their own node names.
- Reference check no longer reports StorageGRID appliance models as unknown platforms.

## 5.6.648 (2026-11-17)

### Fixed
- Scope count lines say how many StorageGRID nodes the grids list beyond the systems that report.
- The runbook says how long the AutoSupport case suppression lasts.
- A system with no contract data shows Not reported instead of Expired in the sales health summary.

## 5.6.647 (2026-11-17)

### Added
- Reference sweep: two new procedures and wording checks.

## 5.6.646 (2026-11-17)

### Added
- Reference data: more drive models and a newer firmware baseline.
- A new procedure and procedure wording checks.

## 5.6.645 (2026-11-17)

### Fixed
- Data protection coverage line now counts systems with SnapMirror or MetroCluster and shows the SnapMirror count on its own line.

## 5.6.644 (2026-11-15)

### Added
- Reference data: more drive models and newer controller firmware baselines.
- Procedure wording check.

## 5.6.643 (2026-11-15)

### Fixed
- A firmware advisory is no longer shown as not applicable in the Risks table or the plan window when the system is not passed in.
- Cabling observations name the module that both paths share and the modules the HA partner reaches the shelf through.

## 5.6.642 (2026-11-14)

### Added
- Two new procedures: the NVRAM12 module that may become unavailable during boot, and the HDD firmware update on StorageGRID appliances.
- The E-Series Data Assurance procedure cites the current page of the SANtricity documentation.
- One more knowledge base article reviewed.

## 5.6.641 (2026-11-14)

### Fixed
- In Word tables, a systems-affected column that holds long lists gets about 40% of the page width, so a list of dozens of systems no longer runs over several pages.

## 5.6.640 (2026-11-14)

### Fixed
- The fullest-node figure in the capacity headline leaves out E-Series arrays that are allocated in full to a StorageGRID grid, and compares unrounded values.

## 5.6.639 (2026-11-14)

### Fixed
- Word tables keep the first row with the header, and a short table stays whole on one page.
- The browser tab shows the AutoTAM icon.
- The capacity headline in the monthly decks and the capacity chapter gives the cluster figure and the fullest node with its name.

## 5.6.638 (2026-11-14)

### Fixed
- Direct reads of E-Series arrays and StorageGRID grids now fill the capacity, system type, version and topology fields the pages read, and ONTAP clusters carry the top-level data reduction ratio.
- Word tables keep the header row with the first row after it, and a row taller than half a page may split across pages instead of running off the bottom.
- The systems audit CSV keeps ISO dates, and the older document footnotes use their own marks so the direct-read marks keep one meaning.

## 5.6.637 (2026-11-14)

### Fixed
- A harvest that runs longer than Active IQ's access token lives now renews the token during the run and repeats a call that was refused, so the risk, case and reference reads at the end of a long harvest are no longer lost to a 401 answer.
- A harvest whose risk, case or reference queries failed keeps the previous harvest's findings for the systems that came back empty, names what it kept in Settings, and does not save the gap over the earlier data.
- Security advisories follow one rule for every system: NetApp's published affected-version ranges are matched against the installed release for a system read from Active IQ and for one read directly, and the advisories Active IQ raises are shown with them, so reports and documents carry the same counts in both modes.
- A development server started for checks no longer starts a harvest of its own.

## 5.6.636 (2026-11-14)

### Added
- Directly read ONTAP clusters now fill the system type, storage path, network port, SVM and interface, licence and aggregate views from the cluster's own inventory.
- A parity audit tool measures, per platform family, which fields the screens and documents read and which of them a directly read system leaves empty.
- The demo estate of directly read clusters carries the same inventory.

## 5.6.635 (2026-11-14)

### Added
- The systems audit CSV no longer gets a sentence added inside it.
- The printed As-Built section marks directly read systems and values and states the data basis of the printed scope.
- The Word cover, header and footer follow the scope of the document itself.
- A real-browser check of the downloads and the print window was added to the test suite.

## 5.6.634 (2026-11-13)

### Added
- The systems audit CSV now carries a Data Source column when the scope holds direct reads.

## 5.6.633 (2026-11-13)

### Added
- The customer advisory email now carries the direct read marks and footnote when it is compiled, so the text pasted into a mail client has them, and the printed As-Built section marks its tables and states the data basis.

## 5.6.632 (2026-11-13)

### Added
- Mixed-scope deck grids that show counts now say in the source line that the scope includes systems read directly, and the spreadsheet and CSV exports (as-built workbook, account report, customer portfolio) carry a Data Source column when the scope holds direct reads.

## 5.6.631 (2026-11-13)

### Added
- Grid slides in a deck for a scope made up only of systems read directly now say so in the source line when the grid shows counts rather than system names.

## 5.6.630 (2026-11-13)

### Added
- Documents and decks for a scope made up only of systems read directly now mark each system row as read directly, with the same footnote.

## 5.6.629 (2026-11-13)

### Added
- The first-page header of the Word documents now also says when the scope includes direct reads.

## 5.6.628 (2026-11-13)

### Added
- The running header of the Word documents now also says when the scope includes direct reads.

## 5.6.627 (2026-11-13)

### Added
- Every page of the Word documents now says in its footer when the scope includes values read directly from the systems.

## 5.6.626 (2026-11-13)

### Added
- Every Word document now states on its cover what was read directly from the systems themselves, with the legend for the marks used in its tables.

## 5.6.625 (2026-11-13)

### Added
- The Management Summary document now states on its cover what was read directly from the systems themselves, with the legend for the marks used in its tables.

## 5.6.624 (2026-11-13)

### Added
- The plain-text downloads now also mark directly read values in space-aligned tables, with the columns kept aligned and one footnote at the end.

## 5.6.623 (2026-11-13)

### Added
- The plain-text downloads now also mark directly read values in their column tables, with the columns kept aligned and one footnote at the end.

## 5.6.622 (2026-11-13)

### Added
- The Markdown and plain-text downloads now mark directly read values in their tables the same way as the Word documents, with one footnote at the end.

## 5.6.621 (2026-11-13)

### Added
- The monthly decks now also mark the timeline slide: an action that names a system read directly carries a dagger, and the source line says so.

## 5.6.620 (2026-11-13)

### Added
- The monthly decks now also mark the cover and the cabling diagram slides: the cover carries the data basis and a legend for the marks, and a diagram slide carries a dagger or double dagger by the system it shows, with its lead naming the direct read where Active IQ does not list the system.

## 5.6.619 (2026-11-13)

### Added
- The monthly decks now also mark the changes, plans, scorecard and two-column slides: figures that add up the scope carry a dagger when the scope holds a directly read system and a double dagger when a value was filled from a direct read. Figures only Active IQ supplies (cases, contracts, health score, downtime) are never marked.

## 5.6.618 (2026-11-13)

### Added
- The monthly decks now also mark their findings and decisions slides: a dagger where a directly read system is named and on a finding such a system carries, and a double dagger on a line about a value filled from a direct read, with a note in the slide source line. The tile and chart note now reads that the scope includes directly read systems.

## 5.6.617 (2026-11-13)

### Added
- The monthly decks now also mark tiles and charts that add up directly read systems: a dagger when the scope holds a system Active IQ does not list, a double dagger when a value was filled from a direct read, with a note in the source line of the slide.

## 5.6.616 (2026-11-13)

### Added
- Plain-text documents and the monthly decks now mark what was read directly in their tables, the same way the other documents do: a dagger on a system Active IQ does not list and a double dagger on a value the direct read supplied, with a note in the document or on the slide source line.

## 5.6.615 (2026-11-13)

### Added
- Documents that mix Active IQ and directly read systems now also mark, in the table cell that shows it, each value the direct read supplied: ransomware protection, SnapMirror, last reboot, service processor, shelves, cabling, switches, AutoSupport, automatic update, hardware dates and DR partner.

## 5.6.614 (2026-11-13)

### Added
- Documents that mix Active IQ and directly read systems now mark what was read directly inside the tables: a dagger on a system Active IQ does not list, a double dagger on a release or firmware value the direct read supplied, with one footnote.

## 5.6.613 (2026-11-13)

### Added
- Documents and decks now say where their figures come from: the Data basis line names systems read directly (and the values read directly where Active IQ had none), and a scope with no Active IQ says so.

## 5.6.612 (2026-11-13)

### Added
- Systems read both by Active IQ and directly: the direct read now fills only the values Active IQ leaves empty (release, last reboot, firmware, shelves, cabling, switches and similar), names each filled field, and adds the findings the system itself shows next to Active IQ's. Active IQ values are never replaced. A parity table for dark-site systems is in docs/DARK_SITE_PARITY.md.

## 5.6.611 (2026-11-13)

### Fixed
- Content checks on the Management Summary and the monthly decks: the capacity area now agrees with the capacity deck, the downtime line is worded once, and security-deck wording separates findings from advisories.

## 5.6.610 (2026-11-13)

### Fixed
- Content checks on advisory counts, contract counts and the monthly decks: security advisory figures now come from the advisories Active IQ reports for the systems it reads (the version-range table is used for demo data and directly read systems), advisory severity follows the finding, the executive deck shows the Active IQ health score, the operations deck names the same capacity runways as the capacity deck, and security-deck wording separates findings from advisories. A dev check reconciles the headline figures with the raw records.

## 5.6.609 (2026-11-13)

### Fixed
- Content checks on the headline counts of the Executive Summary against the stored data: the number of systems with critical or high findings now counts only systems that have such findings. A dev check reconciles the headline figures with the raw records.

## 5.6.608 (2026-11-13)

### Fixed
- Content checks on the monthly decks: no hedge wording remains, and a tile that exceeded the deck layout limit was corrected.

## 5.6.607 (2026-11-13)

### Fixed
- Content checks on the generated documents and decks: statements that restated an assumption or an absence the data cannot confirm were reworded or removed (the unplanned downtime tile now says none is reported by Active IQ, capacity growth is stated as an average, the dependencies heading no longer says assumptions). A dev scan for hedge language in generated documents was added.

## 5.6.606 (2026-11-13)

### Added
- The Cabling and Shelves port table now shows each port's role and link partner: shelf and module for SAS ports, switch and switch port for Ethernet ports (from the switch connections and CDP or LLDP neighbours), MetroCluster links, and the documented slot role where the data gives none; anything the system does not report shows as not reported. Procedures were added for ONTAP releases below the minimum recommended release, BMC firmware named in a NetApp bulletin, interfaces that are operationally down, NS224 shelf modules that are unavailable and E-Series Data Assurance on iSCSI volumes, and the procedure for release lines past the end of limited support now matches the current wording. Procedure coverage of the stored harvest is 100 percent.

## 5.6.605 (2026-11-13)

### Added
- Findings are reported only where Active IQ reports them or the system itself shows them. Release lines are called out of support only after NetApp's end of limited support has passed (Active IQ's date for the system, else the published date for the release line); generic advice, name-matched platform or switch notices and locally matched advisories are no longer added to systems that come from Active IQ; several informational direct-collection findings are now shown as data only.

## 5.6.604 (2026-11-13)

### Added
- Platform capacity-limit findings are now judged once per cluster against the shared platform maximum, the same basis as the capacity table, instead of one node at a time. A Fibre Channel port that is enabled but offline is now shown for information, since an uncabled port is offline by design.

## 5.6.603 (2026-11-13)

### Added
- Cabling and Shelves now follows NetApp's documented cluster configurations: single-node clusters (no HA partner, no cluster network), switchless two-node clusters, and switched clusters are told apart and described in the tab and the Word document, and a missing second cluster switch is drawn only where one switch is reported. Pictures of the flagged drawings are in the Word document and the deck. Systems read directly (dark site) are now judged by the same documented rules: SAS paths across each HA pair, internal-storage platforms, single controllers, cluster network ports and MetroCluster links. Port roles are cross-checked against the platform's documented slot assignments.

## 5.6.602 (2026-11-13)

### Fixed
- Cabling and Shelves now flags only what Active IQ reports (shelf and SAS cabling, HA interconnect, cluster network and switch cabling, MetroCluster links) and uses the collected cabling data to show where each issue is: the named adapters and shelves are marked in the drawing, a new cluster and switch cabling drawing shows node ports against switch ports, and the Word document and deck list only flagged issues. Findings that came from the data alone are observations. A representation guard and checks against the stored harvest keep the views and the data in step.

## 5.6.601 (2026-11-13)

### Fixed
- Cabling checks follow the documented NetApp cabling rules across the HA pair: a shelf one node reaches through one module is no longer called a single path when the partner reaches it through the other (noted for platforms with internal storage, a medium finding elsewhere); hardening controls are judged once per cluster instead of once per node.

## 5.6.600 (2026-11-13)

### Fixed
- Cabling deck: the issues slide now states each issue in a full sentence with the system it is on and the number of issues, instead of a clipped phrase.

## 5.6.599 (2026-11-13)

### Fixed
- Cabling diagram: long adapter names no longer overlap or run outside their boxes; adapters of a module stand in a column, long names and titles are shortened, and the drive bays of every shelf stay inside the shelf box.

## 5.6.598 (2026-11-13)

### Fixed
- Cabling diagram: the drive bays of large shelves (60 bays) now fit inside the shelf box.

## 5.6.597 (2026-11-13)

### Added
- Added a maintenance script that adds cabling data to a stored harvest without a full harvest.

## 5.6.596 (2026-11-13)

### Fixed
- Fixed: cabling data collected from Active IQ was left out of the stored harvest result, so the Cabling & Shelves tab stayed empty after a full harvest.

## 5.6.595 (2026-11-13)

### Added
- New procedure for clusters still managed through the older ONTAPI interface; reference data review.

## 5.6.594 (2026-11-13)

### Fixed
- Fixed: cabling and shelf data collected from Active IQ was dropped when the page built its system records, so the Cabling & Shelves tab stayed empty.

## 5.6.593 (2026-11-12)

### Fixed
- Cabling & Shelves deck: system names and first issues are no longer cut short on the issues slide, and the first action names one system.

## 5.6.592 (2026-11-12)

### Added
- Action Planner tab renamed Cabling & Shelves, with its own Word download.
- New document Cabling & Shelves (deliverable Q) and a Cabling & Shelves Review deck: issues to check first, per-system shelf chains, drive paths, failed drives and MetroCluster interconnects. Both are included in Download All and in the per-tab downloads.

## 5.6.591 (2026-11-12)

### Added
- Cabling tab: MetroCluster interconnects for directly read clusters, one row per interconnect adapter (who it reaches, type, state, mirroring, addresses) with the DR partner node, and checks for a link that is down, mirroring off, or a single adapter to a partner.

## 5.6.590 (2026-11-12)

### Added
- Cabling view for systems read directly from the cluster: the shelf chain behind each controller port, the cable between shelves and its state, read from the cluster's own REST API.
- Systems without Active IQ data now get the same Cabling tab, including single-path shelves, disconnected cables and offline storage ports.

## 5.6.589 (2026-11-12)

### Added
- Cabling: AutoSupport bundles now give the measured shelf chain behind each controller SAS channel, the cable between shelves, channel and phy error counters, and CDP or LLDP network neighbours.

## 5.6.588 (2026-11-12)

### Added
- Action Planner: new Cabling and Connectivity section, drawn per ONTAP node from controller ports, shelf module ports, drive paths, bays and failed drives that Active IQ reports, with single-path shelves and unconnected modules flagged.

## 5.6.587 (2026-11-12)

### Fixed
- Content checks.

## 5.6.586 (2026-11-12)

### Fixed
- Wording clean-up in documents
- Content checks

## 5.6.585 (2026-11-12)

### Fixed
- Wording and ordering clean-up in documents
- Content checks

## 5.6.584 (2026-11-11)

### Fixed
- Complete lists in documents, wording and matching clean-up
- Content checks

## 5.6.583 (2026-11-11)

### Fixed
- Wording and command clean-up in procedures, documents and decks
- Deliverables follow the selected customer
- Content checks

## 5.6.582 (2026-11-10)

### Fixed
- API audit of the Pure, E-Series and StorageGRID collectors against the vendors published definitions
- StorageGRID: certificate expiry is read from the certificate itself; E-Series: failure details no longer read a field that does not exist

## 5.6.581 (2026-11-10)

### Added
- Direct collection: add a system with only its address; the type, system name and cluster name are found automatically, the same system under two addresses is counted once, and other known management addresses are tried when one does not answer
- Direct collection: SVM management addresses are recognised and explained

## 5.6.580 (2026-11-10)

### Added
- Reference update: library sweep and procedure review completed; reference pack refreshed with the newly read knowledge-base articles

## 5.6.579 (2026-11-10)

### Fixed
- Active IQ shelf summary query no longer requests a field that Active IQ cannot return for every module (it caused partial errors on many pages); the module name is taken from the hardware model
- API reference audit accepts hyphenated property names; all public ONTAP REST endpoints and fields re-checked: clean

## 5.6.578 (2026-11-09)

### Added
- Server window colours its lines by kind (errors red, warnings yellow, saved green, harvest cyan, reference data magenta, direct collection blue, web requests grey) and keeps a plain copy in data/server_console.log

## 5.6.577 (2026-11-09)

### Fixed
- Fixed: a watchlist whose system list Active IQ answered with an empty block no longer ends in a NoneType error; the page is retried and, if it still fails, the log shows Active IQ's own message

## 5.6.576 (2026-11-09)

### Fixed
- Wording clean-up: a missing optional drive-qualification file is logged as information, not a warning, and says where the baselines come from

## 5.6.575 (2026-11-09)

### Added
- A harvest that is interrupted (restart, crash) now resumes: every completed Active IQ call is kept in a local resume folder (system temp folder, ARIA_RESUME_DIR to change, ARIA_HARVEST_RESUME=0 to switch off) and replayed on the next start when it is less than six hours old; a harvest that finishes clears it, so the next Refresh reads fresh data
- Harvest log shows resume progress, and the per-watchlist risk step reports progress every five watchlists; a failed direct-collection request now logs its reason

## 5.6.574 (2026-11-09)

### Added
- Two new E-Series procedures from NetApp's public documentation: controller battery not available or not optimal, and the drive failure with controller asserts (drive firmware update)

## 5.6.573 (2026-11-09)

### Fixed
- API reference audit of the ONTAP, E-Series and StorageGRID collectors: SNMP communities and automatic-update configuration read from the documented endpoints, service processor checks use the documented status values, E-Series controller labels and NVSRAM corrected

## 5.6.572 (2026-11-09)

### Added
- BIOS firmware for directly read systems is taken to be the version bundled with the installed ONTAP release, so it is current when the release is the newest on its line and behind otherwise

## 5.6.571 (2026-11-09)

### Added
- Systems read directly now carry hardware end-of-availability and end-of-support dates from the maintained reference table, so the lifecycle views and the end-of-availability finding work with no Active IQ
- Shelf module firmware, drive firmware and service processor firmware are read from the system and compared with the shipped baselines in the firmware currency views
- Shelf reads corrected to the documented fields (module type and field replaceable units); new checks for mixed shelf firmware and service processor state, image and update outcome

## 5.6.570 (2026-11-09)

### Added
- Dark-site parity: systems read directly are now written to the same history and reporting tables as other systems, so trends and what-changed work without Active IQ
- Direct records carry more of the standard fields (software version, last reboot, anti-ransomware, replication count, efficiency, AutoSupport state, capacity, service processor firmware)
- New checks read from the system itself: automatic update state, SNMP community names, TLS versions, login banner, service processor state

## 5.6.569 (2026-11-09)

### Fixed
- Fixed a double-counting risk in the new ASA r2 real-capacity pass: it queried the root ONTAPSystemCapacity once per node, which on a multi-node cluster could overstate raw/used/usable when summed into the cluster row if the API returns the whole cluster's total for each node's own systemKey (plausible: ASA platforms have no per-node-owned aggregates the way classic FAS/AFF do). It now queries once per ASA r2 cluster and divides by that cluster's node count, the same way the existing ONTAP cluster capacity is divided before being summed back by node.

## 5.6.568 (2026-11-09)

### Fixed
- Switches/MetroCluster/mirroring: Active IQ harvest now also reads Cluster.bridges (FC-to-SAS/ATTO FibreBridge inventory) and ONTAPSystem.drPartner/.partner (the real per-node MetroCluster DR partner and HA partner) -- both confirmed unused fields found by a live schema-gap check; a new bridge inventory section (Switch Validation tab and the three deliverables that already carry the switch inventory) and a DR/HA partner line in System Details.
- Direct ONTAP collection (Systems Direct) now reads the real MetroCluster status (/api/cluster/metrocluster with local/remote cluster, mode, real automatic-switchover and partner-reachable fields), the live metrocluster check run result (/api/cluster/metrocluster/diagnostics), MetroCluster-over-IP DR groups, FC-to-SAS bridges (/api/storage/bridges) and the real SyncMirror signal from each aggregate's own mirror state -- all previously uncollected or (for switches/bridges/MetroCluster) collected but never carried onto a direct-only system's record, so a direct-only customer got no switch inventory, no MetroCluster card and no SyncMirror signal at all despite the array already answering those calls.
- Fixed the ONTAP switch endpoint requesting a field name (software_version) that endpoint does not have, so a switch's running software version was silently never read in direct collection; also added role/network/RCF/SNMP/IP and a not-monitored finding.
- SyncMirror: isSyncMirror is read throughout DR & Replication Health and the Success Plan's dr_readiness objective, but nothing ever set it for Active IQ-sourced systems because Active IQ has no field anywhere for classic SyncMirror -- it now carries a real, confirmed signal for directly-collected systems, and the DR & Replication Health tab says plainly that Active IQ-only systems show 0 there because it is 'not reported', not 'confirmed absent'.
- Fixed E-Series usable capacity: it was set to the array's raw drive total (totalKiB), the same number the per-system panel already correctly labels 'raw capacity of all data drives', rather than the configured pools' own post-RAID/DDP usable capacity (allocatedKiB + freeKiB) -- understating utilization% and overstating runway for every E-Series system. The per-system panel now also shows the usable figure alongside raw.
- Fixed ASA r2 capacity: added the real per-system physical/logical/used capacity (the root ONTAPSystemCapacity query, which explicitly aggregates for 'ASA R2 or AFX' personas and was confirmed unused) in place of a LUN/namespace provisioned-size proxy that had no real 'used' figure at all, so every ASA r2 system on that fallback always showed 0% utilized.

## 5.6.567 (2026-11-09)

### Fixed
- Link check: refreshed verification dates for the portal links list.

## 5.6.566 (2026-11-09)

### Added
- The reference pack that ships with the program now also carries the curated reference tables, the reference updater baseline and the enrichment cache (version and CVE enrichment), so a new or offline installation starts with all reference data; the enrichment is loaded on start without replacing anything fetched on that machine

## 5.6.565 (2026-11-09)

### Added
- Procedures reviewed against the latest reference sweep: ARP/AI update, multi-admin verification and anti-ransomware now cover the ONTAP 9.20.1 changes; reference tables updated (ONTAP 9.20.1 highlights, MetroCluster 9.20.1 features, SnapCenter 6.2.3)

## 5.6.564 (2026-11-09)

### Added
- Reference library copy refreshed (platform and hardware firmware notes, security hardening); the currency check counts a reference file as current when its scanner has read the source and found nothing new

## 5.6.563 (2026-11-09)

### Fixed
- Renewing or re-creating an account token now clears its old connection notice and starts a sync at once; an overlapping sync is no longer reported as a connection failure, and warnings of accounts that no longer exist are not shown

## 5.6.562 (2026-11-08)

### Added
- Reference review: new hardware-issue KB articles read and recorded

## 5.6.561 (2026-11-08)

### Fixed
- A harvest now saves the systems, clusters, risks and cases to the cache as soon as they are assembled, before the per-system passes, when the account has no cache yet; the dashboard no longer waits for the whole pull
- A failed Active IQ sync (token rejected, no connection) no longer blocks the page: cached data is loaded and the header turns red (token) or orange (network) with the age of the cached data, so reports keep working while it is resolved

## 5.6.560 (2026-11-08)

### Fixed
- Saving an account again under a new id (for example after pasting a renewed token into a fresh row) now keeps its cached data; before, the cache was dropped and the interface stayed blank until a full pull finished

## 5.6.559 (2026-11-08)

### Added
- Active IQ automatic update status (service processor, drive and shelf firmware: customer notified, pending, not eligible) is read in its own optional harvest pass and shown in the Firmware Currency report
- Storage efficiency ratio breakdown (compaction, snapshots and clones, NAS, SAN, other) is read in its own optional pass and shown with the platform insights
- Both queries were checked against the live Active IQ API; a failure in either leaves the figures out and does not affect the rest of the harvest

## 5.6.558 (2026-11-08)

### Fixed
- Documents: a placeholder such as <svm> or <ip-address> in a command step is kept in the Word reports instead of being dropped
- Support case titles are tidied (spacing, arrows) and the help hint in procedure notes reads in full
- Wording: bug numbers and shorthand such as CP and DQP are written out; a heading no longer says Real Active IQ Data
- Decks: findings that differ only by a qualifier are one row; findings slides use the same wording

## 5.6.557 (2026-11-08)

### Added
- About this document: every download (Word, text, Markdown) and every presentation now opens with a paragraph on the first page that says what the document is for, who it is written for, what it contains and how to use it
- The audience and purpose rows of the document control table are replaced by that paragraph
- README wording updated

## 5.6.556 (2026-11-08)

### Added
- Procedures: SFP power findings now cover transmit as well as receive power, with the ranges NetApp lists; the E-Series drive firmware procedure matches the HDD firmware finding; the SANtricity upgrade procedure matches the controller-unresponsive finding; new procedure for a Service Processor with no network address (260 procedures).

## 5.6.555 (2026-11-08)

### Fixed
- Advisories, support cases, field actions and hardware lists in the documents no longer merge two systems that share a name (across customers or within one): the name is shown with the serial number when it is not unique in the scope.

## 5.6.554 (2026-11-08)

### Fixed
- Corrective actions in the documents: one upgrade action per target release (a finding with no published fix of its own joins the system upgrade instead of repeating it), a line-change action is one entry rather than one per installed release, stock advice (Apply the corrective action per NetApp advisory guidelines) now names the finding it belongs to, and a finding with no fixed release names the newest release AutoTAM knows instead of a release that contains the fix.
- The bulletin index page is no longer shown as a reference.
- A cluster on an out-of-support release line states that reason in the priority list.
- Systems are found by serial number first in the document builders; a name two systems share answers nothing instead of the wrong system.

## 5.6.553 (2026-11-08)

### Fixed
- Feature adoption lists use the proper names (Consistency Groups, File System Analytics, Deduplication, Quality of Service and so on) instead of Active IQ abbreviations.
- The service tier and the latest AutoSupport message type show in words instead of Active IQ codes (for example Active IQ Advisor, ONTAP regular).

## 5.6.552 (2026-11-08)

### Fixed
- Feature adoption lists (documents and the Customer Success tab): transport and interface counters that Active IQ includes in its most-used and least-used feature lists (tcp, restapi and similar) are left out, so the lists show only features a customer can adopt.

## 5.6.551 (2026-11-08)

### Fixed
- Harvest: the capacity split and the energy forecast are separate passes. Active IQ fails a whole watchlist when one system has no energy forecast, which also dropped the capacity split; now the capacity split is kept, and the forecast pass is skipped after three empty watchlists in a row instead of repeating the same error for every watchlist.

## 5.6.550 (2026-11-07)

### Fixed
- Plan window: opening a plan for a finding on a system whose name is shared with another system raised an error. The plan now finds its own system exactly (the system that holds that finding) and the acknowledgement row is skipped rather than failing.

## 5.6.549 (2026-11-07)

### Fixed
- Systems are now looked up by serial number first, and a system name shared by two systems answers nothing instead of the wrong system (risk-to-system lookup, action steps in the prioritized risks report, per-system fix lines). The Plan button no longer falls back to searching by finding id. New test tests/test_no_cross_system_lookup.py keeps the unsafe patterns out.

## 5.6.548 (2026-11-07)

### Fixed
- Remediation plan: the Plan button opened the plan of the first system that carries the same finding id, which could be another system or another customer. It now opens the plan of the finding and system it was clicked on.

## 5.6.547 (2026-11-07)

### Added
- Upgrade cards: each card now shows why the release is recommended, naming the findings it fixes, the fixed releases NetApp lists for each, and how the recommended release relates to them. The planning logic is unchanged from 5.6.545.

## 5.6.546 (2026-11-07)

### Fixed
- Upgrade plan: a finding whose fix is a hot-fix build (9.19.1P3HF1) is cleared only by that build or a later hot-fix build, never by the next plain P-release (9.19.1P4); the line minimum no longer replaces the hot fix as the target.

## 5.6.545 (2026-11-06)

### Fixed
- Upgrade list: a patch update on the same release line (9.16.1P13 to 9.16.1P16HF1) shows its update steps instead of "Upgrade Path Undetermined".
- Upgrade list: the nodes of one cluster that run the same release and share a target are one card, with the node names listed.
- Nodes of one cluster whose name differs only in letter case are grouped as one cluster (port topology strip, cluster selections).

## 5.6.544 (2026-11-06)

### Fixed
- Button colours: Save Configuration and other buttons made for the dark theme are readable in the light theme, the main blue buttons in the dark theme have enough contrast, and the orange node tabs for Pure arrays are readable on light. New check: tools/dev/btncontrast.py measures every visible button in both themes.

## 5.6.543 (2026-11-06)

### Fixed
- Reference data: the release list the program shows also includes the newest release the currency scan verified from NetApp's own pages, even before the documentation scraper lists it, and the shipped reference pack is rebuilt with it.

## 5.6.542 (2026-11-06)

### Fixed
- Reference data: ONTAP 9.20.1 is recorded as the latest release (release notes read from the new documentation site, derived tables rebuilt), the switch-support and BMC notices from the hardware issues index are recorded with one new BMC rule, and two procedures are updated for 9.20.1. The reference pack that ships with the program is rebuilt, and a program update now refreshes reference data that is older than the pack (data the machine harvested later is kept).

## 5.6.541 (2026-11-06)

### Fixed
- Upgrade targets: Cloud Volumes ONTAP on an out-of-support line is planned as a line change to 9.14.1 or later, since no hot fix is offered for those lines in the Console. ONTAP 9.13.1 is now treated as out of support (end of limited support 2026-06-30); the cut-off is one constant kept in step with the published dates.
- Reference data currency: a scan runs with every reference sweep and corrects what the evidence settles (the latest ONTAP release, latest patch per line, StorageGRID, SnapCenter and Trident versions, release-line support dates), and the fleet upgrade-plan check runs after it. New: tools/currency_scan.py.

## 5.6.540 (2026-11-06)

### Fixed
- Upgrade targets: a system on a release line that is long out of support (9.11.1 and older) is planned onto the lowest supported line that fixes its findings instead of a newer release of its own line; a system already on a hot-fix release is no longer offered the next plain P-release as an optional same-line update. The fleet check also reports an old line planned on itself.

## 5.6.539 (2026-11-05)

### Fixed
- Demo data: the curated example systems now go through the same release-line planning as live systems, so their upgrade targets include hot-fix releases where the findings need them. Reference refresh: two switch-software procedures updated for the current page, a new procedure for mixed-path storage configurations, and three switch-support notices recorded.

## 5.6.538 (2026-11-05)

### Fixed
- Demo (mock) data: the example systems now go through the same release-line planning as live systems, so a 9.15.1 example system is planned to the newest release of its own line instead of a fixed older figure on another line.

## 5.6.537 (2026-11-04)

### Fixed
- Upgrade targets: a system whose plan moves to another release line now gets the release that clears every finding on that line (a target that fixed one finding but not the others no longer appears), and a Low or Medium finding whose only fix is on another line no longer forces the move. The upgrade waves in the decks use the same target as the plan. New check: tools/dev/targetcheck.py (fleet) and tools/dev/relcheck2.py (documents).

## 5.6.536 (2026-11-04)

### Added
- Reference refresh: Trident 26.10.1 recorded, Cloud Volumes ONTAP 9.19.1 and hotfix notes, a new BMC known-issue rule, three new procedures (Cloud Volumes ONTAP limited support, FC adapter receive errors, SyncMirror Snapshot rotation). The curated-table status in Settings now clears as soon as the table file is updated.

## 5.6.535 (2026-11-02)

### Fixed
- End of Support table: the nodes of a StorageGRID grid, appliance controllers included, are one row per grid with the models counted (for example SG6060 x16), instead of one undated row per appliance.

## 5.6.534 (2026-11-02)

### Added
- Contracts & Lifecycle in the Action Planner now has an End of Support (EOSL) by Customer table: one row per cluster, grid or array with model, node count, end of availability, end of support and days left, with counts for past, within 12 months, 12 to 24 months and no date reported.

## 5.6.533 (2026-11-02)

### Fixed
- A StorageGRID appliance's storage controller, which Active IQ files as an E-Series system, is now counted and listed under StorageGRID only. The fleet summary no longer counts it as an E-Series array and again as a grid node, and the platform tables (power, drives) show it under StorageGRID. Its SANtricity findings and upgrade plan are unchanged. Standalone E-Series arrays are not affected.

## 5.6.532 (2026-11-02)

### Fixed
- Reference updater: a change made to the review list while a sweep runs (an item closed, a procedure gap that cleared) is no longer overwritten when the sweep saves. New procedure for MetroCluster DR mirroring down.

## 5.6.531 (2026-11-02)

### Added
- Reference refresh: three new procedures (E-Series volume reconfiguration, DS460C shelf firmware, CIFS machine account password), wider matching for BMC firmware findings, the library copy and the seed pack refreshed, and a test that the seed pack carries every procedure.

## 5.6.530 (2026-11-01)

### Fixed
- Corrective actions that cover several systems: the root cause line now names every listed system with the release it runs, instead of only the first.

## 5.6.529 (2026-11-01)

### Fixed
- Business Risk of an advisory upgrade card now states the exposure and its severity instead of repeating the upgrade recommendation.

## 5.6.528 (2026-11-01)

### Fixed
- Server: a browser that closes a connection before an answer is written (a reload) no longer prints a traceback in the server window.

## 5.6.527 (2026-11-01)

### Fixed
- Upgrade headings and procedures: a card heading, its "Upgrade to ..." option and the resolution line now name the same release when the plan's target on the system's own line is higher than the minimum fix. New check tools/dev/relcheck.py.

## 5.6.526 (2026-11-01)

### Added
- More readings of the history: an upgrade that was rolled back, several upgrades in a short time, a release that has not moved for years, the same finding appearing on many clusters in one week, and (with a direct StoragePerf connection) latency that rises without matching load or peaks at the same time each day. Each is worded as possibilities with what the data shows and what to confirm, and appears wherever the readings section already does.

## 5.6.525 (2026-11-01)

### Added
- New section What the History Suggests: patterns found in the history and current data (AutoSupport gone quiet, a step in a cluster's used capacity, and systems that look retired or forgotten), each worded as possibilities with what the data shows and what to confirm. It appears in the MSP Service Delivery Report, Account Handover Brief, Risk and Remediation Brief, Success Plan, Technical Solution Proposal, and the Management Summary document and deck.

## 5.6.524 (2026-11-01)

### Fixed
- Capacity-history conclusions in the lapsed-contract action and the capacity trend now name more than one possible reason.

## 5.6.523 (2026-11-01)

### Fixed
- Lapsed-contract action wording returned to its earlier form.

## 5.6.522 (2026-11-01)

### Fixed
- Wording of the lapsed-contract action now says what the capacity history shows and what it can mean.

## 5.6.521 (2026-11-01)

### Added
- Upgrade-path known issues can now name a range of target releases, with a new warning for upgrades to the releases where the HA interconnect RDMA connection can go down.

## 5.6.520 (2026-11-01)

### Added
- Firmware known-issue rules can now apply to every platform, and a new BMC rule warns that an update from 13.11P1 to 13.12 or later can fail.

## 5.6.519 (2026-11-01)

### Added
- Four new remediation procedures: spare disks on Cloud Volumes ONTAP, cluster HA not configured, excessive virus scanner time-outs, and SnapMirror Synchronous parallel-split latency, each written from public NetApp pages and checked against the command reference.

## 5.6.518 (2026-10-31)

### Fixed
- The demo StoragePerf data file is now part of the repository, so every workstation and fresh copy has the same demo performance data.

## 5.6.517 (2026-10-31)

### Added
- Support Case Pack: the symptom list now follows the platform of the chosen system, with 9 StorageGRID and 5 E-Series symptoms that list the Grid Manager or System Manager path to check, each tied to a public documentation page.

## 5.6.516 (2026-10-31)

### Fixed
- Support Case Pack lists firmware only for the drive models and shelf modules installed in the system, with installed against recommended.

## 5.6.515 (2026-10-31)

### Added
- The Support Case Pack moved from the sidebar to the Action Planner, under Operations & Health, and lists every system. It is not part of any Download All.

## 5.6.514 (2026-10-31)

### Added
- Support Case Pack now has its own entry in the sidebar, opening a dialog with a system filter, 26 common symptoms in groups, a details box and the format choice.
- Each symptom adds the matching ONTAP checks, with every command line checked against NetApp public pages.

## 5.6.513 (2026-10-31)

### Added
- Support Case Data Pack: choose a symptom (a LUN offline, or very high latency) and add details; the pack adds the matching checks and a latency trend with events from the measured data.

## 5.6.512 (2026-10-31)

### Added
- New deliverable on the Action Planner Deliverables page: Support Case Data Pack, one system, as Word or text, with the details NetApp support normally asks for when a case is opened.

## 5.6.511 (2026-10-31)

### Added
- Settings > StoragePerf shows a read-only coverage list: which of a customer's systems StoragePerf collects and which are not added yet.

## 5.6.510 (2026-10-31)

### Added
- Measured performance is used only where a direct connection to the customer is set up; file imports and switched-off connections are left out of figures, reports and decks.
- Development check of the performance pull against a mock fleet.

## 5.6.509 (2026-10-31)

### Added
- Latency and capacity trend lines measured on site now appear in the Word documents and in the Operations and Capacity decks when performance data is present.

## 5.6.508 (2026-10-31)

### Added
- Capacity runway comes from the measured growth rate when a fresh on-site performance snapshot matches the system; the source is printed with the number.
- The account health score counts performance headroom for customers that have on-site performance data.

## 5.6.507 (2026-10-31)

### Fixed
- The impact line of an upgrade finding names the same release as its steps and heading.

## 5.6.506 (2026-10-31)

### Fixed
- Every finding and document of a cluster now names the same upgrade release; the release is no longer taken from an earlier, other-line recommendation.
- A fix that NetApp lists only on another release line says so instead of asking for an upgrade of the installed line.
- Systems that send no AutoSupport are brought to the release that clears ONTAP-wide high and critical advisories.
- Release candidates are read as releases of their line.

## 5.6.505 (2026-10-31)

### Fixed
- Findings of every kind now use the same card layout and heading style in documents.

## 5.6.504 (2026-10-31)

### Fixed
- Upgrade recommendations on one release line now name the common release that fixes every issue on all systems of that line, in the heading and the body.
- Acronyms such as EOL/EOS keep their capitals in headings.

## 5.6.503 (2026-10-31)

### Fixed
- Wider check that a firmware version or another product's release is never read as the upgrade target.

## 5.6.502 (2026-10-31)

### Fixed
- A firmware fix (BIOS or BMC image) is no longer taken as the ONTAP upgrade target, which had produced releases such as 18.10 and 11.70.3.

## 5.6.501 (2026-10-29)

### Fixed
- The explanation of the dagger mark now stands directly under each table that uses it instead of once at the end of the document.

## 5.6.500 (2026-10-29)

### Added
- The weekly upkeep now drafts a procedure by itself when a finding links an ONTAP event page with a corrective action; the draft is approved only if every command in it is in NetApp's command reference.

## 5.6.499 (2026-10-29)

### Added
- Two new procedures: an HA interconnect link that is down, and software licenses that are about to expire; both written from public NetApp documentation and checked against it.
- The procedure check no longer reads "link on" as prose, and the coverage card says how many procedures have no command or menu path to check.

## 5.6.498 (2026-10-29)

### Fixed
- A very large fleet no longer stops a refresh: the browser copy of the systems falls back to a smaller copy when it is too large to store in one piece.

## 5.6.497 (2026-10-29)

### Fixed
- Wording and heading clean-up across the Word documents: consistent spelling, Title Case headings, tidier lists, counts and dates.
- Repeated and cut-off text in generated documents is repaired; long lists in the direct-system report are shorter.
- New text check for generated documents (tools/dev/textlint.py).

## 5.6.496 (2026-10-29)

### Added
- Hot-fix releases (for example 9.15.1P20HF1) are now read as releases: fixes and upgrade targets stay on the release line the system runs instead of jumping to a newer line

## 5.6.495 (2026-10-29)

### Added
- Refresh pressed while a harvest is already running now queues one more full scan right after it, so watchlists and systems added meanwhile are caught
- An account limited to chosen watchlists now reports watchlists that exist in Active IQ but are not in its list

## 5.6.494 (2026-10-29)

### Added
- Removing an account in Settings now also drops its stored data and warnings, so a removed account no longer appears in the harvest warnings or the fleet

## 5.6.493 (2026-10-29)

### Added
- Settings: expiry date field for a token, with a warning two weeks before it ends
- Connection check uses the saved date when the token list is not available

## 5.6.492 (2026-10-29)

### Added
- Active IQ accounts can use a personal access token (written pat:<token>) instead of a refresh token: no token exchange call, expiry check in the connection test
- Notes on the move of the Active IQ API from REST to GraphQL

## 5.6.491 (2026-10-28)

### Added
- Pure arrays: the rear panel of a controller now shows the connectors the array reports itself (ports, speed, link state), grouped by controller, instead of waiting for Active IQ
- Pure arrays: the port table is filled from the same direct read

## 5.6.490 (2026-10-28)

### Added
- ONTAP clusters: deeper analysis of what the cluster reports (licences, spare drives, drive firmware, inodes, snapshots, efficiency, ports, Fibre Channel, QoS, events), with findings
- FlashBlade: file-system snapshots, quotas, object access keys and bucket versioning, with findings
- New sections in the handover, capacity, security, protection and risk reports and in the Systems Direct tab
- Two new shipped procedures (switch monitoring, load-sharing mirror schedules)

## 5.6.489 (2026-10-28)

### Added
- Pure arrays: deeper analysis of what the array reports (host paths, SafeMode, snapshot freshness, space held, settings, network, busiest volumes), with findings
- New sections in the capacity, data protection, security, handover and risk reports and in the Systems Direct tab for Pure Storage arrays
- A read that failed is now recorded as not read, so nothing is claimed from it

## 5.6.488 (2026-10-28)

### Fixed
- Header chip: the known-exploited count is shown only once the fleet is loaded

## 5.6.487 (2026-10-28)

### Fixed
- Knowledge base: fleet-aware articles are now collected for multi-account installs

## 5.6.486 (2026-10-26)

### Fixed
- Deck wording follows the data origin: direct-only decks no longer name another source

## 5.6.485 (2026-10-26)

### Fixed
- System names in document headings keep their own capitalisation
- Recommendation check headings read in full (Minimum Version, 6 Months, Platform) with their acronyms in capitals

## 5.6.484 (2026-10-26)

### Fixed
- Heading capitalisation keeps more acronyms in capitals

## 5.6.483 (2026-10-26)

### Fixed
- Decks flag clusters on an out-of-support ONTAP line and keep upgrade targets on the cluster line
- Download dialog wording names Word, Excel and PowerPoint
- Installed base and renewal lists are tables

## 5.6.482 (2026-10-26)

### Added
- Systems on ONTAP 9.12.1 and older are flagged as out of support in the documents, with a procedure
- Configuration review chapter reads as a table under a heading
- Platform list in the plan summary is capped

## 5.6.481 (2026-10-26)

### Fixed
- Upgrade targets in procedures and finding texts stay on the release line the system runs
- Active IQ suggestion on a new release line is no longer named as the fix

## 5.6.480 (2026-10-26)

### Added
- Direct systems are added beside Active IQ records only when Active IQ does not list them
- Two new procedures and a library copy refresh

## 5.6.479 (2026-10-26)

### Added
- Decks: the footer names where the data came from (direct collection, Active IQ, or both).

## 5.6.478 (2026-10-26)

### Added
- Decks: a long target value fits under its label, a contract with two entitlements of the same end date is listed once, the capacity runway chart names its unit, and decision text keeps clear of the owner column.

## 5.6.477 (2026-10-26)

### Added
- Decks: the numbered badges on chart slides line up with their text.

## 5.6.476 (2026-10-25)

### Added
- Decks: the owner column wraps instead of touching the date column, capacity decisions name one system and count the rest, chart titles carry their unit, and milestone names read as one sentence.

## 5.6.475 (2026-10-25)

### Added
- Decks: decision lines are no longer cut off mid-phrase, and the plan milestone for the target shows its name only.

## 5.6.474 (2026-10-25)

### Added
- Word reports: the security fix headings in the runbooks and change tickets are short; the full description follows.

## 5.6.473 (2026-10-25)

### Added
- Word reports: the fastest-growing clusters line lists the ten largest instead of every cluster.

## 5.6.472 (2026-10-25)

### Added
- Word reports: issue headings in the Technical Risks report are short titles, site names keep their capitals, and a single gap is no longer written as "1 Gaps".

## 5.6.471 (2026-10-25)

### Added
- Word reports: headings in the Risk & Remediation Brief are tidied (capitals, configuration findings as entries, one chapter for the direct collection part), and finding text no longer breaks across lines.

## 5.6.470 (2026-10-25)

### Fixed
- Word reports: each procedure title is a heading and Steps is a label, in the procedures chapter.

## 5.6.469 (2026-10-24)

### Fixed
- The risk trend chart follows the selected customer: a slow answer for the previous customer is no longer drawn over the current one, and the history loads from memory so the chart updates at once.

## 5.6.468 (2026-10-24)

### Added
- The risk trend chart names the customer, watchlist or group it counts.

## 5.6.467 (2026-10-24)

### Fixed
- The risk trend chart on the overview works again: the history query asked for a column that snapshots do not have.

## 5.6.466 (2026-10-24)

### Fixed
- The risk trend chart on the overview now says why it cannot be drawn (not enough comparable days) instead of disappearing.

## 5.6.465 (2026-10-24)

### Added
- One more remediation procedure.

## 5.6.464 (2026-10-23)

### Fixed
- Data & Sync settings: the cards now sit side by side and the reference list scrolls inside its card instead of running off the page.

## 5.6.463 (2026-10-23)

### Added
- Documentation clean-up.

## 5.6.462 (2026-10-23)

### Fixed
- The dark site switch keeps you in Settings after it restarts the page.
- A new installation fills in its reference data from a pack shipped with the program.
- Dark site mode no longer starts background update jobs.

## 5.6.461 (2026-10-23)

### Added
- Dark site mode greys out the cards, views and tabs that need Active IQ; the rest of the screen is unchanged.
- Dark site mode can be tried in demo mode.

## 5.6.460 (2026-10-23)

### Fixed
- The dark site switch takes effect as soon as it is moved.

## 5.6.459 (2026-10-23)

### Fixed
- Dark site mode now also stops the Active IQ sync at start-up and on Refresh.

## 5.6.458 (2026-10-23)

### Fixed
- Dark site mode is a switch.

## 5.6.457 (2026-10-23)

### Added
- Dark site mode switch in Settings, and reports and screens built from directly read systems when Active IQ is not available.
- Content checks and layout clean-up.

## 5.6.456 (2026-10-23)

### Fixed
- The Systems Direct page follows the configured systems.

## 5.6.455 (2026-10-23)

### Added
- Every table of the Systems Direct page and its cards is sortable.

## 5.6.454 (2026-10-23)

### Added
- Sortable columns in the Systems Direct estate table.

## 5.6.453 (2026-10-23)

### Fixed
- Wording clean-up.

## 5.6.452 (2026-10-23)

### Added
- Pure Storage arrays read directly now appear, in orange, beside the NetApp systems in the Technical Audit, Support & Ops and Value & ROI tabs, only where a customer has them.
- Layout clean-up.

## 5.6.451 (2026-10-23)

### Added
- Further facts from direct collection appear in the reports and screens that suit them, only where a system gave them.
- New Systems Direct tab, shown once direct data exists.
- Content checks and layout clean-up.

## 5.6.450 (2026-10-23)

### Added
- Demo data for direct collection and Pure1: 22 Pure arrays (read directly, through Pure1, or both) and a direct read for most demo NetApp clusters, with unreachable and not-yet-read systems
- Pure library: advisory version ranges now stay with their product (FlashArray or FlashBlade), so a FlashBlade release is no longer matched against a FlashArray range
- Reports list an array that is read directly and also seen by Pure1 once

## 5.6.449 (2026-10-23)

### Fixed
- The sidebar logo and the README heading now say AutoTAM.

## 5.6.448 (2026-10-23)

### Added
- The product is now called AutoTAM: window and page titles, sign-in pages, documents, installer, shortcuts and desktop program names.
- Settings, accounts and data stay where they are: an install that kept its data in the earlier folder keeps using it, and the ARIA_* environment variables still work (AUTOTAM_* names are accepted too).
- The Add system form shows only the sign-in fields for the chosen type.

## 5.6.447 (2026-10-23)

### Added
- Direct collection keeps Pure Storage and NetApp apart: a vendor filter (All, Pure Storage, NetApp) on the Direct collection pane drives the table, the counts, collection and the reports.
- Each report is written in its vendor's own terms; with both vendors present it has a common overview and a separate part for each, and with one vendor it is that vendor's document alone.
- Direct reports state their own basis instead of the Active IQ note.

## 5.6.446 (2026-10-23)

### Added
- Direct collection reads Pure1: one source for the account returns every array it manages (model, version, open alerts, capacity), each shown as its own system in the reports.
- Systems can be added in the interface with their sign-in in the same form; the system is read straight after saving.
- The Direct collection pane loads itself when the page is reloaded with it open.

## 5.6.445 (2026-10-23)

### Added
- New Settings pane, Direct collection: read Pure Storage FlashArray and FlashBlade and NetApp ONTAP, E-Series and StorageGRID systems through their own APIs, read-only, off until a system is added.
- Systems added one by one or from a CSV, credentials kept on the server, certificate verify, pin or skip, scheduled and on-demand collection for large numbers of systems.
- Six reports from the collected data (summary, handover, risk and remediation, capacity, security, data protection), in each platform's own terms.

## 5.6.444 (2026-10-22)

### Added
- 6 new procedures for findings that had none (cluster network cabling and redundancy, RAID scrub options, interface group mode, takeover setting) and a corrected match for the drive firmware procedure; every command in them is checked against NetApp's command reference.

## 5.6.443 (2026-10-22)

### Fixed
- Port topology: nodes that Active IQ gives no name (their name is a serial number) are drawn as controller A or B by their place among the unnamed nodes of the same customer and model, instead of by the last digit of the serial number, which put most of them on controller B.

## 5.6.442 (2026-10-22)

### Fixed
- MetroCluster mediator procedure: requirements for the link and host, protocol choice and IPv6 support brought up to date with NetApp's documentation.

## 5.6.441 (2026-10-22)

### Added
- Plans and procedures: where NetApp publishes the fix only for customers with a Support account, the plan ends with a line pointing to NetApp's own page (taken from the link Active IQ gives with the finding), telling the reader to log in and read it; the documents keep that line.

## 5.6.440 (2026-10-22)

### Added
- 27 new procedures for findings that had none (directory services, MetroCluster, time service, hardware and firmware, storage and network configuration); every command in them is checked against NetApp's command reference.

## 5.6.439 (2026-10-21)

### Fixed
- Speed: while advisory data was still being fetched, the page re-processed the same answer every few seconds, clearing its caches and redrawing the view each time, which made every click slow. It now ignores answers that carry nothing new and stops waiting after three of them.

## 5.6.438 (2026-10-21)

### Fixed
- Port topology: a model with no drawing and no reported ports shows a short message instead of an empty black panel, and the captions no longer claim a standard layout is drawn.

## 5.6.437 (2026-10-21)

### Fixed
- Overview: the five summary cards sit in one row on a wide screen, and when the row wraps the last cards fill it instead of leaving empty space.

## 5.6.436 (2026-10-21)

### Fixed
- Procedures section: an upgrade procedure that is the same as the first one for the product is not written again; it says which release and system replace the first ones. The systems a procedure applies to are named once, in its table, and a long list of fixed findings ends with a count instead of an ellipsis.

## 5.6.435 (2026-10-21)

### Fixed
- Procedures section: the systems each procedure applies to are a table in Word, not lines separated by slashes; the Risk & Remediation Brief lists up to 60 systems per procedure and no longer points to itself for the rest.

## 5.6.434 (2026-10-21)

### Fixed
- The title and headings of the TAM plan document read Technical Account Plan, not Customer Success Plan; the Success Plans tab and the Success Plan Progress report keep their names, as they are the plans held in Active IQ.

## 5.6.433 (2026-10-21)

### Fixed
- Capacity breakdown: where the used capacity is above the usable capacity (an object-store tier counted in it) the bar shows Active IQ's utilization if it reports one, otherwise nothing, never a figure above 100%.

## 5.6.432 (2026-10-21)

### Fixed
- Success Plan Progress deck: the what-changed slide counts and names clusters, grids and arrays, not nodes.

## 5.6.431 (2026-10-21)

### Fixed
- Decks: the what-changed slide carries a footnote on how each measure is counted, and a long table no longer runs into the footer line.

## 5.6.430 (2026-10-21)

### Fixed
- Capacity runway: a system whose used capacity is above its usable capacity (an object-store tier counted in the used figure) shows no runway figure instead of 0 days, in the tables, decks, documents and the fleet runway card.
- Documentation: the runway and change scorecard rules are written down.

## 5.6.429 (2026-10-21)

### Fixed
- Change scorecard: ransomware protection is one row (systems with it on, of those reporting) instead of an on row and an off row that counted every change twice.
- Change scorecard: ransomware protection and lapsed contracts are counted once per cluster, grid or array, like the rest of the documents and decks.

## 5.6.428 (2026-10-21)

### Fixed
- Capacity breakdown: the utilization bar and percentage follow used divided by usable, the same figure the runway and the 90% limit use; a different figure reported by Active IQ is shown under the bar.

## 5.6.427 (2026-10-21)

### Fixed
- Capacity forecast header counts systems (clusters, grids, arrays) like the table below it, not nodes.
- Capacity breakdown: where the utilization Active IQ reports differs from used divided by usable by more than 15 points, the row says so and shows the used / usable figure.

## 5.6.426 (2026-10-21)

### Fixed
- Capacity runway card: the ceiling and used capacity now come from the same systems and the same used figure as the forecast chart, so the card no longer shows 0 days beside a chart far below the ceiling.

## 5.6.425 (2026-10-20)

### Fixed
- Documents: the grid and platform sections are written in full in one report each; the other reports carry a short summary with the most widespread findings and a pointer to it.
- Risk & Remediation Brief: the same grid finding across several grids is one entry with the grids listed under it.

## 5.6.424 (2026-10-20)

### Fixed
- Reports: text that repeated on every system is written once. The CLI runbooks carry a common upgrade and change block and a Security Fixes by CVE section; the change tickets point to the same CVE section; one-line notes replace repeated sentences in the Security Posture Brief and other reports.

## 5.6.423 (2026-10-20)

### Fixed
- Success Plan document: the steps that are the same in every objective are written once, ahead of the objectives, instead of repeated under each.

## 5.6.422 (2026-10-20)

### Fixed
- Success Plan for a scope of several customers: named for the scope, and only plans adopted for customers in the scope count as already adopted.

## 5.6.421 (2026-10-20)

### Fixed
- TAM Recommendations for a scope of several customers: each customer shown with its own figures instead of every check repeated for every customer of the account.

## 5.6.420 (2026-10-20)

### Fixed
- Customer Success scorecard counts systems, not nodes: each check passes for a cluster, grid or array when every node it applies to passes, and the failing systems are listed once under their own name.

## 5.6.419 (2026-10-20)

### Fixed
- Systems tab and Customer Success tab: counts of systems, data protection, protocols, end of support and expiring contracts are now per cluster, grid or array, matching the Support Contract Summary.

## 5.6.418 (2026-10-20)

### Fixed
- Support Contract Summary: counted once per cluster, grid or array and classified like the documents, so expired contracts are no longer shown as active.

## 5.6.417 (2026-10-20)

### Added
- Reference data refreshed: two more known-issue checks for BMC firmware and the review record updated.

## 5.6.416 (2026-10-20)

### Added
- Reference update file: export everything ARIA holds that does not come from Active IQ as one file, and import it on another ARIA, from Settings > Data & Sync.

## 5.6.415 (2026-10-20)

### Added
- Reference data refreshed: newer BMC firmware baselines, drive firmware models, and the reference library copy.

## 5.6.414 (2026-10-20)

### Added
- Success Plans are now written to Active IQ by the server using the saved token of the account that owns the customer, so no token has to be saved in the browser.

## 5.6.413 (2026-10-20)

### Fixed
- Adopting a Success Plan without a saved refresh token now explains that the token is kept per browser address and stops before anything is attempted.

## 5.6.412 (2026-10-20)

### Fixed
- Decks: speaker notes now sit in the notes box of the notes page, not as a strip across the top.

## 5.6.411 (2026-10-20)

### Added
- Consolidation: the Executive Risk Assessment, QBR Pack, Customer Health Report and Customer Value Report are retired; the sections only they carried are now in the MSP Service Delivery Report, the Risk & Remediation Brief and the Technical Solution Proposal, and the Management Summary covers the leadership view.

## 5.6.410 (2026-10-20)

### Added
- Consolidation: the Customer Value Report is folded into the Management Summary, and the Executive Risk Assessment, QBR Pack and Customer Health Report are detail reports available on request, no longer part of Download All.

## 5.6.409 (2026-10-20)

### Added
- New: Management Summary, one Word document of about two pages and one PowerPoint deck of about six slides for leadership, written from the same model as each other. Both are in Download All.

## 5.6.408 (2026-10-20)

### Fixed
- Reference data refresh; Security Review deck shows the published name of each known exploited vulnerability.

## 5.6.407 (2026-10-20)

### Fixed
- Security Review deck: known exploited vulnerabilities show the name of the vulnerability where it is known, falling back to the advisory title.

## 5.6.406 (2026-10-20)

### Fixed
- Security Review deck: known exploited vulnerabilities now show the NetApp product and release, and the ransomware flag is read correctly.

## 5.6.405 (2026-10-20)

### Added
- New: Capacity and Efficiency Review PowerPoint deck. All monthly call decks are now included in Download All.

## 5.6.404 (2026-10-20)

### Added
- New: Operations Review and Security Review PowerPoint decks for the monthly call, beside the Executive Review and Success Plan Progress decks.

## 5.6.403 (2026-10-20)

### Added
- New: PowerPoint decks for the monthly call (Executive Review and Success Plan Progress) on the Deliverables page, built from the same figures as the documents, with speaker notes.

## 5.6.402 (2026-10-20)

### Added
- More step-by-step procedures from NetApp documentation
- Reference review items closed

## 5.6.401 (2026-10-19)

### Fixed
- Word documents: the contents list of a document in its authored order lists the chapters only, not every system or issue heading under them; names of clusters and grids in headings keep their case, and acronyms of three or four letters (SAS, NTP) are no longer lowered.
- New checks for the contents list: no entry cut with an ellipsis, and no list longer than 60 entries.

## 5.6.400 (2026-10-19)

### Fixed
- Word documents: the contents list follows the document. A document whose chapters are numbered in order (or that has Part banners, or is a run of systems, tickets or templates) keeps its authored order and has a flat contents list with the chapter numbers; the runbooks and change tickets no longer start with their closing sections; Part B of the success plan numbers every section B1, B2 and so on.
- Word documents: Part A. The Plan, StoragePerf and system names in headings keep their intended case; new checks confirm the contents order and the grouping for every document.

## 5.6.399 (2026-10-19)

### Fixed
- Documents no longer say that data is harvested: progress and plan texts read "from the latest Active IQ data" or "after the next Active IQ update", and a pointer to a screen (a tab, a card, the Action Planner, a deliverable letter) now names the report that holds the same list.
- Customer Success Plan: each objective starts with its own heading, and sub-headings in every Word document have a tinted band, a thicker bar and larger navy type so they stand out.

## 5.6.398 (2026-10-19)

### Fixed
- Word documents: one numbering for chapters in every document (banner sections and added blocks included, no numbers below chapter level); documents numbered in order keep their authored order instead of being re-sorted by topic; a heading that was a sentence keeps its first words with the rest under it; three or more Label: value lines are a table; double spaces and double full stops are removed; the score card shows Hold at X where a target is already met.
- Upgrade targets stay on the release line the system runs: when no newer release of the line is known the target is Up to Date, and Active IQ's suggestion of a new line is shown as optional.
- New layout checks for the Word documents (tools/dev/wordlint.py, run by tools/dev/wordcheck.py and by the test suite with ARIA_WORD_TESTS=1): every deliverable and planner section for ten customers was generated and checked.

## 5.6.397 (2026-10-19)

### Fixed
- Technical Audit: a finding whose own advisory shows it does not apply to the system (for example a baseboard controller advisory on a system running only the ONTAP software) is no longer listed as a risk; the header says how many were not listed, as the documents already did.

## 5.6.396 (2026-10-19)

### Fixed
- Wording clean-up.

## 5.6.395 (2026-10-19)

### Fixed
- SnapMirror Health lists only replication findings: the MetroCluster and cluster peering rows, which are not SnapMirror, are no longer in it (the intercluster LIF check stays in the Configuration Review).
- Word formatting made consistent: runs of Label: value lines are tables whatever the label length, the configuration review in plain-text documents is a table like the others, list items no longer chain to the next block and leave a gap at the foot of a page, and a running header names a section only where sections start on their own page.
- A section with nothing under it says so instead of showing a heading alone; the wording filter removes the sentence it targets, not the whole recommendation; a watchlist or group scope is named by its name; two titles the Word builder could not style are reworded.

## 5.6.394 (2026-10-19)

### Fixed
- Word documents: a sub-heading that follows another section's heading rule (the 30-day view in the quarterly review pack) is a heading like its sibling instead of plain capitals, and the trend figures under it are a table.
- Word documents: host names and serial numbers in capitals before a colon keep their case instead of being re-cased; the generic hardening reference has a short heading with its explanation underneath.

## 5.6.393 (2026-10-18)

### Fixed
- Word documents: the document control table is on the title page, above the contents, in every deliverable and every Action Planner export. It had been placed last in some documents, because the Word builder sorts sections by topic and the control block matched none.
- The Action Planner Word exports (risks, advisories, OS upgrades, recommendations, support cases, firmware and the generic views) and the advisory email now carry the same document control table.

## 5.6.392 (2026-10-18)

### Added
- Health and Lifecycle Report, Customer Value Report, Configuration Review, Executive Summary, Operational Guidelines, Site Logistics and Switch Validation now open with a document control table (customer, date, preparer, audience, purpose, scope, data basis).
- The Health and Lifecycle Report and the Configuration Review number their chapters in sequence: no lettered insertions, no unnumbered blocks, no missing number. The Customer Value Report continues its slides with the progress and what-changed blocks.

## 5.6.391 (2026-10-18)

### Added
- New Plan Tracking tab in the Action Planner: what is late or due in 14 days across the adopted plans, which systems moved in the last 30 days, the health of each plan and the systems to fix next, with a download of the Success Plan Progress Report.
- The Prioritized Risks, Security Advisories, OS Upgrade Roadmap and TAM Recommendations reports now open with a summary table before the detail.
- OS Upgrade Roadmap: the current release of a cluster is read from its own entry, so it no longer shows as unknown.
- Every deliverable and Action Planner section was generated as Word and checked: each opens, has its headings and the contents list where it is long. The check is in tools/dev/wordcheck.py.

## 5.6.390 (2026-10-18)

### Added
- New Success Plan Progress Report deliverable for the plan review: every adopted plan against its baseline and target, a trend, milestones and what is late, progress by system, what changed in 30 days, and what the next period needs. Adopted plans now keep one data point a day for the trend.
- Every document now opens with a document control block (customer, date, preparer, audience, purpose, scope, data basis), and shows the decisions its readers act on, with shorter system lists.
- Document structure: the numbered sections of the executive risk assessment, technical proposal, risk and remediation brief, sales proposal, QBR, service report and handover brief are chapters of their own in Word instead of sitting under the decisions block; section numbers run in sequence.

## 5.6.389 (2026-10-18)

### Fixed
- Customer Success Plan: the opening sentence and the customer line read correctly when the scope is the whole estate.

## 5.6.388 (2026-10-18)

### Added
- Customer Success Plan document restructured the way a TAM delivers it: document control, executive summary with a baseline-and-target scorecard, customer and environment profile, success objectives with measures, milestones and dated actions, risk register, 90-day roadmap, engagement model and governance, then the supporting evidence as Part B.
- Adopted Success Plans track each covered system: remediated, still affected, newly affected or gone from the data, with the date a system was first seen remediated. The dated progress note written to Active IQ names the systems that moved.
- New Success Plan Progress card on the Technical Audit tab shows, for the selected systems, where each stands under every adopted plan next to the plan's own progress; the same table is in the Customer Success Plan document.

## 5.6.387 (2026-10-18)

### Added
- Executive Risk Assessment: the security fix floor states that there is no single fleet-wide target release and shows the stepped route (supported hops only) for systems more than one hop from their fix.

## 5.6.386 (2026-10-18)

### Fixed
- Executive Risk Assessment: lapsed support contracts have their own section, separate from the AutoSupport issues, and the other documents keep the two apart with a blank line before each block.
- An upgrade plan no longer stops below the release that clears the findings it is made for, so the runbooks and the findings name the same target release.
- Demo data: each platform runs a release it supports, with a newer target; cached demo data is never shown outside demo mode.

## 5.6.385 (2026-10-18)

### Added
- Thirty-one more remediation procedures (199 in total), each written from NetApp's public documentation and checked against the ONTAP command reference and the pages they cite: BIOS updates, PCI Express errors, cloud backup, cluster ports and LIFs, NVDIMM health, spare drives, switches in limited support, MetroCluster IP ISL speed, shelf module firmware, bypassed drives and degraded SAS ports, NTP offset, takeover states, Brocade firmware, the FPolicy send buffer, Cloud Volumes ONTAP licences, netgroup files, FlexCache write-back, FC queue depth, correctable memory errors, chassis temperature, onboard key manager keys, HA interconnect links, low memory, volume count limits, NFS clients on several LIFs, E-Series Data Assurance and StorageGRID with few Storage Nodes. Findings fixed by firmware, a drive firmware update or an ONTAP upgrade use the matching procedure. Every kind of finding in the large test fleet now has a procedure (100% of 33,693 findings).
- Drive firmware baselines: nine TA15E drive models are recorded at NA04.

## 5.6.384 (2026-10-18)

### Added
- Thirteen StorageGRID procedures (168 in total), written from NetApp's StorageGRID documentation with every menu path checked against the pages they cite: buckets without versioning, no S3 Object Lock, a single Admin Node or Gateway Node, a single-site grid, single-copy ILM rules, unbalanced site capacity, an ending or ended software support term, mixed node versions, nodes not reporting AutoSupport, systems missing from the grid topology, an expired management interface certificate and DNS redundancy. Findings about a limited-support release use the StorageGRID upgrade procedure. StorageGRID coverage of the large test fleet rises from 59% to 95%; the overall figure is 99.7%.

## 5.6.383 (2026-10-18)

### Added
- Eighteen more remediation procedures (155 in total), each written from NetApp's public documentation and checked command by command against the ONTAP command reference: automatic firmware updates, licences after a controller replacement, IOM6 shelf modules, a weak SSH MAC algorithm, SFP receive power, the MetroCluster SSD latency check, S3 LIFs for FabricPool, aggregates that are nearly full, a root volume that is too small, connection group thresholds, UTF-8 volumes with emoji in file names, shelf components in a non-normal state, E-Series DE460C population, maximum directory size, the ARP/AI package, disconnected FC target ports, SAS stacks on one path and a single cluster LIF. Findings about SP and BMC firmware (including the thermal policy) use the firmware procedure, and findings that are fixed by an ONTAP upgrade (exposure to a bug, withdrawn or unsupported releases, MetroCluster switchover resilience, FlexCache expansion) use the upgrade procedure. Coverage of the large test fleet is 99.5%.

## 5.6.382 (2026-10-18)

### Added
- Twenty-one more remediation procedures (137 in total), each written from NetApp's public documentation and checked command by command against the ONTAP command reference: drive assignment and population of DS460C shelves, shelf module firmware, cluster switch end of availability, ISL links and switch software, service processor firmware and certificates, Vscan servers, LDAP signing and sealing, boot image mismatch, SyncMirror resynchronisation, Unified Manager upgrades, SAS stack depth and cabling, Titanium power supplies, LUN reporting nodes, the FPolicy settings for Varonis, compression after a migration, drive renewal limits and false NVRAM messages. Findings whose corrective action is an upgrade (pre-release releases, node shutdown, Intel NIC bugs) share the upgrade group. Coverage of the large test fleet is 99.2%.

## 5.6.381 (2026-10-18)

### Fixed
- The Automatic upkeep card (Settings > Data & Sync) now reaches the server: its status and Run now calls were sent to a path the server did not handle, so the button reported that the job could not be started. Restart ARIA to pick this up.

## 5.6.380 (2026-10-18)

### Added
- Automatic upkeep, built into ARIA (tools/upkeep.py): once a week, with no AI and nothing to start by hand, ARIA runs a full sweep of every reference source, approves the procedure drafts that pass every automatic check, verifies every command and menu path of the procedures against NetApp's documentation and checks its list of verified links. The server looks every 6 hours and runs the job when it is due, so a machine that was off catches up; upkeepEnabled and upkeepIntervalHours in aiq_config.json. A link that is no longer published becomes a review item that names where it is still used.
- Settings > Data & Sync has an Automatic upkeep card with the result of the last run, step by step, and a Run now button.

## 5.6.379 (2026-10-18)

### Added
- The maintenance routine now includes a weekly link check.

## 5.6.378 (2026-10-18)

### Fixed
- Reference links: a list of verified NetApp addresses, used when links are placed in steps and documents, with a checker tool in tools/dev that the maintenance routine runs weekly.
- Download steps use the verified addresses; other steps point to NetApp's public documentation.
- The checker tool re-checks the list against NetApp's public pages; --discover adds new addresses.

## 5.6.377 (2026-10-18)

### Fixed
- Remediation steps: download and case wording made neutral; the remediation panel links point to NetApp's public documentation.
- Filters for generated documents, the library sync and the commit checks tightened.
- The disk qualification package tool no longer has a download option; it reads the package file placed in the data folder. The unused bug-search stub was reduced to an empty function.

## 5.6.376 (2026-10-18)

### Added
- Twenty-one more remediation procedures (116 in total), each written from NetApp's public documentation and checked command by command against the ONTAP command reference: FabricPool cloud latency, drive firmware updates, adapter in an unsupported slot, end-of-support hardware, SMB logins blocked after wrong passwords, HDDs over six years, FlexGroup space and inodes, intercluster LIFs per node, deduplication change log full, cluster switch monitoring, MetroCluster check not ok, default name mapping, cluster switch port mismatch, MetroCluster IP without a mediator, a single Vscan server, failed drives, SSD rated life, cluster LIFs sharing a port, snapshot create failures, and the object store server certificate. Findings whose corrective action is an ONTAP upgrade (automatic updates, memory leak, unexpected reboots, NVDIMM battery) share the advisory upgrade group, so one upgrade closes them all. Coverage of the large test fleet is 98.7%.
- Four procedures added in the previous release duplicated ones that already existed (thin provisioning, aggregate deduplication, broadcast domain with one port, LUN volume with a junction path); the duplicates are removed.
- The SnapMirror update failure procedure now matches the finding's title, and StorageGRID vulnerability findings whose detail is empty now get the StorageGRID upgrade procedure.
- Drive firmware baselines moved to the revisions NetApp's public knowledge base articles name (NA04, NA53, NA57).
- Library: two source pages that had moved were replaced (MetroCluster Tiebreaker, disaster recovery), the Tiebreaker release notes joined the watch, the review queue was worked and the library copy that ships with ARIA is current.

## 5.6.375 (2026-10-18)

### Added
- Six more remediation procedures, each written from NetApp's public documentation and checked command by command against the ONTAP command reference: misaligned LUN I/O, thin provisioning off, aggregate-level deduplication off, LUN volumes with a junction path, volume location database out of sync, and a broadcast domain with one port (99 in total).
- Platform coverage: the hardware documentation harvest now reads every system NetApp documents, including AFF C80, AFF A200, FAS2600, all ASA r2 systems (A1K, A20, A30, A50, A70, A90, C30) and the earlier ASA systems, and it names any documentation directory it does not know yet. The current-platform reference has an ASA r2 group.
- AFX model codes are shown by their marketing name like the other platforms.
- The reference updater now also watches the pages of AFX, ASA r2, E-Series and SANtricity, Element, ONTAP Select, switches, Unified Manager, Data Infrastructure Insights, Workflow Automation, the NetApp Console, Amazon FSx for NetApp ONTAP, Azure NetApp Files and Keystone, so a release of any NetApp product line reaches the review queue.

## 5.6.374 (2026-10-18)

### Fixed
- Security Advisories report, Mitigation and affected systems: each severity is one table instead of a run of bold lines. One row per advisory (or group of advisories that share a mitigation): the advisory, its CVEs, the release that fixes it, the release at which every finding on the system is clear, any other mitigation, and the systems. The two releases are separate columns, so 'at least 9.11.1P17' and 'all findings clear at 9.15.1P20' are no longer mixed in one sentence that said 'this system' for several systems.
- A set of systems that most rows share is written once above the table, and the rows say 'the same 8 systems'. Columns of system names get more width, and a column of advisory ids is wide enough to keep an id on one line.

## 5.6.373 (2026-10-18)

### Added
- More charts in the documents that had none: the change tickets (tickets by priority, corrective actions by how disruptive they are, the longest estimated change windows), the runbooks and procedure sections (the clusters each procedure applies to), the sales proposal (warranty status, support contracts by end date, hardware end of support), the operational guidelines (actions by horizon and by how disruptive, clusters to upgrade by the release they run), the TAM recommendations (score of every check, worst first), the OS upgrade roadmap (upgrade path length and target release), the support cases report (open cases by severity and by age) and the firmware report (currency of each component as a share of its own total).
- Colour follows meaning in the new charts: non-disruptive is green, disruptive but data-safe amber, destructive or disruptive red; expired is red, expiring within 30 days orange, within 90 days amber. A chart whose bars are all equal, or that compares different units on one scale, is not drawn.
- Columns of a timeline with few dates are no wider than 64 pixels; the summary tables the new charts are drawn from are added to the change tickets, the procedures section, the sales proposal and the operational guidelines.

## 5.6.372 (2026-10-18)

### Added
- The before and after table (open findings now, and after the recommended upgrades, by severity) is in the Technical Risks and OS Upgrade Roadmap Word reports, the Security Advisories report (security findings only) and every document that reports on a period: Customer Health, Executive Risk Assessment, Handover Brief, MSP report, QBR pack, Success Plan, Risk & Remediation Brief and Security Posture Brief. The numbers come from one calculation, so they agree between documents of the same scope.
- Chart labels are written in full: the label column widens to the longest label (up to 300 pixels) and a long finding name wraps onto two or three lines instead of being cut off with an ellipsis.

## 5.6.371 (2026-10-18)

### Added
- Before and after in the Word documents: the Executive Summary shows the open findings now and after the recommended upgrades (a table and a pair of bars per severity). A finding counts as cleared only where NetApp publishes a release that fixes it and the recommended upgrade reaches that release; findings with no published fix and configuration, hardware and lifecycle findings stay open.
- A before and after chart of capacity used now and in 3 months as Active IQ forecasts it (the fullest systems first, a line between the two points and the change in points, red where the forecast reaches 85%), on an axis zoomed to where the values are.
- Change tickets now separate the findings an upgrade closes (NetApp publishes a fixed release) from those it only moves past (no published fixed release), so a ticket no longer claims to close a finding that has no stated fix.
- A short lead-in paragraph stays on the same page as the table or chart it introduces.

## 5.6.370 (2026-10-18)

### Added
- Contract and support end timeline in the Word documents: lapsed contracts by expiry date, support end dates per system, hardware support end dates, and hardware end of support by model are columns per month (per quarter when the range is long), each split by how far its dates are from today (already passed, next 3 months, next 12 months, later) with today marked and the year under its columns. Dates are compared with today exactly, not by month.
- Charts check their own logic: percentages (health scores, coverage, capacity used) are drawn on a 0 to 100 scale, and the 90 day trend lines say 'better' or 'worse' only for measures whose direction is known; others show the change without a verdict.

## 5.6.369 (2026-10-18)

### Added
- Capacity runway charts in the Word documents: aggregates grouped by months until full (3 or less, 4 to 6, 7 to 12, 13 to 24, more than 24) with the ten closest to full and how full they are, capacity runway in days by customer, capacity by StorageGRID site (used and usable left), capacity used by grid, and the systems closest to their maximum capacity. Red, amber and green show how soon capacity runs out.
- Bar charts leave room for their longest value label, and the totals of stacked bars are rounded.

## 5.6.368 (2026-10-18)

### Added
- More charts in the Word documents, drawn from tables they already have: the change over the last 90 days as small trend lines per measure, health score by system and adoption coverage (green, amber, red), clusters affected by each check, the most widespread risks, power by platform and by system, availability by month, and rows of key figures (support cases, contracts, lapsed) as tiles; the estate summary gets tiles with rings for the health score and the capacity used. Bars of plain counts are one colour.
- Colour for good, bad and in between throughout the Word documents: severity, how disruptive a change is, better and worse, statuses (expired, lapsed, healthy, active), scores out of 100, 'N of M' coverage, 'critical / high' pairs, counts of critical, high, medium and low findings (zero is green) and counts of lapsed, expired or unowned items, and negative numbers, in tables and in running text.
- A main section starts on a new page only when it is long and the section before it was long enough, so short sections no longer leave nearly empty pages.

## 5.6.367 (2026-10-18)

### Added
- Word documents: a clearer heading hierarchy (main sections, subsections and items look different from each other, and the bold labels that stood in for headings now have one consistent style), a running page header that names the section the page is in, a 'Back to contents' link under each main section, and a page break before each main section when the sections are about a page or longer.
- Word documents carry charts drawn from the tables they already have: open findings by severity, systems by urgency or status, and critical and high findings per system. A chart that shows all of a small table replaces it; the larger tables stay under their chart.
- Markdown italics (*text*) are italic in Word instead of showing the asterisks, and the three most important actions of the Executive Summary are a numbered list.

## 5.6.366 (2026-10-18)

### Fixed
- Change tickets: the findings that one upgrade closes are one action of the ticket ('ONTAP upgrade to 9.16.1P16: closes 4 findings') with the findings listed under it, one set of CLI steps, one interoperability note and the references listed once, instead of the same upgrade repeated for every finding with different target releases. The change tickets and runbooks are less than half their size. A ticket that is only an upgrade no longer has an empty corrective-actions section.
- StorageGRID in the portfolio documents: the tenant table of hundreds of tenant ids is one row per grid, and the node roster is limited to 25 rows, with a pointer to the StorageGRID tab for the complete lists.

## 5.6.365 (2026-10-18)

### Fixed
- The contents list of Word documents no longer shows leading symbols (the arrow before 'Security Remediation Guides') and reads an arrow as 'to' ('ONTAP/OS Upgrade: 9.8P21 to 9.12.1P20').
- Executive Risk Assessment: systems with exactly the same critical and high NetApp findings are written once ('SYSTEMS (47): ...') with the findings under them, not once per system.
- The closing note of a procedure ('Every command in these steps was checked against NetApp's ONTAP command reference ...') is shown once per document, without a release number, instead of after every procedure (755 times in the generated set, now 121).

## 5.6.364 (2026-10-18)

### Fixed
- Technical Risks: a finding whose fix is an upgrade with no published fixed release now shows one sentence of explanation and a table (move to at least, Active IQ recommends, outage window needed, systems, now on) instead of one run-on paragraph with the same long wording repeated for each release.
- Several recommended actions for one finding (a different release for different systems) are one line each in every document, with the long wording shortened, instead of one line joined with ' | '. Multi-hop upgrade sequences read '9.9.1 -> 9.12.1, then 9.12.1 -> 9.16.1'.
- Lists of 12 or more system names in a line are cut to 20 with the number left out ('..., and 240 more'), repeated names are dropped and raw node serial numbers are replaced by the system name where it is known. Lines over 2,500 characters in the generated documents fell from 133 to 9.
- Generated documents are checked for wording that does not belong in a customer deliverable.

## 5.6.363 (2026-10-18)

### Fixed
- Technical Risks no longer repeats the CVE advisories: they are counted in the summary and listed, with their mitigation and affected systems, in the Security Advisories document.
- A finding title that Active IQ sends twice in a row ("Failing drive causes long CP Failing drive causes long CP") is shown once.
- Security Advisories: the contents list has one entry per severity (Critical, High, Medium, Low) with the groups inside it, instead of one entry per group, and the mitigation section is filed under Risk and security.

## 5.6.362 (2026-10-17)

### Fixed
- Word headings and the table of contents no longer leave small words such as "as" in capitals ("Findings Left Out as Not Applicable").

## 5.6.361 (2026-10-17)

### Added
- Checks added to the commit and push steps, procedure loading, the library sync and document generation (tools/guard_compliance.py).
- The appliance end-of-availability finding for StorageGRID grids was removed, because its dates could not be confirmed from NetApp's public documentation.

## 5.6.360 (2026-10-17)

### Added
- Fifteen more procedures, written from NetApp's pages and approved by the automatic checks: inodes (file limit) nearly used on a volume, Unix-to-Windows name mapping that fails for NFS clients, a boot argument left set after an upgrade, FPolicy enabled with no server connected, a native VLAN port reported degraded, interface groups (broken ports, fewer than two ports, sequential load balancing), hardware-assisted takeover inactive, unowned drives, interfaces away from their home port, HA partners with different licenses, SnapMirror update failures, no EMS notification destination, system health alerts, CRC errors on a data port, and MetroCluster metadata volumes on the same HA pair. The cluster-configuration-backup procedure now also covers MetroCluster nodes with no backup destination.
- Where NetApp's page gives no command (the boot argument to unset, the function to use for an interface group), the procedure says so and sends the reader to the linked page instead of guessing.
- Coverage on the large test fleet: 32,009 of 32,948 findings (97.2%); 93 procedures, 342 commands and menu paths checked, none wrong.

## 5.6.359 (2026-10-17)

### Added
- Six more procedures, written from NetApp's pages and approved by the automatic checks: the E-Series SANtricity OS upgrade failure caused by the firmware certificate (symptoms and event 5083, the affected releases and the fixed ones NetApp's article names, what to ask support, and the rule that an array in a StorageGRID appliance may only use SANtricity versions its StorageGRID release supports); the optimisation suggestions 'use flash/SSDs' for E-Series (SSD Cache for read-heavy hard-disk volumes, or an all-flash array as a project) and for StorageGRID (where NetApp requires performance-tier media for metadata, system data and the container pool, and how metadata capacity grows); 'reduce temperature to lower power usage' (reading the system's temperature sensors and thresholds, and taking the reading to the facilities team); 'thin provisioning not enabled' (the volumes named in the finding, how to make them thin and how to watch the space); and 'background aggregate deduplication not enabled' (the background and inline forms, and the scan of existing data).
- Two claims that were not on the NetApp pages cited (that SSD Cache is limited to hard-disk volumes and is not available on EF600 and EF300) were taken out of the SSD Cache procedure before release: the automatic checks verify commands and menu paths, so the wording around them was checked by hand against the fetched pages.
- Coverage on the large test fleet: 31,483 of 32,948 findings (95.6%); 71 procedures, 255 commands and menu paths checked, none wrong.

## 5.6.358 (2026-10-17)

### Added
- Two more procedures, written from NetApp's own pages: the E-Series configuration database (DBM) corruption (the array is exposed after a controller reboot or a drive failure in a disk pool; the procedure covers reading the corrective action in the finding, opening a case, avoiding reboots, collecting the configuration database when support asks, upgrading to the fixed release, and what to do if the controllers are already locked down) and StorageGRID object retention in the active ILM policy (how retention and precedence work, finding the rules, cloning the rule and the policy instead of editing the active ones, simulating, and activating with the confirmation StorageGRID asks for). The procedure does not quote the fixed release; it sends the reader to the corrective action in the finding instead of guessing it.
- New procedures are approved automatically. A draft in a playbook file (data/playbooks_local.json, or tools/playbooks.json for the shipped set) becomes approved as soon as it passes every automatic check: the entry is valid (NetApp pages as sources only, placeholders declared, no ONTAP commands in an E-Series or StorageGRID procedure, no tool name) and every command and menu path in it is verified against NetApp's documentation, with nothing wrong and nothing unchecked. `python tools/playbook_verify.py --promote` does it, the maintenance run at every session start and the weekly job run it, and the entry records how it was approved. A draft that fails stays a draft and the command says why. The cited pages are read at once when they are not cached yet, so a new procedure can be checked straight away.
- Coverage on the large test fleet: 31,093 of 32,948 findings (94.4%); 65 procedures, 241 commands and menu paths checked, none wrong.

## 5.6.357 (2026-10-17)

### Added
- The 13 SANtricity (E-Series) and StorageGRID procedures are approved by the owner: SANtricity OS upgrade for advisories, drive firmware, media scan frequency, hot spare coverage, drawer loss protection, Recovery Guru entries, drives past six years and remote login; StorageGRID software upgrade, NTP servers, stored object compression, Object Lock for versioned buckets and site capacity. Each entry records who approved it and when (approvedBy, approvedAt). All of their commands and menu paths are verified against the NetApp pages they cite.

## 5.6.356 (2026-10-17)

### Added
- Every remediation procedure is now a data entry. The ONTAP procedures that were written in the program (about 40: multi-admin verification, configuration backup, log forwarding, tamperproof snapshots, FPolicy, FIPS, encryption, export rules, anti-ransomware, SMB signing, gateways, Vscan, tiering, FlexCache, firmware, volumes near full, end-of-availability refresh, the ONTAP upgrade for advisories and bugs, and more) moved into tools/playbooks.json beside the SANtricity and StorageGRID ones (63 in all), so a procedure is added or corrected by editing a data file, with no release. The move was tested against the old code over 3,563 distinct real findings: nothing was lost; the differences are corrections (a procedure now ends with one confirmation step, values are trimmed, the upgrade group of a bug with no fixed release is named).
- Procedures are checked against NetApp's own documentation, with no AI. tools/playbook_verify.py looks up every ONTAP command in the ONTAP command reference (the page must exist and each option must be on it) and every E-Series and StorageGRID menu path in the pages the procedure cites, and records the result. A procedure whose commands were all checked says so at its end, with the date; Settings > Data & Sync > Procedure coverage shows the totals and what needs a person; the command pages join the page watch so a change to a command raises a review item naming the playbook. The first run found thirteen wrong or missing commands and options in procedures written before the check existed (a route-modify command that does not exist, wrong options on switch log collection, FabricPool, FlexCache, service processor and shelf firmware commands); all were corrected from the command reference. Playbooks must also cite NetApp pages only, may not put ONTAP commands in an E-Series or StorageGRID procedure, and may not name the tool.
- The NetApp Reference Library now ships with ARIA (reference/netapp-library/, 190 digests of NetApp's public documentation, each with its source URL). ARIA finds it by itself when no other library is configured or found; a maintained copy elsewhere is still preferred. tools/dev/sync_library.py refreshes it (it leaves out the maintenance log and failed-fetch lists, removes a personal first name and e-mail addresses, and the sensitive-data guard checks it). The desktop build includes the folder.
- Fixed: Word documents too short to carry a contents list had a stray 'undefined' in each heading's hidden contents-entry field. The document scan (tools/dev/docscan.py) now checks the document XML for it.
- The documentation and the changelog no longer refer to how the development folder is synchronised; docs/WORKSTATIONS.md describes sharing the project folder between workstations in general terms.
- Tests: tests/test_playbook_verify.py (11): command and menu-path parsing, verification against fake NetApp pages, the record and the page watch; tests/test_library_copy.py (5): the shipped library is found, a configured one wins, it can be searched, nothing personal is in it, the sync cleaning; compliance checks in tests/test_playbooks_data.py.

## 5.6.355 (2026-10-17)

### Added
- Page watch for the remediation playbooks: the reference updater now reads the NetApp pages that every approved playbook lists as its sources (about 26 pages), and when one of them changes (a real change, not a date) it adds a review item that names the playbook(s) and says what was added and removed, so a person re-reads the procedure against the page. Settings > Data & Sync > Procedure coverage shows how many source pages are watched and how many changed since. A sign-in host is never watched.
- Working from more than one workstation: docs/WORKSTATIONS.md describes the shared project folder as the whole project (code, history, notes, tools, data), what travels and what does not, first-time setup, and the rules for sharing it (one machine at a time, commit and push before leaving, wait for the sync). tools/dev/ holds the development helpers that used to live in a session scratchpad: bootstrap.py (checks a workstation and sets the git hooks), release.py (the version bump in all five places), patchlib.py (line-ending-safe edits for patch scripts), coverage.py and docscan.py (procedure coverage and document scans), devlib.py (test server and browser helpers). None contains a customer name, a token or a machine path.
- Automatic upkeep every time the project is worked on: a session-start hook (shared through the folder) runs tools/dev/maintenance.py, which starts a sweep of all the reference updater's sources in the background, then records procedure coverage with a headless load of the fleet, and prints the review queue, the largest procedure gaps, drafts waiting for approval and the standing instruction to work that queue before other work. The weekly scheduled job runs the same routine and now also corrects playbooks whose source page changed and drafts playbooks for the largest gaps. ARIA itself still needs no AI and no internet to run.
- Tests: tests/test_dev_tools.py (6): patch helpers keep CRLF/LF and refuse an ambiguous anchor, the release bump covers every file and survives CRLF, the maintenance report and the no-double-start lock; the updater test covers the playbook page watch.

## 5.6.354 (2026-10-17)

### Added
- SANtricity (E-Series) and StorageGRID procedures, written from NetApp's own documentation pages (read this session) and shipped in tools/playbooks.json: SANtricity OS and NVSRAM upgrade for the advisories a newer controller release fixes (one procedure per array, grouped by target release, with the 11.70.5 prerequisite, the Recovery Guru check, signed-firmware rule, transfer-now/activate-later option and the post-upgrade inventory check); drive firmware upgrade (online and offline, the prerequisites, the errors that stop it); media scan frequency; hot spare coverage; drawer loss protection; Recovery Guru entries; drives past six years (logical replace); remote login (SSH), now written from the page itself. StorageGRID: software upgrade (version check, hotfix first, recovery package, prechecks, primary Admin Node, approving nodes, completion checks), NTP servers, stored object compression (with the FabricPool and range-read cautions), Object Lock for versioned buckets, and site capacity (adding volumes, shelves or nodes).
- Coverage on the large test fleet: 31,074 of 32,946 findings (94.3%); E-Series 70% (from 0% for most kinds), StorageGRID 42%. The rest are optimisation suggestions (use flash), bugs whose fixed release the finding does not give (DBM corruption, the SANtricity upgrade failure), and a few kinds not yet written; they are listed in Settings > Data & Sync > Procedure coverage.
- The playbook format gained: {name|text} (a default for a value the finding does not give), built-in values {target} (the release the finding or Active IQ asks for), {finding}, {advisory}, {cve}, {detail}, {recommended}, family 'any', and groupKey / compact / advisoryRef so one upgrade procedure serves all of an array's advisories (SANtricity and StorageGRID, as ONTAP). The Implementation Plans, Change Tickets, Handover Brief and Risk & Remediation Brief say 'systems' instead of 'clusters' for these. Findings the tool raises itself after a system is enriched (StorageGRID site capacity) now get their procedure too.

## 5.6.353 (2026-10-17)

### Added
- Remediation playbooks are now data. tools/playbooks.json (shipped) and data/playbooks_local.json (yours, never overwritten by an update) hold procedures in a documented format (docs/PLAYBOOKS.md): the finding to match, the names to take from the system and the finding, the steps with commands, options, a ticket with risk, window and rollback, and the NetApp pages it was written from. A new entry applies on the next load with no release. Only entries marked approved are used; a draft waits for a person, a local rejected entry switches off a shipped one, and an invalid entry is reported (never used). Procedures for E-Series and StorageGRID can be added the same way; the first is E-Series Remote Login, written from NetApp's SANtricity documentation.
- The tool now knows what it has no procedure for. After each load it reports the findings that got none (data/playbook_gaps.json); Settings > Data & Sync > Procedure coverage shows the share covered (92.4% on the large test fleet), the kinds of finding with none, drafts waiting for approval and invalid entries, and the 25 largest gaps are added to the reference updater's review queue as 'playbook-gap' items. A kind that later gets a procedure leaves the record and its queue item closes. Nothing is written or fetched by the tool itself, so it still runs where no AI or internet is allowed; the weekly maintenance job (docs/LIBRARY_HARVEST_ROUTINE.md, new section) drafts entries from NetApp's documentation and a person approves them.
- Six ONTAP procedures written in code (automatic giveback, NTP redundancy and unresponsive servers, single DNS server, FabricPool certificate validation, cluster peering encryption, license files) moved into the data file; the others stay in code until they are moved. Tests: tests/test_playbooks_data.py (14): loading, approval, validation, the gap record and queue, and the data engine under node.

## 5.6.352 (2026-10-17)

### Added
- More procedures: security advisories and bugs that a newer ONTAP release fixes (the largest group, about 15,000 findings on a large fleet) now carry the full upgrade procedure for the cluster: read the fix, choose the target release (a patch on the same release line where one contains the fix, which is flagged when the advisory's target is on another line), check health, load the image, validate and estimate, rolling update, watch, confirm, with a MetroCluster variant. In the documents one cluster is in one upgrade group, for the highest release any of its advisories asks for, with the list of advisories that upgrade closes, so a cluster with forty advisories gets one procedure, not forty.
- Also covered now: inactive data reporting and FabricPool tiering, FlexCache, FlexClone, the disk qualification package, NFS in-flight operation limits (the client addresses from the finding and the slot-table setting for Linux clients), inline efficiency on the named volumes, a second intercluster LIF, 64-bit NFSv3 identifiers for FlexGroup SVMs, the diagnostic-login boot argument, snapshots on every data volume, volumes near full, disk, service processor and shelf firmware, switch monitoring, and releases past end of engineering support.
- End-of-availability and version-range advisory findings that the tool builds from its reference data now get the same procedure as the findings Active IQ reports (they did not before). Coverage on the large test fleet: 30,410 of 32,945 findings (92%) carry a procedure written for their own system, up from 9,866 (30%); the generic fallback is 846 findings (2.6%).
- The per-system sections of the Change Tickets and Implementation Plans show a one-line upgrade for an advisory and point at the group procedure, so the documents do not repeat the upgrade steps for every advisory. The procedure sections list up to 30 procedures, then name the rest.

## 5.6.351 (2026-10-17)

### Added
- The procedures are also in the Change Tickets and the Handover Brief. The Change Tickets end with a ticket per finding type (CHG-P01 and on), each covering every cluster it applies to, with the reason, the risk of the change and the window, the pre-check, the change (commands written for the first cluster), the verification and a rollback: a specific command where ONTAP has one (FIPS, SMB signing, export rules, AES Kerberos, gateways, certificates, cluster peering encryption) and a plain statement where it has not (tamperproof snapshots, encryption conversion, platform refresh). The Handover Brief carries the same procedures as the Implementation Plans, so the team taking over has the commands as well as the findings.

## 5.6.350 (2026-10-17)

### Added
- Remediation procedures written for the system: the findings that occur most often now carry a documented procedure with the exact ONTAP commands, built from the cluster, node and SVM or policy the finding names (multi-admin verification, configuration backup to a remote server, log forwarding, tamperproof snapshots, native FPolicy, FIPS, data-at-rest encryption and NSE drives, export rules open to 0.0.0.0/0, anti-ransomware, SMB signing and AES Kerberos, default gateways, Vscan, auto giveback, NTP and DNS redundancy, FabricPool certificate validation, intercluster peer addresses, license files, compaction, compression and deduplication, consolidation, end-of-availability platform refresh, Cloud Insights and BlueXP discovery, switch log collection, expired certificates, broadcast domain reachability, cluster peering encryption, continuously-available shares). Commands are gated by release (for example multi-admin verification needs 9.11.1) and left as <placeholders> where the finding does not say; none are invented for E-Series or StorageGRID. Active IQ's own guidance links follow the procedure.
- Before this, 35% of the risks in a large fleet (11,678 of 32,939) fell back to a generic three-line plan; with the procedures it is 4% (1,404), and 9,866 risks carry a procedure for their own system. The remediation window, the Risk & Remediation Brief, the Implementation Plans and the Security Brief show them: a procedure per finding type with the commands for the first cluster, and a table of every cluster it applies to with what the finding says about each.
- Tests: tests/test_playbooks.py (5) runs the real function under node: names from the finding, release gate, no template text, not for E-Series.

## 5.6.349 (2026-10-17)

### Fixed
- Model names on screen: every tab shows the name a system is sold under instead of the code Active IQ reports ('AFF-A800' is 'AFF A800', 'FDvM300' is 'ONTAP Select (FDvM300)', 'CDvM200' is 'Cloud Volumes ONTAP (CDvM200)', an E-Series array reported as '2806' or '5700' is 'NetApp E2800' or 'NetApp E5700'), including tooltips. Cluster and host names that contain a model (for example a cluster called after its AFF model) are left as they are, in the tabs and in the documents; the document rewrite had been changing them.

## 5.6.348 (2026-10-17)

### Fixed
- Model names in the other documents: E-Series arrays that Active IQ reports as a bare number now carry their name in the model column of the system tables ('[E-Series] | 6000' is 'EF600'), after 'Platform:' ('Platform: 2806' is 'E2800') and in the platform age list ('- 600: 4'). Every Action Planner document and deliverable was generated for two customers and scanned for any code that is still unnamed: none is left.

## 5.6.347 (2026-10-17)

### Fixed
- TAM Success Plan: the account health score appeared as the last bullet of the list of platforms and node counts (it was a line starting with an asterisk, which the Word converter read as another list item). It is now its own sentence under the list: 'Account health score: 49/100 (Grade F), calculated from the findings, support, lifecycle and capacity data collected from Active IQ.'
- Platform lists in the documents say what a model code is. Active IQ reports some models as a bare number or a code: an E-Series array as '3000', '5700' or '2806' is now 'E-Series 3000' and so on, 'CDvM200' is 'CDvM200 (Cloud Volumes ONTAP)', 'FDvM300' is 'FDvM300 (ONTAP Select)', and 'SG6060' as an E-Series record is 'SG6060 (E-Series array of a StorageGRID appliance)'.
- Platform lists in the documents use the names the systems are sold under, not the product codes Active IQ reports: 'AFF-A800' is 'AFF A800', 'C190' is 'AFF C190', 'FDvM300' is 'ONTAP Select (FDvM300)', 'CDvM200' is 'Cloud Volumes ONTAP (CDvM200)', and an E-Series array reported as '5700', '3000', '6000' or '2806' is 'NetApp E5700', 'EF300', 'EF600' or 'E2800' (E-Series). The rewrite runs on every document and deliverable, so a code in a table or a sentence is named the same way.

## 5.6.346 (2026-10-17)

### Fixed
- Action Planner tabs checked one by one against the same problems found in the earlier documents (a fact that belongs to a cluster repeated for every node, counts that did not agree between tabs, labels that said something other than the figure). Fixed:
- DR and Replication Health: the SnapMirror relationship count is the cluster's total, which every node of the cluster reports, and it was listed once per node (a 2-node cluster with 166 relationships showed 166 twice and the coverage figures counted nodes). One row per ONTAP cluster now, with the largest node figure, and the coverage tiles count clusters.
- Contracts and Lifecycle: a lifecycle event shared by the nodes of a cluster was listed once per node (four identical rows for two clusters), the renewal pipeline had a row with no system name, the tiles counted nodes, and the fourth tile described renewals as 'EOA / EOS milestones'. One row per cluster, grid or array, the tiles count them, an unnamed row shows its serial number, and the tile reads 'Renewals, EOA and EOS milestones'.
- Account Intelligence: the account team was listed once for every node of a StorageGRID grid, and the 'Systems' tile counted nodes. One row per cluster, grid or array, the tile shows the count with the number of nodes beside it, and a replacement character from Active IQ's site data no longer appears in site names.
- Contract Compliance: one row per cluster, grid or array (earliest contract end, worst status, earliest warranty end), warranty and service-tier tiles count them, and the Licensed Feature Adoption table could show more 'confirmed active' than 'licensed' (4 / 2 and 6 / 2) because it counted every license record of every node; it now counts each cluster once (2 / 2).
- Feature Adoption and Operational Health: ransomware protection, SnapMirror and HA are cluster settings and are counted once per cluster (0 of 2 clusters, not 0 of 4 nodes), the recommendation names the clusters, and AutoSupport, which each node sends, stays per node; the per-node matrix says so.
- Sustainability: the whole-account Active IQ score was labelled 'Fleet Sustainability Score' with the explanation only in a tooltip, which a Word document loses. The label and the weekly trend heading now say it is Active IQ's whole-account score, not specific to the scope.

## 5.6.345 (2026-10-17)

### Fixed
- Fixed: the risk trend chart was not correct. It added up whatever systems a day's snapshot happened to hold, so the line fell to zero from 28 September to 2 October (harvests that stored no risks were counted as 'no risks'), jumped on 3 October when risk capture began, and dipped on 11 October (a partial harvest). The trend now counts the same systems on every day, and a day is left out when fewer than 70% of those systems were captured or when most of them have no risks recorded; the chart says how many earlier days are not shown and why. On the current data only 12 October onward is comparable. The 30/60/90 day Better / Unchanged / Worse scorecard in the documents uses the same comparable days, so it can no longer report a change that is only a gap in the data. Nine tests cover it.
- Fixed: the Capacity Breakdown table could not be reconciled. Active IQ reports raw capacity, usable capacity, used capacity and a utilization percentage per node, on different bases: the percentage is often neither used / raw nor used / usable (one cluster shows 86% where used / usable is 52%), and 'used' can exceed usable when it includes capacity outside the local aggregates, such as an object-store tier. The table showed raw, used and the percentage side by side as if they agreed, and its total row used yet another formula. It now shows Raw, Usable, Used, Used / usable (calculated, so the columns reconcile, with a flag above 100%) and Active IQ's own utilization labelled as Active IQ's; the total row shows used / usable and no longer averages Active IQ's percentages.
- Documents and deliverables are unbranded: they no longer name the tool, and say instead that they are an interpretation of the data collected from NetApp Active IQ. Every document carries one basis line under its title (Active IQ's own figures are labelled as Active IQ's; anything derived from them is marked as derived), the wording that named the tool is rewritten ('no firmware baseline is held for this switch', 'derived comparison', 'measured from the collected data'), the 'Generated By' line is replaced, and the Word and PowerPoint properties and the PowerPoint footer no longer carry the product name. Applies to every download and to the on-screen previews of the deliverables.
- Contents and headings: the change tickets and runbooks were headed 'System 4: 10 systems with identical changes', which told the reader nothing, and the contents filed them under 'Estate and platform'. A group is now named after its clusters ('cluster-a, cluster-b (2 clusters with identical changes)', 'cluster-c (2 nodes with identical changes)'), a single entry says which node, and these sections are listed under 'Actions, plans and handover'.
- Site Logistics, Contacts and Customer Health: every system was reported as having 'pending record updates' with a ticket template (393 of them for one customer) because nothing ever records the original values to compare with. A change is now reported only when a recorded original exists. The document is one row per cluster, grid or array (it was a block per node, 6 MB in Word for one customer), with a summary of what is missing, the logistics alerts, and a short section on updating the records.

## 5.6.344 (2026-10-17)

### Added
- Full sweep of the Action Planner and the deliverables: the 28 documents of a 245-system customer were generated and checked for which topics each carries, for raw Markdown or code leaking into the Word text, and (with tools/audit_deliverables.py, 38 scopes) for placeholders, invented figures and other customers' names.
- Word: a Markdown table inside a plain-text document (the hardening scorecard, known-exploited-vulnerability and configuration tables appended to the Security Posture Brief and the MSP Service Report) was printed as literal pipes and dashes; it is now a table. After the fix no document leaks Markdown, code fences or placeholder values into the Word text.
- When a topic is too long to list in a document but is covered in another, the document now says so and names the document that has the complete list. A new section 'Related Findings, and Where the Complete List Is' (a table in Markdown documents, lines in plain text) lists, for the scope, known exploited vulnerabilities, hardening gaps, configuration findings, unowned drives, SnapMirror findings, switches needing attention, risks first raised in the last 30 days and hardware end of support, each with its count and where the full list is; a topic the document already has a section for is left out. It is in the Executive Risk Assessment, Solution Proposals, TAM Success Plan, QBR Pack, MSP report, Handover Brief, Risk & Remediation Brief, Security Posture Brief, Customer Health report, and the Technical Risks and Security Advisories sections. Lists that were cut (the system ranking, StorageGRID nodes and tenants, platform insights, switches, upgrade order, contracts, per-system risks, the Executive Summary and Next Steps lists) now end with where the rest is.
- Better / Unchanged / Worse: the 30, 60 and 90 day view is now a scorecard. Each measure (critical, high and medium risks, open severity 1 and 2 cases, systems with ransomware protection on and off, systems with a lapsed contract, average efficiency ratio, system records in scope) is compared with the same measure 30, 60 and 90 days ago and marked Better, Unchanged or Worse, with a count of each per window. The server computes the new measures from the daily snapshots it already keeps, so the history is complete from the first snapshot (four tests). Where fewer days of history exist than the window asks for, the note says so.
- What changed and the scorecard are now in the documents that report on a period: the Executive Risk Assessment, TAM Success Plan, QBR Pack (90 days), MSP report, Handover Brief, Risk & Remediation Brief, Security Posture Brief, Customer Health report, the Customer Value Report, the Executive Summary and the Technical Risks section; the Configuration Review gains a count of findings first raised in the last 30, 60 and 90 days. The what-changed table shows the 10 most serious kinds of new risk and points to the Customer Value Report for the full list.
- The Security Advisories section and document now report the known exploited (CISA KEV) vulnerabilities, and the Configuration Review now also covers MetroCluster mediator and automatic switchover findings, card firmware with a known issue (NetApp KB rule) and a summary of the security configuration gaps of the hardening scorecard with a pointer to the scorecard.

## 5.6.343 (2026-10-17)

### Added
- Fixed: a harvest could be saved as complete when its systems list had stopped early. If the request for page 2 or later of the systems query timed out, dropped, hit a proxy error page or got a 429/5xx answer, the paging loop ended quietly and the partial fleet was saved over the good cache (255 systems of 1,697 in one real harvest, shown until the next harvest). Such a page is now retried (3, 6 and 12 seconds apart); if it still fails the harvest is marked incomplete, the systems of the previous harvest that it lacks are kept and marked, and the warning in Settings says so. Ten tests cover it.
- New Configuration Review tab in the Action Planner (its tab shows the number of findings) and a new deliverable, P. Configuration Review: every misconfiguration and wrong placement with what to do, the commands, and the clusters; findings are grouped by area (high availability, cluster network, hardware, disks, management), ordered by severity, with the unowned drives in detail and the clusters that have more than one finding. Word and text downloads like the other documents.
- Rebuilt from the customer's own data, as proper documents in Word and text: the Executive Summary (overall position, estate at a glance, decisions needed with owner and timing, risk and security with where the risk is concentrated, support, contracts and lifecycle, capacity, data protection, configuration; it was five counts and a sentence), Operational Guidelines and Next Steps (the priority actions grouped now / next / later, the ONTAP upgrade order, the checks before and after a change with the cluster-specific cautions for MetroCluster, ASA, StorageGRID, E-Series, VMware, Kubernetes and switches, change control and the review cadence; it was a fixed block of generic text that named VMware and Trident whether or not the customer had them) and Network Switch and Fabric Validation (each physical switch once instead of once per node, with a summary, the switches that need action and what to do, the inventory and firmware by model).
- Word documents: a numbered action no longer puts its whole sentence into a dark banner. A long title keeps its first clause as the banner headline and the full text moves into the card body; an item with no detail rows is a numbered paragraph, not an empty banner. Longest banner in the proposal, communications, security and review documents is now 87 characters.
- Platform findings: drive end-of-support and drive-firmware findings are one finding per cluster with the drive models added up across its nodes, instead of one line per node and per model (16 lines became 13 in the Technical Solution Proposal of a two-cluster customer).

## 5.6.342 (2026-10-17)

### Added
- Unowned drives are now a risk and a recommendation in the reports and deliverables, not only in the Security Posture Brief. A section 'Unowned Drives (risk and recommendation)' states the risk (unowned drives cannot serve as spares or hold data, so spare coverage and usable capacity are lower than the drive count suggests; Active IQ's severity, the count and how long it has been open), the recommendation, and the commands to list, assign and verify. It is in the Executive Risk Assessment, the Customer Advisory, the Technical Solution Proposals, the TAM Success Plan, the QBR Pack, the MSP Service Report, the Account Handover Brief, the Customer Health and Lifecycle Report and the Risk & Remediation Brief (full table); the Change Control tickets get one change per cluster (pre-check, change, verify, rollback), and the CLI Runbooks the commands. A document for a customer with no unowned drives is unchanged.
- New Configuration review, on the Overview (a card folded to one line) and in the documents, for the configuration problems that sit beside unowned drives. It groups what Active IQ already flags: a card in an unsupported slot, NS224 shelf cabling that does not follow best practice, takeover not possible, automatic giveback off, two cluster LIFs on one port, a cluster network port offline, intercluster LIFs below best practice, a Service Processor with no address, AutoSupport sent by SMTP, and unowned drives. For each: what to do and the commands that show and fix it, with the clusters and Active IQ's own evidence. On the current fleet: 151 findings on 123 clusters.
- Three comparisons Active IQ does not raise, derived by ARIA from the inventory Active IQ reports and labelled 'ARIA comparison' (confirm them on the array): the two nodes of an HA pair with different cards in the same slot (found on 3 of 213 two-node clusters, for example a card or Flash Cache present on one node only), ports of one broadcast domain with different MTUs (data ports against each other; the fixed 1500 management port e0M is excluded, which removed every hit on the current fleet), and AutoSupport over plain HTTP. A card's slot is deliberately not judged against the documentation: NetApp's slot rules differ by platform (an Ethernet card in a storage slot is correct for NS224 shelves), so only Active IQ's own unsupported-slot finding is used.
- In the documents the review is a table of the checks with the recommendation (and the evidence for ARIA's own comparisons), the full per-cluster list in the Risk & Remediation Brief and the Security Posture Brief, and the commands in the CLI Runbooks.

## 5.6.341 (2026-10-16)

### Changed
- Documentation brought up to date with everything shipped since 5.6.262. README: version badge; the new analysis (cluster-level reporting, known exploited vulnerabilities with their evidence rule, the security hardening scorecard, SnapMirror health, unowned drives, What changed, automatic update settings); the Success Plans use case, dashboard section, 19-template trigger table (Best Practice & Configuration Hardening was missing) and the new write chain, progress sync and manual form; light theme, Connection check and Reference updater in Settings; three background timers; repository layout, component sizes, development workflow and release rule; new troubleshooting rows (401 through a proxy, empty first sync, account warning, partial Success Plan, plans not updating). CONTEXT.md: current version, corrected file inventory (paths under tools/, sizes, new data files and documents) and a new addendum for 5.6.276 to 5.6.340 describing how the code is organised. docs: DEPLOY (role table, ARIA_NO_PROXY, outbound access, automatic plan updates, image tag, Settings > Access), DATA_SOURCES (plan write-backs, the library updater's pages), OFFLINE (dark-site reference data), data/README, PLATFORM_COVERAGE (installed cards, verification tools, what Active IQ does not give) and a historical note on ARIA_FIX_PLAN.
- The automatic Success Plan update now skips a signed-in viewer's session (the server would refuse the write on every harvest); an administrator's open session, or a single-user install, does the update. The Success Plans tab says so.

## 5.6.340 (2026-10-16)

### Added
- Success Plans now follow the data. After every harvest ARIA re-measures each active plan it created and, when the measure has moved, a milestone or action changes status, or the health changes, writes the update to Active IQ itself: the plan's health, the status of each milestone and action, and one dated progress note (for example 'Open critical findings 16 -> 10, 50% of the way, 20% of the time elapsed'). A plan whose measure has not changed is not written to, and closed plans are left alone. The Success Plans tab shows when the last check ran and what it updated, and a checkbox there turns the automatic updates off (the update button on a plan still works).
- Health is no longer lowered by a harvest that shows no change: a plan opened RED stays RED until it improves or the date passes.
- The New Success Plan form now captures what a well-shaped plan holds: title, customer challenges and goals, summary, objectives, Active IQ success metrics (chosen from the list Active IQ accepts), success measures with baseline, target and date, key stakeholders (name, e-mail, role), the NetApp team, notes, and milestones with dated actions, owners and statuses. It is written to Active IQ the same way as a composed plan (plan, then milestones, then actions), and anything Active IQ refuses is listed. Editing a plan can now change its title, challenges and goals and stakeholders as well. The window is wider and scrolls.

## 5.6.339 (2026-10-16)

### Added
- Success Plans are now drafted the way a well-shaped customer success plan reads, and written to Active IQ in full. Each plan has a one-line summary, challenges and goals (what was found, why it matters, the scope with every cluster and its nodes), the Essential or Elite tier, a lifecycle stage, up to three objectives named for the outcome, and a success measure with a baseline, interim targets and a final target with dates. ARIA sets the opening health from the findings (RED, YELLOW or GREEN).
- The plan structure is created in Active IQ, not only the text: five milestones (confirm scope and baseline, first measurable result, halfway target, target reached, verified and handed over), each with its actions, owner, due date and status, written with the milestone and action mutations in that order. Key stakeholders and the internal team are listed, and the plan notes carry the full scope, the measure, the review cadence and a [template] marker so a plan is never created twice. If Active IQ rejects the objectives the plan is retried with Other plus a description; if it rejects the long text a shorter text is sent and the complete list goes into the notes; anything it still refuses is reported and kept for later.
- The preview before adopting shows the complete plan as it will be written. After adoption ARIA keeps the plan's structure, and the plan window gains 'Update Active IQ from ARIA's measurement' (re-measures from the live data, sets each milestone and action status by its own rule, sets the plan's health from progress against time, and adds a dated progress note) and 'Complete missing items' (creates what Active IQ did not accept the first time). Both ask before writing to the customer's account.
- Checked against Active IQ's own input definitions for all 17 templates (323 create and 3 update payloads, no problems); the writes have not yet been exercised against a live account.

## 5.6.338 (2026-10-16)

### Added
- The weekly library routine is now built into the ARIA engine (tools/library_updater.py), so reference data and the NetApp library are kept current without anyone running a job. Each sweep (four minutes after start-up, then every 24 hours; 'Sweep now' in Settings > Data & Sync) reads the key official pages (release lists, What's new pages, end-of-availability, TR indexes) and the stalest of the 160 source pages the library's documents name, one request a second and public pages only, keeps a searchable copy of each page, and compares it with the last read: a newer release number, new KB, CVE or advisory ids, or lines added and removed.
- Every new release or id is looked up in ARIA's own data; what ARIA holds is covered, the rest goes to a review queue in Settings with the page, the changed lines and, for known-issue ids, a ready rules stub. A change to a release, end-of-availability, advisory or What's new page runs the existing scanners straight away. The library's unseen CHANGELOG entries are read the same way, and one that says no material changes and names nothing ARIA lacks is recorded as harvested by itself.
- The Curated reference tables row no longer says 'static (manual)': Settings lists all 21 tables as kept up to date by a scanner (9), partly by a scanner (5) or by hand (7), and for the hand-kept ones names the official pages that changed since the file was compiled. A compatibility range, a prose best-practice fact or a new kind of check is never written by the updater; those stay with a person. Eleven tests cover it (65 in all).

## 5.6.337 (2026-10-14)

### Added
- New Overview card 'SnapMirror health' (folded to a summary line, and a section in the Security Posture Brief). Active IQ's API gives only the number of relationships per cluster (checked against the live schema: no source, destination, policy or lag), so health is built from the findings Active IQ raises, in four classes: updates failing, destination disrupted, MetroCluster, and cluster peering or intercluster network. On your data: 101 clusters report relationships (20,225 in all), 460 report none, 140 clusters have a replication finding and 16 of them have updates failing; each row shows what Active IQ says (it names the source volumes), how long the most serious class has been open and the next step.
- The Support Cases and Firmware Currency documents now list per cluster, grid or array. A case on both nodes of a cluster is one case naming the nodes; firmware updates that apply to every node are one line, on some nodes only they name them (86 node lines became 8), a cluster's drive inventory is counted once, and the status table has one row per cluster, grid or array. The as-built workbook and the systems CSV keep one row per node (serial numbers are the point of an inventory) and gain three columns: Cluster / Grid / Array, Unit Type and Nodes in Unit.
- StorageGRID grids can now be chosen as a scope on the Support & Ops and Customer Success tabs ('Grid: name (N nodes)'), and clicking a grid in the Overview opens it with that scope. The Technical Audit node strip titles an E-Series box 'E-Series array: name' instead of presenting it as a cluster, and the 'node-specific' marker in the Overview table no longer wraps.

## 5.6.336 (2026-10-14)

### Fixed
- Capacity is now shown the same way everywhere. One formatter (TB below 1,000, PB from 1,000 up, with thousands separators; PB is TB divided by 1,000, so a number never changes meaning from one screen to another) now drives the Overview donut, bar and capacity charts and their tooltips, the Value and ROI tiles, the Customer Success capacity cards and tables, the per-system capacity tables, the StorageGRID and E-Series capacity text, the StorageGRID licence capacity, every document (capacity, savings, growth, headroom, LUN and volume sizes) and the customer PowerPoint. The Value tile that showed '9.92 PiB' next to '10154.7 TB' now shows '10.15 PB' with the TB figure beneath it, and the StorageGRID and E-Series figures that said TiB now say TB or PB like the rest.
- Figures held in the data are KiB divided by 1024 cubed, which is strictly TiB; ARIA has always labelled them TB, and keeps doing so, so the PB figure is the TB figure divided by 1,000. Text that Active IQ itself writes (for example a risk saying a site is 84% full (3442.79 of 4077.3 TB)) is shown as Active IQ wrote it.

## 5.6.335 (2026-10-14)

### Fixed
- Sorting the Capacity Breakdown table by Runway (or Growth/day) was wrong: it compared only the number in the text, so '1.3 Yrs' sorted next to '1.3 days' and '21.8 Yrs' came after '36 days' in the wrong place. Each cell now carries its own sort value in days: an over-limit system sorts first, '> 10 Yrs' last of the known runways, and 'Not available' always at the end, in both directions.
- Correction to 5.6.334: raw capacity is NOT filed per HA pair. Checked against Active IQ's own cluster total (a 12-node cluster reports 3,071.18 TB, and its nodes' raw figures add up to exactly 3,071.18 TB; used capacity matches the same way), so the nodes' figures are added up. The pair rule introduced in 5.6.334 halved raw capacity in the Capacity Breakdown table and in the platform-headroom and power-per-TB figures of the deliverables; it is removed and those figures are back to the sum of the nodes. The fleet-wide capacity totals were never changed and were right.

## 5.6.334 (2026-10-14)

### Fixed
- The Capacity Breakdown table showed '> 10 Yrs' in green for systems that were at or over 90% full. Two causes: a system with no measured capacity history (no projection at all) was treated as having a runway of 9999 days, and a system already past the 90% threshold (0 days left) was also turned into 9999 days because 0 counted as 'no value'. The runway now reads 'Not available' (grey, source '-') when Active IQ reports no capacity history, 'Over 90% limit' or 'At 90% limit' when there is no room left, and '> 10 Yrs' only when growth was measured and the limit is more than ten years away.
- The same table now has one row per cluster, grid or array, titled 'Capacity Breakdown by Cluster, Grid or Array': used capacity and growth are added up over the nodes, utilisation is the worst node's, the runway the shortest. Raw capacity is counted once per HA pair (Active IQ files it per pair, so both nodes of a pair report the same figure; a 12-node cluster showed 3,071 TB where its six pairs add up to 1,536 TB), while a StorageGRID grid's nodes and an E-Series array are added up. The platform-capacity headroom and power-per-TB figures in the deliverables use the same rule.

## 5.6.333 (2026-10-13)

### Fixed
- The StorageGRID card on the Technical Audit tab (and the Action Planner StorageGRID tab) no longer runs to hundreds of rows on a large grid. Tenants and buckets are one summary line (for example 560 tenants, 3,152 buckets, 570 versioned, 0 immutable, 24 CloudMirror) with the table folded, largest tenants first and scrolling inside a 260-pixel box with a fixed header when opened. A grid with 12 tenants or fewer stays open. The node and ILM rule tables also scroll inside their own box on a large grid.

## 5.6.332 (2026-10-12)

### Added
- Every deliverable now reports per cluster, grid or array and names individual nodes only where that matters. The risk, upgrade and contract lists the documents are built from have one entry per unit (a risk on both nodes of a pair is one entry; a hardware or node-firmware risk on only some nodes reads 'cluster (node only)'); the CVE matrix, the configuration and best-practice findings, the non-CVE critical issues, the oldest findings, the risk, advisory and upgrade documents, the customer report's estate table, the sustainability scores and the Security Posture, Handover, Success Plan, Problem Statement and Risk Remediation documents all list each cluster, grid or array once. Where a unit's nodes run different releases, the fix lines name the node. When two nodes of one cluster carry the same name, the serial number tells them apart.
- Figures that belong to the cluster are no longer repeated per node: platform capacity headroom and drive inventory (shown once when identical on every node, added up when the nodes differ), the NAS/SAN/snapshot split, platform files and upgrade history; power draw and heat (node figures) are added up per unit. DR, HA and feature-adoption coverage and the ransomware-protection count are per cluster. Genuinely node-level data stays per node: contracts and renewals, adapters, SP/BMC and BIOS firmware, LIFs and health scores.

## 5.6.331 (2026-10-12)

### Added
- Cluster-level reporting carried through the rest of the interface and the documents. Technical Audit: the risk list is grouped per cluster, grid or array, each risk appears once, and a risk on only some nodes says '⚑ node-specific: only on <node>'; the system picker lists one entry per cluster, grid or array (its nodes only when there is more than one) and the Support & Ops and Customer Success pickers list single-node units once, as 'Array: ...' or 'Grid: ...'. The Selected line, the contracts tile and the customer portfolio count clusters, grids and arrays and give the node count.
- Documents: scope counts read '556 clusters, 16 grids, 321 arrays (1,808 nodes in all)'; the ranking of systems by issue severity, the Technical Risks, Security Advisories and OS Upgrade Roadmaps documents list each cluster, grid or array once instead of once per node.

## 5.6.330 (2026-10-12)

### Added
- The Overview now reports one row per cluster, grid or array instead of one row per node: 1,808 node records become 556 ONTAP clusters, 16 StorageGRID grids, 321 E-Series arrays and 84 StorageGRID nodes that cannot be placed in a grid. A StorageGRID grid or E-Series array carries a badge and is never called a cluster; the KPI tiles, the table, Needs Attention, What changed, Known exploited vulnerabilities and Unowned drives all count and list these units. A risk found on both nodes of a pair counts once, a contract shows its most urgent node, and the table defaults to the units with the most critical and high risks (50 rows, with a button for the rest).
- Node-specific issues stay visible: a unit with a hardware or node-firmware finding on only some nodes, nodes on different releases, or nodes of different models is marked 'node-specific' with the detail in the tooltip, and a click on a multi-node row lists its nodes. Known exploited CVEs say 'N of M nodes' where only some nodes are affected. Unowned drives are counted per cluster (nodes of a cluster share their drives, so the count is the largest a node reports, 59 rather than 121).
- The Technical Audit node strip no longer files StorageGRID nodes under 'No cluster name reported' (it says 'StorageGRID nodes (grid not identified)'). What changed, Known exploited vulnerabilities and Unowned drives fold to a header and one summary line (the choice is remembered), to make the Overview less busy.

## 5.6.329 (2026-10-12)

### Fixed
- Switching between light and dark mode left the charts with the old theme's text colours: the efficiency doughnut and the capacity, risk trend and projection charts kept dark labels and values on the dark background (and the reverse) until their data changed. Every chart is now recoloured when the theme changes, and the doughnut's centre text and legend follow the theme.

## 5.6.328 (2026-10-12)

### Added
- The Unowned drives card and brief section now carry full detail per system: cluster and serial, customer and site, model, release and HA configuration, the number of unowned drives or partitions (Active IQ's risk text states it: 121 across the 21 systems), severity, first and last seen dates, days open, support contract state and end date, last AutoSupport, health score, and a link to NetApp's storage disk assign documentation. This corrects the card's earlier statement that Active IQ gives no count.

## 5.6.327 (2026-10-12)

### Added
- New Overview card 'Unowned drives': lists the systems for which Active IQ raises 'Unowned drives or partitions present' (21 in the current cache), with customer, model, release and how long the risk has been open, a note where the DS460 ownership rule is also broken, and a copy button. It also prints as a section in the Security Posture Brief. Active IQ's API has no drive owner, container type or auto-assign field (checked against the live schema), so the card says that it knows only that unowned drives exist and gives the array command to list them.
- The hardening scorecard's 'check on the array' table gains disk auto-assign: storage disk option show -fields autoassign; storage disk show -container-type unassigned.

## 5.6.326 (2026-10-12)

### Fixed
- Findings about the Unified Manager installation itself (for example OCUM end-of-version-support, ONTAP not supported by the detected Unified Manager, AIQUM database issues) are no longer listed against storage controllers; they move to the not-applicable list with the other findings that concern a different product. The pattern is data (otherProductFindings in resolution_rules.json).

## 5.6.325 (2026-10-12)

### Fixed
- Only what applies to a system is flagged against it. An advisory that lists no affected product but has NetApp's not-affected table (for example the September 2026 IBM Cognos advisory) was attached to 980 systems; it is now treated as not applicable. The known exploited vulnerabilities check no longer counts the SANtricity ActiveMQ CVE (CVE-2023-46604) on 27 E-Series and StorageGRID systems: that advisory concerns Web Services Proxy and the vCenter plug-in, not the controller software, so such products are no longer matched to SANtricity OS. Findings Active IQ reports are checked against the advisory's product list in the known exploited view too.
- The header chip now shows the number of distinct advisories (it counted duplicates), and its KEV figure is the number of known exploited CVEs affecting your systems, the same as the Overview card, with a tooltip saying so. The card's fix note now reads 'lowest fixed release on its own line, else the next line up'.

## 5.6.324 (2026-10-12)

### Added
- The known exploited vulnerabilities check now covers every KEV CVE that NetApp has an advisory for, not only the 13 ARIA happened to have loaded: NetApp's advisory index names 84 of the 1,739 CISA KEV CVEs, and ARIA now requests all of them. Result on the current fleet: 9 known exploited CVEs on 392 systems (it was 4 on 365). New confirmed exposures: CVE-2023-46604 (Apache ActiveMQ) on 27 SANtricity systems, fixed in SANtricity OS 11.81, and five Linux kernel CVEs on the BMC firmware (CVE-2023-0266, CVE-2021-22600, CVE-2022-0185, CVE-2022-0847, CVE-2024-1086) on 6 to 20 systems each.
- BMC firmware advisories are now decided per system: the fixed firmware is read from the advisory's download file names (such as BMC_FW_308-04160_13.10P1.zip) for the system's own model, and the system is listed when its BMC firmware is older.
- The card and the Security Posture Brief list the other KEV CVEs NetApp has advisories for (75) and why each is not counted: cannot be confirmed because the advisory publishes no fixed release for the product, no usable advisory data, already fixed or fixed only on older release lines, or no system in scope runs an affected product.
- Product matching: "Data ONTAP Edge" (the old virtual edition) and components such as the Antivirus Connector, SMI-S Provider, Manageability SDK, VASA Provider and 7-Mode are no longer treated as ONTAP the array. That removed 1,296 false matches for CVE-2017-1000253 and most of the Heartbleed matches.

## 5.6.323 (2026-10-12)

### Added
- New "Known exploited vulnerabilities (CISA KEV)" card on the Overview tab, and the same section in the Security Posture Brief. For the systems in scope it lists each CISA KEV CVE with when it was added and its federal due date (and how many days past), the products, the number of systems and customers, the evidence, and the fixed release on each system's own release line. "Show systems" lists the systems grouped by customer (each opens in Technical Audit) and "Copy" copies the list.
- A system is listed against a KEV CVE only on evidence: Active IQ reported the CVE on it, or NetApp's advisory lists a fixed release for its product and the installed release is below the fix on its line. Advisories that name other products, releases that are already fixed, and advisories that publish no fixed release for the system's product are not counted as exposure; the card says how many were left out.
- The "No CISA KEV Active Exploitation Alerts" check, and the per-system version of it, now use the same evidence. Before, they matched nearly every ONTAP system (1,285 of 1,296) to three KEV CVEs, two of which are about other NetApp products (the ONTAP Select Deploy utility and Cloud Backup); the evidence-based result is 4 CVEs on 365 systems. Scores that include this check will rise accordingly.
- The CVE index no longer marks every CVE in a multi-CVE advisory as known exploited because one of them is.

## 5.6.322 (2026-10-12)

### Fixed
- The risk count beside each customer and group in the sidebar now says what it counts. Its tooltip gives the number of open risks, the systems they are on and the split by severity (critical, high, medium, low, best practice), and clicking it opens Technical Audit for that customer or group. Risks acknowledged in Active IQ are not counted, because they have been accepted; the tooltip says how many were left out.
- The counts beside customers and groups used to go stale: the sidebar redrew only when its lists changed, so risks and cases that arrived afterwards (advisory matching, generated StorageGRID findings, an acknowledgement) left the pills out of date (48 of 56 differed from the data 15 seconds after load). It now redraws when the totals change.
- The customer and group pills no longer put a name inside the text of a click handler, so a customer name with a quote cannot break them.

## 5.6.321 (2026-10-12)

### Fixed
- The support-case counts beside customers and groups in the sidebar, and the "Open" badge on each system in the systems table, counted every case ever raised, closed ones included (one customer showed 619 where 12 are open; across the fleet 1,605 cases of which 49 are open). They now count only open cases, using the same definition as the documents: not closed, resolved or cancelled, and not still being set up. Statuses such as Open - Active, Open - Customer Action, Open - Awaiting TSE and Solution Proposed count as open.

## 5.6.320 (2026-10-12)

### Fixed
- A JavaScript error ("Invalid or unexpected token") appeared on the Technical Risks tab. The Acknowledge and Mark Mitigated buttons wrote the risk title inside the text of an onclick handler, and 22 risk titles contain a double quote (for example AutoSupport "-to" parameter includes ...), which cut the handler short. The buttons now carry the title in data- attributes, which hold any character, in the Technical Risks tab and in the Technical Audit risk detail. Checked by compiling every inline event handler (about 65,000) on every tab, with none failing, and by clicking a button whose title holds a double quote, an apostrophe, angle brackets, an ampersand and a line break.

## 5.6.319 (2026-10-12)

### Added
- Risk acknowledgement, rebuilt. The write is now made by the server, with the token of the Active IQ account that owns each system, instead of from the browser (which only held one token and could write with the wrong account). Acknowledging a risk now offers Active IQ's own five justifications (resolution planned, system to be decommissioned, risk allowed for this system, workaround applied, other), a comment, and an optional expiry date. One risk can be acknowledged on several systems in one go, with a checklist of the systems in scope, a "this customer" shortcut, a count of customers in the confirmation, and a limit of 500 systems at a time.
- An acknowledgement can be withdrawn from ARIA (the same mutation with the flag off), from the Technical Risks tab and from the risk detail in Technical Audit. Acknowledged risks show a badge with who, when, why and the expiry. Every change is recorded in a log (Acknowledgements made from ARIA) with an Undo button. POST /api/risk/ack has a dry-run mode that checks the owning account's token without changing anything, and is administrator-only.

## 5.6.318 (2026-10-12)

### Fixed
- Light theme readability pass, found with an automated contrast audit that reads every visible piece of text and its background on every tab. Headings, values and port or SVM names that were written in white on the card background (invisible on a white card) now use a strong-text colour that is white in dark mode and near-black in light mode. Amber, green and badge text that scripts write into style attributes now maps to readable shades in light mode. The case-count badge in the system table (orange text on a blue fill) is legible in both themes. Dark grey inset panels become a soft tint. Small text on tinted status badges is now at least 4.2:1 against its background, and almost everything is above the 4.5:1 AA level.

## 5.6.317 (2026-10-12)

### Added
- Light theme. The sun/moon button in the header switches between dark and light, and Settings > Connection > Appearance offers Dark, Light or Match system. Dark stays the default and looks exactly as before (checked by comparing screenshots of the main tabs before and after: the only differences are the new button and the Appearance card). Light uses a soft cool-grey page, white cards with gentle shadows, a deeper sky-blue accent and darker status colours that stay readable on white. Charts, dialogs, badges and the header follow the theme. The rear-panel drawings keep their dark hardware colours in both themes. The choice is remembered, and it is applied before the page paints so there is no flash of the wrong theme.
- Support & Ops and Value & ROI no longer write every system name into the page header when a large scope is selected (1,808 names, 33,000 characters, which pushed the page apart); they show the first six and the count, with the first sixty in the tooltip.
- Repository guard (tools/guard_sensitive.py): ordinary technical words (for example "storage" or "primary") are no longer treated as sensitive harvested terms. A harvested field that was literally "Storage" made the guard match ordinary text in hundreds of places and block commits until the term list was next rebuilt.

## 5.6.316 (2026-10-12)

### Added
- New tool tools/verify_rear_panels_reverse.py: draws each platform with nothing reported and lists every fixed port the drawing shows that NetApp's install, cabling and setup pages for that platform never mention. It complements tools/verify_rear_panels.py, which checks the other direction (every documented port has a place on the drawing). It reads only public NetApp documentation.

## 5.6.315 (2026-10-12)

### Added
- New page docs/OFFLINE.md describing the offline and dark-site path (importing an AutoSupport bundle for a customer who does not send AutoSupport to NetApp): how to use it, what the importer reads, and what it does not give (Active IQ's own risk engine, health score, cases and contracts).
- The hardening scorecard's "not reported by Active IQ" list gains the isolated recovery copy (a vault SnapMirror relationship or SnapLock) and a tested restore, with the commands that show them on the array.

## 5.6.314 (2026-10-12)

### Added
- New "Connection check" card in Settings. It tests, without changing anything: the configured accounts, the system proxy, name lookup and TLS to the Active IQ REST and GraphQL services, the clock against Active IQ's, the last harvest of each account and any harvest warnings, and whether a local reference file is present. "Also test the tokens" asks Active IQ to accept each refresh token and reports only the HTTP status. Each failure comes with a plain-language fix: a rejected token, a proxy that answers for Active IQ, a security gateway re-signing HTTPS, or a wrong clock.
- The sync-failure message no longer tells you to restart the launcher; it points to the connection check.

## 5.6.313 (2026-10-12)

### Added
- Automatic update settings are now shown. Active IQ reports, for each system, whether security files, storage firmware, SP/BMC firmware and system files (such as the disk qualification package) are installed automatically or only notified. ARIA collected these but never displayed them. The hardening scorecard has three new controls for them: a system set to notify-only counts as a gap (an administrator has to act), a system set to automatic does not, and a system that reports nothing is counted apart as not reported, never as a pass.

## 5.6.312 (2026-10-12)

### Added
- New security hardening scorecard on the Technical Audit tab and in the Security Posture Brief. Ten controls (ransomware protection, snapshots on all data volumes, Vscan, open NFS export rules, self-encrypting drive locking, cluster peering encryption, remote configuration backups, NTP and DNS redundancy, open critical or high advisories) each tied to the Active IQ check that evidences a gap, with the systems that have one and the NetApp reference.
- The wording is exact: "no gap raised" means Active IQ ran its check and raised nothing; it does not confirm the setting. Controls Active IQ does not report (multi-admin verification, administrator authentication, TLS and FIPS settings, audit logging, login banner and timeouts) are listed separately with the command that shows their state on the array, and are never scored.

## 5.6.311 (2026-10-12)

### Added
- Success Plans now show measured outcomes. When a suggested plan is adopted, ARIA stores the systems it covers next to the baseline metric. The Success Plans tab then shows, per plan, how many of those systems are no longer affected, whether the finding that triggered the plan no longer applies ("target met: consider closing"), and plans not updated for 60 days or more.
- The plan dialog has an outcome panel: the metric from baseline to now, and the systems no longer affected, still affected, no longer in the data, and newly affected. "Add this evidence to the notes" puts a dated evidence sentence in the notes field; nothing is sent to Active IQ until you save the plan, as before.
- Closing a plan now keeps its record with the result at closing instead of deleting it, so closed plans still show their outcome.
- Account documents that list the account's Success Plans now include a table of outcomes: metric at adoption and now, systems no longer affected, and the result.
- Plans adopted before this version have the metric only; the covered systems are recorded from now on.

## 5.6.310 (2026-10-12)

### Added
- New "What changed" card on the Overview tab, with a 7, 14, 30, 60 or 90 day window, for whatever scope is selected. Newly raised risks come from the live data (Active IQ dates every risk on every system), listed by risk with the number of systems. Under it, a comparison of the latest daily snapshot with an earlier one: OS and SP/BMC version changes, contract and ransomware-protection flag changes, risks that went away, and watchlist moves.
- The comparison is honest about its data. Earlier harvests covered different systems and watchlists, and some stored no risks, so it picks a snapshot with comparable coverage when one exists and says how many systems are in both. Added or removed systems and risk count changes are reported only when the coverage supports it; otherwise a note says why.
- Daily snapshots now also record each system's risk ids, SP/BMC version and watchlists, so "risks resolved" and "moved between watchlists" fill in from 12 October 2026 onward.
- The Value report carries the same section, "Progress, What Changed", with the complete list of newly raised risks.

## 5.6.309 (2026-10-12)

### Fixed
- A system proxy that cannot be authenticated to (common on macOS: VPN and security gateways) answered the Active IQ token request with HTTP 401, which looked like a rejected refresh token and left the app with no data. A 401 or 407 that comes back through a proxy is now retried once without the proxy; when that works, ARIA keeps going direct (a log line says so). Setting ARIA_NO_PROXY=1 forces direct connections from the start. Resolved watchlist names are now merged into aiq_config.json across accounts instead of one account overwriting the other's.

## 5.6.308 (2026-10-11)

### Fixed
- Action Plan generation crashed with "Cannot read properties of undefined (reading 'findIndex')" in calculateUpgradePath — same root cause as 5.6.307's MetroCluster ISL fix: the server's reference-file overlay only adds a platform to SOFTWARE_VERSION_DATABASES once version_catalog.json has entries for it, so on a new/early install a StorageGRID or SANtricity system in the fleet could have no catalog key at all (not an empty list — missing outright), crashing the whole plan. ontap/storagegrid/santricity now always exist as arrays; a platform with no catalog yet falls back to the existing generic upgrade-steps text instead of throwing.

## 5.6.307 (2026-10-11)

### Fixed
- A new install failed its first sync with "Cannot read properties of undefined (reading 'maxPacketLoss')". Without the local reference file, the server supplies only part of the MetroCluster requirements (no ISL block), and the remediation text for a MetroCluster ISL risk read the missing block. The ISL block now always exists, and the text falls back to the figures it already states (0.01% packet loss, 3 ms jitter, MTU 9216). Checked by loading the app with no local reference file and building the remediation plan for every risk of the fleet (28,781 risks, no errors).

## 5.6.306 (2026-10-11)

### Fixed
- A first harvest on a new install no longer ends in an empty page. The page used to stop watching after 20 minutes; on a large fleet the harvest was still running, the cache was still empty, so it showed nothing and never looked again until the page was reloaded. It now keeps watching with no time limit, shows what the harvest is doing (account N of M, current step, elapsed time), loads the first account as soon as it is cached, and refreshes itself when the remaining accounts finish. /api/sync-status carries a progress block for this.

## 5.6.305 (2026-10-11)

### Added
- New check: known issues of network and I/O card firmware. A rule names the card by part number, the model families and the affected firmware (first rule: CFDIAGS-40, the X60132A 4-port CX7 25GbE module on firmware 28.49.1014, where boot_diags fails to initialize the card). The adapter inventory is checked on every system; a match shows in the installed-cards table and in the Firmware Currency deliverable, which also says how many cards were checked and that none was affected when that is the case. Family names match exactly (A30 does not match A300).

## 5.6.304 (2026-10-11)

### Fixed
- Installed cards table: the onboard devices are no longer each flagged as 'N of M ports reported' (slot 0 is every onboard device together, and storage-shelf, service-processor and internal ports are in the inventory but not in ONTAP's network port list); one note gives the onboard totals. A numbered slot whose card has no port in the network port list is now described as that, not as a disagreement, with the reasons it can be normal.

## 5.6.303 (2026-10-11)

### Fixed
- The Enrichment Log now shows the date as well as the time each entry was fetched (cached entries date from an earlier day), and under each summary says what was added: the CVE, advisory and bug identifiers, and the first known-issue and what's-new titles. The catalogue entry says what it is.

## 5.6.302 (2026-10-11)

### Fixed
- A refresh token with a trailing newline, spaces, quotes or a 'Bearer ' prefix (easy to pick up when pasting) was sent as it stood and Active IQ answered 401. The token is now cleaned before use.
- A rejected token exchange now logs the server's reason (status, host, token length, response text, never the token) instead of only 'HTTP 401'.
- An account whose harvest fails (most often a refresh token Active IQ no longer accepts) is now shown as a warning in Settings > Data & Sync until a harvest of that account succeeds; before, its old data was shown as if it were current.
- Rear panel: a table of the installed cards from Active IQ's adapter inventory (slot, card, type, ports, firmware, documented role of the slot) with a check where the inventory and the reported ports disagree, or a note when Active IQ reports no inventory.

## 5.6.301 (2026-10-08)

### Fixed
- Opening or reloading the app started a full background harvest whatever the cache age. A page load now re-syncs only when the cache is older than the auto-refresh interval (an hour when auto-refresh is off).
- The cache metadata has its own table (`harvest_cache_meta`): it sat after the 140 MB result in the same row, which cost about 8 seconds per status poll and page load.
- `/api/harvest` is built once per cache version and sent gzip-compressed (about 180 MB becomes 22 MB).
- A harvest records the seconds per phase (log line and `phaseSeconds` in the result).

## 5.6.300 (2026-10-08)

### Added
- The minimum safe release per ONTAP line is used: fleet and per-system checklist item, Minimum safe column and summary in the OS Upgrade Roadmap, a note on the upgrade card and a text-report section. Upgrade targets are never below it (125 raised, including systems Active IQ reports as up to date).
- Firmware and upgrade-path known issues in `resolution_rules.json` (`firmwareKnownIssues`, `upgradePathKnownIssues`): CFBMC-8277, CFBMC-6454, CFBMC-2358, CONTAP-799924, from the NetApp Reference Library.
- `docs/LIBRARY_HARVEST_ROUTINE.md` and a weekly scheduled job; `tools/library_manager.py --unharvested / --mark-harvested`; Settings > Data & Sync shows the library entries not yet harvested.

### Fixed
- The "recommended is never below the highest installed" firmware rule ignores a lone far-higher backup-image reading.

## 5.6.299 (2026-10-08)

### Fixed
- Code audit (ESLint, pyflakes, tests, a smoke run of all 21 documents): StorageGRID software node rear panel ReferenceError; duplicated `end_headers` (API answers had no cache header); version text sorted as text in two firmware lookups and several version lists; viewers can use the library status, search and document routes; library `Source:` links accept only http(s); dead fix-floor code and a duplicate field removed.

## 5.6.298 (2026-10-08)

### Added
- `tools/netapp_docs_versions.py` also reads the newest ONTAP tools for VMware vSphere version (10.6) from NetApp's release-notes page; Settings > Data & Sync lists it as ahead of the compatibility table (10.3).

## 5.6.297 (2026-10-08)

### Fixed
- A system on ONTAP 9.16.1 was told to upgrade to at least 9.13.1P20 in the remediation plan: the plan passes a copy of each finding that had lost its link to its system, so the installed release was unknown and the lowest fixed release was picked. The system is found by serial number now, and an unknown release lists the first fixed release of each line. No finding in the fleet (32,539 checked) recommends a lower release or another line.

### Added
- `tools/derived_reference.py` derives the remaining hand-kept reference tables from data ARIA collects: latest release per ONTAP line, minimum safe release per line (advisory fixed releases), current platforms, upgrade caveats and MetroCluster feature versions (release notes), Trident note. Harvests record `data/fleet_evidence.json`.

## 5.6.296 (2026-10-08)

### Fixed
- The advisory scanner now also reads the NetApp list ordered by publication date. After NetApp re-dated thousands of old advisories on 7 October, the 400 most recently updated were all old ones and new advisories were missed (20 added at once).
- Recommended SP/BMC and BIOS versions are never lower than the highest version installed on that model in the fleet (a stale hand-kept baseline overrode Active IQ; 495 cases of installed-newer-than-recommended), and release versions are compared numerically.
- The Trident interoperability check no longer skips silently when the recommended version (26.06.1) is more precise than the table's key (26.06).

### Added
- `tools/eoa_list.py` reads the end-of-availability platform list from docs.netapp.com (16 platforms were missing).
- `tools/netapp_docs_versions.py` reads the newest Host Utilities, SnapCenter, Veeam, Proxmox VE and vSphere versions and Settings > Data & Sync lists the integrations whose newest release is ahead of the compatibility table.

## 5.6.295 (2026-10-08)

### Fixed
- CISA KEV status is read from CISA's catalog by CVE id. It was read from a field the per-system advisories never carry, so the KEV check passed for every system and no CVE showed as exploited.
- The header KEV count and the severity summary ended early (KEV 0, 25 of 686 advisories) when one local advisory entry had no CVE list; each row is handled on its own now.

## 5.6.294 (2026-10-08)

### Added
- ONTAP release highlights are built from docs.netapp.com What's new pages by ARIA itself (`tools/ontap_release_notes.py`).
- ARIA's scanner data is applied over `data/reference_library.js` at load (release list, EOA dates, IMT versions, switch firmware baselines, release highlights), so a fresh install does not start with empty tables.
- Harvest guard: three attempts at the watchlist lookup; customers and sites lost in a result that dropped 10% or more are kept from the previous harvest; warnings are shown in Settings > Data & Sync.

## 5.6.293 (2026-10-08)

### Fixed
- The reference refresh message states how long each part takes (the knowledge-base crawl can take an hour).

## 5.6.292 (2026-10-08)

### Added
- Settings > Data & Sync: Reference Data & NetApp Library card with the age of every reference source, a stale warning, a refresh-everything-now button, and a keyword search over the NetApp Reference Library folder (auto-detected on Windows and macOS or set by path; read-only; no AI, no network, no sign-in). New `tools/library_manager.py`.

### Fixed
- The browser's release list came from a cache row that never expired (no ONTAP 9.19.1 for weeks); the newer of the cache and the scanner's file is used.
- The enrichment and auto-refresh schedulers were locals of `main()`, so handlers saw none (status "disabled", manual scan failed). They are module-level now, and a manual refresh ignores the fresh-file skips.

## 5.6.291 (2026-10-07)

### Changed
- The Customer Report lifecycle table uses the same-line upgrade target like every other document; the per-row upgrade note is short, with one explanation under the roadmap heading.

## 5.6.290 (2026-10-07)

### Changed
- Fixes for bugs, vulnerabilities and other findings default to a P-release on the release line the system runs; findings with no published fix name the newest known release on that line.

## 5.6.289 (2026-10-07)

### Changed
- Upgrade targets stay on the release line the system runs (newest known release on it), with Active IQ's cross-line recommendation shown as an option. Out-of-support lines still use Active IQ's target.

## 5.6.288 (2026-10-07)

### Changed
- Word tables: MET and MISSED are coloured in the SLA matrix, columns are never narrower than their longest unbreakable word, and the risk-age section has a Longest open heading. Checked by regenerating all documents for one customer and opening them in Word.

## 5.6.287 (2026-10-07)

### Changed
- Swept the other documents for column layouts that Word showed as headings and plain lines. The SLA compliance matrix, the portfolio benchmark and the Handover propensity list are tables, and a column header directly above its rule line is no longer read as a sub-heading.

## 5.6.286 (2026-10-07)

### Changed
- The SVM and LIF section's Per-System Summary is one table (System, SVMs, LIFs, Protocols, Health) with one row per system. It was a line of text per system, which Word turned into a mix of bold headings and shaded blocks. In Word reports the Health column is colour-coded: green for healthy, amber for non-homed LIFs, red for LIFs down or degraded.

## 5.6.285 (2026-10-07)

### Changed
- Recommendation scores in the Word reports are bold and colour-coded with the same bands as the on-screen view: green from 80%, amber from 50%, red below. This covers the '[Score N%]' tags beside each recommendation, the 'Active IQ score N%' line in each finding, and the Score column of the TAM Recommendations summary table.

## 5.6.284 (2026-10-07)

### Fixed
- NetApp advisory data is refreshed only when NetApp changes it. Each stored advisory remembers the date NetApp last updated it; the daily index of NetApp's advisories carries the current dates, and only advisories that are new or whose date differs are fetched again. Before, an advisory was stored once and never refreshed, so a fix or severity NetApp added later would never have appeared.
- The advisory loader retries (up to five times, 30 seconds apart) when the server is still starting or unreachable, instead of giving up until the next page load.

## 5.6.283 (2026-10-07)

### Fixed
- The shelf-module firmware table (IOM, NSM, PSM, ESM) is retired. It disagreed with Active IQ for every module (IOM12 0260 against Active IQ's 0412). A module's recommended release is now Active IQ's own figure for that system, and 'not reported' when Active IQ gives none. Switch firmware baselines are unchanged.
- NetApp's manufacturing test units (systems named MFG_TEST_..., one with a ship date in 1900) that Active IQ lists under a customer are left out of every list and total; they are not the customer's systems.
- A system that does not report ARP or HA status is no longer counted as a pass. It leaves that check's total, so 'ARP 6/6 (applicable)' means six systems confirmed on, and the single-system checklist shows 'not reported' instead of OK.
- The reporting tables mirror a system once even when two Active IQ accounts both report it (38 systems were counted twice), and a recorded age outside 0 to 30 years (one system had -7,973) is stored as unknown.
- Data files nothing reads (the tam_* and firmware probe files and the advisory database backup) were moved to data/archive_unused instead of sitting beside live data.

## 5.6.282 (2026-10-07)

### Fixed
- Data audit against NetApp's own sources. ARIA now downloads NetApp's complete advisory index each day (about 4,500 advisories, mapped CVE to advisory) and every advisory a finding names, so any finding or advisory entry that names a CVE is checked against the real advisory, whatever its source. Hand-entered rows are replaced by the real advisory's title, severity and CVSS score, or dropped when no NetApp advisory backs them: 9 advisory IDs in the local database do not exist, 6 rows paired a CVE with the wrong advisory, 15 rows had invented IDs and a generic link, and the reference library's own advisories included three CVEs NetApp has no advisory for (CVE-2025-27082, CVE-2025-22399 and a Microsoft CVE, CVE-2026-20833) and one (CVE-2024-50379) whose real advisory affects only the HCI compute node, not ONTAP.
- Findings ARIA builds itself from its reference library are kept only when NetApp's advisory names ONTAP (or the system's own software) as affected, so an advisory that names no product yet no longer produces a finding on every system (852 systems for CVE-2026-4747).
- End of availability: the finding named the platform 'ONTAP' instead of the model and fired for dates still in the future. It now names the model (for example 'Platform AFF-A800'), and the checklist's hardware row uses Active IQ's own date for each system first; the hand-compiled table disagreed with Active IQ on most models and omitted several.
- Active IQ Talking Points are a table, one row per system (age, highest-use aggregate, cluster capacity, system capacity, next best action) instead of one long stream of sentences. Active IQ quotes a system's age in two places and the figures can differ (0.93 and 1.13 years for one system): when they differ the age shows as Active IQ's rounded age with both figures, so one system no longer has two ages.
- Knowledge-base links: 277 of 854 were pages NetApp does not serve (205 'gap analysis' links and 9 'feature' links were addresses the scanner guessed). They are removed, gap-analysis entries point at the real Interoperability Matrix Tool, and a feature page is added only when NetApp serves it.
- Remediation Tracker: open, untouched items for findings Active IQ no longer reports (the tracker held 6,653 from one import in August, 220 citing advisories NetApp does not publish) are left out of the list and figures, with a 'No Longer Reported' count.

## 5.6.281 (2026-10-07)

### Fixed
- Findings ARIA made up are no longer listed. ARIA's reference library produced its own 'Security' findings (a version range matched against hand-written advisories) and its own platform end-of-availability finding, and added them to every system in range alongside what Active IQ reported: about 4,100 security findings on 898 systems in the largest fleet. 513 cited advisories NetApp does not publish, 465 were for releases that already have the fix, and the end-of-availability note duplicated Active IQ's own on systems where Active IQ reports it. A finding Active IQ did not raise is now kept only when a real NetApp advisory confirms it for the installed release; the documents say how many were left out.
- Advisory entries built from a finding that is no longer listed go with it (one account, for example, still cited three advisory IDs NetApp does not publish).
- A finding with no published fix names the system's single upgrade target even when Active IQ reports no recommended release. One report said 'upgrade to a release that contains the fix' for a system whose other documents said 9.15.1P20.
- 'Total Risks' in the Handover Brief and Security Brief now says how many best-practice findings it leaves out, so it no longer reads as a different total from the best-practice count elsewhere.

## 5.6.280 (2026-10-07)

### Fixed
- Findings that Active IQ last reported more than two weeks ago, on a release that already contains the fix, are hidden as resolved by an upgrade (50 findings on 28 systems in the largest fleet). The documents say how many were left out. Findings with a recent date, or no date, stay listed under the 'check in Active IQ' action.
- Security Advisories reports name each advisory by its NetApp ID with the CVEs it covers (for example 'NTAP-20260610-0001 (9 CVEs: ...)') and say '2 advisories covering 10 CVEs' instead of '2 advisories' above a list of 10 CVE numbers. Entries that were labelled 'N/A' or with an Active IQ risk number ('NTAP-3709') now show the real advisory ID or title.
- Knowledge-base and bug notices (for example the PFC and NVMe deallocate notes) are listed as notices, separate from security advisories, in the Security Advisories report and its summary counts.
- An advisory entry with no advisory ID is looked up through its CVE, so it gets the same fixed-release or workaround line as every other finding instead of generic text.

## 5.6.279 (2026-10-07)

### Fixed
- Advisories that do not exist: the local advisory database held hand-entered rows with advisory IDs that NetApp does not publish (they return 'not found'), with placeholder ranges ('9.0 to check advisory') that matched every system. Nine such IDs produced about 3,100 system-advisory entries across the fleet (one, 'Intel Ethernet Controller Info Disclosure', on 832 systems). ARIA now checks every database advisory against NetApp's own advisory service and drops those it cannot find; the documents say how many were left out.
- Impossible capacity figures: used capacity above 100% (for example '809% used', '-709% free') came from physical-used compared with usable capacity, two figures that do not always describe the same thing. Headroom, the used-capacity lines and the runway now use Active IQ's own utilisation figure first, and a computed figure that is not between 0 and 100 is not printed. Systems at 6% used no longer appear in the red capacity zone with no runway.
- 'Up to date' and 'needs an upgrade' no longer contradict each other: a system counts as on a current release for the OS Currency figures and the checklist only when NetApp's advisories also need no newer release (43 systems Active IQ called up to date still had fixes available in a later release). The checklist row names the release needed.
- Findings that Active IQ still reports although the installed release is at or beyond the fixed release (731 findings on 525 systems in the largest fleet) are one 'check in Active IQ' action instead of being counted as upgrade work, and each says Active IQ still reports it.
- ARIA's own stock sentence ('Upgrade to ONTAP x which includes the patch') is no longer quoted as the recommended action.

## 5.6.278 (2026-10-07)

### Fixed
- Advisories matched to a system by software version are no longer listed when the installed release already contains the fix. The local advisory database holds some entries with a placeholder range ('ONTAP 9.0 up to current, check advisory'), which made every ONTAP version look affected, so systems on 9.16.1P13 were listed for fixes released in 9.16.1P4. ARIA now compares the installed release with the fixed releases in NetApp's own advisory (fetched automatically) and drops those advisories. The documents say how many were left out and why. Findings that Active IQ itself raised stay listed and say what to confirm.

## 5.6.277 (2026-10-07)

### Added
- Every failing row of the Operations & Security and Data Protection & Lifecycle checklists (Value & ROI tab) opens when clicked and lists every system that fails the check, with the value that fails it (installed and target release, percent free, days left on the contract, open case counts, and so on). Before, only two examples and a '+N more' count were shown.
- Commit hooks: a commit-msg hook removes, and the pre-push hook refuses, any commit that lists a tool as author or co-author.

## 5.6.276 (2026-10-07)

### Fixed
- One upgrade target per system, used by every document. The highest of the minimum fixed releases of a system's findings, each taken on the branch it runs, is the system's target (for example 9.16.1P9 instead of separate actions for 9.15.1P16, 9.15.1P19, 9.15.1P20 and 9.16.1P9). The Corrective Actions in the Email, Handover, MSP, QBR, Problem Statements, Solution Proposal, Success Plan and Risk & Remediation documents, the Security Fix Floor, each finding's resolution line, the Security Brief CVE matrix and the OS Upgrade Roadmap all state that same figure. Active IQ's recommended release is shown beside it as a separate, labelled figure.
- A finding with no published fix no longer proposes a different upgrade than the system's target: it names the target and says Active IQ's recommended release separately.
- Security Fix Floor is stated per product line (ONTAP, SANtricity OS, StorageGRID) instead of one 'highest requirement' across products, and the cross-site parity figure is labelled as the highest of Active IQ's recommended releases.
- 'Systems' means the systems Active IQ monitors in every document. StorageGRID nodes named only by a grid's node list are stated beside the count, not added to it (the Sales Proposal and Security Brief used to say 11 where other documents said 8).
- Advisories named by a system's own advisory list are fetched too, so no document prints 'None at this time' as the fix for a CVE; database text that is itself an upgrade instruction is no longer labelled a workaround.
- The Prioritized Technical Risks and Security Advisories reports state how many findings were left out as not applicable and show the recommended action per issue. A remediation plan with no steps from Active IQ is built from the resolution and the guidance it links instead of showing an empty list.

## 5.6.275 (2026-10-07)

### Added
- Every risk, CVE and advisory now carries a one-line RESOLUTION for the system it was raised on, worked out by the engine and shown in the Risks view and its remediation dialog, the Security Posture Brief and CVE matrix, the Technical Risks and Security Advisories Word reports, the Top Corrective Actions, change tickets, implementation plans, success plans and the configuration and best-practice findings. Examples: 'Upgrade ONTAP to at least 9.12.1P19 (now 9.12.1P12)', 'Workaround: Disable remote login', 'Update disk firmware', 'Plan a hardware refresh'. It uses the minimum fixed release on the system's own branch, the NetApp advisory's published workaround for the product that system runs, and Active IQ's own fix data, in that order.
- Advisory data is fetched automatically: the server reads each NetApp advisory a finding refers to (affected products, fixed releases per product, workaround) from NetApp's advisory service in the background, caches it (data/advisory_resolutions.json) and serves it at /api/advisory-resolutions, so a new advisory is handled the day Active IQ raises it. How products are matched and worded is in resolution_rules.json (a copy in data/ overrides it); edit it and reload the page, no restart and no code change.
- Findings that do not apply are left out. Active IQ attaches advisories that list only Unified Manager, HCI or other products to ONTAP controllers (28% of the ONTAP findings in the largest fleet checked, and most StorageGRID ones). They move to a not-applicable list, stop counting in scores and documents, and each document that is affected says how many were left out and why.
- Word reports: the Security Brief fix lines are separate labelled rows (Fixed In, Upgrade To, Workaround) instead of one paragraph, and the Word styles know the new Resolution and Workaround labels.

## 5.6.274 (2026-10-07)

### Fixed
- StorageGRID appliance nodes carry the appliance model from the grid node list (SG5860, SG5712, SGF6024, ...) in every deliverable, report, ticket and table. Active IQ's storage controller model (4000, 2806, 5700) is kept as the controller model; nodes Active IQ files as E-Series keep their E-Series analysis.

## 5.6.273 (2026-10-07)

### Fixed
- The model badge beside the rear-panel title showed the storage controller model (4000, 2806, 5700) for StorageGRID appliance nodes; it now shows the appliance model from the grid node list (SG5860, SG5712, SGF6024, ...).

## 5.6.272 (2026-10-07)

### Fixed
- SGF6024 appliances had no rear panel; they are now drawn as an SG6000-CN plus two EF570 storage controllers, with the interconnect diagram.
- Software nodes (VMware, KVM, bare metal) say so instead of "appliance model not identified"; a storage controller whose grid is not in scope says why the model is unknown.
- Every appliance model in the live fleet (SG1000, SG5712, SG5760, SG5812, SG5860, SG6060, SG6160, SGF6024) was checked against its drawing.

## 5.6.271 (2026-10-07)

### Fixed
- A StorageGRID storage node was drawn as a bare E4000 (or E2800) controller canister. Active IQ reports the appliance's storage controller as its own system (model 4000 / 2806); the rear panel and port view now use the appliance model from the grid's node list (SG5712, SG5760, SG5860, SG6060, ...).

## 5.6.270 (2026-10-07)

### Changed
- The sidebar footer is one horizontal line: ARIA, version, signed-in user and Sign out side by side (wrapping only when the sidebar is too narrow).

## 5.6.269 (2026-10-07)

### Fixed
- The signed-in user badge no longer overlaps the version label. It is in the sidebar footer, Sign out is on its own line, and the role shows only when it differs from the username.

## 5.6.268 (2026-10-06)

### Added
- **More Active IQ data.** How long each open risk has been open and the versions that fix it (Service History), Active IQ's own risk counts by severity and impact area (`risksCount`), support case counts and trend (`caseSummary`, Support Cases tab), forecast power, carbon and heat, and used capacity split into NAS, SAN and snapshots (platform sections of the reports).
- **Second batch of Active IQ data.** Aggregate RAID and storage types and offline volumes, volume counts and capacity by workload (`workloadSummary`), the StorageGRID capacity forecast (`StorageGridCapacityExceededForecast`), ONTAP feature usage by customer (`quarterlyOntapFeatureUsageStats`; Service History), and each support case's resolution, linked bugs and replacement parts. The case resolution was already shown but had never been requested.
- **Context in the documents.** The QBR Pack and MSP Service Report carry the last six months of service outcomes (availability, unplanned downtime, risks found and resolved, ARP coverage) and the support case trend; the QBR, MSP report and Risk & Remediation Brief show how long serious risks have been open and which aggregates will fill within 12 months; the Sustainability Report adds forecast power and carbon; the Sales Proposals add the customer's most and least used ONTAP features.

### Changed
- The **Download All** button and the explanation of the deliverables are in the Customer Deliverables bar, which shows on every deliverables tab, instead of in a box on the Risk & Remediation tab only.
- **Word documents.** Choosing Word for the Technical Risks, Security Advisories, Support Cases, OS Upgrade and TAM Recommendations downloads now gives the purpose-built Word report (it was only reached from a separate Word button; the main button produced a conversion of the text report). Technical Risks lists systems with the same findings once (42k to 37k characters), Security Advisories writes each mitigation once for the advisories that share it (47k to 18k), and HTML and line-break debris in Active IQ's text no longer shows in the Word reports.
  - The "How to read this document" note is two sentences and appears only in documents that contain general guidance.
- **Documents trimmed and de-duplicated** (checked on a 44-system customer; sizes before and after): the Customer Success Plan 56k to 30k characters, the Security Posture Brief 63k to 26k, the MSP Service Report 34k to 21k, the Handover Brief 40k to 28k, the QBR Pack 27k to 18k, Solution Proposals 18k to 9k, Problem Statements 22k to 11k; for a 185-system customer the change tickets fall from 3.3 MB to 0.8 MB and the implementation plans from 4.9 MB to 1.0 MB.
  - The configuration and best-practice findings list appears in full once (Risk & Remediation Brief); other documents carry a five-line summary that points to it.
  - The vendor knowledge-base reference lists stay in the change tickets, implementation plans, Security Posture Brief and Risk & Remediation Brief only.
  - The CVE matrix groups CVEs that share a fix; the Success Plan lists the eight most severe advisories and points to the Security Posture Brief for the rest; the cross-customer CVE exposure no longer appears in the customer-facing Security Posture Brief.
  - Change tickets and implementation plans for systems with identical changes are merged into one entry that names the systems.
  - Lines that repeat for many systems ("AutoSupport not reporting") become one line listing them; the ranking of systems by issue severity leaves out systems with nothing open; the MSP report no longer repeats the switch inventory and platform insights that the Handover Brief carries; the empty "transition notes" placeholder is gone.
  - Site Logistics is one table instead of a block per system, and a record-update request is written only where a record really differs; the Prioritized Technical Risks and Security Advisories text reports list each distinct item once with its systems.
- **Active IQ is the only source of figures.** An upgrade target is shown only when Active IQ reports one (its recommended version, or for E-Series its minimum recommended version); ARIA no longer works one out from the version number. Recommendation counts for a customer are those measured on that customer's systems; a count is no longer extrapolated from an account-wide score.

### Fixed
- The Action Planner downloads were named like `executive_summary_System__NAME.docx`; they now use a descriptive title, the scope and the date, like the Deliverables Suite files (for example `Executive Summary - Customer Name - 06 October 2026.docx`).
- **Download All** covers every document on the Deliverables page, not just the 15 suite documents, and saves the As-Built sheet as an Excel workbook; the button shows the real count.
- Toggle switches next to long labels were squeezed narrower than the knob, so the knob stuck out of its track.
- With sign-in on, a page left open after its session lapsed showed empty lists and dead buttons; it now goes to the sign-in page.

### Removed
- The Value Reporting setting (cost per TiB per month) and every dollar figure built from it, plus the unused support-cost and incident-cost constants. Savings are shown as terabytes saved.

## 5.6.267 (2026-10-05)

### Added
- **Team deployment.** Dockerfile, docker-compose.yml and Kubernetes manifests (`deploy/k8s`), one data volume, a `/healthz` probe. See `docs/DEPLOY.md`.
- **Sign-in and roles.** `ARIA_AUTH=local` (login page, scrypt-hashed accounts, signed session cookies, throttling) or `ARIA_AUTH=header` (single sign-on through a proxy). Roles: administrator and viewer. A default administrator (`admin` / `Changeme1!`) must choose a new password at the first sign-in.
- **User administration in Settings > Access**, with a switch to turn sign-in on or off (applies at the next start).
- **Desktop program (ARIA.exe)** now runs the full server: sync, cache, reports and optional sign-in (`ARIA.exe --sign-in` / `--no-sign-in`).
- **Service History tab** (Action Planner): Active IQ monthly uptime and downtime, ARP coverage, risks found and resolved, auto-resolved cases; per-volume protection gaps; Active IQ's aggregate capacity forecast; and the kind of change (and whether disruptive) that fixes each open risk.
- **`api_queries.json`**: every Active IQ query, endpoint and mutation in one editable file that the server and the browser read. `tools/validate_api_queries.py` validates the queries against the public schema reference.
- `docs/DATA_SOURCES.md`: where every piece of data comes from.
- `tools/audit_formatting.js`: formatting audit of the deliverables, run from the browser console.
- `tools/guard_sensitive.py` and the commit and push hooks: block customer or other sensitive data from reaching the repository.

### Changed
- **Settings** is seven tabs with two-column cards. The subgroup creator moved into the Custom Subgroups card (Fleet tab).
- Keys and tokens (refresh token, NVD key, GitHub token, webhook URL) save when you leave the field, show as saved after a reload and can be cleared.
- Contact roles `retentionSpecialist` / `solutionEngineerSpecialist` and lifecycle `eventDate` (replacing the deprecated `csm` and `daysToEvent`) are fetched in a separate pass; the deprecated fields stay as the fallback.
- Static files are sent with `Cache-Control: no-cache` and the page stamps each of them with its modification time, so a browser always loads a changed style sheet or script.
- File pickers use the dark theme.
- Reference tables are read from an optional local file; the repository holds source code and documentation only.
- The local server answers only this machine unless `ARIA_ALLOWED_HOSTS` is set, and sends fixed content types.

### Fixed
- **AutoSupport "stopped sending" was wrong for many systems.** ARIA used the `latestAsup` field, which is often an older regular message, while newer management-log, performance, user-triggered or E-Series AutoSupports had arrived (median 9 days newer on a real fleet). The newest AutoSupport of any type is now used, so systems that are still sending no longer show as stale; Active IQ's own latest is kept as `latestRegularAsupDate`.
- **Deliverable formatting** (checked across 58 customers): "Benefit: undefined" and a "TBD" placeholder removed; upgrade steps, recommendations and caveats are bullet lists instead of broken tables; contract rows are a table with a header; a sentence or list item above a rule is no longer a heading; decision items sit one level under their heading; no heading over an empty section; HTML stripped from advisory titles.
- The write-back mutations and the firmware probe queries selected output fields that are not in the schema.
- The SAN & NAS table failed for a system with no data volumes.
- A heading such as "SYSTEMS RANKED BY ISSUE SEVERITY (Worst First)" kept "BY" in capitals in Word exports.
- A blank page with "JavaScript error detected / Message: undefined" when the Windows registry mapped `.js` or `.css` to `text/plain`.

### Removed
- The System Metadata & Logistics Editor.
