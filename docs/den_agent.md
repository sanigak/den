# Den Agent

Doc ID: `den_agent`

## Running

Den Agent lets a Windows PC check in with Home Control. Each optional
listener reports one small piece of information. Approve the scope on the
server and enable the corresponding switch on the PC. The agent has no
command channel, open port, microphone, screen capture or auto-start task.
It runs separately from the Den service and uses the Python standard library.

For the manual controls on Windows, open [Den PC.cmd](../scripts/Den%20PC.cmd)
and follow [the launcher guide](#launcher). To see synthetic examples, run
the commands below from the source root on any platform with Python 3.14.
These commands read no Windows sensors and make no network requests.

```powershell
python -B scripts/den_agent.py
python -B scripts/den_agent.py --battery --disk-free
```

For a real PC, first enroll it in the household's Tailscale network, check
its [device assignment](configuration.md#device-specific-names) and register
the listener in Den Admin. Agree with the PC user on which readings to share.
Use the signed-in user's PowerShell session. The first command below sends
only a heartbeat. The second keeps activity and power reporting on until
Ctrl+C or the session ends. Replace the example origin with the exact Den
HTTPS address, without a trailing slash. Enable only the approved switches.

```powershell
python -B scripts/den_agent.py --origin https://den.example.invalid
python -B scripts/den_agent.py --origin https://den.example.invalid --activity --power --watch
```

Omit `--watch` to report once. To change the selections, stop and restart
the command. To withdraw permission centrally, revoke the listener in Den
Admin. A registration change does not install software or enable a local
switch. The agent never schedules itself.

## Launcher

Double-click **Den PC.cmd** in the scripts folder. Type numbers to toggle
the readings you want. For example, `1 5` selects activity and display.
All switches start off. **P** previews the selected readings on this PC
without contacting Den. For full screen and gaming, switch to the app
within five seconds. **G** opens your private games list. Enter one
executable name per line, like `ExampleGame.exe`, then save it.

For sharing, enable the matching PC scopes in Den Admin. Choose **S** for
one report or **W** for a report every minute. Check the displayed
address and selection before typing **YES**. Empty selections send only
a heartbeat. Press Ctrl+C to stop. Choose **Q** to quit the menu. The
launcher opens a fresh session each time and never installs a task.

Use `--menu` alone for these controls. For direct commands, `--preview`
reads only the selected fields once and prints local JSON. Selecting Den
TV checks only the loopback station. `--den` sends to the private Tailscale
address in `deploy/live-url.txt` and accepts one optional trailing slash.
Only a validated lowercase HTTPS host ending in `.ts.net` is accepted.
The four options `--menu`, `--preview`, `--den` and `--origin` are mutually
exclusive. Direct shares need no further prompt. Add `--quiet` to suppress
one-shot delivery messages and check the exit status. Live modes require
Windows. Keep `pc_signals.py` beside the launcher and agent. Older isolated
camera and sound tools can still use the shared helpers without it.

## Listeners

| Switch | What Den receives |
| --- | --- |
| No switches with an origin | A check-in with no readings |
| `--activity` | `active` or `idle` after five minutes without input in this Windows session |
| `--power` | `ac` or `battery` |
| `--battery` | Remaining charge as a whole percentage when a battery is present |
| `--disk-free` | Free space as a whole percentage of the Windows volume, rounded down |
| `--display` | `on`, `off` or `locked` for this Windows session |
| `--audio` | `playing` or `silent` on the default multimedia output |
| `--fullscreen` | `yes` or `no` for a foreground window filling one monitor |
| `--gaming` | `yes` or `no` for a foreground app on your private list |
| `--den-tv` | `running` or `stopped` for the local Den TV station |

See [PC signals](pc_signals.md) for measurement limits. Reading names,
window titles, executable names, audio and keys never enter the form as
values. Camera, room sound, door events and phone check-ins stay separate.

Activity uses [GetLastInputInfo](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getlastinputinfo)
and the elapsed [Windows tick count](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-gettickcount).
It does not inspect the keys pressed, applications or other sessions. Someone
watching a film can appear idle. Synthetic input can make a PC appear active.
Avoid using the reading to infer who is home.

Power source and battery charge come from the same
[Windows status reading](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-system_power_status).
Each switch controls its own field. Disk usage uses the
[Windows directory](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemwindowsdirectoryw)
to identify the volume. Its path, capacity and files stay on the PC.
Unavailable readings are omitted. The console names missing fields on an
accepted report. A missing battery reading is normal on desktop PCs.

## Door candidates

The optional Python helper `report_door_candidate(origin)` sends one possible
door opening for observation. Its entire form is `door_candidate=1`. It
accepts only the Den origin. There is no audio input, score, transcript,
timestamp or ordinary PC reading in this report. The server can still see
the reporting device and receipt time.

This helper has no CLI switch or startup hook. The recorder and
[in-memory detector](door_stream.md) remain disconnected. Leave live
reporting off until the household agrees, the detector has been tested
locally, the listener has the matching scope in Den Admin and the host
explicitly enables delivery.

A future host should call the helper once from a separate reporting worker
when `poll()` returns a fresh `door_candidate`. Never block capture, recording
or classification on a network request. Drop an event if the worker is busy.
The helper uses the same origin and CSRF checks as PC reports with a
three-second socket timeout. This is a per-operation timeout. It returns
`True` only on HTTP 204. Invalid origins, rejections, malformed replies and
transport failures return `False` without a retry or queue. A lost reply
can follow successful delivery, so discard the event even on failure.

## Camera

The separate [camera window](camera_listener.md) uses
`report_camera(origin, fields, fresh)` to deliver only selected labels.
The form contains relative brightness, desk occupancy or both. Any other
key or unrecognized value fails before a request. After the CSRF exchange
the helper calls `fresh()` before posting. A false result discards that
sample. Each socket operation has a three-second timeout. The helper
returns true only on HTTP 204. Den Agent never starts a camera on its own.
See [camera permissions](home_control.md#camera-readings).

## Room activity

The separate [temporary room check](room_activity.md#listener) can call
`report_room_activity(origin, state)` with active or quiet. Only the
room_activity field is sent. The helper returns True only for HTTP 204.
It rejects unsupported states and never retries failed reports. Start the
test explicitly from the recorder computer. Running Den Agent alone cannot
start this check.

## Room and camera permissions

Enable only the desired fields on the reporting computer and in Den
Admin. Sharing a room or camera label permits a current reading.
Two additional server permissions are independent of that choice and
of each other. **Sensor history** (`sensor_history`) records changes in
the timeline. **Context rules** (`context_rules`) lets routines use fresh
labels as conditions. Neither setting starts a sensor or changes the
report payload. Local diagnostics contain no labels regardless of these
settings.

## Delivery

The client accepts the exact lowercase Den HTTPS origin on the standard
port. The sole HTTP exception is an explicit `http://127.0.0.1:<port>` for
isolated development. Ports range from 1024 through 65535. A live switch
reads actual sensors even when reporting to loopback. Keep testing synthetic
using the offline examples and automated checks below. Never use the LAN
listener, credentials in URLs or an untrusted origin.

Each check-in first requests a CSRF token from `GET /control/listener/`.
After a valid reply `_post(origin, collect, timeout)` calls the field
collector, then posts one form to the same path with the origin, referrer,
CSRF token and matching cookie. It returns the submitted fields on success.
The client provides no device name, account, machine ID or timestamp.
Den identifies the reporting PC through the verified connection. The
client never follows redirects or accepts an instruction from a reply.

HTTP 204 confirms acceptance. A 400 indicates a malformed report or a
field outside the device's approved scopes. A 403 can indicate missing
enrollment, stale identity or failed CSRF verification. Check listener
permissions and the Tailscale connection before restarting. A watch waits
60 seconds between attempts, including after HTTP 429, server errors and
connection failures. Each report counts against the shared
[write budget](security.md#persistent-state). Failed samples are never queued
or replayed. Other rejections and invalid token replies stop the watch.
One-shot failures exit with code 1. CLI errors use code 2. Ctrl+C and
successful reports return 0. See [the contract](schema/den_agent.csv).

Two shared client helpers accept an existing connection to a validated
origin. `csrf_headers(client, origin, route, *, validate=None)` fetches the token at a fixed
route and returns form headers. When supplied, `validate` checks the full
GET reply after token validation. The [output client](den_output.md) uses
this to check approved scopes and selects its own diagnostics file through
`_diagnostics(quiet, output=True)`. `read_json(response, max_bytes=4096)`
returns a JSON object and rejects duplicate keys at every level. Both
helpers raise `Rejected(status)` for responses other than 200 and
`ValueError` for invalid contents.

## Diagnostics

The Windows PC menu, local preview and live delivery commands write a
private DEBUG log at `%LOCALAPPDATA%\Den\Logs\pc.log` with three backups
of up to 1 MiB each. It includes local timestamps, selected channel count,
individual channel names, probe time, availability, error types, request
stage, status codes and retry timing. It excludes readings, addresses,
paths, software names, response bodies, credentials and exception messages.
Explicit room reports use `room.log` and camera reports use `camera.log`
in the same folder. Each rotates separately at 1 MiB with three backups.
Only valid attempts to share initialize these logs. They include the
CSRF and submission stages, elapsed milliseconds, HTTP responses, error
types and camera drops when the freshness check fails. A dropped sample
does not reach the POST. Running a local preview or importing the helpers
cannot start a sensor log. Older installed clients may lack these logs.

To match a request with server diagnostics, look for `trace=` in the
corresponding GET or POST entry. PC, sensor and output logs include this
server request reference only for a single `X-Den-Trace` response header
with exactly twelve lowercase hexadecimal characters. Older servers can
omit it. Other response headers, labels and request bodies stay out of
the logs.

Quiet mode still logs. A missing or unwritable log folder leaves sharing
and preview available. The synthetic demo and separate imported clients
do not initialize a PC log. Treat even availability times as private.

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_den_agent.py
python -B -m unittest discover -s scripts -p test_pc_signals.py
```

Tests simulate Windows readings, session timer wraparound, unavailable
hardware, request headers, origin validation, listener permissions, failed
connections, isolated candidate reports and rejection handling. They use
fake clients and synthetic readings. They do not certify a physical PC or
an installed Den service.
