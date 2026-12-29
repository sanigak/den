"""DOC: room_activity#verification"""
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('Install NumPy to run optional offline room checks.')

if __package__:
    from . import door_scan, room_activity as room, room_listener as listener
    from .door_index import Chunk
else:
    import door_scan
    import room_activity as room
    import room_listener as listener
    from door_index import Chunk


START = datetime(2099, 2, 1, 11, 30)
RATE = 8000


def tone(seconds):
    return (4000 * np.sin(np.arange(RATE * seconds) * 2 * np.pi * 200 / RATE)).astype('<i2')


class Sounds(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.day = self.folder / '2099-02-01'
        self.day.mkdir()
        self.path = self.day / '2099-02-01_11-30-00_in-progress.ogg'
        self.path.write_bytes(b'OggS')

    def test_sustained_and_gaps(self):
        samples = tone(46)
        samples[:10 * RATE] = 0
        samples[16 * RATE:] = 0
        rows = room.levels(samples)
        out = room.classify(rows)
        self.assertTrue(np.isnan(out[:14]).all())
        self.assertEqual(out[14:17].tolist(), [0, 1, 1])
        self.assertEqual(out[-1], 0)
        rows[13] = np.nan
        self.assertTrue(np.isnan(room.classify(rows)[13:28]).all())
        self.assertEqual(room.minutes(np.repeat([np.nan, 1, 0], 60)), [None, 60, 0])

    def test_short_impact_is_not_sustained_sound(self):
        samples = np.zeros(16 * RATE, dtype=np.int16)
        samples[3 * RATE:3 * RATE+160] = tone(1)[:160]
        events, floor, _ = door_scan.impacts(samples)
        self.assertLess(floor, -60)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0][0], 3.01)
        self.assertEqual(room.classify(room.levels(samples))[-1], 0)

    def test_current_clock_and_stale_data(self):
        with patch.object(listener, 'audio', return_value=tone(20)):
            self.assertEqual(listener.recent(self.folder, 'unused', START+timedelta(seconds=21)),
                             (START+timedelta(seconds=20), 'active'))
            self.assertIsNone(listener.recent(self.folder, 'unused', START+timedelta(seconds=30)))
            self.assertIsNone(listener.recent(self.folder, 'unused', START))

    def test_partial_rollover_only_uses_contiguous_previous_chunk(self):
        with patch.object(listener, 'audio', return_value=tone(8)):
            self.assertIsNone(listener.recent(self.folder, 'unused', START+timedelta(seconds=8)))
            (self.day/'2099-02-01_11-29-52_to_11-30-00.ogg').touch()
            self.assertEqual(listener.recent(self.folder, 'unused', START+timedelta(seconds=8))[1], 'active')

    def test_ambiguous_live_files_are_ignored(self):
        (self.day/'2099-02-01_11-30-00_in-progress_2.ogg').touch()
        self.assertIsNone(listener.growing(self.folder, START))

    def test_reject_bad_decode_lengths(self):
        f = self.day / '2099-02-01_11-30-00_to_11-31-00.ogg'
        f.write_bytes(b'odd')
        with patch.object(door_scan.subprocess, 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, b'odd')
            with self.assertRaises(ValueError):
                door_scan.decode(Chunk(f, START, START+timedelta(minutes=1)), 'fake')

    def test_report_is_single_field(self):
        with patch.object(listener.den_agent, '_post') as post:
            self.assertFalse(listener.den_agent.report_room_activity('https://den.invalid', 'other'))
            post.assert_not_called()
            self.assertTrue(listener.den_agent.report_room_activity('https://den.invalid', 'active'))
            self.assertEqual(post.call_args.args[1](), {'room_activity': 'active'})

    def test_temporary_launcher_and_offline_default(self):
        root = self.folder.resolve()
        (root / 'recordings').mkdir()
        (root / 'bin').mkdir()
        exe = root / 'bin' / 'ffmpeg.exe'
        exe.touch()
        (root / 'recorder.py').touch()
        args = ['--recorder', str(root), '--seconds', '600']
        with patch.object(listener, 'watch') as watch, patch.object(Path, 'read_text') as url:
            listener.main(args)
            watch.assert_called_once_with(root / 'recordings', exe, 600, None)
            url.assert_not_called()
            watch.reset_mock()
            url.return_value = 'https://example.invalid.ts.net/\n'
            listener.main(args + ['--test-den'])
            watch.assert_called_once_with(root / 'recordings', exe, 120, 'https://example.invalid.ts.net')

    def test_temporary_launcher_rejects_invalid_private_address(self):
        with patch.object(listener, 'watch') as watch, patch('sys.stderr'):
            for invalid in ['http://127.0.0.1:8000', 'https://example.invalid', 'https://user@host.ts.net']:
                with patch.object(Path, 'read_text', return_value=invalid), self.assertRaises(SystemExit) as error:
                    listener.main(['--test-den'])
                self.assertEqual(error.exception.code, 2)
            watch.assert_not_called()

    def test_watch_does_not_resend_old_sample(self):
        now = datetime.now()
        clock = [0]
        readings = [(now-timedelta(seconds=2), 'quiet'), (now-timedelta(seconds=1), 'active')]
        with (patch.object(listener, 'recent', side_effect=readings + [readings[0]] * 4),
              patch.object(listener.time, 'monotonic', side_effect=lambda: clock[0]),
              patch.object(listener.time, 'sleep', side_effect=lambda s: clock.__setitem__(0, clock[0]+s)),
              patch.object(listener.den_agent, 'report_room_activity', return_value=False) as report,
              patch('builtins.print')):
            listener.watch(self.folder, 'unused', 18, 'https://den.invalid')
        self.assertEqual([call.args[1] for call in report.call_args_list], ['quiet', 'active'])

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Optional FFmpeg integration')
    def test_encoded_file_and_open_ogg(self):
        exe = shutil.which('ffmpeg')
        generated = subprocess.run([exe, '-nostdin', '-loglevel', 'error', '-f', 's16le', '-ar', '8000',
                                    '-ac', '1', '-i', 'pipe:0', '-ac', '1', '-ar', '48000', '-c:a', 'libopus',
                                    '-f', 'ogg', 'pipe:1'], input=tone(32).tobytes(), stdout=subprocess.PIPE,
                                   check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.path.write_bytes(generated.stdout[:-200])
        self.assertEqual(listener.recent(self.folder, exe, START+timedelta(seconds=32))[1], 'active')
        (self.day/'2099-02-01_11-30-00_to_11-30-32.ogg').write_bytes(generated.stdout)
        data, failed = room.timeline(self.folder, START, START+timedelta(seconds=60))
        self.assertEqual(failed, 0)
        self.assertEqual(room.classify(data)[31], 1)
        self.assertTrue(np.isnan(data[32:]).all())
        rows = list(door_scan.scan(self.folder, START, START+timedelta(seconds=60)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['seconds'], 32)
