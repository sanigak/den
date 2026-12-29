# Living room sound

Doc ID `room_activity`

## Listener

This optional Windows check reads the existing local recorder. Run it only
on the machine doing the recording. A synced copy may be minutes old. It
opens no microphone and makes no changes to recordings or startup settings.
Use Python 3.14 with NumPy and the existing recorder's bundled FFmpeg.
The web service needs neither package for this feature.

1. Enroll the verified laptop for **Room activity** under
   [Den Admin → Listeners](home_control.md#room-activity).
2. With the recorder and Tailscale running, double-click
   `scripts/Test Room Sound.cmd` on that laptop. The window stays open
   after the two-minute test so you can check the results. Ctrl+C stops early.
3. Watch the listener in Den Admin. Try twenty seconds of quiet, twenty
   seconds of ordinary conversation near the recorder, then quiet again.
   Allow for the fifteen-second window and the five-second page refresh.
4. Check that the reading expires thirty seconds after the last report.
   Revoke the listener in Admin when you want to remove permission.

The launcher runs `python -B scripts/room_listener.py --test-den`. It reads
the existing private `deploy/live-url.txt`, checks for a Tailscale HTTPS
origin and sets a two-minute limit. Keep that file private. With neither
`--test-den` nor `--origin`, the Python script prints local results only.
An explicit origin follows the [agent rules](den_agent.md#delivery).
The [schema](schema/room_activity.csv) covers arguments and limits.

`growing` requires a single recent in-progress Ogg in the matching daily
folder. `audio` reads a bounded snapshot, closes it and passes the bytes
to the recorder's decoder through a pipe. `recent` uses the latest fifteen
complete seconds. Near a file boundary it can take the missing prefix from
one contiguous completed file whose decoded duration agrees within 0.55
seconds. Timestamps come from local filenames and decoded length. Treat them
as approximate. The latest whole second must end within eight seconds of
the laptop clock. Unavailable, ambiguous, late or undecodable input means
waiting. Old or repeated data never advances the reading.

`watch` checks again after about three seconds. It reports the first valid
state, transitions and fresh updates at least ten seconds apart for an
unchanged state. A failed delivery prints “delivery unconfirmed” and
discards that sample. The [agent](den_agent.md) sends only a single
`room_activity` form value. Audio, levels and timestamps stay on the
laptop. No speech recognition runs. Den displays the latest reading to
admins. This signal cannot change phone state or start a routine on its own.
Separate [permissions](home_control.md#permissions) allow timeline changes
and routine conditions. It is independent of the [door experiment](door_lab.md).

## Levels

`levels` splits each complete second of mono 8 kHz signed 16-bit samples
into fifty 20 ms frames. Subtract the frame mean, then compute
`10 log10((mean square + 1) / 32768²)` in dBFS. Four ordered levels
and the mean absolute change between neighboring frames form each row.

`classify` checks the 45th quietest frame of each second. It needs at
least six frames at or above −34 dBFS in at least six of the last fifteen
seconds. Those seconds can be spread across the window. An isolated thump
does not qualify. The first fourteen results and any window containing
a missing loudness value remain unknown. A reading describes sound near
this microphone at its current gain. Recheck thresholds after moving the
recorder or changing gain. A quiet person may go undetected. A television,
music or noises from next door may qualify. Never infer identity, an exact
door event or an empty room from these readings.

## Archive

Use `scripts.room_activity.timeline(root, start, end, workers=4)` with an
absolute path to the recorder's recordings directory, naive local wall
times on whole seconds and FFmpeg on PATH. The [index](door_index.md)
finds completed files. Overlaps reject the interval. Each worker invokes
[decode](door_scan.md) and clips to the requested interval. The function
returns the level matrix and a count of failed file decodes. Missing or
failed seconds remain NaN. Check coverage and that count before comparing
time periods. Keep derived data and charts private and outside the project.

For a [minute chart](room_chart.md), take fourteen extra seconds before
the requested start if available, then apply `minutes(classify(rows)[14:])`.
Pass an integral number of minutes. A minute with any unknown decision
is missing. A valid count includes the time the rolling rule stayed active,
which may extend past the end of a sound.

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_room_sound.py
```

Tests use synthetic samples, a fake sender and temporary paths. NumPy is
optional for the general suite. With FFmpeg on PATH a separate case checks
real Opus encoding and a truncated open file. Live laptop behavior requires
the manual test above.
