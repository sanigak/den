"""DOC: home_control#requests"""
from datetime import datetime, time, timedelta
from functools import wraps
import re
from zoneinfo import ZoneInfo

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from . import home_colors, home_conditions, home_engine as engine
from .home_debug import trace
from . import home_outputs, home_signals
from .device_identity import CommentIdentity, comment_identity
from .home_drafts import parse_draft
from .models import HomeEvent, HomeListener, HomeRule, HomeScene
from .security import InputError, ensure_capacity, error_response, positive_int


def identity(request):
    if engine.demo():
        return CommentIdentity('Demo', 'demo')
    return comment_identity(request)


def administrator(user):
    return bool(user and (engine.demo() or user.device_id in settings.DEN_HOME_ADMINS))


def admin_only(view):
    @wraps(view)
    def protected(request, *args, **kwargs):
        user = identity(request)
        if not administrator(user):
            return error_response(403, 'Open Den on an approved administrator device over Tailscale.')
        request.home_user = user
        return view(request, *args, **kwargs)
    return protected


def text_field(post, key, maximum=48):
    value = post.get(key, '').strip()
    if not 1 <= len(value) <= maximum or not value.isprintable():
        raise InputError('Enter a valid name or label.')
    return value


def percent(value):
    if value == '0':
        return 0
    return positive_int(value, 100)


# DOC: phone_arrivals#presence
def phone_status(device, current, now):
    if not device or device.scopes != ['presence']:
        return None
    signal = current.signals.get(f'mobile@{device.pk}')
    if (not signal or signal['binding'] != engine.binding()
            or not 0 <= now.timestamp() - signal['seen'] <= 86400):
        return None
    return 'Home' if signal['on'] else 'Away'


def context(request, user):
    current = engine.state()
    now = timezone.now()
    controller = 'Not connected'
    if engine.demo():
        controller = 'Practice'
    elif settings.DEN_HUE_BRIDGE:
        controller = 'Hue Bridge'
    elif settings.DEN_HOME_BLUETOOTH:
        controller = 'Bluetooth'
    elif settings.DEN_HOME_ASSISTANT:
        controller = 'Home Assistant'
    bulbs = engine.lights()
    for bulb in bulbs:
        bulb.stale = not engine.demo() and (not bulb.observed or (
            not settings.DEN_HOME_BLUETOOTH and bulb.observed < now - timedelta(seconds=90)))
    local_listener = HomeListener.objects.filter(node=user.device_id).first()
    return dict(admin=administrator(user), user_device=user.device_id, demo=engine.demo(), controller=controller,
                bridge=bool(settings.DEN_HUE_BRIDGE), color_enabled=bool(settings.DEN_HUE_BRIDGE or engine.demo()),
                bluetooth=bool(settings.DEN_HOME_BLUETOOTH), current=current,
                hold=engine.suspended(current, now), lights=sorted(bulbs, key=lambda b: b.room.casefold()),
                worker_ok=bool(current.worker_seen and current.worker_seen > now - timedelta(seconds=90)),
                personal=local_listener if local_listener and 'presence' in local_listener.scopes else None,
                presence=phone_status(local_listener, current, now),
                scenes=[(key, name) for key, (name, _) in engine.scenes().items()],
                zone=settings.DEN_DISPLAY_TIME_ZONE)


@require_http_methods(['GET', 'HEAD'])
def dashboard(request):
    user = identity(request)
    if not user:
        return render(request, 'control/dashboard.html', {'unverified': True}, status=403)
    data = context(request, user)
    if data['lights'] and data['color_enabled']:
        from .home_lighting import studio
        data.update(studio(engine.lights()))
    if request.session.get('home_receipt'):
        data['receipt'] = HomeEvent.objects.filter(pk=request.session['home_receipt'], actor=user.author,
                                                   at__gte=timezone.now() - timedelta(minutes=5)).first()
    return render(request, 'control/dashboard.html', data)


@require_POST
@transaction.atomic
def control(request):
    user = identity(request)
    if not user:
        return error_response(403)
    action, now = request.POST.get('action'), timezone.now()
    if action in ('pause', 'resume'):
        current = engine.state()
        current.hold_until = now + timedelta(hours=1) if action == 'pause' else None
        current.save()
        if action == 'pause':
            engine.cancel_routines()
        detail = 'One-hour hold started' if action == 'pause' else 'Temporary hold cleared'
        engine.record(user.author, detail)
        messages.success(request, detail)
    elif action == 'presence':
        if request.POST.get('presence') not in ('home', 'away'):
            raise InputError()
        device = HomeListener.objects.filter(node=user.device_id).first()
        if not device or 'presence' not in device.scopes:
            return error_response(403)
        sample(device, {'presence': request.POST['presence']}, now)
        messages.success(request, 'Check-in saved.')
    else:
        key = request.POST.get('key')
        if action == 'scene':
            choice = engine.scenes().get(key)
            if not choice:
                raise InputError('Unknown scene.')
            detail, command = choice
        elif action == 'light':
            target = next((bulb for bulb in engine.lights() if bulb.key == key), None)
            if not target:
                raise InputError('Unknown bulb.')
            level = 0 if request.POST.get('cut') == 'off' else percent(request.POST.get('level'))
            detail, command = f'{target.name} · {level}%', {'levels': {key: level}}
        else:
            raise InputError()
        event = engine.issue(user.author, detail, command, now)
        if event.status == 'busy':
            messages.error(request, 'Light controller busy. Try again in a minute.')
        elif event.status == 'simulated':
            messages.success(request, 'Practice · ' + detail)
        else:
            request.session['home_receipt'] = event.pk
    return redirect('control')


def signal_rows(current):
    rows = []
    for key in engine.controller().get('sensors', {}):
        signal = current.signals.get(key)
        valid = (signal and signal.get('binding') == engine.binding()
                 and 0 <= timezone.now().timestamp() - signal['seen'] < 90)
        value = ('Active' if signal['on'] else 'Inactive') if valid else 'Unavailable'
        rows.append((engine.label(key), value))
    return rows


# DOC: home_control#room-activity
def room_reading(number, current, now, scope='room'):
    key = f'{scope}@{number}'
    signal = current.signals.get(key)
    if not engine.current_signal(key, signal, now):
        return dict(status='unknown', seen=None, time='')
    stamp = datetime.fromtimestamp(signal['seen'], tz=now.tzinfo)
    local = date_format(engine.local(stamp), 'g:i:s a')
    if scope in engine.CAMERA:
        value = signal['value']
        return dict(status=value, seen=signal['seen'], time=local, label=engine.CAMERA[scope][value])
    return dict(status='active' if signal['on'] else 'quiet', seen=signal['seen'], time=local)


# DOC: home_control#camera-readings
def camera_readings(number, scopes, current, now):
    if 'presence' in scopes:
        return {}
    return {field: room_reading(number, current, now, field) for field in engine.CAMERA if field in scopes}


@require_GET
@admin_only
def room_status(request):
    current = engine.state()
    now = timezone.now()
    readings, cameras = {}, {}
    for number, scopes in HomeListener.objects.values_list('pk', 'scopes'):
        if 'room_activity' in scopes:
            readings[str(number)] = room_reading(number, current, now)
        camera = camera_readings(number, scopes, current, now)
        if camera:
            cameras[str(number)] = camera
    data = dict(now=now.timestamp(), readings=readings)
    if cameras:
        data['cameras'] = cameras
    return JsonResponse(data)


@require_http_methods(['GET', 'HEAD'])
@admin_only
def console(request):
    data = context(request, request.home_user)
    triggers, doors = engine.sources()
    scene_lookup = {key: name for key, (name, _) in engine.scenes(routines=True).items()}
    rules = list(HomeRule.objects.order_by('name'))
    for rule in rules:
        rule.description = triggers.get(engine.trigger_value(rule), 'Source unavailable')
        rule.door_name = doors.get(rule.door, 'Source unavailable')
        scene = scene_lookup.get(rule.scene, 'Scene unavailable') if rule.scene else ''
        rule.output = ' · '.join(filter(None, (scene, home_conditions.describe(rule))))
        rule.day_text = ' · '.join(engine.DAY_NAMES[int(day)] for day in rule.days)
        rule.status = engine.MODES[rule.mode] if rule.binding == engine.binding() else 'Review connection'
    listeners = list(HomeListener.objects.order_by('name'))
    for item in listeners:
        item.online = item.seen and item.seen > timezone.now() - timedelta(minutes=3)
        item.presence = phone_status(item, data['current'], timezone.now())
        item.reports = [(engine.SCOPES[key], value) for key, value in item.sample.items()
                        if key != 'presence'] if item.online else []
        item.permissions = [engine.SCOPES[key] for key in item.scopes]
        sound = data['current'].signals.get(f'sound@{item.pk}')
        if sound and sound['binding'] == engine.binding() and 0 <= timezone.now().timestamp() - sound['seen'] < 180:
            item.candidate = datetime.fromtimestamp(sound['seen'], tz=timezone.now().tzinfo)
        if 'room_activity' in item.scopes:
            item.room_reading = room_reading(item.pk, data['current'], timezone.now())
        item.camera = camera_readings(item.pk, item.scopes, data['current'], timezone.now())
    events = HomeEvent.objects.filter(at__gte=timezone.now() - timedelta(days=data['current'].retention))
    data.update(rules=rules, listeners=listeners, scopes=engine.SCOPES.items(), capabilities=home_signals.CHOICES,
                events=events.order_by('-pk')[:50], custom=HomeScene.objects.order_by('name'),
                signals=signal_rows(data['current']), retention_choices=(7, 30, 90))
    return render(request, 'control/admin.html', data)


def remove_listener(item):
    current = engine.state()
    keys = [f'{kind}@{item.pk}' for kind in ('active', 'idle', 'mobile', 'sound', 'room', 'output', *engine.CAMERA)]
    home_outputs.cancel(item.pk)
    for key in keys:
        current.signals.pop(key, None)
    current.save()
    ids = [rule.pk for rule in HomeRule.objects.all() if home_conditions.depends(rule, item.pk)]
    dependent = HomeRule.objects.filter(Q(source__in=keys) | Q(door__in=keys) | Q(pk__in=ids))
    engine.cancel_routines(dependent.values_list('pk', flat=True))
    dependent.update(mode='off')
    item.delete()


# DOC: phone_arrivals#setup
@require_http_methods(['GET', 'HEAD', 'POST'])
def phone_setup(request):
    user = identity(request)
    if not user:
        return error_response(403)
    own = HomeListener.objects.filter(node=user.device_id, scopes=['presence'])
    if request.method == 'POST':
        with transaction.atomic():
            phone = own.first()
            if (not phone or request.POST.get('action') != 'disconnect'
                    or request.POST.getlist('key') != [str(phone.pk)]):
                return error_response(403)
            remove_listener(phone)
            engine.record(user.author, 'Disconnected ' + phone.name)
        messages.success(request, 'Phone disconnected. Remove any arrival and departure automations on this phone.')
        return redirect('control')

    phone = own.first()
    data = dict(phone=phone, user_device=user.device_id, zone=settings.DEN_DISPLAY_TIME_ZONE)
    if phone:
        origin = settings.DEN_PUBLIC_ORIGIN if settings.DEN_ENV == 'production' else ''
        origin = origin or request.build_absolute_uri('/').rstrip('/')
        current = engine.state()
        rules = HomeRule.objects.filter(Q(source=f'mobile@{phone.pk}') | Q(trigger='phone', source='any'),
                                        binding=engine.binding()).exclude(mode='off')
        urls = {action: origin + reverse('control_phone_report', args=[phone.pk, action])
                for action in ('test', 'home', 'away')}
        # Generate an independent CSRF pair for the native client.
        native = HttpRequest()
        token = get_token(native)
        cookie = settings.CSRF_COOKIE_NAME + '=' + native.META['CSRF_COOKIE']
        data.update(origin=origin, urls=urls, headers={'Origin': origin, 'Cookie': cookie, 'X-CSRFToken': token},
                    android='Android' in request.META.get('HTTP_USER_AGENT', ''),
                    presence=phone_status(phone, current, timezone.now()),
                    live=rules.filter(mode='run').exists(), watching=rules.filter(mode='observe').exists(),
                    condition=any(home_conditions.depends(rule, phone.pk) for rule in
                                  HomeRule.objects.filter(mode='run', binding=engine.binding()).exclude(options={})),
                    ios_script=render_to_string('control/phone_ios.txt', {'origin': origin, 'phone': phone}))
    return render(request, 'control/phone.html', data)


# DOC: phone_android
@require_http_methods(['GET', 'HEAD'])
def phone_android(request):
    from .phone_android import bundle
    user = identity(request)
    phone = user and HomeListener.objects.filter(node=user.device_id, scopes=['presence']).first()
    if not phone:
        return error_response(403)
    origin = settings.DEN_PUBLIC_ORIGIN if settings.DEN_ENV == 'production' else request.build_absolute_uri('/').rstrip('/')
    try:
        data = bundle(origin, phone.pk)
    except ValueError:
        return error_response(400, 'Open Den over its Tailscale HTTPS address.')
    response = JsonResponse(data)
    response['Content-Disposition'] = 'attachment; filename="den-arrivals.json"'
    return response


# DOC: phone_arrivals#delivery
@require_POST
@transaction.atomic
def phone_report(request, number, report):
    user = identity(request)
    phone = user and HomeListener.objects.filter(pk=number, node=user.device_id, scopes=['presence']).first()
    if not phone:
        return error_response(403)
    if report not in ('home', 'away', 'test'):
        return error_response(404)
    if (request.META.get('QUERY_STRING') or len(request.body) > 64 or
            (request.body and (request.content_type != 'application/json'
             or not re.fullmatch(rb'[ \t\r\n]*\{[ \t\r\n]*\}[ \t\r\n]*', request.body)))):
        raise InputError('Send an empty request without location data.')
    changed = False
    if report != 'test':
        now = timezone.now()
        changed = phone_status(phone, engine.state(), now) != report.title()
        sample(phone, {'presence': report}, now)
    return JsonResponse({'ok': True, 'report': report, 'changed': changed})


# DOC: home_control#camera-readings
def camera_permissions(post):
    chosen = post.getlist('scopes')
    if (set(post) - {'action', 'key', 'scopes', 'csrfmiddlewaretoken'} or len(post.getlist('key')) != 1
            or set(chosen) - engine.CAMERA.keys() or len(chosen) != len(set(chosen))):
        raise InputError('Choose camera permissions for one PC.')
    item = get_object_or_404(HomeListener, pk=positive_int(post['key'], 9223372036854775807))
    if 'presence' in item.scopes:
        raise InputError('Camera readings require a PC listener.')
    changed = set(item.scopes).intersection(engine.CAMERA) ^ set(chosen)
    if changed:
        item.scopes = [field for field in item.scopes if field not in engine.CAMERA] + chosen
        item.save(update_fields=['scopes'])
        current = engine.state()
        keys = {f'{field}@{item.pk}' for field in changed}
        if keys.intersection(current.signals):
            for key in keys:
                current.signals.pop(key, None)
            current.save(update_fields=['signals'])
        home_signals.disable_dependent(item, changed - set(chosen))
    return 'Camera permissions saved · ' + item.name


@require_POST
@admin_only
@transaction.atomic
def configure(request):
    post = request.POST
    action = post.get('action')
    key = post.get('key')
    if 'capabilities' in post.getlist('action'):
        if request.META.get('QUERY_STRING'):
            raise InputError('Send permissions in the form only.')
        detail = home_signals.permissions(post)
    elif 'camera' in post.getlist('action'):
        if post.getlist('action') != ['camera'] or request.META.get('QUERY_STRING'):
            raise InputError('Choose one camera permission update.')
        detail = camera_permissions(post)
    elif action == 'preferences':
        days = positive_int(post.get('retention'), 90)
        if days not in (7, 30, 90):
            raise InputError('Invalid retention period.')
        current = engine.state()
        current.retention, current.paused = days, post.get('paused') == 'on'
        current.save()
        if current.paused:
            engine.cancel_routines()
        detail = 'Preferences saved · automations ' + ('paused' if current.paused else 'allowed')
    elif action == 'light':
        bulb = next((item for item in engine.lights() if item.key == key), None)
        if not bulb:
            raise InputError('Unknown bulb.')
        bulb.name, bulb.room = text_field(post, 'name'), text_field(post, 'room', 40)
        bulb.save()
        detail = 'Updated ' + bulb.name
    elif action == 'enroll':
        node = text_field(post, 'node', 64)
        scopes = post.getlist('scopes')
        if (not re.fullmatch('[A-Za-z0-9_-]{1,64}', node) or set(scopes) - engine.SCOPES.keys()
                or len(scopes) != len(set(scopes)) or ('presence' in scopes and len(scopes) != 1)):
            raise InputError('Choose either a phone or PC permissions.')
        if HomeListener.objects.filter(node=node).exists():
            raise InputError('Already enrolled. Edit the permissions on the listener.')
        ensure_capacity(HomeListener.objects.all(), 1, 32)
        listener = HomeListener.objects.create(name=text_field(post, 'name'), node=node, scopes=scopes)
        detail = 'Enrolled ' + listener.name
    elif action in ('revoke', 'delete_rule', 'delete_scene'):
        number = positive_int(key, 9223372036854775807)
        if action == 'revoke':
            item = get_object_or_404(HomeListener, pk=number)
            detail = 'Revoked ' + item.name
            remove_listener(item)
        elif action == 'delete_rule':
            item = get_object_or_404(HomeRule, pk=number)
            detail = 'Removed rule · ' + item.name
            engine.cancel_routines([number])
            item.delete()
        else:
            item = get_object_or_404(HomeScene, pk=number)
            if HomeRule.objects.filter(scene=f'custom:{number}').exists():
                raise InputError('Choose another scene for dependent rules first.')
            detail = 'Removed scene · ' + item.name
            item.delete()
    else:
        raise InputError('Unknown action.')
    engine.record(request.home_user.author, detail)
    messages.success(request, detail)
    if action in ('camera', 'capabilities'):
        return redirect(reverse('control_admin') + '#devices')
    return redirect('control_admin')


@require_http_methods(['GET', 'HEAD', 'POST'])
@admin_only
def scene_editor(request, number=None):
    scene = get_object_or_404(HomeScene, pk=number) if number else HomeScene()
    data = context(request, request.home_user)
    data['colors'] = home_colors.COLORS.items()
    if request.method == 'POST':
        with transaction.atomic():
            if number:
                scene = get_object_or_404(HomeScene, pk=number)
            else:
                ensure_capacity(HomeScene.objects.all(), 1, 24)
            name = text_field(request.POST, 'name')
            if any(name.casefold() == title.casefold() for key, (title, _) in engine.scenes().items()
                   if key != f'custom:{number}') or HomeScene.objects.exclude(pk=number).filter(name=name).exists():
                raise InputError('That scene name is already in use.')
            levels = {k: percent(request.POST['level_' + k]) for k in engine.light_keys()
                      if request.POST.get('level_' + k, '') != ''}
            scene.levels = engine.requested_levels({'levels': levels})
            if data['color_enabled']:
                for key, level in levels.items():
                    tone = request.POST.get('color_' + key)
                    if level and tone:
                        scene.levels[key] = dict(level=level, color=str(home_colors.color_value(tone)))
            scene.name, scene.binding = name, engine.binding()
            scene.save()
            if number:
                dependent = HomeRule.objects.filter(scene=f'custom:{number}')
                engine.cancel_routines(dependent.values_list('pk', flat=True))
            engine.record(request.home_user.author, 'Saved scene · ' + name)
        messages.success(request, 'Scene saved.')
        return redirect('control_admin')
    initial = scene.levels if scene.pk else {}
    if not number and data['color_enabled'] and 'target' in request.GET:
        from .home_lighting import color_map, target
        _, keys = target(request.GET)
        level = positive_int(request.GET.get('level'), 100)
        initial = {key: dict(level=level, color=color) for key, color in color_map(request.GET, keys).items()}
    for light in data['lights']:
        saved = initial.get(light.key, '')
        light.level = saved['level'] if isinstance(saved, dict) else saved
        light.color = saved['color'] if isinstance(saved, dict) else ''
        light.other_color = light.color and light.color not in home_colors.COLORS
    return render(request, 'control/scene.html', {**data, 'scene': scene})


# DOC: home_conditions#editor
class ConditionField(forms.MultipleChoiceField):
    def to_python(self, value):
        return [item for item in super().to_python(value) if item]


class RuleForm(forms.Form):
    name = forms.CharField(label='Routine name', max_length=48, strip=True)
    trigger = forms.ChoiceField(label='Trigger')
    door = forms.ChoiceField(label='Door signal', required=False)
    days = forms.MultipleChoiceField(choices=list(enumerate(engine.DAY_NAMES)), widget=forms.CheckboxSelectMultiple)
    start = forms.TimeField(label='Start time', input_formats=['%H:%M'],
                            widget=forms.TimeInput(format='%H:%M', attrs={'type': 'time'}))
    end = forms.TimeField(label='End time', input_formats=['%H:%M'], required=False,
                          widget=forms.TimeInput(format='%H:%M', attrs={'type': 'time'}))
    conditions = ConditionField(required=False)
    scene = forms.ChoiceField(label='Lighting scene', required=False)
    fade = forms.TypedChoiceField(label='Fade duration', required=False, coerce=int, empty_value=None)
    speaker = forms.TypedChoiceField(label='Play a chime on', required=False, coerce=int, empty_value=None)
    chime = forms.ChoiceField(label='Chime', required=False)
    channel = forms.ChoiceField(label='Channel', required=False,
                                choices=[('', 'Full output'), *home_conditions.CHANNELS.items()])
    tv = forms.TypedChoiceField(label='Den TV player', required=False, coerce=int, empty_value=None)
    mode = forms.ChoiceField(label='Mode', choices=engine.MODES.items())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        triggers, doors = engine.sources()
        self.fields['trigger'].choices = triggers.items()
        self.fields['door'].choices = [('', 'Choose a door'), *doors.items()]
        scenes = engine.scenes(routines=True)
        self.fields['scene'].choices = [('', 'Leave lights alone')] + [
            (key, name) for key, (name, _) in scenes.items()]
        devices = list(HomeListener.objects.order_by('name', 'pk'))
        self.groups = home_conditions.editor_choices(devices)
        self.fields['conditions'].choices = self.groups
        self.has_context = any('context_rules' not in d.scopes and home_conditions.CONTEXT.intersection(d.scopes)
                               for d in devices)
        self.can_fade = bool(engine.demo() or settings.DEN_HUE_BRIDGE)
        self.fields['fade'].choices = [('', 'Default transition')] + [
            (n, f'{n} second' if n == 1 else f'{n} seconds') for n in range(1, 31)]
        self.fields['chime'].choices = [('', 'Choose a chime'), *home_conditions.CHIMES.items()]
        for field, scope, none in [('speaker', 'speaker', 'No chime'), ('tv', 'tv_output', 'No TV action')]:
            self.fields[field].choices = [('', none)] + [
                (d.pk, d.name) for d in devices if home_conditions.usable(d, scope)]
        self.has_speaker = len(self.fields['speaker'].choices) > 1
        self.has_tv = len(self.fields['tv'].choices) > 1
        selected = self['conditions'].value() or []
        allowed = {value for _, choices in self.groups for value, _ in choices}
        self.rows = [(item, bool(item and item not in allowed)) for item in selected[:home_conditions.LIMIT]]
        self.rows += [('', False)] * (home_conditions.LIMIT - len(self.rows))
        self.has_conditions = bool(selected)
        self.unavailable = any(self.initial.get(name) and not self.fields[name].valid_value(self.initial[name])
                               for name in ('scene', 'tv', 'speaker')) or any(missing for _, missing in self.rows)
        for name, field in self.fields.items():
            if name != 'days':
                field.widget.attrs['class'] = 'form-control'

    def clean(self):
        data = super().clean()
        if hasattr(self.data, 'getlist') and any(
                len(self.data.getlist(name)) > 1 for name in self.fields if name not in ('days', 'conditions')):
            raise forms.ValidationError('Choose one value per setting.')
        trigger = data.get('trigger', '')
        if trigger.startswith('arrival:') and not data.get('door'):
            self.add_error('door', 'Select the door that confirms this arrival.')
        if (trigger.startswith('arrival:') and data.get('door', '').startswith('sound@')
                and data.get('mode') == 'run'):
            self.add_error('mode', 'Possible door sounds support Watch only or Disabled.')
        if trigger != 'clock' and (not data.get('end') or data.get('start', time.min) >= data['end']):
            self.add_error('end', 'Choose a later time on the same day.')
        if not data.get('name', '').isprintable():
            self.add_error('name', 'Use a printable routine name.')
        if not self.errors:
            options = {key: data[key] for key in home_conditions.OPTION_KEYS if data[key]}
            try:
                home_conditions.options_for(data['scene'], options)
            except InputError as exc:
                raise forms.ValidationError(str(exc)) from None
            data['options'] = options
        return data


@require_http_methods(['GET', 'HEAD', 'POST'])
@admin_only
def rule_editor(request, number=None):
    rule = get_object_or_404(HomeRule, pk=number) if number else HomeRule()
    initial = dict(name='Welcome home', trigger='arrival:phone' if engine.demo() else 'clock',
                   days=list('01234'), start='16:00', end='20:00', scene='welcome', mode='observe',
                   door='door' if engine.demo() else '')
    if rule.pk:
        initial = dict(name=rule.name, trigger=engine.trigger_value(rule), days=rule.days, start=rule.start,
                       end=rule.end, scene=rule.scene, mode=rule.mode, door=rule.door)
        if isinstance(rule.options, dict):
            initial.update({key: rule.options[key] for key in home_conditions.OPTION_KEYS
                            if key in rule.options})
    draft = not number and request.method == 'POST' and 'draft' in request.POST
    draft_error = ''
    if draft:
        try:
            choices = {key: name for key, (name, _) in engine.scenes(routines=True).items()}
            initial = parse_draft(request.POST['draft'], engine.sources()[0], choices)
        except ValueError as exc:
            draft_error = str(exc)
    form = RuleForm(request.POST if request.method == 'POST' and not draft else None, initial=initial)
    if form.is_valid():
        values = form.cleaned_data
        with transaction.atomic():
            if number:
                rule = get_object_or_404(HomeRule, pk=number)
            else:
                ensure_capacity(HomeRule.objects.all(), 1, 32)
            try:
                home_conditions.options_for(values['scene'], values['options'])
            except InputError as exc:
                form.add_error(None, str(exc))
            if HomeRule.objects.exclude(pk=number).filter(name__iexact=values['name']).exists():
                form.add_error('name', 'Choose a different routine name.')
            if not form.errors:
                rule.trigger, _, rule.source = values['trigger'].partition(':')
                rule.door = values['door'] if rule.trigger == 'arrival' else ''
                rule.end = None if rule.trigger == 'clock' else values['end']
                rule.days = sorted(set(values['days']))
                rule.name, rule.start = values['name'], values['start']
                rule.scene, rule.mode = values['scene'], values['mode']
                rule.options = values['options']
                rule.modified, rule.binding = timezone.now(), engine.binding()
                if number:
                    engine.cancel_routines([number])
                rule.save()
                engine.record(request.home_user.author, 'Saved routine · ' + rule.name)
                messages.success(request, 'Routine saved · ' + engine.MODES[rule.mode])
                return redirect('control_admin')
    return render(request, 'control/rule.html', {'form': form, 'rule': rule, 'demo': engine.demo(),
                                                'draft': draft, 'draft_error': draft_error,
                                                'zone': settings.DEN_DISPLAY_TIME_ZONE})


@require_http_methods(['GET', 'HEAD'])
@admin_only
def simulate(request, number):
    rule = get_object_or_404(HomeRule, pk=number)
    today = engine.local(timezone.now())
    day = today.date() + timedelta(days=(int(rule.days[0]) - today.weekday()) % 7)
    at = datetime.combine(day, rule.start)
    if at <= today.replace(tzinfo=None):
        at += timedelta(days=7)
    value = request.GET.get('when', at.strftime('%Y-%m-%dT%H:%M'))
    try:
        now = datetime.strptime(value, '%Y-%m-%dT%H:%M').replace(tzinfo=ZoneInfo(settings.DEN_DISPLAY_TIME_ZONE))
        if not 1900 <= now.year <= 2100:
            raise ValueError
        gap = int(request.GET.get('gap', '0'))
        if not -600 <= gap <= 600:
            raise ValueError
    except ValueError:
        raise InputError('Enter a valid local time and a delay within ten minutes.') from None
    scenario = request.GET.get('case', 'both')
    if scenario not in ('both', 'phone', 'door'):
        raise InputError('Choose a supported scenario.')
    overrides, rows, actions = home_conditions.simulation(rule, request.GET)
    signals = {}
    if scenario != 'door':
        signals[rule.source] = {'on': True, 'rise': now.timestamp() - max(0, gap)}
    if rule.door and scenario != 'phone':
        signals[rule.door] = {'on': True, 'rise': now.timestamp() - max(0, -gap)}
    rule.modified = now - timedelta(minutes=11)
    current = engine.state()
    result = engine.decision(rule, current, now, signals, overrides=overrides)
    scene = engine.scenes(routines=True).get(rule.scene)
    if scene:
        actions.insert(0, scene[0])
    if rule.scene and not scene:
        actions.insert(0, 'Scene unavailable')
    schedule = engine.matches_time(rule, now)
    sources, doors = engine.sources()
    trigger = sources.get(engine.trigger_value(rule))
    if not trigger or (rule.trigger == 'arrival' and rule.door not in doors):
        trigger = 'Trigger unavailable'
        if result == 'Match':
            result = trigger
    elif rule.trigger == 'arrival':
        if scenario != 'both':
            trigger = 'Missing the phone arrival' if scenario == 'door' else 'Missing the door signal'
        elif abs(gap) > 120:
            trigger = 'The two signals are more than two minutes apart'
        elif not engine.matches_time(rule, now - timedelta(seconds=abs(gap))):
            trigger = 'The first signal falls outside the schedule'
        else:
            trigger += f' · {abs(gap)} seconds apart'
    elif rule.trigger != 'clock' and not signals:
        trigger = 'Missing the trigger signal'
    if result == 'Match':
        prefix = 'Would record a match for ' if rule.mode == 'observe' else 'Would run '
        result = 'Scene unavailable' if rule.scene and not scene else prefix + ' · '.join(actions)
    return render(request, 'control/simulate.html', dict(rule=rule, result=result, value=value, gap=gap,
                  sound=engine.sound_rule(rule), rows=rows, actions=actions, schedule=schedule, trigger=trigger,
                  scenario=scenario, zone=settings.DEN_DISPLAY_TIME_ZONE))


def sample(device, data, now):
    trace('listener.receive', listener=device.pk, count=len(data))
    if (set(data) - set(device.scopes) or
            set(data) - home_signals.PC - {'presence', 'room_activity', 'door_candidate', *engine.CAMERA}):
        trace('listener.reject', listener=device.pk, result='denied')
        raise InputError('This signal is not enabled.')
    if engine.CAMERA.keys() & data.keys():
        if 'presence' in device.scopes or set(data) - engine.CAMERA.keys():
            raise InputError('Send camera readings separately.')
        if any(value not in engine.CAMERA[field] for field, value in data.items()):
            raise InputError('Unknown camera reading.')
        engine.ingest({f'{field}@{device.pk}': value for field, value in data.items()}, now,
                      updates=home_signals.changes(device, data, now))
        return
    if 'room_activity' in data:
        if len(data) != 1 or data['room_activity'] not in ('active', 'quiet') or 'presence' in device.scopes:
            raise InputError('Expected one room activity reading.')
        engine.ingest({f'room@{device.pk}': data['room_activity'] == 'active'}, now,
                      updates=home_signals.changes(device, data, now))
        return
    if 'door_candidate' in data:
        if data != {'door_candidate': '1'} or 'presence' in device.scopes:
            raise InputError('Expected a single door candidate.')
        engine.ingest({f'sound@{device.pk}': True}, now)
        return
    for key in set(data) - {'battery', 'disk_free'}:
        if data[key] not in home_conditions.STATES[key][1]:
            raise InputError('Unknown signal value.')
    for key in ('battery', 'disk_free'):
        if key in data:
            data[key] = percent(data[key])
    updates = home_signals.changes(device, data, now)
    device.sample, device.seen = data, now
    device.save()
    if 'presence' in device.scopes:
        if 'presence' not in data:
            raise InputError('Expected a phone check-in.')
        engine.ingest({f'mobile@{device.pk}': data['presence'] == 'home'}, now, updates=updates)
    elif 'activity' in device.scopes:
        activity = data.get('activity')
        engine.ingest({f'{kind}@{device.pk}': activity == kind if activity else None
                       for kind in ('active', 'idle')}, now, updates=updates)
    elif updates:
        engine.ingest({}, now, updates=updates)


@require_http_methods(['GET', 'POST'])
@transaction.atomic
def listener(request):
    user = identity(request)
    device = user and HomeListener.objects.filter(node=user.device_id).first()
    if not device:
        return error_response(403)
    if request.method == 'GET':
        return JsonResponse({'csrfToken': get_token(request)})
    if request.content_type not in ('application/x-www-form-urlencoded', 'multipart/form-data'):
        raise InputError('Expected a form report.')
    if request.FILES or any(len(v) != 1 for _, v in request.POST.lists()):
        raise InputError('Repeated signal.')
    data = request.POST.dict()
    data.pop('csrfmiddlewaretoken', None)
    display = {'room_activity', *engine.CAMERA}
    if request.META.get('QUERY_STRING') and (display.intersection(data) or display.intersection(request.GET)):
        raise InputError('Send display readings in the form only.')
    sample(device, data, timezone.now())
    return HttpResponse(status=204)


@require_http_methods(['GET', 'POST'])
def hue(request):
    user = identity(request)
    radio = settings.DEN_HOME_BLUETOOTH
    if not radio or not user or user.device_id != radio['node']:
        return error_response(403)
    if request.method == 'GET':
        return JsonResponse({'csrfToken': get_token(request)})
    action = request.POST.get('action')
    now = timezone.now()
    if action == 'poll':
        event = engine.claim(now)
        if event:
            return JsonResponse({'id': event.pk, 'levels': engine.requested_levels(event.command),
                                 'ttl': min(60, max(1, int(60 - (now - event.at).total_seconds())))})
    elif action == 'ack' and request.POST.get('result') in ('sent', 'failed', 'partial'):
        number = positive_int(request.POST.get('id'), 9223372036854775807)
        if not engine.complete(number, request.POST['result'], now):
            return error_response(404)
    else:
        raise InputError('Unknown controller action.')
    return HttpResponse(status=204)
