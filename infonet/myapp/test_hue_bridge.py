"""DOC: bridge#verification"""
from hashlib import sha256
import http.client
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from .hue_bridge import HomeAssistantError, HueBridge, RESPONSE_LIMIT, pair, probe
from .test_home_assistant import FakeSocket, response


ORIGIN = 'https://192.168.42.20'
CERTIFICATE = b'synthetic test certificate'
PIN = sha256(CERTIFICATE).hexdigest()
LIGHT = '11111111-1111-4111-8111-111111111111'
SCENE = '22222222-2222-4222-8222-222222222222'
SENSOR = '33333333-3333-4333-8333-333333333333'
DEVICE = '44444444-4444-4444-8444-444444444444'
KEY = 'example-local-key'


def config():
    return {'origin': ORIGIN, 'fingerprint': PIN, 'key': KEY,
            'lights': {'desk': LIGHT}, 'scenes': {'night': SCENE}, 'sensors': {'door': SENSOR}}


def data(*items):
    return response({'errors': [], 'data': list(items)})


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tls = FakeSocket()
        self.tls.getpeercert = lambda binary_form: CERTIFICATE if binary_form else {}
        self.enterContext(patch.object(http.client.HTTPSConnection, 'connect', lambda client: self.tls.connect(client)))
        self.client = HueBridge(config())

    def test_bad_config_before_connection(self):
        for origin in (None, 'https://127.0.0.1', 'https://169.254.0.1', 'https://8.8.8.8',
                       'https://172.32.0.1', 'https://192.168.255.256', 'http://192.168.42.20',
                       'https://name@192.168.42.20', 'https://bridge.local', ORIGIN + ':8443',
                       ORIGIN + '/', ORIGIN + '?foo', ORIGIN + '#foo'):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                probe(origin)
        for change in (
            {'fingerprint': PIN.upper()}, {'fingerprint': 'z' * 64}, {'fingerprint': None},
            {'key': ''}, {'key': 'x\r\nX-test: value'}, {'key': None}, {'extra': 1},
            {'lights': {'bad/name': LIGHT}}, {'lights': {'alias': LIGHT, 'lamp': LIGHT}},
            {'scenes': {'evening': SCENE + '/path'}}, {'sensors': {'door': True}},
        ):
            with self.assertRaises(ValueError):
                HueBridge({**config(), **change})
        self.assertFalse(self.tls.connections)

    def test_bound_immutable_maps_and_unconfigured_commands(self):
        for field, limit in [('lights', 32), ('scenes', 32), ('sensors', 16)]:
            mapping = {f'item{n}': f'{n:08d}' + LIGHT[8:] for n in range(limit)}
            original = HueBridge({**config(), field: mapping})
            mapping['more'] = DEVICE
            current = getattr(original, field)
            self.assertNotIn('more', current)
            with self.assertRaises(TypeError):
                current['more'] = DEVICE
            with self.assertRaises(ValueError):
                HueBridge({**config(), field: mapping})
        for action in (
            lambda: self.client.read_light(LIGHT), lambda: self.client.activate_scene('desk'),
            lambda: self.client.read_sensor('bad'), lambda: self.client.set_light('desk', 1),
            lambda: self.client.set_light('desk', False, 15), lambda: self.client.set_light('desk', True, True),
            lambda: self.client.set_light('desk', True, 0), lambda: self.client.set_light('desk', True, 101),
        ):
            with self.assertRaises(HomeAssistantError):
                action()
        self.assertFalse(self.tls.connections)

    def test_probe_sends_no_http_and_changed_pin_blocks_credentials(self):
        self.assertEqual(probe(ORIGIN), PIN)
        tls, = self.tls.connections
        self.assertEqual((tls.host, tls.port, tls.timeout, tls.auto_open), ('192.168.42.20', 443, 3, False))
        self.tls.getpeercert = lambda binary_form: b'replaced'
        for action in (lambda: pair(ORIGIN, PIN), lambda: self.client.read_light('desk'),
                       lambda: self.client.activate_scene('night'), self.client.list_resources):
            with self.assertRaises(HomeAssistantError):
                action()
        self.tls.getpeercert = lambda binary_form: None
        with self.assertRaises(HomeAssistantError):
            probe(ORIGIN)
        self.assertFalse(self.tls.sent)

    def test_link_button_pairing_only(self):
        for reply in ([], [{'error': {'type': 101, 'description': 'secret'}}],
                      [{'success': {'username': KEY}, 'error': {'type': 2}}],
                      [{'success': {'username': 'bad\nkey'}}]):
            self.tls.reply = response(reply)
            with self.assertRaises(HomeAssistantError) as error:
                pair(ORIGIN, PIN)
            self.assertNotIn('secret', str(error.exception))
            self.assertNotIn(KEY, str(error.exception))
        self.tls.sent.clear()
        self.tls.reply = response([{'success': {'username': KEY, 'clientkey': 'discard'}}])
        self.assertEqual(pair(ORIGIN, PIN), KEY)
        headers, body = self.tls.sent.split(b'\r\n\r\n', 1)
        self.assertTrue(headers.startswith(b'POST /api HTTP/1.1\r\n'))
        self.assertNotIn(b'hue-application-key', headers)
        self.assertEqual(json.loads(body), {'devicetype': 'den#home'})

    def test_control_and_recall_have_fixed_bodies(self):
        for action, kind, resource, expected in (
            (lambda: self.client.set_light('desk', False), 'light', LIGHT, {'on': {'on': False}}),
            (lambda: self.client.set_light('desk', True, 60), 'light', LIGHT,
             {'on': {'on': True}, 'dimming': {'brightness': 60}}),
            (lambda: self.client.activate_scene('night'), 'scene', SCENE, {'recall': {'action': 'active'}}),
        ):
            self.tls.sent.clear()
            self.tls.reply = data({'rid': resource, 'rtype': kind})
            self.assertIsNone(action())
            headers, body = self.tls.sent.split(b'\r\n\r\n', 1)
            self.assertTrue(headers.startswith(f'PUT /clip/v2/resource/{kind}/{resource} HTTP/1.1\r\n'.encode()))
            self.assertIn(f'hue-application-key: {KEY}\r\n'.encode(), headers + b'\r\n')
            self.assertEqual(json.loads(body), expected)

    def test_light_readings_are_scoped_and_rounded(self):
        for on, level, percent in [(True, 48.9, 49), (True, 0.3, 1), (False, 100, None), (True, None, None)]:
            self.tls.reply = data({'id': LIGHT, 'type': 'light', 'on': {'on': on}, 'dimming': {'brightness': level}})
            self.assertEqual(self.client.read_light('desk'), {'on': on, 'brightness': percent})
        self.assertTrue(self.tls.sent.startswith(f'GET /clip/v2/resource/light/{LIGHT} HTTP/1.1'.encode()))
        for change in ({'id': DEVICE}, {'type': 'device'}, {'on': {'on': 1}}, {'dimming': {'brightness': 110}}):
            self.tls.reply = data({'id': LIGHT, 'type': 'light', 'on': {'on': True}, **change})
            with self.assertRaises(HomeAssistantError):
                self.client.read_light('desk')

    def test_discovery_joins_rooms_and_links_by_device_without_enrollment(self):
        owner = {'rtype': 'device', 'rid': DEVICE}
        second = {'rtype': 'device', 'rid': '55555555-5555-4555-8555-555555555555'}
        missing = {'rtype': 'device', 'rid': '66666666-6666-4666-8666-666666666666'}
        replies = iter([
            data({'id': DEVICE, 'type': 'room', 'metadata': {'name': 'Den\n library'}, 'children': [owner, second]}),
            data({'id': SCENE, 'type': 'zigbee_connectivity', 'owner': second, 'status': 'connectivity_issue'},
                 {'id': SENSOR, 'type': 'zigbee_connectivity', 'owner': owner, 'status': 'connected'}),
            data({'id': LIGHT, 'type': 'light', 'owner': owner, 'metadata': {'name': 'Table\u202e lamp'}},
                 {'id': SENSOR, 'type': 'light', 'owner': second, 'metadata': {'name': 'x' * 90}},
                 {'id': SCENE, 'type': 'light', 'owner': missing}),
        ])
        self.tls.makefile = lambda mode: BytesIO(next(replies))
        self.assertEqual(self.client.discover_lights(), [
            {'id': LIGHT, 'name': 'Table lamp', 'room': 'Den library', 'connected': True},
            {'id': SENSOR, 'name': 'x' * 48, 'room': 'Den library', 'connected': False},
            {'id': SCENE, 'name': 'Light', 'room': 'Unassigned', 'connected': False},
        ])
        self.assertEqual(len(self.tls.connections), 3)
        for kind in ('room', 'zigbee_connectivity', 'light'):
            self.assertIn(f'GET /clip/v2/resource/{kind} HTTP/1.1'.encode(), self.tls.sent)
        self.assertEqual(dict(self.client.lights), {'desk': LIGHT})
        with self.assertRaises(HomeAssistantError):
            self.client.set_rgb(SENSOR, '#FF0000', 10)
        self.assertEqual(len(self.tls.connections), 3)

    def test_discovery_rejects_broken_or_ambiguous_assignments(self):
        ref = {'rtype': 'device', 'rid': DEVICE}
        room = {'id': SCENE, 'type': 'room'}
        link = {'id': SENSOR, 'type': 'zigbee_connectivity', 'owner': ref, 'status': 'connected'}
        light = {'id': LIGHT, 'type': 'light', 'owner': ref}
        for invalid in (
            [data(room)], [data({**room, 'children': [ref, ref]})],
            [data({**room, 'children': [{'rtype': 'light', 'rid': DEVICE}]})],
            [data(), data(link, link)], [data(), data(), data(light, light)],
            [data(), data(), data({**light, 'owner': {'rtype': 'device', 'rid': []}})],
        ):
            replies = iter(invalid)
            self.tls.makefile = lambda mode: BytesIO(next(replies))
            with self.assertRaises(HomeAssistantError):
                self.client.discover_lights()
        self.assertNotIn(b'PUT ', self.tls.sent)

    def test_capture_and_restore_keeps_an_off_light_off(self):
        self.tls.reply = data({'id': LIGHT, 'type': 'light', 'mode': 'normal',
                               'on': {'on': False}, 'dimming': {'brightness': 43.6},
                               'color_temperature': {'mirek': 366, 'mirek_valid': False},
                               'color': {'xy': {'x': .24, 'y': .55}}})
        captured = self.client.read_look('desk')
        self.assertEqual(captured, {'on': False, 'brightness': 44, 'kelvin': None, 'xy': [.24, .55]})
        self.assertTrue(self.tls.sent.startswith(f'GET /clip/v2/resource/light/{LIGHT} HTTP/1.1'.encode()))
        self.tls.sent.clear()
        self.tls.reply = data({'rid': LIGHT, 'rtype': 'light'})
        self.client.set_look('desk', **captured)
        headers, body = self.tls.sent.split(b'\r\n\r\n', 1)
        self.assertTrue(headers.startswith(f'PUT /clip/v2/resource/light/{LIGHT} HTTP/1.1'.encode()))
        self.assertEqual(json.loads(body), {'on': {'on': False}, 'dimming': {'brightness': 44},
                                           'dynamics': {'duration': 0}, 'color': {'xy': {'x': .24, 'y': .55}}})
        self.assertEqual(len(self.tls.connections), 2)

    def test_white_capture_uses_valid_temperature_and_falls_back_to_xy(self):
        lamp = {'id': LIGHT, 'type': 'light', 'on': {'on': True}, 'dimming': {'brightness': 0.2}}
        self.tls.reply = data(lamp)
        self.assertEqual(self.client.read_look('desk'), {'on': True, 'brightness': 1, 'kelvin': None, 'xy': None})
        for mirek, kelvin in [(153, 6500), (250, 4000), (366, 2732), (500, 2000), (None, None), (900, None)]:
            self.tls.reply = data({**lamp, 'color_temperature': {'mirek_valid': True, 'mirek': mirek},
                                   'color': {'xy': {'x': .4, 'y': .3}}})
            snapshot = self.client.read_look('desk')
            self.assertEqual(snapshot, {'on': True, 'brightness': 1, 'kelvin': kelvin,
                                        'xy': None if kelvin else [.4, .3]})
            if kelvin:
                self.tls.sent.clear()
                self.tls.reply = data({'rid': LIGHT, 'rtype': 'light'})
                self.client.set_look('desk', **snapshot, duration=30000)
                body = json.loads(self.tls.sent.split(b'\r\n\r\n', 1)[1])
                self.assertEqual(body, {'on': {'on': True}, 'dimming': {'brightness': 1},
                                        'color_temperature': {'mirek': max(154, mirek)},
                                        'dynamics': {'duration': 30000}})

    def test_capture_rejects_unreadable_or_streaming_state(self):
        lamp = {'id': LIGHT, 'type': 'light', 'on': {'on': True}, 'dimming': {'brightness': 25}}
        for change in ({'mode': 'streaming'}, {'on': {'on': 1}}, {'dimming': None},
                       {'dimming': {'brightness': float('nan')}}, {'color_temperature': {'mirek_valid': False}},
                       {'color': {'xy': []}}, {'color': {'xy': {'x': 0.2, 'y': True}}}):
            self.tls.reply = data({**lamp, **change})
            with self.assertRaises(HomeAssistantError):
                self.client.read_look('desk')
        self.assertNotIn(b'PUT ', self.tls.sent)

    def test_rgb_white_and_primaries_and_clipping_without_extra_read(self):
        self.tls.reply = data({'rid': LIGHT, 'rtype': 'light'})
        for color, x, y in (('#FF0000', .6915, .3083), ('#00ff00', .17, .7), ('#0000Ff', .1532, .0475),
                            ('#ffffff', .322727, .329023), ('#00ffff', .160789, .342262),
                            ('#88cc99', .267041, .423159)):
            self.tls.sent.clear()
            self.tls.connections.clear()
            self.client.set_rgb('desk', color, 100, duration=1750)
            self.assertEqual(len(self.tls.connections), 1)
            headers, body = self.tls.sent.split(b'\r\n\r\n', 1)
            self.assertTrue(headers.startswith(f'PUT /clip/v2/resource/light/{LIGHT} HTTP/1.1'.encode()))
            self.assertEqual(json.loads(body), {'on': {'on': True}, 'dimming': {'brightness': 100},
                                               'color': {'xy': {'x': x, 'y': y}}, 'dynamics': {'duration': 1750}})

    def test_bad_colors_and_transitions_never_contact_bridge(self):
        with self.assertRaises(HomeAssistantError):
            self.client.read_look(LIGHT)
        with self.assertRaises(HomeAssistantError):
            self.client.set_look(LIGHT, on=True, brightness=50)
        for color in (None, False, '#000000', 'ff0000', '#fff', '#gggggg', '#ff000000', '#ff0000\n'):
            with self.subTest(color=color), self.assertRaises(HomeAssistantError):
                self.client.set_rgb('desk', color, 25)
        for name, values in (
            ('xy', [[], [.2], [.2, .3, .4], [True, .1], [0, 0], [.8, .3], [float('nan'), .5], [.2, '1']]),
            ('on', [1, 0, None]), ('brightness', [0, 101, False, .5]),
            ('duration', [True, -1, 30001, .5]), ('kelvin', [True, 1999, 6501, 4200.5]),
        ):
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(HomeAssistantError):
                    self.client.set_look('desk', **{'on': True, 'brightness': 50, name: value})
        with self.assertRaises(HomeAssistantError):
            self.client.set_look('desk', on=True, brightness=50, xy=[.3, .5], kelvin=3000)
        self.assertFalse(self.tls.connections)

    def test_only_enabled_contact_reports_are_signals(self):
        contact = {'id': SENSOR, 'type': 'contact', 'enabled': True}
        for state, opened in [('contact', False), ('no_contact', True)]:
            self.tls.reply = data({**contact, 'contact_report': {'state': state}})
            self.assertIs(self.client.read_sensor('door'), opened)
        self.assertTrue(self.tls.sent.startswith(f'GET /clip/v2/resource/contact/{SENSOR} HTTP/1.1'.encode()))
        for change in ({}, {'contact_report': {'state': 'unknown'}},
                       {'enabled': False, 'contact_report': {'state': 'no_contact'}}):
            self.tls.reply = data({**contact, **change})
            with self.assertRaises(HomeAssistantError):
                self.client.read_sensor('door')

    def test_enrollment_lists_only_names_and_resource_ids(self):
        bridge = HueBridge({'origin': ORIGIN, 'fingerprint': PIN, 'key': KEY})
        replies = iter([
            data({'id': LIGHT, 'type': 'light', 'metadata': {'name': 'Desk\nlight\u202e'}, 'other': 'private'}),
            data({'id': SCENE, 'type': 'scene', 'metadata': {'name': 'Z' * 100}}),
            data({'id': SENSOR, 'type': 'contact', 'owner': {'rid': DEVICE, 'rtype': 'device'}}),
            data({'id': DEVICE, 'type': 'device', 'metadata': {'name': 'Entry'}}),
        ])
        self.tls.makefile = lambda mode: BytesIO(next(replies))
        self.assertEqual(bridge.list_resources(), {
            'lights': {LIGHT: 'Desk light'}, 'scenes': {SCENE: 'Z' * 80}, 'sensors': {SENSOR: 'Entry'},
        })
        for kind in ('light', 'scene', 'contact', 'device'):
            self.assertIn(f'GET /clip/v2/resource/{kind} HTTP/1.1'.encode(), self.tls.sent)

    def test_errors_do_not_retry_or_disclose_key(self):
        for reply in (
            response([], status=302, headers='Location: https://example.invalid\r\n'),
            response({}, status=403), response({}, status=500), response({'errors': [{'message': KEY}], 'data': []}),
            response(b'{}' + b' ' * RESPONSE_LIMIT), response(b'{'), data({'rid': DEVICE, 'rtype': 'light'}),
            data(), response({'errors': [], 'data': {}}), response('secret', content_type='text/html'),
        ):
            self.tls.reply = reply
            self.tls.connections.clear()
            with self.assertRaises(HomeAssistantError) as error:
                self.client.set_light('desk', True)
            self.assertEqual(len(self.tls.connections), 1)
            self.assertNotIn(KEY, str(error.exception))
        with patch.object(http.client.HTTPSConnection, 'connect', side_effect=TimeoutError(KEY)):
            with self.assertRaises(HomeAssistantError) as error:
                self.client.read_light('desk')
            self.assertNotIn(KEY, str(error.exception))
