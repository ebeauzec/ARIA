# AutoTAM — Active IQ Risk Intelligence Advisor

[![Version](https://img.shields.io/badge/version-5.6.1045-0066cc)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Proprietary-red)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9+-3776AB?logo=python&logoColor=white)]()
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)]()
[![AI Free](https://img.shields.io/badge/AI--Free-100%25-critical)]()

> **AutoTAM** (Active IQ Risk Intelligence Advisor) — One tool. Your entire fleet. Customer-ready deliverables. In under two minutes.
>
> Built for NetApp Technical Account Managers, Sales Engineers, and Managed Service Providers who need to walk into every customer meeting fully prepared — with real data, real risks, and ready-to-share reports.
>
> Equally built for **large enterprise end-customers** running NetApp storage at scale — internal storage/infrastructure teams who need a single fleet-wide operational view across hundreds of clusters, business units, or sites, without living inside Active IQ's per-system UI or maintaining a separate spreadsheet of contracts, EOA/EOS dates, and CVE exposure.

---

## Table of Contents

1. [Why This Tool — vs. Active IQ Directly](#1-why-this-tool--vs-active-iq-directly) *(includes a dedicated [vs. NetApp Digital Advisor](#vs-netapp-digital-advisor-specifically) comparison)*
2. [What It Delivers](#2-what-it-delivers)
3. [Use Cases](#3-use-cases)
4. [Getting Started](#4-getting-started)
5. [Dashboard Guide](#5-dashboard-guide)
6. [Action Planner — All Sections](#6-action-planner--all-sections)
7. [Downloadable Deliverables](#7-downloadable-deliverables)
8. [Scores, KPIs & Metrics Reference](#8-scores-kpis--metrics-reference)
9. [Security & Data Privacy](#9-security--data-privacy)
10. [Troubleshooting](#10-troubleshooting)
11. [Internal Architecture](#11-internal-architecture) *(Addendum — for developers)*
12. [Legal & Intellectual Property](#12-legal--intellectual-property)

---

## 1. Why This Tool — vs. Active IQ Directly

Active IQ is excellent for monitoring a single customer. This tool is built for two overlapping audiences where Active IQ's per-customer, per-system UI quickly becomes a bottleneck:

- **TAMs, SEs, and MSPs** who manage **multiple customers and large mixed portfolios** across many separate Active IQ accounts
- **Large enterprise end-customers** who manage their **own** fleet directly — hundreds or thousands of NetApp systems across data centers, business units, or regions, all under one account, where the bottleneck isn't "too many customers" but "too many systems to review one at a time"

Everything below applies to both: a TAM scoping a report to one customer and an enterprise storage architect scoping the same dashboard to one business unit or site are doing the same operation against the same data model.

### What Active IQ gives you

- A web dashboard scoped to one customer at a time
- Risks, advisories, and capacity alerts for systems you navigate to manually
- Case history and contract dates — per system, per customer
- Sustainability scores and recommendations

### What this tool adds on top

| Gap in Active IQ | What the Advisor Dashboard does |
|---|---|
| **One customer at a time** — you must manually switch contexts and re-filter for every account | **Cross-customer fleet view** — all customers, all systems in a single pane. Filter to any customer in one click |
| **No deliverable generation** — you take screenshots or copy/paste into documents | **18 documents, 7 monthly call decks and 6 reader packs** — Management Summary, Success Plan, Progress Report, MSP Service Report, Handover Brief, Estate Insights, Risk Burn-Down, Recurring Issues, Security Brief, Sustainability Report, Solution Proposal, Sales Proposal, Customer Advisory Email, Change Tickets, CLI Runbook, Risk and Remediation Brief, Configuration Review, Cabling and Shelves — generated in seconds from the same data, so the figures agree from one document to the next |
| **No upgrade path calculator** — AIQ shows your current version; you have to figure out the hop sequence yourself | **Automatic hop-by-hop upgrade paths** — direct paths where available; multi-hop sequences with intermediate versions and per-version notes for ONTAP, StorageGRID, E-Series (SANtricity), and all live API platforms |
| **CVE matching is generic** — you see advisories but must manually check which of your systems are actually affected | **Per-system CVE cross-referencing** — every system's ONTAP version is tested against **tracked CVEs** (from MITRE, NVD, CISA KEV, NetApp PSIRT, GitHub) with CVSS scores, affected ranges, fix versions, and exact CLI remediation steps. CISA KEV-confirmed (actively exploited) entries are flagged and listed first. |
| **Capacity trend is per-system** — no fleet-wide growth rate or cross-customer runway view | **Fleet-wide capacity projection** — 6-month historical trend, growth rate in GB/day, per-node breakdown, and runway estimate per node |
| **Efficiency includes snapshot savings** — the displayed ratio is inflated | **Correct data reduction ratio** — uses dedupe + compression only (no snapshots). Snapshot-inclusive ratio shown separately for reference |
| **No ITIL-aligned change control output** — risks are described but remediation isn't structured for change management | **CLI Runbook with ITIL tiers** — every remediation step classified as Non-Disruptive / Disruptive / Destructive, formatted as change tickets for CAB approval |
| **No Reference Library enrichment** — you must manually cross-reference EOA lists, firmware baselines, and MetroCluster ISL specs | **Automatic enrichment from public NetApp sources** — fleet-aware scanner crawls `docs.netapp.com` indexes and `kb.netapp.com` JSON-LD category trees to discover best practices, upgrade guides, troubleshooting procedures, security hardening docs, configuration guides, and 3rd-party integration references. Every document receives fleet-relevant references scored by ONTAP version, platform family, and hardware model. |
| **Version database is static** — you must manually track which ONTAP/StorageGRID/SANtricity versions are current | **Version catalog auto-detection** — scrapes docs.netapp.com during each sync to discover newly released product versions. The upgrade path calculator and latest-version recommendations update automatically without code changes. |
| **No account handover support** — transitioning an account means extensive manual documentation | **Account Handover Brief** — structured briefing generated in one click covering fleet context, open risks, contracts, contacts, and pending actions |
| **No official health score visible per customer** — Active IQ computes one, but a partner-facing view only ever shows an account-wide figure, identical for every customer on that account | **Real per-customer Official Health Score** — `summary(nagpId: ...)` queried once per real customer at harvest time, so the Overview KPI tile, Management Summary, and Risk and Remediation Brief show each customer's own genuine score (confirmed live: 28 real customers, 28 different scores) alongside this tool's own risk-based score — not the same account-wide number restated for everyone |
| **Recommendation "Score %" is account-wide** — the same percentage shows for every customer under one Active IQ account, with no way to isolate one customer's own figure | **Real per-customer Recommendation scoring** — `recommendations(customerId: ...)` queried once per real customer, so the TAM Recommendations tab, its export, the Management Summary, and the CSM tab show each customer's own real Score %, not the account-wide figure |
| **No suggested next actions for account planning** — a TAM has to manually decide what a customer's Success Plan should say | **23 auto-suggested Success Plan templates (TAM, SAM, and MSP-focused)** — evaluated against each customer's real risk, security, EOS, contract, capacity, and support-case data; adopting one pre-fills the real Active IQ plan with the actual affected systems, findings, and remediation text behind the trigger — not a generic summary |
| **Data only refreshes when someone is looking** — Active IQ (and most tools built on it) has no independent "keep this current" mechanism of its own | **Independent auto-refresh scheduler** — a real background timer (default every 4 hours) re-syncs the full fleet from Active IQ even with no browser tab open, so the tool reflects current data at all times, not just when last manually synced |
| **ARP and ASUP health require individual system checks** — no fleet-wide audit | **Fleet-wide operational health** — ARP enablement, AutoSupport recency, firmware currency, and reboot timeline across all systems at once |
| **Sustainability requires per-customer navigation** | **Cross-customer ESG dashboard** — fleet sustainability score, carbon/energy data, and data reduction ratios all in one view |
| **Cluster identity gaps** — systems not mapped to a cluster in the API appear unnamed | **Automatic cluster name derivation** — when the API cluster lookup returns empty, the hostname is used with node suffixes stripped (e.g. `EXAMPLE-CLUSTER` → `EXAMPLE-CLUSTER`) to produce meaningful labels in tables and charts |
| **No visual hardware references** — you must manually check hardware guides for layout | **Platform-specific rear-panel backplate visualization** — renders accurate physical controller rear views for 8+ NetApp hardware families (A70/A90/A1K, A400/A900, A800/C800, A250/C250/FAS2820, E-Series, Cloud, StorageGRID, generic ONTAP) |
| **StorageGRID shows up as a handful of systems** — only nodes that send AutoSupport appear, with no view of ILM rules, tenants or buckets | **Full grid awareness** — every node counted from the admin node's topology (role, physical/virtual, model, version), ILM rules, tenants, buckets and site capacity, with findings, recommendations and a formatted Word assessment report |

### Where this tool is most effective

1. **Portfolio-level preparation** — walking into any QBR or account review with all data ready, not just the one customer you happened to check that morning
2. **Security posture triage** — instantly knowing which systems across all customers are affected by a new CVE, without clicking through each account individually
3. **Contract and renewal pipeline management** — surfacing all expiring contracts across the entire portfolio in one view, ranked by urgency
4. **MSP monthly reporting at scale** — generating per-customer service reports across 20+ customers in minutes rather than hours
5. **Change management readiness** — producing ITIL-formatted CLI runbooks for CAB submission, not just a list of risks
6. **Enterprise fleet-wide governance** — a storage architecture, infrastructure, or platform-engineering team running its own multi-thousand-system NetApp estate can scope the same dashboard by data center, business unit, or environment tag instead of by customer, and get the same cross-fleet CVE, capacity, licensing, and lifecycle visibility a TAM gets across customers
7. **Internal audit and compliance evidence** — the Security Posture Executive Brief, License Compliance report, and Feature Adoption matrix double as ready-made evidence for internal security reviews, license true-ups, and ITAM/CMDB reconciliation at enterprise scale — without a separate BI or reporting layer

> **A note on scale:** every fleet-wide view — capacity projection, CVE cross-reference, ARP/adoption audit, contract pipeline — runs the same aggregation logic whether it's scoped to one customer's 50 systems or an enterprise's 5,000. The dashboard, SQLite cache, and deliverable generators were built and tested against multi-hundred-system portfolios; there is no per-customer ceiling baked into the data model.

<p align="center">
  <img src="docs/images/workflow.svg" alt="Four-step AutoTAM pipeline: Harvest pulls the full fleet from Active IQ in one sync, Enrich cross-references it against a local reference library, Aggregate computes fleet-wide rollups once, and Deliver turns that into 18 documents, 7 monthly call decks and 6 reader packs" width="820">
</p>

### vs. NetApp Digital Advisor specifically

The comparison above is against Active IQ's own web portal. NetApp also ships **Digital Advisor** (formerly
Active IQ Digital Advisor, now part of BlueXP) — a real product, not a strawman, with its own watchlists,
step-by-step Upgrade Advisor, unified Security Report, sustainability scoring, and VMware inventory. Where it
genuinely overlaps with this tool, we say so rather than pretend otherwise. The differentiation is structural,
not feature-count:

| | Digital Advisor | AutoTAM |
|---|---|---|
| **Scope** | One login's Active IQ access, watchlists span customers *within* that access | Fuses **separate Active IQ accounts/tenants** into one fleet — the shape a partner/MSP managing sub-orgs actually needs, with real duplicate-system dedup across overlapping accounts, not just concatenation |
| **Physical hardware** | Telemetry only — no chassis view | Renders the actual rear-panel layout: real port roles, cabling legend, LIF-to-physical-port mapping, for 8+ hardware families. Nothing in Active IQ's own UI does this at all |
| **Air-gapped / dark-site fleets** | Cloud SaaS only — a customer that won't send AutoSupport to NetApp's cloud cannot use it | Ingests raw ASUP bundles locally via an offline import path — no cloud dependency beyond the one required Active IQ pull |
| **Output format** | Dashboards; fixed-format PDF/Excel upgrade plans | 18 documents, 7 monthly call decks (PowerPoint) and 6 reader packs (management summary, handover brief, as-built document, CLI runbook, change tickets and more) as structured `.docx`/`.md`/`.txt`, in the TAM's own voice, not NetApp's template |
| **Third-party compatibility in upgrade planning** | Checks ONTAP-internal cluster prerequisites only | Cross-references detected VMware/OTV and SAN/cluster switch integrations against the NetApp IMT and flags findings Digital Advisor's own Upgrade Advisor doesn't check, directly inside the upgrade plan |
| **CVE triage priority** | CVSS-severity ordered | CISA Known Exploited Vulnerabilities (confirmed active real-world exploitation) sorts *ahead* of CVSS severity — a Medium CVE being actively exploited outranks an unexploited Critical |
| **Historical risk/case trend** | None — live dashboard, current state only | A fixed 30/60/90-day trend section (critical/high risk and open-case deltas, from harvest-sync history — not a meeting or CRM log; AutoTAM has neither) in the Management Summary, Risk and Remediation Brief, Security Brief, and customer-facing reports |
| **Cross-customer portfolio intelligence** | Not applicable — single-tenant view | A dedicated **Portfolio Dashboard** (Action Planner) rolls up every managed customer at once — accounts ranked by urgency, fleet-wide 30/60/90-day risk trend, hardware-refresh windows shared by 2+ customers, all independent of whatever single customer is currently selected. SLA compliance also benchmarked against every other managed customer (MSP Report); refresh timing cross-referenced across customers for bundled-pricing opportunities (Sales Proposals) |
| **Cross-customer CVE exposure** | Not applicable — single-tenant view | A CVE found in one customer's scope shows which *other* managed customers are also exposed to it (Security Advisories tab, and the Security Posture Brief / MSP Report) — a shared remediation push or vendor escalation is often more efficient than triaging the same CVE separately per account |

**Where Digital Advisor is ahead, honestly:** it's the official, vendor-maintained product — first access to schema/API changes, native iOS/Android apps, and a growing on-ramp into the broader BlueXP ecosystem (backup, ransomware protection, classification) that this tool doesn't try to be. Sustainability scoring is genuine parity, not an AutoTAM advantage — both tools surface the same underlying Active IQ score.

---

## 2. What It Delivers

In a single sync, the tool harvests your complete fleet telemetry from the Active IQ API, enriches it with a curated Reference Library and AutoTAM Knowledge Base Intelligence engine, and renders it as a fully interactive dashboard with 18 downloadable documents, 7 monthly call decks and 6 reader packs — each enriched with fleet-relevant KB references and actionable CLI commands.

**Harvested from Active IQ:**
- Every system and cluster across your entire portfolio
- All open and resolved technical risks and advisories
- Support case history per system
- Contract status, expiry dates, and service tiers
- End-of-Availability and End-of-Support lifecycle milestones
- Sustainability and energy efficiency scores
- Capacity trends and storage efficiency ratios
- AutoSupport status, firmware currency, and Anti-Ransomware Protection (ARP) coverage
- **Drive firmware currency** — per-drive recommended FW comparison with current/behind/unknown status badges
- OS version catalog for upgrade path calculation
- Account personnel (Sales Rep, TAM, SAM, ASP, Propensity)
- **SVM & LIF Inventory** — harvests vserver data (SVM name, type, LIFs with IPs, service policies, failover configuration) from the Active IQ GraphQL API and displays per-node LIF tables in the cabling audit view.
- **Official Active IQ Health Score** — NetApp's own 0–100 score with a 9-factor breakdown (AutoSupport freshness, OS freshness, firmware, security hardening, sustainability, uptime, EOS exposure, add-on adoption, tech refresh), fetched **per real customer** (not one account-wide figure restated for everyone) via `summary(nagpId: ...)`. Distinct from this tool's own risk-based Account Health Score — both are shown, never conflated.
- **Per-aggregate storage detail** — real per-aggregate efficiency ratio, FabricPool tiering status, and dedup/compression-disabled volume counts, harvested for every ONTAP system Active IQ reports aggregate telemetry for. Feeds the Risk & Remediation Brief's Storage Efficiency Opportunities section and the Storage Efficiency & Cost Optimization Success Plan template.
- **StorageGRID topology** — for every grid: sites, every node (admin, gateway, storage, archive; physical appliance, VMware or bare metal; model, RAID, drives, version) even when only the admin node sends AutoSupport, ILM rules (placements, storage pools, ingest behaviour, copy count / erasure coding), tenants and buckets (versioning, S3 Object Lock, CloudMirror) and per-site capacity
- **Platform Insights** — power and heat, drive inventory with firmware and end-of-support, ONTAP upgrade history, hardware expansion limits, E-Series NVSRAM, ARP/AI and timezone file currency, ONTAP FC adapters, Cloud Insights hosts and tenants, Active IQ talking points
- **Service History** — Active IQ's monthly uptime and downtime, ARP coverage, risks found and resolved and auto-resolved cases per month; per-volume protection gaps (no ARP, not encrypted, over 90% full, not online); Active IQ's own aggregate capacity forecast (months until 90% and 100%); how long each open risk has been open and Active IQ's own risk counts by severity and impact area, aggregate RAID and storage types, workloads, the StorageGRID capacity forecast, ONTAP feature usage, and the kind of change that fixes each open risk, with whether it is disruptive. The Support Cases tab adds Active IQ's case counts and trend; the platform sections add forecast power and carbon and used capacity by NAS, SAN and snapshots
- **Real Success Plans** — plans, objectives, milestones and actions, readable and writable
- **Per-customer TAM Recommendation scoring** — Active IQ's `recommendations` Score % fetched once per real customer via `recommendations(customerId: ...)`, so every customer sees their own genuine percentage instead of the account-wide figure.

**Added by the Reference Library (not in Active IQ):**
- **EOA hardware flags** — for a real system in your fleet, EOA/EOS dates come directly from Active IQ's own `systems` query (`hardwareModel.endOfAvailability`/`endOfSupport`) — live, precise, populated for the large majority of a real fleet (confirmed live: 371/484 systems on a real 484-system fleet). This is the primary source and needs no scraping. A separate, manually-maintained platform-name snapshot exists as a fallback only for the minority of systems Active IQ doesn't report a date for (or platforms not yet in your fleet at all) — ⚠️ **that fallback is a frozen snapshot as of September 2026**, since NetApp stopped publishing per-model EOA/EOS dates in a machine-readable form on the page this tool used to scrape it from. The app clearly labels which source a given finding came from, and the fallback carries an explicit staleness caveat; the live per-system finding does not, because it's real.
- **CVE cross-referencing** — advisory entries sourced from MITRE, NVD/NIST, CISA KEV, NetApp PSIRT, GitHub, and threat intelligence feeds. Per-system applicability matched by ONTAP/StorageGRID/SANtricity version range. The database grows continuously as new advisories are published.
- **CISA KEV integration** — CVEs confirmed as actively exploited by CISA are flagged with 🚨 priority. Updated on each Reference Library sync.
- Firmware baseline checks for shelves and switches
- MetroCluster ISL requirement validation
- Kerberos AES enforcement detection
- SnapMirror synchronous policy alignment audit
- Legacy firewall policy deprecation detection
- **StorageGRID best-practice and risk checks** — nodes not sending AutoSupport, single admin or gateway node, single-site grid, single-copy or default-only ILM, no versioning or Object Lock, mixed node versions, capacity and support term, each with a recommendation, injected into the same risk engine as every other platform
- **Restricted-account support** — accounts without unfiltered Active IQ access (watchlist-scoped only) are harvested through their discovered watchlists for every query
- **Harvest Resilience** — merge-back guard prevents transient API failures from wiping cached system and cluster data. A watchlist lookup is tried three times, customers and sites lost in a result that dropped 10% or more are kept from the previous harvest, and an account whose harvest fails is shown as a warning in Settings until a harvest of it succeeds.

**Computed by AutoTAM from that data (nothing here is an Active IQ field):**
- **Cluster-level reporting** — the Overview, Technical Audit, the sidebar counts and every document report one entry per ONTAP cluster, StorageGRID grid or E-Series array (for example 1,808 node records become 556 clusters, 16 grids, 321 arrays and the grid nodes that cannot be placed). A risk on both nodes of a pair is one entry; an issue on only some nodes is marked *node-specific* and names them.
- **Known exploited vulnerabilities (CISA KEV)** — each KEV CVE that NetApp has an advisory for, listed against a system only on evidence (Active IQ reported it, or NetApp's advisory publishes a fixed release for the product and the installed release is below it). The CVEs not counted are listed with the reason. Overview card and Security Posture Brief section.
- **Security hardening scorecard** — ten controls (ransomware protection, snapshots on all data volumes, Vscan, open NFS export rules, self-encrypting drive locking, cluster peering encryption, remote configuration backups, NTP and DNS redundancy, open critical or high advisories) plus three for the automatic-update settings (a notify-only system is a gap, an automatic one is not, one that reports nothing is *not reported*), each tied to the Active IQ check that evidences a gap, worded exactly: *no gap raised* is not *confirmed*. Controls Active IQ does not report are listed with the command that shows them on the array.
- **SnapMirror health** — Active IQ's API gives only the number of relationships per cluster, so health is built from the findings it raises, in four classes — updates failing, destination disrupted, MetroCluster, and cluster peering or intercluster network — never from invented lag figures.
- **Configuration review** — the configuration problems that sit beside unowned drives, grouped with what to do and the command that shows each: a card in an unsupported slot, shelf cabling, takeover not possible, automatic giveback off, cluster LIFs and ports, intercluster LIFs, a Service Processor with no address, AutoSupport over SMTP or plain HTTP. Most are Active IQ findings; three are *AutoTAM comparisons* of the inventory Active IQ reports (HA partners with different cards in the same slot, ports of one broadcast domain with different MTUs, AutoSupport over HTTP), labelled as such and to be confirmed on the array. Overview card, a **Configuration Review** tab in the Action Planner (with deliverable P) and a section in the other documents.
- **Unowned drives**, **What changed** (newly raised risks, and a comparison of daily snapshots with the coverage it can honestly claim), and **automatic update settings** per system.
- **Minimum safe release per ONTAP line**, one upgrade target per system on the line it already runs, and findings that Active IQ still shows although the installed release contains the fix, reported as one *check in Active IQ* action instead of upgrade work.
- **Success Plans drafted and kept current** — a complete, measurable plan with milestones, dated actions, stakeholders and notes, written to Active IQ and updated after every harvest (see [Success Plan Management](#success-plan-management)).

---

## 3. Use Cases

### QBR / Account Review Preparation

**Goal:** Walk into a quarterly review with complete, accurate, customer-specific data — without spending the morning manually pulling information.

**Workflow:**
1. Select the customer from the sidebar filter dropdown
2. Click **Sync** (or use today's cached data)
3. Go to **Action Planner** → click **Generate**
4. Open **Customer Deliverables → Documents** and take the **Management Summary** (or the **Leadership Brief** reader pack, or a monthly call deck)

**Output:** A Management Summary with the position in six areas, what changed, the decisions requested and the next 90 days, plus the matching call deck — ready for the customer presentation.

---

### Security Posture Assessment

**Goal:** When a new CVE or ONTAP advisory is published, immediately know which systems across all customers are affected — not just the ones you happen to check.

**Workflow:**
1. Go to **Technical Audit** in the sidebar
2. The **Security Advisories** section lists all tracked CVEs with per-system applicability
3. Each entry shows: CVE ID, CVSS score, affected version range, fixed version, and the specific CLI command to remediate
4. Use **Action Planner → Security Advisories** to produce a customer-scoped security advisory section

**Output:** A complete, system-level security exposure list across your entire portfolio, with remediation steps ready to go into a CLI Runbook.

---

### Capacity Planning & Runway Review

**Goal:** Know which systems are approaching capacity limits — per node, with actual growth rates, not just a percentage bar.

**Workflow:**
1. Go to **Value & ROI** in the sidebar
2. The capacity chart defaults to **Aggregate** (fleet-wide). Click **Per Node** to see individual node trend lines
3. The **Capacity Breakdown by Node** table shows: Used TB, Raw TB, Utilisation %, Growth/day, and Runway per node
4. Nodes approaching limits are colour-coded amber (>70%) and red (>85%)

**Output:** A per-node capacity breakdown with runway estimates, sourced from actual monthly telemetry data — matching the chart data exactly.

---

### Contract & Renewal Pipeline

**Goal:** Surface all expiring contracts and EOA hardware across the portfolio to build a proactive renewal and tech refresh pipeline.

**Workflow:**
1. Go to **Action Planner → Contracts & Lifecycle** for the full expiry view
2. Cross-reference with **Contract Compliance** for hardware warranty and service tier status
3. Filter by customer or by urgency (expiring within 30/60/90 days)
4. Generate the **Handover Brief** or **Estate Insights** from **Customer Deliverables → Documents** for formal documentation

**Output:** A ranked contract renewal pipeline with EOA/EOS milestones, tech refresh status, and service tier breakdown.

---

### OS Upgrade Planning

**Goal:** For every system running a non-current ONTAP release, determine the exact upgrade path — including any required intermediate versions.

**Workflow:**
1. Go to **Action Planner → OS Upgrades**
2. Each system shows its current version and the recommended target
3. Multi-hop paths display all intermediate versions with version-specific notes and pre/post checks
4. Use the **CLI Runbook** and **Change Tickets** (**Customer Deliverables → Documents**, or the Engineer Pack) to extract upgrade commands for change management submission

**Output:** A system-by-system upgrade roadmap with hop sequences, version notes, and ITIL-classified CLI steps.

---

### MSP Monthly Service Reporting

**Goal:** Generate per-customer monthly service reports across a large managed portfolio without manual data compilation.

**Workflow:**
1. Select the customer from the sidebar filter
2. Go to **Action Planner → Customer Deliverables → Documents → MSP Service Report** (or the Service and Handover Pack)
3. Click **Get** and choose Word, Markdown or text

**Output:** A monthly service report with SLA metrics, case resolution summary, proactive actions taken, and risk posture change — one per customer, all client-side.

---

### Success Plan Management

**Goal:** Give every customer a real, measurable Success Plan in Active IQ Digital Advisor — grounded in that customer's actual data, shaped the way a good customer success plan reads, and kept current as the systems are fixed.

**Workflow:**
1. Select the customer from the sidebar filter (or view "All" to see suggestions across the whole portfolio)
2. Go to **Success Plans** — the **Suggested Success Plans** card lists any of the 23 templates whose real trigger condition is currently met for that customer (open critical risks, systems without ARP, contracts expiring, capacity runway under 60 days, ...)
3. Click **Preview full plan** to see the complete plan exactly as it will be written: title and summary, challenges and goals (what was found, why it matters, the scope as one line per cluster, grid or array with its nodes), objectives, the Active IQ success metrics, the success measure with its baseline, interim target and final target with dates, five milestones with dated actions, owners and statuses, key stakeholders and the NetApp team, and the notes. Choose Essential or Elite before adopting.
4. Check the ones to adopt and click **Adopt Selected**, then confirm the write-back. AutoTAM creates the plan, then its milestones, then each milestone's actions in Active IQ. If Active IQ refuses a field the plan is still created with what it accepts (objectives are retried as *Other* plus a description; a too-long text is shortened and the full list moves to the notes) and the refused items are listed. **Complete missing items** in the plan window creates them later.
5. After adoption AutoTAM keeps the plan's structure and re-measures the plan's metric from every harvest. When the measure moves, a milestone or action changes status, or the health changes, AutoTAM writes the update to Active IQ itself: the plan's health (GREEN, YELLOW or RED, from progress against elapsed time), the status of each milestone and action, and one dated progress note. A plan whose measure has not changed is not written to; closed plans are left alone. A checkbox on the Success Plans tab turns the automatic updates off, and **Update Active IQ from AutoTAM's measurement** in the plan window does the same on demand, after a confirmation.
6. **New Success Plan** (manual) takes the same fields: title, customer challenges and goals, summary, objectives, success metrics, success measures, stakeholders, NetApp team, notes, and milestones with dated actions.

**Output:** Customer-specific, fully populated Success Plans visible to the whole team in Digital Advisor, with progress that reports itself — created in minutes instead of drafted by hand, and never left to go stale.

> Automatic updates run while AutoTAM is open in a browser (the re-measure happens in the page after a harvest loads). Plans created by hand in the form have no measure to re-measure, so they are not updated automatically.

---

### New Account Onboarding / Handover

**Goal:** When assigned a new account, rapidly understand the full fleet context. When handing off, produce a structured briefing.

**Workflow:**
1. Sync the portfolio (all accounts come in together — no per-account setup)
2. Select the customer in the sidebar filter
3. Review **Account Intelligence** for the personnel map and site inventory
4. Generate the **Handover Brief** from **Customer Deliverables → Documents**

**Output:** A structured handover document covering fleet health, open risks, contract status, key contacts, and pending actions.

---

### EOA / Tech Refresh Planning

**Goal:** Identify all End-of-Availability hardware across the portfolio before EOS dates create support gaps.

**Workflow:**
1. The Reference Library automatically flags EOA hardware across all systems during enrichment
2. Go to **Technical Audit** — EOA systems appear as Medium/High enrichment risks
3. Cross-reference with **Contracts & Lifecycle** for lifecycle milestones and EOS dates
4. Use **Contract Compliance** for warranty status and remaining support coverage

**EOA Coverage:**

> The Reference Library tracks End-of-Availability hardware across **all NetApp product families** — including current, recently expired, and newly announced EOA models. Coverage spans ONTAP controllers (AFF, ASA, FAS), StorageGRID appliance nodes, E-Series and EF-Series arrays, and cluster/MetroCluster switches. The database is updated dynamically as NetApp publishes new EOA notices, so the dashboard always reflects the latest lifecycle status. Check the dashboard's lifecycle view for the live, authoritative list.

---

### MetroCluster Health Review

**Goal:** Validate MetroCluster switch configurations, firmware, and ISL parameters against NetApp requirements.

**Workflow:**
1. Go to **Action Planner → Switch Validation**
2. All cluster and MetroCluster switches are inventoried with model and firmware version
3. ISL parameters (distance, packet loss, jitter, MTU) are validated against Reference Library baselines
4. Firmware currency is checked against recommended minimums for Cisco NX-OS, Cisco MDS, Brocade FOS, and Broadcom EFOS
5. **Technical Audit → MetroCluster Configuration & DR Health** shows each cluster with its likely partner (inferred from names), nodes, model, ONTAP version, site and MetroCluster findings; the deliverables describe MetroCluster per pair. Active IQ reports Mediator and switchover only as findings, so "no issue reported" is not a live check.

---

### Always-Current, Unattended Operation

**Goal:** Have the dashboard reflect genuinely current fleet data at any moment — including first thing in the morning, before anyone has manually synced — without relying on someone remembering to click Sync.

**Workflow:**
1. In **Settings & Config**, confirm **Auto-Refresh Fleet Data** is enabled (it is by default) and set the interval that matches how often your fleet actually changes (every 1–24 hours; 4 hours is the default)
2. Leave the server running (`start_dashboard.bat`, a scheduled task, or a persistent service) — no browser tab needs to stay open
3. The background scheduler re-syncs the full fleet from Active IQ on its own timer, independent of any browser or API traffic, using the same logic as a manual force-sync
4. Check the status panel any time — it shows the last successful refresh time and any error — or click **Refresh Now** to trigger one immediately

**Output:** Systems, risks, cases, contracts, and every real configuration field (ARP/FabricPool/HA status, firmware, aggregate detail) stay current on their own schedule — the same guarantee the tool already gave reference data (CVE feeds, version catalogs, firmware baselines) via its independent Enrichment Scanner, now extended to the live customer harvest itself.

---

### StorageGRID Assessment (grids, nodes, ILM, tenants)

**Goal:** Understand and report on object-storage estates (StorageGRID) with the same depth as ONTAP, even when only the admin node sends AutoSupport.

**Workflow:**
1. Select the customer, then open **Action Planner → StorageGRID**. Every grid shows its **real node count**: Active IQ publishes the whole grid topology from the admin node, so nodes that never send AutoSupport themselves are still counted, broken out by role (admin, gateway, storage, archive) and form factor (physical appliance, VMware VM, bare metal).
2. Read the findings and recommendations (above the tenants table): nodes not reporting AutoSupport, single admin or gateway node, single-site grid, single-copy or default-only ILM rules, buckets without versioning or S3 Object Lock, mixed node software versions, capacity, and support term.
3. Review the **ILM rules** (placements, storage pools, ingest behaviour, copy counts / erasure-coding scheme, time periods in days), **tenants and buckets**, and per-site capacity.
4. Click **Download Word** for the full **StorageGRID Assessment Report** (executive summary, prioritised findings and recommended actions, per-grid node roster, ILM rules, tenants and buckets).
5. The same data feeds the Management Summary, TAM Success Plan, Handover, MSP, Risk & Remediation and Security Brief deliverables, and StorageGRID findings are injected into the risk engine so they appear in Technical Risks and the Remediation Tracker.

**Output:** A grid-accurate inventory and a prioritised, recommendation-backed assessment, as a screen view and a formatted Word document.

### Cross-Platform Hardware & Energy Review (Platform Insights)

**Goal:** Use the telemetry Active IQ exposes for ONTAP, E-Series and StorageGRID that older tooling ignored.

**Workflow:** open **Action Planner → Platform Insights** for power and heat (projected vs actual), drive inventory with firmware currency and end-of-support, ONTAP upgrade history, hardware expansion limits, E-Series NVSRAM, ARP/AI and timezone file currency, ONTAP FC adapters (WWNN), Cloud Insights hosts and tenants, and Active IQ's own talking points. Each also appears in the relevant deliverables.

### Direct Collection (Pure Storage and NetApp systems)

Settings has a **Direct collection** pane for reading systems through their own management APIs, beside what Active IQ reports: Pure Storage FlashArray and FlashBlade, and NetApp ONTAP, E-Series and StorageGRID. It is off until a system is added, read-only, administrators only, and works where there is no Active IQ and no internet. Systems are added one by one or from a CSV (addresses, customers and sites only; secrets never travel in a file), with a read-only credential per customer or site, and each system's certificate can be verified, pinned or left unchecked. The table says per system when it was last read and, if not, why. It fills what Active IQ does not report (per-SVM security settings, encryption state, SnapMirror detail, volume-level space, E-Series and StorageGRID capacity and health, performance) and confirms findings on the system itself. See `docs/DIRECT_COLLECTION.md`.

### Word Reports for Any View

**Goal:** Hand a customer or colleague a formatted document of exactly what is on screen.

**Workflow:** every Word document of about four pages or more opens with a clickable contents page, and its sections are ordered by subject (Word asks to update fields on opening: choose Yes and it fills in the page numbers). Every Action Planner tab has a **Download Word** button. Summary tiles become tables, card headers become headings, lists stay lists and links keep their URLs. Views with a purpose-built report use it instead of a screen conversion: **StorageGRID** (Assessment Report), **Firmware Currency** (summary, outstanding updates, drive firmware by model, per-system status), **Technical Risks** and **Security Advisories** (grouped by system with remediation plans), **Recommendations** (untruncated).

### Enterprise Fleet Operations (Large End-Customer Environments)

**Goal:** For an enterprise running its own NetApp estate — not a TAM/MSP managing someone else's — get a single operational view across the entire fleet without navigating Active IQ system-by-system, and produce the internal reporting (security posture, license compliance, capacity runway, feature adoption) that storage operations, security, and IT leadership actually need.

**Typical scope:** hundreds to thousands of ONTAP/StorageGRID/E-Series systems across multiple data centers, business units, or regions, all under a single Active IQ account (or a small number of accounts/watchlists).

**Workflow:**
1. Sync once — the entire estate is harvested in a single pass, no per-site or per-cluster setup
2. Use the **Customer Filter** / account-group scoping to slice the fleet by data center, business unit, or environment (prod/DR/dev) instead of by external customer
3. Use **Technical Audit** for fleet-wide CVE and risk triage across the whole estate — the same per-system CVE cross-referencing a TAM uses across customers works identically across your own business units
4. Use **Action Planner → Feature Adoption** to see which optional features (ARP, FabricPool, SnapMirror, HA, AutoSupport) are actually enabled per system, fleet-wide — a common gap in large estates where licensing and configuration drift apart over time
5. Generate the **Security Posture Executive Brief** and **Sustainability & ESG Report** for internal security/compliance and ESG reporting cadences — these don't require a "customer" in the TAM sense, just a scope
6. Use the **Contract Compliance** and **Contracts & Lifecycle** tabs for internal hardware refresh budgeting across the full estate, ranked by urgency, instead of tracking EOA/EOS dates in a separate spreadsheet

**Output:** The same fleet-wide capacity, security, licensing, and lifecycle intelligence a TAM produces per customer, applied instead to an enterprise's own multi-site, multi-business-unit NetApp footprint — plus deliverables (Security Posture Brief, License Compliance Report, Sustainability Report) that map directly onto internal audit, compliance, and budgeting cycles rather than customer-facing QBRs.

---

## 4. Getting Started

### Prerequisites

| Requirement | Minimum | Notes |
|---|---|---|
| **Python** | Ships with AutoTAM on Windows (`runtime/win-x64`); 3.9+ elsewhere | Nothing to install on Windows; on macOS/Linux `./start_dashboard.command` uses `python3` (on Debian/Ubuntu also the `python3-venv` package) |
| **Active IQ Refresh Token** | — | Generated from the Active IQ portal |
| **Network access** | — | To `gql.aiq.netapp.com` and `api.activeiq.netapp.com` for initial sync |

> **Nothing to install on Windows.** A fresh clone runs as it is: double-click `start_dashboard.bat`. The folder `runtime/win-x64` holds the official embeddable Python 3.12 with the compiled packages (`cryptography` for the Pure1 source, `py7zr` for .7z AutoSupport bundles) already unpacked, so no Python, pip or internet is needed. If that folder is removed, the launcher uses a Python 3.9+ already on the PC, or installs one with winget, and keeps the packages in a private `.venv`. The pure-Python package (graphql-core) ships in `vendor/`, and the reference data, procedures and library ship in `reference/seed/seed_pack.zip` and `reference/netapp-library/` (taken in on the first start). On macOS and Linux `./start_dashboard.command` creates a private `.venv`, installs the packages in `requirements.txt` and starts the server. `python tools/dev/build_runtime.py` rebuilds the bundled runtime when `requirements.txt` or the Python version changes.

> **No pip packages required** for the standalone desktop app installer. Run `python build/Install_AutoTAM.py` to create a desktop shortcut and auto-launch.

### Step 1 — Clone the Repository

```bash
git clone https://github.com/ebeauzec/ARIA.git
cd ARIA
```

### Quickest install on Linux

Two commands after the prerequisites. The first start creates a private `.venv` inside the folder and installs the pinned packages into it, so nothing is installed system-wide and no `sudo` is needed for AutoTAM itself.

```bash
# 1. prerequisites (once): Python 3.9+ with venv support, and curl (or git)
sudo apt install -y python3 python3-venv curl          # Debian / Ubuntu
# sudo dnf install -y python3 curl                     # RHEL / Fedora / Rocky (venv is included)

# 2. download the current release (about 25 MB, no git history) and start it
curl -L https://github.com/ebeauzec/ARIA/archive/refs/heads/main.tar.gz | tar xz
cd ARIA-main && ./start_dashboard.command
```

`start_dashboard.command` creates `.venv`, installs `requirements.txt` into it, starts the server and opens `http://localhost:8080` (it uses `xdg-open` when there is a desktop; otherwise open the address yourself). Then continue at Step 2 below to add your refresh token.

- **Prefer git?** `git clone --depth 1 https://github.com/ebeauzec/ARIA.git && cd ARIA && ./start_dashboard.command` fetches only the current files, and `git pull` updates later.
- **Server with no desktop (headless).** The server listens on `127.0.0.1` only, which is the safe default. From your own computer, forward the port and browse to `http://localhost:8080`: `ssh -L 8080:localhost:8080 user@your-linux-server`. To serve a team, use the container set-up in `docs/DEPLOY.md` (sign-in, host allow-list, HTTPS in front) instead of exposing the plain server.
- **Another port.** `ARIA_PORT=9090 ./start_dashboard.command`.
- **Run in the background.** `nohup ./start_dashboard.command > autotam.log 2>&1 &` (stop it with `kill` on the PID that `pgrep -f server.py` shows). For a service that starts at boot, a systemd unit whose `ExecStart` is `/path/to/ARIA/.venv/bin/python server.py` and whose `WorkingDirectory` is the folder works the same way.
- **Updating.** Download again into a new folder, then copy your own files across without overwriting anything the new release ships: `cp -n ../ARIA-old/{aiq_config.json,aria_settings.json,aria_users.json,aria_session.key} .` and `cp -rn ../ARIA-old/data/. data/`, and `cp ../ARIA-old/aiq_cache.db .` for the cached data (a new install has none yet). Or, if you cloned, simply `git pull`. Keep the old folder until the new one shows your data.
- **No internet on the server.** The web dashboard needs only the Python standard library (`graphql-core` ships in `vendor/`). Without the optional packages the start script prints a note and still starts; only the Pure1 source and `.7z` AutoSupport imports need them (`pip download` them elsewhere and install from the files).

### Step 2 — Get Your API Refresh Token

1. Log in to [activeiq.netapp.com](https://activeiq.netapp.com/)
2. Click **Quick Links** → **API Services**
3. If you have not registered yet, select **Register for API access** and submit the form
4. Click **Generate Token**
4. Copy the **Refresh Token**

> The Refresh Token is stored locally in `aiq_config.json` and is only ever sent to the official NetApp OAuth endpoint. It is never transmitted to any third-party service.

> **Managing multiple customers with separate Active IQ logins?** Beyond the single token above, **Settings & Config → Multiple Customer Accounts** lets you add any number of additional accounts — each with its own refresh token and optional watchlist scope. Every account syncs independently and all of them merge into one unified fleet view, tagged by account, exactly like the tool already does for multiple customers under a single login. See [CHANGELOG.md](CHANGELOG.md#500---2026-08-17) for details.

### Step 3 — Start the Dashboard

| Method | How | Notes |
|---|---|---|
| **Windows Batch** ⭐ | Double-click `start_dashboard.bat` | **Recommended.** Auto-kills old processes, starts server, opens browser |
| **PowerShell** | `.\Start-Dashboard.ps1` | Coloured output with Python version check |
| **Linux / macOS** ⭐ | `./start_dashboard.command` | **Recommended.** Creates `.venv` on the first run, installs the packages, starts the server, opens the browser (see *Quickest install on Linux* above) |
| **Direct Python** | `python server.py` → `http://localhost:8080` | Dev mode — verbose console output |
| **Desktop App** | `python launcher.py` | Standalone window (requires `pip install -r build/requirements_desktop.txt`) |

### Step 4 — First Sync

1. Open `http://localhost:8080` in your browser
2. Go to **Settings & Config** (last sidebar tab)
3. Paste your **Refresh Token**
4. Click **Sync Now**

A small account syncs in **30–90 seconds**; a large fleet (hundreds to thousands of systems) takes much longer, from tens of minutes to a few hours, because per-aggregate and per-customer detail is read system by system. The page shows progress and you can keep working. All later page loads serve cached data instantly from SQLite while a background thread re-syncs.

### Step 5 — Filter to a Customer

Use the **Customer Filter** dropdown in the sidebar to scope all views and deliverables to a single customer. All tabs, charts, tables, and generated reports respect the active filter.

---

## 5. Dashboard Guide

The sidebar provides eight primary navigation areas, and a ninth, Systems Direct, once a direct source exists:

### Overview

Fleet-wide KPI cards (systems, clusters, critical risks, open cases), interactive charts (capacity trend, risk distribution, platform mix), and a sortable/filterable system inventory table.

The **Risk Trend** chart (critical and high findings over time, from the snapshots captured on every sync) follows the current scope: a customer, a watchlist or a custom group each get their own series, not the whole fleet.

The **Official AIQ Health Score** KPI tile shows Active IQ's own real score — scoped to whichever single customer is selected in the sidebar (falling back to an honestly-labeled fleet-wide figure when no single customer is in scope) — displayed alongside, never in place of, this tool's own risk-based scoring elsewhere in the app.

The inventory table has **one row per ONTAP cluster, StorageGRID grid or E-Series array** (badges tell them apart; a grid or array is never called a cluster) and a click on a multi-node row lists its nodes. Cards on the Overview, each folded to a header and one summary line (the choice is remembered): **What changed** (7 to 90 days), **Known exploited vulnerabilities (CISA KEV)**, **Unowned drives**, **Configuration review** and **SnapMirror health**.

**Light and dark theme.** The sun/moon button in the header switches theme; Settings > Connection > Appearance offers Dark, Light or Match system. Charts are recoloured when it changes.

### Technical Audit

The risk and security intelligence hub. Displays all Active IQ risks sorted by severity, security advisories with CVE cross-referencing, and Reference Library enrichment checks (Kerberos, SnapMirror, Varonis, firewall deprecation). Each advisory links to the NetApp Security Advisory portal.

Technical Audit **selects every system in the current scope** (there is no cap), and the **node strip groups cluster members together**: one box per cluster or StorageGRID grid with its node count, nodes sorted by name, MetroCluster partner clusters side by side, and standalone arrays in one box. The **node strip** lists each real node once, classified by what it actually is: an E-Series controller that belongs to a StorageGRID storage node is listed as a StorageGRID node under its grid name, duplicate records for one node collapse into one, and StorageGRID records the grid itself does not list are hidden behind a **Show** toggle. For a StorageGRID grid a **StorageGRID card** shows the grid's nodes, ILM, tenants and findings (the full view is Action Planner → StorageGRID). The **MetroCluster card** appears only for a MetroCluster node and only for that node's own cluster pair, never for an E-Series or StorageGRID node. The **OS Upgrade card** shows the right "latest supported" release per platform, including StorageGRID appliance nodes.

The **Controller Node Port Assignments** card draws the selected controller's **rear panel as a scale SVG drawing** traced from NetApp's own hardware diagrams and documentation, for every current ONTAP family (FAS/AFF/ASA/AFX/C-series), E-Series and StorageGRID appliance:

- The selected controller is drawn in full beside its dimmed partner and the shared chassis (PSUs, IO slot bays, NVRAM, management module), with true connector shapes (SFP, QSFP, RJ-45, mini-SAS HD, USB). One common scale keeps port sizes the same on every platform.
- Each reported physical port is **numbered**, coloured by role, and shows a link LED (green up, red down, orange unknown). **Hover or click** a port, a row in the port table, or a **LIF** to light the physical port(s) behind it with a callout; interface groups light all their member ports, VLAN LIFs their base port, and FC LIFs the FC port they sit on (FC ports are inferred from the LIFs because Active IQ reports Ethernet ports only, and are marked as inferred).
- Connectors Active IQ did not report are dashed; **breakout** ports (e4a-e4h on one slot) are drawn as one QSFP connector with four lanes; interface groups and VLANs are listed in a table you can show or hide.
- The port table sits beside the drawing with the LIF inventory below both. StorageGRID appliances are labelled with their **network roles** (Grid, Client, Admin, BMC, interconnect ...) and an **internal-connections** diagram between the compute and storage controllers.
- A collapsible **NetApp documentation** panel lists the slot and port assignments the harvest pulled from NetApp's official documentation for the platform (see Harvest below).

**Hardware documentation harvest.** `hw_docs_harvester.py` (scanner 9 of the standard enrichment cycle, refreshed weekly and on the post-harvest freshness check) reads NetApp's official platform documentation and writes `data/platform_hardware.json`: per platform the key specifications, the slots and ports the install/cabling text names, their roles and speeds, and the sentence behind each. It is offline-safe (a failed fetch keeps the previous file). Run `python hw_docs_harvester.py` to refresh manually, and `python tools/verify_rear_panels.py` to check every drawing places every port NetApp's text mentions.

**Security hardening scorecard** (also in the Security Posture Brief): the controls above, each with *no gap raised / gap raised / not reported*, plus the controls Active IQ does not report with the command that shows each on the array. **Risk acknowledgement** is written by the server with the token of the Active IQ account that owns the system, using Active IQ's five justifications and an expiry; an acknowledgement can be withdrawn from the Technical Risks tab or the risk detail, shows who/when/why, and every change is in a log with an Undo button.

**Action Planner documents built from the customer's data.** The Executive Summary (position, estate, decisions needed with owner and timing, risk, support and lifecycle, capacity, protection, configuration), Operational Guidelines and Next Steps (priority actions now / next / later, the ONTAP upgrade order, the checks before and after a change with cautions that apply only to the platforms present, change control, review cadence) and Network Switch and Fabric Validation (each physical switch once, what needs action, the inventory) are written from the scope's own data, in Word and text.

### Support & Ops

Contract status pipeline (Active / Expiring / Expired cards), EOS/EOA lifecycle timeline sorted by urgency, and a filterable support case view (Open / Processing / Closed) with case age and system attachment.

### Value & ROI

Storage efficiency and capacity intelligence:

- **Data Reduction Ratio** — dedupe + compression only. Snapshot-inclusive ratio shown as a secondary annotation for reference
- **Space Saved** — TB saved through deduplication and compaction (not including snapshot space)
- **FabricPool** — tiering ratio and adoption status
- **SnapMirror** — async/sync relationship counts (shown for ONTAP only; never for a StorageGRID or E-Series node)
- **StorageGRID** — licensed and used capacity per grid (more in the Action Planner StorageGRID tab)
- **Capacity Projection Chart** — toggle between **Aggregate** (fleet-wide) and **Per Node** (individual node trend lines)
- **Capacity Breakdown by Cluster, Grid or Array** — one row per unit: Raw TB, Usable TB (what is left of raw after RAID parity, spares and reserves), Used TB (the nodes' figures added up), **Used / usable** (calculated, so the columns reconcile; above 100% when the used figure includes capacity outside the local aggregates, such as an object-store tier) and a **Utilization** bar that follows used / usable, the figure the runway and the 90% limit use. Where Active IQ reports a different utilization the row shows it underneath: Active IQ does not say how that percentage is derived. A unit whose used capacity is above its usable capacity (and for which Active IQ reports no utilization) has no runway figure, shown as *Not available*, never as 0 days. Capacity is shown as TB below 1,000 and PB from 1,000 up, everywhere in the app, from one formatter. Sorting by Runway sorts by days (an over-limit system first, *> 10 Yrs* last)

> **Per Node toggle:** Click **Per Node** in the top-right of the chart to see each cluster node as a separate trend line. Raw TB shows "N/A" where the API reports capacity at cluster-aggregate level only — used TB and utilisation fall back to the actual monthly telemetry data (the same source the chart uses).

**Value Insights** — grouped along the same 4 categories as NetApp Digital Advisor's Value Insights dashboard (Overall Health, NetApp-Delivered Savings & Stability, Security & Future Planning, Maximize Infrastructure Value), computed from real fleet data rather than Active IQ's account-wide figures wherever a real per-customer measurement exists:

### Action Planner

The core reporting engine. Click **Generate** to build every section (36 tabs in five groups). Use the tab row to navigate; every tab has a **Download Word** button. See [Section 6](#6-action-planner--all-sections) for full detail on each section.

### Remediation Tracker

Every open finding across the fleet — risks, security bulletins, best-practice failures — tracked as a persistent, per-item record with status, severity, SLA due date, and owner. SLA defaults are configurable per severity in Settings; a manually-set due date always overrides the default.

### Success Plans

Mirrors NetApp Digital Advisor's own Success Plans feature — confirmed via live GraphQL schema introspection that this is real, queryable, **and writable** Active IQ data, not a local-only construct. Reads real `CustomerSuccessPlan` records (lifecycle stage, health, TAM owner, status, objectives, milestones, actions, stakeholders) harvested alongside the rest of the fleet; creating or editing a plan writes back to the customer's live Active IQ account with an explicit confirmation, like risk acknowledgement.

**Suggested plans**: 23 templates spanning TAM (technical relationship/adoption), SAM (commercial/entitlement value) and MSP (service delivery/SLA) angles — see [Success Plan Suggestion Triggers](#success-plan-suggestion-triggers). Each fires only when its real trigger is met for the selected customer. A suggestion is composed into a complete plan (summary, challenges and goals with the scope per cluster, objectives, Active IQ success metrics, a success measure with baseline, interim and final targets and dates, five milestones with dated actions and owners, stakeholders from the account's contacts, the NetApp team, and notes saying how progress is measured). The **preview** shows all of it, with an Essential/Elite choice, before anything is written.

**Writing to Active IQ** uses mutations kept in `api_queries.json` (including `CloseCSP`): `CreateCSP`, `CreateCSPMilestone`, `CreateCSPAction` (plan, then milestones, then actions) and `UpdateCSP` / `UpdateCSPMilestone` / `UpdateCSPAction` for progress. Payloads are checked against the live input definitions of Active IQ's schema. A dedupe marker (`[template:key]`) in the notes stops a plan being created twice.

**Progress, measured**: the Success Plans table shows the trigger metric from adoption baseline to now, the systems no longer affected, still affected, no longer in the data and newly affected, and a *target met: consider closing* hint. After each harvest AutoTAM updates the plans it created (health, milestone and action statuses, a dated progress note) — switchable with the checkbox above the table. Closing a plan keeps its record with the result at closing. Plans adopted before 5.6.311 show the metric only; plans created before 5.6.339 have no stored structure and are not auto-updated.

### Settings & Config

API token management, sync interval, custom account groups, watchlist IDs, and state export/import. Includes an **Auto-Refresh Fleet Data** control: a real, independent background scheduler (default every 4 hours, toggle on/off) that keeps systems/risks/cases/configuration data current even when nobody has the app open -- distinct from the separate Enrichment Scanner, which refreshes reference data (CVE feeds, version catalogs, firmware baselines) on its own schedule.

---

## 6. Action Planner — All Sections

Click **Action Planner** in the sidebar, then **Generate**. Every section is built and the tab row appears above the content area as five bordered, labeled groups, each with a one-line description of what it covers. Tab buttons show a plain label, not a number — an earlier numbered scheme collided as sections were added over time, so numbers were dropped entirely rather than risk another collision; navigate by group and label instead.

| Group | Sections |
|---|---|
| **Overview** — where every reviewer should start | Summary · Portfolio Dashboard |
| **Risk & Security** — what could go wrong | Technical Risks · Security Advisories · OS Upgrades · Switch Validation · Configuration |
| **Operations & Health** — day-to-day operational posture | Support Cases · Operational Health · DR & Replication Health · Feature Adoption · Support Case Pack · Cabling & Shelves · Time Machine · Workload Analysis · Recurring Issues · Management Software · Estate Insights · Risk Burn-Down · Plan Tracking · Firmware Currency · SAN & NAS Storage · StorageGRID · Platform Insights · Service History · Performance · VMware Inventory |
| **Account & Commercial** — contracts, lifecycle, account context | Contracts & Lifecycle · Contract Compliance · Sustainability · Recommendations · Account Intelligence · Logistics & Health · Guidelines |
| **Customer Deliverables** — ready to export and present | Documents · As-Built Document (with **Download All**) |

| Section | What's Inside |
|---|---|
| **Summary** | Fleet health KPIs, key findings, critical items needing immediate action |
| **Portfolio Dashboard** | Book-of-business rollup across every managed customer, independent of the scope selector above it — KPI tiles, fleet-wide 30/60/90-day risk trend, accounts ranked by urgency, CVEs and hardware refresh windows shared by 2+ customers. Needs at least 2 customers' worth of systems in the fleet to show anything |
| **Technical Risks** | All Active IQ risks — severity sorted, fix-grouped to eliminate duplicates, with affected systems and remediation |
| **Security Advisories** | CVE-referenced bulletins with CVSS, affected version ranges, fix versions, specific CLI remediation commands, and (when applicable) a **Portfolio Exposure** table showing which other managed customers are also affected by a given CVE |
| **OS Upgrades** | Hop-by-hop upgrade paths. Direct where possible; multi-hop with intermediate versions and per-version notes. Covers ONTAP, StorageGRID, SANtricity |
| **Switch Validation** | **Switch inventory** (each distinct switch once: vendor/model, network, firmware, a Version check against AutoTAM's per-family baseline (below / at-or-above / not assessed), the applied RCF, CSHM monitoring status, SNMP version, contract end, clusters served; models and firmware in use; notes on gaps) followed by the switches needing attention: firmware currency check and MetroCluster ISL parameter validation |
| **Configuration** | Misconfigurations and wrong placements: cards in unsupported slots, shelf cabling, takeover and giveback, cluster network, intercluster LIFs, Service Processor, AutoSupport transport, unowned drives, HA partners with different cards. Each with what to do and the command that shows it; Active IQ findings and AutoTAM comparisons are labelled separately |
| **Support Cases** | Active, in-progress, and recently closed cases — priority sorted, with case age and system link |
| **Operational Health** | AutoSupport recency audit (7-day silence detection), ARP enablement fleet audit, firmware currency, last reboot timeline |
| **DR & Replication Health** | SnapMirror inventory, relationship state/lag analysis, RPO/RTO assessment, MetroCluster status, SnapMirror Active Sync coverage, unprotected system identification |
| **Feature Adoption** | Per-system feature matrix — ARP, SnapMirror, HA, and AutoSupport, each tri-state rendered (✅ confirmed enabled / ❌ confirmed disabled / — not reported by the API). Score column counts only real feature checks (up to 6; unreported ones are excluded, e.g. "3/4"), not a blended health score |
| **Support Case Pack** | Everything NetApp support asks for when a case is opened, for one system: pick the system and the symptom, download as Word or text |
| **Cabling & Shelves** | Cabling per ONTAP node as Active IQ reports it: controller ports, shelf module ports and the path every drive uses, drawn per stack, with single-path shelves, missing secondary paths and modules with no connected cable flagged |
| **Time Machine** | Compares the systems in scope as they are now with an earlier day: risks, capacity, health, versions, lifecycle, firmware, licenses and what changed on each cluster, with a Word report |
| **Workload Analysis** | What the storage is used for, from Active IQ's volume list: workloads, cold data with no tiering, production volumes without snapshots or ARP, idle and busy volumes, cloud readiness and housekeeping |
| **Recurring Issues** | What comes back: the same kind of support case again and again on one cluster, and the kinds of case that are common on one platform model, release line or drive model across the estate, with what to check |
| **Management Software** | Unified Manager, NetApp Console agent and Data Infrastructure Insights units each cluster reports to Active IQ: product, version, address and last check-in, with registrations that stopped reporting and clusters that report none |
| **Estate Insights** | Where each figure comes from, capacity runway with dates, what capacity is worth in money (your own price), hardware refresh by site, sustainability, and one view across Active IQ and directly read systems |
| **Risk Burn-Down** | How many risks are open, how fast Active IQ has seen them close, and the order of the fixes that brings the critical and high risks down first |
| **Plan Tracking** | Adopted Success Plans: what is late or due, which systems moved, which plans need attention and what to fix next |
| **Firmware Currency** | **E-Series** (SANtricity OS, NVSRAM, drive firmware vs recommended) and **StorageGRID** (software vs recommended release, node version mix) have their own sections; controller/BMC/BIOS firmware is not reported by Active IQ for them. Per-system ONTAP firmware cards: ONTAP version, system FW, motherboard FW, DQP, shelf module FW (current version and recommended baseline, current sourced live from Active IQ's `shelvesSummary` field — a separate harvest pass, since it's not on the per-shelf object), drive firmware table with model/current FW/recommended FW/status badge/vendor/count. Fleet-wide currency summary (current/behind/unknown) for every component including shelves. Drive FW recommendations sourced from Active IQ DQP telemetry |
| **SAN & NAS Storage** | LUN and NAS volume inventory, capacity and best-practice findings (thin provisioning, snapshot health and reserve overflow); LUN capacity: how much of each LUN is written, the number of LUNs 80% and 90% or more written, a table of the fullest LUNs and their change over the last 30 days. Written is a high-water mark, so it is shown as information, not as a finding. Active IQ has no LUN alignment, block-size or igroup data, so those cannot be shown |
| **Service History** | Active IQ's monthly uptime, risks found and resolved, ARP coverage and auto-resolved cases; volume protection gaps; aggregate capacity forecast; and what it takes to fix the open risks |
| **Performance** | Measured performance from the customer's own StoragePerf: latency, CPU, capacity runway, and whether a slowdown is the array or the network path in front of it — complements Active IQ's AutoSupport-based view |
| **VMware Inventory** | Fleet-wide vCenter rollup — every registered vCenter, its version, attached systems and customers, cross-referenced against the NetApp IMT for compatibility findings. Previously vCenter data only rendered per-system inside the As-Built Document, with no fleet-wide view |
| **Contracts & Lifecycle** | Contract pipeline (Active/Expiring/Expired), lifecycle table sorted by urgency, tech refresh status, service tier breakdown |
| **Contract Compliance** | Compliance posture cards, service tier distribution, per-system HW/SW service levels and EOA/EOS dates |
| **Sustainability** | Fleet Sustainability Score with weekly trend, carbon/energy per system, data reduction ratios per customer |
| **Recommendations** | Active IQ key recommendations by category (VERSION, AUTO_SUPPORT, BEST_PRACTICES, CONFIG, ENTITLEMENTS) with rank scores. Score % is each customer's own real figure (`recommendations(customerId: ...)`) when scoped to one customer, not an account-wide number shared across every customer |
| **Account Intelligence** | Personnel map (Sales Rep, TAM, SAM, ASP, Propensity per system), site inventory |
| **Logistics & Health** | Site locations (city/country/state), account contacts, support case health scores |
| **Guidelines** | ITIL change control tiers — Non-Disruptive / Disruptive but Data-Safe / Destructive — with pre/post actions |
| **Documents** | Every document and deck for the scope, grouped by who reads it: six reader packs (one Word file per reader) and 18 single documents. See [Section 7](#7-downloadable-deliverables) |
| **As-Built Document** | Complete as-built configuration document — every parameter needed to audit or rebuild each system from scratch. Downloadable as TXT/MD/DOCX, plus a dedicated **Export Excel** button producing a 4-sheet workbook (Systems, Shelves, SVMs & LIFs, Risks) for scopes large enough to want filtering, sorting and pivoting |

**StorageGRID, Platform Insights and Success Plans:**

| Section | What's Inside |
|---|---|
| **StorageGRID** | Per-grid node roster (role, form factor, appliance model, version, reporting/health), site capacity, ILM rules as reported by Active IQ (Active IQ returns one rule set per grid and no active-policy flag, so AutoTAM never claims a rule is part of the active policy), findings and recommendations, tenants and buckets (versioning, S3 Object Lock, CloudMirror). Download Word gives the full StorageGRID Assessment Report |
| **Platform Insights** | Power and heat, drive inventory and firmware currency/EOS, ONTAP upgrade history, hardware expansion limits, E-Series NVSRAM, security/system file currency (ARP/AI, timezone), ONTAP FC adapters, Cloud Insights hosts/tenants, Active IQ talking points |
| **Success Plans** (Success tab) | Real Active IQ Success Plans with milestone and action progress. Plans AutoTAM submits carry the **complete** affected-system list (never "see the tool for the full list"); an oversized field is automatically resent split across the plan's notes |

Every tab has a **Download Word** button (see [Use Cases](#word-reports-for-any-view)).

---

## 7. Downloadable Deliverables

All deliverables are generated in the browser from your local data. Nothing is uploaded or transmitted. Find them in **Action Planner → Customer Deliverables**: the **Documents** tab (everything, by reader) and the **As-Built Document** tab.

> **KB Intelligence Enrichment:** Each deliverable is automatically enriched with fleet-relevant articles from the AutoTAM Knowledge Base Intelligence engine. A badge on each card shows the number of KB references attached (e.g., "★ 5 KB refs"). The Knowledge Base Intelligence summary panel at the top of the deliverables section shows aggregate enrichment statistics and fleet profile context.

> **Customer-scoped:** Set the Customer Filter in the sidebar before generating to produce a deliverable for a single account only.

> **SVM/LIF Inventory:** The deliverables include **SVM/LIF inventory sections** when vserver data is available.

> **Enterprise end-customers:** the reader names below use the TAM/MSP wording used throughout the tool, but every document is scope-agnostic: it renders from whatever systems are in scope, whether that is one external customer or one internal business unit. In an enterprise deployment, map TAM to storage/infrastructure lead, Sales/MSP to internal IT leadership or procurement, and CISO/Security stays CISO/Security. The **Security Brief**, the **Sustainability Report** and the **MSP Service Report** (read it as an operations report) are the most directly reusable as they are for internal enterprise reporting.

**Documents tab.** *Action Planner → Customer Deliverables → Documents* lists everything for the selected scope, filed under the person who uses it. **Download All** saves every document, deck, reader pack, planner report and the As-Built sheet as **one zip** with a `_Contents.txt` that lists what is in it and anything that could not be made (a document that does not apply to the scope, for example ONTAP cabling for a StorageGRID-only customer, is left out and the note says why). A progress panel shows the file being made.

### Reader packs

One Word document per reader, each with a cover, a guide to the pack and clearly labelled parts. Large estates are split into cluster groups (Remediation and Engineer packs). Each part is a document AutoTAM already writes, so the figures in a pack are the figures in the single documents. Decks and the As-Built workbook come with the pack they belong to. A **Remediate** choice (critical and high by default; the same choice is at the top of the Action Planner) sets which severities the Remediation and Engineer packs plan in detail.

| Pack | Reader | What it holds |
|---|---|---|
| **Leadership Brief** | Executives, budget holders, the account sponsor | Management Summary, Estate Intelligence (every cluster ranked), Progress Report; decks: Management Summary, Executive Review, Success Plan Progress |
| **Customer Pack** | The customer's infrastructure, security and service owners | Security Brief, Success Plan, Sustainability Report; Security and Compliance deck; the advisory email. No internal sales content |
| **Account and Sales Pack** *(internal)* | TAM, account manager, presales | Solution Proposal, Sales Proposal. Review before any of it goes to the customer |
| **Remediation Pack** | Platform owners, security leads, change managers | Change Plan, Risk and Remediation Brief, security bulletins and mitigations, OS upgrade roadmaps, network switches and fabric, Configuration Review, StorageGRID and E-Series assessments; Operations and Capacity decks |
| **Engineer Pack** | Storage engineers, change implementers | Change Tickets, CLI Runbook, operational guidelines, Cabling and Shelves; Cabling deck and the As-Built workbook |
| **Service and Handover Pack** *(internal)* | The TAM, the managed-service team, an incoming account owner | MSP Service Report, Handover Brief, support cases and service activity, sites and contacts, Estate Insights, Risk Burn-Down, Recurring Issues, TAM recommendations |

### Single documents

| Reader | Document | What it is |
|---|---|---|
| Leadership | **Management Summary** (+ slides) | The position in six areas, what changed, the decisions requested and the next 90 days |
| Leadership | **Executive Review** (slides) | The risks that need a decision, in priority order |
| Leadership | **Estate Intelligence** | Every cluster ranked: act now, soon, plan. One release per line and what the work has already delivered |
| Leadership | **Success Plan Progress** (slides) | How the plans are progressing and what moved |
| Customer and account team | **Security Brief** | Security posture: exposure, known exploited vulnerabilities, fixes and the order to apply them |
| Customer and account team | **Customer Advisory Email** | Ready-to-send advisory and quarterly summary emails |
| Customer and account team | **Solution Proposal** | The technical changes proposed, phased, with compatibility checks |
| Customer and account team | **Sales Proposal** | Renewal, refresh and expansion opportunities that follow from the data (no invented pricing) |
| Customer and account team | **Sustainability Report** | Efficiency, power and carbon figures and the optimisations |
| Customer and account team | **Success Plan** | The success plan for the customer |
| Operations and change owners | **Change Plan** | Per cluster, the ordered changes, which can share a window, and what stays open |
| Operations and change owners | **Change Tickets** | One ticket per cluster or group: scope, risk, window, verification, rollback |
| Operations and change owners | **CLI Runbook** | The commands and checks for each action, system by system (ONTAP only) |
| Operations and change owners | **Risk and Remediation Brief** | Each finding with its corrective action, grouped for change windows |
| Operations and change owners | **Configuration Review** | What is misconfigured or wrongly placed, and what to fix first |
| Operations and change owners | **Cabling and Shelves** | Cabling and shelf layout of the systems (ONTAP) |
| Operations and change owners | **Operations, Security and Capacity reviews** (slides) | Lifecycle and operations, security and compliance, capacity and efficiency, for the call |
| Managed service and TAM | **MSP Service Report** | Service position by customer: health, SLA, incidents, capacity, contracts |
| Managed service and TAM | **Handover Brief** | What an incoming TAM needs: profile, team, inventory, risks, contracts, open work |
| Managed service and TAM | **Progress Report** | Progress against the plans, in document form |
| Managed service and TAM | **Estate Insights** | Estate-wide figures and where they differ |
| Managed service and TAM | **Risk Burn-Down** | How fast risks close and the order of the fixes |
| Managed service and TAM | **Recurring Issues** | What support cases show coming back, by cluster, platform model, release line and drive model |

**Monthly call decks.** Seven PowerPoint decks for a customer call: Management Summary, Executive Review, Operations and Lifecycle Review, Security and Compliance Review, Capacity and Efficiency Review, Success Plan Progress and Cabling and Shelves Review. A deck with nothing to show for the scope is not made (and `_Contents.txt` says so).

**Planner reports.** Besides the documents above, the Action Planner sections that are reports in their own right (Summary, Technical Risks, Security Advisories, Support Cases, OS Upgrades, Switch Validation, Logistics & Health, Guidelines, Recommendations), the **StorageGRID** and **E-Series** assessments (only when the scope has such systems), the **As-Built** workbook (Excel) and the **Support Case Pack** (one system at a time) can be downloaded from their own tabs.

### Download formats

Every download button asks which format to save: **Text (.txt)**, **Markdown (.md)** or **Word (.docx)**; decks are PowerPoint (.pptx). **Download All** asks once, applies the choice to every document and saves one zip. The Word file is built inside the app (no library, fully offline) as **A4 portrait** with real structure: titles and sections become Word headings, "Label: value" blocks and " | " rows become tables with shaded headers, bullets and numbered steps become lists, and CLI commands are set in a shaded monospaced style. Every Word deliverable carries the same **customer-ready house format** -- a title block (title, customer, date), a running header, a "Confidential -- prepared for <customer>" footer with Page X of Y, one heading scale, navy-header banded tables and consistent spacing -- so it needs no reformatting before it goes out.

The **As-Built Configuration Document** additionally has its own **Export Excel** button — a real 4-sheet `.xlsx` workbook (Systems, Shelves, SVMs & LIFs, Risks; one row per system/shelf/LIF/risk, frozen header row, autofilter), also built inside the app with no library. It's the one deliverable whose underlying data is genuinely tabular; the narrative deliverables stay txt/md/docx since reflowing prose into spreadsheet cells wouldn't be more useful than the document.

### Tracker import

StorageGRID and Platform Insights findings are also imported into the Remediation Tracker like any other finding (ids `sg-<serial>-<slug>`, category StorageGRID).

### Word export of every Action Planner view

Section titles are real Word headings everywhere (navigation pane, table of contents): in the deliverables a short title that introduces a table, list, underline or labelled lines becomes a heading, and in the tab exports a bold or small-caps label above a table or list does. A heading with nothing under it is not printed.

Besides the deliverables, **every Action Planner tab** has a **Download Word** button that exports what is on screen as a formatted A4 document, built in the app with no library (offline). The converter keeps every word, separates paragraphs, turns tile rows into Metric / Value / Detail tables, turns `SYSTEM:` lines and card headers into headings, removes sort arrows and UI-only labels, and never truncates text the screen truncated for space. Tabs with a dedicated export (StorageGRID, Firmware Currency, Technical Risks, Security Advisories, OS Upgrades, Recommendations) use it instead. **Technical Risks**, **Security Advisories** and **OS Upgrades** are purpose-built reports: a summary, a compact per-system table, and then each distinct issue, advisory or upgrade path written once with every affected system listed (hop-by-hop upgrade steps as bullets), instead of repeating the full remediation under every system. Stat tiles become Metric / Value tables, case, system and switch headers become headings, and 30/60/90-day trend rows become a table. Layout was verified from the generated Markdown/structure for every view and several customers; open one in Word before sending it to a customer if layout matters.

### What every narrative deliverable opens with

Each narrative deliverable starts with a **Decisions needed** block: the top five actions, each with why it matters, a suggested timing and an owner. The Health & Lifecycle Report also carries the full plan table (type of change, timing, owner), an **Upgrade Sequence** (clusters in waves: pre-release, unsupported or critical first; MetroCluster DR site first), **Hardware Refresh Planning** (order-by and migrate-by dates, TB to migrate) and a **Capacity Trend** from Active IQ's monthly cluster history (drained or decommissioning clusters and temporary spikes are called out).

### Unbranded documents

Every document and deliverable is an interpretation of the data collected from NetApp Active IQ, and says so in one basis line under its title; none names the tool that produced it. Active IQ's own figures are labelled as Active IQ's, and anything derived from them is marked *derived*.

### Progress, and where a long list is

Documents that report on a period carry **What changed** (risks first raised in the last 30 days, the most serious kinds first) and a **Better / Unchanged / Worse** scorecard: critical, high and medium risks, open severity 1 and 2 cases, systems with ransomware protection on (of the systems that report it), systems with a lapsed contract (both counted once per cluster, grid or array), the average efficiency ratio and the number of system records, each compared with 30, 60 and 90 days ago from the daily snapshots AutoTAM keeps. Where less history exists than the window asks for, the note says so.

A topic that is too long to repeat in every document is summarised where it applies, and the document says where the complete list is: a **Related Findings, and Where the Complete List Is** section gives the count in the scope for known exploited vulnerabilities, hardening gaps, configuration findings, unowned drives, SnapMirror findings, switches needing attention, new risks and hardware end of support, and names the document (and tab) that holds the whole list. A list cut inside a document ends with where the rest is.

### Accuracy rules the deliverables follow

- One definition per fact across all documents (contract state, ARP, CVEs, OS currency, runway, sustainability) so the same number never differs between documents.
- Tri-state everywhere: confirmed enabled / confirmed disabled / not reported. "Not reported" is never counted as "disabled" or "protected".
- SnapMirror is a relationship **count** in Active IQ (no destination, type or lag), and MetroCluster partners are not reported (pairs are inferred from cluster names and labelled as such).
- No invented figures: no TCO, savings, power/CO2 or admin-time estimates. The only cost figure is capacity saved at the rate set in Settings.

### Auditing the deliverables

`tools/audit_deliverables.py` generates every deliverable for every customer scope in parallel headless browsers (44 scopes in about 35 seconds) and flags placeholders, invented-figure phrases, NaN/undefined, negative counts, numbers that disagree between documents and other customers' names. Run it after any deliverable change: `ARIA_URL=http://127.0.0.1:8080/ python tools/audit_deliverables.py 8` (needs `pip install playwright` and `playwright install chromium`).

---

## 8. Scores, KPIs & Metrics Reference

### Findings vs general guidance

Everything AutoTAM produces is one of two kinds, and the tool and every deliverable now say which:

| Kind | What it is | How it is marked |
|---|---|---|
| **Finding** | A condition detected on this customer's actual systems (from Active IQ telemetry or AutoTAM's analysis of it). It names the system, the risk ID or the measured figure. | `FINDING` tag in the app; "Finding" label in Word/Markdown/text |
| **General guidance** | Remediation steps, options and trade-offs, best practices, recommendations and "NetApp advises..." statements. They apply to any system with the same condition and say nothing about a particular system. Verify them before acting. | `GENERAL GUIDANCE` tag in the app; "General guidance" label in documents |

Every downloaded deliverable opens with a short "How to read this document" note stating this.

### Capacity terms (read this before comparing numbers)

| Term | Meaning | Where it appears |
|---|---|---|
| **Usable capacity** | Physical space available to a system for data | Capacity charts, runway, SAN & NAS "LUN size / usable" |
| **Physical used** | Space actually consumed on the disks after dedupe and compression | Capacity charts and totals, Value & ROI |
| **Provisioned (configured) size** | The size a LUN or volume is *set to*, which is what hosts see. With thin provisioning it is a promise, **not space used**, and it can be larger than the system's usable capacity | SAN & NAS tab, system cards, deliverables |
| **Overcommit (LUN size / usable)** | Provisioned LUN size divided by the system's usable capacity. Above 1x is normal for thin provisioning | SAN & NAS tab |

Rules AutoTAM follows: LUNs are stored inside volumes, so **LUN size and volume size overlap and are never added together**; provisioned sizes are **never part of the capacity totals** (those use physical used and usable only); and overcommitment is flagged as a finding **only when the system is also 80% or more full**, because that is when thin provisioning can cause failed writes. Every screen and deliverable that shows a provisioned size explains this in a sentence.

### Account Health Score (0-100)
Composite index measuring overall customer account posture. Used in: TAM tab gauge, deliverables, MEDDPICC brief.

**Formula**: Weighted sum of 8 components (a ninth, Performance headroom, 6 points, applies only when a StoragePerf snapshot exists). The score is scaled to the weights that apply: ARP and Data Reduction are scored over ONTAP systems only and left out when the scope has none.
| Component | Weight | Description | Scoring |
|---|---|---|---|
| ASUP Compliance | 15% | Systems reporting AutoSupport within 7 days | % compliant × 15 |
| ARP Enablement | 12% | Autonomous Ransomware Protection enabled | % enabled × 12 |
| OS Firmware Currency | 12% | ONTAP version ≥ recommended minimum | % current × 12 |
| HW Firmware Currency | 8% | SP/MB/DQP/Shelf/Drive firmware composite score | (composite / 100) × 8 |
| Support Contract Coverage | 13% | Real isContractActive status from Active IQ | % covered × 13 |
| Risk Posture | 20% | Inverse of critical/high risk count | max(0, 1 - (criticals × 0.15 + highs × 0.05)) × 20 |
| Data Reduction | 10% | Avg DR ratio, capped at 5:1 | (avg ratio / 5) × 10 |
| Case Health | 10% | Support case health score (computed from real case data) | (avg score / 10) × 10 |

**Grading**: A (≥90), B (≥80), C (≥65), D (≥50), F (<50)

---

### Official Active IQ Health Score (0-100) — distinct from the Account Health Score above

NetApp's own vendor-issued score, computed by Active IQ itself from AutoSupport freshness, OS freshness, firmware, security hardening, sustainability, uptime, EOS exposure, add-on adoption, and tech refresh. Fetched **per real customer** (`summary(nagpId: ...) { healthScore }`), not derived or re-weighted by this tool — the raw figure Active IQ reports.

**Why two scores exist:** this tool's own Account Health Score (above) is a locally-computed, fully transparent 8-factor blend so a TAM can see and explain exactly why a score is what it is. Active IQ's Official Health Score is the authoritative number NetApp itself publishes, using a real methodology this tool doesn't control or fully see inside. The two can and do genuinely diverge for the same account — that's expected, not a bug, and both are shown side by side (Overview KPI tile, QBR Pack) rather than one silently overwriting the other.

Shown alongside this tool's Account Health Score, never merged with it. Falls back to an honestly-labeled fleet-wide figure only when the current scope spans more than one customer (Active IQ has no single real score for a multi-customer selection).

---

### Cost of Inaction Score
Weighted urgency score quantifying risk exposure from not acting. Maps to MEDDPICC element "I — Implicate the Pain". Higher = more urgent.

**Formula**: `(critical risks × 10) + (high risks × 3) + (CVEs × 5) + (EOSA systems × 8) + (capacity red systems × 7) + (no ARP systems × 2)`

| Factor | Weight | What It Counts |
|---|---|---|
| Critical risks | ×10 | Active IQ risks with severity = critical |
| High risks | ×3 | Active IQ risks with severity = high |
| Security advisories | ×5 | Unpatched CVE bulletins |
| EOSA systems | ×8 | Systems near End of Support |
| Capacity critical | ×7 | Systems with ≤60 days runway |
| No ARP | ×2 | ONTAP systems confirmed without ransomware protection (unknown status is not counted) |

**Interpretation**: the score is a weighted sum of the factors above; a higher score means more cost of waiting. It carries no fixed bands.

---

### Feature Adoption Score (per system, shown as X/4 and %)
Counts only real feature checks (ARP, SnapMirror, HA, AutoSupport and, where NAS volumes are reported, thick volumes on a system 80% full or more and volumes without efficiency); unreported checks are left out of the denominator — not a general health/compliance blend. A feature the API doesn't report for a given system is excluded from that system's denominator rather than counted as failing, so a system where e.g. 1 of the 4 features isn't reported and the other 3 are all enabled shows "3/3", not a diluted "3/4".

| Feature | What's Checked |
|---|---|
| ARP | Anti-Ransomware Protection enabled (`isARPEnabled`) |
| SnapMirror | At least one SnapMirror relationship configured (real per-cluster count; excluded from the denominator, not counted as failing, when a system isn't part of any cluster Active IQ returned) |
| HA | HA pair configured |
| AutoSupport | AutoSupport turned on (real `AutoSupportStatus` enum: ON counts as adopted, OFF/DECLINE as not) — replaced QoS, which was removed after confirming live via GraphQL schema introspection that Active IQ's API has no QoS/adaptive-policy field at all, so that column could never show real data for any customer |

Shown in **Action Planner → Feature Adoption** as a per-system matrix (✅ confirmed enabled / ❌ confirmed disabled / — not reported by the API), with a fleet-wide adoption-rate tile per feature above the table.

---

### Success Plan Suggestion Triggers

Each of the 23 templates in **Success Plans → Suggested Success Plans** fires only when its real trigger condition is met against a specific customer's harvested data — never speculatively. Grouped by which role's account-planning angle each one targets.

| Template | Real Trigger | Lifecycle Stage |
|---|---|---|
| Critical Risk Remediation | ≥1 open critical risk, or ≥3 open high-severity risks | Prevent & Solve |
| Best Practice & Configuration Hardening | ≥3 open configuration or best-practice findings that are not CVEs and not critical/high (security-category findings belong to the security plan) | Operate & Optimize |
| Ransomware & Security Hardening | ≥1 system without ARP enabled, or ≥1 open security-category risk | Prevent & Solve |
| EOL/EOS Tech Refresh Planning | ≥1 system reaching hardware End of Support within 12 months (real per-system EOA/EOS date) | Expand & Evolve |
| Support Contract Renewal & Expansion | ≥1 system with a support contract expiring within 90 days | Expand & Evolve |
| Operational Health & Feature Optimization | Account Health Score below 70 | Operate & Optimize |
| New Deployment Onboarding | ≥1 system shipped within the last 6 months (real `originalShipDate`) | Onboard & Implement |
| Storage Efficiency & Cost Optimization | ≥1 aggregate not using FabricPool tiering, or ≥1 aggregate with dedup/compression disabled | Operate & Optimize |
| Recovery Objectives Review | ≥1 ONTAP system with no SnapMirror, MetroCluster or SyncMirror reported (replication is optional: the plan asks whether the recovery objectives are met by snapshots, backups or HA) | Prevent & Solve |
| OS & Firmware Currency Improvement | ≥3 systems below Active IQ's minimum recommended OS version | Operate & Optimize |
| Support Case Escalation Review | ≥2 open Severity 1/2 support cases | Prevent & Solve |
| Capacity Planning & Growth | ≥1 system with ≤60 days of projected capacity runway | Operate & Optimize |
| Expired Contract Recovery | ≥1 system with no active support contract | Expand & Evolve |
| **AutoSupport Connectivity Restoration** *(TAM)* | ≥1 system with no AutoSupport transmission in 7+ days | Prevent & Solve |
| **MetroCluster Health Remediation** *(TAM)* | ≥1 MetroCluster system with a Mediator-unreachable or AUSO-disabled risk finding | Prevent & Solve |
| **Hardware Firmware Currency** *(TAM)* | ≥2 systems behind on SP/BMC or motherboard firmware | Operate & Optimize |
| **Contract Co-Termination Opportunity** *(SAM)* | ≥2 systems with contracts expiring within 90 days of each other | Expand & Evolve |
| **Licensed Feature Utilization Gap** *(SAM)* | ≥1 system licensed for ARP or SnapMirror but not confirmed using it | Expand & Evolve |
| **Security Control Baseline** *(TAM)* | ≥2 ONTAP clusters with one of eight security hardening controls (for example cluster peering encryption, self-encrypting drives or remote configuration backups) that Active IQ reports as not in place | Prevent & Solve |
| **SnapMirror Replication Health** *(TAM)* | ≥1 ONTAP cluster with a SnapMirror update-failure finding open in Active IQ | Prevent & Solve |
| **Drive & Shelf Firmware Currency** *(TAM)* | ≥2 clusters with drive, shelf-module or disk-qualification-package firmware that Active IQ reports as out of date | Operate & Optimize |
| **Sustainability Score Improvement** *(TAM)* | ≥2 clusters whose Active IQ sustainability score is below 60% | Operate & Optimize |
| **Remediation SLA Compliance Recovery** *(MSP)* | Remediation Tracker SLA compliance below 80% (≥3 open items) | Prevent & Solve |

Adopting a suggestion pre-fills the created Active IQ Success Plan with the specific systems, findings, and remediation text behind that trigger — see [Success Plan Management](#success-plan-management) in Use Cases. Each template carries its own measure, target rule and time horizon (for example *critical and high findings: baseline 40, target 10 or fewer, in 90 days*; *no AutoSupport in 7 days: target none, in 30 days*), which AutoTAM re-measures on every harvest.

---

### Capacity RAG (Red/Amber/Green)
Per-system capacity runway classification.

| Color | Threshold | Meaning |
|---|---|---|
| 🔴 Red | ≤ 60 days | Critical — immediate action required |
| 🟡 Amber | ≤ 180 days | Warning — plan expansion |
| 🟢 Green | > 180 days | Healthy runway |

---

### Software Currency Index
Average number of ONTAP minor versions behind the recommended release across the fleet. Lower is better. 0.0 = fully current.

---

### Mean Time to Resolve (MTTR)
Average resolution time in days for closed support cases. Calculated as: `(sum of closedDate - createdDate) / count of closed cases`.

---

### ARP Coverage
Percentage of ONTAP systems (where ARP status is known) with Anti-Ransomware Protection active. Uses known-system denominator to avoid inflated disabled counts.

---

### Co-Term Opportunities
Groups of systems whose support contracts expire within 90 days of each other — candidates for co-termination into a single renewal.

---

### MEDDPICC Framework
Sales qualification methodology integrated into deliverables:
| Letter | Element | Storage Example |
|---|---|---|
| M | Metrics | Health score, DR ratio, TB saved, capacity runway |
| E | Economic Buyer | Domestic parent, sales rep, propensity |
| D | Decision Criteria | Feature adoption %, OS currency, DR benchmarks |
| D | Decision Process | Phased remediation roadmap (critical→lifecycle→optimization) |
| P | Paper Process | Contract pipeline, co-term opportunities, service tiers |
| I | Implicate Pain | Cost of Inaction score, CVE exposure, EOSA countdown |
| C | Champion | Primary contact, case health score, engagement history |
| C | Competition | Tech refresh candidates, platform age, EOA hardware |

---

### Risk Safety Tiers (ITIL)
Change management classification for remediation actions:
| Tier | Description | Examples |
|---|---|---|
| Non-Disruptive | No service impact | Config changes, enable features |
| Disruptive but Data-Safe | Service interruption, no data loss | Firmware upgrades, takeover/giveback |
| Destructive or Irreversible | Potential data loss | Volume deletion, sanitization |

---

### Data Reduction Ratio
Dedupe + compression only (excluding snapshots). Fallback cascade:
1. `dataReductionRatioSys` — API primary field
2. `dedupSaved + compactionSaved` — derived ratio
3. `logicalNoSnaps / physicalNoSnaps` — snapshot-excluded capacity
4. N/A — displayed when no valid source available

---

### GraphQL Telemetry Additions
Core API fields harvested for the cabling and port views (later fields are listed in `api_queries.json`):
- `networkPorts` (port role, link status, broadcast domain, speed, MAC, MTU)
- `vservers` (SVM id, name, type, logicalInterfaces with failover config)

---

## 9. Security & Data Privacy

### Tool Security Guarantees

| Guarantee | Detail |
|---|---|
| **100% Local** | All data stays in browser `localStorage` and local SQLite (`aiq_cache.db`). Nothing goes to any cloud service |
| **Deterministic** | No models or external generation services anywhere in the stack. All outputs are fully deterministic |
| **No Telemetry** | The tool does not phone home, collect analytics, or transmit metadata of any kind |
| **Official NetApp APIs Only** | Customer data goes only to the Active IQ APIs you configure (`gql.aiq.netapp.com`, `api.activeiq.netapp.com`) and to the direct systems you add; the reference scanners read only public pages (docs/DATA_SOURCES.md); dark site mode blocks every outbound connection |
| **Read-Only by Default** | Almost every feature only reads telemetry via the Active IQ API. The exceptions (risk acknowledge/withdraw, qualified-version update, Success Plan create/update/close) write back to the customer's live Active IQ account, are clearly labeled "Writes to Active IQ" in the UI, and always require an explicit confirmation/justification prompt before firing. Never executes commands against production storage systems |
| **Human-Reviewed Remediation** | All CLI outputs go into change tickets for human review and CAB approval — nothing is auto-executed |
| **Offline After Sync** | Once synced, the dashboard operates fully offline from the local cache |
| **Minimal Footprint** | No install, no persistent services, no registry modifications, no external shares |

### Security Intelligence Database

The tool maintains a **live security advisory database** in [`security_bulletins.json`](data/security_bulletins.json), cross-referenced against every system's ONTAP/StorageGRID/SnapCenter version at enrichment time. This is **in addition to** advisories returned by the Active IQ API.

> [!IMPORTANT]
> The server (`python server.py`) must be running for advisory data to load. If the server is offline, the database will be empty and the **Security Advisory Database** indicator in the Sync panel will show ⚠️ **server offline**.

| Metric | Value |
|--------|-------|
| **Current advisory entries** | **over a thousand** (about 1,250 at the time of writing, of which 17 are CISA KEV-flagged; the live figure is `bulletinCount` in `data/security_bulletins.json` and grows with each scheduled scan) |
| **CISA KEV confirmed** | see the Overview card (live count) |
| **Coverage period** | 2024 – 2026 |
| **Products covered** | ONTAP 9, StorageGRID, SnapCenter, Astra Trident, SAN Host Utilities, Active IQ Unified Manager |
| **Database file** | `data/security_bulletins.json` — single source of truth |

#### How the Database Grows

```
EnrichmentScheduler (background timer, default 6h)  →  scans CISA KEV, NetApp PSIRT,
NVD, EPSS  →  merges into data/security_bulletins.json (dedup by id)
                                                         ↓
App startup / harvest / Refresh button  →  GET /api/bulletins  →  in-memory DB  →  enriches all systems
```

A real, independent `EnrichmentScheduler` background thread — started automatically when `server.py` launches, and running regardless of whether a browser tab is open — scans CISA KEV, NetApp PSIRT, NVD, and EPSS on a configurable interval (default every 6 hours; **Settings & Config → Enrichment Scanner**) and merges any new entries into `data/security_bulletins.json`, deduplicated by `id`. Every completed fleet harvest (manual or from the separate **Auto-Refresh Fleet Data** scheduler) also triggers a scan if one isn't already running. **No code edits to `app.js` are ever needed.**

#### Adding a New Advisory Manually

**Option A — POST to server (preferred, server must be running):**
```bash
curl -X POST http://localhost:8080/api/bulletins \
  -H "Content-Type: application/json" \
  -d '{"bulletins":[{"id":"NTAP-YYYYMMDD-XXXX","cve":["CVE-XXXX-XXXXX"],"cvss":8.5,"severity":"high","title":"...","description":"...","affectedProducts":["ONTAP"],"affectedVersions":{"ontap":[{"from":"9.x.y","to":"9.x.yPn"}]},"fixedVersions":{"ontap":["9.x.yPn+1"]},"mitigation":"Upgrade to ...","published":"YYYY-MM-DD","link":"https://security.netapp.com/advisory/..."}]}'
```

**Option B — Edit `data/security_bulletins.json` directly:** Add an entry to the `bulletins` array, restart the server, then click **🛡️ Refresh Security Advisory DB** in the Sync panel.

#### Sources

| Source | Type |
|--------|------|
| `security.netapp.com` (NetApp PSIRT) | Official NetApp advisories (NTAP-YYYYMMDD-XXXX) |
| MITRE CVE | CVE dictionary cross-reference |
| NVD / NIST CVE API | CVSS scores, affected version metadata |
| CISA Known Exploited Vulnerabilities (KEV) | Active exploitation status |
| GitHub Security Advisories | Trident / Golang dependency CVEs |
| NetApp KB | Operational bugs (CONTAP-xxxxxx IDs) |
| Tenable, SentinelOne, Eclypsium, CIRCL | Threat intelligence cross-reference |

#### 🚨 CISA KEV — Actively Exploited Entries

> **This list is maintained dynamically.** When CISA adds a NetApp-related entry to the Known Exploited Vulnerabilities catalog, it is picked up on the next Reference Library sync and flagged 🚨 in the dashboard's Security Bulletins panel. The set of flagged entries will change over time as new exploits are confirmed and old ones are resolved. Always defer to the live dashboard or the [CISA KEV catalog](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) for the current, authoritative list.

KEV-flagged advisories in the dashboard include full detail: affected products, CVSS score, exploitation status, fix version, and CLI remediation steps where applicable.


> **Data policy.** This repository contains source code only. Data that comes from NetApp, Active IQ or other third-party sources (advisory database, firmware baselines, interop matrix, hardware documentation, reference library, demo data, caches, exports) is harvested and generated **locally, on the machine that runs AutoTAM**, is stored in the git-ignored `data/` folder and the local cache, and is never committed or uploaded to this repository. See [data/README.md](data/README.md). Files named in this document under `data/` are created on first run or sync.

### The API definition file (`api_queries.json`)

Every Active IQ call AutoTAM makes is defined in one flat JSON file, [`api_queries.json`](api_queries.json). The program contains no endpoint URLs and no query text of its own:

| Section | What it holds |
|---|---|
| `endpoints` | The GraphQL URL and the REST base URL |
| `rest` | REST calls (method, path, how the token is sent) |
| `graphql` | Every query and mutation, one named entry each (including the Success Plan create/update mutations for plans, milestones and actions, and the risk acknowledge/withdraw mutation) |
| `fragments` | Reusable field lists, inserted with `<<@NAME>>` |
| `arguments` | Optional request arguments (cursor, watchlist scope, product types) |
| `rest_diagnostics` | The REST paths the Settings diagnostics page tries |

**API reference.** AutoTAM's queries are written against the public Active IQ GraphQL schema reference published on Apollo GraphOS Studio ([ActiveIQ-Graph-Prd-API, variant `current`](https://studio.apollographql.com/public/ActiveIQ-Graph-Prd-API/variant/current/schema/reference)). They are kept in one JSON file, `api_queries.json`, which the engine reads when it starts; the program itself contains no query text. Every query is validated against the reference with `python tools/validate_api_queries.py`, and newer fields (monthly statistics, risk metadata, per-volume settings, aggregate forecasts, contact roles) are chosen from it. The check needs `pip install graphql-core`; the result of the last one is recorded under `schema_reference` in the file.

**Editing it.** The `_readme` block at the top of the file explains the placeholders and the three-size systems field list; each query, fragment and argument has a `description`. To change a field list, edit the entry under `fragments`. To add a query, add an entry under `graphql`. To use a different endpoint, change `endpoints` or the `path` of a `rest` entry. The file must stay valid JSON (a syntax error stops AutoTAM from calling Active IQ); the server log prints `[API] Loaded API definitions from ...` with the path of the copy it used. 

Edit the file by hand to change a query, add a field or point a call at a different endpoint, then start a new sync (the server re-reads the file when it changes; reload the page for the browser side). A copy placed next to the executable overrides the bundled one. `<<name>>` placeholders are filled in by AutoTAM when it sends a request.

### Running AutoTAM for a team (Docker / Kubernetes)

AutoTAM runs in a container with sign-in and roles for a team: `docker compose up -d --build`, or the manifests in [`deploy/k8s`](deploy/k8s). Two sign-in modes (`ARIA_AUTH=local` accounts, or `header` single sign-on through your proxy) and two roles (admin, read-only viewer). One instance, one volume. Full instructions, the settings table and the limits are in [docs/DEPLOY.md](docs/DEPLOY.md).

### Where the data comes from

**This repository contains source code and documentation only: no third-party or proprietary data.** Nothing from NetApp's systems, from Active IQ, or from any customer is stored in it, and the demo data is fictional. The open-source libraries it includes are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

At run time AutoTAM reads **your own Active IQ account** (with your own token). The Active IQ queries are developed and maintained using the [public Active IQ GraphQL schema reference](https://studio.apollographql.com/public/ActiveIQ-Graph-Prd-API/variant/current/schema/reference) on Apollo GraphOS Studio: the fields a query asks for are chosen from that reference, every query is validated against it, and a query is corrected when it disagrees with it. The queries are kept, for reference and for the engine to use, in the JSON file [`api_queries.json`](api_queries.json); the program itself contains no query text. It also reads **public sources that need no login** (CISA KEV, NVD, FIRST EPSS, NetApp's published security advisories, knowledge-base articles and documentation, public GitHub and PyPI release data, endoflife.date), and **files you provide** (AutoSupport and StoragePerf exports). The Active IQ API itself is NetApp's service and needs a NetApp account; every other source is public. Nothing retrieved is stored in this repository: it stays on the machine that runs AutoTAM. The full list, with what each source is used for and where in the code, is in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

### Settings

Settings is a set of tabs: **Connection** (Active IQ token, watchlists, customer accounts), **Data & Sync** (automatic refresh, reference-data scanner, Sync Now), **Policies & Reports** (remediation SLAs, value reporting, notifications), **Fleet** (serial numbers and custom subgroups: name a subgroup, tick its systems, create it), **Direct collection** (read Pure Storage arrays and NetApp systems through their own APIs), **StoragePerf**, **Access** (sign-in switch, users and roles), **Backup & Restore** (the whole installation in one file, restorable on a new system), **Raw Capture** (browse everything captured from the Active IQ schema), **Archive** (retired watchlists and systems Active IQ no longer reports, kept with their last known data) and **Advanced** (system metadata and logistics editor). **Data & Sync** also holds the **Reference updater** (see below) and the reference-data card; **Connection** holds **Appearance** (theme) and the **Connection check**, which tests the configured accounts, the system proxy, name lookup and TLS to the Active IQ services, the clock against Active IQ's, the last harvest of each account and any harvest warnings, changing nothing. Keys and tokens save when you leave the field and show "Saved on the server" afterwards, with a Clear link.

### Desktop program (AutoTAM.exe)

The desktop program runs the same server as `python server.py`, in a window of its own. Its settings, tokens, cache and accounts are kept next to `AutoTAM.exe` (or in `%LOCALAPPDATA%\ARIA` if that folder cannot be written to; set `ARIA_DATA_DIR` to choose another). Sign-in is off by default for a single user: turn it on with `AutoTAM.exe --sign-in`, `--no-sign-in` to turn it off, or the switch in Settings > Access. Run it from a local folder, not from a cloud-synced drive. See [docs/DEPLOY.md](docs/DEPLOY.md).

---

## 10. Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| **Port 8080 in use** | Old server process running | Use `start_dashboard.bat` — auto-kills old processes. Or: `netstat -ano \| findstr :8080` → `taskkill /F /PID <pid>` |
| **`python3 -m venv` fails on Debian/Ubuntu ("ensurepip is not available")** | The `python3-venv` package is not installed | `sudo apt install python3-venv`, delete the half-made `.venv` folder and run `./start_dashboard.command` again |
| **Port 8080 in use on Linux/macOS** | Another process (or an earlier AutoTAM) holds the port | `ss -ltnp \| grep :8080` (or `lsof -i :8080`), stop that process, or start on another port: `ARIA_PORT=9090 ./start_dashboard.command` |
| **Page opens only on the server itself** | The server listens on 127.0.0.1 unless told otherwise | Forward the port (`ssh -L 8080:localhost:8080 user@server`) or use the container set-up in docs/DEPLOY.md for a team |
| **Dashboard outdated / tabs missing** | Browser cached old `index.html` | Hard refresh: **Ctrl+Shift+R** |
| **Server won't start** | No usable Python (only when `runtime/win-x64` was deleted) | Restore the folder (`git checkout runtime`) or install Python 3.9+; `start_dashboard.bat` tries winget itself |
| **No data after sync** | Invalid or expired token | Regenerate at Active IQ → Quick Links → API Services |
| **CORS errors in console** | HTML opened as file:// not via server | Always use `http://localhost:8080` |
| **Action Planner tabs missing** | Report not generated yet | Click **Action Planner** → click **Generate** |
| **Sync takes 60–90 seconds** | Large portfolio, first sync | Normal. Subsequent loads use the SQLite cache. Add `?force=1` to URL to force re-harvest |
| **Charts not rendering** | `chart.js` missing | Verify file exists in project folder. Hard refresh (Ctrl+Shift+R) |
| **Node capacity shows 0.0** | API reports cluster-aggregate, not per-node | Dashboard falls back to monthly telemetry. Ensure a full sync completed |
| **Many values show "Unknown" / "Not reported" (shelf firmware, risks, cases, recommendations, renewals)** | Account has no `unfiltered_system_access` privilege (watchlist-scoped only), so unscoped Active IQ queries are rejected | Fixed in v5.6.221: AutoTAM falls back to the auto-discovered watchlists. Restart the server and run a forced harvest (`/api/harvest?force=1`). Anything still "Not reported" is a genuine Active IQ limit, see *Data Active IQ does not provide* below |
| **HTTP 401 on the first sync although the token is right** | A system proxy that cannot be authenticated to (common on macOS with VPN or security gateways) answers the token request | AutoTAM retries once without the proxy (5.6.309) and keeps using the direct path when it works. Run **Settings > Connection > Connection check**; `ARIA_NO_PROXY=1` forces direct. A token pasted with a trailing newline, quotes or `Bearer ` is cleaned automatically |
| **First sync on a new install shows an empty page** | Large fleet, harvest still running | Fixed in 5.6.306: the page keeps watching and shows progress until data arrives. The Connection check shows each account's last harvest and warnings |
| **A harvest returned far fewer systems than the one before (for example 255 of 1,697)** | A page of the systems list kept failing (timeout, dropped connection, proxy error page, 429/5xx). Before 5.6.343 the partial list was saved as complete | 5.6.343 retries the page and, if it still fails, keeps the previous harvest's missing systems and warns in Settings (*the systems list ended early*). Run the Connection check and force a harvest (`/api/harvest?force=1`) once the network is stable |
| **An account shows a warning in Settings > Data & Sync** | Its last harvest failed (usually a refresh token Active IQ no longer accepts); the old data is not current | Create a new refresh token in Active IQ and paste it in Settings > Connection |
| **Success Plan was created but shows fewer milestones/actions than the preview** | Active IQ refused some items | The alert lists them; open the plan and press **Complete missing items** |
| **Success Plans are not updating after a harvest** | Automatic updates are off, the page was not open, or the plan has no stored structure | Tick *Update plans in Active IQ automatically* on the Success Plans tab, keep AutoTAM open through a harvest, or press *Update Active IQ from AutoTAM's measurement* in the plan |
| **StorageGRID grids missing topology/ILM after upgrading** | Cached harvest predates the topology fields | Restart the server and force a re-harvest |
| **Nav footer version differs from `version.json`** | `APP_VERSION` not bumped | Bump `APP_VERSION` in `app.js` with `version.json` and the changelog (console warns when they diverge) |
| **Desktop app won't launch** | Missing `pywebview` | `pip install -r build/requirements_desktop.txt` |

### Data Active IQ does not provide

Confirmed by live schema introspection; these show as *Not reported*, never as a guess:
- E-Series (SANtricity) and StorageGRID nodes have no controller, port or WWPN fields; E-Series reports projected, not actual, power.
- VMware StorageGRID nodes expose no model, drive, version or health detail; no open per-model end-of-support dates for StorageGRID appliances.
- StorageGRID ILM has no active-policy flag; ILM time periods are in days.
- SP/BMC, BIOS and DQP firmware for StorageGRID and E-Series; shelf module firmware is reported only as an outdated count on some systems.
- Cluster switches: only switches monitored by the Cluster Switch Health Monitor (CSHM) carry model, firmware, RCF version and contract; others have only a name. No switch ports, ISL or health fields, and no switch support-contract dates were returned. Some customers have no switch records at all.
- No parts-logistics hub/depot status (only RMA parts), no per-volume identifiers, SnapMirror source/destination/policy/lag (only the number of relationships per cluster; health is built from Active IQ's findings), auto-assign state, or MetroCluster partner (pairs are inferred from names and labelled as such).

---

## 11. Internal Architecture

> This section is an addendum for developers who want to understand, extend, or contribute to the codebase. It is not required reading for daily use.

### High-Level Stack

```
Browser (app.js + styles.css + chart.js)
  │  fetch /api/harvest
  ▼
server.py  ─── port 8080 ───►  SQLite (aiq_cache.db)
  │
  ├── NetApp OAuth (api.activeiq.netapp.com) — token exchange
  ├── Active IQ GraphQL (gql.aiq.netapp.com) — systems/risks/cases/TAM queries,
  │     plus per-customer summary{healthScore}, per-customer
  │     recommendations(customerId:...), and per-system aggregates(...)
  ├── EnrichmentScheduler (background timer) — CVE/PSIRT/NVD/EPSS/version
  │     catalog/firmware baselines/EOA-EOS/IMT, independent of browser traffic
  ├── HarvestScheduler (background timer) — re-syncs the live fleet itself
  │     on its own interval, independent of browser traffic
  └── Library updater (tools/library_updater.py, background timer) — reads the
        official pages the NetApp Reference Library is built from, daily
```

<p align="center">
  <img src="docs/images/architecture.svg" alt="Architecture: the browser dashboard talks only to the local server.py, which is the sole component that calls NetApp OAuth and Active IQ GraphQL and persists results to a local SQLite cache; nothing else leaves the machine" width="820">
</p>

### Repository Layout

```
ARIA/                ← the repository folder (the product is AutoTAM; the folder and repository keep the older name)
├── build/           ← Packaging, installers, build scripts
├── data/            ← Reference data written on first run and by the scanners (security bulletins, firmware baselines, imt_interop.json, version_catalog.json, eoa_database.json); git-ignored, see data/README.md
├── dist/            ← Pre-built desktop app (PyInstaller output)
├── docs/            ← DEPLOY.md (containers), DATA_SOURCES.md, OFFLINE.md, LIBRARY_HARVEST_ROUTINE.md, images
├── deploy/ docker/  ← Kubernetes manifests, container entrypoint (Dockerfile and docker-compose.yml are in the root)
├── reference/       ← The NetApp Reference Library as it ships with AutoTAM (192 digests of NetApp's public documentation, each with its source URL) and `seed/seed_pack.zip` (the reference data a fresh install starts with); no setup needed
├── tests/           ← stdlib unittest suite, about 900 tests (python tests/run_tests.py, or python data/dev/shard_tests.py 12 to run it in parallel)
├── tools/           ← Runtime tools and developer utilities
│   ├── library_updater.py  ← The reference updater (stdlib, no AI); library_sources.json is its page list
│   ├── playbooks.py        ← Remediation playbooks as data (playbooks.json) and the record of findings with no procedure
│   └── dev/                ← Development helpers (bootstrap, maintenance, release, patch library, coverage and document scans); see docs/WORKSTATIONS.md
│   └── derived_reference.py, eoa_list.py, ontap_release_notes.py, netapp_docs_versions.py  ← Reference tables derived from public NetApp pages
│   └── asup_parser.py  ← Offline AutoSupport bundle parser (imported by server.py)
│   └── firmware_harvester.py, reference_harvester.py  ← Firmware version and IMT interop harvesters
│   └── build_demo_dataset.py  ← Builds data/demo_dataset.json (anonymized, real-shaped Demo-mode telemetry) from a live harvest
│   └── verify_rear_panels.py, verify_rear_panels_reverse.py, validate_api_queries.py, audit_deliverables.py  ← Checks run before a release
│   └── guard_sensitive.py  ← Repository guard (pre-commit / pre-push hooks in .githooks): blocks tokens, e-mail addresses, private IPs, serials and harvested customer terms
├── vendor/          ← graphql-core (pure Python), so a fresh clone works without pip
├── runtime/win-x64/ ← Embedded Python for Windows (no install needed there)
├── server.py        ← Python HTTP server + API harvester + firmware auto-discovery + background schedulers
├── aria_auth.py     ← Sign-in (local accounts or header single sign-on) and roles
├── api_queries.json ← Every Active IQ query, mutation and endpoint
├── app.js           ← Frontend application (~68K lines)
├── decks.js         ← Monthly call decks (PowerPoint)
├── direct*.js       ← Direct collection: adapter, documents and view (Pure Storage, NetApp)
├── pptxgen.bundle.js ← PowerPoint writer (vendored)
├── hw_docs_harvester.py, perf_integration.py, resolution_rules.json ← Hardware documentation harvest, StoragePerf integration, risk resolution rules
├── Dockerfile, docker-compose.yml, requirements.txt ← Container image and the pinned packages
├── index.html       ← Compiled single-file build
├── index_src.html   ← Dev HTML shell (loads external app.js + styles.css)
├── styles.css       ← Dark and light theme CSS
├── chart.js         ← Chart.js library (vendored)
├── launcher.py      ← Desktop app wrapper (pywebview)
├── start_dashboard.bat / Start-Dashboard.ps1 / start_dashboard.command  ← Launch scripts (Windows batch, PowerShell, macOS and Linux)
└── version.json     ← Version metadata
```

### StorageGRID, Platform Insights and account scoping (v5.6.203 - v5.6.221)

- **Harvest (`server.py`)**: the StorageGrid topology (sites, nodes, ILM rules, tenants, buckets) and the platform extras are merged by serial from small separate queries (Active IQ rejects queries over its field-count limit). `ESERIES_CAP_FIELDS` -> `storagegridTopology` and `platformExtras` (`_build_platform_extras`); ONTAP-only extras (`ONTAP_EXTRA2_FIELDS`, `_build_ontap_extras2`) are a separate query. The systems query sets `includeStorageGridNodes: true`.
- **Restricted-account scoping**: `_fetch_rows_all_scopes()` queries configured watchlists, else unfiltered, else the auto-discovered watchlists when unfiltered access is blocked. Risk instances, cases and account-level reference data use the same fallback (`_restricted_scope`, `_scope_wl0`).
- **Client (`app.js`)**: new fields must be listed in `enrichSystemTelemetry`'s explicit return object; systems are deduped by serial with fields merged; `_dfStorageGridView` resolves node systems to grids (nodes counted from the grid, not from Active IQ records), `applyStorageGridRisks` injects findings (ids `sg-<serial>-<slug>`, `ariaGenerated`) with recommendations from `_SG_RECS`; `_dfPlatformInsights` builds Platform Insights; `_dfNodeStrip` lists each real node once, classified by its true platform (an E-Series controller that belongs to a StorageGRID node is listed as StorageGRID).
- **Word**: `downloadPlanSectionWord`, `_domToMarkdown`, `compileStorageGridReport`, `compileFirmwareWordMd`, then `triggerFileDownload(..., {format:'docx'})`.
- **Success Plans** (v5.6.339-340): `SUCCESS_PLAN_TEMPLATES` (the triggers) -> `computeSuggestedSuccessPlans` -> `_spComposePlan` (the complete plan; per-template targets in `SP_SPEC`) -> `_spPreviewHtml` -> `_spPushPlan` (plan, milestones, actions; fallbacks for objectives and text length) -> `_spSpecRecord` (the structure kept locally in `success_plan_progress.spec_json` via `/api/plan-progress`). Progress: `computePlanOutcome` re-measures, `_spPlanSyncPlan` decides, `_spApplySync` writes, `autoSyncSuccessPlans` runs after each harvest load (`aria_plan_autosync` in localStorage turns it off). The manual form goes through `_spReadManualForm` and the same `_spPushPlan`. Mutation inputs use `notes: [{message, date}]`; `_cspProgress` reports milestone/action completion.
- **Harvest completeness**: every list query pages to the end (cursor/`after`), nested lists use a page size large enough to return everything (LUNs, volumes and namespaces 100,000; shelf drives 1,000), cases/renewals request every product type, and records of non-controller product types (SnapMirror licence entries, licence managers, storage switches) are harvested into their own `otherProductSystems` list instead of being hidden by Active IQ's default `productTypes` filter. A query that returns a `totalCount` is checked against what was read.
- **LUN history**: the harvest reads every LUN (uuid, SVM, path, size and written capacity; the byte values Active IQ labels KiB) and `_record_luns` writes them to two tables in the cache database when an account is saved: `lun_latest` (each LUN's current state with first and last seen date) and `lun_history` (one dated row when a LUN is new or its size or written capacity changed). `_prune_lun_history` keeps the tables bounded, once a day: history rows older than 180 days are thinned to the last row of each month per LUN, and a LUN not seen for 400 days is deleted with its rows (`LUN_HISTORY_DAILY_DAYS`, `LUN_HISTORY_GONE_DAYS`). `GET /api/lun-history?serial=S` lists a system's LUNs, adding `&uuid=U` returns one LUN's series, and `GET /api/lun-growth?days=30` gives the change in written capacity of the LUNs that are 80% or more written (used for the 30-day column in the SAN & NAS Storage table and the customer report).
- **Release rule**: bump `APP_VERSION`, `version.json`, `CHANGELOG.md` and the top `APP_CHANGELOG` entry together; sync `dist/` and rebuild the exe when `server.py` changes.

### Component Reference

| File | Size | Role |
|---|---|---|
| `server.py` | ~930 KB / ~15,600 lines | Python HTTP server. OAuth exchange, GraphQL queries (systems/risks/cases/TAM data, per-customer health score, per-customer recommendations, per-aggregate detail), normalization, SQLite cache (WAL mode), static file serving, `/api/*` endpoints, cluster name derivation, E-Series hardware synthesis, fleet-driven DQP-based drive firmware auto-discovery, `EnrichmentScheduler` (reference data) and `HarvestScheduler` (live fleet data) background timers |
| `app.js` | ~4.9 MB / ~68,100 lines | JavaScript. AutoTAM enrichment intelligence engine, risk engine, platform-aware upgrade calculator (ONTAP + StorageGRID + E-Series), 36-tab Action Planner renderer (incl. a cross-customer Portfolio Dashboard), document and reader-pack generators with KB enrichment + DR/capacity/adoption/firmware intelligence, chart rendering, Reference Library, Success Plans (real Active IQ read/write, 23 auto-suggestion templates) |
| `decks.js` | ~1,300 lines | The seven monthly call decks, written as PowerPoint inside the app |
| `index_src.html` | ~157 KB | Dev HTML shell — loads external `app.js` + `styles.css`. Changes to `app.js` take effect on browser refresh |
| `index.html` | ~135 KB | Compiled single-file HTML with all JS/CSS inlined. Rebuild after code changes |
| `styles.css` | ~106 KB | Dark and light theme CSS (custom properties), glassmorphism effects, responsive layout |
| `chart.js` | ~209 KB | Local copy of Chart.js library (vendored) |
| `data/security_bulletins.json` | grows with each scan | Live CVE/NTAP advisory database for offline security matching (about 1,250 entries at the time of writing) |
| `data/firmware_baselines.json` | small | Ground-truth firmware recommendations, auto-refreshed by the firmware harvester |
| `data/imt_interop.json` | ~21 KB | IMT interoperability matrix — version compatibility for 20+ third-party integrations (Veeam, Commvault, VMware, Hyper-V, etc.) |
| `tools/reference_harvester.py` | ~60 KB | Reference data harvester — ecosystem docs, firmware baselines, IMT vendor version scraping |
| `data/demo_dataset.json` | ~3 MB | Anonymized, real-shaped telemetry that Demo (mock) mode overlays on the built-in mock fleet; regenerate with `python tools/build_demo_dataset.py` (needs a running server with a live harvest) |
| `data/demo_storageperf.json` | ~200 KB | StoragePerf's demo fleet (NetApp arrays only) captured as a real AutoTAM export; attached to the Harbourview Distribution demo customer; regenerate with `python tools/build_demo_storageperf.py <StoragePerf URL>` (StoragePerf in mock mode) |
| `perf_integration.py` | ~15 KB | StoragePerf (Plumb) integration: validates and stores performance snapshots, pulls them from customer StoragePerf instances on a schedule, and backs the file import (see Settings > StoragePerf Integration) |
| `start_dashboard.bat` | ~1 KB | Windows batch launcher |
| `Start-Dashboard.ps1` | ~2 KB | PowerShell launcher with Python version check |
| `launcher.py` | ~8 KB | Desktop app wrapper (pywebview) |

### Data Flow

```
1. User pastes Refresh Token → Settings → Sync Now
   (or: HarvestScheduler fires on its own timer — no user action needed)
2. server.py: exchange Refresh Token → Access Token (NetApp OAuth, TLS 1.2+)
3. server.py: GraphQL queries to gql.aiq.netapp.com
      Systems · Clusters · Risks · Cases · Watchlists
      Recommendations (account-wide) · Sustainability · Sites · Contracts · OS Catalog
      Official Health Score — summary(nagpId: ...) { healthScore }, once per real customer
      TAM Recommendation scores — recommendations(customerId: ...), once per real customer
      Per-aggregate detail — aggregates(systemSerialNumber: ...), per ONTAP system
4. server.py: normalize response
      – Flatten nested objects
      – Map HA partners
      – Attach cases to systems by serial number
      – Merge risk instances to parent risk definitions
      – Extract switches from port connectivity data
5. server.py: cache full result to SQLite (aiq_cache.db)
6. server.py: return normalized JSON to browser
      – After every harvest, triggers the EnrichmentScheduler's fast scan if
        one isn't already due (CVE/PSIRT/NVD/EPSS/version catalog)
7. app.js: enrichSystemTelemetry() runs on each system
      – Reference Library: EOA flags, CVE version-range matching,
        Kerberos AES detection, SnapMirror policy alignment,
        Varonis EOL, legacy firewall detection
      – Upgrade path calculation (direct + multi-hop)
      – Contract and lifecycle date normalization
      – SnapMirror relationship data
      – Efficiency metrics: dataReductionRatio (dedupe+compression only)
        Space saved: deDuplicationSavedKiB + compactionSavedKiB
8. app.js: store enriched systems in localStorage
9. app.js: render across sidebar tabs, charts, Action Planner
      – Official Health Score / TAM Recommendation Score % resolve to the
        selected customer's own real figure when one customer is in scope
```

**Independent of the request/response flow above:** `EnrichmentScheduler` and `HarvestScheduler` are both real background `threading.Timer` loops started when `server.py` launches. Neither depends on a browser request to fire — see [Background Schedulers](#background-schedulers) below.

### Background Schedulers

Several independent background timers run inside `server.py` (fleet refresh, reference scanners, reference updater, weekly upkeep, StoragePerf pulls, direct collection), all started automatically at launch and all continuing to run whether or not a browser tab is open:

| Scheduler | Class | Default Interval | Refreshes |
|---|---|---|---|
| **Harvest Scheduler** | `HarvestScheduler` | 4 hours (configurable 1–24h) | The live fleet itself — systems, clusters, risks, cases, TAM data, and every real configuration field. Calls the same `_background_sync()` logic a manual force-sync uses. Controlled from **Settings & Config → Auto-Refresh Fleet Data**; status/trigger via `GET /api/auto-harvest/status` and `POST /api/auto-harvest/run` |
| **Library updater** | `library_updater.Scheduler` | First sweep 4 minutes after start, then every 24 hours (`libraryUpdateEnabled`, `libraryUpdateIntervalHours`, `libraryUpdateBudget`) | The pages the NetApp Reference Library is built from: key pages every run (release lists, What's new, end-of-availability, TR indexes, advisories) and the stalest of about 160 source pages, one request a second, public pages only. Compares each with its last read (newer release, new KB/CVE/advisory ids, added/removed lines), checks every new id against AutoTAM's own data, queues what AutoTAM lacks for review, and runs the existing scanners at once when a release, EOA, advisory or What's new page changed. Settings > Data & Sync > Reference updater (*Sweep now*); `GET /api/library/update/status`, `POST /api/library/update/run`, `POST /api/library/update/ack` |
| **Enrichment Scheduler** | `EnrichmentScheduler` | 6 hours (fast group), 7 days (KB crawl) | Reference/ground-truth data — CISA KEV, NetApp PSIRT, NVD, EPSS, ONTAP/StorageGRID/SANtricity version catalog, firmware baselines, EOA/EOS, IMT interop, KB articles. Controlled from **Settings & Config → Enrichment Scanner**; status/trigger via `GET /api/enrich/status` and `POST /api/enrich/scan` |

All use the same pattern: a self-rescheduling `threading.Timer` (daemon thread), a `status()` method the UI polls, an `update_config()` method for live interval changes from Settings without a server restart, and a `run_now()` method for the manual "Refresh Now" / "Scan Now" buttons. A standalone 48-hour loop (`_firmware_harvest_loop`) also re-checks `data/firmware_baselines.json` against NetApp's published firmware as a fallback, independent of both schedulers above.

### Efficiency Calculation

The dashboard uses `dataReductionRatio` from `ONTAPSystemEfficiency.ratio.dataReductionRatio` — **dedupe + compression only, no snapshot savings.** The snapshot-inclusive `efficiencyRatio` is preserved for reference but not displayed as the primary metric. Space saved is `deDuplicationSavedKiB + compactionSavedKiB` only.

**Ratio fallback cascade** (in priority order):
1. `dataReductionRatioSys` — pure DR ratio from the API's `capacity.efficiency.ratio.dataReductionRatio`
2. `dedupSavedKiB + compactionSavedKiB` — derive ratio from `(physical + saved) / physical`
3. `logicalUsedNoSnapsTB / physicalUsedNoSnapsTB` — snapshot-excluded capacity fields (`usedWithoutSnapshotsKiB` / `usedWithoutSnapshotsClonesKiB`)
4. `null` — displayed as "N/A" rather than showing a misleading value

> **Note:** The GQL `... on ONTAPSystem` inline fragment is required for efficiency data. The `ESeriesSystem` type is not supported by the current GQL schema and must not be included in queries — it causes schema validation failures that silently degrade the harvest to the minimal query tier.

### Reference Library — EOA Platforms

> **The EOA platform list is updated dynamically** as NetApp publishes new End-of-Availability notices. Coverage spans all NetApp hardware generations — past, current, and newly announced — across every product family the tool supports. The live database is authoritative; the dashboard's lifecycle view always reflects the latest state.

| Family | Coverage |
|---|---|
| AFF | All EOA AFF A-Series and C-Series generations (e.g. older AFF A-Series and classic C-Series) |
| ASA | All EOA ASA controller generations |
| FAS | All EOA FAS controller generations |
| StorageGRID | EOA appliance node generations (e.g. older SG-series nodes) |
| E-Series / EF-Series | EOA legacy SAN array generations |
| Switches | EOA cluster and MetroCluster switch models (Broadcom, Cisco, NVIDIA) |

### Reference Library — CVE / Security Advisory Database

> **The advisory database is updated dynamically** via the daily Reference Library scan and the **🛡️ Refresh Security Advisory DB** button. Advisories are matched per-system based on ONTAP, StorageGRID, or SANtricity version ranges. The database is not exhaustive — it grows continuously as new advisories are published. Use the dashboard's Security Bulletins panel for the live, current list.

| Category | What’s Covered |
|---|---|
| **Products** | ONTAP 9, StorageGRID, SnapCenter, Astra Trident, E-Series (SANtricity), Active IQ Unified Manager, SAN Host Utilities |
| **Sources** | NetApp PSIRT (NTAP advisories), MITRE CVE, NVD/NIST, CISA KEV, GitHub Security Advisories, NetApp KB, threat intelligence feeds |
| **Severity range** | Critical through Low; CISA KEV-confirmed entries flagged 🚨 |
| **Matching** | Per-system version-range matching — each advisory specifies affected and fixed version ranges; only systems in-range are flagged |
| **Volume** | over a thousand advisory entries (see `bulletinCount`), growing with each Reference Library update. E-Series/SANtricity advisories are included alongside ONTAP and StorageGRID. |

### Reference Library — Firmware Baselines

> **These are stored in [`data/firmware_baselines.json`](data/firmware_baselines.json), differentiated by switch model/generation (not a single flat value per vendor), and are the authoritative live values — the table below is a snapshot and will drift as NetApp ships new qualified releases. Check the dashboard's Switch Validation tab (Action Planner → Risk & Security → Switch Validation) for the current value.**

| Component | Recommended Min |
|---|---|
| Cisco NX-OS (Nexus 9000, cluster/MC-IP/AFX) | 10.4.2 |
| Cisco NX-OS Legacy (Nexus 9336C-FX2, EOA) | 9.3(12) |
| Cisco MDS 9000 (FC SAN) | 9.2(2) |
| Brocade FOS | 9.2.1 |
| Broadcom EFOS (BES-53248, EOA) | 3.12.0.1 |
| NVIDIA Cumulus (SN2100, EOA) | 5.11.0 |
| Cisco Nexus 9332D-GX2B / 9364D-GX2A (AFX 1K) | 10.4.2 |
| Cisco Nexus 9808 (AFX 2K) | 10.6 |

Shelf module firmware has no local baseline: the recommended version comes from Active IQ for each system.

### Reference Library — MetroCluster ISL Requirements

| Parameter | FC Brocade | FC Other | IP |
|---|---|---|---|
| Max Distance | see Hardware Universe | see Hardware Universe | see Hardware Universe |
| Max Packet Loss | 0.01% | 0.01% | 0.01% |
| Max Jitter | 3 ms | 3 ms | 3 ms |
| Required MTU | — | — | see the linked page |

### Development Workflow

```bash
# Serve dev HTML (changes to app.js take effect on Ctrl+Shift+R)
python server.py

# Rebuild compiled index.html after code changes (Windows)
build\build_windows.bat

# Rebuild on macOS/Linux
bash build/build_mac.sh

# Release a verified batch: bumps version.json, APP_VERSION, the APP_CHANGELOG entry, CHANGELOG.md and the ?v= stamps,
# runs the consistency and cross-product checks and rewrites the seed pack (kind is Added or Fixed)
python tools/dev/release.py --title "short title" --notes "generic note" --kind Fixed --items items.json

# Run the regression test suite (stdlib unittest, no dependencies); the sharded runner uses every core
python tests/run_tests.py
python data/dev/shard_tests.py 12

# Before a release: JavaScript syntax, Python lint, API definition check
node --check app.js
python -m pyflakes server.py tools/library_updater.py
python tools/validate_api_queries.py

# Repository guard (also runs as the pre-commit and pre-push hook once
# `git config core.hooksPath .githooks` is set): nothing sensitive may reach git
python tools/guard_sensitive.py --tree HEAD
```

**Release rule:** every code change is a release — bump `version.json`, `APP_VERSION` and a new `APP_CHANGELOG` entry in `app.js`, `CHANGELOG.md` and the `?v=` stamps in `index_src.html` together, then commit and push. Test data, documents and screenshots use placeholders or demo data, never real customer names, hostnames or serial numbers.

---

## Change History

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

---

## 12. Legal & Intellectual Property

> **Full terms:** [LICENSE](LICENSE) · [LEGAL.md](LEGAL.md)

### Ownership

This Software is the **sole and exclusive intellectual property of Obi1 - FZCO**.
Copyright © 2025–2026 Obi1 - FZCO. All Rights Reserved.

### Independent Development

This tool was developed **entirely independently** — on independent time, with independent resources, and without the involvement, direction, or funding of any employer or client, including NetApp, Inc. It does not contain or derive from any proprietary, confidential, or internal NetApp information, customer data, or trade secrets.

NetApp is not affiliated with, sponsoring, or endorsing this Software. Product names referenced (NetApp®, ONTAP®, Active IQ®, etc.) are trademarks of their respective owners, used solely for interoperability documentation.

### License Terms at a Glance

| Use | Permission |
|---|---|
| Personal / educational / research | ✅ Free |
| Internal non-commercial organisational use | ✅ Free |
| **Commercial use of any kind** | ⛔ **Requires Author's prior written consent** |
| Redistribution | ⛔ Requires Author's prior written consent |
| Claiming authorship / removing attribution | ⛔ Prohibited |

This is **not** an open-source or MIT-licensed project. All rights not expressly granted are reserved by the Author.

### Attribution

All permitted uses must retain this notice:
> *Copyright © 2025–2026 Obi1 - FZCO. All Rights Reserved.*
> *[LICENSE](LICENSE) · [LEGAL.md](LEGAL.md)*

---

<p align="center">
  <strong>AutoTAM</strong><br>
  Copyright &copy; 2025&ndash;2026 <strong>Obi1 - FZCO</strong>. All Rights Reserved.<br>
  <a href="LICENSE">Proprietary License</a> &middot; <a href="LEGAL.md">Legal &amp; IP</a> &middot; <a href="CHANGELOG.md">Changelog</a>
</p>

## Third-party software

Open-source components and their licences are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
