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

`receiver(request)` authenticates the PC with the normal Tailscale device
map. The same CSRF and write limit as the listener apply. It rejects
extra fields, repeated values, queries, arbitrary media and other commands.
See [the schema](schema/home_outputs.csv). Only the PC that polls may
claim or acknowledge its own requests. Polling records an independent
30-second readiness signal. Its timestamp cannot refresh a PC heartbeat,
camera reading, phone report or audio detection. Stopping polling leaves
a short window where the page can still show ready.

`queue(device, output, cue, actor, now, rule=None)` accepts only fixed
actions. Practice records a simulation. An offline PC gets a skipped
entry. Pending and claimed requests together are limited to eight.
`queue_rule(rule, now)` submits each selected action once after the
lighting queue accepts any requested light command. A PC-only event
with all requests skipped or busy can match on a later valid trigger.
A scheduled PC-only attempt consumes the minute's match to prevent
repetition. Individual outputs can succeed or fail independently.

`poll(device, enabled, now)` atomically claims at most one pending
request for that PC. Only outputs enabled both now and on the previous
fresh poll qualify. Delivery rechecks the original arrival, current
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
history choices, debug redaction and rotation. Client tests use synthetic
audio and local mocks. Test the physical speakers and the normal Den TV
player separately with the household present.
