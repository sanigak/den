"""DOC: home_lighting#requests"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import home_colors as colors, home_engine as engine
from .home_control import identity
from .models import HomeEvent
from .security import InputError, error_response, positive_int


def selections(lights):
    groups = engine.rooms(lights)
    result = [('room-' + colors.group_key(keys), name, keys) for name, keys in groups.items()]
    result += [('bulb-' + bulb.key, bulb.name, [bulb.key]) for bulb in lights]
    if len(groups) > 1:
        keys = [bulb.key for bulb in lights]
        result.append(('all-' + colors.group_key(keys), 'All rooms', keys))
    return result


def target(data):
    for value, name, keys in selections(engine.lights()):
        if value == data.get('target'):
            return name, keys
    raise InputError('The light selection changed. Refresh Home Control.')


def color_map(data, keys):
    tone = str(colors.color_value(data.get('color')))
    second = str(colors.color_value(data['second'])) if data.get('second') else tone
    return {key: second if i % 2 else tone for i, key in enumerate(keys)}


def studio(lights):
    groups = selections(lights)
    rooms = [(value, name, keys) for value, name, keys in groups if not value.startswith('bulb-')]
    return dict(targets=rooms, palette=colors.PALETTE, whites=colors.WHITES,
                effects=[(key, *text) for key, text in colors.EFFECTS.items()])


def effect(data, count):
    spec = dict(kind=data.get('kind'), speed=positive_int(data.get('speed'), 4000),
                level=positive_int(data.get('level'), 100), color=data.get('color'),
                sequence=data.getlist('sequence'), blend=data.get('blend'))
    if spec['kind'] != 'custom':
        spec['sequence'], spec['blend'] = [], 'fade'
    return spec, colors.pattern(spec, count)


def permitted(request):
    return (engine.demo() or settings.DEN_HUE_BRIDGE) and identity(request)


@require_GET
def preview(request):
    if not permitted(request):
        return error_response(403)
    name, keys = target(request.GET)
    _, frames = effect(request.GET, len(keys))
    return JsonResponse(dict(frames=frames, target=name))


@require_POST
@transaction.atomic
def lighting(request):
    user = permitted(request)
    if not user:
        return error_response(403)
    data = request.POST
    action = data.get('action')
    if action == 'stop':
        engine.stop_effects()
        return JsonResponse(dict(status='stopping'))
    name, keys = target(data)
    if action == 'effect':
        spec, _ = effect(data, len(keys))
        if data.get('confirm') != 'play':
            raise InputError('Confirm the effect before playback.')
        detail = colors.EFFECTS[spec['kind']][0] + ' · ' + name
        command = {'keys': keys, 'effect': spec}
    elif action in ('level', 'off', 'color'):
        level = 0 if action == 'off' else positive_int(data.get('level'), 100)
        command = {'levels': dict.fromkeys(keys, level)}
        detail = f'{name} · {level}%' if level else name + ' · Off'
        if action == 'color':
            command['colors'] = color_map(data, keys)
            tones = dict.fromkeys(command['colors'].values())
            detail += ' · ' + ' + '.join(colors.COLORS.get(t, t) for t in tones)
    else:
        raise InputError()
    event = engine.issue(user.author, detail, command, timezone.now())
    return JsonResponse(dict(id=event.pk, detail=event.detail, status=event.status))


@require_GET
def status(request):
    user = permitted(request)
    if not user:
        return error_response(403)
    now = timezone.now()
    active = HomeEvent.objects.filter(status__in=['queued', 'sending'], binding=engine.binding(),
                                      at__gte=now - timedelta(seconds=60), command__has_key='effect')
    current = active.order_by('-pk').first()
    data = dict(active=current.detail if current else '', stopping=bool(current and current.command.get('stop')))
    if 'id' in request.GET:
        number = positive_int(request.GET['id'], 9223372036854775807)
        item = HomeEvent.objects.filter(pk=number, actor=user.author, at__gte=now - timedelta(minutes=5)).first()
        data['status'] = item.status if item else 'unknown'
    data['lights'] = {b.key: dict(on=b.is_on, brightness=b.brightness,
                                  stale=not engine.demo() and (not b.observed or
                                  b.observed < now - timedelta(seconds=90))) for b in engine.lights()}
    return JsonResponse(data)
