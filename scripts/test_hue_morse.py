"""DOC: hue_morse#verification"""
from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch

if __package__:
    from . import hue_morse as morse
else:
    import hue_morse as morse


class Lamps:
    def __init__(self):
        self.lights = {'desk': 'a', 'shelf': 'b'}
        self.levels = {'a': 100, 'b': 100, 'unrelated': 42}
        self.members = ['a', 'b']
        self.connected = ['a', 'b']
        self.writes = []
        self.now = 0

    def sleep(self, seconds):
        self.now += seconds

    def _api(self, kind, identifier=None, body=None):
        if body is not None:
            assert set(body) <= {'dimming', 'dynamics'}
            level = body['dimming']['brightness']
            self.writes.append((self.now, identifier, level))
            assert kind == 'light' and identifier in self.lights.values()
            self.levels[identifier] = level
        elif kind == 'room':
            room = {'id': 'r', 'metadata': {'name': 'Example'},
                    'services': [{'rid': 'g', 'rtype': 'grouped_light'}],
                    'children': [{'rid': key, 'rtype': 'device'} for key in self.members]}
            return [room] if identifier is None else room
        elif kind == 'light':
            return [{'id': key, 'mode': 'normal', 'owner': {'rid': key}, 'on': {'on': True},
                     'dimming': {'brightness': value}} for key, value in self.levels.items()]
        elif kind == 'zigbee_connectivity':
            return [{'owner': {'rid': k}, 'status': 'connected'} for k in self.connected]
        elif kind == 'grouped_light' and identifier == 'g':
            return {'owner': {'rid': 'r', 'rtype': 'room'}}
        else:
            raise AssertionError


class MorseTests(unittest.TestCase):
    def setUp(self):
        self.client = Lamps()
        self.enterContext(redirect_stdout(StringIO()))
        timer = self.enterContext(patch.object(morse, 'time'))
        timer.monotonic.side_effect = lambda: self.client.now
        timer.sleep.side_effect = self.client.sleep

    def send(self, text='A'):
        morse.play(self.client, 'Example', morse.plan(text))

    def test_offline_and_bounded(self):
        with patch.object(morse, 'load', side_effect=AssertionError):
            self.assertEqual(morse.main(['Example']), 0)
        for text in ['', ' ', '4', 'M!', 'E' * 2049, 'Z' * 1500]:
            with self.assertRaises(morse.SetupError):
                morse.plan(text)

    def test_spacing_and_restoration(self):
        self.assertEqual(morse.plan('ET A'), [(85, 1), (100, 3), (85, 3), (100, 7),
                                              (85, 1), (100, 1), (85, 3)])
        self.send('Four score')
        self.assertEqual(len(self.client.writes), 108)
        self.assertCountEqual(self.client.writes[-2:], [(97, 'a', 100), (97, 'b', 100)])
        self.assertEqual(self.client.levels, {'a': 100, 'b': 100, 'unrelated': 42})

    def test_wrong_scope_or_state(self):
        for field, value in [('members', ['a', 'b', 'unrelated']), ('members', ['a']),
                             ('connected', ['a']), ('levels', {'a': 50, 'b': 100})]:
            with self.subTest(field=field), patch.object(self.client, field, value):
                with self.assertRaises(morse.SetupError):
                    self.send()
        self.assertFalse(self.client.writes)

    def test_keyboard_stop_during_first_mark(self):
        with patch.object(morse.time, 'sleep', side_effect=[KeyboardInterrupt] + [None] * 5):
            with self.assertRaises(KeyboardInterrupt):
                self.send()
        self.assertEqual(self.client.levels, {'a': 100, 'b': 100, 'unrelated': 42})

    def test_intervention_preserved(self):
        def change(_):
            self.client.levels['a'] = 30

        with patch.object(morse.time, 'sleep', side_effect=change):
            with self.assertRaises(morse.SetupError):
                self.send()
        self.assertEqual(self.client.levels, {'a': 30, 'b': 100, 'unrelated': 42})

    def test_room_reassigned_during_playback(self):
        def add(_):
            self.client.members.append('unrelated')

        with patch.object(morse.time, 'sleep', side_effect=add):
            with self.assertRaises(morse.SetupError):
                self.send()
        self.assertCountEqual(self.client.writes[:2], [(0, 'a', 85), (0, 'b', 85)])
        self.assertEqual(self.client.levels, {'a': 100, 'b': 100, 'unrelated': 42})

    def test_slow_readback_and_late_dimming(self):
        self.client.levels['b'] = 85
        with patch.object(morse.time, 'sleep', side_effect=lambda _: self.client.levels.update(a=85)):
            morse.verify(self.client, 85)
        with patch.object(morse.time, 'sleep', side_effect=lambda seconds:
                          self.client.levels.update(b=85) if seconds == 1.25 else None):
            morse.restore(self.client)
        self.assertEqual(self.client.levels, {'a': 100, 'b': 100, 'unrelated': 42})


if __name__ == '__main__':
    unittest.main()
