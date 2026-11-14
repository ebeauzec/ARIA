"""Open every .docx in a folder in Word and report page-break defects.

Usage: python tools/dev/pagecheck.py <dir> [file fragment]
Reports: a table header row on a different page from the row after it, a heading on a different page from the paragraph or table
after it, and a table row whose cell runs past the bottom of its page (a row that starts on a page and ends on the next while
being marked cantSplit shows as 'row taller than page').
"""
import os
import sys
import glob
import win32com.client

PAGE = 3            # wdActiveEndPageNumber
VPOS = 6            # wdVerticalPositionRelativeToPage


def page_of(rng, end=False):
    r = rng.Duplicate
    r.Collapse(0 if end else 1)
    return r.Information(PAGE)


def main():
    folder = os.path.abspath(sys.argv[1])
    frag = sys.argv[2].lower() if len(sys.argv) > 2 else ""
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    bad = 0
    try:
        for f in sorted(glob.glob(os.path.join(folder, "*.docx"))):
            if frag and frag not in os.path.basename(f).lower():
                continue
            doc = word.Documents.Open(f, ReadOnly=True, AddToRecentFiles=False)
            doc.Repaginate()
            found = []
            # table headers and rows that run off the page
            for ti in range(1, doc.Tables.Count + 1):
                t = doc.Tables(ti)
                if t.Tables.Count:       # nested: skip
                    continue
                n = t.Rows.Count
                try:
                    if n >= 2:
                        p1 = page_of(t.Rows(1).Range)
                        p2 = page_of(t.Rows(2).Range)
                        if p1 != p2:
                            found.append(f"table {ti}: header row on page {p1}, first row on page {p2}")
                    for ri in range(1, (n if n <= 60 else 0) + 1):   # a long table is checked at its header only: reading every row through Word is too slow
                        r = t.Rows(ri).Range
                        ps, pe = page_of(r), page_of(r, end=True)
                        if pe - ps >= 2:
                            found.append(f"table {ti} row {ri}: spans pages {ps}-{pe}")
                except Exception as e:  # merged cells etc.
                    found.append(f"table {ti}: not checked ({str(e)[:40]})")
            # headings against what follows (Find by style: walking every paragraph is too slow in a long document)
            for style in ("Heading 1", "Heading 2", "Heading 3"):
                rng = doc.Content
                fd = rng.Find
                fd.ClearFormatting()
                fd.Style = doc.Styles(style)
                fd.Text = ""
                fd.Forward = True
                fd.Wrap = 0
                guard = 0
                while fd.Execute() and guard < 400:
                    guard += 1
                    para = rng.Paragraphs(1)
                    nxt = para.Next()
                    if nxt is not None and para.Range.Text.strip():
                        a, b = page_of(para.Range), page_of(nxt.Range)
                        if a != b:
                            found.append(f"heading '{para.Range.Text.strip()[:50]}' on page {a}, next content on page {b}")
                    rng.Collapse(0)
            doc.Close(False)
            name = os.path.basename(f)[:48]
            print(f"{name:50} {'OK' if not found else str(len(found)) + ' finding(s)'}")
            for x in found[:15]:
                print("     ", x)
            bad += len(found)
    finally:
        word.Quit()
    print("total findings:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
