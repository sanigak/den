"""DOC: home_control#permissions"""
from django.shortcuts import get_object_or_404

from . import home_conditions, home_engine as engine, home_outputs
from .home_debug import trace
from .models import HomeListener, HomeRule
from .security import InputError, positive_int


PC = {'activity', 'power', 'battery', 'disk_free', 'display', 'audio', 'fullscreen', 'gaming', 'den_tv'}
PERMISSIONS = (PC | set(home_outputs.OUTPUTS) | {'context_rules', 'sensor_history', 'room_activity'})
CHOICES = [(key, label) for key, label in engine.SCOPES.items() if key in PERMISSIONS]


def disable_dependent(device, removed):
    if not removed:
        return
    ids = []
    for rule in HomeRule.objects.exclude(mode='off'):
        if not home_conditions.depends(rule, device.pk):
            continue
        trigger = 'activity' in removed and rule.source in (f'active@{device.pk}', f'idle@{device.pk}')
        unavailable = False
        try:
            home_conditions.options_for(rule.scene, rule.options)
        except InputError:
            unavailable = True
        if trigger or unavailable:
            ids.append(rule.pk)
    if ids:
        engine.cancel_routines(ids)
        HomeRule.objects.filter(pk__in=ids).update(mode='off')


def permissions(post):
    chosen = post.getlist('capability')
    if (set(post) - {'capability', 'key', 'history', 'action', 'csrfmiddlewaretoken'}
            or post.getlist('action') != ['capabilities'] or len(post.getlist('key')) != 1
            or post.getlist('history') not in ([], ['on']) or set(chosen) - PERMISSIONS
            or len(chosen) != len(set(chosen))):
        raise InputError('Choose permissions for one listener.')
    item = get_object_or_404(HomeListener, pk=positive_int(post['key'], 9223372036854775807))
    if 'presence' in item.scopes and chosen:
        raise InputError('Phones can report home or away only.')
    removed = set(item.scopes).intersection(PERMISSIONS) - set(chosen)
    item.scopes = [key for key in item.scopes if key not in PERMISSIONS] + chosen
    item.sample = {key: value for key, value in item.sample.items() if key in item.scopes}
    item.history = 'history' in post
    item.save(update_fields=['scopes', 'sample', 'history'])
    current = engine.state()
    clear = []
    if 'room_activity' in removed:
        clear.append('room')
    if 'activity' in removed:
        clear.extend(['active', 'idle'])
    if removed.intersection(home_outputs.OUTPUTS):
        clear.append('output')
        home_outputs.cancel(item.pk)
    if clear:
        for prefix in clear:
            current.signals.pop(f'{prefix}@{item.pk}', None)
        current.save()
    disable_dependent(item, removed)
    trace('listener.permissions', listener=item.pk, count=len(item.scopes), dropped=len(removed))
    return 'Listener preferences saved · ' + item.name


def previous(device, scope, current, now):
    if scope in home_conditions.CONTEXT or scope == 'presence':
        return home_conditions.reading(home_conditions.Requirement(scope, device.pk, ''), device, current, now)
    if device.seen and 0 <= (now - device.seen).total_seconds() < 180:
        return device.sample.get(scope)


def changes(device, data, now):
    current = engine.state()
    labels, updates = [], set()
    for scope, value in data.items():
        old = previous(device, scope, current, now)
        changed = value != old
        context = scope in home_conditions.CONTEXT
        history = 'sensor_history' in device.scopes if context else device.history
        if history:
            trace('listener.change', listener=device.pk, scope=scope, fresh=old is not None, changed=changed)
        if not changed:
            continue
        if not context or 'context_rules' in device.scopes:
            updates.add(f'{scope}@{device.pk}')
        if not history:
            continue
        field, values = home_conditions.STATES[scope]
        if scope in engine.CAMERA:
            label = engine.CAMERA[scope][value]
        elif scope in ('battery', 'disk_free'):
            label = f'{value}%'
        else:
            label = values[value]
        labels.append(label if scope == 'presence' else f'{field} · {label}')
    if labels:
        status = 'reported' if 'presence' in data else 'observed'
        text = ''
        for part in labels:
            if len(text) + len(part) > 196:
                engine.record(device.name, text, status, now=now)
                text = ''
            text = ' / '.join(filter(None, [text, part]))
        engine.record(device.name, text, status, now=now)
    return updates
