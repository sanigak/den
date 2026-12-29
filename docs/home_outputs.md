# Sound, Den TV and device checks

Doc ID `home_outputs`

## Delivery

Use **Den Admin → Device checks** for guided phone, PC, sound, light
and output tests. Refresh the page to update readings. Opening that
page, **Sound & TV** or the overview makes no device requests.
Use **Listeners → Permissions & timeline** on a PC to enable a speaker,
shared TV or both. The [local helper](den_output.md) must also be running
with the chosen permission on that PC. Admin tests are real manual
actions even during a routine pause. Check the volume and the room first.

For a stereo pair, check the channel order with the
[local helper](den_output.md#chimes) before starting its stereo mode.
Refresh **Sound & TV** and choose **Left only** or **Right only** to
test one side. An ordinary chime works with older helpers and single
speakers. Stereo readiness reflects the helper's selection. It cannot
verify wiring, the current Windows output or audible separation.
The admin page shows linked speaker names, positions and directions from
the [device inventory](home_devices.md). These notes do not grant permissions
or control routing. A record flagged for review still allows manual checks.

`receiver(request)` authenticates the PC with the normal Tailscale device
map. The same CSRF and write limit as the listener apply. It rejects
extra fields, repeated values, queries, arbitrary media and other commands.
See [the schema](schema/home_outputs.csv). Only the PC that polls may
claim or acknowledge its own requests. Polling records an independent
30-second readiness signal. Its timestamp cannot refresh a PC heartbeat,
camera reading, phone report or audio detection. Stopping polling leaves
a short window where the page can still show ready. A PC may add
`stereo=1` to a poll with `speaker=1`. Omitting it withdraws channel
selection. No new listener permission is needed.

`_readiness(device, now, current)` returns the fresh authorized outputs
and a stereo flag. A missing flag means ordinary playback only.
`outputs(request)` provides the flag as `device.stereo` and the allowed
`channels` for manual tests. Omit the channel field for TV. For a speaker
test, a blank or missing channel requests ordinary playback.
`_valid_channel(output, channel)` accepts only `left` or `right` on a speaker.

`queue(device, output, cue, actor, now, rule=None, *, channel=None)` accepts
only fixed actions. Practice records a simulation. An offline PC or a
request for one side without fresh stereo readiness gets a skipped entry.
The timeline names the requested side even when playback is skipped.
Pending and claimed requests together are limited to eight.
`queue_rule(rule, now)` submits each selected action once after the
lighting queue accepts any requested light command. A routine's optional
channel applies to the chime alone. A PC-only event
with all requests skipped or busy can match on a later valid trigger.
A scheduled PC-only attempt consumes the minute's match to prevent
repetition. Individual outputs can succeed or fail independently.

`poll(device, enabled, now, *, stereo=False)` atomically claims at most one pending
request for that PC. Only outputs enabled both now and on the previous
fresh poll qualify. A one-sided chime requires stereo on both polls.
If either check fails, Den cancels that request without playing an
ordinary chime. Only one-sided commands include a `channel` field.
Delivery rechecks the original arrival, current
conditions, binding, pause state and run mode. A claim is never replayed.
`ack(device, number, result, now)` matches device, request and action
type. Successful acknowledgment clears the command. `expire(now)`
discards stale requests after 25 seconds from creation, future requests
and mismatched bindings. A worker restart cancels open requests.
Revocation clears the corresponding readiness and requests. A pause or
rule edit cancels unclaimed automatic requests. A command already handed
to a client can still complete. Use the [timeline](home_overview.md)
and [diagnostics](home_debug.md) for results.

## Verification

`myapp.test_home_loop` uses synthetic devices, a temporary log folder
and a mock Hue adapter. It exercises CSRF, admin isolation, scope checks,
fades, home and away, revocation, delivery expiry, replay prevention,
manual and routine channel selection, stereo withdrawal, compatibility
with ordinary helpers, history choices, debug redaction and rotation. Client tests use synthetic
audio and local mocks. Test the physical speakers and the normal Den TV
player separately with the household present.
