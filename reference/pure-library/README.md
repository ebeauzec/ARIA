# Pure Storage reference library (shipped copy)

`advisories.json` is the list of CVEs the National Vulnerability Database holds for Pure Storage products (Purity//FA, Purity//FB), read with
`tools/pure_library.py` (Settings > Direct collection > Pure reference library > Update, or `python -c "import sys;sys.path.insert(0,'tools');import pure_library as p;p.sweep('data')"`).
It is public data; AutoTAM uses the copy in the data folder when there is one, and this copy otherwise, so a machine with no internet still has it.
Release dates, long-life status and end-of-life dates are on Pure's customer-only pages and are not read: they are imported from a file (see docs/DIRECT_COLLECTION.md).
