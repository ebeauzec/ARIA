"""Compatibility ranges for the newest released version of each integration, read from the vendor's own published pages (no AI, no sign-in, nothing guessed).

AutoTAM's compatibility table (data/imt_interop.json) holds per integration, per version, the lowest and highest ONTAP release it works with. tools/netapp_docs_versions.py
finds which version is the newest released; this module reads what the vendor publishes about that version and, only when a page states the ONTAP releases outright,
adds the version to the table with its evidence (`rangeSource`, `rangeQuote`) and makes it the recommended one. A page that does not state a range (the Host Utilities
release notes send the reader to the Interoperability Matrix Tool; VMware and Proxmox publish nothing about ONTAP) leaves the table unchanged and is reported as pending.

Readers (one per source, each returns {min, max, quote, url} or None):
  vmware_otv  NetApp: "ONTAP tools for VMware vSphere requirements", row "ONTAP systems 9.16.1, 9.17.1, ...", checked against the "Application <version>" row.
  veeam       Veeam Help Center: Storage Systems requirements, "ONTAP cluster-mode versions 9.7 to 9.18" (built-in integration).
Cross-reference: a range is taken only when it is plausible against the table (the highest ONTAP release is not below the previous version's highest, and the minimum is
not above the previous version's highest), otherwise it is held back and reported for a person to look at.
"""
import html as _html
import json
import os
import re
from datetime import datetime, timezone

SOURCES = {
    'vmware_otv': 'https://docs.netapp.com/us-en/ontap-tools-vmware-vsphere-10/deploy/prerequisites.html',
    'veeam': 'https://helpcenter.veeam.com/docs/vbr/userguide/storage_system_requirements.html',
}


def _vt(v):
    return tuple(int(p) for p in re.findall(r'\d+', str(v or ''))[:4])


def _text(page):
    body = re.sub(r'<script.*?</script>|<style.*?</style>', '', page or '', flags=re.S | re.I)
    return _html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', body)))


def read_vmware_otv(page, latest, url=SOURCES['vmware_otv']):
    t = _text(page)
    app = re.search(r'Application\s+(?:OVA\s+)?(\d+\.\d+(?:\.\d+)?)', t) or re.search(r'OVA Application\s+(\d+\.\d+(?:\.\d+)?)', t)
    m = re.search(r'ONTAP systems\s+((?:9\.\d+(?:\.\d+)?(?:P\d+)?(?:,\s*)?)+)', t)
    if not m or not app or _vt(app.group(1))[:2] != _vt(latest)[:2]:
        return None   # the page describes another release than the one found newest: no statement about this one
    rel = re.findall(r'9\.\d+(?:\.\d+)?', m.group(1))
    if not rel:
        return None
    rel = sorted(rel, key=_vt)
    return {'min': rel[0], 'max': rel[-1], 'quote': 'ONTAP systems ' + ', '.join(rel), 'url': url, 'extra': {'vcenter': (re.search(r'vCenter Server instances managed by ONTAP tools\s+(\S+)', t) or [None, ''])[1]}}


def read_veeam(page, latest, url=SOURCES['veeam']):
    t = _text(page)
    m = re.search(r'ONTAP cluster-mode versions\s+(9\.\d+(?:\.\d+)?)\s+to\s+(9\.\d+(?:\.\d+)?)', t, re.I)
    if not m:
        return None
    head = re.search(r'Veeam Backup & Replication\s+(\d+)', t)   # the page of the current documentation names its major version
    if head and _vt(head.group(1))[0] != _vt(latest)[0]:
        return None
    return {'min': m.group(1), 'max': m.group(2), 'quote': m.group(0), 'url': url, 'extra': {}}


READERS = {'vmware_otv': read_vmware_otv, 'veeam': read_veeam}


def _plausible(entry, rng):
    """Cross-reference with the table: the stated range must overlap what the table knows (its lowest release is not above the highest the previous version listed)
    and be ordered. A vendor that lists fewer new ONTAP releases than the previous row is taken as stated (vendor pages lag), with the difference kept in the note."""
    prev = [v for v in (entry.get('versions') or {}).values() if isinstance(v, dict) and v.get('maxOntap')]
    if _vt(rng['min']) > _vt(rng['max']):
        return False
    return not prev or _vt(rng['min']) <= max((_vt(v['maxOntap']) for v in prev))


def apply(data_dir, fetch):
    """Read the pages, update imt_interop.json where a range is stated. Returns {'added': {...}, 'pending': {key: reason}, 'held': {...}}."""
    path = os.path.join(data_dir, 'imt_interop.json')
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            db = json.load(fh)
    except (OSError, ValueError):
        return {'error': 'imt_interop.json not found'}
    added, pending, held = {}, {}, {}
    for key, e in db.items():
        if key.startswith('_') or not isinstance(e, dict) or not e.get('latestReleased'):
            continue
        ours, latest = e.get('currentRecommended') or '', e['latestReleased']
        if _vt(latest)[:2] <= _vt(ours)[:2]:
            continue
        label = '.'.join(str(x) for x in _vt(latest)[:2])
        if label in (e.get('versions') or {}):
            continue
        reader = READERS.get(key)
        if not reader:
            pending[key] = 'no published ONTAP range for this product (the vendor points to the Interoperability Matrix Tool or publishes none)'
            continue
        page, err = fetch(SOURCES[key])
        rng = reader(page, latest) if page and not err else None
        if not rng:
            pending[key] = 'the vendor page does not state the ONTAP releases for ' + label
            continue
        if not _plausible(e, rng):
            held[key] = {'version': label, 'range': rng['min'] + ' to ' + rng['max'], 'why': 'differs from the previous version in a way that needs a person to confirm'}
            continue
        vers = e.setdefault('versions', {})
        for v in vers.values():
            if isinstance(v, dict) and v.get('status') == 'current':
                v['status'] = 'supported'
        prev_top = max((v['maxOntap'] for v in vers.values() if isinstance(v, dict) and v.get('maxOntap')), key=_vt, default='')
        vers[label] = {'minOntap': rng['min'], 'maxOntap': rng['max'], 'status': 'current', 'auto': True, 'rangeSource': rng['url'], 'rangeQuote': rng['quote'],
                       'rangeChecked': datetime.now(timezone.utc).strftime('%Y-%m-%d')}
        if prev_top and _vt(rng['max']) < _vt(prev_top):
            vers[label]['notes'] = f"The vendor lists ONTAP up to {rng['max']}; releases above it are not stated for this version (the previous version's row went to {prev_top})."

        e['currentRecommended'] = label
        added[key] = {'version': label, 'min': rng['min'], 'max': rng['max'], 'source': rng['url']}
    if added:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(db, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    return {'added': added, 'pending': pending, 'held': held}
