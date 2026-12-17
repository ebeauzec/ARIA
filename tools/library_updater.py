"""AutoTAM reference updater: the weekly library routine, built into the engine (no AI).

What the maintenance routine used to do by hand, AutoTAM now does itself:

  1. Sources.   Every page the NetApp Reference Library is built from (the `Source:` line of each library document), plus a short list of key
                pages AutoTAM always checks (release lists, What's new pages, end-of-availability, TR indexes). With no library folder on the
                machine the list that ships in tools/library_sources.json is used, so a bare install still keeps itself current.
  2. Sweep.     Fetch the key pages every run and the stalest of the others (a budget per run, one request a second), reduce each page to its text,
                and keep a refreshed copy in data/library_refreshed/ (same Source:/Fetched: layout as the library; the library search reads it).
  3. Diff.      Compare each page with the copy from the last run: a newer release number than before, new KB / CVE / advisory / TR ids, or
                lines that were added or removed. Nothing is ever guessed: an event is only what the page text shows.
  4. Check.     Every new id or release number is looked up in AutoTAM's own data (bulletins, advisories, rules, release catalogue). What AutoTAM already
                holds is "covered"; the rest goes to the review queue with the page, the lines that changed and, for known-issue ids, a rules stub.
  5. Tables.    The curated reference tables (data/reference_library.js) are classed as kept up to date by a scanner, partly scanner and partly
                by hand, or by hand. For the hand-kept ones the updater lists which official pages changed since the table was last compiled.
  6. Library.   Entries in the library's CHANGELOG that AutoTAM has not seen are read for ids and versions and cross-checked the same way; an entry
                that says "no material changes" and names nothing AutoTAM lacks is recorded as handled.

Only public pages are read. The support portal, IMT and library.netapp.com are never requested. A compatibility range, a prose
best-practice change or a new kind of check is never written by this module: those go to the review queue for a person.
"""
import difflib
import gzip
import hashlib
import html as _html
import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

UA = 'Mozilla/5.0 (compatible; AutoTAM-reference-updater/1.0)'
RATE_SECONDS = 1.0
MAX_BYTES = 2_500_000
SITEMAP_MAX_BYTES = 12_000_000   # the ONTAP section's sitemap alone is 5.7 MB
SITEMAP_NAME = 'library_sitemap_state.json'
TIMEOUT = 20
TOTAL_SECONDS = 120   # one page, start to end
STATE_NAME = 'library_update_state.json'
REPORT_NAME = 'library_update_report.json'
QUEUE_NAME = 'library_update_queue.json'
SOURCES_NAME = 'library_sources.json'
CACHE_DIR = 'library_refreshed'

ALLOWED_HOSTS = {'docs.netapp.com', 'security.netapp.com', 'www.netapp.com', 'github.com', 'endoflife.date', 'kb.netapp.com', 'www.cisa.gov'}
NEVER_HOSTS = {'mysupport.netapp.com', 'imt.netapp.com', 'library.netapp.com', 'hwu.netapp.com'}   # compliance-ok: the hosts that are never requested

# pages checked on every run (category, title, url)
KEY_PAGES = [
    ('ONTAP-Core', 'ONTAP release support reference', 'https://docs.netapp.com/us-en/ontap/release-notes/release-support-reference.html'),
    ('ONTAP-Core', 'ONTAP 9 what\'s new (highlights)', 'https://docs.netapp.com/us-en/ontap-whatsnew/'),
    ('Kubernetes-Containers', 'Trident release notes', 'https://docs.netapp.com/us-en/trident/trident-rn.html'),
    ('Kubernetes-Containers', 'Trident GitHub releases', 'https://github.com/NetApp/trident/releases.atom'),
    ('Platforms-Hardware', 'ONTAP systems what\'s new', 'https://docs.netapp.com/us-en/ontap-systems/whats-new.html'),
    ('Platforms-Hardware', 'End-of-availability hardware', 'https://docs.netapp.com/us-en/ontap-systems/eoa-hardware.html'),
    ('Platforms-Hardware', 'ONTAP hardware issues (KB index)', 'https://kb.netapp.com/on-prem/ontap/OHW/OHW-Issues'),
    ('Data-Protection', 'SnapCenter release notes', 'https://docs.netapp.com/us-en/snapcenter/release-notes/release-notes.html'),
    ('Data-Protection', 'MetroCluster new features', 'https://docs.netapp.com/us-en/ontap-metrocluster/releasenotes/mcc-new-features.html'),
    ('Cloud-BlueXP', 'Cloud Volumes ONTAP what\'s new', 'https://docs.netapp.com/us-en/storage-management-cloud-volumes-ontap/whats-new.html'),
    ('Cloud-BlueXP', 'StorageGRID what\'s new', 'https://docs.netapp.com/us-en/storagegrid/release-notes/whats-new.html'),
    ('Cloud-BlueXP', 'Disaster recovery what\'s new', 'https://docs.netapp.com/us-en/data-services-disaster-recovery/release-notes/dr-whats-new.html'),
    ('Cloud-BlueXP', 'Backup and recovery what\'s new', 'https://docs.netapp.com/us-en/data-services-backup-recovery/whats-new.html'),
    ('Hypervisors', 'ONTAP tools for VMware vSphere what\'s new', 'https://docs.netapp.com/us-en/ontap-tools-vmware-vsphere-10/release-notes/whats-new.html'),
    ('Networking-Performance', 'ONTAP SAN technical reports', 'https://docs.netapp.com/us-en/ontap-technical-reports/san.html'),
    ('Networking-Performance', 'ONTAP NAS technical reports', 'https://docs.netapp.com/us-en/ontap-technical-reports/nas.html'),
    # every NetApp product line: platforms, software and services (the pages below are public and open without a sign-in)
    ('Platforms-Hardware', 'AFX documentation', 'https://docs.netapp.com/us-en/ontap-afx/'),
    ('Platforms-Hardware', 'ASA r2 systems', 'https://docs.netapp.com/us-en/asa-r2/get-started/learn-about.html'),
    ('Platforms-Hardware', 'ONTAP hardware systems index', 'https://docs.netapp.com/us-en/ontap-systems/index.html'),
    ('Platforms-Hardware', 'E-Series documentation', 'https://docs.netapp.com/us-en/e-series-family/'),
    ('Platforms-Hardware', 'SANtricity what\'s new', 'https://docs.netapp.com/us-en/e-series-santricity/whats-new.html'),
    # the programming interfaces AutoTAM's direct (dark-site) collection reads; facts in docs/STORAGE_API_FACTS.md
    ('Platforms-Hardware', 'StorageGRID Grid Management API operations (section list)', 'https://docs.netapp.com/us-en/storagegrid/admin/grid-management-api-operations.html'),
    ('Platforms-Hardware', 'StorageGRID using the Grid Management API', 'https://docs.netapp.com/us-en/storagegrid/admin/using-grid-management-api.html'),
    ('Platforms-Hardware', 'E-Series Web Services API concepts', 'https://docs.netapp.com/us-en/e-series/web-services-proxy/overview-api-concept.html'),
    ('Platforms-Hardware', 'ONTAP REST: automatic update configurations', 'https://docs.netapp.com/us-en/ontap-restapi/get-support-auto-update-configurations-.html'),
    ('Platforms-Hardware', 'Element software (SolidFire, HCI)', 'https://docs.netapp.com/us-en/element-software/'),
    ('Platforms-Hardware', 'H-series storage node firmware (H410S, H610S)', 'https://docs.netapp.com/us-en/element-software/hardware/fw_storage_nodes.html'),
    ('Platforms-Hardware', 'NetApp HCI end of availability FAQ', 'https://kb.netapp.com/Advice_and_Troubleshooting/Hybrid_Cloud_Infrastructure/NetApp_HCI/NetApp_HCI_End_Of_Availability_(EOA)'),
    ('Platforms-Hardware', 'ONTAP Select documentation', 'https://docs.netapp.com/us-en/ontap-select/'),
    ('Platforms-Hardware', 'Switches for ONTAP storage systems', 'https://docs.netapp.com/us-en/ontap-systems-switches/'),
    ('Operations-Troubleshooting', 'Active IQ Unified Manager documentation', 'https://docs.netapp.com/us-en/active-iq-unified-manager/'),
    ('Operations-Troubleshooting', 'Data Infrastructure Insights what\'s new', 'https://docs.netapp.com/us-en/data-infrastructure-insights/concept_whats_new.html'),
    ('Operations-Troubleshooting', 'Workflow Automation documentation', 'https://docs.netapp.com/us-en/workflow-automation/'),
    ('Operations-Troubleshooting', 'ONTAP EMS reference', 'https://docs.netapp.com/us-en/ontap-ems/'),
    ('Cloud-BlueXP', 'NetApp Console what\'s new', 'https://docs.netapp.com/us-en/bluexp-setup-admin/whats-new.html'),
    ('Cloud-BlueXP', 'Amazon FSx for NetApp ONTAP what\'s new', 'https://docs.netapp.com/us-en/storage-management-fsx-ontap/whats-new.html'),
    ('Cloud-BlueXP', 'Azure NetApp Files what\'s new', 'https://docs.netapp.com/us-en/storage-management-azure-netapp-files/whats-new.html'),
    ('Cloud-BlueXP', 'On-premises ONTAP in the NetApp Console what\'s new', 'https://docs.netapp.com/us-en/cloud-manager-ontap-onprem/whats-new.html'),
    ('Cloud-BlueXP', 'Keystone documentation', 'https://docs.netapp.com/us-en/keystone-staas/'),
    ('Hypervisors', 'ONTAP tools for VMware vSphere 9.x documentation', 'https://docs.netapp.com/us-en/ontap-tools-vmware-vsphere/'),
    ('Hypervisors', 'VASA Provider and SRA 9.7 documentation', 'https://docs.netapp.com/us-en/vsc-vasa-provider-sra-97/'),
    ('Security-Advisories', 'NetApp security advisories', 'https://security.netapp.com/advisory/'),
    # the public documentation of the Active IQ (Digital Advisor) interface AutoTAM calls: limits, paging, tokens, errors, the REST-to-GraphQL move
    ('Active-IQ-API', 'Digital Advisor API: rate and query limits', 'https://docs.netapp.com/us-en/digital-advisor-automation/rate-query-limits.html'),
    ('Active-IQ-API', 'Digital Advisor API: pagination', 'https://docs.netapp.com/us-en/digital-advisor-automation/pagination.html'),
    ('Active-IQ-API', 'Digital Advisor API: queries and mutations', 'https://docs.netapp.com/us-en/digital-advisor-automation/queries-mutations.html'),
    ('Active-IQ-API', 'Digital Advisor API: authentication', 'https://docs.netapp.com/us-en/digital-advisor-automation/authentication.html'),
    ('Active-IQ-API', 'Digital Advisor API: choose a token type', 'https://docs.netapp.com/us-en/digital-advisor-automation/decide-token-type.html'),
    ('Active-IQ-API', 'Digital Advisor API: error handling', 'https://docs.netapp.com/us-en/digital-advisor-automation/error-handling.html'),
    ('Active-IQ-API', 'Digital Advisor API: sample queries', 'https://docs.netapp.com/us-en/digital-advisor-automation/sample-api-queries.html'),
    ('Active-IQ-API', 'Digital Advisor API: migration to GraphQL', 'https://docs.netapp.com/us-en/digital-advisor-automation/migrate-to-graphql.html'),
    ('Active-IQ-API', 'Digital Advisor API: about the migration', 'https://docs.netapp.com/us-en/digital-advisor-automation/learn-about-migration.html'),
    ('Active-IQ-API', 'Digital Advisor API documentation', 'https://docs.netapp.com/us-en/digital-advisor-automation/index.html'),
    ('Active-IQ-API', 'Active IQ Digital Advisor: what is new', 'https://docs.netapp.com/us-en/active-iq/reference_new_activeiq.html'),
    ('Active-IQ-API', 'Active IQ Digital Advisor: limitations', 'https://docs.netapp.com/us-en/active-iq/reference_limitations_activeiq.html'),
    ('Active-IQ-API', 'Active IQ Digital Advisor: key terms', 'https://docs.netapp.com/us-en/active-iq/concept_key_terms.html'),
    ('Active-IQ-API', 'Active IQ Digital Advisor: wellness overview', 'https://docs.netapp.com/us-en/active-iq/concept_overview_wellness.html'),
    ('Active-IQ-API', 'Active IQ Digital Advisor: API service overview', 'https://docs.netapp.com/us-en/active-iq/concept_overview_API_service.html'),
]

# Documentation sections watched through their sitemap (new and changed pages) beyond the sections that already hold a page AutoTAM reads. The sitemap of each section
# lists every page with its last-modified date, so one request tells which pages changed or appeared without reading them.
WATCH_SECTIONS = ['active-iq', 'digital-advisor-automation', 'ontap-restapi', 'ontap-automation', 'ontap-cli', 'ontap-ems', 'ontap-whatsnew', 'console-relnotes',
                  'console-setup-admin', 'console-software-updates', 'console-lifecycle-planning', 'data-services-replication', 'data-services-cloud-tiering',
                  'data-services-data-classification', 'cloud-volumes-ontap-relnotes', 'storagegrid', 'storagegrid-appliances', 'e-series-santricity', 'e-series-cli',
                  'ontap-systems-family', 'element-software', 'hci', 'ontap-select', 'keystone-staas', 'interoperability-matrix-tool', 'asa-r2', 'ontap-afx']
# A new page in one of these is queued for a look (the others are only counted in the report).
ATTENTION_SECTIONS = {'active-iq', 'digital-advisor-automation', 'ontap-restapi', 'ontap-whatsnew', 'console-relnotes', 'cloud-volumes-ontap-relnotes', 'asa-r2', 'ontap-afx'}
_SITEMAP_NOISE = re.compile(r'/(?:lang-dropdown|pdf-entries|sidebar|legal-notices)\.html$')

# The curated reference tables (data/reference_library.js): how each is kept, what backs it, and which official pages it is compiled from.
# mode: 'scanner' = rebuilt by a scanner, 'partial' = scanner for the facts a page states, by hand for the rest, 'manual' = by hand.
TABLES = [
    ('SOFTWARE_VERSION_DATABASES', 'Release lists (ONTAP, StorageGRID, SANtricity)', 'scanner', 'version_catalog.json', r'release-support-reference|storagegrid/release-notes|santricity'),
    ('REFERENCE_LIBRARY_EOA_PLATFORMS', 'End-of-availability platforms', 'scanner', 'eoa_database.json', r'ontap-systems/eoa|eoa-hardware'),
    ('REFERENCE_LIBRARY_EOA_DATES', 'End-of-availability dates', 'scanner', 'eoa_database.json', r'ontap-systems/eoa|eoa-hardware'),
    ('REFERENCE_LIBRARY_EOA_SWITCHES', 'End-of-availability switches', 'scanner', 'eoa_database.json', r'ontap-systems/eoa|eoa-hardware|switches'),
    ('REFERENCE_LIBRARY_CURRENT_PLATFORMS', 'Current platforms', 'scanner', 'derived_reference.json', r'ontap-systems/whats-new'),
    ('REFERENCE_LIBRARY_FIRMWARE_BASELINES', 'Firmware baselines', 'scanner', 'firmware_baselines.json', r'OHW|firmware|switches'),
    ('REFERENCE_LIBRARY_ONTAP_HIGHLIGHTS', 'ONTAP release highlights', 'scanner', 'ontap_release_notes.json', r'ontap-whatsnew|release-notes'),
    ('REFERENCE_LIBRARY_PRELEASE_MINIMUMS', 'Minimum releases per platform', 'scanner', 'derived_reference.json', r'ontap-whatsnew|ontap-systems/whats-new'),
    ('REFERENCE_LIBRARY_MC_REQUIREMENTS', 'MetroCluster requirements', 'partial', 'derived_reference.json', r'ontap-metrocluster'),
    ('REFERENCE_LIBRARY_UPGRADE_CAVEATS', 'Upgrade caveats', 'partial', 'derived_reference.json', r'ontap-whatsnew|upgrade|release-notes'),
    ('IMT_INTEROP_MATRIX', 'Interoperability matrix (versions by scanner, ranges by hand)', 'partial', 'imt_interop.json', r'ontap-sanhost|ontap-tools|snapcenter|trident|veeam|vmware|proxmox'),
    ('REFERENCE_LIBRARY_ADVISORIES', 'Advisories worth knowing', 'partial', 'advisory_resolutions.json', r'security\.netapp\.com'),
    ('REFERENCE_LIBRARY_INTEGRATION_NOTES', 'Integration notes', 'partial', 'imt_interop.json', r'trident|snapcenter|ontap-tools|ontap-sanhost'),
    ('REFERENCE_LIBRARY_INTEGRATIONS', 'Integrations', 'manual', None, r'trident|snapcenter|ontap-tools|ontap-sanhost|veeam|vmware|proxmox|openstack|nutanix'),
    ('REFERENCE_LIBRARY_BEST_PRACTICES', 'Best practices', 'manual', None, r'ontap-technical-reports|TR-4569|ransomware|multi-admin|security-hardening'),
    ('REFERENCE_LIBRARY_PLATFORM_REPLACEMENTS', 'Platform replacements', 'manual', None, r'ontap-systems'),
    ('REFERENCE_LIBRARY_ASA_R2', 'ASA r2', 'manual', None, r'asa-r2|ontap-systems'),
    ('REFERENCE_LIBRARY_AFX_NOTES', 'AFX', 'manual', None, r'afx|ontap-systems'),
    ('REFERENCE_LIBRARY_KEYSTONE', 'Keystone', 'manual', None, r'keystone'),
    ('REFERENCE_LIBRARY_NAMING_CONVENTIONS', 'Naming conventions', 'manual', None, r'ontap-systems|naming'),
    ('REFERENCE_LIBRARY_ONTAP_PERSONALITIES', 'ONTAP personalities', 'manual', None, r'ontap-systems|personalit'),
]


# ── fetch ───────────────────────────────────────────────────────────────────────────────────
def default_ctx():
    """The ssl context for a caller that passes none: the system roots plus the public roots shipped in reference/cacert.pem (a fresh Windows installation does not hold
    every root certificate until it meets one, which made the advisory pages unreadable there)."""
    import ssl
    ctx = ssl.create_default_context()
    try:
        # the file is read here and handed over as text: OpenSSL opening it by path blocked for good on a project folder kept on a cloud drive (the library sweep and every fetch hung)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'reference', 'cacert.pem'), 'r', encoding='ascii', errors='replace') as fh:
            ctx.load_verify_locations(cadata=fh.read())
    except Exception:
        pass
    return ctx


def http_get(url, timeout=TIMEOUT, ctx=None, max_bytes=MAX_BYTES):
    """(text, error). Never raises; refuses sign-in hosts and anything but https. ctx: the ssl context to use (the server passes its own, which trusts a corporate proxy)."""
    p = urllib.parse.urlsplit(url)
    if p.scheme != 'https' or p.netloc.lower() in NEVER_HOSTS:
        return None, 'not requested (sign-in or non-https host)'
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,application/atom+xml,application/json;q=0.9,*/*;q=0.5', 'Accept-Encoding': 'gzip'})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx or default_ctx()) as r:
            raw, deadline = b'', time.time() + TOTAL_SECONDS   # the timeout counts per read: a server that sends a byte now and then kept a fetch open for good
            while len(raw) <= max_bytes:
                if time.time() > deadline:
                    return None, f'Timeout: the page was not complete after {TOTAL_SECONDS} s'
                chunk = r.read(min(65536, max_bytes + 1 - len(raw)))
                if not chunk:
                    break
                raw += chunk
            if r.headers.get('Content-Encoding') == 'gzip':
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(max_bytes + 1)
            if len(raw) > max_bytes:
                return None, 'page larger than %.1f MB' % (max_bytes / 1e6)
            enc = (r.headers.get_content_charset() or 'utf-8')
            return raw.decode(enc, errors='replace'), None
    except urllib.error.HTTPError as e:
        return None, f'HTTP {e.code}'
    except Exception as e:   # offline, DNS, TLS, timeout: all the same to the caller
        if 'CERTIFICATE_VERIFY_FAILED' in str(e):
            return None, 'TLS certificate not trusted on this machine (' + (str(getattr(e, 'reason', '') or e).split(':')[-1].strip()[:70]) + '); run python tools/tls_diag.py'
        return None, f'{type(e).__name__}: {str(e)[:80]}'


# ── page -> text ───────────────────────────────────────────────────────────────────────────────
class _Extract(HTMLParser):
    SKIP = {'script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header', 'aside', 'form', 'button', 'iframe'}
    BLOCK = {'p', 'div', 'section', 'article', 'main', 'tr', 'table', 'ul', 'ol', 'br', 'pre', 'blockquote', 'dl', 'dt', 'dd'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.title, self._in_title, self.main_depth, self.found_main = [], 0, '', False, 0, False
        self.all = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == 'title':
            self._in_title = True
        if tag in ('main', 'article') and not self.found_main:
            self.found_main = True
        if tag in self.BLOCK or tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li'):
            self._both('\n')
            if tag == 'li':
                self._both('- ')
            if tag[0] == 'h' and len(tag) == 2:
                self._both('#' * int(tag[1]) + ' ')

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == 'title':
            self._in_title = False
        if tag in self.BLOCK or tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'td', 'th'):
            self._both('\n' if tag not in ('td', 'th') else ' | ')

    def _both(self, s):
        if not self.skip:
            self.all.append(s)
            if self.found_main:
                self.out.append(s)

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self.skip:
            return
        self.all.append(data)
        if self.found_main:
            self.out.append(data)


def _clean(text):
    lines = [re.sub(r'[ \t ]+', ' ', l).strip() for l in text.split('\n')]
    out, blank = [], 0
    for l in lines:
        if not l or l in ('-', '|'):
            blank += 1
            if blank == 1 and out:
                out.append('')
            continue
        blank = 0
        out.append(l)
    return '\n'.join(out).strip()


def html_to_text(page):
    """(title, text) of a page: the main/article block when the page has one, otherwise the whole body; feeds (Atom) become one line per entry."""
    if not page:
        return '', ''
    if page.lstrip().startswith('<?xml') or '<feed' in page[:400]:
        entries = re.findall(r'<entry>.*?</entry>', page, flags=re.S)
        lines = []
        for e in entries[:60]:
            t = _html.unescape(re.sub(r'<[^>]+>', '', (re.search(r'<title[^>]*>(.*?)</title>', e, flags=re.S) or [0, ''])[1])).strip()
            u = (re.search(r'<updated>(.*?)</updated>', e) or [0, ''])[1][:10]
            lines.append(f'- {t} ({u})')
        return 'feed', '\n'.join(lines)
    p = _Extract()
    try:
        p.feed(page)
    except Exception:
        pass
    main = _clean(''.join(p.out))
    text = main if len(main) > 400 else _clean(''.join(p.all))
    return _clean(p.title), text


# ── facts a page states ─────────────────────────────────────────────────────────────────────────
_VERSION_RX = {
    'ONTAP': r'\b(9\.\d{1,2}\.\d{1,2}(?:P\d{1,3})?)\b',
    'StorageGRID': r'StorageGRID\s+(1[1-9]\.\d{1,2}(?:\.\d{1,2})?)',
    'Trident': r'\b(2\d\.(?:0[1-9]|1[0-2])(?:\.\d)?)\b',
    'SnapCenter': r'SnapCenter\s+(?:Software\s+)?(\d\.\d{1,2}(?:\.\d{1,2})?)',
    'SANtricity': r'SANtricity\s+(?:OS\s+)?(1[0-2]\.\d{1,2}(?:\.\d{1,2})?)',
    'ONTAP tools': r'ONTAP tools(?: for VMware vSphere)?\s+(\d{1,2}\.\d{1,2}(?:\.\d)?)',
    'Host Utilities': r'Host Utilities\s+(\d\.\d{1,2}(?:\.\d)?)',
}
_ID_RX = {
    'cve': r'\bCVE-\d{4}-\d{4,7}\b',
    'advisory': r'\bntap-\d{8}-\d{4}\b',
    'kb': r'\b(?:CONTAP|CFBMC|CFDIAGS|CFHWD|CFFSI|CFOHW|CFNET|CFSP|CFIOM|CFNSM)-\d{2,7}\b',
    'tr': r'\bTR-\d{4}(?:-\d+)?\b',
}


def _vt(v):
    return tuple(int(x) for x in re.findall(r'\d+', str(v))[:4]) + ((0,) if 'P' not in str(v) else (int(re.search(r'P(\d+)', str(v)).group(1)),))


def extract_facts(text):
    """{'versions': {product: [..]}, 'ids': {kind: [..]}} found in the page text (sorted, capped)."""
    versions, ids = {}, {}
    for prod, rx in _VERSION_RX.items():
        found = sorted(set(re.findall(rx, text)), key=_vt)
        if found:
            versions[prod] = found[-40:]
    for kind, rx in _ID_RX.items():
        found = sorted(set(re.findall(rx, text)))
        if found:
            ids[kind] = found[:300]
    return {'versions': versions, 'ids': ids}


# ── what AutoTAM already holds ────────────────────────────────────────────────────────────────────
def _jload(path):
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def aria_holdings(base_dir):
    """The ids and release numbers AutoTAM's own data already carries."""
    data = os.path.join(base_dir, 'data')
    ids, versions = set(), {}
    text_blobs = []
    for fname in ('kb_reviewed.json', 'security_bulletins.json', 'advisory_index.json', 'advisory_resolutions.json', 'knowledge_base.json', 'firmware_baselines.json', 'imt_interop.json', 'derived_reference.json', 'ontap_release_notes.json', 'eoa_database.json'):
        try:
            with open(os.path.join(data, fname), 'r', encoding='utf-8', errors='replace') as fh:
                text_blobs.append(fh.read())
        except OSError:
            pass
    try:
        with open(os.path.join(base_dir, 'resolution_rules.json'), 'r', encoding='utf-8', errors='replace') as fh:
            text_blobs.append(fh.read())
    except OSError:
        pass
    blob = '\n'.join(text_blobs)
    for rx in _ID_RX.values():
        ids.update(re.findall(rx, blob))
    vc = _jload(os.path.join(data, 'version_catalog.json'))
    for prod, key in (('ONTAP', 'ontap'), ('StorageGRID', 'storagegrid'), ('SANtricity', 'santricity')):
        versions[prod] = set(str(v) for v in (vc.get(key) or []))
    return {'ids': ids, 'versions': versions, 'blob': blob}


def _version_known(prod, v, hold):
    if v in hold['blob']:
        return True
    known = hold['versions'].get(prod)
    if known:
        return any(k == v or k.startswith('.'.join(v.split('.')[:2])) for k in known)
    return False


# ── sources ───────────────────────────────────────────────────────────────────────────────────
def _slug(url):
    p = urllib.parse.urlsplit(url)
    s = re.sub(r'[^A-Za-z0-9]+', '-', (p.netloc + p.path)).strip('-')[:90]
    return f'{s}-{hashlib.sha1(url.encode()).hexdigest()[:6]}'


def library_sources(library_root):
    """(category, title, url) of every library document that names a public source page."""
    out = []
    if not library_root or not os.path.isdir(library_root):
        return out
    for dp, _dn, fs in os.walk(library_root):
        for f in fs:
            if not f.lower().endswith('.md'):
                continue
            try:
                with open(os.path.join(dp, f), 'r', encoding='utf-8', errors='replace') as fh:
                    head = fh.read(1500)
            except OSError:
                continue
            m = re.search(r'^Source:\s*(https?://\S+)', head, flags=re.M)
            if not m:
                continue
            t = (re.search(r'^#\s+(.+)$', head, flags=re.M) or [0, os.path.splitext(f)[0]])[1].strip()
            rel = os.path.relpath(dp, library_root).replace('\\', '/')
            out.append((rel.split('/')[0] if rel != '.' else 'General', t, m.group(1).strip().rstrip(').,')))
    return out


def playbook_sources(base_dir):
    """{url: [playbook ids]} for every approved playbook (tools/playbooks.json and data/playbooks_local.json) and the NetApp pages it lists as sources. Sign-in hosts are left out."""
    out = {}
    try:
        import playbooks as _pb
        ld = _pb.load(os.path.join(base_dir, 'data'), os.path.join(base_dir, 'tools', 'playbooks.json'))
    except Exception:
        return out
    for e in ld['playbooks']:
        for u in e.get('sources') or []:
            h = urllib.parse.urlsplit(str(u)).netloc.lower()
            if str(u).startswith('https://') and h in ALLOWED_HOSTS and h not in NEVER_HOSTS:
                out.setdefault(str(u), [])
                if e['id'] not in out[str(u)]:
                    out[str(u)].append(e['id'])
    try:
        import playbook_verify as _pv
        for url, ids in _pv.command_pages(os.path.join(base_dir, 'data')).items():
            lst = out.setdefault(url, [])
            lst.extend(i for i in ids if i not in lst)
    except Exception:
        pass
    return out


def load_sources(base_dir, library_root=None):
    """Key pages first, then the library's own sources (or the shipped list when there is no library folder); one entry per URL, allowed hosts only."""
    seen, out = set(), []

    def add(cat, title, url, key):
        h = urllib.parse.urlsplit(url).netloc.lower()
        if url in seen or h in NEVER_HOSTS or h not in ALLOWED_HOSTS:
            return
        if h == 'kb.netapp.com' and not key:   # individual KB articles are not read; only the index is
            return
        seen.add(url)
        out.append({'url': url, 'category': cat, 'title': title, 'key': key})

    for cat, title, url in KEY_PAGES:
        add(cat, title, url, True)
    lib = library_sources(library_root)
    if not lib:
        shipped = _jload(os.path.join(base_dir, 'tools', SOURCES_NAME)).get('sources') or []
        lib = [(s.get('category', 'General'), s.get('title', ''), s.get('url', '')) for s in shipped]
    for cat, title, url in lib:
        if url:
            add(cat, title, url, False)
    # the pages the remediation playbooks were written from: a change to one is a reason to re-read the procedure
    for url, ids in sorted(playbook_sources(base_dir).items()):
        add('Playbooks', 'Playbook source (' + ', '.join(ids[:3]) + (', ...' if len(ids) > 3 else '') + ')', url, False)
    return out


def write_shipped_sources(base_dir, library_root):
    """Save the library's source list (urls only) so a machine without the library folder can still sweep."""
    items = [{'category': c, 'title': t, 'url': u} for c, t, u in library_sources(library_root)
             if urllib.parse.urlsplit(u).netloc.lower() in ALLOWED_HOSTS and urllib.parse.urlsplit(u).netloc.lower() != 'kb.netapp.com']
    items.sort(key=lambda x: (x['category'], x['url']))
    p = os.path.join(base_dir, 'tools', SOURCES_NAME)
    with open(p, 'w', encoding='utf-8') as fh:
        json.dump({'note': 'Public pages the NetApp Reference Library is built from (addresses only), used by the reference updater when the library folder is not on this machine.', 'sources': items}, fh, indent=1, ensure_ascii=False)
    return len(items)


# ── compare ───────────────────────────────────────────────────────────────────────────────────
_NOISE = re.compile(r'^(?:last (?:updated|modified)|published|updated|fetched)\b|^\d{1,2}/\d{1,2}/\d{2,4}$|^\d{4}-\d{2}-\d{2}', re.I)


def _real_lines(text):
    return [l for l in text.split('\n') if l.strip() and not _NOISE.match(l.strip())]


_MONTHS = r'\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b'
_CMD_HINT = re.compile(r'(?:^|\s)(?:-{1,2}[a-z][\w-]+|[a-z-]+::>|(?:storage|volume|network|cluster|vserver|system|security|snapmirror|metrocluster|lun|aggregate)\s+[a-z-]+(?:\s+[a-z-]+)?\s+-)', re.I)
_WARN_HINT = re.compile(r'\b(?:caution|warning|do not|must not|must be|required|prerequisite|deprecated|no longer|removed|not supported|unsupported)\b', re.I)


def _norm_line(l):
    l = re.sub(_MONTHS, '', l.lower())
    return re.sub(r'[^a-z#]+', ' ', re.sub(r'\d+', '#', l)).strip()


def classify_change(added, removed):
    """What a page change touches: 'trivial' (the same lines with other dates or numbers, or only dates), 'command' (CLI options or syntax), 'warning' (a caution,
    prerequisite or removal), else 'text'. A trivial change needs no person; the rest are ranked so the review starts with the ones that can change a step."""
    a = sorted(x for x in (_norm_line(l) for l in added) if x)
    r = sorted(x for x in (_norm_line(l) for l in removed) if x)
    if a == r or (not a and not r):
        return 'trivial'
    if all(re.fullmatch(r'(?:#\s*)*(?:last (?:updated|modified)|updated|published|released)?\s*(?:#\s*)*', x) for x in a + r):
        return 'trivial'
    # a list of article titles (the KB index: "ID: title, date") changes whenever an article is added or dated; the ids that matter are queued on their own as new-id items
    if all(re.match(r'^[-\s]*[A-Z]{2,8}-\d{1,7}:', x) for x in added + removed if x.strip()):
        return 'index'
    body = ' \n'.join(added + removed)
    if _CMD_HINT.search(body):
        return 'command'
    if _WARN_HINT.search(body):
        return 'warning'
    return 'text'


def compare(prev_text, new_text, prev_facts, new_facts):
    """Events between two reads of one page."""
    ev = []
    for prod, now in (new_facts.get('versions') or {}).items():
        was = (prev_facts.get('versions') or {}).get(prod) or []
        if was and _vt(now[-1]) > _vt(was[-1]):
            ev.append({'kind': 'new-version', 'product': prod, 'was': was[-1], 'now': now[-1]})
    for kind, now in (new_facts.get('ids') or {}).items():
        was = set((prev_facts.get('ids') or {}).get(kind) or [])
        fresh = [i for i in now if i not in was]
        if fresh and was:
            ev.append({'kind': 'new-id', 'idKind': kind, 'ids': fresh[:25]})
    a, b = _real_lines(prev_text or ''), _real_lines(new_text or '')
    if a != b:
        d = list(difflib.unified_diff(a, b, lineterm='', n=0))
        add = [l[1:].strip() for l in d if l.startswith('+') and not l.startswith('+++')]
        rem = [l[1:].strip() for l in d if l.startswith('-') and not l.startswith('---')]
        if len(add) + len(rem) >= 2:
            ev.append({'kind': 'changed', 'added': [x[:170] for x in add[:6]], 'removed': [x[:170] for x in rem[:3]], 'addedCount': len(add), 'removedCount': len(rem), 'cls': classify_change(add, rem)})
    return ev


# ── review queue ─────────────────────────────────────────────────────────────────────────────
def _sitemap_urls(text):
    """{url: last-modified date} from one section sitemap (pages without a date get an empty string)."""
    out = {}
    for blk in (text or '').split('<url>')[1:]:
        m = re.search(r'<loc>([^<]+)</loc>', blk)
        if m:
            d = re.search(r'<lastmod>([^<]+)</lastmod>', blk)
            out[m.group(1).strip()] = (d.group(1).strip()[:10] if d else '')
    return out


def sitemap_feed(base_dir, pages, fetch, queue, today, log=print, sleep=time.sleep, hours=12):
    """One request per documentation section tells which pages appeared and which changed: every section sitemap lists each page with its last-modified date.
    Compared with the copy from the last feed. Returns (summary, due) where `due` is the set of pages AutoTAM reads whose date is later than its last read (the sweep reads them
    first). New pages in the ATTENTION_SECTIONS, and new sections, go to the review queue with every page address. Never raises; an offline run changes nothing."""
    data_dir = os.path.join(base_dir, 'data')
    path = os.path.join(data_dir, SITEMAP_NAME)
    st = _jload(path) or {}
    last = _iso_ts(st.get('checkedAt') or '')
    if last and time.time() - last < hours * 3600:
        return st.get('summary') or {}, set(st.get('due') or [])

    def get(url):
        try:
            return fetch(url, max_bytes=SITEMAP_MAX_BYTES)
        except TypeError:
            return fetch(url)
    idx, err = get('https://docs.netapp.com/sitemap.xml')
    if err or not idx:
        return {'error': err or 'empty'}, set()
    all_slugs = sorted(set(re.findall(r'https://docs\.netapp\.com/us-en/([a-z0-9][a-z0-9_-]*)/sitemap\.xml', idx)))
    tracked = {m.group(1) for u in pages for m in [re.match(r'https://docs\.netapp\.com/us-en/([^/]+)/', u)] if m}
    wanted = sorted((tracked | set(WATCH_SECTIONS)) & set(all_slugs))
    prev_sections = st.get('sections') or {}
    prev_slugs = set(st.get('slugs') or [])
    new_sections = [x for x in all_slugs if prev_slugs and x not in prev_slugs and not re.search(r'-\d{2,4}[a-z]?$', x)]
    sections, due, errors, new_pages, changed_pages, total = {}, set(), [], {}, {}, 0
    for n, slug in enumerate(wanted):
        if n:
            sleep(RATE_SECONDS)
        text, e = get(f'https://docs.netapp.com/us-en/{slug}/sitemap.xml')
        if e or not text:
            errors.append(f'{slug}: {e or "empty"}')
            if slug in prev_sections:
                sections[slug] = prev_sections[slug]
            continue
        cur = _sitemap_urls(text)
        pre = {('https://docs.netapp.com/us-en/' + slug + '/' + k): v for k, v in (prev_sections.get(slug) or {}).items()}
        sections[slug] = {k.split('/us-en/' + slug + '/', 1)[-1]: v for k, v in cur.items()}
        total += len(cur)
        for u, d in cur.items():
            rec = pages.get(u)
            if rec and d and d > str(rec.get('fetchedAt') or '')[:10]:
                due.add(u)
        if slug in prev_sections:
            fresh = sorted(u for u in cur if u not in pre and not _SITEMAP_NOISE.search(u))
            chg = sorted(u for u in cur if u in pre and cur[u] and cur[u] > pre[u] and not _SITEMAP_NOISE.search(u))
            if fresh:
                new_pages[slug] = fresh
            if chg:
                changed_pages[slug] = len(chg)
    for slug, urls in new_pages.items():
        if slug in ATTENTION_SECTIONS:
            iid = _item_id('newpages', slug, ','.join(urls)[:4000])
            queue.setdefault(iid, {'id': iid, 'kind': 'new-docs-pages', 'category': 'Sources', 'title': f'{len(urls)} new page{"s" if len(urls) != 1 else ""} in the {slug} documentation',
                                   'detail': 'New in the section sitemap since the last feed. Read each page for what it adds (a limit, a field, a release, a procedure) and add the useful ones to AutoTAM\'s sources: ' + ' | '.join(urls),
                                   'status': 'open', 'firstSeen': today})
    if new_sections:
        iid = _item_id('newsections', ','.join(new_sections))
        queue.setdefault(iid, {'id': iid, 'kind': 'new-docs-section', 'category': 'Sources', 'title': f'{len(new_sections)} new documentation section{"s" if len(new_sections) != 1 else ""}: ' + ', '.join(new_sections),
                               'detail': 'New in the docs.netapp.com sitemap index. Decide whether the product matters to AutoTAM and add its key pages to the updater: ' + ' | '.join('https://docs.netapp.com/us-en/' + x + '/' for x in new_sections),
                               'status': 'open', 'firstSeen': today})
    summary = {'checkedAt': datetime.now(timezone.utc).isoformat(), 'sections': len(sections), 'pages': total, 'baseline': not prev_sections, 'newSections': new_sections,
               'newPages': {k: len(v) for k, v in new_pages.items()}, 'changedPages': changed_pages, 'readFirst': len(due), 'errors': errors[:10]}
    save_json(path, {'checkedAt': summary['checkedAt'], 'slugs': all_slugs, 'sections': sections, 'summary': summary, 'due': sorted(due)})
    log(f'  [LIBRARY] Sitemap feed: {len(sections)} section(s), {total} page(s), {sum(len(v) for v in new_pages.values())} new, {len(due)} of our pages changed since read')
    return summary, due


def _item_id(*parts):
    return hashlib.sha1('|'.join(str(p) for p in parts).encode()).hexdigest()[:12]


def make_fetch(ctx_getter):
    """A fetch function that uses the caller's ssl context."""
    return lambda url, **kw: http_get(url, ctx=ctx_getter() if ctx_getter else None, **kw)


def kb_stub(kb_id, page_title, page_url, today):
    """A rules-file stub for a known-issue article id. Nothing is invented: the summary is left for the reader to fill from the article."""
    comp = {'CFBMC': 'BMC', 'CFSP': 'SP', 'CFDIAGS': 'CARD', 'CFNSM': 'SHELF', 'CFIOM': 'SHELF', 'CFHWD': 'DISK'}.get(kb_id.split('-')[0], '')
    return {'id': kb_id, 'component': comp or '(set from the article)', 'families': [], 'versions': [], 'summary': '(read the article: what the issue is)',
            'url': f'https://kb.netapp.com/on-prem/ontap/OHW/' + ('OHW-Issues/' if kb_id.startswith('CONTAP-') else 'OHW-Kbs/') + kb_id,   # CONTAP articles live under OHW-Issues (OHW-Kbs answers 404), read 2026-12-17
             'source': f'Named on {page_title}' + (f' ({page_url})' if page_url else '') + f'; recorded by the AutoTAM reference updater on {today}; article body not read'}


RESOLVED_NAME = 'library_resolved.json'   # what the maintainer's machine has resolved; ships in the reference pack so a new installation starts with the same queue state


def _sig(it):
    """A release is a fact, so the same release named by another page is the same item (kind|title); every other kind is matched by id only."""
    return 'new-version|' + str(it.get('title') or '') if it.get('kind') == 'new-version' else ''


def apply_resolved(data_dir, items):
    """Mark every open item the shipped ledger lists as resolved (acknowledged). Returns the number changed."""
    led = _jload(os.path.join(data_dir, RESOLVED_NAME))
    ids, sigs, upto = led.get('ids') or {}, set(led.get('signatures') or []), str(led.get('emptyAsOf') or '')
    n = 0
    for iid, it in items.items():
        if it.get('status') == 'open' and (iid in ids or (_sig(it) and _sig(it) in sigs) or (upto and str(it.get('firstSeen') or '9999')[:10] <= upto)):
            it['status'] = 'acknowledged'
            it['ackedAt'] = it.get('ackedAt') or datetime.now(timezone.utc).isoformat()
            it['note'] = it.get('note') or 'resolved on the maintainer machine (shipped with the reference data)'
            n += 1
    return n


def export_resolved(data_dir):
    """Write the ledger of resolved items: the ones already in it plus every acknowledged or closed item in this machine's queue (ids and kinds only)."""
    path = os.path.join(data_dir, RESOLVED_NAME)
    led = _jload(path)
    ids, sigs = dict(led.get('ids') or {}), set(led.get('signatures') or [])
    for iid, it in load_queue(data_dir).items():
        if it.get('status') in ('acknowledged', 'closed'):
            ids[iid] = it.get('kind', '')   # no titles: a gap title can carry a customer's own names
            if _sig(it):
                sigs.add(_sig(it))
    q = load_queue(data_dir)
    upto = str(led.get('emptyAsOf') or '')
    if q and not any(i.get('status') == 'open' for i in q.values()):   # the maintainer worked the queue to empty today: items resolved earlier were pruned and are not in the file
        upto = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    out = {'_comment': 'Queue items resolved on the maintainer machine; applied to a new installation queue when it is built or read. emptyAsOf: every item first seen on or before that date was worked.', 'ids': ids, 'signatures': sorted(sigs), 'emptyAsOf': upto}
    if out != led and (ids or sigs):
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, path)
    return len(ids)


def load_queue(data_dir):
    items = _jload(os.path.join(data_dir, QUEUE_NAME)).get('items') or {}
    apply_resolved(data_dir, items)
    return items


def save_queue(data_dir, items):
    apply_resolved(data_dir, items)
    tmp = os.path.join(data_dir, QUEUE_NAME + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'items': items}, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(data_dir, QUEUE_NAME))


def ack(data_dir, ids, note=''):
    q = load_queue(data_dir)
    n = 0
    for i in ids:
        if i in q and q[i].get('status') != 'acknowledged':
            q[i]['status'] = 'acknowledged'
            q[i]['ackedAt'] = datetime.now(timezone.utc).isoformat()
            q[i]['note'] = note
            n += 1
    save_queue(data_dir, q)
    return n


# ── tables ───────────────────────────────────────────────────────────────────────────────────
def tables_status(base_dir, pages):
    """Status of each curated reference table. A scanner-kept table is current when its backing file is fresh; a hand-kept one lists the official
    pages that changed after the table file was last written (so 'static (manual)' says what to look at)."""
    data = os.path.join(base_dir, 'data')
    ref = os.path.join(data, 'reference_library.js')
    ref_mtime = os.path.getmtime(ref) if os.path.isfile(ref) else 0
    out = []
    now = time.time()
    for key, label, mode, backing, rx in TABLES:
        rxc = re.compile(rx, re.I)
        changed = [{'title': p.get('title', ''), 'url': u, 'changedAt': p['changedAt']} for u, p in pages.items()
                   if p.get('changedAt') and rxc.search(u) and _iso_ts(p['changedAt']) > ref_mtime]
        updated, age_h = '', None
        if backing and os.path.isfile(os.path.join(data, backing)):
            mt = os.path.getmtime(os.path.join(data, backing))
            updated, age_h = datetime.fromtimestamp(mt, timezone.utc).strftime('%Y-%m-%d'), round((now - mt) / 3600, 1)
        elif ref_mtime:
            updated, age_h = datetime.fromtimestamp(ref_mtime, timezone.utc).strftime('%Y-%m-%d'), round((now - ref_mtime) / 3600, 1)
        if mode == 'scanner':
            status = 'kept up to date' if age_h is not None and age_h < 24 * 10 else 'stale'
        elif mode == 'partial':
            status = 'review' if changed else 'kept up to date (ranges by hand)'
        else:
            status = 'review' if changed else 'no source change seen'
        out.append({'key': key, 'label': label, 'mode': mode, 'updated': updated, 'status': status, 'changedSources': changed[:6], 'changedCount': len(changed)})
    return out


def _iso_ts(s):
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
    except (ValueError, AttributeError):
        return 0


# ── library changelog cross-check ───────────────────────────────────────────────────────────
def crosscheck_library(base_dir, library_root, lm):
    """Read the library's unseen CHANGELOG entries for ids and release numbers and look each up in AutoTAM's data."""
    if not library_root or lm is None:
        return {'entries': [], 'items': []}
    data_dir = os.path.join(base_dir, 'data')
    todo = lm.unharvested(library_root, data_dir)
    if todo is None:
        todo = lm.changelog_headings(library_root)[:3]
    hold = aria_holdings(base_dir)
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    entries, items = [], []
    for h in todo[:12]:
        text = lm.changelog_entry(library_root, h)
        facts = extract_facts(text)
        gaps = []
        for kind, ids in facts['ids'].items():
            if kind == 'tr':   # a Technical Report number is a document reference, not data AutoTAM keeps
                continue
            for i in ids:
                if i not in hold['ids']:
                    gaps.append({'kind': kind, 'id': i})
        for prod, vs in facts['versions'].items():
            if vs and not _version_known(prod, vs[-1], hold) and prod in ('ONTAP', 'StorageGRID', 'SANtricity'):
                gaps.append({'kind': 'version', 'id': f'{prod} {vs[-1]}'})
        quiet = bool(re.search(r'no material changes', text, re.I))
        entries.append({'heading': h, 'quiet': quiet, 'gaps': len(gaps)})
        if gaps:
            items.append({'id': _item_id('library', h, len(gaps)), 'kind': 'library-entry', 'title': f'Library entry {h}', 'detail': f'{len(gaps)} id or release number named that AutoTAM does not hold: ' + ', '.join(g['id'] for g in gaps[:12]),
                          'url': '', 'category': 'Library', 'stubs': [kb_stub(g['id'], f'library entry {h}', '', today) for g in gaps if g['kind'] == 'kb'][:8]})
    return {'entries': entries, 'items': items, 'todo': todo}


# ── the run ──────────────────────────────────────────────────────────────────────────────────
def load_state(data_dir):
    s = _jload(os.path.join(data_dir, STATE_NAME))
    s.setdefault('pages', {})
    return s


def save_json(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


_KB_AUTO_PREFIX = ('CFBMC', 'CFSP', 'CFDIAGS', 'CFNSM', 'CFIOM', 'CFHWD')   # the stub URL pattern is known to be right for these


def _auto_kb(data_dir, item, fetch, sleep, today, log=print):
    """Read each named article once. A body that is not public (no page, or a page with no text) is recorded in kb_reviewed.json as a title only and the item
    is closed by the updater; an article that can be read stays open for a person (it may hold a rule)."""
    stubs = [s for s in (item.get('stubs') or []) if s['id'].split('-')[0] in _KB_AUTO_PREFIX]
    if not stubs or len(stubs) != len(item.get('stubs') or []):
        return False
    for n, s in enumerate(stubs):
        if n:
            sleep(RATE_SECONDS)
        page, err = fetch(s['url'])
        if page and not err and len(html_to_text(page)[1]) >= 400:
            return False
    path = os.path.join(data_dir, 'kb_reviewed.json')
    kb = _jload(path)
    rows = kb.setdefault('reviewed', [])
    have = {r.get('id') for r in rows}
    for s in stubs:
        if s['id'] not in have:
            rows.append({'id': s['id'], 'says': 'Named on the public KB index; the article body is not public. No symptom text, cause or steps to read.', 'aria': 'Recorded; no rule written (closed by the reference updater).', 'url': s['url']})
    kb['reviewedAt'] = today
    save_json(path, kb)
    item['status'] = 'acknowledged'
    item['auto'] = True
    item['note'] = 'auto: article body not public (' + ', '.join(s['id'] for s in stubs) + '); titles recorded in kb_reviewed.json'
    item['ackedAt'] = datetime.now(timezone.utc).isoformat()
    log('  [LIBRARY] ' + item['note'])
    return True


def _auto_close_trivial(item, ev, today):
    item['status'] = 'acknowledged'
    item['auto'] = True
    item['note'] = 'auto: only article titles in an index changed; new ids are queued on their own' if ev.get('cls') == 'index' else 'auto: only dates or numbers changed on the page; no step affected'
    item['ackedAt'] = datetime.now(timezone.utc).isoformat()


def run_update(base_dir, cfg=None, fetch=http_get, budget=30, log=print, sleep=time.sleep, library_manager=None):
    """One sweep. Returns the report (also written to data/library_update_report.json)."""
    cfg = cfg or {}
    data_dir = os.path.join(base_dir, 'data')
    os.makedirs(os.path.join(data_dir, CACHE_DIR), exist_ok=True)
    started = datetime.now(timezone.utc)
    today = started.strftime('%Y-%m-%d')
    lm = library_manager
    lib_root = ''
    if lm is not None:
        try:
            lib_root = lm.find_library(cfg).get('path') or ''
        except Exception:
            lib_root = ''
    sources = load_sources(base_dir, lib_root)
    state = load_state(data_dir)
    pages = state['pages']
    queue = load_queue(data_dir)
    feed, due = {}, set()
    if cfg.get('librarySitemapFeed', True):
        try:
            feed, due = sitemap_feed(base_dir, pages, fetch, queue, today, log=log, sleep=sleep)
        except Exception as e:
            feed = {'error': f'{type(e).__name__}: {str(e)[:80]}'}
    keyp = [s for s in sources if s['key']]
    rest = sorted((s for s in sources if not s['key']), key=lambda s: (s['url'] not in due, pages.get(s['url'], {}).get('fetchedAt') or ''))
    batch = keyp + rest[:max(0, budget)]
    hold = aria_holdings(base_dir)
    queue_at_start = json.loads(json.dumps(queue))   # a sweep takes minutes; what others change meanwhile (an acknowledged item, a procedure gap that closed) must survive the save
    pbmap = playbook_sources(base_dir)
    events, checked, failed, changed_n, baselined = [], 0, [], 0, 0
    for n, src in enumerate(batch):
        url = src['url']
        if n:
            sleep(RATE_SECONDS)
        page, err = fetch(url)
        rec = pages.setdefault(url, {'title': src['title'], 'category': src['category']})
        rec['title'], rec['category'] = src['title'], src['category']
        checked += 1
        if err or not page:
            rec['failures'] = rec.get('failures', 0) + 1
            rec['lastError'] = err or 'empty'
            failed.append({'url': url, 'title': src['title'], 'error': rec['lastError']})
            if rec['failures'] == 3:
                iid = _item_id('unreachable', url)
                queue.setdefault(iid, {'id': iid, 'kind': 'source-unreachable', 'title': src['title'], 'detail': f'Not readable on {rec["failures"]} runs in a row ({rec["lastError"]}). The page may have moved or is no longer public.', 'url': url, 'category': src['category'], 'firstSeen': today, 'status': 'open'})
            continue
        rec['failures'] = 0
        rec.pop('lastError', None)
        title, text = html_to_text(page)
        if len(text) < 200:
            rec['gated'] = True
            rec['fetchedAt'] = started.isoformat()
            continue
        rec.pop('gated', None)
        facts = extract_facts(text)
        cache = os.path.join(data_dir, CACHE_DIR, src['category'], _slug(url) + '.md')
        prev_text = ''
        try:
            with open(cache, 'r', encoding='utf-8') as fh:
                prev_text = fh.read().split('\n\n', 1)[-1]
        except OSError:
            pass
        ev = compare(prev_text, text, rec.get('facts') or {}, facts) if prev_text and rec.get('facts') else []
        if not prev_text:
            baselined += 1
        digest = hashlib.sha1(text.encode('utf-8')).hexdigest()
        if rec.get('hash') and rec['hash'] != digest:
            rec['changedAt'] = started.isoformat()
            changed_n += 1
        elif not rec.get('hash'):
            rec['firstSeenAt'] = started.isoformat()
        rec.update({'hash': digest, 'fetchedAt': started.isoformat(), 'bytes': len(text), 'facts': {'versions': {k: v[-6:] for k, v in facts['versions'].items()}, 'ids': {k: v[:300] for k, v in facts['ids'].items()}}})
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, 'w', encoding='utf-8') as fh:
            fh.write(f'# {title or src["title"]}\nSource: {url}\nFetched: {today}\nAuto-refreshed by the AutoTAM reference updater (text of the page; no AI). The curated library copy, if any, is separate.\n\n{text}')
        for e in ev:
            if e['kind'] == 'changed' and url in pbmap:
                ids = pbmap[url]
                iid = _item_id('pbsrc', url, digest[:8])
                _fresh = iid not in queue
                queue.setdefault(iid, {'id': iid, 'kind': 'playbook-source-changed', 'category': 'Procedures',
                                       'title': 'Re-read playbook' + ('s ' if len(ids) != 1 else ' ') + ', '.join(ids[:4]) + (', ...' if len(ids) > 4 else '') + ': its NetApp source page changed',
                                       'detail': f'{e["addedCount"]} line(s) added, {e["removedCount"]} removed on the page the procedure was written from. Added: ' + ' | '.join(e['added'][:4]) + ('. Removed: ' + ' | '.join(e['removed'][:2]) if e['removed'] else '') +
                                                 '. Compare the page with the steps of the playbook (docs/PLAYBOOKS.md); if a command, menu path or prerequisite changed, correct the entry (a copy with the same id in data/playbooks_local.json overrides the shipped one), then close this item.',
                                       'url': url, 'status': 'open', 'firstSeen': today, 'playbooks': ids, 'cls': e.get('cls', 'text')})
                if _fresh and e.get('cls') in ('trivial', 'index') and cfg.get('libraryAutoTriage', True):
                    _auto_close_trivial(queue[iid], e, today)
            e.update({'url': url, 'title': src['title'], 'category': src['category']})
            events.append(e)
            if e['kind'] == 'new-version':
                covered = _version_known(e['product'], e['now'], hold)
                e['covered'] = covered
                if not covered:
                    iid = _item_id('version', e['product'], e['now'])
                    queue.setdefault(iid, {'id': iid, 'kind': 'new-version', 'title': f'{e["product"]} {e["now"]}', 'detail': f'{e["product"]} {e["now"]} appears on "{src["title"]}" (the page showed {e["was"]} last time). AutoTAM\'s release data does not hold it yet; the release scanner is run, and if it still does not, the page needs reading.', 'url': url, 'category': src['category'], 'firstSeen': today, 'status': 'open'})
            elif e['kind'] == 'new-id':
                miss = [i for i in e['ids'] if i not in hold['ids']]
                e['covered'] = not miss
                if miss:
                    iid = _item_id('ids', url, ','.join(miss))
                    _fresh = iid not in queue
                    queue.setdefault(iid, {'id': iid, 'kind': 'new-id', 'title': f'{len(miss)} new {e["idKind"].upper()} id{"s" if len(miss) != 1 else ""}: ' + ', '.join(miss[:6]), 'detail': f'Named on "{src["title"]}" and not in AutoTAM\'s data.', 'url': url, 'category': src['category'], 'firstSeen': today, 'status': 'open',
                                           'stubs': [kb_stub(i, src['title'], url, today) for i in miss if e['idKind'] == 'kb'][:8]})
                    if _fresh and e['idKind'] == 'kb' and cfg.get('libraryAutoTriage', True):
                        try:
                            _auto_kb(data_dir, queue[iid], fetch, sleep, today, log)
                        except Exception as _e:
                            log(f'  [LIBRARY] automatic KB check skipped ({type(_e).__name__})')
            elif e['kind'] == 'changed' and src['key'] and not any(x['kind'] in ('new-version', 'new-id') for x in ev):   # a change a new release or id already explains is not queued twice
                iid = _item_id('changed', url, digest[:8])
                _fresh = iid not in queue
                queue.setdefault(iid, {'id': iid, 'kind': 'page-changed', 'title': f'{src["title"]} changed', 'detail': f'{e["addedCount"]} line(s) added, {e["removedCount"]} removed. Added: ' + ' | '.join(e['added'][:4]), 'url': url, 'category': src['category'], 'firstSeen': today, 'status': 'open', 'cls': e.get('cls', 'text')})
                if _fresh and e.get('cls') in ('trivial', 'index') and cfg.get('libraryAutoTriage', True):
                    _auto_close_trivial(queue[iid], e, today)
    state['pages'] = pages
    state['lastRun'] = started.isoformat()
    lib = crosscheck_library(base_dir, lib_root, lm) if lib_root else {'entries': [], 'items': []}
    for it in lib['items']:
        it.setdefault('firstSeen', today)
        it.setdefault('status', 'open')
        queue.setdefault(it['id'], it)
    quiet_done = [e['heading'] for e in lib['entries'] if e['quiet'] and not e['gaps']]
    auto_marked = False
    if lib['entries'] and len(quiet_done) == len(lib['entries']) and lm is not None:
        try:
            lm.mark_harvested(lib_root, data_dir, 'auto: every unseen entry says no material changes and names nothing AutoTAM lacks (AutoTAM reference updater)')
            auto_marked = True
        except Exception:
            pass
    save_json(os.path.join(data_dir, STATE_NAME), state)
    for qid, cur in load_queue(data_dir).items():
        if cur != queue_at_start.get(qid):
            queue[qid] = cur
    save_queue(data_dir, queue)
    relevant = any(e['kind'] in ('new-version', 'new-id') for e in events) or any(
        (p.get('changedAt') and _iso_ts(p['changedAt']) >= started.timestamp() - 1) and re.search(r'release-support|eoa|ontap-systems|security\.netapp|ontap-whatsnew', u) for u, p in pages.items())
    open_items = [i for i in queue.values() if i.get('status') == 'open']
    report = {
        'startedAt': started.isoformat(), 'finishedAt': datetime.now(timezone.utc).isoformat(), 'sources': len(sources), 'checked': checked, 'baselined': baselined, 'changedPages': changed_n,
        'unreachable': failed[:20], 'gated': [u for u, p in pages.items() if p.get('gated')][:20], 'events': events[:60], 'scannersNeeded': bool(relevant),
        'library': {'found': bool(lib_root), 'entriesRead': [e['heading'] for e in lib['entries']], 'autoMarkedHarvested': auto_marked},
        'playbookPages': len(pbmap), 'openItems': len(open_items), 'neverChecked': sum(1 for s in sources if s['url'] not in pages or not pages[s['url']].get('hash')),
        'tables': tables_status(base_dir, pages), 'sitemapFeed': feed,
    }
    try:                                   # the Active IQ documentation pages just read: do the facts, limits and example queries still hold (tools/aiq_docs_check.py)
        import aiq_docs_check as _dc
        _r = _dc.check(base_dir)
        report['docsCheck'] = {'problems': _r.get('problems', [])[:8], 'changed': [c['line'] for c in _r.get('changed', [])][:8]}
        for _l in _dc.summary(_r)[:3]:
            log('  [LIBRARY] ' + _l)
    except Exception as _e:
        report['docsCheck'] = {'error': str(_e)[:120]}
    save_json(os.path.join(data_dir, REPORT_NAME), report)
    log(f'  [LIBRARY] Reference updater: {checked} page(s) read, {changed_n} changed, {len(events)} event(s), {len(open_items)} open review item(s)')
    return report


def status(base_dir):
    data_dir = os.path.join(base_dir, 'data')
    rep = _jload(os.path.join(data_dir, REPORT_NAME))
    state = load_state(data_dir)
    q = [i for i in load_queue(data_dir).values() if i.get('status') == 'open']
    q.sort(key=lambda i: (i.get('kind') != 'new-version', i.get('firstSeen', '')), reverse=False)
    out = dict(rep) if rep else {}
    out['queue'] = q[:60]
    out['openItems'] = len(q)
    out['pagesKnown'] = len(state.get('pages') or {})
    out['lastRun'] = state.get('lastRun') or ''
    out['tables'] = tables_status(base_dir, state.get('pages') or {})   # always fresh: a table file edited after the last sweep must leave 'review' at once
    return out


class Scheduler:
    """Runs one sweep soon after start-up and then every interval; a run is a batch, so the whole source list is covered over a few runs."""

    def __init__(self, base_dir, cfg_loader, interval_hours=24, budget=30, on_relevant=None, library_manager=None, log=print, fetch=None):
        self.base_dir, self.cfg_loader, self.interval, self.budget = base_dir, cfg_loader, max(1, interval_hours) * 3600, budget
        self.on_relevant, self.lm, self.log, self.fetch = on_relevant, library_manager, log, fetch or http_get
        self._lock = threading.Lock()
        self._running = False
        self._timer = None

    def running(self):
        return self._running

    def start(self, delay=300):
        self._timer = threading.Timer(delay, self._tick)
        self._timer.daemon = True
        self._timer.start()

    def stop(self):
        if self._timer:
            self._timer.cancel()

    def _tick(self):
        try:
            cfg = self.cfg_loader() or {}
            if cfg.get('libraryUpdateEnabled', True):
                self.run_now(sync=True)
        finally:
            self._timer = threading.Timer(self.interval, self._tick)
            self._timer.daemon = True
            self._timer.start()

    def run_now(self, sync=False):
        with self._lock:
            if self._running:
                return {'started': False, 'reason': 'already running'}
            self._running = True

        def work():
            try:
                cfg = self.cfg_loader() or {}
                rep = run_update(self.base_dir, cfg, fetch=self.fetch, budget=int(cfg.get('libraryUpdateBudget') or self.budget), log=self.log, library_manager=self.lm)
                if rep.get('scannersNeeded') and self.on_relevant:
                    try:
                        self.on_relevant()
                    except Exception as e:
                        self.log(f'  [LIBRARY] Scanner run after a change failed: {e}')
            except Exception as e:
                self.log(f'  [LIBRARY] Reference updater failed: {type(e).__name__}: {e}')
            finally:
                self._running = False
        if sync:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()
        return {'started': True}


if __name__ == '__main__':
    # python tools/library_updater.py [--budget N] [--seed]   one sweep now / write tools/library_sources.json from the library folder
    import argparse
    import sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(here, 'tools'))
    import library_manager as _lm
    ap = argparse.ArgumentParser()
    ap.add_argument('--budget', type=int, default=30)
    ap.add_argument('--seed', action='store_true')
    a = ap.parse_args()
    cfg = _jload(os.path.join(here, 'aiq_config.json'))
    if a.seed:
        root = _lm.find_library(cfg).get('path')
        print('wrote', write_shipped_sources(here, root), 'sources' if root else '(no library folder found)')
    else:
        rep = run_update(here, cfg, budget=a.budget, library_manager=_lm)
        print(json.dumps({k: v for k, v in rep.items() if k not in ('tables', 'events')}, indent=1, ensure_ascii=False))
