# In-memory door detector

Doc ID: `door_stream`

## Adapter

`scripts/door_stream.py` is an optional Python library for testing an
existing stream of 48 kHz mono signed 16-bit PCM. It is disconnected from
the recorder, Den and the lights. It never opens a device, reads a file,
transcribes speech, stores an event history or makes a network request.
Importing it starts no worker.

Provide two lists of one-second sample buffers already in memory, one for
door openings and one for confusing sounds. Use at least one and at most
50 examples per list. Only [Door Lab feature vectors](door_lab.md#features)
are retained as templates. Keep the original samples, vectors and working
buffers private to the source process.

This example illustrates calls from a host that already has a stream of
synthetic blocks and labeled templates. It counts possible openings locally.

```python
from scripts.door_stream import DoorStream

stream = DoorStream(door_examples, other_examples)
candidates = 0
try:
    stream.resume()
    for samples, captured_at, gap in synthetic_blocks:
        stream.offer(samples, captured_at, gap=gap)
        if stream.poll() == 'door_candidate':
            candidates += 1
finally:
    stream.close()
```

Detection runs asynchronously. A caller can poll independently while the
source is running. A fast offline loop can overflow the single waiting
window. Use [Door Lab](door_lab.md) to score a fixed set of test examples.
For a continuous set of labeled blocks use [offline replay](door_eval.md).

## Timing

The existing recorder already copies microphone blocks into a queue for
encoding. A future integration could pass the same blocks to `offer` after
dequeueing them, before splitting them at file boundaries. Keep the recorder
independent of detection. A rejected block must never interrupt the original
write. There is no need for a second microphone stream or access to archives.

For this to work, the source must carry a monotonic end timestamp in seconds
and a gap indicator with each block from capture through the queue. Using
the time of dequeue would hide stale audio. Pass `gap=True` after an overflow
or a known interruption. Pause on source pause, sleep or loss of input.
Resume only after capture is explicitly active again. Close on shutdown.

The library accepts contiguous signed int16 vectors and single-column
buffers on little-endian hosts. Each block can contain 1–12,000 frames
(up to 250 ms). A rolling one-second window advances by 250 ms. Memory
is limited to a rolling buffer, one waiting window and the worker's
current analysis. The caller performs a bounded copy under a short lock
and never waits for classification or queue space.

The adapter rejects future or non-increasing timestamps, samples over
500 ms old and deviations over 75 ms from the duration of the incoming
block. These checks cannot detect every dropped frame. Known gaps, bad
blocks and queue overflow clear accumulated audio and pending results.
Pause does the same and prevents older work from emitting a candidate.
A worker failure disables the stream. A new instance is needed to retry.

## Detector

The worker and offline replay share the internal `_Detector`. Its
`append(samples)` returns a frame count and optionally a complete window
with the number of trailing frames. `matches(window)` scores its content.
`edge(matched, end)` applies the transition and cooldown rules at the
window end time in seconds. `reset()` discards the buffer and match state
while retaining the last event time. Each stream or replay owns its own
detector. Only the worker uses a background thread and real-time deadlines.

## Interpreting candidates

The worker ignores windows spanning fewer than 256 sample units between
their minimum and maximum. It requires a distance of at most 0.4 to a
door template and applies Door Lab's separation test with a default margin
of 0.2. These are experimental thresholds. The output represents a possible
door sound and carries no identity, location, transcript or audio.

Only a transition into a matching window can produce a candidate. The
detector applies a five-second cooldown, including across brief pauses.
`poll()` consumes each candidate once. Results older than 500 ms from
the window end are discarded. See [the contract](schema/door_stream.csv).

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_door_stream.py
```

The tests use only synthetic tones, decaying pulses and simulated timing.
They exercise variable blocks, invalid inputs, stale samples, skipped
windows, pauses, cooldowns, slow classification and fail-closed behavior.
They do not measure household accuracy or real recorder performance.

Before any real use, get household agreement and check that the original
recorder remains reliable under load. Reserve independent examples from
different days and include nearby doors, voices, television and kitchen
noise. In an observation-only trial, measure missed openings, false alerts
per hour and detection delay. Keep the detector separate from actions until
those results are understood. A sound alone cannot establish who arrived.
