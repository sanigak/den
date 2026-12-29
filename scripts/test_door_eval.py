"""DOC: door_eval#verification"""
from array import array
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import math
import unittest
from unittest.mock import patch

if __package__:
    from . import door_eval as replay
else:
    import door_eval as replay


RATE = replay.RATE


def silence(frames, block=12000):
    for start in range(0, frames, block):
        yield array('h', [0]) * min(block, frames - start)


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.door = [replay._tone(175, True)]
        cls.other = [replay._tone(720)]

    def test_example_report(self):
        with redirect_stdout(StringIO()) as report:
            self.assertEqual(replay.main([]), 0)
        self.assertEqual(json.loads(report.getvalue()), {
            'offline': True, 'synthetic': True, 'duration_seconds': 18, 'margin': .2,
            'openings': 3, 'hits': 2, 'misses': 1, 'false_alerts': 1,
            'false_alerts_per_hour': 200, 'mean_latency_ms': 250, 'max_latency_ms': 250,
        })

    def test_silent_and_maximum_margin(self):
        for blocks, labels in [(silence(RATE), []), (silence(RATE), [0])]:
            data = replay.evaluate(self.door, self.other, blocks, labels)
            self.assertEqual(data['misses'], len(labels))
            self.assertEqual(data['false_alerts_per_hour'], 0)
            self.assertIsNone(data['mean_latency_ms'])
            self.assertIsNone(data['max_latency_ms'])
        self.assertEqual(replay.example(margin=1)['misses'], 3)

    def test_latency_includes_capture_block_tail(self):
        labels = [RATE]
        with patch.object(replay._Detector, 'matches', side_effect=[False, True, False, False, False]):
            data = replay.evaluate(self.door, self.other, silence(2 * RATE, 1024), labels)
        self.assertEqual(data['hits'], 1)
        self.assertAlmostEqual(data['mean_latency_ms'], 1000 * (60416 - RATE) / RATE)

    def test_later_opening_in_same_block_cannot_match(self):
        for onset in (0, 60000, 60100):
            with self.subTest(onset=onset), patch.object(
                    replay._Detector, 'matches', side_effect=[False, True] + [False] * 5):
                data = replay.evaluate(self.door, self.other, silence(5 * RATE // 2, 1024), [onset])
                self.assertEqual(data['false_alerts'], 1)
                self.assertEqual(data['misses'], 1)

    def test_one_hit_per_edge_and_cooldown_boundary(self):
        with patch.object(replay._Detector, 'matches', side_effect=[True] + [False] * 19 + [True] * 5):
            data = replay.evaluate(self.door, self.other, silence(7 * RATE), [0, 100, 23 * RATE // 4])
        self.assertEqual(data['hits'], 2)
        self.assertEqual(data['misses'], 1)
        self.assertEqual(data['mean_latency_ms'], 625)
        self.assertEqual(data['max_latency_ms'], 1000)

    def test_invalid_labels_and_incomplete_input(self):
        for labels in ([-1], [1, 0], [0, 0], [False], [1.5], [math.nan], [RATE + 1], '0'):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                replay.evaluate(self.door, self.other, silence(2 * RATE), labels)
        for blocks in ([], silence(RATE - 1), silence(RATE, 12001), [array('h')], [b'audio']):
            with self.assertRaises(ValueError):
                replay.evaluate(self.door, self.other, blocks, [])

    def test_invalid_margin(self):
        for value in ('nan', '-0.01', '1.01'):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as rejected:
                replay.main(['--margin', value])
            self.assertEqual(rejected.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
