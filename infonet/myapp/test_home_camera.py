"""DOC: home_control#camera-readings"""
from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from urllib.parse import urlencode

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
FIELDS = ['ambient_light', 'desk_occupancy']
VALUES = dict(ambient_light='dim', desk_occupancy='clear')
MISSING = dict(status='unknown', seen=None, time='')


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_DISPLAY_TIME_ZONE='UTC',
                   DEN_HOME_ASSISTANT={'lights': {'desk': 'light.demo'}}, DEN_HOME_BLUETOOTH=None,
                   DEN_HUE_BRIDGE=None)
class CameraTests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.pc = HomeListener.objects.create(node='sam-node', name='Office', scopes=FIELDS.copy())
        self.key = str(self.pc.pk)
        self.light = f'ambient_light@{self.key}'
        self.desk = f'desk_occupancy@{self.key}'

    def report(self, fields, delay=0, status=204, sender=PC):
        with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=delay)):
            response = self.client.post(REPORT, fields, **sender)
        self.assertEqual(response.status_code, status)
        if status == 204:
            self.assertEqual(response.content, b'')

    def status(self, delay=0):
        with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=delay)):
            response = self.client.get(STATUS, **ADMIN)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return response.json()

    def allow(self, *fields):
        reply = self.client.post(CONFIGURE, dict(action='camera', key=self.key, scopes=fields), **ADMIN)
        self.assertEqual((reply.status_code, reply.url), (302, CONSOLE + '#devices'))
        self.pc.refresh_from_db()

    def test_grant_by_admin_only_and_no_phone_or_duplicate_scope(self):
        self.pc.delete()
        enroll = dict(action='enroll', node='sam-node', name='Office')
        for scopes in (['presence', *FIELDS], ['presence', FIELDS[0]], [FIELDS[1]] * 2):
            self.assertEqual(self.client.post(CONFIGURE, {**enroll, 'scopes': scopes}, **ADMIN).status_code, 400)
        self.assertFalse(HomeListener.objects.exists())
        self.assertEqual(self.client.post(CONFIGURE, enroll, **ADMIN).status_code, 302)
        self.assertEqual(HomeListener.objects.get().scopes, [])
        self.report(VALUES, status=400)
        phone = HomeListener.objects.create(node='alex-node', name='Phone', scopes=['presence'])
        self.report(VALUES, status=400, sender=ADMIN)
        reply = self.client.post(CONFIGURE, dict(action='camera', key=phone.pk, scopes=FIELDS), **ADMIN)
        self.assertEqual(reply.status_code, 400)
        phone.refresh_from_db()
        self.assertEqual(phone.scopes, ['presence'])
        page = self.client.get(CONSOLE, **ADMIN)
        self.assertContains(page, 'data-camera-permissions', count=1)
        self.assertContains(page, 'Den Camera.cmd')
        self.assertNotContains(page, 'data-camera-scope=')
        self.assertNotIn('cameras', self.status())

    def test_enroll_one_camera_field_and_grant_the_other_independently(self):
        self.pc.delete()
        form = dict(action='enroll', node='sam-node', name='Office', scopes=['ambient_light'])
        self.assertEqual(self.client.post(CONFIGURE, form, **ADMIN).status_code, 302)
        self.pc = HomeListener.objects.get()
        self.key = str(self.pc.pk)
        self.report(VALUES, status=400)
        self.assertFalse(engine.state().signals)
        self.report({'ambient_light': 'bright'})
        self.assertEqual(set(self.status()['cameras'][self.key]), {'ambient_light'})
        self.allow('desk_occupancy')
        self.assertFalse(engine.state().signals)
        self.report({'ambient_light': 'dark'}, status=400)
        self.report({'desk_occupancy': 'occupied'})
        self.assertEqual(set(self.status()['cameras'][self.key]), {'desk_occupancy'})
        self.assertIsNone(self.pc.seen)

    def test_scope_update_is_narrow_and_csrf_protected(self):
        form = dict(action='camera', key=self.key, scopes=['ambient_light'])
        self.assertEqual(self.client.post(CONFIGURE, form, **PC).status_code, 403)
        self.assertEqual(self.client.post(CONFIGURE, form, secure=True).status_code, 403)
        for change in (
            dict(scopes=['activity']), dict(scopes=['room_activity']), dict(scopes=['presence']),
            dict(scopes=['desk_occupancy'] * 2), dict(scopes=['unknown']), dict(name='Renamed'), dict(node='other'),
            dict(key=[self.key, self.key]), dict(key='0'), dict(action=['revoke', 'camera']),
            dict(action=['camera', 'revoke']),
        ):
            self.assertEqual(self.client.post(CONFIGURE, {**form, **change}, **ADMIN).status_code, 400)
        self.assertEqual(self.client.post(CONFIGURE + '?test=1', form, **ADMIN).status_code, 400)
        client = Client(enforce_csrf_checks=True)
        token = client.get(CONSOLE, **ADMIN).cookies['csrftoken'].value
        headers = dict(HTTP_ORIGIN='https://testserver', **ADMIN)
        self.assertEqual(client.post(CONFIGURE, form, **headers).status_code, 403)
        self.assertEqual(HomeListener.objects.get().scopes, FIELDS)
        self.assertFalse(HomeEvent.objects.exists())
        self.assertEqual(client.post(CONFIGURE, form, **headers, HTTP_X_CSRFTOKEN=token).status_code, 302)
        self.assertEqual(HomeListener.objects.get().scopes, ['ambient_light'])

    def test_report_requires_verified_identity_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        token = client.get(REPORT, **PC).json()['csrfToken']
        data = dict(data=urlencode(VALUES), content_type='application/x-www-form-urlencoded',
                    HTTP_ORIGIN='https://testserver', HTTP_REFERER='https://testserver' + REPORT)
        self.assertEqual(client.post(REPORT, **data, **PC).status_code, 403)
        data['HTTP_X_CSRFTOKEN'] = token
        self.assertEqual(client.post(REPORT, **data, **ADMIN).status_code, 403)
        self.assertEqual(client.post(REPORT, **data, secure=True).status_code, 403)
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(client.post(REPORT, **data, **PC).status_code, 403)
        self.assertFalse(engine.state().signals)
        self.assertEqual(client.post(REPORT, **data, **PC).status_code, 204)
        self.assertEqual(set(engine.state().signals), {self.light, self.desk})
        self.assertFalse(HomeEvent.objects.exists())

    def test_mixed_reports_and_invalid_values_leave_both_readings_intact(self):
        self.pc.scopes += ['activity', 'door_candidate', 'battery', 'room_activity']
        self.pc.save()
        self.report(VALUES)
        original = engine.state().signals
        for more in (
            dict(room_activity='active'), dict(door_candidate='1'), dict(activity='active'), dict(battery=12),
            dict(presence='home'), dict(timestamp=1), dict(node='other'), dict(score='0.8'),
            dict(ambient_light=''), dict(ambient_light='Bright'), dict(ambient_light='clear'),
            dict(ambient_light='dim '), dict(desk_occupancy='unknown'), dict(desk_occupancy='dark'),
            dict(desk_occupancy=['clear', 'clear']), dict(ambient_light=['dim', 'bright']),
            dict(ambient_light='bright', desk_occupancy='yes'), dict(frame='synthetic'),
            dict(image=SimpleUploadedFile('synthetic.bin', b'test')),
        ):
            with self.subTest(fields=list(more)):
                self.report({**VALUES, **more}, 1, status=400)
        self.assertEqual(self.client.post(REPORT, VALUES, content_type='application/json', **PC).status_code, 400)
        self.assertEqual(self.client.post(REPORT + '?time=0', VALUES, **PC).status_code, 400)
        self.assertEqual(self.client.post(REPORT + '?ambient_light=dark', {}, **PC).status_code, 400)
        self.pc.refresh_from_db()
        self.assertEqual((self.pc.sample, self.pc.seen), ({}, None))
        self.assertEqual(engine.state().signals, original)
        self.assertFalse(HomeEvent.objects.exists())

    def test_only_latest_labels_and_local_time_visible_to_admin(self):
        for delay, (light, desk, first, second) in enumerate([
            ('dark', 'occupied', 'Dark', 'Likely occupied'), ('dim', 'clear', 'Dim', 'Looks clear'),
            ('bright', 'calibrate', 'Bright', 'Needs calibration'), ('unclear', 'unclear', 'View uncertain', 'View uncertain')
        ]):
            self.report(dict(ambient_light=light, desk_occupancy=desk), delay)
            fields = dict(seen=AT.timestamp() + delay, binding=engine.binding())
            self.assertEqual(engine.state().signals, {
                self.light: dict(value=light, **fields), self.desk: dict(value=desk, **fields)})
            stamps = dict(seen=AT.timestamp() + delay, time=f'5:05:{12 + delay} p.m.')
            self.assertEqual(self.status(delay), {
                'now': AT.timestamp() + delay, 'readings': {}, 'cameras': {self.key: {
                    'ambient_light': dict(status=light, label=first, **stamps),
                    'desk_occupancy': dict(status=desk, label=second, **stamps),
                }}})
            with patch('django.utils.timezone.now', return_value=AT + timedelta(seconds=delay)):
                page = self.client.get(CONSOLE, **ADMIN)
            self.assertContains(page, 'Relative light')
            self.assertContains(page, f'<strong data-room-state>{first}</strong>', html=True)
            self.assertContains(page, f'<strong data-room-state>{second}</strong>', html=True)
        self.assertEqual(self.client.get(STATUS, **PC).status_code, 403)
        self.assertEqual(self.client.get(STATUS, secure=True).status_code, 403)
        self.assertNotContains(self.client.get('/control/', **PC), 'data-camera-scope')
        self.assertFalse(HomeEvent.objects.exists())

    def test_independent_ages_missing_values_and_binding(self):
        self.assertEqual(self.status()['cameras'][self.key], dict.fromkeys(FIELDS, MISSING))
        self.report(VALUES)
        self.report({'desk_occupancy': 'unclear'}, delay=25)
        self.assertEqual(self.status(29.99)['cameras'][self.key]['ambient_light']['status'], 'dim')
        views = self.status(30)['cameras'][self.key]
        self.assertEqual(views['ambient_light'], MISSING)
        self.assertEqual(views['desk_occupancy']['status'], 'unclear')
        engine.ingest({}, AT + timedelta(seconds=30), clock=True)
        self.assertEqual(list(engine.state().signals), [self.desk])
        self.assertEqual(self.status(55)['cameras'][self.key], dict.fromkeys(FIELDS, MISSING))
        engine.ingest({}, AT + timedelta(seconds=55))
        self.assertFalse(engine.state().signals)
        self.report(VALUES)
        self.assertEqual(self.status(-1)['cameras'][self.key], dict.fromkeys(FIELDS, MISSING))
        with self.settings(DEN_HOME_ASSISTANT=None):
            self.assertEqual(self.status()['cameras'][self.key], dict.fromkeys(FIELDS, MISSING))
            engine.ingest({}, AT)
            self.assertFalse(engine.state().signals)

    def test_edit_and_disable_preserves_pc_phone_room_door_and_routines(self):
        other = ['activity', 'door_candidate', 'room_activity', 'battery']
        self.pc.scopes = other.copy()
        self.pc.save()
        phone = HomeListener.objects.create(node='alex-node', name='Phone', scopes=['presence'])
        self.report(dict(activity='idle', battery=57))
        self.report(dict(presence='away'), 1, sender=ADMIN)
        self.report(dict(room_activity='quiet'), 2)
        self.report(dict(door_candidate='1'), 3)
        before = engine.state().signals
        rule = HomeRule.objects.create(name='Desk on', mode='run', trigger='active', source=f'active@{self.key}',
                                       start=time(16), end=time(20), days=['2'], scene='on', binding=engine.binding(),
                                       modified=AT - timedelta(minutes=1))
        baseline = engine.sources()
        self.allow(*FIELDS)
        self.assertEqual(engine.sources(), baseline)
        self.assertEqual(self.pc.scopes, other + FIELDS)
        with patch.object(engine, 'evaluate') as evaluate:
            self.report(VALUES, 4)
            self.report(dict(desk_occupancy='occupied'), 5)
            evaluate.assert_not_called()
        self.assertEqual(self.status(6)['readings'][self.key]['status'], 'quiet')
        self.assertEqual(HomeEvent.objects.count(), 1)
        self.assertFalse(HomeLight.objects.exists())
        saved = engine.state().signals[self.desk]
        self.allow('desk_occupancy')
        self.assertEqual(engine.state().signals, {**before, self.desk: saved})
        self.report(VALUES, 7, 400)
        self.allow(*FIELDS)
        self.assertEqual(self.status(8)['cameras'][self.key]['ambient_light'], MISSING)
        self.allow()
        self.assertNotIn('cameras', self.status(8))
        self.assertEqual(self.pc.scopes, other)
        self.assertEqual(engine.state().signals, before)
        self.assertEqual((self.pc.sample, self.pc.seen), ({'activity': 'idle', 'battery': 57}, AT))
        phone.refresh_from_db()
        self.assertEqual((phone.sample, phone.seen), ({'presence': 'away'}, AT + timedelta(seconds=1)))
        rule.refresh_from_db()
        self.assertEqual((rule.mode, rule.last_match), ('run', None))
        self.report(dict(activity='active'), 9)
        self.assertEqual(HomeEvent.objects.get(status='queued').command['rule'], rule.pk)

    def test_full_revoke_removes_only_the_target_camera(self):
        second = HomeListener.objects.create(node='alex-node', name='Other PC', scopes=FIELDS.copy())
        self.report(VALUES)
        self.report(dict(ambient_light='bright'), sender=ADMIN)
        self.assertEqual(self.client.post(CONFIGURE, dict(action='revoke', key=self.key), **ADMIN).status_code, 302)
        self.assertEqual(list(engine.state().signals), [f'ambient_light@{second.pk}'])
        self.assertEqual(list(self.status()['cameras']), [str(second.pk)])
        self.report(VALUES, status=403)
