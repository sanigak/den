"""DOC: door_stream#verification"""
from array import array
import math
from threading import Event
import time
import unittest
from unittest.mock import patch

if __package__:
    from . import door_stream as sound
    from .door_eval import _tone as signal
else:
    import door_stream as sound
    from door_eval import _tone as signal


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.door = signal(175, True)
        cls.other = signal(720, False)
        cls.new_door = signal(185, True)

    def setUp(self):
        self.now = 100.
        self.enterContext(patch.object(sound, 'monotonic', lambda: self.now))
        self.stream = sound.DoorStream([self.door], [self.other])
        self.detector = self.stream._detector
        self.addCleanup(self.stream.close)

    def wait_for(self, condition):
        deadline = time.monotonic() + 2
        while not condition():
            if time.monotonic() >= deadline:
                self.fail('Worker did not finish in time.')
            time.sleep(.001)

    def send(self, samples, *, columns=False):
        self.now += len(samples) / sound.RATE
        if columns:
            samples = memoryview(samples).cast('B').cast('h', (len(samples), 1))
        return self.stream.offer(samples, self.now)

    def feed(self):
        for i in range(0, sound.RATE, 12000):
            self.assertTrue(self.send(self.new_door[i:i+12000]))

    def test_variable_blocks_and_single_use_event(self):
        self.assertFalse(self.send(self.door[:960]))
        self.stream.resume()
        for i in range(0, sound.RATE, 1537):
            self.assertTrue(self.send(self.new_door[i:i+1537], columns=True))
        self.wait_for(lambda: self.stream._candidate is not None)
        self.assertEqual(self.stream.poll(), 'door_candidate')
        self.assertIsNone(self.stream.poll())

    def test_silence_quiet_and_non_door_windows(self):
        for samples in (array('h', [0] * sound.RATE), array('h', (x // 128 for x in self.door)),
                        self.other, signal(690, False)):
            self.assertFalse(self.detector.matches(bytes(samples)))

    def test_reject_bad_templates(self):
        for bad in ([], [self.door] * 51, [self.door[:-1]], [array('h', [0] * sound.RATE)]):
            with self.assertRaises(ValueError):
                sound.DoorStream(bad, [self.other])
        with self.assertRaises(ValueError):
            sound.DoorStream([self.door], [self.other], margin=math.nan)

    def test_bad_samples_and_gaps_clear_the_window(self):
        self.stream.resume()
        small = self.door[:480]
        stereo = memoryview(small).cast('B').cast('h', (240, 2))
        for bad in (self.door[:12001], array('h'), stereo, memoryview(small)[::2], b'plaintext', None):
            self.assertTrue(self.send(small))
            self.assertFalse(self.stream.offer(bad, self.now))
            self.assertFalse(self.detector.buffer)
        for delay in (-1., 1., math.nan, math.inf):
            self.assertTrue(self.send(small))
            self.assertFalse(self.stream.offer(small, self.now + delay))
            self.assertFalse(self.detector.buffer)
        self.assertTrue(self.send(small))
        self.now += .1
        self.assertFalse(self.send(small))
        self.assertTrue(self.send(small))
        self.assertFalse(self.stream.offer(small, self.now, gap=True))
        self.assertFalse(self.detector.buffer)
        self.assertIsNone(self.stream.poll())

    def test_pause_resume_and_expiry(self):
        self.stream.resume()
        self.feed()
        self.wait_for(lambda: self.stream._candidate is not None)
        self.stream.pause()
        self.assertIsNone(self.stream.poll())
        self.assertFalse(self.detector.buffer)
        self.assertFalse(self.send(self.door[:480]))
        self.now += 6
        self.stream.resume()
        self.feed()
        self.wait_for(lambda: self.stream._candidate is not None)
        self.now += 1
        self.assertIsNone(self.stream.poll())
        self.stream.close()
        self.assertFalse(self.send(self.door[:480]))
        with self.assertRaises(RuntimeError):
            self.stream.resume()

    def test_repeated_impacts_during_cooldown(self):
        self.stream.resume()
        with patch.object(self.detector, 'matches', side_effect=[True, False, True]):
            self.feed()
            self.wait_for(lambda: self.detector.matched)
            self.assertEqual(self.stream.poll(), 'door_candidate')
            self.assertTrue(self.send(self.door[:12000]))
            self.wait_for(lambda: not self.detector.matched)
            self.assertTrue(self.send(self.door[:12000]))
            self.wait_for(lambda: self.detector.matched)
            self.assertIsNone(self.stream.poll())

    def test_overload_drops_pending_and_inflight_results(self):
        entered, release = Event(), Event()

        def slow(window):
            entered.set()
            return release.wait(timeout=2)

        self.stream.resume()
        with patch.object(self.detector, 'matches', side_effect=slow):
            try:
                self.feed()
                self.assertTrue(entered.wait(timeout=2))
                self.assertTrue(self.send(self.door[:12000]))
                self.assertFalse(self.send(self.door[:12000]))
                self.assertIsNone(self.stream._pending)
                self.assertFalse(self.detector.buffer)
            finally:
                release.set()
        self.stream.close()
        self.assertEqual(self.detector.last_event, -math.inf)
        self.assertIsNone(self.stream.poll())

    def test_classifier_error_disables_worker(self):
        self.stream.resume()
        with patch.object(self.detector, 'matches', side_effect=RuntimeError('simulated failure')):
            self.feed()
            self.wait_for(lambda: self.stream._closed)
        self.assertFalse(self.send(self.door[:480]))
        self.assertIsNone(self.stream.poll())
        self.assertFalse(self.detector.buffer)


if __name__ == '__main__':
    unittest.main()
