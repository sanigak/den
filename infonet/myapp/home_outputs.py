"""DOC: home_outputs#delivery"""
from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from . import home_conditions, home_engine as engine
from .home_debug import trace
from .models import HomeDevice, HomeEvent, HomeListener
from .security import InputError, error_response, positive_int


OUTPUTS = {'speaker': 'Play a chime', 'tv_output': 'Resume Den TV'}
PENDING = ('pending', 'claimed')


def _readiness(device, now, current):
    key = f'output@{device.pk}'
    value = current.signals.get(key)
    if not engine.current_signal(key, value, now):
        return set(), False
    enabled = set(value['enabled']).intersection(device.scopes, OUTPUTS)
    return enabled, 'speaker' in enabled and value.get('stereo') is True


def live(device, now, current):
    return _readiness(device, now, current)[0]


def _valid_channel(output, channel):
    return output == 'speaker' and isinstance(channel, str) and channel in home_conditions.CHANNELS


def expire(now):
    jobs = HomeEvent.objects.filter(status__in=PENDING)
    count = jobs.exclude(binding=engine.binding()).update(status='cancelled', command={})
    count += jobs.exclude(at__range=(now - timedelta(seconds=25), now)).update(status='expired', command={})
    if count:
        trace('output.expire', count=count)


def cancel(number, scopes=OUTPUTS):
    count = HomeEvent.objects.filter(status__in=PENDING, command__listener=number,
                                      command__output__in=list(scopes)).update(status='cancelled', command={})
    trace('output.cancel', listener=number, count=count)


@transaction.atomic
def queue(device, output, cue, actor, now, rule=None, *, channel=None):
    if (output not in OUTPUTS or output not in device.scopes or 'presence' in device.scopes
            or channel is not None and not _valid_channel(output, channel)
            or cue not in (home_conditions.CHIMES if output == 'speaker' else ('resume',))):
        raise InputError('Choose an enabled PC and a supported action.')
    expire(now)
    label = home_conditions.CHIMES[cue] + ' chime' if output == 'speaker' else 'Resume Den TV'
    detail = f'{label} · {device.name}'
    if channel:
        detail += ' · ' + home_conditions.CHANNELS[channel]
    command = {}
    enabled, stereo = _readiness(device, now, engine.state())
    if engine.demo():
        status = 'simulated'
    elif output not in enabled:
        status, detail = 'skipped', detail + ' · Output offline'
    elif channel and not stereo:
        status, detail = 'skipped', detail + ' · Stereo unavailable'
    elif HomeEvent.objects.filter(status__in=PENDING).count() >= 8:
        status = 'busy'
    else:
        status = 'pending'
        command = dict(listener=device.pk, output=output, cue=cue, **engine.delivery_context(rule))
        if channel:
            command['channel'] = channel
    event = engine.record(actor, detail, status, command, now)
    trace('output.queue', listener=device.pk, rule=rule.pk if rule else None,
          event=event.pk, result=status, scope=output)
    return event


def queue_rule(rule, now):
    accepted = False
    for field, output in [('speaker', 'speaker'), ('tv', 'tv_output')]:
        if field in rule.options:
            device = HomeListener.objects.get(pk=rule.options[field])
            cue = rule.options['chime'] if field == 'speaker' else 'resume'
            channel = rule.options.get('channel') if field == 'speaker' else None
            event = queue(device, output, cue, rule.name, now, rule, channel=channel)
            accepted |= event.status in ('simulated', 'pending')
    return accepted


def poll(device, enabled, now, *, stereo=False):
    current = engine.state()
    key = f'output@{device.pk}'
    previous, was_stereo = _readiness(device, now, current)
    current.signals[key] = dict(seen=now.timestamp(), binding=engine.binding(), enabled=sorted(enabled), stereo=stereo)
    current.save()
    trace('output.poll', listener=device.pk, count=len(enabled), changed=previous != enabled or was_stereo != stereo)
    jobs = HomeEvent.objects.filter(status='pending', command__listener=device.pk).order_by('pk')
    for job in jobs:
        output = job.command['output']
        directional = 'channel' in job.command
        if (output not in enabled or output not in previous
                or directional and not (stereo and was_stereo and _valid_channel(output, job.command['channel']))
                or not engine.authorized(job, now)):
            job.status, job.command = 'cancelled', {}
            job.save(update_fields=['status', 'command'])
            trace('output.cancel', event=job.pk, listener=device.pk, scope=output)
            continue
        job.status = 'claimed'
        job.save(update_fields=['status'])
        trace('output.claim', event=job.pk, listener=device.pk, scope=output,
              age_ms=int((now - job.at).total_seconds() * 1000))
        command = dict(event=job.pk, output=output, cue=job.command['cue'])
        if directional:
            command['channel'] = job.command['channel']
        return command
    return None


def ack(device, number, result, now):
    job = HomeEvent.objects.filter(pk=number, status='claimed', command__listener=device.pk).first()
    output = job.command['output'] if job else None
    if output not in device.scopes or result not in ('failed', 'played' if output == 'speaker' else 'resumed'):
        trace('output.reject', listener=device.pk, result='invalid')
        raise InputError('No matching output request.')
    job.status, job.command = result, {}
    job.save(update_fields=['status', 'command'])
    trace('output.ack', event=number, listener=device.pk, result=result, scope=output,
          age_ms=round((now - job.at).total_seconds() * 1000))


@require_http_methods(['GET', 'POST'])
@transaction.atomic
def receiver(request):
    from .home_control import identity
    user = identity(request)
    device = user and HomeListener.objects.filter(node=user.device_id).first()
    scopes = set(device.scopes).intersection(OUTPUTS) if device else set()
    if not scopes or 'presence' in device.scopes:
        trace('output.reject', result='denied')
        return error_response(403)
    if request.META.get('QUERY_STRING'):
        raise InputError('Send output data in the form only.')
    if request.method == 'GET':
        return JsonResponse({'csrfToken': get_token(request), 'scopes': sorted(scopes)})
    if request.content_type != 'application/x-www-form-urlencoded' or any(
            len(v) != 1 for _, v in request.POST.lists()):
        raise InputError('Expected one output report.')
    data = request.POST.dict()
    data.pop('csrfmiddlewaretoken', None)
    action = data.pop('action', None)
    now = timezone.now()
    expire(now)
    if action == 'poll' and data and set(data.values()) == {'1'}:
        stereo = data.pop('stereo', None) == '1'
        if set(data) <= scopes and (not stereo or 'speaker' in data):
            return JsonResponse({'ok': True, 'command': poll(device, set(data), now, stereo=stereo)})
    if action == 'ack' and set(data) == {'event', 'result'}:
        ack(device, positive_int(data['event'], 9223372036854775807), data['result'], now)
        return JsonResponse({'ok': True})
    trace('output.reject', listener=device.pk, result='invalid')
    raise InputError('Choose an authorized output or acknowledge one action.')


@require_http_methods(['GET', 'POST'])
@transaction.atomic
def outputs(request):
    if request.method == 'POST':
        post = request.POST
        if (set(post) - {'key', 'output', 'cue', 'channel', 'csrfmiddlewaretoken'}
                or 'channel' in post and post.get('output') != 'speaker'
                or any(len(v) != 1 for _, v in post.lists())):
            raise InputError('Choose one test.')
        device = get_object_or_404(HomeListener, pk=positive_int(post.get('key'), 9223372036854775807))
        event = queue(device, post.get('output'), post.get('cue'), request.home_user.author, timezone.now(),
                      channel=post.get('channel') or None)
        messages.info(request, f'{event.detail} · {event.status}')
        return redirect('control_outputs')
    now, current = timezone.now(), engine.state()
    devices = []
    speakers = {}
    for item in HomeDevice.objects.filter(kind='speaker', listener__isnull=False).order_by('channel'):
        speakers.setdefault(item.listener_id, []).append(item)
    for device in HomeListener.objects.order_by('name'):
        if 'presence' not in device.scopes:
            device.live, device.stereo = _readiness(device, now, current)
            device.speakers = speakers.get(device.pk, [])
            devices.append(device)
    return render(request, 'control/outputs.html', dict(devices=devices, chimes=home_conditions.CHIMES.items(),
                                                        channels=home_conditions.CHANNELS.items(), demo=engine.demo()))


@require_GET
def checks(request):
    from .home_control import phone_status, camera_readings, room_reading
    now, current = timezone.now(), engine.state()
    phones, pcs = [], []
    for item in HomeListener.objects.order_by('name'):
        if 'presence' in item.scopes:
            item.presence = phone_status(item, current, now)
            item.receipt = engine.local(item.seen).strftime('%b %d, %I:%M %p') if item.seen else ''
            phones.append(item)
        else:
            item.online = item.seen and 0 <= (now - item.seen).total_seconds() < 180
            item.camera = camera_readings(item.pk, item.scopes, current, now)
            item.room = room_reading(item.pk, current, now)
            item.outputs = [OUTPUTS[key] for key in sorted(live(item, now, current))]
            pcs.append(item)
    return render(request, 'control/checks.html', dict(phones=phones, pcs=pcs))
