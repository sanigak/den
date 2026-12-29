"""DOC: home_conditions#verification"""
from datetime import UTC, datetime, time, timedelta
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from . import home_conditions as conditions, home_control, home_engine as engine
from .models import HomeEvent, HomeLight, HomeListener, HomeRule, HomeState
from .security import InputError


@override_settings(DEN_ENV='development', DEN_DEVICE_MAP_FILE='', DEN_DISPLAY_TIME_ZONE='UTC',
                   DEN_HOME_ASSISTANT=None, DEN_HUE_BRIDGE=None, DEN_HOME_BLUETOOTH=None)
class ConditionTests(TestCase):
    def setUp(self):
        self.new = reverse('control_rule_new')
        self.now = datetime(2099, 1, 5, 17, tzinfo=UTC)
        self.phone = HomeListener.objects.create(node='phone', name='Phone one', scopes=['presence'])
        self.pc = HomeListener.objects.create(
            node='pc', name='Study', scopes=[scope for scope in conditions.STATES if scope != 'presence']
            + ['speaker', 'tv_output', 'context_rules'], seen=self.now,
            sample=dict(activity='idle', display='locked', gaming='no', den_tv='stopped',
                        audio='silent', fullscreen='yes', battery=20, disk_free=11, power='ac'))
        self.data = dict(name='Home at five', trigger='clock', days=['0'], start='17:00',
                         scene='welcome', mode='observe')
        self.lighting = f'ambient_light@{self.pc.pk}'
        self.desk = f'desk_occupancy@{self.pc.pk}'
        self.room = f'room_activity@{self.pc.pk}'
        self.mobile = f'presence@{self.phone.pk}'
        self.keys = [f'{self.lighting}=dark_or_dim', f'{self.desk}=clear',
                     f'{self.room}=quiet', f'{self.mobile}=home', f'gaming@{self.pc.pk}=no']
        self.options = dict(conditions=self.keys, speaker=self.pc.pk, chime='bell', tv=self.pc.pk, fade=9)
        common = dict(binding=engine.binding(), seen=self.now.timestamp())
        self.state = HomeState(signals={self.lighting: dict(common, value='dim'),
                                        self.desk: dict(common, value='clear'),
                                        f'room@{self.pc.pk}': dict(common, on=False),
                                        f'mobile@{self.phone.pk}': dict(common, on=True)})
        self.rule = HomeRule(scene='welcome', options=self.options, binding=engine.binding(),
                             trigger='clock', days=['0'], start=time(17))

    def check(self, **kwargs):
        return conditions.check(self.rule, self.state, self.now, **kwargs)

    def test_legacy_and_multiaction_editor_round_trip(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.new, self.data).status_code, 403)
        self.assertEqual(self.client.post(self.new, self.data).status_code, 302)
        rule = HomeRule.objects.get()
        self.assertEqual(rule.options, {})
        self.assertEqual(conditions.describe(rule), '')
        edit = reverse('control_rule_edit', args=[rule.pk])
        response = self.client.post(edit, {**self.data, **self.options, 'conditions': ['', *self.keys, '']})
        self.assertEqual(response.status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.options, self.options)
        self.assertEqual(rule.mode, 'observe')
        response = self.client.get(edit)
        self.assertContains(response, f'value="{self.lighting}=dark_or_dim" selected')
        for key, value in self.options.items():
            self.assertEqual(response.context['form'].initial[key], value)
        info = conditions.describe(rule)
        for phrase in ('Phone one', 'Study', 'Dark or dim', 'Bell chime', 'Resume Den TV', '9 s'):
            self.assertIn(phrase, info)
        self.assertEqual(self.client.post(edit, self.data).status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.options, {})

    def test_channel_round_trip_and_return_to_full_output(self):
        data = dict(self.data, scene='', speaker=self.pc.pk, chime='bell', channel='left')
        self.assertEqual(self.client.post(self.new, data).status_code, 302)
        rule = HomeRule.objects.get()
        self.assertEqual(rule.options, dict(speaker=self.pc.pk, chime='bell', channel='left'))
        self.assertEqual(conditions.describe(rule), 'Bell chime on Study · Left only')
        edit = reverse('control_rule_edit', args=[rule.pk])
        response = self.client.get(edit)
        self.assertContains(response, 'value="left" selected')
        self.assertContains(response, 'stereo mode in Den Output')
        self.assertEqual(self.client.post(edit, dict(data, channel='right')).status_code, 302)
        preview = self.client.get(reverse('control_simulate', args=[rule.pk]))
        self.assertContains(preview, 'Bell chime on Study · Right only')
        self.assertEqual(self.client.post(edit, dict(data, channel='')).status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.options, dict(speaker=self.pc.pk, chime='bell'))
        self.assertEqual(conditions.describe(rule), 'Bell chime on Study')

    def test_invalid_submissions_are_not_saved(self):
        for change in [dict(scene=''), dict(scene='', fade=1, tv=self.pc.pk), dict(fade=0), dict(fade=31),
                       dict(fade=[3, 4]), dict(tv=self.phone.pk), dict(speaker=self.phone.pk, chime='soft'),
                       dict(speaker=self.pc.pk), dict(chime='soft'), dict(speaker=self.pc.pk, chime='noise'),
                       dict(channel='left'), dict(tv=self.pc.pk, channel='right'),
                       dict(speaker=self.pc.pk, chime='bell', channel=['left', 'right']),
                       dict(speaker=self.pc.pk, chime='bell', channel='rear'),
                       dict(conditions=self.keys + [self.lighting + '=bright']),
                       dict(conditions=[self.lighting + '=unclear']), dict(conditions=['desk_occupancy@0=clear']),
                       dict(conditions=[f'gaming@{self.phone.pk}=no']), dict(conditions=self.keys * 2)]:
            with self.subTest(change=change):
                response = self.client.post(self.new, {**self.data, **change})
                self.assertTrue(response.context['form'].errors)
                self.assertFalse(HomeRule.objects.exists())
        self.assertFalse(HomeEvent.objects.exists())

    def test_malformed_options_cannot_reach_actions(self):
        for options in [None, [], {'unknown': True}, {'conditions': 'bad'}, {'conditions': [['bad']]},
                        {'conditions': ['battery@1=10']}, {'fade': True}, {'tv': True},
                        {'channel': 'left'}, dict(self.options, channel=[]), dict(self.options, channel=''),
                        dict(self.options, channel='rear'), dict(self.options, channel=None),
                        {'speaker': self.pc.pk, 'chime': []}, {'speaker': '1', 'chime': 'soft'}]:
            with self.subTest(options=options), self.assertRaises(InputError):
                conditions.options_for('welcome', options)
        with self.assertRaises(InputError):
            conditions.options_for('preset:read', {'fade': 10})
        with override_settings(DEN_ENV='production'), self.assertRaises(InputError):
            conditions.options_for('welcome', {'fade': 10})

    def test_independent_output_actions_and_any_phone(self):
        for index, options in enumerate((dict(speaker=self.pc.pk, chime='welcome'), dict(tv=self.pc.pk))):
            data = {**self.data, **options, 'name': 'Arrive ' + str(index), 'scene': '', 'trigger': 'phone:any',
                    'end': '18:00', 'mode': 'run'}
            self.assertEqual(self.client.post(self.new, data).status_code, 302)
            rule = HomeRule.objects.get(name=data['name'])
            self.assertEqual(rule.options, options)
            self.assertEqual(rule.scene, '')
            response = self.client.get(reverse('control_simulate', args=[rule.pk]))
            self.assertContains(response, 'Would run ' + ('Welcome chime' if index == 0 else 'Resume Den TV'))
            self.assertNotContains(response, 'Scene unavailable')
        self.assertEqual(HomeEvent.objects.count(), 2)
        self.assertFalse(HomeLight.objects.exists())
        self.assertFalse(HomeState.objects.exists())

    def test_simulation_uses_examples_and_never_writes(self):
        self.assertEqual(self.client.post(self.new, {**self.data, **self.options}).status_code, 302)
        rule = HomeRule.objects.get()
        url = reverse('control_simulate', args=[rule.pk])
        when = {'when': '2099-01-05T17:00'}
        result = self.client.get(url, when)
        self.assertContains(result, 'Would record a match for Welcome home')
        self.assertContains(result, 'Bell chime on Study')
        self.assertContains(result, 'Resume Den TV on Study')
        self.assertContains(result, 'Inside the schedule')
        for change, expected in [({'reading_0': 'dark'}, 'Would record a match'),
                                 ({'reading_0': 'bright'}, 'Expected Dark or dim'),
                                 ({'reading_1': 'calibrate'}, 'Needs calibration'),
                                 ({'reading_2': 'missing'}, 'No fresh reading'),
                                 ({'reading_3': 'away'}, 'Expected Home'),
                                 ({'reading_4': 'yes'}, 'Expected Not detected'),
                                 ({'when': '2099-01-05T17:01'}, 'Outside the selected days or time')]:
            self.assertIn(expected, self.client.get(url, {**when, **change}).context['result'])
        for change in [{'reading_1': 'wrong'}, {'reading_0': ['dim', 'dark']}, {'reading_55': 'clear'}]:
            self.assertEqual(self.client.get(url, change).status_code, 400)
        rule.refresh_from_db()
        self.assertIsNone(rule.last_match)
        self.assertEqual(HomeEvent.objects.count(), 1)
        self.assertFalse(HomeLight.objects.exists())
        self.assertFalse(HomeState.objects.exists())

    def test_simulation_identifies_first_signal_outside_schedule(self):
        rule = self.arrival_rule(paired=True)
        url = reverse('control_simulate', args=[rule.pk])
        for gap in (-1, 1):
            response = self.client.get(url, {'when': '2099-01-05T17:00', 'gap': gap})
            self.assertContains(response, 'The first signal falls outside the schedule')
            self.assertContains(response, 'Waiting for a matching signal')
        self.assertFalse(HomeEvent.objects.exists())

    def test_simulation_cannot_match_an_unavailable_trigger(self):
        rule = self.arrival_rule()
        self.phone.delete()
        response = self.client.get(reverse('control_simulate', args=[rule.pk]))
        self.assertEqual(response.context['result'], 'Trigger unavailable')
        self.assertFalse(HomeEvent.objects.exists())

    def test_freshness_binding_and_uncertainty(self):
        self.assertEqual(self.check(), '')
        light = self.state.signals[self.lighting]
        for value, expected in [('dark', ''), ('bright', 'Expected Dark or dim'), ('unclear', 'View uncertain')]:
            light['value'] = value
            self.assertEqual(self.check(), 'Study · Relative light · ' + expected if expected else '')
        light['value'] = 'dim'
        for key, expiry in [(self.lighting, 30), (self.desk, 30), (f'room@{self.pc.pk}', 30),
                            (f'mobile@{self.phone.pk}', 86401)]:
            signal = self.state.signals[key]
            for changes in [dict(binding='different'), dict(seen=self.now.timestamp()+1),
                            dict(seen=self.now.timestamp()-expiry), dict(seen=None)]:
                with patch.dict(signal, changes):
                    self.assertIn('No fresh reading', self.check())
            with patch.dict(signal, seen=self.now.timestamp()-(expiry-1)):
                self.assertEqual(self.check(), '')
        with patch.dict(self.state.signals[self.desk], value='calibrate'):
            self.assertIn('Needs calibration', self.check())
        self.state.signals.clear()
        self.assertIn('No fresh reading', self.check())
        self.assertIn('No fresh reading', self.check(overrides={}))

    def test_pc_conditions_and_age_limit(self):
        self.rule.options = {'conditions': [f'{scope}@{self.pc.pk}={value}' for scope, value in (
            ('activity', 'idle'), ('power', 'ac'), ('display', 'locked'), ('fullscreen', 'yes'),
            ('den_tv', 'stopped'), ('audio', 'silent'), ('battery', 'low'), ('disk_free', 'ok'))]}
        self.assertEqual(self.check(), '')
        for age in (180, -1):
            self.pc.seen = self.now - timedelta(seconds=age)
            self.pc.save()
            self.assertIn('No fresh reading', self.check())
        self.pc.seen = self.now - timedelta(seconds=179)
        for key, value, reason in [('disk_free', 10, 'Expected Over 10%'), ('battery', 21, 'Expected 20% or less'),
                                   ('battery', True, 'No fresh reading'), ('audio', 'unknown', 'No fresh reading')]:
            with patch.dict(self.pc.sample, {key: value}):
                self.pc.save()
                self.assertIn(reason, self.check())
        self.pc.sample.pop('audio')
        self.pc.save()
        self.assertIn('No fresh reading', self.check())

    def test_permission_changes_block_saved_rules_and_new_submissions(self):
        self.assertTrue(conditions.depends(self.rule, self.pc.pk))
        self.assertTrue(conditions.depends(self.rule, self.phone.pk))
        self.assertFalse(conditions.depends(self.rule, 999))
        self.pc.scopes.remove('context_rules')
        self.pc.save()
        self.assertIn('permission unavailable', self.check())
        self.assertIn('permission unavailable', self.check(overrides={}))
        for mode in ('observe', 'run'):
            response = self.client.post(self.new, {**self.data, **self.options, 'mode': mode})
            self.assertTrue(response.context['form'].errors)
        self.assertFalse(HomeRule.objects.exists())
        self.rule.options = {'tv': self.pc.pk}
        self.assertTrue(conditions.depends(self.rule, self.pc.pk))
        self.pc.scopes.remove('tv_output')
        self.pc.save()
        self.assertIn('Den TV permission unavailable', self.check())
        self.rule.options = {'speaker': self.pc.pk, 'chime': 'soft'}
        self.assertTrue(conditions.depends(self.rule, self.pc.pk))
        self.pc.delete()
        self.assertIn('Speaker permission unavailable', self.check())

    def arrival_rule(self, mode='observe', paired=False):
        rule = self.rule
        rule.name = 'After work'
        rule.trigger = 'arrival' if paired else 'phone'
        rule.door = 'door' if paired else ''
        rule.source = f'mobile@{self.phone.pk}' if paired else 'any'
        rule.mode = mode
        rule.end = time(19)
        rule.modified = self.now - timedelta(minutes=3)
        rule.options = {**self.options, 'conditions': [self.keys[0], self.keys[2]]}
        rule.save()
        return rule

    def report(self, delay, **data):
        device = self.phone if 'presence' in data else self.pc
        home_control.sample(device, data, self.now + timedelta(seconds=delay))

    def test_phone_door_and_later_context_match_once_in_watch_mode(self):
        rule = self.arrival_rule(paired=True)
        self.report(0, presence='home')
        engine.ingest({'door': False}, self.now + timedelta(seconds=1))
        engine.ingest({'door': True}, self.now + timedelta(seconds=2))
        self.report(5, ambient_light='bright')
        self.report(8, room_activity='quiet')
        self.assertFalse(HomeEvent.objects.filter(status='would run').exists())
        self.report(15, ambient_light='dim')
        self.report(16, ambient_light='dim')
        self.report(21, room_activity='active')
        self.report(23, room_activity='quiet')
        rule.refresh_from_db()
        self.assertEqual(rule.last_match, self.now + timedelta(seconds=15))
        self.assertEqual(HomeEvent.objects.filter(status='would run').count(), 1)
        self.assertFalse(HomeEvent.objects.filter(status='simulated').exists())
        self.assertFalse(HomeLight.objects.exists())

    def test_context_does_not_start_a_rule_or_survive_a_departure(self):
        rule = self.arrival_rule(mode='run')
        self.report(0, ambient_light='dark')
        self.report(1, room_activity='quiet')
        self.assertFalse(HomeEvent.objects.exists())
        self.report(2, ambient_light='bright')
        self.report(3, presence='home')
        self.report(5, presence='away')
        self.report(6, ambient_light='dim')
        self.report(7, room_activity='active')
        self.report(8, room_activity='quiet')
        rule.refresh_from_db()
        self.assertIsNone(rule.last_match)
        self.assertFalse(HomeEvent.objects.filter(status='simulated').exists())
        self.assertFalse(HomeLight.objects.exists())

    def test_expired_arrival_or_stale_context_blocks_recheck(self):
        rule = self.arrival_rule(mode='run')
        self.report(0, presence='home')
        self.report(2, room_activity='quiet')
        self.report(32, ambient_light='dim')
        self.report(119, ambient_light='dark')
        self.report(121, room_activity='quiet')
        rule.refresh_from_db()
        self.assertIsNone(rule.last_match)
        self.assertFalse(HomeEvent.objects.filter(status='simulated').exists())
        self.assertFalse(HomeLight.objects.exists())

    def test_missing_permission_cannot_enable_late_sensor_updates(self):
        rule = self.arrival_rule(mode='run')
        self.report(0, presence='home')
        self.pc.scopes.remove('context_rules')
        self.pc.save()
        with patch.object(engine, 'evaluate') as evaluate:
            self.report(4, room_activity='quiet')
            self.report(8, ambient_light='dim')
            evaluate.assert_not_called()
        rule.refresh_from_db()
        self.assertIsNone(rule.last_match)
        self.assertFalse(HomeLight.objects.exists())

    def test_arrival_dispatches_one_set_of_demo_actions_after_conditions_match(self):
        rule = self.arrival_rule(mode='run')
        self.report(0, presence='home')
        self.report(1, ambient_light='dim')
        self.assertFalse(HomeLight.objects.exists())
        self.report(22, room_activity='quiet')
        self.report(24, ambient_light='dark')
        self.report(25, presence='home')
        rule.refresh_from_db()
        self.assertEqual(rule.last_match, self.now + timedelta(seconds=22))
        self.assertEqual(HomeLight.objects.filter(is_on=True, brightness=60).count(), 8)
        commands = HomeEvent.objects.filter(status='simulated')
        self.assertEqual(commands.count(), 3)
        self.assertEqual(commands.filter(detail__contains='Resume Den TV').count(), 1)
        self.assertEqual(commands.filter(detail__contains='Bell chime').count(), 1)

    def test_debug_checks_are_structured_and_exclude_readings(self):
        self.rule.options = {'conditions': [self.keys[0]]}
        with patch.object(conditions, 'trace') as trace:
            self.check()
            self.assertEqual(trace.call_args.kwargs['age_ms'], 0)
            self.check(overrides={self.lighting: 'bright'})
            self.assertIs(trace.call_args.kwargs['simulated'], True)
            self.state.signals[self.lighting]['seen'] -= 35
            self.check()
            self.assertEqual(trace.call_args.kwargs['age_ms'], 35000)
            self.state.signals[self.lighting]['seen'] = None
            self.check()
            self.state.signals.clear()
            self.check()
            self.rule.options = {'conditions': ['unsupported']}
            self.check()
        self.assertEqual([call.kwargs['result'] for call in trace.call_args_list],
                         ['match', 'mismatch', 'stale', 'invalid', 'missing', 'rejected'])
        for call in trace.call_args_list:
            self.assertEqual(call.args, ('condition.check',))
            self.assertFalse(set(call.kwargs) - {'rule', 'listener', 'index', 'age_ms', 'simulated', 'scope', 'result'})
        self.assertNotIn('Study', str(trace.call_args_list))
        self.assertNotIn('bright', str(trace.call_args_list))
