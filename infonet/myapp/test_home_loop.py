"""DOC: home_outputs#verification"""
from datetime import time, timedelta
import json
import logging
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from . import home_debug, home_engine as engine, home_outputs, home_worker
from .models import HomeEvent, HomeListener, HomeRule
from .test_comments import identity_map, person_headers
from .test_home_control import HUB


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_HUE_BRIDGE=HUB,
                   DEN_HOME_BLUETOOTH=None, DEN_DISPLAY_TIME_ZONE='UTC')
class HomeLoopTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = self.folder / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.admin = dict(secure=True, **person_headers('alex'))
        self.member = dict(secure=True, **person_headers('sam'))
        self.device = HomeListener.objects.create(node='sam-node', name='PC',
                                                 scopes=['speaker', 'tv_output', 'display'])
        self.now = timezone.now()
        self.url = '/control/output/'

    def send(self, data, expected=200, source=None):
        response = self.client.post(self.url, urlencode(data), content_type='application/x-www-form-urlencoded',
                                    **(source or self.member))
        self.assertEqual(response.status_code, expected)
        if expected == 200:
            return response.json()

    def poll(self):
        return self.send(dict(action='poll', speaker='1', tv_output='1'))['command']

    def queue(self, output='speaker', cue='welcome', rule=None):
        return home_outputs.queue(self.device, output, cue, 'Tester', timezone.now(), rule)

    def rule(self):
        return HomeRule.objects.create(name='Movie', mode='run', start=time(12), days=['1'], scene='',
                                       trigger='clock', options={'speaker': self.device.pk, 'chime': 'soft'},
                                       binding=engine.binding())

    def test_admin_and_output_access_are_independent(self):
        for item in ['checks', 'outputs', 'diagnostics', 'overview']:
            path = '/control/admin/' + item + '/'
            self.assertEqual(self.client.get(path, **self.member).status_code, 403)
            self.assertEqual(self.client.get(path, **self.admin).status_code, 200)
        self.assertEqual(self.client.get(self.url, **self.admin).status_code, 403)
        client = Client(enforce_csrf_checks=True)
        initial = client.get(self.url, **self.member)
        self.assertEqual(initial.json()['scopes'], ['speaker', 'tv_output'])
        data = dict(data='action=poll&speaker=1', content_type='application/x-www-form-urlencoded', **self.member)
        self.assertEqual(client.post(self.url, **data).status_code, 403)
        accepted = client.post(self.url, HTTP_ORIGIN='https://testserver',
                               HTTP_X_CSRFTOKEN=initial.json()['csrfToken'], **data)
        self.assertEqual(accepted.status_code, 200)
        self.assertFalse(HomeEvent.objects.exists())

    def test_claim_once_same_device_only_and_acknowledge_by_type(self):
        self.assertIsNone(self.poll())
        event = self.queue()
        self.assertEqual(event.status, 'pending')
        HomeListener.objects.create(node='alex-node', name='Other', scopes=['speaker'])
        self.assertIsNone(self.send({'action': 'poll', 'speaker': '1'}, source=self.admin)['command'])
        self.assertEqual(self.poll(), dict(event=event.pk, output='speaker', cue='welcome'))
        self.assertIsNone(self.poll())
        data = dict(action='ack', event=event.pk, result='played')
        self.send(data, 400, source=self.admin)
        self.send(dict(data, result='resumed'), 400)
        self.send(data)
        self.send(data, 400)
        event.refresh_from_db()
        self.assertEqual((event.status, event.command), ('played', {}))
        other = self.queue('tv_output', 'resume')
        self.assertEqual(self.poll()['event'], other.pk)
        self.send(dict(action='ack', event=other.pk, result='resumed'))
        self.assertIsNone(self.poll())

    def test_expiry_pause_and_session_changes(self):
        self.assertEqual(self.queue().status, 'skipped')
        self.poll()
        rule = self.rule()
        first, second = self.queue(rule=rule), self.queue()
        engine.cancel_routines()
        first.refresh_from_db()
        self.assertEqual(first.status, 'cancelled')
        self.assertEqual(self.poll()['event'], second.pk)
        home_outputs.expire(timezone.now() + timedelta(seconds=26))
        second.refresh_from_db()
        self.assertEqual((second.status, second.command), ('expired', {}))
        self.send(dict(action='ack', result='played', event=second.pk), 400)
        request = self.queue()
        self.send(dict(action='poll', tv_output=1))
        request.refresh_from_db()
        self.assertEqual(request.status, 'cancelled')
        self.assertIsNone(self.poll())

    def test_revoke_clears_commands_and_prevents_another_poll(self):
        self.poll()
        rule = self.rule()
        item = self.queue(rule=rule)
        response = self.client.post('/control/admin/configure/', dict(action='capabilities', key=self.device.pk,
                                                                      capability='display'), **self.admin)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(self.url, **self.member).status_code, 403)
        item.refresh_from_db()
        rule.refresh_from_db()
        self.assertEqual((item.status, rule.mode), ('cancelled', 'off'))
        self.assertNotIn(f'output@{self.device.pk}', engine.state().signals)

    def test_reject_arbitrary_fields_and_speaker_as_signal(self):
        for data in [dict(action='poll', speaker='0'), dict(action='poll', display='1'),
                     dict(action='ack', result='unknown', event='2'), dict(action='poll', speaker=1, text='hello')]:
            self.send(data, 400)
        for data in [dict(speaker='1'), dict(display='other'), dict(tv_output='resume')]:
            self.assertEqual(self.client.post('/control/listener/', data, **self.member).status_code, 400)
        self.assertIsNone(HomeListener.objects.get().seen)
        self.assertFalse(HomeEvent.objects.exists())

    def test_admin_manual_test_no_delivery_until_requested(self):
        self.poll()
        self.assertFalse(HomeEvent.objects.exists())
        data = dict(key=self.device.pk, output='speaker', cue='soft')
        path = '/control/admin/outputs/'
        self.assertEqual(self.client.post(path, data, **self.member).status_code, 403)
        self.assertEqual(self.client.post(path, dict(data, cue='speech'), **self.admin).status_code, 400)
        self.assertEqual(self.client.post(path, data, **self.admin).status_code, 302)
        self.assertEqual(self.poll()['cue'], 'soft')

    def test_manual_channel_requires_stereo_and_preserves_default(self):
        path = '/control/admin/outputs/'
        data = dict(key=self.device.pk, output='speaker', cue='soft')
        self.poll()
        self.assertFalse(self.client.get(path, **self.admin).context['devices'][0].stereo)
        self.assertEqual(self.client.post(path, dict(data, channel='right'), **self.admin).status_code, 302)
        skipped = HomeEvent.objects.get()
        self.assertEqual((skipped.status, skipped.command), ('skipped', {}))
        self.assertIn('Right only', skipped.detail)
        stereo = dict(action='poll', speaker='1', stereo='1')
        self.assertIsNone(self.send(stereo)['command'])
        page = self.client.get(path, **self.admin)
        self.assertTrue(page.context['devices'][0].stereo)
        self.assertEqual(set(dict(page.context['channels'])), {'left', 'right'})
        for side in ['left', 'right', '']:
            self.assertEqual(self.client.post(path, dict(data, channel=side), **self.admin).status_code, 302)
            job = HomeEvent.objects.get(status='pending')
            expected = dict(event=job.pk, output='speaker', cue='soft')
            if side:
                expected['channel'] = side
            self.assertEqual(self.send(stereo)['command'], expected)
            self.send(dict(action='ack', event=job.pk, result='played'))
            job.refresh_from_db()
            self.assertEqual((job.status, job.command), ('played', {}))

    def test_stereo_readiness_must_be_fresh_and_continuous(self):
        stereo = dict(action='poll', speaker='1', stereo='1')
        self.send(stereo)
        rule = self.rule()
        rule.options['channel'] = 'left'
        rule.save()
        self.assertTrue(home_outputs.queue_rule(rule, timezone.now()))
        self.assertIsNone(self.poll())
        self.assertEqual(HomeEvent.objects.get().status, 'cancelled')
        self.send(stereo)
        ordinary = self.queue()
        self.assertTrue(home_outputs.queue_rule(rule, timezone.now()))
        self.assertEqual(self.poll()['event'], ordinary.pk)
        self.assertIsNone(self.send(stereo)['command'])
        self.assertEqual(HomeEvent.objects.filter(status='cancelled', command={}).count(), 2)
        later = timezone.now() + timedelta(seconds=30)
        with patch('django.utils.timezone.now', return_value=later):
            page = self.client.get('/control/admin/outputs/', **self.admin)
            self.assertFalse(page.context['devices'][0].stereo)
            self.assertFalse(home_outputs.queue_rule(rule, later))
        self.assertEqual(HomeEvent.objects.get(status='skipped').command, {})

    def test_rule_channel_never_reaches_tv(self):
        stereo = dict(action='poll', speaker='1', tv_output='1', stereo='1')
        self.send(stereo)
        rule = self.rule()
        rule.options.update(channel='right', tv=self.device.pk)
        rule.save()
        self.assertTrue(home_outputs.queue_rule(rule, timezone.now()))
        first = self.send(stereo)['command']
        self.assertEqual((first['output'], first['channel']), ('speaker', 'right'))
        second = self.send(stereo)['command']
        self.assertEqual(second, dict(event=second['event'], output='tv_output', cue='resume'))

    def test_stereo_is_neither_a_scope_nor_a_free_form_command(self):
        for data in [dict(action='poll', stereo=1), dict(action='poll', tv_output=1, stereo=1),
                     dict(action='poll', speaker=1, stereo=0), dict(action='poll', speaker=1, channel='left'),
                     [('action', 'poll'), ('speaker', 1), ('stereo', 1), ('stereo', 1)]]:
            self.send(data, 400)
        path = '/control/admin/outputs/'
        data = dict(key=self.device.pk, output='speaker', cue='bell')
        for bad in [dict(data, channel='center'), dict(data, channel=['left', 'right']),
                    dict(data, output='tv_output', cue='resume', channel='left'),
                    dict(data, output='tv_output', cue='resume', channel='')]:
            self.assertEqual(self.client.post(path, bad, **self.admin).status_code, 400)
        self.assertFalse(HomeEvent.objects.exists())
        self.assertNotIn(f'output@{self.device.pk}', engine.state().signals)

    def test_sensor_and_pc_history_are_separate_and_deduplicated(self):
        device = self.device
        device.scopes.extend(['ambient_light', 'room_activity', 'audio', 'gaming', 'fullscreen', 'den_tv'])
        device.history = True
        device.save()
        def report(**data):
            self.assertEqual(self.client.post('/control/listener/', data, **self.member).status_code, 204)

        for _ in range(2):
            report(display='on', audio='playing', gaming='yes', fullscreen='no', den_tv='running')
            report(ambient_light='bright')
            report(room_activity='quiet')
        self.assertEqual(HomeEvent.objects.count(), 1)
        self.assertIn('Screen', HomeEvent.objects.get().detail.title())
        device.scopes.append('sensor_history')
        device.save(update_fields=['scopes'])
        for _ in range(2):
            report(room_activity='active')
            report(ambient_light='dim')
        self.assertEqual(HomeEvent.objects.filter(status='observed').count(), 3)
        device.refresh_from_db()
        self.assertEqual(device.sample['audio'], 'playing')
        self.assertNotIn('ambient_light', device.sample)

    def test_phone_history_is_explicit_and_records_changes(self):
        self.device.scopes = ['presence']
        self.device.save()
        def phone(action):
            return self.client.post('/control/listener/', dict(presence=action), **self.member)

        self.assertEqual(phone('home').status_code, 204)
        self.assertFalse(HomeEvent.objects.exists())
        self.device.history = True
        self.device.save(update_fields=['history'])
        for value in ['home', 'away', 'away', 'home']:
            phone(value)
        self.assertEqual(list(HomeEvent.objects.filter(status='reported').order_by('pk')
                              .values_list('detail', flat=True)), ['Away', 'Home'])

    def test_hue_fades_and_observed_changes(self):
        client = Mock()
        for level in [60, 0]:
            event = engine.issue('Demo', 'Test', dict(levels={'entry': level}, fade=15), timezone.now())
            home_worker.dispatch(client)
            event.refresh_from_db()
            self.assertEqual(event.status, 'sent')
        self.assertEqual(client.set_look.call_args_list[0].kwargs['duration'], 15000)
        client.set_look.assert_called_with('entry', on=False, brightness=1, duration=15000)
        for index, on in enumerate([False, False, True, True]):
            engine.update_light('entry', on, 60 if on else None, self.now + timedelta(seconds=index))
        self.assertEqual(HomeEvent.objects.filter(status='observed').count(), 1)

    def test_no_dispatch_after_stale_condition(self):
        self.device.sample = {'display': 'on'}
        self.device.seen = self.now
        self.device.save()
        self.poll()
        rule = self.rule()
        rule.options['conditions'] = [f'display@{self.device.pk}=on']
        rule.save()
        event = self.queue(rule=rule)
        self.device.seen -= timedelta(minutes=4)
        self.device.save()
        self.assertIsNone(self.poll())
        event.refresh_from_db()
        self.assertEqual(event.status, 'cancelled')

    def test_departure_invalidates_exact_phone_before_anyone_delivery(self):
        self.poll()
        rule = self.rule()
        rule.source = 'any'
        rule.trigger, rule.start, rule.end = 'phone', time(0), time(23, 59)
        rule.days = [str(day) for day in range(7)]
        rule.scene = 'welcome'
        rule.modified = self.now - timedelta(days=2)
        rule.save()
        when = self.now.replace(hour=12)
        with patch('django.utils.timezone.now', return_value=when):
            self.poll()
            engine.ingest({'mobile@123': True}, when)
            self.assertEqual(HomeEvent.objects.filter(status__in=['pending', 'queued']).count(), 2)
            engine.ingest({'mobile@123': False, 'mobile@456': True}, when)
            self.assertIsNone(engine.claim(when))
            self.assertIsNone(self.poll())
            self.assertEqual(HomeEvent.objects.filter(status='cancelled').count(), 2)

    def test_history_off_omits_listener_change_metadata(self):
        self.device.scopes = ['presence']
        self.device.save()
        reply = self.client.post('/control/listener/', dict(presence='home'), **self.member)
        self.assertEqual(reply.status_code, 204)
        rows = [row for row in home_debug._recent if row['trace'] == reply['X-Den-Trace']]
        self.assertFalse(any(row.get('scope') in ('presence', 'mobile') or 'rising' in row for row in rows))

    def test_debug_rotation_correlation_and_redaction(self):
        logger = logging.getLogger('den.home.test')
        logger.propagate = False
        with patch.object(home_debug, '_log', logger):
            home_debug.configure(self.folder)
            handler = logger.handlers[0]
            self.addCleanup(handler.close)
            self.addCleanup(logger.removeHandler, handler)
            handler.maxBytes = 1100
            secret = 'do-not-log-credentials'
            for _ in range(15):
                home_debug.trace('listener.receive', listener=1, rule=1, scope=secret, message=secret,
                                 result=secret, error=ValueError(secret))
            response = self.client.get('/control/admin/checks/?q=' + secret, **self.admin)
            self.assertEqual(response.status_code, 200)
            rows = [json.loads(line) for path in self.folder.glob('home-debug.jsonl*')
                    for line in path.read_text().splitlines()]
            self.assertTrue((self.folder / 'home-debug.jsonl.1').is_file())
            self.assertNotIn(secret, json.dumps(rows))
            self.assertNotIn('sam-node', json.dumps(rows))
            trace = response['X-Den-Trace']
            self.assertEqual([r['stage'] for r in rows if r['trace'] == trace],
                             ['request.start', 'request.finish'])
            self.assertContains(self.client.get('/control/admin/diagnostics/?trace=' + trace, **self.admin),
                                'route=control_checks')
