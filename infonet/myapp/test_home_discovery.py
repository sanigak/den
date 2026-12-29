"""DOC: home_discovery#verification"""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.db import connection
from django.test import Client, TransactionTestCase, override_settings

from . import home_discovery, home_engine as engine
from .home_assistant import HomeAssistantError
from .models import HomeEvent, HomeHueLight, HomeLight, HomeScene, SecurityState
from .test_comments import identity_map, person_headers


URL = '/control/admin/lights/'
FIXED = 'abc12345-1111-2222-3333-000000000001'
SECOND = 'abc12345-1111-2222-3333-000000000002'
SPARE = 'abc12345-1111-2222-3333-000000000003'
HUB = dict(origin='https://192.168.1.200', key='dummy-credential', fingerprint='a' * 64, lights={'desk': FIXED})
CATALOG = [
    dict(id=FIXED, name='Desk lamp', room='Office', connected=True),
    dict(id=SECOND, name='<Reading>', room='Study', connected=True),
    dict(id=SPARE, name='Spare', room='Unassigned', connected=False),
]


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_HUE_BRIDGE=HUB,
                   DEN_HOME_ASSISTANT=None, DEN_HOME_BLUETOOTH=None)
class DiscoveryTests(TransactionTestCase):
    def setUp(self):
        SecurityState.objects.get_or_create(pk=1)
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))/'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.admin = dict(secure=True, **person_headers('alex'))
        self.member = dict(secure=True, **person_headers('sam'))
        self.scan = self.enterContext(patch('myapp.home_discovery.HueBridge.discover_lights', return_value=CATALOG))
        self.key = home_discovery._choice(SECOND)

    def change(self, action='add', **fields):
        return self.client.post(URL, dict({'action': action, 'key': self.key}, **fields), **self.admin)

    def test_admin_and_csrf_required_before_any_bridge_access(self):
        for headers in [{}, self.member]:
            self.assertEqual(self.client.get(URL, **headers).status_code, 403)
            self.assertEqual(self.client.post(URL, {'action': 'add', 'key': self.key}, **headers).status_code, 403)
        self.assertEqual(Client(enforce_csrf_checks=True).post(URL, **self.admin).status_code, 403)
        self.assertEqual(self.client.delete(URL, **self.admin).status_code, 405)
        with self.settings(DEN_HUE_BRIDGE=None):
            self.assertEqual(self.client.get(URL, **self.admin).status_code, 404)
            self.assertEqual(self.change().status_code, 404)
        self.scan.assert_not_called()

    def test_discovery_and_enrollment_are_read_only_on_the_bridge(self):
        def inventory():
            self.assertFalse(connection.in_atomic_block)
            return CATALOG + [dict(id='abc12345-1111-2222-3333-000000000004', name=HUB['key'],
                                   room=SECOND, connected=False)]

        self.scan.side_effect = inventory
        initial = engine.binding()
        with patch('myapp.hue_bridge._request') as transport:
            page = self.client.get(URL, **self.admin)
            self.assertContains(page, 'Desk lamp')
            self.assertContains(page, 'Unreachable')
            self.assertContains(page, '&lt;Reading&gt;')
            self.assertContains(page, f'name="key" value="{self.key}"', count=1)
            self.assertContains(page, 'value="add"', count=1)
            for private in [FIXED, SECOND, SPARE, HUB['key'], HUB['origin'], HUB['fingerprint']]:
                self.assertNotContains(page, private)
            self.assertFalse(HomeEvent.objects.exists())
            self.assertFalse(HomeHueLight.objects.exists())
            self.assertRedirects(self.change(), URL, fetch_redirect_response=False)
            self.assertEqual(self.scan.call_count, 2)
            self.assertEqual(home_discovery.extra_lights(), {self.key: SECOND})
            self.assertEqual(engine.binding(), initial)
            self.assertCountEqual(engine.light_keys(), ['desk', self.key])
            self.assertEqual(engine.bridge_config()['lights'], {'desk': FIXED, self.key: SECOND})
            self.assertEqual(HUB['lights'], {'desk': FIXED})
            self.assertEqual(engine.scenes(routines=True)['welcome'][1]['levels'], {'desk': 60})
            self.assertEqual(engine.scenes()['off'][1]['levels'], {'desk': 0, self.key: 0})
            lamp = HomeLight.objects.get()
            self.assertEqual((lamp.name, lamp.room, lamp.observed), ('<Reading>', 'Study', None))
            self.assertEqual(HomeEvent.objects.get().status, 'saved')
            page = self.client.get(URL, **self.admin)
            self.assertContains(page, 'value="remove"', count=1)
            self.assertNotContains(page, 'value="add"')
            self.assertNotContains(page, SECOND)
            transport.assert_not_called()

    def test_recheck_stale_duplicate_and_unavailable_choices(self):
        self.assertContains(self.client.get(URL, **self.admin), self.key)
        for key in [SECOND, 'desk', [self.key, self.key], home_discovery._choice(FIXED),
                    home_discovery._choice(SPARE), 'hue_' + '1' * 28]:
            self.assertEqual(self.change(key=key).status_code, 400)
        self.scan.return_value = [{**row, 'connected': False} for row in CATALOG]
        self.assertEqual(self.change().status_code, 400)
        self.scan.return_value = []
        self.assertEqual(self.change().status_code, 400)
        self.assertFalse(HomeHueLight.objects.exists())
        self.assertFalse(HomeLight.objects.exists())
        self.scan.return_value = CATALOG
        self.assertEqual(self.change().status_code, 302)
        self.assertEqual(self.change().status_code, 400)
        self.assertEqual(HomeHueLight.objects.count(), 1)
        self.assertEqual(HomeEvent.objects.count(), 1)

    def test_static_mapping_binding_and_credential_rotation(self):
        self.assertEqual(self.change().status_code, 302)
        with self.settings(DEN_HUE_BRIDGE={**HUB, 'key': 'new-credential'}):
            self.assertEqual(home_discovery.extra_lights(), {self.key: SECOND})
        with self.settings(DEN_HUE_BRIDGE={**HUB, 'fingerprint': 'b' * 64}):
            self.assertEqual(home_discovery.extra_lights(), {})
            self.assertEqual(self.change().status_code, 400)
            self.assertEqual(self.change('remove').status_code, 400)
        with self.settings(DEN_HUE_BRIDGE={**HUB, 'lights': {self.key: FIXED}}):
            self.assertEqual(self.change('remove').status_code, 400)
        self.assertEqual(home_discovery.extra_lights(), {self.key: SECOND})

    def test_combined_limit(self):
        lights = {f'light{i}': f'abcdefab-1111-2222-3333-{i:012d}' for i in range(31)}
        with self.settings(DEN_HUE_BRIDGE={**HUB, 'lights': lights}):
            self.assertEqual(self.change(key=home_discovery._choice(SECOND)).status_code, 302)
            self.assertEqual(self.change(key=home_discovery._choice(FIXED)).status_code, 400)
            self.assertNotContains(self.client.get(URL, **self.admin), 'value="add"')
            self.assertEqual(len(home_discovery.extra_lights()), 1)

    def test_offline_page_and_removal_protect_commands_and_scenes(self):
        self.assertEqual(self.change().status_code, 302)
        self.scan.side_effect = HomeAssistantError('sensitive error')
        page = self.client.get(URL, **self.admin)
        self.assertContains(page, 'Showing saved lights only', status_code=503)
        self.assertNotContains(page, 'sensitive error', status_code=503)
        self.assertEqual(self.change().status_code, 503)
        self.scan.reset_mock()
        scene = HomeScene.objects.create(name='Reading', levels={self.key: 20}, binding=engine.binding())
        self.assertEqual(self.change('remove').status_code, 400)
        scene.delete()
        for status in ['queued', 'sending']:
            event = engine.record('Alex', 'Reading', status, {'levels': {self.key: 20}})
            self.assertEqual(self.change('remove').status_code, 400)
            event.delete()
        self.assertEqual(self.change('remove').status_code, 302)
        self.assertEqual(self.change('remove').status_code, 400)
        self.scan.assert_not_called()
        self.assertFalse(HomeHueLight.objects.exists())
        self.assertFalse(HomeLight.objects.exists())
        self.assertEqual(HomeEvent.objects.filter(status='saved').count(), 2)
