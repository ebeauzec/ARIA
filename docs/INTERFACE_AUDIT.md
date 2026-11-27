# Interface audit (2026-11-27, v5.6.813)

Method: every top-level tab and four planner sections captured as screenshots on a real 65-system customer (Playwright, 1500 px wide, plus 390 px for the new pages), and the controls counted on each tab. Screenshots are in `data/dev/shots/` (git-ignored).

## Counts

| Area | What was counted |
|---|---|
| Left navigation | 8 tabs (plus Direct when used), 98 account watchlists listed under them |
| Action Planner | 35 section buttons in 5 groups (Overview 2, Risk and Security 5, Operations and Health 18, Account and Commercial 7, Deliverables 3) |
| Planner tab | 375 buttons on one tab |
| Settings | 10 sub-tabs, 62 buttons, 166 inputs, 19 cards |
| Success Plans | 18 buttons, 17 selects, 16 inputs |

## Findings

1. **No visual language.** Four families sit side by side: glass cards with blue headings (Technical Audit, Support and Ops), solid dark panels with green figures (Value and ROI), tag-heavy list cards (Success Plans), and tinted KPI tiles (home). Each tab chose its own heading size, accent and card style.
2. **Tabs open on detail, not on a decision.** Technical Audit opens on a wall of 40 port-topology boxes. Support and Ops opens on four tiles. Only the home page now says what to do first.
3. **The scope box prints every serial and name.** On Support and Ops and Value and ROI the "Selected" panel lists all systems as running text (about 1,200 characters for 65 systems). It hides the page title, which wraps to four lines beside the scope dropdown.
4. **Duplicated entry points.** Risks and cases appear in Technical Audit and Support and Ops and again in the planner; every planner section has its own download button next to the Deliverables page.
5. **Planner is a list of 35 documents-in-disguise.** Eighteen of them sit in one group. Names mix styles (emoji on some, none on others).
6. **Explanation lives in hover text.** Most controls explain themselves only on hover, which does not work on touch and is invisible in print.
7. **The shell is not responsive.** At 390 px the sidebar keeps its full width and the content is squeezed to a sliver. The new pages adapt (they were tested at 390 px), but they sit inside the old shell.
8. **Settings is well organised** (sub-tabs) but the Connection page opens with a raw dump of all watchlist ids and names.

## Done in 5.6.813

- Home: "Start here" (clusters ranked act now / soon / plan, each tier explained, one release per line, the four steps).
- Action Planner: one Documents page listing every document and deck by reader, with the suggested order; the three old suite buttons are replaced by it.
- A new look (`.ix-*` in `styles.css`): hairline rules, numbered ledger rows, condensed headings, monospace for figures and labels, one signal colour, square corners, light and dark themes, a 700 px breakpoint. System fonts only (the app runs offline).

## Next steps, in order

1. Responsive shell: sidebar collapses to a top bar below 900 px; scope picker becomes one line ("Customer A, 65 systems" with a "Show list" control) on every tab.
2. Give every tab a ledger opening: one sentence saying what the tab is for, the three or four figures that matter, then the detail. Start with Technical Audit (topology moves below the findings) and Support and Ops.
3. Planner: 35 buttons to about 10 (Findings, Upgrades, Capacity, Protection, Hardware and firmware, Contracts, Account, Documents, Time Machine, Plan tracking), the rest as sections inside them.
4. Sidebar: watchlists in a searchable list; "Account filters" explained.
5. Replace hover-only help with a short line under each heading (the new pages are the pattern).
6. Settings: collapse the watchlist dump behind "Show list".
