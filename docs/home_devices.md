# Device inventory

Doc ID `home_devices`

## Inventory

Use **Den Admin → Device inventory** for physical equipment and room
observations. The editor is private to [administrators](home_control.md#access).
**Missing records** lists enrolled computers, phones and configured lights
without a matching record. Selecting one prefills the editor. **Add device**
also works for peripherals, displays and other equipment without an enrollment.
Use a permanent ID for the physical item. Keep it on moves and renames.
Give replacement hardware a new ID.

For each PC, record the computer and use its enrollment for each attached
speaker, camera, microphone or monitor. Describe the mounting point and
direction of each separately. A camera's sightline says little about the
direction of its microphone or speaker. Keep the observation date, source,
occlusions and any uncertainty with the record. Do not enter secrets,
device credentials, private addresses or links to footage.

The [speaker checks](home_outputs.md) show the placement and facing of
speakers linked to each PC. Record a built-in output as **Full output**.
For an external stereo pair make two entries, **Left** and **Right**.
These labels refer to electrical channels as checked with **T** in
[Den Output](den_output.md#chimes). They need not correspond to room sides.
Ordinary chimes use the whole output even with separate channel records.
The client plays on the current Windows default. Verify that selection and
the channel order again after Windows or cabling changes.

Placement is manual. Moving a computer flags linked equipment for review
when the editor changes its room, position, direction or measurements.
Review the [camera framing and calibration](camera_listener.md#calibration)
and repeat the speaker check after rearranging. Save fresh placement status
and observation dates when confirmed. A lamp with a missing link, changed
controller binding or different current room displays **Needs review**.
Revoking an enrollment clears its links while retaining physical records.
Attach each to a replacement enrollment explicitly. A record edit or removal
changes no enrollment, light, automation, sensor or audio setting.

## Records

Migration 0022 adds an initially empty `HomeDevice` table. Each record has a
unique stable code, display name, type, placement status and optional data
listed in [the field contract](schema/home_devices.csv). The limit is 160.
Use **Described** for a reported position, **Unknown** for gaps and
**Needs review** when an earlier observation may no longer apply. **Measured**
requires a date and three coordinates. Leave missing values blank. Zero
is a valid measurement. Observation and edit dates are distinct.

Choose one room entrance and identify it in the notes. Use the center of
that threshold at floor level as the origin. Facing into the room, measure
X rightward, Y forward and Z up in centimeters. Measure the center of the
speaker driver, lens or other active component where possible. Heading is
clockwise from forward, with 90° right and 180° behind. Tilt is positive
upward. Do not turn a sketch, a field of view, a likely aim point or a
descriptive bearing into a measured angle. Record unknown tilt separately
from horizontal heading. Keep the reference entrance fixed across updates.

`inventory(request)` lists saved records, matching enrollments and configured
lights using local state only. `editor(request, number=None)` creates,
modifies or removes one record. `DeviceForm(..., lights=...)` checks types,
links, bounds and channel conflicts. `_save(form)` associates a light with
the current controller binding and flags attached equipment after a move.
Record text stays out of the shared dashboard, activity entries, diagnostic
events, PC commands and TV exports. The private database and its backups
contain the inventory. Protect both. The inventory stores the current
description of each device. Previous observations survive only if kept in
notes or earlier backups.

## Import

**Import new records** accepts a JSON array in one form field. Use a private
file outside Git such as `config/devices.local.json` for initial preparation.
Copy only the array into the form. Confirm enrollment numbers on this
installation first. After import edit the saved records in Den. Den does
not read or update the preparation file automatically.

For a light only, supply `"light": "@match"` to resolve its exact name
and room during import. Exactly one configured lamp must match. Den stores
the local lamp key and current controller binding. Later renames never
redirect that link to another lamp.

```json
[
  {"code":"studio-pc","kind":"computer","name":"Studio PC","listener":7,"room":"Studio","status":"unknown"},
  {"code":"monitor-a","kind":"speaker","name":"Nearfield A","channel":"left","listener":7,"room":"Studio","position":"On the console stand","direction":"mixing chair","status":"reported"}
]
```

`_import(post)` validates 1–64 new objects with the same editor checks in
a single transaction. Duplicate fields, nested data, unknown keys, stale
enrollment numbers, duplicate codes, conflicting links or invalid measurements
reject the entire batch. Existing IDs cannot be overwritten by an import.
Use the normal [CSRF and write limits](security.md#requests). POST success
redirects to the inventory. Invalid fields return 400, unapproved devices
403, missing rows 404 and unsupported methods 405. No file uploads or
remote fetches are involved.

## Verification

Use `python -B scripts/check.py`. `myapp.test_home_devices` uses synthetic
device assignments and a temporary database. It covers permissions, CSRF,
import rollback, editing, links, channel conflicts, review after moves,
coordinate bounds, privacy, removal and enrollment revocation. Hardware
placement and audible channel order require a separate physical check.
