# Color and room controls

Doc ID `home_lighting`

## Controls

Open Home Control from a verified household device. Select a room, one light,
or all rooms. The illustrated lamps preview proposed settings, while the
individual controls farther down the page show actual observations. Changing
the selection, brightness, color or sequence only updates the preview.
Turn on applies the slider level to the current target. Off switches it off.
Apply sends both color and brightness. Select a second color under Pair with
to alternate colors in the selected group. For a two-lamp group the panel
names each lamp and its color. The Whites panel supports six presets or an
exact temperature between 2000 and 6500 K. Color swatches are approximate.
[Bridge conversion](bridge.md#color) clips colors to gamut C.

Admins can choose Save as scene to open a prefilled editor. Change individual
levels and colors before saving. Blank brightness leaves a lamp untouched,
zero switches it off, and a blank color keeps its current color. Only
positive levels retain color selections. Saving never dispatches a command.
The saved scene is shared and can also be used in a routine. Existing integer
scenes remain valid. Bluetooth and Home Assistant retain level-only controls.
Practice mode shows the preview and simulates levels with no hardware.

## Targeting

`bridge_config()` combines the protected configuration and the admin's
[additional lights](home_discovery.md). The worker rebuilds this selection
for each dispatch and refresh. `binding()` still describes the protected
controller. Database additions leave listeners and original rules intact.

`selections(lights)` supplies stable targets. A group key is the first
20 lowercase hexadecimal characters of SHA-256 of the comma-joined sorted
bulb keys. The group is resolved again by the server on submission.
The order for pairs and patterns follows the controller listing, with extra
lights ordered by their local keys. Manual All on and All off cover all
currently selected lights. Evening and Welcome home use their original
lights. `scenes(routines=True)` preserves the original targets for all
four old routine keys. Other room choices include a digest of their members.
Changing membership can make such a rule unavailable until reviewed.
Changing just the room name leaves the selection intact. A replacement
selection cannot silently broaden the old rule. For any other combination
of lamps use an explicit saved scene.

## Patterns

Choose Effects, then select a pattern. Preview here plays only in the
illustration. Play on lights asks for confirmation before sending a manual
effect. All selected lamps can turn on. Avoid flashing effects around
anyone sensitive to changing light. Flash twice uses two spaced pulses
at a maximum of 65% brightness. No rapid strobe setting is provided.
The [Epilepsy Foundation](https://www.epilepsy.com/what-is-epilepsy/seizure-triggers/photosensitivity)
explains how light sensitivity varies.

`pattern(spec, count)` generates the same frames for preview and dispatch.
Breathe fades a selected color. Red, white & blue cycles through red, 5000 K
white and blue. Aurora offsets a cool palette by lamp. Neon volley swaps
pink and blue. Spotlight moves the high level through the room. Embers
varies amber and warm white at uneven levels. Your sequence supports two to
six taps and stepped, fading or staggered playback. Medium holds each step
for 2.5 seconds, Quick for 1.5 seconds and Slow for 4 seconds. Flash twice
always uses four 1.5-second steps. Requested holds total at most 36 seconds.
The lamp illustration shows a representative set of up to eight bulbs.

Only one effect plays at a time across the household. Stop effect and any
new light command interrupt playback, including a queued effect. Use Stop
before making changes through another app. A pause on routines applies only
to automatic commands. Effects are manual and cannot be scheduled. Each
effect must start within five seconds. The worker checks cancellation during
playback, tries to restore touched lights, then processes subsequent work.
Graceful shutdown gives the delivery thread up to eight seconds to finish.
A controller or network failure can interrupt restoration. See the
[playback protocol](home_playback.md) for outcomes and limits. For an
all-off Hue command the worker tries each lamp once even after a prior lamp
fails. Other static batches stop on the first failure. Check the lamps
before issuing another command if delivery is uncertain.

## Requests

The [lighting contract](schema/home_lighting.csv) uses verified household
identity, a Hue Bridge or practice mode, normal POST budgets and CSRF.
A missing identity or unsupported controller gives 403. Invalid values or
stale targets give 400. Wrong methods give 405. Failed calls are never
replayed by the page. Preview and status only read local data. Status
returns the active effect and cached levels to household members, and
a receipt only to the submitting author for five minutes. The page
polls more often during playback and suspends polling when hidden.

## Verification

Run the [isolated checks](home_control.md#verification). The browser check
starts a separate temporary threaded test server per viewport, exercises
the two-color preview and save flow, single-lamp whites, the flash warning,
custom patterns and preview, and runs a simulated effect. Worker tests
use a fake clock and a mock Bridge for shutdown, interruption, transition
order and restoration. Physical light output needs a deliberate live test.
