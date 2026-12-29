"""DOC: camera_listener#verification"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('Install NumPy to run the optional camera setup tests.')

if __package__:
    from . import camera_listener as client
    from .test_desk_sensor import DESK, WALL, scene
else:
    import camera_listener as client
    from test_desk_sensor import DESK, WALL, scene


class CameraSetupTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(client.os.environ, {'LOCALAPPDATA': str(self.directory)}))
        self.profile = client.Profile('Fake')
        self.profile.wall, self.profile.desk = WALL, DESK
        self.profile.size(scene().shape)

    def teach(self):
        for name, image in [('clear', scene()), ('occupied', scene(True)),
                            ('dark', scene(light=38)), ('bright', scene(light=205))]:
            self.profile.sensor.learn(name, [image] * 8, WALL, DESK)

    def test_profile_roundtrip_no_images_or_sharing(self):
        self.teach()
        self.profile.save('Synthetic')
        path = client.profile_path('Synthetic')
        self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertLess(path.stat().st_size, 2048)
        self.assertEqual(set(json.loads(path.read_text())), {'version', 'wall', 'desk', 'shape', 'sensor'})
        other, error = client.Profile.load('Synthetic')
        self.assertFalse(error)
        self.assertEqual(other.wall, WALL)
        self.assertEqual(other.sensor.export(), self.profile.sensor.export())
        self.assertFalse(client.Profile.load('Different')[0].sensor.learned())
        self.assertTrue(other.size((360, 480)))
        self.assertFalse(other.sensor.learned())

    def test_damaged_profile_never_reused(self):
        path = client.profile_path('Fake')
        path.parent.mkdir(parents=True)
        for data in ['malformed', 'null', '{"wall": []}', '0' * 66000]:
            path.write_text(data)
            profile, warning = client.Profile.load('Fake')
            self.assertTrue(warning)
            self.assertFalse(profile.sensor.learned())

    def test_reframing_after_unpacking(self):
        self.teach()
        for bad in [(0, 0, .02, 1), (-.1, .05, .3, .9), (.1, .7, .9, .5), (0, 0, 1, float('nan'))]:
            with self.assertRaises(ValueError):
                self.profile.set_region('desk', bad)
        self.assertEqual(len(self.profile.sensor.learned()), 4)
        self.profile.set_region('desk', (.25, .2, .75, .8))
        self.assertEqual(self.profile.sensor.learned(), {'bright', 'dark'})
        self.profile.set_region('wall', (.05, .05, .6, .4))
        self.assertFalse(self.profile.sensor.learned())

    def test_step_away_and_missing_frames(self):
        with patch.object(time, 'monotonic', return_value=0) as clock:
            lesson = client.Lesson('clear')
            for i in [0, 1, 6, 7, 7, 8, 12, 12.5, 13, 13.5, 14, 14.5, 15]:
                clock.return_value = i
                self.assertFalse(lesson.add(i, scene(), self.profile))
            self.assertEqual(len(lesson.frames), 7)
            clock.return_value = 15.5
            self.assertTrue(lesson.add(15.5, scene(), self.profile))
            self.assertEqual(self.profile.sensor.learned(), {'clear'})

    def test_private_origin(self):
        with patch.object(client.camera_capture, 'project_root', return_value=self.directory):
            (self.directory/'deploy').mkdir()
            url = self.directory/'deploy'/'live-url.txt'
            for origin in ['http://127.0.0.1:8000', 'https://foo.ts.net?bad', 'https://user@foo.ts.net',
                           'https://test.invalid', 'https://test.ts.net/camera']:
                url.write_text(origin)
                with self.assertRaises(ValueError):
                    client.private_origin()
            url.write_text('https://example.invalid.ts.net/\n')
            self.assertEqual(client.private_origin(), 'https://example.invalid.ts.net')

    def test_strict_fields_and_stale_before_post(self):
        agent = client.den_agent
        with patch.object(agent, '_post') as post:
            for bad in [{}, {'ambient_light': 'off'}, {'desk_occupancy': 'active'},
                        {'ambient_light': 'dim', 'raw': 'data'}, {'desk_occupancy': []}]:
                self.assertFalse(agent.report_camera('https://example.invalid', bad, lambda: True))
            post.assert_not_called()
            post.side_effect = lambda origin, collect, timeout: collect()
            self.assertFalse(agent.report_camera('https://example.invalid', {'ambient_light': 'dim'}, lambda: False))

    def test_sender_filters_and_drops_repeats(self):
        with (patch.object(client.den_agent, 'report_camera', return_value=False) as send,
              patch.object(time, 'monotonic', return_value=100) as clock):
            tx = client.Sender('https://den.invalid', ['ambient_light'])
            item = dict(ambient_light='dim', desk_occupancy='clear', level=30)
            tx.offer(95., item)
            tx.offer(101., item)
            send.assert_not_called()
            tx.offer(100., item)
            tx.worker.join(2)
            self.assertEqual(send.call_args.args[1], {'ambient_light': 'dim'})
            clock.return_value = 106
            tx.offer(106., item)
            self.assertEqual(send.call_count, 1)
            item['ambient_light'] = 'dark'
            tx.offer(106., item)
            tx.worker.join(2)
            self.assertEqual(send.call_count, 2)
            fresh = send.call_args.args[2]
            self.assertTrue(fresh())
            tx.close()
            self.assertFalse(fresh())
            clock.return_value = 130
            tx.offer(130., item)
            self.assertEqual(send.call_count, 2)

    def test_short_check_stops_before_sending(self):
        with (patch.object(client.camera_capture, 'Camera') as camera,
              patch.object(client.camera_capture, 'find_ffmpeg', return_value='fake'),
              patch.object(client, 'private_origin', return_value='https://example.invalid'),
              patch.object(client.den_agent, 'report_camera') as send,
              patch.object(time, 'sleep'), patch.object(time, 'monotonic') as clock,
              redirect_stdout(StringIO()), redirect_stderr(StringIO())):
            now = [10.]
            clock.side_effect = lambda: now[0]
            def latest():
                now[0] += .5
                return now[0], scene()
            camera.return_value.latest.side_effect = latest
            camera.return_value.error = ''
            def check_stopped(origin, fields, fresh):
                camera.return_value.close.assert_called_once()
                self.assertEqual(set(fields), {'ambient_light', 'desk_occupancy'})
                self.assertEqual(fields['desk_occupancy'], 'calibrate')
                return fresh()
            send.side_effect = check_stopped
            self.assertEqual(client.main(['--check', 'Synthetic', '--test-den']), 0)
            send.assert_called_once()
            self.assertEqual(now[0], 22.)
            camera.return_value.error = 'Unavailable'
            self.assertEqual(client.main(['--check', 'Synthetic']), 1)
            self.assertEqual(camera.return_value.close.call_count, 2)
            send.assert_called_once()
