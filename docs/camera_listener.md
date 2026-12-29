# Den Camera

Doc ID `camera_listener`

## Running

This optional Windows tool estimates relative light and whether a desk
looks like a seated or empty example. It runs separately on each PC. Den
Admin can display two labels. Local sharing starts on the PC. Separate
[permissions](home_control.md#permissions) enable timeline changes or
routine conditions. Local launch requires Python 3.14, Tk,
NumPy and [FFmpeg with DirectShow](camera_capture.md). These stay outside
the web service. No microphone, browser camera permission, face recognition
or auto-start task is involved.

1. In **Den Admin → Listeners**, [grant camera permissions](home_control.md#camera-readings)
   on a verified PC. Grant either or both. Existing sound permissions are independent.
   The local preview also works without a network connection or enrollment.
2. On that PC, open **Den Camera** in Start if installed, or double-click
   `scripts/Den Camera.cmd`. The launcher starts
   `python -B scripts/camera_listener.py`. Opening the window lists available
   cameras and leaves them off. Choose one by name and set a duration.
3. Select **Start preview**. Check the Wall and Desk boxes. Anyone visible
   on that PC's screen could see this grayscale preview. Keep the device
   users informed and the window in view.
4. Teach the desk examples below. Light can work immediately. When ready,
   check the desired labels and choose **Share with Den**. Only the
   selected labels can be sent. Changing a checkbox stops sharing until
   the button is pressed again.
5. **Stop sharing** leaves the local preview active. **Stop camera**, Esc,
   closing the window and the session time limit stop capture too. A
   previously accepted reading can remain on the admin page for 30 seconds.
   Removing a permission centrally blocks delivery. It cannot turn off the
   local camera. Stop the preview on the PC as well.

A standalone copy uses the same six files under
`%LOCALAPPDATA%/Den/CameraTools/scripts`. Copy the launcher, `den_agent.py`,
`camera_listener.py`, `camera_window.py`, `desk_sensor.py` and
`camera_capture.py` together and verify their contents against the source
release. This copy reads the existing private address and finds FFmpeg
using [project_root](camera_capture.md#selection). It works independently of
source sync. Update all six files together after client changes.
An optional per-user Start menu shortcut targets the command file with
its scripts directory as the working directory. Removing that shortcut
does not revoke listener permissions or delete local calibration.

## Window

The Python window uses Tk on the main thread and runs discovery,
capture and delivery on separate workers. Discovery lists video devices
only. Each session starts local, lasts 15 minutes by default and ends on
a camera error or a gap of at least two seconds after the first reading.
The [capture watchdog](camera_capture.md#capture) limits startup waits.
The window uses only the latest frame. It clears the preview, local
readings, pending samples and sharing state on stop.

Select **Wall** or **Desk** and drag a rectangle inside the preview. The
gold wall box should contain an evenly lit patch with no lamp or screen.
The green desk box should include a chair and the part of a seated person
that differs most from the empty view. Exclude walkways and temporary
objects where possible. Camera names containing “integrated” start with
the laptop layout. Other cameras start with the desktop layout. Check both
boxes on each PC before collecting examples.

## Calibration

- Choose **Empty chair** and step out of the picture. The seven-second
  countdown gives you time to move. Keep the chair in its usual place.
- Sit normally and choose **Seated**. After three seconds, sampling starts.
  Use the same lighting as the empty example. Each lesson needs eight
  recent, stable frames, about four seconds at two frames per second.
  A moving example can fail. Cancel returns to the existing setup.
- Optionally teach **Dark room** and **Bright room** by setting the room
  to each desired level first. Each uses a two-second countdown. Both are
  required before the custom brightness scale takes effect. Changing the
  lighting is manual. A camera with automatic exposure can compensate for
  a lighting change so much that the two examples look too similar.
- After unpacking boxes, moving the chair or changing the camera angle,
  check the preview. Use **Reset** next to Desk and repeat both examples.
  Redrawing the desk box clears the desk references. Moving the wall box
  clears both pairs because the desk comparison also uses wall brightness.
  The light reset restores the default light scale. If you move the
  entire camera, check both boxes and redo both sets of examples.

Teaching or editing the setup stops sharing. Re-enable it after checking
the labels. Light is an image brightness estimate on a 0–100 scale.
Desk compares against the two examples, requiring three consecutive
matches. “Uncertain” can mean different lighting, obstruction or an
unfamiliar view. “Looks clear” describes only the selected area. Clothing,
boxes or a shifted chair can cause false matches. The detector does not
identify anyone, infer household presence or silently learn new examples.
See [measurement and thresholds](desk_sensor.md).

## Profiles

Each Windows user has a local file per camera friendly name under
`%LOCALAPPDATA%/Den/Camera`. The filename is a digest prefix. The file
holds only normalized box bounds, frame size and [numeric calibration](desk_sensor.md).
It never contains pixels, camera names, timestamps, addresses, credentials
or a sharing preference. Saving uses a temporary file and replacement
in the same directory. A failed save leaves the change in memory only.
Invalid or oversized profiles fall back to defaults with a warning.
Changed resolution discards the calibration for this session. Camera
names can be reused by replacement devices. Check the view after any
hardware change. Keep calibration files private.

## Delivery

The window reads the private Tailscale HTTPS address from
`deploy/live-url.txt` only when sharing begins. Use the existing
[Den Agent origin checks](den_agent.md#delivery). A daemon worker calls
[report_camera](den_agent.md#camera) for each eligible sample. The worker
drops repeats and skips busy intervals. An unchanged label combination
is eligible after ten seconds, a transition after five. Failure never
queues an old reading. The worker rechecks freshness and local permission
after the CSRF handshake. An already submitted report can still arrive
after stopping. The display clears on expiry or loss of contact.

## Verification

```powershell
python -B -m unittest scripts.test_camera_capture scripts.test_desk_sensor scripts.test_camera_listener
python -B scripts/check_camera_window.py
```

The first set uses synthetic frames and temporary profiles. The second
check needs a graphical Windows session with Tk. It uses a transparent
test window, simulated camera and fake sender. Neither check opens a
physical camera or contacts Den. The general test suite skips optional
NumPy tests in the web-only environment.

For an explicitly requested physical check, pass `--check "Camera name"`
with the exact selected device. The one-shot check ignores saved profiles,
uses default regions and opens the device for up to twelve seconds. A
successful run needs at least four fresh frames and closes the camera
before printing the labels. The desk label should say `calibrate`.
Adding `--test-den` sends one report to the private Den host. Use only
when both permissions are granted. Running without either switch opens
the normal camera-off window. See [the schema](schema/camera_listener.csv).
