"""DOC: workouts#verification"""
from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
from runpy import run_path
import sqlite3
import tempfile
import time

from django.conf import settings
from django.core.management import call_command, CommandError
from django.db import connection, IntegrityError, transaction
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

from .lift_guides import GUIDES
from .models import Workout, WorkoutTVShare
from .test_comments import identity_map, person_headers
from .training import (CATALOG, FOCUS_GROUPS, LOAD_FAMILIES, MAX_SETS, PLANS, TIMINGS, plan_keys,
                       plan_lift, swap_groups, target)
from .workout_records import LiftRecords, estimated_max


class PrescriptionTests(SimpleTestCase):
    def test_each_duration_keeps_the_split_and_default_mix(self):
        self.assertEqual(list(TIMINGS), list(range(30, 181, 30)))
        for focus, mixes in PLANS.items():
            for mix, original in enumerate(mixes):
                previous = set()
                for minutes, timing in TIMINGS.items():
                    with self.subTest(focus=focus, mix=mix, minutes=minutes):
                        keys = plan_keys(focus, mix, timing)
                        self.assertEqual(len(keys), timing.lifts)
                        self.assertEqual(len(set(keys)), len(keys))
                        self.assertTrue(previous < set(keys))
                        previous = set(keys)
                        if minutes == 90:
                            self.assertEqual(keys, original)
                        self.assertGreater(timing.transitions, 0)
                        groups = {CATALOG[key].group for key in keys}
                        self.assertLessEqual(groups, FOCUS_GROUPS[focus])
                        if focus == 'legs':
                            self.assertEqual(len({'deadlift', 'rdl', 'db_rdl'}.intersection(keys)), 1)
                            self.assertTrue({'Posterior chain', 'Quads', 'Calves'} <= groups)
                            if minutes >= 60:
                                self.assertEqual(groups, FOCUS_GROUPS[focus])
                        elif focus == 'push':
                            self.assertTrue({'Chest', 'Upper chest', 'Lower chest'}.intersection(groups))
                            self.assertTrue({'Front delts', 'Triceps'} <= groups)
                        else:
                            self.assertTrue({'Lats', 'Mid-back'}.intersection(groups))
                            self.assertTrue({'Rear delts', 'Biceps'} <= groups)
                            if minutes >= 60:
                                self.assertTrue({'Lats', 'Mid-back', 'Upper traps'} <= groups)

    def test_display_units_by_equipment(self):
        for exercise in CATALOG.values():
            if exercise.equipment == 'Barbell':
                self.assertEqual(exercise.unit, 'lb')
        self.assertEqual(CATALOG['db_bench'].unit, 'lb each')
        self.assertEqual(CATALOG['chest'].unit, 'lb on machine')
        self.assertEqual(CATALOG['pushdown'].unit, 'lb on stack')

    def test_catalog_and_rotation(self):
        self.assertEqual(set(PLANS), set(Workout.Focus.values))
        self.assertEqual(list(PLANS), ['push', 'pull', 'legs'])
        for focus, choices in PLANS.items():
            self.assertEqual(len(set(choices)), 4)
            for keys in choices:
                self.assertEqual(len(keys), 7)
                self.assertEqual(len(set(keys)), 7)
                for key in keys:
                    self.assertIn(CATALOG[key].group, FOCUS_GROUPS[focus])
                    self.assertTrue(CATALOG[key].unit)
                    self.assertLess(CATALOG[key].low, CATALOG[key].high)

    def test_split_coverage_and_variation(self):
        for focus, choices in PLANS.items():
            groups = set()
            for keys in choices:
                muscles = {CATALOG[key].group for key in keys}
                groups.update(muscles)
                if focus == 'push':
                    self.assertTrue({'Chest', 'Front delts', 'Triceps'} <= muscles)
                    self.assertTrue({'ohp', 'db_press', 'machine_press', 'arnold'}.intersection(keys))
                elif focus == 'pull':
                    self.assertTrue({'Lats', 'Mid-back', 'Rear delts', 'Upper traps', 'Biceps'} <= muscles)
                    self.assertTrue({'shrug', 'bar_shrug', 'cable_shrug'}.intersection(keys))
                else:
                    self.assertEqual(muscles, FOCUS_GROUPS['legs'])
                    self.assertEqual(len({'deadlift', 'rdl', 'db_rdl'}.intersection(keys)), 1)
            self.assertEqual(groups, FOCUS_GROUPS[focus])
            self.assertGreaterEqual(len(set().union(*choices)), 14)
        for key in CATALOG:
            self.assertLessEqual(sum(CATALOG[key].group in group for group in FOCUS_GROUPS.values()), 1)

    def test_comparable_variation_never_mixes_equipment_or_overrides_exact_data(self):
        for family in LOAD_FAMILIES:
            self.assertEqual(len({CATALOG[key].equipment for key in family}), 1)
        now = timezone.now()
        bench = [{'lb': 135, 'reps': 8}] * 3
        latest = {'bench': (bench, now)}
        self.assertEqual(plan_lift('incline_bar', latest)['lb'], 105)
        self.assertIsNone(plan_lift('incline', latest)['lb'])
        self.assertIsNone(plan_lift('deadlift', latest)['lb'])
        latest['incline_bar'] = ([{'lb': 85, 'reps': 6}], now)
        self.assertEqual(plan_lift('incline_bar', latest)['lb'], 85)
        latest = {'bench': (bench, now - timedelta(days=44))}
        self.assertIsNone(plan_lift('decline', latest)['lb'])

    def test_swaps_group_by_movement_then_muscle_before_remainder(self):
        for key in CATALOG:
            similar, others = swap_groups(key, {key})
            self.assertEqual(set(similar[1]) | set(others[1]), set(CATALOG) - {key})
            self.assertFalse(set(similar[1]) & set(others[1]))
        bench = dict(swap_groups('bench', {'bench', 'incline'}))
        self.assertIn('incline_bar', bench['Similar muscles'])
        self.assertIn('fly', bench['Similar muscles'])
        self.assertLess(bench['Similar muscles'].index('db_bench'), bench['Similar muscles'].index('fly'))
        self.assertIn('ohp', bench['Everything else'])
        self.assertNotIn('incline', bench['Similar muscles'] + bench['Everything else'])
        self.assertIn('reverse_fly', dict(swap_groups('face', set()))['Similar muscles'])
        self.assertIn('ohp', dict(swap_groups('face', set()))['Everything else'])

    def test_estimates_and_exact_weight_records(self):
        self.assertEqual(estimated_max(135, 10), 180)
        self.assertEqual(estimated_max(155, 1), 155)
        self.assertEqual(estimated_max(30, 15), 45)
        self.assertIsNone(estimated_max(30, 16))
        self.assertIsNone(estimated_max(0, 10))
        record = LiftRecords()
        def attempt(lb, reps, date=1):
            return record.count_set(dict(lb=lb, reps=reps), date)
        self.assertEqual(attempt(90, 10), {'one_rm': 120, 'prior_rm': None})
        self.assertEqual(attempt(100, 6), {})
        self.assertEqual(attempt(100, 7), {'one_rm': 100 * 37 / 30, 'prior_rm': 120, 'prior_reps': 6})
        self.assertEqual(attempt(100, 7, 2), {})
        self.assertEqual(record.by_weight[100]['day'], 1)
        self.assertEqual(attempt(30.5, 16), {})
        self.assertEqual(attempt(30.5, 22), {'prior_reps': 16})
        self.assertEqual(attempt(30, 13), {})
        self.assertEqual(record.by_weight[30.5]['reps'], 22)
        self.assertEqual(record.best['lb'], 100)

    def test_winning_loads_never_count_ties(self):
        record = LiftRecords()
        self.assertEqual(record.winning_loads(), [])
        for lb, reps in [(100, 1), (135, 10), (165, 6), (32.5, 11), (.5, 3), (2000, 15)]:
            record = LiftRecords()
            record.count_set(dict(lb=lb, reps=reps), None)
            loads = record.winning_loads()
            self.assertEqual(len(loads), 15)
            self.assertEqual(loads[reps - 1], lb + .5)
            for n, load in enumerate(loads, 1):
                self.assertGreater(estimated_max(load, n), record.best['estimate'])
                self.assertLessEqual(estimated_max(load - .5, n) or 0, record.best['estimate'])

    def test_targets_follow_verified_work(self):
        def next_target(reps, lb=135, key='bench', days=0):
            weights = lb if isinstance(lb, list) else [lb] * len(reps)
            sets = [dict(lb=w, reps=r) for w, r in zip(weights, reps)]
            return target(CATALOG[key], sets, timezone.now() - timedelta(days=days))[:2]
        self.assertEqual(next_target([]), (None, 6))
        self.assertEqual(next_target([8, 8, 7]), (135, 8))
        self.assertEqual(next_target([9, 10, 10]), (135, 10))
        self.assertEqual(next_target([10, 10, 10]), (140, 6))
        self.assertEqual(next_target([10, 10, 10, 5]), (130, 6))
        self.assertEqual(next_target([10, 10, 10], [135, 130, 125]), (125, 10))
        self.assertEqual(next_target([10, 10]), (135, 10))
        self.assertEqual(next_target([10, 10, 10], days=43), (120, 6))
        self.assertEqual(next_target([12] * 3, 30, 'incline'), (32.5, 8))
        self.assertEqual(next_target([12] * 3, 10, 'incline'), (10, 12))
        self.assertEqual(next_target([10] * 3, 2000), (2000, 10))


class SessionTests(TestCase):
    def setUp(self):
        self.home = '/fitness/'
        self.start = self.home + 'start/'
        self.history = self.home + 'history/'

    def begin(self, **data):
        self.assertRedirects(self.client.post(self.start, data), self.home)
        self.session = Workout.objects.get(finished_at=None)
        self.url = f'{self.home}{self.session.pk}/'

    def change(self, action, status=302, **values):
        data = {'slot': 1, 'revision': self.session.revision, 'action': action, **values}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status)
        self.session.refresh_from_db()
        return response

    def test_fitness_brand_and_legacy_workout_links(self):
        for path in ['/', self.home, self.history, self.home + 'form/bench/', '/workouts/']:
            page = self.client.get(path)
            self.assertContains(page, '>Fitness</a>')
            self.assertNotContains(page, '>Workouts<')
            self.assertContains(page, 'href="/fitness/"')
        self.assertContains(self.client.get(self.home), '<h1>Fitness</h1>')
        old = '/workouts/'
        self.assertEqual(self.client.get(old + '?focus=pull&mix=3').context['mix'], 3)
        self.assertContains(self.client.get(old + 'form/bench/'), 'Bench press')
        self.assertContains(self.client.get(old + 'history/?records=1'), 'All-time bests')
        self.assertRedirects(self.client.post(old + 'start/'), self.home)
        workout = Workout.objects.get()
        response = self.client.post(f'{old}{workout.pk}/', dict(revision=1, action='log', slot=1, lb=135, reps=8))
        self.assertRedirects(response, self.home + '?slot=1')
        self.assertEqual(Workout.objects.get().lifts[0]['sets'][0]['reps'], 8)

    def test_blank_reps_log_current_target_and_edits_stay_explicit(self):
        self.begin()
        self.change('log', lb='', reps='', status=400)
        self.change('log', lb=135, reps='', default_reps='99')
        self.assertEqual(self.session.lifts[0]['sets'][0]['reps'], 6)
        page = self.client.get(self.home)
        self.assertContains(page, 'gym-finish-button')
        self.assertContains(page, 'Finish and save 1 set?')
        self.assertContains(page, 'Leave blank for 6 reps')
        edit = self.client.get(self.home + '?slot=1&edit=1')
        self.assertContains(edit, 'value="6" required')
        for bad in ['', '0', ' ', '1.5', '101']:
            self.change('edit', number=1, lb=135, reps=bad, status=400)
        self.change('edit', number=1, lb=135, status=400)
        self.change('log', lb=135, reps=8)
        self.change('log', lb=135)
        self.change('log', lb=132.5, reps='')
        self.assertEqual([entry['reps'] for entry in self.session.lifts[0]['sets']], [6, 8, 6, 6])
        self.change('swap', slot=2, key='preacher')
        self.change('log', slot=2, lb=30, reps='')
        self.assertEqual(self.session.lifts[1]['sets'][0]['reps'], 10)
        self.change('finish')
        self.assertContains(self.client.get(self.history), '36 reps')

    def test_blank_reps_uses_progressed_target(self):
        self.begin()
        for _ in range(3):
            self.change('log', lb=135, reps=8)
        self.change('finish')
        self.begin(focus='push', mix=1, last=self.session.pk)
        self.assertEqual(self.session.lifts[0]['reps'], 9)
        self.change('log', lb=135, reps='')
        self.assertEqual(self.session.lifts[0]['sets'][0]['reps'], 9)

    def test_planning_resume_and_progression(self):
        self.assertContains(self.client.get('/'), 'Open Fitness')
        page = self.client.get(self.home)
        self.assertContains(page, '90 min')
        self.assertEqual(page.context['timing'].minutes, 90)
        self.assertEqual(page.context['total'], 21)
        self.assertEqual(page.context['lifts'][0]['key'], 'bench')
        self.assertFalse(Workout.objects.exists())
        self.begin(focus='push', mix=1)
        self.assertEqual(self.session.athlete, 'Demo')
        self.assertEqual(self.session.lifts[0]['key'], 'bench')
        self.assertRedirects(self.client.post(self.start), self.home)
        self.assertEqual(Workout.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Workout.objects.create(athlete='Demo', lifts=[], focus='lower', mix=0)
        self.change('log', lb='135', reps=10)
        self.change('log', lb='135', reps=10, revision=1, status=409)
        self.assertContains(self.client.get(self.home), 'Log set 2 of 3')
        self.assertContains(self.client.get(self.history), 'No workouts yet')
        self.change('log', lb='135', reps=10)
        response = self.change('log', lb='135', reps=10)
        self.assertRedirects(response, self.home + '?slot=1&summary=1')
        summary = self.client.get(response.url)
        self.assertEqual(summary.context['upcoming']['slot'], 2)
        self.assertContains(summary, 'Next · Overhead press')
        self.assertContains(summary, 'id="reps"', count=1)
        self.assertContains(summary, 'Log extra set')
        self.change('discard', status=400)
        response = self.change('finish')
        self.assertContains(self.client.get(response.url), '140 lb')
        self.change('log', lb=150, reps=8, status=409)
        self.assertEqual(self.client.post(self.start, {'focus': 'push'}).status_code, 409)
        self.assertEqual(self.client.get(self.home).context['focus'], 'pull')
        self.assertEqual(self.client.get(self.home + '?focus=push').context['mix'], 2)
        self.begin(focus='push', mix=4, last=self.session.pk)
        self.assertIsNone(self.session.lifts[1]['lb'])
        self.assertEqual(self.session.lifts[0]['lb'], 140)
        self.assertEqual(self.session.lifts[0]['reps'], 6)

    def test_swaps_skips_edits_and_undo(self):
        self.begin()
        self.change('swap', key='bench', status=400)
        self.change('swap', key='fake', status=400)
        self.change('swap', key='db_bench')
        self.assertEqual(self.session.lifts[0]['key'], 'db_bench')
        self.change('log', lb='32.5', reps=8)
        self.change('swap', key='chest', status=400)
        when = self.session.lifts[0]['sets'][0]['at']
        self.change('edit', number=1, lb=35, reps=9)
        self.assertEqual(self.session.lifts[0]['sets'], [{'at': when, 'lb': 35, 'reps': 9}])
        self.change('skip')
        self.assertEqual(self.client.get(self.home).context['current']['slot'], 2)
        self.change('log', lb='35', reps=7)
        self.assertFalse(self.session.lifts[0]['skipped'])
        self.change('remove', number=2)
        self.change('remove', number=1)
        self.change('finish', status=400)
        self.assertRedirects(self.client.post(self.url, {'revision': self.session.revision, 'action': 'discard'}),
                             self.home)
        self.assertFalse(Workout.objects.exists())

    def test_full_workout_review_and_extra_sets(self):
        self.begin()
        for slot in range(1, 8):
            for _ in range(3):
                self.change('log', slot=slot, lb=40, reps=8)
        self.assertContains(self.client.get(self.home), 'Session review')
        self.assertContains(self.client.get(self.home + '?slot=2'), 'Log extra set')
        self.change('log', slot=2, lb=40, reps=7)
        self.change('finish')
        page = self.client.get(self.history)
        self.assertContains(page, '22 sets')
        self.assertContains(page, '175 reps')
        self.assertEqual(self.client.get(self.home + '?focus=push').context['mix'], 2)

    def test_sheet_uses_prescription_but_edits_restore_logged_values(self):
        self.begin()
        for _ in range(3):
            self.change('log', lb=135, reps=10)
        self.change('finish')
        self.begin(last=self.session.pk, focus='push', mix=1)
        page = self.client.get(self.home)
        self.assertContains(page, 'class="gym-sheet"')
        self.assertContains(page, 'placeholder="6"')
        self.assertNotContains(page, 'data-step')
        self.assertEqual(page.context['weight'], 140)
        self.assertEqual(json.loads(page.context['best_reps']), {'135': 10})
        self.assertEqual(json.loads(page.context['winning_loads'])[9], 135.5)
        self.change('log', lb=132.5, reps=11)
        page = self.client.get(self.home)
        self.assertEqual(page.context['weight'], 140)
        self.assertEqual(json.loads(page.context['best_reps'])['132.5'], 11)
        self.assertEqual(page.context['active_number'], 2)
        edit = self.client.get(self.home + '?slot=1&edit=1')
        self.assertEqual(edit.context['weight'], 132.5)
        self.assertContains(edit, 'value="11"')
        self.assertNotContains(edit, 'data-bests')

    def test_summary_compares_per_session_bests_and_updates_on_corrections(self):
        for n in range(9):
            Workout.objects.create(athlete='Demo', focus='upper', mix=0, finished_at=timezone.now(),
                                   lifts=[{'key': 'bench', 'sets': [{'lb': 120, 'reps': 1},
                                                                    {'lb': 100 + n, 'reps': 12}]}])
        Workout.objects.create(athlete='Other', focus='push', mix=0, finished_at=timezone.now(),
                               lifts=[{'key': 'bench', 'sets': [{'lb': 900, 'reps': 1}]}])
        self.begin(focus='push', mix=1, last=Workout.objects.filter(athlete='Demo').latest('pk').pk)
        self.change('log', lb=180, reps=1)
        self.change('log', lb=200, reps=16)
        response = self.change('log', lb=165, reps=7)
        page = self.client.get(response.url)
        chart = page.context['chart']
        self.assertTrue(chart['current'])
        self.assertEqual(chart['latest']['estimate'], 203.5)
        self.assertEqual([p['lb'] for p in chart['points']], [102, 103, 104, 105, 106, 107, 108, 165])
        self.assertContains(page, 'class="gym-dot"', count=8)
        self.assertContains(page, '52.3 lb above last time')
        self.assertNotContains(page, '900 lb')
        self.assertContains(page, 'id="lb"', count=1)
        response = self.change('edit', number=3, lb=100, reps=4)
        page = self.client.get(response.url)
        self.assertEqual(page.context['chart']['latest']['estimate'], 180)
        response = self.change('remove', number=3)
        self.assertContains(self.client.get(response.url), 'Log set 3 of 3')
        self.change('finish')
        history = self.client.get(self.history + '?lift=bench')
        self.assertEqual(history.context['chart']['latest']['estimate'], 180)
        self.assertFalse(history.context['chart']['current'])

    def test_workout_overview_starts_closed_and_finish_is_outside_it(self):
        self.begin()
        for action in ('discard', 'finish'):
            html = self.client.get(self.home).content.decode()
            queue = html.index('<details class="gym-panel gym-queue">')
            end = html.index('</details>', queue)
            self.assertIn('Workout overview', html[queue:end])
            self.assertIn('7 lifts', html[queue:end])
            self.assertIn('href="?slot=7"', html[queue:end])
            self.assertGreater(html.index(f'value="{action}"'), end)
            if action == 'discard':
                self.change('log', lb=135)

    def test_summary_extra_set_form_updates_records_and_stops_at_limit(self):
        self.begin()
        for _ in range(3):
            response = self.change('log', lb=135, reps=6)
        page = self.client.get(response.url)
        html = page.content.decode()
        end = html.index('</section>', html.index('Exercise complete'))
        extra = html.index('class="gym-panel gym-extra"')
        self.assertLess(html.index('First est. 1RM'), end)
        self.assertLess(end, extra)
        self.assertIn('Log extra set', html[extra:html.index('</section>', extra)])
        self.assertLess(extra, html.index('Workout overview'))
        self.assertEqual(page.context['weight'], 135)
        self.assertEqual([row['number'] for row in page.context['sheet']], [4])
        response = self.change('log', lb=135, reps=9)
        page = self.client.get(response.url)
        self.assertEqual(page.context['chart']['latest']['estimate'], 175.5)
        self.assertContains(page, 'Rep PR · 6 → 9 at 135 lb')
        self.assertEqual(page.context['active_number'], 5)
        self.assertEqual(page.context['upcoming']['slot'], 2)
        for _ in range(4, MAX_SETS):
            response = self.change('log', lb=135, reps='')
        page = self.client.get(response.url)
        self.assertNotContains(page, 'Log extra set')
        self.assertNotContains(page, 'gym-panel gym-extra')
        self.assertContains(page, 'All 8 sets logged')
        self.assertContains(page, 'Edit sets')
        self.assertEqual(self.session.lifts[0]['sets'][-1]['reps'], 6)
        removed = self.change('remove', number=MAX_SETS)
        self.assertContains(self.client.get(removed.url), 'Log extra set')

    def test_summary_handles_unscored_skipped_and_final_lift(self):
        self.begin()
        self.assertContains(self.client.get(self.home + '?slot=1&summary=1'), 'Log set 1 of 3')
        for slot in range(1, 7):
            self.change('skip', slot=slot)
        self.change('log', slot=7, lb=30, reps=16)
        response = self.change('skip', slot=7)
        page = self.client.get(response.url)
        self.assertContains(page, 'No estimate this time')
        self.assertContains(page, 'Sets saved')
        self.assertNotContains(page, 'Log extra set')
        self.assertContains(page, 'Review workout')
        self.assertIsNone(page.context['chart'])
        self.change('log', slot=7, lb=35, reps=10)
        response = self.change('log', slot=7, lb=35, reps=10)
        page = self.client.get(response.url)
        self.assertContains(page, 'First estimate')
        self.assertContains(page, 'Log extra set')
        self.assertContains(page, 'class="gym-dot"', count=1)
        self.assertContains(page, 'Review workout')
        self.assertIsNone(page.context['upcoming'])

    def test_every_exercise_has_a_read_only_form_guide(self):
        self.assertEqual(set(GUIDES), set(CATALOG))
        self.assertEqual(len({g.move for g in GUIDES.values()}), len(CATALOG))
        for key, exercise in CATALOG.items():
            with self.subTest(key=key):
                guide = GUIDES[key]
                self.assertTrue(all(text.strip() for text in guide))
                self.assertTrue(guide.url.startswith('https://'))
                url = f'{self.home}form/{key}/'
                response = self.client.get(url)
                self.assertContains(response, exercise.name)
                self.assertContains(response, f'data-guide="{key}"')
                self.assertContains(response, 'rel="noopener noreferrer"')
                self.assertNotContains(response, 'csrfmiddlewaretoken')
                self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.post(self.home + 'form/bench/').status_code, 405)
        self.assertEqual(self.client.get(self.home + 'form/unknown/').status_code, 404)
        self.assertFalse(Workout.objects.exists())

    def test_guide_links_follow_plans_edits_swaps_and_completion(self):
        preview = self.client.get(self.home, dict(focus='legs', mix=1))
        self.assertContains(preview, '/fitness/form/deadlift/?focus=legs&amp;mix=1')
        self.begin()
        active = self.client.get(self.home)
        self.assertContains(active, 'href="/fitness/form/bench/?slot=1">Bench press</a>')
        self.assertNotContains(active, 'Form guide')
        self.assertContains(active, '<th scope="col">Weight (lb)</th>')
        self.assertContains(active, '<th scope="col">Status</th>')
        self.change('swap', key='preacher')
        self.assertContains(self.client.get(self.home), '/fitness/form/preacher/?slot=1')
        self.change('log', lb=52.5, reps=12)
        edit = self.client.get(self.home, dict(slot=1, edit=1))
        self.assertContains(edit, 'href="/fitness/form/preacher/?slot=1&amp;edit=1">Preacher curl</a>')
        self.change('log', lb=52.5, reps=12)
        last = self.change('log', lb=52.5, reps=12)
        self.assertContains(self.client.get(last.url),
                            'href="/fitness/form/preacher/?slot=1&amp;summary=1">Preacher curl</a>')
        original = self.session.revision
        guide = self.home + 'form/preacher/'
        for query in ['slot=1', 'slot=1&edit=2', 'slot=1&summary=1', 'focus=legs&mix=2']:
            page = self.client.get(guide + '?' + query)
            self.assertEqual(page.context['back'], self.home + '?' + query)
            self.assertContains(page, 'Back to workout', count=2)
            self.assertNotContains(page, '52.5')
        self.assertEqual(self.client.get(guide + '?slot=14').status_code, 400)
        self.assertEqual(self.client.get(guide + '?slot=1&edit=9').status_code, 400)
        self.assertEqual(self.client.get(guide + '?focus=legs&mix=5').status_code, 400)
        self.assertEqual(self.client.get(guide + '?next=https://example.org').context['back'], self.home)
        self.session.refresh_from_db()
        self.assertEqual(self.session.revision, original)

    def test_unverified_form_guide_returns_to_workouts(self):
        with self.settings(DEN_ENV='lan', DEN_DEVICE_MAP_FILE=''):
            self.assertRedirects(self.client.get(self.home + 'form/bench/'), self.home,
                                 fetch_redirect_response=False)

    def test_automatic_split_and_per_day_rotation(self):
        last = ''
        for session in range(13):
            focus = ('push', 'pull', 'legs')[session % 3]
            mix = (session // 3) % 4
            page = self.client.get(self.home)
            self.assertEqual(page.context['focus'], focus)
            self.assertEqual(page.context['mix'], mix + 1)
            self.assertEqual(page.context['alternate'], (mix + 1) % 4 + 1)
            self.begin(last=last)
            self.assertEqual([item['key'] for item in self.session.lifts], list(PLANS[focus][mix]))
            self.change('log', lb=60, reps=8)
            self.change('finish')
            last = self.session.pk

    def test_cross_split_swaps_keep_targets_and_do_not_change_rotation(self):
        self.begin(focus='pull')
        self.change('log', lb=110, reps=8)
        self.change('finish')
        self.begin(focus='push', last=self.session.pk)
        page = self.client.get(self.home)
        self.assertContains(page, 'label="Similar muscles"')
        choices = dict(page.context['choices'])
        self.assertIn(('pulldown', CATALOG['pulldown'], 110), choices['Everything else'])
        self.change('swap', key='pulldown')
        self.assertEqual(self.session.focus, 'push')
        self.assertEqual(self.session.lifts[0]['lb'], 110)
        self.change('log', lb=110, reps=9)
        self.change('finish')
        self.assertEqual(self.client.get(self.home).context['focus'], 'pull')

    def test_weight_display_from_calibration_through_next_mix(self):
        self.begin(focus='push')
        self.change('log', lb=135, reps=10)
        self.assertContains(self.client.get(self.home), 'at 135 lb')
        self.change('log', lb=135, reps=10)
        self.change('log', lb=135, reps=10)
        self.change('finish')
        page = self.client.get(self.home, {'focus': 'push'})
        self.assertContains(page, 'Est. 105 lb')
        self.begin(focus='push', mix=4, last=self.session.pk)
        page = self.client.get(self.home)
        self.assertEqual(page.context['weight'], 140)
        self.assertContains(page, '3 × 6 reps at 140 lb')
        self.assertContains(page, '3 × 6 · 140 lb')

    def test_independent_awards_survive_summary_and_corrections(self):
        self.begin()
        self.change('log', lb=200, reps=5)
        self.change('log', lb=135, reps=9)
        self.change('finish')
        self.begin(focus='push', mix=1, last=self.session.pk)
        self.change('log', lb=135, reps=10)
        page = self.client.get(self.home)
        self.assertContains(page, 'Rep PR · 9 → 10 at 135 lb')
        self.assertNotContains(page, 'Est. 1RM PR')
        self.change('edit', number=1, lb=135, reps=8)
        self.assertNotContains(self.client.get(self.home), 'Rep PR ·')
        self.change('log', lb=135, reps=11)
        self.change('remove', number=2)
        self.assertNotContains(self.client.get(self.home), 'Rep PR ·')
        self.change('log', lb=135, reps=10)
        response = self.change('log', lb=200, reps=6)
        auto = self.client.get(response.url)
        self.assertContains(auto, 'Est. 1RM PR')
        self.assertContains(auto, 'Rep PR · 5 → 6 at 200 lb')
        self.assertNotIn('awards', self.session.lifts[0]['sets'][0])
        self.assertNotContains(self.client.get(self.history + '?records=1'), '240 lb')
        self.change('finish')
        logged = self.client.get(self.history)
        self.assertContains(logged, 'Rep PR · 9 → 10 at 135 lb')
        self.assertContains(logged, 'Est. 1RM PR')
        self.assertContains(self.client.get(self.history + '?records=1'), '240 lb')
        detail = self.client.get(self.history + '?lift=bench')
        self.assertEqual([(v['lb'], v['reps']) for v in detail.context['weights']], [(200, 6), (135, 10)])

    def test_lifetime_awards_cross_history_pages_and_legacy_plans(self):
        for key, lbs in [('bench', [205] + [135] * 61), ('curl', [35] * 62)]:
            for lb in lbs:
                Workout.objects.create(athlete='Demo', focus='upper', mix=0, finished_at=timezone.now(),
                                       lifts=[{'key': key, 'sets': [{'lb': lb, 'reps': 8}]}])
        Workout.objects.create(athlete='Other', focus='push', mix=0, finished_at=timezone.now(),
                                       lifts=[{'key': 'bench', 'sets': [{'lb': 300, 'reps': 10}]}])
        detail = self.client.get(self.history + '?lift=bench')
        self.assertEqual(detail.context['personal_best']['lb'], 205)
        self.assertEqual(len(detail.context['weights']), 2)
        self.assertEqual(len(detail.context['points']), 8)
        self.assertNotContains(self.client.get(self.history + '?records=1'), '400 lb')
        self.assertNotContains(self.client.get(self.history + '?page=8'), 'First est. 1RM')
        self.assertEqual(self.client.get(self.home).context['lifts'][0]['lb'], 135)

    def test_old_sessions_keep_labels_sets_and_targets(self):
        for focus, label in Workout.LEGACY_FOCUSES:
            self.assertEqual(self.client.get(self.home, {'focus': focus}).status_code, 400)
            self.assertEqual(self.client.post(self.start, {'focus': focus}).status_code, 400)
            lifts = [plan_lift(key, {}) for key in ('bench', 'row', 'pallof', 'lateral', 'rear', 'curl', 'ohp')]
            self.session = Workout.objects.create(athlete='Demo', focus=focus, mix=0, lifts=lifts)
            self.url = f'{self.home}{self.session.pk}/'
            self.assertContains(self.client.get(self.home), label)
            self.change('swap', slot=2, key='squat')
            for _ in range(3):
                self.change('log', lb=135, reps=10)
            self.change('finish')
            self.assertContains(self.client.get(self.history), label)
            page = self.client.get(self.home)
            self.assertEqual(page.context['focus'], 'push')
            self.assertEqual(page.context['lifts'][0]['lb'], 140)

    def test_duration_preview_and_start_match_through_resume(self):
        for minutes, size in [(30, 3), (60, 5), (90, 7), (120, 9), (150, 11), (180, 13)]:
            with self.subTest(minutes=minutes):
                options = dict(focus='legs', mix=2, minutes=minutes)
                page = self.client.get(self.home, options)
                self.assertContains(page, f'{minutes} min · {size} lifts · {size * 3} sets')
                self.assertContains(page, f'name="minutes" value="{minutes}"')
                self.assertContains(page, f'?focus=pull&amp;minutes={minutes}')
                self.assertContains(page, f'?focus=legs&amp;mix=3&amp;minutes={minutes}')
                self.assertContains(page, f'/fitness/form/squat/?focus=legs&amp;mix=2&amp;minutes={minutes}')
                guide = self.client.get(self.home + 'form/squat/', options)
                self.assertEqual(guide.context['back'], self.home + f'?focus=legs&mix=2&minutes={minutes}')
                self.assertFalse(Workout.objects.exists())
                self.begin(**options)
                self.assertEqual([item['key'] for item in page.context['lifts']],
                                 [item['key'] for item in self.session.lifts])
                self.assertEqual(len(self.session.lifts), size)
                self.change('swap', key='deadlift')
                resume = self.client.get(self.home, {'minutes': 90})
                self.assertEqual(resume.context['timing'].minutes, minutes)
                self.assertEqual(resume.context['total'], size * 3)
                self.assertEqual(resume.context['current']['rest'], 90 if minutes == 30 else 150)
                self.change('log', slot=size + 1, lb=30, status=400)
                discard = self.client.post(self.url, dict(action='discard', revision=self.session.revision))
                self.assertRedirects(discard, self.home)
                self.assertFalse(Workout.objects.exists())

    def test_short_workout_and_extended_slots(self):
        self.begin(minutes=30)
        self.change('skip', slot=1)
        self.change('skip', slot=2)
        for _ in range(3):
            response = self.change('log', slot=3, lb=20)
        summary = self.client.get(response.url)
        self.assertContains(summary, 'Review workout')
        self.assertEqual(summary.context['current']['rest'], 60)
        self.assertEqual(summary.context['total'], 9)
        self.change('finish')
        self.assertEqual(self.client.get(self.home).context['timing'].minutes, 90)
        self.begin(minutes=180, last=self.session.pk)
        last = self.client.get(self.home + '?slot=13')
        key = self.session.lifts[-1]['key']
        self.assertContains(last, f'/fitness/form/{key}/?slot=13')
        self.assertEqual(self.client.get(f'/fitness/form/{key}/?slot=13').context['back'], self.home + '?slot=13')
        for _ in range(3):
            response = self.change('log', slot=13, lb=30)
        summary = self.client.get(response.url)
        self.assertContains(summary, 'Log extra set')
        self.assertEqual(summary.context['upcoming']['slot'], 1)
        self.assertEqual(summary.context['total'], 39)

    def test_invalid_duration_does_not_start_a_workout(self):
        for value in ['', '0', '-30', '45', '59', '90.5', '210', 'junk']:
            data = {'minutes': value}
            self.assertEqual(self.client.get(self.home, data).status_code, 400)
            self.assertEqual(self.client.post(self.start, data).status_code, 400)
            self.assertEqual(self.client.get(self.home + 'form/bench/', dict(data, focus='push')).status_code, 400)
        self.assertFalse(Workout.objects.exists())

    def test_inputs_and_limits(self):
        for query in ['?focus=junk', '?mix=0', '?mix=5']:
            self.assertEqual(self.client.get(self.home + query).status_code, 400)
        self.assertEqual(self.client.get(self.start).status_code, 405)
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.start).status_code, 403)
        self.begin()
        with self.assertRaises(CommandError):
            call_command('seed_demo')
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for lb, reps in [('NaN', 8), ('inf', 8), ('20.2', 5), ('-1', 3), ('2001', 5),
                         ('', 8), ('2e2', 8), ('10', 0), ('10', -1), ('10', 101), ('10', 'x')]:
            self.change('log', lb=lb, reps=reps, status=400)
        self.change('log', lb=10, reps=8, slot=8, status=400)
        self.change('edit', number=0, status=400)
        self.change('unknown', status=400)
        self.assertEqual(self.session.revision, 1)
        for _ in range(MAX_SETS):
            self.change('log', lb=10, reps=12)
        self.change('log', lb=10, reps=12, status=400)
        self.assertEqual(len(self.session.lifts[0]['sets']), MAX_SETS)

    def test_recent_progress_matches_exact_exercise(self):
        for n in range(11):
            Workout.objects.create(athlete='Demo', focus='full', mix=0, finished_at=timezone.now(),
                                   lifts=[{'key': 'bench', 'sets': [{'lb': 95 + n, 'reps': 8},
                                                                   {'lb': 95 + n, 'reps': 9}]},
                                          {'key': 'row', 'sets': [{'lb': 180, 'reps': 10}]}])
        response = self.client.get(self.history + '?lift=bench')
        self.assertContains(response, '<meter', count=8)
        self.assertContains(response, '105 lb × 9')
        self.assertNotContains(response, '180 lb')
        self.assertEqual(self.client.get(self.history + '?lift=bogus').status_code, 400)
        self.assertContains(self.client.get(self.history), 'Older')
        self.assertContains(self.client.get(self.history + '?page=2'), 'Newer')

    def test_access_scoped_to_verified_household_member(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'devices.json'
            registry = identity_map()
            path.write_text(json.dumps(registry))
            with self.settings(DEN_DEVICE_MAP_FILE=str(path)):
                alex, sam = person_headers(), person_headers('sam')
                self.client.post(self.start, {'athlete': 'Sam'}, secure=True, **alex)
                workout = Workout.objects.get()
                self.assertEqual(workout.athlete, 'Alex')
                data = dict(action='log', slot=1, lb=123, reps=8, revision=1)
                url = f'{self.home}{workout.pk}/'
                self.assertEqual(self.client.post(url, data, secure=True, **sam).status_code, 404)
                self.assertEqual(self.client.post(url, data, secure=True, **alex).status_code, 302)
                self.assertContains(self.client.get(self.home, secure=True, **alex), '123 lb')
                self.assertNotContains(self.client.get(self.home, secure=True, **sam), '123 lb')
                self.client.post(url, {'action': 'finish', 'revision': 2}, secure=True, **alex)
                self.assertContains(self.client.get(self.history, secure=True, **alex), '123 × 8')
                self.assertNotContains(self.client.get(self.history, secure=True, **sam), '123 × 8')
                self.assertNotContains(self.client.get(self.history + '?lift=bench', secure=True, **sam), '123 lb')
                with self.settings(DEN_ENV='lan'):
                    self.assertEqual(self.client.post(self.start, secure=True, **alex).status_code, 403)
                    self.assertContains(self.client.get(self.home, secure=True, **alex), 'Open Den through Tailscale')
                registry['generated_at'] = time.time() - 400
                path.write_text(json.dumps(registry))
                self.assertEqual(self.client.post(self.start, secure=True, **alex).status_code, 403)
                self.assertRedirects(self.client.get(self.history, secure=True, **alex), self.home,
                                     fetch_redirect_response=False)


class SharingTests(TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        registry = Path(directory) / 'devices.json'
        registry.write_text(json.dumps(identity_map()))
        self.enterContext(self.settings(DEN_DEVICE_MAP_FILE=str(registry)))
        self.history = '/fitness/history/'
        self.url = self.history + 'share/'
        self.alex, self.sam = person_headers(), person_headers('sam')

    def test_only_my_setting_can_change(self):
        self.assertContains(self.client.get(self.history, secure=True, **self.alex), 'Share my wins on Den TV')
        self.assertFalse(WorkoutTVShare.objects.exists())
        for _ in range(2):
            response = self.client.post(self.url, {'share': 'on', 'athlete': 'Sam'}, secure=True, **self.alex)
            self.assertRedirects(response, self.history, fetch_redirect_response=False)
        self.assertEqual(WorkoutTVShare.objects.get().athlete, 'Alex')
        self.assertContains(self.client.get(self.history, secure=True, **self.alex), 'Stop sharing my wins')
        self.assertContains(self.client.get(self.history, secure=True, **self.sam), 'Share my wins on Den TV')
        self.client.post(self.url, {'share': 'off', 'athlete': 'Alex'}, secure=True, **self.sam)
        self.assertEqual(WorkoutTVShare.objects.get().athlete, 'Alex')
        with self.assertRaises(CommandError):
            call_command('seed_demo')
        for _ in range(2):
            self.client.post(self.url, {'share': 'off'}, secure=True, **self.alex)
        self.assertFalse(WorkoutTVShare.objects.exists())

    def test_invalid_or_unverified_changes_fail(self):
        data = {'share': 'on'}
        self.assertEqual(self.client.get(self.url, secure=True, **self.alex).status_code, 405)
        self.assertEqual(self.client.post(self.url, data).status_code, 403)
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(self.client.post(self.url, data, secure=True, **self.alex).status_code, 403)
        csrf = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf.post(self.url, data, secure=True, **self.alex).status_code, 403)
        for body in ({}, {'share': 'maybe'}, {'share': ['off', 'on']}):
            self.assertEqual(self.client.post(self.url, body, secure=True, **self.alex).status_code, 400)
        self.assertFalse(WorkoutTVShare.objects.exists())


class BackupTests(TransactionTestCase):
    def test_backup_includes_sessions_and_legacy_defaults(self):
        maintenance = run_path(str(settings.BASE_DIR.parent / 'deploy/maintenance.py'))
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / 'snapshot.sqlite3'
            Workout.objects.create(athlete='Demo', lifts=[], focus='upper', mix=1)
            WorkoutTVShare.objects.create(athlete='Demo')
            result = maintenance['copy_database'](connection.settings_dict['NAME'], snapshot)
            self.assertEqual(result['myapp_workout']['count'], 1)
            self.assertEqual(result['myapp_workouttvshare']['count'], 1)
            with closing(sqlite3.connect(snapshot)) as db:
                db.execute("UPDATE myapp_workout SET revision=2")
                db.commit()
                self.assertNotEqual(result, maintenance['fingerprint'](snapshot))
                db.execute('DELETE FROM myapp_workout')
                db.commit()
                empty = maintenance['fingerprint'](snapshot)
                db.execute('DROP TABLE myapp_workout')
                self.assertEqual(empty, maintenance['fingerprint'](snapshot))
                db.execute('DELETE FROM myapp_workouttvshare')
                db.commit()
                empty = maintenance['fingerprint'](snapshot)
                db.execute('DROP TABLE myapp_workouttvshare')
                self.assertEqual(empty, maintenance['fingerprint'](snapshot))
