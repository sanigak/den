"""DOC: home_discovery#selection"""
from hashlib import sha256
import re

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from . import home_engine as engine
from .home_assistant import HomeAssistantError
from .home_control import admin_only
from .hue_bridge import HueBridge
from .models import HomeEvent, HomeHueLight, HomeLight, HomeScene
from .security import InputError, error_response


LIMIT = 32
CHOICE = re.compile('hue_[0-9a-f]{28}')
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)


def _choice(identifier):
    value = f'{engine.binding()}:{identifier}'
    return 'hue_' + sha256(value.encode()).hexdigest()[:28]


def extra_lights():
    if not settings.DEN_HUE_BRIDGE:
        return {}
    entries = HomeHueLight.objects.filter(binding=engine.binding())
    return dict(entries.order_by('key').values_list('key', 'identifier'))


def _label(value, size):
    text = value.replace(settings.DEN_HUE_BRIDGE['key'], '[hidden]')
    return UUID.sub('[hidden]', text)[:size].strip()


def _scan():
    rows = HueBridge(settings.DEN_HUE_BRIDGE).discover_lights()
    return {row['id']: dict(name=_label(row['name'], 48), room=_label(row['room'], 40),
                            connected=row['connected']) for row in rows}


def _groups(catalog):
    fixed = settings.DEN_HUE_BRIDGE.get('lights', {})
    selected = {**fixed, **extra_lights()}
    labels = {item.key: item for item in HomeLight.objects.filter(key__in=selected)}
    active, available = [], []
    for key, identifier in selected.items():
        row = catalog.get(identifier, {})
        item = labels.get(key)
        active.append(dict(key=key, name=item.name if item else row.get('name', engine.label(key)),
                           room=item.room if item else row.get('room', 'Unassigned'),
                           removable=key not in fixed, connected=row.get('connected')))
    for identifier, row in catalog.items():
        if identifier not in selected.values():
            available.append(dict(row, key=_choice(identifier)))
    for items in (active, available):
        items.sort(key=lambda row: (not row['connected'], row['room'].casefold(), row['name'].casefold()))
    return dict(active=active, available=available, limit=LIMIT)


@transaction.atomic
def _add(key, catalog, actor):
    fixed = settings.DEN_HUE_BRIDGE.get('lights', {})
    selected = {**fixed, **extra_lights()}
    if len(selected) >= LIMIT:
        raise InputError('Den already has 32 lights. Remove a light first.')
    identifier = next((item for item in catalog if _choice(item) == key), None)
    if (not identifier or not catalog[identifier]['connected'] or identifier in selected.values()
            or key in selected or HomeLight.objects.filter(key=key).exists()):
        raise InputError('Choose an available light from the latest Bridge list.')
    row = catalog[identifier]
    HomeHueLight.objects.create(key=key, identifier=identifier, binding=engine.binding())
    HomeLight.objects.create(key=key, name=row['name'], room=row['room'])
    detail = 'Added to Den · ' + row['name']
    engine.record(actor, detail)
    return detail


@transaction.atomic
def _remove(key, actor):
    saved = HomeHueLight.objects.filter(key=key, binding=engine.binding()).first()
    if not saved or key in settings.DEN_HUE_BRIDGE.get('lights', {}):
        raise InputError('Choose a light added through Den Admin.')
    if HomeScene.objects.filter(binding=saved.binding, levels__has_key=key).exists():
        raise InputError('Remove this light from its saved scenes first.')
    if HomeEvent.objects.filter(status__in=['queued', 'sending']).exists():
        raise InputError('Wait for the current lighting commands to finish first.')
    light = HomeLight.objects.filter(key=key).first()
    detail = 'Removed from Den · ' + (light.name if light else 'Hue light')
    if light:
        light.delete()
    saved.delete()
    engine.record(actor, detail)
    return detail


@require_http_methods(['GET', 'HEAD', 'POST'])
@admin_only
def discovery(request):
    if settings.DEN_ENV != 'production' or not settings.DEN_HUE_BRIDGE:
        return error_response(404)
    if request.method == 'POST':
        action, key = request.POST.get('action'), request.POST.get('key', '')
        if (action not in ('add', 'remove') or not CHOICE.fullmatch(key)
                or request.POST.getlist('action') != [action] or request.POST.getlist('key') != [key]):
            raise InputError('Select one light.')
        if action == 'add':
            try:
                catalog = _scan()
            except HomeAssistantError:
                return error_response(503, 'Could not reach the Hue Bridge. Try adding the light again later.')
            detail = _add(key, catalog, request.home_user.author)
        else:
            detail = _remove(key, request.home_user.author)
        messages.success(request, detail)
        return redirect('control_discovery')
    try:
        catalog = _scan()
    except HomeAssistantError:
        return render(request, 'control/discovery.html', {**_groups({}), 'offline': True}, status=503)
    return render(request, 'control/discovery.html', _groups(catalog))
