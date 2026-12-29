"""DOC: camera_capture#verification"""
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('Install NumPy for the optional preview checks.')

if __package__:
    from . import camera_capture as camera
else:
    import camera_capture as camera


LIST = b'''[in#0 @ 0000018a77d50440] "Integrated Webcam" (video)
[in#0 @ 0000018a77d50440]   Alternative name "@device_pnp_example"
[dshow @ 000002981a4c6ec0] "Logi C270 HD WebCam" (video)
[dshow @ 000002981a4c6ec0] "Default microphone" (audio)
'''
NAME = 'Integrated Webcam'


def pgm(value):
    return b'P5\n480 3\n255\n' + bytes([value]) * (480 * 3)


class Stream(BytesIO):
    def __init__(self, data, wait):
        super().__init__(data)
        self.blocked = Event()
        self.done = Event()
        if not wait:
            self.done.set()

    def _result(self, data):
        if not data and not self.done.is_set():
            self.blocked.set()
            self.done.wait(5)
        return data

    def readline(self, size=-1):
        return self._result(super().readline(size))

    def read(self, size=-1):
        return self._result(super().read(size))


class Process:
    def __init__(self, data, wait=False):
        self.stdout = Stream(data, wait)
        self.dead = False
        self.waited = False

    def poll(self):
        return -1 if self.dead else None

    def kill(self):
        self.dead = True
        self.stdout.done.set()

    def wait(self, timeout):
        self.waited = True


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).absolute()
        self.exe = self.root / 'ffmpeg.exe'
        self.exe.touch()
        self.launch = self.enterContext(patch.object(camera.subprocess, 'Popen'))
        self.cam = camera.Camera(self.exe, NAME)
        self.addCleanup(self.cam.close)

    def test_installed_copy_uses_existing_private_project(self):
        location = self.root / 'Den' / 'CameraTools' / 'scripts' / 'camera_capture.py'
        drive = self.root / 'Drive'
        with (patch.object(camera, '__file__', str(location)),
              patch.dict(os.environ, {'LOCALAPPDATA': str(self.root), 'OneDrive': str(drive)})):
            self.assertEqual(camera.project_root(), drive / 'projects' / 'infonet')
            os.environ['OneDrive'] = 'relative'
            with self.assertRaises(ValueError):
                camera.project_root()

    def test_find_executable(self):
        location = self.root / 'project' / 'scripts' / 'camera_capture.py'
        with patch.object(camera, '__file__', str(location)), patch.object(camera.shutil, 'which') as which:
            which.return_value = None
            with self.assertRaises(ValueError):
                camera.find_ffmpeg()
            which.return_value = str(self.exe)
            self.assertEqual(camera.find_ffmpeg(), self.exe)
            bundled = self.root / 'audio_recorder' / 'bin' / 'ffmpeg.exe'
            bundled.parent.mkdir(parents=True)
            bundled.touch()
            self.assertEqual(camera.find_ffmpeg(), bundled)
        self.launch.assert_not_called()

    def test_device_enumeration_excludes_ambiguous_audio_and_aliases(self):
        self.launch.return_value = Process(LIST)
        self.assertEqual(camera.devices(self.exe), [NAME, 'Logi C270 HD WebCam'])
        args = self.launch.call_args.args[0]
        self.assertIn('-list_devices', args)
        self.assertNotIn('video=', ' '.join(args))
        self.assertEqual(camera._names(LIST + LIST.splitlines()[0]), ['Logi C270 HD WebCam'])
        for data in [b'', LIST * 2, b'[in#0 @ a] "Microphone" (audio)', b'[in#0 @ a] "USB:audio=other" (video)']:
            with self.assertRaises(ValueError):
                camera._names(data)
        self.assertEqual(camera._names('[dshow @ a] "Vidéo USB" (video)'.encode()), ['Vidéo USB'])

    def test_no_automatic_capture_or_unsafe_selection(self):
        self.assertIsNone(self.cam.latest())
        self.assertEqual(self.cam.error, '')
        for name in ('', ' ', 'Name:audio=Microphone', 'Name"', 'Name\n', 'A' * 257, None):
            with self.assertRaises(ValueError):
                camera.Camera(self.exe, name)
        with self.assertRaises(ValueError):
            camera.Camera(self.root / 'missing.exe', NAME)
        self.launch.assert_not_called()
        self.launch.side_effect = [Process(LIST.replace(NAME.encode(), b'Integrated webcam'))]
        self.cam.start()
        self.cam._thread.join(1)
        self.assertEqual(self.cam.error, camera.UNAVAILABLE)
        self.assertEqual(self.launch.call_count, 1)
        self.assertIsNone(self.cam.latest())

    def test_discovery_timeout_limit_and_safe_errors(self):
        blocked = Process(b'', wait=True)
        excess = Process(LIST + bytes(camera.LIST_LIMIT))
        self.launch.side_effect = [blocked, excess, OSError('private path')]
        with patch.object(camera, 'LIST_SECONDS', .05):
            for _ in range(3):
                with self.assertRaises(ValueError) as error:
                    camera.devices(self.exe)
                self.assertNotIn('private path', str(error.exception))
        self.assertTrue(blocked.dead and excess.dead)

    def test_warmup_and_close_during_read(self):
        proc = Process(pgm(1) + pgm(2), wait=True)
        self.launch.side_effect = [Process(LIST), proc]
        self.cam.start()
        self.assertTrue(proc.stdout.blocked.wait(1))
        self.assertIsNone(self.cam.latest())
        self.assertEqual(self.cam.error, '')
        self.cam.close()
        self.assertTrue(proc.dead and proc.waited and proc.stdout.closed)
        self.assertEqual(self.cam.error, '')
        self.assertFalse(self.cam._thread.is_alive())

    def test_exact_device_selection_and_latest_only(self):
        proc = Process(b''.join(pgm(i) for i in range(8)), wait=True)
        self.launch.side_effect = [Process(LIST), proc]
        before = time.monotonic()
        with patch.dict(os.environ, {'FFREPORT': 'file=unused'}):
            self.cam.start()
            self.assertTrue(proc.stdout.blocked.wait(1))
        stamp, frame = self.cam.latest()
        self.assertLessEqual(before, stamp)
        self.assertLessEqual(stamp, time.monotonic())
        self.assertEqual(self.cam.latest()[0], stamp)
        self.assertEqual(frame.shape, (3, 480))
        self.assertEqual(frame.dtype, np.uint8)
        self.assertFalse(frame.flags.writeable)
        self.assertTrue((frame == 7).all())
        args = self.launch.call_args.args[0]
        self.assertEqual(args[args.index('-i') + 1], 'video=' + NAME)
        self.assertNotIn('audio=', ' '.join(args))
        self.assertIn('-an', args)
        self.assertEqual(args[-1], 'pipe:1')
        kwargs = self.launch.call_args.kwargs
        self.assertEqual(kwargs['stderr'], subprocess.DEVNULL)
        self.assertNotIn('FFREPORT', kwargs['env'])
        self.assertFalse(kwargs.get('shell', False))
        self.cam.close()
        self.cam.close()
        self.assertIsNone(self.cam.latest())
        with self.assertRaises(ValueError):
            self.cam.start()

    def test_close_during_enumeration(self):
        proc = Process(b'', wait=True)
        self.launch.side_effect = [proc]
        self.cam.start()
        self.assertTrue(proc.stdout.blocked.wait(1))
        self.cam.close()
        self.assertTrue(proc.dead and proc.waited and proc.stdout.closed)
        self.assertEqual(self.launch.call_count, 1)
        self.assertEqual(self.cam.error, '')

    def test_watchdog_closes_stalled_input_and_clears_stale_output(self):
        for source in (b'', pgm(3) * 3):
            proc = Process(source, wait=True)
            self.launch.side_effect = [Process(LIST), proc]
            cam = camera.Camera(self.exe, NAME)
            self.addCleanup(cam.close)
            with patch.object(camera, 'FIRST_SECONDS', .05), patch.object(camera, 'STALL_SECONDS', .05):
                cam.start()
                cam._thread.join(2)
                self.assertFalse(cam._thread.is_alive())
                self.assertEqual(cam.error, camera.STALLED)
                self.assertIsNone(cam.latest())
                self.assertTrue(proc.dead and proc.waited and proc.stdout.closed)

    def test_failed_open_end_and_malformed_frames(self):
        for source, message in [(OSError('private path'), camera.UNAVAILABLE),
                                (Process(pgm(4) * 3), camera.ENDED),
                                (Process(b'P5\n480 1201\n255\n'), camera.UNAVAILABLE),
                                (Process(pgm(0)[:-1]), camera.UNAVAILABLE)]:
            self.launch.side_effect = [Process(LIST), source]
            cam = camera.Camera(self.exe, NAME)
            self.addCleanup(cam.close)
            cam.start()
            cam._thread.join(1)
            self.assertEqual(cam.error, message)
            self.assertIsNone(cam.latest())
            if isinstance(source, Process):
                self.assertTrue(source.dead and source.waited and source.stdout.closed)


@unittest.skipUnless(shutil.which('ffmpeg'), 'Optional synthetic FFmpeg checks need FFmpeg on PATH.')
class SyntheticVideo(unittest.TestCase):
    def test_real_video_filter_and_reader(self):
        base = camera._capture_args('Synthetic')
        output = base[base.index('-map'):]
        for shape, height in [('640x480', 360), ('1280x720', 270), ('720x480,setsar=8/9', 360)]:
            source = 'testsrc2=rate=12:duration=2:size=' + shape
            args = [shutil.which('ffmpeg'), '-nostdin', '-hide_banner', '-loglevel', 'error',
                    '-f', 'lavfi', '-i', source, *output]
            result = subprocess.run(args, stdout=subprocess.PIPE, timeout=10, check=True,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            stream = BytesIO(result.stdout)
            frames = [camera._frame(stream) for _ in range(4)]
            self.assertTrue(all(frame.shape == (height, 480) for frame in frames))
            self.assertGreater(np.std(frames[0]), 1)
            self.assertFalse(np.array_equal(frames[0], frames[-1]))
            with self.assertRaises(EOFError):
                camera._frame(stream)


if __name__ == '__main__':
    unittest.main()
