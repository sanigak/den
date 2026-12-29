"""DOC: door_stream#adapter"""
from array import array
import math
import sys
from threading import Condition, Thread
from time import monotonic

if __package__:
    from .door_lab import MAX_EXAMPLES, features, is_door
else:
    from door_lab import MAX_EXAMPLES, features, is_door


RATE = 48000
WINDOW_BYTES = RATE * 2
HOP_BYTES = WINDOW_BYTES // 4
MAX_AGE = 0.5
MAX_DRIFT = 0.075
COOLDOWN = 5.


def _pcm(samples):
    view = memoryview(samples)
    if (sys.byteorder != 'little' or view.format not in ('h', '<h', '=h', '@h')
            or not view.c_contiguous or view.itemsize != 2 or view.ndim not in (1, 2)
            or (view.ndim == 2 and view.shape[1] != 1)):
        raise ValueError('Expected contiguous mono int16 samples.')
    return view.cast('B')


def _templates(examples):
    if not isinstance(examples, (tuple, list)) or not 1 <= len(examples) <= MAX_EXAMPLES:
        raise ValueError('Supply 1–50 examples per label.')
    vectors = []
    for example in examples:
        view = _pcm(example)
        if len(view) != WINDOW_BYTES:
            raise ValueError('Each template must contain one second at 48 kHz.')
        vectors.append(features(array('h', view.tobytes()), RATE))
    return vectors


# DOC: door_stream#detector
class _Detector:
    def __init__(self, door, other, *, margin=0.2):
        if not 0 <= margin <= 1:
            raise ValueError('Use a margin between zero and one.')
        self._templates = {'door': _templates(door), 'other': _templates(other)}
        self._margin = margin
        self.last_event = -math.inf
        self.buffer = bytearray()
        self.reset()

    def reset(self):
        self.buffer.clear()
        self.matched = False

    def append(self, samples):
        pcm = _pcm(samples)
        if not 0 < len(pcm) <= HOP_BYTES:
            raise ValueError('Use 1–12000 mono frames per block.')
        self.buffer.extend(pcm)
        ready = None
        if len(self.buffer) >= WINDOW_BYTES:
            extra_frames = (len(self.buffer) - WINDOW_BYTES) // 2
            ready = (extra_frames, bytes(self.buffer[:WINDOW_BYTES]))
            del self.buffer[:HOP_BYTES]
        return len(pcm) // 2, ready

    def matches(self, window):
        samples = array('h', window)
        if max(samples) - min(samples) < 256:
            return False
        vector = features(samples, RATE)
        return (min(math.dist(vector, v) for v in self._templates['door']) <= 0.4
                and is_door(vector, self._templates, self._margin))

    def edge(self, matched, end):
        emit = matched and not self.matched and end - self.last_event >= COOLDOWN
        self.matched = matched
        if emit:
            self.last_event = end
        return emit


class DoorStream:
    def __init__(self, door, other, *, margin=0.2):
        self._detector = _Detector(door, other, margin=margin)
        self._lock = Condition()
        self._worker = None
        self._closed = False
        self._running = False
        self._epoch = 0
        self._reset()

    def _reset(self):
        self._epoch += 1
        self._detector.reset()
        self._last_block = self._pending = self._candidate = None

    def resume(self):
        with self._lock:
            if self._closed:
                raise RuntimeError('Door detector is closed.')
            if self._worker is None:
                worker = Thread(target=self._run, name='door-candidate', daemon=True)
                worker.start()
                self._worker = worker
            self._running = True

    def pause(self):
        with self._lock:
            self._running = False
            self._reset()
            self._lock.notify()

    def close(self):
        with self._lock:
            self._closed = True
            self.pause()
        if self._worker:
            self._worker.join(timeout=1)

    # DOC: door_stream#timing
    def offer(self, samples, captured_at, *, gap=False):
        with self._lock:
            if not self._running:
                return False
            try:
                if (gap or type(captured_at) not in (int, float)
                        or not 0 <= monotonic() - captured_at <= MAX_AGE):
                    raise ValueError
                frames, ready = self._detector.append(samples)
                if self._last_block is not None:
                    elapsed = captured_at - self._last_block
                    if elapsed <= 0 or abs(elapsed - frames / RATE) > MAX_DRIFT:
                        raise ValueError
            except (BufferError, TypeError, ValueError, OverflowError):
                self._reset()
                return False
            self._last_block = captured_at
            if ready is not None:
                if self._pending is not None:
                    self._reset()
                    return False
                extra_frames, window = ready
                self._pending = (self._epoch, captured_at - extra_frames / RATE, window)
            self._lock.notify()
            return True

    def poll(self):
        with self._lock:
            candidate, self._candidate = self._candidate, None
            if candidate is not None and 0 <= monotonic() - candidate <= MAX_AGE:
                return 'door_candidate'
            return None

    def _run(self):
        while True:
            with self._lock:
                while self._pending is None and not self._closed:
                    if self._last_block is not None and monotonic() - self._last_block >= MAX_AGE:
                        self._reset()
                    self._lock.wait(None if self._last_block is None else MAX_AGE)
                if self._closed:
                    return
                epoch, end, window = self._pending
                self._pending = None
            try:
                matched = self._detector.matches(window)
            except Exception:
                # Disable detection without disrupting the source or logging input.
                with self._lock:
                    self._closed = True
                    self.pause()
                return
            finally:
                del window
            with self._lock:
                if epoch != self._epoch or not 0 <= monotonic() - end <= MAX_AGE:
                    continue
                if self._detector.edge(matched, end):
                    self._candidate = end
