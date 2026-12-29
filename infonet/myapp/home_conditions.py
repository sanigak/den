"""DOC: home_conditions#evaluation"""
from dataclasses import dataclass
import re

from django.conf import settings

from . import home_engine as engine
from .home_debug import trace
from .models import HomeListener
from .security import InputError


LIMIT = 8
CHIMES = {'welcome': 'Welcome', 'bell': 'Bell', 'soft': 'Soft'}
CHANNELS = {'left': 'Left only', 'right': 'Right only'}
OPTION_KEYS = ('conditions', 'speaker', 'chime', 'channel', 'tv', 'fade')
CONTEXT = {'ambient_light', 'desk_occupancy', 'room_activity'}
STATES = {
    'presence': ('Phone', {'home': 'Home', 'away': 'Away'}),
    'ambient_light': ('Relative light', {'dark_or_dim': 'Dark or dim', 'dark': 'Dark', 'dim': 'Dim', 'bright': 'Bright'}),
    'desk_occupancy': ('Desk', {'occupied': 'Likely occupied', 'clear': 'Looks clear'}),
    'room_activity': ('Room sound', {'active': 'Recent activity', 'quiet': 'Quiet'}),
    'gaming': ('Gaming', {'yes': 'Detected', 'no': 'Not detected'}),
    'fullscreen': ('Full screen', {'yes': 'Yes', 'no': 'No'}),
    'display': ('Display', {'on': 'On', 'off': 'Off', 'locked': 'Locked'}),
    'audio': ('Audio', {'playing': 'Playing', 'silent': 'Silent'}),
    'den_tv': ('Den TV', {'running': 'Running', 'stopped': 'Stopped'}),
    'activity': ('PC activity', {'active': 'Active', 'idle': 'Idle'}),
    'power': ('Power', {'ac': 'Plugged in', 'battery': 'On battery'}),
    'battery': ('Battery', {'low': '20% or less', 'ok': 'Over 20%'}),
    'disk_free': ('Free space', {'low': '10% or less', 'ok': 'Over 10%'}),
}
CONDITION = re.compile(r'([a-z_]+)@([1-9][0-9]{0,18})=([a-z_]+)')


def usable(device, scope):
    if not device or scope not in device.scopes:
        return False
    if scope == 'presence':
        return device.scopes == ['presence']
    return 'presence' not in device.scopes and (scope not in CONTEXT or 'context_rules' in device.scopes)


def editor_choices(devices):
    groups = []
    for device in devices:
        choices = []
        for scope, (title, states) in STATES.items():
            if usable(device, scope):
                choices.extend((f'{scope}@{device.pk}={value}', f'{device.name} · {title} · {label}')
                               for value, label in states.items())
        if choices:
            groups.append((device.name, choices))
    return groups


@dataclass(frozen=True)
class Requirement:
    scope: str
    number: int
    expected: str

    @property
    def key(self):
        return f'{self.scope}@{self.number}'

    def title(self, device):
        return f'{device.name} · {STATES[self.scope][0]}'

    @property
    def label(self):
        return STATES[self.scope][1][self.expected]

    def matches(self, actual):
        if self.expected == 'dark_or_dim':
            return actual in ('dark', 'dim')
        return actual == self.expected


def parse(values):
    if not isinstance(values, list) or len(values) > LIMIT:
        raise InputError('Choose up to eight conditions.')
    result, used = [], set()
    for text in values:
        match = CONDITION.fullmatch(text) if isinstance(text, str) and len(text) <= 64 else None
        if not match or match[1] not in STATES or match[3] not in STATES[match[1]][1]:
            raise InputError('Choose a supported condition.')
        item = Requirement(match[1], int(match[2]), match[3])
        if item.key in used:
            raise InputError('Choose one value per reading on each device.')
        used.add(item.key)
        result.append(item)
    return result


def options_for(scene, options):
    if not isinstance(options, dict) or set(options).difference(OPTION_KEYS):
        raise InputError('Review the routine settings.')
    requirements = parse(options.get('conditions', []))
    if not scene and 'speaker' not in options and 'tv' not in options:
        raise InputError('Choose a light scene, a speaker or a Den TV player.')
    if 'fade' in options:
        if type(options['fade']) is not int or not 1 <= options['fade'] <= 30:
            raise InputError('Choose a fade between 1 and 30 seconds.')
        if not (engine.demo() or settings.DEN_HUE_BRIDGE) or not scene or scene.startswith('preset:'):
            raise InputError('A fade needs a Den lighting scene on a Hue Bridge.')
    if ('speaker' in options) != ('chime' in options) or (
            'chime' in options and (not isinstance(options['chime'], str) or options['chime'] not in CHIMES)):
        raise InputError('Choose both a speaker and a chime.')
    if 'channel' in options and ('speaker' not in options or not isinstance(options['channel'], str)
                                 or options['channel'] not in CHANNELS):
        raise InputError('Choose a speaker and a valid chime channel.')
    if not requirements and 'speaker' not in options and 'tv' not in options:
        return requirements, {}
    devices = {device.pk: device for device in HomeListener.objects.all()}
    for field, scope, title in [('speaker', 'speaker', 'Speaker'), ('tv', 'tv_output', 'Den TV')]:
        if field in options:
            number = options[field]
            if type(number) is not int or not usable(devices.get(number), scope):
                raise InputError(f'{title} permission unavailable. Review the target PC.')
    for item in requirements:
        if not usable(devices.get(item.number), item.scope):
            raise InputError(f'{STATES[item.scope][0]} permission unavailable. Review the listener.')
    return requirements, devices


def depends(rule, listener_id):
    number = str(listener_id)
    options = rule.options
    if any(value in (rule.source, rule.door) for value in (
            f'mobile@{number}', f'sound@{number}', f'idle@{number}', f'active@{number}')):
        return True
    if not isinstance(options, dict):
        return False
    if any(str(options.get(key)) == number for key in ('speaker', 'tv')):
        return True
    entries = options.get('conditions', [])
    return isinstance(entries, list) and any(
        isinstance(text, str) and text.partition('=')[0].endswith('@' + number) for text in entries)


def output_labels(options, devices):
    labels = []
    if 'fade' in options:
        labels.append(f"Fade over {options['fade']} s")
    if 'speaker' in options:
        channel = ' · ' + CHANNELS[options['channel']] if 'channel' in options else ''
        labels.append(f"{CHIMES[options['chime']]} chime on {devices[options['speaker']].name}{channel}")
    if 'tv' in options:
        labels.append(f"Resume Den TV on {devices[options['tv']].name}")
    return labels


def describe(rule):
    try:
        requirements, devices = options_for(rule.scene, rule.options)
    except InputError as exc:
        return str(exc)
    conditions = [f'{item.title(devices[item.number])} · {item.label}' for item in requirements]
    actions = output_labels(rule.options, devices)
    return ' / '.join((['Only if ' + ' and '.join(conditions)] if conditions else []) + actions)


def reading(item, device, current, now):
    return _reading(item, device, current, now)[0]


def _reading(item, device, current, now):
    scope = item.scope
    if scope in CONTEXT or scope == 'presence':
        prefix = {'presence': 'mobile', 'room_activity': 'room'}.get(scope, scope)
        key = f'{prefix}@{item.number}'
        signal = current.signals.get(key)
        if signal is None:
            return None, None, 'missing'
        if not isinstance(signal, dict) or signal.get('binding') != engine.binding():
            return None, None, 'invalid'
        stamp = signal.get('seen')
        if type(stamp) not in (int, float) or not 0 <= stamp <= now.timestamp():
            return None, None, 'invalid'
        age = int((now.timestamp() - stamp) * 1000)
        if not engine.current_signal(key, signal, now):
            return None, age, 'stale'
        if scope in engine.CAMERA:
            value = signal.get('value')
            if not isinstance(value, str) or value not in engine.CAMERA[scope]:
                return None, age, 'invalid'
            return value, age, ''
        if type(signal.get('on')) is not bool:
            return None, age, 'invalid'
        if scope == 'presence':
            return ('home' if signal['on'] else 'away'), age, ''
        return ('active' if signal['on'] else 'quiet'), age, ''
    if not device.seen:
        return None, None, 'missing'
    if device.seen > now or not isinstance(device.sample, dict):
        return None, None, 'invalid'
    age = int((now - device.seen).total_seconds() * 1000)
    if age >= 180000:
        return None, age, 'stale'
    if scope not in device.sample:
        return None, age, 'missing'
    value = device.sample.get(scope)
    if scope in ('battery', 'disk_free'):
        if type(value) is not int or not 0 <= value <= 100:
            return None, age, 'invalid'
        value = 'low' if value <= (20 if scope == 'battery' else 10) else 'ok'
    if not isinstance(value, str) or value not in STATES[scope][1]:
        return None, age, 'invalid'
    return value, age, ''


def reason(item, device, actual):
    if item.matches(actual):
        return ''
    title = item.title(device)
    if actual in ('unclear', 'calibrate') and actual in engine.CAMERA.get(item.scope, {}):
        return f'{title} · {engine.CAMERA[item.scope][actual]}'
    if actual is None or actual == 'missing':
        return f'{title} · No fresh reading'
    return f'{title} · Expected {item.label}'


def check(rule, current, now, overrides=None):
    fields = dict(rule=rule.pk or 0, simulated=overrides is not None)
    try:
        requirements, devices = options_for(rule.scene, rule.options)
    except InputError as exc:
        trace('condition.check', result='rejected', **fields)
        return str(exc)
    first_problem = ''
    for index, item in enumerate(requirements):
        device = devices[item.number]
        if overrides is None:
            actual, age, issue = _reading(item, device, current, now)
        else:
            actual = overrides.get(item.key)
            age, issue = None, 'missing' if actual in (None, 'missing') else ''
        problem = reason(item, device, actual)
        result = issue or ('mismatch' if problem else 'match')
        trace('condition.check', index=index, scope=item.scope, listener=item.number, result=result,
              **fields, **({'age_ms': age} if age is not None else {}))
        first_problem = first_problem or problem
    return first_problem


# DOC: home_conditions#simulation
def simulation(rule, query):
    try:
        requirements, devices = options_for(rule.scene, rule.options)
    except InputError as exc:
        return {}, [], [str(exc)]
    overrides, rows = {}, []
    allowed = {f'reading_{index}' for index in range(len(requirements))}
    if any(key.startswith('reading_') and key not in allowed for key in query):
        raise InputError('Check the readings for this routine.')
    for index, item in enumerate(requirements):
        field = f'reading_{index}'
        choices = dict(STATES[item.scope][1])
        choices.pop('dark_or_dim', None)
        choices.update(engine.CAMERA.get(item.scope, {}))
        choices['missing'] = 'No fresh reading'
        default = 'dim' if item.expected == 'dark_or_dim' else item.expected
        actual = query.get(field, default)
        if actual not in choices or len(query.getlist(field)) > 1:
            raise InputError('Choose one simulated value for each reading.')
        overrides[item.key] = actual
        device = devices[item.number]
        rows.append(dict(field=field, title=item.title(device), expected=item.label, choices=choices.items(),
                         selected=actual, problem=reason(item, device, actual)))
    return overrides, rows, output_labels(rule.options, devices)
