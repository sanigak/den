"""DOC: den_tv_export#verification"""
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import export_den_tv as export
else:
    import export_den_tv as export


NOW = datetime(2024, 4, 5, 10, tzinfo=timezone.utc)
URL = 'https://news.example.invalid/visit'
PHOTO = {'url': 'https://pictures.example.invalid/photo.jpg', 'alt': 'Sample picture',
         'page': 'https://pictures.example.invalid/credit', 'credit': 'External photographer'}


def story(key='example', **changes):
    row = dict(id=key, desk='place', area='Nearby Queens', title='Sample exhibit', detail='A quiet visit.',
               notice='Free admission', source='Example museum', url=URL, starts_at='2024-04-01T01:00:00Z',
               checked_at='2024-03-29T09:00:00Z', expires_at='2024-04-30T09:00:00Z')
    return {**row, **changes}


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (export.STATION / 'bulletins.py').is_file():
            raise unittest.SkipTest('Den TV source is unavailable.')
        try:
            cls.desk, cls.program = export._modules()
        except ModuleNotFoundError:
            raise unittest.SkipTest('Den TV bulletin dependencies are unavailable.')

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / 'synthetic'
        self.source.mkdir()
        self.destination = self.root / 'snapshot.json'
        self.catalog = self.source / 'bulletins.local.sqlite3'
        self.prep = self.source / 'prep.local.json'
        self.history = self.source / 'project-history.local.sqlite3'
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('Network access')))

    def snapshot(self):
        return export._snapshot(self.source, NOW, self.desk, self.program)

    def bulletins(self, rows):
        with closing(sqlite3.connect(self.catalog)) as db, db:
            db.execute('CREATE TABLE bulletins(id TEXT PRIMARY KEY, story TEXT NOT NULL)')
            db.executemany('INSERT INTO bulletins VALUES (?, ?)',
                           [(row['id'], json.dumps(row)) for row in rows])

    def observations(self, rows):
        with closing(sqlite3.connect(self.history)) as db, db:
            db.execute('CREATE TABLE observations(id TEXT PRIMARY KEY, last_active TEXT, first_done TEXT)')
            db.executemany('INSERT INTO observations VALUES (?, ?, ?)', rows)

    def cli(self):
        with (patch.object(export, '_modules', return_value=(self.desk, self.program)),
              patch.object(export, 'STATION', self.source),
              redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()) as stderr):
            code = export.main(['--destination', str(self.destination)])
        return code, stdout.getvalue() + stderr.getvalue()

    def test_missing_inputs_leave_no_files_and_return_empty_lists(self):
        self.assertEqual(self.cli(), (0, ''))
        self.assertEqual(list(self.source.iterdir()), [])
        self.assertEqual(json.loads(self.destination.read_bytes()),
                         {'version': 1, 'stories': [], 'prep': [], 'history': []})

    def test_station_order_time_bounds_qr_and_photo_policy(self):
        self.bulletins([
            story('local-future', area='Forest Hills', venue='forest', starts_at='2024-04-20T01:20:00-04:00'),
            story('local-expired', expires_at='2024-04-05T06:00:00-04:00'),
            story('local-old', checked_at='2024-03-20T09:00:00Z', photo=PHOTO, secret='private'),
            story('local-new'), story('local-new-b'),
            story('other', desk='reminder', area='', url='', checked_at='2024-04-04T12:00:00Z')])
        before = self.catalog.read_bytes()
        cards = self.snapshot()['stories']
        self.assertEqual(self.catalog.read_bytes(), before)
        self.assertEqual([r['id'] for r in cards],
                         ['local-future', 'local-new', 'local-new-b', 'local-old', 'other'])
        self.assertEqual(cards[0]['starts_at'], '2024-04-20T05:20:00+00:00')
        self.assertEqual(cards[0]['checked_at'], '2024-03-29T09:00:00+00:00')
        self.assertEqual(cards[0]['photo']['url'], '/assets/venues/forest.jpg')
        self.assertEqual(cards[0]['photo']['credit'], self.desk.VENUES['forest']['credit'])
        self.assertEqual(cards[0]['label'], self.desk.DESKS['place'])
        self.assertEqual(cards[0]['qr'], self.desk.qr_image(URL))
        self.assertEqual(cards[0]['link'], URL)
        self.assertNotIn('photo', cards[3])
        self.assertNotIn('qr', cards[-1])
        self.assertNotIn('link', cards[-1])
        for omitted in ('private', 'pictures.example.invalid', 'local-expired'):
            self.assertNotIn(omitted, json.dumps(cards))

    def test_only_complete_project_bounds_and_trimmed_prep(self):
        self.prep.write_text(json.dumps([dict(recipe_id=7, message='  Préparer  ', days_before=3,
                                               private='not exported')]), encoding='utf-8')
        self.observations([('/projects/9/edit/', '2023-11-07', '2023-11-08'),
                           ('/projects/1/', '2023-11-07', '2023-11-07'),
                           ('/projects/2/', None, '2023-11-07'), ('/projects/3/', '2023-11-07', None),
                           ('/unrelated/4/', '2023-01-01', '2023-02-01'),
                           ('/projects/5/?x=1', '2023-01-01', '2023-02-01')])
        before = self.history.read_bytes()
        self.assertEqual(self.cli(), (0, ''))
        data = json.loads(self.destination.read_text(encoding='utf-8'))
        self.assertEqual(data['prep'], [{'recipe_id': '7', 'message': 'Préparer', 'days_before': 3}])
        self.assertEqual(data['history'], [
            {'id': '1', 'lower': '2023-11-07', 'upper': '2023-11-07'},
            {'id': '9', 'lower': '2023-11-07', 'upper': '2023-11-08'}])
        self.assertEqual(self.history.read_bytes(), before)

    def test_reject_corrupt_sources_preserve_existing_snapshot_and_redact_errors(self):
        self.assertEqual(self.cli(), (0, ''))
        previous = self.destination.read_bytes()
        for path in (self.prep, self.history, self.catalog):
            path.write_text('private contents', encoding='utf-8')
            code, text = self.cli()
            self.assertEqual(code, 1)
            self.assertNotIn('private contents', text)
            self.assertNotIn(str(self.root), text)
            self.assertEqual(self.destination.read_bytes(), previous)
            path.unlink()
        self.observations([('/projects/3/', '2024-03-12', '2024-02-01')])
        self.assertEqual(self.cli()[0], 1)
        self.assertEqual(self.destination.read_bytes(), previous)

    def test_reject_inconsistent_project_ranges_and_malformed_story(self):
        self.observations([('/projects/3/', '2024-03-12', '2024-03-23'),
                           ('/projects/3/edit/', '2024-03-11', '2024-03-22')])
        with self.assertRaises(ValueError):
            self.snapshot()
        self.history.unlink()
        self.bulletins([story(url='http://example.invalid')])
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_publication_rejects_unrelated_or_invalid_destinations(self):
        for destination in (Path('local.json'), self.root / 'bad.txt', self.root / 'absent' / 'new.json'):
            with self.assertRaises(ValueError):
                export._publish(destination, self.snapshot(), self.desk)
        for original in (b'{}', b'{"version":1,"private":"data"}', b'not json',
                         b'{"version":1,"stories":[],"history":[],"prep":[],"prep":[]}'):
            self.destination.write_bytes(original)
            self.assertEqual(self.cli()[0], 1)
            self.assertEqual(self.destination.read_bytes(), original)

    def test_atomic_replacement_failure_and_size_limit(self):
        self.assertEqual(self.cli(), (0, ''))
        previous = self.destination.read_bytes()
        self.prep.write_text('[{"recipe_id":"1","message":"Sample","days_before":1}]', encoding='utf-8')
        with patch.object(export.os, 'replace', side_effect=PermissionError('private')):
            self.assertEqual(self.cli()[0], 1)
        self.assertEqual(list(self.root.glob('.den-tv-*')), [])
        self.assertEqual(self.destination.read_bytes(), previous)
        with patch.object(export, 'MAX_BYTES', len(previous)):
            self.assertEqual(self.cli()[0], 1)
        self.assertEqual(self.destination.read_bytes(), previous)
        self.assertEqual(self.cli(), (0, ''))
        self.assertNotEqual(self.destination.read_bytes(), previous)

    def test_capacity_limits(self):
        for section, count in [('stories', 501), ('prep', 501), ('history', 5001)]:
            data = self.snapshot()
            data[section] = [{}] * count
            with self.assertRaises(ValueError):
                export._validate(data, self.desk)

    def test_reject_malformed_assets_and_unusable_prep_fields(self):
        self.bulletins([story(venue='market')])
        data = self.snapshot()
        card = data['stories'][0]
        for bad in (dict(qr='data:image/png;base64,invalid'), dict(private='notes'),
                    dict(photo={**card['photo'], 'url': '/assets/venues/../photo.jpg'}),
                    dict(photo={**card['photo'], 'credit': 'x'*141})):
            with self.assertRaises(ValueError):
                export._validate({**data, 'stories': [{**card, **bad}]}, self.desk)
        for recipe, message in (('1'*20, 'test'), ('1', 'two\nlines')):
            self.prep.write_text(json.dumps([dict(recipe_id=recipe, days_before=1, message=message)]))
            with self.assertRaises(ValueError):
                self.snapshot()


if __name__ == '__main__':
    unittest.main()
