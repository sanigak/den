"""DOC: home_control#verification"""
from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path
from runpy import run_path
import tempfile
from unittest.mock import Mock, call

from django.conf import settings
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import home_engine as engine, home_worker
from .home_assistant import HomeAssistantError
from .models import HomeEvent, HomeLight, HomeRule, HomeScene, HomeState
from .test_comments import identity_map, person_headers


RULE = dict(name='Arriving', trigger='arrival:phone', door='door', days=['0', '1', '2', '3', '4'],
            start='16:00', end='20:00', scene='welcome', mode='observe')
RADIO = dict(node='sam-node', lights=['entry', 'den'])
HUB = dict(origin='https://192.168.1.3', key='unused', fingerprint='a' * 64,
           lights={'entry': 'test-one', 'den': 'test-two'}, scenes={'read': 'test-scene'},
           sensors={'door': 'test-sensor'})


@override_settings(DEN_ENV='development', DEN_DEVICE_MAP_FILE='', DEN_DISPLAY_TIME_ZONE='UTC')
class PracticeTests(TestCase):
    def test_controls_and_preview_are_local(self):
        self.assertContains(self.client.get('/'), 'Home Control')
        response = self.client.get('/control/')
        self.assertContains(response, 'Practice')
        self.assertContains(response, 'class="hc-bulb"', count=8)
        self.assertContains(response, 'type="range"', count=9)
        self.assertFalse(HomeLight.objects.exists())
        self.assertFalse(HomeState.objects.exists())
        self.assertEqual(self.client.get('/control/action/').status_code, 405)
        for data in [dict(action='scene', key='missing'), dict(action='light', key='a1', level=101),
                     dict(action='light', key='no', level=20), dict(action='light', key='b2', level=-1)]:
            self.assertEqual(self.client.post('/control/action/', data).status_code, 400)
        self.assertFalse(HomeEvent.objects.exists())
        self.client.post('/control/action/', dict(action='scene', key='welcome'))
        self.assertEqual(HomeLight.objects.filter(is_on=True, brightness=60).count(), 8)
        self.assertEqual(HomeEvent.objects.get().status, 'simulated')
        self.client.post('/control/action/', dict(action='light', key='b1', level=50, cut='off'))
        self.assertFalse(HomeLight.objects.get(key='b1').is_on)
        self.client.post('/control/admin/configure/', dict(action='light', key='b1', room='Desk', name='<test>'))
        self.assertContains(self.client.get('/control/'), '&lt;test&gt;')

    def test_draft_cannot_save_or_run(self):
        url = '/control/admin/rules/new/'
        response = self.client.post(url, {'draft': 'Weekdays at 5 pm, run Evening', 'mode': 'run'})
        self.assertContains(response, 'Draft ready')
        self.assertEqual(response.context['form'].initial['mode'], 'observe')
        self.assertContains(self.client.post(url, {'draft': 'Run everything'}), 'Use a supported sentence')
        self.assertFalse(HomeRule.objects.exists())
        self.assertFalse(HomeEvent.objects.exists())

    def test_scene_validation_and_reference_safety(self):
        for data in [dict(name='Empty'), dict(name='  '), dict(name='All on', level_a1=20),
                     dict(name='Overflow', level_a1=110), dict(name='Confused', level_r2=50)]:
            self.assertEqual(self.client.post('/control/admin/scenes/new/', data).status_code, 400)
        self.assertFalse(HomeScene.objects.exists())
        self.client.post('/control/admin/scenes/new/', dict(name='Read', level_a1=53, level_b3=0))
        scene = HomeScene.objects.get()
        self.assertEqual(scene.levels, {'a1': 53, 'b3': 0})
        self.client.post('/control/admin/rules/new/', {**RULE, 'scene': f'custom:{scene.pk}'})
        self.assertEqual(self.client.post('/control/admin/configure/',
                         dict(action='delete_scene', key=scene.pk)).status_code, 400)
        self.assertTrue(HomeScene.objects.exists())

    def test_validation_simulation_and_watch_mode(self):
        for change in [{'end': '15:00'}, {'days': []}, {'door': ''}, {'scene': 'a'},
                       {'mode': 'execute'}, {'trigger': 'phone:unknown'}]:
            self.client.post('/control/admin/rules/new/', {**RULE, **change})
            self.assertFalse(HomeRule.objects.exists())
        self.client.post('/control/admin/rules/new/', RULE)
        rule = HomeRule.objects.get()
        url = f'/control/admin/rules/{rule.pk}/test/'
        dt = datetime(2099, 1, 5, 17)
        self.assertEqual(dt.weekday(), 0)
        for gap in [-120, 120, 0, 121, -150]:
            result = self.client.get(url, {'when':dt.strftime('%Y-%m-%dT%H:%M'), 'gap':gap})
            self.assertContains(result, 'Would record' if abs(gap) <= 120 else 'Waiting for a matching signal')
        self.assertEqual(HomeEvent.objects.count(), 1)
        self.assertFalse(HomeState.objects.exists())
        self.assertFalse(HomeLight.objects.exists())

    def test_watches_both_orders_and_never_replays(self):
        self.client.post('/control/admin/rules/new/', RULE)
        now = datetime(2099, 1, 5, 17, tzinfo=UTC)
        for index, (first, second) in enumerate([('phone', 'door'), ('door', 'phone')]):
            at = now + timedelta(days=index)
            engine.ingest({'phone': False, 'door': False}, at)
            engine.ingest({first: True}, at + timedelta(seconds=10))
            engine.ingest({second: True}, at + timedelta(seconds=35))
            engine.ingest({second: False}, at + timedelta(seconds=37))
            engine.ingest({second: True}, at + timedelta(seconds=40))
            self.assertEqual(HomeEvent.objects.filter(status='would run').count(), index + 1)
        self.assertFalse(HomeLight.objects.exists())

    def test_stale_or_unavailable_inputs_are_not_arrivals(self):
        self.client.post('/control/admin/rules/new/', {**RULE, 'trigger': 'phone:phone', 'mode': 'run'})
        at = datetime(2099, 1, 5, 17, tzinfo=UTC)
        for second, value in [(0, True), (1, False), (2, None), (5, True), (8, False), (70, True)]:
            engine.ingest({'phone': value}, at + timedelta(seconds=second))
        self.assertFalse(HomeLight.objects.exists())
        engine.ingest({'phone': False}, at + timedelta(seconds=71))
        engine.ingest({'phone': True}, at + timedelta(seconds=73))
        self.assertEqual(HomeLight.objects.count(), 8)

    def test_clock_once_daily_in_household_timezone(self):
        self.client.post('/control/admin/rules/new/', {**RULE, 'trigger': 'clock', 'mode': 'run'})
        at = datetime(2099, 1, 5, 21, tzinfo=UTC)
        with self.settings(DEN_DISPLAY_TIME_ZONE='America/New_York'):
            engine.ingest({}, at - timedelta(minutes=1), clock=True)
            self.assertFalse(HomeLight.objects.exists())
            for i in [0, 15, 30, 45]:
                engine.ingest({}, at + timedelta(seconds=i), clock=True)
            self.assertEqual(HomeEvent.objects.filter(status='simulated').count(), 1)
            engine.ingest({}, at + timedelta(days=1), clock=True)
            self.assertEqual(HomeEvent.objects.filter(status='simulated').count(), 2)

    def test_retention(self):
        for days in [8, 6]:
            engine.record('Demo', 'Saved', now=timezone.now() - timedelta(days=days))
        self.client.post('/control/admin/configure/', {'action': 'preferences', 'retention': '7'})
        self.assertEqual(HomeEvent.objects.count(), 2)
        self.assertEqual(engine.state().retention, 7)
        self.assertEqual(self.client.post('/control/admin/configure/',
                         {'action': 'preferences', 'retention': '100'}).status_code, 400)


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_HOME_BLUETOOTH=RADIO,
                   DEN_HUE_BRIDGE=None, DEN_HOME_ASSISTANT=None)
class DeliveryTests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))/'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.admin = dict(secure=True, **person_headers('alex'))
        self.member = dict(secure=True, **person_headers('sam'))

    def enqueue(self):
        self.assertEqual(self.client.post('/control/action/', dict(action='scene', key='welcome'),
                                          **self.admin).status_code, 302)
        return HomeEvent.objects.latest('pk')

    def test_member_access_and_lan_boundary(self):
        self.assertNotContains(self.client.get('/control/', **self.member), 'href="/control/admin/')
        for url in ['/control/admin/', '/control/admin/rules/new/', '/control/admin/library/']:
            self.assertEqual(self.client.get(url, **self.member).status_code, 403)
            self.assertEqual(self.client.get(url, **self.admin).status_code, 200)
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(self.client.get('/control/', **self.admin).status_code, 403)
            self.assertEqual(self.client.post('/control/action/', {'action':'pause'}, **self.admin).status_code, 403)
        client = Client(enforce_csrf_checks=True)
        for path in ['/control/action/', '/control/admin/configure/', '/control/hue/']:
            self.assertEqual(client.post(path, **self.admin).status_code, 403)

    def test_only_controller_can_claim_once_and_acknowledge(self):
        item = self.enqueue()
        url = '/control/hue/'
        self.assertEqual(self.client.get(url, **self.admin).status_code, 403)
        self.assertIn('csrfToken', self.client.get(url, **self.member).json())
        poll = self.client.post(url, {'action':'poll'}, **self.member).json()
        self.assertEqual(poll['id'], item.pk)
        self.assertEqual(poll['levels'], {'entry': 60, 'den': 60})
        self.assertTrue(1 <= poll['ttl'] <= 60)
        self.assertEqual(self.client.post(url, {'action':'poll'}, **self.member).status_code, 204)
        ack = dict(action='ack', id=item.pk, result='sent')
        self.assertEqual(self.client.post(url, ack, **self.admin).status_code, 403)
        self.assertEqual(self.client.post(url, ack, **self.member).status_code, 204)
        self.assertEqual(self.client.post(url, ack, **self.member).status_code, 404)
        self.assertEqual(HomeLight.objects.filter(is_on=True, brightness=60).count(), 2)
        self.assertEqual(HomeEvent.objects.get().command, {})

    def test_backpressure_expiry_and_changed_mapping(self):
        for i in range(8):
            self.assertEqual(self.enqueue().status, 'queued')
        self.assertEqual(self.enqueue().status, 'busy')
        self.assertIsNone(engine.claim(timezone.now() + timedelta(seconds=61)))
        self.assertEqual(HomeEvent.objects.filter(status='expired').count(), 8)
        item = self.enqueue()
        with self.settings(DEN_HOME_BLUETOOTH={**RADIO, 'lights':['other']}):
            self.assertIsNone(engine.claim(timezone.now()))
        item.refresh_from_db()
        self.assertEqual(item.status, 'cancelled')

    def test_pause_cancels_only_pending_automatic_actions(self):
        rule = HomeRule.objects.create(name='Morning', mode='run', trigger='clock', days=['1'],
                                     start=time(8), scene='welcome', binding=engine.binding())
        auto = engine.issue('Morning', 'on', {'levels': {'entry': 50}}, timezone.now(), rule)
        hand = self.enqueue()
        self.client.post('/control/action/', {'action':'pause'}, **self.member)
        auto.refresh_from_db()
        self.assertEqual(auto.status, 'cancelled')
        self.assertEqual(engine.claim(timezone.now()).pk, hand.pk)

    def test_removing_a_rule_cancels_queued_action(self):
        rule = HomeRule.objects.create(name='Morning', mode='run', trigger='clock', days=['1'],
                                     start=time(8), scene='welcome', binding=engine.binding())
        item = engine.issue('Morning', 'on', {'levels': {'entry': 50}}, timezone.now(), rule)
        self.client.post('/control/admin/configure/', {'action':'delete_rule', 'key':rule.pk}, **self.admin)
        item.refresh_from_db()
        self.assertEqual(item.status, 'cancelled')

    @override_settings(DEN_HUE_BRIDGE=HUB, DEN_HOME_BLUETOOTH=None)
    def test_bridge_preset_manual_control_and_readback(self):
        client = Mock(sensors=['door'], lights=['entry'])
        client.read_light.return_value = {'on': True, 'brightness': 56}
        client.read_sensor.return_value = True
        self.assertNotContains(self.client.get('/control/', **self.member), HUB['origin'])
        self.assertEqual(self.client.get('/control/hue/', **self.member).status_code, 403)
        self.client.post('/control/action/', dict(action='scene', key='preset:read'), **self.member)
        home_worker.dispatch(client)
        client.activate_scene.assert_called_once_with('read')
        self.enqueue()
        home_worker.dispatch(client)
        self.assertEqual(client.set_light.call_args_list, [call('entry', True, 60), call('den', True, 60)])
        self.assertEqual(HomeEvent.objects.filter(status='sent').count(), 2)
        home_worker.refresh_lights(client)
        self.assertEqual(HomeLight.objects.get().brightness, 56)
        self.assertEqual(home_worker.read_inputs(client), {'door': True})
        client.read_sensor.side_effect = HomeAssistantError()
        self.assertEqual(home_worker.read_inputs(client), {'door': None})

    @override_settings(DEN_HUE_BRIDGE=HUB, DEN_HOME_BLUETOOTH=None)
    def test_failures_are_partial_or_failed_without_retries(self):
        client = Mock()
        client.set_light.side_effect = [None, HomeAssistantError('private'), HomeAssistantError('private')]
        for result in ['partial', 'failed']:
            item = self.enqueue()
            home_worker.dispatch(client)
            item.refresh_from_db()
            self.assertEqual(item.status, result)
            self.assertNotIn('private', item.detail)
        home_worker.dispatch(client)
        self.assertEqual(client.set_light.call_count, 3)
        with self.settings(DEN_HUE_BRIDGE={**HUB, 'key':'replacement'}):
            self.assertEqual(item.binding, engine.binding())


class HomeBackupTests(TransactionTestCase):
    def test_new_home_tables_survive_private_copy(self):
        maintenance = run_path(str(settings.BASE_DIR.parent/'deploy/maintenance.py'))
        HomeState.objects.create(paused=True)
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp)/'backup.sqlite3'
            result = maintenance['copy_database'](connection.settings_dict['NAME'], saved)
            self.assertEqual(result['myapp_homestate']['count'], 1)
            self.assertEqual(result, maintenance['fingerprint'](saved))
