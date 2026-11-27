"""Real-browser check of the spreadsheet, CSV and print outputs: the downloads are caught as the browser makes them (no stub on the download code) and read back, and the
print window is opened as a real popup and inspected.

    python tools/dev/exportcheck.py "<part of a customer name>" [out dir]      (needs Playwright and openpyxl; demo data, mock mode)

Two passes on the same page: first with Active IQ systems only (the columns must be unchanged: no Data Source column, no marks), then after the directly read systems are
merged in (the Data Source / Includes Direct Reads column, the labels, the marks in the print window). Each file is compared with what the page holds: row counts, column
counts per row (a data address cut short by a '#' would show here), labels per system. Exit status 1 when anything fails. The customer is an argument because real names
never go in this repository.
"""
import csv
import io
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

cust = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(devlib.OUT, 'exports')
os.makedirs(out, exist_ok=True)

STUBS = "(() => { window.print = function () { window.__printed = (window.__printed || 0) + 1; }; window.close = function () { window.__closeRequested = true; }; })();"
SCOPE = """(cust) => {
  const names = Object.keys(state.systems.reduce((a, s) => (a[s.customerName] = 1, a), {}));
  const name = names.find(c => new RegExp(cust, 'i').test(c));
  if (!name) return { error: 'no customer matches' };
  try { switchTab('plan'); } catch (e) {}   // the planner's picker only counts while the planner is open
  const sel = document.getElementById('planTargetSelect'); const v = 'CUST:' + name;
  if (![...sel.options].some(o => o.value === v)) { const o = document.createElement('option'); o.value = v; o.textContent = name; sel.appendChild(o); } sel.value = v;
  window.__custName = name; generateActionPlan();
  try { renderCustomerPortfolio(); } catch (e) {}
  return { name };
}"""
COUNTS = """() => {
  const filled = s => !!(s._directFilled && Object.keys(s._directFilled).length);
  const rows = state._portfolioRows || [], ts = state.systems.filter(s => s.customerName === window.__custName);   // the scope the downloads use for a customer
  return { scope: ts.length, scopeDirect: ts.filter(s => s._direct).length, scopeFilled: ts.filter(s => !s._direct && filled(s)).length,
           all: state.systems.length, allDirect: state.systems.filter(s => s._direct).length, allFilled: state.systems.filter(s => !s._direct && filled(s)).length,
           portfolio: rows.length, portfolioDirect: rows.filter(r => state.systems.some(s => s.customerName === r.cust && (s._direct || filled(s)))).length };
}"""

fails = []


def check(ok, text):
    print(('  ok    ' if ok else '  FAIL  ') + text)
    if not ok:
        fails.append(text)


def grab(pg, js, name):
    with pg.expect_download(timeout=40000) as d:
        pg.evaluate(js)
    path = os.path.join(out, name)
    d.value.save_as(path)
    return path, d.value.suggested_filename


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:
        return list(csv.reader(fh))


def csv_checks(label, path, header_col, expect_direct, expect_rows, want_label_rows=None, want_text=None):
    rows = read_csv(path)
    head, body = rows[0], rows[1:]
    check(len({len(r) for r in rows}) == 1, '%s: every row has the same number of columns (%d)' % (label, len(head)))
    body = [r for r in body if len(r) == len(head)]
    check(len(body) == expect_rows, '%s: %d data rows, the page holds %d' % (label, len(body), expect_rows))
    has = head[-1] == header_col
    check(has == expect_direct, '%s: last column %r (%s expected)' % (label, head[-1], header_col if expect_direct else 'no source column'))
    if expect_direct and has:
        vals = [r[-1] for r in body]
        if want_label_rows is not None:
            n = sum(1 for v in vals if v and v != 'Active IQ' and v != 'No')
            check(n == want_label_rows, '%s: %d rows marked as read directly, expected %d' % (label, n, want_label_rows))
        if want_text:
            for t in want_text:
                check(any(t in v for v in vals), '%s: a row says %r' % (label, t))
    return rows


def xlsx_checks(path, expect_direct, c):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    check('Systems' in wb.sheetnames, 'workbook opens; sheets: %s' % ', '.join(wb.sheetnames))
    ws = wb['Systems']
    rows = list(ws.iter_rows(values_only=True))
    head, body = rows[0], rows[1:]
    check(len(body) == c['scope'], 'workbook: %d system rows, the scope holds %d' % (len(body), c['scope']))
    check(len({len(r) for r in rows}) == 1, 'workbook: every row has %d cells' % len(head))
    has = head[-1] == 'Data Source'
    check(has == expect_direct, 'workbook: last column %r' % head[-1])
    if expect_direct and has:
        vals = [r[-1] for r in body]
        n = sum(1 for v in vals if v and v != 'Active IQ')
        check(n == c['scopeDirect'] + c['scopeFilled'], 'workbook: %d rows marked as read directly, expected %d direct + %d filled' % (n, c['scopeDirect'], c['scopeFilled']))
        check(sum(1 for v in vals if str(v).startswith('Read directly')) == c['scopeDirect'], 'workbook: a "Read directly" row per directly read system')


def run_pass(pg, label, expect_direct):
    print('\n== %s ==' % label)
    r = pg.evaluate(SCOPE, cust)
    if r.get('error'):
        sys.exit('no customer name matches ' + repr(cust))
    pg.wait_for_timeout(3000)
    c = pg.evaluate(COUNTS)
    print('  page: scope %(scope)d systems (%(scopeDirect)d read directly, %(scopeFilled)d filled), all %(all)d (%(allDirect)d direct, %(allFilled)d filled), portfolio rows %(portfolio)d' % c)
    check((c['scopeDirect'] + c['scopeFilled'] + c['allDirect'] > 0) == expect_direct, 'the page holds directly read values only in the second pass')
    tag = 'direct' if expect_direct else 'aiq'

    path, fn = grab(pg, "document.querySelector('[onclick=\"downloadAsBuiltXlsx()\"]').click()", 'asbuilt_%s.xlsx' % tag)
    print('  download: %s' % fn)
    xlsx_checks(path, expect_direct, c)

    path, fn = grab(pg, "document.querySelector('[onclick*=\"exportCSV()\"]').click()", 'account_report_%s.csv' % tag)
    print('  download: %s' % fn)
    csv_checks('account report CSV', path, 'Data Source', expect_direct, c['all'], c['allDirect'] + c['allFilled'], ['Read directly from the system itself'] if c['allDirect'] else None)

    path, fn = grab(pg, "document.querySelector('[onclick=\"downloadPortfolioCSV()\"]').click()", 'portfolio_%s.csv' % tag)
    print('  download: %s' % fn)
    csv_checks('portfolio CSV', path, 'Includes Direct Reads', expect_direct, c['portfolio'], c['portfolioDirect'])

    path, fn = grab(pg, "[...document.querySelectorAll('[onclick]')].find(e => e.getAttribute('onclick') === \"downloadDeliverable('CSV')\").click()", 'systems_audit_%s.csv' % tag)
    print('  download: %s' % fn)
    csv_checks('systems audit CSV', path, 'Data Source', expect_direct, c['scope'], c['scopeDirect'] + c['scopeFilled'], ['Read directly from the system itself'] if c['scopeDirect'] else None)

    # Word, Markdown and plain text, downloaded the way the buttons do it (no stub): the cover, header and footer of the Word file follow the scope, the text files carry marks only with direct reads
    docs = {}
    names = ['MANAGEMENT_SUMMARY', 'CONFIGURATION_REVIEW', 'EMAIL', 'RISK_REMEDIATION_BRIEF', 'SECURITY_BRIEF', 'MSP_REPORT', 'HANDOVER_BRIEF', 'SOLUTION_PROPOSAL', 'SALES_PROPOSAL', 'SUSTAINABILITY_REPORT', 'IMPLEMENTATION', 'TICKET']
    for nm in names:
        for fmt in (('docx', 'md', 'txt') if nm == 'MANAGEMENT_SUMMARY' else ('md', 'txt')):
            pg.evaluate("f => { window.__dlFmtOverride = f; }", fmt)
            try:
                path, fn = grab(pg, "downloadDeliverable('%s')" % nm, 'doc_%s_%s.%s' % (tag, nm.lower(), fmt))
            except Exception as e:
                print('  %s (%s): no download (%s)' % (nm, fmt, str(e).splitlines()[0][:60])); continue
            finally:
                pg.evaluate("() => { window.__dlFmtOverride = null; }")
            docs[(nm, fmt)] = path
    print('  downloaded %d documents' % len(docs))
    import docx as _docx
    path = docs[('MANAGEMENT_SUMMARY', 'docx')]
    d = _docx.Document(path)
    cover = [x.text for x in d.paragraphs[:16] if x.text.startswith('Data basis')] + [r.cells[-1].text for t in d.tables[:1] for r in t.rows if r.cells[0].text.strip() == 'Data basis' and 'read directly' in r.cells[-1].text]   # a paragraph, or the row of the Document control table that carries it
    zf = zipfile.ZipFile(path)
    foot, head = zf.read('word/footer1.xml').decode('utf8'), zf.read('word/header1.xml').decode('utf8')
    check(bool(cover) == expect_direct, 'Word cover: Data basis line %s' % ('present' if cover else 'absent'))
    check(('Includes values read directly' in foot) == expect_direct, 'Word footer: direct-read note %s' % ('present' if 'Includes values read directly' in foot else 'absent'))
    check(('includes direct reads' in head) == expect_direct, 'Word header: direct-read note %s' % ('present' if 'includes direct reads' in head else 'absent'))
    if expect_direct and cover:
        check(('%d system' % c['scopeDirect']) in cover[0] and ('on %d system' % c['scopeFilled']) in cover[0], 'Word cover counts the scope (%d read directly, %d filled): %s' % (c['scopeDirect'], c['scopeFilled'], cover[0][:150]))
    # the marks of a text download are told by their footnote (the briefs use the same two symbols for notes of their own)
    FOOT = 'read directly from the system itself'
    marked = []
    for (nm, fmt), path in docs.items():
        if fmt == 'docx':
            continue
        txt = open(path, encoding='utf-8', errors='replace').read()
        if FOOT in txt:
            marked.append('%s.%s' % (nm.lower(), fmt))
    print('  text downloads carrying the direct-read footnote: %s' % (', '.join(marked) or 'none'))
    if expect_direct:
        check(bool(marked), 'at least one text download carries direct-read marks')
    else:
        check(not marked, 'no text download carries a direct-read footnote without direct reads')

    # the print window, as a real popup
    with pg.expect_popup(timeout=30000) as pop:
        pg.evaluate("document.querySelector('[onclick=\"printAsBuiltSection()\"]').click()")
    w = pop.value
    w.wait_for_load_state('load')
    w.wait_for_timeout(1500)
    info = w.evaluate("""() => ({ title: document.title, printed: window.__printed || 0, tables: document.querySelectorAll('table').length, text: document.body.innerText,
        daggers: (document.body.innerText.match(/\\u2020/g) || []).length, dd: (document.body.innerText.match(/\\u2021/g) || []).length,
        first: (document.body.firstElementChild || {}).innerText || '', last: ([...document.body.querySelectorAll('p')].pop() || {}).innerText || '' })""")
    shot = os.path.join(out, 'print_%s.png' % tag)
    w.screenshot(path=shot)     # the top of the page; the whole page is far too tall to look at
    if expect_direct:
        for n, sel in (('mark_name', 'text=/ \u2020$/'), ('mark_value', 'text=/ \u2021$/')):
            loc = w.locator(sel)
            if loc.count():
                loc.first.scroll_into_view_if_needed()
                w.screenshot(path=os.path.join(out, 'print_%s_%s.png' % (tag, n)))
    open(os.path.join(out, 'print_%s.txt' % tag), 'w', encoding='utf-8').write(info['text'])
    print('  print window: "%s", %d tables, %d †, %d ‡, print() called %d time(s); screenshot %s' % (info['title'], info['tables'], info['daggers'], info['dd'], info['printed'], shot))
    check(info['printed'] == 1, 'the print window asks the browser to print once')
    check(info['tables'] > 0, 'the print window holds the document tables')
    has_basis = info['text'].lstrip().startswith('Data basis:') or 'Data basis:' in info['first']
    check(has_basis == expect_direct, 'print window: Data basis line %s' % ('present' if has_basis else 'absent'))
    if expect_direct:
        check(info['daggers'] + info['dd'] > 0, 'print window: the tables carry marks')
        check('read directly from the system itself' in info['last'], 'print window: the footnote closes the page')
    else:
        check(info['daggers'] + info['dd'] == 0 and 'Data basis:' not in info['text'], 'print window: no marks and no basis line without direct reads')
    w.close()
    return c


def session(p, direct):
    """A fresh page: the demo estate with its directly read systems (direct) or without them (the demo switch the Direct collection pane has)."""
    b = p.chromium.launch()
    ctx = b.new_context(viewport={'width': 1400, 'height': 1000}, accept_downloads=True)
    ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true');%s}catch(e){}" % (devlib.version(), '' if direct else "localStorage.setItem('autotam_direct_demo','off')"))
    ctx.add_init_script(STUBS)
    pg = ctx.new_page()
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
    pg.goto(devlib.URL)
    pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000)
    pg.wait_for_timeout(15000)
    pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
    if direct:
        pg.wait_for_function('window.DirectFleet && DirectFleet.loaded && DirectFleet.systems.length', timeout=60000)
        pg.evaluate("DirectAdapter.merge(true)")
    return b, pg


errs, dialogs = [], []
devlib.start_server()
try:
    with sync_playwright() as p:
        for direct, label in ((False, 'Active IQ systems only'), (True, 'with directly read systems merged in')):
            b, pg = session(p, direct)
            run_pass(pg, label, direct)
            b.close()
        print('\npage errors:', errs[:5])
        print('dialogs shown:', dialogs[:5])
        check(not errs, 'no page errors')
        check(not dialogs, 'no alert or confirm dialogs')
finally:
    devlib.stop_server()
print('\n%d failure(s)' % len(fails))
for f in fails:
    print('  -', f)
sys.exit(1 if fails else 0)
