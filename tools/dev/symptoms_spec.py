#!/usr/bin/env python3
"""The symptom list behind the Support Case Data Pack dropdown, and its verification.

Each symptom has a group, a label, the problem text for the case header and a few checks: (what it shows, command line, tokens that must appear on the
command's page). Every command is looked up on NetApp's public ONTAP command reference (docs.netapp.com/us-en/ontap-cli); a command whose page does not
load, or whose page does not mention one of its flags, is dropped and reported. Nothing is written from memory.

    python tools/dev/symptoms_spec.py            verify, print the report, write data/dev/symptoms_verified.json
    python tools/dev/symptoms_spec.py --js FILE  also write the JavaScript block that app.js carries (_SUPPORT_SYMPTOMS)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import library_updater as lu  # noqa: E402

BASE = 'https://docs.netapp.com/us-en/ontap-cli/'

# (id, group, label, problem, [(why, command, [tokens]) ...], [free-text notes])
S = [
 # ---- Availability
 ('node-down', 'Availability', 'Node down, rebooted or panicked', 'A node went down or rebooted unexpectedly', [
   ('Node and cluster health', 'cluster show', []),
   ('Node state and uptime', 'system node show', []),
   ('Takeover and giveback state', 'storage failover show', []),
   ('Core dumps saved by the node', 'system node coredump show', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], ['Note the exact time of the reboot and whether it was a panic, a takeover or a power event.']),
 ('takeover', 'Availability', 'Takeover or giveback failed or stuck', 'A storage failover takeover or giveback failed or is stuck', [
   ('Failover state and why takeover is or is not possible', 'storage failover show', []),
   ('Giveback progress', 'storage failover show-giveback', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], []),
 ('cluster-quorum', 'Availability', 'Cluster out of quorum or a node not in the cluster', 'The cluster lost quorum or a node is not in the cluster', [
   ('Which nodes are healthy and eligible', 'cluster show', []),
   ('Replicated database rings', 'cluster ring show', []),
   ('Cluster network ports', 'network port show', [])], []),
 ('metrocluster', 'Availability', 'MetroCluster switchover or check failure', 'A MetroCluster switchover or a MetroCluster check failed', [
   ('Configuration state', 'metrocluster show', []),
   ('Run the configuration checks', 'metrocluster check run', []),
   ('Result of the checks', 'metrocluster check show', []),
   ('Node state', 'metrocluster node show', [])], []),
 # ---- Storage
 ('disk-failed', 'Storage', 'Failed or broken disk', 'A disk failed or is reported broken', [
   ('Broken disks', 'storage disk show -broken', ['-broken']),
   ('Spares available for reconstruction', 'storage aggregate show-spare-disks', []),
   ('RAID reconstruction state', 'storage aggregate show-status', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], []),
 ('aggr-offline', 'Storage', 'Aggregate offline or RAID degraded', 'An aggregate is offline or its RAID group is degraded', [
   ('Aggregates that are not online', 'storage aggregate show -state !online', ['-state']),
   ('RAID groups and disks in each aggregate', 'storage aggregate show-status', []),
   ('Spares', 'storage aggregate show-spare-disks', [])], []),
 ('space-full', 'Storage', 'Aggregate or volume full, out of space', 'An aggregate or volume is full or out of space', [
   ('Aggregate space', 'storage aggregate show-space', []),
   ('Space used inside each volume', 'volume show-space', []),
   ('Snapshots using space', 'volume snapshot show', [])], []),
 ('volume-offline', 'Storage', 'Volume offline or not mounted', 'A volume is offline or not mounted', [
   ('Volumes that are offline', 'volume show -state offline', ['-state']),
   ('Aggregates holding them', 'storage aggregate show -state !online', ['-state'])], []),
 ('shelf-path', 'Storage', 'Shelf, cable or path error', 'A shelf, cable or storage path error', [
   ('Shelves and their state', 'storage shelf show', []),
   ('Health alerts', 'system health alert show', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], []),
 ('efficiency', 'Storage', 'Deduplication or compression not working', 'Storage efficiency is not working as expected', [
   ('Efficiency state and last operation per volume', 'volume efficiency show', []),
   ('Space saved', 'volume show-space', [])], []),
 ('fabricpool', 'Storage', 'FabricPool tiering not working', 'FabricPool tiering is not working', [
   ('Object store configuration and state', 'storage aggregate object-store show', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], []),
 # ---- Data access
 ('lun-offline', 'Data access', 'A LUN went offline', 'A LUN went offline', [
   ('LUNs that are offline', 'lun show -state offline', ['-state']),
   ('Whether the volume or aggregate holding the LUN is the cause (advanced privilege)', 'lun show -container-state {aggregate-offline|volume-offline|error}', ['-container-state']),
   ('Events around the time', 'event log show -time >1h', ['-time'])], ['Note which hosts the LUN is mapped to and when they lost the path.']),
 ('host-lun-missing', 'Data access', 'Host cannot see a LUN (iSCSI or FC)', 'A host cannot see a LUN over iSCSI or FC', [
   ('LUN to initiator group mapping', 'lun mapping show', []),
   ('Initiator groups and their members', 'lun igroup show', []),
   ('iSCSI service state', 'vserver iscsi show', []),
   ('FC service state', 'vserver fcp show', []),
   ('Network interfaces that are down', 'network interface show -status-oper down', ['-status-oper'])], []),
 ('nfs-access', 'Data access', 'NFS clients cannot mount or get permission denied', 'NFS clients cannot mount or are denied access', [
   ('NFS service and versions', 'vserver nfs show', []),
   ('Export policy rules', 'vserver export-policy rule show', []),
   ('Test a client against the policy', 'vserver export-policy check-access', []),
   ('Network interfaces that are down', 'network interface show -status-oper down', ['-status-oper'])], []),
 ('cifs-access', 'Data access', 'SMB share unavailable or access denied', 'An SMB share is unavailable or access is denied', [
   ('SMB server and domain state', 'vserver cifs show', []),
   ('Shares', 'vserver cifs share show', []),
   ('Open sessions', 'vserver cifs session show', []),
   ('Network interfaces that are down', 'network interface show -status-oper down', ['-status-oper'])], []),
 # ---- Network
 ('lif-down', 'Network', 'LIF down or not reachable', 'A logical interface is down or not reachable', [
   ('Interfaces that are down', 'network interface show -status-oper down', ['-status-oper']),
   ('Interfaces that are not on their home port', 'network interface show -is-home false', ['-is-home']),
   ('Port state', 'network port show', [])], []),
 ('time-sync', 'Network', 'Time or NTP problem', 'Cluster time is wrong or not synchronised', [
   ('Cluster date and time', 'cluster date show', []),
   ('NTP servers', 'cluster time-service ntp server show', [])], []),
 # ---- Performance
 ('latency', 'Performance', 'A LUN or volume with very high latency, application outage', 'A LUN with very high latency, application outage', [
   ('Latency by volume and by part of the I/O path', 'qos statistics volume latency show', []),
   ('Operations and throughput per LUN', 'statistics lun show', []),
   ('CPU used by each workload', 'qos statistics workload resource cpu show', [])], ['Compare with the measured latency in the performance section of this pack: if the array looks healthy while the hosts see high latency, check the network and the hosts before changing the array.']),
 # ---- Data protection
 ('snapmirror', 'Data protection', 'SnapMirror failing or lagging', 'A SnapMirror relationship is failing or lagging', [
   ('Relationship state, lag and last error', 'snapmirror show -instance', ['-instance']),
   ('Snapshots on the volume', 'volume snapshot show', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], []),
 ('restore', 'Data protection', 'Data recovery or restore from a snapshot', 'Data must be recovered from a snapshot', [
   ('Available snapshots', 'volume snapshot show', []),
   ('Space the snapshots use', 'volume show-space', [])], ['Do not delete snapshots until support has confirmed which one is needed.']),
 ('arp', 'Data protection', 'Anti-ransomware alert', 'An anti-ransomware alert was raised', [
   ('Anti-ransomware state per volume', 'security anti-ransomware volume show', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], ['Keep the snapshots taken by the anti-ransomware feature until support has looked at them.']),
 # ---- Hardware and health
 ('hw-alert', 'Hardware and health', 'Hardware alert (fan, power supply, NVRAM, sensor)', 'A hardware alert was raised', [
   ('Active health alerts', 'system health alert show', []),
   ('Health of each subsystem', 'system health subsystem show', []),
   ('Environment sensors', 'system node environment sensors show', [])], []),
 # ---- Software and licensing
 ('upgrade-failed', 'Software and licensing', 'Upgrade failed or stuck', 'A software upgrade failed or is stuck', [
   ('Update progress', 'cluster image show-update-progress', []),
   ('Installed and available images', 'cluster image show', []),
   ('Events around the time', 'event log show -time >1h', ['-time'])], []),
 ('license', 'Software and licensing', 'License expired or a feature is unavailable', 'A license expired or a feature is unavailable', [
   ('License state', 'system license show-status', []),
   ('Installed licenses', 'system license show', [])], []),
 ('certificate', 'Software and licensing', 'Certificate expired', 'A certificate expired', [
   ('Certificates and their expiry', 'security certificate show', [])], []),
 ('asup', 'Software and licensing', 'AutoSupport not being sent or received', 'AutoSupport messages are not being sent or received', [
   ('AutoSupport configuration', 'system node autosupport show', []),
   ('Delivery history', 'system node autosupport history show', []),
   ('Connection check', 'system node autosupport check show', [])], []),
]


def cmd_words(cmd):
    words = []
    for w in cmd.split():
        if w.startswith('-') or w[0] in '<{[>!': break
        words.append(w)
    return words


def slug(cmd):
    words = []
    for w in cmd.split():
        if w.startswith('-') or w[0] in '<{[>!': break
        words.append(w)
    return '-'.join(words)


_cache = {}


def page_text(cmd):
    s = slug(cmd)
    if s not in _cache:
        page, err = lu.http_get(BASE + s + '.html')
        _cache[s] = (lu.html_to_text(page)[1] if page else '', err)
    return _cache[s]


def verify():
    out, dropped = [], []
    for sid, group, label, problem, steps, notes in S:
        keep = []
        for why, cmd, toks in steps:
            text, err = page_text(cmd)
            title_ok = bool(text) and re.search(r'(?i)#?\s*' + re.escape(' '.join(cmd_words(cmd))) + r'\b', text)
            miss = [t for t in toks if t not in text]
            if not text or not title_ok or miss:
                dropped.append((sid, cmd, err or ('page lacks ' + ', '.join(miss) if miss else 'title not found')))
                continue
            keep.append({'why': why, 'cmd': cmd, 'url': BASE + slug(cmd) + '.html'})
        out.append({'id': sid, 'group': group, 'label': label, 'problem': problem, 'steps': keep, 'notes': notes, 'planned': len(steps)})
    return out, dropped


def js_block(items):
    # compact data only: the pack builds its lines from it (see _SUPPORT_SYMPTOMS in app.js)
    obj = {i['id']: {'group': i['group'], 'label': i['label'], 'problem': i['problem'], 'steps': [[s['why'], s['cmd'], s['url']] for s in i['steps']], 'notes': i['notes']} for i in items if i['steps']}
    return 'const _SUPPORT_SYMPTOMS = ' + json.dumps(obj, indent=1, ensure_ascii=False) + ';\n'


if __name__ == '__main__':
    items, dropped = verify()
    os.makedirs(os.path.join(ROOT, 'data', 'dev'), exist_ok=True)
    json.dump(items, open(os.path.join(ROOT, 'data', 'dev', 'symptoms_verified.json'), 'w', encoding='utf-8'), indent=1)
    for i in items:
        print('%-18s %-24s %d of %d commands verified' % (i['id'], i['group'], len(i['steps']), i['planned']))
    print('dropped:', len(dropped))
    for d in dropped:
        print('  -', *d)
    if '--js' in sys.argv:
        open(sys.argv[sys.argv.index('--js') + 1], 'w', encoding='utf-8').write(js_block(items))
