"""DOC: home_debug#diagnostics"""
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import secrets
from threading import Lock
from time import monotonic

from django.shortcuts import render
from django.views.decorators.http import require_GET


_log = logging.getLogger('den.home')
_log.propagate = False
_recent = deque(maxlen=2000)
_guard = Lock()
_context = ContextVar('den_trace', default=None)
_numbers = set('listener rule event index count age_ms elapsed_ms line status targets dropped seconds'.split())
_flags = set('simulated changed clock rising fresh restart post allowed'.split())
_labels = {
    'scope': set(('presence ambient_light desk_occupancy room_activity gaming fullscreen display audio den_tv '
                  'activity power battery disk_free door_candidate speaker tv_output context_rules sensor_history '
                  'active idle sound room mobile output sensor light').split()),
    'result': set(('match mismatch missing stale invalid skipped rejected ok unavailable unknown stale offline '
                   'pending claimed played resumed failed expired cancelled sent partial simulated queued sending '
                   'reported observed saved busy paused off disabled watch run observe already outside waiting '
                   'away changed blocked connection allowed denied start stop empty unresolved stopped '
                   'no_match duplicate error timeout baseline would_run unchanged').split()),
    'trigger': set('arrival clock phone active idle sensor'.split()),
    'mode': {'off', 'observe', 'run'},
}
_stages = set(('request.start request.finish request.error worker.start worker.finish worker.error worker.recover '
               'listener.receive listener.reject listener.change listener.permissions signal.update signal.drop '
               'signal.ingest signal.expire condition.check rule.check rule.evaluate rule.dispatch rule.cancel '
               'history.record history.prune light.read light.queue light.claim light.send light.complete light.error '
               'output.poll output.queue output.claim output.ack output.expire output.reject output.cancel '
               'delivery.guard delivery.expire').split())


class PrivateHandler(RotatingFileHandler):
    failures = 0

    def handleError(self, record):
        self.failures += 1


def configure(folder):
    if any(isinstance(handler, PrivateHandler) for handler in _log.handlers):
        return
    _log.disabled = False
    _log.setLevel(logging.DEBUG)
    _log.addHandler(PrivateHandler(Path(folder) / 'home-debug.jsonl', maxBytes=2_000_000,
                                    backupCount=3, encoding='utf-8', delay=True))


def trace(stage, **fields):
    if stage not in _stages:
        return
    row = dict(at=datetime.now(timezone.utc).isoformat(timespec='milliseconds'), level='DEBUG',
               trace=_context.get() or secrets.token_hex(6), stage=stage)
    for key, value in fields.items():
        if (key in _numbers and type(value) is int) or (key in _flags and type(value) is bool):
            row[key] = value
        elif key in _labels and type(value) is str and value in _labels[key]:
            row[key] = value
        elif key == 'route' and isinstance(value, str) and re.fullmatch('control(_[a-z_]{1,36})?', value):
            row[key] = value
        elif key == 'error' and isinstance(value, Exception):
            row[key] = type(value).__name__[:48]
            tb = value.__traceback__
            if tb:
                while tb.tb_next:
                    tb = tb.tb_next
                row['line'] = tb.tb_lineno
    with _guard:
        _recent.appendleft(row)
    if _log.isEnabledFor(logging.DEBUG):
        _log.debug(json.dumps(row, separators=(',', ':')))


@contextmanager
def span():
    token = _context.set(secrets.token_hex(6))
    try:
        yield
    finally:
        _context.reset(token)


class TraceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith('/control/'):
            return self.get_response(request)
        with span():
            start = monotonic()
            trace('request.start', post=request.method == 'POST')
            response = self.get_response(request)
            trace('request.finish', route=getattr(getattr(request, 'resolver_match', None), 'url_name', None),
                  status=response.status_code, elapsed_ms=round((monotonic() - start) * 1000))
            response['X-Den-Trace'] = _context.get()
            return response

    def process_exception(self, request, exception):
        if _context.get():
            trace('request.error', error=exception)


@require_GET
def diagnostics(request):
    with _guard:
        rows = list(_recent)
    group = request.GET.get('group', '')
    key = request.GET.get('trace', '')
    event = request.GET.get('event', '')
    groups = sorted({s.split('.')[0] for s in _stages})
    if group in groups:
        rows = [row for row in rows if row['stage'].startswith(group + '.')]
    if key:
        rows = [row for row in rows if row['trace'] == key]
    if event:
        rows = [row for row in rows if str(row.get('event', '')) == event]
    entries = [(row, ' · '.join(f'{k}={v}' for k, v in row.items()
                               if k not in ('at', 'level', 'trace', 'stage'))) for row in rows[:150]]
    handler = next((h for h in _log.handlers if isinstance(h, PrivateHandler)), None)
    return render(request, 'control/diagnostics.html', dict(entries=entries, group=group, groups=groups,
                                                            key=key, event=event, handler=handler))
