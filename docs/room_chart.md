# Offline room activity report

Doc ID `room_chart`

## Report

`scripts.room_chart.render(title, summary, series)` returns a complete HTML
document as text. Pass a title, a list of short observations and a nonempty
list of panels. Write the returned text as UTF-8 in a private local folder.
Rendering uses only the Python standard library. It neither writes a file
nor reads the recorder archive, and it never contacts the Den service.

Each panel is a dictionary with exactly four fields.

* `title` identifies the window.
* `note` is a brief description or an empty string.
* `start` is the recorder's local timestamp in `YYYY-MM-DDTHH:MM:SS` format.
* `minutes` is a list of up to 1,440 consecutive minute readings.

The first minute begins at `start`. Each value is the number of active
seconds from 0 through 60. Supply `None` when a minute is missing or
incomplete. Zero indicates a fully observed minute with no detected
activity. The active percentage divides the total active seconds by the
duration of all fully observed minutes, rounded to one decimal place.
An entirely missing window displays “No observations.” Long series need
separate panels. See the [schema](schema/room_chart.csv) for input limits.
Invalid fields or extra keys raise `ValueError`.

## Reading the chart

Green bars show detected seconds on a fixed 0–60 second axis. Hatched
segments mark missing readings. Tap, drag or point at the chart to inspect
the highlighted minute. The readout includes its date and local time.
Left and right arrows or the two buttons move by one minute. Home and
End select the first and last minute. Page Up advances one hour and
Page Down goes back one hour. For windows longer than an hour, select
**Zoom to 1 hr** for detail, then **Full timeline** to return. Each panel
keeps its own selection.

Time labels use naive local clock arithmetic and preserve the recorder's
time zone when opened elsewhere. Split observations at clock changes.
Check [archive coverage](door_index.md) and decoded audio duration before
preparing minute counts. Sound activity alone cannot establish occupancy,
identify individuals or confirm that the door opened.

## Privacy

The self-contained page embeds only supplied text, local timestamps and
minute counts along with its layout and chart code. It includes no audio.
Labels are escaped. A restrictive content security policy permits only the
bundled script and stylesheet by hash. The page makes no network requests.
Store the report privately since times and notes can reveal household
routines. Keep all raw audio, identities and filenames out of labels.

## Verification

Run the standard library tests. The separate optional browser check
requires Playwright and Chromium locally.

```powershell
python -B -m unittest discover -s scripts -p test_room_chart.py
python -B scripts/test_room_chart.py --browser
```

Tests use synthetic minute counts only. They verify coverage percentages,
input rejection, escaping and policy hashes. Browser checks exercise
keyboard, mouse and touch navigation, zoom, time zone independence,
midnight, multiple panels and four viewport widths with network blocked.
