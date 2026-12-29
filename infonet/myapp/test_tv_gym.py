"""DOC: workouts#gym-wins"""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase

from .models import Workout
from .tv_gym import gym_wins


class GymWinsTests(TestCase):
    zone = ZoneInfo('America/New_York')
    now = datetime(2026, 7, 9, 3, 30, tzinfo=UTC)

    def workout(self, days_ago, hour=12, minute=0, *, athlete='Sample', sets=((100, 6),),
                keys=('bench',), elapsed=30):
        start = self.now.astimezone(self.zone).replace(hour=hour, minute=minute) - timedelta(days=days_ago)
        finish = start + timedelta(minutes=elapsed) if elapsed is not None else None
        lifts = [dict(key=key, reason='Private goal', sets=[dict(lb=lb, reps=reps, at=0) for lb, reps in sets])
                 for key in keys]
        return Workout.objects.create(athlete=athlete, focus='push', mix=0, started_at=start,
                                      finished_at=finish, lifts=lifts)

    def cards(self):
        return gym_wins('Sample', self.now, self.zone)

    def test_only_finished_in_window_and_one_athlete(self):
        self.workout(0, athlete='Other')
        self.workout(0, elapsed=None)
        self.workout(0, 23, 20)
        self.workout(0, 20, elapsed=-1)
        self.workout(7, 23, 59)
        with self.assertNumQueries(0):
            self.assertEqual(gym_wins(None, self.now, self.zone), [])
        with self.assertNumQueries(1):
            self.assertEqual(self.cards(), [])
        self.workout(0, sets=())
        self.assertEqual(self.cards(), [])
        self.workout(6, 7)
        with self.assertNumQueries(2):
            cards = self.cards()
        self.assertEqual(cards, [dict(kind='gym-win', label='Gym wins', athlete='Sample',
                                      date='2026-07-02', award='attendance', title='Last seven days',
                                      metric='1', unit='day', detail='1 set and 6 reps across 1 session.')])

    def test_records_use_all_prior_workouts_and_exclude_baselines_and_ties(self):
        self.workout(60, sets=((90, 10), (100, 6), (0, 20)))
        self.workout(1, sets=((90, 10), (100, 6), (0, 20)))
        self.workout(1, keys=('db_bench',), sets=((45, 10),))
        self.assertEqual([c['award'] for c in self.cards()], ['attendance'])
        latest = self.workout(0, keys=('db_bench',), sets=((45, 12),))
        self.workout(0, sets=((0, 21),))
        strength, reps, body, streak, attendance = self.cards()
        self.assertEqual((strength['award'], strength['metric'], strength['unit']), ('strength', '63', 'lb'))
        self.assertIn('12 reps at 45 lb each', strength['detail'])
        self.assertIn('from 60 lb', strength['detail'])
        self.assertEqual((reps['award'], reps['title'], reps['metric']), ('reps', 'Bench press', '21'))
        self.assertIn('20 reps at 0 lb', reps['detail'])
        self.assertIn('10 reps at 45 lb each', body['detail'])
        latest.refresh_from_db()
        self.assertNotIn('awards', latest.lifts[0]['sets'][0])
        latest.lifts[0]['sets'][0]['reps'] = 8
        latest.save(update_fields=['lifts'])
        self.assertNotIn('strength', [c['award'] for c in self.cards()])

    def test_order_and_precision_for_multiple_improvements(self):
        self.workout(1, sets=((.5, 1),))
        self.workout(0, sets=((.5, 2),))
        card = self.cards()[0]
        self.assertEqual(card['metric'], '0.53')
        self.assertIn('from 0.5 lb', card['detail'])
        self.workout(0, sets=((.5, 3), (.5, 9), (.5, 9)))
        cards = self.cards()
        self.assertEqual([c['metric'] for c in cards if c['award'] == 'reps'], ['9'])
        self.assertEqual(sum(c['award'] == 'strength' for c in cards), 1)

    def test_streaks_count_distinct_calendar_days_and_monday_weeks(self):
        for ago in (22, 9, 2, 1, 1):
            self.workout(ago)
        cards = self.cards()
        self.assertEqual([(c['metric'], c['unit']) for c in cards if c['award'] == 'streak'],
                         [('2', 'days'), ('2', 'weeks')])
        self.assertIn('3 sessions', cards[-1]['detail'])
        self.assertEqual(cards[-1]['metric'], '2')
        self.workout(3)
        self.workout(16)
        self.assertEqual([(c['metric'], c['unit']) for c in self.cards() if c['award'] == 'streak'],
                         [('3', 'days'), ('4', 'weeks')])

    def test_stale_streaks_and_recent_baselines_do_not_award_prs(self):
        for ago in (11, 4, 3):
            self.workout(ago)
        self.assertEqual([c['award'] for c in self.cards()], ['attendance'])

    def test_session_times_use_local_start_and_show_earliest_and_latest_only(self):
        self.workout(2, 7)
        self.workout(2, 20, 59)
        self.assertEqual([c['award'] for c in self.cards()], ['attendance'])
        self.workout(1, 6, 59)
        self.workout(1, 21)
        self.workout(0, 6, 5)
        self.workout(0, 22, 15)
        cards = {c['award']: c for c in self.cards()}
        self.assertEqual((cards['early']['metric'], cards['early']['unit']), ('6:05', 'AM'))
        self.assertEqual((cards['late']['metric'], cards['late']['unit']), ('10:15', 'PM'))
        self.assertEqual(cards['late']['date'], '2026-07-08')

    def test_rotate_at_most_three_recent_lifts_per_record_type(self):
        keys = ('bench', 'front_squat', 'db_bench', 'rdl')
        self.workout(48, keys=keys)
        self.workout(0, keys=keys, sets=((100, 7),))
        cards = self.cards()
        for award in ('strength', 'reps'):
            titles = [c['title'] for c in cards if c['award'] == award]
            self.assertEqual(len(titles), 3)
            self.assertNotIn('Bench press', titles)
        self.assertNotIn('Private goal', str(cards))
