"""DOC: home_devices#verification"""
from datetime import timedelta
import json
from pathlib import Path
import tempfile

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import home_devices, home_engine as engine
from .models import HomeDevice, HomeEvent, HomeLight, HomeListener, HomeState
from .test_comments import identity_map, person_headers
from .test_home_control import HUB


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_HUE_BRIDGE=HUB,
                   DEN_HOME_BLUETOOTH=None, DEN_DISPLAY_TIME_ZONE='UTC')
class HomeDeviceTests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.admin = dict(secure=True, **person_headers('alex'))
        self.member = dict(secure=True, **person_headers('sam'))
        self.inventory = reverse('control_devices')
        self.new = reverse('control_device_new')
        self.pc = HomeListener.objects.create(node='sam-node', name='Studio PC', scopes=['speaker'])
        self.host = dict(code='workstation', name='Studio computer', kind='computer',
                         listener=self.pc.pk, room='Studio', status='reported')
        self.speaker = dict(code='monitor-a', name='Nearfield A', kind='speaker', listener=self.pc.pk,
                            channel='left', position='Tall silver stand', direction='Acoustic panels',
                            status='reported', notes='Reference marker <A>')

    def post(self, url, data, status=302):
        response = self.client.post(url, data, **self.admin)
        self.assertEqual(response.status_code, status)
        if status == 302:
            self.assertEqual(response.url, self.inventory)
        return response

    def test_admin_and_csrf_required_for_each_write_path(self):
        self.post(self.new, self.speaker)
        edit = reverse('control_device', args=[HomeDevice.objects.get().pk])
        client = Client(enforce_csrf_checks=True)
        for url, data in ((self.inventory, {'records': json.dumps([self.host])}),
                          (self.new, self.host), (edit, {'remove': '1'})):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, **self.member).status_code, 403)
                self.assertEqual(self.client.post(url, data, **self.member).status_code, 403)
                self.assertEqual(client.post(url, data, **self.admin).status_code, 403)
        response = client.get(self.new, **self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(client.post(self.new, self.host, HTTP_ORIGIN='https://testserver',
                                     HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value, **self.admin).status_code, 302)
        self.assertEqual(HomeDevice.objects.count(), 2)
        self.assertFalse(HomeEvent.objects.exists())
        self.assertFalse(HomeState.objects.exists())

    def test_edit_preserves_code_and_removal_leaves_permissions_alone(self):
        self.post(self.new, self.speaker)
        record = HomeDevice.objects.get()
        edit = reverse('control_device', args=[record.pk])
        self.assertTrue(self.client.get(edit, **self.admin).context['form'].fields['code'].disabled)
        self.post(edit, dict(self.speaker, code='new-id'), 400)
        changed = dict(self.speaker, name='Revised name')
        del changed['code']
        self.post(edit, dict(changed, channel=['left', 'right']), 400)
        self.post(edit, changed)
        record.refresh_from_db()
        self.assertEqual((record.name, record.code), ('Revised name', self.speaker['code']))
        self.post(edit, dict(remove=1, name='Unexpected field'), 400)
        self.post(edit, dict(remove=1))
        self.assertEqual(self.client.get(edit, **self.admin).status_code, 404)
        self.assertFalse(HomeDevice.objects.exists())
        self.pc.refresh_from_db()
        self.assertEqual(self.pc.scopes, ['speaker'])
        self.assertFalse(HomeEvent.objects.exists())

    def test_import_is_atomic_strict_and_additive(self):
        self.post(self.new, self.host)
        right = dict(self.speaker, code='monitor-b', channel='right', x_cm=-25, y_cm=None)
        for row in [dict(right, code=self.host['code']), dict(right, channel='left'), dict(right, binding='x'),
                    dict(right, as_of=20000101), dict(right, x_cm=True), dict(right, notes=['list']), None]:
            with self.subTest(row=row):
                self.post(self.inventory, {'records': json.dumps([self.speaker, row])}, 400)
                self.assertEqual(HomeDevice.objects.get().code, self.host['code'])
        duplicate = json.dumps([self.speaker]).replace('"code":', '"code":"first","code":')
        overflow = [dict(self.speaker, code=f'spare-{i}', listener=None) for i in range(65)]
        for raw in ['[', '{}', '[]', duplicate, json.dumps(overflow)]:
            self.post(self.inventory, {'records': raw}, 400)
        self.post(self.inventory, {'records': json.dumps([self.speaker, right])})
        self.assertEqual(HomeDevice.objects.count(), 3)
        record = HomeDevice.objects.get(code='monitor-b')
        self.assertEqual((record.channel, record.x_cm, record.y_cm), ('right', -25, None))
        self.assertFalse(HomeEvent.objects.exists())

    def test_import_and_editor_share_inventory_limit(self):
        HomeDevice.objects.bulk_create([HomeDevice(code=f'sensor-{i}', name='Sensor', kind='sensor', status='unknown')
                                        for i in range(home_devices.LIMIT - 1)])
        self.post(self.inventory, {'records': json.dumps([self.host, self.speaker])}, 400)
        self.post(self.new, self.speaker)
        self.post(self.new, self.host, 400)
        self.assertEqual(HomeDevice.objects.count(), home_devices.LIMIT)

    def test_coordinates_require_valid_bounds_and_measurement_evidence(self):
        today = engine.local(timezone.now()).date()
        data = dict(self.speaker, x_cm=-10000, y_cm=10000, z_cm=0, yaw=359, pitch=-90,
                    status='measured', as_of=today.isoformat())
        for key, value in [('x_cm', -10001), ('y_cm', 10001), ('z_cm', -1), ('yaw', 360), ('yaw', -1),
                           ('pitch', 91), ('pitch', -91), ('x_cm', ''), ('y_cm', ''), ('z_cm', ''), ('as_of', ''),
                           ('status', 'guessed'), ('as_of', (today + timedelta(days=1)).isoformat()),
                           ('position', 'too\nmany lines'), ('code', 'bad id')]:
            with self.subTest(key=key, value=value):
                self.post(self.new, {**data, key: value}, 400)
        self.assertFalse(HomeDevice.objects.exists())
        self.post(self.new, data)
        record = HomeDevice.objects.get()
        self.assertEqual((record.x_cm, record.y_cm, record.z_cm, record.yaw, record.pitch, record.as_of),
                         (-10000, 10000, 0, 359, -90, today))

    def test_link_kinds_and_channel_exclusivity(self):
        phone = HomeListener.objects.create(node='phone', name='Test phone', scopes=['presence'])
        other = HomeListener.objects.create(node='other', name='Second PC', scopes=['display'])
        self.post(self.new, self.host)
        self.post(self.new, self.speaker)
        for row in [self.host, dict(self.host, kind='phone'),
                    dict(self.speaker, listener=phone.pk), dict(self.speaker, listener=999),
                    dict(self.speaker, channel=''), dict(self.speaker, channel='rear'),
                    dict(self.host, kind='camera', channel='left'), dict(self.host, kind='light'),
                    self.speaker, dict(self.speaker, channel='full')]:
            with self.subTest(row=row):
                self.post(self.new, dict(row, code='invalid'), 400)
        self.post(self.new, dict(self.speaker, code='monitor-b', channel='right'))
        self.post(self.new, dict(self.speaker, code='single', listener=other.pk, channel='full'))
        self.post(self.new, dict(self.speaker, code='conflict', listener=other.pk), 400)
        self.post(self.new, dict(self.host, code='mobile', kind='phone', listener=phone.pk))
        other.refresh_from_db()
        self.assertEqual(other.scopes, ['display'])
        self.assertEqual(self.client.get(self.inventory, **self.admin).context['missing'], [other])

    def test_move_marks_only_linked_devices_for_review_and_revoke_keeps_records(self):
        camera = dict(self.host, kind='camera', code='cam')
        standalone = dict(self.speaker, code='standalone', listener=None)
        self.post(self.inventory, dict(records=json.dumps([self.host, self.speaker, camera, standalone])))
        pc = HomeDevice.objects.get(kind='computer')
        edit = reverse('control_device', args=[pc.pk])
        changed = dict(self.host, specs='Updated model')
        del changed['code']
        self.post(edit, changed)
        self.assertFalse(HomeDevice.objects.filter(status='review').exists())
        self.post(edit, dict(changed, room='Booth'))
        self.assertEqual(set(HomeDevice.objects.filter(status='review').values_list('code', flat=True)),
                         {'monitor-a', 'cam'})
        self.assertContains(self.client.get(reverse('control_outputs'), **self.admin), 'Check placement')
        result = self.client.post(reverse('control_configure'), dict(action='revoke', key=self.pc.pk), **self.admin)
        self.assertEqual(result.status_code, 302)
        self.assertFalse(HomeListener.objects.exists())
        self.assertEqual(HomeDevice.objects.filter(listener__isnull=True).count(), 4)
        self.assertEqual(HomeDevice.objects.get(code='monitor-a').position, self.speaker['position'])

    def test_placement_stays_private_and_out_of_delivery(self):
        self.post(self.new, self.speaker)
        self.post(self.new, dict(self.speaker, code='spare', name='Spare monitor', listener=''))
        inventory = self.client.get(self.inventory, **self.admin)
        self.assertContains(inventory, 'Reference marker &lt;A&gt;')
        self.assertNotContains(inventory, self.speaker['notes'])
        page = self.client.get(reverse('control_outputs'), **self.admin)
        self.assertNotContains(page, 'Spare monitor')
        for field in ('name', 'position', 'direction'):
            self.assertContains(page, self.speaker[field])
        self.assertEqual(self.client.get(reverse('control_outputs'), **self.member).status_code, 403)
        shared = self.client.get(reverse('control'), **self.member)
        self.assertNotContains(shared, 'Reference marker')
        for field in ('name', 'position', 'direction', 'notes'):
            self.assertNotContains(shared, self.speaker[field])
        self.assertFalse(HomeEvent.objects.exists())
        url = reverse('control_output')
        self.assertEqual(set(self.client.get(url, **self.member).json()), {'csrfToken', 'scopes'})

        def poll():
            return self.client.post(url, 'action=poll&speaker=1&stereo=1',
                                    content_type='application/x-www-form-urlencoded', **self.member).json()

        self.assertIsNone(poll()['command'])
        result = self.client.post(reverse('control_outputs'), dict(key=self.pc.pk, output='speaker',
                                                                   cue='bell', channel='left'), **self.admin)
        self.assertEqual(result.status_code, 302)
        event = HomeEvent.objects.get()
        self.assertEqual(poll()['command'], dict(event=event.pk, output='speaker', cue='bell', channel='left'))
        for field in ('name', 'position', 'direction', 'notes'):
            self.assertNotIn(self.speaker[field], event.detail)

    def test_import_resolves_only_one_exact_lamp_and_keeps_link_on_rename(self):
        row = dict(code='spot', name='Spot', kind='light', light='@match', room='Studio', status='reported')
        data = dict(records=json.dumps([row]))
        self.post(self.inventory, data, 400)
        first = HomeLight.objects.create(key='entry', name='Spot', room='Studio')
        second = HomeLight.objects.create(key='den', name='Spot', room='Studio')
        self.post(self.inventory, data, 400)
        self.assertFalse(HomeDevice.objects.exists())
        second.room = 'Lobby'
        second.save()
        self.post(self.inventory, data)
        first.name = 'Renamed'
        first.save()
        page = self.client.get(self.inventory, **self.admin)
        self.assertEqual(page.context['devices'][0].lamp.name, 'Renamed')
        self.assertEqual(HomeDevice.objects.get().light, 'entry')

    def test_light_links_are_unique_and_reviewed_when_binding_changes(self):
        data = dict(code='fixture', kind='light', name='Test lamp', light='entry', room='Unassigned', status='reported')
        self.post(self.new, dict(data, kind='sensor'), 400)
        self.post(self.new, dict(data, light='missing'), 400)
        self.post(self.new, data)
        self.post(self.new, dict(data, code='duplicate'), 400)
        page = self.client.get(self.inventory, **self.admin)
        self.assertEqual([lamp.key for lamp in page.context['unlinked']], ['den'])
        self.assertEqual(page.context['devices'][0].lamp.key, 'entry')
        with self.settings(DEN_HUE_BRIDGE=dict(HUB, fingerprint='b' * 64)):
            page = self.client.get(self.inventory, **self.admin)
            self.assertEqual(page.context['devices'][0].state, 'Needs review')
            self.assertIsNone(page.context['devices'][0].lamp)
        self.assertFalse(HomeLight.objects.exists())
