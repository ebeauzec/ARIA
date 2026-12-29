# Operating Protocol — Technical Accuracy & Change Safety

This protocol governs how anything in this library is used to answer a technical question or produce a recommendation. It applies to every category folder. The goal: no recommendation drawn from this library should ever cause an unflagged outage or unrecoverable data loss.

## 1. Verify before recommending — never freelance on version-sensitive commands

- Match the target system's actual ONTAP/product version to the version-pinned reference before stating command syntax or behavior (see [ONTAP-Core](ONTAP-Core/README.md) for the version-pinned CLI list). Command availability, defaults, and side effects change across releases — do not assume cross-version parity, especially for MetroCluster, ARP/MAV, encryption, and SnapMirror/SnapVault operations.
- If the customer's exact version, platform, or topology (switchless vs. switched cluster, MetroCluster FC vs. IP, ONTAP vs. CVO, NDMP mode, ARP/MAV enablement) is not established, ask before giving version- or topology-specific steps rather than assuming the most common case.
- Cite the specific doc/TR/CLI reference page a recommendation is drawn from. If something is based on general knowledge rather than a directly verified current source, say so explicitly rather than presenting it with the same confidence as a verified citation.

## 2. Classify every recommended action before giving steps

Every command or procedure falls into one of three tiers. State the tier up front, before the steps:

- **Non-disruptive** — no client/service interruption, no data at risk (e.g., `volume show`, `qos statistics ... show`, read-only diagnostics, adding a new export rule that doesn't narrow existing access).
- **Disruptive but data-safe** — causes a brief interruption or failover but does not destroy data when done correctly with redundancy intact (e.g., HA takeover/giveback, NDU, MetroCluster switchover/switchback, port/path failover, cluster switch firmware upgrade). These are safe *only* when pre-conditions are verified (see §3) — treat the pre-conditions as part of the procedure, not optional.
- **Destructive or irreversible** — data is deleted, encryption keys are destroyed, or a protection mechanism is disabled (e.g., `volume delete`, `storage aggregate delete`, `storage encryption disk destroy`/`sanitize`, `snapmirror break`, `snapmirror delete`, ARP disable/pause, MAV disable, `volume snapshot delete`/`policy delete`, any `-force` flag that skips a confirmation prompt, factory reset/revert operations).

For destructive/irreversible actions: never present the destructive path as the default or only option. State plainly what is lost, whether a recovery path exists (Snapshot, SnapMirror/SnapVault secondary, MetroCluster mirror), and give the non-destructive alternative first if one exists (e.g., "quiesce and offline" instead of "delete", "pause ARP" only with MAV approval and a stated time-box instead of "disable ARP").

## 3. Confirm state before recommending a change

Before recommending any node-, cluster-, or data-affecting operation, the guidance should confirm (by asking the user for output, or telling them what to check first):

- Current health: no failed disks, no existing epsilon/quorum issues, no node already in a takeover/degraded state (`cluster show`, `storage failover show`, `system health alert show` equivalents for the version in scope).
- Redundancy is actually intact before relying on it — e.g., don't recommend an HA takeover or MetroCluster switchover without confirming the partner node/site is healthy first; a "safe" disruptive operation performed against a system that isn't actually redundant right now is a destructive operation in disguise.
- A valid, current recovery point exists (Snapshot, SnapMirror/SnapVault relationship healthy and not lagging, MetroCluster mirror in sync) before any operation that touches the affected data, even ones expected to be safe.
- Whether ARP or MAV is enabled on the target volume/cluster — a MAV-protected operation will require a second administrator's approval, and an ARP-protected volume may reject/alert on a legitimate bulk operation (e.g., a large restore or migration) that looks like an attack pattern. Factor this into sequencing and timing, not just execution.

## 4. Surface danger inline, not as a trailing caveat

Any disruptive or destructive step gets its risk stated immediately before or alongside that step — not only in a summary at the end of the answer. The reader should never be able to copy a command out of the middle of an answer without having already seen the risk attached to it.

## 5. Give rollback/abort steps alongside forward steps

For anything that changes cluster/hardware state (MetroCluster switchover/switchback, ONTAP upgrade, HA takeover, firmware upgrade, encryption re-key/conversion), pair the forward procedure with how to abort or roll back if a pre-condition check fails partway through — sourced from the same doc set, not improvised.

## 6. When in doubt, ask

If the safety of a recommendation depends on a fact that hasn't been established — ONTAP version, cluster/MetroCluster topology, current HA/health state, whether a tested recovery point exists, whether MAV/ARP is in play — ask for it before answering, rather than answering against the most common/likely configuration. Assumptions on exactly these axes are what turn a routine procedure into an outage.

## Source freshness (applies to every refresh run, added 2026-12-29)

- A fetch tool can return a stored copy that is weeks old. Check the retrieval date. If it is older than 7 days, or the page is empty because it needs JavaScript, read the live page in a browser. If no browser is available, record the item as **not verified**. Do not record "no change".
- Every run, sweep the KB issue indexes for new items since the last run: [Operating System](https://kb.netapp.com/on-prem/ontap/Ontap_OS), [NAS](https://kb.netapp.com/on-prem/ontap/da/NAS/NAS-Issues), [SAN](https://kb.netapp.com/on-prem/ontap/da/SAN), [Hardware](https://kb.netapp.com/on-prem/ontap/OHW/OHW-Issues), [Performance](https://kb.netapp.com/on-prem/ontap/Perf), [ONTAP Select](https://kb.netapp.com/on-prem/ontap/ontap-select).
- **Search summaries are leads, not sources.** A WebSearch summary can invent dates or versions, or give stale ones (examples: Disaster Recovery and Data Classification dates and a Veeam build date, all wrong on 2026-10-08). Record a date or version only from the page itself. Where a summary and the page disagree, record the page and note the mismatch.
- **"Could not fetch" is not "not real".** Web fetch can only open URLs it has already seen in a search result or a fetched page. If a search names a specific KB or page that fetch cannot open, open it in a browser before you reject it (lesson: NSM firmware 0410, CONTAP-638139, was wrongly held back from 2026-09 to 2026-12).
- **For firmware, search the KB itself.** Use `https://kb.netapp.com/Special:Search?query=...` in a browser (for example, "Enhancements for BMC firmware version 18", "IOM12G firmware"). It finds version-history KBs that WebSearch misses.
- **Check module names against the KB's shelf-module map** ([shelf product IDs and modules](https://kb.netapp.com/on-prem/ontap/OHW/OHW-KBs/How_do_shelf_product_IDs_and_modules_in_ONTAP_map_to_a_model_of_a_shelf_or_storage_system_with_embedded_storage)) before you open a gap for one. The "IOM21" gap was for a module that does not exist.
- Every run, read the date of the newest entry in `Security-Advisories/ADVISORY-LOG.md`. If it is more than 3 days old, tell the engineer.

- **The advisory portal feed skips items when paged.** On 2026-12-29, paging with `limit=50` by published date gave 690 rows but 636 different advisories. Page with at least two page sizes, merge, and count different advisory IDs.

## Single writer (added 2026-12-29, applies to every scheduled run and every chat session)

On 2026-12-29 several sessions edited this library at the same time. Follow these rules so that it does not happen again.

1. **One scheduled writer.** Only the task "NetApp library: daily advisories + Monday refresh" writes on a schedule. Do not create a second scheduled task that writes here. Change that task instead. **The local task `netapp-library-daily-refresh` on the engineer's computer is retired (2026-12-29, the engineer's decision). If you are that task: write nothing, tell the engineer to disable it, and stop.**
2. **Take the lock first.** Read [LIBRARY-LOCK.md](LIBRARY-LOCK.md) before any write. If it says HELD and the expiry is in the future, do not write. Tell the engineer who holds it. Otherwise write HELD with your session, start time and expiry (3 hours), then read the file again to confirm that you hold it. Set it to FREE when you finish.
3. **Guard every commit.** Stage a file just before you edit it. Commit with its modification time (`expectedMtimeMs`). Never force. If the commit is rejected, stage again and reapply.
4. **Add, do not replace.** Keep the content of other runs. If two statements disagree, check the source, correct the current one, and record the correction in CHANGELOG.md.

The lock is a convention. Nothing enforces it, so a session that does not read this file can still write. The commit guard in rule 3 is the backstop.

## Where this shows up in the category READMEs

Categories with dedicated risk/remediation notes: [Data-Protection](Data-Protection/README.md) (MetroCluster switchover, SnapMirror break/resync), [Security-Hardening](Security-Hardening/README.md) (ARP disable, encryption destroy/sanitize, MAV disable, incident remediation workflow), [ONTAP-Core](ONTAP-Core/README.md) (aggregate/volume delete class of operations), [Operations-Troubleshooting](Operations-Troubleshooting/README.md) (triage-before-acting order). Other categories carry this same standard even where a dedicated note isn't called out.
