# Windows deployment and recovery

Doc ID: `deployment`

## Installation

The source checkout is separate from the installed runtime at
`C:\ProgramData\DenHub`. The service runs as `NT SERVICE\DenHub`.
Windows service commands require an elevated PowerShell session.
Use a system-wide Python 3.14 installation whose executable and libraries cannot
be modified by the service identity. Local development does not require elevation.

Prepare your private owner mapping from `config/household-owners.example.json`.
Set `DEN_OWNERS_FILE` and `DEN_PYTHON` in the elevated shell, or provide the
corresponding explicit installer parameters. User-scoped variables are not
automatically inherited across every elevation boundary.

Cache the hash-locked wheels from the repository root:

```powershell
python -m pip download --require-hashes --only-binary=:all: -r infonet/requirements.txt --dest .hardening/wheels
./deploy/den.ps1 Install -Python $env:DEN_PYTHON -OwnersFile $env:DEN_OWNERS_FILE
./deploy/den.ps1 Status
./deploy/den.ps1 Verify
```

A fresh install creates an empty database and applies migrations. It does not
silently copy a source-tree database. To intentionally import an existing Den
database on a fresh install, pass `-ImportDatabase <absolute-path>`. The SQLite
backup API copies it and verifies table fingerprints before migration. Import is
rejected during upgrades or when an installed database already exists.

`deploy/package.py` copies the application allowlist in
`deploy/package-files.txt`, recording SHA-256 hashes. Tests, source archives,
configuration examples, credentials, and databases are excluded. New production
files must be added explicitly. The WinSW binary is checked against
`deploy/vendor-manifest.json`; its MIT notice is in `deploy/vendor/WinSW-LICENSE.txt`.
The installer also retains the Den and WinSW license notices in the runtime root.

## Commands

```powershell
./deploy/den.ps1 Open
./deploy/den.ps1 Status
./deploy/den.ps1 Upgrade
./deploy/den.ps1 Backup
./deploy/den.ps1 Restore -BackupFile <absolute-protected-backup-path>
./deploy/den.ps1 SyncDevices
./deploy/den.ps1 Remove
```

`Open` uses the ignored local bookmark or `DEN_PUBLIC_ORIGIN`; without either,
it opens loopback port 8082. A configured bookmark must be an exact Tailscale HTTPS
origin. `Status` is read-only; protected runtime details require administrator access.

An upgrade builds a fresh dependency environment before stopping Den. It resolves
the installed base Python when no explicit `DEN_PYTHON` is supplied, preserves
the origin and AI flag, and keeps the protected owner mapping and secrets.
It backs up the database before migrations, collects static assets, runs production
checks, then restarts the service. See `configuration.md` for timezone precedence.

If preparation fails, the running release has not been stopped. A later failure
can leave Den stopped for diagnosis; use the protected backup and previous release
for recovery. Never start the obsolete source launcher or replace live data with
a stale development copy.

## Den TV

The standard upgrade includes the web player and local artwork. Its routes
use the existing access controls. See [Den TV publication](den_tv.md#publication)
for the optional scheduled export on the station PC. Install the export
separately and verify its last result after changing accounts or moving a
checkout. Preserve the protected `tv` directory outside releases. A database
backup does not capture the station's separate source files.

## Tailscale cutover

A fresh install begins in staging on `http://127.0.0.1:8082`. Configure Tailscale
device approval and a restrictive household policy before exposing it through
Serve. Customize `config/tailscale-policy.example.json`; those addresses and
logins are examples, not working access rules for your network.

Enable HTTPS Serve to proxy to loopback port 8082. Keep Funnel, subnet routes,
exit-node routing, and Tailscale SSH disabled for this application. Use household
logins in the network policy and approve each intended device.

For a new installation with the intended data already in its protected database:

```powershell
./deploy/https-stage.ps1 -Activate
```

This derives the current node's exact Tailscale hostname, checks a supplied
`DEN_PUBLIC_ORIGIN` against it, validates production settings, restarts Den in
HTTPS mode, checks its HTTPS page, and saves the ignored local bookmark.
It changes no household data or network policy. The HTTPS check fails if Serve
has not been configured. Retrying activation after a failed HTTPS check is
documented below; do not transfer a development database to resolve a routing issue.

For historical installations transferring data from the retired port-8080
launcher, the older `https-stage.ps1` without `-Activate` and `cutover.ps1`
workflow is retained. It requires previously captured legacy process evidence.
New installations should not run that host-migration workflow.

Verify each intended device independently, including cellular access where
appropriate. Verify denial for disconnected/unapproved devices and the origin
port. Record actual results privately; one successful device is not proof for
all household devices.

## Home network access

An optional second Waitress process serves the same live database to a trusted
home subnet. Upgrade first, then run these commands in elevated PowerShell with
your server's assigned private IPv4 address:

```powershell
./deploy/den.ps1 Upgrade
./deploy/lan.ps1 Enable -Address 192.168.50.10 -Port 8080
./deploy/lan.ps1 Status
```

The example address is synthetic. The script derives the subnet from the selected
adapter, validates the configuration, and creates `DenHub-LAN`, an inbound TCP
allow rule restricted to that interface, local address, port, and remote subnet.
The rule applies across firewall profiles without changing the adapter's category
and blocks edge traversal. For port 8080 it disables only Den's retired legacy
block rule, because an explicit block would override the scoped allow rule.
No router forwarding or Tailscale policy is configured by this command.

Enabling restarts Den and checks both HTTP listeners. If enabling fails, the
script restores the previous service XML and legacy rule state, removes its new
allow rule, and restarts the original configuration. Existing configured networks
must be disabled before changing their address. Keep the host's DHCP reservation
stable and reconfigure LAN access if its assigned address or subnet changes.

The LAN worker runs under the existing restricted service account. Python's
`spawn` process mode gives it separate Django settings; it shares the same release,
database, quotas, AI lease, backup schedule, and upgrade/restore lifecycle.
A supervisor retries LAN worker failures after ten seconds while the Tailscale
worker remains available. Stopping Den stops both listeners. Log files are
separate and bounded: `requests.log` and `requests-lan.log`.

Verify the page and a form submission from an actual second home device without
Tailscale. A request from the server alone does not verify inbound firewall
traversal, Wi-Fi isolation, or a managed laptop's network policy. Confirm denied
requests from outside the configured subnet and reject spoofed identity headers
with isolated tests. Preserve live evidence privately.

To return to Tailscale-only access:

```powershell
./deploy/lan.ps1 Disable
```

This clears the optional listener configuration, removes its allow rule, restores
the legacy block if present, and restarts Den. It changes no household records.

References: [Python process isolation](https://docs.python.org/3/library/multiprocessing.html),
[Windows firewall rule precedence](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/rules).

## Secrets

The installer generates a Django key and disables AI fallback at grocery entry. Import an existing
Infonet OpenRouter credential from an elevated shell containing the project
environment variable `OPENROUTER_API_KEY_infonet`:

```powershell
./deploy/set-ai-key.ps1 -FromEnvironment
```

Omit the switch for a hidden prompt. `-ProtectedKeyFile` supports a CurrentUser
DPAPI handoff across elevation; the importer consumes that file. Never place
keys in arguments, repository files, or issue reports. The importer updates the
protected secret file, enables AI, and restarts Den. Revoking a retired credential
is a separate provider action. Both shopping export actions work offline.

## First Home administrator

Use `deploy/enable-home.ps1` once on an already upgraded production server.
It grants the server's own verified Tailscale device access to
[Den Admin](home_control.md#access). Run it only if this specific PC should
manage the household. The role applies to anyone using that enrolled device.
The script grants no other device an administrative role.

In elevated PowerShell choose **one** of these commands. Use the first
for admin access with no lighting. Use the second to include a private
[lights-only selection](pair_hue.md#selection) owned by the same Windows
user. Replace `selected` with the label from the selection step.

```powershell
./deploy/enable-home.ps1
./deploy/enable-home.ps1 -HueLabel selected
```

Adding a controller makes its selected lamps available for manual control
by all verified household devices through Home Control. The setup script
sends no lighting commands. It creates no rules and enrolls no listeners.
It refuses any existing administrator, controller field, routine or pending
command. For subsequent changes, use the [protected configuration](configuration.md#home-control)
and restart Den after reviewing existing routines.

The script checks the installed production release, protected permissions,
Tailscale hostname and stable node ID, fresh device map and device ID
displayed by the HTTPS Home Control page. The companion `home_setup.py`
uses the installed Python and Hue adapter. A private selection must
contain at least one light and no scenes or sensors. The selection file
and folder must have restricted local permissions.

Setup atomically replaces the protected secrets document while retaining
its other settings and permissions. Avoid concurrent configuration changes.
Expect a short interruption as Den restarts. Verification checks the HTTPS
admin page and a new routine worker check-in. With Hue enabled it also
requires a new reading from every selected lamp. Make sure each lamp has
power and the Bridge is reachable. Verification retries transient failures
for about a minute. These reads cannot establish that a physical switch
or brightness command will work.

If activation fails, setup attempts to restore the original protected
document and restarts Den with it. It leaves any worker observations in
the database. If recovery cannot be verified, inspect service status and
the protected runtime directory before retrying. Retain any
`home-*.pending.previous` file privately until recovery is complete.
Never publish that file or either secrets document. See the
[setup contract](schema/home_setup.csv). For isolated checks run
`python -B -m unittest discover -s scripts -p test_home_setup.py`.
The Windows test exercises file replacement with temporary files and
simulates both service restarts and verification.

## Service

WinSW starts Den automatically with delayed startup. Failure restarts wait
10, 30, then 60 seconds; repeated failures retain the 60-second delay, and the
failure count resets after one hour. The only retained explicit service privilege
is SeChangeNotifyPrivilege.

Administrators and SYSTEM control the runtime root. Den reads code, dependencies,
configuration, and the device map, and writes only data, logs, and temporary files.
Backups are separately protected. Request logs contain status/timing and fixed
error categories, rotate at 2 MB, and retain four previous files. They contain no
request bodies or keys. This is a Windows access boundary, not a VM sandbox.

[Home diagnostics](home_debug.md) rotate separately under the private log
directory. Migration 0019 adds empty routine options and listener history
off by default. The maintenance fingerprints normalize these defaults for
older databases. Keep the pre-upgrade backup when rolling back this change.

Production starts the [Home Control worker](home_control.md#worker) only
with a configured administrator. The LAN listener never starts a worker.
The web package contains the direct Bridge and Home Assistant clients.
Pairing utilities, PC agents, the offline sound experiment and preview
launcher remain separate from the installed service. The OpenRouter key
importer preserves nested controller settings. Keep private configuration,
device selections, optional TV exports and enrollment files outside releases.

## Identity verification

`Verify` briefly stops Den, runs a fixed probe under the actual SCM identity,
then restores and restarts the application in a finally block. It tests denied
access to private profile/code/secret/backup/map writes and permitted temporary
and database writes. Missing targets do not count as denial proof. The report
in `C:\ProgramData\DenHub\logs\identity-probe.json` is private runtime evidence.

`verify_comments.py` derives the current host and author from Tailscale and the
protected registry. Its synthetic workflow checks attribution, forged headers,
CSRF, text escaping, timestamps, backup/restore, and cleanup. It writes temporary
records, so run it deliberately during an authorized deployment verification.

## Device map

A SYSTEM task refreshes the protected registry once per minute and at startup.
It runs only the fixed Tailscale status command with a 15-second timeout. Tagged,
unknown-owner, and removed nodes are excluded. Registry files are replaced
atomically, expire after five minutes, and cannot be changed by Den.

Fresh installation copies a validated private owner mapping into protected storage.
Upgrades preserve it. Update that protected mapping as an administrator, then run
`SyncDevices` when household membership changes. Names are configurable; login
and approved-device matching still gate attribution. Historical author snapshots
remain unchanged.

Optional protected `identity/device-owners.json` assigns a display name to one
stable node ID while retaining an expected login check. Its format is described
in `configuration.md`. The SYSTEM refresh reads it on every run; a missing file
uses account defaults. Upgrades replace the synchronizer but preserve this file.
Configuration changes need a device-map refresh, not a Den restart or migration.

## Recovery

The SYSTEM backup task runs daily at 03:00 local time, including missed starts.
It uses SQLite's backup API, checks integrity, and records counts and complete
row hashes for shopping, category corrections, recipes, meals, projects and comments. Backups older
than 30 days are pruned. The app cannot read or modify them.

Restore accepts only a protected backup path. It creates an isolated candidate,
applies migrations, verifies fingerprints, then stops Den, takes a fresh backup,
copies the verified candidate, and restarts. Older backups without comments treat
the missing comments table as empty. Pre-category shopping backups derive the
original aisle labels. Pre-history shopping backups treat all existing items as
active with empty attribution. Pre-history meal backups derive the recipe names
available at migration and leave entry times and actors unknown. Current
fingerprints include archived shopping, recipe and meal rows and their action metadata.
Migration 0014 verification includes project assignees, due dates, classification
outcomes and recipe metadata. Older backups treat the missing corrections table
as empty and use the same unknown metadata defaults as the forward migration.
Migration 0020 adds the project completion timestamp and display name.
Fingerprints use a null timestamp and an empty name for older backups.
Migration 0021 adds Den TV gym sharing preferences to backup fingerprints.
Older backups default to no sharing. Check restored preferences because
the restored backup may predate an athlete turning sharing off.
Migration 0016 updates workout choices without rewriting existing sessions.
Migration 0018 adds the [Hue selections](home_discovery.md) table, keyed by lamp key.
Migration 0017 adds the other six Home Control tables. All participate in
backup and restore fingerprints. Missing tables in older snapshots compare
as empty. Review restored rules and listener permissions before reactivating
a controller. Pending commands are cancelled at worker startup.
Migration 0015 adds workout sessions. Fingerprints include every target and
logged set. Backups from earlier releases treat the missing workout table as empty.
Use the pre-upgrade backup to roll back meal history migration 0013.
Device maps regenerate separately.
Migration 0022 adds the private [device inventory](home_devices.md) to
database fingerprints. Earlier backups compare as an empty inventory.
Review physical placement and enrollment links after restoring a backup.

`recovery-check.ps1` exercises restore, scheduled execution, and service recovery
only before production cutover. It refuses to terminate a live production service.
Removal unregisters Den and its tasks and preserves data and backups.

A failed HTTPS activation may leave production settings enabled before its network
check succeeds. Correct the Serve configuration and re-run `https-stage.ps1 -Activate`;
it accepts the same already-configured production origin for this retry.
