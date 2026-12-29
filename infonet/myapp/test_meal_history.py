from contextlib import closing
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
from runpy import run_path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings

from .models import Item, MealPlan, Recipe
from .test_comments import identity_map, person_headers


class MealHistoryTests(TestCase):
    def setUp(self):
        self.recipe = Recipe.objects.create(name='Test soup', ingredients=['Carrots'])
        self.other = Recipe.objects.create(name='Test curry', ingredients=['Rice'])
        self.month = '/planner/?year=2026&month=3'
        self.meal_date = '2026-03-03'

    def post(self, action, data, actor='alex'):
        response = self.client.post(f'/planner/{action}/', data, secure=True, **person_headers(actor))
        self.assertEqual(response.status_code, 302)
        return response

    def test_inclusive_range_archives_once_and_frees_dates(self):
        self.post('regenerate', {'start_date': '2026-03-01', 'num_days': 4})
        self.post('swap', {'date': self.meal_date, 'recipe_id': self.other.pk})
        self.post('skip', {'date': '2026-03-02'})
        active = MealPlan.objects.active()
        self.assertEqual(active.get(date='2026-03-02').plan_type, 'skip')
        self.assertEqual(active.get(date=self.meal_date).plan_type, 'manual')
        with self.assertRaises(IntegrityError), transaction.atomic():
            MealPlan.objects.create(date=self.meal_date, recipe=self.recipe)
        payload = {'scope': 'range', 'start_date': '2026-03-02', 'end_date': self.meal_date,
                   'calendar_month': '2026-03-01'}
        response = self.post('clear', payload)
        self.assertEqual(response.url, self.month)
        self.assertContains(self.client.get(self.month), 'Removed 2 calendar entries.')
        archived = MealPlan.objects.filter(removed_via='range')
        self.assertEqual(set(archived.values_list('plan_type', flat=True)), {'manual', 'skip'})
        times = list(archived.values_list('removed_at', flat=True))
        self.assertEqual(times[0], times[1])
        self.assertEqual(list(active.values_list('date', flat=True)),
                         [date(2026, 3, 1), date(2026, 3, 4), date(2026, 3, 5)])
        self.post('clear', payload)
        self.assertContains(self.client.get(self.month), 'No planned meals or skip days matched.')
        self.assertEqual(list(archived.values_list('removed_at', flat=True)), times)
        self.post('add-to-shopping', payload)
        self.assertFalse(Item.objects.exists())
        self.post('swap', {'date': self.meal_date, 'recipe_id': self.recipe.pk})
        self.post('add-to-shopping', {'start_date': self.meal_date, 'end_date': self.meal_date})
        self.assertEqual(Item.objects.get().content, 'Carrots (Test soup)')
        self.assertEqual(archived.count(), 2)
        self.assertEqual(active.get(date=self.meal_date).recipe, self.recipe)

    @override_settings(DEN_DISPLAY_TIME_ZONE='America/New_York')
    def test_future_starts_after_household_today_and_all_includes_past(self):
        self.post('regenerate', {'start_date': '2026-03-01', 'num_days': 4})
        instant = datetime(2026, 3, 4, 2, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=instant):
            self.assertEqual(self.client.get(self.month).context['today'], date(2026, 3, 3))
            self.post('clear', {'scope': 'future', 'start_date': 'invalid'})
        self.assertEqual(MealPlan.objects.get(removed_via='future').date, date(2026, 3, 4))
        self.post('clear', {'scope': 'all'})
        self.assertFalse(MealPlan.objects.active().exists())
        self.assertEqual(MealPlan.objects.filter(removed_via='all').count(), 3)
        self.assertEqual(MealPlan.objects.count(), 4)
        self.assertEqual(Recipe.objects.count(), 2)

    def test_invalid_clear_leaves_every_entry_active(self):
        self.post('regenerate', {'start_date': self.meal_date, 'num_days': 1})
        for data in ({}, {'scope': 'other'}, {'scope': 'range'}, {'scope': 'all', 'calendar_month': 'invalid'},
                     {'scope': 'range', 'start_date': '2101-01-01', 'end_date': '2101-01-01'},
                     {'scope': 'range', 'start_date': self.meal_date, 'end_date': '2026-03-02'}):
            with self.subTest(data=data):
                self.assertEqual(self.client.post('/planner/clear/', data).status_code, 400)
                self.assertEqual(MealPlan.objects.active().count(), 1)

    def test_verified_actors_follow_generation_swaps_shifts_and_recipe_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / 'devices.json'
            registry.write_text(json.dumps(identity_map()))
            with self.settings(DEN_DEVICE_MAP_FILE=str(registry)):
                self.post('regenerate', {'start_date': self.meal_date, 'num_days': 1})
                original = MealPlan.objects.get()
                self.post('regenerate', {'start_date': self.meal_date, 'num_days': 1}, 'sam')
                regenerated = MealPlan.objects.active().get()
                swap = {'date': self.meal_date, 'recipe_id': self.recipe.pk, 'added_by': 'forged'}
                self.post('swap', swap)
                pinned = MealPlan.objects.active().get()
                self.post('swap', swap, 'sam')
                self.post('skip', {'date': self.meal_date}, 'sam')
                shifted = MealPlan.objects.active().get(plan_type='manual')
                skip = MealPlan.objects.active().get(plan_type='skip')
                self.post('skip', {'date': self.meal_date})
                deleted = self.client.post(f'/recipes/{self.recipe.pk}/delete/', secure=True, **person_headers())
                self.assertEqual(deleted.status_code, 302)
                self.post('clear', {'scope': 'all', 'removed_by': 'forged'}, 'sam')
        self.assertEqual(MealPlan.objects.count(), 5)
        for row, added, adder, removed, remover in (
            (original, 'generate', 'Alex', 'regenerate', 'Sam'),
            (regenerated, 'generate', 'Sam', 'swap', 'Alex'),
            (pinned, 'swap', 'Alex', 'shift', 'Sam'),
            (shifted, 'shift', 'Sam', 'recipe_delete', 'Alex'),
            (skip, 'skip', 'Sam', 'all', 'Sam'),
        ):
            row.refresh_from_db()
            self.assertEqual((row.added_via, row.added_by, row.added_device_id),
                             (added, adder, adder.lower() + '-node'))
            self.assertEqual((row.removed_via, row.removed_by, row.removed_device_id),
                             (removed, remover, remover.lower() + '-node'))
            self.assertGreaterEqual(row.removed_at, row.created_at)
        self.assertEqual((pinned.date, shifted.date), (date(2026, 3, 3), date(2026, 3, 4)))
        self.assertEqual(shifted.shifted_from_id, pinned.pk)
        self.assertEqual((pinned.recipe_id, pinned.recipe_name), (self.recipe.pk, 'Test soup'))

    def test_unknown_actor_and_failed_replacement(self):
        self.client.post('/planner/swap/', {'date': self.meal_date, 'recipe_id': self.recipe.pk,
                                           'added_by': 'forged', 'added_device_id': 'forged'})
        with patch.object(MealPlan.objects, 'bulk_create', side_effect=RuntimeError('Synthetic failure')):
            with self.assertRaises(RuntimeError):
                self.client.post('/planner/skip/', {'date': self.meal_date})
        self.assertEqual(MealPlan.objects.active().get().recipe, self.recipe)
        self.client.post('/planner/clear/', {'scope': 'range', 'start_date': self.meal_date,
                                            'end_date': self.meal_date, 'removed_by': 'forged'})
        row = MealPlan.objects.get()
        self.assertEqual((row.added_by, row.added_device_id, row.removed_by, row.removed_device_id), ('', '', '', ''))
        self.assertEqual((row.added_via, row.removed_via), ('swap', 'range'))


class MealMigrationTests(SimpleTestCase):
    def test_legacy_meals_match_restore_fingerprint_after_upgrade(self):
        fingerprint = run_path(str(settings.BASE_DIR.parent / 'deploy/maintenance.py'))['fingerprint']
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, DEN_DATA_DIR=directory, DEN_ENV='development', DEN_AI_ENABLED='0')
            manage = [sys.executable, '-B', str(settings.BASE_DIR / 'manage.py'), 'migrate', 'myapp']
            subprocess.run(manage + ['0012', '--noinput'], env=env, check=True, capture_output=True)
            path = Path(directory) / 'db.sqlite3'
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO myapp_recipe VALUES (1, 'Soup', 'veggie', '[]', 1)")
                db.execute("INSERT INTO myapp_mealplan (date,plan_type,recipe_id) VALUES ('2026-03-03','manual',1)")
                db.execute("INSERT INTO myapp_mealplan (date,plan_type) VALUES ('2026-03-04','skip')")
                db.commit()
            before = fingerprint(path)
            subprocess.run(manage + ['0013', '--noinput'], env=env, check=True, capture_output=True)
            self.assertEqual(before, fingerprint(path))
            subprocess.run(manage + ['0014', '--noinput'], env=env, check=True, capture_output=True)
            self.assertEqual(before, fingerprint(path))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT created_at, added_by, removed_at FROM myapp_recipe').fetchone(),
                                 (None, '', None))
                self.assertEqual(db.execute('SELECT id,recipe_name,created_at,removed_at,added_via '
                                            'FROM myapp_mealplan ORDER BY id').fetchall(),
                                 [(1, 'Soup', None, None, ''), (2, '', None, None, '')])
                db.execute("UPDATE myapp_mealplan SET removed_at=CURRENT_TIMESTAMP, removed_via='all'")
                db.commit()
            self.assertNotEqual(before['myapp_mealplan'], fingerprint(path)['myapp_mealplan'])
