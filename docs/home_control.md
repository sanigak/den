# Home Control and Den Admin

Doc ID `home_control`

## Preview

Run `python -B scripts/preview_home.py` using the project environment, then
open [Home Control](http://127.0.0.1:18376/control/). Use `--port` to change
the loopback port. The preview clears inherited Den configuration and uses
a temporary database, a synthetic bulletin catalog and a local clock worker.
Exit with Ctrl+C to discard the preview. No Hue, Home Assistant, Windows
listener or microphone setup is involved.

The eight virtual bulbs represent four A19s and four BR30s. The rooms are
examples. Try Evening, adjust one bulb, then use **Den Admin → Routines →
Back from work → Test**. Pick a weekday at 5 pm. Try the phone alone, the
door alone, and both with a negative delay. Test changes no lights or records.
The clock in the preview follows the household timezone default. The
regular development launcher also offers sample lights and the simulator,
without the background clock or the preloaded examples.

## Access

Open **Home Control** from Home or **Control** in navigation. Deployed
controls require the existing verified [device identity](security.md).
Users can choose scenes, change lights, start or release a one-hour
automation hold and see their device ID. A verified enrolled phone can
report its own home or away state. Each user keeps their ordinary household
access when a listener is added. Unverified clients and the LAN worker
cannot use these pages or APIs. No new application login is introduced.

**Den Admin** additionally requires membership in `home_admin_nodes` in
the protected [configuration](configuration.md#home-control). Only a service
administrator can grant this role. The controls page reveals the current
device ID under Device information. Check the stable ID against the
protected registry. Shared display names confer no admin privileges.
Only local development without a device map uses the synthetic `demo`
identity with admin privileges. Never expose that development listener.

## Controls

Use Off or drag a bulb's slider and press Set. The current reading and the
next requested percentage are separate. Manual All on (100%) and All off
(0%) include lights added through [discovery](home_discovery.md). Evening
(35%), Welcome home (60%) and existing routine presets keep the original
configured lights. New rules can target a room or a saved scene.
[Lighting controls](home_lighting.md) support color, temperature, paired
colors, and previewing a temporary effect. Admins can name and group bulbs
and save custom levels and colors per light. A blank level leaves a bulb
unchanged. Zero switches it off. Stored Hue scenes
can recall color and temperature as set in the Hue app.

For a Hue Bridge, use the [pairing tool](pair_hue.md), select the allowed
lights, scenes and optional contact sensors, then follow [Bridge setup](bridge.md).
Use the exact location of the bridge on the home network. Its application key
never belongs in the browser. Start with one lamp and review any scene's full
scope. Brightness changes are sequential. A stored Hue scene uses one request.

Other supported installations can use [Home Assistant](home_assistant.md)
or the [Bluetooth relay](hue_agent.md). Choose one controller per deployment.
Only map scenes you trust every enrolled household device to recall. Never
map a scene that operates locks or other sensitive equipment. Keep the
production configuration and pairing output out of source, backups intended
for publication and the project package.

The [content library](home_library.md) searches archived shopping entries,
meals, recipes, and an optional shared Den TV bulletin export. The separate
[output helper](den_output.md) can resume the household program. All screens
share the same programming. Export eligibility is separate from playback.

## Permissions

Open **Household & timeline** for the [overview](home_overview.md),
**Device inventory** for [placement and coverage](home_devices.md),
**Device checks** for guided testing, **Sound & TV** for [manual actions](home_outputs.md)
and **Diagnostics** for [private traces](home_debug.md).

Under **Listeners → Permissions & timeline**, choose ordinary PC fields,
room activity, optional conditions, timeline settings and speaker or TV
access. These choices leave the hardware stopped. Use **Camera permissions**
for light and desk labels. Only the phone history switch applies to phones.
Removing a required permission disables the dependent routine and cancels
pending work. Camera and possible door scopes stay separate from this form.

`home_signals.permissions(post)` updates only the selected listener.
`history` retains phone or PC changes. `sensor_history` separately retains
camera and room changes. Both default off. `changes(device, data, now)`
compares fresh prior values, groups changed PC fields and records new
baselines after gaps. It returns updated condition keys for evaluation.
History settings affect future writes. Shorten retention to prune older
entries. Recent physical light readings within 90 seconds of one another
record on/off transitions. Bluetooth receipts and practice stay separate.

The additional `context_rules` permission makes approved camera and room
readings available as [conditions](home_conditions.md). They can complete
an arrival match within two minutes. Neither can start one by itself.

## Signals

Den Admin → Listeners lets you register an **existing device ID** with
a display name and an explicit set of reports. A registered ID still needs
a verified Tailscale request before it can send anything. Revoke to clear
the latest readings, disable dependent rules and cancel their queued actions.
Use the permission forms above to edit a PC. Re-enroll to change its type.

- A [PC agent](den_agent.md) sends a heartbeat with selected optional
  fields. Active and idle changes can trigger scenes. Other fields can
  qualify routines. A first observation, missing sample,
  gap over three minutes or reconnection establishes a baseline.
- Phones use the separate Home or away scope. On each enrolled phone
  the **I'm home** and **I'm away** buttons report only the current device.
  A home check-in is an arrival after away or with no prior report. A
  repeated home report cannot refresh the arrival time. For reliable
  repeated daily use send both transitions. A phone is not considered away
  just because it stopped reporting.
- Open [Phone arrivals](phone_arrivals.md) on the enrolled handset for
  per-device iPhone and Galaxy setup, a connection test and disconnection.
  Each owner decides whether to enable the local automation. No location
  boundary is sent to Den. Existing clients using the CSRF-protected
  `presence` form at `/control/listener/` still work. Home Assistant can
  alternatively supply a configured person or device tracker.
- A mapped Bridge contact sensor or Home Assistant binary sensor can
  confirm an arrival. A phone change alone is useful if no door sensor is
  fitted. Home Assistant can also provide a sunset transition.
- A PC can separately receive **Possible door sound (watch only)** permission.
  The [offline experiment](door_lab.md) and [continuous replay](door_eval.md)
  measure the [detector](door_stream.md) locally. Nothing starts listening
  or connects the recorder when you grant this permission.
- [Room activity](#room-activity) is an optional reading from
  an enrolled PC. Admins can check it in Listeners.
- [Camera readings](#camera-readings) are independent estimates
  of relative light and desk occupancy. Both are off by default.

## Camera readings

In **Den Admin → Listeners**, expand **Camera permissions** under the
existing PC. Choose **Relative light**, **Desk occupancy** or both, then
select **Save camera permissions**. New PC enrollments can also include
these scopes. Neither option is selected by default. The browser cannot
open the camera. Run `Den Camera.cmd` on the PC to share readings.

| Reading | Accepted values | What the admin sees |
| --- | --- | --- |
| `ambient_light` | `dark`, `dim`, `bright`, `unclear` | Dark, Dim, Bright or View uncertain |
| `desk_occupancy` | `occupied`, `clear`, `unclear`, `calibrate` | Likely occupied, Looks clear, View uncertain or Needs calibration |

The light estimate is relative to the camera view. A clear desk does
not establish that the room is empty. These estimates cannot identify a
person. **View uncertain** is a current report. **No recent reading** means
no fresh value reached Den. Each estimate expires independently after
30 seconds, using the same [visible-page refresh](#room-activity) as sound.

To stop sharing, stop the sender on the PC. To withdraw Den's permission,
uncheck the relevant option and save. Clearing both options keeps the
PC enrolled. `camera_permissions(post)` accepts an admin-only, CSRF-protected
`POST /control/admin/configure/` with `action=camera`, one listener number
as `key` and zero to two distinct camera `scopes`. Missing scopes are off.
The update clears the latest value for each changed permission while
preserving unrelated signals, listener settings, routines and queued work.
Saving the permissions records an administrative change. Phones cannot
receive these permissions. Revoking a listener removes both readings.

Use the [listener CSRF exchange](den_agent.md#delivery) to submit only
`ambient_light`, `desk_occupancy` or both in one form. A report for one
field leaves the other field's timestamp unchanged. The entire form must
pass scope and value validation. A repeated field, query string, file,
image, timestamp, score, unapproved field or mixed PC report is rejected.
Camera reports leave the heartbeat, sound, door and phone status untouched.
Only the separate permissions above allow history and condition checks.

`HomeState.signals` keeps only the current label, server receipt time and
controller binding under `ambient_light@<listener ID>` or
`desk_occupancy@<listener ID>`. The room status endpoint includes an
optional `cameras` object keyed by listener number. For each PC,
`camera_readings(number, scopes, current, now)` includes only granted
fields. A fresh field contains `status`, `label`, `seen` and `time`.
An unavailable field has status `unknown`, no label, a null timestamp
and a blank time. The endpoint omits `cameras` if no PC has a camera scope.

## Room activity

In **Den Admin → Listeners → Enroll a device**, grant **Room activity**
to a verified PC. This scope can accompany other PC
permissions. A phone's Home or away scope must stay separate. Enrolling
the PC does not start a microphone or connect a sender.

The sender uses the [CSRF exchange](den_agent.md#delivery) at
`/control/listener/` and posts a single `room_activity` form field with
the value `active` or `quiet`. Send any PC readings or door candidates in
separate requests. Extra fields, queries, repeated values, files and
unsupported values are rejected. The server accepts no audio, transcript,
identity or client timestamp in a room report.

Listeners shows the last reading and its server receipt time in the
household time zone. **Recent room activity** and **No recent
activity** reflect only the sender's reading. Quiet does not mean empty.
A reading cannot establish who is present. **No recent reading** means no
current value is available, including when a report is at least 30 seconds
old or the controller has changed.

While the page is active and a room or camera reading is visible, Den Admin checks
`GET /control/admin/room-status/` every five seconds. This admin-only
endpoint returns the server time, current room readings and any approved
camera readings. Room readings are keyed by listener number.
`room_reading(number, current, now, scope='room')` normally
returns `active`, `quiet` or `unknown`, the receipt timestamp and a formatted
local time. An unknown reading has a null timestamp and blank display time.
Passing a camera scope selects that field's vocabulary instead.
The reply omits device names, network identifiers, other signals and history.

The browser uses the server's age calculation and subtracts the request's
elapsed time when scheduling the display expiry. Failed checks, four-second
timeouts and offline events clear the display. Leaving the page or scrolling
all readings out of view stops polling. On return, the browser requests a
fresh reading. With JavaScript disabled, use the **Refresh** link to update
the snapshot.

`current_signal(key, signal, now)` checks the controller binding and age.
The latest `room@<listener ID>` entry in `HomeState.signals` contains only
the boolean, receipt timestamp and binding. The admin page checks freshness
when rendered. The next `ingest` pass removes expired readings. Revoking the
listener clears its entry immediately. Room reports never update the PC
heartbeat, last sample, phone status or door event. They create no rising
edge. The additional permissions above control history and condition checks.

## Possible door sounds

Enroll the phone with Home or away and a PC with the sound permission.
In **New routine**, choose the phone arrival with a door signal, then
select the PC's possible door sound. Choose the weekdays, time window
and scene you want to evaluate. Save in Watch only mode. Test with both
signals, each signal alone and a delay longer than two minutes. The test
never contacts the devices.

An explicitly configured host can use the [sender](den_agent.md) after
local validation. Only a standalone `door_candidate=1` form is accepted
from that scope. A candidate gets its time from the server. It does not
update the PC heartbeat or overwrite activity or battery readings.
Repeat events within five seconds do not extend the matching window.
The latest candidate appears on the listener for three minutes. Routine
decisions can remain in Recent activity according to the retention setting.

Sound reports cannot run a scene. The editor only allows Watch only and
Disabled for sound pairings. The rule engine and delivery queue independently
block live commands from these rules. A match means two reports arrived
close together. It cannot establish who opened a door. Revoking the PC
removes its pending signal and disables the rules that use it.

## Engine

Use **New routine** to set a trigger, days, local start, conditions, actions and mode.
An event trigger also requires an end later that same day. For a paired
arrival choose the door signal too. A [local sentence draft](home_drafts.md)
can fill the editor. Review the result and save separately. Watch only
is the default. It records matches without dispatching commands. Run routine
executes a matching routine. Disabled rules do nothing.

`ingest(samples, now, clock=False, restart=False, updates=())` processes trusted
observations in one SQLite IMMEDIATE transaction. `decision(rule, current,
now, signals, overrides=None)` is the common predicate for Test and live evaluation.
`evaluate(current, now, edges, clock=False, updates=())` uses condition
updates to recheck recent arrivals. All active requirements still apply.
A single rising edge or a clock tick starts evaluation. A time rule
matches the selected local minute, with no catch-up after downtime.
Event windows include the start and exclude the end. Times use
`DEN_DISPLAY_TIME_ZONE`. Limit each rule to one match per local calendar
day including during repeated daylight-saving hours. Watch matches count
toward this limit. Changing mode does not re-run a prior match.

For a combined arrival, require both a new phone arrival and a new door
opening within 120 seconds of the later signal. Both must be within the
selected window, after the last rule edit and from the current controller.
Order does not matter. The phone must still be home. Closing the door
does not erase the recent opening. An unavailable input, a first polled
reading, or a polling gap over 45 seconds cannot create an edge. Sensor
polling can miss an opening and closing between reads. Test uses a
hypothetical event time, the current pause and daily limit and synthetic
signals. The event time represents the later of the two signals.

## Delivery

`delivery_context(rule)` marks automatic work with its rule and original
arrival source, including the exact phone for **Anyone arrives home**.
`authorized(event, now)` rechecks that arrival, conditions and permissions
before dispatch. An Away, revocation, or replacement arrival cannot release
the old request. Hue level and color fades allow 1 through 30 seconds.
Speaker and shared TV commands have a separate [claim protocol](home_outputs.md).

`issue` validates a preset, a map of levels with optional colors or a
[manual sequence](home_lighting.md#patterns). Development updates only simulated bulbs. Production
enqueues at most eight pending commands. The worker or authorized Bluetooth
relay calls `claim` to take one pending command. `complete` records the
outcome and clears the payload. A command expires after 60 seconds. A
restart or controller change invalidates pending work. Queued effects expire
after five seconds. [Playback](home_playback.md) attempts to restore the previous
state after completion or interruption. Commands are never
automatically replayed. Sent means the adapter accepted the request.
Check the lights after a partial result, timeout or error. A single
session receipt shows the most recent submitted command for five minutes.

Pause cancels queued routine actions and blocks new matches. Manual
controls remain available. Changing or deleting a rule or its scene cancels
its pending automatic requests. Pausing cannot recall a request already
handed to hardware. Busy or unavailable scenes do not consume a daily match.
Removing a scene requires clearing references first.

## Worker

Only the production Den service with a home administrator runs the
background worker. The temporary preview explicitly runs its own practice
clock. Den checks schedules and expires old state approximately every
15 seconds. Independent loops handle delivery, bulb readings and sensors.
Lighting updates normally follow each dispatch and refresh after about
30 seconds. Old readings show Unknown after 90 seconds. The optional
Bluetooth relay reports last sent levels without hardware readback.
Sensors poll sequentially with three seconds between batches. Network
latency increases these intervals. The worker never makes external calls
inside a database transaction. If the controller fails, the main Den
pages remain usable. Check Recent activity for the last 50 decisions.

## Storage

Migration 0017 adds six tables and 0018 adds admin-selected Hue lights.
Migration 0019 adds listener history and rule options with compatible defaults.
Migration 0022 adds the private device inventory and optional enrollment links.
All start empty, so legacy backup
fingerprints remain comparable. The singleton is created on a write.
The protected credentials stay outside the database. A digest of the
controller configuration excluding application keys and tokens associates
scenes, rules and pending commands with the selected mappings. Review
and re-save settings after a mapping change. Rotating only credentials
does not invalidate a rule.

Activity history retains up to 1,000 completed entries for 7, 30 or 90
days. Shortening retention prunes history immediately. The worker clears
expired room and camera readings after 30 seconds, last samples and other polled and
PC signal state after three minutes, and phone transition state after one day.
The device name, scopes and latest check-in time remain until revocation.
The activity log itself
can contain routine and device labels. Existing private backups have a
separate retention period.

## Requests

See [the Home Control schema](schema/home_control.csv) for routes and
fields. Form requests require CSRF and the shared POST budget. Successful
browser changes redirect. Validation errors on the rule editor preserve
the form. Other invalid inputs return 400. Unverified callers receive
403, missing records 404, wrong methods 405, rate limits 429 and database
contention 503. Device forms return 204 or a bounded JSON response. A
listener can send only its approved fields. Output-enabled PCs may poll
for their own fixed actions. Bluetooth relay checks use the dedicated controller node.

## Verification

Run `python scripts/check.py` and `python scripts/repository_check.py`.
Optional browser checks require an installed Playwright and Chromium.
They also exercise [tablet table filters](responsive_layout.md#table-filters)
on a separate temporary server seeded with synthetic records.
Run `python scripts/check_home_browser.py` if Django is installed alongside
Playwright, or give `--django-python` the project environment's Python
executable. The check uses a disposable loopback server and synthetic
data. It blocks external browser requests. The camera checks exercise the
admin form, synthetic labels, live refresh and partial permission withdrawal
on narrow and desktop layouts. Hardware, phone permission,
live service upgrades and native background behavior require separate tests.
