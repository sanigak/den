"""DOC: home_control#worker"""
from datetime import timedelta
import logging
import threading
import time

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from .home_assistant import HomeAssistant, HomeAssistantError
from . import home_colors, home_engine as engine
from .home_debug import span, trace
from .models import HomeEvent, HomeListener


def bridge_client():
    from .hue_bridge import HueBridge
    return HueBridge(engine.bridge_config())


def dispatch(client, stop=None):
    event = engine.claim(timezone.now())
    if not event:
        return
    command = event.command
    sent = 0
    try:
        if client is None:
            client = bridge_client()
        if 'effect' in command:
            from .home_playback import play

            def cancelled():
                if (stop and stop.is_set()) or (timezone.now() - event.at).total_seconds() > 50:
                    return True
                return not HomeEvent.objects.filter(pk=event.pk, status='sending').exclude(
                    command__has_key='stop').exists()

            keys = command['keys']
            frames = home_colors.pattern(command['effect'], len(keys))
            result = play(client, keys, frames, cancelled)
        elif 'preset' in command:
            client.activate_scene(command['preset'])
            result = 'sent'
        else:
            levels = engine.requested_levels(command)
            turn_off = settings.DEN_HUE_BRIDGE and not any(levels.values())
            for index, (key, level) in enumerate(levels.items()):
                trace('light.send', event=event.pk, index=index, targets=len(levels))
                if (timezone.now() - event.at).total_seconds() > 55:
                    raise HomeAssistantError()
                if index and settings.DEN_HUE_BRIDGE:
                    time.sleep(.125)
                if 'fade' in command:
                    from .home_playback import apply
                    duration = command['fade'] * 1000
                    if not settings.DEN_HUE_BRIDGE or type(duration) is not int or not 1000 <= duration <= 30000:
                        raise HomeAssistantError()
                    if level:
                        color = command.get('colors', {}).get(key)
                        apply(client, key, home_colors.color_value(color) if color else None, level, duration)
                    else:
                        client.set_look(key, on=False, brightness=1, duration=duration)
                elif turn_off:
                    try:
                        client.set_light(key, False, None)
                    except HomeAssistantError as exc:
                        trace('light.error', event=event.pk, index=index, error=exc)
                        continue
                elif key in command.get('colors', {}):
                    from .home_playback import apply
                    apply(client, key, home_colors.color_value(command['colors'][key]), level, 400)
                else:
                    client.set_light(key, bool(level), level or None)
                sent += 1
            result = 'sent' if sent == len(levels) else 'partial' if sent else 'failed'
    except (HomeAssistantError, ValueError) as exc:
        trace('light.error', event=event.pk, count=sent, error=exc)
        result = 'partial' if sent else 'failed'
    engine.complete(event.pk, result, timezone.now())


def read_inputs(client):
    samples = {}
    for key in client.sensors:
        try:
            samples[key] = client.read_sensor(key)
        except HomeAssistantError as exc:
            trace('signal.drop', scope='sensor', error=exc)
            samples[key] = None
    return samples


def refresh_lights(client):
    for key in client.lights:
        try:
            values = client.read_light(key)
        except HomeAssistantError as exc:
            trace('light.error', error=exc)
            continue
        with transaction.atomic():
            engine.update_light(key, values['on'], values['brightness'], timezone.now())


@transaction.atomic
def clean(now):
    engine.expire(now)
    engine.prune(now)
    HomeListener.objects.filter(seen__lt=now - timedelta(minutes=3)).exclude(sample={}).update(sample={})


def periodic(stop, callback, seconds):
    while not stop.is_set():
        close_old_connections()
        with span():
            start = time.monotonic()
            try:
                callback()
            except Exception as exc:
                trace('worker.error', error=exc)
                logging.getLogger('den.audit').error('home_worker_cycle_failed')
                stop.wait(5)
            finally:
                if seconds >= 15:
                    trace('worker.finish', elapsed_ms=round((time.monotonic() - start) * 1000))
                close_old_connections()
        stop.wait(seconds)


def cycle():
    now = timezone.now()
    clean(now)
    engine.ingest({}, now, clock=True)


def run(stop):
    delivery = None
    pending = HomeEvent.objects.filter(status__in=['sending', 'queued', 'pending', 'claimed'])
    trace('worker.recover', count=pending.update(status='cancelled', command={}))
    if settings.DEN_HOME_ASSISTANT or settings.DEN_HUE_BRIDGE:
        if settings.DEN_HUE_BRIDGE:
            from .hue_bridge import HueBridge
            client = HueBridge(settings.DEN_HUE_BRIDGE)
        else:
            client = HomeAssistant(settings.DEN_HOME_ASSISTANT)

        changed = threading.Event()

        def deliver():
            if HomeEvent.objects.filter(status='queued').exists():
                dispatch(None if settings.DEN_HUE_BRIDGE else client, stop)
                changed.set()

        def observe_lights():
            changed.clear()
            refresh_lights(bridge_client() if settings.DEN_HUE_BRIDGE else client)
            for _ in range(30):
                if stop.is_set() or changed.wait(1):
                    break

        def observe():
            engine.ingest(read_inputs(client), timezone.now())

        functions = [('delivery', deliver, 1), ('lighting', observe_lights, 1)]
        if client.sensors:
            engine.ingest(dict.fromkeys(client.sensors), timezone.now())
            functions.append(('sensors', observe, 3))
        for name, callback, delay in functions:
            thread = threading.Thread(target=periodic, args=(stop, callback, delay),
                                      name='Den ' + name, daemon=True)
            if name == 'delivery':
                delivery = thread
            thread.start()
    periodic(stop, cycle, 15)
    if delivery:
        delivery.join(timeout=8)
