"""DOC: bridge#adapter"""
from contextlib import closing
from hashlib import sha256
from hmac import compare_digest
import http.client
from ipaddress import IPv4Address, IPv4Network
import json
import re
import ssl
from types import MappingProxyType

from .home_assistant import HomeAssistantError


TIMEOUT = 3
RESPONSE_LIMIT = 128 * 1024
CATALOG_LIMIT = 4 * 1024 * 1024
_NETWORKS = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
_UUID = re.compile('[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
_KEY = re.compile('[A-Za-z0-9_-]{1,128}')
_SLUG = re.compile('[a-z][a-z0-9_-]{0,31}')
_FINGERPRINT = re.compile('[0-9a-f]{64}')
_GAMUT_C = ((0.6915, 0.3083), (0.17, 0.7), (0.1532, 0.0475))


def _host(origin):
    match = re.fullmatch(r'https://([0-9.]{7,15})', origin) if isinstance(origin, str) else None
    if match:
        try:
            ip = IPv4Address(match[1])
        except ValueError:
            pass
        else:
            if any(ip in network for network in _NETWORKS):
                return str(ip)
    raise ValueError('Expected a private Hue Bridge HTTPS origin.')


def _pin(fingerprint):
    if not isinstance(fingerprint, str) or not _FINGERPRINT.fullmatch(fingerprint):
        raise ValueError('Invalid Hue certificate fingerprint.')
    return fingerprint


def _resources(items, limit):
    if not isinstance(items, dict) or len(items) > limit:
        raise ValueError('Invalid Hue resource mapping.')
    for key, value in items.items():
        if (not isinstance(key, str) or not _SLUG.fullmatch(key)
                or not isinstance(value, str) or not _UUID.fullmatch(value)):
            raise ValueError('Invalid Hue resource identifier.')
    if len(set(items.values())) != len(items):
        raise ValueError('Duplicate Hue resource identifier.')
    return MappingProxyType(items.copy())


def _lookup(items, key):
    if not isinstance(key, str) or key not in items:
        raise HomeAssistantError('Hue resource is not configured.')
    return items[key]


def _field(item, group, name):
    nested = item.get(group)
    if isinstance(nested, dict):
        return nested.get(name)
    return None


def _label(resource, fallback):
    name = _field(resource, 'metadata', 'name')
    if isinstance(name, str):
        clean = ''.join(ch if ch.isprintable() else ' ' for ch in name)
        return ' '.join(clean.split())[:80] or fallback
    return fallback


def _device(reference):
    if (not isinstance(reference, dict) or reference.get('rtype') != 'device'
            or not isinstance(reference.get('rid'), str) or not _UUID.fullmatch(reference['rid'])):
        raise HomeAssistantError('Invalid Hue device reference.')
    return reference['rid']


# DOC: bridge#color
def _valid_xy(point):
    return (isinstance(point, (tuple, list)) and len(point) == 2
            and all(type(value) in (int, float) and 0 < value < 1 for value in point)
            and sum(point) <= 1)


def _linear(byte):
    channel = byte / 255
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def _clip_gamut_c(x, y):
    # Counterclockwise edges have the interior on the left.
    projections = []
    for index, (ax, ay) in enumerate(_GAMUT_C):
        bx, by = _GAMUT_C[(index + 1) % 3]
        dx, dy = bx - ax, by - ay
        if dx * (y - ay) < dy * (x - ax):
            fraction = ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)
            offset = min(1, max(0, fraction))
            px, py = ax + offset * dx, ay + offset * dy
            projections.append(((px - x) ** 2 + (py - y) ** 2, px, py))
    if projections:
        _, x, y = min(projections)
    return [round(x, 6), round(y, 6)]


def _rgb_xy(hex_color):
    if (not isinstance(hex_color, str) or not re.fullmatch('#[0-9a-fA-F]{6}', hex_color)
            or hex_color == '#000000'):
        raise HomeAssistantError('Expected a nonblack six-digit hex color.')
    r, g, b = map(_linear, bytes.fromhex(hex_color[1:]))
    x = 0.664511 * r + 0.154324 * g + 0.162028 * b
    y = 0.283881 * r + 0.668433 * g + 0.047685 * b
    z = 0.000088 * r + 0.072310 * g + 0.986039 * b
    total = x + y + z
    return _clip_gamut_c(x / total, y / total)


# DOC: bridge#certificate
def _connection(host):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # The enrolled certificate pin authenticates this private IP before any HTTP request.
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    client = http.client.HTTPSConnection(host, timeout=TIMEOUT, context=context)
    client.auto_open = False
    return client


def _connect(client):
    client.connect()
    cert = client.sock.getpeercert(binary_form=True)
    if not cert:
        raise HomeAssistantError('Hue Bridge certificate unavailable.')
    return sha256(cert).hexdigest()


def probe(origin):
    host = _host(origin)
    try:
        with closing(_connection(host)) as client:
            return _connect(client)
    except (OSError, http.client.HTTPException, ValueError):
        raise HomeAssistantError('Cannot inspect Hue Bridge certificate.') from None


def _request(host, fingerprint, method, path, body=None, key=None, limit=RESPONSE_LIMIT):
    try:
        with closing(_connection(host)) as client:
            if not compare_digest(_connect(client), fingerprint):
                raise HomeAssistantError('Hue Bridge certificate changed. Check the connection.')
            headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
            if key is not None:
                headers['hue-application-key'] = key
            payload = json.dumps(body).encode('utf-8') if body is not None else None
            client.request(method, path, payload, headers)
            with client.getresponse() as response:
                if response.status in (401, 403):
                    raise HomeAssistantError('Hue Bridge denied access.')
                if response.status != 200 or response.headers.get_content_type() != 'application/json':
                    raise HomeAssistantError('Hue Bridge request failed.')
                length = response.length
                if length is not None and length > limit:
                    raise HomeAssistantError('Hue Bridge response too large.')
                raw = response.read(limit + 1)
                if len(raw) > limit or (length is not None and len(raw) != length):
                    raise HomeAssistantError('Invalid Hue Bridge response length.')
                return json.loads(raw.decode('utf-8'))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise HomeAssistantError('Hue Bridge connection or response failed.') from None


def pair(origin, fingerprint):
    result = _request(_host(origin), _pin(fingerprint), 'POST', '/api', {'devicetype': 'den#home'})
    if isinstance(result, list) and len(result) == 1 and isinstance(result[0], dict):
        item = result[0]
        if _field(item, 'error', 'type') == 101:
            raise HomeAssistantError('Press the Hue Bridge link button before pairing.')
        key = _field(item, 'success', 'username')
        if set(item) == {'success'} and isinstance(key, str) and _KEY.fullmatch(key):
            return key
    raise HomeAssistantError('Hue Bridge pairing failed.')


class HueBridge:
    def __init__(self, config):
        if not isinstance(config, dict) or config.keys() - {'origin', 'fingerprint', 'key', 'lights', 'scenes', 'sensors'}:
            raise ValueError('Invalid Hue Bridge configuration.')
        self._host = _host(config.get('origin'))
        self._pin = _pin(config.get('fingerprint'))
        self._key = config.get('key')
        if not isinstance(self._key, str) or not _KEY.fullmatch(self._key):
            raise ValueError('Invalid Hue Bridge application key.')
        self.lights = _resources(config.get('lights', {}), 32)
        self.scenes = _resources(config.get('scenes', {}), 32)
        self.sensors = _resources(config.get('sensors', {}), 16)

    def _api(self, kind, identifier=None, body=None):
        path = '/clip/v2/resource/' + kind
        if identifier is not None:
            path += '/' + identifier
        result = _request(self._host, self._pin, 'GET' if body is None else 'PUT', path, body, self._key,
                          CATALOG_LIMIT if identifier is None else RESPONSE_LIMIT)
        if not isinstance(result, dict) or result.get('errors') != []:
            raise HomeAssistantError('Hue Bridge rejected the request.')
        rows = result.get('data')
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise HomeAssistantError('Invalid Hue Bridge response.')
        if body is not None:
            if not any(row.get('rid') == identifier and row.get('rtype') == kind for row in rows):
                raise HomeAssistantError('Hue Bridge did not confirm the action.')
            return None
        if any(row.get('type') != kind or not isinstance(row.get('id'), str)
               or not _UUID.fullmatch(row['id']) for row in rows):
            raise HomeAssistantError('Invalid Hue Bridge resource.')
        if identifier is None:
            return rows
        if len(rows) != 1 or rows[0]['id'] != identifier:
            raise HomeAssistantError('Unexpected Hue Bridge resource.')
        return rows[0]

    def list_resources(self):
        lights = {row['id']: _label(row, 'Light') for row in self._api('light')}
        scenes = {row['id']: _label(row, 'Scene') for row in self._api('scene')}
        contacts = self._api('contact')
        owners = {row['id']: _label(row, 'Contact') for row in self._api('device')} if contacts else {}
        sensors = {}
        for row in contacts:
            owner = _field(row, 'owner', 'rid')
            name = owners.get(owner, 'Contact') if isinstance(owner, str) else 'Contact'
            sensors[row['id']] = _label(row, name)
        return {'lights': lights, 'scenes': scenes, 'sensors': sensors}

    # DOC: bridge#discovery
    def discover_lights(self):
        rooms, links, lights = {}, {}, {}
        for room in self._api('room'):
            if not isinstance(room.get('children'), list):
                raise HomeAssistantError('Invalid Hue room.')
            name = _label(room, 'Unassigned')[:40].rstrip()
            for child in room['children']:
                device = _device(child)
                if device in rooms:
                    raise HomeAssistantError('Ambiguous Hue room assignment.')
                rooms[device] = name
        for row in self._api('zigbee_connectivity'):
            device = _device(row.get('owner'))
            if device in links:
                raise HomeAssistantError('Ambiguous Hue connectivity report.')
            links[device] = row.get('status') == 'connected'
        for row in self._api('light'):
            device = _device(row.get('owner'))
            if row['id'] in lights:
                raise HomeAssistantError('Duplicate Hue light.')
            lights[row['id']] = {
                'id': row['id'], 'name': _label(row, 'Light')[:48].rstrip(),
                'room': rooms.get(device, 'Unassigned'), 'connected': links.get(device, False),
            }
        return list(lights.values())

    # DOC: bridge#color
    def read_look(self, key):
        row = self._api('light', _lookup(self.lights, key))
        on = _field(row, 'on', 'on')
        level = _field(row, 'dimming', 'brightness')
        if (row.get('mode', 'normal') != 'normal' or not isinstance(on, bool)
                or type(level) not in (int, float) or not 0 <= level <= 100):
            raise HomeAssistantError('Cannot capture the Hue light state.')
        mirek = _field(row, 'color_temperature', 'mirek')
        kelvin = xy = None
        if (_field(row, 'color_temperature', 'mirek_valid') is True
                and type(mirek) is int and 153 <= mirek <= 500):
            kelvin = min(6500, round(1_000_000 / mirek))
        elif row.get('color') is not None or row.get('color_temperature') is not None:
            point = _field(row, 'color', 'xy')
            if not isinstance(point, dict) or not _valid_xy([point.get('x'), point.get('y')]):
                raise HomeAssistantError('Cannot capture the Hue light color.')
            xy = [point['x'], point['y']]
        return {'on': on, 'brightness': max(1, round(level)), 'xy': xy, 'kelvin': kelvin}

    def set_look(self, key, *, on, brightness, xy=None, kelvin=None, duration=0):
        identifier = _lookup(self.lights, key)
        if (not isinstance(on, bool) or type(brightness) is not int or not 1 <= brightness <= 100
                or type(duration) is not int or not 0 <= duration <= 30000):
            raise HomeAssistantError('Invalid Hue power, brightness or transition.')
        body = {'on': {'on': on}, 'dimming': {'brightness': brightness}, 'dynamics': {'duration': duration}}
        if xy is not None:
            if kelvin is not None or not _valid_xy(xy):
                raise HomeAssistantError('Expected a single valid Hue color.')
            body['color'] = {'xy': {'x': xy[0], 'y': xy[1]}}
        elif kelvin is not None:
            if type(kelvin) is not int or not 2000 <= kelvin <= 6500:
                raise HomeAssistantError('Expected a white temperature from 2000 to 6500 K.')
            body['color_temperature'] = {'mirek': round(1_000_000 / kelvin)}
        self._api('light', identifier, body)

    def set_rgb(self, key, hex_color, brightness, duration=0):
        self.set_look(key, on=True, brightness=brightness, xy=_rgb_xy(hex_color), duration=duration)

    def set_light(self, key, on, brightness=None):
        identifier = _lookup(self.lights, key)
        if not isinstance(on, bool):
            raise HomeAssistantError('Expected an on or off command.')
        body = {'on': {'on': on}}
        if brightness is not None:
            if not on or type(brightness) is not int or not 1 <= brightness <= 100:
                raise HomeAssistantError('Expected an on command with brightness from 1 to 100.')
            body['dimming'] = {'brightness': brightness}
        self._api('light', identifier, body)

    def activate_scene(self, key):
        self._api('scene', _lookup(self.scenes, key), {'recall': {'action': 'active'}})

    def read_light(self, key):
        row = self._api('light', _lookup(self.lights, key))
        on = _field(row, 'on', 'on')
        level = _field(row, 'dimming', 'brightness')
        if not isinstance(on, bool) or (level is not None and
                                      (type(level) not in (int, float) or not 0 <= level <= 100)):
            raise HomeAssistantError('Invalid Hue light state.')
        return {'on': on, 'brightness': max(1, round(level)) if on and level else None}

    def read_sensor(self, key):
        row = self._api('contact', _lookup(self.sensors, key))
        state = _field(row, 'contact_report', 'state')
        if row.get('enabled') is not True or state not in ('contact', 'no_contact'):
            raise HomeAssistantError('Hue contact status unavailable.')
        return state == 'no_contact'
