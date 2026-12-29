"""DOC: home_playback#playback"""
import re
from time import monotonic, sleep

from .home_assistant import HomeAssistantError


WRITE_INTERVAL = 1 / 8
POLL_INTERVAL = 0.2
_KEY = re.compile('[a-z][a-z0-9_-]{0,31}')
_RGB = re.compile('#[0-9a-fA-F]{6}')


class _Cancelled(Exception):
    pass


def _valid_look(color, brightness):
    return (type(brightness) is int and 1 <= brightness <= 100
            and (color is None or type(color) is int and 2000 <= color <= 6500
                 or isinstance(color, str) and _RGB.fullmatch(color) and color != '#000000'))


def apply(client, key, color, brightness, duration=0):
    if not _valid_look(color, brightness) or type(duration) is not int or not 0 <= duration <= 30000:
        raise HomeAssistantError('Invalid light setting.')
    if isinstance(color, str):
        client.set_rgb(key, color, brightness, duration=duration)
    else:
        client.set_look(key, on=True, brightness=brightness, kelvin=color, duration=duration)


def _validate(keys, frames):
    if (not isinstance(keys, (list, tuple)) or not 1 <= len(keys) <= 8
            or any(not isinstance(key, str) or not _KEY.fullmatch(key) for key in keys)
            or len(set(keys)) != len(keys)
            or not isinstance(frames, (list, tuple)) or not 1 <= len(frames) <= 24):
        raise ValueError()
    total = 0
    for hold, fade, looks in frames:
        if (type(hold) is not int or not 1000 <= hold <= 36000
                or type(fade) is not int or not 0 <= fade <= min(hold, 30000)
                or not isinstance(looks, (list, tuple)) or len(looks) != len(keys)
                or not all(_valid_look(color, level) for color, level in looks)):
            raise ValueError()
        total += hold
    if total > 36000:
        raise ValueError()


def _wait(until, deadline, cancelled):
    while True:
        if cancelled():
            raise _Cancelled()
        now = monotonic()
        if now >= deadline:
            raise TimeoutError()
        if now >= until:
            return
        sleep(min(until - now, deadline - now, POLL_INTERVAL))


# DOC: home_playback#restoration
def play(client, keys, frames, cancelled):
    snapshots = {}
    touched = {}
    next_write = 0
    try:
        _validate(keys, frames)
        budget = monotonic() + 50
        deadline = budget - 0.5 * (len(keys) + 1)
        for index, key in enumerate(keys):
            _wait(0, deadline, cancelled)
            saved = client.read_look(key)
            if saved['xy'] is None and saved['kelvin'] is None and any(
                    looks[index][0] is not None for _, _, looks in frames):
                raise HomeAssistantError('Light has no restorable color.')
            snapshots[key] = saved

        ready = dict.fromkeys(keys, 0)
        for hold, fade, looks in frames:
            for key, (color, level) in zip(keys, looks, strict=True):
                _wait(max(next_write, ready[key]), deadline, cancelled)
                # A failed request can still have reached the bridge.
                touched[key] = snapshots[key]
                started = monotonic()
                next_write = started + WRITE_INTERVAL
                apply(client, key, color, level, fade)
                finished = monotonic()
                ready[key] = finished + hold / 1000
                # Reserve one final write plus a restore per lamp at the slowest observed rate.
                deadline = min(deadline, budget - (len(keys) + 1) * (finished - started))
        _wait(max(ready.values()), deadline, cancelled)
        result = 'sent'
    except _Cancelled:
        result = 'cancelled'
    except Exception:
        result = 'partial' if touched else 'failed'
    finally:
        for key, snapshot in touched.items():
            try:
                remaining = next_write - monotonic()
                if remaining > 0:
                    sleep(remaining)
                next_write = monotonic() + WRITE_INTERVAL
                client.set_look(key, **snapshot, duration=0)
            except Exception:
                result = 'partial'
    return result
