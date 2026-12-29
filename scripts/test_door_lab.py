"""DOC: door_lab#verification"""
from array import array
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

if __package__:
    from . import door_lab as lab
else:
    import door_lab as lab


def clip(path, impact, frequency, *, rate=8000, channels=1, seconds=1):
    samples = array('h')
    for i in range(int(rate * seconds)):
        t = i / rate
        tone = math.sin(2 * math.pi * frequency * t)
        if impact:
            tone *= math.exp(-25 * (t - 0.25)) if t >= 0.25 else 0
        samples.extend([int(tone * 10000)] * channels)
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(channels)
        wav.setframerate(rate)
        wav.setsampwidth(2)
        wav.writeframes(samples)


class LabTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for split in ('train', 'test'):
            for label in ('door', 'other'):
                (self.root/split/label).mkdir(parents=True)

    def examples(self):
        clip(self.root/'train/door/a.wav', True, 175)
        clip(self.root/'train/other/b.wav', False, 720)
        clip(self.root/'test/door/c.wav', True, 185, channels=2)
        clip(self.root/'test/other/d.WAV', False, 700)

    def test_held_out_scoring_and_private_output(self):
        self.examples()
        clip(self.root/'test/door/miss.wav', False, 709)
        clip(self.root/'test/other/alarm.wav', True, 181)
        before = set(self.root.rglob('*'))
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(lab.main([str(self.root)]), 0)
        self.assertEqual(set(self.root.rglob('*')), before)
        self.assertNotIn(str(self.root), out.getvalue())
        self.assertNotIn('.wav', out.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report, {
            'offline': True, 'margin': 0., 'sample_rate': 8000,
            'train_door': 1, 'train_other': 1, 'test_door': 2, 'test_other': 2,
            'hits': 1, 'misses': 1, 'false_alarms': 1, 'correct_rejections': 1,
            'precision': .5, 'recall': .5, 'false_alarm_rate': .5,
        })

    def test_strict_margin_and_ties(self):
        self.examples()
        report = lab.evaluate(self.root, 1)
        self.assertIsNone(report['precision'])
        self.assertEqual(report['misses'], 1)
        self.assertEqual(report['false_alarms'], 0)
        templates = {'door': [[1.]], 'other': [[3.]]}
        self.assertFalse(lab.is_door([2.], templates, 0.))
        self.assertFalse(lab.is_door([1.5], templates, .5))
        self.assertTrue(lab.is_door([1.5], templates, .49))

    def test_same_energy_shape_after_gain_and_dc_shift(self):
        samples = [0, 0, 2, -2, 12, -12, 1, -1] * 997
        original = lab.features(samples, 8000)
        transformed = lab.features([2 * value + 15 for value in samples], 8000)
        self.assertEqual(len(original), 15)
        self.assertAlmostEqual(math.dist(original, transformed), 0)
        self.assertAlmostEqual(sum(x*x for x in original), 2.)

    def test_missing_clip_and_duplicates(self):
        with self.assertRaises(ValueError):
            lab.evaluate(self.root)
        self.examples()
        clip(self.root/'test/door/c.wav', True, 175, channels=2)
        with self.assertRaises(ValueError):
            lab.evaluate(self.root)
        clip(self.root/'test/door/c.wav', True, 184, rate=16000)
        with self.assertRaises(ValueError):
            lab.evaluate(self.root)
        clip(self.root/'test/door/c.wav', True, 0)
        with self.assertRaises(ValueError):
            lab.evaluate(self.root)

    def test_reject_project_relative_and_bad_margins(self):
        for path in (lab.PROJECT, lab.PROJECT/'scripts', Path('test')):
            with self.assertRaises(ValueError):
                lab.evaluate(path)
        for margin in (math.nan, -0.1, 1.1):
            with self.assertRaises(ValueError):
                lab.evaluate(self.root, margin)

    def test_bad_clip_details_do_not_leak(self):
        self.examples()
        path = self.root/'test/door/c.wav'
        good = path.read_bytes()
        for payload in (b'', b'broken', good[:-2], good + b'X' * lab.MAX_BYTES):
            path.write_bytes(payload)
            with redirect_stderr(StringIO()) as error:
                self.assertEqual(lab.main([str(self.root)]), 1)
            self.assertNotIn(str(self.root), error.getvalue())
            self.assertNotIn(path.name, error.getvalue())
        for options in ({'channels': 3}, {'seconds': .4}, {'seconds': 4.1}, {'rate': 7999}):
            clip(path, True, 185, **options)
            with self.assertRaises(ValueError):
                lab.read_clip(path)

    def test_limit_per_folder(self):
        self.examples()
        clip(self.root/'train/other/extra.wav', False, 735)
        with patch.object(lab, 'MAX_EXAMPLES', 1), self.assertRaises(ValueError):
            lab.evaluate(self.root)


if __name__ == '__main__':
    unittest.main()
