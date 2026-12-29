"""DOC: home_playback#verification"""
import unittest
from unittest.mock import patch

from . import home_playback as playback
from .home_assistant import HomeAssistantError


BLUE = {'on': False, 'brightness': 76, 'xy': [0.18, 0.14], 'kelvin': None}
WARM = {'on': True, 'brightness': 32, 'xy': None, 'kelvin': 2700}
KEYS = ['desk', 'window']
FRAMES = [(1000, 0, [('#fc0123', 40), (6500, 16)]), (1200, 900, [(2000, 15), (None, 1)])]


class Bridge:
    def __init__(self):
        self.now = 0
        self.reads = []
        self.writes = []
        self.errors = set()
        self.states = {'desk': BLUE, 'window': WARM}
        self.delays = {}

    def advance(self, duration):
        self.now += duration

    def read_look(self, key):
        self.reads.append(key)
        return self.states[key].copy()

    def send(self, key, fields):
        self.writes.append((self.now, key, fields))
        number = len(self.writes)
        self.advance(self.delays.get(number, 0))
        if number in self.errors:
            raise HomeAssistantError('Simulated lost response.')

    def set_rgb(self, key, color, brightness, duration):
        self.send(key, dict(color=color, brightness=brightness, duration=duration))

    def set_look(self, key, **fields):
        self.send(key, fields)


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.bridge = Bridge()
        self.enterContext(patch.object(playback, 'monotonic', lambda: self.bridge.now))
        self.enterContext(patch.object(playback, 'sleep', lambda delay: self.bridge.advance(delay)))

    def play(self, cancelled=lambda: False):
        return playback.play(self.bridge, KEYS, FRAMES, cancelled)

    def test_complete_sequence_respects_level_color_fade_and_starting_state(self):
        self.assertEqual(self.play(), 'sent')
        self.assertEqual(self.bridge.reads, KEYS)
        self.assertEqual(self.bridge.writes, [
            (0, 'desk', dict(color='#fc0123', brightness=40, duration=0)),
            (0.125, 'window', dict(on=True, brightness=16, kelvin=6500, duration=0)),
            (1.0, 'desk', dict(on=True, brightness=15, kelvin=2000, duration=900)),
            (1.125, 'window', dict(on=True, brightness=1, kelvin=None, duration=900)),
            (2.325, 'desk', {**BLUE, 'duration': 0}),
            (2.45, 'window', {**WARM, 'duration': 0}),
        ])

    def test_rejects_unbounded_or_invalid_commands_before_requests(self):
        for keys in ([], ['desk', 'desk'], ['desk!'], ['x' * 33], [f'lamp{i}' for i in range(9)]):
            frames = [(1000, 0, [(None, 23)] * len(keys))]
            self.assertEqual(playback.play(self.bridge, keys, frames, lambda: False), 'failed')
        looks = FRAMES[0][2]
        for frames in (
            [], FRAMES * 13, [(999, 0, looks)], [(36000, 30001, looks)], [(1000, -1, looks)],
            [(18001, 0, looks)] * 2, [(2000, 2001, looks)], [(1000, 0, looks[:1])],
            [(1000, False, looks)], [(1000, 0, None)], [(1000, 0)], [None],
        ):
            self.assertEqual(playback.play(self.bridge, KEYS, frames, lambda: False), 'failed')
        for color, level, duration in (
            ('#000000', 20, 0), ('#ffaa', 12, 0), ('#1234567', 22, 0), ('red', 5, 0),
            (1999, 32, 0), (6501, 42, 0), (2300.0, 54, 0), (None, True, 0), (None, 0, 0),
            (None, 101, 0), (None, 1, 30001), (True, 23, 0), ([], 1, 0), (None, 2, 1.5),
        ):
            with self.assertRaises(HomeAssistantError):
                playback.apply(self.bridge, 'desk', color, level, duration)
            frames = FRAMES + [(1000, duration, [looks[0], (color, level)])]
            self.assertEqual(playback.play(self.bridge, KEYS, frames, lambda: False), 'failed')
        self.assertFalse(self.bridge.reads)
        self.assertFalse(self.bridge.writes)

    def test_every_snapshot_required_before_first_write(self):
        self.bridge.states.pop('window')
        self.assertEqual(self.play(), 'failed')
        self.bridge.states['window'] = {**WARM, 'kelvin': None}
        self.assertEqual(self.play(), 'failed')
        self.assertFalse(self.bridge.writes)
        self.assertEqual(playback.play(self.bridge, ['window'], [(1000, 0, [(None, 34)])], lambda: False), 'sent')

    def test_cancel_before_start_or_between_reads(self):
        self.assertEqual(self.play(lambda: True), 'cancelled')
        self.assertFalse(self.bridge.reads)
        self.assertEqual(self.play(lambda: bool(self.bridge.reads)), 'cancelled')
        self.assertEqual(self.bridge.reads, ['desk'])
        self.assertFalse(self.bridge.writes)

    def test_cancel_between_writes_restores_only_touched_lights(self):
        self.assertEqual(self.play(lambda: bool(self.bridge.writes)), 'cancelled')
        self.assertEqual(len(self.bridge.writes), 2)
        self.assertEqual(self.bridge.writes[1], (0.125, 'desk', {**BLUE, 'duration': 0}))

    def test_stop_mid_hold_and_recover_from_callback_failure(self):
        for broken in (False, True):
            self.bridge = Bridge()

            def cancelled():
                if self.bridge.now < 0.38:
                    return False
                if broken:
                    raise RuntimeError()
                return True

            self.assertEqual(self.play(cancelled), 'partial' if broken else 'cancelled')
            self.assertEqual(len(self.bridge.writes), 4)
            self.assertLessEqual(self.bridge.writes[2][0] - 0.38, playback.POLL_INTERVAL)
            self.assertEqual(self.bridge.writes[-1][2], {**WARM, 'duration': 0})

    def test_lost_first_response_still_restores_the_first_lamp(self):
        self.bridge.errors = {1}
        self.assertEqual(self.play(), 'partial')
        self.assertEqual(len(self.bridge.writes), 2)
        self.assertEqual(self.bridge.writes[-1], (0.125, 'desk', {**BLUE, 'duration': 0}))

    def test_restoration_failure_continues_once_per_lamp(self):
        for failures, count in (({2, 3}, 4), ({5}, 6)):
            self.bridge = Bridge()
            self.bridge.errors = failures
            self.assertEqual(self.play(), 'partial')
            self.assertEqual(len(self.bridge.writes), count)
            self.assertEqual(self.bridge.writes[-2][2], {**BLUE, 'duration': 0})
            self.assertEqual(self.bridge.writes[-1][2], {**WARM, 'duration': 0})

    def test_slow_writes_never_catch_up_or_exceed_rate(self):
        keys = [f'bulb-{i}' for i in range(8)]
        self.bridge.states = dict.fromkeys(keys, BLUE)
        self.bridge.delays = {1: 0.3, 6: 1.4}
        frames = [(1000, 1000, [(None, 99)] * 8)] * 24
        self.assertEqual(playback.play(self.bridge, keys, frames, lambda: False), 'sent')
        writes = self.bridge.writes
        self.assertEqual(len(writes), 200)
        for first, second in zip(writes, writes[1:]):
            self.assertGreaterEqual(second[0] - first[0], 0.125 - 1e-9)
        for index, (start, key, _) in enumerate(writes[:-8]):
            self.assertEqual(writes[index + 8][1], key)
            self.assertGreaterEqual(writes[index + 8][0] - start, 1 + self.bridge.delays.get(index + 1, 0) - 1e-9)

    def test_wall_time_budget_leaves_time_for_restoration(self):
        self.bridge.delays = {index: 3 for index in range(1, 25)}
        frames = [FRAMES[0]] * 24
        self.assertEqual(playback.play(self.bridge, KEYS, frames, lambda: False), 'partial')
        self.assertLess(len(self.bridge.writes), 48)
        self.assertLessEqual(self.bridge.now, 50)
        self.assertEqual(self.bridge.writes[-1][2], {**WARM, 'duration': 0})
