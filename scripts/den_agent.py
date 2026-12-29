"""DOC: den_agent#running"""
import argparse
from contextlib import closing, contextmanager, nullcontext
from contextvars import ContextVar
import ctypes
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.cookies import CookieError, SimpleCookie
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import sys
import time
from urllib.parse import urlencode


ROUTE = '/control/listener/'
DEMO = {'activity': 'idle', 'power': 'battery', 'battery': 68, 'disk_free': 37}
EXTRAS = {'display': 'on', 'audio': 'silent', 'fullscreen': 'no', 'gaming': 'no', 'den_tv': 'running'}
OPTIONS = {
    'activity': 'Activity          Active or idle after five minutes',
    'power': 'Power source      Plugged in or on battery',
    'battery': 'Battery           Charge percentage',
    'disk_free': 'Disk space        Free percentage on the Windows drive',
    'display': 'Display           On, off or session locked',
    'audio': 'Playback          Playing or silent on the default output',
    'fullscreen': 'Full screen       Does the front window fill a monitor?',
    'gaming': 'Gaming            Does the front app match your games list?',
    'den_tv': 'Den TV            Local station running or stopped',
}
LOG = logging.Logger('den_pc', logging.DEBUG)
_SENSOR_LOG = ContextVar('den_sensor_log', default=None)
_SENSOR_FILES = {'room': 'room.log', 'camera': 'camera.log'}


def _extras():
    if __package__:
        from . import pc_signals
    else:
        import pc_signals
    return pc_signals


# DOC: den_agent#diagnostics
class _PrivateLog(RotatingFileHandler):
    def handleError(self, record):
        # Never dump a path or traceback to a shared console.
        pass


@contextmanager
def _diagnostics(quiet, *, output=False):
    logger = _SENSOR_LOG.get() or LOG
    try:
        home = os.environ.get('LOCALAPPDATA', '')
        if not Path(home).is_absolute() or home.startswith(('\\\\', '//')):
            raise ValueError
        folder = Path(home) / 'Den' / 'Logs'
        folder.mkdir(parents=True, exist_ok=True)
        filename = 'output.log' if output else 'pc.log'
        filename = _SENSOR_FILES.get(logger.name, filename)
        handler = _PrivateLog(folder / filename, maxBytes=1024 * 1024, backupCount=3, encoding='utf-8')
    except (OSError, ValueError):
        if not quiet:
            print('Local diagnostics unavailable. Continuing without a log.', file=sys.stderr)
        yield
        return
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logger.addHandler(handler)
    try:
        logger.debug('client start')
        yield
    finally:
        logger.debug('client stop')
        logger.removeHandler(handler)
        handler.close()


def _diagnose(key, elapsed, available, error=''):
    LOG.debug('channel=%s elapsed_ms=%.1f available=%s error=%s',
              key, elapsed * 1000, available, error or '-')


class LastInput(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('ticks', ctypes.c_uint32)]


class PowerStatus(ctypes.Structure):
    _fields_ = [('ac', ctypes.c_ubyte), ('flags', ctypes.c_ubyte), ('percent', ctypes.c_ubyte),
                ('saver', ctypes.c_ubyte), ('life', ctypes.c_uint32), ('full', ctypes.c_uint32)]


# DOC: den_agent#listeners
def sample(fields):
    data = {}
    if 'activity' in fields:
        start = time.monotonic()
        info = LastInput(ctypes.sizeof(LastInput))
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            elapsed = (ctypes.windll.kernel32.GetTickCount() - info.ticks) & 0xffffffff
            data['activity'] = 'idle' if elapsed >= 300_000 else 'active'
        _diagnose('activity', time.monotonic() - start, 'activity' in data)
    if 'power' in fields or 'battery' in fields:
        start = time.monotonic()
        power = PowerStatus()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power)):
            if 'power' in fields and power.ac in (0, 1):
                data['power'] = 'ac' if power.ac else 'battery'
            if 'battery' in fields and not power.flags & 128 and power.percent <= 100:
                data['battery'] = power.percent
        for key in ('power', 'battery'):
            if key in fields:
                _diagnose(key, time.monotonic() - start, key in data)
    if 'disk_free' in fields:
        start, error = time.monotonic(), ''
        path = ctypes.create_unicode_buffer(260)
        if 0 < ctypes.windll.kernel32.GetSystemWindowsDirectoryW(path, len(path)) < len(path):
            try:
                disk = shutil.disk_usage(path.value)
            except OSError as exc:
                error = type(exc).__name__
            else:
                if disk.total:
                    data['disk_free'] = disk.free * 100 // disk.total
        _diagnose('disk_free', time.monotonic() - start, 'disk_free' in data, error)
    if set(fields).intersection(EXTRAS):
        data.update(_extras().sample(fields, _diagnose))
    return data


def origin_value(origin):
    port = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{3,4})', origin)
    if port and 1024 <= int(port[1]) <= 65535:
        return origin
    host = origin.removeprefix('https://')
    if host != origin and len(host) <= 253 and all(
        re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in host.split('.')
    ):
        return origin
    raise argparse.ArgumentTypeError('Use the exact Den HTTPS origin or http://127.0.0.1:<development port>.')


class Rejected(Exception):
    pass


class _Expired(ValueError):
    pass


# DOC: den_agent#diagnostics
def _trace(response):
    headers = getattr(response, 'headers', None)
    if not hasattr(headers, 'get_all'):
        return ''
    values = headers.get_all('X-Den-Trace', [])
    if len(values) == 1 and type(values[0]) is str and re.fullmatch('[0-9a-f]{12}', values[0]):
        return ' trace=' + values[0]
    return ''


# DOC: den_agent#delivery
def read_json(response, max_bytes=4096):
    def unique(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError
        return values

    if response.status != 200:
        raise Rejected(response.status)
    if response.headers.get_content_type() != 'application/json':
        raise ValueError
    payload = response.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise ValueError
    try:
        document = json.loads(payload, object_pairs_hook=unique)
    except RecursionError:
        raise ValueError from None
    if not isinstance(document, dict):
        raise ValueError
    return document


def csrf_headers(client, origin, route, *, validate=None):
    client.request('GET', route, headers={'Accept': 'application/json'})
    with client.getresponse() as response:
        (_SENSOR_LOG.get() or LOG).debug('csrf GET response http=%d%s', response.status, _trace(response))
        reply = read_json(response)
        token = reply.get('csrfToken')
        cookie = SimpleCookie()
        try:
            for header in response.headers.get_all('Set-Cookie', []):
                cookie.load(header)
        except CookieError:
            raise ValueError from None
    if 'csrftoken' not in cookie:
        raise ValueError
    secret = cookie['csrftoken'].value
    if (not isinstance(token, str) or not re.fullmatch('[A-Za-z0-9]{64}', token)
            or not re.fullmatch('[A-Za-z0-9]{32}', secret)):
        raise ValueError
    if validate is not None:
        validate(reply)
    return {
        'Origin': origin, 'Referer': origin + route, 'Cookie': 'csrftoken=' + secret,
        'X-CSRFToken': token, 'Content-Type': 'application/x-www-form-urlencoded',
    }


def _post(origin, collect, timeout):
    scheme, host = origin_value(origin).split('://')
    connection = HTTPSConnection if scheme == 'https' else HTTPConnection
    sensor = _SENSOR_LOG.get()
    log = sensor or LOG
    with _diagnostics(True) if sensor else nullcontext():
        stage, start = 'csrf GET', time.monotonic()
        try:
            with closing(connection(host, timeout=timeout)) as client:
                log.debug('csrf GET start')
                headers = csrf_headers(client, origin, ROUTE)
                log.debug('csrf GET accepted http=200 elapsed_ms=%.1f', (time.monotonic() - start) * 1000)
                stage, start = 'collect', time.monotonic()
                data = collect()
                stage, start = 'report POST', time.monotonic()
                log.debug('report POST start')
                client.request('POST', ROUTE, body=urlencode(data).encode('ascii'), headers=headers)
                with client.getresponse() as response:
                    log.debug('report POST http=%d elapsed_ms=%.1f%s', response.status,
                              (time.monotonic() - start) * 1000, _trace(response))
                    if response.status != 204:
                        raise Rejected(response.status)
        except _Expired:
            log.debug('sample dropped stale elapsed_ms=%.1f', (time.monotonic() - start) * 1000)
            raise
        except (Rejected, HTTPException, OSError, ValueError) as error:
            log.debug('%s failed error=%s elapsed_ms=%.1f', stage, type(error).__name__,
                      (time.monotonic() - start) * 1000)
            raise
    return data


def report(origin, fields):
    data = _post(origin, lambda: sample(fields), timeout=10)
    return sorted(set(fields) - data.keys())


# DOC: den_agent#door-candidates
def report_door_candidate(origin):
    if not isinstance(origin, str):
        return False
    try:
        _post(origin, lambda: {'door_candidate': '1'}, timeout=3)
    except (argparse.ArgumentTypeError, Rejected, HTTPException, OSError, ValueError):
        return False
    return True


# DOC: den_agent#diagnostics
def _share_sensor(source, origin, collect):
    token = _SENSOR_LOG.set(logging.Logger(source, logging.DEBUG))
    try:
        _post(origin, collect, timeout=3)
    except (argparse.ArgumentTypeError, Rejected, HTTPException, OSError, ValueError):
        return False
    finally:
        _SENSOR_LOG.reset(token)
    return True


# DOC: den_agent#room-activity
def report_room_activity(origin, state):
    if not isinstance(origin, str) or state not in ('active', 'quiet'):
        return False
    return _share_sensor('room', origin, lambda: {'room_activity': state})


# DOC: den_agent#camera
CAMERA_STATES = {
    'ambient_light': ('dark', 'dim', 'bright', 'unclear'),
    'desk_occupancy': ('occupied', 'clear', 'unclear', 'calibrate'),
}


def report_camera(origin, fields, fresh):
    if not isinstance(origin, str) or not isinstance(fields, dict) or not fields:
        return False
    snapshot = fields.copy()
    for key, value in snapshot.items():
        if key not in CAMERA_STATES or type(value) is not str or value not in CAMERA_STATES[key]:
            return False

    def collect():
        if not fresh():
            raise _Expired
        return snapshot

    return _share_sensor('camera', origin, collect)


# DOC: den_agent#delivery
def private_origin():
    try:
        path = Path(__file__).resolve().parents[1] / 'deploy' / 'live-url.txt'
        url = path.read_text(encoding='utf-8-sig').strip().removesuffix('/')
        if url.startswith('https://') and url.endswith('.ts.net'):
            return origin_value(url)
    except (OSError, ValueError, argparse.ArgumentTypeError):
        pass
    raise ValueError('Check the private Den address in deploy/live-url.txt.')


def _send(origin, fields, watch, quiet=False):
    LOG.debug('mode=share watch=%s selected=%d', watch, len(fields))
    while True:
        try:
            missing = report(origin, fields)
        except Rejected as error:
            status = error.args[0]
            LOG.debug('delivery rejected http=%d', status)
            if not quiet:
                print(f'Den did not accept this report (HTTP {status}).', file=sys.stderr)
            if not watch or (status != 429 and status < 500):
                return 1
        except (HTTPException, OSError) as error:
            LOG.debug('delivery failed error=%s', type(error).__name__)
            if not quiet:
                print('Connection failed. Check Den and Tailscale.', file=sys.stderr)
            if not watch:
                return 1
        except ValueError as error:
            LOG.debug('invalid response error=%s', type(error).__name__)
            if not quiet:
                print('Unexpected listener response. Check the Den origin.', file=sys.stderr)
            return 1
        else:
            if not quiet:
                print('Check-in accepted.' + (' Could not read ' + ', '.join(missing) + '.' if missing else ''))
            if not watch:
                return 0
        LOG.debug('watch waiting seconds=60')
        time.sleep(60)


# DOC: den_agent#launcher
def _menu():
    selected = set()
    print('\n  DEN  /  This PC')
    print('  Pick what to check. Nothing is shared until you confirm.')
    print('  No microphone, camera, screen recording or automatic startup.')
    print('  Local diagnostics keep timings and availability only for readings.\n')
    while True:
        for number, (key, description) in enumerate(OPTIONS.items(), 1):
            mark = 'x' if key in selected else ' '
            print(f'  {number}  [{mark}]  {description}')
        print('\n  Type numbers to toggle readings, for example 1 2 5.')
        print('  P  Preview here      G  Edit games list      Q  Quit')
        print('  S  Share once        W  Share every minute\n')
        choice = input('  Choose an option > ').strip().lower()
        fields = [key for key in OPTIONS if key in selected]
        if choice == 'q':
            return 0
        if re.fullmatch(r'[1-9][1-9 ,]*', choice):
            selected.symmetric_difference_update(tuple(OPTIONS)[int(i)-1] for i in choice if i.isdigit())
        elif choice == 'g':
            try:
                path = _extras().game_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('a', encoding='utf-8'):
                    pass
                print('  Add one game file name per line, like ExampleGame.exe. Save before previewing.')
                os.startfile(str(path))
            except (OSError, ValueError):
                print('  Could not open your private games list. See the Den PC guide.')
        elif choice == 'p':
            if not fields:
                print('  Pick a reading first. With none selected, sharing sends a check-in only.')
                continue
            if selected.intersection(('gaming', 'fullscreen')):
                print('  Switch to the window you want to test. Checking in five seconds...')
                time.sleep(5)
            LOG.debug('mode=preview selected=%d', len(fields))
            data = sample(fields)
            print('\n  Preview on this PC only')
            for key in fields:
                value = data.get(key, 'unavailable')
                unit = '%' if type(value) is int else ''
                print(f'  {OPTIONS[key][:18]}{value}{unit}')
            if 'gaming' in selected and 'gaming' not in data:
                print('  Use G to check your private list of game file names.')
            input('\n  Press Enter to return to the menu. ')
        elif choice in ('s', 'w'):
            try:
                origin = private_origin()
            except ValueError:
                LOG.debug('bookmark invalid')
                print('  Check the private Den address in deploy/live-url.txt.')
                continue
            names = ', '.join(OPTIONS[key][:18].strip() for key in fields) or 'Check-in only'
            print(f'\n  Share with {origin}')
            print(f'  {names}')
            print('  Check that Den Admin allows these readings for this PC.')
            mode = 'every minute until Ctrl+C' if choice == 'w' else 'once'
            if input(f'  Send {mode}? Type YES to start > ').strip().lower() == 'yes':
                return _send(origin, fields, choice == 'w')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Den PC listeners. Defaults to synthetic offline examples.',
                                     allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--origin', type=origin_value, help='Send to the exact Den origin.')
    modes.add_argument('--den', action='store_true', help='Send to your private Den HTTPS bookmark.')
    modes.add_argument('--preview', action='store_true', help='Check selected Windows readings locally once.')
    modes.add_argument('--menu', action='store_true', help='Open the manual Windows launcher.')
    parser.add_argument('--watch', action='store_true', help='Keep reporting every 60 seconds until Ctrl+C.')
    parser.add_argument('--quiet', action='store_true', help='Suppress one-shot delivery messages.')
    for key, description in OPTIONS.items():
        parser.add_argument('--' + key.replace('_', '-'), action='store_true', help=description[18:])
    args = parser.parse_args(argv)
    fields = [key for key in OPTIONS if getattr(args, key)]
    if (args.watch or args.quiet) and not (args.origin or args.den):
        parser.error('--watch and --quiet require --origin or --den.')
    if args.watch and args.quiet:
        parser.error('--quiet requires a one-shot report.')
    if args.menu and fields:
        parser.error('Use --menu on its own to select readings interactively.')
    if not (args.origin or args.den or args.preview or args.menu):
        demo = DEMO | EXTRAS
        print(json.dumps({'demo': True, 'form': {key: demo[key] for key in fields or DEMO}}))
        return 0
    if sys.platform != 'win32':
        parser.error('Live listeners require Windows.')
    try:
        with _diagnostics(args.quiet):
            if args.menu:
                return _menu()
            if args.preview:
                LOG.debug('mode=preview selected=%d', len(fields))
                print(json.dumps({'preview': True, 'form': sample(fields)}))
                return 0
            try:
                origin = args.origin or private_origin()
            except ValueError:
                LOG.debug('bookmark invalid')
                if not args.quiet:
                    print('Check the private Den address in deploy/live-url.txt.', file=sys.stderr)
                return 1
            return _send(origin, fields, args.watch, args.quiet)
    except (KeyboardInterrupt, EOFError):
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
