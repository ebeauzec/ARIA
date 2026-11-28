# StorageGRID, E-Series and ONTAP interface facts used by the direct (dark-site) collection

Written from public sources only. Checked 2026-11-28. Re-check when the library sweep reports a change on the pages listed under "Library sources".

## StorageGRID Grid Management API
- Sections are listed on docs.netapp.com (storagegrid/admin/grid-management-api-operations.html). Used by `tools/direct_storagegrid.py`: `accounts`, `alerts`, `audit`, `config` (product-version), `dns-servers`, `license`, `metrics`, `node-health`, `ntp-servers`, `server-certificate`, `snmp`, `storage-watermarks`. All are in the public list.
- Sign-in is `POST /api/v3/authorize` with a JSON body; the token is a Bearer token and expires after 16 hours (page: using-grid-management-api). Single sign-on needs other steps, so a script uses a local account.
- Metrics are Prometheus queries; metrics with "private" in the name are internal and change without notice.
- Paths are also published in NetApp's Ansible collection (github.com/ansible-collections/netapp.storagegrid, module `na_sg_grid_info`): `grid/node-health`, `grid/license`, `grid/ntp-servers`, `grid/dns-servers`, `grid/snmp`, `grid/management-certificate`, `grid/accounts`, `grid/audit`, `grid/config/product-version`, `grid/health/topology`, `grid/autosupport`. `grid/management-certificate` is the collection's path, `server-certificate` the section name in the docs: the collector tries the first and falls back to the second.
- Field names inside the answers are not listed in the public docs; the collector reads them defensively.

## E-Series Web Services (SANtricity)
- Base `https://<controller>:8443/devmgr/v2` (embedded Web Services, port fixed); resources are `/devmgr/v2/<resource>/[id]` (page: e-series/web-services-proxy/overview-api-concept.html).
- Field names are published in NetApp's SANtricity Python SDK (pythonhosted.org/netapp.santricity, generated from the API schema); the JSON names are the camelCase form:
  - `storage-systems/{id}`: `status`, `model`, `fwVersion`, `appVersion`, `bootVersion`, `nvsramVersion`, `bootTime` (date-time), `chassisSerialNumber`, `driveCount`, `trayCount`, `usedPoolSpace`, `freePoolSpace`, `unconfiguredSpace`, `hotSpareSize`.
  - `controllers`: `status`, `physicalLocation` (`label`, `slot`, `trayRef`), `modelName`, `appVersion`, `bootVersion`, `cacheMemorySize`, `bootTime` (integer), `netInterfaces`.
  - `hardware-inventory`: `controllers`, `batteries` (`status`, `batteryAge`, `batteryLifeRemaining`, `physicalLocation`), `drives`, `trays`, `nvsramVersion`, `cacheMemoryDimms`, `powerSupplies`, `fans`.
  - `drives`: `status`, `physicalLocation`, `productID`, `softwareVersion`, `rawCapacity`, `usableCapacity`, `driveMediaType`.
  - `device-asup`: `asupEnabled`, `asupCapable`, `onDemandEnabled`, `remoteDiagsEnabled`, `destinationAddress`, `delivery`, `schedule`.
- Used by `tools/direct_santricity.py` (controllers, drives, storage-pools, volumes, hosts, failures, hardware-inventory, device-asup) and mapped in `direct_adapter.js` (`eseriesExtras`, `eseriesHardwareOf`): AutoSupport status, last reboot (system `bootTime`), unconfigured capacity, controller and battery state, NVSRAM, drive trays.

## ONTAP REST
- `support/auto-update` and `support/auto-update/configurations` exist from 9.10.1 (also listed in NetApp's Ansible `na_ontap_rest_info`). A configuration row has `category` (for example `disk_fw`), `action` and a description whose message code names Storage Firmware, SP/BMC Firmware or System Files. The adapter maps these to `autoUpdateSettings` (`storageFirmware`, `spbmc`, `systemFile`); the security-file setting has no public row, so it stays Active IQ only.
- Adapter inventory: the ONTAP REST reference has no adapter inventory (the Ansible collection says "fcp_adapter_info: there is no REST equivalent"). FC ports from `network/fc/ports` give slot, port count and state; part number, serial and firmware are not available. Disk qualification package version has no public REST field; stays Active IQ only.

## Library sources
Listed in `tools/library_updater.py` (section "the programming interfaces AutoTAM's direct collection reads"); the `storagegrid` and `e-series-santricity` sections are also watched by sitemap.
