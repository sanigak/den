# Local camera preview

Doc ID `camera_capture`

## Selection

`scripts.camera_capture` is an optional Windows helper for the local
camera window. It needs NumPy and FFmpeg with
[DirectShow support](https://ffmpeg.org/ffmpeg-devices.html#dshow).
It runs separately from the Den web service. Importing the module,
looking up FFmpeg and constructing a camera session start no capture.

`project_root()` normally uses the source project that contains this helper.
For a standalone copy inside `%LOCALAPPDATA%/Den/CameraTools/scripts`, it
locates the existing project at `%OneDrive%/projects/infonet`. This allows
the window to read the same private Den address and find the local FFmpeg
without copying either file. The standalone copy requires an absolute
local OneDrive directory.

`find_ffmpeg()` returns a local executable path. It checks the sibling
`audio_recorder/bin/ffmpeg.exe` first and then FFmpeg on PATH. A missing
executable raises `ValueError`. The helper never reads the recorder's
configuration, logs or recordings.

`devices(exe)` runs FFmpeg's DirectShow listing command. It returns unique
video names in discovery order. Entries marked audio, alternative
device identifiers, ambiguous duplicate names and unsafe selectors are
excluded. The accepted video lines have an input or DirectShow prefix,
a quoted name and a video marker. The listing process has a six-second
timeout and its output is limited to 256 KiB. FFmpeg can exit with a
nonzero status after a successful listing. Failure to launch the tool,
an unusable list or no selectable camera raises `ValueError`.

## Capture

Construct `Camera(exe, name)` with the selected friendly name. Invalid
local executable paths or unsafe names raise `ValueError`. Call
`start()` only following the user's explicit choice to start the
selected camera. It launches a background worker and returns immediately.
The worker repeats discovery and requires an exact match. It never
falls back to a different camera. Each instance can start only once.

The capture input is a single DirectShow video source. FFmpeg maps its
first video stream, drops audio, subtitle and data streams, and produces
two grayscale frames per second. Width is 480 pixels. Height is rounded
from the display aspect ratio. Only binary PGM frames with a maximum
sample value of 255 and height from 1 through 1200 are accepted. FFmpeg's
real-time input buffer setting is 32 MiB. The reader discards the first
two complete frames for warmup. Each subsequent complete frame replaces
the previous result. There is no application queue.

`latest()` returns `None` while waiting for a usable preview or after
shutdown. Otherwise it returns a tuple of a monotonic timestamp in
seconds and a read-only NumPy uint8 array shaped `(height, 480)`. The time
marks receipt of a complete frame in the worker. It does not identify
the sensor's exposure time. Repeated polls may return the same result.
Compare timestamps before processing. The caller controls the lifetime
of any references or copies it retains.

## Shutdown

`error` starts as an empty string. Setup failures in the worker,
unexpected input termination and stalls set a short message and clear
the cached frame. The watchdog allows ten seconds for the first frame
and four seconds between subsequent frames, including warmup. It checks
approximately every 200 ms and kills the local child on timeout.

Call `close()` whenever the preview stops or its window closes. It is
safe to repeat. It clears the preview, signals the worker, terminates
the current child even during a blocking read and waits up to 1.5
seconds for the worker. Normal interpreter exit also invokes cleanup
for an active session. Forced termination can bypass exit handlers.
Create a new session after a failure or shutdown.

The adapter keeps the preview in memory. It does not open a microphone,
save frames, send network traffic, log device output or create startup
tasks. FFmpeg's report environment variable is removed for child
processes. The caller should discard displayed images and release any
cached arrays on shutdown. See the [field contract](schema/camera_capture.csv).

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_camera_capture.py
```

Tests mock discovery and capture operations, including failed launches,
blocked reads, interrupted startup, warmup and malformed frames. An
optional FFmpeg check generates three synthetic video formats, including
one with non-square pixels, and exercises the filter and frame reader. NumPy is
optional for the general suite. The synthetic video check also needs
FFmpeg on PATH. No test opens or enumerates physical cameras. Verify
actual hardware only in an explicitly started local preview.
