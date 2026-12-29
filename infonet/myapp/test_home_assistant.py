"""Isolated tests of the Home Assistant allowlist and REST protocol."""
from io import BytesIO
import http.client
import json
import ssl
import unittest
from unittest.mock import patch

from .home_assistant import HomeAssistant, HomeAssistantError, RESPONSE_LIMIT


def config():
    return {
        'origin': 'http://127.0.0.1:8123',
        'token': 'synthetic.test.value',
        'lights': {'desk': 'light.study_lamp'},
        'scenes': {'evening': 'scene.warm_evening'},
        'sensors': {'door': 'binary_sensor.front', 'phone': 'person.demo', 'wifi': 'device_tracker.test'},
    }


def response(data, *, status=200, content_type='application/json', headers=''):
    payload = data if isinstance(data, bytes) else json.dumps(data).encode()
    return (f'HTTP/1.1 {status} Test\r\nContent-Type: {content_type}\r\n{headers}\r\n'.encode()
            + payload)


class FakeSocket:
    def __init__(self):
        self.reply = b''
        self.sent = bytearray()
        self.connections = []

    def connect(self, client):
        self.connections.append(client)
        client.sock = self

    def sendall(self, data):
        self.sent.extend(data)

    def makefile(self, mode):
        return BytesIO(self.reply)

    def close(self):
        pass


class HomeAssistantTests(unittest.TestCase):
    def setUp(self):
        self.client = HomeAssistant(config())
        self.socket = FakeSocket()
        for connection in (http.client.HTTPConnection, http.client.HTTPSConnection):
            self.enterContext(patch.object(connection, 'connect', lambda client: self.socket.connect(client)))

    def test_origin_and_token_validation(self):
        for origin in (
            None, 'http://127.0.0.1', 'http://localhost:8123', 'http://192.168.1.1:80/',
            'http://127.0.0.1:123/path', 'http://10.0.0.1:100?target=1', 'http://10.0.0.1:80#name',
            'http://name:password@10.0.0.1:80', 'http://127.0.0.1:0', 'http://10.0.0.1:65536',
            'ftp://127.0.0.1:8123', 'http://169.254.1.1:8123', 'http://8.8.8.8:8123',
            'http://192.168.256.1:8123', 'http://172.32.0.1:8123', 'http://0.0.0.0:8123',
        ):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                HomeAssistant({**config(), 'origin': origin})
        for token in ('', None, 'a b', 'secret\r\nX-Header: bad', 'x' * 4097):
            with self.assertRaises(ValueError):
                HomeAssistant({**config(), 'token': token})
        for invalid in (None, [], {}, {**config(), 'override': 'url'}):
            with self.assertRaises(ValueError):
                HomeAssistant(invalid)
        self.assertFalse(self.socket.connections)

    def test_scoped_entity_maps_are_copied_and_bounded(self):
        for group, domain, limit in (
            ('lights', 'light', 32), ('scenes', 'scene', 32), ('sensors', 'binary_sensor', 16),
        ):
            data = {f'd{i}': f'{domain}.d_{i}' for i in range(limit)}
            client = HomeAssistant({**config(), group: data})
            allowed = getattr(client, group)
            self.assertEqual(dict(allowed.items()), data)
            data['extra'] = f'{domain}.extra'
            self.assertNotIn('extra', allowed)
            with self.assertRaises(TypeError):
                allowed['extra'] = data['extra']
            wrong = 'scene.example' if group == 'lights' else 'light.example'
            for invalid in (data, None, [], {'x': 'script.unrestricted'}, {'y': wrong}, {'A': f'{domain}.a'},
                            {'x': f'{domain}.bad/path'}, {'x': f'{domain}.a?b'}, {'x': None}):
                with self.assertRaises(ValueError):
                    HomeAssistant({**config(), group: invalid})

    def test_no_network_for_unknown_keys_or_invalid_actions(self):
        for cmd in (
            lambda: self.client.set_light('light.study_lamp', True),
            lambda: self.client.activate_scene('desk'),
            lambda: self.client.read_sensor('phone/else'),
            lambda: self.client.read_light(None),
            lambda: self.client.set_light('desk', False, 30),
            lambda: self.client.set_light('desk', 1),
        ):
            with self.assertRaises(HomeAssistantError):
                cmd()
        for level in (0, 1.5, True, 101, '25'):
            with self.assertRaises(HomeAssistantError):
                self.client.set_light('desk', True, level)
        self.assertFalse(self.socket.connections)

    def test_service_paths_headers_and_bodies(self):
        self.socket.reply = response([], content_type='application/json; charset=utf-8')
        for command, path, body in (
            (lambda: self.client.set_light('desk', True, 100), 'light/turn_on',
             {'entity_id': 'light.study_lamp', 'brightness_pct': 100}),
            (lambda: self.client.set_light('desk', True), 'light/turn_on', {'entity_id': 'light.study_lamp'}),
            (lambda: self.client.set_light('desk', False), 'light/turn_off', {'entity_id': 'light.study_lamp'}),
            (lambda: self.client.activate_scene('evening'), 'scene/turn_on', {'entity_id': 'scene.warm_evening'}),
        ):
            self.socket.sent.clear()
            self.assertIsNone(command())
            headers, payload = self.socket.sent.split(b'\r\n\r\n', 1)
            self.assertTrue(headers.startswith(f'POST /api/services/{path} HTTP/1.1\r\n'.encode()))
            self.assertIn(b'Authorization: Bearer synthetic.test.value', headers)
            self.assertIn(b'Content-Type: application/json', headers)
            self.assertEqual(json.loads(payload), body)

    def test_local_https_uses_certificate_verification_and_timeout(self):
        client = HomeAssistant({**config(), 'origin': 'https://192.168.3.4:443'})
        self.socket.reply = response({'entity_id': 'binary_sensor.front', 'state': 'on'})
        self.assertIs(client.read_sensor('door'), True)
        request, = self.socket.connections
        self.assertIsInstance(request, http.client.HTTPSConnection)
        self.assertEqual((request.host, request.port, request.timeout), ('192.168.3.4', 443, 3))
        self.assertTrue(request._context.check_hostname)
        self.assertEqual(request._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(self.socket.sent.startswith(b'GET /api/states/binary_sensor.front HTTP/1.1\r\n'))

    def test_sensor_values_expose_only_presence(self):
        for key, state, present in (
            ('door', 'off', False), ('phone', 'home', True), ('phone', 'not_home', False),
            ('phone', 'Office', False), ('wifi', 'home', True), ('wifi', 'not_home', False),
        ):
            self.socket.reply = response({'entity_id': self.client.sensors[key], 'state': state,
                                          'attributes': {'latitude': 12.345}})
            self.assertIs(self.client.read_sensor(key), present)
        for key, state in (('door', 'jammed'), ('wifi', None), ('phone', 'unavailable'), ('phone', 'unknown')):
            self.socket.reply = response({'entity_id': self.client.sensors[key], 'state': state})
            with self.assertRaises(HomeAssistantError):
                self.client.read_sensor(key)

    def test_only_sun_dot_sun_indicates_night(self):
        client = HomeAssistant({**config(), 'sensors': {'night': 'sun.sun'}})
        for state, expected in (('below_horizon', True), ('above_horizon', False)):
            self.socket.reply = response({'entity_id': 'sun.sun', 'state': state})
            self.assertIs(client.read_sensor('night'), expected)
        self.socket.reply = response({'entity_id': 'sun.sun', 'state': 'on'})
        with self.assertRaises(HomeAssistantError):
            client.read_sensor('night')
        for group, entity in (('sensors', 'sun.other'), ('lights', 'sun.sun'), ('scenes', 'sun.sun')):
            with self.assertRaises(ValueError):
                HomeAssistant({**config(), group: {'night': entity}})

    def test_read_light_returns_percent_and_ignores_stale_levels(self):
        for state, level, percent in (
            ('on', 255, 100), ('on', 128, 50), ('on', 1, 1), ('off', 80, None), ('on', None, None),
        ):
            self.socket.reply = response({'entity_id': 'light.study_lamp', 'state': state,
                                          'attributes': {'brightness': level, 'other': 'discard'}})
            self.assertEqual(self.client.read_light('desk'), {'on': state == 'on', 'brightness': percent})
        for attrs in ([], {'brightness': True}, {'brightness': -1}, {'brightness': 256}):
            self.socket.reply = response({'entity_id': 'light.study_lamp', 'state': 'on', 'attributes': attrs})
            with self.assertRaises(HomeAssistantError):
                self.client.read_light('desk')

    def test_errors_disclose_no_upstream_data_and_do_not_retry(self):
        for reply in (
            response([], status=302, headers='Location: https://example.org/secret\r\n'),
            response({'error': 'secret'}, status=401), response([], status=500),
            response([], headers='Content-Length: 22\r\n'), response([], content_type='text/html'),
            response(b'[]' + b' ' * RESPONSE_LIMIT), response(b'\xff'), response(b'invalid JSON'),
            response({'error': 'secret'}), b'not an HTTP response',
        ):
            self.socket.connections.clear()
            self.socket.reply = reply
            with self.assertRaises(HomeAssistantError) as caught:
                self.client.activate_scene('evening')
            self.assertNotIn('secret', str(caught.exception))
            self.assertNotIn('synthetic.test.value', str(caught.exception))
            self.assertEqual(len(self.socket.connections), 1)
        with patch.object(http.client.HTTPConnection, 'connect', side_effect=TimeoutError('secret')):
            with self.assertRaises(HomeAssistantError) as caught:
                self.client.read_sensor('door')
            self.assertNotIn('secret', str(caught.exception))
        self.socket.reply = response({'entity_id': 'binary_sensor.other', 'state': 'on'})
        with self.assertRaises(HomeAssistantError):
            self.client.read_sensor('door')
