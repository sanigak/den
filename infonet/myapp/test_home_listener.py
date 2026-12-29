"""DOC: den_agent#delivery"""
from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path
import tempfile
from time import time as epoch
from unittest.mock import patch
from urllib.parse import urlencode

from django.test import Client, TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from . import home_engine as engine
from .models import HomeEvent, HomeListener, HomeRule


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['console'], DEN_DISPLAY_TIME_ZONE='UTC',
                   DEN_HOME_ASSISTANT={'lights': {'entry': 'light.demo'}, 'sensors': {'door': 'binary_sensor.demo'}},
                   DEN_HOME_BLUETOOTH=None)
class ListenerTests(TestCase):
    def setUp(self):
        self.listener = reverse('control_listener')
        self.configure = reverse('control_configure')
        self.action = reverse('control_action')
        self.map = Path(self.enterContext(tempfile.TemporaryDirectory()))/'devices.json'
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(self.map)))
        self.nodes = {'console': '100.64.0.1', 'pc': '100.64.0.2', 'mobile': '100.64.0.3'}
        self.write_map(epoch())
        self.now = datetime(2026, 2, 4, 17, 5, tzinfo=UTC)

    def write_map(self, generated):
        devices = [{'id': node, 'author': 'Demo', 'login': 'demo@example.invalid', 'addresses': [ip]}
                   for node, ip in self.nodes.items()]
        self.map.write_text(json.dumps({'version': 1, 'generated_at': generated, 'devices': devices}))

    def source(self, node):
        return {'secure': True, 'REMOTE_ADDR': self.nodes[node], 'HTTP_TAILSCALE_USER_LOGIN': 'demo@example.invalid'}

    def add(self, node='pc', scopes=('activity',)):
        return HomeListener.objects.create(node=node, name=node, scopes=list(scopes))

    def send(self, data, status=204, node='pc', delay=0):
        with patch('myapp.home_control.timezone.now', return_value=self.now + timedelta(seconds=delay)):
            result = self.client.post(self.listener, data, **self.source(node))
        self.assertEqual(result.status_code, status)

    def rule(self, kind, listener):
        source = 'mobile' if kind in ('arrival', 'phone') else kind
        return HomeRule.objects.create(
            name=kind, trigger=kind, source=f'{source}@{listener.pk}', start=time(16), end=time(20),
            days=['2'], door='door' if kind == 'arrival' else '', scene='welcome',
            binding=engine.binding(), modified=self.now - timedelta(minutes=1))

    def test_production_identity_required_even_with_same_account(self):
        self.add()
        for invalid in ({'secure': False}, {'REMOTE_ADDR': self.nodes['mobile']}, {'HTTP_TAILSCALE_USER_LOGIN': ''},
                        {'HTTP_TAILSCALE_USER_LOGIN': 'other@example.invalid'}, {'HTTP_TAILSCALE_FUNNEL_REQUEST': '1'}):
            headers = {**self.source('pc'), **invalid}
            self.assertEqual(self.client.get(self.listener, **headers).status_code, 403)
            self.assertEqual(self.client.post(self.listener, {'activity': 'active'}, **headers).status_code, 403)
        with override_settings(DEN_ENV='lan'):
            self.send({'activity': 'active'}, 403)
        self.write_map(epoch() - 301)
        self.send({'activity': 'active'}, 403)
        self.assertIsNone(HomeListener.objects.get().seen)

    def test_csrf_exchange_with_device_and_origin_checks(self):
        pc = self.add(scopes=('activity', 'power', 'battery', 'disk_free'))
        self.add('mobile', ('presence',))
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.listener, '/control/listener/')
        initial = client.get(self.listener, **self.source('pc'))
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(set(initial.json()), {'csrfToken'})
        token = initial.json()['csrfToken']
        self.assertRegex(token, '^[a-zA-Z0-9]{64}$')
        self.assertRegex(initial.cookies['csrftoken'].value, '^[a-zA-Z0-9]{32}$')
        self.assertIsNone(HomeListener.objects.get(pk=pc.pk).seen)
        data = {'activity': 'idle', 'power': 'battery', 'disk_free': 0, 'battery': 100}
        request = dict(self.source('pc'), HTTP_ORIGIN='https://testserver',
                       HTTP_REFERER='https://testserver' + self.listener,
                       data=urlencode(data), content_type='application/x-www-form-urlencoded')
        self.assertEqual(client.post(self.listener, **request).status_code, 403)
        request['HTTP_X_CSRFTOKEN'] = token
        self.assertEqual(client.post(self.listener, **{**request, 'HTTP_ORIGIN': 'https://wrong.invalid'}).status_code,
                         403)
        self.assertEqual(client.post(self.listener, **request).status_code, 204)
        pc.refresh_from_db()
        self.assertEqual(pc.sample, data)
        self.assertIsNotNone(pc.seen)
        self.assertIsNone(HomeListener.objects.get(node='mobile').seen)

    def test_bad_forms_never_replace_readings(self):
        pc = self.add(scopes=('activity', 'power', 'battery'))
        self.send({'activity': 'idle', 'battery': '10'})
        for invalid in ({'node': 'mobile'}, {'activity': ['idle', 'active']}, {'presence': 'home'},
                        {'power': 'charging'}, {'activity': 'locked'}, {'battery': '101'},
                        {'battery': '-1'}, {'battery': '3.5'}, {'activity': 'active', 'disk_free': '10'}):
            self.send(invalid, 400, delay=2)
        result = self.client.post(self.listener, {'activity': 'active'}, content_type='application/json',
                                  **self.source('pc'))
        self.assertEqual(result.status_code, 400)
        pc.refresh_from_db()
        self.assertEqual(pc.sample, {'activity': 'idle', 'battery': 10})
        self.assertEqual(pc.seen, self.now)
        self.assertFalse(engine.state().signals[f'active@{pc.pk}']['on'])

    def test_heartbeat_only_and_omitted_scopes(self):
        pc = self.add(scopes=())
        self.send({'activity': 'idle'}, 400)
        result = self.client.generic('POST', self.listener, CONTENT_TYPE='application/x-www-form-urlencoded',
                                     **self.source('pc'))
        self.assertEqual(result.status_code, 204)
        pc.refresh_from_db()
        self.assertEqual(pc.sample, {})
        self.assertIsNotNone(pc.seen)
        self.assertFalse(engine.state().signals)

    def test_admin_enrollment_scope_rules_and_revocation(self):
        form = {'action': 'enroll', 'name': 'Desk', 'node': 'pc', 'scopes': ['activity']}
        admin = self.source('console')
        self.assertEqual(self.configure, '/control/admin/configure/')
        self.assertEqual(self.client.post(self.configure, form, **self.source('pc')).status_code, 403)
        for invalid in (['activity', 'presence'], ['unknown'], ['power', 'power']):
            self.assertEqual(self.client.post(self.configure, {**form, 'scopes': invalid}, **admin).status_code, 400)
        self.assertFalse(HomeListener.objects.exists())
        self.assertEqual(self.client.post(self.configure, form, **admin).status_code, 302)
        self.assertEqual(self.client.post(self.configure, form, **admin).status_code, 400)
        pc = HomeListener.objects.get()
        self.send({'activity': 'active'})
        rule = self.rule('idle', pc)
        revoke = {'action': 'revoke', 'key': str(pc.pk)}
        self.assertEqual(self.client.post(self.configure, revoke, **self.source('pc')).status_code, 403)
        self.assertEqual(self.client.post(self.configure, revoke, **admin).status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.mode, 'off')
        self.assertFalse(engine.state().signals)
        self.assertFalse(HomeListener.objects.exists())
        self.send({'activity': 'idle'}, 403)

    def test_pc_triggers_require_fresh_changes(self):
        pc = self.add()
        self.rule('active', pc)
        self.rule('idle', pc)
        self.send({'activity': 'active'})
        self.send({'activity': 'active'}, delay=60)
        self.send({'activity': 'idle'}, delay=241)
        self.send({}, delay=260)
        self.assertFalse(engine.state().signals)
        self.send({'activity': 'idle'}, delay=280)
        self.assertFalse(HomeEvent.objects.exists())
        self.send({'activity': 'active'}, delay=340)
        self.send({'activity': 'active'}, delay=400)
        self.send({'activity': 'idle'}, delay=460)
        self.send({'activity': 'active'}, delay=520)
        events = HomeEvent.objects.order_by('pk').values_list('actor', 'status')
        self.assertEqual(list(events), [('active', 'would run'), ('idle', 'would run')])

    def test_phone_requires_explicit_presence_and_keeps_its_own_identity(self):
        mobile = self.add('mobile', ('presence',))
        self.add()
        self.rule('phone', mobile)
        self.send({'presence': 'away'}, node='mobile')
        for invalid in ({}, {'presence': 'unknown'}, {'activity': 'active'}, {'presence': 'home', 'node': 'pc'}):
            self.send(invalid, 400, node='mobile', delay=1)
        mobile.refresh_from_db()
        self.assertEqual(mobile.sample, {'presence': 'away'})
        self.assertEqual(mobile.seen, self.now)
        form = {'action': 'presence', 'presence': 'home'}
        self.assertEqual(self.client.post(self.action, form, **self.source('pc')).status_code, 403)
        with patch('myapp.home_control.timezone.now', return_value=self.now + timedelta(seconds=2)):
            self.assertEqual(self.client.post(self.action, form, **self.source('mobile')).status_code, 302)
        self.send({'presence': 'home'}, node='mobile', delay=3)
        mobile.refresh_from_db()
        self.assertEqual(mobile.sample, {'presence': 'home'})
        self.assertEqual(HomeEvent.objects.get().status, 'would run')
        self.assertEqual(engine.state().signals[f'mobile@{mobile.pk}']['rise'], self.now.timestamp() + 2)

    def test_phone_pairs_with_recent_door_and_revocation_clears_presence(self):
        mobile = self.add('mobile', ('presence',))
        rule = self.rule('arrival', mobile)
        engine.ingest({'door': False}, self.now)
        engine.ingest({'door': True}, self.now + timedelta(seconds=15))
        self.assertFalse(HomeEvent.objects.filter(status='would run').exists())
        self.send({'presence': 'home'}, node='mobile', delay=45)
        self.assertEqual(HomeEvent.objects.filter(status='would run').count(), 1)
        revoke = {'action': 'revoke', 'key': mobile.pk}
        self.assertEqual(self.client.post(self.configure, revoke, **self.source('console')).status_code, 302)
        self.assertNotIn(rule.source, engine.state().signals)
        self.assertIn('door', engine.state().signals)

    def sound_arrival(self):
        pc = self.add(scopes=('activity', 'door_candidate'))
        mobile = self.add('mobile', ('presence',))
        rule = self.rule('arrival', mobile)
        rule.door = f'sound@{pc.pk}'
        rule.save()
        return pc, rule

    def test_candidate_is_a_separate_scoped_event(self):
        pc = self.add()
        self.send({'door_candidate': '1'}, 400)
        pc.scopes = ['door_candidate', 'activity']
        pc.save()
        for invalid in [{'door_candidate': '0'}, {'door_candidate': '1', 'activity': 'idle'},
                        {'door_candidate': ['1', '1']}, {'door_candidate': '1', 'timestamp': 'now'},
                        {'door_candidate': '1', 'audio': SimpleUploadedFile('fake.bin', b'test')}]:
            self.send(invalid, 400)
        self.assertFalse(engine.state().signals)
        self.send({'activity': 'idle'})
        self.send({'door_candidate': '1'}, delay=1)
        self.send({'door_candidate': '1'}, delay=4)
        pc.refresh_from_db()
        self.assertEqual(pc.sample, {'activity': 'idle'})
        self.assertEqual(pc.seen, self.now)
        signals = engine.state().signals
        self.assertEqual(signals[f'sound@{pc.pk}']['rise'], self.now.timestamp()+1)
        self.assertTrue(signals[f'idle@{pc.pk}']['on'])
        self.assertFalse(HomeEvent.objects.exists())
        self.send({'door_candidate': '1'}, delay=6)
        self.assertEqual(engine.state().signals[f'sound@{pc.pk}']['rise'], self.now.timestamp()+6)

    def test_candidate_first_and_admin_revocation(self):
        pc, rule = self.sound_arrival()
        self.send({'door_candidate': '1'})
        self.assertFalse(HomeEvent.objects.filter(status='would run').exists())
        self.send({'presence': 'home'}, node='mobile', delay=120)
        event = HomeEvent.objects.get(status='would run')
        self.assertIn('possible door sound', event.detail)
        self.assertEqual(event.command, {})
        self.assertIsNone(engine.claim(self.now + timedelta(seconds=121)))
        with patch('myapp.home_control.timezone.now', return_value=self.now+timedelta(seconds=122)):
            self.assertContains(self.client.get('/control/admin/', **self.source('console')), 'Possible door sound at')
        revoke = {'action': 'revoke', 'key': pc.pk}
        self.assertEqual(self.client.post(self.configure, revoke, **self.source('console')).status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.mode, 'off')
        self.assertNotIn(rule.door, engine.state().signals)
        self.assertNotIn(rule.door, engine.sources()[1])
        self.send({'door_candidate': '1'}, 403)

    def test_phone_first_rejects_stale_pair_then_accepts_fresh_arrival(self):
        self.sound_arrival()
        self.send({'presence': 'home'}, node='mobile')
        self.send({'door_candidate': '1'}, delay=121)
        self.assertFalse(HomeEvent.objects.filter(status='would run').exists())
        self.send({'presence': 'away'}, node='mobile', delay=300)
        self.send({'presence': 'home'}, node='mobile', delay=360)
        self.send({'door_candidate': '1'}, delay=380)
        self.send({'door_candidate': '1'}, delay=388)
        self.assertEqual(HomeEvent.objects.filter(status='would run').count(), 1)
        self.assertFalse(HomeEvent.objects.exclude(command={}).exists())

    def test_sound_cannot_dispatch_even_if_stored_rule_mode_changes(self):
        _, rule = self.sound_arrival()
        rule.mode = 'run'
        rule.save()
        self.send({'presence': 'home'}, node='mobile')
        self.send({'door_candidate': '1'}, delay=1)
        self.assertFalse(HomeEvent.objects.exclude(command={}).exists())
        event = engine.record('System', 'Test', 'queued', {'levels': {'entry': 60}, 'rule': rule.pk}, self.now)
        self.assertIsNone(engine.claim(self.now + timedelta(seconds=2)))
        event.refresh_from_db()
        self.assertEqual(event.status, 'cancelled')

    def test_rule_form_rejects_live_sound_mode(self):
        _, rule = self.sound_arrival()
        form = {'name': rule.name, 'days': ['2'], 'start': '16:00', 'end': '20:00',
                'trigger': engine.trigger_value(rule), 'door': rule.door, 'mode': 'run', 'scene': rule.scene}
        path = f'/control/admin/rules/{rule.pk}/'
        response = self.client.post(path, form, **self.source('console'))
        self.assertContains(response, 'Watch only or Disabled')
        self.assertEqual(self.client.post(path, {**form, 'mode': 'observe'}, **self.source('console')).status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.mode, 'observe')
