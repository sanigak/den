"""DOC: home_overview#verification"""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.test import TestCase, override_settings

from . import home_engine as engine
from .models import HomeEvent, HomeLight, HomeListener, HomeState
from .test_comments import identity_map, person_headers


PAGE = '/control/admin/overview/'
STATUS = PAGE + 'status/'
ADMIN = dict(secure=True, **person_headers('alex'))
NOW = datetime(2026, 11, 2, 17, 15, 23, tzinfo=UTC)


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_DISPLAY_TIME_ZONE='UTC',
                   DEN_HOME_ASSISTANT={'lights': {'lamp': 'light.private'}}, DEN_HOME_BLUETOOTH=None,
                   DEN_HUE_BRIDGE=None)
class OverviewTests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(self.settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.enterContext(patch('django.utils.timezone.now', return_value=NOW))

    def data(self, **params):
        response = self.client.get(STATUS, params, **ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        return response.json()

    def signal(self, listener, prefix, age=0, **fields):
        current = engine.state()
        current.signals[f'{prefix}@{listener.pk}'] = {
            'binding': engine.binding(), 'seen': NOW.timestamp() - age, **fields,
        }
        current.save()

    def test_admin_only_safe_methods_no_writes(self):
        for url in [PAGE, STATUS]:
            self.assertEqual(self.client.get(url, secure=True).status_code, 403)
            self.assertEqual(self.client.get(url, secure=True, **person_headers('sam')).status_code, 403)
            self.assertEqual(self.client.post(url, **ADMIN).status_code, 405)
            self.assertEqual(self.client.head(url, **ADMIN).status_code, 200)
        self.assertEqual(self.data()['estimate']['label'], 'Unclear')
        page = self.client.get(PAGE, **ADMIN)
        self.assertContains(page, 'Household timeline')
        self.assertContains(page, '/control/admin/checks/')
        self.assertContains(page, '/control/admin/outputs/')
        self.assertEqual(page['Cache-Control'], 'no-store')
        for model in [HomeEvent, HomeState, HomeListener, HomeLight]:
            self.assertFalse(model.objects.exists())

    def test_no_private_fields_or_unapproved_samples_and_escape_html(self):
        hidden = 'private-marker'
        HomeListener.objects.create(node=hidden, name='<test>', scopes=['battery'], seen=NOW,
                                    sample={'battery': 0, 'activity': 'active', 'extra': hidden})
        HomeEvent.objects.create(at=NOW, actor='A', detail='<test>', status='pending',
                                 command={'body': hidden}, binding=hidden)
        data = self.data()
        self.assertEqual(data['estimate']['label'], 'Unclear')
        self.assertEqual(data['groups']['computers'][0]['facts'], ['Battery 0%', 'Timeline off'])
        self.assertNotIn(hidden, json.dumps(data))
        page = self.client.get(PAGE, **ADMIN)
        self.assertNotContains(page, hidden)
        self.assertNotContains(page, '<test>')
        self.assertContains(page, '&lt;test&gt;', count=2)
        for marker in ['alex-node', 'light.private', 'alex@example.test', '100.64.0.1', engine.binding()]:
            self.assertNotIn(marker, json.dumps(data))
            self.assertNotContains(page, marker)

    def test_presence_age_distinct_from_checkin_and_shared_home(self):
        one = HomeListener.objects.create(name='One', node='one', scopes=['presence'], seen=NOW, history=True)
        two = HomeListener.objects.create(name='Two', node='two', scopes=['presence'])
        self.signal(one, 'mobile', on=False)
        self.assertEqual(self.data()['estimate']['label'], 'Unclear')
        self.signal(two, 'mobile', on=False, age=43199)
        data = self.data()
        self.assertEqual(data['estimate']['label'], 'Likely away')
        self.assertEqual(data['expires_ms'], 1000)
        self.assertEqual(data['groups']['phones'][0]['facts'], ['Timeline on'])
        self.assertIn('17:15:23 UTC', data['groups']['phones'][0]['note'])
        self.signal(two, 'mobile', on=True)
        self.assertEqual(self.data()['estimate']['label'], 'Likely home')
        for seconds in (43200, 86400):
            self.signal(two, 'mobile', on=True, age=seconds)
            data = self.data()
            self.assertEqual(data['estimate']['label'], 'Unclear')
            self.assertEqual(data['groups']['phones'][1]['value'], 'Home')
        for change in [dict(age=86401), dict(age=-1), dict(binding='changed')]:
            self.signal(two, 'mobile', on=False, **change)
            data = self.data()
            self.assertEqual(data['estimate']['label'], 'Unclear')
            self.assertEqual(data['groups']['phones'][1]['value'], 'Unknown')

    def test_desk_sound_and_phone_conflict_fail_closed(self):
        pc = HomeListener.objects.create(node='desk', name='Desk', scopes=[
            'desk_occupancy', 'ambient_light', 'room_activity', 'door_candidate'])
        self.signal(pc, 'room', on=True)
        self.signal(pc, 'ambient_light', value='bright')
        self.signal(pc, 'sound', on=True)
        self.signal(pc, 'desk_occupancy', value='clear')
        self.assertEqual(self.data()['estimate']['label'], 'Unclear')
        phone = HomeListener.objects.create(node='phone', name='Phone', scopes=['presence'])
        self.signal(phone, 'mobile', on=False)
        self.assertEqual(self.data()['estimate']['label'], 'Unclear')
        self.signal(pc, 'room', on=False)
        self.assertEqual(self.data()['estimate']['label'], 'Likely away')
        self.signal(pc, 'desk_occupancy', value='occupied', age=29.5)
        self.assertEqual(self.data()['estimate']['label'], 'Unclear')
        self.signal(phone, 'mobile', on=True)
        data = self.data()
        self.assertEqual(data['estimate']['confidence'], 'High confidence')
        self.assertEqual(data['expires_ms'], 500)
        self.assertEqual([r['value'] for r in data['groups']['sensors']],
                         ['Quiet', 'Possible opening', 'Bright', 'Likely occupied'])
        self.signal(pc, 'desk_occupancy', value='occupied', age=30)
        self.signal(pc, 'ambient_light', value='dark', binding='replaced')
        self.signal(pc, 'room', on=True, age=-1)
        self.signal(pc, 'sound', on=True, age=30)
        data = self.data()
        self.assertEqual(data['estimate']['confidence'], 'Moderate confidence')
        self.assertTrue(all(r['value'].startswith('No recent') for r in data['groups']['sensors']))

    def test_pc_and_output_heartbeats_are_independent(self):
        fields = dict(activity='active', display='on', audio='playing', gaming='yes', fullscreen='yes',
                      den_tv='running', battery=55, power='ac', disk_free=17)
        pc = HomeListener.objects.create(node='pc', name='PC', scopes=[*fields, 'speaker', 'tv_output'],
                                         seen=NOW - timedelta(seconds=179), sample=fields)
        self.signal(pc, 'output', enabled=['speaker'], age=30)
        data = self.data()
        self.assertEqual(data['estimate']['label'], 'Possibly home')
        self.assertEqual(data['expires_ms'], 1000)
        self.assertEqual(data['groups']['computers'][0]['facts'], [
            'Recent input', 'Screen on', 'Audio playing', 'Full screen', 'Game detected', 'Den TV running',
            'Plugged in', 'Battery 55%', 'Free disk 17%', 'Timeline off'])
        self.assertEqual([r['value'] for r in data['groups']['outputs']], ['Unavailable', 'Unavailable'])
        self.signal(pc, 'output', enabled=['speaker'])
        pc.sample['display'] = 'locked'
        pc.save()
        self.assertEqual(self.data()['estimate']['label'], 'Unclear')
        for age in (180, -1):
            pc.seen = NOW - timedelta(seconds=age)
            pc.save()
            data = self.data()
            self.assertEqual(data['estimate']['label'], 'Unclear')
            self.assertEqual(data['groups']['computers'][0]['facts'], ['Timeline off'])
            self.assertEqual([r['value'] for r in data['groups']['outputs']], ['Available', 'Off on PC'])
        self.signal(pc, 'output', enabled=['speaker'], binding='replaced')
        self.assertEqual(self.data()['groups']['outputs'][0]['value'], 'Unavailable')

    def test_room_timeline_sharing_is_independent_of_pc_history(self):
        pc = HomeListener.objects.create(node='desk', name='Desk', scopes=['room_activity', 'sensor_history'])
        self.signal(pc, 'room', on=True)
        groups = self.data()['groups']
        self.assertIn('Timeline on', groups['sensors'][0]['note'])
        self.assertIn('Timeline off', groups['computers'][0]['facts'])
        pc.scopes = ['room_activity']
        pc.history = True
        pc.save()
        groups = self.data()['groups']
        self.assertIn('Timeline off', groups['sensors'][0]['note'])
        self.assertIn('Timeline on', groups['computers'][0]['facts'])

    def test_controller_light_expiration_and_bluetooth_label(self):
        lamp = HomeLight.objects.create(key='lamp', name='Lamp', room='Room', is_on=True, brightness=52)
        for age, expected in [(89, 'On · 52%'), (90, 'Unknown'), (-1, 'Unknown')]:
            lamp.observed = NOW - timedelta(seconds=age)
            lamp.save()
            self.assertEqual(self.data()['groups']['lights'][0]['value'], expected)
        lamp.observed = NOW - timedelta(days=1)
        lamp.is_on = False
        lamp.save()
        with self.settings(DEN_HOME_ASSISTANT=None, DEN_HOME_BLUETOOTH={'lights': ['lamp']}):
            self.assertEqual(self.data()['groups']['lights'][0]['value'], 'Last sent · Off')

    def test_local_day_boundaries_fall_back_retention_and_category(self):
        HomeState.objects.create(retention=7)
        for hours, state in [(0, 'reported'), (1, 'reported'), (2, 'reported'), (24, 'observed'),
                             (25, 'reported'), (26, 'would run'), (27, 'simulated'), (28, 'sent'),
                             (-200, 'reported'), (100, 'reported')]:
            at = datetime(2026, 11, 1, 4, tzinfo=UTC) + timedelta(hours=hours)
            HomeEvent.objects.create(at=at, actor='Example', detail=str(hours), status=state)
        self.assertEqual(len(self.data()['timeline']['entries']), 8)
        with self.settings(DEN_DISPLAY_TIME_ZONE='America/New_York'):
            rows = self.data(date='2026-11-01')['timeline']['entries']
            self.assertEqual([r['facts'][0] for r in rows], ['24', '2', '1', '0'])
            self.assertIn('01:00:00 EST', rows[1]['note'])
            self.assertIn('01:00:00 EDT', rows[2]['note'])
            self.assertEqual(len(self.data(date='2026-11-01', category='phones')['timeline']['entries']), 3)
            self.assertEqual([r['value'] for r in self.data(category='practice')['timeline']['entries']],
                             ['Simulated', 'Watch only'])
            self.assertEqual([r['value'] for r in self.data(category='actions')['timeline']['entries']], ['Sent'])

    def test_bounded_pagination_stable_order_and_invalid_query(self):
        HomeEvent.objects.bulk_create([
            HomeEvent(at=NOW, actor='Source', detail=str(i), status='observed') for i in range(23)])
        latest = self.data(category='observations')['timeline']
        self.assertEqual(len(latest['entries']), 20)
        self.assertTrue(latest['more'])
        older = self.data(page=2, category='observations')['timeline']
        self.assertFalse(older['more'])
        self.assertEqual([row['facts'][0] for row in older['entries']], ['2', '1', '0'])
        for query in ['page=0', 'page=52', 'page=1&page=1', 'category=x', 'date=2026-02-31',
                      'date=1800-01-01', 'extra=1', 'date=&date=']:
            for url in [PAGE, STATUS]:
                self.assertEqual(self.client.get(url + '?' + query, **ADMIN).status_code, 400)
