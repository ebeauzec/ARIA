import json
U = 'https://docs.netapp.com/us-en/ontap/upgrade/'
def src(page, title): return {'url': U + page, 'title': title}
checks = [
 {'id': 'arp-warnings', 'fromBelow': '9.16.1', 'toMin': '9.16.1', 'when': 'Autonomous Ransomware Protection (ARP) shows an unresolved abnormal-activity warning',
  'action': 'respond to the warnings and confirm the resolution (Update and Clear Suspect File Types) before upgrading. ARP changed to a machine-learning model in 9.16.1, and unresolved warnings from the earlier ARP are lost after the upgrade.',
  'source': src('arp-warning-clear.html', 'Resolve ARP activity warnings before an ONTAP upgrade')},
 {'id': 'snapmirror-s3-licences', 'fromBelow': '9.12.1', 'toMin': '9.12.1', 'when': 'SnapMirror S3 is used',
  'action': 'check the licences before upgrading. From 9.12.1 a NetApp-hosted destination bucket needs the SnapMirror S3 licence (before: SnapMirror synchronous) and a non-NetApp bucket needs the SnapMirror S3 External licence (before: SnapMirror cloud). Existing relationships keep working after the upgrade; creating a new one fails without the right licence.',
  'source': src('considerations-for-s3-snapmirror-concept.html', 'ONTAP licensing requirements for SnapMirror S3 configurations')},
 {'id': 'nfs-v42-xattrs', 'fromRanges': [['9.12.1RC1', '9.12.1P11'], ['9.13.1RC1', '9.13.1P8'], ['9.14.1RC1', '9.14.1P1']], 'when': 'NFSv4.2 is used with an SVM that was created on ONTAP 9.11.1 or earlier',
  'action': 'give the v4.2-xattrs option an explicit value before upgrading (nfs modify -v4.2-xattrs <enabled|disabled> -vserver <svm_name>), even if it already shows enabled; otherwise NFSv4.2 clients can get response errors after the upgrade. The command needs ONTAP 9.12.1 or later.',
  'source': src('task-change-svm-42v-xattrs-option.html', 'Assign a value to the v4.2-xattrs option before upgrading ONTAP')},
 {'id': 'ltr-snapshots-cascade', 'toRanges': [['9.15.1', '9.99.99'], ['9.14.1P2', '9.14.1P2'], ['9.14.1P4', '9.14.1P14'], ['9.13.1P9', '9.13.1P17'], ['9.12.1P12', '9.12.1P19'], ['9.11.1P15', '9.11.1P20'], ['9.10.1P18', '9.10.1P20'], ['9.9.1P20', '9.9.1P20']], 'fromNotInToRanges': True,
  'when': 'long-term retention snapshots are enabled on a middle volume of a SnapMirror cascade',
  'action': 'disable them on the middle volumes before upgrading; the target release does not allow them there, and backups and snapshots are missed. Long-term retention snapshots are supported only on the final destination volume of a cascade. If the configuration already exists, contact technical support.',
  'source': src('snapmirror-cascade-relationship-blocked.html', 'Disable long-term retention snapshots before ONTAP upgrade')},
 {'id': 'ssh-host-key-fips', 'fromBelow': '9.11.1', 'toMin': '9.11.1', 'when': 'SSL FIPS mode is enabled and administrator accounts authenticate with an SSH public key',
  'action': 'make sure the host key algorithm is supported on the target release. Support for ssh-ed25519 is removed beginning with 9.11.1; accounts without a supported key type must be reconfigured before upgrading or administrator authentication fails.',
  'source': src('considerations-authenticate-ssh-public-key-fips-concept.html', 'Verify SSH host key algorithm support before an ONTAP upgrade')},
 {'id': 'sp-account-roles', 'fromBelow': '9.9.1', 'toMin': '9.9.1', 'when': 'Service Processor (SP) user accounts created on ONTAP 9.8 or earlier have a non-admin role',
  'action': 'expect any non-admin value of the -role parameter to be changed to admin by the upgrade.',
  'source': src('sp-user-accounts-change-concept.html', 'How ONTAP upgrades change Service Processor user accounts')},
 {'id': 'ems-lif-service', 'fromBelow': '9.8.0', 'toMin': '9.8.0', 'when': 'EMS messages are set up',
  'action': 'after the upgrade, remove the management-ems LIF service from the network service policies whose LIFs cannot reach the event notification destination. The upgrade adds it to every service policy in the admin SVMs, and messages sent from such a LIF are not delivered.',
  'source': src('remove-ems-lif-service-task.html', 'Remove EMS LIF service from network policies after upgrading')},
 {'id': 'kmip-key-restore-9201', 'fromBelow': '9.20.1', 'toMin': '9.20.1', 'when': 'NetApp Encryption uses an external KMIP key manager',
  'action': 'plan more than one hour per HA pair. The upgrade to 9.20.1 still restores keys from the key server; the shorter restore from the HA partner applies only to an automated nondisruptive upgrade that starts from 9.20.1, on a cluster that is not in a MetroCluster configuration and whose HA partner can supply the keys.',
  'source': src('how-long-upgrade-will-take.html', 'ONTAP upgrade duration guidelines')},
]
out = {'_comment': 'Release-bound pre- and post-upgrade checks, each written from the public ONTAP upgrade page named in source (read by hand, own wording). A check applies when the system upgrades from a release matching from* to a release matching to*; when says which configuration it concerns. Hand-kept: re-read the page when it changes.',
       '_checked': '2026-11-29', 'checks': checks}
json.dump(out, open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'..','..','data','upgrade_checks.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(checks))
