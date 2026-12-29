# Routine conditions and actions

Doc ID `home_conditions`

## Editor

Open **Den Admin → New routine**. Choose the trigger and local schedule,
then add up to eight checks under **Only when**. Every selected reading
must match. To remove a check, choose **No condition**. The example below
uses a phone and an enrolled PC.

1. Choose **Anyone arrives home** and a weekday window from 16:00 to 20:00.
2. Choose the PC's **Relative light · Dark or dim** condition. This needs
   both relative light reporting and permission to use room and camera
   readings in routines. Quiet or clear readings cannot establish that
   a room is empty.
3. Choose a lighting scene and a fade, a PC chime, a PC to resume the
   shared Den TV feed, or a combination. **Leave lights alone** works
   with at least one PC action. An offline PC skips its action.
4. Save in **Watch only** to record matches without sending commands.
   New routines, including [sentence drafts](home_drafts.md), start in
   this mode. Possible door sounds remain limited to Watch only or Disabled.
5. Choose **Test** to try example readings before enabling the routine.

For a PC chime, **Channel** defaults to **Full output**, including on existing
routines. Choose **Left only** or **Right only** to send the chime to one side
of that PC's default output. Enable stereo mode in [Den Output](den_output.md)
on the PC and check the channels in [Sound & TV](home_outputs.md). If the
helper lacks stereo mode at dispatch, Den skips that chime. Other selected
actions can still run. Clearing the channel by choosing **Full output**
removes it from the saved options.

The editor is admin-only. POSTs require CSRF protection. Blank condition
rows are ignored. A duplicate reading on one device, duplicate single-value
field, missing action or invalid choice prevents saving. The editor
rechecks permissions within the save transaction. Editing a routine
cancels pending actions for the old version. A stored rule with a missing
condition grant cannot match. Its editor requires a new choice or explicit
removal of that condition.

## Evaluation

See the [field contract](schema/home_conditions.csv) for stored options,
allowed labels, permissions and request fields. A legacy scene uses
`options={}`. Optional fields are omitted when unused. A typical saved
object is shown below.

```json
{
  "conditions": ["ambient_light@2=dark_or_dim", "gaming@2=no"],
  "fade": 5,
  "speaker": 2,
  "chime": "soft",
  "channel": "left",
  "tv": 2
}
```

A stored `channel` requires both `speaker` and `chime` and accepts only
`left` or `right`. `options_for(scene, options)` validates types, available
grants and compatible actions. It returns ordered requirements and a
listener lookup or raises `InputError`. `describe(rule)` produces an admin
summary of the conditions and extra actions. `depends(rule, listener_id)` identifies
references from direct triggers, doors, conditions or PC actions.
The shared arrival trigger has no fixed listener ID.

`check(rule, current, now, overrides=None)` is the final condition guard
in the [Home Control engine](home_control.md). It returns an empty string
on success or the first reason a check failed. It checks each reading
and records a structured `condition.check` diagnostic with the rule,
listener, index, scope, simulation flag, result and integer age in
milliseconds when available. Invalid options or permissions produce a
rejection. Diagnostic fields exclude names and raw readings.

`reading(item, device, current, now)` returns the latest normalized reading
or `None`. Phone, camera and room readings must match the current controller
binding. The room and camera limits are strictly under 30 seconds, PC
samples strictly under 180 seconds and phone reports at most 24 hours old.
Future timestamps, malformed or absent values, uncertain views and
calibration requests cannot satisfy conditions. Camera and room checks
need the extra `context_rules` grant even for Watch only.

Room and camera reports cannot start a routine. During the two minutes
following an arrival, a change to a selected reading can complete a match.
The phone still has to be home, the original arrival and any required
door signal must remain in the window, and all conditions must be fresh.
The engine also checks the schedule, pause, mode, binding and daily limit.

## Simulation

The admin **Test** page uses GET with a local date and time. For paired
arrivals it also accepts the signals to include and a signed delay in
seconds. The event time is the later signal. Negative delays place the
door signal first. The first signal must also be inside the schedule.

`simulation(rule, query)` constructs a synthetic reading for each condition,
initially a matching value. **Dark or dim** starts with **Dim**. Each
dropdown can supply a different value, uncertainty where supported or
**No fresh reading**. Unknown or repeated reading fields return HTTP 400.
The test calls the engine with only these examples as overrides. It checks
current permissions, pause state and prior matches. It assumes output
devices can receive the selected commands, including single-channel
chimes. It never queues an action, stores a match or changes a device.

## Verification

Run `myapp.test_home_conditions` with the isolated Django test settings.
The tests exercise form validation, channel selection and clearing,
legacy scenes, simulation, permissions, expiry, diagnostics, delayed sensor checks,
departures, duplicate suppression and a combined dispatch in practice mode.
No physical devices are needed.
