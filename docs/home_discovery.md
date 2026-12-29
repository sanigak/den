# Discover Hue lights

Doc ID `home_discovery`

## Selection

Open **Den Admin → Lights → Discover Hue lights** on an approved admin
device. Den checks the [paired Bridge](bridge.md) on the home network.
**Refresh list** scans again. Each new bulb must be paired with the
Bridge in Hue before it can appear. Check the bulb name and room, then
choose **Add to Den** for each light to share. If two names look alike,
rename the lights in Hue first. An unreachable light must reconnect before
you can add it.

Adding a light makes it available to verified household devices. The
manual **All on** and **All off** controls include the new light. Existing
built-in routine selections keep their original targets. Review room
routines after a membership change, because their selections refer to
the specific lights present when the room was chosen. Rename a light or
change its room under **Den Admin → Lights**. Later Bridge scans do not
overwrite these labels.

Use **Remove from Den** to stop sharing a light added here. Clear it from
saved scenes first and wait for pending commands to finish. The light
stays paired with Hue. Stored Hue scenes can continue to include it.
Lights selected in the protected service configuration remain managed
through [Bridge setup](bridge.md#setup). Discovery, addition and removal
never change a light's power, brightness or color.

## Requests

`discovery(request)` serves `/control/admin/lights/`. GET and HEAD read
the fixed, certificate-pinned Bridge inventory. The admin must select
one light at a time. POST requires CSRF, a single action and a single
hashed choice. To add, Den retrieves a fresh list before the SQLite
transaction and checks that the light is still connected. Its ID, name
and room come from the Bridge. To remove, Den checks the current local
selection without contacting Hue. Successful updates log a saved event
and redirect to the list.

The request follows [Home Control access rules](home_control.md#access).
Unapproved callers receive 403. Discovery is absent (404) without a
production Hue Bridge. Invalid input, duplicate choices, unavailable
lights, capacity limits, pending commands and scene dependencies return
400. A failed scan returns 503 and the GET page still shows saved
selections. The shared write budget and database contention rules apply.
See the [field contract](schema/home_discovery.csv).

## Storage

Migration `0018_home_hue_light` adds the initially empty `HomeHueLight`
table. Each row associates an opaque local key with a light UUID and the
static controller binding. The key is `hue_` followed by the first 28
hexadecimal digits of SHA-256 over UTF-8 `binding:identifier`. Adding
creates the local `HomeLight` label and room in the same transaction.
Removing deletes both rows. The Bridge application key stays in the
protected service configuration. Keep the database and backups private.

`extra_lights()` returns a dictionary of additional light keys and UUIDs
for the current controller binding. The engine combines these with the
protected selection for dispatch and readback. The combined maximum is
32 lights. Changing the static mapping or certificate changes the binding
and makes past selections inactive until the old binding returns.
Rotating the Bridge application key alone preserves the selection.

## Verification

Run `python -B scripts/check.py` from the project root.
`myapp.test_home_discovery` uses synthetic identities, a disposable
database and a mocked inventory. Tests cover access, CSRF, redaction,
read-only scanning outside transactions, stale choices, membership,
controller changes, saved scenes, pending work and offline removal.
These checks do not connect to a physical Bridge.
