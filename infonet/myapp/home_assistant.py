"""DOC: home_assistant#adapter"""
from contextlib import closing
import http.client
from ipaddress import IPv4Address, IPv4Network
import json
import re
from types import MappingProxyType


TIMEOUT = 3
RESPONSE_LIMIT = 128 * 1024
_NETWORKS = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
_ORIGIN = re.compile(r'(https?)://([0-9.]{7,15}):([1-9][0-9]{0,4})')
_KEY = re.compile(r'[a-z][a-z0-9_-]{0,31}')
_ENTITY = re.compile(r'([a-z_]+)\.[a-z0-9_]+')


class HomeAssistantError(Exception):
    """A failed request or an unavailable device, safe to report without upstream details."""


def _endpoint(origin):
    match = _ORIGIN.fullmatch(origin) if isinstance(origin, str) else None
    if not match:
        raise ValueError('Expected a local IPv4 origin with an explicit port.')
    scheme, host, port = match.groups()
    try:
        address = IPv4Address(host)
    except ValueError:
        raise ValueError('Invalid Home Assistant address.') from None
    if host != '127.0.0.1' and not any(address in network for network in _NETWORKS):
        raise ValueError('Home Assistant requires a private address.')
    if int(port) > 65535:
        raise ValueError('Invalid Home Assistant port.')
    return scheme, host, int(port)


def _entities(mapping, limit, domains):
    if not isinstance(mapping, dict) or len(mapping) > limit:
        raise ValueError('Invalid Home Assistant device map.')
    for key, entity in mapping.items():
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise ValueError('Invalid Home Assistant device key.')
        if not isinstance(entity, str) or len(entity) > 255:
            raise ValueError('Invalid Home Assistant entity.')
        match = _ENTITY.fullmatch(entity)
        if not match or match[1] not in domains or (match[1] == 'sun' and entity != 'sun.sun'):
            raise ValueError('Unsupported Home Assistant entity.')
    return MappingProxyType(mapping.copy())


def _lookup(mapping, key):
    if not isinstance(key, str) or key not in mapping:
        raise HomeAssistantError('Device is not configured.')
    return mapping[key]


def _on(state):
    if state not in ('on', 'off'):
        raise HomeAssistantError('Device state unavailable.')
    return state == 'on'


class HomeAssistant:
    def __init__(self, config):
        if not isinstance(config, dict) or config.keys() - {'origin', 'token', 'lights', 'scenes', 'sensors'}:
            raise ValueError('Invalid Home Assistant configuration.')
        self._scheme, self._host, self._port = _endpoint(config.get('origin'))
        token = config.get('token')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_.~-]{1,4096}', token):
            raise ValueError('Invalid Home Assistant token.')
        self._token = token
        self.lights = _entities(config.get('lights', {}), 32, {'light'})
        self.scenes = _entities(config.get('scenes', {}), 32, {'scene'})
        self.sensors = _entities(config.get('sensors', {}), 16, {'binary_sensor', 'person', 'device_tracker', 'sun'})

    # DOC: home_assistant#transport
    def _request(self, path, data=None):
        connection = http.client.HTTPSConnection if self._scheme == 'https' else http.client.HTTPConnection
        headers = {'Authorization': 'Bearer ' + self._token, 'Accept': 'application/json',
                   'Content-Type': 'application/json', 'Accept-Encoding': 'identity'}
        body = None if data is None else json.dumps(data).encode('utf-8')
        try:
            with closing(connection(self._host, self._port, timeout=TIMEOUT)) as client:
                client.request('GET' if data is None else 'POST', path, body, headers)
                with client.getresponse() as response:
                    if response.status in (401, 403):
                        raise HomeAssistantError('Home Assistant denied access.')
                    if response.status != 200 or response.headers.get_content_type() != 'application/json':
                        raise HomeAssistantError('Home Assistant request failed.')
                    length = response.length
                    if length is not None and length > RESPONSE_LIMIT:
                        raise HomeAssistantError('Home Assistant response too large.')
                    raw = response.read(RESPONSE_LIMIT + 1)
                    if len(raw) > RESPONSE_LIMIT or (length is not None and len(raw) != length):
                        raise HomeAssistantError('Invalid Home Assistant response length.')
                    return json.loads(raw.decode('utf-8'))
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise HomeAssistantError('Home Assistant connection or response failed.') from None

    def _action(self, path, data):
        result = self._request('/api/services/' + path, data)
        if not isinstance(result, list):
            raise HomeAssistantError('Home Assistant did not confirm the command.')

    def _state(self, entity):
        result = self._request('/api/states/' + entity)
        if not isinstance(result, dict) or result.get('entity_id') != entity:
            raise HomeAssistantError('Unexpected Home Assistant entity.')
        state = result.get('state')
        if not isinstance(state, str) or not state.strip() or state in ('unknown', 'unavailable'):
            raise HomeAssistantError('Device state unavailable.')
        return result

    def set_light(self, key, on, brightness=None):
        data = {'entity_id': _lookup(self.lights, key)}
        if not isinstance(on, bool):
            raise HomeAssistantError('Expected an on or off command.')
        if brightness is not None:
            if not on or type(brightness) is not int or not 1 <= brightness <= 100:
                raise HomeAssistantError('Expected an on command with brightness from 1 to 100.')
            data['brightness_pct'] = brightness
        self._action('light/turn_on' if on else 'light/turn_off', data)

    def activate_scene(self, key):
        self._action('scene/turn_on', {'entity_id': _lookup(self.scenes, key)})

    def read_sensor(self, key):
        entity = _lookup(self.sensors, key)
        state = self._state(entity)['state']
        if entity.startswith('binary_sensor.'):
            return _on(state)
        if entity == 'sun.sun':
            if state not in ('below_horizon', 'above_horizon'):
                raise HomeAssistantError('Sun position unavailable.')
            return state == 'below_horizon'
        return state == 'home'

    def read_light(self, key):
        result = self._state(_lookup(self.lights, key))
        on = _on(result['state'])
        attributes = result.get('attributes', {})
        if not isinstance(attributes, dict):
            raise HomeAssistantError('Invalid light attributes.')
        level = attributes.get('brightness')
        if level is not None and (type(level) is not int or not 0 <= level <= 255):
            raise HomeAssistantError('Invalid light brightness.')
        percent = max(1, round(level * 100 / 255)) if on and level else None
        return {'on': on, 'brightness': percent}
