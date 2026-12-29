# Pair a Hue Bridge

Doc ID: `pair_hue`

## Setup

Run the setup commands from the project root on a trusted Windows PC on the
Bridge's local network, using Python 3.14. Use a private, interactive console.
The example IP is synthetic. Supply your own Bridge's exact HTTPS address
from your trusted household network information. Only private IPv4 addresses
without a port, path, query, credentials or trailing slash are accepted.

### Inspect the certificate

```powershell
python -B scripts/pair_hue.py probe https://192.168.50.20
```

This reads the TLS certificate and prints its SHA-256 fingerprint. No
application key or HTTP request is sent. The first response alone cannot
prove which device answered. Confirm the address belongs to your physical
Bridge and verify the full fingerprint independently, for example through
a trusted, isolated connection to that Bridge. Stop on any mismatch. Never
automatically pipe the probe result into pairing or replace a saved pin
because an unverified connection presents a new one.

### Enroll once

```powershell
$pin = Read-Host 'Verified lowercase SHA-256 fingerprint'
python -B scripts/pair_hue.py pair https://192.168.50.20 --fingerprint $pin --out paired
```

Check the displayed fingerprint. Press the physical link button on that
Bridge and type `PAIR` at the prompt to request one application key. The
[Bridge adapter](bridge.md) checks the pin again before enrollment. A
successful run writes a protected pairing file with **empty** resource
maps. Keep this file private. No bulb or scene has been activated.

## Selection

```powershell
python -B scripts/pair_hue.py select --source paired --out selected
```

The tool reads the saved pairing and retrieves a fresh inventory from the
pinned Bridge. It displays numbered names for lights, scenes and contact
sensors. Use only the numbers from that run. Skip anything ambiguous.
Rename conflicting resources in Hue before trying again if necessary.

Enter the desired numbers and stable Den names separated by spaces, for
example `1=hall_light 2=desk_lamp 7=evening 12=entry_door`. The actual
numbers and device types depend on the inventory. Use lowercase letters,
digits, underscores or hyphens, beginning with a letter, up to 32 characters.
Names must be unique within a resource group. You can choose up to 32
lights, 32 scenes and 16 contact sensors.

**A Hue scene may affect additional bulbs.** Check which lights the
scene controls in Hue before including it. If you want to limit control
to a subset of bulbs, leave out scenes that reach beyond that subset.
The resource selection limits Den's use of the key. Treat the key itself
as a credential for the Bridge.

Review the names and type `SAVE` to write a new private snippet. Each run
uses only that run's explicit selections. The tool never changes Den's
service or settings. The final file contains a single `hue_bridge` object
for private configuration. Preserve all unrelated Den secrets and the
protected runtime permissions when incorporating this object. Never replace
Den's entire secrets file with this snippet.

## Private storage

The output label selects a new directory under the current Windows user's
Local AppData. The example pairing and selected files are

- `%LOCALAPPDATA%\den-hue-paired\hue_bridge.json`
- `%LOCALAPPDATA%\den-hue-selected\hue_bridge.json`

Both contain the same credential in plain JSON. Keep them outside shared
storage, synchronization services, source control, screenshots and logs.
The tool requires a fixed local volume supporting persistent permissions
and rejects redirected or in-project storage. Before requesting a key, it
creates a new directory with [Windows restricted access](https://docs.python.org/3.14/library/os.html#os.mkdir)
using mode `0o700`. The file inherits access for the owner, administrators
and SYSTEM. Existing folders and files are never reused as destinations.

If a request or write fails, an empty or incomplete reserved file can
remain. Check the private folder first. If the original pairing is usable,
retry selection with a fresh output label. An interrupted enrollment can
leave an issued credential on the Bridge. Review the Bridge's app access
and revoke unused credentials before enrolling again. Never share a key
to diagnose a failure. See [the file contract](schema/pair_hue.csv).

## Verification

For an optional local lamp demonstration, see [Morse playback](hue_morse.md).
Its preview works offline. Live playback requires selecting exactly one
complete room and explicitly starting the run.

```powershell
python -B -m unittest discover -s scripts -p test_pair_hue.py
```

These tests use temporary folders, simulated console input and mocked
network responses. They check consent, no overwrites, exact selections,
credential redaction and invalid data. Check real permissions and Bridge
compatibility separately during an authorized setup.
