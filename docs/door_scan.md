# Shortlist possible door sounds

Doc ID `door_scan`

## Scan

`scripts.door_scan.scan(root, start, end, workers=4)` yields local
measurements for completed recordings in chronological order. An impact
is a short rise and fall in sound level. A door, a dropped object or a
nearby noise can all produce one. The results help a reviewer find
examples. They cannot establish that a door opened or who was home.

Use an absolute local archive directory, increasing local Python datetimes
without timezone information, an interval of up to eight days and 1–8
worker threads. The interval includes the start and excludes the end.
The generator checks its inputs when iteration begins. The
[recorder index](door_index.md#index) supplies intersecting chunks.
The scanner rejects overlapping spans in the selected interval. Coverage
gaps supply no measurements. Keep the [coverage summary](door_index.md#coverage)
alongside the scan when evaluating which times were observed.

The scanner uses NumPy and a local FFmpeg executable on the search path.
It reads one chunk per job and yields the result of `measure` in index order,
even if another job finishes first. Each chunk is analyzed separately.
There is no peak detection across file boundaries or gaps. Invalid scan
parameters, an inaccessible archive index, overlaps or missing FFmpeg
raise `ValueError`.

## Decoding

`decode(chunk, executable=None)` accepts a completed regular local
`.ogg` file of 1 byte to 16 MiB and a declared duration above zero and
at most 600 seconds. It rejects symbolic links and junctions. The caller
can supply the FFmpeg executable for this helper. The scanner uses the
one found on the search path.

FFmpeg reads the first audio stream with the file input protocol, limits
decoding to the declared duration plus two seconds and returns 8 kHz
mono signed 16-bit little-endian PCM through a pipe. The subprocess has a
60-second timeout. A decoder error, empty or odd-sized output, or a decoded
duration differing from the declared length by more than 1.01 seconds
fails validation. Short clips near recorder boundaries may reflect
rounding of the filename times.

`measure(chunk, start, end)` decodes the file and clips the samples to the
requested intersection, rounding the two boundaries to sample indices.
On a decode validation, operating system or subprocess error it returns
only the original chunk start and `error="unreadable"`. Exclude these
chunks from analyzed time. They provide no evidence of quiet.

A successful row contains the clipped start as a local ISO string,
the actual slice duration in seconds, the median and 99th percentile
of frame levels, and the impact list. Add the first field of each impact
in seconds to the clipped start to estimate its local peak time.
This measures the center of the loud frame, which may differ from the
start of a sound.

## Impacts

`impacts(samples)` takes the decoder's one-dimensional sample array and
returns `(peaks, median, p99)`. It measures complete, consecutive
160-sample frames of 20 ms and drops any incomplete final frame from the
calculation. The returned slice duration still includes that remainder.
Fewer than 16 whole frames produce an empty list and two sentinel values
of −100. Otherwise the level summaries are rounded to one decimal place.

Each frame has its mean removed. Its relative level is
`10 * log10((mean(centered_samples ** 2) + 1) / 32768 ** 2)` dB.
This is a digital level without microphone calibration. A peak needs a
level of at least −48 dB, a maximum in the seven frames centered on it,
and a level strictly above the previous frame. It must also meet three
contrast thresholds. Out-of-range frame references use the nearest edge
level.

Each impact is an ordered list of 23 numbers rounded to four decimals.
The [field contract](schema/door_scan.csv) lists all positions individually.
Positions and offsets below are zero-based. Offset zero is the peak frame
and both ends of each offset range are included.

| Position | Measurement |
| --- | --- |
| 0 | Center of peak frame in seconds from slice start |
| 1 | Peak level in dB |
| 2 | Rise above median of offsets −25 through −4, at least 9 dB |
| 3 | Attack above minimum of offsets −5 through −2, at least 9 dB |
| 4 | Decay above median of offsets +6 through +20, at least 3 dB |
| 5–12 | Eight spectral energy features in ascending frequency order |
| 13–22 | Ten surrounding level features in time order |

Spectral features use a Hann window on the centered peak frame and
the squared magnitudes of its real Fourier transform. The bins are
50 Hz apart. Exclude bin zero and sum bins starting at 1, 3, 6, 10,
16, 24, 36 and 52 through the bin before the next start. The final
band includes bin 80. Take the square root of each band sum divided
by the larger of one and the sum of all eight bands.

Each surrounding level feature is the maximum frame level in its
offset range minus the peak level, divided by 40 and clipped to
the interval −1 through 1. Another nearby impact can yield a
positive value. All ten ranges exclude the peak frame itself.

## Private analysis

This is a separate source-tree analysis tool. It does not ship in
the Den service, run a listener, change the recorder, transcribe
speech, contact Den or operate lights. The scanner creates no report
files. Decoded samples are private and scan output includes dates,
times and acoustic features. Keep all analysis and any
[review worksheets](door_review.md) on a private local drive outside
the project and synced folders. Use only agreed material. Reading
cloud placeholders may cause the operating system to fetch them.

An empty-apartment period provides a useful comparison for background
impacts. Count the seconds of successful analysis and inspect gaps.
Impact counts alone give neither a verified door count nor a detector
false-alert rate. Reserve separate, independently labeled material
for [replay evaluation](door_eval.md).

## Verification

This synthetic example exercises the feature layout without reading
an archive or starting FFmpeg.

```python
import numpy as np
from scripts.door_scan import impacts

samples = np.zeros(16000, dtype='<i2')
samples[8000:8160] = (12000 * np.sin(np.arange(160) * np.pi / 4)).astype('<i2')
rows, median, p99 = impacts(samples)
assert len(rows) == 1 and len(rows[0]) == 23
assert rows[0][0] == 1.01 and rows[0][9] > 0.99
```
