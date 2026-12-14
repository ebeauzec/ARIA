import json
U = 'https://docs.netapp.com/us-en/ontap/upgrade/'
def src(page, title): return {'url': U + page, 'title': title}
D = 'https://docs.netapp.com/us-en/ontap/data-protection/'
def dsrc(page, title): return {'url': D + page, 'title': title}
checks = [
 {'id': 'arp-warnings', 'phase': 'before', 'names': ['9.16.1', '9.15.1', 'Update and Clear Suspect File Types', 'machine learning'], 'fromBelow': '9.16.1', 'toMin': '9.16.1', 'when': 'Autonomous Ransomware Protection (ARP) shows an unresolved abnormal-activity warning',
  'action': 'respond to the warnings and confirm the resolution (Update and Clear Suspect File Types) before upgrading. ARP changed to a machine-learning model in 9.16.1, and unresolved warnings from the earlier ARP are lost after the upgrade.',
  'source': src('arp-warning-clear.html', 'Resolve ARP activity warnings before an ONTAP upgrade')},
 {'id': 'snapmirror-s3-licences', 'phase': 'before', 'names': ['9.12.1', '9.11.1', 'SnapMirror S3 license', 'SnapMirror S3 External license', 'SnapMirror synchronous license', 'SnapMirror cloud license'], 'fromBelow': '9.12.1', 'toMin': '9.12.1', 'when': 'SnapMirror S3 is used',
  'action': 'check the licences before upgrading. From 9.12.1 a NetApp-hosted destination bucket needs the SnapMirror S3 licence (before: SnapMirror synchronous) and a non-NetApp bucket needs the SnapMirror S3 External licence (before: SnapMirror cloud). Existing relationships should continue to work after the upgrade even without the new licences; creating a new one fails without the right licence.',
  'source': src('considerations-for-s3-snapmirror-concept.html', 'ONTAP licensing requirements for SnapMirror S3 configurations')},
 {'id': 'nfs-v42-xattrs', 'phase': 'before', 'names': ['9.12.1RC1 to 9.12.1P11', '9.13.1RC1 to 9.13.1P8', '9.14.1RC1 to 9.14.1P1', 'v4.2-xattrs', '9.11.1 or earlier', 'nfs modify -v4.2-xattrs'], 'fromRanges': [['9.12.1RC1', '9.12.1P11'], ['9.13.1RC1', '9.13.1P8'], ['9.14.1RC1', '9.14.1P1']], 'when': 'NFSv4.2 is used with an SVM that was created on ONTAP 9.11.1 or earlier',
  'action': 'give the v4.2-xattrs option an explicit value before upgrading (vserver nfs modify -vserver <svm_name> -v4.2-xattrs <enabled|disabled>), even if it already shows enabled; otherwise NFSv4.2 clients can get response errors after the upgrade. The command needs ONTAP 9.12.1 or later.',
  'source': src('task-change-svm-42v-xattrs-option.html', 'Assign a value to the v4.2-xattrs option before upgrading ONTAP')},
 {'id': 'ltr-snapshots-cascade', 'phase': 'before', 'names': ['9.15.1 and later', '9.14.1P2 and P4 through P14', '9.13.1P9 through P17', '9.12.1 P12 through P19', '9.11.1P15 through P20', '9.10.1P18 through P20', '9.9.1P20', 'final SnapMirror destination volume'], 'toRanges': [['9.15.1', '9.99.99'], ['9.14.1P2', '9.14.1P2'], ['9.14.1P4', '9.14.1P14'], ['9.13.1P9', '9.13.1P17'], ['9.12.1P12', '9.12.1P19'], ['9.11.1P15', '9.11.1P20'], ['9.10.1P18', '9.10.1P20'], ['9.9.1P20', '9.9.1P20']], 'fromNotInToRanges': True,
  'when': 'long-term retention snapshots are enabled on a middle volume of a SnapMirror cascade',
  'action': 'disable them on the middle volumes before upgrading; the target release does not allow them there, and backups and snapshots are missed. Long-term retention snapshots are supported only on the final destination volume of a cascade. If the configuration already exists, contact technical support.',
  'source': src('snapmirror-cascade-relationship-blocked.html', 'Disable long-term retention snapshots before ONTAP upgrade')},
 {'id': 'ssh-host-key-fips', 'phase': 'before', 'names': ['ssh-ed25519', '9.11.1', 'SSL FIPS mode', 'SSH public key'], 'fromBelow': '9.11.1', 'toMin': '9.11.1', 'when': 'SSL FIPS mode is enabled and administrator accounts authenticate with an SSH public key',
  'action': 'make sure the host key algorithm is supported on the target release. Support for ssh-ed25519 is removed beginning with 9.11.1; accounts without a supported key type must be reconfigured before upgrading or administrator authentication fails.',
  'source': src('considerations-authenticate-ssh-public-key-fips-concept.html', 'Verify SSH host key algorithm support before an ONTAP upgrade')},
 {'id': 'sp-account-roles', 'phase': 'after', 'names': ['9.8 or earlier', '9.9.1 or later', 'non-admin', 'admin'], 'fromBelow': '9.9.1', 'toMin': '9.9.1', 'when': 'Service Processor (SP) user accounts created on ONTAP 9.8 or earlier have a non-admin role',
  'action': 'expect any non-admin value of the -role parameter to be changed to admin by the upgrade.',
  'source': src('sp-user-accounts-change-concept.html', 'How ONTAP upgrades change Service Processor user accounts')},
 {'id': 'ems-lif-service', 'phase': 'after', 'names': ['9.7 or earlier', '9.8 or later', 'management-ems', 'service polic'], 'fromBelow': '9.8.0', 'toMin': '9.8.0', 'when': 'EMS messages are set up',
  'action': 'after the upgrade, remove the management-ems LIF service from the network service policies whose LIFs cannot reach the event notification destination. The upgrade adds it to every service policy in the admin SVMs, and messages sent from such a LIF are not delivered.',
  'source': src('remove-ems-lif-service-task.html', 'Remove EMS LIF service from network policies after upgrading')},
 {'id': 'kmip-key-restore-9201', 'phase': 'before', 'names': ['9.20.1', 'KMIP', 'longer than one hour', 'MetroCluster', 'HA partner'], 'fromBelow': '9.20.1', 'toMin': '9.20.1', 'when': 'NetApp Encryption uses an external KMIP key manager',
  'action': 'plan more than one hour per HA pair. The upgrade to 9.20.1 still restores keys from the key server; the shorter restore from the HA partner applies only to an automated nondisruptive upgrade that starts from 9.20.1, on a cluster that is not in a MetroCluster configuration and whose HA partner can supply the keys.',
  'source': src('how-long-upgrade-will-take.html', 'ONTAP upgrade duration guidelines')},
 {'id': 'metrocluster-requirements', 'phase': 'before', 'requires': 'metrocluster', 'fact': 'this system is part of a MetroCluster configuration',
  'names': ['same version of ONTAP', 'normal mode', 'resyncing', 'storage aggregate plex show -in-progress true', 'unplanned switchover'],
  'action': 'both clusters must run the same release. For a major upgrade the MetroCluster configuration must be in normal mode (a patch upgrade can also be done in switchover mode), and no aggregate may be resyncing: check with storage aggregate plex show -in-progress true and wait until the resynchronization is complete. Negotiated switchover operations fail while the upgrade runs; do not do an unplanned switchover during the upgrade unless all nodes of both clusters run the same release.',
  'source': src('concept_upgrade_requirements_for_metrocluster_configurations.html', 'Upgrade requirements for MetroCluster configurations')},
 {'id': 'snapmirror-dp-to-xdp', 'phase': 'before', 'requires': 'snapmirror', 'names': ['9.12.1 or later', 'DP-type', 'XDP', 'break and delete', 'snapmirror show -destination-path'], 'fromBelow': '9.12.1', 'toMin': '9.12.1', 'when': 'a SnapMirror relationship is of type DP',
  'action': 'convert it to XDP before upgrading: ONTAP 9.12.1 and later does not support DP-type relationships, and SnapMirror does not convert them by itself (break and delete the relationship, create an XDP relationship, resync). On the destination cluster, snapmirror show -destination-path <SVM:volume> shows the relationship type.',
  'source': dsrc('convert-snapmirror-version-flexible-task.html', 'Convert an existing DP-type relationship to XDP')},
 {'id': 'snapmirror-version-compat', 'phase': 'before', 'requires': 'snapmirror', 'names': ['compatible ONTAP versions', 'bidirectional', 'advanced capacity balancing', 'verify that your current ONTAP version is compatible with your target ONTAP version'],
  'when': 'this cluster has SnapMirror relationships',
  'action': 'the source and destination of every relationship must run releases that interoperate, and interoperability is bidirectional: check the target release against the release of the cluster at the other end in the compatibility table before upgrading. When advanced capacity balancing is enabled on volumes in a cluster running 9.16.1 or later, SnapMirror transfers to clusters below 9.16.1 are not supported.',
  'source': dsrc('compatible-ontap-versions-snapmirror-concept.html', 'Compatible ONTAP versions for SnapMirror relationships')},
 {'id': 'multi-stage-mixed-version', 'phase': 'before', 'requires': 'multistage', 'names': ['multi-stage upgrade', '90 days', '7 days', 'can contain only two major ONTAP releases', 'not supported for direct upgrade'], 'fact': 'this upgrade is multi-stage',
  'action': 'finish each stage on every node before the next stage starts: the releases of two different stages cannot share a cluster (for example 9.8 with 9.13.1 is not supported as a mixed version cluster). Inside one stage a mixed version cluster is supported for at most 90 days (7 days when the lowest release is 9.7 or earlier) and with only two major releases at once; do not do LIF migration, planned storage failover or large-scale object creation or deletion while it lasts.',
  'source': src('concept_mixed_version_requirements.html', 'ONTAP version compatibility for mixed version clusters')},
]
out = {'_comment': 'Release-bound pre- and post-upgrade checks, each written from the public ONTAP upgrade page named in source (read by hand, own wording). A check applies when the system upgrades from a release matching from* to a release matching to*; when says which configuration it concerns. Hand-kept: re-read the page when it changes.',
       '_checked': '2026-11-29', 'checks': checks}
json.dump(out, open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'..','..','data','upgrade_checks.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(checks))
