"""DOC: home_control#room-activity"""
from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from . import home_engine as engine
from .models import HomeEvent, HomeLight, HomeListener, HomeRule
from .test_comments import identity_map, person_headers


ADMIN = dict(secure=True, **person_headers('alex'))
PC = dict(secure=True, **person_headers('sam'))
CONSOLE = '/control/admin/'
CONFIGURE = CONSOLE + 'configure/'
STATUS = CONSOLE + 'room-status/'
REPORT = '/control/listener/'
AT = datetime(2026, 2, 4, 17, 5, 12, tzinfo=UTC)


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_DISPLAY_TIME_ZONE='UTC',
                   DEN_HOME_ASSISTANT={'lights': {'desk': 'light.demo'}}, DEN_HOME_BLUETOOTH=None,
                   DEN_HUE_BRIDGE=None)
class RoomActivityTests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.pc = HomeListener.objects.create(node='sam-node', name='Office', scopes=['room_activity'])
        self.key = f'room@{self.pc.pk}'

    def report(self, fields, delay=0, status=204, sender=PC):
        with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=delay)):
            response = self.client.post(REPORT, fields, **sender)
        self.assertEqual(response.status_code, status)

    def console(self, delay=0):
        with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=delay)):
            return self.client.get(CONSOLE, **ADMIN)

    def test_admin_scope_and_revoke_clear_only_this_listener(self):
        self.pc.delete()
        self.assertContains(self.console(), 'value="room_activity"')
        form = dict(action='enroll', name='Study', node='sam-node', scopes=['room_activity'])
        self.assertEqual(self.client.post(CONFIGURE, form, **PC).status_code, 403)
        for scope in ('presence', 'room_activity', 'unknown'):
            invalid = {**form, 'scopes': ['room_activity', scope]}
            self.assertEqual(self.client.post(CONFIGURE, invalid, **ADMIN).status_code, 400)
        self.assertFalse(HomeListener.objects.exists())
        self.assertEqual(self.client.post(CONFIGURE, form, **ADMIN).status_code, 302)
        pc = HomeListener.objects.get()
        self.assertEqual(pc.scopes, ['room_activity'])
        self.assertFalse(engine.state().signals)
        self.report({'room_activity': 'active'})
        second = HomeListener.objects.create(node='alex-node', name='Kitchen', scopes=['room_activity'])
        self.report({'room_activity': 'quiet'}, sender=ADMIN)
        self.assertEqual(set(engine.state().signals), {f'room@{pc.pk}', f'room@{second.pk}'})
        revoke = dict(action='revoke', key=pc.pk)
        self.assertEqual(self.client.post(CONFIGURE, revoke, **ADMIN).status_code, 302)
        self.assertEqual(list(engine.state().signals), [f'room@{second.pk}'])
        self.report({'room_activity': 'quiet'}, status=403)

    def test_verified_device_and_csrf_mandatory(self):
        client = Client(enforce_csrf_checks=True)
        csrf = client.get(REPORT, **PC).json()['csrfToken']
        request = dict(data='room_activity=active', content_type='application/x-www-form-urlencoded',
                       HTTP_ORIGIN='https://testserver', HTTP_REFERER='https://testserver' + REPORT)
        self.assertEqual(client.post(REPORT, **request, **PC).status_code, 403)
        request['HTTP_X_CSRFTOKEN'] = csrf
        self.assertEqual(client.post(REPORT, **request, **ADMIN).status_code, 403)
        self.assertEqual(client.post(REPORT, **request, secure=True).status_code, 403)
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(client.post(REPORT, **request, **PC).status_code, 403)
        self.assertFalse(engine.state().signals)
        response = client.post(REPORT, **request, **PC)
        self.assertEqual((response.status_code, response.content), (204, b''))
        self.assertTrue(engine.state().signals[self.key]['on'])
        self.pc.refresh_from_db()
        self.assertEqual((self.pc.sample, self.pc.seen), ({}, None))
        self.assertFalse(HomeEvent.objects.exists())

    def test_room_scope_never_granted_to_phone_or_unapproved_pc(self):
        for scopes in ([], ['activity', 'door_candidate'], ['presence'], ['room_activity', 'presence']):
            self.pc.scopes = scopes
            self.pc.save()
            self.report({'room_activity': 'quiet'}, status=400)
        self.assertFalse(engine.state().signals)
        self.assertFalse(HomeEvent.objects.exists())

    def test_reject_extra_fields_duplicates_files_and_malformed_values(self):
        self.pc.scopes += ['activity', 'door_candidate', 'power', 'battery']
        self.pc.save()
        active = {'room_activity': 'active'}
        self.report(active)
        before = engine.state().signals
        for value in ('', 'idle', 'Active', 'quiet ', 'yes', '0', ['active', 'quiet']):
            self.report({'room_activity': value}, delay=1, status=400)
        for more in ({'activity': 'active'}, {'door_candidate': '1'}, {'power': 'battery'}, {'battery': '56'},
                     {'presence': 'away'}, {'seen': '123'}, {'node': 'other'}, {'audio': 'sample'},
                     {'audio': SimpleUploadedFile('sample.bin', b'synthetic')}):
            self.report({**active, **more}, delay=2, status=400)
        self.assertEqual(self.client.post(REPORT, active, content_type='application/json', **PC).status_code, 400)
        self.assertEqual(self.client.post(REPORT + '?time=123', active, **PC).status_code, 400)
        self.assertEqual(self.client.post(REPORT + '?room_activity=active', {}, **PC).status_code, 400)
        self.assertEqual(engine.state().signals, before)
        self.pc.refresh_from_db()
        self.assertEqual((self.pc.sample, self.pc.seen), ({}, None))
        self.assertFalse(HomeEvent.objects.exists())

    def test_admin_latest_only_until_exactly_thirty_seconds(self):
        self.assertContains(self.console(), 'No recent reading')
        self.report({'room_activity': 'active'})
        first = self.console(29)
        self.assertContains(first, 'Recent room activity')
        self.assertContains(first, '5:05:12 p.m.')
        self.assertContains(first, 'Quiet does not mean empty.')
        self.assertEqual(self.client.get(CONSOLE, **PC).status_code, 403)
        self.assertEqual(engine.state().signals,
                         {self.key: dict(on=True, seen=AT.timestamp(), binding=engine.binding())})
        self.report({'room_activity': 'quiet'}, delay=29)
        latest = self.console(58)
        self.assertContains(latest, 'No recent activity')
        self.assertNotContains(latest, 'Recent room activity')
        self.assertContains(latest, '5:05:41 p.m.')
        self.assertEqual(engine.state().signals,
                         {self.key: dict(on=False, seen=AT.timestamp() + 29, binding=engine.binding())})
        self.assertContains(self.console(59), 'No recent reading')
        engine.ingest({}, AT + timedelta(seconds=59), clock=True)
        self.assertFalse(engine.state().signals)
        self.assertFalse(HomeEvent.objects.exists())

    def test_future_and_mismatched_readings_are_hidden_and_cleared(self):
        self.report({'room_activity': 'active'})
        self.assertContains(self.console(-1), 'No recent reading')
        engine.ingest({}, AT - timedelta(seconds=1))
        self.assertFalse(engine.state().signals)
        self.report({'room_activity': 'active'})
        with self.settings(DEN_HOME_ASSISTANT=None):
            self.assertContains(self.console(2), 'No recent reading')
            engine.ingest({}, AT + timedelta(seconds=2))
            self.assertFalse(engine.state().signals)

    def test_room_status_is_admin_only_and_excludes_unrelated_data(self):
        HomeListener.objects.create(node='alex-node', name='Other', scopes=['activity'])
        self.report({'room_activity': 'active'})
        self.assertEqual(self.client.get(STATUS, **PC).status_code, 403)
        self.assertEqual(self.client.get(STATUS, secure=True).status_code, 403)
        self.assertEqual(self.client.post(STATUS, **ADMIN).status_code, 405)
        self.assertEqual(self.client.head(STATUS, **ADMIN).status_code, 405)
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(self.client.get(STATUS, **ADMIN).status_code, 403)
        with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=24)):
            reply = self.client.get(STATUS, **ADMIN)
        self.assertEqual(reply['Cache-Control'], 'no-store')
        expected = dict(status='active', seen=AT.timestamp(), time='5:05:12 p.m.')
        self.assertEqual(reply.json(), {'now': AT.timestamp() + 24, 'readings': {str(self.pc.pk): expected}})
        self.assertFalse(HomeEvent.objects.exists())
        page = self.console(24)
        self.assertContains(page, f'data-room-url="{STATUS}"')
        self.assertContains(page, f'data-room-listener="{self.pc.pk}"', count=1)
        self.assertContains(page, 'home-control.js?v=camera1')

    def test_room_status_expiry_and_revocation_without_reloading_console(self):
        def read(delay):
            with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=delay)):
                return self.client.get(STATUS, **ADMIN).json()['readings']

        unknown = {str(self.pc.pk): dict(status='unknown', seen=None, time='')}
        self.assertEqual(read(0), unknown)
        self.report({'room_activity': 'quiet'})
        self.assertEqual(read(29.99)[str(self.pc.pk)]['status'], 'quiet')
        self.assertEqual(read(30), unknown)
        self.assertIn(self.key, engine.state().signals)
        self.report({'room_activity': 'active'}, delay=31)
        self.assertEqual(read(31)[str(self.pc.pk)]['status'], 'active')
        with self.settings(DEN_HOME_ASSISTANT=None):
            self.assertEqual(read(31), unknown)
        self.client.post(CONFIGURE, dict(action='revoke', key=self.pc.pk), **ADMIN)
        self.assertEqual(read(32), {})

    def test_room_readings_keep_pc_door_and_phone_baselines_unchanged(self):
        self.pc.scopes += ['activity', 'door_candidate', 'battery']
        self.pc.save()
        phone = HomeListener.objects.create(node='alex-node', name='Phone', scopes=['presence'])
        self.report({'activity': 'idle', 'battery': '17'})
        self.report({'door_candidate': '1'}, delay=1)
        self.report({'presence': 'away'}, delay=2, sender=ADMIN)
        before = engine.state().signals
        rule = HomeRule.objects.create(name='Desk on', mode='run', trigger='active', source=f'active@{self.pc.pk}',
                                       start=time(16), end=time(20), days=['2'], scene='on', binding=engine.binding(),
                                       modified=AT - timedelta(minutes=1))
        with patch.object(engine, 'evaluate') as evaluate:
            for delay, status in enumerate(('quiet', 'active', 'quiet'), start=3):
                self.report({'room_activity': status}, delay=delay)
            evaluate.assert_not_called()
        self.pc.refresh_from_db()
        phone.refresh_from_db()
        self.assertEqual((self.pc.sample, self.pc.seen), ({'activity': 'idle', 'battery': 17}, AT))
        self.assertEqual((phone.sample, phone.seen), ({'presence': 'away'}, AT + timedelta(seconds=2)))
        latest = engine.state().signals
        latest.pop(self.key)
        self.assertEqual(latest, before)
        self.assertFalse(HomeEvent.objects.exists() or HomeLight.objects.exists())
        self.report({'activity': 'active'}, delay=6)
        self.assertEqual(HomeEvent.objects.get().command['rule'], rule.pk)
        self.assertEqual(engine.state().signals[self.key]['seen'], AT.timestamp() + 5)

    def test_room_status_is_not_a_trigger_or_door(self):
        phone = HomeListener.objects.create(node='alex-node', name='Phone', scopes=['presence'])
        self.report({'room_activity': 'active'})
        triggers, doors = engine.sources()
        self.assertNotIn(self.key, doors)
        self.assertFalse(any(self.key in trigger for trigger in triggers))
        form = dict(name='Test', days=['2'], start='16:00', end='20:00', mode='run', scene='on')
        for data in (dict(trigger='active:' + self.key), dict(trigger='sensor:' + self.key),
                     dict(trigger=f'arrival:mobile@{phone.pk}', door=self.key)):
            result = self.client.post(CONSOLE + 'rules/new/', {**form, **data}, **ADMIN)
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.context['form'].errors)
        self.assertFalse(HomeRule.objects.exists() or HomeEvent.objects.exists())
