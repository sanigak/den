"""DOC: home_library#verification"""
from datetime import UTC, datetime
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .home_library import EXPORT_BYTES, MAX_BULLETINS, PAGE_SIZE
from .models import Item, MealPlan, Recipe
from .test_comments import identity_map, person_headers


@override_settings(DEN_ENV='development', DEN_DEVICE_MAP_FILE='', DEN_TV_LIBRARY_FILE='',
                   DEN_DISPLAY_TIME_ZONE='America/New_York')
class LibraryTests(TestCase):
    now = datetime(2026, 5, 12, 16, tzinfo=UTC)

    def setUp(self):
        self.url = reverse('control_library')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'synthetic.json'
        self.story = dict(id='birdwatching', desk='event', title='Spring <walk>', area='Local',
                          detail='Find the first herons', notice='Meet at noon', source='Park desk',
                          checked_at='2026-05-10T08:00:00-04:00', starts_at='2026-05-12T12:00:00-04:00',
                          expires_at='2026-05-13T12:00:00-04:00', url='https://example.org/omitted',
                          photo={'url': 'https://example.org/hidden'})

    def tv(self, **params):
        with self.settings(DEN_TV_LIBRARY_FILE=str(self.path)), patch('django.utils.timezone.now', return_value=self.now):
            return self.client.get(self.url, params)

    def test_only_admin_devices_can_read_the_file_or_household_history(self):
        users = self.path.with_name('devices.json')
        users.write_text(json.dumps(identity_map()))
        self.path.write_text(json.dumps([self.story]))
        with self.settings(DEN_HOME_ADMINS=['alex-node'], DEN_DEVICE_MAP_FILE=str(users),
                           DEN_TV_LIBRARY_FILE=str(self.path)):
            with patch('myapp.home_library.tv_snapshot') as read:
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.client.get(self.url, secure=True, **person_headers('sam')).status_code, 403)
                self.assertEqual(self.client.get(self.url, {'section': 'groceries'}, secure=True,
                                                 **person_headers('sam')).status_code, 403)
                read.assert_not_called()
            self.assertContains(self.client.get(self.url, secure=True, **person_headers('alex')), 'herons')
            with self.settings(DEN_ENV='lan'):
                self.assertEqual(self.client.get(self.url, secure=True, **person_headers('alex')).status_code, 403)

    def test_offline_export_uses_inclusive_start_exclusive_expiry_and_hides_urls(self):
        expired = dict(self.story, id='past', title='Past story', starts_at='2026-05-11T16:00:00Z',
                       expires_at='2026-05-12T16:00:00Z')
        upcoming = dict(self.story, id='future', title='Future story', starts_at='2026-05-12T16:00:01Z')
        data = json.dumps([expired, self.story, upcoming]).encode('utf-8-sig')
        self.path.write_bytes(data)
        response = self.tv()
        self.assertContains(response, 'Spring &lt;walk&gt;')
        self.assertNotContains(response, 'example.org')
        self.assertNotContains(response, 'synthetic.json')
        self.assertContains(response, 'May 12, 2026 · 12:00 p.m.')
        self.assertEqual([row['window'] for row in response.context['page']], ['Upcoming', 'Eligible', 'Expired'])
        self.assertContains(self.tv(q='HERONS', window='Expired'), 'Past story')
        self.assertNotContains(self.tv(window='Eligible'), 'Past story')
        self.assertContains(self.tv(q='absent'), 'No matching entries')
        self.assertEqual(self.path.read_bytes(), data)

    def test_invalid_exports_never_show_partial_results_or_paths(self):
        self.assertContains(self.client.get(self.url, {'section': 'tv'}), 'Connect a Den TV bulletin export')
        self.assertContains(self.tv(), 'could not read')
        for bad in (None, 'invalid', dict(self.story), dict(self.story, id='next', title='t' * 73),
                    dict(self.story, id='next', starts_at='2026-01-01'),
                    dict(self.story, id='next', expires_at='2025-01-01T12:00:00Z')):
            with self.subTest(bad=bad):
                self.path.write_text(json.dumps([self.story, bad]), encoding='utf8')
                response = self.tv()
                self.assertContains(response, 'could not read')
                self.assertNotContains(response, 'herons')
                self.assertNotContains(response, self.path.name)
        for payload in (b'\xff', b'{}', b'[' * 1200, b'[]' + b' ' * EXPORT_BYTES,
                        json.dumps([{}] * (MAX_BULLETINS + 1)).encode()):
            self.path.write_bytes(payload)
            self.assertContains(self.tv(), 'could not read')
        self.assertContains(self.tv(section='meals'), 'No archived meals')

    def test_removed_household_rows_are_searchable_and_read_only(self):
        flags = dict(removed_at=self.now, removed_device_id='hidden-node-id', removed_by='Demo editor')
        item = Item.objects.create(content='Tomatoes', category='Produce', removed_via='clear', **flags)
        Item.objects.create(content='Fresh tomatoes', category='Produce')
        recipe = Recipe.objects.create(name='New name', protein_type='chicken')
        Recipe.objects.create(name='Old soup', ingredients=['<Turnips>'], protein_type='veggie', **flags)
        MealPlan.objects.create(date='2026-05-12', recipe=recipe, recipe_name='Original name',
                                removed_via='exchange', **flags)
        MealPlan.objects.create(date='2026-05-12', recipe=recipe, recipe_name=recipe.name)
        MealPlan.objects.create(date='2026-05-13', plan_type='skip', **flags)
        page = self.client.get(self.url, {'q': 'produce'})
        self.assertContains(page, 'Tomatoes')
        self.assertContains(page, 'Clear list')
        self.assertContains(page, 'Demo editor')
        self.assertNotContains(page, 'hidden-node-id')
        self.assertNotContains(page, 'Fresh tomatoes')
        page = self.client.get(self.url, {'section': 'meals', 'q': '2026-05-12'})
        self.assertContains(page, 'Original name')
        self.assertNotContains(page, 'New name')
        self.assertContains(self.client.get(self.url, {'section': 'meals', 'q': 'skip'}), 'Skipped meal')
        page = self.client.get(self.url, {'section': 'recipes', 'q': 'veggie'})
        self.assertContains(page, '&lt;Turnips&gt;')
        self.assertContains(page, 'Old soup')
        self.assertNotContains(page, 'New name')
        self.assertEqual(self.client.head(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, {'restore': item.pk}).status_code, 405)
        item.refresh_from_db()
        self.assertEqual(item.removed_at, self.now)
        self.assertEqual(Item.objects.count(), 2)

    def test_paging_and_invalid_parameters(self):
        Item.objects.bulk_create([Item(content=f'Tea & cake {i}', removed_at=self.now)
                                  for i in range(PAGE_SIZE + 1)])
        response = self.client.get(self.url, {'section': 'groceries', 'q': 'tea & cake'})
        self.assertContains(response, 'q=tea+%26+cake&amp;page=2')
        self.assertNotContains(response, 'Tea &amp; cake 0')
        self.assertContains(self.client.get(self.url, {'page': 2}), 'Tea &amp; cake 0')
        self.assertEqual(self.client.get(self.url, {'page': 3}).status_code, 404)
        for invalid in ({'q': 't' * 101}, {'section': 'unknown'}, {'page': '-1'}, {'q': ['a', 'b']},
                        {'window': 'Expired'}, {'section': 'tv', 'window': 'Aired'}, {'path': 'secret.json'}):
            with self.subTest(params=invalid):
                self.assertEqual(self.client.get(self.url, invalid).status_code, 400)
