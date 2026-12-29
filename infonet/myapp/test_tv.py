"""DOC: den_tv#verification"""
from datetime import UTC, datetime, timedelta
import json
import os
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import HomeEvent, HouseholdProject, Item, MealPlan, ProjectComment, Recipe, Workout, WorkoutTVShare
from .test_comments import identity_map, person_headers
from .tv import LIMIT


@override_settings(DEN_DISPLAY_TIME_ZONE='America/New_York')
class ChannelTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 7, 7, 2, 0, tzinfo=UTC)
        self.today = self.now.date() - timedelta(days=1)
        self.clock = self.enterContext(patch('myapp.tv.timezone.now', return_value=self.now))
        self.file = Path(self.enterContext(TemporaryDirectory())) / 'program.json'
        self.enterContext(override_settings(DEN_TV_FEED_FILE=self.file))
        self.url = reverse('tv_program')
        self.publish()

    def publish(self, stories=(), prep=(), history=()):
        self.file.write_text(json.dumps(dict(version=1, stories=stories, prep=prep, history=history)), encoding='utf8')
        os.utime(self.file, (self.now.timestamp(), self.now.timestamp()))

    def story(self, desk='event', key='example', **kwargs):
        row = dict(kind='bulletin', desk=desk, label='Local', title='Sample', id=key, area='Nearby Queens',
                   source='Sample source', detail='Story copy', notice='Friday', link='https://example.org/a',
                   qr='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFAAH/VscvDQAAAABJRU5ErkJggg==',
                   checked_at=(self.now - timedelta(days=1)).isoformat(), starts_at=self.now.isoformat(),
                   expires_at=(self.now + timedelta(hours=1)).isoformat())
        return row | kwargs

    def feed(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return response.json()

    def test_read_only_page_and_program(self):
        self.assertEqual(reverse('tv'), '/tv/')
        self.assertEqual(self.url, '/tv/program/')
        self.assertContains(self.client.get('/'), 'href="/tv/"', count=2)
        page = self.client.get('/tv/')
        self.assertContains(page, 'data-program="/tv/program/"')
        self.assertNotContains(page, '127.0.0.1')
        self.assertNotContains(page, 'localhost')
        for path in ('/tv/', self.url):
            self.assertEqual(self.client.head(path).status_code, 200)
            self.assertEqual(self.client.post(path).status_code, 405)
        self.assertFalse(HomeEvent.objects.exists())

    def test_live_rows_skip_archived_entries_and_protect_unrelated_fields(self):
        dish = Recipe.objects.create(name='Beef stew', protein_type='beef', ingredients=['Carrots', 'Peas'], added_by='Private owner')
        hidden = Recipe.objects.create(name='Other', protein_type='beef', ingredients=['Private future ingredient'])
        MealPlan.objects.create(date=self.today + timedelta(days=4), recipe=hidden)
        MealPlan.objects.create(date=self.today, recipe=dish, removed_at=self.now)
        MealPlan.objects.create(date=self.today + timedelta(days=1), recipe=dish)
        MealPlan.objects.create(date=self.today + timedelta(days=2), plan_type='skip')
        Item.objects.create(content='Private purchase')
        Item.objects.create(content='Hidden', removed_at=self.now)
        self.publish(prep=[dict(recipe_id=str(dish.pk), days_before=1, message='Marinate')])
        feed = self.feed()
        self.assertEqual(feed['server_time'], self.now.timestamp())
        self.assertEqual(feed['date'], '2026-07-06')
        self.assertEqual(feed['seconds'], 30)
        self.assertEqual([card['kind'] for card in feed['cards']], ['meals', 'project', 'cat', 'cactus'])
        meals = feed['cards'][0]
        self.assertEqual([r['name'] for r in meals['rows']], ['Open dinner', 'Beef stew', 'Night off'])
        self.assertIn('Marinate', meals['rows'][0]['prep'][0])
        self.assertEqual(meals['rows'][1]['photo']['url'], '/static/den/tv/meals/stew.jpg')
        self.assertEqual([r['ingredients'] for r in meals['rows']], [[], ['Carrots', 'Peas'], []])
        self.assertGreaterEqual(len(meals['rows'][1]['photos']), 3)
        self.assertEqual(meals['groceries'], 1)
        self.assertNotIn('Private', json.dumps(feed))
        Item.objects.create(content='Another')
        self.assertEqual(self.feed()['cards'][0]['groceries'], 2)

    def test_project_docket_orders_next_milestone_once_per_active_project(self):
        create = HouseholdProject.objects.create
        finished = create(name='Private finished', is_completed=True, due_date=self.today)
        create(name='Private overdue', due_date=self.today - timedelta(days=1))
        create(name='Private undated', urgency=4)
        create(name='Private later', scheduled_start=self.today + timedelta(days=200))
        create(name='Later', scheduled_start=self.today + timedelta(days=65))
        create(name='Started', scheduled_start=self.today - timedelta(days=2), due_date=self.today + timedelta(days=6))
        first = create(name='First', scheduled_start=self.today, due_date=self.today + timedelta(days=1),
                       project_type='repair', assignees=['Sample'], estimated_days='1.5', description='Private notes')
        self.publish(history=[dict(id=str(finished.pk), lower='2026-07-01', upper='2026-07-02')])
        projects = self.client.get(self.url, {'v': 2}).json()['cards'][4]
        self.assertNotIn('options', projects)
        self.assertNotIn('Private', str(projects))
        self.assertEqual([(r['name'], r['status']) for r in projects['rows']],
                         [('First', 'Starts'), ('Started', 'Due'), ('Later', 'Starts')])
        row = projects['rows'][0]
        self.assertEqual(row['link'], f'/projects/{first.pk}/')
        self.assertEqual((row['assignees'], row['days'], row['category']), (['Sample'], 1.5, 'Repair'))
        self.assertEqual(projects['count'], 6)
        first.scheduled_start = self.today + timedelta(days=300)
        first.due_date = None
        first.save()
        self.assertEqual([r['name'] for r in self.feed()['cards'][1]['rows']], ['Started', 'Later', 'Private later'])

    def test_open_fallbacks_and_date_ties(self):
        self.assertEqual(self.feed()['cards'][1]['rows'], [])
        create = HouseholdProject.objects.create
        create(name='Undated')
        create(name='Late', due_date=self.today - timedelta(days=1))
        create(name='Start passed', scheduled_start=self.today - timedelta(days=2), urgency=4)
        self.assertEqual([r['status'] for r in self.feed()['cards'][1]['rows']],
                         ['Overdue', 'Past start', 'Unscheduled'])
        create(name='Routine', due_date=self.today)
        create(name='Important', due_date=self.today, urgency=3)
        self.assertEqual([r['name'] for r in self.feed()['cards'][1]['rows']], ['Important', 'Routine', 'Late'])

    def test_dish_images_are_local_unique_and_credited(self):
        from .tv_program import MEAL_PHOTOS, dish_photos
        self.assertEqual(dish_photos('Unknown dish'), [])
        for name, key in [('Chicken parmigiana', 'chicken-parm'), ('BBQ pulled chicken', 'pulled-chicken'),
                          ('Chipotle - Chick', 'chicken-bowl'), ('Chipotle - Barba', 'barbacoa'),
                          ('Taco/Taco Salad', 'taco'), ('Spicy Chicken', 'spicy-chicken')]:
            self.assertEqual(dish_photos(name), MEAL_PHOTOS[key])
        hashes = set()
        for photos in MEAL_PHOTOS.values():
            self.assertGreaterEqual(len(photos), 3)
            for photo in photos:
                self.assertRegex(photo['url'], r'^/static/den/tv/meals/[a-z0-9_-]+\.jpg$')
                self.assertTrue(photo['alt'] and photo['credit'])
                self.assertTrue(photo['page'].startswith('https://') and photo['license'].startswith('https://'))
                digest = hashlib.sha256((Path(__file__).parent / photo['url'].lstrip('/')).read_bytes()).digest()
                self.assertNotIn(digest, hashes)
                hashes.add(digest)

    def test_both_desks_only_eligible_stories_and_expiry(self):
        photo = dict(url='/assets/venues/forest.jpg', alt='Trees', credit='Photographer', page='https://example.org/')
        event = self.story(photo=photo, private='Not broadcast')
        future = self.story(key='later', starts_at=(self.now + timedelta(minutes=5)).isoformat())
        expired = self.story(key='early', starts_at=(self.now - timedelta(hours=2)).isoformat(),
                             expires_at=self.now.isoformat())
        self.publish([event, future, expired, self.story('marketing', 'other')])
        cards = self.feed()['cards']
        self.assertEqual([c['kind'] for c in cards], ['meals', 'bulletin', 'cat', 'project', 'cactus'])
        self.assertEqual([c['id'] for c in cards[1]['options']], ['example'])
        self.assertNotIn('Not broadcast', str(cards))
        self.assertNotIn('checked_at', str(cards))
        self.assertEqual(cards[1]['photo']['url'], '/static/den/tv/venues/forest.jpg')
        self.assertEqual([c['kind'] for c in cards[-1]['options']], ['bulletin', 'cactus'])
        self.clock.return_value = self.now + timedelta(hours=1)
        self.assertEqual(len(self.feed()['cards']), 4)
        self.assertIn('Story updates delayed', self.feed()['warnings'])

    def test_untrusted_links_or_payloads_fall_back_to_household(self):
        for invalid in [dict(link='javascript:alert(1)'), dict(qr='data:text/html,<b>'),
                        dict(link='https://name:pw@example.org/'), dict(label=None)]:
            self.publish([self.story(**invalid)])
            result = self.feed()
            self.assertEqual(len(result['cards']), 4)
            self.assertTrue(result['warnings'])
        self.publish([self.story(photo=dict(url='https://example.org/tracker.png'))])
        self.assertNotIn('tracker', str(self.feed()))
        for raw in (b'bad', b'[' * 1200, b'0' * (LIMIT + 1)):
            self.file.write_bytes(raw)
            self.assertEqual(len(self.feed()['cards']), 4)
        self.file.unlink()
        self.assertTrue(self.feed()['warnings'])

    def test_household_only_without_publication(self):
        with self.settings(DEN_TV_FEED_FILE=None):
            result = self.feed()
            self.assertFalse(result['warnings'])
            self.assertEqual(len(result['cards']), 4)
            self.assertNotIn('Sample', str(result))

    def test_new_channel_always_keeps_eight_slots_and_excludes_future_stories(self):
        guide = self.story('place', 'fh-guide-kitchen', area='Forest Hills')
        future = self.story(key='later', starts_at=(self.now + timedelta(minutes=1)).isoformat())
        self.publish([guide, future, self.story(), self.story('marketing', 'other')])
        response = self.client.get(self.url, {'v': 2})
        self.assertEqual(response['Cache-Control'], 'no-store')
        cards = response.json()['cards']
        self.assertEqual([s['kind'] for s in cards],
                         ['meals','bulletin','cat','guide','project','bulletin','trivia','scenery'])
        self.assertEqual([s['options'][0]['id'] for s in (cards[1], cards[3], cards[5])],
                         ['example', 'fh-guide-kitchen', 'other'])
        self.assertNotIn('later', str(cards))
        self.file.unlink()
        updated = self.client.get(self.url, {'v': 2}).json()
        self.assertEqual(len(updated['cards']), 8)
        self.assertEqual(updated['warnings'], ['Story updates unavailable'])

    def test_project_wins_use_this_local_week_only_with_separate_credits(self):
        def close(name, stamp, **attributes):
            return HouseholdProject.objects.create(name=name, completed_at=stamp, is_completed=True, **attributes)
        monday = datetime(2026, 7, 6, 4, tzinfo=UTC)
        close('Old', monday - timedelta(microseconds=1))
        close('Unknown', None)
        close('Future', self.now + timedelta(seconds=1))
        close('First', monday, assignees=['Alex'])
        item = close('Window box', self.now, completed_by='Sam', assignees=['Alex'],
                     description='Fill  with\n' + 'basil ' * 40)
        for i in range(4):
            ProjectComment.objects.create(project=item, author='Alex', body=str(i) + ' roots ' * 35,
                                          device_id='never-shown')
        cards = self.client.get(self.url, {'v': 2}).json()['cards']
        self.assertEqual(len(cards), 8)
        self.assertEqual(cards[-1]['kind'], 'scenery')
        wins = cards[-1]['wins']
        self.assertEqual([win['title'] for win in wins], ['Window box', 'First'])
        latest, first = wins
        self.assertEqual((first['closed_by'], first['assigned']), ('', 'Alex'))
        self.assertEqual((latest['date'], latest['closed_by'], latest['assigned']), ('2026-07-06', 'Sam', ''))
        self.assertTrue(latest['detail'].startswith('Fill with basil'))
        self.assertLessEqual(len(latest['detail']), 155)
        self.assertEqual(latest['comment_count'], 4)
        self.assertEqual([c['text'][0] for c in latest['comments']], list('321'))
        self.assertTrue(all(c['author'] == 'Alex' and len(c['text']) <= 120 for c in latest['comments']))
        self.assertNotIn('never-shown', str(wins))
        self.assertNotIn('Window box', str(self.feed()))
        self.client.post(f'/projects/{item.pk}/completion/', {'is_completed': 'false'})
        updated = self.client.get(self.url, {'v': 2}).json()['cards']
        self.assertNotIn('Window box', str(updated[-1]))
        self.assertEqual(updated[4]['rows'][0]['name'], 'Window box')

    def test_gym_wins_follow_device_and_sharing_on_every_refresh(self):
        registry = self.file.with_name('registry.json')
        registry.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(registry)))
        for name in ['Alex', 'Sam']:
            Workout.objects.create(athlete=name, focus='push', started_at=self.now - timedelta(hours=1),
                                   finished_at=self.now, mix=0,
                                   lifts=[dict(key='bench', sets=[dict(lb=120, reps=5)], reason='private-plan')])

        def highlights(**headers):
            feed = self.client.get(self.url, {'v': 2, 'athlete': 'Sam'}, secure=True, **headers).json()
            self.assertNotIn('private-plan', str(feed))
            self.assertEqual(feed['cards'][2]['kind'], 'cat')
            return [card['athlete'] for card in feed['cards'][2].get('wins', [])]

        self.assertEqual(set(highlights(**person_headers())), {'Alex'})
        WorkoutTVShare.objects.create(athlete='Sam')
        self.assertEqual(highlights(**person_headers()), ['Alex', 'Sam', 'Alex', 'Sam'])
        self.assertEqual(set(highlights(**person_headers('sam'))), {'Sam'})
        self.assertEqual(highlights(), [])
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(highlights(**person_headers()), [])
        WorkoutTVShare.objects.all().delete()
        self.assertEqual(set(highlights(**person_headers())), {'Alex'})

    def test_two_local_stories_get_separate_turns(self):
        self.publish([self.story(), self.story(key='second')])
        cards = self.client.get(self.url, {'v': 2}).json()['cards']
        self.assertEqual([(cards[i]['stride'], cards[i]['offset']) for i in (1, 5)], [(2, 0), (2, 1)])
        self.publish([self.story()])
        self.assertFalse(self.client.get(self.url, {'v': 2}).json()['cards'][5]['options'])

    def test_static_library_and_sources(self):
        url = reverse('tv_library')
        self.assertEqual(self.client.post(url).status_code, 405)
        response = self.client.get(url)
        self.assertEqual(response['Cache-Control'], 'no-store')
        data = response.json()
        self.assertEqual(set(data), {'trivia', 'guide', 'cat', 'scenery'})
        self.assertGreaterEqual(len(data['trivia']), 200)
        self.assertGreaterEqual(len(data['scenery']), 100)
        self.assertGreaterEqual(len(data['guide']), 25)
        for kind, deck in data.items():
            key = 'question' if kind == 'trivia' else 'title'
            self.assertEqual(len({r[key].casefold() for r in deck}), len(deck))
            for row in deck:
                self.assertTrue(row[key] and row['detail'])
                if kind == 'trivia':
                    self.assertTrue(row['answer'] and row['category'])
                if kind == 'guide':
                    self.assertTrue(row['qr'].startswith('data:image/png;base64,iVBOR'))
                    self.assertTrue(row['link'].startswith('https://'))
        digests = set()
        for row in data['cat'] + data['scenery']:
            photo = row['photo']
            self.assertTrue(photo['page'].startswith('https://'))
            self.assertTrue(photo['credit'] and photo['alt'])
            self.assertRegex(photo['url'], r'^/static/den/tv/(?:cats/|scenery/)?[a-z0-9_-]+\.(jpg|png)$')
            artwork = Path(__file__).parent / photo['url'].lstrip('/')
            digest = hashlib.sha256(artwork.read_bytes()).digest()
            self.assertNotIn(digest, digests)
            digests.add(digest)
