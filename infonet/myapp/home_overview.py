"""DOC: home_overview#requests"""
from datetime import datetime, time, timedelta

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from . import home_engine as engine
from .models import HomeEvent, HomeListener
from .security import InputError, parse_date, positive_int


PAGE_SIZE = 20
CATEGORIES = {
    'all': ('All activity', ()),
    'phones': ('Phone reports', ('reported',)),
    'observations': ('Sensor & light changes', ('observed',)),
    'practice': ('Watch only & practice', ('would run', 'simulated')),
    'actions': ('Action requests', ('queued', 'sending', 'sent', 'pending', 'claimed', 'played', 'resumed')),
    'exceptions': ('Skipped & incomplete', ('skipped', 'failed', 'partial', 'busy', 'expired', 'cancelled')),
    'settings': ('Settings', ('saved',)),
}
PC_FIELDS = {
    'activity': {'active': 'Recent input', 'idle': 'Idle'},
    'display': {'on': 'Screen on', 'off': 'Screen off', 'locked': 'Locked'},
    'audio': {'playing': 'Audio playing', 'silent': 'Audio silent'},
    'fullscreen': {'yes': 'Full screen', 'no': 'Windowed'},
    'gaming': {'yes': 'Game detected', 'no': 'No game detected'},
    'den_tv': {'running': 'Den TV running', 'stopped': 'Den TV stopped'},
    'power': {'ac': 'Plugged in', 'battery': 'On battery'},
}
OUTPUTS = {'speaker': 'Speaker', 'tv_output': 'Den TV control'}
SENSORS = {
    'room_activity': ('room', 'Room sound', {True: 'Activity', False: 'Quiet'}),
    'door_candidate': ('sound', 'Door sound', {True: 'Possible opening'}),
    'ambient_light': ('ambient_light', 'Relative light', engine.CAMERA['ambient_light']),
    'desk_occupancy': ('desk_occupancy', 'Desk', engine.CAMERA['desk_occupancy']),
}
GROUPS = {
    'phones': ('Phones', 'No phones enrolled. Add a phone under Listeners.'),
    'lights': ('Lights', 'No lights connected. Review the lighting setup in Den Admin.'),
    'sensors': ('Sound & cameras', 'No sound or camera permissions granted.'),
    'outputs': ('Speakers & TV', 'No PC has permission to play a chime or resume Den TV.'),
    'computers': ('Computers', 'No computers enrolled. Add a PC under Listeners.'),
}


def stamp(when):
    return engine.local(when).strftime('%b %d · %H:%M:%S %Z')


def ago(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f'{seconds}s ago'
    if seconds < 3600:
        return f'{seconds // 60}m ago'
    if seconds < 86400:
        return f'{seconds // 3600}h {(seconds // 60) % 60}m ago'
    return f'{seconds // 86400}d ago'


def row(name, value, note, tone='muted', facts=()):
    return dict(name=name, value=value, note=note, tone=tone, facts=list(facts))


# DOC: home_overview#estimate
def estimate(phones, inputs, desks, noise):
    home = sum(state == 'Home' for state, _ in phones)
    away = sum(state == 'Away' for state, _ in phones)
    all_away = bool(phones) and away == len(phones)
    ages = [age for state, age in phones if state] + inputs + desks
    if all_away:
        ages.extend(noise)
    latest = 'Newest evidence ' + ago(min(ages)) if ages else 'No recent evidence'
    reasons = []
    if home:
        reasons.append('One phone reported Home.' if home == 1 else f'{home} phones reported Home.')
    if away:
        reasons.append('One phone reported Away.' if away == 1 else f'{away} phones reported Away.')
    if not phones:
        reasons.append('No phones are enrolled.')
    elif len(phones) > home + away:
        reasons.append('At least one phone has no usable check-in from the past 12 hours.')
    if desks:
        reasons.append('A camera sees a likely occupied desk.')
    if inputs:
        reasons.append('A PC reported recent input.')

    label, confidence = 'Unclear', 'Low confidence'
    if all_away and (desks or inputs or noise):
        if noise:
            reasons.append('A room microphone detected activity.')
        reasons.append('The reports disagree. Check the room before assuming it is empty.')
    elif all_away:
        label, confidence = 'Likely away', 'Moderate confidence'
        reasons.append('All enrolled phones agree. A guest could still be home.')
    elif home:
        label = 'Likely home'
        confidence = 'High confidence' if desks or inputs else 'Moderate confidence'
    elif desks and inputs:
        label, confidence = 'Likely home', 'Moderate confidence'
    elif desks or inputs:
        label = 'Possibly home'
        reasons.append('A second signal would help confirm this.')
    elif noise:
        reasons.append('Room sound alone cannot establish presence.')
    else:
        reasons.append('Quiet rooms and idle PCs cannot confirm an empty home.')
    return dict(label=label, confidence=confidence, latest=latest, reasons=reasons)


def pc_facts(sample):
    facts = []
    for field, options in PC_FIELDS.items():
        value = sample.get(field)
        if isinstance(value, str) and value in options:
            facts.append(options[value])
    for field, label in [('battery', 'Battery'), ('disk_free', 'Free disk')]:
        percent = sample.get(field)
        if type(percent) is int and 0 <= percent <= 100:
            facts.append(f'{label} {percent}%')
    return facts


# DOC: home_overview#freshness
def snapshot(current, now):
    groups = {key: [] for key in GROUPS}
    phones, inputs, desks, noise = [], [], [], []
    ttl = 10.0

    def fresh(age, limit, inclusive=False):
        nonlocal ttl
        if age is None or not 0 <= age <= limit or (age == limit and not inclusive):
            return False
        ttl = min(ttl, limit - age)
        return True

    def read(item, prefix, limit):
        key = f'{prefix}@{item.pk}'
        signal = current.signals.get(key)
        if (isinstance(signal, dict) and type(signal.get('seen')) in (int, float)
                and signal.get('binding') and engine.current_signal(key, signal, now)):
            age = now.timestamp() - signal['seen']
            if fresh(age, limit, inclusive=prefix == 'mobile'):
                return signal, age
        return {}, None

    listeners = HomeListener.objects.only('name', 'scopes', 'sample', 'seen', 'history').order_by('name', 'pk')
    for item in listeners[:32]:
        age = (now - item.seen).total_seconds() if item.seen else None
        receipt = f'{stamp(item.seen)} · {ago(age)}' if age is not None and age >= 0 else 'No check-in yet'
        history = ['Timeline on' if item.history else 'Timeline off']
        if 'presence' in item.scopes:
            signal, elapsed = read(item, 'mobile', 86400)
            state = None
            if item.scopes == ['presence'] and type(signal.get('on')) is bool:
                state = 'Home' if signal['on'] else 'Away'
                receipt = f'{stamp(datetime.fromtimestamp(signal["seen"], now.tzinfo))} · {ago(elapsed)}'
            recent = state and fresh(elapsed, 43200)
            phones.append((state if recent else None, elapsed))
            if state and not recent:
                history.append('Older than 12h')
            groups['phones'].append(row(item.name, state or 'Unknown', receipt,
                                        'good' if recent else 'muted', history))
            continue

        online = fresh(age, 180)
        sample = {k: v for k, v in item.sample.items() if k in item.scopes} if online else {}
        if sample.get('activity') == 'active' and sample.get('display') not in ('off', 'locked'):
            inputs.append(age)
        groups['computers'].append(row(item.name, 'Reporting' if online else 'No recent report', receipt,
                                       'good' if online else 'muted', pc_facts(sample) + history))

        for scope, (prefix, name, labels) in SENSORS.items():
            if scope not in item.scopes:
                continue
            signal, elapsed = read(item, prefix, 30)
            value = signal.get('value' if scope in engine.CAMERA else 'on')
            if type(value) is not (str if scope in engine.CAMERA else bool):
                value = None
            label = labels.get(value)
            if scope == 'desk_occupancy' and value == 'occupied':
                desks.append(elapsed)
            if scope == 'room_activity' and value is True:
                noise.append(elapsed)
            missing = 'No recent candidate' if scope == 'door_candidate' else 'No recent reading'
            note = item.name + (f' · {ago(elapsed)}' if label else '')
            if scope != 'door_candidate':
                note += ' · Timeline on' if 'sensor_history' in item.scopes else ' · Timeline off'
            tone = 'warning' if value in ('unclear', 'calibrate') else 'good' if label else 'muted'
            groups['sensors'].append(row(name, label or missing, note, tone))

        for scope, name in OUTPUTS.items():
            if scope not in item.scopes:
                continue
            signal, elapsed = read(item, 'output', 30)
            ready = isinstance(signal.get('enabled'), list) and scope in signal['enabled']
            note = item.name + (f' · {ago(elapsed)}' if signal else '')
            value = 'Available' if ready else 'Off on PC' if signal else 'Unavailable'
            groups['outputs'].append(row(name, value, note, 'good' if ready else 'muted'))

    for light in sorted(engine.lights(), key=lambda bulb: (bulb.room.casefold(), bulb.name.casefold())):
        age = (now - light.observed).total_seconds() if light.observed else None
        note = light.room
        if age is not None and age >= 0:
            note += f' · {ago(age)}'
        value = 'On' if light.is_on else 'Off'
        if light.is_on and light.brightness is not None:
            value += f' · {light.brightness}%'
        tone = 'lit' if light.is_on else 'muted'
        if engine.demo():
            note += ' · Practice'
        elif settings.DEN_HOME_BLUETOOTH and age is not None and age >= 0:
            value, tone = 'Last sent · ' + value, 'muted'
        elif not fresh(age, 90):
            value, tone = 'Unknown', 'muted'
        if light.is_on is None:
            value, tone = 'Unknown', 'muted'
        groups['lights'].append(row(light.name, value, note, tone))
    return dict(as_of=stamp(now), expires_ms=int(ttl * 1000),
                estimate=estimate(phones, inputs, desks, noise), groups=groups)


# DOC: home_overview#timeline
def timeline(query, current, now):
    category, day = query.get('category', 'all'), query.get('date', '')
    if (set(query) - {'category', 'date', 'page'} or any(len(v) != 1 for _, v in query.lists())
            or category not in CATEGORIES):
        raise InputError('Choose one date and one activity category.')
    page = positive_int(query.get('page', '1'), 51)
    events = HomeEvent.objects.filter(at__gte=now - timedelta(days=current.retention), at__lte=now)
    if day:
        start = datetime.combine(parse_date(day), time.min, tzinfo=engine.local(now).tzinfo)
        events = events.filter(at__gte=start, at__lt=start + timedelta(days=1))
    if category != 'all':
        events = events.filter(status__in=CATEGORIES[category][1])
    offset = (page - 1) * PAGE_SIZE
    rows = events.order_by('-at', '-pk').values_list('at', 'actor', 'detail', 'status')
    batch = list(rows[offset:offset + PAGE_SIZE + 1])
    entries = []
    for at, actor, detail, state in batch[:PAGE_SIZE]:
        if state in CATEGORIES['exceptions'][1]:
            tone = 'warning'
        elif state in ('sent', 'played', 'resumed'):
            tone = 'good'
        elif state in CATEGORIES['practice'][1]:
            tone = 'lit'
        else:
            tone = 'muted'
        label = 'Watch only' if state == 'would run' else state.capitalize()
        entries.append(row(actor, label, stamp(at), tone, [detail]))
    return dict(date=day, category=category, page=page, entries=entries, more=len(batch) > PAGE_SIZE and page < 51)


def report(request):
    current, now = engine.state(), timezone.now()
    history = timeline(request.GET, current, now)
    return dict(**snapshot(current, now), timeline=history, retention=current.retention)


@require_safe
def overview(request):
    data = report(request)
    panels = [dict(key=key, title=title, empty=empty, rows=data['groups'][key])
              for key, (title, empty) in GROUPS.items()]
    return render(request, 'control/overview.html', {
        **data, 'panels': panels, 'categories': [(key, label) for key, (label, _) in CATEGORIES.items()],
        'zone': settings.DEN_DISPLAY_TIME_ZONE, 'demo': engine.demo(),
    })


@require_safe
def status(request):
    return JsonResponse(report(request))
