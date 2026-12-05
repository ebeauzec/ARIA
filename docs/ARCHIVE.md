# Archive of retired watchlists and historical systems

AutoTAM keeps every system it has ever harvested. Active IQ allows 100 watchlists, so watchlists get swapped; a system that drops out of the
harvest is archived, not forgotten. Code: `tools/watchlist_archive.py`; interface: Settings > Archive and the sidebar.

## What is kept

| Table (aiq_cache.db) | Holds |
| --- | --- |
| `wl_register` | every watchlist ever seen: name, first/last seen, status (active or retired), member serial numbers |
| `wl_archive_systems` | a system Active IQ no longer returns: its last full record (compressed), last watchlists, reason |
| `wl_returned` | the record an archived system had when it came back, so the earlier period stays part of its history |
| `system_snapshots` | the daily history of every system; never pruned, so Time Machine and the trends run through any gap |

A system that is still reported through any other account is never archived: it is active.
A harvest that returns less than half of the earlier systems or watchlists is treated as a partial read and archives nothing.
Systems with daily history but no full record are kept as slim records (customer, release, contract, risk counts) until a fuller record is found.

## Using it

* Sidebar: **Historical Customers** lists customers none of whose systems are reported now. Nothing is loaded until you click one: the page
  reloads with that customer's archived systems, named `[archived <date>]`, and every view, document and deck treats them like live systems.
* A live customer that also has archived systems (earlier monitoring) shows a **+N earlier** chip that loads them next to the live ones.
* Settings > Archive: a tick box per customer, **Load ticked customers** and **Unload all**. The switch "Load the whole archive" loads every
  archived system (about 1,300 extra systems); leave it off unless needed.
* The set of loaded customers is `localStorage.aria_archive_open`; the browser fetches `/api/library/archive/records?customers=` (names
  separated by a line break). These routes must stay under `/api/library/`.
* If a browser tab runs out of memory while archived systems are loaded, the next open turns the archive off by itself and says so in
  Settings > Archive. `?archive=off` on the page address does the same by hand.

## When a system or customer comes back

When a watchlist is added again and its systems are reported again, they leave the archive list. Their daily history is unbroken from the first
day they were monitored, through the gap, to today. The record they had before the gap is kept (`wl_returned`) and opens from the Archive page,
under **Systems that came back**, with the first-monitored date, the last report before the gap, the return date and the snapshot count.

## What documents say

The Data basis line of every document (`_dfBasisText`) names historical systems included as of their last report (with the date range) and
systems that were not reported for a period and are reported again (the gap, per system group), so a reader never takes a historical figure
for a current one.

## Limits

* A customer is matched by serial number for systems and by customer name for the historical list and the "+N earlier" chip. Replacement
  systems with new serial numbers are earlier systems of the same customer: they show in the chip, not as the same system.
* Slim records give thin reports (no findings or capacity).
* The tracker does not judge items on archived systems; it adds one note saying the system is no longer reported.
