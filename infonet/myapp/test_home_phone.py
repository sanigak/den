"""DOC: home_control#verification"""
from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from . import home_engine as engine
from .models import HomeEvent, HomeLight, HomeListener, HomeRule
from .test_comments import identity_map, person_headers


PAGE = '/control/phone/'
REPORTS = ('test', 'home', 'away')


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=[], DEN_DISPLAY_TIME_ZONE='UTC',
                   DEN_HOME_ASSISTANT={'lights': {'entry': 'light.demo'}},
                   DEN_HUE_BRIDGE=None, DEN_HOME_BLUETOOTH=None)
class PhoneTests(TestCase):
    def setUp(self):
        registry = identity_map()
        registry['devices'][1]['login'] = registry['devices'][0]['login']
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'devices.json'
        path.write_text(json.dumps(registry))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.client = Client(enforce_csrf_checks=True)
        self.owner = dict(secure=True, **person_headers())
        self.other = {**self.owner, 'REMOTE_ADDR': person_headers('sam')['REMOTE_ADDR']}
        self.phone = HomeListener.objects.create(node='alex-node', name='Phone', scopes=['presence'])
        token = self.client.get('/control/listener/', **self.owner).json()['csrfToken']
        self.headers = {**self.owner, 'HTTP_ORIGIN': 'https://testserver', 'HTTP_X_CSRFTOKEN': token}
        self.now = datetime(2026, 2, 4, 17, 5, tzinfo=UTC)

    def route(self, report):
        return f'{PAGE}{self.phone.pk}/{report}/'

    def report(self, name, changed, seconds=0, body=b''):
        with patch('django.utils.timezone.now', return_value=self.now + timedelta(seconds=seconds)):
            result = self.client.post(self.route(name), body, content_type='application/json', **self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {'ok': True, 'report': name, 'changed': changed})
        self.assertIs(result.json()['changed'], changed)

    def watch(self):
        return HomeRule.objects.create(
            name='Arrival', trigger='phone', source=f'mobile@{self.phone.pk}', start=time(16), end=time(20),
            days=['2'], scene='welcome', mode='observe', binding=engine.binding(),
            modified=self.now - timedelta(minutes=1))

    def test_setup_only_shows_own_enrolled_phone_urls(self):
        page = self.client.get(PAGE, **self.owner)
        self.assertEqual(page['Cache-Control'], 'no-store')
        for name in REPORTS:
            self.assertContains(page, self.route(name))
        for scope in (None, ['activity']):
            if scope:
                HomeListener.objects.create(node='sam-node', name='Desk', scopes=scope)
            page = self.client.get(PAGE, **self.other)
            self.assertContains(page, 'sam-node')
            self.assertNotRegex(page.content.decode(), r'/control/phone/\d+/')
        self.assertFalse(HomeEvent.objects.exists())

    @override_settings(DEN_PUBLIC_ORIGIN='https://example.den-test.ts.net')
    def test_android_attachment_is_private_and_bound_to_current_phone(self):
        download = PAGE + 'android/'
        self.assertEqual(self.client.get(download, **self.other).status_code, 403)
        HomeListener.objects.create(node='sam-node', name='Desktop', scopes=['activity'])
        self.assertEqual(self.client.get(download, **self.other).status_code, 403)
        result = self.client.get(download, **self.owner)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result['Cache-Control'], 'no-store')
        self.assertEqual(result['Content-Disposition'], 'attachment; filename="den-arrivals.json"')
        shortcuts = result.json()['categories'][0]['shortcuts']
        for shortcut, report in zip(shortcuts, REPORTS, strict=True):
            self.assertIn(self.route(report), shortcut['codeOnPrepare'])
        self.assertNotIn(self.phone.node, result.content.decode())
        self.assertFalse(engine.state().signals)
        self.assertFalse(HomeEvent.objects.exists())

    def test_native_setup_headers_are_independent_and_device_bound(self):
        setup = self.client.get(PAGE, **self.owner)
        headers = setup.context['headers']
        self.assertNotEqual(headers['Cookie'], 'csrftoken=' + self.client.cookies['csrftoken'].value)
        HomeListener.objects.create(node='sam-node', name='Other phone', scopes=['presence'])
        native = Client(enforce_csrf_checks=True)
        credentials = {'HTTP_ORIGIN': headers['Origin'], 'HTTP_COOKIE': headers['Cookie'],
                       'HTTP_X_CSRFTOKEN': headers['X-CSRFToken']}
        route = self.route('test')
        denied = native.generic('POST', route, **credentials, **self.other)
        self.assertEqual(denied.status_code, 403)
        result = native.generic('POST', route, **credentials, **self.owner)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {'ok': True, 'report': 'test', 'changed': False})
        self.assertFalse(engine.state().signals)

    def test_unverified_and_lan_access_denied(self):
        for invalid in ({'secure': False}, {'HTTP_TAILSCALE_USER_LOGIN': 'other@example.test'},
                        {'HTTP_TAILSCALE_FUNNEL_REQUEST': '1'}, {'REMOTE_ADDR': '100.64.0.99'}):
            self.assertEqual(self.client.get(PAGE, **{**self.owner, **invalid}).status_code, 403)
            result = self.client.generic('POST', self.route('home'), **{**self.headers, **invalid})
            self.assertEqual(result.status_code, 403)
        with self.settings(DEN_ENV='lan'):
            self.assertEqual(self.client.get(PAGE, **self.owner).status_code, 403)
            self.assertEqual(self.client.generic('POST', self.route('home'), **self.headers).status_code, 403)
        self.assertFalse(engine.state().signals)

    def test_reports_require_post_csrf_and_same_origin(self):
        for name in REPORTS:
            route = self.route(name)
            self.assertEqual(self.client.get(route, **self.owner).status_code, 405)
            for invalid in ({'HTTP_X_CSRFTOKEN': ''}, {'HTTP_ORIGIN': 'https://other.invalid'}):
                result = self.client.generic('POST', route, **{**self.headers, **invalid})
                self.assertEqual(result.status_code, 403)
        self.assertFalse(engine.state().signals)

    def test_reports_bind_device_and_listener_even_with_shared_login(self):
        pc = HomeListener.objects.create(node='sam-node', name='Desk', scopes=['activity'])
        other = {**self.headers, **self.other}
        for name in REPORTS:
            self.assertEqual(self.client.generic('POST', self.route(name), **other).status_code, 403)
            self.assertEqual(self.client.generic('POST', f'{PAGE}{pc.pk}/{name}/', **other).status_code, 403)
        self.assertFalse(HomeListener.objects.filter(seen__isnull=False).exists())
        self.assertFalse(engine.state().signals)

    def test_rejects_payloads_and_query_parameters(self):
        route = self.route('home')
        for body in (b'{', b'[]', b'null', b'{"presence":"away"}', b'{"node":"sam-node"}', b'{}{}', b'\xff',
                     b' ' * 63 + b'{}'):
            with self.subTest(body=body):
                result = self.client.post(route, body, content_type='application/json', **self.headers)
                self.assertEqual(result.status_code, 400)
        form = self.client.post(route, 'presence=home', content_type='application/x-www-form-urlencoded',
                                **self.headers)
        self.assertEqual(form.status_code, 400)
        self.assertEqual(self.client.generic('POST', route+'?x=1', **self.headers).status_code, 400)
        self.assertEqual(self.client.generic('POST', self.route('other'), **self.headers).status_code, 404)
        self.phone.refresh_from_db()
        self.assertIsNone(self.phone.seen)
        self.assertFalse(engine.state().signals)
        self.assertFalse(HomeEvent.objects.exists())

    def test_connection_check_never_records_presence_or_activity(self):
        self.watch()
        self.report('test', False)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.sample, {})
        self.assertFalse(engine.state().signals)
        self.assertFalse(HomeEvent.objects.exists())

    def test_presence_expires_after_one_day_since_last_report(self):
        key = f'mobile@{self.phone.pk}'
        day = 86400
        self.report('home', True)
        self.report('home', False, seconds=day)
        self.assertEqual(engine.state().signals[key]['rise'], self.now.timestamp())
        self.report('home', True, seconds=2 * day + 1)
        self.assertEqual(engine.state().signals[key]['rise'], self.now.timestamp() + 2 * day + 1)

    def test_first_home_after_controller_change_is_a_new_arrival(self):
        self.report('home', True)
        with self.settings(DEN_HOME_ASSISTANT={'lights': {'desk': 'light.other'}}):
            self.report('home', True, seconds=10)
            signal = engine.state().signals[f'mobile@{self.phone.pk}']
            self.assertEqual(signal['binding'], engine.binding())
            self.assertEqual(signal['rise'], self.now.timestamp() + 10)
            self.report('home', False, seconds=20)

    def test_arrival_repeats_and_departure_in_watch_mode(self):
        rule = self.watch()
        self.report('home', True, body=b' \n{ \t }\r\n')
        self.report('home', False, seconds=30)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.sample, {'presence': 'home'})
        self.assertEqual(self.phone.seen, self.now + timedelta(seconds=30))
        self.assertEqual(engine.state().signals[rule.source]['rise'], self.now.timestamp())
        self.report('away', True, seconds=40)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.sample, {'presence': 'away'})
        self.assertFalse(engine.state().signals[rule.source]['on'])
        event = HomeEvent.objects.get()
        self.assertEqual((event.status, event.command), ('would run', {}))
        self.assertFalse(HomeLight.objects.exists())

    def test_disconnect_is_self_only_and_invalidates_previous_links(self):
        rule = self.watch()
        self.report('home', True)
        second = HomeListener.objects.create(node='sam-node', name='Second', scopes=['presence'])
        own = {'action': 'disconnect', 'key': self.phone.pk}
        self.assertEqual(self.client.post(PAGE, own, **self.owner).status_code, 403)
        self.assertEqual(self.client.post(PAGE, {**own, 'key': second.pk}, **self.headers).status_code, 403)
        self.assertEqual(HomeListener.objects.count(), 2)
        self.assertEqual(self.client.post(PAGE, own, **self.headers).status_code, 302)
        rule.refresh_from_db()
        self.assertEqual(rule.mode, 'off')
        self.assertNotIn(rule.source, engine.state().signals)
        self.assertEqual(HomeListener.objects.get(), second)
        for name in REPORTS:
            self.assertEqual(self.client.generic('POST', self.route(name), **self.headers).status_code, 403)
        HomeListener.objects.create(node='alex-node', name='Again', scopes=['presence'])
        self.assertEqual(self.client.generic('POST', self.route('home'), **self.headers).status_code, 403)
        self.assertFalse(engine.state().signals)
