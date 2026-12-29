"""DOC: home_control#engine"""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import home_colors, home_conditions
from .home_debug import trace
from .models import HomeEvent, HomeLight, HomeListener, HomeRule, HomeScene, HomeState
from .security import InputError


DEMO_LIGHTS = {f'{kind}{n}': f'{label} {n}' for kind, label in [('a', 'A19'), ('b', 'BR30')]
               for n in range(1, 5)}
DAY_NAMES = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
MODES = {'observe': 'Watch only', 'run': 'Run routine', 'off': 'Disabled'}
CAMERA = {
    'ambient_light': {'dark': 'Dark', 'dim': 'Dim', 'bright': 'Bright', 'unclear': 'View uncertain'},
    'desk_occupancy': {'occupied': 'Likely occupied', 'clear': 'Looks clear', 'unclear': 'View uncertain',
                       'calibrate': 'Needs calibration'},
}
CAMERA_PREFIXES = tuple(scope + '@' for scope in CAMERA)
SCOPES = {'activity': 'Active or idle', 'power': 'Power source', 'battery': 'Battery level',
          'disk_free': 'Free disk space', 'presence': 'Home or away',
          'door_candidate': 'Possible door sound (watch only)', 'room_activity': 'Room activity',
          'display': 'Screen state', 'audio': 'Audio playback', 'fullscreen': 'Full screen',
          'gaming': 'Game running', 'den_tv': 'Shared Den TV status',
          'speaker': 'Play a chime', 'tv_output': 'Resume shared Den TV',
          'context_rules': 'Use fresh room and camera readings as routine conditions',
          'sensor_history': 'Keep room and camera label changes in the timeline',
          'ambient_light': 'Relative light (camera)', 'desk_occupancy': 'Desk occupancy (camera)'}


def local(now):
    return now.astimezone(ZoneInfo(settings.DEN_DISPLAY_TIME_ZONE))


def demo():
    return settings.DEN_ENV == 'development' and not settings.DEN_DEVICE_MAP_FILE


def controller():
    return settings.DEN_HUE_BRIDGE or settings.DEN_HOME_BLUETOOTH or settings.DEN_HOME_ASSISTANT or {}


def binding():
    if demo():
        return 'demo'
    public = {k: v for k, v in controller().items() if k not in ('token', 'key')}
    return sha256(json.dumps(public, sort_keys=True).encode()).hexdigest()


def bridge_config():
    from .home_discovery import extra_lights
    base = settings.DEN_HUE_BRIDGE
    return {**base, 'lights': {**base.get('lights', {}), **extra_lights()}}


def light_keys():
    if demo():
        return list(DEMO_LIGHTS)
    if settings.DEN_HUE_BRIDGE:
        return list(bridge_config()['lights'])
    return list(controller().get('lights', []))


def label(key):
    return key.replace('_', ' ').replace('-', ' ').title()


def lights():
    keys = light_keys()
    stored = {item.key: item for item in HomeLight.objects.filter(key__in=keys)}
    result = []
    for key in keys:
        if key in stored:
            result.append(stored[key])
        elif demo():
            result.append(HomeLight(key=key, name=DEMO_LIGHTS[key], room='Living room' if key[0] == 'a'
                                    else 'Kitchen', is_on=key[0] == 'a', brightness=60 if key[0] == 'a' else None))
        else:
            result.append(HomeLight(key=key, name=label(key), room='Unassigned'))
    return result


def rooms(bulbs):
    groups = {}
    for bulb in bulbs:
        groups.setdefault(bulb.room, []).append(bulb.key)
    return groups


def scenes(routines=False):
    keys = light_keys()
    base = list(settings.DEN_HUE_BRIDGE.get('lights', {})) if settings.DEN_HUE_BRIDGE and not demo() else keys
    result = {}
    if keys:
        groups = rooms(lights()) if routines or base != keys else {}
        original = next((room for room, members in groups.items() if set(members) == set(base)), 'Original lights')
        presets = [('on', 'All on', 100), ('evening', 'Evening', 35),
                   ('welcome', 'Welcome home', 60), ('off', 'All off', 0)]
        for key, name, level in presets:
            targets = base if routines or key in ('welcome', 'evening') else keys
            if targets:
                title = f'{name} · {original}' if targets != keys else name
                result[key] = (title, {'levels': dict.fromkeys(targets, level)})
        if routines:
            for room, members in groups.items():
                if set(members) == set(base):
                    continue
                for key, name, level in presets:
                    slug = f'room:{home_colors.group_key(members)}:{key}'
                    title = name.removeprefix('All ').capitalize() if key in ('on', 'off') else name
                    result[slug] = (f'{title} · {room}', {'levels': dict.fromkeys(members, level)})
    for key in controller().get('scenes', {}):
        origin = 'Hue' if settings.DEN_HUE_BRIDGE else 'HA'
        result['preset:' + key] = (label(key) + ' · ' + origin, {'preset': key})
    for scene in HomeScene.objects.filter(binding=binding()).order_by('name'):
        if set(scene.levels) <= set(keys):
            result[f'custom:{scene.pk}'] = (scene.name, home_colors.scene_command(scene.levels))
    return result


def sources():
    sensors = controller().get('sensors', {})
    if demo():
        sensors = {'phone': 'person.demo', 'door': 'binary_sensor.demo', 'sun': 'sun.sun'}
    phones, doors, triggers = {}, {}, {'clock': 'At a set time'}
    for key, entity in sensors.items():
        if entity.startswith(('device_tracker.', 'person.')):
            phones[key] = label(key)
        elif entity == 'sun.sun':
            triggers['sensor:' + key] = 'Sunset'
        else:
            doors[key] = label(key)
            triggers['sensor:' + key] = label(key) + ' turns on or opens'
    for listener in HomeListener.objects.order_by('name'):
        key = str(listener.pk)
        if 'presence' in listener.scopes:
            phones['mobile@' + key] = listener.name
        if 'activity' in listener.scopes:
            triggers['active:active@' + key] = listener.name + ' becomes active'
            triggers['idle:idle@' + key] = listener.name + ' goes idle'
        if 'door_candidate' in listener.scopes:
            doors['sound@' + key] = listener.name + ' · possible door sound (watch only)'
    if any(key.startswith('mobile@') for key in phones):
        triggers['phone:any'] = 'Anyone arrives home'
    for key, name in phones.items():
        triggers['phone:' + key] = name + ' arrives home'
        if doors:
            triggers['arrival:' + key] = name + ' arrives + door signal'
    return triggers, doors


def sound_rule(rule):
    return rule.door.startswith('sound@') or rule.source.startswith('sound@')


def state():
    return HomeState.objects.filter(pk=1).first() or HomeState(pk=1)


def suspended(current, now):
    return current.paused or bool(current.hold_until and current.hold_until > now)


def record(actor, detail, status='saved', command=None, now=None):
    now = now or timezone.now()
    event = HomeEvent.objects.create(at=now, actor=actor, detail=detail[:200], status=status,
                                     command=command or {}, binding=binding() if command else '')
    trace('history.record', event=event.pk, result=status.replace(' ', '_'))
    prune(now)
    return event


def prune(now):
    history = HomeEvent.objects.exclude(status__in=['queued', 'sending', 'pending', 'claimed'])
    dropped = history.filter(at__lt=now - timedelta(days=state().retention)).delete()[0]
    cutoff = list(history.order_by('-pk').values_list('pk', flat=True)[999:1000])
    if cutoff:
        dropped += history.filter(pk__lt=cutoff[0]).delete()[0]
    if dropped:
        trace('history.prune', dropped=dropped)


def update_light(key, on, brightness, now):
    if key not in light_keys():
        return
    light = HomeLight.objects.filter(key=key).first()
    if not light:
        light = next(item for item in lights() if item.key == key)
    changed = bool(light.observed and 0 <= (now - light.observed).total_seconds() <= 90
                   and light.is_on is not None and light.is_on != on)
    trace('light.read', changed=changed, index=light_keys().index(key), simulated=demo())
    if changed and not demo() and not settings.DEN_HOME_BLUETOOTH:
        record(light.name, 'Turned on' if on else 'Turned off', 'observed', now=now)
    light.is_on, light.brightness, light.observed = on, brightness, now
    light.save()


def requested_levels(command):
    levels = command.get('levels')
    if (not isinstance(levels, dict) or not levels or not set(levels) <= set(light_keys())
            or any(type(level) is not int or not 0 <= level <= 100 for level in levels.values())):
        raise InputError('Check the selected lights and brightness.')
    return levels


def stop_effects():
    active = HomeEvent.objects.filter(command__has_key='effect')
    active.filter(status='queued').update(status='cancelled', command={})
    for event in active.filter(status='sending'):
        event.command['stop'] = True
        event.save(update_fields=['command'])


# DOC: home_control#delivery
def issue(actor, detail, command, now, rule=None):
    if rule and sound_rule(rule):
        raise InputError('Possible door sounds are for observation only.')
    levels = {}
    if 'effect' in command:
        targets = command['keys']
        if (rule or not (demo() or settings.DEN_HUE_BRIDGE) or len(set(targets)) != len(targets)
                or not set(targets) <= set(light_keys())):
            raise InputError('Choose available Hue lights for manual playback.')
        home_colors.pattern(command['effect'], len(targets))
    elif 'preset' in command:
        if command['preset'] not in controller().get('scenes', {}):
            raise InputError('This scene is unavailable.')
    else:
        levels = requested_levels(command)
        colors = command.get('colors', {})
        if colors and (not (demo() or settings.DEN_HUE_BRIDGE) or not set(colors) <= set(levels)):
            raise InputError('Color requires a Hue Bridge.')
        for key, color in colors.items():
            home_colors.color_value(color)
            if not levels[key]:
                raise InputError('Select a positive brightness for a color.')
    if demo():
        for key, level in levels.items():
            update_light(key, bool(level), level or None, now)
        return record(actor, detail, 'simulated', now=now)
    if not controller():
        raise InputError('Connect a light controller first.')
    expire(now)
    stop_effects()
    if HomeEvent.objects.filter(status__in=['queued', 'sending']).count() >= 8:
        return record(actor, detail, 'busy', now=now)
    event = record(actor, detail, 'queued', {**command, **delivery_context(rule)}, now)
    trace('light.queue', rule=rule.pk if rule else None, event=event.pk, targets=len(levels))
    return event


def cancel_routines(rule_ids=None):
    queued = HomeEvent.objects.filter(status__in=['queued', 'pending']).exclude(command__rule=None)
    if rule_ids is not None:
        queued = queued.filter(command__rule__in=list(rule_ids))
    trace('rule.cancel', count=queued.update(status='cancelled', command={}))


def expire(now):
    from . import home_outputs
    home_outputs.expire(now)
    active = HomeEvent.objects.filter(status__in=['queued', 'sending'])
    count = active.filter(status='queued', command__has_key='effect', at__lt=now - timedelta(seconds=5)).update(
        status='expired', command={})
    count += active.filter(at__lt=now - timedelta(seconds=60)).update(status='expired', command={})
    count += active.exclude(binding=binding()).update(status='cancelled', command={})
    count += active.filter(at__gt=now + timedelta(seconds=2)).update(status='expired', command={})
    if count:
        trace('delivery.expire', count=count)


def delivery_context(rule):
    result = {'rule': rule.pk if rule else None}
    if rule and rule.trigger in ('phone', 'arrival'):
        result['arrival'] = getattr(rule, 'matched_source', rule.source)
    return result


def authorized(event, now):
    number = event.command.get('rule')
    if number is None:
        return True
    rule = HomeRule.objects.filter(pk=number, mode='run', binding=binding()).first()
    current = state()
    allowed = bool(rule and not sound_rule(rule) and not suspended(current, now)
                   and not home_conditions.check(rule, current, now))
    if allowed and rule.trigger in ('phone', 'arrival'):
        source = event.command.get('arrival')
        phone = current.signals.get(source)
        allowed = bool(source and phone and phone.get('on') and current_signal(source, phone, now)
                       and rule.modified.timestamp() <= phone.get('rise', 0) <= event.at.timestamp())
    trace('delivery.guard', rule=number, event=event.pk, allowed=allowed)
    return allowed


@transaction.atomic
def claim(now):
    expire(now)
    if suspended(state(), now):
        cancel_routines()
    if HomeEvent.objects.filter(status='sending').exists():
        return None
    for event in HomeEvent.objects.filter(status='queued').order_by('pk'):
        if not authorized(event, now):
            event.status, event.command = 'cancelled', {}
            event.save(update_fields=['status', 'command'])
            continue
        trace('light.claim', event=event.pk, age_ms=round((now - event.at).total_seconds() * 1000))
        event.status = 'sending'
        event.save(update_fields=['status'])
        return event


@transaction.atomic
def complete(number, result, now):
    expire(now)
    item = HomeEvent.objects.filter(pk=number, status='sending').first()
    if not item:
        return False
    if settings.DEN_HOME_BLUETOOTH and result == 'sent':
        for key, level in requested_levels(item.command).items():
            update_light(key, bool(level), level or None, now)
    trace('light.complete', event=number, result=result, age_ms=round((now - item.at).total_seconds() * 1000))
    item.status, item.command = result, {}
    item.save(update_fields=['status', 'command'])
    return True


def matches_time(rule, now):
    stamp = local(now)
    if str(stamp.weekday()) not in rule.days:
        return False
    time = stamp.time().replace(second=0, microsecond=0)
    if rule.trigger == 'clock':
        return time == rule.start
    return rule.start <= time < rule.end


def decision(rule, current, now, signals, overrides=None):
    def outcome(result, reason):
        trace('rule.check', rule=rule.pk, trigger=rule.trigger, mode=rule.mode,
              simulated=overrides is not None, result=result)
        return reason

    if rule.binding != binding():
        return outcome('connection', 'Connection changed')
    if rule.mode == 'off':
        return outcome('disabled', 'Rule disabled')
    if sound_rule(rule) and (rule.mode != 'observe' or rule.trigger != 'arrival'
                             or rule.source.startswith('sound@')):
        return outcome('blocked', 'Possible door sounds are for observation only')
    if suspended(current, now):
        return outcome('paused', 'Automations paused')
    if not matches_time(rule, now):
        return outcome('outside', 'Outside the selected days or time')
    if rule.last_match and local(rule.last_match).date() == local(now).date():
        return outcome('already', 'Already matched today')
    if rule.trigger != 'clock':
        keys = [rule.source]
        if rule.trigger == 'arrival':
            keys.append(rule.door)
        for key in keys:
            value = signals.get(key, {})
            if rule.trigger == 'phone' and key == 'any' and overrides is None:
                rule.matched_source, value = max(
                    ((k, v) for k, v in signals.items() if k.startswith('mobile@') and v.get('on')
                     and current_signal(k, v, now)), key=lambda pair: pair[1].get('rise', 0), default=('', {}))
            when = value.get('rise', 0)
            if (not when or not 0 <= now.timestamp() - when <= 120 or when < rule.modified.timestamp()
                    or not matches_time(rule, datetime.fromtimestamp(when, tz=now.tzinfo))):
                return outcome('waiting', 'Waiting for a matching signal')
            if key == rule.source and rule.trigger in ('arrival', 'phone') and not value.get('on'):
                return outcome('away', 'Phone is away')
    problem = home_conditions.check(rule, current, now, overrides)
    if problem:
        return outcome('mismatch', problem)
    return outcome('match', 'Match')


def evaluate(current, now, edges, clock=False, updates=()):
    from . import home_outputs
    if not edges and not clock and not updates:
        return
    trace('rule.evaluate', count=len(edges), clock=clock)
    available = None
    for rule in HomeRule.objects.exclude(mode='off').filter(binding=binding()).order_by('pk'):
        recheck = False
        if rule.trigger == 'clock':
            if not clock or not matches_time(rule, now):
                continue
        elif not edges.intersection({rule.source, rule.door}) and not (
                rule.trigger == 'phone' and rule.source == 'any' and any(k.startswith('mobile@') for k in edges)):
            if not updates or rule.trigger not in ('phone', 'arrival') or not any(
                    field.partition('=')[0] in updates for field in rule.options.get('conditions', [])):
                continue
            recheck = True
        reason = decision(rule, current, now, current.signals)
        if reason == 'Already matched today' or ((recheck or rule.trigger == 'clock') and reason != 'Match'):
            continue
        if reason != 'Match':
            record(rule.name, reason, 'skipped', now=now)
            continue
        if available is None:
            available = scenes(routines=True)
        if rule.scene and rule.scene not in available:
            record(rule.name, 'Scene unavailable', 'skipped', now=now)
            continue
        name, command = available.get(rule.scene, ('', {}))
        triggers, doors = sources()
        description = triggers.get(trigger_value(rule), rule.trigger)
        if sound_rule(rule):
            description += ' · ' + doors.get(rule.door, 'possible door sound')
        detail = f'{description[:149]} → {name}' if name else description[:149]
        trace('rule.dispatch', rule=rule.pk, mode=rule.mode, trigger=rule.trigger)
        if rule.mode == 'observe':
            record(rule.name, ' · '.join(filter(None, [detail, home_conditions.describe(rule)])), 'would run', now=now)
        else:
            if rule.scene:
                if rule.options.get('fade'):
                    command = {**command, 'fade': rule.options['fade']}
                if issue(rule.name, detail, command, now, rule).status == 'busy':
                    continue
            accepted = home_outputs.queue_rule(rule, now)
            if not rule.scene and not accepted and rule.trigger != 'clock':
                continue
        rule.last_match = now
        rule.save(update_fields=['last_match'])


def trigger_value(rule):
    if rule.trigger == 'clock':
        return 'clock'
    return rule.trigger + ':' + rule.source


# DOC: home_control#room-activity
def current_signal(key, signal, now):
    if not signal or signal['binding'] != binding():
        return False
    age = now.timestamp() - signal['seen']
    if key.startswith(('room@', 'output@', *CAMERA_PREFIXES)):
        return 0 <= age < 30
    return 0 <= age <= (86400 if key.startswith('mobile@') else 180)


# DOC: home_control#signals
@transaction.atomic
def ingest(samples, now, clock=False, restart=False, updates=()):
    trace('signal.ingest', count=len(samples), clock=clock, restart=restart)
    current = state()
    signals = current.signals
    edges = set()
    for key, on in samples.items():
        if on is None:
            signals.pop(key, None)
            trace('signal.drop', scope=key.partition('@')[0])
            continue
        if key.startswith('room@'):
            signals[key] = {'on': on, 'seen': now.timestamp(), 'binding': binding()}
            continue
        if key.startswith(CAMERA_PREFIXES):
            if not isinstance(on, str) or on not in CAMERA[key.partition('@')[0]]:
                raise InputError('Unknown camera reading.')
            signals[key] = {'value': on, 'seen': now.timestamp(), 'binding': binding()}
            continue
        old = signals.get(key, {})
        age = now.timestamp() - old.get('seen', 0)
        stable = (not restart and old.get('binding') == binding() and 0 <= age <= 45)
        if key.startswith(('active@', 'idle@')):
            stable = bool(old and old.get('binding') == binding() and 0 <= age <= 180)
        if key.startswith('sound@'):
            if on is True and not (stable and age < 5):
                signals[key] = {'on': True, 'seen': now.timestamp(), 'binding': binding(), 'rise': now.timestamp()}
                edges.add(key)
            continue
        direct = key.startswith('mobile@')
        if direct and (old.get('binding') != binding() or not 0 <= age <= 86400):
            old = {}
        rising = on and (stable or direct) and not old.get('on')
        if '@' not in key:
            trace('signal.update', scope='sensor', rising=bool(rising), fresh=bool(stable),
                  age_ms=int(age * 1000) if old else None)
        if rising:
            edges.add(key)
        signals[key] = {'on': on, 'seen': now.timestamp(), 'binding': binding(),
                        'rise': now.timestamp() if rising else old.get('rise', 0) if stable or direct else 0}
    current.signals = {key: value for key, value in signals.items() if current_signal(key, value, now)}
    if len(current.signals) < len(signals):
        trace('signal.expire', dropped=len(signals) - len(current.signals))
    if clock:
        current.worker_seen = now
    current.save()
    if edges or clock or updates:
        evaluate(current, now, edges, clock=clock, updates=updates)
