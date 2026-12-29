"""DOC: door_index#verification"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from .door_index import Chunk, coverage, index
else:
    from door_index import Chunk, coverage, index


START = datetime(2099, 1, 2)
END = START + timedelta(minutes=5)


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def add(self, name, folder='2099-01-02'):
        path = self.root / folder / (folder + '_' + name + '.ogg')
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'synthetic metadata test')
        return path

    def test_half_open_window_and_midnight(self):
        last = self.add('00-05-00_to_00-10-00')
        self.add('00-00-00_to_00-05-00')
        first = self.add('23-59-35_to_2099-01-02_00-00-25', '2099-01-01')
        self.add('23-55-00_to_2099-01-02_00-00-00', '2099-01-01')
        with patch.object(Path, 'open', side_effect=AssertionError('Read audio')):
            items = index(self.root, START, END)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].path, first)
        self.assertEqual(items[0].seconds, 50)
        self.assertNotIn(last, [item.path for item in items])
        self.assertEqual(coverage(items, START, END),
                         dict(files=2, seconds=300, overlap_seconds=25, gap_seconds=0, gaps=[]))

    def test_collisions_nested_overlap_and_trimmed_range(self):
        for name in ['00-00-02_to_00-00-08_10', '00-00-02_to_00-00-08_2',
                     '00-00-02_to_00-00-08', '00-00-05_to_00-00-06', '00-00-07_to_00-00-10']:
            self.add(name)
        items = index(self.root, START, END)
        result = coverage(reversed(items), START + timedelta(seconds=3.5), START + timedelta(seconds=9))
        self.assertEqual(result, dict(files=5, seconds=5.5, overlap_seconds=11, gap_seconds=0, gaps=[]))
        self.assertNotIn('.ogg', json.dumps(result))
        self.assertNotIn('.ogg', repr(items))

    def test_bad_names_and_spans_excluded(self):
        for name in ['00-00-00_in-progress', '00-01-13_in-progress_2', '00-00-00_to_00-00-00',
                     '00-01-00_to_00-00-59', '00-01-00_to_00-12-00', '00-00-00_to_00-01-01_1',
                     '00-01-60_to_00-02-00', '00-01-00_to_2099-02-30_00-01-59',
                     '00-00-00_to_00-05-00 copy', '00-01-00_to_00-01-02_03']:
            self.add(name)
        (self.root / '2099-01-02' / '2099-01-01_23-59-00_to_2099-01-02_00-01-00.ogg').touch()
        (self.root / '2099-01-02' / '2099-01-02_00-00-00_to_00-05-00.ogg').mkdir()
        self.assertEqual(index(self.root, START, END), [])
        self.assertEqual(coverage([], START, END), dict(
            files=0, seconds=0, gap_seconds=300, overlap_seconds=0,
            gaps=[['2099-01-02T00:00:00', '2099-01-02T00:05:00']]))

    def test_adjacent_files_and_missing_day(self):
        self.add('00-00-01_to_00-00-02')
        self.add('00-00-02_to_00-00-03')
        self.add('00-00-06_to_00-00-09')
        self.add('00-00-00_to_00-05-00', '2099-01-04')
        end = END + timedelta(days=2)
        items = index(self.root, START, end)
        report = coverage(items, START, end)
        self.assertEqual(report['files'], 4)
        self.assertEqual(report['seconds'], 305)
        self.assertEqual(report['gap_seconds'], 172795)
        self.assertEqual(report['gaps'], [
            ['2099-01-02T00:00:00', '2099-01-02T00:00:01'],
            ['2099-01-02T00:00:03', '2099-01-02T00:00:06'],
            ['2099-01-02T00:00:09', '2099-01-04T00:00:00']])
        self.assertEqual(coverage(items, END, START + timedelta(days=2))['files'], 0)

    def test_invalid_input_and_private_errors(self):
        for left, right in [(START, START), (END, START), (None, END),
                            (START.replace(tzinfo=timezone.utc), END)]:
            with self.assertRaises(ValueError):
                index(self.root, left, right)
            with self.assertRaises(ValueError):
                coverage([], left, right)
            with self.assertRaises(ValueError):
                Chunk(self.root, left, right)
        with self.assertRaises(ValueError):
            index(self.root / 'absent', START, END)
        self.add('00-00-00_to_00-05-00')
        with patch.object(Path, 'iterdir', side_effect=PermissionError('hidden path')):
            with self.assertRaises(ValueError) as error:
                index(self.root, START, END)
        self.assertNotIn('hidden path', str(error.exception))

    def test_skip_junctions_and_keep_ordinary_files(self):
        path = self.add('00-00-00_to_00-05-00')
        with patch.object(Path, 'is_junction', lambda item: item == path.parent):
            self.assertEqual(index(self.root, START, END), [])
        self.assertEqual(index(self.root, START, END), [Chunk(path, START, END)])

    def test_symlink_file_and_day(self):
        day = self.root / '2099-01-02'
        day.mkdir()
        (self.root / 'target').touch()
        try:
            (day / '2099-01-02_00-00-00_to_00-05-00.ogg').symlink_to(self.root / 'target')
            (self.root / '2099-01-03').symlink_to(day, target_is_directory=True)
        except OSError:
            self.skipTest('Creating symlinks requires platform support and local permission.')
        (day / '2099-01-03_00-00-00_to_00-05-00.ogg').touch()
        self.assertEqual(index(self.root, START, END + timedelta(days=1)), [])


if __name__ == '__main__':
    unittest.main()
