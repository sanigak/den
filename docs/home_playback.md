# Lighting effects

Doc ID `home_playback`

## Playback

The [Home Control worker](home_control.md#worker) sends a short sequence of
colors and brightness settings to individual [Hue lights](bridge.md#adapter).
The worker owns delivery. The browser can leave the page without interrupting
the sequence. A Stop request ends further effect steps once the worker sees it.

`play(client, keys, frames, cancelled)` takes one to eight distinct selected
light keys in order. It checks all frames before reading any lights. Each
frame consists of a hold time, a fade time and a list of color and brightness
pairs in that same light order. Times are in milliseconds. The hold includes
the fade. A zero fade makes a step change. Use at least one second between
changes on a lamp. There are at most 24 frames and 36 seconds of requested
holds. See [the contract](schema/home_playback.csv).

`apply(client, key, color, brightness, duration=0)` sends a single setting
and turns the lamp on. A six-digit RGB string selects color. A Kelvin integer
selects white temperature. A null color preserves the current hue. Use a
separate power command to switch off. Invalid levels, colors and transition
times raise `HomeAssistantError`. Callers making their own batches of static
changes are responsible for pacing.

Playback starts writes sequentially at least 125 milliseconds apart. Each
lamp gets the full requested hold after its write succeeds. Slow requests
stretch playback. The worker checks `cancelled()` before each snapshot and
effect write and at intervals of up to 200 milliseconds during waits. A
blocking request must return before the worker can react.

## Restoration

All selected lamps must return a [restorable state](bridge.md#adapter)
before the first change. A lamp with no observed color or temperature can
participate in brightness-only effects. Snapshots stay in memory. A lamp
can turn on during a pattern even when originally off.

On normal completion, cancellation, graceful shutdown or an error, the
worker sends each touched lamp its starting power, level and color or white
temperature once. It includes a lamp whose request failed because its write
may still have reached the Bridge. No effect commands are replayed. Failure
to restore one lamp does not prevent attempts on the others.

Playback targets a 50-second budget from the first read. It reserves the
time for another write and one restoration per lamp, using at least half a
second per request or the slowest completed effect write, whichever is
longer. It stops sending effect steps when this budget runs low. It always
attempts cleanup. Slow connections or timeouts can extend this estimate.
Power loss or forced process termination can interrupt cleanup. An unrelated
Hue app change made during playback can be overwritten during restoration.

The worker records a result without Bridge details.

| Result | Meaning |
| --- | --- |
| `sent` | The Bridge accepted the sequence and restoration commands. |
| `cancelled` | The stop check ended playback and any necessary restoration requests succeeded. |
| `failed` | Validation, a snapshot or a preflight check failed before any effect write. |
| `partial` | Delivery is uncertain, time ran out after a write, or restoration failed. Check the lamps. |

## Verification

Run `python -B -m unittest infonet.myapp.test_home_playback` from the source
root. The tests use only an in-memory Bridge and simulated time. They cover
request ordering, pacing, validation, cancellation, failures and cleanup.
They do not exercise physical lamps.
