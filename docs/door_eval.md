# Replay a continuous door sound test

Doc ID `door_eval`

## Example

Run the built-in example from the project root. It generates all signals
in memory. The commands use no recordings, microphone, network or Den service.

```powershell
python -B scripts/door_eval.py
python -B scripts/door_eval.py --margin 1
```

The 18-second sequence uses 20 ms blocks. It contains three labeled
openings, a sustained tone and a similar impact labeled as background.
At the default margin of 0.2, the detector catches two openings, misses
the second during cooldown, and raises one false alert on the final impact.
The rate of 200 false alerts per hour extrapolates that single false
alert across an hour. It illustrates why the raw count and observation
time matter. The maximum margin of 1 suppresses every candidate.

The example checks the scoring method. It gives no estimate of household
accuracy. Use separate calibration and evaluation sessions. A threshold
chosen using one set of labels needs a new, independent test.

## Replay

`evaluate(door, other, blocks, openings, *, margin=0.2)` accepts in-memory
templates and a continuous iterable of labeled test blocks. Use independent
one-second [template examples](door_stream.md#adapter) and separate test
audio. Do not reuse a training event or any trimmed copy for testing.
The function accepts samples directly and performs no file I/O.

```python
from scripts.door_eval import evaluate

report = evaluate(door_examples, other_examples, test_blocks, opening_frames)
```

Use contiguous blocks of 1–12,000 mono signed int16 frames at 48 kHz.
Mark each opening by its first frame, counting from zero at the start of
the sequence. For example, 60,000 marks 1.25 seconds. Supply strictly
increasing integer labels in a list or tuple. An empty list measures a
background-only session. Include at least one second of audio and at least
one full second from the final onset. Run each uninterrupted sequence
separately. Joining across gaps alters both cooldown and latency.

The virtual clock advances by each block's frame count. Replay runs
the [shared detector](door_stream.md#detector) synchronously, preserving
overlap, transition detection and cooldown. It never sleeps. It cannot
simulate worker overload, queue delays, lost frames or actual recording
impact. Measure those separately before considering a live integration.

## Scoring

Each candidate matches the earliest unmatched onset inside its one-second
analysis window, including the start frame and excluding the end. This
prevents an earlier window from claiming a later sound in the same capture
block. Each candidate and label count at most once. A coincidence in the
same window can still count as a hit even if another noise caused it.

Unmatched openings are misses. Unmatched candidates are false alerts.
The hourly rate divides false alerts by the entire sequence duration in
hours. Latency runs from the onset to the end of the block that supplied
the complete window. It includes block timing and excludes processing,
polling, network and lighting delay. Mean and maximum latency are null
when there were no hits. The [result](schema/door_eval.csv) contains
aggregate counts and timing only. Invalid input raises a validation error
without a partial report.

## Verification

```powershell
python -B -m unittest discover -s scripts -p "test_door*.py"
```

Synthetic tests cover overlapping labels, capture blocks crossing window
boundaries, no detections, cooldown expiry and malformed or incomplete input.
